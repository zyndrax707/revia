"""Point d'entrée exécutable autonome (PyInstaller --noconsole) du backend Revia."""

from __future__ import annotations

import argparse
import io
import logging
import os
import sys
import threading
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path


def _ensure_safe_stdio() -> None:
    """Évite tout crash si sys.stdout/sys.stderr vaut None sous Windows --noconsole."""
    if sys.stdout is None:
        sys.stdout = io.StringIO()
    if sys.stderr is None:
        sys.stderr = io.StringIO()


def _configure_logging(data_dir: Path) -> None:
    log_dir = data_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "revia-backend.log"
    handler = RotatingFileHandler(
        str(log_file),
        maxBytes=2 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[handler],
    )


def _start_parent_watchdog(parent_pid: int, server_ref_getter) -> None:
    """Surveille le processus GUI parent : arrête proprement le backend s'il disparaît."""
    if parent_pid <= 0:
        return

    import psutil
    from backend.database import checkpoint_wal
    from backend.services.ollama_client import stop_owned_ollama

    def watch() -> None:
        while True:
            time.sleep(1.5)
            try:
                if not psutil.pid_exists(parent_pid):
                    break
                p = psutil.Process(parent_pid)
                if not p.is_running() or p.status() == psutil.STATUS_ZOMBIE:
                    break
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                break
            except Exception:
                continue

        logging.info("Parent process %s exited; stopping backend cleanly.", parent_pid)
        try:
            stop_owned_ollama()
            checkpoint_wal()
        except Exception:
            pass
        srv = server_ref_getter()
        if srv is not None:
            srv.should_exit = True
        time.sleep(0.8)
        os._exit(0)

    threading.Thread(target=watch, daemon=True).start()


def main() -> None:
    _ensure_safe_stdio()

    parser = argparse.ArgumentParser(description="Revia Local Backend")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=int(os.environ.get("REVIA_PORT", "18420")))
    parser.add_argument("--data-dir", default=os.environ.get("REVIA_DATA_DIR", ""))
    parser.add_argument("--parent-pid", type=int, default=int(os.environ.get("REVIA_PARENT_PID", "0")))
    parser.add_argument("--token", default=os.environ.get("REVIA_API_TOKEN", ""))
    args = parser.parse_args()

    if args.data_dir:
        os.environ["REVIA_DATA_DIR"] = args.data_dir
        os.environ["REVIA_DB_PATH"] = str(Path(args.data_dir) / "revia.db")
    if args.token:
        os.environ["REVIA_API_TOKEN"] = args.token

    from backend.database import get_data_dir

    data_dir = get_data_dir()
    _configure_logging(data_dir)

    import uvicorn
    from backend.main import app
    from backend.routers.system import set_uvicorn_server_ref

    config = uvicorn.Config(
        app=app,
        host=args.host,
        port=args.port,
        log_config=None,
        access_log=False,
        lifespan="on",
    )
    server = uvicorn.Server(config)
    set_uvicorn_server_ref(server)

    if args.parent_pid > 0:
        _start_parent_watchdog(args.parent_pid, lambda: server)

    logging.info("Starting Revia backend on %s:%s (data_dir=%s)", args.host, args.port, data_dir)
    server.run()


if __name__ == "__main__":
    main()
