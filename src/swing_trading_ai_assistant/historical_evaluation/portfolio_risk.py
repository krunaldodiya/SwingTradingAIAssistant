"""Deterministic portfolio-level risk policy shared by evaluator and reports."""

from __future__ import annotations

import csv
import io
import json
import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Final, Literal, cast

from ..market_data.historical_nifty_universe import read_historic_nifty_universe

DEFAULT_MAX_SECTOR_POSITIONS: Final = 2
DEFAULT_MAX_CORRELATION: Final = 0.85
DEFAULT_CORRELATION_LOOKBACK: Final = 60
DEFAULT_MAX_HEAT_PCT: Final = 20.0
DEFAULT_EARNINGS_BLACKOUT_SESSIONS: Final = 3
DEFAULT_DD_THROTTLE_1_PCT: Final = 5.0
DEFAULT_DD_THROTTLE_2_PCT: Final = 10.0
MIN_CORRELATION_SESSIONS: Final = 20


def _validate_scaling(
    risk_scaling: str, dd_throttle_1_pct: float, dd_throttle_2_pct: float
) -> None:
    if risk_scaling not in ("fixed", "dynamic"):
        raise ValueError("risk_scaling must be 'fixed' or 'dynamic'")
    if (
        math.isnan(dd_throttle_1_pct)
        or math.isnan(dd_throttle_2_pct)
        or not 0 < dd_throttle_1_pct < dd_throttle_2_pct <= 50
    ):
        raise ValueError("dd thresholds must satisfy 0 < t1 < t2 <= 50")


@dataclass(frozen=True, slots=True)
class RiskPolicy:
    """Portfolio-level entry controls with explicit enable switches."""

    require_healthy_regime: bool = True
    allow_unfiltered: bool = False
    allow_extended_breadth: bool = False
    allow_bull_trend: bool = False
    max_sector_positions: int | None = DEFAULT_MAX_SECTOR_POSITIONS
    max_correlation: float | None = DEFAULT_MAX_CORRELATION
    correlation_lookback: int = DEFAULT_CORRELATION_LOOKBACK
    max_heat_pct: float | None = DEFAULT_MAX_HEAT_PCT
    earnings_blackout_enabled: bool = False
    earnings_blackout_sessions: int = DEFAULT_EARNINGS_BLACKOUT_SESSIONS
    risk_scaling: Literal["fixed", "dynamic"] = "fixed"
    dd_throttle_1_pct: float = DEFAULT_DD_THROTTLE_1_PCT
    dd_throttle_2_pct: float = DEFAULT_DD_THROTTLE_2_PCT
    enforce_cash_cap: bool = False
    max_position_pct: float | None = None
    min_stop_pct: float | None = None

    def __post_init__(self) -> None:
        for flag in (
            "require_healthy_regime",
            "allow_unfiltered",
            "allow_extended_breadth",
            "allow_bull_trend",
            "earnings_blackout_enabled",
            "enforce_cash_cap",
        ):
            if type(getattr(self, flag)) is not bool:
                raise ValueError(f"{flag} must be boolean")
        if self.max_sector_positions is not None and (
            type(self.max_sector_positions) is not int or self.max_sector_positions < 1
        ):
            raise ValueError("max_sector_positions must be a positive integer or None")
        if self.max_correlation is not None and (
            math.isnan(self.max_correlation) or not -1.0 <= self.max_correlation <= 1.0
        ):
            raise ValueError("max_correlation must be in [-1, 1] or None")
        if (
            type(self.correlation_lookback) is not int
            or self.correlation_lookback < MIN_CORRELATION_SESSIONS
        ):
            raise ValueError("correlation_lookback is too short")
        if self.max_heat_pct is not None and (
            math.isnan(self.max_heat_pct) or not 0 < self.max_heat_pct <= 100
        ):
            raise ValueError("max_heat_pct must be in (0, 100] or None")
        if (
            type(self.earnings_blackout_sessions) is not int
            or not 1 <= self.earnings_blackout_sessions <= 30
        ):
            raise ValueError("earnings_blackout_sessions is outside 1..30")
        _validate_scaling(
            self.risk_scaling, self.dd_throttle_1_pct, self.dd_throttle_2_pct
        )
        if self.max_position_pct is not None and (
            isinstance(self.max_position_pct, bool)
            or not math.isfinite(self.max_position_pct)
            or not 0 < self.max_position_pct <= 100
        ):
            raise ValueError("max_position_pct must be in (0, 100] or None")
        if self.min_stop_pct is not None and (
            isinstance(self.min_stop_pct, bool)
            or not math.isfinite(self.min_stop_pct)
            or not 0 < self.min_stop_pct < 15.0
        ):
            raise ValueError("min_stop_pct must be in (0, 15) or None")


