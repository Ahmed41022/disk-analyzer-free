"""PDF report generation, text extraction, and optional GUI dependency errors."""

from __future__ import annotations

import os
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path

import pytest
from pypdf import PdfReader

from dafree import api
from dafree.api.testing import TreeBuilder
from dafree.report import pdf as pdf_report
from dafree.report.pdf import PdfOptions, write_pdf

pytestmark = pytest.mark.gui
_GUI_MISSING = find_spec("PySide6") is None
_A4_POINTS = (595, 842)
_LETTER_POINTS = (612, 792)
if _GUI_MISSING and os.environ.get("DAFREE_REQUIRE_GUI") == "1":
    pytest.fail("PySide6 is required when DAFREE_REQUIRE_GUI=1", pytrace=False)


@pytest.mark.skipif(_GUI_MISSING, reason="PySide6 is not installed")
def test_pdf_generated_and_text_extractable(tmp_path: Path, qapp: object) -> None:
    root = tmp_path / "scan"
    folder = root / "largest-folder"
    folder.mkdir(parents=True)
    (folder / "large.bin").write_bytes(b"x" * 2048)
    (root / "small.txt").write_text("small", encoding="utf-8")
    tree = api.scan(api.ScanRequest([root], threads=1)).tree
    output = tmp_path / "report.pdf"

    write_pdf(output, tree, tree.roots()[0], PdfOptions())

    assert output.is_file() and output.stat().st_size > 0
    pages = PdfReader(output).pages
    for page in pages:
        assert (round(float(page.mediabox.width)), round(float(page.mediabox.height))) == (
            _A4_POINTS
        )
    text = "\n".join(page.extract_text() or "" for page in pages)
    collapsed = " ".join(text.split())
    assert "largest-folder" in collapsed
    assert "Extensions by size" in collapsed
    assert "Size by age" in collapsed


@pytest.mark.skipif(_GUI_MISSING, reason="PySide6 is not installed")
def test_pdf_arabic_text_extractable(tmp_path: Path, qapp: object) -> None:
    root = tmp_path / "scan"
    folder_name = "مجلد البيانات"
    folder = root / folder_name
    folder.mkdir(parents=True)
    (folder / "ملف.txt").write_text("arabic", encoding="utf-8")
    tree = api.scan(api.ScanRequest([root], threads=1)).tree
    output = tmp_path / "arabic-report.pdf"

    write_pdf(output, tree, tree.roots()[0], PdfOptions(locale="ar"))

    text = "\n".join(
        page.extract_text(extraction_mode="layout") or "" for page in PdfReader(output).pages
    )
    assert folder_name in text


def test_pdf_without_pyside_raises_clear_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    tree = TreeBuilder.flat(tmp_path / "scan", 1)
    monkeypatch.setitem(sys.modules, "PySide6", None)

    with pytest.raises(pdf_report.ReportUnavailable, match=r"PDF export needs the GUI extra"):
        write_pdf(tmp_path / "unavailable.pdf", tree, tree.roots()[0], PdfOptions())


@pytest.mark.skipif(_GUI_MISSING, reason="PySide6 is not installed")
def test_pdf_cli_creates_offscreen_application(tmp_path: Path) -> None:
    root = tmp_path / "scan"
    folder = root / "standalone-folder"
    folder.mkdir(parents=True)
    (folder / "data.txt").write_text("payload", encoding="utf-8")
    output = tmp_path / "standalone.pdf"
    script = """
from pathlib import Path
import sys
from dafree import api
from dafree.report.pdf import PdfOptions, write_pdf
tree = api.scan(api.ScanRequest([Path(sys.argv[1])], threads=1)).tree
write_pdf(Path(sys.argv[2]), tree, tree.roots()[0], PdfOptions())
"""
    env = os.environ.copy()
    env["QT_QPA_PLATFORM"] = "offscreen"

    completed = subprocess.run(  # noqa: S603 -- fixed inline Python script and argument list
        [sys.executable, "-c", script, str(root), str(output)],
        check=False,
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
    )

    assert completed.returncode == 0, completed.stderr
    assert "standalone-folder" in "\n".join(
        page.extract_text() or "" for page in PdfReader(output).pages
    )


@pytest.mark.skipif(_GUI_MISSING, reason="PySide6 is not installed")
def test_pdf_letter_without_charts_keeps_all_ranked_rows(tmp_path: Path, qapp: object) -> None:
    tree = TreeBuilder.flat(tmp_path / "synthetic", 600)
    output = tmp_path / "letter.pdf"

    write_pdf(
        output,
        tree,
        tree.roots()[0],
        PdfOptions(paper="Letter", top_n=599, include_charts=False),
    )

    pages = PdfReader(output).pages
    assert len(pages) > 1
    for page in pages:
        assert (round(float(page.mediabox.width)), round(float(page.mediabox.height))) == (
            _LETTER_POINTS
        )
    text = " ".join("\n".join(page.extract_text() or "" for page in pages).split())
    assert "file0.bin" in text
    assert "file598.bin" in text
    assert "Extensions by size" not in text
    assert "Size by age" not in text


@pytest.mark.skipif(_GUI_MISSING, reason="PySide6 is not installed")
def test_pdf_does_not_replace_existing_file(tmp_path: Path, qapp: object) -> None:
    tree = TreeBuilder.flat(tmp_path / "synthetic", 1)
    output = tmp_path / "existing.pdf"
    original = b"preserve existing report"
    output.write_bytes(original)

    with pytest.raises(FileExistsError):
        write_pdf(output, tree, tree.roots()[0], PdfOptions())
    assert output.read_bytes() == original
