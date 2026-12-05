## v1.6.2 — Stability & Professional Upgrade
- Fixed multi-track export duration so muted tracks do not extend the rendered video with blank frames; the editable timeline ruler still retains muted clip positions.
- Added local Whisper model fingerprints to the analysis cache, invalidating stale transcript text when the selected model changes while reusing visual/audio analysis.
- Protected manual title clips from transcript synchronization collisions and added regression coverage.
- Added cooperative cancellation for candidate ranking and scene detection workers.
- Improved YOLO subject selection with temporal continuity scoring and file-size-aware detector cache validation.
- Added optional offline zero-shot semantic transcript ranking using a user-selected local NLI model (`local_files_only=True`).
- Added FFmpeg/FFprobe Setup Wizard with executable version checks and persisted local tool directory.
- Intel Quick Sync is enabled only after a real synthetic-frame encode succeeds; failed device initialization falls back to libx264.
- Added adjustable H.264 CRF controls for Reel and multi-track exports, timeline mute/unmute, and trim-bounded preview playback.
- Added `RUN_CLIPI_WINDOWS.bat`, updated documentation and release QA report.

## v1.6.1 — Final Polish & Release Preparation
- Fixed clip-type-aware Inspector visibility and value loading for video, audio and text timeline clips.
- Added active-track clip insertion, unique timeline clip IDs, and same-kind cross-track drag-and-drop.
- Added an integrated timeline preview player with optional validated local proxy playback; final timeline exports continue to use original media.
- Synchronized transcript-generated timeline text clips after subtitle edits while retaining user-created manual titles; added migration support for legacy unmarked transcript clips.
- Moved the recovery prompt to after the startup intro and main-window reveal.
- Changed the Windows installer build to validate staged EXE/ZIP artifacts before publishing, preserving the previous installer if build or staging validation fails.
- Updated v1.6.1 version metadata, documentation and user manual; no existing feature or asset was intentionally removed.

## v1.6.0 — Professional Editing Upgrade
- Added a non-destructive multi-track timeline with separate video, audio and text lanes, draggable clip positioning, clip timing/source-in controls, and local FFmpeg timeline export.
- Added local 960×540 maximum proxy generation and proxy preview playback; final exports and analysis continue to use the original media.
- Added Advanced Subtitle Editor with editable timings/text plus SRT import/export.
- Added 30-second project autosave, startup recovery prompts, and final shutdown autosave.
- Added Manual Edit selected-range and split-clip export.

## v1.5.0 — Professional Stability Upgrade
- Protected existing destination files during failed/cancelled renders by rendering to unique same-folder temporary files and publishing only after validation.
- Added no-clobber publication for Reel batch outputs and unique temporary files for watermark cleanup.
- Reworked application shutdown to cancel cancellable workers and wait asynchronously for all active workers before exit.
- Guarded source/project replacement while media-bound workers are active and discarded stale transcript results.
- Added persistent 60/80/100-second Reel durations, 100-second candidate limits, language-specific analysis caches, and safe animation effect/intensity export.
- Hardened installer/uninstaller manifest operations against symbolic-link parent paths and unsafe staging targets.

## v1.4.0 — Uninstaller Self-Cleanup & Folder Retention Fix
- Fixed detached cleanup so it waits for the branded uninstaller process to exit using an unsigned Windows wait result, avoiding a possible infinite wait on `WAIT_FAILED`.
- Added bounded retries to remove only the installed `uninstaller.exe`; if Windows continues to lock it, deletion is scheduled for the next restart.
- Kept the `Clipi` installation directory itself in place after uninstall, including when empty, and preserved unmanaged/user-created files.
- Allowed a clean reinstall into a leftover `Clipi` folder that contains only the previous `uninstaller.exe`; folders containing other unmanaged files are still protected.
- Added a GUI fallback and automated tests for the cleanup behavior. The original Clipi application workflows remain unchanged.

## v1.4.0 — Windows Startup Intro Taskbar Icon Fix
- Explicitly assign the Clipi application icon to the separate fullscreen startup-intro window before it is shown.
- The intro taskbar button now uses the same packaged `assets/clipi.ico` identity as the main editor instead of the generic Windows/Qt window icon.
- The main application, AI editing, manual editing, settings, themes, and media-processing workflows are unchanged.
- Added a startup regression test for the intro-window icon assignment.

