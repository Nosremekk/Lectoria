"""
Testes automatizados obrigatórios da Fase 13.3 — Identificação Bibliográfica e Metadados 2.0
(incluindo correções complementares solicitadas no início da Fase 13.4).

Cobre:
- ISBN válido/inválido, conversão ISBN-10->13, contexto CIP vs referências bibliográficas.
- Falsos autores (Adobe InDesign, Microsoft Word, calibre, etc.) sem rejeitar autores humanos legítimos.
- Diferenciação entre páginas vazias, PDFs digitalizados sem camada de texto e PDFs com camada textual parcial.
- BrasilAPI prioritária para ISBNs brasileiros (978-85 / 978-65) com curto-circuito.
- Google Books com e sem API key (nunca vazando chave em logs, cache, erros ou diagnósticos).
- HTTP 429 com backoff persistente exato (24h padrão e Retry-After > 24h) + expiração e retomada.
- Telemetria de latência (`avg_latency_ms` instrumentado em mocks HTTP; `None` sem chamadas; cache hits).
- Guarda anti-conflito separada: volume, título, autoria e idioma conflitantes + amostra sintética de 30 casos.
- Preservação efetiva de campos manuais (`manual_override`), `locked_fields` e capas personalizadas (`custom`).
- Reenfileiramento de livro em processamento e deduplicação concorrente da fila.
"""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.message import Message
import io
import json
import logging
from pathlib import Path
from unittest.mock import patch
import urllib.error

from PIL import Image
from pypdf import PdfReader, PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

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


def _make_image_only_pdf(path: Path, metadata: dict | None = None) -> None:
    """Cria um PDF real contendo uma página com XObject de imagem e sem camada de texto."""
    img = Image.new("RGB", (200, 300), color=(240, 240, 240))
    buf = io.BytesIO()
    img.save(buf, format="PDF")
    buf.seek(0)
    reader = PdfReader(buf)
    writer = PdfWriter()
    writer.add_page(reader.pages[0])
    if metadata:
        writer.add_metadata(metadata)
    with open(path, "wb") as f:
        writer.write(f)


def _add_text_page(writer: PdfWriter, text: str) -> None:
    """Adiciona uma página com texto simples extraível pelo pypdf."""
    page = writer.add_blank_page(width=595, height=842)
    font_dict = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    font_ref = writer._add_object(font_dict)
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font_ref})}
    )
    safe = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = DecodedStreamObject()
    stream.set_data(f"BT /F1 12 Tf 72 720 Td ({safe}) Tj ET".encode("latin-1"))
    page[NameObject("/Contents")] = writer._add_object(stream)


def test_phase133_isbn_context_false_authors_and_pdf_text_layer_diagnosis(tmp_path):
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

    # 1. PDF de páginas vazias (sem texto e sem imagens)
    empty_pdf = tmp_path / "empty_pages.pdf"
    w_empty = PdfWriter()
    w_empty.add_blank_page(width=595, height=842)
    w_empty.add_metadata({"/Title": "Tratado de Filosofia", "/Author": "Adobe InDesign 15.1 (Windows)"})
    with open(empty_pdf, "wb") as f:
        w_empty.write(f)

    meta_empty = ms.extract_pdf_metadata_advanced(empty_pdf)
    assert meta_empty["author"] is None
    assert "Adobe InDesign" in (meta_empty["production_software"] or "")
    assert meta_empty["is_scanned_no_text"] is False
    assert meta_empty["extraction_diagnosis"] == "empty_pages_no_content"

    # 2. PDF digitalizado (com imagem XObject e sem camada de texto)
    scanned_pdf = tmp_path / "scanned_only.pdf"
    _make_image_only_pdf(scanned_pdf, metadata={"/Title": "Manual Digitalizado"})
    meta_scanned = ms.extract_pdf_metadata_advanced(scanned_pdf)
    assert meta_scanned["is_scanned_no_text"] is True
    assert meta_scanned["extraction_diagnosis"] == "scanned_no_text_layer"

    # 3. PDF com camada textual parcial (página 1 com texto + página 2 imagem sem texto)
    partial_pdf = tmp_path / "partial_text.pdf"
    w_partial = PdfWriter()
    _add_text_page(
        w_partial,
        "Capitulo 1 Introducao a Filosofia Antiga e Metafisica Classica ISBN 978-85-359-0277-8",
    )
    img_reader = PdfReader(scanned_pdf)
    w_partial.add_page(img_reader.pages[0])
    with open(partial_pdf, "wb") as f:
        w_partial.write(f)

    meta_partial = ms.extract_pdf_metadata_advanced(partial_pdf)
    assert meta_partial["is_scanned_no_text"] is False
    assert meta_partial["extraction_diagnosis"] == "partial_text_layer"
    assert meta_partial["isbn13"] == "9788535902778"


