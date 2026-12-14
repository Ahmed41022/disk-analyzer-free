"""Acceptance tests for the self-contained HTML report export."""

from __future__ import annotations

import html.parser
import locale
import os
import re
from pathlib import Path

import pytest

from dafree import api
from dafree.api.testing import MockEntry, MockSpec, make_mock_backend
from dafree.i18n import current_locale
from dafree.report.html import HtmlOptions, write_html


class _DocumentParser(html.parser.HTMLParser):
    """Check tag nesting while collecting document semantics and resources."""

    _void = frozenset(
        {
            "area",
            "base",
            "br",
            "col",
            "embed",
            "hr",
            "img",
            "input",
            "link",
            "meta",
            "param",
            "source",
            "track",
            "wbr",
        }
    )

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[str] = []
        self.errors: list[str] = []
        self.tags: list[tuple[str, dict[str, str | None]]] = []
        self.text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        self.tags.append((tag, values))
        if tag not in self._void:
            self.stack.append(tag)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append((tag, dict(attrs)))

    def handle_endtag(self, tag: str) -> None:
        if not self.stack:
            self.errors.append(f"unexpected closing tag {tag}")
        elif self.stack[-1] != tag:
            self.errors.append(f"closing {tag} while {self.stack[-1]} is open")
            if tag in self.stack:
                self.stack = self.stack[: len(self.stack) - 1 - self.stack[::-1].index(tag)]
        else:
            self.stack.pop()

    def handle_data(self, data: str) -> None:
        self.text.append(data)


def _scan(root: Path, entries: list[MockEntry] | None = None) -> api.Tree:
    root.mkdir(parents=True, exist_ok=True)
    return api.scan(
        api.ScanRequest([root], threads=1),
        backend=make_mock_backend(
            MockSpec(entries if entries is not None else [MockEntry(root, api.EntryKind.DIR)])
        ),
    ).tree


def _render(tmp_path: Path, tree: api.Tree, scope: int | None = None, **options: object) -> str:
    destination = tmp_path / f"report-{len(list(tmp_path.glob('report-*.html')))}.html"
    report_scope = tree.roots()[0] if scope is None else scope
    write_html(destination, tree, report_scope, HtmlOptions(**options))
    return destination.read_text(encoding="utf-8")


def test_html_escapes_malicious_names(tmp_path: Path) -> None:
    root = tmp_path / "scan"
    root.mkdir()
    if os.name == "nt":
        malicious = '<script>"quoted".txt'
        entries = [MockEntry(root, api.EntryKind.DIR), MockEntry(root / malicious, size=9)]
        tree = _scan(root, entries)
    else:
        malicious = "<img src=x onerror=alert(1)>.txt"
        (root / malicious).write_bytes(b"payload")
        tree = api.scan(api.ScanRequest([root], threads=1)).tree

    output = _render(tmp_path, tree)
    assert html.escape(malicious, quote=True) in output
    assert malicious not in output
    parsed = _DocumentParser()
    parsed.feed(output)
    assert not parsed.errors and not parsed.stack


def test_html_has_no_external_resources(tmp_path: Path) -> None:
    root = tmp_path / "scan"
    root.mkdir()
    (root / "file.txt").write_text("hello", encoding="utf-8")
    output = _render(tmp_path, api.scan(api.ScanRequest([root], threads=1)).tree)
    parsed = _DocumentParser()
    parsed.feed(output)
    assert not parsed.errors and not parsed.stack
    for _, attrs in parsed.tags:
        for attr in ("src", "href", "poster", "action"):
            value = attrs.get(attr)
            assert value is None or not re.match(r"^[a-z][a-z0-9+.-]*:", value, re.I)
    assert not re.search(r"url\(\s*['\"]?(?:https?:|//)", output, re.I)


def test_html_well_formed_semantic_document_and_utf8(tmp_path: Path) -> None:
    root = tmp_path / "scan"
    root.mkdir()
    (root / "résumé.txt").write_text("ok", encoding="utf-8")
    tree = api.scan(api.ScanRequest([root], threads=1)).tree
    output = _render(tmp_path, tree, title="Résumé report")
    parsed = _DocumentParser()
    parsed.feed(output)
    assert not parsed.errors and not parsed.stack
    assert output.startswith("<!doctype html>") or "<html" in output.lower()
    assert any(
        tag == "meta" and attrs.get("charset", "").lower() == "utf-8" for tag, attrs in parsed.tags
    )
    headings = {tag for tag, _ in parsed.tags if tag in {"h1", "h2", "h3"}}
    assert {"h1", "h2"} <= headings
    assert "Résumé report" in "".join(parsed.text)
    assert "résumé.txt" in output


def test_html_empty_and_scoped_report(tmp_path: Path) -> None:
    root = tmp_path / "scan"
    root.mkdir()
    scoped = root / "included"
    scoped.mkdir()
    (scoped / "inside.txt").write_text("in", encoding="utf-8")
    (root / "outside.txt").write_text("out", encoding="utf-8")
    tree = api.scan(api.ScanRequest([root], threads=1)).tree
    scope = tree.find_path(scoped)
    assert scope is not None
    output = _render(tmp_path, tree, scope=scope)
    assert "inside.txt" in output
    assert "outside.txt" not in output

    empty = _render(tmp_path, _scan(tmp_path / "empty"))
    parsed = _DocumentParser()
    parsed.feed(empty)
    assert not parsed.errors and not parsed.stack
    assert "<html" in empty.lower()


def test_html_options_control_sections_and_arabic_language(tmp_path: Path) -> None:
    root = tmp_path / "scan"
    root.mkdir()
    (root / "بيانات.txt").write_text("arabic", encoding="utf-8")
    tree = api.scan(api.ScanRequest([root], threads=1)).tree
    before = locale.setlocale(locale.LC_ALL), current_locale()
    output = _render(
        tmp_path,
        tree,
        locale="ar",
        include_charts=False,
        include_treemap=False,
    )
    assert (locale.setlocale(locale.LC_ALL), current_locale()) == before
    parsed = _DocumentParser()
    parsed.feed(output)
    html_attrs = next(attrs for tag, attrs in parsed.tags if tag == "html")
    assert html_attrs.get("lang", "").lower().startswith("ar")
    assert html_attrs.get("dir") == "rtl"
    assert "بيانات.txt" in output
    assert "<svg" not in output


def test_html_does_not_replace_existing_file(tmp_path: Path) -> None:
    root = tmp_path / "scan"
    root.mkdir()
    tree = _scan(root)
    destination = tmp_path / "existing.html"
    original = b"keep this file"
    destination.write_bytes(original)

    with pytest.raises(FileExistsError):
        write_html(destination, tree, tree.roots()[0], HtmlOptions())
    assert destination.read_bytes() == original


def test_html_treemap_respects_rectangle_budget(tmp_path: Path) -> None:
    cap = 2_000
    root = tmp_path / "scan"
    entries = [MockEntry(root, api.EntryKind.DIR)]
    entries.extend(MockEntry(root / f"entry-{index}.txt", size=1) for index in range(cap + 50))
    tree = _scan(root, entries)
    document = _render(tmp_path, tree, scope=0, top_n=0, depth=300, include_charts=False)
    parsed = _DocumentParser()
    parsed.feed(document)
    assert not parsed.errors and not parsed.stack
    assert 0 < sum(tag == "rect" for tag, _ in parsed.tags) <= cap
