from collections import Counter

import pytest
from delivery_entry_cap import reconcile, size


def test_orders_across_sleeves_include_sales_and_pending_buys_once():
    states = [
        {
            "sleeve": 0,
            "pending": ({}, {"B": (5, 10), "C": (1, 10), "D": (3, 5)}),
            "book": {"B": 2},
        },
        {"sleeve": 5, "pending": ({"A": 4}, {"A": (2, 10)}), "book": {"A": 4}},
    ]
    ids = {"A": 1, "B": 1, "C": 1, "D": 2}
    counts = Counter()
    assert size(states, 0, ids.get, {"A": 10, "B": 10}, 1000, counts) == {
        "B": (2, 10),
        "D": (3, 5),
    }
    assert counts == {"proposals": 3, "partial": 1, "blocked": 1}
    assert states[1]["pending"][0] == {"A": 4}


def test_drift_does_not_trigger_sales_or_credit_unused_cash():
    states = [
        {"sleeve": 5, "book": {"A": 11}, "pending": ({}, {"A": (5, 10), "B": (2, 12)})}
    ]
    assert size(states, 5, str, {"A": 10}, 1000, Counter()) == {"B": (2, 12)}
    with pytest.raises(ValueError, match="unverified"):
        size(states, 5, lambda _: None, {"A": 10}, 1000, Counter())


def test_valuation_only_close_requires_balanced_cash_and_shares():
    states = [{"missing": True, "cash": 150, "book": {"A": 2}, "equity": 350}]
    assert reconcile(states, {"A": 100}) == 350
    with pytest.raises(ValueError, match="mismatch"):
        reconcile(states, {"A": 105})
    with pytest.raises(KeyError):
        reconcile(states, {})
