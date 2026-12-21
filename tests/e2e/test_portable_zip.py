"""Exercise the packaged Windows GUI and its portable application directories."""

import json
import os
import subprocess
import time
from pathlib import Path
from zipfile import ZipFile

import platformdirs
import pytest

from dafree.paths import AppPaths, detect
from dafree.schedule.spec import ReportSpec, ScheduleSpec, save_schedule

pytestmark = [pytest.mark.gui, pytest.mark.skipif(os.name != "nt", reason="Windows portable ZIP")]


def _listing(root: Path) -> dict[str, tuple[int, int]]:
    """Read directory entries and detect file changes without touching their contents."""
    if not root.is_dir():
        return {}
    listing = {}
    for path in (root, *root.rglob("*")):
        info = path.lstat()
        listing[path.relative_to(root).as_posix()] = (info.st_size, info.st_mtime_ns)
    return listing


def _run(executable: Path, args: list[str], env: dict[str, str], cwd: Path) -> str:
    completed = subprocess.run(  # noqa: S603 -- Test-owned bundle and fixture.
        [str(executable), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        cwd=cwd,
        env=env,
        timeout=75,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    return completed.stdout


def _check_gui_startup(executable: Path, paths: AppPaths, env: dict[str, str], cwd: Path) -> None:
    """Wait for normal GUI startup to initialize logging and single-instance state."""
    with subprocess.Popen(  # noqa: S603 -- Test-owned bundle and runtime paths.
        [str(executable)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        cwd=cwd,
        env=env,
    ) as process:
        try:
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    stdout, stderr = process.communicate()
                    pytest.fail(f"Portable GUI exited during startup: {stdout!r} {stderr!r}")
                if any(paths.logs.glob("dafree-*.log")) and any(paths.data.glob("instance*.lock")):
                    return
                time.sleep(0.1)
            pytest.fail(
                "Portable GUI did not create logs and an instance lock beside the executable"
            )
        finally:
            if process.poll() is None:
                process.kill()
            process.communicate(timeout=5)


def test_portable_zip_writes_nothing_to_appdata(tmp_path: Path) -> None:
    archive = os.environ.get("DAFREE_PORTABLE_ZIP")
    if not archive:
        pytest.skip("DAFREE_PORTABLE_ZIP must name a built Windows portable ZIP")
    extracted = tmp_path / "extracted bundle"
    with ZipFile(archive) as portable:
        portable.extractall(extracted)
    executable = extracted / "DiskAnalyzerFree.exe"
    assert executable.is_file()
    assert (extracted / "portable.txt").is_file()
    assert (extracted / "licenses" / "LGPL-3.0.txt").is_file()
    data = extracted / "data"
    assert not data.exists()

    target = tmp_path / "scan target"
    appdata = tmp_path / "roaming"
    localappdata = tmp_path / "local"
    fallback = tmp_path / "fallback"
    runtime = tmp_path / "runtime"
    for path in (target, appdata, localappdata, fallback, runtime):
        path.mkdir()
    payload = b"portable ZIP smoke"
    (target / "sample-portable.bin").write_bytes(payload)

    env = os.environ.copy()
    env.pop("DAFREE_CONFIG_DIR", None)
    env.pop("DAFREE_PORTABLE", None)
    env.update(
        APPDATA=str(appdata),
        LOCALAPPDATA=str(localappdata),
        QT_QPA_PLATFORM="offscreen",
        TMPDIR=str(runtime),
        TMP=str(runtime),
        TEMP=str(runtime),
        PYTHONUTF8="1",
    )

    # Windows known folders can differ from the redirected environment variables.
    watched = {
        appdata,
        localappdata,
        fallback,
        Path(platformdirs.user_config_dir("disk-analyzer-free", appauthor=False)),
        Path(platformdirs.user_data_dir("disk-analyzer-free", appauthor=False)),
    }
    before = {path: _listing(path) for path in watched}

    expected = AppPaths(data, data, data / "logs", data / "snapshots", portable=True)
    assert detect(exe=executable, env=env) == expected
    self_test = _run(
        executable, ["--self-test", str(target), "--expect-size", str(len(payload))], env, tmp_path
    )
    assert json.loads(self_test) == {
        "ok": True,
        "name": target.name,
        "size": len(payload),
        "expected_size": len(payload),
        "error": None,
    }
    assert not data.exists()

    # Keep regressions isolated even if the running application misses the marker.
    env["DAFREE_CONFIG_DIR"] = str(fallback)
    assert detect(exe=executable, env=env) == expected
    _check_gui_startup(executable, expected, env, tmp_path)

    report = data / "scheduled.html"
    schedule = ScheduleSpec(
        "portable-smoke",
        "0 3 * * *",
        [str(target)],
        reports=[ReportSpec("html", str(report))],
        snapshot_dir=str(expected.snapshots),
    )
    save_schedule(schedule, expected)
    outcome = json.loads(_run(executable, ["schedule", "run", schedule.name], env, tmp_path))
    assert outcome["reports"] == [str(report)]
    assert "sample-portable.bin" in report.read_text(encoding="utf-8")
    assert Path(outcome["snapshot"]).parent == expected.snapshots
    assert Path(outcome["snapshot"]).is_file()
    assert {path: _listing(path) for path in watched} == before
