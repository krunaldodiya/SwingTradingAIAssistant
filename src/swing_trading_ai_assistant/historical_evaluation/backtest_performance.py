"""Canonical backtest performance metrics contract (`backtest-performance@v1`).

The module is pure, deterministic and standard-library only.  It computes all
metrics from an explicit daily account series and closed-trade ledger; missing
or undefined inputs stay ``null`` with machine-readable reasons.
"""

from __future__ import annotations

import calendar
import hashlib
import json
import math
import statistics
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Final, cast

CONTRACT_VERSION: Final = "backtest-performance@v1"
PERIODS_PER_YEAR: Final = 252
CAGR_DAY_COUNT: Final = 365.25
MIN_REGRESSION_OBS: Final = 30
MIN_CAPTURE_DAYS: Final = 20
MIN_CVAR_OBS: Final = 20
CVAR_TAIL_FRACTION: Final = 0.05
VARIANCE_EPSILON: Final = 1e-12
ALLOWED_RF_BASES: Final = frozenset({"ZERO_RATE", "CONFIGURED_ASSUMPTION"})
ALLOWED_SCOPES: Final = frozenset({"ACCOUNT", "STRATEGY_TRADES_ONLY"})

ACCOUNT_DAILY_KEYS: Final = (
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
)

INR_SIDE_KEYS: Final = (
    "average_winning_trade_inr",
    "average_losing_trade_inr",
    "median_winning_trade_inr",
    "median_losing_trade_inr",
    "payoff_ratio",
    "profit_factor",
    "largest_winning_trade_inr",
    "largest_losing_trade_inr",
    "expectancy_per_trade_inr",
)

R_SIDE_KEYS: Final = (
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
)

TRADE_COUNT_KEYS: Final = (
    "closed_trades",
    "winning_trades",
    "losing_trades",
    "breakeven_trades",
)

TRADE_OTHER_KEYS: Final = (
    "win_rate_pct",
    *INR_SIDE_KEYS,
    *R_SIDE_KEYS,
    "longest_losing_streak_trades",
    "longest_winning_streak_trades",
    "average_holding_sessions",
    "median_holding_sessions",
)

TRADE_KEYS: Final = (*TRADE_COUNT_KEYS, *TRADE_OTHER_KEYS)

INTEGRITY_KEYS: Final = (
    "fees_inr",
    "turnover_inr",
    "open_positions",
    "fills",
)

METRIC_KEYS: Final = (
    *ACCOUNT_DAILY_KEYS,
    *INTEGRITY_KEYS,
    *TRADE_KEYS,
)

BENCHMARK_FIELDS: Final = (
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

RESEARCH_KEYS: Final = ("protocol_family_id", "trials_disclosed", "selection_note")


@dataclass(frozen=True, slots=True)
class _DailyRow:
    day: date
    nav: float
    invested: float
    cash: float


@dataclass(frozen=True, slots=True)
class _TradeRow:
    net_pnl: float | None
    net_r: float | None
    entry: date | None
    exit: date | None
    symbol: str
    trade_id: str
    holding_sessions: float | None


@dataclass(frozen=True, slots=True)
class _AccountSeries:
    dates: list[date]
    navs: list[float]
    returns: list[float]
    mean_exposure_pct: float


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _finite(value: Any, label: str) -> float:
    if not _is_number(value) or not math.isfinite(float(value)):
        raise ValueError(f"non-finite or non-numeric {label}: {value!r}")
    return float(value)


def _canonical_fingerprint_value(value: object) -> object:
    if value is None or isinstance(value, (str, bool)):
        return value
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (int, float)):
        if not math.isfinite(float(value)):
            raise ValueError(f"non-finite fingerprint value: {value!r}")
        return value
    if isinstance(value, Mapping):
        return {
            str(key): _canonical_fingerprint_value(item)
            for key, item in cast("Mapping[object, object]", value).items()
        }
    if isinstance(value, (list, tuple)):
        return [
            _canonical_fingerprint_value(item)
            for item in cast("Sequence[object]", value)
        ]
    return f"<{type(value).__name__}>"


