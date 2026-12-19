import json
from pathlib import Path

import delivery_sideways_only as replay
import practical_gates as gates
import pytest
from delivery_reference_diagnostic import checksum


@pytest.mark.parametrize(
    ("growth", "band"),
    [
        (14.999, "below_target"),
        (15, "fallback"),
        (24.999, "fallback"),
        (25, "primary"),
        (30, "primary"),
        (30.001, "above_target"),
    ],
)
def test_absolute_band_does_not_override_drawdown(growth, band):
    assert gates.return_band(growth) == band
    base = {"cagr": 12, "win_rate_pct": 47, "dd": -26}
    trial = {"cagr": growth, "win_rate_pct": 52, "dd": -25.001}
    assert gates.compare(trial, base)["status"] == "fail"
    assert gates.compare({**trial, "dd": -25}, base)["status"] == "pass"


def test_unchanged_control_and_scoring():
    source = replay.study
    original = json.loads(source.windows.CONTROL.read_bytes())
    selected = json.loads(source.OUTPUT.read_bytes())
    trial = json.loads(replay.OUTPUT.read_bytes())
    assert checksum(Path(replay.__file__)) == trial["ablation"]
    assert checksum(source.OUTPUT) == trial["selective_source"] == replay.REFERENCE
    assert trial["source"] == selected["source"] == checksum(source.windows.CONTROL)
    assert [r["extra"] for r in trial["results"]] == [0, 25]
    for old, new, period in zip(
        selected["results"], trial["results"], trial["windows"], strict=True
    ):
        fee = new["extra"]
        (ref,) = [
            r
            for r in original["results"]
            if r["cohort"] == "bear_hold"
            and r["cap_fraction"]
            and r["extra_round_trip_bps"] == fee
        ]
        assert period["extra"] == fee
        assert source.windows.windows(ref) == period["base"]
        assert source.windows.windows(new["trial"]) == period["trial"]
        assert new["counts"]["eligible"] >= old["counts"]["eligible"]
        assert (
            new["counts"]["reviews"]
            == new["trial"]["metrics"]["sessions"]
            == ref["metrics"]["sessions"]
        )
        assert new["trial"]["status"] == "VERIFIED"
        metrics = new["trial"]["metrics"]
        assert metrics["dd"] == pytest.approx(
            -new["trial"]["recovery"]["max_drawdown_pct"]
        )
        assert metrics["mean_exposure_pct"] == pytest.approx(new["trial_use"]["mean"])
        assert new["trial_use"]["sessions"] == metrics["sessions"]
        assert (
            new["primary_dd_pass"]
            == gates.compare(metrics, ref["metrics"])["drawdown_ceiling_pass"]
        )
        changes = gates.compare(metrics, old["trial"]["metrics"])["deltas_pp"]
        for key, value in changes.items():
            assert new["versus_selective_pp"][key] == pytest.approx(value)