## v1.4.0 — About Hero Reference Match Refinement
- Added cinematic purple/orange light ribbons to the About hero card.
- Replaced the flat logo shelf with a painted elliptical glow platform.
- Added soft logo and developer-nameplate glow effects.
- Preserved About page content and all unrelated application functionality.

## v1.4.0 — Professional Theme Cleanup & Dusk Dark Mood
- Removed Emerald Studio, Deep Teal, Black & Red, Electric Blue, and Graphite Pro from the Professional Themes gallery.
- Preserved the original eight Advanced Themes and their original palettes.
- Retained Obsidian Orange, Midnight Violet, and Platinum Light; added Dusk Dark Mood.
- Prevented duplicate Professional palettes from overwriting the Advanced Electric Blue and Black & Red palettes.
- Migrated saved Deep Teal preferences to Dusk Dark Mood.
- Made scrollbar tracks, corners, and tooltips follow the active theme palette.
- Updated the theme count to 12 total (8 Advanced + 4 Professional).

## v1.4.0 — Professional Theme Collection & About Refresh
- Added eight Professional Themes alongside the preserved eight Advanced Themes.
- Improved sidebar category spacing and section-label hierarchy.
- Rebuilt the About hero to match the supplied premium logo/developer-credit reference.
- Removed the extra third-party explanatory footer line from About.
- Preserved the default Black & Neon Orange theme, 125% interface scale, and Full Screen display mode.

## v1.4.0 — Default Layout & About Premium Refresh
- Set the default startup UI scale to 125%.
- Kept Full Screen as the default display mode and Black & Neon Orange as the default theme.
- Refreshed the About page with a more premium hero layout, improved developer-name emphasis, and better logo spacing.
- Removed the extra third-party explanatory line from the About credits section.
- Retained all existing workflows, theme behaviour, and offline-first privacy behaviour.

## v1.4.0 — Quit Button & Exit Confirmation
- Added a top-right Quit button.
- The Quit button and window title-bar X share the same English Yes/No exit confirmation.
- No keeps the current app session open; Yes exits after safely cancelling active background tasks.
- Preserved the existing interface, theme, media workflows, and offline-first behaviour.


## v1.4.0 startup transition and About-page polish
- Prepare the main Clipi window underneath the fullscreen cinematic intro so the
  finished intro reveals the ready app directly instead of showing the desktop.
- Preserve the saved Full Screen / Windowed display preference for the main app.
- Refresh the About-page developer credit with a premium highlighted name panel;
  the existing developer logo and its dimensions remain unchanged.

## v1.4.0 "Aurora" UI refresh — 2026-11-26

- New simplified Home page (animated hero, drop zone, 3 main paths, tidy tool grid) replacing the crowded dashboard in navigation.
- Next-step Guide bar, toast notifications, Ctrl+K quick actions, grouped scrollable sidebar, cleaner top bar.
- Calmer theme layer for all 8 themes (dark scrollbars, flat cards, new checkbox/combo/slider styling); fade page transitions.
- All new painting is guarded; no export/analysis logic changed. Verified: Python compile, 102 unit tests (3 modules need pytest), stubbed-Qt smoke test. Real Windows GUI run still required.

## Sidebar Orb Visibility + Dashboard Space Fix — 2026-11-25

- Fixed the missing `QRectF` import that prevented the custom orb from painting.
- Gave the orb a real minimum width and attached it directly to the sidebar footer; removed centered layout alignment that could collapse its width.
- Reserved footer height so the orb remains visible above the privacy and version labels.
- Increased sidebar navigation button height and font size while preserving footer space.
- Increased dashboard hero/import, feature cards, recent projects, storage/export panels and Quick Workflow minimum heights.
- Distributed available dashboard height across the main sections so the bottom of the dashboard is no longer left mostly empty.
- Improved key dashboard text sizing for readability.
- Verification: Python compilation passed; automated suite **160 passed**.

