"""Bounded recursive-descent parser and immutable query expression types."""

from __future__ import annotations

import json
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from datetime import datetime

from dafree import api
from dafree.api.errors import QueryError
from dafree.i18n import N_
from dafree.query.lexer import Token, tokenize


@dataclass(frozen=True)
class And:
    """All child expressions must match; no children means no restriction."""

    items: tuple[Expression, ...]


@dataclass(frozen=True)
class Or:
    """At least one child expression must match."""

    items: tuple[Expression, ...]


@dataclass(frozen=True)
class Not:
    """Invert one child expression."""

    item: Expression


@dataclass(frozen=True)
class Term:
    """One field/operator/value predicate; positions do not affect equality."""

    field: str
    op: str
    value: str | tuple[str, ...]
    span: tuple[int, int] = dataclass_field(default=(0, 0), compare=False)
    field_span: tuple[int, int] = dataclass_field(default=(0, 0), compare=False)
    op_span: tuple[int, int] = dataclass_field(default=(0, 0), compare=False)
    value_spans: tuple[tuple[int, int], ...] = dataclass_field(default=(), compare=False)

    def value_span(self, index: int) -> tuple[int, int]:
        """Return the source range for the selected comma alternative."""
        return self.value_spans[index] if self.value_spans else self.span


type Expression = And | Or | Not | Term
_MAX_DEPTH = 32


def _canonical(ast: Expression, parent_precedence: int = 0) -> str:
    if isinstance(ast, Term):
        values = (ast.value,) if isinstance(ast.value, str) else ast.value
        return (
            ast.field + ast.op + ",".join(json.dumps(value, ensure_ascii=False) for value in values)
        )
    if isinstance(ast, Not):
        return "-" + _canonical(ast.item, 3)
    precedence, separator = (2, " ") if isinstance(ast, And) else (1, " OR ")
    text = separator.join(_canonical(item, precedence) for item in ast.items)
    return f"({text})" if precedence < parent_precedence else text


@dataclass(frozen=True)
class Query:
    """Validated syntax and the filter compiled using the parse-time clock."""

    ast: Expression
    _filter: api.FilterSpec = dataclass_field(repr=False, compare=False)

    def to_filter_spec(self) -> api.FilterSpec:
        """Return the native description with relative dates already resolved."""
        return self._filter

    def needs_owner(self) -> bool:
        """Whether any branch requests lazy owner information."""

        def visit(ast: Expression) -> bool:
            if isinstance(ast, Term):
                return ast.field == "owner"
            if isinstance(ast, Not):
                return visit(ast.item)
            return any(visit(item) for item in ast.items)

        return visit(self.ast)

    def __str__(self) -> str:
        """Return syntax whose parsed expression equals this query."""
        return _canonical(self.ast)


def _group(kind: type[And] | type[Or], items: list[Expression]) -> Expression:
    flattened: list[Expression] = []
    for item in items:
        if isinstance(item, kind):
            flattened.extend(item.items)
        else:
            flattened.append(item)
    return flattened[0] if len(flattened) == 1 else kind(tuple(flattened))


class _Parser:
    def __init__(self, text: str, max_depth: int, si: bool) -> None:
        self.tokens = tokenize(text)
        self.position = 0
        self.max_depth = max_depth
        self.si = si

    @property
    def token(self) -> Token:
        return self.tokens[self.position]

    def take(self) -> Token:
        token = self.token
        self.position += 1
        return token

    def disjunction(self, depth: int) -> Expression:
        items = [self.conjunction(depth)]
        while self.token.kind == "OR":
            self.take()
            items.append(self.conjunction(depth))
        return _group(Or, items)

    def conjunction(self, depth: int) -> Expression:
        items = []
        while self.token.kind not in {"OR", ")", "EOF"}:
            items.append(self.unary(depth))
        if not items:
            raise QueryError(self.token.span, N_("Expected a search term."))
        return _group(And, items)

    def unary(self, depth: int) -> Expression:
        negative = self.token.kind == "-"
        if negative:
            self.take()
        if self.token.kind == "(":
            opening = self.take()
            if depth >= self.max_depth:
                raise QueryError(opening.span, N_("Query nesting exceeds the limit."))
            ast = self.disjunction(depth + 1)
            if self.token.kind != ")":
                raise QueryError(self.token.span, N_("Expected a closing parenthesis."))
            self.take()
        else:
            ast = self.term()
        if negative:
            return ast.item if isinstance(ast, Not) else Not(ast)
        return ast

    def term(self) -> Term:
        # Compiler imports AST types from this module; defer to avoid an import cycle.
        from dafree.query.compile import normalize_term  # noqa: PLC0415

        first = self.take()
        if first.kind not in {"WORD", "VALUE"}:
            raise QueryError(first.span, N_("Expected a search term."))
        if self.token.kind != "OP":
            escaped = "".join("\\" + char if char in "\\*?[]" else char for char in first.value)
            return Term("name", ":", f"*{escaped}*", span=first.span)
        if first.kind != "WORD":
            raise QueryError(first.span, N_("Expected a field name."))
        operator = self.take()
        values: list[Token] = []
        while True:
            if self.token.kind not in {"WORD", "VALUE"}:
                raise QueryError(self.token.span, N_("Expected a field value."))
            values.append(self.take())
            if self.token.kind != ",":
                break
            self.take()
        return normalize_term(
            Term(
                first.value.casefold(),
                operator.value,
                values[0].value if len(values) == 1 else tuple(token.value for token in values),
                span=(first.span[0], values[-1].span[1]),
                field_span=first.span,
                op_span=operator.span,
                value_spans=tuple(token.span for token in values),
            ),
            si=self.si,
        )


def parse(
    text: str, *, si: bool = False, now: datetime | None = None, max_depth: int = 32
) -> Query:
    """Parse and validate, reporting errors at original Python character offsets."""
    # Compile only after this module's immutable AST definitions are initialized.
    from dafree.query.compile import to_filter_spec  # noqa: PLC0415

    if not 1 <= max_depth <= _MAX_DEPTH:
        raise ValueError("max_depth must be between 1 and 32")
    parser = _Parser(text, max_depth, si)
    if parser.token.kind == "EOF":
        return Query(And(()), api.FilterSpec())
    ast = parser.disjunction(0)
    if parser.token.kind != "EOF":
        raise QueryError(parser.token.span, N_("Unexpected token."))
    return Query(ast, to_filter_spec(ast, now=now))
