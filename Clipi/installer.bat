@echo off
setlocal EnableExtensions DisableDelayedExpansion

rem Clipi developer build entry point.
rem This batch file builds the GUI-only release executable; it is not the end-user installer.
cd /d "%~dp0"
if errorlevel 1 goto :fatal
set "ROOT=%CD%"
set "BUILD_ENV=%ROOT%\.build_venv"
set "PY=%BUILD_ENV%\Scripts\python.exe"
set "BUILD=%ROOT%\build\installer"
set "SPECS=%BUILD%\specs"
set "RELEASE=%ROOT%\installer"
set "STAGING=%BUILD%\release_staging"
set "INSTALLER_DIST=%BUILD%\installer_dist"
set "STAGED_RELEASE_ZIP=%BUILD%\Clipi_Professional_Installer_v1.6.2.zip"
set "FINAL_RELEASE_ZIP=%ROOT%\Clipi_Professional_Installer_v1.6.2.zip"
set "ICON=%ROOT%\assets\clipi.ico"
set "LOGO=%ROOT%\assets\clipi_logo_reference.png"
set "GUI=%ROOT%\installer_src\installer_gui.py"
set "CLEANUP=%ROOT%\installer_src\cleanup_helper.py"
set "PAYLOAD_SCRIPT=%ROOT%\installer_src\package_payload.py"
set "RELEASE_SCRIPT=%ROOT%\installer_src\package_release.py"
set "GUIDE=%ROOT%\installer_src\INSTALL_GUIDE_EN.txt"
set "SHORTCUT_SCRIPT=%ROOT%\Create_Desktop_Shortcut.vbs"
set "LOG=%ROOT%\build\installer_build.log"
set "CLIPI_BUILD_LOG=%LOG%"

if not exist "%ROOT%\build" mkdir "%ROOT%\build" >nul 2>&1
>"%LOG%" echo Clipi v1.6.2 Windows build log
>>"%LOG%" echo Started: %DATE% %TIME%
>>"%LOG%" echo Project: "%ROOT%"

echo.
echo ============================================================
echo             CLIPI v1.6.2 - WINDOWS BUILD
echo ============================================================
echo This developer build window is expected.
echo The final installer\installer.exe is a GUI application and
 echo does not open a terminal when an end user launches it.
echo.

for %%F in (requirements-dev.txt Clipi.spec "%ICON%" "%LOGO%" "%GUI%" "%CLEANUP%" "%PAYLOAD_SCRIPT%" "%RELEASE_SCRIPT%" "%GUIDE%" "%SHORTCUT_SCRIPT%") do (
    if not exist "%%~F" (
        echo ERROR: Required project file is missing: %%~F
        >>"%LOG%" echo ERROR: Required project file is missing: %%~F
        goto :failed
    )
)

if exist "%PY%" (
    "%PY%" -c "import sys, struct; raise SystemExit(0 if sys.version_info[:2] == (3, 13) and struct.calcsize('P') == 8 else 1)" >nul 2>&1
    if errorlevel 1 (
        echo Existing build environment is not Python 3.13 x64. Recreating it...
        >>"%LOG%" echo Existing build environment is not Python 3.13 x64. Recreating it.
        rmdir /s /q "%BUILD_ENV%"
    )
)

if not exist "%PY%" (
    echo [1/9] Creating the isolated Python 3.13 x64 build environment...
    py -3.13 -c "import sys, struct; raise SystemExit(0 if sys.version_info[:2] == (3, 13) and struct.calcsize('P') == 8 else 1)" >nul 2>&1
    if not errorlevel 1 (
        py -3.13 -m venv "%BUILD_ENV%" >>"%LOG%" 2>&1
    ) else (
        where python >nul 2>&1
        if errorlevel 1 (
            echo ERROR: Python 3.13 x64 was not found. Install it and enable the Python Launcher or PATH entry.
            >>"%LOG%" echo ERROR: Python 3.13 x64 was not found.
            goto :failed
        )
        python -c "import sys, struct; raise SystemExit(0 if sys.version_info[:2] == (3, 13) and struct.calcsize('P') == 8 else 1)" >nul 2>&1
        if errorlevel 1 (
            echo ERROR: The 'python' command is not Python 3.13 x64.
            >>"%LOG%" echo ERROR: The 'python' command is not Python 3.13 x64.
            goto :failed
        )
        python -m venv "%BUILD_ENV%" >>"%LOG%" 2>&1
    )
    if errorlevel 1 goto :failed
)

