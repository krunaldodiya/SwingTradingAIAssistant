import delivery_loss_patterns as p
import pytest


def test_only_prior_closes_and_flat_breaks_run():
    days = [f"2015-01-0{i}" for i in range(1, 7)]
    nav = [100, 98, 97, 96, 96, 90]
    rows = [{"date": d, "nav": v} for d, v in zip(days, nav, strict=True)]
    labels = dict.fromkeys(days, "bear")
    labels[days[4]] = "rally"
    signals = p.signals(rows, labels)
    assert "down3" in signals[days[4]] and "bear" in signals[days[4]]
    assert "down3" not in signals[days[5]]
    rows[4]["nav"] = 105
    assert p.signals(rows, labels)[days[4]] == signals[days[4]]
    with pytest.raises(ValueError):
        p.signals(rows[::-1], labels)


def test_only_mixed_months_and_avoided_winners_count():
    trades = [
        ("2019-01", {"bear"}, -2),
        ("2019-01", {"bear"}, 3),
        ("2019-01", set(), 4),
        ("2019-02", {"bear"}, -9),
    ]
    r = p.compare(trades, "bear")
    assert r["matched_months"] == 1
    assert r["matched_gap_pp"] == -3.5
    assert r["flagged"]["wins"] == 1
    assert r["flagged"]["losses"] == 2
    assert r["flagged"]["gross_wins_pp"] == 3
    assert p.compare(trades, "missing")["matched_gap_pp"] is None


def test_exit_month_and_mark_change():
    rows = [
        {"date": "2015-01-31", "nav": 999990},
        {"date": "2015-02-02", "nav": 999980},
    ]
    trips = [{"entry": "2015-01-31", "exit": "2015-02-02", "net_pnl": 20}]
    a, b = p.months(rows, trips)
    assert a["closed"] == 0 and b["closed"] == 1
    assert b["residual_inr"] == -30 and b["loss_run"] == 2
    with pytest.raises(ValueError):
        p.months(rows[:1], trips)


def test_opening_lots_split_transfer_and_partial_sale():
    START = p.START
    rows = [
        {
            "date": "2015-01-31",
            "nav": START,
            "orders": [[0, "A", "x", 10, 10, 0]],
            "book": [[0, "A", "x", 10, 10]],
            "actions": {},
            "transfers": {},
        },
        {
            "date": "2015-02-01",
            "nav": START + 20,
            "orders": [],
            "book": [[0, "B", "x", 20, 6]],
            "actions": {"A": 2},
            "transfers": {"A": "B"},
        },
        {
            "date": "2015-02-02",
            "nav": START + 17,
            "orders": [[0, "B", "x", -10, 7, 2], [5, "B", "x", 10, 5, 1]],
            "book": [[0, "B", "x", 10, 5], [5, "B", "x", 10, 5]],
            "actions": {},
            "transfers": {},
        },
    ]
    assert p.carried(rows)["2015-02"] == 18
    rows[-1]["nav"] += 1
    with pytest.raises(ValueError):
        p.carried(rows)


def test_month_flag_excludes_current_month():
    rows = [
        {"date": d, "nav": v}
        for d, v in zip(
            ["2019-01-31", "2019-02-01", "2019-02-28", "2019-03-01"],
            [999990, 1001000, 1000300, 990000],
            strict=True,
        )
    ]
    history = p.signals(rows, {r["date"]: "rally" for r in rows})
    assert "prior_negative_month" in history["2019-02-28"]
    assert "prior_negative_month" not in history["2019-03-01"]
