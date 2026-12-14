"""Localized scan data shared by the standalone report formats."""

from collections.abc import Callable
from dataclasses import dataclass
from html import escape

from dafree import api
from dafree.i18n import N_

_CHART_LIMIT = 15
_MAX_BYTES = (1 << 64) - 1
_ARABIC_NUMBERS = str.maketrans("0123456789.,", "٠١٢٣٤٥٦٧٨٩\u066b\u066c")
type Translate = Callable[[str], str]


@dataclass(frozen=True, slots=True)
class RankedRow:
    """A ranked entry with the name and full native path."""

    name: str
    path: str
    size: int


def escaped_text(value: str) -> str:
    """Keep unreadable native bytes visible without producing invalid UTF-8."""
    return escape(value.encode("utf-8", "backslashreplace").decode("utf-8"), quote=True)


def _count(value: int, locale: str) -> str:
    number = f"{value:,}"
    if locale == "ar":
        return number.translate(_ARABIC_NUMBERS)
    return number.replace(",", ".") if locale == "de" else number


def size_text(value: int, locale: str) -> str:
    """Format a native size for the selected report language."""
    size = api.format_size(
        value, style=api.UnitStyle(decimal_separator="," if locale == "de" else ".")
    )
    return size.translate(_ARABIC_NUMBERS) if locale == "ar" else size


def ranked_rows(tree: api.Tree, scope: int, kind: api.TopKind, limit: int) -> list[RankedRow]:
    """Return the largest entries in the requested kind using native ranking."""
    selected = tree.node(scope)
    if kind is api.TopKind.FILES and not selected.flags & api.NodeFlags.DIR:
        ids = [scope] if limit else []
    else:
        ids = api.top_n(tree, scope, kind, min(limit, len(tree)))
    return [RankedRow(tree.name(node), tree.path(node), tree.node(node).size) for node in ids]


def summary(
    tree: api.Tree, scope: int, *, locale: str, translate: Translate
) -> tuple[list[str], tuple[tuple[str, str], ...]]:
    """Return the selected paths and their recorded totals."""
    node = tree.node(scope)
    targets = [tree.path(scope)] if scope else [tree.path(root) for root in tree.roots()]
    values = (
        (translate(N_("Size")), size_text(node.size, locale)),
        (translate(N_("Allocated")), size_text(node.alloc, locale)),
        (
            translate(N_("Files")),
            _count(node.files if node.flags & api.NodeFlags.DIR else 1, locale),
        ),
        (translate(N_("Folders")), _count(node.dirs, locale)),
    )
    return targets, values


def chart_rows(
    tree: api.Tree, scope: int, translate: Translate
) -> tuple[tuple[str, list[tuple[str, int]]], ...]:
    """Return the bounded extension and modification-age series."""
    extensions = api.ext_breakdown(tree, scope)
    no_extension = translate(N_("(no extension)"))
    ext_rows = [(row.ext or no_extension, row.size) for row in extensions[:_CHART_LIMIT]]
    if len(extensions) > _CHART_LIMIT:
        other = min(_MAX_BYTES, sum(row.size for row in extensions[_CHART_LIMIT:]))
        ext_rows.append((translate(N_("Other")), other))
    buckets = api.default_age_buckets(translate=translate)
    now = min(max(tree.meta().finished_at, 0), (1 << 32) - 1)
    age_rows = api.age_histogram(tree, scope, buckets=buckets, now=now)
    ages = [
        (row.label if row.bucket < len(buckets) else translate(N_("Unknown")), row.size)
        for row in age_rows
    ]
    return (
        (translate(N_("Extensions by size")), ext_rows),
        (translate(N_("Size by age")), ages),
    )