@dataclass(frozen=True, slots=True)
class EventBlackoutEvidence:
    """Retained event evidence required when the blackout is enabled."""

    available: bool
    identity: str | None
    events: dict[str, tuple[date, ...]]
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class RiskRejection:
    """One explicit reason why a candidate was not admitted."""

    reason: str
    detail: str

    @property
    def code(self) -> str:
        return self.reason


def load_sector_map(
    storage_root: Path, *, universe: str = "NIFTY_500"
) -> dict[str, str]:
    """Read symbol -> industry for the requested official universe."""
    if universe == "NIFTY_500":
        from .fresh_universe import read_nifty500  # noqa: PLC0415

        try:
            members, _, _ = read_nifty500(storage_root, allow_archive=True)
        except FileNotFoundError:
            return {}
        return {name: row[2] for name, row in members.items()}
    if universe != "NIFTY_200":
        raise ValueError("unsupported sector universe")
    try:
        legacy_universe = read_historic_nifty_universe(storage_root)
    except Exception:  # noqa: BLE001 - synthetic stores may omit the snapshot
        return {}
    sectors: dict[str, str] = {}
    for raw_csv in (
        legacy_universe.nifty200_source_csv,
        legacy_universe.nifty100_source_csv,
    ):
        try:
            rows = csv.DictReader(io.StringIO(raw_csv.decode("utf-8")))
            for row in rows:
                symbol = str(row.get("Symbol", "")).strip()
                industry = str(row.get("Industry", "")).strip()
                if symbol and industry:
                    sectors.setdefault(symbol, industry)
        except (UnicodeError, csv.Error):
            continue
    return sectors


def build_return_series(
    closes: dict[str, dict[date, float]], *, lookback: int
) -> dict[str, dict[date, float]]:
    """Build daily close-to-close returns, one map per symbol."""
    if type(lookback) is not int or lookback < MIN_CORRELATION_SESSIONS:
        raise ValueError("lookback is too short")
    result: dict[str, dict[date, float]] = {}
    for symbol, series in closes.items():
        ordered = sorted(series)
        returns: dict[date, float] = {}
        for index in range(1, len(ordered)):
            previous = series[ordered[index - 1]]
            current = series[ordered[index]]
            if previous > 0 and math.isfinite(previous) and math.isfinite(current):
                returns[ordered[index]] = (current - previous) / previous
        result[symbol] = returns
    return result


def _correlation(
    left: dict[date, float],
    right: dict[date, float],
    *,
    end: date,
    lookback: int,
) -> float | None:
    dates = sorted(session for session in set(left) & set(right) if session <= end)[
        -lookback:
    ]
    if len(dates) < MIN_CORRELATION_SESSIONS:
        return None
    left_values = [left[session] for session in dates]
    right_values = [right[session] for session in dates]
    left_mean = sum(left_values) / len(left_values)
    right_mean = sum(right_values) / len(right_values)
    left_var = sum((value - left_mean) ** 2 for value in left_values)
    right_var = sum((value - right_mean) ** 2 for value in right_values)
    if left_var <= 0 or right_var <= 0:
        return None
    covariance = sum(
        (left_value - left_mean) * (right_value - right_mean)
        for left_value, right_value in zip(left_values, right_values, strict=True)
    )
    return covariance / math.sqrt(left_var * right_var)


