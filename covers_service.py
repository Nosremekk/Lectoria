"""
Módulo de gerenciamento de capas de livros do Lectoria (Iteração 8).
Implementa estratégia em três camadas:
1. Prioridade 1: Extração de capa real a partir da primeira página do PDF ou cache renderizado pelo leitor (PDF.js),
   com invalidação automática caso o hash do arquivo PDF mude.
2. Prioridade 2: Capa personalizada enviada pelo usuário/administrador (compartilhada no catálogo),
   com validação rigorosa de assinatura binária (magic bytes), dimensões e limite de tamanho.
3. Prioridade 3: Capa editorial substituta determinística em SVG (sem IA e sem serviços externos).
"""

from datetime import datetime
from email.parser import BytesParser
from email.policy import default as default_email_policy
import hashlib
import os
from pathlib import Path
import struct
from typing import Any, Dict, Optional, Tuple
import zlib
import pypdf

import config
from database import get_db
from library import BookNotFoundError, SecurityError, resolve_book_path
from thumbnail_service import (
    get_or_create_thumbnail,
    invalidate_book_thumbnails,
    pregenerate_book_thumbnails,
)

# Limite máximo de 5 MB para upload de capas personalizadas
MAX_COVER_SIZE_BYTES = 5 * 1024 * 1024
MIN_COVER_SIZE_BYTES = 24


class CoverError(Exception):
    """Exceção base para erros relacionados a capas."""
    pass


class CoverValidationError(CoverError):
    """Exceção levantada quando o arquivo de capa enviado é inválido ou inseguro."""
    pass


class CoverTooLargeError(CoverError):
    """Exceção levantada quando o arquivo de capa excede o limite de tamanho."""
    pass


# Paletas editoriais clássicas inspiradas em encadernações de tecido e imprensa tradicional
EDITORIAL_PALETTES = [
    {"bg": "#1F3042", "bg_dark": "#152230", "ink": "#F4EFE6", "accent": "#C8A97E", "muted": "#A3B1BF"},  # Azul Prússia
    {"bg": "#4F2124", "bg_dark": "#381518", "ink": "#F6F0E6", "accent": "#D4B483", "muted": "#C49FA2"},  # Borgonha Clássico
    {"bg": "#233B2E", "bg_dark": "#17281F", "ink": "#F2EFE9", "accent": "#C2A878", "muted": "#9BB0A3"},  # Verde Musgo
    {"bg": "#5C3D24", "bg_dark": "#402916", "ink": "#F7F2E8", "accent": "#DFC18D", "muted": "#C4AE99"},  # Ocre Encadernação
    {"bg": "#2C2B29", "bg_dark": "#1D1C1A", "ink": "#F0ECE1", "accent": "#C5A06D", "muted": "#9E9B95"},  # Grafite Editorial
    {"bg": "#3A263B", "bg_dark": "#261827", "ink": "#F5EFE8", "accent": "#CEB08A", "muted": "#B29FB3"},  # Aubergine Sóbrio
]


def _escape_xml(text: str) -> str:
    """Escapa caracteres especiais para inserção segura em SVG/XML."""
    if not text:
        return ""
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&#39;")
    )


def validate_cover_image(data: bytes) -> Tuple[str, str, int, int]:
    """
    Valida os bytes reais (magic bytes) e cabeçalho de uma imagem de capa.
    Suporta exclusivamente PNG, JPEG e WebP.
    Rejeita HTML, SVG, scripts, arquivos truncados ou maiores que MAX_COVER_SIZE_BYTES.
    Retorna (extensao, mime_type, largura, altura).
    """
    if not data or not isinstance(data, (bytes, bytearray)):
        raise CoverValidationError("Nenhum dado de imagem recebido.")

    size = len(data)
    if size < MIN_COVER_SIZE_BYTES:
        raise CoverValidationError("Arquivo de imagem muito pequeno ou truncado.")

    if size > MAX_COVER_SIZE_BYTES:
        raise CoverTooLargeError(
            f"A imagem excede o tamanho máximo permitido de {MAX_COVER_SIZE_BYTES // (1024 * 1024)} MB."
        )

    # Bloqueio defensivo contra payloads de script disfarçados no início do arquivo
    head_lower = bytes(data[:512]).lower()
    for forbidden_token in (b"<script", b"<!doctype html", b"<html", b"<svg", b"javascript:"):
        if forbidden_token in head_lower:
            raise CoverValidationError("Conteúdo executável ou marcação não permitida em imagem de capa.")

    # 1. Validação de PNG: \x89PNG\r\n\x1a\n seguido por chunk IHDR
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        if len(data) < 24 or data[12:16] != b"IHDR":
            raise CoverValidationError("Cabeçalho PNG malformado (IHDR ausente).")
        width, height = struct.unpack(">II", data[16:24])
        if width < 16 or height < 16 or width > 12000 or height > 12000:
            raise CoverValidationError("Dimensões de imagem PNG inválidas (mínimo 16x16 pixels).")
        return ("png", "image/png", width, height)

    # 2. Validação de JPEG: \xff\xd8\xff
    if data[:3] == b"\xff\xd8\xff":
        width, height, components = _parse_jpeg_info(data)
        if width < 16 or height < 16 or width > 12000 or height > 12000:
            raise CoverValidationError("Arquivo JPEG corrompido ou com dimensões inválidas (mínimo 16x16 pixels).")
        return ("jpg", "image/jpeg", width, height)

    # 3. Validação de WebP: RIFF....WEBP
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        if data[12:15] != b"VP8":
            raise CoverValidationError("Cabeçalho WebP inválido.")
        return ("webp", "image/webp", 400, 600)

    raise CoverValidationError("Formato de arquivo inválido. Envie apenas imagens PNG, JPEG ou WebP.")


