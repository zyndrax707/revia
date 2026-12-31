"""Service d'OCR local spatial pour images et PDF scannés (Windows OCR + RapidOCR)."""

from __future__ import annotations

import io
import json
import os
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Literal

from PIL import Image, ImageOps

from backend.config import BUNDLE_DIR
from backend.services.layout_parser import (
    SpatialBox,
    detect_borderless_tables,
    reconstruct_markdown,
    xy_cut_order,
)


def _resolve_win_ocr_script() -> Path:
    local_candidate = Path(__file__).resolve().parent / "win_ocr.ps1"
    if local_candidate.exists():
        return local_candidate
    return BUNDLE_DIR / "backend" / "services" / "win_ocr.ps1"


WIN_OCR_SCRIPT = _resolve_win_ocr_script()

_rapid_ocr_instance = None


def _get_rapid_ocr():
    global _rapid_ocr_instance
    if _rapid_ocr_instance is None:
        from rapidocr_onnxruntime import RapidOCR

        _rapid_ocr_instance = RapidOCR()
    return _rapid_ocr_instance


def _hidden_win_kwargs() -> dict:
    if sys.platform != "win32":
        return {}
    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= getattr(subprocess, "STARTF_USESHOWWINDOW", 1)
    startupinfo.wShowWindow = 0
    return {
        "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
        "startupinfo": startupinfo,
    }


def _prepare_image(image_bytes: bytes) -> Image.Image:
    """Charge l'image, corrige l'orientation EXIF et optimise contraste et résolution."""
    img = Image.open(io.BytesIO(image_bytes))
    img = ImageOps.exif_transpose(img)
    if img.mode in ("RGBA", "LA", "P"):
        background = Image.new("RGB", img.size, (255, 255, 255))
        if img.mode == "P":
            img = img.convert("RGBA")
        background.paste(img, mask=img.split()[-1] if "A" in img.getbands() else None)
        img = background
    elif img.mode != "RGB":
        img = img.convert("RGB")

    # Agrandir les images modestes pour améliorer la précision OCR sur petits caractères et tableaux
    w, h = img.size
    if w < 1100 and h < 1100:
        scale = min(2.2, 1400 / max(w, h, 1))
        if scale > 1.1:
            img = img.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)

    img = ImageOps.autocontrast(img, cutoff=0.5)
    return img


def _split_line_words_into_boxes(
    words: list[dict],
    img_width: float,
) -> list[SpatialBox]:
    """Découpe une ligne OCR aux grands espaces horizontaux (colonnes ou cellules de tableau)."""
    if not words:
        return []
    words_sorted = sorted(words, key=lambda w: float(w["x"]))
    heights = [float(w["h"]) for w in words_sorted if float(w["h"]) > 2]
    med_h = statistics.median(heights) if heights else 16.0
    gap_threshold = max(22.0, med_h * 2.1, img_width * 0.032)

    groups: list[list[dict]] = [[words_sorted[0]]]
    for w in words_sorted[1:]:
        prev = groups[-1][-1]
        gap = float(w["x"]) - (float(prev["x"]) + float(prev["w"]))
        if gap >= gap_threshold:
            groups.append([w])
        else:
            groups[-1].append(w)

    boxes: list[SpatialBox] = []
    for grp in groups:
        text = " ".join(str(item["text"]).strip() for item in grp if str(item["text"]).strip())
        if not text:
            continue
        x0 = min(float(item["x"]) for item in grp)
        y0 = min(float(item["y"]) for item in grp)
        x1 = max(float(item["x"]) + float(item["w"]) for item in grp)
        y1 = max(float(item["y"]) + float(item["h"]) for item in grp)
        grp_heights = [float(item["h"]) for item in grp if float(item["h"]) > 2]
        font_sz = statistics.median(grp_heights) if grp_heights else (y1 - y0)
        boxes.append(
            SpatialBox(
                x0=x0,
                y0=y0,
                x1=x1,
                y1=y1,
                text=text,
                font_size=font_sz,
                is_bold=False,
                kind="line",
            )
        )
    return boxes


