"""Point d'entrée principal FastAPI de l'application locale Revia."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend.config import APP_NAME, APP_VERSION, FRONTEND_DIR
from backend.database import checkpoint_wal, init_db
from backend.routers import courses, decks, folders, settings, stats, study, system
from backend.services.ollama_client import stop_owned_ollama


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield
    stop_owned_ollama()
    checkpoint_wal()


app = FastAPI(
    title=APP_NAME,
    description="Application Windows locale de révision avec IA via Ollama et SQLite",
    version=APP_VERSION,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^(tauri://localhost|https?://(tauri\.localhost|localhost|127\.0\.0\.1)(:\d+)?)$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(folders.router)
app.include_router(courses.router)
app.include_router(decks.router)
app.include_router(study.router)
app.include_router(stats.router)
app.include_router(settings.router)
app.include_router(system.router)


@app.get("/api/health")
def healthcheck():
    return {
        "status": "ok",
        "app": APP_NAME,
        "version": APP_VERSION,
    }


if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/")
def serve_spa():
    index_path = FRONTEND_DIR / "index.html"
    if index_path.exists():
        return FileResponse(str(index_path))
    return {"message": "Revia API active. Interface frontend manquante."}
