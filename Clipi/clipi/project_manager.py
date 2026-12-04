"""Crash-safe local project autosave and recovery storage for Clipi."""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any

from clipi.file_safety import file_state, atomic_replace_if_unchanged

AUTOSAVE_SCHEMA_VERSION = 1


def user_data_dir() -> Path:
    """Return Clipi's per-user data directory without using the install folder."""
    if os.name == "nt":
        root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        return root / "Clipi"
    root = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return root / "clipi"


def recovery_dir() -> Path:
    return user_data_dir() / "Recovery"


def _source_key(source_video: str | None, project_path: str | None = None) -> str:
    identity = str(Path(project_path).expanduser().resolve()) if project_path else str(
        Path(source_video).expanduser().resolve() if source_video else "unsaved-session"
    )
    return hashlib.sha256(identity.casefold().encode("utf-8", errors="replace")).hexdigest()[:24]


def autosave_path(source_video: str | None, project_path: str | None = None) -> Path:
    return recovery_dir() / f"session_{_source_key(source_video, project_path)}.autosave.json"


def atomic_write_json(path: str | Path, payload: dict[str, Any]) -> Path:
    """Write JSON atomically; a failed write never truncates the last good file."""
    target = Path(path).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.is_symlink():
        raise OSError(f"Refusing to replace a symbolic-link project/recovery file: {target}")
    expected_state = file_state(target)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent))
    temporary = Path(temporary_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2, default=str)
            stream.flush()
            os.fsync(stream.fileno())
        atomic_replace_if_unchanged(temporary, target, expected_state)
        return target
    except Exception:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def save_autosave(snapshot: dict[str, Any], source_video: str | None, project_path: str | None = None) -> Path:
    payload = dict(snapshot)
    payload["autosave"] = {
        "schema_version": AUTOSAVE_SCHEMA_VERSION,
        "saved_at": time.time(),
        "source_video": str(source_video or ""),
        "project_path": str(project_path or ""),
    }
    return atomic_write_json(autosave_path(source_video, project_path), payload)


def read_autosave(path: str | Path) -> dict[str, Any] | None:
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        meta = payload.get("autosave") if isinstance(payload, dict) else None
        if not isinstance(meta, dict) or int(meta.get("schema_version", 0)) != AUTOSAVE_SCHEMA_VERSION:
            return None
        source = str(meta.get("source_video") or payload.get("source_video") or "")
        if not source or not Path(source).is_file():
            return None
        return payload
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return None


def latest_recovery(max_age_seconds: float = 30 * 24 * 3600) -> tuple[Path, dict[str, Any]] | None:
    root = recovery_dir()
    if not root.is_dir():
        return None
    now = time.time()
    candidates: list[tuple[float, Path, dict[str, Any]]] = []
    for path in root.glob("*.autosave.json"):
        payload = read_autosave(path)
        if not payload:
            continue
        meta = payload.get("autosave") or {}
        try:
            saved_at = float(meta.get("saved_at", path.stat().st_mtime))
        except (TypeError, ValueError, OSError):
            continue
        if saved_at <= now and now - saved_at <= max_age_seconds:
            candidates.append((saved_at, path, payload))
    if not candidates:
        return None
    _saved_at, path, payload = max(candidates, key=lambda item: item[0])
    return path, payload


def remove_autosave(path: str | Path) -> None:
    try:
        Path(path).unlink(missing_ok=True)
    except OSError:
        pass
