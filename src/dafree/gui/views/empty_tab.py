"""List empty folders and zero-byte files from scan metadata."""

from dataclasses import dataclass

from PySide6.QtCore import QLocale, QModelIndex, QPoint, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QLabel,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from dafree import api
from dafree.gui import _display_text, _same_node
from dafree.gui.controllers.task_runner import TaskRunner
from dafree.gui.models.list_models import NodeListModel
from dafree.gui.widgets.breadcrumb import Breadcrumb
from dafree.gui.widgets.context_menu import focused_nodes, selected_nodes
from dafree.gui.widgets.controls import controls_row
from dafree.gui.widgets.table_style import NAME_WIDTH, prepare_table
from dafree.i18n import _
from dafree.settings import Settings


@dataclass(frozen=True)
class _EmptyJob:
    owner: object
    generation: int


class EmptyTab(QWidget):
    """Run an empty-entry report in the background and page its row metadata."""

    nodeSelected = Signal(object, object)
    contextMenuRequested = Signal(object, object, object)

    def __init__(
        self, settings: Settings, runner: TaskRunner, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._runner = runner
        self._owner, self._generation = object(), 0
        self._running = self._pending = False
        self.tree: api.Tree | None = None
        self.scope: int | None = None
        self.dirs = QCheckBox(_("Empty folders"), self)
        self.dirs.setChecked(True)
        self.zero_files = QCheckBox(_("Zero-byte files"), self)
        self.zero_files.setChecked(True)
        self.all_levels = QCheckBox(_("Include nested empty folders"), self)
        self.breadcrumb = Breadcrumb(self, allow_synthetic_root=True)
        self.breadcrumb.nodeActivated.connect(self.select_node)
        self.message = QLabel(_("Choose a target to scan."), self)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setWordWrap(True)
        self.model = NodeListModel(None, [], settings, self)
        self.table = QTableView(self)
        self.table.setModel(self.model)
        self.table.setTabKeyNavigation(False)
        self.table.setAccessibleName(_("Empty folders and zero-byte files"))
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        prepare_table(self.table, settings.row_density, first_column=NAME_WIDTH)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        self.table.activated.connect(self._activate)
        controls = controls_row((self.dirs,), (self.zero_files,), (self.all_levels,))
        layout = QVBoxLayout(self)
        layout.addWidget(self.breadcrumb)
        layout.addLayout(controls)
        layout.addWidget(self.message)
        layout.addWidget(self.table, 1)
        self.dirs.toggled.connect(self.all_levels.setEnabled)
        self.dirs.toggled.connect(self._schedule)
        self.zero_files.toggled.connect(self._schedule)
        self.all_levels.toggled.connect(self._schedule)
        runner.finished.connect(self._finished)
        runner.failed.connect(self._failed)

    def clear(self) -> None:
        """Discard results and invalidate jobs from an older tree."""
        self._generation += 1
        self._pending = False
        self.tree = None
        self.scope = None
        self.breadcrumb.clear()
        self.model.set_nodes(None, [])
        self.message.setText(_("Choose a target to scan."))

    def set_tree(self, tree: api.Tree) -> None:
        """Start from the single scan target or the combined synthetic root."""
        if tree is self.tree:
            return
        if (
            self.tree is not None
            and self.scope is not None
            and _same_node(self.tree, tree, self.scope)
        ):
            # Keep the folder and the old rows while a running scan sends newer trees.
            self.tree = tree
            self.breadcrumb.set_node(tree, self.scope)
            self._schedule(keep=True)
        else:
            self.clear()
            self.tree = tree
            roots = tree.roots()
            self._set_scope(roots[0] if len(roots) == 1 else 0)

    def select_node(self, node: int) -> None:
        """Use a folder as scope, or the parent folder of a selected file."""
        if self.tree is not None:
            info = self.tree.node(node)
            self._set_scope(node if info.flags & api.NodeFlags.DIR else self.tree.parent(node) or 0)

    def _set_scope(self, scope: int) -> None:
        if self.tree is not None and scope != self.scope:
            self.scope = scope
            self.breadcrumb.set_node(self.tree, scope)
            self._schedule()

    def refresh_settings(self) -> None:
        """Refresh formatted sizes without traversing the tree again."""
        self.model.refresh_settings()

    def _schedule(self, *, keep: bool = False) -> None:
        self._pending = self.tree is not None
        if not keep:
            # A job for the previous tree of the same scan stays valid, so that slow jobs finish.
            self._generation += 1
            self.model.set_nodes(self.tree, [])
            if self._pending:
                self.message.setText(_("Checking for empty entries…"))
        self._submit()

    def _submit(self) -> None:
        tree, scope = self.tree, self.scope
        if self._running or not self._pending or tree is None or scope is None:
            return
        self._pending = False
        self._running = True
        settings = api.EmptyOptions(
            dirs=self.dirs.isChecked(),
            zero_files=self.zero_files.isChecked(),
            all_levels=self.all_levels.isChecked(),
        )
        job = _EmptyJob(self._owner, self._generation)
        self._runner.submit(lambda: api.find_empty(tree, scope, settings), task_id=job)

    def _finished(self, job: object, result: object) -> None:
        if not isinstance(job, _EmptyJob) or job.owner is not self._owner:
            return
        self._running = False
        if job.generation == self._generation and isinstance(result, api.EmptyResult):
            rows = list(result.dirs)
            rows.extend(result.zero_files)
            self.model.set_nodes(self.tree, rows)
            locale = QLocale()
            self.message.setText(
                _("Empty folders: {dirs} · Zero-byte files: {files}").format(
                    dirs=locale.toString(len(result.dirs)),
                    files=locale.toString(len(result.zero_files)),
                )
            )
        self._submit()

    def _failed(self, job: object, error: str) -> None:
        if not isinstance(job, _EmptyJob) or job.owner is not self._owner:
            return
        self._running = False
        if job.generation == self._generation:
            self.model.set_nodes(self.tree, [])
            self.message.setText(
                _("Could not check empty entries: {error}").format(error=_display_text(error))
            )
        self._submit()

    def _activate(self, index: QModelIndex) -> None:
        if self.tree is not None and index.isValid():
            self.nodeSelected.emit(self.tree, self.model.node_at(index.row()))

    def focused_selection(self) -> tuple[api.Tree | None, tuple[int, ...]]:
        """Return the rows that keyboard file actions apply to."""
        return self.tree, focused_nodes(self.table, self.model.node_at)

    def _context_menu(self, point: QPoint) -> None:
        index = self.table.currentIndex() if point.x() < 0 else self.table.indexAt(point)
        if self.tree is not None and index.isValid():
            origin = self.table.visualRect(index).center() if point.x() < 0 else point
            self.contextMenuRequested.emit(
                self.tree,
                selected_nodes(self.table, index, self.model.node_at),
                self.table.viewport().mapToGlobal(origin),
            )
