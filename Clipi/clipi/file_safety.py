"""Small file-system safety helpers shared by media export workers."""
from __future__ import annotations

import os
from pathlib import Path


def publish_without_overwrite(temporary: str | Path, destination: str | Path) -> None:
    """Publish a completed file without replacing a destination created concurrently."""
    source = Path(temporary)
    target = Path(destination)
    try:
        os.link(source, target)
        source.unlink(missing_ok=True)
        return
    except FileExistsError:
        raise FileExistsError(f"An output file appeared during export and was preserved: {target}")
    except OSError:
        # Some filesystems do not support hard links. Exclusive creation keeps
        # the no-overwrite guarantee on those filesystems as well.
        try:
            with target.open("xb") as output_stream, source.open("rb") as input_stream:
                while True:
                    chunk = input_stream.read(1024 * 1024)
                    if not chunk:
                        break
                    output_stream.write(chunk)
                output_stream.flush()
                os.fsync(output_stream.fileno())
            source.unlink(missing_ok=True)
        except FileExistsError:
            raise FileExistsError(f"An output file appeared during export and was preserved: {target}")
        except Exception:
            try:
                target.unlink(missing_ok=True)
            except OSError:
                pass
            raise


def file_state(path: str | Path):
    """Return a stable lstat snapshot, or None when the path does not exist."""
    target = Path(path)
    try:
        info = target.lstat()
    except FileNotFoundError:
        return None
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_mode)


def atomic_replace_if_unchanged(temporary: str | Path, destination: str | Path, expected_state) -> None:
    """Atomically replace a confirmed destination only if it has not changed."""
    target = Path(destination)
    if file_state(target) != expected_state:
        raise RuntimeError(f"The destination changed while rendering; the existing file was preserved: {target}")
    os.replace(Path(temporary), target)
