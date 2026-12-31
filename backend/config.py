"""Configuration locale et chemins de l'application Revia."""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "Revia"
APP_VERSION = "0.1.0"

if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
    BASE_DIR = Path(sys.executable).resolve().parent
    BUNDLE_DIR = Path(sys._MEIPASS)  # type: ignore[attr-defined]
else:
    BASE_DIR = Path(__file__).resolve().parent.parent
    BUNDLE_DIR = BASE_DIR

_data_env = os.environ.get("REVIA_DATA_DIR") or os.environ.get("STUDYAI_DATA_DIR")
DATA_DIR = Path(_data_env) if _data_env else (BASE_DIR / "data")
FRONTEND_DIR = BUNDLE_DIR / "frontend"

_db_env = os.environ.get("REVIA_DB_PATH") or os.environ.get("STUDYAI_DB_PATH")
DEFAULT_DB_PATH = Path(_db_env) if _db_env else (DATA_DIR / "revia.db")

DEFAULT_OLLAMA_URL = (
    os.environ.get("REVIA_OLLAMA_URL")
    or os.environ.get("STUDYAI_OLLAMA_URL")
    or "http://127.0.0.1:11434"
)

ALLOWED_EXTENSIONS = {".pdf", ".jpg", ".jpeg", ".png", ".webp", ".txt", ".docx"}
MAX_FILE_SIZE_BYTES = 50 * 1024 * 1024  # 50 Mo par fichier

EXERCISE_TYPES = {
    "flashcard": "Flashcards Question / Réponse",
    "qcm": "QCM (Choix multiples)",
    "true_false": "Vrai ou Faux",
    "open": "Questions ouvertes",
    "definition": "Définitions",
    "chronology": "Dates et chronologie",
}

DIFFICULTY_LEVELS = {
    "facile": "Facile",
    "moyen": "Moyen",
    "difficile": "Difficile",
    "mixte": "Progressif / Mixte",
}

RECOMMENDED_OLLAMA_MODELS = [
    {
        "name": "qwen2.5:3b",
        "title": "Qwen 2.5 (3B) — Léger & rapide",
        "size_label": "~1,9 Go",
        "ram_label": "8 Go RAM recommandés",
        "description": "Très bon compromis vitesse / précision en français pour la majorité des PC.",
        "recommended": True,
    },
    {
        "name": "mistral:7b",
        "title": "Mistral (7B) — Haute qualité français",
        "size_label": "~4,4 Go",
        "ram_label": "12–16 Go RAM recommandés",
        "description": "Excellente compréhension de cours universitaires et formulation naturelle en français.",
        "recommended": False,
    },
    {
        "name": "qwen2.5:7b",
        "title": "Qwen 2.5 (7B) — Précision avancée",
        "size_label": "~4,7 Go",
        "ram_label": "12–16 Go RAM recommandés",
        "description": "Très rigoureux pour les tableaux, définitions techniques et QCM détaillés.",
        "recommended": False,
    },
    {
        "name": "llama3.2:3b",
        "title": "Llama 3.2 (3B) — Compact",
        "size_label": "~2,0 Go",
        "ram_label": "8 Go RAM recommandés",
        "description": "Alternative compacte et rapide pour des fiches synthétiques.",
        "recommended": False,
    },
]

DEFAULT_SETTINGS = {
    "ollama_url": DEFAULT_OLLAMA_URL,
    "ollama_model": "",
    "default_card_count": "12",
    "default_difficulty": "moyen",
    "strict_source_mode": "true",
    "ocr_engine": "auto",
    "auto_start_ollama": "true",
    "onboarding_completed": "false",
}
