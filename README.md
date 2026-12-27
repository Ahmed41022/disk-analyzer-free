# Disk Analyzer Free

Find out what's using your disk space — fast, free and open source.

[![CI](https://github.com/Ahmed41022/disk-analyzer-free/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Ahmed41022/disk-analyzer-free/actions/workflows/ci.yml)
[![Coverage](https://codecov.io/gh/Ahmed41022/disk-analyzer-free/branch/main/graph/badge.svg)](https://codecov.io/gh/Ahmed41022/disk-analyzer-free)
[![Release](https://img.shields.io/github/v/release/Ahmed41022/disk-analyzer-free)](https://github.com/Ahmed41022/disk-analyzer-free/releases)
[![PyPI](https://img.shields.io/pypi/v/disk-analyzer-free)](https://pypi.org/project/disk-analyzer-free/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
![Platforms](https://img.shields.io/badge/platforms-Windows%20%7C%20macOS%20%7C%20Linux-blue)

> **Project status:** early development. The Python API supports cross-platform walk scanning, progress controls, link policies, exclusions, owner resolution, and native paged views. Desktop bootstrap, background scanning, the virtual tree table, the transactional settings dialog, and the main-window/sidebar integration are implemented; the scan dialog, detailed progress panel, properties inspection, and Issues actions are available. Customizable keyboard shortcuts are available in Settings; analysis, scheduling, and file actions remain in development. The CLI scans one or more paths and streams table, JSON, NDJSON, and CSV reports. Windows supports elevated NTFS MFT scans with automatic Walk fallback. An offscreen [GUI self-test](docs/gui.md#automated-self-test) and frozen-bundle verification are available; published installers remain planned.

The interactive [Treemap tab](docs/reference/treemap.md) supports directory zoom,
tree selection, size tooltips, flat colours, and screen-reader descriptions.
The [Top tab](docs/reference/top-view.md) ranks the largest files or folders in the selected scope, with 20–500 results and full paths.
The [Types tab](docs/reference/types-view.md) groups extensions with counts, sizes, scope percentages and a bar chart; row activation prepares a scoped query for the forthcoming Find engine.
The [Age tab](docs/reference/age-view.md) compares file sizes and counts across editable time intervals, with creation-time availability checks and scoped time-query navigation.
The Charts tab compares folders, extensions and categories with pie and bar charts,
localized legends and keyboard navigation. Developers can also use the native
treemap API and the chart-data facade.
The [duplicate finder API](docs/reference/duplicate-engine.md) finds matching content,
reports hard links separately, and supports cancellation and byte verification.

## Screenshots

| Light | Dark |
| --- | --- |
| ![Folders sorted by size in the Tree tab, light theme](https://raw.githubusercontent.com/Ahmed41022/disk-analyzer-free/main/docs/images/tab-tree-light.png) | ![Folders sorted by size in the Tree tab, dark theme](https://raw.githubusercontent.com/Ahmed41022/disk-analyzer-free/main/docs/images/tab-tree-dark.png) |
| ![File sizes as rectangles in the Treemap tab, light theme](https://raw.githubusercontent.com/Ahmed41022/disk-analyzer-free/main/docs/images/tab-treemap-light.png) | ![Growth since an earlier scan in the Compare tab, dark theme](https://raw.githubusercontent.com/Ahmed41022/disk-analyzer-free/main/docs/images/tab-compare-dark.png) |

## Project scope

The implementation plan stages these capabilities:

- **Scanning:** fast directory walks, Windows NTFS fast mode, progress controls, multiple targets, and safe handling of links and permissions.
- **Views:** virtualized directory tables, treemaps, charts, file counts, logical size, and allocated size.
- **Search and analysis:** filters, largest files, extension and age breakdowns, empty folders, duplicates, snapshots, and comparisons.
- **Actions:** reveal and inspect files, and carefully confirmed delete or move operations with trash as the default.
- **Network:** scanning network shares with suitable defaults.
- **Reports and automation:** CSV, JSON, HTML, and PDF exports, scheduled scans, and alerts.
- **Languages:** English, Arabic (right-to-left), and German are available. Choose the language in Settings and restart to apply it.

See the [implementation plan](docs/PLAN.md) for milestone status and the complete scope.

## Install

There are no published installers or PyPI package yet. When packaged releases are available, the planned downloads are an MSI, EXE, or portable ZIP for Windows; a DMG for macOS (Gatekeeper may warn while unsigned); and AppImage, deb, or rpm packages for Linux. The pip package is intended for the CLI, with the GUI available as an extra.

To build from a source checkout, install Python 3.12+, a C++20 compiler, CMake 3.26+, and Ninja, then run:

```console
python -m pip install .
```

For the desktop window, install the optional Qt dependencies too:

```console
python -m pip install ".[gui]"
```

See the [desktop installer guide](docs/guide/installers.md) for Windows, macOS,
and Linux packages. The pip package provides the CLI and the GUI is an optional
extra. Qt is distributed under LGPL-3.0 as replaceable shared libraries when bundled.

## Quick start

For the current desktop scaffold (see the [keyboard shortcut guide](docs/guide/shortcuts.md)):

1. Install the source package with the `[gui]` extra as shown above.
2. Open a terminal in the environment where it was installed.
3. Launch the app:

```console
dafree --version
dafree gui
```

The desktop app now provides transactional settings for theme, language, units,
row density, scan defaults, duplicate defaults, and advanced options. It also
forwards repeat launches to the first instance and records diagnostic logs with
an error-details dialog.
See [desktop bootstrap](docs/gui.md) for the current behavior and remaining UI work.

Use `dafree --help` for available commands and global options, or check the installed version:

```console
dafree --version
```

Scan a folder and include files in the first two levels of the report.

```console
dafree --format table scan . --depth 2 --files
dafree --format json scan . --depth 2 --files > report.json
```

Use `dafree top .`, `dafree types .`, and `dafree age .` to review large
items, extension totals, and file age. See the [CLI reference](docs/cli.md#analysis)
for filtering and output options.

Save a scan for later with `dafree snapshot save . -o scan.dafsnap`. Use
`dafree snapshot info scan.dafsnap` to inspect it, or open it in the desktop app
under **File → Open snapshot**. Snapshot tabs are read-only.

Shared preferences are available now:

```console
dafree config path
dafree config get theme
dafree config set theme dark
dafree config set default_scan.threads 4
```

See the [CLI reference](docs/cli.md) for global options, TOML defaults, preferences, and shell completion.

The desktop tree supports [structured search](docs/reference/query-language.md) by name, size, extension, date, and other scan metadata. The unit selector reformats the current rows without rescanning.

The Python API streams scan results as [JSON or NDJSON](docs/reference/json-export.md)
and [CSV](docs/reference/csv-export.md).

The Python API can scan and page sorted tree rows without walking entries in Python:

```python
from dafree.api import ScanRequest, SortKey, TreeView, ViewOptions, scan

tree = scan(ScanRequest(["."])).tree
view = TreeView(tree, ViewOptions(sort=SortKey.SIZE, descending=True))
for row in view.rows(0, 100):  # at most 500 rows per call
    node_id, depth, _, _, name, size, *_ = row
    print("  " * depth + name, size)
```

`expand(id)`, `collapse(id)`, and `expand_to(id)` control visible paths. `FilterSpec`
expressions evaluate in C++; the GUI currently accepts literal name substrings, while
the structured query language remains planned. Rows are copied
15-field tuples, documented in the API and native stub. Extension category IDs
currently report `Other`; classification arrives with the deferred analysis task.

The following shows the planned CLI syntax; scan and report commands are not implemented yet:

```console
dafree scan C:\ --depth 2
dafree find ~/ "size>1GB"
dafree dupes ~/Pictures
dafree export / --to html -o report.html
```

Use `from dafree.api import scan, ScanRequest` for Python scans; see [Python scanning](#python-scanning) below for progress controls and asynchronous usage.

Size formatting and parsing are available now:

```python
from dafree.api import UnitStyle, UnitSystem, format_size, parse_size

format_size(1536)  # "1.5 KB"
format_size(1500, style=UnitStyle(UnitSystem.SI, ","))  # "1,5 kB"
parse_size("500 MiB")  # 524288000
```

## Windows fast mode

Windows NTFS fast mode reads filesystem metadata through a read-only raw-volume handle. It requires an elevated administrator token. Auto tries fast mode for one shallow local NTFS target and falls back to a directory walk with a `FastModeUnavailable` notice when raw access is unavailable. Explicit MFT mode supports deeper subtree selection and reports an error if fast scanning cannot start. Following links or crossing filesystems requires Walk mode.

```powershell
dafree scan --mode mft "D:\Media"
```

The Windows scan dialog also offers MFT selection and **Restart as administrator**. Restart forwards the selected roots and keeps the current dialog open if consent is declined.

Pure C++ parsers handle headers, sector fixups, timestamps, UTF-16 names, stream attributes and mapping pairs, including resident and sparse/compressed allocation. The in-memory index builds breadth-first trees with hard-link accounting, subtree selection, exclusions and orphan diagnostics, preserving lone UTF-16 surrogates. Tests cover malformed and unaligned records, roundtrip properties, elevated and restricted-token scans, and sanitizer-backed fuzzing.

The Python platform API exposes `api.platform.is_elevated()` and `api.platform.relaunch_elevated(args, executable=None)`. On Windows the latter requests consent for the current executable, or the given one, with explicit arguments and raises `api.Cancelled` if consent is declined. The original process remains under the caller's control. POSIX reports effective UID and raises `api.Unsupported` for elevated relaunch.

## Safety

Destructive operations are planned with safety as a default: confirmation, dry-run support, trash or recycle bin by default, protected paths, and no link following when deleting. Scanning is available through the Python API; deleting and moving files are not implemented.

## Python scanning

```python
from dafree.api import ScanRequest, scan

result = scan(ScanRequest(["."]))
print(result.summary.bytes, result.summary.files)
for node_id in result.tree.children(result.tree.roots()[0]):
    print(result.tree.name(node_id), result.tree.node(node_id).size)
```

`start_scan(request)` returns a handle with progress, pause, resume, cancel,
`wait(timeout_ms)`, partial snapshots, and a once-only `take_result()`. Waiting
releases the Python GIL. Trees remain usable after their scan handle is discarded.
Paths preserve POSIX undecodable bytes and Windows lone surrogates. Links are not
followed by default. Blocking `scan` invokes optional progress callbacks on its
calling thread; native workers never call Python. Errors derive from
`dafree.api.errors.DafreeError`, with classified `ScanError` and `ExcludeError` values.

Owner names are lazy by default: call `tree.resolve_owners(node_ids)` to resolve
selected identities. Nodes sharing an owner identity reuse its cached display
name. `ScanRequest(..., owner=OwnerMode.EAGER)` resolves names before completion;
`OwnerMode.OFF` omits owner identities and lookups. Unknown POSIX UIDs display as
decimal numbers. A cancelled eager scan skips further owner lookups. Windows
queries file SIDs when owner data is requested and caches successful qualified
account names. `api.platform.owner_of(path)` also exposes owner lookup directly.

Use `api.save_snapshot(tree, path)` to keep a scan for later. `api.load_snapshot(path)`
restores the recorded tree, and `api.read_snapshot_header(path)` reads its provenance
without expanding the tree. See the [snapshot format reference](docs/reference/snapshot-format.md).

The scanner integration suite creates every fixture in test-owned temporary
directories. It includes 100,000 siblings, 300 nested levels, a sparse 5 GiB file,
and paths beyond ordinary platform limits. Linux mount tests use a temporary
tmpfs mount and always unmount it during cleanup; CI requires these checks to run.

## Contributing and support

- [Documentation](docs/index.md)
- [Memory budgets, benchmarks, and fixture tools](docs/performance.md)
- [Contributing guide](CONTRIBUTING.md)
- [Code of Conduct](CODE_OF_CONDUCT.md)
- [Security policy](SECURITY.md)
- [Report a bug or request a feature](https://github.com/Ahmed41022/disk-analyzer-free/issues)

## License and third-party software

The project is licensed under the [MIT License](LICENSE). PySide6-Essentials and shiboken6 use LGPL-3.0 and remain separate dependencies. Distribution notices and source pointers will accompany packaged builds.

Disk Analyzer Free is not affiliated with or endorsed by JAM Software. TreeSize is a trademark of JAM Software.
