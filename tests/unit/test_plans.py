"""File-action plans are immutable previews over isolated test directories."""

import os
import subprocess
import sys
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path
from typing import NoReturn

import pytest

from dafree.actions import BlockReason, DeleteMode, ProtectedPaths, plan_delete, plan_move
from dafree.actions.plan import PlanRegistry
from dafree.api import ScanRequest, Tree, VolumeInfo, load_snapshot, save_snapshot, scan
from dafree.api.actions import capture_path_nofollow
from dafree.api.errors import ScanError
from dafree.api.types import EntryKind, NodeFlags, NodeInfo, ScanMeta
from dafree.paths import detect, using_paths

_TOKEN_BYTES = 8
_PAYLOAD = b"data"


def test_portable_installation_is_protected_during_session(tmp_path: Path) -> None:
    install = tmp_path / "portable"
    install.mkdir()
    launcher = install / "dafree.exe"
    launcher.touch()
    paths = detect(launcher, cli_flag=True, env={})

    with using_paths(paths):
        policy = ProtectedPaths.system_default()
    assert policy.check(paths.config / "settings.json") == BlockReason.PROTECTED_PATH
    assert policy.check(paths.data.parent) == BlockReason.PROTECTED_PATH
    assert policy.check(tmp_path / "other") is None


@dataclass
class _Scan:
    """Adapt a real scan to inject captured volume or path information in tests."""

    tree: Tree
    volumes: tuple[VolumeInfo, ...] | None = None
    outside: tuple[int, str] | None = None

    @property
    def is_snapshot(self) -> bool:
        return self.tree.is_snapshot

    def roots(self) -> list[int]:
        return self.tree.roots()

    def node(self, node_id: int) -> NodeInfo:
        return self.tree.node(node_id)

    def path(self, node_id: int) -> str:
        if self.outside is not None and self.outside[0] == node_id:
            return self.outside[1]
        return self.tree.path(node_id)

    def meta(self) -> ScanMeta:
        meta = self.tree.meta()
        return meta if self.volumes is None else replace(meta, volumes=self.volumes)

    def id(self, path: Path) -> int:
        node = self.tree.find_path(path)
        assert node is not None
        return node


@pytest.fixture
def fixture_tree(tmp_path: Path) -> tuple[Path, Path, _Scan, ProtectedPaths]:
    # macOS may put pytest's own fixture under a symlink such as /var.
    base = tmp_path.resolve()
    root = base / "scan"
    folder = root / "nested"
    folder.mkdir(parents=True)
    payload = folder / "example.txt"
    payload.write_bytes(b"data")
    policy = ProtectedPaths.system_default(home=base / "test-home", install_dir=base / "test-app")
    return root, payload, _Scan(scan(ScanRequest([root], threads=1)).tree), policy


@pytest.mark.parametrize(
    ("system", "path", "home", "install"),
    [
        ("win32", "c:/", "C:/Users/Test", "D:/App"),
        ("win32", r"\\?\C:" + "\\", "C:/Users/Test", "D:/App"),
        ("win32", r"\\Server\Share", "C:/Users/Test", "D:/App"),
        ("linux", "/", "/home/test", "/opt/app"),
        ("linux", "//", "/home/test", "/opt/app"),
        ("darwin", "/", "/Users/Test", "/opt/app"),
    ],
)
def test_volume_root_blocked(system: str, path: str, home: str, install: str) -> None:
    policy = ProtectedPaths.system_default(platform=system, home=home, install_dir=install)
    assert policy.check(path) is BlockReason.VOLUME_ROOT


def test_home_dir_blocked(tmp_path: Path) -> None:
    home = tmp_path / "home"
    policy = ProtectedPaths.system_default(home=home, install_dir=tmp_path / "apps" / "disk")
    assert policy.check(home) is BlockReason.PROTECTED_PATH
    assert policy.check(tmp_path) is BlockReason.PROTECTED_PATH
    assert policy.check(home / "ordinary-data") is None


def test_recursive_selection_cannot_cover_protected_descendant(
    fixture_tree: tuple[Path, Path, _Scan, ProtectedPaths],
) -> None:
    root, leaf, tree, _ = fixture_tree
    protect = ProtectedPaths.system_default(home=leaf.parent, install_dir=root.parent / "test-app")
    node = tree.id(root)
    plan = plan_delete(tree, [node], protect=protect)
    assert plan.items == ()
    assert plan.blocked == ((tree.path(node), BlockReason.PROTECTED_PATH),)
    assert leaf.read_bytes() == b"data"


