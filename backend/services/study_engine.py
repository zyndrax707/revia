"""Moteur de révision StudyAI avec boucle de répétition jusqu'à 100 % et cartes recto-verso intelligentes."""

from __future__ import annotations

import json
import random
from typing import Any

from backend.database import get_connection, utc_now_iso


class StudyError(Exception):
    """Erreur métier du moteur de révision."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _should_present_reversed(
    row: Any,
    round_number: int,
    mode: str,
) -> bool:
    """
    Détermine de manière pédagogique quand inverser une carte réversible :
    - Jamais pour QCM / Vrai-Faux ni si la formulation inversée est absente.
    - Lorsqu'une notion revient (manches de rattrapage paires, mode erreurs uniquement,
      ou révision ultérieure d'un deck déjà pratiqué), alterne vers l'angle inversé.
    """
    keys = row.keys()
    is_rev = bool(row["is_reversible"]) if "is_reversible" in keys else False
    rev_q = (row["reverse_question"] or "").strip() if "reverse_question" in keys else ""
    rev_a = (row["reverse_answer"] or "").strip() if "reverse_answer" in keys else ""
    if not is_rev or not rev_q or not rev_a:
        return False
    if row["card_type"] in ("qcm", "true_false"):
        return False

    if round_number >= 2:
        # Manche 2 -> inversé, Manche 3 -> normal, Manche 4 -> inversé...
        return round_number % 2 == 0

    if mode == "errors_only":
        # En mode ciblé sur les erreurs, on varie l'angle dès le premier passage sur les répétitions impaires
        return (row["error_count"] % 2) == 1

    # En manche 1 d'un deck complet déjà révisé précédemment, alterner si déjà vu un nombre impair de fois
    prior_reviews = (row["correct_count"] or 0) + (row["error_count"] or 0)
    return prior_reviews > 0 and (prior_reviews % 2 == 1)


def _serialize_card(
    row: Any,
    round_number: int = 1,
    mode: str = "full",
) -> dict[str, Any]:
    keys = row.keys()
    use_reversed = _should_present_reversed(row, round_number=round_number, mode=mode)
    question = row["reverse_question"] if use_reversed else row["question"]
    answer = row["reverse_answer"] if use_reversed else row["answer"]

    return {
        "id": row["id"],
        "deck_id": row["deck_id"],
        "position": row["position"],
        "card_type": row["card_type"],
        "difficulty": row["difficulty"],
        "question": question,
        "answer": answer,
        "canonical_question": row["question"],
        "canonical_answer": row["answer"],
        "is_reversed_presentation": use_reversed,
        "is_reversible": bool(row["is_reversible"]) if "is_reversible" in keys else False,
        "angle_tag": row["angle_tag"] if "angle_tag" in keys else "",
        "choices": json.loads(row["choices_json"] or "[]"),
        "correct_choice_index": row["correct_choice_index"],
        "is_true": None if row["is_true"] is None else bool(row["is_true"]),
        "explanation": row["explanation"] or "",
        "source_excerpt": row["source_excerpt"] or "",
        "section_label": row["section_label"] or "",
        "status": row["status"],
        "correct_count": row["correct_count"],
        "error_count": row["error_count"],
        "last_reviewed_at": row["last_reviewed_at"],
    }


def _build_session_payload(
    conn: Any,
    session_row: Any,
    round_transition: dict[str, Any] | None = None,
) -> dict[str, Any]:
    current_queue: list[int] = json.loads(session_row["current_queue_json"] or "[]")
    error_pile: list[int] = json.loads(session_row["error_pile_json"] or "[]")
    mastered_ids: list[int] = json.loads(session_row["mastered_ids_json"] or "[]")
    first_try_correct: list[int] = json.loads(
        session_row["first_try_correct_ids_json"] or "[]"
    )
    first_try_wrong: list[int] = json.loads(
        session_row["first_try_wrong_ids_json"] or "[]"
    )

    deck_row = conn.execute(
        """
        SELECT d.id, d.title, d.course_id, d.difficulty, d.model_used,
               c.title AS course_title
        FROM decks d
        JOIN courses c ON c.id = d.course_id
        WHERE d.id = ?
        """,
        (session_row["deck_id"],),
    ).fetchone()

    current_card = None
    if session_row["status"] == "in_progress" and current_queue:
        card_row = conn.execute(
            "SELECT * FROM cards WHERE id = ?", (current_queue[0],)
        ).fetchone()
        if card_row:
            current_card = _serialize_card(
                card_row,
                round_number=session_row["round_number"],
                mode=session_row["mode"],
            )

    total_cards = session_row["total_cards"]
    mastered_count = len(mastered_ids)
    progress_percent = (
        round((mastered_count / total_cards) * 100, 1) if total_cards > 0 else 100.0
    )

    attempts = session_row["attempts_count"]
    correct_attempts = session_row["correct_attempts"]
    accuracy_percent = (
        round((correct_attempts / attempts) * 100, 1) if attempts > 0 else 0.0
    )

    if session_row["round_number"] == 1:
        round_done = len(mastered_ids) + len(error_pile)
        round_total = len(current_queue) + round_done
    else:
        logs_in_round = conn.execute(
            """
            SELECT COUNT(*) AS cnt FROM review_logs
            WHERE session_id = ? AND round_number = ?
            """,
            (session_row["id"], session_row["round_number"]),
        ).fetchone()["cnt"]
        round_done = logs_in_round
        round_total = len(current_queue) + round_done

    return {
        "session_id": session_row["id"],
        "deck_id": session_row["deck_id"],
        "deck_title": deck_row["title"] if deck_row else "",
        "course_id": deck_row["course_id"] if deck_row else None,
        "course_title": deck_row["course_title"] if deck_row else "",
        "mode": session_row["mode"],
        "status": session_row["status"],
        "round_number": session_row["round_number"],
        "total_cards": total_cards,
        "mastered_count": mastered_count,
        "remaining_in_round": len(current_queue),
        "round_done": round_done,
        "round_total": round_total,
        "error_pile_count": len(error_pile),
        "progress_percent": progress_percent,
        "attempts_count": attempts,
        "correct_attempts": correct_attempts,
        "accuracy_percent": accuracy_percent,
        "first_try_correct_count": len(first_try_correct),
        "first_try_wrong_count": len(first_try_wrong),
        "elapsed_seconds": session_row["elapsed_seconds"],
        "started_at": session_row["started_at"],
        "updated_at": session_row["updated_at"],
        "completed_at": session_row["completed_at"],
        "current_card": current_card,
        "round_transition": round_transition,
    }


def start_or_resume_session(
    deck_id: int,
    mode: str = "full",
    shuffle: bool = False,
) -> dict[str, Any]:
    """Démarre une nouvelle session ou reprend une session interrompue."""
    with get_connection() as conn:
        deck = conn.execute("SELECT * FROM decks WHERE id = ?", (deck_id,)).fetchone()
        if not deck:
            raise StudyError("Deck introuvable.", status_code=404)

        if mode == "resume":
            existing = conn.execute(
                """
                SELECT * FROM study_sessions
                WHERE deck_id = ? AND status = 'in_progress'
                ORDER BY updated_at DESC, id DESC
                LIMIT 1
                """,
                (deck_id,),
            ).fetchone()
            if not existing:
                raise StudyError(
                    "Aucune session interrompue à reprendre pour ce deck.",
                    status_code=404,
                )
            queue = json.loads(existing["current_queue_json"] or "[]")
            error_pile = json.loads(existing["error_pile_json"] or "[]")
            if not queue:
                now = utc_now_iso()
                if error_pile:
                    next_round = existing["round_number"] + 1
                    conn.execute(
                        """
                        UPDATE study_sessions
                        SET round_number = ?, current_queue_json = ?, error_pile_json = '[]', updated_at = ?
                        WHERE id = ?
                        """,
                        (next_round, json.dumps(error_pile), now, existing["id"]),
                    )
                else:
                    conn.execute(
                        """
                        UPDATE study_sessions
                        SET status = 'completed', completed_at = ?, updated_at = ?
                        WHERE id = ?
                        """,
                        (now, now, existing["id"]),
                    )
                existing = conn.execute(
                    "SELECT * FROM study_sessions WHERE id = ?", (existing["id"],)
                ).fetchone()
            return _build_session_payload(conn, existing)

        cards = conn.execute(
            "SELECT * FROM cards WHERE deck_id = ? ORDER BY position ASC, id ASC",
            (deck_id,),
        ).fetchall()
        if not cards:
            raise StudyError("Ce deck ne contient aucune carte.", status_code=400)

        if mode == "errors_only":
            to_review = [c["id"] for c in cards if c["status"] == "to_review"]
            if not to_review:
                to_review = [c["id"] for c in cards if c["error_count"] > 0]
            if not to_review:
                raise StudyError(
                    "Aucune carte à revoir dans ce deck : toutes les cartes sont maîtrisées sans erreur.",
                    status_code=400,
                )
            selected_ids = to_review
        elif mode == "full":
            selected_ids = [c["id"] for c in cards]
            conn.execute(
                "UPDATE cards SET status = 'unseen' WHERE deck_id = ?",
                (deck_id,),
            )
        else:
            raise StudyError(f"Mode de révision invalide : {mode}", status_code=400)

        if shuffle and len(selected_ids) > 1:
            random.shuffle(selected_ids)

        now = utc_now_iso()
        conn.execute(
            """
            UPDATE study_sessions
            SET status = 'abandoned', updated_at = ?
            WHERE deck_id = ? AND status = 'in_progress'
            """,
            (now, deck_id),
        )

        cursor = conn.execute(
            """
            INSERT INTO study_sessions (
                deck_id, mode, status, round_number, total_cards,
                current_queue_json, error_pile_json, mastered_ids_json,
                first_try_correct_ids_json, first_try_wrong_ids_json,
                attempts_count, correct_attempts, elapsed_seconds,
                started_at, updated_at
            )
            VALUES (?, ?, 'in_progress', 1, ?, ?, '[]', '[]', '[]', '[]', 0, 0, 0, ?, ?)
            """,
            (deck_id, mode, len(selected_ids), json.dumps(selected_ids), now, now),
        )
        session_id = cursor.lastrowid
        session_row = conn.execute(
            "SELECT * FROM study_sessions WHERE id = ?", (session_id,)
        ).fetchone()
        return _build_session_payload(conn, session_row)


def get_session(session_id: int) -> dict[str, Any]:
    """Récupère l'état complet d'une session."""
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM study_sessions WHERE id = ?", (session_id,)
        ).fetchone()
        if not row:
            raise StudyError("Session de révision introuvable.", status_code=404)
        return _build_session_payload(conn, row)


def submit_answer(
    session_id: int,
    card_id: int,
    knew_it: bool,
    elapsed_seconds: int | None = None,
) -> dict[str, Any]:
    """Enregistre la validation d'une carte et gère la pile d'erreurs + passages de manche."""
    with get_connection() as conn:
        session = conn.execute(
            "SELECT * FROM study_sessions WHERE id = ?", (session_id,)
        ).fetchone()
        if not session:
            raise StudyError("Session de révision introuvable.", status_code=404)
        if session["status"] != "in_progress":
            raise StudyError(
                "Cette session est déjà terminée ou abandonnée.",
                status_code=400,
            )

        current_queue: list[int] = json.loads(session["current_queue_json"] or "[]")
        error_pile: list[int] = json.loads(session["error_pile_json"] or "[]")
        mastered_ids: list[int] = json.loads(session["mastered_ids_json"] or "[]")
        first_try_correct: list[int] = json.loads(
            session["first_try_correct_ids_json"] or "[]"
        )
        first_try_wrong: list[int] = json.loads(
            session["first_try_wrong_ids_json"] or "[]"
        )

        if card_id not in current_queue:
            raise StudyError(
                "Cette carte ne fait plus partie de la file courante.",
                status_code=400,
            )

        current_queue.remove(card_id)
        now = utc_now_iso()
        round_number = session["round_number"]

        conn.execute(
            """
            INSERT INTO review_logs (session_id, deck_id, card_id, round_number, knew_it, reviewed_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (session_id, session["deck_id"], card_id, round_number, 1 if knew_it else 0, now),
        )

        if round_number == 1:
            if knew_it and card_id not in first_try_correct:
                first_try_correct.append(card_id)
            elif not knew_it and card_id not in first_try_wrong:
                first_try_wrong.append(card_id)

        attempts_count = session["attempts_count"] + 1
        correct_attempts = session["correct_attempts"]

        if knew_it:
            correct_attempts += 1
            if card_id not in mastered_ids:
                mastered_ids.append(card_id)
            conn.execute(
                """
                UPDATE cards
                SET status = 'mastered',
                    correct_count = correct_count + 1,
                    last_reviewed_at = ?
                WHERE id = ?
                """,
                (now, card_id),
            )
        else:
            if card_id not in error_pile:
                error_pile.append(card_id)
            conn.execute(
                """
                UPDATE cards
                SET status = 'to_review',
                    error_count = error_count + 1,
                    last_reviewed_at = ?
                WHERE id = ?
                """,
                (now, card_id),
            )

        new_elapsed = session["elapsed_seconds"]
        if elapsed_seconds is not None:
            new_elapsed = max(new_elapsed, elapsed_seconds)

        new_status = "in_progress"
        completed_at = None
        round_transition = None

        if len(current_queue) == 0:
            if len(error_pile) > 0:
                finished_round = round_number
                round_number += 1
                next_queue = list(error_pile)
                if len(next_queue) > 2:
                    random.shuffle(next_queue)
                current_queue = next_queue
                error_pile = []
                round_transition = {
                    "finished_round": finished_round,
                    "next_round": round_number,
                    "cards_to_repeat": len(current_queue),
                }
            else:
                new_status = "completed"
                completed_at = now

        conn.execute(
            """
            UPDATE study_sessions
            SET status = ?,
                round_number = ?,
                current_queue_json = ?,
                error_pile_json = ?,
                mastered_ids_json = ?,
                first_try_correct_ids_json = ?,
                first_try_wrong_ids_json = ?,
                attempts_count = ?,
                correct_attempts = ?,
                elapsed_seconds = ?,
                updated_at = ?,
                completed_at = ?
            WHERE id = ?
            """,
            (
                new_status,
                round_number,
                json.dumps(current_queue),
                json.dumps(error_pile),
                json.dumps(mastered_ids),
                json.dumps(first_try_correct),
                json.dumps(first_try_wrong),
                attempts_count,
                correct_attempts,
                new_elapsed,
                now,
                completed_at,
                session_id,
            ),
        )

        updated = conn.execute(
            "SELECT * FROM study_sessions WHERE id = ?", (session_id,)
        ).fetchone()
        return _build_session_payload(conn, updated, round_transition=round_transition)


def update_session_timer(session_id: int, elapsed_seconds: int) -> dict[str, Any]:
    """Sauvegarde le temps écoulé de la session dans SQLite."""
    with get_connection() as conn:
        session = conn.execute(
            "SELECT id, elapsed_seconds, status FROM study_sessions WHERE id = ?",
            (session_id,),
        ).fetchone()
        if not session:
            raise StudyError("Session introuvable.", status_code=404)
        new_elapsed = max(session["elapsed_seconds"], elapsed_seconds)
        now = utc_now_iso()
        conn.execute(
            """
            UPDATE study_sessions
            SET elapsed_seconds = ?, updated_at = ?
            WHERE id = ?
            """,
            (new_elapsed, now, session_id),
        )
        return {"session_id": session_id, "elapsed_seconds": new_elapsed}


def list_active_sessions() -> list[dict[str, Any]]:
    """Retourne les sessions interrompues / en cours."""
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT * FROM study_sessions
            WHERE status = 'in_progress'
            ORDER BY updated_at DESC, id DESC
            """
        ).fetchall()
        return [_build_session_payload(conn, row) for row in rows]