if not exist "%PY%" (
    echo ERROR: The isolated Python environment could not be created.
    >>"%LOG%" echo ERROR: The isolated Python environment could not be created.
    goto :failed
)

"%PY%" -c "import sys, struct; print(sys.version); raise SystemExit(0 if sys.version_info[:2] == (3, 13) and struct.calcsize('P') == 8 else 1)" >>"%LOG%" 2>&1
if errorlevel 1 (
    echo ERROR: The build environment must use Python 3.13 x64.
    >>"%LOG%" echo ERROR: The build environment must use Python 3.13 x64.
    goto :failed
)

echo [2/9] Installing and verifying build dependencies...
"%PY%" -m pip install --upgrade pip >>"%LOG%" 2>&1
if errorlevel 1 goto :failed
"%PY%" -m pip install -r "%ROOT%\requirements-dev.txt" pyinstaller >>"%LOG%" 2>&1
if errorlevel 1 goto :failed
"%PY%" -m pip check >>"%LOG%" 2>&1
if errorlevel 1 goto :failed
"%PY%" -c "from PIL import Image; import numpy, PySide6, PyInstaller; print('Build dependencies OK')" >>"%LOG%" 2>&1
if errorlevel 1 goto :failed
"%PY%" -c "import sys; sys.path.insert(0, r'%ROOT%\installer_src'); import installer_core; print('Installer core import OK')" >>"%LOG%" 2>&1
if errorlevel 1 goto :failed

echo [3/9] Running Python compile checks and regression tests...
"%PY%" -m compileall -q "%ROOT%\main.py" "%ROOT%\clipi" "%ROOT%\installer_src" "%ROOT%\tests" >>"%LOG%" 2>&1
if errorlevel 1 goto :failed
"%PY%" -m pytest -q "%ROOT%\tests" >>"%LOG%" 2>&1
if errorlevel 1 goto :failed

echo [4/9] Building the original Clipi application...
if exist "%ROOT%\dist\Clipi" rmdir /s /q "%ROOT%\dist\Clipi"
if exist "%ROOT%\build\Clipi" rmdir /s /q "%ROOT%\build\Clipi"
"%PY%" -m PyInstaller --noconfirm --clean "%ROOT%\Clipi.spec" >>"%LOG%" 2>&1
if errorlevel 1 goto :failed
if not exist "%ROOT%\dist\Clipi\Clipi.exe" (
    echo ERROR: PyInstaller did not create dist\Clipi\Clipi.exe.
    >>"%LOG%" echo ERROR: PyInstaller did not create dist\Clipi\Clipi.exe.
    goto :failed
)

echo [5/9] Packaging the application payload...
if not exist "%BUILD%" mkdir "%BUILD%"
"%PY%" "%PAYLOAD_SCRIPT%" --source "%ROOT%\dist\Clipi" --output "%BUILD%\Clipi_payload.zip" >>"%LOG%" 2>&1
if errorlevel 1 goto :failed

rem Remove only generated installer build/release artifacts, never application source or user data.
if exist "%BUILD%\helper_dist" rmdir /s /q "%BUILD%\helper_dist"
if exist "%BUILD%\helper_work" rmdir /s /q "%BUILD%\helper_work"
if exist "%BUILD%\uninstaller_dist" rmdir /s /q "%BUILD%\uninstaller_dist"
if exist "%BUILD%\uninstaller_work" rmdir /s /q "%BUILD%\uninstaller_work"
if exist "%BUILD%\installer_work" rmdir /s /q "%BUILD%\installer_work"
if exist "%INSTALLER_DIST%" rmdir /s /q "%INSTALLER_DIST%"
if exist "%STAGING%" rmdir /s /q "%STAGING%"
if exist "%STAGED_RELEASE_ZIP%" del /q "%STAGED_RELEASE_ZIP%"
if exist "%SPECS%" rmdir /s /q "%SPECS%"
mkdir "%BUILD%\helper_dist" 2>nul
mkdir "%BUILD%\helper_work" 2>nul
mkdir "%BUILD%\uninstaller_dist" 2>nul
mkdir "%BUILD%\uninstaller_work" 2>nul
mkdir "%BUILD%\installer_work" 2>nul
mkdir "%INSTALLER_DIST%" 2>nul
mkdir "%STAGING%" 2>nul
mkdir "%SPECS%" 2>nul
if not exist "%RELEASE%" mkdir "%RELEASE%"

