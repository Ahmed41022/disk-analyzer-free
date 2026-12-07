"""Compare snapshots across the CLI's recorded and live input modes."""

import csv
import io
import json
from pathlib import Path

import pytest
from click.testing import CliRunner
from syrupy.assertion import SnapshotAssertion

from dafree import api
from dafree.cli.exit_codes import Exit
from dafree.cli.main import cli


@pytest.fixture
def recorded(tmp_path: Path) -> tuple[Path, Path, Path]:
    root = tmp_path / "files"
    root.mkdir()
    grown, shrunk = root / "grown.txt", root / "shrunk.txt"
    grown.write_bytes(b"x")
    shrunk.write_bytes(b"xyz")
    old = tmp_path / "old.dafsnap"
    request = api.ScanRequest([root], exclude=api.ExcludeRules(globs=["ignored*"]))
    api.save_snapshot(api.scan(request).tree, old)
    grown.write_bytes(b"xyz")
    shrunk.write_bytes(b"x")
    (root / "ignored.txt").write_bytes(b"excluded by the recorded options")
    new = tmp_path / "new.dafsnap"
    api.save_snapshot(api.scan(request).tree, new)
    return root, old, new


def test_diff_grown_only(recorded: tuple[Path, Path, Path], snapshot: SnapshotAssertion) -> None:
    root, old, new = recorded
    result = CliRunner().invoke(
        cli, ["--format", "json", "diff", str(old), str(new), "--only", "grown"]
    )
    assert result.exit_code == Exit.OK, result.output
    rows = json.loads(result.stdout)
    for row in rows:
        row["path"] = Path(row["path"]).relative_to(root).as_posix()
    assert rows == snapshot


def test_diff_csv_uses_numeric_signed_deltas(recorded: tuple[Path, Path, Path]) -> None:
    _root, old, new = recorded
    result = CliRunner().invoke(
        cli, ["--format", "csv", "diff", str(old), str(new), "--only", "shrunk"]
    )
    assert result.exit_code == Exit.OK, result.output
    (row,) = csv.DictReader(io.StringIO(result.stdout))
    assert Path(row["path"]).name == "shrunk.txt"
    assert row["delta"] == "-2"
    assert row["status"] == "shrunk"


def test_diff_live_uses_the_baselines_roots(recorded: tuple[Path, Path, Path]) -> None:
    root, old, _new = recorded
    result = CliRunner().invoke(
        cli, ["--format", "json", "diff", str(old), "--live", "--only", "grown"]
    )
    assert result.exit_code == Exit.OK, result.output
    (row,) = json.loads(result.stdout)
    assert Path(row["path"]) == root / "grown.txt"


def test_diff_requires_exactly_one_comparison_source(recorded: tuple[Path, Path, Path]) -> None:
    _root, old, new = recorded
    for arguments in ([], [str(new), "--live"]):
        result = CliRunner().invoke(cli, ["diff", str(old), *arguments])
        assert result.exit_code == Exit.USAGE
        assert "Provide NEW or --live." in result.stderr
