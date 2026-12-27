"""Validate the optional installer PATH task on a disposable Windows runner."""

import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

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
                    _run_installer(uninstaller, [])
            assert winreg.QueryValueEx(key, "Path") == (baseline, winreg.REG_EXPAND_SZ)
            assert not (app / "dafree.exe").exists()
        finally:
            if original is None:
                winreg.DeleteValue(key, "Path")
            else:
                value, kind = original
                winreg.SetValueEx(key, "Path", 0, kind, value)
