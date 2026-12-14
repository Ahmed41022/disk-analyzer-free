"""Poll public native scan handles while startup and result collection run off the GUI thread."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from time import monotonic
from typing import Literal, cast
from weakref import ReferenceType, ref

from PySide6.QtCore import QObject, Qt, QTimer, Signal, Slot

from dafree import api
from dafree.api import Backend, ScanHandle, ScanRequest, ScanResult, Tree, start_scan
from dafree.api.actions import capture_path_nofollow
from dafree.gui import _display_text
from dafree.gui.controllers.task_runner import TaskRunner
from dafree.i18n import _

_POLL_MS = 250
_PARTIAL_TICKS = 4
_PARTIAL_SECONDS = 1.0


@dataclass(frozen=True)
class _Job:
    owner: object
    generation: int
    stage: Literal["start", "result", "refresh_start", "refresh_result", "refresh_replace"]


class ScanController(QObject):
    """Own one scan, emitting copied progress and shared trees on the Qt thread."""

    started = Signal(object)
    progressChanged = Signal(object)
    issuesAdded = Signal(list)
    noticeReceived = Signal(object)
    partialTreeReady = Signal(object)
    finished = Signal(object)
    failed = Signal(str)
    refreshed = Signal(object, object, object)
    refreshFailed = Signal(str)

    def __init__(
        self,
        parent: QObject | None = None,
        *,
        runner: TaskRunner | None = None,
        backend: Backend | None = None,
    ) -> None:
        """Use an owned runner by default; inject shared runners or native test backends."""
        super().__init__(parent)
        self._runner = runner if runner is not None else TaskRunner(self)
        self._backend = backend
        self._runner.finished.connect(self._job_finished)
        self._runner.failed.connect(self._job_failed)
        self._owner = object()
        self._generation = 0
        self._handle: ScanHandle | None = None
        self._completed_tree_ref: ReferenceType[Tree] | None = None
        self._running = False
        self._refreshing = False
        self._refresh_source: Tree | None = None
        self._refresh_node: int | None = None
        self._refresh_path: str | None = None
        self._refresh_restore_ids: tuple[int, ...] = ()
        self._paused = False
        self._cancel_requested = False
        self._finishing = False
        self._polling = False
        self._error: str | None = None
        self._ticks = 0
        self._last_partial = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(_POLL_MS)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._poll)

    @property
    def running(self) -> bool:
        """True while a full scan or refresh owns the controller."""
        return self._running or self._refreshing

    @property
    def _completed_tree(self) -> Tree | None:
        """Observe the displayed tree without extending its native lifetime."""
        return self._completed_tree_ref() if self._completed_tree_ref is not None else None

    @_completed_tree.setter
    def _completed_tree(self, tree: Tree | None) -> None:
        self._completed_tree_ref = ref(tree) if tree is not None else None

    @property
    def refreshing(self) -> bool:
        """True from refresh startup through replacement delivery or failure cleanup."""
        return self._refreshing

    def start(self, req: ScanRequest) -> None:
        """Snapshot a request and start asynchronously; concurrent starts are rejected."""
        if self.running:
            raise RuntimeError(_("A scan is already running."))
        request = deepcopy(req)
        self._generation += 1
        self._running = True
        self._completed_tree = None
        self._refreshing = False
        self._paused = self._cancel_requested = self._finishing = False
        self._error = None
        self._ticks = 0
        self._last_partial = monotonic()
        job = _Job(self._owner, self._generation, "start")
        self.started.emit(req)
        # Native startup validates roots/volumes and can block on network filesystems.
        self._runner.submit(lambda: start_scan(request, backend=self._backend), task_id=job)

    def pause(self) -> None:
        """Pause between native reads, including a pause requested during startup."""
        if self.running and not self._cancel_requested and not self._finishing:
            self._paused = True
            if self._handle is not None:
                self._handle.pause()

    def resume(self) -> None:
        """Resume dispatch or clear a pause that was requested before the handle arrived."""
        if self.running and not self._cancel_requested and not self._finishing:
            self._paused = False
            if self._handle is not None:
                self._handle.resume()

    def cancel(self) -> None:
        """Request a partial result without blocking the GUI or stopping completion polling."""
        if self.running:
            self._cancel_requested = True
            if self._handle is not None:
                self._handle.cancel()

    def refresh(self, tree: Tree, node: int, *, restore_ids: Sequence[int] = ()) -> None:
        """Rescan one complete live directory and replace it without publishing partial data."""
        if self.running:
            raise RuntimeError(_("A scan is already running."))
        try:
            path, request = self._refresh_request(tree, node)
        except Exception as error:
            self.refreshFailed.emit(_display_text(str(error)))
            return

        self._generation += 1
        self._refreshing = True
        self._refresh_source = tree
        self._refresh_node = node
        self._refresh_path = path
        self._refresh_restore_ids = tuple(restore_ids)
        self._cancel_requested = self._paused = self._finishing = False
        self._error = None
        self._ticks = 0
        self._last_partial = monotonic()
        job = _Job(self._owner, self._generation, "refresh_start")
        self._runner.submit(lambda: self._start_refresh_scan(request, path), task_id=job)

    def _start_refresh_scan(self, request: ScanRequest, path: str) -> ScanHandle:
        """Recheck the directory without following links, then start on the worker."""
        capture = capture_path_nofollow(Path(path), "")
        if capture.crossed_mount or capture.entry.kind is not api.EntryKind.DIR:
            raise ValueError(_("The selected path is no longer an ordinary folder."))
        return start_scan(request, backend=self._backend)

    def _refresh_request(self, tree: Tree, node: int) -> tuple[str, ScanRequest]:
        """Validate the current completed tree and copy its scan policy for one folder."""
        if tree.is_snapshot:
            raise ValueError(_("Snapshots cannot be refreshed."))
        if tree is not self._completed_tree:
            raise ValueError(_("The scan changed. Refresh the current completed scan."))
        meta = tree.meta()
        if meta.cancelled:
            raise ValueError(_("An incomplete scan cannot be refreshed."))
        try:
            info = tree.node(node)
            path = tree.path(node)
        except (IndexError, ValueError) as error:
            raise ValueError(_("The selected folder is no longer available.")) from error
        invalid = (
            api.NodeFlags.SYNTHETIC
            | api.NodeFlags.MOUNT_POINT
            | api.NodeFlags.SYMLINK
            | api.NodeFlags.REPARSE
            | api.NodeFlags.EXCLUDED
        )
        if not info.flags & api.NodeFlags.DIR or info.flags & invalid:
            raise ValueError(_("Select a complete, ordinary folder to refresh."))
        request = deepcopy(meta.options)
        request.targets = [Path(path)]
        # MFT is a volume-root strategy; AUTO lets a selected subfolder use walk mode.
        if request.mode is api.ScanMode.MFT:
            request.mode = api.ScanMode.AUTO
        return path, request

    def _owns(self, job: object) -> bool:
        return (
            isinstance(job, _Job)
            and job.owner is self._owner
            and job.generation == self._generation
        )

    def _drain(self, handle: ScanHandle, *, publish: bool = True) -> None:
        issues = handle.drain_issues(1000)
        if issues and publish:
            self.issuesAdded.emit(issues)
        for notice in handle.drain_notices():
            if publish:
                self.noticeReceived.emit(notice)

    @Slot()
    def _poll(self) -> None:
        handle = self._handle
        if handle is None or self._finishing or self._polling:
            return
        self._polling = True
        try:
            if self._refreshing:
                handle.progress()
                self._drain(handle, publish=False)
            else:
                self.progressChanged.emit(handle.progress())
                self._drain(handle)
            self._ticks += 1
            now = monotonic()
            if (
                not self._refreshing
                and self._ticks % _PARTIAL_TICKS == 0
                and now - self._last_partial >= _PARTIAL_SECONDS
            ):
                self._last_partial = now
                tree = handle.partial_tree()
                if tree is not None:
                    self.partialTreeReady.emit(tree)
            if handle.wait(0):
                self._collect(handle)
        except Exception as error:
            # Cancel and consume in a worker before releasing an active handle:
            # its native destructor joins threads and must not run on the GUI path.
            self._error = _display_text(str(error))
            handle.cancel()
            self._collect(handle)
        finally:
            self._polling = False

    def _collect(self, handle: ScanHandle) -> None:
        if self._finishing:
            return
        self._finishing = True
        self._timer.stop()

        def result() -> ScanResult:
            while not handle.wait(_POLL_MS):
                pass
            return handle.take_result()

        stage: Literal["result", "refresh_result"] = (
            "refresh_result" if self._refreshing else "result"
        )
        self._runner.submit(result, task_id=_Job(self._owner, self._generation, stage))

    @Slot(object, object)
    def _job_finished(self, task_id: object, value: object) -> None:
        if not self._owns(task_id):
            return
        job = cast(_Job, task_id)
        if job.stage in ("start", "refresh_start"):
            self._start_handle(cast(ScanHandle, value))
            return
        if job.stage == "refresh_replace":
            self._finish_refresh_replace(value)
            return
        if job.stage == "refresh_result":
            self._finish_refresh_result(cast(ScanResult, value))
            return
        self._finish_scan_result(cast(ScanResult, value))

    def _start_handle(self, handle: ScanHandle) -> None:
        self._handle = handle
        if self._cancel_requested:
            handle.cancel()
        elif self._paused:
            handle.pause()
        self._timer.start()

    def _finish_refresh_replace(self, value: object) -> None:
        if self._cancel_requested:
            self._fail_refresh(_("Refresh cancelled."))
            return
        source = self._refresh_source
        if source is None or source is not self._completed_tree:
            self._fail_refresh(_("The scan changed before the refresh could be applied."))
            return
        try:
            tree, remap = cast(tuple[Tree, dict[int, int]], value)
        except (TypeError, ValueError) as error:
            message = _("Could not apply the refreshed folder: {error}").format(
                error=_display_text(str(error))
            )
            self._fail_refresh(message)
            return
        self._completed_tree = tree
        self._clear_refresh()
        self.refreshed.emit(source, tree, remap)

    def _finish_refresh_result(self, result: ScanResult) -> None:
        active = self._handle
        if self._error is not None:
            self._fail_refresh(self._error)
            return
        if active is not None:
            try:
                active.progress()
                self._drain(active, publish=False)
            except Exception as error:
                self._fail_refresh(_display_text(str(error)))
                return
        self._handle = None
        if self._cancel_requested or result.summary.cancelled or result.tree.meta().cancelled:
            self._fail_refresh(_("Refresh cancelled."))
            return
        source, node, path = self._refresh_source, self._refresh_node, self._refresh_path
        if source is None or node is None or path is None or source is not self._completed_tree:
            self._fail_refresh(_("The scan changed before the refresh could be applied."))
            return
        try:
            fresh_root = self._validate_refreshed_tree(result.tree, path)
        except Exception as error:
            self._fail_refresh(_display_text(str(error)))
            return
        restore_ids = self._refresh_restore_ids
        replace_job = _Job(self._owner, self._generation, "refresh_replace")
        self._runner.submit(
            lambda: source.replace_subtree(node, result.tree, fresh_root, restore_ids=restore_ids),
            task_id=replace_job,
        )

    def _finish_scan_result(self, result: ScanResult) -> None:
        active = self._handle
        if self._error is not None:
            self._fail(self._error)
            return
        if active is not None:
            try:
                self.progressChanged.emit(active.progress())
                self._drain(active)
            except Exception as error:
                self._fail(_display_text(str(error)))
                return
        self._handle = None
        self._running = False
        if not result.summary.cancelled and not result.tree.meta().cancelled:
            self._completed_tree = result.tree
        self.finished.emit(result)

    @Slot(object, str)
    def _job_failed(self, task_id: object, message: str) -> None:
        if self._owns(task_id):
            job = cast(_Job, task_id)
            error = self._error if self._error is not None else message
            if job.stage.startswith("refresh_"):
                self._fail_refresh(error)
            else:
                self._fail(error)

    def _fail(self, message: str) -> None:
        self._timer.stop()
        self._handle = None
        self._running = False
        logging.getLogger(__name__).error("Scan failed: %s", message)
        self.failed.emit(_display_text(message))

    def _validate_refreshed_tree(self, tree: Tree, expected_path: str) -> int:
        """Require a complete single-directory result that matches the requested path."""
        meta = tree.meta()
        if tree.is_snapshot or meta.cancelled:
            raise ValueError(_("The refreshed folder scan was incomplete."))
        roots = tree.roots()
        if len(roots) != 1:
            raise ValueError(_("The refreshed folder scan returned an invalid root."))
        root = roots[0]
        info = tree.node(root)
        invalid = (
            api.NodeFlags.SYMLINK
            | api.NodeFlags.REPARSE
            | api.NodeFlags.SYNTHETIC
            | api.NodeFlags.MOUNT_POINT
            | api.NodeFlags.ACCESS_DENIED
            | api.NodeFlags.PARTIAL
            | api.NodeFlags.EXCLUDED
            | api.NodeFlags.ERROR
        )
        if not info.flags & api.NodeFlags.DIR or info.flags & invalid:
            raise ValueError(_("The refreshed folder scan was incomplete."))
        current_path = tree.path(root)
        if Path(current_path) != Path(expected_path):
            raise ValueError(_("The refreshed folder no longer matches the selected path."))
        return root

    def _fail_refresh(self, message: str) -> None:
        """Release refresh state while retaining the completed source tree."""
        self._timer.stop()
        self._handle = None
        self._clear_refresh()
        logging.getLogger(__name__).info("Folder refresh did not complete: %s", message)
        self.refreshFailed.emit(_display_text(message))

    def _clear_refresh(self) -> None:
        self._refreshing = False
        self._refresh_source = None
        self._refresh_node = None
        self._refresh_path = None
        self._refresh_restore_ids = ()
        self._cancel_requested = self._paused = self._finishing = False
        self._error = None
