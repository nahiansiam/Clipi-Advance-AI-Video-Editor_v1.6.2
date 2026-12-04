"""Manage Clipi's optional, fully local speech-to-text runtime.

The desktop app can install this runtime with one click. In a source checkout it
uses the active Python environment; in a frozen Windows build it uses a private
per-user virtual environment under %LOCALAPPDATA%\\Clipi\\speech-runtime.
"""
from __future__ import annotations

import importlib.util
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable

Progress = Callable[[str], None]


def speech_home() -> Path:
    root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    return root / "Clipi" / "speech-runtime"


def speech_python() -> Path | None:
    """Return the interpreter that should host faster-whisper, if available."""
    if not getattr(sys, "frozen", False):
        try:
            if importlib.util.find_spec("faster_whisper") is not None:
                return Path(sys.executable)
        except (ImportError, ValueError):
            pass
    candidates = [speech_home() / "Scripts" / "python.exe"]
    if os.name != "nt":
        candidates = [speech_home() / "bin" / "python"]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


def _stop_process(process: subprocess.Popen | None) -> None:
    if process is None or process.poll() is not None:
        return
    try:
        process.terminate()
        process.wait(timeout=4)
    except subprocess.TimeoutExpired:
        process.kill()
        try:
            process.wait(timeout=4)
        except subprocess.TimeoutExpired:
            pass
    except OSError:
        pass


def _run(
    command: list[str],
    progress: Progress | None = None,
    timeout: int = 7200,
    cancel: Callable[[], bool] | None = None,
) -> None:
    """Run setup subprocesses with streamed status and cooperative cancellation."""
    if cancel and cancel():
        raise InterruptedError("Local speech setup cancelled.")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    process = subprocess.Popen(
        command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace", bufsize=1,
        creationflags=flags,
    )
    events: queue.Queue[str | None] = queue.Queue()

    def read_output() -> None:
        try:
            if process.stdout is not None:
                for line in process.stdout:
                    events.put(line.rstrip("\r\n"))
        finally:
            events.put(None)

    reader = threading.Thread(target=read_output, name="ClipiSpeechSetupOutput", daemon=True)
    reader.start()
    lines: list[str] = []
    deadline = time.monotonic() + max(1, int(timeout))
    stream_finished = False
    try:
        while process.poll() is None or not stream_finished:
            if cancel and cancel():
                _stop_process(process)
                raise InterruptedError("Local speech setup cancelled by the user.")
            if time.monotonic() > deadline:
                _stop_process(process)
                raise TimeoutError("Local speech setup timed out. Try again when the PC/network is ready.")
            try:
                line = events.get(timeout=0.15)
            except queue.Empty:
                continue
            if line is None:
                stream_finished = True
                continue
            clean = line.strip()
            if clean:
                lines.append(clean)
                lines = lines[-20:]
                if progress:
                    progress(clean[-220:])
        code = process.wait(timeout=5)
    except BaseException:
        _stop_process(process)
        raise
    finally:
        if process.stdout is not None:
            try:
                process.stdout.close()
            except OSError:
                pass
    if code:
        tail = "\n".join(lines[-12:])
        raise RuntimeError(tail or f"Speech setup process exited with code {code}.")


def ensure_speech_runtime(
    progress: Progress | None = None,
    cancel: Callable[[], bool] | None = None,
) -> Path:
    """Install faster-whisper and huggingface-hub with a cancellable local setup."""
    def check_cancelled() -> None:
        if cancel and cancel():
            raise InterruptedError("Local speech setup cancelled by the user.")

    check_cancelled()
    if progress:
        progress("Preparing Clipi's private local speech engine…")

    created_environment = False
    if not getattr(sys, "frozen", False):
        python = Path(sys.executable)
    else:
        home = speech_home()
        python = home / "Scripts" / "python.exe"
        if not python.is_file():
            if progress:
                progress("Creating the private speech environment…")
            home.parent.mkdir(parents=True, exist_ok=True)
            launcher = shutil_which("py")
            if launcher:
                command = [launcher, "-3.13", "-m", "venv", str(home)]
            else:
                launcher = shutil_which("python") or shutil_which("python3")
                if not launcher:
                    raise RuntimeError("Python 3.13 was not found. Install Python 3.13 x64 once, then retry Auto Caption.")
                command = [launcher, "-m", "venv", str(home)]
            created_environment = True
            try:
                _run(command, progress, timeout=900, cancel=cancel)
            except Exception:
                if created_environment:
                    shutil.rmtree(home, ignore_errors=True)
                raise
        if not python.is_file():
            raise RuntimeError("The private speech environment could not be created.")

    check_cancelled()
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    health_check = (
        "import av, faster_whisper, huggingface_hub; "
        "major=int(str(av.__version__).split('.')[0]); "
        "assert major < 19, f'PyAV {av.__version__} is incompatible with the installed faster-whisper; install av<19'; "
        "print('Speech runtime compatible')"
    )
    try:
        check = subprocess.run(
            [str(python), "-c", health_check],
            capture_output=True, text=True, timeout=30, creationflags=flags,
        )
    except subprocess.TimeoutExpired:
        check = subprocess.CompletedProcess([], 1, "", "Speech runtime import check timed out.")
    check_cancelled()
    if check.returncode != 0:
        if progress:
            progress("Installing local speech packages (first setup may take a few minutes)…")
        try:
            _run(
                [str(python), "-m", "pip", "install", "--upgrade", "--disable-pip-version-check",
                 "faster-whisper>=1.1,<2", "av>=11,<19", "huggingface-hub>=0.23,<1"],
                progress, cancel=cancel,
            )
        except InterruptedError:
            # If this run created a fresh private environment, remove the partial
            # venv so the next setup starts from a clean, recoverable state.
            if created_environment:
                shutil.rmtree(speech_home(), ignore_errors=True)
            raise
    check_cancelled()
    verify = subprocess.run(
        [str(python), "-c", health_check],
        capture_output=True, text=True, timeout=30, creationflags=flags,
    )
    if verify.returncode != 0:
        raise RuntimeError((verify.stderr or verify.stdout or "Speech engine verification failed.").strip())
    check_cancelled()
    if progress:
        progress("Local speech engine is ready.")
    return python


