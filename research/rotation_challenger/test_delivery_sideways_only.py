import delivery_sideways_only as study
import pytest


def test_identical_warmup():
    daily = [[i, 100, 10, 0, "sideways"] for i in range(255)]
    daily[252][4] = "bear"
    daily[253][4] = "rally"
    assert list(study.sideways({"daily": daily}).values()) == [False] * 251 + [
        True,
        False,
        False,
        True,
    ]
    daily[-1][1] = 1000
    assert study.sideways({"daily": daily})[251]


def test_control_check():
    before = {
        "extra": 0,
        "baseline_use": {},
        "counts": {"reviews": 10},
        "trial": {
            "cap_fraction": 0.005,
            "extra_round_trip_bps": 0,
            "cohort": "bear_hold",
            "metrics": {
                "dd": -27,
                "cagr": 14,
                "mean_exposure_pct": 70,
                "win_rate_pct": 47,
            },
        },
    }
    after = {
        **before,
        "trial": {
            **before["trial"],
            "metrics": {**before["trial"]["metrics"], "dd": -26},
        },
    }
    assert study.compare(before, after)["dd"] == 1
    with pytest.raises(ValueError):
        study.compare(before, {**after, "extra": 25})
