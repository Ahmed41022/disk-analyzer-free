"""Lazy native tree preparation and a table/detail splitter."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace

from PySide6.QtCore import QItemSelection, QItemSelectionModel, QModelIndex, Signal
from PySide6.QtWidgets import QLabel, QSplitter, QVBoxLayout, QWidget

from dafree import api
from dafree.gui import _display_text, _same_node
from dafree.gui.controllers.task_runner import TaskRunner
from dafree.gui.delegates.name_delegate import NameIcons
from dafree.gui.models.tree_model import TreeTableModel
from dafree.gui.widgets.breadcrumb import Breadcrumb
from dafree.gui.widgets.context_menu import focused_nodes
from dafree.gui.widgets.details_panel import DetailsPanel
from dafree.gui.widgets.empty_state import EmptyState
from dafree.gui.widgets.tree_table import TreeTableView
from dafree.i18n import _
from dafree.paths import AppPaths
from dafree.settings import ColumnId, Settings

# Initial widths of the table and the details beside it.
_SPLIT = (760, 240)


@dataclass(frozen=True)
class _ViewJob:
    owner: object
    generation: int


@dataclass(frozen=True)
class _PreparedView:
    view: api.TreeView
    focused: int | None
    selected: tuple[int, ...]
    keep_scroll: bool = False


@dataclass(frozen=True)
class TreeViewState:
    """Expansion and selection in the node namespace of one rendered tree."""

    expanded: tuple[int, ...]
    focused: int | None
    selected: tuple[int, ...]

    def node_ids(self) -> tuple[int, ...]:
        """Return each ID needed to restore this state after replacing the tree."""
        ids = self.expanded + self.selected
        return tuple(dict.fromkeys(ids if self.focused is None else (*ids, self.focused)))

    def remap(self, nodes: Mapping[int, int]) -> TreeViewState:
        """Keep the paths that survived a subtree replacement."""
        return TreeViewState(
            tuple(nodes[node] for node in self.expanded if node in nodes),
            nodes.get(self.focused) if self.focused is not None else None,
            tuple(nodes[node] for node in self.selected if node in nodes),
        )


class TreeTab(QWidget):
    """Prepare native sorting off-thread; construct Qt models and widgets only on the GUI thread."""

    ready = Signal()
    propertiesRequested = Signal(object, object)
    contextMenuRequested = Signal(object, object, object)
    nodeSelected = Signal(object, object)
    newScanRequested = Signal()

    def __init__(
        self,
        settings: Settings,
        runner: TaskRunner,
        parent: QWidget | None = None,
        *,
        paths: AppPaths | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings, self._runner, self._paths = settings, runner, paths
        self._owner, self._generation = object(), 0
        self._building = False
        # A running scan replaces the table every second, so keep the drawn icons.
        self._icons = NameIcons()
        self._filter: api.FilterSpec | None = None
        self._pending: (
            tuple[
                _ViewJob,
                api.Tree,
                api.ViewOptions,
                int | None,
                TreeViewState | None,
                api.Tree | None,
            ]
            | None
        ) = None
        # Focused node and state of the view that is being prepared.
        self._request: tuple[int | None, TreeViewState | None] = (None, None)
        self.tree: api.Tree | None = None
        self.requested_tree: api.Tree | None = None
        self.table: TreeTableView | None = None
        self._layout = QVBoxLayout(self)
        self.breadcrumb = Breadcrumb(self)
        self.breadcrumb.nodeActivated.connect(self.select_node)
        self._layout.addWidget(self.breadcrumb)
        self.message = QLabel(self)
        self.message.setWordWrap(True)
        self.message.hide()
        self._layout.addWidget(self.message)
        self.empty = EmptyState(self)
        self.empty.newScanRequested.connect(self.newScanRequested)
        self._layout.addWidget(self.empty, 1)
        self.splitter = QSplitter(self)
        self.details = DetailsPanel(self.splitter)
        self.splitter.addWidget(self.details)
        self._layout.addWidget(self.splitter, 1)
        self._show_table(False)
        runner.finished.connect(self._prepared)
        runner.failed.connect(self._failed)

    def _show_table(self, visible: bool) -> None:
        for widget in (self.breadcrumb, self.splitter):
            widget.setVisible(visible)
        self.empty.setVisible(not visible)

    def clear(self, *, scanning: bool = False) -> None:
        """Invalidate in-flight results when a new scan changes the node-ID namespace."""
        self._generation += 1
        self._pending = None
        self.tree = self.requested_tree = None
        self.breadcrumb.clear()
        if self.table is not None:
            self.table.save_preferences()
            self.table.setParent(None)
            self.table.deleteLater()
            self.table = None
        self.message.hide()
        self.empty.set_scanning(scanning)
        self._show_table(False)

    def set_tree(self, tree: api.Tree, *, selected_node: int | None = None) -> None:
        """Coalesce incoming snapshots, retaining sort policy and the focused native path."""
        if tree is self.requested_tree and selected_node is None:
            return
        if selected_node is None and self.table is not None and self.tree is not None:
            state = self._table_state(self.table)
            self._request_view(tree, state.focused, state=state, source=self.tree)
        else:
            self._request_view(tree, selected_node)

    def capture_state(self, tree: api.Tree) -> TreeViewState | None:
        """Capture all native expansion preferences and the active table selection."""
        if self.table is None or self.tree is not tree or self.requested_tree is not tree:
            return None
        return self._table_state(self.table)

    def _table_state(self, table: TreeTableView) -> TreeViewState:
        model = table.tree_model
        current = table.currentIndex()
        return TreeViewState(
            tuple(model.view.expanded_nodes()),
            model.node_at(current.row()) if current.isValid() else None,
            tuple(model.node_at(index.row()) for index in table.selectionModel().selectedRows()),
        )

    def restore_tree(self, tree: api.Tree, state: TreeViewState) -> None:
        """Prepare a replacement view using remapped expansion and selection IDs."""
        self._request_view(tree, state.focused, state=state)

    def _request_view(
        self,
        tree: api.Tree,
        node: int | None,
        *,
        state: TreeViewState | None = None,
        source: api.Tree | None = None,
    ) -> None:
        """Prepare a view; a source is an earlier result of the same scan to continue from."""
        self.requested_tree = tree
        self._generation += 1
        options = self.table.tree_model.view.options if self.table else api.ViewOptions()
        options = replace(options, filter=self._filter)
        self._pending = (
            _ViewJob(self._owner, self._generation),
            tree,
            options,
            node,
            state,
            source,
        )
        self._request = (node, state)
        # A scan refreshes the table every second; a message above it would move it each time.
        if self.table is None:
            self.message.setText(_("Preparing tree view…"))
            self.message.show()
        self._submit_pending()

    def _submit_pending(self) -> None:
        if self._building or self._pending is None:
            return
        job, tree, options, node, requested, source = self._pending
        self._pending = None
        self._building = True

        def prepare() -> _PreparedView:
            view, state = api.TreeView(tree, options), requested
            if state is not None:
                if source is not None and source is not tree:
                    state = state.remap(
                        {node: node for node in state.node_ids() if _same_node(source, tree, node)}
                    )
                view.set_expanded_nodes(state.expanded)
                return _PreparedView(view, state.focused, state.selected, source is not None)
            if node is not None and node < len(tree):
                # A filter may hide the previously focused node in this snapshot.
                try:
                    view.expand_to(node)
                except ValueError:
                    pass
                else:
                    return _PreparedView(view, node, ())
            return _PreparedView(view, None, ())

        self._runner.submit(prepare, task_id=job)

    def _prepared(self, job: object, result: object) -> None:
        if not isinstance(job, _ViewJob) or job.owner is not self._owner:
            return
        self._building = False
        if job.generation == self._generation and isinstance(result, _PreparedView):
            focused = False
            sizes = list(_SPLIT)
            scrolled: tuple[int, int] | None = None
            if self.table is not None:
                if result.keep_scroll:
                    scrolled = (
                        self.table.verticalScrollBar().value(),
                        self.table.horizontalScrollBar().value(),
                    )
                sizes = self.splitter.sizes()
                # A dialog may be active, so ask which widget its window will focus next.
                focused = self.window().focusWidget() is self.table
                self.table.save_preferences()
                self.table.setParent(None)
                self.table.deleteLater()
            model = TreeTableModel(result.view, list(ColumnId))
            self.table = TreeTableView(
                model, self._settings, self.splitter, paths=self._paths, icons=self._icons
            )
            self.splitter.insertWidget(0, self.table)
            self.splitter.setStretchFactor(0, 4)
            self.splitter.setStretchFactor(1, 1)
            self.splitter.setSizes(sizes)
            self._show_table(True)
            self.tree = result.view.tree
            self.table.selectionModel().currentChanged.connect(self._selected)
            self.table.propertiesRequested.connect(
                lambda node: self.propertiesRequested.emit(self.tree, node)
            )
            self.table.contextMenuRequested.connect(
                lambda node, point: self.contextMenuRequested.emit(self.tree, node, point)
            )
            self._restore_selection(result)
            if scrolled is not None:
                self.table.doItemsLayout()
                self.table.verticalScrollBar().setValue(scrolled[0])
                self.table.horizontalScrollBar().setValue(scrolled[1])
            if focused:
                self.table.setFocus()
            self.message.hide()
            self.ready.emit()
        self._submit_pending()

    def _restore_selection(self, result: _PreparedView) -> None:
        table = self.table
        if table is None or not table.tree_model.rowCount():
            return
        model = table.tree_model
        focused_row = model.row_of(result.focused) if result.focused is not None else None
        table.setCurrentIndex(model.index(focused_row or 0, 0))
        if not result.selected:
            return
        selection = QItemSelection()
        for node in result.selected:
            row = model.row_of(node)
            if row is not None:
                index = model.index(row, 0)
                selection.select(index, index)
        if not selection.isEmpty():
            table.selectionModel().select(
                selection,
                QItemSelectionModel.SelectionFlag.ClearAndSelect
                | QItemSelectionModel.SelectionFlag.Rows,
            )

    def _failed(self, job: object, message: str) -> None:
        if isinstance(job, _ViewJob) and job.owner is self._owner:
            self._building = False
            if job.generation == self._generation:
                self.message.setText(
                    _("Could not prepare tree: {error}").format(error=_display_text(message))
                )
                self.message.show()
            self._submit_pending()

    def select_node(self, node: int) -> None:
        """Select a node, preparing hidden ancestors off-thread when needed."""
        if self._building and self.requested_tree is not None:
            self.set_tree(self.requested_tree, selected_node=node)
            return
        if self.table is not None and self.tree is self.requested_tree:
            row = self.table.tree_model.row_of(node)
            if row is not None:
                self.table.setCurrentIndex(self.table.tree_model.index(row, 0))
                self.table.scrollTo(self.table.currentIndex())
                return
        if self.requested_tree is not None:
            self.set_tree(self.requested_tree, selected_node=node)

    def focused_selection(self) -> tuple[api.Tree | None, tuple[int, ...]]:
        """Return the rows that keyboard file actions apply to."""
        if self.table is None or self.tree is not self.requested_tree:
            return None, ()
        return self.tree, focused_nodes(self.table, self.table.tree_model.node_at)

    def set_filter(self, spec: api.FilterSpec | None) -> None:
        """Retain the latest valid filter across pending snapshots and new scans.

        Filtering visits the whole tree, so prepare the filtered view off the GUI thread.
        """
        if spec == self._filter:
            return
        self._filter = spec
        tree = self.requested_tree
        if tree is None:
            return
        node, state = self._request if self._building else (None, None)
        if node is None or state is not None:
            state = self.capture_state(tree) or state
        if state is not None:
            self.restore_tree(tree, state)
        else:
            self._request_view(tree, node)

    def refresh_units(self) -> None:
        """Reformat cached table values and the current selection details."""
        if self.table is not None:
            self.table.tree_model.set_units(self._settings.units, self._settings.unit_style)
            self._selected(self.table.currentIndex(), QModelIndex(), notify=False)

    def _selected(
        self, current: QModelIndex, previous: QModelIndex, *, notify: bool = True
    ) -> None:
        if self.table is None or self.tree is None or not current.isValid():
            return
        row = self.table.tree_model.row_data(current.row())
        if self._building and self.tree is self.requested_tree and previous.isValid():
            state = self.capture_state(self.tree)
            if state is not None:
                self.restore_tree(self.tree, state)
        self.breadcrumb.set_node(self.tree, row[0])
        model = self.table.tree_model
        facts = [
            (_("Size"), model.display_value(row, ColumnId.SIZE)),
            (_("Allocated"), model.display_value(row, ColumnId.ALLOC)),
            (_("Parent share"), model.display_value(row, ColumnId.PCT_PARENT)),
        ]
        folder = bool(row[13] & api.NodeFlags.DIR)
        if folder:
            facts += [
                (_("Files"), model.display_value(row, ColumnId.FILES)),
                (_("Folders"), model.display_value(row, ColumnId.DIRS)),
            ]
        facts.append((_("Modified"), model.display_value(row, ColumnId.MTIME)))
        icon = self._icons.folder(self.palette()) if folder else self._icons.category(row[14])
        self.details.show_item(_display_text(row[4]), icon, facts)
        if notify:
            self.nodeSelected.emit(self.tree, row[0])
