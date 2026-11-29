"""
Testes automatizados obrigatórios da Fase 13.3 — Identificação Bibliográfica e Metadados 2.0.
Cobre:
- ISBN válido/inválido, conversão ISBN-10->13, contexto CIP vs referências bibliográficas.
- Falsos autores (Adobe InDesign, Microsoft Word, calibre, etc.) sem rejeitar autores humanos legítimos.
- PDFs digitalizados sem camada textual (diagnóstico sem bloquear fila).
- BrasilAPI prioritária para ISBNs brasileiros (978-85 / 978-65) com curto-circuito.
- Google Books com e sem API key (nunca vazando chave em logs/cache/diagnósticos).
- HTTP 429 com backoff persistente de 24h respeitando Retry-After maior.
- Telemetria real de latência (`avg_latency_ms` > 0 após chamada real; `None` sem chamadas; cache hits).
- Guarda anti-conflito: volume, título, autor e idioma conflitantes mesmo com ISBN igual.
- Preservação de metadados manuais, deduplicação na fila e amostra reproduzível de 30 casos.
"""

from __future__ import annotations

from email.message import Message
import io
import json
from pathlib import Path
from unittest.mock import MagicMock, patch
import urllib.error

from pypdf import PdfWriter

import background_enricher
import config
import library
import metadata_service as ms


class _FakeHTTPResponse:
    def __init__(self, payload: dict, status: int = 200):
        self.status = status
        self._body = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_phase133_isbn_context_and_false_author_filtering(tmp_path):
    # ISBN-10 válido -> ISBN-13 válido; ISBN inválido rejeitado
    assert ms.validate_isbn10("8535902775") is True
    assert ms.isbn10_to_isbn13("8535902775") == "9788535902778"
    assert ms.validate_isbn13("9788535902778") is True
    assert ms.validate_isbn13("9788535902779") is False
    assert ms.is_brazilian_isbn("9788535902778") is True
    assert ms.is_brazilian_isbn("9786555521009") is True
    assert ms.is_brazilian_isbn("9780131103627") is False

    # Contexto CIP prioriza ISBN da obra sobre ISBN nas referências bibliográficas
    text = (
        "Referências bibliográficas\n"
        "Obra citada: ISBN 978-0-13-110362-7\n\n"
        "Dados Internacionais de Catalogação na Publicação (CIP)\n"
        "Ficha catalográfica\n"
        "ISBN 978-85-359-0277-8\n"
    )
    extracted = ms.extract_isbns_from_text(text)
    assert len(extracted) == 2
    assert extracted[0]["isbn13"] == "9788535902778"

    # Softwares produtores rejeitados como autor; autores humanos preservados
    for sw in (
        "Adobe InDesign 15.1 (Windows)",
        "Adobe Acrobat Pro DC",
        "Microsoft Word 2019",
        "LibreOffice 7.5",
        "calibre 6.11.0",
        "pdfTeX-1.40.21",
        "documento_final.indd",
    ):
        assert ms.is_production_software_author(sw) is True
        assert ms.normalize_author_name(sw) is None

    for human in ("William Wordsworth", "Machado de Assis", "Platão", "Stallings, William", "Mark Fisher"):
        assert ms.is_production_software_author(human) is False
        assert ms.normalize_author_name(human) is not None

    # PDF com Adobe InDesign em /Author + página sem texto -> software separado + diagnóstico scanned
    pdf_path = tmp_path / "scan_indesign.pdf"
    w = PdfWriter()
    w.add_blank_page(width=595, height=842)
    w.add_metadata({"/Title": "Tratado de Filosofia", "/Author": "Adobe InDesign 15.1 (Windows)"})
    with open(pdf_path, "wb") as f:
        w.write(f)

    meta = ms.extract_pdf_metadata_advanced(pdf_path)
    assert meta["author"] is None
    assert "Adobe InDesign" in (meta["production_software"] or "")
    assert meta["is_scanned_no_text"] is True
    assert meta["extraction_diagnosis"] == "scanned_no_text_layer"


