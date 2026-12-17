"""Per-user macOS LaunchAgent integration."""

from __future__ import annotations

import os
import plistlib
import subprocess
from collections.abc import Sequence
from pathlib import Path
from xml.parsers.expat import ExpatError

from dafree.schedule.cron import CronError, parse_cron
from dafree.schedule.runner import (
    CommandRunner,
    InstalledTask,
    SchedulerError,
    checked,
    write_atomic,
)
from dafree.schedule.spec import ScheduleSpec, validate_schedule_name

_PREFIX = "io.github.Ahmed41022.diskanalyzerfree."
_EXPANSION_LIMIT = 1000
_KEYS = ("Minute", "Hour", "Day", "Month", "Weekday")


def launchd_plist(spec: ScheduleSpec, exe: Sequence[str]) -> bytes:
    """Build a LaunchAgent property list without registering it."""
    validate_schedule_name(spec.name)
    if spec.elevated:
        raise SchedulerError("A user LaunchAgent cannot run with elevated privileges.")
    if not exe or not exe[0] or any("\x00" in arg for arg in exe):
        raise SchedulerError("A valid executable argument list is required.")
    try:
        entries = parse_cron(spec.cron).expand(max_entries=_EXPANSION_LIMIT)
    except CronError as error:
        raise SchedulerError(str(error)) from error
    intervals: list[dict[str, int]] = []
    for entry in entries:
        # launchd matches Day and Weekday with OR when both are supplied.
        # A cron expression using their intersection cannot use that form.
        if entry[2] != -1 and entry[4] != -1:
            raise SchedulerError(
                "launchd cannot represent a day-of-month and weekday intersection."
            )
        intervals.append(
            {key: value for key, value in zip(_KEYS, entry, strict=True) if value != -1}
        )
    data = {
        "Label": _PREFIX + spec.name,
        "ProgramArguments": [*exe, "schedule", "run", "--", spec.name],
        "StartCalendarInterval": intervals,
    }
    try:
        return plistlib.dumps(data, fmt=plistlib.FMT_XML, sort_keys=True)
    except (ValueError, TypeError) as error:
        raise SchedulerError("The executable arguments cannot be encoded in a plist.") from error


class LaunchdScheduler:
    """Manage only the application's per-user LaunchAgents."""

    def __init__(
        self, runner: CommandRunner, *, directory: Path | None = None, uid: int | None = None
    ) -> None:
        self.runner = runner
        self.directory = (
            directory if directory is not None else Path.home() / "Library/LaunchAgents"
        )
        if uid is None:
            getuid = getattr(os, "getuid", None)
            if getuid is None:
                raise SchedulerError("launchd requires a macOS user ID.")
            uid = getuid()
        self.domain = f"gui/{uid}"

    def _path(self, name: str) -> Path:
        validate_schedule_name(name)
        return self.directory / f"{_PREFIX}{name}.plist"

    def _service(self, name: str) -> str:
        return f"{self.domain}/{_PREFIX}{name}"

    def _read_owned(self, path: Path, name: str) -> bytes:
        if path.is_symlink():
            raise SchedulerError("Refusing to manage a symbolic link as a LaunchAgent.")
        raw = path.read_bytes()
        try:
            data = plistlib.loads(raw)
        except (ValueError, ExpatError) as error:
            raise SchedulerError("The existing LaunchAgent is invalid.") from error
        if not isinstance(data, dict) or data.get("Label") != _PREFIX + name:
            raise SchedulerError("The existing LaunchAgent has an unexpected label.")
        return raw

    def _loaded(self, name: str) -> bool:
        try:
            result = self.runner.run(["launchctl", "print", self._service(name)])
        except (OSError, subprocess.TimeoutExpired) as error:
            raise SchedulerError(f"Could not inspect the LaunchAgent: {error}") from error
        if result.returncode == 0:
            return True
        if result.returncode in (3, 113) or "could not find service" in result.stderr.lower():
            return False
        raise SchedulerError(result.stderr or "Could not inspect the LaunchAgent.")

    def _bootstrap(self, path: Path) -> None:
        checked(self.runner, ["launchctl", "bootstrap", self.domain, str(path)])

    def _bootout(self, name: str) -> None:
        checked(self.runner, ["launchctl", "bootout", self._service(name)])

    def install(self, spec: ScheduleSpec, exe: Sequence[str]) -> None:
        content = launchd_plist(spec, exe)
        path = self._path(spec.name)
        old = self._read_owned(path, spec.name) if path.exists() or path.is_symlink() else None
        loaded = self._loaded(spec.name)
        if loaded and old is None:
            raise SchedulerError("The loaded LaunchAgent has no owned property list.")
        if loaded:
            self._bootout(spec.name)
        written = False
        try:
            write_atomic(path, content)
            written = True
            self._bootstrap(path)
        except (OSError, SchedulerError) as error:
            try:
                if written:
                    if old is None:
                        path.unlink(missing_ok=True)
                    else:
                        write_atomic(path, old)
                if loaded:
                    self._bootstrap(path)
            except (OSError, SchedulerError) as restore_error:
                raise SchedulerError(
                    f"LaunchAgent registration failed and restoration failed: {restore_error}"
                ) from error
            raise

    def remove(self, name: str) -> None:
        path = self._path(name)
        if not path.exists() and not path.is_symlink():
            return
        self._read_owned(path, name)
        loaded = self._loaded(name)
        if loaded:
            self._bootout(name)
        try:
            path.unlink()
        except OSError as error:
            if loaded:
                try:
                    self._bootstrap(path)
                except SchedulerError as restore_error:
                    raise SchedulerError(
                        f"LaunchAgent removal failed and restoration failed: {restore_error}"
                    ) from error
            raise

    def list(self) -> list[InstalledTask]:
        names: list[str] = []
        for path in self.directory.glob(f"{_PREFIX}*.plist"):
            name = path.name[len(_PREFIX) : -len(".plist")]
            try:
                validate_schedule_name(name)
                self._read_owned(path, name)
            except (ValueError, SchedulerError, OSError):
                continue
            names.append(name)
        return [InstalledTask(name=name, backend="launchd") for name in sorted(names)]
