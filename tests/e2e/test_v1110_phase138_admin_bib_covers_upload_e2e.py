"""
Testes E2E Playwright da Fase 13.8 — Administração Definitiva, Diagnóstico Bibliográfico,
Editor Individual/Lote, Central de Capas e Upload Web (PDF + EPUB):
- Execução em Chromium headless com CSP_MODE=enforce.
- Validação em Desktop (1366x900), Tablet (768x1024) e Mobile (390x844).
- Zero erros de console/página e zero overflow horizontal.
"""

from __future__ import annotations

import io
import os
import socket
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright
from pypdf import PdfWriter


ROOT_DIR = Path(__file__).resolve().parent.parent.parent


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _make_pdf(path: Path, title: str, author: str) -> None:
    w = PdfWriter()
    w.add_blank_page(width=400, height=600)
    w.add_metadata({"/Title": title, "/Author": author})
    with open(path, "wb") as fh:
        w.write(fh)


def _make_epub(path: Path) -> None:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("mimetype", "application/epub+zip")
        zf.writestr(
            "META-INF/container.xml",
            """<?xml version="1.0"?>
            <container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
              <rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles>
            </container>""",
        )
        zf.writestr(
            "OEBPS/content.opf",
            """<?xml version="1.0" encoding="utf-8"?>
            <package xmlns="http://www.idpf.org/2007/opf" version="3.0">
              <metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
                <dc:title>EPUB E2E 138</dc:title>
                <dc:creator>Autor E2E</dc:creator>
              </metadata>
              <manifest><item id="ch1" href="ch1.xhtml" media-type="application/xhtml+xml"/></manifest>
              <spine><itemref idref="ch1"/></spine>
            </package>""",
        )
        zf.writestr("OEBPS/ch1.xhtml", "<html><body><p>Ola</p></body></html>")


