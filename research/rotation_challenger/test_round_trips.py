from datetime import date

import pytest

from round_trips import aggregate


def test_partial_sale_transfer_fees_and_open_exposure_reconcile():
    d1, d2, d3 = date(2020, 1, 1), date(2020, 1, 2), date(2020, 1, 3)
    fills = [
        (d1, "OPEN", "A", "BUY", 10, 100, 1, "0"),
        (d2, "OPEN", "A", "SELL", 4, 100, 0.4, "0"),
        (d2, "OPEN", "A", "BUY", 4, 100, 0.4, "1"),
        (d3, "OPEN", "A", "SELL", 5, 110, 0.55, "1"),
    ]
    result = aggregate(fills, {"A": 110}, 0.001)
    assert result["round_trips"] == []
    assert result["realized_pnl"] == pytest.approx(48.55)
    assert result["unrealized_pnl"] == pytest.approx(48.55)
    assert result["nav"] == pytest.approx(1_000_097.1)
    assert result["open_positions"][0]["quantity"] == 5
    fills.append((d3, "INTRADAY", "A", "SELL", 5, 110, 0.55, "0"))
    closed = aggregate(fills, {}, 0.001)
    assert len(closed["round_trips"]) == 1
    assert closed["round_trips"][0]["net_pnl"] == pytest.approx(97.1)
    assert not closed["open_positions"]
    assert closed["nav"] == pytest.approx(1_000_097.1)


def test_rejects_unmatched_short_and_missing_mark():
    day = date(2020, 1, 1)
    with pytest.raises(ValueError, match="short"):
        aggregate([(day, "OPEN", "A", "SELL", 1, 100, 0, "0")], {}, 0)
    with pytest.raises(ValueError, match="mark"):
        aggregate([(day, "OPEN", "A", "BUY", 1, 100, 0, "0")], {}, 0)


def test_multiple_partial_fills_are_one_instrument_episode():
    day = date(2020, 1, 1)
    later = date(2020, 1, 2)
    fills = [
        (day, "OPEN", "A", "BUY", 2, 100, 0.2, "0"),
        (day, "OPEN", "A", "BUY", 3, 100, 0.3, "0"),
        (later, "OPEN", "A", "SELL", 2, 110, 0.22, "0"),
        (later, "OPEN", "A", "SELL", 3, 110, 0.33, "0"),
    ]
    result = aggregate(fills, {}, 0.001)
    assert len(result["round_trips"]) == 1
    assert result["round_trips"][0]["net_pnl"] == pytest.approx(48.95)
    assert result["nav"] == pytest.approx(1_000_048.95)
