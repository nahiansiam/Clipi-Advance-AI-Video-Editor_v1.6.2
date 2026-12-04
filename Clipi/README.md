<p align="center">
  <img src="assets/clipi_logo_reference.png" alt="Clipi logo" width="180">
</p>

<h1 align="center">Clipi — Advanced AI Video Editor</h1>
<p align="center">Local-first video editing and intelligent short-form content creation for Windows.</p>
<p align="center">
  <img alt="Version 1.6.2" src="https://img.shields.io/badge/version-1.6.2-orange">
  <img alt="Windows 10 and 11" src="https://img.shields.io/badge/platform-Windows%2010%20%2F%2011-blue">
  <img alt="Python" src="https://img.shields.io/badge/language-Python-3776AB">
</p>

[User manual](docs/Clipi_User_Manual_v1.6.2.pdf) · [বাংলা README](README_BN.md) · [Changelog](CHANGELOG.md) · [Validation](docs/VALIDATION.md)

## Overview

Clipi combines AI-assisted reel creation and manual video editing in a Windows desktop application. Media processing runs locally using FFmpeg and optional local AI models.

## Highlights

- AI-assisted scene analysis, highlight ranking and batch reel generation.
- Non-destructive multi-track video, audio and text timeline.
- Automatic transcription with optional local Whisper runtime, subtitle editing and SRT import/export.
- Smart subject tracking, vertical reframing, audio enhancement and platform export presets.
- Proxy previews, autosave, crash recovery, customizable themes and adjustable export quality.
- Intel Quick Sync runtime checks with CPU fallback.

## Technology

Python, PySide6 (Qt), FFmpeg/FFprobe, OpenCV, PySceneDetect, optional Faster Whisper and Transformers, PyInstaller, and pytest.

## Availability

This repository package contains desktop source code, not a compiled installer. A Windows installer can be built using the instructions below and published as a GitHub Release after native testing. The official website, browser edition and Android edition are planned, not included or released here.

## Project layout

| Path | Purpose |
| --- | --- |
| `clipi/` | Application logic and desktop UI |
| `assets/` | Branding, icons, themes and startup animation |
| `installer_src/` | Windows installer and uninstaller source |
| `tests/` | Regression tests |
| `docs/` | Current user manual and validation notes |
| `tools/` | Developer and optional runtime launchers |
| `main.py` | Application entry point |
| `installer.bat` | Windows installer build entry point |

## Upgrade history

- **v1.5.0 Stability:** guarded media-source replacement, graceful background-worker shutdown, validated temporary exports, output collision protection, 10–100 second Reel duration persistence, language-specific local transcription caches, and safer installer/uninstaller manifest handling.
- **v1.6.0 Editing:** non-destructive multi-track video/audio/text timeline, local proxy generation, Advanced Subtitle Editor with SRT import/export, 30-second autosave and crash recovery, plus selected-range and split-clip export.
- **v1.6.1 Final Polish:** clip-type-aware Inspector controls, selected-track clip insertion, same-kind cross-track drag-and-drop, integrated timeline video/proxy preview, transcript-to-timeline subtitle synchronization, recovery prompt after the startup intro, and staged installer publication that retains the previous installer if the build fails before publishing.
- **v1.6.2 Stability & Professional Upgrade:** muted tracks no longer extend rendered timeline duration; transcript caches are tied to the selected local Whisper model; manual titles survive subtitle synchronization; background scene/candidate jobs support cancellation; subject tracking uses temporal continuity; optional offline semantic transcript ranking, FFmpeg setup wizard, runtime-tested Intel Quick Sync fallback, adjustable H.264 quality, track mute controls and trim-bounded timeline preview are added.
- Original media remains local and is not overwritten by editing or export.

## Quick start from the source ZIP

On Windows 10/11 x64, extract the source ZIP and double-click **`RUN_CLIPI_WINDOWS.bat`**. It creates a local `.venv`, installs the required Python desktop packages and launches Clipi. The first setup requires internet for Python packages. FFmpeg and FFprobe are separate local tools; open Settings → FFmpeg Setup Wizard and select the folder containing both executables. After dependencies and tools are installed, video analysis, editing and export run locally.

Optional semantic transcript ranking in the source environment requires the packages in `requirements-ai-semantic.txt` and a user-supplied local zero-shot NLI model folder. The compact Windows installer does not bundle the large optional transformer runtime or model weights. Clipi loads a selected model with `local_files_only=True`; it does not download the model or send transcripts to a remote service.

## End-user installation

