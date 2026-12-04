"""Fast, local-only analysis helpers for Clipi's AI Reels workflow.

This module uses lightweight visual/audio signals to rank moments. It does not
claim to be a trained semantic highlight model. Optional speech transcription
is supported only from a user-selected local faster-whisper model directory.
Original media is read in place and never uploaded or copied to a cloud service.
"""
from __future__ import annotations

import math
import os
import json
import hashlib
import subprocess
import tempfile
import shutil
from bisect import bisect_left, bisect_right
from pathlib import Path
from typing import Any, Callable

from clipi.core import find_binary, probe_media

ProgressCallback = Callable[[int, str], None]
CancelCallback = Callable[[], bool]


def _whisper_model_identity(model_path: str = "") -> str:
    """Return a stable local identity for the selected faster-whisper model.

    A directory path alone is not enough: users can replace model files in
    place.  Include the metadata of the files that define the model so stale
    transcripts are not silently reused after a model update.
    """
    if not str(model_path or "").strip():
        return "none"
    try:
        model_dir = Path(model_path).expanduser().resolve()
        if not model_dir.is_dir():
            return f"missing:{model_dir}"
        signature_parts = [str(model_dir)]
        names = (
            "model.bin", "config.json", "vocabulary.json", "vocabulary.txt",
            "tokenizer.json", "preprocessor_config.json", "added_tokens.json",
        )
        for name in names:
            candidate = model_dir / name
            if candidate.is_file():
                stat = candidate.stat()
                signature_parts.append(f"{name}:{stat.st_size}:{stat.st_mtime_ns}")
        signature = "|".join(signature_parts)
        return hashlib.sha256(signature.encode("utf-8", errors="replace")).hexdigest()
    except OSError:
        return f"unavailable:{Path(model_path).expanduser()}"


def _analysis_cache_path(video_path: str, language: str = "auto") -> Path:
    source = Path(video_path).expanduser().resolve()
    stat = source.stat()
    language_key = str(language or "auto").strip().lower()
    signature = f"{source}|{stat.st_size}|{stat.st_mtime_ns}|clipi-analysis-v2|{language_key}"
    digest = hashlib.sha256(signature.encode("utf-8", errors="replace")).hexdigest()
    if os.name == "nt":
        root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        cache_dir = root / "Clipi" / "cache"
    else:
        cache_dir = Path.home() / ".cache" / "clipi"
    return cache_dir / f"analysis_{digest}.json"


def _load_analysis_cache(
    video_path: str,
    language: str = "auto",
    whisper_model_path: str = "",
) -> dict[str, Any] | None:
    try:
        path = _analysis_cache_path(video_path, language)
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("version") == 2:
            expected_model = _whisper_model_identity(whisper_model_path)
            cached_model = str(data.get("transcription_model_id") or "legacy-unknown")
            if data.get("transcript") and cached_model != expected_model:
                # Visual/audio analysis remains reusable, but transcript text
                # must be regenerated when the selected local model changes.
                data["transcript"] = []
                data["transcription_status"] = "Selected Whisper model changed · transcript will be regenerated locally"
                data["transcription_cache_invalidated"] = True
            data["cache_hit"] = True
            return data
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        pass
    return None


def _save_analysis_cache(
    video_path: str,
    result: dict[str, Any],
    language: str = "auto",
    whisper_model_path: str = "",
) -> None:
    try:
        path = _analysis_cache_path(video_path, language)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = dict(result)
        payload["version"] = 2
        payload["transcription_model_id"] = _whisper_model_identity(whisper_model_path)
        payload.pop("cache_hit", None)
        payload.pop("transcription_cache_invalidated", None)
        temporary = path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        temporary.replace(path)
    except (OSError, TypeError, ValueError):
        pass


def _emit(progress: ProgressCallback | None, value: int, stage: str) -> None:
    if progress:
        progress(max(0, min(100, int(value))), stage)


def _cancelled(cancel: CancelCallback | None) -> bool:
    return bool(cancel and cancel())


