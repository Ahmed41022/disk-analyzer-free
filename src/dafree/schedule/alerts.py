"""Parse and evaluate scheduled scan alerts against recorded native metrics."""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

from dafree import api


@dataclass(frozen=True, slots=True)
class TotalAbove:
    bytes: int


@dataclass(frozen=True, slots=True)
class FreeBelow:
    bytes: int


@dataclass(frozen=True, slots=True)
class FreePctBelow:
    pct: float


@dataclass(frozen=True, slots=True)
class GrowthAbove:
    bytes: int


@dataclass(frozen=True, slots=True)
class GrowthPctAbove:
    pct: float


@dataclass(frozen=True, slots=True)
class PathAbove:
    path: str
    bytes: int


type AlertRule = TotalAbove | FreeBelow | FreePctBelow | GrowthAbove | GrowthPctAbove | PathAbove


@dataclass(frozen=True, slots=True)
class AlertHit:
    """A triggered rule and its observed byte count or percentage."""

    rule: AlertRule
    value: int | float


_PERCENT = re.compile(r"(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)\s*%")
_SIZE = re.compile(r"(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)\s*(?:[a-zA-Z]+)?")


def _size(text: str) -> int:
    if not _SIZE.fullmatch(text):
        raise ValueError("Expected a nonnegative byte size")
    try:
        return api.parse_size(text)
    except (ValueError, OverflowError, IndexError) as error:
        raise ValueError("Invalid byte size") from error


def _pct(text: str) -> float:
    if not _PERCENT.fullmatch(text):
        raise ValueError("Expected a nonnegative percentage")
    value = float(text.removesuffix("%").strip())
    if not math.isfinite(value):
        raise ValueError("Percentage is too large")
    return value


def parse_alert(text: str) -> AlertRule:
    """Parse total>, free<, growth>, or path:PATH> thresholds."""
    text = text.strip()
    if text[:5].casefold() == "path:":
        path, separator, threshold = text[5:].rpartition(">")
        if not separator or not path or "\0" in path:
            raise ValueError("Expected path:PATH>SIZE")
        return PathAbove(path, _size(threshold.strip()))
    for prefix, kind in (
        ("total>", TotalAbove),
        ("free<", FreeBelow),
        ("growth>", GrowthAbove),
    ):
        if text[: len(prefix)].casefold() == prefix:
            threshold = text[len(prefix) :].strip()
            if threshold.endswith("%"):
                if kind is TotalAbove:
                    raise ValueError("Total requires a byte size")
                return (
                    FreePctBelow(_pct(threshold))
                    if kind is FreeBelow
                    else GrowthPctAbove(_pct(threshold))
                )
            return kind(_size(threshold))
    raise ValueError("Expected total>, free<, growth>, or path:PATH> alert")


def _format_pct(pct: float) -> str:
    if not math.isfinite(pct) or pct < 0:
        raise ValueError("Percentage must be finite and nonnegative")
    return f"{Decimal(str(pct)):f}%"


def format_alert(rule: AlertRule) -> str:
    """Return a canonical expression that can be parsed back without losing the path."""
    match rule:
        case TotalAbove(size):
            return f"total>{size}B"
        case FreeBelow(size):
            return f"free<{size}B"
        case FreePctBelow(pct):
            return f"free<{_format_pct(pct)}"
        case GrowthAbove(size):
            return f"growth>{size}B"
        case GrowthPctAbove(pct):
            return f"growth>{_format_pct(pct)}"
        case PathAbove(path, size):
            return f"path:{path}>{size}B"


def evaluate(
    rules: Sequence[AlertRule], tree: api.Tree, prev: api.Tree | None, vol: api.VolumeInfo | None
) -> list[AlertHit]:
    """Evaluate strict thresholds in input order, omitting unavailable measurements."""
    total = tree.node(0).size
    previous = prev.node(0).size if prev is not None else None
    hits: list[AlertHit] = []
    for rule in rules:
        match rule:
            case TotalAbove(size) if total > size:
                hits.append(AlertHit(rule, total))
            case FreeBelow(size) if vol is not None and vol.total > 0 and vol.free < size:
                hits.append(AlertHit(rule, vol.free))
            case FreePctBelow(pct) if vol is not None and vol.total > 0:
                value = Fraction(vol.free * 100, vol.total)
                if value < Fraction(str(pct)):
                    hits.append(AlertHit(rule, float(value)))
            case GrowthAbove(size) if previous is not None and total - previous > size:
                hits.append(AlertHit(rule, total - previous))
            case GrowthPctAbove(pct) if previous is not None and previous > 0:
                value = Fraction((total - previous) * 100, previous)
                if value > Fraction(str(pct)):
                    hits.append(AlertHit(rule, float(value)))
            case PathAbove(path, size):
                node = tree.find_path(path)
                if node is not None and (value_bytes := tree.node(node).size) > size:
                    hits.append(AlertHit(rule, value_bytes))
    return hits


def newest_snapshot(snapshot_dir: Path) -> api.Tree | None:
    """Load the newest valid snapshot by scan completion time, with stable name ties."""
    candidates: list[tuple[int, int, str, Path]] = []
    try:
        paths = list(snapshot_dir.iterdir())
    except OSError:
        return None
    for path in paths:
        if path.suffix.casefold() != ".dafsnap":
            continue
        try:
            if path.is_symlink() or not path.is_file():
                continue
            header = api.read_snapshot_header(path)
        except (OSError, api.DafreeError):
            continue
        candidates.append((-header.meta.finished_at, -header.created_at, path.name, path))
    for _, _, _, path in sorted(candidates):
        try:
            return api.load_snapshot(path)
        except (OSError, api.DafreeError):
            continue
    return None