@pytest.fixture(scope="module")
def p138_server(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("lectoria_p138_e2e")
    books_dir = tmp / "books"
    data_dir = tmp / "data"
    backups_dir = tmp / "backups"
    imports_dir = tmp / "imports"
    upload_samples = tmp / "samples"
    for d in (books_dir, data_dir, backups_dir, imports_dir, upload_samples):
        d.mkdir()

    _make_pdf(books_dir / "base138.pdf", "Obra Base 138", "Autor Base")
    sample_pdf = upload_samples / "upload_web_138.pdf"
    sample_epub = upload_samples / "upload_web_138.epub"
    _make_pdf(sample_pdf, "Livro Enviado Web", "Autor Web")
    _make_epub(sample_epub)

    port = _free_port()
    env = os.environ.copy()
    env.update(
        {
            "LECTORIA_LIBRARY_DIR": str(books_dir),
            "LECTORIA_DATA_DIR": str(data_dir),
            "LECTORIA_BACKUPS_DIR": str(backups_dir),
            "LECTORIA_IMPORTS_DIR": str(imports_dir),
            "LECTORIA_HOST": "127.0.0.1",
            "LECTORIA_PORT": str(port),
            "LECTORIA_CSP_MODE": "enforce",
        }
    )

    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=str(ROOT_DIR),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    base_url = f"http://127.0.0.1:{port}"
    deadline = time.time() + 25
    while time.time() < deadline:
        try:
            import urllib.request

            with urllib.request.urlopen(f"{base_url}/api/health", timeout=1) as r:
                if r.status == 200:
                    break
        except Exception:
            time.sleep(0.25)
    else:
        proc.terminate()
        raise RuntimeError("Servidor E2E Fase 13.8 não subiu a tempo.")

    yield {"base_url": base_url, "sample_pdf": str(sample_pdf), "sample_epub": str(sample_epub)}
    proc.terminate()
    try:
        proc.wait(timeout=8)
    except subprocess.TimeoutExpired:
        proc.kill()


def test_phase138_admin_shell_catalog_quality_covers_and_web_upload_e2e(p138_server):
    base_url = p138_server["base_url"]
    console_errors = []
    page_errors = []

    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": 1366, "height": 900})
        page = context.new_page()
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))

        # Setup admin
        page.goto(base_url, wait_until="networkidle")
        page.evaluate("""async () => {
            const csrf = (document.cookie.match(/lectoria_csrf=([^;]+)/) || [])[1] || '';
            await fetch('/api/auth/setup', {
                method: 'POST',
                headers: {'Content-Type': 'application/json', 'x-csrf-token': csrf},
                body: JSON.stringify({username: 'admin138', password: 'Password138!', display_name: 'Admin 138'})
            });
            await fetch('/api/scan', {method: 'POST', headers: {'x-csrf-token': csrf}});
        }""")

        # 1. Visão geral (/admin) sem ponte legada
        page.goto(f"{base_url}/admin", wait_until="networkidle")
        page.wait_for_selector(".v2-me-stats-grid", timeout=10000)
        assert "Visão geral da administração" in page.inner_text("#v2-main")
        assert "painel legado" not in page.inner_text("#v2-main").lower()

        # 2. Bibliotecas e fontes: criar destino gerenciado gravável
        page.goto(f"{base_url}/admin/libraries", wait_until="networkidle")
        page.wait_for_selector("#v2-ms-name", timeout=8000)
        page.fill("#v2-ms-name", "Importados E2E")
        page.fill("#v2-ms-sub", "e2e_uploads")
        page.click("button:has-text('Criar destino gravável')")
        page.wait_for_selector("text=Importados E2E", timeout=8000)

        # 3. Upload web real de PDF + EPUB em /admin/imports
        page.goto(f"{base_url}/admin/imports", wait_until="networkidle")
        page.wait_for_selector("#v2-upload-file-input", state="attached", timeout=8000)
        page.set_input_files("#v2-upload-file-input", [p138_server["sample_pdf"], p138_server["sample_epub"]])
        page.wait_for_selector("button:has-text('Abrir obra')", timeout=15000)

        # 4. Qualidade dos metadados (/admin/quality)
        page.goto(f"{base_url}/admin/quality", wait_until="networkidle")
        page.wait_for_selector("text=Sem classificação", timeout=8000)

        # 5. Catálogo bibliográfico (/admin/catalog): editar e reverter
        page.goto(f"{base_url}/admin/catalog", wait_until="networkidle")
        page.wait_for_selector("button:has-text('Editar')", timeout=8000)
        page.locator("button:has-text('Editar')").first.click()
        page.wait_for_selector("#ed-title", timeout=8000)
        page.fill("#ed-title", "Título Editado E2E 138")
        page.click("button:has-text('Salvar alterações')")
        page.wait_for_selector("text=Título Editado E2E 138", timeout=8000)
        page.wait_for_selector("button:has-text('Reverter')", timeout=8000)
        page.locator("button:has-text('Reverter')").first.click()
        page.wait_for_timeout(400)

        # 6. Capas, Tarefas, Usuários e Diagnóstico
        for route in ("/admin/covers", "/admin/tasks", "/admin/users", "/admin/diagnostics"):
            page.goto(f"{base_url}{route}", wait_until="networkidle")
            page.wait_for_timeout(250)

        # 7. Responsividade em Tablet (768x1024) e Mobile (390x844)
        for vw, vh in ((768, 1024), (390, 844)):
            page.set_viewport_size({"width": vw, "height": vh})
            for route in ("/admin", "/admin/quality", "/admin/imports", "/admin/diagnostics"):
                page.goto(f"{base_url}{route}", wait_until="networkidle")
                page.wait_for_timeout(250)
                overflow_info = page.evaluate("""() => {
                    const sw = document.documentElement.scrollWidth;
                    const iw = window.innerWidth;
                    if (sw <= iw) return { overflow: false, sw, iw, culprits: [] };
                    const culprits = [];
                    for (const el of document.querySelectorAll('*')) {
                        const r = el.getBoundingClientRect();
                        if (r.right > iw + 1) culprits.push({ tag: el.tagName, cls: el.className, right: Math.round(r.right), w: Math.round(r.width) });
                    }
                    return { overflow: true, sw, iw, culprits: culprits.slice(0, 8) };
                }""")
                assert overflow_info["overflow"] is False, f"Overflow horizontal em {route} ({vw}x{vh}): {overflow_info}"

        assert console_errors == [], f"Console errors: {console_errors}"
        assert page_errors == [], f"Page errors: {page_errors}"
        browser.close()
