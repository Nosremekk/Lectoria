"""
Testes E2E Playwright da Fase 13.6 — Página Bibliográfica da Obra (/book/:id).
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


def _write_sample_file(path: Path, fmt: str, title: str, author: str, lang: str) -> int:
    if fmt == "pdf":
        w = PdfWriter()
        w.add_blank_page(width=595, height=842)
        with open(path, "wb") as fh:
            w.write(fh)
    else:
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr("mimetype", "application/epub+zip")
            zf.writestr(
                "META-INF/container.xml",
                '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>',
            )
            zf.writestr(
                "OEBPS/content.opf",
                f'<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>{title}</dc:title><dc:creator>{author}</dc:creator><dc:language>{lang}</dc:language></metadata><manifest><item id="c1" href="ch1.xhtml" media-type="application/xhtml+xml"/></manifest><spine><itemref idref="c1"/></spine></package>',
            )
            zf.writestr("OEBPS/ch1.xhtml", "<html xmlns='http://www.w3.org/1999/xhtml'><body><p>Capítulo 1</p></body></html>")
    return path.stat().st_size


def test_phase136_e2e_work_detail_editions_series_actions_and_mobile():
    with tempfile.TemporaryDirectory(prefix="lectoria_p136_e2e_") as td:
        root = Path(td)
        books_dir = root / "books"
        data_dir = root / "data"
        backups_dir = root / "backups"
        books_dir.mkdir()
        data_dir.mkdir()
        backups_dir.mkdir()
        db_path = data_dir / "lectoria.db"

        prev_lib, prev_data, prev_db = config.LIBRARY_DIR, config.DATA_DIR, config.DB_PATH
        config.LIBRARY_DIR = books_dir
        config.DATA_DIR = data_dir
        config.DB_PATH = db_path
        try:
            database.init_db(db_path)
            with database.get_db(db_path) as conn:
                conn.execute("UPDATE library_sources SET path = ?, name = 'Biblioteca Principal' WHERE id = 1;", (str(books_dir),))
                pw_hash = auth_service.hash_password("Lectoria136!")
                conn.execute(
                    "INSERT OR REPLACE INTO users (id, username, display_name, password_hash, role, is_active) VALUES (1, 'admin', 'Admin 136', ?, 'admin', 1);",
                    (pw_hash,),
                )
                for bid, title, sub, author, fmt, isbn13, lang, pub, year, vol, desc, cat_id, subcat in [
                    ("w136-pdf", "Dom Casmurro", "Edição Comentada", "Machado de Assis; Roberto Schwarz (org.)", "pdf", "9788535902778", "pt", "Companhia das Letras", 2016, None, "Um clássico da literatura brasileira.", 2, "Literatura Brasileira"),
                    ("w136-epub", "Dom Casmurro", "Edição Comentada", "Machado de Assis; Roberto Schwarz (org.)", "epub", "9788535902778", "pt", "Companhia das Letras", 2016, None, "Um clássico da literatura brasileira.", 2, "Literatura Brasileira"),
                    ("w136-v1", "Curso de Física Vol. 1", None, "Moysés Nussenzveig", "pdf", None, "pt", "Blucher", 2013, "Vol. 1", "Mecânica.", 4, "Física"),
                    ("w136-v2", "Curso de Física Vol. 2", None, "Moysés Nussenzveig", "pdf", None, "pt", "Blucher", 2014, "Vol. 2", "Fluidos e ondas.", 4, "Física"),
                    ("w136-inc", "Apostila Sem Metadados", None, None, "pdf", None, None, None, None, None, None, None, None),
                ]:
                    sz = _write_sample_file(books_dir / f"{bid}.{fmt}", fmt, title, author or "", lang or "pt")
                    conn.execute(
                        """
                        INSERT INTO books (
                            id, source_id, title, subtitle, author, filename, rel_path, filesize, page_count,
                            format, is_missing, isbn13, language, publisher, publish_year, volume, description
                        ) VALUES (?, 1, ?, ?, ?, ?, ?, ?, 120, ?, 0, ?, ?, ?, ?, ?, ?);
                        """,
                        (bid, title, sub, author, f"{bid}.{fmt}", f"{bid}.{fmt}", sz, fmt, isbn13, lang, pub, year, vol, desc),
                    )
                    if cat_id is not None:
                        conn.execute(
                            "INSERT INTO book_categories (book_id, category_id, subcategory) VALUES (?, ?, ?);",
                            (bid, cat_id, subcat),
                        )
                bs.backfill_bibliographic_model_in_cursor(conn.cursor())
                dom_wid = conn.execute("SELECT bib_work_id FROM books WHERE id = 'w136-pdf';").fetchone()[0]
                sz_en = _write_sample_file(books_dir / "w136-en.epub", "epub", "Dom Casmurro (EN)", "Machado de Assis", "en")
                conn.execute(
                    """
                    INSERT INTO editions (id, work_id, title, publisher_name, publish_year, language, edition_label, is_translation, translator_names)
                    VALUES ('ed-e2e-en', ?, 'Dom Casmurro (English)', 'Oxford Press', 1997, 'en', '1st English Ed.', 1, 'John Gledson');
                    """,
                    (dom_wid,),
                )
                conn.execute(
                    """
                    INSERT INTO books (
                        id, source_id, title, author, filename, rel_path, filesize, page_count,
                        format, is_missing, language, publisher, publish_year, bib_work_id, edition_id
                    ) VALUES ('w136-en', 1, 'Dom Casmurro (English)', 'Machado de Assis', 'w136-en.epub', 'w136-en.epub', ?, 120, 'epub', 0, 'en', 'Oxford Press', 1997, ?, 'ed-e2e-en');
                    """,
                    (sz_en, dom_wid),
                )
                conn.execute("INSERT INTO reading_progress (user_id, book_id, current_page, total_pages, percentage) VALUES (1, 'w136-pdf', 48, 120, 40.0);")
                conn.execute("INSERT INTO collections (id, name, description, user_id) VALUES (55, 'Estudos Literários', 'Lista', 1);")
        finally:
            config.LIBRARY_DIR, config.DATA_DIR, config.DB_PATH = prev_lib, prev_data, prev_db

        port = _free_port()
        env = os.environ.copy()
        env.update(
            {
                "LECTORIA_BOOKS_DIR": str(books_dir),
                "LECTORIA_LIBRARY_DIR": str(books_dir),
                "LECTORIA_DATA_DIR": str(data_dir),
                "LECTORIA_DB_PATH": str(db_path),
                "LECTORIA_BACKUPS_DIR": str(backups_dir),
                "LECTORIA_SECURE_COOKIES": "false",
                "LECTORIA_CSP_MODE": "enforce",
            }
        )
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
            for _ in range(60):
                if proc.poll() is not None:
                    out, err = proc.communicate(timeout=2)
                    raise RuntimeError(f"uvicorn exited: {out}\n{err}")
                try:
                    with urllib.request.urlopen(f"{base}/api/health", timeout=1) as r:
                        if r.status == 200:
                            break
                except Exception:
                    time.sleep(0.2)

            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                ctx = browser.new_context(viewport={"width": 1366, "height": 900})
                page = ctx.new_page()
                page_errors = []
                console_errors = []
                page.on("pageerror", lambda e: page_errors.append(str(e)))
                page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)

                # Login
                page.goto(base + "/", wait_until="networkidle")
                page.fill("#v2-login-username", "admin")
                page.fill("#v2-login-password", "Lectoria136!")
                page.click('#v2-login-form button[type="submit"]')
                page.wait_for_selector("#v2-main", timeout=10000)

                # 1. Obra completa com múltiplas edições, progresso, favoritos, Quero ler e coleções
                page.goto(base + "/book/w136-pdf", wait_until="networkidle")
                page.wait_for_selector("h1.v2-work-title", timeout=10000)
                body_txt = page.text_content("#v2-main")
                assert "Dom Casmurro" in body_txt
                assert "Edição Comentada" in body_txt
                assert "Continuar leitura" in body_txt
                assert "Página 48" in body_txt and "40%" in body_txt
                assert "Companhia das Letras" in body_txt
                assert "9788535902778" in body_txt

                # Alternar para a segunda edição (EN)
                page.click('button[role="tab"]:has-text("1st English Ed.")')
                page.wait_for_timeout(200)
                assert "Oxford Press" in page.text_content("#v2-main")
                assert "John Gledson" in page.text_content("#v2-main")

                # Ações pessoais: Favoritar + Coleções
                page.click('button:has-text("Favoritar")')
                page.wait_for_selector('button:has-text("Favorito ✓")', timeout=5000)
                page.click('button:has-text("Coleções")')
                page.wait_for_selector(".v2-collections-panel", timeout=5000)
                page.check('.v2-collection-check input[type="checkbox"]')
                page.wait_for_timeout(300)

                # 2. Obra em série -> navegar para Vol. 2
                page.goto(base + "/book/w136-v1", wait_until="networkidle")
                page.wait_for_selector(".v2-series-volumes-grid", timeout=10000)
                page.click('button:has-text("Próximo:")')
                page.wait_for_url("**/book/w136-v2", timeout=8000)
                assert "Curso de Física Vol. 2" in page.text_content("h1.v2-work-title")

                # 3. Obra com metadados incompletos
                page.goto(base + "/book/w136-inc", wait_until="networkidle")
                inc_txt = page.text_content("#v2-main")
                assert "Autoria não informada nos metadados" in inc_txt
                assert "Nenhuma descrição bibliográfica registrada" in inc_txt

                # 4. Responsividade mobile (390x844) sem overflow horizontal
                page.set_viewport_size({"width": 390, "height": 844})
                page.goto(base + "/book/w136-pdf", wait_until="networkidle")
                page.wait_for_selector("h1.v2-work-title", timeout=10000)
                overflow = page.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
                assert overflow <= 1, f"Overflow horizontal mobile em /book/:id: {overflow}px"

                # 5. Compatibilidade com leitor existente (/reader/:id)
                page.goto(base + "/reader/w136-pdf", wait_until="domcontentloaded")
                assert page.url.endswith("/reader/w136-pdf")

                assert page_errors == [], f"Page errors: {page_errors}"
                assert console_errors == [], f"Console/CSP errors: {console_errors}"
                browser.close()
        finally:
            proc.terminate()
            proc.wait(timeout=5)
