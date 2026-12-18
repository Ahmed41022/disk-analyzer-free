"""Exercise staged schedules through their Settings and desktop entry points."""

import os
from collections.abc import Sequence
from dataclasses import replace
from importlib.util import find_spec
from pathlib import Path
from threading import Event, current_thread, main_thread
from types import SimpleNamespace
from typing import Literal

import pytest

if find_spec("PySide6") is None:
    if os.environ.get("DAFREE_REQUIRE_GUI") == "1":
        pytest.fail("PySide6 is required when DAFREE_REQUIRE_GUI=1", pytrace=False)
    pytest.skip("PySide6 is not installed", allow_module_level=True)

from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QDialog
from pytestqt.qtbot import QtBot

from dafree.gui.dialogs import schedules_dialog as ui
from dafree.gui.dialogs import settings_dialog as settings_ui
from dafree.gui.dialogs.schedule_form import ScheduleForm
from dafree.gui.dialogs.schedules_dialog import SchedulesDialog
from dafree.gui.main_window import MainWindow
from dafree.paths import AppPaths
from dafree.schedule import RunOutcome
from dafree.schedule.alerts import TotalAbove
from dafree.schedule.runner import InstalledTask
from dafree.schedule.spec import (
    ReportSpec,
    ScheduleSpec,
    load_schedule,
    save_schedule,
    schedule_path,
)
from dafree.settings import ScanOptionsModel, Settings

pytestmark = pytest.mark.gui


class _Scheduler:
    def __init__(self) -> None:
        self.tasks: dict[str, ScheduleSpec] = {}

    def install(self, spec: ScheduleSpec, exe: Sequence[str]) -> None:
        assert exe
        self.tasks[spec.name] = spec

    def list(self) -> list[InstalledTask]:
        return [InstalledTask(name, "fake") for name in self.tasks]

    def remove(self, name: str) -> None:
        self.tasks.pop(name, None)


def _paths(root: Path) -> AppPaths:
    return AppPaths(root / "config", root / "data", root / "logs", root / "snapshots", False)


def _open_page(dialog: settings_ui.SettingsDialog, qtbot: QtBot) -> ui.SchedulesPage:
    qtbot.addWidget(dialog)
    dialog.show()
    dialog.pages.setCurrentWidget(dialog.schedules)
    qtbot.waitUntil(dialog.schedules.add_button.isEnabled)
    return dialog.schedules


def _stage(page: ui.SchedulesPage, monkeypatch: pytest.MonkeyPatch, spec: ScheduleSpec) -> None:
    class FilledForm:
        def __init__(self, *args: object, **kwargs: object) -> None:
            self.spec = spec

        def exec(self) -> int:
            return 1

        def deleteLater(self) -> None:
            pass

    monkeypatch.setattr(ui, "ScheduleForm", FilledForm)
    page.add_button.click()
    assert page.changed


