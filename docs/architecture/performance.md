# Performance targets and results

The project plan sets a limit for each operation that people wait for. The `perf` job in
the nightly workflow measures them on Linux, Windows and macOS and fails when one is
missed or missing. The limits are in `tests/perf/targets.toml`.

[Performance checks and fixture tools](../performance.md) describes the benchmarks, the
pull request comparison and the generated folders.

## How the measurements work

`tools/perf_measure.py` runs each measurement several times and keeps the median, except
where the table says otherwise. Memory, idle CPU and hashing run in new processes, so one
measurement cannot affect another.

| Measurement | Method |
| --- | --- |
| Walk scan | `dafree scan` over 500,000 generated files and folders, scaled to one million. Three groups of three runs, between the other measurements. The first run of each group fills the system's cache and is not counted. macOS uses a part of the same files, 15 runs and a different limit, as described below. |
| MFT scan | A scan of the whole system drive on Windows, divided by the number of records in its file table. A separate benchmark parses one million synthetic records without a disk. |
| Packaged app start | From launching the packaged app with `--self-test` until it exits. This includes showing the window, scanning one file and drawing a treemap. |
| Progress update | Time on the interface thread for one progress report, including repainting. |
| Idle CPU | Process CPU time over ten seconds with a finished scan open. |
| Full hash | Best of four runs over six 128 MiB files that are already cached. |
| Partial hash | Best of four runs over 4,000 files of 64 KiB. Only the partial stage counts. |
| Sorting, filtering, treemap, snapshots | Google Benchmark, median of five repetitions in random order. Each sort starts without a cached order. |

Hosted runners differ in speed. Before measuring, the tool times a fixed sorting task and
compares it with the reference computer. The result is a runner factor between 1 and 4.
Limits marked `scaled` allow that much more time, or that much less throughput. Memory,
sizes and the limits that the plan already sets for hosted runners are never scaled.

Hosted disks can be many times slower than an SSD, and an MFT scan cannot be faster than
reading the file table. After the scans, the tool therefore reads the same table without
parsing it. The limit rises by the time that this took beyond the 0.34 seconds of a disk with
3 GB/s. The scanner's own share keeps the plan's limit on every machine.

The walk scan target is for a warm scan, which finds all metadata in memory. A hosted Mac
caches about 9,000 metadata blocks of 4 KiB. The 500,000 entries need about 36,000, so each
repeated scan read 140 MB from the disk and measured that disk. On macOS, the check therefore
scans folders with 55,555 of the entries, which need half of the cache. The report also contains the time for
all entries, without a limit.

Spotlight would index the generated files during the measurements, so the job turns it off.
Hosted Macs can also be busy with other processes when a job starts. The job waits up to ten
minutes until the load is below the number of cores.

Some hosted Macs read folders about half as fast as others for a whole job, while
sorting and hashing run at the usual speed. The runner factor does not show this. On macOS,
the tool therefore runs the system's own `du` on the same folders before and after each
scan. The scan must not take more than 1.3 times as long as `du`. `du` usually needs about
3 seconds for one million entries, so the usual limit is about 4 seconds, which is stricter
than the plan's 5 seconds. A slow Mac gets more time. The plan's limit must still be confirmed
on a reference Mac.

A hosted computer can also slow down for a few seconds. One run needed 453, 332, 413, 143 and
170 ms for the same filter. Scans and benchmark repetitions are therefore spread over the
job, so a short slowdown affects few samples of each median.

## Results

Measured on 2026-12-27 on the reference computer: Linux under WSL 2, GCC 13.3, 24 logical
CPUs, 32 GB of memory and an NVMe disk. Other programs were running. The computer has more
cores than the plan's reference hardware.

| Area | Metric | Result | Limit |
| --- | --- | ---: | ---: |
| Walk scan | 1M entries, warm | 1.38 s | ≤ 2.5 s |
| MFT scan | Parse 1M synthetic records | 406 ms | ≤ 1,000 ms |
| Process baseline | Desktop memory before scanning | 93.6 MB | ≤ 150 MB |
| Process baseline | Command-line memory before scanning | 25.1 MB | ≤ 40 MB |
| Aggregation | 10M nodes | 110 ms | ≤ 120 ms |
| Snapshot | Save 1M nodes | 756 ms | ≤ 1,500 ms |
| Snapshot | Load 1M nodes | 311 ms | ≤ 1,500 ms |
| Desktop | Packaged app start, window and small scan | 1.06 s | ≤ 2.5 s |
| Desktop | Progress update | 0.76 ms | ≤ 5 ms |
| Desktop | Expand 100k children | 14.5 ms | ≤ 150 ms |
| Desktop | Read 100 rows of 10M | 0.0064 ms | ≤ 2 ms |
| Desktop | Sort 1M rows by name | 110 ms | ≤ 300 ms |
| Desktop | Sort 1M rows by size | 105 ms | ≤ 300 ms |
| Desktop | Sort 1M rows by extension | 145 ms | ≤ 300 ms |
| Desktop | Filter 1M rows | 81 ms | ≤ 200 ms |
| Desktop | Treemap layout | 12.8 ms | ≤ 100 ms |
| Desktop | Treemap rendering, 1920 by 1080 | 23.4 ms | ≤ 60 ms |
| Desktop | Idle CPU after a scan | 0.0057 % of one core | ≤ 1 % of one core |
| Duplicates | BLAKE3 throughput | 2.06 GB/s | ≥ 1.5 GB/s |
| Duplicates | Partial hashes | 48,383 files/s | ≥ 20,000 files/s |
| Command line | dafree --version | 77.5 ms | ≤ 300 ms |
| Size | Python wheel | 1.66 MB | ≤ 5 MB |

Each nightly run adds the same table for its hosted Linux, Windows and macOS computers to
the job summary and keeps the raw reports for 30 days.

## Changes from this review

Both versions were built and measured on the reference computer. Values are rounded medians.

| Operation | Before | After |
| --- | ---: | ---: |
| First sort of 1M rows by name | 3,950 ms | 110 ms |
| First sort of 1M rows by extension | 4,530 ms | 145 ms |
| First sort of 1M rows by size | 640 ms | 105 ms |
| Totals for 10M nodes | 210 ms | 100 ms |
| Parse and build 1M MFT records | 1,300 ms | 410 ms |
| Filter 1M rows by a name pattern | 130 ms | 81 ms |

- **Sorting.** The first sort of a column compared both full names for every pair of rows.
  Each row now gets a 16-byte key with the same order, and only equal keys need the full
  comparison. Rows that share an extension or an owner use one precomputed rank.
  Folders with 65,536 or more entries are sorted in parallel parts.
- **Aggregation.** Folder totals used one pass over the whole tree to clear old values and
  another to add new ones. One pass now does both, and adjacent files share one update.
- **MFT scans.** Every record used several small allocations and hash table entries. Records
  now take 64 bytes in large blocks, and uncommon details are stored separately. The peak
  is 195 bytes for each record, including the finished tree.
- **Name patterns.** Patterns with only text, `*` and `?` use a direct matcher. Character
  classes and path patterns still use the general one.
- **Command start.** Every command loaded all commands and the native module. Each command
  now loads when it is used, and `dafree --version` reads a version file from the build.

## Not measured automatically

- Scans after a restart, scans on hard disks and MFT scans on hard disks. Hosted runners
  have neither hard disks nor a way to clear every cache.
- Network shares. A hosted job tests SMB behavior against a local server, which says
  nothing about a real network.
- The installed size on Linux. The release job checks it after rebuilding the locale data.
- Memory for each node and MFT record. The native tests check both on every pull request.
