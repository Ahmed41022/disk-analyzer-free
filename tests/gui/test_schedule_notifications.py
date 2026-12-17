"""Keep scheduled PDF exports compatible with desktop notification delivery."""

import os
from importlib import import_module
from importlib.util import find_spec
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from dafree.schedule.alerts import TotalAbove
from dafree.schedule.spec import ReportSpec, ScheduleSpec

if find_spec("PySide6") is None:
    if os.environ.get("DAFREE_REQUIRE_GUI") == "1":
        pytest.fail("PySide6 is required when DAFREE_REQUIRE_GUI=1", pytrace=False)
    pytest.skip("PySide6 is not installed", allow_module_level=True)

pytestmark = pytest.mark.gui


def test_desktop_pdf_prepares_application(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    notifications = import_module("dafree.schedule.notify")
    application = object()
    monkeypatch.setattr(notifications, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(notifications, "_desktop_application", lambda: application)
    spec = ScheduleSpec(
        "daily",
        "0 3 * * *",
        [str(tmp_path)],
        reports=[ReportSpec("pdf", str(tmp_path / "report.pdf"))],
        alerts=[TotalAbove(1)],
        notify="desktop",
    )
    with notifications.desktop_notification_context(spec) as prepared:
        assert prepared is application
    spec.notify = "none"
    with notifications.desktop_notification_context(spec) as prepared:
        assert prepared is None


def test_cli_tray_waits_when_application_already_exists(
    qapp: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    notifications = import_module("dafree.schedule.notify")
    widgets = import_module("PySide6.QtWidgets")
    events: list[str] = []

    class Tray:
        MessageIcon = SimpleNamespace(Warning=0)

        def __init__(self, _icon: object, app: object) -> None:
            assert app is qapp

        @staticmethod
        def isSystemTrayAvailable() -> bool:
            return True

        @staticmethod
        def supportsMessages() -> bool:
            return True

        def show(self) -> None:
            events.append("show")

        def showMessage(self, title: str, body: str, _icon: object, _duration: int) -> None:
            events.extend((title, body))

        def hide(self) -> None:
            events.append("hide")

        def deleteLater(self) -> None:
            events.append("delete")

    monkeypatch.setattr(widgets, "QSystemTrayIcon", Tray)
    monkeypatch.setattr(notifications, "_TOAST_MILLISECONDS", 0)
    assert notifications._desktop_qt("Schedule", "Alert")
    assert events == ["show", "Schedule", "Alert", "hide", "delete"]
