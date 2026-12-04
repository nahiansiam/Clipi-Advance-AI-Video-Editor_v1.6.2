# Clipi Professional Installer — v1.6.2

## End-user package

The release ZIP contains exactly three files:
- `installer.exe` — the only Clipi application installer. It is a one-file, windowed PyInstaller executable with an administrator manifest.
- `Create_Desktop_Shortcut.vbs` — optional manual Desktop shortcut creator.
- `INSTALL_GUIDE_EN.txt` — installation and uninstall guide.

The Clipi onedir application, branded `uninstaller.exe`, and detached cleanup helper are embedded in `installer.exe`. The GUI installer copies the app and uninstaller to the selected folder, creates Start Menu shortcuts, optionally creates a Desktop shortcut, and registers the uninstaller in Windows Installed Apps. No separate uninstaller EXE is shipped beside the installer.

## Developer build

Run `installer.bat` from the project root on Windows 10 22H2 / Windows 11 x64 with Python 3.13 x64 and the Python Launcher. This is a developer build script; its console is expected. It logs to `build/installer_build.log` and pauses after success or failure. The resulting `installer/installer.exe` is windowed and does not open a terminal when an end user launches it.

The script runs Python compile checks and the full pytest suite, builds the original Clipi onedir application, packages its payload, builds the internal uninstaller and cleanup helper, then builds the single GUI installer in a staging directory. It verifies the staged release ZIP before publishing the installer files, so a failed build does not remove the previous published installer.

## Uninstallation and data safety

The uninstaller removes only manifest-owned application files, shortcuts and Windows registration. It preserves user projects, original media, exported videos, settings, `%LOCALAPPDATA%/Clipi`, and unmanaged files. The Clipi installation folder itself is intentionally retained after uninstall. A detached cleanup helper removes the installed `uninstaller.exe` after the uninstaller exits, with a reboot deletion fallback if Windows keeps the file locked.

## Validation boundary

Portable automated tests can validate package composition and installer core behavior. Native Windows PyInstaller builds, UAC, Windows Shell COM shortcuts, Installed Apps registration and actual GUI installation/uninstallation must be tested on a Windows host.
