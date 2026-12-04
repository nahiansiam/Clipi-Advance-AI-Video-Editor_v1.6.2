"""Pure multi-track timeline model and FFmpeg command construction."""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from clipi.core import find_binary, probe_media

TRACK_KINDS = ("video", "audio", "text")


def default_timeline_tracks(source_path: str | None = None, duration: float = 0.0, has_audio: bool = True) -> list[dict[str, Any]]:
    tracks: list[dict[str, Any]] = [
        {"id": "V1", "name": "Video 1", "kind": "video", "muted": False, "clips": []},
        {"id": "A1", "name": "Audio 1", "kind": "audio", "muted": False, "clips": []},
        {"id": "T1", "name": "Text 1", "kind": "text", "muted": False, "clips": []},
    ]
    if source_path and duration > 0:
        tracks[0]["clips"].append({
            "id": "clip_v1_1", "kind": "video", "path": str(Path(source_path).expanduser().resolve()),
            "label": Path(source_path).name, "start": 0.0, "media_in": 0.0,
            "duration": float(duration), "has_audio": bool(has_audio),
            "include_audio": bool(has_audio), "volume": 1.0,
        })
    return tracks


def normalize_timeline_tracks(tracks: Any) -> list[dict[str, Any]]:
    if not isinstance(tracks, list):
        return default_timeline_tracks()
    cleaned: list[dict[str, Any]] = []
    seen_track_ids: set[str] = set()
    seen_clip_ids: set[str] = set()
    for track_index, raw_track in enumerate(tracks[:24], 1):
        if not isinstance(raw_track, dict):
            continue
        kind = str(raw_track.get("kind", "video")).lower()
        if kind not in TRACK_KINDS:
            continue
        track_id = str(raw_track.get("id") or f"{kind[0].upper()}{track_index}")[:32]
        if track_id in seen_track_ids:
            track_id = f"{track_id}_{track_index}"
        seen_track_ids.add(track_id)
        clips: list[dict[str, Any]] = []
        for clip_index, raw_clip in enumerate(raw_track.get("clips", [])[:500], 1):
            if not isinstance(raw_clip, dict):
                continue
            clip_kind = str(raw_clip.get("kind", kind)).lower()
            if clip_kind != kind:
                continue
            try:
                start = max(0.0, float(raw_clip.get("start", 0.0)))
                media_in = max(0.0, float(raw_clip.get("media_in", 0.0)))
                duration = max(0.05, min(24 * 3600.0, float(raw_clip.get("duration", 0.0))))
                volume = max(0.0, min(2.0, float(raw_clip.get("volume", 1.0))))
                if not all(math.isfinite(value) for value in (start, media_in, duration, volume)):
                    continue
            except (TypeError, ValueError):
                continue
            clip_id = str(raw_clip.get("id") or f"{track_id}_clip_{clip_index}")[:64]
            if clip_id in seen_clip_ids:
                clip_id = f"{clip_id}_{clip_index}"
            seen_clip_ids.add(clip_id)
            clip = dict(raw_clip)
            clip.update({
                "id": clip_id, "kind": kind, "start": round(start, 4),
                "media_in": round(media_in, 4), "duration": round(duration, 4),
                "volume": round(volume, 4), "label": str(raw_clip.get("label") or raw_clip.get("text") or "Clip")[:160],
            })
            if kind in ("video", "audio"):
                clip["path"] = str(raw_clip.get("path") or "")
                clip["include_audio"] = bool(raw_clip.get("include_audio", kind == "audio"))
            else:
                clip["text"] = str(raw_clip.get("text") or "")[:5000]
                clip["style"] = str(raw_clip.get("style") or "Clean Minimal")
                clip["animation_effect"] = str(raw_clip.get("animation_effect") or "fade_in")
                try:
                    clip["animation_intensity"] = max(0.2, min(1.5, float(raw_clip.get("animation_intensity", 1.0))))
                except (TypeError, ValueError):
                    clip["animation_intensity"] = 1.0
                try:
                    clip["animation_duration_ms"] = max(100, min(3000, int(raw_clip.get("animation_duration_ms", 450))))
                except (TypeError, ValueError):
                    clip["animation_duration_ms"] = 450
                clip["position"] = str(raw_clip.get("position") or "Bottom")
                clip["animation"] = str(raw_clip.get("animation") or "Fade In")
                clip["font"] = str(raw_clip.get("font") or "Segoe UI")
                try:
                    clip["font_size"] = max(12, min(180, int(raw_clip.get("font_size", 56))))
                except (TypeError, ValueError):
                    clip["font_size"] = 56
                clip["color"] = str(raw_clip.get("color") or "#FFFFFF")[:16]
            clips.append(clip)
        cleaned.append({
            "id": track_id,
            "name": str(raw_track.get("name") or f"{kind.title()} {track_index}")[:80],
            "kind": kind,
            "muted": bool(raw_track.get("muted", False)),
            "clips": sorted(clips, key=lambda item: (item["start"], item["id"])),
        })
    for kind in TRACK_KINDS:
        if not any(track["kind"] == kind for track in cleaned):
            index = 1 + sum(1 for track in cleaned if track["kind"] == kind)
            cleaned.append({"id": f"{kind[0].upper()}{index}", "name": f"{kind.title()} {index}", "kind": kind, "muted": False, "clips": []})
    return cleaned


