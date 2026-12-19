from collections import Counter

import pytest
from delivery_portfolio_view import count_close, exposure, view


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


def test_allocation_overlap_and_cash_denominator():
    states = sample()
    states[0]["book"] = {"A": 20, "B": 15}
    states[1]["book"] = {"A": 30}
    states[0]["pending"] = ({"B": 5}, {"A": (10, 103)})
    books = {
        str(s["sleeve"]): {"cash": (2000 if i == 0 else 0), "book": s["book"]}
        for i, s in enumerate(states)
    }
    rows = view(states, lambda s: s)
    weights = exposure(rows, books, {"A": 100, "B": 200})
    assert weights["A"] == {
        "starting_equity_inr": 10000,
        "starting_cash_inr": 2000,
        "held_pct": 50,
        "change_pct_points": 10,
        "if_filled_pct": 60,
        "if_filled_shares": 60,
    }
    assert weights["B"]["change_pct_points"] == -10
    assert weights["B"]["if_filled_pct"] == 20
    rows["A"] = {"delta": None}
    assert exposure(rows, books, {"A": 100, "B": 200})["A"] is None
    with pytest.raises(ValueError, match="valuation"):
        exposure(rows, books, {"B": 200})
