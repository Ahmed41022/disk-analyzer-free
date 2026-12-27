import enum
from collections.abc import Callable, Sequence
from typing import Annotated

import numpy
from numpy.typing import NDArray

def version() -> str:
    """Return the installed package version."""

class UnitMode(enum.Enum):
    AUTO = 0

    BYTES = 1

    KILO = 2

    MEGA = 3

    GIGA = 4

    TERA = 5

    PETA = 6

    EXA = 7

class UnitSystem(enum.Enum):
    TRADITIONAL = 0

    IEC = 1

    SI = 2

class UnitStyle:
    def __init__(self, system: UnitSystem, decimal_separator: str) -> None: ...
    @property
    def system(self) -> UnitSystem: ...
    @system.setter
    def system(self, arg: UnitSystem, /) -> None: ...
    @property
    def decimal_separator(self) -> str: ...
    @decimal_separator.setter
    def decimal_separator(self, arg: str, /) -> None: ...

def format_size(bytes: int, mode: UnitMode, style: UnitStyle) -> str:
    """Format a byte count."""

def parse_size(text: str, style: UnitStyle) -> int:
    """Parse a byte count."""

class ScanMode(enum.Enum):
    AUTO = 0

    WALK = 1

    MFT = 2

class OwnerMode(enum.Enum):
    OFF = 0

    LAZY = 1

    EAGER = 2

class HardlinkMode(enum.Enum):
    DEDUP = 0

    COUNT_ALL = 1

class ScanModeUsed(enum.Enum):
    WALK = 0

    MFT = 1

    SFTP = 2

class ScanState(enum.Enum):
    RUNNING = 0

    PAUSED = 1

    FINALIZING = 2

    DONE = 3

    CANCELLED = 4

    FAILED = 5

class IssueKind(enum.Enum):
    ACCESS_DENIED = 0

    NOT_FOUND = 1

    PATH_TOO_LONG = 2

    INVALID_NAME = 3

    IO = 4

    TIMEOUT = 5

    SYMLINK_LOOP = 6

    ORPHANED = 7

    CHANGED = 8

    OTHER = 9

class EntryKind(enum.Enum):
    FILE = 0

    DIR = 1

    SYMLINK = 2

    JUNCTION = 3

    MOUNT_POINT = 4

    OTHER_REPARSE = 5

    OTHER = 6

class NoticeKind(enum.Enum):
    FAST_MODE_UNAVAILABLE = 0

    NETWORK_VOLUME = 1

    ROTATIONAL_DISK = 2

    HARDLINK_DEDUP_DISABLED = 3

class Backend:
    """Opaque filesystem backend; workers never call Python."""

    @property
    def read_dir_calls(self) -> int: ...
    @property
    def owner_resolution_calls(self) -> int: ...

class ExcludeRules:
    """Paths, globs, and attribute exclusions."""

    def __init__(self) -> None: ...
    @property
    def paths(self) -> list[str]: ...
    @paths.setter
    def paths(self, arg: Sequence[str], /) -> None: ...
    @property
    def globs(self) -> list[str]: ...
    @globs.setter
    def globs(self, arg: Sequence[str], /) -> None: ...
    @property
    def hidden(self) -> bool: ...
    @hidden.setter
    def hidden(self, arg: bool, /) -> None: ...
    @property
    def system(self) -> bool: ...
    @system.setter
    def system(self, arg: bool, /) -> None: ...

class ScanOptions:
    """Native scan input copied at start."""

    def __init__(self) -> None: ...
    @property
    def targets(self) -> list[str]: ...
    @targets.setter
    def targets(self, arg: Sequence[str], /) -> None: ...
    @property
    def mode(self) -> ScanMode: ...
    @mode.setter
    def mode(self, arg: ScanMode, /) -> None: ...
    @property
    def threads(self) -> int: ...
    @threads.setter
    def threads(self, arg: int, /) -> None: ...
    @property
    def follow_symlinks(self) -> bool: ...
    @follow_symlinks.setter
    def follow_symlinks(self, arg: bool, /) -> None: ...
    @property
    def cross_filesystems(self) -> bool: ...
    @cross_filesystems.setter
    def cross_filesystems(self, arg: bool, /) -> None: ...
    @property
    def exclude(self) -> ExcludeRules: ...
    @exclude.setter
    def exclude(self, arg: ExcludeRules, /) -> None: ...
    @property
    def owner(self) -> OwnerMode: ...
    @owner.setter
    def owner(self, arg: OwnerMode, /) -> None: ...
    @property
    def hardlinks(self) -> HardlinkMode: ...
    @hardlinks.setter
    def hardlinks(self, arg: HardlinkMode, /) -> None: ...
    @property
    def include_ads(self) -> bool: ...
    @include_ads.setter
    def include_ads(self, arg: bool, /) -> None: ...
    @property
    def show_ntfs_metafiles(self) -> bool: ...
    @show_ntfs_metafiles.setter
    def show_ntfs_metafiles(self, arg: bool, /) -> None: ...
    @property
    def progress_interval_ms(self) -> int: ...
    @progress_interval_ms.setter
    def progress_interval_ms(self, arg: int, /) -> None: ...

