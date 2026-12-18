from collections import Counter

import pytest
from delivery_group_cap import grouped


def check(mode, industries):
    stats = Counter()
    states = [
        {"sleeve": 0, "book": {"A": 9}, "pending": ({"A": 9}, {})},
        {"sleeve": 5, "book": {"B": 9}, "pending": ({}, {"B": (1, 10)})},
    ]
    orders = {"C": (9, 10), "A": (1, 10), "D": (5, 10)}
    result = grouped(
        states, 0, str, {"A": 10, "B": 10}, 1000, industries, orders, mode, stats
    )
    return result, stats


def test_weight_counts_other_pending_buy_and_no_credit_for_sale():
    result, stats = check("weight", {"A": "x", "B": "x", "C": "x", "D": "y"})
    assert result == {"C": (6, 10), "D": (5, 10)}
    assert stats["weight_reduced"] == 1 and stats["weight_blocked"] == 1
    assert stats["max_industry_pct"] == 18
    assert stats["count_over"] == 0


def test_count_rejects_third_issuer_but_allows_existing():
    result, stats = check("two", {"A": "x", "B": "x", "C": "x", "D": "y"})
    assert result == {"A": (1, 10), "D": (5, 10)}
    assert stats["count_blocked"] == 1


def test_unknown_sector_not_treated_as_spare_capacity():
    with pytest.raises(ValueError, match="unknown proposal"):
        check("weight", {"A": "x", "B": "x", "D": "y"})


def test_integrated_count_within_same_evening():
    stats = Counter()
    orders = dict.fromkeys("ABC", (1, 100))
    result = grouped(
        [], 0, str, {}, 2000, dict.fromkeys("ABC", "group"), orders, "two", stats
    )
    assert list(result) == ["A", "B"]
    assert stats["count_blocked"] == 1
