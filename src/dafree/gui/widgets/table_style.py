"""One look for every table of results."""

from __future__ import annotations

from typing import Literal

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHeaderView, QTableView

type Density = Literal["compact", "comfortable"]

NAME_WIDTH = 240
NUMBER = int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
_HEIGHTS: dict[Density, int] = {"compact": 26, "comfortable": 32}


def set_density(table: QTableView, density: Density) -> None:
    """Change the height of all rows without storing one for each."""
    table.verticalHeader().setDefaultSectionSize(_HEIGHTS[density])


def align_header(table: QTableView) -> None:
    """Start headings where their column starts, and keep them the same for any selection."""
    header = table.horizontalHeader()
    header.setHighlightSections(False)
    header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeading | Qt.AlignmentFlag.AlignVCenter)


def prepare_table(table: QTableView, density: Density, *, first_column: int | None = None) -> None:
    """Apply the shared header, padding and row height to a table with standard cells."""
    table.setObjectName("list")
    align_header(table)
    vertical = table.verticalHeader()
    vertical.hide()
    vertical.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
    set_density(table, density)
    if first_column is not None:
        table.setColumnWidth(0, first_column)
