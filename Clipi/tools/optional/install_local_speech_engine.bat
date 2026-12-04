@echo off
setlocal EnableExtensions
 title Clipi Optional Local Speech Runtime - v1.6.2
set "TOOLS_DIR=%~dp0.."
for %%I in ("%TOOLS_DIR%\..") do set "APP_DIR=%%~fI"
set "SPEECH_HOME=%LOCALAPPDATA%\Clipi\speech-runtime"
set "PY=%SPEECH_HOME%\Scripts\python.exe"
if not exist "%PY%" (
    where py >nul 2>&1
    if errorlevel 1 goto :failed
    py -3.13 -m venv "%SPEECH_HOME%"
    if errorlevel 1 goto :failed
)

echo Installing the optional local speech runtime. Original media remains on this PC.
"%PY%" -m pip install --upgrade pip
if errorlevel 1 goto :failed
"%PY%" -m pip install -r "%APP_DIR%\requirements-ai-optional.txt"
if errorlevel 1 goto :failed
"%PY%" -c "import av, faster_whisper; assert int(av.__version__.split('.')[0]) < 19; print('Speech runtime ready - PyAV', av.__version__)"
if errorlevel 1 goto :failed

echo Speech runtime installed. Select a local faster-whisper model folder in Clipi.
pause
endlocal
exit /b 0

:failed
echo Optional speech runtime installation failed. Clipi's other editing features remain available.
pause
endlocal
exit /b 1
