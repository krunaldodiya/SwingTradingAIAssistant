"""Synthetic dated calendar evidence for the daily Rank-First portfolio."""

from datetime import UTC, date, datetime, timedelta

import portfolio_research as research
import pytest

FRIDAY = date(2026, 12, 18)
SATURDAY = FRIDAY + timedelta(days=1)
MONDAY = FRIDAY + timedelta(days=3)
STAMP = datetime(2026, 12, 21, 2, tzinfo=UTC)
SEED = {"session": str(FRIDAY)}


def test_closed_dates_never_advance_the_daily_review_cycle(tmp_path):
    sessions = [FRIDAY, *(MONDAY + timedelta(days=i) for i in range(4))]
    calendar = [(STAMP, "a", FRIDAY, sessions[-1], set(sessions))]
    for index, (day, sleeve) in enumerate(
        zip(sessions, (0, 5, 10, 15, 0), strict=True)
    ):
        assert research.paper_daily_phase(calendar, day, SEED) == (
            index,
            sleeve,
            sessions[: index + 1],
        )
        if index:
            assert research.paper_calendar_pair(
                tmp_path, day, morning=True, calendar=calendar
            ) == (sessions[index - 1], day)


@pytest.mark.parametrize("conflict", [False, True])
def test_missing_or_disputed_weekend_stops_both_readers(tmp_path, conflict):
    calendar = [
        (STAMP, "a", FRIDAY, FRIDAY, {FRIDAY}),
        (STAMP, "b", MONDAY, MONDAY, {MONDAY}),
    ]
    if conflict:
        calendar.extend(
            [
                (STAMP, "c", FRIDAY, MONDAY, {FRIDAY, MONDAY}),
                (STAMP, "d", SATURDAY, SATURDAY, {SATURDAY}),
            ]
        )
    with pytest.raises(ValueError, match="phase lacks verified"):
        research.paper_daily_phase(calendar, MONDAY, SEED)
    with pytest.raises(ValueError, match="adjacent paper session"):
        research.paper_calendar_pair(tmp_path, MONDAY, morning=True, calendar=calendar)


def test_confirmed_special_session_cannot_be_skipped(tmp_path):
    calendar = [
        (STAMP - timedelta(minutes=1), "a", FRIDAY, MONDAY, {FRIDAY, MONDAY}),
        (STAMP, "b", SATURDAY, SATURDAY, {SATURDAY}),
    ]
    assert research.paper_daily_phase(calendar, MONDAY, SEED) == (
        2,
        10,
        [FRIDAY, SATURDAY, MONDAY],
    )
    assert research.paper_calendar_pair(
        tmp_path, MONDAY, morning=True, calendar=calendar
    ) == (SATURDAY, MONDAY)
