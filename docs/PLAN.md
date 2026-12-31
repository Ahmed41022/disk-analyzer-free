# Disk Analyzer Free — Implementation Plan (v1.0) · Python + C++ edition

> **Audience:** an autonomous coding agent building this project from an empty GitHub repository.
> **Rule zero:** this document is the spec. Where it is silent, make the most conservative reasonable choice and record it in `DECISIONS.md` (see §11).

---

## Product-owner parallel execution override — 2026-11-20

After M5, run M6, M7 and M8 concurrently with the primary engineer and at most two helpers in isolated milestone workspaces. Tasks remain sequential within each stream; shared interfaces and task dependencies require coordination and review. Preserve all original acceptance criteria, task commits and full CI gates. Keep local progress checkpoints so interrupted work can resume.

## Product-owner execution override — 2026-10-31

The original task specifications below remain in force; this order supersedes their milestone sequencing:

1. Complete the wheel/CI/documentation prerequisites recorded in DECISIONS.md.
2. Implement T2.7 only; T2.1–T2.6 follow M4-core. In T2.1 replace the scaffold enum with the single planned `Exit` enum.
3. Implement M4-core as T4.1–T4.8 and T4.13. Pause M3 until M4-core completes. Defer T4.9–T4.12 and T4.14, while wrapping all new UI strings in `_()`.
4. One PR per group: `[T2.7]`, `[T4.1]`, `[T4.2–T4.3]`, `[T4.4–T4.5]`, `[T4.6–T4.8]`, `[T4.13]`.
5. Until M4-core completes, PRs require lint, the full Linux correctness suite, Windows/macOS C++ correctness and GUI smoke. Wide 100k, performance, coverage, and sanitizers run on main/nightly (manual full validation on main). Retain every test threshold and assertion. Report each CI job duration in the PR summary.
6. M8 deletion/move must use the fd-relative, no-follow C++ remover only; never reuse path-based stat/remove helpers. All original trash/confirmation/dry-run safety rules remain required.

M4-core completed on main `b39d472` with all 21 full jobs green. M3 resumed at T3.1. T3.7 and deferred M2 precede T3.5 because its acceptance tests require the native elevation API and scan command (D-0061). The temporary light PR CI exception above has expired. Existing gates run on every configured workflow event again.

See DECISIONS.md for the pending §7.3 CI inventory and dependency adaptations.

Deferred M2 completed on main `5051c02`, supplying the scan command and restoring the PR benchmark gate. M3 uses those prerequisites for volume scans, owner lookup, elevation, and nightly fuzzing.

---

## 0. Project identity, scope and global assumptions

### 0.1 Name and identifiers

| Item                                               | Value                                                                                 |
| -------------------------------------------------- | ------------------------------------------------------------------------------------- |
| Product name (UI, installers, docs)                | **Disk Analyzer Free**                                                                |
| Repository name                                    | `disk-analyzer-free`                                                                  |
| PyPI distribution name                             | `disk-analyzer-free`                                                                  |
| Python import package                              | `dafree`                                                                              |
| Native extension module                            | `dafree._core` (C++20, built with nanobind)                                           |
| C++ namespace / CMake target                       | `dafree` / `dafree_core` (static lib)                                                 |
| CLI command                                        | `dafree`                                                                              |
| GUI executable                                     | `Disk Analyzer Free` (Windows `DiskAnalyzerFree.exe`), launched also via `dafree gui` |
| App identifier (macOS bundle id, Linux desktop id) | `io.github.OWNER.diskanalyzerfree` (`OWNER` = Ahmed41022 `DECISIONS.md`)              |
| Snapshot file extension                            | `.dafsnap`                                                                            |
| License                                            | **MIT** (see §8.6)                                                                    |

**Name clash check (performed 2026-10-30):**

- `disk-analyzer-free`, `diskanalyzerfree`, `dafree`, `dafree-core`, `dafree-cli`: not registered on crates.io, npm, PyPI or Homebrew.
- `daf` / `daf-core` are taken on crates.io (unrelated directory lister), hence the short name `dafree`.
- No well-known project uses the exact name "Disk Analyzer Free". Similar _generic_ names exist on download sites ("Disk Usage Analyzer Free", "Free Disk Usage Analyzer"), and GNOME's Baobab is displayed as "Disk Usage Analyzer". The name is descriptive rather than distinctive (hard to trademark or search for). It is the product owner's explicit choice; do not rename.
- Never use "TreeSize", JAM Software's logo, icons, screenshots, colours, UI/help wording or code. The app icon is an original design: a stylised treemap square (source `assets/icon/icon.svg`; platform icons generated by `tools/make_icons.py` using Qt's SVG renderer).

### 0.2 Feature scope summary

v1.0 includes every feature in the brief **except** SSH/SFTP scanning, which is milestone **M11 (post-1.0)**. PDF export is in v1.0 (M9) and is the first item allowed to slip to 1.1 (with a `DECISIONS.md` entry).

### 0.3 Global assumptions (record each in `DECISIONS.md` on day one)

| #   | Assumption                                                                                                                                                                                                                                                                                          |
| --- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| A1  | Supported OS for v1.0: Windows 10 22H2+/11 (x86_64; arm64 best-effort, see A12), macOS 13+ (arm64 and x86_64), Linux with glibc ≥ 2.35 (x86_64) and ≥ 2.39 (aarch64), per D-0126.                                                                                                                                           |
| A2  | Python **3.12–3.15** supported for the pip package (NumPy 2.5 requires ≥ 3.12). Frozen installers bundle **CPython 3.14** (mature; 3.15 is weeks old at plan time). Native extension built against the **stable ABI (abi3, cp312)** so one wheel per platform covers all supported Python versions. |
| A3  | C++20. Compilers: MSVC 2022 (v143) on Windows, GCC ≥ 12 on Linux (manylinux_2_28 toolchain for wheels), Apple Clang ≥ 15 on macOS. CMake ≥ 3.26.                                                                                                                                                    |
| A4  | Size units default to **base-1024** with labels `KB/MB/GB/TB` (Windows Explorer convention). Settings offer IEC labels (`KiB`) and SI base-1000. CLI: `--si`, `--iec-labels`.                                                                                                                       |
| A5  | "Size" = logical length; "Allocated" = bytes allocated on disk. Directory entries themselves count 0 in both.                                                                                                                                                                                       |
| A6  | Default scan does **not** follow symlinks/junctions and does **not** cross filesystem boundaries (both are options).                                                                                                                                                                                |
| A7  | Hard-linked files are counted once per scan (first occurrence); other occurrences are listed, flagged `HARDLINK_DUP`, and contribute 0 to totals.                                                                                                                                                   |
| A8  | Windows Alternate Data Streams excluded by default (`include_ads` option).                                                                                                                                                                                                                          |
| A9  | Timestamps stored at 1-second resolution as `uint32` seconds since the Unix epoch (0 = unknown; pre-1970 → 1; post-2106 → `UINT32_MAX`).                                                                                                                                                            |
| A10 | Owner resolution is lazy (visible rows, owner filters/searches, exports that include owner).                                                                                                                                                                                                        |
| A11 | Scheduling uses the OS scheduler only (Task Scheduler / launchd / systemd user timers, crontab fallback).                                                                                                                                                                                           |
| A12 | Windows arm64 installers are produced only if PySide6-Essentials publishes win_arm64 wheels for the bundled Python at release time; otherwise skipped with a `DECISIONS.md` note. The pip wheel for win_arm64 is always built (core has no Qt dependency).                                          |
| A13 | Primary UI language `en-US`; `ar` (RTL) and `de` ship initially. Strings use **gettext** (`.po/.mo`, managed with Babel) for both CLI and GUI.                                                                                                                                                      |
| A14 | Code signing (Authenticode, Apple notarization) runs only when repository secrets exist; unsigned builds otherwise.                                                                                                                                                                                 |
| A15 | The GUI is a desktop **Qt Widgets** app (not QML) for mature accessibility, native-feeling tables and lower memory.                                                                                                                                                                                 |

---

## 1. Technology decision

### 1.1 Constraint from the product owner

The product must be **Python-based with a C++ core**. This section justifies the concrete libraries within that constraint and records the measurements that shaped the architecture.

### 1.2 Measurements taken while planning (2-core Linux container, warm cache, single thread unless noted)

| Test                                                     | Pure Python                                                                                 | C++                            | Rust (reference)           |
| -------------------------------------------------------- | ------------------------------------------------------------------------------------------- | ------------------------------ | -------------------------- |
| Scan folders + read sizes, per 1M entries                | 2.4 s (`os.scandir`)                                                                        | 1.2–1.9 s (`openat`/`fstatat`) | 1.25–1.4 s (same syscalls) |
| Same scan with 8 Python threads                          | 3.4 s (GIL-bound, slower)                                                                   | scales with cores              | scales with cores          |
| MFT-style record parsing, per 1M records                 | 2.1 s (`struct`)                                                                            | 0.065 s                        | 0.064 s                    |
| Memory per tree node                                     | 276 B (objects with `__slots__`) / 90 B (NumPy arrays)                                      | 88 B design (§2.3)             | same                       |
| PySide6 `QTableView`, 10M-row model, jump-scroll repaint | median 15 ms, p95 22 ms with page cache + custom delegate (53 ms median with a naive model) | —                              | —                          |

Conclusions that drive the design:

1. **Everything per-file runs in C++** (enumeration, MFT parsing, tree storage, aggregation, sorting/filtering, treemap, hashing, snapshots, CSV/JSON export). Python never loops over all nodes in normal operation.
2. **Python owns orchestration and UX:** GUI, CLI, query parsing, HTML/PDF reports, scheduling, settings, delete/move planning.
3. The GUI's table must fetch **pages of rows** from C++ and paint with a **custom delegate**; a naive `QAbstractItemModel.data()` per role per cell is 3× too slow.
4. Speed difference between C++ and Rust is within noise; how the OS is called (directory-relative syscalls, batched Windows enumeration) matters more than language.

### 1.3 Library choices (compared and decided)

| Concern                             | Options considered                                                                                                                                                                                                      | Decision                                                                                                                                              | Why                                                                                                                                                                                                                                                               |
| ----------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| C++ ↔ Python bindings               | pybind11, **nanobind**, Cython, ctypes                                                                                                                                                                                  | **nanobind 3.x** (BSD-3)                                                                                                                              | Smaller/faster binaries than pybind11, supports Python stable ABI (one abi3 wheel), zero-copy NumPy arrays via `nb::ndarray`, generated `.pyi` stubs (`nanobind.stubgen`).                                                                                        |
| Build backend                       | setuptools + CMake, meson-python, **scikit-build-core**                                                                                                                                                                 | **scikit-build-core 1.x** (Apache-2.0)                                                                                                                | Native CMake projects, first-class nanobind support, editable installs, works with cibuildwheel.                                                                                                                                                                  |
| Wheel building                      | manual, **cibuildwheel**                                                                                                                                                                                                | **cibuildwheel 4.x** (BSD-2)                                                                                                                          | manylinux/macOS/Windows wheels incl. aarch64, runs tests inside built wheels.                                                                                                                                                                                     |
| GUI toolkit                         | **PySide6 (Qt 6, LGPL)**, PyQt6 (GPL → incompatible with MIT distribution terms we want), Tkinter (cannot virtualize millions of rows), Dear PyGui (weak accessibility/RTL), Flet/pywebview (web stack, larger runtime) | **PySide6-Essentials 6.12** (LGPL-3.0)                                                                                                                | Virtualized model/view tables that handle 10M rows (measured), full Unicode/RTL shaping via HarfBuzz, accessibility on all OSes, `QPdfWriter` for PDF reports, mature theming. Essentials excludes GPL-only modules (Qt Charts etc.).                             |
| Charts                              | Qt Charts (**GPL-only**, rejected), matplotlib (heavy), **own QPainter widgets**                                                                                                                                        | Own widgets                                                                                                                                           | Small, themeable, accessible, no license conflict.                                                                                                                                                                                                                |
| CLI                                 | argparse, Typer, **click + rich**                                                                                                                                                                                       | **click 8** (BSD-3) + **rich** (MIT)                                                                                                                  | Mature subcommands, shell completion, tested via `CliRunner`; rich for tables/progress.                                                                                                                                                                           |
| Settings paths                      | own code, **platformdirs**                                                                                                                                                                                              | platformdirs (MIT)                                                                                                                                    | Correct per-OS dirs; portable mode overrides.                                                                                                                                                                                                                     |
| Trash                               | own code, **Send2Trash**                                                                                                                                                                                                | Send2Trash (BSD-3)                                                                                                                                    | Windows Recycle Bin, macOS Trash, freedesktop trash.                                                                                                                                                                                                              |
| i18n                                | Fluent, Qt Linguist, **gettext + Babel**                                                                                                                                                                                | gettext + Babel (BSD-3)                                                                                                                               | One catalogue for CLI and GUI; Python stdlib runtime; plural forms. Qt's own dialog translations loaded from PySide6's bundled `qtbase_*.qm`.                                                                                                                     |
| Freezing/installers                 | Briefcase, Nuitka, **PyInstaller**                                                                                                                                                                                      | PyInstaller 6 (onedir) + WiX v5 (MSI) + Inno Setup 6 (EXE) + appimagetool & nfpm (AppImage/deb/rpm) + hdiutil (dmg)                                   | onedir keeps Qt as separate shared libraries (LGPL relinking requirement satisfied); proven with PySide6; the tools are build-time only. PyInstaller is GPL-2.0 _with bootloader exception_, which explicitly permits distributing frozen apps under any license. |
| C++ test framework                  | GoogleTest, Catch2, **doctest**                                                                                                                                                                                         | doctest (MIT)                                                                                                                                         | Header-only, fast compile.                                                                                                                                                                                                                                        |
| C++ benchmarks                      | **Google Benchmark** (Apache-2.0)                                                                                                                                                                                       | Google Benchmark                                                                                                                                      | JSON output for CI comparison.                                                                                                                                                                                                                                    |
| Compression / hashing / regex (C++) | —                                                                                                                                                                                                                       | zstd (BSD), BLAKE3 C (CC0/Apache-2.0), xxHash (BSD-2), SHA-256 (vendored public-domain implementation, tested against NIST vectors), PCRE2 (BSD-3)    | All MIT-compatible, fetched via CMake `FetchContent` pinned by version + SHA256.                                                                                                                                                                                  |
| Python dev tooling                  | —                                                                                                                                                                                                                       | ruff (lint+format), mypy `--strict`, pytest, pytest-qt, Hypothesis (MPL-2.0, dev only), coverage.py, gcovr, clang-format, clang-tidy, MkDocs Material | Standard, CI-friendly.                                                                                                                                                                                                                                            |

Pinned versions (verified on PyPI 2026-10-30; agent uses latest compatible patch at implementation time): `nanobind 3.1`, `scikit-build-core 1.1`, `cibuildwheel 4.3`, `PySide6-Essentials 6.12`, `pyinstaller 6.22`, `click 8.5`, `rich 15`, `platformdirs 4.14`, `Send2Trash 2.1`, `babel 2.18`, `numpy 2.5`, `pytest 9.2`, `pytest-qt 4.5`, `hypothesis 6.17x`, `ruff 0.17`, `mypy 2.4`, `gcovr 8.8`, `mkdocs-material 9.8`, `mkdocs-click 0.9`, `jsonschema 4.26`.

**Dependency license policy:** runtime dependencies must be MIT, BSD-2/3, Apache-2.0, ISC, Zlib, PSF, CC0/Unlicense, MPL-2.0 or BSL-1.0 — **plus one named exception: PySide6-Essentials / shiboken6 / Qt under LGPL-3.0**, shipped as separately replaceable shared libraries with license text and source pointer (§8.6). GPL/AGPL/SSPL runtime dependencies are forbidden. Build/test-only tools may be any OSI license (e.g., PyInstaller GPL+exception, Hypothesis MPL-2.0) because they are not distributed. Enforced in CI (§7).

---

## 2. Architecture

### 2.1 High-level picture

```
┌──────────────────────────── Python package `dafree` ────────────────────────────┐
│                                                                                  │
│  dafree.gui (PySide6 Widgets)          dafree.cli (click + rich)                 │
│   MainWindow · TreeTableModel ·          scan · top · types · age · find ·        │
│   Treemap/Chart widgets · dialogs        dupes · empty · snapshot · diff ·        │
│        │                                 export · delete · mv · schedule          │
│        └──────────────┬───────────────────────┘                                  │
│                       ▼                                                          │
│  dafree.api  (typed, Pythonic facade; the ONLY layer that imports _core)         │
│  dafree.query (parser → FilterSpec)   dafree.actions (plans, safety, trash)      │
│  dafree.report (HTML, PDF)            dafree.schedule (cron, OS schedulers, alerts)│
│  dafree.settings / dafree.paths (portable)   dafree.i18n (gettext)              │
└───────────────────────┬──────────────────────────────────────────────────────────┘
                        │ nanobind (GIL released for all long C++ calls)
┌───────────────────────▼──────────────────── C++20 `dafree_core` ────────────────┐
│ model: Node arena · SegVector · NameArena · interners · aggregation              │
│ scan:  ScanEngine (worker pool + builder) · FsBackend · exclusions · progress    │
│ view:  TreeView (flatten/sort/filter) · FilterSpec evaluator (globs, PCRE2)      │
│ analysis: top-N · ext/age stats · empty · duplicates pipeline · diff             │
│ io:    snapshot (.dafsnap, zstd) · CSV/JSON streaming writers                    │
│ viz:   treemap layout + cushion raster renderer                                  │
│ platform: posix (openat/statx/getattrlistbulk) · windows (FileIdExtd enum,       │
│           MFT reader, SID owner, long paths, elevation, no-follow delete) ·     │
│           volume info (network/rotational) · mft/ pure parser (all OSes)         │
└──────────────────────────────────────────────────────────────────────────────────┘
```

### 2.2 Components and responsibilities

| Component              | Language | Responsibility                                                                                                                            | May depend on            |
| ---------------------- | -------- | ----------------------------------------------------------------------------------------------------------------------------------------- | ------------------------ |
| `core/src/platform/`   | C++      | All OS calls: enumeration, metadata, MFT volume I/O, owner lookup, volume info, elevation, no-follow recursive delete, properties dialog. | OS SDKs only             |
| `core/src/mft/`        | C++      | Pure NTFS record parser (compiled and tested on all OSes).                                                                                | —                        |
| `core/src/model/`      | C++      | `Tree`, `TreeBuilder`, arenas, aggregation, incremental re-aggregation, subtree replace.                                                  | —                        |
| `core/src/scan/`       | C++      | `ScanEngine`, `FsBackend` interface + `LocalBackend`, exclusions, hard-link/mount/symlink policy, progress & issue queues.                | platform, model          |
| `core/src/view/`       | C++      | `TreeView`, sorting, `FilterSpec` evaluation.                                                                                             | model                    |
| `core/src/analysis/`   | C++      | top-N, extension/age stats, empty finder, duplicates, diff.                                                                               | model, view              |
| `core/src/io/`         | C++      | snapshot format, CSV/JSON writers.                                                                                                        | model                    |
| `core/src/viz/`        | C++      | treemap layout and raster rendering, hit testing.                                                                                         | model                    |
| `bindings/`            | C++      | nanobind module `_core`; conversion of paths/strings; GIL management; NumPy views.                                                        | all core                 |
| `src/dafree/api/`      | Python   | Typed facade over `_core` (dataclasses, enums, exceptions); no other module imports `_core` directly.                                     | `_core`                  |
| `src/dafree/query/`    | Python   | Query language lexer/parser → `FilterSpec` (consumed by C++).                                                                             | api                      |
| `src/dafree/actions/`  | Python   | Delete/move plans, protected paths, confirmation tokens, progress and reports for native no-follow actions.         | api                      |
| `src/dafree/report/`   | Python   | HTML (Jinja-free templating) and PDF (`QPdfWriter`, offscreen Qt).                                                                        | api, i18n (PDF: PySide6) |
| `src/dafree/schedule/` | Python   | Specs, cron, OS scheduler backends, alerts, notifications.                                                                                | api, report              |
| `src/dafree/cli/`      | Python   | click commands, output formatting, exit codes.                                                                                            | all non-GUI Python       |
| `src/dafree/gui/`      | Python   | PySide6 application.                                                                                                                      | all Python               |
| `tests/testkit/`       | Python   | Fixture builder + oracle (used by Python tests and to generate C++ test inputs).                                                          | —                        |
| `tools/`               | Python   | Dev automation (fixtures, bench compare, bump, i18n check, licenses, dist).                                                               | —                        |

**Rules:** only `core/src/platform/` contains `#include <windows.h>`/POSIX headers and OS `#ifdef`s. Only `dafree.api` imports `dafree._core`. GUI code never calls `_core` directly. C++ code compiles warning-free with `-Wall -Wextra -Wpedantic -Wconversion -Wshadow -Werror` (GCC/Clang) and `/W4 /WX /permissive-` (MSVC).

### 2.3 Core data model (C++, `core/include/dafree/model.hpp`)

Design goals: ≤ 100 bytes resident per node after scan, ≤ 140 bytes peak during a walk scan; no per-node heap allocation; children of a directory **contiguous**; `parent < child` for every node (single reverse pass aggregates).

```cpp
namespace dafree {

using NodeId = std::uint32_t;                 // max ~4.29 billion nodes per tree
inline constexpr NodeId kRoot = 0;            // synthetic root; children = scan targets
inline constexpr NodeId kNone = 0xFFFF'FFFFu;

enum NodeFlags : std::uint16_t {
    kDir            = 1u << 0,
    kSymlink        = 1u << 1,   // never descended unless follow_symlinks
    kReparse        = 1u << 2,   // Windows junction / other reparse point
    kMountPoint     = 1u << 3,   // filesystem boundary (not descended by default)
    kHardlinkDup    = 1u << 4,   // additional link of an already counted inode
    kHidden         = 1u << 5,
    kSystem         = 1u << 6,
    kAccessDenied   = 1u << 7,   // could not list (dir) or stat (file)
    kPartial        = 1u << 8,   // listing incomplete (error mid-enumeration / cancelled)
    kSparse         = 1u << 9,
    kCompressed     = 1u << 10,
    kCloudPlaceholder = 1u << 11,// OneDrive/iCloud dataless; never opened
    kExcluded       = 1u << 12,  // excluded/deleted; contributes nothing, hidden from views
    kError          = 1u << 13,
    kAllocUnreliable= 1u << 14,  // network FS / SFTP: allocated is an estimate
    kSynthetic      = 1u << 15,
};

struct Node {                    // 56 bytes, naturally aligned, no padding
    NodeId        parent;        // kNone for root
    NodeId        first_child;   // kNone if none
    std::uint32_t child_count;
    std::uint32_t name_off;      // offset into NameArena
    std::uint16_t name_len;      // bytes
    std::uint16_t flags;         // NodeFlags
    std::uint32_t ext_id;        // ExtInterner id, 0 = none
    std::uint64_t size;          // files: logical; dirs: aggregated
    std::uint64_t alloc;         // files: allocated; dirs: aggregated
    std::uint32_t mtime, btime, atime;   // A9
    std::uint32_t owner;         // OwnerTable id, 0 = unresolved
};
static_assert(sizeof(Node) == 56 && alignof(Node) == 8);
static_assert(std::is_trivially_copyable_v<Node>);

struct Counts { std::uint32_t files = 0, dirs = 0; };   // per node, below it (8 bytes)

// Segmented vector: 65,536 elements per segment; never reallocates existing segments
// (no 2x/3x copy spike on growth, stable references).
template <class T> class SegVector {
public:
    std::uint32_t push_back(const T& v);                         // throws CapacityError past UINT32_MAX
    std::pair<std::uint32_t, std::uint32_t> append(std::span<const T> vs); // [first, last) contiguous
    T& operator[](std::uint32_t i); const T& operator[](std::uint32_t i) const;
    std::uint32_t size() const noexcept;
    std::size_t heap_bytes() const noexcept;
    void shrink_last();                                           // trims last segment
    // Exposed to Python as read-only NumPy views per segment (see §2.9)
};

// Names as raw native bytes: UTF-8/arbitrary bytes on POSIX; WTF-8 on Windows
// (UTF-16 with possible lone surrogates, encoded losslessly). 1 MiB chunks; a name never spans chunks.
class NameArena {
public:
    std::pair<std::uint32_t, std::uint16_t> push(std::string_view native_bytes); // throws NameTooLong (>65535 B)
    std::string_view get(std::uint32_t off, std::uint16_t len) const;
    std::size_t heap_bytes() const noexcept;
};

class ExtInterner;   // lowercase extension → id (0 = none), ≤ 16 bytes, no spaces
class OwnerTable;    // id → display name; key = uid | SID bytes | remote string

struct ScanMeta {
    std::int64_t started_at = 0, finished_at = 0;   // unix seconds
    ScanModeUsed mode{};                            // Walk | Mft | Sftp
    ScanOptions options;                            // as used
    std::string host, os, app_version;
    std::vector<VolumeInfo> volumes;
    IssueSummary issues;                            // counts per kind + first 1,000 issues
    bool cancelled = false;
};

class Tree {
public:
    std::uint32_t size() const noexcept;
    const Node& node(NodeId) const;
    Counts counts(NodeId) const;
    std::string_view name_bytes(NodeId) const;              // root nodes: full root path
    std::optional<std::string_view> ext(NodeId) const;
    std::optional<std::string_view> owner_name(NodeId) const;
    std::pair<NodeId, NodeId> children(NodeId) const;       // [first, last)
    std::optional<NodeId> parent(NodeId) const;
    std::string path_bytes(NodeId) const;                   // native bytes, O(depth)
    std::uint16_t depth(NodeId) const;
    std::optional<NodeId> find_path(std::string_view native_path) const; // case-insensitive on Windows/macOS
    std::span<const NodeId> roots() const;
    MemoryReport memory_usage() const;
    void set_owner(NodeId, OwnerKey, std::string_view display);
    void mark_deleted(NodeId);                              // kExcluded + incremental re-aggregation
    void replace_subtree(NodeId at, const Tree& fresh, NodeId fresh_root); // O(n) rebuild, keeps invariants
    const ScanMeta& meta() const noexcept;
private:
    SegVector<Node> nodes_; SegVector<Counts> counts_; NameArena names_;
    ExtInterner exts_; OwnerTable owners_; std::vector<NodeId> roots_;
    std::vector<std::string> root_paths_; ScanMeta meta_;
};

class TreeBuilder {
public:
    explicit TreeBuilder(std::vector<std::string> root_paths); // creates kRoot + one node per root
    struct NewNode { std::string_view name; std::uint16_t flags; std::uint64_t size, alloc;
                     std::uint32_t mtime, btime, atime; std::optional<OwnerKey> owner; };
    // Appends all entries of `dir` contiguously; at most once per dir (throws AlreadyPopulated).
    std::pair<NodeId, NodeId> add_children(NodeId dir, std::span<const NewNode> entries);
    void mark(NodeId, std::uint16_t flags);
    void aggregate_partial();             // used for live progress (§2.3.1)
    Tree finish(ScanMeta meta) &&;        // aggregate + shrink
};
} // namespace dafree
```

#### 2.3.1 Aggregation (pseudocode, `core/src/model/aggregate.cpp`)

```text
fn aggregate(nodes, counts):
    for id in 0..len: if nodes[id].flags & kDir: nodes[id].size = nodes[id].alloc = 0; counts[id] = {0,0}
    for id in (1..len).reverse():                # parent < child ⇒ children done before parent
        n = nodes[id]; p = n.parent
        contributes = !(n.flags & (kHardlinkDup | kExcluded))
        if contributes: nodes[p].size += n.size; nodes[p].alloc += n.alloc   (saturating)
        if n.flags & kDir and !(n.flags & kExcluded):
            counts[p].dirs  += 1 + counts[id].dirs
            counts[p].files += counts[id].files
        else if !(n.flags & kExcluded):
            counts[p].files += 1                 # hard-link duplicates are still entries
```

O(n), reverse sequential access; 10M nodes ≈ 30–60 ms. During a scan, `aggregate_partial()` runs at most once per second (skipped if the previous run took > 20% of the interval). `mark_deleted` walks the parent chain subtracting (O(depth)).

#### 2.3.2 Memory budget per node

| Structure                                                                                               | Bytes/node |
| ------------------------------------------------------------------------------------------------------- | ---------- |
| `Node`                                                                                                  | 56         |
| `Counts`                                                                                                | 8          |
| Names (typical average)                                                                                 | ~22        |
| Interners, owner table, segment slack                                                                   | ~2         |
| **Steady state**                                                                                        | **~88**    |
| Scan-time extras (work queue paths, hard-link set — all FileIds on Windows walk mode, freed after scan) | +10 to +40 |

### 2.4 Scanner (C++, `core/include/dafree/scan.hpp`)

```cpp
namespace dafree {
enum class ScanMode { Auto, Walk, Mft };
enum class OwnerMode { Off, Lazy, Eager };
enum class HardlinkMode { Dedup, CountAll };

struct ExcludeRules {
    std::vector<std::string> paths;   // absolute native paths; subtree excluded
    std::vector<std::string> globs;   // gitignore-style; no '/' ⇒ matches name at any depth; with '/' ⇒ anchored at root
    bool hidden = false;              // dotfiles (POSIX), UF_HIDDEN (macOS), FILE_ATTRIBUTE_HIDDEN (Windows)
    bool system = false;              // FILE_ATTRIBUTE_SYSTEM (Windows); no-op elsewhere
};
// Exclusion removes entries from the tree AND totals; size-based hiding is a view filter (§2.5).

struct ScanOptions {
    std::vector<std::string> targets; // ≥1, absolute, non-overlapping (else ScanError::OverlappingTargets)
    ScanMode mode = ScanMode::Auto;
    unsigned threads = 0;             // 0 = auto (§2.6)
    bool follow_symlinks = false, cross_filesystems = false;
    ExcludeRules exclude;
    OwnerMode owner = OwnerMode::Lazy;
    HardlinkMode hardlinks = HardlinkMode::Dedup;
    bool include_ads = false, show_ntfs_metafiles = true;
    std::uint32_t progress_interval_ms = 250;
};

enum class ScanState : std::uint8_t { Running, Paused, Finalizing, Done, Cancelled, Failed };
struct ScanProgress { std::uint64_t files, dirs, bytes, alloc, issues; std::string current;
                      std::uint64_t elapsed_ms; ScanState state; std::optional<std::uint64_t> est_total; ScanModeUsed mode; };
enum class IssueKind : std::uint8_t { AccessDenied, NotFound, PathTooLong, InvalidName, Io, Timeout, SymlinkLoop, Orphaned, Changed, Other };
struct ScanIssue { std::string path; IssueKind kind; std::string message; };
struct Notice { enum Kind { FastModeUnavailable, NetworkVolume, RotationalDisk, HardlinkDedupDisabled } kind; std::string detail; };

class ScanHandle {   // thread-safe; all methods non-blocking except wait()
public:
    ScanProgress progress() const;                       // lock-free snapshot of atomics + current path under tiny mutex
    std::vector<ScanIssue> drain_issues(std::size_t max);// bounded queue (100k), overflow only counted
    std::vector<Notice> drain_notices();
    void pause(); void resume(); void cancel();
    bool wait(std::chrono::milliseconds timeout);        // true when finished
    std::shared_ptr<const Tree> partial_tree() const;    // copy-on-demand snapshot for live UI (≤ 1/s)
    ScanResult take_result();                            // after finished: Tree + summary; throws if not finished
};
ScanHandle start_scan(ScanOptions opts, std::shared_ptr<FsBackend> backend);
}
```

**Python never receives callbacks from C++ threads.** The GUI polls `progress()` / `drain_*()` from a `QTimer` (250 ms); the CLI polls in its progress loop. This avoids GIL re-entry from worker threads entirely.

#### 2.4.1 Backend interface

```cpp
struct RawEntry {
    std::string name;                 // native bytes (WTF-8 on Windows)
    EntryKind kind;                   // File, Dir, Symlink, Junction, MountPoint, OtherReparse, Other
    std::uint64_t size = 0, alloc = 0;
    std::optional<std::int64_t> mtime, btime, atime;
    std::uint64_t dev = 0;            // volume serial on Windows
    std::uint64_t ino_lo = 0, ino_hi = 0; // FileId (128-bit on ReFS), inode on POSIX
    std::uint32_t nlink = 0;          // 0 = unknown
    bool hidden = false, system = false, sparse = false, compressed = false, cloud = false;
    std::optional<OwnerKey> owner;    // uid on POSIX; none on Windows walk (lazy)
};
struct DirListing { std::vector<RawEntry> entries; bool partial = false; std::vector<ScanIssue> issues; };

class FsBackend {
public:
    virtual ~FsBackend() = default;
    virtual BackendKind kind() const = 0;                                  // Local | Sftp
    virtual RawEntry stat_root(std::string_view path) = 0;                 // throws IoError
    virtual DirListing read_dir(std::string_view dir, const DirHint&) = 0; // no recursion, no "."/"..", no following
    virtual std::optional<VolumeInfo> volume_info(std::string_view path) = 0;
    virtual bool fast_scan(std::string_view root, const ScanOptions&, FastScanSink&) { return false; } // MFT
    virtual std::optional<std::pair<OwnerKey, std::string>> resolve_owner(std::string_view path, const OwnerKey* hint) = 0;
};
std::shared_ptr<FsBackend> make_local_backend();
std::shared_ptr<FsBackend> make_mock_backend(MockSpec spec);   // tests: in-memory tree, injectable errors/delays
```

