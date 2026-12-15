"""
Testes unitários e de integração da Fase 13.2 — Design System e Fundação Frontend da Biblioteca 2.0:
- Entrega dos 3 shells independentes (`/`, `/libraries`, `/admin`, `/reader/{id}`).
- Autorização administrativa server-side em `/admin` e `/admin/*` (401 anônimo, 403 usuário comum, 200 admin).
- Precedência absoluta de `/api/*` e `/static/*` (rotas inexistentes da API retornam 404 JSON, nunca HTML).
- Versionamento transitivo de ES Modules e `@import` CSS (`/static/m/<tree_hash>/...`) com `immutable`,
  invalidação automática ao alterar módulo transitivo mantendo `APP_VERSION` inalterada, e `no-cache` para hash obsoleto.
- Isolamento de módulos, compatibilidade com CSP enforce (zero inline handlers/eval) e ausência de `&amp;` indevido.
"""

from __future__ import annotations

from pathlib import Path
import re

from fastapi.testclient import TestClient
from pypdf import PdfWriter

import auth_service
import config
from http_cache_service import AssetManifest
import main


def _make_sample_pdf(path: Path) -> Path:
    w = PdfWriter()
    w.add_blank_page(width=595, height=842)
    with open(path, "wb") as fh:
        w.write(fh)
    return path


def _login(client: TestClient, username: str, password: str, role: str = "admin") -> dict:
    client.get("/")
    csrf = client.cookies.get("lectoria_csrf", "")
    r = client.post(
        "/api/auth/setup",
        json={"username": username, "password": password, "display_name": username},
        headers={"X-CSRF-Token": csrf},
    )
    if r.status_code == 403:
        try:
            auth_service.create_user(username=username, password=password, display_name=username, role=role)
        except auth_service.UserAlreadyExistsError:
            pass
        lr = client.post(
            "/api/auth/login",
            json={"username": username, "password": password},
            headers={"X-CSRF-Token": csrf},
        )
        assert lr.status_code == 200, lr.text
    csrf = client.cookies.get("lectoria_csrf", csrf)
    return {"X-CSRF-Token": csrf}


def test_phase132_three_shells_admin_rbac_api_precedence_and_deep_links(test_env):
    _make_sample_pdf(test_env["library_dir"] / "fundacao132.pdf")

    with TestClient(main.app) as client:
        # 1. Precedência absoluta de /api/* (rota inexistente retorna 404 JSON, nunca HTML)
        r_api_404 = client.get("/api/rota-que-nao-existe-132")
        assert r_api_404.status_code == 404
        assert "application/json" in r_api_404.headers.get("content-type", "")

        # 2. Rota inexistente fora dos shells retorna 404
        r_unknown = client.get("/pagina-desconhecida-132")
        assert r_unknown.status_code == 404

        # 3. Setup admin + scan
        admin_headers = _login(client, "admin132", "AdminForte132!", role="admin")
        client.post("/api/scan", headers=admin_headers)
        books = client.get("/api/books?compact=1").json()["books"]
        book_id = books[0]["id"]

        # 4. Shell da Biblioteca 2.0 (`/libraries`, `/book/{id}`, `/search`, `/me/atlas`, `/settings`)
        for route in ("/libraries", f"/book/{book_id}", "/search", "/me/atlas", "/me/clubs", "/settings"):
            res = client.get(route)
            assert res.status_code == 200, route
            html = res.text
            assert "/static/m/" in html and "library-shell.js" in html
            assert "admin-shell.js" not in html  # isolamento de módulos

        # 5. Shell Administrativo Independente (`/admin`, `/admin/tasks`) para admin
        r_adm = client.get("/admin")
        assert r_adm.status_code == 200
        assert "private, no-store" in r_adm.headers.get("cache-control", "")
        assert "Cookie" in r_adm.headers.get("vary", "")
        assert "/static/m/" in r_adm.text and "admin-shell.js" in r_adm.text
        assert "library-shell.js" not in r_adm.text

        r_adm_tasks = client.get("/admin/tasks")
        assert r_adm_tasks.status_code == 200

        # 6. Compatibilidade com deep link do leitor (`/reader.html?id=...` -> 307 /reader/{id})
        r_rd_alias = client.get(f"/reader.html?id={book_id}", follow_redirects=False)
        assert r_rd_alias.status_code == 307
        assert r_rd_alias.headers.get("location") == f"/reader/{book_id}"

        r_rd = client.get(f"/reader/{book_id}")
        assert r_rd.status_code == 200
        assert "reader.js" in r_rd.text
        assert "admin-shell.js" not in r_rd.text

        # 7. Logout + usuário comum bloqueado no shell administrativo (403) e anônimo (401)
        client.post("/api/auth/logout", headers=admin_headers)
        assert client.get("/admin").status_code == 401
        assert client.get("/admin/users").status_code == 401

        _login(client, "reader132", "ReaderForte132!", role="user")
        assert client.get("/admin").status_code == 403
        assert client.get("/admin/tasks").status_code == 403
        # Usuário comum continua acessando a biblioteca normalmente
        assert client.get("/libraries").status_code == 200


