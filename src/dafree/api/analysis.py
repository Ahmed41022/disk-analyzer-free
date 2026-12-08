"""Native accounting reports over a completed scan tree."""

import os
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum, IntEnum, StrEnum
from time import time

from dafree import _core
from dafree.api.tree import Tree
from dafree.api.types import ExtCategory, IssueKind, TimeField, _absolute
from dafree.api.view import FilterSpec, SortKey, _native_filter
from dafree.i18n import N_, _

_DAY = 86_400


class CancelToken:
    """Cancel a native analysis request from another thread."""

    def __init__(self) -> None:
        self._native = _core.CancelToken()

    def cancel(self) -> None:
        """Signal cancellation without waiting for the worker."""
        self._native.cancel()

    @property
    def cancelled(self) -> bool:
        """Return whether cancellation was requested."""
        return self._native.cancelled


@dataclass(frozen=True)
class FindResult:
    """Ranked matching node IDs, full match count and whether results were limited."""

    matches: tuple[int, ...]
    total: int
    truncated: bool


@dataclass(frozen=True)
class EmptyOptions:
    """Choose report kinds and literal filenames excluded from both reports."""

    dirs: bool = True
    zero_files: bool = True
    all_levels: bool = False
    ignore_names: tuple[str, ...] = (".DS_Store", "Thumbs.db", "desktop.ini")


@dataclass(frozen=True)
class EmptyResult:
    """Node IDs for verified empty directories and ordinary zero-byte files."""

    dirs: tuple[int, ...]
    zero_files: tuple[int, ...]


_EMPTY_OPTIONS = EmptyOptions()


def find(
    tree: Tree,
    scope: int,
    spec: FilterSpec,
    limit: int | None = None,
    cancel: CancelToken | None = None,
) -> FindResult:
    """Match a scope in native workers, returning largest logical sizes first.

    Include the real scope itself and skip excluded subtrees. A zero limit
    counts matches without collecting IDs. Cancellation raises Cancelled.
    """
    node = tree._id(scope)
    if limit is not None and limit < 0:
        raise ValueError("limit must be non-negative")
    token = cancel if cancel is not None else CancelToken()
    result = _core.find(
        tree._native,
        node,
        _native_filter(spec),
        min(limit, len(tree)) if limit is not None else None,
        token._native,
    )
    return FindResult(tuple(result.matches), result.total, result.truncated)


def find_empty(tree: Tree, scope: int = 0, options: EmptyOptions = _EMPTY_OPTIONS) -> EmptyResult:
    """Report verified empty entries from scan metadata, in node-ID order."""
    native = _core.EmptyOptions()
    native.dirs = options.dirs
    native.zero_files = options.zero_files
    native.all_levels = options.all_levels
    native.ignore_names = list(options.ignore_names)
    result = _core.find_empty(tree._native, tree._id(scope), native)
    return EmptyResult(tuple(result.dirs), tuple(result.zero_files))


class TopKind(IntEnum):
    """Select files or directories for a largest-items report."""

    FILES = 0
    DIRS = 1


class ChartKind(Enum):
    """Select a direct-child, extension, or file-category chart report."""

    CHILDREN_BY_SIZE = "children_by_size"
    CHILDREN_BY_ALLOC = "children_by_alloc"
    CHILDREN_BY_FILES = "children_by_files"
    EXT_BY_SIZE = "ext_by_size"
    EXT_BY_COUNT = "ext_by_count"
    CATEGORY_BY_SIZE = "category_by_size"


@dataclass(frozen=True)
class ChartSlice:
    """One immutable chart value; ``node`` identifies selectable child slices."""

    label: str
    value: int
    node: int | None = None
    is_other: bool = False


@dataclass(frozen=True)
class ExtStat:
    """File counts and byte totals for one normalized extension."""

    ext: str
    files: int
    size: int
    alloc: int
    category: ExtCategory


@dataclass(frozen=True)
class AgeBucket:
    """A labeled interval with an exclusive upper limit in seconds."""

    label: str
    max_age_secs: int | None


@dataclass(frozen=True)
class AgeStat:
    """A labeled count and byte total for one age interval."""

    bucket: int
    label: str
    files: int
    size: int
    alloc: int


_CATEGORY_LABELS = {
    ExtCategory.IMAGE: N_("Images"),
    ExtCategory.VIDEO: N_("Videos"),
    ExtCategory.AUDIO: N_("Audio"),
    ExtCategory.ARCHIVE: N_("Archives"),
    ExtCategory.DOCUMENT: N_("Documents"),
    ExtCategory.CODE: N_("Code"),
    ExtCategory.EXECUTABLE: N_("Executables"),
    ExtCategory.DISK_IMAGE: N_("Disk images"),
    ExtCategory.SYSTEM: N_("System files"),
    ExtCategory.OTHER: N_("Other file types"),
}


