"""Clipi v1.6.2 "Aurora" interface layer.

Everything in this module is presentation only: a calmer stylesheet layer, a few
animated widgets, a guided "next step" bar, toast notifications, a Ctrl+K quick
actions palette and a simplified Home page.  No media, path or project data is
read or changed here; the window passes in plain callbacks.

Safety notes
------------
* Every custom ``paintEvent`` is wrapped by :func:`safe_paint`.  If a painter ever
  raises, the widget logs once, stops its timer and stays blank instead of
  raising on every animation frame (which would spam the global error dialog).
* Animations only run while their widget is visible.
"""
from __future__ import annotations

import functools
import logging
import math
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import (
    Qt, QAbstractAnimation, QEasingCurve, QEvent, QObject, QPoint, QPointF, QPropertyAnimation,
    QRectF, QSize, QTimer, QVariantAnimation, Signal,
)
from PySide6.QtGui import (
    QBrush, QColor, QFont, QFontMetrics, QIcon, QPainter, QPainterPath, QPen,
    QPixmap, QRadialGradient, QTextOption, QMovie,
)
from PySide6.QtWidgets import (
    QDialog, QFrame, QGraphicsOpacityEffect, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QPushButton, QScrollArea, QSizePolicy,
    QVBoxLayout, QWidget,
)

LOG = logging.getLogger(__name__)

VIDEO_EXTENSIONS = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".wmv"}


# --------------------------------------------------------------------------- colour helpers
def mix(a: str, b: str, ratio: float) -> str:
    """Blend colour ``a`` towards ``b`` by ``ratio`` (0..1) and return ``#rrggbb``."""
    ca, cb = QColor(a), QColor(b)
    ratio = max(0.0, min(1.0, ratio))

    def channel(x: int, y: int) -> int:
        return int(round(x + (y - x) * ratio))

    return QColor(channel(ca.red(), cb.red()), channel(ca.green(), cb.green()),
                  channel(ca.blue(), cb.blue())).name()


def rgba(color: str, alpha: float) -> str:
    """CSS-style rgba() string accepted by Qt style sheets (alpha 0..1)."""
    c = QColor(color)
    return f"rgba({c.red()}, {c.green()}, {c.blue()}, {int(max(0.0, min(1.0, alpha)) * 255)})"


def alpha_color(color: str, alpha: float) -> QColor:
    c = QColor(color)
    c.setAlphaF(max(0.0, min(1.0, alpha)))
    return c


def luminance(color: str) -> float:
    c = QColor(color)
    return 0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()


def readable_on(color: str) -> str:
    """Dark text on bright fills, white text on dark fills."""
    return "#10121A" if luminance(color) > 140 else "#FFFFFF"


def safe_paint(method):
    """Never let a paint bug raise from a timer-driven repaint loop."""
    @functools.wraps(method)
    def wrapper(self, event):
        if getattr(self, "_paint_failed", False):
            return
        try:
            method(self, event)
        except Exception:  # pragma: no cover - defensive, GUI only
            self._paint_failed = True
            LOG.exception("Clipi paint error in %s; animation disabled for this widget", type(self).__name__)
            stop = getattr(self, "_stop_timer", None)
            if callable(stop):
                stop()
    return wrapper


def greeting_for_now() -> str:
    hour = datetime.now().hour
    if hour < 5:
        return "BURNING THE MIDNIGHT OIL"
    if hour < 12:
        return "GOOD MORNING"
    if hour < 17:
        return "GOOD AFTERNOON"
    return "GOOD EVENING"


def short_name(text: str, limit: int = 44) -> str:
    text = str(text or "")
    return text if len(text) <= limit else text[: limit - 1] + "…"


# --------------------------------------------------------------------------- stylesheet layer
def _rule(selector: str, props: dict) -> str:
    body = "; ".join(f"{key}: {value}" for key, value in props.items())
    return f"{selector} {{ {body}; }}"