def _analyze_video_frames(
    video_path: str,
    duration: float,
    progress: ProgressCallback | None,
    cancel: CancelCallback | None,
) -> tuple[list[dict[str, float]], list[dict[str, float]]]:
    """Sample downscaled frames and estimate cuts, motion, faces and image quality."""
    try:
        import cv2
        import numpy as np
    except Exception as exc:
        raise RuntimeError("OpenCV is required for fast local video analysis.") from exc

    capture = cv2.VideoCapture(str(video_path))
    if not capture.isOpened():
        raise RuntimeError("OpenCV could not open this video. Check its local codec support.")

    try:
        fps = float(capture.get(cv2.CAP_PROP_FPS) or 30.0)
        frame_count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
        if duration <= 0 and fps > 0 and frame_count > 0:
            duration = frame_count / fps
        # Sampling rate adapts to source length. Frames are reduced to 320px wide.
        interval = 0.25 if duration <= 300 else (0.5 if duration <= 1800 else 1.0)
        if duration > 3 * 3600:
            interval = 2.0
        if duration > 10 * 3600:
            # 20-hour streams still need broad temporal coverage for 300 Reels,
            # but decoding every two seconds would waste substantial time. Five
            # second sampling keeps ~6 visual observations per 30-second clip.
            interval = 5.0
        sample_count = max(1, int(math.ceil(max(duration, 0.1) / interval)))
        frame_step = max(1, int(round(fps * interval)))
        small_width = 320
        cascade = None
        try:
            cascade_file = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
            detector = cv2.CascadeClassifier(cascade_file)
            if not detector.empty():
                cascade = detector
        except Exception:
            cascade = None

        samples: list[dict[str, float]] = []
        cuts: list[dict[str, float]] = []
        previous_hist = None
        previous_gray = None
        last_cut = 0.0
        for index in range(sample_count):
            if _cancelled(cancel):
                raise InterruptedError("Analysis cancelled.")
            timestamp = min(max(0.0, index * interval), max(0.0, duration - 0.001))
            if index > 0:
                for _skip in range(max(0, frame_step - 1)):
                    if not capture.grab():
                        break
            ok, frame = capture.read()
            if not ok or frame is None:
                _emit(progress, 8 + int(40 * (index + 1) / sample_count), "Scanning video frames")
                continue
            height, width = frame.shape[:2]
            scale = min(1.0, small_width / max(1, width))
            resized = cv2.resize(
                frame,
                (max(2, int(width * scale)), max(2, int(height * scale))),
                interpolation=cv2.INTER_AREA,
            )
            hsv = cv2.cvtColor(resized, cv2.COLOR_BGR2HSV)
            hist = cv2.calcHist([hsv], [0, 1], None, [16, 16], [0, 180, 0, 256])
            cv2.normalize(hist, hist)
            gray = cv2.cvtColor(resized, cv2.COLOR_BGR2GRAY)

            cut_score = 0.0
            motion_score = 0.0
            if previous_hist is not None:
                cut_score = float(cv2.compareHist(previous_hist, hist, cv2.HISTCMP_BHATTACHARYYA))
                delta = cv2.absdiff(gray, previous_gray)
                motion_score = float(np.mean(delta))
                if cut_score >= 0.43 and timestamp - last_cut >= 0.65:
                    cuts.append({"time": timestamp, "score": cut_score})
                    last_cut = timestamp
            previous_hist = hist
            previous_gray = gray

            face_score = 0.0
            if cascade is not None and index % max(1, int(round(1.0 / interval))) == 0:
                try:
                    faces = cascade.detectMultiScale(gray, scaleFactor=1.12, minNeighbors=4, minSize=(18, 18))
                    if len(faces):
                        face_score = min(1.0, max((int(w) * int(h)) for _x, _y, w, h in faces) / max(1, gray.shape[0] * gray.shape[1]) * 12.0)
                except Exception:
                    face_score = 0.0

            brightness = float(np.mean(gray))
            sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
            exposure = max(0.0, 1.0 - abs(brightness - 128.0) / 150.0)
            sharp = min(1.0, sharpness / 180.0)
            quality = max(0.0, min(1.0, 0.58 * exposure + 0.42 * sharp))
            samples.append({
                "time": timestamp,
                "cut": cut_score,
                "motion": motion_score,
                "face": face_score,
                "quality": quality,
            })
            _emit(progress, 8 + int(40 * (index + 1) / sample_count), "Scanning video frames")

        scene_points = [0.0] + [float(item["time"]) for item in cuts] + [max(0.0, duration)]
        scenes: list[dict[str, float]] = []
        start = 0.0
        for point in scene_points[1:]:
            end = max(start, min(float(duration), point))
            if end - start >= 0.45:
                scenes.append({"start": round(start, 3), "end": round(end, 3), "duration": round(end - start, 3)})
                start = end
        if duration - start >= 0.1:
            scenes.append({"start": round(start, 3), "end": round(duration, 3), "duration": round(duration - start, 3)})
        if not scenes and duration > 0:
            scenes = [{"start": 0.0, "end": float(duration), "duration": float(duration)}]
        return scenes, samples
    finally:
        capture.release()


