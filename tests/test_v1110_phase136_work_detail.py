"""
Testes unitários e de integração da Fase 13.6 — Página Bibliográfica da Obra (/book/:id).
"""

from __future__ import annotations

import auth_service
import bibliographic_service as bs
import database


def _ensure_admin_auth(client):
    st = client.get("/api/auth/status").json()
    if not st.get("authenticated") or (st.get("user") or {}).get("role") != "admin":
        with database.get_db() as conn:
            row = conn.execute("SELECT id FROM users WHERE role = 'admin' AND is_active = 1 ORDER BY id ASC LIMIT 1;").fetchone()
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


def test_phase136_work_detail_complete_incomplete_editions_series_and_isolation(client, test_env):
    headers, admin_uid = _ensure_admin_auth(client)
    inserted_books = ("p136-pdf", "p136-epub", "p136-en", "p136-v1", "p136-v2", "p136-inc", "p136-priv")

    try:
        with database.get_db() as conn:
            conn.execute("INSERT OR IGNORE INTO library_sources (id, name, path, is_active) VALUES (2, 'Fonte Priv 136', '/tmp/s136', 1);")
            conn.execute("INSERT OR IGNORE INTO users (id, username, display_name, role, is_active) VALUES (136, 'reader136', 'Leitor 136', 'reader', 1);")
            for bid in inserted_books:
                conn.execute("DELETE FROM books WHERE id = ?;", (bid,))

            rows = [
                ("p136-pdf", 1, "Dom Casmurro", "Edição Crítica", "Machado de Assis; Roberto Schwarz (org.)", "dom.pdf", "dom.pdf", 400000, 220, "pdf", "9788535902778", "pt", "Companhia das Letras", 2016, "2ª ed.", None, "Romance clássico brasileiro."),
                ("p136-epub", 1, "Dom Casmurro", "Edição Crítica", "Machado de Assis; Roberto Schwarz (org.)", "dom.epub", "dom.epub", 250000, 220, "epub", "9788535902778", "pt", "Companhia das Letras", 2016, "2ª ed.", None, "Romance clássico brasileiro."),
                ("p136-v1", 1, "Física Clássica Vol. 1", None, "Moysés Nussenzveig", "fis1.pdf", "fis1.pdf", 500000, 300, "pdf", None, "pt", "Blucher", 2013, None, "Vol. 1", None),
                ("p136-v2", 1, "Física Clássica Vol. 2", None, "Moysés Nussenzveig", "fis2.pdf", "fis2.pdf", 520000, 310, "pdf", None, "pt", "Blucher", 2014, None, "Vol. 2", None),
                ("p136-inc", 1, "Apostila Incompleta Sem Autor", None, None, "inc.pdf", "inc.pdf", 50000, 12, "pdf", None, None, None, None, None, None, None),
                ("p136-priv", 2, "Dom Casmurro", None, "Machado de Assis", "dom_priv.pdf", "dom_priv.pdf", 410000, 220, "pdf", "9788535902778", "pt", "Companhia das Letras", 2016, None, None, None),
            ]
            for r in rows:
                conn.execute(
                    """
                    INSERT INTO books (
                        id, source_id, title, subtitle, author, filename, rel_path, filesize, page_count,
                        format, is_missing, isbn13, language, publisher, publish_year, edition, volume, description
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    r,
                )
            conn.execute("INSERT OR IGNORE INTO book_categories (book_id, category_id, subcategory) VALUES ('p136-pdf', 2, 'Literatura Brasileira');")
            bs.backfill_bibliographic_model_in_cursor(conn.cursor())

            # Vincula segunda edição traduzida (EN) à obra de Dom Casmurro
            dom_wid = conn.execute("SELECT bib_work_id FROM books WHERE id = 'p136-pdf';").fetchone()[0]
            conn.execute(
                """
                INSERT INTO editions (id, work_id, title, publisher_name, publish_year, language, edition_label, is_translation, translator_names)
                VALUES ('ed-p136-en', ?, 'Dom Casmurro (English)', 'Oxford', 1997, 'en', '1st English Ed.', 1, 'John Gledson');
                """,
                (dom_wid,),
            )
            conn.execute(
                """
                INSERT INTO books (
                    id, source_id, title, author, filename, rel_path, filesize, page_count,
                    format, is_missing, language, publisher, publish_year, bib_work_id, edition_id
                ) VALUES ('p136-en', 1, 'Dom Casmurro (English)', 'Machado de Assis', 'dom_en.epub', 'dom_en.epub', 210000, 210, 'epub', 0, 'en', 'Oxford', 1997, ?, 'ed-p136-en');
                """,
                (dom_wid,),
            )

            # Dados pessoais do admin autenticado
            conn.execute("INSERT OR REPLACE INTO reading_progress (user_id, book_id, current_page, total_pages, percentage) VALUES (?, 'p136-pdf', 110, 220, 50.0);", (admin_uid,))
            conn.execute("INSERT OR REPLACE INTO highlights (id, book_id, user_id, page, selected_text, rects_json, color) VALUES ('hl-136', 'p136-pdf', ?, 110, 'Olhos de ressaca', '[]', 'yellow');", (admin_uid,))
            conn.execute("INSERT OR REPLACE INTO notes (id, book_id, user_id, page, content) VALUES ('nt-136', 'p136-pdf', ?, 110, 'Nota pessoal');", (admin_uid,))
            conn.execute("INSERT OR REPLACE INTO book_reviews (book_id, user_id, is_favorite, want_to_read) VALUES ('p136-pdf', ?, 1, 0);", (admin_uid,))
            conn.execute("INSERT OR REPLACE INTO collections (id, name, description, user_id) VALUES (1361, 'Coleção Admin 136', 'Privada', ?);", (admin_uid,))
            conn.execute("INSERT OR REPLACE INTO collection_books (collection_id, book_id) VALUES (1361, 'p136-pdf');")

        # 1. Obra completa com múltiplas edições, múltiplos autores, categorias e estado pessoal
        r_dom = client.get("/api/v2/books/p136-pdf/association", headers=headers)
        assert r_dom.status_code == 200
        dom = r_dom.json()["work"]
        assert dom["title"] == "Dom Casmurro"
        assert dom["subtitle"] == "Edição Crítica"
        assert dom["synopsis"] == "Romance clássico brasileiro."
        assert dom["edition_count"] == 2
        assert dom["file_count"] == 4  # pdf + epub + priv (admin) + en
        assert any(a["name"] == "Roberto Schwarz" and a["role"] == "organizer" for a in dom["authors"])
        assert dom["personal"]["progress_percent"] == 50.0
        assert dom["personal"]["highlights_total"] == 1
        assert dom["personal"]["notes_total"] == 1
        assert dom["personal"]["is_favorite"] is True
        assert any(c["name"] == "Coleção Admin 136" and c["contains_book"] is True for c in dom["personal"]["collections"])

        # 2. Obra em série com navegação de volumes ordenada
        r_v1 = client.get("/api/v2/books/p136-v1/association", headers=headers)
        assert r_v1.status_code == 200
        v1 = r_v1.json()["work"]
        assert len(v1["series_volumes"]) == 2
        assert v1["series_volumes"][0]["is_current"] is True
        assert v1["series_volumes"][1]["primary_book_id"] == "p136-v2"

        # 3. Obra com metadados incompletos: zero dados inventados
        r_inc = client.get("/api/v2/books/p136-inc/association", headers=headers)
        assert r_inc.status_code == 200
        inc = r_inc.json()["work"]
        assert inc["authors"] == []
        assert inc["synopsis"] is None
        assert inc["categories"] == []
        assert not inc["editions"][0]["isbn13"]
        assert inc["personal"]["progress_percent"] == 0.0

        # 4. Isolamento estrito de usuário e fonte (reader136 restrito à fonte 1)
        bs.set_user_source_permissions(136, {1: True, 2: False})
        r_iso = bs.get_work_detail(dom["id"], user_id=136, user_role="reader")
        iso_file_ids = [f["id"] for ed in r_iso["editions"] for f in ed["files"]]
        assert "p136-pdf" in iso_file_ids
        assert "p136-priv" not in iso_file_ids
        assert r_iso["personal"]["progress_percent"] == 0.0
        assert r_iso["personal"]["is_favorite"] is False
        assert r_iso["personal"]["highlights_total"] == 0
        assert r_iso["personal"]["collections"] == []
    finally:
        with database.get_db() as conn:
            for bid in inserted_books:
                conn.execute("DELETE FROM books WHERE id = ?;", (bid,))
            conn.execute("DELETE FROM editions WHERE id = 'ed-p136-en';")
            conn.execute("DELETE FROM collections WHERE id = 1361;")
            conn.execute("DELETE FROM user_source_permissions WHERE user_id = 136;")
            conn.execute("DELETE FROM users WHERE id = 136;")
            conn.execute("DELETE FROM library_sources WHERE id = 2;")
