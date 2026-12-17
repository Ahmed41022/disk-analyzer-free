"""Install scheduled scans as systemd user timers."""

from __future__ import annotations

import os
import stat
import subprocess
from collections.abc import Sequence
from pathlib import Path

from dafree.schedule.cron import parse_cron
from dafree.schedule.runner import (
    CommandRunner,
    InstalledTask,
    SchedulerError,
    checked,
    write_atomic,
)
from dafree.schedule.spec import ScheduleSpec, validate_schedule_name

_WEEKDAYS = ("Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat")
_SPACE_CODE = 0x20
_DELETE_CODE = 0x7F
_HEADER = b"# Managed by Disk Analyzer Free\n"


def _owned(path: Path) -> bool:
    if path.is_symlink() or not path.is_file():
        return False
    with path.open("rb") as stream:
        return stream.read(len(_HEADER)) == _HEADER


def _calendar(entry: tuple[int, int, int, int, int]) -> str:
    minute, hour, day, month, weekday = entry

    def field(value: int) -> str:
        return "*" if value == -1 else f"{value:02d}"

    prefix = "" if weekday == -1 else f"{_WEEKDAYS[weekday]} "
    return f"{prefix}*-{field(month)}-{field(day)} {field(hour)}:{field(minute)}:00"


def _quote_argument(arg: str) -> str:
    if "\x00" in arg:
        raise ValueError("command arguments cannot contain NUL")
    if arg == ";":
        return r"\;"
    # The command's ':' prefix disables environment substitution.
    # systemd still parses C escapes and percent specifiers.
    escaped = []
    for char in arg:
        if char == "\\":
            escaped.append("\\\\")
        elif char == '"':
            escaped.append('\\"')
        elif char == "%":
            escaped.append("%%")
        elif ord(char) < _SPACE_CODE or ord(char) == _DELETE_CODE:
            escaped.append(f"\\x{ord(char):02x}")
        else:
            escaped.append(char)
    return '"' + "".join(escaped) + '"'


def _units(spec: ScheduleSpec, exe: Sequence[str]) -> tuple[bytes, bytes]:
    validate_schedule_name(spec.name)
    if spec.elevated:
        raise SchedulerError("User systemd timers cannot run elevated schedules")
    if not exe or not exe[0]:
        raise ValueError("a command is required")
    entries = parse_cron(spec.cron).expand(max_entries=100)
    command = " ".join(_quote_argument(arg) for arg in (*exe, "schedule", "run", "--", spec.name))
    service = (
        "[Unit]\n"
        f"Description=Disk Analyzer Free scheduled scan {spec.name}\n\n"
        "[Service]\n"
        "Type=oneshot\n"
        f"ExecStart=:{command}\n"
    )
    timer = (
        "[Unit]\n"
        f"Description=Disk Analyzer Free timer {spec.name}\n\n"
        "[Timer]\n"
        + "".join(f"OnCalendar={_calendar(entry)}\n" for entry in entries)
        + "Persistent=true\n\n[Install]\nWantedBy=timers.target\n"
    )
    return _HEADER + service.encode(), _HEADER + timer.encode()


