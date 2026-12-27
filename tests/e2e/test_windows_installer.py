"""Validate the optional installer PATH task on a disposable Windows runner."""

import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from time import monotonic, sleep

import pytest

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


@pytest.mark.parametrize("add_path", [False, True])
def test_setup_path_task_preserves_existing_user_path(tmp_path: Path, *, add_path: bool) -> None:
    supplied = os.environ.get("DAFREE_INNO_INSTALLER")
    if not supplied:
        pytest.skip("set DAFREE_INNO_INSTALLER on a disposable GitHub-hosted Windows runner")
    if sys.platform != "win32" or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
        pytest.fail("Installer execution requires a disposable GitHub-hosted Windows runner")

    import winreg  # noqa: PLC0415 -- Access only the ephemeral Windows runner's test account.

    setup = Path(supplied).resolve(strict=True)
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
