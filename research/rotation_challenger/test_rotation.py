from datetime import date

import pytest
from rotation import (
    choose,
    industry_leadership_rank,
    peer_relative_rank,
    rolling,
    summary,
    trade_targets,
)


def test_cash_delay_and_integer_fees():
    book = {"A": 10}
    cash, fees, notional = trade_targets(
        book, 0, {"B": 1.0}, {"A": 100, "B": 100}, 1000, 0.005
    )
    assert book == {} and cash == 995 and fees == 5 and notional == 1000
    cash, fees, notional = trade_targets(
        book, cash, {"B": 1.0}, {"B": 100}, cash, 0.005
    )
    assert book == {"B": 9} and cash == pytest.approx(90.5) and fees == 4.5


def test_industry_limit_and_absent_bar():
    assert choose(["A", "B", "C", "D"], {"A": "a", "B": "a", "C": "a", "D": "b"}) == [
        "A",
        "B",
        "D",
    ]
    with pytest.raises(ValueError):
        trade_targets({"A": 10}, 0, {}, {}, 100, 0.001)


def test_industry_leadership_excludes_self_and_counts_weak_peers():
    sectors = dict.fromkeys(("A", "B", "C", "D", "E"), "banks")
    scores = {"A": 0.3, "B": 0.1}
    votes = {"A": True, "B": True, "C": False, "D": False, "E": False}
    base = peer_relative_rank(scores, sectors)
    candidate = industry_leadership_rank(scores, sectors, votes)
    assert candidate["A"] == pytest.approx(0.75 * base["A"] + 0.25 * (1 / 4))
    assert (
        candidate["A"]
        == industry_leadership_rank(scores, sectors, {**votes, "A": False})["A"]
    )


@pytest.mark.parametrize("label", ["banks", "Unknown", "Unclassified", ""])
def test_industry_leadership_preserves_rank_without_qualified_peer_breadth(label):
    votes = dict.fromkeys("ABCD", True)
    if label != "banks":
        votes["E"] = True
    sectors = dict.fromkeys(votes, label)
    scores = {"A": 0.2, "B": 0.25, "C": 0.1}
    assert industry_leadership_rank(scores, sectors, votes) == peer_relative_rank(
        scores, sectors
    )


def test_window_and_peak():
    days = [date(2015 + i // 12, 1 + i % 12, 20) for i in range(37)]
    values = [100, 80] + [100] * 35 + [110]
    assert summary(values, 365)["dd"] == pytest.approx(-20)
    windows = rolling(days, values, 36)
    assert len(windows) == 2
    assert windows[0]["cagr"] == 0
    assert windows[1]["cagr"] == pytest.approx(100 * ((110 / 80) ** (1 / 3) - 1))
