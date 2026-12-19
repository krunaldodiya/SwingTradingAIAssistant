from datetime import date

import pytest
from delivery_deployment import summarize


def test_whole_book_reuses_only_net_cash():
    days = [date(2025, 1, i) for i in (1, 2, 3)]
    orders = {i: {"breadth": ["A"] * n} for i, n in enumerate((1, 2, 0))}
    fills = [
        (days[1], "OPEN", "A", "BUY", 2, 10, 1, "0"),
        (days[1], "OPEN", "A", "BUY", 1, 10, 1, "5"),
        (days[2], "OPEN", "A", "SELL", 1, 12, 1, "0"),
    ]
    result = summarize(days, [100, 100, 98, 103], fills, orders)
    assert [row["cash"] for row in result["initial"]] == [100, 68, 79]
    assert result["initial"][1]["buy_symbols"] == 1
    assert result["at_least_75pct_cash"] == 2
    assert result["shortlist_sizes"] == {0: 1, 1: 1, 2: 1}


def test_inconsistent_balance_rejected():
    day = date(2025, 1, 2)
    with pytest.raises(ValueError, match="invalid account"):
        summarize([day], [100, 90], [], {0: {"breadth": []}})
