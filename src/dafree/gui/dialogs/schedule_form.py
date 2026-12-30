"""Edit a scheduled scan without modifying its saved definition or OS task."""

from __future__ import annotations

import sys
from collections.abc import Callable, Collection
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Literal, cast
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from PySide6.QtCore import QDate, QLocale, Qt, QTime, QTimeZone
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from dafree.gui import _display_text
from dafree.gui.geometry import resize_to_screen
from dafree.i18n import _
from dafree.schedule.alerts import PathAbove, format_alert, parse_alert
from dafree.schedule.cron import parse_cron
from dafree.schedule.spec import ReportSpec, ScheduleSpec, validate_schedule
from dafree.settings import ScanOptionsModel

Notification = Literal["none", "desktop", "webhook", "both"]
ReportFormat = Literal["csv", "json", "html", "pdf"]


def _local_now() -> datetime:
    """Use the system's IANA zone for daylight-saving transitions when available."""
    try:
        zone = ZoneInfo(bytes(QTimeZone.systemTimeZoneId().data()).decode("ascii"))
    except (ValueError, UnicodeError, ZoneInfoNotFoundError):
        return datetime.now()
    return datetime.now(zone)


def _absolute(value: str) -> str:
    """Resolve paths when entered, as the CLI does at registration time."""
    try:
        return str(Path(value).expanduser().absolute())
    except RuntimeError as error:
        raise ValueError(str(error)) from error


def _display_run(run: datetime, locale: QLocale) -> str:
    pattern = QLocale.FormatType.ShortFormat
    date = locale.toString(QDate(run.year, run.month, run.day), pattern)
    time = locale.toString(QTime(run.hour, run.minute), pattern)
    return " ".join(value for value in (date, time, run.tzname()) if value)


