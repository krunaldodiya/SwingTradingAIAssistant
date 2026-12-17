from datetime import date, timedelta
from decimal import Decimal as D
from types import SimpleNamespace

import portfolio_research as engine
import pytest
from delivery_costs import (
    DeliveryExecution,
    audit_delivery_orders,
    buy_total,
    delivery_charges,
    reserve_delivery,
)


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


@pytest.mark.parametrize("price", ["2", "75", "250", "1000", "25000"])
def test_reserve_maximal_without_opening_sale_proceeds(price):
    limit = D(price)
    for count in (1, 2, 20, 100, 301):
        exact = buy_total(limit, count)
        assert reserve_delivery(exact, limit, count + 2) == (count, exact)
        assert reserve_delivery(exact - D("0.01"), limit, count)[0] == count - 1
        assert reserve_delivery(2 * exact, limit, count) == (count, exact)
        assert buy_total(limit * D("0.95"), count) < exact
    assert reserve_delivery(D(0), limit, 1) == (0, 0)


def test_frozen_order_debit_grouping_and_offsets():
    row = {
        "date": "2025-01-02",
        "side": "SELL",
        "shares": "100.0",
        "security_id": "security",
        "allocation": "0",
        "traded_value_inr": "25000",
        "original_fee_inr": "31.25",
    }
    rows = [row, dict(row, allocation="5"), dict(row, allocation="10", side="BUY")]
    report = audit_delivery_orders(rows, 25)
    assert report["mixed_sides"] == report["debit_groups"] == 1
    assert report["components"]["demat"] == 20
    assert report["delivery"] == 2 * D("73.13515") - D("23.60") + D("53.28515")
    assert report == audit_delivery_orders(reversed(rows), 25)
    for invalid in (
        [row, row],
        [dict(row, shares="1.5")],
        [dict(row, original_fee_inr="30")],
        [],
    ):
        with pytest.raises(ValueError):
            audit_delivery_orders(invalid, 25)


@pytest.mark.parametrize("stress", [0, 25])
def test_daily_delivery_integration(stress):
    days = [date(2025, 1, 1) + timedelta(days=i) for i in range(6)]
    data = {
        "A": SimpleNamespace(
            date_to_idx=dict(zip(days, range(6), strict=True)),
            bars=[SimpleNamespace(open=100, close=100) for _ in days],
        )
    }
    fills = []
    provider = DeliveryExecution(fills, {"A": "id"}, extra_bps=stress)
    orders = {i: {"breadth": {"A": 1} if i == 0 else {}} for i in range(6)}
    nav = engine.run_rotation(
        (data, None, None, None, days),
        orders,
        "breadth_buffer",
        0,
        fills,
        [],
        capital=4 * 10300.0,
        reserve_by_rank=True,
        whole_shares=True,
        review_schedule=engine.daily_rank_first_schedule(days),
        selection_events=[],
        delivery_execution=provider,
    )
    assert [(row[0], row[3], row[4]) for row in fills] == [
        (days[1], "BUY", 99),
        (days[5], "SELL", 99),
    ]
    assert nav[2] == pytest.approx(41200 - fills[0][6])
    assert nav[-1] == pytest.approx(41200 - sum(row[6] for row in fills))
    assert provider.components["demat"] == 20
    assert provider.components["stress"] == D(stress) * 19800 / 20000


def test_reject_same_open_sale_funding():
    fills = [(date(2026, 1, 2), "OPEN", "A", "BUY", 1, 100, 0, "0")]
    execution = DeliveryExecution(fills, {"A": "id"})
    with pytest.raises(ValueError, match="sale proceeds"):
        execution.executor(engine.precommitted.execute)(
            {"B": 1}, 100, {"B": 1}, {"A": (1, 100)}, {"A": 100, "B": 100}, 0
        )
