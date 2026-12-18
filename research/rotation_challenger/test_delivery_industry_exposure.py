import pytest
from delivery_industry_exposure import composition


def test_cash_and_unmatched_remain_in_denominator():
    bound = {str(k): ("Banks" if k < 6 else "IT", 11 - k) for k in range(11)}
    obs = composition(
        {"0": 50, "10": 25, "out": 10}, 100, ({"missing_pct": 0}, bound, 66)
    )
    assert obs["cash_pct"] == 15
    assert obs["unmatched_portfolio_pct"] == 10
    assert obs["portfolio_top10_pct"] == 50
    assert obs["index_top10_pct"] == pytest.approx(100 * 65 / 66)
    assert obs["largest_industry"] == "Banks"
    assert obs["portfolio_in_largest_industry_pct"] == 50


def test_invalid_marks_rejected():
    with pytest.raises(ValueError):
        composition({"A": 101}, 100, ({}, {}, 100))
