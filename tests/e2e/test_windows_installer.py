"""Validate the optional installer PATH task on a disposable Windows runner."""

import os
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from time import monotonic, sleep

import pytest

from dafree.gui.updates import setup_options
from tools.dist.check_size import check_size


def _run_installer(executable: Path, options: Sequence[str]) -> None:
    result = subprocess.run(  # noqa: S603 -- The tested setup or temp directory uninstaller.
        [str(executable), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", *options],
        capture_output=True,
        check=False,
        timeout=120,
    )
    assert result.returncode == 0, (result.stdout, result.stderr)


def _wait_for_uninstall(log: Path) -> tuple[str, ...]:
    # Inno releases the launcher before its clone runs usPostUninstall.
    # Only the clone writes this log, and its finalizer writes the last line.
    deadline = monotonic() + 30
    events: tuple[str, ...] = ()
    while monotonic() < deadline:
        try:
            contents = log.read_text(encoding="utf-8-sig", errors="replace")
        except (FileNotFoundError, PermissionError):
            sleep(0.05)
            continue
        events = tuple(
            message
            for message in (
                "Removed all? Yes",
                "Removed all? No",
                "Could not remove the dafree PATH entry.",
            )
            if message in contents
        )
        if contents.rstrip().endswith("Log closed."):
            return events
        sleep(0.05)
    pytest.fail(f"Inno uninstaller log did not close after 30 seconds. Status: {events}")


def _disposable_setup() -> Path:
    """Return the built setup program, but only where installing it harms nobody."""
    supplied = os.environ.get("DAFREE_INNO_INSTALLER")
    if not supplied:
        pytest.skip("set DAFREE_INNO_INSTALLER on a disposable GitHub-hosted Windows runner")
    if sys.platform != "win32" or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
        pytest.fail("Installer execution requires a disposable GitHub-hosted Windows runner")
    return Path(supplied).resolve(strict=True)


def _wait_until(condition: Callable[[], bool], message: str) -> None:
    deadline = monotonic() + 60
    while not condition():
        if monotonic() > deadline:
            pytest.fail(message)
        sleep(0.1)


@pytest.mark.parametrize("add_path", [False, True])
def test_setup_path_task_preserves_existing_user_path(tmp_path: Path, *, add_path: bool) -> None:
    setup = _disposable_setup()

    import winreg  # noqa: PLC0415 -- Access only the ephemeral Windows runner's test account.

    app = tmp_path / "per-user install"
    baseline = r"%USERPROFILE%\existing-path"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
        try:
            original = winreg.QueryValueEx(key, "Path")
        except FileNotFoundError:
            original = None
        winreg.SetValueEx(key, "Path", 0, winreg.REG_EXPAND_SZ, baseline)
        try:
            uninstall_events: tuple[str, ...] = ()
            try:
                _run_installer(setup, [f"/DIR={app}", f"/TASKS={'addpath' if add_path else ''}"])
                assert (app / "DiskAnalyzerFree.exe").is_file()
                assert (app / "dafree.exe").is_file()
                expected = f"{baseline};{app}" if add_path else baseline
                assert winreg.QueryValueEx(key, "Path") == (expected, winreg.REG_EXPAND_SZ)
                print(f"Installed directory including uninstaller: {check_size(app):,} bytes")
            finally:
                uninstallers = list(app.glob("unins*.exe"))
                if uninstallers:
                    (uninstaller,) = uninstallers
                    log = tmp_path / "uninstall.log"
                    _run_installer(uninstaller, [f"/LOG={log}"])
                    uninstall_events = _wait_for_uninstall(log)
            restored = winreg.QueryValueEx(key, "Path")
            assert restored == (baseline, winreg.REG_EXPAND_SZ), uninstall_events
            assert not (app / "dafree.exe").exists(), uninstall_events
        finally:
            if original is None:
                winreg.DeleteValue(key, "Path")
            else:
                value, kind = original
                winreg.SetValueEx(key, "Path", 0, kind, value)


def test_update_waits_for_the_app_and_opens_it_again(tmp_path: Path) -> None:
    """The app starts this setup as its last step, while its own files are still in use."""
    setup = _disposable_setup()
    app, data = tmp_path / "updated app", tmp_path / "config" / "data"
    env = os.environ | {
        "DAFREE_CONFIG_DIR": str(tmp_path / "config"),
        "QT_QPA_PLATFORM": "offscreen",
    }

    def running() -> int:
        """Read the process ID from the lock of the running app."""
        for lock in data.glob("instance*.lock"):
            try:
                return int(lock.read_text(encoding="utf-8").split("\n", maxsplit=1)[0])
            except (OSError, ValueError):
                continue
        return 0

    _run_installer(setup, [f"/DIR={app}", "/TASKS="])
    try:
        launcher = app / "DiskAnalyzerFree.exe"
        with subprocess.Popen([str(launcher)], env=env) as first:  # noqa: S603 -- Built bundle.
            _wait_until(lambda: running() == first.pid, "The installed app did not start")
            launcher_time = launcher.stat().st_ctime_ns
            with subprocess.Popen(  # noqa: S603 -- The tested setup program.
                [str(setup), *setup_options(app, first.pid)], env=env
            ) as update:
                sleep(3)
                assert update.poll() is None
                assert first.poll() is None, "The setup closed the app instead of waiting"
                assert launcher.stat().st_ctime_ns == launcher_time
                first.kill()
                assert update.wait(timeout=120) == 0
        _wait_until(lambda: running() not in (0, first.pid), "The app did not open again")
        subprocess.run(  # noqa: S603 -- Only the app that this test opened.
            ["taskkill", "/F", "/PID", str(running())],  # noqa: S607 -- Windows runner tool.
            check=True,
            capture_output=True,
        )
    finally:
        (uninstaller,) = app.glob("unins*.exe")
        log = tmp_path / "uninstall.log"
        _run_installer(uninstaller, [f"/LOG={log}"])
        _wait_for_uninstall(log)
