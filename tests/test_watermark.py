from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from clipi.watermark import (
    build_delogo_filter,
    detect_static_watermark_candidates,
    percent_region_to_pixels,
    run_watermark_removal,
)

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")


def test_percentage_region_converts_to_source_pixels():
    assert percent_region_to_pixels(
        {"x": 50, "y": 25, "w": 20, "h": 10}, (1000, 500)
    ) == (500, 125, 200, 50)
    assert build_delogo_filter(
        {"x": 50, "y": 25, "w": 20, "h": 10}, (1000, 500)
    ) == "delogo=x=500:y=125:w=200:h=50:show=0"


@pytest.mark.parametrize("region", [
    {"x": -1, "y": 0, "w": 10, "h": 10},
    {"x": 90, "y": 0, "w": 20, "h": 10},
    {"x": 0, "y": 0, "w": 0, "h": 10},
    {"x": 0, "y": 0, "w": 10, "h": 0},
])
def test_invalid_region_is_rejected(region):
    with pytest.raises(ValueError):
        percent_region_to_pixels(region, (320, 180))


@pytest.mark.skipif(not (FFMPEG and FFPROBE), reason="FFmpeg/FFprobe not installed")
def test_standalone_cleanup_renders_new_file_and_preserves_source(tmp_path: Path):
    source = tmp_path / "source_with_user_mark.mp4"
    output = tmp_path / "cleaned_copy.mp4"
    subprocess.run([
        FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=24:duration=2",
        "-vf", "drawbox=x=280:y=10:w=30:h=20:color=white:t=fill",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(source),
    ], check=True, capture_output=True, text=True)
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    progress_values = []
    result = run_watermark_removal(
        str(source), str(output),
        {"x": 87.5, "y": 5.55, "w": 9.375, "h": 11.11},
        progress=lambda value, _stage: progress_values.append(value),
        method="telea", inpaint_radius=5,
    )
    assert Path(result).is_file()
    assert output.stat().st_size > 1024
    assert hashlib.sha256(source.read_bytes()).hexdigest() == before
    probe = subprocess.run([
        FFPROBE, "-v", "error", "-show_entries", "stream=codec_name,width,height:format=duration",
        "-of", "json", str(output),
    ], check=True, capture_output=True, text=True)
    data = json.loads(probe.stdout)
    video = next(item for item in data["streams"] if item.get("codec_name") == "h264")
    assert (video["width"], video["height"]) == (320, 180)
    assert abs(float(data["format"]["duration"]) - 2.0) < 0.15
    assert progress_values and progress_values[-1] == 100


@pytest.mark.skipif(not (FFMPEG and FFPROBE), reason="FFmpeg/FFprobe not installed")
def test_navies_stokes_and_fast_delogo_modes_remain_available(tmp_path: Path):
    source = tmp_path / "source_modes.mp4"
    subprocess.run([
        FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=24:duration=1",
        "-vf", "drawbox=x=280:y=8:w=28:h=16:color=white:t=fill",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(source),
    ], check=True, capture_output=True, text=True)
    region = {"x": 87.5, "y": 4.4, "w": 9.0, "h": 9.0}
    ns_output = tmp_path / "ns_clean.mp4"
    delogo_output = tmp_path / "delogo_clean.mp4"
    assert Path(run_watermark_removal(str(source), str(ns_output), region, method="ns")).is_file()
    assert Path(run_watermark_removal(str(source), str(delogo_output), region, method="delogo")).is_file()


def test_unknown_watermark_reconstruction_method_is_rejected(tmp_path: Path):
    source = tmp_path / "source.mp4"
    source.write_bytes(b"placeholder")
    with pytest.raises(ValueError):
        run_watermark_removal(str(source), str(tmp_path / "out.mp4"), {"x": 1, "y": 1, "w": 5, "h": 5}, method="magic-ai")


@pytest.mark.skipif(not (FFMPEG and FFPROBE), reason="FFmpeg/FFprobe not installed")
def test_auto_scan_returns_reviewable_local_corner_suggestions(tmp_path: Path):
    source = tmp_path / "synthetic_corner_overlay.mp4"
    subprocess.run([
        FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=24:duration=2",
        "-vf", "drawbox=x=280:y=8:w=28:h=16:color=white:t=fill",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(source),
    ], check=True, capture_output=True, text=True)
    candidates = detect_static_watermark_candidates(str(source), sample_count=6, max_candidates=6)
    assert candidates
    assert any(candidate["label"] == "Top right" for candidate in candidates)
    top_right = next(candidate for candidate in candidates if candidate["label"] == "Top right")
    x, y, width, height = percent_region_to_pixels(top_right, (320, 180))
    # The synthetic fixed overlay occupies x=280..308, y=8..24.
    assert x <= 280 and y <= 8 and x + width >= 308 and y + height >= 24
    for candidate in candidates:
        assert candidate["label"] in {"Top left", "Top right", "Bottom left", "Bottom right"}
        assert 0 <= candidate["x"] <= 100
        assert 0 <= candidate["y"] <= 100
        assert 0 < candidate["w"] <= 100
        assert 0 < candidate["h"] <= 100
        assert candidate["match_score"] >= 0
