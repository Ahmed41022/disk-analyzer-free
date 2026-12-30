"""Show the version and the licenses of the app and its components."""

import sys
from pathlib import Path

from PySide6.QtCore import Qt, QUrl, qVersion
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

from dafree import api
from dafree.i18n import _

_LICENSES_URL = "https://github.com/Ahmed41022/disk-analyzer-free/blob/main/THIRD_PARTY_LICENSES.md"


def licenses_url() -> QUrl:
    """Prefer the texts that a packaged app contains over the online list."""
    if getattr(sys, "frozen", False):
        folders = [Path(sys.executable).resolve().parent]
        # macOS keeps them with the other resources of the app bundle.
        if bundled := getattr(sys, "_MEIPASS", None):
            folders.append(Path(bundled))
        for folder in folders:
            if (folder / "licenses").is_dir():
                return QUrl.fromLocalFile(str(folder / "licenses"))
    return QUrl(_LICENSES_URL)


class AboutDialog(QMessageBox):
    """Name the version first, because problem reports need it."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("dialog.about")
        self.setWindowTitle(_("About Disk Analyzer Free"))
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setIconPixmap(QApplication.windowIcon().pixmap(64, 64))
        self.setText(_("Disk Analyzer Free {version}").format(version=api.__version__))
        self.setInformativeText(
            _(
                "Free and open source software under the MIT License.\n\n"
                "The app uses Qt {version} under the LGPL-3.0 and other open source software."
            ).format(version=qVersion())
        )
        self.licenses = self.addButton(_("Licenses"), QMessageBox.ButtonRole.HelpRole)
        # Opening the licenses keeps this window open.
        self.licenses.clicked.disconnect()
        self.licenses.clicked.connect(lambda: QDesktopServices.openUrl(licenses_url()))
        close = self.addButton(QMessageBox.StandardButton.Close)
        self.setDefaultButton(close)
        self.setEscapeButton(close)