def modern_stylesheet(t: dict, scale: float = 1.0, asset_dir: Path | str | None = None) -> str:
    """Return the Aurora polish layer.  It is appended after the base sheet so it wins ties.

    Design rules: flat calm surfaces, 1px borders, one accent used for action and
    focus, consistent radii (10 / 14 / 18) and dark scrollbars that match the theme.
    """
    s = scale

    def pt(value: float) -> str:
        return f"{round(value * s, 1)}pt"

    def px(value: float) -> str:
        return f"{round(value * s)}px"

    bg, sidebar, panel, panel2 = t["bg"], t["sidebar"], t["panel"], t["panel2"]
    text, muted, border = t["text"], t["muted"], t["border"]
    accent, hover = t["accent"], t["accent_hover"]
    sec = t.get("secondary", accent)
    success = t.get("success", "#38D58A")
    field = mix(bg, panel, 0.55)
    soft = mix(border, panel, 0.45)
    grad_end = mix(accent, sec, 0.45) if sec != accent else hover
    primary_text = readable_on(mix(accent, grad_end, 0.5))
    handle = mix(border, text, 0.22)

    icon_dir = Path(asset_dir) / "icons" if asset_dir else None
    chevron = (icon_dir / "chevron_down.png") if icon_dir else None
    check = (icon_dir / "check_white.png") if icon_dir else None

    r: list[str] = []
    add = r.append

    # --- surfaces ---------------------------------------------------------------
    add(_rule("QFrame#card", {
        "background": panel, "border": f"1px solid {soft}", "border-top": f"1px solid {soft}",
        "border-radius": "16px"}))
    add(_rule("QFrame#hero, QFrame#studioHero, QFrame#helpHero", {
        "background": panel, "border": f"1px solid {soft}", "border-top": f"1px solid {soft}",
        "border-radius": "18px"}))
    add(_rule("QFrame#pageBanner", {
        "background": panel, "border": f"1px solid {soft}", "border-top": f"1px solid {soft}",
        "border-left": f"4px solid {accent}", "border-radius": "14px"}))
    add(_rule("QFrame#topbarFrame", {
        "background": panel, "border": f"1px solid {soft}", "border-top": f"1px solid {soft}",
        "border-radius": "16px"}))
    add(_rule("QWidget#sidebar", {
        "background": f"qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 {sidebar},stop:1 {bg})",
        "border-right": f"1px solid {soft}"}))
    add(_rule("QLabel#pageTitle", {"font-size": pt(22), "font-weight": "700", "letter-spacing": "0px"}))
    add(_rule("QLabel#cardTitle", {"font-size": pt(11.5), "font-weight": "700", "letter-spacing": "0.2px"}))
    add(_rule("QLabel#pageEyebrow", {"color": hover, "font-weight": "700"}))

    # --- sidebar -----------------------------------------------------------------
    add(_rule("QScrollArea#navScroll", {"background": "transparent", "border": "0"}))
    add(_rule("QScrollArea#navScroll > QWidget > QWidget", {"background": "transparent"}))
    add(_rule("QWidget#navContainer", {"background": "transparent"}))
    add(_rule("QLabel#navSection", {
        "color": muted, "font-size": pt(7.6), "font-weight": "700", "letter-spacing": "1.6px",
        "padding": "10px 10px 3px 12px"}))
    add(_rule("QPushButton#navButton", {
        "text-align": "left", "background": "transparent", "color": mix(text, muted, 0.25),
        "border": "1px solid transparent", "border-radius": "10px",
        "padding": f"4px 10px", "min-height": "34px", "font-size": pt(10.4), "font-weight": "600"}))
    add(_rule("QPushButton#navButton:hover", {
        "background": rgba(text, 0.06), "border": "1px solid transparent", "color": text}))
    add(_rule("QPushButton#navButton:checked", {
        "background": f"qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {rgba(accent, 0.30)},stop:1 {rgba(accent, 0.07)})",
        "border": f"1px solid {rgba(accent, 0.55)}", "color": hover, "font-weight": "700"}))
    add(_rule("QLabel#brand", {"font-size": pt(22), "font-weight": "800", "letter-spacing": "2px"}))

    # --- top bar -----------------------------------------------------------------
    add(_rule("QLabel#topContext", {
        "color": text, "font-size": pt(14.5), "font-weight": "700", "letter-spacing": "0px"}))
    add(_rule("QLabel#topSub", {"color": muted, "font-size": pt(9)}))
    add(_rule("QLabel#topProjectBadge", {
        "color": success, "background": rgba(success, 0.12), "border": f"1px solid {rgba(success, 0.40)}",
        "border-radius": "10px", "padding": "5px 11px", "font-size": pt(8), "font-weight": "700"}))
    add(_rule("QPushButton#ghostButton", {
        "background": "transparent", "border": f"1px solid {soft}", "border-bottom": f"1px solid {soft}",
        "border-radius": "10px", "color": text, "padding": f"{px(7)} {px(12)}", "min-height": px(22),
        "font-weight": "600"}))
    add(_rule("QPushButton#ghostButton:hover", {
        "background": rgba(accent, 0.10), "border": f"1px solid {rgba(accent, 0.70)}", "color": hover}))
    add(_rule("QPushButton#ghostButton:pressed", {"background": rgba(accent, 0.18)}))
    add(_rule("QPushButton#iconButton", {"font-size": pt(16), "padding": "4px", "border-radius": "10px"}))

    # --- buttons -----------------------------------------------------------------
    add(_rule("QPushButton", {
        "background": panel2, "border": f"1px solid {soft}", "border-bottom": f"1px solid {soft}",
        "border-radius": "10px", "padding": f"{px(8)} {px(15)}", "color": text,
        "min-height": px(22), "font-weight": "600"}))
    add(_rule("QPushButton:hover", {
        "background": mix(panel2, text, 0.06), "border": f"1px solid {rgba(accent, 0.75)}"}))
    add(_rule("QPushButton:pressed", {"background": mix(panel2, bg, 0.4), "padding-top": px(9)}))
    add(_rule("QPushButton:disabled", {
        "color": rgba(muted, 0.65), "background": rgba(panel, 0.6), "border": f"1px solid {rgba(border, 0.5)}"}))
    add(_rule("QPushButton:focus", {"border": f"1px solid {accent}"}))
    add(_rule("QPushButton#primaryButton, QPushButton#guideButton", {
        "background": f"qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {accent},stop:1 {grad_end})",
        "color": primary_text, "border": f"1px solid {rgba(hover, 0.9)}", "border-bottom": f"1px solid {rgba(hover, 0.9)}",
        "border-radius": "11px", "font-weight": "700", "padding": f"{px(10)} {px(20)}"}))
    add(_rule("QPushButton#primaryButton:hover, QPushButton#guideButton:hover", {
        "background": f"qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {hover},stop:1 {mix(grad_end, '#FFFFFF', 0.18)})",
        "border": f"1px solid {text}"}))
    add(_rule("QPushButton#primaryButton:pressed, QPushButton#guideButton:pressed", {
        "background": f"qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {mix(accent, bg, 0.25)},stop:1 {mix(grad_end, bg, 0.25)})",
        "padding-top": px(11)}))
    add(_rule("QPushButton#primaryButton:disabled", {
        "background": panel2, "color": muted, "border": f"1px solid {soft}"}))
    add(_rule("QPushButton#choiceButton", {
        "min-height": px(30), "padding": f"{px(8)} {px(15)}", "border-radius": "10px", "font-weight": "700"}))
    add(_rule("QPushButton#choiceButton:checked", {
        "background": f"qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {accent},stop:1 {grad_end})",
        "color": primary_text, "border": f"1px solid {hover}", "border-bottom": f"1px solid {hover}"}))
    add(_rule("QPushButton#themeButton:checked, QPushButton#studioPreset:checked", {
        "border": f"2px solid {accent}", "background": rgba(accent, 0.12), "color": hover}))
    add(_rule("QPushButton#dangerButton", {
        "background": "#C62A47", "border": "1px solid #FF8296", "border-bottom": "1px solid #FF8296",
        "color": "#FFFFFF", "font-weight": "700"}))
    add(_rule("QPushButton#dangerButton:hover", {"background": "#E34B65", "border-color": "#FFC0CB"}))

    # --- inputs ------------------------------------------------------------------
    add(_rule("QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QTextEdit, QPlainTextEdit", {
        "background": field, "border": f"1px solid {soft}", "border-radius": "10px",
        "padding": f"{px(7)} {px(10)}", "selection-background-color": accent,
        "selection-color": readable_on(accent), "min-height": px(22)}))
    add(_rule("QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover, QComboBox:hover", {
        "border": f"1px solid {rgba(accent, 0.55)}"}))
    add(_rule("QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QTextEdit:focus", {
        "border": f"1px solid {accent}", "background": mix(field, accent, 0.05)}))
    add(_rule("QSpinBox", {"font-size": pt(10.5), "font-weight": "700"}))
    add(_rule("QComboBox::drop-down", {"border": "0", "width": "28px", "background": "transparent"}))
    if chevron is not None and chevron.is_file():
        add(_rule("QComboBox::down-arrow", {
            "image": f'url("{chevron.as_posix()}")', "width": "14px", "height": "14px"}))
    add(_rule("QComboBox QAbstractItemView", {
        "background": panel, "border": f"1px solid {soft}", "border-radius": "8px", "padding": "4px",
        "selection-background-color": rgba(accent, 0.35), "selection-color": text, "outline": "0"}))
    add(_rule("QCheckBox", {"spacing": "9px", "font-weight": "600"}))
    add(_rule("QCheckBox::indicator", {
        "width": "18px", "height": "18px", "border": f"1px solid {border}", "border-radius": "6px",
        "background": field}))
    add(_rule("QCheckBox::indicator:hover", {"border": f"1px solid {accent}"}))
    checked = {"background": accent, "border": f"1px solid {hover}"}
    if check is not None and check.is_file():
        checked["image"] = f'url("{check.as_posix()}")'
    add(_rule("QCheckBox::indicator:checked", checked))
    add(_rule("QSlider::groove:horizontal", {"background": rgba(border, 0.8), "height": "6px", "border-radius": "3px"}))
    add(_rule("QSlider::sub-page:horizontal", {
        "background": f"qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {accent},stop:1 {hover})", "border-radius": "3px"}))
    add(_rule("QSlider::handle:horizontal", {
        "background": text, "width": "14px", "height": "14px", "margin": "-5px 0",
        "border": f"3px solid {accent}", "border-radius": "10px"}))
    add(_rule("QSlider::handle:horizontal:hover", {"border": f"3px solid {hover}"}))

    # --- progress ----------------------------------------------------------------
    add(_rule("QProgressBar", {
        "background": rgba(border, 0.55), "border": "0", "border-radius": "7px", "color": text,
        "text-align": "center", "min-height": px(12), "font-weight": "700"}))
    add(_rule("QProgressBar::chunk", {
        "background": f"qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {accent},stop:1 {sec if sec != accent else hover})",
        "border-radius": "7px"}))

    # --- tables / lists ----------------------------------------------------------
    add(_rule("QTableWidget", {
        "background": field, "alternate-background-color": mix(field, panel, 0.5),
        "border": f"1px solid {soft}", "border-radius": "12px", "gridline-color": rgba(border, 0.45), "outline": "0"}))
    add(_rule("QTableWidget::item:selected", {"background": rgba(accent, 0.28), "color": text}))
    add(_rule("QTableWidget::item:hover", {"background": rgba(accent, 0.10)}))
    add(_rule("QHeaderView::section", {
        "background": panel, "color": muted, "border": "0", "border-bottom": f"1px solid {soft}",
        "padding": f"{px(9)} {px(10)}", "font-weight": "700", "letter-spacing": "0.3px"}))
    add(_rule("QListWidget#helpTopicList", {
        "background": field, "border": f"1px solid {soft}", "border-radius": "12px", "outline": "0"}))
    add(_rule("QListWidget#helpTopicList::item:selected", {
        "background": rgba(accent, 0.22), "color": hover, "border": f"1px solid {rgba(accent, 0.6)}"}))
    add(_rule("QTextBrowser#helpBrowser", {
        "background": field, "border": f"1px solid {soft}", "border-radius": "12px"}))

    # --- tooltips + scrollbars (dark rails that match the theme) ----------------------
    add(_rule("QToolTip", {
        "background": panel2, "color": text, "border": f"1px solid {rgba(accent, 0.7)}",
        "border-radius": "6px", "padding": "6px 10px"}))
    for orient, size_prop, min_prop in (("vertical", "width", "min-height"), ("horizontal", "height", "min-width")):
        add(_rule(f"QScrollBar:{orient}", {
            "background": "transparent", "border": "0", size_prop: "11px", "margin": "2px"}))
        add(_rule(f"QScrollBar::handle:{orient}", {
            "background": handle, "border": "0", "border-radius": "4px", min_prop: "34px"}))
        add(_rule(f"QScrollBar::handle:{orient}:hover", {"background": accent, "border": "0"}))
        add(_rule(f"QScrollBar::handle:{orient}:pressed", {"background": hover, "border": "0"}))
        add(_rule(f"QScrollBar::add-line:{orient}, QScrollBar::sub-line:{orient}", {
            "height" if orient == "vertical" else "width": "0px", "border": "0", "background": "transparent"}))
        add(_rule(f"QScrollBar::add-page:{orient}, QScrollBar::sub-page:{orient}", {"background": "transparent"}))
    add(_rule("QAbstractScrollArea::corner", {"background": "transparent", "border": "0"}))
    add(_rule("QSplitter::handle", {"background": soft}))

    # --- guide bar ---------------------------------------------------------------
    add(_rule("QFrame#guideBar", {
        "background": f"qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {rgba(accent, 0.20)},stop:0.6 {rgba(accent, 0.06)},stop:1 {rgba(sec, 0.10)})",
        "border": f"1px solid {rgba(accent, 0.45)}", "border-radius": "14px"}))
    add(_rule("QLabel#guideTitle", {"font-size": pt(11.5), "font-weight": "700", "color": text}))
    add(_rule("QLabel#guideText", {"font-size": pt(9.4), "color": muted}))
    add(_rule("QPushButton#guideClose", {
        "background": "transparent", "border": "0", "color": muted, "padding": "2px",
        "min-width": "26px", "max-width": "26px", "min-height": "26px", "max-height": "26px", "border-radius": "13px"}))
    add(_rule("QPushButton#guideClose:hover", {"background": rgba(text, 0.12), "color": text}))

    # --- toast + command palette -------------------------------------------------------
    add(_rule("QFrame#toast", {
        "background": panel2, "border": f"1px solid {rgba(accent, 0.55)}", "border-radius": "12px"}))
    add(_rule("QDialog#commandPalette", {
        "background": panel, "color": text, "border": f"1px solid {accent}", "border-radius": "16px"}))
    add(_rule("QLineEdit#paletteInput", {
        "background": field, "color": text, "border": f"1px solid {soft}", "border-radius": "12px",
        "padding": f"{px(11)} {px(14)}", "font-size": pt(12)}))
    add(_rule("QListWidget#paletteList", {
        "background": panel2, "color": text, "border": "0", "outline": "0", "font-size": pt(10.6)}))
    add(_rule("QListWidget#paletteList::item", {"padding": f"{px(10)} {px(12)}", "border-radius": "9px", "margin": "1px 2px"}))
    add(_rule("QListWidget#paletteList::item:selected", {
        "background": accent, "color": readable_on(accent), "border": f"1px solid {accent}"}))
    add(_rule("QLabel#paletteHint", {"color": muted, "font-size": pt(8.4)}))

    # --- home page ---------------------------------------------------------------
    add(_rule("QScrollArea#homeScroll, QWidget#homePage", {"background": "transparent", "border": "0"}))
    add(_rule("QScrollArea#homeScroll > QWidget > QWidget", {"background": "transparent"}))
    add(_rule("QLabel#homeChip", {
        "color": success, "background": rgba(success, 0.12), "border": f"1px solid {rgba(success, 0.40)}",
        "border-radius": "10px", "padding": "4px 11px", "font-size": pt(8.2), "font-weight": "700"}))
    add(_rule("QLabel#homeGreeting", {"color": hover, "font-size": pt(9), "font-weight": "700", "letter-spacing": "2px"}))
    add(_rule("QLabel#homeHeadline", {"color": text, "font-size": pt(25), "font-weight": "800"}))
    add(_rule("QLabel#homeSub", {"color": mix(text, muted, 0.45), "font-size": pt(11)}))
    add(_rule("QLabel#homeSection", {"color": text, "font-size": pt(12.5), "font-weight": "700"}))
    add(_rule("QLabel#homeSectionHint", {"color": muted, "font-size": pt(9.2)}))
    add(_rule("QFrame#homeCard", {
        "background": panel, "border": f"1px solid {soft}", "border-radius": "16px"}))
    add(_rule("QLabel#homeCardTitle", {"color": muted, "font-size": pt(8), "font-weight": "700", "letter-spacing": "1.6px"}))
    add(_rule("QLabel#homeKey", {"color": muted, "font-size": pt(9.4)}))
    add(_rule("QLabel#homeValue", {"color": text, "font-size": pt(9.6), "font-weight": "600"}))
    add(_rule("QLabel#homeMuted", {"color": muted, "font-size": pt(8.6)}))
    add(_rule("QLabel#homeDot", {"color": success, "font-size": pt(9)}))
    add(_rule("QPushButton#toolChip", {
        "background": panel, "border": f"1px solid {soft}", "border-radius": "12px", "text-align": "left",
        "padding": f"{px(10)} {px(14)}", "min-height": px(26), "font-size": pt(10), "font-weight": "600"}))
    add(_rule("QPushButton#toolChip:hover", {
        "background": rgba(accent, 0.10), "border": f"1px solid {rgba(accent, 0.7)}", "color": hover}))
    return "\n".join(r)


