"""Windows Task Scheduler integration for named scans."""

from __future__ import annotations

import codecs
import csv
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from pathlib import Path

from dafree.schedule.cron import CronSet, parse_cron
from dafree.schedule.runner import CommandRunner, InstalledTask, SchedulerError, checked
from dafree.schedule.spec import ScheduleSpec, validate_schedule_name

_PREFIX = "\\DiskAnalyzerFree\\"
_NS = "http://schemas.microsoft.com/windows/2004/02/mit/task"
_MAX_TRIGGERS = 48
_MAX_TASK_XML = 1_000_000
_IDENTITY_COLUMNS = 2
_INVALID_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
_SID = re.compile(r"S-[0-9]+(?:-[0-9]+)+", re.ASCII | re.IGNORECASE)
_ENSURE_FOLDER = r"""
$ErrorActionPreference = 'Stop'
$service = New-Object -ComObject Schedule.Service
$service.Connect()
$root = $service.GetFolder('\')
$found = $false
foreach ($folder in $root.GetFolders(0)) {
    if ($folder.Name -ieq 'DiskAnalyzerFree') {
        $found = $true
        break
    }
}
if (-not $found) {
    try {
        $null = $root.CreateFolder('DiskAnalyzerFree', $null)
    } catch {
        # Another process may have created the folder after enumeration.
        $null = $service.GetFolder('\DiskAnalyzerFree')
    }
}
"""
_DAYS = ("Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday")
_MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)


def _xml_text(text: str) -> bool:
    return _INVALID_XML.search(text) is None


def _element(parent: ET.Element, tag: str, value: str | None = None) -> ET.Element:
    child = ET.SubElement(parent, tag)
    child.text = value
    return child


def _date_patterns(cron: CronSet) -> list[tuple[frozenset[int], frozenset[int], frozenset[int]]]:
    """Return (days of month, months, weekdays) for native calendar schedules."""
    _, _, dom, months, dow = cron.fields
    all_dom, all_dow = frozenset(range(1, 32)), frozenset(range(7))
    if cron.day_star or cron.weekday_star:
        if dom != all_dom and dow != all_dow:
            raise SchedulerError(
                "Windows cannot represent a day-of-month and weekday intersection."
            )
        return [(dom, months, dow)]
    if dom == all_dom or dow == all_dow:
        return [(all_dom, months, all_dow)]
    # Cron matches either restricted day field.
    return [(dom, months, all_dow), (all_dom, months, dow)]


def _time_groups(cron: CronSet) -> list[tuple[int, int, int]]:
    """Group consecutive wall times into arithmetic progressions within one day."""
    minutes, hours = cron.fields[:2]
    times = sorted(hour * 60 + minute for hour in hours for minute in minutes)
    groups: list[tuple[int, int, int]] = []
    i = 0
    while i < len(times):
        if i + 1 == len(times):
            groups.append((times[i], 0, 0))
            break
        step = times[i + 1] - times[i]
        end = i + 1
        while end + 1 < len(times) and times[end + 1] - times[end] == step:
            end += 1
        groups.append((times[i], step, times[end] - times[i]))
        i = end + 1
    return groups


def _calendar_trigger(
    parent: ET.Element,
    times: tuple[int, int, int],
    dates: tuple[frozenset[int], frozenset[int], frozenset[int]],
) -> None:
    start, step, duration = times
    dom, months, dow = dates
    trigger = _element(parent, "CalendarTrigger")
    hour, minute = divmod(start, 60)
    _element(trigger, "StartBoundary", f"2000-01-02T{hour:02}:{minute:02}:00")
    if duration:
        repetition = _element(trigger, "Repetition")
        _element(repetition, "Interval", f"PT{step}M")
        _element(repetition, "Duration", f"PT{duration}M")
        _element(repetition, "StopAtDurationEnd", "false")
    _date_schedule(trigger, dom, months, dow)


def _date_schedule(
    trigger: ET.Element, dom: frozenset[int], months: frozenset[int], dow: frozenset[int]
) -> None:
    all_dom, all_dow = frozenset(range(1, 32)), frozenset(range(7))
    if months == frozenset(range(1, 13)) and dom == all_dom:
        if dow == all_dow:
            schedule = _element(trigger, "ScheduleByDay")
            _element(schedule, "DaysInterval", "1")
        else:
            schedule = _element(trigger, "ScheduleByWeek")
            _element(schedule, "WeeksInterval", "1")
            days = _element(schedule, "DaysOfWeek")
            for day in sorted(dow):
                _element(days, _DAYS[day])
    else:
        _month_schedule(trigger, dom, months, dow)


def _month_schedule(
    trigger: ET.Element, dom: frozenset[int], months: frozenset[int], dow: frozenset[int]
) -> None:
    if dom == frozenset(range(1, 32)) and dow != frozenset(range(7)):
        schedule = _element(trigger, "ScheduleByMonthDayOfWeek")
        weeks = _element(schedule, "Weeks")
        for week in ("1", "2", "3", "4", "Last"):
            _element(weeks, "Week", week)
        days = _element(schedule, "DaysOfWeek")
        for day in sorted(dow):
            _element(days, _DAYS[day])
    else:
        schedule = _element(trigger, "ScheduleByMonth")
        days = _element(schedule, "DaysOfMonth")
        for day in sorted(dom):
            _element(days, "Day", str(day))
    month_list = _element(schedule, "Months")
    for month in sorted(months):
        _element(month_list, _MONTHS[month - 1])