class ScanIssue:
    """A recoverable scan issue."""

    @property
    def path(self) -> str: ...
    @property
    def kind(self) -> IssueKind: ...
    @property
    def message(self) -> str: ...

class IssueSummary:
    """Complete counts and the first 1,000 diagnostics."""

    @property
    def counts(self) -> list[int]: ...
    @property
    def first(self) -> list[ScanIssue]: ...
    @property
    def total(self) -> int: ...
    @property
    def overflow(self) -> int: ...

class Notice:
    """Informational volume or policy notice."""

    @property
    def kind(self) -> NoticeKind: ...
    @property
    def detail(self) -> str: ...

class VolumeInfo:
    """Capacity and scan-relevant volume properties."""

    def __init__(self) -> None: ...
    @property
    def mount(self) -> str: ...
    @mount.setter
    def mount(self, arg: str, /) -> None: ...
    @property
    def fs_type(self) -> str: ...
    @fs_type.setter
    def fs_type(self, arg: str, /) -> None: ...
    @property
    def label(self) -> str: ...
    @label.setter
    def label(self, arg: str, /) -> None: ...
    @property
    def serial(self) -> int: ...
    @serial.setter
    def serial(self, arg: int, /) -> None: ...
    @property
    def total(self) -> int: ...
    @total.setter
    def total(self, arg: int, /) -> None: ...
    @property
    def free(self) -> int: ...
    @free.setter
    def free(self, arg: int, /) -> None: ...
    @property
    def cluster_size(self) -> int: ...
    @cluster_size.setter
    def cluster_size(self, arg: int, /) -> None: ...
    @property
    def is_network(self) -> bool: ...
    @is_network.setter
    def is_network(self, arg: bool, /) -> None: ...
    @property
    def is_removable(self) -> bool: ...
    @is_removable.setter
    def is_removable(self, arg: bool, /) -> None: ...
    @property
    def supports_mft(self) -> bool: ...
    @supports_mft.setter
    def supports_mft(self, arg: bool, /) -> None: ...
    @property
    def is_rotational(self) -> bool | None: ...
    @is_rotational.setter
    def is_rotational(self, arg: bool | None, /) -> None: ...

class ScanMeta:
    """Copied scan provenance, options, and diagnostics."""

    @property
    def started_at(self) -> int: ...
    @property
    def finished_at(self) -> int: ...
    @property
    def mode(self) -> ScanModeUsed: ...
    @property
    def options(self) -> ScanOptions: ...
    @property
    def host(self) -> str: ...
    @property
    def os(self) -> str: ...
    @property
    def app_version(self) -> str: ...
    @property
    def volumes(self) -> list[VolumeInfo]: ...
    @property
    def issues(self) -> IssueSummary: ...
    @property
    def cancelled(self) -> bool: ...
    @property
    def foreign_names(self) -> bool: ...

class ScanProgress:
    """A non-blocking scan progress snapshot."""

    @property
    def files(self) -> int: ...
    @property
    def dirs(self) -> int: ...
    @property
    def bytes(self) -> int: ...
    @property
    def alloc(self) -> int: ...
    @property
    def issues(self) -> int: ...
    @property
    def current(self) -> str: ...
    @property
    def elapsed_ms(self) -> int: ...
    @property
    def state(self) -> ScanState: ...
    @property
    def est_total(self) -> int | None: ...
    @property
    def mode(self) -> ScanModeUsed: ...

class DirectoryTiming:
    """Time spent reading one directory on a network volume."""

    @property
    def path(self) -> str: ...
    @property
    def elapsed_us(self) -> int: ...

class ScanSummary:
    """Final scan entry and byte totals."""

    @property
    def files(self) -> int: ...
    @property
    def dirs(self) -> int: ...
    @property
    def bytes(self) -> int: ...
    @property
    def alloc(self) -> int: ...
    @property
    def elapsed_ms(self) -> int: ...
    @property
    def issues(self) -> IssueSummary: ...
    @property
    def cancelled(self) -> bool: ...
    @property
    def slowest_dirs(self) -> list[DirectoryTiming]: ...

class MemoryReport:
    """Reserved tree storage bytes."""

    @property
    def nodes(self) -> int: ...
    @property
    def counts(self) -> int: ...
    @property
    def names(self) -> int: ...
    @property
    def interners(self) -> int: ...

