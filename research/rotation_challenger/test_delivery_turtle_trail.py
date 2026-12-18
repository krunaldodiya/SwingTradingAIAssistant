from collections import Counter
from types import SimpleNamespace

from delivery_turtle_trail import overlay, trail_break


def test_trailing_floor():
    bars = [SimpleNamespace(session=i, low=101, close=102) for i in range(12)]
    series = SimpleNamespace(date_to_idx=dict(enumerate(range(12))), bars=bars)
    bars[0].low = 100
    bars[10].low = 90
    bars[10].close = 100
    assert trail_break(series, range(11)) is False
    bars[10].close = 99
    bars[11].low = 50
    assert trail_break(series, range(11)) is True
    bars[0].low = None
    assert trail_break(series, range(11)) is None
    bars[0].low = 100
    bars[4].session = 5
    assert trail_break(series, range(11)) is None
    assert trail_break(series, range(10)) is None


def test_exit_overrides_topup_and_partial_sale():
    states = [
        {"book": {"A": 5, "B": 3}, "pending": ({"A": 2, "B": 1}, {})},
        {"book": {"A": 3}, "pending": ({}, {"A": (2, 10)})},
        {"book": {}, "pending": ({}, {"A": (1, 10), "C": (2, 5)})},
        {"book": {"A": 4}, "pending": ({"A": 4}, {})},
    ]
    counts = Counter()
    overlay(states, lambda s: True if s == "A" else None, counts)
    assert [s["pending"] for s in states] == [
        ({"A": 5, "B": 1}, {}),
        ({"A": 3}, {}),
        ({}, {"C": (2, 5)}),
        ({"A": 4}, {}),
    ]
    assert counts == {"extra_exits": 2, "cancelled": 2, "breaches": 1, "unavailable": 1}
