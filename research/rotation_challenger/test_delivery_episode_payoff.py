from datetime import date, timedelta

import pytest
import round_trips
from delivery_episode_payoff import measure, summarize


def test_partial_sale_addition_and_open_balance():
    days = [date(2025, 1, 1) + timedelta(days=i) for i in range(8)]
    orders = [{"breadth": list("ABCDEF")} for _ in days]
    fills = [
        (days[i], "OPEN", s, a, q, p, 1, 0)
        for i, s, a, q, p in [
            (1, "F", "BUY", 4, 10),
            (2, "F", "SELL", 2, 15),
            (4, "F", "BUY", 2, 12),
            (7, "F", "SELL", 4, 13),
            (1, "A", "BUY", 2, 10),
            (4, "A", "SELL", 1, 12),
        ]
    ]
    ledger = round_trips.aggregate(fills, {"A": 15}, 0)
    result = measure(days, orders, fills, fills, ledger)
    row = result["closed"]["remaining/6-20"]
    assert row["net"] == 14
    assert row["fees"] == 4
    assert row["rupee_sessions"] == 41 + 20.5 * 2 + 45.5 * 3
    assert result["open_net"] == 5
    assert result["closed"]["all"]["count"] == 1
    ledger["open_positions"][0]["basis"] += 1
    with pytest.raises(ValueError, match="open mismatch"):
        measure(days, orders, fills, fills, ledger)


def test_transfer_uses_original_rank_and_reconciles():
    days = [date(2025, 1, i) for i in (1, 2, 3)]
    fills = [
        (days[1], "OPEN", "B", "BUY", 2, 5, 1, 0),
        (days[2], "OPEN", "B", "SELL", 2, 4, 1, 0),
    ]
    raw = [(days[1], "OPEN", "A", "BUY", 1, 10, 1, 0), fills[1]]
    ledger = round_trips.aggregate(fills, {}, 0)
    orders = [{"breadth": ["A"]}]
    assert (
        measure(days, orders, raw, fills, ledger)["closed"]["first_five"]["net"] == -4
    )
    ledger["round_trips"][0]["net_pnl"] = 0
    with pytest.raises(ValueError, match="closed mismatch"):
        measure(days, orders, raw, fills, ledger)


def test_concentration_excludes_five_largest_inside_bucket():
    row = summarize([(v, 100, 200, 1) for v in (-4, 0, 1, 2, 3, 4, 5, 6)])
    assert row["net_ex_top_five"] == -3
    assert row["mean_win"] == 3.5
    assert row["mean_nonwin"] == -2
