"""Exercise the shared desktop menu and native plan confirmation route."""

import os
from collections.abc import Iterator
from pathlib import Path
from threading import Event

import pytest
from pytestqt.qtbot import QtBot

if os.environ.get("DAFREE_REQUIRE_GUI") != "1":
    pytest.importorskip("PySide6")

from PySide6.QtCore import QCoreApplication, QEvent, QItemSelectionModel, QPoint
from PySide6.QtWidgets import QDialog, QMessageBox

from dafree import actions, api
from dafree.actions import shell
from dafree.actions.plan import PlanRegistry
from dafree.api.types import NodeFlags
from dafree.gui.dialogs.delete_dialog import DeleteDialog
from dafree.gui.dialogs.move_dialog import MoveDialog
from dafree.gui.main_window import MainWindow
from dafree.gui.views.age_tab import AgeTab
from dafree.gui.views.charts_tab import ChartsTab
from dafree.gui.views.dupes_tab import DuplicatesTab
from dafree.gui.views.empty_tab import EmptyTab
from dafree.gui.views.top_tab import TopTab
from dafree.gui.views.tree_tab import TreeTab
from dafree.gui.views.types_tab import TypesTab
from dafree.gui.widgets.context_menu import ContextMenu, RowAction, selected_nodes

pytestmark = pytest.mark.gui


@pytest.fixture(autouse=True)
def release_windows(qtbot: QtBot) -> Iterator[None]:
    """Deliver Qt's queued window deletions before native bindings shut down."""
    yield
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def _window(qtbot: QtBot, path: Path) -> tuple[MainWindow, api.Tree, TreeTab]:
    window = MainWindow(volume_provider=lambda: [])

    def close(widget: MainWindow) -> None:
        widget.close()
        qtbot.waitUntil(lambda: not widget.runner.busy, timeout=5000)

    qtbot.addWidget(window, before_close_func=close)
    window.show()
    result = api.scan(api.ScanRequest([path]))
    window._finished(result)
    page = window._pages["tree"]
    assert isinstance(page, TreeTab)
    qtbot.waitUntil(lambda: page.table is not None and not window.runner.busy, timeout=5000)
    return window, result.tree, page


