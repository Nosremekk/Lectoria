"""
Serviço de Destinos Graváveis, Upload Web em Streaming e Processamento Assíncrono
(Fase 13.8 — Subfases 13.8.5, 13.8.6 e 13.8.7):
- Distingue estritamente fontes externas somente-leitura (`readonly_external`)
  de destinos gerenciados graváveis (`managed_writable`).
- Upload incremental em streaming (64 KiB/chunk), sem carregar arquivos grandes na RAM.
- Validação estrutural real de PDF e EPUB (magic bytes, pypdf, ZIP bomb, path traversal, symlinks).
- Detecção de duplicidade por SHA-256, publicação atômica sem sobrescrita silenciosa.
- Fila assíncrona persistente em SQLite (`import_jobs`) com `BoundedSemaphore(1)`
  (sem Redis/Celery) e recuperação limpa após reinicialização.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import threading
import uuid
import zipfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import bibliographic_service as bs
import config
import covers_service
from database import get_db
import library


CHUNK_SIZE = 64 * 1024  # 64 KiB streaming chunks
MAX_EPUB_ENTRIES = 5000
MAX_EPUB_COMPRESSION_RATIO = 100.0
MAX_EPUB_UNCOMPRESSED_BYTES = 512 * 1024 * 1024  # 512 MiB cap

_IMPORT_SEM = threading.BoundedSemaphore(config.MAX_IMPORT_CONCURRENCY)
_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9À-ÿ._ -]+")


class ImportErrorBase(Exception):
    status_code = 400


class ImportForbiddenError(ImportErrorBase):
    status_code = 403


class ImportNotFoundError(ImportErrorBase):
    status_code = 404


class ImportTooLargeError(ImportErrorBase):
    status_code = 413


class InsufficientStorageError(ImportErrorBase):
    status_code = 507


class ImportValidationError(ImportErrorBase):
    status_code = 400


def _tmp_dir() -> Path:
    d = Path(config.IMPORTS_DIR) / ".tmp"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _is_directory_writable(path: Path) -> bool:
    if not path.exists() or not path.is_dir():
        return False
    probe = path / f".lectoria_write_probe_{uuid.uuid4().hex[:8]}"
    try:
        probe.write_bytes(b"ok")
        probe.unlink()
        return True
    except OSError:
        try:
            if probe.exists():
                probe.unlink()
        except OSError:
            pass
        return False


def _sanitize_subdir(raw: Optional[str]) -> str:
    clean = str(raw or "").strip().replace("\\", "/").strip("/")
    if not clean:
        return ""
    parts = [p for p in clean.split("/") if p]
    for p in parts:
        if p in (".", "..") or "\x00" in p or "/" in p or "\\" in p:
            raise ImportValidationError("Subdiretório inválido (path traversal bloqueado).")
        if not re.match(r"^[A-Za-z0-9À-ÿ._ -]{1,80}$", p):
            raise ImportValidationError(f"Nome de subdiretório inválido: {p}")
    return "/".join(parts)


def _sanitize_filename(raw_name: str) -> Tuple[str, str]:
    base = Path(str(raw_name or "")).name.replace("\x00", "").strip()
    if not base or base in (".", ".."):
        raise ImportValidationError("Nome de arquivo inválido.")
    ext = Path(base).suffix.lower()
    if ext not in (".pdf", ".epub"):
        raise ImportValidationError("Apenas arquivos PDF (.pdf) e EPUB (.epub) são suportados.")
    stem = _SAFE_NAME_RE.sub("_", Path(base).stem).strip(" ._") or "documento"
    stem = stem[:140]
    return f"{stem}{ext}", ext.lstrip(".")


def _resolve_contained_dir(root: Path, subdir: str) -> Path:
    root_real = root.resolve()
    if root.is_symlink():
        raise ImportValidationError("Diretório raiz de destino não pode ser link simbólico.")
    target = root_real if not subdir else (root_real / subdir)
    if target.exists() and target.is_symlink():
        raise ImportValidationError("Subdiretório de destino não pode ser link simbólico.")
    # Verifica cada componente intermediário contra symlink
    cur = root_real
    if subdir:
        for part in subdir.split("/"):
            cur = cur / part
            if cur.exists() and cur.is_symlink():
                raise ImportValidationError("Link simbólico detectado no caminho de destino.")
    resolved = target.resolve()
    try:
        resolved.relative_to(root_real)
    except ValueError:
        raise ImportValidationError("Caminho de destino fora da raiz autorizada (path traversal bloqueado).")
    return resolved


# ==============================================================================
# 13.8.5 — DESTINOS GRAVÁVEIS E PERMISSÕES
# ==============================================================================

def create_managed_source(name: str, subdir: str = "") -> Dict[str, Any]:
    """Cria uma fonte gerenciada gravável dentro de `config.IMPORTS_DIR` sem afetar fontes `:ro`."""
    clean_name = str(name or "").strip()
    if not clean_name:
        raise ImportValidationError("O nome do destino gerenciado é obrigatório.")
    clean_sub = _sanitize_subdir(subdir) if subdir else _sanitize_subdir(re.sub(r"[^A-Za-z0-9_-]+", "-", clean_name.lower()))
    imports_root = Path(config.IMPORTS_DIR).resolve()
    imports_root.mkdir(parents=True, exist_ok=True)
    dest_path = _resolve_contained_dir(imports_root, clean_sub)
    dest_path.mkdir(parents=True, exist_ok=True)

    if not _is_directory_writable(dest_path):
        raise ImportValidationError("O diretório de importação não possui permissão de escrita.")

    with get_db() as conn:
        existing = conn.execute("SELECT id FROM library_sources WHERE path = ?;", (str(dest_path),)).fetchone()
        if existing:
            raise ImportValidationError("Já existe uma fonte cadastrada para este diretório.")
        cur = conn.execute(
            """
            INSERT INTO library_sources (name, path, is_active, source_mode, allow_upload)
            VALUES (?, ?, 1, 'managed_writable', 1);
            """,
            (clean_name, str(dest_path)),
        )
        source_id = cur.lastrowid
        # Cria biblioteca física correspondente no modelo v14
        lib_id = f"lib-src-{source_id}"
        slug = f"managed-{source_id}-{re.sub(r'[^a-z0-9]+', '-', clean_name.lower()).strip('-') or 'imports'}"
        conn.execute(
            """
            INSERT OR IGNORE INTO libraries (id, slug, name, description, kind, display_order, is_active)
            VALUES (?, ?, ?, 'Biblioteca gerenciada para uploads web', 'physical', ?, 1);
            """,
            (lib_id, slug, clean_name, int(source_id or 10)),
        )
        conn.execute(
            "INSERT OR IGNORE INTO library_source_links (library_id, source_id) VALUES (?, ?);",
            (lib_id, source_id),
        )
        return {
            "id": source_id,
            "name": clean_name,
            "path": str(dest_path),
            "source_mode": "managed_writable",
            "allow_upload": True,
            "is_active": True,
            "library_id": lib_id,
        }


def set_source_upload_policy(source_id: int, source_mode: str, allow_upload: bool) -> Dict[str, Any]:
    """Atualiza política de escrita/upload de uma fonte, validando se o diretório é realmente gravável."""
    if source_mode not in ("readonly_external", "managed_writable"):
        raise ImportValidationError("source_mode inválido. Use 'readonly_external' ou 'managed_writable'.")

    with get_db() as conn:
        row = conn.execute("SELECT * FROM library_sources WHERE id = ?;", (source_id,)).fetchone()
        if not row:
            raise ImportNotFoundError("Fonte não encontrada.")

        enable_write = bool(allow_upload) and source_mode == "managed_writable"
        if enable_write:
            p = Path(row["path"])
            if not _is_directory_writable(p):
                raise ImportValidationError(
                    "O diretório desta fonte está montado somente para leitura ou sem permissão de escrita."
                )

        conn.execute(
            "UPDATE library_sources SET source_mode = ?, allow_upload = ? WHERE id = ?;",
            (source_mode, 1 if enable_write else 0, source_id),
        )
        return {
            "id": source_id,
            "name": row["name"],
            "source_mode": source_mode,
            "allow_upload": enable_write,
        }


def set_user_source_upload_permission(user_id: int, source_id: int, can_access: bool, can_upload: bool) -> Dict[str, Any]:
    """Define permissões separadas de leitura (`can_read`) e upload (`can_upload`) por usuário e fonte."""
    with get_db() as conn:
        conn.execute(
            """
            INSERT INTO user_source_permissions (user_id, source_id, can_read, can_upload)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id, source_id) DO UPDATE SET
                can_read = excluded.can_read,
                can_upload = excluded.can_upload;
            """,
            (int(user_id), int(source_id), 1 if can_access else 0, 1 if (can_access and can_upload) else 0),
        )
    return {"user_id": user_id, "source_id": source_id, "can_access": bool(can_access), "can_upload": bool(can_access and can_upload)}


def can_user_upload_to_source(user_id: int, user_role: str, source_id: int) -> Tuple[bool, Optional[Dict[str, Any]]]:
    """Verifica se o usuário pode fazer upload para a fonte (e se ela é gravável e autorizada)."""
    with get_db() as conn:
        src = conn.execute(
            "SELECT id, name, path, is_active, source_mode, allow_upload FROM library_sources WHERE id = ?;",
            (int(source_id),),
        ).fetchone()
        if not src or not src["is_active"]:
            return False, None
        if src["source_mode"] != "managed_writable" or not src["allow_upload"]:
            return False, dict(src)
        if user_role == "admin":
            return True, dict(src)
        perm = conn.execute(
            "SELECT can_read, can_upload FROM user_source_permissions WHERE user_id = ? AND source_id = ?;",
            (int(user_id), int(source_id)),
        ).fetchone()
        if perm and perm["can_read"] and perm["can_upload"]:
            return True, dict(src)
        return False, dict(src)


def list_upload_destinations(user_id: int, user_role: str) -> List[Dict[str, Any]]:
    """Lista destinos de upload autorizados para o usuário (nunca expõe caminhos do servidor a não-admins)."""
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT ls.id, ls.name, ls.path, ls.source_mode, ls.allow_upload, ls.is_active,
                   (SELECT lsl.library_id FROM library_source_links lsl WHERE lsl.source_id = ls.id LIMIT 1) AS library_id
            FROM library_sources ls
            WHERE ls.is_active = 1
            ORDER BY ls.id ASC;
            """
        ).fetchall()

        user_perms = {}
        if user_role != "admin":
            for r in conn.execute(
                "SELECT source_id, can_read, can_upload FROM user_source_permissions WHERE user_id = ?;",
                (int(user_id),),
            ).fetchall():
                user_perms[int(r["source_id"])] = (bool(r["can_read"]), bool(r["can_upload"]))

    result = []
    for r in rows:
        is_writable = r["source_mode"] == "managed_writable" and bool(r["allow_upload"]) and _is_directory_writable(Path(r["path"]))
        if user_role == "admin":
            allowed = is_writable
        else:
            ca, cu = user_perms.get(int(r["id"]), (False, False))
            allowed = is_writable and ca and cu
            if not allowed:
                continue

        entry: Dict[str, Any] = {
            "source_id": int(r["id"]),
            "library_id": r["library_id"],
            "name": r["name"],
            "source_mode": r["source_mode"],
            "allow_upload": bool(r["allow_upload"]),
            "writable": is_writable,
            "can_upload": allowed,
        }
        if user_role == "admin":
            entry["path"] = r["path"]
        result.append(entry)
    return result


