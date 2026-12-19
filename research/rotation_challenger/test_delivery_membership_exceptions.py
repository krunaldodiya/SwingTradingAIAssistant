import delivery_membership_exceptions as study
import pytest


def row(day, q, change):
    return {
        "date": day,
        "book": [["0", "X", "A", q, 100]] if q else [],
        "orders": [["0", "X", "A", change, 100, 1]] if change else [],
    }


def test_flat_boundaries_and_partial_exit():
    rows = [
        row("a", 0, -1),
        row("b", 5, 5),
        row("c", 7, 2),
        row("d", 2, -5),
        row("e", 0, -2),
        row("f", 1, 1),
    ]
    rows[3]["orders"][0][4] = 102
    assert study.episode(rows, 3, "X") == {
        "decision": "a",
        "entry": "b",
        "last_buy": "c",
        "buy_days": 2,
        "flat": "e",
        "net_inr": 6,
    }
    with pytest.raises(ValueError, match="incomplete"):
        study.episode(rows, 5, "X")
    with pytest.raises(ValueError, match="unheld"):
        study.episode(rows, 4, "X")


def test_missing_shares_and_fees():
    rows = [row("a", 0, 0), row("b", 5, 5), row("c", 0, -4)]
    with pytest.raises(ValueError, match="inventory"):
        study.episode(rows, 1, "X")
    rows[2] = row("c", 0, -5)
    rows[2]["orders"][0][-1] = -1
    with pytest.raises(ValueError, match="execution"):
        study.episode(rows, 1, "X")
