"""Verify inline report SVGs render without network access or a web engine."""

from __future__ import annotations

import os
from html.parser import HTMLParser
from importlib.util import find_spec
from pathlib import Path

import pytest

if find_spec("PySide6") is None:
    if os.environ.get("DAFREE_REQUIRE_GUI") == "1":
        pytest.fail("PySide6 is required when DAFREE_REQUIRE_GUI=1", pytrace=False)
    pytest.skip("PySide6 is not installed", allow_module_level=True)

from PySide6.QtCore import QByteArray
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication

from dafree import api
from dafree.api.testing import MockEntry, MockSpec, make_mock_backend
from dafree.report.html import HtmlOptions, write_html

pytestmark = pytest.mark.gui


class _SvgCollector:
    """Extract complete inline SVG fragments from generated HTML."""

    def __init__(self, html: str) -> None:
        class Parser(HTMLParser):
            def __init__(self) -> None:
                super().__init__(convert_charrefs=False)
                self.parts: list[str] = []
                self.fragments: list[str] = []
                self.depth = 0

            def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
                if tag == "svg":
                    self.depth += 1
                if self.depth:
                    self.parts.append(self.get_starttag_text())

            def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
                if self.depth:
                    self.parts.append(self.get_starttag_text())

            def handle_endtag(self, tag: str) -> None:
                if self.depth:
                    self.parts.append(f"</{tag}>")
                    if tag == "svg":
                        self.depth -= 1
                        if self.depth == 0:
                            self.fragments.append("".join(self.parts))
                            self.parts.clear()

            def handle_data(self, data: str) -> None:
                if self.depth:
                    self.parts.append(data)

            def handle_entityref(self, name: str) -> None:
                if self.depth:
                    self.parts.append(f"&{name};")

            def handle_charref(self, name: str) -> None:
                if self.depth:
                    self.parts.append(f"&#{name};")

        parser = Parser()
        parser.feed(html)
        self.fragments = parser.fragments


def test_svg_fragments_render_offline(tmp_path: Path, qapp: QApplication) -> None:
    root = tmp_path / "scan"
    root.mkdir()
    entries = [
        MockEntry(root, api.EntryKind.DIR),
        MockEntry(root / "alpha.txt", size=100),
        MockEntry(root / "βeta.bin", size=50),
    ]
    tree = api.scan(
        api.ScanRequest([root], threads=1), backend=make_mock_backend(MockSpec(entries))
    ).tree
    output = tmp_path / "report.html"
    write_html(output, tree, tree.roots()[0], HtmlOptions())
    document = output.read_text(encoding="utf-8")
    collector = _SvgCollector(document)
    assert collector.fragments
    for fragment in collector.fragments:
        assert 'xmlns="http://www.w3.org/2000/svg"' in fragment
        renderer = QSvgRenderer(QByteArray(fragment.encode("utf-8")))
        assert renderer.isValid(), fragment[:300]
    assert "http://" not in document.replace("http://www.w3.org/2000/svg", "")
