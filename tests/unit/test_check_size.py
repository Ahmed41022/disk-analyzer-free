"""Check installed sizes at the exact decimal byte limit."""

import os
from pathlib import Path

import pytest

from tools.dist.check_size import MAX_BUNDLE_BYTES, check_size


def test_bundle_size_rejects_one_excess_installed_byte(tmp_path: Path) -> None:
    payload = tmp_path / "runtime.dll"
    with payload.open("wb") as stream:
        stream.truncate(MAX_BUNDLE_BYTES)
    assert check_size(tmp_path) == MAX_BUNDLE_BYTES
    (tmp_path / "launcher.exe").write_bytes(b"x")
    with pytest.raises(ValueError, match="90,000,001 bytes, exceeding 90,000,000"):
        check_size(tmp_path)


def test_bundle_size_counts_hard_links_once(tmp_path: Path) -> None:
    library = tmp_path / "runtime.dll"
    library.write_bytes(b"shared")
    os.link(library, tmp_path / "other.dll")
    assert check_size(tmp_path) == library.stat().st_size
