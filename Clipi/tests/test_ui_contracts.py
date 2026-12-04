from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
UI_SOURCE = ROOT / "clipi" / "ui" / "main_window.py"
SOURCE = UI_SOURCE.read_text(encoding="utf-8")


class UiRegressionContractTests(unittest.TestCase):
    def test_generic_labels_have_transparent_backgrounds(self):
        self.assertIn("QLabel {{ background: transparent; }}", SOURCE)

    def test_export_presets_page_is_scrollable(self):
        start = SOURCE.index("    def make_export_page(self):")
        end = SOURCE.index("    def select_export_preset(self, ratio: str, resolution: str = \"1080p\", quality_crf: int = 18):", start)
        page = SOURCE[start:end]
        self.assertIn("scroll = QScrollArea()", page)
        self.assertIn("preset.setMinimumHeight(166)", page)
        self.assertIn("choose.setMinimumHeight(44)", page)
        self.assertIn("scroll.setWidget(page)", page)

    def test_source_can_be_cleared_without_deleting_original(self):
        start = SOURCE.index("    def _clear_current_video_now(self):")
        end = SOURCE.index("    def load_video(", start)
        method = SOURCE[start:end]
        self.assertIn("self.player.setSource(QUrl())", method)
        self.assertIn("self.current_video = None", method)
        self.assertNotIn("unlink(", method)
        self.assertNotIn("remove(", method)

    def test_replace_video_preserves_current_source_if_picker_is_cancelled(self):
        start = SOURCE.index("    def import_video(self):")
        end = SOURCE.index("    def update_video_action_buttons(self):", start)
        method = SOURCE[start:end]
        self.assertIn("if path and self.load_video(path):", method)
        self.assertIn("Choosing Cancel in the file picker leaves the currently loaded video untouched.", method)

    def test_analysis_cancellation_defers_source_action_until_worker_finishes(self):
        self.assertIn('self.pending_video_action = "import"', SOURCE)
        self.assertIn('self.pending_video_action = "clear"', SOURCE)
        self.assertIn('if pending_action == "import":', SOURCE)
        self.assertIn('elif pending_action == "clear":', SOURCE)

    def test_manual_editor_uses_resizable_vertical_workspace_splitter(self):
        start = SOURCE.index("    def make_manual_page(self):")
        end = SOURCE.index("    def make_batch_page(self):", start)
        page = SOURCE[start:end]
        self.assertIn("QSplitter(Qt.Orientation.Vertical)", page)
        self.assertIn("manual_workspace_splitter.addWidget(editor_splitter)", page)
        self.assertIn("manual_workspace_splitter.addWidget(timeline_card)", page)
        self.assertIn("manual_workspace_splitter.setStretchFactor(0, 3)", page)
        self.assertIn("manual_workspace_splitter.setStretchFactor(1, 2)", page)

    def test_video_surface_is_bounded_and_separated_from_controls(self):
        start = SOURCE.index("    def make_manual_page(self):")
        end = SOURCE.index("    def make_batch_page(self):", start)
        page = SOURCE[start:end]
        self.assertIn("video_host.setMaximumHeight(420)", page)
        self.assertIn("self.video_widget.setMinimumSize(240, 135)", page)
        self.assertIn("controls_panel.setMinimumHeight(76)", page)
        self.assertIn("preview_card.layout().addWidget(controls_panel, 0)", page)

    def test_manual_timeline_has_independent_minimum_space(self):
        start = SOURCE.index("    def make_manual_page(self):")
        end = SOURCE.index("    def make_batch_page(self):", start)
        page = SOURCE[start:end]
        self.assertIn("timeline_card.setMinimumHeight(190)", page)
        self.assertIn("self.timeline_scroll.setMinimumHeight(112)", page)


    def test_default_brand_palette_is_neon_orange_with_violet_secondary(self):
        self.assertIn('"accent": "#FF8A24"', SOURCE)
        self.assertIn('"secondary": "#A65CFF"', SOURCE)

    def test_premium_topbar_and_page_banners_exist(self):
        self.assertIn('topbar_frame.setObjectName("topbarFrame")', SOURCE)
        self.assertIn('banner.setObjectName("pageBanner")', SOURCE)
        self.assertIn('QFrame#topbarFrame', SOURCE)
        self.assertIn('QFrame#pageBanner', SOURCE)

    def test_export_presets_show_platform_guidance(self):
        self.assertIn('YouTube Shorts', SOURCE)
        self.assertIn('Instagram Reels', SOURCE)
        self.assertIn('Facebook Reels', SOURCE)
        self.assertIn('QFrame#platformChip', SOURCE)

    def test_ai_ratio_choices_show_platform_icon_and_label(self):
        self.assertIn('platform_icons = {"9:16": "instagram", "16:9": "youtube"', SOURCE)
        self.assertIn('button.setIcon(QIcon(str(icon_path)))', SOURCE)
        self.assertIn('"9:16  ·  Reels"', SOURCE)
        self.assertIn('"16:9  ·  YouTube"', SOURCE)

    def test_settings_has_offline_help_center_and_pdf_download(self):
        self.assertIn('Open How to Use Clipi', SOURCE)
        self.assertIn('Download User Manual (PDF)', SOURCE)
        self.assertIn('def open_help_center(self):', SOURCE)
        self.assertIn('def download_user_manual(self):', SOURCE)

    def test_progress_ring_uses_smooth_value_animation(self):
        self.assertIn('QVariantAnimation(self)', SOURCE)
        self.assertIn('self._progress_animation.setDuration(260)', SOURCE)

    def test_analysis_ring_bar_and_status_share_the_same_animated_value(self):
        ring_start = SOURCE.index("class ProgressRing(QWidget):")
        ring_end = SOURCE.index("class TimelineScrollArea(QScrollArea):", ring_start)
        ring = SOURCE[ring_start:ring_end]
        self.assertIn("valueChanged = Signal(int)", ring)
        self.assertIn("self.valueChanged.emit(self._value)", ring)
        self.assertIn("def setValue(self, value: int, animate: bool = True):", ring)
        self.assertIn("self.analysis_ring.valueChanged.connect(self.sync_analysis_progress_display)", SOURCE)
        sync_start = SOURCE.index("    def sync_analysis_progress_display(self, value: int):")
        sync_end = SOURCE.index("    def on_ai_analysis_ready(self, result: dict):", sync_start)
        sync_method = SOURCE[sync_start:sync_end]
        self.assertIn("self.analysis_progress.setValue(value)", sync_method)
        self.assertIn("self._analysis_stage_text}  ·  {value}%", sync_method)
        progress_start = SOURCE.index("    def on_analysis_progress(self, value: int, stage: str):")
        progress_end = SOURCE.index("    def sync_analysis_progress_display", progress_start)
        progress_method = SOURCE[progress_start:progress_end]
        self.assertIn("self.analysis_ring.setValue(value)", progress_method)
        self.assertIn("self.sync_analysis_progress_display(self.analysis_ring.value())", progress_method)
        self.assertNotIn("self.analysis_progress.setValue(value)", progress_method)

    def test_export_indicators_share_one_smooth_canonical_percentage(self):
        apply_start = SOURCE.index("    def _apply_export_progress_display(self, value):")
        apply_end = SOURCE.index("    def sync_export_progress_display(self, value: int, animate: bool = True):", apply_start)
        apply_method = SOURCE[apply_start:apply_end]
        self.assertIn("self.export_progress.setValue(progress)", apply_method)
        self.assertIn("self.export_ring.setValue(progress, animate=False)", apply_method)
        self.assertIn("self.export_page_progress.setValue(progress)", apply_method)
        self.assertIn("self.export_page_ring.setValue(progress, animate=False)", apply_method)
        self.assertIn("self.export_monitor_progress.setValue(progress)", apply_method)
        self.assertIn("self.export_monitor_ring.setValue(progress, animate=False)", apply_method)
        self.assertIn('self.export_monitor_percent_label.setText(f"{progress}%")', apply_method)

        sync_start = SOURCE.index("    def sync_export_progress_display(self, value: int, animate: bool = True):")
        sync_end = SOURCE.index("    def on_export_progress(self, value: int):", sync_start)
        sync_method = SOURCE[sync_start:sync_end]
        self.assertIn("animation.setStartValue(current)", sync_method)
        self.assertIn("animation.setEndValue(target)", sync_method)
        self.assertIn("animation.start()", sync_method)

    def test_large_export_monitor_is_below_export_actions_and_receives_worker_metrics(self):
        action_pos = SOURCE.index("result_card.layout().addLayout(candidate_actions)")
        monitor_pos = SOURCE.index('"✧  LIVE EXPORT MONITOR"', action_pos)
        table_pos = SOURCE.index("self.candidate_table = QTableWidget(0, 7)", monitor_pos)
        self.assertLess(action_pos, monitor_pos)
        self.assertLess(monitor_pos, table_pos)
        self.assertIn("self.export_monitor_card.setVisible(False)", SOURCE)
        self.assertIn("self.export_monitor_card.setVisible(True)", SOURCE)
        self.assertIn("self.export_worker.progressMetrics.connect(self.on_export_metrics)", SOURCE)
        self.assertIn('"clip_percent": clip_percent', (ROOT / "clipi" / "exporter.py").read_text(encoding="utf-8"))

    def test_about_page_contains_capability_summary(self):
        self.assertIn('aboutCapabilities', SOURCE)
        self.assertIn('CREATIVE CONTROL.  LOCAL AI.  PROFESSIONAL RESULTS.', SOURCE)

    def test_ai_analysis_has_five_visible_processing_stages(self):
        self.assertIn('"Prepare source media", "Scan video frames", "Detect scenes and motion",', SOURCE)
        self.assertIn('"Analyze audio and speech", "Rank highlight candidates",', SOURCE)

    def test_topbar_project_badge_updates_for_source_and_project_state(self):
        self.assertIn('self.top_project_badge.setText("SOURCE · LOADED")', SOURCE)
        self.assertIn('self.top_project_badge.setText("PROJECT · SAVED")', SOURCE)
        self.assertIn('self.top_project_badge.setText("LOCAL · READY")', SOURCE)

    def test_dashboard_has_scroll_safe_quick_workflow_and_ai_status(self):
        start = SOURCE.index("    def make_dashboard_page(self):")
        end = SOURCE.index("    def make_analysis_page(self):", start)
        page = SOURCE[start:end]
        self.assertIn('scroll.setWidgetResizable(True)', page)
        self.assertIn('CREATE AMAZING VIDEOS IN 3 SIMPLE STEPS', page)
        self.assertIn('Open AI Auto Edit', page)
        self.assertIn('Open Export Presets', page)
        self.assertIn('self.dashboard_ai_engine_value', page)

    def test_all_scrollbars_follow_the_active_theme_and_use_accent_handles(self):
        self.assertIn("QScrollBar:vertical {{ background: {t['panel']}", SOURCE)
        self.assertIn("QScrollBar:horizontal {{ background: {t['panel']}", SOURCE)
        self.assertIn("QAbstractScrollArea::corner {{ background: {t['bg']}", SOURCE)
        self.assertIn("{t['accent']}", SOURCE)
        self.assertIn("QScrollBar::handle:vertical:hover", SOURCE)
        self.assertIn("QScrollBar::handle:horizontal:hover", SOURCE)

    def test_window_icon_prefers_multiresolution_clipi_ico(self):
        self.assertIn('app_dir() / "assets" / "clipi.ico"', SOURCE)
        self.assertIn('self.setWindowIcon(app_icon)', SOURCE)

    def test_main_process_sets_clipi_icon_and_windows_app_identity(self):
        main_source = (Path(__file__).resolve().parents[1] / "main.py").read_text(encoding="utf-8")
        self.assertIn("SetCurrentProcessExplicitAppUserModelID", main_source)
        self.assertIn("NahianKabirSiam.Clipi.AdvancedAIVideoEditor", main_source)
        self.assertIn("app.setWindowIcon(app_icon)", main_source)
        self.assertIn('"clipi.ico"', main_source)

    def test_smart_focus_exposes_optional_local_person_detector_and_speech_cues(self):
        self.assertIn("Browse Local Detector", SOURCE)
        self.assertIn("def browse_person_model(self):", SOURCE)
        self.assertIn("speech_segments=self.transcript_segments", SOURCE)
        self.assertIn('audio_samples=(self.analysis_data or {}).get("audio_samples", [])', SOURCE)
        self.assertIn("person_model_path=self.person_model_path", SOURCE)

    def test_reel_candidate_ranking_runs_in_a_background_qthread(self):
        self.assertIn("class CandidateWorker(QThread):", SOURCE)
        self.assertIn("self.candidate_worker.start()", SOURCE)
        start = SOURCE.index("    def create_clip_candidates(self):")
        end = SOURCE.index("    def on_clip_candidates_ready", start)
        method = SOURCE[start:end]
        self.assertNotIn("rank_clip_candidates(", method)
        self.assertIn("Finding the best Reel moments in the background", method)

    def test_voice_transcript_can_auto_create_animated_text_layers(self):
        self.assertIn("auto_voice_text_check", SOURCE)
        self.assertIn("def _create_transcript_text_overlays(self)", SOURCE)
        self.assertIn("if self.auto_voice_text_check.isChecked():", SOURCE)
        self.assertIn('"animation": "Pop In" if words else "Fade In"', SOURCE)

    def test_speech_model_can_be_downloaded_locally_by_explicit_user_action(self):
        self.assertIn('Download Base Speech Model', SOURCE)
        runtime_source = (ROOT / "clipi" / "speech_helper.py").read_text(encoding="utf-8")
        self.assertIn('repo = f"Systran/faster-whisper-{args.model}"', runtime_source)
        self.assertIn('snapshot_download(repo_id=repo, local_dir=str(target)', runtime_source)
        self.assertIn('def download_recommended_speech_model(self):', SOURCE)
        self.assertIn('def start_one_click_auto_caption(self):', SOURCE)
        self.assertIn('class SpeechEngineSetupWorker(QThread):', SOURCE)
        self.assertIn('class VoiceTranscriptionWorker(QThread):', SOURCE)

    def test_caption_style_gallery_has_live_samples_and_applies_styles(self):
        studios = (ROOT / "clipi" / "ui" / "studios.py").read_text(encoding="utf-8")
        self.assertIn("CAPTION STYLE GALLERY", studios)
        for style in ("Karaoke", "Deep Diver", "Beastly", "Pod P", "Purple Pop", "Mint Impact", "Neon Glow"):
            self.assertIn(style, studios)
        self.assertIn("captionStyleSelected = Signal(str)", studios)
        self.assertIn("def apply_caption_style_to_all(self, style_name: str):", SOURCE)
        self.assertIn('data["default_caption_style"] = self.default_caption_style', SOURCE)
        self.assertIn('self.text_studio.spokenLanguageChanged.connect(self.on_speech_language_changed)', SOURCE)
        self.assertIn('data["speech_language"] = self.speech_language', SOURCE)

    def test_video_studio_controls_are_connected_to_real_export_settings(self):
        self.assertIn("def open_video_studio(self):", SOURCE)
        self.assertIn("Enable Video Enhancement for Export", SOURCE)
        self.assertIn("video_enhance=self.video_enhance_check.isChecked()", SOURCE)
        self.assertIn('data["video_profile"] = dict(self.video_profile)', SOURCE)

    def test_fullscreen_preview_uses_a_dedicated_window_with_escape_and_exit_button(self):
        self.assertIn("class FullscreenPreviewDialog(QDialog):", SOURCE)
        self.assertIn('QShortcut(QKeySequence(Qt.Key.Key_Escape), self)', SOURCE)
        self.assertIn('self._escape_shortcut.setContext(Qt.ShortcutContext.ApplicationShortcut)', SOURCE)
        self.assertIn('exit_button = QPushButton("↙  Exit Full Screen")', SOURCE)
        self.assertIn('def keyPressEvent(self, event):', SOURCE)
        self.assertIn('if event.key() == Qt.Key.Key_Escape:', SOURCE)

    def test_fullscreen_preview_restores_embedded_video_output_and_editor_focus(self):
        self.assertIn('self.player.setVideoOutput(dialog.video_widget)', SOURCE)
        self.assertIn('self.player.setVideoOutput(self.video_widget)', SOURCE)
        self.assertIn('def exit_fullscreen(self):', SOURCE)
        self.assertIn('self.fullscreen_btn.setToolTip("Fullscreen preview")', SOURCE)
        self.assertIn('self.activateWindow()', SOURCE)
        close_start = SOURCE.rindex("    def closeEvent(self, event):")
        close_body = SOURCE[close_start:]
        self.assertIn('self.exit_fullscreen()', close_body)
        self.assertIn('self._begin_safe_shutdown()', close_body)
        self.assertIn('self._all_background_workers()', close_body)
        self.assertIn('self.autosave_project(force=True)', close_body)

    def test_candidate_result_carries_requested_count_into_gui_callback(self):
        worker_start = SOURCE.index("class CandidateWorker(QThread):")
        worker_end = SOURCE.index("class SpeechEngineSetupWorker(QThread):", worker_start)
        worker = SOURCE[worker_start:worker_end]
        self.assertIn("result_ready = Signal(list, int)", worker)
        self.assertIn("self.result_ready.emit(candidates, self.requested_count)", worker)
        callback_start = SOURCE.index("    def on_clip_candidates_ready(")
        callback_end = SOURCE.index("    def on_clip_candidates_failed", callback_start)
        callback = SOURCE[callback_start:callback_end]
        self.assertIn("def on_clip_candidates_ready(self, candidates: list, requested_count: int):", callback)
        self.assertIn("if len(self.candidates) < requested_count:", callback)

    def test_speech_setup_and_model_download_can_be_cancelled(self):
        worker_block = SOURCE[SOURCE.index("class SpeechEngineSetupWorker(QThread):"):SOURCE.index("class VoiceTranscriptionWorker(QThread):")]
        self.assertIn("def cancel(self):", worker_block)
        self.assertIn("cancel=lambda: self._cancel_requested", worker_block)
        self.assertIn("Do you want to exit Clipi?", SOURCE)
        self.assertIn("self._close_after_speech_cancel", SOURCE)
        self.assertIn("self._exit_confirmed = True", SOURCE)

    def test_smart_crop_selection_is_not_silently_replaced_by_blur_fill(self):
        exporter = (ROOT / "clipi" / "exporter.py").read_text(encoding="utf-8")
        block_start = exporter.index('                if self.mode == "smart_crop":')
        block_end = exporter.index("                if self._cancel_requested:", block_start)
        block = exporter[block_start:block_end]
        self.assertNotIn('clip_mode = "blur_fill"', block)
        self.assertIn("applying a stable center crop as selected", block)
        self.assertIn("Smart Crop is active", block)


