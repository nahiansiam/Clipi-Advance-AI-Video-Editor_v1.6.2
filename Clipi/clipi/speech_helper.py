"""Small subprocess entry point for local model download and transcription."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path



def _patch_pyav_metadata_errors_compat(av_module=None) -> bool:
    """Adapt faster-whisper 1.2.x to PyAV 19, which removed metadata_errors.

    The shim is deliberately narrow: it removes only the obsolete keyword and
    forwards every other argument unchanged to the original av.open function.
    Newer faster-whisper releases can drop this workaround without changing the
    transcription pipeline.
    """
    if av_module is None:
        import av as av_module
    try:
        major = int(str(av_module.__version__).split(".", 1)[0])
    except (AttributeError, TypeError, ValueError):
        return False
    if major < 19:
        return False
    original_open = av_module.open
    if getattr(original_open, "_clipi_pyav_compat", False):
        return True

    def compatible_open(*args, **kwargs):
        kwargs.pop("metadata_errors", None)
        return original_open(*args, **kwargs)

    compatible_open._clipi_pyav_compat = True
    compatible_open.__name__ = getattr(original_open, "__name__", "open")
    av_module.open = compatible_open
    return True

def _transcribe_with_fallback(model, audio_path: str, language: str | None):
    """Run a VAD-tolerant pass, then retry without VAD if speech was filtered out.

    Faster-Whisper returns a lazy segment generator, so it must be fully consumed
    before deciding whether the second pass is needed.
    """
    attempts = []
    options = {
        "beam_size": 3,
        "word_timestamps": True,
        "condition_on_previous_text": False,
        "temperature": 0.0,
    }
    try:
        segments, info = model.transcribe(
            audio_path,
            language=language,
            vad_filter=True,
            vad_parameters={
                "threshold": 0.35,
                "min_speech_duration_ms": 100,
                "min_silence_duration_ms": 450,
                "speech_pad_ms": 350,
            },
            **options,
        )
        first = list(segments)
        attempts.append("VAD-assisted")
    except Exception as exc:
        first = []
        info = None
        attempts.append(f"VAD pass failed: {exc}")

    if first:
        return first, info, attempts

    try:
        segments, retry_info = model.transcribe(
            audio_path,
            language=language,
            vad_filter=False,
            **options,
        )
        second = list(segments)
        attempts.append("VAD-disabled fallback")
        return second, retry_info or info, attempts
    except Exception as exc:
        attempts.append(f"VAD-disabled fallback failed: {exc}")
        if info is not None:
            return [], info, attempts
        raise RuntimeError("Speech recognition failed on both normal and fallback passes: " + "; ".join(attempts)) from exc


def main() -> int:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="mode", required=True)
    download = sub.add_parser("download")
    download.add_argument("destination")
    download.add_argument("--model", default="base", choices=("base", "small"))
    transcribe = sub.add_parser("transcribe")
    transcribe.add_argument("audio")
    transcribe.add_argument("model_dir")
    transcribe.add_argument("--language", default="auto")
    chunked = sub.add_parser("transcribe-chunks")
    chunked.add_argument("audio_dir")
    chunked.add_argument("model_dir")
    chunked.add_argument("--language", default="auto")
    chunked.add_argument("--chunk-seconds", type=int, default=300)
    args = parser.parse_args()

    if args.mode == "download":
        from huggingface_hub import snapshot_download
        repo = f"Systran/faster-whisper-{args.model}"
        target = Path(args.destination)
        target.mkdir(parents=True, exist_ok=True)
        print(json.dumps({"type": "status", "message": f"Downloading {args.model.title()} speech model locally…"}), flush=True)
        snapshot_download(repo_id=repo, local_dir=str(target), allow_patterns=["*.json", "*.bin", "*.txt"])
        if not (target / "model.bin").is_file() or not (target / "config.json").is_file():
            raise RuntimeError("The downloaded speech model is incomplete (model.bin/config.json missing).")
        print(json.dumps({"type": "done", "path": str(target.resolve())}), flush=True)
        return 0

    # PyAV 19 removed the metadata_errors keyword while released faster-whisper
    # versions may still pass it. Patch av.open before importing the ASR module.
    import av
    _patch_pyav_metadata_errors_compat(av)
    from faster_whisper import WhisperModel
    audio = Path(args.audio) if args.mode == "transcribe" else Path(args.audio_dir)
    model_dir = Path(args.model_dir)
    if args.mode == "transcribe" and not audio.is_file():
        raise FileNotFoundError(f"Audio file not found: {audio}")
    if args.mode == "transcribe-chunks" and not audio.is_dir():
        raise FileNotFoundError(f"Audio chunk folder not found: {audio}")
    if not (model_dir / "model.bin").is_file() or not (model_dir / "config.json").is_file():
        raise RuntimeError("The selected local speech model is incomplete.")
    print(json.dumps({"type": "status", "message": "Loading local speech model…"}), flush=True)
    model = WhisperModel(str(model_dir), device="cpu", compute_type="int8", local_files_only=True)
    language = None if args.language.lower() in ("", "auto", "detect") else args.language

    if args.mode == "transcribe-chunks":
        audio_dir = Path(args.audio_dir)
        chunk_files = sorted(audio_dir.glob("chunk_*.wav"))
        if not chunk_files:
            raise FileNotFoundError(f"No chunk_*.wav files were found in {audio_dir}")
        chunk_seconds = max(1, int(args.chunk_seconds))
        output = []
        detected_language = None
        fallback_chunks = 0
        for index, chunk_path in enumerate(chunk_files):
            segments, info, attempts = _transcribe_with_fallback(model, str(chunk_path), language)
            detected_language = detected_language or getattr(info, "language", None)
            if len(attempts) > 1:
                fallback_chunks += 1
            offset = index * chunk_seconds
            for segment in segments:
                words = []
                for word in (getattr(segment, "words", None) or []):
                    words.append({
                        "start": float(word.start) + offset,
                        "end": float(word.end) + offset,
                        "word": str(word.word),
                    })
                text = str(segment.text).strip()
                if text:
                    output.append({
                        "start": float(segment.start) + offset,
                        "end": float(segment.end) + offset,
                        "text": text, "words": words,
                    })
            progress = min(98, 5 + int(90 * (index + 1) / len(chunk_files)))
            print(json.dumps({
                "type": "progress", "progress": progress,
                "message": f"Transcribing local audio chunk {index + 1}/{len(chunk_files)}…",
            }), flush=True)
        print(json.dumps({
            "type": "done", "language": detected_language, "segments": output,
            "fallback_chunks": fallback_chunks, "chunk_count": len(chunk_files),
        }), flush=True)
        return 0

    segments, info, attempts = _transcribe_with_fallback(model, str(audio), language)
    output = []
    duration = max(0.1, float(getattr(info, "duration", 0.0) or 0.1))
    for segment in segments:
        words = []
        for word in (getattr(segment, "words", None) or []):
            words.append({"start": float(word.start), "end": float(word.end), "word": str(word.word)})
        text = str(segment.text).strip()
        if text:
            output.append({"start": float(segment.start), "end": float(segment.end), "text": text, "words": words})
        progress = min(98, 5 + int(90 * min(1.0, float(segment.end) / duration)))
        print(json.dumps({"type": "progress", "progress": progress, "message": "Transcribing speech locally…"}), flush=True)
    print(json.dumps({
        "type": "done",
        "language": getattr(info, "language", None),
        "segments": output,
        "attempts": attempts,
        "fallback_used": len(attempts) > 1,
    }), flush=True)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"Clipi speech task error: {exc}", file=sys.stderr, flush=True)
        raise
