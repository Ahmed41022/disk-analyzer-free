"""Build a native Windows MSI from the complete frozen payload using WiX 5."""

import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from tools.dist.windows_bundle import (
    installer_output, installer_versions, tool_environment, windows_payload,
)

_AUTHORING = Path(__file__).resolve().parents[2] / "packaging" / "windows" / "wix" / "Product.wxs"


def make_msi(
    bundle: Path, output: Path, *, version: str, arch: str, wix: str | Path = "wix"
) -> Path:
    """Build an MSI with a per-user default and publish it after WiX succeeds."""
    payload = windows_payload(bundle, arch)
    _, product_version, _ = installer_versions(version)
    destination = installer_output(output, ".msi", payload)
    with TemporaryDirectory(prefix=".dafree-msi-", dir=destination.parent) as temporary:
        staged = Path(temporary) / destination.name
        subprocess.run(  # noqa: S603 -- Selected WiX compiler and validated build paths.
            [
                os.fspath(wix), "build", str(_AUTHORING), "-arch", arch,
                "-d", f"Bundle={payload}", "-d", f"Version={product_version}",
                "-pdbtype", "none", "-o", str(staged),
            ],
            check=True, env=tool_environment(),
        )
        os.link(staged, destination)
    return destination
