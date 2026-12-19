from collections import Counter

import delivery_sideways_buys as trial
import pytest
from breadth_buffer_study import buffered_plan


def test_preserve_reductions_and_holds():
    def plan(book, cash, weights, prices, equity, fee, requested):
        requested["buy"] = (int(weights["buy"] * 100), 12)
        return {"reduce": 2, "exit": 5}, {"buy": requested["buy"]}

    args = (
        {"reduce": 7, "exit": 5, "hold": 5},
        100,
        {"reduce": 0.05, "hold": 0.05, "buy": 0.05},
        {},
        1000,
        0,
    )
    req = {}
    counts = Counter()
    assert trial.replan(plan, counts, args, {"requested": req}) == (
        {"reduce": 2, "exit": 5},
        {"buy": (10, 12)},
    )
    assert req == {"buy": (10, 12)}
    assert counts["changed_reservations"] == 1


def test_detect_lost_reduction():
    def plan(book, cash, weights, prices, equity, fee, requested):
        requested["buy"] = (int(weights["buy"] * 100), 12)
        return ({"reduce": 2} if weights["buy"] == 0.05 else {}), {}

    with pytest.raises(ValueError, match="sale"):
        trial.replan(
            plan, Counter(), ({}, 100, {"buy": 0.05}, {}, 1000, 0), {"requested": {}}
        )


@pytest.mark.parametrize("extra", [0, 25])
def test_actual_planner_preserves_sales_and_rank_when_cash_short(extra):

    execution = trial.base.study.delivery_costs.DeliveryExecution(
        [], {}, extra_bps=extra
    )
    plan = execution.planner(buffered_plan)
    args = (
        {"cut": 90, "stay": 55, "out": 5, "add": 20},
        10400,
        dict.fromkeys(["cut", "stay", "add", "new", "tail"], 0.05),
        dict.fromkeys(["cut", "stay", "out", "add", "new", "tail"], 100),
        100000,
        0,
    )
    opts = {"reserve_by_rank": True, "whole_shares": True, "requested": {}}
    old_sales, old_buys = plan(*args, **opts)
    assert old_sales == {"cut": 40, "out": 5}
    assert set(old_buys) == {"add", "new", "tail"}
    stats = Counter()
    req = {}
    sales, buys = trial.replan(plan, stats, args, {**opts, "requested": req})
    assert sales == old_sales
    assert req == {"add": (80, 103), "new": (100, 103), "tail": (100, 103)}
    assert list(buys) == ["add", "new"]
    assert buys["add"] == (80, 103)
    assert stats["displaced_reservations"] == 1
    assert sum(q * p for q, p in buys.values()) <= args[1]
