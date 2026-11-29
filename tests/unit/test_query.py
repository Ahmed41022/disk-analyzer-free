"""Query syntax, source spans and native compilation semantics."""

import json
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest

from dafree import api, query
from dafree.api.testing import MockEntry, MockSpec, make_mock_backend
from dafree.query import And, Not, Or, Term
from dafree.query.compile import to_filter_spec

NOW = datetime(2026, 11, 20, 12, tzinfo=UTC)
DAY = 86_400


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("", api.FilterKind.AND),
        ("  \t ", api.FilterKind.AND),
        ("report", api.FilterKind.NAME_GLOB),
        ("report[1]", api.FilterKind.NAME_GLOB),
        ('"two words"', api.FilterKind.NAME_GLOB),
        ("report.txt", api.FilterKind.NAME_GLOB),
        ("report backup", api.FilterKind.AND),
        ("report OR backup", api.FilterKind.OR),
        ("a or b c", api.FilterKind.OR),
        ("-backup", api.FilterKind.NOT),
        ("-(a OR b)", api.FilterKind.NOT),
        ("(a b)", api.FilterKind.AND),
        ("((a))", api.FilterKind.NAME_GLOB),
        ("-(-a)", api.FilterKind.NAME_GLOB),
        ("size>1GB", api.FilterKind.SIZE),
        ("alloc<=512MiB", api.FilterKind.ALLOC),
        ("SIZE>=0", api.FilterKind.SIZE),
        ("size=1.5KB", api.FilterKind.SIZE),
        ("size:1TB", api.FilterKind.SIZE),
        ("size>1,2", api.FilterKind.OR),
        ("files=0", api.FilterKind.FILES),
        ("files<20", api.FilterKind.FILES),
        ("ext:iso,img", api.FilterKind.OR),
        ('ext:""', api.FilterKind.EXT),
        ('ext:"OR"', api.FilterKind.EXT),
        ("ext:.txt", api.FilterKind.EXT),
        ('ext:"a,b"', api.FilterKind.EXT),
        ('name:"foo *"', api.FilterKind.NAME_GLOB),
        ("path:*/node_modules/*", api.FilterKind.PATH_GLOB),
        ('path:"C:\\\\Data\\\\*"', api.FilterKind.PATH_GLOB),
        ('regex:"^IMG_\\d{4}\\.jpe?g$"', api.FilterKind.REGEX),
        ('regex:"(?-i)^A$"', api.FilterKind.REGEX),
        ("owner:ahmed", api.FilterKind.OWNER),
        ("-owner:root", api.FilterKind.NOT),
        ("modified>2y", api.FilterKind.TIME),
        ("created<7d", api.FilterKind.TIME),
        ("accessed>=1w", api.FilterKind.TIME),
        ("modified=2026-01-01", api.FilterKind.TIME),
        ("created:1m", api.FilterKind.TIME),
        ("type:dir", api.FilterKind.TYPE),
        ("type=file", api.FilterKind.TYPE),
        ("type:dir,file", api.FilterKind.OR),
        ("flag:hardlink", api.FilterKind.FLAG),
        ("flag:hidden,system", api.FilterKind.OR),
        ("size>1GB ext:iso,img", api.FilterKind.AND),
        ("modified>2y -path:*/node_modules/*", api.FilterKind.AND),
        ("type:dir files=0", api.FilterKind.AND),
        ('"😀 résumé"', api.FilterKind.NAME_GLOB),
    ],
)
def test_parse_examples(text: str, kind: api.FilterKind) -> None:
    parsed = query.parse(text, now=NOW)
    assert parsed.to_filter_spec().kind == kind
    assert query.parse(str(parsed), now=NOW) == parsed
    assert query.parse(str(parsed), now=NOW).to_filter_spec() == parsed.to_filter_spec()


