"""Write a paginated, offline PDF report from a completed scan."""

from __future__ import annotations

import os
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from dafree import api
from dafree.i18n import N_, catalogue, is_rtl
from dafree.report._data import (
    RankedRow,
    Translate,
    chart_rows,
    escaped_text,
    ranked_rows,
    size_text,
    summary,
)

if TYPE_CHECKING:
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QFont, QGuiApplication, QPainter


class ReportUnavailable(RuntimeError):
    """Raised when an optional report format needs an unavailable extra."""


@dataclass(frozen=True)
class PdfOptions:
    """Options controlling the PDF report contents and paper size."""

    paper: Literal["A4", "Letter"] = "A4"
    top_n: int = 20
    include_charts: bool = True
    locale: str | None = None
    include_files: bool = True


_APP_HOLDER: list[object] = []
_GUI_EXTRA_ERROR = "PDF export needs the GUI extra: pip install 'disk-analyzer-free[gui]'"
_CHART_COLORS = ("#247c77", "#4e8eb8", "#d28c39", "#9070a7", "#65a16e")


def _ensure_application(QGuiApplication: type[QGuiApplication]) -> None:
    """Create and retain an offscreen GUI application only when required."""
    instance = QGuiApplication.instance()
    if instance is None:
        if os.name == "nt":
            os.environ.setdefault(
                "QT_QPA_FONTDIR",
                str(Path(os.environ.get("SYSTEMROOT", "C:/Windows")) / "Fonts"),
            )
        _APP_HOLDER.append(QGuiApplication(["dafree-pdf", "-platform", "offscreen"]))
    elif not isinstance(instance, QGuiApplication):
        raise RuntimeError("PDF export requires a QGuiApplication, not a QCoreApplication")


def _table_row(label: str, value: str, *, rtl: bool) -> str:
    return f"<tr>{value}{label}</tr>" if rtl else f"<tr>{label}{value}</tr>"


def _html_table(
    rows: list[RankedRow],
    locale: str,
    translate: Translate,
    headings: tuple[str, str],
    *,
    rtl: bool,
) -> str:
    if not rows:
        return f"<p>{escaped_text(translate(N_('No items to show.')))}</p>"
    direction, alignment = ("rtl", "right") if rtl else ("ltr", "left")
    heading_row = _table_row(
        f'<th align="{alignment}">{escaped_text(headings[0])}</th>',
        f'<th width="20%">{escaped_text(headings[1])}</th>',
        rtl=rtl,
    )
    body: list[str] = []
    for row in rows:
        name = f'<div dir="{direction}"><b>{escaped_text(row.name)}</b></div>'
        location = (
            f'<div dir="ltr" align="{alignment}" style="font-size:8pt">'
            f"{escaped_text(row.path)}</div>"
            if row.name != row.path
            else ""
        )
        body.append(
            _table_row(
                f"<td>{name}{location}</td>",
                f'<td width="20%">{escaped_text(size_text(row.size, locale))}</td>',
                rtl=rtl,
            )
        )
    return (
        '<table width="100%" cellpadding="4" cellspacing="0">'
        f"<thead>{heading_row}</thead><tbody>{''.join(body)}</tbody></table>"
    )


