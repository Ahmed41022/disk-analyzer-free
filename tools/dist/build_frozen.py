"""Build the shared-library PyInstaller GUI and CLI bundle."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from importlib.metadata import Distribution, distribution
from pathlib import Path

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

_REPO = Path(__file__).resolve().parents[2]


def _repository_path(value: Path, *, label: str) -> Path:
    """Resolve a build path and require it to remain inside the checkout."""
    resolved = value.resolve()
    try:
        resolved.relative_to(_REPO)
    except ValueError as error:
        raise ValueError(f"{label} must be inside the repository: {resolved}") from error
    if resolved == _REPO:
        raise ValueError(f"{label} cannot be the repository root")
    return resolved


def _runtime_distributions() -> list[Distribution]:
    """Follow the installed package's requirements, including those of its GUI extra."""
    found: dict[str, Distribution] = {}
    pending = [("disk-analyzer-free", "gui")]
    while pending:
        name, extra = pending.pop()
        package = distribution(name)
        for text in package.requires or ():
            requirement = Requirement(text)
            if requirement.marker and not requirement.marker.evaluate({"extra": extra}):
                continue
            key = canonicalize_name(requirement.name)
            if key not in found:
                found[key] = distribution(requirement.name)
                pending.append((requirement.name, ""))
    return [found[name] for name in sorted(found)]


