"""Native scheduler serialization and registration using a fake command runner."""

# ruff: noqa: S314 -- All XML in this test is generated locally.

from __future__ import annotations

import codecs
import plistlib
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from pathlib import Path

import pytest

from dafree.schedule.backends.launchd import LaunchdScheduler, launchd_plist
from dafree.schedule.backends.windows import WindowsScheduler, task_xml
from dafree.schedule.runner import CommandResult, InstalledTask, SchedulerError
from dafree.schedule.spec import ScheduleSpec

_IDENTITY = CommandResult(0, '"DOMAIN\\user","S-1-5-21-123"\n')
_SID = "S-1-5-21-123"


class FakeRunner:
    def __init__(self, results: list[CommandResult]) -> None:
        self.results = iter(results)
        self.calls: list[list[str]] = []
        self.xml_paths: list[Path] = []
        self.xml_data: list[bytes] = []

    def run(self, argv: Sequence[str], *, input: str | None = None) -> CommandResult:
        self.calls.append(list(argv))
        if len(argv) > 1 and argv[1] == "/Create":
            path = Path(argv[5])
            self.xml_paths.append(path)
            self.xml_data.append(path.read_bytes())
        return next(self.results)


def spec(cron: str = "0 8 * * MON-FRI", *, elevated: bool = False) -> ScheduleSpec:
    return ScheduleSpec(name="daily", cron=cron, targets=["/example"], elevated=elevated)


def test_windows_xml_snapshot() -> None:
    raw = task_xml(spec(), [r"C:\Program Files\A&B\python.exe", "-m", "dafree"], r"DOMAIN\User")
    assert raw.startswith(codecs.BOM_UTF16_LE)
    text = raw.decode("utf-16")
    assert text.startswith('<?xml version="1.0" encoding="UTF-16"?>')
    assert "A&amp;B" in text
    ns = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
    root = ET.fromstring(text)
    assert root.findtext("t:Principals/t:Principal/t:RunLevel", namespaces=ns) == "LeastPrivilege"
    assert (
        root.findtext("t:Principals/t:Principal/t:LogonType", namespaces=ns) == "InteractiveToken"
    )
    assert (
        root.findtext("t:Actions/t:Exec/t:Command", namespaces=ns)
        == r"C:\Program Files\A&B\python.exe"
    )
    assert (
        root.findtext("t:Actions/t:Exec/t:Arguments", namespaces=ns)
        == "-m dafree schedule run -- daily"
    )
    trigger = root.find("t:Triggers/t:CalendarTrigger", ns)
    assert trigger is not None
    assert trigger.findtext("t:StartBoundary", namespaces=ns) == "2000-01-02T08:00:00"
    days = trigger.find("t:ScheduleByWeek/t:DaysOfWeek", ns)
    assert days is not None
    assert [node.tag.split("}")[-1] for node in days] == [
        "Monday",
        "Tuesday",
        "Wednesday",
        "Thursday",
        "Friday",
    ]


def test_windows_repetition_months_and_quoting() -> None:
    ns = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
    raw = task_xml(spec("*/5 * * * *", elevated=True), ["app.exe", "a b", 'x"y'], "user")
    root = ET.fromstring(raw)
    assert root.findtext("t:Principals/t:Principal/t:RunLevel", namespaces=ns) == "HighestAvailable"
    assert len(root.findall("t:Triggers/t:CalendarTrigger", ns)) == 1
    assert root.findtext(".//t:Repetition/t:Interval", namespaces=ns) == "PT5M"
    assert root.findtext(".//t:Repetition/t:Duration", namespaces=ns) == "PT1435M"
    assert root.findtext(".//t:Arguments", namespaces=ns) == '"a b" x\\"y schedule run -- daily'
    monthly = ET.fromstring(task_xml(spec("15 9 1,15 JAN,MAR *"), ["app"], "user"))
    assert [node.text for node in monthly.findall(".//t:DaysOfMonth/t:Day", ns)] == ["1", "15"]
    assert monthly.find(".//t:Months/t:January", ns) is not None
    assert monthly.find(".//t:Months/t:March", ns) is not None
    weekday = ET.fromstring(task_xml(spec("0 8 * JAN MON"), ["app"], "user"))
    assert weekday.find(".//t:ScheduleByMonthDayOfWeek/t:DaysOfWeek/t:Monday", ns) is not None


@pytest.mark.parametrize("cron", ["0 8 */2 * MON", "0 8 1 * */2"])
def test_native_rejects_day_intersection(cron: str) -> None:
    with pytest.raises(SchedulerError, match="intersection"):
        task_xml(spec(cron), ["app"], "user")
    with pytest.raises(SchedulerError, match="intersection"):
        launchd_plist(spec(cron), ["app"])


