from datetime import date, timedelta

import delivery_signal_calibration as study
import pytest


def sample(n=10):
    day = date(2019, 1, 1)
    return [
        (day + timedelta(days=i), day + timedelta(days=i + 21), True, "bear", 1)
        for i in range(n)
        for _ in range(10)
    ]


def test_strict_maturity_and_same_evening():
    rows = sample()
    d = rows[-1][1]
    assert not list(
        study.forecasts([*rows, (d, d + timedelta(days=21), True, "bear", 0)])
    )
    day = d + timedelta(days=1)
    end = day + timedelta(days=21)
    rows.extend([(day, end, True, "bear", 0), (day, end, True, "bear", 1)])
    predictions = list(study.forecasts(rows))
    assert len(predictions) == 2
    assert (
        predictions[0][-1]
        == predictions[1][-1]
        == dict.fromkeys(("pool", "rank", "market"), 1)
    )
    assert study.summarize(rows)["early/pool"]["brier"] == 0.5


def test_sparse_groups_and_wrong_date():
    rows = sample()
    d = rows[-1][1] + timedelta(days=1)
    end = d + timedelta(days=21)
    assert not list(
        study.forecasts([*rows, (d, end, False, "bear", 0), (d, end, True, "rally", 1)])
    )
    with pytest.raises(ValueError, match="horizon"):
        list(study.forecasts(rows[::-1]))


def test_boundary_crossing_outcomes():
    rows = sample()
    for year in (2020, 2025):
        d = date(year, 12, 25)
        rows.append((d, d + timedelta(days=21), True, "bear", 1))
    scores = study.summarize(rows)
    assert scores["decade/rank"]["n"] == 1
    assert "early/rank" not in scores and "late/rank" not in scores
