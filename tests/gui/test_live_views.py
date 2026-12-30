"""Views keep their place while a running scan replaces its tree every second."""

import os

# ruff: noqa: PLR2004 -- fixture counts and positions are the assertions here.
from collections.abc import Iterator
from importlib.util import find_spec
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

if find_spec("PySide6") is None:
    if os.environ.get("DAFREE_REQUIRE_GUI") == "1":
        pytest.fail("PySide6 is required when DAFREE_REQUIRE_GUI=1", pytrace=False)
    pytest.skip("PySide6 is not installed", allow_module_level=True)

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QRect
from PySide6.QtWidgets import QWidget

from dafree import api
from dafree.api.testing import MockEntry, MockSpec, make_mock_backend
from dafree.gui.main_window import MainWindow
from dafree.gui.views.charts_tab import ChartsTab
from dafree.gui.views.find_tab import FindTab
from dafree.gui.views.tree_tab import TreeTab

pytestmark = pytest.mark.gui
_VIEWS = ("tree", "treemap", "charts", "top", "types", "age", "empty", "find")


class _Watch(QObject):
    """Record the places a widget has been drawn or laid out at."""

    def __init__(self, widget: QWidget) -> None:
        super().__init__(widget)
        self.widget, self.places = widget, [widget.geometry()]
        widget.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() in (QEvent.Type.Move, QEvent.Type.Resize):
            self.places.append(QRect(self.widget.geometry()))
        return False


def _tree(root: Path, size: int) -> api.Tree:
    """The same items with new sizes, as consecutive results of one scan have."""
    entries = [MockEntry(root, api.EntryKind.DIR)]
    for index in range(40):
        folder = root / f"folder{index:02}"
        entries.append(MockEntry(folder, api.EntryKind.DIR))
        entries.append(MockEntry(folder / "sub", api.EntryKind.DIR))
        entries.append(MockEntry(folder / "sub" / "data.bin", size=(index + 1) * size, mtime=9))
    return api.scan(
        api.ScanRequest([root], threads=1), backend=make_mock_backend(MockSpec(entries))
    ).tree


@pytest.fixture
def window(qtbot: QtBot) -> Iterator[MainWindow]:
    """Show one window and delete it before the next test."""
    window = MainWindow(volume_provider=lambda: [])

    def finish(_widget: QWidget) -> None:
        window.close()
        qtbot.waitUntil(lambda: not window.controller.running and not window.runner.busy)

    qtbot.addWidget(window, before_close_func=finish)
    window.resize(1100, 600)
    window.show()
    yield window
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def _update(qtbot: QtBot, window: MainWindow, tree: api.Tree) -> None:
    window._tree_ready(tree)
    qtbot.waitUntil(lambda: not window.runner.busy)
    qtbot.wait(20)


def _content(window: MainWindow, key: str) -> QWidget:
    """Return the part below the message line, which is the part that would jump."""
    page = window._pages[key]
    layout = page.layout()
    assert layout is not None
    widgets = [layout.itemAt(index).widget() for index in range(layout.count())]
    return [widget for widget in widgets if widget is not None][-1]


@pytest.mark.parametrize("key", _VIEWS)
def test_a_new_tree_of_a_running_scan_moves_nothing(
    qtbot: QtBot, window: MainWindow, tmp_path: Path, key: str
) -> None:
    """A message above the content used to push it down and up again every second."""
    window.show_tab(key)
    _update(qtbot, window, _tree(tmp_path, 1000))
    content = _content(window, key)
    watch = _Watch(content)
    for size in (2000, 3000, 4000):
        _update(qtbot, window, _tree(tmp_path, size))
    assert set(map(QRect.getRect, watch.places)) == {content.geometry().getRect()}


def test_the_tree_keeps_open_folders_selection_and_scroll_position(
    qtbot: QtBot, window: MainWindow, tmp_path: Path
) -> None:
    """Reading a folder during a scan must not be interrupted by each new result."""
    window.show_tab("tree")
    first = _tree(tmp_path, 1000)
    _update(qtbot, window, first)
    page = window._pages["tree"]
    assert isinstance(page, TreeTab) and page.table is not None
    opened = first.find_path(tmp_path / "folder20")
    chosen = first.find_path(tmp_path / "folder20" / "sub")
    assert opened is not None and chosen is not None
    model = page.table.tree_model
    row = model.row_of(opened)
    assert row is not None
    model.toggle(row)
    row = model.row_of(chosen)
    assert row is not None
    page.table.setCurrentIndex(model.index(row, 0))
    page.table.verticalScrollBar().setValue(14)
    old = page.table
    _update(qtbot, window, _tree(tmp_path, 2000))
    assert page.table is not None and page.table is not old
    model = page.table.tree_model
    assert model.row_of(chosen) is not None
    assert model.node_at(page.table.currentIndex().row()) == chosen
    assert page.table.verticalScrollBar().value() == 14
    assert not page.message.isVisible()


def test_charts_keep_their_folder_and_values_until_new_ones_are_ready(
    qtbot: QtBot, window: MainWindow, tmp_path: Path
) -> None:
    """An empty chart between two results would flicker."""
    window.show_tab("charts")
    first = _tree(tmp_path, 1000)
    _update(qtbot, window, first)
    page = window._pages["charts"]
    assert isinstance(page, ChartsTab)
    folder = first.find_path(tmp_path / "folder20")
    assert folder is not None
    page.select_node(folder)
    qtbot.waitUntil(lambda: not window.runner.busy and bool(page.pie.slices))
    before = page.pie.slices
    window._tree_ready(_tree(tmp_path, 2000))
    assert page.pie.slices == before and page.scope == folder
    qtbot.waitUntil(lambda: page.pie.slices != before)
    assert page.scope == folder


def test_another_scan_starts_at_its_own_target(
    qtbot: QtBot, window: MainWindow, tmp_path: Path
) -> None:
    """The same number means another folder there, so nothing may be kept."""
    window.show_tab("charts")
    _update(qtbot, window, _tree(tmp_path / "first", 1000))
    page = window._pages["charts"]
    assert isinstance(page, ChartsTab)
    page.select_node(5)
    other = _tree(tmp_path / "second", 1000)
    _update(qtbot, window, other)
    assert page.scope == other.roots()[0]


def test_find_keeps_the_query_during_a_scan(
    qtbot: QtBot, window: MainWindow, tmp_path: Path
) -> None:
    """New results used to delete the text while it was being typed."""
    window.show_tab("find")
    _update(qtbot, window, _tree(tmp_path, 1000))
    page = window._pages["find"]
    assert isinstance(page, FindTab)
    page.query.setText("ext:bin")
    qtbot.waitUntil(lambda: page.model.rowCount() == 40)
    _update(qtbot, window, _tree(tmp_path, 2000))
    assert page.query.text() == "ext:bin" and page.model.rowCount() == 40
