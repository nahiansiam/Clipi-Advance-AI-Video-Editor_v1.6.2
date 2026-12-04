from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
SOURCE = (ROOT / "clipi" / "ui" / "main_window.py").read_text(encoding="utf-8")


def method_block(name: str, next_name: str) -> str:
    start = SOURCE.index(f"    def {name}(")
    end = SOURCE.index(f"    def {next_name}(", start)
    return SOURCE[start:end]


class WatermarkContinueWorkflowTests(unittest.TestCase):
    def test_continue_button_is_above_output_location_and_clean_export(self):
        start = SOURCE.index("    def make_watermark_page(self):")
        end = SOURCE.index("    def update_watermark_engine_help(self", start)
        page = SOURCE[start:end]
        continue_pos = page.index('QPushButton("✦  Remove Watermark & Continue to AI Auto Edit")')
        location_pos = page.index('QLabel("CLEAN COPY SAVE LOCATION')
        export_pos = page.index('QPushButton("✧  Remove Watermark & Export Clean Copy")')
        self.assertLess(continue_pos, location_pos)
        self.assertLess(location_pos, export_pos)
        self.assertIn('QPushButton("Browse Location")', page)

    def test_continue_does_not_require_user_to_choose_output_path(self):
        controls = method_block("update_watermark_controls", "_project_json_default")
        self.assertIn("can_continue = bool(", controls)
        self.assertIn("self.watermark_continue_ai_btn.setEnabled(can_continue)", controls)
        self.assertNotIn("watermark_output_edit.text().strip()", controls.split("can_continue = bool(", 1)[1].split("self.watermark_remove_btn", 1)[0])

        start = method_block("start_watermark_removal", "on_watermark_removal_progress")
        self.assertIn("if continue_target in (1, 2):", start)
        self.assertIn("self.next_watermark_output_path(self.watermark_source_path)", start)

    def test_continue_uses_a_new_filename_instead_of_overwriting_existing_copy(self):
        start = method_block("start_watermark_removal", "on_watermark_removal_progress")
        self.assertIn("if output.exists() and continue_target in (1, 2):", start)
        self.assertIn("self.next_available_output_path(output)", start)
        self.assertIn("self.watermark_transition_checkpoint = self.write_watermark_transition_checkpoint()", start)

    def test_continue_waits_for_active_ai_jobs_before_switching_source(self):
        start = method_block("start_watermark_removal", "on_watermark_removal_progress")
        self.assertIn("active_jobs = self._active_media_workers()", start)
        self.assertIn('("AI analysis", self.analysis_worker)', SOURCE)
        self.assertIn('("Reel generation", self.candidate_worker)', SOURCE)
        self.assertIn('("Reel export", self.export_worker)', SOURCE)
        self.assertIn('("proxy creation", self.proxy_worker)', SOURCE)
        self.assertIn("Your current workspace will remain unchanged.", start)

    def test_workspace_checkpoint_contains_analysis_candidates_and_text_layers(self):
        snapshot = method_block("project_snapshot_data", "write_watermark_transition_checkpoint")
        for field in (
            '"analysis_data"', '"transcript_segments"', '"candidates"',
            '"selected_candidate_ids"', '"text_overlays"', '"project_settings"',
        ):
            self.assertIn(field, snapshot)
        checkpoint = method_block("write_watermark_transition_checkpoint", "start_watermark_removal")
        self.assertIn('"Recovery"', checkpoint)
        self.assertIn(".clipi", checkpoint)

    def test_same_source_continue_restores_previous_analysis_and_candidate_work(self):
        start = method_block("on_watermark_removal_completed", "on_watermark_removal_failed")
        self.assertIn("reuse_previous_ai_work", start)
        self.assertIn("self.restore_project_contents(transition_snapshot, restore_theme=False)", start)
        self.assertIn("previous analysis, selected Reel candidates and text layers were restored", start)

    def test_project_open_uses_shared_restore_routine(self):
        open_project = method_block("open_project", "browse_person_model")
        self.assertIn("self.restore_project_contents(data, restore_theme=True)", open_project)
        self.assertNotIn("self.on_scenes_ready", open_project)

    def test_watermark_navigation_remains_below_manual_edit(self):
        nav = SOURCE.split("NAV_ITEMS = [", 1)[1].split("]", 1)[0]
        manual = nav.index('(\"Manual Edit\", \"manual\")')
        watermark = nav.index('(\"Watermark Remover\", \"watermark\")')
        batch = nav.index('(\"Batch Clips\", \"batch\")')
        self.assertLess(manual, watermark)
        self.assertLess(watermark, batch)


if __name__ == "__main__":
    unittest.main()
