@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" goto install
py -3.12 -m venv .venv || python -m venv .venv || goto error
:install
.venv\Scripts\python.exe -m pip install -r requirements.txt || goto error
echo Open http://127.0.0.1:8000 after startup. Press Ctrl+C to stop.
.venv\Scripts\python.exe run.py
if errorlevel 1 goto error
exit /b 0
:error
echo Check your Python version, internet connection and port 8000.
pause
