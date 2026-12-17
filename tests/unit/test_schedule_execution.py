"""Scheduled execution publishes isolated snapshots and exclusive reports."""

from dataclasses import replace
from pathlib import Path

import pytest

from dafree import api
from dafree.paths import AppPaths
from dafree.schedule import execution
from dafree.schedule.alerts import GrowthAbove, TotalAbove
from dafree.schedule.spec import ReportSpec, ScheduleSpec, save_schedule
from dafree.settings import ScanOptionsModel


def _paths(root: Path) -> AppPaths:
    return AppPaths(root / "config", root / "data", root / "logs", root / "snapshots", False)


def _spec(root: Path, name: str = "daily") -> ScheduleSpec:
    target = root / "target"
    target.mkdir(exist_ok=True)
    return ScheduleSpec(
        name,
        "0 3 * * *",
        [str(target)],
        scan=ScanOptionsModel(threads=1),
        snapshot_dir=str(root / "snapshots"),
        keep_snapshots=2,
    )


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("C:\\", "c:\\"),
        ("\\\\?\\C:\\", "c:\\"),
        (r"\\?\C:\Scans\Daily", r"c:\scans\daily"),
        (r"\\Server\Share", "\\\\server\\share\\"),
        (r"\\?\UNC\Server\Share", "\\\\server\\share\\"),
        (r"\\?\UNC\Server\Share\Daily", r"\\server\share\daily"),
        ("\\\\?\\Volume{AABB}\\", "\\\\?\\volume{aabb}\\"),
        (r"\\?\GLOBALROOT\Device\HarddiskVolume1", r"\\?\globalroot\device\harddiskvolume1"),
        (r"\\.\C:\Scans", r"\\.\c:\scans"),
    ],
)
def test_windows_volume_path_key_preserves_path_identity(path: str, expected: str) -> None:
    assert execution._windows_volume_path_key(path) == expected


def test_run_writes_reports_and_snapshot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    paths = _paths(tmp_path)
    spec = _spec(tmp_path)
    (tmp_path / "target" / "data.bin").write_bytes(b"abc")
    spec.reports = [ReportSpec("json", str(tmp_path / "reports" / "{name}-{date}.json"))]
    spec.alerts = [TotalAbove(2)]
    save_schedule(spec, paths)
    notifications: list[int] = []

    def record_notify(
        _spec: ScheduleSpec, hits: list[execution.AlertHit], _reports: list[Path]
    ) -> None:
        notifications.append(len(hits))

    monkeypatch.setattr(execution, "notify", record_notify)
    outcome = execution.run_scheduled(spec.name, paths=paths)
    assert outcome.snapshot is not None and outcome.snapshot.is_file()
    assert api.load_snapshot(outcome.snapshot).node(0).size == len(b"abc")
    assert len(outcome.reports) == 1 and outcome.reports[0].is_file()
    assert [hit.value for hit in outcome.alerts] == [3]
    assert notifications == [1]
    assert outcome.issues == 0
    original = outcome.reports[0].read_bytes()
    with pytest.raises(FileExistsError):
        execution.run_scheduled(spec.name, paths=paths)
    assert outcome.reports[0].read_bytes() == original


def test_rotation_and_growth_are_scoped_to_schedule(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    spec = _spec(tmp_path, "daily")
    other = _spec(tmp_path, "daily--extra")
    spec.alerts = [GrowthAbove(1)]
    save_schedule(spec, paths)
    save_schedule(other, paths)
    data = tmp_path / "target" / "data.bin"
    data.write_bytes(b"a")
    other_snapshot = execution.run_scheduled(other.name, paths=paths).snapshot
    first = execution.run_scheduled(spec.name, paths=paths)
    assert not first.alerts
    directory = tmp_path / "snapshots"
    unrelated = directory / "manual.dafsnap"
    unrelated.write_bytes(b"unrelated")
    corrupt = directory / "dafree-daily--20200101T000000000000Z-0000000000000000.dafsnap"
    corrupt.write_bytes(b"corrupt")
    data.write_bytes(b"abc")
    second = execution.run_scheduled(spec.name, paths=paths)
    assert [hit.value for hit in second.alerts] == [2]
    data.write_bytes(b"abcd")
    third = execution.run_scheduled(spec.name, paths=paths)
    assert first.snapshot is not None and not first.snapshot.exists()
    assert second.snapshot is not None and second.snapshot.exists()
    assert third.snapshot is not None and third.snapshot.exists()
    assert other_snapshot is not None and other_snapshot.exists()
    assert unrelated.read_bytes() == b"unrelated"
    assert corrupt.read_bytes() == b"corrupt"


def test_zero_retention_uses_existing_baseline(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    spec = _spec(tmp_path)
    spec.alerts = [GrowthAbove(0)]
    save_schedule(spec, paths)
    data = tmp_path / "target" / "data.bin"
    data.write_bytes(b"a")
    first = execution.run_scheduled(spec.name, paths=paths)
    assert first.snapshot is not None
    spec.keep_snapshots = 0
    save_schedule(spec, paths)
    data.write_bytes(b"abc")
    second = execution.run_scheduled(spec.name, paths=paths)
    assert [hit.value for hit in second.alerts] == [2]
    assert second.snapshot is None and not first.snapshot.exists()
    assert not execution.run_scheduled(spec.name, paths=paths).alerts


def test_cancelled_scan_writes_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    paths = _paths(tmp_path)
    spec = _spec(tmp_path)
    spec.reports = [ReportSpec("html", str(tmp_path / "report.html"))]
    save_schedule(spec, paths)
    result = api.scan(api.ScanRequest(spec.targets))
    cancelled = replace(result, summary=replace(result.summary, cancelled=True))

    def cancelled_scan(_request: api.ScanRequest) -> api.ScanResult:
        return cancelled

    monkeypatch.setattr(execution.api, "scan", cancelled_scan)
    with pytest.raises(InterruptedError):
        execution.run_scheduled(spec.name, paths=paths)
    assert not (tmp_path / "snapshots").exists()
    assert not (tmp_path / "report.html").exists()
