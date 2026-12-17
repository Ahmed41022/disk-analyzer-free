"""Cron parsing, calendar expansion and preview semantics."""

from datetime import UTC, datetime, timedelta, tzinfo

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from dafree.schedule.cron import CronError, parse_cron


@pytest.mark.parametrize(
    ("expression", "index", "expected"),
    [
        ("* * * * *", 0, set(range(60))),
        ("0 0 1 1 0", 0, {0}),
        ("1,3,5 * * * *", 0, {1, 3, 5}),
        ("1-5/2 * * * *", 0, {1, 3, 5}),
        ("*/15 * * * *", 0, {0, 15, 30, 45}),
        ("*/100 * * * *", 0, {0}),
        ("0 2-8/3 * * *", 1, {2, 5, 8}),
        ("0 0 1,15,31 * *", 2, {1, 15, 31}),
        ("0 0 */10 * *", 2, {1, 11, 21, 31}),
        ("0 0 * JAN,MAR *", 3, {1, 3}),
        ("0 0 * jan-mar/2 *", 3, {1, 3}),
        ("0 0 * * MON-FRI", 4, {1, 2, 3, 4, 5}),
        ("0 0 * * sun,7,0", 4, {0}),
        ("0 0 * * 5-7", 4, {5, 6, 0}),
        ("0 0 * * SUN-SAT/2", 4, {0, 2, 4, 6}),
        ("0 0 * * */2", 4, {0, 2, 4, 6}),
        ("  00\t00  *  JAN  MON  ", 4, {1}),
        ("1,1,2-3,2 * * * *", 0, {1, 2, 3}),
    ],
)
def test_cron_table_valid(expression: str, index: int, expected: set[int]) -> None:
    assert parse_cron(expression).fields[index] == expected


@pytest.mark.parametrize(
    ("expression", "position"),
    [
        ("", 0),
        ("* * *", 5),
        ("* * * * * *", 10),
        ("60 * * * *", 0),
        ("* 24 * * *", 2),
        ("* * 0 * *", 4),
        ("* * 32 * *", 4),
        ("* * * 13 *", 6),
        ("* * * * 8", 8),
        ("* * * * FUNDAY", 8),
        ("* * * MON *", 6),
        ("* * * * FRI-MON", 12),
        ("5-2 * * * *", 2),
        ("*/0 * * * *", 2),
        ("*/-2 * * * *", 2),
        ("1/2 * * * *", 1),
        ("1,,2 * * * *", 2),
        ("1, * * * *", 2),
        (",1 * * * *", 0),
        ("1- * * * *", 2),
        ("*/ * * * *", 2),
        ("1-2-3 * * * *", 2),
        ("* * * * ?", 8),
        ("\u0661 * * * *", 0),
        ("* * * * *\n", 9),
        ("*\r * * * *", 1),
        ("*\u00a0* * * *", 1),
        ("* * * * *;echo", 8),
    ],
)
def test_cron_table_invalid(expression: str, position: int) -> None:
    with pytest.raises(CronError) as error:
        parse_cron(expression)
    assert error.value.position == position


def test_expansion_and_day_matching() -> None:
    assert parse_cron("* * * * *").expand() == [(-1, -1, -1, -1, -1)]
    assert parse_cron("0 3 1,15 JAN MON").expand() == [
        (0, 3, -1, 1, 1),
        (0, 3, 1, 1, -1),
        (0, 3, 15, 1, -1),
    ]
    assert parse_cron("0 3 */15 * MON").expand() == [
        (0, 3, 1, -1, 1),
        (0, 3, 16, -1, 1),
        (0, 3, 31, -1, 1),
    ]
    assert parse_cron("0 3 * * 0,7").expand() == [(0, 3, -1, -1, 0)]
    assert parse_cron("0 3 1-31 JAN MON").expand() == [(0, 3, -1, 1, -1)]
    assert parse_cron("0 3 1 JAN 0-7").expand() == [(0, 3, -1, 1, -1)]
    with pytest.raises(CronError, match="simpler"):
        parse_cron("0-58 0-22 1-30 1-11 0-5").expand(max_entries=100)
    hundred = parse_cron("0-49 0-1 * * *")
    budget = 100
    assert len(hundred.expand(max_entries=budget)) == budget
    with pytest.raises(CronError, match="simpler"):
        hundred.expand(max_entries=budget - 1)
    assert parse_cron("0 3 * * 0,7").expand(max_entries=1) == [(0, 3, -1, -1, 0)]
    after = datetime(2026, 1, 1)
    assert parse_cron("0 0 1 * MON").next_runs(after, 2) == [
        datetime(2026, 1, 5),
        datetime(2026, 1, 12),
    ]
    assert parse_cron("0 0 */15 * MON").next_runs(after, 2) == [
        datetime(2026, 2, 16),
        datetime(2026, 3, 16),
    ]


