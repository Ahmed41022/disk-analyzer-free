"""Performance tools produce reproducible input and fail measurable regressions."""

import hashlib
import importlib.util
import io
import json
import struct
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from tools import gen_fixtures, perf_measure
from tools.perf_measure import file_table_extents

ROOT = Path(__file__).parents[2]
SMALL_NODES = 1000
REGRESSION = 120
ALLOWED_CHANGE = 114
_BENCH_SPEC = importlib.util.spec_from_file_location(
    "bench_compare_test", ROOT / "tools" / "bench_compare.py"
)
assert _BENCH_SPEC is not None and _BENCH_SPEC.loader is not None
bench_compare = importlib.util.module_from_spec(_BENCH_SPEC)
sys.modules[_BENCH_SPEC.name] = bench_compare
_BENCH_SPEC.loader.exec_module(bench_compare)


def _run(script: str, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 -- local tools with explicit arguments and test-owned paths
        [sys.executable, str(ROOT / "tools" / script), *arguments],
        capture_output=True,
        text=True,
        check=False,
    )


def _manifest_listing(out: Path) -> dict[str, int | str]:
    digest = hashlib.sha256()
    files = dirs = total = 0
    for path in sorted(out.rglob("*"), key=lambda value: value.relative_to(out).as_posix()):
        if path.name == "manifest.json":
            continue
        directory = path.is_dir()
        size = 0 if directory else path.stat().st_size
        dirs += int(directory)
        files += int(not directory)
        total += size
        row = [path.relative_to(out).as_posix(), "dir" if directory else "file", size]
        digest.update((json.dumps(row, separators=(",", ":")) + "\n").encode())
    return {"files": files, "dirs": dirs, "total_size": total, "listing_sha256": digest.hexdigest()}


def test_gen_fixtures_deterministic(tmp_path: Path) -> None:
    """Two fresh outputs have identical manifests and independently verified listings."""
    manifests = []
    for name in ("first", "second"):
        out = tmp_path / name
        result = _run("gen_fixtures.py", "--preset", "small", "--out", str(out))
        assert result.returncode == 0, result.stderr
        manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
        listing = _manifest_listing(out)
        for key, value in listing.items():
            assert manifest[key] == value
        assert manifest["files"] + manifest["dirs"] + 1 == SMALL_NODES
        assert manifest["dirs"] + 1 == SMALL_NODES // 10
        manifests.append(manifest)
    assert manifests[0] == manifests[1]


def test_gen_fixtures_refuses_existing_output(tmp_path: Path) -> None:
    """The generator cannot overwrite even an existing empty output directory."""
    marker = tmp_path / "keep"
    marker.write_bytes(b"preserve")
    result = _run("gen_fixtures.py", "--preset", "small", "--out", str(tmp_path))
    assert result.returncode != 0
    assert list(tmp_path.iterdir()) == [marker]
    assert marker.read_bytes() == b"preserve"


def test_gen_fixtures_refuses_link_ancestors(tmp_path: Path) -> None:
    """An output beneath a symlink cannot create files in its target."""
    actual = tmp_path / "actual"
    actual.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(actual, target_is_directory=True)
    result = _run("gen_fixtures.py", "--preset", "small", "--out", str(alias / "out"))
    assert result.returncode != 0
    assert not list(actual.iterdir())


def _benchmark(path: Path, values: list[int], *, unit: str = "ms", name: str = "scan") -> None:
    path.write_text(
        json.dumps(
            {
                "benchmarks": [
                    {"name": name, "real_time": value, "time_unit": unit} for value in values
                ]
            }
        ),
        encoding="utf-8",
    )


@pytest.mark.parametrize("head_time,expected", [(REGRESSION, 1), (ALLOWED_CHANGE, 0)])
def test_bench_compare_detects_regression(tmp_path: Path, head_time: int, expected: int) -> None:
    """Medians resist baseline outliers and the command reports a threshold breach."""
    base, head, summary = (tmp_path / name for name in ("base.json", "head.json", "summary.md"))
    _benchmark(base, [100, 100, 100, 100, 1000])
    _benchmark(head, [head_time * 1000] * 5, unit="us")
    result = _run(
        "bench_compare.py",
        "--gbench-base",
        str(base),
        "--gbench-head",
        str(head),
        "--summary",
        str(summary),
    )
    assert result.returncode == expected, result.stderr
    report = summary.read_text(encoding="utf-8")
    assert ("FAIL" if expected else "PASS") in report
    assert "100.000000" in report
    assert "Google Benchmark results compare supplied JSON files" in report