#### 2.4.2 Walk-mode algorithm (single-writer design)

One **builder thread** owns `TreeBuilder` and dispatches work; **N workers** only do I/O.

```text
start_scan(opts):
    validate targets (exist, absolute, de-duplicate, reject nesting) → builder = TreeBuilder(roots)
    jobs = WorkQueue<Job{dir_id, path, dev, depth}>; results = BoundedQueue<DirResult>(4 * N)
    push one job per root; pending = #roots; start N workers + builder; return handle

worker:  while !cancelled: wait while paused; job = jobs.pop_or_wait(5ms); if none and pending==0: exit
         listing = backend.read_dir(job.path, hint(job)); results.push({job, listing})   # blocks ⇒ backpressure

builder: for {job, listing} in results:
    new_nodes = []; subdirs = []
    for e in listing.entries:
        if excluded(e, job.path): continue
        flags = flags_from(e)
        if e.kind == File and hardlinks == Dedup and e.nlink != 1:      # Windows walk: nlink 0 ⇒ always check
            if !seen.insert((e.dev, e.ino_hi, e.ino_lo)): flags |= kHardlinkDup
        if e.kind == Dir:
            if e.dev != job.dev and !cross_filesystems: flags |= kMountPoint   # not descended
            else subdirs.push(index)
        if e.kind in (Symlink, Junction) and follow_symlinks:
            t = backend.stat_follow(...); if t is dir and visited_dirs.insert(t.id): subdirs.push(index)
            else if t is dir: issue SymlinkLoop
        new_nodes.push(...)
    range = builder.add_children(job.dir_id, new_nodes)                  # contiguity guaranteed
    if listing.partial: mark kPartial; failed listing ⇒ mark kAccessDenied (or kError), size 0
    for i in subdirs: jobs.push({range.first + i, join(job.path, name), dev}); pending++
    pending--; update atomics; maybe aggregate_partial(); if pending == 0: break
    tree = builder.finish(meta); if owner == Eager: resolve owners (parallel lookups, single insertion)
```

Cancellation: workers stop; builder drains results, marks dirs with pending jobs `kPartial`, finishes with `meta.cancelled = true`. Pause: workers block between directories. Files vanishing between listing and stat are skipped (`NotFound`).

#### 2.4.3 Windows MFT fast mode (pseudocode)

Lives in `core/src/platform/windows/mft_reader.cpp` (volume I/O) + `core/src/mft/` (pure parser, compiled and unit-tested on all OSes with golden byte fixtures).

```text
mft_scan(volume_root "C:\\", opts, sink):
    if !is_elevated(): fail("not elevated")
    h = CreateFileW(L"\\\\.\\C:", GENERIC_READ, FILE_SHARE_READ|FILE_SHARE_WRITE|FILE_SHARE_DELETE, OPEN_EXISTING)  # denied ⇒ fail
    vd = DeviceIoControl(h, FSCTL_GET_NTFS_VOLUME_DATA)          # not NTFS ⇒ fail("not NTFS")
    rec_size = vd.BytesPerFileRecordSegment (1024 typical); cluster = vd.BytesPerCluster
    total = vd.MftValidDataLength / rec_size                     # progress denominator
    rec0 = read(vd.MftStartLcn * cluster, rec_size); apply_fixups(rec0)
    runs = decode_runlist(unnamed $DATA of rec0)                 # follow $ATTRIBUTE_LIST if present
    reader thread: read 8 MiB sector-aligned chunks along `runs` → bounded queue (4 chunks)
    parser pool (std::thread × cores): for each record slice i in chunk:
        signature "FILE" else skip (BAAD ⇒ issue); apply_fixups or skip with issue
        if !(flags & IN_USE): skip
        target = base_record_ref & 0xFFFFFFFFFFFF ? base : i        # extension records merge into base
        for attr in attributes(slice):                              # every offset/length bounds-checked
            0x10 STANDARD_INFORMATION → times (FILETIME→unix), attributes (hidden/system/sparse/compressed/reparse)
            0x30 FILE_NAME → (parent_ref, namespace, UTF-16 name); skip DOS-only names when a Win32 name exists for same parent
                             several FILE_NAMEs with different parents = hard links
            0x80 DATA unnamed: resident ⇒ size = value_len, alloc = 0
                               non-resident & lowest_vcn == 0 ⇒ size = data_size, alloc = compressed|sparse ? total_allocated : allocated_size
            0x80 DATA named (ADS) ⇒ add to size/alloc only if include_ads
        merge into per-thread partial index; merge partial indices (disjoint record numbers)
    build tree: root = record 5
        link (parent_idx → child) for each name; parent not in use or sequence mismatch ⇒ orphan (issue Orphaned, skipped)
        children lists via counting sort by parent (two passes, O(n))
        BFS from record 5 assigning NodeIds ⇒ parents before children, children contiguous
        multi-link records: first visited link counts, others kHardlinkDup
        NTFS metafiles (records 0–15, $Extend subtree) included as SYSTEM|HIDDEN entries under the volume root
            (they use real space; $MFT can be GBs). show_ntfs_metafiles=false omits them (documented).
        target is a subfolder ⇒ build volume tree, extract the subtree (re-index into a new Tree)
```

**Auto-mode policy:** for each volume (D-0134), use MFT iff every target on it is the local NTFS volume root (or depth ≤ 1), the process is elevated, and `follow_symlinks == false`. Any failure before the first record ⇒ `Notice::FastModeUnavailable{reason}` and a transparent walk scan; failure mid-way ⇒ discard, notice, walk. `ScanMode::Mft` never falls back (raises `MftUnavailable`). Parser functions return `Expected<T, MftError>` and never throw on malformed input; fuzzed nightly.

#### 2.4.4 Platform enumeration (walk mode)

| OS      | Enumeration                                                                                                                                                                          | Metadata                                                                                 | Notes                                                                                                                                                                                                                     |
| ------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------- | ------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------- |
| Windows | `CreateFileW(dir, FILE_LIST_DIRECTORY, FILE_FLAG_BACKUP_SEMANTICS)` + `GetFileInformationByHandleEx(FileIdExtdDirectoryInfo)` in 64 KiB buffers (fallback `FileIdBothDirectoryInfo`) | same call: `EndOfFile`, `AllocationSize`, times, attributes, `FileId`, `ReparsePointTag` | No per-file opens. All paths `\\?\`-prefixed (`\\?\UNC\server\share` for UNC). `nlink` unknown ⇒ dedup by FileId for all files. Cloud placeholders (`RECALL_ON_DATA_ACCESS`, `OFFLINE`, cloud reparse tags) never opened. |
| Linux   | `openat(O_DIRECTORY                                                                                                                                                                  | O_NOFOLLOW                                                                               | O_CLOEXEC)`+`getdents64`                                                                                                                                                                                                  | `statx(dirfd, name, AT_SYMLINK_NOFOLLOW, STATX_BASIC_STATS | STATX_BTIME)`, fallback `fstatat`on`ENOSYS` | `alloc = stx_blocks*512`; mount via `stx_dev` change or `STATX_ATTR_MOUNT_ROOT`; `ENAMETOOLONG` ⇒ open by walking components with `openat`. |
| macOS   | `getattrlistbulk` (name, objtype, data length, alloc size, times, fileid, devid, flags, linkcount); fallback `readdir`+`fstatat`                                                     | same call                                                                                | APFS clones overstate allocation (documented). Hidden = `UF_HIDDEN` or leading dot. Firmlink `/System/Volumes/Data` treated as a mount boundary.                                                                          |

Names stay raw native bytes end to end and are never normalized.

### 2.5 Views and filters (C++, `core/include/dafree/view.hpp`)

The GUI and `dafree scan --tree` never iterate the tree in Python; they use a `TreeView` that keeps a flattened list of visible rows.

```cpp
enum class SortKey : std::uint8_t { Name, Size, Alloc, PctParent, Files, Dirs, Mtime, Owner, Ext };
struct ViewOptions { SortKey sort = SortKey::Size; bool descending = true; bool dirs_first = false;
                     bool show_files = true; std::optional<FilterSpec> filter; bool resolve_owner = false; };

struct Row {   // what one table row needs; returned in pages
    NodeId id; std::uint16_t depth; bool has_children, expanded;
    std::string name;            // UTF-8 for display (lossless conversion happens in bindings, §2.9)
    std::uint64_t size, alloc; float pct_parent; std::uint32_t files, dirs, mtime;
    std::optional<std::string> owner, ext; std::uint16_t flags; std::uint8_t ext_category;
};

