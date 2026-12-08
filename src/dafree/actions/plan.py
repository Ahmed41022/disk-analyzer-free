"""Build immutable action previews and authorize each once within ten minutes."""

from __future__ import annotations

import hmac
import itertools
import os
import secrets
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from threading import Lock
from typing import Protocol

from dafree.actions.protect import BlockReason, ProtectedPaths
from dafree.api.actions import PathCapture, PathIdentity, capture_path_nofollow
from dafree.api.errors import ScanError
from dafree.api.types import EntryKind, IssueKind, NodeFlags, NodeInfo, ScanMeta, ScanModeUsed

_TOKEN_BYTES = 8
_EXPIRY_SECONDS = 600
_MAX_NODE_TIME = (1 << 32) - 1
_UNSAFE_FLAGS = NodeFlags.ERROR | NodeFlags.ACCESS_DENIED | NodeFlags.PARTIAL | NodeFlags.EXCLUDED
_LINK_FLAGS = NodeFlags.SYMLINK | NodeFlags.REPARSE


class ActionTree(Protocol):
    """The read-only subset of a scan tree needed to prepare an action."""

    @property
    def is_snapshot(self) -> bool:
        """Whether the native tree originated from a saved snapshot."""
        ...

    def path(self, node_id: int) -> str:
        """Return the exact scan path for a node."""
        ...

    def roots(self) -> list[int]:
        """Return the direct scan targets."""
        ...

    def node(self, node_id: int) -> NodeInfo:
        """Copy the node's metadata reported by the scanner."""
        ...

    def meta(self) -> ScanMeta:
        """Return scan provenance and original volume metadata."""
        ...


class DeleteMode(Enum):
    """Send to trash by default. Permanent removal is an explicit mode."""

    TRASH = "trash"
    PERMANENT = "permanent"


@dataclass(frozen=True, kw_only=True)
class PlanAnchor:
    """A native directory identity and the literal path relative to it."""

    path: str
    relative: str
    identity: PathIdentity


@dataclass(frozen=True)
class PlanItem:
    """A selected node and the no-follow identity the next action must recheck."""

    node: int
    path: str
    kind: EntryKind
    size: int
    dev: int
    ino: tuple[int, int]
    mtime: int | None
    anchor: PlanAnchor


@dataclass(frozen=True, kw_only=True)
class _Plan:
    id: int
    items: tuple[PlanItem, ...]
    blocked: tuple[tuple[str, BlockReason], ...]
    total_size: int
    total_files: int
    confirm_token: str
    created_at: float


@dataclass(frozen=True, kw_only=True)
class DeletePlan(_Plan):
    """Read-only preview of eligible and blocked deletions in one explicit mode."""

    mode: DeleteMode
    _tree: ActionTree = field(repr=False, compare=False)


@dataclass(frozen=True, kw_only=True)
class MovePlan(_Plan):
    """Read-only preview of moving eligible entries into a checked directory."""

    dest: Path
    destination_identity: PathIdentity | None
    _tree: ActionTree = field(repr=False, compare=False)


