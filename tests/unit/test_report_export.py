"""Exercise format options shared by desktop and command-line exports."""

from pathlib import Path

import pytest

from dafree import api
from dafree.report.export import ExportFormat, ExportOptions, write_export


def test_export_html_omits_individual_files_and_retains_folder_totals(tmp_path: Path) -> None:
    target = tmp_path / "source"
    directory = target / "archive"
    directory.mkdir(parents=True)
    file = directory / "documents.bin"
    file.write_bytes(bytes(8192))
    tree = api.scan(api.ScanRequest([target], threads=1)).tree
    folder_report = tmp_path / "folders.html"
    full_report = tmp_path / "full.html"

    write_export(folder_report, tree, ExportOptions("html", include_files=False, locale="en_US"))
    write_export(full_report, tree, ExportOptions("html", locale="en_US"))

    folder_html = folder_report.read_text(encoding="utf-8")
    assert "archive" in folder_html
    assert "<dd><bdi>8.0 KB</bdi></dd>" in folder_html
    assert "documents.bin" not in folder_html
    assert "Largest files" not in folder_html
    assert "documents.bin" in full_report.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("format_", "depth", "excel", "message"),
    [("pdf", 0, False, "depth limit"), ("json", None, True, "CSV output")],
)
def test_invalid_export_options_leave_destination_absent(
    tmp_path: Path, format_: ExportFormat, depth: int | None, excel: bool, message: str
) -> None:
    tree = api.scan(api.ScanRequest([tmp_path], threads=1)).tree
    output = tmp_path / "report"

    with pytest.raises(ValueError, match=message):
        write_export(output, tree, ExportOptions(format_, depth=depth, excel=excel))

    assert not output.exists()
