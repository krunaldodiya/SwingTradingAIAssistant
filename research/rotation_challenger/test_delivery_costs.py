from decimal import Decimal as D

import pytest
from delivery_costs import delivery_charges


def test_standard_delivery():
    buy = delivery_charges(D(25000), "BUY", debit=False, quantity=100)
    sell = delivery_charges(D(25000), "SELL", debit=True, quantity=100)
    assert buy["stamp"] == D("3.75") and sell["stamp"] == 0
    assert buy["stt"] == sell["stt"] == 25
    assert buy["exchange"] + buy["ipft"] == D("0.7675")
    assert sum(buy.values()) == D("53.28515")
    assert sum(sell.values()) == D("73.13515")
    other = delivery_charges(D(25000), "SELL", debit=False, quantity=100)
    assert sum(sell.values()) - sum(other.values()) == D("23.6")


@pytest.mark.parametrize(
    ("value", "quantity", "expected"),
    [
        (100, 1, "2.5"),
        (100, 20, "5"),
        (2000, 2, "5"),
        (10000, 10, "10"),
        (50000, 100, "20"),
    ],
)
def test_delivery_limits(value, quantity, expected):
    assert delivery_charges(D(value), "BUY", debit=False, quantity=quantity)[
        "brokerage"
    ] == D(expected)


@pytest.mark.parametrize(
    ("value", "side", "debit", "quantity"),
    [
        ("NaN", "BUY", False, 1),
        ("0", "SELL", True, 1),
        ("25", "BUY", True, 1),
        ("20", "BUY", False, 0),
        ("20", "FNO", False, 1),
    ],
)
def test_invalid(value, side, debit, quantity):
    with pytest.raises(ValueError):
        delivery_charges(D(value), side, debit=debit, quantity=quantity)
