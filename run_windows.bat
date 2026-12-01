@echo off
REM Double-click to launch Pressure Point Scanner (first run installs dependencies).
cd /d "%~dp0"
if not exist .venv (
    echo Creating Python environment...
    py -3 -m venv .venv 2>nul || python -m venv .venv
)
call .venv\Scripts\activate.bat
if not exist .venv\installed.flag (
    echo Installing dependencies - this takes a minute the first time...
    python -m pip install --upgrade pip
    python -m pip install -r requirements.txt && echo ok> .venv\installed.flag
)
start "" pythonw app.py %*
