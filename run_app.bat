@echo off
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" (
    set "PY=.venv\Scripts\python.exe"
) else (
    set "PY=python"
)

echo Memulai AquaLens AI dalam mode Aplikasi Desktop...
"%PY%" -m app.desktop_app
pause
