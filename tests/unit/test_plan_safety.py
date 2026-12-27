"""Refuse every request that could reach files other than the ones the user reviewed."""

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest

from dafree.actions import (
    BlockReason,
    DeleteMode,
    ProtectedPaths,
    execute_delete,
    execute_move,
    plan_delete,
    plan_move,
)
from dafree.actions import plan as plan_module
from dafree.actions.delete import ActionProgress, _blocked_reason
from dafree.actions.plan import PlanRegistry
from dafree.actions.protect import _normalise
from dafree.api import ScanRequest, Tree, scan
from dafree.api.actions import PathCapture, Removal, capture_path_nofollow
from dafree.api.types import EntryKind, NodeFlags, NodeInfo, ScanMeta, ScanModeUsed


class _View:
    """A real scan whose reported metadata a test can falsify."""

    def __init__(self, tree: Tree) -> None:
        self.tree = tree
        self.is_snapshot = False
        self.paths: dict[int, str] = {}
        self.flags: dict[int, NodeFlags] = {}
        self.targets: list[int] | None = None
        self.mode: ScanModeUsed | None = None

    def roots(self) -> list[int]:
        return self.tree.roots() if self.targets is None else self.targets

    def node(self, node_id: int) -> NodeInfo:
        info = self.tree.node(node_id)
        return replace(info, flags=info.flags | self.flags.get(node_id, NodeFlags(0)))

    def path(self, node_id: int) -> str:
        return self.paths.get(node_id, self.tree.path(node_id))

    def meta(self) -> ScanMeta:
        meta = self.tree.meta()
        return meta if self.mode is None else replace(meta, mode=self.mode)

    def id(self, path: Path) -> int:
        node = self.tree.find_path(path)
        assert node is not None
        return node


@pytest.fixture
def scanned(tmp_path: Path) -> tuple[Path, _View, ProtectedPaths]:
    base = tmp_path.resolve()
    folder = base / "scan" / "folder"
    folder.mkdir(parents=True)
    (folder / "file.txt").write_bytes(b"data")
    policy = ProtectedPaths.system_default(home=base / "home", install_dir=base / "app")
    return folder, _View(scan(ScanRequest([base / "scan"], threads=1)).tree), policy


def _reason(view: _View, path: Path, policy: ProtectedPaths) -> BlockReason:
    plan = plan_delete(view, [view.id(path)], DeleteMode.PERMANENT, policy, registry=PlanRegistry())
    assert not plan.items
    ((_, reason),) = plan.blocked
    return reason


@pytest.mark.parametrize(
    ("platform", "path"),
    [
        ("win32", ""),
        ("linux", "/data/\0/file"),
        ("win32", r"\\.\PhysicalDrive0"),
        ("win32", r"\\?\GLOBALROOT\Device"),
        ("win32", r"folder\file"),
        ("win32", "C:file"),
        ("linux", "folder/file"),
        ("darwin", "../file"),
    ],
)
def test_ambiguous_paths_are_rejected(platform: str, path: str) -> None:
    """Device names, drive-relative paths and NUL could name something unexpected."""
    with pytest.raises(ValueError, match="action"):
        _normalise(path, platform)


def test_long_network_paths_match_their_short_form() -> None:
    long, short = r"\\?\UNC\Server\Share\Folder", r"\\server\share\folder"
    assert _normalise(long, "win32") == _normalise(short, "win32")


def test_paths_that_cannot_be_checked_are_outside(
    scanned: tuple[Path, _View, ProtectedPaths],
) -> None:
    folder, view, policy = scanned
    file = folder / "file.txt"
    view.paths[view.id(file)] = "relative.txt"
    assert _reason(view, file, policy) is BlockReason.OUTSIDE_SCAN_ROOTS


def test_items_above_the_scan_target_are_outside(
    scanned: tuple[Path, _View, ProtectedPaths],
) -> None:
    folder, view, policy = scanned
    view.targets = [view.id(folder / "file.txt")]
    assert _reason(view, folder, policy) is BlockReason.OUTSIDE_SCAN_ROOTS


