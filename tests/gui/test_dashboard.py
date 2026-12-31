"""Sidebar navigation, total cards, drawn icons, and the application icon files."""

# ruff: noqa: PLR2004 -- fixture counts and pixel limits are the assertions here.

import os
import struct
from collections.abc import Callable, Iterator
from importlib.util import find_spec
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

if find_spec("PySide6") is None:
    if os.environ.get("DAFREE_REQUIRE_GUI") == "1":
        pytest.fail("PySide6 is required when DAFREE_REQUIRE_GUI=1", pytrace=False)
    pytest.skip("PySide6 is not installed", allow_module_level=True)

from PySide6.QtCore import QCoreApplication, QEvent, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPalette
from PySide6.QtWidgets import QApplication, QDialog, QDockWidget, QMenuBar, QToolBar, QWidget

from dafree import api
from dafree.api.testing import MockEntry, MockSpec, make_mock_backend
from dafree.gui import main_window
from dafree.gui.main_window import MainWindow
from dafree.gui.theme import icons, palette, title_bar
from dafree.gui.theme.palette import DARK, LIGHT, Theme, apply_palette
from dafree.gui.widgets.view_list import ViewList, ViewStack
from dafree.settings import Settings

pytestmark = pytest.mark.gui
type WindowFactory = Callable[..., MainWindow]
_ROOT = Path(__file__).parents[2]


@pytest.fixture
def make_window(qtbot: QtBot) -> Iterator[WindowFactory]:
    """Create windows that finish their workers before they close."""

    def create(**kwargs) -> MainWindow:
        window = MainWindow(volume_provider=lambda: [], **kwargs)

        def finish(_widget: QWidget) -> None:
            window.close()
            qtbot.waitUntil(lambda: not window.controller.running and not window.runner.busy)

        qtbot.addWidget(window, before_close_func=finish)
        window.show()
        return window

    yield create
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def _views(qtbot: QtBot) -> tuple[ViewStack, ViewList]:
    stack = ViewStack()
    qtbot.addWidget(stack)
    names = ["tree", "charts", "age"]
    views = ViewList(stack, lambda index: names[index] if index < len(names) else "other")
    qtbot.addWidget(views)
    for name in names:
        stack.addTab(QWidget(), name.title())
    views.show()
    return stack, views


def test_view_list_and_stack_follow_each_other(qtbot: QtBot) -> None:
    """Keys, clicks and direct changes select the same view on both sides."""
    stack, views = _views(qtbot)
    assert [views.item(row).text() for row in range(views.count())] == ["Tree", "Charts", "Age"]
    qtbot.keyClick(views, Qt.Key.Key_Down)
    assert stack.currentIndex() == 1
    qtbot.mouseClick(
        views.viewport(),
        Qt.MouseButton.LeftButton,
        pos=views.visualItemRect(views.item(2)).center(),
    )
    assert stack.currentIndex() == 2
    stack.setCurrentIndex(0)
    assert views.currentRow() == 0
    assert stack.tabBar().isHidden()


def test_view_list_skips_views_that_are_not_available(qtbot: QtBot) -> None:
    """A disabled view cannot be opened, and titles and added pages appear at once."""
    stack, views = _views(qtbot)
    stack.setTabEnabled(1, False)
    qtbot.keyClick(views, Qt.Key.Key_Down)
    assert stack.currentIndex() == 2 and views.currentRow() == 2
    stack.setTabText(0, "Files")
    stack.setTabToolTip(0, "All files")
    stack.addTab(QWidget(), "Snapshot")
    assert views.item(0).text() == "Files" and views.item(0).toolTip() == "All files"
    assert views.count() == 4 and stack.tabBar().isHidden()
    assert views.visualItemRect(views.item(3)).bottom() <= views.viewport().height()
    stack.removeTab(3)
    assert views.count() == 3


def test_sidebar_cannot_be_closed_and_selects_views(make_window: WindowFactory) -> None:
    """Closing the only navigation would leave the other views reachable by shortcut only."""
    window = make_window()
    dock = window.findChild(QDockWidget, "locations")
    assert dock is not None
    assert dock.features() == QDockWidget.DockWidgetFeature.NoDockWidgetFeatures
    assert window.views.count() == window.tabs.count() > 9
    window.show_tab("types")
    assert window.views.currentItem().text() == "Types"


