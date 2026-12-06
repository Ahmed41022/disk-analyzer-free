"""Read-only native metadata capture for explicit file-action plans."""

from dataclasses import dataclass
from pathlib import Path

from dafree import _core
from dafree.api.types import EntryKind


@dataclass(frozen=True)
class PathIdentity:
    """Kind, size/time baseline, device, and full file ID captured without following links."""

    kind: EntryKind
    size: int
    mtime: int | None
    dev: int
    ino: tuple[int, int]


@dataclass(frozen=True)
class PathCapture:
    """Captured directory-root identity and one leaf beneath its pinned handle."""

    root: PathIdentity
    entry: PathIdentity
    path: str
    crossed_mount: bool


def capture_path_nofollow(root: Path, relative: str) -> PathCapture:
    """Read a relative path through native no-follow directory component opens.

    ``root`` must be absolute; ``relative`` contains literal components, without
    dots or parent traversal. An empty relative path inspects the root itself.
    No files are created, removed, or modified.
    """
    result = _core.platform.capture_path_nofollow(str(root), relative)

    def copy(value: _core.RawEntry) -> PathIdentity:
        return PathIdentity(
            EntryKind(value.kind.value),
            value.size,
            value.mtime,
            value.dev,
            (value.ino_lo, value.ino_hi),
        )

    return PathCapture(copy(result.root), copy(result.entry), result.path, result.crossed_mount)
