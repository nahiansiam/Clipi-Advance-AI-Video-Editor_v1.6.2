from pathlib import Path
from tempfile import TemporaryDirectory

from clipi.subtitles import write_ass_subtitles


def test_manual_overlay_generates_ass_with_animation_and_style():
    with TemporaryDirectory() as temp:
        candidate = {"start": 10.0, "end": 20.0, "captions": []}
        overlays = [{
            "text": "Hello Clipi", "start": 11.0, "end": 14.0,
            "style": "Neon", "position": "Center", "animation": "Zoom In",
            "font": "Segoe UI", "font_size": 68, "color": "#2BE7F5",
            "animation_duration_ms": 600,
        }]
        path = write_ass_subtitles(candidate, Path(temp), "1080p", overlays, False, "9:16")
        assert path is not None
        content = Path(path).read_text(encoding="utf-8")
        assert "Hello Clipi" in content
        assert "\\an5" in content
        assert "\\fnSegoe UI" in content
        assert "PlayResX: 1080" in content
        assert "PlayResY: 1920" in content
        Path(path).unlink(missing_ok=True)


def test_transcript_overlay_avoids_duplicate_caption_burn():
    with TemporaryDirectory() as temp:
        candidate = {
            "start": 0.0, "end": 5.0,
            "captions": [{"start": 1.0, "end": 2.0, "text": "Transcript line"}],
        }
        overlays = [{
            "text": "Transcript line", "start": 1.0, "end": 2.0,
            "style": "Clean Subtitle", "position": "Bottom",
            "animation": "Fade In", "source": "transcript",
        }]
        path = write_ass_subtitles(candidate, Path(temp), "720p", overlays, True, "9:16")
        assert path is not None
        content = Path(path).read_text(encoding="utf-8")
        assert content.count("Transcript line") == 1
        Path(path).unlink(missing_ok=True)


def test_overlay_outside_candidate_is_not_written():
    with TemporaryDirectory() as temp:
        candidate = {"start": 10.0, "end": 20.0, "captions": []}
        overlays = [{"text": "Outside", "start": 30.0, "end": 32.0}]
        assert write_ass_subtitles(candidate, Path(temp), "1080p", overlays, False, "9:16") is None


def test_karaoke_caption_uses_word_timing_and_yellow_highlight():
    with TemporaryDirectory() as temp:
        candidate = {"start": 0.0, "end": 4.0, "captions": []}
        overlays = [{
            "text": "Hi Siam how are you", "start": 0.2, "end": 3.5,
            "style": "Karaoke", "position": "Bottom", "animation": "Pop In",
            "font": "Impact", "font_size": 58, "color": "#FFFFFF", "source": "transcript",
            "words": [
                {"start": 0.2, "end": 0.5, "word": "Hi"},
                {"start": 0.55, "end": 0.9, "word": " Siam"},
                {"start": 1.0, "end": 1.3, "word": " how"},
            ],
        }]
        path = write_ass_subtitles(candidate, Path(temp), "1080p", overlays, False, "9:16")
        assert path is not None
        content = Path(path).read_text(encoding="utf-8")
        assert "\\2c&H002AD4FF" in content  # ASS BGR for #FFD42A
        assert "\\k30" in content
        assert "Hi" in content and "Siam" in content and "how" in content
        Path(path).unlink(missing_ok=True)


def test_deep_diver_caption_uses_serif_italic_style():
    with TemporaryDirectory() as temp:
        candidate = {"start": 0.0, "end": 4.0, "captions": []}
        overlays = [{
            "text": "A calm sentence", "start": 0.2, "end": 3.0,
            "style": "Deep Diver", "position": "Bottom", "animation": "Fade In",
            "font": "Georgia", "font_size": 54, "color": "#FFFFFF", "source": "transcript",
        }]
        path = write_ass_subtitles(candidate, Path(temp), "1080p", overlays, False, "9:16")
        content = Path(path).read_text(encoding="utf-8")
        assert "\\fnGeorgia" in content
        assert "\\i1" in content
        Path(path).unlink(missing_ok=True)
