"""Routes API pour les paramètres, la configuration Ollama et le stockage local."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse

from backend.database import get_connection, get_db_path, utc_now_iso
from backend.schemas import SettingsUpdate
from backend.services.ollama_client import (
    OllamaError,
    get_ollama_status,
    start_ollama_service,
)

router = APIRouter(prefix="/api/settings", tags=["settings"])


def load_settings_dict() -> dict[str, Any]:
    with get_connection() as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
        raw = {r["key"]: r["value"] for r in rows}

    db_path = get_db_path()
    db_size_bytes = db_path.stat().st_size if db_path.exists() else 0

    return {
        "ollama_url": raw.get("ollama_url", "http://127.0.0.1:11434"),
        "ollama_model": raw.get("ollama_model", ""),
        "default_card_count": int(raw.get("default_card_count", "12") or 12),
        "default_difficulty": raw.get("default_difficulty", "moyen"),
        "strict_source_mode": raw.get("strict_source_mode", "true").lower() == "true",
        "ocr_engine": raw.get("ocr_engine", "auto"),
        "auto_start_ollama": raw.get("auto_start_ollama", "true").lower() == "true",
        "onboarding_completed": raw.get("onboarding_completed", "false").lower() == "true",
        "storage": {
            "db_path": str(db_path),
            "db_size_bytes": db_size_bytes,
            "local_only": True,
        },
    }


@router.get("")
def read_settings():
    settings = load_settings_dict()
    ollama = get_ollama_status(settings["ollama_url"], settings["ollama_model"])
    return {"settings": settings, "ollama": ollama}


@router.patch("")
def update_settings(payload: SettingsUpdate):
    now = utc_now_iso()
    updates: dict[str, str] = {}

    if payload.ollama_url is not None:
        url = payload.ollama_url.strip().rstrip("/")
        if not (url.startswith("http://") or url.startswith("https://")):
            raise HTTPException(
                status_code=400,
                detail="L'adresse Ollama doit commencer par http:// ou https://",
            )
        updates["ollama_url"] = url
    if payload.ollama_model is not None:
        updates["ollama_model"] = payload.ollama_model.strip()
    if payload.default_card_count is not None:
        updates["default_card_count"] = str(payload.default_card_count)
    if payload.default_difficulty is not None:
        updates["default_difficulty"] = payload.default_difficulty
    if payload.strict_source_mode is not None:
        updates["strict_source_mode"] = "true" if payload.strict_source_mode else "false"
    if payload.ocr_engine is not None:
        updates["ocr_engine"] = payload.ocr_engine
    if payload.auto_start_ollama is not None:
        updates["auto_start_ollama"] = "true" if payload.auto_start_ollama else "false"
    if payload.onboarding_completed is not None:
        updates["onboarding_completed"] = "true" if payload.onboarding_completed else "false"

    if updates:
        with get_connection() as conn:
            for key, val in updates.items():
                conn.execute(
                    """
                    INSERT INTO settings (key, value, updated_at)
                    VALUES (?, ?, ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                    """,
                    (key, val, now),
                )

    settings = load_settings_dict()
    ollama = get_ollama_status(settings["ollama_url"], settings["ollama_model"])
    return {"settings": settings, "ollama": ollama}


@router.get("/ollama")
def check_ollama():
    settings = load_settings_dict()
    return get_ollama_status(settings["ollama_url"], settings["ollama_model"])


@router.post("/ollama/start")
def start_ollama():
    settings = load_settings_dict()
    try:
        status = start_ollama_service(settings["ollama_url"])
        return get_ollama_status(settings["ollama_url"], settings["ollama_model"])
    except OllamaError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get("/export")
def export_local_backup():
    """Exporte les données locales SQLite en JSON téléchargeable."""
    with get_connection() as conn:
        payload = {
            "app": "Revia",
            "exported_at": utc_now_iso(),
            "folders": [dict(r) for r in conn.execute("SELECT * FROM folders").fetchall()],
            "courses": [dict(r) for r in conn.execute("SELECT * FROM courses").fetchall()],
            "decks": [dict(r) for r in conn.execute("SELECT * FROM decks").fetchall()],
            "cards": [dict(r) for r in conn.execute("SELECT * FROM cards").fetchall()],
            "study_sessions": [
                dict(r) for r in conn.execute("SELECT * FROM study_sessions").fetchall()
            ],
            "review_logs": [
                dict(r) for r in conn.execute("SELECT * FROM review_logs").fetchall()
            ],
        }
    return JSONResponse(
        content=payload,
        headers={
            "Content-Disposition": 'attachment; filename="revia-sauvegarde-locale.json"'
        },
    )


@router.post("/reset-stats")
def reset_statistics():
    """Réinitialise les sessions et statistiques sans supprimer les cours ni les decks."""
    with get_connection() as conn:
        conn.execute("DELETE FROM review_logs")
        conn.execute("DELETE FROM study_sessions")
        conn.execute(
            """
            UPDATE cards
            SET status = 'unseen',
                correct_count = 0,
                error_count = 0,
                last_reviewed_at = NULL
            """
        )
    return {"reset": True}


@router.post("/reset-all")
def reset_all_local_data():
    """Supprime tous les dossiers, cours, decks, cartes et historiques locaux."""
    with get_connection() as conn:
        conn.execute("DELETE FROM review_logs")
        conn.execute("DELETE FROM study_sessions")
        conn.execute("DELETE FROM cards")
        conn.execute("DELETE FROM decks")
        conn.execute("DELETE FROM courses")
        conn.execute("DELETE FROM folders")
    return {"reset_all": True}
