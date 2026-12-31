@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul
cd /d "%~dp0"

echo ==================================================
echo   Revia - Application locale de revision avec IA
echo ==================================================
echo.

REM 1. Verification ou creation de l'environnement Python local (.venv)
if not exist ".venv\Scripts\python.exe" (
    echo [1/4] Creation de l'environnement virtuel Python...
    set "PY_CMD="
    py -3.12 --version >nul 2>&1 && set "PY_CMD=py -3.12"
    if not defined PY_CMD ( py -3.13 --version >nul 2>&1 && set "PY_CMD=py -3.13" )
    if not defined PY_CMD ( py -3.11 --version >nul 2>&1 && set "PY_CMD=py -3.11" )
    if not defined PY_CMD ( python --version >nul 2>&1 && set "PY_CMD=python" )

    if not defined PY_CMD (
        echo [ERREUR] Python n'est pas installe ou introuvable dans le PATH.
        echo Installez Python 3.11+ depuis https://www.python.org/downloads/
        pause
        exit /b 1
    )

    %PY_CMD% -m venv .venv
    if errorlevel 1 (
        echo [ERREUR] Echec de creation de .venv.
        pause
        exit /b 1
    )
)

REM 2. Verification / installation des dependances Python
".venv\Scripts\python.exe" -c "import fastapi, uvicorn, pymupdf, docx, PIL, httpx, psutil, rapidocr_onnxruntime" >nul 2>&1
if errorlevel 1 (
    echo [2/4] Installation des dependances Python dans .venv...
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\pip.exe" install -r requirements.txt
    if errorlevel 1 (
        echo [ERREUR] Impossible d'installer les dependances requises.
        pause
        exit /b 1
    )
) else (
    echo [2/4] Dependances Python verifiees.
)

REM 3. Verification et lancement automatique d'Ollama local s'il est installe
echo [3/4] Verification d'Ollama local (127.0.0.1:11434)...
powershell -NoProfile -Command "try { $null = Invoke-RestMethod -Uri 'http://127.0.0.1:11434/api/tags' -TimeoutSec 2; exit 0 } catch { exit 1 }"
if errorlevel 1 (
    set "OLLAMA_EXE="
    for /f "delims=" %%I in ('where ollama 2^>nul') do if not defined OLLAMA_EXE set "OLLAMA_EXE=%%I"
    if not defined OLLAMA_EXE if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" set "OLLAMA_EXE=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
    if not defined OLLAMA_EXE if exist "%ProgramFiles%\Ollama\ollama.exe" set "OLLAMA_EXE=%ProgramFiles%\Ollama\ollama.exe"

    if defined OLLAMA_EXE (
        echo Demarrage du service local Ollama...
        start "Ollama Local" /B "!OLLAMA_EXE!" serve >nul 2>&1
        timeout /t 2 /nobreak >nul
    ) else (
        echo [INFO] Ollama n'est pas detecte. Vous pourrez verifier le statut dans Parametres.
    )
) else (
    echo Service Ollama deja actif.
)

REM 4. Ouverture automatique du navigateur des que le serveur repond + lancement Uvicorn
echo [4/4] Lancement du serveur local Revia sur http://127.0.0.1:8000 ...
echo Appuyez sur Ctrl+C dans cette fenetre pour arreter Revia.
echo.

start "" /B powershell -NoProfile -WindowStyle Hidden -Command "for ($i=0; $i -lt 30; $i++) { Start-Sleep -Milliseconds 400; try { $r = Invoke-WebRequest -Uri 'http://127.0.0.1:8000/api/health' -UseBasicParsing -TimeoutSec 1; if ($r.StatusCode -eq 200) { Start-Process 'http://127.0.0.1:8000'; break } } catch {} }"

".venv\Scripts\python.exe" -m uvicorn backend.main:app --host 127.0.0.1 --port 8000

if errorlevel 1 (
    echo.
    echo [ERREUR] Le serveur Revia s'est arrete de facon inattendue.
    pause
)
