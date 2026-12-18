"""Checks the frozen candidate hook and matched capacity evidence."""

from datetime import date
from types import SimpleNamespace

import delivery_bear_hold as original
import delivery_bear_hold_capacity as study
import delivery_reference_capacity as capacity
import portfolio_research as engine
import pytest


def test_review_uses_exact_frozen_rule_on_native_weights():
    day = date(2023, 1, 2)
    ranking = list("ABCDEFGHIJK")
    weights = dict.fromkeys(ranking[:10], 0.08)
    sectors = {n: n for n in ranking}
    book = {"K": 1}
    regimes = {day: ("bear", 0, 0, -3)}
    changed = []
    args = (engine, {0: ranking}, {day: 0}, regimes, sectors, {})
    review = study.retention_review(True, changed, *args)
    native = engine.daily_chronology_weights(
        regimes[day], book, weights, ranking, sectors, set()
    )
    assert review(day, book, weights) == original.adjust(
        -3, book, ranking, native, sectors, set()
    )
    assert changed == [day]
    guard = study.retention_review(False, changed, *args)
    assert guard(day, book, weights) == native
    assert changed == [day]


def test_closing_queue_uses_only_held_shares_and_verified_close():
    day = date(2026, 12, 14)
    holdings = {"0": {"holdings": {"A": 3, "B": 4}}, "5": {"holdings": {"A": 8}}}
    raw = {
        "A": SimpleNamespace(date_to_idx={day: 0}, bars=[SimpleNamespace(close=11.0)]),
        "B": SimpleNamespace(date_to_idx={}, bars=[]),
    }
    gap = capacity.VerifiedMarks({day: {"B": 12}}, {day: {"B": 12}})
    budget = capacity.AuditedBudget(lambda *_: 0)
    budget.pending_at_cutoff(day, "0", {"A": 1, "B": 4})
    budget.pending_at_cutoff(day, "5", {"A": 8})
    assert study.closing_queue(day, budget, holdings, raw, gap) == {
        "through": str(day),
        "sleeve_orders": 3,
        "distinct_instruments": 2,
        "shares": 13,
        "marked_value_inr": 147,
        "mark_basis_by_instrument": {
            "same_day_eq_close": 1,
            "separately_verified_valuation_only_close": 1,
        },
    }
    with pytest.raises(capacity.UnverifiedMark):
        study.closing_queue(day, budget, holdings, raw, capacity.VerifiedMarks({}, {}))
    budget.pending_at_cutoff(day, "0", {"A": 1})
    with pytest.raises(ValueError, match="deferred sale does not match"):
        study.closing_queue(day, budget, holdings, raw, gap)


def test_annual_balances_count_only_executed_cash_flows():
    days = [date(2025, 12, 31), date(2026, 12, 14)]
    fills = [
        (days[0], "OPEN", "A", "BUY", 2, 20, 1, "0"),
        (days[1], "OPEN", "A", "SELL", 1, 25, 2, "0"),
    ]
    result = study.annual_balances(
        days, [100, 101, 111], fills, {"0": {"cash_inr": 82}}
    )
    assert result == {
        "2025": {
            "through": "2025-12-31",
            "ending_nav_inr": 101,
            "ending_cash_inr": 59,
            "marked_holdings_inr": 42,
        },
        "2026": {
            "through": "2026-12-14",
            "ending_nav_inr": 111,
            "ending_cash_inr": 82,
            "marked_holdings_inr": 29,
        },
    }
    with pytest.raises(ValueError, match="year-end cash does not reconcile"):
        study.annual_balances(days, [100, 101, 111], fills, {"0": {"cash_inr": 106}})


def test_matching_requires_nav_fill_and_full_metrics():
    account = {"nav_sha256": "a", "fills_sha256": "b", "metrics": {"dd": -20}}
    study.match_account(account, account)
    for key in account:
        with pytest.raises(ValueError, match="candidate differs"):
            study.match_account(account, {**account, key: None})
