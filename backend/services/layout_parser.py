"""Reconstruction spatiale de mise en page (colonnes, tableaux, titres, listes, paragraphes)."""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass


@dataclass
class SpatialBox:
    x0: float
    y0: float
    x1: float
    y1: float
    text: str = ""
    font_size: float = 11.0
    is_bold: bool = False
    kind: str = "line"  # "line" | "table" | "raw"
    table_rows: list[list[str]] | None = None

    @property
    def width(self) -> float:
        return max(0.0, self.x1 - self.x0)

    @property
    def height(self) -> float:
        return max(0.0, self.y1 - self.y0)

    @property
    def yc(self) -> float:
        return (self.y0 + self.y1) / 2.0


_BULLET_RE = re.compile(r"^[•▪◦●○■□▸▹➢➣➤►\-–—\*]\s+(.+)$")
_ORDERED_LIST_RE = re.compile(r"^(\d{1,3}|[a-zA-Z])[.)]\s+(.+)$")
_HEADING_PREFIX_RE = re.compile(
    r"^(?:chapitre|partie|section|module|thème|theme|annexe|titre)\s+[0-9ivxlcdm]+(?:\s*[:.\-–—].*)?$",
    re.IGNORECASE,
)
_NUMBERED_HEADING_RE = re.compile(
    r"^(?:[IVX]{1,5}\.|[0-9]+(?:\.[0-9]+){0,3}\.?)\s+[A-ZÀÂÄÉÈÊËÏÎÔÖÙÛÜÇ].+$"
)
_CAPTION_RE = re.compile(
    r"^(?:figure|fig\.|tableau|tab\.|schéma|schema|légende|legende|source)\s*[0-9ivx]*\s*[:.\-]",
    re.IGNORECASE,
)


def format_markdown_table(rows: list[list[str]]) -> str:
    """Formate une matrice de cellules en tableau Markdown propre et fidèle."""
    if not rows:
        return ""

    cleaned_rows: list[list[str]] = []
    max_cols = 0
    for row in rows:
        cleaned = [
            re.sub(r"\s+", " ", (cell or "").replace("|", "/")).strip()
            for cell in row
        ]
        if any(cleaned):
            cleaned_rows.append(cleaned)
            max_cols = max(max_cols, len(cleaned))

    if max_cols < 2 or len(cleaned_rows) < 2:
        return "\n".join(" — ".join(c for c in r if c) for r in cleaned_rows)

    padded = [r + [""] * (max_cols - len(r)) for r in cleaned_rows]

    # Supprimer les colonnes entièrement vides (ex. colonnes d'espacement détectées par PyMuPDF)
    non_empty_col_indices = [
        c_idx
        for c_idx in range(max_cols)
        if any(row[c_idx].strip() for row in padded)
    ]
    if non_empty_col_indices:
        padded = [[row[c_idx] for c_idx in non_empty_col_indices] for row in padded]
        max_cols = len(non_empty_col_indices)

    if max_cols < 2 or len(padded) < 2:
        return "\n".join(" — ".join(c for c in r if c) for r in padded)

    header = padded[0]
    body = padded[1:]
    if sum(1 for c in header if c) <= 1 and len(body) >= 1 and sum(1 for c in body[0] if c) >= 2:
        header = body[0]
        body = body[1:]

    if not body:
        return "\n".join(" | ".join(c for c in r if c) for r in padded)

    header_line = "| " + " | ".join(h or f"Col {i+1}" for i, h in enumerate(header)) + " |"
    sep_line = "| " + " | ".join("---" for _ in header) + " |"
    body_lines = ["| " + " | ".join(cell for cell in row) + " |" for row in body]
    return "\n".join([header_line, sep_line, *body_lines])


def _cluster_x_columns(boxes: list[SpatialBox], min_gap: float) -> list[tuple[float, float]]:
    """Identifie les ancres horizontales (x0, x1) de colonnes à partir de fragments."""
    sorted_by_x = sorted(boxes, key=lambda b: b.x0)
    clusters: list[list[SpatialBox]] = []
    for box in sorted_by_x:
        placed = False
        for cl in clusters:
            cl_x0 = min(b.x0 for b in cl)
            cl_x1 = max(b.x1 for b in cl)
            if box.x0 <= cl_x1 + min_gap * 0.45 and abs(box.x0 - cl_x0) <= min_gap * 1.4:
                cl.append(box)
                placed = True
                break
            if max(box.x0, cl_x0) < min(box.x1, cl_x1):
                cl.append(box)
                placed = True
                break
        if not placed:
            clusters.append([box])

    anchors = [(min(b.x0 for b in cl), max(b.x1 for b in cl)) for cl in clusters]
    anchors.sort(key=lambda a: a[0])
    return anchors


