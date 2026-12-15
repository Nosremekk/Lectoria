"""
Serviço Administrativo Bibliográfico (Fase 13.8 — Subfases 13.8.2 e 13.8.3):
- Central de diagnóstico bibliográfico (12 classes de problemas reais, sem regras hardcoded para acervos específicos).
- Editor bibliográfico individual e em lote com prévia (dry-run), proteção de campos manuais
  (`locked_fields`), sincronia com o modelo Obra -> Edição -> Arquivo (v14/v15) e histórico reversível.
- Cálculo real de armazenamento (livros e capas).
"""

from __future__ import annotations

import json
import re
import unicodedata
import uuid
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import bibliographic_service as bs
import config
from database import get_db
import metadata_service


FILENAME_NOISE_RE = re.compile(
    r"(?:\.pdf|\.epub|_|-pdf-free|z-library|anna['’]?s\s*archive|libgen|oceanofpdf|\b[0-9a-f]{16,32}\b)",
    re.IGNORECASE,
)

TECH_NOISE_RE = re.compile(
    r"(?:adobe\s+indesign|microsoft\s+word|acrobat|calibre|pdf\s+producer|edi[cç][aã]o\s+reservados|direitos\s+reservados|scanner|camscanner|unknown\s+author)",
    re.IGNORECASE,
)

COMPOSITE_AUTHOR_RE = re.compile(r"(?:;|/|\s+&\s+|\s+e\s+|\s+and\s+|,\s+[A-ZÀ-Ú][a-zà-ú]+\s+[A-ZÀ-Ú])")

VOLUME_NUM_RE = re.compile(r"(?:vol(?:ume)?\.?\s*|v\.?\s*|tomo\s*|parte\s*|#\s*)(\d+)", re.IGNORECASE)


def _norm_key(text: Optional[str]) -> str:
    raw = str(text or "").strip().lower()
    if not raw:
        return ""
    decomposed = unicodedata.normalize("NFKD", raw)
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", stripped).strip()


def _is_inconsistent_case(text: Optional[str]) -> bool:
    s = str(text or "").strip()
    if len(s) < 6:
        return False
    letters = [ch for ch in s if ch.isalpha()]
    if len(letters) < 5:
        return False
    upper_ratio = sum(1 for ch in letters if ch.isupper()) / len(letters)
    lower_ratio = sum(1 for ch in letters if ch.islower()) / len(letters)
    return upper_ratio >= 0.85 or lower_ratio == 1.0


def _is_valid_isbn13_checksum(isbn: str) -> bool:
    digits = re.sub(r"[^0-9]", "", isbn or "")
    if len(digits) != 13:
        return False
    total = sum(int(d) * (1 if i % 2 == 0 else 3) for i, d in enumerate(digits[:12]))
    check = (10 - (total % 10)) % 10
    return check == int(digits[12])


def _is_valid_isbn10_checksum(isbn: str) -> bool:
    cleaned = re.sub(r"[^0-9Xx]", "", isbn or "")
    if len(cleaned) != 10:
        return False
    total = 0
    for i, ch in enumerate(cleaned[:9]):
        if not ch.isdigit():
            return False
        total += int(ch) * (10 - i)
    last = 10 if cleaned[9].upper() == "X" else (int(cleaned[9]) if cleaned[9].isdigit() else -1)
    if last < 0:
        return False
    return (total + last) % 11 == 0


def compute_real_storage_metrics(conn=None) -> Dict[str, int]:
    """Calcula volumes reais de livros (DB) e capas em disco (COVERS_DIR), nunca retornando 0 B fictício."""
    def _calc(c):
        books_bytes = int(
            c.execute("SELECT COALESCE(SUM(filesize), 0) FROM books WHERE is_missing = 0;").fetchone()[0] or 0
        )
        covers_bytes = 0
        covers_dir = Path(config.COVERS_DIR)
        if covers_dir.exists():
            for p in covers_dir.rglob("*"):
                if p.is_file():
                    try:
                        covers_bytes += p.stat().st_size
                    except OSError:
                        pass
        imports_bytes = 0
        imports_dir = Path(config.IMPORTS_DIR)
        if imports_dir.exists():
            for p in imports_dir.rglob("*"):
                if p.is_file() and ".tmp" not in p.parts:
                    try:
                        imports_bytes += p.stat().st_size
                    except OSError:
                        pass
        return {
            "books_bytes": books_bytes,
            "covers_size_bytes": covers_bytes,
            "imports_size_bytes": imports_bytes,
        }

    if conn is not None:
        return _calc(conn)
    with get_db() as c:
        return _calc(c)


