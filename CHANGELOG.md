# Changelog

All notable changes to Disk Analyzer Free are documented here. This project follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.2.0] - 2027-01-02

### Added

- After an update, the app shows once what changed since the version you had. **What's new** in the menu opens the list again.

## [1.1.1] - 2027-01-02

### Fixed

- The free space of the volumes in the sidebar is now read again after a scan, after deleting or moving files, and whenever you come back to the window. It used to keep the values from the start of the app.

## [1.1.0] - 2026-12-31

### Added

- The app looks for a newer version when it starts and shows a button when there is one. If the Windows setup program installed the app, one click downloads, checks and installs the update and opens the app again. Other packages lead to the download page. **Settings → General** turns the check off, and **Check for updates…** in the menu starts it by hand.

### Fixed

- On Windows, a scan that starts right after opening the app no longer stops the window for up to 1.6 seconds while it still reads the fonts. The fonts are ready after about half a second, and a scan waits for them.

## [1.0.1] - 2026-12-31

### Fixed

- On Windows, the window no longer freezes for up to three seconds when a scan shows the first name with Chinese or other characters that the normal font lacks.

## [1.0.0] - 2026-12-31

The first public release.

The packages are not signed, so Windows and macOS may warn before the first start. Automated tests cover Windows, macOS and Linux. The app has been used by hand only on Windows, and not yet with a screen reader.

### Changed

- Reworked every view and dialog after a design review: a start screen that explains the first step, names in the treemap, one style for all tables, facts instead of plain text beside the tree, calmer charts, and a clearer **Delete** window with a red button for permanent deletion.

- The filter in the bar is available only in the Tree view, where it works. **Ctrl+F** opens the search field of the current view, or the tree.

- In comparisons, growth is now red and freed space green.

- The Windows setup can start the app on its last page, and the title bar on Windows 11 has the colours of the app.

- Gave the desktop app a new look: neutral light and dark colours with a blue accent, a sidebar that opens the views, cards with the totals and the largest folder, one bar at the top with a single menu, drawn icons, slimmer percentage bars and taller rows. **Settings** still offers compact rows.

- Replaced the application icon. Windows and macOS packages, which used a generic icon, now have it too.

- Added an About window with the version and licenses, and a link to the user guide in the menu.

- Added a user guide with screenshots, an architecture overview and a Python API reference, and brought the README up to date.

- Sorting a million rows by name or extension is more than 20 times faster, folder totals take about half the time, name patterns filter faster, fast NTFS scans process records about three times faster with less memory, and commands start faster because each one loads only what it needs.

- Improved keyboard and screen-reader access: Tab reaches every control, focus is always visible, the Treemap has keyboard navigation, and dialogs fit a 1080p screen at 200% scale.

- Updated the optional PDF dependency to pypdf 7.2.0 for the security audit finding.

- Added network share detection, safer logical-size accounting on CIFS, and directory read timings.

- Added a Scheduled scans manager and Settings page with cron previews, staged edits, and Run Now.

- Added schedule commands to register and run scans, rotate snapshots, write reports, and raise alerts.

- Added the Duplicates desktop tab and `dupes` command, with grouped results, keep rules, and byte verification before moving selected copies to Trash.

- Added the native duplicate finder API with staged content hashing, hard-link groups, cancellation, and optional byte verification.

- Added the Compare tab and `diff` command for snapshot comparisons and comparisons with a current scan.

- Added native comparison of saved and current scan results with paged, sortable rows.

- Added `snapshot save`, `snapshot info`, `scan --save`, and read-only desktop snapshot tabs.

- Added Empty reports for verified empty folders and zero-byte files in the desktop app and CLI.

- Added Find in the desktop app and CLI, with scoped queries, size-ranked results, and raw path output for shell pipelines.

- Added a portable snapshot API with atomic saves, checksum validation, and read-only loaded trees.

- Added structured Tree search with field comparisons, OR groups, exclusions, and localized query errors.

- Added the Age tab with editable intervals, separate size/count charts, creation-time availability, access-time notices, and scoped time-query navigation.

- Added the Types tab with scoped extension statistics, a bounded bar chart, localized percentages, and a pending Find-query handoff.

- Added the Top tab with scoped largest-file/folder rankings, configurable result limits, native leaf-folder filtering, paged metadata, and shared Properties menus.

- Added folder, extension and category pie/bar charts with background reports, bounded Other groups, synchronized folder selection, localized legends and keyboard navigation.

- Added the interactive Treemap tab with background rendering, scaled-display support, synchronized tree selection, directory zoom, accessible rectangles, and a flat-colours setting.

- Added the native treemap API with squarified layout, cushion/flat RGBA rendering, spatial hit testing, and read-only zero-copy NumPy rectangles.

- Completed pre-M5 CI quality gates with C++ formatting/static analysis, spelling checks, compiler caches, and Conventional Commit PR titles.

- Added a transactional settings dialog with live system-theme tracking, row density, language, units, scan preferences, duplicate-analysis defaults, and advanced controls.

