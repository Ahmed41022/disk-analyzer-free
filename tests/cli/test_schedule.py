"""Exercise schedule commands with isolated files and a fake OS scheduler."""

import json
import sys
from collections.abc import Sequence
from pathlib import Path

import pytest
from click.testing import CliRunner

from dafree import api
from dafree.cli.commands import schedule
from dafree.cli.exit_codes import Exit
from dafree.cli.main import cli
from dafree.schedule.runner import InstalledTask
from dafree.schedule.spec import ScheduleSpec


class _Scheduler:
    def __init__(self) -> None:
        self.tasks: set[str] = set()
        self.install_command: tuple[str, ...] = ()

    def install(self, spec: ScheduleSpec, exe: Sequence[str]) -> None:
        assert exe
        self.tasks.add(spec.name)
        self.install_command = tuple(exe)

    def list(self) -> list[InstalledTask]:
        return [InstalledTask(name, "fake") for name in sorted(self.tasks)]

    def remove(self, name: str) -> None:
        self.tasks.discard(name)


@pytest.fixture
def scheduler(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _Scheduler:
    monkeypatch.setenv("DAFREE_CONFIG_DIR", str(tmp_path / "config"))
    fake = _Scheduler()
    monkeypatch.setattr(schedule, "default_scheduler", lambda: fake)
    return fake


@pytest.fixture
def target(tmp_path: Path) -> Path:
    source = tmp_path / "source"
    source.mkdir()
    (source / "data.bin").write_bytes(b"sample file")
    return source


def _add(target: Path, *options: str) -> None:
    result = CliRunner().invoke(
        cli,
        [
            "schedule",
            "add",
            "--name",
            "daily",
            "--cron",
            "0 3 * * *",
            "--target",
            str(target),
            *options,
        ],
    )
    assert result.exit_code == Exit.OK, result.output


@pytest.mark.usefixtures("scheduler")
def test_run_writes_reports_and_snapshot(target: Path, tmp_path: Path) -> None:
    _add(
        target,
        "--snapshot-dir",
        str(tmp_path / "snapshots"),
        "--report",
        f"html:{tmp_path / 'reports' / '{name}-{date}.html'}",
        "--report",
        f"json:{tmp_path / 'reports' / '{name}-{date}.json'}",
    )
    result = CliRunner().invoke(cli, ["--format", "json", "schedule", "run", "daily"])
    assert result.exit_code == Exit.OK, result.output
    outcome = json.loads(result.output)
    snapshot = Path(outcome["snapshot"])
    assert api.load_snapshot(snapshot).node(0).size == len(b"sample file")
    reports = [Path(report) for report in outcome["reports"]]
    assert [report.suffix for report in reports] == [".html", ".json"]
    assert all(report.name.startswith("daily-") for report in reports)
    assert all("data.bin" in report.read_text(encoding="utf-8") for report in reports)


@pytest.mark.usefixtures("scheduler")
def test_run_alert_exit_3(target: Path) -> None:
    _add(target, "--alert", "total>1B")
    result = CliRunner().invoke(cli, ["--format", "json", "schedule", "run", "daily"])
    assert result.exit_code == Exit.ALERT, result.output
    assert json.loads(result.output)["alerts"] == [
        {"rule": "total>1B", "value": len(b"sample file")}
    ]


@pytest.mark.skipif(sys.platform != "win32", reason="requires Windows volume metadata")
@pytest.mark.usefixtures("scheduler")
def test_run_windows_free_space_alert_resolves_the_scan_volume(target: Path) -> None:
    limit_pct = 100.0
    rule = f"free<{limit_pct}%"
    _add(target, "--alert", rule)
    result = CliRunner().invoke(cli, ["--format", "json", "schedule", "run", "daily"])
    assert result.exit_code == Exit.ALERT, result.output
    (alert,) = json.loads(result.output)["alerts"]
    assert alert["rule"] == rule
    assert 0 <= alert["value"] < limit_pct


@pytest.mark.usefixtures("scheduler")
def test_snapshot_rotation_keeps_n(target: Path, tmp_path: Path) -> None:
    directory = tmp_path / "snapshots"
    _add(target, "--snapshot-dir", str(directory), "--keep", "2")
    runner = CliRunner()
    snapshots = []
    for _ in range(3):
        result = runner.invoke(cli, ["--format", "json", "schedule", "run", "daily"])
        assert result.exit_code == Exit.OK, result.output
        snapshots.append(Path(json.loads(result.output)["snapshot"]))
    assert set(directory.glob("*.dafsnap")) == set(snapshots[-2:])


def test_add_invalid_cron_exit_2(target: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def unexpected_scheduler() -> _Scheduler:
        pytest.fail("invalid cron must fail before accessing the OS scheduler")

    monkeypatch.setattr(schedule, "default_scheduler", unexpected_scheduler)
    result = CliRunner().invoke(
        cli, ["schedule", "add", "--name", "bad", "--cron", "garbage", "--target", str(target)]
    )
    assert result.exit_code == Exit.USAGE, result.output


def test_list_reports_installed_state_and_remove_unregisters(
    target: Path, scheduler: _Scheduler
) -> None:
    _add(target)
    runner = CliRunner()
    args = ["--format", "json", "schedule", "list"]
    result = runner.invoke(cli, args)
    assert result.exit_code == Exit.OK, result.output
    assert json.loads(result.output) == [
        {"name": "daily", "cron": "0 3 * * *", "installed": True, "backend": "fake"}
    ]
    scheduler.tasks.clear()
    result = runner.invoke(cli, args)
    assert result.exit_code == Exit.OK, result.output
    assert json.loads(result.output)[0]["installed"] is False
    scheduler.tasks.add("daily")
    result = runner.invoke(cli, ["schedule", "remove", "daily"])
    assert result.exit_code == Exit.OK, result.output
    assert not scheduler.tasks
    assert json.loads(runner.invoke(cli, args).output) == []


def test_relative_target_is_bound_at_registration(
    target: Path, scheduler: _Scheduler, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(target.parent)
    _add(Path(target.name), "--alert", "total>1B")
    monkeypatch.chdir(target)
    result = CliRunner().invoke(cli, ["schedule", "run", "daily"])
    assert result.exit_code == Exit.ALERT, result.output
    assert scheduler.tasks == {"daily"}


def test_explicit_portable_schedule_uses_its_data_and_passes_flag_to_worker(
    target: Path, tmp_path: Path, scheduler: _Scheduler, monkeypatch: pytest.MonkeyPatch
) -> None:
    directory = tmp_path / "portable install"
    directory.mkdir()
    launcher = directory / ("dafree.exe" if sys.platform == "win32" else "dafree")
    launcher.touch()
    monkeypatch.setattr(sys, "argv", [str(launcher)])
    runner = CliRunner()
    result = runner.invoke(
        cli,
        [
            "--portable",
            "schedule",
            "add",
            "--name",
            "daily",
            "--cron",
            "0 3 * * *",
            "--target",
            str(target),
        ],
    )

    assert result.exit_code == Exit.OK, result.output
    assert scheduler.install_command == (str(directory.resolve() / launcher.name), "--portable")
    assert (directory / "data" / "schedules" / "daily.toml").is_file()
    result = runner.invoke(cli, [*scheduler.install_command[1:], "schedule", "run", "daily"])
    assert result.exit_code == Exit.OK, result.output
    assert not (tmp_path / "config").exists()
