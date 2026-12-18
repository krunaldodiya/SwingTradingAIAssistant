import json
from types import SimpleNamespace

import delivery_rotation_lag as study
import pytest
from delivery_rotation_lag import cap, intraday, lag_value, snapshot, summarize


def test_cap_boundary_and_joint_reduction():
    assert cap(50, "sideways") == 1
    assert cap(49.99, "sideways") == 0.5
    assert cap(50, "bear") == 0.8
    assert cap(49, "bear") == 0.4


def test_lag_excludes_drift():
    assert lag_value(99, 100, 0.8, 0.5) == 30
    assert lag_value(49, 100, 0.8, 0.5) == 0
    assert lag_value(75, 100, 0.8, 0.5) == 25
    assert lag_value(90, 100, 0.5, 0.8) == 0


def test_exclude_active_and_preserve_denominator():
    holdings = {("5", "A"): [("old", 9)], ("0", "B"): [("old", 10)]}
    params = (
        holdings,
        {"0": 0, "5": 10, "10": 100, "15": 100},
        {"A": 10, "B": 10},
        {"0": 1, "5": 1},
        0.5,
        "0",
    )
    nav, lag, pnl = snapshot(*params, lambda items: -9)
    assert nav == 400
    assert lag == 10
    assert pnl == pytest.approx(-100)
    assert snapshot(*params, lambda items: None)[2] is None


def test_no_overnight_credit_or_unverified_actions():
    inputs = [{} for _ in range(10)]
    bar = SimpleNamespace(open=60, close=55, volume=10)
    data = {"A": SimpleNamespace(date_to_idx={1: 0}, bars=[bar])}
    assert intraday([("A", 2)], data, 1, inputs) == -10
    assert intraday([("A", 2)], data, 2, inputs) is None
    inputs[6][1] = {"A": "B"}
    assert intraday([("A", 2)], data, 1, inputs) is None


def test_missing_returns_count_only_for_duration():
    rows = [(0, 1, 1, None), (1, 2, 1, -1), (2, 3, 0, 0), (3, 4, 2, 3)]
    report = summarize(rows)
    assert report["lag_days"] == 3
    assert report["max_run"] == report["measured"] == 2
    assert report["negative"] == 1
    assert report["gross_bp_sum"] == 2


def test_saved_windows_and_sequence():
    data = json.loads(study.OUTPUT.read_bytes())
    assert data["runner"] == study.checksum(study.Path(study.__file__))
    assert data["source"] == study.checksum(study.base.OUTPUT)
    assert len(data["accounts"]) == 4
    for a in data["accounts"]:
        daily = a["daily"]
        assert len(daily) == 2960
        assert all(d[0] < d[1] and 0 <= d[2] <= 100 for d in daily)
        assert [d[1] for d in daily[:-1]] == [d[0] for d in daily[1:]]
        for key, start, end in (
            ("all", 2015, 2026),
            ("early", 2016, 2020),
            ("late", 2021, 2025),
        ):
            subset = [r for r in daily if start <= int(r[1][:4]) <= end]
            assert a[key] == summarize(subset)
            assert a[key]["gross_bp_sum"] == pytest.approx(
                sum(r[3] or 0 for r in subset)
            )