def _parse_jpeg_info(data: bytes) -> Tuple[int, int, int]:
    """Extrai (largura, altura, num_componentes) de um stream JPEG inspecionando os marcadores SOF."""
    idx = 2
    length = len(data)
    sof_markers = {
        0xC0, 0xC1, 0xC2, 0xC3,
        0xC5, 0xC6, 0xC7,
        0xC9, 0xCA, 0xCB,
        0xCD, 0xCE, 0xCF,
    }
    while idx < length - 8:
        if data[idx] != 0xFF:
            idx += 1
            continue
        while idx < length and data[idx] == 0xFF:
            idx += 1
        if idx >= length:
            break
        marker = data[idx]
        idx += 1

        if marker in (0xD8, 0xD9) or (0xD0 <= marker <= 0xD7) or marker == 0x01:
            continue

        if idx + 2 > length:
            break
        seg_len = struct.unpack(">H", data[idx:idx + 2])[0]
        if seg_len < 2 or idx + seg_len > length:
            break

        if marker in sof_markers:
            if idx + 8 <= length:
                height, width, components = struct.unpack(">HHB", data[idx + 3:idx + 8])
                return (width, height, components)
            break

        idx += seg_len

    return (0, 0, 0)


def _parse_jpeg_dimensions(data: bytes) -> Tuple[int, int]:
    """Extrai largura e altura de um stream JPEG inspecionando os marcadores SOF."""
    w, h, _ = _parse_jpeg_info(data)
    return (w, h)


