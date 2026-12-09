"""Tests for deterministic portfolio risk policy."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from swing_trading_ai_assistant.historical_evaluation.portfolio_risk import (
    DEFAULT_MAX_HEAT_PCT,
    RiskPolicy,
    build_return_series,
    check_entry,
)
from swing_trading_ai_assistant.historical_evaluation.walkforward_eval import (
    SimulatedTrade,
    simulate_portfolio,
)


def _trade(
    symbol: str,
    *,
    regime: str = "HEALTHY_RECOVERY_THRUST",
    entry: date = date(2026, 1, 5),
    exit_: date = date(2026, 1, 10),
    net_r: float = 1.0,
) -> SimulatedTrade:
    return SimulatedTrade(
        symbol=symbol,
        signal_session=entry - timedelta(days=1),
        entry_session=entry,
        exit_session=exit_,
        entry_price=100.0,
        stop_price=95.0,
        target_price=115.0,
        exit_price=105.0,
        exit_reason="TARGET",
        gross_r=net_r,
        net_r=net_r,
        regime_label=regime,
        rs_score=1.0,
    )


def test_regime_policy_blocks_caution_and_weak_regimes() -> None:
    policy = RiskPolicy(
        max_sector_positions=None, max_correlation=None, max_heat_pct=None
    )
    common = {
        "symbol": "A",
        "entry_session": date(2026, 1, 5),
        "active_symbols": [],
        "sectors": {},
        "returns": {},
        "risk_pct": 1.0,
        "policy": policy,
    }
    assert (
        check_entry(regime_label="WEAK_OR_DETERIORATING", **common).reason
        == "REGIME_BLOCKED"
    )
    assert (
        check_entry(regime_label="EXTENDED_HIGH_BREADTH", **common).reason
        == "REGIME_CAUTION"
    )
    assert check_entry(regime_label="HEALTHY_RECOVERY_THRUST", **common) is None
    override = RiskPolicy(
        allow_unfiltered=True,
        max_sector_positions=None,
        max_correlation=None,
        max_heat_pct=None,
    )
    assert (
        check_entry(
            regime_label="WEAK_OR_DETERIORATING",
            **{**common, "policy": override},
        )
        is None
    )


def test_sector_heat_and_correlation_caps() -> None:
    sector_policy = RiskPolicy(
        max_sector_positions=2, max_correlation=None, max_heat_pct=None
    )
    sectors = {"A": "Tech", "B": "Tech", "C": "Tech"}
    rejection = check_entry(
        symbol="C",
        regime_label="HEALTHY_RECOVERY_THRUST",
        entry_session=date(2026, 1, 5),
        active_symbols=["A", "B"],
        sectors=sectors,
        returns={},
        risk_pct=1.0,
        policy=sector_policy,
    )
    assert rejection is not None and rejection.reason == "SECTOR_CAP"

    heat_policy = RiskPolicy(
        max_sector_positions=None, max_correlation=None, max_heat_pct=20.0
    )
    rejection = check_entry(
        symbol="C",
        regime_label="HEALTHY_RECOVERY_THRUST",
        entry_session=date(2026, 1, 5),
        active_symbols=[f"S{i}" for i in range(10)],
        sectors={},
        returns={},
        risk_pct=2.0,
        policy=heat_policy,
    )
    assert rejection is not None and rejection.reason == "HEAT_CAP"
    assert DEFAULT_MAX_HEAT_PCT == 20.0

    start = date(2026, 1, 1)
    candidate = {start + timedelta(days=i): 0.01 * (i % 3) for i in range(60)}
    active = {start + timedelta(days=i): 0.01 * (i % 3) for i in range(60)}
    corr_policy = RiskPolicy(
        max_sector_positions=None, max_correlation=0.85, max_heat_pct=None
    )
    rejection = check_entry(
        symbol="A",
        regime_label="HEALTHY_RECOVERY_THRUST",
        entry_session=start + timedelta(days=59),
        active_symbols=["B"],
        sectors={},
        returns={"A": candidate, "B": active},
        risk_pct=1.0,
        policy=corr_policy,
    )
    assert rejection is not None and rejection.reason == "CORRELATION_CAP"
    unavailable = check_entry(
        symbol="A",
        regime_label="HEALTHY_RECOVERY_THRUST",
        entry_session=start + timedelta(days=59),
        active_symbols=["MISSING"],
        sectors={},
        returns={"A": candidate},
        risk_pct=1.0,
        policy=corr_policy,
    )
    assert unavailable is not None
    assert unavailable.reason == "CORRELATION_UNAVAILABLE"


def test_build_return_series_and_portfolio_rejections() -> None:
    start = date(2026, 1, 1)
    closes = {
        "A": {start + timedelta(days=i): 100.0 + i for i in range(30)},
        "B": {start + timedelta(days=i): 100.0 + i for i in range(30)},
    }
    returns = build_return_series(closes, lookback=20)
    assert len(returns["A"]) == 29

    trades = [
        _trade("WEAK", regime="WEAK_OR_DETERIORATING"),
        _trade("GOOD"),
    ]
    result = simulate_portfolio(
        trades,
        risk_policy=RiskPolicy(
            max_sector_positions=None,
            max_correlation=None,
            max_heat_pct=None,
        ),
        sectors={"WEAK": "Tech", "GOOD": "Tech"},
        returns={},
    )
    assert result["trades_taken"] == 1
    assert result["risk_rejections"] == {"REGIME_BLOCKED": 1}
    assert result["risk_policy"] is not None


def test_risk_policy_validation() -> None:
    for kwargs in (
        {"max_sector_positions": 0},
        {"max_correlation": 1.5},
        {"correlation_lookback": 10},
        {"max_heat_pct": 0},
    ):
        with pytest.raises(ValueError):
            RiskPolicy(**kwargs)
