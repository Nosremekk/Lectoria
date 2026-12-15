"""
Serviço de Domínio Bibliográfico e Organização Inteligente (Fase 13.4 — Biblioteca 2.0).

Separa explicitamente:
- Bibliotecas (estruturais: físicas e virtuais, nunca prateleiras dinâmicas ou estados de leitura)
- Obras (works)
- Edições / Traduções (editions)
- Arquivos físicos (books — UUID imutável preservado)
- Autores com papéis (authors, work_authors)
- Séries e volumes (series, works.series_id, works.series_index)
- Hierarquia temática (categories, subcategories, work_categories)
- Tags transversais (tags, work_tags)
- Revisão de duplicatas e associações reversíveis (bibliographic_review_items)

Invariantes:
- Zero chamadas externas de rede durante migração ou consulta.
- Isolamento estrito por usuário e fonte de documentos (`user_source_permissions`).
- Progresso, destaques, notas, desenhos e Atlas permanecem vinculados a `books.id`.
- Nunca exclui duplicatas nem faz agrupamentos destrutivos.
"""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
import re
import sqlite3
import unicodedata
import uuid
from typing import Any, Dict, List, Optional, Sequence, Tuple

from database import get_db
from metadata_service import (
    calculate_string_similarity,
    clean_isbn,
    is_production_software_author,
    normalize_author_name,
    normalize_text_for_matching,
    parse_structured_title_and_author,
    validate_isbn13,
)

logger = logging.getLogger("lectoria.bibliographic")

LEADING_ARTICLES_RE = re.compile(
    r"^(?:o|a|os|as|um|uma|uns|umas|the|an|el|la|los|las|le|les|der|die|das)\s+",
    re.IGNORECASE,
)

ROLE_MARKERS: List[Tuple[re.Pattern, str]] = [
    (re.compile(r"\((?:org\.?|organizad(?:or|ora|ores|oras)?)\)", re.IGNORECASE), "organizer"),
    (re.compile(r"\((?:ed\.?|edit(?:or|ora|ores)?)\)", re.IGNORECASE), "editor"),
    (re.compile(r"\((?:trad\.?|tradut(?:or|ora|ores)?|translator)\)", re.IGNORECASE), "translator"),
    (re.compile(r"\((?:ilus\.?|ilustrad(?:or|ora|ores)?|illustrator)\)", re.IGNORECASE), "illustrator"),
]

HANDOUT_RE = re.compile(
    r"\b(?:apostila|aula\s*\d+|lista\s+de\s+exerc[ií]cios|caderno\s+de\s+exerc[ií]cios|slides?|roteiro\s+de\s+estudo|resumo\s+de\s+aula)\b",
    re.IGNORECASE,
)
ACADEMIC_PAPER_RE = re.compile(
    r"\b(?:artigo|paper|tese|disserta[cç][aã]o|monografia|tcc|preprint|anais|proceedings|journal|working\s+paper)\b",
    re.IGNORECASE,
)
TECHNICAL_DOC_RE = re.compile(
    r"\b(?:manual\s+t[eé]cnico|documenta[cç][aã]o|specification|datasheet|rfc\s*\d+|reference\s+manual|user\s+guide|guia\s+t[eé]cnico)\b",
    re.IGNORECASE,
)
ANTHOLOGY_RE = re.compile(
    r"\b(?:antologia|colet[aâ]nea|obras\s+completas|ensaios\s+reunidos|selected\s+works)\b",
    re.IGNORECASE,
)
VOLUME_NUM_RE = re.compile(
    r"\b(?:vol(?:ume)?\.?|v\.?|tomo|t\.?|parte|pt\.?|livro|book|caderno)\s*(\d+|i{1,3}|iv|v|vi{1,3}|ix|x)\b",
    re.IGNORECASE,
)
ROMAN_MAP = {
    "i": 1.0,
    "ii": 2.0,
    "iii": 3.0,
    "iv": 4.0,
    "v": 5.0,
    "vi": 6.0,
    "vii": 7.0,
    "viii": 8.0,
    "ix": 9.0,
    "x": 10.0,
}


def normalize_key(text: Optional[str]) -> str:
    """Normaliza texto para chave determinística sem acentos, pontuação redundante ou caixa."""
    if not text:
        return ""
    decomposed = unicodedata.normalize("NFKD", str(text))
    ascii_only = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    cleaned = re.sub(r"[^a-z0-9]+", " ", ascii_only.lower()).strip()
    return cleaned


def make_slug(text: str, fallback: str = "library") -> str:
    key = normalize_key(text).replace(" ", "-")
    return key[:64] if key else fallback


def make_sort_title(title: Optional[str]) -> str:
    """Gera chave de ordenação removendo artigos iniciais e acentos."""
    raw = (title or "").strip()
    stripped = LEADING_ARTICLES_RE.sub("", raw).strip() or raw
    return normalize_key(stripped) or normalize_key(raw) or "zzz"


def make_sort_name(name: Optional[str]) -> str:
    """Gera chave de ordenação para nomes de autores (Sobrenome, Nome)."""
    raw = (name or "").strip()
    if not raw:
        return "zzz"
    parts = raw.split()
    if len(parts) >= 2:
        return normalize_key(f"{parts[-1]} {' '.join(parts[:-1])}")
    return normalize_key(raw)


def parse_volume_number(text: Optional[str]) -> Optional[float]:
    if not text:
        return None
    m = VOLUME_NUM_RE.search(str(text))
    if not m:
        s = normalize_key(str(text))
        if s.isdigit():
            return float(int(s))
        return ROMAN_MAP.get(s)
    tok = m.group(1).lower()
    if tok.isdigit():
        return float(int(tok))
    return ROMAN_MAP.get(tok)


NUMBER_TOKEN_RE = re.compile(r"(?<![\d.])\d{1,3}(?![\d.])")


def title_number_tokens(title: Optional[str]) -> set:
    """Números curtos (1-3 dígitos) do título, usados como evidência de volume/parte (ex.: 'Gabaritos MED 1')."""
    if not title:
        return set()
    return {t.lstrip("0") or "0" for t in NUMBER_TOKEN_RE.findall(str(title))}


def titles_differ_by_number(t1: Optional[str], t2: Optional[str]) -> bool:
    n1, n2 = title_number_tokens(t1), title_number_tokens(t2)
    return bool(n1 and n2 and n1 != n2)


def infer_document_kind(title: Optional[str], filename: Optional[str], explicit_kind: Optional[str] = None) -> str:
    specialized = {"academic_paper", "handout", "technical_doc", "scanned", "anthology", "other"}
    if explicit_kind in specialized:
        return explicit_kind
    probe = f"{title or ''} {filename or ''}"
    if HANDOUT_RE.search(probe):
        return "handout"
    if ACADEMIC_PAPER_RE.search(probe):
        return "academic_paper"
    if TECHNICAL_DOC_RE.search(probe):
        return "technical_doc"
    if ANTHOLOGY_RE.search(probe):
        return "anthology"
    return "book"


def parse_authors_with_roles(raw_author: Optional[str]) -> List[Tuple[str, str]]:
    """
    Divide uma string de autoria em múltiplos autores normalizados com papel explícito.
    Descarta softwares produtores (Adobe InDesign, Microsoft Word, calibre, etc.).
    """
    if not raw_author or not str(raw_author).strip():
        return []
    text = str(raw_author).strip()

    # Separa por ponto-e-vírgula, quebra de linha, barra, " & " ou " e " antes de filtrar softwares por chunk
    chunks = re.split(r"\s*(?:;|\n|\s/\s|\s&\s|\s+and\s+|\s+e\s+)\s*", text)
    results: List[Tuple[str, str]] = []
    seen_keys = set()

    for idx, chunk in enumerate(chunks):
        part = chunk.strip(" ,;-")
        if not part:
            continue
        role = "author" if idx == 0 else "coauthor"
        for pattern, detected_role in ROLE_MARKERS:
            if pattern.search(part):
                role = detected_role
                part = pattern.sub("", part).strip(" ,;-")
                break
        if not part or is_production_software_author(part):
            continue
        # Siglas escolares/curriculares soltas (ex.: "EM", "EF") não são pessoas autoras
        if re.fullmatch(r"[A-ZÀ-Ý]{1,3}\.?", part):
            continue
        norm_name = normalize_author_name(part)
        if not norm_name:
            continue
        key = normalize_key(norm_name)
        if not key or (key, role) in seen_keys:
            continue
        seen_keys.add((key, role))
        results.append((norm_name, role))

    return results


def compute_fast_content_head_hash(file_path: Path, sample_bytes: int = 65536) -> Optional[str]:
    """
    Calcula hash SHA-256 rápido (primeiros 64 KB + últimos 64 KB + tamanho) sem ler arquivos gigantes inteiros.
    Usado sob demanda para detecção não bloqueante de duplicatas.
    """
    try:
        if not file_path.exists() or not file_path.is_file():
            return None
        size = file_path.stat().st_size
        h = hashlib.sha256()
        h.update(str(size).encode("ascii"))
        with open(file_path, "rb") as fh:
            h.update(fh.read(sample_bytes))
            if size > sample_bytes:
                fh.seek(max(0, size - sample_bytes))
                h.update(fh.read(sample_bytes))
        return h.hexdigest()
    except OSError:
        return None


def _get_or_create_publisher(cursor: sqlite3.Cursor, name: Optional[str]) -> Optional[str]:
    if not name or not str(name).strip():
        return None
    clean = str(name).strip()[:200]
    key = normalize_key(clean)
    if not key:
        return None
    row = cursor.execute("SELECT id FROM publishers WHERE normalized_key = ?;", (key,)).fetchone()
    if row:
        return row["id"]
    pub_id = str(uuid.uuid4())
    cursor.execute(
        "INSERT INTO publishers (id, name, normalized_key) VALUES (?, ?, ?);",
        (pub_id, clean, key),
    )
    return pub_id


def _get_or_create_author(cursor: sqlite3.Cursor, name: str) -> str:
    key = normalize_key(name)
    row = cursor.execute("SELECT id FROM authors WHERE normalized_key = ?;", (key,)).fetchone()
    if row:
        return row["id"]
    author_id = str(uuid.uuid4())
    cursor.execute(
        "INSERT INTO authors (id, name, sort_name, normalized_key) VALUES (?, ?, ?, ?);",
        (author_id, name[:200], make_sort_name(name), key),
    )
    return author_id


def _get_or_create_series(cursor: sqlite3.Cursor, name: str) -> str:
    key = normalize_key(name)
    row = cursor.execute("SELECT id FROM series WHERE normalized_key = ?;", (key,)).fetchone()
    if row:
        return row["id"]
    series_id = str(uuid.uuid4())
    cursor.execute(
        "INSERT INTO series (id, name, sort_name, normalized_key) VALUES (?, ?, ?, ?);",
        (series_id, name[:200], make_sort_title(name), key),
    )
    return series_id


def _get_or_create_subcategory(cursor: sqlite3.Cursor, category_id: int, sub_name: Optional[str]) -> Optional[int]:
    if not sub_name or not str(sub_name).strip():
        return None
    clean = str(sub_name).strip()[:120]
    key = normalize_key(clean)
    if not key:
        return None
    row = cursor.execute(
        "SELECT id FROM subcategories WHERE category_id = ? AND normalized_key = ?;",
        (category_id, key),
    ).fetchone()
    if row:
        return row["id"]
    cursor.execute(
        "INSERT INTO subcategories (category_id, name, normalized_key) VALUES (?, ?, ?);",
        (category_id, clean, key),
    )
    return int(cursor.lastrowid)


def _get_or_create_tag(cursor: sqlite3.Cursor, name: str) -> Optional[str]:
    clean = str(name).strip()[:120]
    key = normalize_key(clean)
    if not key:
        return None
    row = cursor.execute("SELECT id FROM tags WHERE normalized_key = ?;", (key,)).fetchone()
    if row:
        return row["id"]
    tag_id = str(uuid.uuid4())
    cursor.execute(
        "INSERT INTO tags (id, name, normalized_key) VALUES (?, ?, ?);",
        (tag_id, clean, key),
    )
    return tag_id


def _ensure_physical_library_for_source(cursor: sqlite3.Cursor, source_id: int, source_name: str) -> str:
    row = cursor.execute(
        """
        SELECT l.id FROM libraries l
        JOIN library_source_links lsl ON lsl.library_id = l.id
        WHERE lsl.source_id = ? AND l.kind = 'physical'
        LIMIT 1;
        """,
        (source_id,),
    ).fetchone()
    if row:
        return row["id"]

    lib_id = f"lib-src-{source_id}"
    base_slug = make_slug(source_name, fallback=f"biblioteca-{source_id}")
    slug = base_slug
    suffix = 2
    while cursor.execute("SELECT 1 FROM libraries WHERE slug = ?;", (slug,)).fetchone():
        slug = f"{base_slug}-{suffix}"
        suffix += 1

    cursor.execute(
        """
        INSERT OR IGNORE INTO libraries (id, slug, name, description, kind, display_order, is_active)
        VALUES (?, ?, ?, ?, 'physical', ?, 1);
        """,
        (lib_id, slug, source_name or f"Biblioteca {source_id}", "", source_id),
    )
    cursor.execute(
        "INSERT OR IGNORE INTO library_source_links (library_id, source_id) VALUES (?, ?);",
        (lib_id, source_id),
    )
    return lib_id


