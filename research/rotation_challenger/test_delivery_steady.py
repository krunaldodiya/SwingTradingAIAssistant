from types import SimpleNamespace

from delivery_steady import reorder, sustained


def test_only_decision_close():
    bars = [
        SimpleNamespace(session=i, close=100 + i + (i % 2) * 0.2) for i in range(62)
    ]
    series = SimpleNamespace(bars=bars, date_to_idx=dict(enumerate(range(62))))
    assert sustained(series, range(61))
    bars[61].close = 0
    assert sustained(series, range(61))
    bars[60].close = 90
    assert not sustained(series, range(61))
    bars[50].session = 80
    assert sustained(series, range(61)) is None


def test_stable():
    assert reorder(
        list("ABCDE"), {"A": False, "C": True, "D": True, "E": False}
    ) == list("CBDAE")
    order = list(range(25))
    assert reorder(order, {0: False, 20: True}) == order
