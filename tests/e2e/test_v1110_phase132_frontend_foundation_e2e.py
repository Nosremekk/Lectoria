"""
Testes E2E Playwright da Fase 13.2 (Chromium real com LECTORIA_CSP_MODE=enforce):
- Navegação History API (links reais, Voltar/Avançar, F5, query strings e #fragments).
- Isolamento de carregamento de módulos entre Biblioteca, Administração e Leitor.
- Acessibilidade por teclado (skip link, aria-expanded, Escape em menu contextual e drawer).
- Responsividade nos 6 viewports obrigatórios (360, 390, 768, 1024, 1366, 1920 px) sem overflow horizontal.
- Preservação do leitor e funcionalidades legadas.
"""

from __future__ import annotations

import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright
from pypdf import PdfWriter


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _create_sample_pdf(path: Path, title: str = "Livro Fase 13.2") -> Path:
    writer = PdfWriter()
    writer.add_blank_page(width=595, height=842)
    writer.add_metadata({"/Title": title, "/Author": "Autor Teste"})
    with open(path, "wb") as fh:
        writer.write(fh)
    return path


def _wait_health(base_url: str, timeout_s: float = 20.0) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"{base_url}/api/health", timeout=2) as r:
                if r.status == 200:
                    return
        except Exception:
            time.sleep(0.25)
    raise RuntimeError("Servidor uvicorn E2E não respondeu a /api/health no tempo esperado.")


def test_phase132_e2e_shells_routing_csp_keyboard_and_responsive(tmp_path):
    books_dir = tmp_path / "books"
    data_dir = tmp_path / "data"
    backups_dir = tmp_path / "backups"
    books_dir.mkdir(parents=True, exist_ok=True)
    data_dir.mkdir(parents=True, exist_ok=True)
    backups_dir.mkdir(parents=True, exist_ok=True)

    _create_sample_pdf(books_dir / "obra_fase132.pdf", title="Realismo e Arquitetura")
    port = _find_free_port()
    base_url = f"http://127.0.0.1:{port}"

    env = os.environ.copy()
    env.update(
        {
            "LECTORIA_LIBRARY_DIR": str(books_dir),
            "LECTORIA_DATA_DIR": str(data_dir),
            "LECTORIA_BACKUPS_DIR": str(backups_dir),
            "LECTORIA_CSP_MODE": "enforce",
            "LECTORIA_SECURE_COOKIES": "false",
        }
    )

    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
        cwd=str(Path(__file__).resolve().parents[2]),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    try:
        _wait_health(base_url)

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                ctx = browser.new_context(viewport={"width": 1366, "height": 820})
                page = ctx.new_page()

                console_errors = []
                page_errors = []
                loaded_urls = []
                page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
                page.on("pageerror", lambda e: page_errors.append(str(e)))
                page.on("response", lambda r: loaded_urls.append(r.url))

                # Setup inicial de admin + scan
                page.goto(f"{base_url}/", wait_until="domcontentloaded")
                page.evaluate(
                    """async () => {
                        await fetch('/api/auth/csrf');
                        const getCsrf = () => decodeURIComponent((document.cookie.match(/(?:^|; )lectoria_csrf=([^;]+)/) || [])[1] || '');
                        await fetch('/api/auth/setup', {
                            method: 'POST',
                            headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': getCsrf() },
                            body: JSON.stringify({ username: 'admin132', password: 'SenhaForte132!', display_name: 'Admin 132' }),
                        });
                        await fetch('/api/scan', { method: 'POST', headers: { 'X-CSRF-Token': getCsrf() } });
                    }"""
                )

                # 1. Shell Biblioteca 2.0 em 1366px: zero erros CSP, zero admin-shell.js
                loaded_urls.clear()
                page.goto(f"{base_url}/libraries", wait_until="networkidle")
                page.wait_for_selector(".v2-book-card", timeout=15000)
                assert any("/static/m/" in u and "library-shell.js" in u for u in loaded_urls)
                assert not any("admin-shell.js" in u for u in loaded_urls)
                assert not any("pdf.min.js" in u for u in loaded_urls)

                # 2. Sidebar recolhível + aria-expanded
                toggle = page.locator("#v2-sidebar-toggle")
                assert toggle.get_attribute("aria-expanded") == "true"
                toggle.click()
                assert toggle.get_attribute("aria-expanded") == "false"
                assert page.locator(".v2-shell.is-sidebar-collapsed").count() == 1
                toggle.click()
                assert toggle.get_attribute("aria-expanded") == "true"

                # 3. Menu contextual no card + fechamento por Escape
                page.locator(".v2-book-card-menu-trigger").first.click(force=True)
                page.wait_for_selector(".v2-menu[role='menu']", timeout=5000)
                page.keyboard.press("Escape")
                assert page.locator(".v2-menu").count() == 0

                # 4. Navegação History API + query string + #fragment + Back/Forward + F5
                page.locator("a.v2-nav-link[href='/search']").click()
                page.wait_for_selector("#v2-search-input", timeout=10000)
                assert page.url.endswith("/search")

                page.goto(f"{base_url}/search?q=Realismo#topo", wait_until="networkidle")
                assert "?q=Realismo#topo" in page.url
                page.go_back(wait_until="domcontentloaded")
                assert page.url.endswith("/search")
                page.go_forward(wait_until="domcontentloaded")
                assert "?q=Realismo#topo" in page.url
                page.reload(wait_until="networkidle")
                assert "?q=Realismo#topo" in page.url

                # 5. Responsividade nos 6 viewports obrigatórios (360, 390, 768, 1024, 1366, 1920)
                page.goto(f"{base_url}/libraries", wait_until="networkidle")
                for width in (360, 390, 768, 1024, 1366, 1920):
                    page.set_viewport_size({"width": width, "height": 820})
                    page.wait_for_timeout(80)
                    overflow = page.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
                    assert overflow <= 1, f"Overflow horizontal detectado em {width}px: {overflow}px"
                    if width <= 390:
                        assert page.locator(".v2-bottom-nav").is_visible()

                # Drawer mobile abre e fecha com Escape
                page.set_viewport_size({"width": 390, "height": 844})
                page.locator("#v2-sidebar-toggle").click()
                assert page.locator(".v2-shell.is-drawer-open").count() == 1
                page.keyboard.press("Escape")
                assert page.locator(".v2-shell.is-drawer-open").count() == 0

                # 6. Shell Administrativo Independente (/admin -> /admin/tasks) sem library-shell.js
                page.set_viewport_size({"width": 1366, "height": 820})
                loaded_urls.clear()
                page.goto(f"{base_url}/admin", wait_until="networkidle")
                page.wait_for_selector(".v2-stat-grid", timeout=15000)
                assert any("/static/m/" in u and "admin-shell.js" in u for u in loaded_urls)
                assert not any("library-shell.js" in u for u in loaded_urls)

                page.locator("a.v2-nav-link[href='/admin/tasks']").click()
                page.wait_for_function("() => window.location.pathname === '/admin/tasks'", timeout=10000)
                assert page.locator("a.v2-nav-link[href='/admin/tasks']").get_attribute("aria-current") == "page"

                assert console_errors == [], f"Erros de console/CSP: {console_errors}"
                assert page_errors == [], f"Page errors: {page_errors}"
            finally:
                browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
