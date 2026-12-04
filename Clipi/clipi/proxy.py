"""Local proxy media cache. Proxies are derived copies; originals remain untouched."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Callable

from clipi.project_manager import user_data_dir


def proxy_cache_dir() -> Path:
    return user_data_dir() / "Proxies"


def source_signature(source_path: str | Path) -> str:
    source = Path(source_path).expanduser().resolve()
    stat = source.stat()
    value = f"{source}|{stat.st_size}|{stat.st_mtime_ns}|clipi-proxy-v1|960x540"
    return hashlib.sha256(value.encode("utf-8", errors="replace")).hexdigest()


def proxy_path_for(source_path: str | Path) -> Path:
    return proxy_cache_dir() / f"{source_signature(source_path)}.mp4"


def proxy_is_valid(source_path: str | Path, proxy_path: str | Path | None = None) -> bool:
    source = Path(source_path).expanduser().resolve()
    proxy = Path(proxy_path) if proxy_path else proxy_path_for(source)
    metadata = proxy.with_suffix(".json")
    try:
        if not proxy.is_file() or proxy.stat().st_size < 1024:
            return False
        data = json.loads(metadata.read_text(encoding="utf-8"))
        return data.get("signature") == source_signature(source) and data.get("proxy") == str(proxy.resolve())
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return False


def create_proxy(
    source_path: str | Path,
    progress: Callable[[int, str], None] | None = None,
    cancel: Callable[[], bool] | None = None,
) -> Path:
    source = Path(source_path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"Source video not found: {source}")
    ffmpeg = _find_binary("ffmpeg")
    ffprobe = _find_binary("ffprobe")
    if not ffmpeg or not ffprobe:
        raise RuntimeError("FFmpeg and FFprobe are required to create a local proxy.")
    initial_signature = source_signature(source)
    target = proxy_path_for(source)
    target.parent.mkdir(parents=True, exist_ok=True)
    if proxy_is_valid(source, target):
        if progress:
            progress(100, "Existing local proxy is ready")
        return target
    fd, temp_name = tempfile.mkstemp(prefix="clipi_proxy_", suffix=".partial.mp4", dir=str(target.parent))
    os.close(fd)
    temporary = Path(temp_name)
    temporary.unlink(missing_ok=True)
    try:
        if cancel and cancel():
            raise InterruptedError("Proxy creation cancelled.")
        command = [
            ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
            "-i", str(source), "-map", "0:v:0", "-map", "0:a?",
            "-vf", "scale=w='min(960,iw)':h='min(540,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2",
            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "28",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "96k",
            "-movflags", "+faststart", "-progress", "pipe:1", "-nostats", str(temporary),
        ]
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        process = subprocess.Popen(
            command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", creationflags=flags,
        )
        output_lines: list[str] = []
        duration = 0.0
        try:
            probe = subprocess.run(
                [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(source)],
                capture_output=True, text=True, timeout=30, check=False, creationflags=flags,
            )
            if probe.returncode == 0:
                duration = max(0.0, float((probe.stdout or "0").strip() or 0))
        except Exception:
            duration = 0.0
        for raw in process.stdout or []:
            output_lines.append(raw.rstrip())
            if cancel and cancel():
                process.terminate()
                break
            if raw.startswith("out_time_ms=") and duration > 0 and progress:
                try:
                    seconds = int(raw.split("=", 1)[1]) / 1_000_000
                    progress(min(98, int(seconds / duration * 100)), "Creating lightweight local proxy…")
                except (ValueError, ZeroDivisionError):
                    pass
        if cancel and cancel() and process.poll() is None:
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
        code = process.wait()
        if cancel and cancel():
            raise InterruptedError("Proxy creation cancelled.")
        if code != 0 or not temporary.is_file() or temporary.stat().st_size < 1024:
            raise RuntimeError("Proxy creation failed: " + ("\n".join(output_lines[-12:]) or f"FFmpeg exited with code {code}."))
        check = subprocess.run(
            [ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "json", str(temporary)],
            capture_output=True, text=True, timeout=30, check=False, creationflags=flags,
        )
        validation = json.loads(check.stdout or "{}")
        streams = validation.get("streams") or []
        if check.returncode != 0 or not streams or int(streams[0].get("width", 0)) <= 0 or int(streams[0].get("height", 0)) <= 0:
            raise RuntimeError("The generated proxy did not pass video validation.")
        if source_signature(source) != initial_signature:
            raise RuntimeError("The source video changed while its proxy was being created. Retry with the unchanged source file.")
        os.replace(temporary, target)
        metadata = {
            "schema_version": 1,
            "signature": initial_signature,
            "source": str(source),
            "proxy": str(target.resolve()),
            "width_limit": 960,
            "height_limit": 540,
        }
        meta_tmp = target.with_suffix(".json.tmp")
        meta_tmp.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
        os.replace(meta_tmp, target.with_suffix(".json"))
        if progress:
            progress(100, "Local proxy ready · original media remains unchanged")
        return target
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def _find_binary(name: str) -> str | None:
    from clipi.core import find_binary
    return find_binary(name)
