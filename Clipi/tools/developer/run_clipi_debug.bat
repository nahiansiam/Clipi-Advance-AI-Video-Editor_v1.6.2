@echo off
setlocal EnableExtensions
 title Clipi Debug Launcher - v1.6.2
set "TOOLS_DIR=%~dp0.."
for %%I in ("%TOOLS_DIR%\..") do set "APP_DIR=%%~fI"
set "PY=%APP_DIR%\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=%APP_DIR%\.build_venv\Scripts\python.exe"

if not exist "%PY%" (
    echo Clipi developer Python environment was not found.
    echo Run installer.bat to prepare the build environment, or use installer\installer.exe for normal installation.
    pause
    exit /b 1
)

set "QT_LOGGING_RULES=qt.multimedia.*=true"
"%PY%" "%APP_DIR%\main.py"
if errorlevel 1 (
    echo.
    echo Clipi closed with an error. See the log in %%LOCALAPPDATA%%\Clipi\logs\clipi.log.
    pause
)
endlocal
