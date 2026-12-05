"""Package the PyInstaller onedir Clipi application as a safe ZIP payload."""
from __future__ import annotations

import argparse
import zipfile
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    source = args.source.resolve()
    output = args.output.resolve()
    if not source.is_dir() or not (source / "Clipi.exe").is_file():
        raise SystemExit(f"PyInstaller application folder is missing or incomplete: {source}")
    output.parent.mkdir(parents=True, exist_ok=True)
    files = sorted(p for p in source.rglob("*") if p.is_file())
    if not files:
        raise SystemExit("The Clipi application build is empty.")
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as archive:
        for path in files:
            archive.write(path, path.relative_to(source).as_posix())
    with zipfile.ZipFile(output, "r") as archive:
        bad = archive.testzip()
        if bad:
            raise SystemExit(f"Payload verification failed for: {bad}")
    print(f"Payload created: {output}")
    print(f"Files: {len(files)}")
    print(f"Compressed size: {output.stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
