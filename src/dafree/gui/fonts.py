"""Read the installed fonts before a name needs one of them."""

from __future__ import annotations

import sys

from PySide6.QtCore import QObject, QTimer
from PySide6.QtGui import QFontDatabase

_INTERVAL_MS = 0  # Clicks and repaints still come first.


def preload_fonts(parent: QObject) -> QTimer | None:
    """Read one font family at a time while the window stays responsive.

    On Windows, Qt reads every installed family at once when it meets the first character that the
    interface font lacks, such as a Chinese folder name. That stopped the window for up to three
    seconds during a scan. Beside a running scan, even one family can take over a second, so the
    window starts scans only after the timer has ended.
    """
    if sys.platform != "win32":
        return None
    families = iter(QFontDatabase.families())
    timer = QTimer(parent)
    timer.setInterval(_INTERVAL_MS)

    def read_next() -> None:
        family = next(families, None)
        if family is None:
            timer.stop()
            timer.deleteLater()
        else:
            QFontDatabase.styles(family)

    timer.timeout.connect(read_next)
    timer.start()
    return timer
