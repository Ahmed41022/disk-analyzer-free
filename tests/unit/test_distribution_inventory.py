"""Exercise the release inventory against small synthetic archives."""

import io
import struct
import tarfile
import zipfile
from pathlib import Path

import pytest

from tools.dist.check_wheels import (
    LOCALES,
    SOURCE_FILES,
    check_distributions,
    check_sdist,
    check_wheel,
    platform_target,
)

PLATFORMS = (
    "manylinux_2_27_x86_64.manylinux_2_28_x86_64",
    "manylinux_2_28_aarch64",
    "macosx_13_0_x86_64",
    "macosx_13_0_arm64",
    "win_amd64",
    "win_arm64",
)


def make_wheel(directory: Path, platforms: str, *, missing_locale: str | None = None) -> Path:
    """Write a minimal wheel with valid gettext data and a native header."""
    path = directory / f"disk_analyzer_free-0.1.0-cp312-abi3-{platforms}.whl"
    if platforms.startswith("win_"):
        extension, header = "dafree/_core.pyd", b"MZ"
    elif platforms.startswith("manylinux"):
        extension, header = "dafree/_core.abi3.so", b"\x7fELF"
    else:
        extension, header = "dafree/_core.abi3.so", b"\xcf\xfa\xed\xfe"
    tags = "".join(f"Tag: cp312-abi3-{tag}\n" for tag in platforms.split("."))
    catalogue = struct.pack("<7I", 0x950412DE, 0, 0, 28, 28, 0, 28)
    with zipfile.ZipFile(path, "w") as wheel:
        wheel.writestr("disk_analyzer_free-0.1.0.dist-info/WHEEL", tags)
        wheel.writestr(extension, header)
        for locale in LOCALES:
            if locale != missing_locale:
                wheel.writestr(f"dafree/i18n/locales/{locale}/LC_MESSAGES/dafree.mo", catalogue)
    return path


def make_sdist(directory: Path, *, extra: str | None = None) -> Path:
    """Write a minimal source archive containing the required build inputs."""
    root = "disk_analyzer_free-0.1.0"
    path = directory / f"{root}.tar.gz"
    with tarfile.open(path, "w:gz") as archive:
        for name in sorted(SOURCE_FILES | ({extra} if extra else set())):
            member = tarfile.TarInfo(f"{root}/{name}")
            member.size = 1
            archive.addfile(member, io.BytesIO(b"x"))
    return path


def test_distribution_inventory_accepts_complete_nested_artifacts(tmp_path: Path) -> None:
    """All six platforms and the matching sdist are required across artifact folders."""
    for index, platform in enumerate(PLATFORMS):
        directory = tmp_path / f"wheel-{index}"
        directory.mkdir()
        make_wheel(directory, platform)
    make_sdist(tmp_path)
    assert len(check_distributions(tmp_path, "0.1.0")) == len(PLATFORMS)
    with pytest.raises(ValueError, match="differs"):
        check_distributions(tmp_path, "0.2.0")
    (tmp_path / "unexpected.txt").write_text("extra", encoding="utf-8")
    with pytest.raises(ValueError, match="Expected"):
        check_distributions(tmp_path, "0.1.0")


def test_wheel_requires_every_compiled_catalogue(tmp_path: Path) -> None:
    """An incomplete wheel must fail even when its tags are correct."""
    wheel = make_wheel(tmp_path, "win_arm64", missing_locale="de")
    with pytest.raises(ValueError, match="invalid catalogue"):
        check_wheel(wheel)


@pytest.mark.parametrize(
    "tag",
    ["manylinux_2_29_x86_64", "macosx_13_1_arm64", "win32", "musllinux_1_2_x86_64"],
)
def test_platform_target_rejects_unsupported_tags(tag: str) -> None:
    """Reject newer deployment floors and unsupported operating systems."""
    with pytest.raises(ValueError, match="Unexpected platform"):
        platform_target(tag)


def test_sdist_rejects_generated_files(tmp_path: Path) -> None:
    """A source archive must not include compiled Python cache files."""
    archive = make_sdist(tmp_path, extra="src/dafree/__pycache__/module.pyc")
    with pytest.raises(ValueError, match="generated file"):
        check_sdist(archive)
