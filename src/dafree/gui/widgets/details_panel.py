"""Facts about the selected item beside the tree."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from dafree.gui.widgets.breadcrumb import ElidedPathLabel
from dafree.i18n import _

_ICON = 18
_MARGIN = 14


class DetailsPanel(QFrame):
    """Show a name with its icon and pairs of captions and values."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("card")
        self.setMinimumWidth(200)
        self._facts: list[tuple[str, str]] = []
        self._name = ""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(_MARGIN, _MARGIN, _MARGIN, _MARGIN)
        layout.setSpacing(12)
        heading = QHBoxLayout()
        self._icon = QLabel(self)
        self.name_label = ElidedPathLabel(self)
        self.name_label.setObjectName("strong")
        heading.addWidget(self._icon)
        heading.addWidget(self.name_label, 1)
        layout.addLayout(heading)
        self._grid = QGridLayout()
        self._grid.setHorizontalSpacing(12)
        self._grid.setVerticalSpacing(8)
        self._grid.setColumnStretch(1, 1)
        layout.addLayout(self._grid)
        layout.addStretch()
        self._labels: list[tuple[QLabel, QLabel]] = []

    def _pair(self, index: int) -> tuple[QLabel, QLabel]:
        while len(self._labels) <= index:
            caption, value = QLabel(self), QLabel(self)
            caption.setObjectName("muted")
            value.setAlignment(Qt.AlignmentFlag.AlignTrailing | Qt.AlignmentFlag.AlignVCenter)
            for column, label in enumerate((caption, value)):
                label.setTextFormat(Qt.TextFormat.PlainText)
                self._grid.addWidget(label, len(self._labels), column)
            self._labels.append((caption, value))
        return self._labels[index]

    def show_item(self, name: str, icon: QIcon, facts: list[tuple[str, str]]) -> None:
        """Replace all facts. The labels are reused, because a scan updates them every second."""
        self._name, self._facts = name, facts
        self.name_label.set_path(name)
        self._icon.setPixmap(icon.pixmap(_ICON, _ICON))
        for index, (caption, value) in enumerate(facts):
            labels = self._pair(index)
            labels[0].setText(caption)
            labels[1].setText(value)
        for index, pair in enumerate(self._labels):
            for label in pair:
                label.setVisible(index < len(facts))
        self.setAccessibleName(self.text())

    def text(self) -> str:
        """Return everything the panel shows, one fact per line."""
        lines = [
            _("{caption}: {value}").format(caption=caption, value=value)
            for caption, value in self._facts
        ]
        return "\n".join([self._name, *lines])