@pytest.mark.parametrize(
    ("system", "home", "install", "blocked", "allowed"),
    [
        (
            "win32",
            "C:/Users/Test",
            "E:/Portable/Disk",
            [
                "Z:/OS",
                "Z:/OS/System32",
                r"\\?\z:\os\System32",
                "Z:/Programs",
                "Z:/Programs32",
                "Z:/Common",
                "e:/portable/disk/data",
                "E:/Portable",
            ],
            ["Z:/OS-backup", "Z:/Programs-extra", "E:/Portable/DiskBackup", "C:/Users/Test/data"],
        ),
        (
            "linux",
            "/home/test",
            "/opt/app",
            ["/usr", "/bin", "/sbin/bin", "/etc/a", "/lib32", "/lib64/ld", "/boot/x", "/opt/app"],
            ["/usr-custom", "/opt/app2", "/home/test/lib"],
        ),
        (
            "darwin",
            "/Users/Test",
            "/opt/app",
            ["/System", "/system/Library", "/Library", "/Applications", "/bin", "/Users", "/LIB32"],
            ["/Applications/demo.app", "/Applications2", "/Users/Test/Documents"],
        ),
    ],
)
def test_system_dirs_blocked_per_os(
    system: str, home: str, install: str, blocked: Sequence[str], allowed: Sequence[str]
) -> None:
    policy = ProtectedPaths.system_default(
        platform=system,
        home=home,
        install_dir=install,
        env={
            "WINDIR": "Z:/OS",
            "ProgramFiles": "Z:/Programs",
            "ProgramFiles(x86)": "Z:/Programs32",
            "ProgramData": "Z:/Common",
        },
    )
    for path in blocked:
        assert policy.check(path) is BlockReason.PROTECTED_PATH, path
    for path in allowed:
        assert policy.check(path) is None, path


def test_ancestor_dedup(fixture_tree: tuple[Path, Path, _Scan, ProtectedPaths]) -> None:
    _, leaf, tree, protect = fixture_tree
    plan = plan_delete(tree, [tree.id(leaf), tree.id(leaf.parent), tree.id(leaf)], protect=protect)
    assert len(plan.items) == 1
    assert plan.items[0].path == tree.path(tree.id(leaf.parent))
    assert plan.blocked == ((tree.path(tree.id(leaf)), BlockReason.ANCESTOR_SELECTED),)
    assert plan.total_files == 1
    assert plan.total_size == len(b"data")
    assert plan.mode is DeleteMode.TRASH
    assert leaf.read_bytes() == b"data"


def test_outside_scan_roots_blocked(fixture_tree: tuple[Path, Path, _Scan, ProtectedPaths]) -> None:
    root, leaf, tree, protect = fixture_tree
    outside = root.with_name(root.name + "-other") / leaf.name
    tree.outside = tree.id(leaf), str(outside)
    plan = plan_delete(tree, [tree.outside[0]], protect=protect)
    assert plan.items == ()
    assert plan.blocked == ((str(outside), BlockReason.OUTSIDE_SCAN_ROOTS),)


def test_snapshot_tree_cannot_plan(
    fixture_tree: tuple[Path, Path, _Scan, ProtectedPaths], monkeypatch: pytest.MonkeyPatch
) -> None:
    root, leaf, live, protect = fixture_tree
    saved = root.parent / "test.dafsnap"
    save_snapshot(live.tree, saved)
    tree = load_snapshot(saved)
    assert tree.is_snapshot

    def unexpected_capture(_root: Path, _relative: str) -> NoReturn:
        pytest.fail("snapshot planning must not read paths from the snapshot")

    monkeypatch.setattr("dafree.actions.plan.capture_path_nofollow", unexpected_capture)
    node = tree.find_path(leaf)
    assert node is not None
    plans = [plan_delete(tree, [node], protect=protect), plan_move(tree, [node], root, protect)]
    for plan in plans:
        assert plan.items == ()
        assert plan.blocked == ((tree.path(node), BlockReason.IS_SNAPSHOT),)


