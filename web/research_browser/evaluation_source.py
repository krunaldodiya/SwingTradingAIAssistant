"""Fail-closed Phase 7E retained evaluation snapshot loaders."""

from __future__ import annotations

import re
from typing import Any

from .snapshot_source import (
    SnapshotLoadError,
    load_fixed_json_snapshot,
    optional_digest,
    optional_number,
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
PAPER_SCHEMA = "paper-report@v1"
BACKTEST_PROFILES = (
    "NIFTY_500",
    "RANK_FIRST_R4",
    "BASELINE_R4",
    "GATE_RANK_NOVOL_PLUS_RETAIN",
    "NOVOL15_CLENOW10_BREADTH42_CAP30",
    "NOVOL15_CL10_WEEKLY3D_B42C30",
)
BACKTEST_CASH_PRESETS = (1_000_000, 2_500_000)
BACKTEST_COST_BPS_MIN = 0
BACKTEST_COST_BPS_MAX = 500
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
    "BACKTEST_CASH_PRESETS",
    "BACKTEST_COST_BPS_MAX",
    "BACKTEST_COST_BPS_MIN",
    "BACKTEST_PROFILES",
    "BACKTEST_SCHEMA",
    "PAPER_PROFILES",
    "PAPER_SCHEMA",
    "load_backtest_report",
    "load_paper_report",
    "validate_backtest_report",
    "validate_paper_report",
]
