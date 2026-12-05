"""Background worker for local multi-track timeline rendering."""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Any

from PySide6.QtCore import QThread, Signal

from clipi.core import find_binary
from clipi.subtitles import write_ass_subtitles
from clipi.file_safety import file_state, atomic_replace_if_unchanged
from clipi.timeline_model import (
    normalize_timeline_tracks, timeline_export_duration, timeline_text_overlays,
    build_timeline_export_command,
)


class TimelineExportWorker(QThread):
    progressChanged = Signal(int, str)
    completed = Signal(str)
    failed = Signal(str)

    def __init__(self, tracks: list[dict[str, Any]], output_path: str, aspect_ratio: str = "16:9", resolution: str = "1080p", overwrite: bool = False, parent=None, quality_crf: int = 18):
        super().__init__(parent)
        self.tracks = normalize_timeline_tracks(tracks)
        self.output_path = Path(output_path).expanduser().absolute()
        self.aspect_ratio = aspect_ratio
        self.resolution = resolution
        self.overwrite = bool(overwrite)
        self.quality_crf = max(14, min(30, int(quality_crf)))
        self._cancel = threading.Event()
        self._process: subprocess.Popen | None = None

    def cancel(self):
        self._cancel.set()
        process = self._process
        if process is not None and process.poll() is None:
            try:
                process.terminate()
            except OSError:
                pass

    def run(self):
        temporary: Path | None = None
        subtitle_path: str | None = None
        try:
            if self.output_path.is_symlink():
                raise RuntimeError("Symbolic-link output paths are not supported. Choose a regular local file path.")
            self.output_path = self.output_path.resolve()
            ffmpeg = find_binary("ffmpeg")
            ffprobe = find_binary("ffprobe")
            if not ffmpeg or not ffprobe:
                raise RuntimeError("FFmpeg and FFprobe are required for timeline export.")
            duration = timeline_export_duration(self.tracks)
            if duration <= 0:
                raise RuntimeError("There are no clips on enabled tracks to export. Unmute a track or add a clip.")
            media_sources = [Path(clip["path"]).expanduser().resolve() for track in self.tracks for clip in track["clips"] if track["kind"] in ("video", "audio")]
            source_states = {path: (path.stat().st_size, path.stat().st_mtime_ns) for path in media_sources if path.is_file()}
            if self.output_path in media_sources:
                raise RuntimeError("Choose a new output filename. Clipi never overwrites original timeline media.")
            destination_state = file_state(self.output_path)
            if destination_state is not None and not self.overwrite:
                raise FileExistsError(f"Output already exists: {self.output_path}")
            self.output_path.parent.mkdir(parents=True, exist_ok=True)
            fd, temp_name = tempfile.mkstemp(prefix=f".{self.output_path.stem}_", suffix=".partial.mp4", dir=str(self.output_path.parent))
            os.close(fd)
            temporary = Path(temp_name)
            temporary.unlink(missing_ok=True)
            text_items = timeline_text_overlays(self.tracks)
            if text_items:
                subtitle_path = write_ass_subtitles(
                    {"start": 0.0, "end": duration}, self.output_path.parent,
                    self.resolution, text_overlays=text_items, burn_captions=True,
                    aspect_ratio=self.aspect_ratio,
                )
            command = build_timeline_export_command(
                ffmpeg, self.tracks, str(temporary), self.aspect_ratio, self.resolution,
                subtitle_path, self.quality_crf,
            )
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
            self._process = subprocess.Popen(
                command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, encoding="utf-8", errors="replace", creationflags=flags,
            )
            lines: list[str] = []
            for raw in self._process.stdout or []:
                lines.append(raw.rstrip())
                if self._cancel.is_set():
                    if self._process.poll() is None:
                        try:
                            self._process.terminate()
                        except OSError:
                            pass
                    break
                if raw.startswith("out_time_ms="):
                    try:
                        seconds = int(raw.split("=", 1)[1]) / 1_000_000
                        self.progressChanged.emit(min(99, int(seconds / max(duration, 0.1) * 100)), "Rendering multi-track timeline…")
                    except (ValueError, ZeroDivisionError):
                        pass
            if self._cancel.is_set() and self._process.poll() is None:
                try:
                    self._process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self._process.kill()
            code = self._process.wait()
            if self._cancel.is_set():
                raise InterruptedError("Timeline export cancelled.")
            if code != 0 or not temporary.is_file() or temporary.stat().st_size < 1024:
                raise RuntimeError("Timeline export failed: " + ("\n".join(lines[-20:]) or f"FFmpeg exited with code {code}."))
            check = subprocess.run(
                [ffprobe, "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height", "-of", "json", str(temporary)],
                capture_output=True, text=True, timeout=60, check=False, creationflags=flags,
            )
            data = json.loads(check.stdout or "{}")
            streams = data.get("streams") or []
            fmt_duration = float((data.get("format") or {}).get("duration") or 0.0)
            if check.returncode != 0 or not any(s.get("codec_type") == "video" for s in streams) or fmt_duration < max(0.1, duration * 0.90):
                raise RuntimeError("Rendered timeline did not pass FFprobe validation.")
            for source_path, original_state in source_states.items():
                current_state = (source_path.stat().st_size, source_path.stat().st_mtime_ns)
                if current_state != original_state:
                    raise RuntimeError(f"A source media file changed while the timeline was rendering: {source_path.name}")
            # The temporary render lives beside the final output, so replace is atomic on the same volume.
            if self.output_path.exists() and not self.overwrite:
                raise FileExistsError(f"Output appeared while rendering: {self.output_path}")
            atomic_replace_if_unchanged(temporary, self.output_path, destination_state)
            temporary = None
            self.progressChanged.emit(100, "Timeline export complete · source media preserved")
            self.completed.emit(str(self.output_path))
        except InterruptedError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:
            self.failed.emit(str(exc))
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
            if subtitle_path:
                Path(subtitle_path).unlink(missing_ok=True)
