from copy import deepcopy

import pytest
from delivery_cash_carry import settle
from delivery_costs import DeliveryExecution


def fixture():
    return [
        {
            "sleeve": phase,
            "cash": 10000.0,
            "book": {"A": 10},
            "pending": ({"A": 5}, {"B": (4, 100.0)}),
        }
        for phase in (0, 5, 10, 15)
    ]


def close(states, orders, capacity=1000000, extra=0):
    return settle(
        states,
        1,
        orders,
        {"A": 101.0, "B": 99.0},
        {"A": "one", "B": "two"},
        lambda *_: capacity,
        extra,
        {},
        {},
    )


@pytest.mark.parametrize("extra", [0, 25])
def test_allocations_and_net_cash(extra):
    states = fixture()
    before = deepcopy(states)
    orders = [
        (1, "OPEN", "A", "SELL", 3, 101.0, 0, "0"),
        (1, "OPEN", "B", "BUY", 4, 99.0, 0, "0"),
        (1, "OPEN", "A", "SELL", 2, 101.0, 0, "5"),
    ]
    pricing = DeliveryExecution(orders, {"A": "one", "B": "two"}, extra_bps=extra)
    fees = [pricing.price_fill(i) for i in range(3)]
    result = close(states, orders, extra=extra)
    assert result[0][1] == {"A": 7, "B": 4}
    assert result[0][0] == pytest.approx(10000 + 303 - 396 - fees[0] - fees[1])
    assert result[5][0] == pytest.approx(10202 - fees[2])
    assert result[15] == (10000, {"A": 10})
    assert states == before
    with pytest.raises(ValueError, match="capacity"):
        close(states, orders, capacity=80000, extra=extra)
    states[0]["cash"] = 300.0
    with pytest.raises(ValueError, match="sale proceeds"):
        close(states, orders, extra=extra)


def test_no_assumed_fills_and_invalid_evidence():
    states = fixture()
    assert close(states, [])[0] == (10000, {"A": 10})
    with pytest.raises(ValueError, match="reservation"):
        close(states, [(1, "OPEN", "B", "BUY", 5, 99.0, 0, "0")])
    with pytest.raises(ValueError, match="fee mismatch"):
        close(states, [(1, "OPEN", "B", "BUY", 1, 99.0, 0, "0")])
    with pytest.raises(ValueError, match="opening fill"):
        close(states, [(1, "OPEN", "B", "BUY", 1, 100.0, 0, "0")])
