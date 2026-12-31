"""Look for a newer release on GitHub and install it with the Windows setup program."""

from __future__ import annotations

import hashlib
import logging
import os
import re
import subprocess
import sys
import sysconfig
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from io import BufferedReader
from pathlib import Path

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtNetwork import (
    QNetworkAccessManager,
    QNetworkReply,
    QNetworkRequest,
    QSslSocket,
)

from dafree import __version__
from dafree.i18n import _

RELEASES_URL = "https://github.com/Ahmed41022/disk-analyzer-free/releases/"
_CHECKSUMS = "latest/download/SHA256SUMS.txt"
_SETUP = re.compile(
    r"([0-9a-f]{64})  (DiskAnalyzerFree-([0-9]+\.[0-9]+\.[0-9]+)-(x64|arm64)-setup\.exe)"
)
_SETUP_NAME = re.compile(r"DiskAnalyzerFree-[0-9.]+-(x64|arm64)-setup\.exe(\.part)?")
_ARCHITECTURES = {"win-amd64": "x64", "win-arm64": "arm64"}
_MAX_CHECKSUMS = 64 * 1024
_MAX_SETUP = 300_000_000
_TIMEOUT_MS = 15_000


@dataclass(frozen=True)
class Setup:
    """One setup program and the checksum that its release lists for it."""

    name: str
    sha256: str


@dataclass(frozen=True)
class Release:
    """A published version with its setup programs by processor architecture."""

    version: str
    setups: dict[str, Setup]

    @property
    def page(self) -> str:
        """The page with the release notes and every package."""
        return f"{RELEASES_URL}tag/v{self.version}"


@dataclass(frozen=True)
class Download:
    """A setup program on this computer that still has to match its checksum when it starts."""

    path: Path
    sha256: str


def parse_release(checksums: str) -> Release:
    """Read the version and the setup programs from the checksum list of a release."""
    found = [match for line in checksums.splitlines() if (match := _SETUP.fullmatch(line))]
    versions = {match[3] for match in found}
    if len(versions) != 1:
        raise ValueError(_("The list of files on GitHub is not valid."))
    return Release(versions.pop(), {match[4]: Setup(match[2], match[1]) for match in found})


def is_newer(version: str, current: str = __version__) -> bool:
    """Compare the numbers of two versions; an unknown current version is never replaced."""
    numbers = [re.match(r"([0-9]+)\.([0-9]+)\.([0-9]+)", text) for text in (version, current)]
    if numbers[0] is None or numbers[1] is None:
        return False
    return tuple(map(int, numbers[0].groups())) > tuple(map(int, numbers[1].groups()))


def can_connect() -> bool:
    """Select the encryption for secure connections and tell whether it works."""
    if sys.platform == "win32":
        # Qt prefers any OpenSSL that it finds on PATH, which can crash beside Python's own.
        QSslSocket.setActiveBackend("schannel")
    return QSslSocket.supportsSsl()


def installed_by_setup() -> bool:
    """Whether the Windows setup program installed this copy, so that it can replace it."""
    return (
        sys.platform == "win32"
        and bool(getattr(sys, "frozen", False))
        and any(Path(sys.executable).parent.glob("unins*.exe"))
    )


