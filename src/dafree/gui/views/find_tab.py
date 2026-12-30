"""Run scoped native queries in the background and page matching row metadata."""

from dataclasses import dataclass

from PySide6.QtCore import QLocale, QModelIndex, QPoint, Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QAbstractItemView, QLabel, QTableView, QVBoxLayout, QWidget

from dafree import api
from dafree.gui import _display_text, _same_node
from dafree.gui.controllers.task_runner import TaskRunner
from dafree.gui.models.list_models import NodeListModel
from dafree.gui.widgets.breadcrumb import Breadcrumb
from dafree.gui.widgets.context_menu import focused_nodes, selected_nodes
from dafree.gui.widgets.query_edit import QueryEdit
from dafree.gui.widgets.table_style import NAME_WIDTH, prepare_table
from dafree.i18n import _
from dafree.settings import Settings

_DISPLAY_LIMIT = 100_000


@dataclass(frozen=True)
class _FindJob:
    owner: object
    generation: int


class _ResultTable(QTableView):
    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            index = self.currentIndex()
            if index.isValid():
                self.activated.emit(index)
            event.accept()
        else:
            super().keyPressEvent(event)


class FindTab(QWidget):
    """Show matches for an editable query without blocking the GUI."""

    nodeSelected = Signal(object, object)
    contextMenuRequested = Signal(object, object, object)

    def __init__(
        self, settings: Settings, runner: TaskRunner, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.tree: api.Tree | None = None
        self.scope: int | None = None
        self._runner = runner
        self._owner, self._generation = object(), 0
        self._token: api.CancelToken | None = None
        self._spec: api.FilterSpec | None = None
        self._pending = False
        self._result: api.FindResult | None = None

        self.query = QueryEdit(self)
        self.query.setAccessibleName(_("Find query"))
        self.query.textChanged.connect(self._changed)
        self.query.filterChanged.connect(self._filter_changed)
        self.breadcrumb = Breadcrumb(self, allow_synthetic_root=True)
        self.breadcrumb.nodeActivated.connect(self._set_scope)
        self.message = QLabel(_("Choose a target to scan."), self)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setWordWrap(True)
        self.model = NodeListModel(None, [], settings, self)
        self.table = _ResultTable(self)
        self.table.setAccessibleName(_("Search results"))
        self.table.setModel(self.model)
        self.table.setTabKeyNavigation(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        prepare_table(self.table, settings.row_density, first_column=NAME_WIDTH)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.customContextMenuRequested.connect(self._context_menu)
        self.table.activated.connect(self._activate)
        layout = QVBoxLayout(self)
        layout.addWidget(self.breadcrumb)
        layout.addWidget(self.query)
        layout.addWidget(self.message)
        layout.addWidget(self.table, 1)

        runner.finished.connect(self._finished)
        runner.failed.connect(self._failed)

    def set_tree(self, tree: api.Tree) -> None:
        """Start with a blank query at the single scan target or all targets."""
        if tree is self.tree:
            return
        if (
            self.tree is not None
            and self.scope is not None
            and _same_node(self.tree, tree, self.scope)
        ):
            # A running scan sends a new tree every second. Keep what the user is typing.
            self.tree = tree
            self.breadcrumb.set_node(tree, self.scope)
            self._pending = self._spec is not None
            self._submit()
            return
        self.clear()
        self.tree = tree
        roots = tree.roots()
        self._set_scope(roots[0] if len(roots) == 1 else 0)

    def open_query(self, tree: api.Tree, scope: int, text: str) -> None:
        """Open a query and scope supplied by an analysis chart or table."""
        self.set_tree(tree)
        if text == self.query.text():
            self._set_scope(scope)
        else:
            self._changed()
            self._set_scope(scope)
            self.query.setText(text)
        self.query.setFocus()

    def clear(self) -> None:
        """Cancel outstanding searches and release references to the prior scan."""
        self.tree = None
        self.scope = None
        self._result = None
        self._changed()
        self.query.clear()
        self.breadcrumb.clear()
        self.model.set_nodes(None, [])
        self._show_result_status()

    def refresh_settings(self) -> None:
        """Reformat visible rows without rerunning their query."""
        self.model.refresh_settings()

    def _changed(self, text: str = "") -> None:
        self._invalidate()
        self._spec = None
        self._show_result_status()

    def _invalidate(self) -> None:
        self._generation += 1
        self._pending = False
        if self._token is not None:
            self._token.cancel()

    def _set_scope(self, scope: int) -> None:
        if self.tree is not None and scope != self.scope:
            self.scope = scope
            self.breadcrumb.set_node(self.tree, scope)
            self._result = None
            self.model.set_nodes(self.tree, [])
            self._schedule()

    def _filter_changed(self, spec: api.FilterSpec | None) -> None:
        self._spec = spec
        if spec is None:
            self._result = None
            self.model.set_nodes(self.tree, [])
        self._schedule()

    def _schedule(self) -> None:
        self._invalidate()
        self._pending = self.tree is not None and self.scope is not None and self._spec is not None
        if self._pending:
            self.message.setText(_("Searching…"))
            self._submit()
        else:
            self._show_result_status()

    def _submit(self) -> None:
        tree, scope, spec = self.tree, self.scope, self._spec
        if (
            not self._pending
            or self._token is not None
            or tree is None
            or scope is None
            or spec is None
        ):
            return
        token = self._token = api.CancelToken()
        self._pending = False
        job = _FindJob(self._owner, self._generation)
        self._runner.submit(lambda: api.find(tree, scope, spec, _DISPLAY_LIMIT, token), task_id=job)

    def _finished(self, job: object, result: object) -> None:
        if not isinstance(job, _FindJob) or job.owner is not self._owner:
            return
        self._token = None
        if job.generation == self._generation and isinstance(result, api.FindResult):
            self._result = result
            self.model.set_nodes(self.tree, list(result.matches))
            self._show_result_status()
        self._submit()

    def _failed(self, job: object, message: str) -> None:
        if not isinstance(job, _FindJob) or job.owner is not self._owner:
            return
        self._token = None
        if job.generation == self._generation:
            self.message.setText(
                _("Could not search: {error}").format(error=_display_text(message))
            )
        self._submit()

    def _show_result_status(self) -> None:
        if self.tree is None:
            message = _("Choose a target to scan.")
        elif self._result is None:
            message = _("Enter a query to search.")
        elif not self._result.total:
            message = _("No matching entries.")
        else:
            locale = QLocale()
            template = (
                _("Showing {shown} of {total} matches.")
                if self._result.truncated
                else _("Matches: {total}")
            )
            message = template.format(
                shown=locale.toString(len(self._result.matches)),
                total=locale.toString(self._result.total),
            )
        self.message.setText(message)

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