def task_xml(spec: ScheduleSpec, exe: Sequence[str], user: str) -> bytes:
    """Build a UTF-16 LE Task Scheduler document without changing system state."""
    validate_schedule_name(spec.name)
    if not exe or not exe[0] or not all(_xml_text(arg) for arg in (*exe, user)):
        raise SchedulerError("A valid executable argument list is required.")
    cron = parse_cron(spec.cron)
    patterns, groups = _date_patterns(cron), _time_groups(cron)
    if len(patterns) * len(groups) > _MAX_TRIGGERS:
        raise SchedulerError("Windows permits 48 triggers per task. Use a simpler expression.")
    root = ET.Element("Task", {"version": "1.2", "xmlns": _NS})
    registration = _element(root, "RegistrationInfo")
    _element(registration, "Source", "Disk Analyzer Free")
    _element(registration, "Description", f"Disk Analyzer Free schedule {spec.name}")
    triggers = _element(root, "Triggers")
    for dates in patterns:
        for times in groups:
            _calendar_trigger(triggers, times, dates)
    principals = _element(root, "Principals")
    principal = ET.SubElement(principals, "Principal", {"id": "Author"})
    _element(principal, "UserId", user)
    _element(principal, "LogonType", "InteractiveToken")
    _element(principal, "RunLevel", "HighestAvailable" if spec.elevated else "LeastPrivilege")
    settings = _element(root, "Settings")
    _element(settings, "MultipleInstancesPolicy", "IgnoreNew")
    _element(settings, "DisallowStartIfOnBatteries", "false")
    _element(settings, "StopIfGoingOnBatteries", "false")
    _element(settings, "ExecutionTimeLimit", "PT0S")
    actions = ET.SubElement(root, "Actions", {"Context": "Author"})
    action = _element(actions, "Exec")
    _element(action, "Command", exe[0])
    _element(
        action, "Arguments", subprocess.list2cmdline([*exe[1:], "schedule", "run", "--", spec.name])
    )
    ET.indent(root)
    xml = '<?xml version="1.0" encoding="UTF-16"?>\n' + ET.tostring(root, encoding="unicode")
    return codecs.BOM_UTF16_LE + xml.encode("utf-16-le")


class WindowsScheduler:
    """Manage tasks under the application's dedicated Task Scheduler folder."""

    def __init__(self, runner: CommandRunner) -> None:
        self.runner = runner
        self._identity: tuple[str, str] | None = None

    def install(self, spec: ScheduleSpec, exe: Sequence[str]) -> None:
        validate_schedule_name(spec.name)
        _, sid = self._account()
        data = task_xml(spec, exe, sid)
        if spec.name in self._names() and not self._owned(spec.name):
            raise SchedulerError("The existing task does not belong to Disk Analyzer Free.")
        checked(
            self.runner,
            [
                "powershell.exe",
                "-NoLogo",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                _ENSURE_FOLDER,
            ],
        )
        path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".xml", delete=False) as stream:
                path = Path(stream.name)
                stream.write(data)
            checked(
                self.runner,
                ["schtasks.exe", "/Create", "/TN", _PREFIX + spec.name, "/XML", str(path), "/F"],
            )
        finally:
            if path is not None:
                path.unlink(missing_ok=True)

    def remove(self, name: str) -> None:
        validate_schedule_name(name)
        if name not in self._names():
            return
        if not self._owned(name):
            raise SchedulerError("The existing task does not belong to Disk Analyzer Free.")
        checked(self.runner, ["schtasks.exe", "/Delete", "/TN", _PREFIX + name, "/F"])

    def _names(self) -> set[str]:
        result = checked(self.runner, ["schtasks.exe", "/Query", "/FO", "CSV", "/NH"])
        names: set[str] = set()
        for row in csv.reader(result.stdout.splitlines()):
            if not row or not row[0].lower().startswith(_PREFIX.lower()):
                continue
            name = row[0][len(_PREFIX) :]
            if not name.isascii():
                continue
            name = name.lower()
            try:
                validate_schedule_name(name)
            except ValueError:
                continue
            names.add(name)
        return names

    def _owned(self, name: str) -> bool:
        result = checked(self.runner, ["schtasks.exe", "/Query", "/TN", _PREFIX + name, "/XML"])
        if len(result.stdout) > _MAX_TASK_XML or "<!DOCTYPE" in result.stdout.upper():
            raise SchedulerError("Could not inspect the existing task XML.")
        try:
            root = ET.fromstring(result.stdout.lstrip("\ufeff \r\n\t"))  # noqa: S314 -- size bounded, DTD rejected
        except ET.ParseError as error:
            raise SchedulerError("Could not inspect the existing task XML.") from error
        if root.findtext(f"{{{_NS}}}RegistrationInfo/{{{_NS}}}Source") != "Disk Analyzer Free":
            return False
        principal = root.findtext(f"{{{_NS}}}Principals/{{{_NS}}}Principal/{{{_NS}}}UserId")
        if not principal:
            return False
        account, sid = self._account()
        return principal.casefold() in (account.casefold(), sid.casefold())

    def _account(self) -> tuple[str, str]:
        """Resolve the current token's account and SID through the injected runner."""
        if self._identity is None:
            result = checked(self.runner, ["whoami.exe", "/User", "/FO", "CSV", "/NH"])
            rows = list(csv.reader(result.stdout.splitlines()))
            if (
                len(rows) != 1
                or len(rows[0]) != _IDENTITY_COLUMNS
                or not _SID.fullmatch(rows[0][1])
            ):
                raise SchedulerError("Could not determine the current Windows user SID.")
            self._identity = (rows[0][0], rows[0][1])
        return self._identity

    def list(self) -> list[InstalledTask]:
        return [
            InstalledTask(name=name, backend="windows")
            for name in sorted(self._names())
            if self._owned(name)
        ]
