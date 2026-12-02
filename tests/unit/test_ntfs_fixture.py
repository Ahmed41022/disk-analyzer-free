"""Exercise NTFS fixture placement independently of the host filesystem."""

from pathlib import Path

import pytest

from tests.native import windows_volume


def test_ntfs_fixture_falls_back_from_refs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    refs, ntfs = tmp_path / "runner-temp", tmp_path / "system-temp"
    refs.mkdir()
    ntfs.mkdir()
    by_parent = {refs.resolve(): "ReFS", ntfs.resolve(): "NTFS"}
    monkeypatch.setattr(windows_volume, "_candidate_parents", lambda **_: iter((refs, ntfs)))
    monkeypatch.setattr(
        windows_volume,
        "_volume_details",
        lambda parent: (Path(parent.anchor), 3, by_parent[parent]),
    )

    with windows_volume.temporary_ntfs_directory("fixture-") as directory:
        fixture = Path(directory)
        assert fixture.parent == ntfs.resolve()
        assert fixture.is_dir()
    assert not fixture.exists()
    assert list(refs.iterdir()) == []


def test_ntfs_fixture_reports_unsuitable_volumes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(windows_volume, "_candidate_parents", lambda **_: iter((tmp_path,)))
    monkeypatch.setattr(
        windows_volume, "_volume_details", lambda parent: (Path(parent.anchor), 3, "ReFS")
    )

    with pytest.raises(RuntimeError, match="needs a writable, fixed NTFS volume") as raised:
        windows_volume.temporary_ntfs_directory("fixture-")
    assert str(tmp_path.resolve()) in str(raised.value)
    assert "filesystem is ReFS" in str(raised.value)
    assert list(tmp_path.iterdir()) == []
