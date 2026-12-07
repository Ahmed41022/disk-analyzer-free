"""Compare recorded scans and page the immutable results."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from enum import IntEnum

from dafree import _core
from dafree.api.tree import Tree


class DiffStatus(IntEnum):
    """How a recorded path changed."""

    ADDED = _core.DiffStatus.ADDED.value
    REMOVED = _core.DiffStatus.REMOVED.value
    GROWN = _core.DiffStatus.GROWN.value
    SHRUNK = _core.DiffStatus.SHRUNK.value
    UNCHANGED = _core.DiffStatus.UNCHANGED.value


class DiffSortKey(IntEnum):
    """Columns that can sort siblings in the comparison view."""

    NAME = _core.DiffSortKey.NAME.value
    OLD_SIZE = _core.DiffSortKey.OLD_SIZE.value
    NEW_SIZE = _core.DiffSortKey.NEW_SIZE.value
    DELTA = _core.DiffSortKey.DELTA.value
    DELTA_PERCENT = _core.DiffSortKey.DELTA_PERCENT.value
    STATUS = _core.DiffSortKey.STATUS.value


@dataclass(frozen=True, slots=True)
class DiffRow:
    """One visible row or one entry in a traversal of the comparison."""

    id: int
    depth: int
    has_children: bool
    expanded: bool
    name: str
    old_size: int
    new_size: int
    delta: int
    delta_percent: float | None
    status: DiffStatus


def _row(value: _core.DiffRow, *, depth: int | None = None) -> DiffRow:
    return DiffRow(
        value.id,
        value.depth if depth is None else depth,
        value.has_children,
        value.expanded,
        value.name,
        value.old_size,
        value.new_size,
        value.delta,
        value.delta_percent,
        DiffStatus(value.status.value),
    )


class DiffTree:
    """Comparison data with no dependency on the original tree lifetimes."""

    def __init__(self, native: _core.DiffTree) -> None:
        self._native = native

    def paths(self, separator: str) -> Iterator[tuple[str, DiffRow]]:
        """Yield recorded paths in depth-first order, with one iterator per ancestor."""
        pending = [(iter(range(*self._native.children(0))), "")]
        while pending:
            ids, parent = pending[-1]
            node = next(ids, None)
            if node is None:
                pending.pop()
                continue
            row = _row(self._native.row(node), depth=len(pending) - 1)
            path = parent + row.name
            yield path, row
            if row.has_children:
                prefix = path if path.endswith(separator) else path + separator
                pending.append((iter(range(*self._native.children(node))), prefix))

    def view(self) -> DiffView:
        """Create a view with independent expansion, filtering and sorting."""
        return DiffView(_core.DiffView(self._native))


class DiffView:
    """Page visible rows without making a Python object for every compared path."""

    def __init__(self, native: _core.DiffView) -> None:
        self._native = native

    def __len__(self) -> int:
        return self._native.row_count()

    def rows(self, start: int, count: int) -> list[DiffRow]:
        """Copy up to 500 visible rows."""
        return [_row(value) for value in self._native.rows(start, count)]

    def set_expanded(self, entry: DiffRow, expanded: bool) -> None:
        """Change the expansion of a visible directory."""
        if expanded:
            self._native.expand(entry.id)
        else:
            self._native.collapse(entry.id)

    def set_sort(self, key: DiffSortKey, descending: bool = False) -> None:
        """Sort siblings without changing the comparison hierarchy."""
        self._native.set_sort(_core.DiffSortKey(key.value), descending)

    def set_status(self, status: DiffStatus | None) -> None:
        """Keep status matches and the ancestors leading to them."""
        native = None if status is None else _core.DiffStatus(status.value)
        self._native.set_status_filter(native)


def compare_trees(
    old: Tree, new: Tree, *, min_abs_delta: int = 0, prune_unchanged: bool = True
) -> DiffTree:
    """Compare recorded paths and optionally prune rows below a logical-byte delta."""
    return DiffTree(_core.compare_trees(old._native, new._native, prune_unchanged, min_abs_delta))