def _document_html(
    tree: api.Tree,
    scope: int,
    opts: PdfOptions,
    locale: str,
    translate: Translate,
) -> str:
    locations, stats = summary(tree, scope, locale=locale, translate=translate)
    rtl = is_rtl(locale)
    direction, alignment = ("rtl", "right") if rtl else ("ltr", "left")
    location_html = "".join(f'<li dir="ltr">{escaped_text(path)}</li>' for path in locations)
    stat_html = "".join(
        _table_row(
            f'<th align="{alignment}">{escaped_text(label)}</th>',
            f'<td width="20%">{escaped_text(value)}</td>',
            rtl=rtl,
        )
        for label, value in stats
    )
    folder_rows = ranked_rows(tree, scope, api.TopKind.DIRS, opts.top_n)
    path_heading, size_heading = translate(N_("Path")), translate(N_("Size"))
    sections = [
        "<h1>" + escaped_text(translate(N_("Disk usage report"))) + "</h1>",
        "<h2>" + escaped_text(translate(N_("Summary"))) + "</h2>",
        '<table width="100%" cellpadding="4" cellspacing="0"><tbody>'
        + stat_html
        + "</tbody></table><ul>"
        + location_html
        + "</ul>",
        "<h2>" + escaped_text(translate(N_("Largest folders"))) + "</h2>",
        _html_table(
            folder_rows,
            locale,
            translate,
            (path_heading, size_heading),
            rtl=rtl,
        ),
    ]
    if opts.include_files:
        file_rows = ranked_rows(tree, scope, api.TopKind.FILES, opts.top_n)
        sections.extend(
            (
                "<h2>" + escaped_text(translate(N_("Largest files"))) + "</h2>",
                _html_table(
                    file_rows,
                    locale,
                    translate,
                    (path_heading, size_heading),
                    rtl=rtl,
                ),
            )
        )
    # The macOS Unicode faces have only a normal weight. Qt paints synthetic bold twice.
    weight_style = "b, th, h1, h2 { font-weight: normal; }" if sys.platform == "darwin" else ""
    return (
        f'<html lang="{escaped_text(locale.replace("_", "-"))}" dir="{direction}"><head>'
        '<meta charset="utf-8"><style>'
        "body { font-size: 10pt; color: #17232b; }"
        "h1 { color: #164f5a; font-size: 20pt; }"
        "h2 { color: #176d70; font-size: 14pt; margin-top: 18pt; }"
        "table { width: 100%; border-collapse: collapse; margin: 6pt 0; }"
        "td, th { border-bottom: 1px solid #cbd6d6; }"
        "thead { background: #edf4f3; } ul { margin-top: 4pt; }"
        f"{weight_style}</style></head><body>" + "".join(sections) + "</body></html>"
    )


def _paint_chart(  # noqa: PLR0913
    painter: QPainter,
    page: QRectF,
    heading: str,
    rows: Sequence[tuple[str, int]],
    *,
    rtl: bool,
    locale: str,
    font: QFont,
) -> None:
    """Paint a single chart page using bounded, fixed-height rows."""
    from PySide6 import QtCore, QtGui  # noqa: PLC0415 - optional GUI dependency.

    QRectF, Qt = QtCore.QRectF, QtCore.Qt
    QColor, QFontMetricsF = QtGui.QColor, QtGui.QFontMetricsF

    painter.save()
    heading_font = QtGui.QFont(font)
    heading_font.setPointSizeF(font.pointSizeF() + 2)
    heading_font.setBold(True)
    painter.setFont(heading_font)
    heading_align = Qt.AlignmentFlag.AlignRight if rtl else Qt.AlignmentFlag.AlignLeft
    painter.setPen(QColor("#164f5a"))
    painter.drawText(
        QRectF(page.left(), page.top() + 4, page.width(), 30),
        int(heading_align | Qt.AlignmentFlag.AlignVCenter),
        heading,
    )
    painter.setFont(font)
    painter.setLayoutDirection(
        Qt.LayoutDirection.RightToLeft if rtl else Qt.LayoutDirection.LeftToRight
    )
    max_value = max((max(0, int(value)) for _, value in rows), default=0) or 1
    metrics = QFontMetricsF(font)
    row_height = 30.0
    label_width = page.width() * 0.3
    value_width = page.width() * 0.17
    gap = 8.0
    available = max(80.0, page.width() - label_width - value_width - 2 * gap)
    label_x = page.left() + (page.width() - label_width if rtl else 0)
    bar_x = page.left() + (value_width + gap if rtl else label_width + gap)
    value_x = page.left() if rtl else bar_x + available + gap
    for index, (label, value) in enumerate(rows[:18]):
        y = page.top() + 52.0 + index * row_height
        painter.setPen(QColor("#23343c"))
        label_rect = QRectF(label_x, y, label_width, 20)
        flags = Qt.AlignmentFlag.AlignVCenter | (
            Qt.AlignmentFlag.AlignRight if rtl else Qt.AlignmentFlag.AlignLeft
        )
        painter.drawText(
            label_rect,
            int(flags),
            metrics.elidedText(label, Qt.TextElideMode.ElideRight, int(label_width)),
        )
        bar_width = available * max(0, int(value)) / max_value
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#e3eceb"))
        painter.drawRoundedRect(QRectF(bar_x, y + 5, available, 12), 5, 5)
        painter.setBrush(QColor(_CHART_COLORS[index % len(_CHART_COLORS)]))
        fill_x = bar_x + available - bar_width if rtl else bar_x
        painter.drawRoundedRect(QRectF(fill_x, y + 5, bar_width, 12), 5, 5)
        painter.setPen(QColor("#23343c"))
        painter.drawText(
            QRectF(value_x, y, value_width, 20),
            int(
                Qt.AlignmentFlag.AlignVCenter
                | (Qt.AlignmentFlag.AlignLeft if rtl else Qt.AlignmentFlag.AlignRight)
            ),
            size_text(int(value), locale),
        )
    painter.restore()


