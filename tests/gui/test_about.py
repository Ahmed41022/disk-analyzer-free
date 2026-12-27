"""The About window names the version and leads to the license texts."""

import os
import sys
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

if os.environ.get("DAFREE_REQUIRE_GUI") != "1":
    pytest.importorskip("PySide6")

from PySide6.QtCore import QUrl

from dafree import api
from dafree.gui.dialogs import about

pytestmark = pytest.mark.gui


def test_about_shows_the_version_and_keeps_open_for_licenses(
    qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    opened: list[QUrl] = []
    monkeypatch.setattr(about.QDesktopServices, "openUrl", opened.append)
    dialog = about.AboutDialog()
    qtbot.addWidget(dialog)
    dialog.show()
    assert api.__version__ in dialog.text()
    assert "LGPL-3.0" in dialog.informativeText()
    dialog.licenses.click()
    assert dialog.isVisible()
    assert opened == [QUrl(about._LICENSES_URL)]


@pytest.mark.parametrize("macos", [False, True])
def test_packaged_app_opens_its_own_license_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, macos: bool
) -> None:
    launcher = tmp_path / "app" / "DiskAnalyzerFree"
    bundled = tmp_path / "Frameworks"
    (bundled if macos else launcher.parent).joinpath("licenses").mkdir(parents=True)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(launcher))
    monkeypatch.setattr(sys, "_MEIPASS", str(bundled), raising=False)
    url = about.licenses_url()
    assert url.isLocalFile()
    assert Path(url.toLocalFile()).name == "licenses"
    assert (bundled in Path(url.toLocalFile()).parents) is macos
