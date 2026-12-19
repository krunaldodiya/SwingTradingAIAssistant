import delivery_daily_declines as study
import pytest


def test_carry_adjusts_split_transfer_and_partial_sale_excludes_buys():
    prior = [
        ["0", "A", "old", 5, 100],
        ["5", "A", "old", 1, 100],
        ["0", "B", "b", 1, 30],
    ]
    current = {
        "actions": {"A": 2},
        "transfers": {"A": "C"},
        "orders": [
            ["0", "A", "old", -4, 51, 1],
            ["5", "A", "old", 3, 51, 1],
            ["0", "B", "b", -1, 31, 1],
            ["5", "X", "x", 2, 100, 1],
        ],
        "book": [
            ["0", "C", "new", 6, 49],
            ["5", "C", "new", 5, 49],
            ["5", "X", "x", 2, 90],
        ],
    }
    assert study.lots(prior, current) == [("new", 294, 300), ("new", 98, 100)]
    current["book"][0][3] += 1
    with pytest.raises(ValueError):
        study.lots(prior, current)


def test_prior_flags_ignore_later_closes_and_repeat_days():
    rows = [
        {
            "date": str(i),
            "actions": {},
            "transfers": {},
            "orders": [],
            "book": [["0", s, s, 1, p] for s in "ABC"],
            "nav": 10000 + 3 * p,
        }
        for i, p in enumerate([50, 49, 48, 50, 45])
    ]
    rows[0]["orders"] = [["0", s, s, 1, 50, 1] for s in "ABC"]
    labels = dict.fromkeys([r["date"] for r in rows], "bear")
    flags = study.events(rows, labels)
    assert flags == study.events(rows[:4], labels) + [flags[-1]]
    assert [i for i, e in enumerate(flags) if e["trigger"]] == [1, 4]


def test_random_dates_preserve_warning_frequency():
    assert study.chance(10, 2, 0) == 0
    assert study.chance(10, 2, 1) == pytest.approx(0.2)
    assert study.chance(10, 2, 2) == pytest.approx(1 - 28 / 45)
    assert study.chance(10, 10, 1) == 1


def test_no_credit_for_signal_on_day_before_crossing():
    nav = [100, 100, 100, 95, 94, 94, 94, 94]
    dates = [f"2019-01-0{i + 1}" for i in range(len(nav))]
    records = [{"trigger": i == 2, "flag": False} for i in range(len(nav))]
    result = study.expected(records, dates, nav, 2019, 2019, 3)
    assert result["observed"] == 0
    assert result["expected"] == pytest.approx(0.5)
