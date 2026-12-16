"""Scheduled alerts use exact native byte counts and strict thresholds."""

from dataclasses import replace
from pathlib import Path

import pytest

from dafree import api
from dafree.api.testing import MockEntry, MockSpec, make_mock_backend
from dafree.schedule import alerts
from dafree.schedule.alerts import (
    FreeBelow,
    FreePctBelow,
    GrowthAbove,
    GrowthPctAbove,
    PathAbove,
    TotalAbove,
    evaluate,
    format_alert,
    newest_snapshot,
    parse_alert,
)


def _tree(root: Path, size: int) -> api.Tree:
    backend = make_mock_backend(
        MockSpec([MockEntry(root, api.EntryKind.DIR), MockEntry(root / "雪.bin", size=size)])
    )
    return api.scan(api.ScanRequest([root]), backend=backend).tree


def test_alert_total_above(tmp_path: Path) -> None:
    size = 2**53 + 1
    tree = _tree(tmp_path / "scan", size)
    rules = [TotalAbove(size), TotalAbove(size - 1), TotalAbove(size + 1)]
    assert evaluate(rules, tree, None, None) == [alerts.AlertHit(rules[1], size)]


def test_alert_growth_pct_with_prev(tmp_path: Path) -> None:
    root = tmp_path / "scan"
    before, after = _tree(root, 100), _tree(root, 111)
    rules = [GrowthPctAbove(10), GrowthPctAbove(11), GrowthAbove(10), GrowthAbove(11)]
    assert evaluate(rules, after, before, None) == [
        alerts.AlertHit(rules[0], 11.0),
        alerts.AlertHit(rules[2], 11),
    ]
    assert evaluate(rules, after, None, None) == []
    assert evaluate([GrowthPctAbove(0)], after, _tree(root, 0), None) == []
    assert evaluate(rules, before, after, None) == []


def test_alert_free_below(tmp_path: Path) -> None:
    tree = _tree(tmp_path / "scan", 1)
    vol = api.VolumeInfo(total=200, free=19)
    rules = [FreeBelow(19), FreePctBelow(10), FreeBelow(20), FreePctBelow(9.5)]
    assert evaluate(rules, tree, None, vol) == [
        alerts.AlertHit(rules[1], 9.5),
        alerts.AlertHit(rules[2], 19),
    ]
    assert evaluate(rules, tree, None, None) == []
    assert evaluate([FreePctBelow(10), FreeBelow(10)], tree, None, api.VolumeInfo()) == []


def test_alert_path_and_order(tmp_path: Path) -> None:
    root = tmp_path / "scan"
    tree = _tree(root, 100)
    rules = [
        PathAbove(str(root / "missing"), 0),
        PathAbove(str(root / "雪.bin"), 99),
        TotalAbove(99),
        PathAbove(str(root), 100),
        PathAbove(str(root), 0),
    ]
    assert evaluate(rules, tree, None, None) == [
        alerts.AlertHit(rules[1], 100),
        alerts.AlertHit(rules[2], 100),
        alerts.AlertHit(rules[4], 100),
    ]


def test_percentage_comparison_uses_native_byte_precision(tmp_path: Path) -> None:
    size = 2**60
    root = tmp_path / "scan"
    previous, current = _tree(root, size), _tree(root, size * 2 + 1)
    rules = [GrowthPctAbove(100), FreePctBelow(50)]
    volume = api.VolumeInfo(total=size * 2, free=size - 1)
    hits = evaluate(rules, current, previous, volume)
    assert [hit.rule for hit in hits] == rules


@pytest.mark.parametrize(
    ("expression", "rule"),
    [
        ("total>500GB", TotalAbove(500 * 1024**3)),
        ("free<1.5GiB", FreeBelow(3 * 1024**3 // 2)),
        ("free<12.5%", FreePctBelow(12.5)),
        ("growth>1KB", GrowthAbove(1024)),
        ("growth>10%", GrowthPctAbove(10)),
        ("path:C:\\Users\\雪>10B", PathAbove("C:\\Users\\雪", 10)),
        ("path:/a>b>2B", PathAbove("/a>b", 2)),
    ],
)
def test_alert_parse_roundtrip(expression: str, rule: alerts.AlertRule) -> None:
    assert parse_alert(expression) == rule
    assert parse_alert(format_alert(rule)) == rule


@pytest.mark.parametrize(
    "expression",
    [
        "",
        "total>10%",
        "free<-1",
        "growth>NaN%",
        "path:>2B",
        "path:x",
        "free>1B",
        "total>1wat",
        "total>999999999999999999999999999999B",
    ],
)
def test_invalid_alert(expression: str) -> None:
    with pytest.raises(ValueError):
        parse_alert(expression)


def test_newest_snapshot_uses_completion_time_and_skips_bad_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "scan"
    older, newer = _tree(root, 1), _tree(root, 2)
    first, second, broken = (tmp_path / name for name in ("z.dafsnap", "a.dafsnap", "bad.dafsnap"))
    api.save_snapshot(older, first)
    api.save_snapshot(newer, second)
    broken.write_bytes(b"invalid")
    (tmp_path / "directory.dafsnap").mkdir()
    read_header = api.read_snapshot_header

    def header(path: Path) -> api.SnapshotHeader:
        result = read_header(path)
        return replace(result, meta=replace(result.meta, finished_at=20 if path == first else 10))

    monkeypatch.setattr(api, "read_snapshot_header", header)
    found = newest_snapshot(tmp_path)
    assert found is not None
    assert found.node(0).size == 1


def test_newest_snapshot_falls_back_when_body_is_unavailable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tree = _tree(tmp_path / "scan", 4)
    first, second = tmp_path / "a.dafsnap", tmp_path / "b.dafsnap"
    api.save_snapshot(tree, first)
    api.save_snapshot(tree, second)
    read_header, load = api.read_snapshot_header, api.load_snapshot

    def header(path: Path) -> api.SnapshotHeader:
        result = read_header(path)
        return replace(result, meta=replace(result.meta, finished_at=20))

    def load_snapshot(path: Path) -> api.Tree:
        if path == first:
            raise OSError("unavailable")
        return load(path)

    monkeypatch.setattr(api, "read_snapshot_header", header)
    monkeypatch.setattr(api, "load_snapshot", load_snapshot)
    assert newest_snapshot(tmp_path) is not None
    assert newest_snapshot(tmp_path / "missing") is None
