"""Execute confirmed delete plans and update their live scan."""

from collections.abc import Callable
from dataclasses import dataclass

from dafree.actions.plan import (
    _REGISTRY,
    ActionTree,
    DeleteMode,
    DeletePlan,
    PlanItem,
    PlanRegistry,
)
from dafree.actions.protect import BlockReason
from dafree.api.actions import PathIdentity, Removal, delete_nofollow
from dafree.api.tree import Tree
from dafree.api.types import IssueKind, ScanIssue


@dataclass(frozen=True)
class ActionProgress:
    """Number of planned items inspected so far, including skipped items."""

    completed: int
    total: int
    path: str


@dataclass(frozen=True)
class ActionReport:
    """The results of an action, or what it would do during a dry run."""

    dry_run: bool
    mode: DeleteMode | None
    completed: tuple[PlanItem, ...]
    blocked: tuple[tuple[str, BlockReason], ...]
    removed_files: int
    removed_dirs: int
    bytes: int
    failures: tuple[ScanIssue, ...]
    skipped_mounts: tuple[str, ...]
    destinations_written: tuple[str, ...] = ()


def _blocked_reason(outcome: Removal) -> BlockReason | None:
    if outcome.trash_unavailable:
        return BlockReason.TRASH_UNAVAILABLE
    if outcome.skipped_mounts:
        return BlockReason.INSIDE_MOUNT_POINT
    if outcome.failures and not (outcome.removed_files or outcome.removed_dirs):
        kind = outcome.failures[0].kind
        if kind is IssueKind.NOT_FOUND:
            return BlockReason.MISSING
        if kind is IssueKind.CHANGED:
            return BlockReason.CHANGED_SINCE_SCAN
    return None


def _update_tree(tree: ActionTree, item: PlanItem, outcome: Removal) -> None:
    if not isinstance(tree, Tree):
        return
    if outcome.complete:
        tree._record_deleted(item.node, item.path)
    for path in outcome.partial_removals:
        node = tree.find_path(path)
        if node is not None:
            tree._record_deleted(node, tree.path(node))


def execute_delete(
    plan: DeletePlan,
    confirm_token: str,
    *,
    dry_run: bool,
    progress: Callable[[ActionProgress], None] | None = None,
    registry: PlanRegistry = _REGISTRY,
) -> ActionReport:
    """Consume a plan's token and run its selected mode, including during a dry run."""
    if not isinstance(plan, DeletePlan) or not registry.consume(plan, confirm_token):
        raise ValueError("invalid, expired, or already used delete confirmation")

    completed: list[PlanItem] = []
    blocked = list(plan.blocked)
    failures: list[ScanIssue] = []
    skipped_mounts: list[str] = []
    removed_files = removed_dirs = removed_bytes = 0
    trash = plan.mode is DeleteMode.TRASH
    for index, item in enumerate(plan.items, 1):
        outcome = delete_nofollow(
            item.anchor.path,
            item.anchor.relative,
            item.anchor.identity,
            PathIdentity(item.kind, item.size, item.mtime, item.dev, item.ino),
            dry_run=dry_run,
            trash=trash,
        )
        if outcome.complete:
            completed.append(item)
        if not dry_run:
            _update_tree(plan._tree, item, outcome)
        reason = _blocked_reason(outcome)
        if reason is not None:
            blocked.append((item.path, reason))
        removed_files += outcome.removed_files
        removed_dirs += outcome.removed_dirs
        removed_bytes += outcome.bytes
        failures.extend(outcome.failures)
        skipped_mounts.extend(outcome.skipped_mounts)
        if progress is not None:
            progress(ActionProgress(index, len(plan.items), item.path))

    return ActionReport(
        dry_run,
        plan.mode,
        tuple(completed),
        tuple(blocked),
        removed_files,
        removed_dirs,
        removed_bytes,
        tuple(failures),
        tuple(skipped_mounts),
    )
