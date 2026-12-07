@echo off
setlocal
title La Casa del Contenido — Telegram Phone Controller
set "STUDIO_DIR=%~dp0"
if "%STUDIO_DIR:~-1%"=="\" set "STUDIO_DIR=%STUDIO_DIR:~0,-1%"
for %%I in ("%STUDIO_DIR%\..") do set "REPO_ROOT=%%~fI"

set "PY=%STUDIO_PYTHON%"
if "%PY%"=="" if exist "%REPO_ROOT%\.venv\Scripts\python.exe" set "PY=%REPO_ROOT%\.venv\Scripts\python.exe"
if "%PY%"=="" if exist "%STUDIO_DIR%\.venv\Scripts\python.exe" set "PY=%STUDIO_DIR%\.venv\Scripts\python.exe"
if "%PY%"=="" if exist "%USERPROFILE%\.gemini\antigravity\scratch\studio-automation\.venv\Scripts\python.exe" set "PY=%USERPROFILE%\.gemini\antigravity\scratch\studio-automation\.venv\Scripts\python.exe"
if "%PY%"=="" set "PY=python"

cd /d "%REPO_ROOT%"
echo Starting Telegram Bot Controller (reads studio\.env)...
"%PY%" "%STUDIO_DIR%\agents\telegram_bot.py"
pause
