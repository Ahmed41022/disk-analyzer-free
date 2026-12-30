"""Edit staged disk scan schedules in Settings or the schedule manager."""

from __future__ import annotations

import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from typing import cast

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QShowEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from dafree.gui import _display_text
from dafree.gui.controllers.task_runner import TaskRunner
from dafree.gui.dialogs.schedule_form import ScheduleForm
from dafree.gui.geometry import resize_to_screen
from dafree.gui.widgets.table_style import prepare_table
from dafree.i18n import _, current_locale
from dafree.paths import AppPaths
from dafree.schedule import RunOutcome, run_scheduled
from dafree.schedule.alerts import AlertHit
from dafree.schedule.notify import notify
from dafree.schedule.registry import ScheduleEntry, apply_schedule_changes, list_schedules
from dafree.schedule.runner import default_scheduler
from dafree.schedule.spec import ScheduleSpec
from dafree.settings import ScanOptionsModel


@dataclass(frozen=True)
class _DesktopAlert:
    spec: ScheduleSpec
    alerts: tuple[AlertHit, ...]
    reports: tuple[Path, ...]


def _run_now(name: str, paths: AppPaths, locale: str) -> tuple[RunOutcome, _DesktopAlert | None]:
    desktop = None

    def deliver(spec: ScheduleSpec, hits: Sequence[AlertHit], reports: Sequence[Path]) -> None:
        nonlocal desktop
        if hits and spec.notify in ("desktop", "both") and sys.platform in ("win32", "darwin"):
            desktop = _DesktopAlert(replace(spec, notify="desktop"), tuple(hits), tuple(reports))
            if spec.notify == "both":
                notify(replace(spec, notify="webhook"), hits, reports)
        else:
            notify(spec, hits, reports)

    outcome = run_scheduled(name, paths=paths, locale=locale, notifier=deliver)
    return outcome, desktop


def _load(paths: AppPaths) -> list[ScheduleEntry]:
    return list_schedules(paths, default_scheduler())


def _apply(
    original: Sequence[ScheduleEntry],
    desired: Sequence[ScheduleSpec],
    paths: AppPaths,
    on_applied: Callable[[], None] | None,
) -> None:
    apply_schedule_changes(original, desired, paths, default_scheduler(), on_applied=on_applied)


