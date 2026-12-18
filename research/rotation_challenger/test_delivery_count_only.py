from collections import Counter

import pytest
from delivery_count_only import screen


@pytest.mark.parametrize(("other", "room"), [(0, 1), (2, 0)])
def test_pending_sale_never_frees_a_slot(other, room):
    states = [
        {"sleeve": 0, "book": {"A": 2, "B": 3}, "pending": ({"A": 2}, {})},
        {"sleeve": 10, "book": {"A": other}, "pending": ({}, {})},
    ]
    counts = Counter()
    orders = {"C": (1, 100), "B": (1, 90)}
    assert screen(states, 0, str, dict.fromkeys("ABC", "x"), orders, counts) == {
        "B": (1, 90)
    }
    assert counts["new_blocked"] == 1 and counts["pending_exit_room"] == room
    assert counts["addition"] == 1 and not counts["addition_blocked"]


def test_distinct_issuer_and_same_day_commitments():
    ids = {"A": 1, "B": 1, "C": 2, "D": 3}
    states = [
        {"sleeve": 0, "book": {"A": 1}, "pending": ({}, {})},
        {"sleeve": 5, "book": {}, "pending": ({}, {"C": (1, 100)})},
    ]
    counts = Counter()
    assert screen(
        states,
        0,
        ids.get,
        dict.fromkeys(ids, "x"),
        {"B": (2, 75), "D": (1, 99)},
        counts,
    ) == {"B": (2, 75)}
    assert counts["new_blocked"] == counts["affected_days"] == 1
    assert counts["addition"] == 1


def test_unclassified_company_cannot_be_added():
    with pytest.raises(ValueError, match="unknown candidate"):
        screen([], 0, str, {}, {"A": (1, 10)}, Counter())
