"""Compare one tools/perf_measure.py report with the limits in tests/perf/targets.toml."""

import argparse
import json
import math
import tomllib
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Result:
    """One target's measurement and the limit that applied to it."""

    area: str
    metric: str
    unit: str
    value: float | None
    limit: float
    higher: bool

    @property
    def passed(self) -> bool:
        """Fail a missing or invalid measurement like a missed limit."""
        if self.value is None or not math.isfinite(self.value) or self.value < 0:
            return False
        return self.value >= self.limit if self.higher else self.value <= self.limit


def _benchmark(measured: dict[str, float], prefix: str) -> float | None:
    """Match a whole name segment, so Sort1M/1 does not also select Sort1M/10."""
    samples = [value for name, value in measured.items() if f"{name}/".startswith(f"{prefix}/")]
    return max(samples, default=None)


def evaluate(targets: dict[str, object], report: dict[str, object]) -> list[Result]:
    """Apply every target that this platform has."""
    platform, factor = str(report["platform"]), float(str(report["runner_factor"]))
    if not math.isfinite(factor) or factor < 1:
        raise ValueError("the runner factor must be at least 1")
    values, benchmarks = report["values"], report["benchmarks"]
    entries = targets["target"]
    if not isinstance(values, dict) or not isinstance(benchmarks, dict):
        raise TypeError("the report has no measurements")
    if not isinstance(entries, list) or not entries:
        raise ValueError("the targets file is empty")
    results = []
    for target in entries:
        limit = target["limit"]
        if isinstance(limit, dict):
            if platform not in limit:
                continue
            limit = limit[platform]
        better = target.get("better", "lower")
        if better not in {"lower", "higher"}:
            raise ValueError(f"{target['id']}: better must be lower or higher")
        higher = better == "higher"
        if target.get("scaled", False):
            limit = limit / factor if higher else limit * factor
        if "read" in target:
            # Without this measurement, the original limit applies.
            limit += max(0.0, values.get(target["read"], 0.0) - target["read_included"])
        if target.get("reference") in values:
            limit = target["reference_ratio"] * values[target["reference"]]
        value = (
            _benchmark(benchmarks, target["benchmark"])
            if "benchmark" in target
            else values.get(target["id"])
        )
        results.append(
            Result(target["area"], target["metric"], target["unit"], value, limit, higher)
        )
    return results


def render(results: list[Result], report: dict[str, object]) -> str:
    """Return a Markdown table for the job summary."""
    lines = [
        f"## Performance on {report['platform']}",
        "",
        f"Runner factor {float(str(report['runner_factor'])):.2f}",
        "",
        "| Area | Metric | Result | Limit | Status |",
        "| --- | --- | ---: | ---: | --- |",
    ]
    for item in results:
        value = "missing" if item.value is None else f"{item.value:,.4g} {item.unit}"
        sign = ">=" if item.higher else "<="
        status = "pass" if item.passed else "**FAIL**"
        lines.append(
            f"| {item.area} | {item.metric} | {value} | {sign} {item.limit:,.4g} {item.unit} "
            f"| {status} |"
        )
    values = report["values"]
    if isinstance(values, dict) and "system_reader" in values:
        seconds = values["system_reader"]
        lines += [
            "",
            f"The system's own reader needed {seconds:,.4g} s for the warm scan's folders",
        ]
    if isinstance(values, dict) and "walk_scan_uncached" in values:
        seconds = values["walk_scan_uncached"]
        lines += ["", f"Not checked: 1M entries that exceed the metadata cache, {seconds:,.4g} s"]
    return "\n".join(lines) + "\n"


def main() -> int:
    """Return 1 for a missed or missing target and 2 for invalid input."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--targets", type=Path, default=Path("tests/perf/targets.toml"))
    parser.add_argument("--summary", type=Path, help="Append the table to this file.")
    args = parser.parse_args()
    try:
        report = json.loads(args.report.read_text(encoding="utf-8"))
        results = evaluate(tomllib.loads(args.targets.read_text(encoding="utf-8")), report)
        table = render(results, report)
        print(table)
        if args.summary is not None:
            with args.summary.open("a", encoding="utf-8") as stream:
                stream.write(table)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(2, f"{error}\n")
    return int(not all(item.passed for item in results))


if __name__ == "__main__":
    raise SystemExit(main())
