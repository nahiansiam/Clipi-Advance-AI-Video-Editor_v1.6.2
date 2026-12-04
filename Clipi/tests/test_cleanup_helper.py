from pathlib import Path

from installer_src import cleanup_helper


def test_cleanup_helper_removes_uninstaller_but_keeps_clipi_folder(tmp_path: Path):
    install_dir = tmp_path / "Clipi"
    install_dir.mkdir()
    uninstaller = install_dir / "uninstaller.exe"
    uninstaller.write_bytes(b"running uninstaller placeholder")
    personal_file = install_dir / "my-project.keep"
    personal_file.write_text("keep this", encoding="utf-8")

    assert cleanup_helper.remove_uninstaller_file(
        install_dir, attempts=1, delay_seconds=0,
    ) is True

    assert install_dir.is_dir()
    assert not uninstaller.exists()
    assert personal_file.read_text(encoding="utf-8") == "keep this"


def test_cleanup_helper_is_idempotent_and_keeps_empty_folder(tmp_path: Path):
    install_dir = tmp_path / "Clipi"
    install_dir.mkdir()

    assert cleanup_helper.remove_uninstaller_file(
        install_dir, attempts=1, delay_seconds=0,
    ) is True

    assert install_dir.is_dir()
    assert list(install_dir.iterdir()) == []


def test_cleanup_helper_main_removes_only_uninstaller_and_leaves_folder(tmp_path: Path):
    install_dir = tmp_path / "Clipi"
    install_dir.mkdir()
    (install_dir / "uninstaller.exe").write_bytes(b"uninstaller")
    helper_path = tmp_path / "clipi_cleanup.exe"
    helper_path.write_bytes(b"helper")

    result = cleanup_helper.main([str(install_dir), "12345", str(helper_path)])

    assert result == 0
    assert install_dir.is_dir()
    assert not (install_dir / "uninstaller.exe").exists()