class PlanRegistry:
    """Bind registered plan objects to expiring, single-use confirmation tokens."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = Lock()
        self._ids = itertools.count(1)
        self._plans: dict[int, _Plan] = {}

    def _expire(self, now: float) -> None:
        for key, plan in tuple(self._plans.items()):
            if now - plan.created_at >= _EXPIRY_SECONDS:
                del self._plans[key]

    def register[P: (DeletePlan, MovePlan)](self, factory: Callable[[int, str, float], P]) -> P:
        """Create a plan with a process-local ID, random token and monotonic timestamp."""
        with self._lock:
            now = self._clock()
            self._expire(now)
            plan = factory(next(self._ids), secrets.token_hex(_TOKEN_BYTES), now)
            if plan.items:
                self._plans[plan.id] = plan
            return plan

    def consume(self, plan: DeletePlan | MovePlan, token: str) -> bool:
        """Authorize the exact registered plan once. Wrong tokens do not consume it."""
        with self._lock:
            self._expire(self._clock())
            if self._plans.get(plan.id) is not plan:
                return False
            if not token.isascii() or not hmac.compare_digest(plan.confirm_token, token):
                return False
            del self._plans[plan.id]
            return True


_REGISTRY = PlanRegistry()


@dataclass(frozen=True)
class _Selection:
    info: NodeInfo
    path: str
    anchor: str
    relative: str
    ancestors: tuple[int, ...]


@dataclass(frozen=True)
class _Preview:
    items: tuple[PlanItem, ...]
    blocked: tuple[tuple[str, BlockReason], ...]
    size: int
    files: int


@dataclass(frozen=True)
class _Destination:
    path: Path
    identity: PathIdentity | None


def _find_root(
    tree: ActionTree, info: NodeInfo, roots: dict[int, str]
) -> tuple[str, tuple[int, ...]] | BlockReason:
    ancestors: list[int] = []
    current = info
    while current.id not in roots:
        parent = current.parent
        if parent is None or parent == 0:
            return BlockReason.OUTSIDE_SCAN_ROOTS
        ancestors.append(parent)
        current = tree.node(parent)
        if current.id not in roots and current.flags & NodeFlags.MOUNT_POINT:
            return BlockReason.INSIDE_MOUNT_POINT
        if current.flags & (_LINK_FLAGS | _UNSAFE_FLAGS):
            return BlockReason.CHANGED_SINCE_SCAN
    return roots[current.id], tuple(ancestors)


def _selection(
    tree: ActionTree, node: int, roots: dict[int, str], protect: ProtectedPaths
) -> _Selection | BlockReason:
    path = tree.path(node)
    try:
        reason = protect.check(path)
    except ValueError:
        return BlockReason.OUTSIDE_SCAN_ROOTS
    if reason is not None:
        return reason
    info = tree.node(node)
    if info.flags & (NodeFlags.MOUNT_POINT | _UNSAFE_FLAGS):
        return (
            BlockReason.IS_MOUNT_POINT
            if info.flags & NodeFlags.MOUNT_POINT
            else BlockReason.CHANGED_SINCE_SCAN
        )
    result = _find_root(tree, info, roots)
    if isinstance(result, BlockReason):
        return result
    root, ancestors = result
    if not protect._contains(path, root):
        return BlockReason.OUTSIDE_SCAN_ROOTS
    return _anchored_selection(info, path, root, ancestors)


def _anchored_selection(
    info: NodeInfo, path: str, root: str, ancestors: tuple[int, ...]
) -> _Selection:
    if ancestors:
        return _Selection(info, path, root, os.path.relpath(path, root), ancestors)
    if info.flags & NodeFlags.DIR and not info.flags & _LINK_FLAGS:
        return _Selection(info, path, path, "", ancestors)
    # A file or a link can itself be a scan target. Open its parent without
    # following links and capture the selected anchor leaf under that handle.
    name = Path(path)
    return _Selection(info, path, str(name.parent), name.name, ancestors)


def _kind_matches(flags: NodeFlags, kind: EntryKind) -> bool:
    if flags & NodeFlags.SYMLINK:
        return kind == EntryKind.SYMLINK
    if flags & NodeFlags.REPARSE:
        return kind in {EntryKind.JUNCTION, EntryKind.OTHER_REPARSE}
    if flags & NodeFlags.DIR:
        return kind == EntryKind.DIR
    return kind == EntryKind.FILE


def _scan_time(timestamp: int | None) -> int | None:
    return min(timestamp, _MAX_NODE_TIME) if timestamp is not None and timestamp > 0 else None


def _capture(selection: _Selection, protect: ProtectedPaths) -> PathCapture | BlockReason:
    try:
        captured = capture_path_nofollow(Path(selection.anchor), selection.relative)
    except ScanError as error:
        return (
            BlockReason.MISSING
            if error.kind is IssueKind.NOT_FOUND
            else BlockReason.CHANGED_SINCE_SCAN
        )
    entry = captured.entry
    if captured.crossed_mount:
        return BlockReason.INSIDE_MOUNT_POINT
    if entry.kind == EntryKind.MOUNT_POINT:
        return BlockReason.IS_MOUNT_POINT
    if protect._normalise(captured.path) != protect._normalise(selection.path):
        # Short-name and substituted-drive aliases must not bypass protection.
        return BlockReason.PROTECTED_PATH
    changed_file = entry.kind == EntryKind.FILE and (
        entry.size != selection.info.size or _scan_time(entry.mtime) != selection.info.mtime
    )
    if (
        entry.ino == (0, 0)
        or captured.root.ino == (0, 0)
        or not _kind_matches(selection.info.flags, entry.kind)
        or changed_file
    ):
        return BlockReason.CHANGED_SINCE_SCAN
    return captured


def _prepare(
    tree: ActionTree,
    nodes: Sequence[int],
    protect: ProtectedPaths,
    *,
    trash: bool = False,
    destination: _Destination | None = None,
) -> _Preview:
    picked = tuple(dict.fromkeys(nodes))
    if tree.is_snapshot:
        return _Preview(
            (), tuple((tree.path(node), BlockReason.IS_SNAPSHOT) for node in picked), 0, 0
        )

    meta = tree.meta()
    roots = {node: tree.path(node) for node in tree.roots()}
    protect = protect.with_scan_roots(roots.values(), volumes=(v.mount for v in meta.volumes))
    unavailable = [v.mount for v in meta.volumes if v.is_network or v.is_removable]
    selected: dict[int, _Selection] = {}
    blocked: dict[int, tuple[str, BlockReason]] = {}
    for node in picked:
        result = _selection(tree, node, roots, protect)
        if isinstance(result, BlockReason):
            blocked[node] = (tree.path(node), result)
        elif meta.mode is ScanModeUsed.SFTP:
            blocked[node] = (result.path, BlockReason.OUTSIDE_SCAN_ROOTS)
        elif trash and any(protect._contains(result.path, mount) for mount in unavailable):
            blocked[node] = (result.path, BlockReason.TRASH_UNAVAILABLE)
        else:
            selected[node] = result

    items: dict[int, PlanItem] = {}
    for node, selection in sorted(selected.items(), key=lambda entry: len(entry[1].ancestors)):
        if any(ancestor in items for ancestor in selection.ancestors):
            blocked[node] = (selection.path, BlockReason.ANCESTOR_SELECTED)
            continue
        if destination is not None and not _move_allowed(destination, selection.path, protect):
            blocked[node] = (selection.path, BlockReason.PROTECTED_PATH)
            continue
        captured = _capture(selection, protect)
        if isinstance(captured, BlockReason):
            blocked[node] = (selection.path, captured)
        else:
            entry = captured.entry
            items[node] = PlanItem(
                node,
                selection.path,
                entry.kind,
                selection.info.size if entry.kind in {EntryKind.DIR, EntryKind.FILE} else 0,
                entry.dev,
                entry.ino,
                entry.mtime,
                PlanAnchor(
                    path=selection.anchor, relative=selection.relative, identity=captured.root
                ),
            )
    return _Preview(
        tuple(items[node] for node in picked if node in items),
        tuple(blocked[node] for node in picked if node in blocked),
        sum(item.size for item in items.values()),
        sum(
            selected[node].info.files if item.kind == EntryKind.DIR else 1
            for node, item in items.items()
        ),
    )


def _move_allowed(destination: _Destination, source: str, protect: ProtectedPaths) -> bool:
    target = destination.path / Path(source).name
    return (
        destination.identity is not None
        and not protect._contains(destination.path, source)
        and protect._normalise(target) != protect._normalise(source)
        and protect._without_scan_roots().check(target) is None
    )


def plan_delete(
    tree: ActionTree,
    nodes: Sequence[int],
    mode: DeleteMode = DeleteMode.TRASH,
    protect: ProtectedPaths | None = None,
    *,
    registry: PlanRegistry = _REGISTRY,
) -> DeletePlan:
    """Preview removal of selected entries. The default mode requires trash support."""
    if not isinstance(mode, DeleteMode):
        raise ValueError("invalid delete mode")
    policy = ProtectedPaths.system_default() if protect is None else protect
    preview = _prepare(tree, nodes, policy, trash=mode is DeleteMode.TRASH)
    return registry.register(
        lambda plan_id, token, now: DeletePlan(
            id=plan_id,
            mode=mode,
            _tree=tree,
            items=preview.items,
            blocked=preview.blocked,
            total_size=preview.size,
            total_files=preview.files,
            confirm_token=token,
            created_at=now,
        )
    )


def plan_move(
    tree: ActionTree,
    nodes: Sequence[int],
    dest: Path,
    protect: ProtectedPaths,
    *,
    registry: PlanRegistry = _REGISTRY,
) -> MovePlan:
    """Preview moving selected entries into an existing absolute directory."""
    destination: PathIdentity | None = None
    if not dest.is_absolute():
        raise ValueError("move destination must be absolute")
    if not tree.is_snapshot:
        try:
            captured = capture_path_nofollow(dest, "")
        except ScanError:
            pass
        else:
            if captured.root.ino != (0, 0) and protect._normalise(
                captured.path
            ) == protect._normalise(dest):
                destination = captured.root
    preview = _prepare(tree, nodes, protect, destination=_Destination(dest, destination))
    return registry.register(
        lambda plan_id, token, now: MovePlan(
            id=plan_id,
            dest=dest,
            destination_identity=destination,
            _tree=tree,
            items=preview.items,
            blocked=preview.blocked,
            total_size=preview.size,
            total_files=preview.files,
            confirm_token=token,
            created_at=now,
        )
    )