if __name__ == "__main__":
    unittest.main()

    def test_text_studio_is_wrapped_in_a_resizable_vertical_scroll_area(self):
        studios = (ROOT / "clipi" / "ui" / "studios.py").read_text(encoding="utf-8")
        text_start = studios.index("class TextStudioWidget(QWidget):")
        text_end = studios.index("    def _select_caption_style(", text_start)
        page = studios[text_start:text_end]
        self.assertIn('scroll.setObjectName("textStudioScroll")', page)
        self.assertIn("scroll.setWidgetResizable(True)", page)
        self.assertIn("scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)", page)
        self.assertIn("root.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)", page)
        self.assertIn("scroll.setWidget(content)", page)

    def test_caption_gallery_rows_and_cards_have_non_overlapping_minimum_height(self):
        studios = (ROOT / "clipi" / "ui" / "studios.py").read_text(encoding="utf-8")
        self.assertIn("self.caption_style_grid.setRowMinimumHeight(0, 140)", studios)
        self.assertIn("self.caption_style_grid.setRowMinimumHeight(1, 140)", studios)
        self.assertIn("self.setMinimumHeight(140)", studios)
        self.assertIn("gallery.setMinimumHeight(450)", studios)

    def test_text_editor_and_caption_layers_keep_independent_vertical_space(self):
        studios = (ROOT / "clipi" / "ui" / "studios.py").read_text(encoding="utf-8")
        self.assertIn("editor.setMinimumHeight(630)", studios)
        self.assertIn("timeline.setMinimumHeight(500)", studios)
        self.assertIn("self.text_input.setMinimumHeight(132)", studios)
        self.assertIn("self.items_table.setMinimumHeight(340)", studios)
        self.assertIn("edit_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)", studios)
        self.assertIn("timeline_layout.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)", studios)

    def test_text_studio_keeps_caption_and_animation_actions_connected(self):
        studios = (ROOT / "clipi" / "ui" / "studios.py").read_text(encoding="utf-8")
        text_start = studios.index("class TextStudioWidget(QWidget):")
        text_end = studios.index("    def _select_caption_style(", text_start)
        page = studios[text_start:text_end]
        self.assertIn("self.voice_button.clicked.connect(self.generateFromVoiceRequested.emit)", page)
        self.assertIn("self.animation_button.clicked.connect(self.openAnimationStudioRequested.emit)", page)
        self.assertIn("self.add_button.clicked.connect(self._add_clicked)", page)
        self.assertIn("self.update_button.clicked.connect(self._update_clicked)", page)
        self.assertIn("self.delete_button.clicked.connect(self._delete_clicked)", page)


