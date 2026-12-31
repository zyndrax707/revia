"""Tests de l'intelligence pédagogique, structure des sections, anti-hallucination et cartes réversibles."""

from __future__ import annotations

from unittest.mock import patch

from backend.database import get_connection, utc_now_iso
from backend.services.generator import (
    CourseSection,
    _build_table_reading_aid,
    _is_duplicate_card,
    _validate_and_normalize_card,
    build_coverage_plan,
    generate_deck_sync,
)
from backend.services.ollama_client import parse_llm_json


def test_coverage_plan_spans_entire_document_and_keeps_tables_intact():
    part1 = (
        "# Partie 1 : Thermodynamique\n\n"
        + ("Premier principe : conservation de l'énergie dans tout système fermé.\n\n" * 18)
    )
    table_part = (
        "# Partie 2 : Tableau des grandeurs\n\n"
        "| Grandeur | Unité | Symbole |\n"
        "| --- | --- | --- |\n"
        "| Énergie | Joule | J |\n"
        "| Puissance | Watt | W |\n"
        "| Pression | Pascal | Pa |\n\n"
    )
    part3 = (
        "# Partie 3 : Cycle de Carnot\n\n"
        + ("Le cycle de Carnot fixe le rendement maximal d'une machine thermique.\n\n" * 18)
    )
    full_course = f"{part1}{table_part}{part3}"

    plan, info = build_coverage_plan(
        course_text=full_course,
        num_questions=6,
        exercise_types=["flashcard", "qcm", "true_false"],
    )

    combined_analyzed = "\n".join(sec.text for sec, _, _ in plan)
    assert "conservation de l'énergie" in combined_analyzed
    assert "| Énergie | Joule | J |" in combined_analyzed
    assert "cycle de Carnot" in combined_analyzed
    assert info["coverage_percent"] == 100.0
    assert sum(count for _, count, _ in plan) == 6

    # Vérifier qu'aucun segment ne contient un tableau coupé (en-tête et lignes ensemble)
    for sec, _, _ in plan:
        if "| Grandeur | Unité | Symbole |" in sec.text:
            assert "| Pression | Pascal | Pa |" in sec.text


def test_table_reading_aid_preserves_row_column_links():
    md = "| Année | Événement | Pays |\n| --- | --- | --- |\n| 1929 | Krach boursier | États-Unis |"
    aid = _build_table_reading_aid(md)
    assert "Année = « 1929 »" in aid
    assert "Événement = « Krach boursier »" in aid
    assert "Pays = « États-Unis »" in aid


def test_parse_llm_json_handles_markdown_fences():
    noisy = 'Voici le JSON demandé :\n```json\n{"cards": [{"question": "Q1 ?", "answer": "R1"}]}\n```\nBonne révision.'
    parsed = parse_llm_json(noisy)
    assert len(parsed["cards"]) == 1
    assert parsed["cards"][0]["question"] == "Q1 ?"


def test_strict_grounding_semantic_dedup_and_safe_reversals():
    section = CourseSection(
        index=1,
        total=1,
        label="Partie 1/1",
        text=(
            "La démocratie désigne le pouvoir exercé par le peuple. "
            "En 1957, le traité de Rome institue la Communauté économique européenne (CEE) entre six pays fondateurs. "
            "Le Système solaire compte huit planètes principales."
        ),
    )

    # Carte réversible pertinente et non ambiguë
    rev_card = _validate_and_normalize_card(
        {
            "card_type": "definition",
            "angle_tag": "definition",
            "question": "Que signifie la démocratie selon le cours ?",
            "answer": "Le pouvoir exercé par le peuple.",
            "is_reversible": True,
            "reverse_question": "Quel régime désigne le pouvoir exercé par le peuple ?",
            "reverse_answer": "La démocratie",
            "source_excerpt": "La démocratie désigne le pouvoir exercé par le peuple.",
        },
        fallback_type="definition",
        default_difficulty="moyen",
        section=section,
        strict_mode=True,
    )
    assert rev_card is not None
    assert rev_card["is_reversible"] is True
    assert rev_card["reverse_answer"] == "La démocratie"

    # QCM ne doit JAMAIS être marqué réversible
    qcm_card = _validate_and_normalize_card(
        {
            "card_type": "qcm",
            "question": "En quelle année le traité de Rome a-t-il institué la CEE ?",
            "choices": ["1945", "1957", "1973", "1992"],
            "correct_choice_index": 1,
            "answer": "1957",
            "is_reversible": True,
            "reverse_question": "Que s'est-il passé en 1957 ?",
            "reverse_answer": "Le traité de Rome",
            "source_excerpt": "En 1957, le traité de Rome institue",
        },
        fallback_type="qcm",
        default_difficulty="moyen",
        section=section,
        strict_mode=True,
    )
    assert qcm_card is not None
    assert qcm_card["is_reversible"] is False

    # Réponse numériquement fausse ("Neuf" vs "huit") ou date inventée ("1999" vs "1957") -> REJETÉE même si la question partage des mots du cours
    wrong_num = _validate_and_normalize_card(
        {
            "card_type": "flashcard",
            "question": "Quel est le nombre de planètes principales dans le Système solaire ?",
            "answer": "Neuf",
            "source_excerpt": "Système solaire compte huit planètes principales",
        },
        fallback_type="flashcard",
        default_difficulty="facile",
        section=section,
        strict_mode=True,
    )
    assert wrong_num is None

    wrong_year = _validate_and_normalize_card(
        {
            "card_type": "chronology",
            "question": "Quand le traité de Rome a-t-il été signé ?",
            "answer": "En 1999",
            "source_excerpt": "le traité de Rome institue la Communauté",
        },
        fallback_type="chronology",
        default_difficulty="moyen",
        section=section,
        strict_mode=True,
    )
    assert wrong_year is None

    # Déduplication sémantique (question reformulée sur la même réponse)
    existing = [
        {
            "question": "Combien de planètes principales compte le Système solaire ?",
            "answer": "Huit planètes principales",
        }
    ]
    assert _is_duplicate_card(
        "Quel est le nombre de planètes principales du Système solaire ?",
        "Huit planètes principales",
        existing,
    )


