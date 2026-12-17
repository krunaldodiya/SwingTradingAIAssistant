from datetime import date, timedelta

import pytest
from delivery_leadership import compare


def sample():
    dates = [str(date(2019, 1, 1) + timedelta(days=i)) for i in range(22)]
    return (
        [[s, 20, 80] for s in dates],
        [[s, None, 2, 2, 0] for s in dates],
        [100] * 20 + [101, 98],
        [100] * 20 + [102, 102],
    )


def test_leadership_is_lagged():
    rows, evidence, prices, tri = sample()
    rows[-1][2] += 1
    evidence[-1][-1] = 9
    result = compare(rows, evidence, prices, tri, 2019, 2019)["divergent"]
    assert result["observations"] == result["lag_fraction"] == 1
    assert result["next_close_excess_bps"] == pytest.approx(100)
    assert result["account_pct"] == 0
    assert result["tri_pct"] == pytest.approx(2)
    evidence[-2][-1] = 1
    assert "broad" in compare(rows, evidence, prices, tri, 2019, 2019)
    prices[-2] = 100
    assert "flat_or_down" in compare(rows, evidence, prices, tri, 2019, 2019)


def test_no_unverified_median_or_misalignment():
    rows, evidence, prices, tri = sample()
    evidence[-2][-1] = None
    with pytest.raises(ValueError, match="participation"):
        compare(rows, evidence, prices, tri, 2019, 2019)
    with pytest.raises(ValueError, match="session"):
        compare(rows, evidence[::-1], prices, tri, 2019, 2019)
