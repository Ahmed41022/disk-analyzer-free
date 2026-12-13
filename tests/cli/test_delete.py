"""Reviewed CLI deletion uses plans and test-owned filesystem fixtures."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from click.testing import CliRunner

from dafree import actions
from dafree.cli.commands import action_common
from dafree.cli.commands import delete as delete_command_module
from dafree.cli.exit_codes import Exit
from dafree.cli.main import cli


def _spy_executor(monkeypatch: pytest.MonkeyPatch) -> list[tuple[actions.DeleteMode, bool]]:
    calls: list[tuple[actions.DeleteMode, bool]] = []

    def execute_in_test(
        plan: actions.DeletePlan,
        confirm_token: str,
        *,
        dry_run: bool,
        progress=None,
        registry=None,
    ) -> actions.ActionReport:
        del confirm_token, progress, registry
        calls.append((plan.mode, dry_run))
        return actions.ActionReport(
            dry_run,
            plan.mode,
            plan.items,
            (),
            plan.total_files,
            0,
            plan.total_size,
            (),
            (),
        )

    monkeypatch.setattr(delete_command_module.actions, "execute_delete", execute_in_test)
    return calls


def _file(tmp_path: Path) -> tuple[Path, Path]:
    root = tmp_path.resolve() / "scan"
    root.mkdir()
    selected = root / "selected.txt"
    selected.write_bytes(b"test-owned delete fixture")
    return root, selected


def test_delete_non_tty_without_yes_exit_2(tmp_path: Path) -> None:
    _root, selected = _file(tmp_path)

    result = CliRunner().invoke(cli, ["delete", str(selected)])

    assert result.exit_code == Exit.USAGE
    assert "refusing to delete without --yes in non-interactive mode" in result.output
    assert selected.read_bytes() == b"test-owned delete fixture"
    assert json.dumps(str(selected)) in result.output


def test_delete_dry_run_prints_plan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _root, selected = _file(tmp_path)
    calls = _spy_executor(monkeypatch) if sys.platform == "win32" else []

    result = CliRunner().invoke(cli, ["delete", "--yes", "--dry-run", str(selected)])

    assert result.exit_code == Exit.OK, result.output
    assert "Dry run for move to Trash. 1 item(s)," in result.output
    assert f"  {json.dumps(str(selected))}" in result.output
    assert "Dry run verified 1 of 1 planned item(s)." in result.output
    if sys.platform == "win32":
        assert calls == [(actions.DeleteMode.TRASH, True)]
        assert selected.read_bytes() == b"test-owned delete fixture"
    else:
        assert selected.read_bytes() == b"test-owned delete fixture"


def test_delete_yes_trashes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _root, selected = _file(tmp_path)
    home = tmp_path / "home"
    data = tmp_path / "data"
    home.mkdir()
    env = {"HOME": str(home), "XDG_DATA_HOME": str(data)}
    if sys.platform == "win32":
        calls = _spy_executor(monkeypatch)
    else:
        calls = []

    result = CliRunner().invoke(
        cli,
        ["delete", "--yes", str(selected)],
        env=env,
    )

    assert result.exit_code == Exit.OK, result.output
    assert "Plan for move to Trash. 1 item(s)," in result.output
    if sys.platform == "win32":
        assert calls == [(actions.DeleteMode.TRASH, False)]
        assert selected.read_bytes() == b"test-owned delete fixture"
    else:
        assert not selected.exists()
        trash = home / ".Trash" if sys.platform == "darwin" else data / "Trash" / "files"
        assert (trash / selected.name).read_bytes() == b"test-owned delete fixture"


def test_delete_blocked_exit_10(tmp_path: Path) -> None:
    missing = tmp_path / "not-created"

    result = CliRunner().invoke(cli, ["delete", "--yes", str(missing)])

    assert result.exit_code == Exit.BLOCKED
    assert f"Blocked {json.dumps(str(missing))} (missing)" in result.output
    assert not missing.exists()


@pytest.mark.parametrize("confirmation", ["", "wrong"])
def test_permanent_requires_literal_confirmation_before_writes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    confirmation: str,
) -> None:
    _root, selected = _file(tmp_path)
    fake_stdin = SimpleNamespace(isatty=lambda: True)
    monkeypatch.setattr(action_common, "sys", SimpleNamespace(stdin=fake_stdin))
    input_text = f"{confirmation}\n" if confirmation else "\n"

    result = CliRunner().invoke(
        cli,
        ["delete", "--yes", "--permanent", str(selected)],
        input=input_text,
    )

    assert result.exit_code != Exit.OK
    assert "Type PERMANENT to confirm permanent deletion" in result.output
    assert selected.read_bytes() == b"test-owned delete fixture"


def test_permanent_with_literal_confirmation_deletes_only_fixture(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _root, selected = _file(tmp_path)
    fake_stdin = SimpleNamespace(isatty=lambda: True)
    monkeypatch.setattr(action_common, "sys", SimpleNamespace(stdin=fake_stdin))

    result = CliRunner().invoke(
        cli,
        ["delete", "--permanent", str(selected)],
        input="1\nPERMANENT\n",
    )

    assert result.exit_code == Exit.OK, result.output
    assert "Plan for permanent deletion. 1 item(s)," in result.output
    assert "Type the number of items to confirm" in result.output
    assert not selected.exists()
