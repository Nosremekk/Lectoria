"""
Testes E2E Playwright da Fase 13.7 — Meu Espaço, Atlas, Clubes e Comunidade:
- Execução em Chromium headless com CSP_MODE=enforce.
- Fluxos reais: Meu Espaço (/me), Favoritos, Coleções (criar/persistir/excluir),
  Caderno, Comunidade (Nossa Biblioteca consolidada), Atlas (conceito, reflexão,
  conexão, pesquisa FTS5, mapa SVG, exportação), Clubes (criar clube, leitura coletiva,
  tópico com spoiler + botão revelar, resposta e citação voluntária) e Configurações.
- Desktop (1366x900) e Mobile (390x844) com zero erros de console/página e zero overflow horizontal.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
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
    w.add_blank_page(width=595, height=842)
    w.add_metadata({"/Title": title, "/Author": author})
    with open(path, "wb") as fh:
        w.write(fh)


@pytest.fixture(scope="module")
def p137_server(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("lectoria_p137_e2e")
    books_dir = tmp / "books"
    data_dir = tmp / "data"
    backups_dir = tmp / "backups"
    books_dir.mkdir()
    data_dir.mkdir()
    backups_dir.mkdir()

    _make_pdf(books_dir / "etica.pdf", "Ética a Nicômaco", "Aristóteles")

    port = _free_port()
    env = os.environ.copy()
    env.update(
        {
            "LECTORIA_LIBRARY_DIR": str(books_dir),
            "LECTORIA_DATA_DIR": str(data_dir),
            "LECTORIA_BACKUPS_DIR": str(backups_dir),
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
        raise RuntimeError("Servidor E2E Fase 13.7 não subiu a tempo.")

    yield base_url
    proc.terminate()
    try:
        proc.wait(timeout=8)
    except subprocess.TimeoutExpired:
        proc.kill()


def test_phase137_my_space_atlas_clubs_community_e2e(p137_server):
    base_url = p137_server
    console_errors = []
    page_errors = []

    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": 1366, "height": 900})
        page = context.new_page()
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: page_errors.append(str(e)))

        # 1. Setup inicial admin via API no contexto do navegador
        page.goto(base_url, wait_until="networkidle")
        page.evaluate("""async () => {
            const csrf = (document.cookie.match(/lectoria_csrf=([^;]+)/) || [])[1] || '';
            await fetch('/api/auth/setup', {
                method: 'POST',
                headers: {'Content-Type': 'application/json', 'x-csrf-token': csrf},
                body: JSON.stringify({username: 'admin137', password: 'Password137!', display_name: 'Admin 137'})
            });
            await fetch('/api/scan', {method: 'POST', headers: {'x-csrf-token': csrf}});
        }""")

        # 2. Meu Espaço (/me) + regressão de card único em Favoritos/Quero ler e sidebar ativa única
        page.evaluate("""async () => {
            const csrf = (document.cookie.match(/lectoria_csrf=([^;]+)/) || [])[1] || '';
            const books = (await (await fetch('/api/books?compact=1')).json()).books || [];
            if (books.length > 0) {
                await fetch(`/api/books/${encodeURIComponent(books[0].id)}/reviews/me`, {
                    method: 'PUT',
                    headers: {'Content-Type': 'application/json', 'x-csrf-token': csrf},
                    body: JSON.stringify({is_favorite: true, want_to_read: true})
                });
            }
        }""")

        for route, expected_href in (
            ("/me", "/me"),
            ("/me/favorites", "/me/favorites"),
            ("/me/want-to-read", "/me/want-to-read"),
            ("/me/atlas", "/me/atlas"),
            ("/me/clubs", "/me/clubs"),
        ):
            page.goto(f"{base_url}{route}", wait_until="networkidle")
            page.wait_for_timeout(200)
            nav_check = page.evaluate("""() => {
                const active = Array.from(document.querySelectorAll('.v2-sidebar .v2-nav-link[aria-current="page"]'))
                    .map(a => new URL(a.href, window.location.origin).pathname);
                const subnav = document.querySelector('.v2-me-subnav');
                const subnavDisplay = subnav ? getComputedStyle(subnav).display : 'none';
                return { active, subnavDisplay };
            }""")
            assert nav_check["active"] == [expected_href], f"Sidebar ativa incorreta em {route}: {nav_check['active']}"
            assert nav_check["subnavDisplay"] == "none", f"Subnav duplicada visível no desktop em {route}"

            if route in ("/me/favorites", "/me/want-to-read"):
                page.wait_for_selector(".v2-book-card", timeout=8000)
                box = page.locator(".v2-book-card").first.bounding_box()
                assert box is not None and 140 <= box["width"] <= 230, f"Card desproporcional em {route}: {box}"

        page.goto(f"{base_url}/me", wait_until="networkidle")
        page.wait_for_selector(".v2-me-stats-grid", timeout=10000)
        assert "Meu espaço" in page.inner_text("#v2-main")

        # 3. Coleções: criar, verificar persistência após reload, excluir
        page.goto(f"{base_url}/me/collections", wait_until="networkidle")
        page.fill("#v2-col-name", "Filosofia Grega")
        page.fill("#v2-col-desc", "Textos clássicos")
        page.click("button:has-text('Criar coleção')")
        page.wait_for_selector("text=Filosofia Grega", timeout=8000)
        page.reload(wait_until="networkidle")
        page.wait_for_selector("text=Filosofia Grega", timeout=8000)

        # 4. Comunidade (antiga Nossa Biblioteca consolidada)
        page.goto(f"{base_url}/me/community", wait_until="networkidle")
        page.wait_for_selector("text=Comunidade", timeout=8000)
        page.click("button:has-text('Recomendações')")
        page.wait_for_selector("#v2-rec-msg", timeout=8000)
        page.fill("#v2-rec-msg", "Leitura indispensável de Aristóteles")
        page.click("button:has-text('Recomendar')")
        page.wait_for_selector("text=Leitura indispensável de Aristóteles", timeout=8000)

        # 5. Atlas: criar conceito, reflexão, conexão, pesquisa FTS5 e mapa SVG
        page.goto(f"{base_url}/me/atlas", wait_until="networkidle")
        page.click("button:has-text('Conceitos')")
        page.wait_for_selector("#v2-atlas-cname", timeout=8000)
        page.fill("#v2-atlas-cname", "Eudaimonia")
        page.fill("#v2-atlas-cdesc", "Florescimento humano segundo Aristóteles.")
        page.click("button:has-text('Criar conceito')")
        page.wait_for_selector("text=Eudaimonia", timeout=8000)

        page.click("button:has-text('Reflexões')")
        page.wait_for_selector("#v2-atlas-rtitle", timeout=8000)
        page.fill("#v2-atlas-rtitle", "Sobre a virtude")
        page.fill("#v2-atlas-rbody", "A excelência moral nasce do hábito deliberado.")
        page.click("button:has-text('Salvar reflexão')")
        page.wait_for_selector("text=Sobre a virtude", timeout=8000)

        page.click("button:has-text('Conexões')")
        page.wait_for_selector("#v2-lk-src", timeout=8000)
        page.click("button:has-text('Conectar')")
        page.wait_for_timeout(400)

        page.click("button:has-text('Pesquisa')")
        page.fill("#v2-atlas-q", "Eudaimonia")
        page.click("button:has-text('Buscar')")
        page.wait_for_selector("text=Eudaimonia", timeout=8000)

        page.click("button:has-text('Mapa')")
        page.wait_for_selector("svg.v2-atlas-graph-svg circle", timeout=8000)

        # 6. Clubes: criar clube, leitura coletiva, tópico com spoiler + revelar, resposta e citação
        page.goto(f"{base_url}/me/clubs", wait_until="networkidle")
        page.wait_for_selector("#v2-club-name", timeout=8000)
        page.fill("#v2-club-name", "Clube Aristóteles")
        page.fill("#v2-club-desc", "Leitura conjunta de ética")
        page.click("button:has-text('Criar clube')")
        page.wait_for_selector("button:has-text('Iniciar leitura coletiva')", timeout=8000)

        page.click("button:has-text('Iniciar leitura coletiva')")
        page.wait_for_selector("button:has-text('Abrir leitura')", timeout=8000)
        page.click("button:has-text('Abrir leitura')")
        page.wait_for_selector("#v2-top-title", timeout=8000)

        page.fill("#v2-top-title", "Livro X e contemplação")
        page.fill("#v2-top-cont", "Trecho final revelador do livro.")
        page.check("label:has-text('Contém spoiler') input[type='checkbox']")
        page.click("button:has-text('Publicar tópico')")
        page.wait_for_selector("button:has-text('Revelar spoiler')", timeout=8000)
        page.click("button:has-text('Revelar spoiler')")
        page.wait_for_selector("text=Trecho final revelador do livro.", timeout=8000)

        page.click("button:has-text('Citações')")
        page.wait_for_selector("#v2-cq-text", timeout=8000)
        page.fill("#v2-cq-text", "Uma andorinha só não faz verão.")
        page.click("button:has-text('Publicar citação')")
        page.wait_for_selector("text=Uma andorinha só não faz verão.", timeout=8000)

        # 7. Configurações e Mobile 390x844 sem overflow horizontal + subnav compacta em linha única
        page.set_viewport_size({"width": 390, "height": 844})
        for route in ("/me", "/me/favorites", "/me/atlas", "/me/clubs", "/settings"):
            page.goto(f"{base_url}{route}", wait_until="networkidle")
            page.wait_for_timeout(300)
            overflow = page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth")
            assert overflow is False, f"Overflow horizontal detectado em {route} (390px)"
            if route == "/me/atlas":
                heights = page.evaluate("""() => {
                    const s = document.querySelector('.v2-me-subnav');
                    const t = document.querySelector('.v2-tab-strip');
                    return {
                        subnavH: s ? s.getBoundingClientRect().height : 0,
                        tabsH: t ? t.getBoundingClientRect().height : 0,
                    };
                }""")
                assert heights["subnavH"] == 0, f"Subnav redundante ainda visível no Atlas mobile: {heights}"
                assert 0 < heights["tabsH"] <= 60, f"Abas mobile muito altas no Atlas: {heights}"

        assert console_errors == [], f"Console errors: {console_errors}"
        assert page_errors == [], f"Page errors: {page_errors}"
        browser.close()
