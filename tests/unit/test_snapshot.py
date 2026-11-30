"""Snapshot APIs preserve scan data and keep loaded metadata off the live disk."""

from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from dafree import api
from dafree.api.testing import MockEntry, MockSpec, make_mock_backend


def test_snapshot_facade_roundtrip(tmp_path: Path) -> None:
    root = tmp_path / "scan"
    filename = root / "snow-雪.bin"
    backend = make_mock_backend(
        MockSpec([MockEntry(root, api.EntryKind.DIR), MockEntry(filename, size=42, alloc=64)])
    )
    original = api.scan(api.ScanRequest(targets=[root]), backend=backend).tree
    destination = tmp_path / "snapshot.dafsnap"
    api.save_snapshot(original, destination)
    snapshot = api.load_snapshot(destination)
    header = api.read_snapshot_header(destination)

    assert not original.is_snapshot
    assert snapshot.is_snapshot
    with pytest.raises(AttributeError):
        snapshot.is_snapshot = False
    with pytest.raises(FrozenInstanceError):
        header.node_count = 0
    assert header.format_version == 1
    assert header.root_paths == (original.path(original.roots()[0]),)
    assert header.node_count == len(original) == len(snapshot)
    assert snapshot.meta() == header.meta == original.meta()
    assert [(snapshot.node(node), snapshot.path(node)) for node in range(len(snapshot))] == [
        (original.node(node), original.path(node)) for node in range(len(original))
    ]


def test_missing_snapshot_owners_stay_unresolved(tmp_path: Path) -> None:
    filename = tmp_path / "file.bin"
    filename.write_bytes(b"contents")
    live = api.scan(api.ScanRequest(targets=[filename], owner=api.OwnerMode.LAZY)).tree
    node = live.roots()[0]
    assert live.node(node).owner is None
    destination = tmp_path / "snapshot.dafsnap"
    api.save_snapshot(live, destination)
    snapshot = api.load_snapshot(destination)
    snapshot.resolve_owners([node])
    assert snapshot.node(node).owner is None


def test_snapshot_facade_error_types(tmp_path: Path) -> None:
    path = tmp_path / "snapshot.dafsnap"
    with pytest.raises(OSError):
        api.load_snapshot(path)
    path.write_bytes(b"unrelated file")
    with pytest.raises(api.NotASnapshot):
        api.load_snapshot(path)
    path.write_bytes(b"DAFSNAP\0\x02\x00\x00\x00")
    with pytest.raises(api.UnsupportedVersion):
        api.read_snapshot_header(path)
    path.write_bytes(b"DAFSNAP\0\x01\x00\x00\x00")
    with pytest.raises(api.CorruptSnapshot):
        api.load_snapshot(path)
