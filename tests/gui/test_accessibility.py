"""Keyboard, screen-reader, contrast and scaling checks for the whole desktop window."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

if os.environ.get("DAFREE_REQUIRE_GUI") != "1":
    pytest.importorskip("PySide6")

from PySide6.QtCore import QCoreApplication, QEvent, QLocale, Qt, QTimer
from PySide6.QtGui import QAccessible, QAction, QColor, QPalette
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractItemView,
    QAbstractSpinBox,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QHeaderView,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QTableView,
    QTabWidget,
    QToolBar,
    QToolButton,
    QWidget,
)

from dafree import actions, api
from dafree.api.analysis import ChartSlice
from dafree.api.types import ScanIssue
from dafree.gui.delegates.percent_delegate import bar_color
from dafree.gui.dialogs import schedules_dialog
from dafree.gui.dialogs.about import AboutDialog
from dafree.gui.dialogs.delete_dialog import DeleteDialog
from dafree.gui.dialogs.export_dialog import ExportDialog
from dafree.gui.dialogs.move_dialog import MoveDialog
from dafree.gui.dialogs.properties_dialog import PropertiesDialog
from dafree.gui.dialogs.scan_dialog import ScanDialog
from dafree.gui.dialogs.schedule_form import ScheduleForm
from dafree.gui.dialogs.schedules_dialog import SchedulesDialog
from dafree.gui.dialogs.settings_dialog import SettingsDialog
from dafree.gui.main_window import MainWindow
from dafree.gui.theme.palette import Theme, apply_palette
from dafree.gui.views.find_tab import FindTab
from dafree.gui.views.issues_tab import IssuesTab
from dafree.gui.views.tree_tab import TreeTab
from dafree.gui.views.treemap_tab import TreemapTab
from dafree.gui.widgets.bar_chart import BarChart
from dafree.i18n import current_locale, setup
from dafree.paths import AppPaths
from dafree.schedule.runner import InstalledTask
from dafree.settings import Settings

pytestmark = pytest.mark.gui

_TEXT_CONTRAST = 4.5
_LINEAR_LIMIT = 0.04045
_GRAPHIC_CONTRAST = 3.0
_TIMEOUT = 10_000
_INTERACTIVE = (
    QAbstractButton,
    QAbstractItemView,
    QAbstractSpinBox,
    QComboBox,
    QLineEdit,
    QPlainTextEdit,
)
_DIALOGS = (
    "about",
    "delete",
    "move",
    "export",
    "properties",
    "scan",
    "settings",
    "schedules",
    "schedule",
)


@pytest.fixture(autouse=True)
def english_application(qapp: QApplication) -> Iterator[None]:
    """Use the shipped style and palette, and restore process-wide Qt state afterwards."""
    palette, stylesheet, style = qapp.palette(), qapp.styleSheet(), qapp.style().objectName()
    locale, language = QLocale(), current_locale()
    QLocale.setDefault(QLocale("en_US"))
    setup("en_US")
    qapp.setStyle("Fusion")
    apply_palette(qapp, "light")
    yield
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qapp.setStyle(style)
    qapp.setPalette(palette)
    qapp.setStyleSheet(stylesheet)
    QLocale.setDefault(locale)
    setup(language)


class _Desktop:
    """One real window over a small completed scan."""

    def __init__(self, qtbot: QtBot, root: Path) -> None:
        self.data = root / "data"
        for folder in ("first", "second"):
            (self.data / folder).mkdir(parents=True)
            for index in range(3):
                (self.data / folder / f"file{index}.txt").write_bytes(b"x" * 1000 * (index + 1))
        (self.data / "nothing").mkdir()
        self.paths = AppPaths(root / "config", root / "state", root / "logs", root / "snaps", False)
        for path in (self.paths.config, self.paths.data, self.paths.logs, self.paths.snapshots):
            path.mkdir()
        self.qtbot = qtbot
        self.window = MainWindow(paths=self.paths, volume_provider=lambda: [])
        qtbot.addWidget(self.window, before_close_func=lambda widget: self.close())
        self.window.show()
        self.window.activateWindow()
        self.idle()

    def close(self) -> None:
        self.window.close()
        self.qtbot.waitUntil(lambda: not self.window.runner.busy, timeout=_TIMEOUT)

    def idle(self) -> None:
        self.qtbot.waitUntil(lambda: not self.window.runner.busy, timeout=_TIMEOUT)
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)

    def scan(self) -> api.Tree:
        result = api.scan(api.ScanRequest([self.data]))
        self.window._finished(result)
        self.idle()
        return result.tree

    def node(self, tree: api.Tree, *parts: str) -> int:
        node = tree.find_path(self.data.joinpath(*parts))
        assert node is not None
        return node

    def tree_page(self) -> TreeTab:
        self.window.show_tab("tree")
        self.idle()
        page = self.window._pages["tree"]
        assert isinstance(page, TreeTab) and page.table is not None
        return page

    def dialog(self, name: str, tree: api.Tree) -> QDialog:
        """Create a dialog as the main window does, without executing its action."""
        window, settings = self.window, Settings()
        file = self.node(tree, "first", "file1.txt")
        factories: dict[str, Callable[[], QDialog]] = {
            "about": lambda: AboutDialog(window),
            "delete": lambda: DeleteDialog(tree, [file], permanent=True, parent=window),
            "move": lambda: MoveDialog(tree, [file], parent=window),
            "export": lambda: ExportDialog(tree, window.runner, window),
            "properties": lambda: PropertiesDialog(tree, file, settings, window.runner, window),
            "scan": lambda: ScanDialog(
                settings, window.runner, window, paths=self.paths, volume_provider=lambda: []
            ),
            "settings": lambda: SettingsDialog(
                settings,
                window,
                paths=self.paths,
                theme_controller=window._theme,
                runner=window.runner,
            ),
            "schedules": lambda: SchedulesDialog(self.paths, window, runner=window.runner),
            "schedule": lambda: ScheduleForm(parent=window),
        }
        dialog = factories[name]()
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.open()
        dialog.activateWindow()
        self.idle()
        self.qtbot.waitUntil(lambda: dialog.focusWidget() is not None, timeout=_TIMEOUT)
        return dialog

    def activate(self) -> None:
        """Return to the main window; the offscreen platform does not do so by itself."""
        self.window.activateWindow()
        self.qtbot.waitUntil(lambda: QApplication.activeWindow() is self.window, timeout=_TIMEOUT)


class _NoSchedules:
    """Stand in for the operating system's scheduler, which tests must not query."""

    def list(self) -> list[InstalledTask]:
        return []


