from datetime import date

import delivery_year_reports as y
import pytest


def test_profit_and_trade_differ_when_held_across_months():
    days = [date(2015, 1, 1), date(2015, 1, 2), date(2015, 2, 2), date(2015, 2, 3)]
    curve = [y.START, y.START, 1050000, 960000, 1010000]
    trip = {"entry": "2015-01-02", "exit": "2015-02-03", "net_pnl": 10000}
    r = y.report(days, curve, [trip])
    jan, feb = r["months"]
    assert jan["win_rate"] is None and jan["gain"] == 50000
    assert feb["start"] == jan["end"] and feb["win_rate"] == 100
    assert feb["gain"] == -40000
    assert r["annual"]["return"] == pytest.approx(1)
    assert r["annual"]["drawdown"] == pytest.approx(100 * 9 / 105)


def test_cash_reset_and_prior_trade_rejected():
    days = [date(2016, 1, 1), date(2016, 2, 1)]
    for curve in ([999999, y.START, y.START], [y.START, y.START + 1, y.START]):
        with pytest.raises(ValueError):
            y.report(days, curve, [])
    with pytest.raises(ValueError):
        y.report(
            days,
            [y.START] * 3,
            [{"entry": "2015-12-29", "exit": "2016-01-01", "net_pnl": 5}],
        )


def test_ratio_denominators():
    m = y.period([100, 100, 100], [200, 400, -100, 0])
    assert m["win_rate"] == 50 and m["payoff"] == 3 and m["profit_factor"] == 6
    assert m["sharpe"] is None
    p = y.period([100, 100], [])
    assert p["profit_factor"] is None and p["payoff"] is None and p["win_rate"] is None
