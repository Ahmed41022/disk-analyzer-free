"""Direction-aware percentage bars beside localized numbers."""

from PySide6.QtCore import QModelIndex, QObject, QPersistentModelIndex, QRect, QSize, Qt
from PySide6.QtGui import QPainter, QPalette
from PySide6.QtWidgets import QStyle, QStyledItemDelegate, QStyleOptionViewItem

from dafree.gui.delegates import (
    TextCache,
    display_text,
    paint_background,
    paint_context,
    paint_focus,
)
from dafree.gui.models.tree_model import TreeTableModel

_ALIGN_RIGHT = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter


_BAR_HEIGHT = 6
_GAP = 8
_TRACK_ALPHA = 60
# Narrower bars say too little next to the number.
_MINIMUM_BAR = 24


class PercentDelegate(QStyledItemDelegate):
    """Paint one inexpensive bar per visible percentage cell."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._texts = TextCache()

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        """Draw the bar from the leading edge and the number at the trailing edge."""
        frame = paint_context(option)
        model = frame.model if frame is not None else index.model()
        if not isinstance(model, TreeTableModel):
            return
        value = frame.row if frame is not None else model.row_data(index.row())
        item = option
        rect = frame.rect if frame is not None else option.rect
        direction = frame.direction if frame is not None else option.direction
        state = frame.state if frame is not None else option.state.value
        text = (
            model.display_value(value, frame.column) if frame is not None else display_text(index)
        )
        painter.save()
        painter.setClipRect(rect)
        paint_background(painter, item, state)
        metrics = frame.metrics if frame is not None else item.fontMetrics
        width = rect.width() - metrics.horizontalAdvance(model.widest_percent) - 3 * _GAP
        if width >= _MINIMUM_BAR:
            palette = item.palette
            track = palette.color(QPalette.ColorRole.PlaceholderText)
            track.setAlpha(_TRACK_ALPHA)
            top = rect.center().y() - _BAR_HEIGHT // 2 + 1
            area = QRect(rect.left() + _GAP, top, width, _BAR_HEIGHT)
            share = min(1.0, max(0.0, value[7]))
            pen = painter.pen()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            for length, colour in (
                (width, track),
                (round(width * share), palette.color(QPalette.ColorRole.Accent)),
            ):
                if length:
                    bar = QRect(area.topLeft(), QSize(max(length, _BAR_HEIGHT), _BAR_HEIGHT))
                    painter.setBrush(colour)
                    painter.drawRoundedRect(
                        QStyle.visualRect(direction, rect, bar), _BAR_HEIGHT / 2, _BAR_HEIGHT / 2
                    )
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
        self._texts.draw(
            painter,
            item,
            rect.adjusted(4, 0, -4, 0),
            text,
            _ALIGN_RIGHT,
        )
        paint_focus(painter, item, state)
        painter.restore()