def chart_data(tree: Tree, scope: int, kind: ChartKind, top: int = 15) -> list[ChartSlice]:
    """Return nonzero chart slices, with at most ``top`` ranked rows plus Other.

    Child charts include only direct children. Byte remainders use the native core's
    saturated unsigned-64-bit accounting for byte totals and merged remainder slices.
    ``top=0`` combines every positive value into an Other slice.
    """
    if top < 0:
        raise ValueError("top must be non-negative")
    node_id = tree._id(scope)
    if not isinstance(kind, ChartKind):
        raise TypeError("kind must be a ChartKind")

    fields = {
        ChartKind.CHILDREN_BY_SIZE: _core.ChildChartField.SIZE,
        ChartKind.CHILDREN_BY_ALLOC: _core.ChildChartField.ALLOC,
        ChartKind.CHILDREN_BY_FILES: _core.ChildChartField.FILES,
    }
    if kind in fields:
        rows = _core.child_chart_data(tree._native, node_id, fields[kind], top)
        slices = []
        for child in rows:
            if child.other:
                slices.append(ChartSlice(_("Other"), child.value, None, True))
            else:
                slices.append(ChartSlice(tree.name(child.node), child.value, child.node))
        return slices

    report = ext_breakdown(tree, node_id)
    if kind in (ChartKind.EXT_BY_SIZE, ChartKind.EXT_BY_COUNT):
        value_key = "size" if kind is ChartKind.EXT_BY_SIZE else "files"
        ranked_rows = sorted(
            ((row.ext, getattr(row, value_key)) for row in report),
            key=lambda item: (-item[1], item[0]),
        )
        ranked = [(f".{ext}" if ext else _("No extension"), value) for ext, value in ranked_rows]
    else:
        totals: dict[ExtCategory, int] = {}
        for row in report:
            totals[row.category] = min((1 << 64) - 1, totals.get(row.category, 0) + row.size)
        ranked_categories = sorted(
            (
                (_(_CATEGORY_LABELS[category]), value, category.value)
                for category, value in totals.items()
            ),
            key=lambda item: (-item[1], item[2]),
        )
        ranked = [(label, value) for label, value, _category_id in ranked_categories]
    ranked = [(label, value) for label, value in ranked if value > 0]
    selected = ranked[:top]
    slices = [ChartSlice(label, value) for label, value in selected]
    remainder = min((1 << 64) - 1, sum(value for _, value in ranked[top:]))
    if remainder:
        slices.append(ChartSlice(_("Other"), remainder, None, True))
    return slices


def default_age_buckets() -> tuple[AgeBucket, ...]:
    """Return localized default intervals, using 365 days for a year."""
    return (
        AgeBucket(_("<30d"), 30 * _DAY),
        AgeBucket(_("30–90d"), 90 * _DAY),  # noqa: RUF001 -- Deliberate range punctuation.
        AgeBucket(_("90–180d"), 180 * _DAY),  # noqa: RUF001 -- Deliberate range punctuation.
        AgeBucket(_("180d–1y"), 365 * _DAY),  # noqa: RUF001 -- Deliberate range punctuation.
        AgeBucket(_("1–2y"), 730 * _DAY),  # noqa: RUF001 -- Deliberate range punctuation.
        AgeBucket(_("2–5y"), 1825 * _DAY),  # noqa: RUF001 -- Deliberate range punctuation.
        AgeBucket(_(">5y"), None),
    )


def top_n(  # noqa: PLR0913 -- Mirror the independent native ranking options.
    tree: Tree,
    scope: int = 0,
    kind: TopKind = TopKind.FILES,
    n: int = 20,
    by: SortKey = SortKey.SIZE,
    *,
    leaf_only: bool = False,
) -> list[int]:
    """Return ranked node IDs below scope zero (all roots) or a selected node."""
    if n < 0:
        raise ValueError("top count must be non-negative")
    return _core.top_n(
        tree._native,
        tree._id(scope),
        _core.TopKind(kind.value),
        n,
        _core.SortKey(by.value),
        leaf_only,
    )


def ext_breakdown(tree: Tree, scope: int = 0) -> list[ExtStat]:
    """Return file totals by extension, ordered by descending logical size."""
    rows = _core.ext_breakdown(tree._native, tree._id(scope))
    return [
        ExtStat(row.ext, row.files, row.size, row.alloc, ExtCategory(row.category.value))
        for row in rows
    ]