## Sidebar Size / Orb Continuity / Layout Polish — 2026-11-25

- Increased the readability of the dashboard and workflow area to a more balanced medium size.
- Tuned sidebar navigation sizing so labels remain readable while leaving enough vertical room for the animated orb footer.
- Fixed footer stacking so the orb appears above the privacy/version text, with the text kept below the orb.
- Changed the sidebar orb animation to a continuous time-based rotation so it keeps spinning smoothly and does not visually restart on theme updates.
- Slightly enlarged dashboard feature cards and Quick Workflow typography for better screen fill and readability.
- Verification: Python compilation passed; automated suite **160 passed**.

## Sidebar Sizing, Footer Layout & Continuous Orb Motion — 2026-11-25

- Increased dashboard card/Quick Workflow sizing slightly so the dashboard uses space more naturally.
- Adjusted sidebar navigation sizing and expanded width to reduce text clipping while keeping the orb higher.
- Moved sidebar footer text below the orb and centered it.
- Updated the animated orb so rotation and ribbon motion continue smoothly instead of visibly restarting.
- Kept the filled sparkle Edit icon and prior crash fixes intact.
- Verification: Python compilation passed; full automated suite **160 passed**.

## Animated Sidebar Artwork & Workflow Icon — 2026-11-25

- Added a dedicated theme-aware animated orb at the bottom of the sidebar. Its sphere highlight and orbit rotate continuously, while its glow and flowing light trails use the selected theme accent/highlight/secondary colors.
- The orb palette updates whenever the user changes the application theme.
- Replaced the dashboard Quick Workflow Edit icon with a filled four-point sparkle matching the supplied reference.
- Sidebar navigation hover icon-size motion and existing active/hover glow remain in place; the sidebar artwork animation is isolated from button graphics effects.
- Verification: Python compilation passed; full automated suite **160 passed**.
- Windows GUI visual/runtime verification remains recommended on the target PC.

## Sidebar Drop-Shadow Startup Crash Fix — 2026-11-25

- Fixed startup/runtime error: `QGraphicsDropShadowEffect already deleted`.
- Root cause: `SidebarMotionController` created and installed a second drop-shadow effect on navigation buttons. The existing `ButtonGlowFilter.install()` later replaced those effects, deleting the original Qt C++ objects while the sidebar controller still retained Python wrappers.
- Fix: `SidebarMotionController` now animates icon size only. `ButtonGlowFilter` remains the single owner of navigation-button glow/drop-shadow effects. Active navigation styling and page transitions remain intact.
- Added/updated regression coverage to prevent sidebar motion code from installing or replacing graphics effects.
- Verification: Python compilation passed; full automated suite **158 passed**.
- GUI runtime verification remains pending on Windows because this build environment does not have PySide6 installed.

## Enhancement Studio + Video to Audio + Animated Sidebar — 2026-11-25

- Expanded Enhancement Studio to process both video and audio in one local FFmpeg render.
  - Video: hqdn3d denoise, unsharp sharpening, saturation adjustment, optional output upscaling.
  - Audio: afftdn noise reduction, 80 Hz high-pass rumble reduction, optional compressor, and loudness normalization.
  - The UI explains that upscaling cannot recreate source detail; enhancement settings remain user-adjustable.
- Added a dedicated Video to Audio Converter workspace.
  - Import Video, Cancel Import, Replace Import File.
  - Export MP3 (320 kbps), audio-only MP4/AAC (256 kbps), or WAV/PCM 24-bit lossless.
  - Optional audio noise reduction, high-pass rumble reduction, loudness normalization, and stereo/mono selection.
  - FFmpeg progress percentage, elapsed timer, live estimated remaining time, Cancel Export Audio.
  - Original media is never modified; conversion is local/offline.
- Added a Video to Audio navigation item and custom sidebar icon.
- Added animated sidebar hover glow and smooth icon-size motion; retained page fade transitions.
- Verification:
  - Python syntax compilation passed for all Python files.
  - Automated regression suite: 158 passed.
  - Real FFmpeg smoke tests passed for MP3, audio-only MP4/AAC, WAV lossless, video+audio enhancement, and silent-video enhancement.
  - GUI runtime launch could not be exercised in this build container because PySide6 is not installed here; run on the target Windows environment for final visual verification.

