"""Générateur pédagogique intelligent d'exercices fidèles à la structure du cours."""

from __future__ import annotations

import json
import math
import random
import re
import threading
import unicodedata
import uuid
from dataclasses import dataclass
from typing import Any, Callable

from backend.config import EXERCISE_TYPES
from backend.database import get_connection, utc_now_iso
from backend.services.ollama_client import (
    OllamaError,
    chat_json,
    get_ollama_status,
)
from backend.services.structure import parse_structured_blocks, split_blocks_into_sections


class GenerationError(Exception):
    """Erreur lors de la génération d'exercices."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@dataclass
class CourseSection:
    index: int
    total: int
    label: str
    text: str
    has_table: bool = False
    section_title: str = ""


_NUMBER_WORDS_FR = {
    "zero": "0",
    "un": "1",
    "une": "1",
    "deux": "2",
    "trois": "3",
    "quatre": "4",
    "cinq": "5",
    "six": "6",
    "sept": "7",
    "huit": "8",
    "neuf": "9",
    "dix": "10",
    "onze": "11",
    "douze": "12",
    "treize": "13",
    "quatorze": "14",
    "quinze": "15",
    "seize": "16",
    "vingt": "20",
    "trente": "30",
    "quarante": "40",
    "cinquante": "50",
    "cent": "100",
    "mille": "1000",
}
_DIGIT_TO_WORD_FR = {v: k for k, v in _NUMBER_WORDS_FR.items() if k != "une"}

_STOPWORDS_FR = {
    "vrai",
    "faux",
    "true",
    "false",
    "dans",
    "pour",
    "avec",
    "sans",
    "sous",
    "vers",
    "selon",
    "cours",
    "quel",
    "quels",
    "quelle",
    "quelles",
    "quoi",
    "comment",
    "pourquoi",
    "combien",
    "quand",
    "sont",
    "etre",
    "avoir",
    "fait",
    "cette",
    "entre",
    "plus",
    "moins",
    "signifie",
    "definit",
    "terme",
    "notion",
    "designe",
    "appelle",
    "correspond",
    "extrait",
    "tableau",
    "partie",
    "chapitre",
    "mais",
    "donc",
    "ainsi",
    "dont",
    "leur",
    "leurs",
    "elle",
    "elles",
    "nous",
    "vous",
    "tout",
    "tous",
    "toute",
    "toutes",
    "autre",
    "autres",
    "aussi",
    "comme",
    "alors",
}

_META_BAD_QUESTION_RE = re.compile(
    r"\b(?:dans ce texte|dans l'extrait|selon l'extrait|du document ci-dessus|ci-dessous)\b",
    re.IGNORECASE,
)


def _strip_accents(s: str) -> str:
    return "".join(
        ch for ch in unicodedata.normalize("NFKD", s) if not unicodedata.combining(ch)
    )


def _normalize_text_for_match(s: str) -> str:
    s = _strip_accents(s.lower())
    s = re.sub(r"[^\w\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _content_tokens(s: str) -> list[str]:
    tokens = _normalize_text_for_match(s).split()
    out: list[str] = []
    for t in tokens:
        if t in _STOPWORDS_FR:
            continue
        if len(t) >= 3 or t.isdigit():
            out.append(t)
    return out


def _split_long_block(block: str, max_chars: int) -> list[str]:
    if len(block) <= max_chars:
        return [block]
    sentences = re.split(r"(?<=[.!?])\s+", block)
    chunks: list[str] = []
    current = ""
    for sent in sentences:
        if len(sent) > max_chars:
            if current:
                chunks.append(current.strip())
                current = ""
            for i in range(0, len(sent), max_chars):
                chunks.append(sent[i : i + max_chars].strip())
            continue
        if len(current) + len(sent) + 1 <= max_chars:
            current = f"{current} {sent}".strip()
        else:
            if current:
                chunks.append(current.strip())
            current = sent
    if current:
        chunks.append(current.strip())
    return chunks


def split_course_into_chunks(text: str, target_chars: int = 2200) -> list[str]:
    """Découpe le cours en blocs équilibrés en respectant titres, listes et tableaux."""
    cleaned = re.sub(r"\n{3,}", "\n\n", text.strip())
    if not cleaned:
        return []

    sections = split_blocks_into_sections(cleaned)
    if sections:
        atomic_units: list[str] = []
        for sec in sections:
            blocks = sec.get("blocks") or []
            pending_heading = ""
            for blk in blocks:
                raw = (blk.get("raw") or "").strip()
                if not raw:
                    continue
                if blk["type"] == "heading":
                    pending_heading = f"{pending_heading}\n{raw}".strip() if pending_heading else raw
                elif blk["type"] in ("table", "list"):
                    # Ne jamais couper un tableau ou une liste en deux
                    unit = f"{pending_heading}\n\n{raw}".strip() if pending_heading else raw
                    pending_heading = ""
                    atomic_units.append(unit)
                elif blk["type"] == "page_break":
                    continue
                else:
                    unit = f"{pending_heading}\n\n{raw}".strip() if pending_heading else raw
                    pending_heading = ""
                    if len(unit) > target_chars:
                        atomic_units.extend(_split_long_block(unit, target_chars))
                    else:
                        atomic_units.append(unit)
            if pending_heading:
                atomic_units.append(pending_heading)
    else:
        raw_paragraphs = [p.strip() for p in cleaned.split("\n\n") if p.strip()]
        atomic_units = []
        for para in raw_paragraphs:
            atomic_units.extend(_split_long_block(para, target_chars))

    chunks: list[str] = []
    current_parts: list[str] = []
    current_len = 0

    for unit in atomic_units:
        added_len = len(unit) + (2 if current_parts else 0)
        if current_parts and current_len + added_len > target_chars:
            chunks.append("\n\n".join(current_parts))
            current_parts = [unit]
            current_len = len(unit)
        else:
            current_parts.append(unit)
            current_len += added_len

    if current_parts:
        chunks.append("\n\n".join(current_parts))
    return chunks


def _extract_course_outline(course_text: str) -> str:
    """Construit un plan synthétique du cours (titres & parties) pour guider l'IA."""
    sections = split_blocks_into_sections(course_text)
    titles: list[str] = []
    for sec in sections:
        t = (sec.get("title") or "").strip()
        if t and t != "Introduction / Vue générale" and t not in titles:
            titles.append(t)
    if not titles:
        return ""
    return " -> ".join(titles[:18])


