"""Route export options to the existing scan report writers."""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from dafree import api
from dafree.i18n import catalogue
from dafree.report.html import HtmlOptions, write_html
from dafree.report.pdf import PdfOptions, write_pdf

type ExportFormat = Literal["csv", "json", "html", "pdf"]
_MAX_DEPTH = (1 << 16) - 1


@dataclass(frozen=True)
class ExportOptions:
    """Select a report format, a scan subtree, and format-specific options."""

    format: ExportFormat
    scope: int = 0
    depth: int | None = None
    include_files: bool = True
    excel: bool = False
    locale: str | None = None


def write_export(path: Path, tree: api.Tree, options: ExportOptions) -> None:
    """Export a complete scan or subtree to a new file."""
    scope = options.scope
    tree.node(scope)
    if options.depth is not None and not 0 <= options.depth <= _MAX_DEPTH:
        raise ValueError("depth must fit in an unsigned 16-bit integer")
    if options.excel and options.format != "csv":
        raise ValueError("Excel mode requires CSV output")
    match options.format:
        case "html":
            default = HtmlOptions()
            write_html(
                path,
                tree,
                scope,
                HtmlOptions(
                    depth=default.depth if options.depth is None else options.depth,
                    locale=options.locale,
                    include_files=options.include_files,
                ),
            )
        case "pdf":
            if options.depth is not None:
                raise ValueError("PDF export does not support a depth limit")
            write_pdf(
                path,
                tree,
                scope,
                PdfOptions(locale=options.locale, include_files=options.include_files),
            )
        case "csv" | "json":
            _write_tabular(path, tree, options)
        case _:
            raise ValueError(f"unknown export format: {options.format}")


def _write_tabular(path: Path, tree: api.Tree, options: ExportOptions) -> None:
    scopes = (options.scope,) if options.scope else ()
    with path.open("xb") as output:
        if options.format == "csv":
            locale = catalogue(options.locale)[0]
            delimiter = ";" if options.excel and locale == "de" else ","
            api.write_csv(
                tree,
                output,
                scopes=scopes,
                depth=options.depth,
                include_files=options.include_files,
                excel=options.excel,
                delimiter=delimiter,
            )
        else:
            api.write_json(
                tree,
                output,
                scopes=scopes,
                depth=options.depth,
                include_files=options.include_files,
            )
