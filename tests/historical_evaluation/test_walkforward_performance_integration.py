from __future__ import annotations

from dataclasses import replace
from datetime import date, timedelta
from typing import Any, cast

import pytest

from swing_trading_ai_assistant.historical_evaluation import (
    walkforward_eval as wf,
)


def _trade(
    symbol: str,
    entry: date,
    exit_: date,
    net_r: float,
) -> wf.SimulatedTrade:
    return wf.SimulatedTrade(
        symbol=symbol,
        signal_session=entry - timedelta(days=1),
        entry_session=entry,
        exit_session=exit_,
        entry_price=100.0,
        stop_price=90.0,
        target_price=120.0,
        exit_price=110.0,
        exit_reason="TARGET",
        gross_r=net_r,
        net_r=net_r,
        regime_label="HEALTHY_RECOVERY_THRUST",
    )


def _sessions() -> list[date]:
    start = date(2026, 1, 5)
    return [start + timedelta(days=i) for i in range(5)]


def test_fixed_risk_reporting_series_preserves_legacy_portfolio_fields() -> None:
    sessions = _sessions()
    trades = [_trade("AAA", sessions[0], sessions[3], 1.0)]
    closes = {"AAA": dict.fromkeys(sessions, 100.0)}
    legacy = wf.simulate_portfolio(
        trades,
        max_slots=2,
        risk_per_trade_pct=1.0,
        ranking_key="fifo",
    )
    reported = wf.simulate_portfolio(
        trades,
        max_slots=2,
        risk_per_trade_pct=1.0,
        ranking_key="fifo",
        closes_by_symbol=closes,
        all_sessions=sessions,
    )
    for key, value in legacy.items():
        if key != "performance_contract":
            assert reported[key] == value, key
    contract = cast(dict[str, Any], reported["performance_contract"])
    assert contract["schema"] == "backtest-performance@v1"
    assert contract["scope"] == "ACCOUNT"
    assert contract["status"] == "COMPLETE"
    metrics = cast(dict[str, Any], contract["metrics"])
    assert metrics["starting_capital_inr"] == 1_000_000.0
    assert metrics["ending_capital_inr"] == 1_010_000.0
    assert metrics["total_return_pct"] == pytest.approx(1.0)
    assert metrics["closed_trades"] == 1
    assert metrics["winning_trades"] == 1
    assert metrics["open_positions"] == 0
    assert metrics["fees_inr"] is None
    assert cast(dict[str, list[str]], contract["unavailable"])["fees_inr"] == [
        "MISSING_LEDGER_FIELD"
    ]
    assert metrics["sessions_with_exposure"] == 3
    assert metrics["time_in_market_pct"] == 60.0
    assert metrics["mean_exposure_pct"] == 6.0
    assert metrics["max_drawdown_pct"] == 0.0
    series = cast(dict[str, Any], contract["series"])
    assert series["basis"] == "CLOSE_MARK_TO_MARKET"
    assert series["nav_inr"] == [
        1_000_000.0,
        1_000_000.0,
        1_000_000.0,
        1_010_000.0,
        1_010_000.0,
    ]
    assert len(series["exposure_pct"]) == 5
    # Legacy fixed-risk MTM remains NOT_RUN (reporting-only canonical series).
    assert cast(dict[str, object], reported["mtm"])["status"] == "NOT_RUN"
    assert legacy["compounded_return_pct"] == reported["compounded_return_pct"]