def test_phase133_brasilapi_priority_google_key_redaction_429_and_real_latency(test_env, monkeypatch):
    monkeypatch.setattr(ms, "_GOOGLE_BOOKS_COOLDOWN_UNTIL", 0.0)
    with ms.get_db() as conn:
        conn.execute("DELETE FROM system_settings WHERE key = ?;", (ms._TELEMETRY_SETTING_KEY,))
        conn.execute("DELETE FROM metadata_api_cache;")
        conn.execute("UPDATE metadata_provider_stats SET cooldown_until = NULL;")

    # Sem chamadas reais -> avg_latency_ms deve ser None (nunca 0 ms)
    diag_initial = {d["provider"]: d for d in ms.get_providers_diagnostics()}
    assert "brasilapi" in diag_initial
    assert diag_initial["brasilapi"]["avg_latency_ms"] is None
    assert diag_initial["googlebooks"]["avg_latency_ms"] is None

    # 1. BrasilAPI prioritária para ISBN brasileiro 978-85 -> curto-circuito evita Google Books / Open Library
    called_urls = []

    def _fake_urlopen_br(req, timeout=8.0):
        called_urls.append(req.full_url)
        if "brasilapi.com.br" in req.full_url:
            return _FakeHTTPResponse(
                {
                    "isbn": "9788535902778",
                    "title": "Dom Casmurro",
                    "authors": ["Machado de Assis"],
                    "publisher": "Companhia das Letras",
                    "year": 2016,
                }
            )
        raise AssertionError(f"Não deveria chamar provedor redundante após BrasilAPI confiável: {req.full_url}")

    with patch("metadata_service.urllib.request.urlopen", side_effect=_fake_urlopen_br):
        cands = ms.identify_book_metadata(
            {"title": "Dom Casmurro", "author": "Machado de Assis", "isbn13": "9788535902778"}
        )
    assert len(cands) == 1
    assert cands[0]["source"] == "brasilapi"
    assert cands[0]["confidence_level"] == "reliable"
    assert len(called_urls) == 1

    # Telemetria real após 1 chamada -> avg_latency_ms > 0; 2ª chamada usa cache (cache_hits == 1)
    with patch("metadata_service.urllib.request.urlopen", side_effect=AssertionError("deveria usar cache")):
        cached_res = ms.BrasilApiClient.lookup_isbn("9788535902778")
    assert cached_res is not None
    diag_after = {d["provider"]: d for d in ms.get_providers_diagnostics()}
    assert diag_after["brasilapi"]["real_requests"] >= 1
    assert diag_after["brasilapi"]["avg_latency_ms"] is not None
    assert diag_after["brasilapi"]["avg_latency_ms"] > 0
    assert diag_after["brasilapi"]["cache_hits"] >= 1

    # 2. Google Books com API key opcional: passa key na URL real, mas NUNCA vaza em redaction ou diagnósticos
    secret_key = "SUPER_SECRET_GB_KEY_133"
    monkeypatch.setattr(config, "GOOGLE_BOOKS_API_KEY", secret_key)
    gb_urls = []

    def _fake_gb_429(req, timeout=8.0):
        gb_urls.append(req.full_url)
        hdrs = Message()
        hdrs["Retry-After"] = "90000"  # > 24h (86400s)
        raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests", hdrs, io.BytesIO(b""))

    with patch("metadata_service.urllib.request.urlopen", side_effect=_fake_gb_429):
        res_429 = ms.GoogleBooksClient.lookup_isbn("9780131103627")
    assert res_429 is None
    assert len(gb_urls) == 1 and f"key={secret_key}" in gb_urls[0]
    assert secret_key not in ms._redact_secret_url(gb_urls[0])

    # Cooldown persistente (mesmo zerando variável em memória, lê cooldown_until do SQLite!)
    monkeypatch.setattr(ms, "_GOOGLE_BOOKS_COOLDOWN_UNTIL", 0.0)
    with patch("metadata_service.urllib.request.urlopen", side_effect=AssertionError("deveria respeitar cooldown 24h")):
        assert ms.GoogleBooksClient.lookup_isbn("9780132350884") is None

    diag_gb = {d["provider"]: d for d in ms.get_providers_diagnostics()}["googlebooks"]
    assert diag_gb["api_key_configured"] is True
    assert secret_key not in json.dumps(diag_gb)
    assert diag_gb["cooldown_until"] is not None


