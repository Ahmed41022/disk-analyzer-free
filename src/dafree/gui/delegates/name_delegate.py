"""Indented names, original category icons, and native expansion affordances."""

from __future__ import annotations

from PySide6.QtCore import QAbstractItemModel, QEvent, QModelIndex, QPersistentModelIndex, QRect, Qt
from PySide6.QtGui import QIcon, QMouseEvent, QPainter, QPalette
from PySide6.QtWidgets import (
    QApplication,
    QStyle,
    QStyledItemDelegate,
    QStyleOption,
    QStyleOptionViewItem,
)

from dafree import api
from dafree.gui.delegates import (
    display_text,
    paint_background,
    paint_context,
    paint_focus,
    paint_text,
)
from dafree.gui.models.tree_model import TreeTableModel
from dafree.gui.theme.icons import svg_icon
from dafree.gui.theme.palette import colours_of

_INDENT = 18
_ICON = 16
_DIRECTORY = int(api.NodeFlags.DIR)
_FOLDER_BACK = (
    "M2.5 6.5A2 2 0 0 1 4.5 4.5H9l2.2 2.3h8.3a2 2 0 0 1 2 2V18a2 2 0 0 1-2 2h-15a2 2 0 0 1-2-2z"
)
_FOLDER_FRONT = "M2.5 10h19v8a2 2 0 0 1-2 2h-15a2 2 0 0 1-2-2z"
_DOCUMENT = "M6 2.5h8l5 5V20a1.5 1.5 0 0 1-1.5 1.5H6A1.5 1.5 0 0 1 4.5 20V4A1.5 1.5 0 0 1 6 2.5z"
_CATEGORY_COLORS = (
    "#619d52",
    "#8c67bd",
    "#bc648e",
    "#b68b43",
    "#5289bf",
    "#4a9b98",
    "#b8724c",
    "#7c80b4",
    "#737e8c",
    "#89919b",
)


class NameIcons:
    """Keep the folder icon and ten document icons, which successive tables can share."""

    def __init__(self) -> None:
        self._folders: dict[str, QIcon] = {}
        self._categories: dict[int, QIcon] = {}

    def folder(self, palette: QPalette) -> QIcon:
        """Return a folder in the folder colour of the active theme."""
        colour = colours_of(palette).folder
        if colour not in self._folders:
            self._folders[colour] = svg_icon(
                f'<path d="{_FOLDER_BACK}" fill="{colour}"/>'
                f'<path d="{_FOLDER_BACK}" fill="#000" fill-opacity=".14"/>'
                f'<path d="{_FOLDER_FRONT}" fill="{colour}"/>',
                _ICON,
            )
        return self._folders[colour]

    def category(self, category: int) -> QIcon:
        """Return the document icon in the category's colour."""
        if category not in self._categories:
            colour = _CATEGORY_COLORS[category % len(_CATEGORY_COLORS)]
            self._categories[category] = svg_icon(
                f'<path d="{_DOCUMENT}" fill="{colour}"/>'
                '<path d="M14 2.5l5 5h-5z" fill="#fff" fill-opacity=".5"/>',
                _ICON,
            )
        return self._categories[category]


class NameDelegate(QStyledItemDelegate):
    """Render only visible names, chevrons and icons."""

    def __init__(
        self, parent: TreeTableModel | None = None, *, icons: NameIcons | None = None
    ) -> None:
        super().__init__(parent)
        self._icons = icons if icons is not None else NameIcons()

    @staticmethod
    def chevron_element(expanded: bool, direction: Qt.LayoutDirection) -> QStyle.PrimitiveElement:
        """Mirror the closed chevron while retaining the downward open chevron."""
        if expanded:
            return QStyle.PrimitiveElement.PE_IndicatorArrowDown
        return (
            QStyle.PrimitiveElement.PE_IndicatorArrowLeft
            if direction == Qt.LayoutDirection.RightToLeft
            else QStyle.PrimitiveElement.PE_IndicatorArrowRight
        )

    @staticmethod
    def chevron_rect(option: QStyleOptionViewItem, depth: int) -> QRect:
        """Return the same mirrored hit rectangle used by painting."""
        logical = QRect(
            option.rect.left() + 3 + depth * _INDENT,
            option.rect.top(),
            _INDENT,
            option.rect.height(),
        )
        return QStyle.visualRect(option.direction, option.rect, logical)

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        """Paint a mirrored chevron, type icon, and end-elided native display name."""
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
        style = item.widget.style() if item.widget else QApplication.style()
        painter.save()
        painter.setClipRect(rect)
        paint_background(painter, item, state)
        if value[2]:
            arrow = QStyleOption()
            arrow.rect = self.chevron_rect(item, value[1])
            arrow.direction, arrow.palette, arrow.state = direction, item.palette, item.state
            style.drawPrimitive(
                self.chevron_element(value[3], direction), arrow, painter, item.widget
            )
        icon_x = rect.left() + 3 + (value[1] + 1) * _INDENT
        icon_rect = QRect(icon_x, rect.center().y() - _ICON // 2, _ICON, _ICON)
        icon_rect = QStyle.visualRect(direction, rect, icon_rect)
        icon = (
            self._icons.folder(item.palette)
            if value[13] & _DIRECTORY
            else self._icons.category(value[14])
        )
        icon.paint(painter, icon_rect)
        logical = rect.adjusted(3 + (value[1] + 1) * _INDENT + _ICON + 5, 0, -4, 0)
        text_rect = QStyle.visualRect(direction, rect, logical)
        metrics = frame.metrics if frame is not None else item.fontMetrics
        text = metrics.elidedText(text, Qt.TextElideMode.ElideRight, max(0, text_rect.width()))
        paint_text(painter, item, text_rect, text, state=state)
        paint_focus(painter, item, state)
        painter.restore()

    def editorEvent(
        self,
        event: QEvent,
        model: QAbstractItemModel,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> bool:
        """Toggle only a left-button release inside the painted chevron."""
        if (
            isinstance(event, QMouseEvent)
            and event.type() == QEvent.Type.MouseButtonRelease
            and event.button() == Qt.MouseButton.LeftButton
            and isinstance(model, TreeTableModel)
        ):
            value = index.data(TreeTableModel.ROW_ROLE)
            if (
                value
                and value[2]
                and self.chevron_rect(option, value[1]).contains(event.position().toPoint())
            ):
                model.toggle(index.row())
                return True
        return super().editorEvent(event, model, option, index)