def _analyze_audio_activity(
    video_path: str,
    duration: float,
    has_audio: bool,
    progress: ProgressCallback | None,
    cancel: CancelCallback | None,
) -> list[dict[str, float]]:
    """Decode mono 8 kHz PCM to a pipe and calculate local RMS activity per second."""
    if not has_audio:
        _emit(progress, 70, "No audio stream found")
        return []
    ffmpeg = find_binary("ffmpeg")
    if not ffmpeg:
        _emit(progress, 70, "Audio scan skipped · FFmpeg unavailable")
        return []

    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    command = [
        ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-i", str(video_path),
        "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "pipe:1",
    ]
    try:
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=flags)
    except OSError:
        _emit(progress, 70, "Audio scan skipped · decoder unavailable")
        return []

    samples: list[dict[str, float]] = []
    try:
        import numpy as np
        block_samples = 4000  # half-second windows at 8 kHz
        block_bytes = block_samples * 2
        index = 0
        assert process.stdout is not None
        while True:
            if _cancelled(cancel):
                process.terminate()
                raise InterruptedError("Analysis cancelled.")
            raw = process.stdout.read(block_bytes)
            if not raw:
                break
            pcm = np.frombuffer(raw[: len(raw) - (len(raw) % 2)], dtype=np.int16).astype(np.float32)
            if not pcm.size:
                continue
            normalized = pcm / 32768.0
            rms = float(np.sqrt(np.mean(normalized * normalized)))
            db = 20.0 * math.log10(max(rms, 1e-7))
            zero_cross = float(np.mean(np.abs(np.diff(np.signbit(normalized))))) if normalized.size > 1 else 0.0
            samples.append({
                "time": index * 0.5,
                "rms_db": db,
                "active": 1.0 if db > -45.0 else 0.0,
                "voice_like": 1.0 if db > -42.0 and 0.015 <= zero_cross <= 0.28 else 0.0,
            })
            index += 1
            if duration > 0:
                _emit(progress, 52 + int(17 * min(1.0, (index * 0.5) / duration)), "Analyzing audio activity")
        return_code = process.wait(timeout=30)
        if return_code not in (0, None):
            return samples
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=4)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=4)
    _emit(progress, 70, "Audio activity analysis complete")
    return samples


