"""Small, self-contained SVG renderers for HTML reports."""

from __future__ import annotations

import html
import math
import re
from collections.abc import Sequence

from dafree import api
from dafree.api.tree import Tree

_SVG_NS = ' xmlns="http://www.w3.org/2000/svg"'
_COLORS = ("#8bc4e0", "#efd28f", "#a6d8b3", "#dfb1cc", "#a9d9e9", "#f3b6a1", "#e9db9e", "#becacc")
_XML_BAD = re.compile("[\\x00-\\x08\\x0b\\x0c\\x0e-\\x1f\\ud800-\\udfff\\ufffe\\uffff]")
_MAP_RECT_LIMIT = 2_000
_MAP_MAX_DEPTH = (1 << 8) - 1
_MAX_BYTES = (1 << 64) - 1
_MIN_LABEL_WIDTH = 64
_MIN_LABEL_HEIGHT = 24


def _safe(value: str) -> str:
    """Escape text and replace characters forbidden by XML 1.0."""
    return html.escape(_XML_BAD.sub("\ufffd", value), quote=True)


def _shorten(value: str, limit: int) -> str:
    return value if len(value) <= limit else value[: limit - 1] + "…"


def bar_chart(title: str, rows: Sequence[tuple[str, int]], *, rtl: bool = False) -> str:
    """Return an accessible, responsive horizontal bar chart fragment."""
    width, row_height, gutter = 680, 44, 10
    height = max(1, len(rows)) * row_height + gutter
    plot_width = width - 2 * gutter
    maximum = max(1, max((value for _, value in rows), default=0))
    label_x = width - gutter if rtl else gutter
    value_x = gutter if rtl else width - gutter
    direction = "rtl" if rtl else "ltr"
    value_anchor = "start" if rtl else "end"
    out = [
        f'<svg{_SVG_NS} viewBox="0 0 {width} {height}" role="img" aria-label="{_safe(title)}">',
        f"<title>{_safe(title)}</title>",
        '<g font-family="sans-serif" font-size="14" fill="#102332">',
    ]
    for index, (label, raw_value) in enumerate(rows):
        y = gutter + index * row_height
        value = max(0, raw_value)
        bar_width = plot_width * value / maximum
        bar_x = width - gutter - bar_width if rtl else gutter
        size = _safe(api.format_size(min(value, _MAX_BYTES)))
        out.extend(
            (
                f'<text x="{label_x}" y="{y + 14}" direction="{direction}">'
                f"{_safe(_shorten(label, 34))}</text>",
                f'<text x="{value_x}" y="{y + 14}" text-anchor="{value_anchor}">{size}</text>',
                f'<rect x="{gutter}" y="{y + 23}" width="{plot_width}" height="9" '
                'rx="4" fill="#e2eeed"/>',
                f'<rect x="{bar_x:.2f}" y="{y + 23}" width="{bar_width:.2f}" height="9" '
                f'rx="4" fill="#247c77"><title>{_safe(label)} ({size})</title></rect>',
            )
        )
    out.append("</g></svg>")
    return "".join(out)


def treemap_svg(  # noqa: PLR0913
    tree: Tree,
    scope: int,
    depth: int,
    title: str,
    *,
    other_label: str,
    include_files: bool = True,
) -> str:
    """Render a bounded static native treemap; depth counts below scope (scope is 0)."""
    width, height = 1200, 700
    options = api.TreemapOptions()
    options.max_depth = min(depth, _MAP_MAX_DEPTH)
    options.max_rects = _MAP_RECT_LIMIT
    layout = api.treemap_layout(tree, scope, width, height, options)
    out = [
        f'<svg{_SVG_NS} viewBox="0 0 {width} {height}" role="img" aria-label="{_safe(title)}">',
        f"<title>{_safe(title)}</title>",
        '<g stroke="#ffffff" stroke-width="1">',
    ]
    for rect in layout.rects[:_MAP_RECT_LIMIT]:
        x, y, w, h = (float(rect[key]) for key in ("x", "y", "w", "h"))
        if not all(map(math.isfinite, (x, y, w, h))) or w <= 0 or h <= 0:
            continue
        is_other = int(rect["flags"]) & api.TmFlags.OTHER
        node = int(rect["node"])
        if not include_files and not is_other and not tree.node(node).flags & api.NodeFlags.DIR:
            continue
        label = other_label if is_other else tree.name(node)
        color = _COLORS[int(rect["cls"]) % len(_COLORS)]
        out.append(
            f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" '
            f'fill="{color}"><title>{_safe(label)}</title></rect>'
        )
        if w >= _MIN_LABEL_WIDTH and h >= _MIN_LABEL_HEIGHT:
            short = _shorten(label, min(48, int((w - 10) / 12)))
            out.append(
                f'<text x="{x + 5:.2f}" y="{y + 17:.2f}" font-family="sans-serif" '
                f'font-size="12" fill="#102332" stroke="none">{_safe(short)}</text>'
            )
    out.append("</g></svg>")
    return "".join(out)


__all__ = ["bar_chart", "treemap_svg"]