def _python_license() -> Path:
    """Find the license of the bundled interpreter, whose location differs by platform."""
    debian = f"/usr/share/doc/python{sys.version_info.major}.{sys.version_info.minor}/copyright"
    candidates = (
        Path(sys.base_prefix) / "LICENSE.txt",
        Path(os.__file__).parent / "LICENSE.txt",
        Path(debian),
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError("The Python installation does not contain its license")


def _write_python_licenses(licenses: Path) -> str:
    """Copy the license files of Python and every bundled package, and list them."""
    folder = licenses / "python"
    folder.mkdir()
    shutil.copyfile(_python_license(), folder / "Python-LICENSE.txt")
    lines = [f"\nPython {sys.version.split()[0]} (PSF-2.0). See python/Python-LICENSE.txt.\n"]
    # NumPy is not bundled. Qt and pypdf have their own notices.
    separate = {"numpy", "pyside6-essentials", "shiboken6", "pypdf"}
    for package in _runtime_distributions():
        name = canonicalize_name(package.metadata["Name"])
        if name in separate:
            continue
        files = [
            path
            for path in package.files or ()
            if path.name.upper().startswith(("LICENSE", "LICENCE", "COPYING", "NOTICE"))
        ]
        if not files:
            raise FileNotFoundError(f"The installed {name} distribution has no license file")
        for path in files:
            shutil.copyfile(package.locate_file(path), folder / f"{name}-{path.name}")
        lines.append(f"{name} {package.version}. See python/{name}-{files[0].name}.\n")
    lines.append("\nThe licenses of the native libraries are in the dafree/licenses folder.\n")
    return "".join(lines)


def _write_licenses(bundle: Path) -> None:
    """Include LGPL/GPL texts and matching Qt/PySide source pointers beside shared libraries."""
    from PySide6.QtCore import qVersion  # noqa: PLC0415 -- build environment dependency.

    licenses = bundle / "licenses"
    licenses.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(_REPO / "LICENSE", licenses / "LICENSE")
    for name in ("LGPL-3.0.txt", "GPL-3.0.txt"):
        shutil.copyfile(_REPO / "packaging" / "licenses" / name, licenses / name)
    pyside = distribution("PySide6-Essentials").version
    qt = qVersion()
    notice = (
        "Qt / PySide6 / Shiboken notices\n"
        "==============================\n\n"
        f"Qt {qt}; PySide6-Essentials {pyside}; shiboken6 {distribution('shiboken6').version}\n"
        "Used under LGPL-3.0; LGPL-3.0.txt and the incorporated GPL-3.0.txt are included.\n"
        f"Qt source: https://code.qt.io/cgit/qt/qtbase.git/tree/?h=v{qt}\n"
        f"PySide/Shiboken source: https://code.qt.io/cgit/pyside/pyside-setup.git/tree/?h=v{pyside}\n"
        "Official Qt source archives: https://download.qt.io/official_releases/qt/\n"
        "The Qt/PySide/Shiboken shared libraries remain separate and replaceable in this\n"
        "onedir bundle.\n"
        "License text sources: https://www.gnu.org/licenses/lgpl-3.0.txt and\n"
        "https://www.gnu.org/licenses/gpl-3.0.txt\n"
    )
    pypdf = distribution("pypdf")
    license_file = next(
        (
            path
            for path in pypdf.files or ()
            if path.name == "LICENSE" and path.parent.name == "licenses"
        ),
        None,
    )
    if license_file is None:
        raise FileNotFoundError("The installed pypdf distribution does not contain its license")
    shutil.copyfile(pypdf.locate_file(license_file), licenses / "pypdf-LICENSE.txt")
    notice += f"\npypdf {pypdf.version} (BSD-3-Clause). See pypdf-LICENSE.txt.\n"
    notice += _write_python_licenses(licenses)
    (licenses / "THIRD_PARTY_NOTICES.txt").write_text(notice, encoding="utf-8")


def _check_shared_qt(bundle: Path) -> None:
    """Reject a smoke bundle that does not retain Qt Core as a separate shared library."""
    names = {"Qt6Core.dll", "libQt6Core.so.6", "QtCore"}
    if not any(path.is_file() and path.name in names for path in bundle.rglob("*")):
        raise RuntimeError("Frozen bundle is missing a separate Qt Core shared library")


def _build_environment() -> dict[str, str]:
    """Keep unrelated Windows tool DLLs from shadowing Qt's OS dependencies."""
    environment = {
        name: value for name, value in os.environ.items() if not name.startswith("DAFREE_SIGN_")
    }
    if os.name == "nt":
        system = Path(os.environ["SYSTEMROOT"])
        directories = [
            Path(distribution("PySide6-Essentials").locate_file("PySide6")),
            Path(distribution("shiboken6").locate_file("shiboken6")),
            Path(sys.executable).parent,
            Path(sys.base_prefix),
            system / "System32",
            system,
        ]
        environment["PATH"] = os.pathsep.join(map(str, directories))
    return environment


def build(out: Path) -> Path:
    """Run PyInstaller and return the built GUI executable path."""
    output = _repository_path(out, label="Output directory")
    onedir = output / "DiskAnalyzerFree"
    bundle = onedir.with_suffix(".app") if sys.platform == "darwin" else onedir
    for existing in {bundle, onedir}:
        if existing.exists():
            raise FileExistsError(f"Refusing to overwrite an existing bundle directory: {existing}")

    work = _repository_path(
        _REPO / "build" / f"frozen-{sys.platform}" / output.name, label="Work directory"
    )
    work.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    environment = _build_environment()
    if sys.platform == "darwin":
        # Collect macOS notices before BUNDLE creates and signs its Resources.
        resources = work / "release-resources"
        _write_licenses(resources)
        environment["DAFREE_FROZEN_LICENSES"] = str(resources / "licenses")
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--distpath",
        str(output),
        "--workpath",
        str(work),
        str(_REPO / "packaging" / "pyinstaller" / "dafree.spec"),
    ]
    subprocess.run(  # noqa: S603 -- fixed interpreter/module; repository-validated output paths.
        command, cwd=_REPO, env=environment, check=True
    )
    _check_shared_qt(bundle)
    if sys.platform == "darwin":
        launchers = bundle / "Contents" / "MacOS"
    else:
        launchers = bundle
        _write_licenses(bundle)
    suffix = ".exe" if os.name == "nt" else ""
    executable = launchers / f"DiskAnalyzerFree{suffix}"
    cli = launchers / f"dafree{suffix}"
    for launcher in (executable, cli):
        if not launcher.is_file():
            raise FileNotFoundError(f"PyInstaller did not create the expected executable: {launcher}")
    return executable.resolve()


def main() -> int:
    """Parse the requested output directory and build the frozen GUI bundle."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path, help="repository-local output directory")
    args = parser.parse_args()
    try:
        executable = build(args.out)
    except (
        FileExistsError,
        FileNotFoundError,
        RuntimeError,
        ValueError,
        subprocess.CalledProcessError,
    ) as error:
        parser.error(str(error))
    print(executable)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
