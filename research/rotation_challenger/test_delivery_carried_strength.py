from types import SimpleNamespace as Row

import delivery_carried_quotes as capture
import delivery_carried_strength as study
import pytest


def series():
    return Row(
        date_to_idx={d: d for d in range(42)},
        bars=[Row(open=100 + d, close=50 + d, volume=1000) for d in range(42)],
    )


def test_history_ends_at_close_and_payoff_starts_at_open():
    s = series()
    inputs = [{} for _ in range(9)]
    past, future = list(range(21)), list(range(21, 42))
    initial = capture.history("A", s, past, inputs)
    assert initial == pytest.approx(0.4)
    s.bars[21].open = 200
    assert capture.history("A", s, past, inputs) == initial
    assert capture.future("A", s, 10, future, inputs, lambda *_: 1e9) == (
        "ok",
        200,
        141,
    )
    assert capture.future("A", s, 10, future, inputs, lambda *_: 10)[0] == "capacity"
    assert capture.future("A", s, 10, future[:-1], inputs, lambda *_: 1e9)[0] == "short"
    inputs[0][32] = {"A": 2}
    assert capture.future("A", s, 10, future, inputs, lambda *_: 1e9)[0] == "event"
    assert capture.history("A", s, past, inputs) == initial
    inputs[0][18] = {"A": 2}
    assert capture.history("A", s, past, inputs) is None


def test_missing_session_and_duplicate_allocations():
    s = series()
    s.bars[14].volume = 0
    assert capture.history("A", s, range(21), [{} for _ in range(9)]) is None
    assert capture.quantities([[0, "A", "x", 10, 5], [5, "A", "x", 3, 5]]) == {"A": 13}
    with pytest.raises(ValueError):
        capture.quantities([[0, "A", "x", 10, 5], [0, "A", "x", 3, 5]])


def test_unavailable_future_never_redefines_strength():
    positions = {
        "a": [10, -0.3, "ok", 100, 90],
        "b": [10, -0.1, "ok", 100, 120],
        "c": [10, 0.1, "ok", 100, 110],
        "d": [10, 0.2, "ok", 100, 100],
    }
    r = study.measure(positions, 0)
    assert r["weak"]["n"] == 2
    assert r["weak"]["winners"] == 1
    assert r["strong"]["n"] == 2
    positions["a"] = [10, -0.3, "event", None, None]
    r = study.measure(positions, 0)
    assert r["weak"]["n"] == 1
    assert r["strong"]["n"] == 2
    assert r["excluded"] == {"event": 1}
    assert r["weak"]["return_pct"] > 19


def test_incomplete_and_tied_and_missing():
    positions = {
        "a": [5, None, "ok", 1, 2],
        "b": [5, 0.1, "short", None, None],
        "c": [5, 0.1, "ok", 2, 1],
    }
    r = study.measure(positions, 0)
    assert r["excluded"] == {"history": 1, "tie": 2}
    assert not r["weak"] and not r["strong"]
    with pytest.raises(ValueError):
        study.measure({"a": [5, -0.2, "ok", 1, 0], "b": [5, 0.1, "ok", 2, 1]}, 0)


def test_disjoint_and_split_boundary():
    group = {
        "n": 1,
        "return_pct": 1.0,
        "equal_pct": 1.0,
        "winners": 1,
        "losses": 0,
        "lost_pp": 0,
        "won_pp": 1.0,
    }
    rows = [
        {
            "day": day,
            "end": end,
            "weak": group,
            "strong": group,
            "negative": True,
            "excluded": {},
        }
        for day, end in [
            ("2019-01-31", "2019-03-01"),
            ("2019-02-28", "2019-04-01"),
            ("2020-12-31", "2021-02-01"),
        ]
    ]
    r = study.period(rows, 2016, 2020, True)
    assert r["all"]["months"] == 2
    assert r["disjoint"]["months"] == 1
