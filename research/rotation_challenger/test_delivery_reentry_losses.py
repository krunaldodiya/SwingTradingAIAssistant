import delivery_reentry_losses as study
import pytest


def row(nav, orders, book):
    return {
        "nav": nav,
        "orders": [[a, "S", "issuer", q, p, fee] for a, q, p, fee in orders],
        "book": [[a, "S", "issuer", q, p] for a, q, p in book],
    }


def test_loss_after_fees_and_sale_while_held_elsewhere():
    rows = [
        row(99, [(0, 1, 10, 1)], [(0, 1, 10)]),
        row(99, [(0, -1, 11, 1), (5, 1, 11, 0)], [(5, 1, 11)]),
        row(99, [(5, -1, 11, 0)], []),
        row(100, [(0, 1, 10, 0)], [(0, 1, 11)]),
    ]
    daily, trips = study.history(rows, 100)
    assert trips == [(0, 2, "first", -1, 21)]
    assert daily[3]["recent_loss"][:2] == (1, 11)
    assert study.history(rows[:3], 100)[0] == daily[:3]
    rows[2]["nav"] += 0.02
    with pytest.raises(ValueError):
        study.history(rows, 100)


def test_lag_and_anchor():
    assert study.group((1, -1), 21) == "recent_loss"
    assert study.group((1, -1), 22) == "older_loss"
    assert study.group((1, 0), 2) == "recent_other"
    assert study.group(None, 10) == "first"


def test_no_change_before_eligibility():
    a = [{"date": str(i), "orders": [], "nav": 100} for i in range(5)]
    b = [*a[:-1], {**a[4], "orders": [1]}]
    states = [None, None, "calm", "elevated", "calm"]
    flags = {str(i): i == 3 for i in range(5)}
    assert study.boundary(a, b, states, flags)["first_fill"] == "4"
    with pytest.raises(ValueError):
        study.boundary(a, b, states, dict.fromkeys(flags, False))
    with pytest.raises(ValueError):
        study.boundary(a, [{**a[0], "nav": 99}, *b[1:]], states, flags)


def test_single_issuer_repeated_and_open_pnl():
    rows = [
        row(100, [(0, 1, 10, 0)], [(0, 1, 10)]),
        row(99, [(0, -1, 9, 0)], []),
        row(100, [(0, 1, 9, 0)], [(0, 1, 10)]),
        row(97, [(0, -1, 7, 0)], []),
        row(103, [(0, 1, 7, 0)], [(0, 1, 13)]),
    ]
    for i, r in enumerate(rows):
        r["date"] = str(i)
    d, t = study.history(rows, 100)
    result = study.window(rows, d, t, 1, 4)["groups"]["recent_loss"]
    assert result["issuers"] == 1
    assert result["closed_net"] == -2
    assert result["contribution_pp"] == 4
    assert result["ex_top3_pp"] == 0
