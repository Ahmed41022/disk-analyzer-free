"""Verify the exact release target inventory and checksum format."""

import hashlib
from pathlib import Path

import pytest

from tools.dist.package import TARGETS, artifact_names
from tools.dist.verify_release import verify_installers, write_checksums


@pytest.fixture
def installers(tmp_path: Path) -> Path:
    for target in TARGETS:
        directory = tmp_path / f"installer-{target}"
        directory.mkdir()
        for name in artifact_names(target, "0.1.0"):
            (directory / name).write_bytes(name.encode("ascii"))
    return tmp_path


def test_installer_inventory_has_all_eighteen_packages(installers: Path) -> None:
    expected_count = 18
    assert len(verify_installers(installers, "0.1.0")) == expected_count


def test_installer_inventory_rejects_missing_arm_package(installers: Path) -> None:
    (installers / "installer-windows-arm64" / "DiskAnalyzerFree-0.1.0-arm64.msi").unlink()
    with pytest.raises(ValueError, match="windows-arm64"):
        verify_installers(installers, "0.1.0")


def test_installer_inventory_rejects_files_in_wrong_target(installers: Path) -> None:
    directory = installers / "installer-linux-aarch64"
    (directory / "DiskAnalyzerFree-0.1.0-linux-x86_64.AppImage").touch()
    with pytest.raises(ValueError, match="linux-aarch64"):
        verify_installers(installers, "0.1.0")


def test_checksums_use_release_basenames_in_sorted_order(installers: Path) -> None:
    packages = verify_installers(installers, "0.1.0")
    manifest = installers / "SHA256SUMS.txt"
    write_checksums(packages, manifest)
    assert manifest.read_text().splitlines() == [
        f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {path.name}"
        for path in sorted(packages, key=lambda path: path.name)
    ]


def test_checksums_reject_duplicate_names(installers: Path) -> None:
    packages = verify_installers(installers, "0.1.0")
    with pytest.raises(ValueError, match="must be unique"):
        write_checksums([packages[0], *packages], installers / "SHA256SUMS.txt")
