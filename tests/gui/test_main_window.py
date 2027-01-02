"""Main-window status, lazy views, native results, metadata workers and shutdown."""

# ruff: noqa: PLR2004 -- fixture counts, geometry, and diagnostic retention are contract assertions.

import os
import threading
from collections.abc import Callable, Iterator
from dataclasses import replace
from importlib.util import find_spec
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

if find_spec("PySide6") is None:
    if os.environ.get("DAFREE_REQUIRE_GUI") == "1":
        pytest.fail("PySide6 is required when DAFREE_REQUIRE_GUI=1", pytrace=False)
    pytest.skip("PySide6 is not installed", allow_module_level=True)

from PySide6.QtCore import QCoreApplication, QEvent, QLocale, Qt, QTimer
from PySide6.QtWidgets import QFileDialog, QLabel, QMenu, QProgressBar, QWidget

from dafree import api
from dafree.api.testing import MockEntry, MockSpec, TreeBuilder, make_mock_backend
from dafree.api.types import ScanIssue
from dafree.gui import main_window as module
from dafree.gui.main_window import MainWindow
from dafree.gui.views import tree_tab as tree_module
from dafree.gui.views.compare_tab import CompareTab
from dafree.gui.views.issues_tab import IssuesTab
from dafree.gui.views.tree_tab import TreeTab
from dafree.i18n import current_locale, setup
from dafree.paths import AppPaths
from dafree.settings import Settings, WindowState, load_settings

pytestmark = pytest.mark.gui
type WindowFactory = Callable[..., MainWindow]


@pytest.fixture
def make_window(qtbot: QtBot) -> Iterator[WindowFactory]:
    """Let queued native results finish before Qt schedules its owner for deletion."""
    previous = QLocale()
    previous_language = current_locale()
    QLocale.setDefault(QLocale("en_US"))
    setup("en_US")

    def create(**kwargs) -> MainWindow:
        kwargs.setdefault("volume_provider", lambda: [])
        window = MainWindow(**kwargs)

        def finish(widget) -> None:
            window.close()
            qtbot.waitUntil(
                lambda: not window.controller.running and not window.runner.busy, timeout=10_000
            )

        qtbot.addWidget(window, before_close_func=finish)
        window.show()
        return window

    yield create
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    QLocale.setDefault(previous)
    setup(previous_language)


def progress(root: Path, issues: int = 3) -> api.ScanProgress:
    """A copied progress DTO carries no filesystem traversal or Python backend."""
    return api.ScanProgress(
        7,
        2,
        12345,
        16384,
        issues,
        str(root),
        1250,
        api.ScanState.RUNNING,
        None,
        api.ScanModeUsed.WALK,
    )


def test_status_bar_updates_from_progress(make_window: WindowFactory, tmp_path: Path) -> None:
    """Mode, elapsed and issue counts follow the controller, and so do the total cards."""
    window = make_window()
    window.controller.progressChanged.emit(progress(tmp_path))
    assert window.mode_label.text() == "Standard scan"
    assert window.summary.files.text() == "7" and window.summary.dirs.text() == "2"
    assert window.summary.total.text() == api.format_size(12345)
    assert window.summary.total.accessibleName() == "Total size: " + api.format_size(12345)
    assert window.elapsed_label.text() == "00:00:01"
    assert window.issues_button.text() == "Issues: 3"
    window.controller.noticeReceived.emit(
        api.Notice(api.NoticeKind.FAST_MODE_UNAVAILABLE, "Walk fallback")
    )
    assert window.mode_label.isVisible() and window.elapsed_label.isVisible()
    assert window.notice_label.text() == "Walk fallback"


def test_issue_count_click_opens_issues_tab(make_window: WindowFactory, tmp_path: Path) -> None:
    """Issue content stays unconstructed until its status button is activated."""
    window = make_window()
    assert set(window._pages) == {"tree"}
    assert window.tabs.count() == 11
    window.controller.progressChanged.emit(progress(tmp_path))
    issue = ScanIssue(str(tmp_path / "denied"), api.IssueKind.ACCESS_DENIED, "Denied")
    window.controller.issuesAdded.emit([issue])
    window.issues_button.click()
    assert window._tab_keys[window.tabs.currentIndex()] == "issues"
    page = window._pages["issues"]
    assert isinstance(page, IssuesTab)
    assert page.model.rowCount() == 1
    assert page.model.index(0, 0).data() == "Access denied"
    assert page.model.index(0, 1).data() == issue.path
    assert page.summary.text() == "Showing 1 of 3 issues"
    assert set(window._pages) == {"tree", "issues"}


