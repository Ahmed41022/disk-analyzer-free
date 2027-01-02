"""Asynchronous native volume metadata and small, accessible capacity rows."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from stat import S_ISREG

from PySide6.QtCore import QEvent, QItemSelectionModel, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)

from dafree import api
from dafree.gui import _display_text, _format_size
from dafree.gui.controllers.task_runner import TaskRunner
from dafree.gui.theme.icons import line_icon
from dafree.gui.widgets.view_list import fit_to_rows
from dafree.i18n import _
from dafree.settings import Settings

_DRIVE_ICON = 22
# The stylesheet takes this space above and below from the row.
_ITEM_PADDING = 3
_DELAY_MS = 300


def display_mount(path: str) -> str:
    """Remove a verbatim Windows prefix only from a displayed mount label."""
    if path.startswith("\\\\?\\UNC\\"):
        path = "\\\\" + path[8:]
    elif path.startswith("\\\\?\\"):
        path = path[4:]
    return _display_text(path)


@dataclass(frozen=True)
class _VolumeJob:
    owner: object


class VolumeList(QWidget):
    """Discover volumes in a worker; retain raw DTOs rather than QString target paths."""

    targetRequested = Signal(object)
    loaded = Signal()

    def __init__(
        self,
        settings: Settings,
        runner: TaskRunner,
        parent: QWidget | None = None,
        *,
        provider: Callable[[], list[api.VolumeInfo]] | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings, self._runner = settings, runner
        self._provider = api.platform.volumes if provider is None else provider
        self._job = _VolumeJob(object())
        self._loading = False
        self._shown: tuple[list[api.VolumeInfo], api.UnitMode, api.UnitStyle] | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.message = QLabel(_("Loading volumes…"), self)
        self.message.setWordWrap(True)
        self.list = QListWidget(self)
        self.list.setObjectName("places")
        self.list.setAccessibleName(_("Volumes"))
        layout.addWidget(self.message)
        layout.addWidget(self.list, 1)
        self.list.itemActivated.connect(self._activate)
        runner.finished.connect(self._finished)
        runner.failed.connect(self._failed)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(_DELAY_MS)
        self._timer.timeout.connect(self.refresh)

    @property
    def loading(self) -> bool:
        """Whether this widget already has a metadata request in flight."""
        return self._loading

    def refresh_soon(self) -> None:
        """Read the free space again after a short delay, which joins several causes.

        Closing an inactive window first activates it. The delay keeps that from starting a query.
        """
        self._timer.start()

    def stop(self) -> None:
        """Drop a planned refresh, because the window closes."""
        self._timer.stop()

    def refresh(self) -> None:
        """Queue one read-only host query without blocking Qt or stacking requests."""
        if not self._loading:
            self._loading = True
            if not self.list.count():
                self.message.setText(_("Loading volumes…"))
                self.message.show()
            self._runner.submit(self._provider, task_id=self._job)

    def _finished(self, job: object, result: object) -> None:
        if job is self._job:
            if not isinstance(result, list) or not all(
                isinstance(v, api.VolumeInfo) for v in result
            ):
                self._failed(job, _("Invalid volume metadata"))
                return
            self.set_volumes(result)
            self._loading = False
            self.loaded.emit()

    def _failed(self, job: object, message: str) -> None:
        if job is self._job:
            self._loading = False
            self.message.setText(
                _("Could not read volumes: {error}").format(error=_display_text(message))
            )
            self.message.show()
            self.loaded.emit()

    def set_volumes(self, volumes: list[api.VolumeInfo]) -> None:
        """Show mounted volumes with capacity and detected network volumes."""
        shown = (volumes, self._settings.units, self._settings.unit_style)
        if shown == self._shown:
            self.message.setVisible(self.list.count() == 0)
            return
        self._shown = shown
        current = self._mount(self.list.currentItem())
        selected = {self._mount(item) for item in self.list.selectedItems()}
        self.list.clear()
        seen: set[str] = set()
        for volume in volumes:
            if (
                not volume.mount
                or (volume.total <= 0 and not volume.is_network)
                or volume.mount in seen
            ):
                continue
            seen.add(volume.mount)
            self._add_volume(volume)
        for item in map(self.list.item, range(self.list.count())):
            if self._mount(item) == current:
                self.list.setCurrentItem(item, QItemSelectionModel.SelectionFlag.NoUpdate)
            item.setSelected(self._mount(item) in selected)
        self.message.setText(_("No volumes available"))
        self.message.setVisible(self.list.count() == 0)
        self.list.setVisible(self.list.count() > 0)
        fit_to_rows(self.list)

    @staticmethod
    def _mount(item: QListWidgetItem | None) -> str | None:
        volume = item.data(Qt.ItemDataRole.UserRole) if item is not None else None
        return volume.mount if isinstance(volume, api.VolumeInfo) else None

    def _add_volume(self, volume: api.VolumeInfo) -> None:
        mount = display_mount(volume.mount)
        title = (
            _("{label} ({mount})").format(label=_display_text(volume.label), mount=mount)
            if volume.label
            else mount
        )
        item = QListWidgetItem(self.list)
        item.setData(Qt.ItemDataRole.UserRole, volume)
        item.setToolTip(_display_text(volume.mount))
        row = QWidget(self.list)
        layout = QHBoxLayout(row)
        layout.setContentsMargins(4, 4, 4, 4)
        icon = QLabel(row)
        icon.setObjectName("network" if volume.is_network else "drive")
        self._draw_icon(icon)
        layout.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
        details = QVBoxLayout()
        label = QLabel(title, row)
        label.setTextFormat(Qt.TextFormat.PlainText)
        details.addWidget(label)
        if volume.total > 0:
            bar = QProgressBar(row)
            bar.setRange(0, 1000)
            bar.setValue(
                round((volume.total - min(volume.free, volume.total)) / volume.total * 1000)
            )
            free = _format_size(volume.free, self._settings.units, self._settings.unit_style)
            total = _format_size(volume.total, self._settings.units, self._settings.unit_style)
            description = _("{free} free of {total}").format(free=free, total=total)
            bar.setTextVisible(False)
            bar.setAccessibleName(
                _("{mount}: {capacity}").format(mount=mount, capacity=description)
            )
            details.addWidget(bar)
        else:
            description = _("Capacity unavailable")
        capacity = QLabel(description, row)
        capacity.setObjectName("muted")
        # A narrow sidebar cuts the text off, so the tooltip repeats it.
        item.setToolTip(f"{item.toolTip()}\n{description}")
        details.addWidget(capacity)
        item.setData(
            Qt.ItemDataRole.AccessibleTextRole,
            _("{mount}: {capacity}").format(mount=mount, capacity=description),
        )
        layout.addLayout(details, 1)
        item.setSizeHint(row.sizeHint() + QSize(0, 2 * _ITEM_PADDING))
        self.list.setItemWidget(item, row)

    def _draw_icon(self, icon: QLabel) -> None:
        drawing = line_icon(
            icon.objectName(), self.palette(), size=_DRIVE_ICON, role=QPalette.ColorRole.Accent
        )
        icon.setPixmap(drawing.pixmap(QSize(_DRIVE_ICON, _DRIVE_ICON), self.devicePixelRatioF()))

    def changeEvent(self, event: QEvent) -> None:
        """Redraw the drive icons for a new theme."""
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange and hasattr(self, "list"):
            for name in ("drive", "network"):
                for icon in self.list.findChildren(QLabel, name):
                    self._draw_icon(icon)

    def _activate(self, item: QListWidgetItem) -> None:
        volume = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(volume, api.VolumeInfo):
            self.targetRequested.emit(volume.mount)


def _discover_snapshots(directory: Path) -> list[Path]:
    files = []
    try:
        for path in directory.iterdir():
            if path.suffix.casefold() == ".dafsnap":
                try:
                    if S_ISREG(path.lstat().st_mode):
                        files.append(path)
                except FileNotFoundError:
                    continue
    except FileNotFoundError:
        pass
    return files


class SnapshotList(QListWidget):
    """Offer snapshots from the app folder and files used in this session."""

    snapshotRequested = Signal(object)

    def __init__(
        self, directory: Path | None, runner: TaskRunner, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._directory, self._runner = directory, runner
        self._pending: object | None = None
        self._catalogue: list[Path] = []
        self._session: dict[Path, None] = {}
        self.setObjectName("places")
        self.setAccessibleName(_("Snapshots"))
        self.itemActivated.connect(self._activate)
        runner.finished.connect(self._finished)
        runner.failed.connect(self._failed)

    def refresh(self) -> None:
        """List saved files in the background without opening their contents."""
        directory = self._directory
        if directory is not None and self._pending is None:
            self._pending = object()
            self._runner.submit(lambda: _discover_snapshots(directory), task_id=self._pending)

    def remember(self, path: Path) -> None:
        """Keep a file available for reopening during this application session."""
        self._session[path.absolute()] = None
        self._render()

    def _render(self) -> None:
        self.clear()
        paths = sorted(
            set(self._catalogue).union(self._session), key=lambda path: str(path).casefold()
        )
        for path in paths:
            item = QListWidgetItem(_display_text(path.name), self)
            item.setData(Qt.ItemDataRole.UserRole, path)
            item.setToolTip(_display_text(str(path)))
        self.setVisible(bool(paths))
        fit_to_rows(self)

    def _activate(self, item: QListWidgetItem) -> None:
        path = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(path, Path):
            self.snapshotRequested.emit(path)

    def _finished(self, job: object, paths: object) -> None:
        if self._pending is not None and job is self._pending and isinstance(paths, list):
            self._pending = None
            self._catalogue = [path for path in paths if isinstance(path, Path)]
            self._render()

    def _failed(self, job: object, message: str) -> None:
        if self._pending is not None and job is self._pending:
            self._pending = None
            self.setToolTip(_("Could not list snapshots: {error}").format(error=message))
