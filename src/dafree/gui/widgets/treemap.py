"""Background-rendered native treemap with device-pixel-aware navigation."""

from __future__ import annotations

import math
from dataclasses import dataclass

from PySide6.QtCore import QEvent, QLocale, QPoint, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPalette,
    QPen,
    QResizeEvent,
)
from PySide6.QtWidgets import QWidget

from dafree import api
from dafree.gui import _display_text, _format_size, _same_node
from dafree.gui.accessibility import AccessibleRect, TreemapAccessibility, paint_canvas_focus
from dafree.gui.controllers.task_runner import TaskRunner
from dafree.i18n import _
from dafree.settings import Settings

_ACCESSIBLE_LIMIT = 50
_RESIZE_DELAY_MS = 150
_LABEL_WIDTH = 64
_LINEAR_LIMIT = 0.04045
# Black and white text have the same contrast at this luminance.
_EQUAL_CONTRAST = 0.179
_MOVE_KEYS = (
    Qt.Key.Key_Left,
    Qt.Key.Key_Right,
    Qt.Key.Key_Up,
    Qt.Key.Key_Down,
    Qt.Key.Key_Home,
    Qt.Key.Key_End,
)
_COLORS = (
    0x0072B2FF,
    0xE69F00FF,
    0x009E73FF,
    0xCC79A7FF,
    0x56B4E9FF,
    0xD55E00FF,
    0xF0E442FF,
    0x999999FF,
)


def _is_light(colour: QColor) -> bool:
    """Return whether black text has more contrast on this colour than white text."""
    channels = (
        value / 12.92 if value <= _LINEAR_LIMIT else ((value + 0.055) / 1.055) ** 2.4
        for value in (colour.redF(), colour.greenF(), colour.blueF())
    )
    red, green, blue = channels
    return bool(0.2126 * red + 0.7152 * green + 0.0722 * blue > _EQUAL_CONTRAST)


def _node_name(tree: api.Tree, node: int) -> str:
    return _("All scan targets") if node == 0 else _display_text(tree.name(node))


@dataclass(frozen=True)
class _RenderJob:
    owner: object
    generation: int


@dataclass(frozen=True)
class _Label:
    rect: QRectF
    name: str
    size: str


@dataclass(frozen=True)
class _Rendered:
    layout: api.TreemapLayout
    buffer: bytes
    width: int
    height: int
    ratio: float
    accessible: tuple[AccessibleRect, ...]
    labels: tuple[_Label, ...]


@dataclass(frozen=True)
class _RenderRequest:
    tree: api.Tree
    root: int
    width: int
    height: int
    ratio: float
    options: api.TreemapOptions
    palette: api.Palette
    cushion: bool
    settings: Settings


def _render(request: _RenderRequest) -> _Rendered:
    layout = api.treemap_layout(
        request.tree, request.root, request.width, request.height, request.options
    )
    buffer = api.treemap_render(layout, request.palette, request.cushion)
    entries, labels = [], []
    for rect in layout._largest_rectangles(_ACCESSIBLE_LIMIT):
        info = request.tree.node(rect.node)
        name = _node_name(request.tree, rect.node)
        size = _format_size(info.size, request.settings.units, request.settings.unit_style)
        area = QRectF(*(value / request.ratio for value in rect[:4]))
        entries.append(
            AccessibleRect(rect.node, _("{name}, {size}").format(name=name, size=size), area)
        )
        if not info.flags & api.NodeFlags.DIR and area.width() >= _LABEL_WIDTH:
            labels.append(_Label(area, name, size))
    return _Rendered(
        layout, buffer, request.width, request.height, request.ratio, tuple(entries), tuple(labels)
    )


