"""The update check, the download and the hand-over to the Windows setup program."""

import hashlib
import os
import subprocess
import sys
import threading
from collections.abc import Callable, Iterator
from functools import partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest
from pytestqt.qtbot import QtBot

if find_spec("PySide6") is None:
    if os.environ.get("DAFREE_REQUIRE_GUI") == "1":
        pytest.fail("PySide6 is required when DAFREE_REQUIRE_GUI=1", pytrace=False)
    pytest.skip("PySide6 is not installed", allow_module_level=True)

from PySide6.QtCore import QDir, QObject, QTimer
from PySide6.QtWidgets import QApplication, QToolButton

from dafree.gui import app as bootstrap
from dafree.gui import updates
from dafree.gui.dialogs import update_dialog
from dafree.gui.dialogs.update_dialog import UpdateDialog
from dafree.gui.main_window import MainWindow
from dafree.gui.updates import Download, Release, Setup, Updater, is_newer, parse_release
from dafree.paths import AppPaths
from dafree.settings import Settings

pytestmark = pytest.mark.gui
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Windows setup program")

PAYLOAD = b"setup program" * 1000
NAME = "DiskAnalyzerFree-9.8.7-x64-setup.exe"


def checksums(sha256: str = hashlib.sha256(PAYLOAD).hexdigest()) -> bytes:
    """List the files of a release as SHA256SUMS.txt does."""
    other = "0" * 64
    names = ("DiskAnalyzerFree-9.8.7-x64.msi", "disk_analyzer_free-9.8.7.tar.gz")
    arm = NAME.replace("x64", "arm64")
    lines = [f"{sha256}  {NAME}", f"{other}  {arm}", *(f"{other}  {name}" for name in names)]
    return "\n".join(lines).encode() + b"\n"


@pytest.fixture
def files(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, bytes]]:
    """Serve releases from this computer instead of GitHub."""
    served = {
        "/latest/download/SHA256SUMS.txt": checksums(),
        f"/download/v9.8.7/{NAME}": PAYLOAD,
    }

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            body = served.get(self.path)
            self.send_response(200 if body is not None else 404)
            self.send_header("Content-Length", str(len(body or b"")))
            self.end_headers()
            self.wfile.write(body or b"")

        def log_message(self, *_args: object) -> None:
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
        thread.start()
        monkeypatch.setattr(updates, "RELEASES_URL", f"http://127.0.0.1:{server.server_port}/")
        yield served
        server.shutdown()
        thread.join()


@pytest.fixture
def installed(monkeypatch: pytest.MonkeyPatch) -> None:
    """Treat this copy as one that the x64 setup program installed."""
    monkeypatch.setattr(updates, "installed_by_setup", lambda: True)
    monkeypatch.setattr(updates.sysconfig, "get_platform", lambda: "win-amd64")


@pytest.fixture
def updater(qtbot: QtBot, tmp_path: Path) -> Iterator[Updater]:
    """Keep the owner until Qt has deleted the finished requests."""
    owner = QObject()
    yield Updater(tmp_path, owner)
    with qtbot.waitSignal(owner.destroyed):
        owner.deleteLater()


def found(qtbot: QtBot, updater: Updater) -> Release:
    """Check once and return the newer release."""
    with qtbot.waitSignal(updater.found) as signal:
        updater.check()
    return signal.args[0]


def test_release_is_read_from_its_checksum_list() -> None:
    release = parse_release(checksums().decode())
    assert release.version == "9.8.7"
    assert set(release.setups) == {"x64", "arm64"}
    assert release.setups["x64"] == Setup(NAME, hashlib.sha256(PAYLOAD).hexdigest())
    assert release.page.endswith("/tag/v9.8.7")


@pytest.mark.parametrize(
    "text",
    [
        "",
        "<html>Not Found</html>",
        f"{'0' * 64}  ../{NAME}",
        f"{'0' * 63}  {NAME}",
        f"{'0' * 64}  {NAME}\n{'0' * 64}  {NAME.replace('9.8.7', '9.8.8')}",
    ],
)
def test_other_text_is_not_a_release(text: str) -> None:
    with pytest.raises(ValueError):
        parse_release(text)


