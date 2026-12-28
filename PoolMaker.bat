@echo off
if not exist "%~dp0.venv\Scripts\pythonw.exe" (
  echo Die Python-Umgebung fehlt. Einrichten mit:
  echo   python -m venv .venv
  echo   .venv\Scripts\pip install -r requirements.txt
  pause
  exit /b 1
)
set "PYTHONPATH=%~dp0"
start "" "%~dp0.venv\Scripts\pythonw.exe" -m poolmaker.gui %*
