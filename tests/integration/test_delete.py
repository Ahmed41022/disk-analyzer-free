"""Confirmed deletion uses fixtures whose paths and targets belong to the test."""

import sys
from dataclasses import replace
from pathlib import Path

import pytest

from dafree.actions import BlockReason, DeleteMode, execute_delete, plan_delete
from dafree.api import ScanRequest, Tree, scan
from dafree.api.types import NodeFlags
from tests.testkit import Dir, File, Fixture, Junction, Symlink

_PAYLOAD = b"keep this data"


def _scanned(root: Path, selected: Path) -> tuple[Tree, int]:
    tree = scan(ScanRequest([root], threads=1)).tree
    node = tree.find_path(selected)
    assert node is not None
    return tree, node


def _delete(root: Path, selected: Path) -> None:
    tree, node = _scanned(root, selected)
    plan = plan_delete(tree, [node], DeleteMode.PERMANENT)
    assert len(plan.items) == 1, plan.blocked
    report = execute_delete(plan, plan.confirm_token, dry_run=False)
    assert report.completed == plan.items, report.failures


def test_symlink_to_outside_dir_deletes_link_only(tmp_path: Path) -> None:
    spec = Dir(
        "fixture",
        (
            Dir("outside", (File("keep", content=_PAYLOAD),)),
            Dir("scan", (Symlink("link", "outside", is_dir=True),)),
        ),
    )
    with Fixture.create(spec, tmp_path.resolve()) as fixture:
        fixture.caps.require("symlink")
        root = fixture.root / "scan"
        _delete(root, root / "link")
        assert not (root / "link").is_symlink()
        assert (fixture.root / "outside" / "keep").read_bytes() == _PAYLOAD


def test_dir_containing_symlink_not_followed(tmp_path: Path) -> None:
    spec = Dir(
        "fixture",
        (
            Dir("outside", (File("keep", content=_PAYLOAD),)),
            Dir("scan", (Dir("selected", (Symlink("link", "outside", is_dir=True),)),)),
        ),
    )
    with Fixture.create(spec, tmp_path.resolve()) as fixture:
        fixture.caps.require("symlink")
        root = fixture.root / "scan"
        _delete(root, root / "selected")
        assert not (root / "selected").exists()
        assert (fixture.root / "outside" / "keep").read_bytes() == _PAYLOAD


@pytest.mark.skipif(sys.platform != "win32", reason="Windows junctions")
def test_junction_deleted_target_survives(tmp_path: Path) -> None:
    spec = Dir(
        "fixture",
        (
            Dir("outside", (File("keep", content=_PAYLOAD),)),
            Dir("scan", (Junction("link", "outside"),)),
        ),
    )
    with Fixture.create(spec, tmp_path.resolve()) as fixture:
        fixture.caps.require("junction")
        root = fixture.root / "scan"
        _delete(root, root / "link")
        assert not (root / "link").exists()
        assert (fixture.root / "outside" / "keep").read_bytes() == _PAYLOAD