def shutil_which(command: str) -> str | None:
    import shutil
    return shutil.which(command)


def runtime_is_ready() -> bool:
    python = speech_python()
    if not python:
        return False
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    result = subprocess.run(
        [str(python), "-c",
         "import av, faster_whisper, huggingface_hub; "
         "assert int(str(av.__version__).split('.')[0]) < 19"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=flags,
    )
    return result.returncode == 0


def _speech_helper_path() -> Path:
    if getattr(sys, "frozen", False):
        bundle_root = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
        bundled = bundle_root / "clipi" / "speech_helper.py"
        if bundled.is_file():
            return bundled
        installed = Path(sys.executable).resolve().parent / "clipi" / "speech_helper.py"
        return installed
    return Path(__file__).with_name("speech_helper.py")


def run_speech_helper(python: Path, mode: str, *args: str) -> list[str]:
    helper = _speech_helper_path()
    if not helper.is_file():
        raise RuntimeError("Clipi speech helper is missing from this installation.")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    command = [str(python), str(helper), mode, *[str(value) for value in args]]
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=7200, creationflags=flags)
    if result.returncode != 0:
        raise RuntimeError((result.stderr or result.stdout or "Local speech task failed.").strip()[-4000:])
    return [line for line in result.stdout.splitlines() if line.strip()]


def stream_speech_helper(
    python: Path,
    mode: str,
    *args: str,
    cancel: Callable[[], bool] | None = None,
    progress: Callable[[int, str], None] | None = None,
) -> dict:
    """Run a speech helper task while forwarding progress and honoring cancel."""
    import json
    import queue
    import threading

    helper = _speech_helper_path()
    if not helper.is_file():
        raise RuntimeError("Clipi speech helper is missing from this installation.")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    command = [str(python), str(helper), mode, *[str(value) for value in args]]
    process = subprocess.Popen(
        command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", errors="replace", bufsize=1,
        creationflags=flags,
    )
    events: queue.Queue[tuple[str, str]] = queue.Queue()

    def read_stream(stream, label: str):
        try:
            for line in stream:
                events.put((label, line.rstrip("\r\n")))
        finally:
            events.put((label, "__EOF__"))

    assert process.stdout is not None and process.stderr is not None
    threading.Thread(target=read_stream, args=(process.stdout, "out"), daemon=True).start()
    threading.Thread(target=read_stream, args=(process.stderr, "err"), daemon=True).start()
    result: dict = {}
    errors: list[str] = []
    eof = set()
    while len(eof) < 2 or process.poll() is None:
        if cancel and cancel():
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            raise InterruptedError("Analysis cancelled.")
        try:
            label, line = events.get(timeout=0.12)
        except queue.Empty:
            continue
        if line == "__EOF__":
            eof.add(label)
            continue
        if label == "err":
            if line:
                errors.append(line)
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        kind = payload.get("type")
        if kind == "progress" and progress:
            progress(int(payload.get("progress", 80)), str(payload.get("message", "Transcribing speech locally")))
        elif kind == "status" and progress:
            progress(76, str(payload.get("message", "Processing local speech")))
        elif kind == "done":
            result = payload
    code = process.wait(timeout=10)
    if code:
        raise RuntimeError("\n".join(errors[-12:]) or f"Speech helper exited with code {code}.")
    return result
