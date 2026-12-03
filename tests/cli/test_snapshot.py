"""Record and inspect real snapshots using the public CLI commands."""

import csv
import io
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from click.testing import CliRunner

from dafree import api
from dafree.cli.exit_codes import Exit
from dafree.cli.main import cli


def test_snapshot_save_and_info(tmp_path: Path) -> None:
    runner = CliRunner()
    roots = [tmp_path / "source", tmp_path / "assets"]
    for root in roots:
        root.mkdir()
        (root / "content.bin").write_bytes(b"content")
    path = tmp_path / "saved.dafsnap"
    saved = runner.invoke(cli, ["snapshot", "save", *map(str, roots), "-o", str(path)])
    assert saved.exit_code == Exit.OK, saved.output
    assert saved.stdout == ""
    tree = api.load_snapshot(path)
    assert tree.is_snapshot
    result = runner.invoke(cli, ["--format", "json", "snapshot", "info", str(path)])
    assert result.exit_code == Exit.OK, result.output
    recorded = json.loads(result.stdout)
    assert recorded == {
        "date": datetime.fromtimestamp(tree.meta().finished_at, UTC).isoformat(),
        "host": tree.meta().host,
        "roots": [tree.path(node) for node in tree.roots()],
        "node_count": len(tree),
        "size": len(b"content") * len(roots),
        "alloc": tree.node(0).alloc,
        "files": len(roots),
        "dirs": len(roots),
    }
    table = runner.invoke(cli, ["--format", "table", "snapshot", "info", str(path)])
    assert table.exit_code == Exit.OK, table.output
    for key in (
        "Scan date (UTC)",
        "Host",
        "Root",
        "Nodes",
        "Size",
        "Allocated",
        "Files",
        "Folders",
    ):
        assert f"{key}:" in table.stdout
    comma = runner.invoke(cli, ["--format", "csv", "snapshot", "info", str(path)])
    assert comma.exit_code == Exit.OK, comma.output
    (row,) = csv.DictReader(io.StringIO(comma.stdout))
    assert json.loads(row["roots"]) == recorded["roots"]


def test_scan_save_keeps_full_tree(tmp_path: Path) -> None:
    root = tmp_path / "source"
    root.mkdir()
    filename = root / "nested.txt"
    filename.write_bytes(b"x")
    destination = tmp_path / "snapshot.dafsnap"
    result = CliRunner().invoke(
        cli, ["--format", "json", "scan", str(root), "--depth", "0", "--save", str(destination)]
    )
    assert result.exit_code == Exit.OK, result.output
    assert json.loads(result.stdout)
    tree = api.load_snapshot(destination)
    assert tree.find_path(filename) is not None
    assert tree.node(0).size == len(b"x")


@pytest.mark.parametrize("command", ["scan", "snapshot"])
def test_snapshot_refuses_existing_output(tmp_path: Path, command: str) -> None:
    source = tmp_path / "scan.txt"
    source.write_bytes(b"contents")
    destination = tmp_path / "snapshot.dafsnap"
    destination.write_bytes(b"existing user file")
    command_line = (
        ["scan", str(source), "--save", str(destination)]
        if command == "scan"
        else ["snapshot", "save", str(source), "-o", str(destination)]
    )
    result = CliRunner().invoke(cli, command_line)
    assert result.exit_code == Exit.RUNTIME, result.output
    assert result.stderr.startswith("Error:")
    assert destination.read_bytes() == b"existing user file"
    assert sorted(tmp_path.iterdir()) == sorted([source, destination])


def test_snapshot_info_reports_bad_files(tmp_path: Path) -> None:
    path = tmp_path / "invalid.dafsnap"
    path.write_bytes(b"invalid")
    result = CliRunner().invoke(cli, ["snapshot", "info", str(path)])
    assert result.exit_code == Exit.RUNTIME
    assert "not a Disk Analyzer Free snapshot" in result.stderr