- Refreshed CI actions and the locked development/documentation dependencies after reviewing the pending automated update PRs.

### Fixed

- Open drop-down lists show all their entries. The last one was cut off, and the frame had broken corners.

- Starting the app while it is already open no longer shows a false error message now and then on Windows.

- The percentage of a fast scan stands beside the progress bar instead of being cut off inside it. The bar keeps moving until the first drive has been read, instead of staying at 0%.

- The table and charts no longer jump up and down or flicker while a scan runs. Opened folders, the scroll position, the zoomed treemap folder and the text in Find now survive the updates of a running scan.

- Scans on Windows now include the contents of OneDrive and similar folders, which appeared empty before. No file is downloaded.

- Scanning several drives as administrator now uses the fast mode for each NTFS drive. Before, choosing more than one drive silently used the normal scan for all of them.

- The fast mode counts symbolic links to folders like the normal scan, and the progress panel shows the average speed of a finished scan.

- On Windows, the window no longer freezes while a scan runs or when the tree scrolls, sorts or changes its selection.

- Closing the app no longer crashes after the Treemap was opened while a screen reader was running.

- The duplicate search now works on whole Windows drives, and its keep rules are available after a search.

- Move and Delete are no longer greyed out when the menu of a row opens during background work.

- Filtering the tree of a large scan no longer freezes the window, and a paused scan no longer redraws it.

- Items that are already in the Trash or Recycle Bin can no longer be moved there again. This reported success, freed no space and lost the original location.

- The packaged app contains the license texts of Python and every bundled package.

- Changing the theme updates windows that are already open. Labels, lists and buttons used to keep the old colours until a restart.

- Empty checkboxes and radio buttons are visible in the dark theme, the Duplicates tab shows full file paths, the Tree table gets most of the width, and volume notices say what their path means.

- The Copy path, Delete to Trash and Delete permanently shortcuts now act on the selected rows. They were listed in Settings but did nothing.

- Duplicate searches stop processing content when an in-flight read returns after cancellation.

- Tree rendering reuses frame colours, font and delegate context while preserving standalone rendering, RTL, selection and disabled text.

- Native mock delays now enforce their minimum steady-clock duration; completed GUI tasks and context menus release captured tree owners promptly.

- Linux wheel compilation with older manylinux headers retains statx mount-root detection through the stable UAPI flag and its supported-attribute mask.

### Added

- Added frozen desktop installers and portable archives for Windows, Linux and macOS, with a macOS command-line installation menu.

- Added portable mode with shared CLI and desktop settings, logs, snapshots and schedules.

- Added release verification for six platform wheels and a clean build from the source distribution.

- Added native scheduler backends and desktop or webhook alert notifications.

- Added TOML schedule specifications, cron previews, and disk-space alerts.

- Added an Export dialog and command for CSV, JSON, HTML, and PDF reports from live and saved scans.

- Added paginated PDF reports with A4 and Letter options, vector charts, and selectable Arabic text.

- Added self-contained HTML reports with ranked files and folders, charts, a treemap, and print styling.

- Added folder refresh for completed desktop scans. It updates one subtree and retains surviving expanded and selected paths.

- Added desktop context menus for opening, revealing, copying, inspecting, moving, and deleting items. Move and delete show protected previews and offer dry runs.

- Added CLI `delete` and `mv` commands with protected previews, confirmation, and dry runs.

- Confirmed native moves with dry runs and destination conflict checks. Cross-volume copies verify POSIX extended attributes and preserve the original on Windows when named data streams prevent a safe copy.

- Confirmed native deletion with Trash or Recycle Bin by default, explicit permanent removal, dry-run reports, and live scan totals updated after removal.

- Read-only plans for future file actions, with protected paths, no-follow identity capture, and expiring one-use confirmation tokens.

- An isolated offscreen GUI self-test with JSON diagnostics and actual frozen-bundle checks on Linux, Windows, and macOS.

- Complete English, Arabic and German catalogs, RTL/native-dialog checks, and exact localized byte-size display.

- Configurable platform keyboard shortcuts with conflict reporting and progress-scoped scan cancellation.

- Debounced literal name search with localized error spans, plus a GUI units selector that reformats cached rows without rescanning or refetching them.

- Windows scan dialog MFT selection and administrator restart, with lossless target forwarding and cancellation handling.

- Five-minute nightly sanitizer fuzzing for MFT records, run lists, and globs, with cached corpora, crash artifacts, and a labelled failure issue linking the failed jobs.

- Windows SID owner lookup for scan results and reports, with cached account names and a native Properties platform API.

- Windows NTFS fast scans with bounded parallel MFT parsing, subtree selection, and an Auto fallback notice on stderr.

- Completion scripts for Bash, Zsh, Fish, and PowerShell, plus a CLI reference generated from the registered commands.

- Native and CLI analysis for largest files or directories, extension totals, and file age intervals.

- CLI scan command with table, JSON, NDJSON, and CSV output, progress on stderr, strict access-error status, partial JSON on interrupt, and optional wall-time and peak RSS statistics.