# ==============================================================================
# 13.8.6 — VALIDAÇÃO ESTRUTURAL E UPLOAD EM STREAMING
# ==============================================================================

def validate_uploaded_document_file(file_path: Path, fmt: str) -> Dict[str, Any]:
    """Valida assinatura mágica e integridade estrutural de PDF ou EPUB (contra corrupção/ZIP bomb/symlinks)."""
    if not file_path.exists() or file_path.stat().st_size == 0:
        raise ImportValidationError("Arquivo vazio ou inacessível.")

    with open(file_path, "rb") as fh:
        magic = fh.read(8)

    if fmt == "pdf":
        if not magic.startswith(b"%PDF-"):
            raise ImportValidationError("Assinatura inválida: o arquivo não é um PDF autêntico (%PDF-).")
        try:
            from pypdf import PdfReader

            reader = PdfReader(str(file_path))
            page_count = len(reader.pages)
            if page_count <= 0:
                raise ImportValidationError("PDF inválido ou sem páginas legíveis.")
            return {"format": "pdf", "page_count": page_count}
        except ImportValidationError:
            raise
        except Exception as exc:
            raise ImportValidationError(f"PDF corrompido ou ilegível: {exc}")

    if fmt == "epub":
        if not magic.startswith(b"PK\x03\x04"):
            raise ImportValidationError("Assinatura inválida: o arquivo não é um pacote EPUB/ZIP autêntico.")
        try:
            with zipfile.ZipFile(file_path, "r") as zf:
                infos = zf.infolist()
                if len(infos) == 0 or len(infos) > MAX_EPUB_ENTRIES:
                    raise ImportValidationError(f"EPUB excede o limite seguro de {MAX_EPUB_ENTRIES} entradas.")

                total_uncomp = 0
                total_comp = 0
                has_container = False
                for info in infos:
                    name = info.filename
                    if name.startswith("/") or name.startswith("\\") or ".." in Path(name).parts or "\x00" in name:
                        raise ImportValidationError("EPUB rejeitado: caminho interno inseguro (path traversal).")
                    mode = (info.external_attr >> 16) & 0o170000
                    if mode == stat.S_IFLNK:
                        raise ImportValidationError("EPUB rejeitado: link simbólico interno não permitido.")
                    total_uncomp += max(0, info.file_size)
                    total_comp += max(0, info.compress_size)
                    if total_uncomp > MAX_EPUB_UNCOMPRESSED_BYTES:
                        raise ImportValidationError("EPUB rejeitado: expansão descompactada excede o limite de segurança.")
                    if name == "META-INF/container.xml":
                        has_container = True

                if total_comp > 0 and (total_uncomp / total_comp) > MAX_EPUB_COMPRESSION_RATIO:
                    raise ImportValidationError("EPUB rejeitado: taxa de compressão suspeita (possível ZIP bomb).")
                if not has_container:
                    raise ImportValidationError("EPUB inválido: META-INF/container.xml ausente.")
                return {"format": "epub", "entries": len(infos), "uncompressed_bytes": total_uncomp}
        except ImportValidationError:
            raise
        except zipfile.BadZipFile:
            raise ImportValidationError("Arquivo EPUB corrompido (ZIP inválido).")
        except Exception as exc:
            raise ImportValidationError(f"Falha ao validar estrutura EPUB: {exc}")

    raise ImportValidationError("Formato não suportado.")


