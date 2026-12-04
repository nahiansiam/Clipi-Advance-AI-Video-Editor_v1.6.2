from __future__ import annotations

import json
import threading
import zipfile
from pathlib import Path

import pytest

from installer_src import cleanup_helper
from installer_src import installer_core as core


def make_payload(path: Path, files: dict[str, bytes] | None = None) -> Path:
    files = files or {
        "Clipi.exe": b"clipi executable v1",
        "_internal/assets/clipi.ico": b"icon-data",
        "_internal/clipi/core.pyc": b"bytecode",
    }
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(name, content)
    return path


def test_inspect_payload_counts_files_and_requires_clipi(tmp_path):
    payload = make_payload(tmp_path / "payload.zip")
    total, infos = core.inspect_payload(payload)
    assert total == sum(len(x) for x in (b"clipi executable v1", b"icon-data", b"bytecode"))
    assert len(infos) == 3

    missing = make_payload(tmp_path / "missing.zip", {"readme.txt": b"no exe"})
    with pytest.raises(core.InstallError, match="does not contain Clipi.exe"):
        core.inspect_payload(missing)


def test_inspect_payload_rejects_zip_slip(tmp_path):
    payload = make_payload(tmp_path / "unsafe.zip", {
        "Clipi.exe": b"app",
        "../outside.txt": b"escape",
    })
    with pytest.raises(core.InstallError, match="unsafe path"):
        core.inspect_payload(payload)


def test_validate_location_requires_empty_or_existing_clipi_folder(tmp_path):
    empty = tmp_path / "new-folder"
    assert core.validate_install_location(str(empty)).name == "new-folder"
    occupied = tmp_path / "occupied"
    occupied.mkdir()
    (occupied / "notes.txt").write_text("keep me", encoding="utf-8")
    with pytest.raises(core.InstallError, match="not empty"):
        core.validate_install_location(str(occupied))
    (occupied / "Clipi.exe").write_bytes(b"old app")
    assert core.validate_install_location(str(occupied)) == occupied


def test_validate_location_accepts_folder_left_with_only_stale_uninstaller(tmp_path):
    leftover = tmp_path / "Clipi"
    leftover.mkdir()
    (leftover / "uninstaller.exe").write_bytes(b"old uninstaller")
    assert core.validate_install_location(str(leftover)) == leftover

    (leftover / "my-file.txt").write_text("user data", encoding="utf-8")
    with pytest.raises(core.InstallError, match="not empty"):
        core.validate_install_location(str(leftover))


def test_install_and_uninstall_preserve_unmanaged_files_and_user_data(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "_is_windows", lambda: False)
    monkeypatch.setattr(core, "is_clipi_running", lambda: False)
    payload = make_payload(tmp_path / "payload.zip")
    uninstaller = tmp_path / "uninstaller.exe"
    uninstaller.write_bytes(b"uninstaller binary")
    target = tmp_path / "Program Files" / "Clipi"
    progress = []

    result = core.install_application(
        payload, uninstaller, target, create_desktop=False,
        progress_cb=lambda value, message: progress.append((value, message)),
    )
    assert result["installed_files"] == 4
    assert result["upgraded"] is False
    assert (target / "Clipi.exe").read_bytes() == b"clipi executable v1"
    assert (target / "uninstaller.exe").read_bytes() == b"uninstaller binary"
    assert json.loads((target / core.MANIFEST_NAME).read_text(encoding="utf-8"))["files"]
    assert progress[0][0] == 0 and progress[-1][0] == 100

    # Files not owned by the installer are never deleted.
    (target / "my-notes.txt").write_text("keep this file", encoding="utf-8")
    user_data = tmp_path / "LocalAppData" / "Clipi" / "settings.json"
    user_data.parent.mkdir(parents=True)
    user_data.write_text('{"theme":"Black & Neon Orange"}', encoding="utf-8")

    uninstall_progress = []
    removed = core.uninstall_application(
        target, progress_cb=lambda value, message: uninstall_progress.append((value, message)),
    )
    assert removed["user_data_preserved"] is True
    assert not (target / "Clipi.exe").exists()
    assert (target / "uninstaller.exe").exists()  # the running GUI cannot delete itself
    assert cleanup_helper.remove_uninstaller_file(target, attempts=1, delay_seconds=0)
    assert target.is_dir()  # keep the Clipi folder after uninstall
    assert not (target / "uninstaller.exe").exists()
    assert (target / "my-notes.txt").read_text(encoding="utf-8") == "keep this file"
    assert user_data.is_file()
    assert uninstall_progress[-1][0] == 100