def write_pdf(  # noqa: PLR0912, PLR0915
    path: Path, tree: api.Tree, scope: int, opts: PdfOptions
) -> None:
    """Generate a self-contained PDF and create the destination exclusively."""
    if opts.top_n < 0:
        raise ValueError("top_n must be nonnegative")
    if opts.paper not in ("A4", "Letter"):
        raise ValueError("paper must be 'A4' or 'Letter'")
    tree.node(scope)
    locale, translation = catalogue(opts.locale)
    translate = translation.gettext
    try:
        from PySide6 import QtCore, QtGui  # noqa: PLC0415 - optional GUI dependency.
    except ImportError as error:
        raise ReportUnavailable(_GUI_EXTRA_ERROR) from error
    _ensure_application(QtGui.QGuiApplication)

    payload = QtCore.QByteArray()
    buffer = QtCore.QBuffer(payload)
    if not buffer.open(QtCore.QIODevice.OpenModeFlag.WriteOnly):
        raise OSError("could not open in-memory PDF buffer")
    writer = QtGui.QPdfWriter(buffer)
    page_id = (
        QtGui.QPageSize.PageSizeId.A4 if opts.paper == "A4" else QtGui.QPageSize.PageSizeId.Letter
    )
    page_size = QtGui.QPageSize(page_id)
    writer.setPageSize(page_size)
    writer.setResolution(96)
    writer.setPageMargins(QtCore.QMarginsF(12, 12, 12, 12), QtGui.QPageLayout.Unit.Millimeter)
    paint_rect = writer.pageLayout().paintRectPixels(writer.resolution())
    # QPdfWriter's painter already uses paint-area coordinates, so reset origin to (0, 0).
    page = QtCore.QRectF(0, 0, paint_rect.width(), paint_rect.height())
    doc = QtGui.QTextDocument()
    if sys.platform == "win32":
        font_family = "Segoe UI"
    elif sys.platform == "darwin":
        font_family = "Arial Unicode MS"
    else:
        font_family = "DejaVu Sans"
    font = QtGui.QFont(font_family, 10)
    if sys.platform == "darwin":
        font.setFamilies([font_family, "Microsoft Sans Serif", "Arial"])
    for feature in ("liga", "clig"):
        font.setFeature(QtGui.QFont.Tag(feature), 0)
    doc.setDefaultFont(font)
    option = QtGui.QTextOption()
    direction = (
        QtCore.Qt.LayoutDirection.RightToLeft
        if is_rtl(locale)
        else QtCore.Qt.LayoutDirection.LeftToRight
    )
    option.setTextDirection(direction)
    doc.setDefaultTextOption(option)
    doc.setHtml(_document_html(tree, scope, opts, locale, translate))
    doc.setPageSize(QtCore.QSizeF(page.width(), page.height()))
    page_count = max(1, doc.pageCount())
    painter = QtGui.QPainter(writer)
    if not painter.isActive():
        raise RuntimeError("could not start PDF painter")
    try:
        for index in range(page_count):
            if index and not writer.newPage():
                raise RuntimeError("could not start the next PDF page")
            painter.save()
            painter.translate(0, -index * page.height())
            doc.drawContents(
                painter,
                QtCore.QRectF(0, index * page.height(), page.width(), page.height()),
            )
            painter.restore()

        if opts.include_charts:
            for heading, rows in chart_rows(tree, scope, translate):
                if not writer.newPage():
                    raise RuntimeError("could not start the next PDF page")
                _paint_chart(
                    painter,
                    page,
                    heading,
                    rows,
                    rtl=is_rtl(locale),
                    locale=locale,
                    font=font,
                )
    finally:
        painter.end()
    buffer.close()
    data = memoryview(payload.data()).tobytes()
    if locale == "ar":
        try:
            from dafree.report._pdf_text import canonicalize_arabic_text  # noqa: PLC0415
        except ImportError as error:
            raise ReportUnavailable(_GUI_EXTRA_ERROR) from error
        data = canonicalize_arabic_text(data)
    with path.open("xb") as stream:
        stream.write(data)


__all__ = ["PdfOptions", "ReportUnavailable", "write_pdf"]