## Reels duration + Quick Workflow icon refresh — 2026-11-25

- Expanded AI Auto Edit reel-duration presets from 5 options to 8 options:
  10s, 15s, 20s, 30s, 40s, 60s, 80s, and 100s.
- Enlarged Quick Workflow step typography for better readability.
- Replaced the three Quick Workflow step icons with cleaner vector-style icons
  closer to the supplied reference: folder/import, sparkle/edit, and upload/export.
- Kept all existing actions connected (Import Media, AI Auto Edit, Export Center).
- Verification: 153 automated tests passed; Python syntax compilation passed.

## Dashboard reference correction — 2026-11-25

- Reworked the Import Media panel to follow the supplied reference: folder-plus
  heading, explanatory subtitle, dashed drop target, outlined cloud-upload icon,
  centered drag-and-drop instruction, "or", and orange Browse Files button.
- Replaced the platform-dependent cloud emoji with a vector-drawn upload icon.
- Rebuilt Quick Workflow as three horizontal, numbered cards with icon, title,
  supporting line, and arrow connectors, matching the supplied reference layout.
- Added local video drag-and-drop handling to the Import Media target.
- Verification: 153 automated tests passed; Python syntax compilation passed.
- Native Windows visual verification is still required because this environment
  does not include PySide6/Qt GUI runtime.

## Dashboard visual refresh — 2026-11-25

- Rebuilt the Dashboard layout to follow the supplied orange/purple Clipi reference:
  hero banner, media import panel, AI Auto Edit and Manual Edit feature cards,
  local AI engine status, recent project state, local storage, export status,
  and Quick Workflow strip.
- Kept existing navigation, import, project open/save, export navigation, storage
  reporting, and local-engine status callbacks connected.
- Preserved compatibility state labels used by existing project/media callbacks.
- Verification: 153 automated tests passed. Python syntax compilation passed.
- Native Windows/PySide6 visual launch was not available in this build environment.

## Startup hotfix — 2026-11-25

- Fixed Enhancement Studio startup failure: the processing-settings card is now
  attached to the scroll-page layout so Qt retains ownership of its grid layout.
- This also fixes the same ownership issue in Smart Crop / Reframe, which uses
  the shared local-render page builder.
- Verified Python syntax compilation for all 28 Python source files.
- A Windows/PySide6 runtime launch test still needs to be performed on the target PC.

# Clipi Changelog

## v1.3.5 — Professional UI refresh
- Added Enhancement Studio and Smart Crop / Reframe workspaces using local FFmpeg processing.
- Updated the dark neon orange/violet interface styling and navigation.
- Preserved existing editor workflows and project page indices.

# Clipi Changelog\n\n## v1.3.5 — Professional UI refresh\n- Added Enhancement Studio and Smart Crop / Reframe workspaces using local FFmpeg processing.\n- Updated the dark neon orange/violet interface styling and navigation.\n- Preserved existing editor workflows and project page indices.\n\n# Changelog

## v1.3.5 — Clean Export Folder + Live Batch Monitor
- Moved batch manifests out of the user-facing export folder into local per-user AppData (`%LOCALAPPDATA%\Clipi\BatchJobs`). No media or metadata is uploaded by the export worker.
- Moved in-progress MP4 renders and temporary ASS caption files into a short-lived hidden `.clipi_staging` directory on the output volume. The staging directory is removed after success, cancellation or failure; only validated final MP4 files remain in the export folder.
- On startup, migrates a legacy `.clipi_batch_manifest.json` and stale `.rendering.mp4` / temporary caption files out of the export folder when no recent active batch is detected; files are preserved in local AppData.
- Added a large Live Export Monitor directly under the AI Auto Edit export buttons, with a large progress ring, animated overall percentage, gradient batch bar, current-clip percentage, completed count and estimated remaining time.
- The large monitor, existing small progress indicator and Export Presets monitor all use one shared animated batch percentage to prevent mismatched values.
- ETA now uses whole-job elapsed time blended with a recent render-throughput window; it updates from FFmpeg progress and remains labelled as an estimate.
- Added worker metrics for current clip, batch progress, completed clips and ETA.
- Added automated coverage for local batch storage, legacy manifest migration, hidden staging cleanup, progress monitor placement and synchronized indicators.

