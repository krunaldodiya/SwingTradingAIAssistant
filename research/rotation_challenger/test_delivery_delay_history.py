import delivery_delay_history as history
import pytest


def test_record_keeps_only_changed_orders():
    sales = {"A": 20, "B": 7}
    buys = {"X": (5, 100), "Y": (9, 80)}
    changed = history.change(sales, buys, {"A": 10, "B": 7}, {"Y": (9, 80)})
    assert changed == ({"A": 10}, {"X": (5, 100)})
    assert history.change(sales, buys, sales, buys) == ({}, {})
    with pytest.raises(ValueError):
        history.change(sales, buys, {"A": 10, "B": 7}, {"Y": (8, 80)})
    with pytest.raises(ValueError):
        history.change(sales, buys, {}, buys)


def test_window_blocks_gap_and_short_period(monkeypatch):
    monkeypatch.setattr(history, "excluded", lambda *_: False)
    monkeypatch.setattr(history, "quote", lambda _, day, field: 100 + day)

    def evaluate(days, limit):
        return history.path("S", 10, limit, days, 4, {"S": None}, None, lambda *_: 1e8)

    assert evaluate(range(5), 100) == ("measured", 100, 104)
    assert evaluate(range(4), 100)[0] == "censored"
    assert evaluate(range(5), 99)[0] == "above_limit"
    monkeypatch.setattr(history, "excluded", lambda *_: True)
    assert evaluate(range(5), 100)[0] == "event"
