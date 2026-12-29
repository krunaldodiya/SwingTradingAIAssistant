"""Fail-closed Phase 7E retained evaluation snapshot loaders."""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from .snapshot_source import (
    SnapshotLoadError,
    load_fixed_json_snapshot,
    optional_digest,
    optional_int,
    optional_number,
    optional_string,
    require_bool,
    require_int,
    require_iso_date,
    require_iso_instant,
    require_list,
    require_mapping,
    require_number,
    require_string,
    require_symbol,
)

BACKTEST_SCHEMA = "backtest-report@v1"
BACKTEST_PERFORMANCE_SCHEMA = "backtest-performance@v1"
BACKTEST_PERFORMANCE_SUITE_SCHEMA = "backtest-performance-suite@v1"
PAPER_SCHEMA = "paper-report@v1"
BACKTEST_PROFILES = (
    "BASELINE_R4",
    "GATE_RANK_NOVOL_PLUS_RETAIN",
    "NOVOL25_RETAIN",
    "NOVOL15_CLENOW10_BREADTH42_CAP30",
    "NOVOL15_CL10_WEEKLY3D_B42C30",
    "NOVOL15_CL10_WEEKLY5D_B42C30",
    "NIFTY_500",
    "RANK_FIRST_R4",
)
BACKTEST_DEFAULT_PROFILES = ("BASELINE_R4",)
BACKTEST_MAX_PROFILES = 4
BACKTEST_CASH_PRESETS = (1_000_000, 2_500_000)
BACKTEST_DEFAULT_CASH_INR = 1_000_000
BACKTEST_CASH_MIN = 50_000
BACKTEST_CASH_MAX = 100_000_000
BACKTEST_COST_BPS_MIN = 0
BACKTEST_COST_BPS_MAX = 500
BACKTEST_DEFAULT_COST_BPS = 25
BACKTEST_MIN_DATE = date(2000, 1, 1)
BACKTEST_MAX_DATE = date(2035, 12, 31)
BACKTEST_MAX_SPAN_DAYS = 5479
BACKTEST_DEFAULT_EXECUTION_MODE = "SANDBOXED_FIXTURE"
BACKTEST_LOCAL_EXECUTION_MODE = "LOCAL_ENGINE"
BACKTEST_LOCAL_UNWIRED_REASON = "LOCAL_ENGINE_NOT_WIRED"
PAPER_PROFILES = (
    "BASELINE_R4",
    "GATE_RANK_NOVOL_PLUS_RETAIN",
    "NOVOL15_CLENOW10_BREADTH42_CAP30",
    "NOVOL15_CL10_WEEKLY3D_B42C30",
)
_BACKTEST_KEYS = (
    "schema",
    "classification",
    "report_id",
    "generated_at",
    "engine_revision",
    "profile",
    "profile_version",
    "research_label",
    "supported_history",
    "calendar",
    "actual_sessions",
    "indicator_warmup_sessions",
    "starting_cash_inr",
    "cost_bps",
    "accounting_policy",
    "input_fingerprints",
    "metrics",
    "equity_curve",
    "monthly_returns",
    "annual_returns",
    "regime_breakdown",
    "trades",
    "open_positions",
    "unfilled_signals",
    "disclosure",
)
_METRIC_KEYS = (
    "net_return_percent",
    "cagr_percent",
    "win_rate_percent",
    "trade_count",
    "winning_trades",
    "losing_trades",
    "profit_factor",
    "max_winning_streak",
    "max_losing_streak",
    "max_drawdown_percent",
    "recovery_days",
    "fees_inr",
    "turnover_inr",
    "invested_capital_inr",
    "benchmark_return_percent",
)
_BACKTEST_PERFORMANCE_METRIC_KEYS = (
    "starting_capital_inr",
    "ending_capital_inr",
    "net_profit_inr",
    "total_return_pct",
    "cagr_pct",
    "partial_period",
    "evaluation_sessions",
    "calendar_days_inclusive",
    "max_drawdown_pct",
    "max_drawdown_inr",
    "drawdown_peak_date",
    "drawdown_trough_date",
    "drawdown_peak_is_initial_capital",
    "drawdown_recovered",
    "drawdown_recovery_date",
    "drawdown_peak_to_trough_sessions",
    "drawdown_trough_to_recovery_sessions",
    "drawdown_peak_to_recovery_sessions",
    "top_drawdown_episodes",
    "annualized_volatility_pct",
    "ulcer_index_pct",
    "worst_day_return_pct",
    "worst_month_return_pct",
    "cvar_95_daily_pct",
    "sharpe_ratio",
    "sortino_ratio",
    "calmar_ratio",
    "longest_losing_streak_days",
    "longest_losing_streak_months",
    "sessions_with_exposure",
    "time_in_market_pct",
    "mean_exposure_pct",
    "median_exposure_pct",
    "minimum_exposure_pct",
    "maximum_exposure_pct",
    "mean_idle_cash_pct",
    "fees_inr",
    "turnover_inr",
    "open_positions",
    "fills",
    "closed_trades",
    "winning_trades",
    "losing_trades",
    "breakeven_trades",
    "win_rate_pct",
    "average_winning_trade_inr",
    "average_losing_trade_inr",
    "median_winning_trade_inr",
    "median_losing_trade_inr",
    "payoff_ratio",
    "profit_factor",
    "largest_winning_trade_inr",
    "largest_losing_trade_inr",
    "expectancy_per_trade_inr",
    "average_winning_trade_r",
    "average_losing_trade_r",
    "median_winning_trade_r",
    "median_losing_trade_r",
    "payoff_ratio_r",
    "profit_factor_r",
    "largest_winning_trade_r",
    "largest_losing_trade_r",
    "expectancy_r",
    "total_net_r",
    "max_drawdown_r",
    "net_r_to_max_drawdown_r",
    "longest_losing_streak_trades",
    "longest_winning_streak_trades",
    "average_holding_sessions",
    "median_holding_sessions",
)
_BACKTEST_PERFORMANCE_KEYS = (
    "schema",
    "scope",
    "status",
    "report_id",
    "classification",
    "synthetic",
    "generated_at",
    "engine_revision",
    "profile",
    "profile_version",
    "research_label",
    "supported_history",
    "calendar",
    "actual_sessions",
    "indicator_warmup_sessions",
    "starting_cash_inr",
    "cost_bps",
    "accounting_policy",
    "input_fingerprints",
    "provenance",
    "metrics",
    "unavailable",
    "series",
    "monthly_drawdowns",
    "benchmark_relative",
    "benchmark_unavailable_reason",
    "period_returns",
    "regime_breakdown",
    "trades",
    "open_positions",
    "unfilled_signals",
    "disclosure",
)
_BACKTEST_SERIES_KEYS = (
    "starting_capital_inr",
    "basis",
    "session_dates",
    "nav_inr",
    "invested_inr",
    "cash_inr",
    "exposure_pct",
    "drawdown_pct",
)
_MONTHLY_DRAWDOWN_KEYS = (
    "month",
    "peak_date",
    "trough_date",
    "recovery_date",
    "peak_to_trough_drawdown_pct",
    "end_of_month_drawdown_pct",
    "partial",
    "evaluated_sessions",
)
_BENCHMARK_RELATIVE_FIELDS = (
    "benchmark_total_return_pct",
    "matched_strategy_total_return_pct",
    "benchmark_cagr_pct",
    "matched_strategy_cagr_pct",
    "excess_total_return_pp",
    "excess_cagr_pp",
    "paired_return_count",
    "alpha_annualized_pct",
    "beta",
    "alpha_t_stat",
    "r_squared",
    "tracking_error_annualized_pct",
    "information_ratio",
    "up_capture_pct",
    "down_capture_pct",
    "up_capture_days",
    "down_capture_days",
    "static_exposure_matched_passive_return_pct",
    "excess_vs_static_exposure_matched_pp",
)
_BENCHMARK_RELATIVE_KEYS = (
    "status",
    "reason",
    "metadata",
    *_BENCHMARK_RELATIVE_FIELDS,
)
_PERIOD_RETURN_KEYS = (
    "period",
    "start_date",
    "end_date",
    "sessions",
    "return_pct",
    "partial_period",
)
_DRAWDOWN_EPISODE_KEYS = (
    "depth_pct",
    "peak_date",
    "trough_date",
    "recovery_date",
    "peak_is_initial_capital",
    "recovered",
    "peak_to_trough_sessions",
    "trough_to_recovery_sessions",
    "peak_to_recovery_sessions",
)
_BACKTEST_PERFORMANCE_SUITE_KEYS = (
    "schema",
    "classification",
    "synthetic",
    "report_id",
    "generated_at",
    "engine_revision",
    "disclosure",
    "reports",
)
_PAPER_KEYS = (
    "schema",
    "classification",
    "report_id",
    "generated_at",
    "as_of",
    "promotion_status",
    "disclosure",
    "profiles",
)
_PAPER_PROFILE_KEYS = (
    "profile",
    "profile_version",
    "promotion",
    "status",
    "sessions",
    "last_observation_at",
    "metrics",
    "notes",
)
_PAPER_METRIC_KEYS = (
    "net_return_percent",
    "cagr_percent",
    "max_drawdown_percent",
    "trade_count",
    "open_positions",
)
_SAFE_ID = re.compile(r"[A-Z0-9][A-Z0-9_.:-]{0,63}\Z")
_NAME_RE = re.compile(r"[a-z0-9_]{1,64}\Z")
_MONTH_RE = re.compile(r"[0-9]{4}-(0[1-9]|1[0-2])\Z")
_YEAR_RE = re.compile(r"[0-9]{4}\Z")