@pytest.fixture
def desktop(qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _Desktop:
    monkeypatch.setattr(schedules_dialog, "default_scheduler", _NoSchedules)
    return _Desktop(qtbot, tmp_path)


def _describe(widget: QWidget | None) -> str:
    return "nothing" if widget is None else f"{type(widget).__name__} {_name(widget)!r}"


def _name(widget: QWidget) -> str:
    interface = QAccessible.queryAccessibleInterface(widget)
    return interface.text(QAccessible.Text.Name) if interface is not None else ""


def _is_part(widget: QWidget) -> bool:
    """Skip pieces of a Qt control, whose owner carries the name and the focus."""
    parent = widget.parentWidget()
    return (
        isinstance(widget, QHeaderView)
        or widget.focusProxy() is not None
        or widget.objectName().startswith("qt_")
        or isinstance(parent, (QAbstractSpinBox, QComboBox, QAbstractItemView))
    )


def _controls(root: QWidget) -> list[QWidget]:
    """List the visible controls, including any widget that accepts Tab focus."""
    return [
        widget
        for widget in root.findChildren(QWidget)
        if widget.isVisible()
        and widget.window() is root.window()
        and not _is_part(widget)
        and (
            isinstance(widget, _INTERACTIVE)
            or bool(widget.focusPolicy().value & Qt.FocusPolicy.TabFocus.value)
        )
    ]


def _tab_stops(root: QWidget) -> set[QWidget]:
    """List enabled controls that Tab must reach; arrows move inside a radio group."""
    return {
        widget
        for widget in _controls(root)
        if widget.isEnabled() and not (isinstance(widget, QRadioButton) and not widget.isChecked())
    }


def _press_tab(qtbot: QtBot, window: QWidget) -> list[QWidget]:
    """Press Tab until the focus returns to a widget that already had it."""
    visited: list[QWidget] = []
    for _step in range(200):
        focus = window.focusWidget()
        if focus is None or focus in visited:
            return visited
        visited.append(focus)
        qtbot.keyClick(focus, Qt.Key.Key_Tab)
    pytest.fail("Tab never returned to an earlier control")


def _pages(dialog: QDialog) -> Iterator[None]:
    """Visit every page of a dialog, or the dialog itself when it has none."""
    tabs = dialog.findChild(QTabWidget)
    if tabs is None:
        yield
        return
    for index in range(tabs.count()):
        tabs.setCurrentIndex(index)
        tabs.tabBar().setFocus()
        yield


def _show_every_tab(desktop: _Desktop) -> Iterator[str]:
    window = desktop.window
    for index, key in enumerate(window._tab_keys):
        window.tabs.setTabEnabled(index, True)
        window.show_tab(key)
        desktop.idle()
        yield key


def test_all_actions_have_text_and_accessible_name(desktop: _Desktop) -> None:
    """Every action, menu and control says what it is."""
    tree = desktop.scan()
    unnamed: list[str] = []
    for key in _show_every_tab(desktop):
        unnamed += [
            f"{key}: {_describe(item)}" for item in _controls(desktop.window) if not _name(item)
        ]
    for name in _DIALOGS:
        dialog = desktop.dialog(name, tree)
        for _page in _pages(dialog):
            unnamed += [
                f"{name}: {_describe(item)}" for item in _controls(dialog) if not _name(item)
            ]
        dialog.reject()
        desktop.idle()
    unnamed += [
        f"action in {type(action.parent()).__name__}"
        for action in desktop.window.findChildren(QAction)
        if not action.isSeparator() and not action.text()
    ]
    assert not unnamed


def _channel(value: float) -> float:
    return value / 12.92 if value <= _LINEAR_LIMIT else ((value + 0.055) / 1.055) ** 2.4


def _luminance(color: QColor) -> float:
    """Compute WCAG 2.2 relative luminance."""
    red, green, blue = (_channel(v) for v in (color.redF(), color.greenF(), color.blueF()))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def _contrast(first: QColor, second: QColor) -> float:
    low, high = sorted((_luminance(first), _luminance(second)))
    return (high + 0.05) / (low + 0.05)


def _blend(top: QColor, bottom: QColor) -> QColor:
    alpha = top.alphaF()
    return QColor.fromRgbF(
        *(
            a * alpha + b * (1 - alpha)
            for a, b in zip(top.getRgbF()[:3], bottom.getRgbF()[:3], strict=True)  # type: ignore[index]
        )
    )


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_palette_contrast_ratios(qapp: QApplication, theme: Theme) -> None:
    """Text reaches 4.5:1 on every surface; WCAG exempts disabled controls."""
    apply_palette(qapp, theme)
    palette, role = qapp.palette(), QPalette.ColorRole
    surfaces = (role.Window, role.Base, role.AlternateBase, role.Button)
    pairs = [
        (text, surface)
        for text in (role.WindowText, role.Text, role.ButtonText, role.PlaceholderText, role.Link)
        for surface in surfaces
    ]
    pairs += [(role.HighlightedText, role.Highlight), (role.ToolTipText, role.ToolTipBase)]
    ratios = {
        f"{text.name} on {surface.name}": _contrast(palette.color(text), palette.color(surface))
        for text, surface in pairs
    }
    for depth in range(0, 360):
        for text, surface, selected in (
            (role.Text, role.Base, False),
            (role.Text, role.AlternateBase, False),
            (role.HighlightedText, role.Highlight, True),
        ):
            bar = _blend(bar_color(depth, selected=selected), palette.color(surface))
            ratios[f"percentage bar at depth {depth} on {surface.name}"] = _contrast(
                palette.color(text), bar
            )
    assert not {name: ratio for name, ratio in ratios.items() if ratio < _TEXT_CONTRAST}
    outline = _contrast(palette.color(role.Highlight), palette.color(role.Base))
    assert outline >= _GRAPHIC_CONTRAST


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("control", [QCheckBox, QRadioButton])
def test_empty_boxes_stand_out_from_the_window(
    qapp: QApplication, qtbot: QtBot, theme: Theme, control: type[QAbstractButton]
) -> None:
    """The outline of an unchecked box reaches 3:1, and checking it changes the picture."""
    apply_palette(qapp, theme)
    widget = control("text")
    qtbot.addWidget(widget)
    widget.show()
    empty = widget.grab().toImage()
    window = qapp.palette().color(QPalette.ColorRole.Window)
    box = [empty.pixelColor(x, empty.height() // 2) for x in range(13)]
    assert max(_contrast(color, window) for color in box) >= _GRAPHIC_CONTRAST
    widget.setChecked(True)
    assert widget.grab().toImage() != empty


@pytest.mark.parametrize("name", _DIALOGS)
def test_tab_order_reaches_all_controls_in_dialogs(
    desktop: _Desktop, qtbot: QtBot, name: str
) -> None:
    """Dialogs start on a useful control, let Tab reach the rest, and give the focus back."""
    tree = desktop.scan()
    origin = desktop.tree_page().table
    assert origin is not None
    origin.setFocus()
    dialog = desktop.dialog(name, tree)
    initial = dialog.focusWidget()
    assert initial is not None and _name(initial)
    if isinstance(dialog, MoveDialog):
        assert initial is dialog.browse_button
    if isinstance(dialog, DeleteDialog):
        assert initial is dialog.permanent_radio
    for _page in _pages(dialog):
        missed = _tab_stops(dialog) - set(_press_tab(qtbot, dialog))
        assert not [_describe(widget) for widget in missed]
    dialog.reject()
    desktop.idle()
    desktop.window.activateWindow()
    qtbot.waitUntil(lambda: QApplication.focusWidget() is origin, timeout=_TIMEOUT)


def test_tab_reaches_every_control_in_the_main_window(desktop: _Desktop, qtbot: QtBot) -> None:
    """Result tables with rows release Tab, and the toolbar belongs to the Tab order."""
    desktop.scan()
    for key in _show_every_tab(desktop):
        for table in desktop.window.tabs.currentWidget().findChildren(QTableView):
            if table.isVisible() and table.model().rowCount():
                table.setCurrentIndex(table.model().index(0, 0))
        missed = _tab_stops(desktop.window) - set(_press_tab(qtbot, desktop.window))
        assert not [f"{key}: {_describe(widget)}" for widget in missed]
    toolbar = desktop.window.findChild(QToolBar, "scan.controls")
    assert toolbar is not None
    assert all(
        button.focusPolicy() is Qt.FocusPolicy.TabFocus
        for button in toolbar.findChildren(QToolButton)
        if not button.objectName().startswith("qt_")
    )


def _without_focus_change(qtbot: QtBot, root: QWidget) -> list[str]:
    """Walk through a window with Tab and list the controls that look the same without focus."""
    stops = _tab_stops(root)
    window = root.window()
    window.activateWindow()
    qtbot.waitUntil(lambda: QApplication.activeWindow() is window, timeout=_TIMEOUT)
    # Qt marks the focus on most controls only once the keyboard has moved it.
    qtbot.keyClick(window.focusWidget(), Qt.Key.Key_Tab)
    same = []
    for _step in range(len(stops) + 1):
        focus = window.focusWidget()
        assert focus is not None
        if focus in stops:
            focused = focus.grab().toImage()
            qtbot.keyClick(focus, Qt.Key.Key_Tab)
            if focus.grab().toImage() == focused:
                same.append(_describe(focus))
        else:
            qtbot.keyClick(focus, Qt.Key.Key_Tab)
    return same


def test_controls_show_the_keyboard_focus(desktop: _Desktop, qtbot: QtBot) -> None:
    """Every kind of control, including empty lists and painted charts, marks the focus."""
    tree = desktop.scan()
    window = desktop.window
    for key in _show_every_tab(desktop):
        if key == "treemap":
            page = window._pages[key]
            assert isinstance(page, TreemapTab)
            qtbot.waitUntil(lambda page=page: not page.widget.image.isNull(), timeout=_TIMEOUT)
        assert not _without_focus_change(qtbot, window), key
    for name in _DIALOGS:
        dialog = desktop.dialog(name, tree)
        for _page in _pages(dialog):
            assert not _without_focus_change(qtbot, dialog), name
        dialog.reject()
        desktop.idle()


def test_scan_dialog_scrolls_only_on_small_screens(desktop: _Desktop) -> None:
    """The preferred size shows every option without a scroll bar."""
    dialog = ScanDialog(Settings(), desktop.window.runner, volume_provider=lambda: [])
    desktop.qtbot.addWidget(dialog)
    dialog.resize(650, 700)
    dialog.show()
    desktop.idle()
    scroll = next(area for area in dialog.findChildren(QScrollArea) if type(area) is QScrollArea)
    assert scroll.verticalScrollBar().maximum() == 0
    dialog.resize(650, 420)
    QApplication.processEvents()
    assert scroll.verticalScrollBar().maximum() > 0


def test_treemap_keyboard_selects_and_zooms(desktop: _Desktop, qtbot: QtBot) -> None:
    """Arrow keys select listed items, Enter opens a folder and Backspace leaves it."""
    tree = desktop.scan()
    desktop.window.show_tab("treemap")
    desktop.idle()
    page = desktop.window._pages["treemap"]
    assert isinstance(page, TreemapTab)
    widget = page.widget
    qtbot.waitUntil(lambda: bool(widget.accessibility.entries), timeout=_TIMEOUT)
    widget.setFocus()
    entries = widget.accessibility.entries
    selected: list[int] = []
    widget.nodeSelected.connect(selected.append)
    qtbot.keyClick(widget, Qt.Key.Key_Home)
    qtbot.keyClick(widget, Qt.Key.Key_Right)
    qtbot.keyClick(widget, Qt.Key.Key_Left)
    qtbot.keyClick(widget, Qt.Key.Key_Up)
    assert selected == [entries[index].node for index in (0, 1, 0, -1)]
    assert widget.accessibility.focus_index == len(entries) - 1

    root, folder = widget.zoom_root, desktop.node(tree, "first")
    widget.select_node(folder)
    qtbot.keyClick(widget, Qt.Key.Key_Return)
    assert widget.zoom_root == folder
    desktop.idle()
    qtbot.keyClick(widget, Qt.Key.Key_Backspace)
    assert widget.zoom_root == root


def test_chart_keyboard_selection_scrolls_into_view(qtbot: QtBot) -> None:
    """A slice below the visible part of a small chart is revealed when selected."""
    scroll = QScrollArea()
    qtbot.addWidget(scroll)
    scroll.setWidgetResizable(True)
    chart = BarChart(Settings(), scroll)
    scroll.setWidget(chart)
    chart.set_data([ChartSlice(str(index), 20 - index, None) for index in range(12)])
    scroll.resize(300, 130)
    scroll.show()
    scroll.activateWindow()
    chart.setFocus()
    qtbot.waitUntil(chart.hasFocus, timeout=_TIMEOUT)
    qtbot.keyClick(chart, Qt.Key.Key_End)
    assert scroll.verticalScrollBar().value() > 0
    qtbot.keyClick(chart, Qt.Key.Key_Home)
    assert scroll.verticalScrollBar().value() <= chart._label_rect(0).top()


def _answer_delete_dialog(qtbot: QtBot, seen: list[DeleteDialog]) -> None:
    """Turn on Dry run and confirm, using only keys."""
    dialog = QApplication.activeModalWidget()
    assert isinstance(dialog, DeleteDialog)
    seen.append(dialog)
    for target, key in (
        (dialog.dry_run_checkbox, Qt.Key.Key_Space),
        (dialog.confirm_button, Qt.Key.Key_Space),
    ):
        for _step in range(20):
            focus = dialog.focusWidget()
            if focus is target:
                break
            qtbot.keyClick(focus, Qt.Key.Key_Tab)
        qtbot.keyClick(target, key)


def test_keyboard_only_scan_find_delete_dry_run(desktop: _Desktop, qtbot: QtBot) -> None:
    """Scan a folder, search the result and preview a deletion without a pointer."""
    window = desktop.window
    qtbot.keyClick(window, Qt.Key.Key_N, Qt.KeyboardModifier.ControlModifier)
    dialog = window._scan_dialog
    assert dialog is not None
    for _step in range(20):
        if dialog.focusWidget() is dialog.path:
            break
        qtbot.keyClick(dialog.focusWidget(), Qt.Key.Key_Tab)
    qtbot.keyClicks(dialog.path, str(desktop.data))
    qtbot.keyClick(dialog.path, Qt.Key.Key_Tab)
    qtbot.keyClick(dialog.focusWidget(), Qt.Key.Key_Space)
    qtbot.waitUntil(dialog.start.isEnabled, timeout=_TIMEOUT)
    qtbot.keyClick(dialog.path, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: window._completed_tree is not None, timeout=_TIMEOUT)
    desktop.idle()
    tree = window._completed_tree
    assert tree is not None

    desktop.activate()
    window.show_find(tree, tree.roots()[0], "")
    desktop.idle()
    find = window._pages["find"]
    assert isinstance(find, FindTab)
    qtbot.keyClicks(QApplication.focusWidget(), "name:file2.txt")
    qtbot.waitUntil(lambda: find.model.rowCount() == 2, timeout=_TIMEOUT)  # noqa: PLR2004
    for _step in range(5):
        if find.table.hasFocus():
            break
        qtbot.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
    qtbot.keyClick(find.table, Qt.Key.Key_Down)
    assert find.table.selectionModel().selectedRows()

    seen: list[DeleteDialog] = []
    QTimer.singleShot(0, lambda: _answer_delete_dialog(qtbot, seen))
    qtbot.keyClick(find.table, Qt.Key.Key_Delete)
    assert len(seen) == 1
    qtbot.waitUntil(
        lambda: window.findChild(QMessageBox, "file-action.report") is not None, timeout=_TIMEOUT
    )
    report = window.findChild(QMessageBox, "file-action.report")
    assert report is not None
    qtbot.keyClick(report, Qt.Key.Key_Return)
    desktop.idle()
    assert sorted(path.name for path in desktop.data.rglob("*.txt")) == sorted(
        [f"file{index}.txt" for index in range(3)] * 2
    )
    window.activateWindow()
    qtbot.waitUntil(find.table.hasFocus, timeout=_TIMEOUT)


def test_file_shortcuts_use_only_the_focused_selection(
    desktop: _Desktop, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Delete never falls back to the current row, and other widgets keep their own keys."""
    tree = desktop.scan()
    window, page = desktop.window, desktop.tree_page()
    table = page.table
    assert table is not None
    requested: list[tuple[str, tuple[int, ...]]] = []
    monkeypatch.setattr(
        window,
        "_perform_row_action",
        lambda command, _tree, nodes, *, duplicates: requested.append((command.value, nodes)),
    )
    page.select_node(desktop.node(tree, "first"))
    table.setFocus()
    qtbot.keyClick(table, Qt.Key.Key_Delete)
    qtbot.keyClick(table, Qt.Key.Key_Delete, Qt.KeyboardModifier.ShiftModifier)
    qtbot.keyClick(table, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    node = desktop.node(tree, "first")
    assert requested == [("delete", (node,)), ("permanent", (node,)), ("copy_path", (node,))]

    requested.clear()
    table.clearSelection()
    assert table.currentIndex().isValid()
    qtbot.keyClick(table, Qt.Key.Key_Delete)
    assert requested == [("delete", ())]

    requested.clear()
    window.query_edit.setText("abc")
    window.query_edit.setFocus()
    window.query_edit.setCursorPosition(0)
    qtbot.keyClick(window.query_edit, Qt.Key.Key_Delete)
    assert window.query_edit.text() == "bc" and not requested

    issue = ScanIssue(str(desktop.data), api.IssueKind.ACCESS_DENIED, "denied")
    window._add_issues([issue])
    window.show_tab("issues")
    issues = window._pages["issues"]
    assert isinstance(issues, IssuesTab)
    issues.table.setFocus()
    issues.table.setCurrentIndex(issues.model.index(0, 0))
    qtbot.keyClick(issues.table, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    assert QApplication.clipboard().text() == "Access denied" and not requested


def test_tree_keeps_the_focus_when_its_rows_are_replaced(desktop: _Desktop, qtbot: QtBot) -> None:
    """Deleting a file rebuilds the table without sending the keyboard elsewhere."""
    tree = desktop.scan()
    page = desktop.tree_page()
    page.select_node(desktop.node(tree, "first", "file0.txt"))
    desktop.idle()
    old = page.table
    assert old is not None
    old.setFocus()
    plan_file = desktop.data / "first" / "file0.txt"

    def confirm() -> None:
        dialog = QApplication.activeModalWidget()
        assert isinstance(dialog, DeleteDialog)
        assert dialog.plan is not None and dialog.plan.mode is actions.DeleteMode.PERMANENT
        dialog.understand.setChecked(True)
        dialog.accept()

    QTimer.singleShot(0, confirm)
    qtbot.keyClick(old, Qt.Key.Key_Delete, Qt.KeyboardModifier.ShiftModifier)
    qtbot.waitUntil(
        lambda: desktop.window.findChild(QMessageBox, "file-action.report") is not None,
        timeout=_TIMEOUT,
    )
    report = desktop.window.findChild(QMessageBox, "file-action.report")
    assert report is not None
    report.close()
    desktop.idle()
    assert not plan_file.exists()
    desktop.window.activateWindow()
    qtbot.waitUntil(
        lambda: page.table is not None and page.table.hasFocus(),
        timeout=_TIMEOUT,
    )


def test_query_errors_are_described(desktop: _Desktop, qtbot: QtBot) -> None:
    """A screen reader can read the problem that the red underline marks."""
    edit = desktop.window.query_edit
    edit.setText("size:>")
    qtbot.waitUntil(lambda: edit.error_span is not None, timeout=_TIMEOUT)
    assert edit.accessibleDescription() == edit.toolTip()
    edit.setText("")
    assert not edit.accessibleDescription()


def test_interface_does_not_animate(desktop: _Desktop) -> None:
    """Only progress indicators move, so there is nothing to reduce."""
    assert not desktop.window.isAnimated()


def test_ui_scale_200_no_clipping(tmp_path: Path) -> None:
    """Repeat the dialog geometry checks on a 1920 by 1080 screen at 200% scale."""
    screen = {
        "name": "main",
        "x": 0,
        "y": 0,
        "width": 1920,
        "height": 1080,
        "logicalDpi": 96,
        "logicalBaseDpi": 96,
        "dpr": 1,
    }
    (tmp_path / "screens.json").write_text(json.dumps({"screens": [screen]}), encoding="utf-8")
    test = f"{Path(__file__).resolve()}::test_scaled_dialogs_fit"
    result = subprocess.run(  # noqa: S603 -- rerun this file with the current interpreter.
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", test],
        cwd=tmp_path,
        env=os.environ
        | {
            "QT_QPA_PLATFORM": "offscreen:configfile=screens.json",
            "QT_SCALE_FACTOR": "2",
            "DAFREE_SCALE_CHECK": "1",
        },
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "1 passed" in result.stdout


@pytest.mark.skipif(
    os.environ.get("DAFREE_SCALE_CHECK") != "1", reason="run by test_ui_scale_200_no_clipping"
)
def test_scaled_dialogs_fit(desktop: _Desktop) -> None:
    """Dialogs fit the scaled screen and give each control at least its minimum size."""
    screen = desktop.window.screen()
    assert screen.devicePixelRatio() == 2.0  # noqa: PLR2004
    available = screen.availableGeometry()
    assert (available.width(), available.height()) == (960, 540)
    tree = desktop.scan()
    problems: list[str] = []
    for name in _DIALOGS:
        dialog = desktop.dialog(name, tree)
        if dialog.width() > available.width() or dialog.height() > available.height():
            problems.append(f"{name}: {dialog.size().toTuple()} does not fit the screen")
        for _page in _pages(dialog):
            for widget in _controls(dialog):
                minimum = widget.minimumSizeHint()
                if widget.width() < minimum.width() or widget.height() < minimum.height():
                    problems.append(f"{name}: {_describe(widget)} is clipped")
            for button in dialog.findChildren(QPushButton):
                corner = button.mapTo(dialog, button.rect().bottomRight())
                scrolled = any(
                    area.isAncestorOf(button) for area in dialog.findChildren(QScrollArea)
                )
                if button.isVisible() and not scrolled and not dialog.rect().contains(corner):
                    problems.append(f"{name}: {_describe(button)} is outside the dialog")
        dialog.reject()
        desktop.idle()
    assert not problems
