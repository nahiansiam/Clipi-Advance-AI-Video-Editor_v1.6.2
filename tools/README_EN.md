# Clipi auxiliary scripts

These are optional developer or feature-specific helpers, not the Clipi application installer. The only root build entry point is `installer.bat`; the only root shortcut helper is `Create_Desktop_Shortcut.vbs`.

- `developer/run_clipi_debug.bat`: diagnostic source launcher; intentionally shows a console.
- `launchers/run_clipi.vbs` and `launchers/Launch_Clipi.vbs`: console-free source launchers for developers with a prepared `.venv`.
- `optional/install_local_speech_engine.bat`: installs the optional local speech-recognition runtime only. It does not install or update the Clipi application.
