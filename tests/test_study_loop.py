"""Tests de la boucle de révision jusqu'à 100 % et de la reprise après interruption."""

from __future__ import annotations

import pytest

from backend.database import get_connection, utc_now_iso
from backend.services.stats_service import get_dashboard_stats
from backend.services.study_engine import (
    StudyError,
    start_or_resume_session,
    submit_answer,
    update_session_timer,
)


def _seed_deck(num_cards: int = 5) -> int:
    now = utc_now_iso()
    with get_connection() as conn:
        c_cur = conn.execute(
            "INSERT INTO courses (title, content, created_at, updated_at) VALUES (?, ?, ?, ?)",
            ("Cours de test", "Contenu de cours complet.", now, now),
        )
        d_cur = conn.execute(
            "INSERT INTO decks (course_id, title, created_at) VALUES (?, ?, ?)",
            (c_cur.lastrowid, "Deck Test 100%", now),
        )
        deck_id = d_cur.lastrowid
        for i in range(1, num_cards + 1):
            conn.execute(
                """
                INSERT INTO cards (deck_id, position, card_type, difficulty, question, answer)
                VALUES (?, ?, 'flashcard', 'moyen', ?, ?)
                """,
                (deck_id, i, f"Question {i}", f"Réponse {i}"),
            )
    return deck_id


def test_repetition_until_100_percent_and_no_redundant_cards(temp_db):
    deck_id = _seed_deck(5)
    session = start_or_resume_session(deck_id, mode="full")
    sid = session["session_id"]

    assert session["round_number"] == 1
    assert session["total_cards"] == 5
    assert session["remaining_in_round"] == 5

    # Manche 1 : C1 ✓, C2 ✕, C3 ✓, C4 ✕, C5 ✓
    outcomes_r1 = [True, False, True, False, True]
    failed_ids_r1 = []
    for knew in outcomes_r1:
        card = session["current_card"]
        if not knew:
            failed_ids_r1.append(card["id"])
        session = submit_answer(sid, card["id"], knew_it=knew, elapsed_seconds=12)

    # Fin manche 1 -> passage manche 2 avec UNIQUEMENT les 2 cartes ratées
    assert session["status"] == "in_progress"
    assert session["round_number"] == 2
    assert session["remaining_in_round"] == 2
    assert session["mastered_count"] == 3
    assert session["round_transition"] == {
        "finished_round": 1,
        "next_round": 2,
        "cards_to_repeat": 2,
    }

    # Vérifier que la manche 2 ne contient que les cartes ratées
    seen_r2 = []
    # 1ère carte de manche 2 réussie, 2ème carte de manche 2 encore ratée
    c_r2_a = session["current_card"]
    seen_r2.append(c_r2_a["id"])
    session = submit_answer(sid, c_r2_a["id"], knew_it=True, elapsed_seconds=20)

    c_r2_b = session["current_card"]
    seen_r2.append(c_r2_b["id"])
    session = submit_answer(sid, c_r2_b["id"], knew_it=False, elapsed_seconds=25)

    assert set(seen_r2) == set(failed_ids_r1)
    assert session["round_number"] == 3
    assert session["remaining_in_round"] == 1
    assert session["mastered_count"] == 4
    assert session["current_card"]["id"] == c_r2_b["id"]

    # Manche 3 : validation finale de la dernière carte
    session = submit_answer(sid, c_r2_b["id"], knew_it=True, elapsed_seconds=32)
    assert session["status"] == "completed"
    assert session["mastered_count"] == 5
    assert session["progress_percent"] == 100.0
    assert session["elapsed_seconds"] == 32
    assert session["first_try_correct_count"] == 3
    assert session["first_try_wrong_count"] == 2

    # Vérifier les stats globales persistantes
    stats = get_dashboard_stats()
    assert stats["summary"]["mastered_cards"] == 5
    assert stats["summary"]["to_review_cards"] == 0
    assert stats["summary"]["total_study_seconds"] == 32
    assert len(stats["frequent_errors"]) == 2


