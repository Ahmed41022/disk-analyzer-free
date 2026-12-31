# Decision log

Entries are newest-first. Product-owner overrides take precedence over earlier choices.

## D-0140 — 2026-12-31 — Look for updates and install them on request

**Question**

How should the desktop app find and install new versions?

**Choice**

At its start, a packaged app reads `SHA256SUMS.txt` of the latest GitHub release. The file names
the version and the checksum of every package. If the version is newer, the toolbar shows a button.
A copy from the Windows setup program can replace itself: after one click, the app downloads the
new setup program, compares its checksum, closes, and starts it as its last step. The setup waits
for the app to end and opens it again. Every other package gets a link to the download page.

The check is on by default and has a setting. The command line never checks. Qt makes the requests
with the encryption of Windows, because it otherwise loads any OpenSSL from PATH, which crashed
beside the one of Python.

**Reasoning**

The product owner asked for updates from within the app. This changes the rule that only webhooks
use the network. The checksum list needs no separate service, no version file to maintain and no
request limit, and it already belongs to every release. The checksum comes from the same place as
the download, so it finds damaged files but cannot replace a signature.

**Alternatives**

- Install without asking. The app closes for this, which could end a scan or lose its results.
- Use the GitHub API. It allows 60 requests per hour for each address and adds nothing needed here.
- Update the MSI and portable packages too. The MSI is for managed computers, and a running
  portable copy cannot replace its own folder safely.
- Sign updates with a key of the project. This is worth adding together with signed installers.

## D-0139 — 2026-12-31 — Follow the design review before 1.0

**Question**

Which findings of the design review should the 1.0 release contain?

**Choice**

All findings about colours, alignment, tables, fields, views and dialogs, except these:

- The filter keeps the free width of the bar instead of a limit of 720 pixels. A limit leaves an
  empty gap in wide windows and takes space from the field in narrow ones.
- File icons in the tree stay grey. Their colours need a change in the native tree view, which runs
  for every visible row.

Title bars on Windows 11 use the window colour of the app, because Windows tints its own with the
wallpaper. The treemap uses flat colours by default, since names cannot be read on shaded ones.
Saved settings keep their choice.

**Reasoning**

The product owner asked for an independent critique and for its findings to be followed. The accent
is now the blue of the icon, and surfaces differ enough to separate cards from the background.
Contrast limits did not change; the tests now include the warning colour.

**Alternatives**

- Release first and polish later. The first impression of 1.0 would suffer.

## D-0138 — 2026-12-30 — Put all window controls into one bar

**Question**

Do the menu row, the toolbar and the separate Settings button belong together?

**Choice**

One bar holds New scan, Refresh, the search field, the size units, Settings and a menu button. The
menu contains the commands of the File and Help menus and opens with `F10`. Pause and Cancel are only
beside the progress bar. macOS keeps its menu bar and has no menu button.

**Reasoning**

A whole row held two small menus. Settings was the only small button with text. Pause and Cancel
were there twice, and one pair was always disabled without a scan. The product owner found the bar
inconsistent and chose this layout from a drawing in the real window.

**Alternatives**

- Keep both rows and move Settings into the File menu. The empty row would remain.
- Use the menu button on macOS too. It would break the conventions of the system.

## D-0137 — 2026-12-30 — Use neutral greys, a blue accent and the "Drive bars" icon

**Question**

How should the colours of D-0136 change after the product owner found the shades off in both themes?

**Choice**

- Backgrounds, text, borders and scroll bars are neutral greys. Only buttons, bars, the selection
  and the focus use the accent colour, which is blue.
- Folders are yellow in both themes, and scroll bars are thinner and quieter.
- The application icon is "Drive bars" instead of "Mosaic". Its background uses the blue of the app.

**Reasoning**

In the first version every surface had the same violet tint, so nothing stood out, and the pale
accent of the dark theme did not match the icon. The contrast limits of D-0136 still apply, and the
tests now include the scroll bars.

**Alternatives**

- Neutral greys with a stronger violet accent. The product owner preferred blue.
- The first teal background of the icon. It does not match the accent of the app.

## D-0136 — 2026-12-30 — Open the views from a sidebar and show totals in cards

**Question**

How should the main window look for the 1.0 release?

**Choice**

The product owner chose the "Mosaic" icon and the "Dashboard" layout from the proposed designs.

- A list in the sidebar opens the views instead of a row of tabs. The sidebar cannot be closed,
  because it is the only visible way to change the view. `Ctrl+1` to `Ctrl+9` still work.
- Four cards show the total size, files, folders and largest folder. They replace the counts in the
  status bar and the progress panel, which closes after a complete scan.
- Both themes come from one table of named colours. Tests check text at 4.5:1 and outlines, bars and
  selection markers at 3:1.
- The app draws its own folder, file, view and toolbar icons from SVG paths.
- New installations use 32-pixel rows. Saved settings keep their row height.

**Reasoning**

A list keeps all eleven titles readable in a narrow window and in every language. A row of tabs
hides some of them behind scroll buttons there. Drawn icons follow the theme and stay sharp on scaled displays. They also avoid the Windows
shell, which took a noticeable time to answer for the folder icon. The categories in the treemap and
charts keep their colours, which are safe for colour-blind users.

**Alternatives**

- Keep the tabs and change only the colours. A narrow window would still hide some titles.
- Fluent or compact navigator styles. The product owner preferred the dashboard.
- Icon fonts or a Qt theme package. Both would add a dependency and a licence for few drawings.

## D-0135 — 2026-12-30 — Scan cloud folders that are on this computer

**Question**

How should a Windows scan treat the folders of OneDrive and similar providers?

**Choice**

Treat a folder with a cloud tag as an ordinary folder unless its attributes say that opening it
could fetch something: recall on open, recall on data access, or offline together with a cloud
tag. Those folders stay closed entries with the cloud flag. Files are never opened by a scan, and
files that exist only online keep the cloud flag. The fast mode follows the same rule with the
attributes stored on the volume. Deleting and moving still refuse a visible reparse tag.

**Reasoning**

The plan turned every entry with a cloud tag into a file, to avoid downloads. The tag also marks
folders whose contents are completely local. The OneDrive folder therefore appeared empty in
every scan that started above it. The fast mode, which reads the undisguised tags, also skipped
each folder inside it.

On a OneDrive folder with 16 files, of which 12 were only online, the scan now reports the same
files and sizes as the directory listing. The attributes and local sizes of all files were
unchanged afterwards.

**Alternatives**

- Open every cloud folder. Windows documents that this can contact the provider when the listing
  is not complete.
- Keep the folders closed and show a notice. The missing space would still be unexplained.

## D-0134 — 2026-12-30 — Use the fast mode for each volume of a scan

**Question**

How should Auto scan several drives when the fast mode can read some or all of them?

**Choice**

Decide for each volume. Read the volumes that qualify one after another, then scan the other
targets normally into the same tree. A volume qualifies when every target on it does, following
D-0068. If a volume cannot be read, only its targets fall back, and the notice names it. A
notice also names targets that never qualified when others used the fast mode. The scan reports
MFT as its mode only when no target needed the normal scan. An explicit MFT request now accepts
several targets, but still never falls back.

Entries with a reparse tag get the same type as in a directory listing: symbolic links to
folders and cloud folders are not counted as folders.

**Reasoning**

D-0068 allowed one target only, so choosing two drives silently used the normal scan for both.
On a PC with 3.6 million entries, the two fast scans took 9 seconds together and the normal scan
of both drives 61 seconds.

One volume already keeps all processors busy, and its index needs up to 200 bytes per record.
Reading volumes at the same time would add their memory without a clear gain. Hard links can only
connect files of one volume, and each mode detects them separately, so targets on one volume must
use the same mode to count linked files once.

**Alternatives**

- Read volumes in parallel. This helps mostly when one is on a slow disk, for a higher peak of
  memory.
- Use the fast mode for some targets of a volume. Files linked between them would count twice.

## D-0133 — 2026-12-29 — Search a scan target for duplicates even when it is hidden

**Question**

Should the duplicate search skip a scan target that has the hidden attribute?

**Choice**

No. The hidden attribute of the target itself is ignored. Hidden files and folders inside it
are still skipped unless `dupes.include_hidden` is on, and all other barriers still apply to
the target.

**Reasoning**

Windows marks the root folder of every drive as hidden. With the default settings, the search
therefore skipped everything on a whole-drive scan and reported no duplicates. The user chose
the target explicitly, so its attribute says nothing about what to leave out.

**Alternatives**

- Ignore the attribute only for drive roots. A hidden folder chosen as a target would still
  give an empty result without an explanation.
- Include hidden files by default. That adds application data that users rarely want to clean.

## D-0132 — 2026-12-29 — Accept the license expression of NumPy 2.6

**Question**

How should the license check treat NumPy 2.6.0, whose license expression no longer names Zlib?

**Choice**

Add its exact expression, `BSD-3-Clause AND 0BSD AND MIT AND CC0-1.0`, to the list. Keep the
expression from D-0004, because the pinned NumPy 2.5.4 still uses it.

**Reasoning**

The new expression only leaves out one license and adds none. The check installs the newest
NumPy that the package allows, so it failed on every branch once 2.6.0 was published. Exact
matching still stops any other change for a review.

**Alternatives**

- Limit NumPy to versions before 2.6. Users could then not update it, for a change of wording.
- Match parts of an expression, which D-0004 rejected.

## D-0131 — 2026-12-28 — Run hosted macOS jobs side by side

**Question**

How should macOS jobs queue while GitHub has few Macs?

**Choice**

Replace the single queue from D-0099 with five, `macos-lane-1` to `macos-lane-5`. Each job
always uses the same one, and jobs of one workflow that start together use different ones.
Every macOS job needs a lane, including the Intel ones. Keep the runners, steps, limits,
required checks and the retry from D-0103.

**Reasoning**

A job that gets no Mac fails after about 15 minutes, and until then it held the only queue.
On December 28, 14 such jobs blocked it for three and a half of four hours. The three jobs
that did get a Mac needed three to five minutes each. The single queue did not prevent these
failures either, which was its purpose.

GitHub runs at most five macOS jobs at the same time for a personal account, so a sixth queue
would not help. Separate queues do not add Macs: about half of the jobs in an earlier
side-by-side test got none.

**Alternatives**

- Remove the queues. Several pull requests could then ask for more Macs than the account may use.
- Require fewer macOS checks. They find failures that other systems do not.
- Larger hosted Macs, which need an organization with a paid plan.
- A self-hosted Mac. Code from a pull request to this public repository could run on it.

## D-0130 — 2026-12-27 — Prepare the 1.0.0 release

**Question**

Which parts of the release procedure should tools decide, and which should a person?

**Choice**

`tools/bump.py` sets the version and dates the entries that pull requests already added to
the changelog. This replaces the planned git-cliff generation: the written entries explain
changes to users, while commit titles do not. `cliff.toml` stays available for drafts. The tool refuses older versions, malformed
versions and an empty changelog.

Publishing the documentation needs the variable `PUBLISH_DOCS`, like PyPI, so `main` does
not fail while Pages is off. Pin every GitHub Action to a commit. Dependabot keeps updating
them.

Copy the license files of Python and every bundled package into the app, and fail the build
if one is missing. The previous bundles contained only those of Qt, pypdf and the native
libraries. An About window shows the version and opens the licenses.

Enforce the planned coverage of file actions (95%) and of queries, schedules, reports (85%)
in CI. File actions were at 93 to 94% on each system because refusals such as paths behind
links and changed mounts had no tests.

Native coverage counts the native and the Python tests together, as planned, and CI enforces
it: 85% for the engine, 75% for POSIX file access and 90% for permanent removal. Removal was
at 74% because nothing tested an action that is interrupted. The new tests change files in
the middle of an action and check that no file is lost. They also showed that trashing an
entry which is already in the trash freed nothing and replaced the record of its original
place. All three systems now refuse it, and permanent removal remains available.

Task: T10.7

## D-0129 — 2026-12-27 — Separate the user guide from contributor documentation

**Question**

How should the documentation serve people who use the app and people who work on it?

**Choice**

Write task-based guide pages with one screenshot for each tab, and move internal behavior
to a contributor section. Generate every screenshot offscreen from made-up files, in both
themes, so no page shows a real computer. Generate the Python API reference from
docstrings with mkdocstrings, without importing the native module.

Take screenshots on Linux only, because fonts differ between systems. The tool does not run
in CI: small rendering differences would replace every picture without a real change.

Task: T10.6

## D-0128 — 2026-12-27 — Measure every performance target each night

**Question**

How should hosted runners check limits that the plan sets for a reference computer?

**Choice**

Keep the limits in `tests/perf/targets.toml` and fail on a missed or missing value. Scale
only the limits that the plan sets for the reference computer, by a factor from 1 to 4 from
a fixed task that fits in the CPU cache. Larger tasks measured Python's allocator: the same
computer scored twice as slow on Windows as on Linux. Use the 500,000-entry fixture and
report the time for one million entries, because creating a million files takes longer than
the measurements.

Sort siblings by a precomputed 16-byte key whose byte order matches the natural name
comparison, and compare names only when keys are equal. A randomized native test checks the
key against the comparison. Import commands on first use. The build writes
`dafree/_version.py`, because `importlib.metadata` took half of the remaining start time.

Divide the MFT time by the volume's record count, because the scanner reads the whole file
table. The hosted job scans the system drive, which is always NTFS. The same code took
between 2.7 and 8.9 seconds there, although repeated scans on one machine differ by less
than 2%. Read the same file table without parsing it, and add only the time beyond that of
the reference disk to the limit. Reading another part of the disk was tried first and did
not represent the scan. The plan's 3 seconds must still be confirmed on the reference
computer. Keep parsed records in
fixed 64-byte form with their text in shared blocks. Look records up by number in an array,
or in a hash map when a crafted volume has very sparse numbers. A new native test enforces
the plan's limit of 200 bytes for each record, which nothing had measured before.

On macOS, check the walk scan on folders with 55,555 of the fixture's entries. Three hosted
runs over all entries took 5.9 to 6.1 seconds, and others 3.2 to 7.5. Repeated scans of all
entries always read the same 140 MB from the disk, because these Macs cache about 9,000
metadata blocks (`kern.maxnbuf`). That is not the warm scan of the plan. The smaller folders
need half of that cache. Raising `kern.maxvnodes` did not reduce the reads. Report the time
for all entries without a limit, so a slowdown that only affects uncached scans on macOS
does not fail the job. Spread the scans and the benchmark repetitions
over the job, because hosted computers slow down for seconds at a time.

Nine hosted Macs then took 1.8 to 3.8 seconds, but three later jobs needed 5.3 to 6.1 and
missed the limit of 5 seconds. Their processors had the usual speed. On the one that also ran
the system's `du` on the same folders, `du` was more than twice as slow as usual. On hosted
Macs, replace the 5 seconds with 1.3 times the time of `du`, measured around each scan. In
380 comparisons on nine Macs, idle and under load, each group's scans took 0.60 to 0.98 times
as long as `du`. Scans with one thread took 1.5 to 6.2 times as long. The fixed limit missed
some of those on fast Macs. The usual limit is now about 4 seconds, and a slow Mac gets more.
A change in macOS that slows `du` would hide the same slowdown of the scan. The plan's
5 seconds must still be confirmed on a reference Mac.

Fold ASCII letters without the Unicode table. The name filter came within 1% of its limit on
one Mac and now takes less than half of the time there.

**Alternatives**

Sorting in parallel alone would have helped less on small runners and kept the repeated name
comparisons. Fixed limits for each runner type would hide slower runners as regressions.

Task: T10.5

## D-0127 — 2026-12-27 — Make the desktop usable without a pointer

**Question**

How should keyboard focus, file shortcuts and contrast work across the window?

**Choice**

Attach the copy and delete shortcuts only to result views, and apply them to selected
rows while the view owns the focus. Never fall back to the current row, because it can
be unselected. Keep the existing preview and confirmation. Let Tab leave tables and
multi-line editors, and put toolbar buttons in the Tab order without taking the focus on
a click. Scroll areas take the focus only when nothing inside them can.

Treemap keys step through the same largest items that screen readers list. Style rules
add a focus outline for empty lists, flat buttons and default buttons, which Fusion
paints the same with or without the focus. Dialogs use their preferred size unless the
screen is smaller, and the scan dialog scrolls its options. Turn off dock animation.

Check text contrast at 4.5:1 for all enabled text roles and percentage bars. Disabled
text stays below that ratio, as WCAG 2.2 success criterion 1.4.3 permits.

**Verification**

`tests/gui/test_accessibility.py` walks every tab and dialog with real key presses. It
repeats the dialog checks in a process with a 1920 by 1080 screen at 200% scale. A
manual check with NVDA, VoiceOver and Orca is still required by the §12 checklist.

Task: T10.4

## D-0126 — 2026-12-27 — Package and verify frozen desktop releases

**Question**

How should desktop installers share their runtime and be verified across platforms?

**Choice**

Use a single PyInstaller onedir collection with separate GUI and CLI launchers.
Keep Qt libraries separate and include their license notices. Package the
collection as Windows MSI, Inno Setup and portable ZIP, Linux deb, rpm,
AppImage and tar.gz, and a macOS app inside a DMG and ZIP. Require a 90 MB
installed bundle limit and run the actual launchers against isolated scan and
HTML treemap fixtures. Sign only authorized release tags with configured
credentials. macOS signing uses an ephemeral keychain, hardened runtime and
notarization with the platform tools. The app offers a confirmed administrator
request to create the CLI symlink without replacing an existing destination.

**Reasoning**

The launchers share one runtime and preserve replaceable Qt libraries for
LGPL-3.0 relinking. PyInstaller 6.22.3 uses GPL-2.0 with the bootloader exception
and produces the shared runtime. The freeze lock uses Qt for Python 6.11.3 on
macOS for macOS 13 compatibility and 6.12.1 on Windows and Linux. Qt for Python
is available under LGPL-3.0 and other licenses. The lock retains exact hashes
for the platform-specific wheels.

Linux builds use the matching ICU 73.2 source and data archives to build a
smaller data library for the shipped English, German and Arabic locales.
Legacy conversion mappings and transliteration resources are excluded while
the common Unicode data is retained.
The pinned archives carry the Unicode-DFS-2016 license and additional data
notices. The package includes the complete license, source references and
filter. The original ICU code libraries remain replaceable.

The product owner approved glibc 2.39 for Linux ARM64 and retained 2.35 for
x86_64. Ubuntu 24.04 ARM permits a maintained Qt release, avoiding the older
6.8.0 build and its published security advisories. Linux x86_64 remains on
Ubuntu 22.04.

WiX 5.0.2 (MS-RL) and Inno Setup 6.7.4 (Inno Setup License) build the Windows
installers. Linux uses nfpm 2.48.0, appimagetool 1.9.1 and type2-runtime
20251108, all MIT licensed, with pinned asset hashes. The embedded runtime's
notices accompany the AppImage. Check the glibc floor for each Linux target.
A pinned Ubuntu 24.04 image verifies the deb installation.
The rpm requires library sonames because Fedora and openSUSE name the packages
differently. Pinned Fedora and openSUSE Leap images verify its installation.
GTK 3 is only recommended because Qt skips its GTK theme without it.
The MSI and the setup program use separate folders and Start menu entries, so
removing one leaves the other working.
Unsigned dry runs require no release credentials. Native host smoke tests
exercise the packaged launchers and installation paths before publication.

## D-0125 — 2026-12-26 — Update PDF dependency after the security audit

**Question**

How should the optional PDF dependency be updated after the audit finding?

**Choice**

Require pypdf 7.2.0 or newer within the 7.x series and refresh the locked
version. Retain the PDF export and Arabic text-extraction regression tests.

**Reasoning**

