from clipi.focus import _speech_active_at, crop_quality_warning_needed, crop_upscale_factor, estimate_center_crop_upscale, should_fallback_to_blur_fill


def test_local_transcript_is_strong_speech_timing_evidence():
    active, confidence, source = _speech_active_at(
        4.2,
        [{"start": 4.0, "end": 5.0, "text": "Hello there"}],
        [],
    )
    assert active is True
    assert confidence == 1.0
    assert source == "local transcript"


def test_local_voice_activity_is_a_weaker_fallback():
    active, confidence, source = _speech_active_at(
        4.2,
        [],
        [{"time": 4.0, "voice_like": 1.0}],
    )
    assert active is True
    assert 0.0 < confidence < 1.0
    assert source == "local audio activity"


def test_silence_does_not_claim_a_speaker():
    active, confidence, source = _speech_active_at(4.2, [], [{"time": 4.0, "voice_like": 0.0}])
    assert active is False
    assert confidence == 0.0
    assert source == "none"


def test_low_resolution_portrait_crop_triggers_quality_warning():
    track = {"method": "OpenCV HOG person", "crop_width_pixels_9_16": 269}
    assert crop_upscale_factor(track, "1080p") > 3.9
    assert should_fallback_to_blur_fill(track, "9:16", "1080p") is True


def test_720p_can_keep_a_crop_that_is_safe_at_that_size():
    track = {"method": "tracked person", "crop_width_pixels_9_16": 608}
    assert crop_upscale_factor(track, "720p") < 1.45
    assert should_fallback_to_blur_fill(track, "9:16", "720p") is False


def test_center_fallback_still_crops_when_source_pixel_budget_is_safe():
    track = {"method": "center fallback", "crop_width_pixels_9_16": 1080}
    assert should_fallback_to_blur_fill(track, "9:16", "1080p") is False


def test_crop_quality_guard_is_a_warning_not_an_export_mode_switch():
    track = {"method": "center fallback", "crop_width_pixels_9_16": 608}
    assert crop_quality_warning_needed(track, "9:16", "1080p") is True
    # The legacy function remains available as an alias for existing callers.
    assert should_fallback_to_blur_fill(track, "9:16", "1080p") is True
    safe_track = {"method": "center fallback", "crop_width_pixels_9_16": 1080}
    assert crop_quality_warning_needed(safe_track, "9:16", "1080p") is False


def test_center_crop_quality_warning_uses_source_dimensions_without_detector():
    assert estimate_center_crop_upscale((1920, 1080), "9:16", "1080p") > 1.45
    assert estimate_center_crop_upscale((1920, 1080), "9:16", "720p") < 1.45
    assert estimate_center_crop_upscale((3840, 2160), "9:16", "1080p") < 1.0
