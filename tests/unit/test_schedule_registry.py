"""Coordinate schedule configs with an isolated fake operating-system scheduler."""

from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import pytest

from dafree.paths import AppPaths
from dafree.schedule.registry import (
    add_schedule,
    apply_schedule_changes,
    list_schedules,
    remove_schedule,
)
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


class RecordingScheduler(FakeScheduler):
    def __init__(self) -> None:
        super().__init__()
        self.specs: dict[str, ScheduleSpec] = {}
        self.calls: list[tuple[str, str]] = []
        self.fail_name: str | None = None

    def install(self, spec: ScheduleSpec, exe: Sequence[str]) -> None:
        self.calls.append(("install", spec.name))
        if spec.name == self.fail_name:
            raise SchedulerError("install failed")
        super().install(spec, exe)
        self.specs[spec.name] = spec

    def remove(self, name: str) -> None:
        self.calls.append(("remove", name))
        super().remove(name)
        self.specs.pop(name, None)


def test_staged_edit_create_delete_preserve_unrelated(tmp_path: Path) -> None:
    paths, scheduler = _paths(tmp_path), RecordingScheduler()
    for name in ("daily", "weekly", "other"):
        add_schedule(replace(_spec(name), elevated=True), paths, scheduler, exe=["app"])
    original = list_schedules(paths, scheduler)
    by_name = {entry.spec.name: entry.spec for entry in original}
    edited = replace(by_name["daily"], cron="0 4 * * *")
    scheduler.calls.clear()
    saved: list[bool] = []
    apply_schedule_changes(
        original,
        [edited, by_name["other"], _spec("new")],
        paths,
        scheduler,
        on_applied=lambda: saved.append(True),
    )
    assert saved == [True]
    assert scheduler.calls == [("install", "daily"), ("install", "new"), ("remove", "weekly")]
    assert scheduler.specs["daily"] == edited and scheduler.specs["daily"].elevated
    assert [entry.spec.name for entry in list_schedules(paths, scheduler)] == [
        "daily",
        "new",
        "other",
    ]


def test_failed_batch_restores_configs_and_tasks(tmp_path: Path) -> None:
    paths, scheduler = _paths(tmp_path), RecordingScheduler()
    add_schedule(_spec("a"), paths, scheduler, exe=["app"])
    add_schedule(_spec("b"), paths, scheduler, exe=["app"])
    original = list_schedules(paths, scheduler)
    old_bytes = {e.spec.name: schedule_path(paths, e.spec.name).read_bytes() for e in original}
    scheduler.fail_name = "z"
    with pytest.raises(SchedulerError, match="install failed"):
        apply_schedule_changes(
            original,
            [replace(original[1].spec, cron="0 5 * * *"), _spec("z")],
            paths,
            scheduler,
        )
    assert list_schedules(paths, scheduler) == original
    assert scheduler.specs == {entry.spec.name: entry.spec for entry in original}
    assert all(schedule_path(paths, n).read_bytes() == data for n, data in old_bytes.items())
    assert not schedule_path(paths, "z").exists()


def test_preferences_failure_restores_uninstalled_without_installing_it(tmp_path: Path) -> None:
    paths, scheduler = _paths(tmp_path), RecordingScheduler()
    save_schedule(_spec("daily"), paths)
    original = list_schedules(paths, scheduler)

    def fail_save() -> None:
        raise OSError("preferences failed")

    with pytest.raises(OSError, match="preferences failed"):
        apply_schedule_changes(
            original,
            [replace(original[0].spec, cron="0 4 * * *")],
            paths,
            scheduler,
            on_applied=fail_save,
        )
    assert list_schedules(paths, scheduler) == original
    assert scheduler.calls == [("install", "daily"), ("remove", "daily")]
    assert not scheduler.tasks


def test_stale_affected_entries_rejected_but_unrelated_changes_preserved(tmp_path: Path) -> None:
    paths, scheduler = _paths(tmp_path), RecordingScheduler()
    add_schedule(_spec("a"), paths, scheduler, exe=["app"])
    original = list_schedules(paths, scheduler)
    add_schedule(_spec("other"), paths, scheduler, exe=["app"])
    apply_schedule_changes(
        original, [replace(original[0].spec, cron="0 4 * * *")], paths, scheduler
    )
    assert "other" in scheduler.tasks
    with pytest.raises(ValueError, match="changed since settings opened"):
        apply_schedule_changes(original, [], paths, scheduler)
    current = list_schedules(paths, scheduler)
    scheduler.tasks.pop("a")
    with pytest.raises(ValueError, match="changed since settings opened"):
        apply_schedule_changes(
            current, [e.spec for e in current if e.spec.name != "a"], paths, scheduler
        )


def test_invalid_batch_and_new_name_collision_do_not_mutate(tmp_path: Path) -> None:
    paths, scheduler = _paths(tmp_path), RecordingScheduler()
    scheduler.tasks["taken"] = "fake"
    with pytest.raises(ValueError, match="changed since settings opened"):
        apply_schedule_changes([], [_spec("taken")], paths, scheduler)
    with pytest.raises(ValueError):
        apply_schedule_changes(
            [], [_spec("a"), replace(_spec("z"), cron="invalid")], paths, scheduler
        )
    assert scheduler.calls == []
    assert not schedule_path(paths, "a").exists()


def test_rollback_failure_reported_and_other_changes_restored(tmp_path: Path) -> None:
    paths, scheduler = _paths(tmp_path), RecordingScheduler()
    add_schedule(_spec("a"), paths, scheduler, exe=["app"])
    original = list_schedules(paths, scheduler)

    def fail_save() -> None:
        scheduler.fail_name = "a"
        raise OSError("preferences failed")

    with pytest.raises(SchedulerError, match=r"preferences failed.*rollback failed.*a task"):
        apply_schedule_changes(
            original,
            [replace(original[0].spec, cron="0 4 * * *"), _spec("b")],
            paths,
            scheduler,
            on_applied=fail_save,
        )
    assert not schedule_path(paths, "b").exists()
    assert list_schedules(paths, scheduler)[0].spec == original[0].spec


def test_no_schedule_changes_still_saves_preferences(tmp_path: Path) -> None:
    paths, scheduler = _paths(tmp_path), RecordingScheduler()
    saved: list[bool] = []
    apply_schedule_changes([], [], paths, scheduler, on_applied=lambda: saved.append(True))
    assert saved == [True]
    assert scheduler.calls == []