def _choose_non_colliding_path(dest_dir: Path, filename: str) -> Path:
    """Garante publicação sem sobrescrita silenciosa de arquivos existentes."""
    candidate = dest_dir / filename
    if not candidate.exists():
        return candidate
    stem = Path(filename).stem
    ext = Path(filename).suffix
    for idx in range(2, 1000):
        alt = dest_dir / f"{stem}-{idx}{ext}"
        if not alt.exists():
            return alt
    return dest_dir / f"{stem}-{uuid.uuid4().hex[:8]}{ext}"


def stream_upload_and_enqueue(
    chunk_iter: Iterable[bytes],
    original_filename: str,
    source_id: int,
    user_id: int,
    user_role: str,
    subdir: str = "",
    library_id: Optional[str] = None,
    process_sync: bool = False,
) -> Dict[str, Any]:
    """
    Recebe arquivo em streaming (64 KiB/chunk), valida limites/disco/estrutura/duplicidade,
    publica atomicamente no destino gravável autorizado e cria job persistente em `import_jobs`.
    """
    allowed, src = can_user_upload_to_source(user_id, user_role, source_id)
    if not src:
        raise ImportNotFoundError("Fonte de destino não encontrada ou inativa.")
    if not allowed:
        if src["source_mode"] != "managed_writable" or not src["allow_upload"]:
            raise ImportForbiddenError("Esta fonte é somente para leitura e não aceita uploads web.")
        raise ImportForbiddenError("Você não tem permissão para importar arquivos neste destino.")

    clean_filename, fmt = _sanitize_filename(original_filename)
    clean_subdir = _sanitize_subdir(subdir)
    dest_root = Path(src["path"])
    dest_dir = _resolve_contained_dir(dest_root, clean_subdir)
    dest_dir.mkdir(parents=True, exist_ok=True)

    # Checa espaço livre antes do streaming
    free_bytes = shutil.disk_usage(dest_dir).free
    if free_bytes < config.MIN_FREE_DISK_BYTES:
        raise InsufficientStorageError("Espaço livre insuficiente em disco para receber o upload.")

    job_id = str(uuid.uuid4())
    tmp_path = _tmp_dir() / f"{job_id}.part"
    hasher = hashlib.sha256()
    total_written = 0

    try:
        with open(tmp_path, "wb") as out_f:
            for chunk in chunk_iter:
                if not chunk:
                    continue
                total_written += len(chunk)
                if total_written > config.MAX_UPLOAD_FILE_BYTES:
                    raise ImportTooLargeError(
                        f"Arquivo excede o limite máximo de {config.MAX_UPLOAD_FILE_BYTES // (1024 * 1024)} MiB."
                    )
                hasher.update(chunk)
                out_f.write(chunk)

        if total_written == 0:
            raise ImportValidationError("Nenhum conteúdo recebido no upload.")

        # Recheca espaço livre após tamanho conhecido
        if shutil.disk_usage(dest_dir).free < config.MIN_FREE_DISK_BYTES:
            raise InsufficientStorageError("Espaço livre insuficiente em disco após gravação temporária.")

        sha256_hex = hasher.hexdigest()

        # Validação estrutural real antes de publicar
        val_info = validate_uploaded_document_file(tmp_path, fmt)

        # Detecção de duplicidade por SHA-256 em jobs anteriores concluídos
        with get_db() as conn:
            dup_job = conn.execute(
                """
                SELECT j.book_id, b.bib_work_id, b.title
                FROM import_jobs j
                JOIN books b ON b.id = j.book_id
                WHERE j.sha256 = ? AND j.status = 'completed' AND b.is_missing = 0
                LIMIT 1;
                """,
                (sha256_hex,),
            ).fetchone()

            if dup_job:
                tmp_path.unlink(missing_ok=True)
                conn.execute(
                    """
                    INSERT INTO import_jobs (
                        id, user_id, source_id, library_id, subdir, original_filename,
                        format, filesize, sha256, status, progress_percent, book_id, work_id,
                        details_json, completed_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'duplicate', 100, ?, ?, ?, CURRENT_TIMESTAMP);
                    """,
                    (
                        job_id,
                        user_id,
                        source_id,
                        library_id,
                        clean_subdir,
                        clean_filename,
                        fmt,
                        total_written,
                        sha256_hex,
                        dup_job["book_id"],
                        dup_job["bib_work_id"],
                        json.dumps({"duplicate_of_title": dup_job["title"], **val_info}, ensure_ascii=False),
                    ),
                )
                conn.commit()
                return get_import_job(job_id, user_id=user_id, user_role=user_role)

        # Publicação atômica sem sobrescrita silenciosa
        final_path = _choose_non_colliding_path(dest_dir, clean_filename)
        try:
            os.replace(tmp_path, final_path)
        except OSError:
            shutil.move(str(tmp_path), str(final_path))
        os.chmod(final_path, 0o644)

        rel_path = str(final_path.relative_to(dest_root.resolve())).replace("\\", "/")

        with get_db() as conn:
            conn.execute(
                """
                INSERT INTO import_jobs (
                    id, user_id, source_id, library_id, subdir, original_filename,
                    stored_rel_path, format, filesize, sha256, status, progress_percent,
                    details_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'queued', 20, ?);
                """,
                (
                    job_id,
                    user_id,
                    source_id,
                    library_id,
                    clean_subdir,
                    clean_filename,
                    rel_path,
                    fmt,
                    total_written,
                    sha256_hex,
                    json.dumps(val_info, ensure_ascii=False),
                ),
            )
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise

    if process_sync:
        process_import_job(job_id)
    else:
        t = threading.Thread(target=process_import_job, args=(job_id,), daemon=True, name=f"import-{job_id[:8]}")
        t.start()

    return get_import_job(job_id, user_id=user_id, user_role=user_role)


