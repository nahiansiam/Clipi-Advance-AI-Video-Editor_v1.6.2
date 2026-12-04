"""Local watermark region suggestion and cleanup for user-owned/licensed videos.

The detector is a lightweight OpenCV visual scan that suggests likely static
corner overlays. It is not a trained watermark classifier. Removal uses
FFmpeg's delogo reconstruction filter; it is not generative inpainting and may
leave artifacts on large, moving, or complex marks.
"""
from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path
from typing import Callable, Any

from clipi.core import find_binary, probe_media
from clipi.file_safety import file_state, atomic_replace_if_unchanged


def percent_region_to_pixels(region: dict[str, Any], size: tuple[int, int]) -> tuple[int, int, int, int]:
    """Validate a 0..100 percentage rectangle and convert it to source pixels."""
    width, height = int(size[0]), int(size[1])
    if width < 2 or height < 2:
        raise ValueError("The source video dimensions are invalid.")
    try:
        x_pct = float(region.get("x", 0))
        y_pct = float(region.get("y", 0))
        w_pct = float(region.get("w", 0))
        h_pct = float(region.get("h", 0))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValueError("Select a valid watermark rectangle first.") from exc
    if not all(0.0 <= value <= 100.0 for value in (x_pct, y_pct, w_pct, h_pct)):
        raise ValueError("Watermark coordinates must be between 0% and 100%.")
    if w_pct < 0.5 or h_pct < 0.5:
        raise ValueError("The selected watermark area is too small. Drag a larger rectangle.")
    x = max(0, min(width - 2, int(round(width * x_pct / 100.0))))
    y = max(0, min(height - 2, int(round(height * y_pct / 100.0))))
    box_w = max(2, int(round(width * w_pct / 100.0)))
    box_h = max(2, int(round(height * h_pct / 100.0)))
    # Pixel rounding can exceed the frame by one pixel even when the percentage
    # rectangle ends at 100%; clamp that harmless edge case, reject real overflow.
    if x + box_w > width:
        if x_pct + w_pct <= 100.05:
            box_w = width - x
        else:
            raise ValueError("The selected watermark rectangle extends beyond the video frame.")
    if y + box_h > height:
        if y_pct + h_pct <= 100.05:
            box_h = height - y
        else:
            raise ValueError("The selected watermark rectangle extends beyond the video frame.")
    if box_w < 2 or box_h < 2:
        raise ValueError("The selected watermark area is too small. Drag a larger rectangle.")
    return x, y, box_w, box_h


def build_delogo_filter(region: dict[str, Any], size: tuple[int, int]) -> str:
    """Return a validated FFmpeg delogo filter for a selected rectangle."""
    x, y, width, height = percent_region_to_pixels(region, size)
    return f"delogo=x={x}:y={y}:w={width}:h={height}:show=0"


def read_preview_frame(video_path: str, at_seconds: float = 0.0, max_width: int = 1100) -> tuple[bytes, tuple[int, int]]:
    """Read one local frame and return JPEG bytes plus original frame dimensions."""
    try:
        import cv2
    except ImportError as exc:
        raise RuntimeError("OpenCV is not installed. Install the Clipi baseline requirements first.") from exc
    capture = cv2.VideoCapture(str(video_path))
    try:
        if not capture.isOpened():
            raise RuntimeError("Clipi could not open this video for preview.")
        if at_seconds > 0:
            capture.set(cv2.CAP_PROP_POS_MSEC, float(at_seconds) * 1000.0)
        ok, frame = capture.read()
        if not ok or frame is None:
            raise RuntimeError("Clipi could not decode a preview frame from this video.")
        original_h, original_w = frame.shape[:2]
        if original_w > max_width:
            scale = max_width / float(original_w)
            frame = cv2.resize(frame, (max_width, max(2, int(round(original_h * scale)))), interpolation=cv2.INTER_AREA)
        ok, encoded = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
        if not ok:
            raise RuntimeError("Clipi could not prepare the video preview image.")
        return encoded.tobytes(), (int(original_w), int(original_h))
    finally:
        capture.release()


