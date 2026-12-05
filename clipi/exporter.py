"""Local FFmpeg clip export worker with hardware-first encoding and safe fallback."""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time
from collections import deque
from pathlib import Path
from typing import Any

from PySide6.QtCore import QThread, Signal

from clipi.file_safety import publish_without_overwrite
from clipi.core import (
    build_clip_export_command, build_video_filter, find_binary, format_time, format_eta, probe_media,
)
from clipi.focus import analyze_focus_track, crop_upscale_factor, crop_quality_warning_needed, estimate_center_crop_upscale
from clipi.subtitles import write_ass_subtitles
from clipi.batch_storage import create_batch_workspace, cleanup_batch_staging, migrate_legacy_manifest



def _ass_time(seconds: float) -> str:
    value = max(0.0, float(seconds))
    centiseconds = int(round(value * 100))
    whole, cs = divmod(centiseconds, 100)
    hours, rem = divmod(whole, 3600)
    minutes, secs = divmod(rem, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}.{cs:02d}"


def _ass_escape(text: str) -> str:
    return str(text).replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}").replace("\n", r"\N")


def write_ass_captions(candidate: dict[str, Any], output_dir: Path, resolution: str) -> str | None:
    """Write temporary local ASS captions with gentle fade and optional word karaoke."""
    captions = list(candidate.get("captions") or [])
    if not captions:
        return None
    clip_start = float(candidate.get("start", 0.0))
    font_size = 56 if str(resolution).lower().startswith("1080") else 40
    lines = [
        "[Script Info]", "ScriptType: v4.00+", "WrapStyle: 2", "ScaledBorderAndShadow: yes",
        "PlayResX: 1080", "PlayResY: 1920", "", "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Default,Arial,{font_size},&H00FFFFFF,&H0000A5FF,&H00101018,&H90000000,-1,0,0,0,100,100,0,0,1,4,2,2,70,70,150,1",
        "", "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for caption in captions:
        start = max(0.0, float(caption.get("start", clip_start)) - clip_start)
        end = max(start + 0.08, float(caption.get("end", clip_start + 0.8)) - clip_start)
        words = list(caption.get("words") or [])
        if words:
            karaoke_parts = []
            for word in words:
                word_start = max(0.0, float(word.get("start", clip_start)) - clip_start)
                word_end = max(word_start + 0.03, float(word.get("end", word_start + 0.15)) - clip_start)
                duration_cs = max(1, int(round((word_end - word_start) * 100)))
                karaoke_parts.append(f"{{\\k{duration_cs}}}{_ass_escape(word.get('word', ''))}")
            text = " ".join(karaoke_parts)
        else:
            text = _ass_escape(caption.get("text", ""))
        if not text.strip():
            continue
        lines.append(
            f"Dialogue: 0,{_ass_time(start)},{_ass_time(end)},Default,,0,0,0,,{{\\fad(120,120)}}{text}"
        )
    if len(lines) <= 11:
        return None
    output_dir.mkdir(parents=True, exist_ok=True)
    handle = tempfile.NamedTemporaryFile(prefix="clipi_caption_", suffix=".ass", dir=output_dir, delete=False)
    path = Path(handle.name)
    try:
        with handle:
            handle.write("\n".join(lines).encode("utf-8"))
        return str(path)
    except Exception:
        path.unlink(missing_ok=True)
        raise


class ClipExportWorker(QThread):
    progressChanged = Signal(int)
    statusChanged = Signal(str)
    progressDetails = Signal(int, str, str)
    progressMetrics = Signal(dict)
    completed = Signal(list)
    partialCompleted = Signal(list)
    failed = Signal(str)

    def __init__(
        self,
        source_path: str,
        candidates: list[dict[str, Any]],
        output_folder: str,
        aspect_ratio: str,
        resolution: str,
        parent=None,
        mode: str = "blur_fill",
        audio_enhance: bool = True,
        burn_captions: bool = True,
        text_overlays: list[dict[str, Any]] | None = None,
        audio_profile: dict[str, Any] | None = None,
        speech_segments: list[dict[str, Any]] | None = None,
        audio_samples: list[dict[str, Any]] | None = None,
        person_model_path: str = "",
        video_enhance: bool = False,
        video_profile: dict[str, Any] | None = None,
        watermark_region: dict[str, Any] | None = None,
        quality_crf: int = 18,
    ):
        super().__init__(parent)
        self.source_path = str(Path(source_path).resolve())
        self.candidates = [dict(item) for item in candidates]
        self.output_folder = str(Path(output_folder).expanduser().resolve())
        self.aspect_ratio = aspect_ratio
        self.resolution = resolution
        self.mode = mode if mode in ("blur_fill", "smart_crop") else "blur_fill"
        self.audio_enhance = bool(audio_enhance)
        self.burn_captions = bool(burn_captions)
        self.text_overlays = [dict(item) for item in (text_overlays or [])]
        self.audio_profile = dict(audio_profile or {})
        self.speech_segments = [dict(item) for item in (speech_segments or [])]
        self.audio_samples = [dict(item) for item in (audio_samples or [])]
        self.person_model_path = str(person_model_path or "")
        self.video_enhance = bool(video_enhance)
        self.video_profile = dict(video_profile or {})
        self.watermark_region = dict(watermark_region or {})
        self.quality_crf = max(14, min(30, int(quality_crf)))
        self._cancel_requested = False
        self._started_at = 0.0
        self._active_process: subprocess.Popen | None = None
        self._progress_samples = deque(maxlen=30)
        self._last_eta = "Calculating…"
        self._workspace = None

    @staticmethod
    def _stop_process(process: subprocess.Popen | None) -> None:
        if process is None or process.poll() is not None:
            return
        try:
            process.terminate()
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                pass
        except OSError:
            pass

    def cancel(self) -> None:
        self._cancel_requested = True
        # Request termination without blocking the GUI thread. The worker thread
        # waits/kills if needed and removes its temporary render file.
        process = self._active_process
        if process is not None and process.poll() is None:
            try:
                process.terminate()
            except OSError:
                pass

    @staticmethod
    def _creation_flags() -> int:
        return getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0

    def _available_qsv(self, ffmpeg: str) -> bool:
        try:
            result = subprocess.run(
                [ffmpeg, "-hide_banner", "-encoders"], capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=20, check=False,
                creationflags=self._creation_flags(),
            )
            if result.returncode != 0 or "h264_qsv" not in (result.stdout + result.stderr):
                return False
            # Encoder-list presence alone does not prove that an Intel GPU and
            # driver can initialize.  Run a tiny local synthetic-frame encode;
            # if the device is unavailable, the caller safely uses libx264.
            smoke = subprocess.run(
                [
                    ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", "color=c=black:s=128x128:r=1:d=1",
                    "-frames:v", "1", "-an", "-c:v", "h264_qsv", "-f", "null", "-",
                ],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=20, check=False, creationflags=self._creation_flags(),
            )
            return smoke.returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False

    def _validate_output(self, ffprobe: str, output_path: Path, expected_duration: float) -> None:
        command = [
            ffprobe, "-v", "error", "-show_entries",
            "format=duration:stream=codec_type,codec_name,width,height",
            "-of", "json", str(output_path),
        ]
        result = subprocess.run(
            command, capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=45, check=False, creationflags=self._creation_flags(),
        )
        if result.returncode != 0:
            raise RuntimeError(result.stderr.strip() or "FFprobe could not validate the rendered clip.")
        data = json.loads(result.stdout or "{}")
        streams = data.get("streams", [])
        video = next((item for item in streams if item.get("codec_type") == "video"), None)
        if not video or video.get("codec_name") != "h264":
            raise RuntimeError("Export validation failed: H.264 video stream was not found.")
        _graph, expected_width, expected_height = build_video_filter(self.aspect_ratio, self.resolution)
        if int(video.get("width", 0)) != expected_width or int(video.get("height", 0)) != expected_height:
            raise RuntimeError("Export validation failed: output dimensions do not match the selected preset.")
        actual_duration = float(data.get("format", {}).get("duration") or 0.0)
        if actual_duration <= 0 or abs(actual_duration - expected_duration) > max(0.75, expected_duration * 0.04):
            raise RuntimeError("Export validation failed: output duration is outside the expected range.")
        audio = next((item for item in streams if item.get("codec_type") == "audio"), None)
        if audio and audio.get("codec_name") != "aac":
            raise RuntimeError("Export validation failed: audio stream is not AAC.")

    def _run_command(self, command: list[str], duration: float, completed_duration: float,
                     total_duration: float, clip_index: int, clip_total: int) -> tuple[int, list[str]]:
        process = subprocess.Popen(
            command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", bufsize=1,
            creationflags=self._creation_flags(),
        )
        self._active_process = process
        tail: list[str] = []
        try:
            assert process.stdout is not None
            while True:
                if self._cancel_requested:
                    self._stop_process(process)
                    break
                line = process.stdout.readline()
                if not line:
                    if process.poll() is not None:
                        break
                    continue
                line = line.strip()
                if line:
                    tail.append(line)
                    tail = tail[-24:]
                if line.startswith(("out_time_us=", "out_time_ms=")):
                    try:
                        elapsed = int(line.split("=", 1)[1]) / 1_000_000
                        fraction = min(1.0, elapsed / max(duration, 0.05))
                        processed_seconds = min(
                            total_duration,
                            completed_duration + fraction * duration,
                        )
                        percent = min(99, int((processed_seconds / total_duration) * 100))
                        self.progressChanged.emit(percent)
                        now = time.monotonic()
                        wall_elapsed = max(0.01, now - self._started_at)
                        self._progress_samples.append((now, processed_seconds))

                        # Use a stable whole-job average, gently blended with a recent
                        # throughput window once enough samples exist. The ETA is an
                        # estimate, not a fixed promise; it adapts to the actual local
                        # encoder speed and effects selected by the user.
                        rate = processed_seconds / wall_elapsed
                        if len(self._progress_samples) >= 6:
                            first_time, first_done = self._progress_samples[0]
                            last_time, last_done = self._progress_samples[-1]
                            window_elapsed = max(0.01, last_time - first_time)
                            window_rate = max(0.0, (last_done - first_done) / window_elapsed)
                            if window_rate > 0:
                                rate = (rate * 0.70) + (window_rate * 0.30)
                        remaining = max(0.0, total_duration - processed_seconds)
                        if wall_elapsed >= 4.0 and processed_seconds >= 1.0 and rate > 0.001:
                            eta_seconds = remaining / rate
                            eta = format_eta(eta_seconds)
                            self._last_eta = eta
                        else:
                            eta = self._last_eta
                        clip_percent = min(99, max(0, int(fraction * 100)))
                        stage = (
                            f"Clip {clip_index}/{clip_total} · Rendering {clip_percent}% · "
                            f"Batch {percent}%"
                        )
                        self.progressDetails.emit(percent, stage, eta)
                        self.progressMetrics.emit({
                            "batch_percent": percent,
                            "clip_index": clip_index,
                            "clip_total": clip_total,
                            "clip_percent": clip_percent,
                            "completed": clip_index - 1,
                            "eta": eta,
                            "stage": f"Rendering clip {clip_index} of {clip_total}",
                            "processed_seconds": processed_seconds,
                            "total_seconds": total_duration,
                        })
                    except ValueError:
                        pass
            return_code = process.wait()
        finally:
            if process.poll() is None:
                self._stop_process(process)
            try:
                if process.stdout:
                    process.stdout.close()
            except OSError:
                pass
            self._active_process = None
        return return_code, tail

    def run(self) -> None:
        ffmpeg = find_binary("ffmpeg")
        if not ffmpeg:
            self.failed.emit("FFmpeg was not found. Add FFmpeg to PATH or configure CLIPI_FFMPEG_BIN.")
            return
        ffprobe = find_binary("ffprobe")
        if not ffprobe:
            self.failed.emit("FFprobe is required to validate exported clips. Check PATH or CLIPI_FFMPEG_BIN.")
            return
        if not Path(self.source_path).is_file():
            self.failed.emit("The original source video is no longer available.")
            return

        exported: list[str] = []
        caption_path: str | None = None
        self._started_at = time.monotonic()
        try:
            output_dir = Path(self.output_folder)
            output_dir.mkdir(parents=True, exist_ok=True)
            source_info = probe_media(self.source_path)
            source_size = (int(source_info["width"]), int(source_info["height"]))
            total_duration = sum(max(0.05, float(item["end"]) - float(item["start"])) for item in self.candidates)
            total_duration = max(total_duration, 0.05)
            completed_duration = 0.0
            # Job metadata stays in local AppData. The selected export folder is
            # reserved for final MP4s; all intermediate renders and caption files
            # live in a short-lived hidden staging directory on the same volume.
            self._workspace = create_batch_workspace(output_dir)
            workspace = self._workspace
            manifest_path = workspace.manifest_path
            migrated_manifest = migrate_legacy_manifest(output_dir, workspace.state_dir)
            manifest = {
                "version": 3, "job_id": workspace.job_id,
                "source": self.source_path,
                "requested": len(self.candidates), "completed": [],
                "current": None, "status": "running", "updated_at": time.time(),
                "storage": "local_appdata_and_hidden_staging",
                "previous_manifest": str(migrated_manifest) if migrated_manifest else None,
                "options": {
                    "aspect_ratio": self.aspect_ratio, "resolution": self.resolution,
                    "framing": self.mode, "audio_enhance": self.audio_enhance,
                    "burn_captions": self.burn_captions, "video_enhance": self.video_enhance,
                    "quality_crf": self.quality_crf,
                },
            }
            def save_manifest(status: str = "running") -> None:
                manifest["status"] = status
                manifest["updated_at"] = time.time()
                temporary_manifest = manifest_path.with_suffix(".json.tmp")
                try:
                    temporary_manifest.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
                    temporary_manifest.replace(manifest_path)
                except OSError:
                    pass
            save_manifest()
            qsv_available = self._available_qsv(ffmpeg)
            # The vertical Blur Fill graph composites two scaled streams. Use the
            # predictable CPU path for this graph until the target Arc driver has
            # passed a visual regression test; Smart Crop can still use QSV.
            use_qsv_for_batch = qsv_available and self.mode == "smart_crop"
            if use_qsv_for_batch:
                self.statusChanged.emit("Intel Quick Sync detected · hardware encoding enabled for Smart Crop")
            elif qsv_available and self.mode == "blur_fill":
                self.statusChanged.emit("Blur Fill compatibility mode · rendering with high-quality CPU to prevent green-frame artifacts")
            else:
                self.statusChanged.emit("Hardware encoder unavailable · using high-quality CPU encoding")
            if self.video_enhance:
                active = []
                if self.video_profile.get("denoise"):
                    active.append("denoise")
                if self.video_profile.get("color", True):
                    active.append("colour")
                if self.video_profile.get("sharpen", True):
                    active.append("detail sharpen")
                self.statusChanged.emit("Local video enhancement · " + (", ".join(active) or "custom profile"))
            if self.audio_enhance:
                active_audio = []
                if self.audio_profile.get("noise_reduction", True):
                    active_audio.append("noise reduction")
                if self.audio_profile.get("voice_clarity", True):
                    active_audio.append("voice clarity")
                if self.audio_profile.get("loudness_balance", True):
                    active_audio.append("dynamic loudness + compression")
                self.statusChanged.emit(
                    "Local audio enhancement · " + (", ".join(active_audio) or "limiting only")
                )

            for index, candidate in enumerate(self.candidates, 1):
                if self._cancel_requested:
                    if exported:
                        self.partialCompleted.emit(exported)
                    save_manifest("cancelled")
                    self.failed.emit("Export was cancelled by the user.")
                    return
                current_batch_percent = min(99, int(completed_duration / total_duration * 100))
                self.progressMetrics.emit({
                    "batch_percent": current_batch_percent,
                    "clip_index": index,
                    "clip_total": len(self.candidates),
                    "clip_percent": 0,
                    "completed": len(exported),
                    "eta": self._last_eta,
                    "stage": f"Preparing clip {index}/{len(self.candidates)}",
                    "processed_seconds": completed_duration,
                    "total_seconds": total_duration,
                })
                start = float(candidate["start"])
                duration = max(0.05, float(candidate["end"]) - start)
                stamp = format_time(start, milliseconds=False).replace(":", "-")
                output_path = output_dir / f"Clipi_{index:03d}_{stamp}.mp4"
                suffix = 2
                while output_path.exists():
                    output_path = output_dir / f"Clipi_{index:03d}_{stamp}_{suffix:02d}.mp4"
                    suffix += 1
                # Render to a temporary file and publish it only after FFprobe
                # validation. A cancelled/failed export never leaves a broken MP4
                # with a final-looking filename.
                fd, temp_name = tempfile.mkstemp(
                    prefix=f".{output_path.stem}_", suffix=".partial.mp4", dir=str(output_dir)
                )
                os.close(fd)
                temp_output_path = Path(temp_name)
                temp_output_path.unlink(missing_ok=True)
                manifest["current"] = {
                    "index": index, "start": start, "end": start + duration,
                    "temporary_output": str(temp_output_path),
                }
                save_manifest()

                focus_track = None
                clip_mode = self.mode
                if self.mode == "smart_crop":
                    self.statusChanged.emit(f"Smart focus scan · clip {index} of {len(self.candidates)}")
                    focus_track = analyze_focus_track(
                        self.source_path, start, start + duration,
                        speech_segments=candidate.get("captions") or self.speech_segments,
                        audio_samples=self.audio_samples,
                        person_model_path=self.person_model_path,
                    )
                    if focus_track:
                        source_size = (int(focus_track["width"]), int(focus_track["height"]))
                        focus_summary = focus_track.get("method", "center fallback")
                        if focus_track.get("speech_guided_samples"):
                            focus_summary += f" · speech-guided {focus_track['speech_guided_samples']} sample(s)"
                        upscale = crop_upscale_factor(focus_track, self.resolution)
                        if self.aspect_ratio == "9:16" and focus_track.get("crop_width_pixels_9_16"):
                            focus_summary += (
                                f" · {focus_track.get('crop_width_pixels_9_16', 0)} source crop px · "
                                f"{upscale:.2f}× output enlargement"
                            )
                        self.statusChanged.emit(
                            f"Local focus tracking · {focus_summary} · clip {index} of {len(self.candidates)}"
                        )
                    else:
                        # The user explicitly selected Smart Focus Crop. If tracking
                        # cannot find a subject, the filter builder uses a stable
                        # center crop from probed source dimensions instead of silently
                        # switching to Blur Fill.
                        self.statusChanged.emit(
                            "Subject tracking unavailable · applying a stable center crop as selected."
                        )
                        center_upscale = estimate_center_crop_upscale(
                            source_size, self.aspect_ratio, self.resolution
                        )
                        if center_upscale > 1.45:
                            self.statusChanged.emit(
                                f"Center Crop is active · this source needs about {center_upscale:.2f}× enlargement; "
                                "fine detail may look softer. Choose 720p or a higher-resolution source for a sharper crop."
                            )
                    if focus_track and crop_quality_warning_needed(focus_track, self.aspect_ratio, self.resolution):
                        # Keep the requested crop mode. Warn about the real pixel
                        # budget rather than silently exporting a blurred full frame.
                        upscale = crop_upscale_factor(focus_track, self.resolution)
                        self.statusChanged.emit(
                            f"Smart Crop is active · this source needs about {upscale:.2f}× enlargement; "
                            "the output keeps the selected dimensions, but fine detail may look softer. "
                            "Choose 720p or a higher-resolution source for a sharper crop."
                        )

                if self._cancel_requested:
                    temp_output_path.unlink(missing_ok=True)
                    if exported:
                        self.partialCompleted.emit(exported)
                    save_manifest("cancelled")
                    self.failed.emit("Export was cancelled by the user.")
                    return

                caption_path = write_ass_subtitles(
                    candidate, workspace.staging_dir, self.resolution,
                    text_overlays=self.text_overlays,
                    burn_captions=self.burn_captions,
                    aspect_ratio=self.aspect_ratio,
                )
                # Use QSV only when focus analysis returned a crop track. A plain
                # center-crop fallback stays on the predictable software encoder.
                encoders = ["h264_qsv", "libx264"] if (use_qsv_for_batch and clip_mode == "smart_crop" and focus_track) else ["libx264"]
                success = False
                last_error = ""
                for encoder in encoders:
                    self.statusChanged.emit(
                        f"Rendering clip {index} of {len(self.candidates)} · {encoder} · {output_path.name}"
                    )
                    command = build_clip_export_command(
                        ffmpeg, self.source_path, candidate, str(temp_output_path),
                        self.aspect_ratio, self.resolution, clip_mode,
                        focus_track, source_size, self.audio_enhance, encoder, caption_path,
                        self.audio_profile, self.video_enhance, self.video_profile,
                        self.watermark_region, self.quality_crf,
                    )
                    return_code, tail = self._run_command(
                        command, duration, completed_duration, total_duration, index, len(self.candidates)
                    )
                    error_text = "\n".join(tail).lower()
                    if return_code != 0 and caption_path and ("no such filter" in error_text or "libass" in error_text or "subtitles" in error_text):
                        temp_output_path.unlink(missing_ok=True)
                        self.statusChanged.emit("Caption renderer unavailable · retrying this clip without burned captions")
                        Path(caption_path).unlink(missing_ok=True)
                        caption_path = None
                        command = build_clip_export_command(
                            ffmpeg, self.source_path, candidate, str(temp_output_path),
                            self.aspect_ratio, self.resolution, clip_mode,
                            focus_track, source_size, self.audio_enhance, encoder, None,
                            self.audio_profile, self.video_enhance, self.video_profile,
                            self.watermark_region, self.quality_crf,
                        )
                        return_code, tail = self._run_command(
                            command, duration, completed_duration, total_duration, index, len(self.candidates)
                        )
                    if self._cancel_requested:
                        temp_output_path.unlink(missing_ok=True)
                        if caption_path:
                            Path(caption_path).unlink(missing_ok=True)
                        if exported:
                            self.partialCompleted.emit(exported)
                        save_manifest("cancelled")
                        self.failed.emit("Export was cancelled by the user.")
                        return
                    try:
                        if return_code != 0 or not temp_output_path.is_file() or temp_output_path.stat().st_size == 0:
                            detail = "\n".join(tail[-12:]) or f"FFmpeg exited with code {return_code}."
                            raise RuntimeError(detail)
                        self._validate_output(ffprobe, temp_output_path, duration)
                        publish_without_overwrite(temp_output_path, output_path)
                        success = True
                        break
                    except Exception as exc:
                        last_error = str(exc)
                        temp_output_path.unlink(missing_ok=True)
                        if encoder == "h264_qsv":
                            use_qsv_for_batch = False
                            self.statusChanged.emit("Intel Quick Sync could not initialize this export · retrying with CPU quality mode")
                            continue
                        raise RuntimeError(f"Failed to render {output_path.name}.\n{last_error}") from exc

                if not success:
                    temp_output_path.unlink(missing_ok=True)
                    raise RuntimeError(f"Failed to render {output_path.name}.\n{last_error or 'No encoder completed the export.'}")
                if caption_path:
                    Path(caption_path).unlink(missing_ok=True)
                exported.append(str(output_path))
                manifest["completed"].append({"index": index, "path": str(output_path), "start": start, "end": start + duration})
                manifest["current"] = None
                save_manifest()
                completed_duration += duration
                batch_percent = min(99, int(completed_duration / total_duration * 100))
                self.progressChanged.emit(batch_percent)
                self.progressMetrics.emit({
                    "batch_percent": batch_percent,
                    "clip_index": index,
                    "clip_total": len(self.candidates),
                    "clip_percent": 100,
                    "completed": index,
                    "eta": self._last_eta,
                    "stage": "Clip completed · preparing next Reel",
                    "processed_seconds": completed_duration,
                    "total_seconds": total_duration,
                })
                self.statusChanged.emit(
                    f"Completed {index}/{len(self.candidates)} Reels · batch {batch_percent}% · "
                    f"{len(exported)} file(s) safely saved"
                )

            self.progressChanged.emit(100)
            self.progressDetails.emit(100, "Export complete", "00:00")
            self.progressMetrics.emit({
                "batch_percent": 100, "clip_index": len(self.candidates),
                "clip_total": len(self.candidates), "clip_percent": 100,
                "completed": len(self.candidates), "eta": "00:00",
                "stage": "Export complete", "processed_seconds": total_duration,
                "total_seconds": total_duration,
            })
            save_manifest("completed")
            self.statusChanged.emit(f"Export complete · {len(exported)} clip(s) saved locally")
            self.completed.emit(exported)
        except Exception as exc:
            if 'temp_output_path' in locals():
                temp_output_path.unlink(missing_ok=True)
            if caption_path:
                Path(caption_path).unlink(missing_ok=True)
            if exported:
                self.partialCompleted.emit(exported)
            try:
                save_manifest("failed")
            except Exception:
                pass
            self.failed.emit(str(exc))
        finally:
            cleanup_batch_staging(self._workspace)
