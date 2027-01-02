"""Main desktop layout, lazy result tabs, and scan/status orchestration."""

from __future__ import annotations

import sys
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Literal, cast

from PySide6.QtCore import (
    QEvent,
    QLocale,
    QPoint,
    QSignalBlocker,
    QSize,
    Qt,
    QTimer,
    QUrl,
    Signal,
)
from PySide6.QtGui import (
    QAccessible,
    QAccessibleEvent,
    QAction,
    QCloseEvent,
    QColor,
    QDesktopServices,
    QPalette,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDockWidget,
    QFileDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from dafree import actions, api
from dafree.actions import shell
from dafree.api.types import ScanIssue
from dafree.gui import _display_text
from dafree.gui.controllers.scan_controller import ScanController
from dafree.gui.controllers.task_runner import TaskRunner
from dafree.gui.dialogs.about import AboutDialog
from dafree.gui.dialogs.action_preview import blocked_reason_label
from dafree.gui.dialogs.delete_dialog import DeleteDialog
from dafree.gui.dialogs.export_dialog import ExportDialog
from dafree.gui.dialogs.move_dialog import MoveDialog
from dafree.gui.dialogs.properties_dialog import PropertiesDialog
from dafree.gui.dialogs.scan_dialog import ScanDialog
from dafree.gui.dialogs.schedules_dialog import SchedulesDialog
from dafree.gui.dialogs.settings_dialog import SettingsDialog
from dafree.gui.dialogs.update_dialog import UpdateDialog
from dafree.gui.dialogs.whats_new import WhatsNewDialog, bundled_changelog, changes
from dafree.gui.geometry import resize_to_screen
from dafree.gui.macos import bundled_cli, install_command_line_tool
from dafree.gui.shortcuts import ShortcutRegistry, shortcut_specs
from dafree.gui.theme.icons import line_icon
from dafree.gui.theme.palette import ThemeController, colours_of
from dafree.gui.theme.title_bar import TitleBars
from dafree.gui.updates import Download, Release, Updater
from dafree.gui.views.age_tab import AgeTab
from dafree.gui.views.charts_tab import ChartsTab
from dafree.gui.views.compare_tab import CompareTab
from dafree.gui.views.dupes_tab import DuplicatesTab
from dafree.gui.views.empty_tab import EmptyTab
from dafree.gui.views.find_tab import FindTab
from dafree.gui.views.issues_tab import IssuesTab
from dafree.gui.views.top_tab import TopTab
from dafree.gui.views.tree_tab import TreeTab, TreeViewState
from dafree.gui.views.treemap_tab import TreemapTab
from dafree.gui.views.types_tab import TypesTab
from dafree.gui.widgets.context_menu import ContextMenu, NodeSelection, RowAction
from dafree.gui.widgets.progress_panel import ProgressPanel, elapsed_text
from dafree.gui.widgets.query_edit import QueryEdit
from dafree.gui.widgets.summary_cards import SummaryCards
from dafree.gui.widgets.table_style import set_density
from dafree.gui.widgets.view_list import ViewList, ViewStack, align_page, fit_to_rows
from dafree.gui.widgets.volume_list import SnapshotList, VolumeList
from dafree.i18n import _
from dafree.paths import AppPaths
from dafree.settings import Settings, WindowState, save_settings

_WINDOWS = sys.platform == "win32"
_MACOS = sys.platform == "darwin"
_GUIDE_URL = "https://github.com/Ahmed41022/disk-analyzer-free/blob/main/docs/"
_MAX_ISSUES = 1000
_MAX_RECENT = 10
_SIDEBAR_WIDTH = 256
_TOOL_ICON = 18
_SECTION_GAP = 10

type ResultTab = (
    TreeTab
    | TreemapTab
    | ChartsTab
    | TopTab
    | TypesTab
    | AgeTab
    | FindTab
    | EmptyTab
    | DuplicatesTab
    | CompareTab
    | IssuesTab
)

_ROW_ACTION_TABS = (TreeTab, TreemapTab, TopTab, FindTab, EmptyTab, DuplicatesTab)


@dataclass(frozen=True)
class _Target:
    path: str


@dataclass(frozen=True)
class _FileAction:
    tree: api.Tree
    dry_run: bool


@dataclass(frozen=True)
class _SnapshotJob:
    operation: Literal["open", "save", "prepare"]
    path: Path
    tree: api.Tree | None = None


def _mode_name(mode: api.ScanModeUsed) -> str:
    return _("Fast scan") if mode == api.ScanModeUsed.MFT else _("Standard scan")


class MainWindow(QMainWindow):
    """Own one scan and lazily create its implemented result views."""

    scanRequested = Signal(object)
    propertiesRequested = Signal(object, object)
    contextMenuRequested = Signal(object, object, object)
    closed = Signal()

    def __init__(
        self,
        *,
        paths: AppPaths | None = None,
        settings: Settings | None = None,
        scan_backend: api.Backend | None = None,
        volume_provider: Callable[[], list[api.VolumeInfo]] | None = None,
        elevation_provider: Callable[[], bool] | None = None,
    ) -> None:
        super().__init__()
        self._settings = settings if settings is not None else Settings()
        self._paths = paths
        self._volume_provider = volume_provider
        self._elevation_provider = elevation_provider
        self._scan_dialog: ScanDialog | None = None
        self._settings_dialog: SettingsDialog | None = None
        self._schedules_dialog: SchedulesDialog | None = None
        self._theme = ThemeController(
            cast(QApplication, QApplication.instance()), self._settings.theme, self
        )
        self._title_bars = TitleBars(cast(QApplication, QApplication.instance()), self)
        self._properties_dialogs: list[PropertiesDialog] = []
        self._pending_launch_arguments: list[str] = []
        self._latest_tree: api.Tree | None = None
        self._issues: list[ScanIssue] = []
        self._issue_total = 0
        self._pages: dict[str, ResultTab] = {}
        self._row_shortcuts: list[QAction] = []
        self._action_focus: QWidget | None = None
        self._closing = False
        self._file_action: _FileAction | None = None
        self._refresh_view: TreeViewState | None = None
        self.runner = TaskRunner(self)
        self.controller = ScanController(self, runner=self.runner, backend=scan_backend)
        self.setWindowTitle(_("Disk Analyzer Free"))
        rectangle = self._settings.window or WindowState()
        if self._settings.window is not None:
            self.resize(rectangle.width, rectangle.height)
            self.move(rectangle.x, rectangle.y)
        else:
            resize_to_screen(self, rectangle.width, rectangle.height)
        # Docks and toolbars would otherwise slide even when the system asks for less motion.
        self.setAnimated(False)
        self._build_snapshot_menu()
        self._build_toolbar()
        self._build_sidebar(volume_provider)
        self._build_tabs()
        self._build_progress()
        self._build_status(elevation_provider)
        self._build_shortcuts()
        self._close_timer = QTimer(self)
        self._close_timer.setInterval(50)
        self._close_timer.timeout.connect(self._try_close)
        self._connect_scan()
        self.propertiesRequested.connect(self.open_properties)
        self.contextMenuRequested.connect(self._row_menu)
        self.scanRequested.connect(self.open_scan_dialog)
        self.runner.finished.connect(self._file_action_finished)
        self.runner.failed.connect(self._file_action_failed)
        self._connect_snapshots()
        self.volumes.refresh()
        self.views.setFocus()

    def _connect_scan(self) -> None:
        self._fonts: QTimer | None = None
        self._waiting_scan: api.ScanRequest | None = None
        self.controller.started.connect(self._started)
        self.controller.progressChanged.connect(self._progress)
        self.controller.issuesAdded.connect(self._add_issues)
        self.controller.partialTreeReady.connect(self._tree_ready)
        self.controller.noticeReceived.connect(self._scan_notice)
        self.controller.finished.connect(self._finished)
        self.controller.failed.connect(self._failed)
        self.controller.refreshed.connect(self._folder_refreshed)
        self.controller.refreshFailed.connect(self._folder_refresh_failed)

    def _connect_snapshots(self) -> None:
        self.runner.finished.connect(self._snapshot_finished)
        self.runner.failed.connect(self._snapshot_failed)
        self.tabs.currentChanged.connect(self._sync_snapshot_actions)
        self.snapshot_list.refresh()
        self._sync_snapshot_actions()

    def _build_snapshot_menu(self) -> None:
        self._completed_tree: api.Tree | None = None
        self._snapshot_tab: QWidget | None = None
        self._snapshot_view: TreeTab | None = None
        self._snapshot_job: _SnapshotJob | None = None
        self._export_dialog: ExportDialog | None = None
        self._query_filter: api.FilterSpec | None = None
        file_menu, help_menu = self._main_menus()
        self.save_snapshot_action = file_menu.addAction(_("Save snapshot…"))
        self.save_snapshot_action.triggered.connect(self.save_snapshot_dialog)
        self.open_snapshot_action = file_menu.addAction(_("Open snapshot…"))
        self.open_snapshot_action.triggered.connect(self.open_snapshot_dialog)
        file_menu.addSeparator()
        self.export_action = file_menu.addAction(_("Export…"))
        self.schedules_action = file_menu.addAction(_("Scheduled scans…"))
        self.schedules_action.setEnabled(self._paths is not None)
        self.schedules_action.triggered.connect(self.open_schedules)
        self.export_action.setObjectName("file.export")
        self.export_action.triggered.connect(self.open_export_dialog)
        if bundled_cli() is not None:
            file_menu.addSeparator()
            install_cli = file_menu.addAction(_("Install command-line tool"))
            install_cli.triggered.connect(lambda: install_command_line_tool(self))
        if help_menu is file_menu:
            file_menu.addSeparator()
        self.guide_action = help_menu.addAction(_("User guide"))
        self.guide_action.triggered.connect(
            lambda: QDesktopServices.openUrl(QUrl(_GUIDE_URL + "index.md"))
        )
        self.updates_action = help_menu.addAction(_("Check for updates…"))
        self.updates_action.triggered.connect(self.open_updates)
        self.whats_new_action = help_menu.addAction(_("What's new"))
        self.whats_new_action.setVisible(bool(changes(bundled_changelog(), None)))
        self.whats_new_action.triggered.connect(lambda: self.show_changes(None))
        self.about_action = help_menu.addAction(_("About Disk Analyzer Free"))
        self.about_action.setMenuRole(QAction.MenuRole.AboutRole)
        self.about_action.triggered.connect(self.open_about)

    def _main_menus(self) -> tuple[QMenu, QMenu]:
        """Return the menus for file and help commands, which are one menu outside macOS."""
        self.main_menu = None if _MACOS else QMenu(_("Menu"), self)
        if self.main_menu is not None:
            return self.main_menu, self.main_menu
        # macOS shows the menus at the top of the screen, where its users look for them.
        # Qt lays the bar out before the window has its size. If the menus do not fit then, it
        # keeps an overflow menu without a name.
        self.menuBar().resize(self.size())
        return self.menuBar().addMenu(_("File")), self.menuBar().addMenu(_("Help"))

    def _add_menu_button(self, toolbar: QToolBar) -> QToolButton | None:
        if self.main_menu is None:
            return None
        button = QToolButton(toolbar)
        button.setObjectName("menu")
        button.setToolTip(_("Menu"))
        button.setMenu(self.main_menu)
        button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        toolbar.addWidget(button).setText(_("Menu"))
        return button

    def _build_toolbar(self) -> None:
        toolbar = QToolBar(_("Scan controls"), self)
        toolbar.setObjectName("scan.controls")
        toolbar.setMovable(False)
        toolbar.setIconSize(QSize(_TOOL_ICON, _TOOL_ICON))
        self.addToolBar(toolbar)
        self.new_scan = QAction(_("New scan"), self)
        self.new_scan.triggered.connect(lambda checked=False: self.scanRequested.emit([]))
        toolbar.addAction(self.new_scan)
        self._recent_menu = QMenu(_("Recent scans"), self)
        button = toolbar.widgetForAction(self.new_scan)
        if isinstance(button, QToolButton):
            button.setObjectName("primary")
            button.setMenu(self._recent_menu)
            button.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.pause = QAction(_("Pause"), self)
        self.pause.setCheckable(True)
        self.pause.setEnabled(False)
        self.cancel = QAction(_("Cancel"), self)
        self.cancel.setEnabled(False)
        self.refresh_selection = toolbar.addAction(_("Refresh"))
        self.refresh_selection.setEnabled(False)
        self.refresh_selection.triggered.connect(self._refresh_folder)
        self.query_edit = QueryEdit(toolbar)
        self.query_edit.setPlaceholderText(_("Filter the tree, for example size>1GB"))
        self.query_edit.filterChanged.connect(self._filter_changed)
        toolbar.addWidget(self.query_edit).setText(self.query_edit.accessibleName())
        self.units = QComboBox(toolbar)
        self.units.setAccessibleName(_("Units"))
        self.units.setToolTip(_("Units"))
        for mode, caption in zip(
            api.UnitMode,
            (
                _("Auto units"),
                _("Bytes"),
                _("Kilobytes"),
                _("Megabytes"),
                _("Gigabytes"),
                _("Terabytes"),
                _("Petabytes"),
                _("Exabytes"),
            ),
            strict=True,
        ):
            self.units.addItem(caption, mode)
        self.units.setCurrentIndex(list(api.UnitMode).index(self._settings.units))
        self.units.currentIndexChanged.connect(self._units_changed)
        toolbar.addWidget(self.units).setText(self.units.accessibleName())
        self._build_updates(toolbar)
        self.settings_action = toolbar.addAction(_("Settings"))
        self.settings_action.triggered.connect(self.open_settings)
        self.menu_button = self._add_menu_button(toolbar)
        for action in toolbar.actions():
            widget = toolbar.widgetForAction(action)
            if widget is not None and action.text():
                widget.setAccessibleName(action.text())
            if isinstance(widget, QToolButton):
                # Qt leaves toolbar buttons out of the Tab order; clicks still keep the focus.
                widget.setFocusPolicy(Qt.FocusPolicy.TabFocus)
                widget.setToolButtonStyle(
                    Qt.ToolButtonStyle.ToolButtonTextBesideIcon
                    if action is self.new_scan
                    else Qt.ToolButtonStyle.ToolButtonTextOnly
                    if action is self.update_action
                    else Qt.ToolButtonStyle.ToolButtonIconOnly
                )
                if action is self.update_action:
                    widget.setObjectName("update")
        self._sync_icons()

    def _build_updates(self, toolbar: QToolBar) -> None:
        """Prepare the button that appears when a newer version exists."""
        self._update_dialog: UpdateDialog | None = None
        self.updater = Updater(self._paths.data if self._paths is not None else None, self)
        self.updater.found.connect(self._update_found)
        self.pending_update: Download | None = None
        self.update_action = toolbar.addAction(_("Updates"))
        self.update_action.setVisible(False)
        self.update_action.triggered.connect(self.open_updates)

    def _sync_icons(self) -> None:
        """Draw the toolbar icons in the colours of the active theme."""
        palette = self.palette()
        on_accent, label = QPalette(palette), QColor(colours_of(palette).on_accent)
        for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
            on_accent.setColor(group, QPalette.ColorRole.WindowText, label)
        for action, name in (
            (self.pause, "pause"),
            (self.cancel, "cancel"),
            (self.refresh_selection, "refresh"),
            (self.settings_action, "settings"),
        ):
            checked = "resume" if action is self.pause else None
            action.setIcon(line_icon(name, palette, size=_TOOL_ICON, checked=checked))
        if self.menu_button is not None:
            self.menu_button.setIcon(line_icon("menu", palette, size=_TOOL_ICON))
        self.new_scan.setIcon(line_icon("add", on_accent, size=_TOOL_ICON))

    def changeEvent(self, event: QEvent) -> None:
        """Follow a new theme, and read the free space again when the user comes back."""
        super().changeEvent(event)
        if event.type() == QEvent.Type.ActivationChange and self.isActiveWindow():
            self.volumes.refresh_soon()
        if event.type() == QEvent.Type.PaletteChange and hasattr(self, "settings_action"):
            self._sync_icons()
            self._title_bars.refresh()

    def _sync_filter(self) -> None:
        """Offer the filter only where it changes what the view shows."""
        available = self._view_key(self.tabs.currentIndex()) in ("tree", "snapshot")
        self.query_edit.setEnabled(available)
        self.query_edit.explain(
            None if available else _("Works in the Tree view. Use Find to search everywhere.")
        )

    def _focus_query(self) -> None:
        """Move to the search field of the open view, or to the tree when it has none."""
        page = self._pages.get("find")
        if isinstance(page, FindTab) and self.tabs.currentWidget() is page:
            page.query.setFocus()
            return
        if not self.query_edit.isEnabled():
            self.show_tab("tree")
        self.query_edit.setFocus()

    def _filter_changed(self, spec: api.FilterSpec | None) -> None:
        self._query_filter = spec
        page = self._pages.get("tree")
        if isinstance(page, TreeTab):
            page.set_filter(spec)
        if self._snapshot_view is not None:
            self._snapshot_view.set_filter(spec)

    def _build_shortcuts(self) -> None:
        self.shortcuts = ShortcutRegistry(self)
        existing = {
            "new_scan": self.new_scan,
            "open_snapshot": self.open_snapshot_action,
            "save_snapshot": self.save_snapshot_action,
            "export": self.export_action,
            "settings": self.settings_action,
            "refresh_selection": self.refresh_selection,
        }
        for key, action in existing.items():
            self.shortcuts.register(key, self, action=action)
        self.shortcuts.register("focus_query", self, self._focus_query)
        self.shortcuts.register(
            "help",
            self,
            lambda: QDesktopServices.openUrl(QUrl(_GUIDE_URL + "guide/shortcuts.md")),
        )
        if self.menu_button is not None:
            self.shortcuts.register("menu", self, self.menu_button.showMenu)
        for index in range(9):
            action = self.shortcuts.register(
                f"switch_tab_{index + 1}",
                self,
                partial(self._shortcut_tab, index),
            )
            action.setEnabled(self.tabs.isTabEnabled(index))
        self.progress_panel.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        cancel = self.shortcuts.register(
            "cancel_scan", self.progress_panel, self.cancel.trigger, scoped=True
        )
        cancel.setEnabled(self.cancel.isEnabled())
        self.cancel.changed.connect(lambda: cancel.setEnabled(self.cancel.isEnabled()))
        for key, command in (
            ("copy_path", RowAction.COPY_PATH),
            ("delete_trash", RowAction.DELETE),
            ("delete_permanently", RowAction.PERMANENT),
        ):
            action = self.shortcuts.register(
                key, self, partial(self._focused_row_action, command), scoped=True, attach=False
            )
            self._row_shortcuts.append(action)
        for page in self._pages.values():
            self._attach_row_shortcuts(page)
        for spec in shortcut_specs():
            if spec.id not in self.shortcuts.actions:
                self.shortcuts.register(spec.id, self)
        self.shortcuts.apply(self._settings.shortcuts)

    def _attach_row_shortcuts(self, page: ResultTab) -> None:
        """Limit file shortcuts to views with rows; other tables keep their own Copy key."""
        if isinstance(page, _ROW_ACTION_TABS):
            page.addActions(self._row_shortcuts)

    def _focused_row_action(self, command: RowAction) -> None:
        """Apply a shortcut to the rows selected in the focused result view."""
        page = self.tabs.currentWidget()
        if not isinstance(page, _ROW_ACTION_TABS):
            return
        tree, nodes = page.focused_selection()
        if tree is None or any(node <= 0 or node >= len(tree) for node in nodes):
            return
        self._perform_row_action(
            command, tree, nodes, duplicates=page if isinstance(page, DuplicatesTab) else None
        )

    def _shortcut_tab(self, index: int) -> None:
        if self.tabs.isTabEnabled(index):
            self.tabs.setCurrentIndex(index)

    def open_settings(self) -> None:
        """Open one transactional dialog using the shared application preferences."""
        if self._settings_dialog is not None:
            self._settings_dialog.raise_()
            self._settings_dialog.activateWindow()
            return
        dialog = SettingsDialog(
            self._settings,
            self,
            paths=self._paths,
            theme_controller=self._theme,
            runner=self.runner,
        )
        self._settings_dialog = dialog
        dialog.accepted.connect(self._settings_changed)

        def finished(result: int) -> None:
            self._settings_dialog = None
            dialog.deleteLater()

        dialog.finished.connect(finished)
        dialog.open()

    def open_about(self) -> None:
        """Show the version and licenses."""
        dialog = AboutDialog(self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.open()

    def check_for_updates(self) -> None:
        """Look for a new version in the background unless Settings turn this off."""
        if self._settings.check_for_updates and not self._closing:
            self.updater.check()

    def _update_found(self, release: Release) -> None:
        text = _("Update to {version}").format(version=release.version)
        self.update_action.setText(text)
        button = self.findChild(QToolButton, "update")
        if button is not None:
            button.setAccessibleName(text)
        self.update_action.setVisible(True)

    def open_updates(self) -> None:
        """Show the available version, or check for one first."""
        if self._update_dialog is not None:
            self._update_dialog.raise_()
            self._update_dialog.activateWindow()
            return
        dialog = UpdateDialog(self.updater, self)
        self._update_dialog = dialog

        def finished(_result: int) -> None:
            self._update_dialog = None
            dialog.deleteLater()

        dialog.finished.connect(finished)
        dialog.installRequested.connect(self._install_update)
        dialog.open()

    def show_changes(self, previous: str | None) -> None:
        """List what changed since a previous version, or in this one if it is unknown."""
        if text := changes(bundled_changelog(), previous):
            dialog = WhatsNewDialog(text, self)
            dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
            dialog.open()

    def _install_update(self, download: Download) -> None:
        """Close the window; the app starts the setup program as its last step."""
        self.pending_update = download
        self.close()

    def open_schedules(self) -> None:
        """Open the named schedules manager independently of Settings."""
        if self._paths is None:
            return
        if self._schedules_dialog is not None:
            self._schedules_dialog.raise_()
            self._schedules_dialog.activateWindow()
            return
        dialog = SchedulesDialog(
            self._paths, self, default_scan=self._settings.default_scan, runner=self.runner
        )
        self._schedules_dialog = dialog

        def finished(_result: int) -> None:
            self._schedules_dialog = None
            dialog.deleteLater()

        dialog.finished.connect(finished)
        dialog.open()

    def _settings_changed(self) -> None:
        self.shortcuts.apply(self._settings.shortcuts)
        with QSignalBlocker(self.units):
            self.units.setCurrentIndex(list(api.UnitMode).index(self._settings.units))
        self._units_changed(self.units.currentIndex())
        for page in self._pages.values():
            if (
                isinstance(page, (TreeTab, TopTab, TypesTab, FindTab, EmptyTab))
                and page.table is not None
            ):
                set_density(page.table, self._settings.row_density)
        if self._snapshot_view is not None and self._snapshot_view.table is not None:
            set_density(self._snapshot_view.table, self._settings.row_density)

    def _units_changed(self, index: int) -> None:
        self._settings.units = api.UnitMode(self.units.currentData())
        self.volumes.refresh_soon()
        page = self._pages.get("tree")
        if isinstance(page, TreeTab):
            page.refresh_units()
        if self._snapshot_view is not None:
            self._snapshot_view.refresh_units()
        treemap = self._pages.get("treemap")
        if isinstance(treemap, TreemapTab):
            treemap.refresh_settings()
        charts = self._pages.get("charts")
        if isinstance(charts, ChartsTab):
            charts.refresh_settings()
        top = self._pages.get("top")
        if isinstance(top, TopTab):
            top.refresh_settings()
        types = self._pages.get("types")
        if isinstance(types, TypesTab):
            types.refresh_settings()
        age = self._pages.get("age")
        if isinstance(age, AgeTab):
            age.refresh_settings()
        find = self._pages.get("find")
        if isinstance(find, FindTab):
            find.refresh_settings()
        empty = self._pages.get("empty")
        if isinstance(empty, EmptyTab):
            empty.refresh_settings()
        duplicates = self._pages.get("duplicates")
        if isinstance(duplicates, DuplicatesTab):
            duplicates.refresh_settings()
        compare = self._pages.get("compare")
        if isinstance(compare, CompareTab):
            compare.model.refresh_settings()
        self.summary.refresh_units()

    def _build_sidebar(self, provider: Callable[[], list[api.VolumeInfo]] | None) -> None:
        dock = QDockWidget(_("Locations"), self)
        dock.setObjectName("locations")
        # The sidebar opens the views, so it must not be closed or detached.
        dock.setFeatures(QDockWidget.DockWidgetFeature.NoDockWidgetFeatures)
        dock.setTitleBarWidget(QWidget(dock))
        self.addDockWidget(Qt.DockWidgetArea.LeftDockWidgetArea, dock)
        scroll = QScrollArea(dock)
        scroll.setObjectName("sidebar")
        scroll.setWidgetResizable(True)
        scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget(scroll)
        body.setObjectName("sidebar-body")
        layout = QVBoxLayout(body)
        layout.setContentsMargins(12, 4, 8, 8)

        def heading(text: str) -> QLabel:
            if layout.count():
                layout.addSpacing(_SECTION_GAP)
            label = QLabel(text, body)
            label.setObjectName("heading")
            layout.addWidget(label)
            return label

        heading(_("Views"))
        self.tabs = ViewStack(self)
        self._tab_keys: list[str] = []
        self.views = ViewList(self.tabs, self._view_key, body)
        layout.addWidget(self.views)
        heading(_("Volumes"))
        # File actions do not start while the shared runner is busy, so the free space, which is
        # read at any time, has its own.
        self.volumes = VolumeList(self._settings, TaskRunner(self), body, provider=provider)
        self.volumes.targetRequested.connect(lambda path: self.scanRequested.emit([path]))
        layout.addWidget(self.volumes)
        self._recent_heading = heading(_("Recent scans"))
        self.recent = QListWidget(body)
        self.recent.setObjectName("places")
        self.recent.setAccessibleName(_("Recent scans"))
        self.recent.itemActivated.connect(self._recent_activated)
        layout.addWidget(self.recent)
        heading(_("Snapshots"))
        directory = self._paths.snapshots if self._paths is not None else None
        self.snapshot_list = SnapshotList(directory, self.runner, body)
        self.snapshot_list.snapshotRequested.connect(self.open_snapshot)
        layout.addWidget(self.snapshot_list)
        self.snapshots = QPushButton(_("Open snapshot…"), body)
        self.snapshots.clicked.connect(self.open_snapshot_dialog)
        if self._paths is not None:
            self.snapshots.setToolTip(_display_text(str(self._paths.snapshots)))
        layout.addWidget(self.snapshots)
        layout.addStretch()
        scroll.setWidget(body)
        dock.setWidget(scroll)
        self.resizeDocks([dock], [_SIDEBAR_WIDTH], Qt.Orientation.Horizontal)
        self._update_recent()

    def _view_key(self, index: int) -> str:
        """Name a view for its icon; a page being added has no key yet."""
        return self._tab_keys[index] if index < len(self._tab_keys) else "snapshot"

    def _update_recent(self) -> None:
        self.recent.clear()
        self._recent_menu.clear()
        for target in self._settings.recent_targets:
            item = QListWidgetItem(_display_text(target), self.recent)
            item.setData(Qt.ItemDataRole.UserRole, _Target(target))
            action = self._recent_menu.addAction(_display_text(target))
            action.triggered.connect(
                lambda checked=False, target=target: self.scanRequested.emit([target])
            )
        self._recent_menu.setEnabled(bool(self._settings.recent_targets))
        for widget in (self.recent, self._recent_heading):
            widget.setVisible(bool(self._settings.recent_targets))
        fit_to_rows(self.recent)

    def _recent_activated(self, item: QListWidgetItem) -> None:
        target = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(target, _Target):
            self.scanRequested.emit([target.path])

    def _build_tabs(self) -> None:
        self.tabs.focusLost.connect(self.views.setFocus)
        # Hidden tabs that have not yet followed the latest selection in the tree.
        self._stale_scopes: set[str] = set()
        for key, title in (
            ("tree", _("Tree")),
            ("treemap", _("Treemap")),
            ("charts", _("Charts")),
            ("top", _("Top")),
            ("types", _("Types")),
            ("age", _("Age")),
            ("find", _("Find")),
            ("duplicates", _("Duplicates")),
            ("empty", _("Empty")),
            ("compare", _("Compare")),
            ("issues", _("Issues")),
        ):
            page = QWidget(self.tabs)
            page.setObjectName(f"tab.{key}")
            index = self.tabs.addTab(page, title)
            self._tab_keys.append(key)
            self.tabs.setTabEnabled(
                index,
                key
                in (
                    "tree",
                    "treemap",
                    "charts",
                    "top",
                    "types",
                    "age",
                    "empty",
                    "compare",
                    "issues",
                ),
            )
        self.tabs.currentChanged.connect(self._activate_tab)
        self._activate_tab(0)

    def _build_progress(self) -> None:
        body = QWidget(self)
        layout = QVBoxLayout(body)
        self.summary = SummaryCards(self._settings, self.runner, body)
        self.progress_panel = ProgressPanel(
            self.controller,
            self._settings,
            body,
            pause_action=self.pause,
            cancel_action=self.cancel,
        )
        layout.setContentsMargins(6, 4, 12, 4)
        layout.setSpacing(8)
        layout.addWidget(self.summary)
        layout.addWidget(self.progress_panel)
        layout.addWidget(self.tabs, 1)
        self.setCentralWidget(body)

    def _create_page(self, key: str) -> ResultTab:
        if key == "tree":
            tree = TreeTab(self._settings, self.runner, self.tabs, paths=self._paths)
            tree.propertiesRequested.connect(self.propertiesRequested.emit)
            tree.contextMenuRequested.connect(self.contextMenuRequested.emit)
            tree.nodeSelected.connect(self._tree_selected)
            tree.newScanRequested.connect(lambda: self.scanRequested.emit([]))
            return tree
        if key == "treemap":
            treemap = TreemapTab(self._settings, self.runner, self.tabs)
            treemap.nodeSelected.connect(self._treemap_selected)
            treemap.contextMenuRequested.connect(self.contextMenuRequested.emit)
            return treemap
        if key == "charts":
            charts = ChartsTab(self._settings, self.runner, self.tabs)
            charts.nodeSelected.connect(self._treemap_selected)
            return charts
        if key == "top":
            top = TopTab(self._settings, self.runner, self.tabs)
            top.nodeSelected.connect(self._treemap_selected)
            top.contextMenuRequested.connect(self.contextMenuRequested.emit)
            return top
        if key in ("types", "age"):
            analysis = (TypesTab if key == "types" else AgeTab)(
                self._settings, self.runner, self.tabs
            )
            analysis.findRequested.connect(self.show_find)
            return analysis
        result: FindTab | EmptyTab | DuplicatesTab | CompareTab | IssuesTab
        if key == "compare":
            directory = self._paths.snapshots if self._paths is not None else None
            compare = CompareTab(
                self._settings, self.runner, self.tabs, snapshot_directory=directory
            )
            compare.set_current(self._completed_tree)
            result = compare
        elif key in ("find", "empty"):
            report = (FindTab if key == "find" else EmptyTab)(
                self._settings, self.runner, self.tabs
            )
            report.nodeSelected.connect(self._result_selected)
            report.contextMenuRequested.connect(self.contextMenuRequested.emit)
            result = report
        elif key == "duplicates":
            duplicates = DuplicatesTab(self._settings, self.runner, self.tabs)
            duplicates.nodeSelected.connect(self._result_selected)
            duplicates.contextMenuRequested.connect(self.contextMenuRequested.emit)
            result = duplicates
        else:
            result = IssuesTab(self.tabs, runner=self.runner)
        return result

    def _activate_tab(self, index: int) -> None:
        if index < 0:
            return
        self._sync_filter()
        key = self._tab_keys[index]
        if key not in (
            "tree",
            "treemap",
            "charts",
            "top",
            "types",
            "age",
            "find",
            "duplicates",
            "empty",
            "compare",
            "issues",
        ):
            return
        if key not in self._pages:
            page = self._create_page(key)
            self._pages[key] = page
            align_page(page)
            self._attach_row_shortcuts(page)
            old, title = self.tabs.widget(index), self.tabs.tabText(index)
            with QSignalBlocker(self.tabs):
                self.tabs.removeTab(index)
                self.tabs.insertTab(index, page, title)
                self.tabs.setCurrentIndex(index)
            if old is not None:
                old.deleteLater()
        selected = self._pages[key]
        if isinstance(selected, DuplicatesTab):
            selected.set_tree(self._completed_tree)
        if (
            isinstance(
                selected,
                (TreeTab, TreemapTab, ChartsTab, TopTab, TypesTab, AgeTab, FindTab, EmptyTab),
            )
            and self._latest_tree is not None
        ):
            seed_scope = (
                isinstance(selected, (ChartsTab, TopTab, TypesTab, AgeTab, EmptyTab))
                and selected.tree is not self._latest_tree
            )
            selected.set_tree(self._latest_tree)
            follow = seed_scope or key in self._stale_scopes
            self._stale_scopes.discard(key)
            if isinstance(
                selected, (TreemapTab, ChartsTab, TopTab, TypesTab, AgeTab, EmptyTab)
            ) and (isinstance(selected, TreemapTab) or follow):
                current_tree_page = self._pages.get("tree")
                if (
                    isinstance(current_tree_page, TreeTab)
                    and current_tree_page.tree is self._latest_tree
                    and current_tree_page.table is not None
                ):
                    current = current_tree_page.table.currentIndex()
                    if current.isValid():
                        selected.select_node(
                            current_tree_page.table.tree_model.node_at(current.row())
                        )
        elif isinstance(selected, IssuesTab):
            selected.set_issues(self._issues, self._issue_total)

    def show_tab(self, key: str) -> None:
        """Activate an implemented tab, creating its contents on first use."""
        self.tabs.setCurrentIndex(self._tab_keys.index(key))

    def show_find(self, tree: api.Tree, scope: int, query: str) -> None:
        """Open an editable, scoped Find query supplied by another result view."""
        if tree is not self._latest_tree:
            return
        self._set_find_available(True)
        self.show_tab("find")
        page = self._pages.get("find")
        if isinstance(page, FindTab):
            page.open_query(tree, scope, query)

    def _clear_find(self) -> None:
        page = self._pages.get("find")
        if isinstance(page, FindTab):
            page.clear()
        self._set_find_available(False)

    def _set_find_available(self, available: bool) -> None:
        index = self._tab_keys.index("find")
        self.tabs.setTabEnabled(index, available)
        self.shortcuts.actions[f"switch_tab_{index + 1}"].setEnabled(available)

    def _tree_selected(self, tree: api.Tree, node: int) -> None:
        """Follow the selection in the visible tab; hidden tabs catch up when they are shown.

        Each report reads the whole selected folder, so updating hidden tabs would keep the
        app busy after every click and disable the file actions meanwhile.
        """
        self._sync_refresh_action()
        for key, page in self._pages.items():
            if isinstance(page, TreemapTab):
                if page.widget.tree is tree:
                    page.select_node(node)
            elif (
                isinstance(page, (ChartsTab, TopTab, TypesTab, AgeTab, EmptyTab))
                and page.tree is tree
            ):
                if page is self.tabs.currentWidget():
                    page.select_node(node)
                else:
                    self._stale_scopes.add(key)

    def _treemap_selected(self, tree: api.Tree, node: int) -> None:
        page = self._pages.get("tree")
        if isinstance(page, TreeTab) and tree is self._latest_tree:
            page.set_tree(tree)
            page.select_node(node)

    def _result_selected(self, tree: api.Tree, node: int) -> None:
        if tree is self._latest_tree:
            self.show_tab("tree")
            self._treemap_selected(tree, node)

    def _build_status(self, provider: Callable[[], bool] | None) -> None:
        bar = self.statusBar()
        bar.setSizeGripEnabled(False)
        self.mode_label = QLabel(_("Ready"), self)
        self.elapsed_label = QLabel(elapsed_text(0), self)
        for label in (self.mode_label, self.elapsed_label):
            label.setTextFormat(Qt.TextFormat.PlainText)
            bar.addWidget(label)
        self.issues_button = QPushButton(
            _("Issues: {count}").format(count=QLocale().toString(0)), self
        )
        self.issues_button.setFlat(True)
        self.issues_button.setAccessibleName(_("Scan issues"))
        self.issues_button.clicked.connect(lambda: self.show_tab("issues"))
        bar.addPermanentWidget(self.issues_button)
        self.notice_label = QLabel("", self)
        self.notice_label.setTextFormat(Qt.TextFormat.PlainText)
        self.notice_label.setMaximumWidth(240)
        bar.addPermanentWidget(self.notice_label)
        self.notice_label.hide()
        self.elevated_badge = QLabel(_("Administrator"), self)
        self.elevated_badge.setAccessibleName(_("Running as administrator"))
        elevated = False
        if _WINDOWS:
            with suppress(api.Unsupported):
                elevated = (provider or api.platform.is_elevated)()
        bar.addPermanentWidget(self.elevated_badge)
        self.elevated_badge.setVisible(_WINDOWS and elevated)

    def _scan_notice(self, notice: api.Notice) -> None:
        """Explain volume notices, whose detail is only the volume's path."""
        volume_messages = {
            api.NoticeKind.NETWORK_VOLUME: _("Network volume: {path}"),
            api.NoticeKind.ROTATIONAL_DISK: _("Hard disk: {path}"),
        }
        message = volume_messages.get(notice.kind)
        self._show_notice(
            notice.detail if message is None else message.format(path=_display_text(notice.detail))
        )

    def _show_notice(self, message: str) -> None:
        text = _display_text(message)
        self.notice_label.setText(text)
        self.notice_label.setToolTip(text)
        self.notice_label.setAccessibleName(text)
        self.notice_label.show()
        QAccessible.updateAccessibility(
            QAccessibleEvent(self.notice_label, QAccessible.Event.Alert)
        )

    def open_properties(self, tree: api.Tree, node: int) -> None:
        """Inspect a selected node in the in-app dialog."""
        dialog = PropertiesDialog(tree, node, self._settings, self.runner, self)
        self._properties_dialogs.append(dialog)
        dialog.finished.connect(self._close_properties)
        dialog.show()

    def _close_properties(self, result: int) -> None:
        dialog = self.sender()
        if isinstance(dialog, PropertiesDialog) and dialog in self._properties_dialogs:
            self._properties_dialogs.remove(dialog)
            dialog.deleteLater()

    def _can_act_on(self, tree: api.Tree) -> bool:
        return (
            tree is self._completed_tree
            and not tree.is_snapshot
            and self._file_action is None
            and not self._closing
            and not self.controller.running
            and not self.runner.busy
        )

    def _row_menu(self, tree: api.Tree, selection: NodeSelection, point: QPoint) -> None:
        nodes = (selection,) if isinstance(selection, int) else selection
        if not nodes or any(node <= 0 or node >= len(tree) for node in nodes):
            return
        menu = ContextMenu(
            tree,
            nodes,
            live=tree is self._completed_tree,
            can_write=partial(self._can_act_on, tree),
            parent=self,
        )
        self.runner.finished.connect(menu.sync_write_items)
        self.runner.failed.connect(menu.sync_write_items)
        view = self.tabs.currentWidget()
        origin = view if isinstance(view, DuplicatesTab) else None
        menu.requested.connect(partial(self._perform_row_action, duplicates=origin))
        menu.popup(point)

    def _perform_row_action(
        self,
        command: RowAction,
        tree: api.Tree,
        nodes: tuple[int, ...],
        *,
        duplicates: DuplicatesTab | None,
    ) -> None:
        if not nodes or self._closing:
            return
        if command is RowAction.PROPERTIES:
            if tree is self._completed_tree:
                with suppress(OSError, RuntimeError, ValueError, api.DafreeError):
                    if shell.show_properties(Path(tree.path(nodes[0])), self):
                        return
            self.open_properties(tree, nodes[0])
            return
        if tree is not self._completed_tree or tree.is_snapshot:
            return
        if command in (RowAction.MOVE, RowAction.DELETE, RowAction.PERMANENT):
            self._review_file_action(command, tree, nodes, duplicates=duplicates)
            return
        paths = tuple(Path(tree.path(node)) for node in nodes)
        try:
            match command:
                case RowAction.OPEN:
                    shell.open_path(paths[0])
                case RowAction.REVEAL:
                    shell.reveal(paths[0])
                case RowAction.COPY_PATH:
                    shell.copy_path(paths)
                case RowAction.COPY_NAME:
                    shell.copy_path(tuple(Path(tree.name(node)) for node in nodes))
                case RowAction.SCAN:
                    self.open_scan_dialog([str(paths[0])])
        except (OSError, RuntimeError, ValueError, api.DafreeError) as error:
            self._show_notice(str(error))

    def _review_file_action(
        self,
        command: RowAction,
        tree: api.Tree,
        nodes: tuple[int, ...],
        *,
        duplicates: DuplicatesTab | None,
    ) -> None:
        if not self._can_act_on(tree):
            return
        dialog: DeleteDialog | MoveDialog
        if command is RowAction.MOVE:
            dialog = MoveDialog(tree, nodes, settings=self._settings, parent=self)
        else:
            dialog = DeleteDialog(
                tree,
                nodes,
                permanent=command is RowAction.PERMANENT,
                settings=self._settings,
                parent=self,
            )
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        plan, dry_run, registry = dialog.plan, dialog.dry_run, dialog.registry
        overwrite = isinstance(dialog, MoveDialog) and dialog.overwrite
        dialog.deleteLater()
        if not accepted or plan is None or not self._can_act_on(tree):
            return
        verify: Callable[[], None] | None = None
        if isinstance(plan, actions.DeletePlan) and duplicates is not None:
            try:
                verify = duplicates.deletion_verifier(tree, tuple(item.node for item in plan.items))
            except ValueError as error:
                self._show_notice(str(error))
                return

        def execute() -> actions.ActionReport:
            if isinstance(plan, actions.MovePlan):
                return actions.execute_move(
                    plan,
                    plan.confirm_token,
                    dry_run=dry_run,
                    overwrite=overwrite,
                    registry=registry,
                )
            if verify is not None:
                verify()
            return actions.execute_delete(
                plan, plan.confirm_token, dry_run=dry_run, registry=registry
            )

        self._file_action = _FileAction(tree, dry_run)
        self._sync_export_action()
        self._sync_refresh_action()
        self._action_focus = self.focusWidget()
        self.setEnabled(False)
        self.runner.submit(execute, task_id=self._file_action)

    def _end_file_action(self, task: object) -> bool:
        if not isinstance(task, _FileAction) or task is not self._file_action:
            return False
        self._file_action = None
        if self._closing:
            self._try_close()
            return False
        self.setEnabled(True)
        focus, self._action_focus = self._action_focus, None
        if focus is not None:
            # Disabling the window dropped the focus; the view may also have been replaced.
            with suppress(RuntimeError):
                focus.setFocus()
        self._sync_export_action()
        if not task.dry_run and task.tree is self._completed_tree:
            page = self._pages.get("tree")
            state = page.capture_state(task.tree) if isinstance(page, TreeTab) else None
            self._refresh_result_views(task.tree, state)
        self._sync_refresh_action()
        return True

    def _refresh_result_views(self, tree: api.Tree, state: TreeViewState | None) -> None:
        for page in self._pages.values():
            if isinstance(page, TreeTab) and state is not None:
                page.restore_tree(tree, state)
            elif isinstance(
                page,
                (
                    TreeTab,
                    TreemapTab,
                    ChartsTab,
                    TopTab,
                    TypesTab,
                    AgeTab,
                    FindTab,
                    EmptyTab,
                    DuplicatesTab,
                ),
            ):
                page.clear()
        self._tree_ready(tree)
        total = tree.node(0)
        folders = sum(tree.node(root).dirs for root in tree.roots())
        self.summary.set_totals(total.files, folders, total.size)
        self.summary.set_tree(tree)
        self._sync_compare_source()

    def _refresh_target(self) -> tuple[TreeTab, api.Tree, int] | None:
        if self._closing or self.controller.running or self._file_action is not None:
            return None
        page, tree = self._pages.get("tree"), self._completed_tree
        if (
            not isinstance(page, TreeTab)
            or self.tabs.currentWidget() is not page
            or tree is None
            or page.tree is not tree
            or page.requested_tree is not tree
            or page.table is None
        ):
            return None
        current = page.table.currentIndex()
        if not current.isValid():
            return None
        node = page.table.tree_model.node_at(current.row())
        flags = tree.node(node).flags
        blocked = (
            api.NodeFlags.EXCLUDED
            | api.NodeFlags.SYMLINK
            | api.NodeFlags.REPARSE
            | api.NodeFlags.MOUNT_POINT
        )
        return (page, tree, node) if flags & api.NodeFlags.DIR and not flags & blocked else None

    def _sync_refresh_action(self) -> None:
        self.refresh_selection.setEnabled(self._refresh_target() is not None)

    def _refresh_folder(self) -> None:
        target = self._refresh_target()
        if target is None:
            return
        page, tree, node = target
        state = page.capture_state(tree)
        if state is None:
            return
        self._refresh_view = state
        try:
            self.controller.refresh(tree, node, restore_ids=state.node_ids())
        except (ValueError, RuntimeError) as error:
            self._folder_refresh_failed(str(error))
            return
        if not self.controller.refreshing:
            return
        self.new_scan.setEnabled(False)
        self.cancel.setEnabled(True)
        self._sync_refresh_action()
        self._show_notice(_("Refreshing folder…"))

    def _finish_folder_refresh(self) -> TreeViewState | None:
        state, self._refresh_view = self._refresh_view, None
        if self._closing:
            self._try_close()
            return None
        self.new_scan.setEnabled(True)
        self.cancel.setEnabled(False)
        self._sync_refresh_action()
        return state

    def _folder_refreshed(self, source: api.Tree, updated: api.Tree, nodes: dict[int, int]) -> None:
        state = self._finish_folder_refresh()
        self.volumes.refresh_soon()
        if state is None or source is not self._completed_tree:
            return
        self._completed_tree = updated
        self._refresh_result_views(updated, state.remap(nodes))
        self._sync_snapshot_actions()
        self._show_notice(_("Folder refreshed."))

    def _folder_refresh_failed(self, message: str) -> None:
        if self._finish_folder_refresh() is not None:
            self._show_notice(message)

    def _file_action_failed(self, task: object, message: str) -> None:
        if self._end_file_action(task):
            self.volumes.refresh_soon()
            self._show_notice(_("File action failed: {error}").format(error=message))

    def _file_action_finished(self, task: object, result: object) -> None:
        if not self._end_file_action(task) or not isinstance(result, actions.ActionReport):
            return
        self.volumes.refresh_soon()
        show = QMessageBox(self)
        show.setObjectName("file-action.report")
        show.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        show.setWindowTitle(_("File action results"))
        show.setTextFormat(Qt.TextFormat.PlainText)
        show.setIcon(
            QMessageBox.Icon.Warning
            if result.blocked or result.failures or result.skipped_mounts
            else QMessageBox.Icon.Information
        )
        count = QLocale().toString(len(result.completed))
        summary = (
            _("Dry run checked {count} items.") if result.dry_run else _("Completed {count} items.")
        )
        show.setText(summary.format(count=count))
        details = [
            f"{_display_text(path)} ({blocked_reason_label(reason)})"
            for path, reason in result.blocked
        ]
        details.extend(
            f"{_display_text(issue.path)} ({issue.message})" for issue in result.failures
        )
        details.extend(
            _("Skipped mount {path}").format(path=_display_text(path))
            for path in result.skipped_mounts
        )
        details.extend(
            _("Wrote {path}").format(path=_display_text(path))
            for path in result.destinations_written
        )
        if details:
            show.setDetailedText("\n".join(details))
        show.setStandardButtons(QMessageBox.StandardButton.Ok)
        show.open()

    def _snapshot_active(self) -> bool:
        return self._snapshot_tab is not None and self.tabs.currentWidget() is self._snapshot_tab

    def _sync_compare_source(self) -> None:
        page = self._pages.get("compare")
        if isinstance(page, CompareTab):
            page.set_current(self._completed_tree)

    def _sync_snapshot_actions(self) -> None:
        idle = not self._closing and self._snapshot_job is None
        active = self._snapshot_active()
        self.open_snapshot_action.setEnabled(idle)
        self.snapshots.setEnabled(idle)
        self.save_snapshot_action.setEnabled(
            idle and not active and self._completed_tree is not None
        )
        if active:
            self.refresh_selection.setEnabled(False)
            self.refresh_selection.setToolTip(_("Snapshot — rescan to act on files"))
        else:
            self.refresh_selection.setToolTip(self.refresh_selection.text())
        self._sync_refresh_action()
        self._sync_export_action()

    def _active_export_tree(self) -> tuple[api.Tree | None, int | None]:
        """Return the currently active complete tree and its one selected table row."""
        if self._snapshot_active():
            active_view = self._snapshot_view
            tree = active_view.requested_tree if active_view is not None else None
            if tree is None or not tree.is_snapshot:
                return None, None
        else:
            tree = self._completed_tree
            if tree is None or tree.is_snapshot:
                return None, None
            page = self._pages.get("tree")
            active_view = page if isinstance(page, TreeTab) else None
        if (
            active_view is None
            or active_view.tree is not tree
            or active_view.requested_tree is not tree
            or active_view.table is None
        ):
            return tree, None
        selected = active_view.table.selectionModel().selectedRows()
        if len(selected) != 1:
            return tree, None
        return tree, active_view.table.tree_model.node_at(selected[0].row())

    def _sync_export_action(self) -> None:
        tree, _selected_scope = self._active_export_tree()
        self.export_action.setEnabled(
            tree is not None
            and self._export_dialog is None
            and self._file_action is None
            and not self._closing
        )

    def open_export_dialog(self) -> None:
        """Open export options bound to the active tree and its selected row, if any."""
        if self._closing or self._file_action is not None:
            return
        if self._export_dialog is not None:
            self._export_dialog.raise_()
            self._export_dialog.activateWindow()
            return
        tree, selected_scope = self._active_export_tree()
        if tree is None:
            self._sync_export_action()
            return
        dialog = ExportDialog(tree, self.runner, self, selected_scope=selected_scope)
        self._export_dialog = dialog
        dialog.finished.connect(self._export_dialog_closed)
        self._sync_export_action()
        dialog.open()

    def _export_dialog_closed(self, _result: int) -> None:
        dialog = self._export_dialog
        if dialog is not None:
            self._export_dialog = None
            self._sync_export_action()
            dialog.deleteLater()

    def _submit_snapshot(self, job: _SnapshotJob, operation: Callable[[], object]) -> None:
        self._snapshot_job = job
        self._sync_snapshot_actions()
        self.runner.submit(operation, task_id=job)

    def open_snapshot_dialog(self) -> None:
        """Choose a snapshot file to open in a read-only tab."""
        if self._closing or self._snapshot_job is not None:
            return
        directory = str(self._paths.snapshots) if self._paths is not None else ""
        filename, _selected = QFileDialog.getOpenFileName(
            self, _("Open snapshot"), directory, _("Snapshots (*.dafsnap)")
        )
        if filename:
            self.open_snapshot(Path(filename))

    def open_snapshot(self, path: Path) -> None:
        """Load and validate a saved scan without blocking the window."""
        if not self._closing and self._snapshot_job is None:
            self._submit_snapshot(_SnapshotJob("open", path), partial(api.load_snapshot, path))

    def save_snapshot_dialog(self) -> None:
        """Choose a new filename for the last completed live scan."""
        tree = self._completed_tree
        if (
            self._closing
            or self._snapshot_job is not None
            or tree is None
            or self._snapshot_active()
        ):
            return
        if self._paths is None:
            self._choose_snapshot_destination(tree, "")
            return
        directory = self._paths.snapshots
        self._submit_snapshot(
            _SnapshotJob("prepare", directory, tree),
            partial(directory.mkdir, parents=True, exist_ok=True),
        )

    def _choose_snapshot_destination(self, tree: api.Tree, directory: str) -> None:
        filename, _selected = QFileDialog.getSaveFileName(
            self,
            _("Save snapshot"),
            directory,
            _("Snapshots (*.dafsnap)"),
            options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if filename:
            path = Path(filename)
            if path.suffix.casefold() != ".dafsnap":
                path = path.with_name(path.name + ".dafsnap")
            self._submit_snapshot(
                _SnapshotJob("save", path), partial(api.save_snapshot, tree, path, overwrite=False)
            )

    def _snapshot_finished(self, task: object, result: object) -> None:
        if not isinstance(task, _SnapshotJob) or task is not self._snapshot_job:
            return
        self._snapshot_job = None
        self._sync_snapshot_actions()
        if self._closing:
            self._try_close()
            return
        if task.operation == "prepare" and task.tree is not None:
            self._choose_snapshot_destination(task.tree, str(task.path))
        elif task.operation == "save":
            self.snapshot_list.remember(task.path)
            self._show_notice(_("Snapshot saved: {name}").format(name=task.path.name))
        elif isinstance(result, api.Tree) and result.is_snapshot:
            self.snapshot_list.remember(task.path)
            self._show_snapshot_tab(task.path, result)

    def _snapshot_failed(self, task: object, error: str) -> None:
        if not isinstance(task, _SnapshotJob) or task is not self._snapshot_job:
            return
        self._snapshot_job = None
        self._sync_snapshot_actions()
        if self._closing:
            self._try_close()
            return
        message = (
            _("Could not open snapshot: {error}")
            if task.operation == "open"
            else _("Could not save snapshot: {error}")
        )
        self._show_notice(message.format(error=error))

    def _show_snapshot_tab(self, path: Path, tree: api.Tree) -> None:
        if self._snapshot_tab is None:
            self._snapshot_tab = QWidget(self.tabs)
            self._snapshot_tab.setObjectName("tab.snapshot")
            layout = QVBoxLayout(self._snapshot_tab)
            notice = QLabel(_("Snapshot — rescan to act on files"), self._snapshot_tab)
            notice.setWordWrap(True)
            layout.addWidget(notice)
            self._snapshot_view = TreeTab(
                self._settings, self.runner, self._snapshot_tab, paths=self._paths
            )
            self._snapshot_view.propertiesRequested.connect(self.propertiesRequested.emit)
            self._snapshot_view.contextMenuRequested.connect(self.contextMenuRequested.emit)
            layout.addWidget(self._snapshot_view, 1)
            align_page(self._snapshot_view)
            align_page(self._snapshot_tab)
            self._tab_keys.append("snapshot")
            self.tabs.addTab(self._snapshot_tab, "")
        if self._snapshot_view is not None:
            self._snapshot_view.clear()
            self._snapshot_view.set_filter(self._query_filter)
            self._snapshot_view.set_tree(tree)
        index = self.tabs.indexOf(self._snapshot_tab)
        self.tabs.setTabText(index, _("Snapshot: {name}").format(name=_display_text(path.name)))
        self.tabs.setTabToolTip(index, _display_text(str(path)))
        self.tabs.setCurrentIndex(index)

    def open_scan_dialog(self, targets: list[str] | None = None) -> None:
        """Open one target-selection dialog; acceptance alone starts the read-only scan."""
        if self._closing or self.controller.running or self._file_action is not None:
            return
        if self._scan_dialog is not None:
            for target in targets or []:
                self._scan_dialog.add_target(target)
            self._scan_dialog.raise_()
            self._scan_dialog.activateWindow()
            return
        dialog = ScanDialog(
            self._settings,
            self.runner,
            self,
            paths=self._paths,
            targets=targets or None,
            volume_provider=self._volume_provider,
            elevation_provider=self._elevation_provider,
        )
        self._scan_dialog = dialog
        dialog.accepted.connect(self._accept_scan_dialog)
        dialog.finished.connect(self._dispose_scan_dialog)
        dialog.open()

    def _accept_scan_dialog(self) -> None:
        if self._scan_dialog is not None and self._scan_dialog.request is not None:
            self.start_scan(self._scan_dialog.request)

    def _dispose_scan_dialog(self, result: int) -> None:
        if self._scan_dialog is not None:
            self._scan_dialog.deleteLater()
            self._scan_dialog = None

    def receive_arguments(self, arguments: list[str]) -> None:
        """Retain lossless launch targets and present them for explicit scan acceptance."""
        self._pending_launch_arguments = arguments.copy()
        if arguments:
            self.open_scan_dialog(arguments)

    def start_scan(self, request: api.ScanRequest) -> None:
        """Start the single owned controller; native validation/collection stay off-thread."""
        if self._fonts is not None:
            self._waiting_scan = request
            self.mode_label.setText(_("Preparing scan…"))
        elif self._file_action is None and not self.controller.refreshing:
            self.controller.start(request)

    def wait_for_fonts(self, timer: QTimer | None) -> None:
        """Hold back scans until the fonts are read, about a second after the start."""
        self._fonts = timer
        if timer is not None:
            timer.destroyed.connect(self._fonts_ready)

    def _fonts_ready(self) -> None:
        self._fonts = None
        request, self._waiting_scan = self._waiting_scan, None
        if request is not None and not self._closing:
            self.start_scan(request)

    def _started(self, request: api.ScanRequest) -> None:
        self._latest_tree = None
        self._completed_tree = None
        duplicates_index = self._tab_keys.index("duplicates")
        self.tabs.setTabEnabled(duplicates_index, False)
        self.shortcuts.actions[f"switch_tab_{duplicates_index + 1}"].setEnabled(False)
        self._sync_snapshot_actions()
        self._sync_compare_source()
        self._issues.clear()
        self._issue_total = 0
        self.new_scan.setEnabled(False)
        self.mode_label.setText(_("Preparing scan…"))
        self.summary.reset()
        # The progress panel shows the time until the scan ends.
        self.elapsed_label.hide()
        self.elapsed_label.setText(elapsed_text(0))
        self.notice_label.hide()
        self.issues_button.setText(_("Issues: 0"))
        tree_page = self._pages.get("tree")
        if isinstance(tree_page, TreeTab):
            tree_page.clear(scanning=True)
        treemap = self._pages.get("treemap")
        if isinstance(treemap, TreemapTab):
            treemap.clear()
        charts = self._pages.get("charts")
        if isinstance(charts, ChartsTab):
            charts.clear()
        top = self._pages.get("top")
        if isinstance(top, TopTab):
            top.clear()
        types = self._pages.get("types")
        if isinstance(types, TypesTab):
            types.clear()
        age = self._pages.get("age")
        if isinstance(age, AgeTab):
            age.clear()
        empty = self._pages.get("empty")
        if isinstance(empty, EmptyTab):
            empty.clear()
        duplicates = self._pages.get("duplicates")
        if isinstance(duplicates, DuplicatesTab):
            duplicates.clear()
        self._clear_find()
        issues_page = self._pages.get("issues")
        if isinstance(issues_page, IssuesTab):
            issues_page.set_issues([], 0)

    def _progress(self, progress: api.ScanProgress) -> None:
        locale = QLocale()
        self.mode_label.setText(_mode_name(progress.mode))
        self.summary.set_totals(progress.files, progress.dirs, progress.bytes)
        self.elapsed_label.setText(elapsed_text(progress.elapsed_ms))
        self._issue_total = progress.issues
        self.issues_button.setText(
            _("Issues: {count}").format(count=locale.toString(progress.issues))
        )

    def _add_issues(self, issues: list[ScanIssue]) -> None:
        self._issues.extend(issues[: max(0, _MAX_ISSUES - len(self._issues))])
        page = self._pages.get("issues")
        if isinstance(page, IssuesTab):
            page.set_issues(self._issues, self._issue_total)

    def _tree_ready(self, tree: api.Tree) -> None:
        self._latest_tree = tree
        usable_for_duplicates = self._completed_tree is tree and not tree.is_snapshot
        duplicates_index = self._tab_keys.index("duplicates")
        self.tabs.setTabEnabled(duplicates_index, usable_for_duplicates)
        self.shortcuts.actions[f"switch_tab_{duplicates_index + 1}"].setEnabled(
            usable_for_duplicates
        )
        duplicates = self._pages.get("duplicates")
        if isinstance(duplicates, DuplicatesTab):
            duplicates.set_tree(tree if usable_for_duplicates else None)
        find = self._pages.get("find")
        if (
            isinstance(find, FindTab)
            and find is not self.tabs.currentWidget()
            and find.tree is not None
            and find.tree is not tree
        ):
            find.clear()
        if not self._closing:
            self._set_find_available(True)
            page = self._pages.get(self._tab_keys[self.tabs.currentIndex()])
            if isinstance(
                page, (TreeTab, TreemapTab, ChartsTab, TopTab, TypesTab, AgeTab, FindTab, EmptyTab)
            ):
                page.set_tree(tree)

    def _finished(self, result: api.ScanResult) -> None:
        metadata = result.tree.meta()
        self._completed_tree = None if result.summary.cancelled else result.tree
        self.volumes.refresh_soon()
        self._sync_snapshot_actions()
        self._sync_compare_source()
        self._issues = list(metadata.issues.first)
        self._issue_total = metadata.issues.total
        self._tree_ready(result.tree)
        self.elapsed_label.show()
        # Count folders as the tree does, without the scanned folders themselves.
        folders = sum(result.tree.node(root).dirs for root in result.tree.roots())
        self.summary.set_totals(result.summary.files, folders, result.summary.bytes)
        self.summary.set_tree(result.tree)
        # The totals stay in the cards; only an incomplete result needs its status here.
        self.progress_panel.setVisible(result.summary.cancelled)
        self.new_scan.setEnabled(True)
        targets = [str(path) for path in metadata.options.targets]
        self._settings.recent_targets = list(
            dict.fromkeys(targets + self._settings.recent_targets)
        )[:_MAX_RECENT]
        self._update_recent()
        page = self._pages.get("issues")
        if isinstance(page, IssuesTab):
            page.set_issues(self._issues, self._issue_total)
        if self._closing:
            self._try_close()

    def _failed(self, message: str) -> None:
        self.mode_label.setText(_("Scan failed"))
        self.elapsed_label.show()
        page = self._pages.get("tree")
        if isinstance(page, TreeTab):
            page.empty.set_scanning(False)
        self._show_notice(message)
        self.new_scan.setEnabled(True)
        if self._closing:
            self._try_close()

    def _working(self) -> bool:
        """Whether a worker still has to deliver its result to this window."""
        return self.controller.running or self.runner.busy or self.volumes.loading

    def _try_close(self) -> None:
        if self._closing and not self._working():
            self._close_timer.stop()
            self.close()

    def closeEvent(self, event: QCloseEvent) -> None:
        """Cancel read-only work and keep servicing Qt until workers deliver their results."""
        if self._settings_dialog is not None:
            self._settings_dialog.reject()
        if self._schedules_dialog is not None:
            self._schedules_dialog.reject()
        for dialog in tuple(self._properties_dialogs):
            dialog.reject()
        if self._update_dialog is not None:
            self._update_dialog.reject()
        self.updater.cancel()
        self.volumes.stop()
        if self._working():
            self._closing = True
            self.controller.cancel()
            self._clear_find()
            duplicates = self._pages.get("duplicates")
            if isinstance(duplicates, DuplicatesTab):
                duplicates.cancel()
            self.setEnabled(False)
            self._close_timer.start()
            event.ignore()
            return
        if self._paths is not None:
            rectangle = self.normalGeometry()
            self._settings.window = WindowState(
                rectangle.x(),
                rectangle.y(),
                rectangle.width(),
                rectangle.height(),
                self.isMaximized(),
            )
            save_settings(self._settings, self._paths)
        compare = self._pages.get("compare")
        if isinstance(compare, CompareTab):
            compare.clear()
        self._theme.close()
        event.accept()
        self.closed.emit()
        super().closeEvent(event)


def create_main_window(
    *,
    paths: AppPaths | None = None,
    settings: Settings | None = None,
    scan_backend: api.Backend | None = None,
    volume_provider: Callable[[], list[api.VolumeInfo]] | None = None,
    elevation_provider: Callable[[], bool] | None = None,
) -> MainWindow:
    """Create the configured shell; standalone callers need not create any application files."""
    return MainWindow(
        paths=paths,
        settings=settings,
        scan_backend=scan_backend,
        volume_provider=volume_provider,
        elevation_provider=elevation_provider,
    )
