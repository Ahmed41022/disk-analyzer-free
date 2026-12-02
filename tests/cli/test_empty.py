"""CLI options and snapshot behavior for empty-entry reports."""

import json
from pathlib import Path

from click.testing import CliRunner

from dafree import api
from dafree.cli.exit_codes import Exit
from dafree.cli.main import cli


def test_empty_cli_filters_and_reports_matches(tmp_path: Path) -> None:
    (tmp_path / "empty" / "nested").mkdir(parents=True)
    (tmp_path / "zero.txt").touch()
    runner = CliRunner()
    command = ["--format", "json", "empty", str(tmp_path)]
    result = runner.invoke(cli, [*command, "--fail-if-found"])
    assert result.exit_code == Exit.FOUND
    assert [(row["kind"], Path(row["path"]).name) for row in json.loads(result.stdout)] == [
        ("directory", "empty"),
        ("zero_file", "zero.txt"),
    ]
    dirs = runner.invoke(cli, [*command, "--dirs", "--all-levels"])
    assert dirs.exit_code == Exit.OK, dirs.output
    assert [Path(row["path"]).name for row in json.loads(dirs.stdout)] == ["empty", "nested"]
    files = runner.invoke(cli, [*command, "--zero-files"])
    assert files.exit_code == Exit.OK, files.output
    assert [Path(row["path"]).name for row in json.loads(files.stdout)] == ["zero.txt"]


def test_empty_uses_saved_scan(tmp_path: Path) -> None:
    target = tmp_path / "scan"
    target.mkdir()
    recorded = target / "recorded-zero"
    recorded.touch()
    saved = tmp_path / "saved.dafsnap"
    api.save_snapshot(api.scan(api.ScanRequest([target])).tree, saved)
    recorded.write_bytes(b"no longer empty")
    runner = CliRunner()
    output = runner.invoke(cli, ["--format", "json", "empty", "--snapshot", str(saved)])
    assert output.exit_code == Exit.OK, output.output
    assert json.loads(output.stdout) == [{"kind": "zero_file", "path": str(recorded)}]
    invalid = runner.invoke(cli, ["empty", str(target), "--snapshot", str(saved)])
    assert invalid.exit_code == Exit.USAGE
