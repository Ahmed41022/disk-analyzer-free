# Disk Analyzer Free

<img src="https://raw.githubusercontent.com/Ahmed41022/disk-analyzer-free/main/docs/images/logo.svg" alt="" width="96" height="96">

Find out what's using your disk space — fast, free and open source.

[![CI](https://github.com/Ahmed41022/disk-analyzer-free/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Ahmed41022/disk-analyzer-free/actions/workflows/ci.yml)
[![Coverage](https://codecov.io/gh/Ahmed41022/disk-analyzer-free/branch/main/graph/badge.svg)](https://codecov.io/gh/Ahmed41022/disk-analyzer-free)
[![Release](https://img.shields.io/github/v/release/Ahmed41022/disk-analyzer-free)](https://github.com/Ahmed41022/disk-analyzer-free/releases)
[![PyPI](https://img.shields.io/pypi/v/disk-analyzer-free)](https://pypi.org/project/disk-analyzer-free/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
![Platforms](https://img.shields.io/badge/platforms-Windows%20%7C%20macOS%20%7C%20Linux-blue)

Disk Analyzer Free scans your drives and folders, shows what takes up the space, and helps you clean up safely. It has a desktop window, a command line and a Python API, and it runs on Windows, macOS and Linux.

> **Status:** version 1.0 is being prepared. There are no published downloads yet. Until the first release, [build the app from source](#build-from-source).

## Screenshots

| Light | Dark |
| --- | --- |
| ![Folders sorted by size in the Tree view, light theme](https://raw.githubusercontent.com/Ahmed41022/disk-analyzer-free/main/docs/images/tab-tree-light.png) | ![Folders sorted by size in the Tree view, dark theme](https://raw.githubusercontent.com/Ahmed41022/disk-analyzer-free/main/docs/images/tab-tree-dark.png) |
| ![File sizes as rectangles in the Treemap view, light theme](https://raw.githubusercontent.com/Ahmed41022/disk-analyzer-free/main/docs/images/tab-treemap-light.png) | ![Growth since an earlier scan in the Compare view, dark theme](https://raw.githubusercontent.com/Ahmed41022/disk-analyzer-free/main/docs/images/tab-compare-dark.png) |

## Features

- **Scanning:** several folders or drives at once, live results, pause and cancel, exclusions, and a fast mode for NTFS drives
- **Views:** folder tree, treemap, charts, largest files, file types, file age, empty folders and problems found during the scan
- **Search and analysis:** a [query language](docs/reference/query-language.md), duplicate files by content, saved snapshots and comparisons over time
- **Actions:** open, reveal, move and delete, with a preview, a dry run and the Trash by default
- **Network:** mapped drives and mounted SMB or NFS shares
- **Reports and automation:** HTML, PDF, CSV and JSON reports, scheduled scans, and alerts on the desktop or through a webhook
- **For everyone:** full keyboard control, screen reader support, light and dark themes, and English, German and Arabic

## Install

The first release will provide these downloads for x86_64 and ARM64:

| System | Packages |
| --- | --- |
| Windows 10 22H2 or newer | MSI, setup program or portable ZIP |
| macOS 13 or newer | DMG or zipped app |
| Linux with glibc 2.35 or newer (ARM64: 2.39) | AppImage, deb, rpm or tar.gz |

macOS may warn about packages that are not signed. See [Installing the desktop application](docs/guide/installers.md).

### Build from source

You need Python 3.12 or newer, a C++20 compiler, CMake 3.26 or newer, and Ninja. In a copy of this repository, run:

```console
python -m pip install ".[gui]"
dafree gui
```

Leave out `[gui]` for the command line alone.

## Quick start

In the app, choose **New scan**, add a folder and choose **Start scan**. The [user guide](docs/guide/first-scan.md) explains each view.

In a terminal:

```console
dafree --format table scan . --depth 2
dafree --format table find . "size>1GB"
dafree --format table dupes ~/Pictures
dafree export . --to html -o report.html
```

See the [command line guide](docs/cli.md) for every command.

## Windows fast mode

As an administrator, the app reads the file table of an NTFS drive directly, which is usually much faster than opening every folder. Without administrator rights, or on other filesystems, it scans normally. It only ever reads the drive. See [Fast scans on Windows](docs/guide/fast-mode.md).

## Safety

- Scanning never changes anything.
- Deleting uses the Trash or Recycle Bin unless you explicitly choose otherwise.
- Every action shows its exact list of files first and checks each one again right before acting.
- Links are never followed when deleting, and system folders are protected.

[Delete and move files safely](docs/guide/deleting.md) has the details. The app has no telemetry. It uses the network only for webhooks that you set up.

## Python API

```python
from dafree.api import ScanRequest, scan

result = scan(ScanRequest(["."]))
print(result.summary.bytes, result.summary.files)
for node_id in result.tree.children(result.tree.roots()[0]):
    print(result.tree.name(node_id), result.tree.node(node_id).size)
```

See the [Python API reference](docs/reference/python-api.md).

## Contributing and support

- [Documentation](docs/index.md)
- [Architecture](docs/architecture/index.md)
- [Contributing guide](CONTRIBUTING.md)
- [Code of Conduct](CODE_OF_CONDUCT.md)
- [Security policy](SECURITY.md)
- [Report a bug or request a feature](https://github.com/Ahmed41022/disk-analyzer-free/issues)

## License and third-party software

The project is licensed under the [MIT License](LICENSE). PySide6-Essentials and shiboken6 use LGPL-3.0 and remain separate dependencies. See [third-party licenses](THIRD_PARTY_LICENSES.md).

Disk Analyzer Free is not affiliated with or endorsed by JAM Software. TreeSize is a trademark of JAM Software.
