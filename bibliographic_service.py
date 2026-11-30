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
    unclassified_only: bool = False,
    q: Optional[str] = None,
    sort: str = "title",
    limit: int = 36,
    offset: int = 0,
) -> Dict[str, Any]:
    """
    Consulta paginada e sem N+1 de obras (`works`) com filtros hierárquicos e isolamento por fonte.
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

        if q and q.strip():
            like = f"%{q.strip()}%"
            where_clauses.append(
                """(
                    w.canonical_title LIKE ?
                    OR COALESCE(w.original_title, '') LIKE ?
                    OR COALESCE(b.author, '') LIKE ?
                    OR COALESCE(b.isbn13, '') LIKE ?
                    OR EXISTS (
                        SELECT 1 FROM work_authors wa
                        JOIN authors a ON a.id = wa.author_id
                        WHERE wa.work_id = w.id AND a.name LIKE ?
                    )
                )"""
            )
            params.extend([like, like, like, like, like])

        where_sql = " AND ".join(where_clauses)

        order_map = {
            "title": "w.sort_title ASC, w.id ASC",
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
                   MAX(b.created_at) AS latest_added_at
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
                   MAX(CASE WHEN b.page_count > 0 THEN MIN(1.0, CAST(rp.current_page AS REAL) / b.page_count) ELSE 0.0 END) AS max_pct
            FROM books b
            JOIN reading_progress rp ON rp.book_id = b.id AND rp.user_id = ?
            WHERE b.bib_work_id IN ({ph_w}) AND b.is_missing = 0 AND {src_sql}
            GROUP BY b.bib_work_id;
            """,
            [user_id] + work_ids + src_params,
        ).fetchall():
            prog_by_work[pr["bib_work_id"]] = round(float(pr["max_pct"] or 0.0) * 100.0, 1)

        items = []
        for r in work_rows:
            wid = r["id"]
            formats = sorted({f for f in (r["formats_csv"] or "").split(",") if f})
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
            SELECT b.id, b.source_id, b.edition_id, b.title, b.filename, b.format,
                   b.filesize, b.page_count, b.isbn10, b.isbn13, b.language,
                   b.publisher, b.publish_year, b.edition, b.volume, b.cover_type,
                   b.identification_status, b.document_kind,
                   rp.current_page, rp.progress_locator, rp.percentage, rp.updated_at AS last_read_at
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

        authorized_edition_ids = sorted({r["edition_id"] for r in file_rows if r["edition_id"]})
        editions_map: Dict[str, Dict[str, Any]] = {}
        if authorized_edition_ids:
            ph_e = ",".join(["?"] * len(authorized_edition_ids))
            for er in conn.execute(
                f"SELECT * FROM editions WHERE id IN ({ph_e}) ORDER BY publish_year DESC, created_at ASC;",
                authorized_edition_ids,
            ).fetchall():
                ed = dict(er)
                ed["files"] = []
                editions_map[ed["id"]] = ed

        for fr in file_rows:
            fd = dict(fr)
            eid = fd.get("edition_id")
            if eid and eid in editions_map:
                editions_map[eid]["files"].append(fd)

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

        return {
            "id": work["id"],
            "title": work["canonical_title"],
            "original_title": work["original_title"],
            "original_language": work["original_language"],
            "synopsis": work["synopsis"],
            "document_kind": work["document_kind"],
            "series_id": work["series_id"],
            "series_name": work["series_name"],
            "series_index": work["series_index"],
            "volume_label": work["volume_label"],
            "primary_book_id": file_rows[0]["id"],
            "authors": authors,
            "categories": categories,
            "tags": tags,
            "editions": list(editions_map.values()),
            "edition_count": len(editions_map),
            "file_count": len(file_rows),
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

        return {
            "categories": categories,
            "subcategories": subcategories,
            "tags": tags,
            "document_kinds": doc_kinds,
            "unclassified_count": unclassified_count,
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
