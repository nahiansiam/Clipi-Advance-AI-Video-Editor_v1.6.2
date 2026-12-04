"""Small local FFmpeg regression test for the vertical Blur Fill pipeline."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from clipi.core import build_clip_export_command

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")
pytestmark = pytest.mark.skipif(not (FFMPEG and FFPROBE), reason="FFmpeg/FFprobe not installed")


def _run(command: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(command, capture_output=True, text=True, check=True)


def test_vertical_blur_fill_does_not_create_green_half_frame(tmp_path: Path):
    source = tmp_path / "solid_red_source.mp4"
    output = tmp_path / "solid_red_vertical.mp4"
    frame = tmp_path / "first_frame.png"

    _run([
        FFMPEG, "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", "color=c=red:s=848x478:r=30:d=2",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
        "-y", str(source),
    ])

    command = build_clip_export_command(
        FFMPEG, str(source), {"start": 0, "end": 2}, str(output),
        "9:16", "720p", "blur_fill", None, (848, 478), True,
        "libx264", None,
        {"noise_reduction": True, "voice_clarity": True, "loudness_balance": True, "gain_db": 1.0},
    )
    _run(command)

    probe = _run([
        FFPROBE, "-v", "error", "-show_entries",
        "stream=codec_type,codec_name,width,height,pix_fmt:format=duration", "-of", "json", str(output),
    ])
    data = json.loads(probe.stdout)
    video = next(stream for stream in data["streams"] if stream["codec_name"] == "h264")
    assert (video["width"], video["height"]) == (720, 1280)
    assert video["pix_fmt"] == "yuv420p"
    assert abs(float(data["format"]["duration"]) - 2.0) < 0.1

    _run([FFMPEG, "-hide_banner", "-loglevel", "error", "-i", str(output), "-frames:v", "1", "-y", str(frame)])
    from PIL import Image
    import numpy as np

    pixels = np.asarray(Image.open(frame).convert("RGB"), dtype=np.int16)
    red = pixels[:, :, 0].mean()
    green = pixels[:, :, 1].mean()
    blue = pixels[:, :, 2].mean()
    green_dominant = ((pixels[:, :, 1] > pixels[:, :, 0] * 1.3) &
                      (pixels[:, :, 1] > pixels[:, :, 2] * 1.3) &
                      (pixels[:, :, 1] > 80)).mean()
    assert red > 180
    assert green < 30
    assert blue < 30
    assert green_dominant < 0.001


def test_smart_crop_with_video_enhancement_renders_valid_vertical_video(tmp_path: Path):
    source = tmp_path / "landscape_source.mp4"
    output = tmp_path / "smart_crop_enhanced.mp4"
    _run([
        FFMPEG, "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", "testsrc2=size=848x478:rate=24:duration=2",
        "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
        "-y", str(source),
    ])
    focus_track = {
        "width": 848,
        "height": 478,
        "points": [
            {"time": 0.0, "x": 310.0, "y": 239.0},
            {"time": 1.0, "x": 430.0, "y": 239.0},
            {"time": 2.0, "x": 520.0, "y": 239.0},
        ],
    }
    command = build_clip_export_command(
        FFMPEG, str(source), {"start": 0, "end": 2}, str(output),
        "9:16", "720p", "smart_crop", focus_track, (848, 478), False,
        "libx264", None, None, True,
        {"denoise": True, "color": True, "sharpen": True, "sharpen_amount": 0.4},
    )
    _run(command)
    probe = _run([
        FFPROBE, "-v", "error", "-show_entries",
        "stream=codec_name,width,height:format=duration", "-of", "json", str(output),
    ])
    data = json.loads(probe.stdout)
    video = next(stream for stream in data["streams"] if stream["codec_name"] == "h264")
    assert (video["width"], video["height"]) == (720, 1280)
    assert abs(float(data["format"]["duration"]) - 2.0) < 0.1

def test_smart_crop_without_detector_exports_a_cropped_frame_not_blur_fill(tmp_path: Path):
    source = tmp_path / "crop_source.mp4"
    output = tmp_path / "crop_output.mp4"
    source_frame = tmp_path / "source_frame.png"
    output_frame = tmp_path / "output_frame.png"

    _run([
        FFMPEG, "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", "testsrc2=size=848x478:rate=24:duration=2",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-y", str(source),
    ])
    command = build_clip_export_command(
        FFMPEG, str(source), {"start": 0, "end": 2}, str(output),
        "9:16", "720p", "smart_crop", None, (848, 478), False,
        "libx264", None,
    )
    _run(command)

    probe = _run([
        FFPROBE, "-v", "error", "-show_entries",
        "stream=codec_type,codec_name,width,height,pix_fmt:format=duration", "-of", "json", str(output),
    ])
    data = json.loads(probe.stdout)
    video = next(stream for stream in data["streams"] if stream["codec_type"] == "video")
    assert (video["width"], video["height"]) == (720, 1280)
    assert video["pix_fmt"] == "yuv420p"
    assert abs(float(data["format"]["duration"]) - 2.0) < 0.1

    _run([FFMPEG, "-hide_banner", "-loglevel", "error", "-i", str(source), "-frames:v", "1", "-y", str(source_frame)])
    _run([FFMPEG, "-hide_banner", "-loglevel", "error", "-i", str(output), "-frames:v", "1", "-y", str(output_frame)])
    from PIL import Image
    import numpy as np

    source_pixels = np.asarray(Image.open(source_frame).convert("RGB"), dtype=np.uint8)
    output_pixels = np.asarray(Image.open(output_frame).convert("RGB"), dtype=np.uint8)
    crop_width = 268
    x0 = (848 - crop_width) // 2
    expected = Image.fromarray(source_pixels[:, x0:x0 + crop_width]).resize((720, 1280), Image.Resampling.LANCZOS)
    expected_pixels = np.asarray(expected, dtype=np.int16)
    actual_pixels = output_pixels.astype(np.int16)
    mean_error = np.abs(expected_pixels - actual_pixels).mean()
    assert mean_error < 22.0



def test_authorized_watermark_delogo_filter_renders_real_video(tmp_path: Path):
    source = tmp_path / "watermarked_source.mp4"
    output = tmp_path / "watermark_cleanup_output.mp4"
    _run([
        FFMPEG, "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=24:duration=2",
        "-vf", "drawbox=x=280:y=10:w=30:h=20:color=white:t=fill",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-y", str(source),
    ])
    command = build_clip_export_command(
        FFMPEG, str(source), {"start": 0, "end": 2}, str(output),
        "16:9", "720p", "blur_fill", None, (320, 180), False,
        "libx264", None, None, False, None,
        {"x": 87.5, "y": 5.55, "w": 9.375, "h": 11.11},
    )
    _run(command)
    probe = _run([
        FFPROBE, "-v", "error", "-show_entries",
        "stream=codec_type,codec_name,width,height:format=duration", "-of", "json", str(output),
    ])
    data = json.loads(probe.stdout)
    video = next(stream for stream in data["streams"] if stream["codec_type"] == "video")
    assert (video["width"], video["height"]) == (1280, 720)
    assert abs(float(data["format"]["duration"]) - 2.0) < 0.1