def _canonical_fingerprint_sha256(payload: Mapping[str, object]) -> str:
    canonical = json.dumps(
        _canonical_fingerprint_value(payload),
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _ensure_finite_payload(value: object, path: str) -> None:
    if value is None or isinstance(value, (str, bool)):
        return
    if isinstance(value, (int, float)):
        if not math.isfinite(float(value)):
            raise ValueError(f"non-finite {path}: {value!r}")
        return
    if isinstance(value, Mapping):
        for key, item in cast("Mapping[object, object]", value).items():
            _ensure_finite_payload(item, f"{path}.{key}")
        return
    if isinstance(value, (list, tuple)):
        for index, item in enumerate(cast("Sequence[object]", value)):
            _ensure_finite_payload(item, f"{path}[{index}]")


def _parse_date(value: Any, label: str) -> date:
    if isinstance(value, datetime) or (
        isinstance(value, date) and type(value) is not date
    ):
        raise ValueError(f"invalid {label}: {value!r}")
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError(f"invalid {label}: {value!r}") from exc
    raise ValueError(f"invalid {label}: {value!r}")


def _optional_date(value: Any, label: str) -> date | None:
    if value is None:
        return None
    return _parse_date(value, label)


def _nonneg_int(value: Any, label: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{label} must be a non-negative integer: {value!r}")
    return value


def _optional_nonneg_float(value: Any, label: str) -> float | None:
    if value is None:
        return None
    parsed = _finite(value, label)
    if parsed < 0:
        raise ValueError(f"{label} must be non-negative: {value!r}")
    return parsed


def _sign_paisa(value: float) -> int:
    rounded = Decimal(str(value)).quantize(Decimal("0.01"))
    return (rounded > 0) - (rounded < 0)


def _sign_r(value: float) -> int:
    rounded = Decimal(str(value)).quantize(Decimal("0.0001"))
    return (rounded > 0) - (rounded < 0)


def _add_unavailable(unavailable: dict[str, list[str]], path: str, reason: str) -> None:
    reasons = unavailable.setdefault(path, [])
    if reason not in reasons:
        reasons.append(reason)


def _set_null(
    metrics: dict[str, Any],
    unavailable: dict[str, list[str]],
    path: str,
    reason: str,
) -> None:
    metrics[path] = None
    _add_unavailable(unavailable, path, reason)


def _sample_stdev(values: Sequence[float]) -> float | None:
    if len(values) < 2:
        return None
    mean = statistics.fmean(values)
    return math.sqrt(sum((v - mean) ** 2 for v in values) / (len(values) - 1))


def _longest_sign_streak(signs: Sequence[int], *, positive: bool) -> int:
    best = current = 0
    for sign in signs:
        matches = sign > 0 if positive else sign < 0
        current = current + 1 if matches else 0
        best = max(best, current)
    return best


def _parse_rf(rf_annual_pct: Any, rf_basis: Any) -> tuple[float | None, str | None]:
    if rf_basis is not None and (
        not isinstance(rf_basis, str) or rf_basis not in ALLOWED_RF_BASES
    ):
        raise ValueError(f"unsupported rf_basis: {rf_basis!r}")
    if rf_annual_pct is None:
        return None, None
    value = _finite(rf_annual_pct, "rf_annual_pct")
    if value < -100.0:
        raise ValueError("rf_annual_pct must be >= -100")
    if rf_basis is None:
        if value != 0.0:
            raise ValueError("rf_basis required when rf_annual_pct is nonzero")
        resolved = "ZERO_RATE"
    else:
        if rf_basis == "ZERO_RATE" and value != 0.0:
            raise ValueError("ZERO_RATE basis requires rf_annual_pct=0")
        resolved = rf_basis
    return value, resolved


def _daily_risk_free(rf_annual_pct: float) -> float:
    return (1.0 + rf_annual_pct / 100.0) ** (1.0 / PERIODS_PER_YEAR) - 1.0


def _nonempty_string(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty string")
    return value


def _parse_daily_rows(  # noqa: C901 - explicit row validation
    daily_rows: object, starting_capital_inr: object
) -> tuple[list[_DailyRow], float]:
    if isinstance(daily_rows, (str, bytes)) or not isinstance(daily_rows, Sequence):
        raise ValueError("daily_rows must be a sequence of mappings")
    raw_rows = cast("Sequence[object]", daily_rows)
    if len(raw_rows) == 0:
        raise ValueError("daily_rows must not be empty")
    if starting_capital_inr is None:
        raise ValueError("starting_capital_inr required with daily_rows")
    starting = _finite(starting_capital_inr, "starting_capital_inr")
    rows: list[_DailyRow] = []
    previous: date | None = None
    for idx, raw in enumerate(raw_rows):
        if not isinstance(raw, Mapping):
            raise ValueError(f"invalid daily row {idx}")
        row = cast("Mapping[str, Any]", raw)
        day = _parse_date(row.get("session_date"), "session_date")
        if previous is not None and day <= previous:
            raise ValueError(
                "daily session_dates must be strictly increasing and unique"
            )
        previous = day
        nav = _finite(row.get("nav_inr"), "nav_inr")
        invested = _finite(row.get("invested_inr"), "invested_inr")
        cash = _finite(row.get("cash_inr"), "cash_inr")
        if abs(cash - (nav - invested)) > 0.02:
            raise ValueError("cash_inr must equal nav_inr - invested_inr")
        raw_exposure = row.get("exposure_pct")
        if raw_exposure is not None:
            provided_exposure = _finite(raw_exposure, "exposure_pct")
            if provided_exposure < 0:
                raise ValueError("exposure_pct must be non-negative")
            if nav > 0 and abs(provided_exposure - 100.0 * invested / nav) > 0.02:
                raise ValueError("exposure_pct differs from invested_inr/nav_inr")
        rows.append(_DailyRow(day=day, nav=nav, invested=invested, cash=cash))
    return rows, starting


def _parse_trade_row(scope: str, idx: int, raw: object) -> _TradeRow:
    if not isinstance(raw, Mapping):
        raise ValueError(f"invalid trade row {idx}")
    row = cast("Mapping[str, Any]", raw)
    net_pnl: float | None = None
    if scope == "ACCOUNT":
        if "net_pnl_inr" not in row or row["net_pnl_inr"] is None:
            raise ValueError(f"trade {idx} lacks net_pnl_inr")
        net_pnl = _finite(row["net_pnl_inr"], "net_pnl_inr")
    net_r_raw = row.get("net_r")
    net_r: float | None
    if net_r_raw is None:
        if scope == "STRATEGY_TRADES_ONLY":
            raise ValueError(f"trade {idx} lacks net_r")
        net_r = None
    else:
        net_r = _finite(net_r_raw, "net_r")
    holding: float | None = None
    holding_raw = row.get("holding_sessions")
    if holding_raw is not None:
        holding = _finite(holding_raw, "holding_sessions")
        if holding < 0:
            raise ValueError("holding_sessions must be non-negative")
    symbol_raw = row.get("symbol")
    id_raw = row.get("trade_id")
    return _TradeRow(
        net_pnl=net_pnl,
        net_r=net_r,
        entry=_optional_date(row.get("entry_session"), "entry_session"),
        exit=_optional_date(row.get("exit_session"), "exit_session"),
        symbol="" if symbol_raw is None else str(symbol_raw),
        trade_id="" if id_raw is None else str(id_raw),
        holding_sessions=holding,
    )


def _parse_trades(scope: str, trades: object) -> list[_TradeRow] | None:
    if trades is None:
        return None
    if isinstance(trades, (str, bytes)) or not isinstance(trades, Sequence):
        raise ValueError("trades must be a sequence of mappings")
    raw_rows = cast("Sequence[object]", trades)
    rows = [_parse_trade_row(scope, idx, raw) for idx, raw in enumerate(raw_rows)]
    rows.sort(
        key=lambda t: (
            t.exit is None,
            t.exit or date.min,
            t.entry is None,
            t.entry or date.min,
            t.symbol,
            t.trade_id,
        )
    )
    return rows


def _period_rows(
    rows: Sequence[_DailyRow], *, starting_capital: float, kind: str
) -> list[dict[str, Any]]:
    groups: dict[str, list[int]] = defaultdict(list)
    for idx, row in enumerate(rows):
        key = row.day.strftime("%Y-%m") if kind == "month" else str(row.day.year)
        groups[key].append(idx)
    keys = sorted(groups)
    result: list[dict[str, Any]] = []
    for position, key in enumerate(keys):
        indices = groups[key]
        first_idx, last_idx = indices[0], indices[-1]
        first_day = rows[first_idx].day
        last_day = rows[last_idx].day
        start_nav = starting_capital if first_idx == 0 else rows[first_idx - 1].nav
        end_nav = rows[last_idx].nav
        return_pct = 100.0 * (end_nav / start_nav - 1.0)
        if kind == "month":
            first_partial = first_day.day != 1
            last_dom = calendar.monthrange(last_day.year, last_day.month)[1]
            last_partial = last_day.day != last_dom
        else:
            first_partial = first_day != date(first_day.year, 1, 1)
            last_partial = last_day != date(last_day.year, 12, 31)
        partial = (position == 0 and first_partial) or (
            position == len(keys) - 1 and last_partial
        )
        result.append(
            {
                "period": key,
                "start_date": first_day.isoformat(),
                "end_date": last_day.isoformat(),
                "sessions": len(indices),
                "return_pct": return_pct,
                "partial_period": bool(partial),
            }
        )
    return result


def _drawdown_episodes(
    values: Sequence[float], dates: Sequence[date]
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """Non-overlapping peak-to-recovery episodes over [NAV_0, NAV_1..N]."""
    episodes: list[dict[str, Any]] = []
    peak_idx = 0
    peak_value = values[0]
    in_episode = False
    trough_idx = 0
    trough_value = peak_value

    def date_at(index: int) -> str:
        return dates[index - 1].isoformat()

    def append_episode(recovery_idx: int | None) -> None:
        depth_pct = 100.0 * (trough_value / peak_value - 1.0)
        episodes.append(
            {
                "depth_pct": depth_pct,
                "_peak_index": peak_idx,
                "_trough_index": trough_idx,
                "_peak_value": peak_value,
                "_trough_value": trough_value,
                "peak_date": dates[0].isoformat()
                if peak_idx == 0
                else date_at(peak_idx),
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
        value = values[idx]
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
    primary = (
        min(
            episodes,
            key=lambda e: (e["depth_pct"], e["_peak_index"], e["_trough_index"]),
        )
        if episodes
        else None
    )
    return episodes, primary


def _compute_account_daily_metrics(  # noqa: C901 - explicit daily path contract
    rows: Sequence[_DailyRow],
    starting: float,
    rf_value: float | None,
    metrics: dict[str, Any],
    unavailable: dict[str, list[str]],
) -> _AccountSeries:
    dates = [row.day for row in rows]
    navs = [row.nav for row in rows]
    exposures = [100.0 * row.invested / row.nav for row in rows]
    returns = [navs[0] / starting - 1.0]
    returns.extend(navs[i] / navs[i - 1] - 1.0 for i in range(1, len(navs)))
    first_day, last_day = dates[0], dates[-1]
    elapsed_days = (last_day - first_day).days + 1
    total_return_pct = 100.0 * (navs[-1] / starting - 1.0)
    cagr_pct = 100.0 * ((navs[-1] / starting) ** (CAGR_DAY_COUNT / elapsed_days) - 1.0)
    metrics["starting_capital_inr"] = starting
    metrics["ending_capital_inr"] = navs[-1]
    metrics["net_profit_inr"] = navs[-1] - starting
    metrics["total_return_pct"] = total_return_pct
    metrics["cagr_pct"] = cagr_pct
    metrics["evaluation_sessions"] = len(rows)
    metrics["calendar_days_inclusive"] = elapsed_days
    metrics["partial_period"] = bool(
        first_day != date(first_day.year, 1, 1)
        or last_day != date(last_day.year, 12, 31)
    )
    metrics["worst_day_return_pct"] = 100.0 * min(returns)
    sd = _sample_stdev(returns)
    if sd is None:
        _set_null(
            metrics, unavailable, "annualized_volatility_pct", "INSUFFICIENT_HISTORY"
        )
    else:
        metrics["annualized_volatility_pct"] = 100.0 * math.sqrt(PERIODS_PER_YEAR) * sd
    if len(returns) >= MIN_CVAR_OBS:
        ordered = sorted(returns)
        tail_count = max(1, math.ceil(CVAR_TAIL_FRACTION * len(ordered)))
        metrics["cvar_95_daily_pct"] = 100.0 * statistics.fmean(ordered[:tail_count])
    else:
        _set_null(metrics, unavailable, "cvar_95_daily_pct", "INSUFFICIENT_HISTORY")
    metrics["longest_losing_streak_days"] = _longest_sign_streak(
        [1 if r > 0 else -1 if r < 0 else 0 for r in returns], positive=False
    )
    monthly = _period_rows(rows, starting_capital=starting, kind="month")
    monthly_returns = [float(row["return_pct"]) for row in monthly]
    metrics["worst_month_return_pct"] = min(monthly_returns)
    metrics["longest_losing_streak_months"] = _longest_sign_streak(
        [1 if r > 0 else -1 if r < 0 else 0 for r in monthly_returns],
        positive=False,
    )
    metrics["sessions_with_exposure"] = sum(1 for row in rows if row.invested > 0)
    metrics["time_in_market_pct"] = (
        100.0 * metrics["sessions_with_exposure"] / len(rows)
    )
    metrics["mean_exposure_pct"] = statistics.fmean(exposures)
    metrics["median_exposure_pct"] = statistics.median(exposures)
    metrics["minimum_exposure_pct"] = min(exposures)
    metrics["maximum_exposure_pct"] = max(exposures)
    metrics["mean_idle_cash_pct"] = statistics.fmean(
        100.0 * row.cash / row.nav for row in rows
    )
    values = [starting, *navs]
    dd_pcts: list[float] = []
    peak = starting
    for value in navs:
        peak = max(peak, value)
        dd_pcts.append(100.0 * (value / peak - 1.0))
    metrics["ulcer_index_pct"] = math.sqrt(
        statistics.fmean(value * value for value in dd_pcts)
    )
    episodes, primary = _drawdown_episodes(values, dates)
    if primary is None:
        metrics["max_drawdown_pct"] = 0.0
        metrics["max_drawdown_inr"] = 0.0
        metrics["top_drawdown_episodes"] = []
        for key in (
            "drawdown_peak_date",
            "drawdown_trough_date",
            "drawdown_peak_is_initial_capital",
            "drawdown_recovered",
            "drawdown_recovery_date",
            "drawdown_peak_to_trough_sessions",
            "drawdown_trough_to_recovery_sessions",
            "drawdown_peak_to_recovery_sessions",
            "calmar_ratio",
        ):
            _set_null(metrics, unavailable, key, "NO_DRAWDOWN")
    else:
        metrics["max_drawdown_pct"] = primary["depth_pct"]
        metrics["max_drawdown_inr"] = primary["_trough_value"] - primary["_peak_value"]
        metrics["drawdown_peak_date"] = primary["peak_date"]
        metrics["drawdown_trough_date"] = primary["trough_date"]
        metrics["drawdown_peak_is_initial_capital"] = primary["peak_is_initial_capital"]
        metrics["drawdown_recovered"] = primary["recovered"]
        if primary["recovered"]:
            metrics["drawdown_recovery_date"] = primary["recovery_date"]
            metrics["drawdown_trough_to_recovery_sessions"] = primary[
                "trough_to_recovery_sessions"
            ]
            metrics["drawdown_peak_to_recovery_sessions"] = primary[
                "peak_to_recovery_sessions"
            ]
        else:
            for key in (
                "drawdown_recovery_date",
                "drawdown_trough_to_recovery_sessions",
                "drawdown_peak_to_recovery_sessions",
            ):
                _set_null(metrics, unavailable, key, "DRAWDOWN_UNRECOVERED")
        metrics["drawdown_peak_to_trough_sessions"] = primary["peak_to_trough_sessions"]
        cleaned = [
            {k: v for k, v in episode.items() if not k.startswith("_")}
            for episode in sorted(
                episodes,
                key=lambda e: (
                    e["depth_pct"],
                    e["_peak_index"],
                    e["_trough_index"],
                ),
            )[:3]
        ]
        metrics["top_drawdown_episodes"] = cleaned
        metrics["calmar_ratio"] = cagr_pct / abs(float(primary["depth_pct"]))
    if rf_value is None:
        _set_null(metrics, unavailable, "sharpe_ratio", "RF_UNSPECIFIED")
        _set_null(metrics, unavailable, "sortino_ratio", "RF_UNSPECIFIED")
    elif len(returns) < 2:
        _set_null(metrics, unavailable, "sharpe_ratio", "INSUFFICIENT_HISTORY")
        _set_null(metrics, unavailable, "sortino_ratio", "INSUFFICIENT_HISTORY")
    else:
        rf_daily = _daily_risk_free(rf_value)
        excess = [r - rf_daily for r in returns]
        excess_sd = _sample_stdev(excess)
        if excess_sd is not None and excess_sd > VARIANCE_EPSILON:
            metrics["sharpe_ratio"] = (
                math.sqrt(PERIODS_PER_YEAR) * statistics.fmean(excess) / excess_sd
            )
        else:
            _set_null(metrics, unavailable, "sharpe_ratio", "NO_VARIANCE")
        downside = math.sqrt(statistics.fmean(min(0.0, value) ** 2 for value in excess))
        if downside > VARIANCE_EPSILON:
            metrics["sortino_ratio"] = (
                math.sqrt(PERIODS_PER_YEAR) * statistics.fmean(excess) / downside
            )
        else:
            _set_null(metrics, unavailable, "sortino_ratio", "NO_DOWNSIDE_DEVIATION")
    return _AccountSeries(
        dates=dates,
        navs=navs,
        returns=returns,
        mean_exposure_pct=float(metrics["mean_exposure_pct"]),
    )


def _apply_side_stats(
    unit: str,
    values: Sequence[float],
    signs: Sequence[int],
    metrics: dict[str, Any],
    unavailable: dict[str, list[str]],
) -> None:
    suffix = "inr" if unit == "inr" else "r"
    wins = [value for value, sign in zip(values, signs, strict=True) if sign > 0]
    losses = [value for value, sign in zip(values, signs, strict=True) if sign < 0]
    win_avg = f"average_winning_trade_{suffix}"
    loss_avg = f"average_losing_trade_{suffix}"
    win_med = f"median_winning_trade_{suffix}"
    loss_med = f"median_losing_trade_{suffix}"
    win_max = f"largest_winning_trade_{suffix}"
    loss_min = f"largest_losing_trade_{suffix}"
    payoff_key = "payoff_ratio" if unit == "inr" else "payoff_ratio_r"
    factor_key = "profit_factor" if unit == "inr" else "profit_factor_r"
    if wins:
        metrics[win_avg] = statistics.fmean(wins)
        metrics[win_med] = statistics.median(wins)
        metrics[win_max] = max(wins)
    else:
        _set_null(metrics, unavailable, win_avg, "NO_WINS")
        _set_null(metrics, unavailable, win_med, "NO_WINS")
        _set_null(metrics, unavailable, win_max, "NO_WINS")
    if losses:
        metrics[loss_avg] = statistics.fmean(losses)
        metrics[loss_med] = statistics.median(losses)
        metrics[loss_min] = min(losses)
    else:
        _set_null(metrics, unavailable, loss_avg, "NO_LOSSES")
        _set_null(metrics, unavailable, loss_med, "NO_LOSSES")
        _set_null(metrics, unavailable, loss_min, "NO_LOSSES")
    if wins and losses:
        metrics[payoff_key] = statistics.fmean(wins) / abs(statistics.fmean(losses))
    elif not wins and not losses:
        _set_null(metrics, unavailable, payoff_key, "NO_WINS_OR_LOSSES")
    elif not wins:
        _set_null(metrics, unavailable, payoff_key, "NO_WINS")
    else:
        _set_null(metrics, unavailable, payoff_key, "NO_LOSSES")
    if not wins and not losses:
        _set_null(metrics, unavailable, factor_key, "NO_WINS_OR_LOSSES")
    elif losses and not wins:
        metrics[factor_key] = 0.0
    elif wins and not losses:
        _set_null(metrics, unavailable, factor_key, "NO_LOSSES")
    else:
        metrics[factor_key] = sum(wins) / abs(sum(losses))


def _apply_r_aggregates(
    values: Sequence[float],
    signs: Sequence[int],
    metrics: dict[str, Any],
    unavailable: dict[str, list[str]],
) -> None:
    _apply_side_stats("r", values, signs, metrics, unavailable)
    metrics["expectancy_r"] = statistics.fmean(values)
    total = sum(values)
    metrics["total_net_r"] = total
    equity = 0.0
    peak = 0.0
    max_dd = 0.0
    for value in values:
        equity += value
        peak = max(peak, equity)
        max_dd = max(max_dd, peak - equity)
    metrics["max_drawdown_r"] = -max_dd if max_dd > 0 else 0.0
    if max_dd > 0:
        metrics["net_r_to_max_drawdown_r"] = total / max_dd
    else:
        _set_null(metrics, unavailable, "net_r_to_max_drawdown_r", "NO_DRAWDOWN_R")


def _apply_holding_stats(
    rows: Sequence[_TradeRow],
    metrics: dict[str, Any],
    unavailable: dict[str, list[str]],
) -> None:
    if all(row.holding_sessions is not None for row in rows):
        values = [
            float(row.holding_sessions)
            for row in rows
            if row.holding_sessions is not None
        ]
        metrics["average_holding_sessions"] = statistics.fmean(values)
        metrics["median_holding_sessions"] = statistics.median(values)
    else:
        _set_null(
            metrics, unavailable, "average_holding_sessions", "MISSING_HOLDING_DATES"
        )
        _set_null(
            metrics, unavailable, "median_holding_sessions", "MISSING_HOLDING_DATES"
        )


def _compute_trade_metrics(
    scope: str,
    rows: Sequence[_TradeRow] | None,
    metrics: dict[str, Any],
    unavailable: dict[str, list[str]],
) -> None:
    if rows is None:
        for key in TRADE_KEYS:
            _set_null(metrics, unavailable, key, "NO_TRADE_LEDGER")
        return
    metrics["closed_trades"] = len(rows)
    if not rows:
        metrics["winning_trades"] = 0
        metrics["losing_trades"] = 0
        metrics["breakeven_trades"] = 0
        for key in TRADE_OTHER_KEYS:
            _set_null(metrics, unavailable, key, "NO_TRADES")
        return
    _apply_holding_stats(rows, metrics, unavailable)
    if scope == "STRATEGY_TRADES_ONLY":
        r_values = [float(row.net_r) for row in rows if row.net_r is not None]
        r_signs = [_sign_r(value) for value in r_values]
        metrics["winning_trades"] = sum(1 for sign in r_signs if sign > 0)
        metrics["losing_trades"] = sum(1 for sign in r_signs if sign < 0)
        metrics["breakeven_trades"] = sum(1 for sign in r_signs if sign == 0)
        metrics["win_rate_pct"] = 100.0 * metrics["winning_trades"] / len(r_values)
        metrics["longest_losing_streak_trades"] = _longest_sign_streak(
            r_signs, positive=False
        )
        metrics["longest_winning_streak_trades"] = _longest_sign_streak(
            r_signs, positive=True
        )
        for key in INR_SIDE_KEYS:
            _set_null(metrics, unavailable, key, "SCOPE_TRADES_ONLY")
        _apply_r_aggregates(r_values, r_signs, metrics, unavailable)
        return
    pnl_values = [float(row.net_pnl) for row in rows if row.net_pnl is not None]
    pnl_signs = [_sign_paisa(value) for value in pnl_values]
    metrics["winning_trades"] = sum(1 for sign in pnl_signs if sign > 0)
    metrics["losing_trades"] = sum(1 for sign in pnl_signs if sign < 0)
    metrics["breakeven_trades"] = sum(1 for sign in pnl_signs if sign == 0)
    metrics["win_rate_pct"] = 100.0 * metrics["winning_trades"] / len(pnl_values)
    metrics["longest_losing_streak_trades"] = _longest_sign_streak(
        pnl_signs, positive=False
    )
    metrics["longest_winning_streak_trades"] = _longest_sign_streak(
        pnl_signs, positive=True
    )
    metrics["expectancy_per_trade_inr"] = statistics.fmean(pnl_values)
    _apply_side_stats("inr", pnl_values, pnl_signs, metrics, unavailable)
    if all(row.net_r is not None for row in rows):
        r_values = [float(row.net_r) for row in rows if row.net_r is not None]
        r_signs = [_sign_r(value) for value in r_values]
        _apply_r_aggregates(r_values, r_signs, metrics, unavailable)
    else:
        for key in R_SIDE_KEYS:
            _set_null(metrics, unavailable, key, "R_UNAVAILABLE")


def _metadata_copy(metadata: object) -> dict[str, Any] | None:
    if not isinstance(metadata, Mapping):
        return None
    return dict(cast("Mapping[str, Any]", metadata))


def _valid_benchmark_metadata(metadata: object) -> bool:
    if not isinstance(metadata, Mapping):
        return False
    mapping = cast("Mapping[str, Any]", metadata)
    for key in ("benchmark_id", "source", "sha256"):
        value = mapping.get(key)
        if not isinstance(value, str) or not value.strip():
            return False
    return mapping.get("basis") in ("TOTAL_RETURN", "PRICE_RETURN")


def _empty_benchmark_block(
    *,
    reason: str,
    metadata: dict[str, Any] | None,
    unavailable: dict[str, list[str]],
) -> dict[str, Any]:
    block: dict[str, Any] = {
        "status": "UNAVAILABLE",
        "reason": reason,
        "metadata": metadata,
    }
    block.update(dict.fromkeys(BENCHMARK_FIELDS))
    for field in BENCHMARK_FIELDS:
        _add_unavailable(unavailable, f"benchmark_relative.{field}", reason)
    return block


def _apply_regression(
    paired_r: Sequence[float],
    paired_b: Sequence[float],
    *,
    rf_annual_pct: float | None,
    block: dict[str, Any],
    unavailable: dict[str, list[str]],
) -> None:
    keys = (
        "alpha_annualized_pct",
        "beta",
        "alpha_t_stat",
        "r_squared",
    )
    if rf_annual_pct is None:
        for key in keys:
            _add_unavailable(unavailable, f"benchmark_relative.{key}", "RF_UNSPECIFIED")
        return
    if len(paired_r) < MIN_REGRESSION_OBS:
        for key in keys:
            _add_unavailable(
                unavailable, f"benchmark_relative.{key}", "INSUFFICIENT_HISTORY"
            )
        return
    rf_daily = _daily_risk_free(rf_annual_pct)
    x = [value - rf_daily for value in paired_b]
    y = [value - rf_daily for value in paired_r]
    mean_x = statistics.fmean(x)
    mean_y = statistics.fmean(y)
    sxx = sum((value - mean_x) ** 2 for value in x)
    if sxx <= 0:
        for key in keys:
            _add_unavailable(
                unavailable,
                f"benchmark_relative.{key}",
                "ZERO_BENCHMARK_VARIANCE",
            )
        return
    syy = sum((value - mean_y) ** 2 for value in y)
    sxy = sum((a - mean_x) * (b - mean_y) for a, b in zip(x, y, strict=True))
    beta = sxy / sxx
    alpha = mean_y - beta * mean_x
    block["beta"] = beta
    block["alpha_annualized_pct"] = alpha * PERIODS_PER_YEAR * 100.0
    if syy <= 0:
        _add_unavailable(
            unavailable,
            "benchmark_relative.r_squared",
            "ZERO_RESPONSE_VARIANCE",
        )
        _add_unavailable(
            unavailable,
            "benchmark_relative.alpha_t_stat",
            "ZERO_RESIDUAL_VARIANCE",
        )
        return
    ratio = sxy * sxy / (sxx * syy)
    block["r_squared"] = 1.0 if ratio > 1.0 else ratio
    residuals = [b - (alpha + beta * a) for a, b in zip(x, y, strict=True)]
    sse = sum(value * value for value in residuals)
    mse = sse / (len(x) - 2)
    if not math.isfinite(mse) or math.sqrt(max(mse, 0.0)) <= VARIANCE_EPSILON:
        block["r_squared"] = 1.0
        _add_unavailable(
            unavailable,
            "benchmark_relative.alpha_t_stat",
            "ZERO_RESIDUAL_VARIANCE",
        )
        return
    se_alpha = math.sqrt(mse * (1.0 / len(x) + mean_x * mean_x / sxx))
    if se_alpha > 0:
        block["alpha_t_stat"] = alpha / se_alpha
    else:
        _add_unavailable(
            unavailable,
            "benchmark_relative.alpha_t_stat",
            "ZERO_RESIDUAL_VARIANCE",
        )


def _apply_active_metrics(
    paired_r: Sequence[float],
    paired_b: Sequence[float],
    block: dict[str, Any],
    unavailable: dict[str, list[str]],
) -> None:
    paths = (
        "benchmark_relative.tracking_error_annualized_pct",
        "benchmark_relative.information_ratio",
    )
    if len(paired_r) < MIN_REGRESSION_OBS:
        for path in paths:
            _add_unavailable(unavailable, path, "INSUFFICIENT_HISTORY")
        return
    active = [r - b for r, b in zip(paired_r, paired_b, strict=True)]
    sd = _sample_stdev(active)
    if sd is None or sd <= VARIANCE_EPSILON:
        for path in paths:
            _add_unavailable(unavailable, path, "ZERO_ACTIVE_RETURN_VARIANCE")
        return
    block["tracking_error_annualized_pct"] = sd * math.sqrt(PERIODS_PER_YEAR) * 100.0
    block["information_ratio"] = (
        math.sqrt(PERIODS_PER_YEAR) * statistics.fmean(active) / sd
    )


def _apply_capture(
    paired_r: Sequence[float],
    paired_b: Sequence[float],
    block: dict[str, Any],
    unavailable: dict[str, list[str]],
) -> None:
    up = [i for i, value in enumerate(paired_b) if value > 0]
    down = [i for i, value in enumerate(paired_b) if value < 0]
    block["up_capture_days"] = len(up)
    block["down_capture_days"] = len(down)
    for indices, field in (
        (up, "benchmark_relative.up_capture_pct"),
        (down, "benchmark_relative.down_capture_pct"),
    ):
        if len(indices) < MIN_CAPTURE_DAYS:
            _add_unavailable(unavailable, field, "INSUFFICIENT_HISTORY")
            continue
        mean_b = statistics.fmean(paired_b[i] for i in indices)
        if mean_b == 0:
            _add_unavailable(unavailable, field, "ZERO_BENCHMARK_MEAN")
            continue
        block[field.rsplit(".", 1)[-1]] = (
            100.0 * statistics.fmean(paired_r[i] for i in indices) / mean_b
        )


def _compute_benchmark_relative(  # noqa: C901 - explicit benchmark contract
    *,
    scope: str,
    daily: _AccountSeries | None,
    daily_reason: str | None,
    rf_value: float | None,
    benchmark_closes: object,
    benchmark_metadata: object,
    benchmark_reason: str,
    unavailable: dict[str, list[str]],
) -> dict[str, Any]:
    metadata = _metadata_copy(benchmark_metadata)
    if scope == "STRATEGY_TRADES_ONLY":
        return _empty_benchmark_block(
            reason="SCOPE_TRADES_ONLY",
            metadata=None,
            unavailable=unavailable,
        )
    if daily is None:
        return _empty_benchmark_block(
            reason=daily_reason or "MISSING_DAILY_SERIES",
            metadata=metadata,
            unavailable=unavailable,
        )
    if benchmark_closes is None:
        return _empty_benchmark_block(
            reason=benchmark_reason,
            metadata=metadata,
            unavailable=unavailable,
        )
    if not _valid_benchmark_metadata(benchmark_metadata):
        return _empty_benchmark_block(
            reason="BENCHMARK_METADATA_INCOMPLETE",
            metadata=metadata,
            unavailable=unavailable,
        )
    if not isinstance(benchmark_closes, Mapping):
        raise ValueError("benchmark_closes must be a mapping")
    benchmark_mapping = cast("Mapping[Any, Any]", benchmark_closes)
    parsed: dict[date, float] = {}
    for raw_day, raw_close in benchmark_mapping.items():
        day = _parse_date(raw_day, "benchmark date")
        if day in parsed:
            raise ValueError(f"duplicate benchmark date: {day.isoformat()}")
        parsed[day] = _finite(raw_close, "benchmark close")
    if len(daily.dates) < 2:
        return _empty_benchmark_block(
            reason="INSUFFICIENT_HISTORY",
            metadata=metadata,
            unavailable=unavailable,
        )
    missing = [day for day in daily.dates if day not in parsed]
    if missing:
        return _empty_benchmark_block(
            reason="BENCHMARK_COVERAGE_MISMATCH",
            metadata=metadata,
            unavailable=unavailable,
        )
    closes = [parsed[day] for day in daily.dates]
    if any(close <= 0 for close in closes):
        return _empty_benchmark_block(
            reason="NON_POSITIVE_NAV",
            metadata=metadata,
            unavailable=unavailable,
        )
    elapsed_days = max((daily.dates[-1] - daily.dates[0]).days, 1)
    benchmark_total = 100.0 * (closes[-1] / closes[0] - 1.0)
    matched_total = 100.0 * (daily.navs[-1] / daily.navs[0] - 1.0)
    benchmark_cagr = 100.0 * (
        (closes[-1] / closes[0]) ** (CAGR_DAY_COUNT / elapsed_days) - 1.0
    )
    matched_cagr = 100.0 * (
        (daily.navs[-1] / daily.navs[0]) ** (CAGR_DAY_COUNT / elapsed_days) - 1.0
    )
    block: dict[str, Any] = {
        "status": "AVAILABLE",
        "reason": None,
        "metadata": metadata,
        **dict.fromkeys(BENCHMARK_FIELDS),
    }
    block.update(
        {
            "benchmark_total_return_pct": benchmark_total,
            "matched_strategy_total_return_pct": matched_total,
            "benchmark_cagr_pct": benchmark_cagr,
            "matched_strategy_cagr_pct": matched_cagr,
            "excess_total_return_pp": matched_total - benchmark_total,
            "excess_cagr_pp": matched_cagr - benchmark_cagr,
            "paired_return_count": len(daily.dates) - 1,
        }
    )
    paired_r = daily.returns[1:]
    paired_b = [closes[i] / closes[i - 1] - 1.0 for i in range(1, len(closes))]
    _apply_regression(
        paired_r,
        paired_b,
        rf_annual_pct=rf_value,
        block=block,
        unavailable=unavailable,
    )
    _apply_active_metrics(paired_r, paired_b, block, unavailable)
    if rf_value is None:
        for key in (
            "static_exposure_matched_passive_return_pct",
            "excess_vs_static_exposure_matched_pp",
        ):
            _add_unavailable(unavailable, f"benchmark_relative.{key}", "RF_UNSPECIFIED")
    else:
        weight = daily.mean_exposure_pct / 100.0
        benchmark_fraction = closes[-1] / closes[0] - 1.0
        cash_fraction = (1.0 + rf_value / 100.0) ** (
            elapsed_days / CAGR_DAY_COUNT
        ) - 1.0
        passive = 100.0 * (weight * benchmark_fraction + (1.0 - weight) * cash_fraction)
        block["static_exposure_matched_passive_return_pct"] = passive
        block["excess_vs_static_exposure_matched_pp"] = matched_total - passive
    _apply_capture(paired_r, paired_b, block, unavailable)
    for field in BENCHMARK_FIELDS:
        if (
            block.get(field) is None
            and f"benchmark_relative.{field}" not in unavailable
        ):
            _add_unavailable(
                unavailable, f"benchmark_relative.{field}", "NOT_AVAILABLE"
            )
    return block


def _compute_research_context(
    research_context: object,
) -> dict[str, Any]:
    values: dict[str, Any] = dict.fromkeys(RESEARCH_KEYS)
    reasons: dict[str, str] = dict.fromkeys(RESEARCH_KEYS, "UNSPECIFIED")
    if research_context is None:
        return {**values, "reasons": reasons}
    if not isinstance(research_context, Mapping):
        raise ValueError("research_context must be a mapping")
    mapping = cast("Mapping[str, Any]", research_context)
    for key in RESEARCH_KEYS:
        if key not in mapping:
            continue
        raw = mapping[key]
        if raw is None:
            continue
        if key == "trials_disclosed":
            if isinstance(raw, bool) or not isinstance(raw, int) or raw < 0:
                raise ValueError(
                    "trials_disclosed must be a non-negative integer or None"
                )
            values[key] = raw
            reasons.pop(key, None)
        else:
            if not isinstance(raw, str):
                raise ValueError(f"{key} must be a string or None")
            if raw.strip():
                values[key] = raw
                reasons.pop(key, None)
    return {**values, "reasons": reasons}


def _apply_integrity_fields(
    scope: str,
    *,
    open_positions: int | None,
    fills: int | None,
    fees_inr: float | None,
    turnover_inr: float | None,
    metrics: dict[str, Any],
    unavailable: dict[str, list[str]],
) -> None:
    if scope == "STRATEGY_TRADES_ONLY":
        for key in INTEGRITY_KEYS:
            _set_null(metrics, unavailable, key, "SCOPE_TRADES_ONLY")
        return
    values: dict[str, float | int | None] = {
        "open_positions": open_positions,
        "fills": fills,
        "fees_inr": fees_inr,
        "turnover_inr": turnover_inr,
    }
    for key, value in values.items():
        if value is None:
            _set_null(metrics, unavailable, key, "MISSING_LEDGER_FIELD")
        else:
            metrics[key] = value


def compute_performance(  # noqa: C901 - public contract assembly
    *,
    scope: str = "ACCOUNT",
    starting_capital_inr: float | None = None,
    daily_rows: Sequence[Mapping[str, Any]] | None = None,
    trades: Sequence[Mapping[str, Any]] | None = None,
    open_positions: int | None = None,
    fills: int | None = None,
    fees_inr: float | None = None,
    turnover_inr: float | None = None,
    benchmark_closes: Mapping[date | str, float] | None = None,
    benchmark_metadata: Mapping[str, Any] | None = None,
    rf_annual_pct: float | None = 0.0,
    rf_basis: str | None = None,
    provenance: Mapping[str, Any] | None = None,
    research_context: Mapping[str, Any] | None = None,
    missing_mark_session_count: int = 0,
    missing_mark_reason: str = "MISSING_MARK",
    benchmark_reason: str = "BENCHMARK_UNAVAILABLE",
) -> dict[str, Any]:
    """Compute the deterministic `backtest-performance@v1` contract."""
    if scope not in ALLOWED_SCOPES:
        raise ValueError(f"unsupported performance scope: {scope!r}")
    parsed_missing_marks = _nonneg_int(
        missing_mark_session_count, "missing_mark_session_count"
    )
    if parsed_missing_marks is None:
        raise ValueError("missing_mark_session_count must be a non-negative integer")
    missing_marks = parsed_missing_marks
    missing_mark_reason_text = _nonempty_string(
        missing_mark_reason, "missing_mark_reason"
    )
    benchmark_reason_text = _nonempty_string(benchmark_reason, "benchmark_reason")
    open_positions_value = _nonneg_int(open_positions, "open_positions")
    fills_value = _nonneg_int(fills, "fills")
    fees_value = _optional_nonneg_float(fees_inr, "fees_inr")
    turnover_value = _optional_nonneg_float(turnover_inr, "turnover_inr")
    rf_value, rf_basis_value = _parse_rf(rf_annual_pct, rf_basis)
    provenance_mapping: dict[str, Any] = {}
    if provenance is not None:
        copied_provenance = _metadata_copy(provenance)
        if copied_provenance is None:
            raise ValueError("provenance must be a mapping")
        _ensure_finite_payload(copied_provenance, "provenance")
        provenance_mapping = copied_provenance
    if benchmark_metadata is not None:
        _ensure_finite_payload(benchmark_metadata, "benchmark_metadata")
    metrics: dict[str, Any] = dict.fromkeys(METRIC_KEYS)
    unavailable: dict[str, list[str]] = {}
    daily: list[_DailyRow] | None = None
    parsed_input_daily: list[_DailyRow] | None = None
    daily_series: _AccountSeries | None = None
    daily_reason: str | None = None
    starting: float | None = None
    if scope == "ACCOUNT":
        if missing_marks > 0:
            daily_reason = missing_mark_reason_text
        elif daily_rows is None:
            daily_reason = "MISSING_DAILY_SERIES"
        else:
            parsed_rows, parsed_starting = _parse_daily_rows(
                daily_rows, starting_capital_inr
            )
            parsed_input_daily = parsed_rows
            if parsed_starting <= 0 or any(row.nav <= 0 for row in parsed_rows):
                daily_reason = "NON_POSITIVE_NAV"
            elif any(row.invested < 0 for row in parsed_rows):
                raise ValueError("invested_inr must be non-negative")
            else:
                daily = parsed_rows
                starting = parsed_starting
    else:
        daily_reason = "SCOPE_TRADES_ONLY"
    monthly_rows: list[dict[str, Any]] = []
    annual_rows: list[dict[str, Any]] = []
    series_obj: dict[str, Any] | None = None
    if daily is not None and starting is not None:
        daily_series = _compute_account_daily_metrics(
            daily,
            starting,
            rf_value,
            metrics,
            unavailable,
        )
        monthly_rows = _period_rows(daily, starting_capital=starting, kind="month")
        annual_rows = _period_rows(daily, starting_capital=starting, kind="year")
        exposures = [100.0 * row.invested / row.nav for row in daily]
        dd_values: list[float] = []
        peak = starting
        for nav in daily_series.navs:
            peak = max(peak, nav)
            dd_values.append(100.0 * (nav / peak - 1.0))
        series_obj = {
            "starting_capital_inr": starting,
            "basis": "CLOSE_MARK_TO_MARKET",
            "session_dates": [row.day.isoformat() for row in daily],
            "nav_inr": list(daily_series.navs),
            "invested_inr": [row.invested for row in daily],
            "cash_inr": [row.cash for row in daily],
            "exposure_pct": exposures,
            "drawdown_pct": dd_values,
        }
    else:
        reason = daily_reason or "MISSING_DAILY_SERIES"
        for key in ACCOUNT_DAILY_KEYS:
            if metrics.get(key) is None:
                _set_null(metrics, unavailable, key, reason)
        _add_unavailable(unavailable, "series", reason)
        _add_unavailable(unavailable, "period_returns.monthly_returns", reason)
        _add_unavailable(unavailable, "period_returns.annual_returns", reason)
    _apply_integrity_fields(
        scope,
        open_positions=open_positions_value,
        fills=fills_value,
        fees_inr=fees_value,
        turnover_inr=turnover_value,
        metrics=metrics,
        unavailable=unavailable,
    )
    trade_rows = _parse_trades(scope, trades)
    if scope == "STRATEGY_TRADES_ONLY" and trade_rows is not None:
        for key in ACCOUNT_DAILY_KEYS:
            if metrics.get(key) is None:
                _set_null(metrics, unavailable, key, "SCOPE_TRADES_ONLY")
    if (
        "data_fingerprint" not in provenance_mapping
        or provenance_mapping["data_fingerprint"] is None
    ):
        fingerprint_payload: dict[str, object] = {
            "scope": scope,
            "starting_capital_inr": starting_capital_inr,
            "daily_rows": (
                [
                    [row.day.isoformat(), row.nav, row.invested, row.cash]
                    for row in parsed_input_daily
                ]
                if parsed_input_daily is not None
                else None
            ),
            "trades": (
                [
                    {
                        "net_pnl_inr": row.net_pnl,
                        "net_r": row.net_r,
                        "entry_session": (
                            row.entry.isoformat() if row.entry is not None else None
                        ),
                        "exit_session": (
                            row.exit.isoformat() if row.exit is not None else None
                        ),
                        "symbol": row.symbol,
                        "trade_id": row.trade_id,
                        "holding_sessions": row.holding_sessions,
                    }
                    for row in trade_rows
                ]
                if trade_rows is not None
                else None
            ),
            "open_positions": open_positions,
            "fills": fills,
            "fees_inr": fees_inr,
            "turnover_inr": turnover_inr,
            "benchmark_closes": benchmark_closes,
            "benchmark_metadata": benchmark_metadata,
            "benchmark_reason": benchmark_reason_text,
            "rf_annual_pct": rf_annual_pct,
            "rf_basis": rf_basis,
            "missing_mark_session_count": missing_marks,
            "missing_mark_reason": missing_mark_reason_text,
            "research_context": research_context,
            "provenance_context": {
                key: value
                for key, value in provenance_mapping.items()
                if key != "data_fingerprint"
            },
        }
        provenance_mapping["data_fingerprint"] = {
            "basis": "CANONICAL_CONTRACT_INPUTS_SHA256",
            "sha256": _canonical_fingerprint_sha256(fingerprint_payload),
        }
    _compute_trade_metrics(scope, trade_rows, metrics, unavailable)
    benchmark_block = _compute_benchmark_relative(
        scope=scope,
        daily=daily_series,
        daily_reason=daily_reason,
        rf_value=rf_value,
        benchmark_closes=benchmark_closes,
        benchmark_metadata=benchmark_metadata,
        benchmark_reason=benchmark_reason_text,
        unavailable=unavailable,
    )
    if scope == "STRATEGY_TRADES_ONLY":
        status = "COMPLETE" if trade_rows is not None else "UNAVAILABLE"
    elif daily_series is not None and trade_rows is not None:
        status = "COMPLETE"
    elif daily_series is not None or trade_rows is not None:
        status = "PARTIAL"
    else:
        status = "UNAVAILABLE"
    provision: dict[str, Any] = dict(provenance_mapping)
    requested_window = provision.get("requested_window")
    effective_window = (
        [
            daily_series.dates[0].isoformat(),
            daily_series.dates[-1].isoformat(),
        ]
        if daily_series is not None
        else None
    )
    risk_free_note = provenance_mapping.get("risk_free_note")
    if risk_free_note is None and rf_basis_value == "CONFIGURED_ASSUMPTION":
        risk_free_note = (
            "CONFIGURED_ASSUMPTION (unsourced); walk-forward legacy CLI default "
            "is 6.5% unless explicitly overridden; not a verified historical "
            "risk-free series"
        )
    provision.update(
        {
            "metric_contract_version": CONTRACT_VERSION,
            "day_count_convention": (
                "account_cagr_365.25_inclusive_calendar_days; "
                "daily_risk_252_sessions_per_year; "
                "matched_benchmark_span_elapsed_calendar_days"
            ),
            "periodicity": "SESSION",
            "periods_per_year": PERIODS_PER_YEAR,
            "requested_window": requested_window,
            "effective_window": effective_window,
            "starting_capital_inr": metrics.get("starting_capital_inr"),
            "evaluation_sessions": metrics.get("evaluation_sessions"),
            "first_evaluated_date": (
                daily_series.dates[0].isoformat() if daily_series is not None else None
            ),
            "last_evaluated_date": (
                daily_series.dates[-1].isoformat() if daily_series is not None else None
            ),
            "partial_period": metrics.get("partial_period"),
            "risk_free": {
                "rf_annual_pct": rf_value,
                "rf_basis": rf_basis_value,
                "basis": "scalar_annual_rate_converted_to_daily",
            },
            "risk_free_note": risk_free_note,
            "benchmark": (
                benchmark_block.get("metadata")
                if benchmark_block["status"] == "AVAILABLE"
                else None
            ),
            "benchmark_unavailable_reason": benchmark_block.get("reason"),
            "trade_unit_definition": (
                "closed engine round-trip episode from first purchase through "
                "final sale, including partial exits, net of modeled costs"
            ),
            "legacy_compatibility": (
                "additive canonical block; existing legacy report keys and "
                "frozen artifacts remain unchanged"
            ),
            "missing_mark_session_count": missing_marks,
            "missing_mark_reason": (
                missing_mark_reason_text if missing_marks > 0 else None
            ),
        }
    )
    for key in METRIC_KEYS:
        if metrics.get(key) is None and key not in unavailable:
            _add_unavailable(unavailable, key, "NOT_AVAILABLE")
    return {
        "schema": CONTRACT_VERSION,
        "scope": scope,
        "status": status,
        "provenance": provision,
        "metrics": metrics,
        "unavailable": unavailable,
        "series": series_obj,
        "benchmark_relative": benchmark_block,
        "period_returns": {
            "monthly_returns": monthly_rows,
            "annual_returns": annual_rows,
        },
        "research_context": _compute_research_context(research_context),
    }