def test_direct_link_import_is_exposed_and_runs_in_a_background_worker():
    assert 'QPushButton("↗  Import Link")' in SOURCE
    assert "class DirectVideoImportWorker(QThread):" in SOURCE
    assert "def import_video_from_link(self):" in SOURCE
    assert "def cancel_video_link_import(self):" in SOURCE
    assert "Download to This PC" in SOURCE
    assert "self.link_import_worker.start()" in SOURCE


def test_social_links_are_not_scraped_and_direct_download_is_local():
    link_source = (ROOT / "clipi" / "link_import.py").read_text(encoding="utf-8")
    assert "does not scrape platform pages" in link_source
    assert "_validate_public_https_url(clean_url)" in link_source
    assert "os.replace(temporary, target)" in link_source
    assert '/ "Clipi" / "Imports"' in SOURCE


def test_no_speech_popup_displays_actual_diagnostic_status():
    start = SOURCE.index("    def on_voice_transcription_completed(self, segments: list, status: str):")
    end = SOURCE.index("    def on_voice_transcription_failed", start)
    method = SOURCE[start:end]
    assert 'detail = str(status or "Speech recognition returned no transcript.")' in method
    assert "Speech Recognition Needs Attention" in method
    assert "choose another speech model" not in method


class LargeBatchAndWatermarkUiTests(unittest.TestCase):
    def test_reel_count_presets_include_requested_300_batch_sizes(self):
        for count in (1, 2, 5, 10, 20, 50, 100, 200, 300):
            self.assertIn(f"for count in (1, 2, 5, 10, 20, 50, 100, 200, 300):", SOURCE)
        self.assertIn("self.reel_count_spin.setRange(1, 300)", SOURCE)
        self.assertIn("min(300, max(1, int(self.settings.get(\"reel_count\", 5))))", SOURCE)

    def test_sidebar_watermark_item_is_directly_after_manual_edit(self):
        nav_start = SOURCE.index("NAV_ITEMS = [")
        nav_end = SOURCE.index("]", nav_start)
        nav = SOURCE[nav_start:nav_end]
        self.assertLess(nav.index('("Manual Edit", "manual")'), nav.index('("Watermark Remover", "watermark")'))
        self.assertLess(nav.index('("Watermark Remover", "watermark")'), nav.index('("Batch Clips", "batch")'))
        self.assertIn('"watermark": 9', SOURCE)

    def test_watermark_studio_exposes_content_aware_and_legacy_engines(self):
        self.assertIn('"Content-aware Inpaint · Telea (Recommended)", "telea"', SOURCE)
        self.assertIn('"Smooth Structure · Navier–Stokes", "ns"', SOURCE)
        self.assertIn('"Fast Delogo · Legacy", "delogo"', SOURCE)
        self.assertIn('method=self.method', SOURCE)
        self.assertIn('inpaint_radius=self.inpaint_radius', SOURCE)

    def test_watermark_cleanup_is_opt_in_and_permission_scoped(self):
        self.assertIn("Remove my own fixed-position watermark", SOURCE)
        self.assertIn("watermark_cleanup_active_for_current_source", SOURCE)
        self.assertIn("Path(self.current_video).resolve() == Path(self.watermark_cleanup_source).resolve()", SOURCE)
        self.assertIn("Do not use to remove another creator's attribution", SOURCE)


