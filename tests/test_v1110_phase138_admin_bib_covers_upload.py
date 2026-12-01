"""
Testes unitários e de integração da Fase 13.8 (Subfases 13.8.1 a 13.8.8):
- RBAC administrativo, isolamento de usuários/fontes, ocultação de paths a não-admins.
- Fontes somente-leitura (:ro) vs. destinos gerenciados graváveis.
- Upload em streaming de PDF e EPUB válidos, duplicados, corrompidos, maliciosos
  (path traversal, symlink, ZIP bomb), acima do limite (413) e falta de disco (507).
- Recuperação de jobs interrompidos após reinicialização.
- Diagnóstico bibliográfico (12 classes), editor individual/lote com prévia e reversão
  preservando progresso/anotações.
- Central de capas (upload, extração EPUB, restauração da capa anterior) sem alterar originais.
- Métricas reais de armazenamento (books_bytes > 0) e backup/validação SQLite v15.
"""

from __future__ import annotations

import hashlib
import io
import stat
import struct
import zipfile
import zlib
from pathlib import Path
from unittest.mock import patch

from pypdf import PdfWriter

import admin_bibliographic_service as abs_svc
import auth_service
import backup_service
import config
import database
import import_service


def _ensure_admin_auth(client):
    st = client.get("/api/auth/status").json()
    if not st.get("authenticated") or (st.get("user") or {}).get("role") != "admin":
        with database.get_db() as conn:
            row = conn.execute(
                "SELECT id FROM users WHERE role = 'admin' AND is_active = 1 ORDER BY id ASC LIMIT 1;"
            ).fetchone()
            admin_uid = int(row["id"]) if row else 1
            if not row:
                conn.execute("UPDATE users SET role = 'admin', is_active = 1 WHERE id = 1;")
        tok = auth_service.create_session(admin_uid)
        client.cookies.set(auth_service.SESSION_COOKIE_NAME, tok)
        client.get("/")
        st = client.get("/api/auth/status").json()
    if not client.cookies.get("lectoria_csrf"):
        client.get("/")
    csrf = client.cookies.get("lectoria_csrf") or st.get("csrf_token") or ""
    admin_uid = int((st.get("user") or {}).get("id") or 1)
    return {"x-csrf-token": csrf} if csrf else {}, admin_uid


def _make_valid_pdf_bytes(title: str = "Teste PDF 138", author: str = "Autor Teste") -> bytes:
    w = PdfWriter()
    w.add_blank_page(width=400, height=600)
    w.add_metadata({"/Title": title, "/Author": author})
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


