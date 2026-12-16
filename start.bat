@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [InvestGenius] Creating Python virtual environment...
    python -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Python 3.11+ not found. Please install Python from https://www.python.org/
        pause
        exit /b 1
    )
    echo [InvestGenius] Installing backend dependencies...
    .venv\Scripts\python.exe -m pip install -r backend\requirements.txt
)

.venv\Scripts\python.exe run.py %*
endlocal
