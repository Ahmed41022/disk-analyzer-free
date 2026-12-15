"""Export option mapping, mode controls, and main-window source readiness."""

from __future__ import annotations

import os
from importlib.util import find_spec
from pathlib import Path
from threading import Event

import pytest
from pytestqt.qtbot import QtBot

if find_spec("PySide6") is None:
    if os.environ.get("DAFREE_REQUIRE_GUI") == "1":
        pytest.fail("PySide6 is required when DAFREE_REQUIRE_GUI=1", pytrace=False)
    pytest.skip("PySide6 is not installed", allow_module_level=True)

from PySide6.QtCore import QCoreApplication, QEvent, QItemSelectionModel
from PySide6.QtWidgets import QFileDialog

from dafree import api
from dafree.api.testing import TreeBuilder
from dafree.gui.controllers.task_runner import TaskRunner
from dafree.gui.dialogs import export_dialog as export_dialog_module
from dafree.gui.dialogs.export_dialog import ExportDialog
from dafree.gui.main_window import MainWindow
from dafree.gui.views.tree_tab import TreeTab
from dafree.report.export import ExportOptions

pytestmark = pytest.mark.gui


def test_export_dialog_passes_options(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    tree = TreeBuilder.flat(tmp_path / "source", 8)
    selected_scope = tree.roots()[0]
    runner = TaskRunner()
    dialog = ExportDialog(tree, runner, selected_scope=selected_scope, locale="de")
    qtbot.addWidget(dialog)
    dialog.show()
    target = tmp_path / "report.with-suffix"
    monkeypatch.setattr(
        QFileDialog,
        "getSaveFileName",
        lambda *args, **kwargs: (str(target), ""),
    )
    entered = Event()
    release = Event()
    calls: list[tuple[Path, api.Tree, ExportOptions]] = []

    def write(path: Path, active_tree: api.Tree, options: ExportOptions) -> None:
        calls.append((path, active_tree, options))
        entered.set()
        if not release.wait(5):
            raise TimeoutError("test did not release export worker")
        path.write_text("completed", encoding="utf-8")

    monkeypatch.setattr(export_dialog_module, "write_export", write)
    dialog.format_combo.setCurrentIndex(dialog.format_combo.findData("csv"))
    dialog.scope_combo.setCurrentIndex(dialog.scope_combo.findData(True))
    dialog.depth_spin.setValue(37)
    dialog.include_files_check.setChecked(False)
    dialog.excel_check.setChecked(True)

    with qtbot.waitSignal(dialog.exportFinished, timeout=5000) as finished:
        dialog.start_export()
        qtbot.waitUntil(entered.is_set, timeout=2000)
        assert dialog.progress.isVisible()
        assert not dialog.close_button.isEnabled()
        assert not dialog.open_button.isVisible()
        release.set()

    assert finished.args == [True]
    assert calls == [
        (
            target.with_name(target.name + ".csv"),
            tree,
            ExportOptions(
                format="csv",
                scope=selected_scope,
                depth=37,
                include_files=False,
                excel=True,
                locale="de",
            ),
        )
    ]
    assert dialog.last_path == target.with_name(target.name + ".csv")
    assert dialog.open_button.isVisible() and dialog.close_button.isEnabled()
    assert not dialog.progress.isVisible()


def test_export_dialog_mode_controls_and_default_depth(qtbot: QtBot, tmp_path: Path) -> None:
    tree = TreeBuilder.flat(tmp_path / "scan", 4)
    dialog = ExportDialog(tree, TaskRunner())
    qtbot.addWidget(dialog)

    dialog.format_combo.setCurrentIndex(dialog.format_combo.findData("pdf"))
    assert not dialog.depth_spin.isEnabled()
    assert not dialog.excel_check.isEnabled()
    assert dialog._build_options().depth is None

    dialog.format_combo.setCurrentIndex(dialog.format_combo.findData("csv"))
    assert dialog.depth_spin.isEnabled()
    assert dialog.excel_check.isEnabled()
    assert dialog._build_options().depth is None

    dialog.format_combo.setCurrentIndex(dialog.format_combo.findData("html"))
    assert dialog.depth_spin.isEnabled()
    assert not dialog.excel_check.isEnabled()
    assert dialog._build_options().depth is None


def test_export_action_tracks_completed_live_and_active_snapshot(
    qtbot: QtBot, tmp_path: Path
) -> None:
    live = TreeBuilder.flat(tmp_path / "live", 5)
    snapshot_path = tmp_path / "scan.dafsnap"
    api.save_snapshot(live, snapshot_path)
    snapshot = api.load_snapshot(snapshot_path)
    window = MainWindow(volume_provider=lambda: [])

    try:
        assert not window.export_action.isEnabled()
        window._completed_tree = live
        window._tree_ready(live)
        window._sync_export_action()
        assert window.export_action.isEnabled()

        page = window._pages.get("tree")
        assert isinstance(page, TreeTab)
        qtbot.waitUntil(lambda: page.table is not None and page.tree is live)
        assert page.table is not None
        table = page.table
        row_index = table.tree_model.index(0, 0)
        flags = QItemSelectionModel.SelectionFlag
        table.selectionModel().select(row_index, flags.ClearAndSelect | flags.Rows)
        source, scope = window._active_export_tree()
        assert source is live and scope == table.tree_model.node_at(0)

        window._show_snapshot_tab(snapshot_path, snapshot)
        source, scope = window._active_export_tree()
        assert source is snapshot and source is not live and scope is None
        assert window.export_action.isEnabled()
    finally:
        window.close()
        qtbot.waitUntil(lambda: not window.runner.busy, timeout=5000)
        window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