## v1.3.4 — One-click Watermark-to-AI Workflow + Project Recovery
- Reordered Watermark Remover actions: the primary “Remove Watermark & Continue to AI Auto Edit” action now appears before the output-location browser and standalone clean-copy export.
- Continue actions no longer require the user to browse for an output path; Clipi chooses a safe local filename automatically. Existing clean copies are never silently overwritten.
- After cleanup completes, the clean MP4 is validated and loaded directly into AI Auto Edit; local analysis starts for a new source.
- When the watermark source is the active AI source, existing scene analysis, Reel candidates/selections, transcript, text layers and edit markers are restored so the user can continue without starting over.
- Before switching away from a different active project, Clipi writes a recovery `.clipi` checkpoint under `%LOCALAPPDATA%/Clipi/Recovery`. Project files now preserve analysis, candidate selections and export settings, and the project-open path restores them. Source handoff is blocked while analysis, candidate generation, transcription or export jobs are still running.
- The standalone “Remove Watermark & Export Clean Copy”, output-location browser, Apply Region to AI Reel Export, Manual Edit handoff and cancellation remain available. Original source media is never overwritten.

## v1.3.2 — Content-aware Watermark Cleanup + Video Enhancement
- Moved Watermark Remover directly below Manual Edit in the sidebar while preserving the existing page routes and features.
- Added frame-by-frame OpenCV content-aware inpainting with Telea and Navier–Stokes reconstruction, a configurable inpaint radius, progress and cancellation.
- Kept Fast Delogo as a compatibility fallback; the UI now explains the visual trade-offs instead of implying the legacy filter is generative AI.
- Improved Video Studio with Balanced, Low Light, Compressed and Detail enhancement profiles, optional deblocking, denoising, colour tuning and adjustable sharpening.
- Added automated coverage for the new cleanup engines, enhancement profiles and sidebar order.

## v1.3.1 — Integrated Watermark + Reel Workflow
- Added a Watermark & Format Studio entry point from both AI Auto Edit and Manual Edit, using the currently loaded local source video.
- Added 9:16 Reels, 16:9 YouTube, 1:1 Square and 4:5 Portrait output-format selectors with platform icon cues.
- Added Apply Region to AI Reel Export: the selected region is reconstructed locally before crop/resize in each selected Reel render, without creating an extra full-length intermediate video.
- Added Remove & Continue to AI Auto Edit and Remove & Use Clean Copy in Manual Edit, which render a separate cleaned MP4 and load that copy into the selected editor.
- Kept standalone Clean Copy export and cancellation available; original media remains unchanged.
- Added an AI Auto Edit status indicator and a one-click disable control for the applied watermark cleanup region.
- Clarified that Auto Detect is a local heuristic suggestion and that FFmpeg delogo is neighbouring-pixel reconstruction, not generative AI inpainting.

## v1.3.0 — Standalone Watermark Remover Studio
- Added a dedicated Watermark Remover page, independent of Reel generation.
- Added local video import, frame preview, mouse-drag manual region selection, and percentage-based region adjustment.
- Added local OpenCV corner-overlay scan with ranked suggestions and explicit user review.
- Added FFmpeg `delogo` MP4 rendering in a background worker, progress reporting, cancellation, and partial-file cleanup.
- Protected the original source and added an ownership/permission confirmation.
- Documented current limitations: the detector is heuristic, the cleanup is neighbouring-pixel reconstruction rather than generative inpainting, and moving-watermark tracking is not included.

## v1.2.0 — Large Reel batches and authorized watermark cleanup
- Added Reel count presets 1, 2, 5, 10, 20, 50, 100, 200 and 300; custom range supports 1–300.
- Expanded local highlight ranking to return up to 300 non-overlapping candidates.
- Kept rendering sequential for stable memory/GPU use and added a local batch manifest for progress recovery/auditing.
- Added opt-in cleanup for the user's own fixed-position watermark using FFmpeg delogo neighbouring-pixel reconstruction.
- Added explicit limits and guidance for public platform page links; no scraping or download-control bypass.
- Added memory-bounded 5-minute local audio chunk transcription for sources longer than one hour.