# ==============================================================================
# 13.8.7 — PROCESSAMENTO ASSÍNCRONO, RECUPERAÇÃO E CANCELAMENTO
# ==============================================================================

def process_import_job(job_id: str) -> Optional[Dict[str, Any]]:
    """Processa um job persistente sob BoundedSemaphore(1): indexação, backfill bibliográfico e capa."""
    with _IMPORT_SEM:
        with get_db() as conn:
            row = conn.execute("SELECT * FROM import_jobs WHERE id = ?;", (job_id,)).fetchone()
            if not row or row["status"] in ("completed", "duplicate", "cancelled"):
                return dict(row) if row else None
            if int(row["attempts"] or 0) >= int(row["max_attempts"] or 3):
                conn.execute(
                    "UPDATE import_jobs SET status = 'failed', error_message = 'Limite de tentativas excedido.', updated_at = CURRENT_TIMESTAMP WHERE id = ?;",
                    (job_id,),
                )
                return None

            conn.execute(
                """
                UPDATE import_jobs
                SET status = 'processing', progress_percent = 45, attempts = attempts + 1, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?;
                """,
                (job_id,),
            )
            source_id = int(row["source_id"])
            rel_path = row["stored_rel_path"]
            fmt = row["format"]

        try:
            # Varredura incremental da fonte específica
            library.scan_library(source_id=source_id)

            book_id = None
            work_id = None
            with get_db() as conn:
                brow = conn.execute(
                    "SELECT id, bib_work_id FROM books WHERE source_id = ? AND rel_path = ? AND is_missing = 0;",
                    (source_id, rel_path),
                ).fetchone()
                if not brow:
                    raise RuntimeError("Arquivo publicado não foi indexado pelo scanner.")
                book_id = brow["id"]
                if not brow["bib_work_id"]:
                    bs.backfill_bibliographic_model_in_cursor(conn.cursor())
                    brow2 = conn.execute("SELECT bib_work_id FROM books WHERE id = ?;", (book_id,)).fetchone()
                    work_id = brow2["bib_work_id"] if brow2 else None
                else:
                    work_id = brow["bib_work_id"]

                conn.execute(
                    "UPDATE import_jobs SET progress_percent = 80, book_id = ?, work_id = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?;",
                    (book_id, work_id, job_id),
                )

            # Extração leve de capa (EPUB ou PDF) sem bloquear falha do job caso não exista imagem
            try:
                if fmt == "epub":
                    covers_service.apply_epub_embedded_cover(book_id)
                else:
                    covers_service.get_or_create_book_cover(book_id, variant="card")
            except Exception:
                pass

            with get_db() as conn:
                conn.execute(
                    """
                    UPDATE import_jobs
                    SET status = 'completed', progress_percent = 100, book_id = ?, work_id = ?,
                        error_message = '', updated_at = CURRENT_TIMESTAMP, completed_at = CURRENT_TIMESTAMP
                    WHERE id = ? AND status != 'cancelled';
                    """,
                    (book_id, work_id, job_id),
                )
        except Exception as exc:
            with get_db() as conn:
                conn.execute(
                    """
                    UPDATE import_jobs
                    SET status = 'failed', error_message = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE id = ? AND status != 'cancelled';
                    """,
                    (str(exc)[:500], job_id),
                )

        return get_import_job(job_id, user_id=0, user_role="admin")