def _require_id(value: object) -> str:
    if type(value) is not str or _SAFE_ID.fullmatch(value) is None:
        raise ValueError("invalid report identifier")
    return value


def _require_name(value: object) -> str:
    if type(value) is not str or _NAME_RE.fullmatch(value) is None:
        raise ValueError("invalid name")
    return value


def _validate_fingerprints(value: object) -> list[dict[str, Any]]:
    rows = require_list(value, maximum=32)
    result: list[dict[str, Any]] = []
    names: set[str] = set()
    for item in rows:
        row = require_mapping(item, ("name", "sha256"))
        name = _require_name(row["name"])
        if name in names:
            raise ValueError("duplicate fingerprint")
        names.add(name)
        digest = optional_digest(row["sha256"])
        if digest is None:
            raise ValueError("fingerprint digest required")
        result.append({"name": name, "sha256": digest})
    return result


def _validate_metrics(value: object) -> dict[str, Any]:
    raw = require_mapping(value, _METRIC_KEYS)
    return {key: optional_number(raw[key]) for key in _METRIC_KEYS}


def _validate_equity_curve(value: object) -> list[dict[str, Any]]:
    rows = require_list(value, maximum=5000)
    result: list[dict[str, Any]] = []
    previous_date: str | None = None
    for item in rows:
        row = require_mapping(item, ("date", "equity_inr", "drawdown_percent"))
        current_date = require_iso_date(row["date"])
        if previous_date is not None and current_date <= previous_date:
            raise ValueError("equity curve dates must be strictly increasing")
        previous_date = current_date
        result.append(
            {
                "date": current_date,
                "equity_inr": require_number(row["equity_inr"], minimum=0),
                "drawdown_percent": require_number(row["drawdown_percent"], maximum=0),
            }
        )
    return result


def _validate_periodic_returns(
    value: object, *, pattern: re.Pattern[str], maximum: int
) -> list[dict[str, Any]]:
    rows = require_list(value, maximum=maximum)
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in rows:
        row = require_mapping(item, ("period", "return_percent", "partial"))
        period = row["period"]
        if type(period) is not str or pattern.fullmatch(period) is None:
            raise ValueError("invalid return period")
        if period in seen:
            raise ValueError("duplicate return period")
        seen.add(period)
        result.append(
            {
                "period": period,
                "return_percent": optional_number(row["return_percent"]),
                "partial": require_bool(row["partial"]),
            }
        )
    result.sort(key=lambda item: str(item["period"]))
    return result


