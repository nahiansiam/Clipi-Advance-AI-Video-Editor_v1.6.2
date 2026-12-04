# Clipi v1.6.2 — Advanced AI Video Editor

## v1.5.0, v1.6.0, v1.6.1 ও v1.6.2 Upgrade

- **v1.5.0:** Export safety, worker shutdown, source replacement guard, ১০–১০০ সেকেন্ড Reel duration, language-specific transcript cache এবং installer/uninstaller security উন্নত করা হয়েছে।
- **v1.6.0:** Multi-track Video/Audio/Text Timeline, Proxy Editing, Advanced Subtitle Editor, SRT import/export, ৩০ সেকেন্ড Auto Save, Crash Recovery এবং Manual Edit থেকে Selected Range/Split Clip Export যোগ হয়েছে।
- **v1.6.1 Final Polish:** Clip type অনুযায়ী Inspector controls, selected track-এ clip add, একই ধরনের track-এর মধ্যে drag-and-drop, Multi-track preview ও proxy preview, subtitle/timeline synchronization এবং startup intro শেষ হওয়ার পর recovery prompt দেখানোর ব্যবস্থা করা হয়েছে। Installer build এখন staging validation সফল না হওয়া পর্যন্ত আগের installer অক্ষত রাখে।
- **v1.6.2 Stability & Professional Upgrade:** Muted track-এর কারণে অতিরিক্ত black frame export হওয়া বন্ধ, Whisper model অনুযায়ী transcript cache invalidation, manual title protection, cancellable background jobs, উন্নত subject continuity tracking, optional offline Semantic AI, FFmpeg Setup Wizard, Intel Quick Sync runtime check ও CPU fallback, adjustable H.264 quality, timeline track mute এবং clip trim অনুযায়ী preview stop যোগ হয়েছে।
- আগের Branding, Theme, Navigation ও বিদ্যমান Feature অকারণে পরিবর্তন করা হয়নি। Original Video/Audio ফাইল অপরিবর্তিত থাকে এবং media processing local-এ হয়।

## Source ZIP থেকে দ্রুত চালু করা

Windows 10/11 x64-এ ZIP Extract করে `RUN_CLIPI_WINDOWS.bat` Double-click করো। এটি local `.venv` তৈরি করবে, প্রয়োজনীয় Python packages install করবে এবং Clipi চালু করবে। প্রথমবার Python packages install করতে Internet লাগবে। FFmpeg ও FFprobe আলাদা local tools; Settings → FFmpeg Setup Wizard থেকে দুটো executable-সহ folder নির্বাচন করো। এরপর media analysis, editing ও export local-এ হবে।

Source environment-এ Optional Semantic AI ব্যবহার করতে `requirements-ai-semantic.txt` install করে নিজের local zero-shot NLI model folder নির্বাচন করতে হবে। বড় transformer runtime ও model weights compact Windows installer-এ bundled নয়। Clipi model download করে না এবং transcript remote server-এ পাঠায় না।

## ব্যবহারকারীর জন্য Install

1. Release ZIP Extract করো।
2. শুধু **installer.exe**-তে Double-click করো।
3. Windows UAC অনুমতি দাও এবং Clipi-এর Graphical Setup অনুসরণ করো।
4. Install Location নির্বাচন করো। Default: `C:\Program Files\Clipi`।
5. শেষ Screen-এ Launch Clipi now এবং Create Desktop Shortcut প্রয়োজন অনুযায়ী Selected রেখে Finish চাপো।

**installer.exe** GUI/Windowed mode-এ Build হয়; এটি চালালে Terminal/CMD খোলার কথা নয়। Uninstaller একই Installer-এর ভেতরে Embedded থাকে এবং Install হওয়ার পর Clipi Folder ও Windows Installed Apps-এ যুক্ত হয়। আলাদা Uninstaller EXE Release ZIP-এ দেওয়া হয় না।

## Uninstall

Windows Settings > Apps > Installed Apps > Clipi > Uninstall অথবা Start Menu-এর **Uninstall Clipi** ব্যবহার করো। Uninstaller শুধু Installer-এর Manifest-এ থাকা Application Files ও Shortcuts মুছবে। Projects, Exported Videos, Original Media, Settings এবং `%LOCALAPPDATA%\Clipi` অক্ষত থাকবে। Uninstall শেষে Clipi Folder থাকবে।

## Developer Build

Project Root-এ একটিমাত্র Build Script: **`installer.bat`**। এটি Windows 10/11 x64 এবং Python 3.13 x64-এ চালাতে হবে। Build Script-এর সময় Terminal দেখা স্বাভাবিক, কারণ এটি Developer Build। Build Log থাকবে `build\installer_build.log`-এ। Success বা failure-এর পর Window Pause করবে।

Build শেষ হলে `installer` Folder-এ থাকবে:
- `installer.exe` — ব্যবহারকারীর জন্য Graphical Installer; এটি Terminal খুলবে না।
- `Create_Desktop_Shortcut.vbs` — প্রয়োজনে Desktop Icon তৈরি করবে।
- `INSTALL_GUIDE_EN.txt` — English Installation Guide।

একই তিনটি ফাইল `Clipi_Professional_Installer_v1.6.2.zip`-এ থাকবে। নতুন Installer ও ZIP staging folder-এ validate হওয়ার পর প্রকাশ করা হয়; build fail হলে আগের installer অক্ষত থাকে।

## Test ও Windows Validation

Project Root থেকে `python -m compileall -q main.py clipi installer_src tests` এবং `python -m pytest -q` চালাও। Portable automated test FFmpeg timeline rendering-সহ local workflows যাচাই করে। Native Windows EXE Build, UAC, GUI, Shortcut, Installed Apps এবং বাস্তব Install/Uninstall Windows PC-তে পরীক্ষা করতে হবে।
