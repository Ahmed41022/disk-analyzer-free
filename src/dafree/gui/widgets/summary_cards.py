"""Totals of the current scan above the result views."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import QLocale, Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from dafree import api
from dafree.gui import _display_text, _format_size
from dafree.gui.controllers.task_runner import TaskRunner
from dafree.i18n import _
from dafree.settings import Settings

_VALUE_SCALE = 1.55


@dataclass(frozen=True)
class _LargestJob:
    owner: object
    generation: int


def _largest_folder(tree: api.Tree) -> tuple[str, str] | None:
    """Find the largest folder directly inside the scan targets, as its name and path."""
    best: tuple[int, int] | None = None
    for root in tree.roots():
        for child in tree.children(root):
            node = tree.node(child)
            if (
                node.flags & api.NodeFlags.DIR
                and not node.flags & api.NodeFlags.EXCLUDED
                and (best is None or node.size > best[0])
            ):
                best = (node.size, child)
    return None if best is None else (tree.name(best[1]), tree.path(best[1]))


class SummaryCards(QWidget):
    """Show live totals while scanning and name the largest folder of a finished scan."""

    def __init__(
        self, settings: Settings, runner: TaskRunner, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._settings, self._runner = settings, runner
        self._owner, self._generation, self._size = object(), 0, 0
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(10)
        self._captions: dict[QLabel, str] = {}
        self.total = self._card(_("Total size"))
        self.files = self._card(_("Files"))
        self.dirs = self._card(_("Folders"))
        self.largest = self._card(_("Largest folder"))
        # Numbers keep their full width in a small window; a long name can give way.
        self.largest.setMinimumWidth(1)
        runner.finished.connect(self._found)
        self.reset()

    def _card(self, caption: str) -> QLabel:
        card = QFrame(self)
        card.setObjectName("card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 8, 14, 8)
        layout.setSpacing(0)
        title, value = QLabel(caption, card), QLabel(card)
        title.setObjectName("muted")
        value.setTextFormat(Qt.TextFormat.PlainText)
        # Without this, Latin names and digits stay on the left in right-to-left layouts.
        right = self.layoutDirection() == Qt.LayoutDirection.RightToLeft
        side = Qt.AlignmentFlag.AlignRight if right else Qt.AlignmentFlag.AlignLeft
        for label in (title, value):
            label.setAlignment(
                side | Qt.AlignmentFlag.AlignAbsolute | Qt.AlignmentFlag.AlignVCenter
            )
        font = value.font()
        font.setPointSizeF(font.pointSizeF() * _VALUE_SCALE)
        font.setBold(True)
        value.setFont(font)
        layout.addWidget(title)
        layout.addWidget(value)
        self._layout.addWidget(card, 1)
        self._captions[value] = caption
        return value

    def _show(self, value: QLabel, text: str, tip: str = "") -> None:
        value.setText(text)
        value.setToolTip(tip)
        value.setAccessibleName(
            _("{caption}: {value}").format(caption=self._captions[value], value=text)
        )

    def reset(self) -> None:
        """Clear the totals of an earlier scan."""
        self.set_totals(0, 0, 0)
        self.set_tree(None)

    def set_totals(self, files: int, dirs: int, size: int) -> None:
        """Show counts and bytes in the active locale and units."""
        self._size = size
        self._show(self.files, QLocale().toString(files))
        self._show(self.dirs, QLocale().toString(dirs))
        self.refresh_units()

    def refresh_units(self) -> None:
        """Reformat the total after a units change."""
        self._show(
            self.total, _format_size(self._size, self._settings.units, self._settings.unit_style)
        )

    def set_tree(self, tree: api.Tree | None) -> None:
        """Name the largest folder of a finished scan, or none."""
        self._generation += 1
        self._show(self.largest, "—")
        if tree is not None:
            job = _LargestJob(self._owner, self._generation)
            self._runner.submit(lambda: _largest_folder(tree), task_id=job)

    def _found(self, job: object, result: object) -> None:
        if job == _LargestJob(self._owner, self._generation) and isinstance(result, tuple):
            name, path = result
            self._show(self.largest, _display_text(name), _display_text(path))