def _validate_performance_period_returns(
    value: object, *, pattern: re.Pattern[str], maximum: int
) -> list[dict[str, Any]]:
    rows = require_list(value, maximum=maximum)
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in rows:
        row = require_mapping(item, _PERIOD_RETURN_KEYS)
        period = row["period"]
        if type(period) is not str or pattern.fullmatch(period) is None:
            raise ValueError("invalid return period")
        if period in seen:
            raise ValueError("duplicate return period")
        seen.add(period)
        start_date = require_iso_date(row["start_date"])
        end_date = require_iso_date(row["end_date"])
        if (
            start_date > end_date
            or not start_date.startswith(period)
            or not end_date.startswith(period)
        ):
            raise ValueError("invalid return period window")
        result.append(
            {
                "period": period,
                "start_date": start_date,
                "end_date": end_date,
                "sessions": require_int(row["sessions"], minimum=1, maximum=100_000),
                "return_pct": require_number(row["return_pct"]),
                "partial_period": require_bool(row["partial_period"]),
            }
        )
    result.sort(key=lambda item: str(item["period"]))
    return result


def _validate_regime_breakdown(value: object) -> list[dict[str, Any]]:
    rows = require_list(value, maximum=100)
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for item in rows:
        row = require_mapping(
            item, ("regime", "sessions", "net_return_percent", "trades")
        )
        regime = require_string(row["regime"], maximum=64)
        if regime in seen:
            raise ValueError("duplicate regime")
        seen.add(regime)
        result.append(
            {
                "regime": regime,
                "sessions": require_int(row["sessions"], minimum=0, maximum=100_000),
                "net_return_percent": optional_number(row["net_return_percent"]),
                "trades": require_int(row["trades"], minimum=0, maximum=100_000),
            }
        )
    return result


def _validate_trade(value: object) -> dict[str, Any]:
    row = require_mapping(
        value,
        (
            "trade_id",
            "position_id",
            "symbol",
            "entry_date",
            "exit_date",
            "entry_price_inr",
            "exit_price_inr",
            "quantity",
            "fees_inr",
            "net_pnl_inr",
            "holding_days",
            "entry_reason",
            "exit_reason",
            "entry_fill_ref",
            "exit_fill_ref",
        ),
    )
    entry_date = require_iso_date(row["entry_date"])
    exit_date = require_iso_date(row["exit_date"])
    if entry_date > exit_date:
        raise ValueError("trade exit precedes entry")
    return {
        "trade_id": _require_id(row["trade_id"]),
        "position_id": _require_id(row["position_id"]),
        "symbol": require_symbol(row["symbol"]),
        "entry_date": entry_date,
        "exit_date": exit_date,
        "entry_price_inr": require_number(row["entry_price_inr"], minimum=0),
        "exit_price_inr": require_number(row["exit_price_inr"], minimum=0),
        "quantity": require_int(row["quantity"], minimum=1, maximum=10_000_000),
        "fees_inr": require_number(row["fees_inr"], minimum=0),
        "net_pnl_inr": require_number(row["net_pnl_inr"]),
        "holding_days": require_int(row["holding_days"], minimum=0, maximum=100_000),
        "entry_reason": require_string(row["entry_reason"], maximum=300),
        "exit_reason": require_string(row["exit_reason"], maximum=300),
        "entry_fill_ref": _require_id(row["entry_fill_ref"]),
        "exit_fill_ref": _require_id(row["exit_fill_ref"]),
    }


def _validate_open_position(value: object) -> dict[str, Any]:
    row = require_mapping(
        value,
        (
            "symbol",
            "entry_date",
            "quantity",
            "entry_price_inr",
            "market_price_inr",
            "unrealized_pnl_inr",
            "holding_days",
            "entry_reason",
        ),
    )
    return {
        "symbol": require_symbol(row["symbol"]),
        "entry_date": require_iso_date(row["entry_date"]),
        "quantity": require_int(row["quantity"], minimum=0, maximum=10_000_000),
        "entry_price_inr": require_number(row["entry_price_inr"], minimum=0),
        "market_price_inr": optional_number(row["market_price_inr"], minimum=0),
        "unrealized_pnl_inr": optional_number(row["unrealized_pnl_inr"]),
        "holding_days": require_int(row["holding_days"], minimum=0, maximum=100_000),
        "entry_reason": require_string(row["entry_reason"], maximum=300),
    }


def _validate_unfilled_signal(value: object) -> dict[str, Any]:
    row = require_mapping(value, ("signal_id", "symbol", "signal_date", "reason"))
    return {
        "signal_id": _require_id(row["signal_id"]),
        "symbol": require_symbol(row["symbol"]),
        "signal_date": require_iso_date(row["signal_date"]),
        "reason": require_string(row["reason"], maximum=300),
    }


def _validate_optional_iso_date(value: object) -> str | None:
    if value is None:
        return None
    return require_iso_date(value)


def _validate_unavailable(value: object) -> dict[str, list[str]]:
    if not isinstance(value, dict) or len(value) > 128:
        raise ValueError("invalid unavailable mapping")
    result: dict[str, list[str]] = {}
    for key, raw_reasons in value.items():
        if type(key) is not str or not 1 <= len(key) <= 128:
            raise ValueError("invalid unavailable key")
        reasons = require_list(raw_reasons, maximum=16)
        cleaned: list[str] = []
        for reason in reasons:
            if (
                type(reason) is not str
                or not 1 <= len(reason) <= 96
                or _SAFE_ID.fullmatch(reason) is None
            ):
                raise ValueError("invalid unavailable reason")
            cleaned.append(reason)
        result[key] = cleaned
    return result


def _optional_bool(value: object) -> bool | None:
    if value is None:
        return None
    return require_bool(value)


def _validate_drawdown_episodes(value: object) -> list[dict[str, Any]]:
    rows = require_list(value, maximum=3)
    result: list[dict[str, Any]] = []
    for item in rows:
        row = require_mapping(item, _DRAWDOWN_EPISODE_KEYS)
        peak = require_iso_date(row["peak_date"])
        trough = require_iso_date(row["trough_date"])
        recovery = _validate_optional_iso_date(row["recovery_date"])
        if peak > trough or (recovery is not None and recovery < trough):
            raise ValueError("invalid drawdown episode dates")
        recovered = require_bool(row["recovered"])
        if recovered != (recovery is not None):
            raise ValueError("invalid drawdown episode recovery")
        if not recovered and row["trough_to_recovery_sessions"] is not None:
            raise ValueError("invalid drawdown episode recovery sessions")
        result.append(
            {
                "depth_pct": require_number(row["depth_pct"], maximum=0),
                "peak_date": peak,
                "trough_date": trough,
                "recovery_date": recovery,
                "peak_is_initial_capital": require_bool(row["peak_is_initial_capital"]),
                "recovered": recovered,
                "peak_to_trough_sessions": require_int(
                    row["peak_to_trough_sessions"], minimum=0, maximum=100_000
                ),
                "trough_to_recovery_sessions": optional_int(
                    row["trough_to_recovery_sessions"],
                    minimum=0,
                    maximum=100_000,
                ),
                "peak_to_recovery_sessions": optional_int(
                    row["peak_to_recovery_sessions"],
                    minimum=0,
                    maximum=100_000,
                ),
            }
        )
    return result