class PublicLinkAssistantUiTests(unittest.TestCase):
    def test_platform_page_link_has_open_and_local_import_assistant(self):
        self.assertIn("Open Platform Link", SOURCE)
        self.assertIn("Import Authorized Local Copy", SOURCE)
        self.assertIn("QDesktopServices.openUrl(QUrl(value))", SOURCE)
        self.assertIn("authorized local copy", SOURCE)


    def test_standalone_watermark_studio_has_manual_and_auto_modes(self):
        self.assertIn('("Watermark Remover", "watermark")', SOURCE)
        self.assertIn('self.stack.addWidget(self.make_watermark_page())', SOURCE)
        start = SOURCE.index("    def make_watermark_page(self):")
        end = SOURCE.index("    def import_watermark_video(self):", start)
        page = SOURCE[start:end]
        self.assertIn("Manual Select", page)
        self.assertIn("Auto Detect", page)
        self.assertIn("Remove Watermark & Export", page)
        self.assertIn("I own this video or have permission", page)
        self.assertIn("No Reel generation required", page)

    def test_watermark_cleanup_runs_in_background_and_preserves_source(self):
        self.assertIn("class WatermarkDetectionWorker(QThread):", SOURCE)
        self.assertIn("class WatermarkRemovalWorker(QThread):", SOURCE)
        self.assertIn("run_watermark_removal(", (ROOT / "clipi" / "watermark.py").read_text(encoding="utf-8"))
        watermark_source = (ROOT / "clipi" / "watermark.py").read_text(encoding="utf-8")
        self.assertIn("atomic_replace_if_unchanged(temporary_output, output, destination_state)", watermark_source)
        self.assertIn("def _unique_partial_output(output: Path)", watermark_source)
        self.assertIn("self.watermark_remove_worker.start()", SOURCE)
        self.assertIn("def cancel_watermark_removal(self):", SOURCE)


