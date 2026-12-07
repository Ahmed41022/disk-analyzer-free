"""Compare a saved scan with another snapshot or a new scan."""

from __future__ import annotations

import os
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

import click

from dafree import api
from dafree.cli.commands.scan import run_scan
from dafree.cli.exit_codes import Exit
from dafree.cli.output import write_analysis
from dafree.i18n import _

if TYPE_CHECKING:
    from dafree.cli.main import CliState


@click.command("diff")
@click.argument("old", type=click.Path(dir_okay=False, path_type=Path))
@click.argument("new", type=click.Path(dir_okay=False, path_type=Path), required=False)
@click.option("--live", is_flag=True, help="Scan the baseline's recorded targets again.")
@click.option("--only", type=click.Choice([status.name.lower() for status in api.DiffStatus]))
@click.pass_context
def diff_command(
    ctx: click.Context, old: Path, new: Path | None, live: bool, only: str | None
) -> None:
    """Compare OLD with NEW, or use --live to rescan OLD's targets."""
    state: CliState = ctx.obj
    if (new is None) != live:
        raise click.UsageError("Provide NEW or --live.")
    try:
        baseline = api.load_snapshot(old)
        if new is not None:
            current = api.load_snapshot(new)
        else:
            meta = baseline.meta()
            if meta.foreign_names or (meta.os.casefold() == "windows") != (os.name == "nt"):
                raise click.UsageError("Cannot rescan targets from this snapshot on this platform.")
            roots = [Path(baseline.path(node)) for node in baseline.roots()]
            if any(not root.is_absolute() for root in roots):
                raise click.UsageError(
                    "The snapshot does not record absolute targets for this platform."
                )
            request = replace(meta.options, targets=roots, threads=state.threads)
            result = run_scan(ctx, request)
            if result.summary.cancelled:
                ctx.exit(Exit.INTERRUPTED)
            current = result.tree
        status = api.DiffStatus[only.upper()] if only else None
        comparison = api.compare_trees(
            baseline, current, prune_unchanged=status is not api.DiffStatus.UNCHANGED
        )
    except (OSError, OverflowError, ValueError) as error:
        raise click.ClickException(str(error)) from error
    separator = "\\" if current.meta().os.casefold() == "windows" else "/"
    columns = (
        ("path", _("Path")),
        ("old_size", _("Old size")),
        ("new_size", _("New size")),
        ("delta", _("Size change")),
        ("delta_percent", _("Percent change")),
        ("status", _("Status")),
    )
    write_analysis(state, columns, _rows(comparison, separator, status, state))


def _rows(
    comparison: api.DiffTree, separator: str, status: api.DiffStatus | None, state: CliState
) -> Iterator[dict[str, str | int | float | None]]:
    for path, row in comparison.paths(separator):
        if status is not None and row.status is not status:
            continue
        if state.format == "table":
            change = api.format_size(abs(row.delta), state.units, state.unit_style)
            yield {
                "path": path,
                "old_size": api.format_size(row.old_size, state.units, state.unit_style),
                "new_size": api.format_size(row.new_size, state.units, state.unit_style),
                "delta": ("+" if row.delta > 0 else "-" if row.delta < 0 else "") + change,
                "delta_percent": "—" if row.delta_percent is None else f"{row.delta_percent:+.1f}%",
                "status": row.status.name.lower(),
            }
        else:
            yield {
                "path": path,
                "old_size": row.old_size,
                "new_size": row.new_size,
                "delta": row.delta,
                "delta_percent": row.delta_percent,
                "status": row.status.name.lower(),
            }
