"""Use the snapshot comparison tab with real saved and live scans."""

import os
from collections.abc import Iterator
from importlib.util import find_spec
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

if find_spec("PySide6") is None:
    if os.environ.get("DAFREE_REQUIRE_GUI") == "1":
        pytest.fail("PySide6 is required when DAFREE_REQUIRE_GUI=1", pytrace=False)
    pytest.skip("PySide6 is not installed", allow_module_level=True)

from PySide6.QtCore import Qt

from dafree import api
from dafree.gui.controllers.task_runner import TaskRunner
from dafree.gui.views.compare_tab import CompareTab
from dafree.settings import Settings

pytestmark = pytest.mark.gui


@pytest.fixture
def comparison(qtbot: QtBot, tmp_path: Path) -> Iterator[tuple[CompareTab, api.Tree]]:
    source = tmp_path / "source"
    source.mkdir()
    (source / "one").write_bytes(b"x")
    (source / "two").write_bytes(b"abc")
    baseline = tmp_path / "old.dafsnap"
    api.save_snapshot(api.scan(api.ScanRequest([source])).tree, baseline)
    (source / "one").write_bytes(b"abc")
    (source / "two").write_bytes(b"x")
    (source / "unchanged").touch()
    second = tmp_path / "new.dafsnap"
    new_tree = api.scan(api.ScanRequest([source])).tree
    api.save_snapshot(new_tree, second)
    runner = TaskRunner()
    tab = CompareTab(Settings(), runner)
    qtbot.addWidget(tab)
    tab.set_baseline(baseline)
    tab.set_snapshot(second)
    tab.show()
    yield tab, new_tree
    qtbot.waitUntil(lambda: not runner.busy, timeout=10_000)
    tab.clear()


def test_compare_shows_signed_deltas(qtbot: QtBot, comparison: tuple[CompareTab, api.Tree]) -> None:
    tab, _current = comparison
    with qtbot.waitSignal(tab.ready, timeout=10_000):
        qtbot.mouseClick(tab.compare_button, Qt.MouseButton.LeftButton)
    tab.table.setCurrentIndex(tab.model.index(0, 0))
    qtbot.keyClick(tab.table, Qt.Key.Key_Right)
    col = int(api.DiffSortKey.DELTA)
    assert str(tab.model.data(tab.model.index(1, col))).startswith("↑ +")
    assert str(tab.model.data(tab.model.index(2, col))).startswith("↓ -")
    assert tab.model.data(tab.model.index(1, col), Qt.ItemDataRole.ForegroundRole)
    assert tab.model.data(tab.model.index(2, col), Qt.ItemDataRole.ForegroundRole)
    tab.model.sort(col, Qt.SortOrder.AscendingOrder)
    assert str(tab.model.data(tab.model.index(1, 0))).endswith("two")


def test_status_filter(qtbot: QtBot, comparison: tuple[CompareTab, api.Tree]) -> None:
    tab, current = comparison
    tab.set_current(current)
    qtbot.mouseClick(tab.use_current, Qt.MouseButton.LeftButton)
    with qtbot.waitSignal(tab.ready, timeout=10_000):
        qtbot.mouseClick(tab.compare_button, Qt.MouseButton.LeftButton)
    assert tab.model.set_expanded(0, True)
    tab.status.setCurrentIndex(tab.status.findText("Grown"))
    context_and_match = 2
    assert tab.model.rowCount() == context_and_match
    row = tab.model.row(1)
    assert row is not None and row.status is api.DiffStatus.GROWN
    assert row.name == "one"
    tab.minimum.setText("3 B")
    with qtbot.waitSignal(tab.ready, timeout=10_000):
        qtbot.mouseClick(tab.compare_button, Qt.MouseButton.LeftButton)
    assert tab.model.rowCount() == 0
