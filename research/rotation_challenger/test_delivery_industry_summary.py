import pytest
from delivery_industry_summary import matched


def test_opening_cash_and_missing_quotes():
    books = {"a": {"cash_pct": 30}, "b": {"cash_pct": 50}, "c": {}}
    first = {
        "to": "b",
        "matched_names": 10,
        "top10_fixed_weight_relative_pp": 1,
        "price_index_pct": 10,
        "portfolio_net_pct": 3,
        "benchmark_tri_pct": 11,
    }
    first["from"] = "a"
    last = {
        "from": "b",
        "to": "c",
        "matched_names": 9,
        "top10_fixed_weight_relative_pp": None,
    }
    assert list(matched([first, last], books)) == [("a", 1, -3, -8, 10)]
    with pytest.raises(ValueError, match="month mismatch"):
        list(matched([first], books))
    last["top10_fixed_weight_relative_pp"] = 0
    with pytest.raises(ValueError, match="partial"):
        list(matched([first, last], books))