class NodeInfo:
    """Copied node metadata and descendant counts."""

    @property
    def id(self) -> int: ...
    @property
    def parent(self) -> int | None: ...
    @property
    def flags(self) -> int: ...
    @property
    def size(self) -> int: ...
    @property
    def alloc(self) -> int: ...
    @property
    def files(self) -> int: ...
    @property
    def dirs(self) -> int: ...
    @property
    def mtime(self) -> int | None: ...
    @property
    def btime(self) -> int | None: ...
    @property
    def atime(self) -> int | None: ...
    @property
    def owner(self) -> str | None: ...
    @property
    def ext(self) -> str | None: ...

class Tree:
    """A shared tree with coherent reader locking."""

    @property
    def is_snapshot(self) -> bool: ...
    def __len__(self) -> int: ...
    def node(self, id: int) -> NodeInfo:
        """Copy node metadata."""

    def name(self, id: int) -> str:
        """Return a lossless native entry name."""

    def path(self, id: int) -> str:
        """Reconstruct a lossless native path."""

    def children(self, id: int) -> tuple[int, int]:
        """Return the half-open contiguous child range."""

    def parent(self, id: int) -> int | None:
        """Return the parent ID, or None for the synthetic root."""

    def roots(self) -> list[int]:
        """Return scan target node IDs."""

    def find_path(self, path: str) -> int | None:
        """Find a native path within the scan."""

    def record_deleted(self, id: int, path: str) -> bool:
        """Exclude a deleted live node and update its totals."""

    def replace_subtree(
        self, at: int, fresh: Tree, fresh_root: int, restore_ids: list[int] = []
    ) -> tuple[Tree, dict[int, int]]:
        """Rebuild a refreshed directory and remap requested paths."""

    def meta(self) -> ScanMeta:
        """Copy scan provenance and diagnostics."""

    def memory_usage(self) -> MemoryReport:
        """Return reserved tree storage bytes."""

    def resolve_owners(self, ids: Sequence[int]) -> None:
        """Resolve requested identities with the GIL released."""

def validate_regex(pattern: str) -> None:
    """Validate with the evaluator's bounded PCRE2 compiler."""

def validate_glob(pattern: str) -> None:
    """Validate with the evaluator's glob compiler."""

class TimeField(enum.Enum):
    MODIFIED = 0

    CREATED = 1

    ACCESSED = 2

class ExtCategory(enum.Enum):
    IMAGE = 0

    VIDEO = 1

    AUDIO = 2

    ARCHIVE = 3

    DOCUMENT = 4

    CODE = 5

    EXECUTABLE = 6

    DISK_IMAGE = 7

    SYSTEM = 8

    OTHER = 9

class SortKey(enum.Enum):
    NAME = 0

    SIZE = 1

    ALLOC = 2

    PCT_PARENT = 3

    FILES = 4

    DIRS = 5

    MTIME = 6

    OWNER = 7

    EXT = 8

class CmpOp(enum.Enum):
    LT = 0

    LE = 1

    EQ = 2

    GE = 3

    GT = 4

class Cmp64:
    """Unsigned numeric filter comparison."""

    def __init__(self) -> None: ...
    @property
    def op(self) -> CmpOp: ...
    @op.setter
    def op(self, arg: CmpOp, /) -> None: ...
    @property
    def v(self) -> int: ...
    @v.setter
    def v(self, arg: int, /) -> None: ...

class FilterKind(enum.Enum):
    AND = 0

    OR = 1

    NOT = 2

    SIZE = 3

    ALLOC = 4

    EXT = 5

    NAME_GLOB = 6

    PATH_GLOB = 7

    REGEX = 8

    OWNER = 9

    TIME = 10

    TYPE = 11

    FILES = 12

    FLAG = 13

class FilterSpec:
    """Copied native filter expression."""

    def __init__(self) -> None: ...
    @property
    def kind(self) -> FilterKind: ...
    @kind.setter
    def kind(self, arg: FilterKind, /) -> None: ...
    @property
    def children(self) -> list[FilterSpec]: ...
    @children.setter
    def children(self, arg: Sequence[FilterSpec], /) -> None: ...
    @property
    def cmp(self) -> Cmp64: ...
    @cmp.setter
    def cmp(self, arg: Cmp64, /) -> None: ...
    @property
    def time_field(self) -> TimeField: ...
    @time_field.setter
    def time_field(self, arg: TimeField, /) -> None: ...
    @property
    def values(self) -> list[str]: ...
    @values.setter
    def values(self, arg: Sequence[str], /) -> None: ...
    @property
    def regex(self) -> str: ...
    @regex.setter
    def regex(self, arg: str, /) -> None: ...
    @property
    def flag(self) -> int: ...
    @flag.setter
    def flag(self, arg: int, /) -> None: ...
    @property
    def type_dir(self) -> bool: ...
    @type_dir.setter
    def type_dir(self, arg: bool, /) -> None: ...

