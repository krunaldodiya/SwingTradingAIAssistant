import delivery_restart_gap as gap
import pytest


def test_compound_components_are_symmetric():
    a = gap.parts(10, 32, 5, 5)
    b = gap.parts(5, 5, 10, 32)
    assert a == pytest.approx((5.5, 21.5))
    assert b == pytest.approx(tuple(-v for v in a))
    assert sum(a) == pytest.approx(27)


def test_no_february_gap_when_january_drives_all():
    assert gap.parts(-10, -1, 0, 10) == pytest.approx((-11, 0))
    with pytest.raises(ValueError):
        gap.parts(-100, 0, 1, 2)


def test_exit_year_counts_prior_positions_once():
    trades = [
        {"entry": "2017-02-01", "exit": "2018-02-02", "net_pnl": 200},
        {"entry": "2018-01-02", "exit": "2018-01-03", "net_pnl": -500},
        {"entry": "2018-03-05", "exit": "2019-03-06", "net_pnl": 300},
    ]
    result = gap.classify(trades, "2018")
    assert result["prior"] == {"closed": 1, "wins": 1}
    assert result["same"] == {"closed": 1, "wins": 0}
    assert result["win_rate_pct"] == 50
    assert gap.classify(trades, "2016")["win_rate_pct"] is None
