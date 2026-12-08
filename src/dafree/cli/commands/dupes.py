"""Find live files with matching content."""

from __future__ import annotations

import json
import os
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING

import click

from dafree import api, query
from dafree.cli.commands.scan import run_scan
from dafree.cli.exit_codes import Exit
from dafree.cli.output import write_analysis
from dafree.cli.progress import set_active_scan
from dafree.i18n import _

if TYPE_CHECKING:
    from dafree.cli.main import CliState


@click.command("dupes")
@click.argument("path", type=click.Path(path_type=Path), required=False)
@click.option(
    "--snapshot", type=click.Path(dir_okay=False, path_type=Path), help="Rescan saved targets."
)
@click.option("--min-size", default="1MiB", show_default=True, metavar="SIZE")
@click.option("--algo", type=click.Choice([algo.value for algo in api.HashAlgo]), default="blake3")
@click.option("--verify", is_flag=True, help="Compare matching files byte for byte.")
@click.option("--query", "query_text", help="Include only files matching this query.")
@click.option("--fail-if-found", is_flag=True, help="Exit with code 5 if any duplicates are found.")
@click.pass_context
def dupes_command(  # noqa: PLR0913 -- Click supplies the declared options.
    ctx: click.Context,
    *,
    path: Path | None,
    snapshot: Path | None,
    min_size: str,
    algo: str,
    verify: bool,
    query_text: str | None,
    fail_if_found: bool,
) -> None:
    """Find duplicate files in PATH or on a fresh scan of saved targets."""
    state: CliState = ctx.obj
    try:
        size = api.parse_size(min_size, state.unit_style)
    except (ValueError, OverflowError) as error:
        raise click.BadParameter(str(error), param_hint="--min-size") from error
    try:
        filter_spec = (
            query.parse(
                query_text, si=state.unit_style.system is api.UnitSystem.SI
            ).to_filter_spec()
            if query_text is not None
            else None
        )
    except api.QueryError as error:
        raise click.BadParameter(
            _(error.message_id).format_map(error.arguments), param_hint="--query"
        ) from error

    if path is not None and snapshot is None:
        request = api.ScanRequest([path], threads=state.threads)
    elif path is None and snapshot is not None:
        saved = api.load_snapshot(snapshot)
        meta = saved.meta()
        targets = [Path(saved.path(node)) for node in saved.roots()]
        if (
            meta.foreign_names
            or (meta.os.casefold() == "windows") != (os.name == "nt")
            or not targets
            or any(not target.is_absolute() for target in targets)
        ):
            raise click.UsageError("Cannot rescan targets from this snapshot on this platform.")
        request = replace(
            meta.options, targets=targets, threads=state.threads, follow_symlinks=False
        )
    else:
        raise click.UsageError("Provide PATH or --snapshot FILE.")
    scan = run_scan(ctx, request)
    if scan.summary.cancelled:
        ctx.exit(Exit.INTERRUPTED)
    job = api.start_find_duplicates(
        scan.tree,
        options=api.DupOptions(
            min_size=size, algo=api.HashAlgo(algo), verify_bytes=verify, filter=filter_spec
        ),
    )
    set_active_scan(ctx, job)
    while not job.wait(100):
        pass
    report = job.take_result()
    set_active_scan(ctx, None)
    if report.cancelled:
        ctx.exit(Exit.INTERRUPTED)
    _write_report(state, scan.tree, report)
    if fail_if_found and report.groups:
        ctx.exit(Exit.FOUND)


def _write_report(state: CliState, tree: api.Tree, report: api.DupReport) -> None:
    def wasted(group: api.DupGroup) -> int:
        return group.size * (len(group.files) - 1)

    groups = sorted(report.groups, key=wasted, reverse=True)
    if state.format in ("json", "ndjson"):
        rows = (
            {
                "size": group.size,
                "wasted_bytes": wasted(group),
                "paths": [tree.path(node) for node in group.files],
            }
            for group in groups
        )
        if state.format == "json":
            click.echo(json.dumps(list(rows), ensure_ascii=True))
        else:
            for row in rows:
                click.echo(json.dumps(row, ensure_ascii=True))
        return

    def display_waste(group: api.DupGroup) -> str | int:
        if state.format == "table":
            return api.format_size(wasted(group), state.units, state.unit_style)
        return wasted(group)

    write_analysis(
        state,
        (("size", _("Size")), ("wasted_bytes", _("Wasted bytes")), ("paths", _("Paths"))),
        (
            {
                "size": group.size,
                "wasted_bytes": display_waste(group),
                "paths": "\n".join(tree.path(node) for node in group.files),
            }
            for group in groups
        ),
    )