def _run_windows_ocr_boxes(png_path: str) -> tuple[list[SpatialBox], float, float]:
    """Exécute l'OCR natif Windows (WinRT) sans aucune fenêtre console visible."""
    script_path = _resolve_win_ocr_script()
    if sys.platform != "win32" or not script_path.exists():
        raise RuntimeError("Windows OCR indisponible sur cette plateforme.")

    proc = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-WindowStyle",
            "Hidden",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(script_path),
            "-ImagePath",
            png_path,
            "-OutputJson",
        ],
        capture_output=True,
        timeout=35,
        **_hidden_win_kwargs(),
    )
    if proc.returncode != 0:
        stderr = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(stderr or "Échec Windows OCR.")

    raw_out = proc.stdout.decode("utf-8", errors="replace").strip()
    if not raw_out:
        return [], 1000.0, 1000.0

    data = json.loads(raw_out)
    img_w = float(data.get("width") or 1000.0)
    img_h = float(data.get("height") or 1000.0)
    boxes: list[SpatialBox] = []
    for line in data.get("lines") or []:
        words = line.get("words") or []
        if words:
            boxes.extend(_split_line_words_into_boxes(words, img_w))
    return boxes, img_w, img_h


def _run_rapid_ocr_boxes(
    png_path: str,
    img_w: float,
    img_h: float,
) -> tuple[list[SpatialBox], float, float]:
    """Exécute RapidOCR ONNX et retourne les boîtes spatiales."""
    ocr = _get_rapid_ocr()
    result, _ = ocr(png_path)
    if not result:
        return [], img_w, img_h

    boxes: list[SpatialBox] = []
    for item in result:
        if not item or len(item) < 2 or not item[1]:
            continue
        pts = item[0]
        text = str(item[1]).strip()
        if not text:
            continue
        xs = [float(p[0]) for p in pts]
        ys = [float(p[1]) for p in pts]
        x0, x1 = min(xs), max(xs)
        y0, y1 = min(ys), max(ys)
        boxes.append(
            SpatialBox(
                x0=x0,
                y0=y0,
                x1=x1,
                y1=y1,
                text=text,
                font_size=max(8.0, y1 - y0),
                is_bold=False,
                kind="line",
            )
        )
    return boxes, img_w, img_h


def _boxes_to_structured_markdown(
    boxes: list[SpatialBox],
    img_w: float,
    img_h: float,
) -> str:
    if not boxes:
        return ""

    weighted_sizes: list[float] = []
    for b in boxes:
        sz = max(6.0, b.font_size)
        weight = max(1, min(15, len(b.text) // 4))
        weighted_sizes.extend([sz] * weight)
    body_size = statistics.median(weighted_sizes) if weighted_sizes else 16.0

    with_tables = detect_borderless_tables(boxes, page_width=img_w)
    ordered = xy_cut_order(with_tables, page_width=img_w, page_height=img_h)
    return reconstruct_markdown(ordered, body_size=body_size)


def extract_text_from_image_bytes(
    image_bytes: bytes,
    engine: Literal["auto", "windows", "rapidocr"] = "auto",
) -> tuple[str, str]:
    """
    Extrait le texte structuré (colonnes, tableaux, titres, listes) d'une image via OCR local.
    Retourne (markdown_structuré, nom_moteur_utilisé).
    """
    img = _prepare_image(image_bytes)
    img_w, img_h = float(img.size[0]), float(img.size[1])

    tmp_fd, tmp_path = tempfile.mkstemp(suffix=".png")
    os.close(tmp_fd)
    try:
        img.save(tmp_path, format="PNG")

        if engine == "windows":
            boxes, w, h = _run_windows_ocr_boxes(tmp_path)
            return _boxes_to_structured_markdown(boxes, w, h), "windows_ocr"

        if engine == "rapidocr":
            boxes, w, h = _run_rapid_ocr_boxes(tmp_path, img_w, img_h)
            return _boxes_to_structured_markdown(boxes, w, h), "rapidocr"

        win_md = ""
        if sys.platform == "win32":
            try:
                boxes, w, h = _run_windows_ocr_boxes(tmp_path)
                win_md = _boxes_to_structured_markdown(boxes, w, h)
                if len(win_md.strip()) >= 3:
                    return win_md, "windows_ocr"
            except Exception:
                win_md = ""

        boxes_r, wr, hr = _run_rapid_ocr_boxes(tmp_path, img_w, img_h)
        rapid_md = _boxes_to_structured_markdown(boxes_r, wr, hr)
        if rapid_md.strip():
            return rapid_md, "rapidocr"
        return win_md, "windows_ocr" if win_md else "rapidocr"
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