class IntegratedWatermarkWorkflowTests(unittest.TestCase):
    def test_ai_auto_edit_exposes_watermark_studio_and_cleanup_status(self):
        self.assertIn('"✧  WATERMARK CLEANUP + OUTPUT FORMAT"', SOURCE)
        self.assertIn('self.open_watermark_studio_from_current(1)', SOURCE)
        self.assertIn('def apply_watermark_to_ai_export(self):', SOURCE)
        self.assertIn('watermark_region=self.watermark_region if self.watermark_cleanup_active_for_current_source() else None', SOURCE)
        self.assertIn('Path(self.current_video).resolve() == Path(self.watermark_cleanup_source).resolve()', SOURCE)
        self.assertIn('self.ai_watermark_status_label', SOURCE)

    def test_sidebar_watermark_workspace_keeps_standalone_entry_and_both_continue_routes(self):
        self.assertIn('button.clicked.connect(self.open_standalone_watermark_page)', SOURCE)
        self.assertIn('def open_standalone_watermark_page(self):', SOURCE)
        self.assertIn('self.watermark_continue_ai_btn.setVisible(True)', SOURCE)
        self.assertIn('self.watermark_continue_manual_btn.setVisible(True)', SOURCE)

    def test_manual_edit_exposes_watermark_cleanup_entry_point(self):
        self.assertIn('self.manual_watermark_btn = QPushButton("✧  Watermark Cleanup Studio")', SOURCE)
        self.assertIn('self.open_watermark_studio_from_current(2)', SOURCE)
        self.assertIn('def open_watermark_studio_from_current(self, return_page: int):', SOURCE)

    def test_watermark_preview_shows_selected_output_ratio_crop_guide(self):
        self.assertIn("def set_target_ratio(self, ratio: str | None):", SOURCE)
        self.assertIn("self.watermark_preview.set_target_ratio(self.watermark_output_ratio)", SOURCE)
        self.assertIn("QColor(5, 8, 16, 150)", SOURCE)
        self.assertIn('QColor("#35D9FF")', SOURCE)

    def test_watermark_studio_has_platform_format_choices_and_editor_continuation(self):
        self.assertIn('("9:16", "9:16 · Reels", "instagram"', SOURCE)
        self.assertIn('("16:9", "16:9 · YouTube", "youtube"', SOURCE)
        self.assertIn('self.watermark_apply_ai_btn', SOURCE)
        self.assertIn('self.watermark_continue_ai_btn', SOURCE)
        self.assertIn('self.watermark_continue_manual_btn', SOURCE)
        self.assertIn('def set_watermark_output_ratio(self, ratio: str):', SOURCE)

    def test_ai_cleanup_is_bound_to_the_video_it_was_selected_for(self):
        self.assertIn('def watermark_cleanup_active_for_current_source(self) -> bool:', SOURCE)
        self.assertIn('watermark_region=self.watermark_region if self.watermark_cleanup_active_for_current_source() else None', SOURCE)
        self.assertIn('not self.watermark_cleanup_source', SOURCE)

    def test_clean_copy_can_continue_to_ai_or_manual_and_keeps_source_safe(self):
        self.assertIn('self.load_video(output_path, navigate_to_analysis=(continue_target == 1))', SOURCE)
        self.assertIn('QTimer.singleShot(250, self.detect_scenes)', SOURCE)
        self.assertIn('self.navigate(2)', SOURCE)
        self.assertIn('def cancel_watermark_removal(self):', SOURCE)
        self.assertIn('The original source remains unchanged', SOURCE)


