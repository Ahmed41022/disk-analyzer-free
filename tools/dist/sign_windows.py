"""Apply optional Authenticode signatures using a runner-provided PFX file."""

import os
import subprocess
from collections.abc import Sequence
from pathlib import Path

from tools.dist.windows_bundle import tool_environment


def sign_windows(paths: Sequence[Path], *, signtool: str | Path = "signtool") -> None:
    """Sign and verify build outputs when an authorized workflow supplies a PFX."""
    certificate = os.environ.get("DAFREE_SIGN_PFX_FILE")
    if not certificate:
        raise ValueError("DAFREE_SIGN_PFX_FILE is required when requesting Windows signing")
    cert = Path(certificate).resolve(strict=True)
    password = os.environ.get("DAFREE_SIGN_PFX_PASSWORD")
    credentials = [] if password is None else ["/p", password]
    for path in paths:
        if path.suffix.casefold() not in {".exe", ".msi"} or not path.is_file():
            raise ValueError(f"Expected an existing Windows executable or installer: {path}")
        signed = subprocess.run(  # noqa: S603 -- Selected SignTool and verified build outputs.
            [
                os.fspath(signtool), "sign", "/f", str(cert), *credentials, "/fd", "SHA256",
                "/tr", "http://timestamp.digicert.com", "/td", "SHA256", str(path),
            ],
            capture_output=True,
            check=False,
            env=tool_environment(),
        )
        # Never surface a subprocess exception whose command contains the PFX password.
        if signed.returncode:
            raise RuntimeError(f"SignTool rejected {path.name} (exit {signed.returncode})")
        subprocess.run(  # noqa: S603 -- Verification of the same signed output.
            [os.fspath(signtool), "verify", "/pa", str(path)],
            check=True, env=tool_environment(),
        )
