@echo off
cd /d "%~dp0"
if not exist serviceAccountKey.json (
  echo Put serviceAccountKey.json in this folder first, then run again.
  pause
  exit /b
)
if not exist venv python -m venv venv
call venv\Scripts\activate
pip install -r requirements.txt
start http://localhost:5001
python app.py
pause
