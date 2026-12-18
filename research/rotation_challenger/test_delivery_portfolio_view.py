from collections import Counter

import pytest
from delivery_portfolio_view import count_close, view


def sample():
    return [{"sleeve": p, "book": {}, "pending": ({}, {})} for p in (0, 5, 10, 15)]


def test_total_exposure():
    states = sample()
    states[0]["book"] = {"A": 4, "B": 5, "D": 1}
    states[0]["pending"] = ({"A": 4, "B": 5}, {"C": (1, 10), "E": (3, 10)})
    states[1]["book"] = {"A": 3, "C": 6}
    rows = view(states, str)
    assert rows["A"] == {"action": "TRIM", "held": 7, "delta": -4, "if_filled": 3}
    assert rows["C"]["action"] == "ADD" and rows["C"]["if_filled"] == 7
    assert rows["B"]["action"] == "EXIT"
    assert rows["D"]["action"] == "UNCHANGED"
    assert rows["E"]["action"] == "BUY"
    tally = Counter()
    count_close(states, str, tally)
    assert tally["allocation_buy_ADD"] == tally["allocation_exit_TRIM"] == 1


def test_never_net_opposed_or_mixed_identifiers():
    states = sample()
    states[0]["book"] = {"A": 1, "B": 1}
    states[0]["pending"] = ({"A": 1}, {})
    states[1]["pending"] = ({}, {"A": (2, 100), "BB": (1, 100)})
    rows = view(states, lambda s: s[0])
    assert all(row == {"action": "RECONCILE", "delta": None} for row in rows.values())
    with pytest.raises(ValueError):
        view(states[:-1], str)
    with pytest.raises(ValueError):
        view(states, lambda _s: None)
    states[0]["pending"][0]["A"] = 2
    with pytest.raises(ValueError):
        view(states, str)
