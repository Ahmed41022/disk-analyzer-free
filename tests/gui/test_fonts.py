"""Fonts are read in small steps, because Qt otherwise reads all of them in one go."""

import os
from importlib.util import find_spec

import pytest
from pytestqt.qtbot import QtBot

if find_spec("PySide6") is None:
    if os.environ.get("DAFREE_REQUIRE_GUI") == "1":
        pytest.fail("PySide6 is required when DAFREE_REQUIRE_GUI=1", pytrace=False)
    pytest.skip("PySide6 is not installed", allow_module_level=True)

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QApplication

from dafree import api
from dafree.gui import app as bootstrap
from dafree.gui import fonts
from dafree.gui.main_window import MainWindow

pytestmark = pytest.mark.gui


class _Database:
    """Record which families were read."""

    def __init__(self) -> None:
        self.read: list[str] = []

    def families(self) -> list[str]:
        return ["First", "Second", "Third"]

    def styles(self, family: str) -> list[str]:
        self.read.append(family)
        return []


def test_fonts_are_read_one_at_a_time(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> None:
    """Each step reads one family, and the timer ends after the last one."""
    database, parent = _Database(), QObject()
    monkeypatch.setattr(fonts.sys, "platform", "win32")
    monkeypatch.setattr(fonts, "QFontDatabase", database)
    timer = fonts.preload_fonts(parent)
    assert timer is not None
    steps: list[int] = []
    timer.timeout.connect(lambda: steps.append(len(database.read)))
    with qtbot.waitSignal(timer.destroyed):
        assert not database.read
    assert database.read == ["First", "Second", "Third"]
    assert steps == [1, 2, 3, 3]


def test_other_systems_need_no_preloading(monkeypatch: pytest.MonkeyPatch) -> None:
    """Only Windows reads every family at once."""
    monkeypatch.setattr(fonts.sys, "platform", "linux")
    assert fonts.preload_fonts(QObject()) is None


def test_the_app_preloads_fonts_for_its_window(
    qapp: QApplication, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Starting the app begins with the fonts as soon as its window is open."""
    monkeypatch.setenv("DAFREE_CONFIG_DIR", str(tmp_path))
    window = MainWindow(volume_provider=lambda: [])
    seen: list[tuple[object, bool]] = []
    monkeypatch.setattr(bootstrap, "create_main_window", lambda **kwargs: window)
    monkeypatch.setattr(bootstrap, "preload_fonts", lambda w: seen.append((w, w.isVisible())))
    monkeypatch.setattr(QApplication, "exec", lambda: 0)
    assert bootstrap.main([]) == 0
    assert seen == [(window, True)]


@pytest.mark.parametrize("closing", [False, True])
def test_a_scan_waits_until_the_fonts_are_read(
    qtbot: QtBot, tmp_path, monkeypatch: pytest.MonkeyPatch, closing: bool
) -> None:
    """Reading fonts beside a scan can stop the window for over a second."""
    window = MainWindow(volume_provider=lambda: [])
    qtbot.addWidget(window)
    started: list[api.ScanRequest] = []
    monkeypatch.setattr(window.controller, "start", started.append)
    timer = QTimer(window)
    window.wait_for_fonts(timer)
    request = api.ScanRequest([tmp_path])
    window.start_scan(request)
    assert not started
    assert window.mode_label.text() == "Preparing scan…"
    window._closing = closing
    with qtbot.waitSignal(timer.destroyed):
        timer.deleteLater()
    assert started == ([] if closing else [request])
    window._closing = False
    window.start_scan(request)
    assert started[-1] is request
