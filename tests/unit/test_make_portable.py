"""Cover the Windows portable ZIP layout and packaging input boundaries."""

from pathlib import Path
from zipfile import ZipFile

import pytest

from tools.dist.make_portable import make_portable


@pytest.fixture
def frozen_bundle(tmp_path: Path) -> Path:
    """Build a small onedir layout for archive tests."""
    bundle = tmp_path / "build"
    bundle.mkdir()
    (bundle / "DiskAnalyzerFree.exe").write_bytes(b"gui launcher")
    (bundle / "dafree.exe").write_bytes(b"console launcher")
    (bundle / "_internal").mkdir()
    (bundle / "_internal" / "Qt6Core.dll").write_bytes(b"separate library")
    (bundle / "licenses").mkdir()
    (bundle / "licenses" / "LGPL-3.0.txt").write_bytes(b"license text")
    return bundle


def test_portable_archive_keeps_bundle_layout(frozen_bundle: Path, tmp_path: Path) -> None:
    output = make_portable(frozen_bundle, tmp_path / "portable.zip")
    with ZipFile(output) as archive:
        assert archive.namelist() == [
            "DiskAnalyzerFree.exe",
            "_internal/",
            "_internal/Qt6Core.dll",
            "dafree.exe",
            "licenses/",
            "licenses/LGPL-3.0.txt",
            "portable.txt",
        ]
        assert archive.read("_internal/Qt6Core.dll") == b"separate library"
        assert archive.read("dafree.exe") == b"console launcher"
        assert b"DiskAnalyzerFree.exe" in archive.read("portable.txt")
    assert not (frozen_bundle / "portable.txt").exists()


def test_portable_archive_preserves_existing_output(frozen_bundle: Path, tmp_path: Path) -> None:
    output = tmp_path / "portable.zip"
    output.write_bytes(b"existing")
    with pytest.raises(FileExistsError):
        make_portable(frozen_bundle, output)
    assert output.read_bytes() == b"existing"


def test_portable_archive_rejects_output_inside_bundle(frozen_bundle: Path) -> None:
    output = frozen_bundle / "portable.zip"
    with pytest.raises(ValueError, match="outside"):
        make_portable(frozen_bundle, output)
    assert not output.exists()


@pytest.mark.parametrize("name", ["data", "portable.txt"])
def test_portable_archive_rejects_used_bundle(
    frozen_bundle: Path, tmp_path: Path, name: str
) -> None:
    (frozen_bundle / name).touch()
    with pytest.raises(ValueError, match="fresh"):
        make_portable(frozen_bundle, tmp_path / "portable.zip")


def test_portable_archive_rejects_link(frozen_bundle: Path, tmp_path: Path) -> None:
    target = tmp_path / "outside"
    target.mkdir()
    try:
        (frozen_bundle / "link").symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip("Creating test symlinks requires permission")
    output = tmp_path / "portable.zip"
    with pytest.raises(ValueError, match="contains a link"):
        make_portable(frozen_bundle, output)
    assert not output.exists()


def test_portable_archive_cleans_up_after_write_failure(
    frozen_bundle: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail_write(*_args: object) -> None:
        raise OSError("simulated write failure")

    monkeypatch.setattr(ZipFile, "write", fail_write)
    output = tmp_path / "portable.zip"
    with pytest.raises(OSError, match="simulated write failure"):
        make_portable(frozen_bundle, output)
    assert not output.exists()