def _make_valid_png_bytes(width: int = 80, height: int = 120) -> bytes:
    def chunk(ctype: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(ctype + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", crc)

    raw = b"".join(b"\x00" + (b"\x44\x88\xcc" * width) for _ in range(height))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def _make_valid_epub_bytes(with_cover: bool = True) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("mimetype", "application/epub+zip")
        zf.writestr(
            "META-INF/container.xml",
            """<?xml version="1.0"?>
            <container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
              <rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
            </container>""",
        )
        cover_item = '<item id="cover-img" href="cover.png" media-type="image/png" properties="cover-image"/>' if with_cover else ""
        zf.writestr(
            "OEBPS/content.opf",
            f"""<?xml version="1.0" encoding="utf-8"?>
            <package xmlns="http://www.idpf.org/2007/opf" version="3.0">
              <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
                <dc:title>EPUB Valido 138</dc:title>
                <dc:creator>Autor EPUB</dc:creator>
              </metadata>
              <manifest>
                <item id="ch1" href="ch1.xhtml" media-type="application/xhtml+xml"/>
                {cover_item}
              </manifest>
              <spine><itemref idref="ch1"/></spine>
            </package>""",
        )
        zf.writestr("OEBPS/ch1.xhtml", "<html><body><p>Capitulo 1</p></body></html>")
        if with_cover:
            zf.writestr("OEBPS/cover.png", _make_valid_png_bytes())
    return buf.getvalue()


def test_phase138_diagnostics_editor_batch_revert_and_covers(client, test_env):
    headers, admin_uid = _ensure_admin_auth(client)

    # 1. Dashboard retorna books_bytes real (> 0) e schema_version == 15
    r_dash = client.get("/api/admin/dashboard", headers=headers)
    assert r_dash.status_code == 200
    dash = r_dash.json()
    assert dash["schema_version"] == database.SCHEMA_VERSION
    assert dash["storage"]["books_bytes"] > 0

    # 2. Insere livro problemático + progresso/anotações para validar diagnóstico, edição, lote e reversão
    bid = "p138-diag-book"
    c_pdf = test_env["library_dir"] / "c.pdf"
    c_pdf.write_bytes(_make_valid_pdf_bytes("Livro Contaminado", "Autor A"))
    try:
        with database.get_db() as conn:
            conn.execute("DELETE FROM books WHERE id = ?;", (bid,))
            conn.execute(
                """
                INSERT INTO books (
                    id, source_id, title, author, filename, rel_path, filesize, page_count,
                    format, is_missing, isbn13, edition, cover_type
                ) VALUES (
                    ?, 1, 'LIVRO_CONTAMINADO_z-library.pdf', 'Autor A; Autor B', 'c.pdf', 'c.pdf',
                    50000, 100, 'pdf', 0, '9780000000009', 'edição reservados', 'none'
                );
                """,
                (bid,),
            )
            import bibliographic_service as bs

            bs.backfill_bibliographic_model_in_cursor(conn.cursor())
            conn.execute(
                "INSERT OR REPLACE INTO reading_progress (user_id, book_id, current_page, total_pages, percentage) VALUES (?, ?, 42, 100, 42.0);",
                (admin_uid, bid),
            )
            conn.execute(
                "INSERT OR REPLACE INTO notes (id, book_id, user_id, page, content) VALUES ('nt-138', ?, ?, 42, 'Nota preservada');",
                (bid, admin_uid),
            )

        # Diagnóstico detecta as classes reais
        r_diag = client.get("/api/v2/admin/bibliographic/diagnostics", headers=headers)
        assert r_diag.status_code == 200
        sm = r_diag.json()["summary"]
        assert sm["unclassified"] >= 1
        assert sm["composite_authors"] >= 1
        assert sm["filename_contaminated_title"] >= 1
        assert sm["technical_metadata_noise"] >= 1
        assert sm["invalid_or_conflicting_isbn"] >= 1
        assert sm["missing_covers"] >= 1

        # Edição individual + trava de campo manual + preservação de progresso/nota
        r_ed = client.put(
            f"/api/v2/admin/bibliographic/books/{bid}",
            json={"title": "Título Limpo 138", "author": "Autor A", "language": "pt", "category_id": 1},
            headers=headers,
        )
        assert r_ed.status_code == 200, r_ed.text
        hist_id = r_ed.json()["history_id"]

        # Prévia em lote (dry_run=True) e aplicação (dry_run=False)
        r_prev = client.post(
            "/api/v2/admin/bibliographic/batch",
            json={"book_ids": [bid], "changes": {"publisher": "Editora Teste"}, "dry_run": True},
            headers=headers,
        )
        assert r_prev.status_code == 200 and r_prev.json()["dry_run"] is True and r_prev.json()["affected_count"] == 1

        r_batch = client.post(
            "/api/v2/admin/bibliographic/batch",
            json={"book_ids": [bid], "changes": {"publisher": "Editora Teste"}, "dry_run": False},
            headers=headers,
        )
        assert r_batch.status_code == 200 and len(r_batch.json()["history_ids"]) == 1

        # Reversão do histórico individual restaura título anterior preservando progresso e nota
        r_rev = client.post(f"/api/v2/admin/bibliographic/history/{hist_id}/revert", headers=headers)
        assert r_rev.status_code == 200
        with database.get_db() as conn:
            assert conn.execute("SELECT title FROM books WHERE id = ?;", (bid,)).fetchone()[0] == "LIVRO_CONTAMINADO_z-library.pdf"
            assert conn.execute("SELECT current_page FROM reading_progress WHERE book_id = ? AND user_id = ?;", (bid, admin_uid)).fetchone()[0] == 42
            assert conn.execute("SELECT content FROM notes WHERE id = 'nt-138';").fetchone()[0] == "Nota preservada"

        # Central de capas: upload PNG personalizado + restauração da capa anterior
        png_bytes = _make_valid_png_bytes()
        r_upcov = client.post(
            f"/api/v2/admin/covers/{bid}/upload",
            content=png_bytes,
            headers={**headers, "Content-Type": "image/png"},
        )
        assert r_upcov.status_code == 200, r_upcov.text

        r_restcov = client.post(f"/api/v2/admin/covers/{bid}/restore", headers=headers)
        assert r_restcov.status_code == 200, r_restcov.text
        assert r_restcov.json()["cover_type"] == "none"

        # Backup e validação em schema v15
        bak = backup_service.create_backup(custom_name="p138-test")
        bak_db = Path(bak["path"]) / "lectoria.db"
        if not bak_db.exists():
            bak_db = Path(bak["path"])
        val = backup_service.validate_backup_sqlite(bak_db)
        assert val["schema_version"] == database.SCHEMA_VERSION
    finally:
        c_pdf.unlink(missing_ok=True)
        with database.get_db() as conn:
            conn.execute("DELETE FROM books WHERE id = ?;", (bid,))


def test_phase138_writable_sources_streaming_upload_security_duplicates_and_recovery(client, test_env):
    headers, admin_uid = _ensure_admin_auth(client)

    # 1. Fonte externa padrão (id=1) é readonly_external -> bloqueia upload (403)
    pdf_bytes = _make_valid_pdf_bytes("Obra Importada 138", "Autor Importado")
    r_ro = client.post(
        "/api/v2/imports/upload?source_id=1&filename=ro.pdf&sync=true",
        content=pdf_bytes,
        headers={**headers, "Content-Type": "application/octet-stream"},
    )
    assert r_ro.status_code == 403

    # 2. Cria destino gerenciado gravável
    r_ms = client.post(
        "/api/v2/admin/sources/managed",
        json={"name": "Importados 138", "subdir": "imp138"},
        headers=headers,
    )
    assert r_ms.status_code == 201, r_ms.text
    src_id = r_ms.json()["source"]["id"]

    # 3. Upload válido de PDF em streaming -> completed + book_id
    r_pdf = client.post(
        f"/api/v2/imports/upload?source_id={src_id}&filename=livro_valido.pdf&subdir=filosofia&sync=true",
        content=pdf_bytes,
        headers={**headers, "Content-Type": "application/octet-stream"},
    )
    assert r_pdf.status_code == 201, r_pdf.text
    job_pdf = r_pdf.json()["job"]
    assert job_pdf["status"] == "completed"
    assert job_pdf["book_id"]

    # 4. Upload duplicado (mesmo SHA-256) -> status='duplicate', sem sobrescrever
    r_dup = client.post(
        f"/api/v2/imports/upload?source_id={src_id}&filename=livro_duplicado.pdf&sync=true",
        content=pdf_bytes,
        headers={**headers, "Content-Type": "application/octet-stream"},
    )
    assert r_dup.status_code == 201
    assert r_dup.json()["job"]["status"] == "duplicate"
    assert r_dup.json()["job"]["book_id"] == job_pdf["book_id"]

    # 5. Upload válido de EPUB com capa incorporada -> completed + extração automática de capa
    epub_bytes = _make_valid_epub_bytes(with_cover=True)
    epub_sha_before = hashlib.sha256(epub_bytes).hexdigest()
    r_epub = client.post(
        f"/api/v2/imports/upload?source_id={src_id}&filename=livro_epub.epub&sync=true",
        content=epub_bytes,
        headers={**headers, "Content-Type": "application/octet-stream"},
    )
    assert r_epub.status_code == 201, r_epub.text
    job_epub = r_epub.json()["job"]
    assert job_epub["status"] == "completed"
    assert job_epub["book_id"]

    # Confirma que o EPUB publicado permanece íntegro (nunca modificado pela extração de capa)
    import library

    epub_disk, _, _ = library.resolve_book_file_for_user(job_epub["book_id"])
    assert epub_disk and hashlib.sha256(epub_disk.read_bytes()).hexdigest() == epub_sha_before

    # 6. Cenários maliciosos e inválidos
    # 6a. Assinatura falsa de PDF
    assert client.post(
        f"/api/v2/imports/upload?source_id={src_id}&filename=fake.pdf&sync=true",
        content=b"NOT_A_PDF_CONTENT",
        headers=headers,
    ).status_code == 400

    # 6b. Path traversal no subdir
    assert client.post(
        f"/api/v2/imports/upload?source_id={src_id}&filename=ok.pdf&subdir=../../etc&sync=true",
        content=pdf_bytes,
        headers=headers,
    ).status_code == 400

    # 6c. EPUB com path traversal interno
    bad_zip = io.BytesIO()
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr("../escape.txt", "evil")
        zf.writestr("META-INF/container.xml", "<container/>")
    assert client.post(
        f"/api/v2/imports/upload?source_id={src_id}&filename=evil_traversal.epub&sync=true",
        content=bad_zip.getvalue(),
        headers=headers,
    ).status_code == 400

    # 6d. EPUB com symlink interno
    sym_zip = io.BytesIO()
    with zipfile.ZipFile(sym_zip, "w") as zf:
        zi = zipfile.ZipInfo("link.xhtml")
        zi.external_attr = (stat.S_IFLNK | 0o777) << 16
        zf.writestr(zi, "/etc/passwd")
        zf.writestr("META-INF/container.xml", "<container/>")
    assert client.post(
        f"/api/v2/imports/upload?source_id={src_id}&filename=evil_symlink.epub&sync=true",
        content=sym_zip.getvalue(),
        headers=headers,
    ).status_code == 400

    # 6e. EPUB ZIP bomb (taxa de compressão > 100x)
    bomb_zip = io.BytesIO()
    with zipfile.ZipFile(bomb_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("META-INF/container.xml", "<container/>")
        zf.writestr("OEBPS/zeros.txt", b"\x00" * (2 * 1024 * 1024))
    assert client.post(
        f"/api/v2/imports/upload?source_id={src_id}&filename=zipbomb.epub&sync=true",
        content=bomb_zip.getvalue(),
        headers=headers,
    ).status_code == 400

    # 6f. Arquivo acima do limite -> 413
    with patch.object(config, "MAX_UPLOAD_FILE_BYTES", 256):
        assert client.post(
            f"/api/v2/imports/upload?source_id={src_id}&filename=big.pdf&sync=true",
            content=pdf_bytes,
            headers=headers,
        ).status_code == 413

    # 6g. Falta de espaço em disco -> 507
    fake_usage = type("Usage", (), {"total": 10**9, "used": 10**9 - 1024, "free": 1024})()
    with patch("import_service.shutil.disk_usage", return_value=fake_usage):
        assert client.post(
            f"/api/v2/imports/upload?source_id={src_id}&filename=nospace.pdf&sync=true",
            content=pdf_bytes,
            headers=headers,
        ).status_code == 507

    # 7. Recuperação pós-reinicialização (jobs órfãos em processing + arquivos .part)
    stale_part = import_service._tmp_dir() / "stale_138.part"
    stale_part.write_bytes(b"partial")
    with database.get_db() as conn:
        conn.execute(
            """
            INSERT INTO import_jobs (id, user_id, source_id, original_filename, format, status)
            VALUES ('job-interrupted-138', ?, ?, 'interrupted.pdf', 'pdf', 'processing');
            """,
            (admin_uid, src_id),
        )
    rec = import_service.recover_interrupted_import_jobs()
    assert rec["recovered_jobs"] >= 1
    assert rec["cleaned_tmp_files"] >= 1
    assert not stale_part.exists()
    with database.get_db() as conn:
        assert conn.execute("SELECT status FROM import_jobs WHERE id = 'job-interrupted-138';").fetchone()[0] == "failed"

    # 8. Usuário comum sem privilégios admin: bloqueado em rotas admin (403) e sem vazamento de paths
    with database.get_db() as conn:
        conn.execute("INSERT OR IGNORE INTO users (id, username, display_name, role, is_active) VALUES (138, 'reader138', 'Leitor 138', 'reader', 1);")
    tok_r = auth_service.create_session(138)
    client.cookies.set(auth_service.SESSION_COOKIE_NAME, tok_r)
    assert client.get("/api/v2/admin/bibliographic/diagnostics").status_code == 403
    assert client.post(
        f"/api/v2/imports/upload?source_id={src_id}&filename=unauth.pdf&sync=true",
        content=pdf_bytes,
        headers=headers,
    ).status_code == 403

    # Concede can_upload=1 para reader138 e confirma que path interno do servidor NÃO é exposto
    import_service.set_user_source_upload_permission(138, src_id, can_access=True, can_upload=True)
    r_dest_u = client.get("/api/v2/imports/destinations")
    assert r_dest_u.status_code == 200
    dests_u = r_dest_u.json()["destinations"]
    assert len(dests_u) == 1 and dests_u[0]["source_id"] == src_id
    assert "path" not in dests_u[0]
