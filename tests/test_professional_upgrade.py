from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "installer_src"))

from clipi.file_safety import publish_without_overwrite
from clipi.project_manager import latest_recovery, read_autosave, remove_autosave, save_autosave
from clipi.proxy import create_proxy, proxy_is_valid, proxy_path_for
from clipi.subtitle_tools import parse_srt, serialize_srt
from clipi.timeline_model import (
    build_timeline_export_command, default_timeline_tracks,
    normalize_timeline_tracks, timeline_duration, timeline_export_duration, timeline_text_overlays,
    sync_transcript_text_clips,
)
from clipi.core import find_binary, probe_media
from clipi.subtitles import write_ass_subtitles, _overlay_override
from installer_core import InstallError, MANIFEST_NAME, uninstall_application, validate_install_location


def _make_video(path: Path, seconds: float = 3.0, size: str = "640x360") -> Path:
    ffmpeg = find_binary("ffmpeg")
    if not ffmpeg:
        pytest.skip("FFmpeg is not installed in this test environment")
    result = subprocess.run(
        [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
         "-f", "lavfi", "-i", f"testsrc2=size={size}:rate=30:duration={seconds}",
         "-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=48000:duration={seconds}",
         "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-shortest", str(path)],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
    return path


def test_autosave_is_atomic_and_recoverable(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    source = tmp_path / "source.mp4"
    source.write_bytes(b"local source")
    snapshot = {"source_video": str(source), "in_point": 1.25, "text_overlays": [{"text": "Hello"}]}
    path = save_autosave(snapshot, str(source), None)
    assert path.is_file()
    loaded = read_autosave(path)
    assert loaded["in_point"] == 1.25
    latest = latest_recovery()
    assert latest is not None and latest[0] == path
    remove_autosave(path)
    assert latest_recovery() is None


def test_autosave_ignores_missing_original_media(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    path = save_autosave({"source_video": str(tmp_path / "missing.mp4")}, str(tmp_path / "missing.mp4"))
    assert read_autosave(path) is None
    assert latest_recovery() is None


def test_timeline_normalization_clamps_values_and_preserves_track_types(tmp_path):
    source = tmp_path / "clip.mp4"
    tracks = normalize_timeline_tracks([
        {"id": "V1", "name": "Video 1", "kind": "video", "clips": [
            {"id": "v1", "kind": "video", "path": str(source), "start": -3, "media_in": -1, "duration": 2, "volume": 9},
        ]},
        {"id": "T1", "name": "Text 1", "kind": "text", "clips": [
            {"id": "t1", "kind": "text", "text": "Caption", "start": 1, "duration": 2, "animation_intensity": 9},
        ]},
    ])
    video = next(track for track in tracks if track["kind"] == "video")["clips"][0]
    text = next(track for track in tracks if track["kind"] == "text")["clips"][0]
    assert video["start"] == 0
    assert video["media_in"] == 0
    assert video["volume"] == 2
    assert text["animation_intensity"] == 1.5
    assert timeline_duration(tracks) == 3
    text_overlay = timeline_text_overlays(tracks)[0]
    assert text_overlay["text"] == "Caption"
    assert text_overlay["animation_effect"] == "fade_in"
    assert text_overlay["animation_intensity"] == 1.5
    assert text_overlay["words"] == []
    assert any(track["kind"] == "audio" for track in tracks)


def test_transcript_sync_updates_generated_clips_and_preserves_manual_titles():
    tracks = default_timeline_tracks()
    tracks[2]["clips"] = [
        {
            "id": "transcript_1", "kind": "text", "source": "transcript",
            "source_overlay_id": "1", "text": "Old caption", "label": "Old caption",
            "start": 1.0, "duration": 1.0,
        },
        {
            "id": "manual_1", "kind": "text", "source": "manual",
            "text": "My own title", "label": "My own title", "start": 4.0, "duration": 2.0,
        },
    ]
    previous = [{"id": 1, "source": "transcript", "text": "Old caption", "start": 1.0, "end": 2.0}]
    current = [{
        "id": 2, "source": "transcript", "text": "Corrected caption", "start": 1.25, "end": 2.5,
        "style": "Karaoke", "animation": "Pop In", "font": "Impact", "font_size": 62,
    }]
    updated = sync_transcript_text_clips(tracks, previous, current)
    text_clips = next(track for track in updated if track["kind"] == "text")["clips"]
    assert len(text_clips) == 2
    transcript = next(clip for clip in text_clips if clip.get("source") == "transcript")
    manual = next(clip for clip in text_clips if clip["id"] == "manual_1")
    assert transcript["text"] == "Corrected caption"
    assert transcript["start"] == 1.25
    assert transcript["duration"] == 1.25
    assert transcript["style"] == "Karaoke"
    assert manual["text"] == "My own title"
    transcript["words"] = [{"text": "Corrected", "start": 1.25, "end": 2.5}]
    reloaded_overlays = timeline_text_overlays(updated[:2] + [{**updated[2], "clips": [transcript, manual]}])
    assert reloaded_overlays[0]["words"][0]["text"] == "Corrected"


def test_transcript_sync_migrates_legacy_unmarked_caption_clips():
    tracks = default_timeline_tracks()
    tracks[2]["clips"].append({
        "id": "legacy_caption", "kind": "text", "text": "Old caption",
        "label": "Old caption", "start": 1.0, "duration": 1.0,
    })
    previous = [{"id": 5, "source": "transcript", "text": "Old caption", "start": 1.0, "end": 2.0}]
    updated = sync_transcript_text_clips(
        tracks, previous,
        [{"id": 6, "source": "transcript", "text": "New caption", "start": 1.1, "end": 2.1}],
    )
    text_clips = next(track for track in updated if track["kind"] == "text")["clips"]
    assert len(text_clips) == 1
    assert text_clips[0]["text"] == "New caption"
    assert text_clips[0]["source"] == "transcript"


def test_transcript_sync_never_removes_explicit_manual_title_on_signature_match():
    tracks = default_timeline_tracks()
    tracks[2]["clips"].append({
        "id": "manual_same", "kind": "text", "source": "manual",
        "text": "Same words", "label": "Same words", "start": 1.0, "duration": 1.0,
    })
    updated = sync_transcript_text_clips(
        tracks,
        [{"id": 1, "text": "Same words", "start": 1.0, "end": 2.0}],
        [{"id": 2, "text": "New caption", "start": 3.0, "end": 4.0}],
    )
    clips = next(track for track in updated if track["kind"] == "text")["clips"]
    assert any(item["id"] == "manual_same" and item["text"] == "Same words" for item in clips)
    assert any(item.get("source") == "transcript" and item["text"] == "New caption" for item in clips)


def test_muted_tracks_do_not_extend_export_duration_but_remain_on_editable_ruler(tmp_path):
    source = tmp_path / "source.mp4"
    source.write_bytes(b"placeholder")
    tracks = default_timeline_tracks(str(source), 2.0, False)
    tracks[1]["clips"].append({
        "id": "muted_audio", "kind": "audio", "path": str(source),
        "label": "Muted audio", "start": 0.0, "media_in": 0.0,
        "duration": 5.0, "include_audio": True,
    })
    tracks[1]["muted"] = True
    assert timeline_duration(tracks) == 5.0
    assert timeline_export_duration(tracks) == 2.0


def test_timeline_export_command_uses_selected_quality_crf(tmp_path):
    source = _make_video(tmp_path / "quality_source.mp4", 2.0)
    tracks = default_timeline_tracks(str(source), 2.0, True)
    command = build_timeline_export_command(
        "ffmpeg", tracks, str(tmp_path / "quality.mp4"), "16:9", "720p",
        quality_crf=24,
    )
    crf_index = command.index("-crf")
    assert command[crf_index + 1] == "24"


def test_timeline_export_quality_crf_is_clamped(tmp_path):
    source = _make_video(tmp_path / "quality_clamp_source.mp4", 2.0)
    tracks = default_timeline_tracks(str(source), 2.0, True)
    command = build_timeline_export_command(
        "ffmpeg", tracks, str(tmp_path / "quality_clamp_output.mp4"), "16:9", "720p",
        quality_crf=99,
    )
    crf_index = command.index("-crf")
    assert command[crf_index + 1] == "30"


def test_muted_audio_does_not_extend_actual_timeline_render(tmp_path):
    ffmpeg = find_binary("ffmpeg")
    if not ffmpeg:
        pytest.skip("FFmpeg is not installed in this test environment")
    source = _make_video(tmp_path / "source_muted.mp4", 2.0)
    extra_audio = tmp_path / "long_audio.wav"
    result = subprocess.run(
        [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi",
         "-i", "sine=frequency=550:sample_rate=48000:duration=5", "-c:a", "pcm_s16le", str(extra_audio)],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
    info = probe_media(str(source))
    tracks = default_timeline_tracks(str(source), float(info["duration"]), bool(info["has_audio"]))
    tracks[0]["clips"][0]["include_audio"] = False
    tracks[1]["clips"].append({
        "id": "long_muted_audio", "kind": "audio", "path": str(extra_audio),
        "label": "Muted long audio", "start": 0.0, "media_in": 0.0,
        "duration": 5.0, "include_audio": True,
    })
    tracks[1]["muted"] = True
    output = tmp_path / "muted_track_export.mp4"
    command = build_timeline_export_command(ffmpeg, tracks, str(output), "16:9", "720p")
    rendered = subprocess.run(command, capture_output=True, text=True, check=False)
    assert rendered.returncode == 0, rendered.stderr[-2000:]
    result_info = probe_media(str(output))
    assert abs(float(result_info["duration"]) - 2.0) < 0.2
    assert result_info["has_audio"] is False


def test_multitrack_ffmpeg_export_renders_video_audio_and_text(tmp_path):
    ffmpeg = find_binary("ffmpeg")
    if not ffmpeg:
        pytest.skip("FFmpeg is not installed in this test environment")
    source = _make_video(tmp_path / "source.mp4", 3.0)
    audio = tmp_path / "extra.wav"
    result = subprocess.run(
        [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi",
         "-i", "sine=frequency=880:sample_rate=48000:duration=1.5", "-c:a", "pcm_s16le", str(audio)],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
    info = probe_media(str(source))
    tracks = default_timeline_tracks(str(source), 2.5, bool(info["has_audio"]))
    tracks[0]["clips"][0]["duration"] = 2.5
    tracks[0]["clips"][0]["include_audio"] = False
    tracks[1]["clips"].append({
        "id": "audio_extra", "kind": "audio", "path": str(audio), "label": "Music bed",
        "start": 0.5, "media_in": 0, "duration": 1.5, "volume": 0.45,
    })
    tracks[2]["clips"].append({
        "id": "title_1", "kind": "text", "label": "Clipi title", "text": "Clipi Timeline",
        "start": 0.2, "duration": 1.8, "style": "Clean Minimal", "position": "Bottom",
        "animation": "Zoom In", "animation_effect": "zoom_in", "animation_intensity": 1.2,
        "font": "Arial", "font_size": 38, "color": "#FFFFFF",
    })
    assert timeline_duration(tracks) == 2.5
    ass_path = write_ass_subtitles(
        {"start": 0, "end": 2.5}, tmp_path, "720p",
        text_overlays=timeline_text_overlays(tracks), aspect_ratio="16:9",
    )
    assert ass_path and "\\fscx" in Path(ass_path).read_text(encoding="utf-8")
    output = tmp_path / "timeline_export.mp4"
    command = build_timeline_export_command(ffmpeg, tracks, str(output), "16:9", "720p", ass_path)
    render = subprocess.run(command, capture_output=True, text=True, check=False)
    if ass_path:
        Path(ass_path).unlink(missing_ok=True)
    assert render.returncode == 0, render.stderr[-2000:]
    result_info = probe_media(str(output))
    assert result_info["width"] == 1280
    assert result_info["height"] == 720
    assert abs(result_info["duration"] - 2.5) < 0.15
    assert result_info["has_audio"] is True
    assert source.is_file() and source.stat().st_size > 1000


def test_proxy_is_local_validated_and_does_not_upscale_small_media(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    if not find_binary("ffmpeg"):
        pytest.skip("FFmpeg is not installed in this test environment")
    source = _make_video(tmp_path / "small.mp4", 2.0, "320x180")
    proxy = create_proxy(source)
    assert proxy.is_file() and proxy_is_valid(source, proxy)
    info = probe_media(str(proxy))
    assert info["width"] == 320
    assert info["height"] == 180
    assert source.is_file()
    source.touch()
    assert not proxy_is_valid(source, proxy)


def test_proxy_cache_uses_source_signature(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    source = tmp_path / "source.mp4"
    source.write_bytes(b"one")
    first = proxy_path_for(source)
    source.write_bytes(b"two different bytes")
    second = proxy_path_for(source)
    assert first != second


def test_srt_import_export_round_trip_and_milliseconds():
    source = """1\n00:00:01,125 --> 00:00:02,750\nHello Clipi\n\n2\n00:00:03,000 --> 00:00:04,000\nSecond line\n"""
    parsed = parse_srt(source)
    assert len(parsed) == 2
    assert parsed[0]["start"] == 1.125
    assert parsed[0]["end"] == 2.75
    restored = parse_srt(serialize_srt(parsed))
    assert restored == parsed


def test_animation_effect_and_intensity_change_exported_ass_tags():
    low = _overlay_override({"animation": "Shake", "animation_effect": "shake", "animation_intensity": 0.5}, 1080, 1920, 40)
    high = _overlay_override({"animation": "Shake", "animation_effect": "shake", "animation_intensity": 1.5}, 1080, 1920, 40)
    assert low != high
    assert "\\move(" in low and "\\move(" in high


def test_language_specific_analysis_cache_keys_do_not_collide(tmp_path):
    from clipi.analysis_engine import _analysis_cache_path, _save_analysis_cache, _load_analysis_cache
    source = tmp_path / "cache_source.mp4"
    source.write_bytes(b"cache media")
    assert _analysis_cache_path(str(source), "en") != _analysis_cache_path(str(source), "bn")
    _save_analysis_cache(str(source), {"transcript": [{"text": "English"}]}, "en")
    _save_analysis_cache(str(source), {"transcript": [{"text": "Bangla"}]}, "bn")
    assert _load_analysis_cache(str(source), "en")["transcript"][0]["text"] == "English"
    assert _load_analysis_cache(str(source), "bn")["transcript"][0]["text"] == "Bangla"


def test_whisper_model_change_invalidates_only_cached_transcript(tmp_path, monkeypatch):
    from clipi.analysis_engine import _load_analysis_cache, _save_analysis_cache
    source = tmp_path / "model_cache_source.mp4"
    source.write_bytes(b"cache media")
    model_a = tmp_path / "whisper-a"
    model_b = tmp_path / "whisper-b"
    model_a.mkdir()
    model_b.mkdir()
    for model in (model_a, model_b):
        (model / "model.bin").write_bytes(b"weights")
        (model / "config.json").write_text("{}", encoding="utf-8")
    _save_analysis_cache(
        str(source),
        {"visual_samples": [{"time": 1.0, "motion": 2.0}], "transcript": [{"text": "Model A words"}]},
        "en", str(model_a),
    )
    same_model = _load_analysis_cache(str(source), "en", str(model_a))
    assert same_model["transcript"][0]["text"] == "Model A words"
    changed_model = _load_analysis_cache(str(source), "en", str(model_b))
    assert changed_model["transcript"] == []
    assert changed_model["visual_samples"] == [{"time": 1.0, "motion": 2.0}]
    assert changed_model["transcription_cache_invalidated"] is True


def test_local_semantic_model_validation_and_transcript_ranking(tmp_path, monkeypatch):
    from clipi.semantic_highlights import validate_semantic_model_directory
    import clipi.semantic_highlights as semantic
    from clipi.analysis_engine import rank_clip_candidates

    model_dir = tmp_path / "local_nli"
    model_dir.mkdir()
    (model_dir / "config.json").write_text("{}", encoding="utf-8")
    (model_dir / "model.safetensors").write_bytes(b"local weights")
    valid, _message = validate_semantic_model_directory(str(model_dir))
    assert valid is True

    monkeypatch.setattr(semantic, "classify_transcript_windows", lambda texts, path, cancel=None: [
        {"label": "exciting", "score": 0.9, "labels": {"exciting": 0.9}}
        for _text in texts
    ])
    analysis = {
        "media_info": {"duration": 20.0},
        "visual_samples": [{"time": 2.0, "motion": 24.0, "cut": 0.0, "face": 0.2, "quality": 0.8}],
        "audio_samples": [{"time": 2.0, "active": 1.0, "voice_like": 0.8}],
        "scenes": [{"start": 0.0, "end": 20.0}],
        "transcript": [{"start": 1.0, "end": 8.0, "text": "An exciting local story"}],
    }
    results = rank_clip_candidates(
        analysis, target_seconds=10, requested_count=1, min_seconds=5,
        max_seconds=10, semantic_model_path=str(model_dir),
    )
    assert len(results) == 1
    assert results[0]["semantic_label"] == "exciting"
    assert results[0]["signals"]["semantic_relevance"] == 0.9
    assert any(label.startswith("Semantic:") for label in results[0]["highlights"])


def test_semantic_model_loader_is_explicitly_local_only(tmp_path, monkeypatch):
    import sys
    import types
    import clipi.semantic_highlights as semantic

    model_dir = tmp_path / "offline_nli"
    model_dir.mkdir()
    (model_dir / "config.json").write_text("{}", encoding="utf-8")
    (model_dir / "model.safetensors").write_bytes(b"weights")
    calls = []

    class FakeTokenizer:
        @classmethod
        def from_pretrained(cls, path, **kwargs):
            calls.append(("tokenizer", kwargs))
            return object()

    class FakeModel:
        @classmethod
        def from_pretrained(cls, path, **kwargs):
            calls.append(("model", kwargs))
            return object()

    def fake_pipeline(task, model, tokenizer, device):
        calls.append(("pipeline", {"task": task, "device": device}))
        return lambda texts, **kwargs: [
            {"labels": ["exciting"], "scores": [0.8]} for _text in texts
        ]

    fake_transformers = types.ModuleType("transformers")
    fake_transformers.AutoTokenizer = FakeTokenizer
    fake_transformers.AutoModelForSequenceClassification = FakeModel
    fake_transformers.pipeline = fake_pipeline
    monkeypatch.setitem(sys.modules, "transformers", fake_transformers)
    semantic._PIPELINE_CACHE.clear()
    result = semantic.classify_transcript_windows(["An exciting moment"], str(model_dir))
    assert result[0]["label"] == "exciting"
    assert calls[0][1].get("local_files_only") is True
    assert calls[1][1].get("local_files_only") is True
    assert calls[2][1]["device"] == -1


def test_highlight_ranking_honours_cooperative_cancellation():
    from clipi.analysis_engine import rank_clip_candidates
    with pytest.raises(InterruptedError):
        rank_clip_candidates(
            {"media_info": {"duration": 100.0}},
            target_seconds=10, requested_count=2, min_seconds=5,
            cancel=lambda: True,
        )


def test_scene_candidate_builder_honours_cancellation():
    from clipi.core import build_clip_candidates
    with pytest.raises(InterruptedError):
        build_clip_candidates([], 100.0, cancel=lambda: True)


def test_timeline_ui_exposes_track_mute_and_trim_bounded_preview():
    source = (ROOT / "clipi" / "ui" / "professional_editor.py").read_text(encoding="utf-8")
    assert 'QPushButton("Mute Track")' in source
    assert 'def toggle_selected_track_mute(self):' in source
    assert 'def _preview_position_changed(self, position: int):' in source
    assert 'self.preview_player.pause()' in source
    assert 'quality_crf=self.quality_crf_spin.value()' in source


def test_ffmpeg_setup_wizard_is_persisted_and_uses_validated_tools():
    source = (ROOT / "clipi" / "ui" / "main_window.py").read_text(encoding="utf-8")
    assert '"ffmpeg_bin_dir": self.ffmpeg_bin_dir' in source
    assert 'def run_ffmpeg_setup_wizard(self):' in source
    assert 'validate_ffmpeg_directory(folder)' in source
    assert 'os.environ["CLIPI_FFMPEG_BIN"] = selected' in source


def test_export_publication_never_overwrites_existing_destination(tmp_path):
    temporary = tmp_path / "render.partial.mp4"
    destination = tmp_path / "Clipi_001.mp4"
    temporary.write_bytes(b"new complete render")
    destination.write_bytes(b"user's existing file")
    with pytest.raises(FileExistsError):
        publish_without_overwrite(temporary, destination)
    assert destination.read_bytes() == b"user's existing file"
    assert temporary.read_bytes() == b"new complete render"


def test_export_publication_moves_completed_file_without_overwrite(tmp_path):
    temporary = tmp_path / "render.partial.mp4"
    destination = tmp_path / "Clipi_001.mp4"
    temporary.write_bytes(b"new complete render")
    publish_without_overwrite(temporary, destination)
    assert destination.read_bytes() == b"new complete render"
    assert not temporary.exists()


def test_installer_refuses_symlinked_install_root(tmp_path):
    real = tmp_path / "real_install"
    real.mkdir()
    link = tmp_path / "linked_install"
    try:
        link.symlink_to(real, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Directory symlinks are unavailable on this platform")
    with pytest.raises(InstallError):
        validate_install_location(str(link))


def test_uninstaller_skips_manifest_files_under_symlinked_parent(tmp_path):
    install = tmp_path / "Clipi"
    outside = tmp_path / "outside"
    install.mkdir()
    outside.mkdir()
    protected = outside / "important.dll"
    protected.write_text("do not delete", encoding="utf-8")
    try:
        (install / "assets").symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Directory symlinks are unavailable on this platform")
    (install / MANIFEST_NAME).write_text(json.dumps({"files": ["assets/important.dll"]}), encoding="utf-8")
    result = uninstall_application(install)
    assert result["removed_files"] == 0
    assert protected.read_text(encoding="utf-8") == "do not delete"


def test_project_source_contains_new_v15_and_v16_workflows():
    source = (ROOT / "clipi" / "ui" / "main_window.py").read_text(encoding="utf-8")
    assert "def export_manual_range(self):" in source
    assert "def export_manual_split_clips(self):" in source
    assert "def open_multi_track_timeline(self):" in source
    assert "def open_advanced_subtitle_editor(self):" in source
    assert "def autosave_project(self, force: bool = False):" in source
    assert "self.autosave_timer.setInterval(30_000)" in source
    assert "def _begin_safe_shutdown(self):" in source
    assert "max_seconds=100.0" in source


def test_extended_reel_durations_are_exposed_persisted_and_used_by_candidates():
    source = (ROOT / "clipi" / "ui" / "main_window.py").read_text(encoding="utf-8")
    assert "(10, 15, 20, 30, 40, 60, 80, 100)" in source
    assert '"target_clip_seconds": int(self.target_clip_seconds)' in source
    assert '"10 sec", "15 sec", "20 sec", "30 sec", "40 sec", "60 sec", "80 sec", "100 sec"' in source
    assert "max_seconds=100.0" in source


def test_media_bound_workers_block_source_replacement_and_watermark_switching():
    source = (ROOT / "clipi" / "ui" / "main_window.py").read_text(encoding="utf-8")
    assert "active_jobs = self._active_media_workers()" in source
    assert '("proxy creation", self.proxy_worker)' in source
    assert '("link import", self.link_import_worker)' in source
    assert '("watermark removal", self.watermark_remove_worker)' in source


def test_render_workers_publish_only_after_validation_and_keep_source_separate():
    source = (ROOT / "clipi" / "ui" / "main_window.py").read_text(encoding="utf-8")
    assert "if source_path == destination_path:" in source
    assert "atomic_replace_if_unchanged(temporary, destination_path, destination_state)" in source
    assert "The rendered video did not pass FFprobe validation." in source
    assert "The audio export did not pass FFprobe validation." in source


def test_watermark_cleanup_uses_unique_same_folder_temporary_outputs():
    source = (ROOT / "clipi" / "watermark.py").read_text(encoding="utf-8")
    assert "def _unique_partial_output(output: Path)" in source
    assert source.count("temporary_output = _unique_partial_output(output)") >= 2


def test_confirmed_overwrite_is_aborted_if_destination_changes_during_render(tmp_path):
    from clipi.file_safety import atomic_replace_if_unchanged, file_state
    temporary = tmp_path / "render.partial.mp4"
    destination = tmp_path / "existing.mp4"
    temporary.write_bytes(b"new render")
    destination.write_bytes(b"original confirmed output")
    original_state = file_state(destination)
    destination.write_bytes(b"another process changed this file")
    with pytest.raises(RuntimeError):
        atomic_replace_if_unchanged(temporary, destination, original_state)
    assert destination.read_bytes() == b"another process changed this file"
    assert temporary.read_bytes() == b"new render"


def test_overlapping_video_tracks_render_in_track_order_with_correct_timing(tmp_path):
    ffmpeg = find_binary("ffmpeg")
    ffprobe = find_binary("ffprobe")
    if not ffmpeg or not ffprobe:
        pytest.skip("FFmpeg/FFprobe is not installed in this test environment")
    red = tmp_path / "red.mp4"
    blue = tmp_path / "blue.mp4"
    for path, colour in ((red, "red"), (blue, "blue")):
        result = subprocess.run(
            [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
             "-f", "lavfi", "-i", f"color=c={colour}:s=320x180:r=24:d=2",
             "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(path)],
            capture_output=True, text=True, check=False,
        )
        assert result.returncode == 0, result.stderr
    tracks = default_timeline_tracks(str(red), 2.0, False)
    tracks[0]["clips"][0]["duration"] = 2.0
    tracks.append({
        "id": "V2", "name": "Video 2", "kind": "video", "muted": False,
        "clips": [{
            "id": "blue_overlay", "kind": "video", "path": str(blue), "label": "Blue overlay",
            "start": 0.5, "media_in": 0.0, "duration": 1.0, "has_audio": False,
            "include_audio": False, "volume": 1.0,
        }],
    })
    output = tmp_path / "two_video_tracks.mp4"
    command = build_timeline_export_command(ffmpeg, tracks, str(output), "16:9", "720p")
    render = subprocess.run(command, capture_output=True, text=True, check=False)
    assert render.returncode == 0, render.stderr[-2000:]
    from PIL import Image
    for time_s, expected in ((0.25, "red"), (0.85, "blue"), (1.75, "red")):
        frame = tmp_path / f"frame_{time_s}.png"
        grab = subprocess.run(
            [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-ss", str(time_s),
             "-i", str(output), "-frames:v", "1", "-y", str(frame)],
            capture_output=True, text=True, check=False,
        )
        assert grab.returncode == 0, grab.stderr
        pixel = Image.open(frame).convert("RGB").resize((1, 1)).getpixel((0, 0))
        if expected == "red":
            assert pixel[0] > pixel[2] * 2 and pixel[0] > 100, pixel
        else:
            assert pixel[2] > pixel[0] * 2 and pixel[2] > 100, pixel
