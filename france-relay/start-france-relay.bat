@echo off
title La Casa del Contenido — France Publisher & Stats Relay
cd /d "%~dp0"
where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python 3 is not installed yet on this PC.
    echo Download free Python 3.11+ from https://www.python.org/downloads/ (check "Add Python to PATH") then re-run this file!
    pause
    exit /b 1
)
echo Starting La Casa France Relay at http://127.0.0.1:8790 ...
python "%~dp0relay_app.py"
pause