def _looks_like_prose_two_columns(rows_cells: list[list[str]], col_count: int) -> bool:
    """Évite de confondre un texte à 2 colonnes de journal/cours avec un tableau 2 colonnes."""
    if col_count >= 3:
        return False
    if len(rows_cells) < 2:
        return True

    all_cells = [c for r in rows_cells for c in r if c]
    if not all_cells:
        return True

    avg_len = sum(len(c) for c in all_cells) / len(all_cells)
    col0_lens = [len(r[0]) for r in rows_cells if r[0]]
    col1_lens = [len(r[1]) for r in rows_cells if len(r) > 1 and r[1]]
    avg_c0 = sum(col0_lens) / max(len(col0_lens), 1)
    avg_c1 = sum(col1_lens) / max(len(col1_lens), 1)

    mid_sentence_wraps = 0
    for col_idx in (0, 1):
        col_vals = [r[col_idx] for r in rows_cells if len(r) > col_idx and r[col_idx]]
        for val in col_vals[:-1]:
            if len(val) >= 24 and val[-1] not in ".!?:;)" and not val.endswith("-"):
                mid_sentence_wraps += 1

    if avg_c0 > 30 and avg_c1 > 30 and mid_sentence_wraps >= max(2, len(rows_cells) // 2):
        return True
    if avg_len > 48 and mid_sentence_wraps >= 2:
        return True
    return False


def detect_borderless_tables(
    boxes: list[SpatialBox],
    page_width: float,
) -> list[SpatialBox]:
    """
    Regroupe les lignes horizontales alignées sur plusieurs colonnes tabulaires
    en SpatialBox(kind='table') (y compris cellules multi-lignes) sans toucher aux paragraphes 2 colonnes.
    """
    line_boxes = [b for b in boxes if b.kind == "line" and b.text.strip()]
    other_boxes = [b for b in boxes if b.kind != "line"]
    if len(line_boxes) < 4:
        return boxes

    heights = [b.height for b in line_boxes if b.height > 2]
    med_h = statistics.median(heights) if heights else 12.0
    y_tol = max(4.0, med_h * 0.55)
    min_cell_gap = max(16.0, page_width * 0.025)

    sorted_lines = sorted(line_boxes, key=lambda b: (b.yc, b.x0))
    y_rows: list[list[SpatialBox]] = []
    for box in sorted_lines:
        if y_rows and abs(box.yc - statistics.mean(b.yc for b in y_rows[-1])) <= y_tol:
            y_rows[-1].append(box)
        else:
            y_rows.append([box])

    for row in y_rows:
        row.sort(key=lambda b: b.x0)

    def is_multi_cell_row(row: list[SpatialBox]) -> bool:
        if len(row) < 2:
            return False
        gaps = [row[i + 1].x0 - row[i].x1 for i in range(len(row) - 1)]
        return any(g >= min_cell_gap for g in gaps)

    def row_aligns_as_cell_continuation(
        single_row: list[SpatialBox],
        anchors: list[tuple[float, float]],
        v_gap: float,
    ) -> bool:
        if len(single_row) != 1 or not anchors:
            return False
        b = single_row[0]
        if v_gap > med_h * 1.35 or b.width > page_width * 0.55:
            return False
        if _HEADING_PREFIX_RE.match(b.text.strip()) or _CAPTION_RE.match(b.text.strip()):
            return False
        for ax0, ax1 in anchors:
            if abs(b.x0 - ax0) <= max(16.0, min_cell_gap * 0.7) and b.x1 <= ax1 + page_width * 0.12:
                return True
        return False

    result_boxes: list[SpatialBox] = list(other_boxes)
    i = 0
    while i < len(y_rows):
        if not is_multi_cell_row(y_rows[i]):
            result_boxes.extend(y_rows[i])
            i += 1
            continue

        seed_anchors = _cluster_x_columns(y_rows[i], min_gap=min_cell_gap)
        row_groups: list[tuple[list[list[SpatialBox]], bool]] = [([y_rows[i]], False)]
        j = i + 1
        while j < len(y_rows):
            prev_y = max(b.y1 for b in y_rows[j - 1])
            curr_y = min(b.y0 for b in y_rows[j])
            v_gap = curr_y - prev_y
            if v_gap > med_h * 2.8:
                break
            if is_multi_cell_row(y_rows[j]):
                row_groups.append(([y_rows[j]], False))
                seed_anchors = _cluster_x_columns(
                    [b for g, _ in row_groups for r in g for b in r],
                    min_gap=min_cell_gap,
                )
                j += 1
            elif len(row_groups) >= 1 and row_aligns_as_cell_continuation(y_rows[j], seed_anchors, v_gap):
                # Continuation d'une cellule sur la ligne suivante du tableau
                row_groups[-1][0].append(y_rows[j])
                j += 1
            else:
                break

        multi_row_count = len(row_groups)
        flat_cells = [b for g, _ in row_groups for r in g for b in r]
        col_anchors = _cluster_x_columns(flat_cells, min_gap=min_cell_gap)

        is_valid_table = (
            len(col_anchors) >= 2
            and (multi_row_count >= 3 or (multi_row_count == 2 and len(col_anchors) >= 3))
        )
        if not is_valid_table and len(col_anchors) == 2 and multi_row_count == 2:
            # Accepter un petit tableau 2x2 si les valeurs sont courtes et bien tabulaires
            max_cell_len = max((len(b.text.strip()) for b in flat_cells), default=0)
            if max_cell_len <= 36:
                is_valid_table = True

        if is_valid_table:
            matrix: list[list[str]] = []
            for grp_rows, _ in row_groups:
                row_vals = [""] * len(col_anchors)
                for sub_r in grp_rows:
                    for cell in sub_r:
                        best_c = min(
                            range(len(col_anchors)),
                            key=lambda c_idx: abs(cell.x0 - col_anchors[c_idx][0]),
                        )
                        row_vals[best_c] = (
                            f"{row_vals[best_c]} {cell.text.strip()}".strip()
                            if row_vals[best_c]
                            else cell.text.strip()
                        )
                matrix.append(row_vals)

            if not _looks_like_prose_two_columns(matrix, len(col_anchors)):
                tx0 = min(b.x0 for b in flat_cells)
                ty0 = min(b.y0 for b in flat_cells)
                tx1 = max(b.x1 for b in flat_cells)
                ty1 = max(b.y1 for b in flat_cells)
                result_boxes.append(
                    SpatialBox(
                        x0=tx0,
                        y0=ty0,
                        x1=tx1,
                        y1=ty1,
                        text=format_markdown_table(matrix),
                        font_size=med_h,
                        kind="table",
                        table_rows=matrix,
                    )
                )
                i = j
                continue

        for r in y_rows[i:j]:
            result_boxes.extend(r)
        i = j

    return result_boxes


def _merge_intervals(intervals: list[tuple[float, float]], padding: float = 0.0) -> list[tuple[float, float]]:
    if not intervals:
        return []
    sorted_iv = sorted((a - padding, b + padding) for a, b in intervals)
    merged: list[list[float]] = [[sorted_iv[0][0], sorted_iv[0][1]]]
    for a, b in sorted_iv[1:]:
        if a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return [(a, b) for a, b in merged]


def xy_cut_order(
    boxes: list[SpatialBox],
    page_width: float,
    page_height: float,
    depth: int = 0,
) -> list[SpatialBox]:
    """
    Ordonne récursivement les éléments d'une page (titres pleine largeur, colonnes multiples,
    tableaux pleine largeur ou en colonne) selon l'ordre logique de lecture humaine.
    Priorise le découpage vertical en colonnes dès qu'une gouttière franche existe,
    et découpe sinon à la plus grande césure horizontale pour isoler les blocs pleine largeur.
    """
    if len(boxes) <= 1 or depth > 12:
        return sorted(boxes, key=lambda b: (round(b.y0, 1), round(b.x0, 1)))

    min_gutter = max(14.0, page_width * 0.022)
    x_intervals = _merge_intervals([(b.x0, b.x1) for b in boxes], padding=0.5)
    if len(x_intervals) > 1:
        best_gap = 0.0
        best_split_x = None
        for idx in range(len(x_intervals) - 1):
            gap = x_intervals[idx + 1][0] - x_intervals[idx][1]
            if gap >= min_gutter and gap > best_gap:
                split_x = (x_intervals[idx][1] + x_intervals[idx + 1][0]) / 2.0
                left_side = [b for b in boxes if (b.x0 + b.x1) / 2.0 < split_x]
                right_side = [b for b in boxes if (b.x0 + b.x1) / 2.0 >= split_x]
                if left_side and right_side:
                    best_gap = gap
                    best_split_x = split_x

        if best_split_x is not None:
            left_boxes = [b for b in boxes if (b.x0 + b.x1) / 2.0 < best_split_x]
            right_boxes = [b for b in boxes if (b.x0 + b.x1) / 2.0 >= best_split_x]
            return (
                xy_cut_order(left_boxes, page_width, page_height, depth + 1)
                + xy_cut_order(right_boxes, page_width, page_height, depth + 1)
            )

    y_intervals = _merge_intervals([(b.y0, b.y1) for b in boxes], padding=0.5)
    if len(y_intervals) > 1:
        best_y_gap = 0.0
        best_split_y = None
        for idx in range(len(y_intervals) - 1):
            gap = y_intervals[idx + 1][0] - y_intervals[idx][1]
            if gap >= 3.0 and gap > best_y_gap:
                best_y_gap = gap
                best_split_y = (y_intervals[idx][1] + y_intervals[idx + 1][0]) / 2.0

        if best_split_y is not None:
            top_boxes = [b for b in boxes if b.yc < best_split_y]
            bottom_boxes = [b for b in boxes if b.yc >= best_split_y]
            if top_boxes and bottom_boxes:
                return (
                    xy_cut_order(top_boxes, page_width, page_height, depth + 1)
                    + xy_cut_order(bottom_boxes, page_width, page_height, depth + 1)
                )

    return sorted(boxes, key=lambda b: (round(b.y0, 1), round(b.x0, 1)))


def _join_line_text(prev_text: str, next_text: str) -> str:
    prev = prev_text.rstrip()
    nxt = next_text.lstrip()
    if not prev:
        return nxt
    if not nxt:
        return prev
    if (
        len(prev) >= 3
        and prev.endswith("-")
        and not prev.endswith(" -")
        and prev[-2].isalpha()
        and nxt[0].isalpha()
        and nxt[0].islower()
    ):
        return prev[:-1] + nxt
    return prev + " " + nxt


def _classify_heading_level(
    box: SpatialBox,
    body_size: float,
    v_gap_above: float,
) -> int:
    """Retourne 1, 2, 3 pour un titre détecté, ou 0 pour du texte normal."""
    text = box.text.strip()
    if not text or len(text) > 120:
        return 0
    if _BULLET_RE.match(text) or _ORDERED_LIST_RE.match(text):
        if box.font_size < body_size * 1.18 and not (box.is_bold and len(text) <= 70 and text[-1] not in ".;,"):
            return 0
    if _CAPTION_RE.match(text):
        return 0

    ratio = box.font_size / max(body_size, 1.0)
    ends_like_sentence = text.endswith((".", ";", ",")) and not _HEADING_PREFIX_RE.match(text)

    if ratio >= 1.42 and len(text) <= 110:
        return 1
    if ratio >= 1.18 and len(text) <= 105 and not ends_like_sentence:
        return 2
    if _HEADING_PREFIX_RE.match(text) and len(text) <= 95:
        return 2 if ratio >= 1.05 or box.is_bold else 3
    if (
        box.is_bold
        and len(text) <= 85
        and not ends_like_sentence
        and ":" not in text[:-1]
        and v_gap_above >= box.height * 0.4
    ):
        return 3
    if (
        _NUMBERED_HEADING_RE.match(text)
        and len(text) <= 85
        and not ends_like_sentence
        and (box.is_bold or ratio >= 1.08)
    ):
        return 3
    return 0


def reconstruct_markdown(
    ordered_boxes: list[SpatialBox],
    body_size: float,
) -> str:
    """Transforme une séquence ordonnée de boîtes spatiales en Markdown structuré."""
    if not ordered_boxes:
        return ""

    merged_lines: list[SpatialBox] = []
    for box in ordered_boxes:
        if box.kind != "line":
            merged_lines.append(box)
            continue
        text = re.sub(r"\s+", " ", box.text).strip()
        if not text:
            continue
        box = SpatialBox(
            x0=box.x0,
            y0=box.y0,
            x1=box.x1,
            y1=box.y1,
            text=text,
            font_size=box.font_size,
            is_bold=box.is_bold,
            kind="line",
        )
        if merged_lines and merged_lines[-1].kind == "line":
            prev = merged_lines[-1]
            same_y = abs(box.yc - prev.yc) <= max(3.5, min(prev.height, box.height) * 0.5)
            h_gap = box.x0 - prev.x1
            if same_y and -5.0 <= h_gap <= max(24.0, body_size * 2.2):
                prev.text = f"{prev.text} {box.text}".strip()
                prev.x1 = max(prev.x1, box.x1)
                prev.y0 = min(prev.y0, box.y0)
                prev.y1 = max(prev.y1, box.y1)
                prev.font_size = max(prev.font_size, box.font_size)
                prev.is_bold = prev.is_bold and box.is_bold
                continue
        merged_lines.append(box)

    heights = [b.height for b in merged_lines if b.kind == "line" and b.height > 2]
    med_line_h = statistics.median(heights) if heights else max(12.0, body_size * 1.2)

    blocks: list[str] = []
    current_para = ""
    current_para_box: SpatialBox | None = None
    list_buffer: list[str] = []
    in_list = False

    def flush_para():
        nonlocal current_para, current_para_box
        if current_para.strip():
            blocks.append(current_para.strip())
        current_para = ""
        current_para_box = None

    def flush_list():
        nonlocal list_buffer, in_list
        if list_buffer:
            blocks.append("\n".join(list_buffer))
        list_buffer = []
        in_list = False

    prev_box: SpatialBox | None = None

    for box in merged_lines:
        if box.kind == "table":
            flush_para()
            flush_list()
            if box.text.strip():
                blocks.append(box.text.strip())
            prev_box = box
            continue

        text = box.text.strip()
        if not text:
            continue

        v_gap = (box.y0 - prev_box.y1) if prev_box else med_line_h
        column_jump = prev_box is not None and box.y0 < prev_box.y0 - med_line_h

        heading_lvl = _classify_heading_level(box, body_size, max(0.0, v_gap))
        if heading_lvl > 0:
            flush_para()
            flush_list()
            clean_h = re.sub(r"^#+\s*", "", text)
            blocks.append(f"{'#' * heading_lvl} {clean_h}")
            prev_box = box
            continue

        bullet_m = _BULLET_RE.match(text)
        ordered_m = _ORDERED_LIST_RE.match(text)
        if bullet_m or ordered_m:
            flush_para()
            in_list = True
            if bullet_m:
                list_buffer.append(f"- {bullet_m.group(1).strip()}")
            else:
                list_buffer.append(f"{ordered_m.group(1)}. {ordered_m.group(2).strip()}")
            prev_box = box
            continue

        if _CAPTION_RE.match(text):
            flush_para()
            flush_list()
            blocks.append(text)
            prev_box = box
            continue

        if in_list and list_buffer and not column_jump and 0 <= v_gap <= med_line_h * 1.15:
            if prev_box and box.x0 >= prev_box.x0 - 6 and text[0].islower():
                list_buffer[-1] = _join_line_text(list_buffer[-1], text)
                prev_box = box
                continue
            flush_list()
        elif in_list:
            flush_list()

        if current_para:
            if not column_jump and current_para_box is not None:
                large_v_gap = v_gap > med_line_h * 1.05
                prev_ended_sentence = current_para.rstrip().endswith((".", "!", "?", ":"))
                significant_indent = abs(box.x0 - current_para_box.x0) > 18 and prev_ended_sentence
                if not large_v_gap and not significant_indent:
                    current_para = _join_line_text(current_para, text)
                    current_para_box = box
                    prev_box = box
                    continue
            flush_para()

        current_para = text
        current_para_box = box
        prev_box = box

    flush_para()
    flush_list()

    return "\n\n".join(b for b in blocks if b.strip())
