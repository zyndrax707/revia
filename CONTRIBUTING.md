# Contributing to Revia

Thank you for your interest in contributing to **Revia**! Revia is a local-first, privacy-respecting study assistant powered by Python (FastAPI), SQLite, vanilla ES6 modules, and local Ollama models.

## Core Principles

1. **100% Local & Private**: Never introduce external telemetry, cloud LLM calls, tracking pixels, or user accounts.
2. **Real Functionality Only**: Every UI control and backend route must work end-to-end without mock placeholders.
3. **Pedagogical Fidelity**: Exercise generation must remain grounded in the user's imported course materials.

## Development Setup

### Prerequisites
- Python **3.11, 3.12, or 3.13**
- [Ollama](https://ollama.com/download) installed locally with at least one chat model (e.g. `ollama pull qwen2.5:3b`)

### Local Installation

```powershell
git clone https://github.com/zyndrax707/revia.git
cd revia
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### Running the Application in Dev Mode

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload
```

Then open `http://127.0.0.1:8000` in your browser.

### Running Tests

```powershell
.\.venv\Scripts\pytest.exe -v
```

All tests use isolated temporary SQLite databases via the `temp_db` fixture in `tests/conftest.py` and never modify your personal database under `data/`.

## Project Structure

```text
├── backend/
│   ├── config.py              # Paths, constants, recommended models
│   ├── database.py            # SQLite schema, WAL checkpointing & migrations
│   ├── desktop_entry.py       # Headless frozen-app entrypoint
│   ├── main.py                # FastAPI app & SPA mount
│   ├── schemas.py             # Pydantic validation schemas
│   ├── routers/               # REST API endpoints (folders, courses, decks, study, stats, settings, system)
│   └── services/              # Layout parser, structure analyzer, OCR, Ollama client, generator, study engine, stats
├── frontend/
│   ├── index.html             # App shell
│   ├── css/styles.css         # Minimalist light-mode design system & 3D flip styles
│   └── js/                    # Vanilla ES6 modules, Lucide icons, components & views
├── tests/                     # Pytest unit & integration tests
├── start.bat                  # One-click Windows setup & launcher
└── requirements.txt           # Python dependencies
```

## Pull Request Checklist

- Keep changes focused and modular.
- Add or update unit/integration tests in `tests/` for backend logic changes.
- Verify `.\.venv\Scripts\pytest.exe -v` passes completely before submitting.
- Never commit `.db` files, `.venv/`, logs, or personal test documents.