def test_reported_strategy_summary_contract_and_legacy_calmar_preserved() -> None:
    sessions = _sessions()
    trades = [
        _trade("AAA", sessions[0], sessions[2], 2.0),
        _trade("BBB", sessions[0], sessions[3], -1.0),
        _trade("CCC", sessions[1], sessions[4], 1.0),
    ]
    summary = wf.summarize_trades(trades)
    empty = wf.summarize_trades(())
    assert summary["calmar"] is not None
    assert summary["legacy_calmar_note"]
    contract = cast(dict[str, Any], summary["performance_contract"])
    assert contract["schema"] == "backtest-performance@v1"
    assert contract["scope"] == "STRATEGY_TRADES_ONLY"
    assert contract["status"] == "COMPLETE"
    metrics = cast(dict[str, Any], contract["metrics"])
    assert metrics["closed_trades"] == 3
    assert metrics["winning_trades"] == 2
    assert metrics["losing_trades"] == 1
    assert metrics["total_net_r"] == 2.0
    assert metrics["largest_losing_trade_r"] == -1.0
    assert metrics["net_r_to_max_drawdown_r"] == 2.0
    assert metrics["fees_inr"] is None
    assert contract["series"] is None
    assert cast(dict[str, list[str]], contract["unavailable"])["series"] == [
        "SCOPE_TRADES_ONLY"
    ]
    empty_contract = cast(dict[str, Any], empty["performance_contract"])
    assert empty_contract["scope"] == "STRATEGY_TRADES_ONLY"
    assert empty_contract["status"] == "COMPLETE"
    assert cast(dict[str, Any], empty_contract["metrics"])["closed_trades"] == 0
    assert cast(dict[str, list[str]], empty_contract["unavailable"])[
        "win_rate_pct"
    ] == ["NO_TRADES"]


def test_missing_verified_mark_makes_canonical_partial_without_fallback() -> None:
    sessions = _sessions()
    trades = [_trade("AAA", sessions[0], sessions[3], 1.0)]
    closes = {"AAA": {day: 100.0 for day in sessions if day != sessions[1]}}
    result = wf.simulate_portfolio(
        trades,
        max_slots=2,
        risk_per_trade_pct=1.0,
        ranking_key="fifo",
        closes_by_symbol=closes,
        all_sessions=sessions,
    )
    contract = cast(dict[str, Any], result["performance_contract"])
    assert contract["scope"] == "ACCOUNT"
    assert contract["status"] == "PARTIAL"
    assert contract["series"] is None
    metrics = cast(dict[str, Any], contract["metrics"])
    assert metrics["closed_trades"] == 1
    assert metrics["winning_trades"] == 1
    assert metrics["total_net_r"] == 1.0
    assert metrics["starting_capital_inr"] is None
    assert metrics["max_drawdown_pct"] is None
    assert cast(dict[str, list[str]], contract["unavailable"])["series"] == [
        "MISSING_MARK"
    ]
    assert cast(dict[str, list[str]], contract["unavailable"])["cagr_pct"] == [
        "MISSING_MARK"
    ]
    provenance = cast(dict[str, Any], contract["provenance"])
    assert provenance["missing_mark_session_count"] == 1
    # Missing closes do not alter the fixed-risk legacy account decisions/metrics.
    baseline = wf.simulate_portfolio(
        trades,
        max_slots=2,
        risk_per_trade_pct=1.0,
        ranking_key="fifo",
        closes_by_symbol={"AAA": dict.fromkeys(sessions, 100.0)},
        all_sessions=sessions,
    )
    for key, value in baseline.items():
        if key != "performance_contract":
            assert result[key] == value, key


def test_dynamic_mode_keeps_legacy_mtm_and_adds_canonical_contract() -> None:
    sessions = _sessions()
    trade = _trade("AAA", sessions[0], sessions[3], 1.0)
    policy = wf.RiskPolicy(
        risk_scaling="dynamic",
        max_sector_positions=None,
        max_correlation=None,
        max_heat_pct=None,
    )
    closes = {"AAA": dict.fromkeys(sessions, 100.0)}
    result = wf.simulate_portfolio(
        [trade],
        max_slots=2,
        risk_per_trade_pct=1.0,
        ranking_key="fifo",
        risk_policy=policy,
        closes_by_symbol=closes,
        all_sessions=sessions,
    )
    legacy_mtm = cast(dict[str, Any], result["mtm"])
    assert legacy_mtm["status"] == "OK"
    assert legacy_mtm["points"] == 5
    assert legacy_mtm["rf_basis_label"] == "CONFIGURED_ASSUMPTION_UNSOURCED"
    contract = cast(dict[str, Any], result["performance_contract"])
    assert contract["status"] == "COMPLETE"
    assert cast(dict[str, Any], contract["metrics"])["ending_capital_inr"] == (
        1_010_000.0
    )
    provenance = cast(dict[str, Any], contract["provenance"])
    risk_free = cast(dict[str, Any], provenance["risk_free"])
    assert risk_free["rf_annual_pct"] == 6.5
    assert risk_free["rf_basis"] == "CONFIGURED_ASSUMPTION"