def test_large_batch_export_has_confirmation_and_clear_output_duration():
    assert "if len(selected) >= 50:" in SOURCE
    assert "Large Reel batch" in SOURCE
    assert "minutes of finished video" in SOURCE
    assert "completed MP4 files will remain saved" in SOURCE or "Previously completed MP4 files are retained" in SOURCE


def test_large_batch_progress_reports_current_clip_and_overall_percent():
    exporter = (ROOT / "clipi" / "exporter.py").read_text(encoding="utf-8")
    assert 'f"Clip {clip_index}/{clip_total} · Rendering {clip_percent}% · "' in exporter
    assert 'f"Batch {percent}%"' in exporter
    assert 'f"Completed {index}/{len(self.candidates)} Reels · batch {batch_percent}% · "' in exporter
    assert '"current": None' in exporter
    assert '"temporary_output": str(temp_output_path)' in exporter
    assert 'suffix=".partial.mp4", dir=str(output_dir)' in exporter
    assert 'publish_without_overwrite(temp_output_path, output_path)' in exporter
    assert 'manifest_path = workspace.manifest_path' in exporter
    assert 'output_dir / ".clipi_batch_manifest.json"' not in exporter
    assert 'cleanup_batch_staging(self._workspace)' in exporter


class ProfessionalRedesignWorkspaceTests(unittest.TestCase):
    def test_new_workspaces_are_registered_without_shifting_existing_pages(self):
        self.assertIn('("Enhancement Studio", "enhancement")', SOURCE)
        self.assertIn('("Smart Crop / Reframe", "reframe")', SOURCE)
        self.assertIn('"enhancement": 11, "reframe": 12', SOURCE)
        self.assertIn("self.stack.addWidget(self.make_enhancement_page())", SOURCE)
        self.assertIn("self.stack.addWidget(self.make_reframe_page())", SOURCE)

    def test_new_local_render_tools_use_real_ffmpeg_filters(self):
        self.assertIn("class LocalFFmpegRenderWorker(QThread)", SOURCE)
        self.assertIn('filters.append("hqdn3d=1.5:1.5:6:6")', SOURCE)
        self.assertIn("unsharp=5:5:", SOURCE)
        self.assertIn("eq=saturation=", SOURCE)
        self.assertIn("crop='min(iw,ih*", SOURCE)
        self.assertIn("stderr=subprocess.STDOUT", SOURCE)


