"""Export a live scan or saved snapshot to a report file."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, cast

import click

from dafree import api
from dafree.cli.commands.scan import run_scan
from dafree.cli.exit_codes import Exit
from dafree.report.export import ExportFormat, ExportOptions, write_export

if TYPE_CHECKING:
    from dafree.cli.main import CliState


@click.command("export")
@click.argument("path", required=False, type=click.Path(path_type=Path))
@click.option(
    "--snapshot",
    type=click.Path(dir_okay=False, path_type=Path),
    help="Export a saved scan without rescanning its targets.",
)
@click.option(
    "--to",
    "format_",
    required=True,
    type=click.Choice(["csv", "json", "html", "pdf"]),
    help="Report format.",
)
@click.option(
    "-o", "--output", required=True, type=click.Path(dir_okay=False, path_type=Path), metavar="FILE"
)
@click.option("--depth", type=click.IntRange(0, 65535), help="Limit report depth.")
@click.option("--excel", is_flag=True, help="Write Excel-compatible CSV with a UTF-8 BOM.")
@click.option(
    "--include-files/--no-files", default=True, show_default=True, help="Include file rows."
)
@click.pass_context
def export_command(  # noqa: PLR0913 -- Click supplies each declared option by name.
    ctx: click.Context,
    *,
    path: Path | None,
    snapshot: Path | None,
    format_: ExportFormat,
    output: Path,
    depth: int | None,
    excel: bool,
    include_files: bool,
) -> None:
    """Export PATH or a saved --snapshot to a new report FILE."""
    state: CliState = ctx.obj
    if (path is None) == (snapshot is None):
        raise click.UsageError("Supply exactly one source: PATH or --snapshot FILE.")
    if format_ == "pdf" and depth is not None:
        raise click.UsageError("--depth is not supported with PDF exports.")
    if excel and format_ != "csv":
        raise click.UsageError("--excel is only valid with --to csv.")

    try:
        if snapshot is not None:
            tree = api.load_snapshot(snapshot)
        else:
            live_path = cast(Path, path)
            result = run_scan(ctx, api.ScanRequest([live_path], threads=state.threads))
            if result.summary.cancelled:
                ctx.exit(Exit.INTERRUPTED)
            tree = result.tree
        write_export(
            output,
            tree,
            ExportOptions(
                format=format_,
                depth=depth,
                include_files=include_files,
                excel=excel,
                locale=state.locale,
            ),
        )
    except (api.DafreeError, OSError, RuntimeError, ValueError) as error:
        raise click.ClickException(str(error)) from error


__all__ = ["export_command"]
