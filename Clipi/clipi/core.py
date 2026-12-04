"""Local media and project helpers. This module never uploads or copies media."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

APP_NAME = "Clipi"
APP_VERSION = "1.6.2"


def app_dir() -> Path:
    return Path(__file__).resolve().parent.parent


def settings_path() -> Path:
    """Use per-user settings in installed builds; keep source settings in dev builds."""
    if getattr(sys, "frozen", False):
        local_root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        target = local_root / "Clipi" / "settings.json"
        legacy = app_dir() / "settings.json"
        if not target.is_file() and legacy.is_file():
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(legacy.read_text(encoding="utf-8"), encoding="utf-8")
            except OSError:
                pass
        return target
    return app_dir() / "settings.json"


def default_export_folder() -> Path:
    return Path.home() / "Videos" / "Clipi Exports"


def find_binary(name: str) -> str | None:
    """Find FFmpeg tools without requiring a machine-specific hard-coded path."""
    executable = f"{name}.exe" if os.name == "nt" else name
    # An explicit folder selected in Clipi Settings takes precedence over PATH,
    # which may contain an older or incomplete FFmpeg installation.
    env_dir = os.environ.get("CLIPI_FFMPEG_BIN")
    candidates: list[Path] = []
    if env_dir:
        candidates.append(Path(env_dir) / executable)
        candidates.append(Path(env_dir) / "bin" / executable)
    candidates.extend([
        app_dir() / "tools" / "ffmpeg" / "bin" / executable,
        Path.home() / "Tools" / "ffmpeg" / "bin" / executable,
        Path("C:/ffmpeg/bin") / executable,
    ])
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return shutil.which(name) or shutil.which(executable)


def validate_ffmpeg_directory(directory: str | Path) -> tuple[bool, str, str | None]:
    """Validate a local FFmpeg folder by checking both executables and versions."""
    root = Path(directory).expanduser().resolve()
    executable_suffix = ".exe" if os.name == "nt" else ""
    candidates = (root, root / "bin")
    selected = next((item for item in candidates
                     if (item / f"ffmpeg{executable_suffix}").is_file()
                     and (item / f"ffprobe{executable_suffix}").is_file()), None)
    if selected is None:
        return False, "Choose the folder containing both ffmpeg and ffprobe executables (or their bin folder).", None
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    versions = []
    for name in ("ffmpeg", "ffprobe"):
        executable = selected / f"{name}{executable_suffix}"
        try:
            result = subprocess.run(
                [str(executable), "-version"], capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=12, check=False,
                creationflags=flags,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return False, f"Could not run {name}: {exc}", None
        if result.returncode != 0:
            return False, f"{name} failed its version check: {(result.stderr or result.stdout).strip()[:500]}", None
        first_line = (result.stdout or result.stderr).splitlines()
        versions.append(first_line[0].strip() if first_line else f"{name} ready")
    return True, "\n".join(versions), str(selected)


def format_eta(seconds: float) -> str:
    """Format a remaining duration as MM:SS or HH:MM:SS for long batches."""
    value = max(0, int(round(float(seconds))))
    hours, remainder = divmod(value, 3600)
    minutes, secs = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


def format_time(seconds: float, milliseconds: bool = True) -> str:
    total_millis = max(0, int(round(float(seconds) * 1000)))
    whole_seconds, millis = divmod(total_millis, 1000)
    hours, remainder = divmod(whole_seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        base = f"{hours:02d}:{minutes:02d}:{secs:02d}"
    else:
        base = f"{minutes:02d}:{secs:02d}"
    return f"{base}.{millis:03d}" if milliseconds else base


def parse_rate(rate: str | None) -> str:
    if not rate or rate == "0/0":
        return "Unknown"
    try:
        numerator, denominator = rate.split("/", 1)
        value = float(numerator) / float(denominator)
        return f"{value:.2f} FPS" if value > 0 else "Unknown"
    except (ValueError, ZeroDivisionError):
        return rate


def fps_value(rate_text: str | None) -> float:
    if not rate_text:
        return 30.0
    try:
        return max(1.0, float(rate_text.split()[0]))
    except (ValueError, IndexError):
        return 30.0


def probe_media(path: str) -> dict[str, Any]:
    ffprobe = find_binary("ffprobe")
    if not ffprobe:
        raise RuntimeError(
            "FFprobe was not found. Add FFmpeg to PATH or check "
            "%USERPROFILE%\\Tools\\ffmpeg\\bin."
        )
    media_path = Path(path).expanduser().resolve()
    if not media_path.is_file():
        raise FileNotFoundError(f"Video file not found: {media_path}")

    command = [
        ffprobe, "-v", "error", "-show_entries",
        "format=duration,size,format_name:stream=codec_type,codec_name,width,height,"
        "r_frame_rate,avg_frame_rate,sample_rate,channels",
        "-of", "json", str(media_path),
    ]
    result = subprocess.run(
        command, capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=60, check=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "FFprobe could not read the media information.")

    data = json.loads(result.stdout or "{}")
    fmt = data.get("format", {})
    streams = data.get("streams", [])
    video = next((stream for stream in streams if stream.get("codec_type") == "video"), {})
    audio = next((stream for stream in streams if stream.get("codec_type") == "audio"), {})
    duration = float(fmt.get("duration") or 0.0)
    size_bytes = int(fmt.get("size") or media_path.stat().st_size)
    return {
        "name": media_path.name,
        "path": str(media_path),
        "duration": duration,
        "duration_text": format_time(duration),
        "size_bytes": size_bytes,
        "size_mb": size_bytes / (1024 * 1024),
        "format": fmt.get("format_name", "Unknown"),
        "video_codec": video.get("codec_name", "Unknown"),
        "width": video.get("width", "Unknown"),
        "height": video.get("height", "Unknown"),
        "fps": parse_rate(video.get("avg_frame_rate") or video.get("r_frame_rate")),
        "audio_codec": audio.get("codec_name", "No audio stream"),
        "has_audio": bool(audio),
    }


def normalize_edit_state(
    duration: float,
    in_point: float = 0.0,
    out_point: float | None = None,
    split_points: list[float] | None = None,
) -> dict[str, Any]:
    """Clamp and normalize nondestructive edit markers to the source duration."""
    duration = max(0.0, float(duration))
    if out_point is None:
        out_point = duration
    in_point = min(max(0.0, float(in_point)), duration)
    out_point = min(max(in_point, float(out_point)), duration)
    if duration > 0 and out_point - in_point < min(0.05, duration):
        in_point = max(0.0, out_point - min(0.05, duration))

    clean_splits: list[float] = []
    for point in sorted(float(p) for p in (split_points or [])):
        if in_point + 0.025 < point < out_point - 0.025:
            if not clean_splits or point - clean_splits[-1] >= 0.05:
                clean_splits.append(point)
    return {
        "in_point": round(in_point, 6),
        "out_point": round(out_point, 6),
        "split_points": [round(point, 6) for point in clean_splits],
    }


def load_settings() -> dict[str, Any]:
    try:
        path = settings_path()
        if path.is_file():
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        pass
    return {}


def save_settings(data: dict[str, Any]) -> None:
    path = settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def _local_cache_dir() -> Path:
    """Return a per-user local cache directory; media itself is never copied here."""
    if os.name == "nt":
        root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        return root / "Clipi" / "cache"
    return Path.home() / ".cache" / "clipi"


def _scene_cache_path(video_path: str) -> Path:
    source = Path(video_path).expanduser().resolve()
    stat = source.stat()
    signature = f"{source}|{stat.st_size}|{stat.st_mtime_ns}|scenedetect-v2"
    digest = hashlib.sha256(signature.encode("utf-8", errors="replace")).hexdigest()
    return _local_cache_dir() / f"scenes_{digest}.json"


def load_scene_cache(video_path: str) -> list[dict[str, float]] | None:
    """Load scene timestamps for an unchanged local source file."""
    try:
        cache_path = _scene_cache_path(video_path)
        data = json.loads(cache_path.read_text(encoding="utf-8"))
        scenes = data.get("scenes") if isinstance(data, dict) else None
        if not isinstance(scenes, list):
            return None
        clean = []
        for scene in scenes:
            start = float(scene["start"])
            end = float(scene["end"])
            if end > start >= 0:
                clean.append({"start": start, "end": end, "duration": end - start})
        return clean or None
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
        return None


def save_scene_cache(video_path: str, scenes: list[dict[str, Any]]) -> None:
    """Cache only scene timestamps and source file metadata locally."""
    try:
        cache_path = _scene_cache_path(video_path)
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": 2,
            "scenes": [
                {"start": float(item["start"]), "end": float(item["end"])}
                for item in scenes if float(item.get("end", 0)) > float(item.get("start", 0))
            ],
        }
        temporary = cache_path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
        temporary.replace(cache_path)
    except (OSError, ValueError, KeyError, TypeError):
        # Caching is an optimization; a cache write failure must not fail analysis.
        return


def build_clip_candidates(
    scenes: list[dict[str, Any]] | None,
    duration: float,
    target_seconds: float = 20.0,
    min_seconds: float = 10.0,
    max_seconds: float = 40.0,
    max_candidates: int = 20,
    cancel: Callable[[], bool] | None = None,
) -> list[dict[str, Any]]:
    """Create deterministic scene-boundary clip suggestions without semantic AI claims.

    The algorithm groups adjacent detected scenes into short contiguous ranges. If
    scene data is missing, it falls back to fixed-duration ranges. Candidate
    boundaries always refer to the original local source; no media is copied here.
    """
    duration = max(0.0, float(duration))
    if duration <= 0:
        return []
    minimum = max(1.0, float(min_seconds))
    maximum = max(minimum, float(max_seconds))
    target = min(maximum, max(minimum, float(target_seconds)))
    minimum_for_source = min(minimum, duration)

    clean_scenes: list[dict[str, float]] = []
    for scene in sorted(scenes or [], key=lambda item: float(item.get("start", 0.0))):
        if cancel and cancel():
            raise InterruptedError("Highlight candidate generation cancelled.")
        start = min(duration, max(0.0, float(scene.get("start", 0.0))))
        end = min(duration, max(start, float(scene.get("end", start))))
        if end - start > 0.025:
            clean_scenes.append({"start": start, "end": end})

    boundaries = sorted({0.0, duration, *(scene["end"] for scene in clean_scenes)})
    raw: list[dict[str, Any]] = []
    cursor = 0.0
    while cursor < duration - 0.025:
        if cancel and cancel():
            raise InterruptedError("Highlight candidate generation cancelled.")
        target_end = min(duration, cursor + target)
        low_end = min(duration, cursor + minimum_for_source)
        high_end = min(duration, cursor + maximum)
        possible = [point for point in boundaries if low_end - 0.001 <= point <= high_end + 0.001]
        if possible:
            end = min(possible, key=lambda point: (abs(point - target_end), point))
        else:
            end = min(duration, max(low_end, target_end))

        if end - cursor < minimum_for_source - 0.001:
            break
        scene_count = sum(1 for scene in clean_scenes if scene["start"] < end and scene["end"] > cursor)
        raw.append({
            "start": round(cursor, 3),
            "end": round(end, 3),
            "duration": round(end - cursor, 3),
            "scene_count": scene_count,
        })
        cursor = end

    # Merge a short tail into the previous suggestion when it remains within max.
    tail = duration - cursor
    if tail > 0.025:
        if raw and raw[-1]["end"] - raw[-1]["start"] + tail <= maximum + 0.001:
            raw[-1]["end"] = round(duration, 3)
            raw[-1]["duration"] = round(raw[-1]["end"] - raw[-1]["start"], 3)
            raw[-1]["scene_count"] = sum(
                1 for scene in clean_scenes
                if scene["start"] < duration and scene["end"] > raw[-1]["start"]
            )
        elif tail >= minimum_for_source - 0.001:
            scene_count = sum(1 for scene in clean_scenes if scene["start"] < duration and scene["end"] > cursor)
            raw.append({"start": round(cursor, 3), "end": round(duration, 3),
                        "duration": round(tail, 3), "scene_count": scene_count})

    # Very short source files remain exportable as one short clip.
    if not raw and duration > 0:
        raw.append({"start": 0.0, "end": round(duration, 3), "duration": round(duration, 3),
                    "scene_count": len(clean_scenes)})

    # Spread a capped selection across the full recording instead of taking only
    # the opening section of a long source video.
    limit = max(1, int(max_candidates))
    if len(raw) > limit:
        if limit == 1:
            indexes = [len(raw) // 2]
        else:
            indexes = sorted({round(i * (len(raw) - 1) / (limit - 1)) for i in range(limit)})
        raw = [raw[index] for index in indexes]

    for index, candidate in enumerate(raw, 1):
        if cancel and cancel():
            raise InterruptedError("Highlight candidate generation cancelled.")
        candidate["id"] = index
        candidate["title"] = f"Clip {index:02d}"
    return raw


def _axis_expression(points: list[dict[str, float]], axis: str, maximum: int) -> str:
    """Create a bounded, linearly interpolated FFmpeg crop expression."""
    if not points:
        return str(maximum // 2)
    offsets = []
    for point in points:
        center = float(point.get(axis, 0.0))
        crop_size = float(point.get("crop_w" if axis == "x" else "crop_h", 0.0))
        offsets.append((max(0.0, float(point.get("time", 0.0))),
                        min(float(maximum), max(0.0, center - crop_size / 2.0))))
    offsets.sort(key=lambda item: item[0])
    if len(offsets) == 1:
        return f"{offsets[0][1]:.2f}"
    expression = f"{offsets[-1][1]:.2f}"
    for index in range(len(offsets) - 2, -1, -1):
        t0, value0 = offsets[index]
        t1, value1 = offsets[index + 1]
        span = max(0.001, t1 - t0)
        linear = f"{value0:.2f}+({value1 - value0:.2f})*(t-{t0:.3f})/{span:.3f}"
        expression = f"if(lt(t\\,{t1:.3f})\\,{linear}\\,{expression})"
    return expression


def build_video_enhance_filter(
    enabled: bool,
    profile: dict[str, Any] | None = None,
) -> list[str]:
    """Build real, conservative FFmpeg enhancement filters for local exports.

    Presets tune denoising, deblocking, colour and edge recovery. These are
    deterministic image-processing filters, not neural super-resolution; they
    cannot restore source detail that was never captured.
    """
    if not enabled:
        return []
    settings = dict(profile or {})
    preset = str(settings.get("preset", "balanced")).strip().lower()
    if preset not in {"balanced", "low_light", "compressed", "detail"}:
        preset = "balanced"

    filters: list[str] = []
    if bool(settings.get("deblock", False)) or preset == "compressed":
        # FFmpeg deblock reduces block boundaries from heavily compressed footage.
        filters.append("deblock=filter=strong:block=8:alpha=0.08:beta=0.05")

    if bool(settings.get("denoise", True)):
        denoise_profiles = {
            "balanced": "hqdn3d=1.2:1.0:2.4:2.0",
            "low_light": "hqdn3d=2.2:1.8:4.0:3.0",
            "compressed": "hqdn3d=1.8:1.5:3.5:2.8",
            "detail": "hqdn3d=0.8:0.8:1.6:1.3",
        }
        filters.append(denoise_profiles[preset])

    if bool(settings.get("color", True)):
        colour_profiles = {
            "balanced": "eq=contrast=1.04:saturation=1.06:brightness=0.0:gamma=1.02",
            "low_light": "eq=contrast=1.07:saturation=1.04:brightness=0.012:gamma=1.08",
            "compressed": "eq=contrast=1.035:saturation=1.045:brightness=0.0:gamma=1.015",
            "detail": "eq=contrast=1.035:saturation=1.04:brightness=0.0:gamma=1.0",
        }
        filters.append(colour_profiles[preset])

    if bool(settings.get("sharpen", True)):
        try:
            amount = max(0.15, min(0.85, float(settings.get("sharpen_amount", 0.55))))
        except (TypeError, ValueError):
            amount = 0.55
        if preset == "detail":
            filters.append(f"unsharp=7:7:{amount:.2f}:5:5:0.0")
        else:
            filters.append(f"unsharp=5:5:{amount:.2f}:3:3:0.0")
    return filters


def build_watermark_cleanup_filter(
    region: dict[str, Any] | None,
    source_size: tuple[int, int] | None,
) -> list[str]:
    """Build a local FFmpeg delogo cleanup filter for a user-owned watermark.

    Region coordinates are percentages (0..100) of the original source frame.
    FFmpeg's delogo filter reconstructs the selected patch from neighbouring
    pixels; it is not a generative AI model and works best for small, static marks.
    """
    if not region or not source_size:
        return []
    try:
        width, height = int(source_size[0]), int(source_size[1])
        x_pct = float(region.get("x", 0))
        y_pct = float(region.get("y", 0))
        w_pct = float(region.get("w", 0))
        h_pct = float(region.get("h", 0))
        if width < 2 or height < 2:
            return []
        if not all(0.0 <= value <= 100.0 for value in (x_pct, y_pct, w_pct, h_pct)):
            return []
        x = int(round(width * x_pct / 100.0))
        y = int(round(height * y_pct / 100.0))
        box_w = int(round(width * w_pct / 100.0))
        box_h = int(round(height * h_pct / 100.0))
        if box_w < 2 or box_h < 2 or x + box_w > width or y + box_h > height:
            return []
        # delogo needs a small neighbourhood around the selected region.
        return [f"delogo=x={x}:y={y}:w={box_w}:h={box_h}:show=0"]
    except (TypeError, ValueError, IndexError, ZeroDivisionError):
        return []


def build_video_filter(
    aspect_ratio: str,
    resolution: str = "720p",
    mode: str = "blur_fill",
    focus_track: dict[str, Any] | None = None,
    source_size: tuple[int, int] | None = None,
    pixel_format: str = "yuv420p",
    video_enhance: bool = False,
    video_profile: dict[str, Any] | None = None,
    watermark_region: dict[str, Any] | None = None,
) -> tuple[str, int, int]:
    """Build a social-format filter with optional local enhancement, cleanup and smart crop."""
    base = 1080 if str(resolution).lower().startswith("1080") else 720
    ratio = str(aspect_ratio).strip()
    dimensions = {
        "9:16": (base, round(base * 16 / 9)),
        "16:9": (round(base * 16 / 9), base),
        "1:1": (base, base),
        "4:5": (round(base * 4 / 5), base),
    }
    width, height = dimensions.get(ratio, dimensions["9:16"])
    pixel_format = pixel_format if pixel_format in ("yuv420p", "nv12") else "yuv420p"
    enhancement = build_video_enhance_filter(video_enhance, video_profile)
    cleanup = build_watermark_cleanup_filter(watermark_region, source_size)
    pre_filter = ",".join(cleanup + enhancement)

    if mode == "smart_crop":
        if focus_track:
            source_width = int(focus_track.get("width", 0))
            source_height = int(focus_track.get("height", 0))
            points = list(focus_track.get("points", []))
        else:
            source_width, source_height = source_size or (0, 0)
            points = []
        if source_width > 0 and source_height > 0:
            target_ar = width / height
            source_ar = source_width / source_height
            if source_ar > target_ar:
                crop_h = source_height
                crop_w = max(2, int(source_height * target_ar) // 2 * 2)
                for point in points:
                    point["crop_w"] = crop_w
                x_expr = _axis_expression(points, "x", source_width - crop_w) if points else str((source_width - crop_w) // 2)
                crop_expr = f"crop={crop_w}:{crop_h}:x='{x_expr}':y=0"
            else:
                crop_w = source_width
                crop_h = max(2, int(source_width / target_ar) // 2 * 2)
                for point in points:
                    point["crop_h"] = crop_h
                y_expr = _axis_expression(points, "y", source_height - crop_h) if points else str((source_height - crop_h) // 2)
                crop_expr = f"crop={crop_w}:{crop_h}:x=0:y='{y_expr}'"
            prefix = f"[0:v]setpts=PTS-STARTPTS,{pre_filter}," if pre_filter else "[0:v]setpts=PTS-STARTPTS,"
            graph = (
                f"{prefix}{crop_expr},"
                f"scale={width}:{height}:flags=lanczos,setsar=1,format={pixel_format}[vout]"
            )
            return graph, width, height
        # Without valid source geometry, fall back to the safe full-frame layout.

    if ratio == "9:16":
        # Keep both branches in a known 8-bit 4:2:0 format before compositing.
        # This avoids Intel QSV/overlay pixel-format negotiation artifacts (including
        # green half-frames) and makes the final encoder format explicit.
        graph = (
            f"[0:v]{pre_filter + ',' if pre_filter else ''}split=2[bgsrc][fgsrc];"
            f"[bgsrc]scale={width}:{height}:force_original_aspect_ratio=increase:force_divisible_by=2:flags=bicubic,"
            f"crop={width}:{height},boxblur=20:2,setsar=1,format=yuv420p[bg];"
            f"[fgsrc]scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos,"
            "setsar=1,format=yuv420p[fg];"
            f"[bg][fg]overlay=x=(W-w)/2:y=(H-h)/2:shortest=1:format=yuv420,"
            f"setsar=1,format={pixel_format}[vout]"
        )
    elif ratio == "16:9":
        graph = (
            f"[0:v]{pre_filter + ',' if pre_filter else ''}scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,format={pixel_format}[vout]"
        )
    else:
        graph = (
            f"[0:v]{pre_filter + ',' if pre_filter else ''}scale={width}:{height}:force_original_aspect_ratio=increase:force_divisible_by=2:flags=lanczos,"
            f"crop={width}:{height},setsar=1,format={pixel_format}[vout]"
        )
    return graph, width, height


def build_audio_filter_chain(
    enabled: bool,
    profile: dict[str, Any] | None = None,
) -> list[str]:
    """Build conservative, local FFmpeg audio filters from Audio Studio settings."""
    if not enabled:
        return []
    settings = dict(profile or {})
    noise_reduction = bool(settings.get("noise_reduction", True))
    voice_clarity = bool(settings.get("voice_clarity", True))
    loudness_balance = bool(settings.get("loudness_balance", True))
    try:
        gain_db = max(-12.0, min(12.0, float(settings.get("gain_db", 0.0))))
    except (TypeError, ValueError):
        gain_db = 0.0

    filters: list[str] = []
    if noise_reduction:
        # FFmpeg's built-in spectral denoiser; intentionally mild to avoid artifacts.
        filters.append("afftdn=nr=9:nf=-25:tn=1")
    if voice_clarity:
        filters.extend((
            "highpass=f=70",
            "lowpass=f=15000",
            "equalizer=f=2800:t=q:w=1.0:g=1.6",
        ))
    if loudness_balance:
        filters.append("acompressor=threshold=0.125:ratio=2.0:attack=20:release=250:makeup=1.2")
        filters.append("dynaudnorm=f=150:g=7:p=0.9:m=10")
    if abs(gain_db) >= 0.05:
        filters.append(f"volume={gain_db:.1f}dB")
    filters.append("alimiter=limit=0.95")
    return filters


def build_clip_export_command(
    ffmpeg: str,
    source_path: str,
    candidate: dict[str, Any],
    output_path: str,
    aspect_ratio: str = "9:16",
    resolution: str = "720p",
    mode: str = "blur_fill",
    focus_track: dict[str, Any] | None = None,
    source_size: tuple[int, int] | None = None,
    audio_enhance: bool = False,
    encoder: str = "libx264",
    subtitle_path: str | None = None,
    audio_profile: dict[str, Any] | None = None,
    video_enhance: bool = False,
    video_profile: dict[str, Any] | None = None,
    watermark_region: dict[str, Any] | None = None,
    quality_crf: int = 18,
) -> list[str]:
    """Build a fast-seeking, quality-focused local FFmpeg export command."""
    output_pixel_format = "nv12" if encoder == "h264_qsv" else "yuv420p"
    graph, _width, _height = build_video_filter(
        aspect_ratio, resolution, mode, focus_track, source_size, output_pixel_format,
        video_enhance, video_profile, watermark_region,
    )
    if subtitle_path:
        escaped_subtitle = str(Path(subtitle_path).resolve()).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'").replace(",", "\\,")
        graph = graph.replace("[vout]", "[vpre]") + f";[vpre]subtitles='{escaped_subtitle}'[vout]"
    start = max(0.0, float(candidate["start"]))
    duration = max(0.05, float(candidate["end"]) - start)
    command = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
        # Input-side seek is substantially faster on long recordings. FFmpeg still
        # decodes from the preceding keyframe when transcoding, preserving cut accuracy.
        "-ss", f"{start:.3f}", "-i", str(Path(source_path).resolve()),
        "-t", f"{duration:.3f}", "-filter_complex", graph,
        "-map", "[vout]", "-map", "0:a?",
    ]
    if encoder == "h264_qsv":
        quality = max(14, min(30, int(quality_crf)))
        command += ["-c:v", "h264_qsv", "-preset", "faster", "-global_quality", str(quality), "-pix_fmt", "nv12"]
    else:
        quality = max(14, min(30, int(quality_crf)))
        command += ["-c:v", "libx264", "-preset", "veryfast", "-crf", str(quality), "-pix_fmt", "yuv420p"]
    command += ["-c:a", "aac", "-b:a", "256k"]
    audio_filters = build_audio_filter_chain(audio_enhance, audio_profile)
    if audio_filters:
        command += ["-af", ",".join(audio_filters)]
    command += [
        "-movflags", "+faststart", "-progress", "pipe:1", "-nostats",
        str(Path(output_path)),
    ]
    return command