def test_windows_install_cleanup_and_ownership() -> None:
    runner = FakeRunner(
        [
            _IDENTITY,
            CommandResult(0),
            CommandResult(0),
            CommandResult(1, stderr="registration failed"),
        ]
    )
    scheduler = WindowsScheduler(runner)
    with pytest.raises(SchedulerError, match="registration failed"):
        scheduler.install(spec(), ["app"])
    assert runner.calls[0] == ["whoami.exe", "/User", "/FO", "CSV", "/NH"]
    assert runner.calls[1] == ["schtasks.exe", "/Query", "/FO", "CSV", "/NH"]
    assert runner.calls[2][:5] == [
        "powershell.exe",
        "-NoLogo",
        "-NoProfile",
        "-NonInteractive",
        "-Command",
    ]
    assert "CreateFolder('DiskAnalyzerFree', $null)" in runner.calls[2][5]
    assert runner.calls[3][1:5] == ["/Create", "/TN", r"\DiskAnalyzerFree\daily", "/XML"]
    assert runner.calls[3][-1] == "/F"
    assert runner.xml_data[0].startswith(codecs.BOM_UTF16_LE)
    assert not runner.xml_paths[0].exists()

    own = task_xml(spec(), ["app"], _SID).decode("utf-16")
    foreign = own.replace("Disk Analyzer Free</Source>", "Other</Source>")
    listing = (
        '"\\DiskAnalyzerFree\\daily","Ready"\n'
        '"\\DiskAnalyzerFree\\foreign","Ready"\n'
        '"\\Other\\daily","Ready"\n'
        '"\\DiskAnalyzerFree\\nested\\x","Ready"\n'
    )
    runner = FakeRunner(
        [CommandResult(0, listing), CommandResult(0, own), _IDENTITY, CommandResult(0, foreign)]
    )
    assert WindowsScheduler(runner).list() == [InstalledTask("daily", "windows")]
    daily = CommandResult(0, '"\\DiskAnalyzerFree\\daily","Ready"\n')
    runner = FakeRunner([daily, CommandResult(0, foreign)])
    with pytest.raises(SchedulerError, match="does not belong"):
        WindowsScheduler(runner).remove("daily")
    assert [call[1] for call in runner.calls] == ["/Query", "/Query"]
    runner = FakeRunner([daily, CommandResult(0, own), _IDENTITY, CommandResult(0)])
    WindowsScheduler(runner).remove("daily")
    assert runner.calls[-1] == ["schtasks.exe", "/Delete", "/TN", r"\DiskAnalyzerFree\daily", "/F"]


def test_windows_refuses_foreign_replacement_and_bad_names() -> None:
    foreign = (
        task_xml(spec(), ["app"], "user")
        .decode("utf-16")
        .replace("Disk Analyzer Free</Source>", "Other</Source>")
    )
    runner = FakeRunner(
        [
            _IDENTITY,
            CommandResult(0, '"\\DiskAnalyzerFree\\daily","Ready"\n'),
            CommandResult(0, foreign),
        ]
    )
    with pytest.raises(SchedulerError, match="does not belong"):
        WindowsScheduler(runner).install(spec(), ["app"])
    assert [call[1] for call in runner.calls] == ["/User", "/Query", "/Query"]
    with pytest.raises(ValueError):
        WindowsScheduler(FakeRunner([])).remove("../other")
    with pytest.raises(SchedulerError):
        task_xml(spec(), ["bad\x00app"], "user")


def test_windows_rejects_other_accounts_task_with_same_name() -> None:
    foreign = task_xml(spec(), ["app"], "S-1-5-21-456").decode("utf-16")
    listing = CommandResult(0, '"\\DiskAnalyzerFree\\daily","Ready"\n')
    runner = FakeRunner([listing, CommandResult(0, foreign), _IDENTITY])
    assert WindowsScheduler(runner).list() == []
    runner = FakeRunner([listing, CommandResult(0, foreign), _IDENTITY])
    with pytest.raises(SchedulerError, match="does not belong"):
        WindowsScheduler(runner).remove("daily")
    runner = FakeRunner([_IDENTITY, listing, CommandResult(0, foreign)])
    with pytest.raises(SchedulerError, match="does not belong"):
        WindowsScheduler(runner).install(spec(), ["app"])
    assert [call[1] for call in runner.calls] == ["/User", "/Query", "/Query"]


def test_windows_requires_valid_injected_identity() -> None:
    runner = FakeRunner([CommandResult(0, '"DOMAIN\\user","invalid"\n')])
    with pytest.raises(SchedulerError, match="user SID"):
        WindowsScheduler(runner).install(spec(), ["app"])
    assert runner.calls == [["whoami.exe", "/User", "/FO", "CSV", "/NH"]]


def test_windows_folder_failure_and_missing_remove() -> None:
    runner = FakeRunner([_IDENTITY, CommandResult(0), CommandResult(1, stderr="access denied")])
    with pytest.raises(SchedulerError, match="access denied"):
        WindowsScheduler(runner).install(spec(), ["app"])
    assert [call[0] for call in runner.calls] == ["whoami.exe", "schtasks.exe", "powershell.exe"]
    assert not runner.xml_paths
    runner = FakeRunner([CommandResult(0)])
    WindowsScheduler(runner).remove("daily")
    assert runner.calls == [["schtasks.exe", "/Query", "/FO", "CSV", "/NH"]]


