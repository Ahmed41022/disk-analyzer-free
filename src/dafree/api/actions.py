"""Native metadata capture and removal for confirmed file-action plans."""

import os
from dataclasses import dataclass
from pathlib import Path

from dafree import _core
from dafree.api.types import EntryKind, IssueKind, ScanIssue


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


@dataclass(frozen=True)
class Removal:
    """A copied report from the native no-follow filesystem operation."""

    removed_files: int
    removed_dirs: int
    bytes: int
    failures: tuple[ScanIssue, ...]
    skipped_mounts: tuple[str, ...]
    partial_removals: tuple[str, ...]
    complete: bool
    trash_unavailable: bool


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


def delete_nofollow(  # noqa: PLR0913
    root: str,
    relative: str,
    anchor: PathIdentity,
    entry: PathIdentity,
    *,
    dry_run: bool,
    trash: bool,
) -> Removal:
    """Recheck both retained identities and perform one native action."""

    def native(value: PathIdentity) -> _core.RemoveIdentity:
        return _core.RemoveIdentity(
            _core.EntryKind(value.kind.value), value.dev, *value.ino, value.size, value.mtime
        )

    data_home = os.environ.get("XDG_DATA_HOME", "") if trash else ""
    home = str(Path.home()) if trash else ""
    result = _core.platform.delete_nofollow(
        root,
        relative,
        native(anchor),
        native(entry),
        dry_run,
        trash,
        home,
        data_home if Path(data_home).is_absolute() else "",
    )
    return Removal(
        result.removed_files,
        result.removed_dirs,
        result.bytes,
        tuple(
            ScanIssue(issue.path, IssueKind(issue.kind.value), issue.message)
            for issue in result.failures
        ),
        tuple(result.skipped_mounts),
        tuple(result.partial_removals),
        result.complete,
        result.trash_unavailable,
    )