def _can_conservatively_group_by_isbn(
    book_row: Dict[str, Any],
    existing_edition: Dict[str, Any],
    existing_work: Dict[str, Any],
    book_authors: List[Tuple[str, str]],
    existing_author_keys: set[str],
) -> bool:
    """
    Regra conservadora DEC-03 (Alternativa A):
    Agrupa automaticamente apenas quando há ISBN-13 válido idêntico E zero conflitos
    de volume, idioma, título relevante ou autoria.
    """
    b_vol = parse_volume_number(book_row.get("volume") or book_row.get("title"))
    e_vol = parse_volume_number(existing_edition.get("volume_label") or existing_edition.get("title"))
    if b_vol is not None and e_vol is not None and b_vol != e_vol:
        return False

    if titles_differ_by_number(book_row.get("title"), existing_edition.get("title") or existing_work.get("canonical_title")):
        return False

    b_lang = (book_row.get("language") or "").strip().lower()[:2]
    e_lang = (existing_edition.get("language") or "").strip().lower()[:2]
    if b_lang and e_lang and b_lang != e_lang:
        return False

    b_title = (book_row.get("title") or "").strip()
    e_title = (existing_edition.get("title") or existing_work.get("canonical_title") or "").strip()
    if b_title and e_title:
        sim = calculate_string_similarity(b_title, e_title)
        if sim < 0.45:
            return False

    if book_authors and existing_author_keys:
        b_keys = {normalize_key(a) for a, _ in book_authors if normalize_key(a)}
        if b_keys and not b_keys.intersection(existing_author_keys):
            # Verifica similaridade de sobrenome antes de rejeitar
            max_sim = 0.0
            for bk in b_keys:
                for ek in existing_author_keys:
                    max_sim = max(max_sim, calculate_string_similarity(bk, ek))
            if max_sim < 0.45:
                return False

    return True


def _existing_tables(cursor: sqlite3.Cursor) -> set[str]:
    return {
        r[0]
        for r in cursor.execute("SELECT name FROM sqlite_master WHERE type='table';").fetchall()
    }


def sync_book_to_bibliographic_cursor(
    cursor: sqlite3.Cursor,
    book_row: Dict[str, Any],
    tables: Optional[set[str]] = None,
) -> Tuple[str, str]:
    """
    Garante que um registro físico de `books` possua `bib_work_id` e `edition_id` válidos
    de forma conservadora, idempotente e sem rede.
    """
    if tables is None:
        tables = _existing_tables(cursor)
    book_id = book_row["id"]
    existing_wid = book_row.get("bib_work_id")
    existing_eid = book_row.get("edition_id")

    if existing_wid and existing_eid:
        w_ok = cursor.execute("SELECT 1 FROM works WHERE id = ?;", (existing_wid,)).fetchone()
        e_ok = cursor.execute("SELECT 1 FROM editions WHERE id = ?;", (existing_eid,)).fetchone()
        if w_ok and e_ok:
            return existing_wid, existing_eid

    title = (book_row.get("title") or book_row.get("filename") or "Sem título").strip()
    parsed = parse_structured_title_and_author(title, raw_author=book_row.get("author"))
    main_title = (parsed.get("main_title") or title).strip() or title
    volume_label = book_row.get("volume") or parsed.get("volume")
    series_index = parse_volume_number(volume_label or title)
    doc_kind = infer_document_kind(title, book_row.get("filename"), book_row.get("document_kind"))

    isbn13 = clean_isbn(book_row.get("isbn13"))
    if isbn13 and not validate_isbn13(isbn13):
        isbn13 = None
    isbn10 = clean_isbn(book_row.get("isbn10"))

    authors_roles = parse_authors_with_roles(book_row.get("author"))
    # Autor idêntico ao título principal/série (ex.: 'Quimica Feltre') é nome de coleção, não pessoa autora
    _main_key = normalize_key(main_title)
    authors_roles = [(n, r) for n, r in authors_roles if normalize_key(n) != _main_key]

    work_id: Optional[str] = None
    edition_id: Optional[str] = None

    # DEC-03 (Alternativa A): agrupamento conservador apenas por ISBN-13 válido idêntico sem conflito
    if isbn13:
        ed_rows = cursor.execute(
            "SELECT * FROM editions WHERE isbn13 = ? ORDER BY created_at ASC, id ASC;",
            (isbn13,),
        ).fetchall()
        for ed_row in ed_rows:
            ed_dict = dict(ed_row)
            wk_row = cursor.execute("SELECT * FROM works WHERE id = ?;", (ed_dict["work_id"],)).fetchone()
            if not wk_row:
                continue
            wk_dict = dict(wk_row)
            wa_rows = cursor.execute(
                """
                SELECT a.normalized_key FROM work_authors wa
                JOIN authors a ON a.id = wa.author_id
                WHERE wa.work_id = ?;
                """,
                (wk_dict["id"],),
            ).fetchall()
            existing_author_keys = {r["normalized_key"] for r in wa_rows}
            if _can_conservatively_group_by_isbn(book_row, ed_dict, wk_dict, authors_roles, existing_author_keys):
                work_id = wk_dict["id"]
                edition_id = ed_dict["id"]
                break

    if not work_id or not edition_id:
        series_id = None
        if series_index is not None and main_title and normalize_key(main_title) != normalize_key(title):
            series_id = _get_or_create_series(cursor, main_title)

        work_id = str(uuid.uuid4())
        edition_id = str(uuid.uuid4())
        publisher_id = _get_or_create_publisher(cursor, book_row.get("publisher"))

        cursor.execute(
            """
            INSERT INTO works (
                id, canonical_title, sort_title, original_title, original_language,
                synopsis, series_id, series_index, volume_label, document_kind, primary_edition_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                work_id,
                title,
                make_sort_title(title),
                book_row.get("original_title"),
                book_row.get("language"),
                book_row.get("description"),
                series_id,
                series_index,
                volume_label,
                doc_kind,
                edition_id,
            ),
        )

        cursor.execute(
            """
            INSERT INTO editions (
                id, work_id, title, subtitle, publisher_id, publisher_name,
                publish_year, language, isbn10, isbn13, edition_label, volume_label,
                page_count, cover_path
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                edition_id,
                work_id,
                title,
                book_row.get("subtitle"),
                publisher_id,
                book_row.get("publisher"),
                book_row.get("publish_year"),
                book_row.get("language"),
                isbn10,
                isbn13,
                book_row.get("edition"),
                volume_label,
                book_row.get("page_count") or 0,
                book_row.get("cover_path"),
            ),
        )

        for order_idx, (author_name, role) in enumerate(authors_roles):
            author_id = _get_or_create_author(cursor, author_name)
            cursor.execute(
                """
                INSERT OR IGNORE INTO work_authors (work_id, author_id, role, display_order)
                VALUES (?, ?, ?, ?);
                """,
                (work_id, author_id, role, order_idx),
            )

    # Atualiza ponteiros em books preservando integralmente books.id e metadados manuais
    cursor.execute(
        """
        UPDATE books
        SET bib_work_id = ?, edition_id = ?, document_kind = ?
        WHERE id = ?;
        """,
        (work_id, edition_id, doc_kind, book_id),
    )

    # Sincroniza categorias/subcategorias existentes do livro para a obra
    if "book_categories" in tables and "categories" in tables:
        cat_rows = cursor.execute(
            "SELECT category_id, subcategory, is_manual FROM book_categories WHERE book_id = ?;",
            (book_id,),
        ).fetchall()
        for cr in cat_rows:
            sub_id = _get_or_create_subcategory(cursor, cr["category_id"], cr["subcategory"])
            cursor.execute(
                """
                INSERT OR IGNORE INTO work_categories (work_id, category_id, subcategory_id, is_manual)
                VALUES (?, ?, ?, ?);
                """,
                (work_id, cr["category_id"], sub_id, cr["is_manual"] or 0),
            )

    # Sincroniza subjects existentes como tags transversais da obra
    if "book_subjects" in tables and "subjects" in tables:
        subj_rows = cursor.execute(
            """
            SELECT s.name FROM book_subjects bs
            JOIN subjects s ON s.id = bs.subject_id
            WHERE bs.book_id = ?;
            """,
            (book_id,),
        ).fetchall()
        for sr in subj_rows:
            tag_id = _get_or_create_tag(cursor, sr["name"])
            if tag_id:
                cursor.execute(
                    "INSERT OR IGNORE INTO work_tags (work_id, tag_id) VALUES (?, ?);",
                    (work_id, tag_id),
                )

    # Vincula obra à biblioteca física correspondente à source_id
    source_id = book_row.get("source_id")
    if source_id is not None and "library_sources" in tables:
        src_row = cursor.execute("SELECT id, name FROM library_sources WHERE id = ?;", (source_id,)).fetchone()
        if src_row:
            lib_id = _ensure_physical_library_for_source(cursor, src_row["id"], src_row["name"])
            cursor.execute(
                "INSERT OR IGNORE INTO library_works (library_id, work_id) VALUES (?, ?);",
                (lib_id, work_id),
            )

    return work_id, edition_id


def backfill_bibliographic_model_in_cursor(cursor: sqlite3.Cursor) -> Dict[str, int]:
    """
    Executa o backfill transacional conservador (v13 -> v14) usando apenas dados locais já existentes.
    Totalmente offline, determinístico e idempotente.
    """
    tables = _existing_tables(cursor)

    # 1. Cria bibliotecas físicas para todas as library_sources existentes
    if "library_sources" in tables:
        sources = cursor.execute("SELECT id, name FROM library_sources ORDER BY id ASC;").fetchall()
        for src in sources:
            _ensure_physical_library_for_source(cursor, src["id"], src["name"])

    # 2. Cria subcategorias já utilizadas em book_categories
    if "book_categories" in tables and "categories" in tables:
        existing_subs = cursor.execute(
            """
            SELECT DISTINCT category_id, subcategory
            FROM book_categories
            WHERE subcategory IS NOT NULL AND trim(subcategory) != '';
            """
        ).fetchall()
        for row in existing_subs:
            _get_or_create_subcategory(cursor, row["category_id"], row["subcategory"])

    # 3. Backfill de todos os livros existentes (ordem determinística)
    book_cols = {r[1] for r in cursor.execute("PRAGMA table_info(books);").fetchall()}
    order_clause = "created_at ASC, id ASC" if "created_at" in book_cols else "id ASC"
    books = cursor.execute(f"SELECT * FROM books ORDER BY {order_clause};").fetchall()

    processed = 0
    for b in books:
        sync_book_to_bibliographic_cursor(cursor, dict(b), tables=tables)
        processed += 1

    counts = {
        "books_processed": processed,
        "libraries": cursor.execute("SELECT COUNT(*) FROM libraries;").fetchone()[0],
        "works": cursor.execute("SELECT COUNT(*) FROM works;").fetchone()[0],
        "editions": cursor.execute("SELECT COUNT(*) FROM editions;").fetchone()[0],
        "authors": cursor.execute("SELECT COUNT(*) FROM authors;").fetchone()[0],
        "series": cursor.execute("SELECT COUNT(*) FROM series;").fetchone()[0],
    }
    return counts


def sync_single_book_bibliographic(book_id: str) -> Optional[Tuple[str, str]]:
    """Sincroniza um livro recém-adicionado ou editado com o modelo bibliográfico v14."""
    with get_db() as conn:
        cursor = conn.cursor()
        row = cursor.execute(
            """
            SELECT id, source_id, title, subtitle, author, filename, rel_path, filesize,
                   page_count, format, isbn10, isbn13, publisher, publish_year, language,
                   description, original_title, edition, volume, cover_path,
                   bib_work_id, edition_id, document_kind
            FROM books WHERE id = ?;
            """,
            (book_id,),
        ).fetchone()
        if not row:
            return None
        return sync_book_to_bibliographic_cursor(cursor, dict(row))


# ---------------------------------------------------------------------------
# Autorização por Usuário e Fonte de Documentos
# ---------------------------------------------------------------------------

def get_allowed_source_ids(
    conn: sqlite3.Connection,
    user_id: int,
    user_role: str = "reader",
) -> Optional[List[int]]:
    """
    Retorna a lista de `source_id` autorizados para o usuário, ou `None` quando o usuário
    possui acesso a todas as fontes ativas (administradores ou usuários sem restrição explícita
    em `user_source_permissions`, garantindo 100% de retrocompatibilidade).
    """
    if user_role == "admin":
        return None
    rows = conn.execute(
        "SELECT source_id, can_read FROM user_source_permissions WHERE user_id = ?;",
        (user_id,),
    ).fetchall()
    if not rows:
        return None
    return [int(r["source_id"]) for r in rows if int(r["can_read"]) == 1]


def _source_filter_sql(alias: str, allowed_sources: Optional[List[int]]) -> Tuple[str, List[Any]]:
    if allowed_sources is None:
        return "1=1", []
    if not allowed_sources:
        return "1=0", []
    placeholders = ",".join(["?"] * len(allowed_sources))
    return f"{alias}.source_id IN ({placeholders})", list(allowed_sources)


