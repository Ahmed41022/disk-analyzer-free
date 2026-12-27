"""Test the macOS command-line installation flow without requesting privileges."""

import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path
from types import SimpleNamespace

import pytest

if find_spec("PySide6") is None:
    pytest.skip("PySide6 is not installed", allow_module_level=True)

from PySide6.QtWidgets import QMessageBox, QWidget

from dafree.gui import macos

pytestmark = pytest.mark.gui


@pytest.fixture
def cli_bundle(tmp_path: Path, monkeypatch) -> Path:
    """Make a private app bundle and simulate a frozen macOS launcher."""
    directory = tmp_path / "Disk Analyzer Free.app/Contents/MacOS"
    directory.mkdir(parents=True)
    gui, cli = directory / "DiskAnalyzerFree", directory / "dafree"
    gui.touch()
    cli.touch()
    monkeypatch.setattr(macos.sys, "platform", "darwin")
    monkeypatch.setattr(macos.sys, "frozen", True, raising=False)
    monkeypatch.setattr(macos.sys, "executable", str(gui))
    return cli.resolve()


def test_bundled_cli_only_for_frozen_app(cli_bundle: Path, monkeypatch) -> None:
    assert macos.bundled_cli() == cli_bundle
    cli_bundle.unlink()
    assert macos.bundled_cli() is None
    monkeypatch.setattr(macos.sys, "frozen", False)
    assert macos.bundled_cli() is None


def test_bundled_cli_rejects_symlink(cli_bundle: Path) -> None:
    target = cli_bundle.with_name("other")
    cli_bundle.rename(target)
    try:
        cli_bundle.symlink_to(target)
    except OSError:
        pytest.skip("Creating symlinks is unavailable")
    assert macos.bundled_cli() is None


@pytest.mark.parametrize(
    "path",
    [
        "/Volumes/Installer/App.app/Contents/MacOS/dafree",
        "/private/var/folders/x/AppTranslocation/y/App.app/Contents/MacOS/dafree",
    ],
)
def test_install_from_temporary_location_requires_moving_app(monkeypatch, qtbot, path: str) -> None:
    parent = QWidget()
    qtbot.addWidget(parent)
    warnings, calls = [], []
    monkeypatch.setattr(macos, "bundled_cli", lambda: Path(path))
    monkeypatch.setattr(macos.QMessageBox, "warning", lambda *args: warnings.append(args))
    monkeypatch.setattr(macos.subprocess, "run", lambda *args, **kwargs: calls.append(args))
    macos.install_command_line_tool(parent)
    assert len(warnings) == 1
    assert not calls


def test_install_requires_confirmation(cli_bundle: Path, monkeypatch, qtbot) -> None:
    parent = QWidget()
    qtbot.addWidget(parent)
    calls = []
    monkeypatch.setattr(macos.QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Cancel)
    monkeypatch.setattr(macos.subprocess, "run", lambda *args, **kwargs: calls.append(args))
    macos.install_command_line_tool(parent)
    assert calls == []


@pytest.mark.parametrize(
    ("returncode", "stderr", "warns"), [(0, "", False), (1, "(-128)", False), (1, "failed", True)]
)
def test_install_uses_osascript_with_separate_quoted_path(  # noqa: PLR0913, PLR0917
    cli_bundle: Path, monkeypatch, qtbot, returncode: int, stderr: str, warns: bool
) -> None:
    parent = QWidget()
    qtbot.addWidget(parent)
    calls, warnings = [], []
    monkeypatch.setattr(macos.QMessageBox, "question", lambda *_: QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(macos.QMessageBox, "warning", lambda *args: warnings.append(args))

    def run(args, **kwargs):
        calls.append((args, kwargs))
        return SimpleNamespace(returncode=returncode, stderr=stderr)

    monkeypatch.setattr(macos.subprocess, "run", run)
    macos.install_command_line_tool(parent)
    assert bool(warnings) is warns
    args, options = calls[0]
    assert args[:2] == ["/usr/bin/osascript", "-e"]
    assert args[3] == str(cli_bundle)
    assert "quoted form of sourcePath" in args[2]
    assert "with administrator privileges" in args[2]
    assert "[ -e /usr/local/bin/dafree ]" in args[2]
    assert "[ -L /usr/local/bin/dafree ]" in args[2]
    assert "for parent in /usr /usr/local /usr/local/bin" in args[2]
    assert r"if [ -L \"$parent\" ]" in args[2]
    assert r"/bin/mkdir \"$parent\"" in args[2]
    assert "/bin/ln -s -h " in args[2] and '" /usr/local/bin/"' in args[2]
    assert "ln -sf" not in args[2]
    assert "shell" not in options


@pytest.mark.skipif(sys.platform != "darwin", reason="AppleScript compiler requires macOS")
def test_install_applescript_compiles(tmp_path: Path) -> None:
    """Compile the script without running its administrator request."""
    output = tmp_path / "install.scpt"
    subprocess.run(  # noqa: S603 -- fixed compiler, test-owned output, no script execution.
        ["/usr/bin/osacompile", "-o", str(output), "-e", macos._INSTALL_SCRIPT],
        check=True,
        capture_output=True,
        text=True,
    )
    assert output.is_file()
