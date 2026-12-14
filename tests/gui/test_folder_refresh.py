"""Refresh one live folder while keeping the tree's expansion and selection by path."""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

if os.environ.get("DAFREE_REQUIRE_GUI") != "1":
    pytest.importorskip("PySide6")

from PySide6.QtCore import QCoreApplication, QEvent, QItemSelectionModel

from dafree import api
from dafree.gui.main_window import MainWindow
from dafree.gui.views.tree_tab import TreeTab

pytestmark = pytest.mark.gui


@pytest.fixture
def window(qtbot: QtBot) -> Iterator[MainWindow]:
    view = MainWindow(volume_provider=lambda: [])

    def close(widget: MainWindow) -> None:
        widget.close()
        qtbot.waitUntil(lambda: not widget.controller.running and not widget.runner.busy)

    qtbot.addWidget(view, before_close_func=close)
    view.show()
    yield view
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def _find(tree: api.Tree, path: Path) -> int:
    node = tree.find_path(path)
    assert node is not None
    return node


def test_refresh_keeps_expanded_paths(qtbot: QtBot, window: MainWindow, tmp_path: Path) -> None:
    tmp_path = tmp_path.resolve()
    scope = tmp_path / "scope"
    kept = scope / "kept"
    changed_kind = scope / "swapped"
    sibling = tmp_path / "sibling"
    for folder in (kept, changed_kind, sibling):
        folder.mkdir(parents=True)
        (folder / "existing").touch()
    removed = scope / "before"
    removed.touch()
    window.start_scan(api.ScanRequest([tmp_path], threads=1))
    page = window._pages["tree"]
    assert isinstance(page, TreeTab)
    qtbot.waitUntil(
        lambda: (
            window._completed_tree is not None
            and page.tree is window._completed_tree
            and page.table is not None
            and not window.runner.busy
        ),
        timeout=10000,
    )
    original = window._completed_tree

    assert original is not None and page.table is not None
    model = page.table.tree_model
    for folder in (scope, kept, changed_kind, sibling):
        row = model.row_of(_find(original, folder))
        assert row is not None
        model.toggle(row)
    page.select_node(_find(original, scope))
    sibling_row = model.row_of(_find(original, sibling))
    assert sibling_row is not None
    page.table.selectionModel().select(
        model.index(sibling_row, 0),
        QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows,
    )
    assert window.refresh_selection.isEnabled()

    removed.unlink()
    (changed_kind / "existing").unlink()
    changed_kind.rmdir()
    changed_kind.write_bytes(b"now a file")
    added = kept / "added"
    added.write_bytes(b"fresh content")
    untouched = sibling / "outside refreshed folder"
    untouched.touch()
    window.refresh_selection.trigger()
    qtbot.waitUntil(lambda: page.tree is not original and not window.runner.busy, timeout=10000)

    updated = page.tree
    assert updated is not None and window._completed_tree is updated
    assert updated.find_path(removed) is None
    assert updated.find_path(untouched) is None
    assert original.find_path(removed) is not None
    assert updated.node(0).size == len(b"now a file") + len(b"fresh content")
    assert page.table is not None
    replacement = page.table.tree_model
    assert replacement.row_of(_find(updated, added)) is not None
    state = page.capture_state(updated)
    assert state is not None
    assert set(state.expanded) == {
        _find(updated, path) for path in (tmp_path, scope, kept, sibling)
    }
    assert state.focused == _find(updated, scope)
    assert set(state.selected) == {_find(updated, scope), _find(updated, sibling)}
