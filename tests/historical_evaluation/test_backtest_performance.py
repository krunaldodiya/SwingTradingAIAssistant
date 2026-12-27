from __future__ import annotations

import json
import math
import statistics
from datetime import date, timedelta
from typing import Any

import pytest

from swing_trading_ai_assistant.historical_evaluation import (
    backtest_performance as bp,
)


def _daily(
    navs: list[float],
    *,
    start: date = date(2025, 1, 2),
    invested: list[float] | None = None,
    cash: list[float] | None = None,
) -> list[dict[str, object]]:
    rows = []
    for i, nav in enumerate(navs):
        inv = invested[i] if invested is not None else 750.0
        csh = cash[i] if cash is not None else nav - inv
        rows.append(
            {
                "session_date": start + timedelta(days=i),
                "nav_inr": nav,
                "invested_inr": inv,
                "cash_inr": csh,
            }
        )
    return rows


def _trade(net_pnl: float | None = None, net_r: float | None = None, **kw: Any):
    row: dict[str, Any] = {}
    if net_pnl is not None:
        row["net_pnl_inr"] = net_pnl
    if net_r is not None:
        row["net_r"] = net_r
    row.update(kw)
    return row


def _meta() -> dict[str, Any]:
    return {
        "benchmark_id": "NIFTY_500_TRI",
        "source": "test-fixture official total-return responses",
        "source_url": "https://example.invalid/official-tri",
        "sha256": "a" * 64,
        "basis": "TOTAL_RETURN",
        "portfolio_basis": "PRICE_RETURN_EXCLUDING_CASH_DIVIDENDS",
    }