def test_bench_compare_missing_head_fails(tmp_path: Path) -> None:
    """A removed benchmark cannot silently disappear from regression coverage."""
    base, head, summary = (tmp_path / name for name in ("base.json", "head.json", "summary.md"))
    _benchmark(base, [100])
    _benchmark(head, [100], name="different")
    result = _run(
        "bench_compare.py",
        "--gbench-base",
        str(base),
        "--gbench-head",
        str(head),
        "--summary",
        str(summary),
    )
    assert result.returncode == 1
    assert "missing" in summary.read_text(encoding="utf-8")


@pytest.mark.parametrize("head_time,expected", [(REGRESSION, 1), (ALLOWED_CHANGE, 0)])
def test_bench_compare_round_reports(tmp_path: Path, head_time: int, expected: int) -> None:
    """Five separate native runs enforce the same median slowdown limit."""
    base, head = (tmp_path / name for name in ("base", "head"))
    base.mkdir()
    head.mkdir()
    for index, value in enumerate((100, 100, 100, 100, 1000)):
        _benchmark(base / f"{index}.json", [value])
        _benchmark(head / f"{index}.json", [head_time * 1000], unit="us")
    summary = tmp_path / "summary.md"
    result = _run(
        "bench_compare.py",
        "--gbench-base",
        str(base),
        "--gbench-head",
        str(head),
        "--summary",
        str(summary),
    )
    assert result.returncode == expected, result.stderr
    assert "100.000000" in summary.read_text(encoding="utf-8")


def test_benchmark_rounds_reject_missing_report(tmp_path: Path) -> None:
    """A partial benchmark collection cannot satisfy the timing gate."""
    for index in range(4):
        _benchmark(tmp_path / f"{index}.json", [100])
    with pytest.raises(ValueError, match="expected 5 benchmark round reports, found 4"):
        bench_compare.benchmark_medians(tmp_path)


def test_benchmark_rounds_reject_missing_case(tmp_path: Path) -> None:
    """Each benchmark case needs a timing in every round."""
    for index in range(4):
        _benchmark(tmp_path / f"{index}.json", [100])
    _benchmark(tmp_path / "4.json", [100], name="different")
    with pytest.raises(ValueError, match="missing timing rounds for different, scan"):
        bench_compare.benchmark_medians(tmp_path)