def load_event_blackout_evidence(
    storage_root: Path, *, symbols: set[str]
) -> EventBlackoutEvidence:
    """Read retained event dates; missing or partial evidence fails closed."""
    path = storage_root / "event-blackout" / "events.json"
    if not path.is_file():
        return EventBlackoutEvidence(
            available=False,
            identity=None,
            events={},
            reason="NO_EVENT_EVIDENCE_FILE",
        )
    try:
        payload = json.loads(path.read_text())
    except (OSError, ValueError):
        return EventBlackoutEvidence(
            available=False,
            identity=None,
            events={},
            reason="EVENT_EVIDENCE_UNREADABLE",
        )
    if not isinstance(payload, dict):
        return EventBlackoutEvidence(
            available=False,
            identity=None,
            events={},
            reason="EVENT_EVIDENCE_INVALID",
        )
    value = cast(dict[str, object], payload)
    raw_events = value.get("events")
    if value.get("schema") != "event-blackout@v1" or not isinstance(raw_events, dict):
        return EventBlackoutEvidence(
            available=False,
            identity=None,
            events={},
            reason="EVENT_EVIDENCE_INVALID",
        )
    events: dict[str, tuple[date, ...]] = {}
    try:
        for symbol, raw_dates in cast(dict[object, object], raw_events).items():
            if not isinstance(symbol, str) or not isinstance(raw_dates, list):
                raise ValueError
            parsed = tuple(
                date.fromisoformat(str(item)) for item in cast(list[object], raw_dates)
            )
            events[symbol] = parsed
    except (ValueError, TypeError):
        return EventBlackoutEvidence(
            available=False,
            identity=None,
            events={},
            reason="EVENT_EVIDENCE_INVALID",
        )
    if not symbols.issubset(events):
        return EventBlackoutEvidence(
            available=False,
            identity=None,
            events=events,
            reason="EVENT_EVIDENCE_INCOMPLETE",
        )
    return EventBlackoutEvidence(
        available=True,
        identity=str(value.get("source") or ""),
        events=events,
    )


def normalize_regime_label(regime_label: str | None) -> str:
    """Map live-scan and evaluator regime labels to one canonical vocabulary."""
    text = (regime_label or "").strip().upper()
    if text in {"BULL_TREND_POSITIVE", "BULL_TREND"}:
        return "BULL_TREND_POSITIVE"
    if text in {
        "HEALTHY_RECOVERY_THRUST",
        "RECOVERY_THRUST",
        "ACTIONABLE_RECOVERY_THRUST",
        "HEALTHY_RECOVERY",
    }:
        return "HEALTHY_RECOVERY_THRUST"
    if text in {"EXTENDED_HIGH_BREADTH", "EXTENDED_FROTHY", "FROTHY_CAUTION"}:
        return "EXTENDED_HIGH_BREADTH"
    if text in {
        "WEAK_OR_DETERIORATING",
        "BEAR_WASHOUT",
        "DETERIORATING",
        "NEUTRAL_ROTATION",
    } or text.startswith("WEAK_"):
        return "WEAK_OR_DETERIORATING"
    return "UNKNOWN"


def regime_risk_scale(
    policy: RiskPolicy, regime_label: str, *, tight_base_eligible: bool
) -> float:
    """Regime multiplier for effective risk (drawdown scaling applied downstream)."""
    if policy.allow_unfiltered or not policy.require_healthy_regime:
        return 1.0
    label = normalize_regime_label(regime_label)
    if label == "HEALTHY_RECOVERY_THRUST":
        return 1.0
    if label == "BULL_TREND_POSITIVE" and policy.allow_bull_trend:
        return 1.0
    if label == "EXTENDED_HIGH_BREADTH" and policy.allow_extended_breadth:
        return 1.0
    if (
        label == "EXTENDED_HIGH_BREADTH"
        and policy.risk_scaling == "dynamic"
        and tight_base_eligible
    ):
        return 0.5
    return 0.0


def tight_base_eligible(
    extension_atr: float | None, contraction_ratio_5d: float | None
) -> bool:
    return (
        extension_atr is not None
        and contraction_ratio_5d is not None
        and extension_atr <= 1.5
        and contraction_ratio_5d <= 0.90
    )


def _finite(value: object) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def _finite_positive(value: object) -> bool:
    return _finite(value) and cast(float, value) > 0


