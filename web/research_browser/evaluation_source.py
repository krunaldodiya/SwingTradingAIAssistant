"""Fail-closed Phase 7E retained evaluation snapshot loaders."""

from __future__ import annotations

import copy
import math
import re
import statistics
from collections.abc import Mapping
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any

from .engine_benchmark import (
    BENCHMARK_PERCENTILES,
    BENCHMARK_TELEMETRY_SCHEMA,
    make_benchmark_telemetry,
    percentile_ms,
    summarize_stage_samples,
    validate_benchmark_telemetry,
)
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
# Single source of truth for the slice 1 LOCAL_ENGINE supported domain.
LOCAL_ENGINE_SLICE1_WINDOW_START = "2015-01-01"
LOCAL_ENGINE_SLICE1_WINDOW_END = "2026-12-14"
LOCAL_ENGINE_SLICE1_CAPITAL_INR = 1_000_000
LOCAL_ENGINE_SUPPORTED_COST_BPS = (25, 50)
PAPER_PROFILES = (
    "BASELINE_R4",
    "GATE_RANK_NOVOL_PLUS_RETAIN",
    "NOVOL15_CLENOW10_BREADTH42_CAP30",
    "NOVOL15_CL10_WEEKLY3D_B42C30",
)

# ---------------------------------------------------------------------------
# Unified canonical profile registry (8 web strings -> canonical kernel IDs)
# ---------------------------------------------------------------------------
BACKTEST_CANONICAL_PROFILES = (
    "BASELINE_R4",
    "GATE_RANK_NOVOL_PLUS_RETAIN",
    "NOVOL15_CLENOW10_BREADTH42_CAP30",
    "NOVOL15_CL10_WEEKLY3D_B42C30",
)
_PROFILE_ALIAS_GROUPS: dict[str, tuple[str, ...]] = {
    "BASELINE_R4": ("BASELINE_R4",),
    "GATE_RANK_NOVOL_PLUS_RETAIN": (
        "GATE_RANK_NOVOL_PLUS_RETAIN",
        "NOVOL25_RETAIN",
    ),
    "NOVOL15_CLENOW10_BREADTH42_CAP30": ("NOVOL15_CLENOW10_BREADTH42_CAP30",),
    "NOVOL15_CL10_WEEKLY3D_B42C30": ("NOVOL15_CL10_WEEKLY3D_B42C30",),
}
_LOCAL_ENGINE_WIRED_PROFILES = frozenset({"BASELINE_R4", "GATE_RANK_NOVOL_PLUS_RETAIN"})
_RUNNER_PROFILE_BY_CANONICAL = {
    "BASELINE_R4": "BASELINE_R4",
    "GATE_RANK_NOVOL_PLUS_RETAIN": "NOVOL25_RETAIN",
}


def _profile_entry(
    web_id: str,
    canonical: str | None,
    *,
    kernel_supported: bool,
    local_engine_supported: bool,
    reason: str | None,
) -> dict[str, Any]:
    if canonical is None:
        alias_of = None
        aliases: list[str] = []
        capability = "UNSUPPORTED_PROFILE"
    else:
        alias_of = None if canonical == web_id else canonical
        aliases = list(_PROFILE_ALIAS_GROUPS.get(canonical, (web_id,)))
        if local_engine_supported:
            capability = "ALIAS_SUPPORTED" if alias_of else "SUPPORTED"
        else:
            capability = "UNSUPPORTED_PROFILE"
    return {
        "profile": web_id,
        "canonical_profile": canonical,
        "canonical_kernel_id": canonical,
        "alias_of": alias_of,
        "aliases": aliases,
        "profile_aliases_resolved": aliases,
        "kernel_supported": bool(kernel_supported),
        "fixture_supported": True,
        "local_engine_supported": bool(local_engine_supported),
        "capability_status": capability,
        "reason": reason,
        "universe": "NIFTY_500" if canonical in _LOCAL_ENGINE_WIRED_PROFILES else None,
        "runner_profile": _RUNNER_PROFILE_BY_CANONICAL.get(canonical)
        if canonical and local_engine_supported
        else None,
        "execution_modes": [
            "SANDBOXED_FIXTURE",
            *(["LOCAL_ENGINE"] if local_engine_supported else []),
        ],
    }


BACKTEST_PROFILE_REGISTRY: dict[str, dict[str, Any]] = {
    "BASELINE_R4": _profile_entry(
        "BASELINE_R4",
        "BASELINE_R4",
        kernel_supported=True,
        local_engine_supported=True,
        reason=None,
    ),
    "GATE_RANK_NOVOL_PLUS_RETAIN": _profile_entry(
        "GATE_RANK_NOVOL_PLUS_RETAIN",
        "GATE_RANK_NOVOL_PLUS_RETAIN",
        kernel_supported=True,
        local_engine_supported=True,
        reason=None,
    ),
    "NOVOL25_RETAIN": _profile_entry(
        "NOVOL25_RETAIN",
        "GATE_RANK_NOVOL_PLUS_RETAIN",
        kernel_supported=True,
        local_engine_supported=True,
        reason=None,
    ),
    "NOVOL15_CLENOW10_BREADTH42_CAP30": _profile_entry(
        "NOVOL15_CLENOW10_BREADTH42_CAP30",
        "NOVOL15_CLENOW10_BREADTH42_CAP30",
        kernel_supported=True,
        local_engine_supported=False,
        reason="LOCAL_ENGINE_PROFILE_REPLAY_NOT_WIRED",
    ),
    "NOVOL15_CL10_WEEKLY3D_B42C30": _profile_entry(
        "NOVOL15_CL10_WEEKLY3D_B42C30",
        "NOVOL15_CL10_WEEKLY3D_B42C30",
        kernel_supported=True,
        local_engine_supported=False,
        reason="LOCAL_ENGINE_PROFILE_REPLAY_NOT_WIRED",
    ),
    "NOVOL15_CL10_WEEKLY5D_B42C30": _profile_entry(
        "NOVOL15_CL10_WEEKLY5D_B42C30",
        None,
        kernel_supported=False,
        local_engine_supported=False,
        reason="UNSUPPORTED_PROFILE_NOT_IN_CANONICAL_KERNEL",
    ),
    "NIFTY_500": _profile_entry(
        "NIFTY_500",
        None,
        kernel_supported=False,
        local_engine_supported=False,
        reason="UNIVERSE_NOT_A_PROFILE",
    ),
    "RANK_FIRST_R4": _profile_entry(
        "RANK_FIRST_R4",
        None,
        kernel_supported=False,
        local_engine_supported=False,
        reason="UNSUPPORTED_PROFILE_NOT_IN_CANONICAL_KERNEL",
    ),
}