def _is_raw_pixel_buffer_valid(raw_pixels: bytes) -> bool:
    """
    Inspeciona estatisticamente um buffer de pixels (RGB ou Grayscale) para rejeitar
    retângulos totalmente pretos, máscaras de transparência ou imagens vazias/uniformes.
    """
    if not raw_pixels or len(raw_pixels) < 64:
        return False
    step = max(1, len(raw_pixels) // 4096)
    sample = raw_pixels[::step]
    if not sample:
        return False
    n = len(sample)
    mean_val = sum(sample) / n
    dark_count = sum(1 for b in sample if b < 22)
    bright_count = sum(1 for b in sample if b > 250)
    val_range = max(sample) - min(sample)
    # Rejeita se >82% dos pixels forem pretos, ou >97% brancos puros, ou sem contraste (cor sólida)
    if (dark_count / n) > 0.82 or mean_val < 20.0:
        return False
    if (bright_count / n) > 0.97 or val_range < 12:
        return False
    return True


def is_extracted_cover_visually_valid(img_bytes: bytes) -> bool:
    """
    Verifica se uma imagem de capa extraída (JPEG ou PNG) é visualmente válida:
    - Rejeita JPEGs CMYK/YCCK de 4 canais (que renderizam invertidos/pretos no navegador).
    - Rejeita PNGs cujos pixels descomprimidos sejam predominantemente pretos ou uniformes.
    """
    if not img_bytes or len(img_bytes) < 64:
        return False
    if img_bytes[:3] == b"\xff\xd8\xff":
        w, h, comps = _parse_jpeg_info(img_bytes)
        if w < 48 or h < 48 or comps not in (1, 3):
            return False
        return True
    if img_bytes[:8] == b"\x89PNG\r\n\x1a\n":
        try:
            idx = 8
            idat_chunks = bytearray()
            while idx + 8 <= len(img_bytes):
                c_len = struct.unpack(">I", img_bytes[idx:idx + 4])[0]
                c_type = img_bytes[idx + 4:idx + 8]
                c_data = img_bytes[idx + 8:idx + 8 + c_len]
                if c_type == b"IDAT":
                    idat_chunks.extend(c_data)
                elif c_type == b"IEND":
                    break
                idx += 12 + c_len
            if idat_chunks:
                decompressed = zlib.decompress(bytes(idat_chunks))
                return _is_raw_pixel_buffer_valid(decompressed)
        except Exception:
            return False
    return True


def _encode_raw_pixels_to_png(raw_pixels: bytes, width: int, height: int, channels: int) -> Optional[bytes]:
    """
    Converte um buffer bruto de pixels 8-bit (RGB ou Grayscale) em um arquivo PNG válido
    usando exclusivamente a biblioteca padrão do Python (struct + zlib).
    """
    if width <= 0 or height <= 0 or channels not in (1, 3):
        return None
    row_bytes = width * channels
    expected_len = row_bytes * height
    if len(raw_pixels) < expected_len:
        return None

    # Constrói scanlines precedidas pelo byte de filtro 0 (None)
    scanlines = bytearray()
    for y in range(height):
        start = y * row_bytes
        scanlines.append(0)
        scanlines.extend(raw_pixels[start:start + row_bytes])

    def _make_chunk(chunk_type: bytes, chunk_data: bytes) -> bytes:
        crc = zlib.crc32(chunk_type + chunk_data) & 0xFFFFFFFF
        return struct.pack(">I", len(chunk_data)) + chunk_type + chunk_data + struct.pack(">I", crc)

    color_type = 2 if channels == 3 else 0
    ihdr_data = struct.pack(">IIBBBBB", width, height, 8, color_type, 0, 0, 0)
    compressed_idat = zlib.compress(bytes(scanlines), level=6)

    return (
        b"\x89PNG\r\n\x1a\n"
        + _make_chunk(b"IHDR", ihdr_data)
        + _make_chunk(b"IDAT", compressed_idat)
        + _make_chunk(b"IEND", b"")
    )


def _extract_cover_from_pdf_file(pdf_path: Path) -> Optional[Tuple[bytes, str, str]]:
    """
    Inspeciona as primeiras páginas do arquivo PDF em busca de uma imagem de capa real.
    Suporta streams JPEG (/DCTDecode) e buffers de imagem (/FlateDecode RGB/Gray).
    Trata de maneira segura PDFs protegidos por senha, truncados ou corrompidos.
    """
    try:
        with open(pdf_path, "rb") as fh:
            reader = pypdf.PdfReader(fh, strict=False)
            if reader.is_encrypted:
                try:
                    dec_result = reader.decrypt("")
                    if dec_result == 0:
                        return None
                except Exception:
                    return None

            num_pages = len(reader.pages)
            if num_pages == 0:
                return None

            # Inspeciona até as 2 primeiras páginas em busca da imagem principal da capa
            pages_to_check = min(2, num_pages)
            for page_idx in range(pages_to_check):
                page = reader.pages[page_idx]
                resources = page.get("/Resources")
                if not resources:
                    continue
                resources_obj = resources.get_object()
                xobjects = resources_obj.get("/XObject")
                if not xobjects:
                    continue
                xobjects_obj = xobjects.get_object()

                best_candidate: Optional[Tuple[int, bytes, str, str]] = None

                # Coleta referências de objetos que atuam como máscaras (/SMask ou /Mask)
                mask_obj_ids = set()
                for _, ref in xobjects_obj.items():
                    try:
                        o = ref.get_object()
                        for m_key in ("/SMask", "/Mask"):
                            m_ref = o.get(m_key)
                            if m_ref is not None and hasattr(m_ref, "idnum"):
                                mask_obj_ids.add(m_ref.idnum)
                    except Exception:
                        pass

                for _, ref in xobjects_obj.items():
                    try:
                        if hasattr(ref, "idnum") and ref.idnum in mask_obj_ids:
                            continue
                        obj = ref.get_object()
                        if obj.get("/Subtype") != "/Image":
                            continue
                        # Ignora máscaras binárias ou imagens com máscara de transparência separada
                        if obj.get("/ImageMask") or obj.get("/SMask") is not None or obj.get("/Mask") is not None:
                            continue

                        width = int(obj.get("/Width") or 0)
                        height = int(obj.get("/Height") or 0)
                        if width < 48 or height < 48 or width > 8000 or height > 8000:
                            continue

                        area = width * height
                        filters = obj.get("/Filter")
                        if isinstance(filters, list):
                            filter_list = [str(f) for f in filters]
                        elif filters:
                            filter_list = [str(filters)]
                        else:
                            filter_list = []

                        cs_raw = obj.get("/ColorSpace")
                        cs_str = str(cs_raw) if cs_raw is not None else "/DeviceRGB"
                        if "CMYK" in cs_str.upper():
                            continue

                        # Caso 1: Imagem JPEG incorporada (/DCTDecode)
                        if "/DCTDecode" in filter_list:
                            raw_stream = getattr(obj, "_data", None)
                            if not raw_stream:
                                continue
                            if filter_list[0] == "/FlateDecode":
                                raw_stream = zlib.decompress(raw_stream)

                            if (
                                len(raw_stream) <= MAX_COVER_SIZE_BYTES
                                and raw_stream[:3] == b"\xff\xd8\xff"
                                and is_extracted_cover_visually_valid(raw_stream)
                            ):
                                if best_candidate is None or area > best_candidate[0]:
                                    best_candidate = (area, raw_stream, "jpg", "image/jpeg")

                        # Caso 2: Imagem raster comprimida com FlateDecode (RGB ou Grayscale 8-bit)
                        elif filter_list == ["/FlateDecode"] or not filter_list:
                            bpc = int(obj.get("/BitsPerComponent") or 8)
                            cs = str(obj.get("/ColorSpace") or "/DeviceRGB")
                            if bpc == 8 and cs in ("/DeviceRGB", "/DeviceGray") and area <= (2500 * 2500):
                                decoded = obj.get_data()
                                if not _is_raw_pixel_buffer_valid(decoded):
                                    continue
                                channels = 3 if cs == "/DeviceRGB" else 1
                                png_bytes = _encode_raw_pixels_to_png(decoded, width, height, channels)
                                if png_bytes and len(png_bytes) <= MAX_COVER_SIZE_BYTES:
                                    if best_candidate is None or area > best_candidate[0]:
                                        best_candidate = (area, png_bytes, "png", "image/png")
                    except Exception:
                        continue

                if best_candidate is not None:
                    return (best_candidate[1], best_candidate[2], best_candidate[3])

        return None
    except Exception:
        return None


def _wrap_title_lines(title: str, max_chars: int = 18, max_lines: int = 4) -> list[str]:
    """Divide o título do livro em linhas equilibradas para diagramação na capa SVG."""
    words = (title or "Documento Sem Título").strip().split()
    if not words:
        return ["Documento"]

    lines: list[str] = []
    current = ""
    for word in words:
        if len(word) > max_chars and not current:
            lines.append(word[:max_chars - 1] + "…")
        elif not current:
            current = word
        elif len(current) + 1 + len(word) <= max_chars:
            current += " " + word
        else:
            lines.append(current)
            current = word
            if len(lines) >= max_lines - 1:
                break

    if current and len(lines) < max_lines:
        lines.append(current)

    # Se sobraram palavras, adiciona reticências na última linha
    total_joined = " ".join(lines)
    full_joined = " ".join(words)
    if len(full_joined) > len(total_joined) and lines:
        if not lines[-1].endswith("…"):
            lines[-1] = lines[-1][: max(1, max_chars - 1)].rstrip() + "…"

    return lines


def generate_editorial_svg_cover(
    book_id: str,
    title: str,
    author: Optional[str] = None,
    category: Optional[str] = None,
) -> str:
    """
    Gera uma capa editorial determinística em SVG para livros sem capa de imagem.
    A aparência é derivada do hash determinístico do identificador estável do livro,
    utilizando título, autor e categoria quando disponíveis.
    """
    seed_str = f"{book_id}:{title or ''}:{author or ''}"
    digest = hashlib.sha256(seed_str.encode("utf-8")).digest()
    palette = EDITORIAL_PALETTES[digest[0] % len(EDITORIAL_PALETTES)]
    motif_type = digest[1] % 4

    clean_title = (title or "Obra Sem Título").strip()
    clean_author = (author or "Acervo Pessoal").strip()
    if len(clean_author) > 28:
        clean_author = clean_author[:27].rstrip() + "…"

    header_label = (category or "EDIÇÃO DIGITAL").strip().upper()
    if len(header_label) > 24:
        header_label = header_label[:23].rstrip() + "…"

    title_lines = _wrap_title_lines(clean_title, max_chars=18, max_lines=4)
    title_tspans = ""
    start_y = 185 - (len(title_lines) - 1) * 16
    for idx, line in enumerate(title_lines):
        dy = 0 if idx == 0 else 34
        title_tspans += f'<tspan x="190" dy="{dy}">{_escape_xml(line)}</tspan>'

    # Ornamento central discreto e determinístico
    if motif_type == 0:
        motif_svg = f"""
        <circle cx="190" cy="340" r="24" fill="none" stroke="{palette['accent']}" stroke-width="1" opacity="0.65"/>
        <circle cx="190" cy="340" r="16" fill="none" stroke="{palette['accent']}" stroke-width="0.75" opacity="0.45"/>
        <path d="M178 340 H202 M190 328 V352" stroke="{palette['accent']}" stroke-width="1" opacity="0.65"/>
        """
    elif motif_type == 1:
        motif_svg = f"""
        <rect x="170" y="320" width="40" height="40" transform="rotate(45 190 340)" fill="none" stroke="{palette['accent']}" stroke-width="1" opacity="0.65"/>
        <rect x="176" y="326" width="28" height="28" transform="rotate(45 190 340)" fill="none" stroke="{palette['accent']}" stroke-width="0.75" opacity="0.45"/>
        """
    elif motif_type == 2:
        motif_svg = f"""
        <line x1="145" y1="336" x2="235" y2="336" stroke="{palette['accent']}" stroke-width="1" opacity="0.7"/>
        <line x1="165" y1="344" x2="215" y2="344" stroke="{palette['accent']}" stroke-width="1" opacity="0.5"/>
        <circle cx="190" cy="340" r="3.5" fill="{palette['accent']}" opacity="0.8"/>
        """
    else:
        initial = _escape_xml(clean_title[0].upper()) if clean_title else "L"
        motif_svg = f"""
        <rect x="168" y="318" width="44" height="44" rx="2" fill="none" stroke="{palette['accent']}" stroke-width="1" opacity="0.6"/>
        <text x="190" y="348" text-anchor="middle" fill="{palette['accent']}" font-family="Georgia, serif" font-size="22" font-style="italic" opacity="0.85">{initial}</text>
        """

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 360 510" width="100%" height="100%">
  <defs>
    <linearGradient id="bgGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="{palette['bg']}"/>
      <stop offset="100%" stop-color="{palette['bg_dark']}"/>
    </linearGradient>
    <linearGradient id="spineGrad" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#000000" stop-opacity="0.38"/>
      <stop offset="35%" stop-color="#ffffff" stop-opacity="0.06"/>
      <stop offset="75%" stop-color="#000000" stop-opacity="0.22"/>
      <stop offset="100%" stop-color="#000000" stop-opacity="0.0"/>
    </linearGradient>
  </defs>
  <rect width="360" height="510" fill="url(#bgGrad)"/>
  <rect width="22" height="510" fill="url(#spineGrad)"/>
  <line x1="22" y1="0" x2="22" y2="510" stroke="{palette['accent']}" stroke-width="0.6" opacity="0.25"/>

  <!-- Moldura Editorial Dupla -->
  <rect x="40" y="28" width="296" height="454" fill="none" stroke="{palette['accent']}" stroke-width="1.2" opacity="0.55"/>
  <rect x="46" y="34" width="284" height="442" fill="none" stroke="{palette['accent']}" stroke-width="0.6" opacity="0.35"/>

  <!-- Cabeçalho da Coleção / Categoria -->
  <text x="190" y="66" text-anchor="middle" fill="{palette['accent']}" font-family="sans-serif" font-size="10" letter-spacing="2.5" opacity="0.85">{_escape_xml(header_label)}</text>
  <line x1="150" y1="78" x2="230" y2="78" stroke="{palette['accent']}" stroke-width="0.75" opacity="0.45"/>

  <!-- Título da Obra -->
  <text x="190" y="{start_y}" text-anchor="middle" fill="{palette['ink']}" font-family="Georgia, 'Palatino Linotype', 'Book Antiqua', serif" font-size="25" font-weight="600">
    {title_tspans}
  </text>

  <!-- Ornamento Editorial -->
  {motif_svg}

  <!-- Rodapé / Autor -->
  <line x1="130" y1="422" x2="250" y2="422" stroke="{palette['accent']}" stroke-width="0.6" opacity="0.35"/>
  <text x="190" y="448" text-anchor="middle" fill="{palette['muted']}" font-family="Georgia, serif" font-size="14" font-style="italic">
    {_escape_xml(clean_author)}
  </text>
</svg>"""
    return svg


def _remove_cached_files_for_book(book_id: str, prefix_filter: Optional[str] = None) -> None:
    """Remove arquivos de capa associados a um livro no diretório COVERS_DIR."""
    if not config.COVERS_DIR.exists():
        return
    pattern = f"{book_id}_{prefix_filter}*" if prefix_filter else f"{book_id}_*"
    for p in config.COVERS_DIR.glob(pattern):
        try:
            if p.is_file():
                p.unlink()
        except OSError:
            pass


def cleanup_covers_for_book_ids(book_ids: list[str]) -> None:
    """Remove os caches de capas geradas de uma lista de livros (ex: ao remover uma fonte)."""
    for bid in book_ids:
        _remove_cached_files_for_book(bid)


def invalidate_extracted_cover_if_needed(book_id: str) -> None:
    """Remove o cache de capa extraída quando o arquivo PDF original sofreu alteração."""
    _remove_cached_files_for_book(book_id, prefix_filter="extracted")


def _apply_cover_variant(book_id: str, cover: Dict[str, Any], variant: str) -> Dict[str, Any]:
    """Resolve variante de thumbnail (`card` ou `detail`) a partir de uma capa original em disco."""
    if variant not in ("card", "detail") or cover.get("file_path") is None:
        cover["variant"] = "original" if cover.get("file_path") is not None else "fallback"
        return cover

    thumb = get_or_create_thumbnail(book_id, cover["file_path"], variant=variant)
    if thumb is not None and thumb.get("file_path") is not None:
        return {
            "type": cover["type"],
            "file_path": thumb["file_path"],
            "media_type": thumb["media_type"],
            "content": None,
            "variant": variant,
        }
    # Fallback seguro: entrega original sem derrubar a requisição
    cover["variant"] = "original"
    return cover


def get_or_create_book_cover(book_id: str, variant: str = "original") -> Dict[str, Any]:
    """
    Resolve a capa de um livro seguindo a hierarquia:
    1. Capa personalizada ('custom') válida no disco.
    2. Capa extraída/renderizada ('extracted') em cache cujo cover_source_hash coincide com file_hash atual
       (fast-path sem leitura integral em RAM nem descompressão zlib por requisição).
    3. Extração sob demanda a partir da primeira página do PDF/EPUB.
    4. Capa substituta editorial determinística em SVG ('fallback').

    Quando `variant` é `'card'` ou `'detail'`, entrega o thumbnail derivado correspondente
    em `<COVERS_DIR>/thumbs/` preservando integralmente a capa original.
    """
    # Primeiro valida se o livro existe, se a fonte está ativa e se o arquivo está acessível no disco
    pdf_path = resolve_book_path(book_id)

    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT b.id, b.title, b.author, b.file_hash, b.cover_type, b.cover_path, b.cover_source_hash,
                   (SELECT s.category FROM book_subjects bs JOIN subjects s ON bs.subject_id = s.id WHERE bs.book_id = b.id LIMIT 1) as primary_category
            FROM books b WHERE b.id = ?
            """,
            (book_id,),
        )
        row = cursor.fetchone()
        if not row:
            raise BookNotFoundError(f"Livro '{book_id}' não encontrado.")
        book = dict(row)

    cover_type = book.get("cover_type") or "none"
    cover_filename = Path(book["cover_path"]).name if book.get("cover_path") else None
    current_file_hash = book.get("file_hash") or ""
    primary_category = book.get("primary_category")
    covers_root = config.COVERS_DIR.resolve()

    # 1. Prioridade máxima: Capa personalizada definida pelo usuário/admin (fast-path)
    if cover_type == "custom" and cover_filename:
        custom_path = (config.COVERS_DIR / cover_filename).resolve()
        if (
            custom_path.is_relative_to(covers_root)
            and custom_path.is_file()
            and custom_path.stat().st_size >= MIN_COVER_SIZE_BYTES
        ):
            ext = custom_path.suffix.lower().lstrip(".")
            mime = "image/png" if ext == "png" else "image/webp" if ext == "webp" else "image/jpeg"
            return _apply_cover_variant(
                book_id,
                {
                    "type": "custom",
                    "file_path": custom_path,
                    "media_type": mime,
                    "content": None,
                },
                variant,
            )

    # 2. Capa extraída em cache (fast-path: validação visual já ocorreu na extração/cache,
    #    eliminando read_bytes() + zlib.decompress() em toda requisição GET)
    if (
        cover_type == "extracted"
        and cover_filename
        and (not book.get("cover_source_hash") or book.get("cover_source_hash") == current_file_hash)
    ):
        cached_path = (config.COVERS_DIR / cover_filename).resolve()
        if (
            cached_path.is_relative_to(covers_root)
            and cached_path.is_file()
            and cached_path.stat().st_size >= MIN_COVER_SIZE_BYTES
        ):
            ext = cached_path.suffix.lower().lstrip(".")
            mime = "image/png" if ext == "png" else "image/webp" if ext == "webp" else "image/jpeg"
            return _apply_cover_variant(
                book_id,
                {
                    "type": "extracted",
                    "file_path": cached_path,
                    "media_type": mime,
                    "content": None,
                },
                variant,
            )

    # Se já foi avaliado para este mesmo file_hash e resultou em fallback, evita reabrir o PDF a cada requisição
    if cover_type == "fallback" and book.get("cover_source_hash") == current_file_hash:
        svg_str = generate_editorial_svg_cover(book_id, book["title"], book.get("author"), category=primary_category)
        return {
            "type": "fallback",
            "file_path": None,
            "media_type": "image/svg+xml",
            "content": svg_str.encode("utf-8"),
            "variant": "fallback",
        }

    # 3. Tenta extrair imagem real de capa (PDF ou EPUB) sob demanda
    config.COVERS_DIR.mkdir(parents=True, exist_ok=True)
    if pdf_path.suffix.lower() == ".epub":
        from epub_service import extract_epub_cover_bytes
        extracted = extract_epub_cover_bytes(pdf_path)
    else:
        extracted = _extract_cover_from_pdf_file(pdf_path)
    now_iso = datetime.now().isoformat()

    if extracted is not None:
        img_bytes, ext, mime = extracted
        if is_extracted_cover_visually_valid(img_bytes):
            target_filename = f"{book_id}_extracted.{ext}"
            target_path = config.COVERS_DIR / target_filename
            _remove_cached_files_for_book(book_id, prefix_filter="extracted")
            invalidate_book_thumbnails(book_id)
            target_path.write_bytes(img_bytes)
            pregenerate_book_thumbnails(book_id, target_path)

            with get_db() as conn:
                conn.execute(
                    """
                    UPDATE books
                    SET cover_type = 'extracted', cover_path = ?, cover_source_hash = ?, cover_updated_at = ?
                    WHERE id = ?
                    """,
                    (target_filename, current_file_hash, now_iso, book_id),
                )

            return _apply_cover_variant(
                book_id,
                {
                    "type": "extracted",
                    "file_path": target_path,
                    "media_type": mime,
                    "content": None,
                },
                variant,
            )

    # 4. Nenhuma imagem de capa identificável no PDF -> registra estado 'fallback' para o hash atual
    with get_db() as conn:
        conn.execute(
            """
            UPDATE books
            SET cover_type = 'fallback', cover_path = NULL, cover_source_hash = ?, cover_updated_at = ?
            WHERE id = ? AND cover_type != 'custom'
            """,
            (current_file_hash, now_iso, book_id),
        )

    svg_str = generate_editorial_svg_cover(book_id, book["title"], book.get("author"), category=primary_category)
    return {
        "type": "fallback",
        "file_path": None,
        "media_type": "image/svg+xml",
        "content": svg_str.encode("utf-8"),
    }


