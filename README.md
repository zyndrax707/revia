<div align="center">
  <img src="docs/assets/revia-logo.svg" alt="Revia Logo" width="76" height="76" />
  <h1>Revia</h1>
  <p>
    <strong>Local-first AI study assistant &amp; smart flashcard workspace</strong><br />
    Turn your PDFs, scanned documents, images, DOCX, and notes into structured, source-grounded study decks — 100% offline with Ollama and SQLite.
  </p>

  <p>
    <a href="https://github.com/zyndrax707/revia/releases/tag/v0.1">
      <img src="https://img.shields.io/badge/release-v0.1-4F46E5?style=flat-square" alt="Release v0.1" />
    </a>
    <img src="https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.11+" />
    <img src="https://img.shields.io/badge/backend-FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI" />
    <img src="https://img.shields.io/badge/AI-Ollama%20Local-18181B?style=flat-square" alt="Ollama Local" />
    <img src="https://img.shields.io/badge/storage-SQLite-003B57?style=flat-square&logo=sqlite&logoColor=white" alt="SQLite" />
    <a href="LICENSE">
      <img src="https://img.shields.io/badge/license-GNU AGPLv3-16A34A?style=flat-square" alt="MIT License" />
    </a>
    <a href="https://ko-fi.com/zyndrax">
      <img src="https://img.shields.io/badge/Ko--fi-Support%20Revia-4F46E5?style=flat-square&logo=ko-fi&logoColor=white" alt="Support Revia on Ko-fi" />
    </a>
  </p>

  <p>
    <a href="#key-features">Features</a> •
    <a href="#interface-preview">Preview</a> •
    <a href="#quick-start-windows">Quick Start</a> •
    <a href="#ollama--ai-models">Ollama Setup</a> •
    <a href="#tech-stack">Tech Stack</a> •
    <a href="#faq--troubleshooting">FAQ</a> •
    <a href="#version-française">Français</a>
  </p>
</div>

---

## Why Revia?

Most AI flashcard tools upload your personal notes to remote servers, require accounts or subscriptions, and generate generic questions from raw, unstructured text dumps.

**Revia** runs **100% locally on your machine**:
- **Zero cloud uploads, zero API keys, zero accounts** — your courses, OCR extractions, decks, and statistics stay in a local SQLite database (`data/revia.db`).
- **Structure-aware document parsing** — reconstructs headings, multi-column layouts, bullet/numbered lists, and Markdown tables before AI generation.
- **Mastery until 100%** — missed cards automatically loop into targeted catch-up rounds until every card in the deck is validated.

---

## Key Features

| Area | Capabilities |
| :--- | :--- |
| **Multi-Format Import & Local OCR** | Drag-and-drop & multi-file import for `.pdf` (native & scanned), `.jpg`, `.png`, `.webp`, `.docx`, and `.txt`. Spatial layout reconstruction (`layout_parser.py`) preserves reading order across multi-column PDFs, tables, lists, and headings while stripping running headers/footers. Local OCR uses Windows WinRT OCR (with bounding boxes) and RapidOCR ONNX fallback. |
| **Pre-Generation Verification** | Inspect extracted headings, paragraphs, lists, and tables (`structurePreview.js`) in a structured view or Markdown editor. Edit individual blocks or table cells, or delete noise before generating exercises. |
| **Two-Pass Pedagogical AI** | Uses local **Ollama** models in two passes: first analyzing the course outline, key concepts, and ambiguous passages, then generating grounded exercises across the entire document (beginning, middle, and end) with strict source-grounding and semantic deduplication. |
| **6 Exercise Types** | **Flashcards** (Q&A), **Multiple Choice (QCM)**, **True / False**, **Open Questions**, **Definitions**, and **Dates & Chronology** — with configurable question count (1–60) and difficulty (`facile`, `moyen`, `difficile`, `mixte`). |
| **3D Recto-Verso Flashcards** | Clean, distraction-free study stage with 3D card flip animations, keyboard shortcuts (`Space` to flip, `1` / `→` for *Je savais*, `2` / `←` for *À revoir*), and smart bidirectional reversal on repeat rounds when pedagogically unambiguous. |
| **100% Mastery Repetition Loop** | Failed cards move into an error pile and return in subsequent catch-up rounds (`Manche 2`, `Manche 3`, …). Mastered cards never repeat unnecessarily. Sessions save automatically to SQLite so you can pause and resume anytime. |
| **Organization & Analytics** | Organize courses into color-coded folders, rename/delete courses and decks, review *errors only*, and track mastered cards, success rate, study time, per-course progress, frequent errors, and session history. |
| **Settings & Local Backup** | Auto-detect and start Ollama, switch installed models, configure default card count/difficulty/OCR engine, export a full JSON backup, or reset stats/data locally. |

