@echo off
cd /d "%~dp0"
python atlas.py
if errorlevel 1 pause
