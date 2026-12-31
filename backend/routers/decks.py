"""Routes API pour la génération IA et la gestion des decks et cartes."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, HTTPException

from backend.database import get_connection
from backend.schemas import CardUpdate, DeckGenerateRequest, DeckUpdate
from backend.services.generator import get_generation_job, start_generation_job
from backend.services.ollama_client import get_ollama_status

router = APIRouter(prefix="/api/decks", tags=["decks"])


def _serialize_deck_summary(row: Any) -> dict[str, Any]:
    total = row["total_cards"] or 0
    mastered = row["mastered_cards"] or 0
    return {
        "id": row["id"],
        "course_id": row["course_id"],
        "course_title": row["course_title"],
        "folder_name": row["folder_name"],
        "folder_color": row["folder_color"],
        "title": row["title"],
        "exercise_types": json.loads(row["exercise_types_json"] or "[]"),
        "difficulty": row["difficulty"],
        "model_used": row["model_used"],
        "coverage_info": json.loads(row["coverage_info_json"] or "{}"),
        "total_cards": total,
        "mastered_cards": mastered,
        "to_review_cards": row["to_review_cards"] or 0,
        "unseen_cards": row["unseen_cards"] or 0 if "unseen_cards" in row.keys() else 0,
        "error_history_cards": row["error_history_cards"] or 0,
        "progress_percent": round((mastered / total) * 100, 1) if total else 0.0,
        "active_session_id": row["active_session_id"],
        "active_session_round": row["active_session_round"],
        "created_at": row["created_at"],
    }


@router.get("")
def list_decks():
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT
                d.*,
                c.title AS course_title,
                f.name AS folder_name,
                f.color AS folder_color,
                COUNT(ca.id) AS total_cards,
                SUM(CASE WHEN ca.status = 'mastered' THEN 1 ELSE 0 END) AS mastered_cards,
                SUM(CASE WHEN ca.status = 'to_review' THEN 1 ELSE 0 END) AS to_review_cards,
                SUM(CASE WHEN ca.status = 'unseen' THEN 1 ELSE 0 END) AS unseen_cards,
                SUM(CASE WHEN ca.error_count > 0 THEN 1 ELSE 0 END) AS error_history_cards,
                (
                    SELECT s.id FROM study_sessions s
                    WHERE s.deck_id = d.id AND s.status = 'in_progress'
                    ORDER BY s.updated_at DESC, s.id DESC LIMIT 1
                ) AS active_session_id,
                (
                    SELECT s.round_number FROM study_sessions s
                    WHERE s.deck_id = d.id AND s.status = 'in_progress'
                    ORDER BY s.updated_at DESC, s.id DESC LIMIT 1
                ) AS active_session_round
            FROM decks d
            JOIN courses c ON c.id = d.course_id
            LEFT JOIN folders f ON f.id = c.folder_id
            LEFT JOIN cards ca ON ca.deck_id = d.id
            GROUP BY d.id
            ORDER BY d.created_at DESC, d.id DESC
            """
        ).fetchall()
        return {"decks": [_serialize_deck_summary(r) for r in rows]}


@router.post("/generate", status_code=202)
def generate_deck(payload: DeckGenerateRequest):
    """Démarre une génération asynchrone de deck après vérification du cours et d'Ollama."""
    with get_connection() as conn:
        course = conn.execute(
            "SELECT id, content FROM courses WHERE id = ?", (payload.course_id,)
        ).fetchone()
        if not course:
            raise HTTPException(status_code=404, detail="Cours introuvable.")
        if not (course["content"] or "").strip():
            raise HTTPException(status_code=400, detail="Le cours sélectionné est vide.")

        rows = conn.execute("SELECT key, value FROM settings").fetchall()
        settings = {r["key"]: r["value"] for r in rows}

    ollama_url = settings.get("ollama_url", "http://127.0.0.1:11434")
    model = (payload.model or settings.get("ollama_model") or "").strip()
    status = get_ollama_status(ollama_url, model)
    if not status["running"]:
        raise HTTPException(
            status_code=503,
            detail="Ollama n'est pas lancé. Vérifiez et démarrez Ollama dans Paramètres.",
        )
    if not status["model_available"]:
        raise HTTPException(
            status_code=400,
            detail=status["status_message"],
        )

    job = start_generation_job(
        course_id=payload.course_id,
        exercise_types=payload.exercise_types,
        num_questions=payload.num_questions,
        difficulty=payload.difficulty,
        title=payload.title,
        requested_model=payload.model,
    )
    return {"job_id": job.job_id, "status": job.status}


@router.get("/jobs/{job_id}")
def get_job_status(job_id: str):
    job = get_generation_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Tâche de génération introuvable.")
    return job


