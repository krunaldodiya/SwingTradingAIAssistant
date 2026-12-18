from collections import Counter, defaultdict

import pytest
from delivery_fill_bridge import balance, compare, freeze


def test_inventory_and_transfers():
    tally = Counter()
    balance(
        {"A": 3, "B": 5},
        {"C": 6, "B": 3, "D": 1},
        [("B", "SELL", 2), ("D", "BUY", 1)],
        {"A": 2},
        {"A": "C"},
        tally,
    )
    assert tally["unit_adjustments"] == tally["transfers"] == 1
    for orders in ([("A", "SELL", 1)], [("X", "SELL", 2)], []):
        with pytest.raises(ValueError):
            balance({"A": 3}, {}, orders, {"A": 2}, {}, Counter())


def test_snapshot_and_direction():
    source = [{"sleeve": 0, "book": {"A": 4}, "pending": ({"A": 1}, {})}]
    snapshot = freeze(source)
    source[0]["book"].clear()
    source[0]["pending"][0].clear()
    assert snapshot[0]["book"] == {"A": 4}
    assert snapshot[0]["pending"][0] == {"A": 1}
    plan = {
        "a": {"action": "RECONCILE"},
        "b": {"action": "TRIM", "delta": -3},
        "c": {"action": "BUY", "delta": 2},
        "d": {"action": "ADD", "delta": 4},
    }
    actual = defaultdict(
        Counter,
        {"a": Counter(BUY=2, SELL=2), "b": Counter(SELL=1), "c": Counter(BUY=2)},
    )
    stats = Counter()
    compare(plan, actual, {"a": {"buy": 2, "sell": 2}}, stats)
    assert stats == {
        "opposed_both": 1,
        "TRIM_different": 1,
        "BUY_exact": 1,
        "ADD_unfilled": 1,
    }
