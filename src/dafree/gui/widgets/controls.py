"""Shared layout for the options above a view."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QAbstractSpinBox, QComboBox, QHBoxLayout, QLabel, QLineEdit, QWidget

_GAP = 8
_GROUP_GAP = 18
_COMBO_WIDTH = 150
_NUMBER_INDENT = 7


def controls_row(*groups: tuple[str | QWidget, ...]) -> QHBoxLayout:
    """Line up groups of captions and controls at the leading edge, at their natural width."""
    row = QHBoxLayout()
    row.setSpacing(_GAP)
    for index, group in enumerate(groups):
        if index:
            row.addSpacing(_GROUP_GAP - _GAP)
        for item in group:
            if isinstance(item, str):
                caption = QLabel(item)
                caption.setObjectName("muted")
                row.addWidget(caption)
                continue
            if isinstance(item, QComboBox):
                item.setMinimumWidth(_COMBO_WIDTH)
            row.addWidget(item)
    row.addStretch(1)
    return row


def indent_number(field: QAbstractSpinBox) -> None:
    """Start the text where other fields do; the stylesheet cannot move it."""
    editor = field.findChild(QLineEdit)
    if editor is not None:
        editor.setTextMargins(_NUMBER_INDENT, 0, _NUMBER_INDENT, 0)


class MessageLabel(QLabel):
    """Take no space while there is nothing to say."""

    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setWordWrap(True)
        self.setText(text)

    def setText(self, text: str) -> None:
        """Show the message, or hide the label with an empty one."""
        super().setText(text)
        self.setVisible(bool(text))
