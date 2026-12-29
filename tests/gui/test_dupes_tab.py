"""Completed-scan duplicate controls, keep rules, and deletion verification guards."""

from pathlib import Path
from threading import Event
from types import SimpleNamespace

import pytest
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QMessageBox
from pytestqt.qtbot import QtBot

from dafree import actions, api
from dafree.api.testing import MockEntry, MockSpec, make_mock_backend
from dafree.gui.controllers.task_runner import TaskRunner
from dafree.gui.main_window import MainWindow
from dafree.gui.views.dupes_tab import DuplicatesTab, _DeletePreflight
from dafree.settings import Settings


def _tree(root: Path) -> tuple[api.Tree, tuple[int, int]]:
    old = root / "old.bin"
    new = root / "new.bin"
    entries = [
        MockEntry(root, api.EntryKind.DIR),
        MockEntry(old, size=4, mtime=100),
        MockEntry(new, size=4, mtime=200),
    ]
    tree = api.scan(api.ScanRequest([root]), backend=make_mock_backend(MockSpec(entries))).tree
    old_id, new_id = tree.find_path(old), tree.find_path(new)
    assert old_id is not None and new_id is not None
    return tree, (old_id, new_id)


def _group(nodes: tuple[int, ...]) -> api.DupGroup:
    return api.DupGroup(4, bytes(32), nodes)


def test_duplicates_tab_requires_completed_live_scan(qtbot: QtBot, tmp_path: Path) -> None:
    tree, _ = _tree(tmp_path)
    window = MainWindow(volume_provider=lambda: [])

    def close(widget: MainWindow) -> None:
        widget.close()
        qtbot.waitUntil(lambda: not widget.runner.busy, timeout=5000)

    qtbot.addWidget(window, before_close_func=close)
    index = window._tab_keys.index("duplicates")
    assert not window.tabs.isTabEnabled(index)
    window._tree_ready(tree)
    assert not window.tabs.isTabEnabled(index)
    window._completed_tree = tree
    window._tree_ready(tree)
    assert window.tabs.isTabEnabled(index)
    window.show_tab("duplicates")
    assert isinstance(window._pages["duplicates"], DuplicatesTab)
    assert window._pages["duplicates"].tree is tree


def test_auto_select_oldest_keeps_one_per_group(qtbot: QtBot, tmp_path: Path) -> None:
    tree, nodes = _tree(tmp_path)
    runner = TaskRunner()
    tab = DuplicatesTab(Settings(), runner)
    qtbot.addWidget(tab)
    tab._tree = tree
    tab._groups = (_group(nodes),)
    tab._render_results()
    tab.rule.setCurrentIndex(tab.rule.findData(api.KeepRule.OLDEST))

    tab._apply_keep_rule()

    parent = tab.results.topLevelItem(0)
    states = {
        parent.child(index).data(0, Qt.ItemDataRole.UserRole): parent.child(index).checkState(0)
        for index in range(parent.childCount())
    }
    assert states[nodes[0]] == Qt.CheckState.Unchecked
    assert states[nodes[1]] == Qt.CheckState.Checked


def test_cannot_check_every_member(qtbot: QtBot, tmp_path: Path) -> None:
    tree, nodes = _tree(tmp_path)
    runner = TaskRunner()
    tab = DuplicatesTab(Settings(), runner)
    qtbot.addWidget(tab)
    tab._tree = tree
    tab._groups = (_group(nodes),)
    tab._render_results()
    parent = tab.results.topLevelItem(0)

    parent.child(0).setCheckState(0, Qt.CheckState.Checked)
    parent.child(1).setCheckState(0, Qt.CheckState.Checked)

    assert (
        sum(
            parent.child(index).checkState(0) == Qt.CheckState.Checked
            for index in range(parent.childCount())
        )
        == 1
    )


def test_changed_keeper_refuses_every_selection(qtbot: QtBot, tmp_path: Path) -> None:
    _tree_data, nodes = _tree(tmp_path)
    original = (_group((*nodes, 99)),)
    verification = api.DupReport(
        groups=(_group((nodes[0], 99)), _group((nodes[1],))),
        hardlink_groups=(),
        wasted_bytes=4,
        files_hashed=3,
        bytes_read=12,
        skipped=(),
        cancelled=False,
    )

    assert not DuplicatesTab._verified_members(verification, original, nodes)