def _validate_performance_metrics(
    value: object, unavailable: dict[str, list[str]]
) -> dict[str, Any]:
    raw = require_mapping(value, _BACKTEST_PERFORMANCE_METRIC_KEYS)
    metrics: dict[str, Any] = {
        "starting_capital_inr": optional_number(raw["starting_capital_inr"], minimum=1),
        "ending_capital_inr": optional_number(raw["ending_capital_inr"], minimum=0),
        "net_profit_inr": optional_number(raw["net_profit_inr"]),
        "total_return_pct": optional_number(raw["total_return_pct"]),
        "cagr_pct": optional_number(raw["cagr_pct"]),
        "partial_period": _optional_bool(raw["partial_period"]),
        "evaluation_sessions": optional_int(
            raw["evaluation_sessions"], minimum=0, maximum=100_000
        ),
        "calendar_days_inclusive": optional_int(
            raw["calendar_days_inclusive"], minimum=1, maximum=100_000
        ),
        "max_drawdown_pct": optional_number(raw["max_drawdown_pct"], maximum=0),
        "max_drawdown_inr": optional_number(raw["max_drawdown_inr"], maximum=0),
        "drawdown_peak_date": _validate_optional_iso_date(raw["drawdown_peak_date"]),
        "drawdown_trough_date": _validate_optional_iso_date(
            raw["drawdown_trough_date"]
        ),
        "drawdown_peak_is_initial_capital": _optional_bool(
            raw["drawdown_peak_is_initial_capital"]
        ),
        "drawdown_recovered": _optional_bool(raw["drawdown_recovered"]),
        "drawdown_recovery_date": _validate_optional_iso_date(
            raw["drawdown_recovery_date"]
        ),
        "drawdown_peak_to_trough_sessions": optional_int(
            raw["drawdown_peak_to_trough_sessions"], minimum=0, maximum=100_000
        ),
        "drawdown_trough_to_recovery_sessions": optional_int(
            raw["drawdown_trough_to_recovery_sessions"], minimum=0, maximum=100_000
        ),
        "drawdown_peak_to_recovery_sessions": optional_int(
            raw["drawdown_peak_to_recovery_sessions"], minimum=0, maximum=100_000
        ),
        "top_drawdown_episodes": (
            None
            if raw["top_drawdown_episodes"] is None
            else _validate_drawdown_episodes(raw["top_drawdown_episodes"])
        ),
        "annualized_volatility_pct": optional_number(
            raw["annualized_volatility_pct"], minimum=0
        ),
        "ulcer_index_pct": optional_number(raw["ulcer_index_pct"], minimum=0),
        "worst_day_return_pct": optional_number(raw["worst_day_return_pct"]),
        "worst_month_return_pct": optional_number(raw["worst_month_return_pct"]),
        "cvar_95_daily_pct": optional_number(raw["cvar_95_daily_pct"]),
        "sharpe_ratio": optional_number(raw["sharpe_ratio"]),
        "sortino_ratio": optional_number(raw["sortino_ratio"]),
        "calmar_ratio": optional_number(raw["calmar_ratio"]),
        "longest_losing_streak_days": optional_int(
            raw["longest_losing_streak_days"], minimum=0, maximum=100_000
        ),
        "longest_losing_streak_months": optional_int(
            raw["longest_losing_streak_months"], minimum=0, maximum=10_000
        ),
        "sessions_with_exposure": optional_int(
            raw["sessions_with_exposure"], minimum=0, maximum=100_000
        ),
        "time_in_market_pct": optional_number(
            raw["time_in_market_pct"], minimum=0, maximum=100
        ),
        "mean_exposure_pct": optional_number(raw["mean_exposure_pct"], minimum=0),
        "median_exposure_pct": optional_number(raw["median_exposure_pct"], minimum=0),
        "minimum_exposure_pct": optional_number(raw["minimum_exposure_pct"], minimum=0),
        "maximum_exposure_pct": optional_number(raw["maximum_exposure_pct"], minimum=0),
        "mean_idle_cash_pct": optional_number(raw["mean_idle_cash_pct"]),
        "fees_inr": optional_number(raw["fees_inr"], minimum=0),
        "turnover_inr": optional_number(raw["turnover_inr"], minimum=0),
        "open_positions": optional_int(
            raw["open_positions"], minimum=0, maximum=1_000_000
        ),
        "fills": optional_int(raw["fills"], minimum=0, maximum=1_000_000),
        "closed_trades": optional_int(
            raw["closed_trades"], minimum=0, maximum=1_000_000
        ),
        "winning_trades": optional_int(
            raw["winning_trades"], minimum=0, maximum=1_000_000
        ),
        "losing_trades": optional_int(
            raw["losing_trades"], minimum=0, maximum=1_000_000
        ),
        "breakeven_trades": optional_int(
            raw["breakeven_trades"], minimum=0, maximum=1_000_000
        ),
        "win_rate_pct": optional_number(raw["win_rate_pct"], minimum=0, maximum=100),
        "average_winning_trade_inr": optional_number(raw["average_winning_trade_inr"]),
        "average_losing_trade_inr": optional_number(raw["average_losing_trade_inr"]),
        "median_winning_trade_inr": optional_number(raw["median_winning_trade_inr"]),
        "median_losing_trade_inr": optional_number(raw["median_losing_trade_inr"]),
        "payoff_ratio": optional_number(raw["payoff_ratio"], minimum=0),
        "profit_factor": optional_number(raw["profit_factor"], minimum=0),
        "largest_winning_trade_inr": optional_number(raw["largest_winning_trade_inr"]),
        "largest_losing_trade_inr": optional_number(raw["largest_losing_trade_inr"]),
        "expectancy_per_trade_inr": optional_number(raw["expectancy_per_trade_inr"]),
        "average_winning_trade_r": optional_number(raw["average_winning_trade_r"]),
        "average_losing_trade_r": optional_number(raw["average_losing_trade_r"]),
        "median_winning_trade_r": optional_number(raw["median_winning_trade_r"]),
        "median_losing_trade_r": optional_number(raw["median_losing_trade_r"]),
        "payoff_ratio_r": optional_number(raw["payoff_ratio_r"], minimum=0),
        "profit_factor_r": optional_number(raw["profit_factor_r"], minimum=0),
        "largest_winning_trade_r": optional_number(raw["largest_winning_trade_r"]),
        "largest_losing_trade_r": optional_number(raw["largest_losing_trade_r"]),
        "expectancy_r": optional_number(raw["expectancy_r"]),
        "total_net_r": optional_number(raw["total_net_r"]),
        "max_drawdown_r": optional_number(raw["max_drawdown_r"], maximum=0),
        "net_r_to_max_drawdown_r": optional_number(raw["net_r_to_max_drawdown_r"]),
        "longest_losing_streak_trades": optional_int(
            raw["longest_losing_streak_trades"], minimum=0, maximum=1_000_000
        ),
        "longest_winning_streak_trades": optional_int(
            raw["longest_winning_streak_trades"], minimum=0, maximum=1_000_000
        ),
        "average_holding_sessions": optional_number(
            raw["average_holding_sessions"], minimum=0
        ),
        "median_holding_sessions": optional_number(
            raw["median_holding_sessions"], minimum=0
        ),
    }
    for key, metric in metrics.items():
        if (
            metric is None
            and key not in unavailable
            and f"metrics.{key}" not in unavailable
        ):
            raise ValueError(f"missing unavailable reason for {key}")
    return metrics


