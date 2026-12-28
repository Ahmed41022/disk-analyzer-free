"""Measure the performance targets that the native benchmarks do not cover."""

import argparse
import json
import os
import random
import statistics
import struct
import subprocess
import sys
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import BinaryIO

from tools.bench_compare import benchmark_medians
from tools.dist.check_size import installed_sizes

MEGABYTE = 1_000_000
MILLION = 1_000_000
# Best _calibrate() time on the reference computer in docs/architecture/performance.md.
REFERENCE_MS = 50.0
MAX_FACTOR = 4.0
DATA_ATTRIBUTE, END_OF_ATTRIBUTES = 0x80, 0xFFFFFFFF
HASH_FILES, HASH_FILE_BYTES = 6, 128 << 20
SMALL_FILES, SMALL_FILE_BYTES = 4000, 64 << 10
# Each folder in this part of the ci_500k fixture has 11,111 entries.
CACHED_SUBTREE, CACHED_FOLDERS = "d00000001", 5


def _calibrate() -> float:
    """Return how much slower this computer is than the reference, from 1 to 4."""
    # A list that fits in the CPU cache compares processors, not Python's memory allocator.
    values = random.Random(2026).sample(range(1 << 30), 4000)  # noqa: S311 -- not secret.
    best = min(_elapsed(lambda: [sorted(values) for _ in range(100)]) for _ in range(15)) * 1000
    return min(MAX_FACTOR, max(1.0, best / REFERENCE_MS))


def _elapsed(action: Callable[[], object]) -> float:
    start = time.perf_counter()
    action()
    return time.perf_counter() - start


def _run(command: list[str], *, allow: tuple[int, ...] = (0,)) -> subprocess.CompletedProcess[str]:
    completed = subprocess.run(  # noqa: S603 -- fixed arguments and caller-selected paths.
        command, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False
    )
    if completed.returncode not in allow:
        raise RuntimeError(
            f"{command[:4]} exited {completed.returncode}: {completed.stderr[-800:]}"
        )
    return completed


def _worker(name: str, *arguments: str) -> dict[str, float]:
    """Measure memory and CPU time in a fresh interpreter."""
    result = _run([sys.executable, "-m", "tools.perf_measure", "--worker", name, *arguments])
    values: dict[str, float] = json.loads(result.stdout.splitlines()[-1])
    return values


def _scan_samples(targets: list[Path], runs: int) -> list[float]:
    """Return each run's seconds for one million entries after one unmeasured warm-up."""
    samples = []
    with TemporaryDirectory(prefix="dafree-perf-") as directory:
        for index in range(runs + 1):
            stats_path = Path(directory) / f"{index}.json"
            command = [sys.executable, "-m", "dafree", "--progress", "never", "--format", "json"]
            command += ["scan", "--mode", "walk", "--depth", "0", "--stats-json", str(stats_path)]
            _run([*command, *map(str, targets)])
            stats = json.loads(stats_path.read_text(encoding="utf-8"))
            samples.append(stats["wall_ms"] / 1000 * MILLION / stats["nodes"])
    return samples[1:]


def _warm_targets(fixture: Path, platform: str = sys.platform) -> list[Path]:
    """Return folders whose metadata stays in the operating system's cache between scans."""
    if platform != "darwin":
        return [fixture]
    # A hosted Mac caches about 9,000 metadata blocks of 4 KiB. The whole fixture needs 36,000
    # and is read from the disk each time. These folders need half of the cache.
    return sorted((fixture / CACHED_SUBTREE).glob("d*"))[:CACHED_FOLDERS]


def _paired_samples(targets: list[Path], runs: int) -> tuple[list[float], list[float]]:
    """Time macOS's `du` on the same folders directly before and after each scan."""
    entries = len(targets) + sum(1 for target in targets for _ in target.rglob("*"))

    def read(target: Path) -> None:
        _run(["/usr/bin/du", "-sk", str(target)])

    def system_reader() -> float:
        with ThreadPoolExecutor(3) as pool:
            return _elapsed(lambda: list(pool.map(read, targets))) * MILLION / entries

    scans, readers = [], []
    for _ in range(runs):
        before = system_reader()
        scans += _scan_samples(targets, 1)
        readers.append((before + system_reader()) / 2)
    return scans, readers


