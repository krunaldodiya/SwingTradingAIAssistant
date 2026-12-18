from collections import Counter
from types import SimpleNamespace

from delivery_extension import screen, stretched


def test_known_at_close():
    bars = [SimpleNamespace(session=i, close=100.0) for i in range(21)]
    series = SimpleNamespace(date_to_idx=dict(enumerate(range(21))), bars=bars)
    assert not stretched(series, range(20))
    bars[19].close = 110.0
    assert stretched(series, range(20))
    bars[20].close = 500.0
    assert stretched(series, range(20))
    bars[3].session = 4
    assert stretched(series, range(20)) is None


def test_first_only():
    names = list("ABCDE")
    buys = dict.fromkeys(names, (1, 100))
    states = [
        {"book": {"AA": 1}, "pending": ({"B": 1}, buys)},
        {"book": {}, "pending": ({}, {"CC": (1, 100)})},
    ]
    kept = screen(
        states, buys, lambda s: s[0], lambda s: True if s != "E" else None, Counter()
    )
    assert list(kept) == list("ABCE")
    assert list(buys) == names