class TreeView {
public:
    TreeView(std::shared_ptr<const Tree>, ViewOptions);     // roots expanded one level
    TreeView(std::shared_ptr<TreeHandle>, std::shared_ptr<FsBackend>, ViewOptions); // D-0038: live owner context
    std::uint32_t row_count() const;
    std::vector<Row> rows(std::uint32_t start, std::uint32_t count) const;  // count ≤ 500
    std::uint32_t expand(NodeId);        // returns number of inserted rows (for beginInsertRows); O(k log k)
    std::uint32_t expansion_count(NodeId) const; // D-0044: pure preview BEFORE beginInsertRows
    std::uint32_t collapse_count(NodeId) const;  // pure preview BEFORE beginRemoveRows
    void expand_children(NodeId);        // native one-level child expansion, no Python tree walk
    std::uint32_t collapse(NodeId);      // returns number of removed rows
    std::uint32_t expand_to(NodeId);     // expands ancestors, returns row index
    void set_options(ViewOptions);       // re-sorts/re-filters, keeps expanded paths
    ViewOptions options() const;         // copied policy, preserving unrelated settings when sorting
    std::optional<std::uint32_t> index_of(NodeId) const;
};
```

- Sorting sorts a `std::vector<NodeId>` of a directory's children (arena never reordered); cached per `(dir, key, desc)` in an LRU of 256 entries. Name sort = natural order (`file2 < file10`), case-insensitive with simple Unicode case folding.
- Filtering: `FilterSpec` matches files; a directory row is visible iff it or a descendant matches. The visible set is computed once per filter change in a parallel pass into a bitset.

`FilterSpec` (built by the Python query parser, §2.8; evaluated in C++):

```cpp
struct Cmp64 { enum Op : std::uint8_t { Lt, Le, Eq, Ge, Gt } op; std::uint64_t v; };
struct FilterSpec {                           // expression tree, evaluated cheapest-first
    enum class Kind : std::uint8_t { And, Or, Not, Size, Alloc, Ext, NameGlob, PathGlob, Regex, Owner, Time, Type, Files, Flag };
    Kind kind; std::vector<FilterSpec> children;              // And/Or/Not
    Cmp64 cmp{}; TimeField time_field{}; std::vector<std::string> values; // exts, globs, owners
    std::string regex;                                          // PCRE2 pattern (UTF mode, case-insensitive default, 1 MiB compile limit)
    std::uint16_t flag = 0; bool type_dir = false;
};
```

Evaluation order inside `And`: flags/type → size/alloc → ext → time → globs → regex → owner (owner forces lazy resolution only for candidates that passed everything else).

### 2.6 Threading model

| Thread / pool                     | Count                                                                                        | Purpose                                                                                                     |
| --------------------------------- | -------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------- |
| Scan workers (C++ `std::jthread`) | auto: local SSD → `min(2×logical CPUs, 32)`; HDD (rotational) → 2; network FS → 16; SFTP → 8 | `read_dir` only                                                                                             |
| Scan builder (C++)                | 1                                                                                            | owns `TreeBuilder`, dispatches jobs                                                                         |
| MFT reader + parsers (C++)        | 1 + logical CPUs                                                                             | sequential volume reads, parallel record parsing                                                            |
| Analysis pool (C++)               | logical CPUs (shared `ThreadPool` singleton)                                                 | filtering, top-N, stats, layout                                                                             |
| Hashing (C++, duplicates)         | SSD `min(CPUs, 8)`; HDD 1 (files sorted by `(dev, inode)`); network 4                        | read + hash                                                                                                 |
| Python main thread                | 1                                                                                            | Qt event loop / CLI                                                                                         |
| Qt `QThreadPool` workers (Python) | ≤ 4                                                                                          | wrap blocking `_core` calls (find, dupes, export, snapshot I/O) so the UI never blocks; results via signals |

GIL policy: every binding that can take > 1 ms releases the GIL (`nb::call_guard<nb::gil_scoped_release>`); C++ never calls back into Python from non-Python threads. Shared trees are `std::shared_ptr<const Tree>`; mutations (owner resolution, delete updates, subtree replace) go through `TreeHandle` which holds a `std::shared_mutex` (readers: views/analysis; writer: mutations).

### 2.7 Platform abstraction (C++, `core/include/dafree/platform.hpp`)

```cpp
namespace dafree::platform {
DirListing read_dir(std::string_view dir);                         // per-OS impl of §2.4.4
RawEntry   stat_nofollow(std::string_view path);
RawEntry   stat_follow(std::string_view path);
struct VolumeInfo { std::string mount, fs_type, label; std::uint64_t serial, total, free; std::uint32_t cluster_size;
                    bool is_network, is_removable, supports_mft; std::optional<bool> is_rotational; };
std::optional<VolumeInfo> volume_info(std::string_view path);
std::vector<VolumeInfo>   list_volumes();                         // drives / mounts for the GUI sidebar
std::optional<std::pair<OwnerKey, std::string>> owner_of(std::string_view path);
std::optional<std::string> name_for_uid(std::uint32_t uid);
bool is_elevated();
void relaunch_elevated(std::span<const std::string> args);        // Windows: ShellExecuteExW "runas"; else throws Unsupported
RemoveReport remove_tree_nofollow(const PathCaptureRequest&, const RemoveOptions&); // §2.15
RemoveReport trash_tree_nofollow(const PathCaptureRequest&, const RemoveOptions&, const TrashLocations&);
bool show_properties(std::string_view path);                      // Windows SHObjectProperties; others → false
std::string to_verbatim(std::string_view path);                   // Windows \\?\ conversion (pure; compiled everywhere for tests)
}
```

Python implements reveal and open in the file manager. Native code performs confirmed trash and permanent removal through relative handles.

Detection details:

- **Network:** Windows `GetDriveTypeW == DRIVE_REMOTE` or UNC; Linux `statfs.f_type` ∈ {NFS `0x6969`, SMB `0x517B`, CIFS `0xFF534D42`, SMB2 `0xFE534D42`} or mountinfo fstype `fuse.sshfs`; macOS `f_fstypename` ∈ {`smbfs`, `nfs`, `afpfs`, `webdav`}.
- **Rotational:** Linux `/sys/dev/block/MAJ:MIN` → disk `queue/rotational`; Windows `IOCTL_STORAGE_QUERY_PROPERTY` (`StorageDeviceSeekPenaltyProperty`); macOS → unknown (treated as SSD).
- **Owner:** POSIX uid → `getpwuid_r` (cached); Windows `GetNamedSecurityInfoW(OWNER_SECURITY_INFORMATION)` → `LookupAccountSidW` (cached by SID; unresolvable ⇒ string SID).

### 2.8 Query language (Python parser → C++ `FilterSpec`)

Grammar (case-insensitive keywords; whitespace = AND; `OR` keyword; `-` prefix = NOT; parentheses):

```
query   := or_expr
or_expr := and_expr ("OR" and_expr)*
and_expr:= unary+
unary   := "-"? atom
atom    := "(" or_expr ")" | term
term    := field op value | bare_word
field   := size | alloc | ext | name | path | regex | owner | modified | created | accessed | type | files | flag
op      := ">" | ">=" | "<" | "<=" | "=" | ":"
value   := number unit? | duration | date | word | "quoted string" | v1,v2,...   (comma = OR within field)
unit    := B | KB | MB | GB | TB | KiB | MiB | GiB | TiB   (KB = 1024 per A4 unless --si)
duration:= number (d|w|m|y)   e.g. modified>1y = older than one year; modified<7d = newer than 7 days
date    := YYYY-MM-DD (local midnight)
bare_word → name glob "*word*"
```

Examples: `size>1GB ext:iso,img`, `modified>2y -path:*/node_modules/*`, `regex:"^IMG_\d{4}\.jpe?g$" owner:ahmed`, `type:dir files=0`, `flag:hardlink`.

```python
# src/dafree/query/__init__.py
class QueryError(Exception):
    span: tuple[int, int]          # character offsets for UI underline
    message_id: str                # gettext msgid
    arguments: Mapping[str, str]    # read-only interpolation data (D-0077)
    # Constructor accepts args=; inherited Exception.args remains a tuple.

def parse(text: str, *, si: bool = False, now: datetime | None = None, max_depth: int = 32) -> Query: ...
class Query:
    def to_filter_spec(self) -> "api.FilterSpec": ...   # nanobind-bound struct
    def needs_owner(self) -> bool: ...
    def __str__(self) -> str: ...                       # canonical form; parse(str(q)) == q
```

### 2.9 Bindings and Python API

**String/path rule:** Python `str` ⇄ native bytes conversion happens only in `bindings/strings.cpp`:

- POSIX: bytes → `PyUnicode_DecodeFSDefaultAndSize` (UTF-8 + `surrogateescape`), str → `PyUnicode_EncodeFSDefault`. Identical to `os.fsdecode/fsencode`, so every path round-trips, including invalid UTF-8.
- Windows: WTF-8 → `PyUnicode_DecodeUTF8(..., "surrogatepass")`, str → UTF-8 with `surrogatepass`. Lone surrogates round-trip.

**Module layout** (`dafree._core`, stubs generated to `src/dafree/_core.pyi` by `python -m nanobind.stubgen`; CI fails if stale):

```python
# Selected public surface of dafree._core (all classes final; exceptions map from C++ types)
class ScanOptions: targets: list[str]; mode: ScanMode; threads: int; follow_symlinks: bool; cross_filesystems: bool
                   exclude: ExcludeRules; owner: OwnerMode; hardlinks: HardlinkMode; include_ads: bool; show_ntfs_metafiles: bool
def start_scan(opts: ScanOptions, backend: Backend | None = None) -> ScanHandle: ...
class ScanHandle:
    def progress(self) -> ScanProgress: ...
    def drain_issues(self, max: int = 1000) -> list[ScanIssue]: ...
    def drain_notices(self) -> list[Notice]: ...
    def pause(self) -> None: ...; def resume(self) -> None: ...; def cancel(self) -> None: ...
    def wait(self, timeout_ms: int) -> bool: ...          # releases GIL
    def partial_tree(self) -> Tree | None: ...
    def take_result(self) -> ScanResult: ...
class Tree:
    def __len__(self) -> int: ...
    def node(self, id: int) -> NodeInfo: ...              # dataclass-like struct incl. counts, flags, times
    def name(self, id: int) -> str: ...; def path(self, id: int) -> str: ...
    def children(self, id: int) -> range: ...; def parent(self, id: int) -> int | None: ...
    def roots(self) -> list[int]: ...; def find_path(self, path: str) -> int | None: ...
    def arrays(self) -> TreeArrays: ...                   # read-only NumPy views (parent, size, alloc, flags, mtime, btime, atime, files, dirs); zero-copy per segment, concatenated lazily
    def meta(self) -> ScanMeta: ...; def memory_usage(self) -> MemoryReport: ...
class TreeView: ...            # mirrors §2.5; rows() returns list[Row]
def top_n(tree, scope, kind, n, by) -> list[int]: ...
def ext_breakdown(tree, scope) -> list[ExtStat]: ...
def age_histogram(tree, scope, field, buckets, now) -> list[AgeStat]: ...
def find(tree, scope, spec: FilterSpec, limit: int | None, cancel: CancelToken) -> FindResult: ...
def find_empty(tree, scope, opts) -> EmptyResult: ...
def find_duplicates(tree, scope, opts, cancel: CancelToken) -> DupJob: ...   # job object with progress()/wait()/result()
def save_snapshot(tree, path: str) -> None: ...; def load_snapshot(path: str) -> Tree: ...; def read_snapshot_header(path: str) -> SnapshotHeader: ...
def diff(old: Tree, new: Tree, opts: DiffOpts) -> DiffTree: ...
def treemap_layout(tree, root, w: float, h: float, opts) -> TreemapLayout: ...   # .rects -> NumPy structured array; .hit_test(x, y) -> int | None
def treemap_render(layout: TreemapLayout, palette: Palette, cushion: bool) -> bytes: ...  # RGBA8888 buffer w*h*4
def write_csv(tree, scopes, path: str, opts) -> None: ...; def write_json(tree, scopes, path: str, opts) -> None: ...
def format_size(n: int, mode: UnitMode, style: UnitStyle) -> str: ...; def parse_size(s: str, style: UnitStyle) -> int: ...
class platform: volumes(); is_elevated(); relaunch_elevated(args); show_properties(path); remove_tree_nofollow(path, opts); owner_of(path)
class testing: TreeBuilder; make_mock_backend(spec); counting_alloc_stats()   # for tests; always compiled, tiny
```

`dafree.api` re-exports these with Python-native types (enums as `enum.Enum`, dataclasses for results, `pathlib.Path` accepted everywhere) and defines the exception hierarchy:

```python
class DafreeError(Exception): ...
class ScanError(DafreeError): ...        # NoTargets, TargetNotFound, OverlappingTargets, MftUnavailable, Backend
class SnapshotError(DafreeError): ...    # NotASnapshot, UnsupportedVersion, Corrupt
class ActionBlocked(DafreeError): ...
class QueryError(DafreeError): ...       # re-exported from dafree.query
```

### 2.10 GUI architecture (PySide6 Widgets, `src/dafree/gui/`)

```
MainWindow (QMainWindow)
 ├─ Toolbar: New scan ▾ | Pause | Cancel | Refresh | Units ▾ | query box (QueryEdit) | Settings
 ├─ Sidebar (QDockWidget): volumes (free-space bars), recent scans, snapshots
 ├─ Central QTabWidget: Tree | Treemap | Charts | Top | Types | Age | Find | Duplicates | Empty | Compare | Issues
 │    Tree tab = QSplitter(TreeTableView, detail panel with mini treemap/chart of selection)
 └─ QStatusBar: mode (Walk/MFT) · files · dirs · total · elapsed · issues (clickable) · elevated badge
```

- **TreeTableModel(QAbstractTableModel)** wraps a C++ `TreeView`. `rowCount()` = `view.row_count()`. Rows are fetched in pages of 200 via one `view.rows()` call and kept in an LRU of 50 pages. `data()` handles only `DisplayRole`, `ToolTipRole`, `AccessibleTextRole`, `UserRole` (row tuple); everything else returns `None` immediately (measured 3× speed-up).
- **TreeTableView(QTableView)**: vertical header hidden, fixed row height (24 px, 28 px "comfortable"), `setUniformRowHeights`-equivalent via fixed section size, custom delegates: `NameDelegate` paints indentation, expander chevron (mirrored in RTL), type icon and elided name; `PercentDelegate` paints bar + number; `SizeDelegate` formats with the active unit mode (format cache per row page). Expand/collapse call `beginInsertRows/endInsertRows` with counts returned from C++.
- **TreemapWidget(QWidget)**: requests `treemap_layout` + `treemap_render` in a worker (debounced 150 ms on resize), shows the RGBA buffer as `QImage` (buffer reference kept alive), hit-tests with `layout.hit_test`, hover tooltip, click selects, double-click zooms, breadcrumb bar zooms out.
- **PieChart / BarChart(QWidget)**: QPainter, top 15 + "Other", keyboard-focusable slices, Okabe-Ito based colour-blind-safe palette.
- **Polling**: `ScanController(QObject)` owns the `ScanHandle`, polls every 250 ms, emits `progressChanged`, `issuesAdded`, `noticeReceived`, `finished` signals.
- **Theme**: Fusion style with light/dark `QPalette` + small QSS for bars/treemap colours; `System` follows `QGuiApplication.styleHints().colorScheme()` live.
- **RTL**: `QGuiApplication.setLayoutDirection(Qt.RightToLeft)` for RTL locales; delegates use `QStyle.visualRect`/`option.direction`.
- **Accessibility**: every action has text + accessible name; custom widgets register `QAccessibleInterface` subclasses (role, name, value, child rects) — treemap exposes its top 50 rects as children; charts expose slices.

### 2.11 Settings model (`src/dafree/settings.py`)

```python
@dataclass
class Settings:
    version: int = 1                         # migrations in settings.migrate()
    theme: Literal["system", "light", "dark"] = "system"
    locale: str | None = None                # None = OS locale
    units: UnitMode = UnitMode.AUTO
    unit_style: UnitStyle = field(default_factory=UnitStyle)
    columns: list[ColumnSetting] = ...       # id, visible, width, order
    default_scan: ScanOptionsModel = ...     # pure-Python mirror of ScanOptions
    dupes: DupOptionsModel = ...
    delete_to_trash_default: bool = True
    recent_targets: list[str] = field(default_factory=list)   # max 10
    window: WindowState | None = None
    shortcuts: dict[str, str] = field(default_factory=dict)   # action id → QKeySequence string override
    treemap: TreemapSettings = ...
    show_ntfs_metafiles: bool = True
    row_density: Literal["compact", "comfortable"] = "compact"  # appended; 24px / 32px
```

Stored as JSON. Location: portable mode ⇒ `<exe_dir>/data/settings.json`; else `platformdirs.user_config_dir("disk-analyzer-free", appauthor=False)/settings.json`. Writes are atomic (temp file + `os.replace`). Corrupt file ⇒ renamed `settings.json.bad-<unix>` and defaults loaded. The same file serves CLI and GUI.

### 2.12 Duplicate finder (C++, `core/src/analysis/dupes/`)

```cpp
enum class HashAlgo { Blake3, Xxh3_128, Sha256 };              // default Blake3
struct DupOptions { std::uint64_t min_size = 1 << 20; std::optional<std::uint64_t> max_size; HashAlgo algo = HashAlgo::Blake3;
                    std::uint32_t partial_bytes = 16 * 1024; bool include_hidden = false, same_volume_only = false,
                    verify_bytes = false; unsigned io_threads = 0; std::optional<FilterSpec> filter; };
struct DupGroup { std::uint64_t size; std::array<std::uint8_t, 32> hash; std::vector<NodeId> files; };
struct DupReport { std::vector<DupGroup> groups; std::vector<std::vector<NodeId>> hardlink_groups;
                   std::uint64_t wasted_bytes, files_hashed, bytes_read; std::vector<std::pair<NodeId, IssueKind>> skipped; bool cancelled; };
```

Pipeline:

```text
candidates = files in subtree(scope) with size in [min,max], no {Symlink, Reparse, CloudPlaceholder, AccessDenied, Excluded}, filter matches
Stage 0: group by (dev, inode) → classes of ≥2 go to hardlink_groups (same data, no waste); keep one representative
Stage 1: group representatives by size; drop singletons
Stage 2: re-stat each file (size/mtime changed since scan ⇒ skip, IssueKind::Changed)
         size ≤ 2×partial ⇒ hash whole file (reused as full hash)
         else h = H(head partial ++ tail partial ++ size_le64); regroup by (size, h); drop singletons
Stage 3: full hash streaming, 1 MiB buffers; on HDD read in (dev, inode) order; regroup; drop singletons
Stage 4 (optional; forced before deleting duplicates): byte-compare each member to the first; split on mismatch
wasted = Σ size × (len(group) − 1)
```

Files opened read-only with full sharing (`FILE_SHARE_READ|WRITE|DELETE`), `O_NOATIME` when permitted (retry without on `EPERM`). Cancellation checked between files and every 8 MiB. Python helper `dafree.api.auto_select(group, rule)` with `KeepRule ∈ {OLDEST, NEWEST, SHORTEST_PATH, LONGEST_PATH, IN_FOLDER(p), NOT_IN_FOLDER(p)}` **never returns every member** (raises `ValueError` instead).

### 2.13 Snapshots and comparison (C++, `core/src/io/snapshot.cpp`, `core/src/analysis/diff.cpp`)

File format `.dafsnap` v1 (documented in `docs/reference/snapshot-format.md`):

```
offset 0  magic   "DAFSNAP\0" (8 bytes)
offset 8  u32 LE  format_version = 1
offset 12 u32 LE  flags (bit0 = zstd, always 1 in v1)
offset 16 u32 LE  header_len
offset 20 header  JSON (UTF-8): { app_version, created_at, host, os, root_paths, node_count, name_encoding: "posix-bytes"|"wtf8", meta }
then      zstd stream (level 3, long-distance matching) of length-prefixed (u64 LE) sections:
          1 nodes  : Node records, 56 B each, little-endian field-by-field (no memcpy of structs → endian-safe)
          2 counts : Counts records
          3 names  : concatenated name bytes
          4 exts   : u32 count + length-prefixed strings
          5 owners : u32 count + length-prefixed strings
end       u32 LE  CRC32C of all preceding bytes
```

Readers reject unknown major versions, ignore unknown header keys. Loading a snapshot from another OS family converts names with lossy fallback and sets `meta.foreign_names`. Targets: 1M nodes ≤ 25 MB, save ≤ 1.5 s, load ≤ 1.5 s.

Diff (match by path; merge-join on name-sorted children):

```text
pair roots by identical root path (unmatched ⇒ Added/Removed)
stack = [(old_root, new_root)]
while stack: (o, n) = pop
    emit DiffNode{name, old/new size, alloc, files, status ∈ {Added, Removed, Grown, Shrunk, Unchanged}}
    if both dirs and depth < max_depth and !(prune_unchanged and unchanged):
        a, b = children sorted by name (case-insensitive if new tree's meta.os is Windows/macOS)
        merge-join: equal ⇒ push (ca, cb); only old ⇒ (ca, ∅); only new ⇒ (∅, cb)
DiffTree stores nodes in its own arena (contiguous children, int64 deltas); exposed via DiffView (same paging API as TreeView)
```

Invariant (property-tested): Σ delta(children) == delta(dir) whenever no hard-link/excluded differences exist.

### 2.14 Treemap (C++, `core/src/viz/`)

Squarified layout (Bruls, Huizing & van Wijk 2000) + cushion shading (van Wijk & van de Wetering 1999) rendered in C++ into an RGBA buffer.

```text
layout(tree, root, rect, opts{max_depth 12, min_px 3, max_rects 50_000, padding 1, header_px 0|14}):
    out = []; queue = [(root, rect, 0)]                      # BFS so the budget favours large items
    while queue and len(out) < max_rects:
        (id, r, d) = pop_front; out.push({r, id, d, class(id)})
        if !dir or d == max_depth: continue
        inner = shrink(r, padding, header_px if d > 0)
        kids = children with size > 0 and !HardlinkDup, sorted by size desc
        if area(inner) < min_px²: continue
        rows = squarify(kids, inner)                         # add to row while worst aspect ratio improves
        items smaller than min_px² merged into one "N small items" rect (flag OTHER)
        queue.extend(rects with d+1)
render(layout, palette, cushion): per rect accumulate cushion coefficients down the hierarchy;
    shade each pixel I = ambient + max(0, n·L) with light L=(1,2,10)/|L|; flat mode fills colour only.
class(id): dirs by depth; files by extension category (Image, Video, Audio, Archive, Document, Code, Executable, DiskImage, System, Other)
hit_test(x, y): uniform grid index (32 px cells) built with the layout → smallest containing rect
```

Rects exported as NumPy structured array `[x f4, y f4, w f4, h f4, node u4, depth u1, cls u1, flags u1, pad u1]` (24 B). Properties tested: nesting, no sibling overlap (ε = 0.01 px), area ∝ size within 1%, ≤ max_rects.

### 2.15 Delete / move safety model (Python orchestration `dafree.actions`, C++ low-level removal)

```python
class DeleteMode(Enum): TRASH = "trash"; PERMANENT = "permanent"
class BlockReason(Enum): PROTECTED_PATH, VOLUME_ROOT, OUTSIDE_SCAN_ROOTS, ANCESTOR_SELECTED, CHANGED_SINCE_SCAN,
                         MISSING, TRASH_UNAVAILABLE, IS_MOUNT_POINT, INSIDE_MOUNT_POINT, IS_SNAPSHOT
@dataclass(frozen=True) class PlanItem: node: int; path: str; kind: EntryKind; size: int; dev: int; ino: tuple[int, int]; mtime: int
@dataclass(frozen=True) class DeletePlan: id: int; mode: DeleteMode; items: tuple[PlanItem, ...]; blocked: tuple[tuple[str, BlockReason], ...]
                                         total_size: int; total_files: int; confirm_token: str; created_at: float
def plan_delete(tree: TreeHandle, nodes: Sequence[int], mode: DeleteMode, protect: ProtectedPaths) -> DeletePlan
def execute_delete(plan: DeletePlan, confirm_token: str, *, dry_run: bool, progress: Callable[[ActionProgress], None] | None = None) -> ActionReport
def plan_move(tree, nodes, dest: Path, protect) -> MovePlan
def execute_move(plan: MovePlan, confirm_token: str, *, dry_run: bool, overwrite: bool = False, verify: bool = True, progress=None) -> ActionReport
```

Rules (each has a dedicated test):

1. Nothing executes without a plan and its exact `confirm_token` (`secrets.token_hex(8)`); tokens expire after 10 minutes and are single-use. Snapshot-backed trees cannot produce plans (`IS_SNAPSHOT`).
2. If a folder and something inside it are both selected, only the folder stays (`ANCESTOR_SELECTED`).
3. Immediately before acting, open the retained scan anchor and the selected entry using native no-follow operations. A missing entry reports `MISSING`. A changed anchor, entry identity, type, or regular-file size or modification time reports `CHANGED_SINCE_SCAN`.
4. Links are removed as links, never traversed. Permanent recursive deletion uses C++ `platform::remove_tree_nofollow`: POSIX iterative post-order with `openat(O_NOFOLLOW|O_DIRECTORY)` / `unlinkat` / `unlinkat(AT_REMOVEDIR)`; Windows handle-based with `FILE_FLAG_OPEN_REPARSE_POINT|FILE_FLAG_BACKUP_SEMANTICS` and `FileDispositionInfoEx` (POSIX semantics + ignore read-only); never crosses mount points (that subtree reported `INSIDE_MOUNT_POINT`). `shutil.rmtree` is **forbidden** in the codebase (ruff banned-api rule).
5. Protected paths (never deletable): volume roots (`C:\`, `/`), the user's home directory itself, `%WINDIR%`, `%ProgramFiles%`, `%ProgramFiles(x86)%`, `%ProgramData%`, `/System`, `/usr`, `/bin`, `/sbin`, `/etc`, `/lib*`, `/boot`, `/Library`, `/Applications` (the folder itself), the app's own install/portable directory, and anything outside the scan roots.
6. Trash is the default. The native backend moves the entry into a same-volume Trash or Recycle Bin and preserves recovery metadata where the format supports it. An unavailable trash reports `TRASH_UNAVAILABLE`. Permanent removal requires its own explicit plan and confirmation.
7. `dry_run=True` consumes the plan confirmation, runs no-follow identity and traversal checks, and reports the projected outcome without modifying the filesystem or live tree.
8. After execution, the live tree excludes the entries confirmed removed and re-aggregates their ancestors. A partially removed folder remains visible with its surviving entries. View updates are integrated in T8.5.
9. Moves use native no-follow operations on the confirmed source and destination. Use a relative rename on the same volume. For a cross-volume move, copy in 1 MiB blocks, preserve modification time and the read-only bit, validate file sizes, and verify BLAKE3 hashes by default. Publish the complete copy before deleting the verified source. Conflicts preserve both entries unless execution explicitly requests overwrite.

### 2.16 Export formats

| Format | Implementation                                                                                                | Details                                                                                                                                                                                                                                                                                    |
| ------ | ------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| CSV    | C++ streaming writer                                                                                          | Columns `path,name,type,size,alloc,pct_parent,files,dirs,mtime_iso,btime_iso,atime_iso,owner,ext,flags`; RFC 4180; UTF-8; `excel=True` adds BOM and uses `;` when the locale decimal separator is `,`.                                                                                     |
| JSON   | C++ streaming writer + `schemas/report.v1.json`                                                               | `{ "schema": ".../report.v1.json", "version": 1, "meta": {...}, "roots": [node…] }`, node = `{name, name_raw_hex?, type, size, alloc, files, dirs, mtime, btime, atime, owner?, ext?, flags[], children?}`; `ndjson` flat mode with `path`. Times ISO-8601 UTC or `null`. Constant memory. |
| HTML   | Python (`dafree.report.html`)                                                                                 | Single self-contained file: summary, top folders with bars, top files, extension chart, age chart (inline SVG generated in Python), static treemap as inline SVG (≤ 2,000 rects from `treemap_layout`). All names escaped with `html.escape(quote=True)`. RTL-aware. Print CSS.            |
| PDF    | Python (`dafree.report.pdf`) using `QPdfWriter` + `QTextDocument`/`QPainter` with `QT_QPA_PLATFORM=offscreen` | Same sections as HTML (bar charts instead of treemap). Qt's HarfBuzz shaping handles Arabic/CJK correctly. Requires the `gui` extra (always present in installers); the CLI prints a clear error otherwise.                                                                                |

### 2.17 Scheduling and alerts (Python, `dafree.schedule`)

```python
@dataclass
class ScheduleSpec:
    name: str                      # [a-z0-9-]{1,40}
    cron: str                      # 5-field
    targets: list[str]
    scan: ScanOptionsModel
    reports: list[ReportSpec]      # format + output path template with {name} and {date}
    snapshot_dir: str | None
    keep_snapshots: int = 10
    alerts: list[AlertRule] = field(default_factory=list)
    notify: Literal["none", "desktop", "webhook", "both"] = "none"
    webhook_url: str | None = None
    elevated: bool = False
class AlertRule: TotalAbove(bytes) | FreeBelow(bytes) | FreePctBelow(pct) | GrowthAbove(bytes) | GrowthPctAbove(pct) | PathAbove(path, bytes)
class OsScheduler(Protocol):
    def install(self, spec: ScheduleSpec, exe: Sequence[str]) -> None: ...
    def remove(self, name: str) -> None: ...
    def list(self) -> list[InstalledTask]: ...
# backends: WindowsTaskScheduler (schtasks.exe /Create /XML), Launchd (~/Library/LaunchAgents/io.github.OWNER.diskanalyzerfree.<name>.plist),
#           SystemdUser (~/.config/systemd/user/dafree-<name>.{service,timer}), Crontab (fallback)
def run_scheduled(name: str) -> RunOutcome     # invoked by the OS task as `dafree schedule run <name>`
```

Specs live in `<config>/schedules/<name>.toml` (`tomllib` read, `tomli-w` write — MIT). External commands go through an injectable `CommandRunner`. Cron subset: `*`, lists, ranges, steps, names (`MON`, `JAN`), dow 0–7; translation to Task Scheduler XML triggers / launchd `StartCalendarInterval` / systemd `OnCalendar` (≤ 100 lines, else error asking for a simpler expression). Desktop notifications: Windows/macOS via `QSystemTrayIcon.showMessage` when the GUI extra is present, Linux via `notify-send` if available, else log only. Webhook: `urllib.request` POST JSON `{name, host, alerts, report_paths}` with 10 s timeout and one retry.

### 2.18 Internationalization

- Python code marks strings with `_()` / `ngettext()` from `dafree.i18n`; catalogues `src/dafree/i18n/locales/<lang>/LC_MESSAGES/dafree.po`, compiled to `.mo` at build time (`pybabel compile` hooked into the scikit-build-core build via a CMake custom command calling Python, and into PyInstaller specs).
- C++ never produces user-facing prose; it returns codes/enums which Python translates (e.g., `IssueKind`, `BlockReason`).
- Machine output (JSON keys, CSV headers, exit codes) is never translated.
- `tools/i18n_check.py` (CI): extracts with `pybabel extract`, fails if `dafree.pot` is stale, if any locale has unknown msgids, or if a format placeholder differs between msgid and msgstr; missing translations are warnings (fallback to English).
- GUI loads Qt's own `qtbase_<lang>.qm` from PySide6 for standard dialogs. RTL via layout direction (§2.10).

---

## 3. Repository structure

```
disk-analyzer-free/
├── pyproject.toml                     # PEP 621 metadata; build backend scikit-build-core; extras [gui] [dev] [docs];
│                                      #   entry points dafree=dafree.cli.main:cli, gui-script "disk-analyzer-free"=dafree.gui.app:main;
│                                      #   [tool.scikit-build] (wheel.py-api="cp312", cmake.build-type, build-dir="build/{wheel_tag}");
│                                      #   [tool.ruff] [tool.mypy] [tool.pytest.ini_options] [tool.coverage] [tool.cibuildwheel]
├── CMakeLists.txt                     # top-level: project(dafree CXX), options, add_subdirectory(core bindings)
├── CMakePresets.json                  # presets: dev, dev-asan (ASan+UBSan), dev-tsan, release, coverage, fuzz, bench
├── cmake/
│   ├── Dependencies.cmake             # FetchContent: nanobind, zstd, xxHash, BLAKE3, PCRE2, doctest, benchmark — pinned URL + SHA256
│   ├── CompilerWarnings.cmake         # warning flags per compiler, -Werror / /WX
│   ├── Sanitizers.cmake               # DAFREE_SANITIZE=address,undefined | thread (comma-separated; see §7.3 notes)
│   └── Coverage.cmake                 # --coverage flags for gcovr
├── .clang-format                      # LLVM-based, 100 cols
├── .clang-tidy                        # bugprone-*, cert-*, cppcoreguidelines-* (selected), performance-*, modernize-*, readability-identifier-naming
├── requirements/{dev,docs,freeze}.txt # pinned with hashes, generated by `uv pip compile --generate-hashes` from pyproject extras; CI installs with `pip --require-hashes`
├── .editorconfig / .gitattributes / .gitignore
├── typos.toml                         # spell-check allowlist (MFT, NTFS, dafree, nanobind…)
├── LICENSE                            # MIT, "Copyright (c) 2026 Disk Analyzer Free contributors"
├── README.md / CONTRIBUTING.md / CODE_OF_CONDUCT.md / SECURITY.md / CHANGELOG.md
├── DECISIONS.md                       # agent's decision log (ADR-lite), newest first
├── THIRD_PARTY_LICENSES.md            # generated: Python deps (pip-licenses) + C++ deps (tools/cpp_licenses.py) + Qt LGPL notice
├── cliff.toml                         # git-cliff config (Conventional Commits → CHANGELOG)
├── codecov.yml                        # coverage components & thresholds (§6.7)
├── assets/
│   ├── icon/icon.svg                  # original app icon (source of truth) + generated .ico/.icns/.png
│   └── fonts/                         # none bundled: Qt uses system fonts; HTML report uses system font stack
├── schemas/report.v1.json             # JSON Schema (draft 2020-12) for JSON export
├── core/                              # C++20 library (no Python dependency)
│   ├── CMakeLists.txt                 # dafree_core static lib; tests, bench, fuzz subdirs behind options
│   ├── include/dafree/
│   │   ├── model.hpp                  # Node, Counts, SegVector, NameArena, interners, Tree, TreeBuilder
│   │   ├── scan.hpp                   # ScanOptions, ScanHandle, start_scan, progress/issues/notices
│   │   ├── scan_types.hpp             # shared options, metadata, progress, issues, and volume records
│   │   ├── backend.hpp                # FsBackend, RawEntry, DirListing, mock backend
│   │   ├── view.hpp                   # TreeView, Row, SortKey, FilterSpec
│   │   ├── analysis.hpp               # top-N, ext/age stats, empty finder
│   │   ├── dupes.hpp                  # duplicate finder
│   │   ├── diff.hpp                   # DiffTree, DiffView
│   │   ├── snapshot.hpp               # save/load/read_header
│   │   ├── export.hpp                 # CSV/JSON writers
│   │   ├── treemap.hpp                # layout, render, hit test
│   │   ├── units.hpp                  # format_size/parse_size
│   │   ├── platform.hpp               # §2.7
│   │   ├── mft.hpp                    # pure NTFS parser API
│   │   └── error.hpp                  # exception types, Expected<T,E>
│   ├── src/
│   │   ├── model/{segvector.cpp,names.cpp,intern.cpp,tree.cpp,builder.cpp,aggregate.cpp,replace.cpp}
│   │   ├── scan/{engine.cpp,work_queue.hpp,exclude.cpp,glob.cpp,local_backend.cpp,mock_backend.cpp,mft_driver.cpp,owner_resolve.cpp}
│   │   ├── view/{tree_view.cpp,sort.cpp,filter.cpp,natural_compare.cpp}
│   │   ├── analysis/{top.cpp,ext_stats.cpp,ext_categories.cpp,age.cpp,empty.cpp,diff.cpp,dupes/{pipeline.cpp,hashers.cpp,sha256.cpp,reader.cpp}}
│   │   ├── io/{snapshot.cpp,csv.cpp,json.cpp,crc32c.cpp}
│   │   ├── viz/{squarify.cpp,cushion.cpp,hit_test.cpp}
│   │   ├── mft/{record.cpp,fixup.cpp,attr.cpp,runlist.cpp,index.cpp,build_tree.cpp}
│   │   ├── platform/common/{volume.cpp}
│   │   ├── platform/posix/{read_dir.cpp,stat.cpp,owner.cpp,remove_tree.cpp,elevation.cpp}
│   │   ├── platform/linux/{statx.cpp,volume_linux.cpp}
│   │   ├── platform/macos/{getattrlistbulk.cpp,volume_macos.cpp}
│   │   └── platform/windows/{read_dir_win.cpp,longpath.cpp,fileid.cpp,sid_owner.cpp,volume_win.cpp,mft_reader.cpp,elevation_win.cpp,remove_tree_win.cpp,properties_win.cpp}
│   ├── tests/                         # doctest unit tests, one file per component + golden/mft/*.bin + *.json expectations
│   ├── bench/                         # Google Benchmark: aggregate, view, treemap, mft_parse, snapshot
│   └── fuzz/                          # libFuzzer targets: mft_record, runlist, snapshot_reader, glob_match
├── bindings/
│   ├── CMakeLists.txt                 # nanobind_add_module(_core STABLE_ABI NB_STATIC ...) ; install into dafree/
│   └── src/{module.cpp,strings.cpp,scan_bind.cpp,tree_bind.cpp,view_bind.cpp,analysis_bind.cpp,dupes_bind.cpp,io_bind.cpp,treemap_bind.cpp,platform_bind.cpp,testing_bind.cpp}
├── src/dafree/                        # Python package
│   ├── __init__.py                    # version, re-exports of dafree.api
│   ├── __main__.py                    # python -m dafree → CLI
│   ├── _core.pyi                      # generated stubs (committed; CI checks freshness)
│   ├── py.typed
│   ├── api/{__init__.py,types.py,errors.py,scan.py,tree.py,analysis.py,dupes.py,io.py}
│   ├── query/{__init__.py,lexer.py,parser.py,compile.py}
│   ├── actions/{__init__.py,plan.py,protect.py,delete.py,move.py,shell.py}   # shell.py: reveal/open/copy path helpers
│   ├── report/{__init__.py,html.py,pdf.py,svg.py,templates/report.html}
│   ├── schedule/{__init__.py,spec.py,cron.py,alerts.py,notify.py,runner.py,backends/{windows.py,launchd.py,systemd.py,crontab.py}}
│   ├── cli/{__init__.py,main.py,exit_codes.py,output.py,progress.py,commands/{scan.py,top.py,types.py,age.py,find.py,empty.py,dupes.py,snapshot.py,diff.py,export.py,delete.py,mv.py,schedule.py,config.py,gui.py}}
│   ├── gui/
│   │   ├── app.py                     # QApplication setup, theme, i18n, portable paths, single-instance guard
│   │   ├── main_window.py
│   │   ├── controllers/{scan_controller.py,task_runner.py}
│   │   ├── models/{tree_model.py,diff_model.py,list_models.py}
│   │   ├── delegates/{name_delegate.py,percent_delegate.py,size_delegate.py}
│   │   ├── widgets/{tree_table.py,treemap.py,pie_chart.py,bar_chart.py,query_edit.py,progress_panel.py,volume_list.py,breadcrumb.py}
│   │   ├── views/{tree_tab.py,treemap_tab.py,charts_tab.py,top_tab.py,types_tab.py,age_tab.py,find_tab.py,dupes_tab.py,empty_tab.py,compare_tab.py,issues_tab.py}
│   │   ├── dialogs/{scan_dialog.py,delete_dialog.py,move_dialog.py,properties_dialog.py,settings_dialog.py,export_dialog.py,schedules_dialog.py,about_dialog.py}
│   │   ├── accessibility.py           # QAccessibleInterface implementations for custom widgets
│   │   ├── shortcuts.py
│   │   ├── theme/{palette.py,style.qss}
│   │   └── resources/                 # icons (SVG), generated .qrc not used — files loaded from package data
│   ├── i18n/{__init__.py,locales/{en_US,ar,de}/LC_MESSAGES/dafree.po}
│   ├── settings.py
│   └── paths.py                       # portable detection, config/data/log dirs
├── tests/
│   ├── conftest.py                    # fixtures, env flags, Qt offscreen setup
│   ├── testkit/{__init__.py,spec.py,builder.py,oracle.py,presets.py,platform_caps.py}
│   ├── unit/                          # pure Python: query, settings, cron, plans, paths, report escaping
│   ├── integration/                   # real FS scans through bindings vs oracle; actions on real files
│   ├── property/                      # Hypothesis suites
│   ├── cli/                           # click CliRunner + subprocess tests, syrupy snapshots
│   ├── gui/                           # pytest-qt tests (offscreen)
│   ├── e2e/                           # frozen-app smoke tests (`--self-test`)
│   └── perf/                          # perf assertions (nightly), memory budgets
├── tools/
│   ├── gen_fixtures.py                # deterministic large fixture trees (ci_500k, 1m, 10m, dupes_mix)
│   ├── bench_compare.py               # base vs head: Google Benchmark JSON + CLI wall time/RSS
│   ├── golden_mft.py                  # synthesizes NTFS records from the spec into core/tests/golden/mft
│   ├── i18n_check.py / bump.py / cpp_licenses.py / check_lgpl_exception.py / junit_summary.py / make_icons.py / gen_stubs.py
│   ├── run_restricted.py              # Windows: run a command under a restricted (non-elevated) token for MFT fallback tests
│   ├── screenshots.py                 # offscreen screenshots of every tab for docs
│   └── dist/{build_frozen.py,package.py,selftest_bundle.py,smoke_artifacts.py,check_size.py,make_msi.py,make_inno.py,make_appimage.py,make_nfpm.py,make_dmg.py,make_portable.py}
├── packaging/
│   ├── pyinstaller/dafree.spec        # one COLLECT with two EXEs: GUI (windowed) + dafree CLI (console)
│   ├── windows/{wix/Product.wxs,inno/setup.iss,portable.txt,version_info.txt}
│   ├── linux/{nfpm.yaml,disk-analyzer-free.desktop,io.github.OWNER.diskanalyzerfree.metainfo.xml,AppRun}
│   └── macos/{entitlements.plist,Info.plist.in}
├── docs/
│   ├── mkdocs.yml                     # MkDocs Material + mkdocs-click for CLI reference
│   ├── PLAN.md                        # this plan; checkboxes updated as work lands
│   └── {index.md,install.md,guide/…,cli.md,reference/{query-language.md,json-export.md,snapshot-format.md,exit-codes.md,settings.md},architecture/…,faq.md}
└── .github/
    ├── workflows/{ci.yml,release.yml,nightly.yml,codeql.yml,docs.yml}
    ├── dependabot.yml                 # pip, github-actions (weekly); C++ deps bumped manually via Dependencies.cmake
    ├── CODEOWNERS / pull_request_template.md
    └── ISSUE_TEMPLATE/{bug_report.yml,feature_request.yml,config.yml}
```

---

## 4. Phased roadmap

| Milestone | Theme                                                                                   | Depends on         |
| --------- | --------------------------------------------------------------------------------------- | ------------------ |
| **M0**    | Skeleton: CMake + nanobind + Python package + PySide6 hello window + CI green on 3 OSes | —                  |
| **M1**    | C++ core model + walk scanner + aggregation + exclusions; Python testkit                | M0                 |
| **M2**    | Python API facade + CLI v1 (scan/top/types/age/export CSV+JSON, exit codes)             | M1                 |
| **M3**    | Windows fast mode (MFT) and Windows walk specifics                                      | M1                 |
| **M4**    | GUI shell + virtualized tree table + scan control + settings/theme/i18n/shortcuts       | M2                 |
| **M5**    | Visualizations: treemap, charts, Top-N, extensions, age                                 | M4                 |
| **M6**    | Search & analysis: query/find, empty folders, zero-byte files, duplicates               | M2 (CLI), M4 (GUI) |
| **M7**    | Snapshots + comparison                                                                  | M2, M4             |
| **M8**    | Actions & safety: reveal, copy path, properties, delete/trash/move, dry-run             | M4                 |
| **M9**    | Reporting & automation (HTML, PDF, scheduler, alerts) + network shares                  | M2, M7             |
| **M10**   | Packaging, portable mode, accessibility & performance pass, docs → **v1.0.0**           | all above          |
| **M11**   | (post-1.0) SSH/SFTP remote scanning (C++ backend on libssh2)                            | M10                |

### M0 — Skeleton and CI

- **Goals:** a `pip install .` that builds the C++ extension on all three OSes, a PySide6 window, all quality gates running.
- **Deliverables:** CMake project with `dafree_core` + `_core` module exposing `version()`, Python package with CLI stub (`dafree --version`) and GUI stub, `ci.yml` (§7.3), dependency/licence policy, project documents, `DECISIONS.md` with A1–A15.
- **Definition of done:** CI green on Windows/Linux/macOS; `cibuildwheel` builds and tests an abi3 wheel per OS; `pytest` passes a smoke test importing `dafree._core`; GUI smoke test opens and closes the main window offscreen.

### M1 — Core scanner (C++)

- **Goals:** correct, fast, low-memory walk scan handling every edge case from the brief.
- **Deliverables:** model, builder, aggregation, walk scanner with pause/cancel/progress, exclusions, hard-link dedup, mount/symlink handling, POSIX owner, mock backend, Python testkit + oracle, C++ benches.
- **Definition of done:** fixture integration tests pass on 3 OSes; Hypothesis suites pass 1,000 examples; memory test ≤ 100 B/node steady and ≤ 140 B/node peak for 1M nodes; ASan/UBSan and TSan jobs clean; C++ line coverage ≥ 85% for `model`/`scan`.

### M2 — Python API and CLI

- **Deliverables:** `dafree.api` facade, `dafree` CLI with table/JSON/NDJSON/CSV output, exit codes, shell completion, CSV/JSON writers, top/types/age.
- **Definition of done:** CliRunner + subprocess tests for every command; JSON output validates against the schema; exit codes tested; mypy `--strict` clean.

### M3 — Windows fast mode

- **Deliverables:** pure MFT parser with golden + fuzz tests, Windows volume reader, FileIdExtd walk backend, long paths, SID owner, junctions/mount points, elevation API.
- **Definition of done:** golden tests pass on all OSes; on the `windows-2025` runner an MFT scan of a fixture subtree matches the walk scan exactly (names, sizes, counts, hard links); non-elevated run emits `FastModeUnavailable` and completes via walk; fuzzers 5 min each nightly with no crashes.

### M4 — GUI tree view

- **Deliverables:** scan dialog (volumes, folders, multiple targets, options, elevation button), progress panel with pause/resume/cancel, virtualized tree table with all columns, sorting on every column, query filter, unit switching, settings persistence, light/dark/system theme, shortcuts, i18n (en_US/ar/de) with RTL.
- **Definition of done:** pytest-qt suite passes offscreen on 3 OSes; scrolling a 10M-row view meets §10 frame targets in the perf test; accessibility checks (§6.1) pass; frozen-app `--self-test` passes on Linux in CI.

### M5 — Visualizations

- **Deliverables:** C++ treemap layout/render, treemap widget with hover/zoom/drill-down, pie/bar charts by folder and type, Top-N, extension view, age view.
- **Definition of done:** treemap property tests; layout+render within §10 targets; GUI tests for each view; CLI `top/types/age` and GUI use the same C++ functions (asserted).

### M6 — Search and analysis

- **Deliverables:** query parser + C++ evaluator, CLI `find/empty/dupes`, GUI Find/Empty/Duplicates with auto-select.
- **Definition of done:** parser round-trip property test; duplicates oracle property test; nightly throughput test meets §10.

### M7 — Snapshots and comparison

- **Deliverables:** `.dafsnap` writer/reader, CLI `snapshot save/info` and `diff`, GUI save/open/compare.
- **Definition of done:** round-trip property test; diff invariants; corrupt-file tests produce clean errors.

### M8 — Actions and safety

- **Deliverables:** reveal, open, copy path, properties, delete plan/execute (trash default, permanent explicit), move, dry-run, protected paths, tree updates, CLI `delete`/`mv`.
- **Definition of done:** every rule in §2.15 has a dedicated test on 3 OSes; symlink/junction escape tests prove targets survive; coverage of `dafree.actions` ≥ 95% and of `remove_tree_*` ≥ 90%.

### M9 — Reporting, automation, network

- **Deliverables:** HTML and PDF reports, export dialog, `dafree schedule add/list/remove/run`, alerts (desktop/webhook), schedules UI, network share handling.
- **Definition of done:** HTML XSS and offline tests; PDF text-extraction test incl. Arabic; scheduler install/list/remove integration test per OS; alert exit-code tests; Samba share scan test on Linux.

### M10 — Release v1.0

- **Deliverables:** wheels (PyPI-ready), frozen installers & portable builds, signing hooks, portable mode, accessibility pass, performance pass, complete docs, CHANGELOG, `v1.0.0` tag.
- **Definition of done:** §12 checklist fully ticked.

### M11 — Remote SFTP (post-1.0)

- **Deliverables:** C++ `SftpBackend` on libssh2 (BSD) with OpenSSL 3 (Apache-2.0) / WinCNG, GUI "Connect to server" dialog (key/agent auth), CLI `dafree scan sftp://user@host/path`.
- **Definition of done:** integration test against an OpenSSH container in CI; host key verification against `known_hosts` mandatory (fingerprint confirmation in GUI).

---

## 5. Task list for the coding agent

Conventions for every task:

- **Files:** C = create, M = modify.
- **Interface** refers to §2 where the signature is already given; only new signatures are spelled out.
- **Acceptance** items are automated checks; a task is done only when they pass locally _and_ in CI. Named tests are the exact test names to create (C++ doctest `TEST_CASE("name")`, Python `def test_name`).
- "3 OSes" = `ubuntu-24.04`, `windows-2025`, `macos-26` ARM64 runners for CI (D-0069).
- Hosted macOS jobs share five queues, so at most five run at the same time. All checks remain required (D-0131).
- Python tests run against the _installed_ package (`pip install .[dev,gui]`), never against an in-tree build.

### M0 — Skeleton and CI

- [x] **T0.1 — Repository and build skeleton**
  - **Files:** C `pyproject.toml`, `CMakeLists.txt`, `CMakePresets.json`, `cmake/{Dependencies,CompilerWarnings,Sanitizers,Coverage}.cmake`, `core/CMakeLists.txt`, `core/include/dafree/error.hpp`, `core/src/version.cpp`, `bindings/CMakeLists.txt`, `bindings/src/module.cpp`, `src/dafree/{__init__.py,__main__.py,py.typed}`, `.clang-format`, `.clang-tidy`, `.editorconfig`, `.gitattributes`, `.gitignore`, `typos.toml`, `LICENSE`.
  - **Interface:** `_core.version() -> str` returns the project version injected by CMake from `pyproject.toml` (`SKBUILD_PROJECT_VERSION`). `dafree.__version__` equals it.
  - **Behavior:** `pyproject.toml`: `requires-python = ">=3.12"`, dependencies `numpy>=2.0`, `click>=8.1`, `rich>=13`, `platformdirs>=4`, `Send2Trash>=1.8`, `tomli-w>=1`; extras `gui = ["PySide6-Essentials>=6.8,<7"]`, `dev = [pytest, pytest-qt, pytest-timeout, hypothesis, syrupy, jsonschema, pypdf, ruff, mypy, coverage[toml], gcovr, babel, pip-licenses, pip-audit, nanobind]` (`pypdf`, BSD, extracts text from generated PDFs in tests). `[tool.scikit-build] wheel.py-api = "cp312"`, `minimum-version = "build-system.requires"`, `build-dir = "build/{wheel_tag}"`, `cmake.version = ">=3.26"`. nanobind module built with `STABLE_ABI NB_STATIC LTO`. Dependencies fetched with `FetchContent_Declare(... URL <tarball> URL_HASH SHA256=<hash>)`; no git submodules.
  - **Depends on:** —
  - **Acceptance:** `pip install .` succeeds on 3 OSes; `test_core_version_matches_package` (pytest); `ctest --preset dev` runs a placeholder doctest; `cmake --build --preset dev` compiles with warnings-as-errors.

- [x] **T0.2 — Python tooling configuration**
  - **Files:** M `pyproject.toml` (`[tool.ruff]` line-length 100, target py312, rules `E,F,W,I,B,UP,S,SIM,RUF,PTH,PL,TID` with `flake8-tidy-imports.banned-api`: `shutil.rmtree` ("use dafree.actions"), `os.system`; `[tool.ruff.lint.per-file-ignores]` tests: `S101`; `[tool.mypy] strict = true, plugins none, files = ["src/dafree"]`; `[tool.pytest.ini_options] addopts = "-ra --strict-markers --import-mode=importlib", timeout = 120, markers = gui, slow, windows_only, needs_mounts, needs_scheduler, needs_smb`; `[tool.coverage]` with `source = ["dafree"]` and `paths` mapping site-packages back to `src/dafree`), C `requirements/{dev,docs,freeze}.txt`.
  - **Depends on:** T0.1
  - **Acceptance:** `ruff check .`, `ruff format --check .`, `mypy` pass; `test_banned_api_rule_configured` (parses pyproject and asserts `shutil.rmtree` banned).

- [x] **T0.3 — Stub generation and import boundary**
  - **Files:** C `tools/gen_stubs.py`, `src/dafree/_core.pyi`, `src/dafree/api/__init__.py`, `tests/unit/test_import_boundary.py`.
  - **Behavior:** `gen_stubs.py` runs `python -m nanobind.stubgen -m dafree._core -o src/dafree/_core.pyi` against the installed package and formats with ruff. Import boundary test walks the AST of every module under `src/dafree` and fails if any module other than `dafree/api/*` imports `dafree._core`.
  - **Depends on:** T0.1
  - **Acceptance:** `test_only_api_imports_core`; CI lint job regenerates stubs and runs `git diff --exit-code src/dafree/_core.pyi`.

- [x] **T0.4 — CLI and GUI stubs**
  - **Files:** C `src/dafree/cli/{__init__.py,main.py,exit_codes.py}`, `src/dafree/gui/{__init__.py,app.py,main_window.py}`, `tests/cli/test_smoke.py`, `tests/gui/test_smoke.py`, `tests/conftest.py`.
  - **Interface:** `dafree.cli.main:cli` (click group with `--version`); `dafree.gui.app:main(argv: list[str] | None = None) -> int`; `create_main_window() -> MainWindow`; `dafree gui` subcommand launches the GUI and errors with exit 2 + install hint if PySide6 is missing.
  - **Behavior:** `conftest.py` sets `QT_QPA_PLATFORM=offscreen` when not set and registers markers; GUI tests are skipped (with reason) only if PySide6 is not importable — in CI `DAFREE_REQUIRE_GUI=1` turns that skip into a failure.
  - **Depends on:** T0.1
  - **Acceptance:** `test_cli_version`, `test_gui_main_window_opens_and_closes` (pytest-qt `qtbot.addWidget`, window title "Disk Analyzer Free").

- [x] **T0.5 — CI workflow, dependency policy, Dependabot**
  - **Files:** C `.github/workflows/ci.yml` exactly as §7.3, `.github/dependabot.yml`, `codecov.yml`, `tools/{cpp_licenses.py,junit_summary.py}`.
  - **Behavior:** `cpp_licenses.py` parses `cmake/Dependencies.cmake` for a structured comment per dependency (`# dafree-dep: name=zstd license=BSD-3-Clause url=...`) and fails if a license is not in the allowlist or a FetchContent entry lacks the comment. Python license allowlist via `pip-licenses --allow-only="MIT;MIT License;BSD License;BSD-2-Clause;BSD-3-Clause;Apache-2.0;Apache Software License;ISC;Python Software Foundation License;PSF-2.0;Mozilla Public License 2.0 (MPL 2.0);MPL-2.0" --ignore-packages PySide6-Essentials shiboken6` run on the **runtime** environment only (`pip install .[gui]` in a clean venv) — PySide6/shiboken6 are the documented LGPL exception, checked separately to be exactly those two packages. `junit_summary.py` turns JUnit XML into a Markdown failure table (missing files ignored, exit 0).
  - **Depends on:** T0.1–T0.4
  - **Completion follow-up:** D-0082 activates the remaining formatting/spelling, ccache/sccache, strict Linux clang-tidy, and PR-title gates, with source-level cleanup and narrowly documented representation/ABI exceptions. The missing-job inventory is now empty.
  - **Acceptance:** CI run on the PR is green on every leg; `test_cpp_licenses_rejects_gpl` (feeds a fake Dependencies.cmake with GPL entry → non-zero exit).

- [x] **T0.6 — Project documents**
  - **Files:** C `docs/PLAN.md` (verbatim copy of this plan), `README.md`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`, `CHANGELOG.md`, `cliff.toml`, `DECISIONS.md` (A1–A15, stack decision, name check, MIT choice, Qt LGPL exception), `.github/pull_request_template.md`, `.github/ISSUE_TEMPLATE/*`, `.github/CODEOWNERS`, `docs/mkdocs.yml`, `docs/index.md`.
  - **Behavior:** content per §8.
  - **Depends on:** T0.1
  - **Acceptance:** `typos` passes; `mkdocs build --strict -f docs/mkdocs.yml` succeeds (CI docs job); link check passes.

- [x] **T0.7 — i18n scaffolding**
  - **Files:** C `src/dafree/i18n/__init__.py`, `src/dafree/i18n/locales/{en_US,ar,de}/LC_MESSAGES/dafree.po`, `tools/i18n_check.py`, CMake custom command compiling `.mo` files into the wheel.
  - **Interface:**
    ```python
    def setup(locale: str | None = None) -> str              # returns the negotiated locale ("en_US" fallback)
    def _(msg: str) -> str
    def ngettext(singular: str, plural: str, n: int) -> str
    def is_rtl(locale: str | None = None) -> bool            # ar, he, fa, ur → True
    def current_locale() -> str
    ```
  - **Depends on:** T0.1
  - **Acceptance:** `test_fallback_to_english`, `test_arabic_is_rtl`, `test_german_plural`; `tools/i18n_check.py` exits 0, and `test_i18n_check_detects_placeholder_mismatch` passes.

### M1 — Core scanner (C++) and testkit (Python)

- [x] **T1.1 — `SegVector<T>`**
  - **Files:** C `core/include/dafree/model.hpp` (partial), `core/src/model/segvector.cpp` (explicit instantiations), `core/tests/test_segvector.cpp`.
  - **Interface:** §2.3 plus `begin()/end()` iterators and `rbegin()/rend()`.
  - **Behavior:** 65,536-element segments allocated with `std::make_unique_for_overwrite<T[]>`; growth beyond `UINT32_MAX - 1` throws `CapacityError`; `shrink_last()` reallocates the last segment to exact size.
  - **Depends on:** T0.1
  - **Acceptance:** doctest `push_get_across_segments`, `append_returns_contiguous_range`, `shrink_last_reduces_heap_bytes`, `matches_std_vector_random_ops` (10k random ops, seeded).

- [x] **T1.2 — `NameArena`, `ExtInterner`, `OwnerTable`**
  - **Files:** C `core/include/dafree/model.hpp`, `core/src/model/{names.cpp,intern.cpp}`, `core/src/model/unicode_fold_table.hpp`, `core/tests/test_names.cpp`, `tools/data/CaseFolding-17.0.0.txt`, `tools/gen_unicode_fold.py`, `LICENSES/Unicode-Data-Files-and-Software-License.txt`.
  - **Behavior:** 1 MiB chunks; names > 65,535 bytes throw `NameTooLong` (scanner records `InvalidName`). Extension = bytes after the last `.` when the name has a non-leading dot, extension ≤ 16 bytes, no spaces; lowercased (ASCII fold + UTF-8 aware simple fold for BMP letters); directories never get an extension.
  - **Depends on:** T1.1
  - **Acceptance:** doctest `roundtrip_arbitrary_bytes` (incl. `\xFF`, embedded UTF-8 Arabic/CJK/emoji, NFC vs NFD kept distinct), `ext_rules_table` (`a.TXT`→`txt`, `.bashrc`→none, `archive.tar.gz`→`gz`, `noext`→none, `x.verylongextension123`→none, `my file.a b`→none), `owner_table_dedups_keys`; CI verifies the generated Unicode fold table is current.

- [x] **T1.3 — `Node`, `Tree`, `TreeBuilder`**
  - **Files:** C `core/src/model/{tree.cpp,builder.cpp}`, M `model.hpp`, `core/tests/test_tree.cpp`.
  - **Interface:** §2.3.
  - **Behavior:** builder creates `kRoot` (`kSynthetic|kDir`) and root nodes via one `add_children` call; root node names are full root paths. `add_children` twice on a dir throws `AlreadyPopulated`. `path_bytes` joins with the platform separator (root path + names). `find_path` normalizes separators and compares case-insensitively on Windows/macOS (simple Unicode case folding).
  - **Depends on:** T1.1, T1.2
  - **Acceptance:** doctest `children_contiguous`, `parent_less_than_child_random_builds` (1,000 seeded random builds), `path_reconstruction`, `find_path_case_rules`, `add_children_twice_throws`.

- [x] **T1.4 — Aggregation and incremental updates**
  - **Files:** C `core/src/model/aggregate.cpp`, `core/tests/test_aggregate.cpp`, `core/bench/bench_aggregate.cpp`.
  - **Interface:** `void aggregate(SegVector<Node>&, SegVector<Counts>&)`; `Tree::mark_deleted(NodeId)` (§2.3).
  - **Behavior:** §2.3.1, saturating adds.
  - **Depends on:** T1.3
  - **Acceptance:** doctest `aggregate_matches_recursive_oracle` (random trees ≤ 5,000 nodes, 500 seeds), `hardlink_dup_counted_once`, `excluded_not_counted`, `mark_deleted_equals_full_reaggregate`; benchmark `BM_Aggregate/10000000` recorded (CI threshold §6.5).
  - **Recorded benchmark:** 77.54 ms median, Windows MinGW Release build, three repetitions on 2026-10-30. The §6.5 absolute limit is 120 ms on nightly runners.

- [x] **T1.5 — Units**
  - **Files:** C `core/include/dafree/units.hpp`, `core/src/units.cpp`, `core/tests/test_units.cpp`, `tests/unit/test_units.py`; M `bindings/src/module.cpp`, `src/dafree/api/__init__.py`, `src/dafree/_core.pyi`, `core/CMakeLists.txt`.
  - **Behavior:** `Auto` with 1 decimal: 0 → `0 B`, 1023 → `1023 B`, 1024 → `1.0 KB`, 1536 → `1.5 KB`; IEC labels `KiB`; SI base 1000 → `1.0 kB`. Decimal separator passed in by the caller (Python supplies it from the locale). `parse_size` accepts `1.5GB`, `500 MiB`, `10k`, case-insensitive; rejects negative/overflow.
  - **Depends on:** T0.1
  - **Acceptance:** doctest `format_table`, `parse_table`, `parse_format_roundtrip_within_rounding` (seeded 10k values); Python `test_units_parity_json` exports the same table for GUI delegates.

- [x] **T1.6 — Python testkit: fixture spec, builder, oracle**
  - **Files:** C `tests/testkit/{__init__.py,spec.py,builder.py,oracle.py,presets.py,platform_caps.py}`, `tests/unit/test_testkit.py`.
  - **Interface:**
    ```python
    @dataclass(frozen=True) class Dir: name: str; children: tuple["Item", ...] = ()
    @dataclass(frozen=True) class File: name: str; size: int = 0; content: Literal["zeros", "random", "sparse"] | bytes = "zeros"; seed: int = 0
    @dataclass(frozen=True) class HardLink: name: str; target: str          # target relative to fixture root
    @dataclass(frozen=True) class Symlink: name: str; target: str; is_dir: bool = False
    @dataclass(frozen=True) class Junction: name: str; target: str          # Windows only; skipped elsewhere (recorded in caps)
    @dataclass(frozen=True) class Unreadable: name: str; children: tuple["Item", ...] = ()
    Item = Dir | File | HardLink | Symlink | Junction | Unreadable
    class Fixture:                                                        # context manager; restores permissions before cleanup
        root: Path; spec: Dir; caps: Caps
        @classmethod
        def create(cls, spec: Dir, base: Path) -> "Fixture": ...
    @dataclass(frozen=True) class Expected: size: int; files: int; dirs: int; hardlink_dups: int
    def oracle(spec: Dir, *, hardlinks: Literal["dedup", "count_all"] = "dedup", follow_symlinks: bool = False) -> dict[str, Expected]
    # presets: small_mixed, unicode_zoo, symlink_loop, hardlinks, deep(levels), wide(files), sparse_big, permission_denied, long_paths, dupes_mix
    ```
  - **Behavior:** sparse files via `os.truncate` (Windows: `fsutil sparse setflag` then truncate). Permission-denied: POSIX `chmod 000`; Windows `icacls <dir> /deny *S-1-1-0:(RX)`. Symlink creation on Windows requires admin or Developer Mode (CI runners are admin); unsupported features set `caps.<feature> = False` and dependent tests call `pytest.skip(reason)`; in CI `DAFREE_REQUIRE_ALL_CAPS=1` makes such skips fail. `unicode_zoo`: NFC and NFD `café` twins (Linux only), Arabic `ملف.txt`, CJK `文件.txt`, emoji dir `📁/😀.bin`, `space name .txt`, leading dash `-rf.txt`, 255-byte name, invalid UTF-8 name (Linux, created via `os.fsencode` bytes path).
  - **Depends on:** T0.4
  - **Acceptance:** `test_fixture_creates_and_cleans_up`, `test_oracle_small_mixed_hand_values` (hand-computed table), run on 3 OSes with `DAFREE_REQUIRE_ALL_CAPS=1`.

- [x] **T1.7 — POSIX enumeration (Linux, macOS)**
  - **Files:** C `core/src/platform/posix/{read_dir.cpp,stat.cpp,owner.cpp}`, `core/src/platform/linux/{statx.cpp,volume_linux.cpp}`, `core/src/platform/macos/{getattrlistbulk.cpp,volume_macos.cpp}`, `core/src/platform/common/volume.cpp`, `core/tests/test_posix_enum.cpp`.
  - **Interface:** §2.7.
  - **Behavior:** §2.4.4. `EACCES` opening a dir → `IoError{AccessDenied}`; per-entry `EACCES` → entry with kind from `d_type`, size 0 and access-denied marker; `ENOENT` during stat → omitted + `NotFound` issue; deep paths via component-wise `openat` when `ENAMETOOLONG`.
  - **Depends on:** T0.1
  - **Acceptance (doctest, using temp dirs created in C++):** `lists_files_with_sizes`, `sparse_alloc_less_than_size`, `symlink_not_followed`, `access_denied_dir_reports_issue` (skipped when euid == 0), `deep_path_beyond_path_max` (Linux), `btime_optional_no_crash`.

- [x] **T1.8 — Windows walk enumeration (minimal for M1)**
  - **Files:** C `core/src/platform/windows/{read_dir_win.cpp,longpath.cpp,fileid.cpp,volume_win.cpp}`, `core/tests/test_windows_enum.cpp`, `core/tests/test_longpath.cpp`.
  - **Behavior:** §2.4.4 Windows row. Reparse tags: `IO_REPARSE_TAG_MOUNT_POINT` → Junction (MountPoint if target is a `\??\Volume{GUID}` path), `IO_REPARSE_TAG_SYMLINK` → Symlink, `IO_REPARSE_TAG_CLOUD*` → File with `cloud=true`, except folders whose listing is local (D-0135). `dev` = volume serial from `GetFileInformationByHandleEx(FileIdInfo)` on the directory handle (cached per volume). `longpath.cpp` is pure string code compiled on every OS.
  - **Depends on:** T0.1
  - **Acceptance:** `verbatim_conversion_table` (all OSes: `C:\x`→`\\?\C:\x`, `\\srv\sh\x`→`\\?\UNC\srv\sh\x`, verbatim unchanged, relative → throws); Windows-only: `lists_files_with_sizes`, `junction_detected_not_followed`, `long_path_over_260`, `hidden_system_attrs`.

- [x] **T1.9 — `FsBackend`, `LocalBackend`, `MockBackend`**
  - **Files:** C `core/include/dafree/backend.hpp`, `core/src/scan/{local_backend.cpp,mock_backend.cpp}`, `core/tests/test_backends.cpp`.
  - **Interface:** §2.4.1. `MockSpec` = in-memory tree description + per-path injected errors (`AccessDenied`, `Io`, vanish-after-listing) + per-call delay; counts `read_dir` calls (for pause tests).
  - **Depends on:** T1.7, T1.8
  - **Acceptance:** doctest `mock_serves_tree`, `mock_injects_errors`, `local_matches_platform_read_dir`.

- [x] **T1.10 — Exclusions and glob matching**
  - **Files:** C `core/src/scan/{exclude.cpp,glob.cpp}`, `core/tests/test_exclude.cpp`, `core/fuzz/fuzz_glob.cpp`.
  - **Interface:** `class CompiledExcludes { public: static CompiledExcludes compile(const ExcludeRules&, std::string_view root); bool excluded(std::string_view rel_path, std::string_view name, const RawEntry&) const; };` glob syntax: `*`, `?`, `[...]`, `**`; case-insensitive on Windows/macOS; invalid glob → `ExcludeError{pattern, message}`.
  - **Depends on:** T1.9
  - **Acceptance:** doctest `exclude_semantics_table` (≥ 20 cases: `node_modules` at depth 3, anchored `build/**`, `*.TMP` per OS, hidden per OS), `bad_glob_throws`; fuzz target builds.

- [x] **T1.11 — `ScanEngine` (builder + workers)**
  - **Files:** C `core/include/dafree/{scan.hpp,scan_types.hpp}`, `core/src/scan/{engine.cpp,work_queue.hpp}`, `core/tests/test_engine.cpp`; M model/backend/platform headers and platform system-identity helpers (see D-0018).
  - **Interface:** §2.4 (`start_scan`, `ScanHandle`).
  - **Behavior:** §2.4.2 including bounded results queue (4 × workers), progress atomics, `current` path updated at most once per progress interval, bounded issue queue (100k; overflow counted), target validation (duplicates removed, nesting rejected).
  - **Depends on:** T1.4, T1.9, T1.10
  - **Acceptance (MockBackend, deterministic):** doctest `scan_mock_matches_expected`, `cancel_marks_partial_and_returns_tree`, `pause_stops_new_reads` (0 new `read_dir` calls during pause after in-flight ones finish), `read_dir_error_marks_access_denied`, `overlapping_targets_rejected`, `multiple_targets_share_root`, `issue_queue_overflow_counted`; TSan job runs this file clean.

- [x] **T1.12 — Hard links, symlinks, mount points**
  - **Files:** M `core/src/scan/engine.cpp`, backend/platform traversal helpers, and native engine/platform tests (see D-0019).
  - **Behavior:** §2.4.2: dedup set keyed `(dev, ino_hi, ino_lo)` (POSIX only `nlink > 1`; Windows walk: all files; freed after scan); symlink following with visited-dir set; mount boundary by `dev` change.
  - **Depends on:** T1.11
  - **Acceptance:** covered by T1.14 Python integration tests (real filesystem).

- [x] **T1.13 — Scan bindings (first slice) and `dafree.api.scan`**
  - **Files:** C `bindings/src/{strings.cpp,scan_bind.cpp,tree_bind.cpp,testing_bind.cpp}`, `src/dafree/api/{types.py,errors.py,scan.py,tree.py}`.
  - **Interface:**
    ```python
    # dafree.api.scan
    @dataclass
    class ScanRequest:
        targets: Sequence[str | os.PathLike[str]]
        mode: ScanMode = ScanMode.AUTO; threads: int = 0
        follow_symlinks: bool = False; cross_filesystems: bool = False
        exclude: ExcludeRules = field(default_factory=ExcludeRules)
        owner: OwnerMode = OwnerMode.LAZY; hardlinks: HardlinkMode = HardlinkMode.DEDUP
        include_ads: bool = False; show_ntfs_metafiles: bool = True
    def start_scan(req: ScanRequest, *, backend: Backend | None = None) -> ScanHandle
    def scan(req: ScanRequest, *, on_progress: Callable[[ScanProgress], None] | None = None, poll_ms: int = 250) -> ScanResult  # blocking helper (polls)
    ```
  - **Behavior:** paths converted per §2.9; C++ exceptions mapped to `dafree.api.errors` types; `wait()` releases the GIL; `ScanResult.tree` wraps `std::shared_ptr<const Tree>` in a `TreeHandle`.
  - **Depends on:** T1.11
  - **Acceptance:** `test_scan_small_mixed_matches_oracle` (3 OSes), `test_paths_roundtrip_invalid_utf8` (Linux), `test_paths_roundtrip_lone_surrogate` (Windows), `test_scan_errors_map_to_python_exceptions`, `test_wait_releases_gil` (a Python thread increments a counter while `wait()` blocks; counter advances).

- [x] **T1.14 — Edge-case integration suite (real filesystem)**
  - **Files:** C `tests/integration/test_scan_fixtures.py`.
  - **Behavior:** runs every preset and compares against `oracle`.
  - **Depends on:** T1.6, T1.12, T1.13
  - **Acceptance:** `test_unicode_names_roundtrip` (each fixture name found exactly via `tree.name`), `test_hardlinks_counted_once` (3 × 10 MB links ⇒ 10 MB, two `HARDLINK_DUP`), `test_hardlink_mode_count_all`, `test_symlink_loop_terminates_with_follow` (< 5 s), `test_symlink_not_followed_default`, `test_junction_not_followed_default` (Windows), `test_mount_point_not_crossed` / `..._crossed_when_enabled` (Linux, `needs_mounts`: CI mounts a tmpfs with `sudo`), `test_permission_denied_flagged_scan_continues`, `test_deep_300_levels`, `test_wide_100k_files`, `test_sparse_alloc_lt_size`, `test_long_paths` (Windows ≥ 400 chars; Linux ≥ 4,200 bytes), `test_empty_target_dir`, `test_target_is_file`, `test_file_vanishes_during_scan` (MockBackend).

- [x] **T1.15 — POSIX owner resolution (lazy/eager)**
  - **Files:** C `core/src/scan/owner_resolve.cpp`, M bindings.
  - **Interface:** `void resolve_owners(TreeHandle&, std::span<const NodeId>, FsBackend&)` (parallel lookups, single-writer insertion) exposed as `Tree.resolve_owners(ids)`.
  - **Depends on:** T1.13
  - **Acceptance:** `test_owner_current_user_resolves` (POSIX: equals `getpass.getuser()`), `test_unknown_uid_formats_numeric` (MockBackend), `test_lazy_resolves_only_requested`.

- [x] **T1.16 — Memory budget, benches, fixture generator**
  - **Files:** C `core/src/testing/counting_alloc.cpp` (global `operator new/delete` replacement compiled only into the `dafree_core_tests` executable), `core/tests/test_memory.cpp`, `core/bench/bench_scan_mock.cpp`, `tools/gen_fixtures.py`, `tools/bench_compare.py`.
  - **Interface:** `python tools/gen_fixtures.py --preset {small,ci_500k,1m,10m,dupes_mix} --out DIR` (deterministic, seeded; realistic depth 3–12, 10% dirs, log-normal sizes via `os.truncate` so disk usage stays low; writes `manifest.json` with `total_size`, `files`, `dirs` and a content hash of the listing); `python tools/bench_compare.py --base BIN --head BIN --fixture DIR --runs 5 --threshold-pct 15 --rss-threshold-pct 10 --gbench-base base.json --gbench-head head.json --summary FILE`.
  - **Behavior:** memory test builds a 1M-node tree through MockBackend (names 8–40 B, 10% dirs) and measures live heap after `take_result()` and peak during scan. `bench_compare.py` alternates base/head runs after one warm-up each, compares medians of wall time and peak RSS (`dafree scan --stats-json`), and compares Google Benchmark JSON entries; exits 1 on regression; writes a Markdown table.
  - **Depends on:** T1.11 (and T2.2 for `dafree scan --stats-json`; until then compares Google Benchmark only)
  - **Acceptance:** doctest `memory_per_node_steady_le_100`, `memory_per_node_peak_le_140`; `test_gen_fixtures_deterministic`; `test_bench_compare_detects_regression` (synthetic JSON).

### M2 — Python API and CLI

**CLI contract (applies to all M2+ tasks).**

```
dafree [GLOBAL] <COMMAND>
GLOBAL: --format <table|json|ndjson|csv>   (default: table on a TTY, json otherwise)
        --units <auto|b|kb|mb|gb|tb>  --si  --iec-labels   --no-color   --locale <tag>
        -q/--quiet  -v/--verbose (repeatable)  --progress <auto|always|never> (stderr)
        --threads <N>  --config <file>  --portable

COMMANDS
  scan <PATH>...      [--depth N=1] [--sort size|alloc|files|dirs|name|mtime] [--asc] [--files]
                      [--exclude GLOB]... [--exclude-path PATH]... [--exclude-hidden] [--exclude-system]
                      [--follow-symlinks] [--cross-fs] [--mode auto|walk|mft] [--hardlinks dedup|count-all]
                      [--owner off|lazy|eager] [--include-ads] [--save SNAPSHOT] [--stats-json FILE] [--strict]
  top    <PATH|--snapshot F> [--kind files|dirs] [-n 20] [--leaf-only]
  types  <PATH|--snapshot F> [-n 30] [--by size|count]
  age    <PATH|--snapshot F> [--field modified|created|accessed] [--buckets 30d,90d,180d,1y,2y,5y]
  find   <PATH|--snapshot F> <QUERY> [--limit N] [--print0] [--fail-if-found]
  empty  <PATH|--snapshot F> [--dirs] [--zero-files] [--all-levels] [--fail-if-found]
  dupes  <PATH|--snapshot F> [--min-size SIZE=1MiB] [--algo blake3|xxh3|sha256] [--verify] [--query Q] [--fail-if-found]
  snapshot save <PATH>... -o FILE   |  snapshot info FILE
  diff   <OLD.dafsnap> <NEW.dafsnap|PATH> [--depth N] [--min-delta SIZE] [--only grown|shrunk|added|removed]
  export <PATH|--snapshot F> --to <csv|json|html|pdf> -o FILE [--depth N] [--excel]
  delete <PATH>... [--permanent] [--dry-run] [--yes] [--scan-root DIR]
  mv     <PATH>... --to DIR [--dry-run] [--yes] [--overwrite] [--scan-root DIR]
  schedule add|list|remove|run ...
  config get|set|path
  gui                 (launch the desktop app)
  completion <bash|zsh|fish|powershell>
```

**Exit codes** (`src/dafree/cli/exit_codes.py`, documented in `docs/reference/exit-codes.md`):

| Code | Meaning                                                                                  |
| ---- | ---------------------------------------------------------------------------------------- |
| 0    | Success                                                                                  |
| 1    | Runtime error (I/O on target, bad snapshot, …)                                           |
| 2    | Usage error                                                                              |
| 3    | Alert threshold exceeded (`schedule run`, `scan --alert`)                                |
| 4    | Completed with access errors (only with `--strict`)                                      |
| 5    | Results found where none were expected (`--fail-if-found`)                               |
| 10   | Action blocked by safety checks (some items blocked/changed; nothing unsafe done)        |
| 130  | Interrupted (Ctrl+C) — partial output flushed; JSON stays valid with `"cancelled": true` |

Machine formats write only data to stdout; progress/warnings/errors go to stderr. JSON/NDJSON/CSV are never localized. Table output honours `NO_COLOR` and `--no-color`.

- [x] **T2.1 — CLI framework, global options, exit codes**
  - **Files:** C `src/dafree/cli/{output.py,progress.py}`, `tests/cli/test_main.py`, `docs/reference/exit-codes.md`; M the scaffold `main.py` and `exit_codes.py`, entry points, existing CLI tests and docs (D-0062).
  - **Interface:** `class Exit(IntEnum): OK=0; RUNTIME=1; USAGE=2; ALERT=3; PARTIAL=4; FOUND=5; BLOCKED=10; INTERRUPTED=130`; `@click.group` `cli` with a `Context` object `CliState(format, units, unit_style, color, locale, verbosity, progress, threads, config, portable)`.
  - **Behavior:** usage errors exit 2 (click default); unhandled `DafreeError` → message on stderr + exit 1; `KeyboardInterrupt` → cancel active scan handle, flush, exit 130. `--config` loads TOML defaults (keys = long option names); explicit flags win.
  - **Depends on:** T1.13
  - **Acceptance:** `test_help_snapshot` (syrupy), `test_bad_flag_exit_2`, `test_version_matches_package`, `test_dafree_error_exit_1`.

- [x] **T2.2 — `scan` command**
  - **Files:** C `src/dafree/cli/commands/scan.py`, `tests/cli/test_scan.py`, `core/src/platform/windows/peak_rss.cpp`. M CLI registration, native platform binding and build wiring, generated stub, benchmark comparator and CI job (D-0065).
  - **Behavior:** progress on stderr via rich (single live line on a TTY; one line per 5 s otherwise). Table columns `Size  Alloc  %  Files  Dirs  Modified  Name`, depth-indented, `%` with a 10-char bar, middle-ellipsized names. JSON/CSV/NDJSON via the C++ writers (T2.3/T2.4) for the selected depth. `--stats-json FILE` writes `{wall_ms, peak_rss_bytes, nodes, mode}` (`resource.getrusage` on POSIX, `GetProcessMemoryInfo` via `_core.platform.peak_rss()` on Windows). `--save` hidden until T7.1.
  - **Depends on:** T2.1, T2.3, T2.4
  - **Acceptance:** `test_scan_small_mixed_table` (syrupy; `--units b`, timestamps masked), `test_scan_json_validates_schema`, `test_scan_ndjson_one_object_per_line`, `test_scan_csv_quotes_commas_and_newlines`, `test_scan_strict_access_denied_exit_4`, `test_scan_sigint_exit_130_json_valid` (POSIX: subprocess + SIGINT after 200 ms with hidden `--test-slow-backend`; Windows: `CTRL_BREAK_EVENT` to a new process group).

- [x] **T2.3 — JSON schema and streaming JSON writer (C++)**
  - **Files:** C `schemas/report.v1.json`, `core/include/dafree/export.hpp`, `core/src/io/json.cpp`, `core/tests/test_json.cpp`, `bindings/src/io_bind.cpp`, the Python export facade, schema test and Python CTest driver. M build wiring and the generated stub (D-0063).
  - **Interface:** `void write_json(const Tree&, std::span<const NodeId> scopes, std::ostream&, const JsonOptions&)`; `JsonOptions { std::optional<std::uint16_t> depth; bool include_files, ndjson, include_owner, pretty; }`.
  - **Behavior:** streaming, constant memory; names not valid UTF-8 (POSIX) or containing lone surrogates (Windows) → `name` with U+FFFD replacement + `name_raw_hex`. Times ISO-8601 UTC, `null` when 0. Proper JSON string escaping incl. control characters.
  - **Depends on:** T1.3
  - **Acceptance:** doctest `json_escaping_table`, `json_non_utf8_name_hex`; Python `test_json_validates_against_schema`, `test_json_streaming_constant_memory` (1M-node mock tree, counting allocator peak delta < 8 MiB).

- [x] **T2.4 — CSV writer (C++)**
  - **Files:** C `core/src/io/csv.cpp`, `core/src/io/io_common.hpp`, `core/tests/test_csv.cpp`, Python roundtrip tests and CSV reference. M shared writer interface, bindings, facade and build wiring (D-0064).
  - **Interface:** `void write_csv(const Tree&, std::span<const NodeId>, std::ostream&, const CsvOptions&)`; `CsvOptions { std::optional<std::uint16_t> depth; bool include_files, excel, include_owner; char delimiter = ','; }`.
  - **Depends on:** T1.3
  - **Acceptance:** doctest `csv_header_exact`, `csv_rfc4180_quoting`; Python `test_csv_roundtrip_with_stdlib_reader`, `test_csv_excel_bom_semicolon`.

- [x] **T2.5 — top/types/age (C++) + commands**
  - **Files:** M `core/include/dafree/analysis.hpp`. C `core/src/analysis/{top.cpp,ext_stats.cpp,ext_categories.cpp,age.cpp}`, `core/tests/test_analysis.cpp`, `bindings/src/analysis_bind.cpp`, `src/dafree/api/analysis.py`, `src/dafree/cli/commands/{top.py,types.py,age.py}`, `tests/cli/test_analysis.py`. M build wiring, generated stub, CLI registration and report output (D-0066).
  - **Interface:**
    ```cpp
    enum class TopKind { Files, Dirs };
    std::vector<NodeId> top_n(const Tree&, NodeId scope, TopKind, std::size_t n, SortKey by, bool leaf_only = false); // bounded heap, parallel
    struct ExtStat { std::string ext; std::uint64_t files, size, alloc; ExtCategory category; };
    std::vector<ExtStat> ext_breakdown(const Tree&, NodeId scope);                       // size desc
    enum class TimeField { Modified, Created, Accessed };
    struct AgeBucket { std::string label; std::optional<std::uint64_t> max_age_secs; };   // nullopt = "older"
    struct AgeStat { std::size_t bucket; std::uint64_t files, size, alloc; };
    std::vector<AgeStat> age_histogram(const Tree&, NodeId scope, TimeField, std::span<const AgeBucket>, std::uint32_t now); // time 0 → extra "unknown" bucket
    enum class ExtCategory : std::uint8_t { Image, Video, Audio, Archive, Document, Code, Executable, DiskImage, System, Other }; // table ≥ 200 extensions
    ```
  - **Behavior:** `HARDLINK_DUP` and `EXCLUDED` never contribute. Top dirs = every directory ranked by aggregated size, nested ones included; `leaf_only` lists dirs with no subdirectory holding ≥ 1% of their size (record in DECISIONS). Default age buckets: `<30d, 30–90d, 90–180d, 180d–1y, 1–2y, 2–5y, >5y`. Python facade translates bucket labels via gettext.
  - **Depends on:** T1.4, T2.1
  - **Acceptance:** doctest `top_n_equals_sort_take` (random), `ext_breakdown_sums_to_total`, `age_buckets_partition_all_files`; CLI syrupy snapshots for each command on `small_mixed` with hidden `--now` for determinism.

- [x] **T2.6 — Shell completion and CLI docs**
  - **Files:** C `src/dafree/cli/commands/completion.py`, `tests/cli/test_completion.py`. M `docs/cli.md` (uses the `mkdocs-click` directive), MkDocs configuration, CLI registration, and minimum Click version (D-0067).
  - **Depends on:** T2.1
  - **Acceptance:** `test_completion_scripts_generate` (bash, zsh, fish, powershell non-empty, exit 0); docs build includes every command.

- [x] **T2.7 — Settings module and `config` command**
  - **Files:** C `src/dafree/settings.py`, `src/dafree/paths.py` (portable detection stub; full in T10.2), `src/dafree/cli/commands/config.py`, `tests/unit/test_settings.py`.
  - **Interface:** §2.11; `load_settings(paths: AppPaths) -> Settings`, `save_settings(settings, paths) -> None`, `get_dotted(settings, key) -> Any`, `set_dotted(settings, key, raw: str) -> Settings` (type-checked).
  - **Behavior:** atomic writes, corrupt-file backup, schema migrations; env `DAFREE_CONFIG_DIR` override (tests only, documented).
  - **Depends on:** T2.1
  - **Acceptance:** `test_settings_atomic_write`, `test_corrupt_settings_backed_up`, `test_migration_v0_to_v1`, `test_config_set_get_roundtrip`, `test_config_set_invalid_type_exit_2`.

### M3 — Windows fast mode (MFT) and Windows specifics

- [x] **T3.1 — NTFS record header and fixups (pure C++)**
  - **Files:** C `core/include/dafree/mft.hpp`, `core/src/mft/{record.cpp,fixup.cpp,byte_reader.hpp}`, `core/tests/test_mft_record.cpp`, `tools/golden_mft.py`, `core/tests/golden/mft/README.md`. The post-T3.5 capture uses `core/tests/capture_mft.cpp` and `tests/native/capture_mft.py` (D-0072).
  - **Interface:**
    ```cpp
    struct RecordHeader { std::array<char,4> signature; std::uint16_t usa_offset, usa_count; std::uint64_t lsn; std::uint16_t sequence,
                          link_count, attrs_offset, flags /*1 in use, 2 dir*/; std::uint32_t bytes_used, bytes_allocated; std::uint64_t base_record; };
    enum class MftError { BadSignature, BadFixup, OutOfBounds, Unsupported };
    Expected<RecordHeader, MftError> parse_header(std::span<const std::byte>);
    Expected<void, MftError> apply_fixups(std::span<std::byte> rec, std::size_t sector_size); // verifies USN per sector, restores saved bytes
    ```
  - **Behavior:** every read through a bounds-checked `ByteReader`; `usa_count == rec.size()/sector_size + 1` required. D-0055 specifies NTFS v3 prefix/USA/attribute bounds, error policy, and exact record allocation for mutation. Golden binaries are synthesized from the NTFS on-disk layout by `tools/golden_mft.py` (no copyrighted dumps). After T3.5, `captured_file.bin` and its expected JSON add a runner-owned fixture record, with unused tail bytes redacted as documented in D-0072.
  - **Depends on:** T0.1
  - **Acceptance (all OSes):** doctest `golden_header`, `fixup_restores_bytes`, `fixup_mismatch_errors`, `truncated_record_errors_not_crashes`.

- [x] **T3.2 — Attribute iteration (pure C++)**
  - **Files:** C `core/src/mft/attr.cpp`, `core/tests/test_mft_attr.cpp`; M `core/include/dafree/mft.hpp` and shared private `byte_reader.hpp` (D-0057).
  - **Interface:**
    ```cpp
    struct StdInfo { std::int64_t created, modified, accessed; std::uint32_t file_attributes; };   // unix seconds
    struct FileNameAttr { std::uint64_t parent_ref; std::uint8_t name_space; std::u16string_view name; };
    struct DataAttr { std::u16string_view name; bool resident; std::uint64_t size, alloc, lowest_vcn; std::span<const std::byte> runlist; std::uint16_t flags; };
    using Attr = std::variant<StdInfo, FileNameAttr, DataAttr, AttrListMarker, ReparseMarker, OtherAttr>;
    class AttrIterator { public: Expected<std::optional<Attr>, MftError> next(); };   // stops at 0xFFFFFFFF or bytes_used
    std::int64_t filetime_to_unix(std::uint64_t filetime);
    ```
  - **Behavior:** zero-length attribute → `OutOfBounds`; non-resident compressed/sparse use the total-allocated field when header length ≥ 0x48. D-0057 defines construction, bounds and borrowed-view lifetime. Names always copy into aligned fixed storage, including aligned source buffers, avoiding byte-buffer aliasing as well as unaligned access (no UB).
  - **Depends on:** T3.1
  - **Acceptance:** doctest `std_info_times`, `filename_namespaces`, `data_resident_size`, `data_nonresident_sparse_alloc`, `named_stream_detected`, `filetime_table`; UBSan clean.

- [x] **T3.3 — Run-list decoding (pure C++)**
  - **Files:** C `core/src/mft/runlist.cpp`, `core/tests/test_runlist.cpp`, `core/fuzz/fuzz_runlist.cpp`; M `core/include/dafree/mft.hpp`, CMake and fuzz smoke CI integration (D-0058).
  - **Interface:** `struct Run { std::optional<std::int64_t> lcn; std::uint64_t clusters; }; Expected<std::vector<Run>, MftError> decode_runlist(std::span<const std::byte>);`
  - **Behavior:** D-0058 defines checked mapping-pair fields, sparse/physical-zero semantics, termination/errors and a 64 MiB decoded-output bound with exact allocation. The short fuzz smoke lands here; T3.8 retains the longer nightly campaign.
  - **Depends on:** T3.1
  - **Acceptance:** doctest `runlist_table` (≥ 10 vectors incl. negative deltas and sparse runs), `encode_decode_roundtrip` (test-only encoder, 1,000 seeds).

- [x] **T3.4 — MFT index and tree build (pure C++)**
  - **Files:** C `core/src/mft/{index.hpp,index.cpp,build_tree.cpp}`, `core/tests/test_mft_build.cpp`, `core/fuzz/fuzz_mft_record.cpp`; M `core/include/dafree/{mft.hpp,model.hpp,scan_types.hpp}`, CMake and fuzz smoke CI (D-0060).
  - **Interface:** `class MftIndex { public: void ingest(std::uint64_t record_no, std::span<std::byte> rec, std::size_t sector); void merge(MftIndex&&); }`; `Tree build_tree_from_mft(const MftIndex&, std::string_view root_path, std::optional<std::string_view> subtree, const ScanOptions&, IssueSink&);`
  - **Behavior:** §2.4.3 step "build tree": DOS-name skipping, orphans, sequence check, BFS id assignment, hard links, metafiles policy, subtree extraction. UTF-16 → WTF-8 conversion function `utf16_to_wtf8` (pure, tested). D-0060 specifies sparse owned summaries, deterministic conflicts, selection/accounting and issue policy; `IssueSink` is the shared optional `std::function<void(ScanIssue)>`. The short whole-core sanitizer-backed MFT record fuzz smoke lands here; T3.8 retains the nightly campaign.
  - **Depends on:** T3.2, T3.3, T1.3
  - **Acceptance:** doctest `parent_before_child`, `hardlink_multiple_parents_counted_once`, `orphans_skipped_with_issue`, `sequence_mismatch_is_orphan`, `subtree_extraction`, `random_index_invariants` (500 seeds), `utf16_to_wtf8_lone_surrogates`.

- [x] **T3.5 — Windows volume reader and Auto/MFT dispatch**
  - **Files:** C `core/src/platform/windows/mft_reader.{cpp,hpp}`, `core/src/scan/mft_driver.{cpp,hpp}`, `tests/integration/test_mft_windows.py`, `tools/run_restricted.py`. M `engine.cpp`, backend dispatch, build wiring and CLI notices (D-0068).
  - **Interface:** `class VolumeReader { public: static Expected<VolumeReader, MftOpenError> open(std::wstring_view volume_root); std::uint64_t record_count() const; std::size_t record_size() const, sector_size() const; void read_chunks(std::size_t chunk_bytes, const std::function<bool(std::uint64_t first_record, std::span<std::byte>)>& f); };` with `MftOpenError { NotElevated, NotNtfs, AccessDenied, Io }`.
  - **Behavior:** §2.4.3 steps 1–2: sector-aligned 8 MiB reads (`_aligned_malloc`), reader thread → bounded queue (4 chunks) → parser threads with per-thread `MftIndex` merged at the end; `est_total = record_count`. Fallback policy per §2.4.3.
  - **Depends on:** T3.4, T1.11, T3.7 and T2.2 (D-0061).
  - **Acceptance (windows-2025; GitHub-hosted Windows runners run as an elevated administrator — the test first asserts `_core.platform.is_elevated()` and fails loudly if that changes):** `test_mft_scan_matches_walk_on_fixture` (fixture under `D:\` if present else `C:\`; MFT scan with subtree extraction vs walk scan: equal names/sizes/counts/hard-link flags; resident files: MFT alloc 0 vs walk alloc ≤ cluster size, asserted), `test_mft_unavailable_when_not_elevated` (run `dafree scan --mode auto` under a restricted token via `tools/run_restricted.py` using `CreateRestrictedToken` through `ctypes`; assert `FastModeUnavailable` notice on stderr and success), `test_mft_mode_strict_errors_when_unavailable`.

- [x] **T3.6 — Windows owner (SID) and properties dialog**
  - **Files:** C `core/src/platform/windows/{sid_owner.cpp,properties_win.cpp}`, `tests/integration/test_owner_windows.py`. M owner resolution, native platform bindings, Python facade, and build wiring (D-0070).
  - **Behavior:** `owner_of` via `GetNamedSecurityInfoW` on the verbatim path; SID→name cache; failure → `nullopt`. `show_properties` → `SHObjectProperties(nullptr, SHOP_FILEPATH, path, nullptr)` → `true`.
  - **Depends on:** T1.8, T1.15
  - **Acceptance (Windows):** `test_owner_of_temp_file_is_current_user` (case-insensitive compare with `whoami`), `test_sid_cache_hits` (test hook counter).

- [x] **T3.7 — Elevation API**
  - **Files:** C `core/src/platform/windows/{elevation_win.cpp,quote_args.cpp}`, `core/src/platform/posix/elevation.cpp`, `core/tests/test_elevation.cpp`; M platform headers, CMake, bindings, Python facade, and `tests/unit/test_platform_api.py` (D-0061).
  - **Behavior:** Windows `is_elevated` via `GetTokenInformation(TokenElevation)`; `relaunch_elevated` → `ShellExecuteExW(L"runas", current exe, quoted args)`; `ERROR_CANCELLED` → `Cancelled` exception. POSIX: `geteuid()==0`; relaunch → `Unsupported`.
  - **Depends on:** T0.1
  - **Acceptance:** doctest `quote_windows_args_table` (pure, all OSes: spaces, quotes, trailing backslashes); Python `test_is_elevated_true_on_ci_windows` (guarded by `CI=true` and Windows).

- [x] **T3.8 — Fuzzing targets**
  - **Files:** C `.github/workflows/nightly.yml`, `core/fuzz/corpus/*`. Reuse the MFT record, run-list, and glob harnesses. Add the snapshot fuzzer with the reader in T7.1 (D-0071).
  - **Behavior:** built with clang `-fsanitize=fuzzer,address,undefined` (preset `fuzz`); must never crash, hang, or allocate > 64 MiB.
  - **Depends on:** T3.4
  - **Acceptance:** nightly runs each available target 300 s; crash reproducers become doctest regression cases. T7.1 adds the snapshot target to the same gate (D-0071).

### M4 — GUI shell and tree view (PySide6)

- [x] **T4.1 — View core in C++ (`TreeView`, sorting, filter evaluation)**
  - **Files:** C `core/include/dafree/view.hpp`, `core/src/view/{tree_view.cpp,sort.cpp,filter.cpp,natural_compare.cpp}`, `core/tests/test_view.cpp`, `core/bench/bench_view.cpp`, M `bindings/src/view_bind.cpp`.
  - **Interface:** §2.5. Bindings: `TreeView.rows(start, count)` returns a list of tuples `(id, depth, has_children, expanded, name, size, alloc, pct, files, dirs, mtime, owner, ext, flags, ext_cat)` (tuples are ~2× faster to build and unpack than objects; documented in the stub).
  - **Behavior:** `pct_parent = size/parent.size` (0 if parent size 0); `count` capped at 500; owner resolved lazily for returned rows when `resolve_owner`.
  - **Depends on:** T1.15
  - **Acceptance:** doctest `expand_inserts_sorted_children`, `collapse_removes_descendants`, `sort_each_key_both_directions` (random vs naive), `natural_name_sort`, `filter_shows_ancestors_of_matches`; benchmarks `BM_Expand100kChildren` < 150 ms, `BM_RowsWindow10M` (rows at 9,999,900) < 2 ms.

- [x] **T4.2 — Application bootstrap**
  - **Files:** M `src/dafree/gui/app.py`, C `src/dafree/gui/theme/{palette.py,style.qss}`, `src/dafree/gui/controllers/task_runner.py`.
  - **Interface:**
    ```python
    def main(argv: list[str] | None = None) -> int
    def build_app(argv: list[str], paths: AppPaths, settings: Settings) -> QApplication   # style Fusion, palette, i18n, layout direction, Qt translators
    class TaskRunner(QObject):                 # wraps blocking _core calls in QThreadPool
        finished = Signal(object, object)      # (task_id, result)
        failed = Signal(object, str)           # (task_id, message)
        def submit(self, fn: Callable[[], T], *, task_id: object) -> None: ...
    ```
  - **Behavior:** single-instance guard via `QLockFile` in the data dir (second launch passes its args to the first via `QLocalSocket` and exits); uncaught exceptions logged (`logging` to `<data>/logs/dafree-YYYYMMDD.log`, keep 7) and shown in an error dialog with "Copy details".
  - **Depends on:** T0.4, T2.7
  - **Acceptance:** `test_app_applies_dark_palette`, `test_task_runner_emits_finished`, `test_task_runner_emits_failed_on_exception`, `test_single_instance_lock`.

- [x] **T4.3 — Scan controller (polling)**
  - **Files:** C `src/dafree/gui/controllers/scan_controller.py`, `tests/gui/test_scan_controller.py`.
  - **Interface:**
    ```python
    class ScanController(QObject):
        started = Signal(object)            # ScanRequest
        progressChanged = Signal(object)    # ScanProgress
        issuesAdded = Signal(list)          # list[ScanIssue]
        noticeReceived = Signal(object)     # Notice
        partialTreeReady = Signal(object)   # api.Tree over shared native TreeHandle (≤ 1/s)
        finished = Signal(object)           # ScanResult
        failed = Signal(str)                # D-0043: asynchronous startup/result failure
        def start(self, req: ScanRequest) -> None: ...
        def pause(self) -> None: ...; def resume(self) -> None: ...; def cancel(self) -> None: ...
        @property
        def running(self) -> bool: ...
    ```
  - **Behavior:** `QTimer` 250 ms polls `progress()`, `drain_issues(1000)`, `drain_notices()`; `partial_tree()` every 4th tick; on completion calls `take_result()` in a `TaskRunner` job. Only one scan per window unless the setting allows parallel scans.
  - **Depends on:** T4.2, T1.13
  - **Acceptance (MockBackend with delays):** `test_progress_signals_emitted`, `test_cancel_emits_finished_with_partial`, `test_pause_stops_progress_growth`.

- [x] **T4.4 — Tree table model**
  - **Files:** C `src/dafree/gui/models/tree_model.py`, `tests/gui/test_tree_model.py`.
  - **Interface:**
    ```python
    class TreeTableModel(QAbstractTableModel):
        ROW_ROLE = Qt.ItemDataRole.UserRole + 1
        def __init__(self, view: api.TreeView, columns: Sequence[ColumnId]) -> None: ...
        def toggle(self, row: int) -> None: ...            # expand/collapse with begin/endInsertRows / begin/endRemoveRows
        def expand_all_children(self, row: int) -> None: ...
        def set_options(self, opts: api.ViewOptions) -> None: ...   # beginResetModel/endResetModel, keeps selection by node id
        def node_at(self, row: int) -> int: ...
        def row_of(self, node: int) -> int | None: ...
        def bind_selection_model(self, selection: QItemSelectionModel) -> None: ... # D-0044
        def row_data(self, row: int) -> api.Row: ...       # D-0046: cached tuple for delegates
        def display_value(self, row: api.Row, column: ColumnId) -> str: ... # shared formatting
    ```
  - **Behavior:** pages of 200 rows, LRU 50 pages, invalidated on structural change; `data()` serves only `DisplayRole`, `ToolTipRole`, `AccessibleTextRole`, `ROW_ROLE`; `headerData` localized; `sort()` delegates to C++ via `set_options`.
  - **Depends on:** T4.1, T4.2
  - **Acceptance:** `test_model_row_count_matches_view`, `test_toggle_inserts_and_removes_rows` (uses `QAbstractItemModelTester` in strict mode), `test_page_cache_limits_calls` (≤ 1 `rows()` call per 200 consecutive rows), `test_sort_by_every_column`.

- [x] **T4.5 — Tree table view and delegates**
  - **Files:** C `src/dafree/gui/widgets/tree_table.py`, `src/dafree/gui/delegates/{name_delegate.py,percent_delegate.py,size_delegate.py}`, `tests/gui/test_tree_table.py`, `tests/perf/test_tree_scroll.py`.
  - **Behavior:** columns Name (indent, chevron mirrored in RTL, type icon by ext category, elided), Size, % of Parent (bar coloured by depth + number), Allocated (`≈` prefix when `ALLOC_UNRELIABLE`), Files, Folders, Last Modified (locale date), Owner (hidden by default), Extension (hidden by default). Header context menu shows/hides columns; drag to reorder; widths persisted. Keyboard: ↑/↓/PgUp/PgDn/Home/End; → expands or moves to first child; ← collapses or moves to parent; `*` expands children one level; Enter opens properties; Menu key opens context menu. Accessible names per row ("Documents, folder, 12.3 GB, 41% of parent").
  - **Depends on:** T4.4
  - **Acceptance:** `test_keyboard_navigation`, `test_rtl_chevron_mirrors`, `test_column_visibility_persists`, `test_accessible_text_role_present`; perf (`slow` marker, Linux leg in CI, all OSes nightly): `test_scroll_10m_rows_frame_times` — scrolls a MockBackend-free synthetic 10M-row `TreeView` (built via `_core.testing.TreeBuilder` flat tree) in 60 jumps; median repaint ≤ 16.7 ms and p95 ≤ 33 ms on CI runners.

- [x] **T4.6 — Main window, tabs, status bar, sidebar**
  - **Files:** M `src/dafree/gui/main_window.py`, C `src/dafree/gui/views/{tree_tab.py,issues_tab.py}`, `src/dafree/gui/widgets/{volume_list.py,breadcrumb.py}`, `tests/gui/test_main_window.py`.
  - **Behavior:** layout per §2.10; tabs created lazily on first activation; status bar shows mode, counts, total, elapsed, issue count (click → Issues tab), elevated badge on Windows; sidebar lists `platform.volumes()` with used/free bars and network icon, recent scans, snapshots dir. D-0047 stages the SDK facade over existing M1 volume services; Windows elevation stays explicitly unavailable until paused T3.7. Tree details use metadata until M5 visualization work.
  - **Depends on:** T4.5, T4.3
  - **Acceptance:** `test_status_bar_updates_from_progress`, `test_issue_count_click_opens_issues_tab`, `test_volume_list_populated`.

- [x] **T4.7 — Scan dialog**
  - **Files:** C `src/dafree/gui/dialogs/scan_dialog.py`, `tests/gui/test_scan_dialog.py`. D-0073 also updates the GUI bootstrap, main-window wiring, bootstrap tests, and Windows argument-quoting tests when the staged native services become available.
  - **Behavior:** pick volumes (multi-select), "Add folder…" (`QFileDialog.getExistingDirectory`, repeatable), typed path with validation, remove targets; options: threads, follow symlinks, cross filesystems, exclusions editor (globs and paths tabs), exclude hidden/system, mode Auto/Walk/MFT (MFT shown on Windows only) with "Restart as administrator" button when not elevated (calls `platform.relaunch_elevated` with the current targets, then quits). Remembers last options in settings. Enter starts, Esc closes. D-0048 staged MFT/admin controls until M3 supplied their services. D-0073 activates them with source/frozen relaunch arguments and separate Windows privilege-level instance endpoints.
  - **Depends on:** T4.6
  - **Acceptance:** `test_empty_targets_disables_start`, `test_multiple_folders_added`, `test_mft_option_only_on_windows`, `test_options_persist_to_settings`.

- [x] **T4.8 — Progress panel**
  - **Files:** C `src/dafree/gui/widgets/progress_panel.py`, `tests/gui/test_progress_panel.py`.
  - **Behavior:** files, dirs, bytes, rate (files/s EMA α = 0.3), elapsed, current path (middle-elided), percentage bar when `est_total` (MFT) else busy indicator; Pause/Resume toggle; Cancel without confirmation (non-destructive), then a "partial results" badge. Tree tab shows the live partial tree, refreshed ≤ 1/s. Announces start/finish via an accessible live-region equivalent (`QAccessible.updateAccessibility` with `QAccessibleEvent(QAccessible.Event.Alert)`).
  - **Depends on:** T4.3
  - **Acceptance:** `test_rate_smoothing`, `test_pause_button_toggles_and_calls_controller`, `test_cancel_shows_partial_badge`.

- [x] **T4.9 — Query box and unit switching**
  - **Files:** M `src/dafree/gui/main_window.py`, `src/dafree/gui/views/tree_tab.py`, `src/dafree/gui/models/tree_model.py`, `src/dafree/i18n/__init__.py`, `src/dafree/api/{errors.py,__init__.py}`, `tools/i18n_check.py`; C `src/dafree/gui/widgets/query_edit.py`, `src/dafree/query/__init__.py`, `tests/gui/test_query_edit.py`.
  - **Behavior:** `QLineEdit` with debounced (250 ms) parsing via `dafree.query.parse`; invalid input shows a red wavy underline at `QueryError.span` (custom paint) and the localized message as tooltip; valid input applies a literal, case-insensitive name-substring filter (compiled to the existing native name-glob filter). Until T6.1 lands, no structured grammar is interpreted. Units dropdown changes only formatting of cached rows, details, and scan total; it does not re-fetch rows or rescan.
  - **Depends on:** T4.5
  - **Acceptance:** `test_invalid_query_underlines_span`, `test_valid_query_filters_rows`, `test_unit_switch_does_not_refetch`.

- [x] **T4.10 — Settings dialog, theme switching**
  - **Files:** C `src/dafree/gui/dialogs/settings_dialog.py`, `src/dafree/gui/theme/palette.py`, `src/dafree/gui/main_window.py`, `src/dafree/gui/widgets/tree_table.py`, `src/dafree/settings.py`, `tests/gui/test_settings_dialog.py`, `tests/gui/test_theme.py`, and GUI catalogs/docs.
  - **Behavior:** modal pages: General (language, theme, units/labels, row density), Scanning defaults, Duplicates defaults, Shortcuts (staged until T4.11), Scheduled scans (staged until T9.7), Advanced (NTFS metafiles, scan threads, log-folder button). Stage a deep copy; validate and atomically save on OK before updating shared/live state. Cancel leaves disk, shared settings, and palette unchanged. Do not preview draft themes. A theme controller follows `styleHints().colorSchemeChanged` only in System mode while remembering the latest system scheme in fixed modes. Language applies after restart (dialog says so). Row density persists additively as `compact` (24 px, default) or `comfortable` (32 px). The duplicate defaults are persisted for future analysis; the duplicate engine is not implemented yet. NTFS metafile setting updates both stored flags on Windows; non-Windows controls are disabled and preserve values. Log-folder action opens the existing directory without creating it. No new dependencies.
  - **Depends on:** T4.2, T2.7
  - **Acceptance:** `test_theme_change_applies_palette`, `test_settings_saved_on_ok_not_on_cancel`, `test_system_theme_follows_color_scheme_signal`.

- [x] **T4.11 — Keyboard shortcuts**
  - **Files:** C `src/dafree/gui/shortcuts.py`, `docs/guide/shortcuts.md`, `tests/gui/test_shortcuts.py`; M `src/dafree/gui/{main_window.py,dialogs/settings_dialog.py}` and GUI catalogs/docs.
  - **Behavior:** registry of `QAction`s `{id, default QKeySequence, handler}`: New scan `Ctrl/Cmd+N`, Refresh selection `F5`, Focus query `Ctrl/Cmd+F`, Copy path `Ctrl/Cmd+C`, Delete to Trash `Delete`, Delete permanently `Shift+Delete`, Save snapshot `Ctrl/Cmd+S`, Open snapshot `Ctrl/Cmd+O`, Export `Ctrl/Cmd+E`, Switch tab `Ctrl/Cmd+1..9`, Settings `Ctrl/Cmd+,` (`QKeySequence.Preferences`), Cancel scan `Esc` (when progress panel focused), Help `F1`. Overrides stored in settings; conflicts reported in the Shortcuts page. D-0079 keeps unavailable services disabled, stages edits until successful save, preserves unknown IDs, supports empty overrides, rejects exact/prefix conflicts, and suppresses ambiguous stored bindings.
  - **Depends on:** T4.6, T4.10
  - **Acceptance:** `test_default_shortcuts_trigger_actions`, `test_override_persists`, `test_conflict_reported`.

- [x] **T4.12 — GUI i18n and RTL**
  - **Files:** M `src/dafree/gui/{__init__.py,main_window.py,models/tree_model.py,views/tree_tab.py,dialogs/properties_dialog.py,widgets/{progress_panel.py,volume_list.py}}`, catalogs, `tools/i18n_check.py`, `tests/unit/test_i18n.py`; C `tests/gui/test_i18n_gui.py`. Bootstrap Qt translator/direction support in `app.py` is retained and verified.
  - **Behavior:** all visible strings via `_()`; Qt translator for `qtbase_<lang>.qm` from `PySide6/translations`; `setLayoutDirection` for RTL; dates/numbers via `QLocale`. D-0080 completes all shipped catalogs, tests native-button translator replacement, preserves exact uint64 size digits through a bounded GUI formatting helper, enforces catalog completeness and nested UI-literal checks, and repairs reproducible POT header normalization.
  - **Depends on:** T0.7, T4.6
  - **Acceptance:** `test_arabic_sets_rtl_layout`, `test_no_untranslated_literals` (AST scan of `src/dafree/gui`: string literals passed to `setText/setWindowTitle/QAction/QLabel/setToolTip/addTab` must be wrapped in `_()`; allowlist for symbols).

- [x] **T4.13 — Properties dialog and Issues view**
  - **Files:** C `src/dafree/gui/dialogs/properties_dialog.py`, M `views/issues_tab.py`.
  - **Behavior:** properties: full path (copy button), type, size, allocated (+ ratio), files/folders, three timestamps (or "—"), owner (resolved on open), flags as human badges (e.g. "Hard link — not counted in totals"), volume info. Issues: table with kind filter, "Copy all", "Export CSV". D-0051 defines retained-row actions, stored volume metadata, exclusive new reports, and clipboard lifetime handling; D-0052 completes the assigned cross-OS Python coverage follow-up.
  - **Depends on:** T4.6
  - **Acceptance:** `test_flags_render_human_labels`, `test_issues_filter_by_kind`.

- [x] **T4.14 — Frozen-app self-test hook**
  - **Files:** M `src/dafree/gui/app.py` (`--self-test <dir>`), C `tests/e2e/test_frozen_selftest.py`, `tools/dist/{build_frozen.py,gui_entry.py}`, `packaging/licenses/{LGPL-3.0.txt,GPL-3.0.txt}`, `.github/workflows/release.yml`; M `tests/gui/test_app.py`, `ci.yml`, `.gitignore`, docs.
  - **Behavior:** `--self-test DIR` starts the GUI offscreen, scans DIR, waits for completion, asserts the first tree row equals DIR's name with the expected size passed via `--expect-size`, writes a JSON result to stdout, exits 0/1. Used by CI against actual PyInstaller onedir GUI builds. D-0081 checks the existing full displayed root path and its basename, isolates all application files, emits one JSON result with exit 0/1, and reuses the installed-package e2e tests against frozen executables. The console-enabled smoke builder, LGPL texts/source notices, Linux CI job, and read-only all-OS release verification are implemented here; full dual-executable release packaging and size optimization remain the whole T10.1 task.
  - **Depends on:** T4.6
  - **Acceptance:** passes against the installed package in CI (all OSes) and against the frozen build on Linux in `ci.yml` and all OSes in `release.yml`.

### M5 — Visualizations

- [x] **T5.1 — Treemap layout, render, hit test (C++)**
  - **Files:** C `core/include/dafree/treemap.hpp`, `core/src/viz/{squarify.cpp,cushion.cpp,hit_test.cpp}`, `core/tests/test_treemap.cpp`, `core/bench/bench_treemap.cpp`, M `bindings/src/treemap_bind.cpp`.
  - **Interface:**
    ```cpp
    struct TreemapOptions { std::uint8_t max_depth = 12; float min_px = 3, padding = 1, header_px = 0; std::uint32_t max_rects = 50'000; };
    struct TmRect { float x, y, w, h; std::uint32_t node; std::uint8_t depth, cls, flags, pad; };   // 24 bytes
    class TreemapLayout { public: std::span<const TmRect> rects() const; std::optional<std::uint32_t> hit_test(float x, float y) const; float width() const; float height() const; std::uint32_t small_items(std::size_t index) const; };
    TreemapLayout treemap_layout(const Tree&, NodeId root, float w, float h, const TreemapOptions&);
    struct Palette { std::array<std::uint32_t, 16> by_class; std::array<std::uint32_t, 8> dir_by_depth; std::uint32_t background, border; };
    std::vector<std::uint8_t> treemap_render(const TreemapLayout&, int w, int h, const Palette&, bool cushion); // RGBA8888
    ```
  - **Behavior:** §2.14. Bindings return rects as a NumPy structured array (zero-copy view owned by the layout object) and the image as `bytes`.
  - **Clarifications:** D-0083 defines the OTHER/DIRECTORY flags, parallel aggregate counts, dimension accessors, half-open float32 edges rounded inward, pixel-center clipping, RGBA color packing, and bounded sparse-grid indexing. `dafree.api.treemap_layout`/`treemap_render` are the typed public facade; T5.2's widget remains separate. Per-layout extension-class caching avoids repeating classification for identical interned extensions.
  - **Depends on:** T1.4
  - **Acceptance:** doctest `rects_within_parent`, `siblings_do_not_overlap`, `area_proportional_to_size`, `respects_max_rects`, `hit_test_smallest_containing`; benchmarks `BM_Layout50k` < 100 ms, `BM_Render1920x1080Cushion` < 60 ms.

- [x] **T5.2 — Treemap widget**
  - **Files:** C `src/dafree/gui/widgets/treemap.py`, `src/dafree/gui/views/treemap_tab.py`, M `src/dafree/gui/accessibility.py`, `tests/gui/test_treemap_widget.py`.
  - **Behavior:** layout+render in `TaskRunner` (debounced 150 ms on resize; device-pixel-ratio aware); `QImage(buffer, w, h, Format_RGBA8888)` keeping the buffer referenced; hover tooltip (name, size, % of zoom root); click selects and syncs tree selection; double-click zooms into a dir; breadcrumb to zoom out; right-click opens the shared context menu (T8.5); setting "flat colours" disables cushions. Accessibility interface exposes the 50 largest rects as children with name/size.
  - **Depends on:** T5.1, T4.6
  - **Acceptance:** `test_click_selects_node_in_tree`, `test_double_click_zooms_and_breadcrumb_returns`, `test_tooltip_text`, `test_accessible_children_count`.

- [x] **T5.3 — Charts (pie/bar) by folder and by file type**
  - **Files:** C `src/dafree/gui/widgets/{pie_chart.py,bar_chart.py}`, `src/dafree/gui/views/charts_tab.py`, `tests/gui/test_charts.py`.
  - **Interface:** `class ChartKind(Enum): CHILDREN_BY_SIZE, CHILDREN_BY_ALLOC, CHILDREN_BY_FILES, EXT_BY_SIZE, EXT_BY_COUNT, CATEGORY_BY_SIZE`; `def chart_data(tree, scope, kind, top=15) -> list[ChartSlice]` in `dafree.api.analysis` (uses C++ functions, adds "Other").
  - **Behavior:** QPainter rendering, legend with values and %, keyboard focus moves between slices (accessible names), click on a folder slice selects it; Okabe-Ito-based palette.
  - **Depends on:** T2.5, T4.6
  - **Acceptance:** `test_pie_angles_sum_to_360`, `test_other_slice_aggregates_remainder`, `test_bar_labels_use_units`, `test_slice_keyboard_focus`.

- [x] **T5.4 — Top-N view**
  - **Files:** C `src/dafree/gui/views/top_tab.py`, `src/dafree/gui/models/list_models.py` (`NodeListModel` paging over a `list[int]` of node ids).
  - **Behavior:** Files/Folders toggle, N ∈ {20, 50, 100, 500}, "leaf folders only", path column, scope = selection; shared context menu.
  - **Depends on:** T2.5, T4.6
  - **Acceptance:** `test_top_files_sorted_desc_n_rows`.

- [x] **T5.5 — Extension breakdown view**
  - **Files:** C `src/dafree/gui/views/types_tab.py`.
  - **Behavior:** table (ext, category, files, size, allocated, % of scope) + bar chart; activating an extension opens Find with `ext:<x>`.
  - **Depends on:** T2.5, T5.3
  - **Acceptance:** `test_activate_extension_opens_find_with_query`.

- [x] **T5.6 — Age analysis view**
  - **Files:** C `src/dafree/gui/views/age_tab.py`.
  - **Behavior:** field selector (Created disabled with tooltip when the volume has no birth times), editable buckets (`30d,90d,1y,…`), bar chart of size and count per bucket; clicking a bucket opens Find with the matching time query; note about unreliable access times (`noatime`/`relatime`, NTFS `DisableLastAccess`).
  - **Depends on:** T2.5, T5.3
  - **Acceptance:** `test_custom_buckets_parse`, `test_bucket_click_opens_find`.

### M6 — Search and analysis

- [x] **T6.1 — Query lexer and parser (Python)**
  - **Files:** M `src/dafree/query/__init__.py`; C `src/dafree/query/{lexer.py,parser.py,compile.py}`, `docs/reference/query-language.md`, `tests/unit/test_query.py`, `tests/property/test_query_props.py`.
  - **Interface:** §2.8. AST: `And(items)`, `Or(items)`, `Not(item)`, `Term(field, op, value)`; `compile.to_filter_spec(ast) -> api.FilterSpec`.
  - **Behavior:** recursive descent; nesting ≤ 32; regex validated by compiling through `_core.validate_regex(pattern)` (PCRE2, same engine as evaluation; size limit 1 MiB; case-insensitive by default, `(?-i)` to override); durations relative to `now`; dates are local midnight; error messages are gettext msgids with spans.
  - **Depends on:** T1.5
  - **Acceptance:** `test_parse_examples` (≥ 40 cases incl. errors with exact spans), Hypothesis `test_str_parse_roundtrip`, `test_regex_size_limit_enforced`, `test_nesting_limit`.

- [x] **T6.2 — Filter evaluation and `find`**
  - **Files:** M `core/src/view/filter.cpp`, C `core/src/analysis/find.cpp`, `src/dafree/api/analysis.py` (`find`), `src/dafree/cli/commands/find.py`, `src/dafree/gui/views/find_tab.py`.
  - **Interface:** `FindResult find(const Tree&, NodeId scope, const FilterSpec&, std::optional<std::size_t> limit, const CancelToken&)` → `{matches (size desc), total, truncated}`.
  - **Behavior:** parallel over subtrees of the scope's children; evaluation order per §2.5; owner terms resolve owners lazily only for candidates that passed everything else. CLI prints paths (`--print0`) or table/json; GUI Find tab: query box, scope, results list with paging and context menu.
  - **Depends on:** T6.1, T1.15
  - **Acceptance:** Hypothesis `test_find_equals_python_filter` (random trees via `_core.testing.TreeBuilder` vs a NumPy/Python reference filter), `test_owner_term_resolves_lazily` (counting backend), CLI `test_find_size_and_ext` (syrupy), `test_find_fail_if_found_exit_5`, GUI `test_find_tab_shows_results`.

- [x] **T6.3 — Empty folders and zero-byte files**
  - **Files:** C `core/src/analysis/empty.cpp`, `src/dafree/cli/commands/empty.py`, `src/dafree/gui/views/empty_tab.py`.
  - **Interface:** `struct EmptyOptions { bool dirs = true, zero_files = true, all_levels = false; std::vector<std::string> ignore_names = {".DS_Store", "Thumbs.db", "desktop.ini"}; }; EmptyResult find_empty(const Tree&, NodeId, const EmptyOptions&);`
  - **Behavior:** a dir is empty iff its subtree has no files except ignored names and contains no `AccessDenied|Partial|Excluded|Symlink|Reparse|MountPoint` nodes; default lists topmost empty dirs only; scan roots never reported.
  - **Depends on:** T1.4
  - **Acceptance:** doctest `topmost_only`, `all_levels`, `partial_dir_not_empty`, `ds_store_only_is_empty`, `zero_byte_files_listed`; GUI `test_empty_tab_lists_dirs`.

- [x] **T6.4 — Duplicate finder core (C++)**
  - **Files:** C `core/include/dafree/dupes.hpp`, `core/src/analysis/dupes/{pipeline.cpp,hashers.cpp,sha256.cpp,reader.cpp}`, `core/tests/test_dupes.cpp`, M `bindings/src/dupes_bind.cpp`.
  - **Interface:** §2.12 plus `class DupJob { public: DupProgress progress() const; bool wait(std::chrono::milliseconds); DupReport take_result(); void cancel(); };` `DupJob start_find_duplicates(std::shared_ptr<const Tree>, NodeId scope, DupOptions, std::shared_ptr<ContentReader> reader);` `ContentReader` interface with `LocalReader` and test `MemReader`. `std::array<std::uint8_t,32> hash_file(std::string_view path, HashAlgo)` exported for move verification.
  - **Behavior:** §2.12 pipeline; SHA-256 implementation verified against NIST CAVP short/long message vectors; BLAKE3 against official test vectors.
  - **Depends on:** T1.4
  - **Acceptance:** doctest `sha256_nist_vectors`, `blake3_official_vectors`, `xxh3_reference_vectors`, `groups_equal_content_oracle` (random MemReader sets incl. same size different content and same head/tail different middle), `changed_file_skipped`, `cancel_stops_within_200ms`, `verify_bytes_splits_collision` (test-only weak hasher); Python `test_hardlinks_reported_separately` (real FS).

- [x] **T6.5 — Duplicates CLI and GUI, auto-select**
  - **Files:** C `src/dafree/api/dupes.py` (`auto_select`), `src/dafree/cli/commands/dupes.py`, `src/dafree/gui/views/dupes_tab.py`, `tests/property/test_auto_select.py`.
  - **Behavior:** CLI prints groups with wasted size (`--format json` supported), `--fail-if-found` → 5. GUI: options (min size, algorithm, scope, query, verify), staged progress, grouped results (expandable, sorted by wasted space), auto-select rule dropdown, checkboxes, "Delete selected (to Trash)" → T8 delete plan with `verify_bytes` forced for the selected groups first ("Verifying…" state). The UI disables the last unchecked file of a group.
  - **Depends on:** T6.4, T4.6 (delete button enabled after T8.2)
  - **Acceptance:** Hypothesis `test_auto_select_never_selects_all`; CLI `test_dupes_small_fixture` (syrupy); GUI `test_auto_select_oldest_keeps_one_per_group`, `test_cannot_check_every_member`.

### M7 — Snapshots and comparison

- [x] **T7.1 — Snapshot writer/reader (C++)**
  - **Files:** C `core/include/dafree/snapshot.hpp`, `core/src/io/{snapshot.cpp,crc32c.cpp}`, `core/tests/test_snapshot.cpp`, `docs/reference/snapshot-format.md`, M `bindings/src/io_bind.cpp`.
  - **Interface:** `void save_snapshot(const Tree&, std::string_view path)` (temp file + rename), `Tree load_snapshot(std::string_view path)`, `SnapshotHeader read_snapshot_header(std::string_view path)`; exceptions `NotASnapshot`, `UnsupportedVersion`, `CorruptSnapshot`.
  - **Behavior:** §2.13; header JSON written/read with a tiny in-house JSON emitter/parser limited to the header schema (no third-party JSON dependency in C++).
  - **Depends on:** T1.3
  - **Acceptance:** doctest `roundtrip_identical` (random trees, 200 seeds), `truncated_is_corrupt`, `bad_crc_is_corrupt`, `wrong_magic`, `future_major_version`; benchmark `BM_SaveLoad1M` (≤ 1.5 s each, file ≤ 25 MB); fuzz target `fuzz_snapshot_reader`.

- [x] **T7.2 — Snapshot CLI and GUI**
  - **Files:** C `src/dafree/cli/commands/snapshot.py`, M `commands/scan.py` (`--save`), M `main_window.py` (Save/Open actions), M `widgets/volume_list.py` (snapshots section).
  - **Behavior:** opening a snapshot creates a read-only scan tab (disk actions disabled with tooltip "Snapshot — rescan to act on files"). `snapshot info` prints date, host, roots, node count, totals.
  - **Depends on:** T7.1, T4.6
  - **Acceptance:** CLI `test_snapshot_save_and_info`; GUI `test_open_snapshot_disables_delete`.

- [x] **T7.3 — Diff (C++)**
  - **Files:** C `core/include/dafree/diff.hpp`, `core/src/analysis/diff.cpp`, `core/tests/test_diff.cpp`.
  - **Interface:** `struct DiffOptions { std::optional<std::uint16_t> max_depth; bool prune_unchanged = true; std::uint64_t min_abs_delta = 0; }; enum class DiffStatus { Added, Removed, Grown, Shrunk, Unchanged }; class DiffTree; class DiffView /* rows(start,count), expand, collapse, set_sort, set_status_filter */; DiffTree diff(const Tree& old, const Tree& now, const DiffOptions&);`
  - **Behavior:** §2.13.
  - **Depends on:** T7.1, T4.1
  - **Acceptance:** doctest `identical_all_unchanged`, `child_deltas_sum_to_parent` (random), `added_removed_detected`, `case_insensitive_for_windows_meta`.

- [x] **T7.4 — Compare view and `diff` CLI**
  - **Files:** C `src/dafree/cli/commands/diff.py`, `src/dafree/gui/models/diff_model.py`, `src/dafree/gui/views/compare_tab.py`.
  - **Behavior:** pick old (snapshot) and new (snapshot or current scan); tree table columns Name, Old size, New size, Δ size (sign + arrow + colour, never colour alone), Δ %, Status; filters by status and minimum delta; sortable. CLI table/json/csv with `--only`.
  - **Depends on:** T7.3, T4.5
  - **Acceptance:** CLI `test_diff_grown_only` (syrupy); GUI `test_compare_shows_signed_deltas`, `test_status_filter`.

### M8 — Actions and safety rails

- [x] **T8.1 — Protected paths and plan building (Python)**
  - **D-0092:** Retain file and anchor identities using read-only native no-follow capture at plan time. The execution tasks must revalidate those identities through the no-follow native operations.
  - **Files:** C `src/dafree/actions/{__init__.py,plan.py,protect.py}`, `tests/unit/test_plans.py`.
  - **Interface:** §2.15 (`plan_delete`, `plan_move`), `class ProtectedPaths: @classmethod def system_default(cls) -> "ProtectedPaths"; def with_extra(self, paths: Iterable[Path]) -> "ProtectedPaths"; def check(self, p: Path) -> BlockReason | None`.
  - **Behavior:** rules 1, 2, 5, 6 of §2.15; plan registry with expiry (injectable clock).
  - **Depends on:** T1.13, T7.1 (native snapshot provenance)
  - **Acceptance:** `test_volume_root_blocked`, `test_home_dir_blocked`, `test_system_dirs_blocked_per_os` (table per OS), `test_ancestor_dedup`, `test_outside_scan_roots_blocked`, `test_snapshot_tree_cannot_plan`, `test_token_single_use`, `test_token_expires`.

- [x] **T8.2 — Delete execution (trash/permanent) with dry-run**
  - **Files:** C `src/dafree/actions/delete.py`, `core/src/platform/posix/remove_tree.cpp`, `core/src/platform/windows/remove_tree_win.cpp`, `core/tests/test_remove_tree.cpp`, `tests/integration/test_delete.py`.
  - **Interface:** `execute_delete` (§2.15). Native `RemoveOptions` retains the expected scan-anchor and entry identities and the dry-run flag. `RemoveReport` carries counts, failures, skipped mounts, and any removed subtrees from an incomplete operation.
  - **Behavior:** rules 3, 4, 6, 7, 8 of §2.15.
  - **Depends on:** T8.1
  - **Acceptance (3 OSes):** `test_symlink_to_outside_dir_deletes_link_only` (target files' hashes unchanged), `test_junction_deleted_target_survives` (Windows), `test_dir_containing_symlink_not_followed`, `test_changed_since_scan_skipped`, `test_dry_run_changes_nothing` (full fixture hash before/after), `test_trash_moves_file` (Linux: `XDG_DATA_HOME` pointed at a temp dir; macOS: test-owned home Trash, Windows: test-owned Recycle Bin directory and recovery record), `test_permanent_requires_permanent_mode`, `test_mount_inside_dir_not_crossed` (Linux, `needs_mounts`), `test_tree_reaggregated_after_delete`; doctest `remove_tree_does_not_follow_symlinks`.

- [x] **T8.3 — Move**
  - **Files:** C `src/dafree/actions/move.py`, `tests/integration/test_move.py`.
  - **Behavior:** rule 9 of §2.15. Copy into a temporary directory on the destination volume and recreate supported links without entering them. Use the native removal guard to check source identities and timestamps again. Discard the temporary copy before publication on failure. Report any verified destination that remains after incomplete source removal.
  - **D-0105:** Copy and verify POSIX extended attributes. Refuse cross-volume Windows moves with named data streams or unverifiable stream information.
  - **Depends on:** T8.1, T8.2
  - **Acceptance:** `test_move_same_volume_renames`, `test_move_cross_volume_copies_and_verifies` (Linux tmpfs with `needs_mounts`; macOS and Windows native fixtures exercise the same verified copy and removal path in test-owned directories), `test_move_conflict_skipped_without_overwrite`, `test_move_dry_run_noop`, `test_move_symlink_recreated_not_followed`.

- [x] **T8.4 — CLI `delete` and `mv`**
  - **Files:** C `src/dafree/cli/commands/{delete.py,mv.py}`, `tests/cli/test_delete_mv.py`.
  - **Behavior:** scans the given paths first (fast, no owner) to build a tree (scan root = `--scan-root` or each path's parent), creates the plan, prints it (items, total size, blocked items with reasons). Without `--yes`: on a TTY the user must type the number of items; non-TTY without `--yes` → exit 2 ("refusing to delete without --yes in non-interactive mode"). `--permanent` additionally requires typing `PERMANENT` (TTY) or `--yes --permanent` (non-TTY). Exit 10 if anything was blocked or skipped.
  - **Depends on:** T8.2, T8.3, T2.1
  - **Acceptance:** `test_delete_non_tty_without_yes_exit_2`, `test_delete_dry_run_prints_plan`, `test_delete_yes_trashes`, `test_delete_blocked_exit_10`, `test_mv_dry_run`.

- [x] **T8.5 — GUI actions: context menu, reveal, open, copy path, properties, delete/move dialogs**
  - **Files:** C `src/dafree/actions/shell.py`, `src/dafree/gui/widgets/context_menu.py`, `src/dafree/gui/dialogs/{delete_dialog.py,move_dialog.py}`, `tests/gui/test_actions_gui.py`.
  - **Interface:** `reveal(path: Path) -> None` (Windows `explorer /select,<path>`; macOS `open -R <path>`; Linux D-Bus `org.freedesktop.FileManager1.ShowItems` via `QDBusInterface`, fallback `xdg-open <parent>`), `open_path(path)` (`QDesktopServices.openUrl`), `copy_path(paths)` (clipboard, newline-separated), `show_properties(path, parent) -> None` (native on Windows via `_core.platform.show_properties`, else in-app dialog T4.13).
  - **Behavior:** context menu on tree rows, treemap, Top-N, Find, Duplicates, Empty: Open, Reveal in Explorer/Finder/File Manager (label per OS), Copy path, Copy name, Properties, Scan this folder, Move to…, Delete (to Trash), Delete permanently…. Multi-select. Delete dialog: up to 20 items + "and N more", totals, blocked items with reasons, mode radio (Trash default; Permanent requires ticking "I understand this cannot be undone" and changes the button label), "Dry run" checkbox; the permanent-delete button is never the default button (Enter does not confirm). After execution: report dialog; tree updates in place.
  - **Depends on:** T8.2, T8.3, T4.5
  - **Acceptance:** `test_delete_dialog_defaults_to_trash`, `test_permanent_requires_checkbox`, `test_enter_does_not_confirm_permanent`, `test_blocked_items_listed_with_reason`, `test_reveal_invokes_platform_command` (monkeypatched `subprocess.Popen`/D-Bus).

- [x] **T8.6 — Refresh selected folder in place**
  - **Files:** M `core/src/model/replace.cpp`, `src/dafree/gui/controllers/scan_controller.py` (`refresh(node)`).
  - **Interface:** `Tree::replace_subtree(at, fresh, fresh_root)` (§2.3); returns a node-id remapping used to restore expansion/selection by path.
  - **Depends on:** T1.4, T4.4
  - **Acceptance:** doctest `replace_subtree_preserves_invariants` (random); GUI `test_refresh_keeps_expanded_paths`.

### M9 — Reporting, automation, network shares

- [x] **T9.1 — HTML report**
  - **Files:** C `src/dafree/report/{html.py,svg.py,templates/report.html}`, `tests/unit/test_report_html.py`, `tests/gui/test_report_offline.py`.
  - **Interface:** `def write_html(path: Path, tree: TreeHandle, scope: int, opts: HtmlOptions) -> None`; `HtmlOptions(top_n=20, depth=2, include_treemap=True, include_charts=True, title: str | None = None, locale: str | None = None)`.
  - **Behavior:** §2.16; `string.Template`-based single template (no Jinja dependency); all user data through `html.escape(quote=True)`; inline SVG charts and treemap (≤ 2,000 rects from `treemap_layout`, 1200×700); `<html lang dir>` from locale; print CSS; no external URLs.
  - **Depends on:** T5.1, T2.5, T0.7
  - **Acceptance:** `test_html_escapes_malicious_names` (POSIX fixture file `<img src=x onerror=alert(1)>.txt`; Windows uses a MockBackend name containing `<script>`), `test_html_has_no_external_resources` (no `src=`/`href=` with a scheme), `test_html_well_formed` (document parses with `html.parser` without unclosed tags), `test_svg_fragments_render` (each inline SVG is valid for `QSvgRenderer(QByteArray(svg)).isValid()`). A browser rendering check (Chrome, Firefox, Safari/Edge) of a sample report is a manual item in the release checklist, because PySide6-Essentials has no web engine.

- [x] **T9.2 — PDF report**
  - **Files:** C `src/dafree/report/pdf.py`, `tests/gui/test_report_pdf.py`.
  - **Interface:** `def write_pdf(path: Path, tree: TreeHandle, scope: int, opts: PdfOptions) -> None`; `PdfOptions(paper: Literal["A4","Letter"]="A4", top_n=20, include_charts=True, locale=None)`.
  - **Behavior:** ensures a `QGuiApplication` exists (creates one with `-platform offscreen` if called from the CLI); builds a `QTextDocument` (HTML subset: tables, headings) for text sections and paints bar charts with `QPainter` onto `QPdfWriter` pages; RTL documents set `QTextOption.RightToLeft`. If PySide6 is missing: `ReportUnavailable("PDF export needs the GUI extra: pip install 'disk-analyzer-free[gui]'")`.
  - **Depends on:** T9.1
  - **Acceptance:** `test_pdf_generated_and_text_extractable` (pypdf extracts the top folder name), `test_pdf_arabic_text_extractable` (Arabic folder name present in extracted text), `test_pdf_without_pyside_raises_clear_error` (import blocked via `sys.modules` patch).

- [x] **T9.3 — Export dialog and `export` CLI**
  - **Files:** C `src/dafree/gui/dialogs/export_dialog.py`, `src/dafree/cli/commands/export.py`.
  - **Behavior:** format (CSV/JSON/HTML/PDF), scope (whole scan / selection), depth, include files, Excel-compatible CSV, save-as dialog, progress for large exports via `TaskRunner`, "Open file" button afterwards.
  - **Depends on:** T9.1, T9.2, T2.3, T2.4
  - **Acceptance:** CLI `test_export_each_format_creates_valid_file`; GUI `test_export_dialog_passes_options`.

- [x] **T9.4 — Schedule spec, cron, alerts**
  - **Files:** C `src/dafree/schedule/{spec.py,cron.py,alerts.py}`, `tests/unit/test_cron.py`, `tests/unit/test_alerts.py`.
  - **Interface:** §2.17; `class CronSet: def next_runs(self, after: datetime, n: int) -> list[datetime]; def expand(self) -> list[tuple[int,int,int,int,int]]`; `def parse_cron(text: str) -> CronSet` (raises `CronError` with position); `def evaluate(rules: Sequence[AlertRule], tree: TreeHandle, prev: TreeHandle | None, vol: VolumeInfo | None) -> list[AlertHit]`.
  - **Behavior:** cron supports `*`, `a-b`, `a,b`, `*/n`, `a-b/n`, names, dow 0–7; growth rules compare with the newest snapshot in `snapshot_dir`.
  - **Depends on:** T7.1
  - **Acceptance:** `test_cron_table` (≥ 25 cases incl. invalid), Hypothesis `test_next_runs_match_bruteforce` (2-week minute scan), `test_alert_total_above`, `test_alert_growth_pct_with_prev`, `test_alert_free_below`.

- [x] **T9.5 — OS scheduler backends and notifications**
  - **Files:** C `src/dafree/schedule/{backends/windows.py,backends/launchd.py,backends/systemd.py,backends/crontab.py,notify.py,runner.py}`, `tests/unit/test_scheduler_backends.py`, `tests/integration/test_scheduler_os.py`.
  - **Behavior:** Windows: Task Scheduler XML (UTF-16 LE with BOM) → `schtasks /Create /TN "DiskAnalyzerFree\<name>" /XML <file> /F`; run level `LeastPrivilege` (or `HighestAvailable` with `elevated`). macOS: plist with `ProgramArguments` + `StartCalendarInterval` array → `launchctl bootstrap gui/<uid> <plist>`. Linux: systemd user `.service` + `.timer` (`OnCalendar=` lines from the expanded cron, ≤ 100) → `systemctl --user daemon-reload && systemctl --user enable --now`; if `systemctl --user` is unavailable → crontab line tagged `# dafree:<name>`. The executable recorded is the frozen `dafree` path when frozen, else `[sys.executable, "-m", "dafree"]`. All subprocesses via injectable `CommandRunner`. Notifications per §2.17.
  - **Depends on:** T9.4
  - **Acceptance:** `test_windows_xml_snapshot`, `test_launchd_plist_snapshot`, `test_systemd_units_snapshot`, `test_crontab_add_remove_idempotent` (fake runner); integration `test_install_list_remove_roundtrip` per OS (`needs_scheduler`; on the Linux runner the test asserts which backend was selected — systemd user if a user bus exists, otherwise crontab — and that it works).

