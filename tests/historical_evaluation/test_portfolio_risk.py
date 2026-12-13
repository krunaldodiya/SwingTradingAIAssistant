"""Tests for deterministic portfolio risk policy."""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any, cast

import pytest

from swing_trading_ai_assistant.historical_evaluation.portfolio_risk import (
    DEFAULT_MAX_HEAT_PCT,
    EventBlackoutEvidence,
    RiskPolicy,
    build_return_series,
    cap_cash_equity_risk,
    check_entry,
    deployed_notional_at_cost,
    load_event_blackout_evidence,
    normalize_regime_label,
    regime_risk_scale,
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


def test_fixed_unfiltered_weak_taken_full_risk() -> None:
    policy = RiskPolicy(
        allow_unfiltered=True,
        max_sector_positions=None,
        max_correlation=None,
        max_heat_pct=None,
    )
    day = date(2026, 1, 5)
    trade = _trade(
        "W",
        regime="WEAK_OR_DETERIORATING",
        entry=day,
        exit_=date(2026, 1, 9),
        net_r=2.0,
    )
    portfolio = simulate_portfolio([trade], risk_per_trade_pct=1.0, risk_policy=policy)
    assert portfolio["trades_taken"] == 1
    assert portfolio["compounded_return_pct"] == 2.0


def test_normalize_regime_label_none_is_unknown() -> None:
    assert normalize_regime_label(cast(str, None)) == "UNKNOWN"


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


def test_event_blackout_blocks_inside_window_and_fails_closed() -> None:
    policy = RiskPolicy(
        max_sector_positions=None,
        max_correlation=None,
        max_heat_pct=None,
        earnings_blackout_enabled=True,
        earnings_blackout_sessions=3,
    )
    evidence = EventBlackoutEvidence(
        available=True,
        identity="events-sha",
        events={"A": (date(2026, 1, 10),)},
    )
    common = {
        "symbol": "A",
        "regime_label": "HEALTHY_RECOVERY_THRUST",
        "active_symbols": [],
        "sectors": {},
        "returns": {},
        "risk_pct": 1.0,
        "policy": policy,
        "event_evidence": evidence,
    }
    inside = check_entry(entry_session=date(2026, 1, 8), **common)
    assert inside is not None and inside.reason == "EVENT_BLACKOUT"
    outside = check_entry(entry_session=date(2026, 1, 6), **common)
    assert outside is None
    unavailable = check_entry(
        entry_session=date(2026, 1, 8),
        **{**common, "event_evidence": None},
    )
    assert unavailable is not None
    assert unavailable.reason == "EVENT_EVIDENCE_UNAVAILABLE"
    disabled = RiskPolicy(
        max_sector_positions=None,
        max_correlation=None,
        max_heat_pct=None,
        earnings_blackout_enabled=False,
    )
    assert (
        check_entry(
            entry_session=date(2026, 1, 8),
            **{**common, "policy": disabled, "event_evidence": None},
        )
        is None
    )


def test_event_evidence_loader_requires_complete_coverage(tmp_path: Path) -> None:
    directory = tmp_path / "event-blackout"
    directory.mkdir()
    assert not load_event_blackout_evidence(tmp_path, symbols={"A"}).available
    (directory / "events.json").write_text(
        json.dumps(
            {
                "schema": "event-blackout@v1",
                "source": "retained-results-calendar",
                "events": {"A": ["2026-01-10"]},
            }
        )
    )
    loaded = load_event_blackout_evidence(tmp_path, symbols={"A", "B"})
    assert not loaded.available
    assert loaded.reason == "EVENT_EVIDENCE_INCOMPLETE"
    complete = load_event_blackout_evidence(tmp_path, symbols={"A"})
    assert complete.available
    assert complete.events["A"] == (date(2026, 1, 10),)


def test_risk_policy_validation() -> None:
    for kwargs in (
        {"max_sector_positions": 0},
        {"max_correlation": 1.5},
        {"correlation_lookback": 10},
        {"max_heat_pct": 0},
        {"earnings_blackout_sessions": 0},
        {"risk_scaling": "bogus"},
        {"dd_throttle_1_pct": 10.0, "dd_throttle_2_pct": 5.0},
        {"dd_throttle_1_pct": 0.0},
    ):
        with pytest.raises(ValueError):
            RiskPolicy(**cast(Any, kwargs))


def test_regime_vocabulary_mapping() -> None:
    assert normalize_regime_label("RECOVERY_THRUST") == "HEALTHY_RECOVERY_THRUST"
    assert (
        normalize_regime_label("ACTIONABLE_RECOVERY_THRUST")
        == "HEALTHY_RECOVERY_THRUST"
    )
    assert normalize_regime_label("HEALTHY_RECOVERY") == "HEALTHY_RECOVERY_THRUST"
    assert normalize_regime_label("EXTENDED_FROTHY") == "EXTENDED_HIGH_BREADTH"
    assert normalize_regime_label("FROTHY_CAUTION") == "EXTENDED_HIGH_BREADTH"
    assert normalize_regime_label("BEAR_WASHOUT") == "WEAK_OR_DETERIORATING"
    assert normalize_regime_label("DETERIORATING") == "WEAK_OR_DETERIORATING"
    assert normalize_regime_label("NEUTRAL_ROTATION") == "WEAK_OR_DETERIORATING"
    assert normalize_regime_label("WEAK_ANYTHING") == "WEAK_OR_DETERIORATING"
    assert (
        normalize_regime_label("HEALTHY_RECOVERY_THRUST") == "HEALTHY_RECOVERY_THRUST"
    )
    assert normalize_regime_label("EXTENDED_HIGH_BREADTH") == "EXTENDED_HIGH_BREADTH"
    assert normalize_regime_label("WEAK_OR_DETERIORATING") == "WEAK_OR_DETERIORATING"
    assert normalize_regime_label("UNKNOWN") == "UNKNOWN"
    assert normalize_regime_label("GARBAGE") == "UNKNOWN"
    assert normalize_regime_label("") == "UNKNOWN"


def _dynamic_common() -> dict[str, object]:
    policy = RiskPolicy(
        risk_scaling="dynamic",
        max_sector_positions=None,
        max_correlation=None,
        max_heat_pct=None,
    )
    return {
        "symbol": "A",
        "entry_session": date(2026, 1, 5),
        "active_symbols": [],
        "sectors": {},
        "returns": {},
        "risk_pct": 1.0,
        "policy": policy,
    }


def test_dynamic_caution_tight_base_only() -> None:
    common = _dynamic_common()
    assert (
        check_entry(
            regime_label="EXTENDED_HIGH_BREADTH",
            extension_atr=1.5,
            contraction_ratio_5d=0.90,
            **common,
        )
        is None
    )
    for ext, contraction in ((1.51, 0.90), (1.5, 0.91), (None, 0.90), (1.5, None)):
        rejection = check_entry(
            regime_label="EXTENDED_HIGH_BREADTH",
            extension_atr=ext,
            contraction_ratio_5d=contraction,
            **common,
        )
        assert rejection is not None and rejection.reason == "REGIME_CAUTION"
    # Live-vocabulary labels normalise inside check_entry.
    assert (
        check_entry(
            regime_label="EXTENDED_FROTHY",
            extension_atr=1.0,
            contraction_ratio_5d=0.8,
            **common,
        )
        is None
    )
    assert check_entry(regime_label="RECOVERY_THRUST", **common) is None


def test_fixed_mode_caution_still_blocks_tight_base() -> None:
    policy = RiskPolicy(
        max_sector_positions=None, max_correlation=None, max_heat_pct=None
    )
    rejection = check_entry(
        regime_label="EXTENDED_HIGH_BREADTH",
        extension_atr=1.0,
        contraction_ratio_5d=0.8,
        symbol="A",
        entry_session=date(2026, 1, 5),
        active_symbols=[],
        sectors={},
        returns={},
        risk_pct=1.0,
        policy=policy,
    )
    assert rejection is not None and rejection.reason == "REGIME_CAUTION"


def test_regime_risk_scale_values() -> None:
    fixed = RiskPolicy()
    dynamic = RiskPolicy(risk_scaling="dynamic")
    assert (
        regime_risk_scale(fixed, "HEALTHY_RECOVERY_THRUST", tight_base_eligible=False)
        == 1.0
    )
    assert (
        regime_risk_scale(dynamic, "HEALTHY_RECOVERY_THRUST", tight_base_eligible=False)
        == 1.0
    )
    assert (
        regime_risk_scale(dynamic, "EXTENDED_HIGH_BREADTH", tight_base_eligible=True)
        == 0.5
    )
    assert (
        regime_risk_scale(dynamic, "EXTENDED_HIGH_BREADTH", tight_base_eligible=False)
        == 0.0
    )
    assert (
        regime_risk_scale(fixed, "EXTENDED_HIGH_BREADTH", tight_base_eligible=True)
        == 0.0
    )
    assert (
        regime_risk_scale(dynamic, "EXTENDED_FROTHY", tight_base_eligible=True) == 0.5
    )
    assert (
        regime_risk_scale(dynamic, "WEAK_OR_DETERIORATING", tight_base_eligible=True)
        == 0.0
    )
    assert regime_risk_scale(dynamic, "UNKNOWN", tight_base_eligible=True) == 0.0


def test_allow_extended_breadth_admits_caution_but_blocks_weak() -> None:
    policy = RiskPolicy(
        allow_extended_breadth=True,
        max_sector_positions=None,
        max_correlation=None,
        max_heat_pct=None,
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
    assert check_entry(regime_label="EXTENDED_HIGH_BREADTH", **common) is None
    assert check_entry(regime_label="EXTENDED_FROTHY", **common) is None
    assert (
        check_entry(regime_label="WEAK_OR_DETERIORATING", **common).reason
        == "REGIME_BLOCKED"
    )
    assert (
        regime_risk_scale(policy, "EXTENDED_HIGH_BREADTH", tight_base_eligible=False)
        == 1.0
    )
    with pytest.raises(ValueError, match="allow_extended_breadth"):
        RiskPolicy(allow_extended_breadth=cast(Any, "yes"))


def test_regime_risk_scale_respects_allow_unfiltered_and_bull_trend() -> None:
    unfiltered_dyn = RiskPolicy(allow_unfiltered=True, risk_scaling="dynamic")
    no_regime_dyn = RiskPolicy(require_healthy_regime=False, risk_scaling="dynamic")
    for pol in (unfiltered_dyn, no_regime_dyn):
        assert (
            regime_risk_scale(pol, "WEAK_OR_DETERIORATING", tight_base_eligible=False)
            == 1.0
        )
        assert regime_risk_scale(pol, "UNKNOWN", tight_base_eligible=False) == 1.0
        assert (
            regime_risk_scale(pol, "EXTENDED_HIGH_BREADTH", tight_base_eligible=False)
            == 1.0
        )

    assert (
        regime_risk_scale(
            RiskPolicy(risk_scaling="dynamic"),
            "BULL_TREND_POSITIVE",
            tight_base_eligible=True,
        )
        == 0.0
    )
    bull_pol = RiskPolicy(
        allow_bull_trend=True,
        risk_scaling="dynamic",
        max_sector_positions=None,
        max_correlation=None,
        max_heat_pct=None,
    )
    assert (
        check_entry(
            symbol="A",
            regime_label="BULL_TREND_POSITIVE",
            entry_session=date(2026, 1, 5),
            active_symbols=[],
            sectors={},
            returns={},
            risk_pct=1.0,
            policy=bull_pol,
        )
        is None
    )
    assert (
        check_entry(
            symbol="A",
            regime_label="WEAK_OR_DETERIORATING",
            entry_session=date(2026, 1, 5),
            active_symbols=[],
            sectors={},
            returns={},
            risk_pct=1.0,
            policy=bull_pol,
        ).reason
        == "REGIME_BLOCKED"
    )
    assert (
        regime_risk_scale(bull_pol, "BULL_TREND_POSITIVE", tight_base_eligible=False)
        == 1.0
    )
    with pytest.raises(ValueError, match="allow_bull_trend"):
        RiskPolicy(allow_bull_trend=cast(Any, "yes"))


def test_check_entry_uses_explicit_active_heat_pct() -> None:
    policy = RiskPolicy(
        require_healthy_regime=False,
        allow_unfiltered=True,
        max_sector_positions=None,
        max_correlation=None,
        max_heat_pct=5.0,
    )
    # Two open positions each sized at 1.0% (total 2.0%) + 2.0% candidate = 4.0% <= 5.0%
    # (Without active_heat_pct, len(active)*2.0 + 2.0 = 6.0 would falsely block.)
    assert (
        check_entry(
            symbol="CCC",
            regime_label="HEALTHY_BULL_THRUST",
            entry_session=date(2026, 1, 5),
            active_symbols=["AAA", "BBB"],
            sectors={},
            returns={},
            risk_pct=2.0,
            policy=policy,
            active_heat_pct=2.0,
        )
        is None
    )
    rejected = check_entry(
        symbol="CCC",
        regime_label="HEALTHY_BULL_THRUST",
        entry_session=date(2026, 1, 5),
        active_symbols=["AAA"],
        sectors={},
        returns={},
        risk_pct=1.0,
        policy=policy,
        active_heat_pct=4.5,
    )
    assert rejected is not None
    assert rejected.reason == "HEAT_CAP"
    # Non-dyadic ULP boundary (e.g. sum(0.9/100 * 100 for 9) + 0.9 == 9.000000000000002)
    ulp_heat = sum((0.9 / 100.0) * 100.0 for _ in range(9))
    assert (
        check_entry(
            symbol="CCC",
            regime_label="HEALTHY_BULL_THRUST",
            entry_session=date(2026, 1, 5),
            active_symbols=[f"S{i}" for i in range(9)],
            sectors={},
            returns={},
            risk_pct=0.9,
            policy=RiskPolicy(
                require_healthy_regime=False,
                allow_unfiltered=True,
                max_sector_positions=None,
                max_correlation=None,
                max_heat_pct=9.0,
            ),
            active_heat_pct=ulp_heat,
        )
        is None
    )
    for bad_heat in (-1.0, float("nan"), cast(Any, True)):
        with pytest.raises(ValueError, match="active_heat_pct"):
            check_entry(
                symbol="CCC",
                regime_label="HEALTHY_BULL_THRUST",
                entry_session=date(2026, 1, 5),
                active_symbols=["AAA"],
                sectors={},
                returns={},
                risk_pct=1.0,
                policy=policy,
                active_heat_pct=bad_heat,
            )


def test_cash_cap_position_cap_and_min_stop_guard() -> None:
    with pytest.raises(ValueError, match="enforce_cash_cap"):
        RiskPolicy(enforce_cash_cap=cast(Any, "yes"))
    with pytest.raises(ValueError, match="max_position_pct"):
        RiskPolicy(max_position_pct=0.0)
    with pytest.raises(ValueError, match="min_stop_pct"):
        RiskPolicy(min_stop_pct=15.0)

    policy = RiskPolicy(
        allow_unfiltered=True,
        max_sector_positions=None,
        max_correlation=None,
        max_heat_pct=None,
        enforce_cash_cap=True,
        max_position_pct=25.0,
        min_stop_pct=1.0,
    )
    # Gap-down stop < 1% (0.20%) rejected cleanly by MIN_STOP_TOO_TIGHT
    tight_gap = SimulatedTrade(
        symbol="TIGHT",
        signal_session=date(2026, 1, 2),
        entry_session=date(2026, 1, 5),
        exit_session=date(2026, 1, 10),
        entry_price=1000.0,
        stop_price=998.0,
        target_price=0.0,
        exit_price=1050.0,
        exit_reason="TIME_STOP",
        gross_r=25.0,
        net_r=25.0,
        regime_label="BULL_TREND_POSITIVE",
        rs_score=1.0,
    )
    # 2% stop trade with 2% risk would normally deploy 100% cash; 25% max_position_pct caps it to 0.5% risk
    capped_pos = SimulatedTrade(
        symbol="CAP1",
        signal_session=date(2026, 1, 2),
        entry_session=date(2026, 1, 5),
        exit_session=date(2026, 1, 10),
        entry_price=100.0,
        stop_price=98.0,
        target_price=0.0,
        exit_price=102.0,
        exit_reason="TARGET",
        gross_r=1.0,
        net_r=1.0,
        regime_label="BULL_TREND_POSITIVE",
        rs_score=1.0,
    )
    res = simulate_portfolio(
        [tight_gap, capped_pos],
        max_slots=6,
        risk_per_trade_pct=2.0,
        risk_policy=policy,
    )
    assert res["trades_taken"] == 1
    assert res["compounded_return_pct"] == pytest.approx(0.5)
    assert res["risk_rejections"]["MIN_STOP_TOO_TIGHT"] == 1

    # 5 concurrent 25%-capped trades: 5th triggers CASH_CAP after 4 * 25% = 100% cash is deployed
    full_book = [
        SimulatedTrade(
            symbol=f"S{i}",
            signal_session=date(2026, 1, 2),
            entry_session=date(2026, 1, 5),
            exit_session=date(2026, 1, 10),
            entry_price=100.0,
            stop_price=98.0,
            target_price=0.0,
            exit_price=102.0,
            exit_reason="TARGET",
            gross_r=1.0,
            net_r=1.0,
            regime_label="BULL_TREND_POSITIVE",
            rs_score=float(10 - i),
        )
        for i in range(5)
    ]
    cash_res = simulate_portfolio(
        full_book,
        max_slots=6,
        risk_per_trade_pct=2.0,
        risk_policy=policy,
    )
    assert cash_res["trades_taken"] == 4
    assert cash_res["risk_rejections"]["CASH_CAP"] == 1
    assert cash_res["compounded_return_pct"] == pytest.approx(2.0)

    # Non-finite and bool edge cases fail closed in direct helper calls
    for bad in (float("nan"), float("inf"), float("-inf")):
        assert deployed_notional_at_cost(bad, 0.02, 100.0, 95.0) == 0.0
        assert deployed_notional_at_cost(1.0, bad, 100.0, 95.0) == 0.0
        rf, cost, reason = cap_cash_equity_risk(
            entry_base=bad,
            equity=1.0,
            desired_risk_frac=0.02,
            entry_price=100.0,
            stop_price=95.0,
            active_deployed_cost=0.0,
            enforce_cash_cap=True,
            max_position_pct=25.0,
        )
        assert (rf, cost, reason) == (0.0, 0.0, "CASH_CAP")
        rf2, cost2, reason2 = cap_cash_equity_risk(
            entry_base=1.0,
            equity=bad,
            desired_risk_frac=0.02,
            entry_price=100.0,
            stop_price=95.0,
            active_deployed_cost=0.0,
            enforce_cash_cap=False,
            max_position_pct=25.0,
        )
        assert (rf2, cost2, reason2) == (0.0, 0.0, "CASH_CAP")
    rf3, cost3, reason3 = cap_cash_equity_risk(
        entry_base=1.0,
        equity=1.0,
        desired_risk_frac=0.02,
        entry_price=100.0,
        stop_price=95.0,
        active_deployed_cost=float("-inf"),
        enforce_cash_cap=True,
        max_position_pct=25.0,
    )
    assert (rf3, cost3, reason3) == (0.0, 0.0, "CASH_CAP")

    # Small position cap (< 2%) with enforce_cash_cap=False is not misattributed as CASH_CAP
    small_rf, small_cost, small_reason = cap_cash_equity_risk(
        entry_base=1.0,
        equity=1.0,
        desired_risk_frac=0.02,
        entry_price=100.0,
        stop_price=95.0,
        active_deployed_cost=0.0,
        enforce_cash_cap=False,
        max_position_pct=1.0,
    )
    assert small_reason is None and small_cost == pytest.approx(0.01)
    assert small_rf == pytest.approx(0.0005)
