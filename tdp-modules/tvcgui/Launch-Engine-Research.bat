@echo off
cd /d "%~dp0"
python engine_research.py
if errorlevel 1 pause
