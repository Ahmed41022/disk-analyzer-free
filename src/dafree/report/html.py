"""Write an offline HTML report from a live or saved scan."""

from collections.abc import Callable
from dataclasses import dataclass
from html import escape
from importlib.resources import files
from pathlib import Path
from string import Template

from dafree import api
from dafree.i18n import N_, catalogue, is_rtl
from dafree.report.svg import bar_chart, treemap_svg

_CHART_LIMIT = 15
_MAX_DEPTH = (1 << 16) - 1
_ARABIC_NUMBERS = str.maketrans("0123456789.,", "٠١٢٣٤٥٦٧٨٩\u066b\u066c")
type _Translate = Callable[[str], str]


@dataclass(frozen=True)
class HtmlOptions:
    """Choose report sections, rankings, treemap depth and display language."""

    top_n: int = 20
    depth: int = 2
    include_treemap: bool = True
    include_charts: bool = True
    title: str | None = None
    locale: str | None = None


def _text(value: str) -> str:
    """Keep unreadable native bytes visible without producing invalid UTF-8."""
    return escape(value.encode("utf-8", "backslashreplace").decode("utf-8"), quote=True)


def _count(value: int, locale: str) -> str:
    number = f"{value:,}"
    if locale == "ar":
        return number.translate(_ARABIC_NUMBERS)
    return number.replace(",", ".") if locale == "de" else number


def _size(value: int, locale: str) -> str:
    size = api.format_size(
        value, style=api.UnitStyle(decimal_separator="," if locale == "de" else ".")
    )
    return size.translate(_ARABIC_NUMBERS) if locale == "ar" else size


def _section(key: str, heading: str, contents: str) -> str:
    return (
        f'<section aria-labelledby="{key}-heading">'
        f'<h2 id="{key}-heading">{_text(heading)}</h2>{contents}</section>'
    )


def _ranked_rows(
    tree: api.Tree, scope: int, kind: api.TopKind, limit: int
) -> list[tuple[str, int]]:
    selected = tree.node(scope)
    if kind is api.TopKind.FILES and not selected.flags & api.NodeFlags.DIR:
        ids = [scope] if limit else []
    else:
        ids = api.top_n(tree, scope, kind, min(limit, len(tree)))
    return [(tree.path(node), tree.node(node).size) for node in ids]


def _ranking(
    rows: list[tuple[str, int]], *, locale: str, translate: _Translate, bars: bool = False
) -> str:
    if not rows:
        return f'<p class="empty">{_text(translate(N_("No items to show.")))}</p>'

    scale = max(size for _, size in rows) or 1
    html_rows = []
    for path, size in rows:
        number = _text(_size(size, locale))
        meter = (
            f'<meter min="0" max="{scale}" value="{size}" aria-hidden="true"></meter>'
            if bars
            else ""
        )
        html_rows.append(
            f"<tr><td><bdi>{_text(path)}</bdi></td>"
            f'<td class="quantity"><bdi>{number}</bdi>{meter}</td></tr>'
        )
    return (
        '<table><colgroup><col><col class="size-column"></colgroup>'
        f'<thead><tr><th scope="col">{_text(translate(N_("Path")))}</th>'
        f'<th scope="col">{_text(translate(N_("Size")))}</th></tr></thead>'
        f"<tbody>{''.join(html_rows)}</tbody></table>"
    )


def _charts(
    tree: api.Tree, scope: int, now: int, rtl: bool, translate: _Translate
) -> tuple[str, str]:
    extensions = api.ext_breakdown(tree, scope)
    no_extension = translate(N_("(no extension)"))
    ext_rows = [(row.ext or no_extension, row.size) for row in extensions[:_CHART_LIMIT]]
    if len(extensions) > _CHART_LIMIT:
        ext_rows.append(
            (translate(N_("Other")), sum(row.size for row in extensions[_CHART_LIMIT:]))
        )
    extension_heading = translate(N_("Extensions by size"))
    age_heading = translate(N_("Size by age"))
    buckets = api.default_age_buckets(translate=translate)
    age_rows = api.age_histogram(tree, scope, buckets=buckets, now=now)
    ages = [
        (row.label if row.bucket < len(buckets) else translate(N_("Unknown")), row.size)
        for row in age_rows
    ]
    return (
        _section("extensions", extension_heading, bar_chart(extension_heading, ext_rows, rtl=rtl)),
        _section("age", age_heading, bar_chart(age_heading, ages, rtl=rtl)),
    )


def _summary(tree: api.Tree, scope: int, *, locale: str, translate: _Translate) -> str:
    node = tree.node(scope)
    targets = [tree.path(scope)] if scope else [tree.path(root) for root in tree.roots()]
    location = "".join(f"<li><bdi>{_text(path)}</bdi></li>" for path in targets)
    values = (
        (translate(N_("Size")), _size(node.size, locale)),
        (translate(N_("Allocated")), _size(node.alloc, locale)),
        (
            translate(N_("Files")),
            _count(node.files if node.flags & api.NodeFlags.DIR else 1, locale),
        ),
        (translate(N_("Folders")), _count(node.dirs, locale)),
    )
    stats = "".join(
        f"<div><dt>{_text(label)}</dt><dd><bdi>{_text(value)}</bdi></dd></div>"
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
                _ranked_rows(tree, scope, api.TopKind.DIRS, opts.top_n),
                locale=locale,
                translate=translate,
                bars=opts.include_charts,
            ),
        ),
        _section(
            "top-files",
            translate(N_("Largest files")),
            _ranking(
                _ranked_rows(tree, scope, api.TopKind.FILES, opts.top_n),
                locale=locale,
                translate=translate,
            ),
        ),
    ]
    if opts.include_charts:
        meta = tree.meta()
        now = min(max(meta.finished_at, 0), (1 << 32) - 1)
        sections.extend(_charts(tree, scope, now, rtl, translate))
    if opts.include_treemap:
        heading = translate(N_("Treemap"))
        treemap = treemap_svg(tree, scope, opts.depth, heading, other_label=translate(N_("Other")))
        sections.append(_section("treemap", heading, treemap))
    template = (
        files("dafree.report").joinpath("templates", "report.html").read_text(encoding="utf-8")
    )
    title = opts.title if opts.title is not None else translate(N_("Disk usage report"))
    document = Template(template).substitute(
        title=_text(title),
        lang=_text(locale.replace("_", "-")),
        direction="rtl" if rtl else "ltr",
        sections="\n".join(sections),
    )
    # Prepare the whole document before opening it so rendering errors leave no partial file.
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(document)
