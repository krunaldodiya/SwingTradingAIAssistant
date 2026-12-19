import delivery_delay_analysis as a
import pytest


def days(n):
    return [
        {
            "date": str(i),
            "orders": [],
            "book": [["0", "X", "K", 6, 100]],
            "actions": {},
            "transfers": {},
        }
        for i in range(n)
    ]


def test_exit_then_reentry_and_partial():
    rows = days(21)
    rows[4]["book"] = [["0", "X", "K", 5, 101]]
    rows[8]["book"] = [["5", "X", "K", 9, 101]]
    assert a.duration(rows, "0", "X", 6) == ("complete", 4, 8)
    assert a.duration(rows[:6], "0", "X", 6) == ("censored", 4, None)
    rows[2]["transfers"] = {"X": "Y"}
    assert a.duration(rows, "0", "X", 6) == ("transition", None, None)


def test_survival_and_immediate_loss():
    rows = days(21)
    assert a.duration(rows, "0", "X", 6) == ("complete", None, None)
    rows[0]["book"] = []
    assert a.duration(rows, "0", "X", 6) == ("complete", 0, 0)


def test_fees_and_buy_timing():
    rows = days(21)
    rows[0]["orders"] = [["0", "Y", "L", 2, 100, 1], ["5", "Y", "L", 5, 102, 3]]
    rows[4]["orders"] = [["0", "Y", "L", 1, 100, 2], ["0", "Z", "F", -3, 200, 3]]
    assert a.cash(rows, "0") == pytest.approx((303, 597))
    assert a.bought(rows[1:], "0", "Y") == 4
    assert a.bought(rows[1:], "5", "Y") is None


def test_exact_same_names_for_horizons():
    event = {
        "held": {
            "A": {"paths": {"4": ["measured", 100, 105], "20": ["measured", 100, 120]}}
        },
        "removed": {
            "B": {"paths": {"4": ["measured", 100, 106], "20": ["measured", 100, 99]}}
        },
    }
    assert a.returns(event) == pytest.approx((-1, 21))
    event["removed"]["B"]["paths"]["20"] = ["missing", None, None]
    assert a.returns(event) is None
    event["removed"]["B"]["paths"]["20"] = ["measured", 110, 99]
    with pytest.raises(ValueError, match="opening"):
        a.returns(event)


def example():
    rows = days(22)
    for i, r in enumerate(rows):
        r["date"] = f"2021-01-{i + 1:02}"
    paths = {"4": ["measured", 100, 102], "20": ["measured", 100, 104]}
    event = {
        "index": 0,
        "date": rows[0]["date"],
        "phase": "0",
        "held": {"X": {"qty": 6, "before": 6, "price": 100, "paths": paths}},
        "removed": {"Y": {"qty": 7, "price": 100, "paths": paths}},
    }
    return {"events": [event], "rows": rows, "extra": 0}


def test_paired_windows_separate_delayed_purchase_from_control():
    trial = example()
    control = example()["rows"]
    control[1]["orders"] = [["0", "Y", "L", 7, 100, 3]]
    trial["rows"][6]["orders"] = [["0", "Y", "L", 2, 100, 1]]
    result = a.summarize(trial, control, {"changed": 1, "retentions": 1})
    assert result["counts"]["control_bought_at_open"] == 1
    assert result["counts"]["later_bought_4"] == 0
    assert result["counts"]["later_bought_20"] == 1
    assert result["mean_cash_inr_buy_sell"]["control_open"] == [703, 0]
    assert result["mean_cash_inr_buy_sell"]["trial_next20"] == [201, 0]
    assert result["gross_pct"]["decade"]["dates"] == 1
    assert "without_2021" not in result["gross_pct"]


def test_censored_dates_are_not_losses():
    trial = example()
    trial["rows"].pop()
    trial["events"][0]["removed"]["Y"]["paths"]["20"] = ["censored", None, None]
    result = a.summarize(trial, trial["rows"], {"changed": 1, "retentions": 1})
    assert result["counts"]["duration_censored"] == 1
    assert result["counts"]["later_observable_4"] == 1
    assert result["counts"]["later_observable_20"] == 0
    assert not result["gross_pct"]
    assert not result["mean_cash_inr_buy_sell"]


def test_inconsistent_sales_and_duplicates_rejected():
    trial = example()
    e = trial["events"][0]
    e["removed"]["Y"]["qty"] = 5
    with pytest.raises(ValueError, match="excess"):
        a.validate(e, trial["rows"][0])
    e["held"]["X"]["before"] = 7
    with pytest.raises(ValueError, match="holding"):
        a.validate(e, trial["rows"][0])
    trial["events"].append(e)
    with pytest.raises(ValueError, match="coverage"):
        a.summarize(trial, trial["rows"], {"changed": 2, "retentions": 2})


def test_weight_by_opening_notional_within_a_date():
    e = example()["events"][0]
    e["held"]["Z"] = {
        "qty": 1,
        "paths": {"4": ["measured", 200, 220], "20": ["measured", 200, 210]},
    }
    assert a.leg_returns(e)[0] == pytest.approx((6, 4.5))
    assert a.leg_returns(e, weighted=True)[0] == pytest.approx((4, 4.25))


def test_removed_purchase_must_not_fill_in_same_allocation():
    trial = example()
    trial["rows"][1]["orders"] = [["0", "Y", "L", 7, 100, 3]]
    with pytest.raises(ValueError, match="reservation"):
        a.summarize(trial, trial["rows"], {"changed": 1, "retentions": 1})
