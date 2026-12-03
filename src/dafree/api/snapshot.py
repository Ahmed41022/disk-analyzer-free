"""Save and inspect portable native scan snapshots."""

import os
from dataclasses import dataclass

from dafree import _core
from dafree.api.tree import Tree
from dafree.api.types import ScanMeta, _absolute, _meta


@dataclass(frozen=True)
class SnapshotHeader:
    """Provenance and scan metadata read without expanding the snapshot body."""

    format_version: int
    app_version: str
    created_at: int
    host: str
    os: str
    root_paths: tuple[str, ...]
    node_count: int
    name_encoding: str
    meta: ScanMeta


def save_snapshot(tree: Tree, path: str | os.PathLike[str], *, overwrite: bool = True) -> None:
    """Atomically publish a coherent snapshot with the requested overwrite policy."""
    _core.save_snapshot(tree._native, _absolute(path), overwrite=overwrite)


def load_snapshot(path: str | os.PathLike[str]) -> Tree:
    """Load a validated snapshot whose entries cannot be used for file actions."""
    return Tree(_core.load_snapshot(_absolute(path)))


def read_snapshot_header(path: str | os.PathLike[str]) -> SnapshotHeader:
    """Check the file checksum and return its header without decompressing the tree."""
    value = _core.read_snapshot_header(_absolute(path))
    return SnapshotHeader(
        value.format_version,
        value.app_version,
        value.created_at,
        value.host,
        value.os,
        tuple(value.root_paths),
        value.node_count,
        value.name_encoding,
        _meta(value.meta),
    )