def test_menu_copy_path_uses_selected_rows(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = (tmp_path / "a", tmp_path / "b")
    for path in files:
        path.touch()
    window, tree, page = _window(qtbot, tmp_path)
    assert page.table is not None
    table = page.table
    ids = tuple(tree.find_path(file) for file in files)
    model = table.tree_model
    indexes = [model.index(row, 0) for row in range(model.rowCount()) if model.node_at(row) in ids]
    assert len(indexes) == len(files)
    table.clearSelection()
    for index in indexes:
        table.selectionModel().select(
            index, QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
        )
    copied: list[tuple[Path, ...]] = []
    monkeypatch.setattr(shell, "copy_path", lambda paths: copied.append(tuple(paths)))
    selection = selected_nodes(table, indexes[0], model.node_at)
    window._row_menu(tree, selection, QPoint(0, 0))
    menu = window.findChild(ContextMenu, "tree.context-menu")
    assert menu is not None
    next(item for item in menu.actions() if item.objectName() == "file.copy_path").trigger()
    assert len(copied) == 1 and set(copied[0]) == set(files)
    menu.close()


@pytest.mark.parametrize("dry_run", [False, True])
def test_desktop_delete_uses_the_confirmed_native_plan(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, dry_run: bool
) -> None:
    selected, keeper = tmp_path / "selected", tmp_path / "keeper"
    selected.write_bytes(b"remove only this fixture")
    keeper.write_bytes(b"keep")
    window, tree, page = _window(qtbot, tmp_path)
    node = tree.find_path(selected)
    assert node is not None
    reviewed: list[actions.DeletePlan] = []
    executed: list[actions.DeletePlan] = []
    native_delete = actions.execute_delete

    def confirm(dialog: DeleteDialog) -> int:
        assert dialog.plan is not None and dialog.plan.mode is actions.DeleteMode.PERMANENT
        reviewed.append(dialog.plan)
        dialog.understand.setChecked(True)
        dialog.dry_run_checkbox.setChecked(dry_run)
        return QDialog.DialogCode.Accepted.value

    def capture_execution(
        plan: actions.DeletePlan, token: str, *, dry_run: bool, registry: PlanRegistry
    ) -> actions.ActionReport:
        executed.append(plan)
        return native_delete(plan, token, dry_run=dry_run, registry=registry)

    monkeypatch.setattr(DeleteDialog, "exec", confirm)
    monkeypatch.setattr(actions, "execute_delete", capture_execution)
    window._perform_row_action(RowAction.PERMANENT, tree, (node,), duplicates=None)
    qtbot.waitUntil(
        lambda: window.findChild(QMessageBox, "file-action.report") is not None,
        timeout=5000,
    )
    assert len(reviewed) == len(executed) == 1 and executed[0] is reviewed[0]
    assert bool(tree.node(node).flags & NodeFlags.EXCLUDED) is not dry_run
    qtbot.waitUntil(lambda: page.table is not None and not window.runner.busy, timeout=5000)
    assert page.table is not None
    model = page.table.tree_model
    assert any(model.node_at(row) == node for row in range(model.rowCount())) is dry_run
    assert selected.exists() is dry_run
    assert keeper.read_bytes() == b"keep"
    report = window.findChild(QMessageBox, "file-action.report")
    assert report is not None
    report.close()


def test_desktop_move_reports_destination_and_refreshes_source(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "source"
    source.mkdir()
    destination = tmp_path / "destination"
    destination.mkdir()
    selected = source / "selected"
    selected.write_bytes(b"move this fixture")
    window, tree, _ = _window(qtbot, source)
    node = tree.find_path(selected)
    assert node is not None

    def confirm(dialog: MoveDialog) -> int:
        dialog.set_destination(destination)
        assert dialog.plan is not None and len(dialog.plan.items) == 1
        assert not dialog.overwrite
        return QDialog.DialogCode.Accepted.value

    monkeypatch.setattr(MoveDialog, "exec", confirm)
    window._perform_row_action(RowAction.MOVE, tree, (node,), duplicates=None)
    qtbot.waitUntil(
        lambda: window.findChild(QMessageBox, "file-action.report") is not None,
        timeout=5000,
    )
    report = window.findChild(QMessageBox, "file-action.report")
    assert report is not None
    written = destination / selected.name
    assert str(written) in report.detailedText()
    assert tree.node(node).flags & NodeFlags.EXCLUDED
    assert not selected.exists()
    assert written.read_bytes() == b"move this fixture"
    report.close()


def test_duplicates_context_delete_preserves_selection_if_keeper_changes(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    copied, keeper = tmp_path / "copy", tmp_path / "keeper"
    original = b"identical before confirmation"
    copied.write_bytes(original)
    keeper.write_bytes(original)
    window, tree, _ = _window(qtbot, tmp_path)
    window.show_tab("duplicates")
    page = window._pages["duplicates"]
    assert isinstance(page, DuplicatesTab)
    page.min_size.setText("1B")
    page.run_button.click()
    qtbot.waitUntil(lambda: page.results.topLevelItemCount() == 1, timeout=5000)
    node = tree.find_path(copied)
    assert node is not None

    def confirm(dialog: DeleteDialog) -> int:
        assert dialog.plan is not None and len(dialog.plan.items) == 1
        dialog.understand.setChecked(True)
        keeper.write_bytes(b"changed during confirmation")
        return QDialog.DialogCode.Accepted.value

    monkeypatch.setattr(DeleteDialog, "exec", confirm)
    window._row_menu(tree, node, QPoint(0, 0))
    menu = window.findChild(ContextMenu, "tree.context-menu")
    assert menu is not None
    next(item for item in menu.actions() if item.objectName() == "file.permanent").trigger()
    menu.close()
    qtbot.waitUntil(lambda: "changed group or keeper" in window.notice_label.text(), timeout=5000)
    assert copied.read_bytes() == original
    assert keeper.read_bytes() == b"changed during confirmation"


def test_menu_enables_disk_actions_when_background_work_ends(qtbot: QtBot, tmp_path: Path) -> None:
    """Opening the menu during a short job must not leave Delete disabled until it is reopened."""
    (tmp_path / "file").touch()
    window, tree, _ = _window(qtbot, tmp_path)
    node = tree.find_path(tmp_path / "file")
    assert node is not None
    release = Event()
    window.runner.submit(lambda: release.wait(10), task_id="background")
    try:
        window._row_menu(tree, node, QPoint(0, 0))
        menu = window.findChild(ContextMenu, "tree.context-menu")
        assert menu is not None
        items = {item.objectName(): item for item in menu.actions()}
        disk = [items[f"file.{name}"] for name in ("move", "delete", "permanent")]
        assert not any(item.isEnabled() for item in disk)
        assert items["file.copy_path"].isEnabled()
        release.set()
        qtbot.waitUntil(lambda: all(item.isEnabled() for item in disk), timeout=5000)
        assert not items["file.scan"].isEnabled()
        menu.close()
    finally:
        release.set()


def test_hidden_reports_follow_the_selection_only_when_shown(qtbot: QtBot, tmp_path: Path) -> None:
    """Selecting a row must not start work for tabs that nobody is looking at."""
    folder = tmp_path / "folder"
    folder.mkdir()
    (folder / "file").write_bytes(b"x")
    window, tree, page = _window(qtbot, tmp_path)
    keys = ("charts", "top", "types", "age", "empty")
    for key in keys:
        window.show_tab(key)
        qtbot.waitUntil(lambda: not window.runner.busy, timeout=5000)
    window.show_tab("tree")
    qtbot.waitUntil(lambda: not window.runner.busy, timeout=5000)
    node, root = tree.find_path(folder), tree.roots()[0]
    assert node is not None

    page.select_node(node)
    assert not window.runner.busy
    assert window._can_act_on(tree)
    for key in keys:
        report = window._pages[key]
        assert isinstance(report, (ChartsTab, TopTab, TypesTab, AgeTab, EmptyTab))
        assert report.scope == root
        window.show_tab(key)
        assert report.scope == node
        qtbot.waitUntil(lambda: not window.runner.busy, timeout=5000)
