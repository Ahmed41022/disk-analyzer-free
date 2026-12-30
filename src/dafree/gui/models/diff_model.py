"""Page and format comparison rows for the desktop tree table."""

from __future__ import annotations

from PySide6.QtCore import (
    QAbstractTableModel,
    QLocale,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    Qt,
)
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

from dafree import api
from dafree.gui import _display_text, _format_size
from dafree.gui.widgets.table_style import NUMBER
from dafree.i18n import _
from dafree.settings import Settings

type Index = QModelIndex | QPersistentModelIndex

_ROOT_INDEX = QModelIndex()
_PAGE_SIZE = 128
_MAX_INDENT = 20
_DELTA_COLUMNS = (api.DiffSortKey.DELTA, api.DiffSortKey.DELTA_PERCENT)
_DARK_BASE = 128


def status_label(status: api.DiffStatus) -> str:
    """Translate the comparison status displayed on screen."""
    return {
        api.DiffStatus.ADDED: _("Added"),
        api.DiffStatus.REMOVED: _("Removed"),
        api.DiffStatus.GROWN: _("Grown"),
        api.DiffStatus.SHRUNK: _("Shrunk"),
        api.DiffStatus.UNCHANGED: _("Unchanged"),
    }[status]


class DiffModel(QAbstractTableModel):
    """Expose a bounded window into the expanded native comparison."""

    def __init__(self, settings: Settings, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._settings = settings
        self._view: api.DiffView | None = None
        self._status: api.DiffStatus | None = None
        self._sort_key, self._descending = api.DiffSortKey.NAME, False
        self._first = -1
        self._rows: list[api.DiffRow] = []

    def _invalidate(self) -> None:
        self._first, self._rows = -1, []

    def clear(self) -> None:
        """Release the current comparison and cached rows."""
        self.beginResetModel()
        self._view = None
        self._invalidate()
        self.endResetModel()

    def set_view(self, view: api.DiffView) -> None:
        """Replace the rows and reapply the current sort and status."""
        view.set_status(self._status)
        view.set_sort(self._sort_key, self._descending)
        self.beginResetModel()
        self._view = view
        self._invalidate()
        self.endResetModel()

    def set_status(self, status: api.DiffStatus | None) -> None:
        """Keep matching rows and the ancestors needed to show them."""
        self._status = status
        if self._view is not None:
            self.beginResetModel()
            self._view.set_status(status)
            self._invalidate()
            self.endResetModel()

    def rowCount(self, parent: Index = _ROOT_INDEX) -> int:
        return 0 if self._view is None or parent.isValid() else len(self._view)

    def columnCount(self, parent: Index = _ROOT_INDEX) -> int:
        return 0 if parent.isValid() else len(api.DiffSortKey)

    def headerData(
        self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole
    ) -> str | int | None:
        if (
            orientation == Qt.Orientation.Horizontal
            and role == Qt.ItemDataRole.TextAlignmentRole
            and api.DiffSortKey(section) not in (api.DiffSortKey.NAME, api.DiffSortKey.STATUS)
        ):
            return NUMBER
        if orientation != Qt.Orientation.Horizontal or role != Qt.ItemDataRole.DisplayRole:
            return None
        headers = (
            _("Name"),
            _("Old size"),
            _("New size"),
            _("Size change"),
            _("Percent change"),
            _("Status"),
        )
        return headers[section] if 0 <= section < len(headers) else None

    def row(self, position: int) -> api.DiffRow | None:
        """Look up one row, loading its page on demand."""
        if self._view is None or not 0 <= position < len(self._view):
            return None
        start = position - position % _PAGE_SIZE
        if self._first != start:
            self._rows = self._view.rows(start, _PAGE_SIZE)
            self._first = start
        return self._rows[position - start]

    def set_expanded(self, position: int, expanded: bool) -> bool:
        """Expand or collapse a visible row and invalidate the current page."""
        row = self.row(position)
        if self._view is None or row is None or not row.has_children or row.expanded == expanded:
            return False
        self.beginResetModel()
        self._view.set_expanded(row, expanded)
        self._invalidate()
        self.endResetModel()
        return True

    def sort(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder) -> None:
        if not 0 <= column < len(api.DiffSortKey):
            return
        self._sort_key = api.DiffSortKey(column)
        self._descending = order == Qt.SortOrder.DescendingOrder
        if self._view is not None:
            self.beginResetModel()
            self._view.set_sort(self._sort_key, self._descending)
            self._invalidate()
            self.endResetModel()

    def refresh_settings(self) -> None:
        """Reformat visible sizes when the display settings change."""
        if self.rowCount():
            self.dataChanged.emit(self.index(0, 1), self.index(self.rowCount() - 1, 4))

    def _size(self, value: int) -> str:
        return _format_size(value, self._settings.units, self._settings.unit_style)

    def data(self, index: Index, role: int = Qt.ItemDataRole.DisplayRole) -> object:
        if not index.isValid() or (row := self.row(index.row())) is None:
            return None
        key = api.DiffSortKey(index.column())
        if role == Qt.ItemDataRole.TextAlignmentRole and key not in (
            api.DiffSortKey.NAME,
            api.DiffSortKey.STATUS,
        ):
            return Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        if role == Qt.ItemDataRole.ForegroundRole and key in _DELTA_COLUMNS and row.delta:
            dark = QApplication.palette().color(QPalette.ColorRole.Base).lightness() < _DARK_BASE
            # Growth uses up space, which is rarely what people hope to see here.
            grown = "#ff9b9a" if dark else "#a52629"
            freed = "#76d892" if dark else "#1a6d39"
            return QColor(grown if row.delta > 0 else freed)
        if role == Qt.ItemDataRole.ToolTipRole and key is api.DiffSortKey.NAME:
            return _display_text(row.name)
        if role != Qt.ItemDataRole.DisplayRole:
            return None
        return self._display(key, row)

    def _display(self, key: api.DiffSortKey, row: api.DiffRow) -> str:
        match key:
            case api.DiffSortKey.NAME:
                arrow = ("▾ " if row.expanded else "▸ ") if row.has_children else "  "
                return "  " * min(row.depth, _MAX_INDENT) + arrow + _display_text(row.name)
            case api.DiffSortKey.OLD_SIZE | api.DiffSortKey.NEW_SIZE:
                return self._size(row.old_size if key is api.DiffSortKey.OLD_SIZE else row.new_size)
            case api.DiffSortKey.DELTA:
                sign = "↑ +" if row.delta > 0 else "↓ -" if row.delta < 0 else ""
                return sign + self._size(abs(row.delta))
            case api.DiffSortKey.DELTA_PERCENT:
                if row.delta_percent is None:
                    return "—"
                sign = "+" if row.delta_percent > 0 else ""
                return sign + QLocale().toString(row.delta_percent, "f", 1) + "%"
            case api.DiffSortKey.STATUS:
                return status_label(row.status)
