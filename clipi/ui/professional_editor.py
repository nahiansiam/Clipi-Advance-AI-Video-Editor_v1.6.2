"""Focused v1.6.2 editor dialogs: multi-track timeline, preview and subtitles."""
from __future__ import annotations

import threading
import uuid
from pathlib import Path

from PySide6.QtCore import Qt, Signal, QRectF, QPointF, QThread, QUrl
from PySide6.QtGui import QColor, QPainter, QPen, QBrush, QFont
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget
from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton,
    QScrollArea, QWidget, QFileDialog, QMessageBox, QComboBox, QDoubleSpinBox,
    QInputDialog, QTableWidget, QTableWidgetItem, QHeaderView, QLineEdit,
    QProgressBar, QFrame, QCheckBox, QSpinBox,
)

from clipi.core import probe_media, format_time
from clipi.proxy import create_proxy, proxy_path_for, proxy_is_valid
from clipi.subtitle_tools import parse_srt, serialize_srt
from clipi.timeline_model import (
    TRACK_KINDS, default_timeline_tracks, normalize_timeline_tracks, timeline_duration,
)
from clipi.timeline_editor import TimelineExportWorker




class ProxyWorker(QThread):
    progress = Signal(int, str)
    completed = Signal(str)
    failed = Signal(str)

    def __init__(self, source_path: str, parent=None):
        super().__init__(parent)
        self.source_path = str(source_path)
        self._cancel = threading.Event()

    def cancel(self):
        self._cancel.set()

    def run(self):
        try:
            result = create_proxy(
                self.source_path,
                progress=lambda value, message: self.progress.emit(value, message),
                cancel=self._cancel.is_set,
            )
            self.completed.emit(str(result))
        except InterruptedError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            self.failed.emit(str(exc))


