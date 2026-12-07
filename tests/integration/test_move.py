"""Exercise confirmed moves only inside test-created directories."""

from pathlib import Path

import pytest

from dafree import api
from dafree.actions import BlockReason, MovePlan, ProtectedPaths, execute_move, plan_move
from tests.testkit import Dir, File, Fixture, Symlink

_PAYLOAD = b"confirmed payload"


def _plan(source: Path, name: str, destination: Path) -> tuple[api.Tree, int, MovePlan]:
    tree = api.scan(api.ScanRequest([source])).tree
    selected = tree.find_path(source / name)
    assert selected is not None
    plan = plan_move(tree, [selected], destination, ProtectedPaths.system_default())
    assert len(plan.items) == 1, plan.blocked
    return tree, selected, plan


def _folders(tmp_path: Path) -> tuple[Path, Path]:
    source, destination = tmp_path.resolve() / "source", tmp_path.resolve() / "dest"
    source.mkdir()
    destination.mkdir()
    (source / "file.bin").write_bytes(_PAYLOAD)
    return source, destination


def test_move_same_volume_renames(tmp_path: Path) -> None:
    source, destination = _folders(tmp_path)
    tree, selected, plan = _plan(source, "file.bin", destination)
    report = execute_move(plan, plan.confirm_token, dry_run=False)
    assert report.completed == plan.items, report.failures
    assert report.destinations_written == (str(destination / "file.bin"),)
    assert (destination / "file.bin").read_bytes() == _PAYLOAD
    assert not (source / "file.bin").exists()
    assert tree.node(selected).flags & api.NodeFlags.EXCLUDED
    assert tree.node(tree.roots()[0]).size == 0
    with pytest.raises(ValueError, match="already used"):
        execute_move(plan, plan.confirm_token, dry_run=False)


def test_move_conflict_skipped_without_overwrite(tmp_path: Path) -> None:
    source, destination = _folders(tmp_path)
    (destination / "file.bin").write_bytes(b"existing")
    tree, selected, plan = _plan(source, "file.bin", destination)
    report = execute_move(plan, plan.confirm_token, dry_run=False)
    assert report.blocked == ((tree.path(selected), BlockReason.DESTINATION_EXISTS),)
    assert (source / "file.bin").read_bytes() == _PAYLOAD
    assert (destination / "file.bin").read_bytes() == b"existing"


def test_move_dry_run_noop(tmp_path: Path) -> None:
    source, destination = _folders(tmp_path)
    tree, selected, plan = _plan(source, "file.bin", destination)
    report = execute_move(plan, plan.confirm_token, dry_run=True)
    assert report.completed == plan.items, report.failures
    assert not report.destinations_written
    assert (source / "file.bin").read_bytes() == _PAYLOAD
    assert not any(destination.iterdir())
    assert not tree.node(selected).flags & api.NodeFlags.EXCLUDED


def test_move_symlink_recreated_not_followed(tmp_path: Path) -> None:
    fixture = Dir(
        "fixture",
        (
            Dir("target", (File("keep", content=_PAYLOAD),)),
            Dir("source", (Symlink("link", "target", is_dir=True),)),
            Dir("dest", ()),
        ),
    )
    with Fixture.create(fixture, tmp_path.resolve()) as disk:
        disk.caps.require("symlink")
        source, destination = disk.root / "source", disk.root / "dest"
        _, _, plan = _plan(source, "link", destination)
        report = execute_move(plan, plan.confirm_token, dry_run=False)
        assert report.completed == plan.items, report.failures
        assert not (source / "link").is_symlink()
        assert (destination / "link").is_symlink()
        assert (disk.root / "target" / "keep").read_bytes() == _PAYLOAD


def test_move_honors_explicit_overwrite(tmp_path: Path) -> None:
    source, destination = _folders(tmp_path)
    occupied = destination / "file.bin"
    occupied.write_bytes(b"existing")
    _, _, plan = _plan(source, "file.bin", destination)

    report = execute_move(plan, plan.confirm_token, dry_run=False, overwrite=True)

    assert report.completed == plan.items, report.failures
    assert occupied.read_bytes() == _PAYLOAD
    assert not (source / "file.bin").exists()


def test_move_rejects_a_replaced_destination(tmp_path: Path) -> None:
    source, destination = _folders(tmp_path)
    _, _, plan = _plan(source, "file.bin", destination)
    destination.rename(destination.with_name("old_destination"))
    destination.mkdir()

    report = execute_move(plan, plan.confirm_token, dry_run=False)

    assert not report.completed
    assert not report.destinations_written
    assert report.failures[0].kind is api.IssueKind.CHANGED
    assert not any(destination.iterdir())
    assert (source / "file.bin").read_bytes() == _PAYLOAD
