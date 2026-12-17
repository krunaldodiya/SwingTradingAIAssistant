import pytest
from delivery_attribution import window


def sample():
    return [["2015-12-31", 80, 20, *([0] * 7)], ["2016-12-31", 0, 106, *([0] * 6), 1]]


def test_prior_equity_and_fee_bridge():
    r = window(sample(), [100, 110], 2016, 2016)
    assert r["prior_weight_tri"] == pytest.approx(2)
    assert r["net"] == pytest.approx(6)
    assert r["gross"] == pytest.approx(7)
    assert r["exposure_effect"] + r["residual"] + r["fee_effect"] == pytest.approx(-4)


@pytest.mark.parametrize("levels", [[100], [100, 0], [float("nan"), 110]])
def test_invalid_levels(levels):
    with pytest.raises(ValueError):
        window(sample(), levels, 2016, 2016)


def test_missing_start_and_bad_fee():
    with pytest.raises(ValueError, match="boundary"):
        window(sample(), [100, 110], 2015, 2016)
    rows = sample()
    rows[-1][9] = float("nan")
    with pytest.raises(ValueError, match="ledger"):
        window(rows, [100, 110], 2016, 2016)
