"""Exercise the native duplicate search through its typed facade."""

import hashlib
import os
import sys
from contextlib import nullcontext
from pathlib import Path

import pytest

from dafree import api
from dafree.api.testing import MockEntry, MockSpec, make_mock_backend
from tests.native.windows_volume import temporary_ntfs_directory


def test_hardlinks_reported_separately(tmp_path: Path) -> None:
    context = (
        temporary_ntfs_directory("dafree-content-")
        if sys.platform == "win32"
        else nullcontext(str(tmp_path))
    )
    with context as directory:
        root = Path(directory)
        payload = b"same contents"
        original, alias, duplicate = (root / name for name in ("a.bin", "b.bin", "c.bin"))
        original.write_bytes(payload)
        duplicate.write_bytes(payload)
        os.link(original, alias)
        tree = api.scan(api.ScanRequest(targets=[root])).tree
        job = api.start_find_duplicates(
            tree, options=api.DupOptions(min_size=0, algo=api.HashAlgo.SHA256, verify_bytes=True)
        )
        assert job.wait(5_000)
        result = job.take_result()
        assert not result.cancelled and not result.skipped
        assert job.progress().stage is api.DupStage.DONE
        assert len(result.groups) == len(result.hardlink_groups) == 1
        assert {tree.name(node) for node in result.hardlink_groups[0]} == {"a.bin", "b.bin"}
        names = {tree.name(node) for node in result.groups[0].files}
        assert "c.bin" in names
        assert len(names & {"a.bin", "b.bin"}) == 1
        assert result.wasted_bytes == len(payload)
        assert result.files_hashed == len(result.groups[0].files)
        assert result.groups[0].hash == api.hash_file(original, api.HashAlgo.SHA256)
        assert result.groups[0].hash == hashlib.sha256(payload).digest()


def test_lazy_owner_filter_uses_scan_backend(tmp_path: Path) -> None:
    payload = b"equal contents"
    entries = [MockEntry(tmp_path, api.EntryKind.DIR)]
    owners = {101: "alice", 102: "bob", 103: "carol"}
    for name, uid in (("a", 101), ("b", 101), ("c", 102), ("tiny", 103)):
        path = tmp_path / name
        content = b"x" if name == "tiny" else payload
        path.write_bytes(content)
        entries.append(MockEntry(path, size=len(content), owner_uid=uid))
    backend = make_mock_backend(MockSpec(entries, owner_names=owners))
    tree = api.scan(
        api.ScanRequest(targets=[tmp_path], owner=api.OwnerMode.LAZY), backend=backend
    ).tree
    assert backend.owner_resolution_calls == 0
    filter_spec = api.FilterSpec(api.FilterKind.OWNER, values=("alice",))
    report = api.start_find_duplicates(
        tree, options=api.DupOptions(min_size=len(payload), filter=filter_spec)
    ).take_result()
    assert len(report.groups) == 1
    assert {tree.name(node) for node in report.groups[0].files} == {"a", "b"}
    assert backend.owner_resolution_calls == len(set(owners.values()) - {"carol"})


def test_changed_size_reaches_typed_report(tmp_path: Path) -> None:
    path = tmp_path / "file"
    path.write_bytes(b"data")
    tree = api.scan(api.ScanRequest(targets=[tmp_path])).tree
    path.write_bytes(b"rewritten")
    result = api.start_find_duplicates(tree, options=api.DupOptions(min_size=0)).take_result()
    assert not result.groups
    assert result.files_hashed == result.bytes_read == 0
    [(node, issue)] = result.skipped
    assert tree.name(node) == path.name
    assert issue is api.IssueKind.CHANGED


def test_hash_file_rejects_embedded_nul(tmp_path: Path) -> None:
    path = tmp_path / "file"
    path.write_bytes(b"existing content")
    with pytest.raises(api.ScanError, match="invalid file path") as failed:
        api.hash_file(str(path) + "\0different-file")
    assert failed.value.kind is api.IssueKind.INVALID_NAME


def test_snapshot_requires_explicit_content_reader(tmp_path: Path) -> None:
    root = tmp_path / "scan"
    root.mkdir()
    (root / "source").write_bytes(b"data")
    tree = api.scan(api.ScanRequest(targets=[root])).tree
    saved = tmp_path / "scan.dafsnap"
    api.save_snapshot(tree, saved)
    snapshot = api.load_snapshot(saved)
    job = api.start_find_duplicates(snapshot, options=api.DupOptions(min_size=0))
    with pytest.raises(api.Unsupported, match="explicit content reader"):
        job.take_result()


def test_byte_verification_reads_only_selected_in_scope_candidates(tmp_path: Path) -> None:
    scope = tmp_path / "selected"
    scope.mkdir()
    for path in (scope / "a", scope / "b", scope / "unselected", tmp_path / "outside"):
        path.write_bytes(b"identical")
    tree = api.scan(api.ScanRequest([tmp_path])).tree
    scope_id = tree.find_path(scope)
    desired = (tree.find_path(scope / "a"), tree.find_path(scope / "b"))
    first, second = desired
    outside = tree.find_path(tmp_path / "outside")
    assert scope_id is not None and first is not None and second is not None and outside is not None

    report = api.start_find_duplicates(
        tree,
        scope_id,
        api.DupOptions(min_size=0, candidates=(first, second, first, outside), verify_bytes=True),
    ).take_result()

    assert report.files_hashed == len(desired)
    assert not report.skipped
    [group] = report.groups
    assert set(group.files) == {first, second}