def test_resume_interrupted_session_and_errors_only_mode(temp_db):
    deck_id = _seed_deck(4)
    s = start_or_resume_session(deck_id, mode="full")
    sid = s["session_id"]

    # Valider 1ère carte, rater 2ème carte, puis "fermer le navigateur"
    c1 = s["current_card"]
    s = submit_answer(sid, c1["id"], knew_it=True, elapsed_seconds=10)
    c2 = s["current_card"]
    s = submit_answer(sid, c2["id"], knew_it=False, elapsed_seconds=18)
    update_session_timer(sid, 22)

    # Reprise après redémarrage
    resumed = start_or_resume_session(deck_id, mode="resume")
    assert resumed["session_id"] == sid
    assert resumed["round_number"] == 1
    assert resumed["remaining_in_round"] == 2
    assert resumed["error_pile_count"] == 1
    assert resumed["mastered_count"] == 1
    assert resumed["elapsed_seconds"] == 22

    # Relancer uniquement les erreurs (seule c2 a status='to_review')
    err_session = start_or_resume_session(deck_id, mode="errors_only")
    assert err_session["total_cards"] == 1
    assert err_session["current_card"]["id"] == c2["id"]
    done = submit_answer(err_session["session_id"], c2["id"], knew_it=True, elapsed_seconds=5)
    assert done["status"] == "completed"

    # Vérifier qu'une erreur explicite est levée si un deck sans aucune erreur ni historique d'erreur est relancé en errors_only
    clean_deck = _seed_deck(2)
    with pytest.raises(StudyError, match="Aucune carte à revoir"):
        start_or_resume_session(clean_deck, mode="errors_only")


def test_smart_bidirectional_flip_on_repeat(temp_db):
    now = utc_now_iso()
    with get_connection() as conn:
        c_id = conn.execute(
            "INSERT INTO courses (title, content, created_at, updated_at) VALUES (?, ?, ?, ?)",
            ("Philosophie politique", "La démocratie désigne le pouvoir du peuple.", now, now),
        ).lastrowid
        d_id = conn.execute(
            "INSERT INTO decks (course_id, title, created_at) VALUES (?, ?, ?)",
            (c_id, "Deck Réversible", now),
        ).lastrowid
        conn.execute(
            """
            INSERT INTO cards (
                deck_id, position, card_type, difficulty, question, answer,
                angle_tag, is_reversible, reverse_question, reverse_answer
            )
            VALUES (?, 1, 'definition', 'facile', ?, ?, 'definition', 1, ?, ?)
            """,
            (
                d_id,
                "Que signifie la démocratie ?",
                "Le pouvoir du peuple",
                "Quel régime désigne le pouvoir du peuple ?",
                "La démocratie",
            ),
        )

    # Manche 1 : angle initial
    s = start_or_resume_session(d_id, mode="full")
    assert s["current_card"]["question"] == "Que signifie la démocratie ?"
    assert s["current_card"]["answer"] == "Le pouvoir du peuple"
    assert s["current_card"]["is_reversed_presentation"] is False

    # L'utilisateur marque À revoir -> Manche 2 doit inverser intelligemment la carte
    s2 = submit_answer(s["session_id"], s["current_card"]["id"], knew_it=False, elapsed_seconds=5)
    assert s2["round_number"] == 2
    assert s2["current_card"]["is_reversed_presentation"] is True
    assert s2["current_card"]["question"] == "Quel régime désigne le pouvoir du peuple ?"
    assert s2["current_card"]["answer"] == "La démocratie"

    # S'il la rate encore en Manche 2 -> Manche 3 repasse à l'angle initial
    s3 = submit_answer(s2["session_id"], s2["current_card"]["id"], knew_it=False, elapsed_seconds=10)
    assert s3["round_number"] == 3
    assert s3["current_card"]["is_reversed_presentation"] is False
    assert s3["current_card"]["question"] == "Que signifie la démocratie ?"

    # Validation finale à 100 %
    done = submit_answer(s3["session_id"], s3["current_card"]["id"], knew_it=True, elapsed_seconds=14)
    assert done["status"] == "completed"
    assert done["progress_percent"] == 100.0