def _candidate_score(persistence, mean_luma, temporal_std, x: int, y: int, width: int, height: int) -> float:
    """Score persistent edges, local contrast, and temporal stability vs a ring."""
    import numpy as np

    roi = persistence[y:y + height, x:x + width]
    luma_roi = mean_luma[y:y + height, x:x + width]
    std_roi = temporal_std[y:y + height, x:x + width]
    if roi.size == 0:
        return 0.0
    pad_x = max(2, int(width * 0.18))
    pad_y = max(2, int(height * 0.18))
    x0, y0 = max(0, x - pad_x), max(0, y - pad_y)
    x1, y1 = min(persistence.shape[1], x + width + pad_x), min(persistence.shape[0], y + height + pad_y)
    ring_edges = persistence[y0:y1, x0:x1].copy()
    ring_luma = mean_luma[y0:y1, x0:x1].copy()
    ring_std = temporal_std[y0:y1, x0:x1].copy()
    rx0, ry0 = x - x0, y - y0
    ring_edges[ry0:ry0 + height, rx0:rx0 + width] = 0
    ring_luma[ry0:ry0 + height, rx0:rx0 + width] = np.nan
    ring_std[ry0:ry0 + height, rx0:rx0 + width] = np.nan
    ring_edge_values = ring_edges[ring_edges > 0]
    outside_luma = float(np.nanmean(ring_luma)) if np.isfinite(ring_luma).any() else float(np.mean(luma_roi))
    outside_std = float(np.nanmean(ring_std)) if np.isfinite(ring_std).any() else float(np.mean(std_roi))
    inside_edge = float(np.mean(roi))
    persistent_edge_ratio = float(np.mean(roi >= 0.28))
    outside_edge = float(np.mean(ring_edge_values)) if ring_edge_values.size else 0.0
    edge_contrast = max(0.0, inside_edge - outside_edge * 0.55)
    luma_contrast = abs(float(np.mean(luma_roi)) - outside_luma) / 255.0
    temporal_stability = max(0.0, outside_std - float(np.mean(std_roi))) / 255.0
    # A fixed overlay often has stronger local contrast and more stable pixels
    # than the moving scene immediately behind it. This is a ranking score,
    # not a calibrated probability; the user must inspect the proposed box.
    return (
        inside_edge * 0.16
        + persistent_edge_ratio * 0.10
        + edge_contrast * 0.10
        + luma_contrast * 0.48
        + temporal_stability * 0.16
    )


