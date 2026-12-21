"""Package the frozen Windows GUI as a portable ZIP."""

import argparse
from collections.abc import Iterator
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

_MARKER = Path(__file__).resolve().parents[2] / "packaging" / "windows" / "portable.txt"


def _bundle_entries(directory: Path) -> Iterator[Path]:
    """Walk ordinary files and directories without following links or junctions."""
    for entry in sorted(directory.iterdir(), key=lambda path: path.name):
        if entry.is_symlink() or entry.is_junction():
            raise ValueError(f"Bundle contains a link: {entry}")
        if entry.is_dir():
            yield entry
            yield from _bundle_entries(entry)
        elif entry.is_file():
            yield entry
        else:
            raise ValueError(f"Bundle contains a non-regular file: {entry}")


def make_portable(bundle: Path, output: Path) -> Path:
    """Write a new archive with the marker beside the GUI executable."""
    bundle = bundle.resolve(strict=True)
    if not (bundle / "DiskAnalyzerFree.exe").is_file():
        raise ValueError(f"Expected DiskAnalyzerFree.exe in the frozen Windows bundle: {bundle}")
    if any(entry.name.casefold() in {"data", "portable.txt"} for entry in bundle.iterdir()):
        raise ValueError(f"Expected a fresh frozen bundle without portable files: {bundle}")
    output = output.absolute()
    if output.suffix.lower() != ".zip" or output.resolve().is_relative_to(bundle):
        raise ValueError("Choose a .zip archive outside the frozen bundle.")

    entries = list(_bundle_entries(bundle))
    stream = output.open("xb")
    try:
        with stream, ZipFile(stream, "w", compression=ZIP_DEFLATED) as archive:
            for entry in entries:
                archive.write(entry, entry.relative_to(bundle).as_posix())
            archive.write(_MARKER, "portable.txt")
    except BaseException:
        output.unlink()
        raise
    return output


def main() -> int:
    """Build a portable ZIP from an existing Windows GUI bundle."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True, type=Path, help="frozen Windows GUI directory")
    parser.add_argument("--out", required=True, type=Path, help="new portable ZIP path")
    args = parser.parse_args()
    try:
        archive = make_portable(args.bundle, args.out)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    print(archive)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
