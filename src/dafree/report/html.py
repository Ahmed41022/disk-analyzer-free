"""Write an offline HTML report from a live or saved scan."""

from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path
from string import Template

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
from dafree.report.svg import bar_chart, treemap_svg

_MAX_DEPTH = (1 << 16) - 1


@dataclass(frozen=True)
class HtmlOptions:
    """Choose report sections, rankings, treemap depth and display language."""

    top_n: int = 20
    depth: int = 2
    include_treemap: bool = True
    include_charts: bool = True
    title: str | None = None
    locale: str | None = None
    include_files: bool = True


def _section(key: str, heading: str, contents: str) -> str:
    return (
        f'<section aria-labelledby="{key}-heading">'
        f'<h2 id="{key}-heading">{escaped_text(heading)}</h2>{contents}</section>'
    )


def _ranking(
    rows: list[RankedRow], *, locale: str, translate: Translate, bars: bool = False
) -> str:
    if not rows:
        return f'<p class="empty">{escaped_text(translate(N_("No items to show.")))}</p>'

    scale = max(row.size for row in rows) or 1
    html_rows = []
    for row in rows:
        number = escaped_text(size_text(row.size, locale))
        meter = (
            f'<meter min="0" max="{scale}" value="{row.size}" aria-hidden="true"></meter>'
            if bars
            else ""
        )
        html_rows.append(
            f"<tr><td><bdi>{escaped_text(row.path)}</bdi></td>"
            f'<td class="quantity"><bdi>{number}</bdi>{meter}</td></tr>'
        )
    return (
        '<table><colgroup><col><col class="size-column"></colgroup>'
        f'<thead><tr><th scope="col">{escaped_text(translate(N_("Path")))}</th>'
        f'<th scope="col">{escaped_text(translate(N_("Size")))}</th></tr></thead>'
        f"<tbody>{''.join(html_rows)}</tbody></table>"
    )


def _summary(tree: api.Tree, scope: int, *, locale: str, translate: Translate) -> str:
    targets, values = summary(tree, scope, locale=locale, translate=translate)
    location = "".join(f"<li><bdi>{escaped_text(path)}</bdi></li>" for path in targets)
    stats = "".join(
        f"<div><dt>{escaped_text(label)}</dt><dd><bdi>{escaped_text(value)}</bdi></dd></div>"
        for label, value in values
    )
    contents = f'<dl class="totals">{stats}</dl><ul class="locations">{location}</ul>'
    return _section("summary", translate(N_("Summary")), contents)


def write_html(path: Path, tree: api.Tree, scope: int, opts: HtmlOptions) -> None:
    """Create a UTF-8 report. Scope zero includes every scan target."""
    if opts.top_n < 0:
        raise ValueError("top_n must be nonnegative")
    if not 0 <= opts.depth <= _MAX_DEPTH:
        raise ValueError("depth must fit in an unsigned 16-bit integer")
    tree.node(scope)  # Validate before rendering or creating a file.
    locale, translation = catalogue(opts.locale)
    translate = translation.gettext
    rtl = is_rtl(locale)
    sections = [
        _summary(tree, scope, locale=locale, translate=translate),
        _section(
            "top-folders",
            translate(N_("Largest folders")),
            _ranking(
                ranked_rows(tree, scope, api.TopKind.DIRS, opts.top_n),
                locale=locale,
                translate=translate,
                bars=opts.include_charts,
            ),
        ),
    ]
    if opts.include_files:
        sections.append(
            _section(
                "top-files",
                translate(N_("Largest files")),
                _ranking(
                    ranked_rows(tree, scope, api.TopKind.FILES, opts.top_n),
                    locale=locale,
                    translate=translate,
                ),
            )
        )
    if opts.include_charts:
        sections.extend(
            _section(key, heading, bar_chart(heading, rows, rtl=rtl))
            for key, (heading, rows) in zip(
                ("extensions", "age"), chart_rows(tree, scope, translate), strict=True
            )
        )
    if opts.include_treemap:
        heading = translate(N_("Treemap"))
        treemap = treemap_svg(
            tree,
            scope,
            opts.depth,
            heading,
            other_label=translate(N_("Other")),
            include_files=opts.include_files,
        )
        sections.append(_section("treemap", heading, treemap))
    template = (
        files("dafree.report").joinpath("templates", "report.html").read_text(encoding="utf-8")
    )
    title = opts.title if opts.title is not None else translate(N_("Disk usage report"))
    document = Template(template).substitute(
        title=escaped_text(title),
        lang=escaped_text(locale.replace("_", "-")),
        direction="rtl" if rtl else "ltr",
        sections="\n".join(sections),
    )
    # Prepare the whole document before opening it so rendering errors leave no partial file.
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(document)