def test_token_single_use(fixture_tree: tuple[Path, Path, _Scan, ProtectedPaths]) -> None:
    _, leaf, tree, protect = fixture_tree
    registry = PlanRegistry()
    plan = plan_delete(tree, [tree.id(leaf)], protect=protect, registry=registry)
    assert len(bytes.fromhex(plan.confirm_token)) == _TOKEN_BYTES
    assert not registry.consume(plan, "invalid")
    assert not registry.consume(plan, "❌")
    assert not registry.consume(replace(plan), plan.confirm_token)
    assert not PlanRegistry().consume(plan, plan.confirm_token)
    with ThreadPoolExecutor(max_workers=2) as pool:
        attempts = [pool.submit(registry.consume, plan, plan.confirm_token) for _ in range(2)]
        assert sorted(job.result() for job in attempts) == [False, True]
    assert not registry.consume(plan, plan.confirm_token)


def test_token_expires(fixture_tree: tuple[Path, Path, _Scan, ProtectedPaths]) -> None:
    _, leaf, tree, protect = fixture_tree
    now = 20.0
    registry = PlanRegistry(lambda: now)
    live = plan_delete(tree, [tree.id(leaf)], protect=protect, registry=registry)
    expired = plan_delete(tree, [tree.id(leaf)], protect=protect, registry=registry)
    now += 599.0
    assert registry.consume(live, live.confirm_token)
    now += 1.0
    assert not registry.consume(expired, expired.confirm_token)


@pytest.mark.parametrize("network", [True, False])
def test_trash_unavailable_never_falls_back(
    fixture_tree: tuple[Path, Path, _Scan, ProtectedPaths], network: bool
) -> None:
    root, leaf, tree, protect = fixture_tree
    tree.volumes = (VolumeInfo(mount=str(root), is_network=network, is_removable=not network),)
    node = tree.id(leaf)
    trash = plan_delete(tree, [node], protect=protect)
    assert trash.items == ()
    assert trash.blocked == ((tree.path(node), BlockReason.TRASH_UNAVAILABLE),)
    permanent = plan_delete(tree, [node], DeleteMode.PERMANENT, protect)
    assert permanent.items[0].node == node
    assert leaf.read_bytes() == b"data"


def test_selected_identity_matches_native_capture(
    fixture_tree: tuple[Path, Path, _Scan, ProtectedPaths],
) -> None:
    root, leaf, tree, protect = fixture_tree
    node = tree.id(leaf)
    plan = plan_delete(tree, [node], protect=protect)
    captured = capture_path_nofollow(root, str(leaf.relative_to(root)))
    assert len(plan.items) == 1
    entry = plan.items[0]
    assert entry.kind is EntryKind.FILE
    assert entry.size == len(_PAYLOAD)
    assert entry.dev == captured.entry.dev
    assert entry.ino == captured.entry.ino
    assert entry.mtime == captured.entry.mtime
    assert entry.anchor.identity == captured.root
    assert entry.anchor.relative == str(leaf.relative_to(root))
    assert not captured.crossed_mount


def test_hardlink_duplicate_preserves_original_size_for_validation(
    fixture_tree: tuple[Path, Path, _Scan, ProtectedPaths],
) -> None:
    root, leaf, _, protect = fixture_tree
    alias = leaf.with_name("hardlink.txt")
    alias.hardlink_to(leaf)
    tree = _Scan(scan(ScanRequest([root], threads=1)).tree)
    slots = (tree.id(leaf), tree.id(alias))
    duplicates = [node for node in slots if tree.node(node).flags & NodeFlags.HARDLINK_DUP]
    assert len(duplicates) == 1
    node = duplicates[0]
    assert tree.node(node).size == len(_PAYLOAD)
    plan = plan_delete(tree, [node], protect=protect)
    assert len(plan.items) == 1
    assert plan.items[0].size == len(_PAYLOAD)
    leaf.write_bytes(b"updated")
    plan = plan_delete(tree, [node], protect=protect)
    assert plan.items == ()
    assert plan.blocked == ((tree.path(node), BlockReason.CHANGED_SINCE_SCAN),)


