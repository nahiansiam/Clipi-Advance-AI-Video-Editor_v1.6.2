@echo off
setlocal EnableExtensions
cd /d "%~dp0"
if errorlevel 1 goto :failed

echo ============================================================
echo                 CLIPI v1.6.2 - FIRST RUN
echo ============================================================
echo This prepares a local Python environment and launches Clipi.
echo Original videos and audio are never uploaded.
echo.

set "PY=python"
py -3.13 --version >nul 2>&1
if not errorlevel 1 set "PY=py -3.13"

if not exist ".venv\Scripts\python.exe" (
    echo [1/3] Creating the local Python environment...
    %PY% -m venv .venv
    if errorlevel 1 goto :failed
)

echo [2/3] Installing or updating Clipi's required desktop packages...
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto :failed
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto :failed

echo [3/3] Starting Clipi...
".venv\Scripts\python.exe" main.py
if errorlevel 1 goto :failed
exit /b 0

:failed
echo.
echo Clipi setup or launch failed. Check the message above and try again.
pause
exit /b 1
