"""Actions shared by the tree and analysis result views."""

from collections.abc import Callable
from enum import StrEnum
from sys import platform

from PySide6.QtCore import QModelIndex, Qt, Signal
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QAbstractItemView, QMenu, QWidget

from dafree import api
from dafree.i18n import _

type NodeSelection = int | tuple[int, ...]


class RowAction(StrEnum):
    """Commands carried by a result view's context menu."""

    OPEN = "open"
    REVEAL = "reveal"
    COPY_PATH = "copy_path"
    COPY_NAME = "copy_name"
    PROPERTIES = "properties"
    SCAN = "scan"
    MOVE = "move"
    DELETE = "delete"
    PERMANENT = "permanent"


def selected_nodes(
    table: QAbstractItemView, index: QModelIndex, node_at: Callable[[int], int]
) -> NodeSelection:
    """Use a multi-selection only when the menu was opened on a selected row."""
    selection = table.selectionModel()
    if selection.isRowSelected(index.row(), index.parent()):
        rows = sorted(item.row() for item in selection.selectedRows())
        if len(rows) > 1:
            return tuple(node_at(row) for row in rows)
    return node_at(index.row())


def focused_nodes(table: QAbstractItemView, node_at: Callable[[int], int]) -> tuple[int, ...]:
    """Return the selected rows only while the table owns the keyboard focus."""
    if not table.hasFocus():
        return ()
    rows = sorted(index.row() for index in table.selectionModel().selectedRows())
    return tuple(node_at(row) for row in rows)


class ContextMenu(QMenu):
    """Offer disk actions only for completed scans, and retain the selected nodes."""

    requested = Signal(object, object, object)

    def __init__(
        self,
        tree: api.Tree,
        nodes: tuple[int, ...],
        *,
        live: bool,
        can_write: bool,
        parent: QWidget,
    ) -> None:
        super().__init__(parent)
        self._tree, self._nodes = tree, nodes
        self.setObjectName("tree.context-menu")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.aboutToHide.connect(self.deleteLater)
        single = len(nodes) == 1
        if live:
            label = {
                "win32": _("Reveal in Explorer"),
                "darwin": _("Reveal in Finder"),
            }.get(platform, _("Reveal in File Manager"))
            self._add(RowAction.OPEN, _("Open"), enabled=single)
            self._add(RowAction.REVEAL, label, enabled=single)
            self._add(RowAction.COPY_PATH, _("Copy path"))
            self._add(RowAction.COPY_NAME, _("Copy name"))
        self._add(RowAction.PROPERTIES, _("Properties"), enabled=single)
        if tree.is_snapshot:
            self.setToolTipsVisible(True)
            item = self._add(RowAction.DELETE, _("Delete"), enabled=False)
            item.setObjectName("snapshot.delete")
            item.setToolTip(_("Snapshot — rescan to act on files"))
        elif live:
            is_folder = single and bool(tree.node(nodes[0]).flags & api.NodeFlags.DIR)
            self._add(RowAction.SCAN, _("Scan this folder"), enabled=is_folder and can_write)
            self.addSeparator()
            self._add(RowAction.MOVE, _("Move to…"), enabled=can_write)
            self._add(RowAction.DELETE, _("Delete (to Trash)…"), enabled=can_write)
            self._add(RowAction.PERMANENT, _("Delete permanently…"), enabled=can_write)

    def _add(self, command: RowAction, label: str, *, enabled: bool = True) -> QAction:
        item = self.addAction(label)
        item.setObjectName(f"file.{command.value}")
        item.setData(command.value)
        item.setEnabled(enabled)
        item.triggered.connect(self._request)
        return item

    def _request(self, checked: bool = False) -> None:
        item = self.sender()
        if isinstance(item, QAction) and item.isEnabled():
            self.requested.emit(RowAction(item.data()), self._tree, self._nodes)
