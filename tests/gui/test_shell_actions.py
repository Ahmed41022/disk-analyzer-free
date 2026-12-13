"""Desktop shell actions stay behind testable platform and Qt boundaries."""

from __future__ import annotations

import json
import sys
import types
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QWidget

from dafree import api
from dafree.actions import shell

pytestmark = pytest.mark.gui


def test_reveal_invokes_platform_command(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "file with spaces.txt"
    calls: list[tuple[list[str], dict[str, Any]]] = []
    monkeypatch.setattr(shell.sys, "platform", "win32")
    monkeypatch.setattr(
        shell.subprocess,
        "Popen",
        lambda args, **kwargs: calls.append((args, kwargs)),
    )

    shell.reveal(path)

    assert calls == [(["explorer.exe", f"/select,{path}"], {"close_fds": True})]


def test_reveal_uses_finder_on_macos(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []
    monkeypatch.setattr(shell.sys, "platform", "darwin")
    monkeypatch.setattr(shell.subprocess, "Popen", lambda args, **kwargs: calls.append(args))

    path = tmp_path / "file.txt"
    shell.reveal(path)

    assert calls == [["open", "-R", str(path)]]


def test_reveal_uses_file_manager_dbus_when_available(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "file.txt"
    shown: list[Path] = []
    launched: list[list[str]] = []
    monkeypatch.setattr(shell.sys, "platform", "linux")
    monkeypatch.setattr(shell, "_show_items_dbus", lambda value: shown.append(value) or True)
    monkeypatch.setattr(shell.subprocess, "Popen", lambda args, **kwargs: launched.append(args))

    shell.reveal(path)

    assert shown == [path]
    assert launched == []


def test_show_items_uses_freedesktop_dbus_signature(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "file with spaces.txt"
    calls: list[tuple[str, tuple[object, ...]]] = []

    class Bus:
        def isConnected(self) -> bool:
            return True

    class Connection:
        @staticmethod
        def sessionBus() -> Bus:
            return Bus()

    class Reply:
        def type(self) -> int:
            return 0

    class Interface:
        def __init__(self, *args: object) -> None:
            self.arguments = args

        def isValid(self) -> bool:
            return True

        def call(self, method: str, *args: object) -> Reply:
            calls.append((method, args))
            return Reply()

    class Message:
        class MessageType:
            ErrorMessage = 1

    fake_dbus = types.ModuleType("PySide6.QtDBus")
    fake_dbus.QDBusConnection = Connection
    fake_dbus.QDBusInterface = Interface
    fake_dbus.QDBusMessage = Message
    monkeypatch.setitem(sys.modules, "PySide6.QtDBus", fake_dbus)

    assert shell._show_items_dbus(path)

    expected_uri = shell._file_uri(path)
    assert calls == [("ShowItems", ([expected_uri], ""))]


def test_file_uri_preserves_surrogate_escaped_native_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    native_prefix = f"/{tmp_path.name}"
    native_bytes = native_prefix.encode("ascii") + b"/native-\xff"
    monkeypatch.setattr(
        shell.os.path,
        "abspath",
        lambda value: f"{native_prefix}/native-\udcff",
    )
    monkeypatch.setattr(shell.os, "fsencode", lambda value: native_bytes)

    assert shell._file_uri(tmp_path / "unused") == f"file://{native_prefix}/native-%FF"


def test_reveal_falls_back_to_parent_with_xdg_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "file.txt"
    calls: list[list[str]] = []
    monkeypatch.setattr(shell.sys, "platform", "linux")
    monkeypatch.setattr(shell, "_show_items_dbus", lambda value: False)
    monkeypatch.setattr(shell.subprocess, "Popen", lambda args, **kwargs: calls.append(args))

    shell.reveal(path)

    assert calls == [["xdg-open", str(tmp_path)]]


def test_open_path_uses_a_local_file_url(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "document.txt"
    opened: list[QUrl] = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url) or True)

    shell.open_path(path)

    assert len(opened) == 1
    assert opened[0].isLocalFile()
    assert Path(opened[0].toLocalFile()) == path


def test_open_path_reports_desktop_service_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: False)

    with pytest.raises(RuntimeError, match="Could not open path"):
        shell.open_path(tmp_path / "missing.txt")


def test_open_path_does_not_dispatch_a_lossy_url(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[QUrl] = []
    monkeypatch.setattr(QDesktopServices, "openUrl", lambda url: opened.append(url) or True)

    with pytest.raises(RuntimeError, match="Could not open path"):
        shell.open_path(tmp_path / "bad-\udcff")

    assert not opened


def test_copy_path_preserves_native_path_mime(qtbot: Any, tmp_path: Path) -> None:
    path = tmp_path / "bad-\udcff"

    shell.copy_path([path])

    mime = QApplication.clipboard().mimeData()
    assert mime.text().endswith(r"bad-\udcff")
    assert bytes(mime.data("application/x-dafree-native-path")).decode(
        "utf-8", "surrogatepass"
    ) == str(path)


def test_copy_multiple_paths_uses_unambiguous_native_payload(qtbot: Any, tmp_path: Path) -> None:
    paths = (tmp_path / "one", tmp_path / "line\nbreak")

    shell.copy_path(paths)

    mime = QApplication.clipboard().mimeData()
    assert mime.text() == "\n".join(str(path) for path in paths)
    raw = bytes(mime.data("application/x-dafree-native-paths+json"))
    assert json.loads(raw) == [str(path) for path in paths]


def test_copy_empty_sequence_leaves_clipboard_unchanged(qtbot: Any) -> None:
    QApplication.clipboard().setText("keep this")

    shell.copy_path(())

    assert QApplication.clipboard().text() == "keep this"


def test_show_properties_delegates_only_on_windows(
    qtbot: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "file.txt"
    calls: list[Path] = []

    def show(path_value: str | Path) -> bool:
        calls.append(Path(path_value))
        return True

    monkeypatch.setattr(api.platform, "show_properties", show)
    monkeypatch.setattr(shell.sys, "platform", "win32")

    assert shell.show_properties(path, QWidget())
    assert calls == [path]

    monkeypatch.setattr(shell.sys, "platform", "linux")
    assert not shell.show_properties(path)
    assert calls == [path]