1. After building or obtaining a published release ZIP, extract it.
2. Double-click **installer.exe**. This is the only application installer distributed to users.
3. Approve the Windows UAC prompt and follow the Clipi-branded graphical wizard.
4. Choose the installation folder (default: `C:\Program Files\Clipi`).
5. On the completion page, leave **Launch Clipi now** and **Create Desktop Shortcut** selected if desired, then click Finish.

The end-user `installer.exe` is built with PyInstaller windowed mode. It opens the graphical setup and does not show a terminal. The branded uninstaller is embedded inside `installer.exe`, installed into the selected Clipi folder, and registered with Windows Settings > Apps > Installed Apps and the Start Menu. A separate uninstaller executable is not included beside the installer in the release ZIP.

## Uninstallation

Open Windows Settings > Apps > Installed Apps > Clipi > Uninstall, or use **Uninstall Clipi** in the Start Menu. The branded uninstaller removes only manifest-owned application files and shortcuts. It preserves `%LOCALAPPDATA%\Clipi`, projects, imported/original media, exported videos, settings and unmanaged files. The Clipi installation folder itself is retained after uninstall.

## Source project and developer build

The source project contains one root build entry point: **`installer.bat`**. It prepares an isolated Python 3.13 x64 build environment, runs compile checks and the regression suite, builds the Clipi application, embeds the branded uninstaller, and creates a staged installer release.

**Important distinction:** `installer.bat` is a developer build script, so its console window is expected while compiling. It writes `build\installer_build.log` and pauses on success or failure. End users must double-click the generated `installer\installer.exe`, not `installer.bat`.

Build requirements: Windows 10 22H2 / Windows 11 x64, Python 3.13 x64 and the Python Launcher (`py`). Run `installer.bat` from the extracted project root. It produces:

- `installer\installer.exe` — the single end-user GUI installer (no terminal).
- `installer\Create_Desktop_Shortcut.vbs` — optional manual Desktop shortcut creator.
- `installer\INSTALL_GUIDE_EN.txt` — end-user instructions.
- `Clipi_Professional_Installer_v1.6.2.zip` — distributable release ZIP containing those three files only.

The build creates and validates the new EXE and ZIP in a staging directory before publishing them. If compilation or staged validation fails, the previous published installer remains in place. Build output folders are generated artifacts; application source and user data are not deleted by the build script.

## Project scripts

- `RUN_CLIPI_WINDOWS.bat` — creates `.venv`, installs required desktop packages and launches the source application.
- `Create_Desktop_Shortcut.vbs` — creates a Desktop shortcut for the registered installed app, or for a developer source checkout.
- `tools\launchers\run_clipi.vbs` — console-free launcher for a developer source checkout.
- `tools\developer\run_clipi_debug.bat` — diagnostic launcher; intentionally opens a console.
- `tools\optional\install_local_speech_engine.bat` — optional local speech runtime installer, not the Clipi application installer.

The obsolete `setup_clipi.bat` terminal-based application setup is not part of this release.

## Tests and validation boundary

Run `python -m compileall -q main.py clipi installer_src tests` and `python -m pytest -q` from the project root. Portable tests cover the installer core, package composition, build layout, project recovery, subtitles, timeline rendering, cache invalidation, FFmpeg setup validation, export quality and muted-track behavior. Native Windows PyInstaller builds, UAC, Windows Shell shortcuts, Installed Apps registration, GPU behavior and the real graphical install/uninstall workflow must be verified on Windows; they cannot be executed in this Linux build environment.

## Privacy

Clipi's existing local-first media-processing design is preserved. Original videos/audio and exports are not uploaded by the installer or by the local editing workflow.

## Licensing and attribution

No open-source license has been selected for this package. Public visibility does not grant permission to redistribute or modify the code. The project owner should confirm source and asset rights and third-party license obligations before public distribution. See [publication checklist](docs/PUBLISHING.md).
---

## 👨‍💻 About the Developer

<img src="https://github.com/nahiansiam.png" width="110" align="right" alt="Developer profile">

### Nahian Kabir Siam

**Developer & Creator of Clipi**

📍 Bangladesh

Passionate about software development, artificial
intelligence, automation, and building practical
technology solutions.

Clipi is an independently developed project designed
to make intelligent video editing and short-form
content creation more accessible.

### Connect with Me

[![GitHub](https://img.shields.io/badge/GitHub-nahiansiam-181717?style=for-the-badge&logo=github)](https://github.com/nahiansiam)

---

<div align="center">

### Designed & Developed by Nahian Kabir Siam

**Built with passion, creativity, and technology.**

© 2026 Nahian Kabir Siam — Clipi

</div>