def build_coverage_plan(
    course_text: str,
    num_questions: int,
    exercise_types: list[str],
    max_segment_chars: int = 3600,
) -> tuple[list[tuple[CourseSection, int, list[str]]], dict[str, Any]]:
    """
    Construit un plan de génération couvrant tout le document (début, milieu et fin)
    en préservant la structure logique (titres, tableaux, listes).
    """
    cleaned_len = len((course_text or "").strip())
    if cleaned_len == 0:
        raise GenerationError("Le contenu du cours est vide.", status_code=400)

    desired_parts = min(max(num_questions, 1), 8)
    dynamic_target = max(550, min(2100, cleaned_len // desired_parts)) if cleaned_len > 900 else 2100

    chunks = split_course_into_chunks(course_text, target_chars=dynamic_target)
    if not chunks:
        raise GenerationError("Le contenu du cours est vide.", status_code=400)

    total_chunks = len(chunks)
    total_chars = cleaned_len

    if total_chunks <= num_questions:
        segments_raw = chunks
        chunks_covered = total_chunks
    elif total_chars <= num_questions * max_segment_chars:
        group_count = num_questions
        segments_raw = []
        for g in range(group_count):
            start_i = int(g * total_chunks / group_count)
            end_i = int((g + 1) * total_chunks / group_count)
            merged = "\n\n".join(chunks[start_i:end_i])
            if len(merged) > max_segment_chars + 1200:
                merged = merged[: max_segment_chars + 1200]
            segments_raw.append(merged)
        chunks_covered = total_chunks
    else:
        group_count = min(num_questions, 20)
        indices = []
        for i in range(group_count):
            idx = round(i * (total_chunks - 1) / max(group_count - 1, 1))
            if idx not in indices:
                indices.append(idx)
        segments_raw = [chunks[idx] for idx in indices]
        chunks_covered = len(segments_raw)

    total_segments = len(segments_raw)
    sections: list[CourseSection] = []
    for idx, seg_text in enumerate(segments_raw, start=1):
        lines = seg_text.splitlines()
        heading_line = next(
            (ln.lstrip("# ").strip() for ln in lines if ln.strip().startswith("#")),
            "",
        )
        first_line = lines[0].strip() if lines else ""
        label = f"Partie {idx}/{total_segments}"
        if heading_line:
            short_h = heading_line[:45] + ("..." if len(heading_line) > 45 else "")
            label = f"{label} — {short_h}"
        elif first_line.startswith("[Page "):
            page_tag = first_line.split("]", 1)[0] + "]"
            label = f"{label} ({page_tag})"

        has_table = "| ---" in seg_text or "|---" in seg_text
        sections.append(
            CourseSection(
                index=idx,
                total=total_segments,
                label=label,
                text=seg_text,
                has_table=has_table,
                section_title=heading_line,
            )
        )

    base_q = num_questions // total_segments
    rem_q = num_questions % total_segments
    counts = [base_q] * total_segments
    if rem_q > 0:
        for r in range(rem_q):
            target_idx = int(r * total_segments / rem_q)
            counts[target_idx] += 1

    types_cycle = exercise_types or ["flashcard"]
    plan: list[tuple[CourseSection, int, list[str]]] = []
    type_cursor = 0
    for sec, q_count in zip(sections, counts):
        if q_count <= 0:
            continue
        sec_types: list[str] = []
        for _ in range(q_count):
            sec_types.append(types_cycle[type_cursor % len(types_cycle)])
            type_cursor += 1
        plan.append((sec, q_count, sec_types))

    chars_analyzed = sum(len(s.text) for s in sections)
    coverage_percent = (
        100.0
        if chunks_covered == total_chunks
        else round((chars_analyzed / max(total_chars, 1)) * 100, 1)
    )
    coverage_info = {
        "total_chunks": total_chunks,
        "segments_analyzed": total_segments,
        "chunks_covered": chunks_covered,
        "coverage_percent": min(100.0, coverage_percent),
        "total_chars": total_chars,
        "chars_analyzed": chars_analyzed,
    }
    return plan, coverage_info


def _build_table_reading_aid(segment_text: str) -> str:
    """
    Transforme les tableaux Markdown présents dans un segment en fiches ligne-à-ligne
    explicites pour garantir que l'IA ne mélange jamais les colonnes ou lignes.
    """
    blocks, _ = parse_structured_blocks(segment_text)
    tables = [b for b in blocks if b["type"] == "table"]
    if not tables:
        return ""

    aids: list[str] = []
    for t_idx, tbl in enumerate(tables, start=1):
        headers = tbl.get("headers") or []
        rows = tbl.get("rows") or []
        if not headers or not rows:
            continue
        lines = [f"Correspondances exactes du Tableau {t_idx} ({' | '.join(headers)}) :"]
        for r_idx, row in enumerate(rows[:25], start=1):
            pairs = [
                f"{headers[c] if c < len(headers) else f'Col {c+1}'} = « {val} »"
                for c, val in enumerate(row)
                if val
            ]
            if pairs:
                lines.append(f"  • Ligne {r_idx} : " + " ; ".join(pairs))
        aids.append("\n".join(lines))

    return "\n\n".join(aids)


def _build_course_digest(course_text: str, max_chars: int = 3400) -> str:
    """Construit un condensé structurel de l'ensemble du cours pour la passe de compréhension."""
    sections = split_blocks_into_sections(course_text)
    if not sections:
        return course_text[:max_chars]

    snippets: list[str] = []
    per_sec_budget = max(220, max_chars // max(len(sections), 1))
    for sec in sections[:18]:
        title = sec.get("title") or "Section"
        raw = re.sub(r"\s+", " ", sec["text"]).strip()
        if len(raw) > per_sec_budget:
            raw = raw[: per_sec_budget - 3] + "..."
        snippets.append(f"[{title}]\n{raw}")

    joined = "\n\n".join(snippets)
    return joined[:max_chars]


def _analyze_course_pedagogy(
    course_text: str,
    ollama_url: str,
    model: str,
    difficulty: str,
) -> dict[str, Any]:
    """
    Passe 1 : Compréhension globale du cours avant génération des cartes.
    Identifie le thème, les notions clés, les relations et les passages ambigus à éviter.
    """
    digest = _build_course_digest(course_text)
    system_prompt = (
        "Tu es un conseiller pédagogique expert. Analyse la structure et le contenu d'un cours "
        "avant de concevoir des exercices. Réponds uniquement par un objet JSON valide."
    )
    user_prompt = f"""Analyse cet aperçu complet du cours (niveau visé : {difficulty}) pour préparer la création d'exercices intelligents :

Format JSON attendu :
{{
  "course_topic": "Thème général du cours en quelques mots",
  "academic_level": "Niveau estimé du document (ex: lycée, université, professionnel...)",
  "key_notions": [
    "Notion clé ou relation importante (ex: Krach de 1929 -> Grande Dépression)"
  ],
  "ambiguous_or_skip": [
    "Passages incomplets ou ambigus à éviter s'il y en a, sinon liste vide"
  ]
}}

APERÇU STRUCTURÉ DU COURS :
\"\"\"
{digest}
\"\"\"
"""
    try:
        res = chat_json(
            ollama_url=ollama_url,
            model=model,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            temperature=0.1,
            timeout_seconds=65.0,
        )
        if isinstance(res, dict):
            return {
                "course_topic": str(res.get("course_topic") or "").strip(),
                "academic_level": str(res.get("academic_level") or "").strip(),
                "key_notions": [
                    str(x).strip()
                    for x in (res.get("key_notions") or [])
                    if str(x).strip()
                ][:14],
                "ambiguous_or_skip": [
                    str(x).strip()
                    for x in (res.get("ambiguous_or_skip") or [])
                    if str(x).strip()
                ][:8],
            }
    except Exception:
        pass
    return {"course_topic": "", "academic_level": "", "key_notions": [], "ambiguous_or_skip": []}


def _is_duplicate_card(
    question: str,
    answer: str,
    existing_cards: list[dict[str, Any]],
) -> bool:
    """Détecte les doublons exacts et quasi-doublons sémantiques (même notion + même réponse)."""
    norm_q = _normalize_text_for_match(question)
    if not norm_q:
        return True
    q_tokens = set(_content_tokens(question))
    a_tokens = set(_content_tokens(answer))
    norm_a = _normalize_text_for_match(answer)

    for prev in existing_cards:
        prev_q = prev.get("question") or ""
        prev_a = prev.get("answer") or ""
        norm_pq = _normalize_text_for_match(prev_q)
        if norm_q == norm_pq:
            return True

        pq_tokens = set(_content_tokens(prev_q))
        if q_tokens and pq_tokens:
            jaccard = len(q_tokens & pq_tokens) / max(len(q_tokens | pq_tokens), 1)
            if jaccard >= 0.58:
                return True

        if norm_a and norm_a not in ("vrai", "faux") and norm_a == _normalize_text_for_match(prev_a):
            if q_tokens and pq_tokens:
                q_overlap = len(q_tokens & pq_tokens) / max(min(len(q_tokens), len(pq_tokens)), 1)
                if q_overlap >= 0.35:
                    return True
        if a_tokens and len(a_tokens) >= 2:
            pa_tokens = set(_content_tokens(prev_a))
            if pa_tokens:
                a_jacc = len(a_tokens & pa_tokens) / max(len(a_tokens | pa_tokens), 1)
                q_ov = (
                    len(q_tokens & pq_tokens) / max(len(q_tokens | pq_tokens), 1)
                    if (q_tokens and pq_tokens)
                    else 0.0
                )
                if a_jacc >= 0.75 and q_ov >= 0.38:
                    return True
    return False


def _token_matches_segment(token: str, norm_seg: str, seg_tokens: set[str]) -> bool:
    if token in seg_tokens:
        return True
    if token in _NUMBER_WORDS_FR and _NUMBER_WORDS_FR[token] in seg_tokens:
        return True
    if token in _DIGIT_TO_WORD_FR and _DIGIT_TO_WORD_FR[token] in seg_tokens:
        return True
    if len(token) >= 4 and token in norm_seg:
        return True
    if len(token) >= 5 and token[:-1] in norm_seg:
        return True
    return False


def _has_grounding_support(
    source_excerpt: str,
    answer: str,
    question: str,
    segment_text: str,
    card_type: str = "flashcard",
) -> bool:
    """
    Vérifie rigoureusement que la réponse (et pas seulement la question) et les éventuels
    chiffres/dates s'appuient réellement sur le texte source du segment.
    """
    norm_seg = _normalize_text_for_match(segment_text)
    if not norm_seg:
        return False
    seg_tokens = set(norm_seg.split())

    # 1. Vérifier que les nombres/années clés de la réponse existent dans le segment
    if card_type != "true_false":
        ans_numbers = re.findall(r"\b\d{2,4}\b", answer)
        for num in ans_numbers:
            if num not in seg_tokens and num not in norm_seg:
                return False

    # 2. Vérifier l'ancrage de la réponse elle-même (empêche "Neuf" si le texte dit "huit")
    ans_tokens = [t for t in _content_tokens(answer) if len(t) >= 3 or t.isdigit()]
    if card_type != "true_false" and ans_tokens:
        ans_hits = sum(1 for t in ans_tokens if _token_matches_segment(t, norm_seg, seg_tokens))
        if ans_hits == 0:
            return False

    # 3. Vérifier la citation + question
    probe = f"{source_excerpt} {answer} {question}".strip()
    probe_tokens = [t for t in _content_tokens(probe) if len(t) >= 4 or t.isdigit()]
    if not probe_tokens:
        return True
    hits = sum(1 for t in probe_tokens if _token_matches_segment(t, norm_seg, seg_tokens))
    return hits >= 1


def _is_safe_reversal(
    card_type: str,
    question: str,
    answer: str,
    reverse_question: str,
    reverse_answer: str,
    segment_text: str,
    strict_mode: bool,
) -> bool:
    """Vérifie qu'une inversion recto-verso est pédagogiquement pertinente et non ambiguë."""
    if card_type in ("qcm", "true_false"):
        return False
    if not reverse_question or not reverse_answer:
        return False
    if len(reverse_question) < 12 or len(reverse_answer) < 3:
        return False

    norm_q = _normalize_text_for_match(question)
    norm_rq = _normalize_text_for_match(reverse_question)
    norm_a = _normalize_text_for_match(answer)
    norm_ra = _normalize_text_for_match(reverse_answer)

    if norm_rq == norm_q or norm_ra == norm_a:
        return False
    if norm_ra in ("oui", "non", "vrai", "faux", "true", "false"):
        return False
    if norm_ra.isdigit() and len(norm_ra) <= 2:
        return False

    qt = set(_content_tokens(question))
    rqt = set(_content_tokens(reverse_question))
    if qt and rqt:
        jacc = len(qt & rqt) / max(len(qt | rqt), 1)
        if jacc >= 0.78:
            return False

    if strict_mode:
        if not _has_grounding_support(
            "", reverse_answer, reverse_question, segment_text, card_type="flashcard"
        ):
            return False

    return True


def _validate_and_normalize_card(
    raw: dict[str, Any],
    fallback_type: str,
    default_difficulty: str,
    section: CourseSection,
    strict_mode: bool,
) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None

    card_type = str(raw.get("card_type") or fallback_type).strip().lower()
    if card_type not in EXERCISE_TYPES:
        card_type = fallback_type

    question = str(raw.get("question") or "").strip()
    raw_answer = raw.get("answer")
    if isinstance(raw_answer, dict):
        for k in ("text", "answer", "reponse", "réponse", "value", "Vrai", "vrai"):
            if k in raw_answer and isinstance(raw_answer[k], str) and raw_answer[k].strip():
                answer = raw_answer[k].strip()
                break
        else:
            answer = " ; ".join(str(v).strip() for v in raw_answer.values() if str(v).strip())
    elif isinstance(raw_answer, list):
        answer = ", ".join(str(x).strip() for x in raw_answer if str(x).strip())
    else:
        answer = str(raw_answer or "").strip()

    explanation = str(raw.get("explanation") or "").strip()
    source_excerpt = str(raw.get("source_excerpt") or "").strip()
    angle_tag = str(raw.get("angle_tag") or "").strip().lower()[:32]
    difficulty = str(raw.get("difficulty") or default_difficulty).strip().lower()
    if difficulty not in {"facile", "moyen", "difficile"}:
        difficulty = "moyen" if default_difficulty == "mixte" else default_difficulty

    if len(question) < 6:
        return None
    question = _META_BAD_QUESTION_RE.sub("dans le cours", question).strip()

    choices: list[str] = []
    correct_idx: int | None = None
    is_true: int | None = None

    if card_type == "qcm":
        raw_choices = raw.get("choices") or []
        if isinstance(raw_choices, list):
            choices = [str(c).strip() for c in raw_choices if str(c).strip()]
        dedup_choices: list[str] = []
        seen_norm: set[str] = set()
        for ch in choices:
            n_ch = _normalize_text_for_match(ch)
            if (
                ch not in dedup_choices
                and n_ch not in seen_norm
                and ch.lower() not in {"option a", "option b", "option c", "option d"}
            ):
                dedup_choices.append(ch)
                seen_norm.add(n_ch)
        choices = dedup_choices[:4]
        if len(choices) < 2:
            if not answer:
                return None
            card_type = "flashcard"
            choices = []
        else:
            raw_idx = raw.get("correct_choice_index")
            if isinstance(raw_idx, int) and 0 <= raw_idx < len(choices):
                correct_idx = raw_idx
            elif answer:
                norm_ans = _normalize_text_for_match(answer)
                for i, ch in enumerate(choices):
                    if _normalize_text_for_match(ch) == norm_ans or norm_ans in _normalize_text_for_match(ch):
                        correct_idx = i
                        break
            if correct_idx is None:
                correct_idx = 0
            correct_text = choices[correct_idx]
            random.shuffle(choices)
            correct_idx = choices.index(correct_text)
            answer = correct_text

    elif card_type == "true_false":
        raw_bool = raw.get("is_true")
        if isinstance(raw_bool, bool):
            is_true_bool = raw_bool
        elif isinstance(raw_bool, str):
            low = raw_bool.strip().lower()
            if low in {"true", "vrai", "oui", "1"}:
                is_true_bool = True
            elif low in {"false", "faux", "non", "0"}:
                is_true_bool = False
            else:
                is_true_bool = "vrai" in answer.lower()
        else:
            low_ans = answer.lower()
            if low_ans.startswith("vrai") or low_ans == "true":
                is_true_bool = True
            elif low_ans.startswith("faux") or low_ans == "false":
                is_true_bool = False
            else:
                return None
        is_true = 1 if is_true_bool else 0
        answer = "Vrai" if is_true_bool else "Faux"

    if not answer:
        return None

    if strict_mode and not _has_grounding_support(
        source_excerpt, answer, question, section.text, card_type=card_type
    ):
        return None

    raw_rev = raw.get("is_reversible")
    wants_rev = raw_rev is True or (isinstance(raw_rev, str) and raw_rev.strip().lower() == "true")
    rev_q = str(raw.get("reverse_question") or "").strip()
    rev_a = str(raw.get("reverse_answer") or "").strip()

    is_reversible = False
    if wants_rev and _is_safe_reversal(
        card_type=card_type,
        question=question,
        answer=answer,
        reverse_question=rev_q,
        reverse_answer=rev_a,
        segment_text=section.text,
        strict_mode=strict_mode,
    ):
        is_reversible = True
    else:
        rev_q = ""
        rev_a = ""

    return {
        "card_type": card_type,
        "difficulty": difficulty,
        "question": question,
        "answer": answer,
        "choices": choices,
        "correct_choice_index": correct_idx,
        "is_true": is_true,
        "explanation": explanation,
        "source_excerpt": source_excerpt[:240],
        "section_label": section.label,
        "angle_tag": angle_tag or card_type,
        "is_reversible": is_reversible,
        "reverse_question": rev_q,
        "reverse_answer": rev_a,
    }


def _build_prompts(
    section: CourseSection,
    target_types: list[str],
    difficulty: str,
    strict_mode: bool,
    avoid_cards: list[dict[str, Any]],
    course_outline: str = "",
    blueprint: dict[str, Any] | None = None,
) -> tuple[str, str]:
    type_counts: dict[str, int] = {}
    for t in target_types:
        type_counts[t] = type_counts.get(t, 0) + 1

    types_spec_lines = []
    for t, cnt in type_counts.items():
        desc = {
            "flashcard": "flashcard (question directe et réponse précise, ni trop courte ni trop longue)",
            "qcm": "qcm (question + 4 propositions crédibles dont 1 seule exacte + correct_choice_index 0..3)",
            "true_false": "true_false (affirmation déclarative claire à juger Vrai ou Faux + is_true booléen + justification)",
            "open": "open (question de compréhension, cause/conséquence ou relation entre notions + réponse structurée)",
            "definition": "definition (définition exacte d'un terme ou concept clé du cours)",
            "chronology": "chronology (date précise, période ou succession d'événements du cours)",
        }[t]
        types_spec_lines.append(f"- {cnt} exercice(s) de type \"{t}\" : {desc}")

    diff_instruction = (
        "Varie la difficulté (facile, moyen, difficile) selon la complexité des notions."
        if difficulty == "mixte"
        else f"Niveau de difficulté visé : {difficulty}."
    )

    context_lines = []
    if course_outline:
        context_lines.append(f"Plan global du cours : {course_outline}")
    if blueprint:
        if blueprint.get("course_topic"):
            context_lines.append(f"Thème global : {blueprint['course_topic']}")
        if blueprint.get("academic_level"):
            context_lines.append(f"Niveau détecté : {blueprint['academic_level']}")
        if blueprint.get("key_notions"):
            context_lines.append(
                "Notions clés identifiées : " + " ; ".join(blueprint["key_notions"][:8])
            )
        if blueprint.get("ambiguous_or_skip"):
            context_lines.append(
                "Passages signalés comme ambigus à éviter : "
                + " ; ".join(blueprint["ambiguous_or_skip"][:4])
            )
    context_block = ("\n" + "\n".join(context_lines) + "\n") if context_lines else ""

    table_aid = _build_table_reading_aid(section.text)
    table_block = (
        f"\nAIDE DE LECTURE DES TABLEAUX (respecte strictement ces associations ligne/colonne) :\n{table_aid}\n"
        if table_aid
        else ""
    )

    avoid_block = ""
    if avoid_cards:
        sample = avoid_cards[-10:]
        avoid_block = "\nNotions et questions DÉJÀ posées (interdit de répéter ou reformuler à l'identique) :\n" + "\n".join(
            f"- {c['question']} -> {c['answer']}" for c in sample
        )

    strict_rule = (
        "RÈGLE ABSOLUE ANTI-HALLUCINATION : Utilise EXCLUSIVEMENT les faits, définitions, chiffres, dates et relations présents dans le texte fourni. N'invente RIEN. Si un passage est ambigu ou incomplet, ignore-le."
        if strict_mode
        else "Appuie-toi prioritairement sur le cours fourni sans déformer les faits."
    )

    system_prompt = (
        "Tu es un enseignant pédagogue expert qui rédige des flashcards recto-verso en français. "
        "Formule des questions naturelles, autonomes et sans ambiguïté (ne dis jamais 'dans l'extrait ci-dessus' ni 'dans ce texte'). "
        f"{strict_rule} "
        "Réponds UNIQUEMENT par un objet JSON valide."
    )

    user_prompt = f"""Conçois exactement {len(target_types)} exercice(s) naturel(s), précis et pédagogiques à partir de cette section ({section.label}).
{context_block}
Répartition demandée :
{chr(10).join(types_spec_lines)}

{diff_instruction}
{avoid_block}

Exigences pédagogiques essentielles :
1. Varie les formulations et les angles (définition, compréhension / mécanisme, date, événement, personnage, relation entre notions, lecture de tableau). Ne commence pas toutes tes questions par « Qu'est-ce que ».
2. Évite les questions ambiguës ou les réponses floues pouvant correspondre à plusieurs notions du texte.
3. Si la section contient un tableau, base tes questions uniquement sur les correspondances exactes entre l'en-tête de colonne et sa ligne.
4. Pour les cartes (hors QCM et Vrai/Faux) où l'inversion recto-verso a du sens pédagogique ET reste totalement non ambiguë (relation 1-pour-1 entre une notion et sa définition/date/rôle unique), mets `is_reversible: true` et fournis `reverse_question` et `reverse_answer` (vise 1 à 2 cartes réversibles pertinentes dès qu'une section contient une définition ou une association claire). Sinon, mets `is_reversible: false` et `""`.
   Exemple pertinent : question="Que signifie la démocratie ?", answer="Le pouvoir exercé par le peuple", is_reversible=true, reverse_question="Quel régime désigne le pouvoir exercé par le peuple ?", reverse_answer="La démocratie".

Format JSON attendu :
{{
  "cards": [
    {{
      "card_type": "flashcard | qcm | true_false | open | definition | chronology",
      "angle_tag": "definition | comprehension | date | evenement | personnage | relation | tableau",
      "difficulty": "facile | moyen | difficile",
      "question": "Question ou affirmation autonome en français naturel",
      "answer": "Réponse exacte, complète et concise issue du cours",
      "is_reversible": true,
      "reverse_question": "Question formulée sous l'angle opposé si is_reversible=true, sinon chaîne vide",
      "reverse_answer": "Réponse correspondante si is_reversible=true, sinon chaîne vide",
      "choices": ["Option A", "Option B", "Option C", "Option D"],
      "correct_choice_index": 0,
      "is_true": true,
      "explanation": "Courte justification fidèle au cours",
      "source_excerpt": "Courte citation exacte (5 à 20 mots) copiée du texte"
    }}
  ]
}}

Règles par type :
- Pour flashcard, open, definition, chronology : laisse "choices": [], "correct_choice_index": null, "is_true": null.
- Pour qcm : fournis OBLIGATOIREMENT 4 choix distincts (1 exact + 3 distracteurs plausibles) dans "choices", "correct_choice_index" (0 à 3), recopie la bonne option dans "answer", et mets "is_reversible": false.
- Pour true_false : formule une affirmation précise dans "question", "is_true": true ou false (varie vrai/faux), "answer": "Vrai" ou "Faux", et mets "is_reversible": false.

CONTENU DE LA SECTION ({section.label}) :
\"\"\"
{section.text}
\"\"\"
{table_block}
"""
    return system_prompt, user_prompt


def generate_deck_sync(
    course_id: int,
    exercise_types: list[str],
    num_questions: int,
    difficulty: str = "moyen",
    title: str | None = None,
    requested_model: str | None = None,
    progress_callback: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    """Exécute l'analyse pédagogique en deux passes et sauvegarde le deck en SQLite."""
    with get_connection() as conn:
        course = conn.execute("SELECT * FROM courses WHERE id = ?", (course_id,)).fetchone()
        if not course:
            raise GenerationError("Cours introuvable.", status_code=404)
        settings_rows = conn.execute("SELECT key, value FROM settings").fetchall()
        settings = {r["key"]: r["value"] for r in settings_rows}

    ollama_url = settings.get("ollama_url", "http://127.0.0.1:11434")
    configured_model = (requested_model or settings.get("ollama_model") or "").strip()
    strict_mode = settings.get("strict_source_mode", "true").lower() == "true"

    status = get_ollama_status(ollama_url, configured_model)
    if not status["running"]:
        raise GenerationError(
            status["status_message"] or "Ollama n'est pas lancé. Vérifiez l'assistant ou les paramètres.",
            status_code=503,
        )
    effective_model = status["effective_model"]
    if not effective_model or not status["model_available"]:
        raise GenerationError(
            status["status_message"]
            or "Aucun modèle Ollama disponible. Téléchargez un modèle dans l'assistant ou Paramètres.",
            status_code=400,
        )

    course_outline = _extract_course_outline(course["content"])
    plan, coverage_info = build_coverage_plan(
        course_text=course["content"],
        num_questions=num_questions,
        exercise_types=exercise_types,
    )
    total_segments = len(plan)

    if progress_callback:
        progress_callback(
            {
                "stage": "analyzing",
                "message": f"Compréhension globale de la structure du cours ({total_segments} partie(s))...",
                "completed_segments": 0,
                "total_segments": total_segments,
                "cards_generated": 0,
                "target_cards": num_questions,
            }
        )

    blueprint = _analyze_course_pedagogy(
        course_text=course["content"],
        ollama_url=ollama_url,
        model=effective_model,
        difficulty=difficulty,
    )

    generated_cards: list[dict[str, Any]] = []

    for idx, (section, _q_count, target_types) in enumerate(plan, start=1):
        if progress_callback:
            progress_callback(
                {
                    "stage": "generating",
                    "message": f"Création d'exercices sur {section.label} ({effective_model})...",
                    "completed_segments": idx - 1,
                    "total_segments": total_segments,
                    "cards_generated": len(generated_cards),
                    "target_cards": num_questions,
                }
            )

        sys_p, usr_p = _build_prompts(
            section=section,
            target_types=target_types,
            difficulty=difficulty,
            strict_mode=strict_mode,
            avoid_cards=generated_cards,
            course_outline=course_outline,
            blueprint=blueprint,
        )

        raw_cards: list[dict[str, Any]] = []
        last_err: Exception | None = None
        for attempt in range(2):
            try:
                data = chat_json(
                    ollama_url=ollama_url,
                    model=effective_model,
                    system_prompt=sys_p,
                    user_prompt=usr_p,
                    temperature=0.22 if attempt == 0 else 0.1,
                )
                raw_cards = data.get("cards") or []
                if isinstance(raw_cards, list) and raw_cards:
                    break
            except OllamaError as exc:
                last_err = exc
                if exc.status_code in (503, 404, 507):
                    raise GenerationError(exc.message, status_code=exc.status_code) from exc

        if not raw_cards and last_err and len(generated_cards) == 0 and idx == total_segments:
            raise GenerationError(str(last_err), status_code=502)

        for i, item in enumerate(raw_cards):
            fallback_t = target_types[min(i, len(target_types) - 1)]
            normalized = _validate_and_normalize_card(
                item,
                fallback_type=fallback_t,
                default_difficulty=difficulty,
                section=section,
                strict_mode=strict_mode,
            )
            if not normalized:
                continue
            if _is_duplicate_card(normalized["question"], normalized["answer"], generated_cards):
                continue
            generated_cards.append(normalized)

    if len(generated_cards) < num_questions and plan:
        retry_indices = [0, len(plan) // 2, len(plan) - 1]
        for r_idx in retry_indices:
            if len(generated_cards) >= num_questions:
                break
            section, _, _ = plan[r_idx]
            need = min(num_questions - len(generated_cards), max(1, math.ceil((num_questions - len(generated_cards)) / 2)))
            extra_types = [exercise_types[i % len(exercise_types)] for i in range(need)]
            sys_p, usr_p = _build_prompts(
                section=section,
                target_types=extra_types,
                difficulty=difficulty,
                strict_mode=strict_mode,
                avoid_cards=generated_cards,
                course_outline=course_outline,
                blueprint=blueprint,
            )
            try:
                data = chat_json(
                    ollama_url=ollama_url,
                    model=effective_model,
                    system_prompt=sys_p,
                    user_prompt=usr_p,
                    temperature=0.25,
                )
                for i, item in enumerate(data.get("cards") or []):
                    if len(generated_cards) >= num_questions:
                        break
                    normalized = _validate_and_normalize_card(
                        item,
                        fallback_type=extra_types[min(i, len(extra_types) - 1)],
                        default_difficulty=difficulty,
                        section=section,
                        strict_mode=strict_mode,
                    )
                    if normalized and not _is_duplicate_card(
                        normalized["question"], normalized["answer"], generated_cards
                    ):
                        generated_cards.append(normalized)
            except Exception:
                pass

    generated_cards = generated_cards[:num_questions]
    if not generated_cards:
        raise GenerationError(
            "Aucune question fiable et sans ambiguïté n'a pu être générée à partir de ce cours. Vérifiez l'aperçu structuré du document ou essayez un autre modèle.",
            status_code=502,
        )

    now = utc_now_iso()
    deck_title = (title or "").strip() or f"{course['title']} — Deck ({len(generated_cards)} cartes)"

    with get_connection() as conn:
        cursor = conn.execute(
            """
            INSERT INTO decks (course_id, title, exercise_types_json, difficulty, model_used, coverage_info_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                course_id,
                deck_title,
                json.dumps(exercise_types),
                difficulty,
                effective_model,
                json.dumps({**coverage_info, "course_topic": blueprint.get("course_topic", "")}),
                now,
            ),
        )
        deck_id = cursor.lastrowid
        for pos, card in enumerate(generated_cards, start=1):
            conn.execute(
                """
                INSERT INTO cards (
                    deck_id, position, card_type, difficulty, question, answer,
                    choices_json, correct_choice_index, is_true, explanation,
                    source_excerpt, section_label, angle_tag,
                    is_reversible, reverse_question, reverse_answer, status
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'unseen')
                """,
                (
                    deck_id,
                    pos,
                    card["card_type"],
                    card["difficulty"],
                    card["question"],
                    card["answer"],
                    json.dumps(card["choices"]),
                    card["correct_choice_index"],
                    card["is_true"],
                    card["explanation"],
                    card["source_excerpt"],
                    card["section_label"],
                    card["angle_tag"],
                    1 if card["is_reversible"] else 0,
                    card["reverse_question"],
                    card["reverse_answer"],
                ),
            )

    if progress_callback:
        progress_callback(
            {
                "stage": "done",
                "message": f"Deck créé avec {len(generated_cards)} exercices !",
                "completed_segments": total_segments,
                "total_segments": total_segments,
                "cards_generated": len(generated_cards),
                "target_cards": num_questions,
                "deck_id": deck_id,
            }
        )

    return {
        "deck_id": deck_id,
        "course_id": course_id,
        "title": deck_title,
        "cards_count": len(generated_cards),
        "model_used": effective_model,
        "coverage_info": coverage_info,
    }


@dataclass
class GenerationJob:
    job_id: str
    status: str = "running"
    stage: str = "starting"
    message: str = "Initialisation..."
    completed_segments: int = 0
    total_segments: int = 1
    cards_generated: int = 0
    target_cards: int = 0
    deck_id: int | None = None
    result: dict[str, Any] | None = None
    error: str | None = None


_JOBS_LOCK = threading.Lock()
_JOBS: dict[str, GenerationJob] = {}


def start_generation_job(
    course_id: int,
    exercise_types: list[str],
    num_questions: int,
    difficulty: str = "moyen",
    title: str | None = None,
    requested_model: str | None = None,
) -> GenerationJob:
    """Démarre une génération de deck en tâche de fond et retourne son identifiant."""
    job_id = uuid.uuid4().hex[:12]
    job = GenerationJob(job_id=job_id, target_cards=num_questions)
    with _JOBS_LOCK:
        _JOBS[job_id] = job

    def on_progress(info: dict[str, Any]) -> None:
        with _JOBS_LOCK:
            job.stage = info.get("stage", job.stage)
            job.message = info.get("message", job.message)
            job.completed_segments = info.get("completed_segments", job.completed_segments)
            job.total_segments = info.get("total_segments", job.total_segments)
            job.cards_generated = info.get("cards_generated", job.cards_generated)
            job.target_cards = info.get("target_cards", job.target_cards)
            if "deck_id" in info:
                job.deck_id = info["deck_id"]

    def runner() -> None:
        try:
            res = generate_deck_sync(
                course_id=course_id,
                exercise_types=exercise_types,
                num_questions=num_questions,
                difficulty=difficulty,
                title=title,
                requested_model=requested_model,
                progress_callback=on_progress,
            )
            with _JOBS_LOCK:
                job.status = "completed"
                job.stage = "done"
                job.deck_id = res["deck_id"]
                job.result = res
                job.cards_generated = res["cards_count"]
                job.message = f"Deck créé avec {res['cards_count']} exercices !"
        except GenerationError as exc:
            with _JOBS_LOCK:
                job.status = "failed"
                job.stage = "error"
                job.error = exc.message
                job.message = exc.message
        except Exception as exc:
            with _JOBS_LOCK:
                job.status = "failed"
                job.stage = "error"
                job.error = f"Erreur inattendue lors de la génération : {exc}"
                job.message = job.error

    threading.Thread(target=runner, daemon=True).start()
    return job


def get_generation_job(job_id: str) -> dict[str, Any] | None:
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
        if not job:
            return None
        return {
            "job_id": job.job_id,
            "status": job.status,
            "stage": job.stage,
            "message": job.message,
            "completed_segments": job.completed_segments,
            "total_segments": job.total_segments,
            "cards_generated": job.cards_generated,
            "target_cards": job.target_cards,
            "deck_id": job.deck_id,
            "result": job.result,
            "error": job.error,
        }
