"""Client local et gestionnaire de cycle de vie Ollama sans serveur externe."""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
import psutil

from backend.config import RECOMMENDED_OLLAMA_MODELS


class OllamaError(Exception):
    """Erreur explicite lors de l'appel ou du pilotage d'Ollama."""

    def __init__(self, message: str, status_code: int = 503):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@dataclass
class _OwnedOllamaState:
    pid: int | None = None
    create_time: float | None = None
    exe_path: str | None = None
    ollama_url: str | None = None


_OLLAMA_LOCK = threading.Lock()
_OWNED_OLLAMA = _OwnedOllamaState()


@dataclass
class ModelPullJob:
    job_id: str
    model: str
    status: str = "running"  # running | completed | failed | cancelled
    stage: str = "starting"
    message: str = "Préparation du téléchargement..."
    completed_bytes: int = 0
    total_bytes: int = 0
    percent: float = 0.0
    error: str | None = None
    cancelled: bool = False


_PULL_LOCK = threading.Lock()
_PULL_JOBS: dict[str, ModelPullJob] = {}


def _hidden_subprocess_kwargs() -> dict[str, Any]:
    """Paramètres Windows garantissant l'absence totale de fenêtre console CMD/PowerShell."""
    if sys.platform != "win32":
        return {}
    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= getattr(subprocess, "STARTF_USESHOWWINDOW", 1)
    startupinfo.wShowWindow = 0  # SW_HIDE
    creationflags = (
        getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        | getattr(subprocess, "DETACHED_PROCESS", 0)
        | getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
    )
    return {"creationflags": creationflags, "startupinfo": startupinfo}


def find_ollama_executable() -> str | None:
    """Détecte si ollama.exe / ollama est installé sur la machine locale."""
    in_path = shutil.which("ollama")
    if in_path:
        return in_path

    if sys.platform == "win32":
        candidates = [
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe",
            Path(os.environ.get("ProgramFiles", "")) / "Ollama" / "ollama.exe",
            Path(os.environ.get("ProgramW6432", "")) / "Ollama" / "ollama.exe",
        ]
        for candidate in candidates:
            if str(candidate) and candidate.exists():
                return str(candidate)
    return None


def _is_local_ollama_url(ollama_url: str) -> tuple[bool, str, int]:
    parsed = urlparse(ollama_url.strip())
    host = (parsed.hostname or "127.0.0.1").lower()
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    if parsed.scheme == "http" and parsed.port is None:
        port = 11434
    is_local = host in {"127.0.0.1", "localhost", "::1", "0.0.0.0"}
    return is_local, host, port


def _inspect_port_occupant(host: str, port: int) -> dict[str, Any]:
    """Vérifie si un port TCP local est déjà ouvert et identifie le processus si possible."""
    connect_host = "127.0.0.1" if host in {"0.0.0.0", "localhost", "::1"} else host
    is_open = False
    try:
        with socket.create_connection((connect_host, port), timeout=0.6):
            is_open = True
    except OSError:
        is_open = False

    if not is_open:
        return {"in_use": False, "pid": None, "process_name": None, "is_ollama": False}

    try:
        for conn in psutil.net_connections(kind="inet"):
            if conn.laddr and conn.laddr.port == port and conn.status == psutil.CONN_LISTEN:
                pid = conn.pid
                name = None
                if pid:
                    try:
                        name = psutil.Process(pid).name()
                    except (psutil.NoSuchProcess, psutil.AccessDenied):
                        name = None
                is_ollama = bool(name and "ollama" in name.lower())
                return {
                    "in_use": True,
                    "pid": pid,
                    "process_name": name,
                    "is_ollama": is_ollama,
                }
    except Exception:
        pass

    return {"in_use": True, "pid": None, "process_name": None, "is_ollama": False}


def _find_running_ollama_serve_pids() -> list[int]:
    """Retourne les PID des processus `ollama` déjà lancés localement."""
    pids: list[int] = []
    try:
        for proc in psutil.process_iter(["pid", "name", "cmdline"]):
            name = (proc.info.get("name") or "").lower()
            if "ollama" not in name:
                continue
            cmdline = " ".join(proc.info.get("cmdline") or []).lower()
            if "serve" in cmdline or "ollama app" in name or name == "ollama.exe":
                pids.append(proc.info["pid"])
    except Exception:
        pass
    return pids


def is_ollama_owned_by_revia() -> bool:
    """Indique si l'instance Ollama active a été démarrée par Revia."""
    with _OLLAMA_LOCK:
        return _is_owned_alive_locked()