@router.patch("/cards/{card_id}")
def update_card(card_id: int, payload: CardUpdate):
    with get_connection() as conn:
        existing = conn.execute("SELECT * FROM cards WHERE id = ?", (card_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Carte introuvable.")

        question = (
            payload.question.strip() if payload.question is not None else existing["question"]
        )
        answer = (
            payload.answer.strip() if payload.answer is not None else existing["answer"]
        )
        explanation = (
            payload.explanation.strip()
            if payload.explanation is not None
            else existing["explanation"]
        )
        choices_json = (
            json.dumps(payload.choices)
            if payload.choices is not None
            else existing["choices_json"]
        )
        correct_idx = (
            payload.correct_choice_index
            if payload.correct_choice_index is not None
            else existing["correct_choice_index"]
        )
        is_true = (
            (1 if payload.is_true else 0)
            if payload.is_true is not None
            else existing["is_true"]
        )

        conn.execute(
            """
            UPDATE cards
            SET question = ?, answer = ?, explanation = ?,
                choices_json = ?, correct_choice_index = ?, is_true = ?
            WHERE id = ?
            """,
            (question, answer, explanation, choices_json, correct_idx, is_true, card_id),
        )
        return {"updated": True, "id": card_id}


@router.delete("/cards/{card_id}")
def delete_card(card_id: int):
    with get_connection() as conn:
        existing = conn.execute("SELECT id FROM cards WHERE id = ?", (card_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Carte introuvable.")
        conn.execute("DELETE FROM cards WHERE id = ?", (card_id,))
        return {"deleted": True, "id": card_id}


@router.get("/{deck_id}")
def get_deck(deck_id: int):
    with get_connection() as conn:
        deck = conn.execute(
            """
            SELECT
                d.*,
                c.title AS course_title,
                f.name AS folder_name,
                f.color AS folder_color,
                COUNT(ca.id) AS total_cards,
                SUM(CASE WHEN ca.status = 'mastered' THEN 1 ELSE 0 END) AS mastered_cards,
                SUM(CASE WHEN ca.status = 'to_review' THEN 1 ELSE 0 END) AS to_review_cards,
                SUM(CASE WHEN ca.status = 'unseen' THEN 1 ELSE 0 END) AS unseen_cards,
                SUM(CASE WHEN ca.error_count > 0 THEN 1 ELSE 0 END) AS error_history_cards,
                (
                    SELECT s.id FROM study_sessions s
                    WHERE s.deck_id = d.id AND s.status = 'in_progress'
                    ORDER BY s.updated_at DESC, s.id DESC LIMIT 1
                ) AS active_session_id,
                (
                    SELECT s.round_number FROM study_sessions s
                    WHERE s.deck_id = d.id AND s.status = 'in_progress'
                    ORDER BY s.updated_at DESC, s.id DESC LIMIT 1
                ) AS active_session_round
            FROM decks d
            JOIN courses c ON c.id = d.course_id
            LEFT JOIN folders f ON f.id = c.folder_id
            LEFT JOIN cards ca ON ca.deck_id = d.id
            WHERE d.id = ?
            GROUP BY d.id
            """,
            (deck_id,),
        ).fetchone()
        if not deck:
            raise HTTPException(status_code=404, detail="Deck introuvable.")

        card_rows = conn.execute(
            "SELECT * FROM cards WHERE deck_id = ? ORDER BY position ASC, id ASC",
            (deck_id,),
        ).fetchall()
        cards = [
            {
                "id": c["id"],
                "deck_id": c["deck_id"],
                "position": c["position"],
                "card_type": c["card_type"],
                "difficulty": c["difficulty"],
                "question": c["question"],
                "answer": c["answer"],
                "choices": json.loads(c["choices_json"] or "[]"),
                "correct_choice_index": c["correct_choice_index"],
                "is_true": None if c["is_true"] is None else bool(c["is_true"]),
                "explanation": c["explanation"] or "",
                "source_excerpt": c["source_excerpt"] or "",
                "section_label": c["section_label"] or "",
                "angle_tag": c["angle_tag"] if "angle_tag" in c.keys() else "",
                "is_reversible": bool(c["is_reversible"]) if "is_reversible" in c.keys() else False,
                "reverse_question": c["reverse_question"] if "reverse_question" in c.keys() else "",
                "reverse_answer": c["reverse_answer"] if "reverse_answer" in c.keys() else "",
                "status": c["status"],
                "correct_count": c["correct_count"],
                "error_count": c["error_count"],
                "last_reviewed_at": c["last_reviewed_at"],
            }
            for c in card_rows
        ]
        res = _serialize_deck_summary(deck)
        res["cards"] = cards
        return res


@router.patch("/{deck_id}")
def update_deck(deck_id: int, payload: DeckUpdate):
    title = payload.title.strip()
    if not title:
        raise HTTPException(status_code=400, detail="Le titre du deck est requis.")
    with get_connection() as conn:
        existing = conn.execute("SELECT id FROM decks WHERE id = ?", (deck_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Deck introuvable.")
        conn.execute("UPDATE decks SET title = ? WHERE id = ?", (title, deck_id))
        return {"id": deck_id, "title": title}


@router.delete("/{deck_id}")
def delete_deck(deck_id: int):
    with get_connection() as conn:
        existing = conn.execute("SELECT id FROM decks WHERE id = ?", (deck_id,)).fetchone()
        if not existing:
            raise HTTPException(status_code=404, detail="Deck introuvable.")
        conn.execute("DELETE FROM decks WHERE id = ?", (deck_id,))
        return {"deleted": True, "id": deck_id}
