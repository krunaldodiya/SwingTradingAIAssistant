import delivery_sideways_gap as gap
import pytest


def row(day, qty, price, nav, orders=(), actions=None):
    return {
        "date": day,
        "book": [[0, "A", "id", qty, price]] if qty else [],
        "orders": list(orders),
        "nav": nav,
        "actions": actions or {},
        "transfers": {},
    }


def test_smaller_sale_then_split():
    p = row("a", 10, 10, 100)
    a = [
        p,
        row("b", 5, 9, 95, [[0, "A", "id", -5, 10, 0]]),
        row("c", 10, 4, 90, actions={"A": 2}),
    ]
    b = [p, row("b", 10, 9, 90), row("c", 20, 4, 80, actions={"A": 2})]
    result = gap.compare(a, b)
    assert result["gross_inr"] == {"fewer_sales": -10}
    b[-1]["nav"] += 0.02
    with pytest.raises(ValueError):
        gap.compare(a, b)


def test_new_then_add_then_close():
    a = [row(d, 0, 0, 100) for d in "abcd"]
    b = [
        a[0],
        row("b", 1, 12, 101, [[0, "A", "id", 1, 10, 1]]),
        row("c", 2, 15, 106, [[0, "A", "id", 1, 13, 0]]),
        row("d", 0, 0, 103, [[0, "A", "id", -2, 14, 1]]),
    ]
    result = gap.compare(a, b)
    assert result["gross_inr"] == {"new_buy": 4, "addition": 1}
    assert result["fees_effect_inr"] == -2
    assert result["gap_pp"] == pytest.approx(3)
    assert gap.compare(b, a)["gap_pp"] == pytest.approx(-3)


def test_changed_identifier_and_quantity_difference():
    a = [row(d, 0, 0, 100) for d in "abc"]
    b = [a[0], row("b", 2, 10, 100, [[0, "A", "id", 2, 10, 0]]), row("c", 2, 9, 98)]
    for r in (a, b):
        r[-1]["transfers"] = {"A": "B"}
    b[-1]["book"][0][1] = "B"
    assert gap.compare(a, b)["gross_inr"] == {"new_buy": -2}
    b[-1]["book"][0][3] = 1
    with pytest.raises(ValueError, match="share mismatch"):
        gap.compare(a, b)


def test_unknown_prior_prevents_new_company_claim():
    p = row("a", 1, 10, 100)
    p["book"][0][2] = None
    a = [p, row("b", 1, 11, 101)]
    b = [p, row("b", 2, 11, 102, [[0, "A", "id", 1, 10, 0]])]
    assert gap.compare(a, b)["gross_inr"] == {"unknown_buy": 1}


def test_matching_convention():
    a = [row(d, 0, 0, 100) for d in "abcd"]
    b = [
        a[0],
        row("b", 1, 12, 102, [[0, "A", "id", 1, 10, 0]]),
        row("c", 2, 15, 107, [[0, "A", "id", 1, 13, 0]]),
        row("d", 1, 10, 101, [[0, "A", "id", -1, 14, 0]]),
    ]
    assert gap.compare(a, b)["gross_inr"] == {"new_buy": 4, "addition": -3}
    assert gap.compare(a, b, gap.newest_first)["gross_inr"] == {
        "new_buy": 0,
        "addition": 1,
    }