def timeline_duration(tracks: list[dict[str, Any]]) -> float:
    """Return the full editable timeline extent, including muted tracks.

    Muting is a playback/export state, not a destructive edit, so the timeline
    ruler continues to reflect every clip.  Use ``timeline_export_duration``
    when calculating the duration of a rendered file.
    """
    latest = 0.0
    for track in normalize_timeline_tracks(tracks):
        for clip in track["clips"]:
            latest = max(latest, float(clip["start"]) + float(clip["duration"]))
    return latest


def timeline_export_duration(tracks: list[dict[str, Any]]) -> float:
    """Return the end of the last clip on an enabled (unmuted) track.

    Muted tracks must not extend a rendered file with otherwise empty frames.
    The editable ruler still uses :func:`timeline_duration` so unmuting a track
    restores its full timeline position without moving any clips.
    """
    latest = 0.0
    for track in normalize_timeline_tracks(tracks):
        if track["muted"]:
            continue
        for clip in track["clips"]:
            latest = max(latest, float(clip["start"]) + float(clip["duration"]))
    return latest


def timeline_text_overlays(tracks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result = []
    for track in normalize_timeline_tracks(tracks):
        if track["kind"] != "text" or track["muted"]:
            continue
        for clip in track["clips"]:
            if not clip.get("text", "").strip():
                continue
            result.append({
                "id": clip["id"], "text": clip["text"], "start": clip["start"],
                "end": clip["start"] + clip["duration"], "style": clip["style"],
                "position": clip["position"], "animation": clip["animation"],
                "animation_effect": clip["animation_effect"],
                "animation_intensity": clip["animation_intensity"],
                "animation_duration_ms": clip["animation_duration_ms"],
                "font": clip["font"], "font_size": clip["font_size"], "color": clip["color"],
                "words": list(clip.get("words") or []),
            })
    return result


def sync_transcript_text_clips(
    tracks: Any,
    previous_transcript_overlays: list[dict[str, Any]] | None,
    current_transcript_overlays: list[dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    """Replace transcript-derived timeline text clips without touching manual titles.

    Explicit source markers handle projects saved by v1.6.1+.  Exact timing/text
    signatures also migrate older v1.6.0 transcript clips that predate markers.
    """
    cleaned = normalize_timeline_tracks(tracks)
    previous = [item for item in (previous_transcript_overlays or []) if isinstance(item, dict)]
    current = [item for item in (current_transcript_overlays or []) if isinstance(item, dict)]

    def signature(item: dict[str, Any], *, clip: bool = False) -> tuple[float, float, str] | None:
        try:
            start = float(item.get("start", 0.0) or 0.0)
            end = (
                start + float(item.get("duration", 0.0) or 0.0)
                if clip else float(item.get("end", start + 1.0) or start + 1.0)
            )
            if not math.isfinite(start) or not math.isfinite(end):
                return None
            return (round(start, 2), round(end, 2), str(item.get("text", "")).strip().casefold())
        except (TypeError, ValueError, OverflowError):
            return None

    previous_signatures = {value for item in previous if (value := signature(item)) is not None}
    previous_ids = {str(item.get("id")) for item in previous if item.get("id") is not None}
    for track in cleaned:
        if track["kind"] != "text":
            continue
        kept = []
        for clip in track["clips"]:
            marked = str(clip.get("source", "")) == "transcript"
            linked = clip.get("source_overlay_id") is not None and str(clip.get("source_overlay_id")) in previous_ids
            clip_signature = signature(clip, clip=True)
            # Only unmarked legacy clips are eligible for signature-based
            # migration.  Explicitly manual titles must never be deleted even
            # when their wording and timing happen to match a transcript row.
            legacy_match = (
                not clip.get("source")
                and clip_signature is not None
                and clip_signature in previous_signatures
            )
            if not (marked or linked or legacy_match):
                kept.append(clip)
        track["clips"] = kept

    text_track = next((track for track in cleaned if track["kind"] == "text"), None)
    if text_track is None:
        index = 1 + sum(1 for track in cleaned if track["kind"] == "text")
        text_track = {"id": f"T{index}", "name": f"Text {index}", "kind": "text", "muted": False, "clips": []}
        cleaned.append(text_track)

    used_ids = {str(clip["id"]) for track in cleaned for clip in track["clips"]}
    for index, overlay in enumerate(current, 1):
        text = str(overlay.get("text", "")).strip()
        if not text:
            continue
        try:
            start = max(0.0, float(overlay.get("start", 0.0) or 0.0))
            end = max(start + 0.05, float(overlay.get("end", start + 1.0) or start + 1.0))
            if not math.isfinite(start) or not math.isfinite(end):
                continue
        except (TypeError, ValueError, OverflowError):
            continue
        overlay_id = str(overlay.get("id", index))
        clip_id = f"transcript_{overlay_id}"[:64]
        if clip_id in used_ids:
            clip_id = f"{clip_id}_{index}"[:64]
        used_ids.add(clip_id)
        text_track["clips"].append({
            "id": clip_id, "kind": "text", "source": "transcript",
            "source_overlay_id": overlay_id, "label": text.replace("\n", " ")[:80],
            "text": text, "start": start, "media_in": 0.0, "duration": end - start,
            "style": str(overlay.get("style", "Clean Minimal")),
            "position": str(overlay.get("position", "Bottom")),
            "animation": str(overlay.get("animation", "Fade In")),
            "animation_effect": str(overlay.get("animation_effect", "fade_in")),
            "animation_intensity": overlay.get("animation_intensity", 1.0),
            "animation_duration_ms": overlay.get("animation_duration_ms", 450),
            "font": str(overlay.get("font", "Segoe UI")),
            "font_size": overlay.get("font_size", 56),
            "color": str(overlay.get("color", "#FFFFFF")),
            "words": list(overlay.get("words") or []),
        })
    return normalize_timeline_tracks(cleaned)


def _filter_path(path: str | Path) -> str:
    return str(Path(path).resolve()).replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'").replace(",", "\\,")


def build_timeline_export_command(
    ffmpeg: str,
    tracks: list[dict[str, Any]],
    output_path: str,
    aspect_ratio: str = "16:9",
    resolution: str = "1080p",
    subtitle_path: str | None = None,
    quality_crf: int = 18,
) -> list[str]:
    tracks = normalize_timeline_tracks(tracks)
    duration = timeline_export_duration(tracks)
    if duration <= 0:
        raise ValueError("The timeline is empty. Add at least one video clip before exporting.")
    ratios = {"9:16": (9, 16), "16:9": (16, 9), "1:1": (1, 1), "4:5": (4, 5)}
    if aspect_ratio not in ratios:
        raise ValueError("Unsupported timeline aspect ratio.")
    if resolution not in ("720p", "1080p"):
        raise ValueError("Unsupported timeline output resolution.")
    short_side = 720 if resolution == "720p" else 1080
    rw, rh = ratios[aspect_ratio]
    if rw >= rh:
        height = short_side
        width = int(round(height * rw / rh / 2) * 2)
    else:
        width = short_side
        height = int(round(width * rh / rw / 2) * 2)
    fps = 30
    clips: list[tuple[dict[str, Any], dict[str, Any], int, bool, bool]] = []
    for track_index, track in enumerate(tracks):
        if track["muted"]:
            continue
        for clip in track["clips"]:
            if track["kind"] == "text":
                continue
            path = Path(clip.get("path", "")).expanduser()
            if not path.is_file():
                raise FileNotFoundError(f"Timeline media is missing: {path}")
            info = probe_media(str(path))
            has_video = str(info.get("width", "Unknown")).isdigit() and str(info.get("height", "Unknown")).isdigit()
            has_audio = bool(info.get("has_audio"))
            if track["kind"] == "video" and not has_video:
                raise ValueError(f"A video track clip has no video stream: {path.name}")
            if track["kind"] == "audio" and not has_audio:
                raise ValueError(f"An audio track clip has no audio stream: {path.name}")
            if clip["media_in"] + clip["duration"] > float(info.get("duration", 0.0)) + 0.1:
                raise ValueError(f"The selected trim range exceeds the source duration: {path.name}")
            clips.append((track, clip, track_index, has_video, has_audio))
    video_clips = [item for item in clips if item[0]["kind"] == "video"]
    if not video_clips:
        raise ValueError("At least one video clip is required on a video track.")

    command = [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i", f"color=c=black:s={width}x{height}:r={fps}:d={duration:.3f}"]
    input_records = []
    for track, clip, track_index, has_video, has_audio in clips:
        command += ["-i", str(Path(clip["path"]).expanduser().resolve())]
        input_records.append((track, clip, track_index, has_video, has_audio, len(input_records) + 1))

    graph: list[str] = []
    current_video = "base0"
    graph.append(f"[0:v]format=yuv420p[{current_video}]")
    for number, (track, clip, _track_index, _has_video, _has_audio, input_index) in enumerate(
        [record for record in input_records if record[0]["kind"] == "video"], 1
    ):
        source_label = f"vclip{number}"
        next_label = f"base{number}"
        start = float(clip["start"])
        end = start + float(clip["duration"])
        graph.append(
            f"[{input_index}:v:0]trim=start={clip['media_in']:.4f}:duration={clip['duration']:.4f},"
            f"setpts=PTS-STARTPTS+{start:.4f}/TB,scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,fps={fps},format=yuv420p[{source_label}]"
        )
        graph.append(
            f"[{current_video}][{source_label}]overlay=0:0:enable='between(t,{start:.4f},{end:.4f})':"
            f"eof_action=pass:shortest=0[{next_label}]"
        )
        current_video = next_label

    audio_labels: list[str] = []
    audio_number = 0
    for track, clip, _track_index, _has_video, has_audio, input_index in input_records:
        if not has_audio:
            continue
        if track["kind"] == "video" and not clip.get("include_audio", True):
            continue
        audio_number += 1
        label = f"aclip{audio_number}"
        delay_ms = int(round(float(clip["start"]) * 1000))
        volume = float(clip.get("volume", 1.0))
        graph.append(
            f"[{input_index}:a:0]atrim=start={clip['media_in']:.4f}:duration={clip['duration']:.4f},"
            f"asetpts=PTS-STARTPTS,volume={volume:.4f},adelay={delay_ms}|{delay_ms},"
            f"apad=pad_dur={duration:.4f},atrim=duration={duration:.4f}[{label}]"
        )
        audio_labels.append(f"[{label}]")

    if audio_labels:
        graph.append("".join(audio_labels) + f"amix=inputs={len(audio_labels)}:duration=longest:dropout_transition=0,atrim=duration={duration:.4f}[aout]")
    if subtitle_path:
        graph.append(f"[{current_video}]subtitles='{_filter_path(subtitle_path)}'[vout]")
    else:
        graph.append(f"[{current_video}]null[vout]")

    command += ["-filter_complex", ";".join(graph), "-map", "[vout]"]
    if audio_labels:
        command += ["-map", "[aout]"]
    quality = max(14, min(30, int(quality_crf)))
    command += [
        "-t", f"{duration:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-crf", str(quality),
        "-pix_fmt", "yuv420p",
    ]
    if audio_labels:
        command += ["-c:a", "aac", "-b:a", "256k"]
    else:
        command += ["-an"]
    command += ["-movflags", "+faststart", "-progress", "pipe:1", "-nostats", str(Path(output_path))]
    return command


