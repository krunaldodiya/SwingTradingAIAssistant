from datetime import date, timedelta
from types import SimpleNamespace

import broker_participation as p
import delivery_open_projection as opening
import pytest

DAY = date(2026, 12, 18)
NEXT = date(2026, 12, 21)
CODE = "INE001A01010"


def evidence(volume):
    grid = [DAY - timedelta(days=i) for i in reversed(range(20))]
    w = p.planner.engine.study.w
    series = [w.DailyBar(d, 95.0, 95.0, 95.0, 95.0, volume) for d in grid]
    raw = {"A": w.prepare_symbol_series(series)}
    # A future high-volume opening must not change the pre-open budget.
    later = w.DailyBar(NEXT, 900.0, 900.0, 900.0, 900.0, 999999999)
    return (
        {CODE: ("A", "Industry")},
        raw,
        {"A": [*series, later]},
        {"warmup_sessions": list(map(str, grid))},
        None,
    )


def request(action, delta):
    return {
        "symbol": "A",
        "assessment": action,
        "modeled_delta": delta,
        "action_evidence": p.planner.CLEAR,
        "maximum_modeled_open_inr": 98.0 if delta and delta > 0 else None,
    }


@pytest.mark.parametrize(
    ("action", "delta"), [("BUY", 200), ("ADD", 200), ("EXIT", -200), ("TRIM", -200)]
)
@pytest.mark.parametrize("volume", [0, 10400, 50000])
def test_partial_capacity_matches_open_engine(action, delta, volume):
    row = request(action, delta)
    p.attach(evidence(volume), DAY, NEXT, [row], {"A": CODE})
    case = row["participation_scenario"]
    assert row["modeled_delta"] == delta and case["observed_fill"] is None
    price = 98.0 if delta > 0 else 95.0
    assert case["assumed_price_inr"] == price
    orders = ({"A": 200}, {}) if delta < 0 else ({}, {"A": (200, 98.0)})
    engine = SimpleNamespace(fills=[])
    budget = opening.precommitted.LiquidityBudget(lambda *_: volume * 95.0, 0.005)
    opening.execute(NEXT, 0, *orders, {"A": price}, budget, {}, engine)
    filled = engine.fills[0][4] if engine.fills else 0
    assert case["scenario_delta"] == (filled if delta > 0 else -filled)
    assert case["unfilled_in_scenario"] == 200 - filled
    if volume == 10400:
        assert filled == (50 if delta > 0 else 52)


@pytest.mark.parametrize("delta", [None, 0])
def test_no_scenario_without_request(delta):
    row = request("BLOCKED" if delta is None else "UNCHANGED", delta)
    p.attach(None, DAY, NEXT, [row], {})
    assert row["participation_scenario"] is None


@pytest.mark.parametrize(
    "change",
    [
        {"action_evidence": "UNKNOWN"},
        {"assessment": "EXIT"},
        {"modeled_delta": True},
        {"maximum_modeled_open_inr": float("nan")},
    ],
)
def test_unverified_or_conflicting_changes(change):
    row = request("BUY", 5)
    with pytest.raises(ValueError):
        p.attach(evidence(100), DAY, NEXT, [row | change], {"A": CODE})
    with pytest.raises(ValueError):
        p.attach(evidence(100), DAY, NEXT, [row, row], {"A": CODE})
    with pytest.raises((ValueError, KeyError)):
        p.attach(evidence(100), DAY, NEXT, [row], {"A": "other"})


def retained_bars(day, members, raw):
    for series in raw.values():
        series.bars[-1].session = day
    grid = [day - timedelta(days=i) for i in reversed(range(20))]
    volume_bars = {
        s: [
            p.planner.engine.study.w.DailyBar(d, 100.0, 100.0, 100.0, 100.0, 1000)
            for d in grid
        ]
        for s in raw
    }
    return members, raw, volume_bars, {"warmup_sessions": list(map(str, grid))}, None