def test_changed_or_missing_entry_is_blocked(
    fixture_tree: tuple[Path, Path, _Scan, ProtectedPaths],
) -> None:
    _, leaf, tree, protect = fixture_tree
    node = tree.id(leaf)
    leaf.write_bytes(b"a different size")
    plan = plan_delete(tree, [node], protect=protect)
    assert plan.items == ()
    assert plan.blocked == ((tree.path(node), BlockReason.CHANGED_SINCE_SCAN),)
    leaf.unlink()
    plan = plan_delete(tree, [node], protect=protect)
    assert plan.items == ()
    assert plan.blocked == ((tree.path(node), BlockReason.MISSING),)


def test_move_preview_checks_destination_without_modifying_files(
    fixture_tree: tuple[Path, Path, _Scan, ProtectedPaths],
) -> None:
    root, leaf, tree, protect = fixture_tree
    destination = root.parent / "target"
    destination.mkdir()
    node = tree.id(leaf)
    preview = plan_move(tree, [node], destination, protect)
    assert preview.destination_identity == capture_path_nofollow(destination, "").root
    assert preview.items[0].node == node
    assert preview.dest == destination
    assert not tuple(destination.iterdir())
    assert leaf.read_bytes() == b"data"
    for disallowed in (leaf.parent, destination / "missing"):
        blocked = plan_move(tree, [node], disallowed, protect)
        assert blocked.items == ()
        assert blocked.blocked == ((tree.path(node), BlockReason.PROTECTED_PATH),)
    blocked = plan_move(tree, [tree.id(root)], leaf.parent, protect)
    assert blocked.items == ()


def test_capture_rejects_parent_traversal(
    fixture_tree: tuple[Path, Path, _Scan, ProtectedPaths],
) -> None:
    _, leaf, _, _ = fixture_tree
    with pytest.raises(ScanError):
        capture_path_nofollow(leaf.parent, str(Path("..") / leaf.name))
    assert leaf.read_bytes() == b"data"


def test_selected_mount_flags_block(
    fixture_tree: tuple[Path, Path, _Scan, ProtectedPaths], monkeypatch: pytest.MonkeyPatch
) -> None:
    _, leaf, tree, protect = fixture_tree
    folder, child = tree.id(leaf.parent), tree.id(leaf)
    original_node = tree.node

    def node_with_mount(node_id: int) -> NodeInfo:
        node = original_node(node_id)
        return (
            replace(node, flags=node.flags | NodeFlags.MOUNT_POINT) if node_id == folder else node
        )

    monkeypatch.setattr(tree, "node", node_with_mount)
    plan = plan_delete(tree, [folder, child], protect=protect)
    assert plan.items == ()
    assert plan.blocked == (
        (tree.path(folder), BlockReason.IS_MOUNT_POINT),
        (tree.path(child), BlockReason.INSIDE_MOUNT_POINT),
    )


def _directory_alias(alias: Path, target: Path) -> None:
    if sys.platform == "win32":
        # Junction creation requires no elevation and both paths are test-owned.
        cmd = Path(os.environ["SYSTEMROOT"]) / "System32" / "cmd.exe"
        subprocess.run(  # noqa: S603
            [cmd, "/d", "/c", "mklink", "/J", str(alias), str(target)],
            check=True,
            capture_output=True,
        )
    else:
        alias.symlink_to(target, target_is_directory=True)


def test_capture_does_not_follow_leaf_or_ancestor_alias(
    fixture_tree: tuple[Path, Path, _Scan, ProtectedPaths],
) -> None:
    root, leaf, tree, protect = fixture_tree
    outside = root.parent / "outside"
    outside.mkdir()
    sentinel = outside / leaf.name
    sentinel.write_bytes(b"data")
    original = leaf.parent
    original.rename(root / "saved")
    _directory_alias(original, outside)

    alias = capture_path_nofollow(root, original.name).entry
    assert alias.kind == (EntryKind.JUNCTION if sys.platform == "win32" else EntryKind.SYMLINK)
    assert alias.ino != capture_path_nofollow(outside, "").entry.ino
    with pytest.raises(ScanError):
        capture_path_nofollow(root, str(leaf.relative_to(root)))
    with pytest.raises(ScanError):
        capture_path_nofollow(original, leaf.name)
    plan = plan_delete(tree, [tree.id(leaf)], protect=protect)
    assert plan.items == ()
    assert plan.blocked == ((tree.path(tree.id(leaf)), BlockReason.CHANGED_SINCE_SCAN),)
    assert sentinel.read_bytes() == b"data"
