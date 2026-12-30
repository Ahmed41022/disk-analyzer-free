"""Horizontal QPainter bars using the same values and keyboard actions as the pie."""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QWidget

from dafree.gui import _display_text
from dafree.gui.accessibility import paint_canvas_focus
from dafree.gui.theme.palette import colours_of
from dafree.gui.widgets.pie_chart import _ChartWidget
from dafree.i18n import _
from dafree.settings import Settings

_BAR = 8
_LABEL_GAP = 4
_ROW_GAP = 12


class BarChart(_ChartWidget):
    """Draw bounded proportional bars with localized full-value legend text."""

    def __init__(
        self, settings: Settings, parent: QWidget | None = None, *, categories: bool = True
    ) -> None:
        super().__init__(settings, parent)
        # Colours help only where another chart uses the same ones.
        self._categories = categories
        self._title = _("Bar chart")
        self.setAccessibleName(self._title)

    def _row_height(self) -> int:
        return self.fontMetrics().height() + _LABEL_GAP + _BAR + _ROW_GAP

    def _row(self, index: int) -> QRectF:
        return QRectF(
            8, 12 + index * self._row_height(), max(1, self.width() - 16), self._row_height()
        )

    def _label_rect(self, index: int) -> QRectF:
        return self._row(index)

    def slice_rect(self, index: int) -> QRectF:
        """Return the visible bar's logical rectangle."""
        if not 0 <= index < len(self.slices):
            raise IndexError(index)
        row = self._row(index)
        maximum = max(item.value for item in self.slices)
        return QRectF(
            row.left(),
            row.top() + self.fontMetrics().height() + _LABEL_GAP,
            max(_BAR, row.width() * self.slices[index].value / maximum),
            _BAR,
        )

    def _hit(self, point: QPointF) -> int | None:
        return next(
            (index for index in range(len(self.slices)) if self._row(index).contains(point)), None
        )

    def _paint_bar(self, painter: QPainter, index: int) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        bar, colours = self.slice_rect(index), colours_of(self.palette())
        if self._categories:
            painter.setPen(QPen(QColor(colours.outline), 1))
            painter.setBrush(self._color(index))
            painter.drawRoundedRect(bar.adjusted(0.5, 0.5, -0.5, -0.5), _BAR / 2, _BAR / 2)
        else:
            row = self._row(index)
            painter.setPen(Qt.PenStyle.NoPen)
            for area, colour in (
                (QRectF(row.left(), bar.top(), row.width(), _BAR), colours.line),
                (bar, colours.accent),
            ):
                painter.setBrush(QColor(colour))
                painter.drawRoundedRect(area, _BAR / 2, _BAR / 2)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)

    def paintEvent(self, event: QPaintEvent) -> None:
        """Paint labels above bars so text remains legible on both theme palettes."""
        painter = QPainter(self)
        if not self._background(painter):
            return
        for index, label in enumerate(self.slice_labels()):
            row = self._row(index)
            self._paint_bar(painter, index)
            painter.setPen(self.palette().text().color())
            text = self.fontMetrics().elidedText(
                _display_text(label), Qt.TextElideMode.ElideMiddle, int(row.width())
            )
            painter.drawText(
                row.adjusted(0, 0, 0, self.fontMetrics().height() - self._row_height()),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                text,
            )
            if index == self.selected_index:
                painter.setPen(QPen(self.palette().accent().color(), 2))
                painter.drawRect(row.adjusted(1, 1, -1, -1))
        paint_canvas_focus(self, painter)
