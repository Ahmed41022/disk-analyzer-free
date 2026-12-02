"""Create MFT test fixtures on a writable, fixed NTFS volume."""

import ctypes
import os
import tempfile
from collections.abc import Callable, Iterator
from ctypes import wintypes
from pathlib import Path

_DRIVE_FIXED = 3


def _candidate_parents(*, shallow: bool) -> Iterator[Path]:
    if not shallow:
        if runner_temp := os.environ.get("RUNNER_TEMP"):
            yield Path(runner_temp)
        yield Path(tempfile.gettempdir())
        if user_data := os.environ.get("LOCALAPPDATA"):
            yield Path(user_data) / "Temp"
        if system_root := os.environ.get("SYSTEMROOT"):
            yield Path(system_root) / "Temp"
    yield from map(Path, os.listdrives())


def _volume_details(path: Path) -> tuple[Path, int, str]:
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetVolumePathNameW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
    kernel.GetVolumePathNameW.restype = wintypes.BOOL
    kernel.GetDriveTypeW.argtypes = [wintypes.LPCWSTR]
    kernel.GetDriveTypeW.restype = wintypes.UINT
    kernel.GetVolumeInformationW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.LPWSTR,
        wintypes.DWORD,
        wintypes.LPDWORD,
        wintypes.LPDWORD,
        wintypes.LPDWORD,
        wintypes.LPWSTR,
        wintypes.DWORD,
    ]
    kernel.GetVolumeInformationW.restype = wintypes.BOOL

    mount = ctypes.create_unicode_buffer(32768)
    if not kernel.GetVolumePathNameW(str(path), mount, len(mount)):
        raise ctypes.WinError(ctypes.get_last_error())
    drive_type = kernel.GetDriveTypeW(mount.value)
    if drive_type != _DRIVE_FIXED:
        return Path(mount.value), drive_type, ""
    filesystem = ctypes.create_unicode_buffer(261)
    if not kernel.GetVolumeInformationW(
        mount.value, None, 0, None, None, None, filesystem, len(filesystem)
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    return Path(mount.value), drive_type, filesystem.value


def _create_on_ntfs[T](create: Callable[[Path], T], *, shallow: bool = False) -> T:
    failures: list[str] = []
    for candidate in dict.fromkeys(_candidate_parents(shallow=shallow)):
        try:
            parent = candidate.resolve(strict=True)
            mount, drive_type, filesystem = _volume_details(parent)
            if drive_type != _DRIVE_FIXED:
                failures.append(f"{parent}: drive type {drive_type} is not fixed")
            elif filesystem.upper() != "NTFS":
                failures.append(f"{parent}: filesystem is {filesystem or 'unknown'}, expected NTFS")
            elif mount != Path(parent.anchor):
                # The native capture helper opens the volume by drive letter.
                failures.append(f"{parent}: mounted volume {mount} has no matching drive root")
            else:
                return create(parent)
        except OSError as error:
            failures.append(f"{candidate}: {error}")
    detail = "; ".join(failures) or "no candidate directories were available"
    raise RuntimeError(f"MFT fixture needs a writable, fixed NTFS volume. Checked {detail}")


def temporary_ntfs_directory(
    prefix: str, *, shallow: bool = False
) -> tempfile.TemporaryDirectory[str]:
    """Create a test-owned context-managed directory on fixed NTFS."""
    return _create_on_ntfs(
        lambda parent: tempfile.TemporaryDirectory(prefix=prefix, dir=parent), shallow=shallow
    )


def make_ntfs_directory(prefix: str) -> Path:
    """Create a test-owned directory that stays available to the artifact upload."""
    return _create_on_ntfs(lambda parent: Path(tempfile.mkdtemp(prefix=prefix, dir=parent)))
