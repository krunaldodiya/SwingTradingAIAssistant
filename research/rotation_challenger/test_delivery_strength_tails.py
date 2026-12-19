import delivery_strength_tails as tails
import pytest


def test_equal_month_weights_and_two_sided_stress():
    rows = [
        ("2019-01", "2019-02", [5, -3], [1]),
        ("2019-03", "2019-04", [2], [-1, 1, 1]),
    ]
    report = tails.summarize(rows)
    assert report["gap_pp"] == 1
    assert report["gain_pp"] == 2
    assert report["loss_pp"] == -1
    assert report["top_1"]["both_pp"] == -1
    assert report["top_1"]["strong_only_pp"] == -1.5
    assert report["top_1"]["symmetric_pp"] == 0
    assert report["top_5"]["both_pp"] == -1


def test_omitted_year_excludes_both_boundaries():
    rows = [
        ("2019-12", "2020-01", [5], [1]),
        ("2020-12", "2021-02", [4], [2]),
        ("2021-02", "2021-03", [1], [2]),
    ]
    assert tails.without(rows, 2020) == {"months": 1, "gap_pp": -1}
    assert tails.without(rows[:2], 2020) == {"months": 0}


def test_future_exclusions_do_not_move_the_median():
    positions = {
        "a": [10, -0.3, "event", None, None],
        "b": [10, -0.1, "ok", 100, 110],
        "c": [5, 0.1, "ok", 200, 220],
        "d": [5, 0.2, "ok", 200, 180],
    }
    strong, weak = tails.contributions(positions, 0)
    assert len(weak) == 1 and len(strong) == 2
    assert weak[0] == pytest.approx(10, abs=0.1)
    assert strong[0] == pytest.approx(5, abs=0.1)


def test_changed_monthly_or_group_result_fails():
    record = {
        "day": "2019-01-31",
        "end": "2019-03-01",
        "strong": {"return_pct": 5},
        "weak": {"return_pct": 1},
    }
    with pytest.raises(ValueError):
        tails.reconcile(record, [2, 2], [1])
    with pytest.raises(ValueError):
        tails.reconcile(record, [5], [float("nan")])
