"""Schedule config validation and TOML persistence."""

import tomllib
from dataclasses import replace
from pathlib import Path

import pytest

from dafree.api import ScanMode
from dafree.paths import AppPaths
from dafree.schedule.alerts import TotalAbove
from dafree.schedule.spec import (
    ReportSpec,
    ScheduleSpec,
    load_schedule,
    save_schedule,
    schedule_path,
)
from dafree.settings import ExcludeRulesModel, ScanOptionsModel


def _paths(root: Path) -> AppPaths:
    return AppPaths(root, root / "data", root / "logs", root / "snapshots", portable=False)


def test_schedule_round_trips_options_and_native_names(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    spec = ScheduleSpec(
        name="daily-home",
        cron="30 1 * * MON-FRI",
        targets=["D:/Disk usage", "report-\udcff"],
        scan=ScanOptionsModel(
            mode=ScanMode.WALK,
            threads=3,
            exclude=ExcludeRulesModel(globs=["*.temp"], paths=["keep-\udcfe"]),
        ),
        reports=[ReportSpec("pdf", "reports/{name}-{date}.pdf")],
        snapshot_dir="saved",
        keep_snapshots=4,
        alerts=[TotalAbove(8192)],
        notify="webhook",
        webhook_url="https://example.com/report-hook",
    )

    save_schedule(spec, paths)
    path = schedule_path(paths, spec.name)

    assert path.parent == tmp_path / "schedules"
    saved = tomllib.loads(path.read_text(encoding="utf-8"))
    assert saved["targets"][0] == spec.targets[0]
    assert saved["scan"]["mode"] == "walk"
    assert saved["alerts"] == ["total>8192B"]
    assert load_schedule(paths, spec.name) == spec
    assert list(path.parent.iterdir()) == [path]


@pytest.mark.parametrize("name", ["../outside", "UPPERCASE", "a" * 41, "other/name"])
def test_schedule_name_cannot_select_another_path(tmp_path: Path, name: str) -> None:
    paths = _paths(tmp_path)
    with pytest.raises(ValueError, match="schedule name"):
        save_schedule(ScheduleSpec(name, "* * * * *", [str(tmp_path)]), paths)
    assert not (tmp_path / "schedules").exists()


@pytest.mark.parametrize(
    "changes",
    [
        {"cron": "* * * * *\n* * * * *"},
        {"notify": "webhook"},
        {"targets": []},
        {"keep_snapshots": -1},
        {"reports": [ReportSpec("html", "reports/{unknown}.html")]},
    ],
)
def test_invalid_update_keeps_existing_schedule(tmp_path: Path, changes: dict[str, object]) -> None:
    paths = _paths(tmp_path)
    spec = ScheduleSpec("daily", "0 2 * * *", [str(tmp_path)])
    save_schedule(spec, paths)
    path = schedule_path(paths, spec.name)
    original = path.read_bytes()

    with pytest.raises(ValueError):
        save_schedule(replace(spec, **changes), paths)

    assert path.read_bytes() == original
    assert list(path.parent.iterdir()) == [path]


def test_schedule_name_on_disk_must_match_requested_name(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    path = schedule_path(paths, "daily")
    path.parent.mkdir()
    path.write_text('name = "other"\ncron = "0 2 * * *"\ntargets = ["."]\n', encoding="utf-8")

    with pytest.raises(ValueError, match="filename"):
        load_schedule(paths, "daily")
