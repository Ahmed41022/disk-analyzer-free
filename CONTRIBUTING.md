# Contributing

Thanks for helping improve Disk Analyzer Free. The project is in early development; check the [plan](docs/PLAN.md) before proposing work so changes fit the current milestone.

## Development setup

You need Python 3.12 or newer, a C++20 compiler, CMake 3.26 or newer, and Ninja. On Windows use Visual Studio 2022 Build Tools with the C++ workload; on macOS use Apple Clang and the command line developer tools; on Linux use GCC 12 or newer. Linux GUI tests need the Qt runtime libraries installed by CI, including `libegl1`, `libgl1`, `libxkbcommon0`, `libxkbcommon-x11-0`, `libfontconfig1`, `libdbus-1-3`, and `libxcb-cursor0` on Debian-based systems.

From the repository root:

```console
python -m pip install cmake ninja
python -m pip install -r requirements/dev.txt
python -m pip install -e ".[gui]"
```

Editable installs use scikit-build-core to build the C++ extension.

## Linux quick setup (Debian / Ubuntu)

From the repository root, install the compiler and Qt offscreen runtime libraries:

```sh
sudo apt-get update
sudo apt-get install --yes build-essential python3-dev python3-venv \
  libegl1 libgl1 libxkbcommon0 libxkbcommon-x11-0 libfontconfig1 \
  libdbus-1-3 libxcb-cursor0 fonts-dejavu-core
python3 -m venv .venv
. .venv/bin/activate
python -m pip install cmake ninja scikit-build-core
python -m pip install --require-hashes -r requirements/dev.txt
export CMAKE_GENERATOR=Ninja
export FETCHCONTENT_BASE_DIR="$PWD/.deps"
export CMAKE_BUILD_PARALLEL_LEVEL=4
python -m pip install ".[gui]" --no-build-isolation -Cbuild-dir=build/python-dev
QT_QPA_PLATFORM=offscreen python -m pytest -m "not slow"
```

Use Python 3.12+ and GCC 12+. The locked development requirements include the
nanobind and Babel build requirements. `build/python-dev` keeps the CMake/Ninja
build and `.deps` keeps FetchContent sources inside the repository; both are in
`.gitignore`. After recreating `.venv` at the same path, repeat the pip commands
with these exports to reuse the native build and downloaded dependencies.
Do not delete either cache to refresh only Python packages. A compiler, Python
ABI, or build-configuration change can legitimately require recompilation.

This quick setup uses an ordinary package installation so compiled gettext
catalogues load from the installed package. Repeat the last pip command after
source edits; unchanged native objects remain incremental. Fresh editable
installs currently resolve catalogue paths to the source tree, which does not
contain tracked `.mo` files (see D-0036 in `DECISIONS.md`). On WSL, keeping the
Python environment on the Linux filesystem avoids slow package extraction on
Windows mounts; the native build and FetchContent cache still stay inside this
repository as above.

## CI gates after M4-core

CI and release bundle verification share one queue for hosted macOS ARM64 jobs.
This limits concurrent provisioning requests during runner shortages. Each macOS
check still runs on `macos-26`. Linux and Windows jobs run independently.
When a run fails only because GitHub never assigned a runner to some jobs, the
"Retry unassigned runners" workflow reruns its failed jobs, up to two times.
Any other failure is left for review.

M4-core is complete. Every configured CI event now runs all existing gates:
lint/types/stubs, full native and Python correctness suites on all three OSes,
coverage, sanitizers, wide fixtures, installed abi3 wheels, and release performance.
The explicit slow repaint test runs without coverage instrumentation; its Linux
leg runs on every event, with additional Windows/macOS legs nightly. Thresholds
and assertions are unchanged. Report every job's duration in the PR summary.

The Nightly workflow runs every Hypothesis property in `tests/property` and
`tests/unit` on Linux, Windows, and macOS. Four batches each require 2,500
passing generated examples per property. The workflow retains the counts in
JUnit and records each seed, formed by appending the batch number to the
workflow run ID. With the native package installed, use Bash and enter the run
ID from the Actions run URL to reproduce all four batches locally.

```bash
(
  set -e
  read -r -p "GitHub Actions run ID: " run_id
  mkdir -p build
  for batch in 1 2 3 4; do
    DAFREE_NIGHTLY_EXAMPLES=2500 python -m pytest -p no:pytest-qt tests/property tests/unit \
      -m hypothesis --hypothesis-profile=nightly --hypothesis-seed="$run_id$batch" \
      --hypothesis-show-statistics --junitxml="build/property-junit-$batch.xml"
  done
  python tools/junit_summary.py --min-hypothesis-examples 10000 build/property-junit-{1,2,3,4}.xml
)
```

## Common checks

```console
ruff check .
ruff format --check .
mypy
python -m pytest -m "not slow"
cmake --preset dev
cmake --build --preset dev
ctest --preset dev --output-on-failure
```

