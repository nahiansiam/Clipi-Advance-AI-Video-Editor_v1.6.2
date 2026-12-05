"""Windows installation primitives for the Clipi graphical installer.

This module deliberately keeps installation state separate from Clipi's user data.
It can be imported on non-Windows hosts for validation and automated tests.
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import tempfile
import time
import uuid
import zipfile
from pathlib import Path, PurePosixPath
from typing import Callable, Iterable

APP_NAME = "Clipi"
APP_VERSION = "1.6.2"
MANIFEST_NAME = ".clipi_install_manifest.json"
UNINSTALL_REGISTRY_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Clipi"
LEGACY_INNO_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{B1F72E7B-94E0-4F51-9D6A-6C1F10600001}_is1"
CHUNK_SIZE = 1024 * 1024


class InstallError(RuntimeError):
    """A user-actionable installation or uninstallation error."""


class InstallCancelled(InstallError):
    """Raised when the user cancels an installation operation."""


def _safe_archive_name(name: str) -> Path:
    """Convert a ZIP member to a safe relative path; reject traversal/absolute paths."""
    normalized = name.replace("\\", "/")
    pure = PurePosixPath(normalized)
    if not normalized or pure.is_absolute() or any(part in {"", ".", ".."} for part in pure.parts):
        raise InstallError(f"The application package contains an unsafe path: {name}")
    if pure.parts and ":" in pure.parts[0]:
        raise InstallError(f"The application package contains an invalid path: {name}")
    return Path(*pure.parts)


def _safe_install_target(install_dir: Path, relative: Path, *, reject_symlink_parent: bool = True) -> Path | None:
    """Resolve a manifest-relative target without following an in-tree symlink outwards."""
    root = Path(install_dir).resolve()
    target = root / relative
    current = root
    for part in relative.parts[:-1]:
        current = current / part
        if current.is_symlink():
            if reject_symlink_parent:
                raise InstallError(f"A symbolic-link directory blocks a safe installation path: {current}")
            return None
    try:
        resolved_parent = target.parent.resolve(strict=False)
        if not resolved_parent.is_relative_to(root):
            if reject_symlink_parent:
                raise InstallError(f"A manifest path resolves outside the Clipi installation folder: {relative.as_posix()}")
            return None
    except OSError as exc:
        if reject_symlink_parent:
            raise InstallError(f"Could not safely resolve an installation path: {relative.as_posix()}") from exc
        return None
    return target


def inspect_payload(payload_zip: Path) -> tuple[int, list[zipfile.ZipInfo]]:
    payload_zip = Path(payload_zip)
    if not payload_zip.is_file():
        raise InstallError("The Clipi application package is missing. Please use the complete installer package.")
    try:
        archive = zipfile.ZipFile(payload_zip, "r")
    except (OSError, zipfile.BadZipFile) as exc:
        raise InstallError(f"The Clipi application package could not be opened: {exc}") from exc
    with archive:
        # ZIP CRCs are verified as each member is streamed during installation.
        # Avoid decompressing the entire payload twice before the wizard opens.
        infos = []
        total = 0
        seen_names = set()
        for info in archive.infolist():
            if info.is_dir():
                continue
            relative = _safe_archive_name(info.filename)
            normalized_name = relative.as_posix().casefold()
            if normalized_name in seen_names:
                raise InstallError(f"The application package contains a duplicate file path: {info.filename}")
            seen_names.add(normalized_name)
            # ZIP symlinks are not needed for this Windows application payload.
            mode = (info.external_attr >> 16) & 0xFFFF
            if stat.S_ISLNK(mode):
                raise InstallError(f"The application package contains an unsupported symbolic link: {info.filename}")
            infos.append(info)
            total += int(info.file_size)
        if not infos:
            raise InstallError("The application package is empty.")
        if not any(_safe_archive_name(i.filename).as_posix().casefold() == "clipi.exe" for i in infos):
            raise InstallError("The application package does not contain Clipi.exe at its root.")
        return total, infos


def nearest_existing_parent(path: Path) -> Path:
    current = Path(path).expanduser()
    while not current.exists() and current != current.parent:
        current = current.parent
    return current


def disk_space(path: Path) -> tuple[int, int]:
    probe = nearest_existing_parent(Path(path))
    try:
        usage = shutil.disk_usage(probe)
    except OSError as exc:
        raise InstallError(f"Cannot check available disk space for this location: {exc}") from exc
    return int(usage.free), int(usage.total)


def validate_install_location(path_text: str, required_bytes: int = 0) -> Path:
    raw = (path_text or "").strip().strip('"')
    if not raw:
        raise InstallError("Please choose an installation folder.")
    path = Path(raw).expanduser()
    if path.is_symlink():
        raise InstallError("The selected installation folder is a symbolic link. Choose a normal local folder.")
    if not path.is_absolute():
        raise InstallError("Please choose an absolute Windows installation path.")
    # Do not allow installing directly to a drive root.
    if path.parent == path:
        raise InstallError("Please choose a folder inside the drive, not the drive root.")
    if path.exists() and not path.is_dir():
        raise InstallError("The selected installation location is a file. Please choose a folder.")
    if path.exists():
        try:
            entries = list(path.iterdir())
        except OSError as exc:
            raise InstallError(f"The selected folder cannot be accessed: {exc}") from exc
        stale_uninstaller_only = (
            len(entries) == 1
            and entries[0].is_file()
            and entries[0].name.lower() == "uninstaller.exe"
        )
        if entries and not (path / "Clipi.exe").is_file() and not (path / MANIFEST_NAME).is_file() and not stale_uninstaller_only:
            raise InstallError("The selected folder is not empty and does not contain an existing Clipi installation. Choose an empty folder.")
    free, _ = disk_space(path)
    if required_bytes and free < required_bytes + (100 * 1024 * 1024):
        raise InstallError(
            f"Not enough free disk space. Required: {format_bytes(required_bytes)} plus 100 MB working space; "
            f"available: {format_bytes(free)}."
        )
    return path


def format_bytes(value: int) -> str:
    amount = float(max(0, value))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if amount < 1024 or unit == "TB":
            return f"{amount:.1f} {unit}" if unit != "B" else f"{int(amount)} B"
        amount /= 1024
    return f"{amount:.1f} TB"


def _cancelled(cancel_event) -> bool:
    return bool(cancel_event is not None and cancel_event.is_set())


def _emit(progress_cb: Callable[[int, str], None] | None, value: int, message: str) -> None:
    if progress_cb:
        progress_cb(max(0, min(100, int(value))), message)


def _read_manifest(install_dir: Path) -> dict:
    manifest_path = install_dir / MANIFEST_NAME
    if not manifest_path.is_file():
        return {}
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _write_manifest(install_dir: Path, files: Iterable[str]) -> None:
    data = {
        "application": APP_NAME,
        "version": APP_VERSION,
        "installed_at": int(time.time()),
        "files": sorted(set(files)),
        "user_data_location": "%LOCALAPPDATA%\\Clipi (preserved during uninstall)",
    }
    target = install_dir / MANIFEST_NAME
    temp = target.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(temp, target)


def _is_windows() -> bool:
    return os.name == "nt"


def legacy_inno_install_path() -> Path | None:
    """Return the previous per-user Inno Setup location when it still exists."""
    candidates: list[Path] = []
    if _is_windows():
        try:
            import winreg
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, LEGACY_INNO_KEY, 0, winreg.KEY_READ)
            try:
                value, _kind = winreg.QueryValueEx(key, "InstallLocation")
                if value:
                    candidates.append(Path(value))
            finally:
                winreg.CloseKey(key)
        except OSError:
            pass
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidates.append(Path(local) / "Programs" / "Clipi")
    for candidate in candidates:
        if (candidate / "Clipi.exe").is_file() and not (candidate / MANIFEST_NAME).is_file():
            return candidate
    return None


def is_clipi_running() -> bool:
    """Best-effort Windows process check that avoids force-closing unsaved work."""
    if not _is_windows():
        return False
    import ctypes
    from ctypes import wintypes

    TH32CS_SNAPPROCESS = 0x00000002
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD), ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", wintypes.LONG),
            ("dwFlags", wintypes.DWORD), ("szExeFile", wintypes.WCHAR * 260),
        ]

    kernel32 = ctypes.windll.kernel32
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snapshot == INVALID_HANDLE_VALUE:
        return False
    entry = PROCESSENTRY32W()
    entry.dwSize = ctypes.sizeof(entry)
    found = False
    try:
        if kernel32.Process32FirstW(snapshot, ctypes.byref(entry)):
            while True:
                if entry.szExeFile.lower() == "clipi.exe":
                    found = True
                    break
                if not kernel32.Process32NextW(snapshot, ctypes.byref(entry)):
                    break
    finally:
        kernel32.CloseHandle(snapshot)
    return found


def _known_folder(csidl: int) -> Path:
    import ctypes
    from ctypes import wintypes
    buffer = ctypes.create_unicode_buffer(32768)
    result = ctypes.windll.shell32.SHGetFolderPathW(None, csidl, None, 0, buffer)
    if result != 0 or not buffer.value:
        raise InstallError("Windows could not resolve the Desktop or Start Menu folder.")
    return Path(buffer.value)


def _guid(value: str):
    import ctypes
    class GUID(ctypes.Structure):
        _fields_ = [("Data1", ctypes.c_ulong), ("Data2", ctypes.c_ushort), ("Data3", ctypes.c_ushort), ("Data4", ctypes.c_ubyte * 8)]
    import uuid as _uuid
    parsed = _uuid.UUID(value)
    raw = parsed.bytes_le
    return GUID.from_buffer_copy(raw)


def create_windows_shortcut(
    target: Path, shortcut_path: Path, icon_path: Path | None = None,
    arguments: str = "", description: str = "Clipi — Advanced AI Video Editor",
) -> None:
    """Create a real .lnk using the Windows ShellLink COM interface (no shell script)."""
    if not _is_windows():
        return
    import ctypes
    from ctypes import wintypes
    ole32 = ctypes.windll.ole32
    HRESULT = ctypes.c_long
    CLSCTX_INPROC_SERVER = 1
    CLSID_SHELL_LINK = _guid("00021401-0000-0000-C000-000000000046")
    IID_ISHELL_LINK_W = _guid("000214F9-0000-0000-C000-000000000046")
    IID_IPERSIST_FILE = _guid("0000010B-0000-0000-C000-000000000046")
    ole32.CoInitialize(None)
    shell_link = ctypes.c_void_p()
    persist = ctypes.c_void_p()
    try:
        result = ole32.CoCreateInstance(
            ctypes.byref(CLSID_SHELL_LINK), None, CLSCTX_INPROC_SERVER,
            ctypes.byref(IID_ISHELL_LINK_W), ctypes.byref(shell_link),
        )
        if result < 0 or not shell_link.value:
            raise InstallError(f"Windows could not create an application shortcut (0x{result & 0xffffffff:08X}).")
        vtable = ctypes.cast(shell_link, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        def call(index, restype, *argtypes):
            return ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(vtable[index])
        if call(20, HRESULT, wintypes.LPCWSTR)(shell_link, str(target)) < 0:
            raise InstallError("Windows could not set the shortcut target.")
        call(9, HRESULT, wintypes.LPCWSTR)(shell_link, str(target.parent))
        call(7, HRESULT, wintypes.LPCWSTR)(shell_link, description)
        if arguments:
            call(11, HRESULT, wintypes.LPCWSTR)(shell_link, arguments)
        if icon_path and Path(icon_path).is_file():
            call(17, HRESULT, wintypes.LPCWSTR, ctypes.c_int)(shell_link, str(icon_path), 0)
        result = call(0, HRESULT, ctypes.POINTER(type(IID_IPERSIST_FILE)), ctypes.POINTER(ctypes.c_void_p))(
            shell_link, ctypes.byref(IID_IPERSIST_FILE), ctypes.byref(persist)
        )
        if result < 0 or not persist.value:
            raise InstallError("Windows could not prepare the application shortcut file.")
        persist_vtable = ctypes.cast(persist, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        save = ctypes.WINFUNCTYPE(HRESULT, ctypes.c_void_p, wintypes.LPCWSTR, wintypes.BOOL)(persist_vtable[6])
        shortcut_path.parent.mkdir(parents=True, exist_ok=True)
        result = save(persist, str(shortcut_path), True)
        if result < 0:
            raise InstallError("Windows could not save the application shortcut.")
    finally:
        if persist.value:
            vt = ctypes.cast(persist, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
            ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vt[2])(persist)
        if shell_link.value:
            vt = ctypes.cast(shell_link, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
            ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vt[2])(shell_link)
        ole32.CoUninitialize()


def create_shortcuts(install_dir: Path, desktop: bool) -> list[Path]:
    if not _is_windows():
        return []
    exe = install_dir / "Clipi.exe"
    uninstaller = install_dir / "uninstaller.exe"
    icon = install_dir / "_internal" / "assets" / "clipi.ico"
    if not icon.is_file():
        icon = install_dir / "assets" / "clipi.ico"
    created: list[Path] = []
    programs = _known_folder(2) / "Clipi"
    try:
        start_link = programs / "Clipi.lnk"
        create_windows_shortcut(exe, start_link, icon)
        created.append(start_link)
        uninstall_link = programs / "Uninstall Clipi.lnk"
        create_windows_shortcut(
            uninstaller, uninstall_link, icon, "--uninstall",
            "Uninstall Clipi — Advanced AI Video Editor",
        )
        created.append(uninstall_link)
        if desktop:
            desktop_link = _known_folder(0x10) / "Clipi.lnk"
            create_windows_shortcut(exe, desktop_link, icon)
            created.append(desktop_link)
        return created
    except Exception:
        for item in created:
            try:
                item.unlink(missing_ok=True)
            except OSError:
                pass
        raise


def create_desktop_shortcut(install_dir: Path) -> Path | None:
    """Create only the optional Desktop shortcut after the user confirms it."""
    if not _is_windows():
        return None
    install_dir = Path(install_dir)
    icon = install_dir / "_internal" / "assets" / "clipi.ico"
    if not icon.is_file():
        icon = install_dir / "assets" / "clipi.ico"
    shortcut = _known_folder(0x10) / "Clipi.lnk"
    create_windows_shortcut(install_dir / "Clipi.exe", shortcut, icon)
    return shortcut


def remove_shortcuts() -> None:
    if not _is_windows():
        return
    try:
        candidates = [
            _known_folder(0x10) / "Clipi.lnk",
            _known_folder(2) / "Clipi" / "Clipi.lnk",
            _known_folder(2) / "Clipi" / "Uninstall Clipi.lnk",
        ]
    except Exception:
        return
    for item in candidates:
        try:
            item.unlink(missing_ok=True)
        except OSError:
            pass
    try:
        (_known_folder(2) / "Clipi").rmdir()
    except OSError:
        pass


def register_uninstall(install_dir: Path, required_bytes: int) -> None:
    if not _is_windows():
        return
    import winreg
    key_path = UNINSTALL_REGISTRY_KEY
    key = winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, key_path, 0, winreg.KEY_SET_VALUE | getattr(winreg, "KEY_WOW64_64KEY", 0))
    try:
        values = {
            "DisplayName": ("Clipi — Advanced AI Video Editor", winreg.REG_SZ),
            "DisplayVersion": (APP_VERSION, winreg.REG_SZ),
            "Publisher": ("Nahian Kabir Siam", winreg.REG_SZ),
            "InstallLocation": (str(install_dir), winreg.REG_SZ),
            "DisplayIcon": (str((install_dir / "_internal" / "assets" / "clipi.ico") if (install_dir / "_internal" / "assets" / "clipi.ico").is_file() else (install_dir / "assets" / "clipi.ico")), winreg.REG_SZ),
            "UninstallString": (f'"{install_dir / "uninstaller.exe"}" --uninstall', winreg.REG_SZ),
            "NoModify": (1, winreg.REG_DWORD),
            "NoRepair": (1, winreg.REG_DWORD),
            "EstimatedSize": (max(1, int(required_bytes // 1024)), winreg.REG_DWORD),
        }
        for name, (value, kind) in values.items():
            winreg.SetValueEx(key, name, 0, kind, value)
    finally:
        winreg.CloseKey(key)


def registered_install_dir() -> Path | None:
    """Read the registered Clipi install path so a distributed uninstaller can find it."""
    if not _is_windows():
        return None
    import winreg
    try:
        key = winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, UNINSTALL_REGISTRY_KEY, 0,
            winreg.KEY_READ | getattr(winreg, "KEY_WOW64_64KEY", 0),
        )
        try:
            value, _kind = winreg.QueryValueEx(key, "InstallLocation")
        finally:
            winreg.CloseKey(key)
        candidate = Path(value)
        return candidate if (candidate / MANIFEST_NAME).is_file() else None
    except OSError:
        return None


def snapshot_uninstall_registration():
    """Capture the current machine-wide Clipi uninstall entry for safe upgrade rollback."""
    if not _is_windows():
        return None
    import winreg
    try:
        key = winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, UNINSTALL_REGISTRY_KEY, 0,
            winreg.KEY_READ | getattr(winreg, "KEY_WOW64_64KEY", 0),
        )
    except OSError:
        return None
    values = {}
    try:
        index = 0
        while True:
            try:
                name, value, kind = winreg.EnumValue(key, index)
            except OSError:
                break
            values[name] = (value, kind)
            index += 1
    finally:
        winreg.CloseKey(key)
    return values


def restore_uninstall_registration(snapshot) -> None:
    """Restore the previous uninstall entry after a failed installation transaction."""
    if not _is_windows():
        return
    import winreg
    access = winreg.KEY_SET_VALUE | getattr(winreg, "KEY_WOW64_64KEY", 0)
    if snapshot is None:
        try:
            winreg.DeleteKeyEx(winreg.HKEY_LOCAL_MACHINE, UNINSTALL_REGISTRY_KEY, getattr(winreg, "KEY_WOW64_64KEY", 0), 0)
        except (OSError, AttributeError):
            try:
                winreg.DeleteKey(winreg.HKEY_LOCAL_MACHINE, UNINSTALL_REGISTRY_KEY)
            except OSError:
                pass
        return
    key = winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, UNINSTALL_REGISTRY_KEY, 0, access)
    try:
        current_names = []
        index = 0
        while True:
            try:
                name, _value, _kind = winreg.EnumValue(key, index)
            except OSError:
                break
            current_names.append(name)
            index += 1
        for name in current_names:
            if name not in snapshot:
                try:
                    winreg.DeleteValue(key, name)
                except OSError:
                    pass
        for name, (value, kind) in snapshot.items():
            winreg.SetValueEx(key, name, 0, kind, value)
    finally:
        winreg.CloseKey(key)


def unregister_uninstall() -> None:
    if not _is_windows():
        return
    import winreg
    for hive, subkey in (
        (winreg.HKEY_LOCAL_MACHINE, UNINSTALL_REGISTRY_KEY),
        (winreg.HKEY_CURRENT_USER, LEGACY_INNO_KEY),
    ):
        try:
            winreg.DeleteKeyEx(hive, subkey, getattr(winreg, "KEY_WOW64_64KEY", 0), 0)
        except (FileNotFoundError, OSError, AttributeError):
            try:
                winreg.DeleteKey(hive, subkey)
            except OSError:
                pass


def install_application(
    payload_zip: Path,
    uninstaller_exe: Path,
    install_dir: Path,
    create_desktop: bool = True,
    progress_cb: Callable[[int, str], None] | None = None,
    cancel_event=None,
) -> dict:
    """Extract, stage and atomically-ish commit the app while preserving unmanaged files."""
    payload_zip = Path(payload_zip)
    uninstaller_exe = Path(uninstaller_exe)
    install_dir = Path(install_dir)
    total_bytes, infos = inspect_payload(payload_zip)
    if not uninstaller_exe.is_file():
        raise InstallError("The Clipi uninstaller component is missing from this setup package.")
    # The new payload is staged beside the destination before commit.
    # Two payload copies are therefore needed temporarily; the old files are moved
    # into rollback storage rather than duplicated during an upgrade.
    uninstaller_size = uninstaller_exe.stat().st_size
    extract_total = max(1, total_bytes + uninstaller_size)
    required = 2 * (total_bytes + uninstaller_size)
    install_dir = validate_install_location(str(install_dir), required).resolve()
    if is_clipi_running():
        raise InstallError("Please close Clipi before installing or updating it, then try again.")

    install_dir.parent.mkdir(parents=True, exist_ok=True)
    was_existing_install = (install_dir / "Clipi.exe").is_file() if install_dir.exists() else False
    old_manifest = _read_manifest(install_dir) if install_dir.exists() else {}
    old_manifest_path = install_dir / MANIFEST_NAME
    if old_manifest_path.is_symlink():
        raise InstallError("The existing Clipi installation manifest is a symbolic link. Update was stopped to protect other files.")
    old_manifest_existed = old_manifest_path.is_file()
    try:
        old_manifest_bytes = old_manifest_path.read_bytes() if old_manifest_existed else None
    except OSError as exc:
        raise InstallError(f"The existing Clipi installation manifest cannot be backed up: {exc}") from exc
    registry_snapshot = snapshot_uninstall_registration()
    stage_root = Path(tempfile.mkdtemp(prefix=".ClipiSetup-", dir=str(install_dir.parent)))
    backup_root = stage_root / "_rollback"
    staged_app = stage_root / "app"
    copied: list[str] = []
    backed_up: list[str] = []
    registry_attempted = False
    shortcuts_created: list[Path] = []
    try:
        staged_app.mkdir(parents=True, exist_ok=True)
        # Phase A: extract archive to a same-volume staging directory.
        _emit(progress_cb, 0, "Preparing installation...")
        written = 0
        with zipfile.ZipFile(payload_zip, "r") as archive:
            for info in infos:
                if _cancelled(cancel_event):
                    raise InstallCancelled("Installation was cancelled.")
                relative = _safe_archive_name(info.filename)
                destination = staged_app / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(info, "r") as source, destination.open("wb") as output:
                    while True:
                        if _cancelled(cancel_event):
                            raise InstallCancelled("Installation was cancelled.")
                        chunk = source.read(CHUNK_SIZE)
                        if not chunk:
                            break
                        output.write(chunk)
                        written += len(chunk)
                        percent = int((written / extract_total) * 45)
                        _emit(progress_cb, percent, f"Extracting {relative.as_posix()}...")
                try:
                    os.chmod(destination, destination.stat().st_mode | stat.S_IWRITE)
                except OSError:
                    pass
        if _cancelled(cancel_event):
            raise InstallCancelled("Installation was cancelled.")
        staged_uninstaller = staged_app / "uninstaller.exe"
        with uninstaller_exe.open("rb") as source, staged_uninstaller.open("wb") as output:
            while True:
                if _cancelled(cancel_event):
                    raise InstallCancelled("Installation was cancelled.")
                chunk = source.read(CHUNK_SIZE)
                if not chunk:
                    break
                output.write(chunk)
                written += len(chunk)
                percent = int((written / extract_total) * 45)
                _emit(progress_cb, percent, "Preparing the Clipi uninstaller...")
        shutil.copystat(uninstaller_exe, staged_uninstaller)
        files_to_install = [p for p in staged_app.rglob("*") if p.is_file()]
        relative_files = [p.relative_to(staged_app).as_posix() for p in files_to_install]
        if "Clipi.exe" not in relative_files:
            raise InstallError("The staged application is missing Clipi.exe at its root.")

        # Phase B: merge staged files into the target, backing up only collisions.
        _emit(progress_cb, 46, "Installing application components...")
        backup_root.mkdir(parents=True, exist_ok=True)
        total_commit = max(1, sum(max(1, p.stat().st_size) for p in files_to_install))
        committed = 0
        for source in files_to_install:
            if _cancelled(cancel_event):
                raise InstallCancelled("Installation was cancelled.")
            relative = source.relative_to(staged_app)
            destination = _safe_install_target(install_dir, relative)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination = _safe_install_target(install_dir, relative)
            if destination.is_symlink():
                raise InstallError(f"A symbolic link blocks an installed application file: {relative.as_posix()}")
            if destination.exists():
                if destination.is_dir():
                    raise InstallError(f"A folder conflicts with an application file: {destination}")
                try:
                    os.chmod(destination, destination.stat().st_mode | stat.S_IWRITE)
                except OSError:
                    pass
                backup = backup_root / relative
                backup.parent.mkdir(parents=True, exist_ok=True)
                os.replace(destination, backup)
                backed_up.append(relative.as_posix())
            fd, temp_name = tempfile.mkstemp(
                prefix=f".{destination.name}.clipi-new-", dir=str(destination.parent)
            )
            os.close(fd)
            temp_target = Path(temp_name)
            file_size = source.stat().st_size
            try:
                with source.open("rb") as source_stream, temp_target.open("wb") as target_stream:
                    while True:
                        if _cancelled(cancel_event):
                            raise InstallCancelled("Installation was cancelled.")
                        chunk = source_stream.read(CHUNK_SIZE)
                        if not chunk:
                            break
                        target_stream.write(chunk)
                        committed += len(chunk)
                        percent = 46 + int((committed / total_commit) * 44)
                        _emit(progress_cb, percent, f"Installing {relative.as_posix()}...")
                if file_size == 0:
                    committed += 1
                shutil.copystat(source, temp_target)
                destination = _safe_install_target(install_dir, relative)
                if destination.is_symlink():
                    raise InstallError(f"A symbolic link appeared at an installation target: {relative.as_posix()}")
                os.replace(temp_target, destination)
            except Exception:
                try:
                    temp_target.unlink(missing_ok=True)
                except OSError:
                    pass
                raise
            copied.append(relative.as_posix())
            if file_size == 0:
                percent = 46 + int((committed / total_commit) * 44)
                _emit(progress_cb, percent, f"Installing {relative.as_posix()}...")

        if _cancelled(cancel_event):
            raise InstallCancelled("Installation was cancelled.")
        _emit(progress_cb, 92, "Creating application shortcuts...")
        shortcuts_created = create_shortcuts(install_dir, create_desktop)
        if _cancelled(cancel_event):
            raise InstallCancelled("Installation was cancelled.")
        _emit(progress_cb, 96, "Registering Clipi in Windows Installed Apps...")
        registry_attempted = _is_windows()
        register_uninstall(install_dir, total_bytes + uninstaller_exe.stat().st_size)
        if _cancelled(cancel_event):
            raise InstallCancelled("Installation was cancelled.")
        _write_manifest(install_dir, relative_files)
        if _cancelled(cancel_event):
            raise InstallCancelled("Installation was cancelled.")

        # Replace the legacy Inno Setup registration/files only after the new
        # installation has been committed successfully in the same directory.
        if _is_windows():
            import winreg
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, LEGACY_INNO_KEY)
            except OSError:
                pass
            for legacy_name in ("unins000.exe", "unins000.dat"):
                try:
                    (install_dir / legacy_name).unlink(missing_ok=True)
                except OSError:
                    pass

        # Remove obsolete files only when a previous Clipi manifest proves ownership.
        old_files = old_manifest.get("files", []) if isinstance(old_manifest.get("files", []), list) else []
        new_set = set(relative_files)
        for old_name in old_files:
            try:
                relative = _safe_archive_name(str(old_name))
            except InstallError:
                continue
            if relative.as_posix() not in new_set:
                obsolete = _safe_install_target(install_dir, relative, reject_symlink_parent=False)
                if obsolete is None:
                    continue
                try:
                    obsolete.unlink(missing_ok=True)
                except OSError:
                    pass

        _emit(progress_cb, 98, "Cleaning temporary installation files...")
        shutil.rmtree(stage_root, ignore_errors=True)
        _emit(progress_cb, 100, "Installation completed successfully.")
        return {
            "install_dir": str(install_dir),
            "installed_files": len(relative_files),
            "required_bytes": required,
            "shortcuts": [str(p) for p in shortcuts_created],
            "upgraded": bool(was_existing_install),
        }
    except Exception:
        # Roll back only files touched by this transaction; never remove unrelated user files.
        for name in reversed(copied):
            try:
                target = _safe_install_target(install_dir, _safe_archive_name(name), reject_symlink_parent=False)
                if target is not None:
                    target.unlink(missing_ok=True)
            except (OSError, InstallError):
                pass
        for name in backed_up:
            source = backup_root / _safe_archive_name(name)
            destination = _safe_install_target(install_dir, _safe_archive_name(name), reject_symlink_parent=False)
            try:
                if source.is_file() and destination is not None:
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination = _safe_install_target(install_dir, _safe_archive_name(name), reject_symlink_parent=False)
                    if destination is not None and not destination.is_symlink():
                        shutil.copy2(source, destination)
            except OSError:
                pass
        if old_manifest_existed and old_manifest_bytes is not None:
            try:
                old_manifest_path.write_bytes(old_manifest_bytes)
            except OSError:
                pass
        elif not old_manifest_existed:
            try:
                old_manifest_path.unlink(missing_ok=True)
            except OSError:
                pass
        if registry_attempted:
            restore_uninstall_registration(registry_snapshot)
        for shortcut in shortcuts_created:
            try:
                shortcut.unlink(missing_ok=True)
            except OSError:
                pass
        raise
    finally:
        if stage_root.exists():
            shutil.rmtree(stage_root, ignore_errors=True)


def uninstall_application(
    install_dir: Path,
    progress_cb: Callable[[int, str], None] | None = None,
    cancel_event=None,
) -> dict:
    """Remove only manifest-owned installation files. Per-user data is never deleted."""
    raw_install_dir = Path(install_dir).expanduser()
    if raw_install_dir.is_symlink():
        raise InstallError("The Clipi installation folder is a symbolic link. Uninstallation was stopped to protect other files.")
    install_dir = raw_install_dir.resolve()
    if is_clipi_running():
        raise InstallError("Clipi is still running. Save your work, close Clipi, and select Check Again.")
    manifest_path = install_dir / MANIFEST_NAME
    if manifest_path.is_symlink():
        raise InstallError("The Clipi installation manifest is a symbolic link. Uninstallation was stopped to protect other files.")
    manifest = _read_manifest(install_dir)
    files = manifest.get("files", []) if isinstance(manifest.get("files", []), list) else []
    if not files:
        # For a damaged/missing manifest, do not guess which files are safe to delete.
        raise InstallError("The installation manifest is missing or damaged. Clipi was not removed to protect unrelated files.")
    weights = []
    for name in files:
        try:
            relative = _safe_archive_name(str(name))
            candidate = _safe_install_target(install_dir, relative, reject_symlink_parent=False)
            weights.append(max(1, candidate.stat().st_size if candidate is not None and candidate.is_file() else 1))
        except (OSError, InstallError):
            weights.append(1)
    total_weight = max(1, sum(weights))
    completed_weight = 0
    removed = 0
    for index, name in enumerate(files, 1):
        if _cancelled(cancel_event):
            raise InstallCancelled("Uninstallation was cancelled.")
        try:
            relative = _safe_archive_name(str(name))
        except InstallError:
            continue
        if relative.name.lower() == "uninstaller.exe":
            continue  # A detached helper removes this executable after exit; the Clipi folder is intentionally retained.
        target = _safe_install_target(install_dir, relative, reject_symlink_parent=False)
        if target is None:
            continue
        try:
            weight = max(1, target.stat().st_size if target.is_file() else 1)
        except OSError:
            weight = 1
        try:
            if target.is_file() or target.is_symlink():
                target.unlink(missing_ok=True)
            elif target.is_dir():
                try:
                    target.rmdir()
                except OSError:
                    pass
        except PermissionError as exc:
            raise InstallError(f"Windows could not remove {target}. Close Clipi and try again. {exc}") from exc
        except OSError as exc:
            raise InstallError(f"Could not remove an installed file: {target}. {exc}") from exc
        removed += 1
        completed_weight += weight
        percent = int((completed_weight / total_weight) * 85)
        _emit(progress_cb, percent, f"Removing {relative.as_posix()}...")

    _emit(progress_cb, 90, "Removing application shortcuts...")
    remove_shortcuts()
    _emit(progress_cb, 95, "Removing Windows installation registration...")
    unregister_uninstall()
    try:
        (install_dir / MANIFEST_NAME).unlink(missing_ok=True)
    except OSError:
        pass
    # Remove only empty folders. Any user-created/unmanaged file keeps its parent folder intact.
    for folder in sorted((p for p in install_dir.rglob("*") if p.is_dir()), key=lambda p: len(p.parts), reverse=True):
        try:
            folder.rmdir()
        except OSError:
            pass
    _emit(progress_cb, 100, "Uninstallation completed successfully.")
    return {"removed_files": removed, "install_dir": str(install_dir), "user_data_preserved": True}