class MultiTrackTimelineWidget(QWidget):
    selectionChanged = Signal(str, str)
    tracksChanged = Signal(list)

    LEFT = 118
    TOP = 42
    ROW_HEIGHT = 58
    TRACK_HEIGHT = 42

    def __init__(self, tracks: list[dict], parent=None):
        super().__init__(parent)
        self.tracks = normalize_timeline_tracks(tracks)
        self.zoom = 36.0
        self.duration = max(30.0, timeline_duration(self.tracks))
        self.selected = ("", "")
        self.active_track_id = self.tracks[0]["id"] if self.tracks else ""
        self._drag = None
        self.setMinimumHeight(self.TOP + len(self.tracks) * self.ROW_HEIGHT + 12)
        self.setMouseTracking(True)
        self.set_theme({"panel": "#151B28", "panel2": "#202A3A", "text": "#F7F8FC", "muted": "#AAB4C5", "border": "#354258", "accent": "#FF8A24"})
        self._recalc()

    def set_theme(self, theme: dict):
        defaults = {
            "panel": "#151B28", "panel2": "#202A3A", "text": "#F7F8FC",
            "muted": "#AAB4C5", "border": "#354258", "accent": "#FF8A24",
        }
        defaults.update(dict(theme or {}))
        self.theme = defaults
        self.update()

    def _recalc(self):
        self.duration = max(30.0, timeline_duration(self.tracks))
        width = self.LEFT + int(self.duration * self.zoom) + 40
        self.setFixedWidth(min(120000, max(800, width)))
        self.setMinimumHeight(self.TOP + len(self.tracks) * self.ROW_HEIGHT + 12)
        self.update()

    def set_tracks(self, tracks: list[dict]):
        self.tracks = normalize_timeline_tracks(tracks)
        if not any(track["id"] == self.active_track_id for track in self.tracks):
            self.active_track_id = self.tracks[0]["id"] if self.tracks else ""
        self._recalc()

    def set_zoom(self, zoom: float):
        self.zoom = max(12.0, min(100.0, float(zoom)))
        self._recalc()

    def _clip_rect(self, row: int, clip: dict) -> QRectF:
        x = self.LEFT + float(clip["start"]) * self.zoom
        y = self.TOP + row * self.ROW_HEIGHT + 8
        width = max(8.0, float(clip["duration"]) * self.zoom)
        return QRectF(x, y, width, self.TRACK_HEIGHT)

    def paintEvent(self, _event):  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        panel = QColor(self.theme["panel"])
        panel2 = QColor(self.theme["panel2"])
        text = QColor(self.theme["text"])
        muted = QColor(self.theme["muted"])
        border = QColor(self.theme["border"])
        accent = QColor(self.theme["accent"])
        painter.fillRect(self.rect(), panel)
        painter.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
        tick_step = 5 if self.zoom >= 28 else (10 if self.zoom >= 14 else 30)
        tick = 0
        while tick <= self.duration:
            x = self.LEFT + tick * self.zoom
            painter.setPen(QPen(border, 1))
            painter.drawLine(QPointF(x, 20), QPointF(x, self.height() - 8))
            painter.setPen(muted)
            painter.drawText(QPointF(x + 3, 16), format_time(tick, milliseconds=False))
            tick += tick_step
        colors = {"video": "#287DCE", "audio": "#239B78", "text": "#9A65D6"}
        for row, track in enumerate(self.tracks):
            y = self.TOP + row * self.ROW_HEIGHT
            row_fill = QColor(panel2)
            if track["id"] == self.active_track_id:
                row_fill = row_fill.lighter(118)
            painter.fillRect(QRectF(0, y, self.width(), self.ROW_HEIGHT - 3), row_fill)
            painter.setPen(QPen(border, 1))
            painter.drawLine(QPointF(0, y + self.ROW_HEIGHT - 3), QPointF(self.width(), y + self.ROW_HEIGHT - 3))
            if track["id"] == self.active_track_id:
                painter.fillRect(QRectF(0, y, 3, self.ROW_HEIGHT - 3), accent)
            painter.setPen(text)
            painter.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
            track_label = f"MUTED · {track['name']}" if track.get("muted") else track["name"]
            painter.drawText(QRectF(8, y, self.LEFT - 16, self.ROW_HEIGHT - 3), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, track_label)
            for clip in track["clips"]:
                rect = self._clip_rect(row, clip)
                fill = QColor(colors[track["kind"]])
                fill.setAlpha(65 if track.get("muted") else (190 if (track["id"], clip["id"]) == self.selected else 145))
                painter.setPen(QPen(accent if (track["id"], clip["id"]) == self.selected else fill, 2 if (track["id"], clip["id"]) == self.selected else 1))
                painter.setBrush(QBrush(fill))
                painter.drawRoundedRect(rect, 6, 6)
                painter.setPen(QColor("#FFFFFF"))
                painter.setFont(QFont("Segoe UI", 8, QFont.Weight.DemiBold))
                label = str(clip.get("label") or clip.get("text") or "Clip")
                painter.drawText(rect.adjusted(7, 0, -5, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, painter.fontMetrics().elidedText(label, Qt.TextElideMode.ElideRight, max(12, int(rect.width() - 14))))
        painter.end()

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(event)
        clicked_row = self._row_at_y(event.position().y())
        if clicked_row is not None:
            self.active_track_id = self.tracks[clicked_row]["id"]
        for row, track in enumerate(self.tracks):
            for clip in track["clips"]:
                rect = self._clip_rect(row, clip)
                if rect.contains(event.position()):
                    self.active_track_id = track["id"]
                    self.selected = (track["id"], clip["id"])
                    self._drag = {"track_id": track["id"], "clip_id": clip["id"], "x": event.position().x(), "start": float(clip["start"])}
                    self.selectionChanged.emit(*self.selected)
                    self.update()
                    event.accept()
                    return
        if clicked_row is not None:
            self.selected = ("", "")
            self.selectionChanged.emit(self.active_track_id, "")
        else:
            self.active_track_id = ""
            self.selected = ("", "")
            self.selectionChanged.emit("", "")
        self.update()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):  # noqa: N802
        if self._drag:
            delta = (event.position().x() - self._drag["x"]) / self.zoom
            clip = self._selected_clip()
            if clip is not None:
                clip["start"] = max(0.0, self._drag["start"] + delta)
                self.duration = max(self.duration, clip["start"] + clip["duration"])
                target_row = self._row_at_y(event.position().y())
                if target_row is not None:
                    source_track = next((item for item in self.tracks if item["id"] == self._drag["track_id"]), None)
                    target_track = self.tracks[target_row]
                    self._drag["target_track_id"] = (
                        target_track["id"] if source_track and target_track["kind"] == source_track["kind"]
                        else self._drag["track_id"]
                    )
                self.update()
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._drag:
            drag = self._drag
            source_track = next((item for item in self.tracks if item["id"] == drag["track_id"]), None)
            target_row = self._row_at_y(event.position().y())
            target_track = self.tracks[target_row] if target_row is not None else next(
                (item for item in self.tracks if item["id"] == drag.get("target_track_id")), None
            )
            if source_track is not None and target_track is not None and source_track is not target_track and source_track["kind"] == target_track["kind"]:
                clip = next((item for item in source_track["clips"] if item["id"] == drag["clip_id"]), None)
                if clip is not None:
                    source_track["clips"].remove(clip)
                    target_track["clips"].append(clip)
                    self.active_track_id = target_track["id"]
                    self.selected = (target_track["id"], clip["id"])
            self._drag = None
            self.tracks = normalize_timeline_tracks(self.tracks)
            self._recalc()
            self.tracksChanged.emit(self.tracks)
            self.selectionChanged.emit(*self.selected)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _row_at_y(self, y: float) -> int | None:
        if y < self.TOP:
            return None
        row = int((y - self.TOP) // self.ROW_HEIGHT)
        return row if 0 <= row < len(self.tracks) else None

    def _selected_clip(self):
        track_id, clip_id = self.selected
        for track in self.tracks:
            if track["id"] == track_id:
                return next((clip for clip in track["clips"] if clip["id"] == clip_id), None)
        return None


class MultiTrackTimelineDialog(QDialog):
    tracksUpdated = Signal(list)

    def __init__(self, tracks: list[dict], source_path: str | None, export_folder: str, theme: dict | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Clipi · Multi-track Timeline")
        self.setMinimumSize(1050, 690)
        self.resize(1320, 820)
        self.setModal(True)
        self.source_path = str(source_path or "")
        self.export_folder = str(export_folder or Path.home() / "Videos")
        self.tracks = normalize_timeline_tracks(tracks)
        if not any(t["kind"] == "video" and t["clips"] for t in self.tracks) and self.source_path and Path(self.source_path).is_file():
            info = probe_media(self.source_path)
            self.tracks = default_timeline_tracks(self.source_path, float(info.get("duration", 0)), bool(info.get("has_audio")))
        self._worker: TimelineExportWorker | None = None
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(10)
        title = QLabel("MULTI-TRACK TIMELINE")
        title.setObjectName("cardTitle")
        root.addWidget(title)
        description = QLabel("Arrange local video, audio and text clips on separate tracks. Drag clips to change their timeline position; source media is never modified.")
        description.setObjectName("muted")
        description.setWordWrap(True)
        root.addWidget(description)

        toolbar = QHBoxLayout()
        for label, callback in (
            ("＋ Video Clip", self.add_video_clip),
            ("♫ Audio Clip", self.add_audio_clip),
            ("T Text Clip", self.add_text_clip),
            ("＋ Track", self.add_track),
            ("Remove Clip", self.remove_selected_clip),
        ):
            button = QPushButton(label)
            button.setMinimumHeight(38)
            button.clicked.connect(callback)
            toolbar.addWidget(button)
        self.mute_track_btn = QPushButton("Mute Track")
        self.mute_track_btn.setToolTip("Mute or unmute the selected track for final export.")
        self.mute_track_btn.setEnabled(False)
        self.mute_track_btn.clicked.connect(self.toggle_selected_track_mute)
        toolbar.addWidget(self.mute_track_btn)
        toolbar.addStretch(1)
        root.addLayout(toolbar)

        self.timeline = MultiTrackTimelineWidget(self.tracks, self)
        self.timeline.selectionChanged.connect(self._selection_changed)
        self.timeline.tracksChanged.connect(self._tracks_changed)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(False)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.scroll.setWidget(self.timeline)
        self.scroll.setMinimumHeight(310)
        workspace = QHBoxLayout()
        workspace.setSpacing(10)
        workspace.addWidget(self.scroll, 1)

        preview_panel = QFrame()
        preview_panel.setObjectName("card")
        preview_panel.setMinimumWidth(285)
        preview_panel.setMaximumWidth(360)
        preview_layout = QVBoxLayout(preview_panel)
        preview_layout.setContentsMargins(10, 10, 10, 10)
        preview_layout.setSpacing(7)
        preview_title = QLabel("CLIP PREVIEW")
        preview_title.setObjectName("cardTitle")
        preview_layout.addWidget(preview_title)
        self.preview_video_widget = QVideoWidget(preview_panel)
        self.preview_video_widget.setMinimumSize(260, 150)
        self.preview_video_widget.setAspectRatioMode(Qt.AspectRatioMode.KeepAspectRatio)
        preview_layout.addWidget(self.preview_video_widget, 1)
        self.preview_player = QMediaPlayer(self)
        self.preview_audio_output = QAudioOutput(self)
        self.preview_audio_output.setVolume(0.65)
        self.preview_player.setAudioOutput(self.preview_audio_output)
        self.preview_player.setVideoOutput(self.preview_video_widget)
        self.preview_player.mediaStatusChanged.connect(self._preview_media_status_changed)
        self.preview_player.errorOccurred.connect(self._preview_error)
        self.preview_player.playbackStateChanged.connect(self._preview_playback_state_changed)
        self.preview_player.positionChanged.connect(self._preview_position_changed)
        self._preview_loaded_path = ""
        self._preview_seek_ms = 0
        self._preview_end_ms = 0
        preview_controls = QHBoxLayout()
        self.preview_play_btn = QPushButton("▶  Play")
        self.preview_play_btn.setEnabled(False)
        self.preview_play_btn.clicked.connect(self.toggle_preview_playback)
        preview_controls.addWidget(self.preview_play_btn)
        self.proxy_preview_check = QCheckBox("Use Proxy")
        self.proxy_preview_check.setToolTip("Use a validated local proxy for preview only. Final exports always use original media.")
        self.proxy_preview_check.setEnabled(False)
        self.proxy_preview_check.toggled.connect(self._refresh_preview_source)
        preview_controls.addWidget(self.proxy_preview_check)
        preview_layout.addLayout(preview_controls)
        self.preview_status_label = QLabel("Select a video clip to preview.")
        self.preview_status_label.setObjectName("muted")
        self.preview_status_label.setWordWrap(True)
        preview_layout.addWidget(self.preview_status_label)
        proxy_note = QLabel("Proxy is preview-only · export uses original media")
        proxy_note.setObjectName("muted")
        proxy_note.setWordWrap(True)
        preview_layout.addWidget(proxy_note)
        workspace.addWidget(preview_panel)
        root.addLayout(workspace, 1)

        inspector = QFrame()
        inspector.setObjectName("card")
        grid = QGridLayout(inspector)
        grid.addWidget(QLabel("Selected clip"), 0, 0)
        self.selected_label = QLabel("No clip selected")
        self.selected_label.setObjectName("muted")
        grid.addWidget(self.selected_label, 0, 1, 1, 3)
        self.start_spin = QDoubleSpinBox()
        self.start_spin.setRange(0, 86400)
        self.start_spin.setDecimals(3)
        self.start_spin.setSuffix(" s start")
        self.duration_spin = QDoubleSpinBox()
        self.duration_spin.setRange(0.05, 86400)
        self.duration_spin.setDecimals(3)
        self.duration_spin.setSuffix(" s duration")
        self.media_in_spin = QDoubleSpinBox()
        self.media_in_spin.setRange(0, 86400)
        self.media_in_spin.setDecimals(3)
        self.media_in_spin.setSuffix(" s source in")
        self.volume_spin = QDoubleSpinBox()
        self.volume_spin.setRange(0.0, 2.0)
        self.volume_spin.setDecimals(2)
        self.volume_spin.setSingleStep(0.05)
        self.volume_spin.setSuffix("× volume")
        self.include_audio_check = QCheckBox("Include source audio")
        self.clip_text_edit = QLineEdit()
        self.clip_text_edit.setPlaceholderText("Text clip content")
        for col, widget in enumerate((self.start_spin, self.duration_spin, self.media_in_spin)):
            grid.addWidget(widget, 1, col)
            widget.valueChanged.connect(self._inspector_changed)
        grid.addWidget(self.clip_text_edit, 2, 0, 1, 3)
        grid.addWidget(self.include_audio_check, 3, 0, 1, 2)
        grid.addWidget(self.volume_spin, 3, 2)
        self.volume_spin.valueChanged.connect(self._inspector_changed)
        self.include_audio_check.toggled.connect(self._inspector_changed)
        self.clip_text_edit.editingFinished.connect(self._inspector_text_changed)
        for widget in (self.start_spin, self.duration_spin, self.media_in_spin,
                       self.include_audio_check, self.volume_spin, self.clip_text_edit):
            widget.setVisible(False)
        root.addWidget(inspector)

        export_row = QHBoxLayout()
        export_row.addWidget(QLabel("Aspect ratio"))
        self.ratio_combo = QComboBox()
        self.ratio_combo.addItems(["16:9", "9:16", "1:1", "4:5"])
        export_row.addWidget(self.ratio_combo)
        export_row.addWidget(QLabel("Resolution"))
        self.resolution_combo = QComboBox()
        self.resolution_combo.addItems(["720p", "1080p"])
        self.resolution_combo.setCurrentText("1080p")
        export_row.addWidget(self.resolution_combo)
        export_row.addWidget(QLabel("Quality"))
        self.quality_crf_spin = QSpinBox()
        self.quality_crf_spin.setRange(14, 30)
        self.quality_crf_spin.setValue(18)
        self.quality_crf_spin.setSuffix(" CRF")
        self.quality_crf_spin.setToolTip("Lower CRF gives higher quality and larger files. This is lossy H.264, not mathematically lossless.")
        export_row.addWidget(self.quality_crf_spin)
        export_row.addStretch(1)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setFixedWidth(190)
        export_row.addWidget(self.progress)
        root.addLayout(export_row)
        self.status = QLabel("Ready · all processing runs locally")
        self.status.setObjectName("muted")
        root.addWidget(self.status)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.export_btn = QPushButton("Export Timeline")
        self.export_btn.setObjectName("primaryButton")
        self.export_btn.clicked.connect(self.export_timeline)
        buttons.addWidget(self.export_btn)
        self.cancel_export_btn = QPushButton("Cancel Export")
        self.cancel_export_btn.setEnabled(False)
        self.cancel_export_btn.clicked.connect(self.cancel_export)
        buttons.addWidget(self.cancel_export_btn)
        self.save_btn = QPushButton("Save Timeline")
        self.save_btn.clicked.connect(self.accept)
        buttons.addWidget(self.save_btn)
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.reject)
        buttons.addWidget(close_btn)
        root.addLayout(buttons)
        if theme:
            self.timeline.set_theme(theme)
        self._selection_changed(self.timeline.active_track_id, "")

    def _tracks_changed(self, tracks):
        self.tracks = normalize_timeline_tracks(tracks)
        self._update_track_mute_button()

    def _update_track_mute_button(self):
        if not hasattr(self, "mute_track_btn"):
            return
        track = next((item for item in self.tracks if item["id"] == self.timeline.active_track_id), None)
        self.mute_track_btn.setEnabled(track is not None)
        if track is not None:
            self.mute_track_btn.setText("Unmute Track" if track.get("muted") else "Mute Track")

    def toggle_selected_track_mute(self):
        track = next((item for item in self.tracks if item["id"] == self.timeline.active_track_id), None)
        if track is None:
            return
        track["muted"] = not bool(track.get("muted"))
        self._refresh_tracks()
        state = "muted" if track["muted"] else "unmuted"
        self.status.setText(f"{track['name']} {state} · muted tracks do not contribute to export duration or output.")

    def _selection_changed(self, track_id: str, clip_id: str):
        if track_id:
            self.timeline.active_track_id = track_id
        self._update_track_mute_button()
        clip = self._selected_clip()
        if clip is None:
            track = next((item for item in self.tracks if item["id"] == track_id), None)
            self.selected_label.setText(f"Track selected · {track['name']}" if track else "No clip selected")
            for widget in (self.start_spin, self.duration_spin, self.media_in_spin,
                           self.include_audio_check, self.volume_spin, self.clip_text_edit):
                widget.setVisible(False)
                widget.setEnabled(False)
            self._load_preview_clip(None)
            return
        self.selected_label.setText(str(clip.get("label") or clip.get("text") or clip_id))
        kind = str(clip.get("kind", "video"))
        has_audio_value = clip.get("has_audio")
        if has_audio_value is None and kind == "video":
            try:
                has_audio_value = bool(probe_media(str(clip.get("path", ""))).get("has_audio"))
                clip["has_audio"] = has_audio_value
            except Exception:
                has_audio_value = bool(clip.get("include_audio", False))
        has_audio = bool(has_audio_value if has_audio_value is not None else kind == "audio")
        self.start_spin.setVisible(True)
        self.duration_spin.setVisible(True)
        self.media_in_spin.setVisible(kind != "text")
        self.include_audio_check.setVisible(kind == "video" and has_audio)
        self.volume_spin.setVisible(kind == "audio" or (kind == "video" and has_audio))
        self.clip_text_edit.setVisible(kind == "text")
        for widget in (self.start_spin, self.duration_spin, self.media_in_spin,
                       self.include_audio_check, self.volume_spin, self.clip_text_edit):
            widget.setEnabled(widget.isVisible())
        for widget, key in ((self.start_spin, "start"), (self.duration_spin, "duration"), (self.media_in_spin, "media_in")):
            widget.blockSignals(True)
            widget.setValue(float(clip.get(key, 0.0)))
            widget.blockSignals(False)
        self.volume_spin.blockSignals(True)
        self.volume_spin.setValue(float(clip.get("volume", 1.0)))
        self.volume_spin.blockSignals(False)
        self.include_audio_check.blockSignals(True)
        self.include_audio_check.setChecked(bool(clip.get("include_audio", has_audio)))
        self.include_audio_check.blockSignals(False)
        self.clip_text_edit.blockSignals(True)
        self.clip_text_edit.setText(str(clip.get("text", "")))
        self.clip_text_edit.blockSignals(False)
        self._load_preview_clip(clip)

    def _load_preview_clip(self, clip: dict | None):
        if not isinstance(clip, dict) or clip.get("kind") != "video":
            self.preview_player.stop()
            self.preview_player.setSource(QUrl())
            self._preview_loaded_path = ""
            self._preview_seek_ms = 0
            self._preview_end_ms = 0
            self.preview_play_btn.setText("▶  Play")
            self.preview_play_btn.setEnabled(False)
            self.proxy_preview_check.blockSignals(True)
            self.proxy_preview_check.setChecked(False)
            self.proxy_preview_check.setEnabled(False)
            self.proxy_preview_check.blockSignals(False)
            self.preview_status_label.setText("Select a video clip to preview.")
            return
        self._preview_clip = dict(clip)
        self._preview_end_ms = max(
            0,
            int((float(clip.get("media_in", 0.0)) + float(clip.get("duration", 0.0))) * 1000),
        )
        self._refresh_preview_source()

    def _refresh_preview_source(self, _enabled: bool = False):
        clip = getattr(self, "_preview_clip", None)
        if not isinstance(clip, dict) or clip.get("kind") != "video":
            return
        source = Path(str(clip.get("path") or "")).expanduser()
        if not source.is_file():
            self.preview_status_label.setText("The selected source video is unavailable.")
            self.preview_play_btn.setEnabled(False)
            self.proxy_preview_check.setEnabled(False)
            return
        proxy = None
        proxy_available = False
        try:
            proxy = proxy_path_for(source)
            proxy_available = proxy_is_valid(source, proxy)
        except (OSError, ValueError):
            proxy_available = False
        self.proxy_preview_check.setEnabled(proxy_available)
        if not proxy_available and self.proxy_preview_check.isChecked():
            self.proxy_preview_check.blockSignals(True)
            self.proxy_preview_check.setChecked(False)
            self.proxy_preview_check.blockSignals(False)
        target = proxy if proxy_available and self.proxy_preview_check.isChecked() else source
        target_path = str(target.resolve())
        media_in_ms = max(0, int(float(clip.get("media_in", 0.0)) * 1000))
        if target_path != self._preview_loaded_path:
            self.preview_player.stop()
            self._preview_loaded_path = target_path
            self._preview_seek_ms = media_in_ms
            self.preview_player.setSource(QUrl.fromLocalFile(target_path))
            self.preview_play_btn.setText("▶  Play")
            self.preview_play_btn.setEnabled(True)
        elif media_in_ms != self._preview_seek_ms:
            self._preview_seek_ms = media_in_ms
            if self.preview_player.mediaStatus() == QMediaPlayer.MediaStatus.LoadedMedia:
                self.preview_player.setPosition(media_in_ms)
        if target_path != str(source.resolve()):
            self.preview_status_label.setText("Proxy preview active · final export uses the original video.")
        else:
            self.preview_status_label.setText(f"Previewing original · {source.name}")

    def _preview_media_status_changed(self, status):
        if status == QMediaPlayer.MediaStatus.LoadedMedia:
            self.preview_player.setPosition(self._preview_seek_ms)
            self.preview_play_btn.setEnabled(True)
        elif status == QMediaPlayer.MediaStatus.InvalidMedia:
            self.preview_status_label.setText("Preview could not open this media. The original file remains unchanged.")
            self.preview_play_btn.setEnabled(False)

    def _preview_error(self, _error, error_string):
        if error_string:
            self.preview_status_label.setText(f"Preview error · {error_string}")

    def _preview_playback_state_changed(self, state):
        self.preview_play_btn.setText(
            "Ⅱ  Pause" if state == QMediaPlayer.PlaybackState.PlayingState else "▶  Play"
        )

    def _preview_position_changed(self, position: int):
        if self._preview_end_ms > 0 and int(position) >= self._preview_end_ms:
            self.preview_player.pause()
            self.preview_player.setPosition(self._preview_end_ms)

    def toggle_preview_playback(self):
        if self.preview_player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.preview_player.pause()
        else:
            self.preview_player.play()

    def _selected_clip(self):
        track_id, clip_id = self.timeline.selected
        for track in self.tracks:
            if track["id"] == track_id:
                return next((clip for clip in track["clips"] if clip["id"] == clip_id), None)
        return None

    def _inspector_changed(self, _value):
        clip = self._selected_clip()
        if clip is None:
            return
        clip["start"] = self.start_spin.value()
        clip["duration"] = self.duration_spin.value()
        if clip.get("kind") != "text":
            clip["media_in"] = self.media_in_spin.value()
        if self.volume_spin.isVisible():
            clip["volume"] = self.volume_spin.value()
        if clip.get("kind") == "video":
            clip["include_audio"] = self.include_audio_check.isChecked()
        self.timeline.set_tracks(self.tracks)
        self.timeline.selected = (self.timeline.selected[0], clip["id"])
        self.timeline.update()
        self._load_preview_clip(clip)

    def _inspector_text_changed(self):
        clip = self._selected_clip()
        if clip is None or clip.get("kind") != "text":
            return
        clip["text"] = self.clip_text_edit.text()
        clip["label"] = clip["text"].replace("\n", " ")[:80]
        self.timeline.set_tracks(self.tracks)
        self.timeline.selected = (self.timeline.selected[0], clip["id"])

    def _track_for_kind(self, kind: str) -> dict:
        active = next((item for item in self.tracks if item["id"] == self.timeline.active_track_id and item["kind"] == kind), None)
        if active is not None:
            return active
        track = next((item for item in self.tracks if item["kind"] == kind), None)
        if track is None:
            index = 1 + sum(1 for item in self.tracks if item["kind"] == kind)
            track = {"id": f"{kind[0].upper()}{index}", "name": f"{kind.title()} {index}", "kind": kind, "muted": False, "clips": []}
            self.tracks.append(track)
        return track

    @staticmethod
    def _new_clip_id(track: dict) -> str:
        return f"{track['id']}_clip_{uuid.uuid4().hex[:10]}"

    @staticmethod
    def _next_start(track: dict) -> float:
        return max((float(c["start"]) + float(c["duration"]) for c in track["clips"]), default=0.0)

    def add_video_clip(self):
        path, _ = QFileDialog.getOpenFileName(self, "Add Video Clip", str(Path.home()), "Video Files (*.mp4 *.mov *.mkv *.avi *.webm *.m4v)")
        if not path:
            return
        try:
            info = probe_media(path)
            if not str(info.get("width", "Unknown")).isdigit():
                raise ValueError("The selected file does not contain a video stream.")
            track = self._track_for_kind("video")
            clip_id = self._new_clip_id(track)
            track["clips"].append({
                "id": clip_id, "kind": "video",
                "path": str(Path(path).resolve()), "label": Path(path).name,
                "start": self._next_start(track), "media_in": 0.0,
                "duration": float(info["duration"]), "has_audio": bool(info.get("has_audio")),
                "include_audio": bool(info.get("has_audio")), "volume": 1.0,
            })
            self.timeline.active_track_id = track["id"]
            self.timeline.selected = (track["id"], clip_id)
            self._refresh_tracks()
        except Exception as exc:
            QMessageBox.warning(self, "Could Not Add Video", str(exc))

    def add_audio_clip(self):
        path, _ = QFileDialog.getOpenFileName(self, "Add Audio Clip", str(Path.home()), "Audio Files (*.mp3 *.wav *.m4a *.aac *.flac *.ogg *.opus *.mp4)")
        if not path:
            return
        try:
            info = probe_media(path)
            if not info.get("has_audio"):
                raise ValueError("The selected file does not contain an audio stream.")
            track = self._track_for_kind("audio")
            clip_id = self._new_clip_id(track)
            track["clips"].append({
                "id": clip_id, "kind": "audio",
                "path": str(Path(path).resolve()), "label": Path(path).name,
                "start": self._next_start(track), "media_in": 0.0, "has_audio": True,
                "duration": float(info["duration"]), "include_audio": True, "volume": 1.0,
            })
            self.timeline.active_track_id = track["id"]
            self.timeline.selected = (track["id"], clip_id)
            self._refresh_tracks()
        except Exception as exc:
            QMessageBox.warning(self, "Could Not Add Audio", str(exc))

    def add_text_clip(self):
        text, ok = QInputDialog.getMultiLineText(self, "Add Text Clip", "Text", "Your title")
        if not ok or not text.strip():
            return
        start, ok = QInputDialog.getDouble(self, "Text Timing", "Start time (seconds)", 0.0, 0.0, 86400.0, 2)
        if not ok:
            return
        duration, ok = QInputDialog.getDouble(self, "Text Timing", "Duration (seconds)", 3.0, 0.1, 3600.0, 2)
        if not ok:
            return
        track = self._track_for_kind("text")
        clip_id = self._new_clip_id(track)
        track["clips"].append({
            "id": clip_id, "kind": "text",
            "label": text.replace("\n", " ")[:80], "text": text,
            "start": start, "media_in": 0.0, "duration": duration,
            "style": "Clean Minimal", "position": "Bottom", "animation": "Fade In",
            "animation_effect": "fade_in", "animation_intensity": 1.0, "animation_duration_ms": 450,
            "font": "Segoe UI", "font_size": 56, "color": "#FFFFFF",
        })
        self.timeline.active_track_id = track["id"]
        self.timeline.selected = (track["id"], clip_id)
        self._refresh_tracks()

    def add_track(self):
        kind, ok = QInputDialog.getItem(self, "Add Track", "Track type", ["video", "audio", "text"], 0, False)
        if not ok:
            return
        kind = kind.lower()
        existing_ids = {str(track["id"]) for track in self.tracks}
        index = 1
        while f"{kind[0].upper()}{index}" in existing_ids:
            index += 1
        track_id = f"{kind[0].upper()}{index}"
        self.tracks.append({"id": track_id, "name": f"{kind.title()} {index}", "kind": kind, "muted": False, "clips": []})
        self.timeline.active_track_id = track_id
        self._refresh_tracks()

    def remove_selected_clip(self):
        track_id, clip_id = self.timeline.selected
        for track in self.tracks:
            if track["id"] == track_id:
                track["clips"] = [clip for clip in track["clips"] if clip["id"] != clip_id]
        self.timeline.selected = ("", "")
        self._refresh_tracks()

    def _refresh_tracks(self):
        self.tracks = normalize_timeline_tracks(self.tracks)
        self.timeline.set_tracks(self.tracks)
        if self.timeline.selected[1]:
            self.timeline.selectionChanged.emit(*self.timeline.selected)
        else:
            self.timeline.selectionChanged.emit(self.timeline.active_track_id, "")

    def export_timeline(self):
        if self._worker is not None and self._worker.isRunning():
            return
        default_path = Path(self.export_folder) / "Clipi_Timeline.mp4"
        output, _ = QFileDialog.getSaveFileName(self, "Export Multi-track Timeline", str(default_path), "MP4 Video (*.mp4)")
        if not output:
            return
        if not output.lower().endswith(".mp4"):
            output += ".mp4"
        raw_target = Path(output).expanduser()
        if raw_target.is_symlink():
            QMessageBox.warning(self, "Output Path Not Supported", "Choose a regular local output file, not a symbolic link.")
            return
        target = raw_target.resolve()
        overwrite = False
        if target.exists():
            answer = QMessageBox.question(self, "Replace Existing Export?", f"This file already exists:\n{target}\n\nReplace it only after the new render has passed validation?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                return
            overwrite = True
        self.export_btn.setEnabled(False)
        self.cancel_export_btn.setEnabled(True)
        self.save_btn.setEnabled(False)
        self.status.setText("Preparing local multi-track export…")
        self.progress.setValue(0)
        self._worker = TimelineExportWorker(
            self.tracks, str(target), self.ratio_combo.currentText(),
            self.resolution_combo.currentText(), overwrite, self,
            quality_crf=self.quality_crf_spin.value(),
        )
        self._worker.progressChanged.connect(self._export_progress)
        self._worker.completed.connect(self._export_completed)
        self._worker.failed.connect(self._export_failed)
        self._worker.finished.connect(self._export_finished)
        self._worker.start()

    def _export_progress(self, value: int, message: str):
        self.progress.setValue(value)
        self.status.setText(message)

    def _export_completed(self, path: str):
        self.status.setText(f"Export complete · {Path(path).name}")
        QMessageBox.information(self, "Timeline Export Complete", f"Your multi-track video was saved locally:\n{path}")

    def _export_failed(self, message: str):
        self.status.setText(str(message))
        if "cancelled" not in str(message).lower():
            QMessageBox.warning(self, "Timeline Export Failed", str(message))

    def cancel_export(self):
        if self._worker is not None and self._worker.isRunning():
            self.status.setText("Cancelling the active render safely…")
            self.cancel_export_btn.setEnabled(False)
            self._worker.cancel()

    def _export_finished(self):
        self.export_btn.setEnabled(True)
        self.cancel_export_btn.setEnabled(False)
        self.save_btn.setEnabled(True)
        self._worker = None

    def reject(self):
        if self._worker is not None and self._worker.isRunning():
            self._worker.cancel()
            self.status.setText("Cancelling the render safely before closing…")
            self.cancel_export_btn.setEnabled(False)
            self._worker.finished.connect(self._reject_after_export)
            return
        self.preview_player.stop()
        super().reject()

    def _reject_after_export(self):
        self.preview_player.stop()
        QDialog.reject(self)

    def closeEvent(self, event):  # noqa: N802
        if self._worker is not None and self._worker.isRunning():
            self._worker.cancel()
            self.preview_player.stop()
            event.ignore()
            self.status.setText("Cancelling the render safely before closing…")
            self._worker.finished.connect(self.close)
            return
        self.preview_player.stop()
        event.accept()

    def accept(self):
        if self._worker is not None and self._worker.isRunning():
            QMessageBox.information(self, "Export in progress", "Cancel or finish the timeline export before saving and closing this editor.")
            return
        self.tracks = normalize_timeline_tracks(self.tracks)
        self.tracksUpdated.emit(self.tracks)
        self.preview_player.stop()
        super().accept()


class AdvancedSubtitleDialog(QDialog):
    """Edit transcript timing/text and import/export standard SubRip files."""

    subtitlesUpdated = Signal(list)

    def __init__(self, segments: list[dict], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Clipi · Advanced Subtitle Editor")
        self.setMinimumSize(900, 620)
        self.resize(1120, 760)
        self.setModal(True)
        self.segments = [dict(item) for item in (segments or [])]
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(10)
        title = QLabel("ADVANCED SUBTITLE EDITOR")
        title.setObjectName("cardTitle")
        root.addWidget(title)
        description = QLabel("Edit subtitle wording and timing, add or remove entries, and import/export standard SRT files. Subtitle text remains on this PC.")
        description.setObjectName("muted")
        description.setWordWrap(True)
        root.addWidget(description)
        actions = QHBoxLayout()
        for label, callback in (("＋ Add Row", self.add_row), ("Remove Selected", self.remove_selected), ("Import SRT", self.import_srt), ("Export SRT", self.export_srt)):
            button = QPushButton(label)
            button.clicked.connect(callback)
            actions.addWidget(button)
        actions.addStretch(1)
        root.addLayout(actions)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Start (seconds)", "End (seconds)", "Subtitle text"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setMinimumHeight(390)
        root.addWidget(self.table, 1)
        self.status = QLabel("Edit cells directly. Start and End are measured in seconds.")
        self.status.setObjectName("muted")
        root.addWidget(self.status)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        save = QPushButton("Save Subtitles")
        save.setObjectName("primaryButton")
        save.clicked.connect(self.save)
        buttons.addWidget(save)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(cancel)
        root.addLayout(buttons)
        self._populate()

    def _populate(self):
        self.table.setRowCount(len(self.segments))
        for row, item in enumerate(self.segments):
            values = [f"{float(item.get('start', 0.0)):.3f}", f"{float(item.get('end', 0.0)):.3f}", str(item.get("text", ""))]
            for col, value in enumerate(values):
                cell = QTableWidgetItem(value)
                if col == 2:
                    cell.setData(Qt.ItemDataRole.UserRole, row)
                self.table.setItem(row, col, cell)

    def _read_rows(self) -> list[dict]:
        rows = []
        for row in range(self.table.rowCount()):
            try:
                start = float(self.table.item(row, 0).text())
                end = float(self.table.item(row, 1).text())
                text = self.table.item(row, 2).text().strip()
            except (AttributeError, ValueError):
                raise ValueError(f"Subtitle row {row + 1} has an invalid time or missing cell.")
            if not text:
                continue
            if start < 0 or end <= start:
                raise ValueError(f"Subtitle row {row + 1} must have a non-negative start and an end after its start.")
            item = {"start": start, "end": end, "text": text}
            text_item = self.table.item(row, 2)
            original_index = text_item.data(Qt.ItemDataRole.UserRole) if text_item is not None else None
            original = self.segments[original_index] if isinstance(original_index, int) and 0 <= original_index < len(self.segments) else None
            if isinstance(original, dict) and text == str(original.get("text", "")).strip() and original.get("words"):
                old_start = float(original.get("start", start))
                old_end = max(old_start + 0.001, float(original.get("end", end)))
                scale = (end - start) / (old_end - old_start)
                shifted_words = []
                for word in original.get("words") or []:
                    word_item = dict(word)
                    word_item["start"] = start + (float(word.get("start", old_start)) - old_start) * scale
                    word_item["end"] = start + (float(word.get("end", old_end)) - old_start) * scale
                    shifted_words.append(word_item)
                item["words"] = shifted_words
            rows.append(item)
        return sorted(rows, key=lambda item: (item["start"], item["end"]))

    def add_row(self):
        row = self.table.rowCount()
        self.table.insertRow(row)
        for col, value in enumerate(("0.000", "1.000", "New subtitle")):
            cell = QTableWidgetItem(value)
            if col == 2:
                cell.setData(Qt.ItemDataRole.UserRole, None)
            self.table.setItem(row, col, cell)
        self.table.selectRow(row)

    def remove_selected(self):
        rows = sorted({index.row() for index in self.table.selectionModel().selectedRows()}, reverse=True)
        for row in rows:
            self.table.removeRow(row)

    def import_srt(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import SubRip Subtitles", str(Path.home()), "SubRip (*.srt)")
        if not path:
            return
        try:
            parsed = parse_srt(Path(path).read_text(encoding="utf-8-sig"))
            if not parsed:
                raise ValueError("No valid subtitle entries were found in this SRT file.")
            self.segments = parsed
            self._populate()
            self.status.setText(f"Imported {len(parsed)} subtitle entries from {Path(path).name}.")
        except Exception as exc:
            QMessageBox.warning(self, "SRT Import Failed", str(exc))

    def export_srt(self):
        try:
            content = serialize_srt(self._read_rows())
            if not content:
                raise ValueError("There are no valid subtitle rows to export.")
            path, _ = QFileDialog.getSaveFileName(self, "Export SubRip Subtitles", str(Path.home() / "Clipi_Subtitles.srt"), "SubRip (*.srt)")
            if not path:
                return
            target = Path(path)
            if target.suffix.lower() != ".srt":
                target = target.with_suffix(".srt")
            target.write_text(content, encoding="utf-8-sig")
            self.status.setText(f"SRT exported locally · {target.name}")
        except Exception as exc:
            QMessageBox.warning(self, "SRT Export Failed", str(exc))

    def save(self):
        try:
            self.segments = self._read_rows()
            self.subtitlesUpdated.emit(self.segments)
            self.accept()
        except Exception as exc:
            QMessageBox.warning(self, "Subtitle Validation", str(exc))