def save_custom_cover(book_id: str, raw_image_bytes: bytes) -> Dict[str, Any]:
    """
    Valida e armazena uma capa personalizada para o livro indicado.
    Substitui capas personalizadas anteriores sem tocar no arquivo PDF original.
    """
    # Garante que o livro existe e está acessível
    resolve_book_path(book_id)

    ext, mime, width, height = validate_cover_image(raw_image_bytes)
    config.COVERS_DIR.mkdir(parents=True, exist_ok=True)

    # Remove capa personalizada anterior e invalida thumbnails derivados
    _remove_cached_files_for_book(book_id, prefix_filter="custom")
    invalidate_book_thumbnails(book_id)

    target_filename = f"{book_id}_custom.{ext}"
    target_path = config.COVERS_DIR / target_filename
    target_path.write_bytes(raw_image_bytes)
    pregenerate_book_thumbnails(book_id, target_path)

    now_iso = datetime.now().isoformat()
    with get_db() as conn:
        conn.execute(
            """
            UPDATE books
            SET cover_type = 'custom', cover_path = ?, cover_updated_at = ?
            WHERE id = ?
            """,
            (target_filename, now_iso, book_id),
        )

    return {
        "book_id": book_id,
        "cover_type": "custom",
        "mime_type": mime,
        "width": width,
        "height": height,
        "cover_url": f"/api/books/{book_id}/cover?v={int(datetime.now().timestamp())}",
    }