- [x] **T9.6 — `schedule` CLI and runner**
  - **Files:** C `src/dafree/cli/commands/schedule.py`, `tests/cli/test_schedule.py`.
  - **Behavior:** `schedule add --name N --cron "0 3 * * 0" --target PATH... --report html:~/reports/{name}-{date}.html --snapshot-dir DIR --keep 10 --alert "total>500GB" --alert "growth>10%" --notify desktop|webhook=URL|none [--elevated]`; `list` (table/json incl. installed state); `remove N`; `run N`: scan → snapshot (rotate) → reports → alerts → notify; exit 3 if any alert fired.
  - **Depends on:** T9.5, T9.3
  - **Acceptance:** `test_run_writes_reports_and_snapshot`, `test_run_alert_exit_3`, `test_snapshot_rotation_keeps_n`, `test_add_invalid_cron_exit_2`.

- [x] **T9.7 — Scheduled scans UI**
  - **Files:** C `src/dafree/gui/dialogs/schedules_dialog.py` (also embedded as a Settings page).
  - **Behavior:** list/create/edit/delete/run-now schedules using the same library; cron field shows the next 3 run times live.
  - **Depends on:** T9.6, T4.10
  - **Acceptance:** `test_schedule_form_validates_cron_and_previews_next_runs`.

