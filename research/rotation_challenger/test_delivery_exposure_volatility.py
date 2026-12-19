from datetime import date, timedelta

import delivery_exposure_volatility as risk
import pytest


def account():
    return {
        "extra": 0,
        "capital": 100,
        "daily": [
            [str(date(2017, 1, 1) + timedelta(days=i)), 100, 25, 0, "bear"]
            for i in range(260)
        ],
    }


def test_trailing_only():
    a = account()["daily"]
    a[252][1] = 120
    states = risk.classifications(a, 100)
    assert states[:251] == [None] * 251
    assert states[251:253] == ["calm", "elevated"]


def test_skip_next_day():
    a, b = account(), account()
    b["daily"][252][1] = 200
    b["daily"][256][1] = 220
    first, *rest = risk.observations(a, b)
    assert first[7] == pytest.approx(10)
    assert len(rest) == 3
    assert risk.stats([]) == {"n": 0}


def test_pair_integrity():
    a, b = account(), account()
    b["daily"][-1][4] = "rally"
    with pytest.raises(ValueError):
        list(risk.observations(a, b))
    with pytest.raises(ValueError):
        risk.classifications(a["daily"][::-1], 100)


def test_period_boundary():
    a = account()
    for i, row in enumerate(a["daily"]):
        row[0] = str(date(2020, 12, 31) + timedelta(days=i - 251))
    assert [r[0] for r in risk.observations(a, a)] == [2021] * 3