## v1.1.0 — Speech recovery and direct-link import
- Added a two-stage VAD-aware speech recognition fallback, followed by one local audio-normalization retry.
- Added source audio-stream validation and more specific transcription status messages.
- Added a permission-aware direct HTTPS video URL importer with background download, progress reporting, cancellation, file-size limits and partial-file cleanup.
- Added explicit guidance for YouTube and Facebook page links; no platform scraping or download-control bypass is implemented.

## v1.0.9 — Text Studio layout and responsive scrolling
- Fixed Text Studio layout overlap with minimum component heights, scrolling and separated editor/layer columns.
- Retained caption gallery, manual text editor, animation presets and layer table.


## v1.3.4
- Fixed local Whisper transcription on PyAV 19 by adding a narrow `av.open` compatibility shim and pinning the optional speech runtime to `av>=11,<19`.
- Speech runtime readiness now checks PyAV compatibility and repairs an incompatible existing installation instead of accepting an import-only check.
- Large Reel batches now show current clip progress alongside whole-batch progress, and long ETAs use `HH:MM:SS`.
- Batch status reports completed Reel count and total output duration; rendering remains sequential and cancellable to protect memory.

## v1.4.0 follow-up — Full-screen startup and animated logo
- Startup cinematic now opens fullscreen before the main window.
- Dashboard/Home hero uses the supplied animated “From Sparks to Shine” logo GIF in a fixed position and size.
- Settings now offers Full Screen and Windowed display modes; the choice is applied immediately and saved locally.
- Full Screen is the default launch mode. The startup intro remains fullscreen in either mode.

### About page visual correction
- Matched the developer identity block to the compact reference layout.
- Removed the opaque black identity-host background; the identity content is now transparent over the About hero.
- Made About hero, developer panel, skill chips, separators, privacy strips, and light trails follow the selected application theme.
- Preserved the existing logo artwork, glow, and illuminated platform.


## v1.4.0 follow-up — Console-free startup and launch transition
- Added `run_clipi.vbs` as the normal double-click launcher; it uses Windows Script Host and `pythonw.exe`, never the console Python executable.
- Updated the Desktop and Start Menu shortcut creator to launch the hidden VBS entry point directly and use the Clipi ICO.
- The launcher prefers a packaged windowed `Clipi.exe` when available.
- Removed the ambiguous normal `run_clipi.bat` entry; normal launch uses the VBS/WScript route; ambiguous console launchers are removed from the package.
- Changed startup ordering so the fullscreen cinematic intro appears before the editor is constructed, masking the transient blank Qt window during initialization.
- The intro now holds its final frame if editor initialization takes longer than the intro, then hands over to the ready editor without exposing the desktop.
- Updated setup instructions to direct users to the Desktop/Start Menu shortcut or `run_clipi.vbs`.


## v1.4.0 documentation and setup refinement
- Replaced the outdated v1.0.0 PDF with a professional Clipi v1.4.0 user manual covering the current workflows and limitations.
- Updated the in-app Help Center with dedicated Batch Clips, Video to Audio Converter, and Settings/Themes guidance.
- Updated the Settings PDF download target and filename to the v1.4.0 manual.
- Source ZIP setup now launches Clipi automatically after dependencies and the Desktop shortcut are ready.
- Windows installer retains its post-install Launch Clipi option, enabled by default.


## v1.4.0 — Installer entry-point cleanup
- Replaced three duplicate root build batch files with one `installer.bat`.
- Removed the legacy terminal-based `setup_clipi.bat` and unused Inno Setup reference.
- The generated end-user executable is now named `release/installer.exe` and is built in windowed mode.
- The release ZIP contains one installer plus the Desktop shortcut helper and English guide; the uninstaller is embedded and installed with Clipi.
- Added build logging and persistent success/failure pause behavior to prevent build windows from closing before the result can be read.
