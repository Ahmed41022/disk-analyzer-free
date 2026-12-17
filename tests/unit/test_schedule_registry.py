"""Coordinate schedule configs with an isolated fake operating-system scheduler."""

from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import pytest

from dafree.paths import AppPaths
from dafree.schedule.registry import add_schedule, list_schedules, remove_schedule
from dafree.schedule.runner import InstalledTask, SchedulerError
from dafree.schedule.spec import ScheduleSpec, save_schedule, schedule_path


class FakeScheduler:
    def __init__(self) -> None:
        self.tasks: dict[str, str] = {}
        self.fail_install = False
        self.fail_remove = False
        self.exe: list[str] = []

    def install(self, spec: ScheduleSpec, exe: Sequence[str]) -> None:
        if self.fail_install:
            raise SchedulerError("install failed")
        self.exe = list(exe)
        self.tasks[spec.name] = "fake"

    def remove(self, name: str) -> None:
        if self.fail_remove:
            raise SchedulerError("remove failed")
        self.tasks.pop(name, None)

    def list(self) -> list[InstalledTask]:
        return [InstalledTask(name, backend) for name, backend in self.tasks.items()]


def _paths(root: Path) -> AppPaths:
    return AppPaths(root, root / "data", root / "logs", root / "snapshots", False)


def _spec(name: str = "daily") -> ScheduleSpec:
    return ScheduleSpec(name, "0 3 * * 0", ["/data"])


def test_registry_round_trip_and_status(tmp_path: Path) -> None:
    paths, scheduler = _paths(tmp_path), FakeScheduler()
    add_schedule(_spec("weekly"), paths, scheduler, exe=["app"])
    add_schedule(_spec(), paths, scheduler, exe=["app"])
    assert scheduler.exe == ["app"]
    scheduler.tasks.pop("weekly")
    assert [(row.spec.name, row.backend) for row in list_schedules(paths, scheduler)] == [
        ("daily", "fake"),
        ("weekly", None),
    ]
    remove_schedule("daily", paths, scheduler)
    assert not schedule_path(paths, "daily").exists()
    assert "daily" not in scheduler.tasks


def test_duplicate_preserves_config_and_task(tmp_path: Path) -> None:
    paths, scheduler = _paths(tmp_path), FakeScheduler()
    add_schedule(_spec(), paths, scheduler, exe=["app"])
    path = schedule_path(paths, "daily")
    old = path.read_bytes()
    with pytest.raises(ValueError, match="already exists"):
        add_schedule(replace(_spec(), cron="0 4 * * *"), paths, scheduler)
    assert path.read_bytes() == old
    assert scheduler.tasks == {"daily": "fake"}


def test_install_failure_removes_only_new_config(tmp_path: Path) -> None:
    paths, scheduler = _paths(tmp_path), FakeScheduler()
    scheduler.fail_install = True
    with pytest.raises(SchedulerError, match="install failed"):
        add_schedule(_spec(), paths, scheduler)
    assert not schedule_path(paths, "daily").exists()
    assert scheduler.tasks == {}


def test_remove_failure_and_retry_after_unlink_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths, scheduler = _paths(tmp_path), FakeScheduler()
    add_schedule(_spec(), paths, scheduler, exe=["app"])
    path = schedule_path(paths, "daily")
    scheduler.fail_remove = True
    with pytest.raises(SchedulerError, match="remove failed"):
        remove_schedule("daily", paths, scheduler)
    assert path.exists()
    scheduler.fail_remove = False
    original_unlink = Path.unlink

    def fail_unlink(self: Path, *, missing_ok: bool = False) -> None:
        if self == path:
            raise PermissionError("config busy")
        original_unlink(self, missing_ok=missing_ok)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", fail_unlink)
        with pytest.raises(PermissionError, match="config busy"):
            remove_schedule("daily", paths, scheduler)
    assert path.exists() and not scheduler.tasks
    remove_schedule("daily", paths, scheduler)
    assert not path.exists()


def test_orphan_installed_task_must_be_removed_before_add(tmp_path: Path) -> None:
    paths, scheduler = _paths(tmp_path), FakeScheduler()
    scheduler.tasks["daily"] = "fake"
    with pytest.raises(ValueError, match="installed schedule already exists"):
        add_schedule(_spec(), paths, scheduler)
    assert list_schedules(paths, scheduler) == []
    remove_schedule("daily", paths, scheduler)
    assert not scheduler.tasks


def test_invalid_config_is_reported_and_preserved(tmp_path: Path) -> None:
    paths, scheduler = _paths(tmp_path), FakeScheduler()
    save_schedule(_spec(), paths)
    path = schedule_path(paths, "daily")
    path.write_text("not valid TOML = [", encoding="utf-8")
    scheduler.tasks["daily"] = "fake"
    with pytest.raises(ValueError, match="invalid schedule config"):
        list_schedules(paths, scheduler)
    with pytest.raises(ValueError):
        remove_schedule("daily", paths, scheduler)
    assert path.exists() and scheduler.tasks


def test_invalid_spec_never_installs(tmp_path: Path) -> None:
    paths, scheduler = _paths(tmp_path), FakeScheduler()
    with pytest.raises(ValueError):
        add_schedule(replace(_spec(), cron="invalid"), paths, scheduler)
    assert not scheduler.tasks and not schedule_path(paths, "daily").exists()


def test_competing_adds_do_not_replace_the_winner(tmp_path: Path) -> None:
    paths, scheduler = _paths(tmp_path), FakeScheduler()

    def attempt(cron: str) -> str:
        try:
            add_schedule(replace(_spec(), cron=cron), paths, scheduler, exe=["app"])
        except ValueError:
            return "duplicate"
        return cron

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, ["0 3 * * 0", "0 4 * * 0"]))
    assert results.count("duplicate") == 1
    winner = next(result for result in results if result != "duplicate")
    assert list_schedules(paths, scheduler)[0].spec.cron == winner
