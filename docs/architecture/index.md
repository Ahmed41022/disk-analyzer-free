# Architecture

This section is for contributors. The [implementation plan](../PLAN.md) holds the full design, and the [decision log](https://github.com/Ahmed41022/disk-analyzer-free/blob/main/DECISIONS.md) explains why things are the way they are.

## Components

| Layer | Location | Responsibility |
| --- | --- | --- |
| Desktop | `src/dafree/gui` | Qt widgets, models and background tasks |
| Command line | `src/dafree/cli` | Click commands, tables and exit codes |
| Services | `src/dafree/query`, `actions`, `report`, `schedule`, `settings.py` | Query parsing, safe file actions, reports, schedules and preferences |
| Public API | `src/dafree/api` | The typed facade, and the only package that imports the native module |
| Bindings | `bindings/src` | nanobind wrappers |
| Core | `core` | Scanning, the tree, views, analysis, snapshots and treemaps in C++20 |
| Platform | `core/src/platform` | Every operating system call |

A lower layer never imports a higher one. Python never walks the tree entry by entry. It asks the core for bounded pages or finished reports.

## Data model

A scan produces one `Tree`. Each file or folder is a 56-byte `Node` in a segmented array, and a node ID is its position there. Three rules keep most operations a single pass:

- A parent always has a lower ID than its children.
- The children of a folder have consecutive IDs.
- Names are stored once in shared 1 MiB blocks, and extensions and owners in lookup tables.

A finished tree does not change, except that deleted entries are marked and their totals subtracted. Native tests limit the memory to 100 bytes for each node after a scan and 140 bytes at the peak.

## Scanning

Worker threads take folders from a shared queue and read one folder at a time. A single builder thread adds the results to the tree and assigns the IDs, so workers need no lock on it. Progress, pause and cancellation use atomic values. The number of workers depends on the kind of volume: one for hard disks and more for network shares, where waiting dominates.

A folder that cannot be read becomes an issue, and the scan continues.

## NTFS fast mode

`VolumeReader` reads the master file table in 8 MiB chunks. Up to eight parsers verify each record and keep only its names, sizes, dates and flags. `build_tree_from_mft` then links the records and creates the same kind of tree as a normal scan.

The parser treats every byte as untrusted. It returns errors for malformed records, checks every offset, and runs under a nightly fuzzer. It has no Windows dependencies, so its tests run on every system.

## Bindings and the GIL

Every native call that can take long releases Python's global interpreter lock. Worker threads never call Python, which rules out deadlocks between the two. Python polls for progress instead. Paths keep their original bytes: names that are not valid text survive a round trip through Python as surrogate characters.

## Desktop

`TreeTableModel` shows a native `TreeView`. It fetches 200 rows at a time and keeps at most 50 pages, so ten million rows need no more memory than a few thousand. Sorting, filtering and expanding happen in the core.

`TaskRunner` runs everything that could block outside the interface thread and delivers the result as a Qt signal. Each request carries a generation number, and a view ignores results that a newer request has replaced.

File actions work on a plan with a single-use token. The app shows exactly the plan that it later carries out, and checks every item again immediately before touching it.

## Testing

| Kind | Location | Runs |
| --- | --- | --- |
| Native unit tests | `core/tests` | Every pull request, also with address, undefined behavior and thread sanitizers |
| Python tests | `tests/unit`, `tests/cli`, `tests/gui`, `tests/integration` | Every pull request on Windows, macOS and Linux |
| Property tests | `tests/property` | Every pull request, with 10,000 examples each night |
| Fuzzing | `core/fuzz` | Each night |
| Packages | `tests/e2e` | Release dry runs and release tags |
| [Performance targets](performance.md) | `tests/perf`, `core/bench` | Each night, plus a comparison with the base branch on pull requests |

[Contributing](https://github.com/Ahmed41022/disk-analyzer-free/blob/main/CONTRIBUTING.md) explains how to build the project and run the checks.
