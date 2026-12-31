# Changelog

All notable changes to **Revia** are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-12-31

### Added
- **Local-First Study Workspace**: FastAPI backend with SQLite persistence (`data/revia.db`), automatic legacy `studyai.db` migration, and zero external data transmission.
- **Multi-Format Import & Spatial Layout Parser**: Support for `.pdf` (native & scanned), `.jpg`, `.png`, `.webp`, `.docx`, and `.txt` with recursive XY-cut column ordering, bordered/borderless table reconstruction, heading/list detection, and running header/footer stripping.
- **Spatial Local OCR**: Windows WinRT OCR with word/line bounding boxes (`win_ocr.ps1`) and RapidOCR ONNX fallback (`ocr.py`).
- **Pre-Generation Structure Verification**: Interactive structured preview (`structurePreview.js`) with block/table-cell editing and Markdown switching before exercise generation.
- **Two-Pass Pedagogical AI & Reversible Flashcards**: Global course comprehension pass, row-column table reading aids, strict source grounding, semantic deduplication, and 6 exercise types (`flashcard`, `qcm`, `true_false`, `open`, `definition`, `chronology`).
- **3D Recto-Verso Flashcards & 100% Mastery Loop**: Smooth 3D card flip UI, keyboard shortcuts, directional validation feedback, error-pile catch-up rounds until 100% mastery, and session pause/resume.
- **Dashboard & Settings**: Folder organization, course/deck management, mastery & error analytics, Ollama lifecycle management, JSON backup export, and one-click Windows `start.bat` launcher.
