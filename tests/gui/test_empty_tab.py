"""Expose verified empty folders and zero-byte files in the desktop tab."""

from pathlib import Path

from pytestqt.qtbot import QtBot

from dafree import api
from dafree.gui.main_window import MainWindow
from dafree.gui.views.empty_tab import EmptyTab


def test_empty_tab_lists_dirs(qtbot: QtBot, tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    (empty / "nested").mkdir(parents=True)
    metadata = tmp_path / "metadata"
    metadata.mkdir()
    (metadata / ".DS_Store").write_bytes(b"ignored")
    (tmp_path / "zero.txt").touch()
    (tmp_path / "nonzero.txt").write_bytes(b"x")
    tree = api.scan(api.ScanRequest([tmp_path])).tree
    window = MainWindow(volume_provider=lambda: [])

    def close(widget: MainWindow) -> None:
        widget.close()
        qtbot.waitUntil(lambda: not widget.runner.busy, timeout=5000)

    qtbot.addWidget(window, before_close_func=close)
    window.show()
    window._tree_ready(tree)
    window.show_tab("empty")
    tab = window._pages["empty"]
    assert isinstance(tab, EmptyTab)

    def names() -> set[str]:
        return {tab.model.index(row, 0).data() for row in range(tab.model.rowCount())}

    qtbot.waitUntil(lambda: names() == {"empty", "metadata", "zero.txt"})
    tab.all_levels.setChecked(True)
    qtbot.waitUntil(lambda: names() == {"empty", "metadata", "nested", "zero.txt"})
    tab.zero_files.setChecked(False)
    qtbot.waitUntil(lambda: names() == {"empty", "metadata", "nested"})
    scope = tree.find_path(empty)
    assert scope is not None
    tab.select_node(scope)
    qtbot.waitUntil(lambda: names() == {"empty", "nested"})