class ViewOptions:
    """Copied view display options."""

    def __init__(self) -> None: ...
    @property
    def sort(self) -> SortKey: ...
    @sort.setter
    def sort(self, arg: SortKey, /) -> None: ...
    @property
    def descending(self) -> bool: ...
    @descending.setter
    def descending(self, arg: bool, /) -> None: ...
    @property
    def dirs_first(self) -> bool: ...
    @dirs_first.setter
    def dirs_first(self, arg: bool, /) -> None: ...
    @property
    def show_files(self) -> bool: ...
    @show_files.setter
    def show_files(self, arg: bool, /) -> None: ...
    @property
    def filter(self) -> FilterSpec | None: ...
    @filter.setter
    def filter(self, arg: FilterSpec | None, /) -> None: ...
    @property
    def resolve_owner(self) -> bool: ...
    @resolve_owner.setter
    def resolve_owner(self, arg: bool, /) -> None: ...

class TreeView:
    """Paged native visible tree."""

    def __init__(self, tree: Tree, options: ViewOptions) -> None: ...
    @property
    def row_count(self) -> int: ...
    @property
    def options(self) -> ViewOptions: ...
    def rows(
        self, start: int, count: int
    ) -> list[
        tuple[
            int,
            int,
            bool,
            bool,
            str,
            int,
            int,
            float,
            int,
            int,
            int,
            str | None,
            str | None,
            int,
            int,
        ]
    ]:
        """
        Return at most 500 native tuples:
        (id, depth, has_children, expanded, name, size, alloc, pct,
         files, dirs, mtime, owner, ext, flags, ext_cat).
        """

    def expand(self, id: int) -> int: ...
    def expansion_count(self, id: int) -> int: ...
    def collapse_count(self, id: int) -> int: ...
    def expand_children(self, id: int) -> None: ...
    def expanded_nodes(self) -> list[int]: ...
    def set_expanded_nodes(self, nodes: Sequence[int]) -> None: ...
    def collapse(self, id: int) -> int: ...
    def expand_to(self, id: int) -> int: ...
    def set_options(self, options: ViewOptions) -> None: ...
    def index_of(self, id: int) -> int | None: ...

class ScanResult:
    """An immutable tree and final scan summary."""

    @property
    def tree(self) -> Tree: ...
    @property
    def summary(self) -> ScanSummary: ...

class ScanHandle:
    """Asynchronous scan control; native threads never enter Python."""

    def progress(self) -> ScanProgress:
        """Return a progress snapshot."""

    def drain_issues(self, max: int = 1000) -> list[ScanIssue]:
        """Drain live diagnostics."""

    def drain_notices(self) -> list[Notice]:
        """Drain policy notices."""

    def pause(self) -> None:
        """Pause between directory reads."""

    def resume(self) -> None:
        """Resume directory reads."""

    def cancel(self) -> None:
        """Request cancellation."""

    def wait(self, timeout_ms: int) -> bool:
        """Wait with the GIL released."""

    def partial_tree(self) -> Tree:
        """Request a throttled immutable snapshot."""

    def take_result(self) -> ScanResult:
        """Consume the completed result once."""

def start_scan(options: ScanOptions, backend: Backend | None = None) -> ScanHandle:
    """Start an asynchronous scan."""

class testing:
    """Native test fixture namespace."""

    @staticmethod
    def sid_cache_hits() -> int:
        """Count successful lookups served by the Windows SID cache."""

    class TreeBuilder:
        """MockBackend-free synthetic trees."""

        @staticmethod
        def flat(root: str, visible_rows: int) -> Tree:
            """
            Build exactly visible_rows rows entirely in native memory; never read the filesystem.
            """

