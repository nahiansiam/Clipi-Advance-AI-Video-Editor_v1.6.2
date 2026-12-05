"""Source-contract tests for the v1.4.0 Aurora interface layer (no Qt needed)."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
WINDOW = (ROOT / "clipi" / "ui" / "main_window.py").read_text(encoding="utf-8")
MODERN = (ROOT / "clipi" / "ui" / "modern.py").read_text(encoding="utf-8")


class AuroraUiContractTests(unittest.TestCase):
    def test_modern_layer_is_appended_after_base_stylesheet(self):
        self.assertIn('""" + modern_stylesheet(t, s, app_dir() / "assets"))', WINDOW)

    def test_every_custom_paint_event_is_guarded(self):
        self.assertEqual(MODERN.count("def paintEvent"), MODERN.count("@safe_paint\n    def paintEvent"))

    def test_home_page_provides_status_labels_used_by_window(self):
        for name in ("dashboard_video_value", "dashboard_scene_value", "dashboard_project_value",
                     "dashboard_export_value", "dashboard_storage_value", "dashboard_ffmpeg_value",
                     "dashboard_gpu_value", "dashboard_ai_engine_value", "dashboard_engine_rows"):
            self.assertIn(name, MODERN)

    def test_guide_polling_never_raises(self):
        body = WINDOW[WINDOW.index("    def refresh_guide(self):"):WINDOW.index("    def _navigate_named")]
        self.assertIn("except Exception:", body)

    def test_navigation_order_and_pages_unchanged(self):
        self.assertIn('("Manual Edit", "manual")', WINDOW)
        self.assertIn("NAV_PAGE_INDEX", WINDOW)
        self.assertIn("def make_dashboard_page(self):", WINDOW)

    def test_command_palette_shortcut(self):
        self.assertIn('QKeySequence("Ctrl+K")', WINDOW)

    def test_command_palette_has_opaque_theme_surfaces(self):
        body = MODERN[MODERN.index("class CommandPalette"):MODERN.index("class HomePage")]
        self.assertNotIn("WA_TranslucentBackground", body)
        self.assertNotIn("windowOpacity", body)
        self.assertIn("WA_StyledBackground", body)
        self.assertIn("setWordWrap(True)", body)
        styles = MODERN[MODERN.index('add(_rule("QDialog#commandPalette"'):MODERN.index("# --- home page")]
        self.assertIn('"background": panel, "color": text', styles)
        self.assertIn('"background": panel2, "color": text', styles)
        self.assertIn('"background": accent, "color": readable_on(accent)', styles)

    def test_quit_button_is_present_at_the_end_of_the_topbar(self):
        self.assertIn('self.quit_btn = QPushButton("⏻  Quit")', WINDOW)
        self.assertIn('self.quit_btn.setObjectName("dangerButton")', WINDOW)
        self.assertIn("self.quit_btn.clicked.connect(self.close)", WINDOW)

    def test_window_close_uses_english_yes_no_confirmation(self):
        close_start = WINDOW.rindex("    def closeEvent(self, event):")
        close_method = WINDOW[close_start:]
        self.assertIn('"Exit Clipi?"', close_method)
        self.assertIn('"Do you want to exit Clipi?"', close_method)
        self.assertIn("QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No", close_method)
        self.assertIn("QMessageBox.StandardButton.No", close_method)
        self.assertIn("self._exit_confirmed = True", close_method)
        self.assertIn("event.ignore()", close_method)


if __name__ == "__main__":
    unittest.main()
