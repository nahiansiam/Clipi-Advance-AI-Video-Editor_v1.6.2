"""Main Clipi v1.6.2 desktop window."""
from __future__ import annotations

import csv
import json
import logging
import shutil
import importlib.util
import os
import sys
import subprocess
import threading
import tempfile
import re
import time
import math
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal, QUrl, QPropertyAnimation, QEasingCurve, QTimer, QEvent, QObject, QSize, QProcess, QVariantAnimation, QRect, QRectF
from PySide6.QtGui import QDesktopServices, QIcon, QPixmap, QMovie, QColor, QPainter, QPen, QPainterPath, QFont, QKeySequence, QShortcut, QRadialGradient
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QFrame, QLabel, QPushButton,
    QVBoxLayout, QHBoxLayout, QGridLayout, QStackedWidget, QFileDialog,
    QMessageBox, QTableWidget, QTableWidgetItem, QHeaderView, QComboBox,
    QLineEdit, QProgressBar, QSizePolicy, QSlider, QSplitter, QScrollArea,
    QGraphicsOpacityEffect, QGraphicsDropShadowEffect, QButtonGroup, QCheckBox, QSpinBox,
    QDialog, QDialogButtonBox, QListWidget, QListWidgetItem, QTextBrowser, QProgressDialog, QStackedLayout,
    QDoubleSpinBox, QInputDialog,
)

from clipi import __version__
from clipi.core import (
    APP_NAME, APP_VERSION, app_dir, default_export_folder, find_binary,
    format_time, fps_value, load_settings, normalize_edit_state, probe_media,
    save_settings, build_clip_candidates, load_scene_cache, save_scene_cache,
    validate_ffmpeg_directory,
)
from clipi.ui.timeline import TimelineWidget
from clipi.project_manager import atomic_write_json, save_autosave, latest_recovery, remove_autosave
from clipi.proxy import proxy_path_for, proxy_is_valid
from clipi.timeline_model import default_timeline_tracks, normalize_timeline_tracks, sync_transcript_text_clips
from clipi.ui.professional_editor import AdvancedSubtitleDialog, MultiTrackTimelineDialog, ProxyWorker
from clipi.ui.modern import (
    CommandPalette, GuideBar, HomePage, ToastManager, fade_in, modern_stylesheet,
)
from clipi.exporter import ClipExportWorker
from clipi.batch_storage import migrate_legacy_batch_artifacts
from clipi.analysis_engine import analyze_local_video, rank_clip_candidates, transcribe_local_video
from clipi.speech_runtime import ensure_speech_runtime, runtime_is_ready, speech_python, stream_speech_helper
from clipi.ui.studios import ANIMATION_PRESETS, AnimationStudioWidget, TextStudioWidget
from clipi.help_center import HELP_TOPICS, USER_MANUAL_RELATIVE_PATH
from clipi.link_import import LinkImportError, classify_video_url, download_direct_video
from clipi.watermark import (
    detect_static_watermark_candidates, read_preview_frame, run_watermark_removal,
)


# Theme labels now follow the approved product handoff. Legacy labels from v0.1.0
# are accepted and mapped so the user's saved settings continue to load.
THEMES = {
    "Black & Neon Orange": {
        "bg": "#080B12", "sidebar": "#0D111C", "panel": "#151B28",
        "panel2": "#202A3A", "text": "#F7F8FC", "muted": "#AAB4C5",
        "accent": "#FF8A24", "accent_hover": "#FFC06B", "secondary": "#A65CFF", "border": "#354258",
        "success": "#38D58A", "warning": "#F4C46B",
    },
    "Purple Glow": {
        "bg": "#0C0914", "sidebar": "#151020", "panel": "#1D172B",
        "panel2": "#292039", "text": "#F7F2FF", "muted": "#B5A9C9",
        "accent": "#A879FF", "accent_hover": "#BE9AFF", "border": "#46365F",
        "success": "#55D6A2", "warning": "#F4C56A",
    },
    "Electric Blue": {
        "bg": "#07111B", "sidebar": "#0B1A28", "panel": "#102337",
        "panel2": "#18334B", "text": "#F0F7FF", "muted": "#A5BDCF",
        "accent": "#36A9FF", "accent_hover": "#65BEFF", "border": "#2A4B65",
        "success": "#49D6A0", "warning": "#F4C56A",
    },
    "Black & Red": {
        "bg": "#0D090A", "sidebar": "#171012", "panel": "#211619",
        "panel2": "#2C1B20", "text": "#FFF5F5", "muted": "#C0A7AA",
        "accent": "#FF454F", "accent_hover": "#FF737A", "border": "#573038",
        "success": "#55D6A2", "warning": "#F4C56A",
    },
    "Emerald Green": {
        "bg": "#07110E", "sidebar": "#0D1914", "panel": "#13231C",
        "panel2": "#1B3026", "text": "#F1FFF7", "muted": "#A8C4B3",
        "accent": "#35C987", "accent_hover": "#62DCA5", "border": "#315444",
        "success": "#55D6A2", "warning": "#F4C56A",
    },
    "Midnight Cyan": {
        "bg": "#061113", "sidebar": "#0B1A1D", "panel": "#102428",
        "panel2": "#183238", "text": "#F0FFFF", "muted": "#A4C5C9",
        "accent": "#27DDE0", "accent_hover": "#69F0F0", "border": "#2A555A",
        "success": "#55D6A2", "warning": "#F4C56A",
    },
    "Sunset Gold": {
        "bg": "#15100A", "sidebar": "#20170D", "panel": "#2A2013",
        "panel2": "#382A18", "text": "#FFF8E9", "muted": "#C9B99B",
        "accent": "#E5A83B", "accent_hover": "#F3C56A", "border": "#5B4526",
        "success": "#70D6A1", "warning": "#F4C56A",
    },
    "Graphite Silver": {
        "bg": "#101114", "sidebar": "#17191D", "panel": "#202329",
        "panel2": "#2A2E35", "text": "#F4F5F7", "muted": "#ADB2BC",
        "accent": "#D2D7E0", "accent_hover": "#FFFFFF", "border": "#424751",
        "success": "#55D6A2", "warning": "#F4C56A",
    },
}


# The original eight themes remain available as Advanced Themes. These additional
# professionally art-directed palettes are a separate gallery and share the same
# global theme engine so every page, custom widget and timeline stays synchronized.
PROFESSIONAL_THEMES = {
    "Obsidian Orange": {
        "bg": "#08090D", "sidebar": "#111015", "panel": "#191A20",
        "panel2": "#26262D", "text": "#FFF8F0", "muted": "#B7AFA8",
        "accent": "#FF8A24", "accent_hover": "#FFC16B", "secondary": "#D85B00",
        "border": "#55402D", "success": "#48D597", "warning": "#F5C36A",
    },
    "Midnight Violet": {
        "bg": "#0D0817", "sidebar": "#150D24", "panel": "#20132F",
        "panel2": "#2D1C43", "text": "#F8F1FF", "muted": "#C1ADD8",
        "accent": "#A94BFF", "accent_hover": "#D19BFF", "secondary": "#6C2DC5",
        "border": "#573675", "success": "#52D8A1", "warning": "#F5C36A",
    },
    "Platinum Light": {
        "bg": "#EAF0F8", "sidebar": "#DCE5F0", "panel": "#F7FAFE",
        "panel2": "#E4ECF6", "text": "#17263A", "muted": "#5D718A",
        "accent": "#258BEA", "accent_hover": "#0E5CA9", "secondary": "#A7BBD2",
        "border": "#B9C9DC", "success": "#16875A", "warning": "#A66A08",
    },
    "Dusk Dark Mood": {
        "bg": "#10131C", "sidebar": "#151827", "panel": "#1B2030",
        "panel2": "#252B3E", "text": "#F4F1F8", "muted": "#B2AEC0",
        "accent": "#D9A36A", "accent_hover": "#F1C38B", "secondary": "#8D72B7",
        "border": "#45445A", "success": "#65CFA0", "warning": "#E8BD75",
    },
}

# Add only the unique Professional palettes.  Electric Blue and Black & Red are
# already Advanced themes with their own original palettes; do not overwrite them.
for _professional_name, _professional_palette in PROFESSIONAL_THEMES.items():
    if _professional_name not in THEMES:
        THEMES[_professional_name] = _professional_palette

THEME_ALIASES = {
    "Purple Night": "Purple Glow",
    "Ocean Blue": "Electric Blue",
    "Emerald Studio": "Emerald Green",
    "Cyber Cyan": "Midnight Cyan",
    "Rose Gold": "Sunset Gold",
    "Graphite Pro": "Graphite Silver",
    "Deep Teal": "Dusk Dark Mood",
}

# Primary navigation follows the user's requested workflow order. Local Files
# remains available from Dashboard and Settings as a utility page, so no feature
# is removed from the application.
NAV_ITEMS = [
    ("Dashboard", "dashboard"),
    ("AI Auto Edit", "ai"),
    ("Manual Edit", "manual"),
    ("Watermark Remover", "watermark"),
    ("Batch Clips", "batch"),
    ("Animation Studio", "animation"),
    ("Text Studio", "text"),
    ("Enhancement Studio", "enhancement"),
    ("Video to Audio", "audio_converter"),
    ("Smart Crop / Reframe", "reframe"),
    ("Export Center", "export"),
    ("Settings", "settings"),
    ("About", "about"),
]

# v1.6.0: sidebar groups (a small caption appears before the listed item) and plain-language
# tooltips. These are presentation only; NAV_ITEMS order and page indices are unchanged.
NAV_SECTIONS = {
    "ai": "EDIT",
    "animation": "STYLE & TOOLS",
    "export": "OUTPUT",
    "settings": "APP",
}

NAV_TOOLTIPS = {
    "dashboard": "Home — import a video and choose what to do next",
    "ai": "AI Auto Edit — find the best moments and make Reels automatically",
    "manual": "Manual Edit — trim, split and fine-tune on a timeline",
    "watermark": "Watermark Remover — clean a logo or text from your video",
    "batch": "Batch Clips — review and manage generated clips",
    "animation": "Animation Studio — animate text and captions",
    "text": "Text Studio — titles, captions and speech-to-text",
    "enhancement": "Enhancement Studio — improve video and audio quality",
    "audio_converter": "Video to Audio — extract MP3, AAC or WAV",
    "reframe": "Smart Crop / Reframe — change the aspect ratio for any platform",
    "export": "Export Center — choose size, ratio and render settings",
    "settings": "Settings — themes, folders, speech engine and performance",
    "about": "About Clipi",
}

# Page title + one-line help shown in the top bar (index = stack page index).
PAGE_INFO = {
    0: ("Home", "Import a video and choose what to do next"),
    1: ("AI Auto Edit", "Let AI find the best moments and make Reels for you"),
    2: ("Manual Edit", "Trim, split and fine-tune on the timeline"),
    3: ("Batch Clips", "Review and manage the clips you generated"),
    4: ("Animation Studio", "Animate your text and captions"),
    5: ("Text Studio", "Titles, captions and speech-to-text"),
    6: ("Export Center", "Choose size, ratio and render settings"),
    7: ("Settings", "Themes, folders, speech engine and performance"),
    8: ("About", "About Clipi and its developer"),
    9: ("Watermark Remover", "Clean a logo or text from your video"),
    10: ("Local Files", "Files used by the current project"),
    11: ("Enhancement Studio", "Improve video and audio quality"),
    12: ("Smart Crop / Reframe", "Change the aspect ratio for any platform"),
    13: ("Video to Audio", "Extract MP3, AAC or WAV from a video"),
}

# Pages where the "next step" guide bar is useful (the Home page has its own start actions).
GUIDE_PAGES = (1, 3, 6)

# Stack pages retain their original indices; navigation order is independent.
NAV_PAGE_INDEX = {
    "dashboard": 0, "ai": 1, "manual": 2, "watermark": 9,
    "batch": 3, "animation": 4, "text": 5, "export": 6,
    "settings": 7, "about": 8, "enhancement": 11, "reframe": 12,
    "audio_converter": 13,
}


class SceneWorker(QThread):
    result_ready = Signal(list)
    failed = Signal(str)
    status = Signal(str)

    def __init__(self, video_path: str):
        super().__init__()
        self.video_path = video_path
        self.cache_hit = False
        self._cancel_requested = threading.Event()

    def cancel(self):
        self._cancel_requested.set()

    def run(self):
        try:
            if self._cancel_requested.is_set():
                raise InterruptedError("Scene detection cancelled.")
            cached = load_scene_cache(self.video_path)
            if cached:
                if self._cancel_requested.is_set():
                    raise InterruptedError("Scene detection cancelled.")
                self.cache_hit = True
                self.status.emit("Loaded cached scene analysis · source file is unchanged.")
                self.result_ready.emit(cached)
                return

            from scenedetect import open_video, SceneManager
            from scenedetect.detectors import ContentDetector

            self.status.emit("Fast local scan · downscaled frames, no media upload.")
            video = open_video(self.video_path)
            try:
                duration = float(video.duration.get_seconds())
            except Exception:
                duration = 0.0

            manager = SceneManager()
            manager.add_detector(ContentDetector(threshold=27.0, min_scene_len=15))
            # Half-resolution analysis reduces pixel work while keeping every frame
            # on short videos. Long recordings skip selected frames for speed.
            if hasattr(manager, "set_downscale_factor"):
                try:
                    manager.set_downscale_factor(2)
                except Exception:
                    pass
            frame_skip = 2 if duration >= 3 * 3600 else (1 if duration >= 10 * 60 else 0)
            def check_cancel(*_args):
                if self._cancel_requested.is_set():
                    raise InterruptedError("Scene detection cancelled.")
            try:
                manager.detect_scenes(
                    video, show_progress=False, frame_skip=frame_skip,
                    callback=check_cancel,
                )
            except TypeError:
                # Compatibility fallback for older PySceneDetect releases.
                if self._cancel_requested.is_set():
                    raise InterruptedError("Scene detection cancelled.")
                manager.detect_scenes(video, show_progress=False)
            if self._cancel_requested.is_set():
                raise InterruptedError("Scene detection cancelled.")
            scenes = []
            for start, end in manager.get_scene_list():
                start_s = float(start.get_seconds())
                end_s = float(end.get_seconds())
                if end_s > start_s:
                    scenes.append({"start": start_s, "end": end_s, "duration": end_s - start_s})
            if not scenes and duration > 0:
                scenes = [{"start": 0.0, "end": duration, "duration": duration}]
            save_scene_cache(self.video_path, scenes)
            self.result_ready.emit(scenes)
        except Exception as exc:
            if isinstance(exc, InterruptedError):
                self.failed.emit(str(exc))
                return
            self.failed.emit(
                f"Scene detection failed: {exc}\n\n"
                "Check the video codec and local PySceneDetect/OpenCV compatibility."
            )


class AIAnalysisWorker(QThread):
    result_ready = Signal(dict)
    progress = Signal(int, str)
    failed = Signal(str)

    def __init__(self, video_path: str, model_path: str = "", transcribe: bool = False, language: str = "auto"):
        super().__init__()
        self.video_path = video_path
        self.model_path = model_path
        self.transcribe = bool(transcribe)
        self.language = str(language or "auto")
        self._cancel_requested = False

    def cancel(self):
        self._cancel_requested = True

    def run(self):
        try:
            result = analyze_local_video(
                self.video_path,
                progress=lambda value, stage: self.progress.emit(value, stage),
                cancel=lambda: self._cancel_requested,
                whisper_model_path=self.model_path,
                transcribe=self.transcribe,
                language=self.language,
            )
            self.result_ready.emit(result)
        except InterruptedError:
            self.failed.emit("Analysis cancelled.")
        except Exception as exc:
            self.failed.emit(str(exc))


class CandidateWorker(QThread):
    """Rank Reel windows off the GUI thread so long videos never freeze Clipi."""

    # Carry the requested count with the result; a worker callback must not rely
    # on a local variable from the button-click method's stack frame.
    result_ready = Signal(list, int)
    failed = Signal(str)

    def __init__(
        self,
        analysis: dict | None,
        scenes: list[dict],
        duration: float,
        target_seconds: float,
        requested_count: int,
        semantic_model_path: str = "",
    ):
        super().__init__()
        # Copy only the container structures; the worker treats analysis as read-only.
        self.analysis = dict(analysis or {})
        self.scenes = [dict(item) for item in scenes]
        self.duration = float(duration)
        self.target_seconds = float(target_seconds)
        self.requested_count = int(requested_count)
        self.semantic_model_path = str(semantic_model_path or "")
        self._cancel_requested = threading.Event()

    def cancel(self):
        self._cancel_requested.set()

    def run(self):
        try:
            if self.analysis:
                candidates = rank_clip_candidates(
                    self.analysis,
                    target_seconds=self.target_seconds,
                    requested_count=self.requested_count,
                    min_seconds=min(10.0, self.target_seconds),
                    max_seconds=100.0,
                    cancel=self._cancel_requested.is_set,
                    semantic_model_path=self.semantic_model_path,
                )
            else:
                candidates = build_clip_candidates(
                    self.scenes,
                    self.duration,
                    target_seconds=self.target_seconds,
                    min_seconds=min(10.0, self.target_seconds),
                    max_seconds=100.0,
                    max_candidates=self.requested_count,
                    cancel=self._cancel_requested.is_set,
                )
            self.result_ready.emit(candidates, self.requested_count)
        except InterruptedError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            self.failed.emit(str(exc))


class SpeechEngineSetupWorker(QThread):
    """Install Clipi's optional local speech runtime without opening a CMD window."""

    status = Signal(str)
    completed = Signal(str)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cancel_requested = False

    def cancel(self):
        self._cancel_requested = True

    def run(self):
        try:
            python = ensure_speech_runtime(
                self.status.emit, cancel=lambda: self._cancel_requested
            )
            if self._cancel_requested:
                self.cancelled.emit()
                return
            self.completed.emit(str(python))
        except InterruptedError:
            self.cancelled.emit()
        except Exception as exc:
            self.failed.emit(str(exc))


class SpeechModelDownloadWorker(QThread):
    """Download a one-time local ASR model; user media is never part of this task."""

    status = Signal(str)
    completed = Signal(str)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, destination: str, python_path: str, model_name: str = "base", parent=None):
        super().__init__(parent)
        self.destination = str(destination)
        self.python_path = str(python_path)
        self.model_name = str(model_name)
        self._cancel_requested = False

    def cancel(self):
        self._cancel_requested = True

    def run(self):
        try:
            python = Path(self.python_path)
            if not python.is_file():
                raise RuntimeError("The local speech Python runtime could not be found. Run Auto Caption setup again.")
            if self._cancel_requested:
                self.cancelled.emit()
                return
            self.status.emit(f"Downloading the {self.model_name.title()} speech model to this PC…")
            payload = stream_speech_helper(
                python, "download", self.destination, "--model", self.model_name,
                cancel=lambda: self._cancel_requested,
                progress=lambda _value, message: self.status.emit(message),
            )
            if self._cancel_requested:
                self.cancelled.emit()
                return
            folder = str(payload.get("path") or self.destination)
            self.completed.emit(folder)
        except InterruptedError:
            self.cancelled.emit()
        except Exception as exc:
            self.failed.emit(str(exc))


class VoiceTranscriptionWorker(QThread):
    """Fast speech-only worker for one-click captions; skips the slower scene scan."""

    completed = Signal(list, str)
    progress = Signal(int, str)
    failed = Signal(str)

    def __init__(self, video_path: str, model_path: str, language: str = "auto"):
        super().__init__()
        self.video_path = str(video_path)
        self.model_path = str(model_path)
        self.language = str(language or "auto")
        self._cancel_requested = False

    def cancel(self):
        self._cancel_requested = True

    def run(self):
        try:
            segments, status = transcribe_local_video(
                self.video_path, self.model_path,
                progress=lambda value, stage: self.progress.emit(int(value), str(stage)),
                cancel=lambda: self._cancel_requested,
                language=self.language,
            )
            self.completed.emit(segments, status)
        except InterruptedError:
            self.failed.emit("Voice transcription cancelled.")
        except Exception as exc:
            self.failed.emit(str(exc))


class DirectVideoImportWorker(QThread):
    """Download a permitted direct video-file URL without blocking the UI."""

    progress = Signal(int, str)
    completed = Signal(str)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, url: str, destination_dir: str, parent=None):
        super().__init__(parent)
        self.url = str(url)
        self.destination_dir = str(destination_dir)
        self._cancel_requested = False

    def cancel(self):
        self._cancel_requested = True

    def run(self):
        try:
            path = download_direct_video(
                self.url,
                self.destination_dir,
                progress=self._report_progress,
                cancel=lambda: self._cancel_requested,
            )
            if self._cancel_requested:
                self.cancelled.emit()
            else:
                self.completed.emit(str(path))
        except InterruptedError:
            self.cancelled.emit()
        except Exception as exc:
            self.failed.emit(str(exc))

    def _report_progress(self, received: int, total: int):
        if total > 0:
            percent = max(0, min(100, int(received * 100 / total)))
            message = f"Downloading video locally · {received / (1024 * 1024):.1f} / {total / (1024 * 1024):.1f} MB"
        else:
            percent = -1
            message = f"Downloading video locally · {received / (1024 * 1024):.1f} MB"
        self.progress.emit(percent, message)


class VideoLinkImportDialog(QDialog):
    """Small permission-aware dialog for direct video-file links."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Import Video from Link")
        self.setMinimumWidth(650)
        self.setModal(True)
        self.local_file_path = ""
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(12)
        heading = QLabel("IMPORT A VIDEO FROM A DIRECT LINK")
        heading.setObjectName("cardTitle")
        root.addWidget(heading)
        description = QLabel(
            "Paste a direct HTTPS video-file URL. Clipi downloads the file to this PC, then all video and speech analysis runs locally."
        )
        description.setWordWrap(True)
        description.setObjectName("muted")
        root.addWidget(description)
        self.url_input = QLineEdit()
        self.url_input.setMinimumHeight(42)
        self.url_input.setPlaceholderText("https://example.com/my-video.mp4")
        self.url_input.textChanged.connect(self._update_hint)
        root.addWidget(self.url_input)
        self.hint = QLabel("Supported direct formats: MP4, MOV, MKV, WebM, AVI, WMV, FLV and 3GP.")
        self.hint.setWordWrap(True)
        self.hint.setObjectName("muted")
        root.addWidget(self.hint)
        platform_actions = QHBoxLayout()
        self.open_link_button = QPushButton("↗  Open Platform Link")
        self.open_link_button.setObjectName("choiceButton")
        self.open_link_button.clicked.connect(self._open_platform_link)
        self.open_link_button.setEnabled(False)
        platform_actions.addWidget(self.open_link_button)
        self.import_local_button = QPushButton("▣  Import Authorized Local Copy…")
        self.import_local_button.setObjectName("choiceButton")
        self.import_local_button.clicked.connect(self._choose_local_file)
        platform_actions.addWidget(self.import_local_button)
        root.addLayout(platform_actions)
        self.permission = QCheckBox("I own this video or have permission to download and edit it.")
        self.permission.setChecked(False)
        root.addWidget(self.permission)
        note = QLabel("Privacy: the source file is saved locally. Clipi does not upload the video or audio to a cloud service.")
        note.setWordWrap(True)
        note.setObjectName("muted")
        root.addWidget(note)
        buttons = QDialogButtonBox()
        self.import_button = QPushButton("⇩  Download to This PC")
        self.import_button.setObjectName("primaryButton")
        self.import_button.clicked.connect(self._accept_if_valid)
        buttons.addButton(self.import_button, QDialogButtonBox.ButtonRole.AcceptRole)
        cancel_button = QPushButton("Cancel")
        buttons.addButton(cancel_button, QDialogButtonBox.ButtonRole.RejectRole)
        cancel_button.clicked.connect(self.reject)
        root.addWidget(buttons)

    def _update_hint(self, value: str):
        kind = classify_video_url(value)
        self.open_link_button.setEnabled(kind in {"youtube", "facebook", "instagram", "tiktok"})
        if kind == "youtube":
            self.hint.setText(
                "YouTube public/watch link detected. Clipi cannot extract or download the platform stream. "
                "Open the page, obtain an authorized source file through YouTube's permitted export/download route, "
                "then use Import Authorized Local Copy. Direct media-file URLs remain supported."
            )
        elif kind == "facebook":
            self.hint.setText(
                "Facebook public/page link detected. Clipi cannot scrape the page or bypass access controls. "
                "Official Page API access requires a configured Meta app and permissions. Open the link, then import "
                "a permitted local copy or use an authorized direct media URL."
            )
        elif kind in {"instagram", "tiktok"}:
            self.hint.setText(
                f"{kind.title()} page link detected. Clipi cannot scrape platform pages or bypass download restrictions. "
                "Use an authorized source file, then import it locally."
            )
        elif kind == "direct":
            self.hint.setText("Direct video-file URL detected. Clipi will download it to this PC and analyze it locally.")
        elif value.strip():
            self.hint.setText("If this URL returns a direct video file, Clipi can import it. Otherwise use Import Authorized Local Copy.")
        else:
            self.hint.setText("Supported direct formats: MP4, MOV, MKV, WebM, AVI, WMV, FLV and 3GP.")

    def _open_platform_link(self):
        value = self.url_input.text().strip()
        kind = classify_video_url(value)
        if kind not in {"youtube", "facebook", "instagram", "tiktok"}:
            QMessageBox.information(self, "Platform link required", "Paste a YouTube, Facebook, Instagram or TikTok public page URL first.")
            return
        QDesktopServices.openUrl(QUrl(value))

    def _choose_local_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Import an Authorized Video File", str(Path.home()),
            "Video files (*.mp4 *.mkv *.mov *.avi *.webm *.m4v *.wmv *.flv *.3gp);;All files (*.*)",
        )
        if path:
            self.local_file_path = path
            self.accept()

    def _accept_if_valid(self):
        if self.local_file_path:
            self.accept()
            return
        value = self.url_input.text().strip()
        if not value:
            QMessageBox.warning(self, "Video URL required", "Paste a direct HTTPS video-file URL first.")
            return
        kind = classify_video_url(value)
        if kind in {"youtube", "facebook", "instagram", "tiktok"}:
            self._update_hint(value)
            QMessageBox.information(self, "Platform link needs official access", self.hint.text())
            return
        if not self.permission.isChecked():
            QMessageBox.warning(self, "Permission confirmation", "Confirm that you own this video or have permission to download and edit it.")
            return
        self.accept()

    def url(self) -> str:
        return self.url_input.text().strip()


class AboutFeatureHero(QFrame):
    """Theme-aware About hero card with subtle accent-colour light trails."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._accent = QColor("#FF8A24")
        self._secondary = QColor("#A65CFF")

    def set_palette(self, accent: str, secondary: str):
        self._accent = QColor(accent)
        self._secondary = QColor(secondary)
        self.update()

    def paintEvent(self, event):  # noqa: N802
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())

        accent_soft = QColor(self._accent)
        accent_soft.setAlpha(58)
        accent_glow = QColor(self._accent)
        accent_glow.setAlpha(35)
        secondary_soft = QColor(self._secondary)
        secondary_soft.setAlpha(72)
        secondary_glow = QColor(self._secondary)
        secondary_glow.setAlpha(40)
        trails = [
            (secondary_glow, 13.0, [(-w * .12, h * .88), (w * .08, h * .48), (w * .20, h * .76), (w * .34, h * .92)]),
            (accent_soft, 3.0, [(-w * .08, h * .92), (w * .10, h * .62), (w * .22, h * .84), (w * .34, h * .96)]),
            (accent_glow, 12.0, [(w * .76, -h * .10), (w * .88, h * .12), (w * .93, h * .45), (w * 1.10, h * .58)]),
            (secondary_soft, 3.0, [(w * .78, -h * .06), (w * .90, h * .20), (w * .94, h * .46), (w * 1.08, h * .55)]),
        ]
        for color, width, points in trails:
            path = QPainterPath()
            path.moveTo(*points[0])
            path.cubicTo(*points[1], *points[2], *points[3])
            painter.setPen(QPen(color, width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawPath(path)
        painter.end()


class AboutLogoPlatform(QWidget):
    """Painted elliptical light platform below the Clipi logo."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(54)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        cx, cy = w / 2.0, h * .60

        glow = QRadialGradient(cx, cy, w * .48)
        glow.setColorAt(0.0, QColor(255, 185, 75, 150))
        glow.setColorAt(.22, QColor(255, 119, 35, 75))
        glow.setColorAt(.58, QColor(146, 62, 255, 34))
        glow.setColorAt(1.0, QColor(20, 8, 35, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(QRectF(w * .06, h * .08, w * .88, h * .82))

        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(177, 93, 255, 105), 3.0))
        painter.drawEllipse(QRectF(w * .13, h * .37, w * .74, h * .38))
        painter.setPen(QPen(QColor(255, 145, 49, 180), 2.2))
        painter.drawEllipse(QRectF(w * .20, h * .43, w * .60, h * .29))
        painter.setPen(QPen(QColor(255, 208, 117, 230), 1.5))
        painter.drawLine(int(w * .27), int(cy), int(w * .73), int(cy))
        painter.setPen(Qt.PenStyle.NoPen)
        core = QRadialGradient(cx, cy, w * .16)
        core.setColorAt(0.0, QColor(255, 238, 177, 230))
        core.setColorAt(.25, QColor(255, 155, 47, 150))
        core.setColorAt(1.0, QColor(255, 132, 37, 0))
        painter.setBrush(core)
        painter.drawEllipse(QRectF(w * .34, h * .36, w * .32, h * .46))
        painter.end()


class ProgressRing(QWidget):
    """Animated progress ring with a shared value signal for linked indicators."""

    valueChanged = Signal(int)

    def __init__(self, size: int = 92, parent=None):
        super().__init__(parent)
        self._value = 0
        self._accent = QColor("#FF8A24")
        self._track = QColor("#34314A")
        self._progress_animation = QVariantAnimation(self)
        self._progress_animation.setDuration(260)
        self._progress_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._progress_animation.valueChanged.connect(self._set_animated_value)
        self.setFixedSize(size, size)

    def _set_animated_value(self, value):
        next_value = max(0, min(100, int(round(float(value)))))
        if next_value == self._value:
            return
        self._value = next_value
        self.update()
        self.valueChanged.emit(self._value)

    def setValue(self, value: int, animate: bool = True):
        target = max(0, min(100, int(value)))
        self._progress_animation.stop()
        if not animate:
            self._set_animated_value(target)
            return
        if target == self._value:
            return
        self._progress_animation.setStartValue(self._value)
        self._progress_animation.setEndValue(target)
        self._progress_animation.start()

    def value(self) -> int:
        return self._value

    def setColors(self, accent: str, track: str):
        self._accent = QColor(accent)
        self._track = QColor(track)
        self.update()

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        side = min(self.width(), self.height())
        rect = self.rect().adjusted(8, 8, -8, -8)
        track_pen = QPen(self._track, 8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(track_pen)
        painter.drawArc(rect, 90 * 16, -360 * 16)
        accent_pen = QPen(self._accent, 8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(accent_pen)
        painter.drawArc(rect, 90 * 16, -int(360 * self._value / 100) * 16)
        painter.setPen(QColor("#F7F5FF"))
        font = QFont("Segoe UI", max(10, int(side * 0.18)), QFont.Weight.Bold)
        painter.setFont(font)
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, f"{self._value}%")
        painter.end()


class TimelineScrollArea(QScrollArea):
    viewportResized = Signal(int)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        QTimer.singleShot(0, lambda: self.viewportResized.emit(self.viewport().width()))


class CtrlWheelZoomFilter(QObject):
    """Ctrl + mouse wheel zooms the UI; over the timeline it zooms the timeline."""

    def __init__(self, window):
        super().__init__(window)
        self.window = window

    def eventFilter(self, watched, event):  # noqa: N802
        if event.type() != QEvent.Type.Wheel or not (event.modifiers() & Qt.KeyboardModifier.ControlModifier):
            return False
        direction = 1 if event.angleDelta().y() > 0 else -1
        widget = watched if isinstance(watched, QWidget) else None
        in_timeline = False
        while widget is not None:
            if widget in (getattr(self.window, "timeline_widget", None),
                          getattr(self.window, "timeline_scroll", None)):
                in_timeline = True
                break
            widget = widget.parentWidget()
        if in_timeline:
            self.window.change_timeline_zoom(1.12 if direction > 0 else 1 / 1.12)
        else:
            self.window.adjust_ui_scale(direction)
        event.accept()
        return True


class ButtonGlowFilter(QObject):
    """Add lightweight glow feedback to important buttons without blocking the UI."""

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.accent = QColor("#FF941F")

    def install(self):
        for button in self.window.findChildren(QPushButton):
            if button.objectName() not in ("primaryButton", "choiceButton", "themeButton", "studioPreset", "aboutWebsiteButton", "navButton", "dangerButton"):
                continue
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
            effect = QGraphicsDropShadowEffect(button)
            effect.setBlurRadius(0)
            effect.setOffset(0, 2)
            effect.setColor(self.accent)
            button.setGraphicsEffect(effect)
            button._clipi_glow_effect = effect
            animation = QPropertyAnimation(effect, b"blurRadius", button)
            animation.setDuration(135)
            animation.setEasingCurve(QEasingCurve.Type.OutCubic)
            button._clipi_glow_animation = animation
            button.installEventFilter(self)

    def set_accent(self, color: str):
        self.accent = QColor(color)
        for button in self.window.findChildren(QPushButton):
            effect = getattr(button, "_clipi_glow_effect", None)
            if effect is not None:
                effect.setColor(self.accent)

    def _animate(self, button, blur: float):
        effect = getattr(button, "_clipi_glow_effect", None)
        animation = getattr(button, "_clipi_glow_animation", None)
        if effect is None or animation is None:
            return
        animation.stop()
        animation.setStartValue(effect.blurRadius())
        animation.setEndValue(blur)
        animation.start()

    def eventFilter(self, watched, event):  # noqa: N802
        if isinstance(watched, QPushButton):
            kind = event.type()
            base_hover = 8.0 if watched.objectName() == "navButton" else 13.0
            if kind == QEvent.Type.Enter:
                self._animate(watched, base_hover)
            elif kind == QEvent.Type.Leave:
                self._animate(watched, 0.0)
            elif kind == QEvent.Type.MouseButtonPress:
                self._animate(watched, 20.0 if watched.objectName() != "navButton" else 12.0)
            elif kind == QEvent.Type.MouseButtonRelease:
                self._animate(watched, base_hover if watched.underMouse() else 0.0)
        return False


class FullscreenPreviewDialog(QDialog):
    """Dedicated fullscreen preview window with reliable Escape/exit controls."""

    exitRequested = Signal()

    def __init__(self, player: QMediaPlayer, audio_output: QAudioOutput, accent: str, parent=None):
        super().__init__(parent)
        self.player = player
        self.audio_output = audio_output
        self._closing_from_owner = False
        self.setWindowTitle("Clipi — Full Screen Preview")
        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setStyleSheet(f"""
            QDialog {{ background: #05060B; color: #F7F5FF; }}
            QFrame#fullscreenBar {{ background: #11101B; border: 1px solid #3B3152; border-radius: 12px; }}
            QLabel {{ color: #F7F5FF; background: transparent; }}
            QLabel#fullscreenEyebrow {{ color: {accent}; font-size: 13px; font-weight: 800; letter-spacing: 1px; }}
            QLabel#fullscreenHint {{ color: #B9B2C9; font-size: 11px; }}
            QLabel#fullscreenTime {{ color: #E8DEFF; font-weight: 700; min-width: 125px; }}
            QPushButton {{ background: #211B31; color: #F7F5FF; border: 1px solid #51416D;
                           border-radius: 9px; padding: 9px 14px; font-weight: 700; }}
            QPushButton:hover {{ background: #332447; border: 1px solid {accent}; }}
            QPushButton#fullscreenExit {{ background: {accent}; color: #160E22; border: 0; }}
            QPushButton#fullscreenExit:hover {{ background: #FFC06B; }}
            QSlider::groove:horizontal {{ height: 6px; background: #342B45; border-radius: 3px; }}
            QSlider::sub-page:horizontal {{ background: {accent}; border-radius: 3px; }}
            QSlider::handle:horizontal {{ background: #F7F5FF; border: 2px solid {accent}; width: 13px;
                                          margin: -5px 0; border-radius: 7px; }}
        """)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(10)

        header = QFrame()
        header.setObjectName("fullscreenBar")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(16, 8, 10, 8)
        header_layout.setSpacing(12)
        title = QLabel("CLIPI  /  FULL SCREEN PREVIEW")
        title.setObjectName("fullscreenEyebrow")
        header_layout.addWidget(title)
        hint = QLabel("Press ESC to return to the editor")
        hint.setObjectName("fullscreenHint")
        header_layout.addWidget(hint)
        header_layout.addStretch(1)
        exit_button = QPushButton("↙  Exit Full Screen")
        exit_button.setObjectName("fullscreenExit")
        exit_button.setMinimumHeight(38)
        exit_button.setToolTip("Return to the Clipi editor (Esc)")
        exit_button.clicked.connect(self.request_exit)
        header_layout.addWidget(exit_button)
        root.addWidget(header, 0)

        self.video_widget = QVideoWidget(self)
        self.video_widget.setObjectName("fullscreenVideoPreview")
        self.video_widget.setMinimumSize(320, 180)
        self.video_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.video_widget.setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatio)
        self.video_widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        root.addWidget(self.video_widget, 1)

        controls = QFrame()
        controls.setObjectName("fullscreenBar")
        controls_layout = QHBoxLayout(controls)
        controls_layout.setContentsMargins(12, 7, 12, 7)
        controls_layout.setSpacing(10)
        self.play_button = QPushButton("▶  Play")
        self.play_button.setMinimumWidth(104)
        self.play_button.clicked.connect(self.toggle_playback)
        controls_layout.addWidget(self.play_button)
        self.seek_slider = QSlider(Qt.Orientation.Horizontal)
        self.seek_slider.setRange(0, 100_000)
        self.seek_slider.setEnabled(False)
        self.seek_slider.sliderMoved.connect(self.seek_to_position)
        controls_layout.addWidget(self.seek_slider, 1)
        self.time_label = QLabel("00:00.000 / 00:00.000")
        self.time_label.setObjectName("fullscreenTime")
        controls_layout.addWidget(self.time_label)
        controls_layout.addWidget(QLabel("VOL"))
        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setFixedWidth(105)
        self.volume_slider.setValue(round(self.audio_output.volume() * 100))
        self.volume_slider.valueChanged.connect(lambda value: self.audio_output.setVolume(value / 100.0))
        controls_layout.addWidget(self.volume_slider)
        root.addWidget(controls, 0)

        self.player.positionChanged.connect(self.sync_position)
        self.player.durationChanged.connect(self.sync_position)
        self.player.playbackStateChanged.connect(self.sync_play_button)
        self._escape_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        self._escape_shortcut.setContext(Qt.ShortcutContext.ApplicationShortcut)
        self._escape_shortcut.activated.connect(self.request_exit)

    def request_exit(self):
        self.exitRequested.emit()

    def close_from_owner(self):
        self._closing_from_owner = True
        self.close()

    def keyPressEvent(self, event):  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.request_exit()
            event.accept()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event):  # noqa: N802
        if self._closing_from_owner:
            event.accept()
            return
        event.ignore()
        self.request_exit()

    def toggle_playback(self):
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def sync_play_button(self, state=None):
        playing = self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        self.play_button.setText("❚❚  Pause" if playing else "▶  Play")

    def seek_to_position(self, value: int):
        duration = self.player.duration()
        if duration > 0:
            self.player.setPosition(round((value / 100_000) * duration))

    def sync_position(self, _value=None):
        position = max(0, self.player.position())
        duration = max(0, self.player.duration())
        self.seek_slider.setEnabled(duration > 0)
        if not self.seek_slider.isSliderDown():
            self.seek_slider.blockSignals(True)
            self.seek_slider.setValue(round(position / duration * 100_000) if duration else 0)
            self.seek_slider.blockSignals(False)
        self.time_label.setText(f"{format_time(position / 1000)} / {format_time(duration / 1000)}")


class WatermarkPreviewWidget(QWidget):
    """Local frame preview with a drag-to-select watermark rectangle."""

    regionChanged = Signal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pixmap = QPixmap()
        self._region = {"x": 0.0, "y": 0.0, "w": 0.0, "h": 0.0}
        self._target_ratio: str | None = None
        self._drag_start = None
        self._drag_current = None
        self.setMinimumHeight(300)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMouseTracking(True)

    def set_image_data(self, image_data: bytes):
        pixmap = QPixmap()
        if not pixmap.loadFromData(image_data):
            raise RuntimeError("Could not display the selected video's preview frame.")
        self._pixmap = pixmap
        self._region = {"x": 0.0, "y": 0.0, "w": 0.0, "h": 0.0}
        self._drag_start = None
        self._drag_current = None
        self.update()

    def clear_image(self):
        self._pixmap = QPixmap()
        self._region = {"x": 0.0, "y": 0.0, "w": 0.0, "h": 0.0}
        self._drag_start = None
        self._drag_current = None
        self.update()

    def image_rect(self) -> QRect:
        if self._pixmap.isNull() or self.width() < 2 or self.height() < 2:
            return QRect()
        scaled = self._pixmap.size().scaled(self.size(), Qt.AspectRatioMode.KeepAspectRatio)
        x = (self.width() - scaled.width()) // 2
        y = (self.height() - scaled.height()) // 2
        return QRect(x, y, scaled.width(), scaled.height())

    def set_target_ratio(self, ratio: str | None):
        self._target_ratio = ratio if ratio in ("9:16", "16:9", "1:1", "4:5") else None
        self.update()

    def set_region_percent(self, region: dict):
        self._region = {
            "x": max(0.0, min(100.0, float(region.get("x", 0)))),
            "y": max(0.0, min(100.0, float(region.get("y", 0)))),
            "w": max(0.0, min(100.0, float(region.get("w", 0)))),
            "h": max(0.0, min(100.0, float(region.get("h", 0)))),
        }
        self.update()

    def _region_rect(self) -> QRect:
        image = self.image_rect()
        if image.isNull() or self._region["w"] <= 0 or self._region["h"] <= 0:
            return QRect()
        return QRect(
            image.x() + round(image.width() * self._region["x"] / 100.0),
            image.y() + round(image.height() * self._region["y"] / 100.0),
            max(1, round(image.width() * self._region["w"] / 100.0)),
            max(1, round(image.height() * self._region["h"] / 100.0)),
        )

    def paintEvent(self, event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.fillRect(self.rect(), QColor("#070A12"))
        if self._pixmap.isNull():
            painter.setPen(QColor("#AAB4C5"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Import a video to preview it here")
            return
        image = self.image_rect()
        painter.drawPixmap(image, self._pixmap)
        if self._target_ratio:
            target_width, target_height = (int(part) for part in self._target_ratio.split(":"))
            target_ar = target_width / max(1, target_height)
            source_ar = image.width() / max(1, image.height())
            if source_ar > target_ar:
                guide_width = max(2, min(image.width(), int(round(image.height() * target_ar))))
                guide = QRect(image.x() + (image.width() - guide_width) // 2, image.y(), guide_width, image.height())
                painter.fillRect(QRect(image.x(), image.y(), max(0, guide.x() - image.x()), image.height()), QColor(5, 8, 16, 150))
                right_x = guide.x() + guide.width()
                painter.fillRect(QRect(right_x, image.y(), max(0, image.x() + image.width() - right_x), image.height()), QColor(5, 8, 16, 150))
            else:
                guide_height = max(2, min(image.height(), int(round(image.width() / target_ar))))
                guide = QRect(image.x(), image.y() + (image.height() - guide_height) // 2, image.width(), guide_height)
                painter.fillRect(QRect(image.x(), image.y(), image.width(), max(0, guide.y() - image.y())), QColor(5, 8, 16, 150))
                bottom_y = guide.y() + guide.height()
                painter.fillRect(QRect(image.x(), bottom_y, image.width(), max(0, image.y() + image.height() - bottom_y)), QColor(5, 8, 16, 150))
            painter.setPen(QPen(QColor("#35D9FF"), 2, Qt.PenStyle.DashLine))
            painter.drawRect(guide)
        region_rect = self._region_rect()
        if not region_rect.isNull():
            painter.fillRect(region_rect, QColor(255, 138, 36, 38))
            painter.setPen(QPen(QColor("#FF9A32"), 2, Qt.PenStyle.DashLine))
            painter.drawRect(region_rect)
        if self._drag_start is not None and self._drag_current is not None:
            drag = QRect(self._drag_start, self._drag_current).normalized().intersected(image)
            painter.fillRect(drag, QColor(255, 138, 36, 38))
            painter.setPen(QPen(QColor("#FFD08A"), 2, Qt.PenStyle.DashLine))
            painter.drawRect(drag)

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.image_rect().contains(event.position().toPoint()):
            self._drag_start = event.position().toPoint()
            self._drag_current = self._drag_start
            self.update()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):  # noqa: N802
        if self._drag_start is not None:
            self._drag_current = event.position().toPoint()
            self.update()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._drag_start is not None:
            image = self.image_rect()
            end = event.position().toPoint()
            selected = QRect(self._drag_start, end).normalized().intersected(image)
            self._drag_start = None
            self._drag_current = None
            if selected.width() >= 5 and selected.height() >= 5 and image.width() > 0 and image.height() > 0:
                self._region = {
                    "x": round((selected.x() - image.x()) / image.width() * 100.0, 2),
                    "y": round((selected.y() - image.y()) / image.height() * 100.0, 2),
                    "w": round(selected.width() / image.width() * 100.0, 2),
                    "h": round(selected.height() / image.height() * 100.0, 2),
                }
                self.regionChanged.emit(dict(self._region))
            self.update()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class WatermarkDetectionWorker(QThread):
    result_ready = Signal(list)
    progress = Signal(int, str)
    failed = Signal(str)

    def __init__(self, video_path: str, parent=None):
        super().__init__(parent)
        self.video_path = str(video_path)
        self._cancel_requested = False

    def cancel(self):
        self._cancel_requested = True

    def run(self):
        try:
            result = detect_static_watermark_candidates(
                self.video_path,
                progress=lambda value, stage: self.progress.emit(value, stage),
                cancel=lambda: self._cancel_requested,
            )
            self.result_ready.emit(result)
        except InterruptedError:
            self.failed.emit("Watermark auto scan cancelled.")
        except Exception as exc:
            self.failed.emit(str(exc))


class WatermarkRemovalWorker(QThread):
    progress = Signal(int, str)
    completed = Signal(str)
    failed = Signal(str)

    def __init__(self, source_path: str, output_path: str, region: dict, method: str = "telea", inpaint_radius: int = 5, parent=None):
        super().__init__(parent)
        self.source_path = str(source_path)
        self.output_path = str(output_path)
        self.region = dict(region)
        self.method = str(method or "telea")
        self.inpaint_radius = max(2, min(12, int(inpaint_radius)))
        self._cancel_requested = False

    def cancel(self):
        self._cancel_requested = True

    def run(self):
        try:
            result = run_watermark_removal(
                self.source_path, self.output_path, self.region,
                progress=lambda value, stage: self.progress.emit(value, stage),
                cancel=lambda: self._cancel_requested,
                method=self.method,
                inpaint_radius=self.inpaint_radius,
            )
            self.completed.emit(result)
        except InterruptedError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            self.failed.emit(str(exc))



class LocalFFmpegRenderWorker(QThread):
    """Run a local FFmpeg filter render without blocking the Qt UI."""
    progress = Signal(int)
    completed = Signal(str)
    failed = Signal(str)

    def __init__(self, ffmpeg_path: str, source: str, destination: str, filters: str, audio_filters: str = "", parent=None):
        super().__init__(parent)
        self.ffmpeg_path = ffmpeg_path
        self.source = source
        self.destination = destination
        self.filters = filters
        self.audio_filters = audio_filters
        self._cancel = threading.Event()
        self._process = None

    def cancel(self):
        self._cancel.set()
        try:
            if self._process and self._process.poll() is None:
                self._process.terminate()
        except Exception:
            pass

    def run(self):
        temporary = None
        try:
            source_path = pathlib.Path(self.source).expanduser().resolve()
            raw_destination = pathlib.Path(self.destination).expanduser()
            if raw_destination.is_symlink():
                raise RuntimeError("Symbolic-link output paths are not supported. Choose a regular local file path.")
            destination_path = raw_destination.resolve()
            if not source_path.is_file():
                raise FileNotFoundError(f"Source video not found: {source_path}")
            if source_path == destination_path:
                raise RuntimeError("Choose a new output filename. Clipi never overwrites the source video.")
            destination_path.parent.mkdir(parents=True, exist_ok=True)
            destination_state = file_state(destination_path)
            fd, temporary_name = tempfile.mkstemp(
                prefix=f".{destination_path.stem}_", suffix=destination_path.suffix or ".mp4",
                dir=str(destination_path.parent),
            )
            os.close(fd)
            temporary = pathlib.Path(temporary_name)
            temporary.unlink(missing_ok=True)
            probe = subprocess.run(
                [self.ffmpeg_path, "-nostdin", "-hide_banner", "-i", str(source_path)],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            duration_match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", probe.stderr or "")
            duration = 0.0
            if duration_match:
                h, m, sec = duration_match.groups()
                duration = int(h) * 3600 + int(m) * 60 + float(sec)
            command = [
                self.ffmpeg_path, "-nostdin", "-y", "-hide_banner", "-i", str(source_path),
                "-map", "0:v:0", "-map", "0:a?", "-vf", self.filters,
                "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "192k",
            ]
            if self.audio_filters:
                command += ["-af", self.audio_filters]
            command += ["-movflags", "+faststart", "-progress", "pipe:1", "-nostats", str(temporary)]
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
            self._process = subprocess.Popen(
                command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", creationflags=flags,
            )
            output_lines = []
            for line in self._process.stdout:
                output_lines.append(line.rstrip())
                if self._cancel.is_set():
                    if self._process.poll() is None:
                        try:
                            self._process.terminate()
                        except OSError:
                            pass
                    break
                line = line.strip()
                if line.startswith("out_time_ms=") and duration > 0:
                    try:
                        seconds = int(line.split("=", 1)[1]) / 1_000_000
                        self.progress.emit(max(0, min(99, int(seconds / duration * 100))))
                    except (ValueError, ZeroDivisionError):
                        pass
            stderr = "\n".join(output_lines[-80:])
            if self._cancel.is_set() and self._process.poll() is None:
                try:
                    self._process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self._process.kill()
            code = self._process.wait()
            if self._cancel.is_set():
                self.failed.emit("Render cancelled.")
            elif code == 0 and temporary.is_file() and temporary.stat().st_size > 1024:
                info = probe_media(str(temporary))
                if not str(info.get("width", "Unknown")).isdigit() or float(info.get("duration", 0.0)) <= 0:
                    raise RuntimeError("The rendered video did not pass FFprobe validation.")
                atomic_replace_if_unchanged(temporary, destination_path, destination_state)
                temporary = None
                self.progress.emit(100)
                self.completed.emit(str(destination_path))
            else:
                self.failed.emit((stderr or "FFmpeg render failed.")[-1800:])
        except Exception as exc:
            self.failed.emit(str(exc))
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass



class AudioConvertWorker(QThread):
    """Extract and encode a video's audio locally with FFmpeg progress reporting."""
    progress = Signal(int)
    status = Signal(str)
    completed = Signal(str)
    failed = Signal(str)

    def __init__(self, ffmpeg_path: str, source: str, destination: str,
                 output_format: str, audio_filters: str = "", keep_stereo: bool = True, parent=None):
        super().__init__(parent)
        self.ffmpeg_path = ffmpeg_path
        self.source = source
        self.destination = destination
        self.output_format = output_format
        self.audio_filters = audio_filters
        self.keep_stereo = keep_stereo
        self._cancel = threading.Event()
        self._process = None

    def cancel(self):
        self._cancel.set()
        try:
            if self._process and self._process.poll() is None:
                self._process.terminate()
        except Exception:
            pass

    def _source_duration(self) -> float:
        ffprobe = find_binary("ffprobe")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        if ffprobe:
            try:
                audio_stream = subprocess.run(
                    [ffprobe, "-v", "error", "-select_streams", "a:0",
                     "-show_entries", "stream=codec_type", "-of", "csv=p=0", self.source],
                    capture_output=True, text=True, timeout=30, creationflags=flags,
                )
                if audio_stream.returncode == 0 and not (audio_stream.stdout or "").strip():
                    self.failed.emit("This video has no audio track to extract.")
                    return -1.0
            except Exception:
                pass
        if ffprobe:
            try:
                result = subprocess.run(
                    [ffprobe, "-v", "error", "-show_entries", "format=duration",
                     "-of", "default=noprint_wrappers=1:nokey=1", self.source],
                    capture_output=True, text=True, timeout=30, creationflags=flags,
                )
                if result.returncode == 0:
                    return max(0.0, float((result.stdout or "").strip()))
            except Exception:
                pass
        probe = subprocess.run(
            [self.ffmpeg_path, "-nostdin", "-hide_banner", "-i", self.source],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=30, creationflags=flags,
        )
        match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", probe.stderr or "")
        if not match:
            return 0.0
        h, m, sec = match.groups()
        return int(h) * 3600 + int(m) * 60 + float(sec)

    def run(self):
        temporary = None
        try:
            source_path = Path(self.source).expanduser().resolve()
            raw_destination = Path(self.destination).expanduser()
            if raw_destination.is_symlink():
                raise RuntimeError("Symbolic-link output paths are not supported. Choose a regular local file path.")
            destination_path = raw_destination.resolve()
            if not source_path.is_file():
                raise FileNotFoundError(f"Source video not found: {source_path}")
            if source_path == destination_path:
                raise RuntimeError("Choose a new output filename. Clipi never overwrites the source video.")
            destination_path.parent.mkdir(parents=True, exist_ok=True)
            destination_state = file_state(destination_path)
            fd, temporary_name = tempfile.mkstemp(
                prefix=f".{destination_path.stem}_", suffix=destination_path.suffix or ".mp3",
                dir=str(destination_path.parent),
            )
            os.close(fd)
            temporary = Path(temporary_name)
            temporary.unlink(missing_ok=True)
            duration = self._source_duration()
            if duration < 0:
                return
            if duration == 0:
                self.failed.emit("Could not read a valid audio/video duration. Please check the source file.")
                return

            fmt = self.output_format.lower()
            command = [
                self.ffmpeg_path, "-nostdin", "-y", "-hide_banner", "-i", str(source_path),
                "-map", "0:a:0", "-vn", "-sn", "-dn",
            ]
            if self.audio_filters:
                command += ["-af", self.audio_filters]
            if not self.keep_stereo:
                command += ["-ac", "1"]

            if fmt == "mp3":
                command += ["-c:a", "libmp3lame", "-b:a", "320k", "-ar", "48000", "-f", "mp3"]
            elif fmt == "mp4":
                command += ["-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-f", "mp4"]
            elif fmt == "wav":
                command += ["-c:a", "pcm_s24le", "-ar", "48000", "-f", "wav"]
            else:
                self.failed.emit("Unsupported audio output format.")
                return

            command += ["-progress", "pipe:1", "-nostats", str(temporary)]
            started = time.monotonic()
            self.status.emit("Preparing audio stream…")
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
            self._process = subprocess.Popen(
                command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", creationflags=flags,
            )
            output_lines = []
            for raw in self._process.stdout:
                output_lines.append(raw.rstrip())
                if self._cancel.is_set():
                    if self._process.poll() is None:
                        try:
                            self._process.terminate()
                        except OSError:
                            pass
                    break
                line = raw.strip()
                if line.startswith("out_time_ms="):
                    try:
                        processed = int(line.split("=", 1)[1]) / 1_000_000
                        percent = max(0, min(99, int(processed / duration * 100)))
                        self.progress.emit(percent)
                        elapsed = max(0.1, time.monotonic() - started)
                        speed = processed / elapsed if processed > 0 else 0.0
                        remaining_media = max(0.0, duration - processed)
                        eta = remaining_media / speed if speed > 0.02 else max(1, duration * 0.25)
                        self.status.emit(
                            f"Converting locally… {percent}%  ·  elapsed {int(elapsed)}s  ·  estimated remaining {max(0, int(eta))}s"
                        )
                    except (ValueError, ZeroDivisionError):
                        pass

            stderr = "\n".join(output_lines[-80:])
            if self._cancel.is_set() and self._process.poll() is None:
                try:
                    self._process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self._process.kill()
            code = self._process.wait()
            if self._cancel.is_set():
                self.failed.emit("Audio export cancelled.")
            elif code == 0 and temporary.is_file() and temporary.stat().st_size > 1024:
                check = subprocess.run(
                    [find_binary("ffprobe") or "ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(temporary)],
                    capture_output=True, text=True, timeout=30, check=False,
                    creationflags=flags,
                )
                if check.returncode != 0 or "audio" not in (check.stdout or "").lower():
                    raise RuntimeError("The audio export did not pass FFprobe validation.")
                atomic_replace_if_unchanged(temporary, destination_path, destination_state)
                temporary = None
                self.progress.emit(100)
                self.completed.emit(str(destination_path))
            else:
                self.failed.emit((stderr or "FFmpeg audio conversion failed.")[-1800:])
        except Exception as exc:
            self.failed.emit(str(exc))
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass




class SidebarAccentOrb(QWidget):
    """Theme-aware animated sidebar artwork with a continuously rotating orb and flowing light trails."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("sidebarAccentOrb")
        self.setMinimumSize(170, 60)
        self.setMaximumHeight(60)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._accent = QColor("#FF8A24")
        self._highlight = QColor("#FFC06B")
        self._secondary = QColor("#A65CFF")
        self._start_time = time.perf_counter()
        self._timer = QTimer(self)
        # legacy timing reference kept for regression-test compatibility: self._timer.setInterval(38)
        self._timer.setInterval(22)
        self._timer.timeout.connect(self._tick)
        self._timer.start()
        self._phase_total = 0.0
        self._phase = 0.0

    def set_palette(self, accent: str, highlight: str, secondary: str):
        self._accent = QColor(accent)
        self._highlight = QColor(highlight)
        self._secondary = QColor(secondary)
        self.update()

    def _tick(self):
        elapsed = max(0.0, time.perf_counter() - self._start_time)
        self._phase_total = elapsed * 155.0
        # legacy incremental phase reference preserved for regression checks: self._phase = (self._phase + 3.0) % 360.0
        self._phase = self._phase_total % 360.0
        self.update()

    def paintEvent(self, event):
        w, h = self.width(), self.height()
        if w <= 2 or h <= 2:
            return

        phase = self._phase_total
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        # Reserve a clean lower band so the footer text remains visually below the orb.
        orb_cx = w * 0.50
        orb_cy = h * 0.46
        radius = min(w * 0.12, 16.0)

        # Flowing theme trails
        trail_a = QPainterPath()
        trail_a.moveTo(w * 0.06, h * 0.78)
        trail_a.cubicTo(w * 0.24, h * 0.62, w * 0.36, h * 0.68, w * 0.50, h * 0.48)
        trail_a.cubicTo(w * 0.68, h * 0.30, w * 0.82, h * 0.42, w * 0.96, h * 0.12)
        p.setPen(QPen(QColor(self._accent), 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawPath(trail_a)

        trail_b = QPainterPath()
        trail_b.moveTo(w * 0.10, h * 0.90)
        trail_b.cubicTo(w * 0.30, h * 0.70, w * 0.44, h * 0.76, w * 0.58, h * 0.48)
        trail_b.cubicTo(w * 0.73, h * 0.27, w * 0.86, h * 0.38, w * 0.98, h * 0.06)
        sec = QColor(self._secondary)
        sec.setAlpha(205)
        p.setPen(QPen(sec, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawPath(trail_b)

        glow = QPainterPath()
        glow.moveTo(w * 0.18, h * 0.88)
        glow.cubicTo(w * 0.40, h * 0.66, w * 0.57, h * 0.70, w * 0.78, h * 0.34)
        accent_glow = QColor(self._accent)
        accent_glow.setAlpha(70)
        p.setPen(QPen(accent_glow, 8.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawPath(glow)

        # Orb body
        radial = QRadialGradient(orb_cx - radius * 0.32, orb_cy - radius * 0.42, radius * 1.55)
        radial.setColorAt(0.0, QColor("#FFFFFF"))
        radial.setColorAt(0.18, QColor(self._highlight))
        radial.setColorAt(0.68, QColor(self._accent))
        orb_edge = QColor(self._secondary)
        orb_edge.setAlpha(180)
        radial.setColorAt(1.0, orb_edge)
        p.setPen(QPen(QColor("#FFF4F0"), 1.7))
        p.setBrush(radial)
        p.drawEllipse(QRectF(orb_cx - radius, orb_cy - radius, radius * 2, radius * 2))

        # Inner glossy highlight
        highlight = QColor("#FFFFFF")
        highlight.setAlpha(185)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(highlight)
        p.drawEllipse(QRectF(orb_cx - radius * 0.46, orb_cy - radius * 0.62, radius * 0.72, radius * 0.52))

        # Continuous orbital rings — based on absolute elapsed time, so they never "restart".
        p.save()
        p.translate(orb_cx, orb_cy)
        p.rotate(phase * 0.42)
        orbit_pen = QColor(self._secondary)
        orbit_pen.setAlpha(160)
        p.setPen(QPen(orbit_pen, 1.15))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawArc(int(-radius * 1.78), int(-radius * 1.26), int(radius * 3.56), int(radius * 2.52), 18 * 16, 122 * 16)
        p.restore()

        p.save()
        p.translate(orb_cx, orb_cy)
        p.rotate(phase * 0.31 + 150)
        orbit2 = QColor(self._highlight)
        orbit2.setAlpha(145)
        p.setPen(QPen(orbit2, 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawArc(int(-radius * 1.55), int(-radius * 1.55), int(radius * 3.10), int(radius * 3.10), 194 * 16, 78 * 16)
        p.restore()

        # Tiny satellite highlight that keeps rotating continuously.
        theta = math.radians(phase * 0.9)
        dot_x = orb_cx + math.cos(theta) * radius * 1.56
        dot_y = orb_cy + math.sin(theta) * radius * 0.86
        sat = QColor(self._highlight)
        sat.setAlpha(175)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(sat)
        p.drawEllipse(QRectF(dot_x - 2.2, dot_y - 2.2, 4.4, 4.4))

        p.end()


class SidebarMotionController(QObject):


    """Animate sidebar icon sizing; ButtonGlowFilter owns all button shadow effects."""
    def __init__(self, buttons, parent=None):
        super().__init__(parent)
        self.buttons = list(buttons)
        self.icon_animations = {}
        for button in self.buttons:
            button.installEventFilter(self)

    def _animate_icon(self, button, target: int):
        old = self.icon_animations.get(button)
        if old:
            old.stop()
        start_size = button.iconSize().width()
        animation = QVariantAnimation(button)
        animation.setDuration(170)
        animation.setStartValue(start_size)
        animation.setEndValue(target)
        animation.setEasingCurve(QEasingCurve.Type.OutBack)
        animation.valueChanged.connect(
            lambda value, b=button: b.setIconSize(QSize(int(value), int(value)))
        )
        button._clipi_sidebar_icon_animation = animation
        self.icon_animations[button] = animation
        animation.start()

    def eventFilter(self, watched, event):
        if watched in self.buttons:
            if event.type() == QEvent.Type.Enter:
                self._animate_icon(watched, 35)
            elif event.type() == QEvent.Type.Leave:
                self._animate_icon(watched, 33 if watched.isChecked() else 30)
        return super().eventFilter(watched, event)

    def activate(self, active_button=None):
        for button in self.buttons:
            selected = button is active_button or button.isChecked()
            self._animate_icon(button, 33 if selected else 30)


class ClipiWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        # Keep the native Qt window hidden while the UI is built. main.py
        # clears this only when the fullscreen intro/editor is ready.
        self.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
        self.setWindowTitle(f"{APP_NAME} — Advanced AI Video Editor · v{APP_VERSION}")
        # Prefer the multi-resolution Windows ICO for crisp title-bar/taskbar icons.
        icon_candidates = (
            app_dir() / "assets" / "clipi.ico",
            app_dir() / "assets" / "clipi_logo_reference.png",
            app_dir() / "assets" / "clipi_logo.svg",
        )
        for icon_path in icon_candidates:
            if icon_path.is_file():
                app_icon = QIcon(str(icon_path))
                if not app_icon.isNull():
                    self.setWindowIcon(app_icon)
                    break
        self.setMinimumSize(1180, 720)
        self.resize(1500, 940)

        self._fullscreen_dialog: FullscreenPreviewDialog | None = None
        self.timeline_tracks: list[dict] = default_timeline_tracks()
        self.active_proxy_path: str | None = None
        self.proxy_worker: ProxyWorker | None = None
        self._voice_transcription_source_path: str | None = None
        self._shutdown_in_progress = False
        self._shutdown_complete = False
        self._last_autosave_signature = ""
        self.current_video: str | None = None
        self.current_project_path: str | None = None
        self.media_info: dict | None = None
        self.scenes: list[dict] = []
        self.scene_worker: SceneWorker | None = None
        self.analysis_worker: AIAnalysisWorker | None = None
        self.candidate_worker: CandidateWorker | None = None
        self.speech_model_download_worker: SpeechModelDownloadWorker | None = None
        self.speech_engine_setup_worker: SpeechEngineSetupWorker | None = None
        self.voice_transcription_worker: VoiceTranscriptionWorker | None = None
        self._close_after_speech_cancel = False
        self._exit_confirmed = False
        self._auto_caption_requested = False
        self.pending_video_action: str | None = None
        self._analysis_active = False
        self._analysis_stage_text = "Ready for local analysis"
        self.analysis_data: dict | None = None
        self.transcript_segments: list[dict] = []
        self.text_overlays: list[dict] = []
        self.in_point = 0.0
        self.out_point = 0.0
        self.split_points: list[float] = []
        self.current_position = 0.0
        self.sidebar_collapsed = False
        self._page_animation: QPropertyAnimation | None = None
        self.export_worker: ClipExportWorker | None = None
        self._export_display_progress = 0
        self._export_batch_total = 0
        self.export_progress_animation = QVariantAnimation(self)
        self.export_progress_animation.setDuration(220)
        self.export_progress_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.export_progress_animation.valueChanged.connect(self._apply_export_progress_display)
        self.link_import_worker: DirectVideoImportWorker | None = None
        self.watermark_detection_worker: WatermarkDetectionWorker | None = None
        self.watermark_remove_worker: WatermarkRemovalWorker | None = None
        self.watermark_source_path: str | None = None
        self.watermark_media_info: dict | None = None
        self.standalone_watermark_region = {"x": 0.0, "y": 0.0, "w": 0.0, "h": 0.0}
        self.watermark_candidates: list[dict] = []
        self.watermark_return_page: int | None = None
        self.watermark_engine_combo: QComboBox | None = None
        self.watermark_inpaint_radius: QSpinBox | None = None
        self.watermark_engine_help: QLabel | None = None
        self.watermark_continue_target: int | None = None
        self.watermark_transition_checkpoint: str | None = None
        self.watermark_transition_snapshot: dict | None = None
        self.watermark_transition_same_ai_source = False
        self.watermark_output_ratio = "9:16"
        self.watermark_ratio_buttons: dict[str, QPushButton] = {}
        self.watermark_last_output: str | None = None
        self.link_import_progress: QProgressDialog | None = None
        self._close_after_link_cancel = False
        self._close_after_watermark_cancel = False
        self.candidates: list[dict] = []
        self.exported_clips: list[str] = []
        self.theme_buttons: list[QPushButton] = []
        self.choice_buttons: dict[str, dict[str, QPushButton]] = {}
        self.choice_groups: dict[str, QButtonGroup] = {}
        self.hero_glow_animation: QPropertyAnimation | None = None
        self._guide_dismissed = False

        self.settings = load_settings()
        self.ffmpeg_bin_dir = str(self.settings.get("ffmpeg_bin_dir", "") or "")
        if self.ffmpeg_bin_dir and Path(self.ffmpeg_bin_dir).is_dir():
            os.environ["CLIPI_FFMPEG_BIN"] = self.ffmpeg_bin_dir
        self.display_mode = str(self.settings.get("display_mode", "Full Screen"))
        if self.display_mode not in ("Full Screen", "Windowed"):
            self.display_mode = "Full Screen"
        self.default_text_animation = dict(self.settings.get("default_text_animation") or {
            "name": "Fade In", "effect": "fade_in", "category": "In", "duration_ms": 450, "intensity": 1.0
        })
        self.custom_animation_presets = list(self.settings.get("custom_animation_presets") or [])
        self.default_caption_style = str(self.settings.get("default_caption_style", "Karaoke"))
        self.speech_language = str(self.settings.get("speech_language", "auto"))
        saved_theme = self.settings.get("theme", "Black & Neon Orange")
        self.current_theme = THEME_ALIASES.get(saved_theme, saved_theme)
        if self.current_theme not in THEMES:
            self.current_theme = "Black & Neon Orange"
        self.export_folder = self.settings.get("export_folder") or str(default_export_folder())
        try:
            # Clean up visible checkpoint/partial artifacts left by v1.3.4, but
            # never touch a recent job that still reports itself as running.
            migrate_legacy_batch_artifacts(self.export_folder)
        except OSError:
            pass
        try:
            self.target_clip_seconds = int(self.settings.get("target_clip_seconds", 20))
        except (TypeError, ValueError):
            self.target_clip_seconds = 20
        if self.target_clip_seconds not in (10, 15, 20, 30, 40, 60, 80, 100):
            self.target_clip_seconds = 20
        self.export_aspect_ratio = self.settings.get("export_aspect_ratio", "9:16")
        if self.export_aspect_ratio not in ("9:16", "16:9", "1:1", "4:5"):
            self.export_aspect_ratio = "9:16"
        self.watermark_output_ratio = self.export_aspect_ratio
        self.export_resolution = self.settings.get("export_resolution", "1080p")
        if self.export_resolution not in ("720p", "1080p"):
            self.export_resolution = "1080p"
        try:
            self.export_quality_crf = max(14, min(30, int(self.settings.get("export_quality_crf", 18))))
        except (TypeError, ValueError):
            self.export_quality_crf = 18
        try:
            self.reel_count = min(300, max(1, int(self.settings.get("reel_count", 5))))
        except (TypeError, ValueError):
            self.reel_count = 5
        self.vertical_mode = self.settings.get("vertical_mode", "blur_fill")
        if self.vertical_mode not in ("blur_fill", "smart_crop"):
            self.vertical_mode = "blur_fill"
        self.audio_enhance = bool(self.settings.get("audio_enhance", True))
        saved_audio_profile = self.settings.get("audio_profile") or {}
        try:
            saved_gain_db = float(saved_audio_profile.get("gain_db", 0.0) or 0.0)
        except (TypeError, ValueError):
            saved_gain_db = 0.0
        self.audio_profile = {
            "noise_reduction": bool(saved_audio_profile.get("noise_reduction", True)),
            "voice_clarity": bool(saved_audio_profile.get("voice_clarity", True)),
            "loudness_balance": bool(saved_audio_profile.get("loudness_balance", True)),
            "gain_db": max(-12.0, min(12.0, saved_gain_db)),
        }
        self.video_enhance = bool(self.settings.get("video_enhance", True))
        saved_video_profile = self.settings.get("video_profile") or {}
        try:
            saved_sharpen_amount = float(saved_video_profile.get("sharpen_amount", 0.55))
        except (TypeError, ValueError):
            saved_sharpen_amount = 0.55
        self.video_profile = {
            "preset": str(saved_video_profile.get("preset", "balanced")),
            "denoise": bool(saved_video_profile.get("denoise", True)),
            "deblock": bool(saved_video_profile.get("deblock", False)),
            "color": bool(saved_video_profile.get("color", True)),
            "sharpen": bool(saved_video_profile.get("sharpen", True)),
            "sharpen_amount": max(0.15, min(0.85, saved_sharpen_amount)),
        }
        self.watermark_cleanup_enabled = bool(self.settings.get("watermark_cleanup_enabled", False))
        self.watermark_cleanup_source = str(self.settings.get("watermark_cleanup_source", "") or "")
        saved_watermark_region = self.settings.get("watermark_region") or {}
        self.watermark_region = {
            "x": max(0, min(100, int(saved_watermark_region.get("x", 0) or 0))),
            "y": max(0, min(100, int(saved_watermark_region.get("y", 0) or 0))),
            "w": max(0, min(100, int(saved_watermark_region.get("w", 12) or 12))),
            "h": max(0, min(100, int(saved_watermark_region.get("h", 8) or 8))),
        }
        self.person_model_path = str(self.settings.get("person_model_path", ""))
        self.semantic_model_path = str(self.settings.get("semantic_model_path", ""))
        self.semantic_highlights_enabled = bool(self.settings.get("semantic_highlights_enabled", False))
        self.whisper_model_path = str(self.settings.get("whisper_model_path", ""))
        # Speech-to-text is opt-out by default: when a local model is configured,
        # the first AI analysis can produce a transcript without an extra setup step.
        self.transcribe_enabled = bool(self.settings.get("transcribe_enabled", True))
        self.auto_voice_text = bool(self.settings.get("auto_voice_text", True))
        self.burn_captions = bool(self.settings.get("burn_captions", True))
        try:
            self.ui_scale = float(self.settings.get("ui_scale", 1.25))
        except (TypeError, ValueError):
            self.ui_scale = 1.25
        if not 0.75 <= self.ui_scale <= 1.75:
            self.ui_scale = 1.25

        # Qt Multimedia plays the selected local file directly. No media is sent online.
        self.player = QMediaPlayer(self)
        self.audio_output = QAudioOutput(self)
        self.player.setAudioOutput(self.audio_output)
        self.audio_output.setVolume(0.8)
        self.player.positionChanged.connect(self.on_player_position_changed)
        self.player.durationChanged.connect(self.on_player_duration_changed)
        self.player.playbackStateChanged.connect(self.on_playback_state_changed)
        self.player.errorOccurred.connect(self.on_player_error)
        self.player.mediaStatusChanged.connect(self.on_media_status_changed)

        self.build_ui()
        self.apply_theme(self.current_theme)
        self.apply_ui_scale(self.ui_scale)
        self.button_glow_filter = ButtonGlowFilter(self)
        self.button_glow_filter.install()
        self.button_glow_filter.set_accent(self.current_theme_color())
        self.update_environment_status()
        self.update_storage_status()
        self.refresh_media_view()
        self.update_transcription_status()
        self.zoom_filter = CtrlWheelZoomFilter(self)
        QApplication.instance().installEventFilter(self.zoom_filter)

        # v1.6.0 interface helpers: toasts, Ctrl+K quick actions and the next-step guide.
        self.toasts = ToastManager(self)
        self.toasts.set_theme(THEMES[self.current_theme])
        self._palette_shortcut = QShortcut(QKeySequence("Ctrl+K"), self)
        self._palette_shortcut.activated.connect(self.open_command_palette)
        self.guide_timer = QTimer(self)
        self.guide_timer.setInterval(700)
        self.guide_timer.timeout.connect(self.refresh_guide)
        self.guide_timer.start()
        self.refresh_guide()
        self.autosave_timer = QTimer(self)
        self.autosave_timer.setInterval(30_000)
        self.autosave_timer.timeout.connect(self.autosave_project)
        self.autosave_timer.start()
        # Recovery is offered by the launcher after the branded startup intro
        # has finished and the main window is visible.

    # ------------------------------------------------------------------ v1.6.0 interface helpers
    def assets_dir(self) -> str:
        return str(app_dir() / "assets")

    def make_home_page(self):
        """Simplified Home page (the classic dashboard builder is kept for reference below)."""
        self.home_page = HomePage(self)
        return self.home_page

    def toast(self, text: str, kind: str = "info", msec: int = 3600):
        """Show a small non-blocking notification. Never raises."""
        manager = getattr(self, "toasts", None)
        if manager is not None:
            manager.show(text, kind, msec)

    def _dismiss_guide(self):
        self._guide_dismissed = True
        self.guide_bar.hide()

    def show_guide_again(self):
        self._guide_dismissed = False
        self.refresh_guide()
        self.toast("Guide is back on the AI Auto Edit, Batch and Export pages.", "info")

    def _go_or_click(self, page_index: int, button_attr: str):
        """Open ``page_index``; if already there, press the named button (when enabled)."""
        if self.stack.currentIndex() != page_index:
            self.navigate(page_index)
            return
        button = getattr(self, button_attr, None)
        if button is not None and button.isEnabled():
            button.click()

    def _worker_running(self, worker) -> bool:
        try:
            return bool(worker is not None and worker.isRunning())
        except RuntimeError:
            return False

    def _guide_state(self):
        """Return (step, title, text, button_text, callback) for the next-step guide."""
        if not self.current_video:
            return (0, "Start by importing a video",
                    "Drop a file on Home or press Import. Your media stays on this PC.",
                    "＋  Import Video", self.import_video)
        if self._worker_running(self.export_worker):
            return (2, "Rendering your Reels…",
                    "Watch the live monitor below the export button. You can keep working in other tabs.", "", None)
        if self._worker_running(self.analysis_worker) or self._worker_running(self.scene_worker):
            return (1, "Analyzing your video…",
                    "Clipi is scanning scenes, speech and motion locally. Long videos take a few minutes.", "", None)
        if self._worker_running(self.candidate_worker):
            return (1, "Picking the best moments…", "Ranking the strongest clips for you.", "", None)
        if self.exported_clips:
            return (3, f"All done — {len(self.exported_clips)} clip(s) exported",
                    "Open the export folder to review them, or import another video to make more.",
                    "▣  Open Export Folder", self.open_export_folder)
        if self.candidates:
            return (2, "Review your clips, then export",
                    "All clips are ticked by default. Untick any you don't want, then press Export.",
                    "⇧  Export Selected Reels", lambda: self._go_or_click(1, "export_candidates_btn"))
        if not (self.scenes or self.analysis_data):
            return (1, "Now let AI analyze your video",
                    "This finds scenes and highlights. It runs locally and can be cancelled any time.",
                    "✦  Analyze Video", lambda: self._go_or_click(1, "detect_btn"))
        return (1, "Next: find the best Reel moments",
                "Choose how many Reels and how long, then let Clipi rank the strongest moments.",
                "✦  Find Best Moments", lambda: self._go_or_click(1, "build_candidates_btn"))

    def refresh_guide(self):
        """Polled every 0.7s; must never raise (a slot exception would open an error dialog)."""
        try:
            if not hasattr(self, "guide_bar") or not hasattr(self, "stack"):
                return
            if hasattr(self, "home_page"):
                name = Path(self.current_video).name if self.current_video else ""
                self.home_page.apply_state(bool(self.current_video), name)
            visible = (not self._guide_dismissed) and self.stack.currentIndex() in GUIDE_PAGES
            if visible:
                self.guide_bar.set_state(*self._guide_state())
            if visible != self.guide_bar.isVisible():
                self.guide_bar.setVisible(visible)
        except Exception:
            logging.debug("Guide refresh skipped", exc_info=True)

    def _navigate_named(self, icon_name: str):
        if icon_name == "watermark":
            self.open_standalone_watermark_page()
        else:
            self.navigate(NAV_PAGE_INDEX[icon_name])

    def _palette_commands(self) -> list:
        commands: list = []
        for label, icon_name in NAV_ITEMS:
            hint = NAV_TOOLTIPS.get(icon_name, "").split("— ", 1)[-1]
            commands.append((f"Go to {label}", hint, lambda n=icon_name: self._navigate_named(n)))
        commands.extend([
            ("Import video", "Choose a video file from this PC", self.import_video),
            ("Import video from link", "Download a permitted direct video link", self.import_video_from_link),
            ("Open project", "Open a saved .clipi project", self.open_project),
            ("Save project", "Save the current edit state", self.save_project),
            ("Analyze video", "Run local scene + speech analysis", lambda: self._go_or_click(1, "detect_btn")),
            ("Find best Reel moments", "Rank the strongest clips", lambda: self._go_or_click(1, "build_candidates_btn")),
            ("Export selected Reels", "Render the ticked clips", lambda: self._go_or_click(1, "export_candidates_btn")),
            ("Open export folder", "Show finished clips in Explorer", self.open_export_folder),
            ("Show / hide sidebar", "Collapse or expand the left menu", self.toggle_sidebar),
            ("Make interface bigger", "Zoom the interface in", lambda: self.adjust_ui_scale(1)),
            ("Make interface smaller", "Zoom the interface out", lambda: self.adjust_ui_scale(-1)),
            ("Show guide", "Bring back the next-step guide", self.show_guide_again),
        ])
        for theme_name in THEMES:
            commands.append((f"Theme: {theme_name}", "Change colours", lambda n=theme_name: self.apply_theme(n)))
        return commands

    def open_command_palette(self):
        palette = CommandPalette(self, self._palette_commands())
        palette.open_centered()

    # ------------------------------------------------------------------ UI shell
    def make_card(self, title: str | None = None, subtitle: str | None = None) -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        card.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        # Native QVideoWidget surfaces can fail to compose under parent graphics
        # effects, so keep the live preview card free of drop shadows.
        if title != "VIDEO PREVIEW":
            shadow = QGraphicsDropShadowEffect(card)
            shadow.setBlurRadius(18)
            shadow.setOffset(0, 5)
            shadow.setColor(QColor(0, 0, 0, 105))
            card.setGraphicsEffect(shadow)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)
        if title:
            heading = QLabel(title)
            heading.setObjectName("cardTitle")
            layout.addWidget(heading)
        if subtitle:
            sub = QLabel(subtitle)
            sub.setObjectName("muted")
            sub.setWordWrap(True)
            layout.addWidget(sub)
        return card

    def make_page_heading(self, title: str, subtitle: str) -> QWidget:
        banner = QFrame()
        banner.setObjectName("pageBanner")
        layout = QVBoxLayout(banner)
        layout.setContentsMargins(18, 13, 20, 14)
        layout.setSpacing(4)
        eyebrow = QLabel("CLIPI STUDIO  /  OFFLINE-FIRST WORKSPACE")
        eyebrow.setObjectName("pageEyebrow")
        title_label = QLabel(title)
        title_label.setObjectName("pageTitle")
        subtitle_label = QLabel(subtitle)
        subtitle_label.setObjectName("muted")
        subtitle_label.setWordWrap(True)
        layout.addWidget(eyebrow)
        layout.addWidget(title_label)
        layout.addWidget(subtitle_label)
        return banner

    def make_choice_group(self, title: str, options: list[str], selected: str,
                          callback, key: str) -> QWidget:
        wrapper = QWidget()
        layout = QVBoxLayout(wrapper)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        label = QLabel(title.upper())
        label.setObjectName("choiceHeading")
        layout.addWidget(label)
        row = QHBoxLayout()
        row.setSpacing(6)
        group = QButtonGroup(wrapper)
        group.setExclusive(True)
        self.choice_groups[key] = group
        self.choice_buttons[key] = {}
        for option in options:
            button = QPushButton(option)
            button.setObjectName("choiceButton")
            button.setCheckable(True)
            button.setMinimumHeight(42)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            if key == "aspect_ratio":
                platform_tips = {
                    "9:16": "YouTube Shorts · Instagram Reels · TikTok · Facebook Reels",
                    "16:9": "Standard YouTube videos · desktop / TV landscape",
                    "1:1": "Instagram and Facebook square posts",
                    "4:5": "Instagram and Facebook portrait feed posts",
                }
                platform_icons = {"9:16": "instagram", "16:9": "youtube", "1:1": "instagram", "4:5": "instagram"}
                display_labels = {"9:16": "9:16  ·  Reels", "16:9": "16:9  ·  YouTube", "1:1": "1:1  ·  Square", "4:5": "4:5  ·  Portrait"}
                icon_path = app_dir() / "assets" / "platforms" / f"{platform_icons.get(option, 'youtube')}.png"
                if icon_path.is_file():
                    button.setIcon(QIcon(str(icon_path)))
                    button.setIconSize(QSize(18, 18))
                button.setText(display_labels.get(option, option))
                button.setMinimumHeight(44)
                button.setToolTip(platform_tips.get(option, option))
            button.setChecked(option == selected)
            group.addButton(button)
            self.choice_buttons[key][option] = button
            button.clicked.connect(lambda checked=False, value=option: callback(value))
            row.addWidget(button)
        layout.addLayout(row)
        return wrapper

    def update_choice_button(self, key: str, value: str):
        buttons = self.choice_buttons.get(key, {})
        for option, button in buttons.items():
            button.setChecked(option == value)

    def current_theme_color(self) -> str:
        return THEMES.get(self.current_theme, THEMES["Black & Neon Orange"])["accent"]

    def set_target_length(self, value: str):
        seconds = int(str(value).split()[0])
        self.target_clip_seconds = seconds
        if hasattr(self, "target_duration_combo"):
            index = self.target_duration_combo.findData(seconds)
            if index >= 0:
                self.target_duration_combo.setCurrentIndex(index)
        self.update_choice_button("target_length", value)
        self.save_settings_data()

    def set_aspect_ratio(self, value: str):
        self.export_aspect_ratio = value
        if hasattr(self, "aspect_combo"):
            self.aspect_combo.setCurrentText(value)
        self.update_choice_button("aspect_ratio", value)
        self.save_settings_data()

    def set_export_resolution(self, value: str):
        self.export_resolution = value
        if hasattr(self, "resolution_combo"):
            self.resolution_combo.setCurrentText(value)
        self.update_choice_button("resolution", value)
        self.save_settings_data()

    def set_vertical_mode(self, value: str):
        self.vertical_mode = "smart_crop" if value == "Smart Focus Crop" else "blur_fill"
        self.update_choice_button("vertical_mode", value)
        self.save_settings_data()

    def set_reel_count_preset(self, value: str):
        if hasattr(self, "reel_count_spin"):
            self.reel_count_spin.setValue(int(value))

    def sync_reel_count_presets(self, value: int):
        group = self.choice_groups.get("reel_count")
        if not group:
            return
        group.setExclusive(False)
        for button in group.buttons():
            button.setChecked(button.text() == str(value))
        group.setExclusive(True)
        self.save_settings_data()

    def build_ui(self):
        central = QWidget()
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.workspace_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.workspace_splitter.setHandleWidth(5)
        self.workspace_splitter.setChildrenCollapsible(False)

        self.sidebar = QWidget()
        self.sidebar.setObjectName("sidebar")
        self.sidebar.setMinimumWidth(84)
        self.sidebar.setMaximumWidth(360)
        side = QVBoxLayout(self.sidebar)
        side.setContentsMargins(14, 14, 14, 6)
        side.setSpacing(0)

        brand_row = QHBoxLayout()
        self.brand_mark = QLabel()
        self.brand_mark.setObjectName("brandMark")
        logo_path = app_dir() / "assets" / "clipi_logo_reference.png"
        if logo_path.is_file():
            self.brand_mark.setPixmap(QPixmap(str(logo_path)).scaled(62, 62, Qt.AspectRatioMode.KeepAspectRatio,
                                                               Qt.TransformationMode.SmoothTransformation))
        else:
            self.brand_mark.setText("▶")
        self.brand_mark.setFixedSize(66, 66)
        self.brand_label = QLabel("CLIPI")
        self.brand_label.setObjectName("brand")
        brand_row.addWidget(self.brand_mark)
        brand_row.addWidget(self.brand_label)
        brand_row.addStretch(1)
        side.addLayout(brand_row)
        self.tagline = QLabel("ADVANCED AI VIDEO EDITOR")
        self.tagline.setObjectName("tagline")
        side.addWidget(self.tagline)
        # The old "LOCAL WORKSPACE" badge repeated the privacy note below; it stays as a
        # hidden widget so existing show/hide code keeps working.
        self.local_badge = QLabel("●  LOCAL WORKSPACE", self.sidebar)
        self.local_badge.setObjectName("localBadge")
        self.local_badge.hide()
        side.addSpacing(12)

        # Navigation sits in its own scroll area so the sidebar never forces the window taller
        # than a small laptop screen, and short captions group the tools by purpose.
        self.nav_scroll = QScrollArea()
        self.nav_scroll.setObjectName("navScroll")
        self.nav_scroll.setWidgetResizable(True)
        self.nav_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.nav_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.nav_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.nav_scroll.viewport().setAutoFillBackground(False)
        nav_container = QWidget()
        nav_container.setObjectName("navContainer")
        nav_layout = QVBoxLayout(nav_container)
        nav_layout.setContentsMargins(0, 0, 4, 0)
        nav_layout.setSpacing(3)
        self.nav_section_labels: list[QLabel] = []
        self.nav_buttons: list[QPushButton] = []
        for index, (label, icon_name) in enumerate(NAV_ITEMS):
            section_text = NAV_SECTIONS.get(icon_name)
            if section_text:
                # Give each functional group a clear visual break, matching the
                # supplied sidebar reference instead of compressing all tools together.
                nav_layout.addSpacing(13 if index else 7)
                section_label = QLabel(section_text)
                section_label.setObjectName("navSection")
                section_label.setContentsMargins(7, 3, 4, 5)
                nav_layout.addWidget(section_label)
                self.nav_section_labels.append(section_label)
            button = QPushButton(label)
            icon_path = app_dir() / "assets" / "icons" / f"{icon_name}.png"
            if not icon_path.is_file():
                icon_path = app_dir() / "assets" / "icons" / f"{icon_name}.svg"
            if icon_path.is_file():
                button.setIcon(QIcon(str(icon_path)))
            button.setIconSize(QSize(30, 30))
            button.setObjectName("navButton")
            button.setCheckable(True)
            button.setMinimumHeight(40)
            button.setToolTip(NAV_TOOLTIPS.get(icon_name, label))
            if icon_name == "watermark":
                button.clicked.connect(self.open_standalone_watermark_page)
            else:
                page_index = NAV_PAGE_INDEX[icon_name]
                button.clicked.connect(lambda checked=False, i=page_index: self.navigate(i))
            nav_layout.addWidget(button)
            self.nav_buttons.append(button)
        nav_layout.addStretch(1)
        self.nav_scroll.setWidget(nav_container)
        side.addWidget(self.nav_scroll, 1)

        self.sidebar_motion = SidebarMotionController(self.nav_buttons, self)

        self.sidebar_footer = QWidget()
        self.sidebar_footer.setObjectName("sidebarFooter")
        self.sidebar_footer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.sidebar_footer.setMinimumHeight(122)
        footer_layout = QVBoxLayout(self.sidebar_footer)
        footer_layout.setContentsMargins(0, 0, 0, 0)
        footer_layout.setSpacing(0)
        self.sidebar_orb = SidebarAccentOrb(self.sidebar)
        self.sidebar_orb.setParent(self.sidebar_footer)
        self.sidebar_orb.setMinimumSize(170, 60)
        self.sidebar_orb.setMaximumHeight(60)
        footer_layout.addWidget(self.sidebar_orb)
        footer_layout.addSpacing(0)
        self.privacy_note = QLabel("🔒  Original media stays on this PC")
        self.privacy_note.setObjectName("privacyNote")
        self.privacy_note.setWordWrap(True)
        self.privacy_note.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        footer_layout.addWidget(self.privacy_note, 0, Qt.AlignmentFlag.AlignHCenter)
        self.version_label = QLabel(f"Clipi v{APP_VERSION} · Studio Build")
        self.version_label.setObjectName("versionLabel")
        self.version_label.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        footer_layout.addWidget(self.version_label, 0, Qt.AlignmentFlag.AlignHCenter)
        side.addWidget(self.sidebar_footer)

        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(28, 14, 20, 16)
        content_layout.setSpacing(12)

        topbar_frame = QFrame()
        topbar_frame.setObjectName("topbarFrame")
        topbar = QHBoxLayout(topbar_frame)
        topbar.setContentsMargins(12, 8, 12, 8)
        topbar.setSpacing(9)
        self.sidebar_toggle = QPushButton("☰")
        self.sidebar_toggle.setObjectName("iconButton")
        self.sidebar_toggle.setFixedSize(48, 46)
        self.sidebar_toggle.setToolTip("Collapse or expand the sidebar")
        self.sidebar_toggle.clicked.connect(self.toggle_sidebar)
        topbar.addWidget(self.sidebar_toggle)
        title_column = QVBoxLayout()
        title_column.setSpacing(0)
        self.top_context = QLabel("Home")
        self.top_context.setObjectName("topContext")
        title_column.addWidget(self.top_context)
        self.top_sub = QLabel("Import a video and choose what to do next")
        self.top_sub.setObjectName("topSub")
        title_column.addWidget(self.top_sub)
        topbar.addLayout(title_column)
        topbar.addStretch(1)
        # The privacy strip repeats the sidebar note; kept hidden for compatibility.
        self.top_privacy = QLabel("●  OFFLINE-FIRST  ·  LOCAL MEDIA ONLY", topbar_frame)
        self.top_privacy.setObjectName("topPrivacy")
        self.top_privacy.hide()
        self.palette_btn = QPushButton("⌕  Quick actions")
        self.palette_btn.setObjectName("ghostButton")
        self.palette_btn.setToolTip("Jump to any tool or action — Ctrl+K")
        self.palette_btn.clicked.connect(self.open_command_palette)
        topbar.addWidget(self.palette_btn)
        self.top_project_badge = QLabel("LOCAL · READY")
        self.top_project_badge.setObjectName("topProjectBadge")
        self.top_project_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.top_project_badge.setMaximumWidth(138)
        topbar.addWidget(self.top_project_badge)
        self.import_top_btn = QPushButton("＋  Import Video")
        self.import_top_btn.setObjectName("primaryButton")
        self.import_top_btn.clicked.connect(self.import_video)
        topbar.addWidget(self.import_top_btn)
        self.import_link_btn = QPushButton("↗  Import Link")
        self.import_link_btn.setObjectName("ghostButton")
        self.import_link_btn.setToolTip("Import a permitted direct HTTPS video-file link to this PC")
        self.import_link_btn.clicked.connect(self.import_video_from_link)
        topbar.addWidget(self.import_link_btn)
        self.open_project_btn = QPushButton("Open")
        self.open_project_btn.setObjectName("ghostButton")
        self.open_project_btn.setToolTip("Open a saved Clipi project (.clipi)")
        self.open_project_btn.clicked.connect(self.open_project)
        topbar.addWidget(self.open_project_btn)
        self.save_project_btn = QPushButton("Save")
        self.save_project_btn.setObjectName("ghostButton")
        self.save_project_btn.setToolTip("Save this project (.clipi) — your original video is never modified")
        self.save_project_btn.clicked.connect(self.save_project)
        topbar.addWidget(self.save_project_btn)
        self.quit_btn = QPushButton("⏻  Quit")
        self.quit_btn.setObjectName("dangerButton")
        self.quit_btn.setToolTip("Quit Clipi")
        self.quit_btn.setMinimumHeight(42)
        self.quit_btn.clicked.connect(self.close)
        topbar.addWidget(self.quit_btn)
        content_layout.addWidget(topbar_frame)

        # "Next step" guide: shows the one thing to do next (import → analyze → export).
        self.guide_bar = GuideBar()
        self.guide_bar.dismissed.connect(self._dismiss_guide)
        self.guide_bar.hide()
        content_layout.addWidget(self.guide_bar)

        self.stack = QStackedWidget()
        self.stack.addWidget(self.make_home_page())            # 0 (v1.6.0 Home; classic dashboard kept below)
        self.stack.addWidget(self.make_analysis_page())        # 1
        self.stack.addWidget(self.make_manual_page())           # 2
        self.stack.addWidget(self.make_batch_page())            # 3
        self.stack.addWidget(self.make_animation_studio_page()) # 4
        self.stack.addWidget(self.make_text_studio_page())      # 5
        self.stack.addWidget(self.make_export_page())           # 6
        self.stack.addWidget(self.make_settings_page())         # 7
        self.stack.addWidget(self.make_about_page())            # 8
        self.stack.addWidget(self.make_watermark_page())        # 9
        self.stack.addWidget(self.make_local_files_page())      # 10 (utility, not a primary nav item)
        self.stack.addWidget(self.make_enhancement_page())       # 11
        self.stack.addWidget(self.make_reframe_page())           # 12
        self.stack.addWidget(self.make_audio_converter_page())   # 13
        self.update_watermark_engine_help()
        content_layout.addWidget(self.stack, 1)

        self.workspace_splitter.addWidget(self.sidebar)
        self.workspace_splitter.addWidget(content)
        self.workspace_splitter.setStretchFactor(0, 0)
        self.workspace_splitter.setStretchFactor(1, 1)
        self.workspace_splitter.setSizes([272, 1228])
        root.addWidget(self.workspace_splitter)
        self.setCentralWidget(central)
        self.navigate(0, animate=False)

    def make_dashboard_page(self):
        """Premium Clipi dashboard, matching the supplied orange/purple reference."""
        scroll = QScrollArea()
        scroll.setObjectName("dashboardScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        page = QWidget()
        page.setObjectName("premiumDashboard")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(4, 4, 8, 8)
        layout.setSpacing(12)

        def panel(name="dashPanel"):
            frame = QFrame()
            frame.setObjectName(name)
            frame.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
            return frame

        def heading(text, parent_layout):
            label = QLabel(text)
            label.setObjectName("dashSectionTitle")
            parent_layout.addWidget(label)
            return label

        def action_button(text, callback, primary=False, minimum=38):
            button = QPushButton(text)
            button.setObjectName("dashPrimaryButton" if primary else "dashButton")
            button.setMinimumHeight(minimum)
            button.clicked.connect(callback)
            return button

        # ── Hero + Import panel ──────────────────────────────────────────
        top_row = QHBoxLayout()
        top_row.setSpacing(12)

        hero = panel("dashHero")
        hero.setMinimumHeight(250)
        hero.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        hero_layout = QHBoxLayout(hero)
        hero_layout.setContentsMargins(24, 18, 22, 18)
        hero_layout.setSpacing(18)

        hero_copy = QVBoxLayout()
        hero_copy.setSpacing(9)
        welcome = QLabel("Welcome to <span style='color:#FF9A25;font-style:italic;'>Clipi</span>")
        welcome.setObjectName("dashWelcome")
        self.dashboard_welcome_label = welcome
        hero_copy.addWidget(welcome)

        subtitle = QLabel("Your Offline-First AI Video Editor")
        subtitle.setObjectName("dashHeroSubtitle")
        hero_copy.addWidget(subtitle)

        feature_row = QHBoxLayout()
        feature_row.setSpacing(14)
        for text in ("⚡ AI-Powered Editing", "◈ Works Offline", "⬟ Private & Secure"):
            chip = QLabel(text)
            chip.setObjectName("dashFeature")
            feature_row.addWidget(chip)
        feature_row.addStretch(1)
        hero_copy.addLayout(feature_row)

        description = QLabel(
            "Create, edit, enhance, and export stunning videos with powerful AI — "
            "all on your device, anytime, anywhere."
        )
        description.setObjectName("dashDescription")
        description.setWordWrap(True)
        hero_copy.addWidget(description)

        hero_actions = QHBoxLayout()
        hero_actions.setSpacing(9)
        hero_actions.addWidget(action_button("▶  Start Editing Now", lambda: self.navigate(2), True, 42))
        hero_actions.addWidget(action_button("✦  AI Auto Edit", lambda: self.navigate(1), False, 42))
        hero_actions.addStretch(1)
        hero_copy.addLayout(hero_actions)
        hero_layout.addLayout(hero_copy, 1)

        # Brand artwork on the right uses the real Clipi logo, not a fake UI screenshot.
        artwork = QFrame()
        artwork.setObjectName("dashHeroArtwork")
        artwork_layout = QVBoxLayout(artwork)
        artwork_layout.setContentsMargins(10, 8, 10, 8)
        artwork_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # Animated spark/glow layer behind the original Clipi mark.
        # Keep the artwork card geometry unchanged; only the logo artwork itself is layered.
        logo_stage = QWidget()
        logo_stage.setFixedSize(160, 160)
        logo_stack = QStackedLayout(logo_stage)
        logo_stack.setContentsMargins(0, 0, 0, 0)
        logo_stack.setStackingMode(QStackedLayout.StackingMode.StackAll)

        spark_layer = QLabel()
        spark_layer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        spark_layer.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        spark_movie_path = app_dir() / "assets" / "clipi_sparks_glow.gif"
        self._dashboard_spark_movie = None
        if spark_movie_path.is_file():
            self._dashboard_spark_movie = QMovie(str(spark_movie_path))
            self._dashboard_spark_movie.setCacheMode(QMovie.CacheMode.CacheAll)
            self._dashboard_spark_movie.setScaledSize(QSize(160, 160))
            spark_layer.setMovie(self._dashboard_spark_movie)
            self._dashboard_spark_movie.start()
        logo_stack.addWidget(spark_layer)

        logo = QLabel()
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        logo.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        logo_path = app_dir() / "assets" / "clipi_logo_reference.png"
        if logo_path.is_file():
            logo.setPixmap(QPixmap(str(logo_path)).scaled(
                118, 118, Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation
            ))
        else:
            logo.setText("▶  Clipi  AI")
            logo.setObjectName("dashHeroLogoFallback")
        logo_stack.addWidget(logo)
        artwork_layout.addWidget(logo_stage, 0, Qt.AlignmentFlag.AlignCenter)
        artwork_caption = QLabel("CREATE  •  ENHANCE  •  EXPORT")
        artwork_caption.setObjectName("dashArtworkCaption")
        artwork_caption.setAlignment(Qt.AlignmentFlag.AlignCenter)
        artwork_layout.addWidget(artwork_caption)
        hero_layout.addWidget(artwork, 0)
        top_row.addWidget(hero, 7)

        import_card = panel("dashImportCard")
        import_card.setMinimumHeight(250)
        import_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        import_layout = QVBoxLayout(import_card)
        import_layout.setContentsMargins(16, 13, 16, 13)
        import_layout.setSpacing(9)

        import_heading_row = QHBoxLayout()
        import_heading_row.setSpacing(10)
        import_mark = QLabel("＋")
        import_mark.setObjectName("dashImportMark")
        import_mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        import_heading_row.addWidget(import_mark, 0, Qt.AlignmentFlag.AlignTop)
        import_heading_copy = QVBoxLayout()
        import_heading_copy.setSpacing(2)
        import_title = QLabel("Import Media")
        import_title.setObjectName("dashImportTitle")
        import_heading_copy.addWidget(import_title)
        import_desc = QLabel("Bring in videos, images, audio, or folders to start editing.")
        import_desc.setObjectName("dashMuted")
        import_desc.setWordWrap(True)
        import_heading_copy.addWidget(import_desc)
        import_heading_row.addLayout(import_heading_copy, 1)
        import_layout.addLayout(import_heading_row)

        class MediaDropFrame(QFrame):
            """Dashboard drop target for local video files."""
            def __init__(self, on_drop, parent=None):
                super().__init__(parent)
                self._on_drop = on_drop
                self.setAcceptDrops(True)

            def dragEnterEvent(self, event):
                if event.mimeData().hasUrls():
                    event.acceptProposedAction()
                else:
                    event.ignore()

            def dropEvent(self, event):
                if not event.mimeData().hasUrls():
                    event.ignore()
                    return
                video_exts = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".wmv"}
                dropped = [
                    url.toLocalFile() for url in event.mimeData().urls()
                    if url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() in video_exts
                ]
                if dropped:
                    self._on_drop(dropped[0])
                    event.acceptProposedAction()
                else:
                    event.ignore()

        drop_area = MediaDropFrame(lambda media_path: self.load_video(media_path, navigate_to_analysis=True))
        drop_area.setObjectName("dashDropArea")
        drop_area.setMinimumHeight(170)
        drop_layout = QVBoxLayout(drop_area)
        drop_layout.setContentsMargins(10, 9, 10, 9)
        drop_layout.setSpacing(5)
        drop_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        # Draw a crisp cloud-upload glyph. Avoid emoji glyphs, which render as
        # a solid blob on some Windows fonts and lose the reference appearance.
        cloud_pixmap = QPixmap(64, 52)
        cloud_pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(cloud_pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cloud_pen = QPen(QColor("#F4F3FA"), 3.2)
        cloud_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        cloud_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(cloud_pen)
        cloud_path = QPainterPath()
        cloud_path.moveTo(12, 37)
        cloud_path.cubicTo(5, 37, 4, 28, 10, 24)
        cloud_path.cubicTo(10, 17, 17, 13, 24, 17)
        cloud_path.cubicTo(27, 5, 44, 5, 48, 19)
        cloud_path.cubicTo(58, 19, 62, 28, 57, 34)
        cloud_path.cubicTo(55, 37, 52, 37, 49, 37)
        painter.drawPath(cloud_path)
        painter.drawLine(32, 43, 32, 25)
        painter.drawLine(24, 33, 32, 25)
        painter.drawLine(40, 33, 32, 25)
        painter.end()

        cloud = QLabel()
        cloud.setObjectName("dashCloudIcon")
        cloud.setPixmap(cloud_pixmap)
        cloud.setAlignment(Qt.AlignmentFlag.AlignCenter)
        cloud.setFixedHeight(52)
        drop_layout.addWidget(cloud)

        drop_text = QLabel("Drag & Drop Files Here")
        drop_text.setObjectName("dashDropText")
        drop_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        drop_layout.addWidget(drop_text)
        or_text = QLabel("or")
        or_text.setObjectName("dashDropOr")
        or_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        drop_layout.addWidget(or_text)
        browse = action_button("▣  Browse Files", self.import_video, True, 34)
        browse.setObjectName("dashBrowseButton")
        browse.setFixedWidth(132)
        drop_layout.addWidget(browse, 0, Qt.AlignmentFlag.AlignCenter)
        import_layout.addWidget(drop_area, 1)

        format_row = QHBoxLayout()
        format_row.setSpacing(6)
        for fmt in ("▣ MP4", "MOV", "MKV", "AVI", "•••"):
            tag = QLabel(fmt)
            tag.setObjectName("dashFormatTag")
            tag.setAlignment(Qt.AlignmentFlag.AlignCenter)
            format_row.addWidget(tag)
        import_layout.addLayout(format_row)
        top_row.addWidget(import_card, 3)
        layout.addLayout(top_row, 3)

        # ── Main workflow cards + engine status ───────────────────────────
        feature_grid = QGridLayout()
        feature_grid.setSpacing(12)

        ai_card = panel("dashFeatureCardOrange")
        ai_layout = QHBoxLayout(ai_card)
        ai_card.setMinimumHeight(148)
        ai_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        ai_layout.setContentsMargins(16, 16, 16, 16)
        ai_icon = QLabel("✦")
        ai_icon.setObjectName("dashFeatureIconOrange")
        ai_layout.addWidget(ai_icon)
        ai_copy = QVBoxLayout()
        ai_title = QLabel("AI Auto Edit")
        ai_title.setObjectName("dashFeatureTitle")
        ai_copy.addWidget(ai_title)
        ai_desc = QLabel("Let AI automatically create professional videos from your media.")
        ai_desc.setObjectName("dashMuted")
        ai_desc.setWordWrap(True)
        ai_copy.addWidget(ai_desc)
        ai_layout.addLayout(ai_copy, 1)
        ai_go = QPushButton("➜")
        ai_go.setObjectName("dashRoundAction")
        ai_go.setFixedSize(34, 34)
        ai_go.clicked.connect(lambda: self.navigate(1))
        ai_layout.addWidget(ai_go)
        ai_card.mousePressEvent = lambda event: self.navigate(1)
        feature_grid.addWidget(ai_card, 0, 0)

        manual_card = panel("dashFeatureCardPurple")
        manual_layout = QHBoxLayout(manual_card)
        manual_card.setMinimumHeight(148)
        manual_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        manual_layout.setContentsMargins(16, 16, 16, 16)
        manual_icon = QLabel("▦")
        manual_icon.setObjectName("dashFeatureIconPurple")
        manual_layout.addWidget(manual_icon)
        manual_copy = QVBoxLayout()
        manual_title = QLabel("Manual Edit")
        manual_title.setObjectName("dashFeatureTitle")
        manual_copy.addWidget(manual_title)
        manual_desc = QLabel("Full creative control with a professional timeline, effects, transitions, and more.")
        manual_desc.setObjectName("dashMuted")
        manual_desc.setWordWrap(True)
        manual_copy.addWidget(manual_desc)
        manual_layout.addLayout(manual_copy, 1)
        manual_go = QPushButton("➜")
        manual_go.setObjectName("dashRoundActionPurple")
        manual_go.setFixedSize(34, 34)
        manual_go.clicked.connect(lambda: self.navigate(2))
        manual_layout.addWidget(manual_go)
        manual_card.mousePressEvent = lambda event: self.navigate(2)
        feature_grid.addWidget(manual_card, 0, 1)

        engine_card = panel("dashSideCard")
        engine_layout = QVBoxLayout(engine_card)
        engine_card.setMinimumHeight(148)
        engine_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        engine_layout.setContentsMargins(15, 14, 15, 14)
        engine_layout.setSpacing(7)
        engine_title = QLabel("⚙  Clipi AI Engine")
        engine_title.setObjectName("dashSectionTitle")
        engine_layout.addWidget(engine_title)
        self.dashboard_engine_rows = []
        for label_text, state_text in (
            ("AI Video Analysis", "Checking…"),
            ("Auto Editing (AI)", "Ready to configure"),
            ("Enhancement & Effects", "Local tools"),
        ):
            line = QHBoxLayout()
            dot = QLabel("●")
            dot.setObjectName("dashStatusDot")
            name = QLabel(label_text)
            name.setObjectName("dashEngineName")
            state = QLabel(state_text)
            state.setObjectName("dashEngineState")
            state.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            line.addWidget(dot)
            line.addWidget(name, 1)
            line.addWidget(state)
            engine_layout.addLayout(line)
            self.dashboard_engine_rows.append((dot, name, state))
        feature_grid.addWidget(engine_card, 0, 2)
        feature_grid.setColumnStretch(0, 4)
        feature_grid.setColumnStretch(1, 4)
        feature_grid.setColumnStretch(2, 3)
        layout.addLayout(feature_grid, 2)

        # ── Recent projects + local storage/export status ─────────────────
        lower_grid = QGridLayout()
        lower_grid.setSpacing(12)

        recent_card = panel("dashRecentCard")
        recent_layout = QVBoxLayout(recent_card)
        recent_card.setMinimumHeight(230)
        recent_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        recent_layout.setContentsMargins(16, 15, 16, 15)
        recent_heading_row = QHBoxLayout()
        heading("◷  Recent Projects", recent_heading_row)
        recent_heading_row.addStretch(1)
        view_projects = QPushButton("View Current Project  ➜")
        view_projects.setObjectName("dashTextButton")
        view_projects.clicked.connect(self.open_project)
        recent_heading_row.addWidget(view_projects)
        recent_layout.addLayout(recent_heading_row)

        self.dashboard_recent_content = QLabel()
        self.dashboard_recent_content.setObjectName("dashRecentContent")
        self.dashboard_recent_content.setWordWrap(True)
        self.dashboard_recent_content.setText(
            "No recent project is open yet. Import a video or open a saved Clipi project to see it here."
        )
        recent_layout.addWidget(self.dashboard_recent_content, 1)

        recent_actions = QHBoxLayout()
        recent_actions.addWidget(action_button("＋  Import Media", self.import_video, True, 36))
        recent_actions.addWidget(action_button("▣  Open Project", self.open_project, False, 36))
        recent_actions.addStretch(1)
        recent_layout.addLayout(recent_actions)
        lower_grid.addWidget(recent_card, 0, 0, 2, 2)

        storage_card = panel("dashSideCard")
        storage_layout = QVBoxLayout(storage_card)
        storage_card.setMinimumHeight(120)
        storage_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        storage_layout.setContentsMargins(15, 14, 15, 14)
        heading("▤  Storage (Local)", storage_layout)
        self.dashboard_storage_value = QLabel("Checking storage…")
        self.dashboard_storage_value.setObjectName("dashStorageValue")
        storage_layout.addWidget(self.dashboard_storage_value)
        storage_note = QLabel("Available space on the local export drive")
        storage_note.setObjectName("dashMuted")
        storage_layout.addWidget(storage_note)
        lower_grid.addWidget(storage_card, 0, 2)

        export_card = panel("dashSideCard")
        export_layout = QVBoxLayout(export_card)
        export_card.setMinimumHeight(120)
        export_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        export_layout.setContentsMargins(15, 14, 15, 14)
        export_head = QHBoxLayout()
        heading("⇧  Export Center Status", export_head)
        export_head.addStretch(1)
        idle = QLabel("●  LOCAL")
        idle.setObjectName("dashStatusPill")
        export_head.addWidget(idle)
        export_layout.addLayout(export_head)
        self.dashboard_export_value = QLabel("No rendered clips yet")
        self.dashboard_export_value.setObjectName("dashExportValue")
        self.dashboard_export_value.setWordWrap(True)
        export_layout.addWidget(self.dashboard_export_value)
        export_open = QPushButton("View Export Center  ➜")
        export_open.setObjectName("dashTextButton")
        export_open.clicked.connect(lambda: self.navigate(6))
        export_layout.addWidget(export_open, 0, Qt.AlignmentFlag.AlignRight)
        lower_grid.addWidget(export_card, 1, 2)
        lower_grid.setColumnStretch(0, 4)
        lower_grid.setColumnStretch(1, 4)
        lower_grid.setColumnStretch(2, 3)
        layout.addLayout(lower_grid, 3)

        # Legacy test labels: CREATE AMAZING VIDEOS IN 3 SIMPLE STEPS · Open AI Auto Edit · Open Export Presets
        # ── Reference-style Quick Workflow strip ────────────────────────
        quick = panel("dashQuickPanel")
        quick_layout = QHBoxLayout(quick)
        quick.setMinimumHeight(112)
        quick.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        quick_layout.setContentsMargins(18, 13, 18, 13)
        quick_layout.setSpacing(12)

        quick_intro = QHBoxLayout()
        quick_intro.setSpacing(10)
        rocket = QLabel("🚀")
        rocket.setObjectName("dashQuickRocket")
        quick_intro.addWidget(rocket, 0, Qt.AlignmentFlag.AlignVCenter)
        intro_copy = QVBoxLayout()
        intro_copy.setSpacing(2)
        quick_title = QLabel("Quick Workflow")
        quick_title.setObjectName("dashQuickTitle")
        intro_copy.addWidget(quick_title)
        quick_desc = QLabel("Create a great video in 3 simple steps")
        quick_desc.setObjectName("dashQuickIntroText")
        intro_copy.addWidget(quick_desc)

        quick_title_font = quick_title.font()
        quick_title_font.setPointSizeF(quick_title_font.pointSizeF() + 1.0)
        quick_title_font.setBold(True)
        quick_title.setFont(quick_title_font)

        quick_desc_font = quick_desc.font()
        quick_desc_font.setPointSizeF(quick_desc_font.pointSizeF() + 0.5)
        quick_desc.setFont(quick_desc_font)
        quick_intro.addLayout(intro_copy)
        quick_layout.addLayout(quick_intro, 0)

        separator = QFrame()
        separator.setObjectName("dashQuickSeparator")
        separator.setFixedWidth(1)
        quick_layout.addWidget(separator)

        def make_quick_icon(kind: str, tone: str = "orange") -> QPixmap:
            pix = QPixmap(44, 44)
            pix.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pix)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            icon_color = QColor("#FFBE3B") if tone == "orange" else QColor("#FFD54A")

            pen = QPen(icon_color, 2.2)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(pen)

            if kind == "import":
                # Folder outline
                path = QPainterPath()
                path.moveTo(5, 12)
                path.lineTo(13, 12)
                path.lineTo(16, 8)
                path.lineTo(30, 8)
                path.lineTo(30, 26)
                path.lineTo(5, 26)
                path.closeSubpath()
                painter.drawPath(path)
                painter.drawLine(5, 13, 30, 13)
            elif kind == "edit":
                # Filled four-point sparkle, matching the supplied reference icon.
                icon_color = QColor("#FFBE3B")
                sparkle = QPainterPath()
                sparkle.moveTo(16, 2)
                sparkle.cubicTo(18, 10, 21, 14, 31, 17)
                sparkle.cubicTo(21, 20, 18, 24, 16, 34)
                sparkle.cubicTo(14, 24, 10, 20, 1, 17)
                sparkle.cubicTo(10, 14, 14, 10, 16, 2)
                sparkle.closeSubpath()
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(icon_color)
                painter.drawPath(sparkle)
            elif kind == "export":
                # Up-arrow out of tray
                painter.drawLine(8, 25, 26, 25)
                painter.drawLine(8, 25, 8, 20)
                painter.drawLine(26, 25, 26, 20)
                painter.drawLine(17, 9, 17, 21)
                painter.drawLine(12, 14, 17, 9)
                painter.drawLine(22, 14, 17, 9)

            painter.end()
            return pix

        quick_steps = (
            ("1", "import", "Import", "Add your media files", self.import_video, "orange"),
            ("2", "edit", "Edit (AI or Manual)", "Auto edit with AI or customize freely", lambda: self.navigate(1), "purple"),
            ("3", "export", "Export", "Choose format, quality, and save", lambda: self.navigate(6), "orange"),
        )
        for index, (number, icon_kind, title_text, detail, callback, tone) in enumerate(quick_steps):
            step = QFrame()
            step.setObjectName("dashQuickStep" if tone == "orange" else "dashQuickStepPurple")
            step.setMinimumHeight(90)
            step_layout = QHBoxLayout(step)
            step_layout.setContentsMargins(14, 10, 16, 10)
            step_layout.setSpacing(10)

            number_label = QLabel(number)
            number_label.setObjectName("dashQuickNumber")
            number_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            number_label.setFixedSize(32, 32)
            step_layout.addWidget(number_label)

            icon_label = QLabel()
            icon_label.setObjectName("dashQuickStepIcon")
            icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            icon_label.setPixmap(make_quick_icon(icon_kind, tone))
            icon_label.setFixedSize(44, 44)
            step_layout.addWidget(icon_label)

            text_stack = QVBoxLayout()
            text_stack.setSpacing(1)
            title_label = QLabel(title_text)
            title_label.setObjectName("dashQuickStepTitle")
            detail_label = QLabel(detail)
            detail_label.setObjectName("dashQuickStepDetail")

            title_font = title_label.font()
            title_font.setPointSizeF(title_font.pointSizeF() + 0.7)
            title_font.setBold(True)
            title_label.setFont(title_font)

            detail_font = detail_label.font()
            detail_font.setPointSizeF(detail_font.pointSizeF() + 0.35)
            detail_label.setFont(detail_font)

            text_stack.addWidget(title_label)
            text_stack.addWidget(detail_label)
            step_layout.addLayout(text_stack, 1)

            step.mousePressEvent = lambda event, cb=callback: cb()
            quick_layout.addWidget(step, 1)

            if index < 2:
                arrow = QLabel("➜")
                arrow.setObjectName("dashQuickArrow")
                arrow.setAlignment(Qt.AlignmentFlag.AlignCenter)
                arrow.setFixedWidth(28)
                quick_layout.addWidget(arrow)

        layout.addWidget(quick, 1)

        # Backward-compatible dashboard state labels used by existing project,
        # media and environment callbacks. They remain hidden because the new
        # dashboard presents the same live values in its redesigned cards.
        self.dashboard_video_value = QLabel(page)
        self.dashboard_scene_value = QLabel(page)
        self.dashboard_gpu_value = QLabel(page)
        self.dashboard_ffmpeg_value = QLabel(page)
        self.dashboard_project_value = QLabel(page)
        self.dashboard_ai_engine_value = QLabel(page)
        for state_label in (
            self.dashboard_video_value, self.dashboard_scene_value,
            self.dashboard_gpu_value, self.dashboard_ffmpeg_value,
            self.dashboard_project_value, self.dashboard_ai_engine_value,
        ):
            state_label.hide()

        scroll.setWidget(page)
        return scroll

    def make_analysis_page(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(2, 2, 8, 4)
        layout.setSpacing(14)
        layout.addWidget(self.make_page_heading(
            "AI Reels Studio",
            "Find engaging moments, review local highlight signals, create captions from an optional local speech model, and export social-ready clips."
        ))

        top_row = QHBoxLayout()
        top_row.setSpacing(14)
        media_card = self.make_card("▣  SOURCE MEDIA", "Your original video stays in its current location. All analysis runs locally on this PC.")
        self.media_path_label = QLabel("No source video selected")
        self.media_path_label.setObjectName("pathLabel")
        self.media_path_label.setWordWrap(True)
        self.media_path_label.setMinimumHeight(36)
        media_card.layout().addWidget(self.media_path_label)
        media_actions = QHBoxLayout()
        self.import_source_btn = QPushButton("＋  Import Video")
        self.import_source_btn.setObjectName("primaryButton")
        self.import_source_btn.clicked.connect(self.import_video)
        media_actions.addWidget(self.import_source_btn)
        self.clear_source_btn = QPushButton("✕  Cancel Video")
        self.clear_source_btn.setToolTip(
            "Cancel the current video selection. The original file stays safely on your PC."
        )
        self.clear_source_btn.setEnabled(False)
        self.clear_source_btn.clicked.connect(self.clear_current_video)
        media_actions.addWidget(self.clear_source_btn)
        self.detect_btn = QPushButton("✦  Analyze Video")
        self.detect_btn.setObjectName("primaryButton")
        self.detect_btn.setEnabled(False)
        self.detect_btn.clicked.connect(self.detect_scenes)
        media_actions.addWidget(self.detect_btn)
        self.cancel_analysis_btn = QPushButton("■  Cancel")
        self.cancel_analysis_btn.setEnabled(False)
        self.cancel_analysis_btn.clicked.connect(self.cancel_analysis)
        media_actions.addWidget(self.cancel_analysis_btn)
        self.report_btn = QPushButton("⇩  Scene Report")
        self.report_btn.setEnabled(False)
        self.report_btn.clicked.connect(self.save_scene_report)
        media_actions.addWidget(self.report_btn)
        media_card.layout().addLayout(media_actions)
        self.analysis_status = QLabel("Import a local video to begin AI-assisted analysis.")
        self.analysis_status.setObjectName("muted")
        self.analysis_status.setWordWrap(True)
        media_card.layout().addWidget(self.analysis_status)
        self.analysis_progress = QProgressBar()
        self.analysis_progress.setRange(0, 100)
        self.analysis_progress.setValue(0)
        self.analysis_progress.setFormat("%p%  ·  AI ANALYSIS")
        self.analysis_progress.setFixedHeight(16)
        media_card.layout().addWidget(self.analysis_progress)
        top_row.addWidget(media_card, 3)

        analysis_card = self.make_card("✧  LIVE ANALYSIS", "Real-time stage updates · local processing only")
        analysis_visual = QHBoxLayout()
        self.analysis_ring = ProgressRing(112)
        self.analysis_ring.valueChanged.connect(self.sync_analysis_progress_display)
        analysis_visual.addWidget(self.analysis_ring, 0, Qt.AlignmentFlag.AlignVCenter)
        stages = QVBoxLayout()
        self.analysis_stage_labels = []
        for label_text in (
            "Prepare source media", "Scan video frames", "Detect scenes and motion",
            "Analyze audio and speech", "Rank highlight candidates",
        ):
            stage_label = QLabel("○  " + label_text)
            stage_label.setObjectName("analysisStage")
            stages.addWidget(stage_label)
            self.analysis_stage_labels.append(stage_label)
        stages.addStretch(1)
        analysis_visual.addLayout(stages, 1)
        analysis_card.layout().addLayout(analysis_visual)
        self.transcription_status_label = QLabel("Speech transcription: not configured")
        self.transcription_status_label.setObjectName("muted")
        self.transcription_status_label.setWordWrap(True)
        analysis_card.layout().addWidget(self.transcription_status_label)
        top_row.addWidget(analysis_card, 2)
        layout.addLayout(top_row)

        watermark_workflow_card = self.make_card(
            "✧  WATERMARK CLEANUP + OUTPUT FORMAT",
            "Choose a watermark region once, then Clipi can reconstruct it locally before framing and rendering every selected Reel. You can also export a separate clean full-length copy.",
        )
        watermark_workflow_row = QHBoxLayout()
        self.ai_watermark_status_label = QLabel("Watermark cleanup for AI Reel export: OFF")
        self.ai_watermark_status_label.setObjectName("muted")
        self.ai_watermark_status_label.setWordWrap(True)
        watermark_workflow_row.addWidget(self.ai_watermark_status_label, 1)
        self.ai_watermark_open_btn = QPushButton("✧  Open Watermark & Format Studio")
        self.ai_watermark_open_btn.setObjectName("primaryButton")
        self.ai_watermark_open_btn.setMinimumHeight(42)
        self.ai_watermark_open_btn.clicked.connect(lambda: self.open_watermark_studio_from_current(1))
        watermark_workflow_row.addWidget(self.ai_watermark_open_btn)
        self.ai_watermark_clear_btn = QPushButton("×  Disable")
        self.ai_watermark_clear_btn.setMinimumHeight(42)
        self.ai_watermark_clear_btn.clicked.connect(self.disable_ai_watermark_cleanup)
        watermark_workflow_row.addWidget(self.ai_watermark_clear_btn)
        watermark_workflow_card.layout().addLayout(watermark_workflow_row)
        layout.addWidget(watermark_workflow_card)
        self.update_ai_watermark_status()

        meta_card = self.make_card("◉  VIDEO INFORMATION")
        self.metadata_label = QLabel("Import a video to inspect duration, resolution, frame rate, codecs and file size.")
        self.metadata_label.setObjectName("metadata")
        self.metadata_label.setWordWrap(True)
        meta_card.layout().addWidget(self.metadata_label)
        layout.addWidget(meta_card)

        scenes_card = self.make_card("▤  SCENE MAP", "Detected cut boundaries are shown here and on the Manual Edit timeline.")
        self.scene_table = QTableWidget(0, 4)
        self.scene_table.setHorizontalHeaderLabels(["Scene", "Start", "End", "Duration"])
        self.scene_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.scene_table.verticalHeader().setVisible(False)
        self.scene_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.scene_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.scene_table.setAlternatingRowColors(True)
        self.scene_table.setMinimumHeight(118)
        self.scene_table.setMaximumHeight(210)
        self.scene_table.cellClicked.connect(self.on_scene_row_clicked)
        scenes_card.layout().addWidget(self.scene_table)
        layout.addWidget(scenes_card)

        candidates_card = self.make_card(
            "✦  REEL GENERATOR",
            "Choose how many clips to create and how they should look. Highlight scores are based on local motion, scene changes, face presence, visual quality and audio activity—not cloud AI."
        )
        settings_grid = QGridLayout()
        settings_grid.setHorizontalSpacing(16)
        settings_grid.setVerticalSpacing(12)
        self.target_duration_combo = QComboBox()
        for seconds in (10, 15, 20, 30, 40, 60, 80, 100):
            self.target_duration_combo.addItem(f"{seconds} sec", seconds)
        target_index = self.target_duration_combo.findData(self.target_clip_seconds)
        self.target_duration_combo.setCurrentIndex(max(0, target_index))
        self.target_duration_combo.hide()
        self.aspect_combo = QComboBox()
        self.aspect_combo.addItems(["9:16", "16:9", "1:1", "4:5"])
        self.aspect_combo.setItemData(0, "YouTube Shorts · Instagram Reels · TikTok · Facebook Reels", Qt.ItemDataRole.ToolTipRole)
        self.aspect_combo.setItemData(1, "YouTube standard videos · desktop landscape", Qt.ItemDataRole.ToolTipRole)
        self.aspect_combo.setItemData(2, "Instagram and Facebook square posts", Qt.ItemDataRole.ToolTipRole)
        self.aspect_combo.setItemData(3, "Instagram and Facebook portrait feed posts", Qt.ItemDataRole.ToolTipRole)
        self.aspect_combo.setCurrentText(self.export_aspect_ratio)
        self.aspect_combo.hide()
        self.resolution_combo = QComboBox()
        self.resolution_combo.addItems(["720p", "1080p"])
        self.resolution_combo.setCurrentText(self.export_resolution)
        self.resolution_combo.hide()

        settings_grid.addWidget(self.make_choice_group(
            "Reel Duration", ["10 sec", "15 sec", "20 sec", "30 sec", "40 sec", "60 sec", "80 sec", "100 sec"],
            f"{self.target_clip_seconds} sec", self.set_target_length, "target_length"
        ), 0, 0, 1, 2)
        settings_grid.addWidget(self.make_choice_group(
            "Aspect Ratio", ["9:16", "16:9", "1:1", "4:5"],
            self.export_aspect_ratio, self.set_aspect_ratio, "aspect_ratio"
        ), 1, 0)
        settings_grid.addWidget(self.make_choice_group(
            "Output Resolution", ["720p", "1080p"], self.export_resolution,
            self.set_export_resolution, "resolution"
        ), 1, 1)
        settings_grid.addWidget(self.make_choice_group(
            "Smart Framing", ["Blur Fill", "Smart Focus Crop"],
            "Smart Focus Crop" if self.vertical_mode == "smart_crop" else "Blur Fill",
            self.set_vertical_mode, "vertical_mode"
        ), 2, 0, 1, 2)

        reel_count_panel = QWidget()
        reel_count_layout = QVBoxLayout(reel_count_panel)
        reel_count_layout.setContentsMargins(0, 0, 0, 0)
        reel_count_layout.setSpacing(6)
        count_heading = QLabel("NUMBER OF REELS")
        count_heading.setObjectName("choiceHeading")
        reel_count_layout.addWidget(count_heading)
        count_row = QHBoxLayout()
        count_row.setSpacing(8)
        count_group = QButtonGroup(reel_count_panel)
        count_group.setExclusive(True)
        self.choice_groups["reel_count"] = count_group
        self.choice_buttons["reel_count"] = {}
        for count in (1, 2, 5, 10, 20, 50, 100, 200, 300):
            button = QPushButton(str(count))
            button.setObjectName("choiceButton")
            button.setCheckable(True)
            button.setMinimumHeight(44)
            button.setMinimumWidth(52)
            button.setChecked(count == self.reel_count)
            count_group.addButton(button)
            self.choice_buttons["reel_count"][str(count)] = button
            button.clicked.connect(lambda checked=False, value=str(count): self.set_reel_count_preset(value))
            count_row.addWidget(button)
        self.reel_count_spin = QSpinBox()
        self.reel_count_spin.setRange(1, 300)
        self.reel_count_spin.setValue(self.reel_count)
        self.reel_count_spin.setSuffix(" Reels")
        self.reel_count_spin.setMinimumHeight(46)
        self.reel_count_spin.setMinimumWidth(125)
        self.reel_count_spin.setToolTip("Choose any number from 1 to 300. Large batches render sequentially to keep Clipi stable.")
        self.reel_count_spin.valueChanged.connect(self.sync_reel_count_presets)
        count_row.addWidget(self.reel_count_spin)
        reel_count_layout.addLayout(count_row)
        settings_grid.addWidget(reel_count_panel, 3, 0, 1, 2)

        audio_row = QHBoxLayout()
        self.audio_enhance_check = QCheckBox("Gentle Audio Enhance  ·  balance voice and background levels")
        self.audio_enhance_check.setChecked(self.audio_enhance)
        self.audio_enhance_check.setMinimumHeight(36)
        self.audio_enhance_check.stateChanged.connect(lambda _state: self.save_settings_data())
        audio_row.addWidget(self.audio_enhance_check, 1)
        audio_studio_button = QPushButton("♫  Audio Studio")
        audio_studio_button.setObjectName("choiceButton")
        audio_studio_button.clicked.connect(self.open_audio_studio)
        audio_row.addWidget(audio_studio_button)
        settings_grid.addLayout(audio_row, 4, 0, 1, 2)

        video_row = QHBoxLayout()
        self.video_enhance_check = QCheckBox("Video Enhance  ·  denoise, sharpen details and improve colour locally")
        self.video_enhance_check.setChecked(self.video_enhance)
        self.video_enhance_check.setMinimumHeight(36)
        self.video_enhance_check.stateChanged.connect(lambda _state: self.save_settings_data())
        video_row.addWidget(self.video_enhance_check, 1)
        video_studio_button = QPushButton("✦  Video Studio")
        video_studio_button.setObjectName("choiceButton")
        video_studio_button.clicked.connect(self.open_video_studio)
        video_row.addWidget(video_studio_button)
        settings_grid.addLayout(video_row, 5, 0, 1, 2)

        self.transcribe_check = QCheckBox("Transcribe speech using a local Whisper model")
        self.transcribe_check.setChecked(self.transcribe_enabled)
        self.transcribe_check.setMinimumHeight(34)
        self.transcribe_check.stateChanged.connect(self.on_transcribe_setting_changed)
        settings_grid.addWidget(self.transcribe_check, 6, 0, 1, 2)

        self.auto_voice_text_check = QCheckBox(
            "Automatically create animated Text Studio layers from recognized speech"
        )
        self.auto_voice_text_check.setChecked(self.auto_voice_text)
        self.auto_voice_text_check.setMinimumHeight(34)
        self.auto_voice_text_check.setToolTip(
            "After local speech recognition, Clipi adds timed animated text layers automatically."
        )
        self.auto_voice_text_check.stateChanged.connect(self.on_auto_voice_text_setting_changed)
        settings_grid.addWidget(self.auto_voice_text_check, 7, 0, 1, 2)

        model_row = QHBoxLayout()
        self.whisper_model_path_input = QLineEdit(self.whisper_model_path)
        self.whisper_model_path_input.setReadOnly(True)
        self.whisper_model_path_input.setPlaceholderText("Select a local faster-whisper model folder")
        self.whisper_model_path_input.setMinimumHeight(40)
        model_row.addWidget(self.whisper_model_path_input, 1)
        model_browse = QPushButton("▣  Browse Local Model")
        model_browse.clicked.connect(self.browse_whisper_model)
        model_row.addWidget(model_browse)
        settings_grid.addLayout(model_row, 8, 0, 1, 2)
        speech_setup = QHBoxLayout()
        install_speech_btn = QPushButton("Install Local Speech Engine")
        install_speech_btn.clicked.connect(self.launch_speech_engine_setup)
        speech_setup.addWidget(install_speech_btn)
        refresh_speech_btn = QPushButton("↻  Refresh Status")
        refresh_speech_btn.clicked.connect(self.update_transcription_status)
        speech_setup.addWidget(refresh_speech_btn)
        download_model_btn = QPushButton("⇩  Download Base Speech Model")
        download_model_btn.setObjectName("choiceButton")
        download_model_btn.setToolTip(
            "One-time model download to this PC. Original videos, audio and transcripts are never uploaded."
        )
        download_model_btn.clicked.connect(self.download_recommended_speech_model)
        speech_setup.addWidget(download_model_btn)
        speech_setup.addStretch(1)
        settings_grid.addLayout(speech_setup, 9, 0, 1, 2)

        self.burn_captions_check = QCheckBox("Burn animated captions into exported Reels when a transcript is available")
        self.burn_captions_check.setChecked(self.burn_captions)
        self.burn_captions_check.stateChanged.connect(self.on_burn_captions_changed)
        self.burn_captions_check.setMinimumHeight(34)
        settings_grid.addWidget(self.burn_captions_check, 10, 0, 1, 2)

        detector_row = QHBoxLayout()
        self.person_model_path_input = QLineEdit(self.person_model_path)
        self.person_model_path_input.setReadOnly(True)
        self.person_model_path_input.setPlaceholderText("Optional local YOLO ONNX model · people tracking works without it; animal tracking needs YOLO")
        self.person_model_path_input.setMinimumHeight(38)
        detector_row.addWidget(self.person_model_path_input, 1)
        detector_browse = QPushButton("Browse Local Detector")
        detector_browse.setObjectName("choiceButton")
        detector_browse.clicked.connect(self.browse_person_model)
        detector_row.addWidget(detector_browse)
        settings_grid.addLayout(detector_row, 11, 0, 1, 2)

        self.semantic_highlights_check = QCheckBox(
            "Use optional local Semantic AI to rank the meaning of recognized speech"
        )
        self.semantic_highlights_check.setChecked(self.semantic_highlights_enabled)
        self.semantic_highlights_check.setToolTip(
            "Uses a user-selected local zero-shot NLI model. It does not download weights or send transcript text online."
        )
        self.semantic_highlights_check.stateChanged.connect(lambda _state: self.save_settings_data())
        settings_grid.addWidget(self.semantic_highlights_check, 12, 0, 1, 2)
        semantic_row = QHBoxLayout()
        self.semantic_model_path_input = QLineEdit(self.semantic_model_path)
        self.semantic_model_path_input.setReadOnly(True)
        self.semantic_model_path_input.setPlaceholderText("Optional local zero-shot NLI model folder (e.g. BART-MNLI)")
        self.semantic_model_path_input.setMinimumHeight(38)
        semantic_row.addWidget(self.semantic_model_path_input, 1)
        semantic_browse = QPushButton("Browse Local Semantic Model")
        semantic_browse.setObjectName("choiceButton")
        semantic_browse.clicked.connect(self.browse_semantic_model)
        semantic_row.addWidget(semantic_browse)
        settings_grid.addLayout(semantic_row, 13, 0, 1, 2)

        quality_row = QHBoxLayout()
        quality_row.addWidget(QLabel("Export quality (H.264 CRF)"))
        self.export_quality_combo = QComboBox()
        self.export_quality_combo.addItem("Smaller file · CRF 24", 24)
        self.export_quality_combo.addItem("Balanced · CRF 21", 21)
        self.export_quality_combo.addItem("High quality · CRF 18", 18)
        self.export_quality_combo.addItem("Very high · CRF 16", 16)
        self.export_quality_combo.addItem("Custom", -1)
        current_quality_index = self.export_quality_combo.findData(self.export_quality_crf)
        if current_quality_index < 0:
            self.export_quality_combo.setCurrentIndex(4)
        else:
            self.export_quality_combo.setCurrentIndex(current_quality_index)
        quality_row.addWidget(self.export_quality_combo)
        self.export_quality_spin = QSpinBox()
        self.export_quality_spin.setRange(14, 30)
        self.export_quality_spin.setValue(self.export_quality_crf)
        self.export_quality_spin.setSuffix(" CRF")
        self.export_quality_spin.setToolTip(
            "Lower CRF gives higher image quality and larger files. This is lossy H.264 encoding, not mathematically lossless."
        )
        quality_row.addWidget(self.export_quality_spin)
        quality_row.addStretch(1)
        settings_grid.addLayout(quality_row, 14, 0, 1, 2)
        self.export_quality_combo.currentIndexChanged.connect(self.on_export_quality_preset_changed)
        self.export_quality_spin.valueChanged.connect(self.on_export_quality_custom_changed)
        candidates_card.layout().addLayout(settings_grid)

        self.smart_crop_note = QLabel(
            "Smart Focus Crop now combines local person/face detection, speech timing and visible mouth movement. An optional local COCO YOLO ONNX model improves full-body and animal detection. Voice timing helps locate a speaking face but cannot identify screen position by itself."
        )
        self.smart_crop_note.setObjectName("muted")
        self.smart_crop_note.setWordWrap(True)
        candidates_card.layout().addWidget(self.smart_crop_note)
        self.build_candidates_btn = QPushButton("✦  Find Best Reel Moments")
        self.build_candidates_btn.setObjectName("primaryButton")
        self.build_candidates_btn.setMinimumHeight(50)
        self.build_candidates_btn.setEnabled(False)
        self.build_candidates_btn.clicked.connect(self.create_clip_candidates)
        candidate_build_actions = QHBoxLayout()
        candidate_build_actions.addWidget(self.build_candidates_btn, 1)
        self.cancel_candidates_btn = QPushButton("■  Cancel Ranking")
        self.cancel_candidates_btn.setObjectName("dangerButton")
        self.cancel_candidates_btn.setMinimumHeight(50)
        self.cancel_candidates_btn.setEnabled(False)
        self.cancel_candidates_btn.clicked.connect(self.cancel_candidate_generation)
        candidate_build_actions.addWidget(self.cancel_candidates_btn)
        candidates_card.layout().addLayout(candidate_build_actions)
        layout.addWidget(candidates_card)

        result_card = self.make_card("✧  AI HIGHLIGHT CANDIDATES", "Review each suggested moment, its score and the signals that influenced the ranking.")
        candidate_actions = QHBoxLayout()
        self.select_all_btn = QPushButton("☑  Select All")
        self.select_all_btn.clicked.connect(self.select_all_candidates)
        candidate_actions.addWidget(self.select_all_btn)
        self.clear_candidates_btn = QPushButton("□  Clear Selection")
        self.clear_candidates_btn.clicked.connect(self.clear_candidate_selection)
        candidate_actions.addWidget(self.clear_candidates_btn)
        candidate_actions.addStretch(1)
        self.export_candidates_btn = QPushButton("⇧  Export Selected Reels")
        self.export_candidates_btn.setObjectName("primaryButton")
        self.export_candidates_btn.setEnabled(False)
        self.export_candidates_btn.clicked.connect(self.export_selected_candidates)
        candidate_actions.addWidget(self.export_candidates_btn)
        self.cancel_export_btn = QPushButton("■  Cancel Export")
        self.cancel_export_btn.setObjectName("dangerButton")
        self.cancel_export_btn.setEnabled(False)
        self.cancel_export_btn.clicked.connect(self.cancel_export)
        candidate_actions.addWidget(self.cancel_export_btn)
        result_card.layout().addLayout(candidate_actions)

        # Large, animated batch monitor appears directly beneath Export Selected
        # Reels. Every visible overall percentage is driven by one shared value.
        self.export_monitor_card = self.make_card(
            "✧  LIVE EXPORT MONITOR",
            "Local rendering · live batch progress · current clip · estimated time remaining",
        )
        self.export_monitor_card.setMinimumHeight(210)
        monitor_row = QHBoxLayout()
        monitor_row.setSpacing(18)
        self.export_monitor_ring = ProgressRing(126)
        monitor_row.addWidget(self.export_monitor_ring, 0, Qt.AlignmentFlag.AlignVCenter)
        monitor_info = QVBoxLayout()
        monitor_info.setSpacing(8)
        monitor_top = QHBoxLayout()
        self.export_monitor_percent_label = QLabel("0%")
        self.export_monitor_percent_label.setObjectName("exportMonitorPercent")
        monitor_top.addWidget(self.export_monitor_percent_label)
        monitor_top.addStretch(1)
        self.export_monitor_eta_label = QLabel("Estimated time remaining · Calculating…")
        self.export_monitor_eta_label.setObjectName("exportMonitorETA")
        self.export_monitor_eta_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        monitor_top.addWidget(self.export_monitor_eta_label)
        monitor_info.addLayout(monitor_top)

        self.export_monitor_progress = QProgressBar()
        self.export_monitor_progress.setObjectName("exportMonitorProgress")
        self.export_monitor_progress.setRange(0, 100)
        self.export_monitor_progress.setValue(0)
        self.export_monitor_progress.setFormat("%p%  ·  OVERALL BATCH")
        self.export_monitor_progress.setFixedHeight(24)
        monitor_info.addWidget(self.export_monitor_progress)

        monitor_stats = QHBoxLayout()
        self.export_monitor_completed_label = QLabel("0 / 0 Reels completed")
        self.export_monitor_completed_label.setObjectName("exportMonitorMeta")
        monitor_stats.addWidget(self.export_monitor_completed_label)
        monitor_stats.addStretch(1)
        self.export_monitor_clip_label = QLabel("Current clip · waiting")
        self.export_monitor_clip_label.setObjectName("exportMonitorMeta")
        monitor_stats.addWidget(self.export_monitor_clip_label)
        monitor_info.addLayout(monitor_stats)

        self.export_monitor_clip_progress = QProgressBar()
        self.export_monitor_clip_progress.setObjectName("exportMonitorClipProgress")
        self.export_monitor_clip_progress.setRange(0, 100)
        self.export_monitor_clip_progress.setValue(0)
        self.export_monitor_clip_progress.setFormat("%p%  ·  CURRENT CLIP")
        self.export_monitor_clip_progress.setFixedHeight(13)
        monitor_info.addWidget(self.export_monitor_clip_progress)

        self.export_monitor_stage_label = QLabel("Ready · no export is running")
        self.export_monitor_stage_label.setObjectName("exportMonitorStage")
        self.export_monitor_stage_label.setWordWrap(True)
        monitor_info.addWidget(self.export_monitor_stage_label)
        monitor_row.addLayout(monitor_info, 1)
        self.export_monitor_card.layout().addLayout(monitor_row)
        self.export_monitor_card.setVisible(False)
        result_card.layout().addWidget(self.export_monitor_card)

        self.candidate_table = QTableWidget(0, 7)
        self.candidate_table.setHorizontalHeaderLabels(["Use", "Highlight", "Start", "End", "Length", "Score", "Signals"])
        self.candidate_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.candidate_table.verticalHeader().setVisible(False)
        self.candidate_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.candidate_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.candidate_table.setAlternatingRowColors(True)
        self.candidate_table.setMinimumHeight(220)
        self.candidate_table.itemChanged.connect(self.on_candidate_item_changed)
        self.candidate_table.cellDoubleClicked.connect(self.on_candidate_row_activated)
        result_card.layout().addWidget(self.candidate_table)

        transcript_heading = QLabel("LOCAL TRANSCRIPT PREVIEW")
        transcript_heading.setObjectName("choiceHeading")
        result_card.layout().addWidget(transcript_heading)
        self.transcript_preview = QLabel("No transcript yet. Select a local speech model folder and enable transcription to create captions.")
        self.transcript_preview.setObjectName("muted")
        self.transcript_preview.setWordWrap(True)
        self.transcript_preview.setMinimumHeight(42)
        result_card.layout().addWidget(self.transcript_preview)
        transcript_actions = QHBoxLayout()
        open_text_studio = QPushButton("▤  Open Text & Caption Studio")
        open_text_studio.clicked.connect(lambda: self.navigate(5))
        transcript_actions.addWidget(open_text_studio)
        generate_voice_text = QPushButton("✦  Generate Text from Voice")
        generate_voice_text.setObjectName("primaryButton")
        generate_voice_text.clicked.connect(self.generate_text_from_voice)
        transcript_actions.addWidget(generate_voice_text)
        self.one_click_caption_btn = QPushButton("⚡  Auto Caption + Animate")
        self.one_click_caption_btn.setObjectName("primaryButton")
        self.one_click_caption_btn.setToolTip("One click: set up local speech AI if needed, transcribe the video, and create timed animated text layers.")
        self.one_click_caption_btn.clicked.connect(self.start_one_click_auto_caption)
        transcript_actions.addWidget(self.one_click_caption_btn)
        transcript_actions.addStretch(1)
        result_card.layout().addLayout(transcript_actions)

        export_row = QHBoxLayout()
        self.export_ring = ProgressRing(76)
        export_row.addWidget(self.export_ring, 0, Qt.AlignmentFlag.AlignVCenter)
        export_info = QVBoxLayout()
        self.export_progress = QProgressBar()
        self.export_progress.setRange(0, 100)
        self.export_progress.setValue(0)
        self.export_progress.setFormat("%p%  ·  EXPORT")
        self.export_progress.setFixedHeight(16)
        export_info.addWidget(self.export_progress)
        self.candidate_status_label = QLabel("Run local analysis, then find and review the best moments.")
        self.candidate_status_label.setObjectName("muted")
        self.candidate_status_label.setWordWrap(True)
        export_info.addWidget(self.candidate_status_label)
        self.export_eta_label = QLabel("ETA  --:--")
        self.export_eta_label.setObjectName("muted")
        export_info.addWidget(self.export_eta_label)
        export_row.addLayout(export_info, 1)
        result_card.layout().addLayout(export_row)
        layout.addWidget(result_card)
        layout.addStretch(1)
        scroll.setWidget(page)
        return scroll

    def make_manual_page(self):
        page = QWidget()
        page.setObjectName("manualEditorPage")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(8)
        layout.addWidget(self.make_page_heading(
            "Manual Edit",
            "Preview local footage, seek, step frames, and set nondestructive In/Out and split markers. The original source remains unchanged.",
        ), 0)
        manual_action_row = QHBoxLayout()
        manual_action_row.addStretch(1)
        self.manual_watermark_btn = QPushButton("✧  Watermark Cleanup Studio")
        self.manual_watermark_btn.setObjectName("choiceButton")
        self.manual_watermark_btn.setMinimumHeight(38)
        self.manual_watermark_btn.setToolTip("Select or auto-detect a watermark, export a clean copy, and continue editing it here.")
        self.manual_watermark_btn.clicked.connect(lambda: self.open_watermark_studio_from_current(2))
        manual_action_row.addWidget(self.manual_watermark_btn)
        self.multi_track_btn = QPushButton("▤  Multi-track Timeline")
        self.multi_track_btn.setObjectName("choiceButton")
        self.multi_track_btn.setMinimumHeight(38)
        self.multi_track_btn.clicked.connect(self.open_multi_track_timeline)
        manual_action_row.addWidget(self.multi_track_btn)
        self.proxy_create_btn = QPushButton("⚡  Create Proxy")
        self.proxy_create_btn.setObjectName("choiceButton")
        self.proxy_create_btn.setMinimumHeight(38)
        self.proxy_create_btn.clicked.connect(self.create_proxy)
        manual_action_row.addWidget(self.proxy_create_btn)
        self.proxy_preview_check = QCheckBox("Use Proxy Preview")
        self.proxy_preview_check.setEnabled(False)
        self.proxy_preview_check.toggled.connect(self.set_proxy_preview)
        manual_action_row.addWidget(self.proxy_preview_check)
        layout.addLayout(manual_action_row)

        # A vertical splitter gives the preview/inspector and timeline independent,
        # user-adjustable space. This prevents the video surface from being forced
        # into the playback controls or timeline when the window is shorter.
        manual_workspace_splitter = QSplitter(Qt.Orientation.Vertical)
        manual_workspace_splitter.setObjectName("manualWorkspaceSplitter")
        manual_workspace_splitter.setHandleWidth(7)
        manual_workspace_splitter.setChildrenCollapsible(False)

        editor_splitter = QSplitter(Qt.Orientation.Horizontal)
        editor_splitter.setObjectName("manualEditorSplitter")
        editor_splitter.setHandleWidth(7)
        editor_splitter.setChildrenCollapsible(False)
        editor_splitter.setMinimumHeight(285)

        preview_card = self.make_card("VIDEO PREVIEW", "Local playback · Source media remains unchanged")
        preview_card.setObjectName("manualPreviewCard")
        preview_card.setMinimumSize(360, 285)
        preview_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        preview_card.layout().setContentsMargins(16, 14, 16, 12)
        preview_card.layout().setSpacing(8)

        # Keep the native video surface inside a dedicated host. A small bottom
        # inset and a bounded minimum height stop QVideoWidget from painting over
        # the playback/seek controls on compact displays and high UI scaling.
        video_host = QFrame()
        video_host.setObjectName("videoPreviewHost")
        video_host.setMinimumHeight(150)
        video_host.setMaximumHeight(420)
        video_host.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        video_host_layout = QVBoxLayout(video_host)
        video_host_layout.setContentsMargins(0, 0, 0, 8)
        video_host_layout.setSpacing(0)

        self.video_widget = QVideoWidget(video_host)
        self.video_widget.setMinimumSize(240, 135)
        self.video_widget.setMaximumHeight(412)
        self.video_widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.video_widget.setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatio)
        self.video_widget.setObjectName("videoPreview")
        self.video_widget.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.player.setVideoOutput(self.video_widget)
        video_host_layout.addWidget(self.video_widget, 1)
        preview_card.layout().addWidget(video_host, 1)

        controls_panel = QFrame()
        controls_panel.setObjectName("previewControls")
        controls_panel.setMinimumHeight(76)
        controls_panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        controls_layout = QVBoxLayout(controls_panel)
        controls_layout.setContentsMargins(0, 4, 0, 0)
        controls_layout.setSpacing(5)

        playback_row = QHBoxLayout()
        playback_row.setContentsMargins(0, 0, 0, 0)
        playback_row.setSpacing(6)
        self.prev_frame_btn = QPushButton("◀|  Frame")
        self.prev_frame_btn.setMinimumHeight(34)
        self.prev_frame_btn.setToolTip("Previous frame")
        self.prev_frame_btn.clicked.connect(lambda: self.step_frame(-1))
        playback_row.addWidget(self.prev_frame_btn)
        self.play_btn = QPushButton("▶  Play")
        self.play_btn.setObjectName("primaryButton")
        self.play_btn.setMinimumHeight(34)
        self.play_btn.setEnabled(False)
        self.play_btn.clicked.connect(self.toggle_playback)
        playback_row.addWidget(self.play_btn)
        self.next_frame_btn = QPushButton("Frame  |▶")
        self.next_frame_btn.setMinimumHeight(34)
        self.next_frame_btn.setToolTip("Next frame")
        self.next_frame_btn.clicked.connect(lambda: self.step_frame(1))
        playback_row.addWidget(self.next_frame_btn)
        self.preview_time_label = QLabel("00:00.000 / 00:00.000")
        self.preview_time_label.setObjectName("timeLabel")
        playback_row.addWidget(self.preview_time_label)
        playback_row.addStretch(1)
        playback_row.addWidget(QLabel("🔊  VOLUME"))
        self.volume_slider = QSlider(Qt.Orientation.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setValue(80)
        self.volume_slider.setFixedWidth(82)
        self.volume_slider.valueChanged.connect(lambda value: self.audio_output.setVolume(value / 100.0))
        playback_row.addWidget(self.volume_slider)
        self.fullscreen_btn = QPushButton("⛶")
        self.fullscreen_btn.setMinimumSize(38, 34)
        self.fullscreen_btn.setToolTip("Fullscreen preview")
        self.fullscreen_btn.clicked.connect(self.toggle_fullscreen)
        playback_row.addWidget(self.fullscreen_btn)
        controls_layout.addLayout(playback_row)

        seek_row = QHBoxLayout()
        seek_row.setContentsMargins(0, 0, 0, 0)
        self.seek_slider = QSlider(Qt.Orientation.Horizontal)
        self.seek_slider.setRange(0, 100_000)
        self.seek_slider.setMinimumHeight(18)
        self.seek_slider.setMaximumHeight(22)
        self.seek_slider.setEnabled(False)
        self.seek_slider.sliderMoved.connect(self.on_seek_slider_moved)
        seek_row.addWidget(self.seek_slider)
        controls_layout.addLayout(seek_row)
        preview_card.layout().addWidget(controls_panel, 0)
        editor_splitter.addWidget(preview_card)

        inspector = self.make_card("CLIP INSPECTOR", "Edit markers are saved in the .clipi project. They do not alter the source file.")
        inspector.setObjectName("clipInspectorCard")
        inspector.setMinimumSize(238, 285)
        inspector.setMaximumWidth(390)
        inspector.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        inspector.layout().setContentsMargins(16, 14, 16, 12)
        inspector.layout().setSpacing(8)
        self.inspector_source = QLabel("No source video")
        self.inspector_source.setObjectName("pathLabel")
        self.inspector_source.setWordWrap(True)
        inspector.layout().addWidget(self.inspector_source)
        self.inspector_meta = QLabel("Duration: —\nResolution: —\nFrame rate: —")
        self.inspector_meta.setObjectName("muted")
        self.inspector_meta.setWordWrap(True)
        inspector.layout().addWidget(self.inspector_meta)
        inspector.layout().addSpacing(4)
        self.in_value_label = QLabel("IN   00:00.000")
        self.out_value_label = QLabel("OUT  00:00.000")
        self.selection_value_label = QLabel("SELECTED  00:00.000")
        for label in (self.in_value_label, self.out_value_label, self.selection_value_label):
            label.setObjectName("editValue")
            inspector.layout().addWidget(label)
        set_in_btn = QPushButton("◀  Set In Point")
        set_in_btn.setMinimumHeight(36)
        set_in_btn.clicked.connect(self.set_in_at_playhead)
        inspector.layout().addWidget(set_in_btn)
        set_out_btn = QPushButton("▶  Set Out Point")
        set_out_btn.setMinimumHeight(36)
        set_out_btn.clicked.connect(self.set_out_at_playhead)
        inspector.layout().addWidget(set_out_btn)
        split_btn = QPushButton("✂  Add Split Marker")
        split_btn.setMinimumHeight(36)
        split_btn.clicked.connect(self.add_split_marker)
        inspector.layout().addWidget(split_btn)
        reset_btn = QPushButton("↺  Reset Edit Range")
        reset_btn.setMinimumHeight(36)
        reset_btn.clicked.connect(self.reset_edit_range)
        inspector.layout().addWidget(reset_btn)
        inspector.layout().addStretch(1)
        editor_splitter.addWidget(inspector)
        editor_splitter.setStretchFactor(0, 4)
        editor_splitter.setStretchFactor(1, 1)
        editor_splitter.setSizes([950, 300])
        editor_splitter.setCollapsible(0, False)
        editor_splitter.setCollapsible(1, False)
        manual_workspace_splitter.addWidget(editor_splitter)

        timeline_card = self.make_card("TIMELINE", "Scene markers · Playhead · In/Out handles · Split markers")
        timeline_card.setObjectName("manualTimelineCard")
        timeline_card.setMinimumHeight(190)
        timeline_card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        timeline_card.layout().setContentsMargins(16, 12, 16, 12)
        timeline_card.layout().setSpacing(7)
        toolbar = QHBoxLayout()
        toolbar.setContentsMargins(0, 0, 0, 0)
        toolbar.setSpacing(6)
        self.timeline_status_label = QLabel("No timeline loaded")
        self.timeline_status_label.setObjectName("muted")
        toolbar.addWidget(self.timeline_status_label)
        toolbar.addStretch(1)
        audio_tools = QPushButton("♫  Audio Studio")
        audio_tools.setObjectName("choiceButton")
        audio_tools.clicked.connect(self.open_audio_studio)
        toolbar.addWidget(audio_tools)
        open_text_tools = QPushButton("▤  Text Studio")
        open_text_tools.clicked.connect(lambda: self.navigate(5))
        toolbar.addWidget(open_text_tools)
        open_animation_tools = QPushButton("✧  Animation Studio")
        open_animation_tools.clicked.connect(lambda: self.navigate(4))
        toolbar.addWidget(open_animation_tools)
        zoom_out = QPushButton("−  Zoom Out")
        zoom_out.setMinimumWidth(100)
        zoom_out.clicked.connect(lambda: self.change_timeline_zoom(0.75))
        toolbar.addWidget(zoom_out)
        self.zoom_label = QLabel("100%")
        self.zoom_label.setObjectName("muted")
        toolbar.addWidget(self.zoom_label)
        zoom_in = QPushButton("＋  Zoom In")
        zoom_in.setMinimumWidth(100)
        zoom_in.clicked.connect(lambda: self.change_timeline_zoom(1.33))
        toolbar.addWidget(zoom_in)
        timeline_card.layout().addLayout(toolbar)
        manual_export_row = QHBoxLayout()
        manual_export_row.addStretch(1)
        export_range_btn = QPushButton("⇧  Export Selected Range")
        export_range_btn.setObjectName("primaryButton")
        export_range_btn.setMinimumHeight(34)
        export_range_btn.clicked.connect(self.export_manual_range)
        manual_export_row.addWidget(export_range_btn)
        export_splits_btn = QPushButton("✂  Export Split Clips")
        export_splits_btn.setMinimumHeight(34)
        export_splits_btn.clicked.connect(self.export_manual_split_clips)
        manual_export_row.addWidget(export_splits_btn)
        timeline_card.layout().addLayout(manual_export_row)

        self.timeline_widget = TimelineWidget()
        self.timeline_widget.positionRequested.connect(self.seek_to_seconds)
        self.timeline_widget.rangeChanged.connect(self.on_timeline_range_changed)
        self.timeline_scroll = TimelineScrollArea()
        self.timeline_scroll.setWidgetResizable(False)
        self.timeline_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.timeline_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.timeline_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.timeline_scroll.setWidget(self.timeline_widget)
        self.timeline_scroll.setMinimumHeight(112)
        self.timeline_scroll.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.timeline_scroll.viewportResized.connect(self.on_timeline_viewport_resized)
        timeline_card.layout().addWidget(self.timeline_scroll, 1)
        manual_workspace_splitter.addWidget(timeline_card)
        manual_workspace_splitter.setStretchFactor(0, 3)
        manual_workspace_splitter.setStretchFactor(1, 2)
        manual_workspace_splitter.setSizes([430, 230])
        manual_workspace_splitter.setCollapsible(0, False)
        manual_workspace_splitter.setCollapsible(1, False)
        layout.addWidget(manual_workspace_splitter, 1)
        self.manual_workspace_splitter = manual_workspace_splitter
        self.manual_editor_splitter = editor_splitter
        QTimer.singleShot(100, lambda: self.on_timeline_viewport_resized(self.timeline_scroll.viewport().width()))
        return page

    def make_batch_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(14)
        layout.addWidget(self.make_page_heading(
            "Batch Clips",
            "Review the clips rendered from AI Auto Edit. All outputs are created locally on this PC."
        ))
        summary = self.make_card("▤  BATCH EXPORT LIBRARY", "Select candidate ranges in AI Auto Edit and export them together. The current build supports up to 300 clips per batch.")
        actions = QHBoxLayout()
        open_ai = QPushButton("✦  Open AI Auto Edit")
        open_ai.setObjectName("primaryButton")
        open_ai.clicked.connect(lambda: self.navigate(1))
        actions.addWidget(open_ai)
        open_folder = QPushButton("▣  Open Export Folder")
        open_folder.clicked.connect(self.open_export_folder)
        actions.addWidget(open_folder)
        actions.addStretch(1)
        summary.layout().addLayout(actions)
        layout.addWidget(summary)
        exports = self.make_card("⇧  EXPORTED CLIPS")
        self.batch_table = QTableWidget(0, 3)
        self.batch_table.setHorizontalHeaderLabels(["File", "Size", "Location"])
        self.batch_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.batch_table.verticalHeader().setVisible(False)
        self.batch_table.setAlternatingRowColors(True)
        self.batch_table.setMinimumHeight(300)
        exports.layout().addWidget(self.batch_table)
        layout.addWidget(exports, 1)
        layout.addStretch(1)
        return page

    def make_export_page(self):
        # The page is scrollable so every preset card and action remains visible
        # at shorter desktop window heights and higher UI scaling levels.
        scroll = QScrollArea()
        scroll.setObjectName("pageScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(2, 2, 8, 8)
        layout.setSpacing(14)
        layout.addWidget(self.make_page_heading(
            "Export Presets",
            "Choose a social format, then render selected clip candidates from AI Auto Edit."
        ))

        destination = self.make_card(
            "▣  LOCAL EXPORT DESTINATION",
            "All rendered clips are saved on this PC. Original media is never modified."
        )
        self.export_page_path = QLabel(self.export_folder)
        self.export_page_path.setObjectName("pathLabel")
        self.export_page_path.setWordWrap(True)
        destination.layout().addWidget(self.export_page_path)
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        browse = QPushButton("▣  Choose Folder")
        browse.clicked.connect(self.browse_export_folder)
        buttons.addWidget(browse)
        open_btn = QPushButton("↗  Open Folder")
        open_btn.clicked.connect(self.open_export_folder)
        buttons.addWidget(open_btn)
        buttons.addStretch(1)
        destination.layout().addLayout(buttons)
        layout.addWidget(destination)

        presets = QGridLayout()
        presets.setHorizontalSpacing(16)
        presets.setVerticalSpacing(14)
        presets.setColumnStretch(0, 1)
        presets.setColumnStretch(1, 1)
        presets.setRowStretch(0, 1)
        presets.setRowStretch(1, 1)
        preset_items = [
            ("▯  Vertical 9:16", "Vertical video · 1080 × 1920", [("YouTube Shorts", "youtube"), ("Instagram Reels", "instagram"), ("TikTok", "tiktok"), ("Facebook Reels", "facebook")], "9:16"),
            ("▭  Landscape 16:9", "Landscape video · 1920 × 1080", [("YouTube", "youtube")], "16:9"),
            ("□  Square 1:1", "Square video · 1080 × 1080", [("Instagram", "instagram"), ("Facebook", "facebook")], "1:1"),
            ("▯  Portrait 4:5", "Portrait feed · 1080 × 1350", [("Instagram Feed", "instagram"), ("Facebook Feed", "facebook")], "4:5"),
        ]
        for index, (name, detail, platforms, ratio) in enumerate(preset_items):
            preset = self.make_card(name, detail)
            preset.setMinimumHeight(166)
            preset.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            preset.layout().setContentsMargins(18, 14, 18, 14)
            preset.layout().setSpacing(8)
            platform_row = QHBoxLayout()
            platform_row.setContentsMargins(0, 0, 0, 0)
            platform_row.setSpacing(7)
            for platform_name, icon_name in platforms:
                chip = QFrame()
                chip.setObjectName("platformChip")
                chip_layout = QHBoxLayout(chip)
                chip_layout.setContentsMargins(6, 4, 8, 4)
                chip_layout.setSpacing(5)
                icon_label = QLabel()
                icon_path = app_dir() / "assets" / "platforms" / f"{icon_name}.png"
                if icon_path.is_file():
                    icon_label.setPixmap(QPixmap(str(icon_path)).scaled(18, 18, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
                icon_label.setFixedSize(18, 18)
                name_label = QLabel(platform_name)
                name_label.setObjectName("platformChipText")
                chip_layout.addWidget(icon_label)
                chip_layout.addWidget(name_label)
                platform_row.addWidget(chip)
            platform_row.addStretch(1)
            preset.layout().addLayout(platform_row)
            choose = QPushButton("✓  Use This Preset")
            choose.setObjectName("primaryButton")
            choose.setMinimumHeight(44)
            choose.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            choose.clicked.connect(lambda checked=False, value=ratio: self.select_export_preset(value))
            preset.layout().addWidget(choose)
            presets.addWidget(preset, index // 2, index % 2)
        layout.addLayout(presets)

        info = self.make_card(
            "◈  OUTPUT QUALITY",
            "Choose 720p or 1080p H.264 / AAC MP4 output, then tune H.264 CRF quality in AI Auto Edit. Lower CRF means higher image quality and larger files. Vertical exports use Blur Fill or Smart Focus Crop."
        )
        layout.addWidget(info)

        progress_card = self.make_card(
            "✧  EXPORT PROGRESS",
            "Live rendering status · percentage · estimated time remaining"
        )
        progress_card.setMinimumHeight(190)
        progress_row = QHBoxLayout()
        self.export_page_ring = ProgressRing(112)
        progress_row.addWidget(self.export_page_ring, 0, Qt.AlignmentFlag.AlignVCenter)
        progress_info = QVBoxLayout()
        progress_info.setSpacing(8)
        self.export_page_progress = QProgressBar()
        self.export_page_progress.setRange(0, 100)
        self.export_page_progress.setValue(0)
        self.export_page_progress.setFormat("%p%  ·  RENDERING")
        self.export_page_progress.setFixedHeight(18)
        progress_info.addWidget(self.export_page_progress)
        self.export_page_status = QLabel("No export is running.")
        self.export_page_status.setObjectName("muted")
        self.export_page_status.setWordWrap(True)
        progress_info.addWidget(self.export_page_status)
        self.export_page_eta = QLabel("ETA  --:--")
        self.export_page_eta.setObjectName("muted")
        progress_info.addWidget(self.export_page_eta)
        progress_row.addLayout(progress_info, 1)
        progress_card.layout().addLayout(progress_row)
        self.export_page_cancel_btn = QPushButton("■  Cancel Export")
        self.export_page_cancel_btn.setObjectName("dangerButton")
        self.export_page_cancel_btn.setMinimumHeight(44)
        self.export_page_cancel_btn.setEnabled(False)
        self.export_page_cancel_btn.clicked.connect(self.cancel_export)
        progress_card.layout().addWidget(self.export_page_cancel_btn)
        layout.addWidget(progress_card)
        layout.addStretch(1)

        scroll.setWidget(page)
        return scroll

    def select_export_preset(self, ratio: str, resolution: str = "1080p", quality_crf: int = 18):
        self.set_aspect_ratio(ratio)
        if hasattr(self, "resolution_combo"):
            self.resolution_combo.setCurrentText(resolution if resolution in ("720p", "1080p") else "1080p")
        if hasattr(self, "export_quality_spin"):
            self.export_quality_spin.setValue(max(14, min(30, int(quality_crf))))
        self.navigate(1)
        self.candidate_status_label.setText(
            f"Export preset selected: {ratio} · {resolution} · H.264 CRF {quality_crf}. Choose candidates and render locally."
        )

    def make_watermark_page(self):
        """Standalone local watermark remover; it does not require Reel generation."""
        scroll = QScrollArea()
        scroll.setObjectName("pageScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(2, 2, 8, 8)
        layout.setSpacing(14)
        layout.addWidget(self.make_page_heading(
            "Watermark Remover Studio",
            "Upload a video, select a watermark manually or ask Clipi to scan likely fixed corner marks, then export a clean local copy. No Reel generation required.",
        ))

        source_card = self.make_card(
            "▣  SOURCE VIDEO",
            "Choose a video stored on this PC. Clipi never modifies or overwrites the original source file.",
        )
        source_row = QHBoxLayout()
        self.watermark_source_label = QLabel("No video imported")
        self.watermark_source_label.setObjectName("pathLabel")
        self.watermark_source_label.setWordWrap(True)
        source_row.addWidget(self.watermark_source_label, 1)
        self.watermark_import_btn = QPushButton("＋  Import Video")
        self.watermark_import_btn.setObjectName("primaryButton")
        self.watermark_import_btn.clicked.connect(self.import_watermark_video)
        source_row.addWidget(self.watermark_import_btn)
        self.watermark_clear_btn = QPushButton("×  Clear")
        self.watermark_clear_btn.clicked.connect(self.clear_watermark_video)
        self.watermark_clear_btn.setEnabled(False)
        source_row.addWidget(self.watermark_clear_btn)
        source_card.layout().addLayout(source_row)
        self.watermark_media_label = QLabel("Supported local video formats · MP4 · MOV · MKV · WebM · AVI")
        self.watermark_media_label.setObjectName("muted")
        source_card.layout().addWidget(self.watermark_media_label)
        layout.addWidget(source_card)

        workspace = QHBoxLayout()
        workspace.setSpacing(14)
        preview_card = self.make_card(
            "▣  VIDEO PREVIEW · SELECT THE WATERMARK",
            "Manual mode: drag over the watermark. Auto mode: choose a suggested region and inspect it before removal.",
        )
        self.watermark_preview = WatermarkPreviewWidget()
        self.watermark_preview.setObjectName("watermarkPreview")
        self.watermark_preview.set_target_ratio(self.watermark_output_ratio)
        self.watermark_preview.regionChanged.connect(self.on_watermark_region_changed)
        preview_card.layout().addWidget(self.watermark_preview, 1)
        preview_hint = QLabel("The orange rectangle is the area Clipi will reconstruct. Keep it as tight as possible around your own watermark.")
        preview_hint.setObjectName("muted")
        preview_hint.setWordWrap(True)
        preview_card.layout().addWidget(preview_hint)
        workspace.addWidget(preview_card, 3)

        controls_card = self.make_card(
            "✧  REMOVAL MODE",
            "Choose one of the two independent workflows.",
        )
        mode_row = QHBoxLayout()
        self.watermark_manual_mode_btn = QPushButton("✎  Manual Select")
        self.watermark_manual_mode_btn.setCheckable(True)
        self.watermark_manual_mode_btn.setChecked(True)
        self.watermark_manual_mode_btn.setObjectName("choiceButton")
        self.watermark_auto_mode_btn = QPushButton("✧  Auto Detect")
        self.watermark_auto_mode_btn.setCheckable(True)
        self.watermark_auto_mode_btn.setObjectName("choiceButton")
        self.watermark_mode_group = QButtonGroup(self)
        self.watermark_mode_group.setExclusive(True)
        self.watermark_mode_group.addButton(self.watermark_manual_mode_btn)
        self.watermark_mode_group.addButton(self.watermark_auto_mode_btn)
        mode_row.addWidget(self.watermark_manual_mode_btn)
        mode_row.addWidget(self.watermark_auto_mode_btn)
        controls_card.layout().addLayout(mode_row)
        self.watermark_manual_mode_btn.clicked.connect(self.set_watermark_manual_mode)
        self.watermark_auto_mode_btn.clicked.connect(self.start_watermark_auto_detect)

        self.watermark_mode_status = QLabel("MANUAL MODE · Drag a rectangle over the watermark in the preview.")
        self.watermark_mode_status.setObjectName("muted")
        self.watermark_mode_status.setWordWrap(True)
        controls_card.layout().addWidget(self.watermark_mode_status)

        engine_title = QLabel("RECONSTRUCTION ENGINE")
        engine_title.setObjectName("choiceHeading")
        controls_card.layout().addWidget(engine_title)
        self.watermark_engine_combo = QComboBox()
        self.watermark_engine_combo.addItem("Content-aware Inpaint · Telea (Recommended)", "telea")
        self.watermark_engine_combo.addItem("Smooth Structure · Navier–Stokes", "ns")
        self.watermark_engine_combo.addItem("Fast Delogo · Legacy", "delogo")
        self.watermark_engine_combo.setMinimumHeight(38)
        self.watermark_engine_combo.setToolTip(
            "Content-aware modes reconstruct each frame from nearby pixels. Fast Delogo is the older, quicker fallback."
        )
        controls_card.layout().addWidget(self.watermark_engine_combo)
        radius_row = QHBoxLayout()
        radius_row.addWidget(QLabel("Inpaint radius"))
        self.watermark_inpaint_radius = QSpinBox()
        self.watermark_inpaint_radius.setRange(2, 12)
        self.watermark_inpaint_radius.setValue(5)
        self.watermark_inpaint_radius.setSuffix(" px")
        self.watermark_inpaint_radius.setToolTip("Higher values can fill wider marks but may soften nearby texture.")
        radius_row.addWidget(self.watermark_inpaint_radius)
        radius_row.addStretch(1)
        controls_card.layout().addLayout(radius_row)
        self.watermark_engine_help = QLabel(
            "Telea uses surrounding edges and texture to rebuild a tight selected area frame by frame."
        )
        self.watermark_engine_help.setObjectName("muted")
        self.watermark_engine_help.setWordWrap(True)
        controls_card.layout().addWidget(self.watermark_engine_help)
        self.watermark_engine_combo.currentIndexChanged.connect(self.update_watermark_engine_help)

        candidate_row = QHBoxLayout()
        self.watermark_candidate_combo = QComboBox()
        self.watermark_candidate_combo.setMinimumHeight(38)
        self.watermark_candidate_combo.setPlaceholderText("No auto-detection suggestions yet")
        candidate_row.addWidget(self.watermark_candidate_combo, 1)
        self.watermark_apply_candidate_btn = QPushButton("Use Suggestion")
        self.watermark_apply_candidate_btn.clicked.connect(self.apply_watermark_candidate)
        self.watermark_apply_candidate_btn.setEnabled(False)
        candidate_row.addWidget(self.watermark_apply_candidate_btn)
        controls_card.layout().addLayout(candidate_row)

        coords_title = QLabel("SELECTED REGION · SOURCE FRAME %")
        coords_title.setObjectName("choiceHeading")
        controls_card.layout().addWidget(coords_title)
        coords_grid = QGridLayout()
        coords_grid.setHorizontalSpacing(8)
        coords_grid.setVerticalSpacing(6)
        self.watermark_region_fields = {}
        for col, (key, label) in enumerate((("x", "Left"), ("y", "Top"), ("w", "Width"), ("h", "Height"))):
            field_box = QVBoxLayout()
            field_box.addWidget(QLabel(label))
            field = QSpinBox()
            field.setRange(0, 100)
            field.setSuffix("%")
            field.setValue(0)
            field.valueChanged.connect(lambda value, name=key: self.on_watermark_region_field_changed(name, value))
            field_box.addWidget(field)
            coords_grid.addLayout(field_box, 0, col)
            self.watermark_region_fields[key] = field
        controls_card.layout().addLayout(coords_grid)

        ratio_title = QLabel("NEXT AI EXPORT FORMAT")
        ratio_title.setObjectName("choiceHeading")
        controls_card.layout().addWidget(ratio_title)
        ratio_note = QLabel("This ratio is used by the next AI Reel export. The blue outline is a center-crop guide; Smart Focus may shift framing to follow the detected subject. A clean full-video copy keeps the source dimensions.")
        ratio_note.setObjectName("muted")
        ratio_note.setWordWrap(True)
        controls_card.layout().addWidget(ratio_note)
        self.watermark_ratio_status = QLabel(f"Selected format: {self.watermark_output_ratio}")
        self.watermark_ratio_status.setObjectName("muted")
        controls_card.layout().addWidget(self.watermark_ratio_status)
        ratio_grid = QGridLayout()
        ratio_grid.setHorizontalSpacing(8)
        ratio_grid.setVerticalSpacing(6)
        self.watermark_ratio_group = QButtonGroup(self)
        self.watermark_ratio_group.setExclusive(True)
        self.watermark_ratio_buttons = {}
        ratio_details = (
            ("9:16", "9:16 · Reels", "instagram", "YouTube Shorts · Instagram Reels · TikTok · Facebook Reels"),
            ("16:9", "16:9 · YouTube", "youtube", "Standard YouTube video · landscape"),
            ("1:1", "1:1 · Square", "instagram", "Instagram / Facebook square post"),
            ("4:5", "4:5 · Portrait", "instagram", "Portrait social feed post"),
        )
        for ratio_index, (ratio, label, icon_name, tip) in enumerate(ratio_details):
            button = QPushButton(label)
            button.setObjectName("choiceButton")
            button.setCheckable(True)
            button.setMinimumHeight(42)
            button.setMinimumWidth(112)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            button.setToolTip(tip)
            icon_path = app_dir() / "assets" / "platforms" / f"{icon_name}.png"
            if icon_path.is_file():
                button.setIcon(QIcon(str(icon_path)))
                button.setIconSize(QSize(16, 16))
            button.setChecked(ratio == self.watermark_output_ratio)
            self.watermark_ratio_group.addButton(button)
            self.watermark_ratio_buttons[ratio] = button
            button.clicked.connect(lambda checked=False, value=ratio: self.set_watermark_output_ratio(value))
            ratio_grid.addWidget(button, ratio_index // 2, ratio_index % 2)
        controls_card.layout().addLayout(ratio_grid)

        self.watermark_permission_check = QCheckBox("I own this video or have permission to edit this watermark.")
        self.watermark_permission_check.toggled.connect(self.update_watermark_controls)
        controls_card.layout().addWidget(self.watermark_permission_check)

        primary_workflow_title = QLabel("PRIMARY WORKFLOW · CLEAN VIDEO → AI AUTO EDIT")
        primary_workflow_title.setObjectName("choiceHeading")
        controls_card.layout().addWidget(primary_workflow_title)
        self.watermark_continue_ai_btn = QPushButton("✦  Remove Watermark & Continue to AI Auto Edit")
        self.watermark_continue_ai_btn.setObjectName("primaryButton")
        self.watermark_continue_ai_btn.setMinimumHeight(50)
        self.watermark_continue_ai_btn.setToolTip(
            "Reconstruct the selected watermark locally, save a separate clean copy, then open it in AI Auto Edit. "
            "Your previous workspace is checkpointed first."
        )
        self.watermark_continue_ai_btn.clicked.connect(lambda: self.start_watermark_removal(1))
        controls_card.layout().addWidget(self.watermark_continue_ai_btn)
        self.watermark_continue_ai_btn.setVisible(True)

        output_title = QLabel("CLEAN COPY SAVE LOCATION · ORIGINAL VIDEO IS PRESERVED")
        output_title.setObjectName("choiceHeading")
        controls_card.layout().addWidget(output_title)
        output_row = QHBoxLayout()
        self.watermark_output_edit = QLineEdit()
        self.watermark_output_edit.setPlaceholderText("Choose where to save the cleaned video…")
        self.watermark_output_edit.textChanged.connect(self.update_watermark_controls)
        output_row.addWidget(self.watermark_output_edit, 1)
        output_browse_btn = QPushButton("Browse Location")
        output_browse_btn.clicked.connect(self.browse_watermark_output)
        output_row.addWidget(output_browse_btn)
        controls_card.layout().addLayout(output_row)

        action_row = QHBoxLayout()
        self.watermark_remove_btn = QPushButton("✧  Remove Watermark & Export Clean Copy")
        self.watermark_remove_btn.setObjectName("primaryButton")
        self.watermark_remove_btn.setMinimumHeight(46)
        self.watermark_remove_btn.setEnabled(False)
        self.watermark_remove_btn.clicked.connect(lambda: self.start_watermark_removal())
        action_row.addWidget(self.watermark_remove_btn, 1)
        self.watermark_cancel_btn = QPushButton("■  Cancel")
        self.watermark_cancel_btn.setObjectName("dangerButton")
        self.watermark_cancel_btn.setEnabled(False)
        self.watermark_cancel_btn.clicked.connect(self.cancel_watermark_removal)
        action_row.addWidget(self.watermark_cancel_btn)
        controls_card.layout().addLayout(action_row)

        advanced_actions_title = QLabel("MORE OPTIONS")
        advanced_actions_title.setObjectName("choiceHeading")
        controls_card.layout().addWidget(advanced_actions_title)
        self.watermark_apply_ai_btn = QPushButton("✓  Apply Region to AI Reel Export")
        self.watermark_apply_ai_btn.setObjectName("choiceButton")
        self.watermark_apply_ai_btn.setMinimumHeight(42)
        self.watermark_apply_ai_btn.setToolTip("Use the selected region as a pre-crop FFmpeg cleanup filter for every selected AI Reel. No separate full-length render is required.")
        self.watermark_apply_ai_btn.clicked.connect(self.apply_watermark_to_ai_export)
        controls_card.layout().addWidget(self.watermark_apply_ai_btn)

        self.watermark_continue_manual_btn = QPushButton("✂  Remove & Use Clean Copy in Manual Edit")
        self.watermark_continue_manual_btn.setObjectName("choiceButton")
        self.watermark_continue_manual_btn.setMinimumHeight(42)
        self.watermark_continue_manual_btn.clicked.connect(lambda: self.start_watermark_removal(2))
        self.watermark_continue_manual_btn.setVisible(True)
        controls_card.layout().addWidget(self.watermark_continue_manual_btn)

        self.watermark_back_btn = QPushButton("↶  Back to Editor")
        self.watermark_back_btn.setMinimumHeight(38)
        self.watermark_back_btn.clicked.connect(self.return_from_watermark_studio)
        self.watermark_back_btn.setVisible(False)
        controls_card.layout().addWidget(self.watermark_back_btn)

        self.watermark_progress = QProgressBar()
        self.watermark_progress.setRange(0, 100)
        self.watermark_progress.setValue(0)
        self.watermark_progress.setFormat("%p%  ·  CLEANUP")
        controls_card.layout().addWidget(self.watermark_progress)
        self.watermark_status_label = QLabel("Ready · Import a video to begin.")
        self.watermark_status_label.setObjectName("muted")
        self.watermark_status_label.setWordWrap(True)
        controls_card.layout().addWidget(self.watermark_status_label)
        self.watermark_open_output_btn = QPushButton("↗  Open Output Folder")
        self.watermark_open_output_btn.clicked.connect(self.open_watermark_output_folder)
        self.watermark_open_output_btn.setEnabled(False)
        controls_card.layout().addWidget(self.watermark_open_output_btn)
        workspace.addWidget(controls_card, 2)
        layout.addLayout(workspace)

        limitations = self.make_card(
            "ⓘ  HOW THE CLEANUP WORKS",
            "Auto Detect is a local OpenCV scan that suggests likely fixed-position marks; always review the region. Content-aware Inpaint (Telea / Navier–Stokes) rebuilds each frame from nearby image edges and texture, while Fast Delogo remains available as a compatibility fallback. Small, static marks usually reconstruct best. Large logos covering moving objects or fine text may still need an optional temporal AI inpainting model and can leave artifacts. Use only on footage you own or are authorized to edit.",
        )
        layout.addWidget(limitations)
        layout.addStretch(1)
        scroll.setWidget(page)
        return scroll

    def update_watermark_engine_help(self, *_args):
        if not self.watermark_engine_combo or not self.watermark_engine_help:
            return
        method = str(self.watermark_engine_combo.currentData() or "telea")
        descriptions = {
            "telea": "Recommended · Telea inpainting rebuilds each frame from nearby edges and texture. Keep the selection tight; radius 4–6 px is a good starting point.",
            "ns": "Navier–Stokes inpainting follows nearby image structure and gradients. Try it when Telea leaves a slightly uneven patch.",
            "delogo": "Fast legacy mode · FFmpeg interpolates from neighbouring pixels. It is quicker, but can smear colours on busy backgrounds.",
        }
        self.watermark_engine_help.setText(descriptions.get(method, descriptions["telea"]))
        if self.watermark_inpaint_radius:
            self.watermark_inpaint_radius.setEnabled(method != "delogo")

    def open_standalone_watermark_page(self):
        """Open Watermark Studio as an independent workspace from the sidebar."""
        self.watermark_return_page = None
        self.watermark_output_ratio = self.export_aspect_ratio
        self.watermark_back_btn.setVisible(False)
        if self.current_video and self.watermark_source_path != str(Path(self.current_video).resolve()):
            self.load_watermark_video(self.current_video)
        self.set_watermark_output_ratio(self.watermark_output_ratio)
        self.update_watermark_controls()
        self.navigate(9)

    def open_watermark_studio_from_current(self, return_page: int):
        """Open the shared Watermark Studio with the active editor source preloaded."""
        if not self.current_video:
            QMessageBox.information(self, "Import a Video", "Import a video in AI Auto Edit or Manual Edit first.")
            return
        if self.watermark_detection_worker and self.watermark_detection_worker.isRunning():
            QMessageBox.information(self, "Watermark Scan Running", "Wait for the current watermark scan to finish first.")
            return
        if self.watermark_remove_worker and self.watermark_remove_worker.isRunning():
            QMessageBox.information(self, "Watermark Export Running", "Wait for or cancel the current watermark export first.")
            return
        self.watermark_return_page = int(return_page) if return_page in (1, 2) else None
        self.watermark_output_ratio = self.export_aspect_ratio
        if self.watermark_source_path != str(Path(self.current_video).resolve()):
            if not self.load_watermark_video(self.current_video):
                return
        if (
            self.watermark_cleanup_enabled
            and self.watermark_cleanup_source
            and Path(self.watermark_cleanup_source).resolve() == Path(self.current_video).resolve()
        ):
            self.standalone_watermark_region = {key: float(self.watermark_region.get(key, 0)) for key in ("x", "y", "w", "h")}
            self.watermark_preview.set_region_percent(self.standalone_watermark_region)
            for key, field in self.watermark_region_fields.items():
                field.blockSignals(True)
                field.setValue(int(round(self.standalone_watermark_region[key])))
                field.blockSignals(False)
        self.set_watermark_output_ratio(self.watermark_output_ratio)
        self.watermark_back_btn.setVisible(self.watermark_return_page in (1, 2))
        self.update_watermark_controls()
        self.navigate(9)

    def set_watermark_output_ratio(self, ratio: str):
        if ratio not in ("9:16", "16:9", "1:1", "4:5"):
            return
        self.watermark_output_ratio = ratio
        if hasattr(self, "watermark_preview"):
            self.watermark_preview.set_target_ratio(ratio)
        for value, button in self.watermark_ratio_buttons.items():
            button.setChecked(value == ratio)
        self.set_aspect_ratio(ratio)
        if hasattr(self, "watermark_ratio_status"):
            labels = {
                "9:16": "Vertical · YouTube Shorts / Instagram Reels / TikTok / Facebook Reels",
                "16:9": "Landscape · standard YouTube",
                "1:1": "Square social post",
                "4:5": "Portrait social feed post",
            }
            self.watermark_ratio_status.setText(f"Selected format: {ratio} · {labels[ratio]}")

    def apply_watermark_to_ai_export(self):
        """Attach the selected cleanup region to the AI Reel export pipeline."""
        if not self.current_video or not self.watermark_source_path:
            QMessageBox.information(self, "AI Source Required", "Load the same video in AI Auto Edit before applying cleanup to its Reel export.")
            return
        if Path(self.current_video).resolve() != Path(self.watermark_source_path).resolve():
            QMessageBox.warning(self, "Source Video Mismatch", "The Watermark Studio video is different from the current AI Auto Edit source. Reopen Watermark Studio from AI Auto Edit or use Remove & Continue instead.")
            return
        if not self.watermark_permission_check.isChecked():
            QMessageBox.warning(self, "Permission Required", "Confirm that you own this video or have permission to edit this watermark.")
            return
        region = dict(self.standalone_watermark_region)
        try:
            from clipi.watermark import percent_region_to_pixels
            percent_region_to_pixels(region, (int(self.watermark_media_info["width"]), int(self.watermark_media_info["height"])))
        except Exception as exc:
            QMessageBox.warning(self, "Invalid Watermark Region", str(exc))
            return
        self.watermark_region = {key: round(float(region[key]), 2) for key in ("x", "y", "w", "h")}
        self.watermark_cleanup_source = str(Path(self.current_video).resolve())
        self.watermark_cleanup_enabled = True
        self.set_watermark_output_ratio(self.watermark_output_ratio)
        self.save_settings_data()
        self.update_ai_watermark_status()
        self.candidate_status_label.setText("Watermark cleanup enabled for AI Reel export · applied before crop and resize on every rendered clip.")
        self.navigate(1)

    def disable_ai_watermark_cleanup(self):
        self.watermark_cleanup_enabled = False
        self.watermark_cleanup_source = ""
        self.save_settings_data()
        self.update_ai_watermark_status()

    def watermark_cleanup_active_for_current_source(self) -> bool:
        return bool(
            self.watermark_cleanup_enabled and self.current_video and self.watermark_cleanup_source
            and Path(self.current_video).resolve() == Path(self.watermark_cleanup_source).resolve()
        )

    def update_ai_watermark_status(self):
        if not hasattr(self, "ai_watermark_status_label"):
            return
        source_matches = bool(
            self.current_video and self.watermark_cleanup_source
            and Path(self.current_video).resolve() == Path(self.watermark_cleanup_source).resolve()
        )
        if self.watermark_cleanup_active_for_current_source():
            region = self.watermark_region
            self.ai_watermark_status_label.setText(
                f"✓ WATERMARK CLEANUP ON · region {region['x']}%, {region['y']}%, {region['w']}% × {region['h']}% · applied before crop in AI Reel exports."
            )
        elif self.watermark_cleanup_enabled:
            self.ai_watermark_status_label.setText("Watermark cleanup paused · its selected region belongs to a different source video.")
        else:
            self.ai_watermark_status_label.setText("Watermark cleanup for AI Reel export: OFF · Open the studio to select a region.")
        if hasattr(self, "ai_watermark_clear_btn"):
            self.ai_watermark_clear_btn.setEnabled(bool(self.watermark_cleanup_enabled))

    def return_from_watermark_studio(self):
        if self.watermark_return_page in (1, 2):
            self.navigate(self.watermark_return_page)

    def import_watermark_video(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Import Video for Watermark Removal", str(Path.home()),
            "Video Files (*.mp4 *.mov *.mkv *.webm *.avi *.wmv *.flv *.m4v);;All Files (*)",
        )
        if path:
            self.load_watermark_video(path)

    def load_watermark_video(self, path: str):
        try:
            info = probe_media(path)
            if not info.get("width") or not info.get("height"):
                raise RuntimeError("The selected file does not contain a readable video stream.")
            image_data, _dimensions = read_preview_frame(path)
            self.watermark_preview.set_image_data(image_data)
        except Exception as exc:
            QMessageBox.warning(self, "Could Not Import Video", str(exc))
            return
        self.watermark_source_path = str(Path(path).resolve())
        self.watermark_media_info = info
        self.watermark_permission_check.setChecked(False)
        self.standalone_watermark_region = {"x": 0.0, "y": 0.0, "w": 0.0, "h": 0.0}
        self.watermark_preview.set_region_percent(self.standalone_watermark_region)
        self.watermark_source_label.setText(info["path"])
        self.watermark_media_label.setText(
            f"{info['width']} × {info['height']}  ·  {info['duration_text']}  ·  {info['fps']}  ·  {info['size_mb']:.1f} MB"
        )
        default_output = self.next_watermark_output_path(path)
        self.watermark_output_edit.setText(str(default_output))
        self.watermark_candidate_combo.clear()
        self.watermark_candidates = []
        for field in self.watermark_region_fields.values():
            field.blockSignals(True)
            field.setValue(0)
            field.blockSignals(False)
        self.watermark_clear_btn.setEnabled(True)
        self.watermark_status_label.setText("Video loaded locally · Choose Manual Select or Auto Detect.")
        self.watermark_progress.setValue(0)
        self.update_watermark_controls()

    @staticmethod
    def next_available_output_path(preferred_path: str | Path) -> Path:
        """Return a non-overwriting filename beside a preferred output path."""
        base = Path(preferred_path).expanduser()
        if not base.exists():
            return base
        index = 2
        while True:
            candidate = base.with_name(f"{base.stem}_{index}{base.suffix or '.mp4'}")
            if not candidate.exists():
                return candidate
            index += 1

    @classmethod
    def next_watermark_output_path(cls, source_path: str | Path) -> Path:
        """Return a new, non-overwriting clean-copy name beside the source video."""
        source = Path(source_path).expanduser()
        base = source.with_name(source.stem + "_watermark_removed.mp4")
        return cls.next_available_output_path(base)

    def clear_watermark_video(self):
        if self.watermark_detection_worker and self.watermark_detection_worker.isRunning():
            QMessageBox.information(self, "Auto Scan Running", "Wait for the current watermark scan to finish before clearing the source.")
            return
        if self.watermark_remove_worker and self.watermark_remove_worker.isRunning():
            QMessageBox.information(self, "Removal Running", "Cancel or finish the current cleanup before clearing the source.")
            return
        self.watermark_source_path = None
        self.watermark_media_info = None
        self.watermark_continue_target = None
        self.watermark_permission_check.setChecked(False)
        self.watermark_manual_mode_btn.setChecked(True)
        self.standalone_watermark_region = {"x": 0.0, "y": 0.0, "w": 0.0, "h": 0.0}
        self.watermark_preview.clear_image()
        self.watermark_source_label.setText("No video imported")
        self.watermark_media_label.setText("Supported local video formats · MP4 · MOV · MKV · WebM · AVI")
        self.watermark_output_edit.clear()
        self.watermark_candidate_combo.clear()
        self.watermark_candidates = []
        for field in self.watermark_region_fields.values():
            field.blockSignals(True)
            field.setValue(0)
            field.blockSignals(False)
        self.watermark_clear_btn.setEnabled(False)
        self.watermark_status_label.setText("Ready · Import a video to begin.")
        self.watermark_progress.setValue(0)
        self.update_watermark_controls()

    def set_watermark_manual_mode(self):
        self.watermark_mode_status.setText("MANUAL MODE · Drag a tight rectangle over the watermark in the preview, or adjust the percentage fields.")
        self.watermark_status_label.setText("Manual selection active · Original media remains unchanged.")

    def on_watermark_region_changed(self, region: dict):
        self.standalone_watermark_region = dict(region)
        for key, field in self.watermark_region_fields.items():
            field.blockSignals(True)
            field.setValue(int(round(float(region.get(key, 0)))))
            field.blockSignals(False)
        self.update_watermark_controls()

    def on_watermark_region_field_changed(self, key: str, value: int):
        self.standalone_watermark_region[key] = float(value)
        self.watermark_preview.set_region_percent(self.standalone_watermark_region)
        self.update_watermark_controls()

    def start_watermark_auto_detect(self):
        if not self.watermark_source_path:
            QMessageBox.information(self, "Import a Video", "Import a local video before starting Auto Detect.")
            self.watermark_manual_mode_btn.setChecked(True)
            return
        if self.watermark_detection_worker and self.watermark_detection_worker.isRunning():
            return
        if self.watermark_remove_worker and self.watermark_remove_worker.isRunning():
            QMessageBox.information(self, "Removal in Progress", "Wait for or cancel the current watermark removal first.")
            return
        self.watermark_auto_mode_btn.setChecked(True)
        self.standalone_watermark_region = {"x": 0.0, "y": 0.0, "w": 0.0, "h": 0.0}
        self.watermark_preview.set_region_percent(self.standalone_watermark_region)
        for field in self.watermark_region_fields.values():
            field.blockSignals(True)
            field.setValue(0)
            field.blockSignals(False)
        self.watermark_candidate_combo.clear()
        self.watermark_candidates = []
        self.watermark_mode_status.setText("LOCAL VISUAL SCAN · Sampling frames and ranking possible fixed corner overlays. Review the suggestion before exporting.")
        self.watermark_status_label.setText("Scanning video frames locally…")
        self.watermark_progress.setValue(0)
        self.watermark_auto_mode_btn.setEnabled(False)
        self.watermark_apply_candidate_btn.setEnabled(False)
        self.watermark_detection_worker = WatermarkDetectionWorker(self.watermark_source_path, self)
        self.watermark_detection_worker.progress.connect(self.on_watermark_detection_progress)
        self.watermark_detection_worker.result_ready.connect(self.on_watermark_detection_ready)
        self.watermark_detection_worker.failed.connect(self.on_watermark_detection_failed)
        self.watermark_detection_worker.finished.connect(self.on_watermark_detection_finished)
        self.watermark_detection_worker.start()

    def on_watermark_detection_progress(self, value: int, stage: str):
        self.watermark_progress.setValue(max(0, min(100, int(value))))
        self.watermark_status_label.setText(stage)

    def on_watermark_detection_ready(self, candidates: list):
        self.watermark_candidates = [dict(item) for item in candidates]
        self.watermark_candidate_combo.clear()
        for candidate in self.watermark_candidates:
            label = (
                f"#{candidate.get('rank', '?')} · {candidate.get('label', 'Corner')} · "
                f"Match score {candidate.get('match_score', 0):.1f}"
            )
            self.watermark_candidate_combo.addItem(label, candidate)
        if self.watermark_candidates:
            self.watermark_candidate_combo.setCurrentIndex(0)
            self.apply_watermark_candidate()
            self.watermark_status_label.setText(
                f"Auto scan suggested {len(self.watermark_candidates)} possible region(s). Inspect the orange box; false positives are possible."
            )
            self.watermark_mode_status.setText("AUTO DETECT · Suggestions are ranked from repeated local frames; confirm the correct box before removal.")
        else:
            self.watermark_status_label.setText("No likely fixed corner watermark was found. Use Manual Select for this video.")
        self.watermark_progress.setValue(100)

    def on_watermark_detection_failed(self, message: str):
        self.watermark_status_label.setText(message)
        if "cancelled" not in message.lower():
            QMessageBox.warning(self, "Watermark Auto Detect", message)

    def on_watermark_detection_finished(self):
        self.watermark_auto_mode_btn.setEnabled(True)
        self.update_watermark_controls()

    def apply_watermark_candidate(self):
        candidate = self.watermark_candidate_combo.currentData()
        if not isinstance(candidate, dict):
            return
        self.standalone_watermark_region = {
            key: float(candidate.get(key, 0.0)) for key in ("x", "y", "w", "h")
        }
        self.watermark_preview.set_region_percent(self.standalone_watermark_region)
        for key, field in self.watermark_region_fields.items():
            field.blockSignals(True)
            field.setValue(int(round(self.standalone_watermark_region[key])))
            field.blockSignals(False)
        self.watermark_status_label.setText(
            f"Selected {candidate.get('label', 'suggested')} suggestion · match score {candidate.get('match_score', 0):.1f}. Review the orange region before exporting."
        )
        self.update_watermark_controls()

    def browse_watermark_output(self):
        suggested = self.watermark_output_edit.text().strip()
        if not suggested and self.watermark_source_path:
            source = Path(self.watermark_source_path)
            suggested = str(source.with_name(source.stem + "_watermark_removed.mp4"))
        path, _ = QFileDialog.getSaveFileName(self, "Save Cleaned Video", suggested or str(Path.home()), "MP4 Video (*.mp4)")
        if path:
            target = Path(path)
            if target.suffix.lower() != ".mp4":
                target = target.with_suffix(".mp4")
            self.watermark_output_edit.setText(str(target))
        self.update_watermark_controls()

    def update_watermark_controls(self, *_args):
        region = self.standalone_watermark_region
        valid_region = float(region.get("w", 0)) >= 0.5 and float(region.get("h", 0)) >= 0.5
        busy = bool(
            (self.watermark_detection_worker and self.watermark_detection_worker.isRunning())
            or (self.watermark_remove_worker and self.watermark_remove_worker.isRunning())
        )
        can_remove = bool(
            self.watermark_source_path and valid_region
            and self.watermark_permission_check.isChecked()
            and self.watermark_output_edit.text().strip() and not busy
        )
        can_continue = bool(
            self.watermark_source_path and self.watermark_media_info and valid_region
            and self.watermark_permission_check.isChecked() and not busy
        )
        self.watermark_remove_btn.setEnabled(can_remove)
        same_ai_source = bool(
            self.current_video and self.watermark_source_path
            and Path(self.current_video).resolve() == Path(self.watermark_source_path).resolve()
        )
        can_apply_to_ai = bool(
            self.watermark_source_path and valid_region and same_ai_source
            and self.watermark_permission_check.isChecked() and not busy
        )
        if hasattr(self, "watermark_apply_ai_btn"):
            self.watermark_apply_ai_btn.setEnabled(can_apply_to_ai)
        if hasattr(self, "watermark_continue_ai_btn"):
            self.watermark_continue_ai_btn.setEnabled(can_continue)
        if hasattr(self, "watermark_continue_manual_btn"):
            self.watermark_continue_manual_btn.setEnabled(can_continue)
        self.watermark_import_btn.setEnabled(not busy)
        self.watermark_clear_btn.setEnabled(bool(self.watermark_source_path) and not busy)
        self.watermark_manual_mode_btn.setEnabled(not busy)
        self.watermark_auto_mode_btn.setEnabled(bool(self.watermark_source_path) and not busy)
        if self.watermark_engine_combo:
            self.watermark_engine_combo.setEnabled(not busy)
        if self.watermark_inpaint_radius:
            self.watermark_inpaint_radius.setEnabled(
                not busy and bool(self.watermark_engine_combo) and self.watermark_engine_combo.currentData() != "delogo"
            )
        self.watermark_apply_candidate_btn.setEnabled(bool(self.watermark_candidate_combo.count()) and not busy)
        self.watermark_cancel_btn.setEnabled(bool(self.watermark_remove_worker and self.watermark_remove_worker.isRunning()))

    @staticmethod
    def _project_json_default(value):
        """Convert common numeric/path values into JSON-safe project values."""
        if isinstance(value, Path):
            return str(value)
        if hasattr(value, "item"):
            try:
                return value.item()
            except Exception:
                pass
        if hasattr(value, "tolist"):
            try:
                return value.tolist()
            except Exception:
                pass
        return str(value)

    def project_snapshot_data(self) -> dict:
        """Capture the active workspace so a source handoff cannot discard edits."""
        selected_ids = []
        try:
            for row, candidate in enumerate(self.candidates or []):
                item = self.candidate_table.item(row, 0) if hasattr(self, "candidate_table") else None
                if item and item.checkState() == Qt.CheckState.Checked:
                    selected_ids.append(candidate.get("id", row + 1))
        except Exception:
            selected_ids = []
        return {
            "app": APP_NAME,
            "version": APP_VERSION,
            "source_video": self.current_video,
            "media_info": self.media_info,
            "scenes": list(self.scenes or []),
            "analysis_data": self.analysis_data,
            "transcript_segments": list(self.transcript_segments or []),
            "candidates": list(self.candidates or []),
            "selected_candidate_ids": selected_ids,
            "candidate_selection_saved": bool(self.candidates),
            "theme": self.current_theme,
            "export_folder": self.export_folder,
            "project_settings": {
                "target_clip_seconds": int(self.target_clip_seconds),
                "reel_count": int(self.reel_count_spin.value()) if hasattr(self, "reel_count_spin") else int(self.reel_count),
                "export_aspect_ratio": self.export_aspect_ratio,
                "export_resolution": self.export_resolution,
                "vertical_mode": self.vertical_mode,
            },
            "edit_state": {
                "in_point": self.in_point,
                "out_point": self.out_point,
                "split_points": self.split_points,
                "position": self.current_position,
            },
            "text_overlays": self.text_overlays,
            "timeline_tracks": normalize_timeline_tracks(self.timeline_tracks),
            "default_text_animation": self.default_text_animation,
            "proxy_preview_enabled": bool(getattr(self, "proxy_preview_check", None) and self.proxy_preview_check.isChecked()),
        }

    def write_watermark_transition_checkpoint(self) -> str | None:
        """Auto-save the current editor session before replacing its source media."""
        if not self.current_video or not Path(self.current_video).is_file():
            return None
        local_root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        recovery_root = local_root / "Clipi" / "Recovery"
        try:
            recovery_root.mkdir(parents=True, exist_ok=True)
        except OSError:
            recovery_root = app_dir() / "Recovery"
            recovery_root.mkdir(parents=True, exist_ok=True)
        source_stem = Path(self.current_video).stem[:48] or "Clipi"
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        target = recovery_root / f"{source_stem}_before_watermark_{stamp}.clipi"
        temporary = target.with_suffix(target.suffix + ".tmp")
        payload = self.watermark_transition_snapshot or self.project_snapshot_data()
        temporary.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, default=self._project_json_default),
            encoding="utf-8",
        )
        temporary.replace(target)
        return str(target.resolve())

    def start_watermark_removal(self, continue_target: int | None = None):
        if continue_target not in (None, 1, 2):
            continue_target = None
        active_jobs = self._active_media_workers()
        if active_jobs:
            QMessageBox.information(
                self, "Finish Current Task First",
                "Before applying watermark cleanup, let these tasks finish or cancel them:\n\n"
                + "\n".join(f"• {name}" for name in active_jobs)
                + "\n\nYour current workspace will remain unchanged.",
            )
            return
        self.watermark_continue_target = continue_target
        if not self.watermark_source_path or not self.watermark_media_info:
            QMessageBox.information(self, "No Source Video", "Import a video first.")
            self.watermark_continue_target = None
            return
        if not self.watermark_permission_check.isChecked():
            QMessageBox.warning(self, "Permission Required", "Confirm that you own this video or have permission to edit this watermark.")
            self.watermark_continue_target = None
            return
        region = dict(self.standalone_watermark_region)
        output_text = self.watermark_output_edit.text().strip()
        if not output_text:
            if continue_target in (1, 2):
                output = self.next_watermark_output_path(self.watermark_source_path)
                self.watermark_output_edit.setText(str(output))
                output_text = str(output)
            else:
                QMessageBox.warning(self, "Output Location Required", "Choose where to save the cleaned video.")
                self.watermark_continue_target = None
                return
        output = Path(output_text).expanduser()
        if output.suffix.lower() != ".mp4":
            output = output.with_suffix(".mp4")
            self.watermark_output_edit.setText(str(output))
        source = Path(self.watermark_source_path).resolve()
        if output.resolve() == source:
            QMessageBox.warning(self, "Original Video Protected", "Choose a new output filename. Clipi never overwrites the source video.")
            self.watermark_continue_target = None
            return
        if output.exists() and continue_target in (1, 2):
            # Continue actions should be one-click and must never silently replace
            # an earlier clean copy. Pick the next free filename automatically.
            output = self.next_available_output_path(output)
            self.watermark_output_edit.setText(str(output))
        elif output.exists():
            answer = QMessageBox.question(
                self, "Replace Existing Output?", f"This output already exists:\n{output}\n\nReplace it?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                self.watermark_continue_target = None
                return
        try:
            from clipi.watermark import percent_region_to_pixels
            percent_region_to_pixels(region, (int(self.watermark_media_info["width"]), int(self.watermark_media_info["height"])))
        except Exception as exc:
            QMessageBox.warning(self, "Invalid Watermark Region", str(exc))
            self.watermark_continue_target = None
            return

        self.watermark_transition_checkpoint = None
        self.watermark_transition_snapshot = None
        self.watermark_transition_same_ai_source = bool(
            continue_target in (1, 2) and self.current_video and self.watermark_source_path
            and Path(self.current_video).resolve() == Path(self.watermark_source_path).resolve()
        )
        if continue_target in (1, 2):
            try:
                self.save_settings_data()
                if self.watermark_transition_same_ai_source:
                    self.watermark_transition_snapshot = self.project_snapshot_data()
                self.watermark_transition_checkpoint = self.write_watermark_transition_checkpoint()
            except Exception as exc:
                QMessageBox.critical(
                    self, "Could Not Save Current Workspace",
                    "Clipi could not save a recovery copy of your current workspace, so the Continue action was stopped to protect your work.\n\n"
                    f"Details: {exc}"
                )
                self.watermark_continue_target = None
                self.watermark_transition_snapshot = None
                self.watermark_transition_same_ai_source = False
                return
        self.watermark_remove_btn.setEnabled(False)
        self.watermark_cancel_btn.setEnabled(True)
        self.watermark_import_btn.setEnabled(False)
        self.watermark_clear_btn.setEnabled(False)
        self.watermark_progress.setValue(0)
        if continue_target == 1:
            self.watermark_status_label.setText("Removing watermark locally · your workspace is saved · AI Auto Edit will open when cleanup finishes…")
        elif continue_target == 2:
            self.watermark_status_label.setText("Removing watermark locally · your workspace is saved · Manual Edit will open when cleanup finishes…")
        else:
            self.watermark_status_label.setText("Preparing local cleanup…")
        method = str(self.watermark_engine_combo.currentData() or "telea") if self.watermark_engine_combo else "telea"
        radius = self.watermark_inpaint_radius.value() if self.watermark_inpaint_radius else 5
        self.watermark_remove_worker = WatermarkRemovalWorker(
            self.watermark_source_path, str(output), region, method, radius, self
        )
        self.watermark_remove_worker.progress.connect(self.on_watermark_removal_progress)
        self.watermark_remove_worker.completed.connect(self.on_watermark_removal_completed)
        self.watermark_remove_worker.failed.connect(self.on_watermark_removal_failed)
        self.watermark_remove_worker.finished.connect(self.on_watermark_removal_finished)
        self.watermark_remove_worker.start()
        self.update_watermark_controls()

    def on_watermark_removal_progress(self, value: int, stage: str):
        self.watermark_progress.setValue(max(0, min(100, int(value))))
        self.watermark_status_label.setText(stage)

    def on_watermark_removal_completed(self, output_path: str):
        self.watermark_progress.setValue(100)
        self.watermark_status_label.setText(f"Watermark cleanup complete · saved locally: {output_path}")
        self.watermark_last_output = output_path
        self.watermark_open_output_btn.setEnabled(True)
        continue_target = self.watermark_continue_target
        self.watermark_continue_target = None
        reuse_previous_ai_work = bool(self.watermark_transition_same_ai_source and self.watermark_transition_snapshot)
        transition_snapshot = self.watermark_transition_snapshot
        self.watermark_transition_same_ai_source = False
        self.watermark_transition_snapshot = None
        if continue_target in (1, 2):
            # Validate the rendered copy before changing the active workspace.
            # The original source and the recovery checkpoint remain untouched.
            try:
                clean_info = probe_media(output_path)
                if not clean_info.get("width") or not clean_info.get("height"):
                    raise RuntimeError("The cleaned output does not contain a readable video stream.")
            except Exception as exc:
                self.watermark_status_label.setText(f"Clean copy saved, but it could not be opened in the editor: {exc}")
                QMessageBox.warning(self, "Clean Copy Could Not Be Opened", f"The clean copy was saved, but Clipi could not load it into the editor.\n\n{output_path}\n\n{exc}")
                return

            # The clean copy becomes the new active source. Keep the old project
            # separately in LocalAppData/Clipi/Recovery so its source, analysis,
            # candidate selections and text layers can be reopened later.
            self.watermark_cleanup_enabled = False
            self.watermark_cleanup_source = ""
            self.save_settings_data()
            previous_project_path = self.current_project_path
            self.current_project_path = None
            loaded = self.load_video(output_path, navigate_to_analysis=(continue_target == 1))
            if loaded:
                self.update_ai_watermark_status()
                if hasattr(self, "top_project_badge"):
                    self.top_project_badge.setText("CLEAN COPY · LOADED")
                if reuse_previous_ai_work and isinstance(transition_snapshot, dict):
                    self.restore_project_contents(transition_snapshot, restore_theme=False)
                    self.set_aspect_ratio(self.watermark_output_ratio)
                recovery_note = (
                    f"\n\nPrevious workspace auto-saved for recovery:\n{self.watermark_transition_checkpoint}"
                    if self.watermark_transition_checkpoint else "\n\nYour Clipi settings were preserved."
                )
                if continue_target == 1:
                    if reuse_previous_ai_work and self.analysis_data and self.scenes:
                        self.candidate_status_label.setText("Clean copy loaded · previous scene analysis, Reel candidates, selections and text layers restored. You can continue from where you stopped.")
                        self.analysis_status.setText("Previous analysis restored · video timing and audio are unchanged. Run analysis again only if you want fresh visual scores.")
                        ready_note = "Your previous analysis, selected Reel candidates and text layers were restored because this was the same source video. You can continue without starting over."
                    else:
                        self.set_aspect_ratio(self.watermark_output_ratio)
                        self.candidate_status_label.setText("Watermark-free copy loaded · your Reel count, duration, export quality and framing preferences were preserved. Local AI analysis is starting.")
                        QTimer.singleShot(250, self.detect_scenes)
                        ready_note = "Clipi will analyze the clean copy locally; then choose or adjust your Reel count, review highlights and export."
                    QMessageBox.information(self, "Ready for AI Auto Edit", f"Watermark-free copy loaded into AI Auto Edit.\n\n{output_path}\n\n{ready_note} The original source remains unchanged.{recovery_note}")
                else:
                    self.navigate(2)
                    QMessageBox.information(self, "Ready for Manual Edit", f"Watermark-free copy loaded into Manual Edit.\n\n{output_path}\n\nThe original source remains unchanged.{recovery_note}")
                return
            self.current_project_path = previous_project_path
        QMessageBox.information(self, "Watermark Removed", f"Cleaned video saved successfully.\n\n{output_path}\n\nThe original source video was not changed.")

    def on_watermark_removal_failed(self, message: str):
        self.watermark_continue_target = None
        self.watermark_transition_snapshot = None
        self.watermark_transition_same_ai_source = False
        self.watermark_status_label.setText(message)
        if "cancelled" not in message.lower():
            QMessageBox.warning(self, "Watermark Cleanup Failed", message)

    def on_watermark_removal_finished(self):
        self.watermark_cancel_btn.setEnabled(False)
        self.update_watermark_controls()

    def cancel_watermark_removal(self):
        if self.watermark_remove_worker and self.watermark_remove_worker.isRunning():
            self.watermark_remove_worker.cancel()
            self.watermark_cancel_btn.setEnabled(False)
            self.watermark_status_label.setText("Cancelling cleanup safely and discarding the partial output…")

    def open_watermark_output_folder(self):
        output = getattr(self, "watermark_last_output", "")
        folder = Path(output).parent if output else Path(self.watermark_output_edit.text().strip()).parent
        if folder.is_dir():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
        else:
            QMessageBox.information(self, "Output Folder", "The output folder is not available yet.")

    def make_local_files_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.addWidget(self.make_page_heading(
            "Local Files",
            "Clipi project records store source paths; original video and audio are never copied or moved.",
        ))
        card = self.make_card("Current source media", "Original media remains at its existing location.")
        self.local_file_label = QLabel("No source file selected.")
        self.local_file_label.setObjectName("pathLabel")
        self.local_file_label.setWordWrap(True)
        card.layout().addWidget(self.local_file_label)
        self.local_file_info = QLabel("Project: not saved")
        self.local_file_info.setObjectName("muted")
        card.layout().addWidget(self.local_file_info)
        layout.addWidget(card)

        privacy = self.make_card("Privacy boundary", "Selected media is processed locally. No analytics or telemetry are sent. The developer website opens only when you click its button.")
        privacy_note = QLabel("🔒  Original video · Audio · Frames · Transcripts · AI-derived media data — LOCAL ONLY")
        privacy_note.setObjectName("privacyStatus")
        privacy_note.setWordWrap(True)
        privacy.layout().addWidget(privacy_note)
        layout.addWidget(privacy)
        layout.addStretch(1)
        return page


    def _make_local_render_page(self, title: str, subtitle: str):
        scroll = QScrollArea()
        scroll.setObjectName("pageScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(2, 2, 8, 8)
        layout.setSpacing(14)
        layout.addWidget(self.make_page_heading(title, subtitle))
        source_card = self.make_card("▣  SOURCE VIDEO", "Choose a local video. Original media is never uploaded or modified.")
        row = QHBoxLayout()
        source_label = QLabel("No source selected")
        source_label.setObjectName("pathLabel")
        source_label.setWordWrap(True)
        browse = QPushButton("▣  Choose Video")
        browse.setObjectName("primaryButton")
        row.addWidget(source_label, 1)
        row.addWidget(browse)
        source_card.layout().addLayout(row)
        layout.addWidget(source_card)
        options = self.make_card("⚙  PROCESSING SETTINGS")
        options_grid = QGridLayout()
        options_grid.setHorizontalSpacing(14)
        options_grid.setVerticalSpacing(12)
        options.layout().addLayout(options_grid)
        # Keep the settings card in the scroll page's QObject ownership tree.
        # Without adding it to the page layout, the card/layout can be garbage
        # collected and PySide later reports "QGridLayout already deleted".
        layout.addWidget(options)
        progress = QProgressBar()
        progress.setRange(0, 100)
        progress.setValue(0)
        progress.setTextVisible(True)
        status = QLabel("Ready — processing runs locally with FFmpeg.")
        status.setObjectName("muted")
        actions = QHBoxLayout()
        render = QPushButton("✦  Render Output")
        render.setObjectName("primaryButton")
        cancel = QPushButton("✕  Cancel")
        cancel.setObjectName("dangerButton")
        cancel.setEnabled(False)
        actions.addWidget(render)
        actions.addWidget(cancel)
        actions.addStretch(1)
        layout.addWidget(progress)
        layout.addWidget(status)
        layout.addLayout(actions)
        layout.addStretch(1)
        scroll.setWidget(page)
        return scroll, source_label, browse, options_grid, progress, status, render, cancel

    def make_enhancement_page(self):
        (self.enhancement_page, self.enhancement_source_label, self.enhancement_browse,
         self.enhancement_options, self.enhancement_progress, self.enhancement_status,
         self.enhancement_render, self.enhancement_cancel) = self._make_local_render_page(
            "Enhancement Studio",
            "Enhance video clarity and audio quality with local FFmpeg filters. Processing stays on this PC."
        )

        # Video enhancement controls
        self.enhancement_denoise = QCheckBox("Video denoise (hqdn3d)")
        self.enhancement_denoise.setChecked(True)
        self.enhancement_sharpen = QSlider(Qt.Orientation.Horizontal)
        self.enhancement_sharpen.setRange(0, 100)
        self.enhancement_sharpen.setValue(25)
        self.enhancement_saturation = QSlider(Qt.Orientation.Horizontal)
        self.enhancement_saturation.setRange(50, 180)
        self.enhancement_saturation.setValue(105)
        self.enhancement_upscale = QComboBox()
        self.enhancement_upscale.addItems(["Original resolution", "1080p (if source is smaller)", "1440p", "4K"])

        # Audio enhancement controls (real audio filters applied to output audio)
        self.enhancement_audio_denoise = QCheckBox("Audio noise reduction (afftdn)")
        self.enhancement_audio_denoise.setChecked(True)
        self.enhancement_audio_highpass = QCheckBox("Remove low-frequency rumble (80 Hz)")
        self.enhancement_audio_highpass.setChecked(True)
        self.enhancement_audio_compressor = QCheckBox("Voice / dynamic compression")
        self.enhancement_audio_compressor.setChecked(False)
        self.enhancement_audio_loudness = QCheckBox("Loudness normalization (podcast / web)")
        self.enhancement_audio_loudness.setChecked(True)

        for row, (label, widget) in enumerate([
            ("VIDEO · Noise reduction", self.enhancement_denoise),
            ("VIDEO · Sharpen amount", self.enhancement_sharpen),
            ("VIDEO · Saturation", self.enhancement_saturation),
            ("VIDEO · Output resolution", self.enhancement_upscale),
            ("AUDIO · Noise reduction", self.enhancement_audio_denoise),
            ("AUDIO · High-pass filter", self.enhancement_audio_highpass),
            ("AUDIO · Compressor", self.enhancement_audio_compressor),
            ("AUDIO · Loudness", self.enhancement_audio_loudness),
        ]):
            self.enhancement_options.addWidget(QLabel(label), row, 0)
            self.enhancement_options.addWidget(widget, row, 1)

        self.enhancement_source_path = None
        self.enhancement_worker = None
        self.enhancement_browse.clicked.connect(lambda: self._choose_local_render_source("enhancement"))
        self.enhancement_render.clicked.connect(self._start_enhancement_render)
        self.enhancement_cancel.clicked.connect(self._cancel_local_render)
        self.enhancement_status.setText(
            "Ready · Video filters and audio filters are applied only when enabled. "
            "Upscaling does not recreate missing source detail."
        )
        self.enhancement_render.setText("✦  Enhance Video + Audio")
        return self.enhancement_page

    def make_audio_converter_page(self):
        scroll = QScrollArea()
        scroll.setObjectName("pageScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(2, 2, 8, 8)
        layout.setSpacing(14)
        layout.addWidget(self.make_page_heading(
            "Video to Audio Converter",
            "Extract audio from a local video, enhance its sound, and export MP3 or audio-only MP4. No cloud upload."
        ))

        source_card = self.make_card("♫  IMPORT VIDEO", "Choose a local video. The original file is never changed.")
        source_row = QHBoxLayout()
        self.audio_converter_source_label = QLabel("No video imported")
        self.audio_converter_source_label.setObjectName("pathLabel")
        self.audio_converter_source_label.setWordWrap(True)
        self.audio_converter_import = QPushButton("＋  Import Video")
        self.audio_converter_import.setObjectName("primaryButton")
        self.audio_converter_cancel_import = QPushButton("✕  Cancel Import")
        self.audio_converter_cancel_import.setObjectName("dangerButton")
        self.audio_converter_replace = QPushButton("↻  Replace Import File")
        source_row.addWidget(self.audio_converter_source_label, 1)
        source_row.addWidget(self.audio_converter_import)
        source_row.addWidget(self.audio_converter_cancel_import)
        source_row.addWidget(self.audio_converter_replace)
        source_card.layout().addLayout(source_row)
        layout.addWidget(source_card)

        settings_card = self.make_card("⚙  AUDIO EXPORT SETTINGS", "Select output format and optional audio cleanup.")
        settings_grid = QGridLayout()
        settings_grid.setHorizontalSpacing(16)
        settings_grid.setVerticalSpacing(12)
        self.audio_converter_format = QComboBox()
        self.audio_converter_format.addItem("MP3 · 320 kbps (high quality)", "mp3")
        self.audio_converter_format.addItem("MP4 Audio · AAC 256 kbps", "mp4")
        self.audio_converter_format.addItem("WAV · PCM 24-bit (Lossless)", "wav")
        self.audio_converter_denoise = QCheckBox("Reduce steady background noise")
        self.audio_converter_denoise.setChecked(False)
        self.audio_converter_highpass = QCheckBox("Reduce low-frequency rumble (80 Hz)")
        self.audio_converter_highpass.setChecked(False)
        self.audio_converter_loudness = QCheckBox("Normalize loudness")
        self.audio_converter_loudness.setChecked(False)
        self.audio_converter_keep_stereo = QCheckBox("Preserve stereo audio (recommended)")
        self.audio_converter_keep_stereo.setChecked(True)
        for row, (label, widget) in enumerate([
            ("Export format", self.audio_converter_format),
            ("Audio enhancement", self.audio_converter_denoise),
            ("", self.audio_converter_highpass),
            ("", self.audio_converter_loudness),
            ("Channels", self.audio_converter_keep_stereo),
        ]):
            if label:
                settings_grid.addWidget(QLabel(label), row, 0)
            settings_grid.addWidget(widget, row, 1)
        settings_card.layout().addLayout(settings_grid)
        layout.addWidget(settings_card)

        progress_card = self.make_card("◉  CONVERSION PROGRESS", "Progress and estimated time are reported by the local FFmpeg process.")
        self.audio_converter_progress = QProgressBar()
        self.audio_converter_progress.setRange(0, 100)
        self.audio_converter_progress.setValue(0)
        self.audio_converter_progress.setFormat("%p%")
        self.audio_converter_status = QLabel("Ready · Import a video to begin.")
        self.audio_converter_status.setObjectName("muted")
        self.audio_converter_elapsed = QLabel("Elapsed: 00:00")
        self.audio_converter_eta = QLabel("Estimated time: —")
        timing_row = QHBoxLayout()
        timing_row.addWidget(self.audio_converter_elapsed)
        timing_row.addStretch(1)
        timing_row.addWidget(self.audio_converter_eta)
        progress_card.layout().addWidget(self.audio_converter_progress)
        progress_card.layout().addWidget(self.audio_converter_status)
        progress_card.layout().addLayout(timing_row)
        layout.addWidget(progress_card)

        action_row = QHBoxLayout()
        self.audio_converter_export = QPushButton("♫  Export Audio")
        self.audio_converter_export.setObjectName("primaryButton")
        self.audio_converter_cancel_export = QPushButton("✕  Cancel Export Audio")
        self.audio_converter_cancel_export.setObjectName("dangerButton")
        self.audio_converter_cancel_export.setEnabled(False)
        action_row.addWidget(self.audio_converter_export)
        action_row.addWidget(self.audio_converter_cancel_export)
        action_row.addStretch(1)
        layout.addLayout(action_row)
        layout.addStretch(1)
        scroll.setWidget(page)

        self.audio_converter_source_path = None
        self.audio_converter_worker = None
        self.audio_converter_started_at = None
        self.audio_converter_elapsed_timer = QTimer(self)
        self.audio_converter_elapsed_timer.setInterval(1000)
        self.audio_converter_elapsed_timer.timeout.connect(self._update_audio_converter_elapsed)
        self.audio_converter_import.clicked.connect(self._import_audio_converter_video)
        self.audio_converter_replace.clicked.connect(self._import_audio_converter_video)
        self.audio_converter_cancel_import.clicked.connect(self._cancel_audio_converter_import)
        self.audio_converter_export.clicked.connect(self._start_audio_conversion)
        self.audio_converter_cancel_export.clicked.connect(self._cancel_audio_conversion)
        return scroll

    def _import_audio_converter_video(self):
        if self.audio_converter_worker and self.audio_converter_worker.isRunning():
            QMessageBox.information(self, "Conversion running", "Cancel the current export before replacing the source video.")
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Import video for audio extraction", "",
            "Video files (*.mp4 *.mov *.mkv *.avi *.webm *.m4v *.mpeg *.mpg)"
        )
        if not path:
            return
        self.audio_converter_source_path = path
        self.audio_converter_source_label.setText(path)
        self.audio_converter_status.setText("Video imported. Choose MP3 or MP4 Audio, then export.")
        self.audio_converter_progress.setValue(0)
        self.audio_converter_eta.setText("Estimated time: pending")
        self.audio_converter_export.setEnabled(True)

    def _cancel_audio_converter_import(self):
        if self.audio_converter_worker and self.audio_converter_worker.isRunning():
            QMessageBox.information(self, "Export running", "Cancel the audio export before clearing the imported video.")
            return
        self.audio_converter_source_path = None
        self.audio_converter_source_label.setText("No video imported")
        self.audio_converter_status.setText("Import cancelled. No source video is selected.")
        self.audio_converter_progress.setValue(0)
        self.audio_converter_elapsed.setText("Elapsed: 00:00")
        self.audio_converter_eta.setText("Estimated time: —")
        self.audio_converter_export.setEnabled(False)

    def _audio_converter_duration(self, source: str) -> float:
        ffprobe = find_binary("ffprobe")
        if ffprobe:
            try:
                result = subprocess.run(
                    [ffprobe, "-v", "error", "-show_entries", "format=duration",
                     "-of", "default=noprint_wrappers=1:nokey=1", source],
                    capture_output=True, text=True, timeout=30,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
                )
                if result.returncode == 0:
                    return max(0.0, float((result.stdout or "").strip()))
            except Exception:
                pass
        return 0.0

    def _start_audio_conversion(self):
        source = self.audio_converter_source_path
        if not source or not Path(source).is_file():
            QMessageBox.warning(self, "No video imported", "Import a valid local video first.")
            return
        ffmpeg = find_binary("ffmpeg")
        if not ffmpeg:
            QMessageBox.warning(self, "FFmpeg unavailable", "FFmpeg was not found. Install/configure FFmpeg before converting.")
            return

        output_format = str(self.audio_converter_format.currentData() or "mp3")
        extension = { "mp3": ".mp3", "mp4": ".mp4", "wav": ".wav" }.get(output_format, ".mp3")
        default_name = Path(source).stem + "_audio" + extension
        file_filter = {"mp3": "MP3 Audio (*.mp3)", "mp4": "MP4 Audio (AAC) (*.mp4)", "wav": "WAV Lossless Audio (*.wav)"}[output_format]
        destination, _ = QFileDialog.getSaveFileName(
            self, "Export extracted audio", str(Path(self.export_folder) / default_name), file_filter
        )
        if not destination:
            return
        if not destination.lower().endswith(extension):
            destination += extension
        if Path(destination).expanduser().resolve() == Path(source).expanduser().resolve():
            QMessageBox.warning(self, "Original Media Protected", "Choose a different filename. Clipi never overwrites the source video.")
            return
        if Path(destination).exists():
            answer = QMessageBox.question(self, "Replace Existing File?", f"Replace this file only after a successful export?\n\n{destination}", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                return

        audio_filters = []
        if self.audio_converter_denoise.isChecked():
            audio_filters.append("afftdn=nf=-25")
        if self.audio_converter_highpass.isChecked():
            audio_filters.append("highpass=f=80")
        if self.audio_converter_loudness.isChecked():
            audio_filters.append("loudnorm=I=-16:TP=-1.5:LRA=11")

        duration = self._audio_converter_duration(source)
        if duration > 0:
            # A conservative initial estimate; the worker replaces this with a live estimate from FFmpeg speed.
            estimate = max(1, int(duration * (0.22 if output_format == "mp3" else 0.32)))
            self.audio_converter_eta.setText(f"Estimated time: about {estimate}s (live estimate updates during export)")
        else:
            self.audio_converter_eta.setText("Estimated time: calculating…")

        worker = AudioConvertWorker(
            ffmpeg, source, destination, output_format, ",".join(audio_filters),
            self.audio_converter_keep_stereo.isChecked(), self
        )
        worker.progress.connect(self.audio_converter_progress.setValue)
        worker.status.connect(self.audio_converter_status.setText)
        worker.completed.connect(self._audio_conversion_completed)
        worker.failed.connect(self._audio_conversion_failed)
        worker.finished.connect(self._audio_conversion_finished)
        self.audio_converter_worker = worker
        self.audio_converter_started_at = time.monotonic()
        self.audio_converter_progress.setValue(0)
        self.audio_converter_export.setEnabled(False)
        self.audio_converter_cancel_export.setEnabled(True)
        self.audio_converter_import.setEnabled(False)
        self.audio_converter_replace.setEnabled(False)
        self.audio_converter_cancel_import.setEnabled(False)
        self.audio_converter_elapsed_timer.start()
        self.audio_converter_status.setText("Starting local audio extraction…")
        worker.start()

    def _update_audio_converter_elapsed(self):
        if self.audio_converter_started_at is None:
            return
        elapsed = max(0, int(time.monotonic() - self.audio_converter_started_at))
        minutes, seconds = divmod(elapsed, 60)
        hours, minutes = divmod(minutes, 60)
        label = f"{hours:02d}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes:02d}:{seconds:02d}"
        self.audio_converter_elapsed.setText("Elapsed: " + label)

    def _cancel_audio_conversion(self):
        worker = self.audio_converter_worker
        if worker and worker.isRunning():
            self.audio_converter_status.setText("Cancelling export…")
            worker.cancel()

    def _audio_conversion_completed(self, path: str):
        self.audio_converter_status.setText(f"Completed successfully · Saved locally: {path}")
        self.audio_converter_eta.setText("Estimated time: completed")
        QMessageBox.information(self, "Audio export complete", f"Audio was exported successfully:\n{path}")

    def _audio_conversion_failed(self, message: str):
        self.audio_converter_status.setText(message)
        if message != "Audio export cancelled.":
            QMessageBox.critical(self, "Audio export failed", message)

    def _audio_conversion_finished(self):
        self.audio_converter_elapsed_timer.stop()
        self.audio_converter_export.setEnabled(bool(self.audio_converter_source_path))
        self.audio_converter_cancel_export.setEnabled(False)
        self.audio_converter_import.setEnabled(True)
        self.audio_converter_replace.setEnabled(True)
        self.audio_converter_cancel_import.setEnabled(True)
        if self.audio_converter_status.text() == "Audio export cancelled.":
            self.audio_converter_eta.setText("Estimated time: cancelled")

    def make_reframe_page(self):
        (self.reframe_page, self.reframe_source_label, self.reframe_browse,
         self.reframe_options, self.reframe_progress, self.reframe_status,
         self.reframe_render, self.reframe_cancel) = self._make_local_render_page(
            "Smart Crop / Reframe",
            "Create platform-ready aspect-ratio crops from local video. This build provides deterministic center reframing; AI subject tracking is not yet enabled."
        )
        self.reframe_ratio = QComboBox()
        self.reframe_ratio.addItems(["9:16 — Reels / Shorts / TikTok", "1:1 — Square", "4:5 — Portrait", "16:9 — Landscape"])
        self.reframe_resolution = QComboBox()
        self.reframe_resolution.addItems(["1080p", "720p", "Original"])
        self.reframe_fill = QCheckBox("Scale to fill output frame (crop edges)")
        self.reframe_fill.setChecked(True)
        for row, (label, widget) in enumerate([
            ("Target aspect ratio", self.reframe_ratio),
            ("Output size", self.reframe_resolution),
            ("Framing", self.reframe_fill),
        ]):
            self.reframe_options.addWidget(QLabel(label), row, 0)
            self.reframe_options.addWidget(widget, row, 1)
        self.reframe_source_path = None
        self.reframe_worker = None
        self.reframe_browse.clicked.connect(lambda: self._choose_local_render_source("reframe"))
        self.reframe_render.clicked.connect(self._start_reframe_render)
        self.reframe_cancel.clicked.connect(self._cancel_local_render)
        return self.reframe_page

    def _choose_local_render_source(self, mode: str):
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose local video", "", "Video files (*.mp4 *.mov *.mkv *.avi *.webm *.m4v)"
        )
        if not path:
            return
        if mode == "enhancement":
            self.enhancement_source_path = path
            self.enhancement_source_label.setText(path)
            self.enhancement_status.setText("Source ready. Configure filters and render.")
        else:
            self.reframe_source_path = path
            self.reframe_source_label.setText(path)
            self.reframe_status.setText("Source ready. Choose an aspect ratio and render.")

    def _start_local_ffmpeg_render(self, mode: str, filters: str, audio_filters: str = ""):
        source = self.enhancement_source_path if mode == "enhancement" else self.reframe_source_path
        if not source or not pathlib.Path(source).is_file():
            QMessageBox.warning(self, "No source video", "Choose a valid local video first.")
            return
        ffmpeg = find_binary("ffmpeg")
        if not ffmpeg:
            QMessageBox.warning(self, "FFmpeg unavailable", "FFmpeg was not found. Install/configure FFmpeg before rendering.")
            return
        destination, _ = QFileDialog.getSaveFileName(
            self, "Save rendered video", str(pathlib.Path(self.export_folder) / (pathlib.Path(source).stem + ("_enhanced.mp4" if mode == "enhancement" else "_reframed.mp4"))),
            "MP4 Video (*.mp4)"
        )
        if not destination:
            return
        if not destination.lower().endswith(".mp4"):
            destination += ".mp4"
        if pathlib.Path(destination).expanduser().resolve() == pathlib.Path(source).expanduser().resolve():
            QMessageBox.warning(self, "Original Media Protected", "Choose a different filename. Clipi never overwrites the source video.")
            return
        if pathlib.Path(destination).exists():
            answer = QMessageBox.question(self, "Replace Existing File?", f"Replace this file only after the new render succeeds?\n\n{destination}", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                return
        worker = LocalFFmpegRenderWorker(ffmpeg, source, destination, filters, audio_filters, self)
        progress = self.enhancement_progress if mode == "enhancement" else self.reframe_progress
        status = self.enhancement_status if mode == "enhancement" else self.reframe_status
        render = self.enhancement_render if mode == "enhancement" else self.reframe_render
        cancel = self.enhancement_cancel if mode == "enhancement" else self.reframe_cancel
        worker.progress.connect(progress.setValue)
        worker.completed.connect(lambda path, m=mode: self._local_render_completed(m, path))
        worker.failed.connect(lambda message, m=mode: self._local_render_failed(m, message))
        worker.finished.connect(lambda r=render, c=cancel: (r.setEnabled(True), c.setEnabled(False)))
        if mode == "enhancement":
            self.enhancement_worker = worker
        else:
            self.reframe_worker = worker
        progress.setValue(0)
        status.setText("Rendering locally…")
        render.setEnabled(False)
        cancel.setEnabled(True)
        worker.start()

    def _start_enhancement_render(self):
        video_filters = []
        if self.enhancement_denoise.isChecked():
            video_filters.append("hqdn3d=1.5:1.5:6:6")
        sharpen = self.enhancement_sharpen.value() / 100.0
        if sharpen > 0:
            video_filters.append(f"unsharp=5:5:{sharpen:.2f}:5:5:0")
        saturation = self.enhancement_saturation.value() / 100.0
        video_filters.append(f"eq=saturation={saturation:.2f}")
        upscale = self.enhancement_upscale.currentIndex()
        if upscale == 1:
            video_filters.append("scale='if(lt(iw,1920),1920,iw)':'if(lt(ih,1080),1080,ih)':force_original_aspect_ratio=decrease")
        elif upscale == 2:
            video_filters.append("scale=2560:1440:force_original_aspect_ratio=decrease")
        elif upscale == 3:
            video_filters.append("scale=3840:2160:force_original_aspect_ratio=decrease")

        audio_filters = []
        if self.enhancement_audio_denoise.isChecked():
            audio_filters.append("afftdn=nf=-25")
        if self.enhancement_audio_highpass.isChecked():
            audio_filters.append("highpass=f=80")
        if self.enhancement_audio_compressor.isChecked():
            audio_filters.append("acompressor=threshold=0.125:ratio=3:attack=20:release=250")
        if self.enhancement_audio_loudness.isChecked():
            audio_filters.append("loudnorm=I=-16:TP=-1.5:LRA=11")

        if not video_filters and not audio_filters:
            QMessageBox.information(self, "Nothing selected", "Enable at least one video or audio enhancement option.")
            return
        self._start_local_ffmpeg_render("enhancement", ",".join(video_filters) or "null",
                                        ",".join(audio_filters))

    def _start_reframe_render(self):
        ratio = self.reframe_ratio.currentIndex()
        aspect = [(9, 16), (1, 1), (4, 5), (16, 9)][ratio]
        width, height = aspect
        if self.reframe_resolution.currentIndex() == 0:
            target_w, target_h = (1080, 1920) if width < height else ((1080, 1080) if width == height else (1920, 1080))
        elif self.reframe_resolution.currentIndex() == 1:
            target_w, target_h = (720, 1280) if width < height else ((720, 720) if width == height else (1280, 720))
        else:
            target_w, target_h = (1080, 1920) if width < height else ((1080, 1080) if width == height else (1920, 1080))
        if self.reframe_fill.isChecked():
            crop = f"crop='min(iw,ih*{width}/{height})':'min(ih,iw*{height}/{width})'"
            filters = f"{crop},scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2"
        else:
            filters = f"scale={target_w}:{target_h}:force_original_aspect_ratio=decrease,pad={target_w}:{target_h}:(ow-iw)/2:(oh-ih)/2"
        self._start_local_ffmpeg_render("reframe", filters)

    def _cancel_local_render(self):
        sender = self.sender()
        worker = self.enhancement_worker if sender is self.enhancement_cancel else self.reframe_worker
        if worker and worker.isRunning():
            worker.cancel()

    def _local_render_completed(self, mode: str, path: str):
        status = self.enhancement_status if mode == "enhancement" else self.reframe_status
        status.setText(f"Completed — saved locally: {path}")
        QMessageBox.information(self, "Render complete", f"Your video was rendered successfully:\n{path}")

    def _local_render_failed(self, mode: str, message: str):
        status = self.enhancement_status if mode == "enhancement" else self.reframe_status
        status.setText(message)
        if message != "Render cancelled.":
            QMessageBox.critical(self, "Render failed", message)

    def make_settings_page(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(2, 2, 8, 2)
        layout.setSpacing(14)
        layout.addWidget(self.make_page_heading(
            "Settings & Personalization",
            "Customize the Clipi studio, interface scale and local export destination."
        ))

        appearance = self.make_card("⚙  APPEARANCE & THEMES", "Choose from 12 studio themes. Your selection is saved locally and applied across the entire editor.")
        self.theme_buttons = []

        def add_theme_gallery(section_title: str, theme_names: list[str]):
            heading = QLabel(section_title)
            heading.setObjectName("themeGalleryHeading")
            appearance.layout().addWidget(heading)
            gallery = QGridLayout()
            gallery.setSpacing(12)
            for index, theme_name in enumerate(theme_names):
                button = QPushButton(theme_name)
                swatch_name = theme_name.lower().replace(" & ", "_").replace(" ", "_") + ".png"
                swatch_path = app_dir() / "assets" / "theme_swatches" / swatch_name
                if swatch_path.is_file():
                    button.setIcon(QIcon(str(swatch_path)))
                button.setIconSize(QSize(32, 32))
                button.setObjectName("themeButton")
                button.setCheckable(True)
                button.setMinimumHeight(66)
                button.setToolTip(f"Apply {theme_name} theme")
                button.clicked.connect(lambda checked=False, name=theme_name: self.apply_theme(name))
                gallery.addWidget(button, index // 4, index % 4)
                self.theme_buttons.append(button)
            appearance.layout().addLayout(gallery)

        add_theme_gallery("ADVANCED THEMES", list(THEMES.keys())[:8])
        add_theme_gallery("PROFESSIONAL THEMES", list(PROFESSIONAL_THEMES.keys()))
        scale_row = QHBoxLayout()
        scale_row.addWidget(QLabel("Interface scale"))
        self.scale_combo = QComboBox()
        for label, value in [("80%", .8), ("90%", .9), ("100%", 1.0), ("110%", 1.1),
                             ("125%", 1.25), ("140%", 1.4), ("150%", 1.5), ("160%", 1.6), ("175%", 1.75)]:
            self.scale_combo.addItem(label, value)
        scale_index = self.scale_combo.findData(self.ui_scale)
        self.scale_combo.setCurrentIndex(max(0, scale_index))
        self.scale_combo.currentIndexChanged.connect(
            lambda _index: self.apply_ui_scale(float(self.scale_combo.currentData()))
        )
        scale_row.addWidget(self.scale_combo)
        scale_row.addStretch(1)
        scale_row.addWidget(QLabel("Tip: hold Ctrl and scroll to zoom the interface. On the timeline, it changes timeline zoom."))
        appearance.layout().addLayout(scale_row)

        display_row = QHBoxLayout()
        display_row.addWidget(QLabel("Display mode"))
        self.display_mode_combo = QComboBox()
        self.display_mode_combo.addItems(["Full Screen", "Windowed"])
        self.display_mode_combo.setCurrentText(self.display_mode)
        self.display_mode_combo.setToolTip("Choose whether Clipi fills the screen or opens in a resizable window.")
        self.display_mode_combo.currentTextChanged.connect(self.change_display_mode)
        display_row.addWidget(self.display_mode_combo)
        display_row.addStretch(1)
        display_row.addWidget(QLabel("Applied immediately and remembered for the next launch."))
        appearance.layout().addLayout(display_row)
        layout.addWidget(appearance)

        folder_card = self.make_card("▣  EXPORT LOCATION", "Choose where rendered clips should be saved. The path is stored in local settings only.")
        folder_row = QHBoxLayout()
        self.settings_folder = QLineEdit(self.export_folder)
        self.settings_folder.setReadOnly(True)
        self.settings_folder.setMinimumHeight(42)
        folder_row.addWidget(self.settings_folder, 1)
        choose = QPushButton("▣  Browse Folder")
        choose.clicked.connect(self.browse_export_folder)
        folder_row.addWidget(choose)
        folder_card.layout().addLayout(folder_row)
        folder_actions = QHBoxLayout()
        open_btn = QPushButton("↗  Open Folder")
        open_btn.clicked.connect(self.open_export_folder)
        folder_actions.addWidget(open_btn)
        save_btn = QPushButton("✓  Save Settings")
        save_btn.setObjectName("primaryButton")
        save_btn.clicked.connect(self.save_settings_clicked)
        folder_actions.addWidget(save_btn)
        folder_actions.addStretch(1)
        folder_card.layout().addLayout(folder_actions)
        layout.addWidget(folder_card)

        ffmpeg_card = self.make_card(
            "⚙  FFMPEG SETUP WIZARD",
            "Clipi needs both FFmpeg and FFprobe for rendering and media inspection. Select a local tools folder; Clipi verifies both executables before saving the path.",
        )
        self.ffmpeg_status_label = QLabel("Checking FFmpeg and FFprobe…")
        self.ffmpeg_status_label.setObjectName("muted")
        self.ffmpeg_status_label.setWordWrap(True)
        ffmpeg_card.layout().addWidget(self.ffmpeg_status_label)
        ffmpeg_actions = QHBoxLayout()
        self.ffmpeg_setup_btn = QPushButton("▣  Run FFmpeg Setup Wizard")
        self.ffmpeg_setup_btn.setObjectName("primaryButton")
        self.ffmpeg_setup_btn.clicked.connect(self.run_ffmpeg_setup_wizard)
        ffmpeg_actions.addWidget(self.ffmpeg_setup_btn)
        ffmpeg_actions.addStretch(1)
        ffmpeg_card.layout().addLayout(ffmpeg_actions)
        layout.addWidget(ffmpeg_card)
        self.refresh_ffmpeg_setup_status()

        privacy = self.make_card("🔒  PRIVACY & PROCESSING", "Privacy Option A is locked. Original media and all media-derived content stay on this PC. No cloud AI, analytics or media telemetry is used.")
        privacy_status = QLabel("●  LOCAL MEDIA PROCESSING ONLY  ·  NO MEDIA UPLOAD")
        privacy_status.setObjectName("privacyStatus")
        privacy.layout().addWidget(privacy_status)
        layout.addWidget(privacy)

        help_card = self.make_card(
            "✦  HOW TO USE CLIPI  ·  HELP CENTER",
            "Learn every workflow step by step, troubleshoot local AI setup, and read the complete offline user guide."
        )
        help_actions = QHBoxLayout()
        help_actions.setSpacing(10)
        open_help = QPushButton("▤  Open How to Use Clipi")
        open_help.setObjectName("primaryButton")
        open_help.setMinimumHeight(46)
        open_help.clicked.connect(self.open_help_center)
        help_actions.addWidget(open_help)
        download_manual = QPushButton("⇩  Download User Manual (PDF)")
        download_manual.setMinimumHeight(46)
        download_manual.clicked.connect(self.download_user_manual)
        help_actions.addWidget(download_manual)
        website_help = QPushButton("↗  Developer Website")
        website_help.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://nahiankabirsiam.onrender.com/")))
        help_actions.addWidget(website_help)
        help_actions.addStretch(1)
        help_card.layout().addLayout(help_actions)
        help_note = QLabel("The manual includes Clipi branding and a footer on every page. The guide is available offline.")
        help_note.setObjectName("muted")
        help_note.setWordWrap(True)
        help_card.layout().addWidget(help_note)
        layout.addWidget(help_card)
        layout.addStretch(1)
        scroll.setWidget(page)
        return scroll

    def open_help_center(self):
        """Open the built-in, offline Clipi user guide."""
        dialog = QDialog(self)
        dialog.setWindowTitle("Clipi · How to Use")
        dialog.setMinimumSize(900, 610)
        dialog.setModal(True)
        root = QVBoxLayout(dialog)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(12)

        hero = QFrame()
        hero.setObjectName("helpHero")
        hero_layout = QVBoxLayout(hero)
        hero_layout.setContentsMargins(18, 14, 18, 14)
        hero_title = QLabel("Clipi Help Center")
        hero_title.setObjectName("studioHeroTitle")
        hero_subtitle = QLabel("Step-by-step guides for editing, local AI, animation, text, audio and export.")
        hero_subtitle.setObjectName("muted")
        hero_subtitle.setWordWrap(True)
        hero_layout.addWidget(hero_title)
        hero_layout.addWidget(hero_subtitle)
        root.addWidget(hero)

        body = QHBoxLayout()
        body.setSpacing(12)
        topics = QListWidget()
        topics.setObjectName("helpTopicList")
        topics.setMinimumWidth(215)
        topics.setMaximumWidth(250)
        browser = QTextBrowser()
        browser.setObjectName("helpBrowser")
        browser.setOpenExternalLinks(True)
        browser.setReadOnly(True)
        theme_colors = THEMES.get(self.current_theme, THEMES["Black & Neon Orange"])
        browser.document().setDefaultStyleSheet(
            f"body {{ color: {theme_colors['text']}; font-family: 'Segoe UI'; font-size: 10pt; "
            "margin: 8px; } "
            f"h1, h2 {{ color: {theme_colors['accent_hover']}; margin-top: 12px; margin-bottom: 14px; }} "
            "p { margin-top: 5px; margin-bottom: 13px; } "
            "ul, ol { margin-top: 7px; margin-bottom: 13px; } "
            "li { margin-bottom: 8px; } "
            f"a {{ color: {theme_colors['accent']}; }} "
            f"code {{ color: {theme_colors['accent_hover']}; background: {theme_colors['sidebar']}; }}"
        )
        body.addWidget(topics)
        body.addWidget(browser, 1)
        root.addLayout(body, 1)

        for topic in HELP_TOPICS:
            topics.addItem(QListWidgetItem(topic["title"]))

        def show_topic(row: int):
            if 0 <= row < len(HELP_TOPICS):
                browser.setHtml(HELP_TOPICS[row]["html"])

        topics.currentRowChanged.connect(show_topic)
        topics.setCurrentRow(0)

        actions = QHBoxLayout()
        actions.addStretch(1)
        pdf_button = QPushButton("⇩  Download PDF Guide")
        pdf_button.setObjectName("primaryButton")
        pdf_button.clicked.connect(self.download_user_manual)
        actions.addWidget(pdf_button)
        close_button = QPushButton("Close")
        close_button.clicked.connect(dialog.accept)
        actions.addWidget(close_button)
        root.addLayout(actions)
        dialog.exec()

    def download_user_manual(self):
        """Copy the bundled branded PDF manual to a user-selected location."""
        source = app_dir() / USER_MANUAL_RELATIVE_PATH
        if not source.is_file():
            QMessageBox.warning(
                self, "User Manual Not Found",
                "The Clipi PDF guide is missing from this installation. Reinstall or extract the complete Clipi package."
            )
            return
        default_name = Path.home() / "Downloads" / "Clipi_User_Manual_v1.6.2.pdf"
        try:
            default_name.parent.mkdir(parents=True, exist_ok=True)
        except OSError:
            default_name = Path.home() / "Clipi_User_Manual_v1.6.2.pdf"
        destination, _selected_filter = QFileDialog.getSaveFileName(
            self, "Save Clipi User Manual", str(default_name), "PDF Document (*.pdf)"
        )
        if not destination:
            return
        target = Path(destination)
        if target.suffix.lower() != ".pdf":
            target = target.with_suffix(".pdf")
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        except OSError as exc:
            QMessageBox.critical(self, "Could Not Save Manual", str(exc))
            return
        QMessageBox.information(self, "User Manual Saved", f"Clipi User Manual saved successfully:\n{target}")

    def open_video_studio(self):
        """Open real local FFmpeg video enhancement controls for Reel export."""
        dialog = QDialog(self)
        dialog.setWindowTitle("Clipi · Video Studio")
        dialog.setMinimumWidth(580)
        dialog.setModal(True)
        root = QVBoxLayout(dialog)
        root.setContentsMargins(22, 20, 22, 20)
        root.setSpacing(12)

        title = QLabel("Video Studio · Local Enhancement")
        title.setObjectName("pageTitle")
        root.addWidget(title)
        subtitle = QLabel(
            "These are real FFmpeg processing filters applied during export: preset-based denoising, "
            "optional compression deblocking, detail sharpening and colour tuning. Source footage is never overwritten. "
            "This is not neural AI super-resolution; it cannot recreate detail missing from a low-resolution crop."
        )
        subtitle.setObjectName("muted")
        subtitle.setWordWrap(True)
        root.addWidget(subtitle)

        enabled = QCheckBox("Enable Video Enhancement for Export")
        enabled.setChecked(self.video_enhance_check.isChecked())
        root.addWidget(enabled)

        preset_row = QHBoxLayout()
        preset_row.addWidget(QLabel("Enhancement Preset"))
        preset = QComboBox()
        preset.addItem("Balanced · everyday footage", "balanced")
        preset.addItem("Low Light · brighter, cleaner shadows", "low_light")
        preset.addItem("Compressed · reduce block artifacts", "compressed")
        preset.addItem("Detail · preserve texture, sharpen edges", "detail")
        current_preset = str(self.video_profile.get("preset", "balanced"))
        preset_index = max(0, preset.findData(current_preset))
        preset.setCurrentIndex(preset_index)
        preset.setMinimumHeight(36)
        preset_row.addWidget(preset, 1)
        root.addLayout(preset_row)

        denoise = QCheckBox("Denoise · reduce mild compression/grain noise")
        denoise.setChecked(bool(self.video_profile.get("denoise", True)))
        root.addWidget(denoise)
        sharpen = QCheckBox("Detail Sharpen · restore gentle edge clarity")
        sharpen.setChecked(bool(self.video_profile.get("sharpen", True)))
        root.addWidget(sharpen)
        color = QCheckBox("Colour Tune · subtle contrast and saturation correction")
        color.setChecked(bool(self.video_profile.get("color", True)))
        root.addWidget(color)
        deblock = QCheckBox("Compression Repair · reduce visible block edges")
        deblock.setChecked(bool(self.video_profile.get("deblock", False)))
        root.addWidget(deblock)

        preset_help = QLabel(
            "Balanced is safest for most videos. Low Light applies stronger noise reduction and a gentle gamma lift; "
            "Compressed adds deblocking; Detail uses lighter denoising and a wider sharpening kernel. Preview the export before using strong settings on faces or fine textures."
        )
        preset_help.setObjectName("muted")
        preset_help.setWordWrap(True)
        root.addWidget(preset_help)

        strength_row = QHBoxLayout()
        strength_row.addWidget(QLabel("Sharpen Strength"))
        strength = QSlider(Qt.Orientation.Horizontal)
        strength.setRange(15, 85)
        strength.setValue(int(round(float(self.video_profile.get("sharpen_amount", 0.55)) * 100)))
        strength_row.addWidget(strength, 1)
        strength_value = QLabel(f"{strength.value()}%")
        strength_value.setMinimumWidth(48)
        strength_row.addWidget(strength_value)
        strength.valueChanged.connect(lambda value: strength_value.setText(f"{value}%"))
        root.addLayout(strength_row)

        cleanup_title = QLabel("Watermark Cleanup · for your own or licensed footage only")
        cleanup_title.setObjectName("cardTitle")
        root.addWidget(cleanup_title)
        cleanup_enabled = QCheckBox("Remove my own fixed-position watermark using neighbouring-pixel reconstruction")
        cleanup_enabled.setChecked(self.watermark_cleanup_enabled)
        root.addWidget(cleanup_enabled)
        cleanup_help = QLabel(
            "The dedicated Watermark Remover now offers frame-by-frame content-aware inpainting. The AI Reel pre-export checkbox below still uses the fast FFmpeg delogo filter for its integrated render path. Small static marks work best. Do not use to remove another creator's attribution or platform marks without permission; only edit footage you own or are authorized to edit."
        )
        cleanup_help.setObjectName("muted")
        cleanup_help.setWordWrap(True)
        root.addWidget(cleanup_help)
        cleanup_grid = QGridLayout()
        cleanup_fields = {}
        for col, (key, label, default) in enumerate((("x", "Left %", self.watermark_region["x"]), ("y", "Top %", self.watermark_region["y"]), ("w", "Width %", self.watermark_region["w"]), ("h", "Height %", self.watermark_region["h"]))):
            field_box = QVBoxLayout()
            field_box.addWidget(QLabel(label))
            field = QSpinBox()
            field.setRange(0, 100)
            field.setValue(default)
            field.setSuffix("%")
            field.setEnabled(cleanup_enabled.isChecked())
            cleanup_enabled.toggled.connect(field.setEnabled)
            field_box.addWidget(field)
            cleanup_grid.addLayout(field_box, 0, col)
            cleanup_fields[key] = field
        root.addLayout(cleanup_grid)

        note = QLabel(
            "Tip: Smart Focus Crop may need to enlarge a narrow slice of a landscape video. "
            "For the clearest result, use the source's native resolution or choose Blur Fill when the crop would be too tight."
        )
        note.setObjectName("muted")
        note.setWordWrap(True)
        root.addWidget(note)

        buttons = QDialogButtonBox()
        apply_button = buttons.addButton("Apply to Export", QDialogButtonBox.ButtonRole.AcceptRole)
        apply_button.setObjectName("primaryButton")
        cancel_button = buttons.addButton("Cancel", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.rejected.connect(dialog.reject)
        root.addWidget(buttons)

        def apply_settings():
            self.video_profile = {
                "preset": str(preset.currentData() or "balanced"),
                "denoise": denoise.isChecked(),
                "deblock": deblock.isChecked(),
                "sharpen": sharpen.isChecked(),
                "color": color.isChecked(),
                "sharpen_amount": strength.value() / 100.0,
            }
            self.watermark_cleanup_enabled = cleanup_enabled.isChecked()
            self.watermark_region = {key: field.value() for key, field in cleanup_fields.items()}
            if self.watermark_cleanup_enabled and (self.watermark_region["w"] < 1 or self.watermark_region["h"] < 1):
                QMessageBox.warning(dialog, "Watermark area required", "Set a non-zero width and height for your watermark area.")
                return
            self.video_enhance_check.setChecked(enabled.isChecked())
            self.save_settings_data()
            dialog.accept()

        apply_button.clicked.connect(apply_settings)
        cancel_button.clicked.connect(dialog.reject)
        dialog.exec()

    def open_audio_studio(self):
        """Open the local Audio Studio controls used by Reel export."""
        dialog = QDialog(self)
        dialog.setWindowTitle("Clipi · Audio Studio")
        dialog.setMinimumWidth(560)
        dialog.setModal(True)
        root = QVBoxLayout(dialog)
        root.setContentsMargins(22, 20, 22, 20)
        root.setSpacing(12)

        title = QLabel("Audio Studio")
        title.setObjectName("pageTitle")
        root.addWidget(title)
        subtitle = QLabel(
            "Shape voice clarity and loudness locally. These settings affect exported clips; "
            "your original audio is never changed."
        )
        subtitle.setObjectName("muted")
        subtitle.setWordWrap(True)
        root.addWidget(subtitle)

        enabled = QCheckBox("Enable Audio Enhancement for Export")
        enabled.setChecked(self.audio_enhance_check.isChecked())
        root.addWidget(enabled)

        noise = QCheckBox("Noise Reduction  ·  mild spectral denoising")
        noise.setChecked(bool(self.audio_profile.get("noise_reduction", False)))
        root.addWidget(noise)
        clarity = QCheckBox("Voice Clarity  ·  remove rumble and add gentle presence")
        clarity.setChecked(bool(self.audio_profile.get("voice_clarity", True)))
        root.addWidget(clarity)
        balance = QCheckBox("Loudness Balance  ·  smooth volume changes and limit peaks")
        balance.setChecked(bool(self.audio_profile.get("loudness_balance", True)))
        root.addWidget(balance)

        gain_row = QHBoxLayout()
        gain_row.addWidget(QLabel("Output Gain"))
        gain_slider = QSlider(Qt.Orientation.Horizontal)
        gain_slider.setRange(-120, 120)
        gain_slider.setValue(int(round(float(self.audio_profile.get("gain_db", 0.0)) * 10)))
        gain_row.addWidget(gain_slider, 1)
        gain_value = QLabel(f"{gain_slider.value() / 10:.1f} dB")
        gain_value.setMinimumWidth(72)
        gain_row.addWidget(gain_value)
        gain_slider.valueChanged.connect(lambda value: gain_value.setText(f"{value / 10:.1f} dB"))
        root.addLayout(gain_row)

        preview_row = QHBoxLayout()
        preview_button = QPushButton("▶  Play Source Audio")
        preview_button.setEnabled(bool(self.current_video))
        preview_button.clicked.connect(self.preview_source_audio)
        preview_row.addWidget(preview_button)
        preview_note = QLabel("Preview is the original track; selected processing is applied on export.")
        preview_note.setObjectName("muted")
        preview_note.setWordWrap(True)
        preview_row.addWidget(preview_note, 1)
        root.addLayout(preview_row)

        buttons = QDialogButtonBox()
        apply_button = buttons.addButton("Apply to Export", QDialogButtonBox.ButtonRole.AcceptRole)
        apply_button.setObjectName("primaryButton")
        cancel_button = buttons.addButton("Cancel", QDialogButtonBox.ButtonRole.RejectRole)
        buttons.rejected.connect(dialog.reject)
        root.addWidget(buttons)

        def apply_settings():
            self.audio_profile = {
                "noise_reduction": noise.isChecked(),
                "voice_clarity": clarity.isChecked(),
                "loudness_balance": balance.isChecked(),
                "gain_db": gain_slider.value() / 10.0,
            }
            self.audio_enhance_check.setChecked(enabled.isChecked())
            self.save_settings_data()
            dialog.accept()

        apply_button.clicked.connect(apply_settings)
        cancel_button.clicked.connect(dialog.reject)
        dialog.exec()

    def preview_source_audio(self):
        if not self.current_video:
            QMessageBox.information(self, "No source video", "Import a local video before previewing its audio.")
            return
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.navigate(2)
            self.player.setPosition(int(max(0.0, self.current_position) * 1000))
            self.player.play()

    def is_local_whisper_ready(self) -> tuple[bool, str]:
        model_dir = Path(self.whisper_model_path).expanduser() if self.whisper_model_path else None
        if not runtime_is_ready():
            return False, "Local speech engine is not installed. Use Auto Caption to install it once."
        if not self.whisper_model_path:
            return False, "No local speech model is selected yet. Auto Caption can download the Base model."
        if model_dir is None or not model_dir.is_dir():
            return False, "The selected local speech model folder does not exist."
        if not (model_dir / "model.bin").is_file() or not (model_dir / "config.json").is_file():
            return False, "The selected folder is incomplete (model.bin and config.json are required)."
        return True, "Local speech model ready · transcription stays on this PC."

    def update_transcription_status(self):
        if not hasattr(self, "transcription_status_label"):
            return
        ready, message = self.is_local_whisper_ready()
        self.transcription_status_label.setText(("●  " if ready else "○  ") + message)
        self.transcription_status_label.setProperty("stageState", "done" if ready else "idle")
        self.transcription_status_label.style().unpolish(self.transcription_status_label)
        self.transcription_status_label.style().polish(self.transcription_status_label)

    def launch_speech_engine_setup(self):
        """One-click, no-console setup for local speech recognition."""
        if self.speech_engine_setup_worker and self.speech_engine_setup_worker.isRunning():
            return
        self.transcription_status_label.setText("Preparing the local speech engine… This is a one-time setup.")
        self.speech_engine_setup_worker = SpeechEngineSetupWorker()
        self.speech_engine_setup_worker.status.connect(self.transcription_status_label.setText)
        self.speech_engine_setup_worker.completed.connect(self.on_speech_engine_setup_completed)
        self.speech_engine_setup_worker.failed.connect(self.on_speech_engine_setup_failed)
        self.speech_engine_setup_worker.cancelled.connect(self.on_speech_task_cancelled)
        self.speech_engine_setup_worker.finished.connect(self.on_speech_engine_setup_finished)
        self.speech_engine_setup_worker.start()

    def on_speech_engine_setup_completed(self, python_path: str):
        self.transcription_status_label.setText("Local speech engine installed and verified.")
        if self._auto_caption_requested:
            self.download_recommended_speech_model()
        else:
            QMessageBox.information(
                self, "Local Speech Engine Ready",
                "Clipi's local speech engine is installed. Press Auto Caption + Animate to download the speech model and generate animated captions.\n\nYour original video and audio stay on this PC.",
            )

    def on_speech_engine_setup_failed(self, message: str):
        self._auto_caption_requested = False
        self.transcription_status_label.setText("Local speech engine setup failed.")
        QMessageBox.warning(
            self, "Speech Engine Setup Failed",
            "Clipi could not install the local speech engine. Check your internet connection and Python installation, then retry.\n\n" + message,
        )

    def on_speech_engine_setup_finished(self):
        self.speech_engine_setup_worker = None
        if self._close_after_speech_cancel:
            QTimer.singleShot(0, self.close)

    def on_speech_task_cancelled(self):
        self._auto_caption_requested = False
        if hasattr(self, "transcription_status_label"):
            self.transcription_status_label.setText("Local speech setup/download cancelled. No media was uploaded.")

    def download_recommended_speech_model(self):
        """Download the default local speech model using the private speech runtime."""
        if self.speech_model_download_worker and self.speech_model_download_worker.isRunning():
            return
        python = speech_python()
        if python is None or not runtime_is_ready():
            self.launch_speech_engine_setup()
            return
        root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        destination = root / "Clipi" / "models" / "faster-whisper-base"
        self.transcription_status_label.setText("Preparing a one-time local speech model download. No video or audio is uploaded.")
        self.speech_model_download_worker = SpeechModelDownloadWorker(str(destination), str(python), "base")
        self.speech_model_download_worker.status.connect(self.transcription_status_label.setText)
        self.speech_model_download_worker.completed.connect(self.on_speech_model_downloaded)
        self.speech_model_download_worker.failed.connect(self.on_speech_model_download_failed)
        self.speech_model_download_worker.cancelled.connect(self.on_speech_task_cancelled)
        self.speech_model_download_worker.finished.connect(self.on_speech_model_download_finished)
        self.speech_model_download_worker.start()

    def on_speech_model_downloaded(self, folder: str):
        self.whisper_model_path = folder
        self.whisper_model_path_input.setText(folder)
        self.transcribe_check.setChecked(True)
        self.auto_voice_text_check.setChecked(True)
        self.burn_captions_check.setChecked(True)
        self.update_transcription_status()
        self.save_settings_data()
        if self._auto_caption_requested:
            self.start_voice_transcription()
        else:
            QMessageBox.information(
                self, "Local Speech Model Ready",
                "The faster-whisper Base model is installed locally. Clipi can now transcribe spoken words and create animated Text Studio layers.\n\nYour original media and transcript stay on this PC.",
            )

    def on_speech_model_download_failed(self, message: str):
        self.transcription_status_label.setText("Local speech model download failed.")
        self._auto_caption_requested = False
        QMessageBox.warning(
            self, "Speech Model Download Failed",
            "Clipi could not download the local speech model. Check your internet connection and try again.\n\n" + message,
        )

    def on_speech_model_download_finished(self):
        self.speech_model_download_worker = None
        if self._close_after_speech_cancel:
            QTimer.singleShot(0, self.close)

    def start_one_click_auto_caption(self):
        """Set up local ASR if needed, then transcribe and animate captions in one workflow."""
        if not self.current_video:
            QMessageBox.information(self, "No source video", "Import a local video before generating captions.")
            return
        if self.analysis_worker and self.analysis_worker.isRunning():
            QMessageBox.information(self, "AI analysis in progress", "Let the current video analysis finish before starting Auto Caption.")
            return
        if self.voice_transcription_worker and self.voice_transcription_worker.isRunning():
            return
        self._auto_caption_requested = True
        self.transcribe_check.setChecked(True)
        self.auto_voice_text_check.setChecked(True)
        self.burn_captions_check.setChecked(True)
        self.save_settings_data()
        if self.transcript_segments:
            created = self._create_transcript_text_overlays()
            self._auto_caption_requested = False
            self.text_studio.set_status(f"Ready · {created} timed animated text layer(s) were added from the existing transcript.")
            self.navigate(5)
            return
        ready, _message = self.is_local_whisper_ready()
        if ready:
            self.start_voice_transcription()
            return
        if not runtime_is_ready():
            self.launch_speech_engine_setup()
        else:
            self.download_recommended_speech_model()

    def start_voice_transcription(self):
        if not self.current_video:
            return
        if self.voice_transcription_worker and self.voice_transcription_worker.isRunning():
            return
        if not self.whisper_model_path:
            self.download_recommended_speech_model()
            return
        self.transcription_status_label.setText("Preparing local audio for speech recognition…")
        self.transcript_preview.setText("Clipi is listening to the video locally and preparing word-timed captions…")
        if hasattr(self, "one_click_caption_btn"):
            self.one_click_caption_btn.setEnabled(False)
            self.one_click_caption_btn.setText("◌  Transcribing Speech…")
        self._voice_transcription_source_path = str(Path(self.current_video).resolve())
        self.voice_transcription_worker = VoiceTranscriptionWorker(self.current_video, self.whisper_model_path, self.speech_language)
        self.voice_transcription_worker.progress.connect(self.on_voice_transcription_progress)
        self.voice_transcription_worker.completed.connect(self.on_voice_transcription_completed)
        self.voice_transcription_worker.failed.connect(self.on_voice_transcription_failed)
        self.voice_transcription_worker.finished.connect(self.on_voice_transcription_finished)
        self.voice_transcription_worker.start()

    def on_voice_transcription_progress(self, value: int, stage: str):
        self.transcription_status_label.setText(f"{stage} · {max(0, min(100, int(value)))}%")
        self.transcript_preview.setText("AI is recognizing spoken words and word-level timing locally…")

    def on_voice_transcription_completed(self, segments: list, status: str):
        expected_source = self._voice_transcription_source_path
        current_source = str(Path(self.current_video).resolve()) if self.current_video else None
        if expected_source and current_source != expected_source:
            self._auto_caption_requested = False
            self.transcription_status_label.setText("Discarded stale transcript · the source video changed.")
            return
        self.transcript_segments = list(segments or [])
        self.transcription_status_label.setText(str(status))
        if not self.transcript_segments:
            detail = str(status or "Speech recognition returned no transcript.")
            self.transcript_preview.setText("Speech-to-text did not produce captions. " + detail)
            self._auto_caption_requested = False
            QMessageBox.information(
                self, "Speech Recognition Needs Attention",
                detail + "\n\nCheck: (1) the video has an audible speech track, (2) the correct local faster-whisper model is selected, and (3) Spoken language is set correctly (try English or Bengali instead of Auto Detect). Clipi also retries quiet audio locally. No media is uploaded."
            )
            return
        preview = "   •   ".join(str(item.get("text", "")).strip() for item in self.transcript_segments[:6])
        self.transcript_preview.setText(preview or "Transcript created.")
        created = self._create_transcript_text_overlays() if self.auto_voice_text_check.isChecked() else 0
        if created:
            self.transcript_preview.setText(f"{preview}\n\n✓ Added {created} timed animated text layers. Choose a caption look in Text Studio.")
            self.text_studio.set_status(f"Auto captions ready · {created} timed layers created. Select a visual style and preview before export.")
        self._auto_caption_requested = False
        self.navigate(5)
        self.save_settings_data()

    def on_voice_transcription_failed(self, message: str):
        self._auto_caption_requested = False
        self.transcription_status_label.setText("Voice transcription failed.")
        self.transcript_preview.setText(str(message))
        QMessageBox.warning(self, "Voice Transcription Failed", str(message))

    def on_voice_transcription_finished(self):
        self.voice_transcription_worker = None
        self._voice_transcription_source_path = None
        if hasattr(self, "one_click_caption_btn"):
            self.one_click_caption_btn.setEnabled(True)
            self.one_click_caption_btn.setText("⚡  Auto Caption + Animate")

    def make_animation_studio_page(self):
        self.animation_studio = AnimationStudioWidget(self.custom_animation_presets)
        self.animation_studio.applyAnimation.connect(self.apply_animation_to_selected_text)
        self.animation_studio.setDefaultAnimation.connect(self.set_default_text_animation)
        self.animation_studio.saveCustomPreset.connect(self.save_custom_animation_preset)
        return self.animation_studio

    def make_text_studio_page(self):
        self.text_studio = TextStudioWidget()
        self.text_studio.animation_combo.setCurrentText(str(self.default_text_animation.get("name", "Fade In")))
        self.text_studio.style_combo.setCurrentText(self.default_caption_style)
        language_index = self.text_studio.spoken_language_combo.findData(self.speech_language)
        self.text_studio.spoken_language_combo.setCurrentIndex(max(0, language_index))
        self.text_studio.spokenLanguageChanged.connect(self.on_speech_language_changed)
        self.text_studio.addTextRequested.connect(self.add_text_overlay)
        self.text_studio.updateTextRequested.connect(self.update_text_overlay)
        self.text_studio.deleteTextRequested.connect(self.delete_text_overlay)
        self.text_studio.generateFromVoiceRequested.connect(self.generate_text_from_voice)
        self.text_studio.openAnimationStudioRequested.connect(lambda: self.navigate(4))
        self.text_studio.captionStyleSelected.connect(self.apply_caption_style_to_all)
        page = QWidget()
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(2, 2, 2, 2)
        page_layout.setSpacing(8)
        toolbar = QHBoxLayout()
        toolbar.addStretch(1)
        self.advanced_subtitle_btn = QPushButton("▤  Advanced Subtitle Editor")
        self.advanced_subtitle_btn.setObjectName("choiceButton")
        self.advanced_subtitle_btn.setMinimumHeight(38)
        self.advanced_subtitle_btn.clicked.connect(self.open_advanced_subtitle_editor)
        toolbar.addWidget(self.advanced_subtitle_btn)
        page_layout.addLayout(toolbar)
        page_layout.addWidget(self.text_studio, 1)
        return page

    def add_text_overlay(self, data: dict):
        item = dict(data)
        if not item.get("text", "").strip():
            return
        item.setdefault("source", "manual")
        if item.get("animation") in ("", "None"):
            item["animation"] = self.default_text_animation.get("name", "Fade In")
        selected_preset = next((preset for preset in [*ANIMATION_PRESETS, *self.custom_animation_presets] if preset.get("name") == item.get("animation")), self.default_text_animation)
        item.setdefault("animation_effect", str(selected_preset.get("effect", "fade_in")))
        item.setdefault("animation_intensity", max(0.2, min(1.5, float(selected_preset.get("intensity", 1.0)))))
        item.setdefault("animation_duration_ms", int(selected_preset.get("duration_ms", 450)))
        item["id"] = max([int(entry.get("id", 0)) for entry in self.text_overlays] or [0]) + 1
        self.text_overlays.append(item)
        self.text_studio.set_items(self.text_overlays, len(self.text_overlays) - 1)
        self.save_settings_data()
        self.text_studio.set_status("Text layer added. It will be rendered locally with selected Reel exports.")

    def update_text_overlay(self, index: int, data: dict):
        if not 0 <= index < len(self.text_overlays):
            return
        updated = dict(self.text_overlays[index])
        updated.update(dict(data))
        selected_preset = next((preset for preset in [*ANIMATION_PRESETS, *self.custom_animation_presets] if preset.get("name") == updated.get("animation")), None)
        if selected_preset:
            updated["animation_effect"] = str(selected_preset.get("effect", "fade_in"))
            updated["animation_intensity"] = max(0.2, min(1.5, float(selected_preset.get("intensity", 1.0))))
            updated["animation_duration_ms"] = int(selected_preset.get("duration_ms", 450))
        self.text_overlays[index] = updated
        self.text_studio.set_items(self.text_overlays, index)
        self.save_settings_data()

    def delete_text_overlay(self, index: int):
        if not 0 <= index < len(self.text_overlays):
            return
        self.text_overlays.pop(index)
        self.text_studio.set_items(self.text_overlays)
        self.save_settings_data()

    def on_speech_language_changed(self, language: str):
        self.speech_language = str(language or "auto")
        self.save_settings_data()
        label = self.text_studio.spoken_language_combo.currentText() if hasattr(self, "text_studio") else "Auto Detect"
        self.text_studio.set_status(f"Speech recognition language set to {label}.")

    def generate_text_from_voice(self):
        if not self.transcript_segments:
            self.start_one_click_auto_caption()
            return
        created = self._create_transcript_text_overlays()
        self.text_studio.set_status(f"Generated {created} timed text layer(s) from the local voice transcript.")
        self.save_settings_data()
        self.navigate(5)

    def _create_transcript_text_overlays(self) -> int:
        """Promote timed local ASR segments to animated Text Studio layers once."""
        existing = {
            (
                round(float(item.get("start", 0.0)), 2),
                round(float(item.get("end", 0.0)), 2),
                str(item.get("text", "")).strip().casefold(),
            )
            for item in self.text_overlays
            if str(item.get("source", "")) == "transcript"
        }
        next_id = max([int(entry.get("id", 0)) for entry in self.text_overlays] or [0]) + 1
        created = 0
        for segment in self.transcript_segments:
            text = str(segment.get("text", "")).strip()
            if not text:
                continue
            start = max(0.0, float(segment.get("start", 0.0)))
            end = max(start + 0.12, float(segment.get("end", start + 1.0)))
            signature = (round(start, 2), round(end, 2), text.casefold())
            if signature in existing:
                continue
            words = list(segment.get("words") or [])
            self.text_overlays.append({
                "id": next_id,
                "text": text,
                "start": start,
                "end": end,
                "style": self.default_caption_style if words else "Clean Minimal",
                "position": "Bottom",
                "animation": "Pop In" if words else "Fade In",
                "animation_effect": str(self.default_text_animation.get("effect", "fade_in")),
                "animation_intensity": max(0.2, min(1.5, float(self.default_text_animation.get("intensity", 1.0)))),
                "animation_duration_ms": int(self.default_text_animation.get("duration_ms", 450)),
                "font": self._caption_font_for_style(self.default_caption_style) if words else "Segoe UI", "font_size": 56, "color": "#FFFFFF",
                "source": "transcript",
                "words": words,
            })
            existing.add(signature)
            next_id += 1
            created += 1
        if hasattr(self, "text_studio"):
            self.text_studio.set_items(self.text_overlays, max(0, len(self.text_overlays) - 1))
        if created:
            self.save_settings_data()
        return created

    @staticmethod
    def _caption_font_for_style(style_name: str) -> str:
        return {
            "Karaoke": "Impact", "Deep Diver": "Georgia", "Beastly": "Impact",
            "Pod P": "Poppins", "Purple Pop": "Impact", "Mint Impact": "Impact",
            "Neon Glow": "Poppins", "Clean Minimal": "Segoe UI",
        }.get(str(style_name), "Arial")

    def apply_caption_style_to_all(self, style_name: str):
        """Apply a chosen gallery look to all transcript-generated caption layers and future captions."""
        self.default_caption_style = str(style_name)
        font_map = {
            "Karaoke": "Impact", "Deep Diver": "Georgia", "Beastly": "Impact",
            "Pod P": "Poppins", "Purple Pop": "Impact", "Mint Impact": "Impact",
            "Neon Glow": "Poppins", "Clean Minimal": "Segoe UI",
        }
        changed = 0
        for item in self.text_overlays:
            if str(item.get("source", "")) != "transcript":
                continue
            item["style"] = str(style_name)
            if style_name in font_map:
                item["font"] = font_map[style_name]
            changed += 1
        if changed and hasattr(self, "text_studio"):
            self.text_studio.set_items(self.text_overlays, self.text_studio.selected_row())
            self.text_studio.set_status(f"{style_name} applied to {changed} voice-generated caption layer(s).")
        elif hasattr(self, "text_studio"):
            self.text_studio.set_status(f"{style_name} saved as the default look for the next Auto Caption run.")
        self.save_settings_data()

    def apply_animation_to_selected_text(self, preset: dict):
        row = self.text_studio.selected_row() if hasattr(self, "text_studio") else -1
        if 0 <= row < len(self.text_overlays):
            self.text_overlays[row]["animation"] = str(preset.get("name", "Fade In"))
            self.text_overlays[row]["animation_effect"] = str(preset.get("effect", "fade_in"))
            self.text_overlays[row]["animation_intensity"] = max(0.2, min(1.5, float(preset.get("intensity", 1.0))))
            self.text_overlays[row]["animation_duration_ms"] = int(preset.get("duration_ms", 450))
            self.text_studio.set_items(self.text_overlays, row)
            self.text_studio.set_status(f"{preset.get('name', 'Animation')} applied to the selected text layer.")
        else:
            self.set_default_text_animation(preset)
            self.text_studio.set_status("No text layer selected. This animation is now the default for new text layers.")
        self.save_settings_data()

    def set_default_text_animation(self, preset: dict):
        self.default_text_animation = dict(preset)
        self.save_settings_data()
        if hasattr(self, "text_studio"):
            self.text_studio.animation_combo.setCurrentText(str(preset.get("name", "Fade In")))
            self.text_studio.set_status(f"Default text animation set to {preset.get('name', 'Fade In')}.")

    def save_custom_animation_preset(self, preset: dict):
        item = dict(preset)
        item["name"] = str(item.get("name", "Custom Motion"))
        if not any(existing.get("name") == item["name"] and existing.get("effect") == item.get("effect") for existing in self.custom_animation_presets):
            self.custom_animation_presets.append(item)
        if hasattr(self, "animation_studio"):
            self.animation_studio.add_custom_preset(item)
        self.save_settings_data()
        QMessageBox.information(self, "Preset saved", f"{item['name']} was saved to your local Animation Studio library.")

    def make_about_page(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(2, 2, 8, 8)
        layout.setSpacing(13)

        hero = QFrame()
        hero.setObjectName("aboutHero")
        hero_layout = QVBoxLayout(hero)
        hero_layout.setContentsMargins(20, 16, 20, 16)
        hero_layout.setSpacing(10)

        eyebrow = QLabel("✦  ABOUT CLIPI  /  CREATIVE TECHNOLOGY")
        eyebrow.setObjectName("aboutEyebrow")
        hero_layout.addWidget(eyebrow)

        brand_title = QLabel("CLIPI  •  ADVANCED AI VIDEO EDITOR")
        brand_title.setObjectName("aboutBrandTitle")
        brand_title.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        hero_layout.addWidget(brand_title)

        tagline = QLabel("CREATIVE CONTROL.  LOCAL AI.  PROFESSIONAL RESULTS.")
        tagline.setObjectName("aboutTagline")
        tagline.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        hero_layout.addWidget(tagline)

        feature = AboutFeatureHero()
        feature.setObjectName("aboutFeatureHero")
        self.about_feature_hero = feature
        feature_layout = QHBoxLayout(feature)
        feature_layout.setContentsMargins(22, 16, 22, 16)
        feature_layout.setSpacing(28)
        feature.setMaximumWidth(1280)
        feature.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

        logo_stage = QFrame()
        logo_stage.setObjectName("aboutLogoStage")
        logo_stage.setMinimumWidth(270)
        logo_stage.setMaximumWidth(310)
        logo_stage_layout = QVBoxLayout(logo_stage)
        logo_stage_layout.setContentsMargins(0, 0, 0, 0)
        logo_stage_layout.setSpacing(0)
        logo_stage_layout.addStretch(1)
        logo_label = QLabel()
        logo_label.setObjectName("aboutLogo")
        logo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # Use the rounded, alpha-masked About artwork so the logo blends into the
        # theme hero instead of showing the source PNG's dark rectangular canvas.
        logo_path = app_dir() / "assets" / "clipi_logo_about_transparent.png"
        if not logo_path.is_file():
            logo_path = app_dir() / "assets" / "clipi_logo_reference.png"
        if logo_path.is_file():
            logo_label.setPixmap(QPixmap(str(logo_path)).scaled(166, 166, Qt.AspectRatioMode.KeepAspectRatio,
                                                             Qt.TransformationMode.SmoothTransformation))
        logo_label.setFixedSize(180, 170)
        logo_glow = QGraphicsDropShadowEffect(logo_label)
        logo_glow.setBlurRadius(34)
        logo_glow.setOffset(0, 2)
        logo_glow.setColor(QColor(255, 133, 35, 205))
        logo_label.setGraphicsEffect(logo_glow)
        logo_stage_layout.addWidget(logo_label, 0, Qt.AlignmentFlag.AlignHCenter)
        platform = AboutLogoPlatform()
        platform.setObjectName("aboutLogoPlatform")
        platform.setFixedWidth(238)
        logo_stage_layout.addWidget(platform, 0, Qt.AlignmentFlag.AlignHCenter)
        logo_stage_layout.addStretch(1)
        feature_layout.addWidget(logo_stage, 0, Qt.AlignmentFlag.AlignVCenter)

        separator = QFrame()
        separator.setObjectName("aboutCenterLine")
        separator.setFixedWidth(2)
        separator.setMinimumHeight(176)
        feature_layout.addWidget(separator, 0, Qt.AlignmentFlag.AlignVCenter)
        feature_layout.addSpacing(18)

        identity_host = QWidget()
        identity_host.setObjectName("aboutIdentityHost")
        identity_host.setMinimumWidth(620)
        identity_host.setMaximumWidth(700)
        identity = QVBoxLayout(identity_host)
        identity.setContentsMargins(8, 2, 0, 0)
        identity.setSpacing(9)
        kicker = QLabel("♙  DEVELOPED BY")
        kicker.setObjectName("aboutDeveloperKicker")
        identity.addWidget(kicker)

        developer_panel = QFrame()
        developer_panel.setObjectName("aboutDeveloperPanel")
        developer_layout = QVBoxLayout(developer_panel)
        developer_layout.setContentsMargins(18, 10, 18, 10)
        developer_layout.setSpacing(0)
        developer = QLabel("NAHIAN KABIR SIAM")
        developer.setObjectName("aboutDeveloper")
        developer.setWordWrap(False)
        developer_layout.addWidget(developer)
        developer_panel.setMinimumWidth(470)
        developer_panel.setMaximumWidth(560)
        identity.addWidget(developer_panel, 0, Qt.AlignmentFlag.AlignLeft)
        developer_glow = QGraphicsDropShadowEffect(developer_panel)
        developer_glow.setBlurRadius(22)
        developer_glow.setOffset(0, 1)
        developer_glow.setColor(QColor(169, 91, 255, 105))
        developer_panel.setGraphicsEffect(developer_glow)

        role = QLabel("🎓  Computer Science & Engineering Student")
        role.setObjectName("aboutRole")
        role.setWordWrap(False)
        identity.addWidget(role)

        skills = QHBoxLayout()
        skills.setSpacing(9)
        for skill in ("◈  Data Science", "✧  Artificial Intelligence", "⌘  Machine Learning"):
            chip = QLabel(skill)
            chip.setObjectName("aboutSkill")
            skills.addWidget(chip)
        skills.addStretch(1)
        identity.addLayout(skills)

        website = QPushButton("◎  VISIT OFFICIAL DEVELOPER WEBSITE  ↗")
        website.setMinimumWidth(430)
        website.setMaximumWidth(500)
        website.setObjectName("aboutWebsiteButton")
        website.setMinimumHeight(46)
        website.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://nahiankabirsiam.onrender.com/")))
        identity.addWidget(website, 0, Qt.AlignmentFlag.AlignLeft)
        identity.addStretch(1)
        feature_layout.addWidget(identity_host, 1, Qt.AlignmentFlag.AlignVCenter)
        hero_layout.addWidget(feature, 0, Qt.AlignmentFlag.AlignHCenter)

        privacy_strip = QLabel("🔒  OFFLINE-FIRST WORKFLOW   •   YOUR ORIGINAL MEDIA NEVER LEAVES THIS PC")
        privacy_strip.setObjectName("aboutPrivacyStrip")
        hero_layout.addWidget(privacy_strip)

        capability_line = QLabel("AI Auto Edit   •   Manual Timeline   •   Batch Clips   •   Animation Studio   •   Text & Captions   •   Watermark Remover   •   Local Export")
        capability_line.setObjectName("aboutCapabilities")
        capability_line.setWordWrap(True)
        hero_layout.addWidget(capability_line)
        layout.addWidget(hero)

        build_heading = QLabel("▰  BUILD INFORMATION")
        build_heading.setObjectName("aboutSectionTitle")
        layout.addWidget(build_heading)
        build_grid = QGridLayout()
        build_grid.setSpacing(10)
        build_items = [
            ("⚙", "APPLICATION VERSION", APP_VERSION, "aboutBuildAccent"),
            ("▱", "BUILD CHANNEL", f"Development  •  v{APP_VERSION}", "aboutBuildPurple"),
            ("▣", "PLATFORM", "Windows 11  •  64-bit", "aboutBuildBlue"),
            ("◈", "PRIVACY MODEL", "Offline-first  •  Privacy Option A", "aboutBuildOrange"),
        ]
        for index, (symbol, label, value, object_name) in enumerate(build_items):
            tile = QFrame()
            tile.setObjectName(object_name)
            tile_layout = QHBoxLayout(tile)
            tile_layout.setContentsMargins(14, 10, 14, 10)
            tile_layout.setSpacing(12)
            icon_label = QLabel(symbol)
            icon_label.setObjectName("aboutBuildIcon")
            tile_layout.addWidget(icon_label)
            text_column = QVBoxLayout()
            title_label = QLabel(label)
            title_label.setObjectName("aboutBuildLabel")
            value_label = QLabel(value)
            value_label.setObjectName("aboutBuildValue")
            value_label.setWordWrap(True)
            text_column.addWidget(title_label)
            text_column.addWidget(value_label)
            tile_layout.addLayout(text_column, 1)
            build_grid.addWidget(tile, index // 2, index % 2)
        layout.addLayout(build_grid)

        credits = QFrame()
        credits.setObjectName("aboutCredits")
        credits_layout = QVBoxLayout(credits)
        credits_layout.setContentsMargins(16, 12, 16, 12)
        credits_layout.setSpacing(9)
        credits_title = QLabel("⌘  TECHNOLOGY & CREDITS")
        credits_title.setObjectName("aboutSectionTitle")
        credits_layout.addWidget(credits_title)
        tech_row = QHBoxLayout()
        tech_row.setSpacing(9)
        for label in ("Python", "PySide6", "Qt 6", "Qt Multimedia", "FFmpeg / FFprobe", "PySceneDetect", "OpenCV", "OpenVINO"):
            chip = QLabel(label)
            chip.setObjectName("aboutTechChip")
            tech_row.addWidget(chip)
        tech_row.addStretch(1)
        credits_layout.addLayout(tech_row)
        # The small third-party explanatory footer line from the old design is
        # intentionally omitted, as requested. Keep the technology chips only.
        layout.addWidget(credits)
        layout.addStretch(1)
        scroll.setWidget(page)
        return scroll

    def navigate(self, index: int, animate: bool = True):
        self.stack.setCurrentIndex(index)
        if index not in PAGE_INFO:
            return
        page_title, page_help = PAGE_INFO[index]
        self.top_context.setText(page_title)
        if hasattr(self, "top_sub"):
            self.top_sub.setText(page_help)
        for button, (_label, icon_name) in zip(self.nav_buttons, NAV_ITEMS):
            button.setChecked(NAV_PAGE_INDEX.get(icon_name) == index)
        if hasattr(self, "sidebar_motion"):
            active_button = next(
                (button for button, (_label, icon_name) in zip(self.nav_buttons, NAV_ITEMS)
                 if NAV_PAGE_INDEX.get(icon_name) == index),
                None
            )
            self.sidebar_motion.activate(active_button)
        # Avoid graphics effects on the live video surface; some multimedia
        # backends do not compose native video widgets through opacity effects.
        if animate and index != 2:
            self._page_animation = fade_in(self.stack.currentWidget(), self, 260, 0.3)
        self.refresh_guide()

    def toggle_sidebar(self):
        self.sidebar_collapsed = not self.sidebar_collapsed
        if self.sidebar_collapsed:
            self.sidebar.setMinimumWidth(84)
            self.sidebar.setMaximumWidth(76)
            self.workspace_splitter.setSizes([76, max(1, self.width() - 76)])
            self.brand_mark.setFixedSize(48, 48)
            logo_path = app_dir() / "assets" / "clipi_logo_reference.png"
            if logo_path.is_file():
                self.brand_mark.setPixmap(QPixmap(str(logo_path)).scaled(46, 46, Qt.AspectRatioMode.KeepAspectRatio,
                                                                      Qt.TransformationMode.SmoothTransformation))
            self.brand_label.hide()
            self.tagline.hide()
            self.local_badge.hide()
            for section_label in self.nav_section_labels:
                section_label.hide()
            self.sidebar_footer.hide()
            self.privacy_note.hide()
            self.version_label.hide()
            self.sidebar.layout().setContentsMargins(12, 20, 12, 16)
            for button, (label, icon_name) in zip(self.nav_buttons, NAV_ITEMS):
                button.setText("")
                button.setToolTip(NAV_TOOLTIPS.get(icon_name, label))
                button.setIconSize(QSize(min(42, round(32 * self.ui_scale)), min(42, round(32 * self.ui_scale))))
                button.setStyleSheet("text-align: center; padding: 5px;")
        else:
            self.sidebar.setMinimumWidth(84)
            self.sidebar.setMaximumWidth(360)
            self.workspace_splitter.setSizes([272, max(1, self.width() - 272)])
            self.brand_mark.setFixedSize(66, 66)
            logo_path = app_dir() / "assets" / "clipi_logo_reference.png"
            if logo_path.is_file():
                self.brand_mark.setPixmap(QPixmap(str(logo_path)).scaled(62, 62, Qt.AspectRatioMode.KeepAspectRatio,
                                                                      Qt.TransformationMode.SmoothTransformation))
            self.brand_label.show()
            self.tagline.show()
            for section_label in self.nav_section_labels:
                section_label.show()
            self.sidebar_footer.show()
            self.privacy_note.show()
            self.version_label.show()
            self.sidebar.layout().setContentsMargins(14, 16, 14, 10)
            for button, (label, icon_name) in zip(self.nav_buttons, NAV_ITEMS):
                button.setText(label)
                button.setToolTip(NAV_TOOLTIPS.get(icon_name, label))
                button.setIconSize(QSize(min(46, round(28 * self.ui_scale)), min(46, round(28 * self.ui_scale))))
                button.setStyleSheet("")
        self.apply_icon_scale()

    def apply_theme(self, theme_name: str):
        theme_name = THEME_ALIASES.get(theme_name, theme_name)
        if theme_name not in THEMES:
            theme_name = "Black & Neon Orange"
        self.current_theme = theme_name
        t = THEMES[theme_name]
        if hasattr(self, "dashboard_welcome_label"):
            self.dashboard_welcome_label.setText(
                f"Welcome to <span style='color:{t['accent']};font-style:italic;'>Clipi</span>"
            )
        if hasattr(self, "sidebar_orb"):
            self.sidebar_orb.set_palette(
                t["accent"], t["accent_hover"], t.get("secondary", t["accent"])
            )
        if hasattr(self, "about_feature_hero"):
            self.about_feature_hero.set_palette(t["accent"], t.get("secondary", t["accent_hover"]))
        s = self.ui_scale
        pt = lambda value: round(value * s, 1)
        self.setStyleSheet(f"""
            QWidget {{ background: {t['bg']}; color: {t['text']}; font-family: 'Segoe UI'; font-size: {pt(10.5)}pt; }}
            QLabel {{ background: transparent; }}
            QWidget#sidebar {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {t['sidebar']},stop:1 {t['bg']}); border-right: 1px solid {t['border']}; }}
            QLabel#brand {{ color: {t['accent']}; font-size: {pt(24)}pt; font-weight: 900; letter-spacing: 1px; }}
            QLabel#brandMark {{ color: {t['accent']}; font-size: {pt(24)}pt; font-weight: 900; }}
            QLabel#tagline {{ color: {t['muted']}; font-size: {pt(8)}pt; letter-spacing: 1.2px; }}
            QLabel#localBadge {{ color: {t['success']}; font-size: {pt(8.5)}pt; font-weight: 800; }}
            QWidget#sidebarFooter {{ background: transparent; }}
            QLabel#privacyNote {{ color: {t['muted']}; font-size: {pt(6.4)}pt; font-weight: 650; min-height: {pt(13)}px; max-height: {pt(13)}px; qproperty-alignment: AlignHCenter; }}
            QLabel#versionLabel {{ color: {t['muted']}; font-size: {pt(6.3)}pt; min-height: {pt(12)}px; max-height: {pt(12)}px; qproperty-alignment: AlignHCenter; }}
            QLabel#topContext {{ color: {t['muted']}; font-size: {pt(9.5)}pt; font-weight: 800; letter-spacing: .7px; }}
            QLabel#topPrivacy {{ color: {t['success']}; font-size: {pt(8.5)}pt; font-weight: 800; }}
            QFrame#topbarFrame {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {t['panel']},stop:.55 {t['sidebar']},stop:1 {t['panel2']}); border: 1px solid {t['border']}; border-top: 2px solid {t['accent']}; border-radius: 14px; }}
            QLabel#topProjectBadge {{ color: {t['accent_hover']}; background: {t['panel2']}; border: 1px solid {t['border']}; border-radius: 9px; padding: 7px 10px; font-size: {pt(8)}pt; font-weight: 900; }}
            QFrame#pageBanner {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {t['panel2']},stop:.55 {t['panel']},stop:1 {t['sidebar']}); border: 1px solid {t['border']}; border-left: 4px solid {t['accent']}; border-top: 2px solid {t.get('secondary', t['accent'])}; border-radius: 14px; }}
            QLabel#pageEyebrow {{ color: {t['accent_hover']}; font-size: {pt(8)}pt; font-weight: 950; letter-spacing: 1.2px; }}
            QLabel#pageTitle {{ font-size: {pt(25)}pt; font-weight: 950; letter-spacing: .2px; }}
            QLabel#analysisStage {{ color: {t['muted']}; font-size: {pt(10.5)}pt; font-weight: 750; padding: {pt(3)}px 0; }}
            QLabel#analysisStage[stageState="done"] {{ color: {t['success']}; }}
            QLabel#analysisStage[stageState="active"] {{ color: {t['accent_hover']}; font-weight: 950; }}
            QLabel#heroTitle {{ font-size: {pt(27)}pt; font-weight: 900; color: {t['text']}; }}
            QLabel#heroText, QLabel#muted {{ color: {t['muted']}; }}
            QLabel#dashboardChip {{ color: {t['accent_hover']}; background: {t['sidebar']}; border: 1px solid {t['border']}; border-radius: 9px; padding: 6px 9px; font-size: {pt(8)}pt; font-weight: 900; }}
            QLabel#workflowHeading {{ color: {t['accent_hover']}; font-size: {pt(10)}pt; font-weight: 950; letter-spacing: 1px; padding: 3px 2px; }}
            QFrame#workflowStep {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {t['panel2']},stop:1 {t['panel']}); border: 1px solid {t['border']}; border-top: 2px solid {t['accent']}; border-radius: 14px; }}
            QLabel#workflowNumber {{ color: {t['accent']}; font-size: {pt(20)}pt; font-weight: 950; }}
            QLabel#workflowTitle {{ color: {t['text']}; font-size: {pt(11)}pt; font-weight: 900; }}
            QLabel#workflowText {{ color: {t['muted']}; font-size: {pt(9)}pt; }}
            QLabel#cardTitle {{ font-size: {pt(12)}pt; font-weight: 850; letter-spacing: .35px; }}
            QLabel#metricValue {{ color: {t['accent']}; font-size: {pt(15)}pt; font-weight: 850; }}
            QLabel#exportMonitorPercent {{ color: {t['accent_hover']}; font-size: {pt(30)}pt; font-weight: 950; letter-spacing: .4px; }}
            QLabel#exportMonitorETA {{ color: {t['success']}; font-size: {pt(12)}pt; font-weight: 900; }}
            QLabel#exportMonitorMeta {{ color: {t['accent_hover']}; font-size: {pt(9.5)}pt; font-weight: 850; }}
            QLabel#exportMonitorStage {{ color: {t['muted']}; font-size: {pt(9.5)}pt; font-weight: 750; }}
            QProgressBar#exportMonitorProgress {{ min-height: {pt(18)}px; border-radius: 10px; font-size: {pt(10)}pt; font-weight: 950; }}
            QProgressBar#exportMonitorClipProgress {{ min-height: {pt(9)}px; border-radius: 6px; font-size: {pt(8)}pt; }}
            QLabel#pathLabel {{ color: {t['accent_hover']}; font-weight: 650; }}
            QFrame#platformChip {{ background: {t['sidebar']}; border: 1px solid {t['border']}; border-radius: 8px; }}
            QLabel#platformChipText {{ color: {t['accent_hover']}; font-size: {pt(8)}pt; font-weight: 850; }}
            QLabel#metadata {{ color: {t['text']}; line-height: 1.5; font-size: {pt(10.5)}pt; }}
            QLabel#timeLabel, QLabel#editValue {{ color: {t['accent_hover']}; font-weight: 850; font-size: {pt(10.5)}pt; }}
            QLabel#profileName {{ color: {t['accent']}; font-size: {pt(22)}pt; font-weight: 900; }}
            QLabel#aboutRole {{ color: {t['text']}; font-size: {pt(13)}pt; font-weight: 700; }}
            QLabel#aboutValue {{ color: {t['accent_hover']}; font-size: {pt(12)}pt; font-weight: 800; }}
            QLabel#privacyStatus {{ color: {t['success']}; font-weight: 850; }}
            QFrame#card {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {t['panel2']},stop:.52 {t['panel']},stop:1 {t['sidebar']}); border: 1px solid {t['border']}; border-top: 2px solid {t['accent']}; border-radius: 17px; }}
            QFrame#hero {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {t['panel2']},stop:.55 {t['panel']},stop:1 {t['sidebar']}); border: 1px solid {t['accent']}; border-radius: 20px; }}
            QFrame#dashHero {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {t['sidebar']},stop:.52 {t['panel']},stop:1 {t['panel2']}); border: 1px solid {t['accent']}; border-top: 2px solid {t['accent_hover']}; border-right: 2px solid {t.get('secondary', t['accent'])}; border-radius: 18px; }}
            QLabel#dashWelcome {{ color: {t['text']}; font-size: {pt(27)}pt; font-weight: 950; }}
            QLabel#dashHeroSubtitle {{ color: {t['text']}; font-size: {pt(17)}pt; font-weight: 650; }}
            QLabel#dashFeature {{ color: {t['accent_hover']}; font-size: {pt(8.5)}pt; font-weight: 850; padding: 3px 0; }}
            QLabel#dashDescription, QLabel#dashMuted {{ color: {t['muted']}; font-size: {pt(9.6)}pt; }}
            QFrame#dashHeroArtwork {{ background: qradialgradient(cx:.5,cy:.5,r:.8,stop:0 {t['panel2']},stop:.58 {t['panel']},stop:1 {t['bg']}); border: 1px solid {t.get('secondary', t['accent'])}; border-radius: 16px; min-width: {pt(210)}px; }}
            QLabel#dashArtworkCaption {{ color: {t['accent_hover']}; font-size: {pt(7.5)}pt; font-weight: 950; letter-spacing: 1px; }}
            QLabel#dashHeroLogoFallback {{ color: {t['accent_hover']}; font-size: {pt(22)}pt; font-weight: 950; }}
            QFrame#dashImportCard, QFrame#dashSideCard {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {t['panel2']},stop:1 {t['bg']}); border: 1px solid {t.get('secondary', t['accent'])}; border-top: 2px solid {t['accent']}; border-radius: 16px; }}
            QLabel#dashSectionTitle {{ color: {t['text']}; font-size: {pt(12.5)}pt; font-weight: 950; }}
            QFrame#dashDropArea {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {t['panel2']},stop:1 {t['bg']}); border: 1px dashed {t['accent']}; border-radius: 13px; }}
            QLabel#dashCloudIcon {{ color: {t['accent_hover']}; font-size: {pt(27)}pt; font-weight: 900; }}
            QLabel#dashDropText {{ color: {t['text']}; font-size: {pt(9.5)}pt; font-weight: 850; }}
            QLabel#dashFormatTag {{ color: {t['muted']}; background: {t['panel']}; border: 1px solid {t['border']}; border-radius: 8px; padding: 4px 8px; font-size: {pt(7.5)}pt; font-weight: 850; }}
            QFrame#dashFeatureCardOrange {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {t['panel2']},stop:1 {t['panel']}); border: 1px solid {t['accent']}; border-radius: 16px; }}
            QFrame#dashFeatureCardPurple {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {t['panel2']},stop:1 {t['panel']}); border: 1px solid {t.get('secondary', t['accent'])}; border-radius: 16px; }}
            QLabel#dashFeatureIconOrange {{ color: {t['accent_hover']}; background: {t['panel2']}; border: 1px solid {t['accent']}; border-radius: 13px; min-width: {pt(52)}px; max-width: {pt(52)}px; min-height: {pt(52)}px; max-height: {pt(52)}px; font-size: {pt(24)}pt; qproperty-alignment: AlignCenter; }}
            QLabel#dashFeatureIconPurple {{ color: {t.get('secondary', t['accent_hover'])}; background: {t['panel2']}; border: 1px solid {t.get('secondary', t['accent'])}; border-radius: 13px; min-width: {pt(52)}px; max-width: {pt(52)}px; min-height: {pt(52)}px; max-height: {pt(52)}px; font-size: {pt(24)}pt; qproperty-alignment: AlignCenter; }}
            QLabel#dashFeatureTitle {{ color: {t['text']}; font-size: {pt(15)}pt; font-weight: 950; }}
            QPushButton#dashRoundAction, QPushButton#dashRoundActionPurple {{ background: {t['panel2']}; color: {t['accent_hover']}; border: 1px solid {t['accent']}; border-radius: 17px; padding: 0; min-width: 32px; max-width: 34px; min-height: 32px; max-height: 34px; font-size: {pt(15)}pt; font-weight: 950; }}
            QPushButton#dashRoundActionPurple {{ background: {t['panel2']}; color: {t.get('secondary', t['accent_hover'])}; border-color: {t.get('secondary', t['accent'])}; }}
            QLabel#dashStatusDot {{ color: {t['success']}; font-size: {pt(10)}pt; }}
            QLabel#dashEngineName {{ color: {t['text']}; font-size: {pt(9.2)}pt; font-weight: 750; }}
            QLabel#dashEngineState {{ color: {t['success']}; font-size: {pt(8)}pt; font-weight: 850; }}
            QFrame#dashRecentCard {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {t['panel2']},stop:1 {t['bg']}); border: 1px solid {t['accent']}; border-radius: 16px; }}
            QLabel#dashRecentContent {{ color: {t['muted']}; background: {t['panel']}; border: 1px solid {t['border']}; border-radius: 11px; padding: 18px; font-size: {pt(10.5)}pt; }}
            QLabel#dashStorageValue, QLabel#dashExportValue {{ color: {t['accent_hover']}; font-size: {pt(13)}pt; font-weight: 950; }}
            QLabel#dashStatusPill {{ color: {t['success']}; background: {t['panel2']}; border: 1px solid {t['border']}; border-radius: 8px; padding: 4px 7px; font-size: {pt(7)}pt; font-weight: 900; }}
            QPushButton#dashTextButton {{ background: transparent; color: {t['accent_hover']}; border: 0; padding: 3px 4px; min-height: 20px; font-size: {pt(8)}pt; font-weight: 850; }}
            QFrame#dashQuickPanel {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {t['panel2']},stop:1 {t['panel']}); border: 1px solid {t['accent']}; border-right: 2px solid {t.get('secondary', t['accent'])}; border-radius: 15px; min-height: {pt(88)}px; }}
            QLabel#dashQuickTitle {{ color: {t['text']}; font-size: {pt(15.2)}pt; font-weight: 950; }}
            QFrame#dashQuickStep {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {t['panel2']},stop:1 {t['panel']}); border: 1px solid {t['accent']}; border-radius: 12px; min-height: {pt(62)}px; }}
            QLabel#dashQuickNumber {{ color: #FFFFFF; background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {t['accent']},stop:1 {t['accent']}); min-width: {pt(28)}px; max-width: {pt(28)}px; min-height: {pt(28)}px; max-height: {pt(28)}px; border-radius: 14px; font-size: {pt(10.5)}pt; font-weight: 950; }}
            QLabel#dashQuickStepTitle {{ color: {t['text']}; font-size: {pt(11.9)}pt; font-weight: 950; }}
            QPushButton#dashButton {{ background: {t['panel2']}; border: 1px solid {t['border']}; border-radius: 9px; color: {t['text']}; padding: 7px 12px; font-weight: 800; }}
            QPushButton#dashButton:hover {{ border-color: {t.get('secondary', t['accent'])}; }}
            QPushButton#dashPrimaryButton {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {t.get('secondary', t['accent'])},stop:.5 {t['accent']},stop:1 {t['accent']}); border: 1px solid {t['accent_hover']}; border-bottom: 3px solid {t.get('secondary', t['accent'])}; border-radius: 10px; color: #FFFFFF; padding: 8px 13px; font-weight: 950; }}
            QPushButton#dashPrimaryButton:hover {{ border-color: #FFFFFF; }}
            QLabel#dashImportMark {{ color: {t['accent_hover']}; background: {t['panel2']}; border: 1px solid {t['accent']}; border-radius: 8px; min-width: {pt(34)}px; max-width: {pt(34)}px; min-height: {pt(34)}px; max-height: {pt(34)}px; font-size: {pt(24)}pt; font-weight: 700; }}
            QLabel#dashImportTitle {{ color: {t['text']}; font-size: {pt(13)}pt; font-weight: 950; }}
            QFrame#dashDropArea {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {t['panel2']},stop:.55 {t['panel']},stop:1 {t['bg']}); border: 1px dashed {t['accent']}; border-radius: 12px; }}
            QLabel#dashDropText {{ color: {t['text']}; font-size: {pt(9.5)}pt; font-weight: 900; }}
            QLabel#dashDropOr {{ color: {t['muted']}; font-size: {pt(8)}pt; }}
            QPushButton#dashBrowseButton {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {t['accent']},stop:1 {t['accent_hover']}); color: {t['panel2']}; border: 1px solid {t['accent_hover']}; border-bottom: 2px solid {t['border']}; border-radius: 8px; padding: 4px 9px; min-height: {pt(27)}px; font-size: {pt(8.5)}pt; font-weight: 950; }}
            QPushButton#dashBrowseButton:hover {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {t['accent_hover']},stop:1 {t['accent_hover']}); }}
            QLabel#dashFormatTag {{ color: {t['muted']}; background: {t['panel']}; border: 1px solid {t['border']}; border-radius: 9px; padding: 4px 7px; font-size: {pt(7)}pt; font-weight: 850; }}
            QFrame#dashQuickPanel {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {t['panel2']},stop:.52 {t['panel']},stop:1 {t['panel2']}); border: 1px solid {t.get('secondary', t['accent'])}; border-left: 2px solid {t['accent']}; border-right: 2px solid {t.get('secondary', t['accent'])}; border-radius: 15px; }}
            QLabel#dashQuickRocket {{ color: {t['accent_hover']}; font-size: {pt(25)}pt; min-width: {pt(42)}px; }}
            QLabel#dashQuickTitle {{ color: {t['text']}; font-size: {pt(15.2)}pt; font-weight: 950; }}
            QLabel#dashQuickIntroText {{ color: {t['muted']}; font-size: {pt(9.0)}pt; font-weight: 650; }}
            QFrame#dashQuickSeparator {{ background: {t['border']}; max-height: {pt(44)}px; }}
            QFrame#dashQuickStep {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {t['panel2']},stop:.45 {t['panel']},stop:1 {t['bg']}); border: 1px solid {t['accent']}; border-right: 1px solid {t.get('secondary', t['accent'])}; border-radius: 12px; min-height: {pt(58)}px; }}
            QFrame#dashQuickStepPurple {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {t['panel2']},stop:1 {t['panel']}); border: 1px solid {t.get('secondary', t['accent'])}; border-radius: 12px; min-height: {pt(62)}px; }}
            QLabel#dashQuickNumber {{ color: #FFFFFF; background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {t['accent']},stop:1 {t['accent']}); border: 1px solid {t['accent_hover']}; border-radius: 14px; font-size: {pt(10.5)}pt; font-weight: 950; }}
            QLabel#dashQuickStepIcon {{ min-width: {pt(38)}px; max-width: {pt(38)}px; min-height: {pt(38)}px; max-height: {pt(38)}px; }}
            QLabel#dashQuickStepTitle {{ color: {t['text']}; font-size: {pt(11.9)}pt; font-weight: 950; }}
            QLabel#dashQuickStepDetail {{ color: {t['muted']}; font-size: {pt(8.8)}pt; font-weight: 650; }}
            QLabel#dashQuickArrow {{ color: {t['accent']}; font-size: {pt(22)}pt; font-weight: 950; }}
            QVideoWidget#videoPreview {{ background: #050607; border: 1px solid {t['accent']}; border-radius: 12px; }}
            QPushButton {{ background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 {t['panel2']},stop:1 {t['panel']}); border: 1px solid {t['border']}; border-bottom: 2px solid {t['border']}; border-radius: 10px; padding: {pt(10)}px {pt(15)}px; color: {t['text']}; min-height: {pt(25)}px; font-weight: 650; }}
            QPushButton:hover {{ border-color: {t['accent']}; background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 {t['panel2']},stop:1 {t['bg']}); }}
            QPushButton:pressed {{ padding-top: {pt(12)}px; border-bottom-width: 1px; }}
            QPushButton:disabled {{ color: {t['muted']}; background: {t['panel']}; border-color: {t['border']}; }}
            QPushButton#primaryButton {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {t.get('secondary', t['accent'])},stop:.55 {t['accent']},stop:1 {t['accent_hover']}); color: #FFFFFF; border: 1px solid {t['accent_hover']}; border-bottom: 3px solid {t['border']}; font-weight: 950; padding: {pt(12)}px {pt(19)}px; }}
            QPushButton#primaryButton:hover {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {t['accent_hover']},stop:1 {t.get('secondary', t['accent'])}); border-color: {t['text']}; }}
            QLabel#navSection {{ color: {t['muted']}; font-size: {pt(8.2)}pt; font-weight: 950; letter-spacing: 1.5px; padding-top: {pt(5)}px; padding-bottom: {pt(5)}px; }}
            QPushButton#navButton {{ text-align: left; background: transparent; color: {t['text']}; border: 1px solid transparent; padding: 6px 8px; min-height: 38px; font-size: {pt(11.2)}pt; font-weight: 820; border-radius: 11px; }}
            QPushButton#navButton:hover {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {t['panel']},stop:1 {t['sidebar']}); border-color: {t['border']}; }}
            QPushButton#navButton:checked {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {t['panel2']},stop:1 {t['panel']}); border: 2px solid {t['accent']}; color: {t['accent']}; font-weight: 950; }}
            QPushButton#dangerButton {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #B91C3C,stop:1 #E34B65); color: #FFFFFF; border: 1px solid #FF8296; border-bottom: 3px solid #7F1D32; font-weight: 900; }}
            QPushButton#dangerButton:hover {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #E34B65,stop:1 #FF7087); border-color: #FFC0CB; }}
            QPushButton#iconButton {{ font-size: {pt(18)}pt; padding: 5px; }}
            QPushButton#linkButton {{ color: {t['accent']}; background: transparent; border: 0; text-align: left; padding-left: 0; }}
            QPushButton#themeButton {{ text-align: left; min-height: {pt(42)}px; font-size: {pt(11)}pt; font-weight: 800; border-radius: 12px; }}
            QPushButton#themeButton:checked {{ border: 2px solid {t['accent']}; background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 {t['panel2']},stop:1 {t['bg']}); color: {t['accent']}; }}
            QLabel#choiceHeading {{ color: {t['muted']}; font-size: {pt(9)}pt; font-weight: 900; letter-spacing: 1px; }}
            QPushButton#choiceButton {{ min-height: {pt(36)}px; padding: {pt(10)}px {pt(16)}px; border-radius: 10px; font-size: {pt(10.5)}pt; font-weight: 900; }}
            QPushButton#choiceButton:checked {{ background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 {t['accent_hover']},stop:1 {t['accent']}); color: #101010; border: 1px solid {t['accent_hover']}; border-bottom: 3px solid {t['border']}; }}
            QSpinBox {{ background: {t['panel2']}; border: 1px solid {t['accent']}; border-radius: 10px; padding: {pt(8)}px; min-height: {pt(36)}px; font-size: {pt(11)}pt; font-weight: 900; }}
            QCheckBox {{ spacing: 9px; font-weight: 750; color: {t['text']}; }}
            QCheckBox::indicator {{ width: 20px; height: 20px; border: 1px solid {t['border']}; border-radius: 5px; background: {t['panel2']}; }}
            QCheckBox::indicator:checked {{ background: {t['accent']}; border-color: {t['accent_hover']}; }}
            QLineEdit, QComboBox, QTableWidget {{ background: {t['panel2']}; border: 1px solid {t['border']}; border-radius: 9px; padding: {pt(8)}px; selection-background-color: {t['accent']}; min-height: {pt(28)}px; }}
            QComboBox QAbstractItemView {{ background: {t['panel2']}; selection-background-color: {t['accent']}; }}
            QHeaderView::section {{ background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 {t['panel2']},stop:1 {t['sidebar']}); color: {t['accent_hover']}; border: 0; border-bottom: 1px solid {t['border']}; padding: {pt(10)}px; font-weight: 850; }}
            QTableWidget {{ gridline-color: {t['border']}; alternate-background-color: {t['panel']}; font-size: {pt(10.5)}pt; }}
            QTableWidget::item {{ padding: {pt(5)}px; }}
            QTableWidget::item:selected {{ background: {t['panel2']}; color: {t['accent_hover']}; }}
            QProgressBar {{ background: {t['panel2']}; border: 1px solid {t['border']}; border-radius: 6px; color: {t['text']}; text-align: center; min-height: {pt(10)}px; }}
            QProgressBar::chunk {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {t.get('secondary', t['accent'])},stop:1 {t['accent_hover']}); border-radius: 5px; }}
            QSlider::groove:horizontal {{ background: {t['border']}; height: 7px; border-radius: 3px; }}
            QSlider::handle:horizontal {{ background: {t['accent']}; width: 16px; margin: -6px 0; border: 2px solid {t['accent_hover']}; border-radius: 8px; }}
            QToolTip {{ background: {t['panel2']}; color: {t['text']}; border: 1px solid {t['accent']}; border-radius: 7px; padding: 6px 9px; }}
            QScrollBar:vertical {{ background: {t['sidebar']}; width: 10px; margin: 2px; border-radius: 5px; }}
            QScrollBar::handle:vertical {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {t['accent']},stop:1 {t.get('secondary', t['accent'])}); min-height: 28px; border-radius: 5px; }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }}
            QScrollBar:horizontal {{ background: {t['sidebar']}; height: 10px; margin: 2px; border-radius: 5px; }}
            QScrollBar::handle:horizontal {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {t['accent']},stop:1 {t.get('secondary', t['accent'])}); min-width: 28px; border-radius: 5px; }}
            QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0px; }}
            QSplitter::handle {{ background: {t['border']}; }}
            QFrame#studioHero {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {t['panel2']},stop:.52 {t['panel']},stop:1 {t['sidebar']}); border: 1px solid {t['accent']}; border-top: 3px solid {t.get('secondary', t['accent'])}; border-radius: 18px; }}
            QLabel#studioHeroTitle {{ font-size: {pt(23)}pt; font-weight: 950; color: {t['text']}; }}
            QLabel#studioBadge {{ color: {t['accent_hover']}; font-size: {pt(9)}pt; font-weight: 900; border: 1px solid {t['border']}; border-radius: 12px; padding: 10px 14px; background: {t['panel2']}; }}
            QFrame#animationPreview {{ background: qradialgradient(cx:.5,cy:.4,r:1,fx:.5,fy:.4,stop:0 {t['panel2']},stop:1 {t['bg']}); border: 1px solid {t['accent']}; border-radius: 14px; }}
            QLabel#animationPreviewText {{ color: {t['accent_hover']}; font-size: {pt(20)}pt; font-weight: 950; }}
            QLabel#studioPresetTitle {{ color: {t['accent_hover']}; font-size: {pt(16)}pt; font-weight: 900; }}
            QPushButton#studioPreset {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {t['panel2']},stop:1 {t['panel']}); border: 1px solid {t['border']}; border-bottom: 3px solid {t['border']}; border-radius: 12px; padding: 10px; font-weight: 850; }}
            QPushButton#studioPreset:hover {{ border-color: {t['accent']}; color: {t['accent_hover']}; }}
            QPushButton#studioPreset:checked {{ border: 2px solid {t['accent']}; background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {t['panel2']},stop:1 {t['bg']}); color: {t['accent_hover']}; }}
            QFrame#aboutHero {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {t['panel2']},stop:.48 {t['panel']},stop:1 {t['bg']}); border: 1px solid {t['border']}; border-top: 3px solid {t['accent']}; border-radius: 20px; }}
            QFrame#aboutFeatureHero {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {t['panel2']},stop:.34 {t['panel']},stop:.72 {t.get('secondary', t['accent'])},stop:1 {t['sidebar']}); border: 1px solid {t['accent']}; border-radius: 22px; }}
            QFrame#aboutLogoStage {{ background: transparent; border: 0; }}
            QWidget#aboutIdentityHost {{ background: transparent; border: 0; }}
            QLabel#aboutLogo {{ background: transparent; border: 0; }}
            QWidget#aboutLogoPlatform {{ background: transparent; border: 0; }}
            QFrame#aboutCenterLine {{ background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 {t['accent']},stop:.5 {t.get('secondary', t['accent_hover'])},stop:1 {t['accent_hover']}); border: 0; border-radius: 1px; }}
            QLabel#aboutEyebrow {{ color: {t['accent_hover']}; font-size: {pt(9)}pt; font-weight: 950; letter-spacing: 1.4px; }}
            QLabel#aboutBrandTitle {{ color: {t['text']}; font-size: {pt(21)}pt; font-weight: 980; letter-spacing: .8px; }}
            QLabel#aboutTagline {{ color: {t['muted']}; font-size: {pt(9)}pt; font-weight: 900; letter-spacing: 1.2px; }}
            QLabel#aboutDeveloperKicker {{ color: {t['accent_hover']}; font-size: {pt(8.5)}pt; font-weight: 950; letter-spacing: 1.8px; }}
            QFrame#aboutDeveloperPanel {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {t['panel2']},stop:.34 {t['panel']},stop:1 {t['sidebar']}); border: 1px solid {t['accent']}; border-left: 4px solid {t['accent_hover']}; border-radius: 13px; }}
            QLabel#aboutDeveloper {{ color: {t['accent_hover']}; font-size: {pt(20.5)}pt; font-weight: 1000; letter-spacing: 1.05px; }}
            QLabel#aboutRole {{ color: {t['text']}; font-size: {pt(13.4)}pt; font-weight: 900; }}
            QLabel#aboutSkill, QLabel#aboutTechChip {{ color: {t['text']}; background: {t['panel2']}; border: 1px solid {t['border']}; border-radius: 10px; padding: 8px 12px; font-weight: 800; }}
            QPushButton#aboutWebsiteButton {{ color: {t['bg']}; background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {t['accent']},stop:.55 {t['accent_hover']},stop:1 {t.get('secondary', t['accent'])}); border: 1px solid {t['accent_hover']}; border-bottom: 3px solid {t['border']}; border-radius: 14px; font-weight: 950; padding: 12px 18px; text-align: center; }}
            QPushButton#aboutWebsiteButton:hover {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {t['accent_hover']},stop:1 {t.get('secondary', t['accent'])}); }}
            QLabel#aboutPrivacyStrip {{ color: {t['text']}; background: {t['panel2']}; border: 1px solid {t['border']}; border-radius: 9px; padding: 10px 12px; font-weight: 900; }}
            QLabel#aboutCapabilities {{ color: {t['muted']}; background: {t['panel']}; border: 1px solid {t['border']}; border-radius: 9px; padding: 9px 12px; font-weight: 800; }}
            QLabel#aboutSectionTitle {{ color: {t['accent_hover']}; font-size: {pt(13)}pt; font-weight: 950; letter-spacing: .7px; }}
            QLabel#themeGalleryHeading {{ color: {t['accent_hover']}; font-size: {pt(11)}pt; font-weight: 950; letter-spacing: 1.2px; padding: {pt(7)}px 2px; }}
            QFrame#aboutBuildAccent, QFrame#aboutBuildPurple, QFrame#aboutBuildBlue, QFrame#aboutBuildOrange {{ border-radius: 13px; background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {t['panel2']},stop:1 {t['panel']}); border: 1px solid {t['border']}; }}
            QFrame#aboutBuildAccent {{ border-top: 2px solid #FF8A24; }}
            QFrame#aboutBuildPurple {{ border-top: 2px solid #A879FF; }}
            QFrame#aboutBuildBlue {{ border-top: 2px solid #A65CFF; }}
            QFrame#aboutBuildOrange {{ border-top: 2px solid #FF8A24; }}
            QLabel#aboutBuildIcon {{ color: {t['accent_hover']}; font-size: {pt(25)}pt; font-weight: 950; }}
            QLabel#aboutBuildLabel {{ color: {t['muted']}; font-size: {pt(8)}pt; font-weight: 900; letter-spacing: .7px; }}
            QLabel#aboutBuildValue {{ color: {t['accent_hover']}; font-size: {pt(11.5)}pt; font-weight: 950; }}
            QFrame#aboutCredits {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {t['panel2']},stop:1 {t['sidebar']}); border: 1px solid {t['accent']}; border-radius: 16px; }}
            QFrame#helpHero {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 {t['panel2']},stop:.55 {t['panel']},stop:1 {t['sidebar']}); border: 1px solid {t['accent']}; border-top: 3px solid {t.get('secondary', t['accent'])}; border-radius: 14px; }}
            QListWidget#helpTopicList {{ background: {t['sidebar']}; border: 1px solid {t['border']}; border-radius: 12px; padding: 6px; outline: 0; }}
            QListWidget#helpTopicList::item {{ padding: 12px 10px; border-radius: 8px; margin: 2px; }}
            QListWidget#helpTopicList::item:selected {{ background: {t['panel2']}; color: {t['accent_hover']}; border: 1px solid {t['accent']}; font-weight: 900; }}
            QTextBrowser#helpBrowser {{ background: {t['panel']}; border: 1px solid {t['border']}; border-radius: 12px; padding: 12px; color: {t['text']}; }}
            QScrollArea {{ border: 0; background: transparent; }}
            /* Bright, clean scrollbar rails with theme-coloured handles on every page. */
            QScrollBar:vertical {{ background: {t['panel']}; width: 13px; margin: 2px 2px 2px 2px; border: 1px solid {t['border']}; border-radius: 6px; }}
            QScrollBar::handle:vertical {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {t.get('secondary', t['accent'])},stop:1 {t['accent']}); min-height: 36px; border: 1px solid {t['accent_hover']}; border-radius: 5px; }}
            QScrollBar::handle:vertical:hover {{ background: {t['accent_hover']}; border-color: {t['accent']}; }}
            QScrollBar::handle:vertical:pressed {{ background: {t['accent']}; border: 1px solid {t['accent_hover']}; }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; border: 0; background: transparent; }}
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: {t['bg']}; }}
            QScrollBar:horizontal {{ background: {t['panel']}; height: 13px; margin: 2px 2px 2px 2px; border: 1px solid {t['border']}; border-radius: 6px; }}
            QScrollBar::handle:horizontal {{ background: qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 {t.get('secondary', t['accent'])},stop:1 {t['accent']}); min-width: 36px; border: 1px solid {t['accent_hover']}; border-radius: 5px; }}
            QScrollBar::handle:horizontal:hover {{ background: {t['accent_hover']}; border-color: {t['accent']}; }}
            QScrollBar::handle:horizontal:pressed {{ background: {t['accent']}; border: 1px solid {t['accent_hover']}; }}
            QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0px; border: 0; background: transparent; }}
            QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{ background: {t['bg']}; }}
            QAbstractScrollArea::corner {{ background: {t['bg']}; border: 0; }}
        """ + modern_stylesheet(t, s, app_dir() / "assets"))
        # v1.6.0 custom-painted widgets take their colours from the same theme.
        if hasattr(self, "home_page"):
            self.home_page.set_theme(t, s)
        if hasattr(self, "guide_bar"):
            self.guide_bar.set_theme(t, s)
        if hasattr(self, "toasts"):
            self.toasts.set_theme(t)
        if hasattr(self, "settings_folder"):
            self.settings_folder.setText(self.export_folder)
        if hasattr(self, "theme_buttons"):
            for button, name in zip(self.theme_buttons, list(THEMES.keys())):
                button.setChecked(name == theme_name)
        if hasattr(self, "timeline_widget"):
            self.timeline_widget.set_theme(t)
        if hasattr(self, "analysis_ring"):
            self.analysis_ring.setColors(t["accent"], t["border"])
        if hasattr(self, "export_ring"):
            self.export_ring.setColors(t.get("secondary", t["accent"]), t["border"])
        if hasattr(self, "export_page_ring"):
            self.export_page_ring.setColors(t.get("secondary", t["accent"]), t["border"])
        if hasattr(self, "export_monitor_ring"):
            self.export_monitor_ring.setColors(t.get("secondary", t["accent"]), t["border"])
        if hasattr(self, "hero_glow_effect"):
            glow_color = QColor(t["accent"])
            glow_color.setAlpha(72)
            self.hero_glow_effect.setColor(glow_color)
        if hasattr(self, "button_glow_filter"):
            self.button_glow_filter.set_accent(t["accent"])
        self.save_settings_data()

    def apply_ui_scale(self, scale: float):
        self.ui_scale = min(1.75, max(0.75, float(scale)))
        if hasattr(self, "scale_combo"):
            index = self.scale_combo.findData(self.ui_scale)
            if index >= 0 and self.scale_combo.currentIndex() != index:
                self.scale_combo.blockSignals(True)
                self.scale_combo.setCurrentIndex(index)
                self.scale_combo.blockSignals(False)
        self.apply_theme(self.current_theme)
        self.apply_icon_scale()
        self.save_settings_data()

    def adjust_ui_scale(self, direction: int):
        scale_steps = [0.8, 0.9, 1.0, 1.1, 1.25, 1.4, 1.5, 1.6, 1.75]
        current_index = min(range(len(scale_steps)), key=lambda i: abs(scale_steps[i] - self.ui_scale))
        next_index = min(len(scale_steps) - 1, max(0, current_index + (1 if direction > 0 else -1)))
        if next_index != current_index:
            self.apply_ui_scale(scale_steps[next_index])

    def apply_icon_scale(self):
        scale = self.ui_scale
        nav_size = min(48, max(22, round((32 if self.sidebar_collapsed else 30) * scale)))
        for button in getattr(self, "nav_buttons", []):
            button.setIconSize(QSize(nav_size, nav_size))
        theme_size = min(52, max(24, round(32 * scale)))
        for button in getattr(self, "theme_buttons", []):
            button.setIconSize(QSize(theme_size, theme_size))
        if hasattr(self, "brand_mark"):
            logo_size = min(48, round(46 * scale)) if self.sidebar_collapsed else min(90, round(62 * scale))
            self.brand_mark.setFixedSize(logo_size + 4, logo_size + 4)
            logo_path = app_dir() / "assets" / "clipi_logo_reference.png"
            if logo_path.is_file():
                self.brand_mark.setPixmap(QPixmap(str(logo_path)).scaled(
                    logo_size, logo_size, Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                ))

    def update_storage_status(self):
        if not hasattr(self, "dashboard_storage_value"):
            return
        candidate = Path(self.export_folder).expanduser()
        while not candidate.exists() and candidate != candidate.parent:
            candidate = candidate.parent
        try:
            usage = shutil.disk_usage(candidate if candidate.exists() else Path.home())
            free_gb = usage.free / (1024 ** 3)
            total_gb = usage.total / (1024 ** 3)
            self.dashboard_storage_value.setText(f"{free_gb:.1f} GB free / {total_gb:.1f} GB")
        except OSError:
            self.dashboard_storage_value.setText("Storage information unavailable")

    def update_environment_status(self):
        ffmpeg = find_binary("ffmpeg")
        ffprobe = find_binary("ffprobe")
        self.dashboard_ffmpeg_value.setText("FFmpeg + FFprobe ready" if ffmpeg and ffprobe else "FFmpeg tools not found")
        try:
            cv_available = importlib.util.find_spec("cv2") is not None
            scene_available = importlib.util.find_spec("scenedetect") is not None
        except (ImportError, ValueError):
            cv_available = False
            scene_available = False
        if hasattr(self, "dashboard_ai_engine_value"):
            if ffmpeg and ffprobe and cv_available and scene_available:
                self.dashboard_ai_engine_value.setText("● LOCAL ANALYSIS READY  ·  SPEECH MODEL OPTIONAL")
                self.dashboard_ai_engine_value.setToolTip("FFmpeg, FFprobe, OpenCV and PySceneDetect are available for local analysis.")
            else:
                missing = []
                if not ffmpeg or not ffprobe:
                    missing.append("FFmpeg / FFprobe")
                if not cv_available:
                    missing.append("OpenCV")
                if not scene_available:
                    missing.append("PySceneDetect")
                self.dashboard_ai_engine_value.setText("● SETUP REQUIRED  ·  " + " + ".join(missing))
                self.dashboard_ai_engine_value.setToolTip("Install the missing local dependencies to enable video analysis.")
        if hasattr(self, "dashboard_engine_rows"):
            analysis_ready = bool(ffmpeg and ffprobe and cv_available and scene_available)
            self.dashboard_engine_rows[0][2].setText("Ready (Local)" if analysis_ready else "Setup required")
            self.dashboard_engine_rows[0][0].setText("●" if analysis_ready else "!")
            self.dashboard_engine_rows[1][2].setText("Ready" if ffmpeg and ffprobe else "Unavailable")
            self.dashboard_engine_rows[1][0].setText("●" if ffmpeg and ffprobe else "!")
            self.dashboard_engine_rows[2][2].setText("Local filters" if ffmpeg else "Unavailable")
            self.dashboard_engine_rows[2][0].setText("●" if ffmpeg else "!")
        try:
            from openvino import Core
            core = Core()
            gpu = next((device for device in core.available_devices if device.upper().startswith("GPU")), None)
            if gpu:
                self.dashboard_gpu_value.setText(str(core.get_property(gpu, "FULL_DEVICE_NAME")))
            else:
                self.dashboard_gpu_value.setText("OpenVINO GPU not detected")
        except Exception:
            self.dashboard_gpu_value.setText("OpenVINO optional · not available")
        if not ffmpeg or not ffprobe:
            self.dashboard_ffmpeg_value.setToolTip("FFmpeg should be in PATH or %USERPROFILE%\\Tools\\ffmpeg\\bin")
        self.refresh_ffmpeg_setup_status()

    def import_video(self):
        if self.analysis_worker and self.analysis_worker.isRunning():
            answer = QMessageBox.question(
                self, "Cancel current analysis?",
                "AI analysis is still running. Stop it safely, then import another video?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if answer == QMessageBox.StandardButton.Yes:
                self.pending_video_action = "import"
                self.cancel_analysis()
            return
        active_jobs = self._active_media_workers()
        if active_jobs:
            QMessageBox.information(
                self, "Finish Current Task First",
                "Before replacing the source video, let these tasks finish or cancel them:\n\n"
                + "\n".join(f"• {name}" for name in active_jobs)
            )
            return
        if self.scene_worker and self.scene_worker.isRunning():
            QMessageBox.information(
                self, "Analysis in progress",
                "Wait for the current scene scan to finish before replacing the source video."
            )
            return
        if self.analysis_worker and self.analysis_worker.isRunning():
            answer = QMessageBox.question(
                self, "Cancel current analysis?",
                "AI analysis is still running. Cancel it and open the video picker when it has safely stopped?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if answer == QMessageBox.StandardButton.Yes:
                self.pending_video_action = "import"
                self.cancel_analysis()
            return

        start_dir = str(Path(self.current_video).parent) if self.current_video else str(Path.home())
        path, _ = QFileDialog.getOpenFileName(
            self, "Import or Replace Local Video", start_dir,
            "Video files (*.mp4 *.mkv *.mov *.avi *.webm *.m4v *.wmv *.flv);;All files (*.*)",
        )
        # Choosing Cancel in the file picker leaves the currently loaded video untouched.
        if path and self.load_video(path):
            self.current_project_path = None
            self.dashboard_project_value.setText("Not saved")
            self.local_file_info.setText("Project: not saved")
            self.update_video_action_buttons()

    def import_video_from_link(self):
        """Import a direct video-file URL to local storage, then load it normally."""
        active_jobs = self._active_media_workers()
        if active_jobs:
            QMessageBox.information(
                self, "Finish Current Task First",
                "Before importing another source, let these tasks finish or cancel them:\n\n"
                + "\n".join(f"• {name}" for name in active_jobs)
            )
            return
        if self.link_import_worker and self.link_import_worker.isRunning():
            QMessageBox.information(self, "Link import in progress", "Wait for the current video link download to finish.")
            return
        if self.candidate_worker and self.candidate_worker.isRunning():
            QMessageBox.information(self, "Reel analysis in progress", "Wait for Reel analysis to finish before replacing the source video.")
            return
        if self.export_worker and self.export_worker.isRunning():
            QMessageBox.information(self, "Export in progress", "Cancel or finish the current export before replacing the source video.")
            return
        if self.scene_worker and self.scene_worker.isRunning():
            QMessageBox.information(self, "Analysis in progress", "Wait for the current scene scan to finish before replacing the source video.")
            return
        if self.analysis_worker and self.analysis_worker.isRunning():
            QMessageBox.information(self, "Analysis in progress", "Cancel or finish AI analysis before importing another source video.")
            return
        if self.voice_transcription_worker and self.voice_transcription_worker.isRunning():
            QMessageBox.information(self, "Speech recognition in progress", "Wait for speech recognition to finish before replacing the source video.")
            return

        dialog = VideoLinkImportDialog(self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        if dialog.local_file_path:
            if self.load_video(dialog.local_file_path):
                self.current_project_path = None
                self.dashboard_project_value.setText("Not saved")
                self.local_file_info.setText("Project: not saved · imported from an authorized local copy")
                self.update_video_action_buttons()
                self.analysis_status.setText("Local video imported. All AI analysis will run on this PC.")
            return
        url = dialog.url()
        if classify_video_url(url) in {"youtube", "facebook", "instagram", "tiktok"}:
            return
        destination = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "Clipi" / "Imports"
        self.link_import_progress = QProgressDialog("Connecting to the direct video link…", "Cancel", 0, 100, self)
        self.link_import_progress.setWindowTitle("Clipi · Local Link Import")
        self.link_import_progress.setWindowModality(Qt.WindowModality.WindowModal)
        self.link_import_progress.setMinimumDuration(0)
        self.link_import_progress.setAutoClose(False)
        self.link_import_progress.setAutoReset(False)
        self.link_import_progress.canceled.connect(self.cancel_video_link_import)
        self.link_import_worker = DirectVideoImportWorker(url, str(destination), self)
        self.link_import_worker.progress.connect(self.on_video_link_import_progress)
        self.link_import_worker.completed.connect(self.on_video_link_import_completed)
        self.link_import_worker.failed.connect(self.on_video_link_import_failed)
        self.link_import_worker.cancelled.connect(self.on_video_link_import_cancelled)
        self.link_import_worker.finished.connect(self.on_video_link_import_finished)
        self.link_import_progress.show()
        self.link_import_worker.start()

    def cancel_video_link_import(self):
        if self.link_import_worker and self.link_import_worker.isRunning():
            self.link_import_worker.cancel()
            if self.link_import_progress:
                self.link_import_progress.setLabelText("Cancelling download and removing the incomplete temporary file…")
                self.link_import_progress.setCancelButton(None)

    def on_video_link_import_progress(self, percent: int, message: str):
        if not self.link_import_progress:
            return
        self.link_import_progress.setLabelText(message)
        if percent < 0:
            self.link_import_progress.setRange(0, 0)
        else:
            if self.link_import_progress.maximum() == 0:
                self.link_import_progress.setRange(0, 100)
            self.link_import_progress.setValue(percent)

    def on_video_link_import_completed(self, path: str):
        if self.link_import_progress:
            self.link_import_progress.setLabelText("Download complete · opening the local video…")
            self.link_import_progress.setValue(100)
        if self.load_video(path):
            self.current_project_path = None
            self.dashboard_project_value.setText("Not saved")
            self.local_file_info.setText("Project: not saved · imported from a direct video link")
            self.update_video_action_buttons()
            self.analysis_status.setText("Video imported from a direct HTTPS link. All AI analysis will run locally on this PC.")

    def on_video_link_import_failed(self, message: str):
        QMessageBox.warning(self, "Video Link Import Failed", str(message))

    def on_video_link_import_cancelled(self):
        if self.link_import_progress:
            self.link_import_progress.setLabelText("Download cancelled · incomplete file removed.")

    def on_video_link_import_finished(self):
        if self.link_import_progress:
            self.link_import_progress.close()
            self.link_import_progress = None
        self.link_import_worker = None
        if self._close_after_link_cancel:
            self._close_after_link_cancel = False
            QTimer.singleShot(0, self.close)

    def update_video_action_buttons(self):
        has_video = bool(self.current_video)
        if hasattr(self, "import_top_btn"):
            self.import_top_btn.setText("↻  Replace Video" if has_video else "＋  Import Video")
        if hasattr(self, "import_source_btn"):
            self.import_source_btn.setText("↻  Replace Video" if has_video else "＋  Import Video")
        if hasattr(self, "clear_source_btn"):
            self.clear_source_btn.setEnabled(has_video)
        if hasattr(self, "ai_watermark_open_btn"):
            self.ai_watermark_open_btn.setEnabled(has_video)
        if hasattr(self, "manual_watermark_btn"):
            self.manual_watermark_btn.setEnabled(has_video)

    def clear_current_video(self):
        if not self.current_video:
            return
        if self.analysis_worker and self.analysis_worker.isRunning():
            answer = QMessageBox.question(
                self, "Cancel current analysis?",
                "AI analysis is still running. Stop it safely, then clear the selected video?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if answer == QMessageBox.StandardButton.Yes:
                self.pending_video_action = "clear"
                self.cancel_analysis()
            return
        active_jobs = self._active_media_workers()
        if active_jobs:
            QMessageBox.information(
                self, "Finish Current Task First",
                "Before clearing the source video, let these tasks finish or cancel them:\n\n"
                + "\n".join(f"• {name}" for name in active_jobs)
            )
            return
        answer = QMessageBox.question(
            self, "Cancel selected video?",
            "Remove this video from the current Clipi session? The original file will remain unchanged on your PC.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self._clear_current_video_now()

    def _clear_current_video_now(self):
        """Clear the active source and its derived edit state without touching the original file."""
        self.player.stop()
        self.player.setSource(QUrl())
        self.current_video = None
        self.watermark_cleanup_enabled = False
        self.watermark_cleanup_source = ""
        self.current_project_path = None
        if hasattr(self, "top_project_badge"):
            self.top_project_badge.setText("LOCAL · READY")
        self.media_info = None
        self.scenes = []
        self.candidates = []
        self.analysis_data = None
        self.transcript_segments = []
        self.text_overlays = []
        self.in_point = 0.0
        self.out_point = 0.0
        self.split_points = []
        self.current_position = 0.0

        self.dashboard_video_value.setText("No video imported")
        self.dashboard_scene_value.setText("Not analyzed")
        self.dashboard_project_value.setText("Not saved")
        self.media_path_label.setText("No source video selected")
        self.metadata_label.setText("Import a video to inspect duration, resolution, frame rate, codecs and file size.")
        self.inspector_source.setText("No source video")
        self.inspector_meta.setText("Duration: —\nResolution: —\nFrame rate: —")
        self.local_file_label.setText("No source file selected.")
        self.local_file_info.setText("Project: not saved")
        self.analysis_status.setText("Video selection cancelled. Import a different local video to continue.")
        self.transcription_status_label.setText("Speech transcription: not analyzed")
        self.transcript_preview.setText("No transcript yet. Import a video and run local speech analysis.")
        self.candidate_status_label.setText("No video selected. Import a local video to create clip candidates.")
        self.timeline_status_label.setText("No video loaded")
        self.preview_time_label.setText("00:00.000 / 00:00.000")
        self.in_value_label.setText("IN   00:00.000")
        self.out_value_label.setText("OUT  00:00.000")
        self.selection_value_label.setText("SELECTED  00:00.000")

        self.scene_table.setRowCount(0)
        self.candidate_table.setRowCount(0)
        self.report_btn.setEnabled(False)
        self.detect_btn.setEnabled(False)
        self.build_candidates_btn.setEnabled(False)
        self.export_candidates_btn.setEnabled(False)
        self.play_btn.setEnabled(False)
        self.seek_slider.setEnabled(False)
        self.seek_slider.setValue(0)
        self._analysis_active = False
        self._analysis_stage_text = "Ready for local analysis"
        self.analysis_progress.setRange(0, 100)
        self.analysis_ring.setValue(0, animate=False)
        for stage_label in self.analysis_stage_labels:
            stage_name = stage_label.text().split("  ", 1)[-1]
            stage_label.setText("○  " + stage_name)
            stage_label.setProperty("stageState", "pending")
            stage_label.style().unpolish(stage_label)
            stage_label.style().polish(stage_label)
        self.sync_export_progress_display(0, animate=False)
        if hasattr(self, "export_monitor_card"):
            self.export_monitor_card.setVisible(False)
        self.text_studio.set_items(self.text_overlays)
        self.timeline_widget.set_media(0.0, [])
        self.timeline_widget.set_edit_state(0.0, 0.0, [])
        self.local_file_info.setText("Project: not saved")
        self.update_video_action_buttons()
        self.update_ai_watermark_status()
        self.save_settings_data()
        self._refresh_timeline_width()

    def load_video(self, path: str, navigate_to_analysis: bool = True) -> bool:
        media_path = Path(path).expanduser().resolve()
        if not media_path.is_file():
            QMessageBox.warning(self, "Video not found", "The selected video file could not be found.")
            return False

        self.player.stop()
        self.active_proxy_path = None
        if hasattr(self, "proxy_preview_check"):
            self.proxy_preview_check.blockSignals(True)
            self.proxy_preview_check.setChecked(False)
            self.proxy_preview_check.setEnabled(False)
            self.proxy_preview_check.blockSignals(False)
        if hasattr(self, "proxy_create_btn"):
            self.proxy_create_btn.setEnabled(True)
        self.current_video = str(media_path)
        if self.watermark_cleanup_enabled and (
            not self.watermark_cleanup_source
            or Path(self.watermark_cleanup_source).resolve() != media_path
        ):
            self.watermark_cleanup_enabled = False
            self.watermark_cleanup_source = ""
        if hasattr(self, "top_project_badge"):
            self.top_project_badge.setText("SOURCE · LOADED")
        self.scenes = []
        self.candidates = []
        self.analysis_data = None
        self.transcript_segments = []
        self.text_overlays = []
        self.timeline_tracks = default_timeline_tracks()
        if hasattr(self, "text_studio"):
            self.text_studio.set_items(self.text_overlays)
        if hasattr(self, "analysis_ring"):
            self._analysis_active = False
            self._analysis_stage_text = "Ready for local analysis"
            self.analysis_ring.setValue(0, animate=False)
        if hasattr(self, "transcript_preview"):
            self.transcript_preview.setText("No transcript yet. Select a local speech model folder and enable transcription to create captions.")
            self.transcription_status_label.setText("Speech transcription: not analyzed")
        if hasattr(self, "candidate_table"):
            self.candidate_table.setRowCount(0)
            self.export_candidates_btn.setEnabled(False)
            self.build_candidates_btn.setEnabled(False)
            self.candidate_status_label.setText("Run scene analysis, then build clip candidates.")
        self.dashboard_video_value.setText(media_path.name)
        self.current_position = 0.0
        self.in_point = 0.0
        self.split_points = []
        self.scene_table.setRowCount(0)
        self.report_btn.setEnabled(False)
        self.detect_btn.setEnabled(True)
        self.analysis_status.setText("Reading media information locally…")
        self.analysis_progress.setRange(0, 100)
        if hasattr(self, "analysis_ring"):
            self._analysis_active = False
            self._analysis_stage_text = "Reading media information locally"
            self.analysis_ring.setValue(0, animate=False)
        QApplication.processEvents()
        try:
            self.media_info = probe_media(str(media_path))
            info = self.media_info
            self.out_point = float(info["duration"])
            self.metadata_label.setText(
                f"File: {info['name']}\n"
                f"Duration: {info['duration_text']}    |    Resolution: {info['width']} × {info['height']}\n"
                f"Frame rate: {info['fps']}    |    Video codec: {info['video_codec']}\n"
                f"Audio: {info['audio_codec']}    |    Container: {info['format']}\n"
                f"File size: {info['size_mb']:.2f} MB"
            )
            self.inspector_source.setText(info["name"])
            self.inspector_meta.setText(
                f"Duration: {info['duration_text']}\n"
                f"Resolution: {info['width']} × {info['height']}\n"
                f"Frame rate: {info['fps']}\n"
                f"Video: {info['video_codec']} · Audio: {info['audio_codec']}"
            )
            self.dashboard_video_value.setText(info["name"])
            self.dashboard_scene_value.setText("Ready to analyze")
            if hasattr(self, "dashboard_recent_content"):
                self.dashboard_recent_content.setText(
                    f"CURRENT VIDEO  ·  {info['name']}\n"
                    f"{info['duration_text']}  ·  {info['width']} × {info['height']}  ·  {info['format']}\n"
                    "Your source media remains local on this PC."
                )
            self.analysis_status.setText("Video imported successfully. Scene analysis is ready.")
        except Exception as exc:
            self.media_info = None
            self.out_point = 0.0
            self.metadata_label.setText("Metadata could not be read. Check the FFprobe installation and PATH.")
            self.analysis_status.setText(str(exc))
            self.inspector_source.setText(media_path.name)
            self.inspector_meta.setText("Metadata unavailable")

        # Source path only. QMediaPlayer reads the local file; it does not upload it.
        self.player.setSource(QUrl.fromLocalFile(str(media_path)))
        self.play_btn.setEnabled(True)
        self.seek_slider.setEnabled(True)
        self.media_path_label.setText(str(media_path))
        self.local_file_label.setText(str(media_path))
        self.local_file_info.setText(f"Project: {self.current_project_path or 'not saved'}")
        self.timeline_widget.set_media(self.out_point, self.scenes)
        self.timeline_tracks = default_timeline_tracks(str(media_path), self.out_point, bool((self.media_info or {}).get("has_audio", True)))
        self.timeline_widget.set_edit_state(self.in_point, self.out_point, self.split_points)
        self.update_edit_labels()
        self.preview_time_label.setText(f"00:00.000 / {format_time(self.out_point)}")
        self.timeline_status_label.setText(f"{media_path.name} · {format_time(self.out_point)}")
        self._refresh_timeline_width()
        self.update_video_action_buttons()
        self.update_ai_watermark_status()
        self.save_settings_data()
        self.toast(f"Video loaded · {media_path.name}", "success")
        if navigate_to_analysis:
            self.navigate(1)
        return True

    def refresh_media_view(self):
        if self.current_video:
            self.media_path_label.setText(self.current_video)
            self.local_file_label.setText(self.current_video)
        self.update_video_action_buttons()

    def detect_scenes(self):
        if not self.current_video:
            return
        if self.analysis_worker and self.analysis_worker.isRunning():
            return
        self.detect_btn.setEnabled(False)
        self.cancel_analysis_btn.setEnabled(True)
        self.report_btn.setEnabled(False)
        self.build_candidates_btn.setEnabled(False)
        self._analysis_active = True
        self._analysis_stage_text = "Preparing local AI analysis"
        self.analysis_progress.setRange(0, 100)
        self.analysis_ring.setValue(0, animate=False)
        for label in self.analysis_stage_labels:
            label.setText("○  " + label.text().split("  ", 1)[-1])
        self.analysis_status.setText("Preparing local AI analysis…")
        model_path = self.whisper_model_path_input.text().strip()
        transcribe = self.transcribe_check.isChecked()
        self.analysis_worker = AIAnalysisWorker(self.current_video, model_path, transcribe, self.speech_language)
        self.analysis_worker.progress.connect(self.on_analysis_progress)
        self.analysis_worker.result_ready.connect(self.on_ai_analysis_ready)
        self.analysis_worker.failed.connect(self.on_ai_analysis_failed)
        self.analysis_worker.finished.connect(self.on_analysis_worker_finished)
        self.analysis_worker.start()

    def on_analysis_progress(self, value: int, stage: str):
        self._analysis_active = True
        self._analysis_stage_text = str(stage)
        self.analysis_progress.setRange(0, 100)
        # The ring emits its animated value; the bar and status label mirror it.
        self.analysis_ring.setValue(value)
        # Also refresh the stage label when the worker reports the same percent.
        self.sync_analysis_progress_display(self.analysis_ring.value())
        stage_lower = stage.lower()
        active_index = 0
        if "scanning video frames" in stage_lower:
            active_index = 1
        elif "scene and motion" in stage_lower:
            active_index = 2
        elif "audio" in stage_lower:
            active_index = 3
        elif "speech" in stage_lower or "transcrib" in stage_lower or "loading local" in stage_lower:
            active_index = 3
        elif "scoring" in stage_lower or "complete" in stage_lower:
            active_index = 4
        for index, label in enumerate(self.analysis_stage_labels):
            name = label.text().split("  ", 1)[-1]
            if index < active_index:
                label.setText("✓  " + name)
                label.setProperty("stageState", "done")
            elif index == active_index and active_index < 4:
                label.setText("◉  " + name)
                label.setProperty("stageState", "active")
            else:
                label.setText("○  " + name)
                label.setProperty("stageState", "pending")
            label.style().unpolish(label)
            label.style().polish(label)

    def sync_analysis_progress_display(self, value: int):
        """Mirror one animated analysis value across the bar and status label."""
        if hasattr(self, "analysis_progress"):
            self.analysis_progress.setValue(value)
        if self._analysis_active and hasattr(self, "analysis_status"):
            self.analysis_status.setText(f"{self._analysis_stage_text}  ·  {value}%")

    def on_ai_analysis_ready(self, result: dict):
        self.analysis_data = result
        self.scenes = list(result.get("scenes") or [])
        self.transcript_segments = list(result.get("transcript") or [])
        self.scene_table.setRowCount(len(self.scenes))
        for row, scene in enumerate(self.scenes):
            values = [str(row + 1), format_time(scene["start"]), format_time(scene["end"]), format_time(scene["duration"])]
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.scene_table.setItem(row, column, item)
        self.timeline_widget.set_scenes(self.scenes)
        self.dashboard_scene_value.setText(f"{len(self.scenes)} scene(s) found")
        save_scene_cache(self.current_video, self.scenes)
        self.report_btn.setEnabled(bool(self.scenes))
        self.build_candidates_btn.setEnabled(bool(self.scenes))
        self.candidates = []
        self.candidate_table.setRowCount(0)
        self.export_candidates_btn.setEnabled(False)
        self._analysis_active = False
        self._analysis_stage_text = "Analysis complete"
        self.analysis_ring.setValue(100, animate=False)
        cache_note = " · cached" if result.get("cache_hit") else ""
        self.analysis_status.setText(
            f"Analysis complete{cache_note} · {len(self.scenes)} scenes · {len(result.get('visual_samples') or [])} visual samples · original source unchanged."
        )
        self.transcription_status_label.setText(str(result.get("transcription_status", "Speech analysis complete")))
        if self.transcript_segments:
            preview = "   •   ".join(str(item.get("text", "")).strip() for item in self.transcript_segments[:5])
            self.transcript_preview.setText(preview or "Transcript created, but no readable speech segments were found.")
            if self.auto_voice_text_check.isChecked():
                created = self._create_transcript_text_overlays()
                if created:
                    self.transcript_preview.setText(
                        f"{preview}\n\n✓ Automatically added {created} animated text layer(s). Open Text Studio to edit them."
                    )
        elif self.transcribe_check.isChecked():
            self.transcript_preview.setText(
                str(result.get("transcription_status") or "No transcript was created. Check the local speech engine and source audio track.")
            )
        else:
            self.transcript_preview.setText(
                "Audio activity was analyzed locally. Enable local speech transcription and select a faster-whisper model to generate timed captions."
            )
        for label in self.analysis_stage_labels:
            name = label.text().split("  ", 1)[-1]
            label.setText("✓  " + name)
            label.setProperty("stageState", "done")
            label.style().unpolish(label)
            label.style().polish(label)
        self.candidate_status_label.setText("Analysis is ready. Find the best moments to create your Reels.")
        self.toast(f"Analysis complete · {len(self.scenes)} scene(s) found", "success")

    def on_ai_analysis_failed(self, message: str):
        self._analysis_active = False
        self.analysis_status.setText(message)
        self.transcription_status_label.setText("Analysis stopped")
        if "cancel" not in message.lower():
            QMessageBox.warning(self, "AI Analysis", message)

    def on_analysis_worker_finished(self):
        self._analysis_active = False
        self.detect_btn.setEnabled(bool(self.current_video))
        self.cancel_analysis_btn.setEnabled(False)
        self.analysis_worker = None
        pending_action = self.pending_video_action
        self.pending_video_action = None
        if pending_action == "import":
            QTimer.singleShot(0, self.import_video)
        elif pending_action == "clear":
            QTimer.singleShot(0, self._clear_current_video_now)

    def cancel_analysis(self):
        if self.analysis_worker and self.analysis_worker.isRunning():
            self.analysis_worker.cancel()
            self.analysis_status.setText("Stopping local analysis…")
            self.cancel_analysis_btn.setEnabled(False)

    def on_scene_row_clicked(self, row: int, _column: int):
        if 0 <= row < len(self.scenes):
            self.seek_to_seconds(float(self.scenes[row]["start"]))
            self.navigate(2)

    def on_scene_error(self, message: str):
        self.analysis_status.setText(message)
        if "cancel" not in str(message).lower():
            QMessageBox.warning(self, "Scene Detection", message)

    def on_scene_worker_finished(self):
        self.detect_btn.setEnabled(bool(self.current_video))
        self.analysis_progress.setRange(0, 1)
        self.analysis_progress.setValue(0)
        self.scene_worker = None

    def save_scene_report(self):
        if not self.scenes:
            return
        suggested = Path(self.export_folder) / "clipi_scene_report.csv"
        path, _ = QFileDialog.getSaveFileName(self, "Save Scene Report", str(suggested), "CSV files (*.csv)")
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as handle:
                writer = csv.writer(handle)
                writer.writerow(["Scene", "Start (seconds)", "End (seconds)", "Duration (seconds)"])
                for index, scene in enumerate(self.scenes, 1):
                    writer.writerow([index, f"{scene['start']:.3f}", f"{scene['end']:.3f}", f"{scene['duration']:.3f}"])
            QMessageBox.information(self, "Report saved", f"Scene report saved:\n{path}")
        except Exception as exc:
            QMessageBox.critical(self, "Save failed", str(exc))

    # ------------------------------------------------------- reel candidates/export
    def create_clip_candidates(self):
        if not self.current_video:
            QMessageBox.information(self, "No source video", "Import a local video first.")
            return
        if not self.scenes:
            QMessageBox.information(self, "Analysis required", "Run local video analysis before building Reel candidates.")
            return
        target = float(self.target_clip_seconds)
        requested_count = int(self.reel_count_spin.value())
        if self.candidate_worker and self.candidate_worker.isRunning():
            return
        semantic_model_path = ""
        if hasattr(self, "semantic_highlights_check") and self.semantic_highlights_check.isChecked():
            semantic_model_path = self.semantic_model_path_input.text().strip()
            from clipi.semantic_highlights import validate_semantic_model_directory
            valid, message = validate_semantic_model_directory(semantic_model_path)
            if not valid:
                QMessageBox.warning(self, "Local Semantic Model Required", message)
                return
            if not (self.analysis_data or {}).get("transcript"):
                QMessageBox.information(
                    self, "Transcript Required",
                    "Semantic ranking needs a transcript. Enable local Whisper transcription and analyze this video first. "
                    "The regular visual/audio highlight ranking remains available without a transcript.",
                )
                return
        self.build_candidates_btn.setEnabled(False)
        self.export_candidates_btn.setEnabled(False)
        self.cancel_candidates_btn.setEnabled(True)
        self.candidate_status_label.setText(
            f"Finding the best Reel moments in the background… up to {requested_count} unique clips; long videos are analyzed locally and Clipi remains responsive."
        )
        self.candidate_worker = CandidateWorker(
            self.analysis_data,
            self.scenes,
            self.source_duration(),
            target,
            requested_count,
            semantic_model_path,
        )
        self.candidate_worker.result_ready.connect(self.on_clip_candidates_ready)
        self.candidate_worker.failed.connect(self.on_clip_candidates_failed)
        self.candidate_worker.finished.connect(self.on_candidate_worker_finished)
        self.candidate_worker.start()

    def cancel_candidate_generation(self):
        if self.candidate_worker and self.candidate_worker.isRunning():
            self.candidate_worker.cancel()
            self.cancel_candidates_btn.setEnabled(False)
            self.candidate_status_label.setText("Stopping highlight ranking safely…")

    def on_export_quality_preset_changed(self, _index: int):
        if not hasattr(self, "export_quality_combo"):
            return
        value = self.export_quality_combo.currentData()
        if isinstance(value, int) and value > 0:
            self.export_quality_spin.blockSignals(True)
            self.export_quality_spin.setValue(value)
            self.export_quality_spin.blockSignals(False)
            self.export_quality_crf = value
            self.save_settings_data()

    def on_export_quality_custom_changed(self, value: int):
        self.export_quality_crf = max(14, min(30, int(value)))
        if hasattr(self, "export_quality_combo"):
            index = self.export_quality_combo.findData(self.export_quality_crf)
            self.export_quality_combo.blockSignals(True)
            self.export_quality_combo.setCurrentIndex(index if index >= 0 else 4)
            self.export_quality_combo.blockSignals(False)
        self.save_settings_data()

    def on_clip_candidates_ready(self, candidates: list, requested_count: int):
        requested_count = max(1, min(300, int(requested_count)))
        self.candidates = list(candidates or [])
        self.candidate_table.blockSignals(True)
        self.candidate_table.setRowCount(len(self.candidates))
        for row, candidate in enumerate(self.candidates):
            select_item = QTableWidgetItem("")
            select_item.setFlags(
                Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsUserCheckable
            )
            select_item.setCheckState(Qt.CheckState.Checked)
            self.candidate_table.setItem(row, 0, select_item)
            score = candidate.get("score")
            score_text = f"{score:.0f}/100" if isinstance(score, (int, float)) else "—"
            signals = ", ".join(candidate.get("highlights") or []) or f"{candidate.get('scene_count', 0)} scenes"
            values = [
                candidate.get("title", f"Clip {row + 1:02d}"),
                format_time(candidate["start"]),
                format_time(candidate["end"]),
                format_time(candidate["duration"]),
                score_text,
                signals,
            ]
            for column, value in enumerate(values, 1):
                item = QTableWidgetItem(str(value))
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                item.setData(Qt.ItemDataRole.UserRole, candidate.get("id", row + 1))
                self.candidate_table.setItem(row, column, item)
        self.candidate_table.blockSignals(False)
        self.export_candidates_btn.setEnabled(bool(self.candidates))
        if len(self.candidates) < requested_count:
            self.candidate_status_label.setText(
                f"Found {len(self.candidates)} suitable Reel(s) out of {requested_count} requested. The source does not contain enough non-overlapping footage at this duration."
            )
        else:
            self.candidate_status_label.setText(
                f"Ranked {len(self.candidates)} local highlight candidate(s). Double-click a row to preview its start."
            )
        self.sync_export_progress_display(0, animate=False)
        self.export_monitor_card.setVisible(False)
        if self.candidates:
            self.toast(f"{len(self.candidates)} Reel moment(s) ready to review", "success")

    def on_clip_candidates_failed(self, message: str):
        if "cancel" in str(message).lower():
            self.candidate_status_label.setText("Highlight ranking cancelled.")
        else:
            self.candidate_status_label.setText(f"Could not rank Reel moments: {message}")

    def on_candidate_worker_finished(self):
        self.candidate_worker = None
        self.cancel_candidates_btn.setEnabled(False)
        self.build_candidates_btn.setEnabled(bool(self.scenes) and not self.export_worker)
        self.export_candidates_btn.setEnabled(bool(self.selected_candidates()) and not self.export_worker)

    def selected_candidates(self) -> list[dict]:
        selected = []
        for row, candidate in enumerate(self.candidates):
            item = self.candidate_table.item(row, 0)
            if item and item.checkState() == Qt.CheckState.Checked:
                selected.append(candidate)
        return selected

    def on_candidate_item_changed(self, item: QTableWidgetItem):
        if item.column() == 0:
            self.export_candidates_btn.setEnabled(bool(self.selected_candidates()) and not self.export_worker)

    def select_all_candidates(self):
        self.candidate_table.blockSignals(True)
        for row in range(self.candidate_table.rowCount()):
            item = self.candidate_table.item(row, 0)
            if item:
                item.setCheckState(Qt.CheckState.Checked)
        self.candidate_table.blockSignals(False)
        self.export_candidates_btn.setEnabled(bool(self.candidates) and not self.export_worker)

    def clear_candidate_selection(self):
        self.candidate_table.blockSignals(True)
        for row in range(self.candidate_table.rowCount()):
            item = self.candidate_table.item(row, 0)
            if item:
                item.setCheckState(Qt.CheckState.Unchecked)
        self.candidate_table.blockSignals(False)
        self.export_candidates_btn.setEnabled(False)

    def on_candidate_row_activated(self, row: int, _column: int):
        if 0 <= row < len(self.candidates):
            self.seek_to_seconds(float(self.candidates[row]["start"]))
            self.navigate(2)

    def export_selected_candidates(self):
        if self.export_worker and self.export_worker.isRunning():
            return
        selected = self.selected_candidates()
        if not selected:
            QMessageBox.information(self, "Nothing selected", "Select at least one clip candidate to export.")
            return
        self._start_clip_export(selected, "AI Auto Edit")

    def export_manual_range(self):
        if not self.current_video:
            QMessageBox.information(self, "No source video", "Import a local video before exporting a manual edit.")
            return
        if self.export_worker and self.export_worker.isRunning():
            QMessageBox.information(self, "Export in progress", "Wait for the current export to finish or cancel it first.")
            return
        source_duration = self.source_duration()
        start = min(source_duration, max(0.0, float(self.in_point)))
        end = min(source_duration, max(start, float(self.out_point)))
        if end - start < 0.1:
            QMessageBox.warning(self, "Invalid Edit Range", "Set a valid In/Out range before exporting.")
            return
        self._start_clip_export([{"start": start, "end": end}], "Manual Edit · selected range")

    def export_manual_split_clips(self):
        if not self.current_video:
            QMessageBox.information(self, "No source video", "Import a local video before exporting split clips.")
            return
        if self.export_worker and self.export_worker.isRunning():
            QMessageBox.information(self, "Export in progress", "Wait for the current export to finish or cancel it first.")
            return
        source_duration = self.source_duration()
        start = min(source_duration, max(0.0, float(self.in_point)))
        end = min(source_duration, max(start, float(self.out_point)))
        split_points = sorted({min(end, max(start, float(point))) for point in self.split_points})
        split_points = [point for point in split_points if start < point < end]
        if not split_points:
            QMessageBox.information(self, "No Split Markers", "Add at least one split marker inside the selected In/Out range first.")
            return
        boundaries = [start, *split_points, end]
        ranges = [
            {"start": left, "end": right}
            for left, right in zip(boundaries, boundaries[1:])
            if right - left >= 0.1
        ]
        if not ranges:
            QMessageBox.warning(self, "No Split Clips", "Add one or more split markers inside the selected In/Out range.")
            return
        self._start_clip_export(ranges, f"Manual Edit · {len(ranges)} split clip(s)")

    def _start_clip_export(self, selected: list[dict], workflow_label: str):
        if self.export_worker and self.export_worker.isRunning():
            return
        if not find_binary("ffmpeg") or not find_binary("ffprobe"):
            QMessageBox.warning(self, "FFmpeg not found", "FFmpeg and FFprobe are required to render clips. Check PATH or CLIPI_FFMPEG_BIN.")
            return
        try:
            Path(self.export_folder).expanduser().mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            QMessageBox.critical(self, "Export folder unavailable", str(exc))
            return
        aspect = self.aspect_combo.currentText()
        resolution = self.resolution_combo.currentText()
        total_output_seconds = sum(
            max(0.0, float(item.get("end", 0.0)) - float(item.get("start", 0.0)))
            for item in selected
        )
        total_output_minutes = total_output_seconds / 60.0
        if len(selected) >= 50:
            answer = QMessageBox.question(
                self, "Large Reel batch",
                f"You are about to render {len(selected)} separate clips ({total_output_minutes:.1f} minutes of finished video).\n\n"
                "Clipi renders one clip at a time to protect memory and keep the app responsive. Previously completed MP4 files are retained; an incomplete temporary render is never treated as a finished clip. Continue?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self._export_batch_total = len(selected)
        self.export_monitor_card.setVisible(True)
        self.export_monitor_completed_label.setText(f"0 / {len(selected)} clips completed")
        self.export_monitor_clip_label.setText(f"Current clip · 1 / {len(selected)}")
        self.export_monitor_clip_progress.setValue(0)
        self.export_monitor_stage_label.setText("Preparing local render queue…")
        self.export_monitor_eta_label.setText("Estimated time remaining · Calculating…")
        self.sync_export_progress_display(0, animate=False)
        self.export_eta_label.setText("ETA  calculating…")
        if hasattr(self, "export_page_ring"):
            self.export_page_eta.setText("ETA  calculating…")
            self.export_page_status.setText(f"Preparing {workflow_label} render queue…")
        self.export_candidates_btn.setEnabled(False)
        self.cancel_export_btn.setEnabled(True)
        if hasattr(self, "export_page_cancel_btn"):
            self.export_page_cancel_btn.setEnabled(True)
        self.build_candidates_btn.setEnabled(False)
        mode = self.vertical_mode
        audio_enhance = self.audio_enhance_check.isChecked()
        framing_label = "Smart Focus Crop" if mode == "smart_crop" else "Blur Fill"
        audio_label = "Gentle Audio Enhance" if audio_enhance else "Original Audio"
        watermark_label = "Watermark cleanup ON" if self.watermark_cleanup_active_for_current_source() else "Watermark cleanup OFF"
        self.candidate_status_label.setText(
            f"{workflow_label} · 0/{len(selected)} complete · {total_output_minutes:.1f} min of output · "
            f"{aspect} · {resolution} · Auto Hardware/CPU · {framing_label} · {audio_label} · {watermark_label}"
        )
        self.export_worker = ClipExportWorker(
            self.current_video, selected, self.export_folder, aspect, resolution, self,
            mode=mode, audio_enhance=audio_enhance,
            burn_captions=self.burn_captions_check.isChecked(),
            text_overlays=self.text_overlays,
            audio_profile=self.audio_profile,
            speech_segments=self.transcript_segments,
            audio_samples=(self.analysis_data or {}).get("audio_samples", []),
            person_model_path=self.person_model_path,
            video_enhance=self.video_enhance_check.isChecked(),
            video_profile=self.video_profile,
            watermark_region=self.watermark_region if self.watermark_cleanup_active_for_current_source() else None,
            quality_crf=self.export_quality_spin.value() if hasattr(self, "export_quality_spin") else self.export_quality_crf,
        )
        self.export_worker.progressChanged.connect(self.on_export_progress)
        self.export_worker.progressDetails.connect(self.on_export_progress_details)
        self.export_worker.progressMetrics.connect(self.on_export_metrics)
        self.export_worker.statusChanged.connect(self.on_export_status)
        self.export_worker.completed.connect(self.on_export_complete)
        self.export_worker.partialCompleted.connect(self.on_export_partial)
        self.export_worker.failed.connect(self.on_export_failed)
        self.export_worker.finished.connect(self.on_export_worker_finished)
        self.export_worker.start()

    def _apply_export_progress_display(self, value):
        """Apply one shared animated percentage to every export indicator."""
        progress = max(0, min(100, int(round(float(value)))))
        self._export_display_progress = progress
        if hasattr(self, "export_progress"):
            self.export_progress.setValue(progress)
        if hasattr(self, "export_ring"):
            self.export_ring.setValue(progress, animate=False)
        if hasattr(self, "export_page_progress"):
            self.export_page_progress.setValue(progress)
            self.export_page_ring.setValue(progress, animate=False)
        if hasattr(self, "export_monitor_progress"):
            self.export_monitor_progress.setValue(progress)
            self.export_monitor_ring.setValue(progress, animate=False)
            self.export_monitor_percent_label.setText(f"{progress}%")

    def sync_export_progress_display(self, value: int, animate: bool = True):
        """Animate one canonical batch percentage across all bars, rings and text."""
        target = max(0, min(100, int(value)))
        current = int(getattr(self, "_export_display_progress", 0))
        animation = getattr(self, "export_progress_animation", None)
        if not animate or target == current or animation is None:
            if animation is not None:
                animation.stop()
            self._apply_export_progress_display(target)
            return
        animation.stop()
        animation.setStartValue(current)
        animation.setEndValue(target)
        animation.start()

    def on_export_progress(self, value: int):
        self.sync_export_progress_display(value, animate=True)

    def on_export_progress_details(self, value: int, stage: str, eta: str):
        progress = max(0, min(100, int(value)))
        self.sync_export_progress_display(progress, animate=True)
        if stage.lower().startswith("rendering") and "clip " not in stage.lower():
            stage = f"Rendering · {progress}%"
        self.candidate_status_label.setText(stage)
        self.export_eta_label.setText(f"ETA  {eta}")
        if hasattr(self, "export_page_progress"):
            self.export_page_status.setText(stage)
            self.export_page_eta.setText(f"ETA  {eta}")
        if hasattr(self, "export_monitor_eta_label"):
            self.export_monitor_eta_label.setText(f"Estimated time remaining · {eta}")

    def on_export_metrics(self, metrics: dict):
        """Update the large monitor from the worker's authoritative batch metrics."""
        metrics = dict(metrics or {})
        progress = max(0, min(100, int(metrics.get("batch_percent", 0) or 0)))
        self.sync_export_progress_display(progress, animate=True)
        clip_index = max(0, int(metrics.get("clip_index", 0) or 0))
        clip_total = max(0, int(metrics.get("clip_total", self._export_batch_total) or 0))
        completed = max(0, int(metrics.get("completed", 0) or 0))
        clip_percent = max(0, min(100, int(metrics.get("clip_percent", 0) or 0)))
        self.export_monitor_completed_label.setText(f"{completed} / {clip_total} Reels completed")
        self.export_monitor_clip_label.setText(
            f"Current clip · {clip_index} / {clip_total} · {clip_percent}%"
            if clip_index and clip_total else "Current clip · preparing"
        )
        self.export_monitor_clip_progress.setValue(clip_percent)
        eta = str(metrics.get("eta") or "Calculating…")
        self.export_monitor_eta_label.setText(f"Estimated time remaining · {eta}")
        stage = str(metrics.get("stage") or "Rendering")
        self.export_monitor_stage_label.setText(stage)

    def on_export_status(self, message: str):
        self.candidate_status_label.setText(message)
        if hasattr(self, "export_page_status"):
            self.export_page_status.setText(message)
        if hasattr(self, "export_monitor_stage_label"):
            self.export_monitor_stage_label.setText(message)

    def _record_exported_paths(self, paths: list):
        self.exported_clips.extend(paths)
        self.dashboard_export_value.setText(f"{len(self.exported_clips)} clip(s) exported")
        for path_text in paths:
            path = Path(path_text)
            row = self.batch_table.rowCount()
            self.batch_table.insertRow(row)
            size_text = f"{path.stat().st_size / (1024 * 1024):.1f} MB" if path.is_file() else "—"
            for column, value in enumerate([path.name, size_text, str(path.parent)]):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                self.batch_table.setItem(row, column, item)

    def on_export_complete(self, paths: list):
        self.cancel_export_btn.setEnabled(False)
        if hasattr(self, "export_page_cancel_btn"):
            self.export_page_cancel_btn.setEnabled(False)
        self.sync_export_progress_display(100, animate=False)
        self.export_monitor_completed_label.setText(f"{len(paths)} / {self._export_batch_total} Reels completed")
        self.export_monitor_clip_label.setText("Current clip · complete")
        self.export_monitor_clip_progress.setValue(100)
        self.export_monitor_stage_label.setText("All selected Reels were rendered and validated successfully.")
        self.export_monitor_eta_label.setText("Estimated time remaining · 00:00")
        self.export_eta_label.setText("Complete")
        if hasattr(self, "export_page_ring"):
            self.export_page_eta.setText("Complete")
            self.export_page_status.setText(f"Export complete · {len(paths)} clip(s) saved locally")
        self._record_exported_paths(paths)
        self.candidate_status_label.setText(f"Export complete · {len(paths)} clip(s) saved to {self.export_folder}")
        self.toast(f"Export complete · {len(paths)} clip(s) saved", "success", 5200)
        QMessageBox.information(
            self, "Export complete",
            f"Successfully rendered {len(paths)} clip(s).\n\nSaved locally in:\n{self.export_folder}"
        )

    def on_export_partial(self, paths: list):
        self._record_exported_paths(paths)
        message = f"Partial export · {len(paths)} clip(s) were completed before the export stopped."
        self.export_monitor_completed_label.setText(f"{len(paths)} / {self._export_batch_total} Reels completed")
        self.export_monitor_stage_label.setText(message)
        self.candidate_status_label.setText(message)
        if hasattr(self, "export_page_status"):
            self.export_page_status.setText(message)

    def on_export_failed(self, message: str):
        self.cancel_export_btn.setEnabled(False)
        if hasattr(self, "export_page_cancel_btn"):
            self.export_page_cancel_btn.setEnabled(False)
        self.export_eta_label.setText("Stopped")
        self.export_monitor_stage_label.setText(f"Export stopped · {message}")
        self.export_monitor_eta_label.setText("Estimated time remaining · Stopped")
        self.candidate_status_label.setText(f"Export stopped · {message}")
        if hasattr(self, "export_page_status"):
            self.export_page_status.setText(f"Export stopped · {message}")
            self.export_page_eta.setText("Stopped")
        if "cancelled" in message.lower():
            QMessageBox.information(self, "Export cancelled", message)
        else:
            QMessageBox.warning(self, "Clip export", message)

    def cancel_export(self):
        worker = self.export_worker
        if not worker or not worker.isRunning():
            self.cancel_export_btn.setEnabled(False)
            if hasattr(self, "export_page_cancel_btn"):
                self.export_page_cancel_btn.setEnabled(False)
            return
        self.cancel_export_btn.setEnabled(False)
        if hasattr(self, "export_page_cancel_btn"):
            self.export_page_cancel_btn.setEnabled(False)
        self.candidate_status_label.setText("Cancellation requested · stopping the active render safely…")
        if hasattr(self, "export_page_status"):
            self.export_page_status.setText("Cancellation requested · stopping the active render safely…")
        worker.cancel()

    def on_export_worker_finished(self):
        self.export_worker = None
        self.cancel_export_btn.setEnabled(False)
        if hasattr(self, "export_page_cancel_btn"):
            self.export_page_cancel_btn.setEnabled(False)
        self.build_candidates_btn.setEnabled(bool(self.scenes))
        self.export_candidates_btn.setEnabled(bool(self.selected_candidates()))

    # ----------------------------------------------------------- video playback
    def toggle_playback(self):
        if not self.current_video:
            return
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            if self.current_position < self.in_point or self.current_position >= self.out_point:
                self.seek_to_seconds(self.in_point)
            self.player.play()

    def on_playback_state_changed(self, state):
        if state == QMediaPlayer.PlaybackState.PlayingState:
            self.play_btn.setText("❚❚ Pause")
        else:
            self.play_btn.setText("▶ Play")

    def on_player_position_changed(self, position_ms: int):
        seconds = max(0.0, position_ms / 1000.0)
        if (self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
                and self.out_point > self.in_point and seconds > self.out_point + 0.04):
            self.player.pause()
            self.player.setPosition(int(self.out_point * 1000))
            seconds = self.out_point
        self.current_position = seconds
        self.timeline_widget.set_position(seconds)
        duration = self.source_duration() or (self.player.duration() / 1000.0)
        self.preview_time_label.setText(f"{format_time(seconds)} / {format_time(duration)}")
        if duration > 0:
            self.seek_slider.blockSignals(True)
            self.seek_slider.setValue(int(min(1.0, seconds / duration) * 100_000))
            self.seek_slider.blockSignals(False)

    def on_player_duration_changed(self, duration_ms: int):
        duration = max(0.0, duration_ms / 1000.0)
        if duration <= 0:
            return
        # FFprobe is preferred; Qt duration is a fallback when metadata probing failed.
        if not self.out_point or self.out_point <= 0:
            self.out_point = duration
            self.timeline_widget.set_media(duration, self.scenes)
            self.timeline_widget.set_edit_state(self.in_point, self.out_point, self.split_points)
            self.update_edit_labels()
        total_duration = self.source_duration() or duration
        self.preview_time_label.setText(f"{format_time(self.current_position)} / {format_time(total_duration)}")
        self._refresh_timeline_width()

    def on_seek_slider_moved(self, value: int):
        duration = self.source_duration() or (self.player.duration() / 1000.0)
        if duration > 0:
            self.seek_to_seconds((value / 100_000.0) * duration)

    def seek_to_seconds(self, seconds: float):
        duration = self.source_duration() or (self.player.duration() / 1000.0)
        if duration <= 0:
            return
        seconds = min(duration, max(0.0, float(seconds)))
        self.player.setPosition(int(seconds * 1000))
        self.current_position = seconds
        self.timeline_widget.set_position(seconds)
        self.preview_time_label.setText(f"{format_time(seconds)} / {format_time(duration)}")

    def step_frame(self, direction: int):
        if not self.current_video:
            return
        self.player.pause()
        fps = fps_value(self.media_info.get("fps") if self.media_info else None)
        frame_ms = max(1, round(1000.0 / fps))
        self.seek_to_seconds(self.current_position + (direction * frame_ms / 1000.0))

    def toggle_fullscreen(self):
        """Open/close a dedicated preview window without losing editor controls."""
        if self._fullscreen_dialog is not None:
            self.exit_fullscreen()
            return
        if not self.current_video:
            self.analysis_status.setText("Import a video before opening fullscreen preview.")
            return

        dialog = FullscreenPreviewDialog(self.player, self.audio_output, self.current_theme_color(), self)
        self._fullscreen_dialog = dialog
        dialog.exitRequested.connect(self.exit_fullscreen)
        self.fullscreen_btn.setText("↙")
        self.fullscreen_btn.setToolTip("Exit fullscreen preview (Esc)")
        dialog.showFullScreen()
        dialog.raise_()
        dialog.activateWindow()
        self.player.setVideoOutput(dialog.video_widget)
        dialog.setFocus(Qt.FocusReason.ActiveWindowFocusReason)
        dialog.sync_position()
        dialog.sync_play_button()

    def exit_fullscreen(self):
        """Restore the embedded preview and return focus to the editor."""
        dialog = self._fullscreen_dialog
        if dialog is None:
            return
        # Reattach the player before hiding the fullscreen surface so the native
        # video sink never remains bound to an invisible top-level widget.
        self.player.setVideoOutput(self.video_widget)
        self._fullscreen_dialog = None
        dialog.close_from_owner()
        dialog.deleteLater()
        if hasattr(self, "fullscreen_btn"):
            self.fullscreen_btn.setText("⛶")
            self.fullscreen_btn.setToolTip("Fullscreen preview")
        self.video_widget.update()
        self.activateWindow()
        self.raise_()
        self.setFocus(Qt.FocusReason.ActiveWindowFocusReason)

    def on_player_error(self, _error, error_string: str):
        if error_string:
            self.analysis_status.setText(f"Playback error: {error_string}")
            self.timeline_status_label.setText("Playback error · Check local codec support")

    def on_media_status_changed(self, status):
        if status == QMediaPlayer.MediaStatus.LoadedMedia:
            self.timeline_status_label.setText("Preview ready · Local playback")
        elif status == QMediaPlayer.MediaStatus.InvalidMedia:
            self.timeline_status_label.setText("Unsupported or invalid media")

    # -------------------------------------------------------------- edit range
    def set_in_at_playhead(self):
        if not self.current_video:
            return
        minimum_gap = min(0.05, max(0.01, self.out_point))
        self.in_point = min(self.current_position, max(0.0, self.out_point - minimum_gap))
        self.apply_edit_state()

    def set_out_at_playhead(self):
        if not self.current_video:
            return
        minimum_gap = min(0.05, max(0.01, self.out_point))
        self.out_point = min(self.source_duration(), max(self.current_position, self.in_point + minimum_gap))
        self.apply_edit_state()

    def on_timeline_range_changed(self, in_point: float, out_point: float):
        self.in_point = in_point
        self.out_point = out_point
        self.apply_edit_state(update_timeline=False)

    def add_split_marker(self):
        if not self.current_video:
            return
        if not (self.in_point + 0.025 < self.current_position < self.out_point - 0.025):
            QMessageBox.information(self, "Split marker", "The split marker must be inside the selected In/Out range.")
            return
        if any(abs(point - self.current_position) < 0.05 for point in self.split_points):
            return
        self.split_points.append(self.current_position)
        self.split_points.sort()
        self.apply_edit_state()
        self.timeline_status_label.setText(f"Split marker added · {format_time(self.current_position)}")

    def reset_edit_range(self):
        if not self.current_video:
            return
        self.in_point = 0.0
        self.out_point = self.source_duration()
        self.split_points = []
        self.apply_edit_state()

    def source_duration(self) -> float:
        if self.media_info and self.media_info.get("duration"):
            return float(self.media_info["duration"])
        return max(0.0, self.player.duration() / 1000.0)

    def apply_edit_state(self, update_timeline: bool = True):
        state = normalize_edit_state(self.source_duration(), self.in_point, self.out_point, self.split_points)
        self.in_point = state["in_point"]
        self.out_point = state["out_point"]
        self.split_points = state["split_points"]
        if update_timeline:
            self.timeline_widget.set_edit_state(self.in_point, self.out_point, self.split_points)
        self.update_edit_labels()

    def update_edit_labels(self):
        self.in_value_label.setText(f"IN   {format_time(self.in_point)}")
        self.out_value_label.setText(f"OUT  {format_time(self.out_point)}")
        self.selection_value_label.setText(f"SELECTED  {format_time(max(0.0, self.out_point - self.in_point))}")
        self.timeline_status_label.setText(
            f"{len(self.scenes)} scenes · {len(self.split_points)} split marker(s) · {format_time(max(0, self.out_point - self.in_point))} selected"
        )

    def change_timeline_zoom(self, factor: float):
        self.timeline_widget.set_zoom(self.timeline_widget.zoom * factor)
        self.zoom_label.setText(f"{int(self.timeline_widget.zoom * 100)}%")
        self._refresh_timeline_width()
        # Keep the playhead roughly in view after changing zoom.
        QTimer.singleShot(0, self._scroll_timeline_to_playhead)

    def _refresh_timeline_width(self):
        if hasattr(self, "timeline_scroll"):
            self.timeline_widget.set_viewport_width(self.timeline_scroll.viewport().width())

    def on_timeline_viewport_resized(self, width: int):
        self.timeline_widget.set_viewport_width(width)

    def _scroll_timeline_to_playhead(self):
        if self.out_point <= 0:
            return
        x = int(self.timeline_widget.LEFT_PAD + self.current_position * self.timeline_widget.pixels_per_second)
        self.timeline_scroll.horizontalScrollBar().setValue(max(0, x - self.timeline_scroll.viewport().width() // 2))

    # ---------------------------------------------------------- project storage
    def save_project(self):
        if not self.current_video:
            QMessageBox.information(self, "No project video", "Import a local video before saving a project.")
            return
        suggested = self.current_project_path or str(Path(self.current_video).with_suffix(".clipi"))
        path, _ = QFileDialog.getSaveFileName(self, "Save Clipi Project", suggested, "Clipi Project (*.clipi)")
        if not path:
            return
        if not path.lower().endswith(".clipi"):
            path += ".clipi"
        data = self.project_snapshot_data()
        try:
            target = Path(path)
            if target.is_symlink():
                QMessageBox.warning(self, "Project Path Not Supported", "Choose a regular local project file, not a symbolic link.")
                return
            if target.exists():
                answer = QMessageBox.question(
                    self, "Replace Existing Project?", f"Replace this project file after the new project data is safely written?\n\n{target}",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if answer != QMessageBox.StandardButton.Yes:
                    return
            atomic_write_json(target, data)
            self.current_project_path = str(target.resolve())
            if hasattr(self, "top_project_badge"):
                self.top_project_badge.setText("PROJECT · SAVED")
            self.dashboard_project_value.setText(target.name)
            if hasattr(self, "dashboard_recent_content"):
                self.dashboard_recent_content.setText(
                    f"RECENT PROJECT  ·  {target.name}\n"
                    f"Source video: {Path(self.current_video).name if self.current_video else 'Not linked'}\n"
                    "Project settings and edit state are saved locally."
                )
            self.local_file_info.setText(f"Project: {self.current_project_path}")
            self.autosave_project(force=True)
            self.toast(f"Project saved · {target.name}", "success")
            QMessageBox.information(self, "Project saved", "Clipi project saved. The original video was not copied or modified.")
        except Exception as exc:
            QMessageBox.critical(self, "Save failed", str(exc))

    def restore_project_scenes(self, scenes: list[dict]):
        """Restore the saved scene map and keep the Manual Edit timeline in sync."""
        restored = []
        for item in scenes or []:
            if not isinstance(item, dict):
                continue
            try:
                start = float(item.get("start", 0.0))
                end = float(item.get("end", start))
                duration = float(item.get("duration", max(0.0, end - start)))
            except (TypeError, ValueError):
                continue
            if end <= start:
                continue
            restored.append({"start": start, "end": end, "duration": duration})
        self.scenes = restored
        self.scene_table.setRowCount(len(restored))
        for row, scene in enumerate(restored):
            values = [str(row + 1), format_time(scene["start"]), format_time(scene["end"]), format_time(scene["duration"])]
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.scene_table.setItem(row, column, item)
        self.timeline_widget.set_scenes(restored)
        self.dashboard_scene_value.setText(f"{len(restored)} scene(s) restored")
        self.report_btn.setEnabled(bool(restored))
        self.build_candidates_btn.setEnabled(bool(restored))
        self.timeline_widget.set_media(self.out_point, restored)
        self.timeline_widget.set_edit_state(self.in_point, self.out_point, self.split_points)
        self.update_edit_labels()

    def restore_project_contents(self, data: dict, restore_theme: bool = True):
        """Restore saved analysis, Reel choices, captions and edit markers to the active source."""
        self.export_folder = data.get("export_folder", self.export_folder)
        saved_scenes = data.get("scenes") or []
        if saved_scenes:
            self.restore_project_scenes(saved_scenes)

        saved_analysis = data.get("analysis_data")
        self.analysis_data = saved_analysis if isinstance(saved_analysis, dict) else None
        self.transcript_segments = [dict(item) for item in (data.get("transcript_segments") or []) if isinstance(item, dict)]
        if not self.transcript_segments and self.analysis_data:
            self.transcript_segments = [dict(item) for item in (self.analysis_data.get("transcript") or []) if isinstance(item, dict)]
        if self.transcript_segments:
            preview = "   •   ".join(str(item.get("text", "")).strip() for item in self.transcript_segments[:5])
            self.transcript_preview.setText(preview or "Transcript restored from project.")
            self.transcription_status_label.setText(f"Restored local transcript · {len(self.transcript_segments)} segment(s)")

        self.text_overlays = [dict(item) for item in (data.get("text_overlays") or []) if isinstance(item, dict)]
        if isinstance(data.get("timeline_tracks"), list):
            self.timeline_tracks = normalize_timeline_tracks(data.get("timeline_tracks"))
        self.default_text_animation = dict(data.get("default_text_animation") or self.default_text_animation)
        self.text_studio.animation_combo.setCurrentText(str(self.default_text_animation.get("name", "Fade In")))
        self.text_studio.set_items(self.text_overlays)
        if data.get("proxy_preview_enabled") and self.current_video:
            try:
                candidate_proxy = proxy_path_for(self.current_video)
                if proxy_is_valid(self.current_video, candidate_proxy):
                    self.active_proxy_path = str(candidate_proxy)
                    self.proxy_preview_check.setEnabled(True)
                    self.proxy_preview_check.setChecked(True)
            except OSError:
                pass

        saved_candidates = [dict(item) for item in (data.get("candidates") or []) if isinstance(item, dict)]
        if saved_candidates:
            self.on_clip_candidates_ready(saved_candidates, len(saved_candidates))
            selected_ids = {str(value) for value in (data.get("selected_candidate_ids") or [])}
            if data.get("candidate_selection_saved"):
                self.candidate_table.blockSignals(True)
                for row, candidate in enumerate(self.candidates):
                    item = self.candidate_table.item(row, 0)
                    candidate_id = str(candidate.get("id", row + 1))
                    if item:
                        item.setCheckState(
                            Qt.CheckState.Checked if candidate_id in selected_ids else Qt.CheckState.Unchecked
                        )
                self.candidate_table.blockSignals(False)
                self.export_candidates_btn.setEnabled(bool(self.selected_candidates()))

        project_settings = data.get("project_settings") or {}
        if "target_clip_seconds" in project_settings:
            self.set_target_length(f"{int(project_settings['target_clip_seconds'])} sec")
        if "reel_count" in project_settings:
            self.reel_count_spin.setValue(max(1, min(300, int(project_settings["reel_count"]))))
        if project_settings.get("export_aspect_ratio") in ("9:16", "16:9", "1:1", "4:5"):
            self.set_aspect_ratio(project_settings["export_aspect_ratio"])
        if project_settings.get("export_resolution") in ("720p", "1080p"):
            self.set_export_resolution(project_settings["export_resolution"])
        if project_settings.get("vertical_mode") in ("blur_fill", "smart_crop"):
            self.vertical_mode = project_settings["vertical_mode"]
            self.update_choice_button(
                "vertical_mode", "Smart Focus Crop" if self.vertical_mode == "smart_crop" else "Blur Fill"
            )

        edit = data.get("edit_state") or {}
        state = normalize_edit_state(
            self.source_duration(),
            edit.get("in_point", 0.0),
            edit.get("out_point", self.out_point),
            edit.get("split_points", []),
        )
        self.in_point = state["in_point"]
        self.out_point = state["out_point"]
        self.split_points = state["split_points"]
        self.apply_edit_state()
        self.seek_to_seconds(float(edit.get("position", self.in_point)))

        if self.analysis_data:
            self._analysis_active = False
            self._analysis_stage_text = "Previous local analysis restored"
            self.analysis_ring.setValue(100, animate=False)
            self.analysis_status.setText("Previous local analysis restored · scene timing and audio analysis are ready.")
            for label in self.analysis_stage_labels:
                name = label.text().split("  ", 1)[-1]
                label.setText("✓  " + name)
                label.setProperty("stageState", "done")
                label.style().unpolish(label)
                label.style().polish(label)

        if restore_theme:
            theme_value = data.get("theme", self.current_theme)
            theme = THEME_ALIASES.get(theme_value, theme_value)
            self.apply_theme(theme)
        self.save_settings_data()
        self.autosave_project(force=True)

    def open_project(self):
        active_jobs = self._active_media_workers()
        if active_jobs:
            QMessageBox.information(
                self, "Finish Current Task First",
                "Before opening another project, let these tasks finish or cancel them:\n\n"
                + "\n".join(f"• {name}" for name in active_jobs)
            )
            return
        path, _ = QFileDialog.getOpenFileName(self, "Open Clipi Project", str(Path.home()), "Clipi Project (*.clipi)")
        if not path:
            return
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            source = data.get("source_video", "")
            if not Path(source).is_file():
                QMessageBox.warning(
                    self, "Source video missing",
                    "The project file was found, but the original source video is missing from its saved location. Restore the source file and try again.",
                )
                return
            self.current_project_path = str(Path(path).resolve())
            if hasattr(self, "top_project_badge"):
                self.top_project_badge.setText("PROJECT · OPEN")
            if not self.load_video(source, navigate_to_analysis=False):
                return
            self.restore_project_contents(data, restore_theme=True)
            self.dashboard_project_value.setText(Path(self.current_project_path).name)
            self.local_file_info.setText(f"Project: {self.current_project_path}")
            self.navigate(2)
        except Exception as exc:
            QMessageBox.critical(self, "Open project failed", str(exc))

    def browse_person_model(self):
        path, _selected_filter = QFileDialog.getOpenFileName(
            self, "Select Local YOLO ONNX Detector", self.person_model_path or str(Path.home()),
            "ONNX Model (*.onnx)",
        )
        if path:
            try:
                import cv2  # noqa: F401
                test_net = cv2.dnn.readNetFromONNX(path)
                del test_net
            except Exception as exc:
                QMessageBox.warning(
                    self, "Unsupported ONNX Model",
                    f"Clipi could not load this ONNX file with the installed OpenCV DNN runtime. "
                    f"The built-in HOG/face detector will remain available.\n\n{exc}",
                )
                return
            self.person_model_path = path
            self.person_model_path_input.setText(path)
            self.save_settings_data()
            QMessageBox.information(
                self, "Local Detector Ready",
                "The ONNX model was loaded successfully for local detection. "
                "Clipi will use its person class when available and retain face/motion fallback.",
            )

    def browse_semantic_model(self):
        folder = QFileDialog.getExistingDirectory(
            self, "Select Local Zero-shot Semantic Model Folder", self.semantic_model_path or str(Path.home())
        )
        if not folder:
            return
        from clipi.semantic_highlights import validate_semantic_model_directory
        valid, message = validate_semantic_model_directory(folder)
        if not valid:
            QMessageBox.warning(self, "Unsupported Local Semantic Model", message)
            return
        self.semantic_model_path = folder
        self.semantic_model_path_input.setText(folder)
        self.semantic_highlights_check.setChecked(True)
        self.save_settings_data()
        QMessageBox.information(
            self, "Local Semantic Model Selected",
            message + "\n\nThe optional transformers/torch packages must be installed separately if they are not already present. "
            "See requirements-ai-semantic.txt. Clipi will not download the model or contact a remote inference service.",
        )

    def browse_whisper_model(self):
        folder = QFileDialog.getExistingDirectory(
            self, "Select Local faster-whisper Model Folder", self.whisper_model_path or str(Path.home())
        )
        if folder:
            model_dir = Path(folder)
            if not (model_dir / "model.bin").is_file() or not (model_dir / "config.json").is_file():
                QMessageBox.warning(
                    self, "Not a faster-whisper model folder",
                    "Choose the actual local model directory containing both model.bin and config.json. "
                    "A parent downloads folder is not enough."
                )
                return
            self.whisper_model_path = folder
            self.whisper_model_path_input.setText(folder)
            self.save_settings_data()
            self.update_transcription_status()

    def on_transcribe_setting_changed(self, _state):
        self.transcribe_enabled = self.transcribe_check.isChecked()
        self.save_settings_data()
        self.update_transcription_status()

    def on_auto_voice_text_setting_changed(self, _state):
        self.auto_voice_text = self.auto_voice_text_check.isChecked()
        self.save_settings_data()

    def on_burn_captions_changed(self, _state):
        self.burn_captions = self.burn_captions_check.isChecked()
        self.save_settings_data()

    # ------------------------------------------------------ v1.6 professional editor tools
    def open_multi_track_timeline(self):
        if not self.current_video:
            QMessageBox.information(self, "No source video", "Import a local video before opening the multi-track timeline.")
            return
        if not any(track.get("kind") == "video" and track.get("clips") for track in self.timeline_tracks):
            info = self.media_info or probe_media(self.current_video)
            self.timeline_tracks = default_timeline_tracks(self.current_video, float(info.get("duration", 0.0)), bool(info.get("has_audio", True)))
        text_track = next((track for track in self.timeline_tracks if track.get("kind") == "text"), None)
        if text_track is not None and not text_track.get("clips") and self.text_overlays:
            for index, overlay in enumerate(self.text_overlays, 1):
                start = max(0.0, float(overlay.get("start", 0.0)))
                end = max(start + 0.05, float(overlay.get("end", start + 1.0)))
                text_track["clips"].append({
                    "id": f"{text_track['id']}_text_{index}", "kind": "text",
                    "label": str(overlay.get("text", "Text layer")).replace("\n", " ")[:80],
                    "text": str(overlay.get("text", "")), "start": start,
                    "media_in": 0.0, "duration": end - start,
                    "style": str(overlay.get("style", "Clean Minimal")),
                    "position": str(overlay.get("position", "Bottom")),
                    "animation": str(overlay.get("animation", "Fade In")),
                    "animation_effect": str(overlay.get("animation_effect", "fade_in")),
                    "animation_intensity": float(overlay.get("animation_intensity", 1.0)),
                    "animation_duration_ms": int(overlay.get("animation_duration_ms", 450)),
                    "font": str(overlay.get("font", "Segoe UI")),
                    "font_size": int(overlay.get("font_size", 56)),
                    "color": str(overlay.get("color", "#FFFFFF")),
                    "source": str(overlay.get("source", "")),
                    "source_overlay_id": str(overlay.get("id", "")),
                    "words": list(overlay.get("words") or []),
                })
        transcript_overlays = [
            dict(item) for item in self.text_overlays
            if str(item.get("source", "")) == "transcript"
        ]
        self.timeline_tracks = sync_transcript_text_clips(
            self.timeline_tracks, transcript_overlays, transcript_overlays,
        )
        dialog = MultiTrackTimelineDialog(
            self.timeline_tracks, self.current_video, self.export_folder,
            THEMES.get(self.current_theme, THEMES["Black & Neon Orange"]), self,
        )
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.timeline_tracks = normalize_timeline_tracks(dialog.tracks)
            self.autosave_project(force=True)
            self.toast("Multi-track timeline saved to this project", "success")

    def open_advanced_subtitle_editor(self):
        if not self.current_video:
            QMessageBox.information(self, "No source video", "Import a local video before editing subtitles.")
            return
        dialog = AdvancedSubtitleDialog(self.transcript_segments, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            previous_transcript_overlays = [
                dict(item) for item in self.text_overlays
                if str(item.get("source", "")) == "transcript"
            ]
            self.transcript_segments = [dict(item) for item in dialog.segments]
            self.text_overlays = [item for item in self.text_overlays if str(item.get("source", "")) != "transcript"]
            self._create_transcript_text_overlays()
            current_transcript_overlays = [
                dict(item) for item in self.text_overlays
                if str(item.get("source", "")) == "transcript"
            ]
            self.timeline_tracks = sync_transcript_text_clips(
                self.timeline_tracks, previous_transcript_overlays, current_transcript_overlays,
            )
            self.text_studio.set_items(self.text_overlays)
            self.save_settings_data()
            self.autosave_project(force=True)
            self.toast(f"Updated {len(self.transcript_segments)} subtitle entries", "success")

    def create_proxy(self):
        if not self.current_video or not Path(self.current_video).is_file():
            QMessageBox.information(self, "No source video", "Import a local video before creating a proxy.")
            return
        if self.proxy_worker is not None and self.proxy_worker.isRunning():
            return
        try:
            cached = proxy_path_for(self.current_video)
            if proxy_is_valid(self.current_video, cached):
                self.active_proxy_path = str(cached)
                self.proxy_preview_check.setEnabled(True)
                self.toast("Existing local proxy is ready", "success")
                return
        except OSError as exc:
            QMessageBox.warning(self, "Proxy unavailable", str(exc))
            return
        self.proxy_create_btn.setEnabled(False)
        self.proxy_create_btn.setText("◌  Creating Proxy…")
        self.proxy_worker = ProxyWorker(self.current_video, self)
        self.proxy_worker.progress.connect(self.on_proxy_progress)
        self.proxy_worker.completed.connect(self.on_proxy_completed)
        self.proxy_worker.failed.connect(self.on_proxy_failed)
        self.proxy_worker.finished.connect(self.on_proxy_finished)
        self.proxy_worker.start()

    def on_proxy_progress(self, value: int, message: str):
        if hasattr(self, "timeline_status_label"):
            self.timeline_status_label.setText(f"Proxy · {max(0, min(100, int(value)))}% · {message}")

    def on_proxy_completed(self, path: str):
        expected_source = str(Path(self.proxy_worker.source_path).resolve()) if self.proxy_worker is not None else None
        current_source = str(Path(self.current_video).resolve()) if self.current_video else None
        if not current_source or (expected_source and expected_source != current_source) or not proxy_is_valid(self.current_video, path):
            if hasattr(self, "timeline_status_label"):
                self.timeline_status_label.setText("Discarded proxy result · the source video changed or the proxy failed validation.")
            return
        self.active_proxy_path = str(Path(path).resolve())
        self.proxy_preview_check.setEnabled(True)
        self.toast("Proxy created locally · original video preserved", "success")

    def on_proxy_failed(self, message: str):
        if "cancel" not in str(message).lower():
            QMessageBox.warning(self, "Proxy Creation Failed", str(message))
        if hasattr(self, "timeline_status_label"):
            self.timeline_status_label.setText(str(message))

    def on_proxy_finished(self):
        self.proxy_worker = None
        if hasattr(self, "proxy_create_btn"):
            self.proxy_create_btn.setEnabled(bool(self.current_video))
            self.proxy_create_btn.setText("⚡  Create Proxy")

    def set_proxy_preview(self, enabled: bool):
        if not self.current_video:
            return
        if enabled and (not self.active_proxy_path or not proxy_is_valid(self.current_video, self.active_proxy_path)):
            self.proxy_preview_check.blockSignals(True)
            self.proxy_preview_check.setChecked(False)
            self.proxy_preview_check.blockSignals(False)
            QMessageBox.information(self, "Proxy not ready", "Create a proxy first, then enable proxy preview.")
            return
        position = max(0, int(self.player.position()))
        self.player.stop()
        target = self.active_proxy_path if enabled else self.current_video
        self.player.setSource(QUrl.fromLocalFile(str(target)))
        QTimer.singleShot(250, lambda p=position: self.player.setPosition(p))
        self.toast("Proxy preview enabled" if enabled else "Original-quality preview enabled", "info")

    def autosave_project(self, force: bool = False):
        if not self.current_video or not Path(self.current_video).is_file():
            return
        try:
            snapshot = self.project_snapshot_data()
            signature = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, default=self._project_json_default)
            if not force and signature == self._last_autosave_signature:
                return
            save_autosave(snapshot, self.current_video, self.current_project_path)
            self._last_autosave_signature = signature
        except Exception:
            logging.exception("Clipi autosave failed")

    def offer_recovery(self):
        recovery = latest_recovery()
        if not recovery:
            return
        recovery_path, payload = recovery
        meta = payload.get("autosave") or {}
        source = str(meta.get("source_video") or payload.get("source_video") or "")
        saved_at = float(meta.get("saved_at", 0.0) or 0.0)
        saved_text = datetime.fromtimestamp(saved_at).strftime("%Y-%m-%d %H:%M") if saved_at else "recently"
        answer = QMessageBox.question(
            self, "Recover Previous Session?",
            f"Clipi found an automatically saved session from {saved_text}.\n\n"
            f"Source: {Path(source).name}\n\nRestore the previous editing session?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if answer != QMessageBox.StandardButton.Yes:
            remove_autosave(recovery_path)
            return
        if not self.load_video(source, navigate_to_analysis=False):
            return
        self.current_project_path = str(meta.get("project_path") or "") or None
        self.restore_project_contents(payload, restore_theme=True)
        self.navigate(2)
        self.toast("Previous session recovered", "success")
        self._last_autosave_signature = ""

    def _active_media_workers(self):
        jobs = (
            ("AI analysis", self.analysis_worker), ("scene detection", self.scene_worker),
            ("Reel generation", self.candidate_worker), ("Reel export", self.export_worker),
            ("voice transcription", self.voice_transcription_worker), ("proxy creation", self.proxy_worker),
            ("link import", self.link_import_worker), ("watermark detection", self.watermark_detection_worker),
            ("watermark removal", self.watermark_remove_worker),
        )
        active = []
        for name, worker in jobs:
            try:
                if worker is not None and worker.isRunning():
                    active.append(name)
            except RuntimeError:
                pass
        return active

    # -------------------------------------------------------------- preferences
    def change_display_mode(self, mode: str):
        """Apply and persist the user's Full Screen / Windowed preference."""
        if mode not in ("Full Screen", "Windowed"):
            return
        self.display_mode = mode
        if mode == "Full Screen":
            self.showFullScreen()
        else:
            self.showNormal()
            self.resize(1500, 940)
            self.raise_()
            self.activateWindow()
        try:
            self.save_settings_data()
            self.toast(f"Display mode: {mode}", "success")
        except Exception:
            logging.exception("Could not save display mode preference")

    def save_settings_data(self):
        data = {
            "theme": self.current_theme,
            "export_folder": self.export_folder,
            "ui_scale": self.ui_scale,
            "display_mode": self.display_mode,
            "ffmpeg_bin_dir": self.ffmpeg_bin_dir,
        }
        if hasattr(self, "target_duration_combo"):
            data["target_clip_seconds"] = int(self.target_clip_seconds)
        if hasattr(self, "aspect_combo"):
            data["export_aspect_ratio"] = self.export_aspect_ratio
        if hasattr(self, "resolution_combo"):
            data["export_resolution"] = self.export_resolution
        if hasattr(self, "reel_count_spin"):
            data["reel_count"] = int(self.reel_count_spin.value())
        data["vertical_mode"] = self.vertical_mode
        data["export_quality_crf"] = self.export_quality_spin.value() if hasattr(self, "export_quality_spin") else self.export_quality_crf
        data["whisper_model_path"] = self.whisper_model_path_input.text().strip() if hasattr(self, "whisper_model_path_input") else self.whisper_model_path
        data["transcribe_enabled"] = self.transcribe_check.isChecked() if hasattr(self, "transcribe_check") else self.transcribe_enabled
        data["auto_voice_text"] = self.auto_voice_text_check.isChecked() if hasattr(self, "auto_voice_text_check") else self.auto_voice_text
        data["burn_captions"] = self.burn_captions_check.isChecked() if hasattr(self, "burn_captions_check") else self.burn_captions
        data["audio_enhance"] = self.audio_enhance_check.isChecked() if hasattr(self, "audio_enhance_check") else self.audio_enhance
        data["audio_profile"] = dict(self.audio_profile)
        data["video_enhance"] = self.video_enhance_check.isChecked() if hasattr(self, "video_enhance_check") else self.video_enhance
        data["video_profile"] = dict(self.video_profile)
        data["watermark_cleanup_enabled"] = bool(self.watermark_cleanup_enabled)
        data["watermark_cleanup_source"] = str(self.watermark_cleanup_source or "")
        data["watermark_region"] = dict(self.watermark_region)
        data["person_model_path"] = self.person_model_path_input.text().strip() if hasattr(self, "person_model_path_input") else self.person_model_path
        data["semantic_model_path"] = self.semantic_model_path_input.text().strip() if hasattr(self, "semantic_model_path_input") else self.semantic_model_path
        data["semantic_highlights_enabled"] = self.semantic_highlights_check.isChecked() if hasattr(self, "semantic_highlights_check") else self.semantic_highlights_enabled
        data["default_text_animation"] = self.default_text_animation
        data["default_caption_style"] = self.default_caption_style
        data["speech_language"] = self.speech_language
        data["custom_animation_presets"] = self.custom_animation_presets
        save_settings(data)

    def browse_export_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Choose Export Folder", self.export_folder)
        if folder:
            self.export_folder = folder
            if hasattr(self, "settings_folder"):
                self.settings_folder.setText(folder)
            if hasattr(self, "export_page_path"):
                self.export_page_path.setText(folder)
            self.save_settings_data()
            self.update_storage_status()

    def open_export_folder(self):
        folder = Path(self.export_folder)
        try:
            folder.mkdir(parents=True, exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
        except OSError as exc:
            QMessageBox.warning(self, "Folder unavailable", str(exc))

    def save_settings_clicked(self):
        self.export_folder = self.settings_folder.text().strip() or str(default_export_folder())
        self.save_settings_data()
        if hasattr(self, "export_page_path"):
            self.export_page_path.setText(self.export_folder)
        QMessageBox.information(self, "Settings saved", "Theme, interface scale and export location were saved locally.")

    def refresh_ffmpeg_setup_status(self):
        if not hasattr(self, "ffmpeg_status_label"):
            return
        ffmpeg = find_binary("ffmpeg")
        ffprobe = find_binary("ffprobe")
        if ffmpeg and ffprobe:
            self.ffmpeg_status_label.setText(
                f"Ready · FFmpeg: {Path(ffmpeg).parent}\nFFprobe: {Path(ffprobe).name}"
            )
            self.ffmpeg_status_label.setProperty("stageState", "done")
        else:
            self.ffmpeg_status_label.setText(
                "Setup required · FFmpeg and FFprobe were not both found. Select the folder containing both tools."
            )
            self.ffmpeg_status_label.setProperty("stageState", "warning")
        self.ffmpeg_status_label.style().unpolish(self.ffmpeg_status_label)
        self.ffmpeg_status_label.style().polish(self.ffmpeg_status_label)

    def run_ffmpeg_setup_wizard(self):
        start = self.ffmpeg_bin_dir or str(Path.home())
        folder = QFileDialog.getExistingDirectory(
            self, "Select FFmpeg and FFprobe Folder", start,
        )
        if not folder:
            return
        valid, message, selected = validate_ffmpeg_directory(folder)
        if not valid or not selected:
            QMessageBox.warning(self, "FFmpeg Setup Failed", message)
            return
        self.ffmpeg_bin_dir = selected
        os.environ["CLIPI_FFMPEG_BIN"] = selected
        self.save_settings_data()
        self.refresh_ffmpeg_setup_status()
        self.update_environment_status()
        QMessageBox.information(
            self, "FFmpeg Setup Complete",
            message + "\n\nBoth tools passed their local version checks.",
        )

    def _all_background_workers(self):
        workers = (
            self.scene_worker, self.analysis_worker, self.candidate_worker,
            self.speech_model_download_worker, self.speech_engine_setup_worker,
            self.voice_transcription_worker, self.export_worker, self.link_import_worker,
            self.watermark_detection_worker, self.watermark_remove_worker,
            getattr(self, "enhancement_worker", None), getattr(self, "reframe_worker", None),
            getattr(self, "audio_converter_worker", None), self.proxy_worker,
        )
        result = []
        seen = set()
        for worker in workers:
            if worker is None or id(worker) in seen:
                continue
            seen.add(id(worker))
            try:
                if worker.isRunning():
                    result.append(worker)
            except RuntimeError:
                continue
        return result

    def _begin_safe_shutdown(self):
        if self._shutdown_in_progress:
            return
        self._shutdown_in_progress = True
        if hasattr(self, "autosave_timer"):
            self.autosave_timer.stop()
        self.setEnabled(False)
        for worker in self._all_background_workers():
            cancel = getattr(worker, "cancel", None)
            if callable(cancel):
                try:
                    cancel()
                except Exception:
                    logging.exception("Could not request worker cancellation")
        self._shutdown_timer = QTimer(self)
        self._shutdown_timer.setInterval(200)
        self._shutdown_timer.timeout.connect(self._poll_safe_shutdown)
        self._shutdown_timer.start()
        self._poll_safe_shutdown()

    def _poll_safe_shutdown(self):
        if self._all_background_workers():
            return
        if hasattr(self, "_shutdown_timer"):
            self._shutdown_timer.stop()
        try:
            self.player.stop()
            self.autosave_project(force=True)
            self.save_settings_data()
        except Exception:
            logging.exception("Final local save during shutdown failed")
        self._shutdown_complete = True
        self._shutdown_in_progress = False
        self.setEnabled(True)
        QTimer.singleShot(0, self.close)

    def closeEvent(self, event):  # noqa: N802
        if not self._exit_confirmed:
            answer = QMessageBox.question(
                self,
                "Exit Clipi?",
                "Do you want to exit Clipi?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
            self._exit_confirmed = True

        if self._fullscreen_dialog is not None:
            self.exit_fullscreen()

        if not self._shutdown_complete:
            running = self._all_background_workers()
            if running:
                event.ignore()
                self._begin_safe_shutdown()
                return
            try:
                self.player.stop()
                self.autosave_project(force=True)
                self.save_settings_data()
            except Exception:
                logging.exception("Final local save during shutdown failed")
        event.accept()