class RawEntry:
    """Synthetic native entry metadata."""

    def __init__(self) -> None: ...
    @property
    def kind(self) -> EntryKind: ...
    @kind.setter
    def kind(self, arg: EntryKind, /) -> None: ...
    @property
    def mtime(self) -> int | None:
        """Synthetic modification time in Unix seconds."""

    @mtime.setter
    def mtime(self, arg: int | None, /) -> None: ...
    @property
    def btime(self) -> int | None:
        """Synthetic creation time in Unix seconds."""

    @btime.setter
    def btime(self, arg: int | None, /) -> None: ...
    @property
    def atime(self) -> int | None:
        """Synthetic access time in Unix seconds."""

    @atime.setter
    def atime(self, arg: int | None, /) -> None: ...
    @property
    def size(self) -> int: ...
    @size.setter
    def size(self, arg: int, /) -> None: ...
    @property
    def alloc(self) -> int: ...
    @alloc.setter
    def alloc(self, arg: int, /) -> None: ...
    @property
    def dev(self) -> int: ...
    @dev.setter
    def dev(self, arg: int, /) -> None: ...
    @property
    def ino_lo(self) -> int: ...
    @ino_lo.setter
    def ino_lo(self, arg: int, /) -> None: ...
    @property
    def ino_hi(self) -> int: ...
    @ino_hi.setter
    def ino_hi(self, arg: int, /) -> None: ...
    @property
    def nlink(self) -> int: ...
    @nlink.setter
    def nlink(self, arg: int, /) -> None: ...
    @property
    def hidden(self) -> bool: ...
    @hidden.setter
    def hidden(self, arg: bool, /) -> None: ...
    @property
    def system(self) -> bool: ...
    @system.setter
    def system(self, arg: bool, /) -> None: ...
    @property
    def sparse(self) -> bool: ...
    @sparse.setter
    def sparse(self, arg: bool, /) -> None: ...
    @property
    def compressed(self) -> bool: ...
    @compressed.setter
    def compressed(self, arg: bool, /) -> None: ...
    @property
    def cloud(self) -> bool: ...
    @cloud.setter
    def cloud(self, arg: bool, /) -> None: ...
    @property
    def access_denied(self) -> bool: ...
    @access_denied.setter
    def access_denied(self, arg: bool, /) -> None: ...
    @property
    def owner_uid(self) -> int | None: ...
    @owner_uid.setter
    def owner_uid(self, arg: int | None, /) -> None: ...

class MockEntry:
    """A path and its synthetic metadata."""

    def __init__(self) -> None: ...
    @property
    def path(self) -> str: ...
    @path.setter
    def path(self, arg: str, /) -> None: ...
    @property
    def entry(self) -> RawEntry: ...
    @entry.setter
    def entry(self, arg: RawEntry, /) -> None: ...

class MockSpec:
    """Deterministic native-only test backend inputs."""

    def __init__(self) -> None: ...
    @property
    def entries(self) -> list[MockEntry]: ...
    @entries.setter
    def entries(self, arg: Sequence[MockEntry], /) -> None: ...
    @property
    def volume(self) -> VolumeInfo | None: ...
    @volume.setter
    def volume(self, arg: VolumeInfo | None, /) -> None: ...
    @property
    def vanish_after_listing(self) -> list[str]: ...
    @vanish_after_listing.setter
    def vanish_after_listing(self, arg: Sequence[str], /) -> None: ...
    @property
    def delay_ms(self) -> int: ...
    @delay_ms.setter
    def delay_ms(self, arg: int, /) -> None: ...
    @property
    def errors(self) -> dict[str, IssueKind]: ...
    @errors.setter
    def errors(self, arg: dict[str, IssueKind], /) -> None: ...
    @property
    def symlink_targets(self) -> dict[str, str]: ...
    @symlink_targets.setter
    def symlink_targets(self, arg: dict[str, str], /) -> None: ...
    @property
    def owner_names(self) -> dict[int, str]: ...
    @owner_names.setter
    def owner_names(self, arg: dict[int, str], /) -> None: ...

def make_mock_backend(spec: MockSpec) -> Backend:
    """Build an immutable native test backend."""

class PathCapture:
    """Anchored read-only path metadata."""

    @property
    def root(self) -> RawEntry: ...
    @property
    def entry(self) -> RawEntry: ...
    @property
    def path(self) -> str: ...
    @property
    def crossed_mount(self) -> bool: ...

class RemoveIdentity:
    """Identity from an action plan."""

    def __init__(
        self, kind: EntryKind, dev: int, ino_lo: int, ino_hi: int, size: int, mtime: int | None
    ) -> None: ...

class RemoveReport:
    """Outcome of an anchored removal."""

    @property
    def removed_files(self) -> int: ...
    @property
    def removed_dirs(self) -> int: ...
    @property
    def bytes(self) -> int: ...
    @property
    def failures(self) -> list[ScanIssue]: ...
    @property
    def skipped_mounts(self) -> list[str]: ...
    @property
    def partial_removals(self) -> list[str]: ...
    @property
    def complete(self) -> bool: ...
    @property
    def trash_unavailable(self) -> bool: ...

class MoveReport(RemoveReport):
    """Outcome of an anchored move."""

    @property
    def conflict(self) -> bool: ...
    @property
    def destination_written(self) -> bool: ...