def test_bench_compare_aggregate_median_and_output_safety(tmp_path: Path) -> None:
    """Aggregate-only reports work, while existing summaries remain untouched."""
    source = tmp_path / "bench.json"
    source.write_text(
        json.dumps(
            {
                "benchmarks": [
                    {
                        "name": "scan_median",
                        "run_type": "aggregate",
                        "aggregate_name": "median",
                        "real_time": 100,
                        "time_unit": "ms",
                    },
                    {
                        "name": "scan_mean",
                        "run_type": "aggregate",
                        "aggregate_name": "mean",
                        "real_time": 1000,
                        "time_unit": "ms",
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    summary = tmp_path / "summary.md"
    arguments = (
        "--gbench-base",
        str(source),
        "--gbench-head",
        str(source),
        "--summary",
        str(summary),
    )
    assert _run("bench_compare.py", *arguments).returncode == 0
    original = summary.read_bytes()
    assert _run("bench_compare.py", *arguments).returncode != 0
    assert summary.read_bytes() == original


def test_executable_comparison_warmups_and_alternates(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Both binaries get a warmup, followed by five alternating measured runs."""
    calls: list[str] = []
    base_wall, head_wall = 100.0, 110.0

    def sample(executable: Path, fixture: Path, stats_path: Path) -> tuple[float, int]:
        calls.append(executable.name)
        return (base_wall if executable.name == "base" else head_wall, 80_000_000)

    monkeypatch.setattr(bench_compare, "_run_scan", sample)
    result = bench_compare.compare_executables(
        tmp_path / "base", tmp_path / "head", tmp_path, 5, threshold_pct=15, rss_threshold_pct=10
    )
    assert calls == [
        "base",
        "head",
        *(name for _ in range(5) for name in ("base", "head")),
    ]
    assert result.base_wall_ms == base_wall
    assert result.head_wall_ms == head_wall
    assert result.wall_change_pct == pytest.approx(10)
    assert result.rss_change_pct == 0
    assert not result.regression


def test_executable_comparison_without_base_checks_head_rss(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """First-PR mode runs one warmup plus five head scans and enforces the RSS ceiling."""
    calls = 0

    def sample(executable: Path, fixture: Path, stats_path: Path) -> tuple[float, int]:
        nonlocal calls
        calls += 1
        return (10.0, 120 * 1024 * 1024 + 1)

    monkeypatch.setattr(bench_compare, "_run_scan", sample)
    result = bench_compare.compare_executables(
        None, tmp_path / "head", tmp_path, 5, threshold_pct=15, rss_threshold_pct=10
    )
    expected_calls = 6
    assert calls == expected_calls
    assert result.base_wall_ms is result.base_rss_bytes is None
    assert result.regression
    report = bench_compare.render_cli_summary(
        result, has_base=False, threshold_pct=15, rss_threshold_pct=10
    )
    assert "no baseline" in report
    assert "FAIL" in report


def test_run_scan_uses_walk_without_progress_and_validates_stats(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The measured CLI workload stays stable and rejects malformed RSS samples."""
    observed: dict[str, object] = {}

    class Completed:
        returncode = 0
        stderr = b""

    def run(command: list[str], **kwargs: object) -> Completed:
        observed["command"] = command
        observed.update(kwargs)
        stats_path = Path(command[command.index("--stats-json") + 1])
        stats_path.write_text(
            json.dumps({"wall_ms": 12.5, "peak_rss_bytes": 4096}), encoding="utf-8"
        )
        return Completed()

    monkeypatch.setattr(bench_compare.subprocess, "run", run)
    assert bench_compare._run_scan(tmp_path / "dafree", tmp_path, tmp_path / "stats.json") == (
        12.5,
        4096,
    )
    command = observed["command"]
    assert isinstance(command, list)
    assert command[:5] == [str(tmp_path / "dafree"), "--progress", "never", "--format", "json"]
    assert command[command.index("--mode") + 1] == "walk"
    assert observed["stdout"] == bench_compare.subprocess.DEVNULL

    def malformed(command: list[str], **kwargs: object) -> Completed:
        stats_path = Path(command[command.index("--stats-json") + 1])
        stats_path.write_text('{"wall_ms": 12.5, "peak_rss_bytes": 4096.5}', encoding="utf-8")
        return Completed()

    monkeypatch.setattr(bench_compare.subprocess, "run", malformed)
    with pytest.raises(ValueError, match="positive integer"):
        bench_compare._run_scan(tmp_path / "dafree", tmp_path, tmp_path / "stats.json")


def test_bench_compare_first_pr_mode_reports_no_baseline(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The CLI accepts head plus fixture without base and writes a reviewable summary."""
    gbench = tmp_path / "bench.json"
    _benchmark(gbench, [100])
    summary = tmp_path / "summary.md"
    expected = bench_compare.CliComparison(None, 10.0, None, None, 80_000_000, None, False)
    observed: list[tuple[Path | None, Path, Path, int]] = []

    def compare_executables(  # noqa: PLR0913 -- Match the real function signature.
        base: Path | None,
        head: Path,
        fixture: Path,
        runs: int,
        *,
        threshold_pct: float,
        rss_threshold_pct: float,
    ) -> bench_compare.CliComparison:
        observed.append((base, head, fixture, runs))
        return expected

    monkeypatch.setattr(bench_compare, "compare_executables", compare_executables)
    assert (
        bench_compare.main(
            [
                "--head",
                str(tmp_path / "head"),
                "--fixture",
                str(tmp_path / "fixture"),
                "--gbench-base",
                str(gbench),
                "--gbench-head",
                str(gbench),
                "--summary",
                str(summary),
            ]
        )
        == 0
    )
    assert observed == [(None, tmp_path / "head", tmp_path / "fixture", 5)]
    report = summary.read_text(encoding="utf-8")
    assert "no baseline" in report
    assert "125829120 bytes" in report


@pytest.mark.parametrize(
    ("wall_ms", "rss_bytes", "regression"),
    [(115.0, 88_000_000, False), (115.001, 88_000_000, True), (115.0, 88_000_001, True)],
)
def test_executable_comparison_enforces_relative_limits(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    wall_ms: float,
    rss_bytes: int,
    regression: bool,
) -> None:
    def sample(executable: Path, fixture: Path, stats_path: Path) -> tuple[float, int]:
        return (100.0, 80_000_000) if executable.name == "base" else (wall_ms, rss_bytes)

    monkeypatch.setattr(bench_compare, "_run_scan", sample)
    result = bench_compare.compare_executables(
        tmp_path / "base",
        tmp_path / "head",
        tmp_path,
        1,
        threshold_pct=15,
        rss_threshold_pct=10,
    )
    assert result.regression is regression


_TARGETS = """
[[target]]
id = "start"
area = "Command line"
metric = "Start"
unit = "ms"
limit = 300
scaled = true

[[target]]
id = "rate"
area = "Duplicates"
metric = "Rate"
unit = "files/s"
limit = 1000
better = "higher"
scaled = true

[[target]]
id = "sort"
benchmark = "BM_Sort1M/1"
area = "Desktop"
metric = "Sort"
unit = "ms"
limit = { linux = 100 }

[[target]]
id = "scan"
area = "MFT scan"
metric = "Records"
unit = "s"
limit = 3
read = "only_read"
read_included = 0.5
reference = "other_reader"
reference_ratio = 1.5
"""


def _perf_check(
    tmp_path: Path, *, platform: str = "linux", factor: float = 2.0, **changes: object
) -> subprocess.CompletedProcess[str]:
    values = {"start": 600.0, "rate": 500.0, "scan": 3.0} | changes
    report = {
        "platform": platform,
        "runner_factor": factor,
        "values": {name: value for name, value in values.items() if value is not None},
        "benchmarks": {"BM_Sort1M/1/real_time": 100.0, "BM_Sort1M/10/real_time": 9999.0},
    }
    path, targets = tmp_path / "report.json", tmp_path / "targets.toml"
    path.write_text(json.dumps(report), encoding="utf-8")
    targets.write_text(_TARGETS, encoding="utf-8")
    return _run("perf_check.py", str(path), "--targets", str(targets))


def test_perf_check_scales_limits_in_both_directions(tmp_path: Path) -> None:
    """A runner twice as slow gets twice the time and half the rate, but no more."""
    result = _perf_check(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert _perf_check(tmp_path, start=600.1).returncode == 1
    assert _perf_check(tmp_path, rate=499.9).returncode == 1
    assert _perf_check(tmp_path, factor=1.0).returncode == 1


def test_perf_check_allows_for_the_time_that_only_reading_took(tmp_path: Path) -> None:
    assert _perf_check(tmp_path, scan=3.1).returncode == 1
    assert _perf_check(tmp_path, scan=3.1, only_read=0.4).returncode == 1
    assert _perf_check(tmp_path, scan=10.9, only_read=8.5).returncode == 0
    assert _perf_check(tmp_path, scan=11.1, only_read=8.5).returncode == 1


def test_perf_check_compares_with_another_reader(tmp_path: Path) -> None:
    """A slow computer gets more time and a fast one gets less than the fixed limit."""
    assert _perf_check(tmp_path, scan=12.0, other_reader=8.0).returncode == 0
    assert _perf_check(tmp_path, scan=12.1, other_reader=8.0).returncode == 1
    assert _perf_check(tmp_path, scan=1.6, other_reader=1.0).returncode == 1
    assert _perf_check(tmp_path, scan=1.0, other_reader=float("nan")).returncode == 1


def test_paired_samples_time_the_reader_around_each_scan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Every scan has a reader time for the same folders from the same moment."""
    targets = [tmp_path / name for name in ("a", "b")]
    for target in targets:
        target.mkdir()
        (target / "file").touch()
    calls: list[str] = []
    monkeypatch.setattr(perf_measure, "_run", lambda command: calls.append(command[-1]))

    def scan(paths: list[Path], runs: int) -> list[float]:
        calls.append("scan")
        return [1.0] * runs if paths == targets else []

    monkeypatch.setattr(perf_measure, "_scan_samples", scan)
    scans, readers = perf_measure._paired_samples(targets, 2)
    assert scans == [1.0, 1.0]
    assert len(readers) == len(scans) and min(readers) > 0
    both = {str(target) for target in targets}
    assert [set(calls[index : index + 2]) for index in (0, 3, 5, 8)] == [both] * 4
    assert (calls[2], calls[7]) == ("scan", "scan")


def test_macos_scans_folders_that_fit_in_the_metadata_cache(tmp_path: Path) -> None:
    fixture = tmp_path / "fixture"
    gen_fixtures.generate_fixtures("small", fixture)
    assert perf_measure._warm_targets(fixture, "linux") == [fixture]
    folders = perf_measure._warm_targets(fixture, "darwin")
    assert len(folders) == perf_measure.CACHED_FOLDERS
    assert all(path.is_dir() and path.parent.name == "d00000001" for path in folders)


def test_perf_check_shows_the_uncached_scan_without_checking_it(tmp_path: Path) -> None:
    result = _perf_check(tmp_path, walk_scan_uncached=99.0)
    assert result.returncode == 0
    assert "Not checked: 1M entries that exceed the metadata cache, 99 s" in result.stdout


def test_file_table_extents_follow_fragments_and_fixups() -> None:
    """A small volume with 4 KB clusters and a table in three parts, one of them earlier."""
    boot = bytearray(4096)
    boot[3:11] = b"NTFS    "
    struct.pack_into("<HB", boot, 11, 512, 8)
    struct.pack_into("<Q", boot, 48, 5)
    record = bytearray(4096)
    record[:4] = b"FILE"
    struct.pack_into("<HH", record, 4, 48, 3)
    struct.pack_into("<H", record, 20, 56)
    struct.pack_into("<II", record, 56, 0x10, 400)
    struct.pack_into("<II", record, 456, 0x80, 120)
    struct.pack_into("<H", record, 456 + 32, 46)
    # Runs of 16, 300 and 2 clusters at 5, 1005 and 905. The first run crosses a block end.
    record[502:514] = bytes([0x11, 16, 5, 0x22, 0x2C, 0x01, 0xE8, 0x03, 0x11, 2, 0x9C, 0])
    struct.pack_into("<HHH", record, 48, 7, *struct.unpack_from("<H", record, 510), 0)
    record[510:512] = record[1022:1024] = struct.pack("<H", 7)
    volume = io.BytesIO(bytes(boot) + bytes(4 * 4096) + bytes(record))
    assert file_table_extents(volume) == [
        (5 * 4096, 16 * 4096),
        (1005 * 4096, 300 * 4096),
        (905 * 4096, 2 * 4096),
    ]


def test_perf_check_requires_every_measurement(tmp_path: Path) -> None:
    """A measurement that silently disappears must not look like a pass."""
    result = _perf_check(tmp_path, start=None)
    assert result.returncode == 1
    assert "missing" in result.stdout
    assert _perf_check(tmp_path, start=float("nan")).returncode == 1
    invalid = 2
    assert _perf_check(tmp_path, factor=0.5).returncode == invalid


def test_perf_check_skips_targets_of_other_platforms(tmp_path: Path) -> None:
    result = _perf_check(tmp_path, platform="darwin")
    assert result.returncode == 0
    assert "Sort" not in result.stdout


def test_perf_targets_name_existing_measurements() -> None:
    """Each target reads a value that the tools or the native benchmarks produce."""
    targets = tomllib.loads((ROOT / "tests" / "perf" / "targets.toml").read_text(encoding="utf-8"))
    measure = (ROOT / "tools" / "perf_measure.py").read_text(encoding="utf-8")
    native = "".join(
        path.read_text(encoding="utf-8") for path in (ROOT / "core" / "bench").glob("*.cpp")
    )
    names = [target["id"] for target in targets["target"]]
    assert len(names) == len(set(names))
    for target in targets["target"]:
        if "benchmark" in target:
            assert f"BENCHMARK({target['benchmark'].split('/')[0]})" in native
        else:
            assert f'"{target["id"]}"' in measure
