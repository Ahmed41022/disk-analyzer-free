"""Translate validated query expressions into native FilterSpec values."""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import datetime
from decimal import Decimal, InvalidOperation

from dafree import api
from dafree.api.errors import QueryError
from dafree.i18n import N_
from dafree.query.parser import And, Expression, Not, Or, Term

_COMPARISONS = {
    "<": api.CmpOp.LT,
    "<=": api.CmpOp.LE,
    "=": api.CmpOp.EQ,
    ":": api.CmpOp.EQ,
    ">=": api.CmpOp.GE,
    ">": api.CmpOp.GT,
}
_REVERSE = {
    api.CmpOp.LT: api.CmpOp.GT,
    api.CmpOp.LE: api.CmpOp.GE,
    api.CmpOp.EQ: api.CmpOp.EQ,
    api.CmpOp.GE: api.CmpOp.LE,
    api.CmpOp.GT: api.CmpOp.LT,
}
_KINDS = {
    "size": api.FilterKind.SIZE,
    "alloc": api.FilterKind.ALLOC,
    "files": api.FilterKind.FILES,
    "ext": api.FilterKind.EXT,
    "name": api.FilterKind.NAME_GLOB,
    "path": api.FilterKind.PATH_GLOB,
    "owner": api.FilterKind.OWNER,
    "regex": api.FilterKind.REGEX,
    "type": api.FilterKind.TYPE,
    "flag": api.FilterKind.FLAG,
}
_TIMES = {
    "modified": api.TimeField.MODIFIED,
    "created": api.TimeField.CREATED,
    "accessed": api.TimeField.ACCESSED,
}
_FLAGS = {name.lower(): int(flag) for name, flag in api.NodeFlags.__members__.items()}
_FLAGS["hardlink"] = int(api.NodeFlags.HARDLINK_DUP)
_DAY_SECONDS = 86_400
_DAYS = {"d": 1, "w": 7, "m": 30, "y": 365}
_UINT64_LIMIT = 1 << 64
_MAX_INTEGER_DIGITS = 20
_MAX_DEPTH = 32


def _values(term: Term) -> tuple[str, ...]:
    return (term.value,) if isinstance(term.value, str) else term.value


def normalize_term(term: Term, *, si: bool = False) -> Term:
    """Normalize numeric units to bytes so canonical syntax retains SI semantics."""
    if term.field not in _KINDS and term.field not in _TIMES:
        raise QueryError(
            term.field_span, N_("Unknown query field: {field}."), args={"field": term.field}
        )
    if term.op not in _COMPARISONS:
        raise QueryError(term.span, N_("Unknown comparison operator."))
    if term.field not in {"size", "alloc"}:
        return term
    result = []
    style = api.UnitStyle(api.UnitSystem.SI if si else api.UnitSystem.TRADITIONAL)
    for index, value in enumerate(_values(term)):
        span = term.value_span(index)
        if not re.fullmatch(r"(?:[0-9]+(?:\.[0-9]+)?)(?:B|[KMGT]i?B)?", value, re.IGNORECASE):
            raise QueryError(span, N_("Expected a nonnegative size and unit."))
        try:
            result.append(f"{api.parse_size(value, style)}B")
        except (ValueError, IndexError) as error:
            raise QueryError(span, N_("Size is outside the supported range.")) from error
    return replace(term, value=result[0] if len(result) == 1 else tuple(result))


def _time(value: str, operator: str, now: datetime, span: tuple[int, int]) -> tuple[int, api.CmpOp]:
    op = _COMPARISONS[operator]
    duration = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)([dwmy])", value, re.IGNORECASE)
    try:
        if duration:
            # Decimal avoids introducing rounding error at exact age boundaries.
            seconds = Decimal(duration[1]) * _DAYS[duration[2].lower()] * _DAY_SECONDS
            instant = int(Decimal(str(now.timestamp())) - seconds)
            op = _REVERSE[op]
        elif re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            instant = int(datetime.strptime(value, "%Y-%m-%d").astimezone().timestamp())
        else:
            raise ValueError("not a duration or date")
        if not 0 <= instant < _UINT64_LIMIT:
            raise ValueError("timestamp out of range")
    except (ValueError, OverflowError, OSError, InvalidOperation) as error:
        raise QueryError(span, N_("Expected a supported duration or local date.")) from error
    return instant, op


