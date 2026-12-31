"""Extraction locale structurée depuis PDF (colonnes, tableaux, OCR), images, DOCX et TXT."""

from __future__ import annotations

import io
import re
import statistics
from pathlib import Path
from typing import Any

import pymupdf
from docx import Document

from backend.config import ALLOWED_EXTENSIONS, MAX_FILE_SIZE_BYTES
from backend.services.layout_parser import (
    SpatialBox,
    detect_borderless_tables,
    format_markdown_table,
    reconstruct_markdown,
    xy_cut_order,
)
from backend.services.ocr import extract_text_from_image_bytes
from backend.services.structure import parse_structured_blocks


class ExtractionError(Exception):
    """Erreur explicite lors de l'extraction d'un document."""


def _clean_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _decode_txt_bytes(raw: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _extract_docx(raw: bytes) -> tuple[str, dict[str, Any]]:
    try:
        doc = Document(io.BytesIO(raw))
    except Exception as exc:
        raise ExtractionError(
            f"Impossible de lire ce fichier DOCX (fichier corrompu ou format invalide) : {exc}"
        ) from exc

    blocks: list[str] = []
    list_buffer: list[str] = []
    body = doc.element.body
    para_map = {p._element: p for p in doc.paragraphs}
    table_map = {t._element: t for t in doc.tables}

    def flush_list():
        if list_buffer:
            blocks.append("\n".join(list_buffer))
            list_buffer.clear()

    num_counter = 1
    for child in body:
        if child in para_map:
            para = para_map[child]
            text = re.sub(r"\s+", " ", para.text or "").strip()
            if not text:
                continue

            style_name = ((para.style.name if para.style else "") or "").lower()
            pPr = para._element.pPr
            has_numPr = pPr is not None and pPr.numPr is not None

            runs = [r for r in para.runs if (r.text or "").strip()]
            all_bold = bool(runs) and all(bool(r.bold) for r in runs)

            if "heading 1" in style_name or "titre 1" in style_name or style_name == "title":
                flush_list()
                num_counter = 1
                blocks.append(f"# {text}")
            elif "heading 2" in style_name or "titre 2" in style_name or style_name == "subtitle":
                flush_list()
                num_counter = 1
                blocks.append(f"## {text}")
            elif "heading" in style_name or "titre" in style_name:
                flush_list()
                num_counter = 1
                blocks.append(f"### {text}")
            elif "list number" in style_name:
                list_buffer.append(f"{num_counter}. {text}")
                num_counter += 1
            elif "list" in style_name or has_numPr or re.match(r"^[•▪◦●\-–\*]\s+", text):
                cleaned_li = re.sub(r"^[•▪◦●\-–\*]\s+", "", text)
                list_buffer.append(f"- {cleaned_li}")
            elif (
                all_bold
                and len(text) <= 85
                and not text.endswith((".", ";", ","))
                and ":" not in text[:-1]
            ):
                flush_list()
                num_counter = 1
                blocks.append(f"### {text}")
            else:
                flush_list()
                num_counter = 1
                blocks.append(text)
        elif child in table_map:
            flush_list()
            num_counter = 1
            table = table_map[child]
            rows_matrix: list[list[str]] = []
            for row in table.rows:
                # Dédupliquer les cellules fusionnées horizontalement tout en préservant l'alignement de colonnes
                cells: list[str] = []
                seen_tcs: set[int] = set()
                for c in row.cells:
                    tc_id = id(c._tc)
                    cell_txt = re.sub(r"\s+", " ", c.text or "").strip()
                    if tc_id in seen_tcs:
                        # Cellule fusionnée répétée -> laisser vide pour préserver le nombre de colonnes sans dupliquer le texte
                        cells.append("")
                    else:
                        seen_tcs.add(tc_id)
                        cells.append(cell_txt)
                if any(cells):
                    rows_matrix.append(cells)

            # Nettoyer les lignes de titre pleine largeur fusionnées si toutes les colonnes sauf 1 sont vides
            if len(rows_matrix) >= 2:
                normalized_rows: list[list[str]] = []
                for r_idx, r in enumerate(rows_matrix):
                    non_empty = [c for c in r if c]
                    if r_idx > 0 and len(non_empty) == 1 and len(r) >= 2 and not r[0] == "" and sum(1 for c in r[1:] if c) == 0:
                        # Sous-section fusionnée dans un tableau -> conserver proprement
                        normalized_rows.append(r)
                    else:
                        normalized_rows.append(r)
                rows_matrix = normalized_rows

            md_table = format_markdown_table(rows_matrix)
            if md_table:
                blocks.append(md_table)

    flush_list()
    text = _clean_text("\n\n".join(blocks))
    if not text:
        raise ExtractionError("Ce document DOCX ne contient aucun texte exploitable.")
    return text, {"pages": 1, "ocr_used": False, "ocr_engine": None}


def _extract_image(raw: bytes, ocr_engine: str = "auto") -> tuple[str, dict[str, Any]]:
    try:
        text, used_engine = extract_text_from_image_bytes(raw, engine=ocr_engine)  # type: ignore[arg-type]
    except Exception as exc:
        raise ExtractionError(
            f"Impossible de lire ou analyser cette image : {exc}"
        ) from exc

    cleaned = _clean_text(text)
    if not cleaned:
        raise ExtractionError(
            "Aucun texte lisible n'a été détecté sur cette image via l'OCR local."
        )
    return cleaned, {"pages": 1, "ocr_used": True, "ocr_engine": used_engine}


def _rect_intersection_ratio(inner: tuple[float, float, float, float], outer: tuple[float, float, float, float]) -> float:
    ix0 = max(inner[0], outer[0])
    iy0 = max(inner[1], outer[1])
    ix1 = min(inner[2], outer[2])
    iy1 = min(inner[3], outer[3])
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    inter_area = (ix1 - ix0) * (iy1 - iy0)
    inner_area = max(1e-6, (inner[2] - inner[0]) * (inner[3] - inner[1]))
    return inter_area / inner_area


def _is_bold_span(span: dict[str, Any]) -> bool:
    flags = int(span.get("flags") or 0)
    font_name = str(span.get("font") or "").lower()
    return bool(flags & 16) or any(
        kw in font_name for kw in ("bold", "black", "heavy", "semibold", "demi")
    )


def _normalize_pdf_table_rows(raw_rows: list[list[Any]]) -> list[list[str]]:
    """
    Nettoie une matrice issue de PyMuPDF `find_tables()` en gérant les cellules fusionnées (`None`)
    et en préservant l'association avec l'en-tête de ligne en colonne 0.
    """
    cleaned_rows: list[list[str]] = []
    for r_idx, row in enumerate(raw_rows):
        cleaned: list[str] = []
        for c_idx, cell in enumerate(row):
            if cell is None:
                # Si la colonne 0 d'une ligne de données est None (fusion verticale de catégorie),
                # propager le libellé de la ligne précédente pour garder l'association ligne <-> valeur.
                if r_idx >= 2 and c_idx == 0 and cleaned_rows:
                    other_has_data = any(
                        (other is not None and str(other).strip())
                        for other in row[1:]
                    )
                    if other_has_data and cleaned_rows[-1]:
                        cleaned.append(cleaned_rows[-1][0])
                        continue
                cleaned.append("")
            else:
                cleaned.append(re.sub(r"\s+", " ", str(cell)).strip())
        if any(cleaned):
            cleaned_rows.append(cleaned)
    return cleaned_rows


def _extract_native_page_elements(page: pymupdf.Page) -> tuple[list[SpatialBox], list[tuple[float, float, float, float]], int]:
    """
    Extrait les tableaux structurés (`find_tables`) et les lignes de texte hors tableaux
    avec leurs coordonnées, tailles de police et graisses.
    """
    table_boxes: list[SpatialBox] = []
    table_rects: list[tuple[float, float, float, float]] = []

    try:
        found = page.find_tables()
        for tab in found.tables:
            raw_rows = tab.extract() or []
            non_empty_rows = _normalize_pdf_table_rows(raw_rows)
            col_count = max((len(r) for r in non_empty_rows), default=0)
            if col_count >= 2 and len(non_empty_rows) >= 2:
                md_table = format_markdown_table(non_empty_rows)
                if md_table:
                    tb = tuple(float(v) for v in tab.bbox)
                    table_rects.append(tb)  # type: ignore[arg-type]
                    table_boxes.append(
                        SpatialBox(
                            x0=tb[0],
                            y0=tb[1],
                            x1=tb[2],
                            y1=tb[3],
                            text=md_table,
                            font_size=11.0,
                            kind="table",
                            table_rows=non_empty_rows,
                        )
                    )
    except Exception:
        pass

    line_boxes: list[SpatialBox] = []
    alnum_total = 0

    text_dict = page.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)
    for block in text_dict.get("blocks", []):
        if block.get("type", 0) != 0:
            continue
        for line in block.get("lines", []):
            spans = [s for s in line.get("spans", []) if str(s.get("text") or "").strip()]
            if not spans:
                continue

            lb = tuple(float(v) for v in line["bbox"])
            if any(_rect_intersection_ratio(lb, tr) >= 0.55 for tr in table_rects):
                line_txt = "".join(str(s.get("text") or "") for s in spans)
                alnum_total += len(re.findall(r"[A-Za-zÀ-ÿ0-9]", line_txt))
                continue

            spans_sorted = sorted(spans, key=lambda s: float(s["bbox"][0]))
            span_groups: list[list[dict[str, Any]]] = [[spans_sorted[0]]]
            for sp in spans_sorted[1:]:
                prev_sp = span_groups[-1][-1]
                h_gap = float(sp["bbox"][0]) - float(prev_sp["bbox"][2])
                sp_h = max(6.0, float(sp["size"] or 11.0))
                if h_gap >= max(16.0, sp_h * 1.8):
                    span_groups.append([sp])
                else:
                    span_groups[-1].append(sp)

            for grp in span_groups:
                txt = "".join(str(s.get("text") or "") for s in grp)
                txt_norm = re.sub(r"\s+", " ", txt).strip()
                if not txt_norm:
                    continue
                alnum_total += len(re.findall(r"[A-Za-zÀ-ÿ0-9]", txt_norm))
                x0 = min(float(s["bbox"][0]) for s in grp)
                y0 = min(float(s["bbox"][1]) for s in grp)
                x1 = max(float(s["bbox"][2]) for s in grp)
                y1 = max(float(s["bbox"][3]) for s in grp)

                weighted = []
                bold_chars = 0
                total_chars = 0
                for s in grp:
                    stxt = str(s.get("text") or "").strip()
                    slen = max(1, len(stxt))
                    weighted.extend([float(s.get("size") or 11.0)] * min(slen, 25))
                    total_chars += slen
                    if _is_bold_span(s):
                        bold_chars += slen

                f_size = statistics.median(weighted) if weighted else 11.0
                is_bold = bold_chars >= max(1, int(total_chars * 0.7))

                line_boxes.append(
                    SpatialBox(
                        x0=x0,
                        y0=y0,
                        x1=x1,
                        y1=y1,
                        text=txt_norm,
                        font_size=f_size,
                        is_bold=is_bold,
                        kind="line",
                    )
                )

    return [*table_boxes, *line_boxes], table_rects, alnum_total