The GUI tests run offscreen in CI. Set `QT_QPA_PLATFORM=offscreen` when running them in a headless environment. If Qt is installed, the smoke test opens and closes the window; CI sets `DAFREE_REQUIRE_GUI=1` so a missing Qt installation fails instead of silently skipping the test.

The GUI repaint benchmark runs in Release, with real system fonts, exactly ten
million native rows, and 60 viewport jumps. It retains every sample and enforces
median ≤16.7 ms and p95 ≤33 ms. CI runs its Linux leg on every event and all
three OSes nightly. The test creates a fresh Qt subprocess so earlier GUI tests
cannot change its application state when running the full suite together. All
samples are forwarded to the parent JUnit report. For local Linux verification,
reuse the repo's caches:

```sh
SKBUILD_CMAKE_BUILD_TYPE=Release python -m pip install ".[gui]" --no-build-isolation -Cbuild-dir=build/gui-scroll-release
QT_QPA_PLATFORM=offscreen python -m pytest tests/perf/test_tree_scroll.py -m slow -s
```

Windows offscreen tests read installed fonts from `SYSTEMROOT/Fonts` unless
`QT_QPA_FONTDIR` is already set. No fonts are bundled. Official Windows CI and
wheels use MSVC. The optional local MinGW GCC 15.1.0 fallback disables Release
binding LTO to avoid a compiler crash (D-0046) and uses the Windows reader-writer
lock for the tree handle to avoid the winpthreads assertion (D-0063).

Filesystem tests can describe a tree with `tests.testkit.spec`, create it under pytest's `tmp_path` with `Fixture.create`, and compare logical totals with `oracle`. Keep each fixture inside the test's temporary directory. Call `fixture.caps.require("feature")` before relying on an optional OS feature; CI sets `DAFREE_REQUIRE_ALL_CAPS=1` so an unexpected missing capability fails the test.

On Linux with Clang and libFuzzer installed, configure with
`cmake --preset fuzz -DCMAKE_CXX_COMPILER=clang++` and build with
`cmake --build build/fuzz --target fuzz_glob fuzz_runlist fuzz_mft_record`. Give each target a
separate temporary corpus, for example
`build/fuzz/core/fuzz_runlist /path/to/temporary/corpus -runs=10000 -max_len=1048576`.
CI runs 1,000 smoke mutations for each with address and undefined-behavior
sanitizers. The MFT record target exercises raw fixups, attributes, index ingestion
and tree construction, checking graph and aggregate invariants. Seed its temporary
corpus with copies of `core/tests/golden/mft/*.bin`. The complete core call graph
is instrumented for coverage, address and undefined-behavior checks.
The MFT record and run-list harnesses accept inputs up to 1 MiB; the run-list decoder itself
has no input-size cap and independently rejects output above 64 MiB before
allocation. Native tests also exercise larger encoded input for that limit.
The longer nightly campaigns remain assigned to T3.8.

The Linux scanner concurrency gate uses `cmake --preset dev-tsan -DCMAKE_CXX_COMPILER=clang++` and `cmake --build build/dev-tsan --target dafree_core_tests`. Run the scanner cases with `TSAN_OPTIONS=halt_on_error=1`; the CI workflow lists their doctest names explicitly.

## Project boundaries

- The Python package owns orchestration and the user interface; the C++20 core owns work over file-system entries.
- `dafree.api` is the only Python package layer that imports `dafree._core`.
- OS-specific calls belong under `core/src/platform/`.
- Keep C++ warning checks enabled and use RAII for resource ownership.
- Do not use `shutil.rmtree` or `os.system`.
- Filesystem tests must create and use temporary directories owned by the test.
- Add tests for behavior changes and keep documentation current.

## Stubs, translations, and documentation

After changing nanobind bindings, regenerate the checked-in type stub:

```console
python tools/gen_stubs.py
```

After a visible change to the desktop app, run `python -m tools.screenshots` on Linux to replace the pictures in `docs/images`. It draws the app offscreen over generated files and needs the DejaVu fonts.

When adding a translation, initialize its gettext catalogue with `pybabel init -l xx`. Update `src/dafree/i18n/dafree.pot` with `pybabel extract`, then run `python tools/i18n_check.py` to check for stale strings and placeholder mismatches. Build the documentation with:

```console
mkdocs build --strict -f docs/mkdocs.yml
```

## Frozen desktop packages

The release workflow builds native packages on each target architecture. Use a
fresh output directory for local unsigned builds. Install the locked freeze
dependencies and build the package with a release CMake configuration first.
Frozen releases use CPython 3.14 with GCC 12 on Linux, MSVC on Windows and
Apple Clang on macOS. The frozen Windows CLI writes redirected output as UTF-8.

```console
python -m pip install --require-hashes -r requirements/freeze.txt
python -m pip install ".[gui]" -Ccmake.build-type=Release -Ccmake.define.DAFREE_BUILD_TESTS=OFF
python tools/dist/build_frozen.py --out dist/frozen
```

