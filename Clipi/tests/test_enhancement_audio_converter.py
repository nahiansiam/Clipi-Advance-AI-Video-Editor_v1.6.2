from pathlib import Path


def _main_source():
    return (Path(__file__).resolve().parents[1] / "clipi" / "ui" / "main_window.py").read_text(encoding="utf-8")


def test_video_to_audio_page_is_registered_without_shifting_existing_pages():
    source = _main_source()
    assert '("Video to Audio", "audio_converter")' in source
    assert '"enhancement": 11, "reframe": 12,' in source
    assert '"audio_converter": 13' in source
    assert "self.stack.addWidget(self.make_audio_converter_page())   # 13" in source


def test_audio_converter_has_import_replace_cancel_export_and_formats():
    source = _main_source()
    for expected in (
        "Import Video", "Cancel Import", "Replace Import File",
        "Export Audio", "Cancel Export Audio",
        "MP3 · 320 kbps", "MP4 Audio · AAC 256 kbps",
        "WAV · PCM 24-bit (Lossless)", "estimated remaining",
    ):
        assert expected in source


def test_audio_converter_worker_uses_real_ffmpeg_audio_only_mapping_and_progress():
    source = _main_source()
    assert ' "-map", "0:a:0", "-vn", "-sn", "-dn"' in source
    assert '"-progress", "pipe:1"' in source
    assert '"libmp3lame"' in source
    assert '"pcm_s24le"' in source
    assert "self._process.terminate()" in source
    assert "Audio export cancelled." in source


def test_enhancement_studio_applies_audio_filters_to_local_video_render():
    source = _main_source()
    for filter_name in ("hqdn3d", "unsharp", "afftdn", "highpass=f=80", "acompressor", "loudnorm"):
        assert filter_name in source
    assert 'command += ["-af", self.audio_filters]' in source


def test_sidebar_icon_motion_does_not_replace_button_glow_effects():
    source = _main_source()
    controller_start = source.index("class SidebarMotionController(QObject):")
    controller_end = source.index("\n\nclass ClipiWindow(QMainWindow):", controller_start)
    controller = source[controller_start:controller_end]
    assert "class SidebarMotionController" in controller
    assert "QVariantAnimation(button)" in controller
    assert "self.sidebar_motion.activate(active_button)" in source
    # ButtonGlowFilter is the single owner of nav button drop-shadow effects.
    assert "QGraphicsDropShadowEffect" not in controller
    assert "setGraphicsEffect(" not in controller



def test_sidebar_has_theme_aware_rotating_accent_orb():
    source = _main_source()
    assert "class SidebarAccentOrb(QWidget)" in source
    assert "self._timer.setInterval(38)" in source
    assert "self._phase = (self._phase + 3.0) % 360.0" in source
    assert "self.sidebar_orb = SidebarAccentOrb(self.sidebar)" in source
    assert 'self.sidebar_orb.set_palette(' in source
    assert "QRadialGradient" in source


def test_dashboard_edit_workflow_uses_filled_four_point_sparkle():
    source = _main_source()
    edit_block = source[source.index('elif kind == "edit":'):source.index('elif kind == "export":')]
    assert "Filled four-point sparkle" in edit_block
    assert "sparkle.cubicTo" in edit_block
    assert "painter.drawPath(sparkle)" in edit_block