def detect_static_watermark_candidates(
    video_path: str,
    sample_count: int = 14,
    progress: Callable[[int, str], None] | None = None,
    cancel: Callable[[], bool] | None = None,
    max_candidates: int = 6,
) -> list[dict[str, Any]]:
    """Suggest likely fixed corner overlays using local temporal edge persistence.

    The output must be reviewed by the user before removal. This deliberately
    favours corner regions because that is where static channel logos commonly
    appear; arbitrary central/moving marks should be selected manually.
    """
    try:
        import cv2
        import numpy as np
    except ImportError as exc:
        raise RuntimeError("The local OpenCV engine is unavailable. Install the Clipi baseline requirements.") from exc

    capture = cv2.VideoCapture(str(video_path))
    try:
        if not capture.isOpened():
            raise RuntimeError("Could not open the selected video for local watermark analysis.")
        fps = float(capture.get(cv2.CAP_PROP_FPS) or 25.0)
        frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        duration = frame_count / fps if frame_count > 0 and fps > 0 else 0.0
        if duration <= 0:
            raise RuntimeError("Video duration could not be determined. Try manual selection instead.")
        sample_count = max(6, min(30, int(sample_count)))
        times = np.linspace(max(0.15, duration * 0.03), max(0.2, duration * 0.97), sample_count)
        edge_frames = []
        gray_frames = []
        for index, timestamp in enumerate(times, start=1):
            if cancel and cancel():
                raise InterruptedError("Watermark scan cancelled.")
            capture.set(cv2.CAP_PROP_POS_MSEC, float(timestamp) * 1000.0)
            ok, frame = capture.read()
            if ok and frame is not None:
                height, width = frame.shape[:2]
                target_width = 480
                if width > target_width:
                    scale = target_width / float(width)
                    frame = cv2.resize(frame, (target_width, max(2, int(round(height * scale)))), interpolation=cv2.INTER_AREA)
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                edges = cv2.Canny(cv2.GaussianBlur(gray, (3, 3), 0), 55, 145)
                edge_frames.append((edges > 0).astype(np.float32))
                gray_frames.append(gray.astype(np.float32))
            if progress:
                progress(int(index * 65 / sample_count), f"Scanning frame {index}/{sample_count}")
        if len(edge_frames) < 4:
            raise RuntimeError("Not enough readable frames for auto detection. Try Manual Selection.")

        persistence = np.mean(np.stack(edge_frames, axis=0), axis=0)
        gray_stack = np.stack(gray_frames, axis=0)
        mean_luma = np.mean(gray_stack, axis=0)
        temporal_std = np.std(gray_stack, axis=0)
        frame_h, frame_w = persistence.shape[:2]
        # Candidate boxes at four corners, across common logo/text footprint sizes.
        candidates: list[dict[str, Any]] = []
        widths = (0.07, 0.10, 0.14, 0.18)
        heights = (0.045, 0.065, 0.09, 0.12)
        corners = (
            ("Top left", 0.03, 0.03, 0.0, 0.0),
            ("Top right", 0.97, 0.03, 1.0, 0.0),
            ("Bottom left", 0.03, 0.97, 0.0, 1.0),
            ("Bottom right", 0.97, 0.97, 1.0, 1.0),
        )
        for corner_name, ax, ay, right_anchor, bottom_anchor in corners:
            for width_ratio in widths:
                for height_ratio in heights:
                    box_w = max(8, int(round(frame_w * width_ratio)))
                    box_h = max(6, int(round(frame_h * height_ratio)))
                    x = int(round(frame_w * ax)) if not right_anchor else int(round(frame_w * ax)) - box_w
                    y = int(round(frame_h * ay)) if not bottom_anchor else int(round(frame_h * ay)) - box_h
                    x = max(0, min(frame_w - box_w, x))
                    y = max(0, min(frame_h - box_h, y))
                    score = _candidate_score(persistence, mean_luma, temporal_std, x, y, box_w, box_h)
                    candidates.append({
                        "label": corner_name,
                        "x": round(x / frame_w * 100.0, 2),
                        "y": round(y / frame_h * 100.0, 2),
                        "w": round(box_w / frame_w * 100.0, 2),
                        "h": round(box_h / frame_h * 100.0, 2),
                        "score": score,
                    })
        candidates.sort(key=lambda item: item["score"], reverse=True)
        selected: list[dict[str, Any]] = []
        for candidate in candidates:
            # Suppress near-identical boxes so the list presents distinct choices.
            duplicate = False
            for existing in selected:
                same_corner = existing["label"] == candidate["label"]
                overlap = (
                    abs(existing["x"] - candidate["x"]) < 2.5
                    and abs(existing["y"] - candidate["y"]) < 2.5
                    and abs(existing["w"] - candidate["w"]) < 3.5
                    and abs(existing["h"] - candidate["h"]) < 3.5
                )
                if same_corner and overlap:
                    duplicate = True
                    break
            if not duplicate:
                selected.append(candidate)
            if len(selected) >= max(1, min(10, int(max_candidates))):
                break
        if progress:
            progress(100, "Auto scan complete · review the suggested region")
        # Add a human-readable relative ranking. Do not call this a probability.
        for index, item in enumerate(selected, start=1):
            item["rank"] = index
            item["match_score"] = round(item.pop("score") * 100.0, 1)
        return selected
    finally:
        capture.release()


def _unique_partial_output(output: Path) -> Path:
    """Create a unique same-directory temporary output without touching user files."""
    suffix = output.suffix or ".mp4"
    fd, name = tempfile.mkstemp(
        prefix=f".{output.stem}_clipi_", suffix=f".partial{suffix}", dir=str(output.parent)
    )
    os.close(fd)
    temporary = Path(name)
    temporary.unlink(missing_ok=True)
    return temporary


