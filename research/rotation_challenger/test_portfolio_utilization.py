from datetime import date
from types import SimpleNamespace

import pytest
from portfolio_utilization import reconstruct, summarize


def test_cash_exposure_and_internal_transfer():
    days = [date(2020, 1, 2), date(2020, 1, 3)]
    series = SimpleNamespace(
        date_to_idx={d: i for i, d in enumerate(days)},
        bars=[SimpleNamespace(close=10), SimpleNamespace(close=12)],
    )
    cross = (days, {days[0]: 3})

    def fill(day, side, quantity, sleeve):
        return {
            "day": str(day),
            "phase": "OPEN",
            "symbol": "A",
            "side": side,
            "quantity": quantity,
            "price": 10,
            "fee": 1,
            "sleeve": sleeve,
        }

    fills = [
        fill(days[0], "BUY", 10, "a"),
        fill(days[1], "SELL", 5, "a"),
        fill(days[1], "BUY", 5, "b"),
    ]
    rows = reconstruct(days, {"A": series}, cross, fills, 0)
    assert rows[0]["cash"] == 999899
    assert rows[1]["cash"] == 999897
    assert rows[1]["nav"] == 1000017
    assert [r["new_entries"] for r in rows] == [1, 0]
    assert rows[1]["holdings"] == 1
    assert summarize(rows)["new_entries"] == 1


def test_rejects_unfunded_or_short_positions():
    day = date(2020, 1, 2)
    fill = {
        "day": str(day),
        "phase": "OPEN",
        "symbol": "A",
        "side": "SELL",
        "quantity": 1,
        "price": 10,
        "fee": 0,
        "sleeve": "a",
    }
    with pytest.raises(ValueError, match="negative position"):
        reconstruct([day], {}, ([day], {}), [fill], 0)
