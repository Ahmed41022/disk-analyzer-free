"""Checks shared by command-line delete and move plans."""

from pathlib import Path

import pytest
from click.testing import CliRunner

from dafree import actions
from dafree.cli.exit_codes import Exit
from dafree.cli.main import cli


def test_action_scans_overlapping_parents_once(tmp_path: Path) -> None:
    first = tmp_path / "first"
    nested = tmp_path / "nested"
    nested.mkdir()
    second = nested / "second"
    first.write_bytes(b"data")
    second.write_bytes(b"other")
    result = CliRunner().invoke(
        cli, ["delete", str(second), str(first), "--permanent", "--dry-run", "--yes"]
    )

    assert result.exit_code == Exit.OK, result.output
    assert "2 item(s), 9 bytes total" in result.stdout
    assert first.read_bytes() == b"data"
    assert second.read_bytes() == b"other"


def test_action_reports_missing_paths_with_eligible_paths(tmp_path: Path) -> None:
    present = tmp_path / "present"
    present.write_bytes(b"data")
    missing = tmp_path / "missing-parent" / "missing-file"
    result = CliRunner().invoke(
        cli, ["delete", str(present), str(missing), "--permanent", "--dry-run", "--yes"]
    )

    assert result.exit_code == Exit.BLOCKED, result.output
    assert "Dry run verified 1 of 1 planned item(s)" in result.stdout
    assert "missing-file" in result.stdout and "(missing)" in result.stdout
    assert present.read_bytes() == b"data"


def test_action_respects_explicit_scan_root(tmp_path: Path) -> None:
    inside = tmp_path / "inside"
    destination = tmp_path / "destination"
    inside.mkdir()
    destination.mkdir()
    allowed, outside = inside / "allowed", tmp_path / "outside"
    allowed.write_bytes(b"allowed")
    outside.write_bytes(b"outside")
    result = CliRunner().invoke(
        cli,
        [
            "mv",
            str(allowed),
            str(outside),
            "--scan-root",
            str(inside),
            "--to",
            str(destination),
            "--dry-run",
            "--yes",
        ],
    )

    assert result.exit_code == Exit.BLOCKED, result.output
    assert "outside_scan_roots" in result.stdout
    assert allowed.read_bytes() == b"allowed"
    assert outside.read_bytes() == b"outside"
    assert not list(destination.iterdir())


@pytest.mark.parametrize("command", ["delete", "mv"])
def test_expired_action_plan_reports_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, command: str
) -> None:
    source = tmp_path / "source"
    source.write_bytes(b"source")
    destination = tmp_path / "destination"
    destination.mkdir()
    expiry = "invalid, expired, or already used confirmation"

    def expired(*_args: object, **_kwargs: object) -> actions.ActionReport:
        raise ValueError(expiry)

    monkeypatch.setattr(
        actions, "execute_delete" if command == "delete" else "execute_move", expired
    )
    arguments = [command, str(source), "--yes"]
    if command == "mv":
        arguments.extend(["--to", str(destination)])
    result = CliRunner().invoke(cli, arguments)

    assert result.exit_code == Exit.RUNTIME, result.output
    assert f"Error: {expiry}" in result.stderr
    assert source.read_bytes() == b"source"
    assert not list(destination.iterdir())
