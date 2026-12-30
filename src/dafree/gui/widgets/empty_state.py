"""A centred message for a view that has nothing to show yet."""

from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QVBoxLayout, QWidget

from dafree.gui.theme.icons import line_icon
from dafree.i18n import _

_ICON = 48
_TITLE_SCALE = 1.35


class EmptyState(QFrame):
    """Explain the next step, or that the first results are on their way."""

    newScanRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        self._icon = QLabel(self)
        self.title = QLabel(self)
        font = self.title.font()
        font.setPointSizeF(font.pointSizeF() * _TITLE_SCALE)
        font.setBold(True)
        self.title.setFont(font)
        self.hint = QLabel(self)
        self.hint.setObjectName("muted")
        self.button = QPushButton(_("New scan"), self)
        self.button.setObjectName("primary")
        self.button.clicked.connect(self.newScanRequested)
        layout.addStretch()
        for widget in (self._icon, self.title, self.hint, self.button):
            if isinstance(widget, QLabel):
                widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
                widget.setWordWrap(widget is not self._icon)
                layout.addWidget(widget)
            else:
                layout.addSpacing(6)
                layout.addWidget(widget, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch()
        self._draw_icon()
        self.set_scanning(False)

    def set_scanning(self, scanning: bool) -> None:
        """Switch between the invitation to scan and the wait for the first folders."""
        if scanning:
            self.title.setText(_("Scanning…"))
            self.hint.setText(_("Folders appear here as they are found."))
        else:
            self.title.setText(_("See what uses your disk space"))
            self.hint.setText(_("Start a scan, or double-click a volume in the sidebar."))
        self.button.setVisible(not scanning)

    def _draw_icon(self) -> None:
        icon = line_icon(
            "drive", self.palette(), size=_ICON, role=QPalette.ColorRole.PlaceholderText
        )
        self._icon.setPixmap(icon.pixmap(_ICON, _ICON))

    def changeEvent(self, event: QEvent) -> None:
        """Redraw the icon for a new theme."""
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and hasattr(self, "button"):
            self._draw_icon()
