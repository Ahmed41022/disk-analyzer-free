"""Scheduled scan form validation, previews, and lossless editing."""

# ruff: noqa: PLR2004 -- values are part of the form contract.

import os
from copy import deepcopy
from datetime import UTC, datetime
from importlib.util import find_spec
from pathlib import Path

import pytest

if find_spec("PySide6") is None:
    if os.environ.get("DAFREE_REQUIRE_GUI") == "1":
        pytest.fail("PySide6 is required when DAFREE_REQUIRE_GUI=1", pytrace=False)
    pytest.skip("PySide6 is not installed", allow_module_level=True)

from PySide6.QtCore import QDate, QLocale, QTime
from PySide6.QtWidgets import QDialog
from pytestqt.qtbot import QtBot

from dafree.gui.dialogs.schedule_form import ScheduleForm
from dafree.schedule.alerts import PathAbove, TotalAbove
from dafree.schedule.spec import ReportSpec, ScheduleSpec
from dafree.settings import ScanOptionsModel

pytestmark = pytest.mark.gui


def test_schedule_form_validates_cron_and_previews_next_runs(qtbot: QtBot) -> None:
    dialog = ScheduleForm(now=lambda: datetime(2026, 12, 15, 8, 30, tzinfo=UTC))
    qtbot.addWidget(dialog)
    dialog.cron.setText("0 9 * * *")
    locale = QLocale()
    pattern = QLocale.FormatType.ShortFormat
    time = locale.toString(QTime(9, 0), pattern)
    assert dialog.preview.text().splitlines() == [
        f"{locale.toString(QDate(2026, 12, day), pattern)} {time} UTC" for day in (15, 16, 17)
    ]
    dialog.name.setText("daily")
    dialog.targets.setPlainText(".")
    dialog.cron.setText("invalid")
    assert "Invalid cron" in dialog.preview.text()
    dialog.accept()
    assert dialog.spec is None
    assert dialog.result() == QDialog.DialogCode.Rejected
    assert dialog.error.text()
    dialog.cron.setText("0 9 * * *")
    dialog.accept()
    assert dialog.spec is not None
    assert dialog.result() == QDialog.DialogCode.Accepted


def test_schedule_form_builds_complete_spec(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    defaults = ScanOptionsModel(threads=4)
    dialog = ScheduleForm(default_scan=defaults)
    qtbot.addWidget(dialog)
    dialog.name.setText("daily")
    dialog.targets.setPlainText("one\ntwo")
    dialog.reports.setPlainText("json:out/{name}-{date}.json\ncsv:out.csv")
    dialog.snapshot_dir.setText("snapshots")
    dialog.keep.setText("3")
    dialog.alerts.setPlainText("total>100B\npath:one>20B")
    dialog.notify.setCurrentIndex(dialog.notify.findData("both"))
    dialog.webhook.setText("https://example.org/hook")
    dialog.accept()
    spec = dialog.spec
    assert spec is not None
    assert spec.targets == [str(tmp_path / "one"), str(tmp_path / "two")]
    assert spec.reports == [
        ReportSpec("json", str(tmp_path / "out/{name}-{date}.json")),
        ReportSpec("csv", str(tmp_path / "out.csv")),
    ]
    assert spec.snapshot_dir == str(tmp_path / "snapshots")
    assert spec.keep_snapshots == 3
    assert spec.alerts == [TotalAbove(100), PathAbove(str(tmp_path / "one"), 20)]
    assert spec.notify == "both" and spec.webhook_url == "https://example.org/hook"
    assert spec.scan == defaults and spec.scan is not defaults


def test_schedule_form_edit_preserves_scan_and_native_paths(qtbot: QtBot) -> None:
    original = ScheduleSpec(
        "daily",
        "0 9 * * *",
        ["relative", "native-\udcff"],
        scan=ScanOptionsModel(threads=7),
        reports=[ReportSpec("json", "relative/{date}.json")],
        snapshot_dir="relative-snapshots",
        alerts=[PathAbove("relative", 12)],
        elevated=True,
    )
    before = deepcopy(original)
    dialog = ScheduleForm(original)
    qtbot.addWidget(dialog)
    assert dialog.name.isReadOnly()
    dialog.keep.setText("2")
    dialog.accept()
    assert dialog.spec is not None
    assert dialog.spec.targets == original.targets
    assert dialog.spec.reports == original.reports
    assert dialog.spec.alerts == original.alerts
    assert dialog.spec.snapshot_dir == original.snapshot_dir
    assert dialog.spec.elevated == original.elevated
    assert dialog.spec.scan == original.scan and dialog.spec.scan is not original.scan
    assert original == before


def test_schedule_form_rejects_invalid_report_and_webhook(qtbot: QtBot) -> None:
    dialog = ScheduleForm()
    qtbot.addWidget(dialog)
    dialog.name.setText("daily")
    dialog.targets.setPlainText(".")
    dialog.reports.setPlainText("bad:out")
    dialog.accept()
    assert dialog.spec is None and dialog.error.text()
    dialog.reports.clear()
    dialog.notify.setCurrentIndex(dialog.notify.findData("webhook"))
    dialog.accept()
    assert dialog.spec is None and dialog.error.text()
    dialog.webhook.setText("file:///tmp/test")
    dialog.accept()
    assert dialog.spec is None and dialog.error.text()


def test_schedule_form_rejects_reserved_names_without_losing_input(qtbot: QtBot) -> None:
    dialog = ScheduleForm(reserved_names={"daily"})
    qtbot.addWidget(dialog)
    dialog.name.setText("daily")
    dialog.targets.setPlainText(".")
    dialog.accept()
    assert dialog.spec is None and dialog.error.text()
    assert dialog.name.text() == "daily" and dialog.targets.toPlainText() == "."
    dialog.name.setText("weekly")
    dialog.accept()
    assert dialog.spec is not None and dialog.spec.name == "weekly"

    edit = ScheduleForm(dialog.spec, reserved_names={"weekly"})
    qtbot.addWidget(edit)
    edit.accept()
    assert edit.spec is not None and edit.spec.name == "weekly"