class platform:
    """Native platform services."""

    @staticmethod
    def capture_path_nofollow(root: str, relative: str) -> PathCapture:
        """Read root and relative leaf metadata without following any path links."""

    @staticmethod
    def delete_nofollow(
        root: str,
        relative: str,
        anchor: RemoveIdentity,
        entry: RemoveIdentity,
        dry_run: bool,
        trash: bool,
        home: str,
        data_home: str,
    ) -> RemoveReport:
        """Revalidate a planned path and act without following links."""

    @staticmethod
    def move_nofollow(
        root: str,
        relative: str,
        anchor: RemoveIdentity,
        entry: RemoveIdentity,
        target: str,
        target_identity: RemoveIdentity,
        dry_run: bool,
        overwrite: bool,
        verify: bool,
    ) -> MoveReport:
        """Move a confirmed entry through no-follow filesystem handles."""

    @staticmethod
    def volumes() -> list[VolumeInfo]:
        """List mounted volumes using the native platform implementation."""

    @staticmethod
    def is_elevated() -> bool:
        """Return whether the current process is elevated."""

    @staticmethod
    def peak_rss() -> int | None:
        """
        Return the process peak working set in bytes, or None when unavailable.
        """

    @staticmethod
    def relaunch_elevated(args: Sequence[str], executable: str | None = None) -> None:
        """
        Relaunch the current or given executable with elevation and explicit arguments.
        """

    @staticmethod
    def owner_of(path: str) -> str | None:
        """Return the file owner's account name when available."""

    @staticmethod
    def show_properties(path: str) -> bool:
        """Open a native Windows property sheet when available."""

class SnapshotHeader:
    """Validated snapshot header without decompressed tree storage."""

    @property
    def format_version(self) -> int: ...
    @property
    def app_version(self) -> str: ...
    @property
    def created_at(self) -> int: ...
    @property
    def host(self) -> str: ...
    @property
    def os(self) -> str: ...
    @property
    def root_paths(self) -> list[str]: ...
    @property
    def node_count(self) -> int: ...
    @property
    def name_encoding(self) -> str: ...
    @property
    def meta(self) -> ScanMeta: ...

def save_snapshot(tree: Tree, path: str, *, overwrite: bool = True) -> None:
    """Atomically save a coherent native tree snapshot."""

def load_snapshot(path: str) -> Tree:
    """Load a validated snapshot-backed native tree."""

def read_snapshot_header(path: str) -> SnapshotHeader:
    """Validate a snapshot checksum and inspect its header."""

def write_json(
    tree: Tree,
    scopes: Sequence[int],
    write: Callable[[bytes], int],
    depth: int | None,
    include_files: bool,
    ndjson: bool,
    include_owner: bool,
    pretty: bool,
) -> None:
    """Write JSON as bounded UTF-8 chunks to a binary write callback."""

def write_csv(
    tree: Tree,
    scopes: Sequence[int],
    write: Callable[[bytes], int],
    depth: int | None,
    include_files: bool,
    excel: bool,
    include_owner: bool,
    delimiter: str,
) -> None:
    """Write CSV as bounded UTF-8 chunks to a binary write callback."""

class CancelToken:
    """Cooperative native analysis cancellation."""

    def __init__(self) -> None: ...
    def cancel(self) -> None: ...
    @property
    def cancelled(self) -> bool: ...

class FindResult:
    """Ranked matching IDs and the exact total."""

    @property
    def matches(self) -> list[int]: ...
    @property
    def total(self) -> int: ...
    @property
    def truncated(self) -> bool: ...

class EmptyOptions:
    """Choose empty folders and zero-byte files."""

    def __init__(self) -> None: ...
    @property
    def dirs(self) -> bool: ...
    @dirs.setter
    def dirs(self, arg: bool, /) -> None: ...
    @property
    def zero_files(self) -> bool: ...
    @zero_files.setter
    def zero_files(self, arg: bool, /) -> None: ...
    @property
    def all_levels(self) -> bool: ...
    @all_levels.setter
    def all_levels(self, arg: bool, /) -> None: ...
    @property
    def ignore_names(self) -> list[str]: ...
    @ignore_names.setter
    def ignore_names(self, arg: Sequence[str], /) -> None: ...

class EmptyResult:
    """Matching directory and zero-byte file IDs."""

    @property
    def dirs(self) -> list[int]: ...
    @property
    def zero_files(self) -> list[int]: ...

def find_empty(tree: Tree, scope: int, options: EmptyOptions) -> EmptyResult:
    """Find empty folders and zero-byte files."""

def find(
    tree: Tree, scope: int, spec: FilterSpec, limit: int | None, cancel: CancelToken
) -> FindResult:
    """Match a tree scope and return IDs ranked by descending size."""

