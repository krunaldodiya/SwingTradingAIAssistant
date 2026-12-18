from datetime import date

import pytest
from delivery_group_declines import interval, periods


def test_interval_compares_same_dates_without_assuming_same_peak():
    row = interval([200, 100, 120, 90, 70], 1, 3)
    assert row["return_pct"] == pytest.approx(-10)
    assert row["max_decline_pct"] == pytest.approx(25)
    with pytest.raises(ValueError, match="invalid window"):
        interval([100, 200], 1, 1)


def test_periods_use_prior_close_and_reject_unreconciled_year():
    days = [date(i, 12, 31) for i in range(2015, 2026)]
    curve = [100 * 1.1**i for i in range(12)]
    annual = dict.fromkeys((str(d.year) for d in days), 10)
    assert periods(days, curve, annual)["2016-2025"]["cagr"] == pytest.approx(10)
    annual["2015"] = 0
    with pytest.raises(ValueError, match="annual mismatch"):
        periods(days, curve, annual)
