"""Offline Help Center content and bundled user-manual location for Clipi."""
from __future__ import annotations

from pathlib import Path

USER_MANUAL_RELATIVE_PATH = Path("docs") / "Clipi_User_Manual_v1.6.2.pdf"

HELP_TOPICS = [
    {
        "title": "Getting Started",
        "html": """<h1>Getting Started</h1>
<p>Clipi is an offline-first desktop video editor. Your original video and audio stay at their existing locations on this PC.</p>
<ol><li>Open <b>Dashboard</b>.</li><li>Choose <b>Import Video</b> and select a local video file.</li><li>Use <b>Open Project</b> to continue an existing <code>.clipi</code> project, or <b>Save Project</b> to save your current edit state.</li><li>Choose <b>AI Auto Edit</b> for automatic analysis or <b>Manual Edit</b> for hands-on editing.</li></ol>
<p><b>Tip:</b> If you selected the wrong video, use <b>Cancel Video</b> and import the correct file. This only clears the current selection; it never deletes the source file.</p>""",
    },
    {
        "title": "AI Auto Edit & Reels",
        "html": """<h1>AI Auto Edit & Reels</h1>
<ol><li>Import a source video.</li><li>Press <b>Analyze Video</b>. The progress ring and stage labels show local analysis progress.</li><li>Choose clip duration, number of Reels, output ratio, resolution and framing mode.</li><li>Press <b>Find Best Reel Moments</b>.</li><li>Review the candidate list and scores. Select or clear clips as needed.</li><li>Press <b>Export Selected Reels</b>. Use <b>Cancel Export</b> to stop the active render.</li></ol>
<p>By default, candidate ranking uses local visual and audio signals such as scene changes, motion, face presence, image quality and audio activity. Optionally, select a local zero-shot NLI model and enable Semantic AI to classify the meaning of recognized speech. The optional model is loaded from disk only; Clipi does not download it or send transcript text to a remote service.</p>
<p><b>Smart Framing:</b> Blur Fill keeps the full source frame visible over a blurred background. Smart Focus Crop combines local face detection, OpenCV HOG person detection, optional local YOLO ONNX person/animal detection, transcript/audio timing and visible mouth movement. If no reliable subject is found, Clipi uses a stable crop and reports the fallback.</p>
<p><b>Large batches:</b> Clipi supports up to 300 requested clips. The render queue processes one clip at a time to reduce GPU/VRAM pressure and writes a local batch manifest so completed outputs can be identified after interruption. Videos longer than one hour use five-minute local audio chunks for speech recognition to limit memory use; videos over ten hours use wider visual sampling.</p>
<p>For speech-aware framing, run Analyze Video with a compatible local faster-whisper model selected. Without a transcript, local audio activity is only a weaker timing cue. Voice alone cannot reveal where a person appears in the frame.</p>
<p>When a landscape source is cropped to 9:16, only a narrow slice of the original pixels remains. Clipi reports when the crop needs more than 1.45× enlargement; inspect the warning and consider Blur Fill or 720p if fine detail is important. It does not silently change the selected framing mode.</p>""",
    },
    {
        "title": "Manual Edit",
        "html": """<h1>Manual Edit</h1>
<p>Manual Edit provides a local preview, clip inspector and timeline workspace.</p>
<ul><li>Use the playback controls to play, pause, seek and step through frames.</li><li>Set <b>In</b> and <b>Out</b> points to define the selected edit range.</li><li>Add split markers to divide the selected range into segments.</li><li>Use the timeline zoom control or hold <b>Ctrl</b> and scroll over the timeline.</li><li>Save the project as a <code>.clipi</code> file to preserve edit markers and text layers.</li></ul>
<p>Editing markers are non-destructive. The original source video is not overwritten.</p>""",
    },
    {
        "title": "Watermark Remover",
        "html": """<h1>Watermark Remover</h1>
<p>Open <b>Watermark Remover</b> from the sidebar directly below <b>Manual Edit</b>. This workspace can clean a video without generating Reels.</p>
<ol><li>Import a local video and confirm that you own it or have permission to edit the selected watermark.</li><li>Choose <b>Manual Select</b> and drag a tight rectangle around the mark, or use <b>Auto Detect</b> and inspect the suggested region.</li><li>Choose <b>Content-aware Inpaint · Telea</b> first. Try <b>Navier–Stokes</b> if the patch looks uneven, or <b>Fast Delogo</b> for a quick legacy fallback.</li><li>Keep the inpaint radius small (about 4–6 px) for compact logos. Larger values may soften nearby detail.</li><li>For the main workflow, press <b>Remove Watermark & Continue to AI Auto Edit</b>. Clipi saves a separate clean copy, opens it in AI Auto Edit and starts local analysis. If this is the same active AI source, previous analysis, candidate selections and text layers are restored.</li><li>For a standalone copy, choose the output location and press <b>Remove Watermark & Export Clean Copy</b>. Cancel is available while the render is running.</li></ol>
<p>Before switching to a new clean source, Clipi writes a recovery project under <code>%LOCALAPPDATA%/Clipi/Recovery</code>. Open that <code>.clipi</code> file from <b>Open Project</b> to restore the previous workspace. Reel count, duration, resolution and framing preferences are retained.</p>
<p>Content-aware cleanup reconstructs each frame from nearby edges and texture using OpenCV. It is not a generative or temporal AI inpainting model. Large marks covering moving objects, detailed text or complex backgrounds may still leave artifacts. Always inspect the result. The source video is never overwritten.</p>
<p>The integrated <b>Apply Region to AI Reel Export</b> option remains available for the fast per-Reel cleanup path; the dedicated clean-copy workflow uses the selected inpainting engine.</p>""",
    },
    {
        "title": "Animation Studio",
        "html": """<h1>Animation Studio</h1>
<p>Animation Studio provides entrance, exit and loop motion presets for text layers.</p>
<ol><li>Open <b>Animation Studio</b>.</li><li>Choose an animation category and preset.</li><li>Adjust duration and intensity.</li><li>Press <b>Preview Animation</b>.</li><li>Select a text layer in Text Studio and choose <b>Apply to Selected Text</b>, or save the preset as the default for new text.</li></ol>
<p>Current exported motion presets animate text overlays. Full clip-level keyframe curves and advanced motion-graphics tracks are future capabilities, not claimed as complete in this build.</p>""",
    },
    {
        "title": "Video Studio & Enhancement",
        "html": """<h1>Video Studio & Enhancement</h1>
<p>Open <b>Video Studio</b> from AI Auto Edit to enable real local video filters during export.</p>
<ul><li><b>Balanced:</b> conservative noise reduction, colour correction and sharpening for everyday footage.</li><li><b>Low Light:</b> stronger denoising and a gentle gamma lift for dark footage.</li><li><b>Compressed:</b> deblocking plus denoising for visible compression blocks.</li><li><b>Detail:</b> lighter denoising and a wider sharpening filter to retain texture.</li><li><b>Sharpen Strength:</b> adjusts the sharpening amount.</li></ul>
<p>These are actual FFmpeg processing filters, not decorative controls. They are applied only to the exported file; original media is never overwritten. They are not neural AI super-resolution and cannot recreate source detail that was removed by a tight crop. Stronger denoising or sharpening may create artifacts on faces, hair or fine textures; compare results before keeping an export.</p>
<p><b>Optional person detector:</b> select a compatible local YOLO ONNX file in the Smart Framing settings. Without a model, Clipi uses its built-in OpenCV HOG pedestrian and face detection fallback. All model inference stays on this PC.</p>""",
    },
    {
        "title": "Text Studio & Captions",
        "html": """<h1>Text Studio & Captions</h1>
<p>You can add text manually or generate timed animated captions from speech with one click.</p>
<ul><li>Press <b>Auto Caption + Animate</b> to set up the local speech engine and download the model if this is the first run.</li><li>Choose <b>Auto Detect</b> or a spoken language such as English or Bengali.</li><li>Choose a look in the <b>Caption Style Gallery</b>; the chosen style is applied to voice-generated captions and remembered for future runs.</li><li>Use <b>Animation Studio</b> to preview entrance, exit and loop motion presets.</li><li>You can still edit words, timings, font, size, colour and position manually.</li></ul>
<p>Speech recognition uses local faster-whisper. It creates timed caption layers; audio activity detection alone cannot determine exact spoken words. If the first speech pass finds no words, Clipi retries with VAD disabled and then with a locally normalized temporary audio track. If no speech is recognized, the status message reports whether the audio track, model, or recognition stage needs attention. Try selecting English or Bengali instead of Auto Detect when the spoken language is known.</p>""",
    },
    {
        "title": "Import from a Direct Video Link",
        "html": """<h1>Import from a Direct Video Link</h1>
<p>Use <b>Import Link</b> to import a direct HTTPS video-file URL. Clipi downloads the permitted file to <code>%LOCALAPPDATA%/Clipi/Imports</code>, then reads and analyzes it locally. Public platform watch-page URLs are not direct media files; Clipi will not bypass platform restrictions. Use an authorized export or direct media URL. The download can be cancelled; incomplete temporary files are removed.</p>
<p>Supported formats include MP4, MOV, MKV, WebM, AVI, WMV, FLV and 3GP. The URL must return a video file, not a webpage.</p>
<p><b>YouTube:</b> Clipi does not scrape YouTube watch pages or bypass download controls. For videos you own, use YouTube Studio or Google Takeout to obtain your source file, then import it locally.</p>
<p><b>Facebook:</b> automated access to Page-owned video files requires an official Meta Graph API application and appropriate Page access permissions. A normal post URL is not a direct video file.</p>
<p>Only import videos you own or have permission to download and edit. No video or audio is uploaded by Clipi.</p>""",
    },
    {
        "title": "Local Voice Engine Setup",
        "html": """<h1>Local Voice Engine Setup</h1>
<ol><li>Import a local video and open <b>Text Studio</b> or <b>AI Auto Edit</b>.</li><li>Press <b>Auto Caption + Animate</b>. On the first run Clipi installs the local speech runtime and downloads the Base model in the background.</li><li>Choose <b>Auto Detect</b> or a known spoken language in Text Studio.</li><li>Clipi transcribes speech locally, creates timed text layers and opens Text Studio for review.</li><li>Choose a caption look from the gallery and optionally change animation in Animation Studio.</li></ol>
<p>The first setup needs internet to install packages and download the model. Original video, audio and transcript are never uploaded. After setup, transcription works offline.</p>""",
    },
    {
        "title": "Audio Enhancement",
        "html": """<h1>Audio Enhancement</h1>
<p>Open <b>Audio Studio</b> from AI Auto Edit or Manual Edit.</p>
<ul><li><b>Noise Reduction:</b> mild spectral denoising for steady background noise.</li><li><b>Voice Clarity:</b> gentle filtering and presence adjustment.</li><li><b>Loudness Balance:</b> smooths level changes and limits peaks.</li><li><b>Output Gain:</b> adjusts the final output level.</li></ul>
<p>Use conservative settings to avoid artifacts. The preview button plays the original source track; selected processing is applied during export. Original audio is never modified.</p>""",
    },
    {
        "title": "Export & Platform Ratios",
        "html": """<h1>Export & Platform Ratios</h1>
<ul><li><b>9:16 Vertical:</b> YouTube Shorts, Instagram Reels, TikTok and Facebook Reels.</li><li><b>16:9 Landscape:</b> standard YouTube videos, desktop and TV playback.</li><li><b>1:1 Square:</b> square Instagram and Facebook posts.</li><li><b>4:5 Portrait:</b> Instagram and Facebook portrait feed posts.</li></ul>
<p>Choose the output resolution and framing mode before exporting. AI Auto Edit also provides H.264 CRF quality controls: lower CRF gives higher image quality and larger files; higher CRF gives smaller files. This is lossy H.264 encoding, not mathematically lossless. The app validates the rendered file before publishing it to the final filename. Cancel stops the active render and removes its incomplete temporary file; previously completed clips are kept.</p>
<p>Use <b>Choose Folder</b> in Export Presets or Settings to change the local output destination.</p>""",
    },
    {
        "title": "Batch Clips & Export Monitor",
        "html": """<h1>Batch Clips & Export Monitor</h1>
<p>Open <b>Batch Clips</b> from the sidebar to review and manage clips created by AI Auto Edit.</p>
<ol><li>Run AI analysis, find candidate moments and choose the clips you want to export.</li><li>Set the requested Reel count from 1 to 300. Large batches are rendered sequentially to reduce memory and GPU pressure.</li><li>Start <b>Export Selected Reels</b> and monitor overall percentage, current clip progress, completed count and estimated remaining time.</li><li>Cancel the active export if needed. Previously completed clips are retained; an incomplete temporary render is not treated as a finished output.</li></ol>
<p>Actual render time depends on source duration, resolution, effects, storage speed and PC hardware. ETA is an estimate and can change during processing.</p>""",
    },
    {
        "title": "Video to Audio Converter",
        "html": """<h1>Video to Audio Converter</h1>
<ol><li>Open <b>Video to Audio</b> from the sidebar and choose <b>Import Video</b>.</li><li>Use <b>Replace Import File</b> to choose another source or <b>Cancel Import</b> to clear the selection.</li><li>Choose MP3 · 320 kbps, MP4 Audio · AAC 256 kbps, or WAV · PCM 24-bit.</li><li>Optionally enable steady-noise reduction, the 80 Hz high-pass filter, loudness normalization and stereo preservation.</li><li>Press <b>Export Audio</b>, choose a destination and follow percentage progress, elapsed time and estimated time.</li><li>Use <b>Cancel Export Audio</b> to stop the current conversion.</li></ol>
<p>The MP4 option is an audio-only MP4 container, not a video export. FFmpeg is required. The original video is never modified.</p>""",
    },
    {
        "title": "Multi-track Timeline & Proxy Editing",
        "html": """<h1>Multi-track Timeline & Proxy Editing</h1>
<p>Open <b>Manual Edit</b> and select <b>Multi-track Timeline</b>. The editor provides separate Video, Audio and Text tracks. Click a track row to make it active, then add a matching clip type. Drag clips horizontally to position them or vertically to another track of the same type. Select a clip to show the relevant Inspector controls for timing, source In, audio/volume or text.</p>
<p>Select a video clip to load it in the timeline preview panel. If a valid local proxy exists, enable <b>Use Proxy</b> for lighter preview playback. Proxy preview never changes the source path used by final exports.</p>
<p>Choose an aspect ratio and 720p or 1080p, then use <b>Export Timeline</b>. Video clips are composited in track order, audio tracks are mixed, and text tracks are burned into the output. Rendering uses a temporary file in the destination folder; the finished output replaces an existing file only after the user confirms and validation succeeds.</p>
<p>For smoother editing of large media, select <b>Create Proxy</b>. Clipi creates a local 960×540 maximum proxy in <code>%LOCALAPPDATA%/Clipi/Proxies</code>. Enable <b>Use Proxy Preview</b> to play the lighter copy. AI analysis and final exports continue to use the original source video.</p>""",
    },
    {
        "title": "Advanced Subtitles, Auto Save & Recovery",
        "html": """<h1>Advanced Subtitles, Auto Save & Recovery</h1>
<p>Open <b>Text & Caption Studio</b> and choose <b>Advanced Subtitle Editor</b>. You can edit subtitle start/end times and text, add or remove rows, import an SRT file, and export an SRT file. Word timing is retained and adjusted proportionally when the text remains unchanged and its segment timing is edited. Saving subtitle changes synchronizes transcript-generated timeline text clips while preserving manual title clips.</p>
<p>Clipi automatically saves the current project state every 30 seconds when a local source video is loaded. It also saves on explicit project save and when the application closes. Recovery files are stored locally in <code>%LOCALAPPDATA%/Clipi/Recovery</code>. On the next launch, Clipi offers to restore the latest valid session if its original source file is still available.</p>
<p>Autosave and recovery store project data and media paths, not copies of the original video or audio. The original source remains in its original location.</p>""",
    },
    {
        "title": "Settings, Themes & Export Folder",
        "html": """<h1>Settings, Themes & Export Folder</h1>
<ul><li>Choose a colour theme from the Advanced or Professional theme galleries. The selected theme is applied throughout the editor and remembered locally.</li><li>Use <b>Interface Scale</b> to adjust the UI size, or hold Ctrl and scroll to zoom. Over the timeline, Ctrl+scroll changes timeline zoom.</li><li>Choose <b>Full Screen</b> or <b>Windowed</b> display mode.</li><li>Under <b>Export Location</b>, choose <b>Browse Folder</b> to select where rendered files are saved, <b>Open Folder</b> to inspect it, and <b>Save Settings</b> to remember the selection.</li><li>Choose <b>Open How to Use Clipi</b> for the built-in offline Help Center or <b>Download User Manual (PDF)</b> to save the full guide.</li></ul>
<p>Preferences are stored locally on this PC.</p>""",
    },
    {
        "title": "Projects, Privacy & Troubleshooting",
        "html": """<h1>Projects, Privacy & Troubleshooting</h1>
<p><b>Privacy Option A is locked:</b> original media, extracted audio, frames, transcripts, captions and media-derived results are processed locally and are never uploaded.</p>
<ul><li>If video metadata cannot load, confirm FFmpeg and FFprobe are installed and available on PATH.</li><li>If preview is black, check whether the source codec is supported by the installed Qt Multimedia backend.</li><li>If speech transcription is unavailable, verify the faster-whisper runtime and local model folder.</li><li>If an export fails, check free disk space, output folder permissions and the FFmpeg log.</li><li>Use <code>run_clipi_debug.bat</code> only when diagnostic console output is needed.</li></ul>
<p><b>Developer:</b> Nahian Kabir Siam · Computer Science & Engineering Student<br><b>Website:</b> <a href="https://nahiankabirsiam.onrender.com/">nahiankabirsiam.onrender.com</a></p>""",
    },
    {
        "title": "FFmpeg Setup & Intel Quick Sync",
        "html": """<h1>FFmpeg Setup & Intel Quick Sync</h1>
<p>Open <b>Settings → FFmpeg Setup Wizard</b> and choose the local folder containing both <code>ffmpeg</code> and <code>ffprobe</code> (or the folder's <code>bin</code> subfolder). Clipi runs each executable with <code>-version</code> before saving the selected folder. The selected folder takes precedence over PATH for Clipi's media operations.</p>
<p>Intel Quick Sync is not enabled just because FFmpeg lists an encoder. Before a Reel batch uses <code>h264_qsv</code>, Clipi runs a short synthetic-frame encode to confirm that the driver and device initialize. If this fails, Clipi falls back to the CPU <code>libx264</code> encoder. The vertical Blur Fill graph stays on CPU for compatibility; Smart Crop may use Quick Sync when a valid tracked crop is available.</p>
<p>The dashboard's optional OpenVINO device display is separate from FFmpeg's Quick Sync video encoder. Hardware inference and video encoding are not the same capability.</p>""",
    },
    {
        "title": "Semantic AI & Local Model Setup",
        "html": """<h1>Semantic AI & Local Model Setup</h1>
<p>Default highlight ranking uses visual and audio signals. To add transcript meaning, first run AI analysis with local faster-whisper so speech segments are available. Then enable <b>Use optional local Semantic AI</b> in AI Auto Edit and browse to a local zero-shot Natural Language Inference (NLI) model folder, such as a locally stored BART-MNLI model.</p>
<p>The optional packages are listed in <code>requirements-ai-semantic.txt</code>. Install them into Clipi's Python environment only if you intend to use this feature. The model folder must contain <code>config.json</code> and local model weights. Clipi loads both tokenizer and model with <code>local_files_only=True</code>, runs on CPU with a bounded thread count, and never downloads model weights or sends transcript text to a remote inference service.</p>
<p>Semantic ranking classifies recognized speech as potentially exciting, humorous, emotional, surprising, informative, storytelling or action-oriented. It is a ranking aid, not a guarantee of audience engagement, and it only works where a transcript exists.</p>""",
    },
    {
        "title": "Timeline Mute, Preview Trim & Quality",
        "html": """<h1>Timeline Mute, Preview Trim & Quality</h1>
<p>Click a Video, Audio or Text track row to select it, then choose <b>Mute Track</b> or <b>Unmute Track</b>. Muted tracks remain on the editable timeline so their clips can be restored later, but they are excluded from final output and do not extend the exported file duration.</p>
<p>When a video clip is selected, the timeline preview seeks to its source In point and pauses at the selected clip's source trim-out point. The preview does not continue into footage outside the selected clip's trimmed range.</p>
<p>Use the H.264 CRF selector for output quality. CRF 14–17 is very high quality and creates larger files; around CRF 18 is a high-quality general setting; CRF 21–24 reduces file size. CRF 25–30 creates smaller files but may show more compression. Your source file is never modified.</p>""",
    },
]
