"""The shared look of views and dialogs: tables, empty states, details, filter and warnings."""

# ruff: noqa: PLR2004 -- fixture counts and pixel limits are the assertions here.

import os
from collections.abc import Callable, Iterator
from importlib.util import find_spec
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

if find_spec("PySide6") is None:
    if os.environ.get("DAFREE_REQUIRE_GUI") == "1":
        pytest.fail("PySide6 is required when DAFREE_REQUIRE_GUI=1", pytrace=False)
    pytest.skip("PySide6 is not installed", allow_module_level=True)

from PySide6.QtCore import QCoreApplication, QEvent, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QComboBox, QTableView, QWidget

from dafree import api
from dafree.api.testing import MockEntry, MockSpec, make_mock_backend
from dafree.gui import _editable_size
from dafree.gui.dialogs.delete_dialog import DeleteDialog
from dafree.gui.dialogs.scan_dialog import ScanDialog
from dafree.gui.main_window import MainWindow
from dafree.gui.models.diff_model import DiffModel
from dafree.gui.theme.palette import DARK, LIGHT, Theme, ThemeColours, apply_palette
from dafree.gui.views.find_tab import FindTab
from dafree.gui.views.tree_tab import TreeTab
from dafree.gui.views.treemap_tab import TreemapTab
from dafree.gui.widgets.treemap import _is_light
from dafree.settings import Settings

pytestmark = pytest.mark.gui
type WindowFactory = Callable[..., MainWindow]
_TABLES = ("tree", "top", "types", "find", "empty", "compare", "issues")


def _tree(root: Path) -> api.Tree:
    entries = [MockEntry(root, api.EntryKind.DIR), MockEntry(root / "folder", api.EntryKind.DIR)]
    entries += [MockEntry(root / "folder" / f"file{i}.mp4", size=(9 - i) << 20) for i in range(4)]
    return api.scan(
        api.ScanRequest([root], threads=1), backend=make_mock_backend(MockSpec(entries))
    ).tree


@pytest.fixture
def make_window(qtbot: QtBot) -> Iterator[WindowFactory]:
    """Create windows that finish their workers and are deleted with the test."""

    def create(**kwargs) -> MainWindow:
        window = MainWindow(volume_provider=lambda: [], **kwargs)

        def finish(_widget: QWidget) -> None:
            window.close()
            qtbot.waitUntil(lambda: not window.controller.running and not window.runner.busy)

        qtbot.addWidget(window, before_close_func=finish)
        window.resize(1200, 760)
        window.show()
        return window

    yield create
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def _show(qtbot: QtBot, window: MainWindow, tree: api.Tree, key: str) -> QWidget:
    window._completed_tree = tree
    window._tree_ready(tree)
    window.show_tab(key)
    qtbot.waitUntil(lambda: not window.runner.busy)
    return window._pages[key]


@pytest.mark.parametrize("key", _TABLES)
def test_tables_share_headers_and_row_height(
    qtbot: QtBot, make_window: WindowFactory, tmp_path: Path, key: str
) -> None:
    """Headings stand over their column: text at the start and numbers at the end."""
    page = _show(qtbot, make_window(), _tree(tmp_path), key)
    table = page.findChild(QTableView)
    assert table is not None
    header, model = table.horizontalHeader(), table.model()
    assert not header.highlightSections()
    assert table.verticalHeader().defaultSectionSize() == 32
    for column in range(model.columnCount()):
        title = model.headerData(column, Qt.Orientation.Horizontal)
        alignment = model.headerData(
            column, Qt.Orientation.Horizontal, Qt.ItemDataRole.TextAlignmentRole
        )
        number = title in {
            *("Size", "Allocated", "Files", "Folders", "Scope share (%)"),
            *("Old size", "New size", "Size change", "Percent change"),
        }
        assert (alignment is not None) is number, title


def test_views_start_at_the_edge_of_the_cards(
    qtbot: QtBot, make_window: WindowFactory, tmp_path: Path
) -> None:
    """Different margins made every view look shifted against the cards above it."""
    window = make_window()
    for key in ("tree", "charts", "top", "types", "age", "empty", "compare", "issues"):
        page = _show(qtbot, window, _tree(tmp_path), key)
        assert (
            page.mapTo(window, page.rect().topLeft()).x()
            == window.summary.mapTo(window, window.summary.rect().topLeft()).x()
        )
        layout = page.layout()
        assert layout is not None
        margins = layout.contentsMargins()
        assert margins.left() == margins.right() == 0, key