@pytest.mark.parametrize(
    ("text", "span", "message"),
    [
        ("OR a", (0, 2), "Expected a search term."),
        ("a OR", (4, 4), "Expected a search term."),
        ("a OR OR b", (5, 7), "Expected a search term."),
        ("()", (1, 2), "Expected a search term."),
        ("(a", (2, 2), "Expected a closing parenthesis."),
        ("a)", (1, 2), "Unexpected token."),
        ("-", (1, 1), "Expected a search term."),
        ("--a", (1, 2), "Expected a search term."),
        ("size>", (5, 5), "Expected a field value."),
        ("size>>1", (5, 6), "Expected a field value."),
        ("ext:a,", (6, 6), "Expected a field value."),
        ("ext:,a", (4, 5), "Expected a field value."),
        ("ext:a,,b", (6, 7), "Expected a field value."),
        ("ext:OR", (4, 6), "Expected a field value."),
        ("wat:x", (0, 3), "Unknown query field: {field}."),
        ('"name":x', (0, 6), "Expected a field name."),
        ("name>x", (4, 5), "This field supports only ':' or '='."),
        ("name  >x", (6, 7), "This field supports only ':' or '='."),
        ("owner<=root", (5, 7), "This field supports only ':' or '='."),
        ("type:folder", (5, 11), "Expected type 'file' or 'dir'."),
        ("flag:magic", (5, 10), "Unknown file flag: {flag}."),
        ("flag:hidden,magic", (12, 17), "Unknown file flag: {flag}."),
        ("files=1.5", (6, 9), "Expected a nonnegative integer."),
        ("files=1KB", (6, 9), "Expected a nonnegative integer."),
        ("files=18446744073709551616", (6, 26), "Integer is outside the supported range."),
        ("size>potato", (5, 11), "Expected a nonnegative size and unit."),
        ("size>1PB", (5, 8), "Expected a nonnegative size and unit."),
        ("size>-1", (5, 6), "Expected a field value."),
        ("modified>1h", (9, 11), "Expected a supported duration or local date."),
        ("modified>2026-02-30", (9, 19), "Expected a supported duration or local date."),
        (
            "modified>999999999999999999999y",
            (9, 31),
            "Expected a supported duration or local date.",
        ),
        ('name:"unfinished', (5, 16), "Unterminated quoted value."),
        ('name:"\\uQQQQ"', (6, 12), "Invalid Unicode escape."),
        ('name:"\\u0000"', (6, 12), "Search text cannot contain a NUL character."),
        ('"😀" wat:x', (4, 7), "Unknown query field: {field}."),
        ("😀\0", (1, 2), "Search text cannot contain a NUL character."),
    ],
)
def test_parse_errors_exact_spans(text: str, span: tuple[int, int], message: str) -> None:
    with pytest.raises(query.QueryError) as caught:
        query.parse(text, now=NOW)
    assert caught.value.span == span
    assert caught.value.message_id == message
    assert 0 <= span[0] <= span[1] <= len(text)


def test_precedence_and_ast_contract() -> None:
    a, b, c = (Term("name", ":", f"*{value}*") for value in "abc")
    assert query.parse("a OR b -c").ast == Or((a, And((b, Not(c)))))
    assert query.parse("(a OR b) c").ast == And((Or((a, b)), c))
    assert query.parse("a (b c)").ast == And((a, b, c))
    assert to_filter_spec(Term("size", ">", "1GB")).cmp.v == 1024**3
    assert query.QueryError is api.QueryError


@pytest.mark.parametrize("op", ["<", "<=", "=", ":", ">=", ">"])
@pytest.mark.parametrize("unit,days", [("d", 1), ("w", 7), ("m", 30), ("y", 365)])
def test_relative_ages(op: str, unit: str, days: int) -> None:
    expected_op = {
        "<": api.CmpOp.GT,
        "<=": api.CmpOp.GE,
        "=": api.CmpOp.EQ,
        ":": api.CmpOp.EQ,
        ">=": api.CmpOp.LE,
        ">": api.CmpOp.LT,
    }[op]
    parsed = query.parse(f"modified{op}1{unit}", now=NOW)
    assert parsed.to_filter_spec().cmp == api.Cmp64(expected_op, int(NOW.timestamp()) - days * DAY)
    assert query.parse(str(parsed), now=NOW + timedelta(days=1)) == parsed
    assert parsed.to_filter_spec().cmp.v == int(NOW.timestamp()) - days * DAY


def test_date_is_local_midnight() -> None:
    expected = int(datetime(2026, 1, 1).astimezone().timestamp())
    # now's zone does not redefine the user's system-local calendar dates.
    clock = NOW.astimezone(timezone(timedelta(hours=9)))
    result = query.parse("accessed>=2026-01-01", now=clock).to_filter_spec()
    assert result.time_field == api.TimeField.ACCESSED
    assert result.cmp == api.Cmp64(api.CmpOp.GE, expected)