def _is_owned_alive_locked() -> bool:
    if _OWNED_OLLAMA.pid is None or _OWNED_OLLAMA.create_time is None:
        return False
    try:
        proc = psutil.Process(_OWNED_OLLAMA.pid)
        if not proc.is_running() or proc.status() == psutil.STATUS_ZOMBIE:
            return False
        if abs(proc.create_time() - _OWNED_OLLAMA.create_time) > 2.0:
            return False
        if "ollama" not in proc.name().lower():
            return False
        return True
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return False


def pick_preferred_model(installed_models: list[dict[str, Any]]) -> str:
    """Choisit automatiquement un modèle adapté aux cours parmi ceux installés."""
    if not installed_models:
        return ""
    names = [m["name"] for m in installed_models]
    preferred_keywords = ["mistral", "qwen2.5:", "qwen3", "llama3", "gemma", "phi"]
    for kw in preferred_keywords:
        for name in names:
            lower = name.lower()
            if kw in lower and "coder" not in lower:
                return name
    for name in names:
        if "coder" not in name.lower():
            return name
    return names[0]


def get_ollama_status(ollama_url: str, configured_model: str = "") -> dict[str, Any]:
    """Vérifie l'installation, le lancement, les conflits de port et les modèles Ollama."""
    exe_path = find_ollama_executable()
    installed = exe_path is not None
    base_url = ollama_url.rstrip("/")
    is_local, host, port = _is_local_ollama_url(base_url)

    running = False
    models: list[dict[str, Any]] = []
    connection_error = ""
    port_conflict = False
    port_occupant: str | None = None

    try:
        with httpx.Client(timeout=2.5) as client:
            resp = client.get(f"{base_url}/api/tags")
            resp.raise_for_status()
            data = resp.json()
            if not isinstance(data, dict) or "models" not in data:
                raise ValueError("Réponse inattendue sur ce port.")
            running = True
            for item in data.get("models", []):
                details = item.get("details") or {}
                size_bytes = item.get("size") or 0
                models.append(
                    {
                        "name": item.get("name", ""),
                        "size_bytes": size_bytes,
                        "size_gb": round(size_bytes / (1024**3), 2) if size_bytes else 0,
                        "parameter_size": details.get("parameter_size", ""),
                        "family": details.get("family", ""),
                        "quantization": details.get("quantization_level", ""),
                        "modified_at": item.get("modified_at", ""),
                    }
                )
    except Exception as exc:
        connection_error = str(exc)
        if is_local:
            occ = _inspect_port_occupant(host, port)
            if occ["in_use"] and not occ["is_ollama"]:
                port_conflict = True
                port_occupant = occ["process_name"] or f"PID {occ['pid']}" if occ["pid"] else "une autre application"

    model_names = [m["name"] for m in models]
    effective_model = configured_model.strip()

    if not effective_model and models:
        effective_model = pick_preferred_model(models)

    if port_conflict:
        status_message = (
            f"Le port local {port} est déjà utilisé par un autre programme ({port_occupant}). "
            "Fermez ce programme ou changez l'adresse d'Ollama dans les paramètres."
        )
        model_available = False
    elif not installed and not running:
        status_message = (
            "Ollama n'est pas détecté sur cet ordinateur. Installez Ollama puis téléchargez un modèle local."
        )
        model_available = False
    elif not running:
        status_message = (
            "Ollama est installé mais son service local est actuellement arrêté."
        )
        model_available = False
    elif not models:
        status_message = (
            "Ollama fonctionne, mais aucun modèle IA n'est encore téléchargé sur cet ordinateur."
        )
        model_available = False
    elif effective_model and effective_model not in model_names:
        status_message = (
            f"Le modèle configuré « {effective_model} » n'est pas installé dans Ollama."
        )
        model_available = False
    else:
        status_message = f"Ollama prêt avec le modèle « {effective_model} »."
        model_available = True

    return {
        "installed": installed,
        "executable_path": exe_path,
        "running": running,
        "started_by_revia": is_ollama_owned_by_revia() if running else False,
        "port_conflict": port_conflict,
        "port_occupant": port_occupant,
        "ollama_url": base_url,
        "configured_model": configured_model,
        "effective_model": effective_model,
        "model_available": model_available,
        "models": models,
        "recommended_models": RECOMMENDED_OLLAMA_MODELS,
        "status_message": status_message,
        "connection_error": connection_error if not running else "",
    }


