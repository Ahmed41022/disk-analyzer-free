"""Find results, keyboard navigation, and query errors through the main window."""

from pathlib import Path
from threading import Event

import pytest
from PySide6.QtCore import Qt
from pytestqt.qtbot import QtBot

from dafree import api
from dafree.api.testing import MockEntry, MockSpec, make_mock_backend
from dafree.gui.controllers.task_runner import TaskRunner
from dafree.gui.main_window import MainWindow
from dafree.gui.views.find_tab import FindTab
from dafree.settings import Settings


def test_find_tab_shows_results(qtbot: QtBot, tmp_path: Path) -> None:
    entries = [
        MockEntry(tmp_path, api.EntryKind.DIR),
        MockEntry(tmp_path / "match.txt", size=2048),
        MockEntry(tmp_path / "tiny.txt", size=1),
        MockEntry(tmp_path / "other.bin", size=1100),
    ]
    tree = api.scan(api.ScanRequest([tmp_path]), backend=make_mock_backend(MockSpec(entries))).tree
    window = MainWindow(volume_provider=lambda: [])

    def finish(widget: MainWindow) -> None:
        widget.close()
        qtbot.waitUntil(lambda: not widget.runner.busy, timeout=5000)

    qtbot.addWidget(window, before_close_func=finish)
    window.show()
    window._tree_ready(tree)
    window.show_tab("find")
    find = window._pages["find"]
    assert isinstance(find, FindTab)
    assert find.scope == tree.roots()[0]
    find.query.setText("type:file size>1KiB ext:txt")
    qtbot.waitUntil(lambda: find.model.rowCount() == 1)
    index = find.model.index(0, 0)
    assert index.data() == "match.txt"
    match = tree.find_path(tmp_path / "match.txt")
    assert find.model.node_at(0) == match
    find.query.setText("size>")
    qtbot.waitUntil(lambda: find.query.error_span == (5, 5))
    assert find.model.rowCount() == 1
    find.table.setCurrentIndex(index)
    with qtbot.waitSignal(find.nodeSelected, timeout=2000) as result:
        qtbot.keyClick(find.table, Qt.Key.Key_Return)
    assert result.args == [tree, match]
    assert window._tab_keys[window.tabs.currentIndex()] == "tree"


def test_new_query_cancels_and_replaces_in_flight_search(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    entries = [
        MockEntry(tmp_path, api.EntryKind.DIR),
        MockEntry(tmp_path / "discard.txt", size=99),
        MockEntry(tmp_path / "keep.bin", size=8),
    ]
    tree = api.scan(api.ScanRequest([tmp_path]), backend=make_mock_backend(MockSpec(entries))).tree
    runner = TaskRunner()
    tab = FindTab(Settings(), runner)
    entered, release = Event(), Event()
    tokens: list[api.CancelToken] = []
    native_find = api.find

    def delayed(
        tree: api.Tree,
        scope: int,
        spec: api.FilterSpec,
        limit: int,
        token: api.CancelToken,
    ) -> api.FindResult:
        tokens.append(token)
        if len(tokens) == 1:
            entered.set()
            assert release.wait(5)
            # Simulate an operation that had already finished when canceled.
            return native_find(tree, scope, spec, limit)
        return native_find(tree, scope, spec, limit, token)

    monkeypatch.setattr(api, "find", delayed)
    qtbot.addWidget(tab)
    tab.set_tree(tree)
    tab.query.setText("ext:txt")
    try:
        qtbot.waitUntil(entered.is_set)
        tab.query.setText("ext:bin")
        assert tokens[0].cancelled
    finally:
        release.set()
        qtbot.waitUntil(lambda: not runner.busy, timeout=5000)
    qtbot.waitUntil(lambda: tab.model.index(0, 0).data() == "keep.bin")
    assert [token.cancelled for token in tokens] == [True, False]