def get_import_job(job_id: str, user_id: int, user_role: str = "reader") -> Optional[Dict[str, Any]]:
    with get_db() as conn:
        row = conn.execute(
            """
            SELECT j.*, ls.name AS source_name, b.title AS book_title
            FROM import_jobs j
            LEFT JOIN library_sources ls ON ls.id = j.source_id
            LEFT JOIN books b ON b.id = j.book_id
            WHERE j.id = ?;
            """,
            (job_id,),
        ).fetchone()
        if not row:
            return None
        if user_role != "admin" and int(row["user_id"]) != int(user_id):
            return None
        d = dict(row)
        try:
            d["details"] = json.loads(d.pop("details_json") or "{}")
        except Exception:
            d["details"] = {}
        return d


def list_import_jobs(user_id: int, user_role: str = "reader", limit: int = 50) -> List[Dict[str, Any]]:
    limit = max(1, min(int(limit or 50), 200))
    with get_db() as conn:
        if user_role == "admin":
            rows = conn.execute(
                """
                SELECT j.*, ls.name AS source_name, b.title AS book_title, u.username
                FROM import_jobs j
                LEFT JOIN library_sources ls ON ls.id = j.source_id
                LEFT JOIN books b ON b.id = j.book_id
                LEFT JOIN users u ON u.id = j.user_id
                ORDER BY j.created_at DESC
                LIMIT ?;
                """,
                (limit,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT j.*, ls.name AS source_name, b.title AS book_title
                FROM import_jobs j
                LEFT JOIN library_sources ls ON ls.id = j.source_id
                LEFT JOIN books b ON b.id = j.book_id
                WHERE j.user_id = ?
                ORDER BY j.created_at DESC
                LIMIT ?;
                """,
                (int(user_id), limit),
            ).fetchall()

    out = []
    for r in rows:
        d = dict(r)
        try:
            d["details"] = json.loads(d.pop("details_json") or "{}")
        except Exception:
            d["details"] = {}
        out.append(d)
    return out


def cancel_import_job(job_id: str, user_id: int, user_role: str = "reader") -> Optional[Dict[str, Any]]:
    """Cancela um job ainda em fila sem excluir fisicamente arquivos já publicados."""
    with get_db() as conn:
        row = conn.execute("SELECT * FROM import_jobs WHERE id = ?;", (job_id,)).fetchone()
        if not row:
            return None
        if user_role != "admin" and int(row["user_id"]) != int(user_id):
            raise ImportForbiddenError("Sem permissão para cancelar esta importação.")
        if row["status"] not in ("queued", "validating"):
            raise ImportValidationError(f"Não é possível cancelar job no estado '{row['status']}'.")
        conn.execute(
            "UPDATE import_jobs SET status = 'cancelled', updated_at = CURRENT_TIMESTAMP, completed_at = CURRENT_TIMESTAMP WHERE id = ?;",
            (job_id,),
        )
    (_tmp_dir() / f"{job_id}.part").unlink(missing_ok=True)
    return get_import_job(job_id, user_id=user_id, user_role=user_role)


def recover_interrupted_import_jobs() -> Dict[str, int]:
    """Recupera jobs interrompidos por reinicialização do servidor e remove resíduos `.part`."""
    cleaned_tmp = 0
    tdir = _tmp_dir()
    if tdir.exists():
        for p in tdir.glob("*.part"):
            try:
                p.unlink()
                cleaned_tmp += 1
            except OSError:
                pass

    recovered = 0
    with get_db() as conn:
        cur = conn.execute(
            """
            UPDATE import_jobs
            SET status = 'failed',
                error_message = 'Interrompido durante reinicialização do servidor. Reenvie ou reprocesse o arquivo.',
                updated_at = CURRENT_TIMESTAMP
            WHERE status IN ('validating', 'processing');
            """
        )
        recovered = int(cur.rowcount or 0)
    return {"recovered_jobs": recovered, "cleaned_tmp_files": cleaned_tmp}