The audit reported [CVE-2026-150312](https://github.com/py-pdf/pypdf/security/advisories/GHSA-vxwm-8m4v-3m2w)
for the previously locked pypdf version.
The fixed version remains BSD-3-Clause licensed. The application uses the
public reader and writer interfaces for PDF text mapping.

## D-0124 — 2026-12-21 — Keep portable application data beside the launcher

**Question**

How should portable sessions select and protect application storage?

**Choice**

Use the executable's directory when `--portable`, `DAFREE_PORTABLE=1` or a
regular `portable.txt` marker requests portable mode. Store settings, logs,
snapshots and schedules beneath `data`. Check existing managed paths and write
access before selecting them. Warn and use normal application folders for the
session when portable storage is unsafe or unavailable. macOS app bundles use
normal folders. Bind the chosen paths for the CLI or GUI session.

**Reasoning**

The shared data directory lets the CLI and desktop use the same preferences.
Checking paths and write access avoids following redirected storage and gives
users a clear warning before fallback. Application bundles can be read-only
and are unsuitable for storing mutable portable data.

## D-0123 — 2026-12-20 — Verify Python release distributions

**Question**

How should the release workflow verify the complete wheel and source inventory?

**Choice**

Require one cp312-abi3 wheel for each of the six supported targets and one
matching source distribution. Check wheel metadata, native module headers and
compiled gettext catalogues. Build and install a wheel from the produced sdist
in a fresh environment. Allow PyPI publication only for a matching version tag
when the repository enables trusted publishing and verification succeeds.

**Reasoning**

Platform tags and archive contents can differ from the intended build. A source
build in a clean environment detects missing build inputs and stale cache
dependencies. Manual dry runs can verify the same artifacts without publishing.

The release jobs pin their actions by commit. The MIT-licensed build 1.6.1
frontend creates the source archive. The existing development lock supplies
pytest 9.2.0 and pytest-timeout 2.4.0 for source verification. The BSD-3-Clause
PyPI publishing action uses the `pypi` environment and a short-lived identity
token for trusted publishing.

Build and test the ARM64 wheels on native runners, including Windows ARM64.
The Linux wheel test excludes mount-dependent cases that require privileges
unavailable in the manylinux container. The existing host CI suite retains
those cases.

The Windows cibuildwheel jobs run the native smoke test. CI and release then
install the same repaired wheel in a fresh virtual environment under
`RUNNER_TEMP` using native CPython from setup-python. This environment runs the
full headless wheel suite, including the restricted-token MFT cases. On both
Windows architectures the first dry run's CLI launcher failed under that token
in cibuildwheel's runner-profile environment. [Release dry run](https://github.com/Ahmed41022/disk-analyzer-free/actions/runs/50641163402)

## D-0122 — 2026-12-18 — Report network volume limits and read latency

**Question**

How should the scanner handle network capacity, inode reliability, and timing?

**Choice**

Keep known network mounts visible when capacity probes fail. Count logical
bytes when Linux SMB/CIFS mount options cannot establish server inode
stability. Mark allocation values from network entries as unreliable. Record
only the ten longest network directory reads in the completed scan summary.
Exercise both inode modes with a read-only loopback SMB3 share on the hosted
Linux runner.

**Reasoning**

A remote filesystem can provide names and logical sizes when it cannot provide
reliable allocation or identity data. Bounded read timings help diagnose slow
scans while keeping local traversal and snapshot storage independent.

## D-0120 — 2026-12-18 — Stage schedule edits until Save

**Question**

How should the schedule manager share Settings' save and cancel behavior?

**Choice**

Stage new, edited, and removed schedules until the dialog is saved. Check affected
definitions and OS registrations before applying the batch. Restore the prior
definitions and installation state if applying schedules or saving preferences
fails. Reinstated tasks use the current application launcher. Run Now uses the saved
definition and runs the scan in the background. Deliver Windows and macOS
desktop alerts on the GUI thread. Use the system time zone for cron previews
when its IANA data is available, with a local wall-time preview otherwise.

**Reasoning**

Cancel can discard edits before they reach disk or the OS. Checking the prior
state prevents one window from replacing changes another process made.
Background work keeps the interface responsive during scans and OS registration.

## D-0119 — 2026-12-16 — Check duplicate search cancellation after each read

Question: How should a duplicate search respond to cancellation requested during a content read?

Choice: Count bytes returned by the active read, then check cancellation before hashing or comparing them. Synchronize the native test with the first and final reads of a file and keep the 200 ms completion deadline.

Reasoning: A cancellation request can arrive during a synchronous read. Checking when it returns avoids further hashing, comparison or final metadata validation. Synchronizing with the reader exercises an in-progress read without a timed sleep consuming the cancellation budget.

## D-0118 — 2026-12-16 — Verify the nightly Hypothesis campaign size

Question: How should Nightly verify the 10,000-example property campaign?

Choice: Run the nightly Hypothesis profile on Linux, Windows, and macOS. Test the same properties in four sequential batches of at least 2,500 passing examples each. Derive a separate seed per batch from the workflow run ID. Keep the 120-second timeout. Use one worker in the mock scans feeding find and automatic selection properties. Run the cron oracle with the batch budget in Nightly and 50 examples in ordinary tests. Preserve the other ordinary CI and local example budgets. The unpartitioned nightly profile keeps a 10,000-example limit.

Reasoning: Verify the same property IDs and the generated and targeted example counts in every JUnit report. Reject skips and missing statistics, retain reports and logs, and include property failures in the existing nightly issue on main. Batching leaves time for slower runners within the existing timeout. Both find and automatic selection exceeded the ordinary Windows Hypothesis deadline in two full runs. In two 100-example samples per property using the same seed, one worker reduced the 95th-percentile native scan time from 21.94 to 7.86 ms for automatic selection and from 18.88 to 6.60 ms for find. These properties check completed trees. The integration and GUI cases still exercise automatic worker selection.

Verification: Before integrating cron, all four Windows batches reported 2,500 passing generated examples for each of the four properties. The longest property in a single batch took 51.09 seconds.

## D-0115 — 2026-12-15 — Register and run named scans safely

**Question**

How should the CLI coordinate saved schedules, OS tasks, and output files?

**Choice**

Resolve CLI paths when the schedule is registered. Publish only new schedule definitions by linking a complete file into place. Roll back the definition if OS registration fails. Unregister the OS task before removing its definition. Run at most one instance of each name per configuration directory. Rotate only checksum-valid files with that schedule's generated filenames. Write reports to new paths and expand `{date}` to the local ISO date.

**Reasoning**

OS tasks may use a different working directory. Each command can retry without replacing an existing schedule, and rotated snapshots stay scoped when several schedules share an output directory. Completed scans can produce reports and alerts even when recoverable scan issues are present.

## D-0114 — 2026-12-15 — Register schedules under the local account

Question: How should scheduled scans use native OS services and deliver alerts?

Choice: Use the Windows task folder, per-user macOS LaunchAgents, and Linux user timers or tagged crontab entries. Verify ownership before changing an existing entry. Reject calendar combinations the selected backend cannot express. Use the current Windows account and least privilege by default. Send configured notifications after alerts fire. Webhooks POST to the configured HTTP or HTTPS URL with a ten-second timeout and one retry.

Reasoning: Explicit ownership protects other tasks and user configuration. Native calendar limits can differ, so registration should fail before creating a different recurrence. The scheduler fixture uses a disposable hosted account and a harmless command.

## D-0113 — 2026-12-15 — Persist schedules and match cron previews to calendar rules

Question: How should schedule files preserve scan options and calendar behavior?

Choice: Write one TOML file per schedule under the configuration directory. Validate the schedule before an atomic replacement. Preserve native path strings that TOML cannot encode directly using a tagged UTF-8 representation. Use the recorded scan completion time to pick a baseline, with snapshot creation time and filename as tie-breakers. Cron previews use the input timezone, skip local-time gaps, and preserve both occurrences in a repeated hour. Cron treats Sunday as zero internally and uses either restricted day field to match a date.

Reasoning: The same spec can serve the CLI and desktop. Native paths survive a save and reload. Exact byte and percentage comparisons avoid rounding threshold decisions. Calendar previews follow the documented cron day and daylight-saving rules.

## D-0112 — 2026-12-14 — Use the same export options in the desktop and CLI

Question: How should the desktop and CLI share export behavior across formats?

Choice: Both entry points write to a new path through the same report writer. Scope zero represents the complete scan and a selected row represents one subtree or file. CSV and JSON use depth for traversal, and HTML uses depth for its treemap. PDF ranks entries from the selected scope. Clearing Include files omits individual files from the report while retaining scan totals and chart aggregates. Excel CSV uses the selected application language to pick the delimiter. Exporting a recorded scan reads its saved data.

Reasoning: The shared request gives the same report content for the same scan and options. The writers keep their existing format-specific depth rules. Independent locale selection keeps background exports from changing process settings.

## D-0111 — 2026-12-14 — Keep Arabic PDF text selectable and extractable

Question: How should the report preserve Arabic text in the PDF font maps?

Choice: Render the report with Qt. Use pypdf 6.21.4 or later in the 6.x series (BSD-3-Clause) in the GUI extra to normalize Arabic presentation-form mappings to logical text in the PDF generated by the app. Preserve glyph placement and render charts as vectors. On macOS, prefer the installed Arial Unicode MS and Microsoft Sans Serif fonts, and use their regular weight. Use the same scoped summary and ranking data as HTML.

Reasoning: Qt shapes Arabic correctly for display but can embed presentation forms in the font's Unicode map. Correcting the generated map keeps Arabic folder names available to layout-aware extraction. pypdf is already locked for development validation. Hosted font probes verified Arabic and punctuated Latin names with both macOS faces. The regular weight avoids duplicate extractable glyphs from Qt's synthetic bold.

## D-0110 — 2026-12-14 — Write a standalone HTML report

Question: How should HTML reports handle scope, chart limits, and locale?

Choice: Scope zero includes all scan targets. Ranked tables and charts use the entire selected scope. Depth controls the treemap, with a maximum of 2,000 rectangles. The extension chart groups entries after its largest 15 into Other. The age chart uses the scan completion time. Load the report language independently of the active application language. Create the report at a new path.

Reasoning: Native summaries keep rankings and totals consistent with the app and snapshots. Bounded SVGs keep charts usable in an offline report. Per-report catalogues allow background exports in different languages without changing the interface.

## D-0109 — 2026-12-13 — Refresh a folder against a completed live scan

Question: How should a folder refresh update the scan and preserve what the user was inspecting?

Choice: Rescan the selected live directory in the background and replace its subtree in a new native tree. Preserve the paths that remain selected or expanded, including descendant expansion preferences under a collapsed folder. Enable Refresh for a real directory in the completed scan. A failed or cancelled refresh leaves the prior scan available. Use the existing scan policy for the refreshed folder, and use a full scan when hard-link accounting across the refresh boundary matters.

Reasoning: Rebuilding the native tree preserves contiguous child ranges and recalculates totals while old views finish reading their original tree. The node model retains the scanner's hard-link flags without the cross-folder file identities needed to reclassify links during a folder-only rescan.

## D-0108 — 2026-12-13 — Route desktop file actions through reviewed native plans

Question: How should result views share actions and keep the live scan current after a write?

Choice: Use one context menu backed by the completed live scan and pass the displayed plan and its confirmation token to the native action API. Give each dialog its own plan registry so previews discarded at confirmation do not keep the scan alive. Default to Trash and require the permanent-delete checkbox and an explicit button activation. Recheck affected duplicate groups for a current keeper before context-menu deletion. Rebuild derived views from the updated scan after writes. Moving an item removes it from the source scan when native execution confirms the removal. Refreshing a destination from disk is tracked in T8.6.

Reasoning: The user confirms a concrete selection, and existing protections cover execution even if paths change while the dialog is open. Rebuilding views clears stale rows and totals while retaining the live scan with its confirmed removals.

## D-0107 — 2026-12-13 — Review CLI file actions against a live scan

Question: How should the CLI preview mixed selections and confirm native delete and move plans?

Choice: Check each requested path with the shared protection policy and native no-follow capture. Scan eligible containing folders with owner lookup off. Collapse overlapping scan roots and list paths outside an explicit root or missing from the scan as blocked. Print the preview before confirmation. Apply the same confirmation rules to dry runs. Keep one confirmation token per native plan and report blocked or skipped entries with status 10.

Reasoning: Users can see the exact paths, count, and size before acting. The preview also explains missing and protected entries in a mixed selection. Delete defaults to Trash or Recycle Bin. Move conflicts require an explicit overwrite flag.

## D-0106 — 2026-12-13 — Recheck selected duplicate groups before Trash

Question: How should duplicate reports support automatic selection and safe deletion while respecting the local reader's provenance rules?

Choice: Resolve keep rules against the originating scan tree. Age rules use modification time and folder rules retain every matching member. The desktop freezes the confirmed selection and checks the exact affected group members with the native byte comparator. A selected file must match an unselected member of its original group. Use the same protected Trash plan before and after confirmation. The CLI's `--snapshot` option rescans the recorded targets before reading content.

Reasoning: A snapshot contains recorded paths and metadata. Rescanning gives the local reader current scan evidence. Explicit candidate IDs hold verification to the selected groups, and freezing the plan keeps confirmed paths tied to the final action.

## D-0103 — 2026-12-11 — Rerun jobs that never received a hosted runner

Question: How should CI handle hosted macOS ARM64 jobs that still end without a runner after the shared queue from D-0099?

Choice: Add a `workflow_run` workflow for CI and release bundle verification. When a same-repository run fails, inspect each failed, cancelled or timed-out job except the `ci-success` gate. If every one carries GitHub's "not acquired by Runner" annotation, rerun the failed jobs. Stop after the third attempt. Leave any other failure untouched. Keep `macos-26`, the shared queue, every gate and every threshold.

Reasoning: The scheduled runs on December 8, 9 and 10 failed on unchanged `main` because macOS legs were cancelled before any step ran, while every executed job passed. A manual rerun of the December 8 run passed. Retrying only runs whose failures are all provisioning failures removes that noise without hiding test, build or lint failures.

## D-0105 — 2026-12-08 — Guard metadata during cross-volume moves

Question: How should a cross-volume move handle extended metadata that the original copy did not transfer?

Choice: Copy and verify POSIX extended attributes through the opened entries or a descriptor-relative no-follow symlink lookup. Retain a digest for source removal checks and refuse cross-volume copies when one entry exceeds 64 MiB of extended attribute names and values. On Windows, query streams on the opened source handles and refuse cross-volume copies with named streams or unverifiable stream information. Same-volume renames retain the source object and its streams. Check the Windows destination's ACL capability in the cross-volume dry run as well.

Reasoning: Publication must preserve the data it verifies. An unsupported metadata operation must leave the original available. The Windows copy still requires private destination permissions, and named stream copying needs its own verified implementation.

## D-0104 — 2026-12-07 — Verify cross-volume moves before removing sources

Question: How should file moves honor no-follow operations during copy, publication, and source removal?

Choice: Use native relative renames on the same volume. Across volumes, copy into a private destination workspace, keep link targets as link data, and verify each regular file's size and optional BLAKE3 digest. Preserve modification times and the read-only bit. Confirm that copied source entries retain their recorded identities before deleting them. Publish by relative rename. Windows uses an owner-only destination workspace and requires filesystem ACL support for this path. The newly copied entries retain those private permissions. If removing the source fails after publication, report the verified copy and preserve the remaining source entries for recovery. The live scan removes entries confirmed moved or deleted. Destination refresh belongs to T8.6.

Reasoning: The copy and cleanup keep the original safe while publication is pending. A source record prevents the cleanup from deleting children that appeared or changed after copying. Linux tests use two real filesystems inside a test directory. Native fixtures exercise the copy and guarded removal on operating systems where a second test volume may be unavailable.

## D-0102 — 2026-12-07 — Compare recorded scans in the CLI and desktop

Question: How should the command select a live comparison and how should the desktop handle large diffs?

Choice: The CLI takes two snapshot files or one baseline with `--live`, which rescans its recorded targets with its saved options on the local platform. `--only` selects matching report rows. The desktop allows a second snapshot or the latest completed scan, performs the comparison in the task runner, and pages the native hierarchy. Its status filter keeps ancestor context. The minimum change is an absolute byte threshold, with the existing size parser accepting explicit units.

Reasoning: The same native path matcher supports both entry points. Paging limits Python row objects, and separate signs and arrows make direction visible without relying on color. The CLI leaves sizes and deltas numeric in machine reports.

## D-0101 — 2026-12-07 — Execute confirmed deletes with relative filesystem operations

Question: How should permanent deletion and recoverable trash preserve no-follow guarantees and keep the live scan accurate?

Choice: Reopen the planned anchor and leaf through native relative operations. Recheck their identities before acting. On POSIX, use an exclusive rename into a private staging directory and recheck the staged identity before unlinking. If a failure leaves an entry staged and its old name is occupied, keep the entry and report where it can be recovered. Windows uses delete disposition on the opened entry handle. Skip nested mounts. Permanent deletion can remove ordinary siblings while keeping a mounted subtree. Update live scan totals for the removed entries even when their containing selection is incomplete.

Use same-volume trash locations and exclusive renames. On Linux write the freedesktop recovery record. On macOS use the user's Trash directory for the applicable volume. On Windows use the current user's existing Recycle Bin directory on a fixed local drive and write the paired version-2 record. An unavailable trash preserves the source. Tests use only test-created directories, including a temporary home on macOS and a test-owned bin on Windows.

Reasoning: Acting through the same directory descriptors or handles as the identity checks limits path-replacement races. Trash cannot be implemented with a pathname-only helper under the approved file-action safety model. Dry runs check the operation without creating staging or trash entries. A separate confirmed permanent plan is available when a volume cannot recycle an entry.

## D-0100 — 2026-12-03 — Preserve path changes under equal-size directories

Question: How should native snapshot comparison handle matching rules, pruning and values outside the signed delta range?

Choice: Pair scan roots by their exact recorded paths. Compare child names using the new scan's operating system metadata. Windows and macOS (including the recorded Darwin name) use the existing native simple fold, and other systems compare recorded bytes. Prefer exact spelling within a folded group, then match the remaining spellings in byte order. Report a renamed or moved path as separate Removed and Added rows.

Inspect matched directory pairs through the requested depth before pruning. Keep any ancestor of a surviving change even when its own signed delta is zero or below the minimum. The depth of a scan root is zero. A one-sided or type-changing subtree is an aggregate row. Matched rows use logical size for Grown and Shrunk. Equal-size allocation, recorded flags and file-count changes retain their old/new values. Reject an unrepresentable signed size delta, and leave the percentage undefined when the old size is zero.

Reasoning: Equal aggregate sizes alone cannot prove that two directory trees are identical. A name-sorted merge and an iterative stack avoid filesystem access, per-entry full paths and recursion. The comparison owns the retained nodes and names in separate arenas and reuses the native paged row storage for view operations.

## D-0099 — 2026-12-03 — Queue hosted macOS validation jobs across workflows

Question: How can CI reduce hosted macOS ARM64 provisioning failures during overlapping branch and main runs?

Choice: Use a shared job concurrency group for the macOS C++, Python, coverage, wheel, and frozen app jobs. Enable GitHub Actions' multi-job queue so pending checks wait for the provisioning slot. Keep `macos-26`, all existing steps and limits, and independent groups for other jobs.

Reasoning: Failed jobs on December 1 and 2 ended without an assigned runner or any executed steps. Sending one request at a time reduces the repository's simultaneous demand on the hosted runner pool. During shortages macOS jobs may take longer to finish. Linux and Windows continue in parallel.

## D-0098 — 2026-12-03 — Acquire duplicate-search identities without changing scan storage

Question: How should duplicate analysis establish file identity, bound content reads, and make its digest choices reproducible?

Choice: Acquire device and file IDs from read-only metadata because scan nodes store neither. Compare available scan size and modification time ahead of hashing, then validate native identity and higher-precision time on each open file. Skip flagged aliases, excluded entries, and cloud placeholders. The host reader does not follow the final path component. Require an explicit native reader for snapshots, foreign name encodings and remote scans. Resolve owner filters lazily through the live scan backend after other candidate restrictions. Hidden directories are pruned unless included, same-volume searches group by device, and known rotational scans hash files in device and file-index order using one worker. Other scans use up to eight workers by default. A zero partial budget selects full hashes of shared-size candidates.

Use the existing SHA256-pinned BLAKE3 1.8.2 (Apache-2.0 choice of the upstream dual license) and xxHash 0.8.3 (BSD-2-Clause) targets as static dependencies. The wheel includes their licenses. Adapt Brad Conte's [public-domain SHA-256](https://github.com/B-Con/crypto-algorithms/tree/cfbde48414baacf51fc7c74f275190881f037d32) to fixed-width streaming C++. Check NIST CAVP short and long messages, BLAKE3 reference outputs, and xxHash's canonical format. Represent XXH3-128 in the leading 16 canonical bytes of a 32-byte digest.

Reasoning: Separate metadata and content checks let the existing compact tree and snapshot wire format remain stable. Size and partial hashing reduce disk reads, short-file digests can be reused, and byte comparison separates collisions. Full content reads are bounded to 1 MiB per buffer. Reports carry points-in-time evidence for verified candidates; later file actions still require their own protected plans.

Delivery: Keep T6.4 in one commit under the product owner's one-commit-per-task rule. The native pipeline, operating-system adapters, bindings and acceptance tests need to work together to deliver this task. T6.5 remains a separate task.

## D-0097 — 2026-12-03 — Pair native PR benchmark measurements

Question: How can the PR gate reduce timing drift when unchanged view benchmarks exceed the relative limit?

Choice: Build both revisions before timing. Run the full native benchmark executable once per revision in each of five paired rounds on the same runner, alternating which revision runs first. Keep the raw report from every round. Require one result per case per round and compare the median of the five timings. Keep the existing interleaved CLI measurements, 15% time limit, 10% relative RSS limit, and 120 MiB absolute RSS ceiling.

Reasoning: Earlier CI measured all baseline samples before compiling and timing the head. Pairing the same workload close together reduces the effect of load drift and build order. Existing single-file benchmark reports still work for manual comparisons.

## D-0096 — 2026-12-02 — Verify the filesystem used by Windows MFT tests

Question: Where should the MFT capture and integration tests create their fixtures when a runner drive can use ReFS?

Choice: Share one test-only selector that checks a candidate's Windows volume type and filesystem, then creates a fresh temporary directory on a writable fixed NTFS volume. Prefer the runner's temporary directory when it qualifies, then try local temporary directories and drive roots. The Auto mode test creates its fixture directly under a drive root so it exercises the shallow-scan fallback. Fail with the inspected paths and reasons if no candidate works. Keep the capture, raw scan and restricted-token checks mandatory on Windows CI.

Reasoning: GitHub [announced the rollout of ReFS for Windows runners' D: drives](https://github.com/actions/runner-images/issues/15315) starting November 30. A drive's existence does not establish that it supports MFT. Independent Windows volume checks keep the acceptance tests on the intended filesystem without relying on the application under test or adding a dependency.

## D-0095 — 2026-11-30 — Use scan evidence for empty-entry reports

Question: What should count as empty when a scan contains ignored files, aliases, incomplete metadata or nested empty folders?

Choice: Check descendants in native post-order, with one frame per ancestor. An ignored file can contribute zero evidence of contents only when it has no uncertainty flags. Match ignore names literally and omit them from the zero-byte report. A normal zero-byte file appears in its own report and makes its parent nonempty. Suppress ordinary reports under excluded entries, symlinks, reparse points and mounts. Error-marked entries also make a subtree nonempty. Never list a scan target itself. Rank results by node ID and show the topmost empty folders unless all levels are requested. The CLI defaults to both kinds. Both reports read scan metadata, including from saved snapshots.

Reasoning: The scan can prove emptiness only for the entries it represented reliably. Walking the selected scope once avoids filesystem reads, recursion depth limits and allocating a status slot for every node. The GUI pages existing node metadata and ignores results from a replaced scope or scan. The fixed scan model does not distinguish unflagged special non-directory entries from regular files in this report. The action planner verifies the actual type before allowing a file plan.

## D-0094 — 2026-11-30 — Keep saved scans separate from live results

Question: How should T7.2 display recorded trees, show the date, and handle an occupied save path?

Choice: Open one independent read-only Tree tab and reuse it for subsequent snapshot loads. Keep the live result and its analysis tabs available. List regular `.dafsnap` files in the app's snapshot folder and recently used files during the current session. Report the scan completion time in UTC and the synthetic-root totals from one decoded tree. New CLI and desktop save operations publish exclusively and refuse an occupied destination. POSIX uses a same-directory hard link to publish the flushed file, which requires filesystem hard-link support. The existing Python save default and v1 file layout are retained.

Reasoning: Using one tree gives a coherent date, count and totals even when the source file is replaced by another process. Native provenance governs the disabled Delete action. Exclusive publishing prevents replacement even if a competing file appears while the scan is running. The sidebar and snapshot I/O run off the GUI thread. Cancelled scans keep their partial tree visible, with snapshot saving disabled.

Verification: The full suites ran 677 cases on each platform. Windows passed 668 with nine existing platform skips, and Linux passed 665 with 12 existing platform skips. Both native test targets passed on each platform. The ten-million-row repaint test stayed within its original limits. Ruff, mypy, clang-format, targeted clang-tidy, regenerated native stubs, gettext, and the strict docs build passed.

## D-0093 — 2026-11-30 — Bound Find results and reuse the native predicates

Question: How should Find define its scope, handle ties and limit memory without changing query semantics?

Choice: Include a concrete scope node and its descendants, skip excluded subtrees, and keep hard-link duplicates available to explicit flag searches. Rank by descending logical size and break ties by ascending node ID. Compile once per search and defer owner lookup until other predicates leave a possible match. With a limit, keep bounded ranking heaps and return the exact match count. The GUI shows at most 100,000 IDs and pages their metadata. A newer query cancels obsolete work. Use a mock filesystem with the real native builder for randomized reference checks because the public test builder only constructs flat trees.

Reasoning: Reusing the view evaluator gives both entry points the same comparisons, quoting and owner policy. Keeping exact counts lets the CLI return the correct status even when the limit is zero. Stable ordering and cancellation keep pagination and scope changes predictable.

Verification: All 678 test IDs were retained. Windows passed 669 and Linux passed 666, with the existing platform skips and scroll limits. The saved-snapshot CLI test searches recorded metadata after the fixture's source file is removed. Native suites, lint, formatting, types, generated stubs, localization and strict docs passed.

## D-0092 — 2026-11-29 — Capture action identities during read-only planning

Question: The scan tree does not retain file identities. How should T8.1 build
safe plans without enlarging every node or resolving path aliases?

Choice: Keep the scan layout and collect the full device and file identity for
each eligible selection when preparing its plan. Compare the current entry type,
regular-file size and modification time to the scan. Retain the pinned directory
anchor's identity and the literal relative path with each planned item. Snapshot
trees are blocked through the native provenance property introduced in T7.1.

Add narrowly scoped native metadata capture to T8.1 alongside the Python files
in the plan. POSIX opens ancestors with `openat` and no-follow flags and reads
metadata relative to those descriptors. Windows opens consecutive components
relative to directory handles, asks the kernel for the full file ID and canonical
spelling, and rejects spelling aliases which normalize to a different path. The
existing scan stat helpers with path-based ancestor resolution are unsuitable for
this operation. Keep delete and move execution in their designated tasks.

Treat the listed protections component-wise, including folders whose recursive
selection would enclose a protected path. For macOS apply conservative
case-insensitive canonical comparison to protect default APFS volumes. Known
network and removable volumes return `TRASH_UNAVAILABLE` in a trash plan. Some
removable volumes support trash, but the current metadata cannot prove it.
Unavailable trash never changes the selected mode.

Keep confirmation tokens in a locked registry. Tokens expire after exactly 600
seconds on a monotonic clock and must match the original plan object. Empty plans
cannot be authorized. A move preview requires an existing, safely opened
destination directory and records its identity. The destination can be outside
the scan roots, subject to system-path and source-containment rules.

Reasoning: Holding directory references prevents component changes from silently
redirecting metadata reads through links. The immutable plan binds confirmation
to the objects inspected during planning. A replacement before planning with
identical retained scan metadata cannot be detected by the existing scan model.
Execution must revalidate the captured root and leaf through native no-follow
operations and use the validated directory context for mutations. Python path
checks and a standalone metadata read cannot make future path-based mutations
safe. No new dependencies are required.

Verification: 25 new cases exercise all T8.1 acceptance items, plus selected
parent protection, no-follow symlink/junction metadata and traversal, scan-time
size changes, hard links, native IDs, mount flags, and move destination checks.
The integrated snapshot test saves and loads a real native snapshot and checks
that neither planner reads its paths. With T7.1 integrated, all 693 collected
tests ran on both platforms. Windows passed 684 with nine existing skips, and
Linux passed 681 with 12 existing skips. Both native suites, unchanged scroll
budgets, stub generation and static checks passed.

## D-0091 — 2026-11-29 — Define the v1 snapshot wire format

Question: §2.13 fixes the envelope and section order but leaves header details, string framing, name arena gaps, and read limits unspecified.

Choice: Store scan metadata in the documented JSON object with Unix-second timestamps. Use little-endian `u32` lengths in string tables and include their empty ID-zero entries. Preserve name offsets by zero-filling unused bytes at 1 MiB arena boundaries. Allow a 16 MiB header and 1 GiB expanded body. Use the existing pinned Zstandard 1.5.7 (BSD-3-Clause) as the static codec and include its license in distributed wheels. Identify filename families by `name_encoding` and replace irrecoverable characters when crossing them. Native snapshot provenance disables live owner lookups and gives later file actions a read-only guard.

Reasoning: These choices retain exact same-family bytes, node IDs and metadata with portable endian encoding. Zero padding avoids copying unused arena memory. The reader initially reserves at most 8 MiB of announced decoded space and grows only as valid decompressed bytes arrive. Exact section lengths are checked before allocating node storage. Owner display strings remain available without looking up unrelated host accounts.

Verification: The Windows release benchmark measured five-trial medians of 587.965 ms to save and 295.940 ms to load a 10,564,967-byte snapshot with 1,000,000 nodes. The existing CI performance job enforces the 1.5-second and 25 MB limits. Windows and Linux passed the full suites (539 and 536 tests, respectively), with existing platform skips. Native checks passed in release builds on both platforms and with Linux sanitizers. CI and nightly exercise the sanitizer-instrumented reader against a synthetic seed with no machine-specific metadata.

## D-0090 — 2026-11-29 — Define query literals, units and error spans

Question: How should structured filtering preserve the existing name search and represent ambiguous units, values and native validation errors?

Choice: Match bare words as literal name substrings and use explicit fields for globs. Allow quoted phrases, JSON escapes and pattern-specific backslash escapes. Normalize sizes to bytes in canonical syntax so SI queries retain their meaning when reparsed with default units. Compare date values at system-local midnight and relative ages at the captured parse clock, using 30-day months, 365-day years and whole Unix seconds. Numeric comparisons and text equality use the existing native predicates. Compile comma alternatives as OR. Mark each invalid value or operator in the original Python text, and include native compiler diagnostics for invalid patterns.

Reasoning: Literal matching preserves filenames with glob punctuation. Early validation uses the same PCRE2 allocator and glob compiler as the view, so a rejected pattern leaves the previous filter in place. Native expressions and user grouping each stay within their existing 32-level limit. No new dependency is introduced.

Verification: All 659 collected cases ran on both local platforms. Windows passed 650 with nine existing platform skips. Linux passed 647 with 12 existing platform skips. The existing performance limits, native test targets and lint, type, documentation and translation checks passed. The earlier literal-only parser test now exercises the structured contract while retaining literal punctuation, canonical round trips and error checks.

## D-0089 — 2026-11-20 — Run independent milestones concurrently

Question: The product owner requested parallel milestone work after M5, with at most two helpers. How does this change the original sequential schedule?

Choice: Run M6 search/analysis, M7 snapshots/comparison and M8 file-action safety concurrently in isolated milestone workspaces. Keep tasks sequential within each stream, root review before accepting helper changes, one conventional commit per task and all existing validation/CI gates. Save a local checkpoint after meaningful progress. Coordinate shared native/API contracts explicitly; dependent features wait for their prerequisites. No later milestones are authorized by this scheduling change.

Reasoning: These milestones have independent initial tasks. Isolation preserves reviewable task boundaries and saved files survive interrupted sessions. Parallelism does not waive identity, snapshot provenance, confirmation, no-follow or performance requirements.

## Pending CI jobs

Every §7.3 job is now present in `ci.yml`: `lint`, `cpp`, `python`, `sanitizers`, `coverage`, `wheels`, `frozen-smoke`, `audit`, `docs`, `bench`, `pr-title`, and `ci-success`; additional `tsan`, `fuzz`, and `view-perf` jobs retain their separate required gates. No missing-job rows remain.

Scope assigned to later whole tasks remains explicit: `frozen-smoke` verifies the actual GUI bundle in T4.14; its dual GUI/CLI bundle, installer/archive production, and 90 MB release-size gate remain T10.1. SMB/scheduler integration remains T9.5–T9.7. Native model/scanner line thresholds remain 85% each. This inventory does not claim those later packaging or analysis features are implemented.

Coverage now collects/enforces Python coverage on all three OSes and wires conditional Codecov upload (T4.13). No repository `CODECOV_TOKEN` is configured, so external upload is inactive as allowed by §7.3; local thresholds and downloadable reports remain required.

## D-0088 — 2026-11-20 — Bound age charts and preserve timestamp semantics

Question: T5.6 leaves duration units, interval limits, missing-time navigation and Created availability unspecified. The mock fixture facade also cannot currently supply timestamps for native histogram tests.

Choice: Parse positive whole-number d/w/m/y cutoffs, case-insensitively, with a week of seven days, a month of 30 days and a year of 365 days. Require strictly increasing unsigned-64-bit seconds and at most 14 cutoffs, keeping the existing 16-slice chart bound for 15 intervals plus Unknown. Invalid input preserves the last valid report with an explanation. Use native age_histogram and capture one request clock; future times remain age zero. Show separate size/count charts, retaining true histogram bucket IDs when zero bars are omitted. Never encode bucket indexes as fake tree node IDs.

Infer creation-time availability from native known-file histogram counts because public volume metadata exposes no birth-time capability. Reuse the requested Created report or perform a one-bucket native Created probe; do not walk nodes in Python. Disable Created with an informative tooltip until known and fall back to Modified when unavailable. Missing timestamps stay in Unknown, which is visible and explained but does not navigate because the specified query grammar has no missing-time predicate. Known intervals open the existing pending Find handoff using type:file and relative half-open field bounds; actual execution remains M6. Keep the access-time reliability note, established scopes/coalescing/unit refresh, and no new settings or dependencies.

Append optional Unix-second mtime/btime/atime fields to MockEntry and expose the existing RawEntry members in test bindings, preserving None defaults. This small fixture-only addition allows exact native boundary/availability tests instead of mocking histogram behavior. Scanner timestamp conversion and accounting remain unchanged.

Reasoning: Both charts must describe the same intervals despite independent zero-value filtering. Explicit bounds prevent the reusable chart's slice limit from failing after a valid edit. Native availability probes retain performance boundaries and avoid claiming that missing file metadata proves a platform capability. The pending-query and Unknown behavior keep M6 features out of M5 while stating current limits honestly.

Verification: Retain exactly 539 collected tests. Final full suites passed on Windows (530 passed, nine existing platform skips) and Linux (527 passed, 12 existing platform skips). All 34 Age cases exercise real native timestamps, exact interval boundaries, independent zero-byte size/count mapping, availability/fallback, invalid input, scopes, units, query handoffs, stale/coalesced jobs and recovery. The first full suites caught an untranslated punctuation join in the Unknown accessibility description; replace the complete label/note composition with a translated template in both accessibility text and tooltip, retain the audit unchanged, then rerun the full suites. No tests, markers or thresholds were relaxed.

## D-0087 — 2026-11-19 — Share extension reports and defer Find execution

Question: T5.5 requires a table, chart and navigation into Find, but the query parser and search interface are assigned to T6.1–T6.2. How should the handoff work without implementing later tasks early?

Choice: Prepare one native ext_breakdown report in TaskRunner and share its grouped rows with the table and top-15-plus-Other bar chart. Preserve native extension normalization, ranking, counts and saturated byte accounting. Table percentages divide by the selected scope's native logical-size total; a zero total displays zero percent. Keep zero-byte groups in the table, use localized categories/counts/sizes, and mark unreliable allocation. Retain the established file-parent scope, synthetic root, breadcrumbs, generation/coalescing and unit-refresh behavior. Persist no new settings or dependencies.

Activate an extension row through Return, keypad Enter or double-click to open a read-only pending Find query and scope. Safe suffixes use ext:txt; empty suffixes and unsafe values use JSON quoting. Retain the raw query separately from escaped Qt display text. Pending handoffs reject other scan identities and clear when a new snapshot replaces their tree. The Find page explicitly states that search is unavailable; actual parsing, editing and result execution remain T6.1–T6.2. This completes the navigation contract while keeping the later search engine out of M5.

Reasoning: Two independent native aggregations would unnecessarily traverse the same subtree twice. Grouped metadata already contains everything needed by both views. A visible, honestly labelled pending query provides a testable navigation handoff without presenting fabricated search results. Native suffix rules reject Unicode whitespace and suffixes over 16 UTF-8 bytes; tests for escaping arbitrary query values must use explicit grouped data rather than change those accounting rules. Use floating-point zero for Qt's decimal-formatting overload.

Verification: The complete 505-test collection passed on Windows (496 passed, nine existing platform skips) and Linux (493 passed, 12 existing platform skips), retaining the unchanged scroll budgets. Test safe/reserved/empty extension activation through both Return and Enter, arbitrary query escaping with explicit grouped rows, zero-size formatting, saturated counts, allocation warnings, true scope percentages, a 15-plus-Other chart, scope/unit persistence, stale/coalesced jobs, error recovery, and stale Find handoffs. Correct the whitespace-suffix fixture to native normalization rather than changing the accounting rules. Visual review sets an initial two-to-one table/chart split with a minimum readable chart width.

## D-0086 — 2026-11-19 — Scope and page the Top-N view

Question: T5.4 specifies ranked IDs and selection scope but leaves table columns, file selection, leaf semantics, navigation and request ownership unspecified.

Choice: Reuse api.top_n unchanged, ranking by descending logical size with its existing natural-name/node-ID ties. Keep native folder behavior: the selected scope may itself appear, and leaf_only means no child directory uses at least 1% of its size. Offer Files/Folders, 20/50/100/500 results, and the leaf option only for folders. Display Name, Size, Allocated and Path in NodeListModel, retaining copied node IDs and a lazy LRU of at most eight 64-row metadata pages. Scope a selected file to its parent, default to the single scan target or synthetic root for multiple targets, and preserve breadcrumb scope across tab/unit changes. Enter/double-click selects the result in Tree. Reuse the existing Properties context menu; destructive actions remain M8. Persist no new settings and add no dependencies.

Reasoning: Reusing native ranking preserves existing CLI/accounting behavior and avoids Python tree enumeration. Bounded metadata pages preserve the flat-model contract without allocating one widget per result. Generation/owner checks and one coalesced pending request prevent obsolete scope, option or scan results from replacing the current report. Formatting changes reuse the existing pages. Run the model and GUI-test work in parallel with tab/window integration, then review and verify the combined result before accepting it.

Verification: Cover all four result limits, descendant and file-parent scope, folder/leaf semantics, live unit formatting, full paths, Qt model invariants, bounded lazy page eviction, keyboard activation, clicked-row context identity, new-scan/clear rejection, rapid option coalescing, worker-error recovery and multi-target navigation. Integration tests poll the current table after asynchronous replacement instead of holding a deleted widget. Spell out one percent in the translated leaf tooltip so gettext cannot mistake percent-plus-prose for a printf placeholder. The complete Linux collection passed 471 tests with 12 existing platform skips, including scroll median 6.509 ms/p95 9.504 ms against unchanged limits. Keep the local Windows timing miss separate from the dedicated CI performance verdict; no assertion, marker or threshold is changed.

CI follow-up: macOS did not activate QTableView results on Return through Qt's default key handling. Handle Return and keypad Enter explicitly in the Top table, consuming the event after one activation. Keep the existing keyboard and MainWindow navigation assertions and extend the test to require exactly one activation for each key on every OS; do not special-case or skip macOS.

## D-0085 — 2026-11-12 — Define bounded chart reports and selection scope

Question: T5.3 names ChartSlice and chart_data but leaves slice fields, ties, empty groups, scope and overflow behavior unspecified. How should the charts share native analysis and navigation?

Choice: Add frozen ChartSlice(label, value, node=None, is_other=False) and the six requested ChartKind enum members. Rank positive direct children in C++ with a bounded top-N heap, returning at most top real entries plus a saturating Other remainder. Exclude excluded/hard-link-duplicate entries and excluded scopes; a file has no children. Reuse native extension reports for extension/category charts, operating on grouped rows rather than walking nodes in Python. Match existing unsigned-64-bit saturation for grouped values/remainders, while summing displayed slices in Python for percentages. Stable ties use natural names/node IDs for children and raw extensions/category IDs for grouped reports, independent of locale. Label empty extensions “No extension” and the existing Other category “Other file types” to distinguish it from the remainder. top=0 produces only Other; negative top is invalid. Chart widgets show at most 15 entries plus Other.

Show pie and horizontal bar charts together with localized value/percentage legends and an Okabe-Ito-based palette. Prepare reports through TaskRunner, coalescing requests and rejecting superseded scan, scope and metric generations. The lazy Charts tab starts at a single target or all roots, seeding an existing tree selection on first activation; selecting a file charts its parent directory. Activating a folder slice or parent breadcrumb updates the chart scope and tree selection; the synthetic root has no selectable table row, so it changes chart scope only. Preserve that scope across formatting changes and tab switches: tree detail reformatting must not emit a selection event. Extension/category/remainder slices do not navigate. Reuse node-based breadcrumbs and the bounded Qt graphic-child accessibility helper; arrows, Home/End and Enter/Space navigate/activate slices. Persist no new preferences and add no dependencies. T5.4–T5.6 remain separate tasks.

Reasoning: Direct-child totals partition a folder without counting descendants twice. The existing top_n ranks descendants, so a native child_chart_data helper is needed for direct-sibling ranking. Its bounded heap avoids allocating Python objects for wide directories. The explicit remainder marker keeps a real “Other” category distinguishable and prevents accidental node selection. The existing accounting saturation and formatter range remain consistent. Background generation checks prevent old reports from replacing newer selections, and both charts describe the same immutable data.

Verification: Compare bounded ranking with a full-sort oracle over 2,000 siblings, owning the fixture strings until TreeBuilder copies them. Include zero-byte files in file-count reports, and keep locale changes from reordering equal-value categories. Use monotonic cumulative pie boundaries to avoid negative tiny sectors; unrepresentable sectors remain accessible through the legend and keyboard. Expose actual Qt focusChild/selected state, waiting for real window focus in tests and draining queued widget deletion afterward. The latest complete Linux suite passed all 451 applicable tests (12 existing skips), including the unchanged scroll budget at median 10.462 ms/p95 15.191 ms. Windows correctness passed all 453 applicable tests (nine existing skips), but the existing scroll timing missed its unchanged limit locally. Keep that timing result distinct from the dedicated CI verdict; no test or threshold is disabled.

CI follow-up: Include ostream explicitly in the chart tests for doctest's string_view diagnostics. MSVC exposes the missing stream definition rather than providing GNU's incidental transitive include. Keep every assertion and warning-as-error setting intact.

## D-0084 — 2026-11-11 — Connect the interactive treemap to native scan identities

Question: How should T5.2 handle selection, display scaling, accessibility and the shared menu before file actions exist?

Choice: Create the Treemap tab lazily. Render one immutable snapshot at a time through TaskRunner, coalescing pending requests and rejecting older generations. Resize uses a trailing 150 ms debounce; layout dimensions, padding and minimum rectangle size scale to physical pixels, while mouse coordinates and accessible bounds use logical pixels. Keep the RGBA bytes beside their QImage. Start at the single scan target, or the synthetic root for multiple targets. Double-click directories to zoom and use the existing node-based parent breadcrumb to return. Synchronize node IDs with the tree table, preparing collapsed ancestors in the background and preserving active filters. Reuse the current Properties context menu; deletion/move remains M8 and must use the fd-relative, no-follow C++ remover only. Add the backwards-compatible boolean treemap.flat_colours preference, default false, to the transactional settings dialog. Expose the 50 largest positive-area real rectangles (including the zoom root, excluding OTHER) through Qt's actual accessible interface; rank arrays in the worker and copy metadata for at most 50 entries. Use the existing size/locale formatting for tooltip percentages and accessible names. No new dependencies.

Reasoning: A node ID only belongs to its immutable scan tree, so superseded work must never publish into a new scan namespace. Device-pixel rendering preserves sharpness and hit accuracy on scaled displays. Bounded virtual accessibility children give screen readers useful geometry and names without creating thousands of widgets. Existing Properties actions provide the shared-menu integration without implementing a deferred safety-sensitive feature.

Verification follow-up: Format the localized percent sign into the percentage value rather than placing a literal percent before prose in a gettext msgid; Babel otherwise interprets “% of” as a printf conversion. Coalesce tree-selection requests too, so an older ancestor-expansion job cannot replace a newer selection. Name the synthetic multi-target root “All scan targets” in breadcrumbs, tooltips and accessibility. Tests explicitly flush Qt's queued DeferredDelete events after qtbot teardown, releasing hosted widgets before native module shutdown; no production ownership warning is suppressed. Keep every test and performance limit intact. Local full-suite timing attempts during an active game missed the unchanged scroll budget on Windows and WSL; the machine had roughly 2 GB free RAM and substantial competing CPU use. Report those attempts separately and use the dedicated CI runners for the performance verdict.

## D-0083 — 2026-11-11 — Define immutable treemap geometry and pixel ownership

Question: How should T5.1 represent merged items, clipping, color bytes, and Python ownership where the plan leaves details unspecified?

Choice: Keep the requested 24-byte TmRect and C++ function interfaces. Use OTHER=1 and DIRECTORY=2 flags; OTHER has node=kNone and a parallel count exposed by small_items(index). Add read-only layout width/height accessors so empty-budget layouts still render their requested background. Include the root in the breadth-first rectangle budget; merge omitted siblings into one OTHER rectangle, preserving their combined area. Skip zero-size/hard-link duplicates as specified; order equal-size siblings by node ID. Padding applies on every directory, with header space only below the zoom root. Coordinates and hit bounds are half-open; OTHER hits resolve to the smallest containing real ancestor. Reject negative/non-finite geometry and dimensions beyond int image coordinates; zero dimensions or a zero rectangle budget produce empty layouts. Rasterization samples pixel centers, clips without rescaling, and preserves alpha. Palette integers are 0xRRGGBBAA regardless of host byte order; directory classes cycle by depth and files reuse the existing extension categories. Draw a one-pixel border for rectangles at least three pixels wide/high. Shade each visible pixel once using accumulated ancestor ridge derivatives, ambient 0.35, ridge height 0.15, attenuation 0.65, and the specified (1,2,10) light. The 32-pixel sparse grid keeps broad rectangles in a separate candidate list when they cover more than 64 cells, avoiding huge repeated ancestor entries. NumPy records view immutable native storage with the layout retained as owner; copy mutable options/palettes before releasing the GIL. Add no dependencies and no T5.2 widget. Recreate only the project WSL Python environment following the owner's confirmation that recovery failed, retaining repo-local build/FetchContent caches. Enforce the unchanged strict 100 ms layout and 60 ms render acceptance limits in the existing release-performance CI gate.

Reasoning: A synthetic count cannot fit in the fixed record without confusing real node IDs. Parallel metadata preserves that ABI and supplies the future small-item tooltip. Explicit edge/color rules make hit testing, byte buffers, and zero-copy lifetime independently testable on all OSes. Sparse broad-rectangle handling bounds index expansion without changing the 32-pixel cells. Original implementations follow the published squarified and cushion methods; no third-party implementation is copied.

Numerical/performance follow-up: Round float32 geometry inward so adjacent siblings do not overlap after conversion, and test overlap without a geometric epsilon. Tiny unrepresentable areas may have zero extent; half-open pixel/hit edges use the same stored float32 arithmetic. Use suffix weight sums to avoid catastrophic subtraction for huge/tiny siblings. Cache classifications per interned extension during one layout and avoid re-sorting an already sorted sibling list; the initial 50k layout exceeded its unchanged limit before this optimization. Positive shaded channels round by adding half before truncation, preserving rounding without three per-pixel library calls.

Verification choices: Keep exact uint64 sort keys separately from floating-point layout weights; integer sizes near UINT64_MAX must not become false ties, including when a capped OTHER group overflows uint64. NumPy imports are deferred until rectangle arrays are requested so the new facade does not add array initialization to ordinary CLI/GUI startup. Local Windows default-order runs passed correctness checks but intermittently missed the existing repaint budget after the wider suite workload; isolated repaint checks passed. Verify the complete local Windows suite with the performance module first, asserting its collected node-ID set exactly matches all 419 tests in normal collection. No test, threshold, or repository test order is changed; CI retains its existing separation of correctness and repaint steps.

Task: T5.1

## D-0082 — 2026-11-08 — Close the remaining pre-M5 quality gates

Question: Which recorded CI follow-ups must be completed before stopping the current pre-M5 work, and how should strict analysis handle low-level interfaces mandated by the architecture?

Choice: Complete T0.5's remaining PR-title, clang-format, spelling, compiler-cache and Linux clang-tidy gates. Use clang-format 19.1.7 and clang-tidy 18.1.3 (Apache-2.0 with LLVM exception, build-only), crate-ci/typos v1 (local baseline v1.52.0, Apache-2.0), hendrikmuhs/ccache-action v1.2 (MIT; ccache Linux/macOS, sccache Windows), and amannn/action-semantic-pull-request v6 (MIT). Keep the existing dev CMake preset and all analysis checks/warnings-as-errors enabled. Apply mechanical trailing-return/nodiscard updates, name existing policy values without changing them, initialize ordinary metadata, guard optional result/error access, use checked fixed-array indexing, and avoid unnecessary copies in read-only native helpers. Preserve enum representations, Node's 56-byte/8-byte layout, segmented arena ownership, scan defaults, resource limits and Python interfaces. Retain precise local analyzer exceptions only for externally specified NTFS/Unicode/JSON/kernel layouts, standard C callback/allocator boundaries, required iterator/API roles, intentionally borrowed references, and bounded per-scan state padding; explain each at its source. Keep the validated NTFS filename scratch prefix uninitialized until written to avoid clearing its unused tail per record. Add a regression test for Expected<void,E>'s checked access. Spelling exclusions cover only non-English catalogs, upstream Unicode data, binary fixtures, and documented technical identifiers. The aggregate gate requires the title check on PRs and permits its planned absence on other events. Add no runtime dependencies.

Reasoning: The earlier inventory explicitly deferred these T0.5 obligations; completing M4 alone would leave pre-M5 CI work unfinished. Broad rule disabling would conceal relevant findings. Scoped representation/ABI exceptions retain the existing design while ordinary cleanup makes the configured gate enforceable. Today's scheduled CI/Nightly failures at main 3e04173 were download failures (PCRE2 HTTP 504 and Lychee installation); the same commit passed the previous day. Downloads responded again and the failed runs were retried. Finish and push this current cleanup, then stop before another task as requested.

CI follow-up: The first Windows cached build exposed MSVC C1041 collisions in a shared compiler PDB. Configure embedded object debug symbols (`/Z7`) with `CMAKE_MSVC_DEBUG_INFORMATION_FORMAT=Embedded` and default CMP0141 to NEW for older dependency projects, as required by sccache's documented CMake setup. Keep debug information, MSVC, parallel compilation, and every test enabled; compilers outside the MSVC ABI ignore this setting.

Task: T0.5 follow-up, pre-M5 completion

## D-0081 — 2026-11-06 — Verify the frozen GUI before release packaging

Question: How should T4.14 verify real frozen applications without implementing the later release-packaging milestone or changing the existing full-path root display?

Choice: Add an opt-in offscreen self-test with isolated temporary preferences/logs, no instance IPC, explicit Walk/no-follow scanning, a bounded completion timer, raw model/summary byte checks, one JSON result, and exit 0/1. Reject linked/missing/non-directory roots and invalid uint64 expectations; normalize paths lexically. Verify the first displayed full root path, then its basename against DIR's name, preserving the tested full-path GUI contract. Run the same tests against installed packages and actual PyInstaller onedir GUI executables. Activate `frozen-smoke` on Linux CI and a read-only `release.yml` verification matrix for Linux, Windows/MSVC, and macOS; this workflow cannot publish. Build a console-enabled smoke GUI so JSON stdout is observable on Windows. Keep Qt libraries separately replaceable, include the LGPL-3.0 and incorporated GPL-3.0 texts from GNU's official URLs, and provide matching Qt/PySide source pointers. Restrict the Windows build subprocess's DLL search PATH to Qt, Python, and Windows locations: an unrelated Poppler ICU DLL on the local PATH caused the initial frozen startup failure. Keep generated work/spec files under repo/build and refuse to overwrite a bundle. Activate the already locked PyInstaller 6.22.3 (GPL-2.0 with bootloader exception, build-only). Add its previously omitted macOS-only transitive dependency macholib 1.16.4 (MIT, build-only, PyPI-published wheel/sdist hashes) to the freeze lock after the first macOS job rejected the incomplete hash-locked dependency set. Add no runtime dependencies.

Reasoning: The acceptance test must exercise the delivered native extension, Qt plugins/data, asynchronous scan, and real table model. Reusing identical e2e tests catches frozen-only startup errors. The full dual-executable/windowed bundle, installers, all architectures, signing/publication, and 90 MB size optimization belong to the whole deferred T10.1 task; no existing threshold is lowered. The frozen CI job now exists, so its missing-job inventory row is removed and its remaining packaging scope is listed explicitly above.

Task: T4.14

## D-0080 — 2026-11-06 — Complete GUI catalogs and exact localized size display

Question: How should GUI localization cover formatted sizes and catalog validation without changing CLI output or losing large byte counts?

Choice: Ship complete English, Arabic, and German catalogs, retaining all plural forms and format placeholders. Reuse bootstrap's Qt base translator and locale direction, with tests for native buttons and translator replacement. Localize the numeric part of native size strings through a bounded cached QLocale digit/decimal mapping in the GUI helper; preserve exact uint64 digits, unit labels, and explicitly configured non-default separators. Keep CLI formatting unchanged. Format initial counters through the same locale paths as scan updates. Audit literal widget text, including nested/keyword expressions, with a small symbol allowlist. Require every shipped message/form to be nonempty, non-fuzzy, and valid under Babel checks. Reword the percentage header as “Parent share (%)” because Babel interprets “% of Parent” as an octal printf placeholder. Correct POT timestamp normalization to retain its literal newline escape and test that the normalized header remains parseable. Add no dependencies.

Reasoning: Character mapping preserves native rounding and exact byte integers without converting them to floats. Catalog completeness must be a tested property even though the general checker intentionally reports missing translations as warnings. Reusing the existing Qt bootstrap avoids duplicate translator ownership. ASCII numeric input continues using the existing size grammar; localized output never changes stored native paths or raw export data.

Task: T4.12

## D-0079 — 2026-11-06 — Bind shortcuts without advancing deferred services

Question: How should the complete shortcut registry work before snapshot, export, refresh, and file-action services exist?

Choice: Register stable action IDs and platform-aware Qt defaults, bind implemented window actions, and keep actions for unavailable services disabled. Do not implement file deletion, refresh, snapshots, or exports early. Store overrides as Qt PortableText; an explicit empty value disables the binding. Preserve unknown future action IDs. Expose staged editors and Restore defaults on the Settings Shortcuts page; reject exact and multi-chord prefix conflicts before saving. Suppress both ambiguous bindings if an externally edited settings file already contains a conflict. Apply successful settings changes immediately. Scope Cancel to a separate action owned by the progress panel and its children, so Escape elsewhere cannot cancel a scan. Use Qt standard New/Find/Copy/Save/Open/Preferences sequences and Control-based portable sequences for the remaining platform command keys. Add no dependencies.

Reasoning: A complete registry can reserve the planned interfaces while preserving milestone boundaries and normal editing keys. Sharing the toolbar Cancel action's shortcut context would also make Escape active at the toolbar; a scoped forwarding action avoids that ambiguity. Transactional editing prevents a failed save or Cancel from changing active bindings.

Task: T4.11

## D-0078 — 2026-11-06 — Stage GUI preferences transactionally

Question: Which settings should the first preferences dialog expose while shortcuts and scheduled scans are not ready, and how should edits affect the running application?

Choice: Provide General, Scanning defaults, Duplicates defaults, Shortcuts, Scheduled scans, and Advanced pages. Persist a new `row_density` preference as `compact` (24 px, default) or `comfortable` (32 px), using the existing version-one additive-field behavior. Shortcuts and schedules remain explanatory placeholders until T4.11 and T9.7; duplicate defaults are editable and persisted, but are explicitly for future analysis because the engine is not implemented. Keep all edits in a candidate until OK validates and atomically saves it; Cancel changes neither disk nor live settings/palette. Do not preview draft themes. The running System theme tracks system color-scheme signals; fixed themes ignore them while retaining the latest scheme for a later switch to System. Language changes require restart. Windows NTFS metafile UI updates both persisted aliases; non-Windows keeps them disabled and unchanged. Open the log directory only if it already exists. Add no dependencies.

Reasoning: This exposes preferences already represented by the schema while making the absent services clear. A candidate-save-then-apply order prevents cancellation or failed persistence from partially changing the session. The explicit density values give the tree a small, stable presentation choice without adding per-row state. Append the density field to preserve existing positional constructor arguments. Preserve unchanged raw exclusions against their initial Qt-normalized text, and carry unsupported language values in opaque metadata so QString conversion cannot lose stored data.

Task: T4.10

## D-0077 — 2026-11-06 — Resume the query box before structured query parsing

Question: How should the GUI query box ship while the full query grammar remains deferred?

Choice: Implement a debounced name-substring query shim using the planned `dafree.query.parse` entry point and keep the lexer, structured grammar, and filter compiler in T6.1. Treat outer whitespace as normalization and all other input as a literal, case-insensitive filename or directory-name substring. Escape glob metacharacters when mapping to the existing native name glob filter. Reject NUL with an original Python-character span; keep the last valid filter active when the current text is invalid. Keep query error message IDs untranslated in the parser with the gettext `N_` marker, then translate in the GUI. Store interpolation data in read-only `QueryError.arguments`; Python's reserved `Exception.args` remains the exception argument tuple. The unit selector reformats cached results and details without a native row fetch or scan reset. Add no dependencies.

Reasoning: The GUI can provide useful literal search and unit switching now without committing to partial structured semantics that belong to T6.1. Reusing the native name filter preserves existing filtering behavior, and deferring translation to the GUI keeps the parser independent of selected locale.

Task: T4.9, resumed after M3

## D-0076 — 2026-11-06 — Isolate the repaint benchmark's Qt process

Question: How should the repaint gate run reliably alongside the full local correctness suite?

Choice: Execute the existing ten-million-row, 60-jump repaint scenario in a fresh pytest/Qt process. Preserve every measurement and original assertion in the child; require its success, reject a skipped child, validate the sample counts and timing limits again in the parent, and forward all recorded properties into the parent JUnit report. Use only test-created temporary paths. Retain the median 16.7 ms and p95 33 ms budgets.

Reasoning: The combined local run passed 329 correctness tests but measured a 35.78 ms repaint median after preceding GUI tests shared the session QApplication. The unchanged unprofiled scenario passed repeatedly in a separate process (3.36–3.62 ms median). The new wrapper measured 3.653 ms median and 4.330 ms p95, forwarding all 60 samples to the parent report. CI already invokes the repaint scenario separately from correctness and coverage. A fresh application makes that isolation explicit when running the entire suite together as well; this changes test setup, not the workload or thresholds.

Task: Dependency-maintenance validation follow-up before T4.9

## D-0075 — 2026-11-06 — Review pending dependency updates together

Question: How should the eight pending Dependabot updates be reviewed and integrated?

Choice: Consolidate PRs #1–#4 and #16–#19 into one maintenance PR, retaining their exact package versions and hashes and testing their combined state through every existing CI gate. Update checkout to v7, setup-python to v7, cache to v6, upload-artifact to v7, and github-script to v9. Update platformdirs to 4.14.3 (MIT), filelock to 4.2.7 (MIT), pip to 26.3 (MIT), watchdog to 7.0.0 (Apache-2.0), and python-dateutil to 4.0.0 (BSD-3-Clause), using the installed distributions' declared license metadata. Close the superseded bot PRs only after the combined change passes and merges. Retain the weekly Dependabot schedule and all test thresholds.

Reasoning: These are existing dependencies. platformdirs supplies application paths; filelock and pip support development tooling; watchdog and python-dateutil support the documentation toolchain. The Actions updates remain compatible with the hosted runners and the workflow inputs in use: no removed pip-install input, fork checkout from privileged events, github-script require('@actions/github'), or getOctokit redeclaration is used. Watchdog's pattern changes concern the documentation watcher; dateutil's stricter parser concerns documentation dependencies. Two individual PRs reported native benchmark timing regressions despite leaving all measured C++ code unchanged; rerun their failed checks and require the unchanged performance gates on the combined update as well. Dependency review requests are normal scheduled maintenance notifications.

Task: Dependency maintenance before resuming T4.9

## D-0074 — 2026-11-05 — Nightly failure job links

Question: How should nightly failure reporting complete the requirements in sections 7.3 and 7.5?

Choice: Read the current workflow run's latest job attempts with Actions read permission and include links for failed or timed-out jobs in the existing labelled issue. Keep creation, updates, and closure on the default branch. Retain crash artifacts for 14 days.

Reasoning: Section 7.5 requires failed jobs alongside the run URL. The original failure message linked the full run. Explicit job links complete that reporting requirement, and the retention setting matches section 7.3.

Task: T3.8 reporting follow-up

## D-0073 — 2026-11-05 — Activate staged Windows scan controls

Question: How should the staged T4.7 controls use the M3 services now that their prerequisites exist?

Choice: Enable and persist Windows MFT selection. Wire the existing administrator restart control to the native elevation API, preserving the current roots and keeping the dialog open on cancellation or failure. Source launches use a fixed Python bootstrap to execute `sys.executable` with `-m dafree.gui.app` and the roots. Frozen launches pass roots directly. Keep one application lock and IPC endpoint per data directory and Windows privilege level so an elevated replacement can start while its ordinary parent exits. Disable restart during target validation.

Reasoning: D-0048 deferred this integration until the native MFT and elevation services were implemented. Separate privilege endpoints prevent the new elevated process from forwarding its targets back to the ordinary process during startup. On this Windows virtual environment, `GetModuleFileNameW` identifies the base interpreter while `sys.executable` identifies the environment's redirector. The bootstrap restores the selected environment with a subprocess argument list before starting the GUI module, preserving Windows quoting.

Task: T4.7 follow-up after T3.5/T3.7

## D-0072 — 2026-11-05 — Runner-owned captured MFT fixture

Question: How should the post-T3.5 golden record be captured without including stale record slack?

Choice: Use a Windows test-only helper with the existing raw VolumeReader. Create a deterministic resident file inside a test-created temporary directory, flush it, and identify its record by the full file reference. Verify its sequence, parent, filename, and resident contents before saving that record. Zero unused tail bytes and the corresponding saved USA words while retaining the protected sector stamps. Keep used bytes intact. Independently check fields and hashes in Python. Reject reparse-point ancestors and existing output names. Commit the reviewed capture with its expected JSON and test it on every OS alongside the synthesized records.

Reasoning: The production reader supplies the original protected sector layout. Unused record space can contain stale bytes, so the captured fixture documents its limited redaction. This closes the T3.1 requirement that depends on T3.5 and keeps the synthetic generator reproducible.

Task: T3.1/T3.5 golden-fixture follow-up

## D-0071 — 2026-11-05 — Nightly fuzzing and snapshot dependency

Question: Which fuzz targets can run nightly before the snapshot reader exists?

Choice: Run the MFT record, run-list, and glob fuzzers for 300 seconds each. Seed MFT from the existing synthesized golden records and keep representative glob and run-list seeds in the tracked corpus. Cache each mutated corpus, upload reproducer artifacts on failure, and keep one failure issue for the default branch. Add the snapshot fuzzer with its reader in T7.1.

Reasoning: A snapshot harness requires the actual reader for meaningful coverage. Each available campaign uses the planned per-input timeout and process RSS limit and enforces a 64 MiB individual allocation limit. [LLVM libFuzzer options](https://llvm.org/docs/LibFuzzer.html#options)

Task: T3.8

## D-0070 — 2026-11-04 — Windows owner and Properties API

Question: When should Windows scan results query owner SIDs and resolve account names?

Choice: Keep ordinary enumeration free of security-descriptor reads. Resolve owners by verbatim path when requested by a lazy view, export, or eager scan. Owner Off suppresses lookups. Cache up to 4,096 successful SID-to-account mappings per process, and leave failed lookups retryable. Return the qualified account name through the Python platform API. Expose the Windows Shell Properties call separately from the existing scanner properties dialog. T8 wires the native action into the GUI.

Reasoning: Owner lookup may require a filesystem or domain call. Deferring the first SID query preserves the scan hot path, and sharing successful SID mappings avoids repeated account lookups. [GetNamedSecurityInfoW](https://learn.microsoft.com/en-us/windows/win32/api/aclapi/nf-aclapi-getnamedsecurityinfow) · [LookupAccountSidW](https://learn.microsoft.com/en-us/windows/win32/api/winbase/nf-winbase-lookupaccountsidw)

Task: T3.6

## D-0069 — 2026-11-04 — macOS ARM64 runner capacity

Question: How should T3.5 complete its macOS wheel check after repeated runner allocation failures?

Choice: Run the macOS native, Python, coverage, and wheel jobs on the standard `macos-26` ARM64 image. Keep the abi3 wheel architecture and deployment target and the required checks.

Reasoning: GitHub cancelled the macOS 15 wheel job before it acquired a runner in three attempts. On the next run, the macOS 15 native, Python, and coverage jobs also remained unassigned, blocking the wheel matrix. macOS 26 is a standard ARM64 runner for public repositories. The image change gives the required wheel build and test another route. [GitHub-hosted runners](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)

Task: T3.5 CI

## D-0068 — 2026-11-04 — Windows MFT reader and fallback boundary

Question: How should the scan engine integrate raw MFT reads with the existing walk and cancellation path?

Choice: Try Auto fast mode on one shallow local NTFS target. Allow explicit MFT on a deeper subtree. Requests to follow links or cross filesystems use Walk under Auto and fail in explicit MFT mode. Require an elevated token with enabled Administrators membership for raw access. Read the raw drive read-only and verify the mapping from record zero, consulting a bounded attribute list when the base data attribute does not cover the stream. Process aligned 8 MiB reads through a four-chunk queue and at most eight parser workers. Publish a completed MFT tree only after all parser batches merge. A failed Auto attempt emits FastModeUnavailable and starts the already-prepared walk, while explicit MFT reports MftUnavailable. Cancellation returns the normal partial-root report if the raw scan has no finished tree.

Reasoning: These limits bound in-flight memory and preserve scan policy. A partially parsed index cannot safely replace a complete walk. Report output and notices remain on separate CLI streams. [NTFS volume data](https://learn.microsoft.com/en-us/windows/win32/api/winioctl/ns-winioctl-ntfs_volume_data_buffer)

Task: T3.5

## D-0067 — 2026-11-04 — Shell completion provider

Question: How should the CLI generate compatible scripts for all four planned shells?

Choice: Generate scripts through Click's registered completion classes and set the runtime minimum to Click 8.5, the first release with built-in PowerShell support. Click remains BSD-3-Clause and version 8.5.0 was already locked for development, documentation, and packaging. Generate the command reference from the live Click group through the planned mkdocs-click extension.

Reasoning: One provider handles both script generation and interactive requests. Bash script generation uses Click's base template method so the current host need not have Bash installed. Loading it requires Bash 4.4 or later. The docs track the registered options and subcommands.

Task: T2.6

## D-0066 — 2026-11-04 — Analysis scope, directory leaves, and age cutoffs

Question: How should scoped analysis handle directory leaves, missing times, and reports before snapshots are available?

Choice: Treat scope zero as all roots. Include a selected directory in top-directory results. A directory qualifies as a leaf when no direct eligible subdirectory holds at least 1% of its logical size, rounding the minimum up to a whole byte. For a zero-byte directory, any eligible subdirectory meets the zero-byte threshold. Keep the empty extension group. Age intervals use exclusive increasing cutoffs and a required unbounded final bucket, with missing timestamps in a separate Unknown bucket and future timestamps at age zero. Use 365 days per year. Accept filesystem paths now and connect snapshot input when T7.1 supplies the reader.

Reasoning: These choices make scopes, threshold boundaries, and incomplete metadata deterministic. The final age interval and Unknown bucket account for every eligible file. Keep top ranking separate from the existing sibling sorter after the CI benchmark detected a cold-expansion slowdown with a shared comparator. Snapshot support depends on its planned reader.

Task: T2.5

## D-0065 — 2026-11-04 — Scan report policies and first CLI benchmark baseline

Question: How should the CLI handle access errors, cancellation, and benchmark comparisons when the base revision predates the scan command?

Choice: Keep report data on stdout and progress on stderr. Retain and write the native partial tree after interrupting an active scan. Use exit 4 for access errors under `--strict`. Automatic progress appears on interactive stderr, and explicit `--progress always` enables five-second updates when redirected. Keep platform RSS calls behind the public API facade. Run the first PR's native benchmark comparison and absolute CLI RSS gate, then enforce the relative CLI gates once the base supplies `scan --stats-json`. The executable comparison uses a fixed walk scan so platform strategy selection does not change the workload. The strict CLI test injects an access error through the native mock backend for consistent behavior under privileged runners. The interrupt test waits for the first progress line before its 200 ms delay.

Reasoning: A partial tree is useful to both people and report readers. A base without the CLI cannot supply comparable numbers. Measuring the head on the planned fixture and enforcing the absolute budget provides an initial reference.

Task: T2.2

## D-0064 — 2026-11-03 — CSV dialect and locale-independent report fields

Question: How should the CSV API express scan data and Excel interoperability within the fixed column layout?

Choice: Keep the exact 14 headers and scope behavior. Emit UTF-8 with CRLF, quote fields with delimiters or line breaks, and double embedded quotes. The C++ writer takes an explicit delimiter. The Python facade selects semicolon for Excel mode in a decimal-comma numeric locale unless the caller provides a delimiter. Excel mode adds a UTF-8 BOM.

Choice: Write the fraction of the actual parent's logical size with zero for a scan root or a zero-sized parent. Use roundtrip precision and a reusable classic-locale stream for fractions, since Apple's floating-point `to_chars` requires macOS 13.3 and wheels target 13.0. Keep byte counts as decimal integers, optional metadata blank, and flags in stable pipe-separated order. Share path, UTF-8 validation, timestamp and owner logic with JSON. Repair invalid native text to U+FFFD within the fixed CSV fields. JSON retains the raw hex representation.

Reasoning: The writer produces records that standard CSV readers can parse, with bounded stream storage and no change to the platform support floor. [RFC 4180](https://www.rfc-editor.org/rfc/rfc4180.html) · [Apple C++ library availability](https://developer.apple.com/xcode/cpp/)

Task: T2.4

## D-0063 — 2026-11-03 — Stream JSON with stable native-name recovery

Question: How should v1 encode scope, provenance, native names and streaming guarantees?

Choice: Empty scopes select scan roots. Explicit IDs preserve input order, depth starts at zero for each scope, and filters preserve the stored aggregate totals. Nested JSON includes mode, host, OS, app version, times, cancellation and issue count. NDJSON has one flat row with a path per line. Use stable lowercase type and flag labels and locale-independent numbers and UTC times. Replace malformed native bytes and lone surrogates with U+FFFD, keeping lowercase raw hex for affected names and NDJSON paths.

Choice: Walk contiguous child ranges using parent IDs and a depth counter, with no recursive stack or per-node buffer. NDJSON reuses a buffer for the longest path written. Python writes bounded binary chunks outside tree locks and handles short writes. Resolve optional owner names on demand using the existing native owner cache. The pure `Tree` overload writes owner names already available to it.

Choice: Use Draft 2020-12 with nested and flat row definitions. Run the million-node memory oracle under the existing C++ counting allocator through a Python CTest driver. The gate runs on every native test platform without instrumenting production wheels or estimating RSS.

Reasoning: The writer's storage does not grow with node count. The schema validates both output forms, and the raw fields preserve native names. [JSON standard](https://www.rfc-editor.org/rfc/rfc8259.html)

Validation follow-up: The local MinGW GCC 15.1 full native suite twice hit the shared-lock assertion reported in MSYS2 #25193 while running existing tests. Use the native SRW lock only for this compiler fallback, preserving shared readers and exclusive writers. Other toolchains retain the standard shared mutex. Keep every test and assertion. [MSYS2 report](https://github.com/msys2/MINGW-packages/issues/25193) · [Windows SRW locks](https://learn.microsoft.com/en-us/windows/win32/sync/slim-reader-writer--srw--locks)

Task: T2.3

## D-0062 — 2026-11-03 — CLI defaults and one exit status enum

Question: How should the CLI apply per-invocation defaults while preserving existing settings commands?

Choice: Replace the scaffold `ExitCode` with the single planned `Exit` enum and update all consumers. Parse the TOML file supplied to `--config` as top-level defaults keyed by long global option names, without leading dashes. Explicit flags win, including when they choose the other unit system. Reject unknown keys and invalid values as usage errors. Persistent settings keep their existing storage and commands. An explicit portable request reports the current T10.2 limitation.

Choice: Put resolved options in `CliState` on the Click context. Use table output on a TTY and JSON otherwise, with color only for terminal table output when permitted. Net verbosity is verbose count minus quiet count. Register active operations in the Click context so command interruption cancels the scan and flushes streams before exit 130. Leave actual scan output and partial JSON serialization with T2.2. Run M2 in dependency order T2.1, T2.3, T2.4, T2.2, T2.5, T2.6 so T3.5 can use the real scan command.

Reasoning: Click validates both TOML defaults and command-line values through the same option types. The framework keeps global configuration and interruption handling in one place and retains the CLI contract without introducing scan or portable features early.

Choice: Carry the previously validated full CI routing from T3.1 into the M2 branch. The temporary light tier ended at M4-core, and this branch starts from main before the M3 commits. The branch uses the existing jobs and keeps their full test gates.

Task: T2.1
## D-0061 — 2026-11-03 — Satisfy the Windows fast-mode test prerequisites

Question: How can T3.5 keep its Windows acceptance tests now that the scan command and the native elevation API are still pending?

Choice: Complete T3.7 after T3.4, then complete deferred M2 on its own branch and PR before T3.5. The M2 order is T2.1, T2.3, T2.4, T2.2, T2.5, T2.6 because T2.2 declares both exporters as prerequisites. This revises D-0054's assumed order after M4-core. The hosted runner check and the restricted-token `dafree scan --mode auto` test stay as specified. T3.6 and T3.8 still follow T3.5.

Choice: Keep `platform::is_elevated()` a boolean query and raise `Unsupported` when the process token cannot be queried. Move the existing POSIX query into its planned elevation source and return a typed `Unsupported` for POSIX relaunch. Windows requests consent for the current executable through `ShellExecuteExW` and maps a declined prompt to `Cancelled`. Reuse the existing lossless Windows argument codec and the native exception translator. The portable quoting helper takes arguments after the executable name, preserves empty arguments and doubles backslashes where the Windows parser requires it. The Python caller supplies explicit arguments, including interpreter switches when needed, and controls when to exit. GUI restart wiring stays with Windows scan integration.

Reasoning: T3.5's acceptance criteria explicitly invoke `dafree scan` and require an elevated native token query. Completing the missing prerequisites makes both tests possible without replacing their entry points. A separate pure quoting function lets every OS verify the command line without launching a privileged process. The Windows test also roundtrips the arguments through the OS parser. The SDK APIs are system libraries and add no third-party dependency. [Windows argument parsing](https://learn.microsoft.com/en-us/windows/win32/api/shellapi/nf-shellapi-commandlinetoargvw) · [Shell execution](https://learn.microsoft.com/en-us/windows/win32/api/shellapi/nf-shellapi-shellexecuteexw) · [Token elevation](https://learn.microsoft.com/en-us/windows/win32/api/winnt/ns-winnt-token_elevation)

Task: T3.7 and T3.5 prerequisite order

## D-0060 — 2026-11-02 — Owned MFT indexing and deterministic tree construction

Question: Which ownership, graph, selection and diagnostic policies complete the pure T3.4 interfaces without introducing volume I/O?

Choice: Keep `MftIndex` move-only behind an opaque sparse index keyed by actual record numbers; copy retained names and stream summaries before source chunks are reused. Add a private `index.hpp`, the shared documented `IssueSink = std::function<void(ScanIssue)>` alias, and exact builder friendship in the existing model rather than new public mutators. Parse FILE records after fixups, report BAAD and malformed FILE records, quietly ignore unused signatures/deleted records. Conflicting duplicate IDs are invalid regardless of ingest/merge order. Resolve extension records after all batches merge, including a base reference whose low 48 bits are zero, and check base/parent sequences.

Choice: Radix-order record IDs and bucket parent edges before BFS for deterministic linear graph construction. Retain DOS-only names unless a Win32 name exists for that same parent. Reachable repeated-directory edges report SymlinkLoop and are not traversed twice; unreachable records/components, invalid parent kinds and stale references report Orphaned. Intentional exclusions, reparse pruning and hidden metafile subtrees do not create false orphan reports. Report every issue to a nonempty sink; retain full counts and only the first 1,000 diagnostics in metadata.

Choice: Require live directory record 5. Resolve relative or same-volume absolute subtree paths case/separator insensitively on every OS, then construct the selected BFS tree directly with canonical on-disk spelling and fresh hard-link primaries inside the selection. This performs planned extraction without constructing two full trees. Dedup counts the first included file link; CountAll follows the walk engine's existing flag/accounting policy. NTFS records 0–15 except the scan root, and the $Extend subtree, are System/Hidden by default and disappear with `show_ntfs_metafiles=false`. Include ADS only on request; use primary DATA extents, resident allocation zero and saturating aggregation. Never traverse reparse targets; reject follow-symlink mode.

Choice: Preserve paired and lone UTF-16 surrogates through WTF-8. Reject unsafe tree components (NUL, separators, dot components), while the converter itself preserves all code units. Clamp known timestamps to [1, UINT32_MAX], reserving zero for absent standard information per A9. Apply existing compiled exclusions through a normalized host anchor plus the existing Unicode simple-fold table so pure NTFS behavior is consistent on all OSes; use NTFS attributes for hidden/system exclusions. No filesystem queries or new dependencies.

Choice: Add the planned MFT record fuzzer with a valid synthesized root and a copied mutable candidate record, checking graph/aggregate invariants. Instrument the complete core call graph with libFuzzer coverage, ASan and UBSan. CI smoke uses a separate temporary golden-seeded corpus and 1,000 runs; a 1 MiB harness-input cap bounds each iteration without adding an index input cap. Longer nightly campaigns remain T3.8.

Reasoning: Chunk-independent summaries support later parallel readers safely. Sparse IDs, iterative graph construction and bounded retained diagnostics avoid attacker-controlled dense allocations or recursion. Selection must establish its own dedup primaries and preserve platform-independent NTFS semantics. This task remains pure C++ with no raw-volume, CLI or elevation features.

Task: T3.4

## D-0059 — 2026-11-01 — Correct the MSVC debug-container allocation oracle

Question: Why did T3.3's Windows native CI fail two allocation assertions while all parser values, Linux/macOS tests and sanitizer jobs passed?

Choice: The failing run `41347197640` measured three allocations for an empty successful result and four for a nonempty result, instead of the test's assumed zero/one. Microsoft's [vector source](https://github.com/microsoft/STL/blob/main/stl/inc/vector) allocates checked-iterator proxies during default and move construction; its [hardening documentation](https://github.com/microsoft/STL/wiki/STL-Hardening/93f55c7d1064a03150338f5df76120c61baeabfa) explicitly describes dynamic allocations for iterator debugging. Returning the planned `Expected<vector<Run>, MftError>` inherently includes that vendor bookkeeping. No local MSVC toolchain is installed; the hosted MSVC CI run remains the platform judge.

Choice: Correct the test's cross-platform assumption with an independent empty standard-result factory, containing no decoder, parser work, reserve or element allocation. Measure that same construction/move path's baseline without hard-coded OS allowances. Require the decoder's empty result to have zero capacity and add no allocations above that baseline; require a populated result to add exactly one output-buffer allocation and have capacity equal to its size. Preserve literal decoded-value tests, all malformed-input and over-budget zero-allocation assertions, every existing input vector/seed, and the 64 MiB output limit. Keep MSVC iterator debugging enabled; do not relax compiler checks or disable tests.

Reasoning: Counting required library debug instrumentation as parser/output storage made the original test wrong. The independent baseline still catches extra temporaries, parser allocations, copied payload buffers and repeated vector growth. This corrects the oracle rather than accepting extra output-storage allocations. Production decoding is unchanged.

Task: T3.3 CI validation follow-up

## D-0058 — 2026-11-01 — Checked mapping pairs and a bounded decoder allocation

Question: Which malformed-input, arithmetic, allocation and fuzz-smoke policies complete T3.3's run-list interface?

Choice: Preserve `Run{optional<int64_t> lcn, uint64_t clusters}` and `decode_runlist(span<const byte>)`. Decode little-endian unsigned cluster counts and signed physical-LCN deltas from one to eight bytes. A zero offset width denotes a sparse extent and leaves the previous physical LCN unchanged; physical LCN zero remains valid. Require a zero terminator, ignoring later attribute padding. Reject missing/truncated fields, invalid widths, zero counts, negative physical starts and signed-LCN/cumulative-VCN overflow as OutOfBounds. Volume extents and byte-offset limits belong to the later volume reader.

Choice: Validate/count without allocation in a first pass, then reserve exactly once and decode into the result. Reject decoded output above 64 MiB as Unsupported before allocating, using sizeof(Run) rather than assuming its layout. Empty output needs no run storage and malformed encodings allocate nothing. D-0059 corrects the original zero-total-allocation assumption for empty success: MSVC Debug's standard return container has checked-iterator bookkeeping, measured independently from parser/output storage. This supplies a concrete resource policy for the fuzz target explicitly included in T3.3 and the plan's 64 MiB parser budget; it adds no arbitrary input-size limit to the decoder. Allocation failure for otherwise valid input remains a normal system resource exception.

Choice: Add the planned original run-list fuzzer and a separate temporary seeded corpus to the existing full-CI fuzz smoke job. Compile the decoder itself with libFuzzer/ASan/UBSan, run 1,000 mutations, and cap fuzz inputs at 1 MiB to bound individual smoke iterations. The 300-second nightly campaign and remaining fuzz targets stay assigned to T3.8. Native acceptance uses independent byte vectors plus a test-only encoder across 1,000 deterministic seeds, including signed deltas and sparse extents.

Reasoning: Explicit sign extension and overflow checks prevent undefined arithmetic and invalid disk offsets. Preflight avoids speculative allocations on malformed input and caps successful output without a vector-growth peak above the budget. Sparse encoding and the physical-zero distinction follow mapping-pair fields; no third-party implementation is copied and no dependency is added.

Task: T3.3

## D-0057 — 2026-11-01 — Attribute iterator ownership and bounded optional headers

Question: What constructor, marker fields, view lifetime and validation rules complete T3.2's partial interface without adding disk I/O or later parsers?

Choice: Extend `mft.hpp` with the exact planned attribute types and `AttrIterator(std::span<const std::byte>)`. The caller supplies an already fixed-up record and retains it for any returned runlist spans. Parse the record header once, stop at the attribute end marker or exactly bytes_used, and make malformed-input errors sticky. Add empty attribute-list/reparse tags and `OtherAttr{type}`; resolving lists, interpreting reparse data and decoding runs remain later tasks.

Choice: Names borrow a fixed 255-code-unit array owned by the iterator, valid until its next next() call or destruction. Always copy bounded UTF-16 bytes into aligned storage rather than reinterpret a byte buffer as live char16_t objects, including when the source happens to be aligned. Use memcpy on little-endian platforms and explicit little-endian decoding otherwise. Preserve code units, including lone surrogates, and namespace/flag values. This introduces no heap allocation or dependency.

Choice: Require complete common/form headers, nonzero quadword-aligned attribute lengths, bounded nonoverlapping names and resident values/mapping pairs, and at least one encoded runlist byte. Ignore NameOffset when NameLength is zero, as its value is undefined. Require the 48-byte legacy standard-information prefix and 66-byte filename prefix; nonresident forms of these metadata attributes return Unsupported. Other attribute types remain distinguishable without interpreting their contents.

Choice: For compressed (any low-byte compression flag) or sparse data, read total_allocated only when the actual nonresident header reaches 0x48: the first variable field (nonempty name or mapping pairs) starts at or beyond that offset. Otherwise retain allocated_size from the base header. A long attribute containing a name/runlist after a 0x40-byte header must not misinterpret those variable bytes as total_allocated. Preserve continuation lowest_vcn for the later index. Resident data has logical size equal to value length and zero cluster allocation.

Choice: Convert FILETIME by unsigned division into whole seconds followed by subtraction of the 1601-to-1970 offset. This handles the full uint64 range without signed overflow and floors timestamps just before the Unix epoch. Golden table tests include both sides of second/epoch boundaries.

Reasoning: The plan requires borrowed views and unaligned input support but leaves ownership and construction unspecified. Bounded fixed storage and explicit header extents prevent aliasing, alignment and out-of-range reads while keeping allocation out of the parser hot path. Layout facts are checked against Microsoft's [attribute header](https://learn.microsoft.com/en-us/windows/win32/devnotes/attribute-record-header), [filename](https://learn.microsoft.com/en-us/windows/win32/devnotes/file-name) and [standard-information](https://learn.microsoft.com/en-us/windows/win32/devnotes/standard-information) documentation; no third-party parser code is copied.

Task: T3.2

## D-0056 — 2026-11-01 — Reuse frame state after a Windows repaint gate failure

Question: How should a full-suite Windows repaint failure discovered during T3.1 validation be handled without relaxing the existing GUI budget?

Choice: Preserve the exact ten-million-row fixture, all 60 jumps, real fonts, 1280×720 viewport, actual paint checks, and 16.7 ms median / 33 ms p95 thresholds. The initial Windows run measured 19.5716 ms median / 22.8032 ms p95. Profiling a separate small diagnostic viewport found repeated context lookups in every delegate and text-cache call, plus repeated palette/state queries per row. Read each delegate's shared context once, use its owned font directly, and compute invariant palette/current-index/alternation values once per frame. Change the painter's row text pen only at selection transitions. Preserve standalone delegate behavior, clipping, bounded layouts and font ownership.

Choice: Add pixel-for-pixel shared-frame versus standalone text regressions covering LTR/RTL, selected/disabled colours, two font sizes, clipping and actual nonempty glyph output. After the code change, the unchanged Windows gate measured 5.2967 ms median / 6.8978 ms p95. The final Linux gate measured 6.4630695 ms median / 14.642587 ms p95. These are observed developer-machine results, not a controlled claim that the code change explains the entire timing difference; machine load can vary. Do not retry unchanged failing code or discard the initial result.

Reasoning: The failed full-suite gate must be resolved before advancing tasks. Reusing already-owned frame values removes measured repeated work without adding features, dependencies, per-node storage, or test exceptions.

Task: T3.1 validation follow-up / existing T4.5 repaint gate

## D-0055 — 2026-11-01 — Bounded NTFS v3 headers and atomic fixup validation

Question: Which record boundaries and error policies should T3.1 enforce where the supplied interface leaves details open?

Choice: Keep the exact public RecordHeader/MftError/parse_header/apply_fixups interface in namespace `dafree`. Add a private `core/src/mft/byte_reader.hpp` for shared bounds-checked little-endian reads, accepting unaligned spans and using subtraction-based range checks before access. Decode fields individually; do not reinterpret packed buffers or add dependencies.

Choice: Accept the NTFS v3 fixed prefix through the next-attribute-id storage at offset 0x28 (42 bytes), though that final word is not exposed in RecordHeader. Support word-aligned USA locations including 0x2A and 0x30. Require USA storage before the aligned first-attribute offset and inside bytes_used, and bytes_used <= bytes_allocated <= supplied span. Preserve sequence, link count and unknown flags. Header inspection can use a larger containing span; fixup mutation requires the declared allocation to equal the complete supplied record span.

Choice: Use the plan's caller-supplied power-of-two sector size rather than hard-coding the 512-byte stride described in Microsoft's older multi-sector notes. Reject invalid sector sizes as Unsupported, missing/nonintegral/bad ranges as OutOfBounds, and validly bounded USA-count or sector-marker mismatches as BadFixup. Require usa_count == record_size / sector_size + 1 and keep the full USA before the first sector trailer. Validate all markers before restoring any bytes, preventing partial mutation and overlap with future saved words.

Choice: Generate original deterministic golden bytes/JSON from Microsoft's public FILE_RECORD_SEGMENT_HEADER and MULTI_SECTOR_HEADER layouts; do not import disk dumps. A captured CI-owned fixture record remains explicitly deferred to T3.5. Add no attribute parser, run-list decoder or disk reader in T3.1.

Reasoning: Explicit boundaries prevent unaligned accesses, overflow, truncated reads, and restoration outside a record's declared extent. Verifying before mutation leaves malformed inputs unchanged. The supplied sector geometry remains authoritative while primary layout documentation supplies fixed offsets.

Task: T3.1

## D-0054 — 2026-11-01 — Resume M3 with parallel work inside ordered tasks

Question: What follows completed M4-core, and how should the owner's new request for parallel work interact with task order and temporary CI routing?

Choice: Resume M3 at T3.1, following the explicit “resume it after M4-core” instruction. T2.1–T2.6 remain queued after M4-core and will follow resumed M3; both were deferred past the same boundary without a stricter relative order. Divide independent implementation and acceptance-test files inside the current task, integrate/review centrally, and complete full validation, docs and a task commit before starting T3.2. Use the original one-branch/one-PR-per-milestone rule for resumed M3, preserving owner authorship.

Choice: M4-core is complete on main `b39d472` with all 21 full CI jobs green. Its explicitly temporary light PR tier therefore expires. Run all existing gates for every configured workflow event again: PRs, merge queue, main pushes, nightly and manual runs. Preserve every threshold and assertion, the separate uninstrumented GUI performance step, and job-duration reporting. Keep the existing nightly-only additional Windows/macOS repaint legs.

Choice: The owner's clarified quota limit is the primary worker plus at most two active subagents (three workers total). Reuse completed workers as needed within that cap.

Reasoning: Parallel file ownership increases throughput without bringing later tasks forward. Resuming the explicitly paused milestone first is the narrowest interpretation of the recorded order. Restoring full CI at the stated boundary honors the owner's time-limited exception rather than silently extending it.

Task: T3.1 / M3 resumption

## D-0053 — 2026-11-01 — Validation fixes for minimum mock delays and test method ownership

Question: How should two validation failures discovered during T4.13 be fixed without relaxing timing assertions or hiding native leak warnings?

Choice: The existing Windows native test configured a 10 ms MockBackend delay but measured only 3.3872 ms after the underlying sleep returned. Keep its minimum-delay assertion unchanged. Make the nonzero-delay mock path re-check elapsed steady-clock milliseconds and sleep the remaining interval until the configured minimum has passed. The zero-delay benchmark path adds no clock query, sleep, or allocation. Add minimum-delay regressions at 1, 2, 10, and 25 ms across four tick phases, checking every sample. This repairs deterministic test infrastructure; real filesystem scanner paths are unchanged.

Choice: Patching a method on an individual public Tree instance can restore a bound method into its instance dictionary, creating a self-reference cycle that retains native owners until late interpreter collection. Patch the facade class with an identity guard instead, restoring its unbound method and retaining every original owner/timestamp/volume assertion. Keep native leak diagnostics enabled and reject them in subprocess validation. Use bound main-window slots and opaque action data for property dialogs/context menus, dispose popup menus when hidden, and close owned property dialogs when their window closes. Release background runnable callables/results immediately after delivery so a completed wrapper cannot retain captured native trees; weak-reference regressions cover success and failure without forcing collection. Extend real application shutdown tests to cover open properties during both close and external quit.

Reasoning: A minimum mock delay must be measured against a monotonic clock rather than assumed from one platform sleep. Correct fixture restoration and explicit dialog ownership release native state promptly without forcing collection, disabling diagnostics, weakening assertions, or retrying flaky tests.

Task: T4.13 validation follow-up

## D-0052 — 2026-11-01 — Three-platform Python coverage and optional Codecov

Question: How should the coverage follow-up already assigned to T4.13 land without changing the owner's temporary CI tiers?

Choice: Expand the existing coverage job to Linux, Windows, and macOS on main/nightly only. Run the complete correctness suite under coverage, combine parallel data through the existing source-path aliases, retain XML/JUnit/data artifacts, and enforce §6.7's unchanged thresholds: overall 85%, API/settings/paths 85%, CLI 80%, GUI 70%. Keep the existing independent native model/scanner 85% line checks and native artifacts on Linux. The strict slow repaint test continues in its existing uninstrumented performance step; coverage tracing is not part of a repaint measurement. PR guards and aggregation remain unchanged; 264 event/ref/job/result scenarios verify that policy.

Choice: Wire the plan's Codecov action only when `secrets.CODECOV_TOKEN` exists, with upload failures fatal when enabled. Repository secret names were inspected: no token is configured. Local thresholds and downloadable reports remain mandatory without it, as specified in §7.3; no external dashboard upload is claimed. Record the CI-only dependency `codecov/codecov-action` v5, pinned to resolved commit `04b047e8bb82a0c002c8312c1c880fbc6a999d45`, MIT license (verified from its official v5 LICENSE). It implements the plan's optional report publication, introduces no application runtime dependency, and receives no token while unconfigured.

Reasoning: Native coverage alone did not complete the promised Python coverage follow-up. Independent per-OS Python gates retain all existing tests and thresholds and make platform differences visible. Conditional publication follows the supplied plan without requiring an unavailable credential or weakening local enforcement.

Task: T4.13 / §7.3 coverage follow-up

## D-0051 — 2026-11-01 — Read-only properties, retained issue actions, and clipboard ownership

Question: How should properties and issue exports work before deferred file actions and snapshot features, including undecodable native paths?

Choice: Show the selected node's stored path/type/sizes/counts/three timestamps, human flag badges, and the longest matching captured volume record. Unknown timestamps/volume data show “—”; zero logical size has no allocation ratio. Resolve only the opened node's owner through the existing native API in a worker, retaining cached results and showing an optional-lookup error without hiding other fields. Enter and a Properties-only context menu open the dialog. Do not enable delete/move/reveal actions ahead of their tasks or re-stat paths to invent snapshot metadata.

Choice: Keep the native first-1,000 diagnostic bound and complete count. Kind filtering applies to both “Copy all” and CSV export: these actions operate on all displayed retained rows, not diagnostics that were never retained. CSV uses translated Kind/Path/Message headers, standard comma/newline quoting, UTF-8, and explicit surrogate display escapes. Clipboard text uses that same readable representation, with supplemental raw native strings in MIME data (path bytes with surrogate-pass encoding; issues as ASCII JSON).

Choice: Use Qt-created clipboard storage (`setText` followed by supplemental data on its owned MIME object). A minimal Windows offscreen reproduction showed that transferring a Python-created `QMimeData` crashes at process shutdown despite its ownership flag changing to C++; the Qt-created path exits cleanly. Retain all text/raw-payload assertions and add a real subprocess exit regression. The fix adds no dependency.

Choice: CSV export creates a new report exclusively in a worker. Existing files and final symlinks are rejected rather than overwritten; the save dialog does not present a misleading overwrite confirmation. An I/O error after creation explicitly reports that the new file may be incomplete and leaves it available for inspection. No existing user file is replaced, deleted, or moved, and no path-based cleanup/remover is introduced. M8's trash/confirmation/dry-run and fd-relative no-follow C++ remover requirements remain unchanged for user-file actions.

Reasoning: Stored metadata and lazy owner resolution satisfy inspection without bringing later algorithms or destructive operations forward. Bounded filtered actions match what the user can see. Exclusive report creation protects existing data; clipboard process-exit tests cover a lifetime bug that assertion-only tests missed.

Task: T4.13

## D-0050 — 2026-11-01 — Progress metrics, shared actions, and lifecycle alerts

Question: How should the progress panel coexist with toolbar controls and show estimates before the MFT engine exists?

Choice: Reuse the exact toolbar Pause/Resume and Cancel `QAction` objects in the panel's tool buttons. The panel owns their command connections and state, so a toolbar pause and panel resume operate one controller without duplicate calls or independent toggles. Standalone panels create equivalent actions. Add no controller timer or second scan loop; partial trees retain T4.3's native snapshot delivery and one-second throttle.

Choice: Initialize the files/second EMA from the first positive-duration sample; subsequent samples use alpha 0.3 and monotonic file/time deltas. Ignore duplicate timestamps and reset the baseline if counts/time move backward. Use shared units, locale digits, and a day-preserving duration formatter. Current paths are middle-elided with full escaped accessible text/tooltips. When `est_total` is present, use files plus directories against that estimated record count, clamped into a 0–1,000 Qt range to avoid integer overflow; zero estimates show zero. Unknown totals stay indeterminate. MFT parsing itself remains paused M3 work. Completion stops the animation; cancellation shows the partial badge immediately and retains the actual terminal summary's cancellation status.

Choice: Send Qt accessible Alert events on start and terminal success/cancellation/failure, using the visible status label's accessible name. Progress ticks update ordinary labels without repeatedly announcing alerts. Clear rate history, failure tooltip and partial status on the next scan. Closing continues to use the already tested asynchronous main-window shutdown.

Choice: Correct two new test-fixture mistakes without removing assertions: synthetic progress bytes must obey the public uint64 range, and surrogate failure diagnostics must pass through the controller's escaping before its `Signal(str)` crosses Qt. Drive the real controller failure path for that assertion. Complete pytest-qt deferred widget disposal in a test fixture after its teardown hook, rather than flushing only inside a test body; otherwise a completed suite can retain native Tree/Backend owners until interpreter shutdown. Keep the leak diagnostics enabled and verify child-process output contains none. Native delayed-scan integration verifies shared controls and a cancelled partial result.

Reasoning: Shared Qt actions provide one source of control state without extending the scanner protocol. A bounded percentage range supports native uint64 estimates safely, and lifecycle-only alerts communicate meaningful changes without flooding screen readers. The panel presents existing controller data rather than bringing M3 functionality forward.

Task: T4.8

## D-0049 — 2026-11-01 — Repaint performance after scan-dialog integration

Question: How should T4.7 handle a repaint failure discovered when running the performance test after the full GUI suite?

Choice: Keep the original ten-million-row fixture, 1280×720 viewport, all 60 jumps, actual paint checks, and 16.7/33 ms limits unchanged. The combined Windows run failed at 20.94 ms median / 36.60 ms p95 even though a fresh-process run passed. A four-second idle wait also reproduced substantial slowdown without a scan. Diagnostic measurements found painting dominated elapsed time; no preceding GUI widgets remained, and event processing/GC accounted for little of it. Do not claim a specific operating-system cause from these observations.

Choice: Reduce production painting work rather than changing measurement conditions. Supply one bounded `PaintContext` per frame with owned font/metrics, the current native row, column, primitive state, rectangle, and text colour. Fetch metadata once per visible row and share it across delegates. Reuse row text setup, avoid redundant numeric painter-state saves, and compare a frame's owned font once per delegate. Ordinary Qt delegate calls retain their complete independent path, including borrowed-font ownership handling. Update state only when it changes, preserving Qt option values for custom delegates. A regression verifies one row fetch per painted row; existing selected/alternate-colour, focus, RTL, geometry, and font-lifetime assertions remain intact.

Reasoning: Performance after normal preceding UI work matters. Reducing repeated Qt/Python property conversions and metadata callbacks improves that path without dropping samples, warming pages, disabling GC, or weakening tests. The GUI-plus-performance run then passed at 14.18 ms median / 26.17 ms p95; final full-suite figures are reported with the PR.

Task: T4.7

## D-0048 — 2026-11-01 — Scan-dialog validation and deferred Windows controls

Question: How should T4.7 validate typed roots and present Windows-only choices before paused M3 supplies its engine and elevation services?

Choice: Normalize target paths lexically to absolute paths and check directory metadata in the background runner. Do not resolve symlinks on Qt's thread. Reject missing roots and ordinary files in the picker, deduplicate selected roots, and disable Start while checks are pending. Native scan startup remains authoritative for permissions, overlapping roots, and changes after validation. Folder/volume picks, recent targets, and launch arguments open one modal selection dialog; only explicit acceptance starts the scan. Launch arguments remain raw Python strings.

Choice: Show MFT only on Windows, disabled while T3.1–T3.6 are paused. Preserve Auto/Walk as functional choices, falling back to Auto when a saved default requested unavailable MFT. Show the administrator-restart control when Windows elevation is unknown/not elevated, disabled in the current build; do not fabricate a privilege check or implement T3.7 early. A callable platform seam tests forwarding current targets and quitting only after a successful relaunch; T3.7 must supply the actual default service and enablement. No OS relaunch occurs now.

Choice: Persist defaults only on acceptance, saving an independent snapshot before changing shared settings. Preserve unexposed owner/hardlink/ADS/NTFS policies. The thread control has zero decimal places and exactly represents the full uint32 settings range. Exclusion editors use one glob/path per line for edits; unchanged stored values retain their original raw strings, including surrogate code points and embedded newlines. Target list metadata likewise retains raw paths instead of reading escaped display text. Escape rejects without changing preferences; Enter accepts validated roots through the default Start action.

Reasoning: Metadata can block on a network path and must not freeze Qt. Dialog validation is advisory because the filesystem can change before the native engine starts. Staged, disabled Windows controls honor the owner's reordered milestones without claiming unavailable features work. An atomic preference save must succeed before the dialog launches a scan.

Task: T4.7

## D-0047 — 2026-11-01 — Main-window integration with paused platform features

Question: How should the selected main-window task expose mounted volumes and scan results while Windows privileges, analysis views, and settings actions remain deferred?

Choice: Expose the existing M1 native `list_volumes` implementations through `_core.platform` and the public `api.platform` facade. Release the GIL and serialize mount-table calls because some host APIs use shared scratch storage. Discover volumes through the background runner; show positive-capacity mounts with used/free bars and native network flags. Preserve raw paths in opaque item data and Python-object signals, escaping only their display. Windows capacity probing temporarily suppresses critical-error dialogs and restores the calling thread's previous error mode; a native regression verifies restoration.

Choice: POSIX elevation uses its existing native helper. Windows elevation remains unknown until paused T3.7: the native binding returns `None`, the public facade raises `Unsupported`, and the administrator badge appears only for a known elevated result. Do not implement token queries or relaunch behavior ahead of that task.

Choice: Create Tree and Issues contents on first activation; retain disabled positions for the later analysis tabs and deferred toolbar actions. Show the snapshot directory without implementing M6 snapshot opening. Tree details show metadata until M5 supplies visualizations. Prepare native views in workers, coalescing snapshots and restoring the focused native node when present. Retain the native summary's first 1,000 issues with its complete count. Closing cancels read-only scans and continues servicing queued work before disposing native-backed widgets; subprocess tests cover ordinary close and external application quit. Correct the smoke fixture to flush deferred Qt deletion after widget teardown instead of leaving native objects alive at binding shutdown.

Choice: Align the table's class name with §2.10 (`TreeTableView`) and use its specified compact 24-pixel row height, correcting the earlier component name/geometry during integration. Apply the initial shared unit preferences to table formatting without adding T4.9 unit switching. Re-run the unchanged ten-million-row repaint budget at this geometry.

Reasoning: The sidebar needs a thin facade over already implemented native services, not a second filesystem backend. Explicit unknown privilege state avoids reporting an unavailable Windows query as a negative result. Lazy views, bounded issue retention, and worker-owned preparation keep the shell responsive without bringing deferred tasks forward.

Task: T4.6

## D-0046 — 2026-11-01 — Repaint profiling and local Release compiler correction

Question: How should the table meet the unchanged repaint budget, and how should local Windows Release validation handle an observed compiler crash?

Choice: Profile the actual ten-million-row viewport without reducing its size, jumps, or thresholds. Avoid generic unsupported-role probes and QVariant round trips in Python delegates by sharing the model's bounded tuple pages and display formatting directly. Cache the model's notified row count, keeping strict Qt before/after notifications. Add `row_data` and `display_value` as documented GUI model helpers. Iterate only the viewport's row and column ranges in `TreeTable.paintEvent`, using Qt's own geometry and delegates directly. Qt continues to own scrolling, selection, headers, navigation, and accessibility. Test complete visible-cell coverage and exact Qt rectangles in both directions, plus clearing after collapse.

Choice: Paint supplied palette backgrounds/text directly, retaining the native focus primitive, mirrored chevrons, depth bars, and icons. Prepare the frame font and row backgrounds once, avoiding redundant per-cell font setup and fills; standalone delegates retain their complete paint path. Normalize style-state masks to primitive integers in the paint path, avoiding repeated Python flag allocations. Bound prepared plain-text layouts to 256 per delegate; invalidate them on font change and key them by text, width, and direction. Keep an owned font copy: the font wrapper borrowed from a style option expires after painting. Tests cover that lifetime, cache bounds, selected/alternate colours, focus, and lazy owner resolution when its column is shown. No garbage collection is disabled or excluded from measured frames.

Choice: Correct the performance test's duplicate widget disposal: it manually closes/deletes the table, so do not also register it for pytest-qt deletion. Configure the Windows offscreen Qt plugin to read existing system fonts from `SystemRoot/Fonts`; require a nonempty Qt font database in the performance test on every OS, avoiding a measurement with missing-font boxes. No font is copied or bundled. Retain every assertion and require a real paint event for every measured jump. Record paint counts as well as all durations; no samples are dropped. Explain these fixture corrections in the task commit.

Choice: Local MinGW GCC 15.1.0 crashes in its LTO alias pass on nanobind's `wrap_move` during Release linking. Disable only `_core`'s Release IPO for that exact optional compiler/version combination, preserving Release optimization. All supported compilers, including Windows MSVC and its wheel jobs, retain LTO. The same cached local Release build succeeds after this narrow workaround. No compiler or dependency is changed.

Choice: Make Linux QA fonts explicit with the existing system package `fonts-dejavu-core` (upstream DejaVu 2.37; observed Ubuntu package 2.37-8). Its installed copyright declares the Bitstream Vera font license and public-domain DejaVu changes. It supplies real glyphs to offscreen tests; no font is copied into the repository or redistributed in application artifacts. Windows/macOS use their existing OS fonts. This is a test-system prerequisite, not an application dependency.

Reasoning: Profiling exposed repeated native/Python callbacks in generic cell painting, not a scanner bottleneck. Reusing bounded pages and painting only Qt's visible geometry removes those callbacks while preserving behavior. Owned Qt values avoid invalid borrowed wrappers in caches. A toolchain internal compiler error warrants a narrowly identified build workaround, not a test skip or a lower performance threshold.

Task: T4.5

## D-0045 — 2026-11-01 — Virtual table ownership, preferences, and repaint measurement

Question: How should the table persist columns and expose navigation/actions before deferred settings, file actions, and analysis, and how should the required large-tree repaint test run?

Choice: Use `TreeTable(model, settings, parent=None, *, paths=None)`. Own an otherwise unparented model and retain the table's Python selection-model wrapper so its weak model registration survives resets. Use fixed global row height and per-item scrolling, without resizing, moving, hiding, or allocating individual vertical-header sections. Enabling header sorting preserves the existing native sort; an unchanged sort is a no-op instead of rebuilding millions of rows.

Choice: Header visibility, width, and order update the shared `Settings.columns`, retaining widths while hidden and preserving preferences absent from a subset model. Debounce atomic application-settings writes for 250 ms when paths are supplied, and flush pending changes on close. Without paths, update shared preferences without creating files; the owning main window can persist them. A dirty flag covers timer callbacks, whose single-shot timer is already inactive when it fires. Do not write configuration on every drag movement.

Choice: Implement the specified physical Right/Left expansion/parent navigation, one-level `*`, and ordinary row/page keys. Qt's table default Home/End moves between columns, so override them to reach first/last rows. Enter and Menu emit node-ID action requests for later properties/context wiring; they do not implement deferred file actions. Use Python-object signals for unsigned node IDs. Draw category icons from original geometric code, mirror chevrons and hit regions in RTL, and keep numeric selection contrast. Categories remain `Other` until T2.5; no classification algorithm is brought forward.

Choice: Add `_core.testing.TreeBuilder.flat(root, visible_rows)` in a native testing namespace, exposed through `api.testing.TreeBuilder`. The namespace is a nested binding class so generated abi3 stubs retain its exact typed path without adding a Python package under the extension. The builder creates an exactly sized flat tree in C++ memory with contiguous temporary names and descending file sizes; it uses no MockBackend, Python per-node loop, or filesystem enumeration. The supplied synthetic root is inside each test's temporary directory. Normal tests verify shape, aggregate size, invalid counts, and no filesystem changes.

Choice: The slow performance test uses the actual Fusion bootstrap/stylesheet, 1280×720 table, exactly ten million visible rows, and 60 distinct jumps including both ends. Each measured interval includes scrolling, synchronous viewport repaint, and pending Qt events. Require an actual paint event in every sample. Record all 60 durations, median, and nearest-rank p95 in JUnit; retain the unchanged median ≤16.7 ms and p95 ≤33 ms assertions. Build a Release extension before the explicit CI performance step: Linux Python 3.12 on main, plus Windows/macOS on nightly. PRs never run it; heavy checks remain main/nightly only. No new dependency is introduced.

Reasoning: Explicit ownership avoids Qt wrapper lifetime surprises, and stable row geometry keeps viewport work independent of total row count. Debounced application-owned persistence keeps UI interaction responsive. Measuring actual paint delivery prevents a hidden/offscreen no-op from passing the budget. The fixture namespace is testing infrastructure required by the plan, separate from production scanning and future analysis.

Task: T4.5

## D-0044 — 2026-11-01 — Native structural previews and Qt model selection

Question: How can Qt receive correct before-change row ranges when the planned native expansion methods return counts only after mutation, and how can an otherwise standalone model retain table selection?

Choice: Add pure native `expansion_count(id)` and `collapse_count(id)` queries. They count eligible descendants or the visible removal span without sorting, populating sibling caches, resolving owners, or modifying expansion preferences. The model brackets native mutation with `begin/endInsertRows` or `begin/endRemoveRows`, rather than changing the tree before notifying Qt. Add native `expand_children(id)` for the specified one-level operation, avoiding a Python traversal. Preserve existing descendant expansion preferences. Update §2.5's interface accordingly. These additions do not change existing budgets or introduce a dependency.

Choice: Retain the source facade as the read-only Python `TreeView.tree` property for individual path/parent lookups. Add `TreeTableModel.bind_selection_model` so the table can explicitly register its external Qt selection model. Hold that registration weakly and restore visible selected/current node IDs after reset, dropping filtered-out nodes. A failed option change still ends the reset and restores the previous selection. Cache only fifty 200-row native pages, clear them on structural changes, and return immediately for unsupported Qt roles.

Choice: Keep the native 15-field tuple for `ROW_ROLE`; an actual `QModelIndex.data()` regression verifies the Qt boundary preserves its surrogate string and uint64 maximum size. Escape surrogates only in display/accessibility/tooltip strings using the existing diagnostic display helper. Use native flags for file/folder descriptions. Extension categories remain `Other` until deferred T2.5. Tests dispose Qt models, signal connections, and strict model testers before native binding leak checks.

Reasoning: Qt requires accurate old row counts during its about-to-change signals. Preview queries satisfy that contract while retaining native ownership of enumeration and sorting. Selection is owned by a view, so explicit registration avoids searching global widgets or inventing a second selection store. No user-file action or later milestone algorithm is introduced.

Task: T4.4

## D-0043 — 2026-11-01 — Scan-controller startup, failures, and partial trees

Question: How should the selected polling interface avoid GUI blocking and report failures before deferred settings/main-window tasks?

Choice: Run native `start_scan` as well as `take_result` through `TaskRunner`. Inspection found root `stat_root` and volume discovery are synchronous in the native constructor; releasing the GIL alone would still block Qt's event loop. Snapshot the request before submission, retain pause/resume/cancel requests made during startup, and reject a second start while startup, scanning, or final collection is pending. Final result consumption and failure cleanup wait/join only in a worker.

Choice: Add `failed = Signal(str)` to the planned controller interface and update T4.3's plan declaration. Startup and result errors cannot be represented as `ScanResult` without weakening the typed `finished` contract. Reset to idle before emitting either terminal signal, so a listener may start another scan. Distinguish this controller's generations/jobs when using a shared runner. Injection of the existing native `Backend` and an optional shared runner is a constructor/testing seam, not a Python filesystem backend.

Choice: Poll every 250 ms, drain at most 1,000 live issues per tick, forward notices, and request partial trees every fourth tick with a monotonic one-second lower bound. `partialTreeReady` carries the existing public `api.Tree` facade over its shared native handle; do not add a second Python TreeHandle class. Deliver terminal progress and a final diagnostic drain after background result collection and before `finished`, covering diagnostics that arrived at the completion boundary. Unexpected polling failure cancels/consumes the handle in a worker before releasing it.

Choice: Use one active scan per controller, with one controller intended per window. The persisted settings schema defines no parallel-scan switch, and its dialog remains deferred, so do not invent that setting now. Main-window buttons/actions remain later M4-core tasks. Extend the existing GUI smoke file with bootstrap plus one real test-owned temporary-file scan so Windows/macOS PR checks exercise the new path without running heavy fixtures. Native delayed mocks cover the named progress/cancel/pause acceptance tests. Tests explicitly flush Qt DeferredDelete events when disposing controllers, preventing test-owned backends from surviving until native binding shutdown; no leak warning is suppressed.

Reasoning: These additions fill the interface's missing asynchronous failure path and preserve the owner-approved milestone order. All tree enumeration stays in C++; the controller only polls the public API and passes shared snapshots onward. The one-second bound covers timer jitter as well as nominal four-tick scheduling.

Task: T4.3

## D-0042 — 2026-11-01 — Bootstrap before deferred GUI settings and actions

Question: What should application startup implement before the deferred settings/RTL tasks and later main-window actions?

Choice: T4.2 applies Fusion, the persisted initial light/dark/system palette, gettext locale, available Qt base translators, and initial layout direction. Live theme switching, settings dialogs, complete GUI translations, and RTL refinement remain deferred. Every new custom UI string uses `_()`. Public `main(argv)` takes explicit arguments after the executable name; `dafree gui` passes an empty list so its Click subcommand token is not forwarded as a target. Validate the optional Qt runtime before reading user configuration, including when the bootstrap module is cached.

Choice: Use a `QLockFile` in the application data directory and a user-access-only `QLocalServer` endpoint. Hash the data-directory identity into a short endpoint name in Qt's temporary directory (named pipe on Windows), avoiding Unix socket path limits. Messages are bounded ASCII-escaped JSON arrays, retaining native surrogate characters without normalization. Use a Python-object signal to preserve them across Qt. The first instance acknowledges delivery before the second exits. Bootstrap activates the first window and retains its latest launch arguments; actual target opening belongs to later main-window actions. Tests exercise actual second processes while servicing the first process's Qt event loop, with both config and IPC locations in test-created temporary directories.

Choice: Disable age-based lock expiry with `setStaleLockTime(0)` while retaining Qt's PID/host checks. This follows [Qt's long-lived lock guidance](https://doc.qt.io/qt-6/qlockfile.html#details). The live-lock integration test deliberately ages the lock file before launching its peer; no test waits for an expiry timeout or bypasses locking.

Choice: Background callables use an owned `QThreadPool` capped at four workers. Internal completion/failure slots run on the owning GUI thread before emitting the specified public signals; arbitrary task IDs, including unhashable objects, are preserved. Native calls remain behind the existing public API. Unhandled main/thread Python exceptions are logged and delivered to a non-blocking error dialog with Copy details.

Choice: Escape surrogate code points in displayed exception text before transporting it through Qt string signals. A regression reproduced `bad-\ud800` being truncated to `bad-` by QString conversion; the GUI/log now retain the explicit `\ud800` diagnostic spelling. Keep pending launch arguments in a Python list on the window, avoiding QVariant string-list conversion. Native paths, result objects, and forwarded argument lists remain unchanged and lossless. This is display formatting, not filename normalization.

Choice: Select the dated UTF-8 log at launch, keeping a session's diagnostics together in that file. Keep its launch-date log plus six newest other dated regular app logs, including when the clock moved backward. No runtime rollover timer is specified or introduced. Retention and stale IPC/lock cleanup are application-owned housekeeping, separate from operations on user-selected scan targets. Touch only the named application namespace; reject linked data/log directories and today's linked log path, leave old links/unrelated files untouched. M8's explicit confirmation/trash/dry-run and fd-relative no-follow C++ remover requirements remain mandatory for user-file actions. Initial path/permission failures propagate rather than silently redirect application storage. Attach bootstrap state to the QApplication only after successful initialization, so a failed log open leaves no partial object behind.

Reasoning: These choices implement the selected bootstrap task without enabling deferred settings, action, or localization features. A delivery acknowledgment prevents a short-lived second process from losing its message before the first accepts it. Qt wraps Fusion in QStyleSheetStyle when CSS is active; the palette test temporarily removes CSS to inspect the actual base style rather than incorrectly expecting the wrapper's object name to be Fusion.

Task: T4.2

## D-0041 — 2026-11-01 — Enforce the owner's main/nightly-only heavy tier

Question: Should manual branch or merge-queue runs inherit all heavy jobs just because they are not PR events?

Choice: No. Until M4-core completes, full CI is enabled only when the ref is `refs/heads/main` or the event is the nightly schedule. Main manual runs are full; manual branch and merge-queue runs use the same light tier as PRs. Keep lint, the full Linux correctness suite, cross-platform C++ correctness, and Windows/macOS GUI smoke required on that tier. Retain every heavy job, wide fixture, performance threshold, and sanitizer assertion on main/nightly. The aggregation gate permits only the named full-tier skips when the full-tier flag is false; a skipped job on main/nightly still fails the gate.

Reasoning: D-0030's broad non-PR guard also enabled manual branch validation, exceeding the owner's explicit main/nightly-only instruction. Two one-off T4.1 branch runs exposed the D-0040 fixes, but do not justify changing that instruction for later groups. Correct both workflow routing and the decision log rather than treating the earlier assumption as authorization. This entry supersedes D-0030's manual-branch and merge-queue full-tier exceptions.

Task: T4.1 CI verification / owner-requested temporary policy

## D-0040 — 2026-11-01 — T4.1 full-CI fixture and build corrections

Question: How should full validation exercise invalid native names on macOS and build the sanitizer extension on a fresh runner?

Choice: APFS rejects the invalid UTF-8 filename used by the view codec test (`EILSEQ`). Keep the same row, option-roundtrip, glob, and regex assertions on every OS. On macOS supply that name through the native MockBackend, representing an imported or remote tree; retain real filesystem creation/scanning on Linux and Windows. This fixes an incorrect test-fixture assumption without skipping or weakening a test.

Choice: Let pip install the build requirements declared in `pyproject.toml` in its normal isolated build environment for the CI sanitizer extension. Its previous `--no-build-isolation` command failed because the dev lock does not install scikit-build-core. Keep the instrumented native build directory inside the repo and retain every sanitizer test and option. No new runtime dependency is added.

Reasoning: The first full branch run exposed these two issues after the PR-tier checks passed. A filesystem's filename restrictions do not limit which lossless names the native view can receive. Honoring declared build requirements makes a fresh CI build reproducible without assuming a contributor's existing environment.

Task: T4.1 CI verification

## D-0039 — 2026-11-01 — PCRE2 activation and view verification

Question: How should native regex filters meet their compilation limit and run against lossless filenames?

Choice: Activate the already pinned **PCRE2 10.46**, **BSD-3-Clause WITH PCRE2-exception**, for the view evaluator. This is the exact SPDX expression in its upstream `LICENCE.md`; correct the earlier abbreviated dependency label and allow only this exact expression in the license checker. Link only the static 8-bit library with Unicode support, three-byte internal links, PIC, and JIT disabled. Keep upstream tools, archives, headers, and manuals out of application wheels; install that license as `dafree/licenses/PCRE2.txt`. No new dependency is introduced beyond the plan's declared dependency.

Choice: Limit the pattern and live compilation allocations to 1 MiB, including compiler workspace; use case-insensitive UTF/UCP matching with invalid-subject-UTF support so valid filename fragments remain matchable around native invalid bytes or lone surrogates. Invalid patterns and exhausted compilation/match budgets raise explicitly. Matching has bounded heap and step counts. Each filter worker reuses its match and long-glob workspace; the scanner's existing glob interface remains unchanged.

Choice: The `sanitizers` job retains the full native GCC ASan/UBSan suite with leak detection, and adds Python unit/integration suites against a Clang-instrumented extension with its matching ASan runtime preloaded. CPython leak detection is disabled as specified in §7.3. The Qt pytest plugin is disabled for those non-GUI suites; no test is deselected for that reason. Existing TSan and fuzz gates remain required; TSan now also runs the view suite. A separate release `view-perf` job enforces the unchanged strict 150 ms and 2 ms budgets on main/nightly, with five repetitions and reports retained as artifacts. Heavy jobs stay off PRs under D-0030.

Reasoning: PCRE2 is the planned permissively licensed native regex engine. Explicit resource failures avoid silently hiding matching files. Real cold-cache expansion and a tail window in exactly ten million visible rows exercise the acceptance criteria without timing fixture generation or warming the sibling cache. The full CLI comparison `bench` job remains pending T2.2.

Task: T4.1 / assigned sanitizer follow-up

## D-0038 — 2026-11-01 — Tree-view ownership and reordered analysis prerequisites

Question: How should T4.1 expose lazy owners and row categories before deferred analysis and GUI tasks?

Choice: Preserve the planned immutable-snapshot `TreeView(tree, options)` constructor, whose owner names come from cached metadata. Add an overload taking the original `TreeHandle` and backend; Python always uses this overload, retaining coherent reader locks and lazy owner context after the original facade is dropped. Add a copying `options()` accessor (Python property) so later sort handlers preserve filters and unrelated options. These additions are reflected in §2.5. Do not mutate a genuinely const tree through the snapshot constructor or create a separate lock for an existing mutable owner context.

Choice: Stage only the shared `TimeField` and `ExtCategory` declarations in `analysis.hpp`/API types. Extension categorization and other T2.5 algorithms remain deferred; row category is `Other` until that task. No query-text parser or GUI feature is included. Filters match names against the target basename and path globs against its full path. Unknown times fail ordered comparisons and may be selected by `Eq 0`. Registered owners with empty unresolved placeholders display as `None`; only cheap-predicate candidates force owner lookup.

Choice: Keep expansion preferences when collapsing or changing filters. Eligible ancestor rows are retained but filtering does not automatically expand paths. Store visible references in indexed blocks of 512 with an implicit treap and direct node-to-block mapping, avoiding shifts of every subsequent visible row on expansion. Cache sibling sorts in the planned 256-entry LRU. Use the shared analysis `ThreadPool` singleton (one worker per logical CPU) with disjoint-word filter writes; small filters run inline. Every binding that can block releases the GIL, and `rows()` constructs the planned 15-field tuples directly in C++.

Choice: Register native worker shutdown with Python's `atexit` before DLL unloading. Joining live workers from a Windows DLL static destructor can deadlock under the loader lock; a subprocess regression must complete both filtering and interpreter exit. Native-only programs retain ordinary RAII shutdown.

Reasoning: Owner resolution already mutates through the scan's `TreeHandle`; retaining that handle prevents competing reader locks and stale ownership lifetimes. The accessor avoids Python duplicating mutable option state. Staging required value types supports the owner-approved order without implementing deferred analysis. Indexed blocks make deep scrolling and local expansion independent of the length of the visible tail.

Task: T4.1

## D-0037 — 2026-10-31 — T2.7 settings before the CLI framework

Question: How should T2.7 run before deferred T2.1, and what fills the unspecified nested settings and v0 schema?

Choice: Register only `config get/set/path` on the existing Click scaffold; keep its existing exit enum until the single `Exit` replacement in T2.1. Use typed JSON-native dataclasses for columns, scan defaults, duplicate defaults, window state, and treemap options. Column IDs mirror the nine T4.5 columns; owner and extension start hidden. Duplicate filter defaults persist nullable query text, with parsing/evaluation deferred. These models store preferences only and implement no duplicate, treemap, or portable features.

Choice: Treat unversioned/v0 JSON as the same named fields without schema metadata; retain known values, supply typed defaults, and save as v1 on the next explicit write. Reject unknown fields, bool-as-int errors, invalid enum choices, non-finite numbers, invalid native numeric ranges, nonpositive column/window dimensions, duplicate column IDs, and empty column lists. Keep the first ten recent targets. Future schema versions raise without renaming or overwriting their file. Corrupt JSON/UTF-8/type data is renamed to a timestamped backup, adding a suffix if a backup already exists. JSON escapes preserve raw filesystem surrogate characters.

Choice: The portable path detector remains a stub with the planned signature; explicit portable requests fail rather than silently write outside portable storage. The documented test-only `DAFREE_CONFIG_DIR` override contains all application directories. Default paths use platformdirs with `appauthor=False`. No directories are created by detection or `config path`.

Reasoning: The owner explicitly selected T2.7 before T2.1 and deferred the algorithms/portable tasks. A strict shared schema gives CLI and GUI one format without adding another framework. There is no shipped legacy settings format to infer beyond v0's missing version, so the migration avoids invented renames. Atomic sibling-file replacement follows a flush and fsync; failed saves preserve the previous document and remove only the newly created temp file.

Task: T2.7

## D-0036 — 2026-10-31 — Linux setup and installed catalogue data

Question: Which pip installation mode makes the Linux quick setup work on a clean checkout while keeping native rebuilds incremental?

Choice: Use an ordinary `pip install ".[gui]" --no-build-isolation -Cbuild-dir=build/python-dev`, with FetchContent cached under ignored `.deps`. Repeat the pip command after edits. Preserve the same Python environment path when recreating it. On WSL the Python environment may live on the Linux filesystem; native build and FetchContent paths remain inside the repository. Leave editable catalogue lookup as a documented follow-up for deferred T4.12.

Reasoning: Inspection of a fresh editable installation confirmed gettext resolves `src/dafree/i18n/locales`; a clean checkout has no tracked compiled `.mo` files there. Ordinary installation loads the catalogues produced by the build from the installed package, without copying generated data into the source tree. This changes the setup recipe rather than skipping translation tests. Different interpreter paths can legitimately invalidate scikit-build's native cache.

Task: T0.5 Linux contributor setup follow-up; T4.12 editable catalogue lookup

## D-0035 — 2026-10-31 — manylinux statx header compatibility

Question: How should Linux wheels retain mount-root detection when manylinux_2_28 headers omit `STATX_ATTR_MOUNT_ROOT`?

Choice: Interpret the stable Linux UAPI mount-root attribute value `0x00002000` through a small private compatibility header, intersecting the attributes with the kernel's supported-attribute mask. Assert agreement with the named constant when newer headers provide it. Add a native regression test that needs no Linux headers and runs on all three OSes. Keep the directory-fd-relative syscall and fstatat fallback unchanged.

Reasoning: The first real manylinux wheel build exposed this missing-header constant; Windows MSVC and macOS wheels already passed installed-wheel testing and ABI audits. Disabling mount detection or raising the Linux baseline would change the plan's behavior. The constant is a public ABI value, not copied implementation code. This is a build compatibility fix, not a change from path-based to fd-relative metadata, so the requested conditional before/after enumeration benchmark does not apply.

Task: T0.5 wheel CI follow-up / T1.7 compatibility

## D-0034 — 2026-10-31 — Prerequisite PR and persistent Linux builds

Question: How should the requested prerequisites fit the new PR groups and Linux setup?

Choice: Put the CI/doc prerequisites in a separate `ci-wheels-and-m4-core-policy` PR before `[T2.7]`. After each group passes its required PR checks, merge its PR to main, preserving the task commits, and verify main's full CI tier before the next group. This honors the owner's earlier request for main commits together with the new one-PR-per-group requirement. Linux quick setup uses `build/python-dev` and `.deps` inside the repository, both ignored, with the same interpreter path when recreating the environment. CMake explicitly maps the `FETCHCONTENT_BASE_DIR` environment variable to its cache variable when no CMake value was supplied.

Reasoning: Prerequisites must be verifiable before M2. Persistent CMake and FetchContent directories avoid repeated downloads and native compilation after a fresh pip environment. Manual full CI validates the prerequisite branch before T2.7 starts.

Task: T0.5 follow-up / T2.7 prerequisites

## D-0033 — 2026-10-31 — Deferred exit enum correction

Question: When should the scaffold's `ExitCode` be replaced?

Choice: In T2.1, replace it with the plan's single `Exit` enum and update every consumer; retain no compatibility enum or alias. T2.1 stays deferred until after M4-core.

Reasoning: This records the owner's explicit correction without implementing a deferred task early. D-0002 is superseded when T2.1 lands.

Task: T2.1

## D-0032 — 2026-10-31 — Descriptor-relative metadata and destructive operations

Question: Does POSIX `read_dir` resolve per-entry metadata relative to its open directory, and may M8 reuse the path helpers?

Choice: Verified Linux `add_entry` calls `stat_entry_at(fd, name, false, ...)`, whose `statx` syscall receives that dirfd and whose fallback uses `fstatat(dirfd, name, ..., AT_SYMLINK_NOFOLLOW)`. macOS uses `getattrlistbulk(fd, ...)` and the same fd-relative fallback for omitted metadata. No enumeration change is needed, so there is no before/after `bench_compare` delta to report. M8 delete/move must use only the fd-relative, no-follow C++ remover. Never reuse path-based `stat_nofollow`, `stat_follow`, or removal helpers for destructive actions.

Reasoning: An anchored directory descriptor prevents per-entry path re-resolution. Path-based scanning helpers are not a safe basis for destructive operations, even when the final component is no-follow. M8 retains trash by default, explicit confirmation, and dry-run requirements.

Task: T1.7 verification / T8.1–T8.3 safety constraint

## D-0031 — 2026-10-31 — robin-map dependency

Question: Which robin-map dependency is used and why?

Choice: Tessil robin-map **1.3.0**, **MIT**, fetched from the pinned release archive with the SHA-256 in `cmake/Dependencies.cmake`. Use its flat hash sets for scan identities and cycle detection; nanobind also consumes the pinned dependency.

Reasoning: Open addressing avoids per-entry node allocations in the scanner's identity sets and helps meet the existing memory budgets. The permissive license is compatible with the MIT project. No proprietary code is used.

Task: T1.12 / dependency documentation follow-up

## D-0030 — 2026-10-31 — CI tiers through M4-core and wheel gate

Question: Which checks run on PRs while the reordered core UI work is underway?

Choice: PRs require lint, the full Linux suite except the explicitly main-only wide 100k fixture/performance categories, and C++ correctness plus GUI smoke on Windows/macOS. Retain all assertions and thresholds. Main, nightly, merge queue, and manual full validation run every existing test, wide fixture, performance budgets, coverage, sanitizers, and the new cibuildwheel job. Wheel builds target `cp312-abi3` on native Linux/macOS/Windows; Windows explicitly uses MSVC (`cl`) and a CMake compiler guard. The installed-wheel test checks the tag, module origin, native scan totals, paths, and unit conversion in a test-owned temporary directory. `ci-success` accepts skips only for the named full-tier jobs on PR events. Each PR summary records every job's elapsed duration from GitHub Actions.

Reasoning: This is the product owner's temporary policy, overriding the plan's PR benchmark routing without reducing test coverage on the full tier. A manual full run verifies all three wheel platforms before starting T2.7. Missing §7.3 work remains visible in the inventory above.

Task: T0.5 follow-up / M0 definition of done

## D-0029 — 2026-10-31 — Product-owner milestone order override

Question: What order supersedes the original milestone dependencies?

Choice: Pause M3 and resume it after M4-core. Do only T2.7 from M2 now; defer T2.1–T2.6 until after M4-core. M4-core is T4.1–T4.8 and T4.13. Defer T4.9, T4.10, T4.11, T4.12, and T4.14; wrap all new UI strings in `_()` nevertheless. Use one PR per group: `[T2.7]`, `[T4.1]`, `[T4.2–T4.3]`, `[T4.4–T4.5]`, `[T4.6–T4.8]`, `[T4.13]`. Complete and verify tasks sequentially inside each group.

Reasoning: This is an explicit product-owner decision dated 2026-10-31. Record adaptations when a selected task depends on deferred work; do not implement those deferred features early. Deferring whole tasks is the only permitted scope shortcut.

Task: M2 / M3 / M4 execution order

## D-0028 — 2026-10-31 — Amortized builder growth for small directory batches

Question: How should the builder grow its populated-node bitset without repeated copies during million-node scans?

Choice: Remove the exact reserve(size + next_batch_size) call before each append and let vector manage geometric growth. Extend test-only allocation snapshots with successful allocation-call counts. Add a regression requiring no more than 64 allocations for 20,000 one-child directory appends, plus node/count correctness assertions. Keep the one-million-node tests, two-minute timeout, and 100/140-byte limits unchanged. Add progress counts to timeout diagnostics.

Reasoning: macOS CI passed the other 63 native cases but both million-node memory scans reached the two-minute timeout. Inspection found repeated exact reserve requests, whose reallocation/copy costs differ across standard libraries. The allocation regression fails before the fix with 625 allocations on MinGW and passes afterward with 10. Both Windows and Linux full native suites pass after the change. This removes an algorithmic growth problem rather than relaxing the failing test. macOS must also pass CI before completion.

Alternatives: Increase the timeout, reduce fixture size, mark macOS memory checks ignored, or retain repeated bitset copies.

Task: T1.16 / M1 performance verification
## D-0027 — 2026-10-31 — Atomic coverage counters for scanner workers

Question: How should GCC coverage builds collect valid profiling counts from concurrent scanner workers?

Choice: Compile coverage builds with -fprofile-update=atomic. Keep gcovr parse errors fatal, retain every source file and assertion, and leave both 85% component thresholds unchanged.

Reasoning: The first coverage CI run passed its native tests but gcovr rejected a negative branch hit count in mock_backend.cpp. Scanner functions execute concurrently; non-atomic profiling-counter updates can produce inconsistent counts. Atomic updates address collection at compilation instead of ignoring invalid report data. The change affects coverage instrumentation only.

Alternatives: Ignore negative-hit parse errors, drop the affected source, lower thresholds, or serialize scanner tests solely to hide the profiling issue.

Task: T1.16 / M1 CI verification

## D-0026 — 2026-10-31 — Explicit M1 verification gates

Question: How should the milestone-level Hypothesis, sanitizer, and coverage requirements be enforced beyond individual task checks?

Choice: Add a deterministic 1,000-valid-example Hypothesis property over native mock scans, checking saturated totals, duplicate identities, exclusions, and hidden flags against independent Python accounting. Add a full GCC ASan/UBSan native job with leak detection. Enable GCC/gcov instrumentation through the coverage preset and require at least 85% line coverage for model and scanner separately, including their public headers. Retain HTML/XML/JSON reports as CI artifacts. All new jobs are required by ci-success. Hypothesis and gcovr were already development dependencies.

Reasoning: Final M1 review found these milestone requirements were not yet explicit gates. Initial measured combined coverage was 81.6%, below the unchanged 85% target. New contract tests exercise model-type container iteration and standard algorithms, const access, growth after shrinking, tree accessors and invalid IDs, name-range validation, and actual local owner lookup. These tests increase coverage to 88.2% combined, 88.8% model, and 87.7% scanner. No tests, source files, or valid error paths were excluded to pass the threshold. These checks complete M1 verification and do not implement M2 features.

Alternatives: Rely only on seeded native tests, lower the coverage target, omit public headers, or mark M1 complete based solely on its task checklist.

Task: T1.16 / M1 definition of done

## D-0025 — 2026-10-31 — Memory measurement and performance tooling scope

Question: What belongs in the scanner heap budget, how should allocation instrumentation coexist with runtimes, and which performance-tool behaviors are available before M2?

Choice: Measure requested C++ allocation bytes above a stable, externally held MockBackend baseline, from before start_scan through take_result and handle destruction. Retain the result tree for the steady measurement. Exclude counting headers, allocator bookkeeping, and the mock filesystem input. Add private testing headers for the allocation-counter interface and shared balanced mock input. The default native test executable supplies all standard new/delete replacement forms. MinGW tests use a static C++ runtime; Linux Clang TSan uses its dynamic runtime and an explicit runtime search path, keeping allocation interception and race instrumentation enabled. Both memory assertions remain present and unchanged.

Reasoning: A real filesystem is external input; charging a stored RawEntry description for every mock file would measure the fixture instead of scanner overhead. The same backend remains alive throughout, so subtracting its baseline cannot hide released input storage. MinGW's separately linked C++ runtime allocated strings outside the replacement allocator and caused a heap-corruption exit. Clang's static TSan C++ allocation symbols conflicted with replacement new/delete; dynamic runtime interposition preserves both test instrumentation and sanitizer coverage. No runtime dependencies were added; the existing development compiler/runtime licenses apply.

Choice: Generate only new output trees, rejecting existing paths and link ancestors. Preset node counts include the filesystem root but exclude manifest.json. Manifest totals exclude its own file; the hash covers actual lexical relative-path/kind/size rows. Use sparse zero ranges, fixed-seed log-normal sizes, and a balanced 10%-directory layout. Compare supplied Google Benchmark JSON only in M1, with iteration medians, normalized units, aggregate-median fallback, and failure for missing head benchmarks. CLI binary wall-time/RSS comparison remains explicitly deferred to T2.2 as the plan requires; reserved flags are accepted and documented.

Reasoning: Deterministic relative paths make manifests comparable across output locations and operating systems. Sparse Windows files must be marked through their existing file handle before truncation. A manifest cannot include its own final listing hash without self-reference. New-only outputs avoid overwriting user files. Benchmark medians resist outliers; removed benchmark cases cannot silently vanish from regression checks.

Alternatives: Charge mock input to scanner RAM, omit aligned allocation forms, disable failing tests or sanitizers, overwrite existing fixture trees, write large physical zero files, or implement the future CLI early.

Task: T1.16

## D-0024 — 2026-10-31 — Owner identity caching and reader synchronization

Question: How should lazy resolution update interned identities without racing readers, and what should eager, off, and cancelled scans do?

Choice: Keep a reverse identity vector in OwnerTable and fill an existing empty display name without changing its stable ID or replacing an already resolved name. Serialize resolution batches per shared TreeHandle. Copy only unresolved requested identities under a reader lock, deduplicate by owner ID, perform at most eight parallel backend lookups outside the tree lock, then insert results under one writer lock. Nodes sharing an identity share the cached display. Eager scans resolve before completion, off scans retain no owner hints, and cancelled scans skip eager resolution. Retain the backend with the Python tree so lazy lookups work after handle destruction. Windows native SID lookup remains in its planned milestone; synthetic UID tests run on all platforms.

Reasoning: Metadata initially interns UID hints with empty names; returning the original empty display forever prevented lazy updates. Stable owner IDs let one successful lookup resolve that identity throughout the tree. Readers continue during slow I/O and observe a complete insertion batch. Repeated and concurrent requests reuse resolved identities. A reverse vector avoids scanning the identity map for each selected node. No dependencies were added.

Alternatives: Resolve every file during enumeration, perform lookups under the tree writer lock, replace owner IDs, or call Python from worker threads.

Task: T1.15

## D-0023 — 2026-10-31 — Permission checks on privileged Windows CI

Question: How should a real denied-directory integration test behave when the Windows runner can bypass its fixture ACL?

Choice: Temporarily disable SeBackupPrivilege and SeRestorePrivilege on the test process token only while the permission test scans. Save the exact prior token privilege state, restore it in a finally block, and close the token handle. Keep the real ACL fixture, all denied flags and issue assertions, and the accessible-sibling byte assertion unchanged. Product privilege handling is unchanged.

Reasoning: Windows CI enumerated the ACL-denied directory while the ordinary local process was denied. Windows directory handles require FILE_FLAG_BACKUP_SEMANTICS; enabled backup privileges can override file security checks. The test must exercise ordinary denied access even on an elevated runner. Missing token privileges are already disabled and need no grant; the helper only disables existing privileges. This is test infrastructure, adds no dependencies, and preserves cleanup under the restored original token.

Sources: [File security and access rights](https://learn.microsoft.com/windows/win32/fileio/file-security-and-access-rights), [AdjustTokenPrivileges](https://learn.microsoft.com/windows/win32/api/securitybaseapi/nf-securitybaseapi-adjusttokenprivileges).

Alternatives: Skip Windows denial coverage, accept a successful read as denial, or make the scanner report access-denied despite successful enumeration.

Task: T1.14

## D-0022 — 2026-10-31 — Filesystem integration execution

Question: How should platform-specific filesystem capabilities and the wide fixture be verified without hiding unsupported CI environments?

Choice: Run the wide 100,000-file fixture in the normal integration suite with a 300-second timeout for the test body; pytest fixture setup and teardown own creation and cleanup. Use the fixture oracle for aggregate totals, and explicit assertions for link policy, flags, and retained diagnostics. Linux mount tests create a tmpfs only beneath their pytest temporary directory and unmount it in a finally block. Missing mount tools or privileges fail in CI; local environments may report an explicit capability skip. Ordinary OS-specific tests run only on their applicable platforms.

Reasoning: The initial wide test passed its scan assertions but hit its 300-second timeout during Windows temporary-file unlink cleanup. Moving creation and cleanup into a yield fixture and using func_only keeps the timeout on the operation under test without interrupting cleanup. The full fixture and all assertions remain intact. Mount checks must not silently disappear from CI. Native file counts describe descendants, while the pure fixture oracle includes the file itself; directory aggregates can be compared directly. No dependencies were added.

Alternatives: Reduce the wide fixture, mark it slow and omit it from CI, or silently skip mount failures in CI.

The Windows sparse integration test also exposed a fixture bug: opening with wb after setting the sparse flag recreates the file and clears that flag. Reopen the existing sparse file with r+b, and assert both its sparse attribute and reduced allocation in regression coverage. The scanner allocation assertion remains unchanged.

Task: T1.14

## D-0021 — 2026-10-31 — Python scan facade and synthetic backend construction

Question: Where should shared Python scan values and mock construction live, and how should relative paths and blocking mock scans behave?

Choice: Define ScanRequest with other public values in api/types.py and re-export it from api/scan.py. Add api/testing.py as the typed constructor for the planned native test backend. Normalize paths lexically with abspath, preserving symlinks and native surrogate characters. Add an optional backend keyword to the blocking scan helper, matching start_scan, so deterministic tests use the same polling path. Wrap native trees with a shared TreeHandle and copy metadata under its reader lock. Native exceptions construct the public Python exception classes, with machine-readable scan codes and preserved paths or glob patterns.

Reasoning: Shared values avoid facade import cycles; a typed mock constructor keeps test configuration independent from private native types. Path.resolve would follow links before traversal policy applies. Both helpers need native-only backends to verify GIL release and injected failures without Python worker callbacks. The additional blocking-helper keyword is backward compatible. No dependencies were added.

Alternatives: Expose native types directly, duplicate ScanRequest, resolve links during input normalization, or implement Python filesystem callbacks.

Task: T1.13

## D-0020 — 2026-10-31 — Vendor header warning boundaries

Question: How should warnings-as-errors handle MSVC's intentional-alignment padding warning in the pinned robin-map template?

Choice: Mark the robin-map CMake target as `SYSTEM`, so its interface headers are treated as external by consumers. Retain all project warning flags and warnings-as-errors.

Reasoning: Windows CI reported C4324 in robin-map's aligned bucket storage, rather than in project code. CMake's system-target property applies the compiler's external-header handling without changing dependency sources, disabling tests, or disabling a warning throughout the project.

Alternatives: Disable warnings-as-errors, suppress C4324 for every project source, or patch the pinned vendor's intentional layout.

Task: T1.12

## D-0019 — 2026-10-31 — Link traversal and identity accounting

Question: How should the planned `backend.stat_follow` operation and directory-follow hints be represented, and which metadata should linked entries retain?

Choice: Add a safe-default `FsBackend::stat_follow` hook and an explicit `DirHint.follow_symlinks` field. Local backends use separate followed directory enumeration; default enumeration still rejects final directory links. POSIX metadata operations may resolve parent components while retaining no-follow semantics for the final entry. Extend mock inputs with alias targets for deterministic traversal tests. Track file and directory identities by `(dev, ino_hi, ino_lo)` using the already pinned MIT-licensed robin-map dependency, with its flat set at 0.9 load factor; release both identity tables before finalization. Additional hard links retain their logical file metadata and receive `kHardlinkDup` only in dedup mode, so aggregation excludes their byte contribution. Unfollowed symlinks contribute zero bytes as file entries; junctions remain directory entries without descent. Followed directory identities are visited globally, and mount boundaries are pruned unless explicitly crossed.

Reasoning: The walk pseudocode requires followed stats, although the earlier backend signature omitted that hook. Keeping follow behavior explicit preserves the default no-follow policy. Physical identities stop directory cycles even when different paths name the same directory. Unknown file identities are counted with a notice rather than collapsed together; a directory link without a stable identity is not followed. Explicitly selected mount roots establish their own filesystem boundary. Symlinks to files use target metadata when following is requested. Alias directories retain their original path in the visible tree, and cloud placeholders never enter the link-follow path.

Alternatives: Follow every reparse point, deduplicate by path text, zero the logical size of duplicate file nodes, or retain scan-only identity tables after completion.

Task: T1.12

## D-0018 — 2026-10-31 — Scanner types, ownership, and live snapshots

Question: How should the staged model metadata become complete without circular includes, and how should scan threads and snapshots behave on all supported standard libraries?

Choice: Put shared options, enums, issues, volume information, metadata, and progress records in `scan_types.hpp`, included by the model. Preserve `platform::VolumeInfo` as an alias. Grant the single builder engine private access for root metadata and snapshot copies, preserving the planned public tree-builder interface. Use `std::thread` with RAII cancellation and joining because the supported Apple libc++ lacks `std::jthread`. The builder alone mutates nodes; workers submit listings through a queue capped at four times their count. Snapshots are requested asynchronously, copied at most once per second, and held independently from the live builder. Retain the first 1,000 issues in metadata while bounding the independently drained live queue at 100,000.

Reasoning: The model retains complete scan options and diagnostics, while the platform and backend also need those shared types. A separate type header breaks the dependency cycle. Explicit thread ownership lets handle destruction safely join outstanding work, and immutable copies prevent readers from racing with appends. Root targets are normalized, deduplicated, and checked for nesting before I/O. Timestamps use zero when absent/nonpositive and saturate at the node's 32-bit maximum. Linux statx device identities use `makedev` to agree with the stat fallback and volume metadata. Explicit MFT mode remains unavailable until its planned milestone; auto mode currently walks. The whole-repository formatter check also normalized three initial scaffold C++ files without semantic changes.

Alternatives: Duplicate shared types, expose mutable builder storage publicly, let workers append nodes, return views of growing storage, or require a different macOS standard library.

Task: T1.11

## D-0017 — 2026-10-31 — Glob semantics and bounded matching

Question: Which unspecified gitignore-style details should exclusion globs support, and how should matching avoid recursive backtracking?

Choice: Match `*` and `?` within a path component, `**` across separators, and `**/` across zero or more directory prefixes. Support negated character classes and backslash escapes. Leading `/` anchors a glob to the scan root; trailing `/` limits it to directories. A trailing `/**` also prunes its directory prefix. Use Unicode code points with the existing BMP simple-fold table on Windows and macOS, preserve invalid native bytes, and leave POSIX byte names unnormalized. Compile patterns once and evaluate an iterative state machine with stack storage for ordinary patterns and linear heap storage for longer ones. Excluded absolute paths match complete subtrees by component boundaries.

Reasoning: These choices make zero-directory `**/` cases and directory pruning deterministic. Iterative matching bounds work by pattern length times input length instead of exponential backtracking and avoids per-entry allocations for ordinary patterns. `scan.hpp` introduces exclusion types before the engine task because the planned class needs them. The development-only fuzz target uses Clang/libFuzzer (Apache-2.0 WITH LLVM-exception), with address and undefined-behavior sanitizers; no runtime dependency is added.

Alternatives: Use platform-dependent filesystem glob APIs, recursively backtrack, compare UTF-8 one byte at a time, or keep excluded directory placeholders in the scan tree.

Task: T1.10

## D-0016 — 2026-10-31 — macOS thread-library availability

Question: How should concurrency tests run on the supported macOS runner when its Apple libc++ does not expose `std::jthread`?

Choice: Use `std::thread` and explicit joins in the backend counter test. Retain the same concurrent operations and assertions. Apply explicit RAII joining if the scanner needs a compatibility implementation on this standard library.

Reasoning: The CI compile logs show that the supported Apple toolchain accepts C++20 but lacks `std::jthread`. This test needs concurrent reads and completed workers, without stop-token behavior. Explicit joins provide those semantics on all three operating systems.

Alternatives: Disable the macOS test, require a different standard library, or omit concurrent coverage.

Task: T1.9

## D-0015 — 2026-10-31 — Mock filesystem shape and staged backend hooks

Question: What concrete shape should the unspecified `MockSpec` and `DirHint` types use, and what does a vanish-after-listing fault represent?

Choice: Represent mock entries as native paths plus `RawEntry` metadata. Index direct children once, assign deterministic file identities when omitted, and keep faults and owner names in explicit tables. A vanish fault omits the affected child with a `NotFound` issue during its parent's listing and makes later stats fail, modeling disappearance between OS enumeration and metadata lookup. Count every attempted directory read atomically and apply the configured delay to each operation. Keep `DirHint` empty until traversal hints are needed; forward-declare fast-scan types. The mock reports local semantics. Local Windows owner resolution returns no value until the SID implementation in T3.6.

Reasoning: The plan specifies behavior but not these type layouts. A precomputed child index avoids repeatedly searching the whole mock tree, and immutable metadata plus synchronized vanish state supports concurrent scanner workers. The staged hooks preserve the planned backend signatures without introducing later scan or MFT features.

Alternatives: Rebuild directory contents by scanning every mock path on each call, depend on real filesystem failures, or introduce later scan implementations early.

Task: T1.9

## D-0014 — 2026-10-31 — Windows metadata and serial lifetime

Question: How should Windows walk mode obtain reparse tags on the legacy listing fallback and retain volume identities without stale mount information?

Choice: Use extended directory records normally and legacy records when the filesystem rejects the extended class. Query legacy reparse tags with `FindFirstFileW` only for reparse entries. Inspect mount-point reparse data through a no-follow handle to distinguish volume mounts from junctions; cloud entries never take that path. Query the directory handle's volume serial once per listing and reuse it for every returned entry, rather than keeping a process-wide per-volume serial cache. Preserve UTF-16 names through explicit WTF-8 conversion, including lone surrogates.

Reasoning: Legacy records lack the extended reparse tag. The fallback reads metadata without opening ordinary files or cloud data. Scoping the serial to the live directory handle avoids stale identities after a volume is remounted and keeps the per-file loop free of serial queries. Native tests clean up their own temporary trees with verbatim Windows APIs because MinGW filesystem cleanup hangs on paths beyond MAX_PATH.

Alternatives: Open every file for metadata, follow reparse points to classify them, or retain serials across mount changes.

Task: T1.8

## D-0013 — 2026-10-31 — Platform metadata prerequisites

Question: Where should the platform enumeration types live before the backend and scan tasks introduce their consumers, and how should missing bulk metadata be handled?

Choice: Introduce `platform.hpp` with the planned entry, listing, issue, volume, and platform interfaces needed by T1.7. Add an `access_denied` marker to `RawEntry` for the specified per-entry permission failure. Linux uses `getdents64` and `statx`, with `fstatat` fallback on `ENOSYS`. macOS requests bulk metadata and falls back to `fstatat` for entries with unsupported attributes, or reopens the directory for `readdir` when bulk enumeration is unsupported.

Reasoning: Enumeration needs these shared types before `FsBackend` exists. Keeping one definition avoids incompatible duplicates in later tasks. Optional birth times remain absent when unsupported, and bulk fallback preserves metadata and raw names across filesystems.

Alternatives: Delay the types until T1.9, duplicate them privately, or reject filesystems that do not return every bulk attribute.

Task: T1.7

## D-0012 — 2026-10-30 — Fixture oracle paths and capability handling

Question: How should the testkit represent the fixture root, unreadable directory contents, links, and unavailable OS features in expected results?

Choice: Use an empty string for the root and POSIX-style relative keys for descendants. Count each file or hard-link directory entry as a file; in dedup mode only the first regular file contributes bytes and each extra hard link increments `hardlink_dups`. Treat unreadable directory contents as unseen. Keep links unfollowed by default. Create every fixture inside a test-owned temporary directory and expose observed feature support through `Caps.require`, which fails in CI when `DAFREE_REQUIRE_ALL_CAPS=1`.

Reasoning: The keys can be compared independent of the host OS. The totals reflect what a scanner can observe without access or link following. Explicit capability checks keep platform limitations visible, while cleanup restores directory permissions before removing the owned fixture. Linux long paths use directory-relative operations so the preset can exceed `PATH_MAX`. On an elevated Windows CI runner, `icacls` successfully applies the deny ACE but directory enumeration can still succeed; the Windows fixture test checks ACL setup and cleanup, while POSIX tests also assert that enumeration is denied.

Alternatives: Use absolute platform paths in the oracle, count hidden unreadable children, or silently skip unsupported features in CI; these would make cross-platform assertions or failure diagnosis unreliable.

Task: T1.6

## D-0011 — 2026-10-30 — Unit API and Python parity

Question: What are the unspecified C++ `UnitMode` and `UnitStyle` shapes, and how can the required Python JSON parity test exercise the C++ formatter?

Choice: Use `UnitMode` for auto, bytes, and fixed powers; `UnitSystem` for traditional binary labels, IEC, and SI; and `UnitStyle` for the system and caller-supplied decimal separator. Bind these types through nanobind and expose matching Python enums and a frozen style dataclass from `dafree.api`. Parse decimal values with checked integer arithmetic and at most nine fractional digits.

Reasoning: The style object makes locale behavior explicit and deterministic. The Python parity test calls the native formatter and parser through the typed facade, so its JSON table checks the same implementation that GUI delegates will use.

Alternatives: Depend on process locale, use floating-point conversion near `UINT64_MAX`, or keep a separate Python formatter whose output could diverge from C++.

Task: T1.5

## D-0010 — 2026-10-30 — Saturated totals during deletion

Question: How should incremental deletion update an ancestor whose size has saturated at `UINT64_MAX`?

Choice: Subtract and add the changed child contribution along ordinary ancestor paths. Recompute a saturated ancestor from its direct children before continuing upward. Use a direct segment-index fast path for the usual full-size `SegVector` segments, with binary-search fallback after `shrink_last` followed by an append.

Reasoning: Saturating addition cannot be reversed by subtraction; the recompute path preserves the result of a fresh aggregation. The segment lookup avoids repeated binary searches in the 10-million-node aggregation pass while preserving random access after shrinking.

Alternatives: Always reaggregate the whole tree after deletion, or subtract from saturated totals and risk incorrect values.

Task: T1.4

## D-0009 — 2026-10-30 — Staged tree metadata and aggregation

Question: How can `Tree` and `TreeBuilder` be introduced in T1.3 while scan metadata and aggregation are assigned to later tasks?

Choice: Keep `ScanMeta` empty until the scan API types are introduced, expose the planned tree and builder signatures, and defer aggregation, deletion, and subtree-replacement definitions to T1.4 and later. `MemoryReport` reports reserved storage by core category and estimates interner storage.

Reasoning: The plan stages these APIs across tasks. Defining scan options and issue types inside the model prematurely would duplicate scan ownership; implementing aggregation early would pull T1.4 into T1.3.

Alternatives: Move scan-owned types into the model now, or omit the corresponding tree API until later tasks, both of which would drift from the planned module boundaries and interfaces.

Task: T1.3

## D-0008 — 2026-10-30 — Unicode simple case folding data

Question: How should extension interning fold non-ASCII BMP letters without adding a runtime library dependency?

Choice: Generate a checked-in lookup table from Unicode 17.0.0 `CaseFolding.txt`, using common and simple one-code-point mappings whose source and target are in the BMP. Keep the source data, generator, and Unicode License V3 with the repository.

Reasoning: The plan requires UTF-8-aware BMP simple folding. A generated table gives deterministic behavior on every supported OS without locale-dependent system calls or a runtime Unicode dependency.

Alternatives: Fold ASCII only, which misses the specified BMP behavior, or add a Unicode runtime library, which adds a dependency outside the plan.

Task: T1.2

## D-0007 — 2026-10-30 — Owner key identity and display

Question: How should the owner table distinguish its UID, SID, and remote-string keys, and what should a duplicate key do when given a different display name?

Choice: Use a tagged key for POSIX UIDs, Windows SID bytes, and remote strings; return the existing ID and retain the first display name for duplicate keys.

Reasoning: The tag prevents identical byte sequences in different identity domains from colliding. Keeping the first display makes an already assigned owner ID stable during a scan.

Alternatives: Use untagged strings, which could merge unrelated identity domains, or replace display names on later calls, which makes display values depend on traversal order.

Task: T1.2

## D-0006 — 2026-10-30 — Babel in isolated builds

Question: How can the CMake translation-compilation step find Babel during an isolated wheel build, where development extras are not installed?

Choice: Declare Babel as a build-system requirement and compile each checked-in `.po` catalogue through Python during the CMake build.

Reasoning: The built wheel must contain `.mo` files without adding Babel to runtime dependencies; build-system requirements are installed in the isolated build environment.

Alternatives: Ship precompiled catalogues without a build step, or make Babel a runtime dependency. The former can leave generated translations stale and the latter unnecessarily expands runtime dependencies.

Task: T0.7

## D-0005 — 2026-10-30 — Code of Conduct contact placeholder

Question: Which contact should the code of conduct name before a project support address exists?

Choice: Use `conduct@Ahmed41022.invalid` as an explicit non-deliverable placeholder and direct security reports to GitHub private vulnerability reporting.

Reasoning: No verified conduct mailbox was provided; the reserved `.invalid` domain cannot accidentally route reports to an unrelated person.

Alternatives: Invent a real-looking email address, which could send private reports to an unrelated recipient, or omit the contact required by the plan.

Task: T0.6

## D-0004 — 2026-10-30 — NumPy license expression

Question: How should the runtime allowlist treat NumPy's compound license expression, which the planned exact allowlist does not include?

Choice: Add NumPy's exact expression `BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0` to the exact allowlist.

Reasoning: NumPy is an explicitly required dependency and the listed identifiers are permissive; exact matching keeps mixed expressions from passing through a broad partial match.

Alternatives: Use partial matching, which could admit an expression containing a forbidden license, or remove NumPy contrary to the plan.

Task: T0.5

## D-0003 — 2026-10-30 — Staged CI rollout

Question: How can CI stay green while the plan's complete workflow refers to presets, tools, and feature tests that are scheduled for later tasks?

Choice: Start with a required `ci-success` check covering the current lint, C++ build, Python tests, and dependency audits; add the remaining workflow jobs when their planned prerequisites are implemented.

Reasoning: This lets every push be checked without pulling later milestone work forward or hiding missing checks behind skipped jobs.

Alternatives: Add the full workflow immediately, which would fail on files and test suites that do not exist yet; or mark those jobs skipped, which would not verify them.

Task: T0.5

## D-0002 — 2026-10-30 — CLI exit code names

Question: How should `exit_codes.py` expose values when the plan only specifies the missing-GUI exit status?

Choice: Provide an `ExitCode` integer enum with `SUCCESS = 0`, `ERROR = 1`, and `USAGE = 2`.

Reasoning: Named values make the scaffold's exit statuses clear while preserving Click's specified usage error code of 2.

Alternatives: Use bare integer constants; these provide no additional clarity over the enum.

Task: T0.4

## D-0001 — 2026-10-30 — Windows stable ABI loading

Question: How should local Windows venv tests load the stable ABI module with the available managed CPython and MinGW toolchain?

Choice: Add the interpreter base directory before loading the native module and statically link MinGW runtime libraries for MinGW builds.

Reasoning: This keeps local package tests runnable without changing the stable ABI module contract or adding runtime dependencies to MSVC builds.

Alternatives: Require a manually configured DLL search path, or bundle compiler runtime DLLs with the package. Both add setup or packaging burden.

Task: T0.1

## Project assumptions A1–A15 — 2026-10-30 — Platform and product contracts

These are the product owner's global assumptions from §0.3 of `docs/PLAN.md`; they remain the source of truth for implementation.

- **A1 — Supported operating systems:** Windows 10 22H2+/11 x86_64 (arm64 best-effort per A12), macOS 13+ arm64 and x86_64, and Linux with glibc 2.35+ x86_64 and 2.39+ aarch64 (updated in D-0126).
- **A2 — Python and ABI:** Python 3.12–3.15 for pip installs; frozen apps bundle CPython 3.14; the extension uses the stable ABI (`abi3`, `cp312`).
- **A3 — Native toolchain:** C++20; MSVC 2022 v143 on Windows, GCC 12+ on Linux, Apple Clang 15+ on macOS; CMake 3.26+.
- **A4 — Size units:** base 1024 by default with KB/MB/GB/TB labels; settings may choose IEC labels or base 1000; CLI options will include `--si` and `--iec-labels`.
- **A5 — Size meaning:** size is logical file length; allocated is on-disk allocation; directory entries add zero to either total.
- **A6 — Link and mount policy:** scans do not follow symlinks or junctions and do not cross file-system boundaries unless requested.
- **A7 — Hard links:** count a file once per scan; later entries are marked `HARDLINK_DUP` and add zero to totals.
- **A8 — Windows streams:** Alternate Data Streams are excluded by default; `include_ads` enables them.
- **A9 — Timestamps:** store seconds since Unix epoch in `uint32`; zero means unknown, pre-1970 maps to 1, and post-2106 clamps to `UINT32_MAX`.
- **A10 — Owner lookup:** resolve lazily for visible rows, owner queries, or exports that include owners.
- **A11 — Scheduling:** use OS schedulers only (Task Scheduler, launchd, systemd user timers, or crontab fallback).
- **A12 — Windows arm64:** produce installers only when PySide6-Essentials has a win_arm64 wheel for the bundled Python; always build the Qt-free pip wheel.
- **A13 — Languages:** en-US is primary; ship Arabic (RTL) and German; use gettext catalogues managed by Babel for CLI and GUI.
- **A14 — Signing:** use Authenticode and Apple notarization only when repository secrets are configured; otherwise builds are unsigned.
- **A15 — GUI toolkit:** use Qt Widgets rather than QML for accessibility, native-feeling tables, and lower memory use.

## Architecture and dependency decisions — 2026-10-30

The product is Python-based with a C++20 core. Per-entry scanning, parsing, tree storage, aggregation, filtering, and other hot paths belong in C++; Python owns orchestration, CLI, and GUI. `dafree.api` is the only Python layer that imports `_core`. Native dependencies are fetched as pinned release archives with SHA-256 hashes; no submodules are used.

The selected stack and licenses are:

| Dependency or component | License | Use / distribution note |
| --- | --- | --- |
| CMake / Ninja | BSD-3-Clause / Apache-2.0 | Build tools, not shipped in runtime packages. |
| scikit-build-core | Apache-2.0 | Python/CMake build backend. |
| nanobind | BSD-3-Clause | Native Python bindings. |
| cibuildwheel | BSD-2-Clause | Wheel build tool, not shipped. |
| NumPy | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | Runtime; exact compound expression is allowlisted by CI. |
| Click / Rich | BSD-3-Clause / MIT | Runtime CLI. |
| platformdirs / Send2Trash / tomli-w | MIT / BSD-3-Clause / MIT | Runtime paths, trash integration, and TOML writing. |
| PySide6-Essentials / shiboken6 / Qt | LGPL-3.0 | Optional GUI dependency; kept separately replaceable and documented per §8.6. GPL-only Qt modules are excluded. |
| Babel | BSD-3-Clause | Build-time `.mo` compilation and translation checks; not a runtime dependency. |
| Unicode 17.0.0 case-fold data | Unicode License V3 | Generated BMP mapping table; source and license are checked in, with no runtime dependency. |
| pytest / pytest-qt / pytest-timeout | MIT / MIT / MIT | Test-only. |
| Hypothesis | MPL-2.0 | Test-only. |
| syrupy / jsonschema / pypdf | MIT / MIT / BSD-3-Clause | Test-only. |
| Ruff / mypy | MIT / MIT | Development checks. |
| coverage.py / gcovr | Apache-2.0 / BSD-3-Clause | Development and coverage checks. |
| pip-licenses / pip-audit | MIT / Apache-2.0 | Development policy and vulnerability checks. |
| MkDocs Material / mkdocs-click | MIT / MIT | Documentation tooling. |
| mkdocstrings / mkdocstrings-python / griffelib / mkdocs-autorefs | ISC | Documentation tooling. |
| PyInstaller | GPL-2.0 with bootloader exception | Build-only; onedir distributions keep Qt libraries separate. |
| robin-map / doctest | MIT / MIT | C++ dependency and test framework. |
| zstd / xxHash / BLAKE3 / PCRE2 / Google Benchmark | BSD-3-Clause / BSD-2-Clause / Apache-2.0 or CC0 / BSD-3-Clause / Apache-2.0 | Pinned C++ compression, hashing, regex, and benchmark dependencies. |

The current Python runtime allowlist is checked against the installed runtime set. Development-only dependencies are not shipped. GPL, AGPL, and SSPL runtime dependencies are prohibited.

The repository and package use the name **Disk Analyzer Free**, import name `dafree`, and repository name `disk-analyzer-free`. The product owner selected the descriptive name; the name check recorded in §0.1 found no exact well-known product but noted generic-name search and trademark limitations. Do not rename it. Do not use TreeSize branding, assets, screenshots, wording, or code. The app icon will be original.

The project license is MIT, Copyright (c) 2026 Disk Analyzer Free contributors. This maximizes reuse and is compatible with the chosen dependencies; the accepted trade-off is that MIT permits closed-source forks and does not grant an explicit patent license. PySide6/Qt is the named LGPL-3.0 exception: frozen builds will be onedir, ship Qt and shiboken as replaceable shared libraries, include LGPL/GPL text and source pointers, and not prevent library replacement. The pip wheel does not bundle Qt.

Task: T0.6
