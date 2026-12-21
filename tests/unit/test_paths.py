"""Portable storage uses executable-adjacent paths in owned temporary directories."""

import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from dafree.paths import AppPaths, active_paths, detect, using_paths
from tests.testkit import Dir, File, Fixture, Junction, Symlink


@pytest.fixture
def launcher(tmp_path: Path) -> Path:
    program = tmp_path / "portable installation" / "dafree.exe"
    program.parent.mkdir()
    program.touch()
    return program


def test_detect_portable_by_marker(launcher: Path, tmp_path: Path) -> None:
    marker = launcher.with_name("portable.txt")
    marker.touch()
    fallback = tmp_path / "fallback"
    selected = detect(launcher, env={"DAFREE_CONFIG_DIR": str(fallback)})
    data = launcher.parent.resolve() / "data"
    assert selected == AppPaths(data, data, data / "logs", data / "snapshots", portable=True)
    assert set(launcher.parent.iterdir()) == {launcher, marker}
    assert not fallback.exists()


def test_detect_portable_by_flag(launcher: Path) -> None:
    selected = detect(launcher, cli_flag=True, env={})
    assert selected.portable
    assert selected.config == launcher.parent.resolve() / "data"


def test_detect_portable_by_environment(launcher: Path) -> None:
    selected = detect(launcher, env={"DAFREE_PORTABLE": "1"})
    assert selected.portable
    assert not selected.data.exists()


@pytest.mark.parametrize("frozen", [False, True])
def test_default_launcher_uses_the_entry_point_or_frozen_executable(
    launcher: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, frozen: bool
) -> None:
    other = tmp_path / "other" / "python.exe"
    monkeypatch.setattr(sys, "frozen", frozen, raising=False)
    monkeypatch.setattr(sys, "executable", str(launcher if frozen else other))
    monkeypatch.setattr(sys, "argv", [str(other if frozen else launcher)])
    launcher.with_name("portable.txt").touch()
    assert detect(env={}).data == launcher.parent.resolve() / "data"


def test_unwritable_dir_falls_back(launcher: Path, tmp_path: Path) -> None:
    directory = launcher.parent
    fallback = tmp_path / "fallback"
    messages: list[str] = []
    if sys.platform == "win32":
        tool = Path(os.environ["SYSTEMROOT"]) / "System32" / "icacls.exe"
        # S-1-1-0 is Everyone. Deny adding files and directories only.
        with_args = [str(tool), str(directory)]
        subprocess.run(  # noqa: S603 -- Restrict additions in the test directory only.
            [*with_args, "/deny", "*S-1-1-0:(WD,AD)"], check=True, capture_output=True
        )
    else:
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            pytest.skip("POSIX mode bits cannot deny writes to root")
        directory.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        selected = detect(
            launcher,
            cli_flag=True,
            env={"DAFREE_CONFIG_DIR": str(fallback)},
            warn=messages.append,
        )
    finally:
        if sys.platform == "win32":
            subprocess.run(  # noqa: S603 -- Restore the temporary directory ACL.
                [*with_args, "/remove:d", "*S-1-1-0"], check=True, capture_output=True
            )
        else:
            directory.chmod(stat.S_IRWXU)
    assert not selected.portable
    assert selected.config == fallback
    assert len(messages) == 1
    assert not fallback.exists()
    assert list(directory.iterdir()) == [launcher]


def test_linked_data_falls_back(tmp_path: Path) -> None:
    link = (
        Junction("data", "target") if sys.platform == "win32" else Symlink("data", "target", True)
    )
    spec = Dir("app", (File("dafree.exe"), Dir("target"), link))
    with Fixture.create(spec, tmp_path) as fixture:
        fixture.caps.require("junction" if sys.platform == "win32" else "symlink")
        messages: list[str] = []
        selected = detect(
            fixture.root / "dafree.exe",
            cli_flag=True,
            env={"DAFREE_CONFIG_DIR": str(tmp_path / "fallback")},
            warn=messages.append,
        )
        assert not selected.portable
        assert len(messages) == 1
        assert list((fixture.root / "target").iterdir()) == []


def test_macos_app_bundle_falls_back(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "darwin")
    program = tmp_path / "DiskAnalyzerFree.app" / "Contents" / "MacOS" / "DiskAnalyzerFree"
    program.parent.mkdir(parents=True)
    program.touch()
    with pytest.warns(UserWarning, match="macOS app bundles"):
        paths = detect(
            program, cli_flag=True, env={"DAFREE_CONFIG_DIR": str(tmp_path / "fallback")}
        )
    assert not paths.portable
    assert not (program.parent / "data").exists()


def test_portable_session_binding(launcher: Path, tmp_path: Path) -> None:
    paths = detect(launcher, cli_flag=True, env={})
    assert active_paths() is None
    with using_paths(paths):
        assert detect() is paths
        override = tmp_path / "separate"
        assert detect(launcher, env={"DAFREE_CONFIG_DIR": str(override)}).config == override
    assert active_paths() is None
