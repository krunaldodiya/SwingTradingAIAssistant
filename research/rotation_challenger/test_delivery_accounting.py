from fractions import Fraction
from types import SimpleNamespace

import pytest
from delivery_accounting import closeout, liquidation_reserve


def test_aggregate_liquidation_and_existing_debit():
    book = {"A": 250}
    prices = {"A": 100}
    charge, fractional = liquidation_reserve(book, prices, set(), 0)
    assert charge == pytest.approx(73.13515)
    assert fractional == 0
    assert liquidation_reserve(book, prices, {"A"}, 0)[0] == pytest.approx(
        charge - 23.60
    )
    assert liquidation_reserve(book, prices, set(), 25)[0] == pytest.approx(
        charge + 31.25
    )
    assert liquidation_reserve({"A": Fraction(1, 2)}, prices, set(), 0) == (0, 50)


def test_split_transfer_and_sale_reconcile_before_exit_cost():
    data = {
        "A": SimpleNamespace(date_to_idx={1: 0}, bars=[SimpleNamespace(close=100)]),
        "B": SimpleNamespace(date_to_idx={3: 0}, bars=[SimpleNamespace(close=50)]),
    }
    fills = [
        (1, "OPEN", "A", "BUY", 10, 100, 5, "0"),
        (3, "OPEN", "B", "SELL", 5, 50, 25, "0"),
    ]
    args = (
        [1, 2, 3],
        data,
        [2000, 1995, 1995, 1970],
        fills,
        0,
        {2: {"A": 2}},
        {2: {"A": "B"}},
        {2: {"B": 50}},
    )
    with pytest.raises(ValueError, match="unverified"):
        closeout(*args, {})
    values, ledger = closeout(*args, {2: {"B": 50}})
    assert [r[1] for r in ledger] == [995, 995, 1220]
    assert values[1] == values[2]
    assert values[-1] == pytest.approx(
        1970 - liquidation_reserve({"B": 15}, {"B": 50}, {"B"}, 0)[0]
    )
    args[2][-1] += 1
    with pytest.raises(ValueError, match="reconcile"):
        closeout(*args, {2: {"B": 50}})


def test_fee_reserve_is_released_on_sale_and_profit_bridge_includes_transfer():
    days = [1, 2, 3]
    data = {
        "A": SimpleNamespace(date_to_idx={1: 0}, bars=[SimpleNamespace(close=120)]),
        "B": SimpleNamespace(
            date_to_idx={2: 0, 3: 1},
            bars=[SimpleNamespace(close=60), SimpleNamespace(close=63)],
        ),
    }
    fills = [
        (1, "OPEN", "A", "BUY", 10, 100, 5, "0"),
        (3, "OPEN", "B", "SELL", 20, 65, 25, "0"),
    ]
    net, rows = closeout(
        days,
        data,
        [2000, 2195, 2195, 2270],
        fills,
        0,
        {2: {"A": 2}},
        {2: {"A": "B"}},
        {},
        {},
    )
    assert rows[0][8] == 200
    assert rows[-1][7:10] == [300, -200, 25]
    assert rows[-1][10] == pytest.approx(-rows[-2][3])
    assert net[-1] == 2270
    assert rows[-1][-1] == 0


def test_group_fills_excludes_outside_window_and_invalid_phases():
    with pytest.raises(ValueError, match="outside scored"):
        closeout(
            [1],
            {},
            [100, 100],
            [(2, "OPEN", "A", "BUY", 1, 50, 2, "0")],
            0,
            {},
            {},
            {},
            {},
        )
    with pytest.raises(ValueError, match="invalid delivery"):
        closeout(
            [1],
            {},
            [100, 100],
            [(1, "CLOSE", "A", "BUY", 1, 50, 2, "0")],
            0,
            {},
            {},
            {},
            {},
        )
