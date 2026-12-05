@echo off
cd /d "%~dp0"
if exist "..\.venv\Scripts\python.exe" (
  "..\.venv\Scripts\python.exe" roll_capture_gui.py
) else (
  python roll_capture_gui.py
)
