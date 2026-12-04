"""Clipi v1.6.2 — Advanced AI Video Editor."""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

# Optional faster-whisper can be installed separately for a frozen Windows build.
# Its venv lives in LocalAppData; only Python packages are added to sys.path.
# Original media and all derived content remain local.
_SPEECH_DLL_HANDLES = []
_speech_root = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local"))) / "Clipi" / "speech-runtime"
_speech_site = _speech_root / "Lib" / "site-packages"
if _speech_site.is_dir():
    sys.path.insert(0, str(_speech_site))
    if os.name == "nt" and hasattr(os, "add_dll_directory"):
        for _dll_dir in (
            _speech_site / "ctranslate2",
            _speech_site / "ctranslate2.libs",
            _speech_site / "av",
            _speech_site / "av.libs",
            _speech_site / "onnxruntime" / "capi",
        ):
            if _dll_dir.is_dir():
                try:
                    _SPEECH_DLL_HANDLES.append(os.add_dll_directory(str(_dll_dir)))
                except OSError:
                    pass

# Suppress noisy Qt Multimedia backend probing in normal windowed launches.
# The Debug launcher can override this with QT_LOGGING_RULES=true.
os.environ.setdefault("QT_LOGGING_RULES", "qt.multimedia.*=false")

from PySide6.QtCore import QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import QApplication, QMessageBox, QVBoxLayout, QWidget

from clipi import __version__
from clipi.core import app_dir
from clipi.ui.main_window import ClipiWindow


def configure_error_logging() -> Path:
    """Write diagnostics to a user-local log instead of requiring a console window."""
    base = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Clipi" / "logs"
    try:
        base.mkdir(parents=True, exist_ok=True)
    except OSError:
        base = app_dir() / "logs"
        base.mkdir(parents=True, exist_ok=True)
    log_path = base / "clipi.log"
    logging.basicConfig(
        filename=str(log_path),
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
        encoding="utf-8",
    )
    return log_path


def configure_windows_app_identity() -> None:
    """Give Windows a stable Clipi identity so the taskbar uses the app icon, not Python's."""
    if os.name != "nt":
        return
    try:
        import ctypes
        shell32 = ctypes.windll.shell32
        shell32.SetCurrentProcessExplicitAppUserModelID.argtypes = [ctypes.c_wchar_p]
        shell32.SetCurrentProcessExplicitAppUserModelID.restype = ctypes.c_long
        shell32.SetCurrentProcessExplicitAppUserModelID("NahianKabirSiam.Clipi.AdvancedAIVideoEditor")
    except Exception:
        # Icon assignment below still works if the optional Windows identity API is unavailable.
        logging.debug("Could not set Windows AppUserModelID", exc_info=True)


def resolve_app_icon() -> QIcon:
    """Load the packaged multi-resolution ICO first, with source-art fallbacks."""
    assets = app_dir() / "assets"
    for filename in ("clipi.ico", "clipi_logo_reference.png", "clipi_logo.svg"):
        candidate = assets / filename
        if candidate.is_file():
            icon = QIcon(str(candidate))
            if not icon.isNull():
                return icon
    return QIcon()