- [x] **T9.8 — Network shares**
  - **Files:** M `core/src/platform/*/volume*.cpp`, M `core/src/scan/engine.cpp`, M `scan_dialog.py`, C `tests/integration/test_network.py`.
  - **Behavior:** UNC paths and mapped drives accepted on Windows; network volumes listed in the sidebar (Windows mapped drives via `GetLogicalDriveStringsW` + `GetDriveTypeW`; POSIX via mount table + fs type). Network FS: default 16 threads, `kAllocUnreliable` on all nodes, MFT never attempted, per-directory latency tracked (summary lists the 10 slowest dirs). Disconnects produce `Io` issues; scan continues. On Linux SMB/CIFS mounts without `serverino`, inode numbers may collide ⇒ hard-link dedup disabled with `Notice::HardlinkDedupDisabled`.
  - **Depends on:** T1.12
  - **Acceptance:** doctest `network_fs_detection_table` (pure function over fs type strings/magic numbers); `test_unc_verbatim_conversion` (pure); Linux integration `test_scan_samba_share` (`needs_smb`: CI starts `smbd` from the Ubuntu `samba` package on localhost and mounts with `sudo mount -t cifs`; samba is a test-time tool only, not distributed).

### M10 — Packaging, portable mode, polish, release v1.0

- [x] **T10.1 — Wheels (pip distribution)**
  - **Files:** M `pyproject.toml` (`[tool.cibuildwheel]`: `build = "cp312-*"` (abi3), `skip = "*-musllinux_* *-win32 *-manylinux_i686"`, `test-extras = ["dev"]`, `test-command = "pytest {project}/tests/unit {project}/tests/integration -m 'not slow and not gui' -q"`, `linux.manylinux-x86_64-image = "manylinux_2_28"`, `macos.archs = ["arm64", "x86_64"]`, `macos.environment = {MACOSX_DEPLOYMENT_TARGET="13.0"}`, `windows.archs = ["AMD64", "ARM64"]` (ARM64 tests skipped when cross-compiling)).
  - **Behavior:** sdist includes `core/`, `bindings/`, `cmake/`, `src/`, locales; wheels contain compiled `.mo` files and `_core` abi3 module. Optional publishing to PyPI via trusted publishing when the repository variable `PUBLISH_PYPI=true` (§7.4).
  - **Depends on:** M2
  - **Acceptance:** release dry run produces wheels for linux x86_64/aarch64, macOS arm64/x86_64, Windows AMD64/ARM64 and an sdist; `test_sdist_builds_from_scratch` (CI job builds a wheel from the sdist in a clean venv).