def get_bibliographic_diagnostics() -> Dict[str, Any]:
    """
    Executa diagnóstico bibliográfico real cobrindo as 12 classes exigidas pela Subfase 13.8.2.
    Retorna contadores reais, lista de IDs afetados por categoria e evidências por item.
    """
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT b.id, b.source_id, b.bib_work_id, b.edition_id, b.title, b.subtitle,
                   b.author, b.publisher, b.publish_year, b.language, b.isbn10, b.isbn13,
                   b.edition, b.volume, b.description, b.cover_type, b.format,
                   b.document_kind, b.identification_status,
                   b.metadata_source, b.manual_lock_fields AS locked_fields,
                   w.series_id, s.name AS series_name, w.series_index,
                   (SELECT COUNT(*) FROM book_categories bc WHERE bc.book_id = b.id) AS cat_count
            FROM books b
            LEFT JOIN works w ON w.id = b.bib_work_id
            LEFT JOIN series s ON s.id = w.series_id
            WHERE b.is_missing = 0
            ORDER BY b.title ASC;
            """
        ).fetchall()

        dup_review_rows = conn.execute(
            """
            SELECT id, review_type, primary_book_id, secondary_book_id, confidence
            FROM bibliographic_review_items
            WHERE status = 'pending';
            """
        ).fetchall()

        author_rows = conn.execute("SELECT id, name, normalized_key AS normalized_name FROM authors;").fetchall()

    issues_map: Dict[str, List[Dict[str, Any]]] = {
        "unclassified": [],
        "missing_or_invalid_author": [],
        "possible_duplicate_authors": [],
        "composite_authors": [],
        "inconsistent_capitalization": [],
        "filename_contaminated_title": [],
        "technical_metadata_noise": [],
        "invalid_or_conflicting_isbn": [],
        "incomplete_series": [],
        "possible_duplicates": [],
        "missing_covers": [],
        "low_confidence_or_incomplete": [],
    }

    # Agrupamento de ISBN -> títulos normalizados (para detectar conflitos reais)
    isbn_to_books: Dict[str, List[Tuple[str, str, str]]] = defaultdict(list)
    series_vols: Dict[str, Dict[str, Any]] = {}

    for r in rows:
        bid = r["id"]
        title = r["title"] or ""
        author = (r["author"] or "").strip()
        isbn13 = (r["isbn13"] or "").strip()
        isbn10 = (r["isbn10"] or "").strip()
        edition = (r["edition"] or "").strip()
        publisher = (r["publisher"] or "").strip()
        desc = (r["description"] or "").strip()
        cov = (r["cover_type"] or "none").strip().lower()

        if int(r["cat_count"] or 0) == 0:
            issues_map["unclassified"].append({"book_id": bid, "title": title, "evidence": "Sem categoria vinculada"})

        sanitized_author = metadata_service.normalize_author_name(author) if author else None
        if not author or not sanitized_author:
            issues_map["missing_or_invalid_author"].append(
                {
                    "book_id": bid,
                    "title": title,
                    "evidence": f"Autor ausente ou inválido ({author or 'vazio'})",
                }
            )
        else:
            if COMPOSITE_AUTHOR_RE.search(author):
                issues_map["composite_authors"].append(
                    {"book_id": bid, "title": title, "evidence": f"Autor possivelmente composto: {author}"}
                )
            if _is_inconsistent_case(author):
                issues_map["inconsistent_capitalization"].append(
                    {"book_id": bid, "title": title, "evidence": f"Capitalização inconsistente no autor: {author}"}
                )

        if _is_inconsistent_case(title):
            issues_map["inconsistent_capitalization"].append(
                {"book_id": bid, "title": title, "evidence": f"Capitalização inconsistente no título: {title}"}
            )

        if FILENAME_NOISE_RE.search(title):
            issues_map["filename_contaminated_title"].append(
                {"book_id": bid, "title": title, "evidence": f"Resíduo de nome de arquivo no título: {title}"}
            )

        noise_hits = []
        for fname, fval in (("autor", author), ("edição", edition), ("editora", publisher), ("título", title)):
            if fval and TECH_NOISE_RE.search(fval):
                noise_hits.append(f"{fname}='{fval}'")
        if noise_hits:
            issues_map["technical_metadata_noise"].append(
                {"book_id": bid, "title": title, "evidence": "Ruído técnico em " + ", ".join(noise_hits)}
            )

        if isbn13:
            if not _is_valid_isbn13_checksum(isbn13):
                issues_map["invalid_or_conflicting_isbn"].append(
                    {"book_id": bid, "title": title, "evidence": f"ISBN-13 inválido: {isbn13}"}
                )
            else:
                isbn_to_books[re.sub(r"[^0-9]", "", isbn13)].append((bid, title, _norm_key(title)))
        elif isbn10 and not _is_valid_isbn10_checksum(isbn10):
            issues_map["invalid_or_conflicting_isbn"].append(
                {"book_id": bid, "title": title, "evidence": f"ISBN-10 inválido: {isbn10}"}
            )

        if cov in ("", "none", "fallback"):
            issues_map["missing_covers"].append(
                {"book_id": bid, "title": title, "evidence": f"Sem capa real (cover_type={cov or 'none'})"}
            )

        id_st = (r["identification_status"] or "").strip().lower()
        missing_core = sum(1 for v in (desc, publisher, r["publish_year"]) if not v)
        if id_st in ("low_confidence", "needs_review", "conflict", "pending", "") or missing_core >= 2:
            issues_map["low_confidence_or_incomplete"].append(
                {
                    "book_id": bid,
                    "title": title,
                    "evidence": f"Status={id_st or 'pendente'}, campos essenciais ausentes={missing_core}/3",
                }
            )

        if r["series_id"]:
            sid = r["series_id"]
            entry = series_vols.setdefault(
                sid,
                {"series_id": sid, "series_name": r["series_name"] or sid, "nums": set(), "book_ids": []},
            )
            entry["book_ids"].append(bid)
            if r["series_index"] is not None:
                try:
                    entry["nums"].add(int(float(r["series_index"])))
                except (TypeError, ValueError):
                    pass
            else:
                m = VOLUME_NUM_RE.search(f"{title} {r['volume'] or ''}")
                if m:
                    entry["nums"].add(int(m.group(1)))

    # Conflitos de ISBN entre títulos distintos
    for isbn_digits, blist in isbn_to_books.items():
        distinct_titles = {t_norm for _, _, t_norm in blist if t_norm}
        if len(distinct_titles) >= 2:
            for bid, title, _ in blist:
                issues_map["invalid_or_conflicting_isbn"].append(
                    {
                        "book_id": bid,
                        "title": title,
                        "evidence": f"ISBN-13 {isbn_digits} compartilhado por {len(distinct_titles)} títulos distintos",
                    }
                )

    # Autores possivelmente duplicados (mesmo norm_key ou sobrenome + inicial)
    norm_author_groups: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for a in author_rows:
        nk = _norm_key(a["name"])
        if nk:
            norm_author_groups[nk].append(dict(a))
    for nk, grp in norm_author_groups.items():
        if len(grp) >= 2:
            issues_map["possible_duplicate_authors"].append(
                {
                    "author_ids": [g["id"] for g in grp],
                    "names": [g["name"] for g in grp],
                    "evidence": "Variações normalizadas idênticas: " + " / ".join(g["name"] for g in grp),
                }
            )

    # Séries incompletas (lacunas numéricas ex: Vol 2, 4, 5 sem Vol 1 ou 3)
    for sid, info in series_vols.items():
        nums = sorted(n for n in info["nums"] if 1 <= n <= 50)
        if nums:
            expected = set(range(1, max(nums) + 1))
            missing = sorted(expected - set(nums))
            if missing:
                issues_map["incomplete_series"].append(
                    {
                        "series_id": sid,
                        "series_name": info["series_name"],
                        "book_id": info["book_ids"][0] if info["book_ids"] else None,
                        "present_volumes": nums,
                        "missing_volumes": missing,
                        "evidence": f"Série '{info['series_name']}' possui volumes {nums}; faltam {missing}",
                    }
                )

    # Possíveis duplicidades pendentes na tabela bibliographic_review_items
    for dr in dup_review_rows:
        issues_map["possible_duplicates"].append(
            {
                "review_id": dr["id"],
                "review_type": dr["review_type"],
                "book_id": dr["primary_book_id"],
                "secondary_book_id": dr["secondary_book_id"],
                "confidence": dr["confidence"],
                "evidence": f"Revisão pendente ({dr['review_type']}, confiança {dr['confidence']})",
            }
        )

    summary = {k: len(v) for k, v in issues_map.items()}
    return {
        "total_active_books": len(rows),
        "summary": summary,
        "issues": {k: v[:100] for k, v in issues_map.items()},
    }


def list_admin_catalog(
    q: str = "",
    issue: str = "",
    source_id: Optional[int] = None,
    fmt: str = "",
    limit: int = 50,
    offset: int = 0,
) -> Dict[str, Any]:
    """Lista livros para o editor bibliográfico administrativo (individual e em lote)."""
    limit = max(1, min(int(limit or 50), 200))
    offset = max(0, int(offset or 0))

    allowed_ids: Optional[Set[str]] = None
    if issue:
        diag = get_bibliographic_diagnostics()
        issue_items = diag["issues"].get(issue, [])
        allowed_ids = {it["book_id"] for it in issue_items if it.get("book_id")}
        if not allowed_ids:
            return {"items": [], "total": 0, "limit": limit, "offset": offset}

    where = ["b.is_missing = 0"]
    params: List[Any] = []
    if q and q.strip():
        like = f"%{q.strip()}%"
        where.append("(b.title LIKE ? OR COALESCE(b.author, '') LIKE ? OR COALESCE(b.isbn13, '') LIKE ? OR b.filename LIKE ?)")
        params.extend([like, like, like, like])
    if source_id is not None:
        where.append("b.source_id = ?")
        params.append(int(source_id))
    if fmt and fmt.strip().lower() in ("pdf", "epub"):
        where.append("LOWER(b.format) = ?")
        params.append(fmt.strip().lower())
    if allowed_ids is not None:
        ph = ",".join(["?"] * len(allowed_ids))
        where.append(f"b.id IN ({ph})")
        params.extend(sorted(allowed_ids))

    where_sql = " AND ".join(where)
    with get_db() as conn:
        total = int(
            conn.execute(f"SELECT COUNT(*) FROM books b WHERE {where_sql};", params).fetchone()[0] or 0
        )
        rows = conn.execute(
            f"""
            SELECT b.id, b.source_id, ls.name AS source_name, b.bib_work_id, b.edition_id,
                   b.title, b.subtitle, b.author, b.publisher, b.publish_year, b.language,
                   b.isbn10, b.isbn13, b.edition, b.volume, b.description, b.format,
                   b.filesize, b.page_count, b.cover_type, b.document_kind,
                   b.metadata_source, b.identification_status, b.manual_lock_fields AS locked_fields,
                   w.series_id, s.name AS series_name, w.series_index,
                   (SELECT bc.category_id FROM book_categories bc WHERE bc.book_id = b.id LIMIT 1) AS category_id,
                   (SELECT bc.subcategory FROM book_categories bc WHERE bc.book_id = b.id LIMIT 1) AS subcategory
            FROM books b
            LEFT JOIN library_sources ls ON ls.id = b.source_id
            LEFT JOIN works w ON w.id = b.bib_work_id
            LEFT JOIN series s ON s.id = w.series_id
            WHERE {where_sql}
            ORDER BY b.title COLLATE NOCASE ASC
            LIMIT ? OFFSET ?;
            """,
            params + [limit, offset],
        ).fetchall()

        items = []
        for r in rows:
            d = dict(r)
            try:
                d["locked_fields"] = json.loads(d.get("locked_fields") or "[]")
            except Exception:
                d["locked_fields"] = []
            d["cover_url"] = f"/api/books/{d['id']}/cover?variant=card"
            items.append(d)

        return {"items": items, "total": total, "limit": limit, "offset": offset}


EDITABLE_BOOK_COLUMNS = {
    "title",
    "subtitle",
    "author",
    "publisher",
    "publish_year",
    "language",
    "isbn10",
    "isbn13",
    "edition",
    "volume",
    "description",
    "document_kind",
}


def _snapshot_book_bib(conn, book_id: str) -> Optional[Dict[str, Any]]:
    row = conn.execute(
        """
        SELECT b.id, b.bib_work_id, b.edition_id, b.title, b.subtitle, b.author,
               b.publisher, b.publish_year, b.language, b.isbn10, b.isbn13,
               b.edition, b.volume, b.description, b.document_kind, b.manual_lock_fields AS locked_fields,
               (SELECT bc.category_id FROM book_categories bc WHERE bc.book_id = b.id LIMIT 1) AS category_id,
               (SELECT bc.subcategory FROM book_categories bc WHERE bc.book_id = b.id LIMIT 1) AS subcategory,
               s.name AS series_name
        FROM books b
        LEFT JOIN works w ON w.id = b.bib_work_id
        LEFT JOIN series s ON s.id = w.series_id
        WHERE b.id = ?;
        """,
        (book_id,),
    ).fetchone()
    if not row:
        return None
    d = dict(row)
    try:
        d["locked_fields"] = json.loads(d.get("locked_fields") or "[]")
    except Exception:
        d["locked_fields"] = []
    return d


def _apply_single_book_update_in_conn(
    conn,
    book_id: str,
    changes: Dict[str, Any],
    admin_user_id: Optional[int],
    action: str = "manual_bibliographic_edit",
    lock_edited_fields: bool = True,
) -> Optional[Dict[str, Any]]:
    before = _snapshot_book_bib(conn, book_id)
    if not before:
        return None

    locked: Set[str] = set(before.get("locked_fields") or [])
    set_clauses: List[str] = []
    params: List[Any] = []

    for key, val in changes.items():
        if key in EDITABLE_BOOK_COLUMNS:
            clean_val = val.strip() if isinstance(val, str) else val
            if clean_val == "" and key != "title":
                clean_val = None
            if key == "title" and not clean_val:
                continue
            set_clauses.append(f"{key} = ?")
            params.append(clean_val)
            if lock_edited_fields:
                locked.add(key)

    if lock_edited_fields and set_clauses:
        set_clauses.append("manual_lock_fields = ?")
        params.append(json.dumps(sorted(locked)))
        set_clauses.append("metadata_source = 'manual'")

    if set_clauses:
        params.append(book_id)
        conn.execute(f"UPDATE books SET {', '.join(set_clauses)} WHERE id = ?;", params)

    # Categoria / subcategoria
    if "category_id" in changes:
        cat_id = changes["category_id"]
        subcat = (changes.get("subcategory") or "").strip() or None
        conn.execute("DELETE FROM book_categories WHERE book_id = ?;", (book_id,))
        if cat_id is not None and str(cat_id).strip() != "":
            conn.execute(
                "INSERT OR REPLACE INTO book_categories (book_id, category_id, subcategory, is_manual) VALUES (?, ?, ?, 1);",
                (book_id, int(cat_id), subcat),
            )

    # Sincroniza obra, edição, autores e série no modelo v14 sem perder books.id nem dados pessoais
    wid = before.get("bib_work_id")
    eid = before.get("edition_id")
    if wid:
        w_updates, w_params = [], []
        if "title" in changes and changes["title"]:
            w_updates.append("canonical_title = ?")
            w_params.append(changes["title"].strip())
            w_updates.append("sort_title = ?")
            w_params.append(changes["title"].strip().lower())
        if "description" in changes:
            w_updates.append("synopsis = ?")
            w_params.append((changes["description"] or "").strip() or None)
        if "document_kind" in changes and changes["document_kind"]:
            w_updates.append("document_kind = ?")
            w_params.append(changes["document_kind"])
        if "series_name" in changes:
            sname = (changes["series_name"] or "").strip()
            if sname:
                snorm = _norm_key(sname)
                srow = conn.execute("SELECT id FROM series WHERE normalized_key = ?;", (snorm,)).fetchone()
                if srow:
                    sid = srow["id"]
                else:
                    sid = str(uuid.uuid4())
                    conn.execute(
                        "INSERT INTO series (id, name, sort_name, normalized_key) VALUES (?, ?, ?, ?);",
                        (sid, sname, sname.lower(), snorm),
                    )
                w_updates.append("series_id = ?")
                w_params.append(sid)
            else:
                w_updates.append("series_id = NULL")
        if w_updates:
            w_params.append(wid)
            conn.execute(f"UPDATE works SET {', '.join(w_updates)} WHERE id = ?;", w_params)

        if "author" in changes:
            conn.execute("DELETE FROM work_authors WHERE work_id = ?;", (wid,))
            raw_auth = (changes["author"] or "").strip()
            if raw_auth:
                parsed = bs.parse_authors_with_roles(raw_auth)
                for idx, (aname, role) in enumerate(parsed):
                    anorm = _norm_key(aname)
                    if not anorm:
                        continue
                    arow = conn.execute("SELECT id FROM authors WHERE normalized_key = ?;", (anorm,)).fetchone()
                    if arow:
                        aid = arow["id"]
                    else:
                        aid = str(uuid.uuid4())
                        conn.execute(
                            "INSERT INTO authors (id, name, sort_name, normalized_key) VALUES (?, ?, ?, ?);",
                            (aid, aname, aname.lower(), anorm),
                        )
                    conn.execute(
                        "INSERT OR IGNORE INTO work_authors (work_id, author_id, role, display_order) VALUES (?, ?, ?, ?);",
                        (wid, aid, role, idx),
                    )

        if "category_id" in changes:
            conn.execute("DELETE FROM work_categories WHERE work_id = ?;", (wid,))
            cat_id = changes["category_id"]
            if cat_id is not None and str(cat_id).strip() != "":
                subcat_name = (changes.get("subcategory") or "").strip()
                sub_id = None
                if subcat_name:
                    srow = conn.execute(
                        "SELECT id FROM subcategories WHERE category_id = ? AND lower(name) = lower(?);",
                        (int(cat_id), subcat_name),
                    ).fetchone()
                    if srow:
                        sub_id = srow["id"]
                    else:
                        cur_sub = conn.execute(
                            "INSERT INTO subcategories (category_id, name, normalized_key) VALUES (?, ?, ?);",
                            (int(cat_id), subcat_name, _norm_key(subcat_name)),
                        )
                        sub_id = cur_sub.lastrowid
                conn.execute(
                    "INSERT OR IGNORE INTO work_categories (work_id, category_id, subcategory_id) VALUES (?, ?, ?);",
                    (wid, int(cat_id), sub_id),
                )

    if eid:
        e_updates, e_params = [], []
        for bk, ek in (
            ("title", "title"),
            ("subtitle", "subtitle"),
            ("publisher", "publisher_name"),
            ("publish_year", "publish_year"),
            ("language", "language"),
            ("isbn10", "isbn10"),
            ("isbn13", "isbn13"),
            ("edition", "edition_label"),
            ("volume", "volume_label"),
        ):
            if bk in changes:
                v = changes[bk]
                e_updates.append(f"{ek} = ?")
                e_params.append(v.strip() if isinstance(v, str) and v.strip() else (None if isinstance(v, str) else v))
        if e_updates:
            e_params.append(eid)
            conn.execute(f"UPDATE editions SET {', '.join(e_updates)} WHERE id = ?;", e_params)

    after = _snapshot_book_bib(conn, book_id)
    hist_id = str(uuid.uuid4())
    conn.execute(
        """
        INSERT INTO bibliographic_change_history (
            id, admin_user_id, target_type, target_id, book_id, action, before_json, after_json
        ) VALUES (?, ?, 'book', ?, ?, ?, ?, ?);
        """,
        (
            hist_id,
            admin_user_id,
            book_id,
            book_id,
            action,
            json.dumps(before, ensure_ascii=False),
            json.dumps(after, ensure_ascii=False),
        ),
    )
    return {"history_id": hist_id, "book_id": book_id, "before": before, "after": after}


def update_book_bibliographic(
    book_id: str,
    changes: Dict[str, Any],
    admin_user_id: Optional[int],
) -> Optional[Dict[str, Any]]:
    with get_db() as conn:
        return _apply_single_book_update_in_conn(conn, book_id, changes, admin_user_id)


def batch_update_bibliographic(
    book_ids: List[str],
    changes: Dict[str, Any],
    admin_user_id: Optional[int],
    dry_run: bool = True,
) -> Dict[str, Any]:
    """
    Prévia (`dry_run=True`) ou aplicação transacional em lote (`dry_run=False`)
    com registro individual reversível no histórico.
    """
    unique_ids = list(dict.fromkeys(str(b).strip() for b in book_ids if str(b).strip()))
    if not unique_ids:
        return {"dry_run": dry_run, "affected_count": 0, "preview": [], "history_ids": []}

    with get_db() as conn:
        preview = []
        history_ids = []
        for bid in unique_ids:
            before = _snapshot_book_bib(conn, bid)
            if not before:
                continue
            diff = {}
            for k, new_val in changes.items():
                old_val = before.get(k)
                if old_val != new_val:
                    diff[k] = {"before": old_val, "after": new_val}
            if dry_run:
                preview.append({"book_id": bid, "title": before["title"], "changes": diff})
            else:
                res = _apply_single_book_update_in_conn(
                    conn,
                    bid,
                    changes,
                    admin_user_id,
                    action="batch_bibliographic_edit",
                )
                if res:
                    history_ids.append(res["history_id"])
                    preview.append({"book_id": bid, "title": before["title"], "changes": diff})

        return {
            "dry_run": dry_run,
            "affected_count": len(preview),
            "preview": preview,
            "history_ids": history_ids,
        }


def apply_curation_batch_proposals(
    proposals: List[Dict[str, Any]],
    admin_user_id: Optional[int],
    batch_id: str = "manual_batch",
    dry_run: bool = True,
    respect_manual_locks: bool = True,
) -> Dict[str, Any]:
    """
    Prévia (`dry_run=True`) ou aplicação transacional reversível (`dry_run=False`)
    de propostas heterogêneas por obra (com proveniência, confiança e respeito estrito
    a `manual_lock_fields`). Genérico e reutilizável para curadoria assistida.
    """
    if not proposals:
        return {
            "batch_id": batch_id,
            "dry_run": dry_run,
            "affected_count": 0,
            "skipped_count": 0,
            "preview": [],
            "history_ids": [],
        }

    safe_batch = re.sub(r"[^a-zA-Z0-9._-]", "_", str(batch_id or "manual_batch"))[:64]
    preview: List[Dict[str, Any]] = []
    history_ids: List[str] = []
    skipped_count = 0

    with get_db() as conn:
        for item in proposals:
            bid = str(item.get("book_id") or "").strip()
            raw_changes = item.get("changes") or {}
            if not bid or not isinstance(raw_changes, dict) or not raw_changes:
                skipped_count += 1
                continue

            before = _snapshot_book_bib(conn, bid)
            if not before:
                skipped_count += 1
                continue

            existing_locks = set(before.get("locked_fields") or [])
            effective_changes: Dict[str, Any] = {}
            skipped_locked: List[str] = []
            diff: Dict[str, Dict[str, Any]] = {}

            for field, new_val in raw_changes.items():
                if respect_manual_locks and field in existing_locks and not item.get("override_locks"):
                    skipped_locked.append(field)
                    continue
                old_val = before.get(field)
                if old_val != new_val:
                    effective_changes[field] = new_val
                    diff[field] = {"before": old_val, "after": new_val}

            entry = {
                "book_id": bid,
                "current_title": before.get("title"),
                "changes": diff,
                "skipped_locked_fields": skipped_locked,
                "provenance": item.get("provenance") or {},
                "confidence": item.get("confidence"),
            }

            if not effective_changes:
                skipped_count += 1
                preview.append(entry)
                continue

            if not dry_run:
                res = _apply_single_book_update_in_conn(
                    conn,
                    bid,
                    effective_changes,
                    admin_user_id,
                    action=f"curation_batch:{safe_batch}",
                    lock_edited_fields=bool(item.get("lock_edited_fields", True)),
                )
                if res:
                    history_ids.append(res["history_id"])
                    entry["history_id"] = res["history_id"]

            preview.append(entry)

    affected = sum(1 for p in preview if p["changes"])
    return {
        "batch_id": safe_batch,
        "dry_run": dry_run,
        "affected_count": affected,
        "skipped_count": skipped_count,
        "preview": preview,
        "history_ids": history_ids,
    }


def list_bibliographic_history(limit: int = 50, offset: int = 0) -> Dict[str, Any]:
    limit = max(1, min(int(limit or 50), 200))
    offset = max(0, int(offset or 0))
    with get_db() as conn:
        total = int(conn.execute("SELECT COUNT(*) FROM bibliographic_change_history;").fetchone()[0] or 0)
        rows = conn.execute(
            """
            SELECT h.*, u.username AS admin_username, b.title AS current_title
            FROM bibliographic_change_history h
            LEFT JOIN users u ON u.id = h.admin_user_id
            LEFT JOIN books b ON b.id = h.book_id
            ORDER BY h.created_at DESC
            LIMIT ? OFFSET ?;
            """,
            (limit, offset),
        ).fetchall()
        items = []
        for r in rows:
            d = dict(r)
            try:
                d["before"] = json.loads(d.pop("before_json") or "{}")
            except Exception:
                d["before"] = {}
            try:
                d["after"] = json.loads(d.pop("after_json") or "{}")
            except Exception:
                d["after"] = {}
            items.append(d)
        return {"items": items, "total": total, "limit": limit, "offset": offset}


def revert_bibliographic_change(history_id: str, admin_user_id: Optional[int]) -> Optional[Dict[str, Any]]:
    """Reverte uma alteração bibliográfica registrada sem afetar progresso, notas ou coleções."""
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM bibliographic_change_history WHERE id = ? AND is_reverted = 0;",
            (history_id,),
        ).fetchone()
        if not row or not row["book_id"]:
            return None
        before = json.loads(row["before_json"] or "{}")
        restore_payload = {k: before.get(k) for k in EDITABLE_BOOK_COLUMNS if k in before}
        if "category_id" in before:
            restore_payload["category_id"] = before.get("category_id")
            restore_payload["subcategory"] = before.get("subcategory")
        if "series_name" in before:
            restore_payload["series_name"] = before.get("series_name")

        res = _apply_single_book_update_in_conn(
            conn,
            row["book_id"],
            restore_payload,
            admin_user_id,
            action=f"revert:{history_id}",
            lock_edited_fields=False,
        )
        conn.execute("UPDATE bibliographic_change_history SET is_reverted = 1 WHERE id = ?;", (history_id,))
        return {"reverted_history_id": history_id, "book_id": row["book_id"], "result": res}