class Updater(QObject):
    """Ask GitHub for the latest release and download its setup program when requested.

    The parent owns the updater. A finished request still refers to it while Qt deletes the request.
    """

    found = Signal(object)
    upToDate = Signal()
    failed = Signal(str)
    progressChanged = Signal(object, object)
    downloaded = Signal(object)

    def __init__(self, folder: Path | None, parent: QObject) -> None:
        super().__init__(parent)
        self._folder = folder / "update" if folder is not None else None
        self._network: QNetworkAccessManager | None = None
        self._reply: QNetworkReply | None = None
        self.release: Release | None = None

    @property
    def setup(self) -> Setup | None:
        """The setup program that can replace this copy of the app, if there is one."""
        if self.release is None or self._folder is None or not installed_by_setup():
            return None
        return self.release.setups.get(_ARCHITECTURES.get(sysconfig.get_platform(), ""))

    def check(self) -> None:
        """Read the checksum list of the latest release, which also names its version."""
        if self._reply is not None:
            return
        self._remove_old_setups()
        data = bytearray()

        def finish() -> None:
            release = parse_release(data.decode("ascii", "replace"))
            if is_newer(release.version):
                self.release = release
                self.found.emit(release)
            else:
                self.release = None
                self.upToDate.emit()

        self._get(RELEASES_URL + _CHECKSUMS, _MAX_CHECKSUMS, data.extend, finish)

    def download(self) -> None:
        """Fetch the setup program into the data folder of the app and compare its checksum."""
        release, setup, folder = self.release, self.setup, self._folder
        if release is None or setup is None or folder is None or self._reply is not None:
            return
        partial = folder / f"{setup.name}.part"
        try:
            if folder.is_symlink() or folder.is_junction():
                raise OSError(f"Unsafe update folder: {folder}")
            folder.mkdir(parents=True, exist_ok=True)
            stream = partial.open("wb")
        except OSError as error:
            self.failed.emit(str(error))
            return
        digest = hashlib.sha256()

        def write(data: bytes) -> None:
            stream.write(data)
            digest.update(data)

        def finish() -> None:
            stream.close()
            if digest.hexdigest() != setup.sha256:
                raise ValueError(_("The download is damaged. Try again."))
            path = partial.with_suffix("")
            partial.replace(path)
            self.downloaded.emit(Download(path, setup.sha256))

        def discard() -> None:
            stream.close()
            with suppress(OSError):
                partial.unlink(missing_ok=True)

        url = f"{RELEASES_URL}download/v{release.version}/{setup.name}"
        self._get(url, _MAX_SETUP, write, finish, discard)

    def cancel(self) -> None:
        """Stop the running request without reporting a result."""
        reply, self._reply = self._reply, None
        if reply is not None:
            reply.abort()

    def _get(
        self,
        url: str,
        limit: int,
        write: Callable[[bytes], object],
        done: Callable[[], None],
        discard: Callable[[], None] = lambda: None,
    ) -> None:
        if self._network is None:
            can_connect()
            self._network = QNetworkAccessManager(self)
        request = QNetworkRequest(QUrl(url))
        request.setTransferTimeout(_TIMEOUT_MS)
        request.setHeader(QNetworkRequest.KnownHeaders.UserAgentHeader, "DiskAnalyzerFree")
        reply = self._network.get(request)
        self._reply = reply
        received = 0
        problem: str | None = None

        def read() -> None:
            nonlocal received, problem
            data = bytes(reply.readAll().data())
            received += len(data)
            try:
                if received > limit:
                    raise ValueError(_("The file on GitHub is larger than expected."))
                write(data)
            except (OSError, ValueError) as error:
                problem = str(error)
                reply.abort()

        def finish() -> None:
            nonlocal problem
            reply.deleteLater()
            if self._reply is not reply:
                discard()
                return
            self._reply = None
            if problem is None and reply.error() != QNetworkReply.NetworkError.NoError:
                problem = reply.errorString()
            if problem is None:
                try:
                    done()
                except (OSError, ValueError) as error:
                    problem = str(error)
            if problem is not None:
                discard()
                logging.getLogger(__name__).info("Update request failed: %s", problem)
                self.failed.emit(problem)

        reply.readyRead.connect(read)
        reply.downloadProgress.connect(self.progressChanged.emit)
        reply.finished.connect(finish)

    def _remove_old_setups(self) -> None:
        """Delete the setup program that a previous update left in the data folder."""
        if self._folder is None or self._folder.is_symlink() or self._folder.is_junction():
            return
        with suppress(OSError):
            for path in self._folder.iterdir():
                if _SETUP_NAME.fullmatch(path.name) and path.is_file():
                    path.unlink()


@contextmanager
def _unchanged(path: Path) -> Iterator[BufferedReader]:
    """Open a file so that no other program can replace it before it runs."""
    if sys.platform != "win32":
        raise OSError("The setup program needs Windows")
    import _winapi  # noqa: PLC0415 -- Windows only.
    import msvcrt  # noqa: PLC0415 -- Windows only.

    share_read = 1
    handle = _winapi.CreateFile(
        str(path), _winapi.GENERIC_READ, share_read, 0, _winapi.OPEN_EXISTING, 0, 0
    )
    with os.fdopen(msvcrt.open_osfhandle(handle, os.O_RDONLY), "rb") as stream:
        yield stream


def setup_options(folder: Path, process: int) -> list[str]:
    """Update one folder without questions after a process has ended, then start the app."""
    return [
        "/SILENT",
        "/SUPPRESSMSGBOXES",
        "/NORESTART",
        f"/DIR={folder}",
        "/LOG=setup.log",
        f"/UPDATE={process}",
    ]


def start_setup(download: Download) -> None:
    """Start the downloaded setup program if it still matches its checksum."""
    # A child would otherwise take over the state of the packaged Python runtime.
    environment = {key: value for key, value in os.environ.items() if not key.startswith("_PYI")}
    environment["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    options = setup_options(Path(sys.executable).parent, os.getpid())
    with _unchanged(download.path) as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != download.sha256:
            raise ValueError(_("The download is damaged. Try again."))
        subprocess.Popen(  # noqa: S603 -- The checksum of the release matches this file.
            [str(download.path), *options], env=environment, cwd=download.path.parent
        )
