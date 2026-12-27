@echo off
setlocal
cd /d "%~dp0"
python -I -B "examples\study\web\server.py" --open
if errorlevel 1 pause