def start_ollama_service(ollama_url: str, wait_seconds: float = 8.0) -> dict[str, Any]:
    """
    Réutilise un service Ollama déjà actif, ou démarre Ollama proprement sans console
    ni processus en double, en enregistrant l'ownership uniquement si lancé par Revia.
    """
    with _OLLAMA_LOCK:
        status = get_ollama_status(ollama_url)
        if status["running"]:
            return status

        if status.get("port_conflict"):
            raise OllamaError(status["status_message"], status_code=409)

        is_local, host, port = _is_local_ollama_url(ollama_url)
        if not is_local:
            raise OllamaError(
                "Impossible de démarrer automatiquement un serveur Ollama distant. Vérifiez l'adresse locale.",
                status_code=400,
            )

        exe = status["executable_path"]
        if not exe:
            raise OllamaError(
                "Ollama n'est pas installé sur cet ordinateur.",
                status_code=404,
            )

        # Éviter de lancer un processus en double si Ollama est déjà en cours de démarrage
        existing_pids = _find_running_ollama_serve_pids()
        if existing_pids:
            deadline = time.monotonic() + min(wait_seconds, 6.0)
            while time.monotonic() < deadline:
                time.sleep(0.35)
                updated = get_ollama_status(ollama_url)
                if updated["running"]:
                    return updated

        env = os.environ.copy()
        env["OLLAMA_HOST"] = f"{host}:{port}"

        try:
            proc = subprocess.Popen(
                [exe, "serve"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                stdin=subprocess.DEVNULL,
                env=env,
                **_hidden_subprocess_kwargs(),
            )
        except Exception as exc:
            raise OllamaError(
                f"Impossible de démarrer le service local Ollama : {exc}",
                status_code=500,
            ) from exc

        try:
            ps_proc = psutil.Process(proc.pid)
            _OWNED_OLLAMA.pid = proc.pid
            _OWNED_OLLAMA.create_time = ps_proc.create_time()
            _OWNED_OLLAMA.exe_path = exe
            _OWNED_OLLAMA.ollama_url = ollama_url.rstrip("/")
        except Exception:
            _OWNED_OLLAMA.pid = proc.pid
            _OWNED_OLLAMA.create_time = time.time()
            _OWNED_OLLAMA.exe_path = exe
            _OWNED_OLLAMA.ollama_url = ollama_url.rstrip("/")

        deadline = time.monotonic() + wait_seconds
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                _OWNED_OLLAMA.pid = None
                _OWNED_OLLAMA.create_time = None
                # Un autre service a peut-être pris le relai entre-temps
                after = get_ollama_status(ollama_url)
                if after["running"]:
                    return after
                raise OllamaError(
                    "Ollama s'est arrêté juste après le lancement. Vérifiez qu'un autre service n'occupe pas déjà son port.",
                    status_code=503,
                )
            updated = get_ollama_status(ollama_url)
            if updated["running"]:
                return updated
            time.sleep(0.35)

        raise OllamaError(
            "Ollama a été lancé mais met plus de temps que prévu à répondre. Patientez quelques secondes puis actualisez.",
            status_code=503,
        )


def ensure_ollama_running(ollama_url: str, auto_start: bool = True) -> dict[str, Any]:
    """Vérifie Ollama et le démarre automatiquement si installé et autorisé."""
    status = get_ollama_status(ollama_url)
    if status["running"] or status.get("port_conflict") or not auto_start or not status["installed"]:
        return status
    try:
        return start_ollama_service(ollama_url)
    except OllamaError:
        return get_ollama_status(ollama_url)


def stop_owned_ollama() -> bool:
    """
    Arrête UNIQUEMENT le processus Ollama démarré par Revia.
    Ne touche jamais à une instance Ollama lancée avant Revia ou par une autre application.
    """
    with _OLLAMA_LOCK:
        pid = _OWNED_OLLAMA.pid
        expected_ct = _OWNED_OLLAMA.create_time
        _OWNED_OLLAMA.pid = None
        _OWNED_OLLAMA.create_time = None
        _OWNED_OLLAMA.exe_path = None
        _OWNED_OLLAMA.ollama_url = None

        if pid is None or expected_ct is None:
            return False

        try:
            proc = psutil.Process(pid)
            if not proc.is_running() or abs(proc.create_time() - expected_ct) > 2.0:
                return False
            if "ollama" not in proc.name().lower():
                return False

            children = proc.children(recursive=True)
            for child in children:
                try:
                    child.terminate()
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass

            proc.terminate()
            _, alive = psutil.wait_procs([proc, *children], timeout=3.0)
            for leftover in alive:
                try:
                    leftover.kill()
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
            return True
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            return False


def _translate_pull_status(raw_status: str) -> str:
    low = (raw_status or "").lower()
    if "pulling manifest" in low:
        return "Récupération des informations du modèle..."
    if "pulling" in low:
        return "Téléchargement du modèle en cours..."
    if "verifying sha256" in low:
        return "Vérification de l'intégrité du fichier..."
    if "writing manifest" in low:
        return "Finalisation de l'installation..."
    if "success" in low:
        return "Modèle installé et prêt."
    return raw_status or "Téléchargement en cours..."


def start_model_pull(ollama_url: str, model_name: str) -> ModelPullJob:
    """Lance le téléchargement d'un modèle Ollama à la demande en tâche de fond."""
    clean_model = model_name.strip()
    if not clean_model:
        raise OllamaError("Indiquez le nom d'un modèle à installer (ex. : qwen2.5:3b).", status_code=400)

    status = get_ollama_status(ollama_url)
    if not status["running"]:
        if status["installed"]:
            status = start_ollama_service(ollama_url)
        else:
            raise OllamaError("Installez d'abord Ollama avant de télécharger un modèle.", status_code=400)

    job_id = uuid.uuid4().hex[:12]
    job = ModelPullJob(job_id=job_id, model=clean_model)
    with _PULL_LOCK:
        _PULL_JOBS[job_id] = job

    base_url = ollama_url.rstrip("/")

    def runner() -> None:
        try:
            with httpx.Client(timeout=None) as client:
                with client.stream(
                    "POST",
                    f"{base_url}/api/pull",
                    json={"name": clean_model, "stream": True},
                ) as resp:
                    if resp.status_code >= 400:
                        body = resp.read().decode("utf-8", errors="replace")
                        raise OllamaError(
                            f"Impossible de télécharger « {clean_model} » : {body[:220]}",
                            status_code=400,
                        )
                    for line in resp.iter_lines():
                        with _PULL_LOCK:
                            if job.cancelled:
                                job.status = "cancelled"
                                job.stage = "cancelled"
                                job.message = "Téléchargement annulé."
                                return
                        if not line:
                            continue
                        try:
                            chunk = json.loads(line)
                        except json.JSONDecodeError:
                            continue

                        if "error" in chunk:
                            raise OllamaError(str(chunk["error"]), status_code=400)

                        raw_st = str(chunk.get("status") or "")
                        total = int(chunk.get("total") or 0)
                        completed = int(chunk.get("completed") or 0)
                        with _PULL_LOCK:
                            job.stage = raw_st or job.stage
                            job.message = _translate_pull_status(raw_st)
                            if total > 0:
                                job.total_bytes = total
                                job.completed_bytes = min(completed, total)
                                job.percent = round((job.completed_bytes / total) * 100, 1)

            with _PULL_LOCK:
                job.status = "completed"
                job.stage = "completed"
                job.percent = 100.0
                job.message = f"Modèle « {clean_model} » installé et prêt."
        except OllamaError as exc:
            with _PULL_LOCK:
                job.status = "failed"
                job.stage = "error"
                job.error = exc.message
                job.message = exc.message
        except Exception as exc:
            with _PULL_LOCK:
                job.status = "failed"
                job.stage = "error"
                job.error = f"Échec du téléchargement : vérifiez votre connexion Internet ({exc})."
                job.message = job.error

    threading.Thread(target=runner, daemon=True).start()
    return job


def get_pull_job(job_id: str) -> dict[str, Any] | None:
    with _PULL_LOCK:
        job = _PULL_JOBS.get(job_id)
        if not job:
            return None
        return {
            "job_id": job.job_id,
            "model": job.model,
            "status": job.status,
            "stage": job.stage,
            "message": job.message,
            "completed_bytes": job.completed_bytes,
            "total_bytes": job.total_bytes,
            "percent": job.percent,
            "error": job.error,
        }


def cancel_pull_job(job_id: str) -> bool:
    with _PULL_LOCK:
        job = _PULL_JOBS.get(job_id)
        if not job:
            return False
        job.cancelled = True
        if job.status == "running":
            job.status = "cancelled"
            job.message = "Téléchargement annulé."
        return True


def test_ollama_connection(ollama_url: str, configured_model: str = "") -> dict[str, Any]:
    """Envoie un court test réel à Ollama pour vérifier que le modèle génère correctement."""
    status = get_ollama_status(ollama_url, configured_model)
    if not status["running"]:
        return {
            "success": False,
            "model": status["effective_model"],
            "latency_ms": 0,
            "message": status["status_message"],
        }
    model = status["effective_model"]
    if not model or not status["model_available"]:
        return {
            "success": False,
            "model": model,
            "latency_ms": 0,
            "message": status["status_message"],
        }

    t0 = time.monotonic()
    try:
        res = chat_json(
            ollama_url=ollama_url,
            model=model,
            system_prompt="Réponds uniquement en JSON valide.",
            user_prompt=(
                'À partir de cette phrase : "L\'eau bout à 100 °C sous pression normale.", '
                'réponds par {"status": "ok", "fait": "..."}'
            ),
            temperature=0.0,
            timeout_seconds=45.0,
        )
        latency_ms = int((time.monotonic() - t0) * 1000)
        if not isinstance(res, dict):
            raise OllamaError("Format JSON inattendu lors du test.", status_code=502)
        return {
            "success": True,
            "model": model,
            "latency_ms": latency_ms,
            "message": f"Connexion réussie avec « {model} » ({latency_ms} ms).",
        }
    except OllamaError as exc:
        latency_ms = int((time.monotonic() - t0) * 1000)
        return {
            "success": False,
            "model": model,
            "latency_ms": latency_ms,
            "message": exc.message,
        }


def chat_json(
    ollama_url: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    temperature: float = 0.2,
    timeout_seconds: float = 180.0,
) -> dict[str, Any]:
    """Appelle /api/chat d'Ollama en demandant une sortie JSON structurée."""
    base_url = ollama_url.rstrip("/")
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "stream": False,
        "format": "json",
        "options": {
            "temperature": temperature,
            "num_ctx": 8192,
            "top_p": 0.9,
        },
    }

    try:
        with httpx.Client(timeout=timeout_seconds) as client:
            resp = client.post(f"{base_url}/api/chat", json=payload)
    except httpx.ConnectError as exc:
        raise OllamaError(
            "Impossible de joindre Ollama sur votre ordinateur. Vérifiez qu'Ollama est démarré dans Paramètres.",
            status_code=503,
        ) from exc
    except httpx.TimeoutException as exc:
        raise OllamaError(
            "Le modèle IA a mis trop de temps à répondre. Essayez un modèle plus léger (ex. qwen2.5:3b) ou réduisez le nombre de questions.",
            status_code=504,
        ) from exc
    except Exception as exc:
        raise OllamaError(f"Erreur locale lors de la communication avec Ollama : {exc}", status_code=502) from exc

    if resp.status_code == 404:
        raise OllamaError(
            f"Le modèle « {model} » est introuvable dans Ollama. Choisissez ou installez un modèle dans Paramètres.",
            status_code=400,
        )
    if resp.status_code >= 400:
        detail = resp.text[:300]
        if "memory" in detail.lower() or "ram" in detail.lower() or "alloc" in detail.lower():
            raise OllamaError(
                f"Mémoire insuffisante pour charger le modèle « {model} ». Essayez un modèle plus léger comme qwen2.5:3b.",
                status_code=507,
            )
        raise OllamaError(
            f"Ollama a signalé une erreur ({resp.status_code}) : {detail}",
            status_code=502,
        )

    try:
        body = resp.json()
        content = body.get("message", {}).get("content", "")
    except Exception as exc:
        raise OllamaError(f"Réponse Ollama illisible : {exc}", status_code=502) from exc

    return parse_llm_json(content)


def parse_llm_json(raw_text: str) -> dict[str, Any]:
    """Extrait et parse le JSON produit par le LLM avec tolérance aux blocs markdown."""
    text = (raw_text or "").strip()
    if not text:
        raise OllamaError("Le modèle a renvoyé une réponse vide.", status_code=502)

    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()

    try:
        parsed = json.loads(text)
        if isinstance(parsed, list):
            return {"cards": parsed}
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass

    start_obj = text.find("{")
    end_obj = text.rfind("}")
    if start_obj != -1 and end_obj > start_obj:
        try:
            parsed = json.loads(text[start_obj : end_obj + 1])
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass

    start_arr = text.find("[")
    end_arr = text.rfind("]")
    if start_arr != -1 and end_arr > start_arr:
        try:
            parsed = json.loads(text[start_arr : end_arr + 1])
            if isinstance(parsed, list):
                return {"cards": parsed}
        except json.JSONDecodeError:
            pass

    raise OllamaError(
        "Le modèle n'a pas renvoyé un format JSON exploitable.",
        status_code=502,
    )
