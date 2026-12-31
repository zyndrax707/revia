"""Calcul des statistiques de révision à partir de SQLite."""

from __future__ import annotations

import json
from typing import Any

from backend.database import get_connection


def get_dashboard_stats() -> dict[str, Any]:
    """Retourne l'ensemble des métriques pour le tableau de bord et l'accueil."""
    with get_connection() as conn:
        card_counts = conn.execute(
            """
            SELECT
                COUNT(*) AS total_cards,
                SUM(CASE WHEN status = 'mastered' THEN 1 ELSE 0 END) AS mastered_cards,
                SUM(CASE WHEN status = 'to_review' THEN 1 ELSE 0 END) AS to_review_cards,
                SUM(CASE WHEN status = 'unseen' THEN 1 ELSE 0 END) AS unseen_cards
            FROM cards
            """
        ).fetchone()

        total_cards = card_counts["total_cards"] or 0
        mastered_cards = card_counts["mastered_cards"] or 0
        to_review_cards = card_counts["to_review_cards"] or 0
        unseen_cards = card_counts["unseen_cards"] or 0

        review_agg = conn.execute(
            """
            SELECT
                COUNT(*) AS total_attempts,
                SUM(CASE WHEN knew_it = 1 THEN 1 ELSE 0 END) AS total_correct
            FROM review_logs
            """
        ).fetchone()

        total_attempts = review_agg["total_attempts"] or 0
        total_correct = review_agg["total_correct"] or 0
        success_rate = (
            round((total_correct / total_attempts) * 100, 1)
            if total_attempts > 0
            else 0.0
        )
        mastery_rate = (
            round((mastered_cards / total_cards) * 100, 1)
            if total_cards > 0
            else 0.0
        )

        time_agg = conn.execute(
            """
            SELECT
                COALESCE(SUM(elapsed_seconds), 0) AS total_seconds,
                COUNT(*) AS total_sessions,
                SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) AS completed_sessions
            FROM study_sessions
            """
        ).fetchone()

        course_count = conn.execute("SELECT COUNT(*) AS cnt FROM courses").fetchone()["cnt"]
        deck_count = conn.execute("SELECT COUNT(*) AS cnt FROM decks").fetchone()["cnt"]

        # Historique des sessions
        session_rows = conn.execute(
            """
            SELECT s.*, d.title AS deck_title, c.id AS course_id, c.title AS course_title
            FROM study_sessions s
            JOIN decks d ON d.id = s.deck_id
            JOIN courses c ON c.id = d.course_id
            ORDER BY s.updated_at DESC, s.id DESC
            LIMIT 40
            """
        ).fetchall()

        sessions_history = []
        for s in session_rows:
            mastered_in_session = len(json.loads(s["mastered_ids_json"] or "[]"))
            attempts = s["attempts_count"]
            correct = s["correct_attempts"]
            acc = round((correct / attempts) * 100, 1) if attempts > 0 else 0.0
            sessions_history.append(
                {
                    "id": s["id"],
                    "deck_id": s["deck_id"],
                    "deck_title": s["deck_title"],
                    "course_id": s["course_id"],
                    "course_title": s["course_title"],
                    "mode": s["mode"],
                    "status": s["status"],
                    "round_number": s["round_number"],
                    "total_cards": s["total_cards"],
                    "mastered_count": mastered_in_session,
                    "attempts_count": attempts,
                    "correct_attempts": correct,
                    "accuracy_percent": acc,
                    "elapsed_seconds": s["elapsed_seconds"],
                    "started_at": s["started_at"],
                    "updated_at": s["updated_at"],
                    "completed_at": s["completed_at"],
                }
            )

        # Progression par cours
        course_rows = conn.execute(
            """
            SELECT
                c.id,
                c.title,
                c.folder_id,
                f.name AS folder_name,
                f.color AS folder_color,
                COUNT(DISTINCT d.id) AS deck_count,
                COUNT(ca.id) AS total_cards,
                SUM(CASE WHEN ca.status = 'mastered' THEN 1 ELSE 0 END) AS mastered_cards,
                SUM(CASE WHEN ca.status = 'to_review' THEN 1 ELSE 0 END) AS to_review_cards,
                MAX(ca.last_reviewed_at) AS last_reviewed_at
            FROM courses c
            LEFT JOIN folders f ON f.id = c.folder_id
            LEFT JOIN decks d ON d.course_id = c.id
            LEFT JOIN cards ca ON ca.deck_id = d.id
            GROUP BY c.id
            ORDER BY c.updated_at DESC
            """
        ).fetchall()

        course_progress = []
        for row in course_rows:
            c_total = row["total_cards"] or 0
            c_mastered = row["mastered_cards"] or 0
            c_to_review = row["to_review_cards"] or 0
            c_percent = round((c_mastered / c_total) * 100, 1) if c_total > 0 else 0.0

            time_row = conn.execute(
                """
                SELECT COALESCE(SUM(s.elapsed_seconds), 0) AS sec
                FROM study_sessions s
                JOIN decks d ON d.id = s.deck_id
                WHERE d.course_id = ?
                """,
                (row["id"],),
            ).fetchone()

            course_progress.append(
                {
                    "course_id": row["id"],
                    "title": row["title"],
                    "folder_id": row["folder_id"],
                    "folder_name": row["folder_name"],
                    "folder_color": row["folder_color"],
                    "deck_count": row["deck_count"] or 0,
                    "total_cards": c_total,
                    "mastered_cards": c_mastered,
                    "to_review_cards": c_to_review,
                    "progress_percent": c_percent,
                    "study_seconds": time_row["sec"] if time_row else 0,
                    "last_reviewed_at": row["last_reviewed_at"],
                }
            )

        # Erreurs fréquentes
        error_rows = conn.execute(
            """
            SELECT
                ca.id,
                ca.deck_id,
                ca.card_type,
                ca.difficulty,
                ca.question,
                ca.answer,
                ca.status,
                ca.error_count,
                ca.correct_count,
                ca.last_reviewed_at,
                d.title AS deck_title,
                c.id AS course_id,
                c.title AS course_title
            FROM cards ca
            JOIN decks d ON d.id = ca.deck_id
            JOIN courses c ON c.id = d.course_id
            WHERE ca.error_count > 0
            ORDER BY ca.error_count DESC,
                     CASE WHEN ca.status = 'to_review' THEN 0 ELSE 1 END,
                     ca.last_reviewed_at DESC
            LIMIT 25
            """
        ).fetchall()

        frequent_errors = [dict(r) for r in error_rows]

        return {
            "summary": {
                "total_courses": course_count,
                "total_decks": deck_count,
                "total_cards": total_cards,
                "mastered_cards": mastered_cards,
                "to_review_cards": to_review_cards,
                "unseen_cards": unseen_cards,
                "mastery_rate_percent": mastery_rate,
                "success_rate_percent": success_rate,
                "total_attempts": total_attempts,
                "total_correct": total_correct,
                "total_study_seconds": time_agg["total_seconds"] or 0,
                "total_sessions": time_agg["total_sessions"] or 0,
                "completed_sessions": time_agg["completed_sessions"] or 0,
            },
            "course_progress": course_progress,
            "sessions_history": sessions_history,
            "frequent_errors": frequent_errors,
        }