def test_boundaries_and_impossible_dates() -> None:
    cron = parse_cron("0 0 29 FEB *")
    assert cron.next_runs(datetime(2025, 3, 1), 2) == [
        datetime(2028, 2, 29),
        datetime(2032, 2, 29),
    ]
    assert parse_cron("0 0 30 FEB *").next_runs(datetime(2026, 1, 1), 1) == []
    assert cron.next_runs(datetime(2026, 1, 1), 0) == []
    assert parse_cron("* * * * *").next_runs(datetime(2026, 1, 1, 0, 0, 1), 2) == [
        datetime(2026, 1, 1, 0, 1),
        datetime(2026, 1, 1, 0, 2),
    ]
    assert parse_cron("* * * * *").next_runs(datetime.max, 1) == []


class _TestEastern(tzinfo):
    """Deterministic 2026 US Eastern transitions without a system tz database."""

    def utcoffset(self, dt: datetime | None) -> timedelta:
        if dt is None:
            return timedelta(hours=-5)
        wall = dt.replace(tzinfo=None)
        spring = datetime(2026, 3, 8, 2)
        fall = datetime(2026, 11, 1, 1)
        if spring <= wall < spring + timedelta(hours=1):
            daylight = bool(dt.fold)
        elif fall <= wall < fall + timedelta(hours=1):
            daylight = not dt.fold
        else:
            daylight = spring + timedelta(hours=1) <= wall < fall
        return timedelta(hours=-4 if daylight else -5)

    def dst(self, dt: datetime | None) -> timedelta:
        return self.utcoffset(dt) + timedelta(hours=5)

    def fromutc(self, dt: datetime) -> datetime:
        utc = dt.replace(tzinfo=None)
        spring = datetime(2026, 3, 8, 7)
        fall = datetime(2026, 11, 1, 6)
        daylight = spring <= utc < fall
        fold = int(fall <= utc < fall + timedelta(hours=1))
        return (utc + timedelta(hours=-4 if daylight else -5)).replace(tzinfo=self, fold=fold)


def test_aware_previews_skip_gaps_and_keep_folds() -> None:
    zone = _TestEastern()
    cron = parse_cron("30 2 * * *")
    assert cron.next_runs(datetime(2026, 3, 7, 3, tzinfo=zone), 1) == [
        datetime(2026, 3, 9, 2, 30, tzinfo=zone)
    ]
    folded = parse_cron("0,30 1 * * *").next_runs(datetime(2026, 11, 1, 0, tzinfo=zone), 4)
    assert [value.astimezone(UTC) for value in folded] == [
        datetime(2026, 11, 1, 5, 0, tzinfo=UTC),
        datetime(2026, 11, 1, 5, 30, tzinfo=UTC),
        datetime(2026, 11, 1, 6, 0, tzinfo=UTC),
        datetime(2026, 11, 1, 6, 30, tzinfo=UTC),
    ]
    assert [value.fold for value in folded] == [0, 0, 1, 1]
    assert all(value.tzinfo is zone for value in folded)
    assert parse_cron("30 1 * * *").next_runs(folded[1], 1)[0].astimezone(UTC) == folded[
        3
    ].astimezone(UTC)


# Each token carries its independently specified values and wildcard flag.
_MINUTES = [("*", set(range(60))), ("*/13", {0, 13, 26, 39, 52}), ("3,17", {3, 17})]
_HOURS = [("*", set(range(24))), ("1-7/3", {1, 4, 7}), ("0,23", {0, 23})]
_DOM = [("*", set(range(1, 32))), ("*/5", {1, 6, 11, 16, 21, 26, 31}), ("1,15", {1, 15})]
_DOW = [("*", set(range(7))), ("MON-FRI", {1, 2, 3, 4, 5}), ("0,7,3", {0, 3})]


@settings(
    max_examples=max(50, settings.default.max_examples)
    if settings.get_current_profile_name() == "nightly"
    else 50,
    deadline=None,
)
@given(
    st.sampled_from(_MINUTES),
    st.sampled_from(_HOURS),
    st.sampled_from(_DOM),
    st.sampled_from(_DOW),
    st.datetimes(min_value=datetime(2024, 1, 1), max_value=datetime(2027, 12, 1)),
)
def test_next_runs_match_bruteforce(
    minute: tuple[str, set[int]],
    hour: tuple[str, set[int]],
    dom: tuple[str, set[int]],
    dow: tuple[str, set[int]],
    after: datetime,
) -> None:
    cron = parse_cron(f"{minute[0]} {hour[0]} {dom[0]} * {dow[0]}")
    count = 3
    expected = []
    cursor = after.replace(second=0, microsecond=0) + timedelta(minutes=1)
    end = after + timedelta(days=14)
    while cursor <= end:
        day_match = cursor.day in dom[1]
        week_match = (cursor.weekday() + 1) % 7 in dow[1]
        matches = (
            day_match and week_match
            if dom[0].startswith("*") or dow[0].startswith("*")
            else day_match or week_match
        )
        if cursor.minute in minute[1] and cursor.hour in hour[1] and matches:
            expected.append(cursor)
            if len(expected) == count:
                break
        cursor += timedelta(minutes=1)
    actual = [value for value in cron.next_runs(after, count) if value <= end]
    assert actual == expected
