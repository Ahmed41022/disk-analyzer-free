"""Delete selected filesystem entries through reviewed native action plans."""

from __future__ import annotations

from pathlib import Path

import click

from dafree import actions
from dafree.cli.commands.action_common import finish_action, review_plan, scan_paths


@click.command("delete")
@click.argument("paths", nargs=-1, required=True, type=click.Path(path_type=Path))
@click.option(
    "--scan-root",
    type=click.Path(file_okay=False, path_type=Path),
    help="Use this directory as the scan root for every selected path.",
)
@click.option("--yes", is_flag=True, help="Confirm the reviewed plan without an item-count prompt.")
@click.option("--dry-run", is_flag=True, help="Verify the plan without deleting anything.")
@click.option(
    "--permanent",
    is_flag=True,
    help="Permanently delete instead of moving selected paths to Trash.",
)
@click.pass_context
def delete_command(  # noqa: PLR0913 -- Click supplies the declared options.
    ctx: click.Context,
    *,
    paths: tuple[Path, ...],
    scan_root: Path | None,
    yes: bool,
    dry_run: bool,
    permanent: bool,
) -> None:
    """Delete PATH entries after reviewing a protected plan."""
    selection = scan_paths(ctx, paths, scan_root)
    mode = actions.DeleteMode.PERMANENT if permanent else actions.DeleteMode.TRASH
    plan = (
        actions.plan_delete(selection.tree, selection.nodes, mode, selection.protect)
        if selection.tree is not None and selection.nodes
        else None
    )
    plan = review_plan(
        ctx,
        plan,
        selection.blocked,
        action="delete",
        yes=yes,
        dry_run=dry_run,
        permanent=permanent,
    )
    try:
        report = actions.execute_delete(plan, plan.confirm_token, dry_run=dry_run)
    except ValueError as error:
        raise click.ClickException(str(error)) from error
    finish_action(ctx, report, plan, preflight_blocked=bool(selection.blocked))


__all__ = ["delete_command"]