def _all_finite(value: object) -> bool:
    if isinstance(value, bool) or value is None or isinstance(value, str):
        return True
    if isinstance(value, (int, float)):
        return math.isfinite(float(value))
    if isinstance(value, dict):
        return all(_all_finite(v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return all(_all_finite(v) for v in value)
    return True


def test_basic_account_path_formulas_drawdown_exposure_and_partial_period():
    daily = _daily(
        [1100.0, 990.0, 1100.0],
        invested=[800.0, 700.0, 0.0],
        cash=[300.0, 290.0, 1100.0],
    )
    trades = [
        _trade(
            100.0,
            1.0,
            entry_session="2025-01-01",
            exit_session="2025-01-02",
            symbol="A",
            holding_sessions=1,
        ),
        _trade(
            -50.0,
            -0.5,
            entry_session="2025-01-02",
            exit_session="2025-01-03",
            symbol="B",
            holding_sessions=2,
        ),
        _trade(
            0.0,
            0.0,
            entry_session="2025-01-03",
            exit_session="2025-01-04",
            symbol="C",
        ),
    ]
    result = bp.compute_performance(
        scope="ACCOUNT",
        starting_capital_inr=1000.0,
        daily_rows=daily,
        trades=trades,
        open_positions=1,
        fills=5,
        fees_inr=12.0,
        turnover_inr=2000.0,
        rf_annual_pct=0.0,
    )
    assert result["schema"] == "backtest-performance@v1"
    assert result["scope"] == "ACCOUNT"
    assert result["status"] == "COMPLETE"
    assert _all_finite(result)
    assert json.loads(json.dumps(result, allow_nan=False)) == result
    m = result["metrics"]
    assert m["starting_capital_inr"] == 1000.0
    assert m["ending_capital_inr"] == 1100.0
    assert m["net_profit_inr"] == 100.0
    assert m["total_return_pct"] == pytest.approx(10.0)
    assert m["evaluation_sessions"] == 3
    assert m["calendar_days_inclusive"] == 3
    assert m["cagr_pct"] == pytest.approx(100 * ((1.1) ** (365.25 / 3) - 1))
    assert m["partial_period"] is True
    assert m["fees_inr"] == 12.0
    assert m["turnover_inr"] == 2000.0
    assert m["open_positions"] == 1
    assert m["fills"] == 5
    assert m["max_drawdown_pct"] == pytest.approx(-10.0)
    assert m["max_drawdown_inr"] == pytest.approx(-110.0)
    assert m["drawdown_peak_date"] == "2025-01-02"
    assert m["drawdown_peak_is_initial_capital"] is False
    assert m["drawdown_trough_date"] == "2025-01-03"
    assert m["drawdown_recovery_date"] == "2025-01-04"
    assert m["drawdown_recovered"] is True
    assert m["drawdown_peak_to_trough_sessions"] == 1
    assert m["drawdown_trough_to_recovery_sessions"] == 1
    assert m["drawdown_peak_to_recovery_sessions"] == 2
    assert len(m["top_drawdown_episodes"]) == 1
    episode = m["top_drawdown_episodes"][0]
    assert episode["depth_pct"] == pytest.approx(-10.0)
    assert episode["peak_date"] == "2025-01-02"
    assert episode["trough_date"] == "2025-01-03"
    assert episode["recovery_date"] == "2025-01-04"
    assert episode["peak_is_initial_capital"] is False
    assert episode["recovered"] is True
    assert episode["peak_to_trough_sessions"] == 1
    assert episode["trough_to_recovery_sessions"] == 1
    assert episode["peak_to_recovery_sessions"] == 2
    returns = [1100 / 1000 - 1, 990 / 1100 - 1, 1100 / 990 - 1]
    assert math.prod(1.0 + r for r in returns) - 1.0 == pytest.approx(0.10)
    assert m["annualized_volatility_pct"] == pytest.approx(
        100 * math.sqrt(252) * statistics.stdev(returns)
    )
    assert m["ulcer_index_pct"] == pytest.approx(math.sqrt(100 / 3))
    assert m["worst_day_return_pct"] == pytest.approx(100 * min(returns))
    assert m["sharpe_ratio"] == pytest.approx(
        math.sqrt(252) * statistics.fmean(returns) / statistics.stdev(returns)
    )
    downside = math.sqrt(statistics.fmean(min(0.0, r) ** 2 for r in returns))
    assert m["sortino_ratio"] == pytest.approx(
        math.sqrt(252) * statistics.fmean(returns) / downside
    )
    assert m["calmar_ratio"] == pytest.approx(m["cagr_pct"] / 10.0)
    assert m["cvar_95_daily_pct"] is None
    assert result["unavailable"]["cvar_95_daily_pct"] == ["INSUFFICIENT_HISTORY"]
    assert m["closed_trades"] == 3
    assert m["winning_trades"] == 1
    assert m["losing_trades"] == 1
    assert m["breakeven_trades"] == 1
    assert m["win_rate_pct"] == pytest.approx(100 / 3)
    assert m["profit_factor"] == pytest.approx(2.0)
    assert m["payoff_ratio"] == pytest.approx(2.0)
    assert m["expectancy_per_trade_inr"] == pytest.approx(50 / 3)
    assert m["average_winning_trade_inr"] == pytest.approx(100.0)
    assert m["average_losing_trade_inr"] == pytest.approx(-50.0)
    assert m["median_winning_trade_inr"] == pytest.approx(100.0)
    assert m["median_losing_trade_inr"] == pytest.approx(-50.0)
    assert m["largest_winning_trade_inr"] == 100.0
    assert m["largest_losing_trade_inr"] == -50.0
    assert m["longest_losing_streak_trades"] == 1
    assert m["longest_winning_streak_trades"] == 1
    assert m["longest_losing_streak_days"] == 1
    assert m["longest_losing_streak_months"] == 0
    assert m["average_holding_sessions"] is None
    assert result["unavailable"]["average_holding_sessions"] == [
        "MISSING_HOLDING_DATES"
    ]
    assert m["sessions_with_exposure"] == 2
    assert m["time_in_market_pct"] == pytest.approx(200 / 3)
    assert m["mean_exposure_pct"] == pytest.approx((800 / 1100 + 700 / 990) * 100 / 3)
    assert m["median_exposure_pct"] == pytest.approx(
        statistics.median([800 / 1100 * 100, 700 / 990 * 100, 0.0])
    )
    assert m["minimum_exposure_pct"] == 0.0
    assert m["maximum_exposure_pct"] == pytest.approx(800 / 1100 * 100)
    assert m["mean_idle_cash_pct"] == pytest.approx(
        ((300 / 1100) + (290 / 990) + 1.0) * 100 / 3
    )
    assert m["total_net_r"] == pytest.approx(0.5)
    assert m["profit_factor_r"] == pytest.approx(2.0)
    assert m["payoff_ratio_r"] == pytest.approx(2.0)
    assert m["expectancy_r"] == pytest.approx(0.5 / 3)
    assert m["average_winning_trade_r"] == pytest.approx(1.0)
    assert m["average_losing_trade_r"] == pytest.approx(-0.5)
    assert m["largest_winning_trade_r"] == 1.0
    assert m["largest_losing_trade_r"] == -0.5
    assert m["max_drawdown_r"] == pytest.approx(-0.5)
    assert m["net_r_to_max_drawdown_r"] == pytest.approx(1.0)
    series = result["series"]
    assert series["basis"] == "CLOSE_MARK_TO_MARKET"
    assert series["starting_capital_inr"] == 1000.0
    assert series["session_dates"] == ["2025-01-02", "2025-01-03", "2025-01-04"]
    assert series["nav_inr"] == [1100.0, 990.0, 1100.0]
    assert series["invested_inr"] == [800.0, 700.0, 0.0]
    assert series["cash_inr"] == [300.0, 290.0, 1100.0]
    assert series["exposure_pct"] == pytest.approx(
        [800 / 1100 * 100, 700 / 990 * 100, 0.0]
    )
    assert series["drawdown_pct"] == pytest.approx([0.0, -10.0, 0.0])
    monthly = result["period_returns"]["monthly_returns"]
    assert monthly[0]["period"] == "2025-01"
    assert monthly[0]["start_date"] == "2025-01-02"
    assert monthly[0]["end_date"] == "2025-01-04"
    assert monthly[0]["sessions"] == 3
    assert monthly[0]["return_pct"] == pytest.approx(10.0)
    assert monthly[0]["partial_period"] is True
    annual = result["period_returns"]["annual_returns"]
    assert annual[0]["period"] == "2025"
    assert annual[0]["sessions"] == 3
    assert annual[0]["return_pct"] == pytest.approx(10.0)
    assert annual[0]["partial_period"] is True
    assert m["worst_month_return_pct"] == pytest.approx(10.0)
    prov = result["provenance"]
    assert prov["metric_contract_version"] == "backtest-performance@v1"
    assert prov["periodicity"] == "SESSION"
    assert prov["evaluation_sessions"] == 3
    assert prov["first_evaluated_date"] == "2025-01-02"
    assert prov["last_evaluated_date"] == "2025-01-04"
    assert prov["partial_period"] is True
    assert prov["risk_free"] == {
        "rf_annual_pct": 0.0,
        "rf_basis": "ZERO_RATE",
        "basis": "scalar_annual_rate_converted_to_daily",
    }
    assert prov["benchmark_unavailable_reason"] == "BENCHMARK_UNAVAILABLE"
    rc = result["research_context"]
    assert rc["protocol_family_id"] is None
    assert rc["trials_disclosed"] is None
    assert rc["selection_note"] is None
    assert set(rc["reasons"]) == {
        "protocol_family_id",
        "trials_disclosed",
        "selection_note",
    }


def test_daily_rows_reject_inconsistent_residual_cash() -> None:
    with pytest.raises(ValueError, match="cash_inr must equal nav_inr - invested_inr"):
        bp.compute_performance(
            scope="ACCOUNT",
            starting_capital_inr=1000.0,
            daily_rows=_daily([1000.0], invested=[500.0], cash=[600.0]),
            trades=[],
            open_positions=0,
            fills=0,
            fees_inr=0.0,
            turnover_inr=0.0,
            rf_annual_pct=0.0,
        )
    with pytest.raises(ValueError, match="invested_inr must be non-negative"):
        bp.compute_performance(
            scope="ACCOUNT",
            starting_capital_inr=1000.0,
            daily_rows=_daily([1000.0], invested=[-100.0], cash=[1100.0]),
            trades=[],
            open_positions=0,
            fills=0,
            fees_inr=0.0,
            turnover_inr=0.0,
            rf_annual_pct=0.0,
        )


def test_over_100_percent_exposure_preserves_negative_residual_cash() -> None:
    result = bp.compute_performance(
        scope="ACCOUNT",
        starting_capital_inr=1000.0,
        daily_rows=_daily(
            [1000.0, 1100.0],
            invested=[1500.0, 0.0],
            cash=[-500.0, 1100.0],
        ),
        trades=[],
        open_positions=0,
        fills=0,
        fees_inr=0.0,
        turnover_inr=0.0,
        rf_annual_pct=0.0,
    )
    assert result["status"] == "COMPLETE"
    series = result["series"]
    assert series["cash_inr"] == [-500.0, 1100.0]
    assert series["exposure_pct"] == pytest.approx([150.0, 0.0])
    metrics = result["metrics"]
    assert metrics["maximum_exposure_pct"] == pytest.approx(150.0)
    assert metrics["mean_exposure_pct"] == pytest.approx(75.0)
    assert metrics["mean_idle_cash_pct"] == pytest.approx(25.0)


def test_initial_capital_peak_unrecovered_drawdown():
    result = bp.compute_performance(
        scope="ACCOUNT",
        starting_capital_inr=1000.0,
        daily_rows=_daily([900.0, 800.0]),
        trades=[],
        open_positions=0,
        fills=0,
        fees_inr=0.0,
        turnover_inr=0.0,
    )
    m = result["metrics"]
    assert result["status"] == "COMPLETE"
    assert m["max_drawdown_pct"] == pytest.approx(-20.0)
    assert m["max_drawdown_inr"] == pytest.approx(-200.0)
    assert m["drawdown_peak_is_initial_capital"] is True
    assert m["drawdown_peak_date"] == "2025-01-02"
    assert m["drawdown_trough_date"] == "2025-01-03"
    assert m["drawdown_recovered"] is False
    assert m["drawdown_recovery_date"] is None
    assert result["unavailable"]["drawdown_recovery_date"] == ["DRAWDOWN_UNRECOVERED"]
    assert m["drawdown_peak_to_trough_sessions"] == 2
    assert m["drawdown_trough_to_recovery_sessions"] is None
    assert m["drawdown_peak_to_recovery_sessions"] is None
    assert result["unavailable"]["drawdown_trough_to_recovery_sessions"] == [
        "DRAWDOWN_UNRECOVERED"
    ]
    episode = m["top_drawdown_episodes"][0]
    assert episode["recovered"] is False
    assert episode["recovery_date"] is None
    assert episode["trough_to_recovery_sessions"] is None
    assert episode["peak_to_recovery_sessions"] is None
    assert episode["peak_is_initial_capital"] is True
    assert m["closed_trades"] == 0
    assert m["winning_trades"] == 0
    assert m["losing_trades"] == 0
    assert m["breakeven_trades"] == 0
    assert m["win_rate_pct"] is None
    assert result["unavailable"]["win_rate_pct"] == ["NO_TRADES"]
    assert m["profit_factor"] is None
    assert result["unavailable"]["profit_factor"] == ["NO_TRADES"]
    assert m["profit_factor_r"] is None
    assert result["unavailable"]["profit_factor_r"] == ["NO_TRADES"]


def test_flat_nav_zero_drawdown_and_variance_guards():
    result = bp.compute_performance(
        scope="ACCOUNT",
        starting_capital_inr=1000.0,
        daily_rows=_daily([1000.0, 1000.0], invested=[0.0, 0.0], cash=[1000.0, 1000.0]),
        trades=[],
        open_positions=0,
        fills=0,
        fees_inr=0.0,
        turnover_inr=0.0,
        rf_annual_pct=0.0,
    )
    m = result["metrics"]
    assert m["max_drawdown_pct"] == 0.0
    assert m["max_drawdown_inr"] == 0.0
    assert m["top_drawdown_episodes"] == []
    assert m["drawdown_peak_date"] is None
    assert result["unavailable"]["drawdown_peak_date"] == ["NO_DRAWDOWN"]
    assert m["drawdown_trough_date"] is None
    assert result["unavailable"]["drawdown_trough_date"] == ["NO_DRAWDOWN"]
    assert m["drawdown_peak_is_initial_capital"] is None
    assert result["unavailable"]["drawdown_peak_is_initial_capital"] == ["NO_DRAWDOWN"]
    assert m["drawdown_recovered"] is None
    assert result["unavailable"]["drawdown_recovered"] == ["NO_DRAWDOWN"]
    assert m["calmar_ratio"] is None
    assert result["unavailable"]["calmar_ratio"] == ["NO_DRAWDOWN"]
    assert m["annualized_volatility_pct"] == 0.0
    assert m["sharpe_ratio"] is None
    assert result["unavailable"]["sharpe_ratio"] == ["NO_VARIANCE"]
    assert m["sortino_ratio"] is None
    assert result["unavailable"]["sortino_ratio"] == ["NO_DOWNSIDE_DEVIATION"]
    assert m["worst_day_return_pct"] == 0.0
    assert m["cvar_95_daily_pct"] is None
    assert result["unavailable"]["cvar_95_daily_pct"] == ["INSUFFICIENT_HISTORY"]
    assert m["sessions_with_exposure"] == 0
    assert m["time_in_market_pct"] == 0.0
    assert m["mean_exposure_pct"] == 0.0
    assert m["median_exposure_pct"] == 0.0
    assert m["minimum_exposure_pct"] == 0.0
    assert m["maximum_exposure_pct"] == 0.0
    assert m["mean_idle_cash_pct"] == 100.0
    assert m["longest_losing_streak_days"] == 0
    assert m["longest_losing_streak_months"] == 0


def test_drawdown_episode_order_and_partial_recovery():
    result = bp.compute_performance(
        scope="ACCOUNT",
        starting_capital_inr=1000.0,
        daily_rows=_daily([900.0, 800.0, 1000.0, 950.0, 900.0, 1000.0]),
        trades=[],
        open_positions=0,
        fills=0,
        fees_inr=0.0,
        turnover_inr=0.0,
    )
    m = result["metrics"]
    episodes = m["top_drawdown_episodes"]
    assert len(episodes) == 2
    assert episodes[0]["depth_pct"] == pytest.approx(-20.0)
    assert episodes[0]["peak_is_initial_capital"] is True
    assert episodes[0]["peak_date"] == "2025-01-02"
    assert episodes[0]["trough_date"] == "2025-01-03"
    assert episodes[0]["recovery_date"] == "2025-01-04"
    assert episodes[0]["peak_to_trough_sessions"] == 2
    assert episodes[0]["trough_to_recovery_sessions"] == 1
    assert episodes[0]["peak_to_recovery_sessions"] == 3
    assert episodes[1]["depth_pct"] == pytest.approx(-10.0)
    assert episodes[1]["peak_is_initial_capital"] is False
    assert episodes[1]["peak_date"] == "2025-01-04"
    assert episodes[1]["trough_date"] == "2025-01-06"
    assert episodes[1]["recovery_date"] == "2025-01-07"
    assert m["max_drawdown_pct"] == pytest.approx(-20.0)
    assert m["drawdown_peak_to_recovery_sessions"] == 3


def test_top_three_episode_order_uses_depth_then_peak_then_trough():
    # Three severe episodes plus one shallower one; deepest ordered first.
    nav_path = [
        950.0,
        1000.0,  # -5% recovered episode
        850.0,
        1000.0,  # -15% recovered
        900.0,
        1000.0,  # -10% recovered
        700.0,
        1000.0,  # -30% recovered
    ]
    result = bp.compute_performance(
        scope="ACCOUNT",
        starting_capital_inr=1000.0,
        daily_rows=_daily(
            nav_path,
            invested=[0.0] * len(nav_path),
            cash=list(nav_path),
        ),
        trades=[],
        open_positions=0,
        fills=0,
        fees_inr=0.0,
        turnover_inr=0.0,
    )
    episodes = result["metrics"]["top_drawdown_episodes"]
    assert [round(e["depth_pct"], 6) for e in episodes] == [-30.0, -15.0, -10.0]


def test_all_wins_all_losses_only_breakeven_and_streak_edge_cases():
    daily = _daily([1000.0], invested=[0.0], cash=[1000.0])
    base: dict[str, Any] = {
        "scope": "ACCOUNT",
        "starting_capital_inr": 1000.0,
        "daily_rows": daily,
        "open_positions": 0,
        "fills": 1,
        "fees_inr": 0.0,
        "turnover_inr": 0.0,
    }
    wins_result = bp.compute_performance(
        **base,
        trades=[
            _trade(10.0, 1.0, exit_session="2025-01-02", symbol="A"),
            _trade(20.0, 2.0, exit_session="2025-01-03", symbol="B"),
        ],
    )
    wins = wins_result["metrics"]
    assert wins["winning_trades"] == 2 and wins["losing_trades"] == 0
    assert wins["profit_factor"] is None
    assert wins_result["unavailable"]["profit_factor"] == ["NO_LOSSES"]
    assert wins["profit_factor_r"] is None
    assert wins_result["unavailable"]["profit_factor_r"] == ["NO_LOSSES"]
    assert wins["average_losing_trade_inr"] is None
    assert wins_result["unavailable"]["average_losing_trade_inr"] == ["NO_LOSSES"]
    assert wins["largest_losing_trade_inr"] is None
    assert wins_result["unavailable"]["largest_losing_trade_inr"] == ["NO_LOSSES"]
    assert wins["payoff_ratio"] is None
    assert wins_result["unavailable"]["payoff_ratio"] == ["NO_LOSSES"]
    assert wins["longest_winning_streak_trades"] == 2
    assert wins["longest_losing_streak_trades"] == 0
    assert wins["max_drawdown_r"] == 0.0
    assert wins["net_r_to_max_drawdown_r"] is None
    assert wins_result["unavailable"]["net_r_to_max_drawdown_r"] == ["NO_DRAWDOWN_R"]
    losses_result = bp.compute_performance(
        **base,
        trades=[
            _trade(-10.0, -1.0, exit_session="2025-01-02", symbol="A"),
            _trade(-20.0, -2.0, exit_session="2025-01-03", symbol="B"),
        ],
    )
    losses = losses_result["metrics"]
    assert losses["profit_factor"] == 0.0
    assert losses["profit_factor_r"] == 0.0
    assert losses["winning_trades"] == 0
    assert losses["win_rate_pct"] == 0.0
    assert losses["average_winning_trade_inr"] is None
    assert losses_result["unavailable"]["average_winning_trade_inr"] == ["NO_WINS"]
    assert losses["largest_winning_trade_inr"] is None
    assert losses_result["unavailable"]["largest_winning_trade_inr"] == ["NO_WINS"]
    assert losses["longest_losing_streak_trades"] == 2
    assert losses["longest_winning_streak_trades"] == 0
    assert losses["max_drawdown_r"] == pytest.approx(-3.0)
    assert losses["net_r_to_max_drawdown_r"] == pytest.approx(-1.0)
    breakeven_result = bp.compute_performance(
        **base,
        trades=[
            _trade(0.0, 0.0, exit_session="2025-01-02", symbol="A"),
            _trade(0.0, 0.0, exit_session="2025-01-03", symbol="B"),
        ],
    )
    breakeven = breakeven_result["metrics"]
    assert breakeven["breakeven_trades"] == 2
    assert breakeven["profit_factor"] is None
    assert breakeven_result["unavailable"]["profit_factor"] == ["NO_WINS_OR_LOSSES"]
    assert breakeven["profit_factor_r"] is None
    assert breakeven_result["unavailable"]["profit_factor_r"] == ["NO_WINS_OR_LOSSES"]
    assert breakeven["payoff_ratio"] is None
    assert breakeven_result["unavailable"]["payoff_ratio"] == ["NO_WINS_OR_LOSSES"]
    assert breakeven["largest_winning_trade_inr"] is None
    assert breakeven_result["unavailable"]["largest_winning_trade_inr"] == ["NO_WINS"]
    assert breakeven["largest_losing_trade_inr"] is None
    assert breakeven_result["unavailable"]["largest_losing_trade_inr"] == ["NO_LOSSES"]
    assert breakeven["longest_winning_streak_trades"] == 0
    assert breakeven["longest_losing_streak_trades"] == 0
    mixed_result = bp.compute_performance(
        **base,
        trades=[
            _trade(10.0, 1.0, exit_session="2025-01-02", symbol="A"),
            _trade(0.0, 0.0, exit_session="2025-01-03", symbol="B"),
            _trade(10.0, 1.0, exit_session="2025-01-04", symbol="C"),
            _trade(-5.0, -0.5, exit_session="2025-01-05", symbol="D"),
            _trade(-5.0, -0.5, exit_session="2025-01-06", symbol="E"),
        ],
    )
    mixed = mixed_result["metrics"]
    assert mixed["winning_trades"] == 2
    assert mixed["losing_trades"] == 2
    assert mixed["breakeven_trades"] == 1
    assert mixed["longest_winning_streak_trades"] == 1
    assert mixed["longest_losing_streak_trades"] == 2
    assert mixed["profit_factor"] == pytest.approx(2.0)
    assert mixed["payoff_ratio"] == pytest.approx(2.0)
    assert mixed["average_winning_trade_inr"] == pytest.approx(10.0)
    assert mixed["average_losing_trade_inr"] == pytest.approx(-5.0)
    assert mixed["median_winning_trade_inr"] == pytest.approx(10.0)
    assert mixed["median_losing_trade_inr"] == pytest.approx(-5.0)


def test_rounding_breakeven_classification_and_holding_stats():
    base: dict[str, Any] = {
        "scope": "ACCOUNT",
        "starting_capital_inr": 1000.0,
        "daily_rows": _daily([1000.0]),
        "open_positions": 0,
        "fills": 1,
        "fees_inr": 0.0,
        "turnover_inr": 0.0,
    }
    result = bp.compute_performance(
        **base,
        trades=[
            _trade(0.004, 0.00004, exit_session="2025-01-02", holding_sessions=2),
            _trade(-0.004, -0.00004, exit_session="2025-01-03", holding_sessions=4),
            _trade(0.006, 0.00006, exit_session="2025-01-04", holding_sessions=3),
        ],
    )
    m = result["metrics"]
    assert m["winning_trades"] == 1
    assert m["losing_trades"] == 0
    assert m["breakeven_trades"] == 2
    assert m["average_holding_sessions"] == pytest.approx(3.0)
    assert m["median_holding_sessions"] == pytest.approx(3.0)
    # Breakeven rounded trades are excluded from profit-factor sums.
    assert m["profit_factor"] is None
    assert result["unavailable"]["profit_factor"] == ["NO_LOSSES"]
    assert m["largest_winning_trade_inr"] == pytest.approx(0.006)
    assert m["largest_losing_trade_inr"] is None
    assert result["unavailable"]["largest_losing_trade_inr"] == ["NO_LOSSES"]


def test_strategy_trades_only_scope_and_missing_daily_series_partial():
    result = bp.compute_performance(
        scope="STRATEGY_TRADES_ONLY",
        trades=[
            _trade(net_r=1.0, exit_session="2025-01-02", symbol="A"),
            _trade(net_r=-0.5, exit_session="2025-01-03", symbol="B"),
            _trade(net_r=0.0, exit_session="2025-01-04", symbol="C"),
            _trade(net_r=2.0, exit_session="2025-01-05", symbol="D"),
        ],
    )
    assert result["status"] == "COMPLETE"
    assert result["series"] is None
    assert result["unavailable"]["series"] == ["SCOPE_TRADES_ONLY"]
    assert result["period_returns"] == {"monthly_returns": [], "annual_returns": []}
    assert result["unavailable"]["period_returns.monthly_returns"] == [
        "SCOPE_TRADES_ONLY"
    ]
    m = result["metrics"]
    assert m["closed_trades"] == 4
    assert m["winning_trades"] == 2
    assert m["losing_trades"] == 1
    assert m["breakeven_trades"] == 1
    assert m["win_rate_pct"] == pytest.approx(50.0)
    assert m["total_net_r"] == pytest.approx(2.5)
    assert m["profit_factor_r"] == pytest.approx(6.0)
    assert m["payoff_ratio_r"] == pytest.approx(3.0)
    assert m["largest_winning_trade_r"] == 2.0
    assert m["largest_losing_trade_r"] == -0.5
    assert m["average_winning_trade_r"] == pytest.approx(1.5)
    assert m["average_losing_trade_r"] == pytest.approx(-0.5)
    assert m["median_winning_trade_r"] == pytest.approx(1.5)
    assert m["median_losing_trade_r"] == pytest.approx(-0.5)
    assert m["expectancy_r"] == pytest.approx(0.625)
    assert m["max_drawdown_r"] == pytest.approx(-0.5)
    assert m["net_r_to_max_drawdown_r"] == pytest.approx(5.0)
    assert m["longest_losing_streak_trades"] == 1
    assert m["longest_winning_streak_trades"] == 1
    for key in (
        "starting_capital_inr",
        "ending_capital_inr",
        "net_profit_inr",
        "total_return_pct",
        "cagr_pct",
        "partial_period",
        "evaluation_sessions",
        "calendar_days_inclusive",
        "fees_inr",
        "turnover_inr",
        "max_drawdown_pct",
        "sharpe_ratio",
        "sortino_ratio",
        "calmar_ratio",
        "open_positions",
        "fills",
        "sessions_with_exposure",
        "time_in_market_pct",
        "mean_exposure_pct",
        "mean_idle_cash_pct",
        "average_winning_trade_inr",
        "average_losing_trade_inr",
        "median_winning_trade_inr",
        "median_losing_trade_inr",
        "payoff_ratio",
        "profit_factor",
        "expectancy_per_trade_inr",
        "largest_winning_trade_inr",
        "largest_losing_trade_inr",
    ):
        assert m[key] is None, key
        assert result["unavailable"][key] == ["SCOPE_TRADES_ONLY"], key
    assert result["benchmark_relative"]["status"] == "UNAVAILABLE"
    assert result["benchmark_relative"]["reason"] == "SCOPE_TRADES_ONLY"
    assert result["benchmark_relative"]["beta"] is None
    assert result["unavailable"]["benchmark_relative.beta"] == ["SCOPE_TRADES_ONLY"]
    missing = bp.compute_performance(scope="STRATEGY_TRADES_ONLY", trades=None)
    assert missing["status"] == "UNAVAILABLE"
    assert missing["metrics"]["closed_trades"] is None
    assert missing["unavailable"]["closed_trades"] == ["NO_TRADE_LEDGER"]
    partial = bp.compute_performance(
        scope="ACCOUNT",
        starting_capital_inr=1000.0,
        daily_rows=None,
        missing_mark_session_count=2,
        trades=[_trade(10.0, 1.0, exit_session="2025-01-02", symbol="A")],
        open_positions=1,
        fills=2,
        fees_inr=1.0,
        turnover_inr=100.0,
    )
    assert partial["status"] == "PARTIAL"
    assert partial["series"] is None
    assert partial["unavailable"]["series"] == ["MISSING_MARK"]
    assert partial["unavailable"]["cagr_pct"] == ["MISSING_MARK"]
    assert partial["unavailable"]["max_drawdown_pct"] == ["MISSING_MARK"]
    assert partial["unavailable"]["starting_capital_inr"] == ["MISSING_MARK"]
    assert partial["provenance"]["missing_mark_session_count"] == 2
    assert partial["provenance"]["missing_mark_reason"] == "MISSING_MARK"
    assert partial["period_returns"] == {"monthly_returns": [], "annual_returns": []}
    assert partial["metrics"]["closed_trades"] == 1
    assert partial["metrics"]["winning_trades"] == 1
    assert partial["metrics"]["profit_factor"] is None
    assert partial["unavailable"]["profit_factor"] == ["NO_LOSSES"]
    assert partial["metrics"]["fees_inr"] == 1.0
    assert partial["metrics"]["turnover_inr"] == 100.0
    assert partial["metrics"]["open_positions"] == 1
    assert partial["metrics"]["fills"] == 2
    missing_daily = bp.compute_performance(
        scope="ACCOUNT",
        starting_capital_inr=1000.0,
        daily_rows=None,
        trades=[_trade(10.0, 1.0, exit_session="2025-01-02", symbol="A")],
        open_positions=0,
        fills=0,
        fees_inr=0.0,
        turnover_inr=0.0,
    )
    assert missing_daily["status"] == "PARTIAL"
    assert missing_daily["unavailable"]["series"] == ["MISSING_DAILY_SERIES"]
    assert missing_daily["unavailable"]["cagr_pct"] == ["MISSING_DAILY_SERIES"]
    no_core = bp.compute_performance(
        scope="ACCOUNT",
        daily_rows=None,
        missing_mark_session_count=2,
        trades=None,
    )
    assert no_core["status"] == "UNAVAILABLE"
    valid_daily_no_trades = bp.compute_performance(
        scope="ACCOUNT",
        starting_capital_inr=1000.0,
        daily_rows=_daily([1000.0]),
        trades=None,
        open_positions=0,
        fills=0,
        fees_inr=0.0,
        turnover_inr=0.0,
    )
    assert valid_daily_no_trades["status"] == "PARTIAL"
    assert valid_daily_no_trades["metrics"]["ending_capital_inr"] == 1000.0
    assert valid_daily_no_trades["metrics"]["closed_trades"] is None
    assert valid_daily_no_trades["unavailable"]["closed_trades"] == ["NO_TRADE_LEDGER"]


def test_benchmark_available_partial_and_unavailable_guards():
    daily = _daily(
        [1050.0, 1100.0],
        start=date(2025, 1, 2),
        invested=[0.0, 0.0],
        cash=[1050.0, 1100.0],
    )
    result = bp.compute_performance(
        scope="ACCOUNT",
        starting_capital_inr=1000.0,
        daily_rows=daily,
        trades=[],
        open_positions=0,
        fills=0,
        fees_inr=0.0,
        turnover_inr=0.0,
        benchmark_closes={date(2025, 1, 2): 100.0, date(2025, 1, 3): 110.0},
        benchmark_metadata=_meta(),
        rf_annual_pct=0.0,
        rf_basis="ZERO_RATE",
    )
    b = result["benchmark_relative"]
    assert b["status"] == "AVAILABLE"
    assert b["reason"] is None
    assert b["metadata"] == _meta()
    assert b["paired_return_count"] == 1
    assert b["benchmark_total_return_pct"] == pytest.approx(10.0)
    assert b["matched_strategy_total_return_pct"] == pytest.approx(
        100 * (1100 / 1050 - 1)
    )
    assert b["excess_total_return_pp"] == pytest.approx(
        b["matched_strategy_total_return_pct"] - 10
    )
    assert b["benchmark_cagr_pct"] == pytest.approx(100 * ((1.10) ** (365.25 / 1) - 1))
    assert b["matched_strategy_cagr_pct"] == pytest.approx(
        100 * ((1100 / 1050) ** (365.25 / 1) - 1)
    )
    assert b["excess_cagr_pp"] == pytest.approx(
        b["matched_strategy_cagr_pct"] - b["benchmark_cagr_pct"]
    )
    assert b["alpha_annualized_pct"] is None
    assert result["unavailable"]["benchmark_relative.alpha_annualized_pct"] == [
        "INSUFFICIENT_HISTORY"
    ]
    assert b["tracking_error_annualized_pct"] is None
    assert result["unavailable"][
        "benchmark_relative.tracking_error_annualized_pct"
    ] == ["INSUFFICIENT_HISTORY"]
    assert b["up_capture_days"] == 1 and b["down_capture_days"] == 0
    assert b["up_capture_pct"] is None
    assert result["unavailable"]["benchmark_relative.up_capture_pct"] == [
        "INSUFFICIENT_HISTORY"
    ]
    assert b["down_capture_pct"] is None
    assert b["static_exposure_matched_passive_return_pct"] == pytest.approx(0.0)
    assert b["excess_vs_static_exposure_matched_pp"] == pytest.approx(
        b["matched_strategy_total_return_pct"]
    )
    missing = bp.compute_performance(
        scope="ACCOUNT",
        starting_capital_inr=1000.0,
        daily_rows=daily,
        trades=[],
        open_positions=0,
        fills=0,
        fees_inr=0.0,
        turnover_inr=0.0,
        benchmark_closes={date(2025, 1, 2): 100.0},
        benchmark_metadata=_meta(),
        rf_annual_pct=0.0,
    )
    assert missing["benchmark_relative"]["status"] == "UNAVAILABLE"
    assert missing["benchmark_relative"]["reason"] == "BENCHMARK_COVERAGE_MISMATCH"
    assert missing["unavailable"]["benchmark_relative.beta"] == [
        "BENCHMARK_COVERAGE_MISMATCH"
    ]
    assert missing["metrics"]["closed_trades"] == 0
    no_meta = bp.compute_performance(
        scope="ACCOUNT",
        starting_capital_inr=1000.0,
        daily_rows=daily,
        trades=[],
        open_positions=0,
        fills=0,
        fees_inr=0.0,
        turnover_inr=0.0,
        benchmark_closes={date(2025, 1, 2): 100.0, date(2025, 1, 3): 110.0},
        benchmark_metadata=None,
    )
    assert no_meta["benchmark_relative"]["status"] == "UNAVAILABLE"
    assert no_meta["benchmark_relative"]["reason"] == "BENCHMARK_METADATA_INCOMPLETE"
    assert no_meta["unavailable"]["benchmark_relative.alpha_annualized_pct"] == [
        "BENCHMARK_METADATA_INCOMPLETE"
    ]
    absent = bp.compute_performance(
        scope="ACCOUNT",
        starting_capital_inr=1000.0,
        daily_rows=daily,
        trades=[],
        open_positions=0,
        fills=0,
        fees_inr=0.0,
        turnover_inr=0.0,
    )
    assert absent["status"] == "COMPLETE"
    assert absent["benchmark_relative"]["status"] == "UNAVAILABLE"
    assert absent["benchmark_relative"]["reason"] == "BENCHMARK_UNAVAILABLE"
    assert absent["unavailable"]["benchmark_relative.beta"] == ["BENCHMARK_UNAVAILABLE"]
    nifty200 = bp.compute_performance(
        scope="ACCOUNT",
        starting_capital_inr=1000.0,
        daily_rows=daily,
        trades=[],
        open_positions=0,
        fills=0,
        fees_inr=0.0,
        turnover_inr=0.0,
        benchmark_reason="NO_VERIFIED_NIFTY_200_TOTAL_RETURN_EVIDENCE",
        benchmark_metadata={
            "benchmark_id": "NIFTY_200_TOTAL_RETURN",
            "basis": "TOTAL_RETURN",
            "availability": "UNAVAILABLE",
        },
    )
    assert nifty200["benchmark_relative"]["reason"] == (
        "NO_VERIFIED_NIFTY_200_TOTAL_RETURN_EVIDENCE"
    )
    assert nifty200["benchmark_relative"]["metadata"]["benchmark_id"] == (
        "NIFTY_200_TOTAL_RETURN"
    )
    assert nifty200["unavailable"]["benchmark_relative.beta"] == [
        "NO_VERIFIED_NIFTY_200_TOTAL_RETURN_EVIDENCE"
    ]
    nonpositive = bp.compute_performance(
        scope="ACCOUNT",
        starting_capital_inr=1000.0,
        daily_rows=daily,
        trades=[],
        open_positions=0,
        fills=0,
        fees_inr=0.0,
        turnover_inr=0.0,
        benchmark_closes={date(2025, 1, 2): 100.0, date(2025, 1, 3): 0.0},
        benchmark_metadata=_meta(),
        rf_annual_pct=0.0,
    )
    assert nonpositive["benchmark_relative"]["status"] == "UNAVAILABLE"
    assert nonpositive["benchmark_relative"]["reason"] == "NON_POSITIVE_NAV"


def test_benchmark_regression_active_capture_and_rf_unspecified():
    start = date(2025, 1, 1)
    n = 70
    b_ret = [0.01 if i % 2 == 0 else -0.008 for i in range(n - 1)]
    b_closes = [100.0]
    for r in b_ret:
        b_closes.append(b_closes[-1] * (1.0 + r))
    closes = {start + timedelta(days=i): val for i, val in enumerate(b_closes)}
    strategy_returns = [0.001] + [
        0.0005 + 0.6 * r + (0.002 if i % 3 == 0 else -0.001)
        for i, r in enumerate(b_ret)
    ]
    navs = [1000.0]
    for r in strategy_returns:
        navs.append(navs[-1] * (1.0 + r))
    daily = _daily(navs[1:], start=start, invested=[0.0] * n, cash=navs[1:])
    result = bp.compute_performance(
        scope="ACCOUNT",
        starting_capital_inr=1000.0,
        daily_rows=daily,
        trades=[],
        open_positions=0,
        fills=0,
        fees_inr=0.0,
        turnover_inr=0.0,
        benchmark_closes=closes,
        benchmark_metadata=_meta(),
        rf_annual_pct=6.5,
        rf_basis="CONFIGURED_ASSUMPTION",
    )
    b = result["benchmark_relative"]
    assert b["status"] == "AVAILABLE"
    assert b["paired_return_count"] == n - 1
    r_pairs = [navs[i] / navs[i - 1] - 1.0 for i in range(2, n + 1)]
    b_pairs = [b_closes[i] / b_closes[i - 1] - 1.0 for i in range(1, n)]
    rf_daily = (1.065) ** (1 / 252) - 1.0
    x = [v - rf_daily for v in b_pairs]
    y = [v - rf_daily for v in r_pairs]
    mx, my = statistics.fmean(x), statistics.fmean(y)
    sxx = sum((v - mx) ** 2 for v in x)
    syy = sum((v - my) ** 2 for v in y)
    sxy = sum((a - mx) * (bb - my) for a, bb in zip(x, y, strict=True))
    beta = sxy / sxx
    alpha = my - beta * mx
    r2 = sxy * sxy / (sxx * syy)
    residuals = [bb - (alpha + beta * a) for a, bb in zip(x, y, strict=True)]
    sse = sum(r * r for r in residuals)
    se_alpha = math.sqrt((sse / (len(x) - 2)) * (1 / len(x) + mx * mx / sxx))
    assert b["beta"] == pytest.approx(beta)
    assert b["alpha_annualized_pct"] == pytest.approx(alpha * 252 * 100)
    assert b["alpha_t_stat"] == pytest.approx(alpha / se_alpha)
    assert b["r_squared"] == pytest.approx(r2)
    active = [a - bb for a, bb in zip(r_pairs, b_pairs, strict=True)]
    sd_active = statistics.stdev(active)
    assert b["tracking_error_annualized_pct"] == pytest.approx(
        sd_active * math.sqrt(252) * 100
    )
    assert b["information_ratio"] == pytest.approx(
        math.sqrt(252) * statistics.fmean(active) / sd_active
    )
    up_r = [r for r, bb in zip(r_pairs, b_pairs, strict=True) if bb > 0]
    up_b = [bb for bb in b_pairs if bb > 0]
    down_r = [r for r, bb in zip(r_pairs, b_pairs, strict=True) if bb < 0]
    down_b = [bb for bb in b_pairs if bb < 0]
    assert b["up_capture_days"] == len(up_b) == 35
    assert b["down_capture_days"] == len(down_b) == 34
    assert b["up_capture_pct"] == pytest.approx(
        100 * statistics.fmean(up_r) / statistics.fmean(up_b)
    )
    assert b["down_capture_pct"] == pytest.approx(
        100 * statistics.fmean(down_r) / statistics.fmean(down_b)
    )
    elapsed = (start + timedelta(days=n - 1) - start).days
    expected_cash = 100 * ((1.065) ** (elapsed / 365.25) - 1)
    assert b["static_exposure_matched_passive_return_pct"] == pytest.approx(
        expected_cash
    )
    assert b["excess_vs_static_exposure_matched_pp"] == pytest.approx(
        b["matched_strategy_total_return_pct"] - expected_cash
    )
    no_rf = bp.compute_performance(
        scope="ACCOUNT",
        starting_capital_inr=1000.0,
        daily_rows=daily,
        trades=[],
        open_positions=0,
        fills=0,
        fees_inr=0.0,
        turnover_inr=0.0,
        benchmark_closes=closes,
        benchmark_metadata=_meta(),
        rf_annual_pct=None,
    )
    nb = no_rf["benchmark_relative"]
    for field in (
        "alpha_annualized_pct",
        "beta",
        "alpha_t_stat",
        "r_squared",
        "static_exposure_matched_passive_return_pct",
        "excess_vs_static_exposure_matched_pp",
    ):
        assert nb[field] is None, field
        assert no_rf["unavailable"][f"benchmark_relative.{field}"] == [
            "RF_UNSPECIFIED"
        ], field
    assert no_rf["metrics"]["sharpe_ratio"] is None
    assert no_rf["unavailable"]["sharpe_ratio"] == ["RF_UNSPECIFIED"]
    assert no_rf["metrics"]["sortino_ratio"] is None
    assert no_rf["unavailable"]["sortino_ratio"] == ["RF_UNSPECIFIED"]
    assert nb["tracking_error_annualized_pct"] is not None
    assert nb["information_ratio"] is not None
    assert nb["up_capture_pct"] is not None
    assert no_rf["provenance"]["risk_free"]["rf_basis"] is None


def test_zero_benchmark_variance_zero_response_variance_and_rf_validation():
    start = date(2025, 1, 1)
    n = 35
    dates = [start + timedelta(days=i) for i in range(n)]
    flat_bench = dict.fromkeys(dates, 100.0)
    daily_up = _daily(
        [1000.0 + i for i in range(n)],
        start=start,
        invested=[0.0] * n,
        cash=[1000.0 + i for i in range(n)],
    )
    zero_bench = bp.compute_performance(
        scope="ACCOUNT",
        starting_capital_inr=1000.0,
        daily_rows=daily_up,
        trades=[],
        open_positions=0,
        fills=0,
        fees_inr=0.0,
        turnover_inr=0.0,
        benchmark_closes=flat_bench,
        benchmark_metadata=_meta(),
        rf_annual_pct=0.0,
    )
    zb = zero_bench["benchmark_relative"]
    assert zb["status"] == "AVAILABLE"
    for field in (
        "alpha_annualized_pct",
        "beta",
        "alpha_t_stat",
        "r_squared",
    ):
        assert zb[field] is None, field
        assert zero_bench["unavailable"][f"benchmark_relative.{field}"] == [
            "ZERO_BENCHMARK_VARIANCE"
        ], field
    assert zb["up_capture_days"] == 0
    assert zb["down_capture_days"] == 0
    assert zero_bench["unavailable"]["benchmark_relative.up_capture_pct"] == [
        "INSUFFICIENT_HISTORY"
    ]
    assert zero_bench["unavailable"]["benchmark_relative.down_capture_pct"] == [
        "INSUFFICIENT_HISTORY"
    ]
    flat_daily = _daily(
        [1000.0] * n, start=start, invested=[0.0] * n, cash=[1000.0] * n
    )
    bench = {d: 100.0 * (1.01**i) for i, d in enumerate(dates)}
    zero_resp = bp.compute_performance(
        scope="ACCOUNT",
        starting_capital_inr=1000.0,
        daily_rows=flat_daily,
        trades=[],
        open_positions=0,
        fills=0,
        fees_inr=0.0,
        turnover_inr=0.0,
        benchmark_closes=bench,
        benchmark_metadata=_meta(),
        rf_annual_pct=0.0,
    )
    zr = zero_resp["benchmark_relative"]
    assert zr["beta"] == pytest.approx(0.0)
    assert zr["alpha_annualized_pct"] == pytest.approx(0.0)
    assert zr["r_squared"] is None
    assert zero_resp["unavailable"]["benchmark_relative.r_squared"] == [
        "ZERO_RESPONSE_VARIANCE"
    ]
    assert zr["alpha_t_stat"] is None
    assert zero_resp["unavailable"]["benchmark_relative.alpha_t_stat"] == [
        "ZERO_RESIDUAL_VARIANCE"
    ]
    # Active-return variance zero: tracking error and IR are unavailable.
    assert zr["tracking_error_annualized_pct"] is None
    assert zero_resp["unavailable"][
        "benchmark_relative.tracking_error_annualized_pct"
    ] == ["ZERO_ACTIVE_RETURN_VARIANCE"]
    assert zr["information_ratio"] is None
    assert zero_resp["unavailable"]["benchmark_relative.information_ratio"] == [
        "ZERO_ACTIVE_RETURN_VARIANCE"
    ]
    with pytest.raises(ValueError, match="rf_basis required"):
        bp.compute_performance(
            scope="ACCOUNT",
            starting_capital_inr=1000.0,
            daily_rows=flat_daily,
            trades=[],
            open_positions=0,
            fills=0,
            fees_inr=0.0,
            turnover_inr=0.0,
            rf_annual_pct=6.5,
        )
    with pytest.raises(ValueError, match="ZERO_RATE basis requires"):
        bp.compute_performance(
            scope="ACCOUNT",
            starting_capital_inr=1000.0,
            daily_rows=flat_daily,
            trades=[],
            open_positions=0,
            fills=0,
            fees_inr=0.0,
            turnover_inr=0.0,
            rf_annual_pct=6.5,
            rf_basis="ZERO_RATE",
        )
    with pytest.raises(ValueError, match="unsupported rf_basis"):
        bp.compute_performance(
            scope="ACCOUNT",
            starting_capital_inr=1000.0,
            daily_rows=flat_daily,
            trades=[],
            open_positions=0,
            fills=0,
            fees_inr=0.0,
            turnover_inr=0.0,
            rf_annual_pct=6.5,
            rf_basis="VERIFIED_SERIES",
        )


def test_partial_period_boundaries_and_input_rejections():
    rows = [
        {
            "session_date": date(2025, 1, 1),
            "nav_inr": 1000.0,
            "invested_inr": 0.0,
            "cash_inr": 1000.0,
        },
        {
            "session_date": date(2025, 1, 31),
            "nav_inr": 1001.0,
            "invested_inr": 0.0,
            "cash_inr": 1001.0,
        },
        {
            "session_date": date(2025, 12, 31),
            "nav_inr": 1002.0,
            "invested_inr": 0.0,
            "cash_inr": 1002.0,
        },
    ]
    result = bp.compute_performance(
        scope="ACCOUNT",
        starting_capital_inr=1000.0,
        daily_rows=rows,
        trades=[],
        open_positions=0,
        fills=0,
        fees_inr=0.0,
        turnover_inr=0.0,
    )
    assert result["metrics"]["partial_period"] is False
    months = result["period_returns"]["monthly_returns"]
    assert len(months) == 2
    assert months[0]["period"] == "2025-01" and months[0]["partial_period"] is False
    assert months[1]["period"] == "2025-12" and months[1]["partial_period"] is False
    annual = result["period_returns"]["annual_returns"]
    assert len(annual) == 1
    assert annual[0]["period"] == "2025" and annual[0]["partial_period"] is False
    partial_rows = [
        {
            "session_date": date(2025, 1, 15),
            "nav_inr": 1000.0,
            "invested_inr": 0.0,
            "cash_inr": 1000.0,
        },
        {
            "session_date": date(2025, 12, 14),
            "nav_inr": 1002.0,
            "invested_inr": 0.0,
            "cash_inr": 1002.0,
        },
    ]
    partial = bp.compute_performance(
        scope="ACCOUNT",
        starting_capital_inr=1000.0,
        daily_rows=partial_rows,
        trades=[],
        open_positions=0,
        fills=0,
        fees_inr=0.0,
        turnover_inr=0.0,
    )
    assert partial["metrics"]["partial_period"] is True
    pmonths = partial["period_returns"]["monthly_returns"]
    assert len(pmonths) == 2
    assert pmonths[0]["partial_period"] is True
    assert pmonths[1]["partial_period"] is True
    assert partial["period_returns"]["annual_returns"][0]["partial_period"] is True
    with pytest.raises(ValueError, match="strictly increasing"):
        bp.compute_performance(
            scope="ACCOUNT",
            starting_capital_inr=1000.0,
            daily_rows=[rows[1], rows[0]],
            trades=[],
            open_positions=0,
            fills=0,
            fees_inr=0.0,
            turnover_inr=0.0,
        )
    with pytest.raises(ValueError, match="strictly increasing"):
        bp.compute_performance(
            scope="ACCOUNT",
            starting_capital_inr=1000.0,
            daily_rows=[rows[0], rows[0]],
            trades=[],
            open_positions=0,
            fills=0,
            fees_inr=0.0,
            turnover_inr=0.0,
        )
    with pytest.raises(ValueError, match="non-finite"):
        bp.compute_performance(
            scope="ACCOUNT",
            starting_capital_inr=1000.0,
            daily_rows=[{**rows[0], "nav_inr": float("nan")}],
            trades=[],
            open_positions=0,
            fills=0,
            fees_inr=0.0,
            turnover_inr=0.0,
        )
    with pytest.raises(ValueError, match="non-finite"):
        bp.compute_performance(
            scope="ACCOUNT",
            starting_capital_inr=1000.0,
            daily_rows=rows,
            trades=[{"net_pnl_inr": "10"}],
            open_positions=0,
            fills=0,
            fees_inr=0.0,
            turnover_inr=0.0,
        )
    with pytest.raises(ValueError, match="lacks net_pnl_inr"):
        bp.compute_performance(
            scope="ACCOUNT",
            starting_capital_inr=1000.0,
            daily_rows=rows,
            trades=[{"symbol": "A"}],
            open_positions=0,
            fills=0,
            fees_inr=0.0,
            turnover_inr=0.0,
        )
    with pytest.raises(ValueError, match="lacks net_r"):
        bp.compute_performance(
            scope="STRATEGY_TRADES_ONLY",
            trades=[{"symbol": "A"}],
        )
    with pytest.raises(ValueError, match="unsupported performance scope"):
        bp.compute_performance(scope="BAD")
    with pytest.raises(ValueError, match="rf_annual_pct must be >= -100"):
        bp.compute_performance(
            scope="ACCOUNT",
            starting_capital_inr=1000.0,
            daily_rows=rows,
            trades=[],
            open_positions=0,
            fills=0,
            fees_inr=0.0,
            turnover_inr=0.0,
            rf_annual_pct=-101.0,
        )
    with pytest.raises(ValueError, match="starting_capital_inr required"):
        bp.compute_performance(
            scope="ACCOUNT",
            daily_rows=rows,
            trades=[],
            open_positions=0,
            fills=0,
            fees_inr=0.0,
            turnover_inr=0.0,
        )
    with pytest.raises(ValueError, match="daily_rows must not be empty"):
        bp.compute_performance(
            scope="ACCOUNT",
            starting_capital_inr=1000.0,
            daily_rows=[],
            trades=[],
            open_positions=0,
            fills=0,
            fees_inr=0.0,
            turnover_inr=0.0,
        )
    with pytest.raises(ValueError, match="non-finite provenance"):
        bp.compute_performance(
            scope="ACCOUNT",
            starting_capital_inr=1000.0,
            daily_rows=rows,
            trades=[],
            open_positions=0,
            fills=0,
            fees_inr=0.0,
            turnover_inr=0.0,
            provenance={"bad": float("nan")},
        )
    with pytest.raises(ValueError, match="exposure_pct differs"):
        bp.compute_performance(
            scope="ACCOUNT",
            starting_capital_inr=1000.0,
            daily_rows=[{**rows[0], "exposure_pct": 50.0}],
            trades=[],
            open_positions=0,
            fills=0,
            fees_inr=0.0,
            turnover_inr=0.0,
        )
    with pytest.raises(ValueError, match="duplicate benchmark date"):
        bp.compute_performance(
            scope="ACCOUNT",
            starting_capital_inr=1000.0,
            daily_rows=rows,
            trades=[],
            open_positions=0,
            fills=0,
            fees_inr=0.0,
            turnover_inr=0.0,
            benchmark_closes={
                "2025-01-01": 100.0,
                date(2025, 1, 1): 101.0,
            },
            benchmark_metadata=_meta(),
            rf_annual_pct=0.0,
        )


def test_cvar_nearest_rank_and_nonpositive_nav():
    start = date(2025, 1, 1)
    navs = [1000.0]
    for i in range(20):
        navs.append(navs[-1] * (1.0 + (-0.10 if i == 19 else 0.001)))
    daily = _daily(navs[1:], start=start, invested=[0.0] * 20, cash=navs[1:])
    result = bp.compute_performance(
        scope="ACCOUNT",
        starting_capital_inr=1000.0,
        daily_rows=daily,
        trades=[],
        open_positions=0,
        fills=0,
        fees_inr=0.0,
        turnover_inr=0.0,
    )
    returns = [navs[1] / navs[0] - 1.0] + [
        navs[i] / navs[i - 1] - 1.0 for i in range(2, len(navs))
    ]
    assert result["metrics"]["cvar_95_daily_pct"] == pytest.approx(100 * min(returns))
    down = _daily([500.0, 0.0], invested=[0.0, 0.0], cash=[500.0, 0.0])
    bad = bp.compute_performance(
        scope="ACCOUNT",
        starting_capital_inr=1000.0,
        daily_rows=down,
        trades=[],
        open_positions=0,
        fills=0,
        fees_inr=0.0,
        turnover_inr=0.0,
    )
    assert bad["status"] == "PARTIAL"
    assert bad["series"] is None
    assert bad["metrics"]["cagr_pct"] is None
    assert bad["unavailable"]["cagr_pct"] == ["NON_POSITIVE_NAV"]
    assert bad["metrics"]["max_drawdown_pct"] is None
    assert bad["unavailable"]["max_drawdown_pct"] == ["NON_POSITIVE_NAV"]
    zero_start = bp.compute_performance(
        scope="ACCOUNT",
        starting_capital_inr=0.0,
        daily_rows=daily,
        trades=[],
        open_positions=0,
        fills=0,
        fees_inr=0.0,
        turnover_inr=0.0,
    )
    assert zero_start["status"] == "PARTIAL"
    assert zero_start["metrics"]["cagr_pct"] is None
    assert zero_start["unavailable"]["cagr_pct"] == ["NON_POSITIVE_NAV"]


def test_one_session_account_short_history_guards():
    result = bp.compute_performance(
        scope="ACCOUNT",
        starting_capital_inr=1000.0,
        daily_rows=_daily([1010.0], invested=[500.0], cash=[510.0]),
        trades=[],
        open_positions=0,
        fills=0,
        fees_inr=0.0,
        turnover_inr=0.0,
        rf_annual_pct=0.0,
    )
    m = result["metrics"]
    assert result["status"] == "COMPLETE"
    assert m["evaluation_sessions"] == 1
    assert m["total_return_pct"] == pytest.approx(1.0)
    assert m["cagr_pct"] is not None
    assert m["max_drawdown_pct"] == 0.0
    assert m["annualized_volatility_pct"] is None
    assert result["unavailable"]["annualized_volatility_pct"] == [
        "INSUFFICIENT_HISTORY"
    ]
    assert m["sharpe_ratio"] is None
    assert result["unavailable"]["sharpe_ratio"] == ["INSUFFICIENT_HISTORY"]
    assert m["sortino_ratio"] is None
    assert result["unavailable"]["sortino_ratio"] == ["INSUFFICIENT_HISTORY"]
    assert m["cvar_95_daily_pct"] is None
    assert m["worst_day_return_pct"] == pytest.approx(1.0)
    assert m["ulcer_index_pct"] == 0.0
    assert m["sessions_with_exposure"] == 1
    assert m["time_in_market_pct"] == 100.0


def test_research_context_and_provenance_merge_without_nan():
    result = bp.compute_performance(
        scope="ACCOUNT",
        starting_capital_inr=1000.0,
        daily_rows=_daily([1000.0, 1000.0], invested=[0.0, 0.0], cash=[1000.0, 1000.0]),
        trades=[],
        open_positions=0,
        fills=0,
        fees_inr=0.0,
        turnover_inr=0.0,
        provenance={
            "engine": "walkforward_eval",
            "profile": "default",
            "requested_window": ["2025-01-02", "2025-01-03"],
            "cost_arm": "25bps_standard",
            "returns_after_cost_arm": True,
        },
        research_context={
            "protocol_family_id": "PF-1",
            "trials_disclosed": 3,
            "selection_note": "pre-registered family",
        },
    )
    prov = result["provenance"]
    assert prov["engine"] == "walkforward_eval"
    assert prov["profile"] == "default"
    assert prov["requested_window"] == ["2025-01-02", "2025-01-03"]
    assert prov["cost_arm"] == "25bps_standard"
    assert prov["returns_after_cost_arm"] is True
    assert prov["legacy_compatibility"]
    fingerprint = prov["data_fingerprint"]
    assert fingerprint["basis"] == "CANONICAL_CONTRACT_INPUTS_SHA256"
    assert len(fingerprint["sha256"]) == 64
    assert all(ch in "0123456789abcdef" for ch in fingerprint["sha256"])
    assert result["research_context"]["protocol_family_id"] == "PF-1"
    assert result["research_context"]["trials_disclosed"] == 3
    assert result["research_context"]["selection_note"] == "pre-registered family"
    assert result["research_context"]["reasons"] == {}
    with pytest.raises(ValueError, match="selection_note"):
        bp.compute_performance(
            scope="ACCOUNT",
            starting_capital_inr=1000.0,
            daily_rows=_daily([1000.0]),
            trades=[],
            open_positions=0,
            fills=0,
            fees_inr=0.0,
            turnover_inr=0.0,
            research_context={"selection_note": 3},
        )


def test_determinism_and_all_nulls_have_reasons():
    daily = _daily([1000.0, 1010.0, 990.0])
    trades = [
        _trade(5.0, 0.5, exit_session="2025-01-03", symbol="B"),
        _trade(-2.0, None, exit_session="2025-01-02", symbol="A"),
    ]
    first = bp.compute_performance(
        scope="ACCOUNT",
        starting_capital_inr=1000.0,
        daily_rows=daily,
        trades=trades,
        open_positions=0,
        fills=1,
        fees_inr=0.0,
        turnover_inr=0.0,
    )
    reordered = bp.compute_performance(
        scope="ACCOUNT",
        starting_capital_inr=1000.0,
        daily_rows=daily,
        trades=list(reversed(trades)),
        open_positions=0,
        fills=1,
        fees_inr=0.0,
        turnover_inr=0.0,
    )
    assert first == reordered
    assert (
        first["provenance"]["data_fingerprint"]
        == reordered["provenance"]["data_fingerprint"]
    )
    metrics = first["metrics"]
    for key, value in metrics.items():
        if value is None:
            assert key in first["unavailable"], key
            assert first["unavailable"][key], key
    bench = first["benchmark_relative"]
    for key, value in bench.items():
        if key in {"status", "reason", "metadata"}:
            continue
        if value is None:
            path = f"benchmark_relative.{key}"
            assert path in first["unavailable"], path
    # R ledger incomplete on one trade -> all R metrics null with reason.
    for key in (
        "profit_factor_r",
        "payoff_ratio_r",
        "expectancy_r",
        "largest_winning_trade_r",
        "largest_losing_trade_r",
        "total_net_r",
        "max_drawdown_r",
        "net_r_to_max_drawdown_r",
    ):
        assert metrics[key] is None, key
        assert first["unavailable"][key] == ["R_UNAVAILABLE"], key
    # Trade streaks still use the available INR ledger classification.
    assert metrics["longest_winning_streak_trades"] == 1
    assert metrics["longest_losing_streak_trades"] == 1


def test_perfect_linear_benchmark_fit_and_nonzero_static_exposure_diagnostic():
    start = date(2025, 1, 1)
    n = 70
    b_ret = [0.009 if i % 2 == 0 else -0.007 for i in range(n - 1)]
    b_closes = [100.0]
    for value in b_ret:
        b_closes.append(b_closes[-1] * (1.0 + value))
    closes = {start + timedelta(days=i): value for i, value in enumerate(b_closes)}
    alpha_daily = 0.0004
    beta_true = 1.25
    strategy_returns = [0.0001] + [alpha_daily + beta_true * value for value in b_ret]
    navs = [1000.0]
    for value in strategy_returns:
        navs.append(navs[-1] * (1.0 + value))
    daily = _daily(
        navs[1:],
        start=start,
        invested=[500.0] * n,
        cash=[value - 500.0 for value in navs[1:]],
    )
    result = bp.compute_performance(
        scope="ACCOUNT",
        starting_capital_inr=1000.0,
        daily_rows=daily,
        trades=[],
        open_positions=0,
        fills=0,
        fees_inr=0.0,
        turnover_inr=0.0,
        benchmark_closes=closes,
        benchmark_metadata=_meta(),
        rf_annual_pct=0.0,
    )
    b = result["benchmark_relative"]
    assert b["status"] == "AVAILABLE"
    assert b["beta"] == pytest.approx(beta_true)
    assert b["alpha_annualized_pct"] == pytest.approx(alpha_daily * 252 * 100)
    assert b["r_squared"] == 1.0
    assert b["alpha_t_stat"] is None
    assert result["unavailable"]["benchmark_relative.alpha_t_stat"] == [
        "ZERO_RESIDUAL_VARIANCE"
    ]
    # Static-exposure-matched passive diagnostic uses the canonical mean exposure.
    elapsed = (start + timedelta(days=n - 1) - start).days
    mean_exposure = result["metrics"]["mean_exposure_pct"]
    assert mean_exposure is not None
    weight = mean_exposure / 100.0
    benchmark_fraction = b_closes[-1] / b_closes[0] - 1.0
    cash_fraction = (1.0 + 0.0) ** (elapsed / 365.25) - 1.0
    expected_passive = 100.0 * (
        weight * benchmark_fraction + (1.0 - weight) * cash_fraction
    )
    assert b["static_exposure_matched_passive_return_pct"] == pytest.approx(
        expected_passive
    )
    assert b["excess_vs_static_exposure_matched_pp"] == pytest.approx(
        b["matched_strategy_total_return_pct"] - expected_passive
    )
