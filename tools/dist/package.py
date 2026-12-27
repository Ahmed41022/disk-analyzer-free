"""Package a frozen Disk Analyzer Free bundle for one release target."""

import argparse
import re
import sys
import tempfile
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

TARGETS = (
    "linux-x86_64",
    "linux-aarch64",
    "macos-arm64",
    "macos-x86_64",
    "windows-x64",
    "windows-arm64",
)


def artifact_names(label: str, version: str) -> tuple[str, ...]:
    """Return the release filenames for a supported target."""
    if label not in TARGETS:
        raise ValueError(f"Unknown release target: {label}")
    if re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version) is None:
        raise ValueError(f"Expected a numeric release version: {version}")
    os_name, arch = label.split("-", maxsplit=1)
    name = f"DiskAnalyzerFree-{version}"
    if os_name == "windows":
        return f"{name}-{arch}.msi", f"{name}-{arch}-setup.exe", f"{name}-{label}-portable.zip"
    suffixes = ("deb", "rpm", "AppImage", "tar.gz") if os_name == "linux" else ("dmg", "app.zip")
    return tuple(f"{name}-{label}.{suffix}" for suffix in suffixes)


def _package_windows(
    bundle: Path, output: Path, args: argparse.Namespace, arch: str, names: tuple[str, ...]
) -> None:
    from tools.dist.make_inno import make_inno  # noqa: PLC0415 -- Windows packaging only.
    from tools.dist.make_msi import make_msi  # noqa: PLC0415 -- Windows packaging only.
    from tools.dist.make_portable import make_portable  # noqa: PLC0415 -- Windows packaging only.
    from tools.dist.sign_windows import sign_windows  # noqa: PLC0415 -- Windows packaging only.

    if args.sign:
        sign_windows((bundle / "DiskAnalyzerFree.exe", bundle / "dafree.exe"))
    msi, setup, portable = (output / name for name in names)
    make_msi(bundle, msi, version=args.version, arch=arch, wix=args.wix)
    make_inno(bundle, setup, version=args.version, arch=arch, iscc=args.iscc)
    if args.sign:
        sign_windows((msi, setup))
    make_portable(bundle, portable)


def _package(args: argparse.Namespace) -> tuple[str, ...]:
    names = artifact_names(args.label, args.version)
    os_name, arch = args.label.split("-", maxsplit=1)
    bundle = args.frozen / ("DiskAnalyzerFree.app" if os_name == "macos" else "DiskAnalyzerFree")
    bundle = bundle.resolve(strict=True)
    output = args.out.resolve()
    if output.exists() or output.is_relative_to(bundle):
        raise ValueError(f"Choose a new output directory outside the bundle: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="dafree-packages-", dir=output.parent) as directory:
        staged = Path(directory) / "release"
        staged.mkdir()
        if os_name == "linux":
            from tools.dist.package_linux import package_linux  # noqa: PLC0415 -- Linux only.

            package_linux(bundle, staged, version=args.version, arch=arch)
        elif os_name == "macos":
            from tools.dist.package_macos import (  # noqa: PLC0415 -- macOS only.
                package_macos,
                signing_credentials,
            )

            if args.sign:
                with signing_credentials() as credentials:
                    package_macos(
                        bundle,
                        staged,
                        version=args.version,
                        arch=arch,
                        codesign_identity=credentials.identity,
                        notary_profile=credentials.profile,
                        keychain=credentials.keychain,
                    )
            else:
                package_macos(bundle, staged, version=args.version, arch=arch)
        else:
            _package_windows(bundle, staged, args, arch, names)
        if {item.name for item in staged.iterdir()} != set(names):
            raise ValueError(f"Unexpected package inventory for {args.label}")
        if any(
            not (staged / name).is_file() or not (staged / name).stat().st_size for name in names
        ):
            raise ValueError(f"Missing or empty release package for {args.label}")
        staged.rename(output)
    return names


def main() -> int:
    """Build the packages and print the resulting artifact paths."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--label", required=True, choices=TARGETS)
    parser.add_argument("--version", required=True)
    parser.add_argument("--frozen", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--wix", default="wix")
    parser.add_argument("--iscc", default="ISCC.exe")
    parser.add_argument("--sign", action="store_true")
    args = parser.parse_args()
    try:
        names = _package(args)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    for name in names:
        print(args.out / name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
