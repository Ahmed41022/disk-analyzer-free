"""Action dialogs display captured plans and never perform filesystem actions."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

if os.environ.get("DAFREE_REQUIRE_GUI") != "1":
    pytest.importorskip("PySide6")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QLabel

from dafree import api
from dafree.actions.plan import DeleteMode
from dafree.gui.dialogs.delete_dialog import DeleteDialog
from dafree.gui.dialogs.move_dialog import MoveDialog

pytestmark = pytest.mark.gui


def _tree(root: Path) -> api.Tree:
    return api.scan(api.ScanRequest([root], threads=1)).tree


def _node(tree: api.Tree, path: Path) -> int:
    node = tree.find_path(path)
    assert node is not None
    return node


def test_delete_dialog_defaults_to_trash(tmp_path: Path, qtbot: QtBot) -> None:
    selected = tmp_path / "selected.txt"
    selected.write_text("fixture", encoding="utf-8")
    tree = _tree(tmp_path)
    dialog = DeleteDialog(tree, [_node(tree, selected)])
    qtbot.addWidget(dialog)

    assert dialog.plan is not None
    assert dialog.plan.mode is DeleteMode.TRASH
    assert dialog.plan.items[0].path == str(selected)
    assert dialog.confirm_button.isEnabled()
    assert not dialog.dry_run
    assert selected.exists()


def test_permanent_requires_checkbox(tmp_path: Path, qtbot: QtBot) -> None:
    selected = tmp_path / "selected.txt"
    selected.write_text("fixture", encoding="utf-8")
    tree = _tree(tmp_path)
    dialog = DeleteDialog(tree, [_node(tree, selected)], permanent=True)
    qtbot.addWidget(dialog)

    assert dialog.plan is not None
    assert dialog.plan.mode is DeleteMode.PERMANENT
    assert not dialog.understand.isChecked()
    assert not dialog.confirm_button.isEnabled()
    dialog.understand.setChecked(True)
    assert dialog.confirm_button.isEnabled()
    assert selected.exists()


def test_enter_does_not_confirm_permanent(tmp_path: Path, qtbot: QtBot) -> None:
    selected = tmp_path / "selected.txt"
    selected.write_text("fixture", encoding="utf-8")
    tree = _tree(tmp_path)
    dialog = DeleteDialog(tree, [_node(tree, selected)], permanent=True)
    qtbot.addWidget(dialog)
    dialog.understand.setChecked(True)
    dialog.show()

    assert dialog.cancel_button.isDefault()
    assert not dialog.confirm_button.isDefault()
    dialog.confirm_button.setFocus()
    qtbot.keyClick(dialog.confirm_button, Qt.Key.Key_Return)
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert selected.exists()


def test_blocked_items_listed_with_reason(tmp_path: Path, qtbot: QtBot) -> None:
    folder = tmp_path / "folder"
    folder.mkdir()
    child = folder / "child.txt"
    child.write_text("fixture", encoding="utf-8")
    tree = _tree(tmp_path)
    dialog = DeleteDialog(
        tree,
        [_node(tree, folder), _node(tree, child)],
    )
    qtbot.addWidget(dialog)

    assert dialog.plan is not None
    assert dialog.plan.blocked
    # Read the plain-text preview label rather than relying on rich-text interpretation of paths.
    labels = [label.text() for label in dialog.findChildren(QLabel)]
    assert any(str(child) in text and "Ancestor selected" in text for text in labels)
    assert child.exists()


def test_move_dialog_previews_existing_destination(tmp_path: Path, qtbot: QtBot) -> None:
    source = tmp_path / "source"
    destination = tmp_path / "destination"
    source.mkdir()
    destination.mkdir()
    selected = source / "selected.txt"
    selected.write_text("fixture", encoding="utf-8")
    tree = _tree(source)
    dialog = MoveDialog(tree, [_node(tree, selected)])
    qtbot.addWidget(dialog)

    assert dialog.plan is None
    assert not dialog.confirm_button.isEnabled()
    dialog.set_destination(destination)
    assert dialog.plan is not None
    assert dialog.plan.dest == destination
    assert dialog.plan.items[0].path == str(selected)
    assert dialog.confirm_button.isEnabled()
    dialog.overwrite_checkbox.setChecked(True)
    dialog.dry_run_checkbox.setChecked(True)
    assert dialog.overwrite and dialog.dry_run
    assert selected.exists()
    assert not (destination / selected.name).exists()


def test_move_empty_plan_cannot_be_confirmed(tmp_path: Path, qtbot: QtBot) -> None:
    source = tmp_path / "source"
    destination = tmp_path / "destination"
    source.mkdir()
    destination.mkdir()
    selected = source / "selected.txt"
    selected.write_text("fixture", encoding="utf-8")
    tree = _tree(source)
    dialog = MoveDialog(tree, [_node(tree, selected)])
    qtbot.addWidget(dialog)
    dialog.set_destination(source)

    assert dialog.plan is not None
    assert not dialog.plan.items
    assert not dialog.confirm_button.isEnabled()
    assert selected.exists()