def test_phase133_brasilapi_google_key_cooldown_expiry_and_no_leak(test_env, monkeypatch, caplog):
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

    # Instrumentação após 1 chamada simulada -> avg_latency_ms > 0; 2ª chamada usa cache (cache_hits >= 1)
    with patch("metadata_service.urllib.request.urlopen", side_effect=AssertionError("deveria usar cache")):
        cached_res = ms.BrasilApiClient.lookup_isbn("9788535902778")
    assert cached_res is not None
    diag_after = {d["provider"]: d for d in ms.get_providers_diagnostics()}
    assert diag_after["brasilapi"]["real_requests"] >= 1
    assert diag_after["brasilapi"]["avg_latency_ms"] is not None
    assert diag_after["brasilapi"]["avg_latency_ms"] > 0
    assert diag_after["brasilapi"]["cache_hits"] >= 1

    # 2. Google Books SEM API key configurada -> não envia key= e api_key_configured é False
    monkeypatch.setattr(config, "GOOGLE_BOOKS_API_KEY", "")
    no_key_urls = []

    def _fake_gb_ok(req, timeout=8.0):
        no_key_urls.append(req.full_url)
        return _FakeHTTPResponse(
            {
                "items": [
                    {
                        "id": "gb-nokey-1",
                        "volumeInfo": {
                            "title": "The C Programming Language",
                            "authors": ["Brian W. Kernighan", "Dennis M. Ritchie"],
                            "publishedDate": "1988",
                            "language": "en",
                            "industryIdentifiers": [{"type": "ISBN_13", "identifier": "9780131103627"}],
                        },
                    }
                ]
            }
        )

    with patch("metadata_service.urllib.request.urlopen", side_effect=_fake_gb_ok):
        res_no_key = ms.GoogleBooksClient.lookup_isbn("9780131103627")
    assert res_no_key is not None
    assert len(no_key_urls) == 1 and "key=" not in no_key_urls[0]
    diag_gb_nokey = {d["provider"]: d for d in ms.get_providers_diagnostics()}["googlebooks"]
    assert diag_gb_nokey["api_key_configured"] is False

    # 3. Google Books COM API key configurada + HTTP 429 com Retry-After > 24h (90000s)
    secret_key = "SUPER_SECRET_GB_KEY_133"
    monkeypatch.setattr(config, "GOOGLE_BOOKS_API_KEY", secret_key)
    gb_urls = []

    def _fake_gb_429_long(req, timeout=8.0):
        gb_urls.append(req.full_url)
        hdrs = Message()
        hdrs["Retry-After"] = "90000"  # > 24h (86400s)
        raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests", hdrs, io.BytesIO(b""))

    caplog.clear()
    with caplog.at_level(logging.DEBUG):
        t_before = datetime.now(timezone.utc)
        with patch("metadata_service.urllib.request.urlopen", side_effect=_fake_gb_429_long):
            res_429 = ms.GoogleBooksClient.lookup_isbn("9780132350884")
    assert res_429 is None
    assert len(gb_urls) == 1 and f"key={secret_key}" in gb_urls[0]
    assert secret_key not in ms._redact_secret_url(gb_urls[0])

    # Verifica valor exato do cooldown persistido (>= 89900s no futuro, respeitando Retry-After > 24h)
    with ms.get_db() as conn:
        row_cd = conn.execute(
            "SELECT cooldown_until FROM metadata_provider_stats WHERE provider = 'googlebooks';"
        ).fetchone()
        cache_dump = json.dumps(
            [dict(r) for r in conn.execute("SELECT cache_key, response_json FROM metadata_api_cache;").fetchall()]
        )
    assert row_cd is not None and row_cd["cooldown_until"] is not None
    persisted_dt = datetime.fromisoformat(row_cd["cooldown_until"].replace("Z", "+00:00"))
    if persisted_dt.tzinfo is None:
        persisted_dt = persisted_dt.replace(tzinfo=timezone.utc)
    delta_seconds = (persisted_dt - t_before).total_seconds()
    assert 89900 <= delta_seconds <= 90120, f"Cooldown persistido inesperado: {delta_seconds}s"

    # Zero vazamento da chave em logs, cache, erros e diagnósticos
    diag_gb = {d["provider"]: d for d in ms.get_providers_diagnostics()}["googlebooks"]
    assert diag_gb["api_key_configured"] is True
    assert secret_key not in json.dumps(diag_gb)
    assert secret_key not in cache_dump
    assert secret_key not in caplog.text

    # Cooldown persistente impede consultas mesmo após limpar estado em memória
    monkeypatch.setattr(ms, "_GOOGLE_BOOKS_COOLDOWN_UNTIL", 0.0)
    with patch("metadata_service.urllib.request.urlopen", side_effect=AssertionError("deveria respeitar cooldown")):
        assert ms.GoogleBooksClient.lookup_isbn("9780201633610") is None

    # 4. Expiração do cooldown e retomada normal das consultas
    past_iso = (datetime.now(timezone.utc) - timedelta(seconds=10)).isoformat()
    monkeypatch.setattr(ms, "_GOOGLE_BOOKS_COOLDOWN_UNTIL", 0.0)
    with ms.get_db() as conn:
        conn.execute(
            "UPDATE metadata_provider_stats SET cooldown_until = ? WHERE provider = 'googlebooks';",
            (past_iso,),
        )

    resumed_urls = []

    def _fake_gb_resumed(req, timeout=8.0):
        resumed_urls.append(req.full_url)
        return _FakeHTTPResponse(
            {
                "items": [
                    {
                        "id": "gb-resumed-1",
                        "volumeInfo": {
                            "title": "Design Patterns",
                            "authors": ["Erich Gamma"],
                            "publishedDate": "1994",
                            "language": "en",
                            "industryIdentifiers": [{"type": "ISBN_13", "identifier": "9780201633610"}],
                        },
                    }
                ]
            }
        )

    with patch("metadata_service.urllib.request.urlopen", side_effect=_fake_gb_resumed):
        res_resumed = ms.GoogleBooksClient.lookup_isbn("9780201633610")
    assert res_resumed is not None
    assert res_resumed["title"] == "Design Patterns"
    assert len(resumed_urls) == 1 and f"key={secret_key}" in resumed_urls[0]