def test_changed_since_scan_skipped(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    selected = root / "selected"
    selected.write_bytes(b"before")
    tree, node = _scanned(root, selected)
    plan = plan_delete(tree, [node], DeleteMode.PERMANENT)
    assert len(plan.items) == 1
    selected.rename(root / "original")
    selected.write_bytes(b"replacement")
    report = execute_delete(plan, plan.confirm_token, dry_run=False)
    assert report.blocked == ((tree.path(node), BlockReason.CHANGED_SINCE_SCAN),)
    assert not report.completed
    assert not tree.node(node).flags & NodeFlags.EXCLUDED
    assert selected.read_bytes() == b"replacement"
    assert (root / "original").read_bytes() == b"before"


def test_dry_run_changes_nothing(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    selected = root / "selected"
    selected.mkdir()
    (selected / "keep").write_bytes(_PAYLOAD)
    tree, node = _scanned(root, selected)
    plan = plan_delete(tree, [node], DeleteMode.PERMANENT)
    report = execute_delete(plan, plan.confirm_token, dry_run=True)
    assert report.dry_run and report.completed == plan.items
    assert report.removed_dirs == 1 and report.removed_files == 1
    assert not tree.node(node).flags & NodeFlags.EXCLUDED
    assert sorted(path.relative_to(root).as_posix() for path in root.rglob("*")) == [
        "selected",
        "selected/keep",
    ]
    assert (selected / "keep").read_bytes() == _PAYLOAD
    with pytest.raises(ValueError, match="already used"):
        execute_delete(plan, plan.confirm_token, dry_run=False)


def test_permanent_requires_permanent_mode(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    selected = root / "selected"
    selected.write_bytes(_PAYLOAD)
    tree, node = _scanned(root, selected)
    plan = plan_delete(tree, [node])
    assert plan.mode is DeleteMode.TRASH
    with pytest.raises(ValueError, match="invalid"):
        execute_delete(replace(plan, mode=DeleteMode.PERMANENT), plan.confirm_token, dry_run=False)
    assert selected.read_bytes() == _PAYLOAD


def test_tree_reaggregated_after_delete(tmp_path: Path) -> None:
    root = tmp_path.resolve()
    selected = root / "selected"
    selected.write_bytes(_PAYLOAD)
    retained = b"yes"
    (root / "retained").write_bytes(retained)
    tree, node = _scanned(root, selected)
    scan_root = tree.roots()[0]
    assert tree.node(scan_root).size == len(_PAYLOAD) + len(retained)
    plan = plan_delete(tree, [node], DeleteMode.PERMANENT)
    report = execute_delete(plan, plan.confirm_token, dry_run=False)
    assert report.completed == plan.items
    assert tree.node(node).flags & NodeFlags.EXCLUDED
    assert tree.node(scan_root).size == len(retained)
    assert tree.node(scan_root).files == 1


@pytest.mark.skipif(
    sys.platform == "win32", reason="Windows bucket is covered by its native fixture"
)
def test_trash_moves_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base = tmp_path.resolve()
    home = base / "home"
    data = home / "data"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_DATA_HOME", str(data))
    root = base / "scan"
    root.mkdir()
    selected = root / "selected"
    selected.write_bytes(_PAYLOAD)
    tree, node = _scanned(root, selected)
    plan = plan_delete(tree, [node])
    assert len(plan.items) == 1, plan.blocked
    dry = execute_delete(plan, plan.confirm_token, dry_run=True)
    assert dry.completed == plan.items, dry.failures
    assert selected.read_bytes() == _PAYLOAD
    assert not list(home.iterdir())

    plan = plan_delete(tree, [node])
    report = execute_delete(plan, plan.confirm_token, dry_run=False)
    assert report.completed == plan.items, report.failures
    assert not selected.exists()
    trash = home / ".Trash" if sys.platform == "darwin" else data / "Trash" / "files"
    assert (trash / "selected").read_bytes() == _PAYLOAD


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX home Trash")
def test_unavailable_trash_preserves_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = tmp_path.resolve()
    home = base / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_DATA_HOME", str(home))
    trash = home / (".Trash" if sys.platform == "darwin" else "Trash")
    trash.write_bytes(b"occupied")
    root = base / "scan"
    root.mkdir()
    selected = root / "selected"
    selected.write_bytes(_PAYLOAD)
    tree, node = _scanned(root, selected)
    plan = plan_delete(tree, [node])
    assert len(plan.items) == 1, plan.blocked

    report = execute_delete(plan, plan.confirm_token, dry_run=False)

    assert report.blocked == ((tree.path(node), BlockReason.TRASH_UNAVAILABLE),)
    assert not report.completed
    assert report.removed_files == 0
    assert selected.read_bytes() == _PAYLOAD
    assert trash.read_bytes() == b"occupied"
