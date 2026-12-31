"""Fixtures pytest avec base SQLite isolée par test."""

from __future__ import annotations

import os
from pathlib import Path
import pytest

from backend.database import init_db


@pytest.fixture()
def temp_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    db_path = tmp_path / "test_studyai.db"
    monkeypatch.setenv("STUDYAI_DB_PATH", str(db_path))
    monkeypatch.setenv("STUDYAI_DATA_DIR", str(tmp_path))
    init_db(db_path)
    return db_path
