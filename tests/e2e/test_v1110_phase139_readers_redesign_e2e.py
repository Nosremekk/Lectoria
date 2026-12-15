"""
Testes E2E Playwright da Fase 13.9 — Reformulação Editorial dos Leitores PDF e EPUB.
Valida:
- Modo Foco (toque central e popover),
- Temas Claro / Sépia / Escuro + atenuação noturna da folha PDF (sem inversão),
- Botão Caneta na barra superior + barra ancorada + Desfazer + Fechar,
- Ocultação do indicador legado 'Pág.' em EPUB + busca textual EPUB,
- Rodapé mínimo integrado, CSP enforce e zero overflow em 360, 390, 768, 1024 e 1366px.
"""
import io
import os
import socket
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

import pytest
from pypdf import PdfWriter
from playwright.sync_api import sync_playwright


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _wait_health(base_url: str, timeout: float = 20.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"{base_url}/api/health", timeout=2) as r:
                if r.status == 200:
                    return
        except Exception:
            time.sleep(0.25)
    raise RuntimeError("Servidor E2E Fase 13.9 não ficou saudável a tempo.")


def _create_sample_pdf(path: Path) -> None:
    w = PdfWriter()
    for _ in range(3):
        w.add_blank_page(width=420, height=595)
    w.add_metadata({"/Title": "Manual Técnico 139", "/Author": "Autor 139"})
    with open(path, "wb") as fh:
        w.write(fh)


def _create_sample_epub(path: Path) -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        zf.writestr(
            "META-INF/container.xml",
            '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
            '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>',
        )
        zf.writestr(
            "OEBPS/content.opf",
            '<?xml version="1.0" encoding="utf-8"?>'
            '<package xmlns="http://www.idpf.org/2007/opf" version="3.0"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
            '<dc:title>Ensaio Editorial 139</dc:title><dc:creator>Autor EPUB</dc:creator><dc:language>pt</dc:language></metadata>'
            '<manifest><item id="ch1" href="ch1.xhtml" media-type="application/xhtml+xml"/></manifest>'
            '<spine><itemref idref="ch1"/></spine></package>',
        )
        zf.writestr(
            "OEBPS/ch1.xhtml",
            "<html><body><h1>Capítulo Primeiro</h1><p>PalavraChaveUnica139 para validação de busca textual no leitor EPUB.</p></body></html>",
        )
    path.write_bytes(buf.getvalue())


