@echo off
setlocal
title La Casa del Contenido — 3D Pixel-Art Agent HQ
set "REPO_ROOT=%~dp0"
if "%REPO_ROOT:~-1%"=="\" set "REPO_ROOT=%REPO_ROOT:~0,-1%"

set "PY=%STUDIO_PYTHON%"
if "%PY%"=="" if exist "%REPO_ROOT%\.venv\Scripts\python.exe" set "PY=%REPO_ROOT%\.venv\Scripts\python.exe"
if "%PY%"=="" if exist "%REPO_ROOT%\studio\.venv\Scripts\python.exe" set "PY=%REPO_ROOT%\studio\.venv\Scripts\python.exe"
if "%PY%"=="" if exist "%USERPROFILE%\.gemini\antigravity\scratch\studio-automation\.venv\Scripts\python.exe" set "PY=%USERPROFILE%\.gemini\antigravity\scratch\studio-automation\.venv\Scripts\python.exe"
if "%PY%"=="" set "PY=python"

echo Checking if 3D Company HQ server is running on http://127.0.0.1:8787 ...
powershell -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8787/api/snapshot -TimeoutSec 2 | Out-Null; exit 0 } catch { exit 1 }"
if errorlevel 1 (
  echo Starting 3D Company HQ server...
  start "3D-HQ-Server" /min "%PY%" "%REPO_ROOT%\studio\hq-server\server.py"
  timeout /t 3 /nobreak >nul
)
echo Opening 3D Pixel-Art Company HQ in Chrome...
start "" "http://127.0.0.1:8787"
