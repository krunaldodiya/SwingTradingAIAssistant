import pytest
from delivery_regime_summary import summarize


def test_overnight_regime_and_year_boundary():
    rows = [["2020-12-31", 50, 50, *([0] * 7)], ["2021-01-01", 0, 110, *([0] * 6), 2]]
    days = [["2020-12-31", "bear"], ["2021-01-01", "rally"]]
    report = summarize(days, rows, 2021, 2021)
    assert list(report) == ["bear"]
    assert report["bear"]["charges_inr"] == 2
    assert report["bear"]["prior_invested_pct"] == 50
    with pytest.raises(ValueError, match="dates"):
        summarize(days[::-1], rows, 2021, 2021)
