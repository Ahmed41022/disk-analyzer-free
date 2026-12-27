"""Exercise the Linux bundle's glibc limit."""

from pathlib import Path
from typing import Any

import pytest

from tools.dist import check_glibc


@pytest.mark.parametrize(
    ("arch", "version"), [("x86_64", "2.17"), ("x86_64", "2.35"), ("aarch64", "2.39")]
)
def test_check_glibc_accepts_supported_versions(
    arch: str, version: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(check_glibc.shutil, "which", lambda _: str(tmp_path / "readelf"))
    binary = tmp_path / "dafree"
    binary.write_bytes(b"\x7fELF")

    def readelf(*_args: Any, **kwargs: Any) -> str:
        assert kwargs["env"]["LC_ALL"] == "C"
        return f"Version needs section:\nName: GLIBC_{version} Flags: none"

    monkeypatch.setattr(check_glibc.subprocess, "check_output", readelf)
    check_glibc.check_glibc(tmp_path, arch)


@pytest.mark.parametrize(
    ("arch", "metadata", "error"),
    [
        ("x86_64", "Version needs section:\nName: GLIBC_2.36 Flags: none", "requires GLIBC_2.36"),
        ("aarch64", "Version needs section:\nName: GLIBC_2.40 Flags: none", "requires GLIBC_2.40"),
        ("x86_64", "Unexpected readelf output", "No GNU libc version"),
    ],
)
def test_check_glibc_rejects_newer_or_unreadable_requirements(
    arch: str, metadata: str, error: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(check_glibc.shutil, "which", lambda _: str(tmp_path / "readelf"))
    (tmp_path / "dafree").write_bytes(b"\x7fELF")
    monkeypatch.setattr(check_glibc.subprocess, "check_output", lambda *a, **kw: metadata)
    with pytest.raises(ValueError, match=error):
        check_glibc.check_glibc(tmp_path, arch)
