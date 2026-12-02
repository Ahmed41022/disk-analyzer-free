"""Save scans for later inspection and display recorded snapshot totals."""

from __future__ import annotations

import csv
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

import click

from dafree import api
from dafree.cli.commands.scan import run_scan
from dafree.cli.exit_codes import Exit
from dafree.i18n import _

if TYPE_CHECKING:
    from dafree.cli.main import CliState


@click.group("snapshot")
def snapshot_command() -> None:
    """Save or inspect a recorded disk scan."""


@snapshot_command.command("save")
@click.argument("paths", nargs=-1, required=True, type=click.Path(path_type=Path))
@click.option("-o", "--output", required=True, type=click.Path(dir_okay=False, path_type=Path))
@click.pass_context
def snapshot_save(ctx: click.Context, paths: tuple[Path, ...], output: Path) -> None:
    """Scan PATHS and save the results to a new snapshot file."""
    state: CliState = ctx.obj
    result = run_scan(ctx, api.ScanRequest(paths, threads=state.threads))
    if result.summary.cancelled:
        ctx.exit(Exit.INTERRUPTED)
    try:
        api.save_snapshot(result.tree, output, overwrite=False)
    except OSError as error:
        raise click.ClickException(str(error)) from error


def _scan_date(timestamp: int) -> str | None:
    if timestamp == 0:
        return None
    try:
        return datetime.fromtimestamp(timestamp, UTC).isoformat()
    except (OverflowError, OSError, ValueError):
        return None


def _safe_text(value: str) -> str:
    return "".join(
        character if character.isprintable() else ascii(character)[1:-1] for character in value
    )


@snapshot_command.command("info")
@click.argument("path", type=click.Path(dir_okay=False, path_type=Path))
@click.pass_obj
def snapshot_info(state: CliState, path: Path) -> None:
    """Show the recorded scan date, host, roots, and totals for a snapshot."""
    try:
        tree = api.load_snapshot(path)
    except OSError as error:
        raise click.ClickException(str(error)) from error
    meta, total = tree.meta(), tree.node(0)
    date = _scan_date(meta.finished_at)
    roots = [tree.path(root) for root in tree.roots()]
    info = {
        "date": date,
        "host": meta.host,
        "roots": roots,
        "node_count": len(tree),
        "size": total.size,
        "alloc": total.alloc,
        "files": total.files,
        "dirs": total.dirs,
    }
    match state.format:
        case "json" | "ndjson":
            click.echo(json.dumps(info, ensure_ascii=True))
        case "csv":
            writer = csv.DictWriter(sys.stdout, list(info))
            writer.writeheader()
            writer.writerow({**info, "host": _safe_text(meta.host), "roots": json.dumps(roots)})
        case _:
            rows = [
                (_("Scan date (UTC)"), date or "—"),
                (_("Host"), _safe_text(meta.host)),
                *[(_("Root"), _safe_text(root)) for root in roots],
                (_("Nodes"), str(len(tree))),
                (_("Size"), api.format_size(total.size, state.units, state.unit_style)),
                (_("Allocated"), api.format_size(total.alloc, state.units, state.unit_style)),
                (_("Files"), str(total.files)),
                (_("Folders"), str(total.dirs)),
            ]
            for label, value in rows:
                click.echo(_("{label}: {value}").format(label=label, value=value))
