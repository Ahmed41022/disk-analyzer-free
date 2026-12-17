"""Linux scheduler providers using isolated units and a fake command runner."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path

import pytest

from dafree.schedule.backends.crontab import CrontabScheduler
from dafree.schedule.backends.systemd import SystemdUserScheduler
from dafree.schedule.runner import CommandResult, InstalledTask, SchedulerError
from dafree.schedule.spec import ScheduleSpec


class FakeRunner:
    def __init__(self, crontab: str | None = None) -> None:
        self.crontab = crontab
        self.calls: list[tuple[str, ...]] = []
        self.enabled = False
        self.active = False
        self.failure: str | None = None

    def run(self, argv: Sequence[str], *, input: str | None = None) -> CommandResult:  # noqa: PLR0912, PLR0911
        args = tuple(argv)
        self.calls.append(args)
        if args == ("crontab", "-l"):
            if self.failure == "read":
                return CommandResult(1, stderr="permission denied")
            if self.crontab is None:
                return CommandResult(1, stderr="no crontab for testuser")
            return CommandResult(0, self.crontab)
        if args == ("crontab", "-"):
            if self.failure == "write":
                return CommandResult(1, stderr="write failed")
            assert input is not None
            self.crontab = input
            return CommandResult(0)
        assert args[:2] == ("systemctl", "--user")
        action = args[2]
        if action == "show-environment":
            return CommandResult(0)
        if action == "is-enabled":
            return CommandResult(
                0 if self.enabled else 1, "enabled" if self.enabled else "disabled"
            )
        if action == "is-active":
            return CommandResult(0 if self.active else 3, "active" if self.active else "inactive")
        if action == "enable":
            self.enabled = True
            if "--now" in args:
                self.active = True
        elif action == "disable":
            self.enabled = False
            if "--now" in args:
                self.active = False
        elif action == "stop":
            self.active = False
        elif action in {"start", "restart"}:
            self.active = True
        if self.failure == action:
            self.failure = None
            return CommandResult(1, stderr=f"{action} failed")
        return CommandResult(0)


def _spec() -> ScheduleSpec:
    return ScheduleSpec("daily", "0 3 1 JAN MON", ["."])


def test_systemd_units_snapshot(tmp_path: Path) -> None:
    runner = FakeRunner()
    scheduler = SystemdUserScheduler(runner, directory=tmp_path)
    assert scheduler.available()
    scheduler.install(_spec(), ["/opt/My App/dafree", "-m", 'a"$%\\b'])
    assert (tmp_path / "dafree-daily.service").read_text(encoding="utf-8") == (
        "# Managed by Disk Analyzer Free\n"
        "[Unit]\n"
        "Description=Disk Analyzer Free scheduled scan daily\n\n"
        "[Service]\n"
        "Type=oneshot\n"
        'ExecStart=:"/opt/My App/dafree" "-m" "a\\"$%%\\\\b" "schedule" "run" "--" "daily"\n'
    )
    assert (tmp_path / "dafree-daily.timer").read_text(encoding="utf-8") == (
        "# Managed by Disk Analyzer Free\n"
        "[Unit]\n"
        "Description=Disk Analyzer Free timer daily\n\n"
        "[Timer]\n"
        "OnCalendar=Mon *-01-* 03:00:00\n"
        "OnCalendar=*-01-01 03:00:00\n"
        "Persistent=true\n\n"
        "[Install]\n"
        "WantedBy=timers.target\n"
    )
    assert scheduler.list() == [InstalledTask("daily", "systemd")]
    assert runner.enabled and runner.active
    scheduler.remove("daily")
    assert not runner.enabled and not runner.active
    assert scheduler.list() == []
    scheduler.remove("daily")


def test_systemd_restores_units_and_state_on_failed_update(tmp_path: Path) -> None:
    runner = FakeRunner()
    scheduler = SystemdUserScheduler(runner, directory=tmp_path)
    scheduler.install(_spec(), ["/bin/dafree"])
    original = {path.name: path.read_bytes() for path in tmp_path.iterdir()}
    runner.failure = "restart"
    with pytest.raises(SchedulerError, match="restart failed"):
        scheduler.install(replace(_spec(), cron="30 4 * * *"), ["/bin/dafree"])
    assert {path.name: path.read_bytes() for path in tmp_path.iterdir()} == original
    assert runner.enabled and runner.active


def test_systemd_failed_new_install_cleans_up(tmp_path: Path) -> None:
    runner = FakeRunner()
    runner.failure = "enable"
    scheduler = SystemdUserScheduler(runner, directory=tmp_path)
    with pytest.raises(SchedulerError, match="enable failed"):
        scheduler.install(_spec(), ["/bin/dafree"])
    assert list(tmp_path.iterdir()) == []
    assert not runner.enabled and not runner.active


def test_systemd_failed_remove_restores_state(tmp_path: Path) -> None:
    runner = FakeRunner()
    scheduler = SystemdUserScheduler(runner, directory=tmp_path)
    scheduler.install(_spec(), ["/bin/dafree"])
    original = {path.name: path.read_bytes() for path in tmp_path.iterdir()}
    runner.failure = "daemon-reload"
    with pytest.raises(SchedulerError, match="daemon-reload failed"):
        scheduler.remove("daily")
    assert {path.name: path.read_bytes() for path in tmp_path.iterdir()} == original
    assert runner.enabled and runner.active


@pytest.mark.parametrize("suffix", ["service", "timer"])
def test_systemd_preserves_unmanaged_units(tmp_path: Path, suffix: str) -> None:
    foreign = tmp_path / f"dafree-daily.{suffix}"
    foreign.write_text("[Unit]\nDescription=Unrelated\n", encoding="utf-8")
    (tmp_path / "dafree-directory.timer").mkdir()
    runner = FakeRunner()
    scheduler = SystemdUserScheduler(runner, directory=tmp_path)
    assert scheduler.list() == []
    with pytest.raises(SchedulerError, match="unmanaged"):
        scheduler.install(_spec(), ["/bin/dafree"])
    with pytest.raises(SchedulerError, match="unmanaged"):
        scheduler.remove("daily")
    assert foreign.read_text(encoding="utf-8") == "[Unit]\nDescription=Unrelated\n"
    assert runner.calls == []


@pytest.mark.parametrize(("enabled", "active"), [(True, False), (False, True)])
def test_systemd_refuses_external_timer(tmp_path: Path, enabled: bool, active: bool) -> None:
    runner = FakeRunner()
    runner.enabled = enabled
    runner.active = active
    scheduler = SystemdUserScheduler(runner, directory=tmp_path)
    with pytest.raises(SchedulerError, match="unmanaged timer"):
        scheduler.install(_spec(), ["/bin/dafree"])
    with pytest.raises(SchedulerError, match="unmanaged timer"):
        scheduler.remove("daily")
    assert list(tmp_path.iterdir()) == []
    assert (runner.enabled, runner.active) == (enabled, active)


def test_crontab_add_remove_idempotent() -> None:
    existing = (
        "# user settings # dafree:daily\nMAILTO=me\n5 2 * * * /bin/other # dafree:daily-long\n"
    )
    runner = FakeRunner(existing)
    scheduler = CrontabScheduler(runner)
    scheduler.install(_spec(), ["/opt/My App/dafree", "a%\\b", "a'b"])
    installed = runner.crontab
    assert installed is not None
    assert installed.startswith(existing)
    assert "schedule run -- daily" in installed
    assert r"\%" in installed
    assert scheduler.list() == [
        InstalledTask("daily", "crontab"),
        InstalledTask("daily-long", "crontab"),
    ]
    scheduler.install(_spec(), ["/opt/My App/dafree", "a%\\b", "a'b"])
    assert runner.crontab == installed
    scheduler.remove("daily")
    scheduler.remove("daily")
    assert runner.crontab == existing


def test_crontab_missing_and_read_error_are_distinct() -> None:
    runner = FakeRunner()
    scheduler = CrontabScheduler(runner)
    assert scheduler.list() == []
    scheduler.install(_spec(), ["/bin/dafree"])
    assert runner.crontab is not None
    runner.failure = "read"
    with pytest.raises(SchedulerError, match="permission denied"):
        scheduler.remove("daily")
    assert runner.calls[-1] == ("crontab", "-l")


@pytest.mark.parametrize("backend", ["systemd", "crontab"])
def test_linux_rejects_elevation_and_invalid_names(tmp_path: Path, backend: str) -> None:
    runner = FakeRunner()
    scheduler = (
        SystemdUserScheduler(runner, directory=tmp_path)
        if backend == "systemd"
        else CrontabScheduler(runner)
    )
    with pytest.raises(SchedulerError, match="elevated"):
        scheduler.install(replace(_spec(), elevated=True), ["/bin/dafree"])
    with pytest.raises(ValueError, match="schedule name"):
        scheduler.remove("../other")
    assert runner.calls == []
    assert list(tmp_path.iterdir()) == []


def test_systemd_rejects_excessive_expansion_before_writing(tmp_path: Path) -> None:
    runner = FakeRunner()
    scheduler = SystemdUserScheduler(runner, directory=tmp_path)
    with pytest.raises(ValueError, match="simpler"):
        scheduler.install(
            replace(_spec(), cron="0,1,2,3,4 0,1,2,3,4 1,2,3,4,5 * *"), ["/bin/dafree"]
        )
    assert runner.calls == []
    assert list(tmp_path.iterdir()) == []