def trade_stop_pct(entry_price: float, stop_price: float) -> float | None:
    """Stop distance as percentage of entry price, or None when invalid."""
    if not _finite_positive(entry_price) or not _finite(stop_price):
        return None
    risk = entry_price - stop_price
    return (risk / entry_price) * 100.0 if risk > 0 else None


def deployed_notional_at_cost(
    entry_equity: float, risk_frac: float, entry_price: float, stop_price: float
) -> float:
    """Normalized capital deployed at entry for an active position."""
    if not _finite_positive(entry_equity) or not _finite_positive(risk_frac):
        return 0.0
    stop_pct = trade_stop_pct(entry_price, stop_price)
    if stop_pct is None:
        return 0.0
    result = entry_equity * risk_frac / (stop_pct / 100.0)
    return result if math.isfinite(result) else 0.0


def cap_cash_equity_risk(
    *,
    entry_base: float,
    equity: float,
    desired_risk_frac: float,
    entry_price: float,
    stop_price: float,
    active_deployed_cost: float,
    enforce_cash_cap: bool,
    max_position_pct: float | None,
) -> tuple[float, float, str | None]:
    """Cap position sizing to available cash and max single-position notional.

    Returns ``(actual_risk_frac, capped_notional_cost, rejection_reason)``.
    """
    stop_pct = trade_stop_pct(entry_price, stop_price)
    if (
        stop_pct is None
        or not _finite(active_deployed_cost)
        or not all(_finite_positive(x) for x in (entry_base, equity, desired_risk_frac))
    ):
        return 0.0, 0.0, "CASH_CAP"
    if not enforce_cash_cap and max_position_pct is None:
        return (
            desired_risk_frac,
            deployed_notional_at_cost(
                entry_base, desired_risk_frac, entry_price, stop_price
            ),
            None,
        )
    stop_frac = stop_pct / 100.0
    capped_cost = entry_base * (desired_risk_frac / stop_frac)
    if max_position_pct is not None:
        if not _finite_positive(max_position_pct) or max_position_pct > 100:
            return 0.0, 0.0, "CASH_CAP"
        capped_cost = min(capped_cost, entry_base * (max_position_pct / 100.0))
    if enforce_cash_cap:
        avail_cash = max(0.0, equity - active_deployed_cost)
        capped_cost = min(capped_cost, avail_cash)
        if capped_cost <= 0 or (
            avail_cash <= capped_cost and capped_cost < equity * 0.02
        ):
            return 0.0, 0.0, "CASH_CAP"
    if capped_cost <= 0 or not math.isfinite(capped_cost):
        return 0.0, 0.0, "CASH_CAP"
    actual_rf = (capped_cost / entry_base) * stop_frac
    return (
        (actual_rf, capped_cost, None)
        if math.isfinite(actual_rf)
        else (0.0, 0.0, "CASH_CAP")
    )


def _check_min_stop_guard(
    policy: RiskPolicy, stop_pct: float | None
) -> RiskRejection | None:
    if policy.min_stop_pct is None:
        return None
    if (
        stop_pct is None
        or not math.isfinite(stop_pct)
        or stop_pct < policy.min_stop_pct
    ):
        detail = (
            "stop distance unavailable"
            if stop_pct is None or not math.isfinite(stop_pct)
            else f"stop {stop_pct:.2f}% below {policy.min_stop_pct:.2f}%"
        )
        return RiskRejection("MIN_STOP_TOO_TIGHT", detail)
    return None


