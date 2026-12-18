import json
from collections import Counter
from types import SimpleNamespace

import delivery_daytime_priority as trial
import pytest
from breadth_buffer_study import buffered_plan
from delivery_costs import DeliveryExecution
from delivery_daytime_priority import bind, paired_plan


def run(balance, span=60, second=99):
    raw = {
        s: SimpleNamespace(
            date_to_idx=dict(zip(range(60), range(60), strict=True)),
            bars=[SimpleNamespace(open=100, close=p, volume=100)] * 60,
        )
        for s, p in (("A", 101), ("B", second))
    }
    planner = DeliveryExecution([], {}).planner(buffered_plan)
    reviews = Counter()
    pending = [range(span)]
    plan = paired_plan(planner, raw, pending, reviews)
    requested = {}
    sells, buys = plan(
        {"C": 2},
        balance,
        {"A": 0.1, "B": 0.1},
        {"A": 100, "B": 100, "C": 100},
        10000,
        0,
        requested=requested,
        whole_shares=True,
        reserve_by_rank=True,
    )
    assert not pending
    assert sells == {"C": 2}
    assert requested == {"A": (10, 103), "B": (10, 103)}
    return list(buys), reviews


def test_switch_only_when_cash_binds():
    names, counts = run(1040)
    assert names == ["B"]
    assert counts["different_reservations"] == 1
    names, counts = run(3000)
    assert names == ["A", "B"]
    assert counts["different_reservations"] == 0


def test_missing_and_equal_scores():
    assert run(1040, 59)[0] == ["A"]
    assert run(1040, second=101)[0] == ["A"]


def test_require_review_consumed():
    state = []
    review = bind(lambda d, b, w: w, {1: [1]}, state)
    review(1, {}, {"A": 0.1})
    with pytest.raises(ValueError, match="unconsumed"):
        review(1, {}, {"A": 0.1})


def test_receipt_fees_and_balances():
    data = json.loads(trial.OUTPUT.read_bytes())
    assert data["runner"] == trial.checksum(trial.Path(trial.__file__))
    assert data["source"] == trial.checksum(trial.study.OUTPUT)
    assert [t["account"]["extra_round_trip_bps"] for t in data["trials"]] == [0, 25]
    for t in data["trials"]:
        c = t["counts"]
        r = t["account"]
        assert (
            0
            < c["different_reservations"]
            <= c["reordered"]
            <= c["reviews"] - c["missing"]
        )
        assert c["reviews"] == r["metrics"]["sessions"] == 2961
        assert r["minimum_sleeve_cash_inr"] >= -0.01
        assert r["metrics"]["held_unpriced_sessions"] == 0
        nav = 1000000
        for year in map(str, range(2015, 2027)):
            end = r["annual_balances"][year]
            nav *= 1 + r["annual"][year]["period_return_pct"] / 100
            assert nav == pytest.approx(end["ending_nav_inr"], abs=0.01)
            assert nav == pytest.approx(
                end["ending_cash_inr"] + end["marked_holdings_inr"], abs=0.01
            )
        assert nav == pytest.approx(r["ending_nav_inr"], abs=0.01)
