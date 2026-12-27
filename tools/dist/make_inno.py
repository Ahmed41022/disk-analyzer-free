"""Build a native Windows setup program from the complete frozen payload using Inno Setup."""

import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.dist.windows_bundle import (
    installer_output, installer_versions, tool_environment, windows_payload,
)

_AUTHORING = Path(__file__).resolve().parents[2] / "packaging" / "windows" / "inno" / "setup.iss"


def make_inno(
    bundle: Path, output: Path, *, version: str, arch: str, iscc: str | Path = "iscc"
) -> Path:
    """Build the per-user setup program with optional PATH integration."""
    payload = windows_payload(bundle, arch)
    display_version, _, file_version = installer_versions(version)
    destination = installer_output(output, ".exe", payload)
    architecture = "x64compatible" if arch == "x64" else "arm64"
    with TemporaryDirectory(prefix=".dafree-inno-", dir=destination.parent) as temporary:
        subprocess.run(  # noqa: S603 -- Selected compiler and validated build paths.
            [
                os.fspath(iscc),
                f"/DVersion={display_version}",
                f"/DFileVersion={file_version}",
                f"/DBundle={payload}",
                f"/DArchitecture={architecture}",
                f"/O{temporary}",
                f"/F{destination.stem}",
                str(_AUTHORING),
            ],
            check=True, env=tool_environment(),
        )
        os.link(Path(temporary) / destination.name, destination)
    return destination