def _command_line() -> dict[str, float]:
    version = [sys.executable, "-m", "dafree", "--version"]
    samples = [_elapsed(lambda: _run(version)) * 1000 for _ in range(11)]
    return {"cli_version": statistics.median(samples[1:]), **_worker("cli")}


def _workers_and_scans(fixture: Path | None) -> dict[str, float]:
    """Scan after each other measurement, so a short slowdown cannot decide the median."""
    values: dict[str, float] = {}
    scans: list[float] = []
    readers: list[float] = []
    for measure in (_command_line, lambda: _worker("gui"), lambda: _worker("hash")):
        values |= measure()
        if fixture is None:
            continue
        targets = _warm_targets(fixture)
        if sys.platform == "darwin":
            samples = _paired_samples(targets, 5)
            scans += samples[0]
            readers += samples[1]
        else:
            scans += _scan_samples(targets, 3)
    if fixture is not None:
        values["walk_scan_warm"] = statistics.median(scans)
        print("Walk scans:", " ".join(f"{seconds:.2f}" for seconds in scans), "s", flush=True)
        if readers:
            values["system_reader"] = statistics.median(readers)
            print("System reader:", " ".join(f"{seconds:.2f}" for seconds in readers), "s")
            values["walk_scan_uncached"] = statistics.median(_scan_samples([fixture], 5))
    return values


def _packaged(bundle: Path) -> dict[str, float]:
    """Time the packaged desktop from launch to a verified window and a one-file scan."""
    name = "DiskAnalyzerFree.exe" if sys.platform == "win32" else "DiskAnalyzerFree"
    with TemporaryDirectory(prefix="dafree-perf-") as directory:
        target = Path(directory) / "scan"
        target.mkdir()
        (target / "one.bin").write_bytes(b"x")
        command = [str(bundle / name), "--self-test", str(target), "--expect-size", "1"]
        samples = [_elapsed(lambda: _run(command)) for _ in range(6)]
    return {
        "gui_start": statistics.median(samples[1:]),
        "gui_size": sum(installed_sizes(bundle).values()) / MEGABYTE,
    }


def _cli_worker() -> dict[str, float]:
    from dafree import api  # noqa: PLC0415 -- each worker imports only what it measures.
    from dafree.cli.main import cli  # noqa: PLC0415

    with suppress(SystemExit), open(os.devnull, "w", encoding="utf-8") as output:  # noqa: PTH123
        standard, sys.stdout = sys.stdout, output
        try:
            cli.main(["scan", "--help"], prog_name="dafree")
        finally:
            sys.stdout = standard
    return {"cli_rss": api.platform.peak_rss() / MEGABYTE}


