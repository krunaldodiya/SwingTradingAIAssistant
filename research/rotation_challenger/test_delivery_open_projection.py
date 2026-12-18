from copy import deepcopy
from types import SimpleNamespace as Row

import pytest
from delivery_open_projection import audit, project


def start():
    states = [
        {"sleeve": i, "cash": 10000.0, "book": {}, "pending": ({}, {})}
        for i in (0, 5, 10, 15)
    ]
    carry = {s["sleeve"]: {} for s in states}
    return states, carry


def run(states, day, carry, opens, events=None):
    return project(
        states,
        day,
        carry,
        opens,
        {"A": "one", "B": "two"},
        lambda *_: 100000,
        0,
        events or ({},) * 6,
    )


def test_shared_capacity_and_retry_only_sales():
    states, carry = start()
    for s in states[:2]:
        s["book"] = {"A": 4}
        s["pending"] = ({"A": 4}, {"B": (2, 99.0)})
    before = deepcopy(states)
    result, next_day, fills = run(states, 1, carry, {"A": 100.0, "B": 100.0})
    assert [r[4] for r in fills] == [4, 1]
    assert next_day[5]["deferred"] == {"A": 3}
    assert states == before and not carry[5]
    for s in states:
        s["cash"], s["book"] = result[s["sleeve"]]
        s["pending"] = ({}, {})
    _, later, empty = run(states, 2, next_day, {"B": 98.0})
    assert empty == [] and later == next_day
    states[1]["pending"] = ({}, {"A": (1, 101.0)})
    result, final, fills = run(states, 3, later, {"A": 100.0})
    assert result[5][1] == {} and final[5]["deferred"] == {}
    assert [(r[3], r[4]) for r in fills] == [("SELL", 3)]


def test_locked_transfer_and_release():
    states, carry = start()
    states[0]["book"] = {"A": 2}
    carry[0] = {"deferred": {"A": 2}}
    events = ({}, {"A", "B"}, {}, {}, {"A": "B"}, {})
    result, after, fills = run(states, 1, carry, {"A": 50.0}, events)
    assert not fills and result[0][1] == {"B": 2}
    assert after[0]["deferred"] == {"B": 2}
    states[0]["book"] = result[0][1]
    result, _, fills = run(states, 2, after, {"B": 51.0})
    assert fills[0][2] == "B" and result[0][1] == {}


def test_bonus_units_cannot_be_sold_before_listing():
    states, carry = start()
    s = states[0]
    s["book"] = {"A": 3}
    s["pending"] = ({"A": 3}, {})
    result, after, fills = run(
        states, 1, carry, {"A": 50.0}, ({"A": 2}, {}, {}, {}, {}, {"A": (3, 1)})
    )
    assert not fills and result[0][1] == {"A": 6}
    s["book"] = result[0][1]
    s["pending"] = ({"A": 6}, {})
    result, later, fills = run(states, 2, after, {"A": 50.0})
    assert fills[0][4] == 3
    s["cash"], s["book"] = result[0]
    s["pending"] = ({"A": 3}, {})
    result, _, fills = run(states, 3, later, {"A": 50.0})
    assert fills[0][4] == 3 and not result[0][1]


def test_no_missing_carry_or_bad_price():
    states, carry = start()
    with pytest.raises(ValueError, match="carry"):
        run(states, 1, {}, {"A": 10.0})
    with pytest.raises(ValueError, match="open"):
        run(states, 1, carry, {"A": float("nan")})


def test_report_groups_after_chronological_execution():
    states, carry = start()
    states[1]["pending"] = ({}, {"A": (1, 100.0)})
    history = {0: deepcopy(states)}
    chronological = []
    for day in (1, 2):
        result, carry, rows = run(states, day, carry, {"A": 99.0})
        chronological.extend(rows)
        for state in states:
            state["cash"], state["book"] = result[state["sleeve"]]
            state["pending"] = ({}, {})
        states[0]["pending"] = ({}, {"A": (1, 100.0)})
        history[day] = deepcopy(states)
    series = Row(date_to_idx={1: 0, 2: 1}, bars=[Row(open=99.0)] * 2)
    context = {
        1: ({"A": series}, [0, 1, 2]),
        5: [{}] * 8,
        7: lambda *_: 100000,
        8: {"A": "one"},
    }
    account = {"fills": chronological[::-1]}
    assert audit(history, account, context, 0)["fills"] == 2
    account["fills"][0] = (*account["fills"][0][:6], 0, "0")
    with pytest.raises(ValueError, match="fill stream"):
        audit(history, account, context, 0)