def save_rendered_cover_cache(book_id: str, raw_image_bytes: bytes) -> Dict[str, Any]:
    """
    Armazena em cache a miniatura da 1ª página renderizada pelo cliente (PDF.js),
    desde que o livro ainda não possua uma capa personalizada ('custom').
    """
    resolve_book_path(book_id)
    ext, mime, width, height = validate_cover_image(raw_image_bytes)
    config.COVERS_DIR.mkdir(parents=True, exist_ok=True)

    with get_db() as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT cover_type, file_hash FROM books WHERE id = ?", (book_id,))
        row = cursor.fetchone()
        if not row:
            raise BookNotFoundError(f"Livro '{book_id}' não encontrado.")
        if row["cover_type"] == "custom":
            return {"book_id": book_id, "cover_type": "custom", "cached": False}
        file_hash = row["file_hash"] or ""

    _remove_cached_files_for_book(book_id, prefix_filter="extracted")
    invalidate_book_thumbnails(book_id)
    target_filename = f"{book_id}_extracted.{ext}"
    target_path = config.COVERS_DIR / target_filename
    target_path.write_bytes(raw_image_bytes)
    pregenerate_book_thumbnails(book_id, target_path)

    now_iso = datetime.now().isoformat()
    with get_db() as conn:
        conn.execute(
            """
            UPDATE books
            SET cover_type = 'extracted', cover_path = ?, cover_source_hash = ?, cover_updated_at = ?
            WHERE id = ? AND cover_type != 'custom'
            """,
            (target_filename, file_hash, now_iso, book_id),
        )

    return {
        "book_id": book_id,
        "cover_type": "extracted",
        "mime_type": mime,
        "width": width,
        "height": height,
        "cached": True,
    }


