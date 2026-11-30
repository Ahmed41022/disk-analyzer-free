"""Search CLI output and exit status."""

import json
import os
from pathlib import Path

from click.testing import CliRunner
from syrupy.assertion import SnapshotAssertion

from dafree import api
from dafree.cli.exit_codes import Exit
from dafree.cli.main import cli


def test_find_size_and_ext(tmp_path: Path, snapshot: SnapshotAssertion) -> None:
    for name, length in [("a.iso", 14), ("b.img", 10), ("c.iso", 2), ("d.txt", 20)]:
        (tmp_path / name).write_bytes(b"x" * length)
    result = CliRunner().invoke(
        cli, ["--format", "json", "find", str(tmp_path), "size>5B ext:iso,img"]
    )
    assert result.exit_code == Exit.OK, result.output
    rows = json.loads(result.stdout)
    assert [Path(row["path"]).name for row in rows] == ["a.iso", "b.img"]
    for row in rows:
        assert row["alloc"] >= 0
        row["alloc"] = "<filesystem allocation>"
        row["path"] = Path(row["path"]).relative_to(tmp_path).as_posix()
    assert rows == snapshot


def test_find_fail_if_found_exit_5(tmp_path: Path) -> None:
    (tmp_path / "image.iso").write_bytes(b"x")
    runner = CliRunner()
    command = ["--format", "json", "find", str(tmp_path)]
    found = runner.invoke(cli, [*command, "ext:iso", "--limit", "0", "--fail-if-found"])
    assert found.exit_code == Exit.FOUND
    assert json.loads(found.stdout) == []
    missing = runner.invoke(cli, [*command, "ext:zip", "--fail-if-found"])
    assert missing.exit_code == Exit.OK
    assert json.loads(missing.stdout) == []


def test_find_print0_and_query_usage(tmp_path: Path) -> None:
    path = tmp_path / "file with spaces.txt"
    path.write_bytes(b"content")
    runner = CliRunner()
    command = ["--locale", "en-US", "find", str(tmp_path)]
    paths = runner.invoke(cli, [*command, "ext:txt", "--print0"])
    assert paths.exit_code == Exit.OK, paths.output
    assert paths.stdout_bytes == os.fsencode(path) + b"\0"
    invalid = runner.invoke(cli, [*command, "size>"])
    assert invalid.exit_code == Exit.USAGE
    assert "Expected a field value." in invalid.stderr


def test_find_saved_snapshot_uses_recorded_metadata(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    file = source / "recorded.iso"
    file.write_bytes(b"recorded")
    tree = api.scan(api.ScanRequest([source])).tree
    saved = tmp_path / "saved.dafsnap"
    api.save_snapshot(tree, saved)
    file.unlink()
    runner = CliRunner()
    result = runner.invoke(cli, ["find", "--snapshot", str(saved), "ext:iso", "--print0"])
    assert result.exit_code == Exit.OK, result.output
    assert result.stdout_bytes == os.fsencode(file) + b"\0"
    invalid = runner.invoke(cli, ["find", str(source), "ext:iso", "--snapshot", str(saved)])
    assert invalid.exit_code == Exit.USAGE
