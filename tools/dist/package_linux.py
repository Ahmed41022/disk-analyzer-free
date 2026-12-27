"""Build the AppImage, DEB, RPM and onedir tarball for a native Linux bundle."""

import os
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

from tools.dist.check_glibc import GLIBC_LIMITS
from tools.dist.packaging_tools import fetch

_REPO = Path(__file__).resolve().parents[2]
_METADATA = _REPO / "packaging" / "linux"
_APP_ID = "io.github.Ahmed41022.diskanalyzerfree"
_APPIMAGETOOL_VERSION = "1.9.1"
_RUNTIME_VERSION = "20251108"
_NFPM_VERSION = "2.48.0"
_ASSET_HASHES = {
    "x86_64": (
        "ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0",
        "2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d",
        "6d7f9a28b2f397934403950fcbba83f598b08d02edbe79a0815b3b4897341750",
    ),
    "aarch64": (
        "f0837e7448a0c1e4e650a93bb3e85802546e60654ef287576f46c71c126a9158",
        "00cbdfcf917cc6c0ff6d3347d59e0ca1f7f45a6df1a428a0d6d8a78664d87444",
        "a9a75213763783b7669719e505474c748c5ad7dc66591a195619deb50f85c2f4",
    ),
}


def _make_appdir(bundle: Path, appdir: Path) -> None:
    """Create the layout shared by the Linux native packages and AppImage."""
    destination = appdir / "usr" / "lib" / "disk-analyzer-free"
    shutil.copytree(bundle, destination, symlinks=True)
    for suffix, directory in (("desktop", "applications"), ("svg", "icons/hicolor/scalable/apps")):
        name = f"{_APP_ID}.{suffix}"
        installed = appdir / "usr" / "share" / directory / name
        installed.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(_METADATA / name, installed)
        (appdir / name).symlink_to(installed.relative_to(appdir))
    metainfo = appdir / "usr" / "share" / "metainfo"
    metainfo.mkdir(parents=True)
    name = f"{_APP_ID}.metainfo.xml"
    shutil.copyfile(_METADATA / name, metainfo / name)
    shutil.copyfile(_METADATA / "AppRun", appdir / "AppRun")
    (appdir / "AppRun").chmod(0o755)
    (appdir / ".DirIcon").symlink_to(f"{_APP_ID}.svg")


def _root_owned(entry: tarfile.TarInfo) -> tarfile.TarInfo:
    """Drop the build account, which could match an unrelated user after extraction."""
    entry.uid = entry.gid = 0
    entry.uname = entry.gname = "root"
    return entry


def package_linux(bundle: Path, output: Path, *, version: str, arch: str) -> None:
    """Produce the four Linux release files using verified native packaging tools."""
    cache = _REPO / "build" / "release-tools" / arch
    tool_hash, runtime_hash, nfpm_hash = _ASSET_HASHES[arch]
    appimagetool = fetch(
        cache,
        "https://github.com/AppImage/appimagetool/releases/download/"
        f"{_APPIMAGETOOL_VERSION}/appimagetool-{arch}.AppImage",
        tool_hash,
    )
    runtime = fetch(
        cache,
        "https://github.com/AppImage/type2-runtime/releases/download/"
        f"{_RUNTIME_VERSION}/runtime-{arch}",
        runtime_hash,
    )
    nfpm_arch = "arm64" if arch == "aarch64" else "x86_64"
    nfpm_archive = fetch(
        cache,
        "https://github.com/goreleaser/nfpm/releases/download/"
        f"v{_NFPM_VERSION}/nfpm_{_NFPM_VERSION}_Linux_{nfpm_arch}.tar.gz",
        nfpm_hash,
    )
    appimagetool.chmod(0o755)
    prefix = f"DiskAnalyzerFree-{version}-linux-{arch}"
    with tempfile.TemporaryDirectory(prefix="dafree-linux-", dir=output.parent) as working:
        staging = Path(working)
        appdir = staging / "DiskAnalyzerFree.AppDir"
        _make_appdir(bundle, appdir)
        with tarfile.open(nfpm_archive) as archive:
            archive.extract("nfpm", staging, filter="data")
        nfpm = staging / "nfpm"
        nfpm.chmod(0o755)
        environment = os.environ | {
            "PACKAGE_VERSION": version,
            "PACKAGE_GLIBC": ".".join(map(str, GLIBC_LIMITS[arch])),
            "PACKAGE_ARCH": "arm64" if arch == "aarch64" else "amd64",
        }
        for kind in ("deb", "rpm"):
            subprocess.run(  # noqa: S603 -- tool checked against its upstream digest.
                [
                    nfpm,
                    "package",
                    "--config",
                    _METADATA / "nfpm.yaml",
                    "--packager",
                    kind,
                    "--target",
                    output / f"{prefix}.{kind}",
                ],
                cwd=appdir,
                env=environment,
                check=True,
            )
        metainfo = appdir / "usr" / "share" / "metainfo"
        (metainfo / f"{_APP_ID}.metainfo.xml").rename(metainfo / f"{_APP_ID}.appdata.xml")
        shutil.copyfile(
            _METADATA / "AppImage-runtime-NOTICE.txt",
            appdir / "usr" / "lib" / "disk-analyzer-free" / "licenses" / "AppImage-runtime.txt",
        )
        subprocess.run(  # noqa: S603 -- tool and runtime checked against upstream digests.
            [
                appimagetool,
                "--runtime-file",
                runtime,
                appdir,
                output / f"{prefix}.AppImage",
            ],
            env=os.environ | {"APPIMAGE_EXTRACT_AND_RUN": "1", "ARCH": arch},
            check=True,
        )
        with tarfile.open(output / f"{prefix}.tar.gz", "x:gz") as archive:
            archive.add(bundle, arcname="DiskAnalyzerFree", filter=_root_owned)