def test_settings_cancel_leaves_scheduler_and_config_unchanged(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backend = _Scheduler()
    monkeypatch.setattr(ui, "default_scheduler", lambda: backend)
    paths = _paths(tmp_path)
    dialog = settings_ui.SettingsDialog(Settings(), paths=paths)
    page = _open_page(dialog, qtbot)
    spec = ScheduleSpec("archive", "0 3 * * *", [str(tmp_path)])
    _stage(page, monkeypatch, spec)
    assert page.table.item(0, 2).text() == "Pending"
    assert not page.run_button.isEnabled()
    dialog.reject()
    assert not dialog.isVisible()
    assert not backend.tasks and not schedule_path(paths, spec.name).exists()
    assert not (paths.config / "settings.json").exists()


def test_settings_save_applies_schedule_and_preferences(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backend = _Scheduler()
    monkeypatch.setattr(ui, "default_scheduler", lambda: backend)
    paths = _paths(tmp_path)
    dialog = settings_ui.SettingsDialog(Settings(), paths=paths)
    page = _open_page(dialog, qtbot)
    spec = ScheduleSpec("archive", "0 3 * * *", [str(tmp_path)])
    _stage(page, monkeypatch, spec)
    with qtbot.waitSignal(dialog.accepted):
        dialog.accept()
    assert backend.tasks == {spec.name: spec}
    assert schedule_path(paths, spec.name).is_file()
    assert (paths.config / "settings.json").is_file()


def test_settings_save_failure_retains_draft_and_rolls_back_schedule(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backend = _Scheduler()
    monkeypatch.setattr(ui, "default_scheduler", lambda: backend)

    def fail_save(_settings: Settings, _paths: AppPaths) -> None:
        raise PermissionError("configuration unavailable")

    monkeypatch.setattr(settings_ui, "save_settings", fail_save)
    paths = _paths(tmp_path)
    dialog = settings_ui.SettingsDialog(Settings(), paths=paths)
    page = _open_page(dialog, qtbot)
    spec = ScheduleSpec("archive", "0 3 * * *", [str(tmp_path)])
    _stage(page, monkeypatch, spec)
    with qtbot.waitSignal(page.apply_failed):
        dialog.accept()
    assert dialog.isVisible() and page.changed and dialog.buttons.isEnabled()
    assert "configuration unavailable" in dialog.error.text()
    assert not backend.tasks and not schedule_path(paths, spec.name).exists()


@pytest.mark.parametrize("format_", ["html", "pdf"])
def test_manager_runs_saved_schedule_and_writes_report(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, format_: Literal["html", "pdf"]
) -> None:
    backend = _Scheduler()
    monkeypatch.setattr(ui, "default_scheduler", lambda: backend)
    paths = _paths(tmp_path)
    source = tmp_path / "source"
    source.mkdir()
    (source / "data.bin").write_bytes(b"example")
    report = tmp_path / f"run.{format_}"
    delivered: list[tuple[str, bool]] = []

    def record_notification(spec: ScheduleSpec, *_args: object) -> None:
        delivered.append((spec.notify, current_thread() is main_thread()))

    monkeypatch.setattr(ui, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(ui, "notify", record_notification)
    spec = ScheduleSpec(
        "archive",
        "0 3 * * *",
        [str(source)],
        scan=ScanOptionsModel(threads=1),
        reports=[ReportSpec(format_, str(report))],
        alerts=[TotalAbove(1)],
        notify="both",
        webhook_url="https://example.test/webhook",
    )
    save_schedule(spec, paths)
    dialog = SchedulesDialog(paths)
    qtbot.addWidget(dialog)
    dialog.show()
    page = dialog.page
    qtbot.waitUntil(page.add_button.isEnabled)
    page.table.selectRow(0)
    assert page.table.item(0, 2).text() == "No"
    assert page.run_button.isEnabled()
    page.run_button.click()
    qtbot.waitUntil(lambda: not page.busy)
    assert "Scan finished" in page.status.text()
    if format_ == "html":
        assert "data.bin" in report.read_text(encoding="utf-8")
    else:
        assert report.read_bytes().startswith(b"%PDF")
    assert delivered == [("webhook", False), ("desktop", True)]


def test_main_window_file_menu_opens_schedules(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backend = _Scheduler()
    monkeypatch.setattr(ui, "default_scheduler", lambda: backend)
    window = MainWindow(paths=_paths(tmp_path), volume_provider=list)
    qtbot.addWidget(window)
    window.show()
    window.schedules_action.trigger()
    dialog = window._schedules_dialog
    assert dialog is not None and dialog.isVisible()
    qtbot.waitUntil(dialog.page.add_button.isEnabled)
    dialog.reject()
    assert window._schedules_dialog is None


def test_manager_edits_and_removes_saved_schedules(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backend = _Scheduler()
    monkeypatch.setattr(ui, "default_scheduler", lambda: backend)
    paths = _paths(tmp_path)
    daily = ScheduleSpec("daily", "0 3 * * *", [str(tmp_path)])
    weekly = ScheduleSpec("weekly", "0 3 * * SUN", [str(tmp_path)])
    for spec in (daily, weekly):
        save_schedule(spec, paths)
        backend.tasks[spec.name] = spec
    dialog = SchedulesDialog(paths)
    qtbot.addWidget(dialog)
    dialog.show()
    page = dialog.page
    qtbot.waitUntil(page.add_button.isEnabled)

    def edit_form(form: ScheduleForm) -> int:
        def update() -> None:
            form.cron.setText("0 4 * * *")
            form.accept()

        timeout = QTimer(form)
        timeout.setSingleShot(True)
        timeout.timeout.connect(form.reject)
        timeout.start(2000)
        QTimer.singleShot(0, update)
        result = QDialog.exec(form)
        timeout.stop()
        return result

    monkeypatch.setattr(ScheduleForm, "exec", edit_form)
    page.table.selectRow(0)
    page.edit_button.click()
    assert page.changed and page.table.item(0, 1).text() == "0 4 * * *"
    page.table.selectRow(1)
    page.remove_button.click()
    assert page.table.rowCount() == 1
    assert backend.tasks == {"daily": daily, "weekly": weekly}
    assert page._original["daily"].spec == load_schedule(paths, "daily")
    assert page._original["daily"].backend == "fake"
    dialog.accept()
    qtbot.waitUntil(lambda: not page.busy)
    assert dialog.result() == 1, page.status.text()
    assert backend.tasks == {"daily": replace(daily, cron="0 4 * * *")}
    assert not schedule_path(paths, "weekly").exists()


def test_manager_rejects_stale_draft_and_keeps_edits(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backend = _Scheduler()
    monkeypatch.setattr(ui, "default_scheduler", lambda: backend)
    paths = _paths(tmp_path)
    spec = ScheduleSpec("daily", "0 3 * * *", [str(tmp_path)])
    save_schedule(spec, paths)
    backend.tasks[spec.name] = spec
    dialog = SchedulesDialog(paths)
    qtbot.addWidget(dialog)
    dialog.show()
    page = dialog.page
    qtbot.waitUntil(page.add_button.isEnabled)
    page.table.selectRow(0)
    page.remove_button.click()
    external = replace(spec, cron="0 5 * * *")
    save_schedule(external, paths)
    with qtbot.waitSignal(page.apply_failed):
        dialog.accept()
    assert dialog.isVisible() and dialog.buttons.isEnabled() and page.changed
    assert "changed since" in page.status.text()
    assert backend.tasks == {"daily": spec}
    dialog.reject()


def test_settings_cannot_close_during_run_without_pending_edits(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    backend = _Scheduler()
    monkeypatch.setattr(ui, "default_scheduler", lambda: backend)
    paths = _paths(tmp_path)
    spec = ScheduleSpec("daily", "0 3 * * *", [str(tmp_path)])
    save_schedule(spec, paths)
    started, release = Event(), Event()

    def run(_name: str, _paths: AppPaths, _locale: str) -> tuple[RunOutcome, None]:
        started.set()
        assert release.wait(10)
        return RunOutcome(None, (), (), 0), None

    monkeypatch.setattr(ui, "_run_now", run)
    dialog = settings_ui.SettingsDialog(Settings(), paths=paths)
    page = _open_page(dialog, qtbot)
    page.table.selectRow(0)
    page.run_button.click()
    try:
        qtbot.waitUntil(started.is_set)
        assert page.busy and not page.changed
        dialog.accept()
        dialog.reject()
        assert dialog.isVisible() and not (paths.config / "settings.json").exists()
    finally:
        release.set()
    qtbot.waitUntil(lambda: not page.busy)
    dialog.reject()


def test_schedule_actions_do_not_become_dialog_defaults(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ui, "default_scheduler", _Scheduler)
    dialog = SchedulesDialog(_paths(tmp_path))
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.waitUntil(dialog.page.add_button.isEnabled)
    actions = (
        dialog.page.add_button,
        dialog.page.edit_button,
        dialog.page.remove_button,
        dialog.page.run_button,
        dialog.page.reload_button,
    )
    for button in actions:
        assert not button.autoDefault() and not button.isDefault()
    clicks = [QSignalSpy(button.clicked) for button in actions]
    dialog.page.table.setFocus()
    QTest.keyClick(dialog.page.table, Qt.Key.Key_Return)
    assert all(spy.count() == 0 for spy in clicks)
