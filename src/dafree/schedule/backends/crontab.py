"""Manage tagged entries in the current user's crontab."""

from __future__ import annotations

import re
import shlex
import subprocess
from collections.abc import Sequence

from dafree.schedule.cron import CronError, parse_cron
from dafree.schedule.runner import CommandRunner, InstalledTask, SchedulerError, checked
from dafree.schedule.spec import ScheduleSpec, validate_schedule_name

_TAG = re.compile(r"[ \t]+# dafree:([a-z0-9-]{1,40})[ \t]*$")
_NO_CRONTAB = re.compile(r"(?:crontab:[ \t]*)?no crontab for [^\r\n]+", re.IGNORECASE)
_CRON_FIELDS_AND_COMMAND = 6


def _name(line: str) -> str | None:
    match = _TAG.search(line.rstrip("\r\n"))
    if match is None:
        return None
    # A comment or environment assignment may mention the same tag.
    parts = line[: match.start()].split(maxsplit=5)
    if len(parts) != _CRON_FIELDS_AND_COMMAND:
        return None
    try:
        parse_cron(" ".join(parts[:5]))
    except CronError:
        return None
    return match.group(1)


def _quote_argument(arg: str) -> str:
    if any(char in arg for char in "\x00\r\n"):
        raise ValueError("crontab arguments cannot contain NUL or newlines")
    # Cron removes the escape before each percent before invoking the shell.
    # Quote segments separately so a preceding backslash cannot escape it.
    return r"\%".join(shlex.quote(part) for part in arg.split("%"))


def _entry(spec: ScheduleSpec, exe: Sequence[str]) -> str:
    validate_schedule_name(spec.name)
    if spec.elevated:
        raise SchedulerError("User crontab cannot run elevated schedules")
    parse_cron(spec.cron)
    if not exe or not exe[0]:
        raise ValueError("a command is required")
    command = " ".join(_quote_argument(arg) for arg in (*exe, "schedule", "run", "--", spec.name))
    cron = " ".join(spec.cron.split())
    return f"{cron} {command} # dafree:{spec.name}\n"


class CrontabScheduler:
    """Install, replace and remove only entries carrying the matching tag."""

    def __init__(self, runner: CommandRunner) -> None:
        self.runner = runner

    def _read(self) -> str:
        try:
            result = self.runner.run(["crontab", "-l"])
        except (OSError, subprocess.TimeoutExpired) as error:
            raise SchedulerError(f"Could not read the user crontab: {error}") from error
        if result.returncode == 0:
            return result.stdout
        if (
            result.returncode == 1
            and not result.stdout
            and _NO_CRONTAB.fullmatch(result.stderr.strip())
        ):
            return ""
        raise SchedulerError(result.stderr.strip() or "Unable to read the user crontab")

    def _write(self, content: str) -> None:
        checked(self.runner, ["crontab", "-"], input=content)

    def install(self, spec: ScheduleSpec, exe: Sequence[str]) -> None:
        """Replace this schedule's entries while preserving all other lines."""
        entry = _entry(spec, exe)
        old = self._read()
        lines = [line for line in old.splitlines(keepends=True) if _name(line) != spec.name]
        content = "".join(lines)
        if content and not content.endswith("\n"):
            content += "\n"
        content += entry
        if content != old:
            self._write(content)

    def remove(self, name: str) -> None:
        """Remove the exact schedule tag, if present."""
        validate_schedule_name(name)
        old = self._read()
        content = "".join(line for line in old.splitlines(keepends=True) if _name(line) != name)
        if content != old:
            self._write(content)

    def list(self) -> list[InstalledTask]:
        """List unique tagged schedules."""
        names = {_name(line) for line in self._read().splitlines()}
        return [
            InstalledTask(name, "crontab") for name in sorted(n for n in names if n is not None)
        ]