def _validate_performance_series(value: object) -> dict[str, Any]:
    raw = require_mapping(value, _BACKTEST_SERIES_KEYS)
    dates = require_list(raw["session_dates"], maximum=5000)
    navs = require_list(raw["nav_inr"], maximum=5000)
    invested = require_list(raw["invested_inr"], maximum=5000)
    cash = require_list(raw["cash_inr"], maximum=5000)
    exposures = require_list(raw["exposure_pct"], maximum=5000)
    drawdowns = require_list(raw["drawdown_pct"], maximum=5000)
    if (
        not len(dates)
        == len(navs)
        == len(invested)
        == len(cash)
        == len(exposures)
        == len(drawdowns)
    ):
        raise ValueError("performance series length mismatch")
    cleaned_dates: list[str] = []
    previous: str | None = None
    for item in dates:
        parsed = require_iso_date(item)
        if previous is not None and parsed <= previous:
            raise ValueError("performance series dates must be strictly increasing")
        previous = parsed
        cleaned_dates.append(parsed)
    return {
        "starting_capital_inr": require_number(raw["starting_capital_inr"], minimum=1),
        "basis": require_string(raw["basis"], maximum=64),
        "session_dates": cleaned_dates,
        "nav_inr": [require_number(item, minimum=0) for item in navs],
        "invested_inr": [require_number(item, minimum=0) for item in invested],
        "cash_inr": [require_number(item) for item in cash],
        "exposure_pct": [require_number(item, minimum=0) for item in exposures],
        "drawdown_pct": [require_number(item, maximum=0) for item in drawdowns],
    }


def _validate_monthly_drawdowns(value: object) -> list[dict[str, Any]]:
    rows = require_list(value, maximum=240)
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    previous_month: str | None = None
    for item in rows:
        row = require_mapping(item, _MONTHLY_DRAWDOWN_KEYS)
        month = row["month"]
        if type(month) is not str or _MONTH_RE.fullmatch(month) is None:
            raise ValueError("invalid drawdown month")
        if month in seen or (previous_month is not None and month < previous_month):
            raise ValueError("duplicate or unsorted drawdown month")
        seen.add(month)
        previous_month = month
        peak_date = _validate_optional_iso_date(row["peak_date"])
        trough_date = _validate_optional_iso_date(row["trough_date"])
        recovery_date = _validate_optional_iso_date(row["recovery_date"])
        if (
            peak_date is not None
            and trough_date is not None
            and peak_date > trough_date
        ):
            raise ValueError("drawdown peak after trough")
        if (
            trough_date is not None
            and recovery_date is not None
            and recovery_date < trough_date
        ):
            raise ValueError("drawdown recovery before trough")
        result.append(
            {
                "month": month,
                "peak_date": peak_date,
                "trough_date": trough_date,
                "recovery_date": recovery_date,
                "peak_to_trough_drawdown_pct": require_number(
                    row["peak_to_trough_drawdown_pct"], maximum=0
                ),
                "end_of_month_drawdown_pct": require_number(
                    row["end_of_month_drawdown_pct"], maximum=0
                ),
                "partial": require_bool(row["partial"]),
                "evaluated_sessions": require_int(
                    row["evaluated_sessions"], minimum=0, maximum=10_000
                ),
            }
        )
    return result


def _validate_benchmark_metadata_value(  # noqa: C901 - bounded metadata tree
    value: object, *, depth: int = 0
) -> None:
    if value is None or type(value) is bool:
        return
    if type(value) is str:
        if len(value) > 500:
            raise ValueError("invalid benchmark metadata string")
        return
    if type(value) in (int, float):
        require_number(value)
        return
    if depth >= 3:
        raise ValueError("invalid benchmark metadata nesting")
    if isinstance(value, list):
        if len(value) > 32:
            raise ValueError("invalid benchmark metadata list")
        for item in value:
            _validate_benchmark_metadata_value(item, depth=depth + 1)
        return
    if isinstance(value, dict):
        if len(value) > 32:
            raise ValueError("invalid benchmark metadata mapping")
        for key, item in value.items():
            if type(key) is not str or not 1 <= len(key) <= 64:
                raise ValueError("invalid benchmark metadata key")
            _validate_benchmark_metadata_value(item, depth=depth + 1)
        return
    raise ValueError("invalid benchmark metadata value")


def _validate_benchmark_metadata(
    value: object, *, status: str
) -> dict[str, Any] | None:
    if value is None:
        if status == "AVAILABLE":
            raise ValueError("benchmark metadata required")
        return None
    if not isinstance(value, dict):
        raise ValueError("invalid benchmark metadata")
    _validate_benchmark_metadata_value(value)
    if status == "AVAILABLE":
        for field in ("benchmark_id", "source", "sha256"):
            raw = value.get(field)
            if type(raw) is not str or not raw.strip():
                raise ValueError("benchmark metadata incomplete")
        basis = value.get("basis")
        if type(basis) is not str or basis not in {"TOTAL_RETURN", "PRICE_RETURN"}:
            raise ValueError("benchmark metadata incomplete")
    return dict(value)


