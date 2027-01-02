"""List the changes of a new version once, after the app was updated."""

from __future__ import annotations

import logging
import re
import sys
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QTextBrowser, QVBoxLayout, QWidget

from dafree import __version__
from dafree.gui.geometry import resize_to_screen
from dafree.gui.updates import is_newer
from dafree.i18n import _
from dafree.paths import AppPaths

_WIDTH, _MAX_TEXT_HEIGHT = 520, 320
_MARGIN, _INDENT = 10, 18
_STATE_NAME = "last-version.txt"
_VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
_SECTION = re.compile(r"(?m)^## \[([0-9]+\.[0-9]+\.[0-9]+)\].*\n")


def bundled_changelog() -> str:
    """Read the changelog of a packaged app; other installations have none."""
    folder = getattr(sys, "_MEIPASS", None) if getattr(sys, "frozen", False) else None
    if folder is None:
        return ""
    try:
        return Path(folder, "CHANGELOG.md").read_text(encoding="utf-8")
    except OSError:
        return ""


def changes(changelog: str, previous: str | None, current: str = __version__) -> str:
    """Select the sections after the previous version, or only the current one if it is unknown."""
    parts = _SECTION.split(changelog)[1:]
    sections = [
        (version, text.strip())
        for version, text in zip(parts[::2], parts[1::2], strict=True)
        if version == current
        or (previous is not None and is_newer(version, previous) and is_newer(current, version))
    ]
    if len(sections) == 1:
        return sections[0][1]
    return "\n\n".join(f"## {version}\n\n{text}" for version, text in sections)


def take_previous_version(paths: AppPaths, *, used_before: bool) -> tuple[bool, str | None]:
    """Remember this version and tell whether an older one ran before, and which if known.

    Versions before 1.2 did not leave a note, so their settings are the only trace of them.
    """
    path = paths.data / _STATE_NAME
    previous: str | None = None
    try:
        text = path.read_text(encoding="utf-8").strip()
        previous = text if _VERSION.fullmatch(text) else None
    except (OSError, UnicodeError):
        pass
    if previous == __version__:
        return False, previous
    try:
        path.write_text(f"{__version__}\n", encoding="utf-8")
    except OSError as error:
        # Without the note, the same changes would appear at every start.
        logging.getLogger(__name__).warning("Could not remember the version: %s", error)
        return False, previous
    return (used_before if previous is None else is_newer(__version__, previous)), previous


class WhatsNewDialog(QDialog):
    """Show the changes in a short list that scrolls when it is long."""

    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("dialog.whats-new")
        self.setWindowTitle(_("What's new"))
        self.setWindowModality(Qt.WindowModality.WindowModal)
        layout = QVBoxLayout(self)
        heading = QLabel(_("New in version {version}").format(version=__version__), self)
        heading.setObjectName("strong")
        layout.addWidget(heading)
        self.text = QTextBrowser(self)
        self.text.setAccessibleName(heading.text())
        self.text.setOpenExternalLinks(True)
        # The changelog is in English in every language of the app.
        self.text.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.text.setMarkdown(text)
        document = self.text.document()
        document.setDocumentMargin(_MARGIN)
        document.setIndentWidth(_INDENT)
        layout.addWidget(self.text, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        buttons.button(QDialogButtonBox.StandardButton.Close).setFocus()
        # Fit the window to a short list, and let a long one scroll. The view keeps its document
        # at the width of the hidden window, so a copy has to be measured.
        measured = document.clone(self)
        measured.setDefaultFont(self.text.font())
        measured.setTextWidth(_WIDTH - 4 * _MARGIN)
        needed = min(round(measured.size().height()) + _MARGIN, _MAX_TEXT_HEIGHT)
        measured.deleteLater()
        self.text.setMinimumHeight(min(needed, 100))
        rest = self.sizeHint().height() - self.text.sizeHint().height()
        resize_to_screen(self, _WIDTH, needed + rest)
