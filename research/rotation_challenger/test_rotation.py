from datetime import date, timedelta
from types import SimpleNamespace

import pytest
import signal_funnel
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


def correlation_fixture_series(days, returns):
    close = 100.0
    bars = [SimpleNamespace(session=days[0], close=close)]
    for day, change in zip(days[1:], returns, strict=True):
        close *= 1 + change
        bars.append(SimpleNamespace(session=day, close=close))
    return SimpleNamespace(
        bars=bars,
        date_to_idx={bar.session: idx for idx, bar in enumerate(bars)},
    )


def test_correlation_shortlist_keeps_order_and_industry_limits_with_gaps():
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(61)]
    changes = [-0.015, 0.025] * 30
    opposite = [0.01, -0.02] * 30
    data = {
        "A": correlation_fixture_series(days, changes),
        "B": correlation_fixture_series(days, changes),
        "C": correlation_fixture_series(days, opposite),
        "D": correlation_fixture_series(days, opposite),
        "GAP": correlation_fixture_series(days[:30] + days[31:], changes[:-1]),
        "FLAT": correlation_fixture_series(days, [0.0] * 60),
        "EVENT": correlation_fixture_series(days, changes),
    }
    industries = {
        "A": "banks",
        "B": "autos",
        "C": "banks",
        "D": "banks",
        "GAP": "tech",
        "FLAT": "tech",
        "EVENT": "autos",
    }
    selected, audit = signal_funnel.correlation_shortlist(
        data, industries, data, days, {"EVENT"}
    )
    assert selected == ["A", "C", "GAP", "FLAT", "EVENT"]
    assert audit["correlation_rejections"] == [
        {
            "candidate": "B",
            "pairs": [
                {
                    "selected": "A",
                    "pearson": pytest.approx(1.0),
                    "cross_industry": True,
                }
            ],
        }
    ]
    assert audit["pair_counts"] == {
        "measurable": 2,
        "missing": 4,
        "constant": 4,
        "uncertain": 4,
        "unmeasurable": 9,
    }


def test_correlation_window_ignores_future_and_rejects_misalignment():
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(62)]
    changes = [-0.02, 0.03] * 30
    original = correlation_fixture_series(days[:-1], changes)
    for future_change in (-0.99, 100.0):
        extended = correlation_fixture_series(days, changes + [future_change])
        assert signal_funnel.aligned_eq_returns(extended, days[:-1]) == (
            signal_funnel.aligned_eq_returns(original, days[:-1])
        )
    assert signal_funnel.aligned_eq_returns(original, days[1:])[0] == "missing"
    assert signal_funnel.aligned_eq_returns(original, days[:-2])[0] == "missing"


@pytest.mark.parametrize(("value", "expected"), [(0.69999, ["A", "B"]), (0.70, ["A"])])
def test_correlation_threshold_includes_boundary(monkeypatch, value, expected):
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(61)]
    data = dict.fromkeys("AB", correlation_fixture_series(days, [-0.01, 0.04] * 30))
    monkeypatch.setattr(signal_funnel, "correlation", lambda *_: value)
    chosen, _ = signal_funnel.correlation_shortlist(
        ["A", "B"], {"A": "banks", "B": "autos"}, data, days, set()
    )
    assert chosen == expected
