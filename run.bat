@echo off
REM Emporium Mind - one-click start on Windows
cd /d "%~dp0"
if not exist .venv (
  echo Creating virtual environment...
  python -m venv .venv
)
call .venv\Scripts\activate.bat
python -m pip install -q -r requirements.txt
start "" http://localhost:8765
python -m backend.main
