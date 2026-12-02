"""Report empty directories and ordinary zero-byte files from a scan."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import click

from dafree import api
from dafree.cli.exit_codes import Exit
from dafree.cli.output import write_analysis

if TYPE_CHECKING:
    from dafree.cli.main import CliState

_COLUMNS = (("kind", "Kind"), ("path", "Path"))


@click.command("empty")
@click.argument("path", type=click.Path(path_type=Path), required=False)
@click.option("--snapshot", type=click.Path(path_type=Path), help="Inspect a saved snapshot.")
@click.option("--dirs", is_flag=True, help="List empty directories.")
@click.option("--zero-files", is_flag=True, help="List ordinary zero-byte files.")
@click.option("--all-levels", is_flag=True, help="Also list nested empty directories.")
@click.option("--fail-if-found", is_flag=True, help="Exit with code 5 when any entry matches.")
@click.pass_obj
def empty_command(  # noqa: PLR0913 -- Click supplies named options.
    state: CliState,
    *,
    path: Path | None,
    snapshot: Path | None,
    dirs: bool,
    zero_files: bool,
    all_levels: bool,
    fail_if_found: bool,
) -> None:
    """List empty folders and zero-byte files."""
    try:
        if snapshot is not None and path is None:
            tree = api.load_snapshot(snapshot)
        elif snapshot is None and path is not None:
            tree = api.scan(api.ScanRequest([path], threads=state.threads)).tree
        else:
            raise click.UsageError("Supply either PATH or --snapshot FILE.")
        both = not (dirs or zero_files)
        options = api.EmptyOptions(
            dirs=dirs or both, zero_files=zero_files or both, all_levels=all_levels
        )
        result = api.find_empty(tree, options=options)
    except (api.DafreeError, OSError) as error:
        raise click.ClickException(str(error)) from error
    rows: list[dict[str, str | int]] = [
        {"kind": kind, "path": tree.path(node)}
        for kind, nodes in (("directory", result.dirs), ("zero_file", result.zero_files))
        for node in nodes
    ]
    write_analysis(state, _COLUMNS, rows)
    if fail_if_found and rows:
        click.get_current_context().exit(Exit.FOUND)
