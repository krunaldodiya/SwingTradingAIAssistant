import json
from collections import Counter

import delivery_add_buffer as trial
import pytest
from breadth_buffer_study import buffered_plan
from delivery_add_buffer import guarded
from delivery_costs import DeliveryExecution


def plan(book, weights, cash=10000, extra=0):
    counts = Counter()
    execution = DeliveryExecution([], {}, extra_bps=extra)
    order = execution.planner(guarded(buffered_plan, counts))
    prices = dict.fromkeys(book.keys() | weights.keys(), 10)
    requested = {}
    sell, buy = order(
        book,
        cash,
        weights,
        prices,
        10000,
        0,
        whole_shares=True,
        reserve_by_rank=True,
        requested=requested,
    )
    return sell, buy, requested, counts


@pytest.mark.parametrize(
    "shares,skipped,qty",
    [(81, 0, 0), (80, 1, 0), (75, 1, 0), (71, 1, 0), (70, 0, 30), (69, 0, 31)],
)
def test_add_threshold(shares, skipped, qty):
    _, buys, req, counts = plan({"A": shares}, {"A": 0.1})
    assert counts["filtered_requests"] == skipped
    assert buys.get("A", (0,))[0] == qty
    assert req.get("A", (0,))[0] == qty


def test_trims_and_exits():
    sells, buys, _, counts = plan({"A": 125, "B": 25, "C": 119}, {"A": 0.1, "C": 0.1})
    assert sells == {"A": 25, "B": 25}
    assert not counts and not buys


@pytest.mark.parametrize("extra", [0, 25])
def test_cash_available_to_lower_ranked_new_entry(extra):
    _, buys, requested, counts = plan(
        {"A": 75}, {"A": 0.1, "B": 0.025}, cash=270, extra=extra
    )
    assert buys == requested == {"B": (25, 10.3)}
    assert counts["requested_shares"] == 25


def test_receipts_and_annual_compounding():
    data = json.loads(trial.OUTPUT.read_bytes())
    assert data["runner"] == trial.checksum(trial.Path(trial.__file__))
    assert data["source"] == trial.checksum(trial.study.OUTPUT)
    assert [t["account"]["extra_round_trip_bps"] for t in data["trials"]] == [0, 25]
    for t in data["trials"]:
        r = t["account"]
        assert r["status"] == "VERIFIED" and t["counts"]["filtered_requests"] > 0
        assert r["metrics"]["sessions"] == 2961
        assert r["metrics"]["held_unpriced_sessions"] == 0
        assert r["minimum_sleeve_cash_inr"] >= -0.01
        nav = 1_000_000
        for year in range(2015, 2027):
            cash = r["annual_balances"][str(year)]
            period = r["annual"][str(year)]
            assert cash["through"] == period["last"]
            nav *= 1 + period["period_return_pct"] / 100
            assert nav == pytest.approx(cash["ending_nav_inr"], abs=0.01)
            assert nav == pytest.approx(
                cash["ending_cash_inr"] + cash["marked_holdings_inr"], abs=0.01
            )
        assert nav == pytest.approx(r["ending_nav_inr"], abs=0.01)