echo [6/9] Building the silent detached cleanup helper...
"%PY%" -m PyInstaller --noconfirm --clean --onefile --windowed --name clipi_cleanup --distpath "%BUILD%\helper_dist" --workpath "%BUILD%\helper_work" --specpath "%SPECS%" "%CLEANUP%" >>"%LOG%" 2>&1
if errorlevel 1 goto :failed
if not exist "%BUILD%\helper_dist\clipi_cleanup.exe" goto :failed

echo [7/9] Building the branded GUI uninstaller (embedded in installer.exe)...
"%PY%" -m PyInstaller --noconfirm --clean --onefile --windowed --uac-admin --name uninstaller --icon "%ICON%" --paths "%ROOT%\installer_src" --hidden-import installer_core --add-data "%LOGO%;assets" --add-data "%ICON%;assets" --add-data "%BUILD%\helper_dist\clipi_cleanup.exe;payload" --distpath "%BUILD%\uninstaller_dist" --workpath "%BUILD%\uninstaller_work" --specpath "%SPECS%" "%GUI%" >>"%LOG%" 2>&1
if errorlevel 1 goto :failed
if not exist "%BUILD%\uninstaller_dist\uninstaller.exe" goto :failed

echo [8/9] Building the single branded GUI installer.exe...
"%PY%" -m PyInstaller --noconfirm --clean --onefile --windowed --uac-admin --name installer --icon "%ICON%" --paths "%ROOT%\installer_src" --hidden-import installer_core --add-data "%LOGO%;assets" --add-data "%ICON%;assets" --add-data "%BUILD%\Clipi_payload.zip;payload" --add-data "%BUILD%\uninstaller_dist\uninstaller.exe;payload" --distpath "%INSTALLER_DIST%" --workpath "%BUILD%\installer_work" --specpath "%SPECS%" "%GUI%" >>"%LOG%" 2>&1
if errorlevel 1 goto :failed
if not exist "%INSTALLER_DIST%\installer.exe" goto :failed

echo [9/9] Verifying a staged release before replacing any existing installer...
copy /Y "%INSTALLER_DIST%\installer.exe" "%STAGING%\installer.exe" >nul
if errorlevel 1 goto :failed
copy /Y "%GUIDE%" "%STAGING%\INSTALL_GUIDE_EN.txt" >nul
if errorlevel 1 goto :failed
copy /Y "%SHORTCUT_SCRIPT%" "%STAGING%\Create_Desktop_Shortcut.vbs" >nul
if errorlevel 1 goto :failed
"%PY%" "%RELEASE_SCRIPT%" --release-dir "%STAGING%" --output "%STAGED_RELEASE_ZIP%" >>"%LOG%" 2>&1
if errorlevel 1 goto :failed

rem Publish only after the staged EXE and ZIP both pass validation. Existing
rem release files remain untouched if any earlier build step fails.
copy /Y "%STAGING%\installer.exe" "%RELEASE%\installer.exe" >nul
if errorlevel 1 goto :failed
copy /Y "%STAGING%\INSTALL_GUIDE_EN.txt" "%RELEASE%\INSTALL_GUIDE_EN.txt" >nul
if errorlevel 1 goto :failed
copy /Y "%STAGING%\Create_Desktop_Shortcut.vbs" "%RELEASE%\Create_Desktop_Shortcut.vbs" >nul
if errorlevel 1 goto :failed
move /Y "%STAGED_RELEASE_ZIP%" "%FINAL_RELEASE_ZIP%" >nul
if errorlevel 1 goto :failed

>>"%LOG%" echo BUILD COMPLETED: %DATE% %TIME%
echo.
echo ============================================================
echo BUILD COMPLETED SUCCESSFULLY
echo ============================================================
echo End-user installer: %RELEASE%\installer.exe
echo Desktop shortcut helper: %RELEASE%\Create_Desktop_Shortcut.vbs
echo Release ZIP: %FINAL_RELEASE_ZIP%
echo Build log: %LOG%
echo.
echo IMPORTANT: Double-click installer\installer.exe to open the
 echo Clipi graphical setup. It is built with --windowed and will
 echo not open a terminal. This .bat file is only for developers.
echo.
start "" explorer "%RELEASE%"
pause
exit /b 0

:failed
echo.
echo ============================================================
echo BUILD FAILED - THE RELEASE WAS NOT MARKED AS SUCCESSFUL
echo ============================================================
echo The window will stay open. The last build-log lines follow.
echo Full log: %LOG%
if exist "%LOG%" powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-Content -LiteralPath $env:CLIPI_BUILD_LOG -Tail 80"
echo.
echo Fix the first ERROR shown above, then run installer.bat again.
pause
exit /b 1

:fatal
echo Could not open the Clipi project folder.
pause
exit /b 1
