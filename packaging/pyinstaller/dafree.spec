"""Build the windowed and console launchers against one installed runtime."""

import filecmp
import os
import plistlib
import sys
import tomllib
from pathlib import Path, PurePosixPath

from packaging.version import Version
from PyInstaller.config import CONF
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

repo = Path(SPECPATH).resolve().parents[1]
with (repo / "pyproject.toml").open("rb") as pyproject:
    version = str(Version(tomllib.load(pyproject)["project"]["version"]))
entries = repo / "tools" / "dist"


def keep_qt_entry(entry):
    # The app paints with Qt's raster widgets. Keep native and offscreen
    # platforms, SVG handlers, input methods, desktop themes, and styles.
    path = PurePosixPath(entry[0].replace("\\", "/"))
    name = path.name.casefold()
    if name == "opengl32sw.dll" and "PySide6" in path.parts:
        return False
    # Drop both the private Qt libraries and PyInstaller's top-level aliases
    # for the excluded EGLFS and Wayland platforms. XCB and offscreen do not
    # have ELF dependencies on these libraries.
    if sys.platform == "linux" and name.partition(".so")[0] in {
        "libqt6eglfsdeviceintegration",
        "libqt6eglfskmsgbmsupport",
        "libqt6eglfskmssupport",
        "libqt6opengl",
        "libqt6waylandclient",
        "libqt6wlshellintegration",
    }:
        return False
    if "PySide6" not in path.parts:
        return True
    if "translations" in path.parts and name.endswith(".qm"):
        return name.startswith(("qtbase_ar.", "qtbase_de.", "qtbase_en."))
    if "plugins" not in path.parts:
        return True
    category = path.parts[path.parts.index("plugins") + 1]
    if category == "platforms":
        return name in {
            "qwindows.dll", "qoffscreen.dll", "libqxcb.so", "libqoffscreen.so",
            "libqcocoa.dylib", "libqoffscreen.dylib",
        }
    if category in {"imageformats", "iconengines"}:
        return name.startswith(("qsvg", "libqsvg"))
    if category == "platforminputcontexts":
        # Dead keys, Compose and IBus. The virtual keyboard needs QML.
        return name != "libqtvirtualkeyboardplugin.so"
    if category == "tls":
        # The update check uses the encryption of the system. Linux has it in OpenSSL.
        return name.startswith(("qschannel", "libqsecuretransport", "libqopenssl"))
    if category == "styles":
        # The app always uses Fusion, which is part of Qt Widgets.
        return name != "qmodernwindowsstyle.dll"
    return category == "platformthemes"


def application_icon():
    if sys.platform == "win32":
        return str(repo / "packaging" / "windows" / "dafree.ico")
    return None


def version_resource(name):
    if sys.platform != "win32":
        return None
    release = Version(version).release
    file_version = ", ".join(map(str, (*release, 0, 0, 0)[:4]))
    template = (repo / "packaging" / "windows" / "version_info.txt").read_text(encoding="utf-8")
    output = Path(CONF["workpath"]) / f"{name}-version.txt"
    output.write_text(
        template.replace("@FILE_VERSION@", file_version)
        .replace("@VERSION@", version)
        .replace("@LAUNCHER@", name),
        encoding="utf-8",
    )
    return str(output)


# The app reads the compiled translations, not their sources.
datas = collect_data_files("dafree", excludes=["**/*.po", "**/*.pot"])
# The app lists the changes of a new version after an update.
datas.append((str(repo / "CHANGELOG.md"), "."))
excludes = [
    "numpy",
    "pytest",
    "tkinter",
    "unittest",
    # The CLI uses Rich tables and progress. Rich's demo and unused formatting
    # helpers otherwise pull its syntax lexers into every frozen Python archive.
    "rich.markdown",
    "rich.syntax",
    "rich.traceback",
]
if sys.platform != "linux":
    excludes.append("PySide6.QtDBus")
if sys.platform == "darwin":
    licenses = Path(os.environ["DAFREE_FROZEN_LICENSES"])
    # A directory entry would lose its own name, so list each file with its folder.
    datas.extend(
        (str(path), str(Path("licenses", path.relative_to(licenses)).parent))
        for path in sorted(licenses.rglob("*"))
        if path.is_file()
    )

is_linux = sys.platform == "linux"
scripts = ["linux_entry.py"] if is_linux else ["gui_entry.py", "cli_entry.py"]
a = Analysis(
    [str(entries / script) for script in scripts],
    pathex=[str(repo)],
    datas=datas,
    # The command line imports these by name when they are first used.
    hiddenimports=[*collect_submodules("dafree.cli.commands"), "dafree._version"],
    excludes=excludes,
)
if is_linux:
    # Use the target desktop distribution's shared system libraries alongside the
    # private Qt, ICU, and CPython libraries kept with the application.
    a.exclude_system_libraries()
pyz = PYZ(a.pure)
gui_scripts = [entry for entry in a.scripts if entry[0] != "cli_entry"]
cli_scripts = [entry for entry in a.scripts if entry[0] != "gui_entry"]

gui = EXE(
    pyz, gui_scripts, [], exclude_binaries=True, name="DiskAnalyzerFree",
    console=False, upx=False, append_pkg=not is_linux, version=version_resource("DiskAnalyzerFree"),
    icon=application_icon(),
)
cli = EXE(
    pyz, cli_scripts, [], exclude_binaries=True, name="dafree",
    console=True, upx=False, append_pkg=not is_linux, version=version_resource("dafree"),
    icon=application_icon(),
)
app = COLLECT(
    gui, cli, list(filter(keep_qt_entry, a.binaries)), list(filter(keep_qt_entry, a.datas)),
    strip=is_linux, upx=False, name="DiskAnalyzerFree",
)
if is_linux:
    # Both native executables use the same dispatcher and load their adjacent
    # PyInstaller archive. Leave one copy for the bundle and all package formats.
    gui_archive = Path(app.name) / "DiskAnalyzerFree.pkg"
    cli_archive = Path(app.name) / "dafree.pkg"
    if not filecmp.cmp(gui_archive, cli_archive, shallow=False):
        raise RuntimeError("Linux launchers did not produce identical Python archives")
    cli_archive.unlink()
    cli_archive.symlink_to(gui_archive.name)

if sys.platform == "darwin":
    template = (repo / "packaging" / "macos" / "Info.plist.in").read_text(encoding="utf-8")
    info = plistlib.loads(template.replace("@VERSION@", version).encode("utf-8"))
    bundle = BUNDLE(
        app, name="DiskAnalyzerFree.app", bundle_identifier=info["CFBundleIdentifier"], info_plist=info,
        icon=str(repo / "packaging" / "macos" / "dafree.icns"),
    )
