"""Exercise the installed abi3 wheel outside the source checkout."""

import argparse
import gettext
import importlib.metadata
import importlib.util
import platform
import sys
import sysconfig
from pathlib import Path
from tempfile import TemporaryDirectory

from dafree.api import (
    FilterKind,
    FilterSpec,
    ScanRequest,
    TreeView,
    ViewOptions,
    format_size,
    parse_size,
    scan,
)


def verify_wheel_layout() -> None:
    """Verify ABI tags, import location, notices, and compiled message catalogues."""
    distribution = importlib.metadata.distribution("disk-analyzer-free")
    metadata = distribution.read_text("WHEEL") or ""
    tags = [line for line in metadata.splitlines() if line.startswith("Tag: ")]
    if not tags or any(not tag.startswith("Tag: cp312-abi3-") for tag in tags):
        raise RuntimeError("Expected a cp312-abi3 wheel")

    spec = importlib.util.find_spec("dafree._core")
    if spec is None or spec.origin is None:
        raise RuntimeError("Native extension is missing")
    extension = Path(spec.origin).resolve()
    if not extension.is_relative_to(Path(sysconfig.get_path("platlib")).resolve()):
        raise RuntimeError("Native extension must come from the installed wheel")

    files = distribution.files or ()
    installed_licenses = {
        path.as_posix().split(".dist-info/licenses/", 1)[1]
        for path in files
        if ".dist-info/licenses/" in path.as_posix() and path.locate().is_file()
    }
    missing = {
        "LICENSE",
        "LICENSES/Unicode-Data-Files-and-Software-License.txt",
    } - installed_licenses
    if missing:
        raise RuntimeError(
            f"Installed wheel is missing license files: {', '.join(sorted(missing))}"
        )

    package = extension.parent
    notices = package / "licenses"
    for filename in (
        "BLAKE3.txt",
        "nanobind.txt",
        "PCRE2.txt",
        "robin-map.txt",
        "xxHash.txt",
        "ZSTD.txt",
    ):
        if not (notices / filename).read_bytes():
            raise RuntimeError(f"Installed wheel license file is empty: {filename}")
    if "Redistribution" not in (notices / "PCRE2.txt").read_text(encoding="utf-8"):
        raise RuntimeError("Installed wheel must include the linked PCRE2 license")

    for locale in ("en_US", "ar", "de"):
        catalogue = package / "i18n" / "locales" / locale / "LC_MESSAGES" / "dafree.mo"
        with catalogue.open("rb") as stream:
            gettext.GNUTranslations(stream)


def main() -> None:
    """Exercise native scanning, regular expressions, and units from the installed wheel."""
    verify_wheel_layout()
    with TemporaryDirectory(prefix="dafree-wheel-") as directory:
        root = Path(directory)
        payload = b"wheel verification"
        sample = root / "sample.bin"
        sample.write_bytes(payload)
        tree = scan(ScanRequest(targets=[root])).tree
        node = tree.node(tree.roots()[0])
        if node.size != len(payload) or node.files != 1 or tree.find_path(sample) is None:
            raise RuntimeError("Installed wheel scan returned incorrect totals or paths")
        view = TreeView(tree, ViewOptions(filter=FilterSpec(FilterKind.REGEX, regex=r"\.bin$")))
        rows = view.rows(1, 1)
        expected_rows = 2  # One target root and one matching file.
        if (
            view.row_count != expected_rows
            or len(rows) != 1
            or rows[0][4:6] != (sample.name, len(payload))
        ):
            raise RuntimeError("Installed wheel native regex view returned incorrect rows")
    sample_size = 512
    if parse_size(format_size(sample_size)) != sample_size:
        raise RuntimeError("Installed wheel unit conversion failed")
    print(f"Verified cp312-abi3 wheel on {platform.system()} / Python {platform.python_version()}")


def run_tests(*, skip_mounts: bool) -> int:
    """Run headless tests against the wheel already loaded by the smoke checks."""
    import pytest  # noqa: PLC0415 -- The smoke check also runs in runtime-only installs.

    project = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(project))  # Source checkout uses a src/ layout; import tests and tools.
    markers = "not slow and not gui"
    if skip_mounts:
        markers += " and not needs_mounts"
    return pytest.main(
        [
            "-p",
            "no:pytest-qt",
            "-q",
            "-m",
            markers,
            str(project / "tests" / "unit"),
            str(project / "tests" / "integration"),
        ]
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pytest", action="store_true", help="Run the headless test suite")
    parser.add_argument("--skip-mounts", action="store_true", help="Skip the mount tests in pytest")
    args = parser.parse_args()
    main()
    if args.pytest:
        raise SystemExit(run_tests(skip_mounts=args.skip_mounts))
