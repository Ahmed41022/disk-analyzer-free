"""Build package-specific ICU locale data while keeping Qt's ICU code libraries."""

import argparse
import os
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path
from zipfile import ZipFile

from tools.dist.packaging_tools import fetch

_REPO = Path(__file__).resolve().parents[2]
_SOURCE = "https://github.com/unicode-org/icu/releases/download/release-73-2/"
_SOURCE_HASH = "818a80712ed3caacd9b652305e01afc7fa167e6f2e94996da44b90c2ab604ce1"
_DATA_HASH = "ca1ee076163b438461e484421a7679fc33a64cd0a54f9d4b401893fa1eb42701"
_LIBRARY = "libicudata.so.73"
_FILTER = _REPO / "packaging" / "linux" / "icu-locales.json"


def _build(output: Path, jobs: int) -> tuple[Path, Path]:
    """Build the ABI-compatible data library from pinned Unicode release sources."""
    cache = _REPO / "build" / "release-tools" / "icu"
    source_archive = fetch(cache, f"{_SOURCE}icu4c-73_2-src.tgz", _SOURCE_HASH)
    data_archive = fetch(cache, f"{_SOURCE}icu4c-73_2-data.zip", _DATA_HASH)
    with tarfile.open(source_archive) as source:
        source.extractall(output, filter="data")
    source_dir = output / "icu" / "source"
    # The release tarball contains a prebuilt .dat that would bypass the locale filter.
    for path in (source_dir / "data" / "in").glob("*.dat"):
        path.unlink()
    with ZipFile(data_archive) as data:
        data.extractall(source_dir)  # noqa: S202 -- Pinned official data source archive.
    if not (source_dir / "data" / "locales" / "root.txt").is_file():
        raise FileNotFoundError("Missing ICU locale sources")
    build = output / "build"
    build.mkdir()
    make = shutil.which("make")
    if make is None:
        raise FileNotFoundError("GNU make is required to build ICU locale data")
    commands = (
        [
            str(source_dir / "runConfigureICU"),
            "Linux",
            "--disable-samples",
            "--disable-tests",
            "--disable-extras",
            "--disable-icuio",
            "--with-data-packaging=library",
        ],
        [make, f"-j{jobs}"],
    )
    log = output / "icu-build.log"
    with log.open("w", encoding="utf-8") as stream:
        for command in commands:
            result = subprocess.run(  # noqa: S603 -- Build pinned and verified ICU sources.
                command,
                cwd=build,
                env=os.environ | {"ICU_DATA_FILTER_FILE": str(_FILTER)},
                stdout=stream,
                stderr=subprocess.STDOUT,
                check=False,
            )
            if result.returncode:
                stream.flush()
                details = "\n".join(log.read_text(errors="replace").splitlines()[-25:])
                raise RuntimeError(f"ICU data build failed ({result.returncode})\n{details}")
    return (build / "lib" / _LIBRARY).resolve(strict=True), output / "icu" / "LICENSE"


def trim_icu(bundle: Path, jobs: int) -> None:
    """Replace only the bundled ICU data library and include its source notice."""
    bundle = bundle.resolve(strict=True)
    targets = {path.resolve(strict=True) for path in bundle.rglob(_LIBRARY) if path.is_file()}
    if not targets or any(not path.is_relative_to(bundle) for path in targets):
        raise ValueError(f"Expected packaged ICU 73 data in {bundle}")
    native = shutil.which("readelf")
    if native is None:
        raise FileNotFoundError("readelf is required to verify the ICU data ABI")
    with tempfile.TemporaryDirectory(prefix="dafree-icu-") as work:
        library, license_file = _build(Path(work), jobs)
        metadata = subprocess.check_output(  # noqa: S603 -- Read-only ELF inspection.
            [native, "--wide", "--dynamic", "--dyn-syms", library],
            env=os.environ | {"LC_ALL": "C"},
            text=True,
        )
        if f"[{_LIBRARY}]" not in metadata or " icudt73_dat" not in metadata:
            raise ValueError("Built ICU data library does not expose the expected 73 ABI")
        for target in targets:
            if library.stat().st_size >= target.stat().st_size:
                raise ValueError("Filtered ICU data is not smaller than the bundled data")
            print(f"{target.name}: {target.stat().st_size} to {library.stat().st_size} bytes")
            shutil.copyfile(library, target)
        notices = bundle / "licenses"
        shutil.copyfile(license_file, notices / "ICU-LICENSE.txt")
        shutil.copyfile(_FILTER, notices / "icu-locales.json")
        (notices / "ICU-NOTICE.txt").write_text(
            "This bundle uses a locale-filtered data library built from ICU 73.2.\n"
            f"Corresponding source\n{_SOURCE}icu4c-73_2-src.tgz\n"
            f"Corresponding data sources\n{_SOURCE}icu4c-73_2-data.zip\n"
            "See icu-locales.json for the ICU data build filter.\n",
            encoding="utf-8",
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--jobs", type=int, default=2)
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    try:
        trim_icu(args.bundle, args.jobs)
    except (OSError, ValueError, RuntimeError) as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
