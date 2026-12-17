"""Canonical syntax survives arbitrary Unicode values and mixed precedence."""

import json
from datetime import UTC, datetime

from hypothesis import given, settings
from hypothesis import strategies as st

from dafree import query

_CLOCK = datetime(2026, 11, 20, tzinfo=UTC)
_WORDS = st.text(
    alphabet=st.characters(blacklist_categories=("Cs",), blacklist_characters="\0"), max_size=40
)
_LEAVES = st.one_of(
    _WORDS.map(json.dumps),
    _WORDS.map(
        lambda text: "owner:" + json.dumps("".join("\\" + c if c in "\\*?[]" else c for c in text))
    ),
    st.integers(min_value=0, max_value=(1 << 64) - 1).map(lambda size: f"size>={size}B"),
    st.sampled_from(
        ["type:dir", "type:file", "modified<7d", "ext:txt,iso", 'ext:""', "flag:hidden"]
    ),
)
_QUERIES = st.recursive(
    _LEAVES,
    lambda children: st.one_of(
        st.tuples(children, children).map(lambda pair: f"({pair[0]} OR {pair[1]})"),
        st.tuples(children, children).map(lambda pair: f"({pair[0]} {pair[1]})"),
        children.map(lambda text: f"-({text})"),
    ),
    max_leaves=16,
)


@given(_QUERIES, st.booleans())
@settings(max_examples=max(250, settings.default.max_examples))
def test_str_parse_roundtrip(text: str, si: bool) -> None:
    original = query.parse(text, now=_CLOCK, si=si)
    canonical = str(original)
    reparsed = query.parse(canonical, now=_CLOCK)
    assert reparsed == original
    assert reparsed.to_filter_spec() == original.to_filter_spec()
    assert str(reparsed) == canonical