def test_volume_list_populated(
    qtbot: QtBot,
    make_window: WindowFactory,
    tmp_path: Path,
) -> None:
    """Real capacity widgets retain native targets and mark network mounts with an icon."""
    volumes = [
        api.VolumeInfo(str(tmp_path), label="Local", total=1000, free=250),
        api.VolumeInfo(str(tmp_path / "network"), total=2000, free=1000, is_network=True),
        api.VolumeInfo(str(tmp_path / "pseudo"), total=0),
    ]
    window = make_window(volume_provider=lambda: volumes)
    qtbot.waitUntil(lambda: not window.volumes.loading)
    assert window.volumes.list.count() == 2
    bars = window.volumes.findChildren(QProgressBar)
    assert [bar.value() for bar in bars] == [750, 500]
    window.volumes.list.show()
    for row in range(2):
        # A row that is too low cuts off the lower part of the drive names.
        content = window.volumes.list.itemWidget(window.volumes.list.item(row))
        assert content.height() >= content.sizeHint().height()
    assert bars[0].accessibleName().startswith(str(tmp_path))
    assert "free of" in bars[0].accessibleName()
    assert "free of" in window.volumes.list.item(0).toolTip()
    assert window.volumes.list.item(1).data(Qt.ItemDataRole.UserRole) is volumes[1]
    with qtbot.waitSignal(window.scanRequested) as requested:
        window.volumes.list.itemActivated.emit(window.volumes.list.item(1))
    assert requested.args == [[volumes[1].mount]]


