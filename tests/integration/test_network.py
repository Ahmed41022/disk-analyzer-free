"""Exercise a real CIFS mount created by the hosted Linux fixture."""

import json
import os
import sys
from pathlib import Path

import pytest
from click.testing import CliRunner

from dafree import api
from dafree.cli.main import cli

EXPECTED_BYTES = {"serverino": 8, "noserverino": 11}
EXPECTED_FILES = 3
NETWORK_THREADS = 16
DIRECTORY_NAME = "répertoire"


@pytest.mark.needs_smb
@pytest.mark.skipif(
    sys.platform != "linux" or not os.environ.get("DAFREE_TEST_SMB_MOUNT"),
    reason="requires the explicitly provisioned Linux SMB fixture",
)
def test_scan_samba_share(tmp_path: Path) -> None:
    """An SMB3 share applies its configured inode and network scan policies."""
    mount = Path(os.environ["DAFREE_TEST_SMB_MOUNT"])
    inode_mode = os.environ["DAFREE_TEST_SMB_INODE_MODE"]
    volumes = api.platform.volumes()
    volume = next(v for v in volumes if v.mount == str(mount))
    assert volume.is_network
    assert not volume.supports_mft
    assert volume.fs_type in {"cifs", "smb3"}
    with pytest.raises(api.ScanError) as error:
        api.start_scan(api.ScanRequest([mount], mode=api.ScanMode.MFT))
    assert error.value.code is api.ScanErrorCode.MFT_UNAVAILABLE

    handle = api.start_scan(api.ScanRequest([mount]))
    try:
        assert handle.wait(30_000), "SMB scan did not finish"
        notices = {notice.kind for notice in handle.drain_notices()}
        result = handle.take_result()
    finally:
        handle.cancel()
        while not handle.wait(250):
            pass

    assert api.NoticeKind.NETWORK_VOLUME in notices
    assert (api.NoticeKind.HARDLINK_DEDUP_DISABLED in notices) == (inode_mode == "noserverino")
    assert result.summary.issues.total == 0
    assert result.summary.bytes == EXPECTED_BYTES[inode_mode]
    assert result.summary.files == EXPECTED_FILES
    meta = result.tree.meta()
    assert meta.mode == api.ScanModeUsed.WALK
    assert meta.options.threads == NETWORK_THREADS
    for node in range(len(result.tree)):
        assert result.tree.node(node).flags & api.NodeFlags.ALLOC_UNRELIABLE
    timings = result.summary.slowest_dirs
    expected_paths = {str(mount), str(mount / DIRECTORY_NAME)}
    assert {timing.path for timing in timings} == expected_paths
    assert all(timing.elapsed_us >= 0 for timing in timings)
    assert list(timings) == sorted(timings, key=lambda timing: (-timing.elapsed_us, timing.path))

    stats_file = tmp_path / "stats.json"
    invocation = CliRunner().invoke(cli, ["scan", str(mount), "--stats-json", str(stats_file)])
    assert invocation.exit_code == 0, invocation.output
    assert ("HardlinkDedupDisabled:" in invocation.stderr) == (inode_mode == "noserverino")
    stats = json.loads(stats_file.read_text(encoding="utf-8"))
    assert stats["mode"] == "walk"
    assert {timing["path"] for timing in stats["slowest_dirs"]} == expected_paths

    mixed = api.scan(api.ScanRequest([mount.parent], cross_filesystems=True))
    local_file = mixed.tree.find_path(mount.parent / "local")
    remote_file = mixed.tree.find_path(mount / DIRECTORY_NAME / "file")
    assert local_file is not None and remote_file is not None
    assert not mixed.tree.node(local_file).flags & api.NodeFlags.ALLOC_UNRELIABLE
    assert mixed.tree.node(remote_file).flags & api.NodeFlags.ALLOC_UNRELIABLE
    assert {timing.path for timing in mixed.summary.slowest_dirs} == expected_paths
