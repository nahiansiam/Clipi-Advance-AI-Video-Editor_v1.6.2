"""Detached Windows cleanup helper for the branded Clipi uninstaller.

The helper runs from %TEMP% after the GUI uninstaller exits. It removes only
``<install_dir>/uninstaller.exe`` and deliberately leaves the Clipi install
folder itself in place, as requested. User-created files are never touched.
"""
from __future__ import annotations

import ctypes
import os
import sys
import time
from pathlib import Path


SYNCHRONIZE = 0x00100000
WAIT_OBJECT_0 = 0x00000000
WAIT_TIMEOUT = 0x00000102
WAIT_FAILED = 0xFFFFFFFF
MOVEFILE_DELAY_UNTIL_REBOOT = 0x00000004


def _wait_for_parent_exit(parent_pid: int, timeout_seconds: float = 180.0) -> bool:
    """Wait for the GUI uninstaller process to release its executable image.

    Returns False when the process cannot be opened or Windows reports a wait
    failure. The caller still performs bounded delete retries in that case.
    """
    if os.name != "nt":
        return True

    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    # DWORD is important: WAIT_FAILED must be read as unsigned 0xFFFFFFFF.
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    handle = kernel32.OpenProcess(SYNCHRONIZE, False, int(parent_pid))
    if not handle:
        # The process may already have exited. File-delete retries below are
        # the final authority and safely handle both exited and locked states.
        return False

    deadline = time.monotonic() + max(1.0, float(timeout_seconds))
    try:
        while time.monotonic() < deadline:
            remaining_ms = max(1, int((deadline - time.monotonic()) * 1000))
            result = int(kernel32.WaitForSingleObject(handle, min(remaining_ms, 1000)))
            if result == WAIT_OBJECT_0:
                return True
            if result == WAIT_FAILED:
                return False
            if result != WAIT_TIMEOUT:
                return False
        return False
    finally:
        kernel32.CloseHandle(handle)


def remove_uninstaller_file(
    install_dir: Path,
    *,
    attempts: int = 120,
    delay_seconds: float = 0.5,
) -> bool:
    """Remove only the installed uninstaller.exe, keeping its parent folder.

    Repeated attempts handle the short interval in which Windows still holds
    the uninstaller executable open. Missing files count as successful cleanup.
    """
    target = Path(install_dir) / "uninstaller.exe"
    for attempt in range(max(1, int(attempts))):
        try:
            target.unlink(missing_ok=True)
            return not target.exists()
        except FileNotFoundError:
            return True
        except OSError:
            if attempt + 1 < max(1, int(attempts)):
                time.sleep(max(0.0, float(delay_seconds)))
    return not target.exists()


def _schedule_delete_at_reboot(path: Path) -> bool:
    """Ask Windows to remove a still-locked file at the next reboot."""
    if os.name != "nt" or not Path(path).exists():
        return False
    try:
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.MoveFileExW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD]
        kernel32.MoveFileExW.restype = wintypes.BOOL
        return bool(kernel32.MoveFileExW(str(Path(path)), None, MOVEFILE_DELAY_UNTIL_REBOOT))
    except Exception:
        return False


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) != 3:
        return 2

    install_dir = Path(args[0])
    try:
        parent_pid = int(args[1])
    except (TypeError, ValueError):
        return 2
    helper_path = Path(args[2])

    # Do not remove the parent directory: the user explicitly wants the Clipi
    # folder to remain after uninstall, even when it becomes empty.
    _wait_for_parent_exit(parent_pid)
    removed = remove_uninstaller_file(install_dir)
    if not removed:
        # Last-resort Windows cleanup if a security scanner or another process
        # keeps the executable locked beyond the retry window.
        removed = _schedule_delete_at_reboot(install_dir / "uninstaller.exe")

    # This helper is running from %TEMP%; schedule its own one-file executable
    # for deletion at reboot because Windows cannot unlink a running image.
    _schedule_delete_at_reboot(helper_path)
    return 0 if removed else 1


if __name__ == "__main__":
    raise SystemExit(main())