def test_one_menu_holds_the_file_and_help_commands(
    qtbot: QtBot, make_window: WindowFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every command stays reachable by mouse and keyboard without a separate menu row."""
    monkeypatch.setattr(main_window, "_MACOS", False)
    window = make_window()
    assert window.main_menu is not None and window.menu_button is not None
    commands = [action for action in window.main_menu.actions() if not action.isSeparator()]
    for action in (
        window.save_snapshot_action,
        window.open_snapshot_action,
        window.export_action,
        window.schedules_action,
        window.guide_action,
        window.updates_action,
        window.about_action,
    ):
        assert action in commands
    assert window.findChild(QMenuBar) is None
    assert window.menu_button.accessibleName() == "Menu"
    seen: list[bool] = []

    def close() -> None:
        assert window.main_menu is not None
        seen.append(window.main_menu.isVisible())
        window.main_menu.close()

    with qtbot.waitActive(window):
        window.activateWindow()
    # The menu blocks until it closes, so look at it from its own event loop.
    QTimer.singleShot(200, close)
    qtbot.keyClick(window, Qt.Key.Key_F10)
    qtbot.waitUntil(lambda: bool(seen))
    assert seen == [True]


def test_macos_keeps_its_menu_bar(
    make_window: WindowFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Mac users look for the menus at the top of the screen."""
    monkeypatch.setattr(main_window, "_MACOS", True)
    window = make_window()
    assert window.menu_button is None
    assert [action.text() for action in window.menuBar().actions()] == ["File", "Help"]
    assert not window.shortcuts.actions["menu"].isEnabled()


def test_scan_controls_appear_only_with_the_progress(
    make_window: WindowFactory, tmp_path: Path
) -> None:
    """Pause and Cancel do nothing without a scan, so the toolbar does not show them."""
    window = make_window()
    toolbar = window.findChild(QToolBar, "scan.controls")
    assert toolbar is not None
    assert window.pause not in toolbar.actions() and window.cancel not in toolbar.actions()
    assert not window.progress_panel.cancel_button.isVisible()
    window.controller.started.emit(api.ScanRequest([tmp_path]))
    assert window.progress_panel.pause_button.isVisible()
    assert window.progress_panel.cancel_button.isVisible()


def test_cards_show_totals_and_the_largest_folder(
    qtbot: QtBot, make_window: WindowFactory, tmp_path: Path
) -> None:
    """A finished scan hides its progress and names the largest folder with its full path."""
    entries = [MockEntry(tmp_path, api.EntryKind.DIR), MockEntry(tmp_path / "alone.bin", size=900)]
    for name, size in (("small", 10), ("large", 500)):
        entries.append(MockEntry(tmp_path / name, api.EntryKind.DIR))
        entries.append(MockEntry(tmp_path / name / "data.bin", size=size))
    settings = Settings(units=api.UnitMode.BYTES)
    window = make_window(settings=settings, scan_backend=make_mock_backend(MockSpec(entries)))
    assert window.summary.largest.text() == "—"
    with qtbot.waitSignal(window.controller.finished):
        window.start_scan(api.ScanRequest([tmp_path], threads=1))
    qtbot.waitUntil(lambda: window.summary.largest.text() == "large")
    assert window.summary.largest.toolTip() == str(tmp_path / "large")
    assert window.summary.files.text() == "3"
    assert window.summary.total.text() == api.format_size(1410, api.UnitMode.BYTES)
    assert window.progress_panel.isHidden()
    window.controller.started.emit(api.ScanRequest([tmp_path]))
    assert window.summary.largest.text() == "—" and window.summary.files.text() == "0"
    assert not window.progress_panel.isHidden()


def test_a_late_largest_folder_does_not_replace_a_new_scan(make_window: WindowFactory) -> None:
    """The answer for an earlier tree is ignored."""
    window = make_window()
    summary = window.summary
    old = type(summary)._found.__globals__["_LargestJob"](summary._owner, summary._generation)
    summary.reset()
    summary._found(old, ("late", "C:/late"))
    assert summary.largest.text() == "—"


@pytest.mark.parametrize("name", sorted(icons._LINES))
def test_every_line_icon_draws_in_the_theme_colour(qapp: QApplication, name: str) -> None:
    """A drawing with a mistake would leave an empty button."""
    apply_palette(qapp, "dark")
    icon = icons.line_icon(name, qapp.palette())
    image = icon.pixmap(18, 18).toImage()
    pixels = [image.pixelColor(x, y) for x in range(image.width()) for y in range(image.height())]
    assert sum(pixel.alpha() > 100 for pixel in pixels) >= 5
    disabled = icon.pixmap(18, 18, QIcon.Mode.Disabled).toImage()
    assert disabled != image


@pytest.mark.parametrize("colours, name", [(DARK, "dark"), (LIGHT, "light")])
def test_stylesheet_has_no_open_placeholders_or_missing_pictures(
    colours: palette.ThemeColours, name: str
) -> None:
    """A wrong name would silently drop the rule."""
    sheet = palette._stylesheet(colours, name)
    assert "@" not in sheet.split("*/", 1)[1]
    pictures = [part.split('"')[1] for part in sheet.split("url(")[1:]]
    assert pictures and all(Path(picture).is_file() for picture in pictures)


def test_icons_follow_a_theme_change(qapp: QApplication, make_window: WindowFactory) -> None:
    """Dark icons on a dark window would be invisible."""
    apply_palette(qapp, "light")
    window = make_window()
    before = window.cancel.icon().pixmap(18, 18).toImage()
    apply_palette(qapp, "dark")
    qapp.processEvents()
    assert window.cancel.icon().pixmap(18, 18).toImage() != before
    assert window.palette().color(QPalette.ColorRole.Accent).name() == DARK.accent


@pytest.mark.parametrize("colours, name", [(DARK, "dark"), (LIGHT, "light")])
def test_new_scan_icon_contrasts_with_its_button(
    qapp: QApplication, make_window: WindowFactory, colours: palette.ThemeColours, name: Theme
) -> None:
    """The primary button has its own background, so the window text colour does not fit."""
    apply_palette(qapp, name)
    image = make_window().new_scan.icon().pixmap(18, 18).toImage()
    pixels = [image.pixelColor(x, y) for x in range(image.width()) for y in range(image.height())]
    strongest = max(pixels, key=lambda pixel: pixel.alpha())
    assert strongest.alpha() > 200
    wanted = QColor(colours.on_accent)
    assert abs(strongest.lightness() - wanted.lightness()) < 12


def test_title_bars_use_the_colours_of_the_app(
    qtbot: QtBot,
    qapp: QApplication,
    make_window: WindowFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The main window and dialogs match the bar below, also after a theme change."""
    values: dict[int, dict[int, int]] = {}

    def record(handle: int, attribute: int, value: int) -> None:
        values.setdefault(handle, {})[attribute] = value

    def expected(colours: palette.ThemeColours) -> dict[int, int]:
        bytes_of = [bytes.fromhex(name[1:]) for name in (colours.window, colours.text)]
        caption, text = (int.from_bytes(value, "little") for value in bytes_of)
        return {20: int(colours is DARK), 35: caption, 36: text}

    monkeypatch.setattr(title_bar, "_set_attribute", record)
    apply_palette(qapp, "dark")
    window = make_window()
    window._title_bars._enabled = True
    dialog = QDialog(window)
    qtbot.addWidget(dialog)
    dialog.show()
    with qtbot.waitActive(dialog):
        dialog.activateWindow()
    window._title_bars.refresh()
    handles = {int(widget.winId()) for widget in (window, dialog)}
    assert set(values) == handles
    for handle in handles:
        assert expected(DARK).items() <= values[handle].items()
    apply_palette(qapp, "light")
    qapp.processEvents()
    for handle in handles:
        assert expected(LIGHT).items() <= values[handle].items()


def test_packages_share_the_application_icon() -> None:
    """Each package refers to an icon file that has the sizes its system asks for."""
    packaging = _ROOT / "packaging"
    if not packaging.is_dir():
        pytest.skip("The packaging files are not part of an installed copy")
    source = _ROOT / "src/dafree/gui/theme/app.svg"
    linux = packaging / "linux/io.github.Ahmed41022.diskanalyzerfree.svg"
    assert linux.read_bytes() == source.read_bytes()
    assert (_ROOT / "docs/images/logo.svg").read_bytes() == source.read_bytes()
    windows = (packaging / "windows/dafree.ico").read_bytes()
    count = struct.unpack_from("<HHH", windows)[2]
    sizes = {windows[6 + 16 * index] or 256 for index in range(count)}
    assert {16, 32, 48, 256} <= sizes
    assert (packaging / "macos/dafree.icns").read_bytes().startswith(b"icns")
    for user, name in (
        ("pyinstaller/dafree.spec", "dafree.ico"),
        ("pyinstaller/dafree.spec", "dafree.icns"),
        ("windows/inno/setup.iss", "dafree.ico"),
        ("windows/wix/Product.wxs", "dafree.ico"),
    ):
        assert name in (packaging / user).read_text(encoding="utf-8"), user
