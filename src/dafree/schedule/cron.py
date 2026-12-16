"""Five-field cron expressions and local-time previews."""

from __future__ import annotations

import heapq
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from itertools import product
from math import prod

_MONTHS = dict(
    zip(
        ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"],
        range(1, 13),
        strict=True,
    )
)
_DAYS = dict(zip(["SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT"], range(7), strict=True))
_FIELDS: tuple[tuple[int, int, dict[str, int]], ...] = (
    (0, 59, {}),
    (0, 23, {}),
    (1, 31, {}),
    (1, 12, _MONTHS),
    (0, 7, _DAYS),
)
_DAY = timedelta(days=1)
_GREGORIAN_CYCLE_DAYS = 146097
_FIELD_COUNT = 5


def _local_candidates(
    day: date, hours: list[int], minutes: list[int], zone: tzinfo | None
) -> Iterator[datetime]:
    for hour in hours:
        for minute in minutes:
            wall = datetime.combine(day, time(hour, minute))
            if zone is None:
                yield wall
                continue
            seen: set[datetime] = set()
            for fold in (0, 1):
                try:
                    instant = wall.replace(tzinfo=zone, fold=fold).astimezone(UTC)
                    restored = instant.astimezone(zone)
                except (OverflowError, ValueError):
                    continue
                if restored.replace(tzinfo=None) == wall and instant not in seen:
                    seen.add(instant)
                    yield restored


def _drain(
    pending: list[tuple[datetime, datetime]],
    results: list[datetime],
    n: int,
    before: datetime | None,
) -> bool:
    while pending and (before is None or pending[0][0] < before):
        results.append(heapq.heappop(pending)[1])
        if len(results) == n:
            return True
    return False


class CronError(ValueError):
    """An invalid expression, with a zero-based source position."""

    def __init__(self, message: str, position: int) -> None:
        super().__init__(message)
        self.position = position


@dataclass(frozen=True)
class CronSet:
    """Parsed field values, including the day matching mode."""

    fields: tuple[frozenset[int], ...]
    day_star: bool
    weekday_star: bool

    def _matches_date(self, day: date) -> bool:
        if day.month not in self.fields[3]:
            return False
        dom = day.day in self.fields[2]
        dow = (day.weekday() + 1) % 7 in self.fields[4]
        return (dom and dow) if self.day_star or self.weekday_star else (dom or dow)

    def _matching_days(self, start: date) -> Iterator[date]:
        day = start
        without_match = 0
        while True:
            if self._matches_date(day):
                yield day
                without_match = 0
            else:
                without_match += 1
            if day == date.max or without_match >= _GREGORIAN_CYCLE_DAYS:
                return
            day += _DAY

    def expand(self, *, max_entries: int | None = None) -> list[tuple[int, int, int, int, int]]:
        """Expand to calendar entries, using -1 for an unrestricted field.

        A caller may set a limit to reject large expansions before allocating them.
        """
        values: list[list[int]] = []
        for field, size in zip(self.fields, (60, 24, 31, 12, 7), strict=True):
            values.append([-1] if len(field) == size else sorted(field))
        branches = [values]
        if not self.day_star and not self.weekday_star:
            if values[2] == [-1] or values[4] == [-1]:
                branches = [[*values[:2], [-1], values[3], [-1]]]
            else:
                branches = [
                    [*values[:4], [-1]],
                    [*values[:2], [-1], *values[3:]],
                ]
        count = sum(prod(len(field) for field in branch) for branch in branches)
        if max_entries is not None and count > max_entries:
            raise CronError("Schedule is too complex. Use a simpler expression.", 0)
        entries: set[tuple[int, int, int, int, int]] = set()
        for branch in branches:
            for minute, hour, dom, month, dow in product(*branch):
                entries.add((minute, hour, dom, month, dow))
        return sorted(entries)

    def next_runs(self, after: datetime, n: int) -> list[datetime]:
        """Return occurrences strictly after the given instant or naive wall time.

        Aware times are round-tripped through UTC to reject gaps and retain both
        occurrences of a fold. The result uses the input timezone.
        """
        if n <= 0:
            return []
        zone = after.tzinfo if after.utcoffset() is not None else None
        after_utc = after.astimezone(UTC) if zone is not None else None
        start = after.date()
        if zone is not None and start > date.min:
            start -= _DAY
        results: list[datetime] = []
        pending: list[tuple[datetime, datetime]] = []
        minutes, hours = sorted(self.fields[0]), sorted(self.fields[1])
        for day in self._matching_days(start):
            if zone is not None and day > date.min:
                # UTC offsets are strictly less than 24 hours. Hold candidates
                # until no later local date can precede them in UTC.
                lower_bound = datetime.combine(day, time.min, UTC) - _DAY
                if _drain(pending, results, n, lower_bound):
                    return results
            for candidate in _local_candidates(day, hours, minutes, zone):
                if after_utc is None:
                    if candidate <= after.replace(tzinfo=None):
                        continue
                    results.append(candidate)
                    if len(results) == n:
                        return results
                else:
                    instant = candidate.astimezone(UTC)
                    if instant > after_utc:
                        heapq.heappush(pending, (instant, candidate))
        _drain(pending, results, n, None)
        return results


def _number(token: str, position: int, low: int, high: int, names: dict[str, int]) -> int:
    if token.isascii() and token.upper() in names:
        return names[token.upper()]
    if not token or not re.fullmatch(r"[0-9]+", token):
        raise CronError("Expected a number or name.", position)
    try:
        value = int(token)
    except ValueError:
        raise CronError("Number is out of range.", position) from None
    if not low <= value <= high:
        raise CronError(f"Expected a value from {low} to {high}.", position)
    return value


def _field(token: str, position: int, low: int, high: int, names: dict[str, int]) -> frozenset[int]:
    values: set[int] = set()
    offset = position
    for part in token.split(","):
        if not part:
            raise CronError("Expected a field value.", offset)
        base, slash, step_text = part.partition("/")
        step = 1
        if slash:
            step = _number(step_text, offset + len(base) + 1, 1, 2**63 - 1, {})
            if base != "*" and "-" not in base:
                raise CronError("A step requires a wildcard or range.", offset + len(base))
        if base == "*":
            start, end = low, high
        elif "-" in base:
            first, _, last = base.partition("-")
            start = _number(first, offset, low, high, names)
            end = _number(last, offset + len(first) + 1, low, high, names)
            if end < start:
                raise CronError("Range end precedes its start.", offset + len(first) + 1)
        else:
            start = end = _number(base, offset, low, high, names)
        values.update(range(start, end + 1, step))
        offset += len(part) + 1
    return frozenset(values)


def parse_cron(text: str) -> CronSet:
    """Parse a five-field cron expression. Spaces and tabs separate fields."""
    for position, char in enumerate(text):
        if char.isspace() and char not in " \t":
            raise CronError("Only spaces and tabs may separate fields.", position)
    tokens = list(re.finditer(r"[^ \t]+", text))
    if len(tokens) != _FIELD_COUNT:
        position = tokens[_FIELD_COUNT].start() if len(tokens) > _FIELD_COUNT else len(text)
        raise CronError("Expected five cron fields.", position)
    fields = []
    for token, (low, high, names) in zip(tokens, _FIELDS, strict=True):
        fields.append(_field(token.group(), token.start(), low, high, names))
    fields[4] = frozenset(value % 7 for value in fields[4])
    return CronSet(
        tuple(fields), tokens[2].group().startswith("*"), tokens[4].group().startswith("*")
    )
