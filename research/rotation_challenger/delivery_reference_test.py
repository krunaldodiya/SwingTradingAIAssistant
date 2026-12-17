"""Focused audit tests for the frozen delivery participation reference."""

# ruff: noqa: S101

from datetime import date, timedelta
from types import SimpleNamespace

import delivery_reference_diagnostic as diagnostic
import pytest
from precommitted import LiquidityBudget, prior_traded_value


def calendar():
    return [date(2020, 1, 1) + timedelta(days=i) for i in range(23)]


def security(days):
    return SimpleNamespace(
        date_to_idx={day: i for i, day in enumerate(days)},
        bars=[SimpleNamespace(close=10, volume=100) for _ in days],
    )


def source(*records, invalid=()):
    return SimpleNamespace(
        rows=[
            SimpleNamespace(isin=isin, symbol=symbol, series=series, volume=volume)
            for isin, symbol, series, volume in records
        ],
        invalid_keys=frozenset(invalid),
    )


def test_existing_reference_requires_twenty_prior_sessions_and_ten_positive_rows():
    days = calendar()
    series = security(days[11:])
    lookup = prior_traded_value({"X": series}, days)
    assert lookup("X", days[19]) == 0
    assert lookup("X", days[20]) == 0  # Nine positive bars strictly before open.
    assert lookup("X", days[21]) == 500
    budget = LiquidityBudget(lookup, 0.01)
    assert budget.take(days[20], "X", "BUY", 1, 10) == 0
    assert budget.take(days[20], "X", "SELL", 1, 10) == 0


def test_gap_classification_uses_exact_identity_and_disallows_lookahead():
    assert diagnostic.archive_state(None, "I") == "archive_unavailable"
    assert (
        diagnostic.archive_state(source(("J", "ABC", "EQ", 10)), "I")
        == "no_exact_isin_row"
    )
    assert (
        diagnostic.archive_state(source(("I", "ABC", "EQ", 0)), "I") == "zero_volume_eq"
    )
    assert (
        diagnostic.archive_state(source(("I", "ABC", "BE", 10)), "I")
        == "non_eq_series_only"
    )
    assert (
        diagnostic.archive_state(source(("I", "NEW", "EQ", 10)), "I")
        == "positive_eq_outside_replay"
    )
    assert (
        diagnostic.archive_state(source(("I", "ABC", "EQ", 10), invalid={"ABC"}), "I")
        == "archive_identity_quarantined"
    )
    dates = calendar()
    window = diagnostic.prior_window(dates, 20)
    observed = []

    def read_archive(day):
        observed.append(day)
        return None

    facts = diagnostic.window_facts(
        security(dates[12:]),
        window,
        dates[20],
        "I",
        read_archive,
        {dates[20]: {"old": "X"}, dates[21]: {"old": "Z"}},
        "X",
    )
    assert observed == window[:12]
    assert facts == (
        "thin_successor_history_with_documented_transfer",
        8,
        {"archive_unavailable": 12},
    )
    with pytest.raises(ValueError, match="execution or future"):
        diagnostic.window_facts(
            security(dates[12:]), dates[1:21], dates[20], "I", read_archive, {}, "X"
        )


def test_duplicate_sleeve_fills_count_once_per_instrument_day():
    day, next_day = calendar()[:2]
    fills = [
        (day, "OPEN", "X", "SELL", 2, 20, 0.25, "0"),
        (day, "OPEN", "X", "SELL", 2, 20, 0.25, "5"),
        (day, "OPEN", "Y", "BUY", 1, 10, 0.25, "0"),
        (next_day, "OPEN", "X", "BUY", 1, 19, 0.25, "0"),
    ]
    reasons = [
        (day, "X", "SELL", 2, 20, "mark_gap_exit"),
        (day, "X", "SELL", 2, 20, "announced_exit"),
        (day, "Y", "BUY", 1, 10, "sleeve_entry"),
        (next_day, "X", "BUY", 1, 19, "retained_add"),
    ]

    def reference(symbol, execution):
        return 50 if (symbol, execution) == ("X", next_day) else 0

    grouped = diagnostic.missing_fills(fills, reasons, reference)
    result = diagnostic.describe(grouped, lambda key: ("cause", 9, {"gap": 11}))
    assert result["instrument_days_missing"] == 2
    assert result["cause_and_side_by_instrument_day"] == {
        "cause/SELL": 1,
        "cause/BUY": 1,
    }
    assert result["fill_counts_by_reason"] == {
        "SELL:mark_gap_exit": 1,
        "SELL:announced_exit": 1,
        "BUY:sleeve_entry": 1,
    }
    with pytest.raises(ValueError, match="fill reasons differ"):
        diagnostic.missing_fills(fills, reasons[1:], reference)


def test_same_isin_resumption_keeps_archive_gap_reasons_separate():
    dates = calendar()
    window = diagnostic.prior_window(dates, 21)
    observed = {
        d: source(("I", "X", "BE", 9)) if i < 4 else source()
        for i, d in enumerate(window[:12])
    }
    facts = diagnostic.window_facts(
        security([dates[0], *window[12:], dates[21]]),
        window,
        dates[21],
        "I",
        observed.get,
        {},
        "X",
    )
    assert facts == (
        "gaps_after_first_admission",
        8,
        {"non_eq_series_only": 4, "no_exact_isin_row": 8},
    )