@pytest.mark.parametrize(("theme", "colours"), [("light", LIGHT), ("dark", DARK)])
def test_open_lists_show_every_entry_in_a_closed_frame(  # noqa: PLR0913, PLR0917 -- fixtures
    qtbot: QtBot,
    qapp: QApplication,
    make_window: WindowFactory,
    tmp_path: Path,
    theme: Theme,
    colours: ThemeColours,
) -> None:
    """The list was too short for its last entry when a click had focused the field."""
    apply_palette(qapp, theme)
    window, tree, checked = make_window(), _tree(tmp_path), 0
    for key in ("charts", "top", "age", "compare", "issues"):
        page = _show(qtbot, window, tree, key)
        for field in [window.units, *page.findChildren(QComboBox)]:
            window.activateWindow()
            field.setFocus()
            qtbot.waitUntil(field.hasFocus)
            field.showPopup()
            entries, popup = field.view(), field.view().window()
            qtbot.waitUntil(popup.isVisible)
            last = entries.visualRect(field.model().index(field.count() - 1, field.modelColumn()))
            assert entries.verticalScrollBar().maximum() == 0, field.accessibleName()
            assert last.bottom() <= entries.viewport().rect().bottom(), field.accessibleName()
            image = popup.grab().toImage()
            right, bottom = image.width() - 1, image.height() - 1
            for y in range(bottom + 1):
                assert image.pixelColor(0, y) == image.pixelColor(right, y) == QColor(colours.line)
            for x in range(right + 1):
                assert image.pixelColor(x, 0) == image.pixelColor(x, bottom) == QColor(colours.line)
            field.hidePopup()
            checked += 1
    assert checked == 11


def test_empty_tree_explains_the_next_step(
    qtbot: QtBot, make_window: WindowFactory, tmp_path: Path
) -> None:
    """The first window offers a scan, and a running scan says that results will follow."""
    window = make_window()
    page = window._pages["tree"]
    assert isinstance(page, TreeTab)
    assert page.empty.isVisible() and not page.splitter.isVisible()
    with qtbot.waitSignal(window.scanRequested):
        page.empty.button.click()
    window.controller.started.emit(api.ScanRequest([tmp_path]))
    assert page.empty.title.text() == "Scanning…" and page.empty.button.isHidden()
    _show(qtbot, window, _tree(tmp_path), "tree")
    assert page.empty.isHidden() and page.splitter.isVisible()
    window.controller.started.emit(api.ScanRequest([tmp_path]))
    window._failed("no access")
    assert not page.empty.button.isHidden()


def test_details_describe_folders_and_files(
    qtbot: QtBot, make_window: WindowFactory, tmp_path: Path
) -> None:
    """Counts belong to folders only, and the card counts folders in the same way."""
    window, tree = make_window(), _tree(tmp_path)
    page = _show(qtbot, window, tree, "tree")
    assert isinstance(page, TreeTab)
    file = tree.find_path(tmp_path / "folder" / "file0.mp4")
    assert file is not None
    captions = [caption for caption, _value in page.details._facts]
    assert captions == ["Size", "Allocated", "Parent share", "Files", "Folders", "Modified"]
    page.select_node(file)
    qtbot.waitUntil(lambda: page.details.text().startswith("file0.mp4"))
    assert "Files" not in page.details.text()
    assert "Size: 9.0 MB" in page.details.text()


def test_filter_is_offered_only_where_it_works(
    qtbot: QtBot, make_window: WindowFactory, tmp_path: Path
) -> None:
    """Typing in the bar had no effect in ten of the eleven views."""
    window, tree = make_window(), _tree(tmp_path)
    assert window.query_edit.isEnabled()
    _show(qtbot, window, tree, "charts")
    assert not window.query_edit.isEnabled()
    assert "Tree view" in window.query_edit.toolTip()
    window._focus_query()
    assert window.tabs.currentWidget() is window._pages["tree"]
    assert window.query_edit.isEnabled() and window.query_edit.hasFocus()
    page = _show(qtbot, window, tree, "find")
    assert isinstance(page, FindTab)
    window._focus_query()
    assert page.query.hasFocus()


