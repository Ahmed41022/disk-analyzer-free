"""Native title bars in the colours of the app.

Windows draws the title bar in its own shade, which differs from every colour of the app.
"""

from __future__ import annotations

import ctypes
import sys

from PySide6.QtCore import QObject, Qt
from PySide6.QtGui import QColor, QWindow
from PySide6.QtWidgets import QApplication

from dafree.gui.theme.palette import DARK, colours_of

# https://learn.microsoft.com/windows/win32/api/dwmapi/ne-dwmapi-dwmwindowattribute
_DARK_MODE, _BORDER_COLOUR, _CAPTION_COLOUR, _TEXT_COLOUR = 20, 34, 35, 36
_FRAMED = (Qt.WindowType.Window, Qt.WindowType.Dialog)


def _set_attribute(handle: int, attribute: int, value: int) -> None:
    """Set one attribute; Windows 10 refuses the colours, which only Windows 11 supports."""
    if sys.platform == "win32":
        data = ctypes.c_uint32(value)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(
            ctypes.c_void_p(handle), attribute, ctypes.byref(data), ctypes.sizeof(data)
        )


def _colorref(colour: str) -> int:
    """Convert to the byte order of Windows, which stores blue first."""
    value = QColor(colour)
    return value.red() | value.green() << 8 | value.blue() << 16


class TitleBars(QObject):
    """Colour each window when it first becomes active, and all of them after a theme change."""

    def __init__(self, app: QApplication, parent: QObject) -> None:
        super().__init__(parent)
        self._app = app
        self._enabled = app.platformName() == "windows"
        app.focusWindowChanged.connect(self._colour)

    def refresh(self) -> None:
        """Follow the active theme in every open window."""
        for window in self._app.topLevelWindows():
            # Asking a window that never opened for its handle would create it.
            if window.isVisible():
                self._colour(window)

    def _colour(self, window: QWindow | None) -> None:
        if not self._enabled or window is None or window.type() not in _FRAMED:
            return
        colours, handle = colours_of(self._app.palette()), int(window.winId())
        _set_attribute(handle, _DARK_MODE, int(colours is DARK))
        _set_attribute(handle, _CAPTION_COLOUR, _colorref(colours.window))
        _set_attribute(handle, _TEXT_COLOUR, _colorref(colours.text))
        _set_attribute(handle, _BORDER_COLOUR, _colorref(colours.line))