class SchedulesPage(QWidget):
    """Stage schedule changes and submit disk and OS work outside the GUI thread."""

    applied = Signal()
    apply_failed = Signal(str)

    def __init__(
        self,
        paths: AppPaths | None,
        parent: QWidget | None = None,
        *,
        default_scan: ScanOptionsModel | None = None,
        runner: TaskRunner | None = None,
    ) -> None:
        super().__init__(parent)
        self._paths, self._default_scan = paths, default_scan
        self._runner = runner if runner is not None else TaskRunner(self)
        self._runner.finished.connect(self._done)
        self._runner.failed.connect(self._failed)
        self._load_id, self._apply_id, self._run_id = object(), object(), object()
        self._active: object | None = None
        self._loaded = False
        self._original: dict[str, ScheduleEntry] = {}
        self._draft: dict[str, ScheduleSpec] = {}

        layout = QVBoxLayout(self)
        self.table = QTableWidget(0, 3, self)
        self.table.setAccessibleName(_("Scheduled scans"))
        self.table.setHorizontalHeaderLabels([_("Name"), _("Cron"), _("Installed")])
        prepare_table(self.table, "comfortable", first_column=200)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.itemSelectionChanged.connect(self._sync_buttons)
        self.table.cellDoubleClicked.connect(lambda _row, _column: self._edit())
        layout.addWidget(self.table, 1)

        buttons = QHBoxLayout()
        self.add_button = QPushButton(_("New schedule…"), self)
        self.edit_button = QPushButton(_("Edit…"), self)
        self.remove_button = QPushButton(_("Remove"), self)
        self.run_button = QPushButton(_("Run now"), self)
        self.reload_button = QPushButton(_("Reload schedules"), self)
        for button in (
            self.add_button,
            self.edit_button,
            self.remove_button,
            self.run_button,
            self.reload_button,
        ):
            button.setAutoDefault(False)
        for button in (self.add_button, self.edit_button, self.remove_button, self.run_button):
            buttons.addWidget(button)
        buttons.addStretch(1)
        buttons.addWidget(self.reload_button)
        layout.addLayout(buttons)
        self.status = QLabel("", self)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.add_button.clicked.connect(self._add)
        self.edit_button.clicked.connect(self._edit)
        self.remove_button.clicked.connect(self._remove)
        self.run_button.clicked.connect(self._run)
        self.reload_button.clicked.connect(self.refresh)
        self._sync_buttons()

    @property
    def changed(self) -> bool:
        """Return whether the page has schedule edits that need persistence."""
        return self._draft != {name: entry.spec for name, entry in self._original.items()}

    @property
    def busy(self) -> bool:
        """Return whether this page has a background operation in progress."""
        return self._active is not None

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if self._paths is not None and not self._loaded and not self.busy:
            self.refresh()

    def refresh(self) -> None:
        """Reload the saved definitions without discarding pending edits."""
        if self._paths is None or self.busy or self.changed:
            return
        self._submit(self._load_id, partial(_load, self._paths), _("Loading schedules…"))

    def apply(self, *, on_applied: Callable[[], None] | None = None) -> None:
        """Apply pending definitions, then call an optional persistence function."""
        if self._paths is None or self.busy:
            self.apply_failed.emit(_("Schedules are unavailable or busy."))
            return
        work = partial(
            _apply,
            tuple(self._original.values()),
            tuple(self._draft.values()),
            self._paths,
            on_applied,
        )
        self._submit(self._apply_id, work, _("Saving schedules…"))

    def _submit(self, task: object, work: Callable[[], object], status: str) -> None:
        self._active = task
        self.status.setText(status)
        self._sync_buttons()
        self._runner.submit(work, task_id=task)

    def _done(self, task: object, result: object) -> None:
        if self._active is None or task is not self._active:
            return
        self._active = None
        if task is self._load_id:
            entries = cast("list[ScheduleEntry]", result)
            self._original = {entry.spec.name: entry for entry in entries}
            self._draft = {entry.spec.name: entry.spec for entry in entries}
            self._loaded = True
            self.status.clear()
            self._redraw()
        elif task is self._apply_id:
            self.status.clear()
            self._sync_buttons()
            self.applied.emit()
        else:
            outcome, desktop = cast("tuple[RunOutcome, _DesktopAlert | None]", result)
            if desktop is not None:
                notify(desktop.spec, desktop.alerts, desktop.reports)
            self.status.setText(
                _(
                    "Scan finished with {reports} reports, {alerts} alerts, and {issues} issues."
                ).format(
                    reports=len(outcome.reports), alerts=len(outcome.alerts), issues=outcome.issues
                )
            )
            self._sync_buttons()

    def _failed(self, task: object, message: str) -> None:
        if self._active is None or task is not self._active:
            return
        self._active = None
        self.status.setText(message)
        self._sync_buttons()
        if task is self._apply_id:
            self.apply_failed.emit(message)

    def _selected(self) -> str | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        cell = self.table.item(row, 0)
        return None if cell is None else cell.text()

    def _persisted(self, name: str) -> bool:
        return name in self._original and self._draft.get(name) == self._original[name].spec

    def _sync_buttons(self) -> None:
        available = self._loaded and not self.busy
        name = self._selected()
        self.add_button.setEnabled(available)
        self.edit_button.setEnabled(available and name is not None)
        self.remove_button.setEnabled(available and name is not None)
        self.run_button.setEnabled(available and name is not None and self._persisted(name))
        self.reload_button.setEnabled(
            self._paths is not None and not self.busy and not self.changed
        )

    def _redraw(self, selection: str | None = None) -> None:
        self.table.clearContents()
        self.table.setRowCount(len(self._draft))
        for row, (name, spec) in enumerate(sorted(self._draft.items())):
            status = _("Pending")
            if self._persisted(name):
                status = _("Yes") if self._original[name].backend is not None else _("No")
            for column, value in enumerate((name, spec.cron, status)):
                self.table.setItem(row, column, QTableWidgetItem(_display_text(value)))
            if name == selection:
                self.table.selectRow(row)
        self._sync_buttons()

    def _add(self) -> None:
        if self._loaded and not self.busy:
            self._open_form(None)

    def _edit(self) -> None:
        name = self._selected()
        if name is not None and not self.busy:
            self._open_form(self._draft[name])

    def _open_form(self, spec: ScheduleSpec | None) -> None:
        form = ScheduleForm(spec, self, default_scan=self._default_scan, reserved_names=self._draft)
        try:
            if form.exec() != QDialog.DialogCode.Accepted or form.spec is None:
                return
            candidate = form.spec
            if spec is None and candidate.name in self._draft:
                self.status.setText(_("A schedule with this name already exists."))
                return
            self._draft[candidate.name] = candidate
            self._redraw(candidate.name)
            self.status.setText(_("Schedule changes apply when you save."))
        finally:
            form.deleteLater()

    def _remove(self) -> None:
        name = self._selected()
        if name is not None and not self.busy:
            del self._draft[name]
            self._redraw()
            self.status.setText(_("Schedule changes apply when you save."))

    def _run(self) -> None:
        name = self._selected()
        if self._paths is not None and name is not None and self._persisted(name) and not self.busy:
            self._submit(
                self._run_id,
                partial(_run_now, name, self._paths, current_locale()),
                _("Running schedule…"),
            )


class SchedulesDialog(QDialog):
    """Manage schedules without opening the other Settings pages."""

    def __init__(
        self,
        paths: AppPaths,
        parent: QWidget | None = None,
        *,
        default_scan: ScanOptionsModel | None = None,
        runner: TaskRunner | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(_("Scheduled scans"))
        resize_to_screen(self, 740, 410)
        layout = QVBoxLayout(self)
        self.page = SchedulesPage(paths, self, default_scan=default_scan, runner=runner)
        self.page.applied.connect(self._saved)
        self.page.apply_failed.connect(self._enable_buttons)
        layout.addWidget(self.page, 1)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel, self
        )
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

    def accept(self) -> None:
        if self.page.busy:
            return
        if not self.page.changed:
            super().accept()
            return
        self.buttons.setEnabled(False)
        self.page.apply()

    def reject(self) -> None:
        if self.buttons.isEnabled() and not self.page.busy:
            super().reject()

    def _enable_buttons(self, _message: str) -> None:
        self.buttons.setEnabled(True)

    def _saved(self) -> None:
        super().accept()
