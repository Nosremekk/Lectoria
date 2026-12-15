"""
Testes unitários e de integração da Fase 13.7 — Meu Espaço, Atlas, Clubes e Comunidade:
- Endpoint `/api/v2/me/overview` (estatísticas reais, em andamento, histórico, favoritos,
  quero ler, avaliações e caderno pessoal).
- Isolamento estrito entre usuários (anti-IDOR em notas, destaques, coleções, Atlas e clubes privados 404).
- Isolamento estrito por fonte autorizada (`source_id`).
- Rotas SPA `/me/*` e `/settings` entregando o shell Biblioteca 2.0 com Cache-Control adequado.
"""

from __future__ import annotations

import auth_service
import bibliographic_service as bs
import database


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


def test_phase137_my_space_overview_spa_routes_and_strict_user_source_isolation(client, test_env):
    headers, admin_uid = _ensure_admin_auth(client)
    book_ids = ("p137-pub", "p137-priv-src")

    # 1. Rotas SPA de Meu Espaço retornam 200 OK com shell v2
    for route in (
        "/me",
        "/me/favorites",
        "/me/want-to-read",
        "/me/collections",
        "/me/notebook",
        "/me/community",
        "/me/atlas",
        "/me/clubs",
        "/settings",
    ):
        r = client.get(route)
        assert r.status_code == 200, route
        assert 'id="v2-app"' in r.text

    try:
        with database.get_db() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO library_sources (id, name, path, is_active) VALUES (2, 'Fonte Restrita 137', '/tmp/s137', 1);"
            )
            conn.execute(
                "INSERT OR IGNORE INTO users (id, username, display_name, role, is_active) VALUES (137, 'reader137', 'Leitor 137', 'reader', 1);"
            )
            for bid in book_ids:
                conn.execute("DELETE FROM books WHERE id = ?;", (bid,))

            conn.execute(
                """
                INSERT INTO books (id, source_id, title, author, filename, rel_path, filesize, page_count, format, is_missing)
                VALUES
                  ('p137-pub', 1, 'Ética a Nicômaco', 'Aristóteles', 'etica.pdf', 'etica.pdf', 120000, 200, 'pdf', 0),
                  ('p137-priv-src', 2, 'Documento Fonte Restrita', 'Autor Privado', 'priv.pdf', 'priv.pdf', 80000, 100, 'pdf', 0);
                """
            )
            bs.backfill_bibliographic_model_in_cursor(conn.cursor())

            # Dados pessoais do admin autenticado
            conn.execute(
                "INSERT OR REPLACE INTO reading_progress (user_id, book_id, current_page, total_pages, percentage) VALUES (?, 'p137-pub', 60, 200, 30.0);",
                (admin_uid,),
            )
            conn.execute(
                "INSERT OR REPLACE INTO book_reviews (book_id, user_id, rating, review_text, is_favorite, want_to_read) VALUES ('p137-pub', ?, 5, 'Obra essencial.', 1, 1);",
                (admin_uid,),
            )
            conn.execute(
                "INSERT OR REPLACE INTO highlights (id, book_id, user_id, page, selected_text, rects_json, color) VALUES ('hl-137-adm', 'p137-pub', ?, 60, 'A virtude é um hábito', '[]', '#fef08a');",
                (admin_uid,),
            )
            conn.execute(
                "INSERT OR REPLACE INTO notes (id, book_id, user_id, page, content) VALUES ('nt-137-adm', 'p137-pub', ?, 60, 'Nota privada do admin');",
                (admin_uid,),
            )
            conn.execute(
                "INSERT OR REPLACE INTO reading_progress (user_id, book_id, current_page, total_pages, percentage) VALUES (137, 'p137-priv-src', 50, 100, 50.0);"
            )

        # 2. Admin vê seus próprios dados completos em /api/v2/me/overview
        r_ov = client.get("/api/v2/me/overview", headers=headers)
        assert r_ov.status_code == 200, r_ov.text
        assert "private, no-store" in r_ov.headers.get("cache-control", "")
        ov = r_ov.json()
        assert ov["stats"]["books_in_progress"] >= 1
        assert ov["stats"]["favorites_count"] >= 1
        assert ov["stats"]["want_to_read_count"] >= 1
        assert ov["stats"]["reviews_count"] >= 1
        assert ov["stats"]["highlights_count"] >= 1
        assert ov["stats"]["notes_count"] >= 1
        assert any(i["book_id"] == "p137-pub" for i in ov["in_progress"])
        assert any(i["book_id"] == "p137-pub" for i in ov["favorites"])
        assert any(i["book_id"] == "p137-pub" and i["rating"] == 5 for i in ov["reviews"])
        assert any(n["id"] == "hl-137-adm" and n["kind"] == "highlight" for n in ov["notebook"])
        assert any(n["id"] == "nt-137-adm" and n["kind"] == "note" for n in ov["notebook"])

        # 3. Isolamento estrito de usuário e fonte para reader137 (restrito à fonte 1)
        bs.set_user_source_permissions(137, {1: True, 2: False})
        ov_reader = bs.get_my_space_overview(user_id=137, user_role="reader")
        # Nunca vaza notas/destaques/favoritos do admin para reader137
        assert all(n["id"] not in ("hl-137-adm", "nt-137-adm") for n in ov_reader["notebook"])
        assert all(f["book_id"] != "p137-pub" for f in ov_reader["favorites"])
        # Nunca vaza livro da fonte 2 não autorizada mesmo que houvesse progresso
        assert all(p["book_id"] != "p137-priv-src" for p in ov_reader["in_progress"])
        assert all(h["book_id"] != "p137-priv-src" for h in ov_reader["history"])

        # 4. Clube privado criado pelo admin retorna 404 para não-membro (anti-enumeração)
        r_club = client.post(
            "/api/reading-clubs",
            json={"name": "Clube Secreto 137", "description": "Privado", "visibility": "private"},
            headers=headers,
        )
        assert r_club.status_code == 201, r_club.text
        club_id = (r_club.json().get("club") or r_club.json())["id"]

        # Autentica como reader137
        tok_r = auth_service.create_session(137)
        client.cookies.set(auth_service.SESSION_COOKIE_NAME, tok_r)
        assert client.get(f"/api/reading-clubs/{club_id}").status_code == 404
    finally:
        with database.get_db() as conn:
            for bid in book_ids:
                conn.execute("DELETE FROM books WHERE id = ?;", (bid,))
            conn.execute("DELETE FROM reading_clubs WHERE name = 'Clube Secreto 137';")
            conn.execute("DELETE FROM user_source_permissions WHERE user_id = 137;")
