"""Compare scoped native matches against an independent predicate."""

from pathlib import Path
from tempfile import TemporaryDirectory

from hypothesis import given
from hypothesis import strategies as st

from dafree import api, query
from dafree.api.testing import MockEntry, MockSpec, make_mock_backend


@given(
    st.lists(st.tuples(st.booleans(), st.integers(0, 4096), st.booleans()), max_size=35),
    st.integers(0, 4096),
    st.sampled_from(("all", "inside", "outside")),
    st.one_of(st.none(), st.integers(0, 40)),
    st.booleans(),
)
def test_find_equals_python_filter(
    values: list[tuple[bool, int, bool]],
    minimum: int,
    location: str,
    limit: int | None,
    include_hidden: bool,
) -> None:
    with TemporaryDirectory() as folder:
        root = Path(folder)
        subdirs = (root / "outside", root / "inside")
        entries = [MockEntry(root, api.EntryKind.DIR)]
        entries.extend(MockEntry(dirpath, api.EntryKind.DIR) for dirpath in subdirs)
        expectations: list[tuple[Path, int]] = []
        for index, (inside, size, hidden) in enumerate(values):
            extension = "txt" if index % 2 else "bin"
            path = subdirs[int(inside)] / f"entry{index}.{extension}"
            entries.append(MockEntry(path, size=size, hidden=hidden))
            if (
                location in {"all", path.parent.name}
                and (include_hidden or not hidden)
                and (extension == "txt" or size >= minimum)
            ):
                expectations.append((path, size))
        backend = make_mock_backend(MockSpec(entries))
        tree = api.scan(api.ScanRequest([root], threads=1), backend=backend).tree
        scope = tree.roots()[0] if location == "all" else tree.find_path(root / location)
        assert scope is not None
        expected: list[tuple[int, int]] = []
        for path, size in expectations:
            node = tree.find_path(path)
            assert node is not None
            expected.append((size, node))
        expected.sort(key=lambda row: (-row[0], row[1]))
        optional = "" if include_hidden else " -flag:hidden"
        spec = query.parse(f"type:file (ext:txt OR size>={minimum}B){optional}").to_filter_spec()
        selected = tuple(node for _, node in expected[:limit])
        assert api.find(tree, scope, spec, limit) == api.FindResult(
            selected, len(expected), len(selected) < len(expected)
        )
