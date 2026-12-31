"""Routes système pour le bootstrap desktop, diagnostics, assistant d'installation et arrêt propre."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
from typing import Any

from fastapi import APIRouter, Header, HTTPException, Query

from backend.config import APP_NAME, APP_VERSION
from backend.database import checkpoint_wal, get_connection, get_db_path, utc_now_iso
from backend.routers.settings import load_settings_dict
from backend.schemas import OllamaPullRequest, OllamaTestRequest
from backend.services.ollama_client import (
    OllamaError,
    cancel_pull_job,
    ensure_ollama_running,
    get_ollama_status,
    get_pull_job,
    start_model_pull,
    start_ollama_service,
    stop_owned_ollama,
    test_ollama_connection,
)

router = APIRouter(prefix="/api/system", tags=["system"])

_SERVER_REF: Any = None


def set_uvicorn_server_ref(server: Any) -> None:
    """Enregistre l'instance uvicorn.Server pour un arrêt propre sans processus orphelin."""
    global _SERVER_REF
    _SERVER_REF = server


def check_components_health() -> dict[str, Any]:
    """Vérifie réellement la disponibilité des composants locaux (SQLite, extracteurs, OCR)."""
    db_ok = False
    db_detail = ""
    try:
        db_path = get_db_path()
        with get_connection(db_path) as conn:
            conn.execute("SELECT 1").fetchone()
        db_ok = True
        db_detail = str(db_path)
    except Exception as exc:
        db_detail = str(exc)

    pdf_ok = False
    docx_ok = False
    try:
        import pymupdf  # noqa: F401
        pdf_ok = True
    except Exception:
        pdf_ok = False
    try:
        import docx  # noqa: F401
        docx_ok = True
    except Exception:
        docx_ok = False

    rapid_ok = False
    try:
        import rapidocr_onnxruntime  # noqa: F401
        rapid_ok = True
    except Exception:
        rapid_ok = False

    win_ocr_ok = False
    win_ocr_langs: list[str] = []
    if sys.platform == "win32":
        try:
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= getattr(subprocess, "STARTF_USESHOWWINDOW", 1)
            startupinfo.wShowWindow = 0
            proc = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    "Add-Type -AssemblyName System.Runtime.WindowsRuntime; "
                    "[Windows.Media.Ocr.OcrEngine, Windows.Media.Ocr, ContentType=WindowsRuntime] | Out-Null; "
                    "([Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages | ForEach-Object { $_.LanguageTag }) -join ','",
                ],
                capture_output=True,
                timeout=6,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000),
                startupinfo=startupinfo,
            )
            if proc.returncode == 0:
                raw = proc.stdout.decode("utf-8", errors="replace").strip()
                win_ocr_langs = [x.strip() for x in raw.split(",") if x.strip()]
                win_ocr_ok = len(win_ocr_langs) > 0
        except Exception:
            win_ocr_ok = False

    return {
        "backend": {
            "ok": True,
            "label": "Moteur local Revia",
            "detail": f"Version {APP_VERSION}",
        },
        "database": {
            "ok": db_ok,
            "label": "Base de données SQLite",
            "detail": db_detail,
        },
        "extractors": {
            "ok": pdf_ok and docx_ok,
            "label": "Lecture de cours (PDF, DOCX, TXT)",
            "detail": "PyMuPDF + python-docx prêts" if (pdf_ok and docx_ok) else "Module d'extraction manquant",
        },
        "ocr": {
            "ok": win_ocr_ok or rapid_ok,
            "label": "OCR local (documents scannés et images)",
            "windows_ocr": win_ocr_ok,
            "windows_ocr_languages": win_ocr_langs,
            "rapidocr": rapid_ok,
            "detail": (
                "Windows OCR + RapidOCR ONNX prêts"
                if (win_ocr_ok and rapid_ok)
                else ("Windows OCR prêt" if win_ocr_ok else ("RapidOCR ONNX prêt" if rapid_ok else "Aucun moteur OCR disponible"))
            ),
        },
    }


@router.get("/bootstrap")
def bootstrap(ensure_ollama: bool = Query(default=False)):
    """État initial complet pour l'ouverture de Revia et l'assistant de configuration."""
    settings = load_settings_dict()
    if ensure_ollama and settings.get("auto_start_ollama", True):
        ensure_ollama_running(settings["ollama_url"], auto_start=True)

    ollama = get_ollama_status(settings["ollama_url"], settings["ollama_model"])
    components = check_components_health()
    onboarding_completed = bool(settings.get("onboarding_completed", False))

    return {
        "app": APP_NAME,
        "version": APP_VERSION,
        "settings": settings,
        "components": components,
        "ollama": ollama,
        "onboarding_completed": onboarding_completed,
        "needs_onboarding": not onboarding_completed,
    }


@router.post("/ensure-ollama")
def ensure_ollama_endpoint():
    """Détecte Ollama et le démarre proprement si installé et non actif."""
    settings = load_settings_dict()
    try:
        start_ollama_service(settings["ollama_url"])
    except OllamaError as exc:
        # Retourner le statut enrichi même en cas d'indisponibilité si non fatal, ou HTTP explicite
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return get_ollama_status(settings["ollama_url"], settings["ollama_model"])


@router.post("/ollama/pull", status_code=202)
def pull_ollama_model(payload: OllamaPullRequest):
    """Télécharge un modèle Ollama à la demande avec suivi de progression."""
    settings = load_settings_dict()
    try:
        job = start_model_pull(settings["ollama_url"], payload.model)
        return {"job_id": job.job_id, "model": job.model, "status": job.status}
    except OllamaError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get("/ollama/pull/{job_id}")
def get_pull_status(job_id: str):
    job = get_pull_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Téléchargement introuvable.")
    return job


@router.post("/ollama/pull/{job_id}/cancel")
def cancel_pull(job_id: str):
    ok = cancel_pull_job(job_id)
    if not ok:
        raise HTTPException(status_code=404, detail="Téléchargement introuvable.")
    return {"cancelled": True, "job_id": job_id}


@router.post("/ollama/test")
def test_ai_connection(payload: OllamaTestRequest | None = None):
    """Teste la connexion réelle au modèle Ollama sélectionné."""
    settings = load_settings_dict()
    target_model = (payload.model if payload and payload.model else settings["ollama_model"]) or ""
    return test_ollama_connection(settings["ollama_url"], target_model)


@router.post("/onboarding/complete")
def complete_onboarding():
    now = utc_now_iso()
    with get_connection() as conn:
        conn.execute(
            """
            INSERT INTO settings (key, value, updated_at)
            VALUES ('onboarding_completed', 'true', ?)
            ON CONFLICT(key) DO UPDATE SET value = 'true', updated_at = excluded.updated_at
            """,
            (now,),
        )
    return {"onboarding_completed": True}


@router.post("/shutdown")
def shutdown_backend(x_revia_token: str | None = Header(default=None)):
    """Arrêt propre déclenché par l'application desktop Revia."""
    expected = os.environ.get("REVIA_API_TOKEN", "").strip()
    if expected and x_revia_token != expected:
        raise HTTPException(status_code=403, detail="Jeton d'arrêt invalide.")

    stopped_ollama = stop_owned_ollama()
    checkpoint_wal()

    if _SERVER_REF is not None:
        _SERVER_REF.should_exit = True

        def _force_exit_if_hung() -> None:
            import time

            time.sleep(0.9)
            os._exit(0)

        threading.Thread(target=_force_exit_if_hung, daemon=True).start()

    return {"shutting_down": True, "stopped_owned_ollama": stopped_ollama}