def _validate_benchmark_relative(value: object) -> dict[str, Any]:
    raw = require_mapping(value, _BENCHMARK_RELATIVE_KEYS)
    status = raw["status"]
    if type(status) is not str or status not in {"AVAILABLE", "UNAVAILABLE"}:
        raise ValueError("invalid benchmark status")
    reason = optional_string(raw["reason"], maximum=96)
    if status == "UNAVAILABLE" and reason is None:
        raise ValueError("benchmark unavailable reason required")
    if status == "AVAILABLE" and reason is not None:
        raise ValueError("available benchmark cannot carry reason")
    metadata = _validate_benchmark_metadata(raw["metadata"], status=status)
    result: dict[str, Any] = {
        "status": status,
        "reason": reason,
        "metadata": metadata,
    }
    for field in _BENCHMARK_RELATIVE_FIELDS:
        raw_value = raw[field]
        parsed: Any
        if field in {"paired_return_count", "up_capture_days", "down_capture_days"}:
            parsed = optional_int(raw_value, minimum=0, maximum=1_000_000)
        elif field == "r_squared":
            parsed = optional_number(raw_value, minimum=0, maximum=1)
        elif field == "tracking_error_annualized_pct":
            parsed = optional_number(raw_value, minimum=0)
        else:
            parsed = optional_number(raw_value)
        result[field] = parsed
    if status == "UNAVAILABLE" and any(
        result[field] is not None for field in _BENCHMARK_RELATIVE_FIELDS
    ):
        raise ValueError("unavailable benchmark cannot carry values")
    return result


