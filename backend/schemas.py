"""Schémas Pydantic pour la validation des requêtes et réponses API."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field


class FolderCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    color: str = Field(default="#2563EB", max_length=32)
    icon: str = Field(default="folder", max_length=32)


class FolderUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    color: str | None = Field(default=None, max_length=32)
    icon: str | None = Field(default=None, max_length=32)


class CourseCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    content: str = Field(..., min_length=1)
    folder_id: int | None = None
    source_files: list[dict[str, Any]] = Field(default_factory=list)


class CourseUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    content: str | None = None
    folder_id: int | None = None
    clear_folder: bool = False


class StructureParseRequest(BaseModel):
    content: str = Field(default="")


class DeckGenerateRequest(BaseModel):
    course_id: int
    title: str | None = Field(default=None, max_length=200)
    exercise_types: list[
        Literal["flashcard", "qcm", "true_false", "open", "definition", "chronology"]
    ] = Field(default_factory=lambda: ["flashcard"])
    num_questions: int = Field(default=12, ge=1, le=60)
    difficulty: Literal["facile", "moyen", "difficile", "mixte"] = "moyen"
    model: str | None = None


class DeckUpdate(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)


class CardUpdate(BaseModel):
    question: str | None = Field(default=None, min_length=1)
    answer: str | None = Field(default=None, min_length=1)
    explanation: str | None = None
    choices: list[str] | None = None
    correct_choice_index: int | None = None
    is_true: bool | None = None


class StudySessionStartRequest(BaseModel):
    deck_id: int
    mode: Literal["full", "unmastered", "errors_only", "resume"] = "full"
    shuffle: bool = False


class StudyAnswerRequest(BaseModel):
    card_id: int
    knew_it: bool
    elapsed_seconds: int | None = Field(default=None, ge=0)


class StudyHeartbeatRequest(BaseModel):
    elapsed_seconds: int = Field(..., ge=0)


class SettingsUpdate(BaseModel):
    ollama_url: str | None = Field(default=None, min_length=7, max_length=255)
    ollama_model: str | None = Field(default=None, max_length=200)
    default_card_count: int | None = Field(default=None, ge=1, le=60)
    default_difficulty: Literal["facile", "moyen", "difficile", "mixte"] | None = None
    strict_source_mode: bool | None = None
    ocr_engine: Literal["auto", "windows", "rapidocr"] | None = None
    auto_start_ollama: bool | None = None
    onboarding_completed: bool | None = None


class OllamaPullRequest(BaseModel):
    model: str = Field(..., min_length=2, max_length=150)


class OllamaTestRequest(BaseModel):
    model: str | None = Field(default=None, max_length=150)