def _gui_worker(directory: Path) -> dict[str, float]:
    from PySide6.QtCore import QEventLoop, QTimer  # noqa: PLC0415

    from dafree import api  # noqa: PLC0415
    from dafree.gui.app import build_app  # noqa: PLC0415
    from dafree.gui.main_window import MainWindow  # noqa: PLC0415
    from dafree.paths import AppPaths  # noqa: PLC0415
    from dafree.settings import Settings  # noqa: PLC0415

    paths = AppPaths(*(directory / name for name in ("config", "data", "logs", "snaps")), False)
    app = build_app([], paths, Settings(locale="en_US"))
    window = MainWindow(paths=paths, volume_provider=lambda: [])
    window.show()

    def settle(seconds: float) -> None:
        # QApplication.quit() would close the window that is being measured.
        loop = QEventLoop()
        QTimer.singleShot(round(seconds * 1000), loop.quit)
        loop.exec()

    settle(2)
    memory = api.platform.peak_rss() / MEGABYTE
    updates = []
    for index in range(1, 201):
        progress = api.ScanProgress(
            1000 * index,
            100 * index,
            12_345 * index,
            16_384 * index,
            3,
            f"/synthetic/folder/{index}/deeper/file{index}.txt",
            250 * index,
            api.ScanState.RUNNING,
            None,
            api.ScanModeUsed.WALK,
        )
        start = time.perf_counter()
        window.controller.progressChanged.emit(progress)
        app.processEvents()
        updates.append((time.perf_counter() - start) * 1000)
    target = directory / "scan"
    target.mkdir()
    for index in range(50):
        (target / f"{index}.bin").write_bytes(b"x")
    window.start_scan(api.ScanRequest([target]))
    settle(4)
    if window._completed_tree is None:
        raise RuntimeError("the scan did not finish before the idle measurement")
    cpu, wall = time.process_time(), time.perf_counter()
    settle(10)
    idle = 100 * (time.process_time() - cpu) / (time.perf_counter() - wall)
    if not window.isVisible():
        raise RuntimeError("the window closed during the measurements")
    window.close()
    settle(0.5)
    return {
        "gui_rss": memory,
        "progress_update": statistics.median(updates),
        "idle_cpu": idle,
    }


def file_table_extents(volume: BinaryIO) -> list[tuple[int, int]]:
    """Return the offset and length in bytes of each part of an NTFS volume's file table.

    Later parts of a very fragmented table are listed in other records and are left out.
    """
    volume.seek(0)
    boot = volume.read(4096)
    if boot[3:11] != b"NTFS    ":
        raise RuntimeError("the volume is not NTFS")
    sector = int.from_bytes(boot[11:13], "little")
    cluster = sector * boot[13]
    volume.seek(int.from_bytes(boot[48:56], "little") * cluster)
    record = bytearray(volume.read(4096))
    # The end of each 512-byte block is stored in a separate array.
    fixups, count = struct.unpack_from("<HH", record, 4)
    for index in range(1, count):
        block = fixups + 2 * index
        record[512 * index - 2 : 512 * index] = record[block : block + 2]
    position = struct.unpack_from("<H", record, 20)[0]
    while (kind := struct.unpack_from("<I", record, position)[0]) != DATA_ATTRIBUTE:
        if kind == END_OF_ATTRIBUTES:
            raise RuntimeError("the file table has no data")
        position += struct.unpack_from("<I", record, position + 4)[0]
    position += struct.unpack_from("<H", record, position + 32)[0]
    extents, start = [], 0
    while header := record[position]:
        size, delta = header & 15, header >> 4
        middle = position + 1 + size
        length = int.from_bytes(record[position + 1 : middle], "little")
        start += int.from_bytes(record[middle : middle + delta], "little", signed=True)
        extents.append((start * cluster, length * cluster))
        position = middle + delta
    return extents


def _mft_read_seconds(root: Path) -> float:
    """Return the seconds to only read one million records, in the same way as the scanner."""
    buffer = memoryview(bytearray(8 << 20))
    passes = []
    with open(rf"\\.\{root.drive}", "rb", buffering=0) as volume:  # noqa: PTH123 -- raw device.
        extents = file_table_extents(volume)
        for _ in range(2):
            begin = time.perf_counter()
            for offset, length in extents:
                volume.seek(offset)
                remaining = length
                while remaining:
                    received = volume.readinto(buffer[: min(remaining, len(buffer))])
                    if not received:
                        raise RuntimeError("the file table could not be read")
                    remaining -= received
            passes.append(time.perf_counter() - begin)
    return min(passes) * MILLION * 1024 / sum(length for _, length in extents)


