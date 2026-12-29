"""Fail-closed Phase 7E retained evaluation snapshot loaders."""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from .snapshot_source import (
    SnapshotLoadError,
    load_fixed_json_snapshot,
    optional_digest,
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
    "max_drawdown_pct",
    "max_drawdown_inr",
    "drawdown_peak_date",
    "drawdown_trough_date",
    "drawdown_recovery_date",
    "drawdown_peak_to_recovery_sessions",
    "win_rate_pct",
    "profit_factor",
    "expectancy_per_trade_inr",
    "closed_trades",
    "winning_trades",
    "losing_trades",
    "breakeven_trades",
    "open_positions",
    "calmar_ratio",
    "sharpe_ratio",
    "sortino_ratio",
    "turnover_inr",
    "fees_inr",
    "positive_years",
    "mean_exposure_pct",
    "time_in_market_pct",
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
_BENCHMARK_RELATIVE_KEYS = (
    "status",
    "reason",
    "alpha_annualized_pct",
    "beta",
    "r_squared",
    "excess_cagr_pp",
    "tracking_error_annualized_pct",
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


def _validate_performance_metrics(
    value: object, unavailable: dict[str, list[str]]
) -> dict[str, Any]:
    raw = require_mapping(value, _BACKTEST_PERFORMANCE_METRIC_KEYS)
    metrics: dict[str, Any] = {
        "starting_capital_inr": require_number(raw["starting_capital_inr"], minimum=1),
        "ending_capital_inr": optional_number(raw["ending_capital_inr"], minimum=0),
        "net_profit_inr": optional_number(raw["net_profit_inr"]),
        "total_return_pct": optional_number(raw["total_return_pct"]),
        "cagr_pct": optional_number(raw["cagr_pct"]),
        "partial_period": require_bool(raw["partial_period"]),
        "evaluation_sessions": require_int(
            raw["evaluation_sessions"], minimum=0, maximum=100_000
        ),
        "max_drawdown_pct": optional_number(raw["max_drawdown_pct"], maximum=0),
        "max_drawdown_inr": optional_number(raw["max_drawdown_inr"]),
        "drawdown_peak_date": _validate_optional_iso_date(raw["drawdown_peak_date"]),
        "drawdown_trough_date": _validate_optional_iso_date(
            raw["drawdown_trough_date"]
        ),
        "drawdown_recovery_date": _validate_optional_iso_date(
            raw["drawdown_recovery_date"]
        ),
        "drawdown_peak_to_recovery_sessions": (
            None
            if raw["drawdown_peak_to_recovery_sessions"] is None
            else require_int(
                raw["drawdown_peak_to_recovery_sessions"], minimum=0, maximum=100_000
            )
        ),
        "win_rate_pct": optional_number(raw["win_rate_pct"], minimum=0, maximum=100),
        "profit_factor": optional_number(raw["profit_factor"], minimum=0),
        "expectancy_per_trade_inr": optional_number(raw["expectancy_per_trade_inr"]),
        "closed_trades": (
            None
            if raw["closed_trades"] is None
            else require_int(raw["closed_trades"], minimum=0, maximum=1_000_000)
        ),
        "winning_trades": (
            None
            if raw["winning_trades"] is None
            else require_int(raw["winning_trades"], minimum=0, maximum=1_000_000)
        ),
        "losing_trades": (
            None
            if raw["losing_trades"] is None
            else require_int(raw["losing_trades"], minimum=0, maximum=1_000_000)
        ),
        "breakeven_trades": (
            None
            if raw["breakeven_trades"] is None
            else require_int(raw["breakeven_trades"], minimum=0, maximum=1_000_000)
        ),
        "open_positions": (
            None
            if raw["open_positions"] is None
            else require_int(raw["open_positions"], minimum=0, maximum=1_000_000)
        ),
        "calmar_ratio": optional_number(raw["calmar_ratio"]),
        "sharpe_ratio": optional_number(raw["sharpe_ratio"]),
        "sortino_ratio": optional_number(raw["sortino_ratio"]),
        "turnover_inr": optional_number(raw["turnover_inr"], minimum=0),
        "fees_inr": optional_number(raw["fees_inr"], minimum=0),
        "positive_years": (
            None
            if raw["positive_years"] is None
            else require_int(raw["positive_years"], minimum=0, maximum=500)
        ),
        "mean_exposure_pct": optional_number(raw["mean_exposure_pct"], minimum=0),
        "time_in_market_pct": optional_number(
            raw["time_in_market_pct"], minimum=0, maximum=100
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


def _validate_benchmark_relative(value: object) -> dict[str, Any] | None:
    if value is None:
        return None
    raw = require_mapping(value, _BENCHMARK_RELATIVE_KEYS)
    status = raw["status"]
    if type(status) is not str or status not in {"AVAILABLE", "UNAVAILABLE"}:
        raise ValueError("invalid benchmark status")
    reason = optional_string(raw["reason"], maximum=96)
    if status == "UNAVAILABLE" and reason is None:
        raise ValueError("benchmark unavailable reason required")
    if status == "AVAILABLE" and reason is not None:
        raise ValueError("available benchmark cannot carry reason")
    return {
        "status": status,
        "reason": reason,
        "alpha_annualized_pct": optional_number(raw["alpha_annualized_pct"]),
        "beta": optional_number(raw["beta"]),
        "r_squared": optional_number(raw["r_squared"], minimum=0, maximum=1),
        "excess_cagr_pp": optional_number(raw["excess_cagr_pp"]),
        "tracking_error_annualized_pct": optional_number(
            raw["tracking_error_annualized_pct"], minimum=0
        ),
    }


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
    series = _validate_performance_series(raw["series"])
    monthly_drawdowns = _validate_monthly_drawdowns(raw["monthly_drawdowns"])
    benchmark_relative = _validate_benchmark_relative(raw["benchmark_relative"])
    benchmark_reason = optional_string(raw["benchmark_unavailable_reason"], maximum=96)
    if (
        benchmark_relative is None
        and benchmark_reason is None
        and "benchmark_relative" not in unavailable
    ):
        raise ValueError("benchmark unavailable reason required")
    if benchmark_relative is not None and benchmark_reason is not None:
        raise ValueError("available benchmark cannot carry unavailable reason")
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
            "monthly_returns": _validate_periodic_returns(
                period_returns["monthly_returns"], pattern=_MONTH_RE, maximum=240
            ),
            "annual_returns": _validate_periodic_returns(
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
