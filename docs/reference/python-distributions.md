# Python distributions

The release workflow builds an sdist and six native wheels for Linux x86_64 and
aarch64, macOS x86_64 and arm64, and Windows AMD64 and ARM64. The wheels use
the CPython 3.12 stable ABI and support Python 3.12 through 3.15. The optional
desktop interface is installed separately with the `gui` extra.

## Install a downloaded wheel

Choose the wheel matching your operating system and processor. For example, on
Windows AMD64, install the downloaded file with

```console
python -m pip install "./disk_analyzer_free-0.1.0-cp312-abi3-win_amd64.whl"
dafree --version
```

To include the desktop interface, append `[gui]` to the quoted wheel path.
Replace the example filename with the file you downloaded.

Each wheel includes the native extension and compiled English, Arabic and German
gettext catalogues. The sdist includes the C++ and Python sources, CMake files,
and translation sources needed to build the wheel. Building from source requires
a C++20 compiler, CMake 3.26 or newer, and network access for the pinned native
dependencies.

## Verify a source distribution

From a development environment with pytest and pytest-timeout installed, run

```console
python -m pytest tests/integration/test_sdist.py::test_sdist_builds_from_scratch -q
```

The test creates a fresh virtual environment, builds a source archive if none is
supplied, builds and installs a wheel from that archive, and exercises the
installed extension. To verify the archive produced by a release job, set
`DAFREE_TEST_SDIST` to its path before running the test. This test is marked
`slow` and is excluded from ordinary CI test runs.

## Verify release artifacts

Download the six wheel artifacts and the sdist into a directory. Then run

```console
python tools/dist/check_wheels.py path/to/artifacts
```

The check accepts nested artifact directories. It verifies the complete platform
inventory, matching project versions, native module headers, wheel tags,
compiled catalogues and required sdist inputs. Unexpected files fail the check.

The release workflow supports a manual dry run. A tag matching the project
version can publish to PyPI only when the repository variable `PUBLISH_PYPI`
is `true`, the verification jobs pass, and the `pypi` environment is configured
for trusted publishing. Manual runs never publish.

To request a dry run on a branch with the GitHub CLI, run

```console
gh workflow run release.yml --ref BRANCH -f dry_run=true
```

Replace `BRANCH` with the branch to verify. The workflow requires no PyPI
credentials for a dry run.
