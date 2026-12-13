"""Focused command-line tests for native move execution."""

from pathlib import Path

import pytest
from click.testing import CliRunner

from dafree.cli.exit_codes import Exit
from dafree.cli.main import cli


def test_mv_dry_run_is_a_noop(tmp_path: Path) -> None:
    source_dir = tmp_path / "source"
    destination = tmp_path / "destination"
    source_dir.mkdir()
    destination.mkdir()
    source = source_dir / "sample.txt"
    source.write_bytes(b"move preview")

    result = CliRunner().invoke(
        cli,
        ["mv", str(source), "--to", str(destination), "--dry-run", "--yes"],
    )

    assert result.exit_code == Exit.OK, result.output
    assert "Dry run verified 1 of 1 planned item(s)" in result.stdout
    assert source.read_bytes() == b"move preview"
    assert not (destination / source.name).exists()


def test_mv_moves_file_on_same_volume(tmp_path: Path) -> None:
    source_dir = tmp_path / "source"
    destination = tmp_path / "destination"
    source_dir.mkdir()
    destination.mkdir()
    source = source_dir / "sample.txt"
    target = destination / source.name
    source.write_bytes(b"move me")

    result = CliRunner().invoke(cli, ["mv", str(source), "--to", str(destination), "--yes"])

    assert result.exit_code == Exit.OK, result.output
    assert "Completed 1 of 1 planned item(s)" in result.stdout
    assert not source.exists()
    assert target.read_bytes() == b"move me"


@pytest.mark.parametrize("overwrite", [False, True])
def test_mv_conflict_requires_explicit_overwrite(tmp_path: Path, overwrite: bool) -> None:
    source_dir = tmp_path / "source"
    destination = tmp_path / "destination"
    source_dir.mkdir()
    destination.mkdir()
    source = source_dir / "sample.txt"
    target = destination / source.name
    source.write_bytes(b"source")
    target.write_bytes(b"existing destination")

    command = ["mv", str(source), "--to", str(destination), "--yes"]
    if overwrite:
        command.append("--overwrite")
    result = CliRunner().invoke(cli, command)

    if overwrite:
        assert result.exit_code == Exit.OK, result.output
        assert "Plan for move with overwrite" in result.stdout
        assert not source.exists()
        assert target.read_bytes() == b"source"
    else:
        assert result.exit_code == Exit.BLOCKED, result.output
        assert source.read_bytes() == b"source"
        assert target.read_bytes() == b"existing destination"


def test_mv_requires_yes_when_noninteractive(tmp_path: Path) -> None:
    source_dir = tmp_path / "source"
    destination = tmp_path / "destination"
    source_dir.mkdir()
    destination.mkdir()
    source = source_dir / "sample.txt"
    source.write_bytes(b"move me")

    result = CliRunner().invoke(cli, ["mv", str(source), "--to", str(destination)])

    assert result.exit_code == Exit.USAGE, result.output
    assert "refusing to move without --yes in non-interactive mode" in result.stderr
    assert source.read_bytes() == b"move me"
    assert not (destination / source.name).exists()