def test_generate_deck_sync_two_phase_with_mocked_ollama(temp_db):
    now = utc_now_iso()
    with get_connection() as conn:
        cur = conn.execute(
            "INSERT INTO courses (title, content, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (
                "Droit constitutionnel",
                (
                    "# La Ve République\n\n"
                    "La Constitution de la Ve République a été adoptée par référendum le 28 septembre 1958 "
                    "et promulguée le 4 octobre 1958.\n\n"
                    "Le Conseil constitutionnel veille à la régularité des élections nationales et au contrôle de constitutionnalité des lois."
                ),
                now,
                now,
            ),
        )
        course_id = cur.lastrowid

    fake_status = {
        "installed": True,
        "running": True,
        "model_available": True,
        "effective_model": "qwen2.5:3b",
        "models": [{"name": "qwen2.5:3b"}],
        "status_message": "OK",
    }

    fake_blueprint = {
        "course_topic": "Institutions de la Ve République",
        "academic_level": "Université",
        "key_notions": ["Promulgation Constitution -> 4 octobre 1958", "Conseil constitutionnel -> contrôle de constitutionnalité"],
        "ambiguous_or_skip": [],
    }
    fake_llm_cards = {
        "cards": [
            {
                "card_type": "chronology",
                "angle_tag": "date",
                "difficulty": "moyen",
                "question": "Quand la Constitution de la Ve République a-t-elle été promulguée ?",
                "answer": "Le 4 octobre 1958",
                "is_reversible": False,
                "explanation": "Adoptée le 28 septembre 1958, elle est promulguée le 4 octobre 1958.",
                "source_excerpt": "promulguée le 4 octobre 1958",
            },
            {
                "card_type": "definition",
                "angle_tag": "relation",
                "difficulty": "facile",
                "question": "Quel est le rôle du Conseil constitutionnel selon le cours ?",
                "answer": "Veiller à la régularité des élections nationales et au contrôle de constitutionnalité des lois.",
                "is_reversible": True,
                "reverse_question": "Quelle institution veille à la régularité des élections nationales et au contrôle de constitutionnalité des lois ?",
                "reverse_answer": "Le Conseil constitutionnel",
                "source_excerpt": "Conseil constitutionnel veille à la régularité",
            },
        ]
    }

    with patch("backend.services.generator.get_ollama_status", return_value=fake_status), patch(
        "backend.services.generator.chat_json", side_effect=[fake_blueprint, fake_llm_cards]
    ):
        res = generate_deck_sync(
            course_id=course_id,
            exercise_types=["chronology", "definition"],
            num_questions=2,
            difficulty="moyen",
        )

    assert res["cards_count"] == 2
    with get_connection() as conn:
        cards = conn.execute(
            "SELECT * FROM cards WHERE deck_id = ? ORDER BY position", (res["deck_id"],)
        ).fetchall()
        assert len(cards) == 2
        assert cards[1]["is_reversible"] == 1
        assert "Conseil constitutionnel" in cards[1]["reverse_answer"]
