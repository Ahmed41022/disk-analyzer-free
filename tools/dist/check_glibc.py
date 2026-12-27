"""Check the actual GNU libc version requirements in Linux release binaries."""

import argparse
import os
import re
import shutil
import subprocess
from pathlib import Path

GLIBC_LIMITS = {"x86_64": (2, 35), "aarch64": (2, 39)}
_VERSION = re.compile(r"\bName: GLIBC_([0-9]+(?:\.[0-9]+)+)\b")


def check_glibc(bundle: Path, arch: str) -> None:
    """Require the GNU libc baseline for the named architecture."""
    maximum = GLIBC_LIMITS[arch]
    limit = ".".join(map(str, maximum))
    readelf = shutil.which("readelf")
    if readelf is None:
        raise FileNotFoundError("readelf is required to verify Linux ELF binaries")
    inspected = 0
    found = 0
    for path in bundle.rglob("*"):
        if not path.is_file() or path.is_symlink():
            continue
        with path.open("rb") as stream:
            if stream.read(4) != b"\x7fELF":
                continue
        output = subprocess.check_output(  # noqa: S603 -- read-only ELF metadata.
            [readelf, "--wide", "--version-info", str(path)],
            env=os.environ | {"LC_ALL": "C"},
            text=True,
        )
        requirements = output.partition("Version needs section")[2]
        for number in _VERSION.findall(requirements):
            found += 1
            if tuple(map(int, number.split("."))) > maximum:
                raise ValueError(
                    f"{path} requires GLIBC_{number}; expected at most GLIBC_{limit} for {arch}"
                )
        inspected += 1
    if not inspected:
        raise ValueError(f"No ELF files to inspect in {bundle}")
    if not found:
        raise ValueError(f"No GNU libc version requirements parsed in {bundle}")
    print(f"Verified the GNU libc {limit} limit for {arch} across {inspected} ELF files")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--arch", required=True, choices=GLIBC_LIMITS)
    args = parser.parse_args()
    try:
        check_glibc(args.bundle, args.arch)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.error(str(error))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
