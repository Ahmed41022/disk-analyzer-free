"""Sidebar navigation for the result views."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QEvent, QSignalBlocker, QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPalette
from PySide6.QtWidgets import QFrame, QListWidget, QListWidgetItem, QTabWidget, QWidget

from dafree.gui.theme.icons import has_line_icon, line_icon
from dafree.i18n import _

_ICON = 18
_ROW = 31
_PAGE_TOP = 6


def fit_to_rows(view: QListWidget) -> None:
    """Show every row without an inner scroll bar; the sidebar scrolls as a whole."""
    height = sum(view.sizeHintForRow(row) for row in range(view.count()))
    margins = view.contentsMargins()  # These include the frame.
    view.setFixedHeight(height + margins.top() + margins.bottom())


def align_page(page: QWidget) -> None:
    """Give a view the same edges as the cards above it."""
    layout = page.layout()
    if layout is not None:
        layout.setContentsMargins(0, _PAGE_TOP, 0, 0)


class ViewStack(QTabWidget):
    """Hold the views without a tab bar and report changes to their titles and availability."""

    viewsChanged = Signal()
    focusLost = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("views")
        self.setDocumentMode(True)
        self.tabBar().hide()
        # Tab would get stuck on the hidden bar, to which Qt passes the focus.
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)

    def setCurrentIndex(self, index: int) -> None:
        """Report when the keyboard focus was in the view that closes.

        Qt would pass it to the next control in the window, which is in the status bar.
        """
        focus = self.window().focusWidget()
        leaving = index != self.currentIndex() and focus is not None and self.isAncestorOf(focus)
        super().setCurrentIndex(index)
        if leaving:
            self.focusLost.emit()

    def tabInserted(self, index: int) -> None:
        """Keep the bar hidden, because Qt shows it again with the first page."""
        super().tabInserted(index)
        self.tabBar().hide()
        self.viewsChanged.emit()

    def tabRemoved(self, index: int) -> None:
        """Report a removed page."""
        super().tabRemoved(index)
        self.viewsChanged.emit()

    def setTabEnabled(self, index: int, enabled: bool) -> None:
        """Report whether a view can be opened."""
        super().setTabEnabled(index, enabled)
        self.viewsChanged.emit()

    def setTabText(self, index: int, text: str) -> None:
        """Report a new title."""
        super().setTabText(index, text)
        self.viewsChanged.emit()

    def setTabToolTip(self, index: int, tip: str) -> None:
        """Report a new description."""
        super().setTabToolTip(index, tip)
        self.viewsChanged.emit()


class ViewList(QListWidget):
    """List the views of a stack; the arrow keys and clicks open one."""

    def __init__(
        self, stack: ViewStack, key_at: Callable[[int], str], parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._stack, self._key_at = stack, key_at
        self._icons: dict[str, QIcon] = {}
        self.setObjectName("views-list")
        self.setAccessibleName(_("Views"))
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setIconSize(QSize(_ICON, _ICON))
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.currentRowChanged.connect(self._open)
        stack.viewsChanged.connect(self.refresh)
        stack.currentChanged.connect(self._follow)
        self.refresh()

    def _open(self, row: int) -> None:
        if row >= 0 and self._stack.isTabEnabled(row):
            self._stack.setCurrentIndex(row)

    def _follow(self, index: int) -> None:
        with QSignalBlocker(self):
            self.setCurrentRow(index)

    def _icon(self, key: str) -> QIcon:
        if key not in self._icons:
            self._icons[key] = line_icon(
                key if has_line_icon(key) else "types",
                self.palette(),
                size=_ICON,
                role=QPalette.ColorRole.PlaceholderText,
            )
        return self._icons[key]

    def refresh(self) -> None:
        """Copy titles, descriptions and availability from the stack."""
        with QSignalBlocker(self):
            while self.count() > self._stack.count():
                self.takeItem(self.count() - 1)
            while self.count() < self._stack.count():
                item = QListWidgetItem(self)
                item.setSizeHint(QSize(0, _ROW))
            for row in range(self.count()):
                item = self.item(row)
                item.setText(self._stack.tabText(row))
                item.setToolTip(self._stack.tabToolTip(row))
                item.setIcon(self._icon(self._key_at(row)))
                flags = Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled
                item.setFlags(flags if self._stack.isTabEnabled(row) else Qt.ItemFlag.NoItemFlags)
            self.setCurrentRow(self._stack.currentIndex())
        fit_to_rows(self)

    def changeEvent(self, event: QEvent) -> None:
        """Redraw the icons in the colours of a new theme."""
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and self.count():
            self._icons.clear()
            self.refresh()