@pytest.mark.parametrize(
    "version,current,newer",
    [
        ("1.1.0", "1.0.9", True),
        ("1.10.0", "1.9.0", True),
        ("1.0.1", "1.0.1", False),
        ("1.0.0", "1.0.1", False),
        ("1.1.0", "1.1.0rc1", False),
        ("1.1.0", "unknown", False),
    ],
)
def test_only_higher_versions_are_newer(version: str, current: str, newer: bool) -> None:
    assert is_newer(version, current) is newer


def test_check_offers_a_newer_release(qtbot: QtBot, files, installed, updater: Updater) -> None:
    assert found(qtbot, updater).version == "9.8.7"
    assert updater.setup is not None and updater.setup.name == NAME


def test_check_finds_nothing_newer(
    qtbot: QtBot, files, updater: Updater, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(updates, "is_newer", lambda version: False)
    with qtbot.waitSignal(updater.upToDate):
        updater.check()
    assert updater.release is None


@pytest.mark.parametrize("answer", [None, b"no list", b"x" * (updates._MAX_CHECKSUMS + 1)])
def test_a_wrong_answer_is_a_failed_check(
    qtbot: QtBot, files, updater: Updater, answer: bytes | None
) -> None:
    path = "/latest/download/SHA256SUMS.txt"
    if answer is None:
        del files[path]
    else:
        files[path] = answer
    with qtbot.waitSignal(updater.failed) as signal:
        updater.check()
    assert signal.args[0]
    assert updater.release is None


def test_download_keeps_only_the_complete_setup(
    qtbot: QtBot, files, installed, updater: Updater, tmp_path: Path
) -> None:
    found(qtbot, updater)
    progress: list[tuple[int, int]] = []
    updater.progressChanged.connect(lambda done, total: progress.append((done, total)))
    with qtbot.waitSignal(updater.downloaded) as signal:
        updater.download()
    assert progress[-1] == (len(PAYLOAD), len(PAYLOAD))
    download = signal.args[0]
    assert download.path == tmp_path / "update" / NAME
    assert download.path.read_bytes() == PAYLOAD
    assert [path.name for path in download.path.parent.iterdir()] == [NAME]
    # The next check removes what the update left behind, but no other file.
    other = download.path.with_name("setup.log")
    other.touch()
    found(qtbot, updater)
    assert list(download.path.parent.iterdir()) == [other]


@pytest.mark.parametrize(
    "body", [PAYLOAD[:-1] + b"!", b"", PAYLOAD * 2], ids=["damaged", "empty", "too large"]
)
@pytest.mark.usefixtures("installed")
def test_a_wrong_download_is_deleted(
    qtbot: QtBot, files, updater: Updater, monkeypatch: pytest.MonkeyPatch, body: bytes
) -> None:
    files[f"/download/v9.8.7/{NAME}"] = body
    monkeypatch.setattr(updates, "_MAX_SETUP", len(PAYLOAD))
    found(qtbot, updater)
    folder = updater._folder
    with qtbot.waitSignal(updater.failed):
        updater.download()
    assert folder is not None and not list(folder.iterdir())


def test_cancelled_download_leaves_no_file(
    qtbot: QtBot, files, installed, updater: Updater, tmp_path: Path
) -> None:
    found(qtbot, updater)
    reports: list[object] = []
    updater.failed.connect(reports.append)
    updater.downloaded.connect(reports.append)
    updater.download()
    updater.cancel()
    assert not list((tmp_path / "update").iterdir())
    assert not reports
    assert found(qtbot, updater).version == "9.8.7"


def test_unusable_folder_fails_the_download(
    qtbot: QtBot, files, installed, updater: Updater, tmp_path: Path
) -> None:
    found(qtbot, updater)
    (tmp_path / "update").write_text("not a folder", encoding="utf-8")
    with qtbot.waitSignal(updater.failed):
        updater.download()


def test_only_the_setup_program_replaces_a_copy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The MSI, the portable ZIP, Linux packages and pip have their own way to update."""
    monkeypatch.setattr(updates.sys, "platform", "win32")
    monkeypatch.setattr(updates.sys, "executable", str(tmp_path / "DiskAnalyzerFree.exe"))
    monkeypatch.setattr(updates.sys, "frozen", True, raising=False)
    assert not updates.installed_by_setup()
    (tmp_path / "unins000.exe").touch()
    assert updates.installed_by_setup()
    monkeypatch.setattr(updates.sys, "frozen", False)
    assert not updates.installed_by_setup()


@windows_only
def test_setup_starts_only_with_the_right_checksum(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    setup = tmp_path / NAME
    setup.write_bytes(PAYLOAD)
    monkeypatch.setenv("_PYI_ARCHIVE_FILE", "old")
    started: list[tuple[list[str], dict[str, str]]] = []

    def start(command: list[str], *, env: dict[str, str], cwd: Path) -> None:
        # Nothing can replace the file between the comparison and the start.
        with pytest.raises(PermissionError):
            setup.write_bytes(b"other")
        with pytest.raises(PermissionError):
            setup.unlink()
        started.append((command, env))

    monkeypatch.setattr(updates.subprocess, "Popen", start)
    with pytest.raises(ValueError):
        updates.start_setup(Download(setup, "0" * 64))
    assert not started
    updates.start_setup(Download(setup, hashlib.sha256(PAYLOAD).hexdigest()))
    ((command, environment),) = started
    assert command[0] == str(setup)
    assert f"/UPDATE={os.getpid()}" in command and "/SILENT" in command
    assert f"/DIR={Path(sys.executable).parent}" in command
    assert not any(key.startswith("_PYI") for key in environment)


@windows_only
def test_a_checked_program_can_still_start() -> None:
    """The lock on the file must not keep Windows from running it."""
    program = Path(os.environ["SYSTEMROOT"], "System32", "where.exe")
    with updates._unchanged(program):
        result = subprocess.run(  # noqa: S603 -- A fixed Windows program.
            [str(program), "/?"], capture_output=True, check=False, timeout=30
        )
    assert result.returncode == 0


@pytest.fixture
def make_dialog(qtbot: QtBot, updater: Updater) -> Callable[..., UpdateDialog]:
    def make(release: Release | None = None) -> UpdateDialog:
        updater.release = release
        dialog = UpdateDialog(updater)
        qtbot.addWidget(dialog)
        dialog.show()
        return dialog

    return make


def test_dialog_checks_downloads_and_asks_to_install(
    qtbot: QtBot, files, installed, make_dialog
) -> None:
    dialog = make_dialog()
    assert "Checking" in dialog.heading.text() and not dialog.action.isVisible()
    qtbot.waitUntil(dialog.action.isVisible)
    assert "9.8.7" in dialog.heading.text()
    assert dialog.action.text() == "Update now" and dialog.notes.isVisible()
    with qtbot.waitSignal(dialog.installRequested) as signal:
        dialog.action.click()
        assert dialog.progress.isVisible() and not dialog.action.isVisible()
    assert signal.args[0].path.name == NAME
    assert not dialog.isVisible()


def test_dialog_sends_other_packages_to_the_download_page(
    qtbot: QtBot, files, make_dialog, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[str] = []
    monkeypatch.setattr(
        update_dialog.QDesktopServices, "openUrl", lambda url: opened.append(url.toString())
    )
    dialog = make_dialog(parse_release(checksums().decode()))
    assert dialog.action.text() == "Open download page" and not dialog.notes.isVisible()
    dialog.action.click()
    assert opened == [f"{updates.RELEASES_URL}tag/v9.8.7"]


def test_dialog_reports_the_latest_version_and_failures(
    qtbot: QtBot, files, installed, make_dialog, monkeypatch: pytest.MonkeyPatch
) -> None:
    release = parse_release(checksums().decode())
    files.clear()
    failed = make_dialog()
    qtbot.waitUntil(failed.action.isVisible)
    assert "check for updates" in failed.heading.text() and failed.details.text()
    broken = make_dialog(release)
    broken.action.click()
    qtbot.waitUntil(broken.action.isVisible)
    assert "download the update" in broken.heading.text()
    files["/latest/download/SHA256SUMS.txt"] = checksums()
    monkeypatch.setattr(updates, "is_newer", lambda version: False)
    current = make_dialog()
    qtbot.waitUntil(lambda: "latest version" in current.heading.text())
    assert not current.action.isVisible()


def test_closing_the_dialog_stops_the_download(
    qtbot: QtBot, files, installed, tmp_path: Path, make_dialog
) -> None:
    dialog = make_dialog(parse_release(checksums().decode()))
    dialog.action.click()
    dialog.close_button.click()
    assert not dialog.isVisible()
    assert not list((tmp_path / "update").iterdir())


@pytest.fixture
def window(qtbot: QtBot, tmp_path: Path) -> Iterator[MainWindow]:
    paths = AppPaths(tmp_path, tmp_path / "data", tmp_path / "logs", tmp_path / "snaps", False)
    window = MainWindow(paths=paths, settings=Settings(), volume_provider=lambda: [])
    window.show()
    qtbot.waitUntil(lambda: not window.runner.busy)
    yield window
    window.close()
    window.deleteLater()


def test_a_new_version_shows_a_button_that_installs_it(
    qtbot: QtBot, files, installed, window: MainWindow
) -> None:
    assert not window.update_action.isVisible()
    with qtbot.waitSignal(window.updater.found):
        window.check_for_updates()
    assert window.update_action.isVisible()
    button = window.findChild(QToolButton, "update")
    assert button is not None
    assert button.text() == button.accessibleName() == "Update to 9.8.7"
    window.update_action.trigger()
    dialog = window._update_dialog
    assert dialog is not None
    window.open_updates()
    assert window._update_dialog is dialog
    with qtbot.waitSignal(window.closed):
        dialog.action.click()
    assert window.pending_update is not None and window.pending_update.path.is_file()


def test_the_check_can_be_turned_off(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    checks: list[bool] = []
    monkeypatch.setattr(window.updater, "check", lambda: checks.append(True))
    window._settings.check_for_updates = False
    window.check_for_updates()
    assert not checks
    window._settings.check_for_updates = True
    window.check_for_updates()
    assert checks == [True]


@pytest.mark.parametrize("error", [None, OSError("blocked")])
def test_the_app_starts_the_setup_after_its_window_closed(
    qapp: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: OSError | None
) -> None:
    window = MainWindow(volume_provider=lambda: [])
    download = Download(tmp_path / NAME, "0" * 64)
    window.pending_update = download
    events: list[object] = []
    window.closed.connect(partial(events.append, "closed"))

    def start(value: Download) -> None:
        events.append(value)
        if error is not None:
            raise error

    monkeypatch.setenv("DAFREE_CONFIG_DIR", str(tmp_path))
    monkeypatch.setattr(bootstrap, "create_main_window", lambda **kwargs: window)
    monkeypatch.setattr(bootstrap, "start_setup", start)
    monkeypatch.setattr(
        bootstrap.QMessageBox, "warning", lambda _parent, _title, text: events.append(text)
    )
    monkeypatch.setattr(QApplication, "exec", lambda: 0)
    with TemporaryDirectory(prefix="da-") as directory:
        monkeypatch.setattr(QDir, "tempPath", lambda: directory)
        assert bootstrap.main([]) == 0
    assert events[:2] == ["closed", download]
    assert [("blocked" in str(event)) for event in events[2:]] == ([True] if error else [])


@pytest.mark.parametrize("frozen", [True, False])
def test_only_packages_check_at_the_start(
    qapp: QApplication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, frozen: bool
) -> None:
    window = MainWindow(volume_provider=lambda: [])
    planned: list[object] = []
    monkeypatch.setenv("DAFREE_CONFIG_DIR", str(tmp_path))
    monkeypatch.setattr(bootstrap.sys, "frozen", frozen, raising=False)
    monkeypatch.setattr(bootstrap, "create_main_window", lambda **kwargs: window)
    monkeypatch.setattr(QApplication, "exec", lambda: 0)
    monkeypatch.setattr(QTimer, "singleShot", lambda *args: planned.append(args[-1]))
    with TemporaryDirectory(prefix="da-") as directory:
        monkeypatch.setattr(QDir, "tempPath", lambda: directory)
        assert bootstrap.main([]) == 0
    assert (window.check_for_updates in planned) is frozen
