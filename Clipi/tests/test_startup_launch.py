from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_windowed_launcher_uses_pythonw_without_console_fallback():
    source = (ROOT / "tools" / "launchers" / "Launch_Clipi.vbs").read_text(encoding="utf-8")
    assert "pythonw.exe" in source
    assert ".venv\\Scripts\\python.exe" not in source
    assert "shell.Run commandLine, 0, False" in source


def test_double_click_vbs_alias_matches_primary_launcher():
    assert (ROOT / "tools" / "launchers" / "run_clipi.vbs").read_bytes() == (ROOT / "tools" / "launchers" / "Launch_Clipi.vbs").read_bytes()


def test_desktop_shortcut_targets_pythonw_directly_with_clipi_icon():
    source = (ROOT / "Create_Desktop_Shortcut.vbs").read_text(encoding="ascii")
    assert not (ROOT / "Create_Desktop_Shortcut.vbs").read_bytes().startswith(bytes((0xEF, 0xBB, 0xBF)))
    assert "pythonw.exe" in source
    assert "Clipi.exe" in source
    assert "shell.RegRead" in source
    assert "shortcut.TargetPath = targetPath" in source
    assert "shortcut.Arguments = args" in source
    assert "assets\\clipi.ico" in source
    assert "wscript.exe" not in source
    assert "run_clipi.bat" not in source


def test_startup_intro_holds_until_editor_is_ready():
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    assert "hold_until_main_ready" in source
    assert "release_when_main_ready" in source
    assert "intro.start()" in source
    assert "QTimer.singleShot(0, build_editor_window)" in source


def test_recovery_prompt_is_scheduled_after_main_window_is_revealed():
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    show = source.split("def show_main_window():", 1)[1].split("def build_editor_window():", 1)[0]
    assert "QTimer.singleShot(500, window.offer_recovery)" in show
    main_window = (ROOT / "clipi" / "ui" / "main_window.py").read_text(encoding="utf-8")
    assert "QTimer.singleShot(1400, self.offer_recovery)" not in main_window


def test_normal_launcher_is_not_a_batch_file():
    assert (ROOT / "tools" / "launchers" / "run_clipi.vbs").is_file()
    assert not (ROOT / "run_clipi.bat").exists()
    assert (ROOT / "tools" / "developer" / "run_clipi_debug.bat").is_file()
    assert not (ROOT / "setup_clipi.bat").exists()


def test_main_window_stays_hidden_until_ready():
    source = (ROOT / "clipi/ui/main_window.py").read_text(encoding="utf-8")
    startup = (ROOT / "main.py").read_text(encoding="utf-8")
    assert "WA_DontShowOnScreen, True" in source
    assert startup.count("WA_DontShowOnScreen, False") >= 2


def test_vbscript_files_are_ascii_and_have_no_utf8_bom():
    for path in (ROOT / "Create_Desktop_Shortcut.vbs", ROOT / "tools" / "launchers" / "run_clipi.vbs", ROOT / "tools" / "launchers" / "Launch_Clipi.vbs"):
        data = path.read_bytes()
        assert not data.startswith(bytes((0xEF, 0xBB, 0xBF)))
        data.decode("ascii")


def test_launch_vbs_error_message_uses_valid_single_line_expression():
    source = (ROOT / "tools" / "launchers" / "run_clipi.vbs").read_text(encoding="ascii")
    assert 'vbCrLf & appDir' in source


def test_startup_intro_sets_clipi_icon_before_native_window_is_shown():
    source = (ROOT / "main.py").read_text(encoding="utf-8")
    intro_source = source.split("class StartupIntroWindow", 1)[1].split(
        "def should_play_startup_intro", 1
    )[0]
    assert "app = QApplication.instance()" in intro_source
    assert "app.windowIcon()" in intro_source
    assert "app_icon = resolve_app_icon()" in intro_source
    assert "self.setWindowIcon(app_icon)" in intro_source
    assert intro_source.index("self.setWindowIcon(app_icon)") < intro_source.index("def start(")

