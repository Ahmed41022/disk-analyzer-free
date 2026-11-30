"""Native search counts, limit, cancellation and lazy owner handling."""

from pathlib import Path

import pytest

from dafree import api, query
from dafree.api.testing import MockEntry, MockSpec, TreeBuilder, make_mock_backend

_CANDIDATE_OWNERS = 2


def test_owner_term_resolves_lazily(tmp_path: Path) -> None:
    backend = make_mock_backend(
        MockSpec(
            [
                MockEntry(tmp_path, api.EntryKind.DIR, owner_uid=100),
                MockEntry(tmp_path / "big.txt", size=2048, owner_uid=101),
                MockEntry(tmp_path / "tiny.txt", size=100, owner_uid=102),
                MockEntry(tmp_path / "large.bin", size=3000, owner_uid=103),
                MockEntry(tmp_path / "other.txt", size=4096, owner_uid=104),
            ],
            owner_names={100: "alice", 101: "alice", 102: "alice", 103: "alice", 104: "bob"},
        )
    )
    tree = api.scan(api.ScanRequest([tmp_path], owner=api.OwnerMode.LAZY), backend=backend).tree
    spec = query.parse("owner:alice type:file ext:txt size>=1KiB").to_filter_spec()
    match = tree.find_path(tmp_path / "big.txt")
    assert match is not None and backend.owner_resolution_calls == 0
    result = api.find(tree, tree.roots()[0], spec)
    assert result == api.FindResult((match,), 1, False)
    assert backend.owner_resolution_calls == _CANDIDATE_OWNERS
    assert api.find(tree, 0, spec) == result
    assert backend.owner_resolution_calls == _CANDIDATE_OWNERS


def test_parallel_flat_find(tmp_path: Path) -> None:
    count = 20_000
    tree = TreeBuilder.flat(tmp_path / "search", count + 1)
    scope = tree.roots()[0]
    spec = query.parse("type:file").to_filter_spec()
    expected = tuple(sorted(tree.children(scope), key=lambda node: (-tree.node(node).size, node)))
    assert api.find(tree, 0, spec, 5) == api.FindResult(expected[:5], count, True)
    assert api.find(tree, scope, spec, 0) == api.FindResult((), count, True)
    assert api.find(tree, scope, spec) == api.FindResult(expected, count, False)


def test_parallel_find_resolves_owner_candidates_from_all_workers(tmp_path: Path) -> None:
    count, limit = 17_000, 4
    entries = [MockEntry(tmp_path, api.EntryKind.DIR)]
    entries.extend(
        MockEntry(tmp_path / f"entry{index}", size=index + 1, owner_uid=100 + index % 2)
        for index in range(count)
    )
    backend = make_mock_backend(MockSpec(entries, owner_names={100: "alice", 101: "bob"}))
    tree = api.scan(api.ScanRequest([tmp_path], owner=api.OwnerMode.LAZY), backend=backend).tree
    result = api.find(tree, 0, query.parse("type:file owner:alice").to_filter_spec(), limit)
    assert result.total == count // 2
    assert result.truncated
    assert [tree.name(node) for node in result.matches] == [
        f"entry{count - 2 - offset * 2}" for offset in range(limit)
    ]
    assert backend.owner_resolution_calls == _CANDIDATE_OWNERS


def test_cancelled_search_returns_no_partial_result(tmp_path: Path) -> None:
    tree = TreeBuilder.flat(tmp_path / "search", 10)
    token = api.CancelToken()
    assert not token.cancelled
    token.cancel()
    assert token.cancelled
    with pytest.raises(api.Cancelled, match="search cancelled"):
        api.find(tree, 0, api.FilterSpec(), cancel=token)
    with pytest.raises(IndexError):
        api.find(tree, len(tree), api.FilterSpec())
    with pytest.raises(ValueError, match="non-negative"):
        api.find(tree, 0, api.FilterSpec(), limit=-1)