- [x] **T10.2 — Portable mode**
  - **Files:** M `src/dafree/paths.py`, C `packaging/windows/portable.txt`, `tests/unit/test_paths.py`.
  - **Interface:** `@dataclass(frozen=True) class AppPaths: config: Path; data: Path; logs: Path; snapshots: Path; portable: bool`; `def detect(exe: Path | None = None, *, cli_flag: bool = False, env: Mapping[str, str] = os.environ) -> AppPaths`.
  - **Behavior:** portable iff `--portable` OR `portable.txt` beside the executable (frozen builds: `Path(sys.executable).parent`) OR `DAFREE_PORTABLE=1`. Then all dirs live under `<exe_dir>/data/`; Qt settings are not used (we never call `QSettings`), so nothing goes to the registry/plist. If `<exe_dir>` is not writable → warning dialog/stderr and normal mode for this session. Portable ZIPs contain `portable.txt`. macOS app bundles do not support portable mode (documented).
  - **Depends on:** T2.7
  - **Acceptance:** `test_detect_portable_by_marker`, `test_detect_portable_by_flag`, `test_unwritable_dir_falls_back` (POSIX chmod; Windows ACL); nightly Windows e2e `test_portable_zip_writes_nothing_to_appdata` (diff of `%APPDATA%`/`%LOCALAPPDATA%` listings before/after a `--self-test` run).

- [x] **T10.3 — Frozen builds and installers**
  - **D-0126:** Share the frozen runtime between launchers, verify the installed
    size and real CLI/GUI behavior, and restrict signing to configured release tags.
  - **Files:** C `packaging/pyinstaller/dafree.spec`, `packaging/windows/{wix/Product.wxs,inno/setup.iss,version_info.txt}`, `packaging/linux/{nfpm.yaml,disk-analyzer-free.desktop,io.github.OWNER.diskanalyzerfree.metainfo.xml,AppRun}`, `packaging/macos/{entitlements.plist,Info.plist.in}`, `tools/dist/*.py`.
  - **Behavior:** PyInstaller **onedir**, one `COLLECT` with two `EXE`s:
    `DiskAnalyzerFree` (windowed) and `dafree` (console). Exclude unused Qt
    modules, retaining QtCore, QtGui, QtWidgets, QtSvg, QtDBus (Linux), QtNetwork
    (QLocalSocket) and QtPrintSupport as needed. Limit plugins to platforms,
    imageformats/svg, styles, iconengines/svg and platformthemes on Linux.
    Target ≤ 90 MB installed. Keep Qt shared libraries as separate files for
    LGPL relinking. Windows uses WiX v5 (`wix build`) for an MSI with a
    per-user default and `ALLUSERS=2` support, Inno Setup 6 for the EXE with
    an optional “Add dafree to PATH” task, and a portable ZIP. Linux builds
    on `ubuntu-22.04` for x86_64 (glibc 2.35) and `ubuntu-24.04-arm` for
    aarch64 (glibc 2.39). Share the Python archive and filter ICU data for the
    shipped locales. Produce an AppImage with appimagetool, deb and rpm with
    nfpm, and a tar.gz archive. Native packages declare system dependencies
    including XCB/XKB, EGL, Fontconfig and D-Bus, and link
    `/usr/bin/dafree` to the CLI. macOS uses a `.app` BUNDLE with
    `CFBundleIdentifier`, hardened runtime, `codesign --deep` and
    `notarytool` when secrets exist, a `.dmg` via `hdiutil` and a zipped
    `.app`. The CLI is at `Contents/MacOS/dafree`. The “Install command-line
    tool” menu item asks for confirmation and uses an `osascript` administrator
    prompt to create `/usr/local/bin/dafree` without replacing an existing
    destination.
  - **Depends on:** M4–M9
  - **Acceptance:** release dry run produces every artifact in §7.4; `test_frozen_selftest` passes on each OS against the built bundle; `deb` installs in an `ubuntu:24.04` container and `dafree --version` works; bundle size check (`tools/dist/check_size.py`, ≤ 90 MB installed GUI).

