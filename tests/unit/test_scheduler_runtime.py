"""Check schedule transports without installing tasks or sending notifications."""

import json
from collections.abc import Sequence
from contextlib import nullcontext
from pathlib import Path
from urllib.request import Request

import pytest

from dafree.schedule import notify as delivery
from dafree.schedule import runner as runtime
from dafree.schedule.alerts import AlertHit, TotalAbove
from dafree.schedule.backends.crontab import CrontabScheduler
from dafree.schedule.backends.systemd import SystemdUserScheduler
from dafree.schedule.runner import CommandResult, SchedulerError
from dafree.schedule.spec import ScheduleSpec

_WEBHOOK_ATTEMPTS = 2
_WEBHOOK_TIMEOUT = 10


class FakeRunner:
    def __init__(self, result: CommandResult | None = None) -> None:
        self.result = result if result is not None else CommandResult(0)
        self.calls: list[tuple[str, ...]] = []

    def run(self, argv: Sequence[str], *, input: str | None = None) -> CommandResult:
        self.calls.append(tuple(argv))
        return self.result


def test_enable_scheduler_prefers_available_linux_manager(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runtime.sys, "platform", "linux")
    runner = FakeRunner()
    assert isinstance(runtime.default_scheduler(runner), SystemdUserScheduler)
    assert runner.calls == [("systemctl", "--user", "show-environment")]

    runner.result = CommandResult(1, stderr="No user bus")
    assert isinstance(runtime.default_scheduler(runner), CrontabScheduler)


def test_missing_command_diagnostic_uses_scheduler_error() -> None:
    class MissingRunner:
        def run(self, argv: Sequence[str], *, input: str | None = None) -> CommandResult:
            raise FileNotFoundError(argv[0])

    with pytest.raises(SchedulerError, match="Could not run systemctl"):
        runtime.checked(MissingRunner(), ["systemctl", "--user", "daemon-reload"])


def test_desktop_notify_uses_linux_tool_and_logs_if_unavailable(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(delivery.sys, "platform", "linux")
    runner = FakeRunner(CommandResult(1, stderr="no display"))
    spec = ScheduleSpec("backup", "0 2 * * *", ["/data"], notify="desktop")
    delivery.notify(spec, [AlertHit(TotalAbove(8), 9)], [], runner=runner)
    assert runner.calls == [
        (
            "notify-send",
            "--app-name",
            "Disk Analyzer Free",
            "--",
            "Disk Analyzer Free",
            "backup\ntotal>8B (9)",
        )
    ]
    assert "Desktop notification unavailable" in caplog.text


def test_webhook_posts_payload_and_retries_once(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    calls: list[tuple[Request, int]] = []

    class FakeOpener:
        def open(self, request: Request, timeout: int) -> object:
            calls.append((request, timeout))
            if len(calls) == 1:
                raise TimeoutError("fixture timeout")
            return nullcontext()

    monkeypatch.setattr(delivery, "build_opener", lambda *_: FakeOpener())
    monkeypatch.setattr(delivery.socket, "gethostname", lambda: "fixture")
    report = tmp_path / "usage.html"
    spec = ScheduleSpec(
        "backup", "0 2 * * *", ["/data"], notify="webhook", webhook_url="https://example.com/hook"
    )
    delivery.notify(spec, [AlertHit(TotalAbove(8), 9)], [report])
    assert len(calls) == _WEBHOOK_ATTEMPTS
    assert calls[0] == calls[1]
    request, timeout = calls[0]
    assert timeout == _WEBHOOK_TIMEOUT and request.get_method() == "POST"
    assert request.get_header("Content-type") == "application/json"
    assert request.data is not None
    assert json.loads(request.data) == {
        "name": "backup",
        "host": "fixture",
        "alerts": [{"rule": "total>8B", "value": 9}],
        "report_paths": [str(report)],
    }


def test_no_alerts_skips_transports(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_network(*_args: object) -> None:
        pytest.fail("unexpected webhook request")

    monkeypatch.setattr(delivery, "build_opener", no_network)
    runner = FakeRunner()
    spec = ScheduleSpec(
        "backup", "0 2 * * *", ["/data"], notify="both", webhook_url="https://example.com/hook"
    )
    delivery.notify(spec, [], [], runner=runner)
    assert runner.calls == []


def test_frozen_launcher_prefers_the_installed_console_executable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    application = tmp_path / "DiskAnalyzerFree.exe"
    console = tmp_path / "dafree.exe"
    monkeypatch.setattr(runtime.sys, "frozen", True, raising=False)
    monkeypatch.setattr(runtime.sys, "executable", str(application))
    monkeypatch.setattr(runtime.sys, "platform", "win32")
    assert runtime.scheduled_executable() == [str(application)]

    console.touch()
    assert runtime.scheduled_executable() == [str(console)]


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16", "utf-16-le"])
def test_scheduler_decodes_redirected_task_xml(
    monkeypatch: pytest.MonkeyPatch, encoding: str
) -> None:
    xml = '<?xml version="1.0" encoding="UTF-16"?><Task><Description>مسح</Description></Task>'
    monkeypatch.setattr(
        runtime.subprocess,
        "run",
        lambda argv, **kwargs: runtime.subprocess.CompletedProcess(
            argv, 0, xml.encode(encoding), b""
        ),
    )
    monkeypatch.setattr(runtime.locale, "getpreferredencoding", lambda _: "utf-8")
    result = runtime.SubprocessRunner().run(["fixture.exe"])
    assert result.stdout == xml