def _transcribe_local(
    video_path: str,
    model_path: str,
    progress: ProgressCallback | None,
    cancel: CancelCallback | None,
    language: str = "auto",
) -> tuple[list[dict[str, Any]], str]:
    """Transcribe speech locally, with audio checks and recovery passes."""
    if not model_path:
        return [], "No local speech model is selected. Use Auto Caption to install the speech engine and Base model."
    model_dir = Path(model_path).expanduser()
    if not model_dir.is_dir() or not (model_dir / "model.bin").is_file() or not (model_dir / "config.json").is_file():
        return [], "The selected local speech model folder is missing or incomplete. Open Settings and select the folder containing model.bin and config.json."
    from clipi.speech_runtime import speech_python, stream_speech_helper
    python = speech_python()
    if python is None:
        return [], "The local faster-whisper speech engine is not installed. Press Auto Caption + Animate to install it."

    ffmpeg = find_binary("ffmpeg")
    if not ffmpeg:
        return [], "FFmpeg is required for local speech transcription. Install FFmpeg and restart Clipi."

    temp_paths: list[Path] = []
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    try:
        media_info = probe_media(video_path)
        if not media_info.get("has_audio"):
            return [], "No audio stream was found in this video. Import a video that contains spoken audio."

        duration_seconds = float(media_info.get("duration", 0.0) or 0.0)
        if duration_seconds >= 3600.0:
            # Long streams are split into short WAV chunks so faster-whisper never
            # needs to decode a 5–20 hour waveform into one huge in-memory array.
            # The model is loaded once by the helper and reused for every chunk.
            chunk_seconds = 300

            def extract_audio_chunks(normalize: bool = False) -> Path:
                chunk_dir = Path(tempfile.mkdtemp(prefix="clipi_asr_chunks_"))
                temp_paths.append(chunk_dir)
                output_pattern = chunk_dir / "chunk_%05d.wav"
                command = [
                    ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
                    "-i", str(video_path), "-map", "0:a:0", "-vn", "-ac", "1", "-ar", "16000",
                ]
                if normalize:
                    command += ["-af", "loudnorm=I=-18:TP=-2:LRA=11"]
                else:
                    command += ["-af", "aresample=async=1:first_pts=0"]
                command += [
                    "-c:a", "pcm_s16le", "-f", "segment",
                    "-segment_time", str(chunk_seconds), "-reset_timestamps", "1",
                    "-segment_format", "wav", str(output_pattern),
                ]
                timeout = max(3600, int(duration_seconds * 2.5))
                result = subprocess.run(
                    command, capture_output=True, text=True, timeout=timeout,
                    check=False, creationflags=flags,
                )
                if result.returncode != 0:
                    detail = (result.stderr or "").strip().splitlines()[-1:] or ["unknown FFmpeg error"]
                    raise RuntimeError("Chunked audio extraction failed: " + detail[0])
                chunks = sorted(chunk_dir.glob("chunk_*.wav"))
                if not chunks:
                    raise RuntimeError("FFmpeg did not create any speech-analysis audio chunks.")
                return chunk_dir

            if _cancelled(cancel):
                raise InterruptedError("Analysis cancelled.")
            _emit(progress, 73, "Splitting long source audio into local speech chunks")
            chunk_dir = extract_audio_chunks(normalize=False)
            _emit(progress, 77, "Recognizing long-video speech in memory-safe chunks")
            payload = stream_speech_helper(
                python, "transcribe-chunks", str(chunk_dir), str(model_dir),
                "--language", str(language or "auto"), "--chunk-seconds", str(chunk_seconds),
                cancel=cancel,
                progress=lambda value, stage: _emit(progress, max(73, min(98, int(value))), stage),
            )
            output = list(payload.get("segments") or [])
            detected_language = str(payload.get("language") or "auto")
            fallback_chunks = int(payload.get("fallback_chunks", 0) or 0)
            if not output:
                if _cancelled(cancel):
                    raise InterruptedError("Analysis cancelled.")
                _emit(progress, 82, "No words found in long-video chunks · retrying normalized audio")
                normalized_dir = extract_audio_chunks(normalize=True)
                retry_payload = stream_speech_helper(
                    python, "transcribe-chunks", str(normalized_dir), str(model_dir),
                    "--language", str(language or "auto"), "--chunk-seconds", str(chunk_seconds),
                    cancel=cancel,
                    progress=lambda value, stage: _emit(progress, max(82, min(98, int(value))), "Audio recovery · " + stage),
                )
                output = list(retry_payload.get("segments") or [])
                detected_language = str(retry_payload.get("language") or detected_language)
                fallback_chunks += int(retry_payload.get("fallback_chunks", 0) or 0)
                if output:
                    return output, (
                        f"Chunked local transcription complete · {len(output)} speech segment(s) · language: {detected_language} · "
                        "normalized-audio recovery used"
                    )
            if output:
                detail = f"Chunked local transcription complete · {len(output)} speech segment(s) · language: {detected_language}"
                if fallback_chunks:
                    detail += f" · VAD fallback used in {fallback_chunks} chunk(s)"
                return output, detail
            return [], (
                "Audio was split and analyzed locally in short chunks, but Whisper could not recognize clear words. "
                "Try selecting English/Bengali explicitly or use a clearer source audio."
            )

        def extract_audio(normalize: bool = False) -> Path:
            with tempfile.NamedTemporaryFile(prefix="clipi_asr_", suffix=".wav", delete=False) as handle:
                path = Path(handle.name)
            temp_paths.append(path)
            command = [
                ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
                "-i", str(video_path), "-map", "0:a:0", "-vn", "-ac", "1", "-ar", "16000",
                "-af", "loudnorm=I=-18:TP=-2:LRA=11" if normalize else "aresample=async=1:first_pts=0",
                "-c:a", "pcm_s16le", str(path),
            ]
            result = subprocess.run(command, capture_output=True, text=True, timeout=3600, check=False, creationflags=flags)
            if result.returncode != 0:
                detail = (result.stderr or "").strip().splitlines()[-1:] or ["unknown FFmpeg error"]
                raise RuntimeError("Audio extraction failed: " + detail[0])
            if not path.is_file() or path.stat().st_size <= 44:
                raise RuntimeError("FFmpeg extracted an empty audio track.")
            return path

        if _cancelled(cancel):
            raise InterruptedError("Analysis cancelled.")
        _emit(progress, 73, "Extracting the source audio locally")
        audio_path = extract_audio(normalize=False)
        _emit(progress, 77, "Recognizing speech with the local Whisper model")
        payload = stream_speech_helper(
            python, "transcribe", str(audio_path), str(model_dir), "--language", str(language or "auto"),
            cancel=cancel,
            progress=lambda value, stage: _emit(progress, max(73, min(98, int(value))), stage),
        )
        output = list(payload.get("segments") or [])
        attempts = list(payload.get("attempts") or [])
        detected_language = str(payload.get("language") or "auto")
        normalized_retry = False

        # Quiet or heavily compressed source audio can fall below Whisper's
        # speech/VAD thresholds. Retry a locally normalized temporary WAV once.
        if not output:
            if _cancelled(cancel):
                raise InterruptedError("Analysis cancelled.")
            _emit(progress, 82, "No words yet · retrying with locally normalized audio")
            normalized_path = extract_audio(normalize=True)
            retry_payload = stream_speech_helper(
                python, "transcribe", str(normalized_path), str(model_dir), "--language", str(language or "auto"),
                cancel=cancel,
                progress=lambda value, stage: _emit(progress, max(82, min(98, int(value))), "Audio recovery · " + stage),
            )
            output = list(retry_payload.get("segments") or [])
            attempts.extend(retry_payload.get("attempts") or [])
            detected_language = str(retry_payload.get("language") or detected_language)
            normalized_retry = bool(output)

        if output:
            detail = f"Local transcription complete · {len(output)} speech segment(s) · language: {detected_language}"
            if normalized_retry:
                detail += " · recovered after audio normalization"
            elif len(attempts) > 1:
                detail += " · VAD fallback used"
            return output, detail

        return [], (
            "Audio stream found, but Whisper could not recognize clear words after VAD, no-VAD and normalized-audio retries. "
            "Try selecting the spoken language (English/Bengali), check that the video is not muted, or use a clearer source audio."
        )
    except InterruptedError:
        raise
    except Exception as exc:
        return [], f"Local speech transcription failed · {exc}"
    finally:
        for temp_path in temp_paths:
            try:
                if temp_path.is_dir():
                    shutil.rmtree(temp_path, ignore_errors=True)
                else:
                    temp_path.unlink(missing_ok=True)
            except OSError:
                pass


