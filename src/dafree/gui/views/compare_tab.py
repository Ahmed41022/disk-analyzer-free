"""Pick two recorded scans and display their comparison."""

from __future__ import annotations

from functools import partial
from pathlib import Path

from PySide6.QtCore import QModelIndex, Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from dafree import api
from dafree.gui import _display_text
from dafree.gui.controllers.task_runner import TaskRunner
from dafree.gui.models.diff_model import DiffModel, status_label
from dafree.gui.widgets.controls import MessageLabel, controls_row
from dafree.gui.widgets.table_style import prepare_table
from dafree.i18n import _
from dafree.settings import Settings


def _prepare(old: Path, new: Path | api.Tree, minimum: int) -> api.DiffView:
    baseline = api.load_snapshot(old)
    current = api.load_snapshot(new) if isinstance(new, Path) else new
    return api.compare_trees(baseline, current, min_abs_delta=minimum, prune_unchanged=False).view()


class _ComparisonTable(QTableView):
    """Provide keyboard disclosure for the paged hierarchy."""

    disclosureRequested = Signal(int, bool)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        index = self.currentIndex()
        if index.isValid() and event.key() in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            expand = event.key() == Qt.Key.Key_Right
            if self.layoutDirection() == Qt.LayoutDirection.RightToLeft:
                expand = not expand
            self.disclosureRequested.emit(index.row(), expand)
            event.accept()
            return
        super().keyPressEvent(event)


_PICKER_WIDTH = 300