- NTFS mapping-pair decoding with signed-delta and sparse-extent checks, exact bounded output allocation, 1,000 roundtrip seeds and a sanitizer-backed run-list fuzzer.
- An owned MFT index and pure in-memory tree builder with sequence validation, extension merging, hard-link accounting, subtree selection, exclusions, metafile policy and lossless WTF-8 names; randomized graph tests and a raw-record/tree fuzzer.
- Native Windows elevation detection and an explicit elevated relaunch API with lossless argument quoting and typed cancellation. POSIX reports effective UID and raises `Unsupported` for relaunch.

- Bounded NTFS attribute iteration for timestamps, raw UTF-16 filenames, resident and nonresident streams, sparse/compressed allocation and attribute markers; no parser heap allocations.

- Bounds-checked NTFS v3 record headers and all-or-nothing sector fixups, with synthesized and runner-captured golden records and malformed/unaligned-input tests on every OS.

- Read-only node properties with lazy owner lookup, human flag badges, timestamps and captured volume data; Issues kind filtering, clipboard copy, and exclusive new CSV reports.
- Three-platform Python coverage gates/artifacts and conditional Codecov upload, retaining the existing native model/scanner thresholds.

- Live progress panel with smoothed throughput, shared toolbar controls, elapsed time/current path, bounded estimates, partial-result status, and accessible lifecycle alerts.

- Scan dialog with multiple folder/volume targets, asynchronous directory validation, traversal/exclusion options, atomic saved defaults, and explicit acceptance of forwarded launch targets.

- Main window with lazy Tree/Issues views, background native volume discovery, capacity bars, recent targets, breadcrumbs, live status, and asynchronous scan shutdown.

- Virtual tree table with RTL chevrons, depth percentage bars, original category icons, row navigation, debounced column preferences, and a strict 60-jump repaint budget on ten million native rows.

- A bounded, paged Qt tree table model with correct structural notifications, native column sorting, accessible row descriptions, and selection restoration by node ID.

- A Qt scan controller with asynchronous root validation and result collection, 250 ms progress/diagnostic polling, throttled partial trees, queued startup controls, and recoverable failures.

- Desktop bootstrap with initial Fusion palettes, locale/Qt translator setup, acknowledged single-instance argument forwarding, bounded background tasks, and dated diagnostic logs with copyable error details.

- Native paged tree views with natural sibling sorting, bounded regex/expression filtering, preserved expansion paths, lazy owners, and a typed Python tuple API. Release view budgets and Python sanitizer coverage join the full CI tier.

- Shared typed JSON preferences with atomic saves, corruption backups, v0 migration, and `config get/set/path` commands.
- CLI global options, TOML invocation defaults, one `Exit` enum and cancellation handling that returns exit 130.
- Streaming JSON and NDJSON export, a versioned report schema, and lossless recovery of invalid native names and paths.
- Streaming CSV export with RFC 4180 quoting and Excel BOM and delimiter options.

- Three-platform installed abi3 wheel verification with MSVC on Windows, nightly full CI, explicit PR/full test routing, and incremental Linux contributor setup.

- M1 milestone gates for 1,000 generated scan-accounting examples, full native ASan/UBSan checks, and separate 85% model/scanner line coverage.

- Million-node scanner heap budgets, aligned allocation instrumentation restricted to native tests, mock scan benchmarks, deterministic sparse fixture generation, and Google Benchmark regression comparison.

- Parallel POSIX owner resolution with lazy identity caching, eager scan finalization, and coherent reads during owner-name updates.

- Typed Python scanning API with asynchronous controls, shared tree ownership, classified exceptions, GIL-free waits, and lossless native paths.
- Real-filesystem integration coverage for Unicode names, hard links, link cycles, junctions, permissions, mount boundaries, sparse files, deep directories, wide directories, and long paths.

- Initial Python and C++20 package scaffold with a version command and Qt window stub.
- Cross-platform build, test, lint, type, and dependency-policy checks.
- Contributor and project documentation.
- gettext locale negotiation and Arabic, German, and English catalogue scaffolding.
- Segmented C++ storage with indexed, forward, and reverse iteration.
- Chunked native-name storage, extension interning, and owner identity interning.
- Compact tree nodes, contiguous child ranges, native path reconstruction, and platform-aware path lookup.
- Saturating directory aggregation and incremental deletion updates.
- Locale-aware size formatting and parsing with traditional, IEC, and SI units.
- Temporary filesystem fixtures and a pure expected-totals oracle for scanner tests.
- POSIX directory enumeration, native metadata, volume information, and owner lookup.
- Windows batched directory enumeration, verbatim paths, file identities, reparse-point classification, and volume metadata.
- Local and deterministic mock filesystem backends with injected errors, delays, and call counters.
- Compiled path, glob, hidden, and system exclusions with Unicode-aware matching and a sanitizer-backed glob fuzz target.
- Asynchronous C++ walk scanning with progress, pause/resume, cancellation, immutable partial snapshots, and bounded diagnostic queues.
- Hard-link deduplication, explicit symlink/junction traversal with cycle detection, and filesystem boundary controls.