def _validate_provenance(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("invalid provenance")
    if value.get("metric_contract_version") != BACKTEST_PERFORMANCE_SCHEMA:
        raise ValueError("invalid metric contract version")
    return dict(value)


def validate_backtest_performance_report(  # noqa: C901
    value: object,
) -> dict[str, Any]:
    raw = require_mapping(value, _BACKTEST_PERFORMANCE_KEYS)
    if raw["schema"] != BACKTEST_PERFORMANCE_SCHEMA:
        raise ValueError("unsupported performance schema")
    if raw["scope"] != "ACCOUNT":
        raise ValueError("unsupported performance scope")
    status = raw["status"]
    if type(status) is not str or status not in {"COMPLETE", "PARTIAL", "UNAVAILABLE"}:
        raise ValueError("invalid performance status")
    classification = raw["classification"]
    if type(classification) is not str or classification not in {
        "SANITIZED_SYNTHETIC_FIXTURE",
        "RETAINED_ENGINE_REPORT",
    }:
        raise ValueError("invalid report classification")
    synthetic = require_bool(raw["synthetic"])
    if classification == "SANITIZED_SYNTHETIC_FIXTURE" and not synthetic:
        raise ValueError("synthetic fixture must be marked synthetic")
    if classification == "RETAINED_ENGINE_REPORT" and synthetic:
        raise ValueError("retained engine report cannot be synthetic")
    profile = raw["profile"]
    if type(profile) is not str or profile not in BACKTEST_PROFILES:
        raise ValueError("unsupported backtest profile")
    unavailable = _validate_unavailable(raw["unavailable"])
    metrics = _validate_performance_metrics(raw["metrics"], unavailable)
    raw_series = raw["series"]
    if raw_series is None:
        if "series" not in unavailable and "daily_series" not in unavailable:
            raise ValueError("missing unavailable reason for series")
        series: dict[str, Any] | None = None
    else:
        series = _validate_performance_series(raw_series)
    monthly_drawdowns = _validate_monthly_drawdowns(raw["monthly_drawdowns"])
    benchmark_relative = _validate_benchmark_relative(raw["benchmark_relative"])
    benchmark_reason = optional_string(raw["benchmark_unavailable_reason"], maximum=96)
    if benchmark_relative["status"] == "AVAILABLE" and benchmark_reason is not None:
        raise ValueError("available benchmark cannot carry unavailable reason")
    if (
        benchmark_relative["status"] == "UNAVAILABLE"
        and benchmark_reason is not None
        and benchmark_reason != benchmark_relative["reason"]
    ):
        raise ValueError("benchmark unavailable reason mismatch")
    period_returns = require_mapping(
        raw["period_returns"], ("monthly_returns", "annual_returns")
    )
    trades = [
        _validate_trade(item) for item in require_list(raw["trades"], maximum=5000)
    ]
    if len({row["trade_id"] for row in trades}) != len(trades):
        raise ValueError("duplicate trade id")
    open_positions = [
        _validate_open_position(item)
        for item in require_list(raw["open_positions"], maximum=500)
    ]
    if len({row["symbol"] for row in open_positions}) != len(open_positions):
        raise ValueError("duplicate open position")
    unfilled = [
        _validate_unfilled_signal(item)
        for item in require_list(raw["unfilled_signals"], maximum=500)
    ]
    if len({row["signal_id"] for row in unfilled}) != len(unfilled):
        raise ValueError("duplicate signal id")
    return {
        "schema": BACKTEST_PERFORMANCE_SCHEMA,
        "scope": "ACCOUNT",
        "status": raw["status"],
        "report_id": _require_id(raw["report_id"]),
        "classification": classification,
        "synthetic": synthetic,
        "generated_at": require_iso_instant(raw["generated_at"]),
        "engine_revision": require_string(raw["engine_revision"], maximum=128),
        "profile": profile,
        "profile_version": require_string(raw["profile_version"], maximum=64),
        "research_label": require_string(raw["research_label"], maximum=300),
        "supported_history": require_string(raw["supported_history"], maximum=300),
        "calendar": require_string(raw["calendar"], maximum=300),
        "actual_sessions": require_int(
            raw["actual_sessions"], minimum=0, maximum=100_000
        ),
        "indicator_warmup_sessions": require_int(
            raw["indicator_warmup_sessions"], minimum=0, maximum=100_000
        ),
        "starting_cash_inr": require_int(
            raw["starting_cash_inr"], minimum=1, maximum=1_000_000_000_000
        ),
        "cost_bps": require_int(
            raw["cost_bps"],
            minimum=BACKTEST_COST_BPS_MIN,
            maximum=BACKTEST_COST_BPS_MAX,
        ),
        "accounting_policy": require_string(raw["accounting_policy"], maximum=300),
        "input_fingerprints": _validate_fingerprints(raw["input_fingerprints"]),
        "provenance": _validate_provenance(raw["provenance"]),
        "metrics": metrics,
        "unavailable": unavailable,
        "series": series,
        "monthly_drawdowns": monthly_drawdowns,
        "benchmark_relative": benchmark_relative,
        "benchmark_unavailable_reason": benchmark_reason,
        "period_returns": {
            "monthly_returns": _validate_performance_period_returns(
                period_returns["monthly_returns"], pattern=_MONTH_RE, maximum=240
            ),
            "annual_returns": _validate_performance_period_returns(
                period_returns["annual_returns"], pattern=_YEAR_RE, maximum=50
            ),
        },
        "regime_breakdown": _validate_regime_breakdown(raw["regime_breakdown"]),
        "trades": trades,
        "open_positions": open_positions,
        "unfilled_signals": unfilled,
        "disclosure": require_string(raw["disclosure"], maximum=1000),
    }


def validate_backtest_performance_suite(value: object) -> dict[str, Any]:
    raw = require_mapping(value, _BACKTEST_PERFORMANCE_SUITE_KEYS)
    if raw["schema"] != BACKTEST_PERFORMANCE_SUITE_SCHEMA:
        raise ValueError("unsupported performance suite schema")
    if raw["classification"] != "SANITIZED_SYNTHETIC_FIXTURE":
        raise ValueError("performance suite must be a synthetic fixture")
    if require_bool(raw["synthetic"]) is not True:
        raise ValueError("performance suite must be marked synthetic")
    reports = [
        validate_backtest_performance_report(item)
        for item in require_list(raw["reports"], maximum=len(BACKTEST_PROFILES))
    ]
    if not reports:
        raise ValueError("empty performance suite")
    profiles = [item["profile"] for item in reports]
    if len(set(profiles)) != len(profiles):
        raise ValueError("duplicate performance profile")
    if len({item["report_id"] for item in reports}) != len(reports):
        raise ValueError("duplicate performance report id")
    return {
        "schema": BACKTEST_PERFORMANCE_SUITE_SCHEMA,
        "classification": "SANITIZED_SYNTHETIC_FIXTURE",
        "synthetic": True,
        "report_id": _require_id(raw["report_id"]),
        "generated_at": require_iso_instant(raw["generated_at"]),
        "engine_revision": require_string(raw["engine_revision"], maximum=128),
        "disclosure": require_string(raw["disclosure"], maximum=1000),
        "reports": reports,
    }


def validate_backtest_report(value: object) -> dict[str, Any]:
    raw = require_mapping(value, _BACKTEST_KEYS)
    if raw["schema"] != BACKTEST_SCHEMA:
        raise ValueError("unsupported backtest schema")
    if type(raw["classification"]) is not str or raw["classification"] not in {
        "SANITIZED_SYNTHETIC_FIXTURE",
        "RETAINED_ENGINE_REPORT",
    }:
        raise ValueError("invalid report classification")
    profile = raw["profile"]
    if type(profile) is not str or profile not in BACKTEST_PROFILES:
        raise ValueError("unsupported backtest profile")
    trades = [
        _validate_trade(item) for item in require_list(raw["trades"], maximum=5000)
    ]
    if len({row["trade_id"] for row in trades}) != len(trades):
        raise ValueError("duplicate trade id")
    open_positions = [
        _validate_open_position(item)
        for item in require_list(raw["open_positions"], maximum=500)
    ]
    if len({row["symbol"] for row in open_positions}) != len(open_positions):
        raise ValueError("duplicate open position")
    unfilled = [
        _validate_unfilled_signal(item)
        for item in require_list(raw["unfilled_signals"], maximum=500)
    ]
    if len({row["signal_id"] for row in unfilled}) != len(unfilled):
        raise ValueError("duplicate signal id")
    monthly = _validate_periodic_returns(
        raw["monthly_returns"], pattern=_MONTH_RE, maximum=240
    )
    annual = _validate_periodic_returns(
        raw["annual_returns"], pattern=_YEAR_RE, maximum=50
    )
    return {
        "schema": BACKTEST_SCHEMA,
        "classification": raw["classification"],
        "report_id": _require_id(raw["report_id"]),
        "generated_at": require_iso_instant(raw["generated_at"]),
        "engine_revision": require_string(raw["engine_revision"], maximum=128),
        "profile": profile,
        "profile_version": require_string(raw["profile_version"], maximum=64),
        "research_label": require_string(raw["research_label"], maximum=300),
        "supported_history": require_string(raw["supported_history"], maximum=300),
        "calendar": require_string(raw["calendar"], maximum=300),
        "actual_sessions": require_int(
            raw["actual_sessions"], minimum=0, maximum=100_000
        ),
        "indicator_warmup_sessions": require_int(
            raw["indicator_warmup_sessions"], minimum=0, maximum=100_000
        ),
        "starting_cash_inr": require_int(
            raw["starting_cash_inr"], minimum=1, maximum=1_000_000_000_000
        ),
        "cost_bps": require_int(raw["cost_bps"], minimum=0, maximum=500),
        "accounting_policy": require_string(raw["accounting_policy"], maximum=300),
        "input_fingerprints": _validate_fingerprints(raw["input_fingerprints"]),
        "metrics": _validate_metrics(raw["metrics"]),
        "equity_curve": _validate_equity_curve(raw["equity_curve"]),
        "monthly_returns": monthly,
        "annual_returns": annual,
        "regime_breakdown": _validate_regime_breakdown(raw["regime_breakdown"]),
        "trades": trades,
        "open_positions": open_positions,
        "unfilled_signals": unfilled,
        "disclosure": require_string(raw["disclosure"], maximum=1000),
    }


def _validate_paper_metrics(value: object) -> dict[str, Any]:
    raw = require_mapping(value, _PAPER_METRIC_KEYS)
    return {key: optional_number(raw[key]) for key in _PAPER_METRIC_KEYS}


def _validate_paper_profile(value: object) -> dict[str, Any]:
    row = require_mapping(value, _PAPER_PROFILE_KEYS)
    profile = row["profile"]
    if type(profile) is not str or profile not in PAPER_PROFILES:
        raise ValueError("unsupported paper profile")
    if row["promotion"] != "NONE":
        raise ValueError("paper promotion must be NONE")
    if type(row["status"]) is not str or row["status"] not in {
        "SHADOW_TRACKING",
        "UNAVAILABLE",
        "STALE",
    }:
        raise ValueError("invalid paper status")
    last = row["last_observation_at"]
    return {
        "profile": profile,
        "profile_version": require_string(row["profile_version"], maximum=64),
        "promotion": "NONE",
        "status": row["status"],
        "sessions": require_int(row["sessions"], minimum=0, maximum=100_000),
        "last_observation_at": None if last is None else require_iso_instant(last),
        "metrics": _validate_paper_metrics(row["metrics"]),
        "notes": require_string(row["notes"], maximum=500),
    }


def validate_paper_report(value: object) -> dict[str, Any]:
    raw = require_mapping(value, _PAPER_KEYS)
    if raw["schema"] != PAPER_SCHEMA:
        raise ValueError("unsupported paper schema")
    if type(raw["classification"]) is not str or raw["classification"] not in {
        "SANITIZED_SYNTHETIC_FIXTURE",
        "RETAINED_PAPER_REPORT",
    }:
        raise ValueError("invalid paper classification")
    if raw["promotion_status"] != "NONE":
        raise ValueError("paper report promotion must be NONE")
    profiles = [
        _validate_paper_profile(item)
        for item in require_list(raw["profiles"], maximum=20)
    ]
    if not profiles or len({row["profile"] for row in profiles}) != len(profiles):
        raise ValueError("duplicate or empty paper profiles")
    return {
        "schema": PAPER_SCHEMA,
        "classification": raw["classification"],
        "report_id": _require_id(raw["report_id"]),
        "generated_at": require_iso_instant(raw["generated_at"]),
        "as_of": require_iso_instant(raw["as_of"]),
        "promotion_status": "NONE",
        "disclosure": require_string(raw["disclosure"], maximum=1000),
        "profiles": profiles,
    }


def load_backtest_report() -> dict[str, Any]:
    try:
        raw = load_fixed_json_snapshot(
            directory_setting="SWING_WEB_EVALUATION_DIR",
            filename="backtest.json",
            max_bytes_setting="SWING_WEB_EVALUATION_MAX_BYTES",
            default_max_bytes=4_000_000,
            missing_code="NO_RETAINED_BACKTEST_REPORT",
            malformed_code="MALFORMED_BACKTEST_REPORT",
            unavailable_code="UNAVAILABLE_BACKTEST_REPORT",
        )
        report = validate_backtest_report(raw)
        return {"status": "AVAILABLE", "reason": None, "report": report}
    except (SnapshotLoadError, ValueError) as exc:
        reason = (
            exc.code
            if isinstance(exc, SnapshotLoadError)
            else "MALFORMED_BACKTEST_REPORT"
        )
        return {"status": "UNAVAILABLE", "reason": reason, "report": None}


def load_backtest_performance_suite() -> dict[str, Any]:
    try:
        raw = load_fixed_json_snapshot(
            directory_setting="SWING_WEB_EVALUATION_DIR",
            filename="backtest-performance.json",
            max_bytes_setting="SWING_WEB_EVALUATION_MAX_BYTES",
            default_max_bytes=4_000_000,
            missing_code="NO_RETAINED_BACKTEST_REPORT",
            malformed_code="MALFORMED_BACKTEST_REPORT",
            unavailable_code="UNAVAILABLE_BACKTEST_REPORT",
        )
        suite = validate_backtest_performance_suite(raw)
        return {"status": "AVAILABLE", "reason": None, "suite": suite}
    except (SnapshotLoadError, ValueError) as exc:
        reason = (
            exc.code
            if isinstance(exc, SnapshotLoadError)
            else "MALFORMED_BACKTEST_REPORT"
        )
        return {"status": "UNAVAILABLE", "reason": reason, "suite": None}


def load_paper_report() -> dict[str, Any]:
    try:
        raw = load_fixed_json_snapshot(
            directory_setting="SWING_WEB_EVALUATION_DIR",
            filename="paper.json",
            max_bytes_setting="SWING_WEB_EVALUATION_MAX_BYTES",
            default_max_bytes=4_000_000,
            missing_code="NO_RETAINED_PAPER_REPORT",
            malformed_code="MALFORMED_PAPER_REPORT",
            unavailable_code="UNAVAILABLE_PAPER_REPORT",
        )
        report = validate_paper_report(raw)
        return {"status": "AVAILABLE", "reason": None, "report": report}
    except (SnapshotLoadError, ValueError) as exc:
        reason = (
            exc.code if isinstance(exc, SnapshotLoadError) else "MALFORMED_PAPER_REPORT"
        )
        return {"status": "UNAVAILABLE", "reason": reason, "report": None}


__all__ = [
    "BACKTEST_CASH_MAX",
    "BACKTEST_CASH_MIN",
    "BACKTEST_CASH_PRESETS",
    "BACKTEST_COST_BPS_MAX",
    "BACKTEST_COST_BPS_MIN",
    "BACKTEST_DEFAULT_CASH_INR",
    "BACKTEST_DEFAULT_COST_BPS",
    "BACKTEST_DEFAULT_EXECUTION_MODE",
    "BACKTEST_DEFAULT_PROFILES",
    "BACKTEST_LOCAL_EXECUTION_MODE",
    "BACKTEST_LOCAL_UNWIRED_REASON",
    "BACKTEST_MAX_DATE",
    "BACKTEST_MAX_PROFILES",
    "BACKTEST_MAX_SPAN_DAYS",
    "BACKTEST_MIN_DATE",
    "BACKTEST_PERFORMANCE_SCHEMA",
    "BACKTEST_PERFORMANCE_SUITE_SCHEMA",
    "BACKTEST_PROFILES",
    "BACKTEST_SCHEMA",
    "PAPER_PROFILES",
    "PAPER_SCHEMA",
    "load_backtest_performance_suite",
    "load_backtest_report",
    "load_paper_report",
    "validate_backtest_performance_report",
    "validate_backtest_performance_suite",
    "validate_backtest_report",
    "validate_paper_report",
]
