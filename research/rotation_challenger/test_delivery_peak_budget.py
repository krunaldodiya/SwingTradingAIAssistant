from types import SimpleNamespace

import pytest
from delivery_peak_budget import equity_total, reduce_buys, verify_marks


def test_peak_threshold():
    orders = {"one": (1, 10), "odd": (5, 20)}
    assert reduce_buys(orders, 88, 100) == orders
    assert reduce_buys(orders, 87.5, 100) == {"odd": (2, 20)}
    assert orders["odd"] == (5, 20)
    assert reduce_buys({}, 80, 100) == {}


def test_four_books():
    states = [{"sleeve": i, "equity": 25, "missing": False} for i in (0, 5, 10, 15)]
    assert equity_total(states) == 100
    states[0]["missing"] = True
    with pytest.raises(ValueError):
        equity_total(states)
    with pytest.raises(ValueError):
        equity_total(states[1:])


@pytest.mark.parametrize("invalid", [float("nan"), float("inf"), -1])
def test_invalid_book_cannot_trigger_sizing(invalid):
    rows = [{"sleeve": i, "equity": 100, "missing": False} for i in (0, 5, 10, 15)]
    rows[-1]["equity"] = invalid
    with pytest.raises(ValueError):
        equity_total(rows)


def test_peak_across_year_end():
    buys = {"a": (10, 100)}
    peak = 100
    results = []
    for equity in [120, 110, 105, 106]:
        peak = max(peak, equity)
        results.append(reduce_buys(buys, equity, peak)["a"][0])
    assert results == [10, 10, 5, 10]


def test_alternate_mark_requires_source_and_balance():
    states = [{"book": {"A": 3}, "cash": 10, "equity": 40, "missing": True}]
    series = {"A": SimpleNamespace(date_to_idx={})}
    marks = {1: {"A": 10}}
    verify_marks(states, 1, series, marks, marks)
    with pytest.raises(ValueError, match="unverified"):
        verify_marks(states, 1, series, marks, {1: {"A": 11}})
    states[0]["equity"] += 0.01
    with pytest.raises(ValueError, match="mismatch"):
        verify_marks(states, 1, series, marks, marks)