def test_launchd_plist_snapshot() -> None:
    raw = launchd_plist(spec("15 9 1,15 JAN,MAR *"), ["/Applications/A&B/app", "-m", "dafree"])
    assert b"A&amp;B" in raw
    data = plistlib.loads(raw)
    assert data == {
        "Label": "io.github.Ahmed41022.diskanalyzerfree.daily",
        "ProgramArguments": [
            "/Applications/A&B/app",
            "-m",
            "dafree",
            "schedule",
            "run",
            "--",
            "daily",
        ],
        "StartCalendarInterval": [
            {"Minute": 15, "Hour": 9, "Day": 1, "Month": 1},
            {"Minute": 15, "Hour": 9, "Day": 1, "Month": 3},
            {"Minute": 15, "Hour": 9, "Day": 15, "Month": 1},
            {"Minute": 15, "Hour": 9, "Day": 15, "Month": 3},
        ],
    }
    assert plistlib.loads(launchd_plist(spec("* * * * *"), ["app"]))["StartCalendarInterval"] == [
        {}
    ]
    with pytest.raises(SchedulerError, match="elevated"):
        launchd_plist(spec(elevated=True), ["app"])
    with pytest.raises(SchedulerError, match="simpler"):
        launchd_plist(spec("0-58 0-22 * * *"), ["app"])


def test_launchd_install_remove_and_scope(tmp_path: Path) -> None:
    runner = FakeRunner(
        [CommandResult(113), CommandResult(0), CommandResult(0), CommandResult(0), CommandResult(0)]
    )
    scheduler = LaunchdScheduler(runner, directory=tmp_path, uid=123)
    scheduler.install(spec(), ["/app"])
    path = tmp_path / "io.github.Ahmed41022.diskanalyzerfree.daily.plist"
    assert path.exists()
    assert runner.calls[:2] == [
        ["launchctl", "print", "gui/123/io.github.Ahmed41022.diskanalyzerfree.daily"],
        ["launchctl", "bootstrap", "gui/123", str(path)],
    ]
    (tmp_path / "other.plist").write_bytes(b"unrelated")
    assert scheduler.list() == [InstalledTask("daily", "launchd")]
    scheduler.remove("daily")
    assert not path.exists()
    assert (tmp_path / "other.plist").exists()
    assert runner.calls[-1] == [
        "launchctl",
        "bootout",
        "gui/123/io.github.Ahmed41022.diskanalyzerfree.daily",
    ]


def test_launchd_restores_loaded_task_after_failure(tmp_path: Path) -> None:
    original = launchd_plist(spec("0 8 * * *"), ["/old"])
    path = tmp_path / "io.github.Ahmed41022.diskanalyzerfree.daily.plist"
    path.write_bytes(original)
    runner = FakeRunner(
        [
            CommandResult(0),
            CommandResult(0),
            CommandResult(1, stderr="bootstrap failed"),
            CommandResult(0),
        ]
    )
    scheduler = LaunchdScheduler(runner, directory=tmp_path, uid=42)
    with pytest.raises(SchedulerError, match="bootstrap failed"):
        scheduler.install(spec(), ["/new"])
    assert path.read_bytes() == original
    assert [call[1] for call in runner.calls] == ["print", "bootout", "bootstrap", "bootstrap"]
    assert runner.calls[-1] == ["launchctl", "bootstrap", "gui/42", str(path)]


def test_launchd_failed_new_install_and_foreign_file(tmp_path: Path) -> None:
    runner = FakeRunner([CommandResult(113), CommandResult(1, stderr="failed")])
    scheduler = LaunchdScheduler(runner, directory=tmp_path, uid=42)
    with pytest.raises(SchedulerError, match="failed"):
        scheduler.install(spec(), ["/app"])
    assert list(tmp_path.iterdir()) == []
    path = tmp_path / "io.github.Ahmed41022.diskanalyzerfree.daily.plist"
    path.write_bytes(plistlib.dumps({"Label": "other"}))
    assert scheduler.list() == []
    with pytest.raises(SchedulerError, match="unexpected label"):
        scheduler.remove("daily")
    assert path.exists()


def test_launchd_remove_missing_is_idempotent(tmp_path: Path) -> None:
    runner = FakeRunner([])
    LaunchdScheduler(runner, directory=tmp_path, uid=42).remove("daily")
    assert runner.calls == []


def test_launchd_restores_loaded_task_after_write_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = launchd_plist(spec(), ["/old"])
    path = tmp_path / "io.github.Ahmed41022.diskanalyzerfree.daily.plist"
    path.write_bytes(original)

    def fail_write(path: Path, data: bytes) -> None:
        raise PermissionError("read only")

    monkeypatch.setattr("dafree.schedule.backends.launchd.write_atomic", fail_write)
    runner = FakeRunner([CommandResult(0), CommandResult(0), CommandResult(0)])
    scheduler = LaunchdScheduler(runner, directory=tmp_path, uid=42)
    with pytest.raises(PermissionError, match="read only"):
        scheduler.install(spec(), ["/new"])
    assert path.read_bytes() == original
    assert [call[1] for call in runner.calls] == ["print", "bootout", "bootstrap"]