def _strip_running_headers_footers(
    pages_boxes: list[tuple[list[SpatialBox], float, float]],
) -> None:
    """Supprime les en-têtes/pieds de page répétitifs et numéros de page isolés sur multi-pages."""
    if len(pages_boxes) < 2:
        return

    margin_counts: dict[str, int] = {}
    for boxes, _pw, ph in pages_boxes:
        seen_on_page: set[str] = set()
        for b in boxes:
            if b.kind != "line":
                continue
            in_margin = b.y0 <= ph * 0.09 or b.y1 >= ph * 0.91
            norm = re.sub(r"\d+", "#", b.text.strip().lower())
            if in_margin and len(b.text) <= 90 and norm not in seen_on_page:
                seen_on_page.add(norm)
                margin_counts[norm] = margin_counts.get(norm, 0) + 1

    page_num_re = re.compile(r"^(?:page\s*)?\d{1,4}(?:\s*/\s*\d{1,4})?$", re.IGNORECASE)
    min_repeats = 2 if len(pages_boxes) <= 4 else max(3, len(pages_boxes) // 2)

    for idx in range(len(pages_boxes)):
        boxes, pw, ph = pages_boxes[idx]
        filtered: list[SpatialBox] = []
        for b in boxes:
            if b.kind == "line":
                in_margin = b.y0 <= ph * 0.09 or b.y1 >= ph * 0.91
                if in_margin:
                    txt = b.text.strip()
                    norm = re.sub(r"\d+", "#", txt.lower())
                    if page_num_re.match(txt) or margin_counts.get(norm, 0) >= min_repeats:
                        continue
            filtered.append(b)
        pages_boxes[idx] = (filtered, pw, ph)


def _extract_pdf(raw: bytes, ocr_engine: str = "auto") -> tuple[str, dict[str, Any]]:
    try:
        doc = pymupdf.open(stream=raw, filetype="pdf")
    except Exception as exc:
        raise ExtractionError(
            f"Impossible d'ouvrir ce PDF (fichier invalide ou endommagé) : {exc}"
        ) from exc

    try:
        if doc.needs_pass:
            raise ExtractionError(
                "Ce PDF est protégé par mot de passe et ne peut pas être lu."
            )
        if len(doc) == 0:
            raise ExtractionError("Ce fichier PDF est vide (0 page).")

        pages_native: list[tuple[list[SpatialBox], float, float]] = []
        pages_ocr_md: dict[int, str] = {}
        ocr_pages = 0
        used_engines: set[str] = set()
        all_font_sizes: list[float] = []

        for page_idx in range(len(doc)):
            page = doc[page_idx]
            pw = float(page.rect.width or 595.0)
            ph = float(page.rect.height or 842.0)

            boxes, _table_rects, alnum_count = _extract_native_page_elements(page)

            if alnum_count < 35:
                pix = page.get_pixmap(matrix=pymupdf.Matrix(2.3, 2.3), alpha=False)
                png_bytes = pix.tobytes("png")
                try:
                    ocr_md, used_engine = extract_text_from_image_bytes(
                        png_bytes,
                        engine=ocr_engine,  # type: ignore[arg-type]
                    )
                    ocr_md = _clean_text(ocr_md)
                    if len(ocr_md) > alnum_count:
                        pages_ocr_md[page_idx] = ocr_md
                        ocr_pages += 1
                        used_engines.add(used_engine)
                        pages_native.append(([], pw, ph))
                        continue
                except Exception:
                    pass
            else:
                try:
                    page_area = max(1.0, pw * ph)
                    img_infos = page.get_image_info(xrefs=False)
                    for info in img_infos:
                        ib = tuple(float(v) for v in info.get("bbox", (0, 0, 0, 0)))
                        area_ratio = ((ib[2] - ib[0]) * (ib[3] - ib[1])) / page_area
                        if area_ratio >= 0.24:
                            inside_chars = sum(
                                len(b.text)
                                for b in boxes
                                if _rect_intersection_ratio((b.x0, b.y0, b.x1, b.y1), ib) >= 0.5  # type: ignore[arg-type]
                            )
                            if inside_chars < 20:
                                clip = pymupdf.Rect(ib)
                                pix = page.get_pixmap(matrix=pymupdf.Matrix(2.2, 2.2), clip=clip, alpha=False)
                                ocr_md, used_engine = extract_text_from_image_bytes(
                                    pix.tobytes("png"),
                                    engine=ocr_engine,  # type: ignore[arg-type]
                                )
                                ocr_md = _clean_text(ocr_md)
                                if len(ocr_md) >= 12:
                                    ocr_pages += 1
                                    used_engines.add(used_engine)
                                    boxes.append(
                                        SpatialBox(
                                            x0=ib[0],
                                            y0=ib[1],
                                            x1=ib[2],
                                            y1=ib[3],
                                            text=ocr_md,
                                            font_size=11.0,
                                            kind="table",
                                        )
                                    )
                except Exception:
                    pass

            for b in boxes:
                if b.kind == "line":
                    w = max(1, min(12, len(b.text) // 5))
                    all_font_sizes.extend([b.font_size] * w)
            pages_native.append((boxes, pw, ph))

        _strip_running_headers_footers(pages_native)
        body_size = statistics.median(all_font_sizes) if all_font_sizes else 11.0

        page_texts: list[str] = []
        for page_idx in range(len(doc)):
            if page_idx in pages_ocr_md:
                page_md = pages_ocr_md[page_idx]
            else:
                boxes, pw, ph = pages_native[page_idx]
                if not boxes:
                    continue
                with_tables = detect_borderless_tables(boxes, page_width=pw)
                ordered = xy_cut_order(with_tables, page_width=pw, page_height=ph)
                page_md = reconstruct_markdown(ordered, body_size=body_size)

            page_md = _clean_text(page_md)
            if page_md:
                if len(doc) > 1:
                    page_texts.append(f"[Page {page_idx + 1}]\n{page_md}")
                else:
                    page_texts.append(page_md)

        full_text = _clean_text("\n\n".join(page_texts))
        if not full_text:
            raise ExtractionError(
                "Aucun texte extractible ou détectable par OCR dans ce PDF."
            )

        return full_text, {
            "pages": len(doc),
            "ocr_used": ocr_pages > 0,
            "ocr_pages": ocr_pages,
            "ocr_engine": ", ".join(sorted(used_engines)) if used_engines else None,
        }
    finally:
        doc.close()


def extract_file(
    filename: str,
    raw_bytes: bytes,
    ocr_engine: str = "auto",
) -> dict[str, Any]:
    """Extrait le contenu structuré d'un fichier supporté et retourne ses métadonnées."""
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ExtractionError(
            f"Format non supporté ({ext or 'inconnu'}). Formats acceptés : PDF, JPG, PNG, WEBP, TXT, DOCX."
        )
    if not raw_bytes:
        raise ExtractionError("Le fichier est vide (0 octet).")
    if len(raw_bytes) > MAX_FILE_SIZE_BYTES:
        raise ExtractionError(
            "Le fichier dépasse la taille maximale autorisée (50 Mo)."
        )

    if ext == ".txt":
        text = _clean_text(_decode_txt_bytes(raw_bytes))
        if not text:
            raise ExtractionError("Ce fichier texte est vide.")
        meta = {"pages": 1, "ocr_used": False, "ocr_engine": None}
    elif ext == ".docx":
        text, meta = _extract_docx(raw_bytes)
    elif ext in {".jpg", ".jpeg", ".png", ".webp"}:
        text, meta = _extract_image(raw_bytes, ocr_engine=ocr_engine)
    elif ext == ".pdf":
        text, meta = _extract_pdf(raw_bytes, ocr_engine=ocr_engine)
    else:
        raise ExtractionError(f"Format non géré : {ext}")

    blocks, structure_summary = parse_structured_blocks(text)
    words = len(re.findall(r"\S+", text))
    return {
        "filename": filename,
        "file_type": ext.lstrip("."),
        "text": text,
        "structure": blocks,
        "structure_summary": structure_summary,
        "char_count": len(text),
        "word_count": words,
        **meta,
    }
