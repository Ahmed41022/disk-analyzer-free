"""Select live scan entries and review native action plans from the CLI."""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import click

from dafree import actions, api
from dafree.api.actions import capture_path_nofollow
from dafree.api.types import _absolute
from dafree.cli.commands.scan import run_scan
from dafree.cli.exit_codes import Exit

if TYPE_CHECKING:
    from dafree.cli.main import CliState

type Blocked = tuple[tuple[str, actions.BlockReason], ...]


@dataclass(frozen=True)
class ActionSelection:
    """Requested live node IDs and paths that could not be selected safely."""

    tree: api.Tree | None
    nodes: tuple[int, ...]
    protect: actions.ProtectedPaths
    blocked: Blocked


def _blocked_path(
    path: Path, anchor: Path, protect: actions.ProtectedPaths
) -> actions.BlockReason | None:
    try:
        reason = protect.check(path)
        if reason is not None or path == anchor or not path.is_relative_to(anchor):
            return reason or actions.BlockReason.OUTSIDE_SCAN_ROOTS
        captured = capture_path_nofollow(anchor, str(path.relative_to(anchor)))
    except ValueError:
        return actions.BlockReason.OUTSIDE_SCAN_ROOTS
    except api.ScanError as error:
        return (
            actions.BlockReason.MISSING
            if error.kind is api.IssueKind.NOT_FOUND
            else actions.BlockReason.CHANGED_SINCE_SCAN
        )
    if captured.crossed_mount:
        return actions.BlockReason.INSIDE_MOUNT_POINT
    if captured.entry.kind is api.EntryKind.MOUNT_POINT:
        return actions.BlockReason.IS_MOUNT_POINT
    return None


def scan_paths(
    ctx: click.Context, paths: tuple[Path, ...], scan_root: Path | None
) -> ActionSelection:
    """Scan containing directories with owner collection and link following off."""
    protect = actions.ProtectedPaths.system_default()
    explicit_root = Path(_absolute(scan_root)) if scan_root is not None else None
    blocked: list[tuple[str, actions.BlockReason]] = []
    eligible: list[Path] = []
    anchors: list[Path] = []
    for absolute in dict.fromkeys(map(_absolute, paths)):
        path = Path(absolute)
        anchor = explicit_root if explicit_root is not None else path.parent
        reason = _blocked_path(path, anchor, protect)
        if reason is None:
            eligible.append(path)
            anchors.append(anchor)
        else:
            blocked.append((absolute, reason))
    if not anchors:
        return ActionSelection(None, (), protect, tuple(blocked))

    # The scanner rejects overlapping roots. A parent anchor covers its nested anchors.
    roots: list[Path] = []
    for anchor in sorted(anchors, key=lambda path: len(path.parts)):
        if not any(anchor.is_relative_to(root) for root in roots):
            roots.append(anchor)
    state: CliState = ctx.obj
    scan = run_scan(ctx, api.ScanRequest(roots, owner=api.OwnerMode.OFF, threads=state.threads))
    if scan.summary.cancelled:
        ctx.exit(Exit.INTERRUPTED)
    selected = []
    for path in eligible:
        node = scan.tree.find_path(path)
        if node is None:
            blocked.append((str(path), actions.BlockReason.MISSING))
        else:
            selected.append(node)
    return ActionSelection(scan.tree, tuple(selected), protect, tuple(blocked))


def review_plan[P: (actions.DeletePlan, actions.MovePlan)](  # noqa: PLR0913
    ctx: click.Context,
    plan: P | None,
    blocked: Blocked,
    *,
    action: Literal["delete", "move"],
    yes: bool,
    dry_run: bool,
    permanent: bool = False,
    overwrite: bool = False,
) -> P:
    """Print the complete preview and require the planned confirmation."""
    mode = "permanent deletion" if permanent else "move to Trash" if action == "delete" else "move"
    if overwrite:
        mode = "move with overwrite"
    prefix = "Dry run" if dry_run else "Plan"
    items = () if plan is None else plan.items
    size = 0 if plan is None else plan.total_size
    click.echo(f"{prefix} for {mode}. {len(items)} item(s), {size} bytes total.")
    if isinstance(plan, actions.MovePlan):
        click.echo(f"Destination {json.dumps(str(plan.dest))}")
    for item in items:
        click.echo(f"  {json.dumps(item.path)}")
    for path, reason in blocked + (() if plan is None else plan.blocked):
        click.echo(f"Blocked {json.dumps(path)} ({reason.value})")
    interactive = sys.stdin.isatty()
    if not interactive and not yes:
        raise click.UsageError(f"refusing to {action} without --yes in non-interactive mode")
    if plan is None or not items:
        ctx.exit(Exit.BLOCKED)
    if (
        interactive
        and not yes
        and click.prompt("Type the number of items to confirm", type=str) != str(len(items))
    ):
        raise click.Abort()
    if (
        interactive
        and permanent
        and click.prompt("Type PERMANENT to confirm permanent deletion", type=str) != "PERMANENT"
    ):
        raise click.Abort()
    return plan


def finish_action(
    ctx: click.Context,
    report: actions.ActionReport,
    plan: actions.DeletePlan | actions.MovePlan,
    *,
    preflight_blocked: bool,
) -> None:
    """Show execution outcomes and return status 10 when any entry was skipped."""
    message = "Dry run verified" if report.dry_run else "Completed"
    click.echo(f"{message} {len(report.completed)} of {len(plan.items)} planned item(s).")
    for path in report.destinations_written:
        click.echo(f"Wrote {json.dumps(path)}")
    previewed = set(plan.blocked)
    for path, reason in report.blocked:
        if (path, reason) not in previewed:
            click.echo(f"Blocked {json.dumps(path)} ({reason.value})", err=True)
    for path in report.skipped_mounts:
        click.echo(f"Skipped mount {json.dumps(path)}", err=True)
    for issue in report.failures:
        click.echo(
            f"{json.dumps(issue.path)} ({issue.kind.name.lower()}) {issue.message}", err=True
        )
    if (
        preflight_blocked
        or report.blocked
        or report.failures
        or report.skipped_mounts
        or len(report.completed) != len(plan.items)
    ):
        ctx.exit(Exit.BLOCKED)
