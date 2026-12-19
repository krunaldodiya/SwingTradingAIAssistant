from types import SimpleNamespace as Row

import delivery_rebound as r


def series():
    bars = [
        Row(session=i, open=100 + i, low=99 + i, high=101 + i, close=100 + i, volume=10)
        for i in range(62)
    ]
    bars[59] = Row(session=59, open=155, high=156, low=145, close=150, volume=10)
    return Row(bars=bars, date_to_idx={i: i for i in range(62)})


def test_rebound_frozen_at_evening():
    s = series()
    s.bars[60].open = 157
    s.bars[60].low = 155
    assert r.signal(s, list(range(61))) is True
    s.bars[61].close = 1
    assert r.signal(s, list(range(61))) is True
    s.bars[60].close = 156
    assert r.signal(s, list(range(61))) is False


def test_missing_or_no_touch():
    s = series()
    s.bars[60].open = 157
    s.bars[60].low = 155
    s.bars[59].low = 150
    assert r.signal(s, list(range(61))) is False
    s.bars[59].low = float("nan")
    assert r.signal(s, list(range(61))) is None
    assert r.signal(None, []) is None
    assert r.signal(series(), list(range(60))) is None


def test_preserve_native_on_tie_or_missing():
    names = ["A", "B", "C"]
    industries = {"A": "IT", "B": "IT", "C": "Auto"}
    native = {"B": 0.05, "C": 0.1}
    for x in (False, None, True):
        assert (
            r.select(names, native, industries, {"A": x, "B": x, "C": True}) == native
        )
    assert r.select(names, native, industries, {"A": True, "B": False, "C": True}) == {
        "A": 0.05,
        "C": 0.1,
    }


def test_touch_without_high_break_is_not_confirmation():
    s = series()
    s.bars[60] = Row(session=60, open=153, high=160, low=150, close=156, volume=10)
    assert r.signal(s, list(range(61))) is False
    s.bars[60].close = 157
    assert r.signal(s, list(range(61))) is True
    s.bars[60].volume = 0
    assert r.signal(s, list(range(61))) is None


def test_unrelated_missing_and_unselected_peers():
    names = ["A", "B", "C", "D", "E"]
    industries = {"A": "IT", "B": "IT", "C": "Auto", "D": "Auto", "E": "IT"}
    native = {"A": 0.05, "C": 0.1}
    scores = {"A": False, "B": True, "C": False, "D": True, "E": None}
    assert r.select(names, native, industries, scores) == {"A": 0.05, "D": 0.1}
    scores["E"] = True
    assert r.select(names, native, industries, scores) == {"B": 0.05, "D": 0.1}