---

## Interface Preview

<div align="center">
  <img src="docs/assets/screenshot-import.png" alt="Revia — Course Import and Structure Verification UI" width="880" />
  <p><em>Revia's light, minimalist workspace — course import and pre-generation structure verification.</em></p>
</div>

---

## Quick Start (Windows)

### Prerequisites

1. **Windows 10 / 11** (Python 3.11, 3.12, or 3.13 installed with `py` launcher or `python` in `PATH`).
2. **Ollama** installed locally from [ollama.com/download](https://ollama.com/download).
3. At least one local AI model pulled via Ollama (see [Ollama Setup](#ollama--ai-models)).

### One-Click Launch

1. Download the latest release (`v0.1`) or clone this repository:
   ```powershell
   git clone https://github.com/zyndrax707/revia.git
   cd revia
   ```
2. Double-click **`start.bat`**.

`start.bat` automatically:
- Creates a local `.venv` virtual environment if missing,
- Installs Python dependencies from `requirements.txt`,
- Detects and starts the local Ollama service (`127.0.0.1:11434`) if installed,
- Launches the FastAPI server on `http://127.0.0.1:8000` and opens Revia in your browser.

### Manual Launch (Development / Other OS)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Then open `http://127.0.0.1:8000`.

---

## Ollama & AI Models

Revia communicates exclusively with your local Ollama instance (default `http://127.0.0.1:11434`). Pull a model in your terminal before generating decks:

| Model | Command | Approx. Size | Recommended RAM | Best For |
| :--- | :--- | :--- | :--- | :--- |
| **Qwen 2.5 (3B)** | `ollama pull qwen2.5:3b` | ~1.9 GB | 8 GB | Fast generation & great French accuracy on most PCs |
| **Mistral (7B)** | `ollama pull mistral:7b` | ~4.4 GB | 12–16 GB | Rich university-level phrasing & comprehension |
| **Qwen 2.5 (7B)** | `ollama pull qwen2.5:7b` | ~4.7 GB | 12–16 GB | Technical definitions, tables & detailed MCQs |
| **Llama 3.2 (3B)** | `ollama pull llama3.2:3b` | ~2.0 GB | 8 GB | Compact, fast alternative for concise cards |

You can switch models, test the AI connection, or change the local Ollama URL at any time in **Paramètres**.

---

## Tech Stack

| Layer | Technologies |
| :--- | :--- |
| **Backend** | Python 3.11+, FastAPI, Uvicorn, Pydantic v2, httpx, psutil |
| **Database** | SQLite (WAL mode, foreign keys, automatic schema migrations) |
| **Document Parsing & OCR** | PyMuPDF (`pymupdf`), `python-docx`, Pillow, spatial XY-cut layout parser, Windows WinRT OCR (`win_ocr.ps1`), RapidOCR ONNX (`rapidocr-onnxruntime`) |
| **Local AI** | Ollama REST API (`/api/chat`, `/api/tags`, `/api/pull`) |
| **Frontend** | Vanilla HTML5, CSS3 (minimalist light design system + 3D card flip animations), ES6 Modules, Lucide SVG icons |
| **Testing** | `pytest` with isolated temporary SQLite fixtures |

---

## Project Architecture

```text
revia/
├── start.bat                        # Windows one-click setup & launcher
├── requirements.txt                 # Python dependencies
├── pyproject.toml                   # Project metadata & pytest config
├── README.md                        # Documentation
├── CHANGELOG.md                     # Version history
├── CONTRIBUTING.md                  # Contributor guidelines
├── LICENSE                          # MIT License
├── docs/
│   └── assets/                      # Logo SVG & UI screenshots
├── backend/
│   ├── config.py                    # App paths, constants, recommended models
│   ├── database.py                  # SQLite schema, WAL checkpointing & migrations
│   ├── desktop_entry.py             # Headless frozen-app entrypoint
│   ├── main.py                      # FastAPI application & SPA serving
│   ├── schemas.py                   # Pydantic request/response models
│   ├── routers/                     # REST endpoints (courses, decks, folders, settings, stats, study, system)
│   └── services/                    # Layout parser, structure analyzer, OCR, Ollama client, generator, study engine, stats
├── frontend/
│   ├── index.html                   # SPA shell
│   ├── favicon.svg                  # App icon
│   ├── css/styles.css               # Design system & 3D flashcard styles
│   └── js/                          # API client, Lucide icons, components & views
└── tests/                           # Unit & integration test suite
```

---

## FAQ & Troubleshooting

<details>
<summary><strong>Ollama shows as stopped or unavailable</strong></summary>

Click **Démarrer Ollama** inside **Paramètres**, or run `ollama serve` in a terminal. Make sure no other service is occupying port `11434`.

</details>

<details>
<summary><strong>No model is detected in Revia</strong></summary>

Run `ollama pull qwen2.5:3b` (or another supported model) in your terminal, then click **Actualiser Ollama** in **Paramètres**.

</details>

<details>
<summary><strong>Scanned PDFs or photos aren't extracting text accurately</strong></summary>

Revia automatically triggers local OCR on image files and scanned PDF pages with low native text. On Windows, **Automatique** prioritizes native Windows OCR (best for French accents) and falls back to **RapidOCR ONNX**. You can force either engine in **Paramètres → Moteur OCR local**.

</details>

<details>
<summary><strong>Where is my data stored? Is anything sent online?</strong></summary>

Nothing is ever sent externally. Everything is stored locally in `data/revia.db` (SQLite). You can export a full JSON backup anytime from **Paramètres → Exporter une sauvegarde JSON**.

</details>

---

## Contributing

Contributions are welcome! Please read [CONTRIBUTING.md](CONTRIBUTING.md) before opening a pull request.

---

## Support Revia

Revia is free, open source, and 100% local. If it helps you study more effectively, you can support the project on Ko-fi:

<a href="https://ko-fi.com/W0S12CUS0Q">
  <img src="https://img.shields.io/badge/Support%20Revia%20on%20Ko--fi-4F46E5?style=for-the-badge&logo=ko-fi&logoColor=white" alt="Support Revia on Ko-fi" />
</a>

---

## Version française

**Revia** est une application locale de révision avec IA (100 % hors ligne via **Ollama** et **SQLite**, sans compte ni serveur externe) :
- **Importation intelligente** : PDF (y compris scannés via OCR local), images (`JPG`, `PNG`, `WEBP`), `DOCX` et `TXT` avec reconstruction des titres, colonnes multiples, listes et tableaux.
- **Vérification avant génération** : aperçu structuré permettant de contrôler et modifier chaque bloc ou tableau avant de créer les exercices.
- **Flashcards 3D recto-verso & répétition jusqu'à 100 %** : les cartes ratées reviennent dans les manches suivantes (avec inversion pédagogique pertinente) jusqu'à maîtrise complète.
- **Lancement Windows** : double-cliquez simplement sur `start.bat` après avoir installé Python 3.11+ et Ollama.
