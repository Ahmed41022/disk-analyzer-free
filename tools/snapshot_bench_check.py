"""Enforce the million-node snapshot save, load and file-size budgets."""

import argparse
import json
from pathlib import Path

from tools.bench_compare import benchmark_medians

_LIMIT_MS = 1_500.0
_LIMIT_BYTES = 25_000_000


def check(path: Path) -> bool:
    """Accept only reports with both timings and valid sizes for every trial."""
    times = benchmark_medians(path)
    rows = json.loads(path.read_text(encoding="utf-8"))["benchmarks"]
    passed = True
    for argument, operation in ((0, "save"), (1, "load")):
        name = f"BM_SaveLoad1M/load:{argument}/real_time"
        elapsed = times.get(name, float("inf"))
        sizes = [
            row.get("file_bytes", 0)
            for row in rows
            if row.get("run_name", row["name"]) == name and row.get("run_type") != "aggregate"
        ]
        valid = (
            elapsed <= _LIMIT_MS and bool(sizes) and all(0 < size <= _LIMIT_BYTES for size in sizes)
        )
        print(
            f"Snapshot {operation}: {elapsed:.3f} ms, {max(sizes, default=0):,.0f} bytes "
            f"({'PASS' if valid else 'FAIL'})"
        )
        passed = passed and valid
    return passed


def main() -> int:
    """Return nonzero when the report is invalid or a budget was exceeded."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    try:
        return int(not check(args.report))
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
