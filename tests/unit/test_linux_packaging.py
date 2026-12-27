"""Check Linux launcher and archive behavior without building a bundle."""

import tarfile
from pathlib import Path

import pytest

from tools.dist.linux_entry import restore_library_path
from tools.dist.package_linux import _root_owned


@pytest.mark.parametrize(
    ("original", "expected"),
    [(None, {}), ("/opt/user/lib", {"LD_LIBRARY_PATH": "/opt/user/lib"})],
)
def test_other_programs_do_not_inherit_the_bundle_library_path(
    original: str | None, expected: dict[str, str]
) -> None:
    environment = {"LD_LIBRARY_PATH": "/bundle/_internal"}
    if original is not None:
        environment["LD_LIBRARY_PATH_ORIG"] = original
    restore_library_path(environment)
    assert environment == expected


def test_archive_entries_belong_to_root(tmp_path: Path) -> None:
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "dafree").write_bytes(b"launcher")
    target = tmp_path / "bundle.tar.gz"
    with tarfile.open(target, "x:gz") as archive:
        archive.add(bundle, arcname="DiskAnalyzerFree", filter=_root_owned)
    with tarfile.open(target) as archive:
        entries = archive.getmembers()
    assert [entry.name for entry in entries] == ["DiskAnalyzerFree", "DiskAnalyzerFree/dafree"]
    for entry in entries:
        assert (entry.uid, entry.gid, entry.uname, entry.gname) == (0, 0, "root", "root")
