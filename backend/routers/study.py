"""Routes API pour les sessions de révision et la répétition jusqu'à 100 %."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from backend.schemas import (
    StudyAnswerRequest,
    StudyHeartbeatRequest,
    StudySessionStartRequest,
)
from backend.services.study_engine import (
    StudyError,
    get_session,
    list_active_sessions,
    start_or_resume_session,
    submit_answer,
    update_session_timer,
)

router = APIRouter(prefix="/api/study", tags=["study"])


@router.get("/active")
def get_active_sessions():
    return {"sessions": list_active_sessions()}


@router.post("/sessions")
def create_or_resume_session(payload: StudySessionStartRequest):
    try:
        return start_or_resume_session(
            deck_id=payload.deck_id,
            mode=payload.mode,
            shuffle=payload.shuffle,
        )
    except StudyError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get("/sessions/{session_id}")
def read_session(session_id: int):
    try:
        return get_session(session_id)
    except StudyError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("/sessions/{session_id}/answer")
def answer_card(session_id: int, payload: StudyAnswerRequest):
    try:
        return submit_answer(
            session_id=session_id,
            card_id=payload.card_id,
            knew_it=payload.knew_it,
            elapsed_seconds=payload.elapsed_seconds,
        )
    except StudyError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("/sessions/{session_id}/heartbeat")
def heartbeat(session_id: int, payload: StudyHeartbeatRequest):
    try:
        return update_session_timer(
            session_id=session_id,
            elapsed_seconds=payload.elapsed_seconds,
        )
    except StudyError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