# --------------------------------------------------------------------------- animation helpers
def fade_in(widget: QWidget, owner: QObject, duration: int = 280, start: float = 0.0):
    """Fade ``widget`` in and always remove the temporary effect afterwards."""
    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(start)
    widget.setGraphicsEffect(effect)
    animation = QPropertyAnimation(effect, b"opacity", owner)
    animation.setDuration(duration)
    animation.setStartValue(start)
    animation.setEndValue(1.0)
    animation.setEasingCurve(QEasingCurve.Type.OutCubic)

    def cleanup():
        try:
            widget.setGraphicsEffect(None)
        except RuntimeError:
            pass

    animation.finished.connect(cleanup)
    animation.start()
    return animation


class _Animated(QFrame):
    """Mixin-like base: a frame with a visibility-gated repaint timer."""

    FRAME_MS = 40

    def __init__(self, parent=None):
        super().__init__(parent)
        self._paint_failed = False
        self._timer = QTimer(self)
        self._timer.setInterval(self.FRAME_MS)
        self._timer.timeout.connect(self.update)

    def _stop_timer(self):
        self._timer.stop()

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        if not self._paint_failed:
            self._timer.start()

    def hideEvent(self, event):  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)


# --------------------------------------------------------------------------- hero banner
class AuroraHero(_Animated):
    """Home banner: drifting colour glows plus a stable animated brand mark."""

    def __init__(self, logo_path: Path | None, spark_path: Path | None = None, parent=None):
        super().__init__(parent)
        self.setObjectName("auroraHero")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self._logo = QPixmap(str(logo_path)) if logo_path and Path(logo_path).is_file() else QPixmap()
        self._logo_movie: QMovie | None = None
        if spark_path and Path(spark_path).is_file():
            self._logo_movie = QMovie(str(spark_path))
            self._logo_movie.setCacheMode(QMovie.CacheMode.CacheAll)
            self._logo_movie.frameChanged.connect(lambda *_: self.update())
            self._logo_movie.start()
        self._colors = {"base": "#12161F", "c1": "#FF8A24", "c2": "#A65CFF", "c3": "#35C987", "border": "#354258"}
        self._t0 = time.monotonic()

    def set_theme(self, t: dict):
        accent = t["accent"]
        sec = t.get("secondary", t["accent_hover"])
        self._colors = {
            "base": mix(t["bg"], t["panel"], 0.65), "c1": accent, "c2": sec,
            "c3": t["accent_hover"], "border": mix(t["border"], t["panel"], 0.4),
        }
        self.update()

    @safe_paint
    def paintEvent(self, event):  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        if w < 10 or h < 10:
            p.end()
            return
        rect = QRectF(0.5, 0.5, w - 1.0, h - 1.0)
        clip = QPainterPath()
        clip.addRoundedRect(rect, 20, 20)
        p.setClipPath(clip)
        p.fillRect(self.rect(), QColor(self._colors["base"]))
        t = time.monotonic() - self._t0
        blobs = (
            (self._colors["c1"], 0.18 + 0.10 * math.sin(t * 0.50), 0.30 + 0.20 * math.cos(t * 0.37), 0.60, 120),
            (self._colors["c2"], 0.82 + 0.08 * math.cos(t * 0.43), 0.20 + 0.22 * math.sin(t * 0.55), 0.55, 105),
            (self._colors["c3"], 0.52 + 0.16 * math.sin(t * 0.31 + 1.0), 1.02 + 0.06 * math.cos(t * 0.62), 0.50, 70),
        )
        for color, fx, fy, fr, alpha in blobs:
            gradient = QRadialGradient(QPointF(w * fx, h * fy), max(w, h) * fr * 0.62)
            gradient.setColorAt(0.0, alpha_color(color, alpha / 255.0))
            gradient.setColorAt(1.0, alpha_color(color, 0.0))
            p.fillRect(self.rect(), QBrush(gradient))
        # Animated Clipi logo reveal: fixed frame and fixed position, GIF frames only change.
        if (not self._logo.isNull() or self._logo_movie is not None) and w > 640:
            size = int(min(h * 0.74, 168))
            cx, cy = w - size * 0.5 - 46.0, h * 0.5
            glow = QRadialGradient(QPointF(cx, cy), size * 0.95)
            glow.setColorAt(0.0, alpha_color(self._colors["c1"], 0.26))
            glow.setColorAt(1.0, alpha_color(self._colors["c1"], 0.0))
            p.fillRect(self.rect(), QBrush(glow))
            artwork = self._logo_movie.currentPixmap() if self._logo_movie is not None else self._logo
            if not artwork.isNull():
                scaled = artwork.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                                        Qt.TransformationMode.SmoothTransformation)
                p.drawPixmap(int(cx - scaled.width() / 2), int(cy - scaled.height() / 2), scaled)
        p.setClipping(False)
        p.setPen(QPen(QColor(self._colors["border"]), 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(clip)
        p.end()


# --------------------------------------------------------------------------- drop zone
class DropZone(_Animated):
    """Large drag-and-drop / click-to-browse target with a marching dashed border."""

    fileDropped = Signal(str)
    browseRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("dropZone")
        self.setAcceptDrops(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(236)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._hover = 0.0
        self._dragging = False
        self._t0 = time.monotonic()
        self._colors = {"panel": "#151B28", "bg": "#080B12", "accent": "#FF8A24", "hover": "#FFC06B",
                        "text": "#F7F8FC", "muted": "#AAB4C5"}
        self._scale = 1.0
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(200)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_anim)

    def set_theme(self, t: dict, scale: float = 1.0):
        self._colors = {"panel": t["panel"], "bg": t["bg"], "accent": t["accent"], "hover": t["accent_hover"],
                        "text": t["text"], "muted": t["muted"]}
        self._scale = scale
        self.update()

    def _on_anim(self, value):
        self._hover = float(value)
        self.update()

    def _go(self, target: float):
        self._anim.stop()
        self._anim.setStartValue(self._hover)
        self._anim.setEndValue(target)
        self._anim.start()

    def enterEvent(self, event):  # noqa: N802
        self._go(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event):  # noqa: N802
        if not self._dragging:
            self._go(0.0)
        super().leaveEvent(event)

    @staticmethod
    def _video_paths(event) -> list[str]:
        mime = event.mimeData()
        if not mime.hasUrls():
            return []
        return [u.toLocalFile() for u in mime.urls()
                if u.isLocalFile() and Path(u.toLocalFile()).suffix.lower() in VIDEO_EXTENSIONS]

    def dragEnterEvent(self, event):  # noqa: N802
        if self._video_paths(event):
            self._dragging = True
            self._go(1.0)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event):  # noqa: N802
        self._dragging = False
        self._go(0.0)
        super().dragLeaveEvent(event)

    def dropEvent(self, event):  # noqa: N802
        paths = self._video_paths(event)
        self._dragging = False
        self._go(0.0)
        if paths:
            event.acceptProposedAction()
            self.fileDropped.emit(paths[0])
        else:
            event.ignore()

    def mouseReleaseEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.browseRequested.emit()
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.browseRequested.emit()
            return
        super().keyPressEvent(event)

    @safe_paint
    def paintEvent(self, event):  # noqa: N802
        c = self._colors
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        t = time.monotonic() - self._t0
        hv = self._hover
        rect = QRectF(1.5, 1.5, w - 3.0, h - 3.0)
        path = QPainterPath()
        path.addRoundedRect(rect, 18, 18)
        p.fillPath(path, QBrush(QColor(mix(c["panel"], c["bg"], 0.35))))
        p.fillPath(path, QBrush(alpha_color(c["accent"], 0.04 + 0.12 * hv)))
        pen = QPen(alpha_color(c["accent"], 0.50 + 0.40 * hv), 1.8)
        pen.setStyle(Qt.PenStyle.CustomDashLine)
        pen.setDashPattern([5.0, 4.0])
        pen.setDashOffset(-t * (9.0 if self._dragging else 2.5))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)
        if self.hasFocus():
            p.setPen(QPen(QColor(c["hover"]), 1.4))
            p.drawRoundedRect(rect.adjusted(4, 4, -4, -4), 15, 15)

        # Upload icon (drawn, so it never depends on emoji fonts)
        cx, cy = w / 2.0, h * 0.36
        bob = math.sin(t * 2.2) * (4.0 + 3.0 * hv)
        ring = QRadialGradient(QPointF(cx, cy), 58)
        ring.setColorAt(0.0, alpha_color(c["accent"], 0.28 + 0.18 * hv))
        ring.setColorAt(1.0, alpha_color(c["accent"], 0.0))
        p.fillRect(QRectF(cx - 70, cy - 70, 140, 140), QBrush(ring))
        icon_pen = QPen(QColor(c["hover"]), 3.2)
        icon_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        icon_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(icon_pen)
        tray = QPainterPath()
        tray.moveTo(cx - 22, cy + 8)
        tray.lineTo(cx - 22, cy + 22)
        tray.lineTo(cx + 22, cy + 22)
        tray.lineTo(cx + 22, cy + 8)
        p.drawPath(tray)
        p.drawLine(QPointF(cx, cy + 12 + bob * 0.3), QPointF(cx, cy - 14 + bob))
        p.drawLine(QPointF(cx - 10, cy - 4 + bob), QPointF(cx, cy - 14 + bob))
        p.drawLine(QPointF(cx + 10, cy - 4 + bob), QPointF(cx, cy - 14 + bob))

        # Text
        title_font = QFont(self.font())
        title_font.setPointSizeF(13.5 * self._scale)
        title_font.setBold(True)
        p.setFont(title_font)
        p.setPen(QColor(c["text"]))
        title = "Drop the video to import it" if self._dragging else "Drop your video here"
        p.drawText(QRectF(0, h * 0.56, w, 32), Qt.AlignmentFlag.AlignCenter, title)
        sub_font = QFont(self.font())
        sub_font.setPointSizeF(9.8 * self._scale)
        p.setFont(sub_font)
        p.setPen(QColor(c["muted"]))
        p.drawText(QRectF(0, h * 0.56 + 32, w, 24), Qt.AlignmentFlag.AlignCenter, "or click anywhere here to browse your files")
        tag_font = QFont(self.font())
        tag_font.setPointSizeF(8.4 * self._scale)
        tag_font.setBold(True)
        p.setFont(tag_font)
        p.setPen(alpha_color(c["muted"], 0.85))
        p.drawText(QRectF(0, h * 0.56 + 62, w, 22), Qt.AlignmentFlag.AlignCenter,
                   "MP4  ·  MOV  ·  MKV  ·  AVI  ·  WEBM  ·  M4V")
        p.end()