def _mft_worker(root: Path) -> dict[str, float]:
    """Return the seconds for one million file table records of a whole NTFS volume.

    The scanner reads every record on the volume, so the size of one folder says nothing.
    """
    from dafree import api  # noqa: PLC0415

    samples = []
    records = 0
    for _ in range(4):
        start = time.perf_counter()
        handle = api.start_scan(api.ScanRequest([root], mode=api.ScanMode.MFT))
        while not handle.wait(5):
            records = handle.progress().est_total or records
        result = handle.take_result()
        elapsed = time.perf_counter() - start
        if result.tree.meta().mode is not api.ScanModeUsed.MFT or not records:
            raise RuntimeError(f"{root} was not scanned from its file table")
        samples.append(elapsed * MILLION / records)
    read = {"mft_read": _mft_read_seconds(root)}
    runs = {f"mft_run_{index}": value for index, value in enumerate(samples)}
    return {"mft_scan": statistics.median(samples[1:]), "mft_records": records, **runs, **read}


def _hash_worker(directory: Path) -> dict[str, float]:
    """Time each content stage on files that the operating system has cached."""
    from dafree import api  # noqa: PLC0415

    def stage_seconds(folder: Path, stage: api.DupStage, minimum: int) -> float:
        tree = api.scan(api.ScanRequest([folder])).tree
        best = float("inf")
        for _ in range(4):
            job = api.start_find_duplicates(tree, 0, api.DupOptions(min_size=minimum))
            begin = end = None
            while not job.wait(1):
                now = time.perf_counter()
                if job.progress().stage is stage:
                    begin = now if begin is None else begin
                    end = now
            if begin is not None and end is not None and end > begin:
                best = min(
                    best, time.perf_counter() - begin if stage is api.DupStage.HASH else end - begin
                )
            job.take_result()
        return best

    large, small = directory / "large", directory / "small"
    large.mkdir()
    small.mkdir()
    block = os.urandom(1 << 20)
    for index in range(HASH_FILES):
        with (large / f"{index}.bin").open("wb") as stream:
            for _ in range(HASH_FILE_BYTES >> 20):
                stream.write(block)
    body = os.urandom(SMALL_FILE_BYTES - 4)
    for index in range(SMALL_FILES):
        (small / f"{index}.bin").write_bytes(index.to_bytes(4, "little") + body)
    full = stage_seconds(large, api.DupStage.HASH, 1 << 20)
    partial = stage_seconds(small, api.DupStage.SAMPLE, 1)
    return {
        "full_hash": HASH_FILES * HASH_FILE_BYTES / 1e9 / full,
        "partial_hash": SMALL_FILES / partial,
    }


def main() -> int:
    """Write one JSON report with every measured value."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", choices=("cli", "gui", "hash", "mft"), help=argparse.SUPPRESS)
    parser.add_argument("--fixture", type=Path, help="Directory tree for the walk scan.")
    parser.add_argument("--mft", type=Path, help="Root of an NTFS volume, as an administrator.")
    parser.add_argument("--bundle", type=Path, help="Installed desktop application directory.")
    parser.add_argument("--wheel", type=Path, help="Built wheel file.")
    parser.add_argument("--benchmarks", type=Path, action="append", default=[])
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    values: dict[str, float] = {}
    if args.worker == "cli":
        values = _cli_worker()
    elif args.worker == "mft":
        values = _mft_worker(args.mft)
    elif args.worker is not None:
        worker = _gui_worker if args.worker == "gui" else _hash_worker
        with TemporaryDirectory(prefix="dafree-perf-", ignore_cleanup_errors=True) as directory:
            values = worker(Path(directory))
    if args.worker is not None:
        print(json.dumps(values), flush=True)
        return 0
    if args.out is None:
        parser.error("--out is required")
    factor = _calibrate()
    values |= _workers_and_scans(args.fixture)
    if args.mft is not None:
        values |= _worker("mft", "--mft", str(args.mft))
    if args.bundle is not None:
        values |= _packaged(args.bundle)
    if args.wheel is not None:
        values["wheel_size"] = args.wheel.stat().st_size / MEGABYTE
    benchmarks: dict[str, float] = {}
    for path in args.benchmarks:
        benchmarks |= benchmark_medians(path)
    report = {
        "platform": sys.platform,
        "runner_factor": factor,
        "values": values,
        "benchmarks": benchmarks,
    }
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