class TopKind(enum.Enum):
    FILES = 0

    DIRS = 1

class ExtStat:
    @property
    def ext(self) -> str: ...
    @property
    def files(self) -> int: ...
    @property
    def size(self) -> int: ...
    @property
    def alloc(self) -> int: ...
    @property
    def category(self) -> ExtCategory: ...

class AgeBucket:
    def __init__(self, label: str, max_age_secs: int | None) -> None: ...
    @property
    def label(self) -> str: ...
    @property
    def max_age_secs(self) -> int | None: ...

class AgeStat:
    @property
    def bucket(self) -> int: ...
    @property
    def files(self) -> int: ...
    @property
    def size(self) -> int: ...
    @property
    def alloc(self) -> int: ...

class ChildChartField(enum.Enum):
    SIZE = 0

    ALLOC = 1

    FILES = 2

class ChildChartRow:
    @property
    def node(self) -> int: ...
    @property
    def value(self) -> int: ...
    @property
    def other(self) -> bool: ...

def top_n(
    tree: Tree, scope: int, kind: TopKind, n: int, by: SortKey, leaf_only: bool = False
) -> list[int]:
    """Rank file or directory IDs within the selected scope."""

def child_chart_data(
    tree: Tree, scope: int, field: ChildChartField, top: int
) -> list[ChildChartRow]:
    """Rank direct children and aggregate the remaining chart values."""

def ext_breakdown(tree: Tree, scope: int) -> list[ExtStat]:
    """Group file counts and bytes by extension."""

def age_histogram(
    tree: Tree, scope: int, field: TimeField, buckets: Sequence[AgeBucket], now: int
) -> list[AgeStat]:
    """Partition file counts and bytes by age."""

class TreemapOptions:
    """Treemap layout limits and spacing."""

    def __init__(self) -> None: ...
    @property
    def max_depth(self) -> int: ...
    @max_depth.setter
    def max_depth(self, arg: int, /) -> None: ...
    @property
    def min_px(self) -> float: ...
    @min_px.setter
    def min_px(self, arg: float, /) -> None: ...
    @property
    def padding(self) -> float: ...
    @padding.setter
    def padding(self, arg: float, /) -> None: ...
    @property
    def header_px(self) -> float: ...
    @header_px.setter
    def header_px(self, arg: float, /) -> None: ...
    @property
    def max_rects(self) -> int: ...
    @max_rects.setter
    def max_rects(self, arg: int, /) -> None: ...

class Palette:
    """RGBA colors packed as 0xRRGGBBAA."""

    def __init__(self) -> None: ...
    @property
    def by_class(self) -> list[int]: ...
    @by_class.setter
    def by_class(self, arg: Sequence[int], /) -> None: ...
    @property
    def dir_by_depth(self) -> list[int]: ...
    @dir_by_depth.setter
    def dir_by_depth(self, arg: Sequence[int], /) -> None: ...
    @property
    def background(self) -> int: ...
    @background.setter
    def background(self, arg: int, /) -> None: ...
    @property
    def border(self) -> int: ...
    @border.setter
    def border(self, arg: int, /) -> None: ...

class TmFlags(enum.Enum):
    OTHER = 1

    DIRECTORY = 2

class TreemapLayout:
    """Immutable native treemap layout."""

    @property
    def raw_rects(self) -> Annotated[NDArray[numpy.uint8], dict(writable=False)]:
        """Read-only zero-copy native rectangle bytes, owned by this layout."""

    def rect_rows(
        self, limit: int
    ) -> list[tuple[float, float, float, float, int, int, int, int, int]]: ...
    def largest_rect_rows(
        self, limit: int
    ) -> list[tuple[float, float, float, float, int, int, int, int, int]]: ...
    def rect_for_node(
        self, node: int
    ) -> tuple[float, float, float, float, int, int, int, int, int] | None: ...
    @property
    def width(self) -> float: ...
    @property
    def height(self) -> float: ...
    def hit_test(self, x: float, y: float) -> int | None: ...
    def small_items(self, index: int) -> int: ...

def treemap_layout(
    tree: Tree, root: int, width: float, height: float, options: TreemapOptions = ...
) -> TreemapLayout:
    """Compute a native squarified treemap layout."""

def treemap_render(layout: TreemapLayout, palette: Palette, cushion: bool = True) -> bytes:
    """Render the layout to an RGBA8888 bytes buffer."""

class HashAlgo(enum.Enum):
    BLAKE3 = 0

    XXH3_128 = 1

    SHA256 = 2

class DupStage(enum.Enum):
    COLLECT = 0

    SAMPLE = 1

    HASH = 2

    VERIFY = 3

    DONE = 4