def test_compact_table_exposes_canonical_rows_and_legends() -> None:
    sessions = _sessions()
    trades = [_trade("AAA", sessions[0], sessions[3], 1.0)]
    portfolio = wf.simulate_portfolio(
        trades,
        max_slots=2,
        risk_per_trade_pct=1.0,
        ranking_key="fifo",
        closes_by_symbol={"AAA": dict.fromkeys(sessions, 100.0)},
        all_sessions=sessions,
    )
    summary = wf.summarize_trades(trades)
    report: dict[str, object] = {
        "schema": wf.WALKFORWARD_EVAL_SCHEMA,
        "universe_scope": "ALL_ADJUSTED",
        "window_start": sessions[0].isoformat(),
        "window_end": sessions[-1].isoformat(),
        "split_date": "2026-07-01",
        "data_provenance": {"membership_basis": "POINT_IN_TIME_SNAPSHOTS"},
        "strategies": {
            "pure_pa_smc_20d_pb": {
                "overall": summary,
                "in_sample": summary,
                "out_of_sample": summary,
                "portfolio": portfolio,
                "performance_contract": summary["performance_contract"],
            }
        },
    }
    table = wf.format_walkforward_table(report)
    assert "Canonical backtest-performance@v1" in table
    assert "canonical ACCOUNT COMPLETE" in table
    assert "canonical STRATEGY_TRADES_ONLY COMPLETE" in table
    assert "canonical trades closed" in table
    assert "RF 6.5% basis CONFIGURED_ASSUMPTION" in table
    assert "benchmark BENCHMARK_UNAVAILABLE" in table
    assert "canonical unavailable daily fields" not in table
    missing_table = wf.format_walkforward_table(
        {
            **report,
            "strategies": {
                "pure_pa_smc_20d_pb": {
                    "overall": summary,
                    "in_sample": summary,
                    "out_of_sample": summary,
                }
            },
        }
    )
    assert "canonical STRATEGY_TRADES_ONLY COMPLETE" in missing_table
    assert "canonical unavailable daily fields" not in missing_table


def test_portfolio_without_daily_history_is_partial_with_trade_metrics() -> None:
    sessions = _sessions()
    trades = [_trade("AAA", sessions[0], sessions[3], 1.0)]
    result = wf.simulate_portfolio(
        trades,
        max_slots=2,
        risk_per_trade_pct=1.0,
        ranking_key="fifo",
    )
    contract = cast(dict[str, Any], result["performance_contract"])
    assert contract["scope"] == "ACCOUNT"
    assert contract["status"] == "PARTIAL"
    assert contract["series"] is None
    assert contract["unavailable"]["series"] == ["MISSING_DAILY_SERIES"]
    metrics = cast(dict[str, Any], contract["metrics"])
    assert metrics["starting_capital_inr"] is None
    assert metrics["closed_trades"] == 1
    assert metrics["winning_trades"] == 1
    assert metrics["total_net_r"] == 1.0


def test_fixed_risk_reporting_series_handles_over_100pct_exposure_without_abort() -> (
    None
):
    sessions = _sessions()
    tight_trade = replace(
        _trade("AAA", sessions[0], sessions[3], 2.0),
        stop_price=99.5,
        exit_price=101.0,
        gross_r=2.0,
    )
    closes = {"AAA": dict.fromkeys(sessions, 100.0)}
    legacy = wf.simulate_portfolio(
        [tight_trade],
        max_slots=1,
        risk_per_trade_pct=1.0,
        ranking_key="fifo",
    )
    reported = wf.simulate_portfolio(
        [tight_trade],
        max_slots=1,
        risk_per_trade_pct=1.0,
        ranking_key="fifo",
        closes_by_symbol=closes,
        all_sessions=sessions,
    )
    for key, value in legacy.items():
        if key != "performance_contract":
            assert reported[key] == value, key
    contract = cast(dict[str, Any], reported["performance_contract"])
    assert contract["status"] == "COMPLETE"
    series = cast(dict[str, Any], contract["series"])
    assert series["cash_inr"][0] == pytest.approx(-1_000_000.0)
    assert series["exposure_pct"][0] == pytest.approx(200.0)
    metrics = cast(dict[str, Any], contract["metrics"])
    assert metrics["maximum_exposure_pct"] == pytest.approx(200.0)
    assert metrics["mean_exposure_pct"] == pytest.approx(120.0)
    assert metrics["mean_idle_cash_pct"] == pytest.approx(-20.0)


