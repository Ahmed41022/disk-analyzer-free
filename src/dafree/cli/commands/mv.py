"""Move selected paths with a reviewed native action plan."""

from __future__ import annotations

from pathlib import Path

import click

from dafree import actions
from dafree.api.types import _absolute
from dafree.cli.commands.action_common import finish_action, review_plan, scan_paths


@click.command("mv")
@click.argument("paths", nargs=-1, required=True, type=click.Path(path_type=Path))
@click.option(
    "--to",
    "destination",
    required=True,
    type=click.Path(file_okay=False, path_type=Path),
    metavar="DIR",
    help="Move selected paths into this directory.",
)
@click.option("--scan-root", type=click.Path(file_okay=False, path_type=Path), metavar="DIR")
@click.option("--yes", is_flag=True, help="Confirm without an interactive prompt.")
@click.option("--dry-run", is_flag=True, help="Verify the plan without changing files.")
@click.option("--overwrite", is_flag=True, help="Replace conflicting destination entries.")
@click.pass_context
def mv_command(  # noqa: PLR0913 -- Click supplies each declared option by name.
    ctx: click.Context,
    *,
    paths: tuple[Path, ...],
    destination: Path,
    scan_root: Path | None,
    yes: bool,
    dry_run: bool,
    overwrite: bool,
) -> None:
    """Move PATH entries into DIR using safe native filesystem operations."""
    selection = scan_paths(ctx, paths, scan_root)
    plan = (
        None
        if selection.tree is None
        else actions.plan_move(
            selection.tree,
            selection.nodes,
            Path(_absolute(destination)),
            selection.protect,
        )
    )
    plan = review_plan(
        ctx,
        plan,
        selection.blocked,
        action="move",
        yes=yes,
        dry_run=dry_run,
        overwrite=overwrite,
    )
    try:
        report = actions.execute_move(
            plan,
            plan.confirm_token,
            dry_run=dry_run,
            overwrite=overwrite,
        )
    except ValueError as error:
        raise click.ClickException(str(error)) from error
    finish_action(ctx, report, plan, preflight_blocked=bool(selection.blocked))