# --------------------------------------------------------------------------- action card
class ActionCard(QFrame):
    """Big clickable card with an icon, title, description and a hover-animated arrow."""

    clicked = Signal()

    def __init__(self, icon_path: Path | None, title: str, text: str, tone: str = "accent", parent=None):
        super().__init__(parent)
        self.setObjectName("actionCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(164)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._paint_failed = False
        self._title, self._text, self._tone = title, text, tone
        self._icon = QIcon(str(icon_path)) if icon_path and Path(icon_path).is_file() else QIcon()
        self._hover = 0.0
        self._scale = 1.0
        self._colors = {"panel": "#151B28", "panel2": "#202A3A", "border": "#354258", "text": "#F7F8FC",
                        "muted": "#AAB4C5", "accent": "#FF8A24", "hover": "#FFC06B", "tone": "#FF8A24"}
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(180)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_anim)
        self.setAccessibleName(title)
        self.setToolTip(text)

    def set_theme(self, t: dict, scale: float = 1.0):
        tones = {"accent": t["accent"], "secondary": t.get("secondary", t["accent_hover"]),
                 "success": t.get("success", "#38D58A")}
        self._colors = {"panel": t["panel"], "panel2": t["panel2"], "border": t["border"], "text": t["text"],
                        "muted": t["muted"], "accent": t["accent"], "hover": t["accent_hover"],
                        "tone": tones.get(self._tone, t["accent"])}
        self._scale = scale
        self.update()

    def _on_anim(self, value):
        self._hover = float(value)
        self.update()

    def _go(self, target: float):
        self._anim.stop()
        self._anim.setStartValue(self._hover)
        self._anim.setEndValue(target)
        self._anim.start()

    def enterEvent(self, event):  # noqa: N802
        self._go(1.0)
        super().enterEvent(event)

    def leaveEvent(self, event):  # noqa: N802
        self._go(0.0)
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
            return
        super().keyPressEvent(event)

    @safe_paint
    def paintEvent(self, event):  # noqa: N802
        c = self._colors
        hv = self._hover
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        w, h = float(self.width()), float(self.height())
        lift = 3.0 * hv
        rect = QRectF(1.5, 4.0 - lift, w - 3.0, h - 7.0)
        path = QPainterPath()
        path.addRoundedRect(rect, 16, 16)
        p.fillPath(path, QBrush(QColor(c["panel"])))
        glow = QRadialGradient(QPointF(rect.left() + 60, rect.top() + 30), max(w, 220) * 0.8)
        glow.setColorAt(0.0, alpha_color(c["tone"], 0.10 + 0.14 * hv))
        glow.setColorAt(1.0, alpha_color(c["tone"], 0.0))
        p.save()
        p.setClipPath(path)
        p.fillRect(self.rect(), QBrush(glow))
        p.restore()
        border = QColor(mix(c["border"], c["tone"], hv))
        border.setAlphaF(0.55 + 0.45 * hv)
        p.setPen(QPen(border, 1.4 if (hv > 0.5 or self.hasFocus()) else 1.0))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawPath(path)

        pad = 20.0
        icon_box = QRectF(rect.left() + pad, rect.top() + pad, 46, 46)
        box_path = QPainterPath()
        box_path.addRoundedRect(icon_box, 13, 13)
        p.fillPath(box_path, QBrush(alpha_color(c["tone"], 0.16 + 0.10 * hv)))
        p.setPen(QPen(alpha_color(c["tone"], 0.55), 1.0))
        p.drawPath(box_path)
        if not self._icon.isNull():
            pm = self._icon.pixmap(QSize(28, 28))
            p.drawPixmap(int(icon_box.center().x() - pm.width() / 2), int(icon_box.center().y() - pm.height() / 2), pm)

        title_font = QFont(self.font())
        title_font.setPointSizeF(12.6 * self._scale)
        title_font.setBold(True)
        p.setFont(title_font)
        p.setPen(QColor(c["text"]))
        p.drawText(QRectF(rect.left() + pad, rect.top() + pad + 56, rect.width() - pad * 2 - 30, 28),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self._title)
        body_font = QFont(self.font())
        body_font.setPointSizeF(9.6 * self._scale)
        p.setFont(body_font)
        p.setPen(QColor(c["muted"]))
        wrap = QTextOption(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        wrap.setWrapMode(QTextOption.WrapMode.WordWrap)
        p.drawText(QRectF(rect.left() + pad, rect.top() + pad + 86, rect.width() - pad * 2, rect.height() - pad - 90),
                   self._text, wrap)

        # Arrow nudges right on hover
        arrow_font = QFont(self.font())
        arrow_font.setPointSizeF(16 * self._scale)
        arrow_font.setBold(True)
        p.setFont(arrow_font)
        p.setPen(QColor(mix(c["muted"], c["tone"], hv)))
        p.drawText(QRectF(rect.right() - 54 + 8 * hv, rect.top() + pad - 2, 34, 34), Qt.AlignmentFlag.AlignCenter, "→")
        p.end()


# --------------------------------------------------------------------------- step track + guide bar
class StepTrack(QWidget):
    """Three connected steps (Import → Analyze → Export) with an animated fill."""

    LABELS = ("Import", "Analyze", "Export")

    def __init__(self, parent=None):
        super().__init__(parent)
        self._paint_failed = False
        self.setFixedHeight(46)
        self.setMinimumWidth(236)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._step = 0
        self._progress = 0.0
        self._scale = 1.0
        self._colors = {"accent": "#FF8A24", "hover": "#FFC06B", "border": "#354258", "muted": "#AAB4C5",
                        "text": "#F7F8FC", "panel": "#151B28"}
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(480)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._anim.valueChanged.connect(self._on_anim)
        self._timer = QTimer(self)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self.update)

    def _stop_timer(self):
        self._timer.stop()

    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        if not self._paint_failed:
            self._timer.start()

    def hideEvent(self, event):  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    def set_theme(self, t: dict, scale: float = 1.0):
        self._colors = {"accent": t["accent"], "hover": t["accent_hover"], "border": t["border"],
                        "muted": t["muted"], "text": t["text"], "panel": t["panel"]}
        self._scale = scale
        self.update()

    def set_step(self, step: int):
        step = max(0, min(3, int(step)))
        if step == self._step and self._anim.state() != QAbstractAnimation.State.Running:
            return
        self._anim.stop()
        self._anim.setStartValue(self._progress)
        self._anim.setEndValue(float(step))
        self._step = step
        self._anim.start()

    def _on_anim(self, value):
        self._progress = float(value)
        self.update()

    @safe_paint
    def paintEvent(self, event):  # noqa: N802
        c = self._colors
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w = float(self.width())
        radius = 10.0
        left, right = radius + 18.0, w - radius - 18.0
        xs = [left + (right - left) * i / 2.0 for i in range(3)]
        cy = radius + 3.0
        p.setPen(QPen(alpha_color(c["border"], 0.9), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(QPointF(xs[0], cy), QPointF(xs[2], cy))
        fill_to = xs[0] + (xs[2] - xs[0]) * min(1.0, self._progress / 2.0)
        p.setPen(QPen(QColor(c["accent"]), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        if fill_to > xs[0]:
            p.drawLine(QPointF(xs[0], cy), QPointF(fill_to, cy))
        pulse = 0.5 + 0.5 * math.sin(time.monotonic() * 3.2)
        label_font = QFont(self.font())
        label_font.setPointSizeF(8.2 * self._scale)
        label_font.setBold(True)
        for i, x in enumerate(xs):
            done = self._step > i
            current = self._step == i
            if current:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(alpha_color(c["accent"], 0.10 + 0.20 * pulse))
                p.drawEllipse(QPointF(x, cy), radius + 2.0 + 3.0 * pulse, radius + 2.0 + 3.0 * pulse)
            p.setBrush(QColor(c["accent"]) if done else QColor(c["panel"]))
            p.setPen(QPen(QColor(c["accent"]) if (done or current) else QColor(c["border"]), 2.0))
            p.drawEllipse(QPointF(x, cy), radius, radius)
            if done:
                p.setPen(QPen(QColor("#FFFFFF" if luminance(c["accent"]) < 140 else "#10121A"), 2.0,
                              Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
                p.drawLine(QPointF(x - 4, cy), QPointF(x - 1, cy + 3))
                p.drawLine(QPointF(x - 1, cy + 3), QPointF(x + 4.5, cy - 3.5))
            else:
                p.setFont(label_font)
                p.setPen(QColor(c["hover"] if current else c["muted"]))
                p.drawText(QRectF(x - radius, cy - radius, radius * 2, radius * 2), Qt.AlignmentFlag.AlignCenter, str(i + 1))
            p.setFont(label_font)
            p.setPen(QColor(c["text"] if (done or current) else c["muted"]))
            p.drawText(QRectF(x - 34, cy + radius + 1, 68, 14), Qt.AlignmentFlag.AlignCenter, self.LABELS[i])
        p.end()


class GuideBar(QFrame):
    """Context banner that tells the user the single next thing to do."""

    dismissed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("guideBar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._cta = None
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 10, 12, 10)
        layout.setSpacing(16)
        self.track = StepTrack()
        layout.addWidget(self.track)
        copy = QVBoxLayout()
        copy.setSpacing(1)
        self.title = QLabel("")
        self.title.setObjectName("guideTitle")
        self.text = QLabel("")
        self.text.setObjectName("guideText")
        self.text.setWordWrap(True)
        copy.addWidget(self.title)
        copy.addWidget(self.text)
        layout.addLayout(copy, 1)
        self.button = QPushButton("")
        self.button.setObjectName("guideButton")
        self.button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.button.clicked.connect(self._on_cta)
        layout.addWidget(self.button)
        self.close_button = QPushButton("✕")
        self.close_button.setObjectName("guideClose")
        self.close_button.setToolTip("Hide this guide (Ctrl+K → “Show guide” brings it back)")
        self.close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_button.clicked.connect(self.dismissed.emit)
        layout.addWidget(self.close_button)

    def set_theme(self, t: dict, scale: float = 1.0):
        self.track.set_theme(t, scale)

    def _on_cta(self):
        if callable(self._cta):
            self._cta()

    def set_state(self, step: int, title: str, text: str, cta_text: str, cta_callback):
        self.track.set_step(step)
        if self.title.text() != title:
            self.title.setText(title)
        if self.text.text() != text:
            self.text.setText(text)
        if self.button.text() != cta_text:
            self.button.setText(cta_text)
        self._cta = cta_callback
        self.button.setVisible(bool(cta_text))


# --------------------------------------------------------------------------- toasts
class ToastManager(QObject):
    """Small slide-in notifications anchored to the bottom-right of the window."""

    GLYPHS = {"info": "●", "success": "✓", "warning": "!", "error": "✕"}

    def __init__(self, host: QWidget):
        super().__init__(host)
        self.host = host
        self._toasts: list[QFrame] = []
        self._anims: list = []
        self._theme = {"accent": "#FF8A24", "success": "#38D58A", "warning": "#F4C46B", "text": "#F7F8FC",
                       "panel2": "#202A3A"}
        host.installEventFilter(self)

    def set_theme(self, t: dict):
        self._theme = {"accent": t["accent"], "success": t.get("success", "#38D58A"),
                       "warning": t.get("warning", "#F4C46B"), "text": t["text"], "panel2": t["panel2"]}

    def eventFilter(self, watched, event):  # noqa: N802
        if watched is self.host and event.type() == QEvent.Type.Resize:
            self._relayout(animated=False)
        return False

    def show(self, text: str, kind: str = "info", msec: int = 3600):
        try:
            self._show(str(text), kind, msec)
        except Exception:  # pragma: no cover - notifications must never break a workflow
            LOG.exception("Toast failed")

    def _show(self, text: str, kind: str, msec: int):
        colors = {"info": self._theme["accent"], "success": self._theme["success"],
                  "warning": self._theme["warning"], "error": "#FF5C6C"}
        color = colors.get(kind, self._theme["accent"])
        frame = QFrame(self.host)
        frame.setObjectName("toast")
        frame.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        row = QHBoxLayout(frame)
        row.setContentsMargins(14, 10, 18, 10)
        row.setSpacing(11)
        glyph = QLabel(self.GLYPHS.get(kind, "●"))
        glyph.setStyleSheet(f"color: {color}; font-size: 13pt; font-weight: 800; background: transparent;")
        label = QLabel(short_name(text, 86))
        label.setStyleSheet(f"color: {self._theme['text']}; font-weight: 600; background: transparent;")
        row.addWidget(glyph)
        row.addWidget(label)
        frame.adjustSize()
        frame.setFixedSize(frame.sizeHint())
        effect = QGraphicsOpacityEffect(frame)
        effect.setOpacity(0.0)
        frame.setGraphicsEffect(effect)
        self._toasts.append(frame)
        x, y = self._target_pos(frame)
        frame.move(x, y + 26)
        frame.show()
        frame.raise_()
        slide = QPropertyAnimation(frame, b"pos", frame)
        slide.setDuration(300)
        slide.setStartValue(QPoint(x, y + 26))
        slide.setEndValue(QPoint(x, y))
        slide.setEasingCurve(QEasingCurve.Type.OutCubic)
        fade = QPropertyAnimation(effect, b"opacity", frame)
        fade.setDuration(260)
        fade.setStartValue(0.0)
        fade.setEndValue(1.0)
        slide.start()
        fade.start()
        frame._clipi_anims = (slide, fade)
        self._relayout(animated=True, skip=frame)
        QTimer.singleShot(max(1200, msec), lambda f=frame: self._dismiss(f))

    def _target_pos(self, frame: QFrame):
        margin = 24
        index = self._toasts.index(frame)
        y = self.host.height() - margin - frame.height()
        for other in self._toasts[index + 1:]:
            y -= other.height() + 10
        return self.host.width() - margin - frame.width(), y

    def _relayout(self, animated: bool, skip: QFrame | None = None):
        for frame in list(self._toasts):
            if frame is skip:
                continue
            try:
                x, y = self._target_pos(frame)
                if animated:
                    anim = QPropertyAnimation(frame, b"pos", frame)
                    anim.setDuration(220)
                    anim.setStartValue(frame.pos())
                    anim.setEndValue(QPoint(x, y))
                    anim.setEasingCurve(QEasingCurve.Type.OutCubic)
                    anim.start()
                    frame._clipi_move = anim
                else:
                    frame.move(x, y)
            except RuntimeError:
                continue

    def _dismiss(self, frame: QFrame):
        try:
            if frame not in self._toasts:
                return
            effect = frame.graphicsEffect()
            fade = QPropertyAnimation(effect, b"opacity", frame)
            fade.setDuration(220)
            fade.setStartValue(1.0)
            fade.setEndValue(0.0)

            def finish(f=frame):
                try:
                    if f in self._toasts:
                        self._toasts.remove(f)
                    f.hide()
                    f.deleteLater()
                    self._relayout(animated=True)
                except RuntimeError:
                    pass

            fade.finished.connect(finish)
            fade.start()
            frame._clipi_fade_out = fade
        except RuntimeError:
            pass


# --------------------------------------------------------------------------- command palette
class CommandPalette(QDialog):
    """Ctrl+K quick actions: type a few letters, press Enter."""

    def __init__(self, parent: QWidget, commands: list[tuple[str, str, object]]):
        super().__init__(parent, Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("commandPalette")
        self.setModal(True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAutoFillBackground(True)
        self.setFixedWidth(580)
        self._commands = list(commands)
        self._visible: list[int] = []
        self._done = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 12)
        layout.setSpacing(10)
        self.input = QLineEdit()
        self.input.setObjectName("paletteInput")
        self.input.setPlaceholderText("Type a tool or action…   e.g. “export”, “caption”, “theme”")
        self.input.textChanged.connect(self._filter)
        self.input.installEventFilter(self)
        layout.addWidget(self.input)
        self.list = QListWidget()
        self.list.setObjectName("paletteList")
        self.list.setMinimumHeight(320)
        self.list.setWordWrap(True)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.itemActivated.connect(lambda _item: self._run_current())
        self.list.itemClicked.connect(lambda _item: self._run_current())
        layout.addWidget(self.list, 1)
        hint = QLabel("↑ ↓ move   ·   Enter open   ·   Esc close")
        hint.setObjectName("paletteHint")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(hint)
        self._filter("")

    def _filter(self, text: str):
        tokens = [token for token in text.lower().split() if token]
        self.list.clear()
        self._visible = []
        for index, (title, hint, _callback) in enumerate(self._commands):
            haystack = f"{title} {hint}".lower()
            if all(token in haystack for token in tokens):
                item = QListWidgetItem(f"{title}      {hint}" if hint else title)
                item.setData(Qt.ItemDataRole.UserRole, index)
                self.list.addItem(item)
                self._visible.append(index)
        if self.list.count():
            self.list.setCurrentRow(0)

    def eventFilter(self, watched, event):  # noqa: N802
        if watched is self.input and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            if key in (Qt.Key.Key_Down, Qt.Key.Key_Up) and self.list.count():
                step = 1 if key == Qt.Key.Key_Down else -1
                self.list.setCurrentRow(max(0, min(self.list.count() - 1, self.list.currentRow() + step)))
                return True
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._run_current()
                return True
        return super().eventFilter(watched, event)

    def _run_current(self):
        item = self.list.currentItem()
        if item is None or self._done:
            return
        self._done = True
        index = item.data(Qt.ItemDataRole.UserRole)
        callback = self._commands[index][2]
        self.accept()
        if callable(callback):
            QTimer.singleShot(0, callback)

    def open_centered(self):
        parent = self.parentWidget()
        if parent is not None:
            geo = parent.geometry()
            self.move(geo.x() + (geo.width() - self.width()) // 2, geo.y() + int(geo.height() * 0.14))
        self.show()
        self.input.setFocus()


# --------------------------------------------------------------------------- home page
class HomePage(QScrollArea):
    """Simplified landing page: one clear start action, three paths, tidy tools."""

    def __init__(self, win, parent=None):
        super().__init__(parent)
        self.win = win
        self._assets = Path(win_assets_dir(win))
        self._revealed = False
        self._primary_cb = None
        self._secondary_cb = None
        self.setObjectName("homeScroll")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        page = QWidget()
        page.setObjectName("homePage")
        root = QVBoxLayout(page)
        root.setContentsMargins(4, 4, 10, 16)
        root.setSpacing(18)

        # ── hero ──
        self.hero = AuroraHero(self._assets / "clipi_logo_reference.png", self._assets / "clipi_logo_sparks_reveal.gif")
        self.hero.setMinimumHeight(224)
        hero_layout = QVBoxLayout(self.hero)
        hero_layout.setContentsMargins(32, 24, 230, 24)
        hero_layout.setSpacing(6)
        chip_row = QHBoxLayout()
        self.chip = QLabel("●  Runs 100% on your PC · private")
        self.chip.setObjectName("homeChip")
        chip_row.addWidget(self.chip)
        chip_row.addStretch(1)
        hero_layout.addLayout(chip_row)
        self.greeting_label = QLabel(greeting_for_now())
        self.greeting_label.setObjectName("homeGreeting")
        hero_layout.addWidget(self.greeting_label)
        self.headline = QLabel("Turn any video into ready-to-post Reels")
        self.headline.setObjectName("homeHeadline")
        self.headline.setWordWrap(True)
        hero_layout.addWidget(self.headline)
        self.sub = QLabel("Drop a video, let Clipi find the best moments, then export. Nothing leaves your computer.")
        self.sub.setObjectName("homeSub")
        self.sub.setWordWrap(True)
        hero_layout.addWidget(self.sub)
        hero_layout.addStretch(1)
        actions = QHBoxLayout()
        actions.setSpacing(10)
        self.primary_button = QPushButton("＋  Import Video")
        self.primary_button.setObjectName("primaryButton")
        self.primary_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.primary_button.clicked.connect(self._run_primary)
        self.secondary_button = QPushButton("↗  From Link")
        self.secondary_button.setObjectName("ghostButton")
        self.secondary_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.secondary_button.clicked.connect(self._run_secondary)
        actions.addWidget(self.primary_button)
        actions.addWidget(self.secondary_button)
        actions.addStretch(1)
        hero_layout.addLayout(actions)
        root.addWidget(self.hero)

        # ── start row: drop zone + session + system ──
        start = QHBoxLayout()
        start.setSpacing(16)
        self.drop_zone = DropZone()
        self.drop_zone.fileDropped.connect(lambda path: win.load_video(path, navigate_to_analysis=True))
        self.drop_zone.browseRequested.connect(win.import_video)
        start.addWidget(self.drop_zone, 5)

        side = QVBoxLayout()
        side.setSpacing(14)
        self.session_card = self._card("YOUR SESSION")
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(8)
        self.video_value = self._value_label("No video imported")
        self.scene_value = self._value_label("Not analyzed")
        self.project_value = self._value_label("Not saved")
        self.export_value = self._value_label("No clips exported yet")
        for row, (name, widget) in enumerate((("Video", self.video_value), ("Analysis", self.scene_value),
                                              ("Project", self.project_value), ("Exports", self.export_value))):
            key = QLabel(name)
            key.setObjectName("homeKey")
            grid.addWidget(key, row, 0)
            grid.addWidget(widget, row, 1)
        grid.setColumnStretch(1, 1)
        self.session_card.layout().addLayout(grid)
        session_buttons = QHBoxLayout()
        session_buttons.setSpacing(8)
        open_button = QPushButton("Open Project")
        open_button.clicked.connect(win.open_project)
        save_button = QPushButton("Save Project")
        save_button.clicked.connect(win.save_project)
        session_buttons.addWidget(open_button)
        session_buttons.addWidget(save_button)
        self.session_card.layout().addLayout(session_buttons)
        side.addWidget(self.session_card)

        self.system_card = self._card("SYSTEM")
        self.engine_rows: list[tuple[QLabel, QLabel, QLabel]] = []
        for name in ("Local analysis", "FFmpeg", "Enhancement filters"):
            row = QHBoxLayout()
            row.setSpacing(8)
            dot = QLabel("●")
            dot.setObjectName("homeDot")
            label = QLabel(name)
            label.setObjectName("homeKey")
            state = QLabel("Checking…")
            state.setObjectName("homeValue")
            row.addWidget(dot)
            row.addWidget(label, 1)
            row.addWidget(state)
            self.system_card.layout().addLayout(row)
            self.engine_rows.append((dot, label, state))
        self.storage_value = QLabel("Storage: checking…")
        self.storage_value.setObjectName("homeMuted")
        self.gpu_value = QLabel("")
        self.gpu_value.setObjectName("homeMuted")
        self.system_card.layout().addWidget(self.storage_value)
        self.system_card.layout().addWidget(self.gpu_value)
        # These two are written by the environment checker; they are kept for compatibility but not shown.
        self.ffmpeg_value = QLabel("")
        self.ai_engine_value = QLabel("")
        for hidden in (self.ffmpeg_value, self.ai_engine_value):
            hidden.setParent(self.system_card)
            hidden.hide()
        side.addWidget(self.system_card)
        start.addLayout(side, 3)
        root.addLayout(start)

        # ── three main paths ──
        root.addLayout(self._section("What would you like to do?", "Pick a path — you can switch any time."))
        paths = QHBoxLayout()
        paths.setSpacing(16)
        self.cards: list[ActionCard] = []
        for icon, title, text, tone, page_index in (
            ("ai.png", "Auto-make Reels", "AI finds the best moments in your video and exports short reels.", "accent", 1),
            ("manual.png", "Edit manually", "Trim, split and fine-tune on a frame-accurate timeline.", "secondary", 2),
            ("text.svg", "Captions & text", "Animated subtitles from speech, plus titles and effects.", "success", 5),
        ):
            card = ActionCard(self._assets / "icons" / icon, title, text, tone)
            card.clicked.connect(lambda i=page_index: win.navigate(i))
            paths.addWidget(card, 1)
            self.cards.append(card)
        root.addLayout(paths)

        # ── more tools ──
        root.addLayout(self._section("More tools", "Everything else, one click away."))
        tools = QGridLayout()
        tools.setHorizontalSpacing(12)
        tools.setVerticalSpacing(12)
        entries = (
            ("watermark.svg", "Watermark Remover", win.open_standalone_watermark_page),
            ("batch.png", "Batch Clips", lambda: win.navigate(3)),
            ("animation.svg", "Animation Studio", lambda: win.navigate(4)),
            ("enhancement.svg", "Enhancement Studio", lambda: win.navigate(11)),
            ("audio_converter.svg", "Video to Audio", lambda: win.navigate(13)),
            ("reframe.svg", "Smart Crop / Reframe", lambda: win.navigate(12)),
            ("export.png", "Export Center", lambda: win.navigate(6)),
            ("settings.png", "Settings & Themes", lambda: win.navigate(7)),
        )
        for index, (icon, label, callback) in enumerate(entries):
            chip = QPushButton(label)
            chip.setObjectName("toolChip")
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            icon_path = self._assets / "icons" / icon
            if icon_path.is_file():
                chip.setIcon(QIcon(str(icon_path)))
                chip.setIconSize(QSize(22, 22))
            chip.clicked.connect(lambda _checked=False, cb=callback: cb())
            tools.addWidget(chip, index // 4, index % 4)
        for column in range(4):
            tools.setColumnStretch(column, 1)
        root.addLayout(tools)
        root.addStretch(1)
        self.setWidget(page)

        # Names the window's status code already writes to.
        for attr, widget in (
            ("dashboard_video_value", self.video_value), ("dashboard_scene_value", self.scene_value),
            ("dashboard_project_value", self.project_value), ("dashboard_export_value", self.export_value),
            ("dashboard_storage_value", self.storage_value), ("dashboard_gpu_value", self.gpu_value),
            ("dashboard_ffmpeg_value", self.ffmpeg_value), ("dashboard_ai_engine_value", self.ai_engine_value),
        ):
            setattr(win, attr, widget)
        win.dashboard_engine_rows = self.engine_rows
        self._reveal_targets = [self.session_card, self.system_card] + self.cards
        self.apply_state(False, "")

    # ----- builders
    def _card(self, title: str) -> QFrame:
        frame = QFrame()
        frame.setObjectName("homeCard")
        frame.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)
        heading = QLabel(title)
        heading.setObjectName("homeCardTitle")
        layout.addWidget(heading)
        return frame

    @staticmethod
    def _value_label(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("homeValue")
        label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        label.setMinimumWidth(40)
        return label

    @staticmethod
    def _section(title: str, hint: str) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(12)
        heading = QLabel(title)
        heading.setObjectName("homeSection")
        sub = QLabel(hint)
        sub.setObjectName("homeSectionHint")
        row.addWidget(heading)
        row.addWidget(sub)
        row.addStretch(1)
        return row

    # ----- state
    def _run_primary(self):
        if callable(self._primary_cb):
            self._primary_cb()

    def _run_secondary(self):
        if callable(self._secondary_cb):
            self._secondary_cb()

    def apply_state(self, has_video: bool, name: str):
        if has_video:
            self.greeting_label.setText("WELCOME BACK")
            self.headline.setText(short_name(name, 46) or "Your video is ready")
            self.sub.setText("Your video is loaded. Continue with AI Auto Edit, or fine-tune it by hand.")
            self.primary_button.setText("✦  Continue with AI")
            self.secondary_button.setText("✂  Edit manually")
            self._primary_cb = lambda: self.win.navigate(1)
            self._secondary_cb = lambda: self.win.navigate(2)
        else:
            self.greeting_label.setText(greeting_for_now())
            self.headline.setText("Turn any video into ready-to-post Reels")
            self.sub.setText("Drop a video, let Clipi find the best moments, then export. Nothing leaves your computer.")
            self.primary_button.setText("＋  Import Video")
            self.secondary_button.setText("↗  From Link")
            self._primary_cb = self.win.import_video
            self._secondary_cb = self.win.import_video_from_link

    def set_theme(self, t: dict, scale: float = 1.0):
        self.hero.set_theme(t)
        self.drop_zone.set_theme(t, scale)
        for card in self.cards:
            card.set_theme(t, scale)

    # ----- first-show reveal
    def showEvent(self, event):  # noqa: N802
        super().showEvent(event)
        if not self._revealed:
            self._revealed = True
            QTimer.singleShot(40, self._reveal)

    def _reveal(self):
        try:
            self._reveal_anims = []
            for i, widget in enumerate(self._reveal_targets):
                effect = QGraphicsOpacityEffect(widget)
                effect.setOpacity(0.0)
                widget.setGraphicsEffect(effect)
                anim = QPropertyAnimation(effect, b"opacity", self)
                anim.setDuration(420)
                anim.setStartValue(0.0)
                anim.setEndValue(1.0)
                anim.setEasingCurve(QEasingCurve.Type.OutCubic)
                anim.finished.connect(lambda w=widget: self._clear_effect(w))
                self._reveal_anims.append(anim)
                QTimer.singleShot(80 * i, anim.start)
        except Exception:  # pragma: no cover - cosmetic only
            LOG.exception("Home reveal animation failed")
            for widget in self._reveal_targets:
                try:
                    widget.setGraphicsEffect(None)
                except RuntimeError:
                    pass

    @staticmethod
    def _clear_effect(widget: QWidget):
        try:
            widget.setGraphicsEffect(None)
        except RuntimeError:
            pass


def win_assets_dir(win) -> str:
    """Assets folder of the running app (the window module owns ``app_dir``)."""
    getter = getattr(win, "assets_dir", None)
    return str(getter() if callable(getter) else Path(__file__).resolve().parents[2] / "assets")