def test_nonpositive_equity_reporting_fails_closed_without_aborting() -> None:
    sessions = _sessions()
    first = _trade("AAA", sessions[0], sessions[1], -2.0)
    second = _trade("BBB", sessions[2], sessions[3], 1.0)
    closes = {symbol: dict.fromkeys(sessions, 100.0) for symbol in ("AAA", "BBB")}
    legacy = wf.simulate_portfolio(
        [first, second],
        max_slots=2,
        risk_per_trade_pct=100.0,
        ranking_key="fifo",
    )
    reported = wf.simulate_portfolio(
        [first, second],
        max_slots=2,
        risk_per_trade_pct=100.0,
        ranking_key="fifo",
        closes_by_symbol=closes,
        all_sessions=sessions,
    )
    for key, value in legacy.items():
        if key != "performance_contract":
            assert reported[key] == value, key
    contract = cast(dict[str, Any], reported["performance_contract"])
    assert contract["scope"] == "ACCOUNT"
    assert contract["status"] == "PARTIAL"
    assert contract["series"] is None
    assert cast(dict[str, list[str]], contract["unavailable"])["series"] == [
        "NON_POSITIVE_NAV"
    ]
    assert cast(dict[str, list[str]], contract["unavailable"])["cagr_pct"] == [
        "NON_POSITIVE_NAV"
    ]
    metrics = cast(dict[str, Any], contract["metrics"])
    assert metrics["starting_capital_inr"] is None
    assert metrics["max_drawdown_pct"] is None
    assert metrics["closed_trades"] == 2
    assert metrics["winning_trades"] == 0
    assert metrics["losing_trades"] == 2
    assert metrics["total_net_r"] == pytest.approx(-1.0)


def test_strategy_and_portfolio_contracts_share_configured_rf_basis() -> None:
    sessions = _sessions()
    trades = [_trade("AAA", sessions[0], sessions[3], 1.0)]
    default_summary = wf.summarize_trades(trades)
    default_contract = cast(dict[str, Any], default_summary["performance_contract"])
    default_prov = cast(dict[str, Any], default_contract["provenance"])
    assert default_prov["risk_free"] == {
        "rf_annual_pct": 6.5,
        "rf_basis": "CONFIGURED_ASSUMPTION",
        "basis": "scalar_annual_rate_converted_to_daily",
    }
    note = default_prov["risk_free_note"]
    assert isinstance(note, str)
    assert "legacy" in note
    assert "unsourced" in note
    portfolio = wf.simulate_portfolio(
        trades,
        max_slots=2,
        risk_per_trade_pct=1.0,
        ranking_key="fifo",
        closes_by_symbol={"AAA": dict.fromkeys(sessions, 100.0)},
        all_sessions=sessions,
    )
    portfolio_contract = cast(dict[str, Any], portfolio["performance_contract"])
    assert (
        cast(dict[str, Any], portfolio_contract["provenance"])["risk_free"]
        == default_prov["risk_free"]
    )
    zero_summary = wf.summarize_trades(trades, rf_annual_pct=0.0)
    zero_contract = cast(dict[str, Any], zero_summary["performance_contract"])
    zero_prov = cast(dict[str, Any], zero_contract["provenance"])
    assert zero_prov["risk_free"] == {
        "rf_annual_pct": 0.0,
        "rf_basis": "ZERO_RATE",
        "basis": "scalar_annual_rate_converted_to_daily",
    }
    assert zero_prov["risk_free_note"] is None
    for contract in (default_contract, portfolio_contract, zero_contract):
        fingerprint = cast(dict[str, Any], contract["provenance"])["data_fingerprint"]
        assert fingerprint["basis"] == "CANONICAL_CONTRACT_INPUTS_SHA256"
        assert len(fingerprint["sha256"]) == 64