class SystemdUserScheduler:
    """Manage only the named Disk Analyzer Free user units."""

    def __init__(self, runner: CommandRunner, *, directory: Path | None = None) -> None:
        self.runner = runner
        config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        self.directory = directory if directory is not None else config / "systemd" / "user"

    def available(self) -> bool:
        """Return whether the user systemd manager responds."""
        try:
            return self.runner.run(["systemctl", "--user", "show-environment"]).returncode == 0
        except (OSError, SchedulerError, subprocess.TimeoutExpired):
            return False

    def _paths(self, name: str) -> tuple[Path, Path]:
        validate_schedule_name(name)
        return self.directory / f"dafree-{name}.service", self.directory / f"dafree-{name}.timer"

    def _ctl(self, *args: str) -> None:
        checked(self.runner, ["systemctl", "--user", *args])

    def _state(self, timer: str) -> tuple[bool, bool]:
        try:
            enabled = self.runner.run(["systemctl", "--user", "is-enabled", timer])
            active = self.runner.run(["systemctl", "--user", "is-active", timer])
        except (OSError, subprocess.TimeoutExpired) as error:
            raise SchedulerError(f"Cannot inspect timer state: {error}") from error
        enabled_state = enabled.stdout.strip()
        active_state = active.stdout.strip()
        if enabled_state not in {"enabled", "disabled", "not-found"}:
            raise SchedulerError(
                f"Cannot determine timer enablement: {enabled.stderr or enabled_state}"
            )
        if active_state not in {"active", "inactive", "failed", "unknown"}:
            raise SchedulerError(
                f"Cannot determine timer activity: {active.stderr or active_state}"
            )
        return enabled_state == "enabled", active_state == "active"

    @staticmethod
    def _snapshot(paths: tuple[Path, Path]) -> list[tuple[bytes, int] | None]:
        result: list[tuple[bytes, int] | None] = []
        for path in paths:
            if path.is_symlink() or (path.exists() and not _owned(path)):
                raise SchedulerError(f"Refusing to modify an unmanaged unit: {path}")
            if path.exists():
                result.append((path.read_bytes(), stat.S_IMODE(path.stat().st_mode)))
            else:
                result.append(None)
        return result

    def _checked_state(
        self, paths: tuple[Path, Path], snapshot: list[tuple[bytes, int] | None]
    ) -> tuple[bool, bool]:
        state = self._state(paths[1].name)
        if snapshot[1] is None and any(state):
            raise SchedulerError(f"Refusing to modify an unmanaged timer: {paths[1].name}")
        return state

    def _restore(
        self,
        paths: tuple[Path, Path],
        snapshot: list[tuple[bytes, int] | None],
        state: tuple[bool, bool],
    ) -> None:
        timer = paths[1].name
        enabled, active = state
        errors: list[str] = []

        def attempt(*args: str) -> None:
            try:
                self._ctl(*args)
            except SchedulerError as error:
                errors.append(str(error))

        try:
            current_enabled, current_active = self._state(timer)
            if current_active and not active:
                attempt("stop", timer)
            if current_enabled and not enabled:
                attempt("disable", timer)
        except (OSError, SchedulerError) as error:
            errors.append(str(error))
        for path, original in zip(paths, snapshot, strict=True):
            try:
                if original is None:
                    path.unlink(missing_ok=True)
                else:
                    data, mode = original
                    write_atomic(path, data)
                    path.chmod(mode)
            except OSError as error:
                errors.append(str(error))
        attempt("daemon-reload")
        if enabled:
            attempt("enable", timer)
        if active:
            attempt("restart", timer)
        if errors:
            raise SchedulerError("; ".join(errors))

    def install(self, spec: ScheduleSpec, exe: Sequence[str]) -> None:
        """Write the units and enable the timer, restoring prior state on failure."""
        units = _units(spec, exe)
        paths = self._paths(spec.name)
        snapshot = self._snapshot(paths)
        state = self._checked_state(paths, snapshot)
        self.directory.mkdir(parents=True, exist_ok=True)
        try:
            for path, data in zip(paths, units, strict=True):
                write_atomic(path, data)
            self._ctl("daemon-reload")
            self._ctl("enable", "--now", paths[1].name)
            # An already active timer needs a restart to pick up its new calendar.
            if state[1]:
                self._ctl("restart", paths[1].name)
        except (OSError, SchedulerError) as error:
            try:
                self._restore(paths, snapshot, state)
            except (OSError, SchedulerError) as rollback:
                raise SchedulerError(f"{error}; restoring timer failed: {rollback}") from error
            raise

    def remove(self, name: str) -> None:
        """Disable and remove a managed timer and service."""
        paths = self._paths(name)
        snapshot = self._snapshot(paths)
        state = self._checked_state(paths, snapshot)
        if all(item is None for item in snapshot):
            return
        try:
            self._ctl("disable", "--now", paths[1].name)
            for path in paths:
                path.unlink(missing_ok=True)
            self._ctl("daemon-reload")
        except (OSError, SchedulerError) as error:
            try:
                self._restore(paths, snapshot, state)
            except (OSError, SchedulerError) as rollback:
                raise SchedulerError(f"{error}; restoring timer failed: {rollback}") from error
            raise

    def list(self) -> list[InstalledTask]:
        """List locally installed managed timer files."""
        tasks = []
        for path in sorted(self.directory.glob("dafree-*.timer")):
            if not _owned(path):
                continue
            name = path.name.removeprefix("dafree-").removesuffix(".timer")
            try:
                validate_schedule_name(name)
            except ValueError:
                continue
            tasks.append(InstalledTask(name, "systemd"))
        return tasks