def test_upgrade_replaces_managed_files_but_keeps_unmanaged_files(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "_is_windows", lambda: False)
    monkeypatch.setattr(core, "is_clipi_running", lambda: False)
    target = tmp_path / "Clipi"
    uninstaller = tmp_path / "uninstaller.exe"
    uninstaller.write_bytes(b"uninstaller")
    first = make_payload(tmp_path / "v1.zip", {"Clipi.exe": b"v1", "_internal/a.dll": b"old"})
    core.install_application(first, uninstaller, target, create_desktop=False)
    (target / "my-project.keep").write_text("user file", encoding="utf-8")
    second = make_payload(tmp_path / "v2.zip", {"Clipi.exe": b"v2", "_internal/b.dll": b"new"})
    result = core.install_application(second, uninstaller, target, create_desktop=False)
    assert result["upgraded"] is True
    assert (target / "Clipi.exe").read_bytes() == b"v2"
    assert (target / "_internal" / "b.dll").read_bytes() == b"new"
    assert not (target / "_internal" / "a.dll").exists()
    assert (target / "my-project.keep").read_text(encoding="utf-8") == "user file"


def test_cancelled_install_rolls_back_and_keeps_existing_files(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "_is_windows", lambda: False)
    monkeypatch.setattr(core, "is_clipi_running", lambda: False)
    target = tmp_path / "Clipi"
    target.mkdir()
    (target / "Clipi.exe").write_bytes(b"old")
    payload = make_payload(tmp_path / "payload.zip")
    uninstaller = tmp_path / "uninstaller.exe"
    uninstaller.write_bytes(b"uninstaller")
    event = threading.Event()
    event.set()
    with pytest.raises(core.InstallCancelled):
        core.install_application(payload, uninstaller, target, create_desktop=False, cancel_event=event)
    assert (target / "Clipi.exe").read_bytes() == b"old"
    assert not (target / core.MANIFEST_NAME).exists()


def test_uninstall_refuses_to_guess_when_manifest_is_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "_is_windows", lambda: False)
    monkeypatch.setattr(core, "is_clipi_running", lambda: False)
    target = tmp_path / "Clipi"
    target.mkdir()
    (target / "Clipi.exe").write_bytes(b"keep")
    with pytest.raises(core.InstallError, match="manifest is missing"):
        core.uninstall_application(target)
    assert (target / "Clipi.exe").exists()


def test_inspect_payload_requires_root_executable_and_rejects_duplicate_paths(tmp_path):
    nested = make_payload(tmp_path / "nested.zip", {"bin/Clipi.exe": b"app"})
    with pytest.raises(core.InstallError, match="at its root"):
        core.inspect_payload(nested)

    duplicate = tmp_path / "duplicate.zip"
    with zipfile.ZipFile(duplicate, "w") as archive:
        archive.writestr("Clipi.exe", b"one")
        archive.writestr("clipi.exe", b"two")
    with pytest.raises(core.InstallError, match="duplicate file path"):
        core.inspect_payload(duplicate)


def test_upgrade_cancel_during_file_copy_restores_previous_executable(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "_is_windows", lambda: False)
    monkeypatch.setattr(core, "is_clipi_running", lambda: False)
    target = tmp_path / "Clipi"
    uninstaller = tmp_path / "uninstaller.exe"
    uninstaller.write_bytes(b"uninstaller")
    first = make_payload(tmp_path / "first.zip", {"Clipi.exe": b"previous-version"})
    core.install_application(first, uninstaller, target, create_desktop=False)

    replacement = b"N" * (3 * 1024 * 1024)
    second = make_payload(tmp_path / "second.zip", {"Clipi.exe": replacement})
    cancel = threading.Event()

    def cancel_during_copy(value, message):
        if value >= 50:
            cancel.set()

    with pytest.raises(core.InstallCancelled):
        core.install_application(
            second, uninstaller, target, create_desktop=False,
            progress_cb=cancel_during_copy, cancel_event=cancel,
        )
    assert (target / "Clipi.exe").read_bytes() == b"previous-version"
    assert (target / core.MANIFEST_NAME).is_file()
