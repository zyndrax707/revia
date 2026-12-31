"""Couche d'accès et initialisation SQLite pour Revia."""

from __future__ import annotations

import os
import shutil
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from backend.config import DATA_DIR, DEFAULT_DB_PATH, DEFAULT_SETTINGS


def utc_now_iso() -> str:
    """Retourne la date/heure UTC au format ISO-8601."""
    return datetime.now(timezone.utc).isoformat()


def get_data_dir() -> Path:
    """Retourne le dossier actif des données locales (permet le override en tests)."""
    override = os.environ.get("REVIA_DATA_DIR") or os.environ.get("STUDYAI_DATA_DIR")
    return Path(override) if override else DATA_DIR


def get_db_path() -> Path:
    """Retourne le chemin actif de la base SQLite (permet le override en tests)."""
    override = os.environ.get("REVIA_DB_PATH") or os.environ.get("STUDYAI_DB_PATH")
    if override:
        return Path(override)
    data_override = os.environ.get("REVIA_DATA_DIR") or os.environ.get("STUDYAI_DATA_DIR")
    if data_override:
        return Path(data_override) / "revia.db"
    return DEFAULT_DB_PATH


def _migrate_legacy_db_if_needed(target_path: Path) -> None:
    """Migre automatiquement l'ancienne base studyai.db vers revia.db si présente."""
    if target_path.exists():
        return
    legacy_path = target_path.parent / "studyai.db"
    if not legacy_path.exists() or legacy_path == target_path:
        return
    target_path.parent.mkdir(parents=True, exist_ok=True)
    # Consolider l'éventuel WAL avant copie
    try:
        src_conn = sqlite3.connect(str(legacy_path), timeout=5.0)
        src_conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
        src_conn.close()
    except Exception:
        pass
    shutil.copy2(str(legacy_path), str(target_path))


def _configure_connection(conn: sqlite3.Connection) -> None:
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")


@contextmanager
def get_connection(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Fournit une connexion SQLite avec commit/rollback automatique."""
    path = db_path or get_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30.0, check_same_thread=False)
    _configure_connection(conn)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def checkpoint_wal(db_path: Path | None = None) -> None:
    """Force la synchronisation du journal WAL SQLite vers le fichier principal."""
    path = db_path or get_db_path()
    if not path.exists():
        return
    try:
        conn = sqlite3.connect(str(path), timeout=5.0)
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
        conn.close()
    except Exception:
        pass


def init_db(db_path: Path | None = None) -> None:
    """Crée les tables et initialise les paramètres par défaut de façon idempotente."""
    target = db_path or get_db_path()
    if db_path is None and not (os.environ.get("REVIA_DB_PATH") or os.environ.get("STUDYAI_DB_PATH")):
        _migrate_legacy_db_if_needed(target)

    with get_connection(target) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS folders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                color TEXT NOT NULL DEFAULT '#2563EB',
                icon TEXT NOT NULL DEFAULT 'folder',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS courses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                folder_id INTEGER REFERENCES folders(id) ON DELETE SET NULL,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                source_files_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS decks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                course_id INTEGER NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                exercise_types_json TEXT NOT NULL DEFAULT '["flashcard"]',
                difficulty TEXT NOT NULL DEFAULT 'moyen',
                model_used TEXT NOT NULL DEFAULT '',
                coverage_info_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS cards (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                deck_id INTEGER NOT NULL REFERENCES decks(id) ON DELETE CASCADE,
                position INTEGER NOT NULL,
                card_type TEXT NOT NULL,
                difficulty TEXT NOT NULL DEFAULT 'moyen',
                question TEXT NOT NULL,
                answer TEXT NOT NULL,
                choices_json TEXT NOT NULL DEFAULT '[]',
                correct_choice_index INTEGER,
                is_true INTEGER,
                explanation TEXT NOT NULL DEFAULT '',
                source_excerpt TEXT NOT NULL DEFAULT '',
                section_label TEXT NOT NULL DEFAULT '',
                angle_tag TEXT NOT NULL DEFAULT '',
                is_reversible INTEGER NOT NULL DEFAULT 0,
                reverse_question TEXT NOT NULL DEFAULT '',
                reverse_answer TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'unseen',
                correct_count INTEGER NOT NULL DEFAULT 0,
                error_count INTEGER NOT NULL DEFAULT 0,
                last_reviewed_at TEXT
            );

            CREATE TABLE IF NOT EXISTS study_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                deck_id INTEGER NOT NULL REFERENCES decks(id) ON DELETE CASCADE,
                mode TEXT NOT NULL DEFAULT 'full',
                status TEXT NOT NULL DEFAULT 'in_progress',
                round_number INTEGER NOT NULL DEFAULT 1,
                total_cards INTEGER NOT NULL,
                current_queue_json TEXT NOT NULL DEFAULT '[]',
                error_pile_json TEXT NOT NULL DEFAULT '[]',
                mastered_ids_json TEXT NOT NULL DEFAULT '[]',
                first_try_correct_ids_json TEXT NOT NULL DEFAULT '[]',
                first_try_wrong_ids_json TEXT NOT NULL DEFAULT '[]',
                attempts_count INTEGER NOT NULL DEFAULT 0,
                correct_attempts INTEGER NOT NULL DEFAULT 0,
                elapsed_seconds INTEGER NOT NULL DEFAULT 0,
                started_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                completed_at TEXT
            );

            CREATE TABLE IF NOT EXISTS review_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id INTEGER NOT NULL REFERENCES study_sessions(id) ON DELETE CASCADE,
                deck_id INTEGER NOT NULL REFERENCES decks(id) ON DELETE CASCADE,
                card_id INTEGER NOT NULL REFERENCES cards(id) ON DELETE CASCADE,
                round_number INTEGER NOT NULL,
                knew_it INTEGER NOT NULL,
                reviewed_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_courses_folder ON courses(folder_id);
            CREATE INDEX IF NOT EXISTS idx_decks_course ON decks(course_id);
            CREATE INDEX IF NOT EXISTS idx_cards_deck ON cards(deck_id);
            CREATE INDEX IF NOT EXISTS idx_cards_status ON cards(status);
            CREATE INDEX IF NOT EXISTS idx_sessions_deck_status ON study_sessions(deck_id, status);
            CREATE INDEX IF NOT EXISTS idx_review_logs_session ON review_logs(session_id);
            """
        )

        now = utc_now_iso()
        existing_cols = {
            row["name"] for row in conn.execute("PRAGMA table_info(cards)").fetchall()
        }
        migrations = [
            ("angle_tag", "TEXT NOT NULL DEFAULT ''"),
            ("is_reversible", "INTEGER NOT NULL DEFAULT 0"),
            ("reverse_question", "TEXT NOT NULL DEFAULT ''"),
            ("reverse_answer", "TEXT NOT NULL DEFAULT ''"),
        ]
        for col_name, col_def in migrations:
            if col_name not in existing_cols:
                conn.execute(f"ALTER TABLE cards ADD COLUMN {col_name} {col_def};")

        for key, value in DEFAULT_SETTINGS.items():
            conn.execute(
                """
                INSERT INTO settings (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO NOTHING
                """,
                (key, value, now),
            )