def _run_delogo_removal(
    source: Path,
    output: Path,
    region: dict[str, Any],
    progress: Callable[[int, str], None] | None,
    cancel: Callable[[], bool] | None,
    destination_state=None,
) -> str:
    """Legacy FFmpeg delogo path, retained as a fast compatibility option."""
    ffmpeg = find_binary("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg was not found. Install it or add FFmpeg to PATH before removing a watermark.")
    media = probe_media(str(source))
    width, height = int(media.get("width") or 0), int(media.get("height") or 0)
    duration = max(0.0, float(media.get("duration") or 0.0))
    video_filter = build_delogo_filter(region, (width, height))
    temporary_output = _unique_partial_output(output)
    command = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(source),
        "-map", "0:v:0", "-map", "0:a?", "-vf", video_filter,
        "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
        "-progress", "pipe:1", "-nostats", str(temporary_output),
    ]
    stderr_file = tempfile.TemporaryFile(mode="w+b")
    process = None
    try:
        process = subprocess.Popen(
            command, stdout=subprocess.PIPE, stderr=stderr_file, text=True,
            encoding="utf-8", errors="replace", bufsize=1,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        assert process.stdout is not None
        for raw_line in process.stdout:
            if cancel and cancel():
                process.terminate()
                try:
                    process.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=4)
                raise InterruptedError("Watermark removal cancelled. The partial output was discarded.")
            line = raw_line.strip()
            if line.startswith("out_time_ms=") and duration > 0:
                try:
                    seconds = int(line.split("=", 1)[1]) / 1_000_000.0
                    value = max(0, min(99, int(seconds * 100.0 / duration)))
                    if progress:
                        progress(value, f"Fast delogo reconstruction · {value}%")
                except ValueError:
                    pass
            elif line == "progress=end" and progress:
                progress(100, "Finalizing clean video")
        return_code = process.wait()
        if return_code != 0:
            stderr_file.seek(0)
            error_text = stderr_file.read().decode("utf-8", errors="replace").strip()
            raise RuntimeError(error_text or f"FFmpeg watermark cleanup failed (exit code {return_code}).")
        if not temporary_output.is_file() or temporary_output.stat().st_size < 1024:
            raise RuntimeError("FFmpeg did not produce a valid output video.")
        atomic_replace_if_unchanged(temporary_output, output, destination_state)
        if progress:
            progress(100, "Watermark cleanup complete · saved locally")
        return str(output)
    finally:
        if process is not None and process.poll() is None:
            process.kill()
            process.wait(timeout=4)
        stderr_file.close()
        temporary_output.unlink(missing_ok=True)


