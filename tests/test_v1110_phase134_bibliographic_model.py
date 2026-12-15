"""
Testes obrigatórios da Fase 13.4 — Modelo Bibliográfico e Organização Inteligente.

Cobre:
- Instalação limpa no schema v14 + integridade referencial.
- Migração transacional v13 -> v14 com preservação integral de todos os dados existentes.
- Falha e rollback da migração preservando banco v13 intacto e utilizável.
- Associação conservadora (DEC-03), traduções, volumes, duplicatas sem exclusão e reversão.
- Documentos sem ISBN, autores múltiplos com papéis, hierarquia de categorias/subcategorias.
- Bibliotecas estruturais (físicas e virtuais) vs prateleiras dinâmicas.
- Isolamento estrito entre usuários por fonte (`user_source_permissions`).
- Compatibilidade dos endpoints clássicos, backup/restauração e performance em base de 300 obras.
"""

from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import time
from unittest.mock import patch

import pytest

import backup_service
import bibliographic_service as bs
import config
import database


def _create_v13_database_with_rich_data(db_path: Path) -> None:
    """Cria um banco SQLite exatamente na versão 13 povoado com dados representativos de produção."""
    with patch.object(database, "SCHEMA_VERSION", 13):
        database.init_db(db_path)

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON;")
    try:
        # Usuário leitor adicional
        conn.execute(
            "INSERT INTO users (id, username, display_name, role, is_active) VALUES (2, 'leitor2', 'Leitor Dois', 'reader', 1);"
        )
        # Segunda fonte física
        conn.execute(
            "INSERT INTO library_sources (id, name, path, is_active) VALUES (2, 'Acervo Privado', '/tmp/priv', 1);"
        )
        # Livros representativos:
        # 1 e 2: PDF + EPUB mesma edição (ISBN-13 válido idêntico, sem conflito) -> agrupam na mesma edição
        # 3: Vol. 2 com mesmo ISBN -> conflito de volume, DEVE ficar separado!
        # 4: Tradução em inglês -> idioma distinto, DEVE ficar separada!
        # 5: Apostila sem ISBN com múltiplos autores/organizador + capa custom + manual_lock_fields
        # 6: Livro na fonte 2 (para testar isolamento)
        books_data = [
            ("b-pdf-1", 1, "Dom Casmurro", "Machado de Assis", "dom.pdf", "dom.pdf", 500000, 220, "hash-pdf-1", "pdf", "9788535902778", "pt", "Companhia das Letras", 2016, None, "auto", None, "[]"),
            ("b-epub-1", 1, "Dom Casmurro", "Machado de Assis", "dom.epub", "dom.epub", 320000, 220, "hash-epub-1", "epub", "9788535902778", "pt", "Companhia das Letras", 2016, None, "auto", None, "[]"),
            ("b-vol-2", 1, "Biologia Moderna Vol. 2", "Amabis e Martho", "bio2.pdf", "bio2.pdf", 800000, 350, "hash-bio-2", "pdf", "9788516090005", "pt", "Moderna", 2018, "Vol. 2", "auto", None, "[]"),
            ("b-vol-1", 1, "Biologia Moderna Vol. 1", "Amabis e Martho", "bio1.pdf", "bio1.pdf", 790000, 340, "hash-bio-1", "pdf", "9788516090005", "pt", "Moderna", 2018, "Vol. 1", "auto", None, "[]"),
            ("b-en-1", 1, "Dom Casmurro", "Machado de Assis", "dom_en.epub", "dom_en.epub", 310000, 210, "hash-en-1", "epub", "9788535902778", "en", "Oxford", 1997, None, "auto", None, "[]"),
            ("b-handout", 1, "Apostila Aula 1 - Cálculo Diferencial", "Maria Silva (org.); João Souza; Adobe InDesign 15.1", "apostila1.pdf", "apostila1.pdf", 120000, 40, "hash-handout", "pdf", None, "pt", None, 2024, None, "custom", "b-handout_custom.jpg", '["title","author"]'),
            ("b-src2", 2, "Documento Confidencial Fonte 2", "Autor Privado", "priv.pdf", "priv.pdf", 90000, 25, "hash-priv", "pdf", None, "pt", None, 2025, None, "auto", None, "[]"),
        ]
        for row in books_data:
            conn.execute(
                """
                INSERT INTO books (
                    id, source_id, title, author, filename, rel_path, filesize, page_count,
                    file_hash, format, is_missing, isbn13, language, publisher, publish_year,
                    volume, cover_type, cover_path, manual_lock_fields
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                row,
            )

        # Categorias existentes
        conn.execute(
            "INSERT INTO book_categories (book_id, category_id, subcategory, is_manual) VALUES ('b-pdf-1', 2, 'Literatura Brasileira', 1);"
        )
        conn.execute(
            "INSERT INTO book_categories (book_id, category_id, subcategory, is_manual) VALUES ('b-vol-1', 4, 'Biologia', 0);"
        )

        # Dados pessoais: progresso, highlight, nota, desenho, bookmark, coleção, Atlas, clube
        conn.execute(
            "INSERT INTO reading_progress (user_id, book_id, current_page) VALUES (1, 'b-pdf-1', 42);"
        )
        conn.execute(
            "INSERT INTO highlights (id, book_id, user_id, page, selected_text, rects_json, color) VALUES ('hl-1', 'b-pdf-1', 1, 42, 'Capitu tinha olhos de ressaca', '[]', 'yellow');"
        )
        conn.execute(
            "INSERT INTO notes (id, book_id, user_id, page, content) VALUES ('nt-1', 'b-pdf-1', 1, 42, 'Nota importante sobre narrador');"
        )
        conn.execute(
            "INSERT INTO page_drawings (id, book_id, user_id, page, strokes_json) VALUES ('dr-1', 'b-pdf-1', 1, 42, '[]');"
        )
        conn.execute(
            "INSERT INTO bookmarks (id, book_id, user_id, page, label) VALUES ('bm-1', 'b-pdf-1', 1, 42, 'Capítulo 32');"
        )
        conn.execute(
            "INSERT INTO collections (id, name, description, user_id) VALUES (10, 'Clássicos', 'Minha lista', 1);"
        )
        conn.execute(
            "INSERT INTO collection_books (collection_id, book_id) VALUES (10, 'b-pdf-1');"
        )
        conn.execute(
            "INSERT INTO concepts (id, user_id, name, normalized_name, description) VALUES ('c-1', 1, 'Narrador não confiável', 'narrador nao confiavel', 'Recurso literário');"
        )
        conn.execute(
            "INSERT INTO reflections (id, user_id, title, body_markdown, primary_book_id) VALUES ('r-1', 1, 'Sobre Bentinho', 'Texto', 'b-pdf-1');"
        )
        conn.execute(
            "INSERT INTO knowledge_links (id, user_id, source_type, source_id, target_type, target_id, relation_type) VALUES ('kl-1', 1, 'concept', 'c-1', 'book', 'b-pdf-1', 'exemplifies');"
        )
        conn.execute(
            "INSERT INTO reading_clubs (id, name, description, owner_id, visibility) VALUES ('club-1', 'Clube Realista', 'Debate', 1, 'public');"
        )
        conn.commit()
    finally:
        conn.close()


def test_phase134_clean_install_and_v13_to_v14_migration_preserves_all_data(tmp_path):
    # 1. Instalação limpa no schema v14
    clean_db = tmp_path / "clean_v14.db"
    database.init_db(clean_db)
    with database.get_db(clean_db) as conn:
        assert conn.execute("SELECT MAX(version) FROM schema_migrations;").fetchone()[0] == database.SCHEMA_VERSION
        assert conn.execute("PRAGMA integrity_check;").fetchone()[0] == "ok"
        assert conn.execute("PRAGMA foreign_key_check;").fetchall() == []
        # Biblioteca física inicial criada a partir da library_sources padrão
        assert conn.execute("SELECT COUNT(*) FROM libraries WHERE kind = 'physical';").fetchone()[0] >= 1

    # 2. Migração v13 -> v14 com banco povoado
    mig_db = tmp_path / "existing_v13.db"
    _create_v13_database_with_rich_data(mig_db)

    database.init_db(mig_db)

    # Backup pré-migração criado automaticamente
    bak_file = mig_db.with_name(f"lectoria_pre_migration_v13_to_v{database.SCHEMA_VERSION}.db.bak")
    assert bak_file.exists()

    with database.get_db(mig_db) as conn:
        assert conn.execute("SELECT MAX(version) FROM schema_migrations;").fetchone()[0] == database.SCHEMA_VERSION
        assert conn.execute("PRAGMA integrity_check;").fetchone()[0] == "ok"
        assert conn.execute("PRAGMA foreign_key_check;").fetchall() == []

        # Preservação integral de todos os registros existentes
        assert conn.execute("SELECT COUNT(*) FROM books;").fetchone()[0] == 7
        assert conn.execute("SELECT COUNT(*) FROM users;").fetchone()[0] == 2
        assert conn.execute("SELECT current_page FROM reading_progress WHERE book_id = 'b-pdf-1';").fetchone()[0] == 42
        assert conn.execute("SELECT COUNT(*) FROM highlights WHERE book_id = 'b-pdf-1';").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM notes WHERE book_id = 'b-pdf-1';").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM page_drawings WHERE book_id = 'b-pdf-1';").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM bookmarks WHERE book_id = 'b-pdf-1';").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM collection_books WHERE book_id = 'b-pdf-1';").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM concepts WHERE id = 'c-1';").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM reflections WHERE id = 'r-1';").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM knowledge_links WHERE id = 'kl-1';").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM reading_clubs WHERE id = 'club-1';").fetchone()[0] == 1

        # Preservação de capa personalizada, manual_lock_fields e caminho original
        h_row = conn.execute(
            "SELECT rel_path, cover_type, cover_path, manual_lock_fields, document_kind FROM books WHERE id = 'b-handout';"
        ).fetchone()
        assert h_row["rel_path"] == "apostila1.pdf"
        assert h_row["cover_type"] == "custom"
        assert h_row["cover_path"] == "b-handout_custom.jpg"
        assert h_row["manual_lock_fields"] == '["title","author"]'
        assert h_row["document_kind"] == "handout"

        # PDF + EPUB mesma edição (mesmo ISBN-13 sem conflito) -> mesma work e edition
        b_pdf = conn.execute("SELECT bib_work_id, edition_id FROM books WHERE id = 'b-pdf-1';").fetchone()
        b_epub = conn.execute("SELECT bib_work_id, edition_id FROM books WHERE id = 'b-epub-1';").fetchone()
        assert b_pdf["bib_work_id"] == b_epub["bib_work_id"]
        assert b_pdf["edition_id"] == b_epub["edition_id"]

        # Tradução em inglês -> edição e obra conservadoramente separadas
        b_en = conn.execute("SELECT bib_work_id, edition_id FROM books WHERE id = 'b-en-1';").fetchone()
        assert b_en["edition_id"] != b_pdf["edition_id"]

        # Volumes distintos (Vol. 1 vs Vol. 2) mesmo com ISBN igual -> estritamente separados!
        b_v1 = conn.execute("SELECT bib_work_id, edition_id FROM books WHERE id = 'b-vol-1';").fetchone()
        b_v2 = conn.execute("SELECT bib_work_id, edition_id FROM books WHERE id = 'b-vol-2';").fetchone()
        assert b_v1["bib_work_id"] != b_v2["bib_work_id"]
        assert b_v1["edition_id"] != b_v2["edition_id"]

        # Múltiplos autores com papéis preservados e software produtor descartado
        h_wid = conn.execute("SELECT bib_work_id FROM books WHERE id = 'b-handout';").fetchone()[0]
        h_authors = conn.execute(
            """
            SELECT a.name, wa.role FROM work_authors wa
            JOIN authors a ON a.id = wa.author_id
            WHERE wa.work_id = ?
            ORDER BY wa.display_order ASC;
            """,
            (h_wid,),
        ).fetchall()
        author_names = [r["name"] for r in h_authors]
        author_roles = {r["name"]: r["role"] for r in h_authors}
        assert "Maria Silva" in author_names and author_roles["Maria Silva"] == "organizer"
        assert "João Souza" in author_names and author_roles["João Souza"] == "coauthor"
        assert not any("indesign" in n.lower() for n in author_names)


def test_phase134_migration_failure_rolls_back_cleanly(tmp_path):
    """Se a migração v13 -> v14 falhar no meio, o banco original v13 permanece íntegro e utilizável."""
    fail_db = tmp_path / "rollback_v13.db"
    _create_v13_database_with_rich_data(fail_db)

    with patch("bibliographic_service.backfill_bibliographic_model_in_cursor", side_effect=RuntimeError("Erro simulado")):
        with pytest.raises(RuntimeError, match="Erro simulado"):
            database.init_db(fail_db)

    # Banco deve continuar na versão 13, íntegro e com todos os 7 livros preservados
    conn = sqlite3.connect(str(fail_db))
    try:
        assert conn.execute("PRAGMA integrity_check;").fetchone()[0] == "ok"
        assert conn.execute("SELECT MAX(version) FROM schema_migrations;").fetchone()[0] == 13
        assert conn.execute("SELECT COUNT(*) FROM books;").fetchone()[0] == 7
        assert conn.execute("SELECT current_page FROM reading_progress WHERE book_id = 'b-pdf-1';").fetchone()[0] == 42
    finally:
        conn.close()


def test_phase134_apis_hierarchy_duplicates_reversion_isolation_and_backup(client, test_env):
    import auth_service

    status_resp = client.get("/api/auth/status").json()
    if not status_resp.get("authenticated") or (status_resp.get("user") or {}).get("role") != "admin":
        with database.get_db() as conn:
            row = conn.execute("SELECT id FROM users WHERE role = 'admin' AND is_active = 1 ORDER BY id ASC LIMIT 1;").fetchone()
            admin_uid = int(row["id"]) if row else 1
            if not row:
                conn.execute("UPDATE users SET role = 'admin', is_active = 1 WHERE id = 1;")
        tok = auth_service.create_session(admin_uid)
        client.cookies.set(auth_service.SESSION_COOKIE_NAME, tok)
    if not client.cookies.get("lectoria_csrf"):
        client.get("/")
    csrf_token = client.cookies.get("lectoria_csrf") or status_resp.get("csrf_token") or ""
    admin_headers = {"x-csrf-token": csrf_token} if csrf_token else {}

    inserted_ids = ("p134-a1", "p134-a2", "p134-dup", "p134-tr", "p134-priv", "p134-unclass")
    try:
        # Prepara base rica via DB no test_env (já inicializado em v14)
        with database.get_db() as conn:
            # Cria segunda fonte e usuário leitor restrito à fonte 1
            conn.execute(
                "INSERT OR IGNORE INTO library_sources (id, name, path, is_active) VALUES (2, 'Fonte Restrita', '/tmp/s2', 1);"
            )
            conn.execute(
                "INSERT OR IGNORE INTO users (id, username, display_name, role, is_active) VALUES (99, 'restricted_reader', 'Restrito', 'reader', 1);"
            )
            for bid in inserted_ids:
                conn.execute("DELETE FROM books WHERE id = ?;", (bid,))

            samples = [
                ("p134-a1", 1, "O Príncipe", "Nicolau Maquiavel", "principe.pdf", "principe.pdf", 200000, 150, "h-princ-1", "pdf", "9788535902778", "pt", "book"),
                ("p134-a2", 1, "O Príncipe", "Nicolau Maquiavel", "principe.epub", "principe.epub", 140000, 150, "h-princ-2", "epub", "9788535902778", "pt", "book"),
                ("p134-dup", 1, "O Príncipe (Cópia)", "Nicolau Maquiavel", "principe_copy.pdf", "principe_copy.pdf", 200000, 150, "h-princ-1", "pdf", None, "pt", "book"),
                ("p134-tr", 1, "O Príncipe", "Nicolau Maquiavel", "prince_en.epub", "prince_en.epub", 135000, 148, "h-princ-en", "epub", None, "en", "book"),
                ("p134-priv", 2, "O Príncipe", "Nicolau Maquiavel", "principe_priv.pdf", "principe_priv.pdf", 210000, 150, "h-princ-priv", "pdf", "9788535902778", "pt", "book"),
                ("p134-unclass", 1, "Apostila Sem Classificação", "Prof. Ana", "sem_cat.pdf", "sem_cat.pdf", 50000, 20, "h-unclass", "pdf", None, "pt", "handout"),
            ]
            for s in samples:
                conn.execute(
                    """
                    INSERT INTO books (
                        id, source_id, title, author, filename, rel_path, filesize, page_count,
                        file_hash, format, is_missing, isbn13, language, document_kind
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?);
                    """,
                    s,
                )
            conn.execute(
                "INSERT OR IGNORE INTO book_categories (book_id, category_id, subcategory, is_manual) VALUES ('p134-a1', 1, 'Filosofia Política', 1);"
            )
            conn.execute(
                "INSERT OR IGNORE INTO book_categories (book_id, category_id, subcategory, is_manual) VALUES ('p134-tr', 2, 'Clássicos Universais', 1);"
            )
            bs.backfill_bibliographic_model_in_cursor(conn.cursor())

            # Progresso pessoal no livro de tradução (não pode ser perdido ao associar e reverter!)
            conn.execute(
                "INSERT OR REPLACE INTO reading_progress (user_id, book_id, current_page) VALUES (1, 'p134-tr', 17);"
            )

        # 1. Bibliotecas estruturais (nunca incluem prateleiras dinâmicas)
        r_libs = client.get("/api/v2/libraries", headers=admin_headers)
        assert r_libs.status_code == 200
        lib_names = {l["name"].lower() for l in r_libs.json()["libraries"]}
        assert "adicionados recentemente" not in lib_names
        assert "favoritos" not in lib_names
        assert "para começar a ler" not in lib_names

        # 2. Filtros hierárquicos: subcategorias estritamente compatíveis com a categoria selecionada
        r_f1 = client.get("/api/v2/filters?category_id=1", headers=admin_headers)
        assert r_f1.status_code == 200
        f1 = r_f1.json()
        assert all(sc["category_id"] == 1 for sc in f1["subcategories"])
        assert f1["unclassified_count"] >= 1

        # Filtro unclassified_only retorna documentos sem classificação
        r_unclass = client.get("/api/v2/works?unclassified_only=true", headers=admin_headers)
        assert r_unclass.status_code == 200
        assert any(w["primary_book_id"] == "p134-unclass" for w in r_unclass.json()["items"])

        # 3. Análise de duplicatas sem exclusão + aprovação reversível + reversão preservando progresso
        r_an = client.post("/api/v2/bibliographic/review/analyze", headers=admin_headers)
        assert r_an.status_code == 200, r_an.text
        summary = r_an.json()["summary"]
        assert summary["identical_file"] >= 1
        assert summary["possible_translation"] >= 1

        # Nenhum arquivo duplicado foi excluído!
        with database.get_db() as conn:
            assert conn.execute("SELECT COUNT(*) FROM books WHERE id IN ('p134-a1', 'p134-dup');").fetchone()[0] == 2

        r_rev = client.get("/api/v2/bibliographic/review?review_type=possible_translation", headers=admin_headers)
        assert r_rev.status_code == 200
        tr_items = [it for it in r_rev.json()["items"] if "p134-tr" in (it["primary_book_id"], it["secondary_book_id"])]
        assert len(tr_items) >= 1
        review_id = tr_items[0]["id"]

        # Aprova tradução como nova edição da mesma obra (sem mesclar na mesma edição)
        r_app = client.post(
            f"/api/v2/bibliographic/review/{review_id}/approve",
            json={"merge_as_same_edition": False},
            headers=admin_headers,
        )
        assert r_app.status_code == 200
        assert r_app.json()["reversible"] is True

        # Desfaz associação -> restaura estado anterior preservando progresso pessoal (página 17)
        r_undo = client.post(f"/api/v2/bibliographic/review/{review_id}/revert", headers=admin_headers)
        assert r_undo.status_code == 200
        with database.get_db() as conn:
            assert conn.execute("SELECT current_page FROM reading_progress WHERE book_id = 'p134-tr' AND user_id = 1;").fetchone()[0] == 17

        # 4. Isolamento estrito entre usuários por fonte (`user_source_permissions`)
        bs.set_user_source_permissions(99, {1: True, 2: False})
        assoc_admin = bs.get_book_bibliographic_association("p134-a1", user_id=1, user_role="admin")
        work_id = assoc_admin["work_id"]
        admin_files = [f["id"] for ed in assoc_admin["work"]["editions"] for f in ed["files"]]
        assert "p134-priv" in admin_files

        restricted_work = bs.get_work_detail(work_id, user_id=99, user_role="reader")
        restricted_files = [f["id"] for ed in restricted_work["editions"] for f in ed["files"]]
        assert "p134-a1" in restricted_files
        assert "p134-priv" not in restricted_files

        # Usuário restrito não consegue consultar associação do livro da fonte 2
        assert bs.get_book_bibliographic_association("p134-priv", user_id=99, user_role="reader") is None

        # 5. Compatibilidade dos endpoints clássicos + Backup e validação em v14
        assert client.get("/api/books?compact=1", headers=admin_headers).status_code == 200
        assert client.get("/api/health").status_code == 200
        bak = backup_service.create_backup(custom_name="p134-test")
        bak_db = Path(bak["path"]) / "lectoria.db"
        if not bak_db.exists():
            bak_db = Path(bak["path"])
        assert bak_db.exists()
        val = backup_service.validate_backup_sqlite(bak_db)
        assert val["schema_version"] == database.SCHEMA_VERSION
    finally:
        with database.get_db() as conn:
            for bid in inserted_ids:
                conn.execute("DELETE FROM books WHERE id = ?;", (bid,))
            conn.execute("DELETE FROM user_source_permissions WHERE user_id = 99;")
            conn.execute("DELETE FROM users WHERE id = 99;")
            conn.execute("DELETE FROM library_sources WHERE id = 2;")


def test_phase134_query_performance_300_works(tmp_path, monkeypatch):
    """Mede latência das consultas principais em uma base representativa de 300 obras sem N+1."""
    perf_db = tmp_path / "perf_300.db"
    monkeypatch.setattr(config, "DB_PATH", perf_db)
    database.init_db(perf_db)

    with database.get_db(perf_db) as conn:
        cursor = conn.cursor()
        for i in range(1, 301):
            bid = f"perf-book-{i:04d}"
            cat_id = (i % 5) + 1
            cursor.execute(
                """
                INSERT INTO books (
                    id, source_id, title, author, filename, rel_path, filesize, page_count,
                    format, is_missing, publish_year, language
                ) VALUES (?, 1, ?, ?, ?, ?, 500000, 200, ?, 0, ?, 'pt');
                """,
                (
                    bid,
                    f"Tratado de Estudos {i:03d}" + (f" Vol. {(i % 3) + 1}" if i % 10 == 0 else ""),
                    f"Autor Exemplar {(i % 40) + 1}",
                    f"book_{i:04d}.pdf",
                    f"cat{cat_id}/book_{i:04d}.pdf",
                    "epub" if i % 4 == 0 else "pdf",
                    1990 + (i % 35),
                ),
            )
            if i % 6 != 0:
                cursor.execute(
                    "INSERT INTO book_categories (book_id, category_id, subcategory) VALUES (?, ?, ?);",
                    (bid, cat_id, f"Subárea {cat_id}-{(i % 3) + 1}"),
                )
        t0 = time.perf_counter()
        counts = bs.backfill_bibliographic_model_in_cursor(cursor)
        backfill_ms = (time.perf_counter() - t0) * 1000.0

    assert counts["books_processed"] == 300
    assert backfill_ms < 5000.0

    t1 = time.perf_counter()
    libs = bs.list_libraries(1, "admin")
    libs_ms = (time.perf_counter() - t1) * 1000.0

    t2 = time.perf_counter()
    works_page = bs.list_works(1, "admin", limit=36, offset=0)
    works_ms = (time.perf_counter() - t2) * 1000.0

    t3 = time.perf_counter()
    filters = bs.get_hierarchical_filters(1, "admin", category_id=1)
    filters_ms = (time.perf_counter() - t3) * 1000.0

    t4 = time.perf_counter()
    search_page = bs.list_works(1, "admin", q="Tratado de Estudos 042", limit=36)
    search_ms = (time.perf_counter() - t4) * 1000.0

    assert len(libs) >= 1
    assert works_page["total"] == 300 and len(works_page["items"]) == 36
    assert len(filters["categories"]) == 5
    assert search_page["total"] >= 1
    assert libs_ms < 200.0
    assert works_ms < 200.0
    assert filters_ms < 200.0
    assert search_ms < 200.0


def test_phase134_real_collection_regressions_acronym_authors_and_single_volume_series(test_env):
    """Regressões observadas na cópia real: siglas 'EM'/'EF' como autor e séries de 1 único volume."""
    roles = bs.parse_authors_with_roles("EM; Gilberto Freyre; EF")
    assert [n for n, _ in roles] == ["Gilberto Freyre"]
    assert bs.parse_authors_with_roles("Adobe InDesign 15.1") == []

    with database.get_db() as conn:
        for bid, title, vol in (
            ("p134r-1", "Tópicos Reais Vol. 1", "Vol. 1"),
            ("p134r-2", "Tópicos Reais Vol. 2", "Vol. 2"),
            ("p134r-3", "Livro Avulso Vol. 1", "Vol. 1"),
        ):
            conn.execute(
                """
                INSERT INTO books (id, source_id, title, author, filename, rel_path, filesize, page_count,
                                   format, is_missing, volume)
                VALUES (?, 1, ?, 'Autora Real', ?, ?, 1000, 10, 'pdf', 0, ?);
                """,
                (bid, title, f"{bid}.pdf", f"{bid}.pdf", vol),
            )
        bs.backfill_bibliographic_model_in_cursor(conn.cursor())

    names = {s["name"].lower() for s in bs.list_series(1, "admin")["items"]}
    assert any("tópicos reais" in n or "topicos reais" in n for n in names)
    assert not any("avulso" in n for n in names)


def test_phase134_numbered_titles_with_repeated_isbn_stay_separate_and_collection_name_not_author(test_env):
    """Gabaritos MED 1/2 com ISBN repetido não podem ser agrupados; 'Quimica Feltre' não é autor."""
    assert bs.titles_differ_by_number("Gabaritos MED 1 Completos", "Gabaritos MED 2 Completos")
    assert not bs.titles_differ_by_number("Dom Casmurro 2016", "Dom Casmurro")

    with database.get_db() as conn:
        for bid, title, author in (
            ("p134n-1", "Gabaritos MED 1 Completos", "Quimica Feltre"),
            ("p134n-2", "Gabaritos MED 2 Completos", "Quimica Feltre"),
        ):
            conn.execute(
                """
                INSERT INTO books (id, source_id, title, author, filename, rel_path, filesize, page_count,
                                   format, is_missing, isbn13, language)
                VALUES (?, 1, ?, ?, ?, ?, 1000, 10, 'pdf', 0, '9788535902778', 'pt');
                """,
                (bid, title, author, f"{bid}.pdf", f"{bid}.pdf"),
            )
        bs.backfill_bibliographic_model_in_cursor(conn.cursor())
        w1, w2 = [
            conn.execute("SELECT bib_work_id FROM books WHERE id = ?;", (b,)).fetchone()[0]
            for b in ("p134n-1", "p134n-2")
        ]
        assert w1 != w2
        ed1, ed2 = [
            conn.execute("SELECT edition_id FROM books WHERE id = ?;", (b,)).fetchone()[0]
            for b in ("p134n-1", "p134n-2")
        ]
        assert ed1 != ed2

    summary = bs.analyze_bibliographic_associations()
    assert summary["volume_separation"] >= 1
    assert summary["same_edition_different_file"] == 0
