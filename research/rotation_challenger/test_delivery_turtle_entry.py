from types import SimpleNamespace

from delivery_turtle_entry import skip_nonbreakout


def test_breakout_prior_high_only():
    bars = [SimpleNamespace(session=i, high=99, close=98) for i in range(22)]
    series = SimpleNamespace(date_to_idx={i: i for i in range(22)}, bars=bars)
    bars[0].high = 100
    bars[20].high = 105
    bars[20].close = 100
    assert skip_nonbreakout(series, range(21)) is True
    bars[20].close = 101
    bars[21].high = 1000
    assert skip_nonbreakout(series, range(21)) is False
    assert skip_nonbreakout(series, range(20)) is None
    bars[4].session = 5
    assert skip_nonbreakout(series, range(21)) is None
    bars[4].session = 4
    for bad in (None, 0, float("nan")):
        bars[4].high = bad
        assert skip_nonbreakout(series, range(21)) is None
