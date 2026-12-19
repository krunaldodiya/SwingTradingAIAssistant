import delivery_annual_floor as study
import pytest


def test_crossing_strictly_before_december():
    row = study.year(2016, 100, [99, 101, 106] + [104] * 8 + [92])
    assert row["first"]["1"]["month"] == 2
    assert row["first"]["2"]["month"] == 3
    assert row["first"]["5"]["later_pp"] == pytest.approx(-14)
    late = study.year(2017, 100, [99] * 11 + [101])
    assert late["first"]["1"] is None
    assert late["net_pct"] == 1


def test_nonpositive_and_exact_floor():
    cases = [
        study.year(2015 + i, 100, [102] * 11 + [v])
        for i, v in enumerate([99, 100, 101, 102, 105])
    ]
    s = study.summary(cases)
    assert s["nonpositive"] == [2015, 2016]
    assert s["floors"]["1"]["met"] == 3
    assert s["floors"]["2"]["met"] == 2
    assert s["floors"]["5"]["met"] == 1
    assert s["floors"]["2"]["shortfall_sum_pp"] == 6
    assert s["floors"]["2"]["crossed_then_negative"] == [2015]
    assert s["floors"]["2"]["ended_above_crossing"] == 1


def test_missing_endpoints_and_incomplete_year():
    for m in ([102] * 11, [100] * 11 + [float("nan")], [100] * 11 + [0]):
        with pytest.raises(ValueError):
            study.year(2015, 100, m)
    with pytest.raises(ValueError):
        study.year(2026, 100, [101] * 12)