class FinalPolishReleaseBlockerTests(unittest.TestCase):
    def setUp(self):
        self.editor_source = (ROOT / "clipi" / "ui" / "professional_editor.py").read_text(encoding="utf-8")
        self.timeline_source = (ROOT / "clipi" / "timeline_model.py").read_text(encoding="utf-8")

    def test_inspector_controls_are_shown_for_the_selected_clip_type(self):
        selection = self.editor_source.split("def _selection_changed(", 1)[1].split("def _selected_clip(", 1)[0]
        self.assertIn('self.include_audio_check.setVisible(kind == "video" and has_audio)', selection)
        self.assertIn('self.volume_spin.setVisible(kind == "audio" or (kind == "video" and has_audio))', selection)
        self.assertIn('self.clip_text_edit.setVisible(kind == "text")', selection)
        self.assertIn('self.media_in_spin.setVisible(kind != "text")', selection)

    def test_selected_track_receives_new_clips_and_ids_are_unique(self):
        self.assertIn("item[\"id\"] == self.timeline.active_track_id and item[\"kind\"] == kind", self.editor_source)
        self.assertIn("uuid.uuid4().hex[:10]", self.editor_source)
        self.assertIn('self.timeline.selected = (track["id"], clip_id)', self.editor_source)

    def test_same_kind_track_drag_and_drop_is_supported(self):
        self.assertIn('"target_track_id"', self.editor_source)
        self.assertIn('source_track["kind"] == target_track["kind"]', self.editor_source)
        self.assertIn('source_track["clips"].remove(clip)', self.editor_source)
        self.assertIn('target_track["clips"].append(clip)', self.editor_source)

    def test_timeline_preview_supports_original_and_validated_proxy_media(self):
        self.assertIn("QMediaPlayer(self)", self.editor_source)
        self.assertIn("QVideoWidget(preview_panel)", self.editor_source)
        self.assertIn("proxy_is_valid(source, proxy)", self.editor_source)
        self.assertIn("final export uses the original video", self.editor_source)

    def test_subtitle_changes_synchronize_generated_timeline_text_only(self):
        self.assertIn("sync_transcript_text_clips(", SOURCE)
        self.assertIn('"source": "transcript"', self.timeline_source)
        self.assertIn('marked or linked or legacy_match', self.timeline_source)
        self.assertIn('if not (marked or linked or legacy_match)', self.timeline_source)
