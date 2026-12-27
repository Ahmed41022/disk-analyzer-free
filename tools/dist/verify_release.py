"""Verify the accepted application and Python artifacts and write SHA256SUMS.txt."""

import argparse
import hashlib
import sys
from pathlib import Path

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from tools.dist.check_wheels import check_distributions
from tools.dist.package import TARGETS, artifact_names


def verify_installers(directory: Path, version: str) -> list[Path]:
    """Require exactly the expected architecture packages from each build job."""
    expected = {f"installer-{target}" for target in TARGETS}
    if {entry.name for entry in directory.iterdir()} != expected:
        raise ValueError("Missing or unexpected installer build artifacts")
    files = []
    for target in TARGETS:
        folder = directory / f"installer-{target}"
        names = set(artifact_names(target, version))
        artifacts = list(folder.iterdir())
        if {file.name for file in artifacts} != names or any(
            not file.is_file() or file.is_symlink() or not file.stat().st_size for file in artifacts
        ):
            raise ValueError(f"Missing, empty or unexpected packages for {target}")
        files.extend(artifacts)
    return files


def write_checksums(files: list[Path], output: Path) -> None:
    """Write sorted portable filenames and digests using sha256sum's text format."""
    if len({file.name for file in files}) != len(files):
        raise ValueError("Release artifact filenames must be unique")
    lines = []
    for file in sorted(files, key=lambda path: path.name):
        with file.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        lines.append(f"{digest}  {file.name}\n")
    with output.open("x", encoding="utf-8", newline="\n") as stream:
        stream.writelines(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True)
    parser.add_argument("--installers", required=True, type=Path)
    parser.add_argument("--python", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    try:
        packages = verify_installers(args.installers, args.version)
        check_distributions(args.python, args.version)
        packages.extend(path for path in args.python.rglob("*") if path.is_file())
        write_checksums(packages, args.out)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(f"Verified {len(packages)} release artifacts")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
