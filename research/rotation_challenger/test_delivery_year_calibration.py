import json

import delivery_year_calibration as study
import pytest


def test_year_gap():
    rows = study.audit()
    assert len(rows) == 8
    for i in range(0, 8, 2):
        rank, pool = rows[i][-1], rows[i + 1][-1]
        assert rank["brier"] > pool["brier"]
        assert rank["worst_year"] == "2023"
    assert rows[0][-1]["n"] == 1052
    assert rows[0][-1]["annual_gap_pp"] == pytest.approx(3.171104, abs=1e-6)


def test_counts_and_forecasts_must_reconcile():
    scores = json.loads(study.SOURCE.read_bytes())["reports"][0]["scores"]
    scores["2026"]["wins"] += 1
    with pytest.raises(ValueError, match="counts"):
        study.temporal(scores, "pool")
    scores["2026"]["wins"] -= 1
    scores["2017"]["pool_expected"] += 0.001
    with pytest.raises(ValueError, match="scores"):
        study.temporal(scores, "pool")
