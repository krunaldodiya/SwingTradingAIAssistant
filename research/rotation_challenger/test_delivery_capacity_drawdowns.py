"""Deterministic tests of the matched portfolio attribution."""

from collections import deque
from datetime import date, timedelta
from types import SimpleNamespace

import delivery_capacity_drawdowns as study
import pytest


def test_top_drawdowns_are_separate_high_water_mark_excursions():
    curve = [100, 92, 98, 99, 105, 94, 85, 105, 106, 101, 116, 99, 90]
    assert study.top_episodes(curve) == [(10, 12, None), (4, 6, 7), (0, 1, 4)]
    assert not study.top_episodes([100, 101, 102])


def test_peak_lots_adds_simultaneous_entries_split_and_custody_reconcile():
    days = [date(2024, 1, 1) + timedelta(days=i) for i in range(4)]

    def series(prices):
        return SimpleNamespace(
            date_to_idx={days[i]: j for j, i in enumerate(prices)},
            bars=[SimpleNamespace(close=px) for px in prices.values()],
        )

    raw = {
        "A": series({0: 110, 1: 90}),
        "B": series({1: 50, 3: 40}),
        "C": series({2: 80, 3: 140}),
    }
    panel = raw, (), {}, {}, days
    fills = [
        (days[0], "OPEN", "A", "BUY", 2, 100, 1, "0"),
        (days[0], "OPEN", "A", "BUY", 1, 100, 1, "5"),
        (days[1], "OPEN", "A", "SELL", 2, 90, 1, "0"),
        (days[1], "OPEN", "A", "BUY", 1, 90, 1, "10"),
        (days[1], "OPEN", "B", "BUY", 1, 50, 1, "10"),
        (days[1], "OPEN", "B", "BUY", 1, 50, 1, "15"),
    ]
    factors = {days[2]: {"B": 2}}
    transfers = {days[2]: {"A": "C"}}
    verified = {days[2]: {"B": 20}}

    def issuer(day, symbol):
        if symbol == "C" and day < days[2]:
            return None
        return {"A": "one", "B": "two", "C": "one"}[symbol]

    (result,) = study.reconcile_episodes(
        panel,
        [1000, 1028, 964, 924, 1124],
        fills,
        factors,
        transfers,
        verified,
        verified,
        issuer,
    )
    assert result["peak"] == str(days[0])
    assert result["trough"] == str(days[2])
    assert result["first_recovery"] == str(days[3])
    assert result["nav_change_inr"] == -104
    assert result["by_purchase_cohort"] == {
        "carried_at_peak": {
            "gross_price_and_trade_pnl_inr": -70,
            "paid_fees_inr": 1,
            "net_pnl_inr": -71,
        },
        "new_company": {
            "gross_price_and_trade_pnl_inr": -20,
            "paid_fees_inr": 2,
            "net_pnl_inr": -22,
        },
        "existing_company_add": {
            "gross_price_and_trade_pnl_inr": -10,
            "paid_fees_inr": 1,
            "net_pnl_inr": -11,
        },
        "identity_unresolved": {},
    }
    assert (
        result["by_prior_close_sleeve_overlap"]["multiple_sleeves_at_prior_close"][
            "net_pnl_inr"
        ]
        == -102
    )
    assert result["purchase_counts"]["new_company_first_openings"] == 1
    assert result["purchase_counts"]["new_company"] == 2
    assert result["purchase_counts"]["adds_while_other_sleeve_held"] == 1
    assert result["episode_counters"]["held_custody_legs"] == 2
    assert result["episode_counters"]["held_share_action_legs"] == 2
    assert result["episode_counters"]["verified_valuation_only_sleeve_marks"] == 2
    assert result["peak_multi_sleeve_weight_pct"] == pytest.approx(100 * 330 / 1028)


def test_unknown_held_identity_prevents_claiming_a_new_company():
    episode = study.Episode(0, 2, None)
    classify = study.classify_buy
    today = set()
    assert (
        classify(episode, (False, "symbol"), "0", {}, False, today)
        == "identity_unresolved"
    )
    assert (
        classify(episode, (True, "issuer"), "0", {}, True, today)
        == "identity_unresolved"
    )
    assert (
        classify(episode, (True, "known"), "0", {"known": {"5"}}, True, today)
        == "existing_company_add"
    )
    assert episode.event_counts["identity_unresolved"] == 2


def test_fifo_consumption_does_not_reassign_peak_units_to_late_buys():
    lots = deque([("carried_at_peak", 3), ("existing_company_add", 5)])
    assert list(study.consume_fifo(lots, 5)) == [
        ("carried_at_peak", 3),
        ("existing_company_add", 2),
    ]
    assert list(lots) == [("existing_company_add", 3)]
    with pytest.raises(ValueError, match="exceeds carried FIFO shares"):
        list(study.consume_fifo(lots, 4))
