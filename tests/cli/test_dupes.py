"""Duplicate groups report distinct extra copies and keep machine output stable."""

import json
from pathlib import Path

import pytest
from click.testing import CliRunner
from syrupy.assertion import SnapshotAssertion

from dafree import api
from dafree.cli.exit_codes import Exit
from dafree.cli.main import cli


def test_dupes_small_fixture(tmp_path: Path, snapshot: SnapshotAssertion) -> None:
    for name, payload in (
        ("a.bin", b"abc"),
        ("b.bin", b"abc"),
        ("c.bin", b"abc"),
        ("d.bin", b"xyz"),
        ("a.txt", b"abc"),
    ):
        (tmp_path / name).write_bytes(payload)
    result = CliRunner().invoke(
        cli,
        [
            "--format",
            "json",
            "dupes",
            str(tmp_path),
            "--min-size",
            "0B",
            "--algo",
            "sha256",
            "--query",
            "ext:bin",
            "--verify",
            "--fail-if-found",
        ],
    )
    assert result.exit_code == Exit.FOUND, result.output
    rows = json.loads(result.stdout)
    for row in rows:
        row["paths"] = sorted(Path(path).name for path in row["paths"])
    assert rows == snapshot

    absent = CliRunner().invoke(
        cli, ["--format", "json", "dupes", str(tmp_path), "--fail-if-found", "--min-size", "8B"]
    )
    assert absent.exit_code == Exit.OK, absent.output
    assert json.loads(absent.stdout) == []


def test_dupes_snapshot_rescans_saved_targets(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    (root / "initial").write_bytes(b"contents")
    file = tmp_path / "scan.dafsnap"
    api.save_snapshot(api.scan(api.ScanRequest([root])).tree, file)
    (root / "new").write_bytes(b"contents")

    result = CliRunner().invoke(
        cli, ["--format", "json", "dupes", "--snapshot", str(file), "--min-size", "1B"]
    )

    assert result.exit_code == Exit.OK, result.output
    [group] = json.loads(result.stdout)
    assert {Path(path).name for path in group["paths"]} == {"initial", "new"}


@pytest.mark.parametrize("format_name", ["table", "csv", "ndjson"])
def test_dupes_formats_keep_group_paths(tmp_path: Path, format_name: str) -> None:
    first, second = tmp_path / "first", tmp_path / "second"
    first.write_bytes(b"same content")
    second.write_bytes(b"same content")
    result = CliRunner().invoke(
        cli,
        ["--format", format_name, "dupes", str(tmp_path), "--min-size", "1B"],
        env={"COLUMNS": "240"},
    )
    assert result.exit_code == Exit.OK, result.output
    assert first.name in result.stdout and second.name in result.stdout
    if format_name == "ndjson":
        assert json.loads(result.stdout)["wasted_bytes"] == len(b"same content")


@pytest.mark.parametrize("option,value", [("--min-size", "bad size"), ("--query", "size>")])
def test_dupes_invalid_options_report_usage(tmp_path: Path, option: str, value: str) -> None:
    result = CliRunner().invoke(cli, ["dupes", str(tmp_path), option, value])
    assert result.exit_code == Exit.USAGE
    assert option in result.stderr