def delete_custom_cover(book_id: str) -> Dict[str, Any]:
    """
    Remove a capa personalizada de um livro e restaura a detecção automática
    (capa extraída do PDF ou capa editorial substituta).
    """
    resolve_book_path(book_id)
    _remove_cached_files_for_book(book_id, prefix_filter="custom")
    invalidate_book_thumbnails(book_id)

    now_iso = datetime.now().isoformat()
    with get_db() as conn:
        conn.execute(
            """
            UPDATE books
            SET cover_type = 'none', cover_path = NULL, cover_source_hash = NULL, cover_updated_at = ?
            WHERE id = ?
            """,
            (now_iso, book_id),
        )

    # Resolve imediatamente o novo estado (extraído ou fallback)
    resolved = get_or_create_book_cover(book_id)
    return {
        "book_id": book_id,
        "cover_type": resolved["type"],
        "cover_url": f"/api/books/{book_id}/cover?v={int(datetime.now().timestamp())}",
    }


def extract_uploaded_image_from_request(body: bytes, content_type: str) -> bytes:
    """
    Extrai os bytes da imagem tanto de uma requisição multipart/form-data
    quanto de um envio binário direto (image/png, image/jpeg, image/webp),
    sem depender de pacotes externos como python-multipart.
    """
    if len(body) > MAX_COVER_SIZE_BYTES + 65536:
        raise CoverTooLargeError(
            f"O corpo da requisição excede o limite máximo de {MAX_COVER_SIZE_BYTES // (1024 * 1024)} MB."
        )

    ct_lower = (content_type or "").lower()
    if "multipart/form-data" in ct_lower:
        raw_headers = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8")
        msg = BytesParser(policy=default_email_policy).parsebytes(raw_headers + body)
        if msg.is_multipart():
            for part in msg.iter_parts():
                payload = part.get_payload(decode=True)
                if payload:
                    return payload
        raise CoverValidationError("Nenhum arquivo encontrado no envio multipart/form-data.")

    return body


# ==============================================================================
# FASE 13.8.4 — CENTRAL DE GERENCIAMENTO DE CAPAS, EPUB, PÁGINA PDF E HISTÓRICO
# ==============================================================================

def _cover_backups_dir() -> Path:
    d = Path(config.COVERS_DIR) / "backups"
    d.mkdir(parents=True, exist_ok=True)
    return d


def snapshot_previous_cover(book_id: str, admin_user_id: Optional[int] = None) -> Optional[str]:
    """Salva snapshot da capa atual antes de substituição para permitir restauração segura."""
    import shutil
    import uuid

    with get_db() as conn:
        row = conn.execute("SELECT cover_type FROM books WHERE id = ?;", (book_id,)).fetchone()
        if not row:
            return None
        prev_type = (row["cover_type"] or "none").strip() or "none"

        backup_name = None
        covers_dir = Path(config.COVERS_DIR)
        for prefix in ("custom_", "extracted_", "rendered_"):
            matches = sorted(covers_dir.glob(f"{prefix}{book_id}.*"))
            if matches:
                src = matches[0]
                hist_id = str(uuid.uuid4())
                backup_name = f"{hist_id}{src.suffix.lower()}"
                shutil.copy2(src, _cover_backups_dir() / backup_name)
                conn.execute(
                    """
                    INSERT INTO cover_history (id, book_id, previous_cover_type, backup_filename, admin_user_id)
                    VALUES (?, ?, ?, ?, ?);
                    """,
                    (hist_id, book_id, prev_type, backup_name, admin_user_id),
                )
                return hist_id

        hist_id = str(uuid.uuid4())
        conn.execute(
            """
            INSERT INTO cover_history (id, book_id, previous_cover_type, backup_filename, admin_user_id)
            VALUES (?, ?, ?, NULL, ?);
            """,
            (hist_id, book_id, prev_type, admin_user_id),
        )
        return hist_id