- [ ] **T10.4 — Accessibility pass**
  - **Files:** various GUI modules; C `tests/gui/test_accessibility.py`.
  - **Behavior:** every interactive widget has an accessible name (and description where useful) and is reachable by Tab with a visible focus indicator; dialogs set initial focus and restore it on close; custom widgets implement `QAccessibleInterface`; text contrast ≥ 4.5:1 in both palettes (checked by computing WCAG contrast from `QPalette` roles); honours the OS "reduce motion" (no animations used except progress); UI scale 200% (`QT_SCALE_FACTOR=2`) keeps dialogs usable without clipping.
  - **Depends on:** M4–M8 UI tasks
  - **Acceptance:** `test_all_actions_have_text_and_accessible_name` (walks every widget/QAction in the main window and dialogs), `test_palette_contrast_ratios`, `test_tab_order_reaches_all_controls_in_dialogs`, `test_keyboard_only_scan_find_delete_dry_run` (pytest-qt `qtbot.keyClick` only), `test_ui_scale_200_no_clipping` (widgets' `sizeHint` fits inside dialog geometry).

- [ ] **T10.5 — Performance pass**
  - **Files:** as needed; C `docs/architecture/performance.md`, `tests/perf/targets.toml`.
  - **Behavior:** measure every §10 target on CI runners (nightly) and on the documented reference machine; fix regressions; record results.
  - **Depends on:** M1–M9
  - **Acceptance:** nightly `perf` job passes all thresholds in `tests/perf/targets.toml`.

- [ ] **T10.6 — Documentation completion**
  - **Files:** `docs/**`, `README.md`.
  - **Behavior:** §8.8 plan complete; screenshots generated by `tools/screenshots.py` (offscreen Qt rendering of each tab with a fixture scan, light and dark) into `docs/images/`.
  - **Depends on:** all UI tasks
  - **Acceptance:** `mkdocs build --strict` and link check pass; every CLI command documented (mkdocs-click); every GUI tab has a page with a screenshot.

- [ ] **T10.7 — Release v1.0.0**
  - **Files:** `CHANGELOG.md`, version bump via `python tools/bump.py 1.0.0` (updates `pyproject.toml`; C++ version comes from it).
  - **Behavior:** §8.5 release steps; tag `v1.0.0`; pin third-party GitHub Actions to commit SHAs before tagging.
  - **Depends on:** T10.1–T10.6 and §12
  - **Acceptance:** release workflow green; GitHub Release contains all artifacts + `SHA256SUMS.txt`; smoke job runs `dafree --version`, `dafree scan <fixture> --format json` and the GUI `--self-test` from the packaged artifacts on all three OSes.

### M11 — SSH/SFTP remote scanning (post-1.0)

- [ ] **T11.1 — SFTP backend (C++, libssh2)**
  - **Files:** C `core/src/remote/{sftp_backend.cpp,known_hosts.cpp,auth.cpp}`, `core/include/dafree/remote.hpp`, M `cmake/Dependencies.cmake` (libssh2 BSD-3; OpenSSL 3 Apache-2.0 on Linux/macOS, WinCNG on Windows).
  - **Interface:** `std::shared_ptr<FsBackend> make_sftp_backend(const SftpUrl&, const AuthMethod&, const KnownHostsPolicy&)`; `AuthMethod = Agent | KeyFile{path, passphrase}`; `KnownHostsPolicy{path, accept_new: bool}`.
  - **Behavior:** pool of 8 sessions/channels (one per worker); `read_dir` via `libssh2_sftp_readdir_ex` attrs (size, uid/gid, mtime, atime, permissions); `alloc = size` with `kAllocUnreliable`; hard links undetectable (SFTP v3 has no inode) ⇒ dedup disabled with notice; symlinks never followed; host key must match known_hosts (unknown ⇒ error unless `accept_new`, GUI shows fingerprint and asks).
  - **Depends on:** v1.0
  - **Acceptance:** CI integration against an OpenSSH server container: `test_sftp_scan_matches_local_scan_of_same_fixture`, `test_unknown_host_key_rejected`, `test_auth_failure_clean_error`.

- [ ] **T11.2 — SFTP in CLI and GUI**
  - **Files:** M `cli/commands/scan.py` (`sftp://user@host:port/path` targets), C `src/dafree/gui/dialogs/connect_dialog.py`.
  - **Depends on:** T11.1
  - **Acceptance:** `test_scan_sftp_url_parses`; GUI `test_connect_dialog_requires_fingerprint_confirmation`.

---

## 6. Testing strategy

### 6.1 Test layers

| Layer                                  | Tooling                                                                  | Location                                                  | Runs in                                                         |
| -------------------------------------- | ------------------------------------------------------------------------ | --------------------------------------------------------- | --------------------------------------------------------------- |
| C++ unit tests                         | doctest via `ctest`                                                      | `core/tests/`                                             | `ci.yml` cpp matrix (3 OSes)                                    |
| C++ sanitizers                         | ASan + UBSan (clang, Linux), TSan (scanner/dupes/view tests)             | same tests + Python suite under ASan                      | `ci.yml` sanitizers job                                         |
| C++ static analysis                    | clang-tidy (Linux), MSVC `/analyze` (Windows, nightly)                   | `core/`, `bindings/`                                      | `ci.yml` cpp (Linux), `nightly.yml`                             |
| C++ benchmarks                         | Google Benchmark JSON                                                    | `core/bench/`                                             | `ci.yml` bench (PR vs base), `nightly.yml` absolute             |
| Fuzzing                                | libFuzzer + ASan/UBSan                                                   | `core/fuzz/` (mft_record, runlist, snapshot_reader, glob) | `nightly.yml` (300 s/target)                                    |
| Python unit                            | pytest                                                                   | `tests/unit/`                                             | `ci.yml` python matrix                                          |
| Python property                        | Hypothesis (`max_examples=1000` in CI profile, 10,000 nightly)           | `tests/property/`                                         | `ci.yml`, `nightly.yml`                                         |
| Integration (real FS through bindings) | pytest + `tests/testkit` fixtures + oracle                               | `tests/integration/`                                      | `ci.yml` python matrix (3 OSes)                                 |
| CLI                                    | click `CliRunner` + subprocess, syrupy snapshots, jsonschema             | `tests/cli/`                                              | `ci.yml` python matrix                                          |
| GUI                                    | pytest-qt, `QT_QPA_PLATFORM=offscreen`, `QAbstractItemModelTester`       | `tests/gui/`                                              | `ci.yml` python matrix (3 OSes)                                 |
| Accessibility                          | pytest-qt checks on `QAccessible` interfaces, names, tab order, contrast | `tests/gui/test_accessibility.py`                         | `ci.yml`                                                        |
| Frozen-app e2e                         | `--self-test` against PyInstaller bundle                                 | `tests/e2e/`                                              | `ci.yml` (Linux), `release.yml` + `nightly.yml` (all OSes)      |
| Performance & memory                   | pytest perf markers + C++ counting allocator                             | `tests/perf/`, `core/tests/test_memory.cpp`               | `ci.yml` (memory, scroll on Linux), `nightly.yml` (all targets) |
| Wheel tests                            | cibuildwheel `test-command` inside each built wheel                      | `tests/unit`, `tests/integration` subset                  | `ci.yml` wheels, `release.yml`                                  |

Rules: **no retries** for flaky tests (fix the cause); env-gated tests must be enabled in CI (`DAFREE_REQUIRE_ALL_CAPS=1`, `DAFREE_REQUIRE_GUI=1`, `DAFREE_TEST_MOUNTS=1` on Linux, `DAFREE_TEST_SCHEDULER=1`, `DAFREE_TEST_SMB=1` on the Linux leg), so a silent skip in CI is impossible.

### 6.2 Fixture catalogue (generated at test time; only golden MFT records are committed)

| Preset                   | Contents                                                                                                               | Purpose                                      |
| ------------------------ | ---------------------------------------------------------------------------------------------------------------------- | -------------------------------------------- |
| `small_mixed`            | ~60 entries, 4 levels, 0 B–5 MB files, hidden and read-only files                                                      | CLI snapshots, GUI tests                     |
| `unicode_zoo`            | Arabic, CJK, emoji, combining marks, NFC/NFD twins (Linux), spaces, leading dash, 255-byte name, invalid UTF-8 (Linux) | path round-trip, display, export escaping    |
| `symlink_loop`           | `a/b/link → ../..`, `self → .`, dangling link, link to file, link to dir outside fixture                               | loop safety, follow/no-follow, delete safety |
| `hardlinks`              | 10 MB file with 3 links across dirs; 1 KB file with 2 links in the same dir                                            | dedup counting, duplicates stage 0           |
| `deep(300)`              | 300 nested dirs                                                                                                        | no recursion limits, long paths              |
| `long_paths`             | path ≥ 400 chars (Windows) / ≥ 4,200 bytes (Linux)                                                                     | verbatim paths, `openat` walking             |
| `wide(100_000)`          | 100k files in one dir                                                                                                  | huge folders, view expand                    |
| `sparse_big`             | 1 GiB sparse file with 4 KiB written at 512 MiB                                                                        | size vs allocated                            |
| `permission_denied`      | unreadable dir with files; unreadable single file                                                                      | issue reporting, totals continue             |
| `mounts` (Linux)         | tmpfs mounted inside the fixture                                                                                       | mount boundary, delete/move not crossing     |
| `dupes_mix`              | identical files, same size different content, same head+tail different middle, zero-byte files, hard links             | duplicate pipeline                           |
| `ci_500k` / `1m` / `10m` | generated by `tools/gen_fixtures.py`                                                                                   | benchmarks                                   |

Integration tests assert against the **oracle** computed from the spec; `small_mixed` additionally has a hand-verified expected table to catch oracle bugs. C++ unit tests use their own tiny temp-dir builders or the MockBackend; C++ never depends on the Python testkit.

### 6.3 Cross-checks

- Walk vs MFT on the same NTFS subtree (Windows CI): identical names, sizes, counts, hard-link classification; resident-file allocated-size relation asserted.
- `load(save(tree))` identical (property, C++ and Python).
- CLI JSON vs API values (`test_cli_json_matches_api`).
- GUI and CLI analysis data come from the same C++ functions (asserted by tests that call both paths on one tree).
- Python reference implementations (NumPy over `Tree.arrays()`) vs C++ for aggregation, top-N, ext/age stats and find on random trees (Hypothesis).

### 6.4 Property-based tests (minimum set)

| Property                                                                             | Where                                                |
| ------------------------------------------------------------------------------------ | ---------------------------------------------------- |
| SegVector ≡ std::vector under random ops                                             | doctest (seeded)                                     |
| Random builds keep `parent < child` and contiguity                                   | doctest + Hypothesis via `_core.testing.TreeBuilder` |
| Aggregation equals recursive/NumPy oracle; `mark_deleted` equals full re-aggregation | doctest + Hypothesis                                 |
| `TreeView` rows ≡ naive flatten+sort under random expand/collapse/sort               | Hypothesis (Python oracle)                           |
| Query `parse(str(q)) == q`; `find` ≡ Python filter                                   | Hypothesis                                           |
| Units `parse(format(x))` within rounding                                             | doctest                                              |
| Treemap nesting, non-overlap, area proportionality                                   | doctest                                              |
| Snapshot round-trip                                                                  | doctest + Hypothesis                                 |
| Diff: identical ⇒ unchanged; child deltas sum to parent                              | doctest                                              |
| Duplicates ≡ content-equality oracle; auto-select never selects all                  | doctest + Hypothesis                                 |
| Run-list encode/decode; random MFT index invariants                                  | doctest                                              |
| Cron next runs ≡ brute force                                                         | Hypothesis                                           |

### 6.5 Benchmarks and regression thresholds

| Benchmark                                   | Kind                     | Threshold                                                            |
| ------------------------------------------- | ------------------------ | -------------------------------------------------------------------- |
| `BM_Aggregate/10000000`                     | Google Benchmark         | +15% vs base; absolute < 120 ms (nightly)                            |
| `BM_Expand100kChildren`, `BM_RowsWindow10M` | Google Benchmark         | +15% vs base; absolute 150 ms / 2 ms                                 |
| `BM_Layout50k`, `BM_Render1920x1080Cushion` | Google Benchmark         | +15%; absolute 100 ms / 60 ms                                        |
| `BM_MftParse1M` (synthetic buffer)          | Google Benchmark         | +15%; absolute 1.0 s                                                 |
| `BM_SaveLoad1M`                             | Google Benchmark         | +15%; absolute 1.5 s each                                            |
| `dafree scan ci_500k` wall time (warm)      | `tools/bench_compare.py` | +15% vs base (interleaved, median of 5, same runner)                 |
| `dafree scan ci_500k` peak RSS              | `tools/bench_compare.py` | +10% vs base; absolute ≤ 120 MB (includes Python interpreter ~25 MB) |
| GUI scroll 10M rows                         | pytest perf              | median ≤ 16.7 ms, p95 ≤ 33 ms (CI runner)                            |

Base and head are built and run in the **same job on the same runner**, interleaved. Absolute thresholds are checked only nightly (`tests/perf/targets.toml`).

### 6.6 Fuzzing

Targets `fuzz_mft_record`, `fuzz_runlist`, `fuzz_snapshot_reader`, `fuzz_glob`; nightly 300 s each with `-rss_limit_mb=2048 -timeout=10`; corpus cached between runs; crashes uploaded as artifacts and an issue opened automatically; every crash becomes a doctest regression case.

### 6.7 Coverage targets (line coverage)

| Component                                                                                           | Tool                                                                                                                                            | Target |
| --------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------- | ------ |
| C++ `model`, `scan`, `view`, `analysis`, `io`, `viz`, `mft`                                         | gcovr (Linux CI; exercised by doctest + pytest through the extension)                                                                           | ≥ 85%  |
| C++ `platform/posix`, `platform/linux`                                                              | gcovr (Linux)                                                                                                                                   | ≥ 75%  |
| C++ `platform/windows`, `platform/macos`                                                            | not measured in CI (no free gcov-equivalent wired); every function has at least one test on its OS — enforced by a checklist in the PR template | n/a    |
| `dafree.actions`                                                                                    | coverage.py (3 OSes, merged)                                                                                                                    | ≥ 95%  |
| `dafree.api`, `dafree.query`, `dafree.schedule`, `dafree.report`, `dafree.settings`, `dafree.paths` | coverage.py                                                                                                                                     | ≥ 85%  |
| `dafree.cli`                                                                                        | coverage.py                                                                                                                                     | ≥ 80%  |
| `dafree.gui`                                                                                        | coverage.py (offscreen pytest-qt)                                                                                                               | ≥ 70%  |
| Overall Python                                                                                      | coverage.py                                                                                                                                     | ≥ 85%  |

Codecov components per area; PR fails if overall coverage drops > 1% or patch coverage < 75%. Without `CODECOV_TOKEN` (forks), thresholds are enforced locally (`coverage report --fail-under=85`, `gcovr --fail-under-line 85`).

---

## 7. GitHub Actions CI/CD

### 7.1 Workflows

| Workflow      | Trigger                            | Purpose                                                                                                                                                             |
| ------------- | ---------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ci.yml`      | push to `main`, PRs, `merge_group` | lint, C++ build/test, sanitizers, Python tests (3 OSes × versions), coverage, wheels, frozen smoke, audit, docs, PR benchmarks; single required check `ci-success`  |
| `release.yml` | tag `v*.*.*`, manual (dry run)     | wheels + sdist (optional PyPI), frozen installers/portable builds for all targets, smoke tests, checksums, GitHub Release                                           |
| `nightly.yml` | cron `0 2 * * *`, manual           | fuzzing, 10k-example property tests, absolute perf targets on 3 OSes, MSVC `/analyze`, frozen e2e on all OSes, portable-mode e2e; opens/updates an issue on failure |
| `codeql.yml`  | push/PR to `main`, weekly          | CodeQL `python`, `c-cpp` (manual build via CMake preset), `actions`                                                                                                 |
| `docs.yml`    | push to `main`                     | build MkDocs and deploy to GitHub Pages                                                                                                                             |

### 7.2 Caching and failure reporting

- pip: `actions/setup-python` `cache: pip` keyed on `requirements/*.txt` + `pyproject.toml`.
- C++ compilation: `hendrikmuhs/ccache-action` (ccache on Linux/macOS, sccache on Windows) with keys per job/OS; CMake `FETCHCONTENT_BASE_DIR=.deps` cached with `actions/cache` keyed on `hashFiles('cmake/Dependencies.cmake')`.
- scikit-build-core build dir (`build/{wheel_tag}`) cached per OS for Python test jobs (`actions/cache`, key on C++ sources hash) — speeds up `pip install .`.
- Failure reporting: (1) every job appends a Markdown summary to `$GITHUB_STEP_SUMMARY` (failing tests from JUnit via `tools/junit_summary.py`, benchmark tables, coverage); (2) JUnit XML, syrupy `.ambr` diffs, Qt screenshots on GUI test failure (`tests/gui/conftest.py` saves `QWidget.grab()` PNGs) and sanitizer logs uploaded as artifacts (14 days); (3) `ci-success` aggregates all jobs for branch protection; (4) nightly failures open/update one issue labelled `ci-nightly-failure`.

### 7.3 `ci.yml` (complete)

> Action major versions are the latest known at plan time; Dependabot (`github-actions`) keeps them current. Pin third-party actions to full commit SHAs before v1.0 (T10.7).

```yaml
name: CI

on:
  push:
    branches: [main]
  pull_request:
  merge_group:
  workflow_dispatch:

permissions:
  contents: read

concurrency:
  group: ci-${{ github.workflow }}-${{ github.event.pull_request.number || github.ref }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}

env:
  PYTHONUTF8: 1
  PIP_DISABLE_PIP_VERSION_CHECK: 1
  FETCHCONTENT_BASE_DIR: ${{ github.workspace }}/.deps
  DAFREE_REQUIRE_ALL_CAPS: 1
  DAFREE_REQUIRE_GUI: 1
  HYPOTHESIS_PROFILE: ci
  QT_QPA_PLATFORM: offscreen

defaults:
  run:
    shell: bash

jobs:
  lint:
    name: Lint, types, stubs, i18n
    runs-on: ubuntu-24.04
    steps:
      - uses: actions/checkout@v5
      - uses: actions/setup-python@v6
        with:
          python-version: "3.14"
          cache: pip
          cache-dependency-path: |
            requirements/*.txt
            pyproject.toml
      - uses: actions/cache@v4
        with:
          path: .deps
          key: deps-${{ runner.os }}-${{ hashFiles('cmake/Dependencies.cmake') }}
      - name: Install dev tools and package
        run: |
          python -m pip install --require-hashes -r requirements/dev.txt
          python -m pip install ".[gui]"
      - run: ruff check .
      - run: ruff format --check .
      - name: clang-format
        run: |
          python -m pip install clang-format==19.*
          git ls-files '*.cpp' '*.hpp' | xargs clang-format --dry-run -Werror
      - uses: crate-ci/typos@v1
      - run: mypy
      - name: nanobind stubs are up to date
        run: |
          python tools/gen_stubs.py
          git diff --exit-code src/dafree/_core.pyi
      - name: i18n catalogue consistent
        run: python tools/i18n_check.py

  cpp:
    name: C++ build & unit tests (${{ matrix.os }})
    needs: lint
    strategy:
      fail-fast: false
      matrix:
        os: [ubuntu-24.04, windows-2025, macos-26]
    runs-on: ${{ matrix.os }}
    steps:
      - uses: actions/checkout@v5
      - uses: actions/cache@v4
        with:
          path: .deps
          key: deps-${{ runner.os }}-${{ hashFiles('cmake/Dependencies.cmake') }}
      - uses: hendrikmuhs/ccache-action@v1.2
        with:
          key: cpp-${{ matrix.os }}
          variant: ${{ runner.os == 'Windows' && 'sccache' || 'ccache' }}
      - uses: ilammy/msvc-dev-cmd@v1
        if: runner.os == 'Windows'
      - name: Install CMake and Ninja
        run: python -m pip install cmake ninja
      - name: Configure
        run: cmake --preset ci -DCMAKE_CXX_COMPILER_LAUNCHER=${{ runner.os == 'Windows' && 'sccache' || 'ccache' }}
      - name: Build
        run: cmake --build --preset ci
      - name: Unit tests
        run: ctest --preset ci --output-junit "$GITHUB_WORKSPACE/cpp-junit.xml"
      - name: clang-tidy
        if: runner.os == 'Linux'
        run: |
          sudo apt-get update && sudo apt-get install -y clang-tidy
          run-clang-tidy -p build/ci -quiet 'core/src/.*\.cpp' 'bindings/src/.*\.cpp'
      - name: Summary
        if: always()
        run: python tools/junit_summary.py cpp-junit.xml >> "$GITHUB_STEP_SUMMARY"
      - uses: actions/upload-artifact@v4
        if: failure()
        with:
          name: cpp-junit-${{ matrix.os }}
          path: cpp-junit.xml
          retention-days: 14

  sanitizers:
    name: Sanitizers (Linux, clang)
    needs: lint
    runs-on: ubuntu-24.04
    env:
      CC: clang
      CXX: clang++
    steps:
      - uses: actions/checkout@v5
      - uses: actions/cache@v4
        with:
          path: .deps
          key: deps-${{ runner.os }}-${{ hashFiles('cmake/Dependencies.cmake') }}
      - uses: actions/setup-python@v6
        with:
          python-version: "3.14"
          cache: pip
          cache-dependency-path: requirements/*.txt
      - run: python -m pip install cmake ninja
      - name: ASan + UBSan C++ tests
        run: |
          cmake --preset dev-asan
          cmake --build --preset dev-asan
          ctest --preset dev-asan
      - name: TSan scanner/dupes/view tests
        run: |
          cmake --preset dev-tsan
          cmake --build --preset dev-tsan
          ctest --preset dev-tsan -R 'engine|dupes|view'
      - name: Python suite against ASan-built extension
        env:
          SKBUILD_CMAKE_ARGS: -DDAFREE_SANITIZE=address,undefined
          SKBUILD_CMAKE_BUILD_TYPE: RelWithDebInfo
        run: |
          python -m pip install --require-hashes -r requirements/dev.txt
          python -m pip install .
          ASAN_RT="$(clang -print-file-name=libclang_rt.asan-x86_64.so)"
          LD_PRELOAD="$ASAN_RT" ASAN_OPTIONS=detect_leaks=0:halt_on_error=1 \
          UBSAN_OPTIONS=halt_on_error=1:print_stacktrace=1 \
            python -m pytest tests/unit tests/integration -m "not slow" -p no:cacheprovider -q

  python:
    name: Python ${{ matrix.python }} (${{ matrix.os }})
    needs: lint
    strategy:
      fail-fast: false
      matrix:
        include:
          - { os: ubuntu-24.04, python: "3.12" }
          - { os: ubuntu-24.04, python: "3.15", perf: true }
          - { os: windows-2025, python: "3.14" }
          - { os: macos-26, python: "3.14" }
    runs-on: ${{ matrix.os }}
    env:
      DAFREE_TEST_SCHEDULER: 1
    steps:
      - uses: actions/checkout@v5
      - uses: actions/setup-python@v6
        with:
          python-version: ${{ matrix.python }}
          allow-prereleases: true
          cache: pip
          cache-dependency-path: |
            requirements/*.txt
            pyproject.toml
      - uses: actions/cache@v4
        with:
          path: .deps
          key: deps-${{ runner.os }}-${{ hashFiles('cmake/Dependencies.cmake') }}
      - uses: actions/cache@v4
        with:
          path: build
          key: skbuild-${{ runner.os }}-${{ matrix.python }}-${{ hashFiles('core/**', 'bindings/**', 'CMakeLists.txt', 'cmake/**') }}
          restore-keys: skbuild-${{ runner.os }}-${{ matrix.python }}-
      - name: Linux system packages (Qt runtime, samba, mounts)
        if: runner.os == 'Linux'
        run: |
          sudo apt-get update
          sudo apt-get install -y libegl1 libgl1 libxkbcommon0 libxkbcommon-x11-0 libfontconfig1 \
            libdbus-1-3 libxcb-cursor0 samba cifs-utils
          {
            echo "DAFREE_TEST_MOUNTS=1"
            echo "DAFREE_TEST_SMB=1"
          } >> "$GITHUB_ENV"
      - name: Install
        run: |
          python -m pip install --require-hashes -r requirements/dev.txt
          python -m pip install ".[gui]"
      - name: Tests
        run: >
          python -m pytest -m "not slow"
          --junitxml=py-junit.xml
          --timeout=300
      - name: Perf assertions (memory, GUI scroll)
        if: matrix.perf
        env:
          DAFREE_PERF_ASSERT: 1
        run: python -m pytest tests/perf -m slow -k "memory or scroll" --junitxml=perf-junit.xml
      - name: Summary
        if: always()
        run: python tools/junit_summary.py py-junit.xml perf-junit.xml >> "$GITHUB_STEP_SUMMARY"
      - uses: actions/upload-artifact@v4
        if: failure()
        with:
          name: python-reports-${{ matrix.os }}-${{ matrix.python }}
          path: |
            py-junit.xml
            perf-junit.xml
            tests/**/__snapshots__/**
            test-artifacts/**
          retention-days: 14

  coverage:
    name: Coverage (${{ matrix.os }})
    needs: lint
    strategy:
      fail-fast: false
      matrix:
        os: [ubuntu-24.04, windows-2025, macos-26]
    runs-on: ${{ matrix.os }}
    env:
      CODECOV_TOKEN: ${{ secrets.CODECOV_TOKEN }}
    steps:
      - uses: actions/checkout@v5
      - uses: actions/setup-python@v6
        with:
          python-version: "3.14"
          cache: pip
          cache-dependency-path: requirements/*.txt
      - uses: actions/cache@v4
        with:
          path: .deps
          key: deps-${{ runner.os }}-${{ hashFiles('cmake/Dependencies.cmake') }}
      - name: Linux system packages
        if: runner.os == 'Linux'
        run: |
          sudo apt-get update
          sudo apt-get install -y libegl1 libgl1 libxkbcommon0 libxkbcommon-x11-0 libfontconfig1 libdbus-1-3 libxcb-cursor0
      - name: Install (C++ coverage instrumentation on Linux)
        env:
          SKBUILD_CMAKE_ARGS: ${{ runner.os == 'Linux' && '-DDAFREE_COVERAGE=ON' || '' }}
          SKBUILD_BUILD_DIR: build/coverage
        run: |
          python -m pip install --require-hashes -r requirements/dev.txt
          python -m pip install ".[gui]"
      - name: Python tests with coverage
        run: |
          python -m coverage run -m pytest -m "not slow" -q
          python -m coverage xml -o coverage-py.xml
          python -m coverage report --skip-covered >> "$GITHUB_STEP_SUMMARY"
      - name: C++ coverage (Linux)
        if: runner.os == 'Linux'
        run: |
          python -m pip install cmake ninja
          cmake --preset coverage && cmake --build --preset coverage && ctest --preset coverage
          gcovr --root . --filter 'core/src/' --filter 'bindings/src/' \
            --exclude 'core/src/platform/windows/' --exclude 'core/src/platform/macos/' \
            --xml coverage-cpp.xml --txt-summary build/coverage build/ci-coverage | tee -a "$GITHUB_STEP_SUMMARY"
      - name: Upload to Codecov
        if: env.CODECOV_TOKEN != ''
        uses: codecov/codecov-action@v5
        with:
          files: coverage-py.xml,coverage-cpp.xml
          flags: ${{ runner.os }}
          fail_ci_if_error: true
      - name: Enforce thresholds without Codecov
        if: env.CODECOV_TOKEN == '' && runner.os == 'Linux'
        run: |
          python -m coverage report --fail-under=85
          gcovr --root . --filter 'core/src/' --exclude 'core/src/platform/windows/' --exclude 'core/src/platform/macos/' \
            --fail-under-line 85 build/coverage build/ci-coverage

  wheels:
    name: Wheel (${{ matrix.os }})
    needs: [cpp, python]
    strategy:
      fail-fast: false
      matrix:
        os: [ubuntu-24.04, windows-2025, macos-26]
    runs-on: ${{ matrix.os }}
    steps:
      - uses: actions/checkout@v5
      - uses: pypa/cibuildwheel@v4.3.5
        env:
          CIBW_ARCHS: native
      - uses: actions/upload-artifact@v4
        with:
          name: wheel-${{ matrix.os }}
          path: wheelhouse/*.whl
          retention-days: 7

  frozen-smoke:
    name: Frozen app smoke (Linux)
    needs: python
    runs-on: ubuntu-22.04
    steps:
      - uses: actions/checkout@v5
      - uses: actions/setup-python@v6
        with:
          python-version: "3.14"
          cache: pip
          cache-dependency-path: requirements/*.txt
      - name: System packages
        run: |
          sudo apt-get update
          sudo apt-get install -y libegl1 libgl1 libxkbcommon0 libxkbcommon-x11-0 libfontconfig1 libdbus-1-3 libxcb-cursor0
      - name: Build PyInstaller bundle
        run: |
          python -m pip install --require-hashes -r requirements/freeze.txt
          python -m pip install ".[gui]"
          python tools/dist/build_frozen.py --out dist/frozen
      - name: Self-test frozen GUI and CLI
        run: |
          python tools/gen_fixtures.py --preset small --out "$RUNNER_TEMP/fx"
          size=$(python -c "import json,sys;print(json.load(open('$RUNNER_TEMP/fx/manifest.json'))['total_size'])")
          dist/frozen/DiskAnalyzerFree/dafree --version
          dist/frozen/DiskAnalyzerFree/dafree scan "$RUNNER_TEMP/fx" --format json > scan.json
          dist/frozen/DiskAnalyzerFree/DiskAnalyzerFree --self-test "$RUNNER_TEMP/fx" --expect-size "$size"
          python tools/dist/check_size.py dist/frozen/DiskAnalyzerFree --max-mb 90

  audit:
    name: Security & licenses
    runs-on: ubuntu-24.04
    steps:
      - uses: actions/checkout@v5
      - uses: actions/setup-python@v6
        with:
          python-version: "3.14"
          cache: pip
          cache-dependency-path: requirements/*.txt
      - name: Vulnerability audit (pinned requirement sets)
        run: |
          python -m pip install pip-audit
          pip-audit --strict -r requirements/dev.txt -r requirements/freeze.txt
      - name: Runtime license allowlist (clean venv)
        run: |
          python -m venv "$RUNNER_TEMP/rt"
          "$RUNNER_TEMP/rt/bin/python" -m pip install ".[gui]" pip-licenses
          "$RUNNER_TEMP/rt/bin/pip-licenses" --partial-match \
            --allow-only="MIT;BSD;Apache;ISC;Python Software Foundation;PSF;Mozilla Public License 2.0;MPL-2.0;Zlib;CC0" \
            --ignore-packages PySide6-Essentials shiboken6 pip-licenses prettytable wcwidth
          python tools/check_lgpl_exception.py "$RUNNER_TEMP/rt"
      - name: C++ dependency licenses
        run: python tools/cpp_licenses.py cmake/Dependencies.cmake

  docs:
    name: Docs
    runs-on: ubuntu-24.04
    steps:
      - uses: actions/checkout@v5
      - uses: actions/setup-python@v6
        with:
          python-version: "3.14"
          cache: pip
          cache-dependency-path: requirements/*.txt
      - name: Build docs (strict)
        run: |
          python -m pip install --require-hashes -r requirements/docs.txt
          python -m pip install .
          mkdocs build --strict -f docs/mkdocs.yml
      - uses: lycheeverse/lychee-action@v2
        with:
          args: --offline --no-progress 'docs/**/*.md' README.md CONTRIBUTING.md
          fail: true

  bench:
    name: Benchmarks (PR vs base)
    if: github.event_name == 'pull_request'
    needs: lint
    runs-on: ubuntu-24.04
    steps:
      - uses: actions/checkout@v5
        with:
          fetch-depth: 0
      - uses: actions/setup-python@v6
        with:
          python-version: "3.14"
      - run: python -m pip install cmake ninja
      - name: Build head (package + C++ benchmarks)
        run: |
          python -m venv "$RUNNER_TEMP/head" && "$RUNNER_TEMP/head/bin/pip" install .
          cmake --preset bench && cmake --build --preset bench
      - name: Build base
        run: |
          git worktree add "$RUNNER_TEMP/base-src" "origin/${{ github.base_ref }}"
          cd "$RUNNER_TEMP/base-src"
          python -m venv "$RUNNER_TEMP/base" && "$RUNNER_TEMP/base/bin/pip" install .
          cmake --preset bench && cmake --build --preset bench
      - name: Measure both native revisions in alternating rounds
        run: |
          mkdir "$RUNNER_TEMP/base-gbench" "$RUNNER_TEMP/head-gbench"
          for round in {1..5}; do
            order=(base head)
            if (( round % 2 == 0 )); then order=(head base); fi
            for revision in "${order[@]}"; do
              source_dir="$GITHUB_WORKSPACE"
              if [ "$revision" = base ]; then source_dir="$RUNNER_TEMP/base-src"; fi
              (
                cd "$source_dir"
                ./build/bench/core/bench/dafree_bench --benchmark_repetitions=1 \
                  --benchmark_out="$RUNNER_TEMP/$revision-gbench/$round.json" \
                  --benchmark_out_format=json
              )
            done
          done
      - name: Compare
        run: |
          python tools/gen_fixtures.py --preset ci_500k --out "$RUNNER_TEMP/fx"
          python tools/bench_compare.py \
            --base "$RUNNER_TEMP/base/bin/dafree" --head "$RUNNER_TEMP/head/bin/dafree" \
            --fixture "$RUNNER_TEMP/fx" --runs 5 --threshold-pct 15 --rss-threshold-pct 10 \
            --gbench-base "$RUNNER_TEMP/base-gbench" --gbench-head "$RUNNER_TEMP/head-gbench" \
            --summary "$GITHUB_STEP_SUMMARY"

  pr-title:
    name: PR title follows Conventional Commits
    if: github.event_name == 'pull_request'
    runs-on: ubuntu-24.04
    permissions:
      pull-requests: read
    steps:
      - uses: amannn/action-semantic-pull-request@v5
        env:
          GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}

  ci-success:
    name: ci-success
    if: always()
    needs:
      [
        lint,
        cpp,
        sanitizers,
        python,
        coverage,
        wheels,
        frozen-smoke,
        audit,
        docs,
        bench,
        pr-title,
      ]
    runs-on: ubuntu-24.04
    steps:
      - name: Check all jobs
        env:
          RESULTS: ${{ toJSON(needs) }}
        run: |
          echo "$RESULTS" | jq -r 'to_entries[] | "\(.key): \(.value.result)"'
          # 'skipped' is allowed only for PR-only jobs (bench, pr-title) on non-PR events
          bad=$(echo "$RESULTS" | jq -r 'to_entries[]
            | select(.value.result != "success")
            | select((.key == "bench" or .key == "pr-title") and .value.result == "skipped" | not)
            | .key')
          if [ -n "$bad" ]; then
            echo "::error::Failed jobs: $bad"
            exit 1
          fi
```

Notes for the agent:

- `CMakePresets.json` must define configure/build/test presets `ci` (Debug, tests ON, Ninja, `compile_commands.json`), `dev-asan` (clang, `DAFREE_SANITIZE=address,undefined`), `dev-tsan` (`DAFREE_SANITIZE=thread`), `coverage` (GCC `--coverage`, binary dir `build/ci-coverage`), `bench` (Release, `DAFREE_BUILD_BENCH=ON`, binary dir `build/bench`), `fuzz` (clang, libFuzzer), `release`. `DAFREE_SANITIZE` is comma-separated because `SKBUILD_CMAKE_ARGS` itself is `;`-separated; `cmake/Sanitizers.cmake` converts commas.
- In the sanitizers job, `CC`/`CXX=clang` make scikit-build-core build the extension with clang so it links against the same ASan runtime that is preloaded into the Python interpreter.
- `tools/check_lgpl_exception.py` asserts that the only LGPL packages in the runtime venv are exactly `PySide6-Essentials` and `shiboken6`.
- `pip-licenses` and its own dependencies are excluded from the runtime check (they are installed only for the check).

### 7.4 `release.yml` (complete)

Artifacts per release `vX.Y.Z`:

Linux x86_64 installers require glibc 2.35 or newer. Linux aarch64 installers
require glibc 2.39 or newer, as approved in D-0126.

| Target                 | Installers                                                               | Portable / archives                                                                     |
| ---------------------- | ------------------------------------------------------------------------ | --------------------------------------------------------------------------------------- |
| Windows x64            | `DiskAnalyzerFree-X.Y.Z-x64.msi`, `DiskAnalyzerFree-X.Y.Z-x64-setup.exe` | `DiskAnalyzerFree-X.Y.Z-windows-x64-portable.zip` (GUI + `dafree.exe` + `portable.txt`) |
| Windows arm64 (A12)    | `…-arm64.msi`, `…-arm64-setup.exe`                                       | `…-windows-arm64-portable.zip`                                                          |
| Linux x86_64 / aarch64 | `.deb`, `.rpm`, `.AppImage`                                              | `DiskAnalyzerFree-X.Y.Z-linux-<arch>.tar.gz` (onedir bundle)                            |
| macOS arm64 / x86_64   | `.dmg`                                                                   | `DiskAnalyzerFree-X.Y.Z-macos-<arch>.app.zip`                                           |
| Python                 | wheels for all platforms + sdist (also published to PyPI when enabled)   | —                                                                                       |
| All                    | —                                                                        | `SHA256SUMS.txt`                                                                        |

```yaml
name: Release

on:
  push:
    tags: ["v[0-9]+.[0-9]+.[0-9]+*"]
  workflow_dispatch:
    inputs:
      dry_run:
        description: Build everything but do not create a release
        type: boolean
        default: true

permissions:
  contents: write

env:
  PYTHONUTF8: 1
  QT_QPA_PLATFORM: offscreen

defaults:
  run:
    shell: bash

jobs:
  prepare:
    runs-on: ubuntu-24.04
    outputs:
      version: ${{ steps.v.outputs.version }}
      dry_run: ${{ steps.v.outputs.dry_run }}
    steps:
      - uses: actions/checkout@v5
      - uses: actions/setup-python@v6
        with:
          python-version: "3.14"
      - id: v
        run: |
          ver="$(python -c "import tomllib;print(tomllib.load(open('pyproject.toml','rb'))['project']['version'])")"
          if [ "${{ github.event_name }}" = "push" ]; then
            if [ "v$ver" != "$GITHUB_REF_NAME" ]; then echo "::error::tag $GITHUB_REF_NAME != pyproject $ver"; exit 1; fi
            dry=false
          else
            dry="${{ inputs.dry_run }}"
          fi
          echo "version=$ver" >> "$GITHUB_OUTPUT"
          echo "dry_run=$dry" >> "$GITHUB_OUTPUT"
      - uses: taiki-e/install-action@v2
        if: steps.v.outputs.dry_run == 'false'
        with:
          tool: git-cliff
      - name: Create draft release
        if: steps.v.outputs.dry_run == 'false'
        env:
          GH_TOKEN: ${{ github.token }}
        run: |
          git-cliff --latest --strip header > RELEASE_NOTES.md
          gh release create "$GITHUB_REF_NAME" --draft --title "Disk Analyzer Free ${{ steps.v.outputs.version }}" --notes-file RELEASE_NOTES.md

  wheels:
    needs: prepare
    strategy:
      fail-fast: false
      matrix:
        include:
          - { os: ubuntu-24.04, archs: x86_64 }
          - { os: ubuntu-24.04-arm, archs: aarch64 }
          - { os: macos-15, archs: "arm64 x86_64" }
          - { os: windows-2025, archs: "AMD64 ARM64" }
    runs-on: ${{ matrix.os }}
    steps:
      - uses: actions/checkout@v5
      - uses: pypa/cibuildwheel@v4.3.5
        env:
          CIBW_ARCHS: ${{ matrix.archs }}
      - uses: actions/upload-artifact@v4
        with:
          name: py-wheels-${{ matrix.os }}
          path: wheelhouse/*.whl

  sdist:
    needs: prepare
    runs-on: ubuntu-24.04
    steps:
      - uses: actions/checkout@v5
      - uses: actions/setup-python@v6
        with:
          python-version: "3.14"
      - name: Build sdist and verify it builds a wheel
        run: |
          python -m pip install build
          python -m build --sdist
          python -m venv "$RUNNER_TEMP/v" && "$RUNNER_TEMP/v/bin/pip" install dist/*.tar.gz
          "$RUNNER_TEMP/v/bin/dafree" --version
      - uses: actions/upload-artifact@v4
        with:
          name: py-sdist
          path: dist/*.tar.gz

  frozen:
    needs: prepare
    strategy:
      fail-fast: false
      matrix:
        include:
          - { os: windows-2025, label: windows-x64, best_effort: false }
          - { os: windows-11-arm, label: windows-arm64, best_effort: true }
          - { os: ubuntu-22.04, label: linux-x86_64, best_effort: false }
          - { os: ubuntu-24.04-arm, label: linux-aarch64, best_effort: false }
          - { os: macos-15, label: macos-arm64, best_effort: false }
          - { os: macos-15-intel, label: macos-x86_64, best_effort: false }
    runs-on: ${{ matrix.os }}
    continue-on-error: ${{ matrix.best_effort }}
    steps:
      - uses: actions/checkout@v5
      - uses: actions/setup-python@v6
        with:
          python-version: "3.14"
          cache: pip
          cache-dependency-path: requirements/freeze.txt
      - name: Linux system packages
        if: runner.os == 'Linux'
        run: |
          sudo apt-get update
          sudo apt-get install -y libegl1 libgl1 libxkbcommon0 libxkbcommon-x11-0 libfontconfig1 \
            libdbus-1-3 libxcb-cursor0 libfuse2 file
      - name: Install build tooling and package
        run: |
          python -m pip install --require-hashes -r requirements/freeze.txt
          python -m pip install ".[gui]"
      - name: Freeze (PyInstaller onedir)
        run: python tools/dist/build_frozen.py --version "${{ needs.prepare.outputs.version }}" --out dist/frozen
      - name: Self-test bundle
        run: |
          python tools/gen_fixtures.py --preset small --out "$RUNNER_TEMP/fx"
          python tools/dist/selftest_bundle.py dist/frozen "$RUNNER_TEMP/fx"
      - name: Installers and portable archives
        env:
          WINDOWS_CERT_PFX_BASE64: ${{ secrets.WINDOWS_CERT_PFX_BASE64 }}
          WINDOWS_CERT_PASSWORD: ${{ secrets.WINDOWS_CERT_PASSWORD }}
          APPLE_CERTIFICATE: ${{ secrets.APPLE_CERTIFICATE }}
          APPLE_CERTIFICATE_PASSWORD: ${{ secrets.APPLE_CERTIFICATE_PASSWORD }}
          APPLE_SIGNING_IDENTITY: ${{ secrets.APPLE_SIGNING_IDENTITY }}
          APPLE_ID: ${{ secrets.APPLE_ID }}
          APPLE_PASSWORD: ${{ secrets.APPLE_PASSWORD }}
          APPLE_TEAM_ID: ${{ secrets.APPLE_TEAM_ID }}
        run: |
          python tools/dist/package.py --label "${{ matrix.label }}" \
            --version "${{ needs.prepare.outputs.version }}" --frozen dist/frozen --out dist/release
      - uses: actions/upload-artifact@v4
        with:
          name: app-${{ matrix.label }}
          path: dist/release/*
          if-no-files-found: error
          retention-days: 30

  smoke:
    needs: frozen
    strategy:
      fail-fast: false
      matrix:
        include:
          - { os: windows-2025, label: windows-x64 }
          - { os: ubuntu-24.04, label: linux-x86_64 }
          - { os: macos-15, label: macos-arm64 }
    runs-on: ${{ matrix.os }}
    steps:
      - uses: actions/checkout@v5
      - uses: actions/setup-python@v6
        with:
          python-version: "3.14"
      - uses: actions/download-artifact@v4
        with:
          name: app-${{ matrix.label }}
          path: artifacts
      - name: Linux Qt runtime
        if: runner.os == 'Linux'
        run: |
          sudo apt-get update
          sudo apt-get install -y libegl1 libgl1 libxkbcommon0 libxkbcommon-x11-0 libfontconfig1 libdbus-1-3 libxcb-cursor0
      - name: Run packaged CLI and GUI self-test
        run: |
          python tools/gen_fixtures.py --preset small --out "$RUNNER_TEMP/fx"
          python tools/dist/smoke_artifacts.py artifacts "$RUNNER_TEMP/fx"

  publish:
    needs: [prepare, wheels, sdist, frozen, smoke]
    if: needs.prepare.outputs.dry_run == 'false'
    runs-on: ubuntu-24.04
    steps:
      - uses: actions/download-artifact@v4
        with:
          path: artifacts
      - name: Upload all artifacts with checksums, then publish
        env:
          GH_TOKEN: ${{ github.token }}
          GH_REPO: ${{ github.repository }}
        run: |
          mkdir out
          find artifacts -type f -exec cp {} out/ \;
          (cd out && sha256sum * > SHA256SUMS.txt)
          gh release upload "$GITHUB_REF_NAME" out/* --clobber
          gh release edit "$GITHUB_REF_NAME" --draft=false

  pypi:
    needs: [prepare, wheels, sdist, smoke]
    if: needs.prepare.outputs.dry_run == 'false' && vars.PUBLISH_PYPI == 'true'
    runs-on: ubuntu-24.04
    environment: pypi
    permissions:
      id-token: write
    steps:
      - uses: actions/download-artifact@v4
        with:
          pattern: py-*
          path: dist
          merge-multiple: true
      - uses: pypa/gh-action-pypi-publish@release/v1
```

Notes: `tools/dist/package.py` dispatches per label — Windows: WiX v5 MSI (`dotnet tool install --global wix`), Inno Setup EXE (`iscc`, installed via Chocolatey if absent), portable ZIP, optional Authenticode signing with `signtool` when the PFX secret exists; Linux: AppImage (appimagetool, pinned version + SHA256 verified by the script), deb/rpm via nfpm (`go install github.com/goreleaser/nfpm/v2/cmd/nfpm@<pinned>`), tar.gz; macOS: codesign + notarize when secrets exist, `.dmg` (`hdiutil create`), `.app.zip` (`ditto -c -k --keepParent`). The `macos-15-intel` and `windows-11-arm` runner labels must be verified at implementation time (record in DECISIONS); if `macos-15-intel` is unavailable, build x86_64 on `macos-15` with an x86_64 Python under Rosetta.

### 7.5 `nightly.yml` (design)

T3.8 adds the three available fuzz targets and their failure reporter. T7.1 adds the snapshot target when its reader exists (D-0071). The remaining jobs below land with their corresponding feature prerequisites.

Jobs: `fuzz` (Linux clang, preset `fuzz`, 4 targets × 300 s, corpus cache), `property-long` (`HYPOTHESIS_PROFILE=nightly`, 10,000 examples, 3 OSes), `perf` (3 OSes: generate `1m` fixture, `dafree scan --stats-json`, C++ benchmarks, GUI scroll test; compare with `tests/perf/targets.toml`; Windows also `--mode mft` on the runner's data volume), `msvc-analyze` (`/analyze` build of core), `frozen-e2e` (PyInstaller bundle + `--self-test` on Windows and macOS), `portable-e2e` (Windows: portable ZIP writes nothing outside its folder), `dupes-throughput` (Linux 4 GiB `dupes_mix`), `report-failure` (`if: failure()`, `actions/github-script@v7` creates or updates the issue "Nightly CI failing" with the run URL and failed jobs; closes it on the next green run).

---

## 8. Project files and conventions

### 8.1 README outline

1. Title, one-line pitch ("Find out what's using your disk space — fast, free and open source"), badges (CI, coverage, release, PyPI, license MIT, platforms).
2. Screenshots (light + dark, generated by T10.6).
3. Features grouped as in the brief (Scanning, Views, Search & analysis, Actions, Network, Reporting & automation).
4. Install: Windows (MSI/EXE/portable ZIP), macOS (DMG; Gatekeeper note when unsigned), Linux (AppImage/deb/rpm), `pip install disk-analyzer-free` (CLI) / `pip install "disk-analyzer-free[gui]"` (GUI).
5. Quick start: GUI in 3 steps; CLI examples (`dafree scan C:\ --depth 2`, `dafree find ~ "size>1GB"`, `dafree dupes ~/Pictures`, `dafree export / --to html -o report.html`).
6. Windows fast mode (MFT): what it is, why it needs admin, automatic fallback.
7. Safety model (trash by default, confirmation, never follows links when deleting).
8. Python API example (`from dafree.api import scan, ScanRequest`).
9. Docs link, Contributing, Code of Conduct, Security, License (MIT) and third-party notices (Qt LGPL).
10. Disclaimer: "Not affiliated with or endorsed by JAM Software; TreeSize is their trademark."

### 8.2 CONTRIBUTING.md

Dev setup per OS (Python 3.12+, C++ compiler per A3, CMake ≥ 3.26 + Ninja via pip, Linux Qt runtime packages from CI), `python -m pip install -r requirements/dev.txt && pip install -e ".[gui]"` (editable rebuilds via scikit-build-core), common commands (`pytest`, `cmake --preset dev && ctest --preset dev`, `python -m dafree gui`, `python tools/gen_fixtures.py`), architecture tour, coding standards (ruff/mypy strict clean; C++ warnings-as-errors, clang-format/clang-tidy clean; OS code only in `core/src/platform`; only `dafree.api` imports `_core`; no exceptions escaping C++ parser code paths; regenerate stubs after binding changes), commit convention (§8.4), PR checklist, adding a translation (`pybabel init -l xx`, `python tools/i18n_check.py`), writing fixture tests, DCO not required (MIT inbound = outbound).

### 8.3 CODE_OF_CONDUCT.md, SECURITY.md, templates

- Contributor Covenant 2.1; contact placeholder `conduct@OWNER.invalid` (replace; record in DECISIONS).
- SECURITY.md: GitHub private vulnerability reporting; supported = latest minor; response target 7 days.
- Issue forms: **Bug report** (version, OS, install type: installer/portable/pip, GUI/CLI, scan mode, steps, expected, actual, log location `…/logs/`), **Feature request**; `config.yml` disables blank issues and links Discussions.
- PR template: summary, linked issue, type, checklist (tests added; stubs regenerated; `tools/i18n_check.py`; docs updated; no new OS code outside `core/src/platform`; Windows/macOS-only C++ functions have a test on their OS; screenshots for UI).

### 8.4 Commits, CHANGELOG, versioning, branching

- **Conventional Commits** (`feat:`, `fix:`, `perf:`, `refactor:`, `test:`, `docs:`, `build:`, `ci:`, `chore:`; scopes = `core`, `scan`, `mft`, `bindings`, `api`, `cli`, `gui`, `actions`, `report`, `schedule`, `packaging`, …; `!`/`BREAKING CHANGE:` footer). Enforced on PR titles by the `pr-title` job (§7.3); squash merges use the PR title.
- **CHANGELOG.md**: Keep a Changelog format generated by git-cliff at release (`tools/bump.py` runs `git cliff --tag vX.Y.Z -o CHANGELOG.md`).
- **SemVer**: 0.x during M0–M9, `1.0.0` at M10. Public compatibility surfaces: CLI flags and exit codes, JSON schema, snapshot format, the documented `dafree.api` Python API. Breaking any requires a major bump after 1.0. Single version source: `pyproject.toml` (C++ receives it via CMake).
- **Branching**: trunk-based; `main` protected (required check `ci-success`, linear history, squash merges, 1 review for human contributors). Branches `feat/<slug>`, `fix/<issue>-<slug>`, agent branches `agent/m<N>-t<id>-<slug>`. Releases are tags on `main`; `release/X.Y` hotfix branches only when needed.

### 8.5 Release procedure

1. Milestone tasks done; `ci-success` green on `main`; nightly green for 7 days before 1.0.
2. `python tools/bump.py X.Y.Z` (pyproject version, CHANGELOG) → PR `chore(release): vX.Y.Z` → merge.
3. Tag `vX.Y.Z` on the merge commit and push; `release.yml` builds, smoke-tests and publishes (PyPI only if `PUBLISH_PYPI=true`).
4. Verify assets and checksums; manual checks: open the sample HTML report in Chrome/Firefox/Safari/Edge, install on a clean VM per OS, screen-reader spot check (NVDA, VoiceOver, Orca).

### 8.6 License: MIT, plus the Qt LGPL obligations

The product owner chose **MIT**:

- Permissive and short → lowest barrier for contributors, packagers (winget, Homebrew, distro repos) and companies; compatible with the chosen permissive dependencies.
- Trade-off acknowledged: MIT allows closed-source forks and has no explicit patent grant. Accepted; recorded in `DECISIONS.md`.
- **Qt/PySide6 are LGPL-3.0.** The project's own code stays MIT. Distributing frozen apps that bundle Qt is permitted under LGPL when: (a) Qt/PySide6/shiboken6 are shipped as separate, replaceable shared libraries (PyInstaller onedir — never statically linked or merged into a single-file exe), (b) the LGPL-3.0 and GPL-3.0 texts plus a notice naming the Qt/PySide6 versions and pointing to their source (`https://download.qt.io/official_releases/`, `https://code.qt.io/`) are included in the app (`licenses/` folder in bundles, About dialog link) and in `THIRD_PARTY_LICENSES.md`, (c) users are not prevented from replacing those libraries (no signature checks on them by our code; macOS notarized bundles document that replacing libraries breaks the signature, which is acceptable). The pip wheel does not bundle Qt at all (PySide6 is a separate dependency).
- Consequences enforced in CI: runtime license allowlist with exactly one named LGPL exception (PySide6-Essentials, shiboken6); GPL-only Qt modules (Charts, Data Visualization, Graphs, Virtual Keyboard, …) are not in Essentials and must never be added (checked by `tools/check_lgpl_exception.py`, which also scans the frozen bundle for forbidden Qt module files).
- `LICENSE`: standard MIT, `Copyright (c) 2026 Disk Analyzer Free contributors`. Source files use `SPDX-License-Identifier: MIT` headers only where files may be copied standalone (C++ headers, packaging scripts).

### 8.7 Dependabot

`.github/dependabot.yml`: `pip` (root; updates `pyproject.toml` ranges), `github-actions`, weekly, grouped minor/patch, max 5 open PRs each. Requirement lock files are regenerated by a weekly scheduled workflow step (`uv pip compile --upgrade`) opening a PR. C++ dependencies in `cmake/Dependencies.cmake` are bumped manually (each bump updates the SHA256 and the license comment).

### 8.8 Documentation plan (MkDocs Material, deployed to GitHub Pages by `docs.yml`)

- **User guide:** installation, first scan, reading the tree (size vs allocated, hard links, % of parent), treemap, charts, Top/Types/Age, Find & query language, duplicates and keep rules, empty folders, snapshots & compare, safe deletion, exporting, scheduled scans & alerts, network shares, portable mode, Windows fast mode & administrator rights, keyboard shortcuts, settings, troubleshooting/FAQ ("why does the total differ from Explorer/Finder?").
- **CLI reference:** generated with `mkdocs-click`; exit codes; JSON output reference.
- **Python API reference:** generated from docstrings and `_core.pyi` (mkdocstrings-python, ISC).
- **Reference:** query grammar, JSON schema, snapshot format, settings keys.
- **Architecture (contributors):** component map, C++ data model and memory layout, scanner threading, MFT parser notes, bindings and GIL policy, GUI model/view design, testing guide, performance results.
- `DECISIONS.md` linked from the architecture section.

---

## 9. Risk register

| #   | Risk                                                                                                                   | Likelihood | Impact   | Mitigation                                                                                                                                                                                                                                               |
| --- | ---------------------------------------------------------------------------------------------------------------------- | ---------- | -------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| R1  | MFT access unavailable (not elevated, BitLocker-locked, ReFS/FAT/exFAT, Dev Drive, network)                            | High       | Medium   | Auto mode with transparent walk fallback + notice; "Restart as administrator"; Windows walk uses batched `FileIdExtdDirectoryInfo` (no per-file opens).                                                                                                  |
| R2  | MFT parser bugs / malformed records crash the process (C++ memory safety)                                              | Medium     | High     | Bounds-checked `ByteReader`, `Expected<>` returns, no raw pointer arithmetic outside the reader; golden tests; ASan/UBSan in CI; libFuzzer nightly; walk-vs-MFT cross-check on Windows CI; failure → fallback.                                           |
| R3  | Memory blow-up on huge trees                                                                                           | Medium     | High     | 56-byte nodes in segmented arrays, name arena, no per-node Python objects, counting-allocator budget tests, memory report in the About/Diagnostics dialog.                                                                                               |
| R4  | GIL contention or deadlocks between Qt, Python and C++ threads                                                         | Medium     | High     | C++ never calls into Python from its threads; all long calls release the GIL; GUI polls via `QTimer`; TSan on C++; pytest-timeout on every test; a dedicated test asserts the GIL is released during `wait()`.                                           |
| R5  | GUI sluggish with millions of rows (Python per-cell overhead)                                                          | Medium     | High     | Measured design: page fetch of 200 rows per C++ call, minimal roles, custom delegates (15 ms median / 22 ms p95 at 10M rows); perf test in CI; treemap rendered to a pixel buffer in C++.                                                                |
| R6  | LGPL compliance mistakes when bundling Qt                                                                              | Low        | High     | onedir only (no `--onefile`), license texts and source pointers in bundle, CI check that only LGPL Essentials modules ship and no GPL-only Qt modules are present.                                                                                       |
| R7  | Large installers (Python + Qt) and slower start                                                                        | High       | Medium   | Exclude unused Qt modules/plugins, strip binaries, size budget check (≤ 90 MB installed), lazy imports in the GUI (tabs built on first use); start-time target in §10.                                                                                   |
| R8  | Antivirus false positives on PyInstaller executables (Windows)                                                         | Medium     | Medium   | onedir (fewer heuristics than onefile), Authenticode signing when available, rebuild the bootloader from source (`PYINSTALLER_COMPILE_BOOTLOADER=1`) in release builds, submit false-positive reports; document in FAQ.                                  |
| R9  | Cross-platform metadata differences (btime, atime, APFS clones, compression, cloud placeholders, SMB inode collisions) | High       | Medium   | Explicit "unknown" semantics, UI shows "—" and disables unsupported options; flags `kCloudPlaceholder`, `kAllocUnreliable`; placeholders never opened; dedup disabled where inodes are unreliable (notice).                                              |
| R10 | Toolchain differences across MSVC/GCC/Clang (C++20 library gaps, warnings)                                             | Medium     | Medium   | CI builds on all three every PR; avoid less-supported C++20 library features (e.g., `std::format` → small in-house formatter; no modules); presets pin flags.                                                                                            |
| R11 | Duplicate finder saturates I/O                                                                                         | Medium     | Medium   | size → partial → full pipeline, per-device thread policy, cancel ≤ 200 ms, `min_size` 1 MiB default, re-stat before hashing.                                                                                                                             |
| R12 | Accidental data loss through delete/move                                                                               | Low        | Critical | Plans + single-use tokens + re-validation, trash default, protected paths, C++ no-follow deleter, `shutil.rmtree` banned by lint, dry-run, ≥ 95% coverage of `dafree.actions`, link-escape tests on all OSes, permanent delete never the default button. |
| R13 | Symlink/junction cycles hang the scanner                                                                               | Low        | High     | No-follow default; visited-dir set when following; loop fixture tests with timeouts.                                                                                                                                                                     |
| R14 | Long paths / exotic names break APIs or exports                                                                        | Medium     | Medium   | Verbatim `\\?\` paths, `openat` component walking, lossless `surrogateescape`/`surrogatepass` conversion at one place, `name_raw_hex` in exports, `unicode_zoo` fixtures on 3 OSes.                                                                      |
| R15 | Scheduler differences / runners without systemd user sessions                                                          | Medium     | Low      | `CommandRunner` abstraction + snapshot tests; crontab fallback; per-OS integration tests.                                                                                                                                                                |
| R16 | Python version churn (3.12–3.15) and PySide6 wheel availability (esp. Windows arm64)                                   | Medium     | Medium   | abi3 extension; CI tests oldest and newest Python; frozen builds pin 3.14; Windows arm64 installers best-effort (A12).                                                                                                                                   |
| R17 | Runner label changes (`macos-15-intel`, `windows-11-arm`, `ubuntu-24.04-arm`)                                          | Medium     | Low      | Labels verified at implementation; fallbacks documented in §7.4 and DECISIONS.                                                                                                                                                                           |
| R18 | Generic product name hurts discoverability                                                                             | High       | Low      | Distinctive `dafree` CLI/package; consistent metadata; owner's decision recorded.                                                                                                                                                                        |

---

## 10. Performance targets

Reference hardware: 8-core/16-thread x86_64, NVMe SSD (≥ 3 GB/s), 16 GB RAM; HDD figures for a 7,200 rpm SATA disk. "Warm" = metadata cached; "cold" = after reboot/cache drop. CI thresholds (nightly, `tests/perf/targets.toml`) are scaled by a measured runner factor.

| Area                                          | Metric                                          | Target                                                        |
| --------------------------------------------- | ----------------------------------------------- | ------------------------------------------------------------- |
| Walk scan, Linux ext4, NVMe                   | per 1M entries                                  | warm ≤ 2.5 s · cold ≤ 10 s                                    |
| Walk scan, Windows NTFS (FileIdExtd), NVMe    | per 1M entries                                  | warm ≤ 5 s · cold ≤ 15 s                                      |
| Walk scan, macOS APFS (getattrlistbulk), NVMe | per 1M entries                                  | warm ≤ 5 s · cold ≤ 12 s                                      |
| MFT scan, Windows NTFS                        | per 1M MFT records                              | SSD ≤ 3 s · HDD ≤ 10 s                                        |
| Walk scan, HDD                                | per 1M entries                                  | cold ≤ 90 s                                                   |
| Network share (SMB, 1 Gbit, ~1 ms RTT)        | per 100k entries                                | ≤ 30 s                                                        |
| Memory (C++ tree)                             | resident bytes per node after scan              | ≤ 100 B (1M nodes ≤ 100 MB)                                   |
| Memory (C++ tree)                             | peak bytes per node during walk scan            | ≤ 140 B                                                       |
| Memory (MFT)                                  | peak bytes per record                           | ≤ 200 B                                                       |
| Process baseline                              | Python + Qt GUI idle RSS before scanning        | ≤ 150 MB; CLI ≤ 40 MB                                         |
| Aggregation                                   | 10M nodes                                       | ≤ 60 ms (reference), ≤ 120 ms (CI)                            |
| Snapshot                                      | save / load 1M nodes; file size                 | ≤ 1.5 s each; ≤ 25 MB                                         |
| GUI                                           | cold start to interactive window (frozen build) | ≤ 2.5 s (SSD)                                                 |
| GUI                                           | progress update cost (per 250 ms tick)          | ≤ 5 ms on the UI thread                                       |
| GUI                                           | scroll in a 10M-row view                        | median ≤ 16.7 ms, p95 ≤ 33 ms per repaint                     |
| GUI                                           | expand a folder with 100k children              | ≤ 200 ms to repaint                                           |
| GUI                                           | sort 1M expanded rows                           | ≤ 300 ms                                                      |
| GUI                                           | treemap layout + render 1920×1080 with cushions | ≤ 100 ms + ≤ 60 ms                                            |
| GUI                                           | query filter over 1M nodes                      | ≤ 200 ms                                                      |
| GUI                                           | idle CPU after scan                             | < 1% of one core                                              |
| Duplicates                                    | full-hash throughput (BLAKE3, NVMe)             | ≥ 1.5 GB/s or ≥ 80% of device sequential read                 |
| Duplicates                                    | partial-hash rate (NVMe)                        | ≥ 20k files/s                                                 |
| CLI                                           | `dafree --version` (pip install)                | ≤ 300 ms (lazy imports; `_core` not imported for `--version`) |
| Size                                          | GUI installed size / pip wheel                  | ≤ 90 MB / ≤ 5 MB                                              |

---

## 11. Agent working instructions

1. **Work milestone by milestone, task by task, in order.** A task starts only when its dependencies are done; M3 may run in parallel with M2.
2. **One task = one branch = one PR** (`agent/m<N>-t<id>-<slug>`), squash-merged when `ci-success` is green. Split tasks whose diff exceeds ~800 changed lines (excluding generated files and snapshots).
3. **After every task, run locally:** `ruff check . && ruff format --check . && mypy`, `cmake --preset dev && cmake --build --preset dev && ctest --preset dev`, `pip install -e ".[gui]"` (or `pip install .`) then `pytest -m "not slow"`; regenerate stubs (`python tools/gen_stubs.py`) after any binding change; run `tools/i18n_check.py` after UI string changes. Fix everything before pushing.
4. **Never skip, ignore, delete or weaken a failing test** to make CI pass. No `pytest.mark.skip`/`xfail` or doctest `skip` without an env-gated reason; no lowering of coverage/perf thresholds without a `DECISIONS.md` entry. No test retries.
5. **Conventional Commits** for every commit and PR title (§8.4); reference the task in the body (`Task: T1.11`).
6. **Do not ask questions.** When something is unspecified, choose the most conservative reasonable option, implement it, and append to `DECISIONS.md`:
   ```
   ## D-0042 — 2026-11-03 — Short title
   Context: …  Decision: …  Alternatives: …  Consequences: …  Task: T6.4
   ```
7. **Respect boundaries:** OS calls only in `core/src/platform`; only `dafree.api` imports `_core`; the GUI never blocks the event loop (use `TaskRunner`); C++ never calls Python from worker threads; no `shutil.rmtree`; no raw `new/delete` in C++ (RAII only); parser code returns errors instead of throwing on malformed input.
8. **Safety first for destructive code:** any change to `dafree.actions` or `remove_tree_*` adds/updates tests for every affected rule in §2.15 and keeps the link-escape tests passing on all three OSes.
9. **Public contracts are versioned:** CLI flags/exit codes, JSON schema, snapshot format and `dafree.api` changes update docs, schema and snapshot tests in the same PR.
10. **Keep generated files in sync:** `_core.pyi`, `dafree.pot`, CLI docs, `THIRD_PARTY_LICENSES.md`, requirement lock files.
11. **Licensing:** add only dependencies allowed by §1.3 policy (the only LGPL exception is PySide6-Essentials/shiboken6). Never copy code, text, icons or screenshots from TreeSize or other proprietary tools; cite papers/projects for adapted algorithms.
12. **Update the checkboxes** in `docs/PLAN.md` as tasks complete.
13. **Performance changes need numbers:** PRs touching scanning, aggregation, views, treemap, hashing or the tree model include the `bench_compare.py` summary.
14. **Security hygiene:** no runtime network access except user-configured webhooks (M9), SFTP (M11) and the update check (D-0140); no telemetry; subprocesses always with argument lists (never `shell=True`).

---

## 12. Definition of Done — v1.0.0

**Functionality**

- [ ] Scan drives, folders and multiple folders with live progress, pause/resume, cancel (GUI and CLI).
- [ ] Multithreaded C++ walk scanner meets memory budgets (≤ 100 B/node steady, ≤ 140 B peak) and handles 10M nodes.
- [ ] Windows MFT fast mode works when elevated on NTFS and falls back transparently otherwise; cross-check test passes.
- [ ] Symlinks, junctions, hard links (counted once), mount points, permission errors, long paths and Unicode names handled; fixture tests pass on Windows, Linux and macOS.
- [ ] Size and allocated size, file and folder counts everywhere.
- [ ] Exclusions by path, glob, hidden and system attributes.
- [ ] Tree view with all required columns, sorting on every column, query filtering, unit switching.
- [ ] Treemap, pie/bar charts (by folder and type), Top-N files/folders, extension breakdown, age analysis (modified/created/accessed).
- [ ] Find by size, age, extension, glob/regex name and owner; empty folders and zero-byte files.
- [ ] Duplicate finder (size → partial → full hash; BLAKE3/XXH3/SHA-256; optional byte verification) with safe auto-select.
- [ ] Snapshots save/load and comparison with growth/shrink per folder (GUI + CLI).
- [ ] Open, reveal, copy path, properties; delete to trash (default) / permanent (explicit), move, dry-run, confirmations, protected paths; links never followed when deleting.
- [ ] SMB/NFS/mapped network shares scan correctly with network-tuned defaults.
- [ ] Export CSV, JSON (schema v1), HTML (self-contained), PDF (incl. Arabic text).
- [ ] CLI covers every major feature with documented, tested exit codes and machine-readable output; `dafree.api` documented.
- [ ] Scheduled scans via Task Scheduler / launchd / systemd (crontab fallback) with reports, snapshot rotation and alerts (desktop + webhook).
- [ ] Settings persistence, light/dark/system theme, keyboard shortcuts, portable mode (Windows & Linux), i18n with en_US, ar (RTL) and de.

**Quality**

- [ ] `ci-success` green on `main`; no skipped tests in CI outside documented env gates (all gates enabled in CI).
- [ ] Coverage targets in §6.7 met; Hypothesis nightly (10,000 examples) green 7 consecutive nights.
- [ ] Fuzzers ran ≥ 7 consecutive nights without new crashes; ASan/UBSan/TSan jobs clean.
- [ ] All §10 targets met on the reference machine and in nightly CI; results in `docs/architecture/performance.md`.
- [ ] Accessibility tests pass; manual screen-reader spot check (NVDA, VoiceOver, Orca) done and recorded.
- [ ] pip-audit clean; runtime license allowlist passes with only the documented Qt LGPL exception; C++ dependency licenses verified; GitHub Actions pinned to SHAs.

**Release & docs**

- [ ] Release produced wheels (Linux x86_64/aarch64, macOS arm64/x86_64, Windows AMD64/ARM64) + sdist; MSI, EXE, Windows portable ZIP, deb, rpm, AppImage, Linux tar.gz, dmg, app.zip; `SHA256SUMS.txt`; smoke jobs passed on all three OSes.
- [ ] Bundles are onedir with Qt as separate libraries plus LGPL/GPL texts and source notice; About dialog links third-party licenses.
- [ ] README, CONTRIBUTING, CODE_OF_CONDUCT, SECURITY, CHANGELOG, issue/PR templates, MIT LICENSE, THIRD_PARTY_LICENSES present and current.
- [ ] MkDocs user guide, CLI and Python API references, query/JSON/snapshot references and architecture docs deployed.
- [ ] `DECISIONS.md` lists every assumption and deviation (name check, MIT + Qt LGPL exception, Python versions, runner labels, Windows arm64 outcome).
- [ ] No TreeSize name, logo, assets, text or code used anywhere (manual review item in the release PR).
- [ ] Tag `v1.0.0` published as a non-draft GitHub Release (and on PyPI if enabled).
