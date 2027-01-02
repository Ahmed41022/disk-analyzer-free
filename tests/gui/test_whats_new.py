"""After an update, the app lists the changes once."""

# ruff: noqa: PLR2004 -- fixed sizes of the window and its lists.

import os
import re
import sys
from collections.abc import Callable
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from pytestqt.qtbot import QtBot

if find_spec("PySide6") is None:
    if os.environ.get("DAFREE_REQUIRE_GUI") == "1":
        pytest.fail("PySide6 is required when DAFREE_REQUIRE_GUI=1", pytrace=False)
    pytest.skip("PySide6 is not installed", allow_module_level=True)

from PySide6.QtCore import QDir, QTimer
from PySide6.QtWidgets import QApplication

from dafree.gui import app as bootstrap
from dafree.gui.dialogs import whats_new
from dafree.gui.dialogs.whats_new import WhatsNewDialog, changes, take_previous_version
from dafree.gui.main_window import MainWindow
from dafree.paths import AppPaths

pytestmark = pytest.mark.gui

CHANGELOG = """# Changelog

## [Unreleased]

- Not released.

## [1.3.0] - 2027-03-01

### Added

- **Third** change.

## [1.2.0] - 2027-02-01

- Second change.

## [1.1.0] - 2027-01-01

- First change.
"""


@pytest.fixture
def paths(tmp_path: Path) -> AppPaths:
    (tmp_path / "data").mkdir()
    return AppPaths(tmp_path, tmp_path / "data", tmp_path / "logs", tmp_path / "snaps", False)