def test_phase133_conflict_guards_and_synthetic_30_case_scoring_regression(test_env):
    """
    Valida separadamente os guardas anti-conflito (volume, título, autoria, idioma)
    e executa a amostra sintética de regressão de 30 casos do mecanismo de scoring.
    """
    # 1. Conflito de volume mesmo com ISBN idêntico -> NUNCA reliable
    s_vol, conf_vol, bd_vol = ms.score_candidate_detailed(
        {"title": "Biologia Moderna Vol. 1", "author": "Amabis e Martho", "isbn13": "9788516090005"},
        {"title": "Biologia Moderna Vol. 2", "author": "Amabis e Martho", "isbn13": "9788516090005"},
    )
    assert "volume_conflict" in bd_vol
    assert conf_vol != "reliable" and s_vol < 85.0

    # 2. Conflito de título mesmo com ISBN idêntico -> NUNCA reliable
    s_tit, conf_tit, bd_tit = ms.score_candidate_detailed(
        {"title": "Crítica da Razão Pura", "author": "Immanuel Kant", "isbn13": "9788535902778"},
        {"title": "Receitas Rápidas de Cozinha", "author": "Chef Anônimo", "isbn13": "9788535902778"},
    )
    assert "title_conflict" in bd_tit
    assert conf_tit != "reliable"

    # 3. Conflito de autoria isolado (mesmo título e ISBN, autores humanos distintos) -> NUNCA reliable
    s_auth, conf_auth, bd_auth = ms.score_candidate_detailed(
        {"title": "Introdução à Lógica", "author": "Cezar Mortari", "isbn13": "9788539306565"},
        {"title": "Introdução à Lógica", "author": "Irving Copi", "isbn13": "9788539306565"},
    )
    assert "author_conflict" in bd_auth
    assert bd_auth["author_conflict"] == -25.0
    assert conf_auth != "reliable"

    # 4. Conflito de idioma isolado (mesmo título/autor, idiomas distintos) -> penalidade language_conflict
    s_lang_same, _, bd_same = ms.score_candidate_detailed(
        {"title": "Capitalist Realism", "author": "Mark Fisher", "language": "pt"},
        {"title": "Capitalist Realism", "author": "Mark Fisher", "language": "pt"},
    )
    s_lang_diff, _, bd_diff = ms.score_candidate_detailed(
        {"title": "Capitalist Realism", "author": "Mark Fisher", "language": "pt"},
        {"title": "Capitalist Realism", "author": "Mark Fisher", "language": "en"},
    )
    assert "language_conflict" in bd_diff
    assert bd_diff["language_conflict"] == -12.0
    assert "language_conflict" not in bd_same
    assert s_lang_diff < s_lang_same

    # Amostra sintética de regressão do scoring (30 casos: 15 positivos + 15 conflitos/negativos)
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
        ({"title": f"Curso de Física Vol. {i}", "author": "Moysés Nussenzveig", "isbn13": "9788521207450"},
         {"title": f"Curso de Física Vol. {i + 1}", "author": "Moysés Nussenzveig", "isbn13": "9788521207450"})
        for i in range(1, 6)
    ] + [
        ({"title": f"Apostila Técnica {i}", "author": f"Prof. Silva {i}", "isbn13": "9788535902778"},
         {"title": f"Romance Totalmente Distinto {i}", "author": f"Outro Escritor {i}", "isbn13": "9788535902778"})
        for i in range(1, 6)
    ] + [
        ({"title": f"Apostila Aula {i} Sem ISBN", "author": None},
         {"title": f"Enciclopédia Comercial {i}", "author": "Editora X"})
        for i in range(1, 6)
    ]

    assert len(positive_cases) + len(conflict_or_negative_cases) == 30
    true_positives = sum(1 for loc, cand in positive_cases if ms.score_candidate(loc, cand)[1] == "reliable")
    false_positives = sum(1 for loc, cand in conflict_or_negative_cases if ms.score_candidate(loc, cand)[1] == "reliable")
    assert true_positives == 15
    assert false_positives == 0


