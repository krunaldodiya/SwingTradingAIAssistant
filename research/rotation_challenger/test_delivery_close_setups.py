from types import SimpleNamespace

import delivery_close_setups as s
import delivery_setup_panel as panel
import pytest


def series():
    bars = [
        SimpleNamespace(session=i, close=100, high=101, volume=100) for i in range(142)
    ]
    bars[140].close = bars[140].high = 105
    return SimpleNamespace(bars=bars, date_to_idx={i: i for i in range(142)})


def test_no_lookahead_and_strict_break():
    x = series()
    window = range(141)
    assert s.breakout(x, window) == ("compressed", True)
    x.bars[141].close = 10
    assert s.breakout(x, window) == ("compressed", True)
    x.bars[140].volume = 1
    assert s.breakout(x, window) == ("compressed", False)
    x.bars[120].high = 105
    assert s.breakout(x, window) == ("ordinary_day", None)
    x.bars[120].high = 101
    x.bars[139].close = 80
    assert s.breakout(x, window) == ("other_break", False)
    x.bars[0].session = -1
    assert s.breakout(x, window) is None
    assert s.breakout(x, range(140)) is None


def test_peer_signal_excludes_own_issuer_and_needs_four_names():
    names = list("abcdef")
    sectors = {n: "X" if n != "f" else "Y" for n in names}
    ids = {k: k for k in names}
    values = dict.fromkeys(names, (1, 2, 3))
    values["f"] = (0, 0, 0)
    values["a"] = (-999, -999, -999)
    assert s.leadership(["a"], sectors, ids, values) == {"a": True}
    values["f"] = (0, 0, 3)
    assert s.leadership(["a"], sectors, ids, values) == {"a": False}
    assert not s.leadership(["a"], sectors, {**ids, "b": "a"}, values)
    assert not s.leadership(["a"], {**sectors, "b": "Unclassified"}, ids, values)


def test_terminal_and_unknown_labels():
    assert panel.outcome([[]], 0, "A", None, None, 0) == ["incomplete", None, None]
    x = series()
    assert s.returns(x, range(80, 141)) == pytest.approx((0.05, 0.05, 0.05))
    x.bars[84].volume = 0
    assert s.returns(x, range(80, 141)) is None


def test_exit_gap_included_but_exit_intraday_low_excluded(monkeypatch):
    x = series()
    for b in x.bars:
        b.open, b.low = 100, 98
    x.bars[21].open = 80
    x.bars[21].low = 50
    monkeypatch.setattr(panel.horizon, "label", lambda *_: ("measured", -20.2, 0))
    args = ({"A": x}, list(range(22)))
    assert panel.outcome(args, 0, "A", None, None, 0)[2] == pytest.approx(-20)
    x.bars[21].open = 105
    assert panel.outcome(args, 0, "A", None, None, 0)[2] == pytest.approx(-2)
    x.bars[15].low = None
    assert panel.outcome(args, 0, "A", None, None, 0)[2] is None
