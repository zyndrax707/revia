"""Analyse et sérialisation de la structure logique d'un cours (titres, paragraphes, listes, tableaux)."""

from __future__ import annotations

import re
from typing import Any


_HEADING_RE = re.compile(r"^(#{1,3})\s+(.+)$")
_UL_RE = re.compile(r"^[-*•]\s+(.+)$")
_OL_RE = re.compile(r"^(\d+|[a-zA-Z])[.)]\s+(.+)$")
_PAGE_MARKER_RE = re.compile(r"^\[Page\s+(\d+)\]$", re.IGNORECASE)
_TABLE_SEP_RE = re.compile(r"^\|?(?:\s*:?-+:?\s*\|)+\s*:?-+:?\s*\|?$")


def _split_md_table_row(line: str) -> list[str]:
    stripped = line.strip()
    if stripped.startswith("|"):
        stripped = stripped[1:]
    if stripped.endswith("|"):
        stripped = stripped[:-1]
    return [cell.strip() for cell in stripped.split("|")]


def parse_structured_blocks(markdown_text: str) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """
    Parse un texte structuré (Markdown) en blocs typés pour prévisualisation,
    édition ciblée et découpage pédagogique.
    """
    lines = (markdown_text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks: list[dict[str, Any]] = []
    i = 0
    block_idx = 0

    def next_id() -> str:
        nonlocal block_idx
        block_idx += 1
        return f"blk-{block_idx}"

    while i < len(lines):
        raw = lines[i]
        stripped = raw.strip()
        if not stripped:
            i += 1
            continue

        # Marqueur de page
        pm = _PAGE_MARKER_RE.match(stripped)
        if pm:
            blocks.append(
                {
                    "id": next_id(),
                    "type": "page_break",
                    "page": int(pm.group(1)),
                    "raw": stripped,
                }
            )
            i += 1
            continue

        # Titre Markdown (#, ##, ###)
        hm = _HEADING_RE.match(stripped)
        if hm:
            blocks.append(
                {
                    "id": next_id(),
                    "type": "heading",
                    "level": len(hm.group(1)),
                    "text": hm.group(2).strip(),
                    "raw": stripped,
                }
            )
            i += 1
            continue

        # Tableau Markdown
        if (
            "|" in stripped
            and i + 1 < len(lines)
            and _TABLE_SEP_RE.match(lines[i + 1].strip())
        ):
            headers = _split_md_table_row(stripped)
            raw_lines = [stripped, lines[i + 1].strip()]
            i += 2
            rows: list[list[str]] = []
            while i < len(lines):
                rline = lines[i].strip()
                if not rline or "|" not in rline:
                    break
                cells = _split_md_table_row(rline)
                if len(cells) < len(headers):
                    cells.extend([""] * (len(headers) - len(cells)))
                elif len(cells) > len(headers):
                    cells = cells[: len(headers)]
                rows.append(cells)
                raw_lines.append(rline)
                i += 1

            blocks.append(
                {
                    "id": next_id(),
                    "type": "table",
                    "headers": headers,
                    "rows": rows,
                    "raw": "\n".join(raw_lines),
                }
            )
            continue

        # Liste à puces ou numérotée
        if _UL_RE.match(stripped) or _OL_RE.match(stripped):
            ordered = bool(_OL_RE.match(stripped))
            items: list[str] = []
            raw_lines = []
            while i < len(lines):
                cur = lines[i].strip()
                if not cur:
                    break
                m_ul = _UL_RE.match(cur)
                m_ol = _OL_RE.match(cur)
                if m_ul:
                    items.append(m_ul.group(1).strip())
                    raw_lines.append(cur)
                    i += 1
                elif m_ol:
                    items.append(m_ol.group(2).strip())
                    raw_lines.append(cur)
                    i += 1
                else:
                    break
            blocks.append(
                {
                    "id": next_id(),
                    "type": "list",
                    "ordered": ordered,
                    "items": items,
                    "raw": "\n".join(raw_lines),
                }
            )
            continue

        # Paragraphe
        para_lines = [stripped]
        i += 1
        while i < len(lines):
            nxt = lines[i].strip()
            if (
                not nxt
                or _PAGE_MARKER_RE.match(nxt)
                or _HEADING_RE.match(nxt)
                or _UL_RE.match(nxt)
                or _OL_RE.match(nxt)
                or ("|" in nxt and i + 1 < len(lines) and _TABLE_SEP_RE.match(lines[i + 1].strip()))
            ):
                break
            para_lines.append(nxt)
            i += 1

        para_text = " ".join(para_lines)
        blocks.append(
            {
                "id": next_id(),
                "type": "paragraph",
                "text": para_text,
                "raw": "\n".join(para_lines),
            }
        )

    summary = {
        "headings": sum(1 for b in blocks if b["type"] == "heading"),
        "paragraphs": sum(1 for b in blocks if b["type"] == "paragraph"),
        "lists": sum(1 for b in blocks if b["type"] == "list"),
        "tables": sum(1 for b in blocks if b["type"] == "table"),
    }
    return blocks, summary


def split_blocks_into_sections(markdown_text: str) -> list[dict[str, Any]]:
    """
    Regroupe les blocs en sections cohérentes respectant les titres et ne coupant jamais
    un tableau ni une liste en deux.
    """
    blocks, _ = parse_structured_blocks(markdown_text)
    if not blocks:
        return []

    sections: list[dict[str, Any]] = []
    h1 = ""
    h2 = ""
    h3 = ""
    current_blocks: list[dict[str, Any]] = []
    current_title = "Introduction / Vue générale"

    def build_breadcrumb() -> str:
        parts = [p for p in (h1, h2, h3) if p]
        return " > ".join(parts) if parts else current_title

    def flush():
        nonlocal current_blocks
        content_blocks = [b for b in current_blocks if b["type"] != "page_break"]
        if content_blocks:
            raw = "\n\n".join(b["raw"] for b in current_blocks if b.get("raw"))
            sections.append(
                {
                    "title": build_breadcrumb(),
                    "text": raw,
                    "blocks": current_blocks,
                    "has_table": any(b["type"] == "table" for b in content_blocks),
                }
            )
        current_blocks = []

    for blk in blocks:
        if blk["type"] == "heading":
            # Si la section actuelle contient déjà du contenu (pas juste des sous-titres enchaînés),
            # on clôture la section précédente avant d'ouvrir le nouveau titre.
            if any(b["type"] not in ("heading", "page_break") for b in current_blocks):
                flush()
            lvl = blk["level"]
            if lvl == 1:
                h1, h2, h3 = blk["text"], "", ""
            elif lvl == 2:
                h2, h3 = blk["text"], ""
            else:
                h3 = blk["text"]
            current_title = build_breadcrumb()
            current_blocks.append(blk)
        else:
            current_blocks.append(blk)

    flush()
    return sections
