"""A snapshot benchmark report must establish both operations and the byte cap."""

import json
from pathlib import Path

import pytest

from tools.snapshot_bench_check import check


@pytest.mark.parametrize(
    ("save", "load", "file_bytes", "expected"),
    [
        (1500, 1500, 25_000_000, True),
        (1501, 1, 1, False),
        (1, 1501, 1, False),
        (1, 1, 25_000_001, False),
        (1, 1, 0, False),
        (1, None, 1, False),
    ],
)
def test_snapshot_bench_requires_both_timings_and_file_budget(
    tmp_path: Path, save: int, load: int | None, file_bytes: int, expected: bool
) -> None:
    report = tmp_path / "report.json"
    records = [
        {
            "name": f"BM_SaveLoad1M/load:{index}/real_time",
            "real_time": elapsed,
            "time_unit": "ms",
            "file_bytes": file_bytes,
        }
        for index, elapsed in enumerate((save, load))
        if elapsed is not None
    ]
    report.write_text(json.dumps({"benchmarks": records}), encoding="utf-8")
    assert check(report) is expected