@pytest.mark.parametrize("flag", [NodeFlags.SYMLINK, NodeFlags.REPARSE])
def test_items_behind_a_link_are_blocked(
    scanned: tuple[Path, _View, ProtectedPaths], flag: NodeFlags
) -> None:
    folder, view, policy = scanned
    view.flags[view.id(folder)] = flag
    assert _reason(view, folder / "file.txt", policy) is BlockReason.CHANGED_SINCE_SCAN


def test_remote_scans_cannot_act_on_local_files(
    scanned: tuple[Path, _View, ProtectedPaths],
) -> None:
    folder, view, policy = scanned
    view.mode = ScanModeUsed.SFTP
    assert _reason(view, folder / "file.txt", policy) is BlockReason.OUTSIDE_SCAN_ROOTS


def _mount(captured: PathCapture) -> PathCapture:
    return replace(captured, entry=replace(captured.entry, kind=EntryKind.MOUNT_POINT))


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (lambda c: replace(c, crossed_mount=True), BlockReason.INSIDE_MOUNT_POINT),
        (_mount, BlockReason.IS_MOUNT_POINT),
        (lambda c: replace(c, path=c.path + "-alias"), BlockReason.PROTECTED_PATH),
    ],
)
def test_disk_state_overrides_the_scan(
    scanned: tuple[Path, _View, ProtectedPaths],
    monkeypatch: pytest.MonkeyPatch,
    change: Callable[[PathCapture], PathCapture],
    reason: BlockReason,
) -> None:
    """A mount or an alias that appeared after the scan stops the action."""
    folder, view, policy = scanned
    monkeypatch.setattr(
        plan_module,
        "capture_path_nofollow",
        lambda root, relative: change(capture_path_nofollow(root, relative)),
    )
    assert _reason(view, folder / "file.txt", policy) is reason


def test_a_scanned_file_can_be_the_target_itself(tmp_path: Path) -> None:
    base = tmp_path.resolve()
    file = base / "single.txt"
    file.write_bytes(b"data")
    view = _View(scan(ScanRequest([file], threads=1)).tree)
    policy = ProtectedPaths.system_default(home=base / "home", install_dir=base / "app")
    registry = PlanRegistry()
    plan = plan_delete(view, view.roots(), DeleteMode.PERMANENT, policy, registry=registry)
    assert [item.path for item in plan.items] == [str(file)]
    # A tree that is not a live native scan has no totals to update.
    report = execute_delete(plan, plan.confirm_token, dry_run=False, registry=registry)
    assert report.removed_files == 1 and not file.exists()


def test_invalid_requests_fail_before_planning(
    scanned: tuple[Path, _View, ProtectedPaths],
) -> None:
    folder, view, policy = scanned
    with pytest.raises(ValueError, match="delete mode"):
        plan_delete(view, [view.id(folder)], "trash", policy)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="absolute"):
        plan_move(view, [view.id(folder)], Path("relative"), policy)


def test_actions_report_each_item(
    scanned: tuple[Path, _View, ProtectedPaths], tmp_path: Path
) -> None:
    folder, view, policy = scanned
    file, target = folder / "file.txt", tmp_path.resolve() / "target"
    target.mkdir()
    registry, seen = PlanRegistry(), list[ActionProgress]()
    move = plan_move(view, [view.id(file)], target, policy, registry=registry)
    execute_move(move, move.confirm_token, dry_run=True, progress=seen.append, registry=registry)
    delete = plan_delete(view, [view.id(file)], DeleteMode.PERMANENT, policy, registry=registry)
    execute_delete(
        delete, delete.confirm_token, dry_run=True, progress=seen.append, registry=registry
    )
    assert [progress.path for progress in seen] == [str(file), str(file)]
    assert file.exists()


def test_skipped_mounts_block_the_whole_item() -> None:
    skipped = Removal(0, 0, 0, (), ("/data/mount",), (), complete=False, trash_unavailable=False)
    assert _blocked_reason(skipped) is BlockReason.INSIDE_MOUNT_POINT
