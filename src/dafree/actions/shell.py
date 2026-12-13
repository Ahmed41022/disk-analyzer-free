"""Open, reveal, copy, and inspect filesystem paths through desktop services."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import quote_from_bytes

from dafree import api

if TYPE_CHECKING:
    from PySide6.QtWidgets import QWidget

_NATIVE_PATH_MIME = "application/x-dafree-native-path"
_NATIVE_PATHS_MIME = "application/x-dafree-native-paths+json"
_FILE_MANAGER_SERVICE = "org.freedesktop.FileManager1"
_FILE_MANAGER_PATH = "/org/freedesktop/FileManager1"
_FILE_MANAGER_INTERFACE = "org.freedesktop.FileManager1"


def _file_uri(path: Path) -> str:
    """Encode the native filesystem bytes into a local-file URI without lossy QStrings."""
    absolute = os.path.abspath(os.fspath(path))  # noqa: PTH100 -- lexical; do not resolve links.
    return "file://" + quote_from_bytes(os.fsencode(absolute), safe="/")


def _show_items_dbus(path: Path) -> bool:
    """Ask the freedesktop file manager to select a local file, if a session bus exists."""
    try:
        from PySide6.QtDBus import (  # noqa: PLC0415 -- Linux-only optional desktop service.
            QDBusConnection,
            QDBusInterface,
            QDBusMessage,
        )

        bus = QDBusConnection.sessionBus()
        interface = QDBusInterface(
            _FILE_MANAGER_SERVICE,
            _FILE_MANAGER_PATH,
            _FILE_MANAGER_INTERFACE,
            bus,
        )
        if not bus.isConnected() or not interface.isValid():
            return False
        uri = _file_uri(path)
        # FileManager1.ShowItems has signature ShowItems(as URIs, s StartupId).
        reply = interface.call("ShowItems", [uri], "")
        return reply.type() != QDBusMessage.MessageType.ErrorMessage
    except (ImportError, RuntimeError, TypeError):
        return False


def _launch(arguments: list[str]) -> None:
    """Launch a platform helper without a shell or inherited file handles."""
    try:
        subprocess.Popen(  # noqa: S603 -- fixed platform executables and argument arrays.
            arguments,
            close_fds=True,
        )
    except OSError as error:
        raise RuntimeError(f"Could not launch desktop action: {error}") from error


def reveal(path: Path) -> None:
    """Show a path in its containing folder, selecting files where supported."""
    path = Path(path)
    if sys.platform == "win32":
        _launch(["explorer.exe", f"/select,{path}"])
    elif sys.platform == "darwin":
        _launch(["open", "-R", str(path)])
    else:
        if _show_items_dbus(path):
            return
        _launch(["xdg-open", str(path.parent)])


def open_path(path: Path) -> None:
    """Open a path with the user's default desktop application."""
    from PySide6.QtCore import QUrl  # noqa: PLC0415 -- GUI dependency remains lazy.
    from PySide6.QtGui import QDesktopServices  # noqa: PLC0415

    url = QUrl.fromLocalFile(str(path))
    if Path(url.toLocalFile()) != path or not QDesktopServices.openUrl(url):
        raise RuntimeError(f"Could not open path: {path}")


def copy_path(paths: Sequence[Path]) -> None:
    """Copy readable newline-separated paths and a lossless native clipboard payload."""
    from dafree.gui import _copy_text, _display_text  # noqa: PLC0415 -- GUI-only clipboard.

    values = tuple(map(str, paths))
    if not values:
        return
    text = "\n".join(_display_text(value) for value in values)
    if len(values) == 1:
        formats = {_NATIVE_PATH_MIME: values[0].encode("utf-8", errors="surrogatepass")}
    else:
        formats = {_NATIVE_PATHS_MIME: json.dumps(values, ensure_ascii=True).encode("ascii")}
    _copy_text(text, formats)


def show_properties(path: Path, parent: QWidget | None = None) -> bool:
    """Open the native Windows properties sheet when available; let callers fall back otherwise."""
    del parent  # The Windows shell API owns its native property window.
    if sys.platform != "win32":
        return False
    return api.platform.show_properties(path)