class ScheduleForm(QDialog):
    """Stage a schedule and expose it as spec only after successful validation."""

    def __init__(  # noqa: PLR0915 -- build the form's controls together.
        self,
        spec: ScheduleSpec | None = None,
        parent: QWidget | None = None,
        *,
        default_scan: ScanOptionsModel | None = None,
        now: Callable[[], datetime] | None = None,
        reserved_names: Collection[str] = (),
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(_("Edit scheduled scan") if spec else _("Create scheduled scan"))
        resize_to_screen(self, 620, 680)
        self._original = deepcopy(spec)
        self._scan = deepcopy(spec.scan if spec else default_scan or ScanOptionsModel())
        self._now = now or _local_now
        self._reserved_names = frozenset(reserved_names)
        self.spec: ScheduleSpec | None = None
        self._initial_text: dict[QPlainTextEdit, tuple[str, list[str]]] = {}
        layout = QVBoxLayout(self)
        body = QWidget(self)
        form = QFormLayout(body)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.name = QLineEdit(_display_text(spec.name) if spec else "", body)
        self.name.setReadOnly(spec is not None)
        self.name.setAccessibleName(_("Schedule name"))
        self.name.setToolTip(_("Use 1 to 40 lowercase letters, numbers, or hyphens."))
        form.addRow(_("Schedule name"), self.name)
        self.cron = QLineEdit(spec.cron if spec else "0 9 * * *", body)
        self.cron.setAccessibleName(_("Cron expression"))
        self.cron.setToolTip(_("Minute, hour, day of month, month, day of week"))
        form.addRow(_("Cron expression"), self.cron)
        self.preview = QLabel(body)
        self.preview.setTextFormat(Qt.TextFormat.PlainText)
        self.preview.setWordWrap(True)
        self.preview.setAccessibleName(_("Next three runs"))
        form.addRow(_("Next runs"), self.preview)
        self.targets = self._editor(
            form, _("Targets, one per line"), list(spec.targets) if spec else [], body
        )
        self.reports = self._editor(
            form,
            _("Reports, FORMAT:PATH per line"),
            [f"{r.format}:{r.path_template}" for r in spec.reports] if spec else [],
            body,
        )
        self.reports.setPlaceholderText(
            _("csv, json, html, or pdf. Paths support {name} and {date}.")
        )
        self.snapshot_dir = QLineEdit(_display_text(spec.snapshot_dir or "") if spec else "", body)
        self.snapshot_dir.setAccessibleName(_("Snapshot directory"))
        form.addRow(_("Snapshot directory"), self.snapshot_dir)
        self.keep = QLineEdit(str(spec.keep_snapshots if spec else 10), body)
        self.keep.setAccessibleName(_("Snapshots to keep"))
        form.addRow(_("Snapshots to keep"), self.keep)
        self.alerts = self._editor(
            form,
            _("Alert rules, one per line"),
            [format_alert(r) for r in spec.alerts] if spec else [],
            body,
        )
        self.alerts.setPlaceholderText(_("Example alert rules (free<10%, total>100GiB)"))
        self.notify = QComboBox(body)
        self.notify.setAccessibleName(_("Notification mode"))
        for label, value in (
            (_("None"), "none"),
            (_("Desktop"), "desktop"),
            (_("Webhook"), "webhook"),
            (_("Desktop and webhook"), "both"),
        ):
            self.notify.addItem(label, value)
        self.notify.setCurrentIndex(max(0, self.notify.findData(spec.notify if spec else "none")))
        form.addRow(_("Notifications"), self.notify)
        self.webhook = QLineEdit(_display_text(spec.webhook_url or "") if spec else "", body)
        self.webhook.setAccessibleName(_("Webhook URL"))
        form.addRow(_("Webhook URL"), self.webhook)
        self.elevated = QCheckBox(_("Run with elevated privileges"), body)
        self.elevated.setChecked(spec.elevated if spec else False)
        self.elevated.setEnabled(sys.platform == "win32")
        form.addRow(self.elevated)
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        scroll.setWidget(body)
        layout.addWidget(scroll, 1)
        self.error = QLabel(self)
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.error.setWordWrap(True)
        layout.addWidget(self.error)
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel, self
        )
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.cron.textChanged.connect(self._preview)
        self.notify.currentIndexChanged.connect(self._notification_changed)
        self._notification_changed()
        self._preview()

    def _editor(
        self, form: QFormLayout, label: str, values: list[str], parent: QWidget
    ) -> QPlainTextEdit:
        editor = QPlainTextEdit(parent)
        editor.setAccessibleName(label)
        editor.setTabChangesFocus(True)
        editor.setMaximumHeight(104)
        editor.setPlainText(_display_text("\n".join(values)))
        self._initial_text[editor] = (editor.toPlainText(), values)
        form.addRow(label, editor)
        return editor

    def _lines(self, editor: QPlainTextEdit) -> list[str]:
        """Retain native strings for unchanged lines, including surrogate paths."""
        initial, values = self._initial_text[editor]
        current = editor.toPlainText()
        if current == initial:
            return list(values)
        originals = dict(zip(initial.splitlines(), values, strict=False))
        return [originals.get(line, line.strip()) for line in current.splitlines() if line.strip()]

    def _notification_changed(self) -> None:
        self.webhook.setEnabled(self.notify.currentData() in ("webhook", "both"))

    def _preview(self) -> None:
        try:
            cron = parse_cron(self.cron.text())
            runs = cron.next_runs(self._now(), 3)
        except ValueError as error:
            self.preview.setText(_("Invalid cron expression: {error}").format(error=error))
            return
        if not runs:
            self.preview.setText(_("No future runs match this expression."))
            return
        locale = QLocale()
        self.preview.setText("\n".join(_display_run(run, locale) for run in runs))

    def _candidate(self) -> ScheduleSpec:
        original = self._original
        name = original.name if original else self.name.text()
        if original is None and name in self._reserved_names:
            raise ValueError(_("A schedule with this name already exists."))
        old_targets = set(original.targets) if original else set()
        targets = [
            value if value in old_targets else _absolute(value)
            for value in self._lines(self.targets)
        ]
        old_reports = set(self._initial_text[self.reports][1])
        reports: list[ReportSpec] = []
        for line in self._lines(self.reports):
            format_, separator, path = line.partition(":")
            if not separator or format_ not in ("csv", "json", "html", "pdf") or not path:
                raise ValueError(_("Use csv:PATH, json:PATH, html:PATH, or pdf:PATH."))
            reports.append(
                ReportSpec(
                    cast("ReportFormat", format_), path if line in old_reports else _absolute(path)
                )
            )
        old_alerts = set(self._initial_text[self.alerts][1])
        alerts = []
        for line in self._lines(self.alerts):
            rule = parse_alert(line)
            if isinstance(rule, PathAbove) and line not in old_alerts:
                rule = PathAbove(_absolute(rule.path), rule.bytes)
            alerts.append(rule)
        snapshot = self.snapshot_dir.text()
        if self._original and snapshot == _display_text(self._original.snapshot_dir or ""):
            snapshot_dir = self._original.snapshot_dir
        else:
            snapshot_dir = _absolute(snapshot) if snapshot else None
        mode = cast("Notification", self.notify.currentData())
        url = self.webhook.text().strip() if mode in ("webhook", "both") else None
        if (
            original is not None
            and (mode == original.notify or mode in ("webhook", "both"))
            and self.webhook.text() == _display_text(original.webhook_url or "")
        ):
            url = original.webhook_url
        try:
            keep = int(self.keep.text())
        except ValueError:
            raise ValueError(_("Enter a nonnegative snapshot count.")) from None
        candidate = ScheduleSpec(
            name=name,
            cron=self.cron.text(),
            targets=targets,
            scan=deepcopy(self._scan),
            reports=reports,
            snapshot_dir=snapshot_dir,
            keep_snapshots=keep,
            alerts=alerts,
            notify=mode,
            webhook_url=url or None,
            elevated=self.elevated.isChecked(),
        )
        validate_schedule(candidate)
        return candidate

    def accept(self) -> None:
        self.spec = None
        try:
            candidate = self._candidate()
        except ValueError as error:
            self.error.setText(
                _("Could not save schedule: {error}").format(error=_display_text(str(error)))
            )
            return
        self.error.clear()
        self.spec = candidate
        super().accept()
