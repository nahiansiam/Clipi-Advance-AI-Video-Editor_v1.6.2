"""Create the end-user ZIP with one GUI installer and a desktop shortcut helper."""
from __future__ import annotations

import argparse
import zipfile
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    release = args.release_dir.resolve()
    output = args.output.resolve()
    required = [
        release / "installer.exe",
        release / "Create_Desktop_Shortcut.vbs",
        release / "INSTALL_GUIDE_EN.txt",
    ]
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        raise SystemExit("Missing release files:\n" + "\n".join(missing))

    # A standalone uninstaller is deliberately not shipped beside the installer.
    # It is embedded in installer.exe and copied into the selected Clipi folder.
    forbidden = release / "uninstaller.exe"
    if forbidden.exists():
        forbidden.unlink()

    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(
        output, "w", compression=zipfile.ZIP_DEFLATED,
        compresslevel=6, allowZip64=True,
    ) as archive:
        for path in required:
            archive.write(path, path.name)

    with zipfile.ZipFile(output, "r") as archive:
        expected = {path.name for path in required}
        actual = set(archive.namelist())
        if actual != expected:
            raise SystemExit(f"Unexpected release contents: {sorted(actual)}")
        bad = archive.testzip()
        if bad:
            raise SystemExit(f"Release ZIP verification failed for: {bad}")

    print(f"Release package: {output}")
    print("Included files: installer.exe, Create_Desktop_Shortcut.vbs, INSTALL_GUIDE_EN.txt")
    print("The branded uninstaller is embedded in installer.exe and installed with Clipi.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
