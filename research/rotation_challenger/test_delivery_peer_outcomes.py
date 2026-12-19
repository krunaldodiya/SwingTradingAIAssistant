import delivery_peer_outcomes as study
import pytest


def test_equal_evening_weight():
    result = study.stats([[(1, 2), (3, 3)], [(8, 2)]])
    assert result["pairs"] == 3
    assert result["original_pct"] == 5
    assert result["gap_pp"] == -2.75
    assert result["original_ahead_pct"] == 50
    assert result["tie_pct"] == 25


def test_partial_pairs_and_cross_industry():
    row = {
        "native": ["a", "b"],
        "trial": ["c", "d"],
        "labels": dict.fromkeys("abcd", "X"),
        "future": {
            k: {"exit": "2019-02-10", "outcomes": {"0": ["measured", 1]}}
            for k in "abcd"
        },
    }
    row["future"]["d"]["outcomes"]["0"] = ["capacity", None]
    assert study.pairs(row, 0, "2019-02-10") == [(1, 1)]
    row["labels"]["d"] = "Y"
    with pytest.raises(ValueError):
        study.pairs(row, 0, "2019-02-10")


def test_disjoint_periods_and_2021():
    assert "decade" in study.periods("2020-12-20", "2021-01-20", 4)
    assert "without_2021" not in study.periods("2020-12-20", "2021-01-20", 4)
    assert "decade" not in study.periods("2025-12-23", "2026-01-30", 6)


def test_payoffs_include_all_dates():
    r = study.stats([[(1, 2), (3, -3)], [(8, 2)]])
    assert r["trial_positive_pct"] == 1.5
    assert r["trial_negative_pct"] == -0.75
    assert r["trial_positive_pct"] + r["trial_negative_pct"] == r["trial_pct"]
