"""Show whether a newer version exists and install it on request."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QAccessible, QAccessibleEvent, QDesktopServices
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from dafree import __version__
from dafree.gui import _display_text
from dafree.gui.updates import RELEASES_URL, Download, Release, Updater
from dafree.i18n import _

_WIDTH = 440
_PERCENT = 100


class UpdateDialog(QDialog):
    """Follow one updater from the check to the finished download."""

    installRequested = Signal(object)

    def __init__(self, updater: Updater, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("dialog.update")
        self.setWindowTitle(_("Updates"))
        self.setWindowModality(Qt.WindowModality.WindowModal)
        self._updater = updater
        self._downloading = False
        layout = QVBoxLayout(self)
        self.heading = QLabel(self)
        self.heading.setObjectName("strong")
        self.details = QLabel(self)
        for label in (self.heading, self.details):
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setWordWrap(True)
            layout.addWidget(label)
        self.progress = QProgressBar(self)
        self.progress.setAccessibleName(_("Download"))
        self.progress.setRange(0, _PERCENT)
        self.progress.setTextVisible(False)
        layout.addWidget(self.progress)
        layout.addStretch(1)
        self.buttons = QDialogButtonBox(self)
        self.action = QPushButton(self)
        self.action.setObjectName("primary")
        self.action.clicked.connect(self._act)
        self.notes = QPushButton(_("Release notes"), self)
        self.notes.clicked.connect(self._open_page)
        self.close_button = QPushButton(self)
        self.close_button.clicked.connect(self.reject)
        self.buttons.addButton(self.action, QDialogButtonBox.ButtonRole.AcceptRole)
        self.buttons.addButton(self.notes, QDialogButtonBox.ButtonRole.HelpRole)
        self.buttons.addButton(self.close_button, QDialogButtonBox.ButtonRole.RejectRole)
        layout.addWidget(self.buttons)
        self.setMinimumWidth(_WIDTH)
        self._run: Callable[[], object] = self._open_page
        updater.found.connect(self._offer)
        updater.upToDate.connect(self._up_to_date)
        updater.failed.connect(self._failed)
        updater.progressChanged.connect(self._progress)
        updater.downloaded.connect(self._downloaded)
        if updater.release is not None:
            self._offer(updater.release)
        else:
            self._show(_("Checking for updates…"), "", close=_("Cancel"))
            updater.check()

    def _act(self) -> None:
        self._run()

    def _show(
        self,
        heading: str,
        details: str,
        *,
        action: tuple[str, Callable[[], object]] | None = None,
        notes: bool = False,
        close: str,
    ) -> None:
        self.heading.setText(heading)
        self.details.setText(details)
        self.details.setVisible(bool(details))
        self.progress.setVisible(self._downloading)
        self.action.setVisible(action is not None)
        if action is not None:
            text, self._run = action
            self.action.setText(text)
            self.action.setDefault(True)
        self.notes.setVisible(notes)
        self.close_button.setText(close)
        (self.close_button if action is None else self.action).setFocus()
        self.adjustSize()
        QAccessible.updateAccessibility(QAccessibleEvent(self.heading, QAccessible.Event.Alert))

    def _offer(self, release: Release) -> None:
        heading = _("Version {version} is available.").format(version=release.version)
        current = _("You have version {version}.").format(version=__version__)
        if self._updater.setup is None:
            steps = _("Download the package for your system and install it as before.")
            action = (_("Open download page"), self._open_page)
        else:
            steps = _(
                "The app downloads the update, closes to install it and opens again. "
                "Scan results close with it, so save a snapshot first if you need them."
            )
            action = (_("Update now"), self._download)
        self._show(
            heading,
            f"{current} {steps}",
            action=action,
            notes=self._updater.setup is not None,
            close=_("Later"),
        )

    def _up_to_date(self) -> None:
        self._show(
            _("You have the latest version."),
            _("Disk Analyzer Free {version}").format(version=__version__),
            close=_("Close"),
        )

    def _failed(self, message: str) -> None:
        heading = (
            _("Could not download the update.")
            if self._downloading
            else _("Could not check for updates.")
        )
        self._downloading = False
        self._show(
            heading,
            _display_text(message),
            action=(_("Open download page"), self._open_page),
            close=_("Close"),
        )

    def _download(self) -> None:
        release = self._updater.release
        if release is None:
            return
        self._downloading = True
        self.progress.setValue(0)
        self._show(
            _("Downloading version {version}…").format(version=release.version),
            "",
            close=_("Cancel"),
        )
        self._updater.download()

    def _progress(self, received: int, total: int) -> None:
        if self._downloading and total > 0:
            self.progress.setValue(received * _PERCENT // total)

    def _downloaded(self, download: Download) -> None:
        self.accept()
        self.installRequested.emit(download)

    def _open_page(self) -> None:
        release = self._updater.release
        QDesktopServices.openUrl(QUrl(release.page if release else RELEASES_URL + "latest"))

    def reject(self) -> None:
        """Stop a running check or download together with the dialog."""
        self._updater.cancel()
        super().reject()
