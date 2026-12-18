import pytest
from delivery_portfolio_risk import risk, summary


def test_issuer_and_sector_merged_before_shock():
    ids = {"A": 1, "B": 1, "C": 2, "D": 3}
    r = risk(
        {"A": 0.06, "B": 0.05, "C": 0.1, "D": 0.1},
        ids.get,
        dict.fromkeys(ids, "consumer"),
        dict.fromkeys(ids, (0.01, -0.01) * 30),
    )
    assert r["shock_pct"] == pytest.approx(3.1)
    assert (
        r["issuer_count"] == 3
        and r["issuer_over"]
        and r["sector_over"]
        and r["industry_count_over"]
    )
    assert r["vol"][1] == pytest.approx(100 * 11 / 31)
    assert summary([r])["vol_sessions"] == 1


def test_no_imputation_and_exact_limits():
    row = risk(
        {"A": 0.1, "B": 0.1}, str, {"A": "sector"}, {"A": (0.01, -0.01) * 30, "B": ()}
    )
    assert not row["issuer_over"] and row["vol"] is None
    assert row["unknown_industry_pct"] == 10
    assert summary([row])["annual_vol_pct"] is None
    assert risk({}, str, {}, {})["shock_pct"] == 0


def test_no_leverage_or_unknown_identity():
    with pytest.raises(ValueError, match="unfunded"):
        risk({"A": 1.02}, str, {}, {})
    with pytest.raises(ValueError, match="issuer"):
        risk({"A": 0.02}, lambda _: None, {}, {})