def analyze_local_video(
    video_path: str,
    progress: ProgressCallback | None = None,
    cancel: CancelCallback | None = None,
    whisper_model_path: str = "",
    transcribe: bool = False,
    language: str = "auto",
) -> dict[str, Any]:
    """Run local visual + audio analysis and optional local-only speech recognition."""
    if _cancelled(cancel):
        raise InterruptedError("Analysis cancelled.")
    _emit(progress, 2, "Reading video metadata")
    info = probe_media(video_path)
    cached = _load_analysis_cache(video_path, language, whisper_model_path)
    if cached:
        _emit(progress, 90, "Loading cached visual and audio analysis")
        cached["media_info"] = info
        transcript = list(cached.get("transcript") or [])
        if transcribe and not transcript:
            transcript, status = _transcribe_local(video_path, whisper_model_path, progress, cancel, language)
            cached["transcript"] = transcript
            cached["transcription_status"] = status
            _save_analysis_cache(video_path, cached, language, whisper_model_path)
        elif transcript:
            cached["transcription_status"] = f"Loaded local transcript · {len(transcript)} speech segment(s)"
        elif not transcribe:
            cached["transcription_status"] = "Cached audio activity · captions require a local speech model"
        cached["cache_hit"] = True
        _emit(progress, 100, "Cached analysis ready")
        return cached

    duration = float(info.get("duration", 0.0))
    _emit(progress, 6, "Preparing local video scan")
    scenes, visual_samples = _analyze_video_frames(video_path, duration, progress, cancel)
    _emit(progress, 50, "Scene and motion signals ready")
    audio_samples = _analyze_audio_activity(video_path, duration, bool(info.get("has_audio")), progress, cancel)
    transcript: list[dict[str, Any]] = []
    if transcribe:
        transcript, transcription_status = _transcribe_local(video_path, whisper_model_path, progress, cancel, language)
    else:
        transcription_status = "Audio activity analyzed · captions require a local speech model"
    _emit(progress, 94, "Scoring highlight candidates")
    result = {
        "media_info": info,
        "scenes": scenes,
        "visual_samples": visual_samples,
        "audio_samples": audio_samples,
        "transcript": transcript,
        "transcription_status": transcription_status,
        "analysis_mode": "local visual + audio signals",
        "transcription_model_id": _whisper_model_identity(whisper_model_path),
        "cache_hit": False,
    }
    _save_analysis_cache(video_path, result, language, whisper_model_path)
    _emit(progress, 100, "Analysis complete")
    return result