def check_entry(  # noqa: C901 - explicit risk precedence
    *,
    symbol: str,
    regime_label: str,
    entry_session: date,
    active_symbols: list[str],
    sectors: dict[str, str],
    returns: dict[str, dict[date, float]],
    risk_pct: float,
    policy: RiskPolicy,
    event_evidence: EventBlackoutEvidence | None = None,
    extension_atr: float | None = None,
    contraction_ratio_5d: float | None = None,
    active_heat_pct: float | None = None,
    stop_pct: float | None = None,
) -> RiskRejection | None:
    """Evaluate one candidate against the portfolio risk policy."""
    min_stop_rejection = _check_min_stop_guard(policy, stop_pct)
    if min_stop_rejection is not None:
        return min_stop_rejection
    label = normalize_regime_label(regime_label)
    if (
        policy.require_healthy_regime
        and not policy.allow_unfiltered
        and label != "HEALTHY_RECOVERY_THRUST"
    ):
        if label == "BULL_TREND_POSITIVE" and policy.allow_bull_trend:
            pass  # bull trend regime explicitly admitted at full scale
        elif label == "EXTENDED_HIGH_BREADTH" and policy.allow_extended_breadth:
            pass  # extended bull breadth explicitly admitted at full scale
        elif (
            label == "EXTENDED_HIGH_BREADTH"
            and policy.risk_scaling == "dynamic"
            and tight_base_eligible(extension_atr, contraction_ratio_5d)
        ):
            pass  # approved at reduced scale; downstream gates still apply
        elif label == "EXTENDED_HIGH_BREADTH":
            return RiskRejection("REGIME_CAUTION", regime_label)
        else:
            return RiskRejection("REGIME_BLOCKED", regime_label)
    if policy.earnings_blackout_enabled:
        if event_evidence is None or not event_evidence.available:
            return RiskRejection(
                "EVENT_EVIDENCE_UNAVAILABLE",
                (
                    event_evidence.reason or "UNKNOWN"
                    if event_evidence
                    else "NO_EVENT_EVIDENCE"
                ),
            )
        event_dates = event_evidence.events.get(symbol, ())
        for event_date in event_dates:
            if (
                event_date - timedelta(days=policy.earnings_blackout_sessions)
                <= entry_session
                <= event_date
            ):
                return RiskRejection(
                    "EVENT_BLACKOUT",
                    f"{event_date.isoformat()} event within "
                    f"{policy.earnings_blackout_sessions} session(s)",
                )
    if policy.max_sector_positions is not None:
        sector = sectors.get(symbol)
        if not sector:
            return RiskRejection("SECTOR_UNAVAILABLE", symbol)
        count = sum(1 for item in active_symbols if sectors.get(item) == sector)
        if count >= policy.max_sector_positions:
            return RiskRejection(
                "SECTOR_CAP", f"{sector} already has {count} position(s)"
            )
    if policy.max_heat_pct is not None:
        if active_heat_pct is not None and (
            isinstance(active_heat_pct, bool)
            or not math.isfinite(active_heat_pct)
            or active_heat_pct < 0
        ):
            raise ValueError("active_heat_pct must be finite and >= 0")
        current_heat = (
            len(active_symbols) * risk_pct
            if active_heat_pct is None
            else active_heat_pct
        )
        heat_after = current_heat + risk_pct
        if heat_after > policy.max_heat_pct + 1e-12:
            return RiskRejection(
                "HEAT_CAP",
                f"heat {heat_after:.2f}% exceeds {policy.max_heat_pct:.2f}%",
            )
    if policy.max_correlation is not None and active_symbols:
        candidate_returns = returns.get(symbol)
        if not candidate_returns:
            return RiskRejection("CORRELATION_UNAVAILABLE", symbol)
        worst: tuple[str, float] | None = None
        for active in active_symbols:
            active_returns = returns.get(active)
            if not active_returns:
                return RiskRejection("CORRELATION_UNAVAILABLE", active)
            correlation = _correlation(
                candidate_returns,
                active_returns,
                end=entry_session,
                lookback=policy.correlation_lookback,
            )
            if correlation is None:
                return RiskRejection("CORRELATION_UNAVAILABLE", active)
            if correlation >= policy.max_correlation and (
                worst is None or correlation > worst[1]
            ):
                worst = (active, correlation)
        if worst is not None:
            return RiskRejection(
                "CORRELATION_CAP",
                f"{worst[0]} correlation {worst[1]:.3f}",
            )
    return None


def rejection_counts(rejections: list[RiskRejection]) -> dict[str, int]:
    counts: dict[str, int] = defaultdict(int)
    for rejection in rejections:
        counts[rejection.reason] += 1
    return dict(sorted(counts.items()))
