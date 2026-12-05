# PyInstaller onedir build for Clipi. Run on Windows with the project venv active.
from PyInstaller.utils.hooks import collect_all, collect_submodules

pyside_datas, pyside_binaries, pyside_hidden = collect_all("PySide6")
scenedetect_hidden = collect_submodules("scenedetect")
cv2_hidden = collect_submodules("cv2")
numpy_hidden = collect_submodules("numpy")

block_cipher = None

a = Analysis(
    ["main.py"],
    pathex=["."],
    binaries=pyside_binaries,
    datas=pyside_datas + [("assets", "assets"), ("docs", "docs"), ("clipi/speech_helper.py", "clipi")],
    hiddenimports=(pyside_hidden + scenedetect_hidden + cv2_hidden + numpy_hidden + [
        "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets",
        "PySide6.QtGui", "PySide6.QtWidgets", "PySide6.QtCore",
    ]),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "pytest", "unittest"],
    noarchive=False,
    optimize=1,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Clipi",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="assets/clipi.ico",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="Clipi",
)
