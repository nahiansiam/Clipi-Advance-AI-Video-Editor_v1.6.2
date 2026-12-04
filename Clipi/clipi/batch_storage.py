"""Local-only storage helpers for long Clipi batch exports.

The user-facing export folder is reserved for finished media. Job manifests and
recovery metadata live in the per-user application-data directory; in-progress
renders are staged in a hidden folder on the destination volume so publishing a
finished MP4 is a same-volume atomic rename.
"""
from __future__ import annotations

import ctypes
import json
import os
import shutil
import tempfile
import sys
import time
import uuid
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class BatchWorkspace:
    job_id: str
    state_dir: Path
    manifest_path: Path
    staging_root: Path
    staging_dir: Path


def app_data_root(env: dict[str, str] | None = None, home: Path | None = None,
                  system: str | None = None, platform: str | None = None) -> Path:
    """Return Clipi's local per-user data root without relying on Qt or a plugin."""
    env = dict(os.environ if env is None else env)
    home = Path.home() if home is None else Path(home)
    system = os.name if system is None else system
    platform = sys.platform if platform is None else platform

    if system == "nt":
        base = env.get("LOCALAPPDATA") or env.get("APPDATA")
        if base:
            return Path(base) / "Clipi"
        return home / "AppData" / "Local" / "Clipi"
    if platform == "darwin":
        return home / "Library" / "Application Support" / "Clipi"
    base = env.get("XDG_DATA_HOME")
    return (Path(base) if base else home / ".local" / "share") / "Clipi"


def _mark_hidden(path: Path) -> None:
    """Hide a directory in Windows Explorer; dot-prefixed paths hide on Unix."""
    if os.name != "nt":
        return
    try:
        FILE_ATTRIBUTE_HIDDEN = 0x02
        ctypes.windll.kernel32.SetFileAttributesW(str(path), FILE_ATTRIBUTE_HIDDEN)
    except Exception:
        # Hiding is cosmetic; never interrupt a render if Windows rejects it.
        pass


def create_batch_workspace(output_dir: str | Path) -> BatchWorkspace:
    """Create isolated local job state and same-volume temporary render storage."""
    output_dir = Path(output_dir).expanduser().resolve()
    job_id = time.strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:10]
    state_dir = app_data_root() / "BatchJobs" / job_id
    try:
        state_dir.mkdir(parents=True, exist_ok=True)
    except OSError:
        # Still local-only if the profile directory is unavailable (e.g. a locked
        # corporate profile); never fall back to the user-facing export folder.
        state_dir = Path(tempfile.gettempdir()) / "Clipi" / "BatchJobs" / job_id
        state_dir.mkdir(parents=True, exist_ok=True)

    staging_root = output_dir / ".clipi_staging"
    staging_dir = staging_root / job_id
    staging_dir.mkdir(parents=True, exist_ok=False)
    _mark_hidden(staging_root)
    _mark_hidden(staging_dir)
    return BatchWorkspace(
        job_id=job_id,
        state_dir=state_dir,
        manifest_path=state_dir / "manifest.json",
        staging_root=staging_root,
        staging_dir=staging_dir,
    )


def migrate_legacy_manifest(output_dir: str | Path, state_dir: str | Path) -> Path | None:
    """Move the old visible manifest into local app data, preserving its contents."""
    legacy = Path(output_dir) / ".clipi_batch_manifest.json"
    if not legacy.is_file():
        return None
    try:
        legacy_data = json.loads(legacy.read_text(encoding="utf-8"))
        if (str(legacy_data.get("status", "")).lower() == "running"
                and time.time() - float(legacy_data.get("updated_at", 0.0) or 0.0) < 900.0):
            return None
    except (OSError, ValueError, TypeError):
        pass
    destination = Path(state_dir) / "previous_manifest.json"
    try:
        if destination.exists():
            destination = Path(state_dir) / f"previous_manifest_{time.time_ns()}.json"
        shutil.move(str(legacy), str(destination))
        return destination
    except OSError:
        return None


def cleanup_batch_staging(workspace: BatchWorkspace | None) -> None:
    """Remove all temporary renders/captions and the now-empty staging parent."""
    if workspace is None:
        return
    shutil.rmtree(workspace.staging_dir, ignore_errors=True)
    try:
        workspace.staging_root.rmdir()
    except OSError:
        pass


def migrate_legacy_batch_artifacts(output_dir: str | Path, stale_after_seconds: float = 900.0) -> list[Path]:
    """Move old visible v1.3.4 checkpoint/temporary files out of the export folder.

    A fresh `running` manifest is treated as an active older app instance and is
    left untouched. Completed, cancelled, failed or stale jobs are safe to migrate.
    """
    output_dir = Path(output_dir).expanduser()
    manifest = output_dir / ".clipi_batch_manifest.json"
    now = time.time()
    status = "unknown"
    updated_at = 0.0
    if manifest.is_file():
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
            status = str(data.get("status", "unknown")).lower()
            updated_at = float(data.get("updated_at", 0.0) or 0.0)
        except (OSError, ValueError, TypeError):
            status = "invalid"
    if status == "running" and updated_at and now - updated_at < stale_after_seconds:
        return []

    legacy_partials = list(output_dir.glob("*.rendering.mp4")) + list(output_dir.glob("clipi_caption_*.ass"))
    if not manifest.is_file() and not any(
        now - item.stat().st_mtime >= stale_after_seconds for item in legacy_partials if item.exists()
    ):
        return []

    state_dir = app_data_root() / "BatchJobs" / "Legacy"
    state_dir.mkdir(parents=True, exist_ok=True)
    moved: list[Path] = []
    moved_manifest = migrate_legacy_manifest(output_dir, state_dir)
    if moved_manifest:
        moved.append(moved_manifest)

    partial_dir = state_dir / "legacy_temporary_renders"
    for item in legacy_partials:
        try:
            if not item.is_file():
                continue
            if status == "unknown" and now - item.stat().st_mtime < stale_after_seconds:
                continue
            partial_dir.mkdir(parents=True, exist_ok=True)
            destination = partial_dir / item.name
            if destination.exists():
                destination = partial_dir / f"{item.stem}_{time.time_ns()}{item.suffix}"
            shutil.move(str(item), str(destination))
            moved.append(destination)
        except OSError:
            continue
    return moved