class TreemapWidget(QWidget):
    """Render immutable scan snapshots off-thread and select native node identities."""

    ready = Signal()
    nodeSelected = Signal(object)
    zoomChanged = Signal(object)
    contextMenuRequested = Signal(object, object)

    def __init__(
        self, settings: Settings, runner: TaskRunner, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._settings, self._runner = settings, runner
        self._owner, self._generation = object(), 0
        self._building = False
        self._pending = False
        self.tree: api.Tree | None = None
        self.zoom_root: int | None = None
        self.selected_node: int | None = None
        self.layout_result: api.TreemapLayout | None = None
        self.render_buffer = b""
        self._labels: tuple[_Label, ...] = ()
        self.image = QImage()
        self._ratio = 1.0
        self._error = ""
        self._selected_rect = QRectF()
        self.accessibility = TreemapAccessibility(self)
        self.setAccessibleName(_("Treemap"))
        self.setAccessibleDescription(
            _(
                "Use the arrow keys to move between items, Enter to open a folder, "
                "Backspace to go up."
            )
        )
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setMinimumSize(1, 1)
        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.setInterval(_RESIZE_DELAY_MS)
        self._resize_timer.timeout.connect(self._submit_pending)
        runner.finished.connect(self._finished)
        runner.failed.connect(self._failed)

    def clear(self) -> None:
        """Invalidate pending work and every node from the previous scan namespace."""
        self._generation += 1
        self._pending = False
        self._resize_timer.stop()
        self.tree = None
        self.zoom_root = self.selected_node = None
        self.layout_result = None
        self.image = QImage()
        self.render_buffer = b""
        self._error = ""
        self._selected_rect = QRectF()
        self.setToolTip("")
        self.accessibility.update(())
        self.update()

    def set_tree(self, tree: api.Tree) -> None:
        """Replace a snapshot, retaining zoom and selection only within the same scan."""
        if tree is self.tree:
            return
        if (
            self.tree is not None
            and self.zoom_root is not None
            and _same_node(self.tree, tree, self.zoom_root)
        ):
            # Keep the old picture until the new one is ready, so that a scan does not flicker.
            if self.selected_node is not None and not _same_node(
                self.tree, tree, self.selected_node
            ):
                self.selected_node = None
            self.tree = tree
            self.zoomChanged.emit(self.zoom_root)
            # A picture of the previous tree stays valid, so that slow drawing finishes.
            self._pending = True
            if not self._resize_timer.isActive():
                self._submit_pending()
            return
        self.clear()
        self.tree = tree
        roots = tree.roots()
        self.zoom_root = roots[0] if len(roots) == 1 else 0
        self.zoomChanged.emit(self.zoom_root)
        self._schedule()

    def zoom_to(self, node: int) -> None:
        """Zoom into a real directory; breadcrumb callers may also choose the root."""
        if self.tree is None or not self.tree.node(node).flags & api.NodeFlags.DIR:
            return
        if node != self.zoom_root:
            self.zoom_root = node
            self.layout_result = None
            self.image = QImage()
            self.render_buffer = b""
            self.accessibility.update(())
            self._selected_rect = QRectF()
            self.setToolTip("")
            self.zoomChanged.emit(node)
            self._schedule()

    def select_node(self, node: int) -> None:
        """Highlight a tree selection without changing the zoom or emitting a loop."""
        if self.tree is None:
            return
        self.tree.node(node)  # Validate against this snapshot's namespace.
        self.selected_node = node
        self._update_selection()
        self._sync_accessible_focus()

    def _entry_index(self) -> int | None:
        """Find the selection among the largest visible items."""
        entries = self.accessibility.entries
        return next(
            (index for index, entry in enumerate(entries) if entry.node == self.selected_node), None
        )

    def _sync_accessible_focus(self) -> None:
        index = self._entry_index()
        if index is not None:
            self.accessibility.set_focus(index)

    def _move_selection(self, key: int) -> None:
        """Step through the same largest items that screen readers list."""
        entries = self.accessibility.entries
        if not entries:
            return
        current = self._entry_index()
        if key == Qt.Key.Key_Home or (current is None and key != Qt.Key.Key_End):
            index = 0
        elif key == Qt.Key.Key_End or current is None:
            index = len(entries) - 1
        else:
            step = -1 if key in (Qt.Key.Key_Left, Qt.Key.Key_Up) else 1
            index = (current + step) % len(entries)
        node = entries[index].node
        self.select_node(node)
        self.nodeSelected.emit(node)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Select items with arrows/Home/End, zoom in with Enter and out with Backspace."""
        key = event.key()
        if self.tree is None or event.modifiers() & (
            Qt.KeyboardModifier.ControlModifier
            | Qt.KeyboardModifier.AltModifier
            | Qt.KeyboardModifier.MetaModifier
        ):
            super().keyPressEvent(event)
            return
        if key in _MOVE_KEYS:
            self._move_selection(key)
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self.selected_node is not None:
                self.zoom_to(self.selected_node)
        elif key == Qt.Key.Key_Backspace:
            parent = self.tree.parent(self.zoom_root) if self.zoom_root is not None else None
            if parent is not None:
                self.zoom_to(parent)
        else:
            super().keyPressEvent(event)
            return
        event.accept()

    def refresh_settings(self) -> None:
        """Apply committed dimensions, units, flat-color preference and palette."""
        self._schedule()

    def _schedule(self, *, resize: bool = False) -> None:
        self._generation += 1
        self._pending = self.tree is not None
        if resize:
            self._resize_timer.start()
        else:
            self._resize_timer.stop()
            self._submit_pending()
        self.update()

    def _submit_pending(self) -> None:
        if self._building or not self._pending or self.tree is None or self.zoom_root is None:
            return
        if self.width() <= 0 or self.height() <= 0:
            return
        self._pending = False
        self._building = True
        job = _RenderJob(self._owner, self._generation)
        tree, root = self.tree, self.zoom_root
        ratio = self.devicePixelRatioF()
        width, height = math.ceil(self.width() * ratio), math.ceil(self.height() * ratio)
        options = api.TreemapOptions()
        for field in ("max_depth", "min_px", "padding", "header_px", "max_rects"):
            value = getattr(self._settings.treemap, field)
            setattr(
                options,
                field,
                value * ratio if field in ("min_px", "padding", "header_px") else value,
            )
        palette = api.Palette()
        palette.by_class = list(_COLORS * 2)
        palette.dir_by_depth = list(_COLORS)
        palette.background = (
            int(self.palette().color(QPalette.ColorRole.Base).name()[1:], 16) << 8 | 255
        )
        palette.border = (
            int(self.palette().color(QPalette.ColorRole.Window).name()[1:], 16) << 8 | 255
        )
        cushion = not self._settings.treemap.flat_colours
        # Snapshot the settings used by this job; later dialog changes cannot race it.
        settings = Settings(units=self._settings.units, unit_style=self._settings.unit_style)
        request = _RenderRequest(
            tree, root, width, height, ratio, options, palette, cushion, settings
        )
        self._runner.submit(
            lambda: _render(request),
            task_id=job,
        )

    def _finished(self, job: object, result: object) -> None:
        if not isinstance(job, _RenderJob) or job.owner is not self._owner:
            return
        self._building = False
        if job.generation == self._generation and isinstance(result, _Rendered):
            self.layout_result = result.layout
            self.render_buffer = result.buffer
            self.image = QImage(
                self.render_buffer, result.width, result.height, QImage.Format.Format_RGBA8888
            )
            self.image.setDevicePixelRatio(result.ratio)
            self._ratio = result.ratio
            self._error = ""
            self._labels = result.labels
            self.accessibility.update(result.accessible)
            self._sync_accessible_focus()
            self._update_selection()
            self.ready.emit()
        if not self._resize_timer.isActive():
            self._submit_pending()

    def _failed(self, job: object, message: str) -> None:
        if not isinstance(job, _RenderJob) or job.owner is not self._owner:
            return
        self._building = False
        if job.generation == self._generation:
            self.image, self.render_buffer, self.layout_result = QImage(), b"", None
            self.accessibility.update(())
            self._error = _("Could not prepare treemap: {error}").format(
                error=_display_text(message)
            )
            self.update()
        if not self._resize_timer.isActive():
            self._submit_pending()

    def _update_selection(self) -> None:
        self._selected_rect = QRectF()
        if self.layout_result is not None and self.selected_node is not None:
            selected = self.layout_result._rectangle_for_node(self.selected_node)
            if selected is not None:
                self._selected_rect = QRectF(*(value / self._ratio for value in selected[:4]))
        self.update()

    def tooltip_for(self, node: int) -> str:
        """Describe one node with localized size and share of the current zoom root."""
        if self.tree is None or self.zoom_root is None:
            return ""
        size, total = self.tree.node(node).size, self.tree.node(self.zoom_root).size
        locale = QLocale()
        percent = locale.toString(100 * size / total if total else 0.0, "f", 1) + locale.percent()
        return _("{name}\nSize: {size}\n{percent} of zoom root").format(
            name=_node_name(self.tree, node),
            size=_format_size(size, self._settings.units, self._settings.unit_style),
            percent=percent,
        )

    def _hit(self, event: QMouseEvent) -> int | None:
        if self.layout_result is None:
            return None
        return self.layout_result.hit_test(
            event.position().x() * self._ratio, event.position().y() * self._ratio
        )

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        """Resolve native device-pixel hit bounds for the hover tooltip."""
        node = self._hit(event)
        self.setToolTip("" if node is None else self.tooltip_for(node))
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        """Select by node ID, keeping path display separate from navigation."""
        if event.button() == Qt.MouseButton.LeftButton and (node := self._hit(event)) is not None:
            self.select_node(node)
            self.nodeSelected.emit(node)
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        """Zoom directories only; ordinary files remain selectable rectangles."""
        if event.button() == Qt.MouseButton.LeftButton and (node := self._hit(event)) is not None:
            self.select_node(node)
            self.nodeSelected.emit(node)
            self.zoom_to(node)
        super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        """Reuse the application's shared context menu for pointer or keyboard actions."""
        node = self.selected_node if event.reason() == QContextMenuEvent.Reason.Keyboard else None
        if event.reason() != QContextMenuEvent.Reason.Keyboard and self.layout_result is not None:
            node = self.layout_result.hit_test(
                event.pos().x() * self._ratio, event.pos().y() * self._ratio
            )
        if node is not None:
            self.select_node(node)
            self.nodeSelected.emit(node)
            self.contextMenuRequested.emit(node, event.globalPos())
            event.accept()

    def resizeEvent(self, event: QResizeEvent) -> None:
        """Coalesce repeated resizes into one background render after 150 ms."""
        super().resizeEvent(event)
        self._schedule(resize=True)

    def changeEvent(self, event: QEvent) -> None:
        """Repaint for theme and monitor scaling changes without blocking the UI."""
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and hasattr(self, "_resize_timer"):
            self._schedule(resize=True)

    def event(self, event: QEvent) -> bool:
        """Re-render when Qt changes the monitor's device-pixel ratio."""
        result = super().event(event)
        if event.type() == QEvent.Type.DevicePixelRatioChange and hasattr(self, "_resize_timer"):
            self._schedule(resize=True)
        return result

    def _paint_labels(self, painter: QPainter) -> None:
        """Name the largest files where the text fits, in black or white for the best contrast."""
        metrics, inset = self.fontMetrics(), 6
        line = metrics.height()
        for label in self._labels:
            area = label.rect.adjusted(inset, inset - 2, -inset, 2 - inset)
            if area.height() < line:
                continue
            corner = (area.topLeft() * self._ratio).toPoint()
            colour = self.image.pixelColor(corner)
            painter.setPen(Qt.GlobalColor.black if _is_light(colour) else Qt.GlobalColor.white)
            lines = [label.name, label.size] if area.height() >= 2 * line else [label.name]
            for index, text in enumerate(lines):
                painter.drawText(
                    area.adjusted(0, index * line, 0, 0),
                    Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeading,
                    metrics.elidedText(text, Qt.TextElideMode.ElideRight, int(area.width())),
                )

    def paintEvent(self, event: QPaintEvent) -> None:
        """Blit the retained RGBA buffer and a lightweight selection outline."""
        painter = QPainter(self)
        painter.fillRect(self.rect(), self.palette().base())
        if not self.image.isNull():
            painter.drawImage(QPoint(0, 0), self.image)
            self._paint_labels(painter)
            if not self._selected_rect.isEmpty():
                # A dark and a light line stay visible over every item colour.
                outline = self._selected_rect.adjusted(1, 1, -1, -1)
                painter.setPen(QPen(Qt.GlobalColor.black, 4))
                painter.drawRect(outline)
                painter.setPen(QPen(Qt.GlobalColor.white, 2))
                painter.drawRect(outline)
        else:
            painter.setPen(self.palette().text().color())
            message = self._error or (
                _("Preparing treemap…") if self.tree is not None else _("Choose a target to scan.")
            )
            painter.drawText(
                self.rect(), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, message
            )
        paint_canvas_focus(self, painter)