def _leaf(term: Term, index: int, value: str, now: datetime) -> api.FilterSpec:
    span = term.value_span(index)
    if term.field in _TIMES:
        instant, op = _time(value, term.op, now, span)
        return api.FilterSpec(
            kind=api.FilterKind.TIME, time_field=_TIMES[term.field], cmp=api.Cmp64(op, instant)
        )
    kind = _KINDS[term.field]
    if kind in {api.FilterKind.SIZE, api.FilterKind.ALLOC, api.FilterKind.FILES}:
        digits = value.removesuffix("B") if term.field != "files" else value
        if not digits.isascii() or not digits.isdecimal():
            raise QueryError(span, N_("Expected a nonnegative integer."))
        digits = digits.lstrip("0") or "0"
        if len(digits) > _MAX_INTEGER_DIGITS or (number := int(digits)) >= _UINT64_LIMIT:
            raise QueryError(span, N_("Integer is outside the supported range."))
        return api.FilterSpec(kind=kind, cmp=api.Cmp64(_COMPARISONS[term.op], number))
    if term.op not in {":", "="}:
        raise QueryError(term.op_span, N_("This field supports only ':' or '='."))
    if kind == api.FilterKind.TYPE:
        if value.casefold() not in {"file", "dir"}:
            raise QueryError(span, N_("Expected type 'file' or 'dir'."))
        return api.FilterSpec(kind=kind, type_dir=value.casefold() == "dir")
    if kind == api.FilterKind.FLAG:
        flag = _FLAGS.get(value.casefold())
        if flag is None:
            raise QueryError(span, N_("Unknown file flag: {flag}."), args={"flag": value})
        return api.FilterSpec(kind=kind, flag=flag)
    try:
        if kind == api.FilterKind.REGEX:
            api.validate_regex(value)
            return api.FilterSpec(kind=kind, regex=value)
        api.validate_glob(value)
    except (ValueError, api.ExcludeError) as error:
        message = (
            N_("Invalid regular expression: {detail}.")
            if kind == api.FilterKind.REGEX
            else N_("Invalid glob: {detail}.")
        )
        raise QueryError(span, message, args={"detail": str(error)}) from error
    return api.FilterSpec(kind=kind, values=(value,))


def to_filter_spec(ast: Expression, *, now: datetime | None = None) -> api.FilterSpec:
    """Compile an AST; relative ages use one captured clock for the entire expression."""
    instant = now if now is not None else datetime.now().astimezone()

    def visit(expr: Expression, depth: int) -> api.FilterSpec:
        if depth >= _MAX_DEPTH:
            span = expr.span if isinstance(expr, Term) else (0, 0)
            raise QueryError(span, N_("Filter expression exceeds 32 levels."))
        if isinstance(expr, Not):
            return api.FilterSpec(kind=api.FilterKind.NOT, children=(visit(expr.item, depth + 1),))
        if isinstance(expr, (And, Or)):
            kind = api.FilterKind.AND if isinstance(expr, And) else api.FilterKind.OR
            return api.FilterSpec(
                kind=kind, children=tuple(visit(item, depth + 1) for item in expr.items)
            )
        term = normalize_term(expr)
        children = tuple(
            _leaf(term, index, value, instant) for index, value in enumerate(_values(term))
        )
        if len(children) == 1:
            return children[0]
        if depth + 1 >= _MAX_DEPTH:
            raise QueryError(term.span, N_("Filter expression exceeds 32 levels."))
        return api.FilterSpec(kind=api.FilterKind.OR, children=children)

    return visit(ast, 0)
