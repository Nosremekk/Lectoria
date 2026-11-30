"""
Testes unitários e de integração da Fase 13.5 — Início, Bibliotecas e Busca.
"""

from __future__ import annotations

import auth_service
import bibliographic_service as bs
import config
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


def test_phase135_root_and_classic_routes_and_classic_indesign_sanitization(client, test_env):
    headers, _ = _ensure_admin_auth(client)

    # / agora entrega o shell Biblioteca 2.0; /classic preserva a interface clássica
    r_root = client.get("/")
    assert r_root.status_code == 200
    assert 'id="v2-app"' in r_root.text
    assert f'data-app-version="{config.APP_VERSION}"' in r_root.text

    r_classic = client.get("/classic")
    assert r_classic.status_code == 200
    assert f'/static/js/app.js?v={config.APP_VERSION}' in r_classic.text

    # Adobe InDesign não deve mais aparecer como autor na API clássica (/api/books)
    try:
        with database.get_db() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO books (
                    id, source_id, title, author, filename, rel_path, filesize, page_count, format, is_missing
                ) VALUES ('p135-indesign', 1, 'Biologia III', 'Adobe InDesign 15.1 (Windows)', 'bio3.pdf', 'bio3.pdf', 1000, 20, 'pdf', 0);
                """
            )
        r_books = client.get("/api/books?compact=1", headers=headers)
        assert r_books.status_code == 200
        found = [b for b in r_books.json()["books"] if b["id"] == "p135-indesign"]
        assert len(found) == 1
        assert found[0]["author"] is None
    finally:
        with database.get_db() as conn:
            conn.execute("DELETE FROM books WHERE id = 'p135-indesign';")


def test_phase135_home_feed_dedup_user_isolation_search_and_filters(client, test_env):
    headers, admin_uid = _ensure_admin_auth(client)
    inserted = ("p135-cont", "p135-wtr", "p135-rec", "p135-red", "p135-en", "p135-priv")

    try:
        with database.get_db() as conn:
            conn.execute("INSERT OR IGNORE INTO library_sources (id, name, path, is_active) VALUES (2, 'Fonte Privada 135', '/tmp/s135', 1);")
            conn.execute("INSERT OR IGNORE INTO users (id, username, display_name, role, is_active) VALUES (135, 'reader135', 'Leitor 135', 'reader', 1);")
            for bid in inserted:
                conn.execute("DELETE FROM books WHERE id = ?;", (bid,))

            rows = [
                ("p135-cont", 1, "As Leis", "Platão", "leis.pdf", "leis.pdf", 2000, 300, "pdf", "pt", "9788572837217"),
                ("p135-wtr", 1, "A República", "Platão", "rep.epub", "rep.epub", 1800, 280, "epub", "pt", None),
                ("p135-rec", 1, "Crítica da Razão Pura", "Immanuel Kant", "kant.pdf", "kant.pdf", 2500, 500, "pdf", "pt", None),
                ("p135-red", 1, "O Estrangeiro", "Albert Camus", "camus.epub", "camus.epub", 1500, 140, "epub", "pt", None),
                ("p135-en", 1, "Capitalist Realism", "Mark Fisher", "fisher.epub", "fisher.epub", 1200, 100, "epub", "en", None),
                ("p135-priv", 2, "Obra Privada Restrita", "Autor Secreto", "sec.pdf", "sec.pdf", 1000, 50, "pdf", "pt", None),
            ]
            for r in rows:
                conn.execute(
                    """
                    INSERT INTO books (
                        id, source_id, title, author, filename, rel_path, filesize, page_count,
                        format, is_missing, language, isbn13
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?);
                    """,
                    r,
                )
            conn.execute("INSERT OR IGNORE INTO book_categories (book_id, category_id, subcategory) VALUES ('p135-cont', 1, 'Filosofia Antiga');")
            conn.execute("INSERT OR IGNORE INTO book_categories (book_id, category_id, subcategory) VALUES ('p135-rec', 1, 'Filosofia Moderna');")
            bs.backfill_bibliographic_model_in_cursor(conn.cursor())

            # Progresso real e Quero ler do admin autenticado
            conn.execute("INSERT OR REPLACE INTO reading_progress (user_id, book_id, current_page, total_pages, percentage) VALUES (?, 'p135-cont', 90, 300, 30.0);", (admin_uid,))
            conn.execute("INSERT OR REPLACE INTO book_reviews (book_id, user_id, is_favorite, want_to_read) VALUES ('p135-wtr', ?, 1, 1);", (admin_uid,))

        # 1. Home feed para admin: sem repetição entre seções e com atalhos reais
        r_home = client.get("/api/v2/home", headers=headers)
        assert r_home.status_code == 200
        home = r_home.json()
        cont_ids = {w["id"] for w in home["continue_reading"]}
        wtr_ids = {w["id"] for w in home["want_to_read"]}
        rec_ids = {w["id"] for w in home["recently_added"]}
        red_ids = {w["id"] for w in home["rediscover"]}

        assert any(w["primary_book_id"] == "p135-cont" and w["progress_percent"] == 30.0 for w in home["continue_reading"])
        assert any(w["primary_book_id"] == "p135-wtr" for w in home["want_to_read"])
        # Zero repetição de obras entre seções!
        assert cont_ids.isdisjoint(wtr_ids)
        assert cont_ids.isdisjoint(rec_ids)
        assert cont_ids.isdisjoint(red_ids)
        assert wtr_ids.isdisjoint(rec_ids)
        assert home["explore_shortcuts"]["works"] >= 6

        # 2. Isolamento entre usuários: reader135 restrito à fonte 1 NÃO vê progresso do admin nem p135-priv
        bs.set_user_source_permissions(135, {1: True, 2: False})
        home_r = bs.get_home_feed(135, "reader")
        assert home_r["continue_reading"] == []
        assert home_r["want_to_read"] == []
        all_r_books = {
            w["primary_book_id"]
            for sec in ("continue_reading", "want_to_read", "recently_added", "rediscover")
            for w in home_r[sec]
        }
        assert "p135-priv" not in all_r_books

        # 3. Busca unificada insensível a acentos ("critica razao", "platao", ISBN)
        r_search = client.get("/api/v2/search?q=critica+razao", headers=headers)
        assert r_search.status_code == 200
        s_data = r_search.json()
        assert any(w["primary_book_id"] == "p135-rec" for w in s_data["works"]["items"])

        r_search_pl = client.get("/api/v2/search?q=platao", headers=headers)
        assert r_search_pl.status_code == 200
        assert any("Platão" in a["name"] for a in r_search_pl.json()["authors"])

        r_search_isbn = client.get("/api/v2/search?q=9788572837217", headers=headers)
        assert r_search_isbn.status_code == 200
        assert any(w["primary_book_id"] == "p135-cont" for w in r_search_isbn.json()["works"]["items"])

        # 4. Ordenação por autor, filtro por idioma e filtro por estado de leitura
        r_lang = client.get("/api/v2/works?language=en", headers=headers)
        assert r_lang.status_code == 200
        assert any(w["primary_book_id"] == "p135-en" for w in r_lang.json()["items"])
        assert not any(w["primary_book_id"] == "p135-cont" for w in r_lang.json()["items"])

        r_reading = client.get("/api/v2/works?reading_status=reading", headers=headers)
        assert r_reading.status_code == 200
        assert any(w["primary_book_id"] == "p135-cont" for w in r_reading.json()["items"])

        r_sort_author = client.get("/api/v2/works?sort=author&limit=36", headers=headers)
        assert r_sort_author.status_code == 200
        assert len(r_sort_author.json()["items"]) >= 5

        r_filters = client.get("/api/v2/filters", headers=headers)
        assert r_filters.status_code == 200
        fj = r_filters.json()
        assert any(l["code"] == "en" for l in fj["languages"])
        assert any(f["format"] == "epub" for f in fj["formats"])
    finally:
        with database.get_db() as conn:
            for bid in inserted:
                conn.execute("DELETE FROM books WHERE id = ?;", (bid,))
            conn.execute("DELETE FROM user_source_permissions WHERE user_id = 135;")
            conn.execute("DELETE FROM users WHERE id = 135;")
            conn.execute("DELETE FROM library_sources WHERE id = 2;")