class DupOptions:
    def __init__(self) -> None: ...
    @property
    def min_size(self) -> int: ...
    @min_size.setter
    def min_size(self, arg: int, /) -> None: ...
    @property
    def max_size(self) -> int | None: ...
    @max_size.setter
    def max_size(self, arg: int | None, /) -> None: ...
    @property
    def algo(self) -> HashAlgo: ...
    @algo.setter
    def algo(self, arg: HashAlgo, /) -> None: ...
    @property
    def partial_bytes(self) -> int: ...
    @partial_bytes.setter
    def partial_bytes(self, arg: int, /) -> None: ...
    @property
    def include_hidden(self) -> bool: ...
    @include_hidden.setter
    def include_hidden(self, arg: bool, /) -> None: ...
    @property
    def same_volume_only(self) -> bool: ...
    @same_volume_only.setter
    def same_volume_only(self, arg: bool, /) -> None: ...
    @property
    def verify_bytes(self) -> bool: ...
    @verify_bytes.setter
    def verify_bytes(self, arg: bool, /) -> None: ...
    @property
    def io_threads(self) -> int: ...
    @io_threads.setter
    def io_threads(self, arg: int, /) -> None: ...
    @property
    def filter(self) -> FilterSpec | None: ...
    @filter.setter
    def filter(self, arg: FilterSpec | None, /) -> None: ...
    @property
    def candidates(self) -> list[int] | None: ...
    @candidates.setter
    def candidates(self, arg: Sequence[int] | None, /) -> None: ...

class DupProgress:
    @property
    def stage(self) -> DupStage: ...
    @property
    def processed(self) -> int: ...
    @property
    def total(self) -> int: ...
    @property
    def files_hashed(self) -> int: ...
    @property
    def bytes_read(self) -> int: ...

class DupGroup:
    @property
    def size(self) -> int: ...
    @property
    def hash(self) -> bytes: ...
    @property
    def files(self) -> list[int]: ...

class DupReport:
    @property
    def groups(self) -> list[DupGroup]: ...
    @property
    def hardlink_groups(self) -> list[list[int]]: ...
    @property
    def wasted_bytes(self) -> int: ...
    @property
    def files_hashed(self) -> int: ...
    @property
    def bytes_read(self) -> int: ...
    @property
    def skipped(self) -> list[tuple[int, IssueKind]]: ...
    @property
    def cancelled(self) -> bool: ...

class DupJob:
    def progress(self) -> DupProgress:
        """Return a progress snapshot."""

    def wait(self, timeout_ms: int) -> bool:
        """Wait for completion with the GIL released."""

    def take_result(self) -> DupReport:
        """Consume a finished report once."""

    def cancel(self) -> None:
        """Request cancellation."""

def start_find_duplicates(tree: Tree, scope: int, options: DupOptions) -> DupJob:
    """Launch a native content search."""

def hash_file(path: str, algorithm: HashAlgo) -> bytes:
    """Hash all bytes of a regular file."""

class DiffStatus(enum.Enum):
    ADDED = 0

    REMOVED = 1

    GROWN = 2

    SHRUNK = 3

    UNCHANGED = 4

class DiffSortKey(enum.Enum):
    NAME = 0

    OLD_SIZE = 1

    NEW_SIZE = 2

    DELTA = 3

    DELTA_PERCENT = 4

    STATUS = 5

class DiffRow:
    """Copied comparison row."""

    @property
    def id(self) -> int: ...
    @property
    def depth(self) -> int: ...
    @property
    def has_children(self) -> bool: ...
    @property
    def expanded(self) -> bool: ...
    @property
    def name(self) -> str: ...
    @property
    def old_size(self) -> int: ...
    @property
    def new_size(self) -> int: ...
    @property
    def delta(self) -> int: ...
    @property
    def delta_percent(self) -> float | None: ...
    @property
    def status(self) -> DiffStatus: ...

class DiffTree:
    """Immutable comparison of recorded paths."""

    def children(self, id: int) -> tuple[int, int]: ...
    def row(self, id: int) -> DiffRow: ...

class DiffView:
    """Paged hierarchy of comparison rows."""

    def __init__(self, tree: DiffTree) -> None: ...
    def row_count(self) -> int: ...
    def rows(self, start: int, count: int) -> list[DiffRow]: ...
    def expand(self, id: int) -> int: ...
    def collapse(self, id: int) -> int: ...
    def set_sort(self, key: DiffSortKey, descending: bool = False) -> None: ...
    def set_status_filter(self, status: DiffStatus | None) -> None: ...

def compare_trees(old: Tree, now: Tree, prune_unchanged: bool, min_abs_delta: int) -> DiffTree:
    """Compare two trees without reading current file contents."""