def test_phase133_queue_reenqueue_concurrency_and_manual_cover_preservation(test_env):
    # Prepara livros de teste no banco
    with library.get_db() as conn:
        for bid, title, status, locked, ctype in [
            ("p133-active", "Livro Ativo", "pending", "[]", "auto"),
            ("p133-q1", "Livro Fila 1", "pending", "[]", "auto"),
            ("p133-q2", "Livro Fila 2", "pending", "[]", "auto"),
            ("p133-manual", "Título Manual Intocável", "manual_override", "[]", "custom"),
            ("p133-locked", "Título Bloqueado Manualmente", "pending", '["title", "author"]', "custom"),
        ]:
            conn.execute(
                """
                INSERT OR REPLACE INTO books (
                    id, source_id, title, author, filename, rel_path, filesize, format,
                    is_missing, identification_status, manual_lock_fields, cover_type, cover_path
                ) VALUES (?, 1, ?, 'Autor Original', ?, ?, 2048, 'pdf', 0, ?, ?, ?, ?);
                """,
                (
                    bid,
                    title,
                    f"{bid}.pdf",
                    f"{bid}.pdf",
                    status,
                    locked,
                    ctype,
                    f"{bid}_custom.jpg" if ctype == "custom" else None,
                ),
            )

    # 1. Tentativa efetiva de reenfileirar um livro em processamento -> 0 adicionados e não entra na fila
    enq = background_enricher.BackgroundEnricher()
    enq._current_book = "p133-active"
    added_active = enq.enqueue_books(["p133-active"])
    assert added_active == 0
    assert "p133-active" not in enq._queue
    assert enq.get_status()["is_running"] is False

    # 2. Concorrência e deduplicação da fila sob múltiplas threads
    def _worker_enqueue(_):
        return enq.enqueue_books(["p133-active", "p133-q1", "p133-q2", "p133-q1"])

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(_worker_enqueue, range(12)))
    assert sum(results) == 2
    assert sorted(enq._queue) == ["p133-q1", "p133-q2"]
    assert len(enq._queue) == len(set(enq._queue))

    # 3. Preservação efetiva de manual_override (ignorado no enqueue geral)
    enq_all = background_enricher.BackgroundEnricher()
    enq_all.enqueue_books(book_ids=None, only_pending=False)
    assert "p133-manual" not in enq_all._queue

    # 4. Preservação efetiva de locked_fields e capa personalizada (cover_type='custom') durante _process_single_book
    fake_diag = {
        "candidates": [
            {
                "source": "brasilapi",
                "external_id": "9788535902778",
                "title": "Título Externo Que Não Deve Sobrescrever",
                "author": "Autor Externo Que Não Deve Sobrescrever",
                "publisher": "Editora Enriquecida",
                "publish_year": 2020,
                "isbn13": "9788535902778",
                "cover_url": "https://example.com/fake-cover.jpg",
                "score": 96.0,
                "confidence_level": "reliable",
                "subjects": ["Literatura Brasileira"],
            }
        ],
        "status": "identified",
        "error_reason": None,
    }

    enq_proc = background_enricher.BackgroundEnricher()
    with (
        patch("background_enricher.identify_book_metadata_with_diagnostics", return_value=fake_diag),
        patch.object(enq_proc, "_download_external_cover_safely") as mock_dl_cover,
    ):
        enq_proc._enrich_single_book_sync("p133-locked")

    # Capa personalizada NUNCA deve disparar download externo
    mock_dl_cover.assert_not_called()

    with library.get_db() as conn:
        row = conn.execute(
            "SELECT title, author, publisher, cover_type, cover_path, identification_status FROM books WHERE id = 'p133-locked';"
        ).fetchone()
    assert row["title"] == "Título Bloqueado Manualmente"
    assert row["author"] == "Autor Original"
    assert row["publisher"] == "Editora Enriquecida"
    assert row["cover_type"] == "custom"
    assert row["cover_path"] == "p133-locked_custom.jpg"
    assert row["identification_status"] == "identified"

    # 5. Discovery shelves nunca gera prateleira 'Obras de Adobe InDesign...'
    with library.get_db() as conn:
        for idx in (1, 2):
            conn.execute(
                """
                INSERT OR REPLACE INTO books (id, source_id, title, author, filename, rel_path, filesize, format, is_missing)
                VALUES (?, 1, ?, 'Adobe InDesign 15.1 (Windows)', ?, ?, 2048, 'pdf', 0);
                """,
                (f"sw-book-{idx}", f"Livro InDesign {idx}", f"sw_{idx}.pdf", f"sw_{idx}.pdf"),
            )
    shelves = library.get_discovery_shelves(user_id=1)
    assert not any("indesign" in (sh.get("title") or "").lower() for sh in shelves)
