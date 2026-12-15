"""Export reports through the user-facing CLI."""

from __future__ import annotations

import csv
import io
import json
import os
import sys
from importlib.util import find_spec
from pathlib import Path

import pytest
from click.testing import CliRunner
from pypdf import PdfReader

from dafree import api
from dafree.cli.exit_codes import Exit
from dafree.cli.main import cli

_GUI_MISSING = find_spec("PySide6") is None
_SOURCE_FILE_COUNT = 2
if _GUI_MISSING and os.environ.get("DAFREE_REQUIRE_GUI") == "1":
    pytest.fail("PySide6 is required when DAFREE_REQUIRE_GUI=1", pytrace=False)


def _source(tmp_path: Path) -> Path:
    root = tmp_path / "source"
    (root / "subfolder").mkdir(parents=True)
    (root / "subfolder" / "nested.txt").write_text("nested payload", encoding="utf-8")
    (root / "top.bin").write_bytes(b"top-level payload")
    return root


@pytest.mark.parametrize(
    "format_",
    [
        "csv",
        "json",
        "html",
        pytest.param(
            "pdf",
            marks=[
                pytest.mark.skipif(_GUI_MISSING, reason="PySide6 is not installed"),
                pytest.mark.gui,
            ],
        ),
    ],
)
def test_export_each_format_creates_valid_file(
    tmp_path: Path, format_: str, request: pytest.FixtureRequest
) -> None:
    if format_ == "pdf":
        request.getfixturevalue("qapp")
    root = _source(tmp_path)
    output = tmp_path / f"report.{format_}"
    result = CliRunner().invoke(
        cli,
        ["export", str(root), "--to", format_, "-o", str(output)],
    )

    assert result.exit_code == Exit.OK, result.output
    assert output.is_file() and output.stat().st_size > 0
    if format_ == "csv":
        rows = list(csv.DictReader(io.StringIO(output.read_text(encoding="utf-8-sig"))))
        assert any(row["name"] == "top.bin" for row in rows)
    elif format_ == "json":
        report = json.loads(output.read_text(encoding="utf-8"))
        assert report["version"] == 1
        assert "top.bin" in output.read_text(encoding="utf-8")
    elif format_ == "html":
        report = output.read_text(encoding="utf-8")
        assert "<html" in report.lower() and "top.bin" in report
        assert "<svg" in report
    else:
        text = "\n".join(page.extract_text() or "" for page in PdfReader(output).pages)
        assert "top.bin" in text


def test_export_snapshot_uses_recorded_tree(tmp_path: Path) -> None:
    root = _source(tmp_path)
    snapshot = tmp_path / "saved.dafsnap"
    api.save_snapshot(api.scan(api.ScanRequest([root])).tree, snapshot)
    (root / "top.bin").unlink()
    output = tmp_path / "snapshot.json"

    result = CliRunner().invoke(
        cli,
        ["export", "--snapshot", str(snapshot), "--to", "json", "-o", str(output)],
    )

    assert result.exit_code == Exit.OK, result.output
    report = json.loads(output.read_text(encoding="utf-8"))
    assert "top.bin" in output.read_text(encoding="utf-8")
    assert report["roots"]


def test_export_no_files_keeps_aggregates_and_directories(tmp_path: Path) -> None:
    root = _source(tmp_path)
    output = tmp_path / "folders.json"
    result = CliRunner().invoke(
        cli,
        ["export", str(root), "--to", "json", "--no-files", "-o", str(output)],
    )

    assert result.exit_code == Exit.OK, result.output
    root_report = json.loads(output.read_text(encoding="utf-8"))["roots"][0]
    assert root_report["files"] == _SOURCE_FILE_COUNT
    assert root_report["children"]
    assert all(child["type"] == "directory" for child in root_report["children"])
    assert "top.bin" not in output.read_text(encoding="utf-8")


def test_export_depth_limits_tabular_children(tmp_path: Path) -> None:
    root = _source(tmp_path)
    output = tmp_path / "shallow.json"
    result = CliRunner().invoke(
        cli,
        ["export", str(root), "--to", "json", "--depth", "0", "-o", str(output)],
    )

    assert result.exit_code == Exit.OK, result.output
    report = output.read_text(encoding="utf-8")
    assert "top.bin" not in report


def test_export_excel_csv_uses_locale_delimiter_and_bom(tmp_path: Path) -> None:
    root = _source(tmp_path)
    output = tmp_path / "excel.csv"
    result = CliRunner().invoke(
        cli,
        ["--locale", "de", "export", str(root), "--to", "csv", "--excel", "-o", str(output)],
    )

    assert result.exit_code == Exit.OK, result.output
    data = output.read_bytes()
    assert data.startswith(b"\xef\xbb\xbf")
    rows = csv.DictReader(io.StringIO(data.decode("utf-8-sig")), delimiter=";")
    assert any(row["name"] == "top.bin" for row in rows)


@pytest.mark.parametrize(
    "args",
    [
        ["export", "--to", "json", "-o", "out.json"],
        ["export", "source", "--snapshot", "saved.dafsnap", "--to", "json", "-o", "out.json"],
    ],
)
def test_export_requires_exactly_one_source(args: list[str]) -> None:
    result = CliRunner().invoke(cli, args)
    assert result.exit_code == Exit.USAGE
    assert "exactly one source" in result.stderr


@pytest.mark.parametrize(
    "format_,extra,expected",
    [
        ("pdf", ["--depth", "1"], "--depth is not supported"),
        ("json", ["--excel"], "--excel is only valid"),
    ],
)
def test_export_rejects_incompatible_options(
    tmp_path: Path, format_: str, extra: list[str], expected: str
) -> None:
    root = _source(tmp_path)
    result = CliRunner().invoke(
        cli,
        ["export", str(root), "--to", format_, *extra, "-o", str(tmp_path / "out")],
    )
    assert result.exit_code == Exit.USAGE
    assert expected in result.stderr


def test_export_refuses_existing_output(tmp_path: Path) -> None:
    root = _source(tmp_path)
    output = tmp_path / "report.json"
    original = b"keep existing data"
    output.write_bytes(original)
    result = CliRunner().invoke(
        cli,
        ["export", str(root), "--to", "json", "-o", str(output)],
    )
    assert result.exit_code == Exit.RUNTIME
    assert "File exists" in result.stderr or "already exists" in result.stderr
    assert output.read_bytes() == original


def test_export_reports_bad_snapshot(tmp_path: Path) -> None:
    invalid = tmp_path / "broken.dafsnap"
    invalid.write_bytes(b"not a snapshot")
    result = CliRunner().invoke(
        cli,
        ["export", "--snapshot", str(invalid), "--to", "json", "-o", str(tmp_path / "out")],
    )
    assert result.exit_code == Exit.RUNTIME
    assert result.stderr.startswith("Error:")


@pytest.mark.parametrize(("format_", "status"), [("html", Exit.OK), ("pdf", Exit.RUNTIME)])
def test_export_without_gui_reports_supported_formats(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, format_: str, status: Exit
) -> None:
    root = _source(tmp_path)
    output = tmp_path / f"report.{format_}"
    monkeypatch.setitem(sys.modules, "PySide6", None)

    result = CliRunner().invoke(cli, ["export", str(root), "--to", format_, "-o", str(output)])

    assert result.exit_code == status, result.output
    assert output.exists() == (status == Exit.OK)
    if format_ == "pdf":
        assert "PDF export needs the GUI extra" in result.stderr
