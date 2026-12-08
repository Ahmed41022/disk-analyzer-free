"""Choose which files to select from a duplicate group."""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from dafree.api.analysis import DupGroup
    from dafree.api.tree import Tree


class KeepRule(StrEnum):
    """Choose which group members to keep unselected."""

    OLDEST = "oldest"
    NEWEST = "newest"
    SHORTEST_PATH = "shortest_path"
    LONGEST_PATH = "longest_path"
    IN_FOLDER = "in_folder"
    NOT_IN_FOLDER = "not_in_folder"


def auto_select(
    group: DupGroup, rule: KeepRule, *, tree: Tree, folder: Path | None = None
) -> tuple[int, ...]:
    """Return selected IDs in group order, keeping at least one distinct file.

    Use the originating scan tree for paths and modification times. Folder
    rules keep all matches and raise ValueError when no member matches.
    """
    files = tuple(dict.fromkeys(group.files))
    if not files:
        return ()
    paths = {node: tree.path(node) for node in files}
    if rule in (KeepRule.IN_FOLDER, KeepRule.NOT_IN_FOLDER):
        if folder is None or not folder.is_absolute():
            raise ValueError("Folder rules require an absolute folder path.")
        keep_inside = rule is KeepRule.IN_FOLDER
        selected = tuple(
            node for node in files if Path(paths[node]).is_relative_to(folder) != keep_inside
        )
        if len(selected) == len(files):
            raise ValueError("The rule would select every file in the group.")
        return selected

    def rank(node: int) -> tuple[bool, int, str]:
        if rule in (KeepRule.OLDEST, KeepRule.NEWEST):
            value = tree.node(node).mtime
        elif rule in (KeepRule.SHORTEST_PATH, KeepRule.LONGEST_PATH):
            value = len(paths[node])
        else:
            raise ValueError("Unknown keep rule.")
        direction = -1 if rule in (KeepRule.NEWEST, KeepRule.LONGEST_PATH) else 1
        return (value is None, direction * (value or 0), paths[node])

    kept = min(files, key=rank)
    return tuple(node for node in files if node != kept)
