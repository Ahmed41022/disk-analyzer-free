"""Validate the shared payload and build settings for the Windows installers."""

import os
import struct
from pathlib import Path

from packaging.version import Version

from tools.dist.make_portable import _bundle_entries

_MACHINE = {"x64": 0x8664, "arm64": 0xAA64}


def tool_environment() -> dict[str, str]:
    """Keep Windows signing material out of installer compiler environments."""
    return {key: value for key, value in os.environ.items() if not key.startswith("DAFREE_SIGN_")}


def windows_payload(bundle: Path, arch: str) -> Path:
    """Require a fresh Windows bundle containing both native PE launchers."""
    if arch not in _MACHINE:
        raise ValueError(f"Unsupported Windows installer architecture: {arch}")
    root = bundle.resolve(strict=True)
    if any(entry.name.casefold() in {"data", "portable.txt"} for entry in root.iterdir()):
        raise ValueError(f"Expected a fresh bundle without portable files: {root}")
    entries = set(_bundle_entries(root))
    for name in ("DiskAnalyzerFree.exe", "dafree.exe"):
        executable = root / name
        if executable not in entries or _pe_machine(executable) != _MACHINE[arch]:
            raise ValueError(f"Expected a native {arch} PE launcher: {executable}")
    return root


def _pe_machine(executable: Path) -> int | None:
    with executable.open("rb") as stream:
        dos = stream.read(64)
        if len(dos) != 64 or dos[:2] != b"MZ":
            return None
        (offset,) = struct.unpack_from("<I", dos, 60)
        stream.seek(offset)
        header = stream.read(6)
        if len(header) != 6 or header[:4] != b"PE\0\0":
            return None
        return int.from_bytes(header[4:], "little")


def installer_versions(version: str) -> tuple[str, str, str]:
    """Return display, MSI product and Win32 fixed file versions."""
    parsed = Version(version)
    if len(parsed.release) != 3 or any(
        value > limit for value, limit in zip(parsed.release, (255, 255, 65535), strict=True)
    ):
        raise ValueError(f"Expected a version with MSI-compatible major, minor and build: {version}")
    product = ".".join(map(str, parsed.release))
    return str(parsed), product, product + ".0"


def installer_output(output: Path, suffix: str, bundle: Path) -> Path:
    """Validate the requested installer path before invoking the build tool."""
    path = output.absolute()
    if path.suffix.casefold() != suffix:
        raise ValueError(f"Expected an {suffix} installer path: {path}")
    if path.exists() or path.is_symlink():
        raise FileExistsError(f"Installer already exists: {path}")
    if path.resolve().is_relative_to(bundle):
        raise ValueError(f"Choose an installer path outside the frozen bundle: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    return path
