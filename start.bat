@echo off
cd /d "%~dp0"
echo Starting Markora at http://localhost:8000  (close this window to stop)
start "" http://localhost:8000
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
pause