def test_leaving_a_view_moves_the_focus_to_the_sidebar(
    qtbot: QtBot, make_window: WindowFactory, tmp_path: Path
) -> None:
    """Qt passed it to the issue count in the status bar."""
    window = make_window()
    page = _show(qtbot, window, _tree(tmp_path), "tree")
    assert isinstance(page, TreeTab) and page.table is not None
    with qtbot.waitActive(window):
        window.activateWindow()
    page.table.setFocus()
    window.show_tab("charts")
    assert window.views.hasFocus()


def test_treemap_names_its_largest_files(
    qtbot: QtBot, make_window: WindowFactory, tmp_path: Path
) -> None:
    """Without names, nothing could be recognised before pointing at it."""
    page = _show(qtbot, make_window(), _tree(tmp_path), "treemap")
    assert isinstance(page, TreemapTab)
    qtbot.waitUntil(lambda: bool(page.widget._labels))
    assert {label.name for label in page.widget._labels} >= {"file0.mp4", "file1.mp4"}
    named = page.widget.grab().toImage()
    page.widget._labels = ()
    assert page.widget.grab().toImage() != named


@pytest.mark.parametrize(
    "colour,light", [("#0072b2", False), ("#e69f00", True), ("#009e73", True), ("#cc79a7", True)]
)
def test_treemap_names_use_the_better_contrast(colour: str, light: bool) -> None:
    """Black on blue or white on yellow could not be read."""
    assert _is_light(QColor(colour)) is light


@pytest.mark.parametrize("theme,colours", [("dark", DARK), ("light", LIGHT)])
def test_permanent_deletion_looks_dangerous(
    qtbot: QtBot, qapp: QApplication, tmp_path: Path, theme: Theme, colours: ThemeColours
) -> None:
    """Only deletion that cannot be undone uses the warning colour, once it is confirmed."""
    (tmp_path / "file.bin").write_bytes(b"content")
    tree = api.scan(api.ScanRequest([tmp_path])).tree
    node = tree.find_path(tmp_path / "file.bin")
    assert node is not None
    apply_palette(qapp, theme)
    dialog = DeleteDialog(tree, [node])
    qtbot.addWidget(dialog)
    dialog.show()

    def colour() -> str:
        return dialog.confirm_button.grab().toImage().pixelColor(12, 6).name()

    assert dialog.heading.text() == "Delete 1 item, 7 B?"
    assert colour() == colours.button
    dialog.permanent_radio.setChecked(True)
    dialog.understand.setChecked(True)
    assert colour() == colours.danger
    dialog.trash_radio.setChecked(True)
    assert colour() == colours.button


def test_new_scan_says_what_is_missing(qtbot: QtBot, tmp_path: Path) -> None:
    """A disabled Start button needs a reason next to the empty list."""
    window = MainWindow(volume_provider=lambda: [])
    qtbot.addWidget(window)
    dialog = ScanDialog(Settings(), window.runner, volume_provider=lambda: [], targets=[])
    qtbot.addWidget(dialog)
    dialog.show()
    assert dialog.hint.isVisible() and not dialog.start.isEnabled()
    dialog.add_target(str(tmp_path))
    qtbot.waitUntil(dialog.start.isEnabled)
    assert not dialog.hint.isVisible()


def test_growth_is_the_colour_that_warns(qtbot: QtBot, qapp: QApplication, tmp_path: Path) -> None:
    """In a disk space tool, more used space is the bad news."""
    apply_palette(qapp, "light")
    trees = []
    for size in (10, 90):
        entries = [MockEntry(tmp_path, api.EntryKind.DIR), MockEntry(tmp_path / "a", size=size)]
        backend = make_mock_backend(MockSpec(entries))
        trees.append(api.scan(api.ScanRequest([tmp_path], threads=1), backend=backend).tree)
    model = DiffModel(Settings())
    model.set_view(api.compare_trees(trees[0], trees[1]).view())
    colour = model.data(model.index(0, 3), Qt.ItemDataRole.ForegroundRole)
    assert isinstance(colour, QColor) and colour.red() > colour.green()


@pytest.mark.parametrize(
    "size,text", [(1 << 20, "1 MB"), (3 << 30, "3 GB"), (1536, "1536"), (0, "0")]
)
def test_sizes_in_fields_are_short_and_exact(size: int, text: str) -> None:
    """A field must read back as the saved value."""
    style = api.UnitStyle()
    assert _editable_size(size, style) == text
    assert api.parse_size(text, style) == size