def set_user_source_permissions(user_id: int, source_permissions: Dict[int, bool]) -> None:
    """Define permissões explícitas por fonte para um usuário (usado por admin/testes de isolamento)."""
    with get_db() as conn:
        conn.execute("DELETE FROM user_source_permissions WHERE user_id = ?;", (user_id,))
        for sid, can_read in source_permissions.items():
            conn.execute(
                """
                INSERT INTO user_source_permissions (user_id, source_id, can_read)
                VALUES (?, ?, ?);
                """,
                (user_id, int(sid), 1 if can_read else 0),
            )


# ---------------------------------------------------------------------------
# Análise Conservadora de Duplicatas, Edições, Traduções e Volumes
# ---------------------------------------------------------------------------

def analyze_bibliographic_associations(
    compute_head_hashes: bool = False,
    source_paths: Optional[Dict[int, Path]] = None,
) -> Dict[str, Any]:
    """
    Analisa o acervo ativo e registra itens explicáveis em `bibliographic_review_items`
    sem realizar agrupamentos destrutivos nem excluir arquivos.
    """
    summary = {
        "identical_file": 0,
        "same_edition_different_file": 0,
        "possible_same_work": 0,
        "possible_translation": 0,
        "volume_separation": 0,
        "ambiguous_association": 0,
        "unclassified_document": 0,
    }

    with get_db() as conn:
        cursor = conn.cursor()
        books = [
            dict(r)
            for r in cursor.execute(
                """
                SELECT b.id, b.source_id, b.title, b.author, b.filename, b.rel_path,
                       b.filesize, b.file_hash, b.content_sha256_head, b.format,
                       b.isbn13, b.language, b.volume, b.bib_work_id, b.edition_id
                FROM books b
                WHERE b.is_missing = 0
                ORDER BY b.created_at ASC, b.id ASC;
                """
            ).fetchall()
        ]

        # Opcionalmente calcula hash parcial rápido sob demanda (sem ler arquivos inteiros)
        if compute_head_hashes and source_paths:
            for b in books:
                if not b.get("content_sha256_head") and not b.get("file_hash"):
                    base = source_paths.get(b["source_id"])
                    if base:
                        h = compute_fast_content_head_hash(base / b["rel_path"])
                        if h:
                            b["content_sha256_head"] = h
                            cursor.execute(
                                "UPDATE books SET content_sha256_head = ? WHERE id = ?;",
                                (h, b["id"]),
                            )

        # Limpa sugestões pendentes geradas automaticamente antes de recalcular (preserva approved/rejected/reverted)
        cursor.execute("DELETE FROM bibliographic_review_items WHERE status = 'pending';")

        seen_pairs: set[Tuple[str, str, str]] = set()

        def _add_review(
            review_type: str,
            b1_id: str,
            b2_id: Optional[str],
            reason: str,
            evidence: Dict[str, Any],
            confidence: float,
            suggested_work_id: Optional[str] = None,
            suggested_edition_id: Optional[str] = None,
        ) -> None:
            pair_key = (review_type, min(b1_id, b2_id or ""), max(b1_id, b2_id or ""))
            if pair_key in seen_pairs:
                return
            seen_pairs.add(pair_key)
            cursor.execute(
                """
                INSERT INTO bibliographic_review_items (
                    id, review_type, status, primary_book_id, secondary_book_id,
                    suggested_work_id, suggested_edition_id, reason, evidence_json, confidence
                ) VALUES (?, ?, 'pending', ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    str(uuid.uuid4()),
                    review_type,
                    b1_id,
                    b2_id,
                    suggested_work_id,
                    suggested_edition_id,
                    reason,
                    json.dumps(evidence, ensure_ascii=False),
                    confidence,
                ),
            )
            summary[review_type] = summary.get(review_type, 0) + 1

        # 1. Arquivos idênticos por hash completo ou hash parcial+tamanho
        by_hash: Dict[str, List[Dict[str, Any]]] = {}
        for b in books:
            key = b.get("file_hash") or (
                f"head:{b['filesize']}:{b['content_sha256_head']}" if b.get("content_sha256_head") else None
            )
            if key:
                by_hash.setdefault(key, []).append(b)
        for hkey, group in by_hash.items():
            if len(group) >= 2:
                primary = group[0]
                for dup in group[1:]:
                    _add_review(
                        "identical_file",
                        primary["id"],
                        dup["id"],
                        "Arquivos com conteúdo idêntico detectados por hash (nenhum arquivo foi removido).",
                        {"hash_key": hkey, "formats": [primary["format"], dup["format"]]},
                        0.99,
                        suggested_work_id=primary.get("bib_work_id"),
                        suggested_edition_id=primary.get("edition_id"),
                    )

        # 2. Mesma edição em arquivos diferentes (ex.: PDF + EPUB já vinculados à mesma edição ou mesmo ISBN-13)
        by_isbn: Dict[str, List[Dict[str, Any]]] = {}
        for b in books:
            isbn13 = clean_isbn(b.get("isbn13"))
            if isbn13 and validate_isbn13(isbn13):
                by_isbn.setdefault(isbn13, []).append(b)
        for isbn13, group in by_isbn.items():
            if len(group) >= 2:
                primary = group[0]
                for other in group[1:]:
                    if primary.get("file_hash") and primary.get("file_hash") == other.get("file_hash"):
                        continue
                    v1 = parse_volume_number(primary.get("volume") or primary.get("title"))
                    v2 = parse_volume_number(other.get("volume") or other.get("title"))
                    if (v1 is not None and v2 is not None and v1 != v2) or titles_differ_by_number(primary.get("title"), other.get("title")):
                        _add_review(
                            "volume_separation",
                            primary["id"],
                            other["id"],
                            f"Volumes/partes distintos compartilhando ISBN {isbn13}; mantidos separados (possível ISBN repetido nos metadados).",
                            {"isbn13": isbn13, "volumes": [v1, v2], "numbers": [sorted(title_number_tokens(primary.get("title"))), sorted(title_number_tokens(other.get("title")))]},
                            0.95,
                        )
                    else:
                        _add_review(
                            "same_edition_different_file",
                            primary["id"],
                            other["id"],
                            f"Arquivos distintos ({primary['format']}/{other['format']}) com mesmo ISBN-13 validado ({isbn13}).",
                            {"isbn13": isbn13, "formats": [primary["format"], other["format"]]},
                            0.92,
                            suggested_work_id=primary.get("bib_work_id"),
                            suggested_edition_id=primary.get("edition_id"),
                        )

        # 3. Agrupamento por título principal normalizado para detectar edições, traduções, volumes e ambiguidades
        by_main_title: Dict[str, List[Dict[str, Any]]] = {}
        for b in books:
            parsed = parse_structured_title_and_author(b.get("title") or "", raw_author=b.get("author"))
            mt_key = normalize_key(parsed.get("main_title") or b.get("title"))
            if len(mt_key) >= 4:
                by_main_title.setdefault(mt_key, []).append(b)

        for mt_key, group in by_main_title.items():
            if len(group) < 2:
                continue
            for i in range(len(group)):
                for j in range(i + 1, len(group)):
                    b1, b2 = group[i], group[j]
                    if b1.get("edition_id") and b1.get("edition_id") == b2.get("edition_id"):
                        continue
                    if b1.get("file_hash") and b1.get("file_hash") == b2.get("file_hash"):
                        continue
                    v1 = parse_volume_number(b1.get("volume") or b1.get("title"))
                    v2 = parse_volume_number(b2.get("volume") or b2.get("title"))
                    if (v1 is not None and v2 is not None and v1 != v2) or titles_differ_by_number(b1.get("title"), b2.get("title")):
                        _add_review(
                            "volume_separation",
                            b1["id"],
                            b2["id"],
                            f"Volumes distintos da mesma série ({v1:g} vs {v2:g}); mantidos como obras/volumes independentes.",
                            {"main_title_key": mt_key, "volumes": [v1, v2]},
                            0.90,
                        )
                        continue

                    a1 = {normalize_key(a) for a, _ in parse_authors_with_roles(b1.get("author"))}
                    a2 = {normalize_key(a) for a, _ in parse_authors_with_roles(b2.get("author"))}
                    same_author = bool(a1 and a2 and a1.intersection(a2))

                    lang1 = (b1.get("language") or "").strip().lower()[:2]
                    lang2 = (b2.get("language") or "").strip().lower()[:2]

                    if same_author:
                        if lang1 and lang2 and lang1 != lang2:
                            _add_review(
                                "possible_translation",
                                b1["id"],
                                b2["id"],
                                f"Possível tradução da mesma obra ({lang1} vs {lang2}) com mesmo autor.",
                                {"languages": [lang1, lang2], "main_title_key": mt_key},
                                0.84,
                                suggested_work_id=b1.get("bib_work_id"),
                            )
                        else:
                            _add_review(
                                "possible_same_work",
                                b1["id"],
                                b2["id"],
                                "Possíveis edições distintas da mesma obra (mesmo título principal e autor).",
                                {"main_title_key": mt_key},
                                0.80,
                                suggested_work_id=b1.get("bib_work_id"),
                            )
                    else:
                        # Título semelhante mas autores diferentes ou ausentes -> ambíguo, nunca agrupa sozinho!
                        _add_review(
                            "ambiguous_association",
                            b1["id"],
                            b2["id"],
                            "Títulos semelhantes sem confirmação de autoria idêntica; mantidos separados para revisão.",
                            {"main_title_key": mt_key, "authors": [b1.get("author"), b2.get("author")]},
                            0.45,
                        )

        # 4. Documentos sem classificação temática (permanecem acessíveis e rastreáveis)
        unclassified = cursor.execute(
            """
            SELECT b.id, b.bib_work_id FROM books b
            LEFT JOIN work_categories wc ON wc.work_id = b.bib_work_id
            WHERE b.is_missing = 0 AND wc.work_id IS NULL;
            """
        ).fetchall()
        summary["unclassified_document"] = len(unclassified)

    return summary


def approve_review_association(
    review_id: str,
    admin_user_id: int,
    merge_as_same_edition: bool = False,
) -> Optional[Dict[str, Any]]:
    """
    Aprova uma sugestão de associação bibliográfica de forma reversível,
    salvando o estado anterior em `previous_state_json` e preservando todos os dados pessoais em `books.id`.
    """
    with get_db() as conn:
        cursor = conn.cursor()
        item = cursor.execute(
            "SELECT * FROM bibliographic_review_items WHERE id = ?;",
            (review_id,),
        ).fetchone()
        if not item or not item["secondary_book_id"]:
            return None

        primary = cursor.execute(
            "SELECT id, bib_work_id, edition_id FROM books WHERE id = ?;",
            (item["primary_book_id"],),
        ).fetchone()
        secondary = cursor.execute(
            "SELECT id, bib_work_id, edition_id FROM books WHERE id = ?;",
            (item["secondary_book_id"],),
        ).fetchone()
        if not primary or not secondary or not primary["bib_work_id"] or not primary["edition_id"]:
            return None

        previous_state = {
            "secondary_book_id": secondary["id"],
            "previous_work_id": secondary["bib_work_id"],
            "previous_edition_id": secondary["edition_id"],
        }

        target_work_id = primary["bib_work_id"]
        if merge_as_same_edition:
            target_edition_id = primary["edition_id"]
            cursor.execute(
                "UPDATE books SET bib_work_id = ?, edition_id = ? WHERE id = ?;",
                (target_work_id, target_edition_id, secondary["id"]),
            )
        else:
            # Mantém edição própria da tradução/edição, apenas vinculando-a à mesma obra!
            target_edition_id = secondary["edition_id"]
            if target_edition_id:
                cursor.execute(
                    "UPDATE editions SET work_id = ? WHERE id = ?;",
                    (target_work_id, target_edition_id),
                )
            cursor.execute(
                "UPDATE books SET bib_work_id = ? WHERE id = ?;",
                (target_work_id, secondary["id"]),
            )

        cursor.execute(
            """
            UPDATE bibliographic_review_items
            SET status = 'approved', previous_state_json = ?, resolved_by = ?,
                resolved_at = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?;
            """,
            (json.dumps(previous_state), admin_user_id, review_id),
        )
        return {
            "review_id": review_id,
            "status": "approved",
            "work_id": target_work_id,
            "edition_id": target_edition_id,
            "reversible": True,
        }


def revert_review_association(review_id: str, admin_user_id: int) -> Optional[Dict[str, Any]]:
    """
    Desfaz uma associação previamente aprovada sem perder progresso, anotações ou marcações.
    """
    with get_db() as conn:
        cursor = conn.cursor()
        item = cursor.execute(
            "SELECT * FROM bibliographic_review_items WHERE id = ? AND status = 'approved';",
            (review_id,),
        ).fetchone()
        if not item or not item["previous_state_json"]:
            return None

        prev = json.loads(item["previous_state_json"])
        sec_id = prev.get("secondary_book_id")
        prev_work_id = prev.get("previous_work_id")
        prev_edition_id = prev.get("previous_edition_id")
        if not sec_id or not prev_work_id or not prev_edition_id:
            return None

        cursor.execute(
            "UPDATE editions SET work_id = ? WHERE id = ?;",
            (prev_work_id, prev_edition_id),
        )
        cursor.execute(
            "UPDATE books SET bib_work_id = ?, edition_id = ? WHERE id = ?;",
            (prev_work_id, prev_edition_id, sec_id),
        )
        cursor.execute(
            """
            UPDATE bibliographic_review_items
            SET status = 'reverted', resolved_by = ?,
                resolved_at = CURRENT_TIMESTAMP, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?;
            """,
            (admin_user_id, review_id),
        )
        return {
            "review_id": review_id,
            "status": "reverted",
            "book_id": sec_id,
            "restored_work_id": prev_work_id,
            "restored_edition_id": prev_edition_id,
        }


# ---------------------------------------------------------------------------
# Consultas de Bibliotecas, Obras, Edições, Autores, Séries e Filtros
# ---------------------------------------------------------------------------

def create_virtual_library(
    name: str,
    description: str = "",
    rules: Optional[List[Dict[str, str]]] = None,
    work_ids: Optional[List[str]] = None,
    created_by: Optional[int] = None,
) -> Dict[str, Any]:
    """Cria uma biblioteca virtual baseada em regras e/ou seleção manual (nunca amplia permissões)."""
    clean_name = name.strip()
    if not clean_name:
        raise ValueError("Nome da biblioteca é obrigatório.")
    with get_db() as conn:
        cursor = conn.cursor()
        lib_id = f"lib-virt-{uuid.uuid4().hex[:12]}"
        base_slug = make_slug(clean_name, fallback="virtual")
        slug = base_slug
        suffix = 2
        while cursor.execute("SELECT 1 FROM libraries WHERE slug = ?;", (slug,)).fetchone():
            slug = f"{base_slug}-{suffix}"
            suffix += 1
        cursor.execute(
            """
            INSERT INTO libraries (id, slug, name, description, kind, is_active)
            VALUES (?, ?, ?, ?, 'virtual', 1);
            """,
            (lib_id, slug, clean_name, (description or "").strip()),
        )
        for r in rules or []:
            rtype = (r.get("rule_type") or "").strip()
            rval = str(r.get("rule_value") or "").strip()
            if rtype and rval:
                cursor.execute(
                    """
                    INSERT INTO library_rules (id, library_id, rule_type, rule_value)
                    VALUES (?, ?, ?, ?);
                    """,
                    (str(uuid.uuid4()), lib_id, rtype, rval),
                )
        for wid in work_ids or []:
            cursor.execute(
                """
                INSERT OR IGNORE INTO library_works (library_id, work_id, added_by_user_id)
                VALUES (?, ?, ?);
                """,
                (lib_id, wid, created_by),
            )
        return {"id": lib_id, "slug": slug, "name": clean_name, "kind": "virtual"}


def _build_library_work_filter_sql(
    conn: sqlite3.Connection,
    library_id: str,
    book_alias: str = "b",
) -> Optional[Tuple[str, List[Any]]]:
    lib = conn.execute(
        "SELECT id, kind FROM libraries WHERE id = ? AND is_active = 1;",
        (library_id,),
    ).fetchone()
    if not lib:
        return None

    if lib["kind"] == "physical":
        sids = [
            r["source_id"]
            for r in conn.execute(
                "SELECT source_id FROM library_source_links WHERE library_id = ?;",
                (library_id,),
            ).fetchall()
        ]
        if not sids:
            return "1=0", []
        ph = ",".join(["?"] * len(sids))
        return f"{book_alias}.source_id IN ({ph})", sids

    # Biblioteca virtual: união de library_works explícitos + regras definidas em library_rules
    clauses = [
        f"EXISTS (SELECT 1 FROM library_works lw WHERE lw.library_id = ? AND lw.work_id = {book_alias}.bib_work_id)"
    ]
    params: List[Any] = [library_id]
    rules = conn.execute(
        "SELECT rule_type, rule_value FROM library_rules WHERE library_id = ?;",
        (library_id,),
    ).fetchall()
    for r in rules:
        rt, rv = r["rule_type"], r["rule_value"]
        if rt == "source" and rv.isdigit():
            clauses.append(f"{book_alias}.source_id = ?")
            params.append(int(rv))
        elif rt == "category" and rv.isdigit():
            clauses.append(
                f"EXISTS (SELECT 1 FROM work_categories wc WHERE wc.work_id = {book_alias}.bib_work_id AND wc.category_id = ?)"
            )
            params.append(int(rv))
        elif rt == "subcategory" and rv.isdigit():
            clauses.append(
                f"EXISTS (SELECT 1 FROM work_categories wc WHERE wc.work_id = {book_alias}.bib_work_id AND wc.subcategory_id = ?)"
            )
            params.append(int(rv))
        elif rt == "tag":
            clauses.append(
                f"EXISTS (SELECT 1 FROM work_tags wt JOIN tags t ON t.id = wt.tag_id WHERE wt.work_id = {book_alias}.bib_work_id AND (t.id = ? OR t.normalized_key = ?))"
            )
            params.extend([rv, normalize_key(rv)])
        elif rt == "format":
            clauses.append(f"lower({book_alias}.format) = lower(?)")
            params.append(rv)
        elif rt == "language":
            clauses.append(f"lower(COALESCE({book_alias}.language, '')) LIKE lower(?)")
            params.append(f"{rv[:2]}%")
        elif rt == "document_kind":
            clauses.append(f"{book_alias}.document_kind = ?")
            params.append(rv)
        elif rt == "path_prefix":
            clauses.append(f"{book_alias}.rel_path LIKE ?")
            params.append(f"{rv.rstrip('/')}/%")

    return "(" + " OR ".join(clauses) + ")", params


def list_libraries(user_id: int, user_role: str = "reader") -> List[Dict[str, Any]]:
    """
    Lista todas as bibliotecas estruturais (físicas e virtuais) com contagens reais
    de obras e arquivos autorizados para o usuário.
    Nunca inclui prateleiras dinâmicas ou estados pessoais de leitura.
    """
    with get_db() as conn:
        allowed_sources = get_allowed_source_ids(conn, user_id, user_role)
        src_sql, src_params = _source_filter_sql("b", allowed_sources)

        libs = conn.execute(
            """
            SELECT id, slug, name, description, kind, icon, display_order
            FROM libraries
            WHERE is_active = 1
            ORDER BY display_order ASC, name ASC;
            """
        ).fetchall()

        results: List[Dict[str, Any]] = []
        for lib in libs:
            lib_filter = _build_library_work_filter_sql(conn, lib["id"], "b")
            if not lib_filter:
                continue
            lf_sql, lf_params = lib_filter
            counts = conn.execute(
                f"""
                SELECT COUNT(DISTINCT b.bib_work_id) AS work_count,
                       COUNT(b.id) AS file_count
                FROM books b
                WHERE b.is_missing = 0 AND b.bib_work_id IS NOT NULL
                  AND {src_sql} AND {lf_sql};
                """,
                src_params + lf_params,
            ).fetchone()

            # Amostra de até 4 capas representativas (apenas de arquivos autorizados)
            cover_rows = conn.execute(
                f"""
                SELECT b.id FROM books b
                WHERE b.is_missing = 0 AND b.bib_work_id IS NOT NULL
                  AND {src_sql} AND {lf_sql}
                ORDER BY b.created_at DESC
                LIMIT 4;
                """,
                src_params + lf_params,
            ).fetchall()

            results.append(
                {
                    "id": lib["id"],
                    "slug": lib["slug"],
                    "name": lib["name"],
                    "description": lib["description"] or "",
                    "kind": lib["kind"],
                    "icon": lib["icon"] or "library",
                    "work_count": int(counts["work_count"] or 0),
                    "file_count": int(counts["file_count"] or 0),
                    "sample_book_ids": [r["id"] for r in cover_rows],
                }
            )
        return results


def list_works(
    user_id: int,
    user_role: str = "reader",
    library_id: Optional[str] = None,
    category_id: Optional[int] = None,
    subcategory_id: Optional[int] = None,
    author_id: Optional[str] = None,
    series_id: Optional[str] = None,
    tag_id: Optional[str] = None,
    document_kind: Optional[str] = None,
    file_format: Optional[str] = None,
    language: Optional[str] = None,
    reading_status: Optional[str] = None,
    unclassified_only: bool = False,
    q: Optional[str] = None,
    sort: str = "title",
    limit: int = 36,
    offset: int = 0,
) -> Dict[str, Any]:
    """
    Consulta paginada e sem N+1 de obras (`works`) com filtros hierárquicos,
    busca insensível a acentos por relevância e isolamento por fonte/usuário.
    """
    limit = max(1, min(int(limit), 100))
    offset = max(0, int(offset))

    with get_db() as conn:
        allowed_sources = get_allowed_source_ids(conn, user_id, user_role)
        src_sql, src_params = _source_filter_sql("b", allowed_sources)

        # Valida coerência hierárquica: subcategory_id deve pertencer a category_id quando ambos fornecidos
        if category_id is not None and subcategory_id is not None:
            sub_ok = conn.execute(
                "SELECT 1 FROM subcategories WHERE id = ? AND category_id = ?;",
                (subcategory_id, category_id),
            ).fetchone()
            if not sub_ok:
                return {"items": [], "total": 0, "limit": limit, "offset": offset, "has_more": False}

        where_clauses = ["b.is_missing = 0", "b.bib_work_id IS NOT NULL", src_sql]
        params: List[Any] = list(src_params)

        if library_id:
            lib_filter = _build_library_work_filter_sql(conn, library_id, "b")
            if not lib_filter:
                return {"items": [], "total": 0, "limit": limit, "offset": offset, "has_more": False}
            lf_sql, lf_params = lib_filter
            where_clauses.append(lf_sql)
            params.extend(lf_params)

        if unclassified_only:
            where_clauses.append(
                "NOT EXISTS (SELECT 1 FROM work_categories wc WHERE wc.work_id = w.id)"
            )
        else:
            if category_id is not None:
                if subcategory_id is not None:
                    where_clauses.append(
                        "EXISTS (SELECT 1 FROM work_categories wc WHERE wc.work_id = w.id AND wc.category_id = ? AND wc.subcategory_id = ?)"
                    )
                    params.extend([category_id, subcategory_id])
                else:
                    where_clauses.append(
                        "EXISTS (SELECT 1 FROM work_categories wc WHERE wc.work_id = w.id AND wc.category_id = ?)"
                    )
                    params.append(category_id)
            elif subcategory_id is not None:
                where_clauses.append(
                    "EXISTS (SELECT 1 FROM work_categories wc WHERE wc.work_id = w.id AND wc.subcategory_id = ?)"
                )
                params.append(subcategory_id)

        if author_id:
            where_clauses.append(
                "EXISTS (SELECT 1 FROM work_authors wa WHERE wa.work_id = w.id AND wa.author_id = ?)"
            )
            params.append(author_id)

        if series_id:
            where_clauses.append("w.series_id = ?")
            params.append(series_id)

        if tag_id:
            where_clauses.append(
                "EXISTS (SELECT 1 FROM work_tags wt WHERE wt.work_id = w.id AND wt.tag_id = ?)"
            )
            params.append(tag_id)

        if document_kind:
            where_clauses.append("w.document_kind = ?")
            params.append(document_kind)

        if file_format:
            where_clauses.append("lower(b.format) = lower(?)")
            params.append(file_format)

        if language and language.strip():
            lang_norm = language.strip().lower()[:2]
            where_clauses.append(
                "(lower(substr(COALESCE(b.language, ''), 1, 2)) = ? OR lower(substr(COALESCE(w.original_language, ''), 1, 2)) = ?)"
            )
            params.extend([lang_norm, lang_norm])

        if reading_status in ("reading", "unstarted", "completed"):
            if reading_status == "completed":
                where_clauses.append(
                    """EXISTS (
                        SELECT 1 FROM books b2
                        JOIN reading_progress rp2 ON rp2.book_id = b2.id AND rp2.user_id = ?
                        WHERE b2.bib_work_id = w.id AND b2.is_missing = 0
                          AND (COALESCE(rp2.is_completed_manual, 0) = 1
                               OR COALESCE(rp2.percentage, 0) >= 99.5
                               OR (b2.page_count > 1 AND rp2.current_page >= b2.page_count))
                    )"""
                )
                params.append(user_id)
            elif reading_status == "reading":
                where_clauses.append(
                    """EXISTS (
                        SELECT 1 FROM books b2
                        JOIN reading_progress rp2 ON rp2.book_id = b2.id AND rp2.user_id = ?
                        WHERE b2.bib_work_id = w.id AND b2.is_missing = 0
                          AND COALESCE(rp2.is_completed_manual, 0) = 0
                          AND COALESCE(rp2.percentage, 0) < 99.5
                          AND (rp2.current_page > 0 OR COALESCE(rp2.percentage, 0) > 0)
                    )"""
                )
                params.append(user_id)
            else:  # unstarted
                where_clauses.append(
                    """NOT EXISTS (
                        SELECT 1 FROM books b2
                        JOIN reading_progress rp2 ON rp2.book_id = b2.id AND rp2.user_id = ?
                        WHERE b2.bib_work_id = w.id AND b2.is_missing = 0
                          AND (rp2.current_page > 0 OR COALESCE(rp2.percentage, 0) > 0 OR COALESCE(rp2.is_completed_manual, 0) = 1)
                    )"""
                )
                params.append(user_id)

        where_sql = " AND ".join(where_clauses)
        q_clean = (q or "").strip()
        q_norm = normalize_key(q_clean)
        q_digits = re.sub(r"[^0-9xX]", "", q_clean)

        if q_clean and (q_norm or q_digits):
            # Busca insensível a acentos e caixa com ordenação por relevância (zero dependência externa)
            cand_rows = conn.execute(
                f"""
                SELECT w.id, w.canonical_title, w.sort_title, w.original_title, w.original_language,
                       w.series_id, w.series_index, w.volume_label, w.document_kind,
                       s.name AS series_name,
                       COUNT(DISTINCT b.edition_id) AS edition_count,
                       COUNT(DISTINCT b.id) AS file_count,
                       MIN(b.id) AS primary_book_id,
                       GROUP_CONCAT(DISTINCT lower(b.format)) AS formats_csv,
                       MAX(b.publish_year) AS latest_year,
                       MAX(b.created_at) AS latest_added_at,
                       GROUP_CONCAT(DISTINCT COALESCE(b.isbn13, '')) AS isbns_csv,
                       GROUP_CONCAT(DISTINCT COALESCE(b.isbn10, '')) AS isbn10s_csv,
                       GROUP_CONCAT(DISTINCT COALESCE(b.author, '')) AS raw_authors_csv,
                       COALESCE((
                           SELECT GROUP_CONCAT(a.name, ' | ')
                           FROM work_authors wa JOIN authors a ON a.id = wa.author_id
                           WHERE wa.work_id = w.id
                       ), '') AS norm_authors_csv,
                       COALESCE((
                           SELECT MIN(a.sort_name)
                           FROM work_authors wa JOIN authors a ON a.id = wa.author_id
                           WHERE wa.work_id = w.id
                       ), 'zzz') AS first_author_sort
                FROM works w
                JOIN books b ON b.bib_work_id = w.id
                LEFT JOIN series s ON s.id = w.series_id
                WHERE {where_sql}
                GROUP BY w.id;
                """,
                params,
            ).fetchall()

            q_tokens = [tok for tok in q_norm.split() if tok]
            scored: List[Tuple[float, sqlite3.Row]] = []
            for r in cand_rows:
                t_norm = normalize_key(r["canonical_title"])
                ot_norm = normalize_key(r["original_title"])
                a_norm = normalize_key(f"{r['norm_authors_csv']} {r['raw_authors_csv']}")
                s_norm = normalize_key(r["series_name"])
                isbns_norm = re.sub(r"[^0-9xX]", "", f"{r['isbns_csv']} {r['isbn10s_csv']}")

                rel = 0.0
                if q_digits and len(q_digits) >= 8 and q_digits in isbns_norm:
                    rel = 120.0
                elif q_norm:
                    if t_norm == q_norm:
                        rel = 110.0
                    elif t_norm.startswith(q_norm):
                        rel = 95.0
                    elif q_norm in t_norm:
                        rel = 80.0
                    elif ot_norm and q_norm in ot_norm:
                        rel = 72.0
                    elif a_norm and q_norm in a_norm:
                        rel = 68.0
                    elif s_norm and q_norm in s_norm:
                        rel = 60.0
                    elif q_tokens:
                        hay = f"{t_norm} {ot_norm} {a_norm} {s_norm}"
                        matched = sum(1 for tok in q_tokens if tok in hay)
                        if matched == len(q_tokens):
                            rel = 55.0
                if rel > 0.0:
                    scored.append((rel, r))

            if sort == "author":
                scored.sort(key=lambda item: (item[1]["first_author_sort"] or "zzz", item[1]["sort_title"]))
            elif sort == "recent":
                scored.sort(key=lambda item: (item[1]["latest_added_at"] or "", item[1]["sort_title"]), reverse=True)
            elif sort == "title":
                scored.sort(key=lambda item: (item[1]["sort_title"], item[1]["id"]))
            else:
                scored.sort(key=lambda item: (-item[0], item[1]["sort_title"], item[1]["id"]))

            total = len(scored)
            if total == 0 or offset >= total:
                return {"items": [], "total": total, "limit": limit, "offset": offset, "has_more": False}
            work_rows = [r for _, r in scored[offset : offset + limit]]
        else:
            order_map = {
                "title": "w.sort_title ASC, w.id ASC",
                "author": "first_author_sort ASC, w.sort_title ASC, w.id ASC",
                "recent": "MAX(b.created_at) DESC, w.sort_title ASC",
                "series": "COALESCE(w.series_index, 999999) ASC, w.sort_title ASC",
                "year_desc": "COALESCE(MAX(b.publish_year), 0) DESC, w.sort_title ASC",
            }
            order_sql = order_map.get(sort, order_map["title"])

            total_row = conn.execute(
                f"""
                SELECT COUNT(DISTINCT w.id) AS total
                FROM works w
                JOIN books b ON b.bib_work_id = w.id
                WHERE {where_sql};
                """,
                params,
            ).fetchone()
            total = int(total_row["total"] or 0)

            if total == 0 or offset >= total:
                return {"items": [], "total": total, "limit": limit, "offset": offset, "has_more": False}

            work_rows = conn.execute(
                f"""
                SELECT w.id, w.canonical_title, w.sort_title, w.original_title, w.original_language,
                       w.series_id, w.series_index, w.volume_label, w.document_kind,
                       s.name AS series_name,
                       COUNT(DISTINCT b.edition_id) AS edition_count,
                       COUNT(DISTINCT b.id) AS file_count,
                       MIN(b.id) AS primary_book_id,
                       GROUP_CONCAT(DISTINCT lower(b.format)) AS formats_csv,
                       MAX(b.publish_year) AS latest_year,
                       MAX(b.created_at) AS latest_added_at,
                       COALESCE((
                           SELECT MIN(a.sort_name)
                           FROM work_authors wa JOIN authors a ON a.id = wa.author_id
                           WHERE wa.work_id = w.id
                       ), 'zzz') AS first_author_sort
                FROM works w
                JOIN books b ON b.bib_work_id = w.id
                LEFT JOIN series s ON s.id = w.series_id
                WHERE {where_sql}
                GROUP BY w.id
                ORDER BY {order_sql}
                LIMIT ? OFFSET ?;
                """,
                params + [limit, offset],
            ).fetchall()

        work_ids = [r["id"] for r in work_rows]
        ph_w = ",".join(["?"] * len(work_ids))

        # Batch load authors (zero N+1)
        authors_by_work: Dict[str, List[Dict[str, Any]]] = {}
        for ar in conn.execute(
            f"""
            SELECT wa.work_id, a.id, a.name, wa.role
            FROM work_authors wa
            JOIN authors a ON a.id = wa.author_id
            WHERE wa.work_id IN ({ph_w})
            ORDER BY wa.display_order ASC, a.sort_name ASC;
            """,
            work_ids,
        ).fetchall():
            authors_by_work.setdefault(ar["work_id"], []).append(
                {"id": ar["id"], "name": ar["name"], "role": ar["role"]}
            )

        # Batch load categories (zero N+1)
        cats_by_work: Dict[str, List[Dict[str, Any]]] = {}
        for cr in conn.execute(
            f"""
            SELECT wc.work_id, c.id AS category_id, c.name AS category_name,
                   sc.id AS subcategory_id, sc.name AS subcategory_name
            FROM work_categories wc
            JOIN categories c ON c.id = wc.category_id
            LEFT JOIN subcategories sc ON sc.id = wc.subcategory_id
            WHERE wc.work_id IN ({ph_w});
            """,
            work_ids,
        ).fetchall():
            cats_by_work.setdefault(cr["work_id"], []).append(
                {
                    "category_id": cr["category_id"],
                    "category_name": cr["category_name"],
                    "subcategory_id": cr["subcategory_id"],
                    "subcategory_name": cr["subcategory_name"],
                }
            )

        # Batch load user reading progress on authorized files (zero N+1)
        prog_by_work: Dict[str, float] = {}
        for pr in conn.execute(
            f"""
            SELECT b.bib_work_id,
                   MAX(CASE
                       WHEN COALESCE(rp.is_completed_manual, 0) = 1 THEN 1.0
                       WHEN COALESCE(rp.percentage, 0) > 0 THEN MIN(1.0, rp.percentage / 100.0)
                       WHEN b.page_count > 0 THEN MIN(1.0, CAST(rp.current_page AS REAL) / b.page_count)
                       ELSE 0.0
                   END) AS max_pct
            FROM books b
            JOIN reading_progress rp ON rp.book_id = b.id AND rp.user_id = ?
            WHERE b.bib_work_id IN ({ph_w}) AND b.is_missing = 0 AND {src_sql}
            GROUP BY b.bib_work_id;
            """,
            [user_id] + work_ids + src_params,
        ).fetchall():
            prog_by_work[pr["bib_work_id"]] = round(float(pr["max_pct"] or 0.0) * 100.0, 1)

        # Batch load user favorite / want_to_read flags (zero N+1)
        personal_by_work: Dict[str, Tuple[bool, bool]] = {}
        for br in conn.execute(
            f"""
            SELECT b.bib_work_id,
                   MAX(COALESCE(r.is_favorite, 0)) AS is_fav,
                   MAX(COALESCE(r.want_to_read, 0)) AS is_wtr
            FROM books b
            JOIN book_reviews r ON r.book_id = b.id AND r.user_id = ?
            WHERE b.bib_work_id IN ({ph_w}) AND b.is_missing = 0 AND {src_sql}
            GROUP BY b.bib_work_id;
            """,
            [user_id] + work_ids + src_params,
        ).fetchall():
            personal_by_work[br["bib_work_id"]] = (bool(br["is_fav"]), bool(br["is_wtr"]))

        items = []
        for r in work_rows:
            wid = r["id"]
            formats = sorted({f for f in (r["formats_csv"] or "").split(",") if f})
            is_fav, is_wtr = personal_by_work.get(wid, (False, False))
            items.append(
                {
                    "id": wid,
                    "title": r["canonical_title"],
                    "original_title": r["original_title"],
                    "language": r["original_language"],
                    "document_kind": r["document_kind"],
                    "series_id": r["series_id"],
                    "series_name": r["series_name"],
                    "series_index": r["series_index"],
                    "volume_label": r["volume_label"],
                    "edition_count": int(r["edition_count"] or 0),
                    "file_count": int(r["file_count"] or 0),
                    "primary_book_id": r["primary_book_id"],
                    "formats": formats,
                    "publish_year": r["latest_year"],
                    "authors": authors_by_work.get(wid, []),
                    "categories": cats_by_work.get(wid, []),
                    "progress_percent": prog_by_work.get(wid, 0.0),
                    "is_favorite": is_fav,
                    "want_to_read": is_wtr,
                }
            )

        return {
            "items": items,
            "total": total,
            "limit": limit,
            "offset": offset,
            "has_more": (offset + len(items)) < total,
        }


def get_work_detail(work_id: str, user_id: int, user_role: str = "reader") -> Optional[Dict[str, Any]]:
    """
    Retorna detalhes completos de uma obra, suas edições e arquivos físicos autorizados.
    Nunca expõe edições ou arquivos pertencentes a fontes não autorizadas ao usuário.
    """
    with get_db() as conn:
        allowed_sources = get_allowed_source_ids(conn, user_id, user_role)
        src_sql, src_params = _source_filter_sql("b", allowed_sources)

        work = conn.execute(
            """
            SELECT w.*, s.name AS series_name
            FROM works w
            LEFT JOIN series s ON s.id = w.series_id
            WHERE w.id = ?;
            """,
            (work_id,),
        ).fetchone()
        if not work:
            return None

        # Carrega apenas arquivos físicos autorizados desta obra
        file_rows = conn.execute(
            f"""
            SELECT b.id, b.source_id, b.edition_id, b.title, b.subtitle, b.filename, b.format,
                   b.filesize, b.page_count, b.isbn10, b.isbn13, b.language,
                   b.publisher, b.publish_year, b.edition, b.volume, b.cover_type,
                   b.identification_status, b.document_kind,
                   rp.current_page, rp.progress_locator, rp.percentage,
                   COALESCE(rp.is_completed_manual, 0) AS is_completed_manual,
                   rp.updated_at AS last_read_at
            FROM books b
            LEFT JOIN reading_progress rp ON rp.book_id = b.id AND rp.user_id = ?
            WHERE b.bib_work_id = ? AND b.is_missing = 0 AND {src_sql}
            ORDER BY b.created_at ASC, b.id ASC;
            """,
            [user_id, work_id] + src_params,
        ).fetchall()

        # Se não há nenhum arquivo autorizado para este usuário, obra é invisível (anti-vazamento)
        if not file_rows:
            return None

        authorized_book_ids = [r["id"] for r in file_rows]
        ph_b = ",".join(["?"] * len(authorized_book_ids))

        # Contagens pessoais por arquivo (destaques, notas, marcadores — estritamente user_id, zero N+1)
        hl_counts = {
            r["book_id"]: int(r["c"])
            for r in conn.execute(
                f"SELECT book_id, COUNT(*) AS c FROM highlights WHERE user_id = ? AND book_id IN ({ph_b}) GROUP BY book_id;",
                [user_id] + authorized_book_ids,
            ).fetchall()
        }
        note_counts = {
            r["book_id"]: int(r["c"])
            for r in conn.execute(
                f"SELECT book_id, COUNT(*) AS c FROM notes WHERE user_id = ? AND book_id IN ({ph_b}) GROUP BY book_id;",
                [user_id] + authorized_book_ids,
            ).fetchall()
        }
        bm_counts = {
            r["book_id"]: int(r["c"])
            for r in conn.execute(
                f"SELECT book_id, COUNT(*) AS c FROM bookmarks WHERE user_id = ? AND book_id IN ({ph_b}) GROUP BY book_id;",
                [user_id] + authorized_book_ids,
            ).fetchall()
        }

        authorized_edition_ids = sorted({r["edition_id"] for r in file_rows if r["edition_id"]})
        editions_map: Dict[str, Dict[str, Any]] = {}
        if authorized_edition_ids:
            ph_e = ",".join(["?"] * len(authorized_edition_ids))
            for er in conn.execute(
                f"SELECT * FROM editions WHERE id IN ({ph_e}) ORDER BY publish_year DESC, created_at ASC;",
                authorized_edition_ids,
            ).fetchall():
                ed = dict(er)
                if ed.get("edition_label"):
                    ed["edition_label"] = " ".join(str(ed["edition_label"]).split())
                ed["files"] = []
                editions_map[ed["id"]] = ed

        active_file: Optional[Dict[str, Any]] = None
        for fr in file_rows:
            fd = dict(fr)
            cur_pg = int(fd.get("current_page") or 0)
            pg_cnt = int(fd.get("page_count") or 0)
            raw_pct = float(fd.get("percentage") or 0.0)
            is_comp = bool(fd.get("is_completed_manual")) or raw_pct >= 99.5 or (pg_cnt > 1 and cur_pg >= pg_cnt)
            if is_comp:
                pct = 100.0
            elif raw_pct > 0:
                pct = round(min(100.0, raw_pct), 1)
            elif pg_cnt > 0 and cur_pg > 0:
                pct = round(min(100.0, (cur_pg / pg_cnt) * 100.0), 1)
            else:
                pct = 0.0
            fd["progress_percent"] = pct
            fd["is_completed"] = is_comp
            fd["highlights_count"] = hl_counts.get(fd["id"], 0)
            fd["notes_count"] = note_counts.get(fd["id"], 0)
            fd["bookmarks_count"] = bm_counts.get(fd["id"], 0)

            if fd.get("last_read_at") and (
                active_file is None or (fd["last_read_at"] > (active_file.get("last_read_at") or ""))
            ):
                active_file = fd

            eid = fd.get("edition_id")
            if eid and eid in editions_map:
                editions_map[eid]["files"].append(fd)

        if active_file is None:
            active_file = dict(file_rows[0])
            active_file["progress_percent"] = 0.0
            active_file["is_completed"] = False

        # Estado pessoal (favorito, quero ler e coleções do usuário atual)
        rev_row = conn.execute(
            f"""
            SELECT MAX(COALESCE(is_favorite, 0)) AS is_fav,
                   MAX(COALESCE(want_to_read, 0)) AS is_wtr
            FROM book_reviews
            WHERE user_id = ? AND book_id IN ({ph_b});
            """,
            [user_id] + authorized_book_ids,
        ).fetchone()
        is_favorite = bool(rev_row["is_fav"]) if rev_row else False
        want_to_read = bool(rev_row["is_wtr"]) if rev_row else False

        user_collections = [
            {
                "id": r["id"],
                "name": r["name"],
                "contains_book": bool(r["has_book"]),
            }
            for r in conn.execute(
                f"""
                SELECT c.id, c.name,
                       EXISTS (
                           SELECT 1 FROM collection_books cb
                           WHERE cb.collection_id = c.id AND cb.book_id IN ({ph_b})
                       ) AS has_book
                FROM collections c
                WHERE c.user_id = ?
                ORDER BY c.name ASC;
                """,
                authorized_book_ids + [user_id],
            ).fetchall()
        ]

        authors = [
            dict(r)
            for r in conn.execute(
                """
                SELECT a.id, a.name, a.sort_name, wa.role, wa.display_order
                FROM work_authors wa
                JOIN authors a ON a.id = wa.author_id
                WHERE wa.work_id = ?
                ORDER BY wa.display_order ASC, a.sort_name ASC;
                """,
                (work_id,),
            ).fetchall()
        ]

        categories = [
            dict(r)
            for r in conn.execute(
                """
                SELECT c.id AS category_id, c.name AS category_name,
                       sc.id AS subcategory_id, sc.name AS subcategory_name
                FROM work_categories wc
                JOIN categories c ON c.id = wc.category_id
                LEFT JOIN subcategories sc ON sc.id = wc.subcategory_id
                WHERE wc.work_id = ?;
                """,
                (work_id,),
            ).fetchall()
        ]

        tags = [
            dict(r)
            for r in conn.execute(
                """
                SELECT t.id, t.name FROM work_tags wt
                JOIN tags t ON t.id = wt.tag_id
                WHERE wt.work_id = ?
                ORDER BY t.name ASC;
                """,
                (work_id,),
            ).fetchall()
        ]

        # Volumes da mesma série (estritamente autorizados por fonte, ordenados por series_index)
        series_volumes: List[Dict[str, Any]] = []
        if work["series_id"]:
            sv_rows = conn.execute(
                f"""
                SELECT w2.id, w2.canonical_title, w2.series_index, w2.volume_label,
                       MIN(b2.id) AS primary_book_id
                FROM works w2
                JOIN books b2 ON b2.bib_work_id = w2.id
                WHERE w2.series_id = ? AND b2.is_missing = 0 AND {src_sql.replace('b.', 'b2.')}
                GROUP BY w2.id
                ORDER BY COALESCE(w2.series_index, 999999) ASC, w2.sort_title ASC;
                """,
                [work["series_id"]] + src_params,
            ).fetchall()
            if len(sv_rows) >= 2:
                series_volumes = [
                    {
                        "id": r["id"],
                        "title": r["canonical_title"],
                        "series_index": r["series_index"],
                        "volume_label": r["volume_label"],
                        "primary_book_id": r["primary_book_id"],
                        "is_current": r["id"] == work["id"],
                    }
                    for r in sv_rows
                ]

        editions_list = list(editions_map.values())
        subtitle = next((e.get("subtitle") for e in editions_list if e.get("subtitle")), None)

        return {
            "id": work["id"],
            "title": work["canonical_title"],
            "subtitle": subtitle,
            "original_title": work["original_title"],
            "original_language": work["original_language"],
            "synopsis": work["synopsis"],
            "document_kind": work["document_kind"],
            "series_id": work["series_id"],
            "series_name": work["series_name"],
            "series_index": work["series_index"],
            "volume_label": work["volume_label"],
            "series_volumes": series_volumes,
            "primary_book_id": file_rows[0]["id"],
            "authors": authors,
            "categories": categories,
            "tags": tags,
            "editions": editions_list,
            "edition_count": len(editions_list),
            "file_count": len(file_rows),
            "personal": {
                "active_book_id": active_file["id"],
                "current_page": int(active_file.get("current_page") or 0),
                "page_count": int(active_file.get("page_count") or 0),
                "progress_percent": float(active_file.get("progress_percent") or 0.0),
                "is_completed": bool(active_file.get("is_completed")),
                "last_read_at": active_file.get("last_read_at"),
                "is_favorite": is_favorite,
                "want_to_read": want_to_read,
                "collections": user_collections,
                "highlights_total": sum(hl_counts.values()),
                "notes_total": sum(note_counts.values()),
                "bookmarks_total": sum(bm_counts.values()),
            },
        }


def list_authors(
    user_id: int,
    user_role: str = "reader",
    q: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> Dict[str, Any]:
    limit = max(1, min(int(limit), 200))
    offset = max(0, int(offset))
    with get_db() as conn:
        allowed_sources = get_allowed_source_ids(conn, user_id, user_role)
        src_sql, src_params = _source_filter_sql("b", allowed_sources)

        where = ["b.is_missing = 0", src_sql]
        params: List[Any] = list(src_params)
        if q and q.strip():
            where.append("(a.name LIKE ? OR a.normalized_key LIKE ?)")
            params.extend([f"%{q.strip()}%", f"%{normalize_key(q)}%"])
        where_sql = " AND ".join(where)

        total = int(
            conn.execute(
                f"""
                SELECT COUNT(DISTINCT a.id)
                FROM authors a
                JOIN work_authors wa ON wa.author_id = a.id
                JOIN books b ON b.bib_work_id = wa.work_id
                WHERE {where_sql};
                """,
                params,
            ).fetchone()[0]
            or 0
        )

        rows = conn.execute(
            f"""
            SELECT a.id, a.name, a.sort_name,
                   COUNT(DISTINCT wa.work_id) AS work_count,
                   COUNT(DISTINCT b.id) AS file_count,
                   GROUP_CONCAT(DISTINCT wa.role) AS roles_csv
            FROM authors a
            JOIN work_authors wa ON wa.author_id = a.id
            JOIN books b ON b.bib_work_id = wa.work_id
            WHERE {where_sql}
            GROUP BY a.id
            ORDER BY work_count DESC, a.sort_name ASC
            LIMIT ? OFFSET ?;
            """,
            params + [limit, offset],
        ).fetchall()

        items = [
            {
                "id": r["id"],
                "name": r["name"],
                "sort_name": r["sort_name"],
                "work_count": int(r["work_count"] or 0),
                "file_count": int(r["file_count"] or 0),
                "roles": sorted({x for x in (r["roles_csv"] or "").split(",") if x}),
            }
            for r in rows
        ]
        return {"items": items, "total": total, "limit": limit, "offset": offset, "has_more": (offset + len(items)) < total}


def list_series(
    user_id: int,
    user_role: str = "reader",
    q: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> Dict[str, Any]:
    limit = max(1, min(int(limit), 200))
    offset = max(0, int(offset))
    with get_db() as conn:
        allowed_sources = get_allowed_source_ids(conn, user_id, user_role)
        src_sql, src_params = _source_filter_sql("b", allowed_sources)

        where = ["b.is_missing = 0", src_sql,
                 "s.id IN (SELECT series_id FROM works WHERE series_id IS NOT NULL GROUP BY series_id HAVING COUNT(*) >= 2)"]
        params: List[Any] = list(src_params)
        if q and q.strip():
            where.append("(s.name LIKE ? OR s.normalized_key LIKE ?)")
            params.extend([f"%{q.strip()}%", f"%{normalize_key(q)}%"])
        where_sql = " AND ".join(where)

        total = int(
            conn.execute(
                f"""
                SELECT COUNT(DISTINCT s.id)
                FROM series s
                JOIN works w ON w.series_id = s.id
                JOIN books b ON b.bib_work_id = w.id
                WHERE {where_sql};
                """,
                params,
            ).fetchone()[0]
            or 0
        )

        rows = conn.execute(
            f"""
            SELECT s.id, s.name, s.description,
                   COUNT(DISTINCT w.id) AS volume_count,
                   MIN(b.id) AS cover_book_id
            FROM series s
            JOIN works w ON w.series_id = s.id
            JOIN books b ON b.bib_work_id = w.id
            WHERE {where_sql}
            GROUP BY s.id
            ORDER BY volume_count DESC, s.sort_name ASC
            LIMIT ? OFFSET ?;
            """,
            params + [limit, offset],
        ).fetchall()

        items = [dict(r) for r in rows]
        return {"items": items, "total": total, "limit": limit, "offset": offset, "has_more": (offset + len(items)) < total}


def get_hierarchical_filters(
    user_id: int,
    user_role: str = "reader",
    library_id: Optional[str] = None,
    category_id: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Retorna filtros hierárquicos consistentes:
    - Categorias com contagem de obras autorizadas.
    - Subcategorias estritamente compatíveis com `category_id` quando selecionado (ou agrupadas por categoria).
    - Tags transversais, tipos de documento e contagem de documentos sem classificação.
    """
    with get_db() as conn:
        allowed_sources = get_allowed_source_ids(conn, user_id, user_role)
        src_sql, src_params = _source_filter_sql("b", allowed_sources)

        base_where = ["b.is_missing = 0", "b.bib_work_id IS NOT NULL", src_sql]
        base_params: List[Any] = list(src_params)
        if library_id:
            lf = _build_library_work_filter_sql(conn, library_id, "b")
            if lf:
                base_where.append(lf[0])
                base_params.extend(lf[1])
        where_sql = " AND ".join(base_where)

        categories = [
            dict(r)
            for r in conn.execute(
                f"""
                SELECT c.id, c.name, COUNT(DISTINCT wc.work_id) AS work_count
                FROM categories c
                JOIN work_categories wc ON wc.category_id = c.id
                JOIN books b ON b.bib_work_id = wc.work_id
                WHERE {where_sql}
                GROUP BY c.id
                ORDER BY c.display_order ASC, c.name ASC;
                """,
                base_params,
            ).fetchall()
        ]

        sub_where = [where_sql]
        sub_params = list(base_params)
        if category_id is not None:
            sub_where.append("sc.category_id = ?")
            sub_params.append(category_id)
        subcategories = [
            dict(r)
            for r in conn.execute(
                f"""
                SELECT sc.id, sc.category_id, sc.name, COUNT(DISTINCT wc.work_id) AS work_count
                FROM subcategories sc
                JOIN work_categories wc ON wc.subcategory_id = sc.id
                JOIN books b ON b.bib_work_id = wc.work_id
                WHERE {' AND '.join(sub_where)}
                GROUP BY sc.id
                ORDER BY sc.name ASC;
                """,
                sub_params,
            ).fetchall()
        ]

        tags = [
            dict(r)
            for r in conn.execute(
                f"""
                SELECT t.id, t.name, COUNT(DISTINCT wt.work_id) AS work_count
                FROM tags t
                JOIN work_tags wt ON wt.tag_id = t.id
                JOIN books b ON b.bib_work_id = wt.work_id
                WHERE {where_sql}
                GROUP BY t.id
                ORDER BY work_count DESC, t.name ASC
                LIMIT 50;
                """,
                base_params,
            ).fetchall()
        ]

        doc_kinds = [
            dict(r)
            for r in conn.execute(
                f"""
                SELECT w.document_kind, COUNT(DISTINCT w.id) AS work_count
                FROM works w
                JOIN books b ON b.bib_work_id = w.id
                WHERE {where_sql}
                GROUP BY w.document_kind
                ORDER BY work_count DESC;
                """,
                base_params,
            ).fetchall()
        ]

        unclassified_count = int(
            conn.execute(
                f"""
                SELECT COUNT(DISTINCT b.bib_work_id)
                FROM books b
                LEFT JOIN work_categories wc ON wc.work_id = b.bib_work_id
                WHERE {where_sql} AND wc.work_id IS NULL;
                """,
                base_params,
            ).fetchone()[0]
            or 0
        )

        languages = [
            {"code": r["lang"], "work_count": int(r["work_count"] or 0)}
            for r in conn.execute(
                f"""
                SELECT lower(substr(trim(COALESCE(NULLIF(b.language, ''), w.original_language)), 1, 2)) AS lang,
                       COUNT(DISTINCT w.id) AS work_count
                FROM works w
                JOIN books b ON b.bib_work_id = w.id
                WHERE {where_sql}
                  AND length(trim(COALESCE(NULLIF(b.language, ''), w.original_language, ''))) >= 2
                GROUP BY lang
                ORDER BY work_count DESC, lang ASC;
                """,
                base_params,
            ).fetchall()
            if r["lang"]
        ]

        formats = [
            {"format": r["fmt"], "work_count": int(r["work_count"] or 0)}
            for r in conn.execute(
                f"""
                SELECT lower(b.format) AS fmt, COUNT(DISTINCT b.bib_work_id) AS work_count
                FROM books b
                WHERE {where_sql} AND b.format IS NOT NULL AND trim(b.format) != ''
                GROUP BY fmt
                ORDER BY work_count DESC, fmt ASC;
                """,
                base_params,
            ).fetchall()
        ]

        return {
            "categories": categories,
            "subcategories": subcategories,
            "tags": tags,
            "document_kinds": doc_kinds,
            "languages": languages,
            "formats": formats,
            "unclassified_count": unclassified_count,
        }


def _enrich_work_cards_by_ids(
    conn: sqlite3.Connection,
    work_ids: List[str],
    user_id: int,
    src_sql: str,
    src_params: List[Any],
) -> Dict[str, Dict[str, Any]]:
    """Carrega em lote metadados compactos de cards para uma lista de work_ids (zero N+1)."""
    if not work_ids:
        return {}
    ph = ",".join(["?"] * len(work_ids))
    rows = conn.execute(
        f"""
        SELECT w.id, w.canonical_title, w.original_title, w.original_language,
               w.series_id, w.series_index, w.volume_label, w.document_kind,
               s.name AS series_name,
               COUNT(DISTINCT b.edition_id) AS edition_count,
               COUNT(DISTINCT b.id) AS file_count,
               MIN(b.id) AS primary_book_id,
               GROUP_CONCAT(DISTINCT lower(b.format)) AS formats_csv,
               MAX(b.publish_year) AS latest_year
        FROM works w
        JOIN books b ON b.bib_work_id = w.id
        LEFT JOIN series s ON s.id = w.series_id
        WHERE w.id IN ({ph}) AND b.is_missing = 0 AND {src_sql}
        GROUP BY w.id;
        """,
        work_ids + src_params,
    ).fetchall()

    authors_by_work: Dict[str, List[Dict[str, Any]]] = {}
    for ar in conn.execute(
        f"""
        SELECT wa.work_id, a.id, a.name, wa.role
        FROM work_authors wa
        JOIN authors a ON a.id = wa.author_id
        WHERE wa.work_id IN ({ph})
        ORDER BY wa.display_order ASC, a.sort_name ASC;
        """,
        work_ids,
    ).fetchall():
        authors_by_work.setdefault(ar["work_id"], []).append(
            {"id": ar["id"], "name": ar["name"], "role": ar["role"]}
        )

    prog_by_work: Dict[str, Dict[str, Any]] = {}
    for pr in conn.execute(
        f"""
        SELECT b.bib_work_id, b.id AS book_id, rp.current_page, b.page_count,
               CASE
                   WHEN COALESCE(rp.is_completed_manual, 0) = 1 THEN 100.0
                   WHEN COALESCE(rp.percentage, 0) > 0 THEN MIN(100.0, rp.percentage)
                   WHEN b.page_count > 0 THEN MIN(100.0, (CAST(rp.current_page AS REAL) / b.page_count) * 100.0)
                   ELSE 0.0
               END AS pct,
               rp.updated_at
        FROM books b
        JOIN reading_progress rp ON rp.book_id = b.id AND rp.user_id = ?
        WHERE b.bib_work_id IN ({ph}) AND b.is_missing = 0 AND {src_sql}
        ORDER BY rp.updated_at DESC;
        """,
        [user_id] + work_ids + src_params,
    ).fetchall():
        if pr["bib_work_id"] not in prog_by_work:
            prog_by_work[pr["bib_work_id"]] = {
                "book_id": pr["book_id"],
                "current_page": int(pr["current_page"] or 0),
                "page_count": int(pr["page_count"] or 0),
                "progress_percent": round(float(pr["pct"] or 0.0), 1),
            }

    personal_by_work: Dict[str, Tuple[bool, bool]] = {}
    for br in conn.execute(
        f"""
        SELECT b.bib_work_id,
               MAX(COALESCE(r.is_favorite, 0)) AS is_fav,
               MAX(COALESCE(r.want_to_read, 0)) AS is_wtr
        FROM books b
        JOIN book_reviews r ON r.book_id = b.id AND r.user_id = ?
        WHERE b.bib_work_id IN ({ph}) AND b.is_missing = 0 AND {src_sql}
        GROUP BY b.bib_work_id;
        """,
        [user_id] + work_ids + src_params,
    ).fetchall():
        personal_by_work[br["bib_work_id"]] = (bool(br["is_fav"]), bool(br["is_wtr"]))

    cards: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        wid = r["id"]
        pinfo = prog_by_work.get(wid)
        is_fav, is_wtr = personal_by_work.get(wid, (False, False))
        cards[wid] = {
            "id": wid,
            "title": r["canonical_title"],
            "original_title": r["original_title"],
            "language": r["original_language"],
            "document_kind": r["document_kind"],
            "series_id": r["series_id"],
            "series_name": r["series_name"],
            "series_index": r["series_index"],
            "volume_label": r["volume_label"],
            "edition_count": int(r["edition_count"] or 0),
            "file_count": int(r["file_count"] or 0),
            "primary_book_id": pinfo["book_id"] if pinfo else r["primary_book_id"],
            "formats": sorted({f for f in (r["formats_csv"] or "").split(",") if f}),
            "publish_year": r["latest_year"],
            "authors": authors_by_work.get(wid, []),
            "progress_percent": pinfo["progress_percent"] if pinfo else 0.0,
            "current_page": pinfo["current_page"] if pinfo else 0,
            "page_count": pinfo["page_count"] if pinfo else 0,
            "is_favorite": is_fav,
            "want_to_read": is_wtr,
        }
    return cards


def get_home_feed(user_id: int, user_role: str = "reader") -> Dict[str, Any]:
    """
    Constrói a página inicial pessoal (Fase 13.5) com regras locais, leves e explicáveis
    (sem LLM, sem repetição de obras entre seções e com isolamento estrito por usuário/fonte).
    """
    from datetime import date

    with get_db() as conn:
        allowed_sources = get_allowed_source_ids(conn, user_id, user_role)
        src_sql, src_params = _source_filter_sql("b", allowed_sources)

        seen_work_ids: set[str] = set()

        # 1. Continuar lendo (progresso real em andamento para este usuário)
        cont_rows = conn.execute(
            f"""
            SELECT b.bib_work_id, MAX(rp.updated_at) AS last_read
            FROM books b
            JOIN reading_progress rp ON rp.book_id = b.id AND rp.user_id = ?
            WHERE b.is_missing = 0 AND b.bib_work_id IS NOT NULL AND {src_sql}
              AND COALESCE(rp.is_completed_manual, 0) = 0
              AND COALESCE(rp.percentage, 0) < 99.5
              AND (rp.current_page > 0 OR COALESCE(rp.percentage, 0) > 0)
            GROUP BY b.bib_work_id
            ORDER BY last_read DESC
            LIMIT 8;
            """,
            [user_id] + src_params,
        ).fetchall()
        cont_ids = [r["bib_work_id"] for r in cont_rows]
        seen_work_ids.update(cont_ids)

        # 2. Quero ler (lista pessoal explícita em book_reviews.want_to_read = 1)
        wtr_rows = conn.execute(
            f"""
            SELECT b.bib_work_id, MAX(br.updated_at) AS marked_at
            FROM books b
            JOIN book_reviews br ON br.book_id = b.id AND br.user_id = ?
            WHERE b.is_missing = 0 AND b.bib_work_id IS NOT NULL AND {src_sql}
              AND br.want_to_read = 1
            GROUP BY b.bib_work_id
            ORDER BY marked_at DESC
            LIMIT 16;
            """,
            [user_id] + src_params,
        ).fetchall()
        wtr_ids = [r["bib_work_id"] for r in wtr_rows if r["bib_work_id"] not in seen_work_ids][:8]
        seen_work_ids.update(wtr_ids)

        # 3. Adicionados recentemente (sem repetir obras já exibidas acima)
        recent_rows = conn.execute(
            f"""
            SELECT b.bib_work_id, MAX(b.created_at) AS added_at
            FROM books b
            WHERE b.is_missing = 0 AND b.bib_work_id IS NOT NULL AND {src_sql}
            GROUP BY b.bib_work_id
            ORDER BY added_at DESC
            LIMIT 28;
            """,
            src_params,
        ).fetchall()
        recent_ids = [r["bib_work_id"] for r in recent_rows if r["bib_work_id"] not in seen_work_ids][:10]
        seen_work_ids.update(recent_ids)

        # 4. Redescobrir (obras ainda não iniciadas pelo usuário, fora das seções anteriores, rotação diária determinística)
        unstarted_rows = conn.execute(
            f"""
            SELECT DISTINCT b.bib_work_id
            FROM books b
            WHERE b.is_missing = 0 AND b.bib_work_id IS NOT NULL AND {src_sql}
              AND NOT EXISTS (
                  SELECT 1 FROM books b2
                  JOIN reading_progress rp2 ON rp2.book_id = b2.id AND rp2.user_id = ?
                  WHERE b2.bib_work_id = b.bib_work_id AND b2.is_missing = 0
                    AND (rp2.current_page > 0 OR COALESCE(rp2.percentage, 0) > 0 OR COALESCE(rp2.is_completed_manual, 0) = 1)
              );
            """,
            src_params + [user_id],
        ).fetchall()
        day_seed = f"{date.today().isoformat()}:{user_id}"
        rediscover_pool = [r["bib_work_id"] for r in unstarted_rows if r["bib_work_id"] not in seen_work_ids]
        rediscover_pool.sort(key=lambda wid: hashlib.md5(f"{day_seed}:{wid}".encode("utf-8")).hexdigest())
        rediscover_ids = rediscover_pool[:8]

        all_ids = cont_ids + wtr_ids + recent_ids + rediscover_ids
        cards_map = _enrich_work_cards_by_ids(conn, all_ids, user_id, src_sql, src_params)

        # 5. Atalhos de exploração (contagens exatas e autorizadas)
        works_count = int(
            conn.execute(
                f"SELECT COUNT(DISTINCT b.bib_work_id) FROM books b WHERE b.is_missing = 0 AND b.bib_work_id IS NOT NULL AND {src_sql};",
                src_params,
            ).fetchone()[0]
            or 0
        )
        authors_count = int(
            conn.execute(
                f"""
                SELECT COUNT(DISTINCT wa.author_id)
                FROM work_authors wa
                JOIN books b ON b.bib_work_id = wa.work_id
                WHERE b.is_missing = 0 AND {src_sql};
                """,
                src_params,
            ).fetchone()[0]
            or 0
        )
        series_count = int(
            conn.execute(
                f"""
                SELECT COUNT(DISTINCT s.id)
                FROM series s
                JOIN works w ON w.series_id = s.id
                JOIN books b ON b.bib_work_id = w.id
                WHERE b.is_missing = 0 AND {src_sql}
                  AND s.id IN (SELECT series_id FROM works WHERE series_id IS NOT NULL GROUP BY series_id HAVING COUNT(*) >= 2);
                """,
                src_params,
            ).fetchone()[0]
            or 0
        )
        categories_count = int(
            conn.execute(
                f"""
                SELECT COUNT(DISTINCT wc.category_id)
                FROM work_categories wc
                JOIN books b ON b.bib_work_id = wc.work_id
                WHERE b.is_missing = 0 AND {src_sql};
                """,
                src_params,
            ).fetchone()[0]
            or 0
        )

    return {
        "continue_reading": [cards_map[wid] for wid in cont_ids if wid in cards_map],
        "want_to_read": [cards_map[wid] for wid in wtr_ids if wid in cards_map],
        "recently_added": [cards_map[wid] for wid in recent_ids if wid in cards_map],
        "rediscover": [cards_map[wid] for wid in rediscover_ids if wid in cards_map],
        "explore_shortcuts": {
            "works": works_count,
            "authors": authors_count,
            "series": series_count,
            "categories": categories_count,
        },
    }


def search_catalog(
    user_id: int,
    user_role: str = "reader",
    q: str = "",
    library_id: Optional[str] = None,
    category_id: Optional[int] = None,
    subcategory_id: Optional[int] = None,
    file_format: Optional[str] = None,
    language: Optional[str] = None,
    reading_status: Optional[str] = None,
    sort: str = "relevance",
    limit: int = 36,
    offset: int = 0,
) -> Dict[str, Any]:
    """
    Busca unificada insensível a acentos retornando obras por relevância, autores e séries compatíveis.
    """
    q_clean = (q or "").strip()
    if not q_clean:
        return {
            "query": "",
            "works": {"items": [], "total": 0, "limit": limit, "offset": offset, "has_more": False},
            "authors": [],
            "series": [],
        }

    works_res = list_works(
        user_id=user_id,
        user_role=user_role,
        library_id=library_id,
        category_id=category_id,
        subcategory_id=subcategory_id,
        file_format=file_format,
        language=language,
        reading_status=reading_status,
        q=q_clean,
        sort=sort,
        limit=limit,
        offset=offset,
    )
    authors_res = list_authors(user_id=user_id, user_role=user_role, q=q_clean, limit=8, offset=0)
    series_res = list_series(user_id=user_id, user_role=user_role, q=q_clean, limit=6, offset=0)
    return {
        "query": q_clean,
        "works": works_res,
        "authors": authors_res["items"],
        "series": series_res["items"],
    }


def get_book_bibliographic_association(
    book_id: str,
    user_id: int,
    user_role: str = "reader",
) -> Optional[Dict[str, Any]]:
    """Consulta a associação bibliográfica de um arquivo físico específico respeitando permissões."""
    with get_db() as conn:
        allowed_sources = get_allowed_source_ids(conn, user_id, user_role)
        src_sql, src_params = _source_filter_sql("b", allowed_sources)
        row = conn.execute(
            f"""
            SELECT b.id, b.title, b.bib_work_id, b.edition_id, b.document_kind, b.source_id
            FROM books b
            WHERE b.id = ? AND b.is_missing = 0 AND {src_sql};
            """,
            [book_id] + src_params,
        ).fetchone()
        if not row:
            return None
        work_detail = (
            get_work_detail(row["bib_work_id"], user_id, user_role) if row["bib_work_id"] else None
        )
        return {
            "book_id": row["id"],
            "work_id": row["bib_work_id"],
            "edition_id": row["edition_id"],
            "document_kind": row["document_kind"],
            "work": work_detail,
        }


def list_review_items(
    user_id: int,
    user_role: str = "reader",
    status: str = "pending",
    review_type: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> Dict[str, Any]:
    """Lista duplicatas e associações pendentes de revisão filtradas por fontes autorizadas."""
    limit = max(1, min(int(limit), 200))
    offset = max(0, int(offset))
    with get_db() as conn:
        allowed_sources = get_allowed_source_ids(conn, user_id, user_role)
        src1_sql, src1_params = _source_filter_sql("b1", allowed_sources)
        src2_sql, src2_params = _source_filter_sql("b2", allowed_sources)

        where = [
            "r.status = ?",
            src1_sql,
            f"(r.secondary_book_id IS NULL OR ({src2_sql}))",
        ]
        params: List[Any] = [status] + src1_params + src2_params
        if review_type:
            where.append("r.review_type = ?")
            params.append(review_type)
        where_sql = " AND ".join(where)

        total = int(
            conn.execute(
                f"""
                SELECT COUNT(*)
                FROM bibliographic_review_items r
                JOIN books b1 ON b1.id = r.primary_book_id
                LEFT JOIN books b2 ON b2.id = r.secondary_book_id
                WHERE {where_sql};
                """,
                params,
            ).fetchone()[0]
            or 0
        )

        rows = conn.execute(
            f"""
            SELECT r.*,
                   b1.title AS primary_title, b1.author AS primary_author, b1.format AS primary_format,
                   b2.title AS secondary_title, b2.author AS secondary_author, b2.format AS secondary_format
            FROM bibliographic_review_items r
            JOIN books b1 ON b1.id = r.primary_book_id
            LEFT JOIN books b2 ON b2.id = r.secondary_book_id
            WHERE {where_sql}
            ORDER BY r.confidence DESC, r.created_at DESC
            LIMIT ? OFFSET ?;
            """,
            params + [limit, offset],
        ).fetchall()

        items = []
        for r in rows:
            d = dict(r)
            try:
                d["evidence"] = json.loads(d.pop("evidence_json") or "{}")
            except Exception:
                d["evidence"] = {}
            items.append(d)

        return {"items": items, "total": total, "limit": limit, "offset": offset}


def get_my_space_overview(user_id: int, user_role: str = "reader") -> Dict[str, Any]:
    """
    Retorna visão pessoal consolidada para Meu Espaço (`/me/*` — Fase 13.7):
    estatísticas reais de leitura, em andamento, histórico, favoritos, quero ler,
    avaliações/resenhas pessoais e caderno de destaques/notas.
    Isolamento estrito por user_id e fontes autorizadas (zero N+1).
    """
    with get_db() as conn:
        allowed_sources = get_allowed_source_ids(conn, user_id, user_role)
        src_sql, src_params = _source_filter_sql("b", allowed_sources)

        def _row_to_book_item(r) -> Dict[str, Any]:
            pct = round(float(r["percentage"] or 0.0), 1)
            is_done = bool(r["is_completed_manual"]) or pct >= 98.0
            return {
                "book_id": r["book_id"],
                "work_id": r["bib_work_id"],
                "title": r["title"],
                "author": r["author"] or None,
                "format": r["format"],
                "page_count": int(r["page_count"] or 0),
                "current_page": int(r["current_page"] or 0),
                "progress_percent": pct,
                "is_completed": is_done,
                "last_read_at": r["last_read_at"],
                "cover_url": f"/api/books/{r['book_id']}/cover?variant=card",
            }

        # 1. Progresso & histórico pessoal (somente livros ativos em fontes autorizadas)
        prog_rows = conn.execute(
            f"""
            SELECT b.id AS book_id, b.bib_work_id, b.title, b.author, b.format, b.page_count,
                   rp.current_page, rp.percentage,
                   COALESCE(rp.is_completed_manual, 0) AS is_completed_manual,
                   rp.updated_at AS last_read_at
            FROM reading_progress rp
            JOIN books b ON b.id = rp.book_id
            WHERE rp.user_id = ? AND b.is_missing = 0 AND {src_sql}
            ORDER BY rp.updated_at DESC, b.title ASC
            LIMIT 80;
            """,
            [user_id] + src_params,
        ).fetchall()

        in_progress: List[Dict[str, Any]] = []
        history: List[Dict[str, Any]] = []
        completed_count = 0
        total_pages_read = 0

        for r in prog_rows:
            item = _row_to_book_item(r)
            total_pages_read += max(0, item["current_page"])
            if item["is_completed"]:
                completed_count += 1
                history.append(item)
            elif item["progress_percent"] > 0 or item["current_page"] > 0:
                in_progress.append(item)
                history.append(item)

        # 2. Favoritos, Quero ler e Avaliações pessoais
        review_rows = conn.execute(
            f"""
            SELECT b.id AS book_id, b.bib_work_id, b.title, b.author, b.format, b.page_count,
                   COALESCE(rp.current_page, 0) AS current_page,
                   COALESCE(rp.percentage, 0.0) AS percentage,
                   COALESCE(rp.is_completed_manual, 0) AS is_completed_manual,
                   rp.updated_at AS last_read_at,
                   br.rating, br.review_text, br.is_favorite, br.want_to_read, br.updated_at AS review_updated_at
            FROM book_reviews br
            JOIN books b ON b.id = br.book_id
            LEFT JOIN reading_progress rp ON rp.book_id = b.id AND rp.user_id = ?
            WHERE br.user_id = ? AND b.is_missing = 0 AND {src_sql}
            ORDER BY br.updated_at DESC, b.title ASC;
            """,
            [user_id, user_id] + src_params,
        ).fetchall()

        favorites: List[Dict[str, Any]] = []
        want_to_read: List[Dict[str, Any]] = []
        reviews: List[Dict[str, Any]] = []

        for r in review_rows:
            base = _row_to_book_item(r)
            if r["is_favorite"]:
                favorites.append(base)
            if r["want_to_read"]:
                want_to_read.append(base)
            if r["rating"] is not None or (r["review_text"] and str(r["review_text"]).strip()):
                reviews.append(
                    {
                        **base,
                        "rating": r["rating"],
                        "review_text": r["review_text"] or "",
                        "updated_at": r["review_updated_at"],
                    }
                )

        # 3. Caderno pessoal (destaques + notas, estritamente do usuário)
        hl_rows = conn.execute(
            f"""
            SELECT h.id, h.book_id, b.title AS book_title, h.page, h.selected_text AS text,
                   h.color, h.visibility, h.created_at
            FROM highlights h
            JOIN books b ON b.id = h.book_id
            WHERE h.user_id = ? AND b.is_missing = 0 AND {src_sql}
            ORDER BY h.created_at DESC
            LIMIT 60;
            """,
            [user_id] + src_params,
        ).fetchall()

        note_rows = conn.execute(
            f"""
            SELECT n.id, n.book_id, b.title AS book_title, n.page, n.content AS text,
                   n.color, n.visibility, n.updated_at AS created_at
            FROM notes n
            JOIN books b ON b.id = n.book_id
            WHERE n.user_id = ? AND b.is_missing = 0 AND {src_sql}
            ORDER BY n.updated_at DESC
            LIMIT 60;
            """,
            [user_id] + src_params,
        ).fetchall()

        notebook_items = [
            {"kind": "highlight", **dict(r)} for r in hl_rows
        ] + [
            {"kind": "note", **dict(r)} for r in note_rows
        ]
        notebook_items.sort(key=lambda x: str(x.get("created_at") or ""), reverse=True)

        # 4. Contagens agregadas reais (estritamente user_id)
        hl_total = int(
            conn.execute(
                f"SELECT COUNT(*) FROM highlights h JOIN books b ON b.id = h.book_id WHERE h.user_id = ? AND b.is_missing = 0 AND {src_sql};",
                [user_id] + src_params,
            ).fetchone()[0]
            or 0
        )
        note_total = int(
            conn.execute(
                f"SELECT COUNT(*) FROM notes n JOIN books b ON b.id = n.book_id WHERE n.user_id = ? AND b.is_missing = 0 AND {src_sql};",
                [user_id] + src_params,
            ).fetchone()[0]
            or 0
        )
        bm_total = int(
            conn.execute(
                f"SELECT COUNT(*) FROM bookmarks bm JOIN books b ON b.id = bm.book_id WHERE bm.user_id = ? AND b.is_missing = 0 AND {src_sql};",
                [user_id] + src_params,
            ).fetchone()[0]
            or 0
        )
        col_total = int(
            conn.execute("SELECT COUNT(*) FROM collections WHERE user_id = ?;", (user_id,)).fetchone()[0]
            or 0
        )
        concepts_total = int(
            conn.execute("SELECT COUNT(*) FROM concepts WHERE user_id = ? AND is_archived = 0;", (user_id,)).fetchone()[0]
            or 0
        )
        reflections_total = int(
            conn.execute("SELECT COUNT(*) FROM reflections WHERE user_id = ? AND is_archived = 0;", (user_id,)).fetchone()[0]
            or 0
        )
        clubs_total = int(
            conn.execute(
                """
                SELECT COUNT(*)
                FROM reading_club_members m
                JOIN reading_clubs c ON c.id = m.club_id
                WHERE m.user_id = ? AND c.is_archived = 0;
                """,
                (user_id,),
            ).fetchone()[0]
            or 0
        )

        return {
            "stats": {
                "books_in_progress": len(in_progress),
                "books_completed": completed_count,
                "favorites_count": len(favorites),
                "want_to_read_count": len(want_to_read),
                "collections_count": col_total,
                "reviews_count": len(reviews),
                "highlights_count": hl_total,
                "notes_count": note_total,
                "bookmarks_count": bm_total,
                "atlas_concepts_count": concepts_total,
                "atlas_reflections_count": reflections_total,
                "clubs_count": clubs_total,
                "total_pages_read": total_pages_read,
            },
            "in_progress": in_progress[:24],
            "history": history[:40],
            "favorites": favorites,
            "want_to_read": want_to_read,
            "reviews": reviews,
            "notebook": notebook_items[:80],
        }