def test_phase132_transitive_es_module_versioning_and_invalidation_without_version_bump(tmp_path):
    # Cria árvore estática isolada simulando static/js/v2 e static/css/v2
    static_dir = tmp_path / "static"
    (static_dir / "js" / "v2" / "core").mkdir(parents=True)
    (static_dir / "css" / "v2").mkdir(parents=True)
    entry_js = static_dir / "js" / "v2" / "library-shell.js"
    dep_js = static_dir / "js" / "v2" / "core" / "http.js"
    css_tok = static_dir / "css" / "v2" / "tokens.css"
    html_file = static_dir / "library-v2.html"

    entry_js.write_text('import { x } from "./core/http.js"; console.log(x);', encoding="utf-8")
    dep_js.write_text("export const x = 1;", encoding="utf-8")
    css_tok.write_text(":root { --v2-bg-canvas: #161413; }", encoding="utf-8")
    html_file.write_text(
        '<html><head><link rel="stylesheet" href="/static/css/v2/tokens.css"></head>'
        '<body><script type="module" src="/static/js/v2/library-shell.js"></script></body></html>',
        encoding="utf-8",
    )

    manifest = AssetManifest(static_dir)
    h1 = manifest.get_v2_tree_hash()
    html1, etag1 = manifest.render_html(html_file, "1.10.0")
    assert f"/static/m/{h1}/js/v2/library-shell.js".encode() in html1
    assert f"/static/m/{h1}/css/v2/tokens.css".encode() in html1

    # Modifica APENAS o módulo transitivo `core/http.js` mantendo APP_VERSION="1.10.0" inalterada!
    dep_js.write_text("export const x = 2; // changed", encoding="utf-8")
    h2 = manifest.get_v2_tree_hash()
    html2, etag2 = manifest.render_html(html_file, "1.10.0")
    assert h2 != h1
    assert etag2 != etag1
    assert f"/static/m/{h2}/js/v2/library-shell.js".encode() in html2


def test_phase132_transitive_static_cache_headers_and_csp_cleanliness():
    with TestClient(main.app) as client:
        tree_hash = main.asset_manifest.get_v2_tree_hash()

        # Módulo transitivo com tree_hash atual -> immutable + ETag + 304
        url_ok = f"/static/m/{tree_hash}/js/v2/core/router.js"
        r1 = client.get(url_ok)
        assert r1.status_code == 200
        assert "immutable" in r1.headers.get("cache-control", "")
        etag = r1.headers.get("etag")
        assert etag
        r304 = client.get(url_ok, headers={"If-None-Match": etag})
        assert r304.status_code == 304

        # CSS transitivo (@import) com tree_hash atual -> immutable
        r_css = client.get(f"/static/m/{tree_hash}/css/v2/tokens.css")
        assert r_css.status_code == 200
        assert "immutable" in r_css.headers.get("cache-control", "")

        # Hash obsoleto -> retorna 410 Gone + no-store (impede mistura silenciosa de gerações incompatíveis)
        r_stale = client.get("/static/m/000000000000/js/v2/core/router.js")
        assert r_stale.status_code == 410
        assert "no-store" in r_stale.headers.get("cache-control", "")
        assert r_stale.headers.get("x-lectoria-asset-stale") == "1"

        # Path traversal bloqueado
        assert client.get(f"/static/m/{tree_hash}/js/v2/../../index.html").status_code == 404

    # Auditoria estática dos novos shells e módulos v2: zero inline handlers, zero eval, zero &amp; indevido
    repo = Path(__file__).resolve().parents[1]
    for fpath in [repo / "static" / "library-v2.html", repo / "static" / "admin.html", *(repo / "static" / "js" / "v2").rglob("*.js")]:
        txt = fpath.read_text(encoding="utf-8")
        assert "eval(" not in txt, fpath
        assert not re.search(r'\bon(?:click|submit|change|input)\s*=\s*["\']', txt, flags=re.IGNORECASE), fpath
        assert "&amp;" not in txt, f"Ampersand encontrado em {fpath}"
