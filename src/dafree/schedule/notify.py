"""Send scheduled alert notifications through the configured transports."""

from __future__ import annotations

import json
import logging
import socket
import ssl
import sys
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from http.client import HTTPMessage
from pathlib import Path
from threading import current_thread, main_thread
from typing import IO, TYPE_CHECKING, override
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

from dafree.i18n import _
from dafree.schedule.alerts import AlertHit, format_alert
from dafree.schedule.runner import CommandRunner, SchedulerError, SubprocessRunner, checked
from dafree.schedule.spec import ScheduleSpec

if TYPE_CHECKING:
    from PySide6.QtWidgets import QApplication

_LOG = logging.getLogger(__name__)
_TOAST_MILLISECONDS = 5000
_WEBHOOK_TIMEOUT = 10
_MACOS_CERTIFICATES = Path("/etc/ssl/cert.pem")


class _WebhookRedirects(HTTPRedirectHandler):
    @override
    def redirect_request(
        self, req: Request, fp: IO[bytes], code: int, msg: str, headers: HTTPMessage, newurl: str
    ) -> None:
        # A redirected POST can otherwise become a GET without its payload.
        return None


def _desktop_application() -> QApplication | None:
    if current_thread() is not main_thread():
        return None
    try:
        from PySide6.QtWidgets import QApplication  # noqa: PLC0415 -- optional GUI extra.
    except ImportError:
        return None
    current = QApplication.instance()
    if current is None:
        return QApplication(["dafree-notify"])
    return current if isinstance(current, QApplication) else None


@contextmanager
def desktop_notification_context(spec: ScheduleSpec) -> Iterator[QApplication | None]:
    """Prepare a tray-capable application before PDF creates an offscreen one."""
    if (
        sys.platform in ("win32", "darwin")
        and spec.alerts
        and spec.notify in ("desktop", "both")
        and any(report.format == "pdf" for report in spec.reports)
    ):
        yield _desktop_application()
    else:
        yield None


def _desktop_qt(title: str, body: str) -> bool:
    app = _desktop_application()
    if app is None:
        return False
    from PySide6.QtCore import QEventLoop, QThread, QTimer  # noqa: PLC0415 -- optional GUI extra.
    from PySide6.QtWidgets import QStyle, QSystemTrayIcon  # noqa: PLC0415 -- optional GUI extra.

    if not QSystemTrayIcon.isSystemTrayAvailable() or not QSystemTrayIcon.supportsMessages():
        return False

    icon = app.style().standardIcon(QStyle.StandardPixmap.SP_MessageBoxWarning)
    tray = QSystemTrayIcon(icon, app)
    tray.show()
    tray.showMessage(title, body, QSystemTrayIcon.MessageIcon.Warning, _TOAST_MILLISECONDS)
    if QThread.currentThread().loopLevel() > 0:
        QTimer.singleShot(_TOAST_MILLISECONDS, tray.deleteLater)
    else:
        loop = QEventLoop()
        QTimer.singleShot(_TOAST_MILLISECONDS, loop.quit)
        loop.exec()
        tray.hide()
        tray.deleteLater()
    return True


def _desktop(title: str, body: str, runner: CommandRunner) -> bool:
    if sys.platform.startswith("linux"):
        try:
            checked(runner, ["notify-send", "--app-name", title, "--", title, body])
        except SchedulerError:
            return False
        return True
    if sys.platform in ("win32", "darwin"):
        return _desktop_qt(title, body)
    return False


def _tls_context() -> ssl.SSLContext:
    """Verify webhook servers against the certificates available on this system."""
    context = ssl.create_default_context()
    # The python.org macOS runtime looks for certificates inside its own framework,
    # which the application bundle does not contain. macOS keeps a copy of its own.
    if (
        sys.platform == "darwin"
        and not context.cert_store_stats()["x509_ca"]
        and _MACOS_CERTIFICATES.is_file()
    ):
        context.load_verify_locations(cafile=_MACOS_CERTIFICATES)
    return context


def _webhook(url: str, name: str, hits: Sequence[AlertHit], report_paths: Sequence[Path]) -> bool:
    payload = json.dumps(
        {
            "name": name,
            "host": socket.gethostname(),
            "alerts": [{"rule": format_alert(hit.rule), "value": hit.value} for hit in hits],
            "report_paths": list(map(str, report_paths)),
        },
        allow_nan=False,
    ).encode("utf-8")
    try:
        parsed = urlsplit(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return False
        request = Request(  # noqa: S310 -- validated HTTP(S) schedule webhook.
            url, data=payload, method="POST", headers={"Content-Type": "application/json"}
        )
    except ValueError:
        return False
    opener = build_opener(_WebhookRedirects(), HTTPSHandler(context=_tls_context()))
    for _attempt in range(2):
        try:
            with opener.open(request, timeout=_WEBHOOK_TIMEOUT):
                return True
        except HTTPError as error:
            error.close()
        except (OSError, ValueError):
            continue
    return False


def notify(
    spec: ScheduleSpec,
    hits: Sequence[AlertHit],
    report_paths: Sequence[Path],
    *,
    runner: CommandRunner | None = None,
) -> None:
    """Send configured notifications for triggered alerts and log unavailable transports."""
    if not hits or spec.notify == "none":
        return
    if spec.notify in ("desktop", "both"):
        command_runner = runner if runner is not None else SubprocessRunner()
        body = "\n".join(f"{format_alert(hit.rule)} ({hit.value})" for hit in hits)
        body = f"{spec.name}\n{body}".encode("utf-8", "backslashreplace").decode("utf-8")
        if not _desktop(_("Disk Analyzer Free"), body, command_runner):
            _LOG.warning("Desktop notification unavailable for schedule %s", spec.name)
    if spec.notify in ("webhook", "both") and (
        spec.webhook_url is None or not _webhook(spec.webhook_url, spec.name, hits, report_paths)
    ):
        _LOG.warning("Webhook notification failed for schedule %s", spec.name)