@pytest.fixture
def packaged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Run as version 1.3.0 of a packaged app."""
    (tmp_path / "CHANGELOG.md").write_text(CHANGELOG, encoding="utf-8")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    monkeypatch.setattr(whats_new, "__version__", "1.3.0")
    monkeypatch.setattr(changes, "__defaults__", ("1.3.0",))


@pytest.mark.parametrize(
    "previous,expected",
    [
        ("1.2.0", ["Third"]),
        ("1.1.0", ["1.3.0", "Third", "1.2.0", "Second"]),
        ("1.0.0", ["1.3.0", "Third", "1.2.0", "Second", "1.1.0", "First"]),
        (None, ["Third"]),
    ],
)
def test_changes_since_the_previous_version(previous: str | None, expected: list[str]) -> None:
    text = changes(CHANGELOG, previous, "1.3.0")
    words = [word for word in re.findall(r"[0-9.]{5}|First|Second|Third|Not", text)]
    assert words == expected


def test_no_changes_without_a_matching_section() -> None:
    assert not changes("", "1.0.0", "1.3.0")
    assert not changes(CHANGELOG, None, "9.9.9")


def test_the_changelog_of_this_project_has_the_current_version() -> None:
    """A release without its section would show nothing after the update."""
    root = Path(__file__).parents[2]
    match = re.search(r'(?m)^version = "(.+)"$', (root / "pyproject.toml").read_text("utf-8"))
    assert match is not None
    assert changes((root / "CHANGELOG.md").read_text(encoding="utf-8"), None, match[1])


@pytest.mark.parametrize(
    "note,used_before,expected",
    [
        (None, False, (False, None)),
        (None, True, (True, None)),
        ("1.1.0\n", True, (True, "1.1.0")),
        ("1.3.0\n", True, (False, "1.3.0")),
        ("1.4.0\n", True, (False, "1.4.0")),
        ("damaged", True, (True, None)),
    ],
)
@pytest.mark.usefixtures("packaged")
def test_an_update_is_noticed_once(
    paths: AppPaths, note: str | None, used_before: bool, expected: tuple[bool, str | None]
) -> None:
    if note is not None:
        (paths.data / "last-version.txt").write_text(note, encoding="utf-8")
    assert take_previous_version(paths, used_before=used_before) == expected
    assert take_previous_version(paths, used_before=True) == (False, "1.3.0")


@pytest.mark.usefixtures("packaged")
def test_an_unwritable_note_never_repeats_the_list(paths: AppPaths) -> None:
    (paths.data / "last-version.txt").mkdir()
    assert take_previous_version(paths, used_before=True) == (False, None)


@pytest.fixture
def start(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, qapp: QApplication) -> Callable:
    """Start the app and return the text of the list, if it opened."""
    monkeypatch.setenv("DAFREE_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setattr(QTimer, "singleShot", lambda *args: None)

    def run(*arguments: str) -> str | None:
        windows: list[MainWindow] = []
        seen: list[str] = []

        def create(**kwargs: object) -> MainWindow:
            windows.append(MainWindow(**kwargs, volume_provider=lambda: []))
            return windows[0]

        def event_loop() -> int:
            dialog = windows[0].findChild(WhatsNewDialog)
            if dialog is not None:
                assert dialog.isVisible()
                seen.append(dialog.text.toPlainText())
                dialog.reject()
            for other in windows[0].findChildren(bootstrap.QMessageBox):
                other.close()
            if windows[0]._scan_dialog is not None:
                windows[0]._scan_dialog.reject()
            return 0

        monkeypatch.setattr(bootstrap, "create_main_window", create)
        monkeypatch.setattr(QApplication, "exec", event_loop)
        with TemporaryDirectory(prefix="da-") as directory:
            monkeypatch.setattr(QDir, "tempPath", lambda: directory)
            assert bootstrap.main(list(arguments)) == 0
        return seen[0] if seen else None

    return run


@pytest.mark.usefixtures("packaged")
def test_the_first_start_after_an_update_shows_the_changes(start: Callable, tmp_path: Path) -> None:
    """A new user sees no list, and launch targets keep it for the next start."""
    assert start() is None
    note = tmp_path / "config" / "data" / "last-version.txt"
    assert note.read_text(encoding="utf-8") == "1.3.0\n"
    note.write_text("1.1.0\n", encoding="utf-8")
    assert start(str(tmp_path)) is None
    text = start()
    assert text is not None and "Third change." in text and "Second change." in text
    assert "First" not in text and "Not released" not in text
    assert start() is None


@pytest.mark.usefixtures("packaged")
def test_users_of_older_versions_see_the_current_changes(start: Callable, tmp_path: Path) -> None:
    """Versions before 1.2 left only their settings behind."""
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "settings.json").write_text('{"version": 1}', encoding="utf-8")
    text = start()
    assert text is not None and "Third" in text and "Second" not in text


def test_the_window_fits_a_short_list_and_scrolls_a_long_one(qtbot: QtBot) -> None:
    heights = []
    for count in (1, 3, 60):
        dialog = WhatsNewDialog("\n".join(["- A change that someone may notice."] * count))
        qtbot.addWidget(dialog)
        dialog.show()
        heights.append(dialog.height())
        assert (dialog.text.verticalScrollBar().maximum() > 0) is (count == 60)
    assert heights[0] <= heights[1] < heights[2] < 500


def test_source_installations_have_no_list(start: Callable, tmp_path: Path) -> None:
    assert start() is None
    assert not (tmp_path / "config" / "data" / "last-version.txt").exists()


@pytest.mark.usefixtures("packaged")
def test_the_menu_opens_the_list_again(qtbot: QtBot) -> None:
    window = MainWindow(volume_provider=lambda: [])
    qtbot.addWidget(window)
    window.show()
    assert window.whats_new_action.isVisible()
    window.whats_new_action.trigger()
    dialog = window.findChild(WhatsNewDialog)
    assert dialog is not None and "Third change." in dialog.text.toPlainText()
    dialog.reject()


def test_the_menu_hides_the_list_without_a_changelog(qtbot: QtBot) -> None:
    window = MainWindow(volume_provider=lambda: [])
    qtbot.addWidget(window)
    assert not window.whats_new_action.isVisible()
