"""Search a scan with the structured query language."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import TYPE_CHECKING

import click

from dafree import api, query
from dafree.cli.exit_codes import Exit
from dafree.cli.output import write_analysis
from dafree.i18n import _

if TYPE_CHECKING:
    from dafree.cli.main import CliState

_COLUMNS = (("size", "Size"), ("alloc", "Alloc"), ("path", "Path"))


@click.command("find")
@click.argument("target", metavar="PATH_OR_QUERY")
@click.argument("query_text", metavar="[QUERY]", required=False)
@click.option("--snapshot", type=click.Path(path_type=Path), help="Search a saved snapshot.")
@click.option("--limit", type=click.IntRange(0), help="Print at most this many results.")
@click.option("--print0", is_flag=True, help="Write raw paths separated by NUL bytes.")
@click.option("--fail-if-found", is_flag=True, help="Exit with code 5 when any entry matches.")
@click.pass_obj
def find_command(  # noqa: PLR0913 -- Click supplies each documented option.
    state: CliState,
    *,
    target: str,
    query_text: str | None,
    snapshot: Path | None,
    limit: int | None,
    print0: bool,
    fail_if_found: bool,
) -> None:
    """Search PATH for entries matching QUERY."""
    if snapshot is not None:
        if query_text is not None:
            raise click.UsageError("With --snapshot, supply only QUERY.")
        query_text = target
    elif query_text is None:
        raise click.UsageError("Supply PATH and QUERY, or use --snapshot FILE QUERY.")
    try:
        parsed = query.parse(query_text, si=state.unit_style.system is api.UnitSystem.SI)
    except api.QueryError as error:
        raise click.BadParameter(
            _(error.message_id).format_map(error.arguments), param_hint="QUERY"
        ) from error
    try:
        tree = (
            api.scan(api.ScanRequest([Path(target)], threads=state.threads)).tree
            if snapshot is None
            else api.load_snapshot(snapshot)
        )
        result = api.find(tree, 0, parsed.to_filter_spec(), limit=limit)
    except (api.DafreeError, OSError, RuntimeError) as error:
        raise click.ClickException(str(error)) from error

    if print0:
        stream = sys.stdout.buffer
        for node_id in result.matches:
            stream.write(os.fsencode(tree.path(node_id)) + b"\0")
    else:
        rows: list[dict[str, str | int]] = []
        for node_id in result.matches:
            node = tree.node(node_id)
            rows.append({"size": node.size, "alloc": node.alloc, "path": tree.path(node_id)})
        write_analysis(state, _COLUMNS, rows)
    if fail_if_found and result.total:
        click.get_current_context().exit(Exit.FOUND)
