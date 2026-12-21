"""Resolve shared application directories for normal and portable sessions."""

from __future__ import annotations

import os
import stat
import sys
import warnings
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

import platformdirs

from dafree.i18n import N_, _


@dataclass(frozen=True)
class AppPaths:
    """Directories used by the CLI and GUI."""

    config: Path
    data: Path
    logs: Path
    snapshots: Path
    portable: bool


_active_paths: ContextVar[AppPaths | None] = ContextVar("app_paths", default=None)
_LAUNCHERS = {"dafree", "dafree.exe", "disk-analyzer-free", "disk-analyzer-free.exe"}
_MISSING_BUNDLE_STORAGE = N_(
    "Portable mode is unavailable in macOS app bundles. "
    "Using normal application folders for this session."
)
_UNUSABLE_PORTABLE_STORAGE = N_(
    "Portable application folders cannot be used safely. "
    "Using normal application folders for this session."
)


def active_paths() -> AppPaths | None:
    """Return the paths bound by the current CLI or GUI session, if present."""
    return _active_paths.get()


@contextmanager
def using_paths(paths: AppPaths) -> Iterator[None]:
    """Keep path selection consistent for the duration of an application invocation."""
    token = _active_paths.set(paths)
    try:
        yield
    finally:
        _active_paths.reset(token)


def _executable() -> Path:
    if not getattr(sys, "frozen", False) and sys.argv:
        launcher = Path(sys.argv[0])
        if launcher.name.casefold() in _LAUNCHERS:
            return launcher.absolute()
    return Path(sys.executable).absolute()


def _ordinary(path: Path, kind: Callable[[int], bool]) -> bool:
    """Check an existing entry without following symlinks or Windows reparse points."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    if not kind(info.st_mode) or (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise OSError(f"Unsafe portable path: {path}")
    return True


def _has_marker(directory: Path) -> bool:
    try:
        return _ordinary(directory / "portable.txt", stat.S_ISREG)
    except OSError:
        return False


def _in_mac_bundle(executable: Path) -> bool:
    return sys.platform == "darwin" and any(
        path.name == "Contents" and path.parent.suffix.casefold() == ".app"
        for path in executable.parents
    )


def _probe_write(directory: Path) -> None:
    # tempfile retries PermissionError on Windows when os.access reports write
    # access despite a denying DACL. One exclusive create gives the real result.
    probe = directory / f".dafree-write-{uuid4().hex}"
    delete_on_close = getattr(os, "O_TEMPORARY", 0)
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | delete_on_close
    fd = os.open(probe, flags, 0o600)
    try:
        if not delete_on_close:
            probe.unlink()
    finally:
        os.close(fd)


def _portable_paths(directory: Path) -> AppPaths:
    if not _ordinary(directory, stat.S_ISDIR):
        raise FileNotFoundError(directory)
    directory = directory.resolve(strict=True)
    data = directory / "data"
    paths = AppPaths(data, data, data / "logs", data / "snapshots", portable=True)
    # A real temporary write observes ACLs and read-only volumes. Check all
    # existing managed directories without creating the portable data tree.
    for folder in (directory, data, paths.logs, paths.snapshots, data / "schedules"):
        if _ordinary(folder, stat.S_ISDIR):
            _probe_write(folder)
    _ordinary(data / "settings.json", stat.S_ISREG)
    return paths


def detect(
    exe: Path | None = None,
    *,
    cli_flag: bool = False,
    env: Mapping[str, str] = os.environ,
    warn: Callable[[str], None] | None = None,
) -> AppPaths:
    """Select directories and emit one warning when a portable request must fall back.

    If supplied, warn receives the message ID for presentation in the caller's locale.
    No application directories are created.
    """
    if exe is None and not cli_flag and env is os.environ and (bound := active_paths()):
        return bound
    executable = _executable() if exe is None else exe.absolute()
    if cli_flag or env.get("DAFREE_PORTABLE") == "1" or _has_marker(executable.parent):
        if _in_mac_bundle(executable):
            message = _MISSING_BUNDLE_STORAGE
        else:
            try:
                return _portable_paths(executable.parent)
            except OSError:
                message = _UNUSABLE_PORTABLE_STORAGE
        if warn is None:
            warnings.warn(_(message), stacklevel=2)
        else:
            warn(message)

    if override := env.get("DAFREE_CONFIG_DIR"):
        config = Path(override).expanduser().absolute()
        data = config / "data"
    else:
        config = Path(platformdirs.user_config_dir("disk-analyzer-free", appauthor=False))
        data = Path(platformdirs.user_data_dir("disk-analyzer-free", appauthor=False))
    return AppPaths(config, data, data / "logs", data / "snapshots", portable=False)
