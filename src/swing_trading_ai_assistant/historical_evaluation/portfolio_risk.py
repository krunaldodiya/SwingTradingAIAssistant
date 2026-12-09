"""Deterministic portfolio-level risk policy shared by evaluator and reports."""

from __future__ import annotations

import csv
import io
import math
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Final

from ..market_data.historical_nifty_universe import read_historic_nifty_universe

DEFAULT_MAX_SECTOR_POSITIONS: Final = 2
DEFAULT_MAX_CORRELATION: Final = 0.85
DEFAULT_CORRELATION_LOOKBACK: Final = 60
DEFAULT_MAX_HEAT_PCT: Final = 20.0
MIN_CORRELATION_SESSIONS: Final = 20


@dataclass(frozen=True, slots=True)
class RiskPolicy:
    """Portfolio-level entry controls with explicit enable switches."""

    require_healthy_regime: bool = True
    allow_unfiltered: bool = False
    max_sector_positions: int | None = DEFAULT_MAX_SECTOR_POSITIONS
    max_correlation: float | None = DEFAULT_MAX_CORRELATION
    correlation_lookback: int = DEFAULT_CORRELATION_LOOKBACK
    max_heat_pct: float | None = DEFAULT_MAX_HEAT_PCT

    def __post_init__(self) -> None:
        if type(self.require_healthy_regime) is not bool:
            raise ValueError("require_healthy_regime must be boolean")
        if type(self.allow_unfiltered) is not bool:
            raise ValueError("allow_unfiltered must be boolean")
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


@dataclass(frozen=True, slots=True)
class RiskRejection:
    """One explicit reason why a candidate was not admitted."""

    reason: str
    detail: str

    @property
    def code(self) -> str:
        return self.reason


def load_sector_map(storage_root: Path) -> dict[str, str]:
    """Read symbol -> industry from retained official universe evidence."""
    try:
        universe = read_historic_nifty_universe(storage_root)
    except Exception:  # noqa: BLE001 - synthetic stores may omit the snapshot
        return {}
    sectors: dict[str, str] = {}
    for raw_csv in (universe.nifty200_source_csv, universe.nifty100_source_csv):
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
) -> RiskRejection | None:
    """Evaluate one candidate against the portfolio risk policy."""
    if (
        policy.require_healthy_regime
        and not policy.allow_unfiltered
        and regime_label != "HEALTHY_RECOVERY_THRUST"
    ):
        if regime_label == "EXTENDED_HIGH_BREADTH":
            return RiskRejection("REGIME_CAUTION", regime_label)
        return RiskRejection("REGIME_BLOCKED", regime_label)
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
        heat_after = (len(active_symbols) + 1) * risk_pct
        if heat_after > policy.max_heat_pct:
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
