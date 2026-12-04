"""A lightweight, nondestructive timeline widget for Clipi."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal, QRectF, QPointF, QSize
from PySide6.QtGui import QColor, QBrush, QFont, QPainter, QPen, QLinearGradient
from PySide6.QtWidgets import QWidget

from clipi.core import format_time


class TimelineWidget(QWidget):
    positionRequested = Signal(float)
    rangeChanged = Signal(float, float)

    LEFT_PAD = 24
    RIGHT_PAD = 24
    RULER_TOP = 10
    TRACK_TOP = 54
    TRACK_HEIGHT = 46

    def __init__(self, parent=None):
        super().__init__(parent)
        self.duration = 0.0
        self.position = 0.0
        self.in_point = 0.0
        self.out_point = 0.0
        self.scenes: list[dict] = []
        self.split_points: list[float] = []
        self.theme = {
            "panel": "#15171D", "panel2": "#1D2028", "text": "#F5F6F8",
            "muted": "#A0A5B1", "accent": "#FF941F", "border": "#343945",
            "success": "#38C98A",
        }
        self.zoom = 1.0
        self.viewport_width = 900
        self.pixels_per_second = 1.0
        self._drag_mode: str | None = None
        self._last_valid_range = (0.0, 0.0)
        self.setMinimumHeight(132)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._recalculate_width()

    def sizeHint(self) -> QSize:
        return QSize(max(900, self.width()), 112)

    def set_theme(self, theme: dict) -> None:
        self.theme = dict(theme)
        self.update()

    def set_viewport_width(self, width: int) -> None:
        self.viewport_width = max(320, int(width))
        self._recalculate_width()

    def set_zoom(self, zoom: float) -> None:
        self.zoom = min(8.0, max(0.25, float(zoom)))
        self._recalculate_width()

    def _recalculate_width(self) -> None:
        if self.duration > 0:
            fit_scale = max(0.8, self.viewport_width / max(self.duration, 1.0))
            self.pixels_per_second = fit_scale * self.zoom
            content_width = int(self.duration * self.pixels_per_second) + self.LEFT_PAD + self.RIGHT_PAD
        else:
            self.pixels_per_second = 1.0
            content_width = self.viewport_width
        content_width = min(max(self.viewport_width, content_width), 120_000)
        self.setFixedWidth(content_width)
        self.updateGeometry()
        self.update()

    def set_media(self, duration: float, scenes: list[dict] | None = None) -> None:
        self.duration = max(0.0, float(duration))
        self.scenes = list(scenes or [])
        self.position = 0.0
        self.in_point = 0.0
        self.out_point = self.duration
        self.split_points = []
        self._recalculate_width()

    def set_scenes(self, scenes: list[dict] | None) -> None:
        self.scenes = list(scenes or [])
        self.update()

    def set_position(self, position: float) -> None:
        self.position = min(self.duration, max(0.0, float(position)))
        self.update()

    def set_edit_state(self, in_point: float, out_point: float, split_points: list[float] | None = None) -> None:
        self.in_point = min(self.duration, max(0.0, float(in_point)))
        self.out_point = min(self.duration, max(self.in_point, float(out_point)))
        self.split_points = sorted(
            min(self.out_point, max(self.in_point, float(point))) for point in (split_points or [])
        )
        self.update()

    def _x_for_time(self, seconds: float) -> float:
        return self.LEFT_PAD + min(self.duration, max(0.0, seconds)) * self.pixels_per_second

    def _time_for_x(self, x: float) -> float:
        if self.duration <= 0 or self.pixels_per_second <= 0:
            return 0.0
        return min(self.duration, max(0.0, (x - self.LEFT_PAD) / self.pixels_per_second))

    def _tick_interval(self) -> float:
        target = 76.0 / max(self.pixels_per_second, 0.001)
        intervals = [1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200, 14400]
        return float(next((value for value in intervals if value >= target), 28800))

    def paintEvent(self, event):  # noqa: N802 - Qt event name
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        background = QLinearGradient(0, 0, 0, self.height())
        background.setColorAt(0.0, QColor(self.theme["panel2"]))
        background.setColorAt(1.0, QColor(self.theme["panel"]))
        painter.fillRect(self.rect(), QBrush(background))

        muted = QColor(self.theme["muted"])
        border = QColor(self.theme["border"])
        text = QColor(self.theme["text"])
        accent = QColor(self.theme["accent"])
        track_x = self.LEFT_PAD
        track_y = self.TRACK_TOP
        track_w = max(1, self.width() - self.LEFT_PAD - self.RIGHT_PAD)
        track_rect = QRectF(track_x, track_y, track_w, self.TRACK_HEIGHT)

        if self.duration <= 0:
            painter.setPen(muted)
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Import a video to start editing")
            painter.end()
            return

        # Time ruler and grid.
        painter.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
        interval = self._tick_interval()
        tick = 0.0
        while tick <= self.duration + 0.001:
            x = self._x_for_time(tick)
            painter.setPen(QPen(border, 1, Qt.PenStyle.SolidLine))
            painter.drawLine(QPointF(x, 28), QPointF(x, track_y + self.TRACK_HEIGHT + 7))
            painter.setPen(muted)
            painter.drawText(QPointF(x + 3, 18), format_time(tick, milliseconds=False))
            tick += interval

        # Main media track.
        painter.setPen(QPen(border, 1))
        track_gradient = QLinearGradient(track_rect.topLeft(), track_rect.bottomLeft())
        track_gradient.setColorAt(0.0, QColor(self.theme["panel2"]))
        track_gradient.setColorAt(1.0, QColor(self.theme["panel"]))
        painter.setBrush(QBrush(track_gradient))
        painter.drawRoundedRect(track_rect, 9, 9)

        # Scene blocks and boundaries.
        for index, scene in enumerate(self.scenes):
            start = min(self.duration, max(0.0, float(scene.get("start", 0.0))))
            end = min(self.duration, max(start, float(scene.get("end", start))))
            x1 = self._x_for_time(start)
            x2 = self._x_for_time(end)
            if x2 - x1 < 1:
                continue
            fill = QColor(self.theme["success"])
            fill.setAlpha(55 if index % 2 == 0 else 34)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(fill))
            painter.drawRoundedRect(QRectF(x1, track_y + 3, max(2, x2 - x1), self.TRACK_HEIGHT - 6), 3, 3)
            painter.setPen(QPen(QColor(self.theme["success"]), 1))
            painter.drawLine(QPointF(x1, track_y + 2), QPointF(x1, track_y + self.TRACK_HEIGHT - 2))

        # Selected in/out range.
        in_x = self._x_for_time(self.in_point)
        out_x = self._x_for_time(self.out_point)
        selection = QColor(accent)
        selection.setAlpha(48)
        painter.setPen(QPen(accent, 1))
        painter.setBrush(QBrush(selection))
        painter.drawRoundedRect(QRectF(in_x, track_y + 1, max(1, out_x - in_x), self.TRACK_HEIGHT - 2), 5, 5)

        # Split markers.
        split_pen = QPen(QColor(self.theme["warning"] if "warning" in self.theme else "#F2BE55"), 2)
        split_pen.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(split_pen)
        for point in self.split_points:
            x = self._x_for_time(point)
            painter.drawLine(QPointF(x, track_y - 5), QPointF(x, track_y + self.TRACK_HEIGHT + 8))

        # In/out handles.
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(accent))
        painter.drawRoundedRect(QRectF(in_x - 6, track_y - 6, 12, self.TRACK_HEIGHT + 12), 4, 4)
        painter.drawRoundedRect(QRectF(out_x - 6, track_y - 6, 12, self.TRACK_HEIGHT + 12), 4, 4)
        painter.setPen(QPen(accent, 1))
        painter.drawLine(QPointF(in_x, track_y - 10), QPointF(in_x, track_y + self.TRACK_HEIGHT + 12))
        painter.drawLine(QPointF(out_x, track_y - 10), QPointF(out_x, track_y + self.TRACK_HEIGHT + 12))

        # Playhead.
        play_x = self._x_for_time(self.position)
        play_pen = QPen(text, 2)
        painter.setPen(play_pen)
        painter.drawLine(QPointF(play_x, 24), QPointF(play_x, track_y + self.TRACK_HEIGHT + 14))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(text))
        painter.drawEllipse(QPointF(play_x, 24), 4, 4)

        painter.setPen(muted)
        painter.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
        painter.drawText(QPointF(self.LEFT_PAD, self.height() - 7), f"IN  {format_time(self.in_point)}")
        painter.drawText(QPointF(max(self.LEFT_PAD + 150, self.width() - 180), self.height() - 7),
                         f"OUT  {format_time(self.out_point)}")
        painter.end()

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton or self.duration <= 0:
            return super().mousePressEvent(event)
        x = event.position().x()
        in_x = self._x_for_time(self.in_point)
        out_x = self._x_for_time(self.out_point)
        if abs(x - in_x) <= 10:
            self._drag_mode = "in"
        elif abs(x - out_x) <= 10:
            self._drag_mode = "out"
        else:
            self._drag_mode = "playhead"
        self._apply_mouse_x(x)
        event.accept()

    def mouseMoveEvent(self, event):  # noqa: N802
        if self._drag_mode:
            self._apply_mouse_x(event.position().x())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_mode = None
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _apply_mouse_x(self, x: float) -> None:
        seconds = self._time_for_x(x)
        if self._drag_mode == "in":
            self.in_point = min(seconds, max(0.0, self.out_point - 0.05))
            self.rangeChanged.emit(self.in_point, self.out_point)
        elif self._drag_mode == "out":
            self.out_point = max(seconds, min(self.duration, self.in_point + 0.05))
            self.rangeChanged.emit(self.in_point, self.out_point)
        else:
            self.position = seconds
            self.positionRequested.emit(seconds)
        self.update()