def test_search_reports_native_progress_and_cancels(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cancelled = Event()

    class SearchJob:
        def progress(self) -> api.DupProgress:
            return api.DupProgress(api.DupStage.HASH, 1, 2, 1, 16)

        def wait(self, timeout_ms: int) -> bool:
            return cancelled.wait(timeout_ms / 1_000)

        def cancel(self) -> None:
            cancelled.set()

        def take_result(self) -> api.DupReport:
            return api.DupReport((), (), 0, 1, 16, (), cancelled=True)

    monkeypatch.setattr(api, "start_find_duplicates", lambda *args: SearchJob())
    tree, _ = _tree(tmp_path)
    runner = TaskRunner()
    tab = DuplicatesTab(Settings(), runner)
    qtbot.addWidget(tab, before_close_func=lambda _widget: cancelled.set())
    tab.set_tree(tree)
    tab.run_button.click()
    qtbot.waitUntil(lambda: "Hashing files" in tab.message.text(), timeout=5000)
    tab.cancel_button.click()
    qtbot.waitUntil(lambda: not runner.busy, timeout=5000)
    assert cancelled.is_set()
    assert tab.results.topLevelItemCount() == 0
    assert tab.run_button.isEnabled()


def test_changed_checked_rows_cannot_verify_or_execute_old_plan(
    qtbot: QtBot, tmp_path: Path
) -> None:
    tree, nodes = _tree(tmp_path)
    runner = TaskRunner()
    tab = DuplicatesTab(Settings(), runner)
    qtbot.addWidget(tab)
    tab._tree = tree
    tab._groups = (_group(nodes),)
    tab._render_results()
    report = api.DupReport((_group(nodes),), (), 4, 2, 8, (), False)
    parent = tab.results.topLevelItem(0)
    parent.child(0).setCheckState(0, Qt.CheckState.Checked)
    frozen_selection = (nodes[0],)
    parent.child(0).setCheckState(0, Qt.CheckState.Unchecked)
    parent.child(1).setCheckState(0, Qt.CheckState.Checked)

    assert not tab._verified_selections(report, nodes, frozen_selection)

    plan = SimpleNamespace(
        items=(SimpleNamespace(node=nodes[0]),),
        blocked=(),
    )
    preflight = _DeletePreflight(plan, report, nodes, frozen_selection)  # type: ignore[arg-type]
    tab._pending_plan = preflight
    tab._confirm_delete(preflight)

    assert "changed" in tab.message.text().lower()
    assert not tab._busy


@pytest.mark.parametrize("keeper_changed", [False, True])
def test_confirmed_trash_uses_original_plan_after_verifying_keeper(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, keeper_changed: bool
) -> None:
    keeper = tmp_path / "keeper.bin"
    selected_path = tmp_path / "selected.bin"
    payload = b"same content for duplicate verification"
    keeper.write_bytes(payload)
    selected_path.write_bytes(payload)
    tree = api.scan(api.ScanRequest([tmp_path])).tree
    selected_id = tree.find_path(selected_path)
    assert selected_id is not None

    runner = TaskRunner()
    tab = DuplicatesTab(Settings(), runner)
    qtbot.addWidget(tab)
    tab.set_tree(tree)
    tab.min_size.setText("1B")
    tab.run_button.click()
    qtbot.waitUntil(lambda: tab.results.topLevelItemCount() == 1, timeout=5000)
    parent = tab.results.topLevelItem(0)
    for index in range(parent.childCount()):
        if parent.child(index).data(0, Qt.ItemDataRole.UserRole) == selected_id:
            parent.child(index).setCheckState(0, Qt.CheckState.Checked)
    selected = (selected_id,)
    assert tab._selected_ids() == selected

    plans: list[actions.DeletePlan] = []
    execute_calls: list[tuple[actions.DeletePlan, str, bool]] = []
    original_plan_delete, original_exec = actions.plan_delete, QMessageBox.exec

    def record_plan(
        live: api.Tree, nodes: tuple[int, ...], mode: actions.DeleteMode
    ) -> actions.DeletePlan:
        plan = original_plan_delete(live, nodes, mode)
        plans.append(plan)
        return plan

    def record_execution(
        plan: actions.DeletePlan, token: str, *, dry_run: bool
    ) -> actions.ActionReport:
        execute_calls.append((plan, token, dry_run))
        return actions.ActionReport(dry_run, plan.mode, plan.items, (), 1, 0, len(payload), (), ())

    def accept_confirmation(box: QMessageBox) -> int:
        assert box.defaultButton().text() == "No"
        assert selected_path.name in box.text()
        assert keeper.name not in box.text()
        if keeper_changed:
            keeper.write_bytes(b"keeper changed after the selection was reviewed")
        confirm = next(
            button
            for button in box.buttons()
            if box.buttonRole(button) is QMessageBox.ButtonRole.DestructiveRole
        )
        QTimer.singleShot(0, confirm.click)
        return original_exec(box)

    monkeypatch.setattr(actions, "plan_delete", record_plan)
    monkeypatch.setattr(actions, "execute_delete", record_execution)
    monkeypatch.setattr(QMessageBox, "exec", accept_confirmation)
    tab.delete_button.click()

    if keeper_changed:
        qtbot.waitUntil(lambda: "Verification changed" in tab.message.text(), timeout=10000)
        assert execute_calls == []
    else:
        qtbot.waitUntil(lambda: "Moved 1 selected file" in tab.message.text(), timeout=10000)
        [plan] = plans
        assert execute_calls == [(plan, plan.confirm_token, False)]
        assert plan.mode is actions.DeleteMode.TRASH
        assert tab.results.topLevelItemCount() == 0
    assert selected_path.read_bytes() == payload


def test_keep_rules_are_available_after_a_search(qtbot: QtBot, tmp_path: Path) -> None:
    """The first search that finds groups enables the rules, and a new scope disables them."""
    for name in ("first", "second"):
        (tmp_path / name).write_bytes(b"identical content")
    tree = api.scan(api.ScanRequest([tmp_path])).tree
    runner = TaskRunner()
    tab = DuplicatesTab(Settings(), runner)
    qtbot.addWidget(tab)
    controls = (tab.rule, tab.apply_rule)
    assert not any(control.isEnabled() for control in controls)
    tab.set_tree(tree)
    tab.min_size.setText("1B")

    tab.run_button.click()
    qtbot.waitUntil(lambda: tab.results.topLevelItemCount() == 1, timeout=5000)
    assert all(control.isEnabled() for control in controls)
    assert not tab.folder.isEnabled()
    tab.rule.setCurrentIndex(tab.rule.findData(api.KeepRule.IN_FOLDER))
    assert tab.folder.isEnabled()
    tab.rule.setCurrentIndex(tab.rule.findData(api.KeepRule.OLDEST))
    tab.apply_rule.click()
    assert len(tab._selected_ids()) == 1
    assert tab.delete_button.isEnabled()

    tab._set_scope(0)
    assert not any(control.isEnabled() for control in (*controls, tab.folder, tab.delete_button))