class StartupIntroWindow(QWidget):
    """Play the bundled Clipi cinematic intro before showing the main app."""

    finished = Signal()

    def __init__(self, media_path: Path, parent=None):
        super().__init__(parent)
        self._media_path = Path(media_path)
        self._done = False
        self._hold_until_ready = False
        self._pending_finish = False
        self.setWindowTitle("Clipi Intro")
        # The intro is a separate top-level native window on Windows. Set its
        # icon explicitly before the native window is created so the taskbar
        # shows the Clipi logo from the first intro frame, not the generic
        # Windows/Qt window icon.
        app = QApplication.instance()
        app_icon = app.windowIcon() if app is not None else QIcon()
        if app_icon.isNull():
            app_icon = resolve_app_icon()
        if not app_icon.isNull():
            self.setWindowIcon(app_icon)
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setStyleSheet("background: #000000;")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.video_widget = QVideoWidget(self)
        layout.addWidget(self.video_widget)

        self.player = QMediaPlayer(self)
        self.audio_output = QAudioOutput(self)
        self.audio_output.setVolume(0.8)
        self.player.setAudioOutput(self.audio_output)
        self.player.setVideoOutput(self.video_widget)
        self.player.mediaStatusChanged.connect(self._on_media_status_changed)
        self.player.errorOccurred.connect(self._on_error)

        self._safety_timer = QTimer(self)
        self._safety_timer.setSingleShot(True)
        self._safety_timer.timeout.connect(self.finish)

    def hold_until_main_ready(self) -> None:
        """Keep the branded intro covering the desktop until the editor is ready."""
        self._hold_until_ready = True

    def release_when_main_ready(self) -> None:
        self._hold_until_ready = False
        if self._pending_finish:
            self._complete_finish()

    def start(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            geo = screen.availableGeometry()
            width = max(880, min(geo.width() - 120, 1280))
            height = max(495, min(geo.height() - 120, 720))
            self.resize(width, height)
            self.move(geo.center().x() - width // 2, geo.center().y() - height // 2)
        else:
            self.resize(1280, 720)
        self.player.setSource(QUrl.fromLocalFile(str(self._media_path)))
        self.showFullScreen()
        self.raise_()
        self.activateWindow()
        self.player.play()
        self._safety_timer.start(30000)

    def _on_media_status_changed(self, status) -> None:
        if status == QMediaPlayer.MediaStatus.LoadedMedia:
            duration = self.player.duration()
            if duration and duration > 0:
                self._safety_timer.start(min(45000, max(3000, int(duration) + 1500)))
        elif status == QMediaPlayer.MediaStatus.EndOfMedia:
            self.finish()
        elif status == QMediaPlayer.MediaStatus.InvalidMedia:
            logging.warning("Startup intro media is invalid: %s", self._media_path)
            self.finish()

    def _on_error(self, error, error_string) -> None:
        if error != QMediaPlayer.Error.NoError:
            logging.warning("Startup intro playback error: %s", error_string or error)
            self.finish()

    def finish(self) -> None:
        if self._done:
            return
        self._safety_timer.stop()
        try:
            self.player.stop()
        except Exception:
            logging.debug("Could not stop intro player cleanly", exc_info=True)
        if self._hold_until_ready:
            # Do not expose the Windows desktop or a half-created editor window
            # if the intro ends before the editor has finished initializing.
            self._pending_finish = True
            return
        self._complete_finish()

    def _complete_finish(self) -> None:
        if self._done:
            return
        self._done = True
        self._pending_finish = False
        self.hide()
        self.finished.emit()
        self.close()


def should_play_startup_intro() -> bool:
    if os.environ.get("CLIPI_SKIP_STARTUP_INTRO", "").strip() == "1":
        return False
    platform = os.environ.get("QT_QPA_PLATFORM", "").strip().lower()
    if platform in {"offscreen", "minimal"}:
        return False
    return True


def main() -> int:
    log_path = configure_error_logging()
    configure_windows_app_identity()
    app = QApplication(sys.argv)
    app.setApplicationName("Clipi")
    app.setApplicationVersion(__version__)
    app.setOrganizationName("Nahian Kabir Siam")
    app_icon = resolve_app_icon()
    if not app_icon.isNull():
        app.setWindowIcon(app_icon)

    def handle_exception(exc_type, exc_value, exc_traceback):
        logging.critical("Unhandled application exception", exc_info=(exc_type, exc_value, exc_traceback))
        QMessageBox.critical(
            None,
            "Clipi encountered an error",
            f"An unexpected error occurred. A diagnostic log was saved here:\n{log_path}\n\n{exc_value}",
        )

    sys.excepthook = handle_exception
    intro_path = app_dir() / "assets" / "Clipi_Logo_Cinematic_2K_120fps.mp4"
    use_intro = intro_path.is_file() and should_play_startup_intro()
    intro = StartupIntroWindow(intro_path) if use_intro else None
    state = {"window": None, "main_ready": False, "intro_finished": False}

    def show_main_window():
        window = state["window"]
        if window is None:
            state["intro_finished"] = True
            return
        # Reveal the editor only after its native window has been fully built.
        # This prevents a tiny white/blank Clipi window flashing before the intro.
        window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, False)
        if getattr(window, "display_mode", "Full Screen") == "Windowed":
            window.showNormal()
            window.resize(1500, 940)
        else:
            window.showFullScreen()
        window.raise_()
        window.activateWindow()
        # The recovery dialog must not appear behind or over the branded intro.
        # This callback runs only after the intro has emitted `finished` (or
        # immediately after the main window is shown when the intro is skipped).
        QTimer.singleShot(500, window.offer_recovery)
        logging.info("Clipi %s started in %s mode", __version__,
                     getattr(window, "display_mode", "Full Screen"))

    def build_editor_window():
        try:
            # The cinematic intro is already on screen before the editor is
            # constructed. This masks Qt's transient empty native window and
            # keeps the desktop from flashing during slower first launches.
            window = ClipiWindow()
            state["window"] = window
            state["main_ready"] = True
            if intro is not None:
                window._startup_intro = intro
                # The intro is already fullscreen; show the prepared editor
                # underneath it without exposing a blank native window.
                window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, False)
                if getattr(window, "display_mode", "Full Screen") == "Windowed":
                    window.showNormal()
                    window.resize(1500, 940)
                else:
                    window.showFullScreen()
                window.raise_()
                intro.raise_()
                intro.activateWindow()
                intro.release_when_main_ready()
            else:
                show_main_window()
        except Exception as exc:
            logging.exception("Clipi failed during startup")
            if intro is not None:
                intro.close()
            QMessageBox.critical(
                None,
                "Clipi could not start",
                f"Clipi could not start. See the diagnostic log:\n{log_path}\n\n{exc}",
            )
            app.exit(1)

    if intro is not None:
        intro.hold_until_main_ready()
        intro.finished.connect(show_main_window)
        intro.start()
        # Build the full editor after the branded fullscreen intro is visible.
        QTimer.singleShot(0, build_editor_window)
    else:
        build_editor_window()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