def _mean(values: list[float], default: float = 0.0) -> float:
    return sum(values) / len(values) if values else default


def rank_clip_candidates(
    analysis: dict[str, Any],
    target_seconds: float = 20.0,
    requested_count: int = 5,
    min_seconds: float = 10.0,
    max_seconds: float = 60.0,
    cancel: CancelCallback | None = None,
    semantic_model_path: str = "",
) -> list[dict[str, Any]]:
    """Rank non-overlapping candidate windows using transparent local signal scores."""
    info = analysis.get("media_info", {})
    duration = float(info.get("duration", 0.0))
    if duration <= 0:
        return []
    target = max(float(min_seconds), min(float(max_seconds), float(target_seconds)))
    target = min(target, duration)
    requested_count = max(1, min(300, int(requested_count)))
    # The analysis samples are time ordered. Keep parallel timestamp arrays so
    # each candidate only inspects the samples inside its own window. The former
    # implementation rescanned every sample for every possible clip, which made
    # the button appear frozen on long recordings even though the work was valid.
    visual = sorted(list(analysis.get("visual_samples") or []), key=lambda item: float(item.get("time", 0.0)))
    audio = sorted(list(analysis.get("audio_samples") or []), key=lambda item: float(item.get("time", 0.0)))
    scenes = sorted(list(analysis.get("scenes") or []), key=lambda item: float(item.get("start", 0.0)))
    transcript = sorted(list(analysis.get("transcript") or []), key=lambda item: float(item.get("start", 0.0)))
    visual_times = [float(item.get("time", 0.0)) for item in visual]
    audio_times = [float(item.get("time", 0.0)) for item in audio]
    scene_starts = [float(item.get("start", 0.0)) for item in scenes]
    scene_ends = sorted(float(item.get("end", 0.0)) for item in scenes)
    transcript_starts = [float(item.get("start", 0.0)) for item in transcript]

    if duration <= target + 0.05:
        starts = [0.0]
    else:
        stride = max(2.0, min(target * 0.30, 8.0))
        starts = [float(value) for value in []]
        current = 0.0
        while current + min(target, duration) <= duration + 0.05:
            starts.append(round(current, 3))
            current += stride
        starts.extend(float(scene.get("start", 0.0)) for scene in scenes if 0 <= float(scene.get("start", 0.0)) < duration)
        starts = sorted(set(max(0.0, min(duration - target, value)) for value in starts))

    raw: list[dict[str, Any]] = []
    for start in starts:
        if _cancelled(cancel):
            raise InterruptedError("Highlight candidate generation cancelled.")
        end = min(duration, start + target)
        minimum_candidate = min(5.0, target * 0.45, duration)
        if end - start < minimum_candidate:
            continue
        visual_left = bisect_left(visual_times, start)
        visual_right = bisect_right(visual_times, end)
        audio_left = bisect_left(audio_times, start)
        audio_right = bisect_right(audio_times, end)
        visual_window = visual[visual_left:visual_right]
        audio_window = audio[audio_left:audio_right]
        motion = min(1.0, _mean([float(x.get("motion", 0.0)) for x in visual_window]) / 28.0)
        cuts = sum(1 for x in visual_window if float(x.get("cut", 0.0)) >= 0.43)
        cut_score = min(1.0, cuts / max(2.0, (end - start) / 8.0))
        face_values = [float(x.get("face", 0.0)) for x in visual_window]
        face = min(1.0, _mean(face_values) * 2.0) if face_values else 0.0
        audio_active = _mean([float(x.get("active", 0.0)) for x in audio_window]) if audio_window else 0.0
        voice_like = _mean([float(x.get("voice_like", 0.0)) for x in audio_window]) if audio_window else 0.0
        quality = _mean([float(x.get("quality", 0.0)) for x in visual_window], 0.5)
        transcript_right = bisect_left(transcript_starts, end)
        # Whisper segments are normally non-overlapping; include one preceding
        # segment to catch a sentence that starts just before this clip window.
        transcript_left = max(0, bisect_left(transcript_starts, start) - 1)
        speech_segments = [
            item for item in transcript[transcript_left:transcript_right]
            if float(item.get("end", 0.0)) > start
        ]
        speech_score = min(1.0, len(speech_segments) / max(1.0, (end - start) / 8.0)) if transcript else 0.0
        score = 100.0 * (
            0.22 * motion + 0.14 * cut_score + 0.18 * face +
            0.16 * audio_active + 0.15 * quality + 0.15 * max(voice_like, speech_score)
        )
        labels = []
        if face >= 0.12:
            labels.append("Face Detected")
        if motion >= 0.30:
            labels.append("Action")
        if cut_score >= 0.25:
            labels.append("Dynamic Scenes")
        if audio_active >= 0.35:
            labels.append("Audio Active")
        if speech_segments:
            labels.append("Speech / Captions")
        if not labels:
            labels.append("Visual Moment")
        scene_count = max(0, bisect_left(scene_starts, end) - bisect_right(scene_ends, start))
        raw.append({
            "start": round(start, 3), "end": round(end, 3),
            "duration": round(end - start, 3), "score": round(score, 1),
            "scene_count": scene_count, "highlights": labels,
            "captions": speech_segments,
            "signals": {
                "motion": round(motion, 3), "scene_changes": cuts,
                "face_presence": round(face, 3), "audio_activity": round(audio_active, 3),
                "voice_activity": round(voice_like, 3), "visual_quality": round(quality, 3),
            },
        })

    if semantic_model_path and raw:
        if _cancelled(cancel):
            raise InterruptedError("Highlight candidate generation cancelled.")
        from clipi.semantic_highlights import classify_transcript_windows
        # Classify a broad, bounded pool before final selection so transcript
        # meaning can change which candidates win. A cap keeps long recordings
        # practical even when users request hundreds of Reels.
        semantic_pool_size = min(120, max(20, requested_count * 4))
        semantic_pool = sorted(raw, key=lambda item: item["score"], reverse=True)[:semantic_pool_size]
        transcript_texts = [
            " ".join(str(segment.get("text", "")).strip() for segment in item.get("captions", []) if str(segment.get("text", "")).strip())
            for item in semantic_pool
        ]
        indexes = [index for index, text in enumerate(transcript_texts) if text]
        if indexes:
            semantic_results = classify_transcript_windows(
                [transcript_texts[index] for index in indexes], semantic_model_path,
                cancel=cancel,
            )
            for index, semantic in zip(indexes, semantic_results):
                item = semantic_pool[index]
                semantic_score = max(0.0, min(1.0, float(semantic.get("score", 0.0))))
                item["signals"]["semantic_relevance"] = round(semantic_score, 3)
                item["semantic_label"] = str(semantic.get("label", ""))
                item["semantic_labels"] = dict(semantic.get("labels") or {})
                # Blend text meaning with visual/audio evidence; semantic text
                # alone never dominates the original audiovisual quality score.
                item["score"] = round(0.75 * float(item["score"]) + 25.0 * semantic_score, 1)
                if item["semantic_label"]:
                    item["highlights"].append(f"Semantic: {item['semantic_label']}")

    raw.sort(key=lambda item: item["score"], reverse=True)
    selected: list[dict[str, Any]] = []
    for item in raw:
        if _cancelled(cancel):
            raise InterruptedError("Highlight candidate generation cancelled.")
        overlap = False
        for chosen in selected:
            intersection = max(0.0, min(item["end"], chosen["end"]) - max(item["start"], chosen["start"]))
            if intersection / max(0.1, min(item["duration"], chosen["duration"])) > 0.22:
                overlap = True
                break
        if not overlap:
            selected.append(item)
        if len(selected) >= requested_count:
            break

    selected.sort(key=lambda item: item["start"])
    for index, item in enumerate(selected, 1):
        item["id"] = index
        item["title"] = f"Highlight {index:02d}"
    return selected


def transcribe_local_video(
    video_path: str,
    model_path: str,
    progress: ProgressCallback | None = None,
    cancel: CancelCallback | None = None,
    language: str = "auto",
) -> tuple[list[dict[str, Any]], str]:
    """Public fast path for speech-only transcription without full video analysis."""
    return _transcribe_local(video_path, model_path, progress, cancel, language)