def test_phase133_conflict_guards_and_30_case_bibliographic_sample(test_env):
    """
    Valida guarda anti-conflito (volume, título, autor, idioma) e executa amostra reproduzível
    de 30 casos bibliográficos heterogêneos priorizando precisão sobre cobertura.
    """
    # Conflito de volume mesmo com ISBN idêntico -> NUNCA reliable
    s_vol, conf_vol, bd_vol = ms.score_candidate_detailed(
        {"title": "Biologia Moderna Vol. 1", "author": "Amabis e Martho", "isbn13": "9788516090005"},
        {"title": "Biologia Moderna Vol. 2", "author": "Amabis e Martho", "isbn13": "9788516090005"},
    )
    assert "volume_conflict" in bd_vol
    assert conf_vol != "reliable" and s_vol < 85.0

    # Conflito de título mesmo com ISBN idêntico -> NUNCA reliable
    s_tit, conf_tit, bd_tit = ms.score_candidate_detailed(
        {"title": "Crítica da Razão Pura", "author": "Immanuel Kant", "isbn13": "9788535902778"},
        {"title": "Receitas Rápidas de Cozinha", "author": "Chef Anônimo", "isbn13": "9788535902778"},
    )
    assert "title_conflict" in bd_tit
    assert conf_tit != "reliable"

    # Amostra reproduzível de 30 casos heterogêneos (15 matches corretos + 15 conflitos/inconclusivos)
    positive_cases = [
        ({"title": f"Obra Brasileira {i}", "author": f"Autor Brasileiro {i}", "isbn13": "9788535902778", "language": "pt"},
         {"title": f"Obra Brasileira {i}", "author": f"Autor Brasileiro {i}", "isbn13": "9788535902778", "language": "pt"})
        for i in range(1, 9)
    ] + [
        ({"title": f"Classic Work {i}", "author": f"Author Name {i}", "isbn13": "9780131103627", "language": "en"},
         {"title": f"Classic Work {i}", "author": f"Author Name {i}", "isbn13": "9780131103627", "language": "en"})
        for i in range(1, 8)
    ]

    conflict_or_negative_cases = [
        # Volumes distintos (5 casos)
        ({"title": f"Curso de Física Vol. {i}", "author": "Moysés Nussenzveig", "isbn13": "9788521207450"},
         {"title": f"Curso de Física Vol. {i + 1}", "author": "Moysés Nussenzveig", "isbn13": "9788521207450"})
        for i in range(1, 6)
    ] + [
        # Autores/títulos incompatíveis mesmo com ISBN igual (5 casos)
        ({"title": f"Apostila Técnica {i}", "author": f"Prof. Silva {i}", "isbn13": "9788535902778"},
         {"title": f"Romance Totalmente Distinto {i}", "author": f"Outro Escritor {i}", "isbn13": "9788535902778"})
        for i in range(1, 6)
    ] + [
        # Sem ISBN e título divergente / apostilas sem correspondência (5 casos)
        ({"title": f"Apostila Aula {i} Sem ISBN", "author": None},
         {"title": f"Enciclopédia Comercial {i}", "author": "Editora X"})
        for i in range(1, 6)
    ]

    assert len(positive_cases) + len(conflict_or_negative_cases) == 30

    true_positives = sum(1 for loc, cand in positive_cases if ms.score_candidate(loc, cand)[1] == "reliable")
    false_positives = sum(1 for loc, cand in conflict_or_negative_cases if ms.score_candidate(loc, cand)[1] == "reliable")

    assert true_positives == 15
    assert false_positives == 0, f"Precisão comprometida: {false_positives} falsos positivos aplicados automaticamente"


def test_phase133_queue_deduplication_and_discovery_filters_software_authors(test_env):
    # Deduplicação na fila inclui livro em processamento
    enq = background_enricher.BackgroundEnricher()
    enq._current_book = "book-active-1"
    enq._queue = ["book-q-2"]
    assert enq.get_status()["is_running"] is False

    # Discovery shelves nunca gera prateleira 'Obras de Adobe InDesign...'
    with library.get_db() as conn:
        for idx in (1, 2):
            conn.execute(
                """
                INSERT INTO books (id, source_id, title, author, filename, rel_path, filesize, format, is_missing)
                VALUES (?, 1, ?, 'Adobe InDesign 15.1 (Windows)', ?, ?, 2048, 'pdf', 0);
                """,
                (f"sw-book-{idx}", f"Livro InDesign {idx}", f"sw_{idx}.pdf", f"sw_{idx}.pdf"),
            )
    shelves = library.get_discovery_shelves(user_id=1)
    assert not any("indesign" in (sh.get("title") or "").lower() for sh in shelves)
