"""Auto-selection always leaves at least one distinct member of a group."""

from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from dafree import api
from dafree.api.testing import MockEntry, MockSpec, make_mock_backend


@given(
    st.lists(st.tuples(st.booleans(), st.one_of(st.none(), st.integers(1, 100))), min_size=1),
    st.sampled_from(list(api.KeepRule)),
)
def test_auto_select_never_selects_all(
    choices: list[tuple[bool, int | None]], rule: api.KeepRule
) -> None:
    root = Path.cwd() / "virtual-duplicates"
    folder = root / "selected-folder"
    paths = [(folder if inside else root) / str(i) for i, (inside, _) in enumerate(choices)]
    entries = [MockEntry(path, api.EntryKind.DIR) for path in (root, folder)]
    entries.extend(
        MockEntry(path, mtime=mtime) for path, (_, mtime) in zip(paths, choices, strict=True)
    )
    request = api.ScanRequest([root], threads=1)
    tree = api.scan(request, backend=make_mock_backend(MockSpec(entries))).tree
    files = tuple(node for path in paths if (node := tree.find_path(path)) is not None)
    assert len(files) == len(choices)
    group = api.DupGroup(0, b"", files)

    if rule in (api.KeepRule.IN_FOLDER, api.KeepRule.NOT_IN_FOLDER):
        inside = rule is api.KeepRule.IN_FOLDER
        expected = tuple(
            node
            for node, (member_inside, _) in zip(files, choices, strict=True)
            if member_inside != inside
        )
        if expected == files:
            with pytest.raises(ValueError, match="every file"):
                api.auto_select(group, rule, tree=tree, folder=folder)
        else:
            assert api.auto_select(group, rule, tree=tree, folder=folder) == expected
    else:
        selected = api.auto_select(group, rule, tree=tree)
        assert set(selected) < set(files)
        assert len(selected) == len(files) - 1
