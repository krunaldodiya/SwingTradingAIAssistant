import json

import delivery_exposure_windows as study
import pytest


def control():
    return next(
        r
        for r in json.loads(study.CONTROL.read_bytes())["results"]
        if r["cohort"] == "bear_hold"
        and r["cap_fraction"]
        and r["extra_round_trip_bps"] == 0
    )


def test_windows_carry_holdings_and_isolate_partial_year():
    source = control()
    original = study.windows(source)
    assert original["2016-25"] == pytest.approx(13.95465472)
    assert len(original["rolling_five"]) == 6
    last = source["annual_balances"]["2026"]
    last["ending_nav_inr"] += 1000
    last["ending_cash_inr"] += 1000
    source["ending_nav_inr"] += 1000
    source["metrics"]["annual_return_pct"]["2026"] += (
        100000 / source["annual_balances"]["2025"]["ending_nav_inr"]
    )
    updated = study.windows(source)
    assert updated.pop("2026_partial") != original.pop("2026_partial")
    assert updated == original


def test_mismatched_cash_and_annual_returns_rejected():
    source = control()
    source["annual_balances"]["2021"]["ending_cash_inr"] += 1
    with pytest.raises(ValueError, match="balance mismatch"):
        study.windows(source)
    source = control()
    source["metrics"]["annual_return_pct"]["2021"] += 1
    with pytest.raises(ValueError, match="annual return mismatch"):
        study.windows(source)


def test_frozen_full_target_pairs():
    pairs = study.paired()
    assert [item["extra"] for item in pairs] == [0, 25]
    assert pairs[0]["trial"]["2016-25"] == pytest.approx(14.382027365)
    assert pairs[1]["trial"]["2016-25"] == pytest.approx(12.378238724)
    for item in json.loads(study.trial.OUTPUT.read_bytes())["results"]:
        assert item["trial_use"]["in_band"] > item["baseline_use"]["in_band"]
        assert item["trial_use"]["mean"] < 95
        assert item["trial"]["metrics"]["dd"] < -30
        assert not item["conditional_screen"] and not item["primary_dd_pass"]
