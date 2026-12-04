"""Premium animation and text studio widgets for Clipi.

These widgets are deliberately UI-only: project state and media rendering remain
owned by the main window/export pipeline so existing workflows stay intact.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal, QPropertyAnimation, QEasingCurve, QParallelAnimationGroup, QRect
from PySide6.QtWidgets import (
    QWidget, QFrame, QLabel, QPushButton, QVBoxLayout, QHBoxLayout,
    QGridLayout, QComboBox, QSlider, QSpinBox, QTextEdit, QDoubleSpinBox,
    QTableWidget, QTableWidgetItem, QHeaderView, QSizePolicy, QButtonGroup,
    QLineEdit, QColorDialog, QScrollArea, QLayout,
)
from PySide6.QtWidgets import QGraphicsOpacityEffect


ANIMATION_PRESETS = [
    {"name": "Fade In", "effect": "fade_in", "category": "In", "description": "A clean, cinematic entrance."},
    {"name": "Zoom In", "effect": "zoom_in", "category": "In", "description": "Scale up into the frame."},
    {"name": "Slide Up", "effect": "slide_up", "category": "In", "description": "Rise smoothly from below."},
    {"name": "Bounce In", "effect": "bounce_in", "category": "In", "description": "A playful, elastic entrance."},
    {"name": "Pop In", "effect": "pop_in", "category": "In", "description": "A quick attention-grabbing pop."},
    {"name": "Typewriter", "effect": "typewriter", "category": "In", "description": "Reveal text character by character."},
    {"name": "Fade Out", "effect": "fade_out", "category": "Out", "description": "Fade away smoothly."},
    {"name": "Zoom Out", "effect": "zoom_out", "category": "Out", "description": "Shrink away from the frame."},
    {"name": "Slide Down", "effect": "slide_down", "category": "Out", "description": "Move down and disappear."},
    {"name": "Neon Pulse", "effect": "neon_pulse", "category": "Loop", "description": "A soft neon glow pulse."},
    {"name": "Float", "effect": "float", "category": "Loop", "description": "A gentle floating motion."},
    {"name": "Shake", "effect": "shake", "category": "Loop", "description": "A short energetic shake."},
]


class AnimationStudioWidget(QWidget):
    """Preset browser with animated preview and apply/save actions."""

    applyAnimation = Signal(dict)
    setDefaultAnimation = Signal(dict)
    saveCustomPreset = Signal(dict)

    def __init__(self, custom_presets: list[dict] | None = None, parent=None):
        super().__init__(parent)
        self.presets = [dict(item) for item in ANIMATION_PRESETS]
        for item in custom_presets or []:
            if isinstance(item, dict) and item.get("name") and item.get("effect"):
                self.presets.append(dict(item))
        self.selected_preset = dict(self.presets[0])
        self._preview_animation: QParallelAnimationGroup | None = None
        self._category = "All"
        self._buttons: list[tuple[QPushButton, dict]] = []
        self._build()
        self._select_preset(self.selected_preset)

    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(2, 2, 2, 2)
        root.setSpacing(14)

        intro = QFrame()
        intro.setObjectName("studioHero")
        hero = QHBoxLayout(intro)
        hero.setContentsMargins(22, 18, 22, 18)
        hero_left = QVBoxLayout()
        title = QLabel("Animation Studio")
        title.setObjectName("studioHeroTitle")
        subtitle = QLabel("Create expressive motion with one click. Preview, customize and save reusable presets.")
        subtitle.setObjectName("muted")
        subtitle.setWordWrap(True)
        hero_left.addWidget(title)
        hero_left.addWidget(subtitle)
        hero.addLayout(hero_left, 1)
        hero_badge = QLabel("✦  MOTION PLAYGROUND")
        hero_badge.setObjectName("studioBadge")
        hero.addWidget(hero_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        root.addWidget(intro)

        content = QHBoxLayout()
        content.setSpacing(14)
        library = QFrame()
        library.setObjectName("card")
        library_layout = QVBoxLayout(library)
        library_layout.setContentsMargins(18, 16, 18, 16)
        library_layout.setSpacing(12)
        library_title = QLabel("ANIMATION LIBRARY")
        library_title.setObjectName("cardTitle")
        library_layout.addWidget(library_title)

        category_row = QHBoxLayout()
        self.category_group = QButtonGroup(self)
        self.category_group.setExclusive(True)
        for category in ("All", "In", "Out", "Loop"):
            button = QPushButton(category)
            button.setCheckable(True)
            button.setObjectName("choiceButton")
            button.setMinimumHeight(38)
            button.setChecked(category == "All")
            self.category_group.addButton(button)
            button.clicked.connect(lambda checked=False, value=category: self._filter(value))
            category_row.addWidget(button)
        library_layout.addLayout(category_row)

        self.preset_grid = QGridLayout()
        self.preset_grid.setSpacing(9)
        library_layout.addLayout(self.preset_grid)
        library_layout.addStretch(1)
        content.addWidget(library, 3)

        inspector = QFrame()
        inspector.setObjectName("card")
        inspector_layout = QVBoxLayout(inspector)
        inspector_layout.setContentsMargins(18, 16, 18, 16)
        inspector_layout.setSpacing(10)
        preview_title = QLabel("LIVE PREVIEW")
        preview_title.setObjectName("cardTitle")
        inspector_layout.addWidget(preview_title)
        self.preview_frame = QFrame()
        self.preview_frame.setObjectName("animationPreview")
        preview_layout = QVBoxLayout(self.preview_frame)
        preview_layout.setContentsMargins(12, 12, 12, 12)
        self.preview_label = QLabel("Clipi Motion")
        self.preview_label.setObjectName("animationPreviewText")
        self.preview_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview_label.setMinimumHeight(128)
        self.preview_label.setWordWrap(True)
        self.preview_effect = QGraphicsOpacityEffect(self.preview_label)
        self.preview_label.setGraphicsEffect(self.preview_effect)
        preview_layout.addWidget(self.preview_label, 1)
        inspector_layout.addWidget(self.preview_frame)

        self.preset_name_label = QLabel("Fade In")
        self.preset_name_label.setObjectName("studioPresetTitle")
        inspector_layout.addWidget(self.preset_name_label)
        self.preset_description = QLabel("A clean, cinematic entrance.")
        self.preset_description.setObjectName("muted")
        self.preset_description.setWordWrap(True)
        inspector_layout.addWidget(self.preset_description)

        duration_row = QHBoxLayout()
        duration_row.addWidget(QLabel("Duration"))
        self.duration_spin = QSpinBox()
        self.duration_spin.setRange(100, 3000)
        self.duration_spin.setSingleStep(100)
        self.duration_spin.setValue(450)
        self.duration_spin.setSuffix(" ms")
        duration_row.addWidget(self.duration_spin)
        inspector_layout.addLayout(duration_row)

        intensity_row = QHBoxLayout()
        intensity_row.addWidget(QLabel("Intensity"))
        self.intensity_slider = QSlider(Qt.Orientation.Horizontal)
        self.intensity_slider.setRange(20, 150)
        self.intensity_slider.setValue(100)
        intensity_row.addWidget(self.intensity_slider, 1)
        self.intensity_value = QLabel("100%")
        intensity_row.addWidget(self.intensity_value)
        self.intensity_slider.valueChanged.connect(lambda value: self.intensity_value.setText(f"{value}%"))
        inspector_layout.addLayout(intensity_row)

        preview_btn = QPushButton("▶  Preview Animation")
        preview_btn.clicked.connect(self.preview_selected)
        inspector_layout.addWidget(preview_btn)
        apply_btn = QPushButton("✦  Apply to Selected Text")
        apply_btn.setObjectName("primaryButton")
        apply_btn.clicked.connect(lambda: self.applyAnimation.emit(self.current_preset()))
        inspector_layout.addWidget(apply_btn)
        default_btn = QPushButton("✓  Set as Default Text Animation")
        default_btn.clicked.connect(lambda: self.setDefaultAnimation.emit(self.current_preset()))
        inspector_layout.addWidget(default_btn)
        self.custom_name_input = QLineEdit()
        self.custom_name_input.setPlaceholderText("Name this custom preset (optional)")
        inspector_layout.addWidget(self.custom_name_input)
        save_btn = QPushButton("＋  Save as Custom Preset")
        save_btn.clicked.connect(self._save_custom_preset)
        inspector_layout.addWidget(save_btn)
        inspector_layout.addStretch(1)
        content.addWidget(inspector, 2)
        root.addLayout(content, 1)
        self._render_presets()

    def _filter(self, category: str):
        self._category = category
        self._render_presets()

    def _render_presets(self):
        while self.preset_grid.count():
            item = self.preset_grid.takeAt(0)
            widget = item.widget()
            if widget:
                widget.deleteLater()
        self._buttons.clear()
        filtered = [p for p in self.presets if self._category == "All" or p.get("category") == self._category]
        for index, preset in enumerate(filtered):
            button = QPushButton(f"✧\n{preset['name']}\n{preset.get('category', 'Custom')}")
            button.setObjectName("studioPreset")
            button.setCheckable(True)
            button.setMinimumHeight(88)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            button.clicked.connect(lambda checked=False, item=dict(preset): self._select_preset(item))
            self.preset_grid.addWidget(button, index // 3, index % 3)
            self._buttons.append((button, preset))
        self._sync_selected_button()

    def _sync_selected_button(self):
        for button, preset in self._buttons:
            button.setChecked(preset.get("effect") == self.selected_preset.get("effect"))

    def _select_preset(self, preset: dict):
        self.selected_preset = dict(preset)
        self.preset_name_label.setText(str(preset.get("name", "Animation")))
        self.preset_description.setText(str(preset.get("description", "Custom motion preset.")))
        self._sync_selected_button()
        self.preview_selected()

    def current_preset(self) -> dict:
        result = dict(self.selected_preset)
        result["duration_ms"] = int(self.duration_spin.value())
        result["intensity"] = int(self.intensity_slider.value()) / 100.0
        return result

    def preview_selected(self):
        if self._preview_animation:
            self._preview_animation.stop()
        base = self.preview_label.geometry()
        if base.width() <= 0 or base.height() <= 0:
            base = QRect(0, 0, max(240, self.preview_frame.width() - 24), 128)
        center = base.center()
        small = QRect(
            center.x() - int(base.width() * 0.34),
            center.y() - int(base.height() * 0.34),
            int(base.width() * 0.68),
            int(base.height() * 0.68),
        )
        larger = QRect(
            center.x() - int(base.width() * 0.56),
            center.y() - int(base.height() * 0.56),
            int(base.width() * 1.12),
            int(base.height() * 1.12),
        )
        effect = self.selected_preset.get("effect", "fade_in")
        duration = int(self.duration_spin.value())
        self.preview_label.setGeometry(base)
        self.preview_effect.setOpacity(1.0)
        group = QParallelAnimationGroup(self)

        opacity = QPropertyAnimation(self.preview_effect, b"opacity", group)
        opacity.setDuration(duration)
        opacity.setEasingCurve(QEasingCurve.Type.OutCubic)
        if effect in ("fade_in", "zoom_in", "pop_in", "slide_up", "bounce_in", "typewriter"):
            opacity.setStartValue(0.08)
            opacity.setEndValue(1.0)
        elif effect == "fade_out":
            opacity.setStartValue(1.0)
            opacity.setEndValue(0.08)
        elif effect == "neon_pulse":
            opacity.setStartValue(0.35)
            opacity.setKeyValueAt(0.5, 1.0)
            opacity.setEndValue(0.45)
            opacity.setLoopCount(2)
        else:
            opacity.setStartValue(0.82)
            opacity.setEndValue(1.0)
        group.addAnimation(opacity)

        if effect in ("zoom_in", "pop_in", "bounce_in", "zoom_out", "slide_up", "slide_down", "float", "shake"):
            geometry = QPropertyAnimation(self.preview_label, b"geometry", group)
            geometry.setDuration(duration)
            geometry.setEasingCurve(QEasingCurve.Type.OutBack if effect in ("pop_in", "bounce_in") else QEasingCurve.Type.OutCubic)
            if effect == "zoom_in":
                geometry.setStartValue(small)
                geometry.setEndValue(base)
            elif effect == "pop_in":
                geometry.setStartValue(QRect(center.x(), center.y(), 1, 1))
                geometry.setEndValue(base)
            elif effect == "bounce_in":
                geometry.setStartValue(small)
                geometry.setKeyValueAt(0.72, larger)
                geometry.setEndValue(base)
            elif effect == "zoom_out":
                geometry.setStartValue(base)
                geometry.setEndValue(small)
            elif effect == "slide_up":
                geometry.setStartValue(base.translated(0, 26))
                geometry.setEndValue(base)
            elif effect == "slide_down":
                geometry.setStartValue(base)
                geometry.setEndValue(base.translated(0, 26))
            elif effect == "float":
                geometry.setStartValue(base.translated(0, -9))
                geometry.setKeyValueAt(0.5, base.translated(0, 9))
                geometry.setEndValue(base.translated(0, -9))
                geometry.setLoopCount(2)
            elif effect == "shake":
                geometry.setStartValue(base.translated(-8, 0))
                geometry.setKeyValueAt(0.25, base.translated(8, 0))
                geometry.setKeyValueAt(0.5, base.translated(-6, 0))
                geometry.setKeyValueAt(0.75, base.translated(5, 0))
                geometry.setEndValue(base)
            group.addAnimation(geometry)

        self._preview_animation = group
        group.start()

    def _save_custom_preset(self):
        preset = self.current_preset()
        custom_name = self.custom_name_input.text().strip()
        if custom_name:
            preset["name"] = custom_name
            preset["category"] = "Custom"
            preset["description"] = "A locally saved custom motion preset."
        self.saveCustomPreset.emit(preset)

    def add_custom_preset(self, preset: dict):
        if not preset.get("name") or not preset.get("effect"):
            return
        self.presets.append(dict(preset))
        self._category = "All"
        self._render_presets()
        self._select_preset(preset)


class CaptionStyleCard(QFrame):
    """Clickable visual sample for a built-in caption look."""

    clicked = Signal(str)

    def __init__(self, name: str, description: str, sample_html: str, parent=None):
        super().__init__(parent)
        self.style_name = name
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(140)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setObjectName("captionStyleCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(9, 8, 9, 8)
        layout.setSpacing(5)
        preview = QLabel(sample_html)
        preview.setTextFormat(Qt.TextFormat.RichText)
        preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        preview.setWordWrap(True)
        preview.setMinimumHeight(72)
        preview.setStyleSheet("background:#211D2D;border-radius:7px;padding:5px;")
        layout.addWidget(preview, 1)
        title = QLabel(name)
        title.setStyleSheet("font-weight:700;color:#F8F5FF;")
        layout.addWidget(title)
        detail = QLabel(description)
        detail.setObjectName("muted")
        detail.setWordWrap(True)
        layout.addWidget(detail)
        self.set_selected(False)

    def set_selected(self, selected: bool):
        border = "#A879FF" if selected else "#40384F"
        background = "#211A31" if selected else "#171521"
        self.setStyleSheet(
            f"QFrame#captionStyleCard{{background:{background};border:2px solid {border};border-radius:10px;}}"
        )

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.style_name)
        super().mousePressEvent(event)



class TextStudioWidget(QWidget):
    """Manual title editor and transcript-to-caption controls."""

    addTextRequested = Signal(dict)
    updateTextRequested = Signal(int, dict)
    deleteTextRequested = Signal(int)
    generateFromVoiceRequested = Signal()
    openAnimationStudioRequested = Signal()
    captionStyleSelected = Signal(str)
    spokenLanguageChanged = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._items: list[dict] = []
        self._build()

    def _build(self):
        # Text Studio contains a dense editor and an eight-card gallery.  It must
        # scroll as a single page instead of allowing Qt to compress child
        # layouts until controls overlap on shorter Windows displays.
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        scroll = QScrollArea(self)
        scroll.setObjectName("textStudioScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        content = QWidget()
        content.setObjectName("textStudioContent")
        content.setMinimumWidth(900)
        root = QVBoxLayout(content)
        root.setContentsMargins(2, 2, 12, 12)
        root.setSpacing(14)
        root.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        outer.addWidget(scroll, 1)
        scroll.setWidget(content)

        hero = QFrame()
        hero.setObjectName("studioHero")
        hero_layout = QVBoxLayout(hero)
        hero_layout.setContentsMargins(22, 18, 22, 18)
        title = QLabel("Text & Caption Studio")
        title.setObjectName("studioHeroTitle")
        subtitle = QLabel("Create titles manually or generate timed captions from locally analyzed speech.")
        subtitle.setObjectName("muted")
        subtitle.setWordWrap(True)
        hero_layout.addWidget(title)
        hero_layout.addWidget(subtitle)
        root.addWidget(hero)

        gallery = QFrame()
        gallery.setObjectName("card")
        gallery_layout = QVBoxLayout(gallery)
        gallery_layout.setContentsMargins(16, 13, 16, 13)
        gallery_layout.setSpacing(9)
        gallery_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        gallery_heading = QLabel("CAPTION STYLE GALLERY")
        gallery_heading.setObjectName("cardTitle")
        gallery_layout.addWidget(gallery_heading)
        gallery_note = QLabel("Choose a look by its live sample. The selected style is used for voice-generated captions and exported video.")
        gallery_note.setObjectName("muted")
        gallery_note.setWordWrap(True)
        gallery_layout.addWidget(gallery_note)
        language_row = QHBoxLayout()
        language_row.addWidget(QLabel("Spoken language"))
        self.spoken_language_combo = QComboBox()
        for label, code in (("Auto Detect", "auto"), ("English", "en"), ("Bengali", "bn"), ("Hindi", "hi"), ("Arabic", "ar"), ("Spanish", "es"), ("French", "fr"), ("German", "de")):
            self.spoken_language_combo.addItem(label, code)
        self.spoken_language_combo.currentIndexChanged.connect(lambda _index: self.spokenLanguageChanged.emit(str(self.spoken_language_combo.currentData() or "auto")))
        self.spoken_language_combo.setMaximumWidth(190)
        language_row.addWidget(self.spoken_language_combo)
        language_row.addStretch(1)
        gallery_layout.addLayout(language_row)
        self.caption_style_grid = QGridLayout()
        self.caption_style_grid.setSpacing(10)
        self.caption_style_grid.setContentsMargins(0, 2, 0, 2)
        # Keep both gallery rows tall enough for the sample, name and details.
        self.caption_style_grid.setRowMinimumHeight(0, 140)
        self.caption_style_grid.setRowMinimumHeight(1, 140)
        gallery_layout.addLayout(self.caption_style_grid)
        gallery.setMinimumHeight(450)
        self.caption_style_cards: list[CaptionStyleCard] = []
        caption_styles = [
            ("Karaoke", "Yellow word highlight", '<span style="font-family:Arial;font-size:22px;font-weight:900;color:#FFFFFF;">FOX </span><span style="font-family:Arial;font-size:22px;font-weight:900;color:#FFD42A;">JUMPS</span><span style="font-family:Arial;font-size:22px;font-weight:900;color:#FFFFFF;"> OVER</span>'),
            ("Deep Diver", "Serif · minimal", '<span style="font-family:Georgia;font-size:22px;font-style:italic;color:#F7F4FF;">Fox jumps over</span>'),
            ("Beastly", "Impact · red highlight", '<span style="font-family:Impact,Arial;font-size:22px;font-weight:900;color:#FFFFFF;">FOX </span><span style="font-family:Impact,Arial;font-size:22px;font-weight:900;color:#FF493F;">JUMPS</span><span style="font-family:Impact,Arial;font-size:22px;font-weight:900;color:#FFFFFF;"> OVER</span>'),
            ("Pod P", "Pink · soft", '<span style="font-family:Arial;font-size:22px;font-weight:900;color:#FFFFFF;">fox </span><span style="font-family:Arial;font-size:22px;font-weight:900;color:#F39AD9;">jumps</span><span style="font-family:Arial;font-size:22px;font-weight:900;color:#FFFFFF;"> over</span>'),
            ("Purple Pop", "Purple word highlight", '<span style="font-family:Arial;font-size:22px;font-weight:900;color:#FFFFFF;">FOX </span><span style="font-family:Arial;font-size:22px;font-weight:900;color:#B78BFF;">JUMPS</span><span style="font-family:Arial;font-size:22px;font-weight:900;color:#FFFFFF;"> OVER</span>'),
            ("Mint Impact", "Bold · mint highlight", '<span style="font-family:Arial;font-size:22px;font-weight:900;color:#FFFFFF;">Fox </span><span style="font-family:Arial;font-size:22px;font-weight:900;color:#35D7B0;">Jumps</span><span style="font-family:Arial;font-size:22px;font-weight:900;color:#FFFFFF;"> Over</span>'),
            ("Neon Glow", "Cyan · neon edge", '<span style="font-family:Arial;font-size:22px;font-weight:900;color:#65F5FF;">FOX JUMPS OVER</span>'),
            ("Clean Minimal", "Simple · readable", '<span style="font-family:Arial;font-size:22px;font-weight:600;color:#FFFFFF;">Fox jumps over</span>'),
        ]
        for index, (name, description, sample) in enumerate(caption_styles):
            card = CaptionStyleCard(name, description, sample)
            card.clicked.connect(self._select_caption_style)
            self.caption_style_grid.addWidget(card, index // 4, index % 4)
            self.caption_style_cards.append(card)
        root.addWidget(gallery)

        columns = QHBoxLayout()
        columns.setSpacing(14)
        editor = QFrame()
        editor.setObjectName("card")
        edit_layout = QVBoxLayout(editor)
        edit_layout.setContentsMargins(18, 16, 18, 16)
        edit_layout.setSpacing(9)
        edit_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        heading = QLabel("TEXT EDITOR")
        heading.setObjectName("cardTitle")
        edit_layout.addWidget(heading)
        self.text_input = QTextEdit()
        self.text_input.setPlaceholderText("Type your title, subtitle or call-to-action...")
        self.text_input.setMinimumHeight(132)
        edit_layout.addWidget(self.text_input)

        timing = QGridLayout()
        timing.setHorizontalSpacing(9)
        timing.setVerticalSpacing(8)
        timing.addWidget(QLabel("Start (seconds)"), 0, 0)
        self.start_spin = QDoubleSpinBox()
        self.start_spin.setRange(0, 86400)
        self.start_spin.setDecimals(2)
        self.start_spin.setValue(0)
        timing.addWidget(self.start_spin, 0, 1)
        timing.addWidget(QLabel("End (seconds)"), 0, 2)
        self.end_spin = QDoubleSpinBox()
        self.end_spin.setRange(0.1, 86400)
        self.end_spin.setDecimals(2)
        self.end_spin.setValue(4)
        timing.addWidget(self.end_spin, 0, 3)
        timing.addWidget(QLabel("Style"), 1, 0)
        self.style_combo = QComboBox()
        self.style_combo.addItems([
            "Clean Subtitle", "Bold Pop", "Neon", "Minimal", "Title",
            "Karaoke", "Deep Diver", "Beastly", "Pod P", "Purple Pop", "Mint Impact", "Neon Glow", "Clean Minimal",
        ])
        self.style_combo.currentTextChanged.connect(self._sync_caption_style_cards)
        timing.addWidget(self.style_combo, 1, 1)
        timing.addWidget(QLabel("Position"), 1, 2)
        self.position_combo = QComboBox()
        self.position_combo.addItems(["Top", "Center", "Bottom"])
        self.position_combo.setCurrentText("Bottom")
        timing.addWidget(self.position_combo, 1, 3)
        timing.addWidget(QLabel("Animation"), 2, 0)
        self.animation_combo = QComboBox()
        self.animation_combo.addItems([
            "None", "Fade In", "Zoom In", "Slide Up", "Bounce In", "Pop In",
            "Typewriter", "Neon Pulse", "Fade Out", "Zoom Out", "Slide Down", "Float", "Shake",
        ])
        timing.addWidget(self.animation_combo, 2, 1, 1, 3)
        timing.addWidget(QLabel("Font"), 3, 0)
        self.font_combo = QComboBox()
        self.font_combo.addItems(["Arial", "Segoe UI", "Montserrat", "Poppins", "Impact", "Georgia"])
        self.font_combo.setCurrentText("Arial")
        timing.addWidget(self.font_combo, 3, 1)
        timing.addWidget(QLabel("Size"), 3, 2)
        self.font_size_spin = QSpinBox()
        self.font_size_spin.setRange(20, 160)
        self.font_size_spin.setValue(56)
        timing.addWidget(self.font_size_spin, 3, 3)
        timing.addWidget(QLabel("Text Color"), 4, 0)
        self.color_input = QLineEdit("#FFFFFF")
        self.color_input.setReadOnly(True)
        timing.addWidget(self.color_input, 4, 1, 1, 2)
        color_button = QPushButton("Choose Color")
        color_button.clicked.connect(self._choose_color)
        timing.addWidget(color_button, 4, 3)
        timing.setColumnStretch(1, 1)
        timing.setColumnStretch(3, 1)
        edit_layout.addLayout(timing)

        actions = QGridLayout()
        actions.setHorizontalSpacing(8)
        actions.setVerticalSpacing(8)
        self.add_button = QPushButton("＋  Add Text to Timeline")
        self.add_button.setObjectName("primaryButton")
        self.add_button.clicked.connect(self._add_clicked)
        actions.addWidget(self.add_button, 0, 0, 1, 2)
        self.update_button = QPushButton("✓  Update Selected")
        self.update_button.clicked.connect(self._update_clicked)
        actions.addWidget(self.update_button, 1, 0)
        self.delete_button = QPushButton("⌫  Delete Selected")
        self.delete_button.clicked.connect(self._delete_clicked)
        actions.addWidget(self.delete_button, 1, 1)
        self.voice_button = QPushButton("⚡  Auto Caption + Animate")
        self.voice_button.setObjectName("primaryButton")
        self.voice_button.setToolTip("One click: set up local speech AI if needed, transcribe speech, and create animated timed captions.")
        self.voice_button.clicked.connect(self.generateFromVoiceRequested.emit)
        actions.addWidget(self.voice_button, 2, 0, 1, 2)
        self.animation_button = QPushButton("✧  Open Animation Studio")
        self.animation_button.clicked.connect(self.openAnimationStudioRequested.emit)
        actions.addWidget(self.animation_button, 3, 0, 1, 2)
        edit_layout.addLayout(actions)
        self.editor_status = QLabel("Text overlays are saved in your local Clipi project and rendered into exported clips.")
        self.editor_status.setObjectName("muted")
        self.editor_status.setWordWrap(True)
        edit_layout.addWidget(self.editor_status)
        editor.setMinimumHeight(630)
        editor.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        columns.addWidget(editor, 2)

        timeline = QFrame()
        timeline.setObjectName("card")
        timeline_layout = QVBoxLayout(timeline)
        timeline_layout.setContentsMargins(18, 16, 18, 16)
        timeline_layout.setSpacing(10)
        timeline_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        list_heading = QLabel("TEXT & CAPTION LAYERS")
        list_heading.setObjectName("cardTitle")
        timeline_layout.addWidget(list_heading)
        self.items_table = QTableWidget(0, 5)
        self.items_table.setHorizontalHeaderLabels(["Text", "Start", "End", "Style", "Animation"])
        self.items_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in range(1, 5):
            self.items_table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self.items_table.verticalHeader().setVisible(False)
        self.items_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.items_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.items_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.items_table.itemSelectionChanged.connect(self._selection_changed)
        self.items_table.setMinimumHeight(340)
        self.items_table.verticalHeader().setDefaultSectionSize(38)
        timeline_layout.addWidget(self.items_table, 1)
        note = QLabel("Voice-generated text requires a local Whisper model. No video or audio is uploaded.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        timeline_layout.addWidget(note)
        timeline.setMinimumHeight(500)
        timeline.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        columns.addWidget(timeline, 3)
        columns.setSpacing(14)
        root.addLayout(columns, 1)

    def _select_caption_style(self, name: str):
        self.style_combo.setCurrentText(str(name))
        font_map = {
            "Karaoke": "Impact", "Deep Diver": "Georgia", "Beastly": "Impact",
            "Pod P": "Poppins", "Purple Pop": "Impact", "Mint Impact": "Impact",
            "Neon Glow": "Poppins", "Clean Minimal": "Segoe UI",
        }
        if name in font_map:
            self.font_combo.setCurrentText(font_map[name])
        self._sync_caption_style_cards()
        self.captionStyleSelected.emit(str(name))
        self.editor_status.setText(f"{name} caption style selected and applied to voice-generated captions. Preview before export.")

    def _sync_caption_style_cards(self, *_args):
        selected = self.style_combo.currentText() if hasattr(self, "style_combo") else ""
        for card in getattr(self, "caption_style_cards", []):
            card.set_selected(card.style_name == selected)

    def _current_data(self) -> dict:
        return {
            "text": self.text_input.toPlainText().strip(),
            "start": float(self.start_spin.value()),
            "end": float(self.end_spin.value()),
            "style": self.style_combo.currentText(),
            "position": self.position_combo.currentText(),
            "animation": self.animation_combo.currentText(),
            "font": self.font_combo.currentText(),
            "font_size": int(self.font_size_spin.value()),
            "color": self.color_input.text().strip() or "#FFFFFF",
        }

    def _add_clicked(self):
        data = self._current_data()
        if not data["text"]:
            self.editor_status.setText("Enter some text before adding it to the timeline.")
            return
        if data["end"] <= data["start"]:
            self.editor_status.setText("End time must be later than start time.")
            return
        self.addTextRequested.emit(data)

    def _update_clicked(self):
        row = self.selected_row()
        data = self._current_data()
        if row < 0:
            self.editor_status.setText("Select a text layer to update it.")
            return
        if not data["text"] or data["end"] <= data["start"]:
            self.editor_status.setText("Enter valid text and a valid time range.")
            return
        self.updateTextRequested.emit(row, data)

    def _delete_clicked(self):
        row = self.selected_row()
        if row >= 0:
            self.deleteTextRequested.emit(row)

    def _selection_changed(self):
        row = self.selected_row()
        if row < 0 or row >= len(self._items):
            return
        item = self._items[row]
        self.text_input.setPlainText(str(item.get("text", "")))
        self.start_spin.setValue(float(item.get("start", 0)))
        self.end_spin.setValue(max(float(item.get("start", 0)) + 0.1, float(item.get("end", 4))))
        self.style_combo.setCurrentText(str(item.get("style", "Clean Subtitle")))
        self.position_combo.setCurrentText(str(item.get("position", "Bottom")))
        self.animation_combo.setCurrentText(str(item.get("animation", "Fade In")))
        self.font_combo.setCurrentText(str(item.get("font", "Arial")))
        self.font_size_spin.setValue(int(item.get("font_size", 56)))
        self.color_input.setText(str(item.get("color", "#FFFFFF")))

    def _choose_color(self):
        from PySide6.QtGui import QColor
        chosen = QColorDialog.getColor(QColor(self.color_input.text()), self, "Choose Text Color")
        if chosen.isValid():
            self.color_input.setText(chosen.name().upper())

    def selected_row(self) -> int:
        rows = self.items_table.selectionModel().selectedRows()
        return rows[0].row() if rows else -1

    def set_items(self, items: list[dict], select_row: int = -1):
        self._items = [dict(item) for item in items]
        self.items_table.blockSignals(True)
        self.items_table.setRowCount(len(self._items))
        for row, item in enumerate(self._items):
            values = [
                str(item.get("text", "")).replace("\n", " ")[:120],
                f"{float(item.get('start', 0)):.2f}",
                f"{float(item.get('end', 0)):.2f}",
                str(item.get("style", "Clean Subtitle")),
                str(item.get("animation", "Fade In")),
            ]
            for col, value in enumerate(values):
                self.items_table.setItem(row, col, QTableWidgetItem(value))
        self.items_table.blockSignals(False)
        if 0 <= select_row < len(self._items):
            self.items_table.selectRow(select_row)
        self._sync_caption_style_cards()
        self.editor_status.setText(f"{len(self._items)} text layer(s) in this project. All data stays local.")

    def set_status(self, text: str):
        self.editor_status.setText(str(text))