def age_histogram(
    tree: Tree,
    scope: int = 0,
    field: TimeField = TimeField.MODIFIED,
    buckets: Sequence[AgeBucket] | None = None,
    now: int | None = None,
) -> list[AgeStat]:
    """Return age buckets and an extra localized row if timestamps are missing."""
    selected = default_age_buckets() if buckets is None else buckets
    clock = int(time()) if now is None else now
    if not 0 <= clock <= (1 << 32) - 1:
        raise ValueError("now must fit in an unsigned 32-bit timestamp")
    native = [_core.AgeBucket(item.label, item.max_age_secs) for item in selected]
    rows = _core.age_histogram(
        tree._native, tree._id(scope), _core.TimeField(field.value), native, clock
    )
    labels = [item.label for item in selected]
    labels.append(_("Unknown"))
    return [AgeStat(row.bucket, labels[row.bucket], row.files, row.size, row.alloc) for row in rows]


class HashAlgo(StrEnum):
    """Choose a full and partial file digest algorithm."""

    BLAKE3 = "blake3"
    XXH3_128 = "xxh3"
    SHA256 = "sha256"


class DupStage(StrEnum):
    """Current phase of a native content search."""

    COLLECT = "collect"
    SAMPLE = "sample"
    HASH = "hash"
    VERIFY = "verify"
    DONE = "done"


@dataclass(frozen=True)
class DupOptions:
    """Select files, hash settings, and optional byte-for-byte verification."""

    min_size: int = 1 << 20
    max_size: int | None = None
    algo: HashAlgo = HashAlgo.BLAKE3
    partial_bytes: int = 16 * 1024
    include_hidden: bool = False
    same_volume_only: bool = False
    verify_bytes: bool = False
    io_threads: int = 0
    filter: FilterSpec | None = None
    candidates: tuple[int, ...] | None = None


@dataclass(frozen=True)
class DupProgress:
    """Progress for the current phase and cumulative file and byte counts."""

    stage: DupStage
    processed: int
    total: int
    files_hashed: int
    bytes_read: int


@dataclass(frozen=True)
class DupGroup:
    """A group of distinct files with matching content digests."""

    size: int
    hash: bytes
    files: tuple[int, ...]


@dataclass(frozen=True)
class DupReport:
    """Content groups, hard-link aliases, and the work needed to find them."""

    groups: tuple[DupGroup, ...]
    hardlink_groups: tuple[tuple[int, ...], ...]
    wasted_bytes: int
    files_hashed: int
    bytes_read: int
    skipped: tuple[tuple[int, IssueKind], ...]
    cancelled: bool


class DupJob:
    """Control a duplicate search running in native workers."""

    def __init__(self, native: _core.DupJob) -> None:
        self._native = native

    def progress(self) -> DupProgress:
        """Return a non-blocking progress snapshot."""
        value = self._native.progress()
        return DupProgress(
            DupStage(value.stage.name.lower()),
            value.processed,
            value.total,
            value.files_hashed,
            value.bytes_read,
        )

    def wait(self, timeout_ms: int) -> bool:
        """Wait up to the timeout and report whether the search is finished."""
        return self._native.wait(timeout_ms)

    def take_result(self) -> DupReport:
        """Wait for and consume the final report once."""
        value = self._native.take_result()
        return DupReport(
            tuple(DupGroup(group.size, group.hash, tuple(group.files)) for group in value.groups),
            tuple(tuple(group) for group in value.hardlink_groups),
            value.wasted_bytes,
            value.files_hashed,
            value.bytes_read,
            tuple((node, IssueKind(kind.value)) for node, kind in value.skipped),
            value.cancelled,
        )

    def cancel(self) -> None:
        """Signal cancellation without waiting for workers."""
        self._native.cancel()


_DUP_OPTIONS = DupOptions()


def start_find_duplicates(tree: Tree, scope: int = 0, options: DupOptions = _DUP_OPTIONS) -> DupJob:
    """Search scanned paths for identical files using read-only native I/O."""
    native = _core.DupOptions()
    native.min_size = options.min_size
    native.max_size = options.max_size
    native.algo = _core.HashAlgo[options.algo.name]
    native.partial_bytes = options.partial_bytes
    native.include_hidden = options.include_hidden
    native.same_volume_only = options.same_volume_only
    native.verify_bytes = options.verify_bytes
    native.io_threads = options.io_threads
    native.filter = _native_filter(options.filter) if options.filter is not None else None
    if options.candidates is not None:
        native.candidates = [tree._id(node) for node in options.candidates]
    return DupJob(_core.start_find_duplicates(tree._native, tree._id(scope), native))


def hash_file(path: str | os.PathLike[str], algo: HashAlgo = HashAlgo.BLAKE3) -> bytes:
    """Hash a regular file and fail if its metadata changes during reading."""
    return _core.hash_file(_absolute(path), _core.HashAlgo[algo.name])
