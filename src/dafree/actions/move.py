"""Execute a confirmed move plan using native relative filesystem operations."""

from collections.abc import Callable
from pathlib import Path

from dafree.actions.delete import ActionProgress, ActionReport, _blocked_reason, _update_tree
from dafree.actions.plan import _REGISTRY, MovePlan, PlanItem, PlanRegistry
from dafree.actions.protect import BlockReason
from dafree.api.actions import PathIdentity, move_nofollow
from dafree.api.types import ScanIssue


def execute_move(  # noqa: PLR0913 -- Execution options are independent keyword arguments.
    plan: MovePlan,
    confirm_token: str,
    *,
    dry_run: bool,
    overwrite: bool = False,
    verify: bool = True,
    progress: Callable[[ActionProgress], None] | None = None,
    registry: PlanRegistry = _REGISTRY,
) -> ActionReport:
    """Consume the move confirmation and report source removals and written destinations."""
    if (
        not isinstance(plan, MovePlan)
        or plan.destination_identity is None
        or not registry.consume(plan, confirm_token)
    ):
        raise ValueError("invalid, expired, or already used move confirmation")

    completed: list[PlanItem] = []
    blocked = list(plan.blocked)
    failures: list[ScanIssue] = []
    skipped_mounts: list[str] = []
    written: list[str] = []
    removed_files = removed_dirs = removed_bytes = 0
    for index, item in enumerate(plan.items, 1):
        outcome = move_nofollow(
            item.anchor.path,
            item.anchor.relative,
            item.anchor.identity,
            PathIdentity(item.kind, item.size, item.mtime, item.dev, item.ino),
            destination=plan.dest,
            destination_identity=plan.destination_identity,
            dry_run=dry_run,
            overwrite=overwrite,
            verify=verify,
        )
        removal = outcome.removal
        if removal.complete:
            completed.append(item)
        if outcome.destination_written:
            written.append(str(plan.dest / Path(item.path).name))
        if not dry_run:
            _update_tree(plan._tree, item, removal)
        reason = BlockReason.DESTINATION_EXISTS if outcome.conflict else _blocked_reason(removal)
        if reason is not None:
            blocked.append((item.path, reason))
        removed_files += removal.removed_files
        removed_dirs += removal.removed_dirs
        removed_bytes += removal.bytes
        failures.extend(removal.failures)
        skipped_mounts.extend(removal.skipped_mounts)
        if progress is not None:
            progress(ActionProgress(index, len(plan.items), item.path))

    return ActionReport(
        dry_run,
        None,
        tuple(completed),
        tuple(blocked),
        removed_files,
        removed_dirs,
        removed_bytes,
        tuple(failures),
        tuple(skipped_mounts),
        tuple(written),
    )
