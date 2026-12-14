@echo off
cd /d "%~dp0"
set BLOOM_AI_PROVIDER=gemini
python setup_ai.py --gemini
if errorlevel 1 (
  pause
  exit /b 1
)
echo Open http://127.0.0.1:5001 after the server starts. Keep this window open.
start "" /b python -c "import time,webbrowser; time.sleep(3); webbrowser.open('http://127.0.0.1:5001/robo')"
python -m flask --app app:create_app run --host 127.0.0.1 --port 5001
pause
