import pytest
from delivery_cash_wait import PHASES, measure


def test_release_only_after_next_own_open():
    terminal = {k: {"cash_inr": 100} for k in PHASES}
    fills = [
        (1, "OPEN", "X", "BUY", 1, 50, 0, "0"),
        (2, "OPEN", "X", "SELL", 1, 50, 0, "0"),
    ]
    result = measure(range(6), [400] * 7, fills, terminal)
    assert result["sale_wait_over_five"] == 3
    row = result["mean_pct"]
    assert row["sales_today"] == pytest.approx(12.5 / 6)
    assert row["earlier_sales_waiting"] == pytest.approx(25 / 6)
    assert row["initial"] == pytest.approx(250 / 6)
    assert sum(row.values()) == pytest.approx(2 * row["cash"])


def test_sale_cannot_fund_same_open():
    terminal = {k: {"cash_inr": 100} for k in PHASES}
    fills = [
        (1, "OPEN", "X", "SELL", 1, 125, 0, "0"),
        (1, "OPEN", "Y", "BUY", 1, 125, 0, "0"),
    ]
    with pytest.raises(ValueError, match="funding"):
        measure(range(2), [400] * 3, fills, terminal)
