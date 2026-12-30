@echo off
cd /d "%~dp0"
python -m experiment dashboard
if errorlevel 1 pause
