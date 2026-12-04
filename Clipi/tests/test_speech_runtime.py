from pathlib import Path
from unittest.mock import patch

from clipi import analysis_engine
from clipi.speech_runtime import _run, _speech_helper_path, speech_home


def test_local_speech_helper_is_bundled_with_clipi_source():
    helper = _speech_helper_path()
    assert helper.is_file()
    assert helper.name == "speech_helper.py"


def test_speech_runtime_uses_per_user_local_appdata_location():
    assert speech_home().name == "speech-runtime"
    assert speech_home().parent.name == "Clipi"


def test_speech_only_transcription_passes_selected_language():
    expected = ([{"text": "Hello", "start": 0.0, "end": 1.0}], "ok")
    with patch("clipi.analysis_engine._transcribe_local", return_value=expected) as mocked:
        result = analysis_engine.transcribe_local_video("sample.mp4", "model", language="bn")
    assert result == expected
    mocked.assert_called_once_with("sample.mp4", "model", None, None, "bn")


def test_speech_helper_supports_auto_and_selected_languages():
    source = Path(_speech_helper_path()).read_text(encoding="utf-8")
    assert 'transcribe.add_argument("--language", default="auto")' in source
    assert 'language = None if args.language.lower() in ("", "auto", "detect") else args.language' in source
    assert 'choices=("base", "small")' in source

def test_setup_subprocess_honors_cancellation():
    import sys
    import time
    import pytest

    started = time.monotonic()
    cancel_at = started + 0.35
    with pytest.raises(InterruptedError):
        _run(
            [sys.executable, "-c", "import time; print('starting', flush=True); time.sleep(10)"],
            timeout=15,
            cancel=lambda: time.monotonic() >= cancel_at,
        )
    assert time.monotonic() - started < 4.0



def test_speech_helper_subprocess_honors_cancellation(tmp_path):
    import json
    import sys
    import time
    import pytest

    helper = tmp_path / "slow_helper.py"
    helper.write_text(
        "import json, time\n"
        "print(json.dumps({'type':'status','message':'starting'}), flush=True)\n"
        "time.sleep(10)\n",
        encoding="utf-8",
    )
    started = time.monotonic()
    cancel_at = started + 0.35
    with patch("clipi.speech_runtime._speech_helper_path", return_value=helper):
        with pytest.raises(InterruptedError):
            from clipi.speech_runtime import stream_speech_helper
            stream_speech_helper(
                Path(sys.executable), "transcribe", "unused", "unused",
                cancel=lambda: time.monotonic() >= cancel_at,
            )
    assert time.monotonic() - started < 4.0


def test_whisper_retries_without_vad_when_first_pass_filters_all_speech():
    from types import SimpleNamespace
    from clipi.speech_helper import _transcribe_with_fallback

    info = SimpleNamespace(duration=2.0, language="en")
    segment = SimpleNamespace(start=0.0, end=1.2, text="Hello Siam")

    class FakeModel:
        def __init__(self):
            self.calls = []

        def transcribe(self, audio_path, **kwargs):
            self.calls.append(kwargs)
            if kwargs.get("vad_filter"):
                return iter(()), info
            return iter((segment,)), info

    model = FakeModel()
    segments, result_info, attempts = _transcribe_with_fallback(model, "audio.wav", None)
    assert segments == [segment]
    assert result_info is info
    assert len(model.calls) == 2
    assert model.calls[0]["vad_filter"] is True
    assert model.calls[1]["vad_filter"] is False
    assert "VAD-disabled fallback" in attempts


def test_whisper_does_not_repeat_fallback_when_vad_pass_finds_speech():
    from types import SimpleNamespace
    from clipi.speech_helper import _transcribe_with_fallback

    info = SimpleNamespace(duration=2.0, language="bn")
    segment = SimpleNamespace(start=0.0, end=1.0, text="হ্যালো")

    class FakeModel:
        calls = 0

        def transcribe(self, audio_path, **kwargs):
            self.calls += 1
            return iter((segment,)), info

    model = FakeModel()
    segments, result_info, attempts = _transcribe_with_fallback(model, "audio.wav", "bn")
    assert segments == [segment]
    assert result_info is info
    assert model.calls == 1
    assert attempts == ["VAD-assisted"]


def test_long_video_transcription_uses_bounded_local_audio_chunks():
    helper = Path(_speech_helper_path()).read_text(encoding="utf-8")
    engine = Path(analysis_engine.__file__).read_text(encoding="utf-8")
    assert 'chunked = sub.add_parser("transcribe-chunks")' in helper
    assert 'offset = index * chunk_seconds' in helper
    assert 'duration_seconds >= 3600.0' in engine
    assert 'chunk_seconds = 300' in engine
    assert 'shutil.rmtree(temp_path, ignore_errors=True)' in engine


def test_pyav_19_compat_shim_removes_only_removed_metadata_errors_keyword():
    from types import SimpleNamespace
    from clipi.speech_helper import _patch_pyav_metadata_errors_compat

    calls = []
    def original_open(*args, **kwargs):
        calls.append((args, dict(kwargs)))
        return "container"

    fake_av = SimpleNamespace(__version__="19.0.2", open=original_open)
    assert _patch_pyav_metadata_errors_compat(fake_av) is True
    result = fake_av.open("sample.mp4", mode="r", metadata_errors="ignore", timeout=3)
    assert result == "container"
    assert calls == [(("sample.mp4",), {"mode": "r", "timeout": 3})]


def test_pyav_pre_19_keeps_original_open_function():
    from types import SimpleNamespace
    from clipi.speech_helper import _patch_pyav_metadata_errors_compat

    original_open = lambda *args, **kwargs: None
    fake_av = SimpleNamespace(__version__="18.1.0", open=original_open)
    assert _patch_pyav_metadata_errors_compat(fake_av) is False
    assert fake_av.open is original_open