class CompareTab(QWidget):
    """Open snapshots and compare them with a file or the latest completed scan."""

    ready = Signal()

    def __init__(
        self,
        settings: Settings,
        runner: TaskRunner,
        parent: QWidget | None = None,
        *,
        snapshot_directory: Path | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("tab.compare")
        self._runner, self._settings = runner, settings
        self._snapshot_directory = snapshot_directory
        self._old: Path | None = None
        self._new: Path | None = None
        self._current: api.Tree | None = None
        self._job: object | None = None
        self._has_result = False

        self.old_button = QPushButton(_("Choose snapshot…"), self)
        self.old_button.setAccessibleName(_("Choose baseline snapshot"))
        self.old_button.clicked.connect(self._choose_old)
        self.new_button = QPushButton(_("Choose snapshot…"), self)
        self.new_button.setAccessibleName(_("Choose comparison snapshot"))
        self.new_button.clicked.connect(self._choose_new)
        self.use_current = QCheckBox(_("Use current scan"), self)
        self.use_current.toggled.connect(self._sync_controls)
        line = QHBoxLayout()
        line.addWidget(self.new_button)
        line.addWidget(self.use_current)
        self._build_status()
        self.minimum = QLineEdit(self)
        self.minimum.setPlaceholderText(_("No minimum"))
        self.minimum.returnPressed.connect(self.compare)
        self.compare_button = QPushButton(_("Compare"), self)
        self.compare_button.clicked.connect(self.compare)
        self.compare_button.setObjectName("primary")
        for button in (self.old_button, self.new_button):
            button.setProperty("picker", True)
            button.setFixedWidth(_PICKER_WIDTH)
        self.minimum.setFixedWidth(_PICKER_WIDTH)
        form = QFormLayout()
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.FieldsStayAtSizeHint)
        form.addRow(_("Baseline"), self.old_button)
        form.addRow(_("Compare with"), line)
        form.addRow(_("Minimum size change"), self.minimum)
        form.addRow("", self.compare_button)
        self.message = MessageLabel(_("Choose a baseline and a comparison scan."), self)

        self.model = DiffModel(settings, self)
        self.table = self._build_table()
        layout = QVBoxLayout(self)
        layout.addLayout(form)
        layout.addWidget(self.message)
        layout.addLayout(controls_row((_("Status"), self.status)))
        layout.addWidget(self.table, 1)

        runner.finished.connect(self._finished)
        runner.failed.connect(self._failed)
        self._sync_controls()

    def _build_status(self) -> None:
        self.status = QComboBox(self)
        self.status.setAccessibleName(_("Status"))
        self.status.addItem(_("All statuses"), None)
        for status in api.DiffStatus:
            self.status.addItem(status_label(status), status)
        self.status.currentIndexChanged.connect(self._filter_status)

    def _build_table(self) -> _ComparisonTable:
        table = _ComparisonTable(self)
        table.setModel(self.model)
        table.setTabKeyNavigation(False)
        table.setAccessibleName(_("Snapshot comparison"))
        table.setAlternatingRowColors(True)
        table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        table.setWordWrap(False)
        prepare_table(table, "comfortable")
        header = table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.resizeSection(0, 270)
        for column in (3, 4):  # The headings of the changes are longer than their values.
            header.resizeSection(column, 130)
        header.setStretchLastSection(True)
        table.setSortingEnabled(True)
        table.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        table.doubleClicked.connect(self._toggle)
        table.disclosureRequested.connect(self._expand)
        return table

    def set_current(self, tree: api.Tree | None) -> None:
        """Make the latest completed scan available as the comparison source."""
        self._current = tree
        if tree is None and self.use_current.isChecked():
            self.use_current.setChecked(False)
        self._sync_controls()

    def set_baseline(self, path: Path) -> None:
        """Use the specified file for the old side of the comparison."""
        self._old = path
        self._label_source(self.old_button, path)
        self._sync_controls()

    def set_snapshot(self, path: Path) -> None:
        """Use the specified snapshot for the new side."""
        self._new = path
        self.use_current.setChecked(False)
        self._label_source(self.new_button, path)
        self._sync_controls()

    @staticmethod
    def _label_source(button: QPushButton, path: Path) -> None:
        button.setText(_display_text(path.name))
        button.setToolTip(_display_text(str(path)))

    def _pick(self) -> Path | None:
        start = str(self._snapshot_directory) if self._snapshot_directory else ""
        filename, _selected = QFileDialog.getOpenFileName(
            self, _("Open snapshot"), start, _("Snapshots (*.dafsnap)")
        )
        return Path(filename) if filename else None

    def _choose_old(self) -> None:
        if path := self._pick():
            self.set_baseline(path)

    def _choose_new(self) -> None:
        if path := self._pick():
            self.set_snapshot(path)

    def _selection(self) -> Path | api.Tree | None:
        return self._current if self.use_current.isChecked() else self._new

    def _sync_controls(self) -> None:
        idle = self._job is None
        self.old_button.setEnabled(idle)
        self.new_button.setEnabled(idle and not self.use_current.isChecked())
        self.use_current.setEnabled(idle and self._current is not None)
        self.minimum.setEnabled(idle)
        self.compare_button.setEnabled(
            idle and self._old is not None and self._selection() is not None
        )

    def _filter_status(self) -> None:
        index = self.status.currentIndex()
        self.model.set_status(None if index <= 0 else tuple(api.DiffStatus)[index - 1])
        if self._has_result and self._job is None:
            self._show_result_message()

    def compare(self) -> None:
        """Prepare the selected comparison off the GUI thread."""
        new = self._selection()
        if self._job is not None or self._old is None or new is None:
            return
        text = self.minimum.text().strip()
        try:
            minimum = api.parse_size(text, self._settings.unit_style) if text else 0
        except (OverflowError, ValueError):
            self.message.setText(_("Enter a valid size for the minimum change."))
            return
        self._job = object()
        self._sync_controls()
        self.message.setText(_("Comparing scans…"))
        self._runner.submit(partial(_prepare, self._old, new, minimum), task_id=self._job)

    def _finished(self, job: object, result: object) -> None:
        if job is self._job and isinstance(result, api.DiffView):
            self._job = None
            self._sync_controls()
            self._has_result = True
            self.model.set_view(result)
            self._show_result_message()
            self.ready.emit()

    def _show_result_message(self) -> None:
        self.message.setText("" if self.model.rowCount() else _("No matching changes."))

    def clear(self) -> None:
        """Release the latest completed scan and the open comparison."""
        self._has_result = False
        self.set_current(None)
        self.model.clear()

    def _failed(self, job: object, message: str) -> None:
        if job is self._job:
            self._job = None
            self._sync_controls()
            self.message.setText(_("Could not compare scans: {error}").format(error=message))

    def _toggle(self, current: QModelIndex) -> None:
        row = self.model.row(current.row())
        if row is not None:
            self._expand(current.row(), not row.expanded)

    def _expand(self, row: int, expanded: bool) -> None:
        if self.model.set_expanded(row, expanded):
            self.table.setCurrentIndex(self.model.index(row, 0))
