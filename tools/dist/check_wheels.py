"""Check the complete set of Python distribution artifacts before publication."""

import argparse
import gettext
import io
import re
import struct
import sys
import tarfile
import tomllib
import zipfile
from pathlib import Path, PurePosixPath

TARGETS = {
    "linux-x86_64",
    "linux-aarch64",
    "macos-x86_64",
    "macos-arm64",
    "windows-amd64",
    "windows-arm64",
}
LOCALES = ("en_US", "ar", "de")
MAX_MANYLINUX_MINOR = 28
MAX_MACOS_VERSION = (13, 0)
SOURCE_FILES = {
    "pyproject.toml",
    "CMakeLists.txt",
    "CMakePresets.json",
    "cmake/Dependencies.cmake",
    "cmake/CompilerWarnings.cmake",
    "cmake/Sanitizers.cmake",
    "core/CMakeLists.txt",
    "core/include/dafree/scan.hpp",
    "bindings/CMakeLists.txt",
    "bindings/src/module.cpp",
    "src/dafree/__init__.py",
    "tools/wheel_smoke.py",
    "LICENSE",
    "LICENSES/Unicode-Data-Files-and-Software-License.txt",
    *(f"src/dafree/i18n/locales/{locale}/LC_MESSAGES/dafree.po" for locale in LOCALES),
}


def platform_target(tag: str) -> str:
    """Map a wheel platform tag to a supported release target."""
    if (match := re.fullmatch(r"manylinux_2_(\d+)_(x86_64|aarch64)", tag)) and int(
        match[1]
    ) <= MAX_MANYLINUX_MINOR:
        return f"linux-{match[2]}"
    if (match := re.fullmatch(r"macosx_(\d+)_(\d+)_(x86_64|arm64)", tag)) and (
        int(match[1]),
        int(match[2]),
    ) <= MAX_MACOS_VERSION:
        return f"macos-{match[3]}"
    if tag == "win_amd64":
        return "windows-amd64"
    if tag == "win_arm64":
        return "windows-arm64"
    raise ValueError(f"Unexpected platform tag: {tag}")


def check_wheel(path: Path) -> tuple[str, str]:
    """Validate wheel tags, native module and all compiled message catalogues."""
    name, python, abi, platforms = path.name.removesuffix(".whl").rsplit("-", 3)
    match = re.fullmatch(r"disk_analyzer_free-(.+)", name)
    if match is None or (python, abi) != ("cp312", "abi3"):
        raise ValueError(f"{path.name}: expected disk-analyzer-free cp312-abi3 wheel")
    targets = {platform_target(tag) for tag in platforms.split(".")}
    if len(targets) != 1:
        raise ValueError(f"{path.name}: mixed platform targets")
    target = targets.pop()
    with zipfile.ZipFile(path) as wheel:
        names = wheel.namelist()
        if len(names) != len(set(names)):
            raise ValueError(f"{path.name}: duplicate archive entries")
        metadata = [name for name in names if name.endswith(".dist-info/WHEEL")]
        if len(metadata) != 1:
            raise ValueError(f"{path.name}: expected one WHEEL metadata file")
        tags = {
            line.removeprefix("Tag: ").strip()
            for line in wheel.read(metadata[0]).decode("utf-8").splitlines()
            if line.startswith("Tag: ")
        }
        if tags != {f"{python}-{abi}-{tag}" for tag in platforms.split(".")}:
            raise ValueError(f"{path.name}: WHEEL metadata tags differ from filename")
        extension = (
            r"dafree/_core(?:\.abi3)?\.pyd"
            if target.startswith("windows-")
            else r"dafree/_core\.abi3\.so"
        )
        modules = [name for name in names if re.fullmatch(extension, name)]
        if len(modules) != 1:
            raise ValueError(f"{path.name}: expected one native abi3 module")
        with wheel.open(modules[0]) as module:
            header = module.read(4)
        magic = (
            {b"MZ"}
            if target.startswith("windows-")
            else {b"\x7fELF"}
            if target.startswith("linux-")
            else {b"\xcf\xfa\xed\xfe", b"\xfe\xed\xfa\xcf"}
        )
        if not any(header.startswith(value) for value in magic):
            raise ValueError(f"{path.name}: native module has an invalid binary header")
        for locale in LOCALES:
            catalogue = f"dafree/i18n/locales/{locale}/LC_MESSAGES/dafree.mo"
            try:
                gettext.GNUTranslations(io.BytesIO(wheel.read(catalogue)))
            except (KeyError, OSError, ValueError, EOFError, struct.error) as error:
                raise ValueError(f"{path.name}: invalid catalogue {catalogue}") from error
    return target, match[1]


def check_sdist(path: Path) -> str:
    """Check that the source archive contains the inputs needed for a fresh build."""
    match = re.fullmatch(r"disk_analyzer_free-(.+)\.tar\.gz", path.name)
    if match is None:
        raise ValueError(f"{path.name}: unexpected source distribution name")
    root = path.name.removesuffix(".tar.gz")
    with tarfile.open(path, "r:gz") as archive:
        files = set()
        for member in archive.getmembers():
            parts = PurePosixPath(member.name).parts
            if not parts or parts[0] != root or ".." in parts or member.name.startswith("/"):
                raise ValueError(f"{path.name}: invalid source archive path {member.name}")
            if member.isfile():
                if "__pycache__" in parts or member.name.endswith(
                    (".pyc", ".pyo", ".pyd", ".so", ".dll", ".dylib")
                ):
                    raise ValueError(f"{path.name}: generated file in sdist: {member.name}")
                files.add("/".join(parts[1:]))
        missing = SOURCE_FILES - files
        if missing:
            raise ValueError(f"{path.name}: missing source files: {', '.join(sorted(missing))}")
    return match[1]


def check_distributions(directory: Path, expected_version: str) -> dict[str, Path]:
    """Require exactly one matching wheel per target and one matching sdist."""
    artifacts = sorted(path for path in directory.rglob("*") if path.is_file())
    wheels = [path for path in artifacts if path.name.endswith(".whl")]
    sdists = [path for path in artifacts if path.name.endswith(".tar.gz")]
    if len(wheels) != len(TARGETS) or len(sdists) != 1 or len(artifacts) != len(wheels) + 1:
        raise ValueError(f"Expected {len(TARGETS)} wheels and one .tar.gz sdist in {directory}")
    version = check_sdist(sdists[0])
    if version != expected_version:
        raise ValueError(f"Source distribution version {version} differs from {expected_version}")
    found: dict[str, Path] = {}
    for wheel in wheels:
        target, wheel_version = check_wheel(wheel)
        if wheel_version != version:
            raise ValueError(f"{wheel.name}: version differs from the sdist")
        if target in found:
            raise ValueError(f"Duplicate wheel target: {target}")
        found[target] = wheel
    if set(found) != TARGETS:
        raise ValueError(f"Missing wheel targets: {', '.join(sorted(TARGETS - found.keys()))}")
    return found


def main() -> int:
    """Validate the artifact directory and print the verified inventory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    try:
        project = Path(__file__).resolve().parents[2] / "pyproject.toml"
        with project.open("rb") as file:
            version = tomllib.load(file)["project"]["version"]
        wheels = check_distributions(args.directory, version)
    except (OSError, ValueError, tarfile.TarError, zipfile.BadZipFile) as error:
        print(error, file=sys.stderr)
        return 1
    for target, path in sorted(wheels.items()):
        print(f"{target}: {path.name}")
    print("Source distribution verified")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
