"""Injectable operating-system command execution for schedule registration."""

from __future__ import annotations

import locale
import os
import subprocess
import sys
import tempfile
from codecs import BOM_UTF8, BOM_UTF16_BE, BOM_UTF16_LE
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from dafree.paths import AppPaths
from dafree.schedule.spec import ScheduleSpec

_COMMAND_TIMEOUT = 30
# Windows PowerShell can take more than 30 seconds to start on a busy computer.
_POWERSHELL_TIMEOUT = 120


class SchedulerError(RuntimeError):
    """An operating-system scheduler request could not be completed."""


@dataclass(frozen=True)
class CommandResult:
    """The exit status and captured text from a scheduler command."""

    returncode: int
    stdout: str = ""
    stderr: str = ""


class CommandRunner(Protocol):
    """Run an argument vector without opening a shell."""

    def run(self, argv: Sequence[str], *, input: str | None = None) -> CommandResult: ...


def _decode_command_output(data: bytes, encoding: str, errors: str) -> str:
    if data.startswith((BOM_UTF16_LE, BOM_UTF16_BE)):
        return data.decode("utf-16", errors)
    if data.startswith(b"<\0"):
        return data.decode("utf-16-le", errors)
    if data.startswith(b"\0<"):
        return data.decode("utf-16-be", errors)
    if data.startswith(BOM_UTF8):
        return data.decode("utf-8-sig", errors)
    return data.decode(encoding, errors)


class SubprocessRunner:
    """Execute scheduler commands with bounded waits and captured diagnostics."""

    def run(self, argv: Sequence[str], *, input: str | None = None) -> CommandResult:
        # Scheduler status and missing-crontab messages have stable English forms.
        environment = os.environ.copy()
        if argv[0] in {"crontab", "launchctl", "systemctl"}:
            environment["LC_ALL"] = "C"
        windows = sys.platform == "win32"
        native_console = windows and argv[0] in {"schtasks.exe", "whoami.exe"}
        encoding = "oem" if native_console else locale.getpreferredencoding(False)
        errors = "replace" if windows else "surrogateescape"
        completed = subprocess.run(  # noqa: S603 -- backend-selected tool and its argument vector.
            list(argv),
            input=None if input is None else input.encode(encoding, errors),
            capture_output=True,
            timeout=_POWERSHELL_TIMEOUT if argv[0] == "powershell.exe" else _COMMAND_TIMEOUT,
            check=False,
            env=environment,
        )
        return CommandResult(
            completed.returncode,
            _decode_command_output(completed.stdout, encoding, errors),
            _decode_command_output(completed.stderr, encoding, errors),
        )


@dataclass(frozen=True)
class InstalledTask:
    """The name and backend of one installed Disk Analyzer Free schedule."""

    name: str
    backend: str


class OsScheduler(Protocol):
    """Install, list, and remove schedules through one operating-system backend."""

    def install(self, spec: ScheduleSpec, exe: Sequence[str]) -> None: ...

    def remove(self, name: str) -> None: ...

    def list(self) -> list[InstalledTask]: ...


def checked(
    runner: CommandRunner, argv: Sequence[str], *, input: str | None = None
) -> CommandResult:
    """Run a command and turn tool errors into a scheduler error."""
    try:
        result = runner.run(argv, input=input)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise SchedulerError(f"Could not run {argv[0]}: {error}") from error
    if result.returncode:
        detail = result.stderr.strip() or result.stdout.strip() or f"exit {result.returncode}"
        raise SchedulerError(f"{argv[0]}: {detail}")
    return result


def write_atomic(path: Path, data: bytes) -> None:
    """Write a private sibling temporary file and replace the managed destination."""
    path.parent.mkdir(parents=True, exist_ok=True)
    pending: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            prefix=".dafree-", suffix=".tmp", dir=path.parent, delete=False
        ) as stream:
            pending = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        pending.replace(path)
        pending = None
    finally:
        if pending is not None:
            pending.unlink(missing_ok=True)


def _appimage(executable: Path) -> str | None:
    """Return the AppImage that contains the running executable, if there is one."""
    # A terminal inside another AppImage also passes these variables to its children.
    image, mount = os.environ.get("APPIMAGE"), os.environ.get("APPDIR")
    if not image or not mount or not executable.resolve().is_relative_to(Path(mount).resolve()):
        return None
    return image


def scheduled_executable(paths: AppPaths | None = None) -> list[str]:
    """Return the application launcher that the OS task should invoke."""
    current = Path(sys.executable)
    name = "dafree.exe" if sys.platform == "win32" else "dafree"
    portable_directory = paths.data.parent if paths is not None and paths.portable else None
    console = (portable_directory or current.parent) / name
    if getattr(sys, "frozen", False) and (image := _appimage(current)) is not None:
        # The mounted launcher disappears when the application exits.
        command = [image, "--cli"]
    elif getattr(sys, "frozen", False):
        command = [str(console if console.is_file() else current)]
    elif portable_directory is not None and console.is_file():
        command = [str(console)]
    else:
        if portable_directory is not None and current.parent.resolve() != portable_directory:
            raise SchedulerError(f"Could not find the portable CLI launcher at {console}")
        command = [sys.executable, "-m", "dafree"]
    if portable_directory is not None:
        command.append("--portable")
    return command


def default_scheduler(runner: CommandRunner | None = None) -> OsScheduler:
    """Select the native user scheduler, including the Linux crontab fallback."""
    command_runner = runner if runner is not None else SubprocessRunner()
    if sys.platform == "win32":
        from dafree.schedule.backends.windows import WindowsScheduler  # noqa: PLC0415

        return WindowsScheduler(command_runner)
    if sys.platform == "darwin":
        from dafree.schedule.backends.launchd import LaunchdScheduler  # noqa: PLC0415

        return LaunchdScheduler(command_runner)
    if sys.platform.startswith("linux"):
        from dafree.schedule.backends.crontab import CrontabScheduler  # noqa: PLC0415
        from dafree.schedule.backends.systemd import SystemdUserScheduler  # noqa: PLC0415

        systemd = SystemdUserScheduler(command_runner)
        return systemd if systemd.available() else CrontabScheduler(command_runner)
    raise SchedulerError(f"Scheduled scans are unsupported on {sys.platform}")