On Linux, build x86_64 on Ubuntu 22.04 (glibc 2.35) and aarch64 on Ubuntu
24.04 (glibc 2.39). The desktop uses XCB, including XWayland in Wayland
sessions. Native packages declare the required system libraries in
`packaging/linux/nfpm.yaml`. Filter the ICU data before checking the bundle.
This step requires a C toolchain, GNU Make and `readelf` and downloads the
hash-verified ICU source and data archives.

```console
python -m tools.dist.trim_icu dist/frozen/DiskAnalyzerFree --jobs 2
python tools/dist/check_glibc.py dist/frozen/DiskAnalyzerFree --arch x86_64
python tools/dist/smoke_artifacts.py --bundle dist/frozen/DiskAnalyzerFree --cli dist/frozen/DiskAnalyzerFree/dafree --gui dist/frozen/DiskAnalyzerFree/DiskAnalyzerFree
```

Use `--arch aarch64` on ARM64 and the corresponding release target when
packaging. The size check counts regular-file bytes once per file identity,
validates internal links and rejects bundles larger than 90,000,000 bytes.
It measures the unpacked installed bundle, including both launchers and
runtime files, rather than the compressed installer. The workflow handles
platform-specific installer tools and extracted-package checks. Unsigned
packages can be built with
`python -m tools.dist.package --label linux-x86_64 --version 0.1.0 --frozen dist/frozen --out dist/release`.
Use the version from `pyproject.toml` for the package being built. Windows
packaging uses WiX 5.0.2 and Inno Setup 6.7.4. macOS packaging requires the
native `ditto`, `hdiutil` and signing tools. Keep the `.app` intact when
extracting or moving it. If a signed package fails verification, inspect it
with `codesign --verify --deep --strict --verbose=2` and `spctl --assess
--type execute --verbose=2` on the app. Use `xcrun stapler validate` to check
the notarization ticket. Test unsigned bundles separately when diagnosing
startup failures.

### Release verification and signing

On a branch containing the workflow, run a manual verification with GitHub CLI
after pushing the intended commit. Replace `BRANCH` and `RUN_ID` with the
branch and the resulting run ID. Check that the run's head SHA matches the
commit being verified.

```console
gh workflow run release.yml --repo Ahmed41022/disk-analyzer-free --ref BRANCH -f dry_run=true
gh run list --repo Ahmed41022/disk-analyzer-free --workflow release.yml --branch BRANCH
gh run watch RUN_ID --repo Ahmed41022/disk-analyzer-free --exit-status
gh run download RUN_ID --repo Ahmed41022/disk-analyzer-free --dir release-artifacts
```

Manual runs require `dry_run=true`. They verify packages without signing or
publishing. Release signing is available only for matching version tags
pushed to the upstream repository. Windows uses repository secrets
`WINDOWS_CERT_PFX_BASE64` and `WINDOWS_CERT_PASSWORD`. macOS uses
`APPLE_CERTIFICATE` (base64 PKCS#12), `APPLE_CERTIFICATE_PASSWORD`,
`APPLE_SIGNING_IDENTITY`, `APPLE_ID`, `APPLE_PASSWORD` (app-specific password)
and `APPLE_TEAM_ID`. Configure the complete set before a release. The macOS
job imports the certificate into a temporary keychain, signs with hardened
runtime, submits the app and DMG for notarization, staples the tickets and
removes the keychain. Keep credentials in GitHub secrets. PyPI publishing is
separately opt-in through the `PUBLISH_PYPI` repository variable.

## Commits and reviews

Use [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/) such as `feat:`, `fix:`, `test:`, `docs:`, `ci:`, and `chore:`. Keep a commit focused on one task. Pull requests should explain the change, link a related issue, include tests, regenerate stubs when needed, update docs, and include screenshots for visible UI changes.

There is no DCO requirement. Contributions are accepted under the project's MIT license.


### Coverage checks

Coverage jobs run the complete correctness suite on Linux, Windows,
and macOS, retaining Python XML/data reports. Overall/API/settings/paths remain
at 85%, CLI at 80%, and GUI at 70%; native model/scanner line gates remain 85%
each on Linux. Repaint budgets run separately without coverage instrumentation.
The optional Codecov upload runs only when the repository has `CODECOV_TOKEN`;
thresholds and artifacts remain mandatory without it. Use `coverage run
--parallel-mode -m pytest -m "not slow"`, then `coverage combine --keep` and
`coverage report` for a local report. Keep per-platform `COVERAGE_FILE` paths
separate when testing Windows and WSL concurrently.


### Native quality checks

CI uses clang-format 19.1.7 for tracked C++ files and clang-tidy 18 for the native
core/bindings compilation database, with the repository's warnings-as-errors
configuration. Run the formatter's `--dry-run -Werror` check before submitting
native changes. Keep source-specific analyzer exceptions narrow and explain the
wire-format, C ABI, ownership, or lifetime constraint beside the affected code;
ordinary policy values should have meaningful names. English source remains
covered by the spelling check; translations and imported binary/Unicode data
have explicit exclusions in `typos.toml`.
