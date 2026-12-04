from pathlib import Path

from clipi.batch_storage import (
    app_data_root,
    cleanup_batch_staging,
    create_batch_workspace,
    migrate_legacy_manifest,
    migrate_legacy_batch_artifacts,
)


def test_windows_app_data_uses_local_appdata():
    root = app_data_root(
        env={"LOCALAPPDATA": r"C:\Users\Tester\AppData\Local"},
        home=Path(r"C:\Users\Tester"),
        system="nt",
        platform="win32",
    )
    assert "AppData" in str(root) and "Clipi" in str(root)


def test_batch_manifest_is_outside_user_export_folder_and_staging_is_hidden(tmp_path, monkeypatch):
    local_data = tmp_path / "local-data"
    monkeypatch.setattr("clipi.batch_storage.app_data_root", lambda: local_data / "Clipi")
    export_dir = tmp_path / "exports"
    export_dir.mkdir()

    workspace = create_batch_workspace(export_dir)

    assert workspace.manifest_path.is_relative_to(local_data)
    assert not workspace.manifest_path.is_relative_to(export_dir)
    assert workspace.staging_dir.is_relative_to(export_dir)
    assert workspace.staging_dir.name == workspace.job_id
    assert workspace.staging_root.name == ".clipi_staging"
    assert workspace.staging_dir.is_dir()

    cleanup_batch_staging(workspace)
    assert not workspace.staging_dir.exists()
    assert not workspace.staging_root.exists()


def test_legacy_visible_manifest_is_moved_to_local_appdata(tmp_path):
    export_dir = tmp_path / "exports"
    state_dir = tmp_path / "appdata" / "Clipi" / "BatchJobs" / "job-1"
    export_dir.mkdir()
    state_dir.mkdir(parents=True)
    legacy = export_dir / ".clipi_batch_manifest.json"
    legacy.write_text('{"requested": 100}', encoding="utf-8")

    moved = migrate_legacy_manifest(export_dir, state_dir)

    assert moved is not None
    assert moved.is_file()
    assert moved.read_text(encoding="utf-8") == '{"requested": 100}'
    assert not legacy.exists()


def test_startup_migrates_completed_manifest_and_old_temporary_render(tmp_path, monkeypatch):
    local_data = tmp_path / "local-data"
    monkeypatch.setattr("clipi.batch_storage.app_data_root", lambda: local_data / "Clipi")
    export_dir = tmp_path / "exports"
    export_dir.mkdir()
    legacy = export_dir / ".clipi_batch_manifest.json"
    legacy.write_text('{"status":"completed","updated_at":1}', encoding="utf-8")
    partial = export_dir / "Clipi_005_12-32.rendering.mp4"
    partial.write_bytes(b"incomplete-render")

    moved = migrate_legacy_batch_artifacts(export_dir)

    assert len(moved) == 2
    assert not legacy.exists()
    assert not partial.exists()
    assert all(path.is_file() for path in moved)
    assert all(path.is_relative_to(local_data) for path in moved)


def test_startup_does_not_move_a_recent_running_batch(tmp_path, monkeypatch):
    local_data = tmp_path / "local-data"
    monkeypatch.setattr("clipi.batch_storage.app_data_root", lambda: local_data / "Clipi")
    export_dir = tmp_path / "exports"
    export_dir.mkdir()
    legacy = export_dir / ".clipi_batch_manifest.json"
    import json, time
    legacy.write_text(json.dumps({"status": "running", "updated_at": time.time()}), encoding="utf-8")
    partial = export_dir / "Clipi_005_12-32.rendering.mp4"
    partial.write_bytes(b"active-render")

    moved = migrate_legacy_batch_artifacts(export_dir)

    assert moved == []
    assert legacy.is_file()
    assert partial.is_file()


def test_legacy_manifest_migration_preserves_recent_running_job(tmp_path):
    import json, time

    export_dir = tmp_path / "exports"
    state_dir = tmp_path / "appdata" / "BatchJobs" / "job-2"
    export_dir.mkdir()
    state_dir.mkdir(parents=True)
    legacy = export_dir / ".clipi_batch_manifest.json"
    legacy.write_text(json.dumps({"status": "running", "updated_at": time.time()}), encoding="utf-8")

    moved = migrate_legacy_manifest(export_dir, state_dir)

    assert moved is None
    assert legacy.is_file()
