"""Find identical files in a completed live scan and stage safe removals."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from threading import Event, Lock

from PySide6.QtCore import QLocale, QPoint, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from dafree import actions, api
from dafree import query as query_parser
from dafree.api.types import ScanIssue
from dafree.gui import _display_text, _editable_size, _format_size
from dafree.gui.controllers.task_runner import TaskRunner
from dafree.gui.widgets.breadcrumb import Breadcrumb
from dafree.gui.widgets.controls import controls_row
from dafree.gui.widgets.query_edit import QueryEdit
from dafree.i18n import _
from dafree.settings import Settings

_CONFIRM_PATH_LIMIT = 30


@dataclass(frozen=True)
class _DupTask:
    owner: object
    generation: int
    kind: str


@dataclass(frozen=True)
class _DeletePreflight:
    plan: actions.DeletePlan
    report: api.DupReport
    candidates: tuple[int, ...]
    selected: tuple[int, ...]


@dataclass(frozen=True)
class _DeleteResult:
    removed: int
    blocked: tuple[tuple[str, object], ...]
    failures: tuple[ScanIssue, ...]
    skipped_mounts: tuple[str, ...]


_SIZE_WIDTH = 110


class DuplicatesTab(QWidget):
    """Run staged duplicate searches and delete only freshly verified selections."""

    nodeSelected = Signal(object, object)
    contextMenuRequested = Signal(object, object, object)

    def __init__(  # noqa: PLR0915
        self, settings: Settings, runner: TaskRunner, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._runner = runner
        self._owner, self._generation = object(), 0
        self._busy = False
        self._cancel_event: Event | None = None
        self._action_started = False
        self._state_lock = Lock()
        self._native_job: api.DupJob | None = None
        self._tree: api.Tree | None = None
        self._scope: int | None = None
        self._report: api.DupReport | None = None
        self._groups: tuple[api.DupGroup, ...] = ()
        self._group_items: dict[int, QTreeWidgetItem] = {}
        self._updating_checks = False
        self._last_options: api.DupOptions | None = None
        self._pending_plan: _DeletePreflight | None = None

        self.min_size = QLineEdit(
            _editable_size(settings.dupes.min_size, settings.unit_style), self
        )
        self.min_size.setAccessibleName(_("Minimum duplicate size"))
        self.min_size.setPlaceholderText(_("Minimum size in bytes"))
        self.algorithm = QComboBox(self)
        self.algorithm.setAccessibleName(_("Duplicate hash algorithm"))
        for label, algo_value in (
            (_("BLAKE3"), api.HashAlgo.BLAKE3),
            (_("XXH3 128"), api.HashAlgo.XXH3_128),
            (_("SHA-256"), api.HashAlgo.SHA256),
        ):
            self.algorithm.addItem(label, algo_value)
        configured_algo = {
            "blake3": api.HashAlgo.BLAKE3,
            "xxh3": api.HashAlgo.XXH3_128,
            "xxh3_128": api.HashAlgo.XXH3_128,
            "sha256": api.HashAlgo.SHA256,
        }.get(settings.dupes.algo, api.HashAlgo.BLAKE3)
        self.algorithm.setCurrentIndex(max(0, self.algorithm.findData(configured_algo)))
        self.verify = QCheckBox(_("Verify matching bytes"), self)
        self.verify.setChecked(settings.dupes.verify_bytes)
        self.verify.setAccessibleName(_("Verify matching bytes"))
        self.query = QueryEdit(self)
        self.query.setAccessibleName(_("Duplicate search query"))
        self.query.setText(settings.dupes.filter or "")
        self.breadcrumb = Breadcrumb(self, allow_synthetic_root=True)
        self.run_button = QPushButton(_("Find duplicates"), self)
        self.run_button.setAccessibleName(_("Find duplicates"))
        self.run_button.setEnabled(False)
        self.cancel_button = QPushButton(_("Cancel"), self)
        self.cancel_button.setEnabled(False)
        self.message = QLabel(_("Choose a completed live scan."), self)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setWordWrap(True)

        self.rule = QComboBox(self)
        self.rule.setAccessibleName(_("Keep rule"))
        for label, keep_value in (
            (_("Keep oldest"), api.KeepRule.OLDEST),
            (_("Keep newest"), api.KeepRule.NEWEST),
            (_("Keep shortest path"), api.KeepRule.SHORTEST_PATH),
            (_("Keep longest path"), api.KeepRule.LONGEST_PATH),
            (_("Keep files in folder"), api.KeepRule.IN_FOLDER),
            (_("Keep files outside folder"), api.KeepRule.NOT_IN_FOLDER),
        ):
            self.rule.addItem(label, keep_value)
        self.folder = QPushButton(_("Choose folder…"), self)
        self.apply_rule = QPushButton(_("Apply keep rule"), self)
        self.delete_button = QPushButton(_("Delete selected to Trash…"), self)

        self.results = QTreeWidget(self)
        self.results.setColumnCount(2)
        self.results.setHeaderLabels([_("Duplicate group and file"), _("Size")])
        self.results.setAccessibleName(_("Duplicate groups"))
        self.results.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.results.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.results.customContextMenuRequested.connect(self._context_menu)
        self.results.setAlternatingRowColors(True)
        self.results.setRootIsDecorated(True)
        self.results.itemChanged.connect(self._item_changed)
        self.results.itemActivated.connect(self._activate)
        # File paths need the space; sizes are short.
        header = self.results.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)

        self.min_size.setFixedWidth(_SIZE_WIDTH)
        controls = controls_row(
            (_("Minimum size:"), self.min_size), (self.algorithm,), (self.verify,)
        )
        self.run_button.setObjectName("primary")
        self.delete_button.setObjectName("danger")
        search = QHBoxLayout()
        caption = QLabel(_("Only files matching"), self)
        caption.setObjectName("muted")
        search.addWidget(caption)
        search.addWidget(self.query, 1)
        search.addWidget(self.run_button)
        search.addWidget(self.cancel_button)
        selection = QHBoxLayout()
        selection.addWidget(self.rule)
        selection.addWidget(self.folder)
        selection.addWidget(self.apply_rule)
        selection.addStretch()
        selection.addWidget(self.delete_button)
        layout = QVBoxLayout(self)
        layout.addWidget(self.breadcrumb)
        layout.addLayout(controls)
        layout.addLayout(search)
        layout.addWidget(self.message)
        layout.addLayout(selection)
        layout.addWidget(self.results, 1)

        self._progress_timer = QTimer(self)
        self._progress_timer.setInterval(150)
        self._progress_timer.timeout.connect(self._update_progress)
        self.run_button.clicked.connect(self.find_duplicates)
        self.cancel_button.clicked.connect(self.cancel)
        self.breadcrumb.nodeActivated.connect(self.select_node)
        self.rule.currentIndexChanged.connect(self._rule_changed)
        self.folder.clicked.connect(self._choose_folder)
        self.apply_rule.clicked.connect(self._apply_keep_rule)
        self.delete_button.clicked.connect(self._delete_selected)
        self.query.textChanged.connect(self._options_changed)
        self.min_size.textChanged.connect(self._options_changed)
        self.algorithm.currentIndexChanged.connect(self._options_changed)
        self.verify.toggled.connect(self._options_changed)
        self._runner.finished.connect(self._finished)
        self._runner.failed.connect(self._failed)
        self._sync_selection_controls()

    def _size(self, value: int) -> str:
        return _format_size(value, self._settings.units, self._settings.unit_style)

    @property
    def tree(self) -> api.Tree | None:
        return self._tree

    @property
    def scope(self) -> int | None:
        return self._scope

    def set_tree(self, tree: api.Tree | None) -> None:
        """Accept only a completed live tree; partial scans and snapshots clear results."""
        if tree is None or tree.is_snapshot:
            self.clear()
            return
        if tree is self._tree:
            return
        self.clear()
        self._tree = tree
        roots = tree.roots()
        self._set_scope(roots[0] if len(roots) == 1 else 0)
        self.run_button.setEnabled(not self._busy)
        self.message.setText(_("Ready to find duplicates in this completed scan."))

    def clear(self) -> None:
        """Invalidate work and selections from the previous live scan."""
        self._generation += 1
        with self._state_lock:
            if self._cancel_event is not None and not self._action_started:
                self._cancel_event.set()
            native_job = self._native_job
        if native_job is not None:
            native_job.cancel()
        self._tree = None
        self._scope = None
        self._report = None
        self._groups = ()
        self._pending_plan = None
        self.breadcrumb.clear()
        self.results.clear()
        self._group_items.clear()
        self.run_button.setEnabled(False)
        self._sync_selection_controls()
        self.message.setText(_("Choose a completed live scan."))

    def select_node(self, node: int) -> None:
        """Scope to a folder or the parent of a file selected in another view."""
        if self._tree is None:
            return
        info = self._tree.node(node)
        self._set_scope(node if info.flags & api.NodeFlags.DIR else self._tree.parent(node) or 0)

    def refresh_settings(self) -> None:
        """Keep this view's paths and byte counts tied to the same scan tree."""
        self._render_results()

    def _set_scope(self, scope: int) -> None:
        if self._tree is None or scope == self._scope:
            return
        self._invalidate_results()
        self._scope = scope
        self.breadcrumb.set_node(self._tree, scope)
        self.message.setText(_("Ready to find duplicates in this scope."))

    def _invalidate_results(self) -> None:
        self._generation += 1
        with self._state_lock:
            if self._cancel_event is not None and not self._action_started:
                self._cancel_event.set()
            native_job = self._native_job
        if native_job is not None:
            native_job.cancel()
        self._report = None
        self._groups = ()
        self._pending_plan = None
        self.results.clear()
        self._group_items.clear()
        self._sync_selection_controls()

    def _options_changed(self, *_args: object) -> None:
        if self._report is not None or self._busy:
            self._invalidate_results()
            self.message.setText(_("Options changed. Find duplicates again."))

    def _make_options(self) -> api.DupOptions:
        minimum = api.parse_size(self.min_size.text(), self._settings.unit_style)
        query_text = self.query.text().strip()
        if query_text:
            try:
                filter_spec = query_parser.parse(
                    query_text, si=self._settings.unit_style.system is api.UnitSystem.SI
                ).to_filter_spec()
            except query_parser.QueryError as error:
                message = _(error.message_id).format_map(error.arguments)
                raise ValueError(message) from error
        else:
            filter_spec = None
        return api.DupOptions(
            min_size=minimum,
            max_size=self._settings.dupes.max_size,
            algo=api.HashAlgo(self.algorithm.currentData()),
            partial_bytes=self._settings.dupes.partial_bytes,
            include_hidden=self._settings.dupes.include_hidden,
            same_volume_only=self._settings.dupes.same_volume_only,
            verify_bytes=self.verify.isChecked(),
            io_threads=self._settings.dupes.io_threads,
            filter=filter_spec,
        )

    def find_duplicates(self) -> None:
        """Start one cancellable native search for the current scope and options."""
        if self._busy or self._tree is None or self._scope is None:
            return
        tree, scope = self._tree, self._scope
        try:
            options = self._make_options()
        except (ValueError, OverflowError) as error:
            self.message.setText(_("Invalid duplicate search options: {error}").format(error=error))
            return
        self._last_options = options
        self._invalidate_results()
        self._submit(
            "search",
            lambda cancellation: self._run_native(tree, scope, options, cancellation=cancellation),
        )

    def _run_native(
        self,
        tree: api.Tree,
        scope: int,
        options: api.DupOptions,
        *,
        candidates: tuple[int, ...] | None = None,
        cancellation: Event,
    ) -> api.DupReport:
        if cancellation.is_set():
            raise InterruptedError(_("Duplicate operation cancelled."))
        if candidates is not None:
            options = replace(options, candidates=candidates, verify_bytes=True)
        job = api.start_find_duplicates(tree, scope, options)
        with self._state_lock:
            self._native_job = job
            if cancellation.is_set():
                job.cancel()
        try:
            while not job.wait(50):
                if cancellation.is_set():
                    job.cancel()
            result = job.take_result()
            if cancellation.is_set():
                raise InterruptedError(_("Duplicate operation cancelled."))
            return result
        finally:
            with self._state_lock:
                if self._native_job is job:
                    self._native_job = None

    def _submit(self, kind: str, work: Callable[[Event], object]) -> None:
        if self._busy:
            return
        self._busy = True
        cancellation = self._cancel_event = Event()
        self._action_started = False
        self.run_button.setEnabled(False)
        self.cancel_button.setEnabled(True)
        self.apply_rule.setEnabled(False)
        self.delete_button.setEnabled(False)
        self.results.setEnabled(False)
        self.min_size.setEnabled(False)
        self.algorithm.setEnabled(False)
        self.verify.setEnabled(False)
        self.query.setEnabled(False)
        self.rule.setEnabled(False)
        self.folder.setEnabled(False)
        self._progress_timer.start()
        task = _DupTask(self._owner, self._generation, kind)
        self._runner.submit(lambda: work(cancellation), task_id=task)

    def _update_progress(self) -> None:
        job = self._native_job
        if job is None:
            if self._action_started:
                self.message.setText(
                    _("Moving verified files to Trash… This step cannot be cancelled.")
                )
            return
        progress = job.progress()
        locale = QLocale()
        stage = {
            api.DupStage.COLLECT: _("Collecting candidates"),
            api.DupStage.SAMPLE: _("Comparing samples"),
            api.DupStage.HASH: _("Hashing files"),
            api.DupStage.VERIFY: _("Verifying matching bytes"),
            api.DupStage.DONE: _("Finishing"),
        }[progress.stage]
        counts = _("{processed} of {total}").format(
            processed=locale.toString(progress.processed), total=locale.toString(progress.total)
        )
        self.message.setText(_("{stage}: {counts}").format(stage=stage, counts=counts))

    def _finished(self, task: object, result: object) -> None:
        if not isinstance(task, _DupTask) or task.owner is not self._owner:
            return
        self._task_ended()
        if task.generation != self._generation:
            return
        if task.kind == "search" and isinstance(result, api.DupReport):
            if result.cancelled:
                self.message.setText(_("Duplicate search cancelled."))
            else:
                self._report = result
                self._groups = tuple(
                    sorted(
                        result.groups,
                        key=lambda group: group.size * (len(group.files) - 1),
                        reverse=True,
                    )
                )
                self._render_results()
                self.message.setText(
                    _("Duplicate groups: {groups}. You can free {wasted}.").format(
                        groups=QLocale().toString(len(self._groups)),
                        wasted=self._size(result.wasted_bytes),
                    )
                )
                self._sync_selection_controls()
        elif task.kind == "delete_preflight" and isinstance(result, _DeletePreflight):
            if self._verified_selections(result.report, result.candidates, result.selected):
                self._pending_plan = result
                self._confirm_delete(result)
            else:
                self.message.setText(
                    _("Verification found a changed group or keeper. Nothing was deleted.")
                )
        elif task.kind == "delete_execute" and isinstance(result, _DeleteResult):
            self._invalidate_results()
            details = [
                f"{_display_text(path)}: {_display_text(str(reason))}"
                for path, reason in result.blocked
            ]
            details.extend(
                f"{_display_text(issue.path)}: {_display_text(issue.message)}"
                for issue in result.failures
            )
            details.extend(_display_text(path) for path in result.skipped_mounts)
            if details:
                self.message.setText(
                    _("Moved {count} files. Some paths were blocked or skipped.\n{details}").format(
                        count=QLocale().toString(result.removed),
                        details="\n".join(details),
                    )
                )
            else:
                self.message.setText(
                    _(
                        "Moved {count} selected files to Trash. Find duplicates again to refresh."
                    ).format(count=QLocale().toString(result.removed))
                )

    def _failed(self, task: object, error: str) -> None:
        if not isinstance(task, _DupTask) or task.owner is not self._owner:
            return
        self._task_ended()
        if task.generation == self._generation:
            self.message.setText(
                _("Duplicate operation failed: {error}").format(error=_display_text(error))
            )

    def _task_ended(self) -> None:
        self._busy = False
        self._progress_timer.stop()
        self.cancel_button.setEnabled(False)
        self._cancel_event = None
        self._action_started = False
        self.run_button.setEnabled(self._tree is not None)
        self.results.setEnabled(self._tree is not None)
        self.min_size.setEnabled(True)
        self.algorithm.setEnabled(True)
        self.verify.setEnabled(True)
        self.query.setEnabled(True)
        self._sync_selection_controls()

    def _sync_selection_controls(self) -> None:
        """Offer keep rules and deletion only for the groups that are displayed now."""
        available = bool(self._groups) and not self._busy
        self.rule.setEnabled(available)
        self.apply_rule.setEnabled(available)
        self._rule_changed()
        self.delete_button.setEnabled(
            available and self._report is not None and bool(self._selected_ids())
        )

    def cancel(self) -> None:
        """Cancel native duplicate work without blocking the UI thread."""
        with self._state_lock:
            action_started = self._action_started
            if not action_started and self._cancel_event is not None:
                self._cancel_event.set()
            native_job = self._native_job
        if action_started:
            self.message.setText(
                _("Moving verified files to Trash… This step cannot be cancelled.")
            )
            self.cancel_button.setEnabled(False)
            return
        if native_job is not None:
            native_job.cancel()
        if self._busy:
            self._generation += 1
            self._pending_plan = None
            self.message.setText(_("Cancelling duplicate operation…"))

    def _render_results(self) -> None:
        self._updating_checks = True
        try:
            self.results.clear()
            self._group_items.clear()
            tree = self._tree
            if tree is None:
                return
            for group_index, group in enumerate(self._groups):
                wasted = group.size * max(0, len(group.files) - 1)
                parent = QTreeWidgetItem(
                    [
                        _("{count} files · {wasted} wasted").format(
                            count=QLocale().toString(len(group.files)),
                            wasted=self._size(wasted),
                        ),
                        _display_text(
                            api.format_size(
                                group.size, self._settings.units, self._settings.unit_style
                            )
                        ),
                    ]
                )
                parent.setData(0, Qt.ItemDataRole.UserRole, group_index)
                parent.setFlags(parent.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
                self.results.addTopLevelItem(parent)
                self._group_items[group_index] = parent
                for node in group.files:
                    child = QTreeWidgetItem(
                        [
                            _display_text(tree.path(node)),
                            _display_text(
                                api.format_size(
                                    group.size, self._settings.units, self._settings.unit_style
                                )
                            ),
                        ]
                    )
                    child.setFlags(child.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                    child.setCheckState(0, Qt.CheckState.Unchecked)
                    child.setData(0, Qt.ItemDataRole.UserRole, node)
                    child.setToolTip(0, _display_text(tree.path(node)))
                    parent.addChild(child)
                parent.setExpanded(True)
        finally:
            self._updating_checks = False

    def _selected_ids(self) -> tuple[int, ...]:
        selected: list[int] = []
        for group_index, _group in enumerate(self._groups):
            parent = self._group_items.get(group_index)
            if parent is not None:
                for index in range(parent.childCount()):
                    child = parent.child(index)
                    if child is None or child.checkState(0) != Qt.CheckState.Checked:
                        continue
                    node = child.data(0, Qt.ItemDataRole.UserRole)
                    if isinstance(node, int):
                        selected.append(node)
        return tuple(selected)

    def _item_changed(self, item: QTreeWidgetItem, column: int) -> None:
        parent = item.parent()
        if self._updating_checks or column != 0 or parent is None:
            return
        checked = sum(
            (child := parent.child(index)) is not None
            and child.checkState(0) == Qt.CheckState.Checked
            for index in range(parent.childCount())
        )
        if checked == parent.childCount():
            self._updating_checks = True
            item.setCheckState(0, Qt.CheckState.Unchecked)
            self._updating_checks = False
            self.message.setText(_("Keep at least one file in every duplicate group."))
        self.delete_button.setEnabled(bool(self._selected_ids()) and self._report is not None)

    def _rule_changed(self, *_args: object) -> None:
        folder_rule = self.rule.currentData() in (
            api.KeepRule.IN_FOLDER,
            api.KeepRule.NOT_IN_FOLDER,
        )
        self.folder.setEnabled(folder_rule and self.rule.isEnabled())

    def _choose_folder(self) -> None:
        selected = QFileDialog.getExistingDirectory(self, _("Choose folder to keep files from"))
        if selected:
            self.folder.setToolTip(_display_text(selected))
            self.folder.setProperty("selectedFolder", selected)

    def _apply_keep_rule(self) -> None:
        tree = self._tree
        if tree is None or not self._groups or self._busy:
            return
        rule = api.KeepRule(self.rule.currentData())
        folder_text = self.folder.property("selectedFolder")
        folder = Path(folder_text) if folder_text else None
        try:
            choices = [
                api.auto_select(group, rule, tree=tree, folder=folder) for group in self._groups
            ]
        except ValueError as error:
            self.message.setText(_("Keep rule could not be applied: {error}").format(error=error))
            return
        self._updating_checks = True
        try:
            for group_index, selected in enumerate(choices):
                parent = self._group_items[group_index]
                selected_ids = set(selected)
                for index in range(parent.childCount()):
                    child = parent.child(index)
                    if child is not None:
                        node = child.data(0, Qt.ItemDataRole.UserRole)
                        child.setCheckState(
                            0,
                            Qt.CheckState.Checked
                            if node in selected_ids
                            else Qt.CheckState.Unchecked,
                        )
        finally:
            self._updating_checks = False
        self.delete_button.setEnabled(bool(self._selected_ids()))
        self.message.setText(_("Keep rule applied. Review selected files before deleting."))

    def _delete_selected(self) -> None:
        tree, scope = self._tree, self._scope
        selected = self._selected_ids()
        if tree is None or scope is None or not selected or self._report is None or self._busy:
            return
        options = self._last_options
        if options is None:
            self.message.setText(_("Search options expired. The Trash action was cancelled."))
            return
        displayed = tuple(self._groups)
        self.message.setText(_("Preparing protected delete plan and verifying selected groups…"))
        self._submit(
            "delete_preflight",
            lambda cancellation: self._prepare_delete(
                tree, scope, selected, displayed, options, cancellation
            ),
        )

    def _prepare_delete(  # noqa: PLR0913, PLR0917
        self,
        tree: api.Tree,
        scope: int,
        selected: tuple[int, ...],
        displayed: tuple[api.DupGroup, ...],
        options: api.DupOptions,
        cancellation: Event,
    ) -> _DeletePreflight:
        if cancellation.is_set():
            raise InterruptedError(_("Duplicate operation cancelled."))
        plan = actions.plan_delete(tree, selected, actions.DeleteMode.TRASH)
        eligible = {item.node for item in plan.items}
        if eligible != set(selected) or plan.blocked:
            reasons = "; ".join(f"{path}: {reason.value}" for path, reason in plan.blocked)
            raise ValueError(
                _("Protected delete plan blocked selected paths: {reasons}").format(
                    reasons=reasons or _("plan did not include every selected path")
                )
            )
        candidates = self._verification_candidates(displayed, selected)
        report = self._run_native(
            tree, scope, options, candidates=candidates, cancellation=cancellation
        )
        return _DeletePreflight(plan, report, candidates, selected)

    @staticmethod
    def _verification_candidates(
        displayed: tuple[api.DupGroup, ...], selected: tuple[int, ...]
    ) -> tuple[int, ...]:
        chosen = set(selected)
        members: list[int] = []
        for group in displayed:
            if chosen.intersection(group.files):
                members.extend(group.files)
        return tuple(dict.fromkeys(members))

    def _verified_selections(
        self, report: api.DupReport, candidates: tuple[int, ...], selected_ids: tuple[int, ...]
    ) -> bool:
        if report.cancelled or self._selected_ids() != selected_ids:
            return False
        return (
            bool(selected_ids)
            and set(selected_ids).issubset(candidates)
            and self._verified_members(report, tuple(self._groups), selected_ids)
        )

    @staticmethod
    def _plan_matches_selection(plan: actions.DeletePlan, selected_ids: tuple[int, ...]) -> bool:
        planned = tuple(item.node for item in plan.items)
        return (
            not plan.blocked
            and len(planned) == len(selected_ids)
            and set(planned) == set(selected_ids)
        )

    def _confirm_delete(self, result: _DeletePreflight) -> None:
        plan = result.plan
        if (
            self._selected_ids() != result.selected
            or not self._plan_matches_selection(plan, result.selected)
            or result is not self._pending_plan
        ):
            self._pending_plan = None
            self.message.setText(_("The selected files changed. The Trash action was cancelled."))
            return
        listing = "\n".join(_display_text(item.path) for item in plan.items[:_CONFIRM_PATH_LIMIT])
        if len(plan.items) > _CONFIRM_PATH_LIMIT:
            listing += "\n" + _("…and {count} more paths").format(
                count=len(plan.items) - _CONFIRM_PATH_LIMIT
            )
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setWindowTitle(_("Move duplicates to Trash?"))
        instruction = _(
            "Verified duplicates will be moved to Trash. Review the protected plan paths below."
        )
        box.setText(f"{instruction}\n\n{listing}")
        yes = box.addButton(_("Move to Trash"), QMessageBox.ButtonRole.DestructiveRole)
        no = box.addButton(_("No"), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(no)
        box.exec()
        if box.clickedButton() is not yes:
            self._pending_plan = None
            self.message.setText(_("Cancelled before moving files to Trash."))
            return
        if (
            self._pending_plan is not result
            or self._selected_ids() != result.selected
            or not self._plan_matches_selection(plan, result.selected)
            or self._tree is None
            or self._scope is None
        ):
            self.message.setText(_("The scan changed. The Trash action was cancelled."))
            return
        tree, scope = self._tree, self._scope
        displayed = tuple(self._groups)
        selected = result.selected
        options = self._last_options
        if options is None:
            self.message.setText(_("Search options expired. The Trash action was cancelled."))
            return
        self._submit(
            "delete_execute",
            lambda cancellation: self._reverify_and_delete(
                tree, scope, result, selected, displayed, options, cancellation
            ),
        )
        self.message.setText(_("Rechecking verified groups before moving files to Trash…"))

    def _reverify_and_delete(  # noqa: PLR0913, PLR0917
        self,
        tree: api.Tree,
        scope: int,
        preflight: _DeletePreflight,
        selected: tuple[int, ...],
        displayed: tuple[api.DupGroup, ...],
        options: api.DupOptions,
        cancellation: Event,
    ) -> _DeleteResult:
        if not self._plan_matches_selection(preflight.plan, selected):
            raise ValueError(_("The protected plan no longer matches the selected files."))
        report = self._run_native(
            tree, scope, options, candidates=preflight.candidates, cancellation=cancellation
        )
        if not self._verified_members(report, displayed, selected):
            raise ValueError(
                _("Verification changed after confirmation. The Trash action was cancelled.")
            )
        if not self._plan_matches_selection(preflight.plan, selected):
            raise ValueError(_("The protected plan no longer matches the selected files."))
        with self._state_lock:
            if cancellation.is_set():
                raise InterruptedError(_("Duplicate operation cancelled."))
            self._action_started = True
        result = actions.execute_delete(
            preflight.plan,
            preflight.plan.confirm_token,
            dry_run=False,
        )
        return _DeleteResult(
            result.removed_files, result.blocked, result.failures, result.skipped_mounts
        )

    @staticmethod
    def _verified_members(
        report: api.DupReport,
        displayed: tuple[api.DupGroup, ...],
        selected: tuple[int, ...],
    ) -> bool:
        if report.cancelled or not selected:
            return False
        verified_group_by_node = {
            node: index for index, group in enumerate(report.groups) for node in group.files
        }
        chosen = set(selected)
        unverified = chosen.copy()
        for original in displayed:
            original_members = set(original.files)
            affected = chosen.intersection(original_members)
            if not affected:
                continue
            verified_keeper_groups = {
                verified_group_by_node[node]
                for node in original_members - chosen
                if node in verified_group_by_node
            }
            for node in affected:
                verified_group = verified_group_by_node.get(node)
                if verified_group is None or verified_group not in verified_keeper_groups:
                    return False
            unverified.difference_update(affected)
        return not unverified

    def _activate(self, item: QTreeWidgetItem, _column: int) -> None:
        tree = self._tree
        if tree is None or item.parent() is None:
            return
        node = item.data(0, Qt.ItemDataRole.UserRole)
        if isinstance(node, int):
            self.nodeSelected.emit(tree, node)

    def focused_selection(self) -> tuple[api.Tree | None, tuple[int, ...]]:
        """Return the files that keyboard file actions apply to."""
        items = self.results.selectedItems() if self.results.hasFocus() else []
        return self._tree, self._item_nodes(items)

    @staticmethod
    def _item_nodes(items: Sequence[QTreeWidgetItem]) -> tuple[int, ...]:
        """Skip group headings, which do not represent one file."""
        return tuple(
            node
            for item in items
            if item.parent() is not None
            and isinstance(node := item.data(0, Qt.ItemDataRole.UserRole), int)
        )

    def _context_menu(self, point: QPoint) -> None:
        tree = self._tree
        keyboard = point.x() < 0
        target = self.results.currentItem() if keyboard else self.results.itemAt(point)
        if tree is None or target is None or target.parent() is None:
            return
        items = self.results.selectedItems() if target.isSelected() else (target,)
        nodes = self._item_nodes(items)
        if nodes:
            origin = self.results.visualItemRect(target).center() if keyboard else point
            self.contextMenuRequested.emit(tree, nodes, self.results.viewport().mapToGlobal(origin))

    def deletion_verifier(self, tree: api.Tree, selected: tuple[int, ...]) -> Callable[[], None]:
        """Capture the affected groups for a context menu's native delete plan."""
        scope, options, displayed = self._scope, self._last_options, self._groups
        if tree is not self._tree or scope is None or options is None or self._report is None:
            raise ValueError(_("Find duplicates again before deleting these files."))
        candidates = self._verification_candidates(displayed, selected)
        verification = replace(options, candidates=candidates, verify_bytes=True)

        def verify() -> None:
            report = api.start_find_duplicates(tree, scope, verification).take_result()
            if not DuplicatesTab._verified_members(report, displayed, selected):
                raise ValueError(
                    _("Verification found a changed group or keeper. Nothing was deleted.")
                )

        return verify
