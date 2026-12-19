import json
from pathlib import Path

import delivery_loss_runs as study
import delivery_streak_replay as source
import pytest
from delivery_loss_runs import decline, delayed, precursors, runs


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


def test_private_results_immutable(tmp_path, monkeypatch):
    folder = tmp_path / "private"
    monkeypatch.setattr(source, "PRIVATE", folder)
    source.save([{"test": 1}])
    source.save([{"test": 1}])
    path = folder / "accounts.json"
    assert path.stat().st_mode & 0o777 == 0o600
    with pytest.raises(ValueError, match="conflicting"):
        source.save([{"test": 2}])
    assert list(folder.iterdir()) == [path]
    path.unlink()
    path.symlink_to(folder / "missing")
    with pytest.raises(ValueError, match="conflicting"):
        source.save([])
    assert not (folder / "missing").exists()


def test_delayed_signal_only_on_third_loss_and_skip_next_session():
    daily = [
        (f"2018-03-{i:02d}", v, 0, 0, "bear")
        for i, v in enumerate([99, 98, 97, 90, 89, 88, 87, 86, 81, 80, 79, 78], 1)
    ]
    assert delayed(daily, 100)["all|any"]["mean_bps"] == pytest.approx(-1000)
    assert delayed(daily, 100)["all|any"]["n"] == 1
    assert delayed(daily[:8], 100) == {}
    daily[8] = ("2021-01-01", 81, 0, 0, "bear")
    assert delayed(daily[:9], 100) == {}


def test_recorded_runs_reconcile_to_matched_history():
    doc = json.loads(study.OUTPUT.read_bytes())
    assert doc["runner"] == source.checksum(Path(study.__file__))
    higher = json.loads(source.full.OUTPUT.read_bytes())["results"]
    controls = json.loads(source.full.study.OUTPUT.read_bytes())["results"]
    for i, arm in enumerate(higher):
        (base,) = [
            r
            for r in controls
            if r["cohort"] == "bear_hold"
            and r["cap_fraction"]
            and r["extra_round_trip_bps"] == arm["extra"]
        ]
        delta = doc["declines"][i]
        assert delta["gap_pp"] == pytest.approx(
            arm["trial"]["metrics"]["dd"] - base["metrics"]["dd"]
        )
        assert delta["gap_pp"] == pytest.approx(
            sum(delta[k] for k in ("exposure_pp", "payoff_pp", "fees_pp"))
        )
        for j, ref in enumerate((base, arm["trial"])):
            result = doc["results"][2 * i + j]
            assert result["extra"] == arm["extra"]
            assert result["daily"]["observations"] == 2961
            assert result["monthly"]["observations"] == 143
            assert (
                result["trade"]["observations"] == ref["metrics"]["closed_round_trips"]
            )
            for k in ("daily", "monthly", "trade", "exit_dates"):
                seq = result[k]
                assert sum(r["n"] for r in seq["runs"]) == seq["losses"]
                assert all(
                    r["loss"] < 0 and r["start"] <= r["end"] for r in seq["runs"]
                )
