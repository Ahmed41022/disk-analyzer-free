"""Serialize operations on the app's managed schedule files."""

from __future__ import annotations

import os
import stat
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path

_LOCK_POLL = 0.05


def regular_entry(path: Path) -> os.stat_result:
    """Inspect a regular file without following links or Windows reparse points."""
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise ValueError(f"Expected a regular file: {path}")
    return info


def _acquire(fd: int) -> None:
    if sys.platform == "win32":
        import msvcrt  # noqa: PLC0415 -- Windows file locking.

        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    else:
        import fcntl  # noqa: PLC0415 -- POSIX file locking.

        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


@contextmanager
def exclusive_lock(path: Path, *, timeout: float = 0) -> Iterator[None]:
    """Take a bounded lock that the operating system releases on process exit."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with suppress(FileNotFoundError):
        regular_entry(path)
    flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags, 0o600)
    try:
        if not os.path.samestat(regular_entry(path), os.fstat(fd)):
            raise ValueError(f"Schedule lock changed while opening: {path}")
        deadline = time.monotonic() + timeout
        while True:
            try:
                _acquire(fd)
                break
            except (BlockingIOError, PermissionError) as error:
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"Schedule is busy: {path.name}") from error
                time.sleep(_LOCK_POLL)
        yield
    finally:
        os.close(fd)
