"""
Testes E2E Playwright da Fase 13.5 — Início, Bibliotecas, Abas, Filtros, Busca e Responsividade.
"""

from __future__ import annotations

import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile

from playwright.sync_api import sync_playwright
from pypdf import PdfWriter

import auth_service
import bibliographic_service as bs
import config
import database


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_phase135_e2e_home_libraries_tabs_filters_search_and_mobile():
    with tempfile.TemporaryDirectory(prefix="lectoria_p135_e2e_") as td:
        root = Path(td)
        books_dir = root / "books"
        data_dir = root / "data"
        books_dir.mkdir()
        data_dir.mkdir()
        db_path = data_dir / "lectoria.db"

        prev_lib, prev_data, prev_db = config.LIBRARY_DIR, config.DATA_DIR, config.DB_PATH
        config.LIBRARY_DIR = books_dir
        config.DATA_DIR = data_dir
        config.DB_PATH = db_path
        try:
            database.init_db(db_path)
            with database.get_db(db_path) as conn:
                conn.execute("UPDATE library_sources SET path = ?, name = 'Biblioteca Principal' WHERE id = 1;", (str(books_dir),))
                pw_hash = auth_service.hash_password("Lectoria135!")
                conn.execute(
                    "INSERT OR REPLACE INTO users (id, username, display_name, password_hash, role, is_active) VALUES (1, 'admin', 'Leitor Teste', ?, 'admin', 1);",
                    (pw_hash,),
                )
                for bid, title, author, fmt, lang, vol, cat_id, subcat in [
                    ("e2e-b1", "As Leis", "Platão", "pdf", "pt", None, 1, "Filosofia Antiga"),
                    ("e2e-b2", "A República", "Platão", "epub", "pt", None, 1, "Filosofia Antiga"),
                    ("e2e-b3", "Biologia Moderna Vol. 1", "Amabis e Martho", "pdf", "pt", "Vol. 1", 4, "Biologia"),
                    ("e2e-b4", "Biologia Moderna Vol. 2", "Amabis e Martho", "pdf", "pt", "Vol. 2", 4, "Biologia"),
                    ("e2e-b5", "Capitalist Realism", "Mark Fisher", "epub", "en", None, 1, "Filosofia Contemporânea"),
                    ("e2e-b6", "Apostila Sem Categoria", "Prof. Silva", "pdf", "pt", None, None, None),
                ]:
                    fpath = books_dir / f"{bid}.{fmt}"
                    if fmt == "pdf":
                        w = PdfWriter()
                        w.add_blank_page(width=595, height=842)
                        with open(fpath, "wb") as fh:
                            w.write(fh)
                    else:
                        with zipfile.ZipFile(fpath, "w") as zf:
                            zf.writestr("mimetype", "application/epub+zip")
                            zf.writestr(
                                "META-INF/container.xml",
                                '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>',
                            )
                            zf.writestr(
                                "OEBPS/content.opf",
                                f'<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>{title}</dc:title><dc:creator>{author}</dc:creator><dc:language>{lang}</dc:language></metadata><manifest><item id="c1" href="ch1.xhtml" media-type="application/xhtml+xml"/></manifest><spine><itemref idref="c1"/></spine></package>',
                            )
                            zf.writestr("OEBPS/ch1.xhtml", "<html xmlns='http://www.w3.org/1999/xhtml'><body><p>Texto</p></body></html>")
                    fsize = fpath.stat().st_size
                    conn.execute(
                        """
                        INSERT INTO books (
                            id, source_id, title, author, filename, rel_path, filesize, page_count,
                            format, is_missing, language, volume
                        ) VALUES (?, 1, ?, ?, ?, ?, ?, 100, ?, 0, ?, ?);
                        """,
                        (bid, title, author, f"{bid}.{fmt}", f"{bid}.{fmt}", fsize, fmt, lang, vol),
                    )
                    if cat_id is not None:
                        conn.execute(
                            "INSERT INTO book_categories (book_id, category_id, subcategory) VALUES (?, ?, ?);",
                            (bid, cat_id, subcat),
                        )
                bs.backfill_bibliographic_model_in_cursor(conn.cursor())
                conn.execute("INSERT INTO reading_progress (user_id, book_id, current_page, total_pages, percentage) VALUES (1, 'e2e-b1', 35, 100, 35.0);")
        finally:
            config.LIBRARY_DIR, config.DATA_DIR, config.DB_PATH = prev_lib, prev_data, prev_db

        port = _free_port()
        env = os.environ.copy()
        env["LECTORIA_BOOKS_DIR"] = str(books_dir)
        env["LECTORIA_LIBRARY_DIR"] = str(books_dir)
        env["LECTORIA_DATA_DIR"] = str(data_dir)
        env["LECTORIA_DB_PATH"] = str(db_path)
        env["LECTORIA_SECURE_COOKIES"] = "false"
        env["LECTORIA_HOST"] = "127.0.0.1"
        env["LECTORIA_PORT"] = str(port)

        env["LECTORIA_BACKUPS_DIR"] = str(root / "backups")
        (root / "backups").mkdir(exist_ok=True)
        proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
            cwd=str(Path(__file__).resolve().parent.parent.parent),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            base = f"http://127.0.0.1:{port}"
            ready = False
            for _ in range(60):
                if proc.poll() is not None:
                    out, err = proc.communicate(timeout=2)
                    raise RuntimeError(f"uvicorn exited ({proc.returncode}): {out}\n{err}")
                try:
                    with urllib.request.urlopen(f"{base}/api/health", timeout=1) as r:
                        if r.status == 200:
                            ready = True
                            break
                except Exception:
                    time.sleep(0.2)
            assert ready, "uvicorn did not become healthy"

            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                context = browser.new_context(viewport={"width": 1366, "height": 900})
                page = context.new_page()
                console_errors = []
                page.on("pageerror", lambda err: console_errors.append(str(err)))

                # 1. Login nativo na rota /
                page.goto(base + "/", wait_until="networkidle")
                page.fill("#v2-login-username", "admin")
                page.fill("#v2-login-password", "Lectoria135!")
                page.click('#v2-login-form button[type="submit"]')
                page.wait_for_selector("#v2-main", timeout=10000)
                page.wait_for_selector(".v2-shortcuts-grid", timeout=10000)

                # 2. Nova página inicial com Continuar lendo e atalhos
                assert "Início" in page.text_content("h1.v2-page-title")
                assert "Continuar lendo" in page.text_content("#v2-main")
                assert "Explorar o acervo" in page.text_content("#v2-main")

                # 3. Bibliotecas: abas Obras, Autores, Séries, Categorias + grade/lista + ordenação
                page.click('.v2-sidebar a[href="/libraries"]')
                page.wait_for_selector('[role="tablist"]', timeout=8000)
                assert "biblioteca(s)" not in page.text_content("#v2-main").lower()

                # Alternar para Lista e voltar para Grade
                page.click('button:has-text("Lista")')
                page.wait_for_selector(".v2-book-list", timeout=5000)
                page.click('button:has-text("Grade")')
                page.wait_for_selector(".v2-book-grid", timeout=5000)

                # Filtro hierárquico + abrir obra e voltar pelo histórico preservando URL
                page.select_option('select[aria-label="Filtrar por idioma"]', "en")
                page.wait_for_timeout(300)
                assert "language=en" in page.url
                assert "Capitalist Realism" in page.text_content("#v2-main")

                page.click('.v2-book-card a.v2-book-title')
                page.wait_for_url("**/book/**", timeout=8000)
                page.go_back()
                page.wait_for_timeout(400)
                assert "language=en" in page.url

                # Navegação por abas: Autores e Séries
                page.click('button[role="tab"]:has-text("Autores")')
                page.wait_for_selector(".v2-entity-grid", timeout=8000)
                assert "Platão" in page.text_content("#v2-main")

                page.click('button[role="tab"]:has-text("Séries")')
                page.wait_for_selector(".v2-entity-grid", timeout=8000)
                assert "Biologia Moderna" in page.text_content("#v2-main")

                # 4. Busca com resultados (sem acento) e estado vazio
                page.goto(base + "/search", wait_until="networkidle")
                page.fill("#v2-search-input", "platao")
                page.press("#v2-search-input", "Enter")
                page.wait_for_timeout(500)
                assert "q=platao" in page.url
                assert "As Leis" in page.text_content("#v2-main")

                page.fill("#v2-search-input", "termo_inexistente_xyz_135")
                page.press("#v2-search-input", "Enter")
                page.wait_for_timeout(500)
                assert "Nenhum resultado" in page.text_content("#v2-main")

                # 5. Mobile (390x844): drawer de filtros acessível por teclado (Escape)
                page.set_viewport_size({"width": 390, "height": 844})
                page.goto(base + "/libraries", wait_until="networkidle")
                page.click(".v2-mobile-filter-trigger")
                page.wait_for_selector(".v2-filter-drawer", timeout=5000)
                page.keyboard.press("Escape")
                page.wait_for_timeout(200)
                assert page.locator(".v2-filter-drawer").count() == 0

                # 6. Compatibilidade com rota clássica /classic
                page.goto(base + "/classic", wait_until="domcontentloaded")
                assert page.locator("#v2-app").count() == 0

                assert console_errors == [], f"Erros JS inesperados: {console_errors}"
                browser.close()
        finally:
            proc.terminate()
            proc.wait(timeout=5)