def test_open_snapshot_disables_delete(
    qtbot: QtBot, make_window: WindowFactory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Opening a saved scan creates an independent tree with guarded row actions."""
    live = TreeBuilder.flat(tmp_path / "live", 3)
    historical = TreeBuilder.flat(tmp_path / "historical", 2)
    saved = tmp_path / "prior.dafsnap"
    api.save_snapshot(historical, saved)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_args: (str(saved), ""))
    window = make_window()
    window._tree_ready(live)
    window.open_snapshot_action.trigger()
    qtbot.waitUntil(lambda: window._snapshot_view is not None)
    page = window._snapshot_view
    assert page is not None
    qtbot.waitUntil(lambda: page.table is not None)
    assert window._latest_tree is live
    assert window.tabs.tabText(window.tabs.currentIndex()) == "Snapshot: prior.dafsnap"
    assert page.tree is not None and page.tree.is_snapshot
    assert page.tree.path(1) == historical.path(1)
    assert window.snapshot_list.count() == 1
    explanation = "Snapshot — rescan to act on files"
    assert explanation in {
        label.text() for label in window.tabs.currentWidget().findChildren(QLabel)
    }
    assert not window.refresh_selection.isEnabled()
    assert window.refresh_selection.toolTip() == explanation
    assert not window.save_snapshot_action.isEnabled()
    qtbot.keyClick(page.table, Qt.Key.Key_Menu)
    menu = window.findChild(QMenu, "tree.context-menu")
    assert menu is not None
    properties, delete = menu.actions()
    assert properties.isEnabled()
    assert delete.objectName() == "snapshot.delete"
    assert not delete.isEnabled()
    assert delete.toolTip() == explanation
    menu.close()
    window.show_tab("tree")
    assert window.tabs.currentWidget() is window._pages["tree"]
    assert window._latest_tree is live


def test_save_snapshot_publishes_to_managed_list(
    qtbot: QtBot, make_window: WindowFactory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = AppPaths(tmp_path / "config", tmp_path, tmp_path / "logs", tmp_path / "saved", False)
    window = make_window(paths=paths)
    assert not window.save_snapshot_action.isEnabled()
    source = tmp_path / "file.txt"
    source.write_bytes(b"save this scan")
    window.controller.finished.emit(api.scan(api.ScanRequest([source])))
    assert window.save_snapshot_action.isEnabled()

    def destination(_window, _title, directory, _file_filter, **_options):
        assert Path(directory) == paths.snapshots
        assert paths.snapshots.is_dir()
        return str(paths.snapshots / "completed"), ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", destination)
    window.save_snapshot_action.trigger()
    qtbot.waitUntil(lambda: window.snapshot_list.count() == 1)
    item = window.snapshot_list.item(0)
    assert item.text() == "completed.dafsnap"
    assert api.load_snapshot(paths.snapshots / item.text()).is_snapshot
    window.snapshot_list.itemActivated.emit(item)
    qtbot.waitUntil(lambda: window.tabs.currentWidget().objectName() == "tab.snapshot")


def test_cancelled_scan_remains_visible_without_enabling_snapshot_save(
    make_window: WindowFactory, tmp_path: Path
) -> None:
    window = make_window()
    source = tmp_path / "file.txt"
    source.write_bytes(b"partial scan result")
    result = api.scan(api.ScanRequest([source]))
    partial = replace(result, summary=replace(result.summary, cancelled=True))

    window.controller.finished.emit(partial)

    assert window._latest_tree is partial.tree
    assert not window.save_snapshot_action.isEnabled()


def test_snapshot_list_discovers_files_and_handles_failed_open(
    qtbot: QtBot, make_window: WindowFactory, tmp_path: Path
) -> None:
    paths = AppPaths(tmp_path / "config", tmp_path, tmp_path / "logs", tmp_path / "saved", False)
    paths.snapshots.mkdir()
    invalid = paths.snapshots / "invalid.DAFSNAP"
    invalid.write_bytes(b"unrelated")
    (paths.snapshots / "folder.dafsnap").mkdir()
    (paths.snapshots / "notes.txt").write_text("unrelated", encoding="utf-8")
    window = make_window(paths=paths)
    live = TreeBuilder.flat(tmp_path / "live", 3)
    window._tree_ready(live)
    qtbot.waitUntil(lambda: not window.runner.busy)
    assert window.snapshot_list.count() == 1
    item = window.snapshot_list.item(0)
    assert item.data(Qt.ItemDataRole.UserRole) == invalid
    window.snapshot_list.itemActivated.emit(item)
    qtbot.waitUntil(window.open_snapshot_action.isEnabled)
    assert window._latest_tree is live
    assert window._snapshot_tab is None
    assert window.notice_label.text().startswith("Could not open snapshot:")


def test_volume_query_does_not_block_or_stack(
    qtbot: QtBot,
    make_window: WindowFactory,
) -> None:
    """Repeated refresh requests coalesce while metadata work runs outside Qt's thread."""
    entered, release = threading.Event(), threading.Event()
    calls: list[int] = []

    def provider() -> list[api.VolumeInfo]:
        calls.append(threading.get_ident())
        entered.set()
        assert release.wait(5)
        return []

    window = make_window(volume_provider=provider)
    try:
        qtbot.waitUntil(entered.is_set)
        heartbeat: list[bool] = []
        QTimer.singleShot(0, lambda: heartbeat.append(True))
        window.volumes.refresh()
        window.volumes.refresh()
        qtbot.waitUntil(lambda: bool(heartbeat))
        assert len(calls) == 1 and calls[0] != threading.get_ident()
        with qtbot.waitSignal(window.volumes.loaded):
            release.set()
        assert not window.volumes.loading
    finally:
        release.set()


@pytest.mark.parametrize("cause", ["scan", "return", "units"])
def test_free_space_is_read_again(
    qtbot: QtBot, make_window: WindowFactory, tmp_path: Path, cause: str
) -> None:
    """The sidebar must not keep the free space from the start of the app."""
    free = {"first": 250, "second": 250}

    def provider() -> list[api.VolumeInfo]:
        return [
            api.VolumeInfo(str(tmp_path / name), total=1000, free=value)
            for name, value in free.items()
        ]

    backend = make_mock_backend(MockSpec([MockEntry(tmp_path, api.EntryKind.DIR)]))
    window = make_window(volume_provider=provider, scan_backend=backend)
    window.show()
    window.volumes.list.show()
    qtbot.waitUntil(lambda: not window.volumes.loading and not window.volumes._timer.isActive())
    window.volumes.list.setCurrentRow(1)
    height = window.volumes.list.height()
    messages: list[bool] = []
    window.volumes.loaded.connect(lambda: messages.append(window.volumes.message.isVisible()))
    free["second"] = 600
    if cause == "scan":
        window.start_scan(api.ScanRequest([tmp_path], threads=1))
    elif cause == "units":
        window.units.setCurrentIndex(window.units.findText("Bytes"))
    else:
        other = QWidget()
        qtbot.addWidget(other)
        other.show()
        other.activateWindow()
        qtbot.waitUntil(lambda: not window.isActiveWindow())
        window.activateWindow()
    expected = "600" if cause == "units" else "600 B free"
    qtbot.waitUntil(lambda: expected in window.volumes.list.item(1).toolTip())
    bars = window.volumes.list.findChildren(QProgressBar)
    assert 400 in [bar.value() for bar in bars]
    # Neither the selection nor the layout may jump.
    assert window.volumes.list.currentRow() == 1 and window.volumes.list.item(1).isSelected()
    assert window.volumes.list.height() == height
    assert messages and not any(messages)


def test_reading_volumes_does_not_block_file_actions(
    qtbot: QtBot, make_window: WindowFactory, tmp_path: Path
) -> None:
    """A confirmed deletion was dropped when the free space was read at the same moment."""
    release = threading.Event()
    blocked = threading.Event()

    def provider() -> list[api.VolumeInfo]:
        blocked.set()
        assert release.wait(10)
        return []

    backend = make_mock_backend(MockSpec([MockEntry(tmp_path, api.EntryKind.DIR)]))
    window = make_window(volume_provider=provider, scan_backend=backend)
    try:
        window.start_scan(api.ScanRequest([tmp_path], threads=1))
        qtbot.waitUntil(lambda: window._completed_tree is not None and not window.runner.busy)
        window.volumes.refresh()
        qtbot.waitUntil(blocked.is_set)
        assert window.volumes.loading
        assert window._can_act_on(window._completed_tree)
        # Closing still waits, because the worker belongs to the window.
        closed: list[bool] = []
        window.closed.connect(lambda: closed.append(True))
        window.close()
        assert not closed
        release.set()
        qtbot.waitUntil(lambda: bool(closed))
    finally:
        release.set()


def test_unchanged_volumes_keep_their_rows(
    qtbot: QtBot, make_window: WindowFactory, tmp_path: Path
) -> None:
    window = make_window(
        volume_provider=lambda: [api.VolumeInfo(str(tmp_path), total=1000, free=250)]
    )
    qtbot.waitUntil(lambda: not window.volumes.loading)
    row = window.volumes.list.itemWidget(window.volumes.list.item(0))
    with qtbot.waitSignal(window.volumes.loaded):
        window.volumes.refresh()
    assert window.volumes.list.itemWidget(window.volumes.list.item(0)) is row


def test_recent_targets_remain_lossless(
    make_window: WindowFactory, tmp_path: Path, qtbot: QtBot
) -> None:
    """Qt displays escaped names while opaque item data and object signals keep raw paths."""
    target = str(tmp_path / "bad-\ud800")
    window = make_window(settings=Settings(recent_targets=[target]))
    assert "\\ud800" in window.recent.item(0).text()
    with qtbot.waitSignal(window.scanRequested) as requested:
        window.recent.itemActivated.emit(window.recent.item(0))
    assert requested.args == [[target]]


def test_native_result_populates_tree_and_parent_navigation(
    qtbot: QtBot,
    make_window: WindowFactory,
    tmp_path: Path,
) -> None:
    """The actual controller builds a view off-thread, then installs the Qt model and details."""
    backend = make_mock_backend(
        MockSpec(
            [
                MockEntry(tmp_path, api.EntryKind.DIR),
                MockEntry(tmp_path / "sample.bin", size=5),
            ]
        )
    )
    window = make_window(scan_backend=backend)
    with qtbot.waitSignal(window.controller.finished, timeout=5000):
        window.start_scan(api.ScanRequest([tmp_path], threads=1))
    page = window._pages["tree"]
    assert isinstance(page, TreeTab)
    qtbot.waitUntil(lambda: page.table is not None)
    assert page.table is not None
    assert page.table.tree_model.rowCount() == 2
    assert page.table.verticalHeader().defaultSectionSize() == 32
    assert not page.breadcrumb.up.isEnabled()
    qtbot.keyClick(page.table, Qt.Key.Key_Right)
    assert page.breadcrumb.up.isEnabled()
    assert page.breadcrumb.path_label.toolTip().endswith("sample.bin")
    page.breadcrumb.up.click()
    assert page.table.currentIndex().row() == 0
    assert "Size: " in page.details.text()
    assert window.recent.item(0).data(Qt.ItemDataRole.UserRole).path == str(tmp_path)


def test_close_cancels_scan_without_blocking(
    qtbot: QtBot, make_window: WindowFactory, tmp_path: Path
) -> None:
    """Closing cancels read-only work and keeps Qt alive until startup/result workers drain."""
    entries = [MockEntry(tmp_path, api.EntryKind.DIR)]
    for index in range(12):
        entries.extend(
            [
                MockEntry(tmp_path / str(index), api.EntryKind.DIR),
                MockEntry(tmp_path / str(index) / "file", size=1),
            ]
        )
    window = make_window(scan_backend=make_mock_backend(MockSpec(entries, delay_ms=80)))
    window.start_scan(api.ScanRequest([tmp_path], threads=1))
    heartbeat: list[bool] = []
    QTimer.singleShot(0, lambda: heartbeat.append(True))
    assert not window.close()
    qtbot.waitUntil(lambda: not window.isVisible(), timeout=5000)
    assert heartbeat and not window.controller.running and not window.runner.busy


def test_windows_elevated_badge_uses_known_information(
    make_window: WindowFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The presentation supports a known badge, while paused Windows APIs remain unknown."""
    monkeypatch.setattr(module, "_WINDOWS", True)
    elevated = make_window(elevation_provider=lambda: True)
    assert elevated.elevated_badge.isVisible()

    def unavailable() -> bool:
        raise api.Unsupported("Unavailable")

    unknown = make_window(elevation_provider=unavailable)
    assert unknown.elevated_badge.isHidden()


def test_issue_retention_matches_core_cap(make_window: WindowFactory, tmp_path: Path) -> None:
    """A live stream cannot allocate an unbounded Python diagnostic collection."""
    window = make_window()
    window.controller.progressChanged.emit(progress(tmp_path, issues=1005))
    issues = [ScanIssue(str(tmp_path / str(i)), api.IssueKind.IO, "I/O") for i in range(1005)]
    window.controller.issuesAdded.emit(issues)
    window.show_tab("issues")
    page = window._pages["issues"]
    assert isinstance(page, IssuesTab)
    assert len(window._issues) == page.model.rowCount() == 1000
    assert page.summary.text() == "Showing 1000 of 1005 issues"


def test_window_geometry_persists_in_test_profile(
    qtbot: QtBot,
    make_window: WindowFactory,
    tmp_path: Path,
) -> None:
    """Only the supplied application profile is written when the configured window closes."""
    paths = AppPaths(
        tmp_path / "config", tmp_path / "data", tmp_path / "logs", tmp_path / "snapshots", False
    )
    settings = Settings(window=WindowState(width=950, height=650))
    window = make_window(paths=paths, settings=settings)
    qtbot.waitUntil(lambda: not window.runner.busy)
    rectangle = window.normalGeometry()
    window.close()
    stored = load_settings(paths).window
    assert stored is not None
    assert stored.width == rectangle.width() and stored.height == rectangle.height()


def test_tree_preparation_is_async_and_coalesces_snapshots(
    qtbot: QtBot,
    make_window: WindowFactory,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Qt stays responsive and only the newest pending native tree builds."""
    native_view = api.TreeView
    trees = [TreeBuilder.flat(tmp_path / name, 2) for name in ("one", "two", "three")]
    entered, release = threading.Event(), threading.Event()
    calls: list[tuple[api.Tree, int]] = []

    def prepare(tree, options):
        calls.append((tree, threading.get_ident()))
        if len(calls) == 1:
            entered.set()
            assert release.wait(5)
        return native_view(tree, options)

    monkeypatch.setattr(tree_module.api, "TreeView", prepare)
    window = make_window()
    page = window._pages["tree"]
    assert isinstance(page, TreeTab)
    try:
        page.set_tree(trees[0])
        qtbot.waitUntil(entered.is_set)
        page.set_tree(trees[1])
        page.set_tree(trees[2])
        heartbeat: list[bool] = []
        QTimer.singleShot(0, lambda: heartbeat.append(True))
        qtbot.waitUntil(lambda: bool(heartbeat))
        with qtbot.waitSignal(page.ready):
            release.set()
        assert page.tree is trees[2]
        assert [tree for tree, ident in calls] == [trees[0], trees[2]]
        assert all(ident != threading.get_ident() for tree, ident in calls)
    finally:
        release.set()


def test_initial_unit_preferences_match_status_and_table(
    qtbot: QtBot,
    make_window: WindowFactory,
    tmp_path: Path,
) -> None:
    """Initial preferences format existing metadata without enabling deferred unit controls."""
    backend = make_mock_backend(
        MockSpec(
            [
                MockEntry(tmp_path, api.EntryKind.DIR),
                MockEntry(tmp_path / "sample", size=2048),
            ]
        )
    )
    settings = Settings(units=api.UnitMode.BYTES)
    window = make_window(settings=settings, scan_backend=backend)
    with qtbot.waitSignal(window.controller.finished):
        window.start_scan(api.ScanRequest([tmp_path], threads=1))
    page = window._pages["tree"]
    assert isinstance(page, TreeTab)
    qtbot.waitUntil(lambda: page.table is not None)
    expected = api.format_size(2048, settings.units, settings.unit_style)
    assert window.summary.total.text() == expected
    assert page.table.tree_model.index(0, 1).data() == expected


def test_compare_uses_latest_completed_scan(
    make_window: WindowFactory, qtbot: QtBot, tmp_path: Path
) -> None:
    source = tmp_path / "source"
    source.mkdir()
    file = source / "content"
    file.write_bytes(b"a")
    baseline = tmp_path / "baseline.dafsnap"
    api.save_snapshot(api.scan(api.ScanRequest([source])).tree, baseline)
    file.write_bytes(b"abc")

    window = make_window()
    window.show_tab("compare")
    page = window.tabs.currentWidget()
    assert isinstance(page, CompareTab)
    page.set_baseline(baseline)
    assert not page.use_current.isEnabled()

    window.start_scan(api.ScanRequest([source]))
    qtbot.waitUntil(page.use_current.isEnabled, timeout=10_000)
    page.use_current.setChecked(True)
    with qtbot.waitSignal(page.ready, timeout=10_000):
        qtbot.mouseClick(page.compare_button, Qt.MouseButton.LeftButton)
    root = page.model.row(0)
    assert root is not None
    assert root.status is api.DiffStatus.GROWN
    assert root.delta == 2


def test_volume_notices_say_what_the_path_means(make_window: WindowFactory) -> None:
    """A bare mount path in the status bar would not explain anything."""
    window = make_window()
    for kind, text in (
        (api.NoticeKind.ROTATIONAL_DISK, "Hard disk: /data"),
        (api.NoticeKind.NETWORK_VOLUME, "Network volume: /data"),
    ):
        window.controller.noticeReceived.emit(api.Notice(kind, "/data"))
        assert window.notice_label.text() == text


def test_tree_details_leave_most_of_the_width_to_the_table(
    make_window: WindowFactory, tmp_path: Path, qtbot: QtBot
) -> None:
    """The details keep a width that the user chose when the rows are replaced."""
    (tmp_path / "file").write_bytes(b"x")
    window = make_window()
    window.resize(1400, 800)
    window.start_scan(api.ScanRequest([tmp_path]))
    page = window._pages["tree"]
    assert isinstance(page, TreeTab)
    qtbot.waitUntil(lambda: page.table is not None and not window.runner.busy, timeout=10_000)
    table, details = page.splitter.sizes()
    assert table > 2 * details
    page.splitter.setSizes([details, table])
    chosen = page.splitter.sizes()
    old = page.table
    assert page.tree is not None
    page.set_tree(page.tree, selected_node=1)
    qtbot.waitUntil(lambda: page.table is not old and not window.runner.busy, timeout=10_000)
    assert page.splitter.sizes() == chosen
