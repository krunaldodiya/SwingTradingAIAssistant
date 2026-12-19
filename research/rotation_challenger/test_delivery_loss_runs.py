import pytest
from delivery_loss_runs import decline, precursors, runs


def test_flat_ends_run_and_cutoff_is_flagged():
    sample = runs([("a", -0.1), ("b", -0.1), ("c", 0), ("d", -0.2)], compound=True)
    assert sample["losses"] == 3
    a, b = sample["runs"]
    assert a["loss"] == pytest.approx(-19)
    assert a["n"] == 2 and not a["through_cutoff"]
    assert b["through_cutoff"]
    assert runs([("x", -50), ("x", -20)], compound=False)["runs"][0]["loss"] == -70
    with pytest.raises(ValueError):
        runs([("b", 0), ("a", 1)], compound=False)


def test_lagged_classification_and_reset():
    daily = [
        (str(2016 + i), nav, 0, 0, regime)
        for i, (nav, regime) in enumerate(
            [
                (100, "rally"),
                (99, "bear"),
                (98, "bear"),
                (97, "sideways"),
                (105, "bear"),
                (104, "bear"),
            ]
        )
    ]
    scored = precursors(daily, 100)
    assert scored["all|sideways|3+"]["mean_bps"] == pytest.approx(8 / 97 * 10000)
    assert scored["all|all|0"]["n"] == 2
    daily[-2] = ("2020", 93, 0, 0, "rally")
    assert precursors(daily, 100)["all|sideways|3+"]["negative"] == 1


def test_symmetric_attribution_and_fee_sign():
    def account(cash, nav, fee):
        return {
            "daily": [
                ("2018-09-07", 100, cash, 0, "bear"),
                ("2020-03-23", nav, cash, fee, "bear"),
            ]
        }

    result = decline(account(50, 95, 0), account(0, 89, 1))
    assert result["exposure_pp"] == pytest.approx(-5)
    assert result["payoff_pp"] == pytest.approx(0)
    assert result["fees_pp"] == pytest.approx(-1)
    assert result["gap_pp"] == pytest.approx(-6)