def test_sizes_and_si_canonicalization() -> None:
    for si, expected in [(False, 1024**3), (True, 1000**3)]:
        parsed = query.parse("size>=1GB", si=si)
        assert parsed.to_filter_spec().cmp.v == expected
        assert query.parse(str(parsed)) == parsed
        assert query.parse(str(parsed)).to_filter_spec() == parsed.to_filter_spec()
        assert query.parse("alloc=1GiB", si=si).to_filter_spec().cmp.v == 1024**3
    assert query.parse("size=18446744073709551615B").to_filter_spec().cmp.v == (1 << 64) - 1
    with pytest.raises(query.QueryError):
        query.parse("size=18446744073709551616B")


def test_owner_detection() -> None:
    for text in ["owner:root", "a OR -(owner:root)", "name:x owner:a,b"]:
        assert query.parse(text).needs_owner()
    assert not query.parse('regex:"owner:root"').needs_owner()


def test_regex_size_limit_enforced() -> None:
    for pattern in ["x" * ((1 << 20) + 1), "é" * ((1 << 19) + 1)]:
        text = "regex:" + json.dumps(pattern, ensure_ascii=False)
        with pytest.raises(query.QueryError) as caught:
            query.parse(text)
        assert caught.value.span == (6, len(text))
        assert "1 MiB" in caught.value.arguments["detail"]
    # Below the input-byte cap but above PCRE2's bounded compilation allocation.
    with pytest.raises(query.QueryError) as caught:
        query.parse("regex:" + json.dumps("(x)" * 90_000))
    assert "1 MiB compilation budget" in caught.value.arguments["detail"]


@pytest.mark.parametrize("text", ['regex:"["', 'regex:"😀("', 'name:"["', 'ext:"[z-a]"'])
def test_engine_errors_are_query_errors(text: str) -> None:
    with pytest.raises(query.QueryError) as caught:
        query.parse(text)
    start = text.index(":") + 1
    assert caught.value.span == (start, len(text))
    assert caught.value.arguments["detail"]


def test_nesting_limit() -> None:
    assert query.parse("(" * 32 + "x" + ")" * 32).ast == Term("name", ":", "*x*")
    with pytest.raises(query.QueryError) as caught:
        query.parse("(" * 33 + "x" + ")" * 33)
    assert caught.value.span == (32, 33)
    with pytest.raises(query.QueryError) as caught:
        query.parse("((x))", max_depth=1)
    assert caught.value.span == (1, 2)
    for limit in [0, -1, 33]:
        with pytest.raises(ValueError, match="max_depth"):
            query.parse("x", max_depth=limit)
    # Alternating OR/AND creates real native depth even with <=32 parentheses.
    text = "x"
    for index in range(32):
        text = f"({text} {'OR ' if index % 2 else ''}x)"
    with pytest.raises(query.QueryError, match="32 levels"):
        query.parse(text)


def test_native_regex_and_glob_evaluation(tmp_path: Path) -> None:
    root = tmp_path / "scan"
    backend = make_mock_backend(
        MockSpec(
            entries=[
                MockEntry(root, kind=api.EntryKind.DIR),
                MockEntry(root / "IMG_1234.JPG", size=2048),
                MockEntry(root / "img_9999.jpg", size=1024),
                MockEntry(root / "report[1].txt", size=10),
            ]
        )
    )
    tree = api.scan(api.ScanRequest(targets=[root]), backend=backend).tree

    def names(text: str) -> list[str]:
        view = api.TreeView(tree, api.ViewOptions(filter=query.parse(text).to_filter_spec()))
        view.expand(tree.roots()[0])
        return [row[4] for row in view.rows(0, 20)][1:]

    assert names('regex:"^IMG_\\d{4}\\.jpe?g$" size>=1KiB') == ["IMG_1234.JPG", "img_9999.jpg"]
    assert names('regex:"(?-i)^IMG_"') == ["IMG_1234.JPG"]
    assert names("report[1]") == ["report[1].txt"]
    assert names("ext:jpg size>1KB") == ["IMG_1234.JPG"]
