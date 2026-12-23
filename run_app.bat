@echo off
cd /d "%~dp0"
echo Memulai AquaLens dalam mode Aplikasi Desktop...
".venv\Scripts\python.exe" -m app.desktop_app
pause