def test_phase139_unified_pdf_and_epub_readers_e2e(tmp_path):
    books_dir = tmp_path / "books"
    data_dir = tmp_path / "data"
    backups_dir = tmp_path / "backups"
    books_dir.mkdir(parents=True, exist_ok=True)
    data_dir.mkdir(parents=True, exist_ok=True)
    backups_dir.mkdir(parents=True, exist_ok=True)

    _create_sample_pdf(books_dir / "manual_139.pdf")
    _create_sample_epub(books_dir / "ensaio_139.epub")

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
            ctx = browser.new_context(viewport={"width": 1366, "height": 900})
            page = ctx.new_page()
            console_errors = []
            page_errors = []
            page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
            page.on("pageerror", lambda e: page_errors.append(str(e)))

            # Setup admin + scan + descobrir IDs
            page.goto(base_url, wait_until="domcontentloaded")
            ids = page.evaluate(
                """async () => {
                    const csrf = () => decodeURIComponent((document.cookie.match(/(?:^|; )lectoria_csrf=([^;]+)/) || [])[1] || '');
                    await fetch('/api/auth/setup', {
                        method: 'POST',
                        headers: {'Content-Type': 'application/json', 'x-csrf-token': csrf()},
                        body: JSON.stringify({username: 'admin139', password: 'Password139!', display_name: 'Admin 139'})
                    });
                    await fetch('/api/scan', {method: 'POST', headers: {'x-csrf-token': csrf()}});
                    const res = await fetch('/api/books?limit=20');
                    const data = await res.json();
                    const list = data.books || data.items || [];
                    const pdf = list.find(b => b.format === 'pdf');
                    const epub = list.find(b => b.format === 'epub');
                    return { pdfId: pdf && pdf.id, epubId: epub && epub.id };
                }"""
            )
            assert ids["pdfId"] and ids["epubId"]

            # 1. Leitor PDF: atenuação noturna ativa por padrão, popover de aparência, caneta ancorada, modo foco e 5 viewports
            page.goto(f"{base_url}/reader/{ids['pdfId']}#page=2", wait_until="domcontentloaded")
            page.wait_for_function(
                "() => document.getElementById('page-count-display')?.textContent?.trim() !== '--' && document.getElementById('page-num-input')?.value === '2'",
                timeout=20000,
            )
            assert page.evaluate("() => document.body.classList.contains('pdf-night-dim')") is True
            assert page.evaluate("() => document.getElementById('page-num-input').value") == "2"

            # Popover de aparência: alterna Sépia -> Claro -> Escuro e toggle de atenuação noturna
            page.click("#btn-reader-appearance")
            page.wait_for_selector("#reader-appearance-popover.open", timeout=5000)
            page.click("[data-reader-theme-opt='sepia']")
            assert page.evaluate("() => document.documentElement.getAttribute('data-theme')") == "sepia"
            page.click("[data-reader-theme-opt='dark']")
            page.click("#btn-pdf-night-dim")
            assert page.evaluate("() => document.body.classList.contains('pdf-night-dim')") is False
            page.click("#btn-pdf-night-dim")
            assert page.evaluate("() => document.body.classList.contains('pdf-night-dim')") is True
            page.keyboard.press("Escape")

            # Botão Caneta na barra superior + barra ancorada + Fechar
            page.click("#btn-tool-draw")
            page.wait_for_selector("#drawing-toolbar.visible, #drawing-toolbar.active", timeout=5000)
            assert page.locator("#btn-draw-undo").is_visible()
            page.click("#btn-draw-close")
            page.wait_for_timeout(150)

            # Modo Foco via popover
            page.click("#btn-reader-appearance")
            page.click("#btn-toggle-focus-mode")
            assert page.evaluate("() => document.body.classList.contains('is-focus-mode')") is True
            page.evaluate("() => document.body.classList.remove('is-focus-mode')")

            # Regressão visual: barra superior podada (<= 5 botões visíveis em .reader-right)
            vis_header_btns = page.evaluate("""() => {
                return Array.from(document.querySelectorAll('.reader-right > button')).filter(
                    (b) => window.getComputedStyle(b).display !== 'none'
                ).length;
            }""")
            assert vis_header_btns <= 5, f"Esperado <= 5 botões na barra superior PDF, encontrado {vis_header_btns}"

            # Regressão visual: contraste noturno (Suave / Médio / Alto)
            page.click("#btn-reader-appearance")
            page.wait_for_selector("#reader-appearance-popover.open", timeout=5000)
            page.click('#r-pdf-dim-level [data-dim-level="high"]')
            assert page.evaluate("() => document.body.getAttribute('data-pdf-dim')") == "high"
            page.click('#r-pdf-dim-level [data-dim-level="medium"]')
            page.keyboard.press("Escape")

            # Regressão visual: #drawing-toolbar não é cortada pelo Caderno (#annotations-drawer) no desktop
            page.click("#btn-tool-draw")
            page.wait_for_selector("#drawing-toolbar.active", timeout=5000)
            page.click("#btn-toggle-drawer")
            page.wait_for_selector("#annotations-drawer.active", timeout=5000)
            page.wait_for_timeout(150)
            close_vs_drawer = page.evaluate("""() => {
                const closeBtn = document.getElementById('btn-draw-close').getBoundingClientRect();
                const drawer = document.getElementById('annotations-drawer').getBoundingClientRect();
                return { closeRight: closeBtn.right, drawerLeft: drawer.left };
            }""")
            assert close_vs_drawer["closeRight"] <= close_vs_drawer["drawerLeft"] + 2, f"Barra de desenho cortada pelo Caderno: {close_vs_drawer}"
            page.click("#btn-close-drawer")
            page.click("#btn-draw-close")

            # Zero overflow em 360, 390, 768, 1024 e 1366px + título legível em tablet
            for vw, vh in ((360, 800), (390, 844), (768, 1024), (1024, 768), (1366, 900)):
                page.set_viewport_size({"width": vw, "height": vh})
                page.wait_for_timeout(120)
                ov = page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth")
                assert ov is False, f"Overflow horizontal no leitor PDF em {vw}x{vh}"
                if vw in (768, 1024):
                    title_w = page.evaluate("() => document.getElementById('reader-book-title').getBoundingClientRect().width")
                    assert title_w >= 115, f"Título esmagado no tablet {vw}x{vh}: width={title_w}"

            # 2. Leitor EPUB: is-epub-mode oculta controle 'Pág.', barra podada (<= 4), busca textual EPUB e zero overflow
            page.set_viewport_size({"width": 1366, "height": 900})
            page.goto(f"{base_url}/reader/{ids['epubId']}", wait_until="domcontentloaded")
            page.wait_for_selector("#epub-viewer iframe", timeout=20000)
            assert page.evaluate("() => document.body.classList.contains('is-epub-mode')") is True
            assert page.locator(".page-controls").is_visible() is False
            vis_epub_btns = page.evaluate("""() => {
                return Array.from(document.querySelectorAll('.reader-right > button')).filter(
                    (b) => window.getComputedStyle(b).display !== 'none'
                ).length;
            }""")
            assert vis_epub_btns <= 4, f"Esperado <= 4 botões na barra superior EPUB, encontrado {vis_epub_btns}"

            # Busca textual no EPUB
            page.click("#btn-toggle-pdf-search")
            page.wait_for_selector("#pdf-search-input", state="visible", timeout=5000)
            page.fill("#pdf-search-input", "PalavraChaveUnica139")
            page.keyboard.press("Enter")
            page.wait_for_function(
                "() => (document.getElementById('pdf-search-status')?.textContent || '').includes('1 /')",
                timeout=10000,
            )

            for vw, vh in ((360, 800), (390, 844), (768, 1024), (1024, 768), (1366, 900)):
                page.set_viewport_size({"width": vw, "height": vh})
                page.wait_for_timeout(120)
                ov = page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth")
                assert ov is False, f"Overflow horizontal no leitor EPUB em {vw}x{vh}"
                if vw == 390:
                    mob_ind = (page.text_content("#btn-mobile-page-indicator") or "").strip()
                    assert "/ 100" not in mob_ind and "%" in mob_ind, f"Rodapé mobile EPUB ainda exibe 1/100: {mob_ind}"

            real_console_errors = [e for e in console_errors if "Permissions policy violation: unload" not in e]
            assert page_errors == [], f"Page errors: {page_errors}"
            assert real_console_errors == [], f"Console errors: {real_console_errors}"
            browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
