from __future__ import annotations

import sys
import zipfile
from pathlib import Path

from installer_src import package_release

ROOT = Path(__file__).resolve().parents[1]


def test_project_root_has_one_build_entry_and_one_shortcut_creator():
    root_batch_files = sorted(path.name for path in ROOT.glob("*.bat"))
    root_vbs_files = sorted(path.name for path in ROOT.glob("*.vbs"))
    assert root_batch_files == ["RUN_CLIPI_WINDOWS.bat", "installer.bat"]
    assert root_vbs_files == ["Create_Desktop_Shortcut.vbs"]
    assert not (ROOT / "setup_clipi.bat").exists()
    assert not (ROOT / "Build_Clipi_Installer_Windows_FIXED.bat").exists()
    assert not (ROOT / "Build_Clipi_Installer_Windows_PATH_FIX.bat").exists()
    assert not (ROOT / "installer" / "Clipi.iss").exists()


def test_build_script_creates_one_windowed_installer_and_keeps_failure_window_open():
    source = (ROOT / "installer.bat").read_text(encoding="ascii")
    assert "--name installer" in source
    assert "--onefile --windowed --uac-admin" in source
    assert "installer\\installer.exe" in source
    assert "installer_build.log" in source
    assert source.count("pause") >= 2
    assert "installer\\uninstaller.exe" not in source
    assert "setup_clipi.bat" not in source


def test_release_zip_contains_one_installer_and_shortcut_helper(tmp_path, monkeypatch):
    release = tmp_path / "release"
    release.mkdir()
    (release / "installer.exe").write_bytes(b"gui-installer")
    (release / "uninstaller.exe").write_bytes(b"stale-standalone-uninstaller")
    (release / "Create_Desktop_Shortcut.vbs").write_text("shortcut", encoding="ascii")
    (release / "INSTALL_GUIDE_EN.txt").write_text("guide", encoding="utf-8")
    output = tmp_path / "Clipi_Release.zip"

    monkeypatch.setattr(sys, "argv", [
        "package_release.py", "--release-dir", str(release), "--output", str(output),
    ])
    assert package_release.main() == 0
    assert not (release / "uninstaller.exe").exists()
    with zipfile.ZipFile(output) as archive:
        assert set(archive.namelist()) == {
            "installer.exe", "Create_Desktop_Shortcut.vbs", "INSTALL_GUIDE_EN.txt",
        }
        assert archive.testzip() is None


def test_v162_build_stages_release_before_replacing_existing_installer():
    source = (ROOT / "installer.bat").read_text(encoding="ascii")
    assert 'set "STAGING=%BUILD%\\release_staging"' in source
    assert 'set "INSTALLER_DIST=%BUILD%\\installer_dist"' in source
    assert 'set "FINAL_RELEASE_ZIP=%ROOT%\\Clipi_Professional_Installer_v1.6.2.zip"' in source
    assert '--distpath "%INSTALLER_DIST%"' in source
    assert source.index('"%RELEASE_SCRIPT%" --release-dir "%STAGING%"') < source.index('copy /Y "%STAGING%\\installer.exe" "%RELEASE%\\installer.exe"')
    assert 'del /q "%RELEASE%\\installer.exe"' not in source


def test_application_and_installer_versions_match_release_version():
    from clipi import __version__
    from clipi.core import APP_VERSION
    from installer_src.installer_core import APP_VERSION as INSTALLER_VERSION
    assert __version__ == APP_VERSION == INSTALLER_VERSION == "1.6.2"
