import tempfile
import unittest
import os
from pathlib import Path
from unittest.mock import patch

from clipi.core import (
    format_time, normalize_edit_state, parse_rate, fps_value,
    build_clip_candidates, build_video_filter, build_clip_export_command,
    build_audio_filter_chain, build_video_enhance_filter, build_watermark_cleanup_filter, load_scene_cache, save_scene_cache,
    validate_ffmpeg_directory, find_binary,
)
from clipi.analysis_engine import rank_clip_candidates


class CoreHelpersTests(unittest.TestCase):
    def test_format_time_with_hours(self):
        self.assertEqual(format_time(3661.25), "01:01:01.250")

    def test_format_time_rounding(self):
        self.assertEqual(format_time(59.9996), "01:00.000")

    def test_parse_rate(self):
        self.assertEqual(parse_rate("30000/1001"), "29.97 FPS")
        self.assertEqual(parse_rate("0/0"), "Unknown")

    def test_fps_value(self):
        self.assertAlmostEqual(fps_value("29.97 FPS"), 29.97)
        self.assertEqual(fps_value("Unknown"), 30.0)

    def test_edit_state_clamps_and_sorts_splits(self):
        state = normalize_edit_state(20, -3, 50, [12, 4, 4.02, 22, 8])
        self.assertEqual(state["in_point"], 0)
        self.assertEqual(state["out_point"], 20)
        self.assertEqual(state["split_points"], [4.0, 8.0, 12.0])

    def test_edit_state_keeps_minimum_range(self):
        state = normalize_edit_state(10, 8, 8.01, [])
        self.assertAlmostEqual(state["out_point"] - state["in_point"], 0.05, places=6)


    def test_build_candidates_respects_clip_duration_and_scene_boundaries(self):
        scenes = [
            {"start": 0, "end": 5},
            {"start": 5, "end": 11},
            {"start": 11, "end": 17},
            {"start": 17, "end": 24},
            {"start": 24, "end": 31},
            {"start": 31, "end": 38},
            {"start": 38, "end": 45},
        ]
        clips = build_clip_candidates(scenes, 45, target_seconds=20, min_seconds=10, max_seconds=40)
        self.assertTrue(clips)
        self.assertLessEqual(len(clips), 20)
        self.assertAlmostEqual(clips[0]["start"], 0.0)
        for clip in clips:
            self.assertGreaterEqual(clip["duration"], 10.0)
            self.assertLessEqual(clip["duration"], 40.0)

    def test_build_candidates_spreads_long_video_suggestions(self):
        clips = build_clip_candidates([], 3600, target_seconds=20, max_candidates=20)
        self.assertEqual(len(clips), 20)
        self.assertGreater(clips[-1]["start"], 3000)

    def test_short_source_still_gets_one_candidate(self):
        clips = build_clip_candidates([], 5.5, target_seconds=20)
        self.assertEqual(len(clips), 1)
        self.assertAlmostEqual(clips[0]["duration"], 5.5, places=2)

    def test_rank_clip_candidates_uses_time_window_signals_and_transcript(self):
        analysis = {
            "media_info": {"duration": 60.0},
            "scenes": [{"start": 0, "end": 30}, {"start": 30, "end": 60}],
            "visual_samples": [
                {"time": t, "motion": 24.0 if 20 <= t <= 40 else 4.0,
                 "cut": 0.5 if 20 <= t <= 40 else 0.0,
                 "face": 0.8 if 20 <= t <= 40 else 0.0, "quality": 0.9}
                for t in range(60)
            ],
            "audio_samples": [
                {"time": t, "active": 1.0 if 20 <= t <= 40 else 0.0,
                 "voice_like": 1.0 if 20 <= t <= 40 else 0.0}
                for t in range(60)
            ],
            "transcript": [{"start": 24.0, "end": 28.0, "text": "Hello Siam"}],
        }
        candidates = rank_clip_candidates(analysis, target_seconds=15, requested_count=2)
        self.assertEqual(len(candidates), 2)
        self.assertTrue(any("Speech / Captions" in item["highlights"] for item in candidates))
        self.assertTrue(all(0 <= item["start"] < item["end"] <= 60 for item in candidates))

    def test_vertical_filter_uses_blurred_background(self):
        graph, width, height = build_video_filter("9:16", "720p")
        self.assertEqual((width, height), (720, 1280))
        self.assertIn("boxblur", graph)
        self.assertIn("overlay=x=(W-w)/2:y=(H-h)/2", graph)
        self.assertIn("format=yuv420p[vout]", graph)
        self.assertIn("[vout]", graph)

    def test_export_command_is_local_and_has_audio_optional_mapping(self):
        command = build_clip_export_command(
            "ffmpeg", "source.mp4", {"start": 2, "end": 12}, "out.mp4", "9:16", "720p"
        )
        self.assertIn("-ss", command)
        self.assertIn("-t", command)
        self.assertIn("0:a?", command)
        self.assertIn("libx264", command)
        self.assertEqual(command[-1], "out.mp4")

    def test_export_command_uses_custom_quality_crf(self):
        command = build_clip_export_command(
            "ffmpeg", "source.mp4", {"start": 2, "end": 12}, "out.mp4",
            "9:16", "720p", quality_crf=24,
        )
        crf_index = command.index("-crf")
        self.assertEqual(command[crf_index + 1], "24")

    def test_ffmpeg_setup_validation_requires_both_tools_and_runs_version_checks(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            suffix = ".exe" if os.name == "nt" else ""
            for name in ("ffmpeg", "ffprobe"):
                tool = folder / f"{name}{suffix}"
                tool.write_text("placeholder", encoding="utf-8")
            with patch("clipi.core.subprocess.run") as run:
                run.return_value.returncode = 0
                run.return_value.stdout = "ffmpeg version test"
                run.return_value.stderr = ""
                valid, _message, selected = validate_ffmpeg_directory(folder)
            self.assertTrue(valid)
            self.assertEqual(selected, str(folder.resolve()))
            self.assertEqual(run.call_count, 2)

    def test_ffmpeg_setup_validation_rejects_incomplete_folder(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            suffix = ".exe" if os.name == "nt" else ""
            (folder / f"ffmpeg{suffix}").write_text("placeholder", encoding="utf-8")
            valid, message, selected = validate_ffmpeg_directory(folder)
            self.assertFalse(valid)
            self.assertIn("both ffmpeg and ffprobe", message)
            self.assertIsNone(selected)

    def test_explicit_ffmpeg_folder_takes_precedence_over_path(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            suffix = ".exe" if os.name == "nt" else ""
            local = folder / f"ffmpeg{suffix}"
            local.write_text("placeholder", encoding="utf-8")
            with patch.dict(os.environ, {"CLIPI_FFMPEG_BIN": str(folder)}):
                with patch("clipi.core.shutil.which", return_value="/usr/bin/ffmpeg"):
                    self.assertEqual(find_binary("ffmpeg"), str(local))


    def test_all_social_aspect_ratio_dimensions(self):
        expected = {
            "9:16": (720, 1280),
            "16:9": (1280, 720),
            "1:1": (720, 720),
            "4:5": (576, 720),
        }
        for ratio, dimensions in expected.items():
            _graph, width, height = build_video_filter(ratio, "720p")
            self.assertEqual((width, height), dimensions)

    def test_1080p_vertical_dimensions(self):
        _graph, width, height = build_video_filter("9:16", "1080p")
        self.assertEqual((width, height), (1080, 1920))

    def test_reel_count_setting_caps_candidate_count(self):
        scenes = [{"start": i * 10, "end": (i + 1) * 10} for i in range(120)]
        clips = build_clip_candidates(scenes, 1200, target_seconds=20, max_candidates=5)
        self.assertEqual(len(clips), 5)
        self.assertGreater(clips[-1]["start"], 900)

    def test_candidate_builder_supports_300_reels_across_long_sources(self):
        clips = build_clip_candidates([], 20 * 3600, target_seconds=30, max_candidates=300)
        self.assertEqual(len(clips), 300)
        self.assertGreater(clips[-1]["start"], 19 * 3600)

    def test_ranker_supports_300_non_overlapping_reels(self):
        duration = 7200.0
        visual = [{"time": float(t), "motion": 20.0, "cut": 0.5, "face": 0.4, "quality": 0.8} for t in range(0, 7200, 2)]
        audio = [{"time": float(t), "active": 0.8, "voice_like": 0.7} for t in range(0, 7200, 1)]
        analysis = {"media_info": {"duration": duration}, "visual_samples": visual, "audio_samples": audio, "scenes": [], "transcript": []}
        clips = rank_clip_candidates(analysis, target_seconds=20, requested_count=300)
        self.assertEqual(len(clips), 300)
        self.assertTrue(all(clips[i]["end"] <= clips[i+1]["start"] + 4.5 for i in range(len(clips)-1)))

    def test_video_enhance_presets_build_real_filter_chains(self):
        balanced = build_video_enhance_filter(True, {"preset": "balanced"})
        self.assertIn("hqdn3d=1.2:1.0:2.4:2.0", balanced)
        self.assertTrue(any(item.startswith("eq=") for item in balanced))
        self.assertTrue(any(item.startswith("unsharp=") for item in balanced))

        low_light = build_video_enhance_filter(True, {"preset": "low_light"})
        self.assertIn("hqdn3d=2.2:1.8:4.0:3.0", low_light)
        self.assertIn("eq=contrast=1.07:saturation=1.04:brightness=0.012:gamma=1.08", low_light)

        compressed = build_video_enhance_filter(True, {"preset": "compressed"})
        self.assertTrue(any(item.startswith("deblock=") for item in compressed))
        self.assertIn("hqdn3d=1.8:1.5:3.5:2.8", compressed)

        detail = build_video_enhance_filter(True, {"preset": "detail", "sharpen_amount": 0.7})
        self.assertTrue(any(item.startswith("unsharp=7:7:0.70") for item in detail))

    def test_video_enhance_can_disable_individual_stages(self):
        self.assertEqual(build_video_enhance_filter(False, {}), [])
        filters = build_video_enhance_filter(True, {
            "preset": "balanced", "denoise": False, "color": False,
            "sharpen": False, "deblock": False,
        })
        self.assertEqual(filters, [])

    def test_watermark_cleanup_uses_delogo_interpolation_filter(self):
        filters = build_watermark_cleanup_filter({"x": 80, "y": 2, "w": 15, "h": 8}, (1920, 1080))
        self.assertEqual(filters, ["delogo=x=1536:y=22:w=288:h=86:show=0"])

    def test_watermark_cleanup_rejects_out_of_bounds_regions(self):
        self.assertEqual(build_watermark_cleanup_filter({"x": 95, "y": 0, "w": 10, "h": 10}, (1920, 1080)), [])

    def test_watermark_cleanup_is_applied_before_smart_crop_and_enhancement(self):
        graph, _width, _height = build_video_filter(
            "9:16", "720p", "smart_crop", None, (1920, 1080),
            video_enhance=True, video_profile={"denoise": True, "color": False, "sharpen": False},
            watermark_region={"x": 80, "y": 2, "w": 15, "h": 8},
        )
        self.assertIn("delogo=x=1536:y=22:w=288:h=86:show=0", graph)
        self.assertIn("hqdn3d", graph)
        self.assertLess(graph.index("delogo"), graph.index("hqdn3d"))

    def test_smart_crop_filter_builds_dynamic_subject_crop(self):
        track = {
            "width": 1280, "height": 720,
            "points": [
                {"time": 0.0, "x": 500.0, "y": 360.0},
                {"time": 2.0, "x": 650.0, "y": 360.0},
            ],
        }
        graph, width, height = build_video_filter("9:16", "720p", "smart_crop", track)
        self.assertEqual((width, height), (720, 1280))
        self.assertIn("crop=", graph)
        self.assertIn("if(lt(t", graph)
        self.assertIn("scale=720:1280:flags=lanczos", graph)

    def test_ai_reel_export_command_applies_watermark_cleanup_before_aspect_crop(self):
        command = build_clip_export_command(
            "ffmpeg", "source.mp4", {"start": 4, "end": 14}, "out.mp4",
            "9:16", "720p", "smart_crop", None, (1920, 1080), False, "libx264",
            watermark_region={"x": 80, "y": 2, "w": 15, "h": 8},
        )
        graph = command[command.index("-filter_complex") + 1]
        self.assertIn("delogo=x=1536:y=22:w=288:h=86:show=0", graph)
        self.assertIn("crop=", graph)
        self.assertLess(graph.index("delogo="), graph.index("crop="))

    def test_export_command_uses_fast_seek_and_high_quality_audio(self):
        command = build_clip_export_command(
            "ffmpeg", "source.mp4", {"start": 12, "end": 22}, "out.mp4",
            "9:16", "1080p", "blur_fill", None, (1920, 1080), True, "libx264"
        )
        self.assertLess(command.index("-ss"), command.index("-i"))
        self.assertIn("18", command)
        self.assertIn("256k", command)
        audio_args = command[command.index("-af") + 1]
        self.assertIn("highpass=f=70", audio_args)
        self.assertIn("dynaudnorm", audio_args)
        self.assertIn("alimiter", audio_args)
        graph = command[command.index("-filter_complex") + 1]
        self.assertIn("lanczos", graph)
        self.assertIn("format=yuv420p", graph)

    def test_qsv_export_command_is_available_as_hardware_option(self):
        command = build_clip_export_command(
            "ffmpeg", "source.mp4", {"start": 0, "end": 5}, "out.mp4",
            "16:9", "720p", encoder="h264_qsv"
        )
        self.assertIn("h264_qsv", command)
        self.assertIn("nv12", command)

    def test_qsv_blur_graph_has_explicit_nv12_output(self):
        command = build_clip_export_command(
            "ffmpeg", "source.mp4", {"start": 0, "end": 5}, "out.mp4",
            "9:16", "720p", "blur_fill", encoder="h264_qsv",
        )
        graph = command[command.index("-filter_complex") + 1]
        self.assertIn("format=nv12[vout]", graph)
        self.assertIn("-pix_fmt", command)
        self.assertIn("nv12", command)

    def test_audio_studio_filter_profile(self):
        filters = build_audio_filter_chain(True, {
            "noise_reduction": True,
            "voice_clarity": True,
            "loudness_balance": True,
            "gain_db": 2.5,
        })
        joined = ",".join(filters)
        self.assertIn("afftdn=nr=9", joined)
        self.assertIn("highpass=f=70", joined)
        self.assertIn("equalizer=f=2800", joined)
        self.assertIn("dynaudnorm", joined)
        self.assertIn("acompressor", joined)
        self.assertIn("volume=2.5dB", joined)
        self.assertTrue(joined.endswith("alimiter=limit=0.95"))

    def test_audio_enhancement_can_be_disabled(self):
        self.assertEqual(build_audio_filter_chain(False, {"noise_reduction": True}), [])

    def test_video_enhancement_filters_are_real_and_toggleable(self):
        self.assertEqual(build_video_enhance_filter(False, {"sharpen": True}), [])
        filters = build_video_enhance_filter(True, {
            "denoise": True, "color": True, "sharpen": True, "sharpen_amount": 0.55,
        })
        joined = ",".join(filters)
        self.assertIn("hqdn3d=", joined)
        self.assertIn("eq=contrast=", joined)
        self.assertIn("unsharp=5:5:0.55", joined)

    def test_video_enhancement_is_applied_before_vertical_blur_fill(self):
        graph, width, height = build_video_filter(
            "9:16", "720p", video_enhance=True,
            video_profile={"denoise": True, "color": True, "sharpen": True},
        )
        self.assertEqual((width, height), (720, 1280))
        self.assertIn("[0:v]hqdn3d=", graph)
        self.assertIn("unsharp=", graph)
        self.assertIn("split=2", graph)

    def test_video_enhancement_is_added_to_export_command(self):
        command = build_clip_export_command(
            "ffmpeg", "source.mp4", {"start": 0, "end": 4}, "out.mp4",
            "9:16", "720p", video_enhance=True,
            video_profile={"denoise": False, "color": True, "sharpen": True},
        )
        graph = command[command.index("-filter_complex") + 1]
        self.assertIn("eq=contrast=", graph)
        self.assertIn("unsharp=", graph)


    def test_scene_cache_round_trip_and_source_invalidation(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            source = Path(temp_dir) / "source.mp4"
            source.write_bytes(b"source-v1")
            cache = Path(temp_dir) / "cache"
            with patch("clipi.core._local_cache_dir", return_value=cache):
                scenes = [{"start": 0.0, "end": 3.0, "duration": 3.0}]
                save_scene_cache(str(source), scenes)
                self.assertEqual(load_scene_cache(str(source)), scenes)
                source.write_bytes(b"source-v2-changed")
                self.assertIsNone(load_scene_cache(str(source)))


class SmartCropFallbackTests(unittest.TestCase):
    def test_smart_crop_without_detector_still_builds_a_real_center_crop(self):
        graph, width, height = build_video_filter(
            "9:16", "720p", "smart_crop", None, (848, 478)
        )
        self.assertEqual((width, height), (720, 1280))
        self.assertIn("crop=268:478", graph)
        self.assertNotIn("boxblur", graph)
        self.assertNotIn("overlay=", graph)
        self.assertIn("format=yuv420p[vout]", graph)


class LocalAIAnalysisTests(unittest.TestCase):
    def test_rank_candidates_returns_scored_non_overlapping_highlights(self):
        from clipi.analysis_engine import rank_clip_candidates

        visual = []
        audio = []
        for second in range(0, 121):
            # Make two strong moments at 20–40 and 80–100 seconds.
            strong = 1.0 if 20 <= second <= 40 or 80 <= second <= 100 else 0.0
            visual.append({
                "time": float(second), "cut": 0.6 if strong else 0.05,
                "motion": 25.0 if strong else 2.0,
                "face": 0.4 if strong else 0.0,
                "quality": 0.9 if strong else 0.5,
            })
            audio.append({"time": float(second), "active": strong, "voice_like": strong})
        analysis = {
            "media_info": {"duration": 120.0},
            "scenes": [{"start": i, "end": i + 5} for i in range(0, 120, 5)],
            "visual_samples": visual,
            "audio_samples": audio,
            "transcript": [{"start": 25.0, "end": 29.0, "text": "Hello there", "words": []}],
        }
        candidates = rank_clip_candidates(analysis, target_seconds=20, requested_count=3, min_seconds=10, max_seconds=40)
        self.assertLessEqual(len(candidates), 3)
        self.assertTrue(candidates)
        self.assertTrue(all("score" in item and "highlights" in item for item in candidates))
        self.assertTrue(any("Speech / Captions" in item["highlights"] for item in candidates))
        for left, right in zip(candidates, candidates[1:]):
            overlap = max(0.0, min(left["end"], right["end"]) - max(left["start"], right["start"]))
            self.assertLessEqual(overlap, min(left["duration"], right["duration"]) * 0.22 + 0.01)

    def test_export_command_adds_local_ass_caption_filter(self):
        command = build_clip_export_command(
            "ffmpeg", "source.mp4", {"start": 0, "end": 10}, "out.mp4",
            "9:16", "720p", subtitle_path="C:/Clipi Exports/captions.ass",
        )
        graph = command[command.index("-filter_complex") + 1]
        self.assertIn("subtitles=", graph)
        self.assertIn("[vout]", graph)

if __name__ == "__main__":
    unittest.main()


def test_batch_eta_uses_hours_for_long_exports():
    from clipi.core import format_eta

    assert format_eta(151 * 60 + 10) == "02:31:10"
    assert format_eta(65) == "01:05"
    assert format_eta(-1) == "00:00"