class BacktestProfileError(ValueError):
    """Profile lookup/validation failure carrying a stable reason code."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(code)


def backtest_profile_registry() -> dict[str, dict[str, Any]]:
    """Return a JSON-safe copy of the unified profile capability registry."""
    return {
        profile: {
            **entry,
            "aliases": list(entry["aliases"]),
            "profile_aliases_resolved": list(entry["profile_aliases_resolved"]),
            "execution_modes": list(entry["execution_modes"]),
        }
        for profile, entry in BACKTEST_PROFILE_REGISTRY.items()
    }


def resolve_backtest_profile(profile: object) -> dict[str, Any]:
    """Resolve one web profile string to its registry entry."""
    if type(profile) is not str or profile not in BACKTEST_PROFILE_REGISTRY:
        raise BacktestProfileError("INVALID_PROFILE", "Unsupported backtest profile.")
    entry = BACKTEST_PROFILE_REGISTRY[profile]
    return {
        **entry,
        "aliases": list(entry["aliases"]),
        "profile_aliases_resolved": list(entry["profile_aliases_resolved"]),
        "execution_modes": list(entry["execution_modes"]),
    }


def resolve_backtest_profiles(
    profiles: object, *, deduplicate: bool = True
) -> list[dict[str, Any]]:
    """Resolve profile strings to canonical entries, deduplicating aliases."""
    if not isinstance(profiles, (list, tuple)):
        raise BacktestProfileError("INVALID_PROFILES", "profiles must be a list.")
    resolved: list[dict[str, Any]] = []
    seen_canonical: set[str] = set()
    for raw in profiles:
        entry = resolve_backtest_profile(raw)
        canonical = entry["canonical_profile"]
        if canonical is None:
            raise BacktestProfileError(
                "UNSUPPORTED_PROFILE", "Unsupported backtest profile."
            )
        if canonical in seen_canonical:
            if deduplicate:
                continue
            raise BacktestProfileError(
                "INVALID_PROFILES", "Aliases resolve to a duplicate canonical profile."
            )
        seen_canonical.add(canonical)
        resolved.append(entry)
    return resolved


# ---------------------------------------------------------------------------
# Separate validated LOCAL_ENGINE report envelope constants/schema
# ---------------------------------------------------------------------------
LOCAL_ENGINE_REQUEST_SCHEMA = "local-engine-request@v1"
LOCAL_ENGINE_JOB_SCHEMA = "local-engine-job-report@v1"
LOCAL_ENGINE_ERROR_SCHEMA = "local-engine-error@v1"
BACKTEST_ENGINE_SCHEMA = "backtest-engine-report@v1"
BACKTEST_ENGINE_ENVELOPE_SCHEMA = BACKTEST_ENGINE_SCHEMA
BACKTEST_ENGINE_SCHEMA_ALIASES = (
    "backtest-engine-report@v1",
    "backtest-engine-envelope@v1",
)
BACKTEST_ENGINE_CLASSIFICATION = "LOCAL_ENGINE_REPORT"
BACKTEST_ENGINE_PROVENANCE = "LOCAL_ENGINE"
BACKTEST_ENGINE_EXECUTION_MODE = "LOCAL_ENGINE"
BACKTEST_ENGINE_MAX_TRADES = 5000
BACKTEST_ENGINE_MAX_OPEN_POSITIONS = 500
BACKTEST_ENGINE_MAX_UNFILLED_SIGNALS = 500
_ENGINE_KEYS = (
    "schema",
    "classification",
    "synthetic",
    "report_id",
    "generated_at",
    "status",
    "execution_mode",
    "provenance",
    "profile",
    "requested_profile",
    "profile_aliases_resolved",
    "start_date",
    "end_date",
    "starting_capital_inr",
    "cost_model",
    "cost_bps",
    "universe",
    "input_digests",
    "run_revision",
    "engine_version",
    "kernel_version",
    "job_id",
    "job_parameters",
    "is_truncated",
    "total_trades",
    "total_open_positions",
    "total_unfilled_signals",
    "report",
    "benchmark",
    "disclosure",
)
_JOB_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}\Z")
_COST_MODEL_ALLOWED_KEYS = frozenset(
    {
        "cost_bps",
        "tariff",
        "extra_round_trip_bps",
        "stress_bps_per_side",
        "basis",
    }
)
_ENGINE_PROFILE_FIXTURE_MARKERS = (
    "synthetic",
    "sandbox",
    "fixture",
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
    entry_price = require_number(row["entry_price_inr"], minimum=0)
    exit_price = require_number(row["exit_price_inr"], minimum=0)
    quantity = require_int(row["quantity"], minimum=1, maximum=10_000_000)
    fees = require_number(row["fees_inr"], minimum=0)
    net_pnl = require_number(row["net_pnl_inr"])
    expected_net = (float(exit_price) - float(entry_price)) * quantity - float(fees)
    if not math.isfinite(expected_net) or abs(float(net_pnl) - expected_net) > 0.02:
        raise ValueError("trade net_pnl_inr does not reconcile")
    return {
        "trade_id": _require_id(row["trade_id"]),
        "position_id": _require_id(row["position_id"]),
        "symbol": require_symbol(row["symbol"]),
        "entry_date": entry_date,
        "exit_date": exit_date,
        "entry_price_inr": entry_price,
        "exit_price_inr": exit_price,
        "quantity": quantity,
        "fees_inr": fees,
        "net_pnl_inr": net_pnl,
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


# ---------------------------------------------------------------------------
# Strict integrity recomputation (canonical backtest-performance@v1 formulas)
# ---------------------------------------------------------------------------
_CURRENCY_TOLERANCE = 0.02
_ENDING_TOLERANCE = 0.011
_PCT_TOLERANCE = 0.011
_CAGR_TOLERANCE = 1e-5


def _close(actual: float, expected: float, tolerance: float) -> bool:
    return abs(float(actual) - float(expected)) <= float(tolerance)


def _paisa(value: object) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)


def _require_date_pair(value: object, label: str) -> tuple[str, str] | None:
    if value is None:
        return None
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError(f"invalid {label}")
    start = require_iso_date(value[0])
    end = require_iso_date(value[1])
    if start > end:
        raise ValueError(f"invalid {label}")
    return start, end


def _compute_trade_stats(trades: list[dict[str, Any]]) -> dict[str, Any]:
    ordered = sorted(
        trades,
        key=lambda row: (
            str(row["exit_date"]),
            str(row["entry_date"]),
            str(row["symbol"]),
            str(row["trade_id"]),
        ),
    )
    pnls = [_paisa(row["net_pnl_inr"]) for row in ordered]
    wins = [value for value in pnls if value > 0]
    losses = [value for value in pnls if value < 0]
    breakevens = [value for value in pnls if value == 0]

    def _streak(sign: int) -> int:
        best = current = 0
        for value in pnls:
            this_sign = 1 if value > 0 else -1 if value < 0 else 0
            if this_sign == sign:
                current += 1
                best = max(best, current)
            else:
                current = 0
        return best

    def _mean(values: list[Decimal]) -> float | None:
        return float(sum(values) / len(values)) if values else None

    win_values = sorted(float(v) for v in wins)
    loss_values = sorted(float(v) for v in losses)
    average_win = _mean(wins)
    average_loss = _mean(losses)
    return {
        "closed_trades": len(pnls),
        "winning_trades": len(wins),
        "losing_trades": len(losses),
        "breakeven_trades": len(breakevens),
        "win_rate_pct": (100.0 * len(wins) / len(pnls)) if pnls else None,
        "average_winning_trade_inr": average_win,
        "average_losing_trade_inr": average_loss,
        "median_winning_trade_inr": statistics.median(win_values)
        if win_values
        else None,
        "median_losing_trade_inr": statistics.median(loss_values)
        if loss_values
        else None,
        "payoff_ratio": (
            average_win / abs(average_loss)
            if average_win is not None and average_loss not in (None, 0)
            else None
        ),
        "profit_factor": (float(sum(wins) / abs(sum(losses))) if losses else None),
        "largest_winning_trade_inr": max(win_values) if win_values else None,
        "largest_losing_trade_inr": min(loss_values) if loss_values else None,
        "expectancy_per_trade_inr": _mean(pnls),
        "longest_winning_streak_trades": _streak(1),
        "longest_losing_streak_trades": _streak(-1),
        "fees_inr": float(sum(Decimal(str(row["fees_inr"])) for row in trades)),
        "turnover_inr": float(
            sum(
                (
                    Decimal(str(row["entry_price_inr"]))
                    + Decimal(str(row["exit_price_inr"]))
                )
                * Decimal(str(row["quantity"]))
                for row in trades
            )
        ),
    }


def _check_optional_metric_close(
    metrics: dict[str, Any], key: str, expected: float | None, tolerance: float
) -> None:
    actual = metrics.get(key)
    if expected is None:
        if actual is not None:
            raise ValueError(f"metric mismatch for {key}")
        return
    if actual is None:
        return
    if not _close(actual, expected, tolerance):
        raise ValueError(f"metric mismatch for {key}")


def _compute_drawdown_episodes(  # noqa: C901
    values: list[float], session_dates: list[str]
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """Mirror canonical backtest-performance@v1 non-overlapping episodes."""
    if len(values) != len(session_dates) + 1:
        raise ValueError("invalid drawdown episode inputs")

    def date_at(index: int) -> str:
        return session_dates[0] if index == 0 else session_dates[index - 1]

    episodes: list[dict[str, Any]] = []
    peak_idx = 0
    peak_value = float(values[0])
    in_episode = False
    trough_idx = 0
    trough_value = peak_value

    def append_episode(recovery_idx: int | None) -> None:
        depth_pct = 100.0 * (trough_value / peak_value - 1.0)
        episodes.append(
            {
                "depth_pct": depth_pct,
                "_peak_index": peak_idx,
                "_trough_index": trough_idx,
                "_peak_value": peak_value,
                "_trough_value": trough_value,
                "peak_date": date_at(peak_idx),
                "trough_date": date_at(trough_idx),
                "recovery_date": None
                if recovery_idx is None
                else date_at(recovery_idx),
                "peak_is_initial_capital": peak_idx == 0,
                "recovered": recovery_idx is not None,
                "peak_to_trough_sessions": trough_idx - peak_idx,
                "trough_to_recovery_sessions": (
                    None if recovery_idx is None else recovery_idx - trough_idx
                ),
                "peak_to_recovery_sessions": (
                    None if recovery_idx is None else recovery_idx - peak_idx
                ),
            }
        )

    for idx in range(1, len(values)):
        value = float(values[idx])
        if not in_episode:
            if value < peak_value:
                in_episode = True
                trough_idx = idx
                trough_value = value
            elif value > peak_value:
                peak_idx = idx
                peak_value = value
            continue
        if value < trough_value:
            trough_idx = idx
            trough_value = value
        if value >= peak_value:
            append_episode(idx)
            peak_idx = idx
            peak_value = value
            in_episode = False
    if in_episode:
        append_episode(None)
    sorted_episodes = sorted(
        episodes,
        key=lambda row: (
            row["depth_pct"],
            row["_peak_index"],
            row["_trough_index"],
        ),
    )
    cleaned = [
        {key: value for key, value in row.items() if not key.startswith("_")}
        for row in sorted_episodes[:3]
    ]
    primary = sorted_episodes[0] if sorted_episodes else None
    return cleaned, primary


def _check_performance_integrity(  # noqa: C901
    raw: dict[str, Any],
    metrics: dict[str, Any],
    series: dict[str, Any] | None,
    trades: list[dict[str, Any]],
    open_positions: list[dict[str, Any]],
    *,
    truncated: bool = False,
    total_trades: int | None = None,
    total_open_positions: int | None = None,
    start_bound: str | None = None,
    end_bound: str | None = None,
) -> None:
    """Recompute canonical accounting/dates/CAGR/drawdown/trade invariants."""
    if series is not None:
        dates = list(series["session_dates"])
        navs = [float(value) for value in series["nav_inr"]]
        invested = [float(value) for value in series["invested_inr"]]
        cash = [float(value) for value in series["cash_inr"]]
        exposures = [float(value) for value in series["exposure_pct"]]
        drawdowns = [float(value) for value in series["drawdown_pct"]]
        if not dates:
            raise ValueError("performance series must not be empty")
        first_day = date.fromisoformat(dates[0])
        last_day = date.fromisoformat(dates[-1])
        if start_bound is not None and dates[0] < start_bound:
            raise ValueError("session dates precede start_date bound")
        if end_bound is not None and dates[-1] > end_bound:
            raise ValueError("session dates exceed end_date bound")
        provenance = raw.get("provenance")
        if isinstance(provenance, dict):
            requested = _require_date_pair(
                provenance.get("requested_window"), "requested_window"
            )
            if requested is not None and (
                dates[0] < requested[0] or dates[-1] > requested[1]
            ):
                raise ValueError("session dates outside requested_window")
            effective = _require_date_pair(
                provenance.get("effective_window"), "effective_window"
            )
            if effective is not None and effective != (dates[0], dates[-1]):
                raise ValueError("effective_window does not match session_dates")
        starting_series = float(series["starting_capital_inr"])
        if not math.isfinite(starting_series) or starting_series <= 0:
            raise ValueError("invalid series starting capital")
        if not _close(
            float(raw["starting_cash_inr"]), starting_series, _ENDING_TOLERANCE
        ):
            raise ValueError("starting_cash_inr differs from series starting capital")
        _check_optional_metric_close(
            metrics,
            "starting_capital_inr",
            starting_series,
            _ENDING_TOLERANCE,
        )
        if int(raw["actual_sessions"]) != len(dates):
            raise ValueError("actual_sessions differs from session_dates")
        peak = starting_series
        expected_drawdowns: list[float] = []
        for index, (nav, inv, row_cash, exposure, drawdown) in enumerate(
            zip(navs, invested, cash, exposures, drawdowns, strict=True)
        ):
            if not math.isfinite(nav) or nav < 0:
                raise ValueError("invalid nav series")
            if not _close(nav, inv + row_cash, _CURRENCY_TOLERANCE):
                raise ValueError("nav_inr does not equal invested_inr + cash_inr")
            if nav <= 0:
                raise ValueError("non-positive NAV in canonical series")
            expected_exposure = 100.0 * inv / nav
            if not _close(exposure, expected_exposure, _PCT_TOLERANCE):
                raise ValueError("exposure_pct mismatch")
            peak = max(peak, nav)
            expected_drawdown = 100.0 * (nav / peak - 1.0)
            if not _close(drawdown, expected_drawdown, _PCT_TOLERANCE):
                raise ValueError("drawdown_pct mismatch")
            expected_drawdowns.append(expected_drawdown)
            if index == 0 and not nav > 0:
                raise ValueError("invalid first NAV")
        ending = navs[-1]
        for required_metric in (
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
            "top_drawdown_episodes",
        ):
            if metrics.get(required_metric) is None:
                raise ValueError(f"missing complete-series metric {required_metric}")
        _check_optional_metric_close(
            metrics, "ending_capital_inr", ending, _ENDING_TOLERANCE
        )
        if "ending_equity_inr" in raw and not _close(
            float(raw["ending_equity_inr"]), ending, _ENDING_TOLERANCE
        ):
            raise ValueError("ending_equity_inr mismatch")
        expected_return = 100.0 * (ending / starting_series - 1.0)
        expected_profit = ending - starting_series
        _check_optional_metric_close(
            metrics, "total_return_pct", expected_return, _ENDING_TOLERANCE
        )
        _check_optional_metric_close(
            metrics, "net_profit_inr", expected_profit, _CURRENCY_TOLERANCE
        )
        calendar_days = (last_day - first_day).days + 1
        if int(metrics["calendar_days_inclusive"]) != calendar_days:
            raise ValueError("calendar_days_inclusive mismatch")
        if int(metrics["evaluation_sessions"]) != len(dates):
            raise ValueError("evaluation_sessions mismatch")
        expected_partial = bool(
            first_day != date(first_day.year, 1, 1)
            or last_day != date(last_day.year, 12, 31)
        )
        if bool(metrics["partial_period"]) != expected_partial:
            raise ValueError("partial_period mismatch")
        expected_cagr = 100.0 * (
            (ending / starting_series) ** (365.25 / calendar_days) - 1.0
        )
        cagr_tolerance = max(_CAGR_TOLERANCE, 1e-8 * abs(expected_cagr))
        if not _close(float(metrics["cagr_pct"]), expected_cagr, cagr_tolerance):
            raise ValueError("cagr_pct mismatch")
        episodes, primary = _compute_drawdown_episodes([starting_series, *navs], dates)
        expected_max_dd = float(primary["depth_pct"]) if primary is not None else 0.0
        max_dd_metric = float(metrics["max_drawdown_pct"])
        if max_dd_metric > 0:
            raise ValueError("max_drawdown_pct must be non-positive")
        if not _close(max_dd_metric, expected_max_dd, _PCT_TOLERANCE):
            raise ValueError("max_drawdown_pct mismatch")
        if not _close(min(drawdowns), expected_max_dd, _PCT_TOLERANCE):
            raise ValueError("drawdown series mismatch")
        expected_max_dd_inr = (
            float(primary["_trough_value"]) - float(primary["_peak_value"])
            if primary is not None
            else 0.0
        )
        _check_optional_metric_close(
            metrics,
            "max_drawdown_inr",
            expected_max_dd_inr,
            _CURRENCY_TOLERANCE,
        )
        expected_primary_fields: dict[str, Any] = {
            "drawdown_peak_date": primary["peak_date"] if primary else None,
            "drawdown_trough_date": primary["trough_date"] if primary else None,
            "drawdown_peak_is_initial_capital": (
                bool(primary["peak_is_initial_capital"]) if primary else None
            ),
            "drawdown_recovered": bool(primary["recovered"]) if primary else None,
            "drawdown_recovery_date": (
                primary["recovery_date"] if primary is not None else None
            ),
            "drawdown_peak_to_trough_sessions": (
                int(primary["peak_to_trough_sessions"]) if primary else None
            ),
            "drawdown_trough_to_recovery_sessions": (
                primary["trough_to_recovery_sessions"] if primary else None
            ),
            "drawdown_peak_to_recovery_sessions": (
                primary["peak_to_recovery_sessions"] if primary else None
            ),
        }
        for key, expected_value in expected_primary_fields.items():
            actual_value = metrics.get(key)
            if expected_value is None:
                if actual_value is not None:
                    raise ValueError(f"metric mismatch for {key}")
            elif actual_value is None or actual_value != expected_value:
                raise ValueError(f"metric mismatch for {key}")
        actual_episodes = metrics.get("top_drawdown_episodes")
        if actual_episodes is None or len(actual_episodes) != len(episodes):
            raise ValueError("top_drawdown_episodes mismatch")
        for actual, expected in zip(actual_episodes, episodes, strict=True):
            if (
                actual["peak_date"] != expected["peak_date"]
                or actual["trough_date"] != expected["trough_date"]
                or actual["recovery_date"] != expected["recovery_date"]
                or actual["peak_is_initial_capital"]
                != expected["peak_is_initial_capital"]
                or actual["recovered"] != expected["recovered"]
                or actual["peak_to_trough_sessions"]
                != expected["peak_to_trough_sessions"]
                or actual["trough_to_recovery_sessions"]
                != expected["trough_to_recovery_sessions"]
                or actual["peak_to_recovery_sessions"]
                != expected["peak_to_recovery_sessions"]
                or not _close(
                    float(actual["depth_pct"]),
                    float(expected["depth_pct"]),
                    _PCT_TOLERANCE,
                )
            ):
                raise ValueError("top_drawdown_episodes mismatch")

        expected_exposures = exposures
        _check_optional_metric_close(
            metrics,
            "mean_exposure_pct",
            statistics.fmean(expected_exposures),
            _PCT_TOLERANCE,
        )
        _check_optional_metric_close(
            metrics,
            "median_exposure_pct",
            statistics.median(expected_exposures),
            _PCT_TOLERANCE,
        )
        _check_optional_metric_close(
            metrics,
            "minimum_exposure_pct",
            min(expected_exposures),
            _PCT_TOLERANCE,
        )
        _check_optional_metric_close(
            metrics,
            "maximum_exposure_pct",
            max(expected_exposures),
            _PCT_TOLERANCE,
        )
        sessions_exposed = sum(1 for value in invested if value > 0)
        if int(metrics["sessions_with_exposure"]) != sessions_exposed:
            raise ValueError("sessions_with_exposure mismatch")
        _check_optional_metric_close(
            metrics,
            "time_in_market_pct",
            100.0 * sessions_exposed / len(dates),
            _PCT_TOLERANCE,
        )
        _check_optional_metric_close(
            metrics,
            "mean_idle_cash_pct",
            statistics.fmean(
                100.0 * row_cash / nav for row_cash, nav in zip(cash, navs, strict=True)
            ),
            _PCT_TOLERANCE,
        )
        for trade_row in trades:
            if trade_row["entry_date"] < dates[0] or trade_row["exit_date"] > dates[-1]:
                raise ValueError("trade dates outside performance series")
        for position_row in open_positions:
            if (
                position_row["entry_date"] < dates[0]
                or position_row["entry_date"] > dates[-1]
            ):
                raise ValueError("open position date outside performance series")

    # Trade / episode consistency.
    stats = _compute_trade_stats(trades)
    expected_trade_total = total_trades if total_trades is not None else len(trades)
    if expected_trade_total < len(trades):
        raise ValueError("total_trades smaller than retained detail rows")
    if total_trades is not None and total_trades > len(trades) and not truncated:
        raise ValueError("unrequested trade detail truncation")
    if (
        metrics.get("fees_inr") is not None
        and float(metrics["fees_inr"]) + 0.02 < stats["fees_inr"]
    ):
        raise ValueError("fees_inr lower than retained trade fees")
    if (
        metrics.get("turnover_inr") is not None
        and float(metrics["turnover_inr"]) + 0.02 < stats["turnover_inr"]
    ):
        raise ValueError("turnover_inr lower than retained trade turnover")
    if not truncated and len(trades) == expected_trade_total:
        _check_optional_metric_close(
            metrics,
            "closed_trades",
            float(stats["closed_trades"]),
            0.0,
        )
        for key in ("winning_trades", "losing_trades", "breakeven_trades"):
            _check_optional_metric_close(metrics, key, float(stats[key]), 0.0)
        _check_optional_metric_close(
            metrics, "win_rate_pct", stats["win_rate_pct"], _PCT_TOLERANCE
        )
        if metrics.get("closed_trades") is None and stats["closed_trades"] > 0:
            raise ValueError("missing closed_trades for non-empty trade ledger")
        for key in (
            "average_winning_trade_inr",
            "average_losing_trade_inr",
            "median_winning_trade_inr",
            "median_losing_trade_inr",
            "payoff_ratio",
            "profit_factor",
            "largest_winning_trade_inr",
            "largest_losing_trade_inr",
            "expectancy_per_trade_inr",
        ):
            _check_optional_metric_close(
                metrics,
                key,
                stats[key],
                _PCT_TOLERANCE if key == "payoff_ratio" else _CURRENCY_TOLERANCE,
            )
        for key in ("longest_winning_streak_trades", "longest_losing_streak_trades"):
            if metrics.get(key) is not None and int(metrics[key]) != int(stats[key]):
                raise ValueError(f"metric mismatch for {key}")
    else:
        if (
            metrics.get("closed_trades") is not None
            and int(metrics["closed_trades"]) != expected_trade_total
        ):
            raise ValueError("closed_trades differs from aggregate total")
        counts = [
            metrics.get("winning_trades"),
            metrics.get("losing_trades"),
            metrics.get("breakeven_trades"),
        ]
        closed_trades = metrics.get("closed_trades")
        if (
            closed_trades is not None
            and all(value is not None for value in counts)
            and sum(int(value) for value in counts if value is not None)
            != int(closed_trades)
        ):
            raise ValueError("trade outcome counts do not sum to closed_trades")

    # Open-position aggregate count.
    expected_open_total = (
        total_open_positions
        if total_open_positions is not None
        else len(open_positions)
    )
    if expected_open_total < len(open_positions):
        raise ValueError("total_open_positions smaller than retained detail rows")
    if (
        total_open_positions is not None
        and total_open_positions > len(open_positions)
        and not truncated
    ):
        raise ValueError("unrequested open-position detail truncation")
    if (
        metrics.get("open_positions") is not None
        and int(metrics["open_positions"]) != expected_open_total
    ):
        raise ValueError("open_positions count mismatch")


def _check_legacy_report_integrity(  # noqa: C901
    raw: dict[str, Any],
    metrics: dict[str, Any],
    equity_curve: list[dict[str, Any]],
    trades: list[dict[str, Any]],
) -> None:
    if not equity_curve:
        raise ValueError("equity curve must not be empty")
    starting = float(raw["starting_cash_inr"])
    peak = starting
    drawdowns: list[float] = []
    for row in equity_curve:
        equity = float(row["equity_inr"])
        if not math.isfinite(equity) or equity < 0:
            raise ValueError("invalid equity curve value")
        peak = max(peak, equity)
        expected_dd = 100.0 * (equity / peak - 1.0)
        if not _close(float(row["drawdown_percent"]), expected_dd, _PCT_TOLERANCE):
            raise ValueError("legacy equity curve drawdown mismatch")
        drawdowns.append(expected_dd)
    ending = float(equity_curve[-1]["equity_inr"])
    if metrics.get("net_return_percent") is not None:
        expected = 100.0 * (ending / starting - 1.0)
        if not _close(float(metrics["net_return_percent"]), expected, _PCT_TOLERANCE):
            raise ValueError("legacy net_return_percent mismatch")
    first_day = date.fromisoformat(equity_curve[0]["date"])
    last_day = date.fromisoformat(equity_curve[-1]["date"])
    calendar_days = (last_day - first_day).days + 1
    expected_cagr = 100.0 * ((ending / starting) ** (365.25 / calendar_days) - 1.0)
    if metrics.get("cagr_percent") is not None:
        tolerance = max(_CAGR_TOLERANCE, 1e-8 * abs(expected_cagr))
        if not _close(float(metrics["cagr_percent"]), expected_cagr, tolerance):
            raise ValueError("legacy cagr_percent mismatch")
    expected_max_dd = min(drawdowns)
    if metrics.get("max_drawdown_percent") is not None:
        if float(metrics["max_drawdown_percent"]) > 0:
            raise ValueError("legacy max_drawdown_percent must be non-positive")
        if not _close(
            float(metrics["max_drawdown_percent"]), expected_max_dd, _PCT_TOLERANCE
        ):
            raise ValueError("legacy max_drawdown_percent mismatch")
    stats = _compute_trade_stats(trades)
    if (
        metrics.get("trade_count") is not None
        and int(metrics["trade_count"]) != stats["closed_trades"]
    ):
        raise ValueError("legacy trade_count mismatch")
    if (
        metrics.get("winning_trades") is not None
        and int(metrics["winning_trades"]) != stats["winning_trades"]
    ):
        raise ValueError("legacy winning_trades mismatch")
    if (
        metrics.get("losing_trades") is not None
        and int(metrics["losing_trades"]) != stats["losing_trades"]
    ):
        raise ValueError("legacy losing_trades mismatch")
    if metrics.get("win_rate_percent") is not None:
        actual = metrics["win_rate_percent"]
        if stats["win_rate_pct"] is None:
            raise ValueError("legacy win_rate_percent without trades")
        if not _close(float(actual), stats["win_rate_pct"], _PCT_TOLERANCE):
            raise ValueError("legacy win_rate_percent mismatch")
    if metrics.get("profit_factor") is not None and (
        stats["profit_factor"] is None
        or not _close(
            float(metrics["profit_factor"]), stats["profit_factor"], _CURRENCY_TOLERANCE
        )
    ):
        raise ValueError("legacy profit_factor mismatch")
    for key in ("max_winning_streak", "max_losing_streak"):
        if metrics.get(key) is not None:
            expected_key = (
                "longest_winning_streak_trades"
                if key == "max_winning_streak"
                else "longest_losing_streak_trades"
            )
            if int(metrics[key]) != int(stats[expected_key]):
                raise ValueError(f"legacy {key} mismatch")
    if (
        metrics.get("fees_inr") is not None
        and float(metrics["fees_inr"]) + 0.02 < stats["fees_inr"]
    ):
        raise ValueError("legacy fees_inr lower than trade fees")
    if (
        metrics.get("turnover_inr") is not None
        and float(metrics["turnover_inr"]) + 0.02 < stats["turnover_inr"]
    ):
        raise ValueError("legacy turnover_inr lower than trade turnover")


def _validate_performance_report(  # noqa: C901
    value: object,
    *,
    engine_report: bool = False,
    truncated: bool = False,
    total_trades: int | None = None,
    total_open_positions: int | None = None,
    total_unfilled_signals: int | None = None,
    start_bound: str | None = None,
    end_bound: str | None = None,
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
    if type(classification) is not str:
        raise ValueError("invalid report classification")
    synthetic = require_bool(raw["synthetic"])
    if engine_report:
        if classification != "RETAINED_ENGINE_REPORT":
            raise ValueError(
                "engine report cannot carry synthetic fixture classification"
            )
        if synthetic is not False:
            raise ValueError("engine report cannot be synthetic")
    else:
        if classification != "SANITIZED_SYNTHETIC_FIXTURE":
            raise ValueError("fixture report must be a synthetic fixture")
        if synthetic is not True:
            raise ValueError("synthetic fixture must be marked synthetic")
    profile = raw["profile"]
    if type(profile) is not str or profile not in BACKTEST_PROFILES:
        raise ValueError("unsupported backtest profile")
    provenance = _validate_provenance(raw["provenance"])
    if not engine_report:
        if (
            provenance.get("execution_mode") == BACKTEST_ENGINE_EXECUTION_MODE
            or provenance.get("provenance") == BACKTEST_ENGINE_PROVENANCE
        ):
            raise ValueError("engine provenance inside fixture report")
    else:
        if provenance.get("synthetic") is True or provenance.get("fixture") is True:
            raise ValueError("fixture provenance inside engine report")
        configuration = provenance.get("configuration")
        if isinstance(configuration, dict) and (
            configuration.get("mode") == "synthetic_fixture"
            or configuration.get("synthetic") is True
        ):
            raise ValueError("fixture configuration inside engine report")
        for field in (
            "engine_revision",
            "research_label",
            "supported_history",
            "calendar",
            "accounting_policy",
        ):
            text = str(raw[field]).lower()
            if any(marker in text for marker in _ENGINE_PROFILE_FIXTURE_MARKERS):
                raise ValueError("fixture marker inside engine report")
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
        _validate_trade(item)
        for item in require_list(raw["trades"], maximum=BACKTEST_ENGINE_MAX_TRADES)
    ]
    if len({row["trade_id"] for row in trades}) != len(trades):
        raise ValueError("duplicate trade id")
    open_positions = [
        _validate_open_position(item)
        for item in require_list(
            raw["open_positions"], maximum=BACKTEST_ENGINE_MAX_OPEN_POSITIONS
        )
    ]
    if len({row["symbol"] for row in open_positions}) != len(open_positions):
        raise ValueError("duplicate open position")
    unfilled = [
        _validate_unfilled_signal(item)
        for item in require_list(
            raw["unfilled_signals"], maximum=BACKTEST_ENGINE_MAX_UNFILLED_SIGNALS
        )
    ]
    if len({row["signal_id"] for row in unfilled}) != len(unfilled):
        raise ValueError("duplicate signal id")
    if total_unfilled_signals is not None:
        if total_unfilled_signals < len(unfilled):
            raise ValueError("total_unfilled_signals smaller than retained detail rows")
        if total_unfilled_signals > len(unfilled) and not truncated:
            raise ValueError("unrequested unfilled-signal detail truncation")
    _check_performance_integrity(
        raw,
        metrics,
        series,
        trades,
        open_positions,
        truncated=truncated,
        total_trades=total_trades,
        total_open_positions=total_open_positions,
        start_bound=start_bound,
        end_bound=end_bound,
    )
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
        "provenance": provenance,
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


def validate_backtest_performance_report(value: object) -> dict[str, Any]:
    return _validate_performance_report(value)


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
    if raw["classification"] != "SANITIZED_SYNTHETIC_FIXTURE":
        raise ValueError("legacy report must be a synthetic fixture")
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
    metrics = _validate_metrics(raw["metrics"])
    equity_curve = _validate_equity_curve(raw["equity_curve"])
    starting_cash = require_int(
        raw["starting_cash_inr"], minimum=1, maximum=1_000_000_000_000
    )
    _check_legacy_report_integrity(
        {**raw, "starting_cash_inr": starting_cash},
        metrics,
        equity_curve,
        trades,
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
        "starting_cash_inr": starting_cash,
        "cost_bps": require_int(raw["cost_bps"], minimum=0, maximum=500),
        "accounting_policy": require_string(raw["accounting_policy"], maximum=300),
        "input_fingerprints": _validate_fingerprints(raw["input_fingerprints"]),
        "metrics": metrics,
        "equity_curve": equity_curve,
        "monthly_returns": monthly,
        "annual_returns": annual,
        "regime_breakdown": _validate_regime_breakdown(raw["regime_breakdown"]),
        "trades": trades,
        "open_positions": open_positions,
        "unfilled_signals": unfilled,
        "disclosure": require_string(raw["disclosure"], maximum=1000),
    }


def _validate_engine_input_digests(value: object) -> dict[str, str]:
    if not isinstance(value, dict) or len(value) > 12:
        raise ValueError("invalid input_digests")
    allowed = {
        "panel",
        "data",
        "context",
        "panel_sha256",
        "data_sha256",
        "context_sha256",
    }
    if set(value) - allowed:
        raise ValueError("unexpected input_digests key")
    cleaned: dict[str, str] = {}
    for key, raw in value.items():
        digest = optional_digest(raw)
        if digest is None:
            raise ValueError("input digest required")
        cleaned[str(key)] = digest
    for stem in ("panel", "data", "context"):
        has_stem = any(key in cleaned for key in (stem, f"{stem}_sha256"))
        if not has_stem:
            raise ValueError(f"missing {stem} input digest")
    return cleaned


def _validate_engine_cost_model(
    value: object, *, expected_cost_bps: int
) -> dict[str, Any]:
    if not isinstance(value, dict) or set(value) - _COST_MODEL_ALLOWED_KEYS:
        raise ValueError("invalid cost_model")
    if "cost_bps" not in value or "tariff" not in value:
        raise ValueError("cost_model requires cost_bps and tariff")
    cost_bps = require_int(value["cost_bps"], minimum=0, maximum=500)
    if cost_bps != expected_cost_bps:
        raise ValueError("cost_model cost_bps mismatch")
    tariff = require_string(value["tariff"], minimum=1, maximum=128)
    extra = value.get("extra_round_trip_bps")
    if extra is not None:
        extra = require_int(extra, minimum=0, maximum=500)
    stress = value.get("stress_bps_per_side")
    if stress is not None:
        stress = require_number(stress, minimum=0, maximum=250)
    basis = value.get("basis")
    if basis is not None:
        basis = require_string(basis, minimum=1, maximum=128)
    result: dict[str, Any] = {"cost_bps": cost_bps, "tariff": tariff}
    if "extra_round_trip_bps" in value:
        result["extra_round_trip_bps"] = extra
    if "stress_bps_per_side" in value:
        result["stress_bps_per_side"] = stress
    if "basis" in value:
        result["basis"] = basis
    return result


def _validate_engine_job_parameters(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("invalid engine job_parameters")
    allowed = {
        "profiles",
        "from_date",
        "to_date",
        "starting_cash_inr",
        "cost_bps",
    }
    if set(value) != allowed:
        raise ValueError("invalid engine job_parameters shape")
    raw_profiles = value["profiles"]
    if (
        not isinstance(raw_profiles, list)
        or not 1 <= len(raw_profiles) <= BACKTEST_MAX_PROFILES
    ):
        raise ValueError("invalid engine job profiles")
    profiles: list[str] = []
    seen_raw: set[str] = set()
    seen_canonical: set[str] = set()
    for raw_profile in raw_profiles:
        if type(raw_profile) is not str or raw_profile in seen_raw:
            raise ValueError("invalid engine job profiles")
        seen_raw.add(raw_profile)
        entry = resolve_backtest_profile(raw_profile)
        canonical = entry["canonical_profile"]
        if canonical is None or not entry["local_engine_supported"]:
            raise ValueError("unsupported local engine profile")
        if canonical in seen_canonical:
            raise ValueError("duplicate canonical profile alias in job_parameters")
        seen_canonical.add(canonical)
        profiles.append(raw_profile)
    from_date = require_iso_date(value["from_date"])
    to_date = require_iso_date(value["to_date"])
    from_dt = date.fromisoformat(from_date)
    to_dt = date.fromisoformat(to_date)
    if (
        from_dt < BACKTEST_MIN_DATE
        or to_dt > BACKTEST_MAX_DATE
        or from_dt >= to_dt
        or (to_dt - from_dt).days > BACKTEST_MAX_SPAN_DAYS
    ):
        raise ValueError("invalid engine job date bounds")
    starting_cash = require_int(
        value["starting_cash_inr"], minimum=BACKTEST_CASH_MIN, maximum=BACKTEST_CASH_MAX
    )
    cost_bps = require_int(
        value["cost_bps"],
        minimum=BACKTEST_COST_BPS_MIN,
        maximum=BACKTEST_COST_BPS_MAX,
    )
    return {
        "profiles": profiles,
        "from_date": from_date,
        "to_date": to_date,
        "starting_cash_inr": starting_cash,
        "cost_bps": cost_bps,
    }


def truncate_engine_report_details(
    report: object,
    *,
    max_trades: int = BACKTEST_ENGINE_MAX_TRADES,
    max_open_positions: int = BACKTEST_ENGINE_MAX_OPEN_POSITIONS,
    max_unfilled_signals: int = BACKTEST_ENGINE_MAX_UNFILLED_SIGNALS,
) -> dict[str, Any]:
    """Return a bounded copy of detail arrays plus exact aggregate counts."""
    if not isinstance(report, dict):
        raise ValueError("invalid report")
    copy_report = copy.deepcopy(report)
    totals = {
        "total_trades": len(copy_report.get("trades", []))
        if isinstance(copy_report.get("trades"), list)
        else 0,
        "total_open_positions": len(copy_report.get("open_positions", []))
        if isinstance(copy_report.get("open_positions"), list)
        else 0,
        "total_unfilled_signals": len(copy_report.get("unfilled_signals", []))
        if isinstance(copy_report.get("unfilled_signals"), list)
        else 0,
    }
    truncated = False
    for field, limit in (
        ("trades", max_trades),
        ("open_positions", max_open_positions),
        ("unfilled_signals", max_unfilled_signals),
    ):
        rows = copy_report.get(field)
        if isinstance(rows, list) and len(rows) > limit:
            copy_report[field] = rows[:limit]
            truncated = True
    return {
        "report": copy_report,
        "totals": totals,
        "is_truncated": truncated,
    }


def _require_engine_capital(value: object) -> int:
    numeric = float(require_number(value, minimum=1, maximum=1_000_000_000_000))
    if not numeric.is_integer():
        raise ValueError("engine starting capital must be a whole rupee integer")
    return int(numeric)


def _default_cost_model(cost_bps: int) -> dict[str, Any]:
    if cost_bps == 25:
        return {
            "cost_bps": 25,
            "tariff": "angel-one-nse-delivery-2026-12-17",
            "extra_round_trip_bps": 0,
            "stress_bps_per_side": 0.0,
            "basis": "standard_modeled_delivery_tariff",
        }
    if cost_bps == 50:
        return {
            "cost_bps": 50,
            "tariff": "angel-one-nse-delivery-2026-12-17",
            "extra_round_trip_bps": 25,
            "stress_bps_per_side": 12.5,
            "basis": "standard_modeled_delivery_tariff_plus_25bps_round_trip_stress",
        }
    return {
        "cost_bps": int(cost_bps),
        "tariff": "configured_cost_model",
        "basis": "configured_cost_model",
    }


def build_backtest_engine_envelope(  # noqa: C901
    report: Mapping[str, Any] | object,
    *,
    requested_profile: str,
    start_date: str,
    end_date: str,
    starting_capital_inr: int | float,
    cost_bps: int,
    universe: str = "NIFTY_500",
    input_digests: Mapping[str, Any],
    run_revision: str,
    engine_version: str,
    kernel_version: str,
    job_id: str,
    job_parameters: Mapping[str, Any],
    is_truncated: bool | None = None,
    total_trades: int | None = None,
    total_open_positions: int | None = None,
    total_unfilled_signals: int | None = None,
    benchmark: Mapping[str, Any] | None = None,
    cost_model: Mapping[str, Any] | None = None,
    report_id: str | None = None,
    generated_at: str | None = None,
    disclosure: str | None = None,
) -> dict[str, Any]:
    """Build and strictly validate a separate LOCAL_ENGINE report envelope."""
    entry = resolve_backtest_profile(requested_profile)
    canonical = entry["canonical_profile"]
    if canonical is None or not entry["local_engine_supported"]:
        raise ValueError("UNSUPPORTED_PROFILE")
    if not isinstance(report, Mapping):
        raise ValueError("invalid engine report payload")
    clean_start = require_iso_date(start_date)
    clean_end = require_iso_date(end_date)
    if clean_start >= clean_end:
        raise ValueError("invalid engine date bounds")
    clean_capital = _require_engine_capital(starting_capital_inr)
    clean_cost_bps = require_int(
        cost_bps, minimum=BACKTEST_COST_BPS_MIN, maximum=BACKTEST_COST_BPS_MAX
    )
    if not isinstance(input_digests, Mapping):
        raise ValueError("invalid input_digests")
    if not isinstance(job_parameters, Mapping):
        raise ValueError("invalid job_parameters")
    clean_job_parameters = _validate_engine_job_parameters(dict(job_parameters))
    if requested_profile not in clean_job_parameters["profiles"]:
        raise ValueError("job_parameters do not include requested_profile")
    if (
        clean_job_parameters["from_date"] != clean_start
        or clean_job_parameters["to_date"] != clean_end
        or clean_job_parameters["starting_cash_inr"] != clean_capital
        or clean_job_parameters["cost_bps"] != clean_cost_bps
    ):
        raise ValueError("engine envelope arguments differ from job_parameters")
    raw_report = copy.deepcopy(dict(report))
    truncated_info = truncate_engine_report_details(raw_report)
    totals = truncated_info["totals"]
    computed_truncated = bool(truncated_info["is_truncated"])

    def _explicit_total(name: str, value: int | None) -> int:
        if value is None:
            return int(totals[name])
        return require_int(value, minimum=0, maximum=1_000_000)

    final_totals = {
        "total_trades": _explicit_total("total_trades", total_trades),
        "total_open_positions": _explicit_total(
            "total_open_positions", total_open_positions
        ),
        "total_unfilled_signals": _explicit_total(
            "total_unfilled_signals", total_unfilled_signals
        ),
    }
    any_missing_details = any(
        final_totals[key] > len(truncated_info["report"][field])
        for key, field in (
            ("total_trades", "trades"),
            ("total_open_positions", "open_positions"),
            ("total_unfilled_signals", "unfilled_signals"),
        )
    )
    if is_truncated is None:
        final_truncated = computed_truncated or any_missing_details
    else:
        final_truncated = require_bool(is_truncated)
        if final_truncated != (computed_truncated or any_missing_details):
            raise ValueError("is_truncated disagrees with bounded details")
    if cost_model is None:
        final_cost_model = _default_cost_model(clean_cost_bps)
    else:
        if not isinstance(cost_model, Mapping):
            raise ValueError("invalid cost_model")
        final_cost_model = dict(cost_model)
    if benchmark is None:
        final_benchmark = make_benchmark_telemetry(cold=None, warm=None)
    else:
        if not isinstance(benchmark, Mapping):
            raise ValueError("invalid benchmark")
        final_benchmark = dict(benchmark)
    envelope = {
        "schema": BACKTEST_ENGINE_SCHEMA,
        "classification": BACKTEST_ENGINE_CLASSIFICATION,
        "synthetic": False,
        "report_id": report_id or raw_report.get("report_id") or "ENG-REPORT",
        "generated_at": generated_at
        or raw_report.get("generated_at")
        or "1970-01-01T00:00:00.000000Z",
        "status": raw_report.get("status"),
        "execution_mode": BACKTEST_ENGINE_EXECUTION_MODE,
        "provenance": BACKTEST_ENGINE_PROVENANCE,
        "profile": canonical,
        "requested_profile": requested_profile,
        "profile_aliases_resolved": list(entry["profile_aliases_resolved"]),
        "start_date": clean_start,
        "end_date": clean_end,
        "starting_capital_inr": clean_capital,
        "cost_model": final_cost_model,
        "cost_bps": clean_cost_bps,
        "universe": universe,
        "input_digests": dict(input_digests),
        "run_revision": run_revision,
        "engine_version": engine_version,
        "kernel_version": kernel_version,
        "job_id": job_id,
        "job_parameters": clean_job_parameters,
        "is_truncated": final_truncated,
        "total_trades": final_totals["total_trades"],
        "total_open_positions": final_totals["total_open_positions"],
        "total_unfilled_signals": final_totals["total_unfilled_signals"],
        "report": truncated_info["report"],
        "benchmark": final_benchmark,
        "disclosure": disclosure
        or (
            "Validated LOCAL_ENGINE historical replay envelope; research only, "
            "not investment advice and not a sandboxed synthetic fixture."
        ),
    }
    return validate_backtest_engine_report(envelope)


def validate_backtest_engine_report(  # noqa: C901
    value: object,
    *,
    expected_job_id: str | None = None,
    expected_job_parameters: Mapping[str, Any] | None = None,
    expected_run_revision: str | None = None,
    expected_profile: str | None = None,
    expected_canonical_profile: str | None = None,
    expected_start_date: str | None = None,
    expected_end_date: str | None = None,
    expected_starting_capital_inr: int | float | None = None,
    expected_cost_bps: int | None = None,
    expected_universe: str | None = None,
) -> dict[str, Any]:
    raw = require_mapping(value, _ENGINE_KEYS)
    schema = raw["schema"]
    if type(schema) is not str or schema not in BACKTEST_ENGINE_SCHEMA_ALIASES:
        raise ValueError("unsupported engine report schema")
    if raw["classification"] != BACKTEST_ENGINE_CLASSIFICATION:
        raise ValueError("invalid engine report classification")
    if require_bool(raw["synthetic"]) is not False:
        raise ValueError("engine report cannot be synthetic")
    if raw["execution_mode"] != BACKTEST_ENGINE_EXECUTION_MODE:
        raise ValueError("invalid engine execution_mode")
    if raw["provenance"] != BACKTEST_ENGINE_PROVENANCE:
        raise ValueError("invalid engine provenance")
    if type(raw["status"]) is not str or raw["status"] not in {"COMPLETE", "PARTIAL"}:
        raise ValueError("invalid engine report status")
    report_id = _require_id(raw["report_id"])
    generated_at = require_iso_instant(raw["generated_at"])

    profile_entry = resolve_backtest_profile(raw["requested_profile"])
    requested_profile = raw["requested_profile"]
    canonical = profile_entry["canonical_profile"]
    if canonical is None or not profile_entry["local_engine_supported"]:
        raise ValueError("UNSUPPORTED_PROFILE")
    if raw["profile"] != canonical:
        raise ValueError("engine profile is not canonical")
    aliases_raw = require_list(raw["profile_aliases_resolved"], maximum=32)
    aliases: list[str] = []
    for item in aliases_raw:
        if type(item) is not str or item in aliases:
            raise ValueError("invalid profile_aliases_resolved")
        resolved_alias = resolve_backtest_profile(item)
        if resolved_alias["canonical_profile"] != canonical:
            raise ValueError("profile_aliases_resolved mismatch")
        aliases.append(item)
    if set(aliases) != set(profile_entry["profile_aliases_resolved"]):
        raise ValueError("profile_aliases_resolved incomplete")
    if requested_profile not in aliases:
        raise ValueError("requested_profile missing from aliases")

    start_date = require_iso_date(raw["start_date"])
    end_date = require_iso_date(raw["end_date"])
    if start_date >= end_date:
        raise ValueError("invalid engine date bounds")
    starting_capital = _require_engine_capital(raw["starting_capital_inr"])
    cost_bps = require_int(
        raw["cost_bps"], minimum=BACKTEST_COST_BPS_MIN, maximum=BACKTEST_COST_BPS_MAX
    )
    cost_model = _validate_engine_cost_model(
        raw["cost_model"], expected_cost_bps=cost_bps
    )
    universe = require_string(raw["universe"], minimum=1, maximum=64)
    expected_engine_universe = profile_entry["universe"] or "NIFTY_500"
    if universe != expected_engine_universe:
        raise ValueError("engine universe mismatch")
    input_digests = _validate_engine_input_digests(raw["input_digests"])
    run_revision = require_string(raw["run_revision"], minimum=1, maximum=128)
    engine_version = require_string(raw["engine_version"], minimum=1, maximum=128)
    kernel_version = require_string(raw["kernel_version"], minimum=1, maximum=128)
    job_id = raw["job_id"]
    if type(job_id) is not str or _JOB_ID_RE.fullmatch(job_id) is None:
        raise ValueError("invalid engine job_id")
    job_parameters = _validate_engine_job_parameters(raw["job_parameters"])
    if requested_profile not in job_parameters["profiles"]:
        raise ValueError("job_parameters do not include requested_profile")
    if (
        job_parameters["from_date"] != start_date
        or job_parameters["to_date"] != end_date
    ):
        raise ValueError("engine dates differ from job_parameters")
    if job_parameters["starting_cash_inr"] != starting_capital:
        raise ValueError("engine starting capital differs from job_parameters")
    if job_parameters["cost_bps"] != cost_bps:
        raise ValueError("engine cost_bps differs from job_parameters")

    is_truncated = require_bool(raw["is_truncated"])
    total_trades = require_int(raw["total_trades"], minimum=0, maximum=1_000_000)
    total_open_positions = require_int(
        raw["total_open_positions"], minimum=0, maximum=1_000_000
    )
    total_unfilled_signals = require_int(
        raw["total_unfilled_signals"], minimum=0, maximum=1_000_000
    )
    raw_report = raw["report"]
    if not isinstance(raw_report, dict):
        raise ValueError("invalid engine embedded report")
    report = _validate_performance_report(
        raw_report,
        engine_report=True,
        truncated=is_truncated,
        total_trades=total_trades,
        total_open_positions=total_open_positions,
        total_unfilled_signals=total_unfilled_signals,
        start_bound=start_date,
        end_bound=end_date,
    )
    if report["status"] != "COMPLETE" or report["series"] is None:
        raise ValueError("engine report requires complete daily series")
    if raw["status"] != report["status"]:
        raise ValueError("engine status differs from embedded report")
    if report["report_id"] != report_id:
        raise ValueError("engine top-level report_id differs from embedded report")
    if report["generated_at"] != generated_at:
        raise ValueError("engine top-level generated_at differs from embedded report")
    report_profile = resolve_backtest_profile(report["profile"])
    if report_profile["canonical_profile"] != canonical:
        raise ValueError("embedded report profile mismatch")
    if report["starting_cash_inr"] != starting_capital:
        raise ValueError("embedded report starting_cash_inr mismatch")
    if report["cost_bps"] != cost_bps:
        raise ValueError("embedded report cost_bps mismatch")
    # Explicit unrequested-truncation guards across all bounded detail arrays.
    details_truncated = False
    for total, rows, label in (
        (total_trades, report["trades"], "trades"),
        (total_open_positions, report["open_positions"], "open_positions"),
        (total_unfilled_signals, report["unfilled_signals"], "unfilled_signals"),
    ):
        if total < len(rows):
            raise ValueError(f"{label} detail exceeds aggregate count")
        if total > len(rows):
            if not is_truncated:
                raise ValueError(f"unrequested {label} truncation")
            details_truncated = True
    if is_truncated != details_truncated:
        raise ValueError("is_truncated disagrees with bounded details")
    benchmark = validate_benchmark_telemetry(raw["benchmark"])
    disclosure = require_string(raw["disclosure"], maximum=1000)

    # Explicit expected job-parameter binding checks (report substitution).
    if expected_job_id is not None and str(job_id) != str(expected_job_id):
        raise ValueError("engine job_id mismatch")
    if expected_run_revision is not None and run_revision != str(expected_run_revision):
        raise ValueError("engine run_revision mismatch")
    if expected_profile is not None:
        expected_entry = resolve_backtest_profile(expected_profile)
        if (
            requested_profile != expected_profile
            and expected_entry["canonical_profile"] != raw["profile"]
        ):
            raise ValueError("engine requested_profile mismatch")
        if (
            requested_profile != expected_profile
            and expected_entry["canonical_profile"] != canonical
        ):
            raise ValueError("engine profile substitution")
    if expected_canonical_profile is not None:
        expected_canonical_entry = resolve_backtest_profile(expected_canonical_profile)
        if expected_canonical_entry["canonical_profile"] != canonical:
            raise ValueError("engine canonical profile mismatch")
    if expected_start_date is not None and start_date != expected_start_date:
        raise ValueError("engine start_date mismatch")
    if expected_end_date is not None and end_date != expected_end_date:
        raise ValueError("engine end_date mismatch")
    if expected_starting_capital_inr is not None:
        expected_capital = require_number(expected_starting_capital_inr, minimum=1)
        if float(expected_capital) != float(starting_capital):
            raise ValueError("engine starting capital mismatch")
    if (
        expected_cost_bps is not None
        and require_int(expected_cost_bps, minimum=0, maximum=500) != cost_bps
    ):
        raise ValueError("engine cost_bps mismatch")
    if expected_universe is not None and universe != expected_universe:
        raise ValueError("engine universe mismatch")
    if expected_job_parameters is not None:
        if not isinstance(expected_job_parameters, Mapping):
            raise ValueError("invalid expected job parameters")
        expected_job = _validate_engine_job_parameters(dict(expected_job_parameters))
        if expected_job != job_parameters:
            raise ValueError("engine job parameter mismatch")
        if requested_profile not in expected_job["profiles"]:
            raise ValueError("engine profile not requested by job")

    return {
        "schema": schema,
        "classification": BACKTEST_ENGINE_CLASSIFICATION,
        "synthetic": False,
        "report_id": report_id,
        "generated_at": generated_at,
        "status": raw["status"],
        "execution_mode": BACKTEST_ENGINE_EXECUTION_MODE,
        "provenance": BACKTEST_ENGINE_PROVENANCE,
        "profile": canonical,
        "requested_profile": requested_profile,
        "profile_aliases_resolved": aliases,
        "start_date": start_date,
        "end_date": end_date,
        "starting_capital_inr": starting_capital,
        "cost_model": cost_model,
        "cost_bps": cost_bps,
        "universe": universe,
        "input_digests": input_digests,
        "run_revision": run_revision,
        "engine_version": engine_version,
        "kernel_version": kernel_version,
        "job_id": job_id,
        "job_parameters": job_parameters,
        "is_truncated": is_truncated,
        "total_trades": total_trades,
        "total_open_positions": total_open_positions,
        "total_unfilled_signals": total_unfilled_signals,
        "report": report,
        "benchmark": benchmark,
        "disclosure": disclosure,
    }


validate_local_engine_report = validate_backtest_engine_report
validate_backtest_engine_envelope = validate_backtest_engine_report


def validate_stored_backtest_report(  # noqa: C901
    value: object,
    *,
    job: Any | None = None,
    expected_job_id: str | None = None,
    expected_job_parameters: Mapping[str, Any] | None = None,
    expected_run_revision: str | None = None,
) -> dict[str, Any]:
    """Dispatch fixture/legacy/LOCAL_ENGINE validation with job binding."""
    if not isinstance(value, dict):
        raise ValueError("invalid stored report")
    schema = value.get("schema")
    job_mode = getattr(job, "execution_mode", None) if job is not None else None
    if schema in BACKTEST_ENGINE_SCHEMA_ALIASES:
        if job_mode is not None and job_mode != BACKTEST_ENGINE_EXECUTION_MODE:
            raise ValueError("engine report stored on non-local job")
        job_id = expected_job_id
        job_parameters = expected_job_parameters
        run_revision = expected_run_revision
        if job is not None:
            job_id = str(getattr(job, "id", ""))
            raw_parameters = getattr(job, "parameters", None)
            if isinstance(raw_parameters, dict):
                job_parameters = raw_parameters
            summary = getattr(job, "result_summary", None)
            if isinstance(summary, dict) and summary.get("run_revision") is not None:
                run_revision = str(summary.get("run_revision"))
        return validate_backtest_engine_report(
            value,
            expected_job_id=job_id,
            expected_job_parameters=job_parameters,
            expected_run_revision=run_revision,
        )
    if schema == BACKTEST_PERFORMANCE_SCHEMA:
        if job_mode == BACKTEST_ENGINE_EXECUTION_MODE:
            raise ValueError("fixture report stored on local engine job")
        return validate_backtest_performance_report(value)
    if schema == BACKTEST_SCHEMA:
        if job_mode == BACKTEST_ENGINE_EXECUTION_MODE:
            raise ValueError("legacy fixture report stored on local engine job")
        return validate_backtest_report(value)
    raise ValueError("unsupported backtest report schema")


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


validate_backtest_report_envelope = validate_stored_backtest_report


__all__ = [
    "BACKTEST_CANONICAL_PROFILES",
    "BACKTEST_ENGINE_CLASSIFICATION",
    "BACKTEST_ENGINE_ENVELOPE_SCHEMA",
    "LOCAL_ENGINE_JOB_SCHEMA",
    "LOCAL_ENGINE_REQUEST_SCHEMA",
    "BACKTEST_ENGINE_EXECUTION_MODE",
    "BACKTEST_ENGINE_MAX_OPEN_POSITIONS",
    "BACKTEST_ENGINE_MAX_TRADES",
    "BACKTEST_ENGINE_MAX_UNFILLED_SIGNALS",
    "BACKTEST_ENGINE_PROVENANCE",
    "BACKTEST_ENGINE_SCHEMA",
    "BACKTEST_ENGINE_SCHEMA_ALIASES",
    "BACKTEST_PROFILE_REGISTRY",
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
    "BENCHMARK_PERCENTILES",
    "BENCHMARK_TELEMETRY_SCHEMA",
    "BacktestProfileError",
    "backtest_profile_registry",
    "build_backtest_engine_envelope",
    "make_benchmark_telemetry",
    "percentile_ms",
    "resolve_backtest_profile",
    "resolve_backtest_profiles",
    "summarize_stage_samples",
    "truncate_engine_report_details",
    "validate_backtest_engine_envelope",
    "validate_backtest_engine_report",
    "validate_backtest_report_envelope",
    "validate_benchmark_telemetry",
    "validate_local_engine_report",
    "validate_stored_backtest_report",
    "load_backtest_performance_suite",
    "load_backtest_report",
    "load_paper_report",
    "validate_backtest_performance_report",
    "validate_backtest_performance_suite",
    "validate_backtest_report",
    "validate_paper_report",
]
