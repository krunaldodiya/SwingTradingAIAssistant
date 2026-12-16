"""Completed-close research decisions. No quotes, future fills or order submission."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from datetime import date
from math import isfinite
from statistics import pstdev
from typing import cast

from . import walkforward_eval as w

PROFILE = w.SCHEDULED_PROFILE
PROFILES = ("swing-growth-v3", "swing-growth-v4", "swing-growth-v5")
EXPERIMENTS = ("momentum", "steady", "dip", "breadth200", "defensive")
RULES = w.WALKFORWARD_PROFILES[PROFILE]


def validate(bars: Sequence[w.DailyBar]) -> None:
    previous = None
    for b in bars:
        if (
            (previous is not None and b.session <= previous)
            or not all(
                isfinite(x) and x > 0
                for x in (b.open, b.close, b.low, b.high, b.volume)
            )
            or not b.low <= min(b.open, b.close) <= max(b.open, b.close) <= b.high
        ):
            raise ValueError("inconsistent bar history")
        previous = b.session


def select(
    ranked: list[str], sectors: dict[str, str], held: set[str], eligible: set[str]
) -> list[str]:
    """Portfolio shortlist only. Unknown industries cannot establish headroom."""
    if any(not sectors.get(x) for x in held):
        return []
    counts = Counter(sectors[x] for x in held)
    chosen: list[str] = []
    for x in ranked:
        if len(held) + len(chosen) >= cast(int, RULES["max_slots"]):
            break
        group = sectors.get(x)
        if not group or x in held or x in chosen or x not in eligible:
            continue
        if counts[group] < cast(int, RULES["max_sector_positions"]):
            chosen.append(x)
            counts[group] += 1
    return chosen


def fill_exit(
    opening: float, high: float, low: float, stop: float, target: float
) -> float | None:
    if opening <= stop or opening >= target:
        return opening
    if low <= stop:
        return stop
    return target if high >= target else None


def metrics(curve: list[float], days: int) -> dict[str, float]:
    peak = curve[0]
    dd = 0.0
    for value in curve:
        peak = max(value, peak)
        dd = min(dd, value / peak - 1)
    ratio = curve[-1] / curve[0]
    return {
        "return": round(100 * (ratio - 1), 2),
        "cagr": round(100 * (ratio ** (365.25 / days) - 1), 2),
        "dd": round(dd * 100, 2),
    }


def _validated_profiles(profiles: tuple[str, ...] | None) -> tuple[str, ...]:
    active = PROFILES if profiles is None else profiles
    if not active or any(name not in PROFILES for name in active):
        raise ValueError("invalid strategy profiles")
    return active


def rankings(
    series: dict[str, w.SymbolSeries],
    cross: tuple[
        tuple[date, ...],
        dict[date, float],
        dict[date, float],
        dict[date, float],
        dict[date, float],
    ],
    position: int,
    members: Iterable[str],
    *,
    experiments: bool = False,
    profiles: tuple[str, ...] | None = None,
) -> dict[str, list[str]]:
    dates, b20, b60, p20, p50 = cross
    day = dates[position]
    active_profiles = _validated_profiles(profiles)
    scores: dict[str, list[tuple[float, float, str]]] = {
        p: [] for p in active_profiles + (EXPERIMENTS if experiments else ())
    }
    enabled: list[str] = []
    for name in active_profiles:
        cfg = w.WALKFORWARD_PROFILES[name]
        _, healthy = w.regime_for_bar(
            position,
            dates,
            p20,
            p50,
            b20.get(day),
            bull_trend_regime=bool(cfg["bull_trend_regime"]),
            bear_sitout_regime=bool(cfg.get("bear_sitout_regime")),
            bear_sitout_slope_regime=bool(cfg.get("bear_sitout_slope_regime")),
        )
        if healthy:
            enabled.append(name)
    strategy = cast(tuple[str, ...], RULES["strategies"])[0]
    for x in members:
        data = series[x]
        i = data.date_to_idx.get(day)
        if i is None or i < 119 or data.bars[i - 119].session != dates[position - 119]:
            continue
        if enabled and w.strategy_triggered(
            strategy, data, i, b20.get(day), b60.get(day), True
        ):
            ext, _ = w.tight_measures(strategy, data, i)
            rs = w.signal_rs_score(data, i, b20.get(day), b60.get(day))
            if ext is not None:
                for name in enabled:
                    scores[name].append((ext, -rs, x))
        if (
            not experiments
            or i < 120
            or data.bars[i - 120].session != dates[position - 120]
        ):
            continue
        _experimental_scores(scores, x, data, i)
    if experiments and PROFILE in scores and _broad_trend(series, day):
        scores["breadth200"] = scores[PROFILE]
        scores["defensive"] = scores[PROFILE]
    return {key: [row[2] for row in sorted(values)] for key, values in scores.items()}


def decision(
    ranked: list[str],
    sectors: dict[str, str],
    eligible: set[str],
    held: set[str] | None,
) -> dict[str, list[str]]:
    """Keep research screening distinct from an account-specific shortlist."""
    return {
        "signals": ranked,
        "research_watch": [x for x in ranked if x in eligible and sectors.get(x)],
        "shortlist": [] if held is None else select(ranked, sectors, held, eligible),
    }


def _experimental_scores(
    scores: dict[str, list[tuple[float, float, str]]],
    x: str,
    data: w.SymbolSeries,
    i: int,
) -> None:
    bars = data.bars
    close = bars[i].close
    trend = close / bars[i - 120].close - 1
    if (
        trend <= 0
        or close <= sum(b.close for b in bars[i - 99 : i + 1]) / 100
        or not w.passes_common_safety(bars, i)
    ):
        return
    scores["momentum"].append((-trend, 0, x))
    vol = pstdev([bars[j].close / bars[j - 1].close - 1 for j in range(i - 59, i + 1)])
    if vol > 0:
        scores["steady"].append((-trend / vol, 0, x))
    change = close / bars[i - 5].close - 1
    if change < 0:
        scores["dip"].append((change, 0, x))


def _broad_trend(series: dict[str, w.SymbolSeries], day: date) -> bool:
    above = total = 0
    for data in series.values():
        i = data.date_to_idx.get(day)
        if i is not None and (avg := data.sma200[i]) is not None:
            total += 1
            above += int(data.bars[i].close > avg)
    return above * 2 > total
