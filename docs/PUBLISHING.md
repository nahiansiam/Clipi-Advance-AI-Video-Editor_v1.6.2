# Publishing Clipi v1.6.2

1. Confirm you own or have permission to publish the source, logos, video, GIFs, icons and manual. Review third-party licenses (including Qt/PySide6, FFmpeg and optional AI dependencies). Select a project license only after deciding distribution rights. No license has been chosen automatically.
2. Create an empty GitHub repository named `Clipi` (prefer Private until rights and release checks are complete). Do not initialize it with a README, license or gitignore.
3. Open the extracted project folder in VS Code Terminal or Git CMD and run:

```sh
git init
git add .
git status
git diff --cached --stat
git commit -m "Prepare Clipi v1.6.2 desktop source for GitHub"
git branch -M main
git remote add origin https://github.com/nahiansiam/Clipi.git
git push -u origin main
```

Review staged files before committing. If an existing repository or remote is present, inspect it rather than blindly replacing it. GitHub authentication may be required.

4. Verify the GitHub Actions result. The workflow covers portable regression tests, not Windows GUI or installer QA.
5. On Windows, test the source app, FFmpeg setup, actual video exports, GPU fallback and the installer/uninstaller. Build with `installer.bat` and publish the generated installer ZIP in GitHub Releases, not in the source tree. Do not advertise an installer download before it exists.
6. Add real application screenshots to the README, then pin the repository on your GitHub profile. Make the repository public when ready.

## Cleanup scope

The source package excludes 15 historical root-level build/upgrade/status notes and three superseded PDF manuals (v1.4.0, v1.6.0 and v1.6.1). Keep the original ZIP as an archive. The current manual, changelog, Bengali README, source, assets, installer scripts and tests remain. The 18 MB startup MP4 is intentionally tracked because `main.py` references it. The two visually identical GIF files have separate runtime references and both remain. No application Python files were modified.

The GitHub Actions workflow is newly added and must be verified on GitHub. No Windows binary, APK, or website is included.
