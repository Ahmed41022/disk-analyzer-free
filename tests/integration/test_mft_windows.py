"""Verify raw MFT results and Windows restricted-token fallback."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from dafree import api
from dafree.cli.exit_codes import Exit
from tests.native.windows_volume import temporary_ntfs_directory

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows NTFS volume access")
if sys.platform == "win32":
    import _winapi

_RESTRICTED = Path(__file__).parents[2] / "tools" / "run_restricted.py"


def _require_elevated() -> None:
    if os.environ.get("CI") == "true":
        assert api.platform.is_elevated(), "Windows CI runner must use an elevated token"
    elif not api.platform.is_elevated():
        pytest.skip("An elevated token is required for raw-volume acceptance")


def _restricted_scan(path: Path, mode: str, *more: Path) -> subprocess.CompletedProcess[str]:
    executable = shutil.which("dafree")
    assert executable is not None, "Install the dafree CLI before running Windows integration tests"
    return subprocess.run(  # noqa: S603 -- Installed CLI and test-owned target.
        [
            sys.executable,
            str(_RESTRICTED),
            "--",
            executable,
            "--format",
            "json",
            "--progress",
            "never",
            "scan",
            "--mode",
            mode,
            str(path),
            *map(str, more),
        ],
        capture_output=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )


def _tree_rows(tree: api.Tree, root: Path) -> dict[str, api.NodeInfo]:
    return {
        Path(tree.path(node_id)).relative_to(root).as_posix(): tree.node(node_id)
        for node_id in range(1, len(tree))
    }


def test_mft_scan_matches_walk_on_fixture() -> None:
    _require_elevated()
    with temporary_ntfs_directory("dafree-mft-") as directory:
        root = Path(directory)
        (root / "nested").mkdir()
        (root / "resident.txt").write_bytes(b"resident")
        large = root / "large.bin"
        large.write_bytes(b"\x7f" * 65536)
        os.link(large, root / "nested" / "large-link.bin")

        walk = api.scan(api.ScanRequest([root], mode=api.ScanMode.WALK))
        mft = api.scan(api.ScanRequest([root], mode=api.ScanMode.MFT))
        assert mft.tree.meta().mode is api.ScanModeUsed.MFT
        walk_rows = _tree_rows(walk.tree, root)
        mft_rows = _tree_rows(mft.tree, root)
        assert walk_rows.keys() == mft_rows.keys()
        for name, expected in walk_rows.items():
            actual = mft_rows[name]
            assert (actual.size, actual.files, actual.dirs) == (
                expected.size,
                expected.files,
                expected.dirs,
            )
        duplicates = api.NodeFlags.HARDLINK_DUP
        assert {name for name, node in walk_rows.items() if node.flags & duplicates} == {
            "nested/large-link.bin"
        }
        assert {name for name, node in mft_rows.items() if node.flags & duplicates} == {
            "nested/large-link.bin"
        }
        assert mft_rows["resident.txt"].alloc == 0
        assert walk_rows["resident.txt"].alloc <= walk.tree.meta().volumes[0].cluster_size


def _kinds(node: api.NodeInfo) -> api.NodeFlags:
    return node.flags & (
        api.NodeFlags.DIR
        | api.NodeFlags.SYMLINK
        | api.NodeFlags.REPARSE
        | api.NodeFlags.HARDLINK_DUP
    )


def test_auto_mode_reads_several_targets_like_the_normal_scan() -> None:
    """Two folders of a volume, with links inside and between them, match an ordinary scan."""
    _require_elevated()
    with (
        temporary_ntfs_directory("dafree-first-", shallow=True) as first,
        temporary_ntfs_directory("dafree-second-", shallow=True) as second,
    ):
        roots = [Path(first), Path(second)]
        (roots[0] / "folder").mkdir()
        file = roots[0] / "folder" / "file.bin"
        file.write_bytes(b"x" * 50_000)
        os.link(file, roots[1] / "same-file.bin")
        (roots[1] / "file-link").symlink_to(file)
        (roots[1] / "folder-link").symlink_to(roots[0] / "folder", target_is_directory=True)
        junction = roots[1] / "junction"
        _winapi.CreateJunction(str(roots[0] / "folder"), str(junction))

        walk = api.scan(api.ScanRequest(roots, mode=api.ScanMode.WALK))
        handle = api.start_scan(api.ScanRequest(roots))
        assert handle.wait(120_000)
        fast = handle.take_result()
        assert handle.drain_notices() == []
        assert fast.tree.meta().mode is api.ScanModeUsed.MFT
        rows = [
            {
                result.tree.path(node): (
                    result.tree.node(node).size,
                    result.tree.node(node).files,
                    result.tree.node(node).dirs,
                    _kinds(result.tree.node(node)),
                )
                for node in range(1, len(result.tree))
            }
            for result in (walk, fast)
        ]
        # Either name may be the counted one, because the modes visit them in another order.
        duplicates = [
            {path for path, row in side.items() if row[3] & api.NodeFlags.HARDLINK_DUP}
            for side in rows
        ]
        assert [len(paths) for paths in duplicates] == [1, 1]
        assert rows[0].keys() == rows[1].keys()
        for name in ("file-link", "folder-link", "junction"):
            assert rows[0][str(roots[1] / name)] == rows[1][str(roots[1] / name)]
        summaries = [(r.summary.files, r.summary.dirs, r.summary.bytes) for r in (walk, fast)]
        assert summaries[0] == summaries[1]
        assert summaries[0][2] == 50_000  # noqa: PLR2004 -- the linked file counts once.


def test_mft_unavailable_when_not_elevated() -> None:
    _require_elevated()
    # Auto attempts MFT only for volume roots and their immediate children.
    with temporary_ntfs_directory("dafree-restricted-", shallow=True) as directory:
        result = _restricted_scan(Path(directory), "auto")
    assert result.returncode == Exit.OK, result.stderr
    assert "FastModeUnavailable" in result.stderr and "not elevated" in result.stderr
    assert json.loads(result.stdout)["meta"]["mode"] == "walk"


def test_several_targets_explain_the_fallback_once() -> None:
    """Two folders on one volume fail for the same reason, which is reported a single time."""
    with (
        temporary_ntfs_directory("dafree-restricted-a-", shallow=True) as first,
        temporary_ntfs_directory("dafree-restricted-b-", shallow=True) as second,
    ):
        result = _restricted_scan(Path(first), "auto", Path(second))
    assert result.returncode == Exit.OK, result.stderr
    assert result.stderr.count("FastModeUnavailable") == 1
    assert "not elevated" in result.stderr


def test_mft_mode_strict_errors_when_unavailable() -> None:
    with temporary_ntfs_directory("dafree-restricted-") as directory:
        result = _restricted_scan(Path(directory), "mft")
    assert result.returncode == Exit.RUNTIME, result.stderr
    assert "not elevated" in result.stderr
    assert not result.stdout