def save_custom_cover_with_history(
    book_id: str,
    raw_image_bytes: bytes,
    admin_user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """Salva capa personalizada preservando snapshot da capa anterior."""
    snapshot_previous_cover(book_id, admin_user_id=admin_user_id)
    res = save_custom_cover(book_id, raw_image_bytes)
    _regenerate_variants_for_book(book_id)
    return res


def restore_previous_cover(book_id: str, admin_user_id: Optional[int] = None) -> Dict[str, Any]:
    """Restaura a capa imediatamente anterior registrada em cover_history sem alterar o livro original."""
    import shutil

    with get_db() as conn:
        row = conn.execute(
            """
            SELECT id, previous_cover_type, backup_filename
            FROM cover_history
            WHERE book_id = ?
            ORDER BY created_at DESC, rowid DESC
            LIMIT 1;
            """,
            (book_id,),
        ).fetchone()
        if not row:
            raise CoverValidationError("Não há capa anterior registrada para restaurar.")

        prev_type = row["previous_cover_type"] or "none"
        backup_name = row["backup_filename"]

        _remove_cached_files_for_book(book_id)
        if backup_name:
            src = _cover_backups_dir() / backup_name
            if src.exists():
                prefix = "custom_" if prev_type == "custom" else ("extracted_" if prev_type == "extracted" else "rendered_")
                dst = Path(config.COVERS_DIR) / f"{prefix}{book_id}{src.suffix.lower()}"
                shutil.copy2(src, dst)
        conn.execute("UPDATE books SET cover_type = ? WHERE id = ?;", (prev_type, book_id))
        conn.execute("DELETE FROM cover_history WHERE id = ?;", (row["id"],))

    _regenerate_variants_for_book(book_id)
    return {"status": "restored", "book_id": book_id, "cover_type": prev_type}


def extract_epub_cover_bytes(epub_path: Path) -> Optional[bytes]:
    """Extrai a imagem de capa incorporada a um arquivo EPUB com proteção contra ZIP bomb."""
    import zipfile
    import xml.etree.ElementTree as ET

    if not epub_path.exists():
        return None

    with zipfile.ZipFile(epub_path, "r") as zf:
        infos = zf.infolist()
        if len(infos) > 2000:
            raise CoverValidationError("EPUB excede limite seguro de entradas internas.")

        # 1. Localiza o OPF via META-INF/container.xml
        opf_path = None
        if "META-INF/container.xml" in zf.namelist():
            cdata = zf.read("META-INF/container.xml")[:256 * 1024]
            try:
                root = ET.fromstring(cdata)
                for el in root.iter():
                    if el.tag.endswith("rootfile") and el.attrib.get("full-path"):
                        opf_path = el.attrib["full-path"]
                        break
            except ET.ParseError:
                pass

        candidates: list[str] = []
        if opf_path and opf_path in zf.namelist():
            opf_dir = str(Path(opf_path).parent)
            if opf_dir == ".":
                opf_dir = ""
            opf_data = zf.read(opf_path)[:1024 * 1024]
            try:
                oroot = ET.fromstring(opf_data)
                cover_id = None
                for el in oroot.iter():
                    if el.tag.endswith("meta") and el.attrib.get("name") == "cover":
                        cover_id = el.attrib.get("content")
                        break
                for el in oroot.iter():
                    if el.tag.endswith("item"):
                        props = (el.attrib.get("properties") or "").split()
                        iid = el.attrib.get("id") or ""
                        href = el.attrib.get("href") or ""
                        mtype = (el.attrib.get("media-type") or "").lower()
                        if mtype.startswith("image/") and (
                            "cover-image" in props or (cover_id and iid == cover_id) or "cover" in iid.lower()
                        ):
                            full = f"{opf_dir}/{href}".lstrip("/") if opf_dir else href
                            candidates.append(full)
            except ET.ParseError:
                pass

        # 2. Fallback por nome de arquivo de imagem contendo "cover" ou "capa"
        for info in infos:
            lname = info.filename.lower()
            if lname.endswith((".jpg", ".jpeg", ".png", ".webp")) and ("cover" in lname or "capa" in lname):
                if info.filename not in candidates:
                    candidates.append(info.filename)

        for cand in candidates:
            try:
                info = zf.getinfo(cand)
            except KeyError:
                continue
            if info.file_size <= 0 or info.file_size > MAX_COVER_SIZE_BYTES:
                continue
            data = zf.read(info)
            validate_cover_image(data)
            return data
    return None


def apply_epub_embedded_cover(book_id: str, admin_user_id: Optional[int] = None) -> Dict[str, Any]:
    """Extrai e aplica a capa incorporada do EPUB preservando o original e o histórico."""
    import library

    with get_db() as conn:
        row = conn.execute("SELECT id, format FROM books WHERE id = ? AND is_missing = 0;", (book_id,)).fetchone()
        if not row:
            raise CoverValidationError("Livro não encontrado.")
        if (row["format"] or "").lower() != "epub":
            raise CoverValidationError("Extração de capa EPUB disponível apenas para livros EPUB.")

    try:
        epub_path, _, _ = library.resolve_book_file_for_user(book_id)
    except Exception:
        epub_path = None
    if not epub_path or not epub_path.exists():
        raise CoverValidationError("Arquivo EPUB indisponível no disco.")

    raw = extract_epub_cover_bytes(epub_path)
    if not raw:
        raise CoverValidationError("Nenhuma imagem de capa incorporada válida foi encontrada neste EPUB.")

    snapshot_previous_cover(book_id, admin_user_id=admin_user_id)
    res = save_custom_cover(book_id, raw)
    _regenerate_variants_for_book(book_id)
    return {**res, "origin": "epub_embedded"}


def extract_pdf_page_cover(book_id: str, page_number: int, admin_user_id: Optional[int] = None) -> Dict[str, Any]:
    """Extrai imagem de uma página específica do PDF (1..N) como capa, sem modificar o PDF original."""
    import shutil
    import subprocess
    import tempfile
    import library
    from pypdf import PdfReader

    if page_number < 1:
        raise CoverValidationError("Número de página inválido.")

    with get_db() as conn:
        row = conn.execute("SELECT id, format FROM books WHERE id = ? AND is_missing = 0;", (book_id,)).fetchone()
        if not row:
            raise CoverValidationError("Livro não encontrado.")
        if (row["format"] or "").lower() != "pdf":
            raise CoverValidationError("Seleção de página como capa disponível apenas para PDFs.")

    try:
        pdf_path, _, _ = library.resolve_book_file_for_user(book_id)
    except Exception:
        pdf_path = None
    if not pdf_path or not pdf_path.exists():
        raise CoverValidationError("Arquivo PDF indisponível no disco.")

    raw_bytes: Optional[bytes] = None
    # 1. Tenta pdftoppm se disponível no ambiente (renderização fiel de página inteira)
    if shutil.which("pdftoppm"):
        with tempfile.TemporaryDirectory(prefix="lectoria_pdfcov_") as td:
            out_prefix = str(Path(td) / "page")
            proc = subprocess.run(
                [
                    "pdftoppm",
                    "-png",
                    "-f",
                    str(page_number),
                    "-l",
                    str(page_number),
                    "-scale-to-x",
                    "720",
                    "-scale-to-y",
                    "-1",
                    "-singlefile",
                    str(pdf_path),
                    out_prefix,
                ],
                capture_output=True,
                timeout=20,
            )
            png_path = Path(f"{out_prefix}.png")
            if proc.returncode == 0 and png_path.exists():
                raw_bytes = png_path.read_bytes()

    # 2. Fallback leve em Python puro (pypdf): extrai maior imagem válida da página escolhida
    if not raw_bytes:
        reader = PdfReader(str(pdf_path))
        if page_number > len(reader.pages):
            raise CoverValidationError(f"Página {page_number} fora do intervalo (total: {len(reader.pages)}).")
        page = reader.pages[page_number - 1]
        best = None
        for img in getattr(page, "images", []):
            try:
                data = img.data
                validate_cover_image(data)
                if best is None or len(data) > len(best):
                    best = data
            except Exception:
                continue
        raw_bytes = best

    if not raw_bytes:
        raise CoverValidationError(
            f"Não foi possível extrair imagem de capa da página {page_number}. Faça upload manual de uma imagem."
        )

    snapshot_previous_cover(book_id, admin_user_id=admin_user_id)
    res = save_custom_cover(book_id, raw_bytes)
    _regenerate_variants_for_book(book_id)
    return {**res, "origin": f"pdf_page_{page_number}"}


def _regenerate_variants_for_book(book_id: str) -> None:
    """Remove derivados card/detail antigos e gera novamente a partir da capa atual."""
    covers_dir = Path(config.COVERS_DIR)
    for variant_prefix in ("card_", "detail_"):
        for p in covers_dir.glob(f"{variant_prefix}{book_id}.*"):
            try:
                p.unlink()
            except OSError:
                pass
    try:
        get_or_create_book_cover(book_id, variant="card")
        get_or_create_book_cover(book_id, variant="detail")
    except Exception:
        pass


def regenerate_cover_derivatives(book_id: Optional[str] = None) -> Dict[str, Any]:
    """Regenera derivados WebP (card/detail) sem modificar PDFs/EPUBs originais nem capas personalizadas."""
    if book_id:
        _regenerate_variants_for_book(book_id)
        return {"regenerated_count": 1, "book_id": book_id}

    covers_dir = Path(config.COVERS_DIR)
    removed = 0
    for variant_prefix in ("card_", "detail_"):
        for p in covers_dir.glob(f"{variant_prefix}*"):
            if p.is_file():
                try:
                    p.unlink()
                    removed += 1
                except OSError:
                    pass
    return {"regenerated_count": removed, "mode": "lazy_on_demand_after_purge"}


def list_covers_admin(
    filter_type: str = "all",
    q: str = "",
    limit: int = 48,
    offset: int = 0,
) -> Dict[str, Any]:
    """Lista livros e estado de capas para a central administrativa de capas (Subfase 13.8.4)."""
    limit = max(1, min(int(limit or 48), 200))
    offset = max(0, int(offset or 0))
    where = ["b.is_missing = 0"]
    params: list[Any] = []

    ft = (filter_type or "all").strip().lower()
    if ft == "missing":
        where.append("COALESCE(b.cover_type, 'none') IN ('', 'none', 'fallback')")
    elif ft in ("custom", "extracted", "external", "fallback"):
        where.append("COALESCE(b.cover_type, 'none') = ?")
        params.append(ft)

    if q and q.strip():
        like = f"%{q.strip()}%"
        where.append("(b.title LIKE ? OR COALESCE(b.author, '') LIKE ?)")
        params.extend([like, like])

    where_sql = " AND ".join(where)
    with get_db() as conn:
        total = int(conn.execute(f"SELECT COUNT(*) FROM books b WHERE {where_sql};", params).fetchone()[0] or 0)
        rows = conn.execute(
            f"""
            SELECT b.id, b.title, b.author, b.format, b.page_count,
                   COALESCE(b.cover_type, 'none') AS cover_type,
                   (SELECT COUNT(*) FROM cover_history ch WHERE ch.book_id = b.id) AS history_count
            FROM books b
            WHERE {where_sql}
            ORDER BY b.title COLLATE NOCASE ASC
            LIMIT ? OFFSET ?;
            """,
            params + [limit, offset],
        ).fetchall()

        counts_rows = conn.execute(
            """
            SELECT COALESCE(cover_type, 'none') AS ct, COUNT(*) AS c
            FROM books WHERE is_missing = 0 GROUP BY ct;
            """
        ).fetchall()
        counts = {r["ct"]: int(r["c"]) for r in counts_rows}

    items = [
        {
            **dict(r),
            "has_previous_backup": int(r["history_count"] or 0) > 0,
            "cover_url": f"/api/books/{r['id']}/cover?variant=card",
        }
        for r in rows
    ]
    return {"items": items, "total": total, "counts": counts, "limit": limit, "offset": offset}