def _run_opencv_inpaint_removal(
    source: Path,
    output: Path,
    region: dict[str, Any],
    method: str,
    radius: int,
    progress: Callable[[int, str], None] | None,
    cancel: Callable[[], bool] | None,
    destination_state=None,
) -> str:
    """Reconstruct a selected overlay per frame from its surrounding image texture.

    This is classical local inpainting (Telea or Navier–Stokes), not a generative
    model. It avoids the broad colour-smear look of delogo on many small marks,
    while deliberately keeping the mask tight so nearby scene detail is retained.
    """
    try:
        import cv2
        import numpy as np
    except ImportError as exc:
        raise RuntimeError(
            "Content-aware cleanup needs OpenCV. Install the Clipi baseline requirements, "
            "or select Fast Delogo as a fallback."
        ) from exc

    ffmpeg = find_binary("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg was not found. Install it or add FFmpeg to PATH before removing a watermark.")

    capture = cv2.VideoCapture(str(source))
    if not capture.isOpened():
        capture.release()
        raise RuntimeError("OpenCV could not decode this video. Try Fast Delogo or another source format.")

    temporary_output = _unique_partial_output(output)
    encoder = None
    stderr_file = tempfile.TemporaryFile(mode="w+b")
    try:
        width = int(capture.get(cv2.CAP_PROP_FRAME_WIDTH) or 0)
        height = int(capture.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0)
        fps = float(capture.get(cv2.CAP_PROP_FPS) or 0.0)
        frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        if width < 2 or height < 2:
            raise RuntimeError("The selected video has invalid frame dimensions.")
        if not np.isfinite(fps) or fps < 1.0 or fps > 240.0:
            media = probe_media(str(source))
            try:
                fps = float(str(media.get("fps", "30 FPS")).split()[0])
            except (TypeError, ValueError, IndexError):
                fps = 30.0
        fps = max(1.0, min(240.0, fps))
        x, y, box_w, box_h = percent_region_to_pixels(region, (width, height))

        mask = np.zeros((height, width), dtype=np.uint8)
        mask[y:y + box_h, x:x + box_w] = 255
        # One-pixel expansion catches anti-aliased logo edges without erasing a
        # large halo of surrounding scene detail.
        mask = cv2.dilate(mask, np.ones((3, 3), dtype=np.uint8), iterations=1)
        inpaint_radius = max(2, min(12, int(radius)))
        algorithm = cv2.INPAINT_NS if method == "ns" else cv2.INPAINT_TELEA
        total_frames = frame_count if frame_count > 0 else 0

        command = [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
            "-f", "rawvideo", "-pix_fmt", "bgr24", "-video_size", f"{width}x{height}",
            "-framerate", f"{fps:.6f}", "-i", "pipe:0",
            "-i", str(source), "-map", "0:v:0", "-map", "1:a?",
            "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart",
            str(temporary_output),
        ]
        encoder = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=stderr_file,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        assert encoder.stdin is not None
        frame_index = 0
        while True:
            if cancel and cancel():
                encoder.terminate()
                try:
                    encoder.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    encoder.kill()
                    encoder.wait(timeout=4)
                raise InterruptedError("Watermark removal cancelled. The partial output was discarded.")
            ok, frame = capture.read()
            if not ok or frame is None:
                break
            if frame.shape[1] != width or frame.shape[0] != height:
                frame = cv2.resize(frame, (width, height), interpolation=cv2.INTER_AREA)
            cleaned = cv2.inpaint(frame, mask, float(inpaint_radius), algorithm)
            try:
                encoder.stdin.write(cleaned.tobytes())
            except (BrokenPipeError, OSError) as exc:
                stderr_file.seek(0)
                detail = stderr_file.read().decode("utf-8", errors="replace").strip()
                raise RuntimeError(detail or "The local video encoder stopped during content-aware cleanup.") from exc
            frame_index += 1
            if progress and (frame_index == 1 or frame_index % 8 == 0 or (total_frames and frame_index >= total_frames)):
                value = min(98, int(frame_index * 98 / total_frames)) if total_frames else min(98, frame_index % 99)
                progress(value, f"Content-aware frame reconstruction · {frame_index}" + (f"/{total_frames}" if total_frames else ""))

        encoder.stdin.close()
        return_code = encoder.wait()
        if return_code != 0:
            stderr_file.seek(0)
            error_text = stderr_file.read().decode("utf-8", errors="replace").strip()
            raise RuntimeError(error_text or f"Content-aware video encoding failed (exit code {return_code}).")
        if frame_index == 0 or not temporary_output.is_file() or temporary_output.stat().st_size < 1024:
            raise RuntimeError("No valid cleaned frames were produced for this video.")
        atomic_replace_if_unchanged(temporary_output, output, destination_state)
        if progress:
            progress(100, "Content-aware cleanup complete · saved locally")
        return str(output)
    finally:
        capture.release()
        if encoder is not None and encoder.poll() is None:
            encoder.kill()
            encoder.wait(timeout=4)
        stderr_file.close()
        temporary_output.unlink(missing_ok=True)


def run_watermark_removal(
    source_path: str,
    output_path: str,
    region: dict[str, Any],
    progress: Callable[[int, str], None] | None = None,
    cancel: Callable[[], bool] | None = None,
    method: str = "telea",
    inpaint_radius: int = 5,
) -> str:
    """Render a new local MP4 using content-aware inpainting or fast delogo.

    The source is never modified. Use only on videos and marks the user owns or
    is authorized to edit. Content-aware modes work best for compact, static
    marks; very large logos over moving objects need a dedicated temporal AI
    inpainting model for a more complete reconstruction.
    """
    source = Path(source_path).expanduser().resolve()
    raw_output = Path(output_path).expanduser()
    if raw_output.is_symlink():
        raise ValueError("Symbolic-link output paths are not supported. Choose a regular local file path.")
    output = raw_output.resolve()
    if not source.is_file():
        raise FileNotFoundError(f"Source video not found: {source}")
    if source == output:
        raise ValueError("Output must be a new file. Clipi never overwrites the original source video.")
    output.parent.mkdir(parents=True, exist_ok=True)
    destination_state = file_state(output)
    normalized_method = str(method or "telea").strip().lower()
    if normalized_method in {"delogo", "fast", "legacy"}:
        return _run_delogo_removal(source, output, region, progress, cancel, destination_state)
    if normalized_method not in {"telea", "ns"}:
        raise ValueError("Choose Content-aware (Telea), Smooth Structure (Navier–Stokes), or Fast Delogo.")
    return _run_opencv_inpaint_removal(
        source, output, region, normalized_method, inpaint_radius, progress, cancel, destination_state,
    )

