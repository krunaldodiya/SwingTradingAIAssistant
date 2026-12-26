"""Zero-look-ahead, cost-aware walk-forward evaluator for swing research strategies."""

from __future__ import annotations

import argparse
import bisect
import csv
import json
import math
import random
import statistics
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Final, cast

import pyarrow.parquet as _pyarrow_parquet  # pyright: ignore[reportMissingImports]

from ..market_data.historical_nifty_universe import read_historic_nifty_universe
from .backtest_performance import compute_performance
from .membership import MembershipEvidence, load_membership_evidence
from .portfolio_risk import (
    DEFAULT_DD_THROTTLE_1_PCT,
    DEFAULT_DD_THROTTLE_2_PCT,
    DEFAULT_MAX_CORRELATION,
    DEFAULT_MAX_HEAT_PCT,
    DEFAULT_MAX_SECTOR_POSITIONS,
    EventBlackoutEvidence,
    RiskPolicy,
    RiskRejection,
    build_return_series,
    cap_cash_equity_risk,
    check_entry,
    deployed_notional_at_cost,
    load_event_blackout_evidence,
    load_sector_map,
    regime_risk_scale,
    rejection_counts,
    tight_base_eligible,
    trade_stop_pct,
)

WALKFORWARD_EVAL_SCHEMA: Final = "swing-walkforward-evaluation@v1"
DEFAULT_SPLIT_DATE: Final = date(2026, 7, 1)
DEFAULT_COST_BPS: Final = 25.0
DEFAULT_MAX_HOLD_SESSIONS: Final = 20
DEFAULT_TARGET_R: Final = 2.0
SCHEDULED_PROFILE: Final = "swing-growth-v3"
DEFAULT_MAX_STOP_ATR: Final = 2.5
_MAX_SINGLE_DAY_MOVE: Final = 0.35
_MIN_PRICE_INR: Final = 50.0
_MIN_MEDIAN_TURNOVER_INR: Final = 250_000_000.0
_PARQUET: Any = _pyarrow_parquet

STRATEGY_DESCRIPTIONS: Final[dict[str, str]] = {
    "legacy_21d_bos": (
        "Baseline 21-session high breakout with volume >=1.5x and body >=60%, "
        "no RS/breadth filter, structural low stop capped at 2.5x ATR20."
    ),
    "leadership_20d_bo": (
        "Fresh 20-session high breakout with dual RS20>0 & RS60>0 vs cohort median "
        "and close location value >=0.60, structural/2.5x-ATR stop."
    ),
    "leadership_20d_bo_filtered": (
        "Leadership 20D breakout gated by breadth regime (pct_above_sma50 < 55% "
        "and 5d delta pct_above_sma20 >= 0)."
    ),
    "leadership_20d_ext15": (
        "Leadership 20D breakout with dual RS20>0 & RS60>0, CLV >= 0.60, "
        "extension <= 1.5 ATR, and a healthy recovery-thrust breadth regime."
    ),
    "vcp_tight_20d": (
        "Leadership 20D extension <= 1.5 ATR breakout whose prior five-session "
        "average range is <= 0.90 ATR20, gated to healthy recovery-thrust breadth."
    ),
    "leadership_60d_ext15": (
        "Leadership 60D high breakout with dual RS20>0 & RS60>0, CLV >= 0.60, "
        "extension <= 1.5 ATR, and a healthy recovery-thrust breadth regime."
    ),
    "vcp_stage2_vol": (
        "Stage 2 trend-template VCP: leadership 20D breakout plus "
        "close>sma50>sma150>sma200 with rising sma200, 25%/75% of the 252-session "
        "range, and volume dry-up plus breakout surge; fail-closed below 252 bars."
    ),
    "leadership_20d_staged": (
        "Staged lifecycle variant: leadership 20D breakout becomes a watch candidate; "
        "entry only after a retest touch and close back above the broken high within "
        "10 sessions (confirmation-session safety/demand/regime predicates frozen in Plan 93)."
    ),
    "leadership_20d_bm20": (
        "Leadership 20D breakout (extension <= 1.5 ATR) gated by positive cohort "
        "20D median return (bm20 > 0) instead of the <55% breadth ceiling."
    ),
    "vcp_tight_bm20": (
        "Leadership 20D breakout (extension <= 1.5 ATR, 5D contraction <= 0.95 ATR20) "
        "gated by positive cohort 20D median return (bm20 > 0)."
    ),
    "vcp_near_high_20d": (
        "Leadership 20D breakout (extension <= 1.5 ATR, 5D contraction <= 0.85 ATR20) "
        "within 20% of the 252-session high; fail-closed below 252 bars."
    ),
    "pure_pa_smc_20d": (
        "Indicator-free pure PA/SMC 20D BOS breakout with dual RS20>0 & RS60>0, "
        "CLV >= 0.60, RVOL >= 1.2x, extension <= 2.0x 20D median candle range, "
        "intact demand-zone base, and 2.5x median-range bounded 10D swing-low stop."
    ),
    "pure_pa_smc_20d_pb": (
        "Indicator-free pure PA/SMC 20D BOS plus Stage-2 leader pullback reclaim "
        "(RS20+RS60 >= +15%, within 10% of 252D high, intact 20D demand floor, "
        "body >= 0.55, CLV >= 0.65, RVOL >= 1.2x)."
    ),
}

_PURE_PA_STRATEGIES: Final = frozenset({"pure_pa_smc_20d", "pure_pa_smc_20d_pb"})

_RANKING_KEYS: Final = ("rs_score", "fifo", "low_extension", "tight_contraction")
_TRAIL_MODES: Final = ("swing_hl", "low12", "low15", "low20")
_WALKFORWARD_PROFILES: Final[dict[str, dict[str, object]]] = {
    "default": {
        "target_r": DEFAULT_TARGET_R,
        "max_hold": DEFAULT_MAX_HOLD_SESSIONS,
        "trail_ema": None,
        "trail_mode": None,
        "strategies": None,
        "breakeven_at_r": None,
        "ranking": "rs_score",
        "max_slots": None,
        "risk_per_trade": 1.0,
        "max_sector_positions": DEFAULT_MAX_SECTOR_POSITIONS,
        "max_correlation": DEFAULT_MAX_CORRELATION,
        "max_heat_pct": DEFAULT_MAX_HEAT_PCT,
        "risk_scaling": "fixed",
        "dd_throttle_1": DEFAULT_DD_THROTTLE_1_PCT,
        "dd_throttle_2": DEFAULT_DD_THROTTLE_2_PCT,
        "bull_trend_regime": False,
        "allow_bull_trend": False,
        "enforce_cash_cap": False,
        "max_position_pct": None,
        "min_stop_pct": None,
    },
    "swing-growth": {
        "target_r": 0.0,
        "max_hold": 25,
        "trail_ema": None,
        "trail_mode": "swing_hl",
        "strategies": ("pure_pa_smc_20d",),
        "breakeven_at_r": None,
        "ranking": "low_extension",
        "max_slots": 6,
        "risk_per_trade": 2.0,
        "max_sector_positions": 3,
        "max_correlation": None,
        "max_heat_pct": 15.0,
        "risk_scaling": "fixed",
        "dd_throttle_1": DEFAULT_DD_THROTTLE_1_PCT,
        "dd_throttle_2": DEFAULT_DD_THROTTLE_2_PCT,
        "bull_trend_regime": True,
        "allow_bull_trend": True,
        "enforce_cash_cap": True,
        "max_position_pct": 25.0,
        "min_stop_pct": 1.0,
    },
    "swing-growth-dynamic": {
        "target_r": 0.0,
        "max_hold": 25,
        "trail_ema": None,
        "trail_mode": "swing_hl",
        "strategies": ("pure_pa_smc_20d",),
        "breakeven_at_r": None,
        "ranking": "low_extension",
        "max_slots": 6,
        "risk_per_trade": 2.0,
        "max_sector_positions": 3,
        "max_correlation": None,
        "max_heat_pct": 15.0,
        "risk_scaling": "dynamic",
        "dd_throttle_1": 10.0,
        "dd_throttle_2": 20.0,
        "bull_trend_regime": True,
        "allow_bull_trend": True,
        "enforce_cash_cap": True,
        "max_position_pct": 25.0,
        "min_stop_pct": 1.0,
    },
    "swing-growth-v2": {
        "target_r": 4.0,
        "max_hold": 35,
        "trail_ema": None,
        "trail_mode": "low20",
        "strategies": ("pure_pa_smc_20d",),
        "breakeven_at_r": None,
        "ranking": "low_extension",
        "max_slots": 8,
        "risk_per_trade": 1.5,
        "max_sector_positions": 3,
        "max_correlation": None,
        "max_heat_pct": 15.0,
        "risk_scaling": "fixed",
        "dd_throttle_1": DEFAULT_DD_THROTTLE_1_PCT,
        "dd_throttle_2": DEFAULT_DD_THROTTLE_2_PCT,
        "bull_trend_regime": True,
        "allow_bull_trend": True,
        "enforce_cash_cap": True,
        "max_position_pct": 20.0,
        "min_stop_pct": 1.0,
    },
    "swing-growth-v2-3r": {
        "target_r": 3.0,
        "max_hold": 35,
        "trail_ema": None,
        "trail_mode": "low20",
        "strategies": ("pure_pa_smc_20d",),
        "breakeven_at_r": None,
        "ranking": "low_extension",
        "max_slots": 8,
        "risk_per_trade": 1.5,
        "max_sector_positions": 3,
        "max_correlation": None,
        "max_heat_pct": 15.0,
        "risk_scaling": "fixed",
        "dd_throttle_1": DEFAULT_DD_THROTTLE_1_PCT,
        "dd_throttle_2": DEFAULT_DD_THROTTLE_2_PCT,
        "bull_trend_regime": True,
        "allow_bull_trend": True,
        "enforce_cash_cap": True,
        "max_position_pct": 20.0,
        "min_stop_pct": 1.0,
    },
    "swing-growth-v3": {
        "target_r": 3.0,
        "max_hold": 35,
        "trail_ema": None,
        "trail_mode": "low15",
        "strategies": ("pure_pa_smc_20d_pb",),
        "breakeven_at_r": None,
        "ranking": "low_extension",
        "max_slots": 8,
        "risk_per_trade": 1.5,
        "max_sector_positions": 3,
        "max_correlation": None,
        "max_heat_pct": 15.0,
        "risk_scaling": "fixed",
        "dd_throttle_1": DEFAULT_DD_THROTTLE_1_PCT,
        "dd_throttle_2": DEFAULT_DD_THROTTLE_2_PCT,
        "bull_trend_regime": True,
        "allow_bull_trend": True,
        "enforce_cash_cap": True,
        "max_position_pct": 20.0,
        "min_stop_pct": 1.0,
    },
    "swing-growth-v3-active": {
        "target_r": 3.0,
        "max_hold": 35,
        "trail_ema": None,
        "trail_mode": "low15",
        "strategies": ("pure_pa_smc_20d_pb",),
        "breakeven_at_r": None,
        "ranking": "low_extension",
        "max_slots": 12,
        "risk_per_trade": 1.25,
        "max_sector_positions": 4,
        "max_correlation": None,
        "max_heat_pct": 18.0,
        "risk_scaling": "fixed",
        "dd_throttle_1": DEFAULT_DD_THROTTLE_1_PCT,
        "dd_throttle_2": DEFAULT_DD_THROTTLE_2_PCT,
        "bull_trend_regime": True,
        "allow_bull_trend": True,
        "enforce_cash_cap": True,
        "max_position_pct": 15.0,
        "min_stop_pct": 1.0,
    },
    "swing-growth-v4": {
        "target_r": 3.0,
        "max_hold": 35,
        "trail_ema": None,
        "trail_mode": "low15",
        "strategies": ("pure_pa_smc_20d_pb",),
        "breakeven_at_r": None,
        "ranking": "low_extension",
        "max_slots": 8,
        "risk_per_trade": 1.5,
        "max_sector_positions": 3,
        "max_correlation": None,
        "max_heat_pct": 15.0,
        "risk_scaling": "fixed",
        "dd_throttle_1": DEFAULT_DD_THROTTLE_1_PCT,
        "dd_throttle_2": DEFAULT_DD_THROTTLE_2_PCT,
        "bull_trend_regime": True,
        "allow_bull_trend": True,
        "bear_sitout_regime": True,
        "enforce_cash_cap": True,
        "max_position_pct": 20.0,
        "min_stop_pct": 1.0,
    },
    "swing-growth-v5": {
        "target_r": 3.0,
        "max_hold": 35,
        "trail_ema": None,
        "trail_mode": "low15",
        "strategies": ("pure_pa_smc_20d_pb",),
        "breakeven_at_r": None,
        "ranking": "low_extension",
        "max_slots": 8,
        "risk_per_trade": 1.5,
        "max_sector_positions": 3,
        "max_correlation": None,
        "max_heat_pct": 15.0,
        "risk_scaling": "fixed",
        "dd_throttle_1": DEFAULT_DD_THROTTLE_1_PCT,
        "dd_throttle_2": DEFAULT_DD_THROTTLE_2_PCT,
        "bull_trend_regime": True,
        "allow_bull_trend": True,
        "bear_sitout_regime": True,
        "bear_sitout_slope_regime": True,
        "enforce_cash_cap": True,
        "max_position_pct": 20.0,
        "min_stop_pct": 1.0,
    },
}
_PROVIDER_IDS: Final = ("bharatstock", "nse-bhavcopy", "upstox")
_ADJUSTMENT_BASIS: Final = {
    "bharatstock": "PROVIDER_REPORTED",
    "nse-bhavcopy": "SPLIT_AND_BONUS_ADJUSTED",
    "upstox": "SPLIT_AND_BONUS_ADJUSTED",
}


@dataclass(frozen=True, slots=True)
class DailyBar:
    """Single adjusted daily OHLCV session for a symbol."""

    session: date
    open: float
    high: float
    low: float
    close: float
    volume: int


@dataclass(frozen=True, slots=True)
class IntradayBar:
    """One retained 1-minute bar used only to break daily ambiguity."""

    start: datetime
    open: float
    high: float
    low: float
    close: float


@dataclass(slots=True)
class IntrabarStats:
    """Audit counters for optional 1-minute tie-breaking."""

    ambiguous: int = 0
    resolved: int = 0
    conservative: int = 0


@dataclass(frozen=True, slots=True)
class SimulatedTrade:
    """One closed zero-look-ahead walk-forward simulation trade."""

    symbol: str
    signal_session: date
    entry_session: date
    exit_session: date
    entry_price: float
    stop_price: float
    target_price: float
    exit_price: float
    exit_reason: str
    gross_r: float
    net_r: float
    regime_label: str
    rs_score: float = 0.0
    resolution_source: str = "1D_CONSERVATIVE"
    exit_timestamp_ist: datetime | None = None
    extension_atr: float | None = None
    contraction_ratio_5d: float | None = None
    industry: str | None = None
    industry_rs_percentile: float | None = None


@dataclass(frozen=True, slots=True)
class SymbolSeries:
    """Aligned bar sequence and precomputed rolling arrays for one symbol."""

    bars: tuple[DailyBar, ...]
    date_to_idx: dict[date, int]
    atr20: tuple[float | None, ...]
    ret20: tuple[float | None, ...]
    ret60: tuple[float | None, ...]
    sma20: tuple[float | None, ...]
    sma50: tuple[float | None, ...]
    emas: dict[int, tuple[float | None, ...]]
    sma150: tuple[float | None, ...] = ()
    sma200: tuple[float | None, ...] = ()
    med_range20: tuple[float | None, ...] = ()


def _retrieved_at(pq_file: Path) -> str:
    try:
        metadata = cast(
            dict[bytes, bytes], _PARQUET.read_metadata(pq_file).metadata or {}
        )
    except (OSError, ValueError):
        return ""
    raw = metadata.get(b"retrieved_at")
    return "" if raw is None else raw.decode("ascii", errors="ignore")


def _parse_adjustment_factor(raw: object) -> float:
    if raw is None or isinstance(raw, bool):
        return 1.0
    try:
        value = float(str(raw))
    except ValueError:
        return 1.0
    return value if math.isfinite(value) and value > 0 else 1.0


def _read_parquet_rows(pq_file: Path) -> list[tuple[Any, ...]]:
    table: Any = _PARQUET.read_table(pq_file)
    syms = table["symbol"].to_pylist()
    isins = (
        table["isin"].to_pylist()
        if "isin" in table.column_names
        else [None] * len(syms)
    )
    sessions = table["session"].to_pylist()
    opens = table["open"].to_pylist()
    highs = table["high"].to_pylist()
    lows = table["low"].to_pylist()
    closes = table["close"].to_pylist()
    vols = table["volume"].to_pylist()
    factors = (
        table["source_adjustment_factor"].to_pylist()
        if "source_adjustment_factor" in table.column_names
        else [None] * len(syms)
    )
    return list(
        zip(
            syms,
            isins,
            sessions,
            opens,
            highs,
            lows,
            closes,
            vols,
            factors,
            strict=False,
        )
    )


def _load_adjusted_daily_bars(
    storage_root: Path,
    symbols: set[str] | None = None,
    *,
    provider: str = "bharatstock",
    expected_isins: dict[str, str] | None = None,
) -> dict[str, list[DailyBar]]:
    adjusted_dir = storage_root / "adjusted_daily" / f"provider={provider}"
    by_symbol: dict[str, dict[date, DailyBar]] = {}
    if not adjusted_dir.exists():
        return {}
    files = sorted(
        adjusted_dir.rglob("*.parquet"),
        key=lambda path: (_retrieved_at(path), str(path)),
    )
    for pq_file in files:
        try:
            rows = _read_parquet_rows(pq_file)
        except (OSError, ValueError):
            continue
        for sym, isin, sess, op, hi, lo, cl, vol, raw_factor in rows:
            if not isinstance(sym, str) or not isinstance(sess, date):
                continue
            if symbols is not None and sym not in symbols:
                continue
            if expected_isins is not None and (
                sym not in expected_isins or isin != expected_isins[sym]
            ):
                continue
            factor = _parse_adjustment_factor(raw_factor)
            # Newest-retrieved exact provider data wins for duplicate keys.
            by_symbol.setdefault(sym, {})[sess] = DailyBar(
                session=sess,
                open=float(op) * factor,
                high=float(hi) * factor,
                low=float(lo) * factor,
                close=float(cl) * factor,
                volume=int(round(int(vol) / factor)),
            )
    return {
        sym: [bars_map[d] for d in sorted(bars_map)]
        for sym, bars_map in sorted(by_symbol.items())
    }


_IST: Final = timezone(timedelta(hours=5, minutes=30))


def _symbol_isin_map(storage_root: Path, symbols: set[str]) -> dict[str, str]:
    try:
        legacy_universe = read_historic_nifty_universe(storage_root)
    except Exception:  # noqa: BLE001 - optional 1m coverage may be absent
        return {}
    mapping: dict[str, str] = {}
    for raw_csv in (
        legacy_universe.nifty50_source_csv,
        legacy_universe.nifty100_source_csv,
        legacy_universe.nifty200_source_csv,
    ):
        try:
            rows = csv.DictReader(raw_csv.decode("utf-8").splitlines())
            for row in rows:
                symbol = str(row.get("Symbol", "")).strip()
                isin = str(row.get("ISIN Code", "")).strip()
                if symbol in symbols and isin:
                    mapping.setdefault(symbol, isin)
        except (UnicodeError, csv.Error):
            continue
    return mapping


def load_retained_one_minute_bars(
    storage_root: Path,
    symbol: str,
    session: date,
    *,
    isin_by_symbol: dict[str, str],
) -> tuple[IntradayBar, ...] | None:
    """Read retained 1m bars for one symbol/session; None means unavailable."""
    isin = isin_by_symbol.get(symbol)
    if isin is None:
        return None
    path = (
        storage_root
        / "candles"
        / "provider=upstox"
        / "exchange=NSE"
        / "segment=NSE_EQ"
        / "instrument_type=EQ"
        / f"security_id={isin}"
        / "interval=1m"
        / f"year={session.year:04d}"
        / f"month={session.month:02d}"
        / "bars.parquet"
    )
    if not path.is_file():
        return None
    try:
        table: Any = _PARQUET.read_table(
            path, columns=["symbol", "ts", "open", "high", "low", "close"]
        )
        syms = table["symbol"].to_pylist()
        stamps = table["ts"].to_pylist()
        opens = table["open"].to_pylist()
        highs = table["high"].to_pylist()
        lows = table["low"].to_pylist()
        closes = table["close"].to_pylist()
    except (OSError, ValueError):
        return None
    bars: list[IntradayBar] = []
    for row_symbol, stamp, open_, high, low, close in zip(
        syms, stamps, opens, highs, lows, closes, strict=False
    ):
        if row_symbol != symbol or not isinstance(stamp, datetime):
            continue
        aware = stamp.astimezone(_IST) if stamp.tzinfo is not None else None
        if aware is None or aware.date() != session:
            continue
        bars.append(
            IntradayBar(
                start=aware,
                open=float(open_),
                high=float(high),
                low=float(low),
                close=float(close),
            )
        )
    if not bars:
        return None
    return tuple(sorted(bars, key=lambda bar: bar.start))


IntradayResolver = Callable[[str, date], Sequence[IntradayBar] | None]


def _rolling_sma(values: Sequence[float], window: int) -> tuple[float | None, ...]:
    out: list[float | None] = [None] * len(values)
    running = 0.0
    for idx, val in enumerate(values):
        running += val
        if idx >= window:
            running -= values[idx - window]
        if idx >= window - 1:
            out[idx] = running / window
    return tuple(out)


def _rolling_return(values: Sequence[float], lookback: int) -> tuple[float | None, ...]:
    out: list[float | None] = [None] * len(values)
    for idx in range(lookback, len(values)):
        prev = values[idx - lookback]
        if prev > 0:
            out[idx] = (values[idx] - prev) / prev * 100.0
    return tuple(out)


def _rolling_ema(values: Sequence[float], window: int) -> tuple[float | None, ...]:
    out: list[float | None] = [None] * len(values)
    if window <= 0 or len(values) < window:
        return tuple(out)
    multiplier = 2.0 / (window + 1.0)
    seed = sum(values[:window]) / window
    out[window - 1] = seed
    previous = seed
    for idx in range(window, len(values)):
        previous = (values[idx] - previous) * multiplier + previous
        out[idx] = previous
    return tuple(out)


def _rolling_atr20(bars: Sequence[DailyBar]) -> tuple[float | None, ...]:
    n = len(bars)
    out: list[float | None] = [None] * n
    trs: list[float] = [0.0] * n
    for idx in range(1, n):
        cur = bars[idx]
        prev_close = bars[idx - 1].close
        trs[idx] = max(
            cur.high - cur.low,
            abs(cur.high - prev_close),
            abs(cur.low - prev_close),
        )
    running = 0.0
    for idx in range(1, n):
        running += trs[idx]
        if idx > 20:
            running -= trs[idx - 20]
        if idx >= 20:
            out[idx] = running / 20.0
    return tuple(out)


def _rolling_median_range20(bars: Sequence[DailyBar]) -> tuple[float | None, ...]:
    """20-session median high-low candle range (pure price action volatility)."""
    n = len(bars)
    out: list[float | None] = [None] * n
    for idx in range(20, n):
        ranges = sorted(
            bars[pos].high - bars[pos].low for pos in range(idx - 19, idx + 1)
        )
        out[idx] = ranges[len(ranges) // 2]
    return tuple(out)


def _latest_confirmed_swing_low(
    bars: Sequence[DailyBar], *, start_idx: int, up_to_idx: int
) -> float | None:
    """Highest causal 1-left/1-right confirmed Higher Low at or before up_to_idx."""
    lo_bound = max(1, start_idx)
    hi_bound = min(len(bars) - 2, up_to_idx - 1)
    highest: float | None = None
    for p in range(lo_bound, hi_bound + 1):
        low = bars[p].low
        if low < bars[p - 1].low and low < bars[p + 1].low:
            highest = low if highest is None else max(highest, low)
    return highest


def prepare_symbol_series(
    bars: Sequence[DailyBar], *, ema_windows: Sequence[int] = ()
) -> SymbolSeries:
    closes = [bar.close for bar in bars]
    return SymbolSeries(
        bars=tuple(bars),
        date_to_idx={bar.session: idx for idx, bar in enumerate(bars)},
        atr20=_rolling_atr20(bars),
        ret20=_rolling_return(closes, 20),
        ret60=_rolling_return(closes, 60),
        sma20=_rolling_sma(closes, 20),
        sma50=_rolling_sma(closes, 50),
        sma150=_rolling_sma(closes, 150),
        sma200=_rolling_sma(closes, 200),
        med_range20=_rolling_median_range20(bars),
        emas={window: _rolling_ema(closes, window) for window in set(ema_windows)},
    )


def _median(values: Sequence[float]) -> float | None:
    if not values:
        return None
    s = sorted(values)
    return s[len(s) // 2]


def _aggregate_date_cross_section(
    session_date: date,
    series_map: dict[str, SymbolSeries],
) -> tuple[float | None, float | None, float | None, float | None]:
    r20s: list[float] = []
    r60s: list[float] = []
    above20: list[int] = []
    above50: list[int] = []
    for sym_series in series_map.values():
        idx = sym_series.date_to_idx.get(session_date)
        if idx is None:
            continue
        close = sym_series.bars[idx].close
        if (r20 := sym_series.ret20[idx]) is not None:
            r20s.append(r20)
        if (r60 := sym_series.ret60[idx]) is not None:
            r60s.append(r60)
        if (s20 := sym_series.sma20[idx]) is not None:
            above20.append(1 if close > s20 else 0)
        if (s50 := sym_series.sma50[idx]) is not None:
            above50.append(1 if close > s50 else 0)
    pct20 = (sum(above20) / len(above20) * 100.0) if above20 else None
    pct50 = (sum(above50) / len(above50) * 100.0) if above50 else None
    return _median(r20s), _median(r60s), pct20, pct50


def _compute_daily_cross_section(
    series_map: dict[str, SymbolSeries],
) -> tuple[
    tuple[date, ...],
    dict[date, float],
    dict[date, float],
    dict[date, float],
    dict[date, float],
]:
    all_dates = sorted(
        {bar.session for sym_series in series_map.values() for bar in sym_series.bars}
    )
    bm20_by_date: dict[date, float] = {}
    bm60_by_date: dict[date, float] = {}
    pct20_by_date: dict[date, float] = {}
    pct50_by_date: dict[date, float] = {}
    for session_date in all_dates:
        med20, med60, pct20, pct50 = _aggregate_date_cross_section(
            session_date, series_map
        )
        if med20 is not None:
            bm20_by_date[session_date] = med20
        if med60 is not None:
            bm60_by_date[session_date] = med60
        if pct20 is not None:
            pct20_by_date[session_date] = pct20
        if pct50 is not None:
            pct50_by_date[session_date] = pct50
    return (
        tuple(all_dates),
        bm20_by_date,
        bm60_by_date,
        pct20_by_date,
        pct50_by_date,
    )


def _passes_common_safety(bars: Sequence[DailyBar], idx: int) -> bool:
    if idx < 119 or idx >= len(bars):
        return False
    cur = bars[idx]
    if cur.close < _MIN_PRICE_INR:
        return False
    turnovers = [b.close * b.volume for b in bars[idx - 19 : idx + 1]]
    med_turnover = _median(turnovers)
    if med_turnover is None or med_turnover < _MIN_MEDIAN_TURNOVER_INR:
        return False
    for j in range(max(1, idx - 20), idx + 1):
        prev_c = bars[j - 1].close
        if prev_c <= 0 or abs(bars[j].close - prev_c) / prev_c > _MAX_SINGLE_DAY_MOVE:
            return False
    return True


def _legacy_21d_bos_signal(sym_series: SymbolSeries, idx: int) -> bool:
    bars = sym_series.bars
    if not _passes_common_safety(bars, idx) or idx < 21:
        return False
    prior_high = max(b.high for b in bars[idx - 20 : idx])
    cur = bars[idx]
    if not (cur.close > prior_high and bars[idx - 1].close <= prior_high):
        return False
    prior_vols = [b.volume for b in bars[idx - 20 : idx]]
    avg_vol = sum(prior_vols) / 20.0
    if avg_vol <= 0 or (cur.volume / avg_vol) < 1.5:
        return False
    rng = cur.high - cur.low
    return rng > 0 and (abs(cur.close - cur.open) / rng) >= 0.60


def _leadership_20d_signal(
    sym_series: SymbolSeries,
    idx: int,
    bm20: float | None,
    bm60: float | None,
) -> bool:
    bars = sym_series.bars
    if not _passes_common_safety(bars, idx) or bm20 is None or bm60 is None:
        return False
    cur = bars[idx]
    prior_high = max(b.high for b in bars[idx - 20 : idx])
    if not (cur.close > prior_high and bars[idx - 1].close <= prior_high):
        return False
    r20 = sym_series.ret20[idx]
    r60 = sym_series.ret60[idx]
    if r20 is None or r60 is None or r20 <= bm20 or r60 <= bm60:
        return False
    rng = cur.high - cur.low
    return rng > 0 and ((cur.close - cur.low) / rng) >= 0.60


def _breakout_extension_atr(
    sym_series: SymbolSeries, idx: int, *, horizon: int
) -> float | None:
    """Distance of the signal close above the prior horizon high in ATR20."""
    bars = sym_series.bars
    if idx < horizon:
        return None
    atr = sym_series.atr20[idx]
    if atr is None or atr <= 0:
        return None
    prior_high = max(b.high for b in bars[idx - horizon : idx])
    return (bars[idx].close - prior_high) / atr


def _contraction_ratio_5d(sym_series: SymbolSeries, idx: int) -> float | None:
    """Mean prior-five-session range divided by ATR20."""
    if idx < 6:
        return None
    atr = sym_series.atr20[idx]
    if atr is None or atr <= 0:
        return None
    prior_five = sym_series.bars[idx - 5 : idx]
    mean_range = sum(bar.high - bar.low for bar in prior_five) / 5.0
    return mean_range / atr


def _leadership_breakout_signal(
    sym_series: SymbolSeries,
    idx: int,
    bm20: float | None,
    bm60: float | None,
    *,
    horizon: int,
) -> bool:
    bars = sym_series.bars
    if not _passes_common_safety(bars, idx) or bm20 is None or bm60 is None:
        return False
    if idx < horizon:
        return False
    cur = bars[idx]
    prior_high = max(b.high for b in bars[idx - horizon : idx])
    if not (cur.close > prior_high and bars[idx - 1].close <= prior_high):
        return False
    r20 = sym_series.ret20[idx]
    r60 = sym_series.ret60[idx]
    if r20 is None or r60 is None or r20 <= bm20 or r60 <= bm60:
        return False
    rng = cur.high - cur.low
    if rng <= 0 or ((cur.close - cur.low) / rng) < 0.60:
        return False
    extension = _breakout_extension_atr(sym_series, idx, horizon=horizon)
    return extension is not None and extension <= 1.5


def _vcp_tight_20d_signal(
    sym_series: SymbolSeries,
    idx: int,
    bm20: float | None,
    bm60: float | None,
) -> bool:
    if not _leadership_breakout_signal(sym_series, idx, bm20, bm60, horizon=20):
        return False
    contraction = _contraction_ratio_5d(sym_series, idx)
    return contraction is not None and contraction <= 0.90


def _series_value(values: Sequence[float | None], idx: int) -> float | None:
    return values[idx] if 0 <= idx < len(values) else None


def _stage2_trend_ok(sym_series: SymbolSeries, idx: int) -> bool:
    bars = sym_series.bars
    sma50 = _series_value(sym_series.sma50, idx)
    sma150 = _series_value(sym_series.sma150, idx)
    sma200 = _series_value(sym_series.sma200, idx)
    sma200_prev = _series_value(sym_series.sma200, idx - 20)
    if sma50 is None or sma150 is None or sma200 is None or sma200_prev is None:
        return False
    close = bars[idx].close
    if not (close > sma50 > sma150 > sma200):
        return False
    if not sma200 > sma200_prev:
        return False
    window = bars[idx - 251 : idx + 1]
    if close < 1.25 * min(b.low for b in window):
        return False
    return close >= 0.75 * max(b.high for b in window)


def _stage2_warmup_increment(strategy_name: str, idx: int) -> int:
    return 1 if strategy_name == "vcp_stage2_vol" and idx < 251 else 0


def _stage2_insufficient_history(
    sym_series: SymbolSeries, idx: int, bm20: float | None, bm60: float | None
) -> bool:
    return idx < 251 and _vcp_tight_20d_signal(sym_series, idx, bm20, bm60)


def _vcp_tight_bm20_signal(
    sym_series: SymbolSeries,
    idx: int,
    bm20: float | None,
    bm60: float | None,
) -> bool:
    if bm20 is None or bm20 <= 0:
        return False
    if not _leadership_breakout_signal(sym_series, idx, bm20, bm60, horizon=20):
        return False
    contraction = _contraction_ratio_5d(sym_series, idx)
    return contraction is not None and contraction <= 0.95


def _vcp_near_high_20d_signal(
    sym_series: SymbolSeries,
    idx: int,
    bm20: float | None,
    bm60: float | None,
) -> bool:
    if idx < 251:
        return False
    if not _leadership_breakout_signal(sym_series, idx, bm20, bm60, horizon=20):
        return False
    contraction = _contraction_ratio_5d(sym_series, idx)
    if contraction is None or contraction > 0.85:
        return False
    high_252 = max(bar.high for bar in sym_series.bars[idx - 251 : idx + 1])
    return sym_series.bars[idx].close >= 0.80 * high_252


def _demand_zone_floor_ok(bars: Sequence[DailyBar], idx: int) -> bool:
    """True when close holds at or above the origin bearish candle or 5D base low."""
    origin_low = next(
        (
            bars[back].low
            for back in range(idx - 1, max(-1, idx - 6), -1)
            if bars[back].close < bars[back].open
        ),
        None,
    )
    if origin_low is None:
        origin_low = min(b.low for b in bars[max(0, idx - 5) : idx])
    return bars[idx].close >= origin_low


def _pure_pa_smc_20d_signal(
    sym_series: SymbolSeries,
    idx: int,
    bm20: float | None,
    bm60: float | None,
) -> bool:
    """Pure Price Action + SMC + Volume + RS 20D BOS breakout (zero technical indicators)."""
    bars = sym_series.bars
    if not _passes_common_safety(bars, idx) or bm20 is None or bm60 is None or idx < 61:
        return False
    cur = bars[idx]
    prior_high = max(b.high for b in bars[idx - 20 : idx])
    if not (cur.close > prior_high and bars[idx - 1].close <= prior_high):
        return False
    r20 = sym_series.ret20[idx]
    r60 = sym_series.ret60[idx]
    if r20 is None or r60 is None or r20 <= bm20 or r60 <= bm60:
        return False
    rng = cur.high - cur.low
    if rng <= 0 or ((cur.close - cur.low) / rng) < 0.60:
        return False
    avg_vol = sum(b.volume for b in bars[idx - 20 : idx]) / 20.0
    if avg_vol <= 0 or (cur.volume / avg_vol) < 1.20:
        return False
    med_rng = _series_value(sym_series.med_range20, idx)
    if med_rng is None or med_rng <= 0 or ((cur.close - prior_high) / med_rng) > 2.0:
        return False
    return _demand_zone_floor_ok(bars, idx)


def _stage2_leader_rs_and_high_ok(
    sym_series: SymbolSeries,
    idx: int,
    bm20: float,
    bm60: float,
) -> bool:
    """Return True when dual RS >= +15% and close is within 10% of 252-bar high."""
    r20 = sym_series.ret20[idx]
    r60 = sym_series.ret60[idx]
    if r20 is None or r60 is None or r20 <= bm20 or r60 <= bm60:
        return False
    if (r20 - bm20) + (r60 - bm60) < 15.0:
        return False
    high_252 = max(b.high for b in sym_series.bars[max(0, idx - 252) : idx + 1])
    return sym_series.bars[idx].close >= 0.90 * high_252


def _pullback_hl_structure_ok(bars: Sequence[DailyBar], idx: int) -> bool:
    """Return True when a recent 20D BOS sits in an intact HL pullback zone."""
    if max(b.high for b in bars[idx - 15 : idx - 2]) <= max(
        b.high for b in bars[idx - 35 : idx - 15]
    ):
        return False
    if min(b.low for b in bars[idx - 5 : idx]) < min(
        b.low for b in bars[idx - 20 : idx]
    ):
        return False
    return bars[idx].close <= max(b.high for b in bars[idx - 20 : idx])


def _stage2_leader_pullback_reclaim(
    sym_series: SymbolSeries,
    idx: int,
    bm20: float | None,
    bm60: float | None,
) -> bool:
    """Indicator-free Stage-2 leader HL pullback reclaim after a recent 20D BOS."""
    bars = sym_series.bars
    if not _passes_common_safety(bars, idx) or bm20 is None or bm60 is None:
        return False
    cur = bars[idx]
    rng = cur.high - cur.low
    if (
        rng <= 0
        or (cur.close - cur.open) / rng < 0.55
        or (cur.close - cur.low) / rng < 0.65
    ):
        return False
    if cur.close <= bars[idx - 1].high:
        return False
    if not _stage2_leader_rs_and_high_ok(sym_series, idx, bm20, bm60):
        return False
    if not _pullback_hl_structure_ok(bars, idx):
        return False
    avg_vol = sum(b.volume for b in bars[idx - 20 : idx]) / 20.0
    med_rng = _series_value(sym_series.med_range20, idx)
    if (
        avg_vol <= 0
        or (cur.volume / avg_vol) < 1.20
        or med_rng is None
        or med_rng <= 0
        or ((cur.close - bars[idx - 1].high) / med_rng) > 2.0
    ):
        return False
    return _demand_zone_floor_ok(bars, idx)


def _pure_pa_smc_20d_pb_signal(
    sym_series: SymbolSeries,
    idx: int,
    bm20: float | None,
    bm60: float | None,
) -> bool:
    """Combined pure PA/SMC 20D BOS and Stage-2 leader pullback reclaim detector."""
    return _pure_pa_smc_20d_signal(
        sym_series, idx, bm20, bm60
    ) or _stage2_leader_pullback_reclaim(sym_series, idx, bm20, bm60)


def _vcp_stage2_vol_signal(
    sym_series: SymbolSeries, idx: int, bm20: float | None, bm60: float | None
) -> bool:
    """Stage 2 trend + volume-confirmed VCP (Plan 93 §3.2; fail-closed history)."""
    if idx < 251:
        return False
    if not _leadership_breakout_signal(sym_series, idx, bm20, bm60, horizon=20):
        return False
    if not _stage2_trend_ok(sym_series, idx):
        return False
    bars = sym_series.bars
    prev50 = [b.volume for b in bars[idx - 50 : idx]]
    if len(prev50) < 50 or any(v <= 0 for v in prev50):
        return False
    vol_sma50_prev = sum(prev50) / 50.0
    if vol_sma50_prev <= 0:
        return False
    dry_up = sum(b.volume for b in bars[idx - 5 : idx]) / 5.0
    if not dry_up < vol_sma50_prev:
        return False
    return bars[idx].volume >= 1.25 * vol_sma50_prev


def _industry_percentiles(
    series_map: dict[str, SymbolSeries],
    sector_map: dict[str, str],
    session: date,
) -> dict[str, float | None]:
    """Point-in-time industry ret20 percentiles at session (date-aligned)."""
    groups: dict[str, list[float]] = {}
    for sym, series in series_map.items():
        industry = sector_map.get(sym)
        if industry is None:
            continue
        member_idx = series.date_to_idx.get(session)
        if member_idx is None:
            continue
        r20 = _series_value(series.ret20, member_idx)
        if r20 is None:
            continue
        groups.setdefault(industry, []).append(r20)
    means = {
        industry: sum(values) / len(values)
        for industry, values in groups.items()
        if values
    }
    if not means:
        return {}
    ordered = sorted(means.items(), key=lambda item: (-item[1], item[0]))
    count = len(ordered)
    percentiles: dict[str, float | None] = {}
    for rank, (industry, _value) in enumerate(ordered):
        percentiles[industry] = (
            100.0 if count == 1 else round(100.0 * (1.0 - rank / (count - 1)), 4)
        )
    return percentiles


def _regime_label_for_date(
    date_idx: int,
    all_dates: Sequence[date],
    pct20_by_date: dict[date, float],
    pct50_by_date: dict[date, float],
) -> tuple[str, bool]:
    d = all_dates[date_idx]
    pct50 = pct50_by_date.get(d)
    pct20 = pct20_by_date.get(d)
    pct20_prev = pct20_by_date.get(all_dates[date_idx - 5]) if date_idx >= 5 else None
    if pct50 is None or pct20 is None or pct20_prev is None:
        return "UNKNOWN", False
    d20 = pct20 - pct20_prev
    if pct50 < 55.0 and d20 >= 0.0:
        return "HEALTHY_RECOVERY_THRUST", True
    if pct50 >= 55.0 and d20 >= 0.0:
        return "EXTENDED_HIGH_BREADTH", False
    return "WEAK_OR_DETERIORATING", False


def _regime_for_bar(
    date_idx: int,
    all_dates: Sequence[date],
    pct20_by_date: dict[date, float],
    pct50_by_date: dict[date, float],
    bm20: float | None,
    *,
    bull_trend_regime: bool = False,
    bear_sitout_regime: bool = False,
    bear_sitout_slope_regime: bool = False,
) -> tuple[str, bool]:
    if bear_sitout_regime:
        pct50 = pct50_by_date.get(all_dates[date_idx])
        if pct50 is not None and pct50 < 50.0:
            sit_out = True
            if bear_sitout_slope_regime:
                if date_idx < 20:
                    sit_out = False
                else:
                    pct50_prev = pct50_by_date.get(all_dates[date_idx - 20])
                    if (
                        pct50_prev is None
                        or not math.isfinite(pct50_prev)
                        or pct50 >= pct50_prev
                    ):
                        sit_out = False
            if sit_out:
                return "WEAK_OR_DETERIORATING", False
    if bull_trend_regime:
        if bm20 is not None and bm20 > 0:
            return "BULL_TREND_POSITIVE", True
        return "WEAK_OR_DETERIORATING", False
    return _regime_label_for_date(date_idx, all_dates, pct20_by_date, pct50_by_date)


def _resolve_intrabar(
    bars: Sequence[IntradayBar], stop: float, target: float
) -> tuple[float, str, datetime] | None:
    for bar in bars:
        if bar.low <= stop:
            return stop, "STOP", bar.start
        if bar.high >= target:
            return target, "TARGET", bar.start
    return None


def _resolve_exit(  # noqa: C901 - explicit exit precedence
    symbol: str,
    bars: Sequence[DailyBar],
    entry_idx: int,
    entry: float,
    stop: float,
    target: float | None,
    max_hold: int,
    *,
    risk: float,
    signal_idx: int | None = None,
    trail_ema: Sequence[float | None] | None = None,
    trail_mode: str | None = None,
    intraday_resolver: IntradayResolver | None = None,
    intrabar_stats: IntrabarStats | None = None,
    breakeven_price: float | None = None,
    breakeven_arm_price: float | None = None,
) -> tuple[int, float, str, str, datetime | None] | None:
    """Resolve one trade's exit deterministically.

    Gap opens fill at the open on every holding session. Stop wins over target
    on an ambiguous daily bar unless retained 1m bars resolve the ordering.
    Trailing stops arm only after the bar has traded at +1R.
    """
    end_idx = min(len(bars) - 1, entry_idx + max_hold - 1)
    trail_armed = False
    trail_arm_price = entry + risk
    eff_stop = stop
    pivot_start = max(2, (signal_idx if signal_idx is not None else entry_idx - 1) - 10)
    for k in range(entry_idx, end_idx + 1):
        prev_c = bars[k - 1].close
        cur = bars[k]
        if prev_c <= 0 or abs(cur.close - prev_c) / prev_c > _MAX_SINGLE_DAY_MOVE:
            return None
        if cur.open <= eff_stop:
            return k, cur.open, "GAP_STOP", "1D_CONSERVATIVE", None
        if target is not None and cur.open >= target:
            return k, cur.open, "GAP_TARGET", "1D_CONSERVATIVE", None
        ambiguous = (
            target is not None
            and cur.low <= eff_stop
            and cur.high >= target
            and cur.open > eff_stop
            and cur.open < target
        )
        if ambiguous and intrabar_stats is not None:
            intrabar_stats.ambiguous += 1
        if ambiguous and intraday_resolver is not None and target is not None:
            minute_bars = intraday_resolver(symbol, cur.session)
            if minute_bars:
                resolved = _resolve_intrabar(minute_bars, eff_stop, target)
                if resolved is not None:
                    price, reason, stamp = resolved
                    if reason == "STOP" and eff_stop > stop:
                        reason = "BREAKEVEN_STOP"
                    if intrabar_stats is not None:
                        intrabar_stats.resolved += 1
                    return k, price, reason, "1M_INTRADAY", stamp
            if intrabar_stats is not None:
                intrabar_stats.conservative += 1
        if cur.low <= eff_stop:
            reason = "BREAKEVEN_STOP" if eff_stop > stop else "STOP"
            return k, eff_stop, reason, "1D_CONSERVATIVE", None
        if target is not None and cur.high >= target:
            return k, target, "TARGET", "1D_CONSERVATIVE", None
        if trail_mode is not None or trail_ema is not None:
            if not trail_armed and cur.high >= trail_arm_price:
                trail_armed = True
            if trail_armed and trail_mode is not None:
                if trail_mode == "swing_hl":
                    swing_low = _latest_confirmed_swing_low(
                        bars, start_idx=pivot_start, up_to_idx=k
                    )
                    if swing_low is not None and cur.close < swing_low:
                        return k, cur.close, "TRAIL_SWING_HL", "1D_CONSERVATIVE", None
                elif trail_mode in {"low12", "low15", "low20"}:
                    win = int(trail_mode[3:])
                    low_win = min(b.low for b in bars[max(0, k - win) : k])
                    if cur.close < low_win:
                        return (
                            k,
                            cur.close,
                            f"TRAIL_{trail_mode.upper()}",
                            "1D_CONSERVATIVE",
                            None,
                        )
            elif trail_armed and trail_ema is not None:
                ema_value = trail_ema[k] if k < len(trail_ema) else None
                if ema_value is not None and cur.close < ema_value:
                    return k, cur.close, "TRAIL_EMA_STOP", "1D_CONSERVATIVE", None
        if (
            breakeven_price is not None
            and breakeven_arm_price is not None
            and cur.high >= breakeven_arm_price
            and cur.low > eff_stop
        ):
            eff_stop = max(eff_stop, breakeven_price)
    return end_idx, bars[end_idx].close, "TIME_STOP", "1D_CONSERVATIVE", None


def simulate_trade(
    symbol: str,
    sym_series: SymbolSeries,
    signal_idx: int,
    *,
    regime_label: str,
    cost_bps: float,
    target_r: float,
    max_hold: int,
    trail_ema: int | None = None,
    trail_mode: str | None = None,
    use_candle_range_stop: bool = False,
    slippage_bps: float = 0.0,
    rs_score: float = 0.0,
    extension_atr: float | None = None,
    contraction_ratio_5d: float | None = None,
    breakeven_at_r: float | None = None,
    intraday_resolver: IntradayResolver | None = None,
    intrabar_stats: IntrabarStats | None = None,
) -> SimulatedTrade | None:
    bars = sym_series.bars
    vol_unit = (
        _series_value(sym_series.med_range20, signal_idx)
        if use_candle_range_stop
        else sym_series.atr20[signal_idx]
    )
    if vol_unit is None or vol_unit <= 0 or signal_idx + 1 >= len(bars):
        return None
    entry_idx = signal_idx + 1
    entry_bar = bars[entry_idx]
    entry_price = entry_bar.open
    if entry_price <= 0:
        return None
    structural_stop = min(b.low for b in bars[max(0, signal_idx - 9) : signal_idx + 1])
    range_cap_stop = entry_price - DEFAULT_MAX_STOP_ATR * vol_unit
    stop_price = max(structural_stop, range_cap_stop)
    risk = entry_price - stop_price
    if risk <= 0 or (risk / entry_price) > 0.15:
        return None
    target_price = entry_price + target_r * risk if target_r > 0 else None
    ema_series = (
        sym_series.emas.get(trail_ema)
        if trail_mode is None and trail_ema is not None
        else None
    )
    breakeven_price = (
        entry_price * (1.0 + (cost_bps + slippage_bps) / 10_000.0)
        if breakeven_at_r is not None
        else None
    )
    breakeven_arm_price = (
        entry_price + breakeven_at_r * risk if breakeven_at_r is not None else None
    )
    resolved = _resolve_exit(
        symbol,
        bars,
        entry_idx,
        entry_price,
        stop_price,
        target_price,
        max_hold,
        risk=risk,
        signal_idx=signal_idx,
        trail_ema=ema_series,
        trail_mode=trail_mode,
        intraday_resolver=intraday_resolver,
        intrabar_stats=intrabar_stats,
        breakeven_price=breakeven_price,
        breakeven_arm_price=breakeven_arm_price,
    )
    if resolved is None:
        return None
    exit_idx, exit_price, exit_reason, resolution_source, exit_timestamp = resolved
    gross_r = (exit_price - entry_price) / risk
    round_trip_cost = ((cost_bps + slippage_bps) / 10_000.0) * (
        (entry_price + exit_price) / 2.0
    )
    net_r = gross_r - (round_trip_cost / risk)
    return SimulatedTrade(
        symbol=symbol,
        signal_session=bars[signal_idx].session,
        entry_session=entry_bar.session,
        exit_session=bars[exit_idx].session,
        entry_price=round(entry_price, 2),
        stop_price=round(stop_price, 2),
        target_price=round(target_price, 2) if target_price is not None else 0.0,
        exit_price=round(exit_price, 2),
        exit_reason=exit_reason,
        gross_r=round(gross_r, 4),
        net_r=round(net_r, 4),
        regime_label=regime_label,
        rs_score=round(rs_score, 6),
        resolution_source=resolution_source,
        exit_timestamp_ist=exit_timestamp,
        extension_atr=extension_atr,
        contraction_ratio_5d=contraction_ratio_5d,
    )


def _window_exit_trades(
    trades: Sequence[SimulatedTrade],
    series_map: dict[str, SymbolSeries],
    *,
    end_date: date | None,
    cost_bps: float,
    slippage_bps: float,
) -> list[SimulatedTrade]:
    """Mark trades still open at the window end to the final available close."""
    if end_date is None:
        return list(trades)
    resolved: list[SimulatedTrade] = []
    total_cost_bps = cost_bps + slippage_bps
    for trade in trades:
        if trade.exit_session <= end_date:
            resolved.append(trade)
            continue
        series = series_map.get(trade.symbol)
        if series is None:
            resolved.append(trade)
            continue
        eligible = [bar for bar in series.bars if bar.session <= end_date]
        if not eligible:
            resolved.append(trade)
            continue
        last = eligible[-1]
        risk = trade.entry_price - trade.stop_price
        if risk <= 0 or last.close <= 0:
            resolved.append(trade)
            continue
        gross_r = (last.close - trade.entry_price) / risk
        round_trip_cost = (total_cost_bps / 10_000.0) * (
            (trade.entry_price + last.close) / 2.0
        )
        net_r = gross_r - (round_trip_cost / risk)
        resolved.append(
            replace(
                trade,
                exit_session=last.session,
                exit_price=round(last.close, 2),
                exit_reason="WINDOW_END",
                gross_r=round(gross_r, 4),
                net_r=round(net_r, 4),
                resolution_source="WINDOW_MARK_TO_MARKET",
                exit_timestamp_ist=None,
            )
        )
    return resolved


def _strategy_performance_contract(
    trades: Sequence[SimulatedTrade],
    *,
    provenance: Mapping[str, object] | None = None,
    rf_annual_pct: float = 6.5,
) -> dict[str, object]:
    """Build the canonical ``STRATEGY_TRADES_ONLY`` contract from closed R rows."""
    rows = [
        {
            "net_r": trade.net_r,
            "entry_session": trade.entry_session,
            "exit_session": trade.exit_session,
            "symbol": trade.symbol,
            "trade_id": f"{trade.symbol}:{trade.signal_session.isoformat()}",
        }
        for trade in trades
    ]
    base: dict[str, object] = {
        "engine": "walkforward_eval",
        "report_scope": "STRATEGY_TRADES_ONLY",
        "returns_basis": "net_r_after_embedded_round_trip_cost",
        "cost_arm": "EMBEDDED_IN_NET_R",
    }
    if provenance:
        base.update(provenance)
    rf_basis = "ZERO_RATE" if rf_annual_pct == 0 else "CONFIGURED_ASSUMPTION"
    return compute_performance(
        scope="STRATEGY_TRADES_ONLY",
        trades=rows,
        provenance=base,
        rf_annual_pct=rf_annual_pct,
        rf_basis=rf_basis,
    )


def summarize_trades(
    trades: Sequence[SimulatedTrade],
    *,
    provenance: Mapping[str, object] | None = None,
    rf_annual_pct: float = 6.5,
) -> dict[str, object]:
    if not trades:
        return {
            "trades": 0,
            "wins": 0,
            "losses": 0,
            "win_rate_pct": None,
            "avg_gross_r": None,
            "avg_net_r": None,
            "total_net_r": 0.0,
            "profit_factor": None,
            "max_drawdown_r": 0.0,
            "calmar": None,
            "expectancy_r": None,
            "payoff_ratio": None,
            "sqn": None,
            "legacy_calmar_note": (
                "legacy 'calmar' key is total net R / max drawdown in R; "
                "canonical net_r_to_max_drawdown_r is in performance_contract"
            ),
            "performance_contract": _strategy_performance_contract(
                trades, provenance=provenance, rf_annual_pct=rf_annual_pct
            ),
        }
    wins = sum(1 for t in trades if t.net_r > 0)
    losses = len(trades) - wins
    gross_sum = sum(t.gross_r for t in trades)
    net_sum = sum(t.net_r for t in trades)
    pos_r = sum(t.net_r for t in trades if t.net_r > 0)
    neg_r = abs(sum(t.net_r for t in trades if t.net_r <= 0))
    pf: float | None = round(pos_r / neg_r, 2) if neg_r > 0 else None

    equity = 0.0
    peak = 0.0
    max_dd = 0.0
    for trade in sorted(
        trades, key=lambda t: (t.exit_session, t.signal_session, t.symbol)
    ):
        equity += trade.net_r
        peak = max(peak, equity)
        max_dd = max(max_dd, peak - equity)
    calmar = round(net_sum / max_dd, 2) if max_dd > 0 else None

    return {
        "trades": len(trades),
        "wins": wins,
        "losses": losses,
        "win_rate_pct": round(wins / len(trades) * 100.0, 2),
        "avg_gross_r": round(gross_sum / len(trades), 4),
        "avg_net_r": round(net_sum / len(trades), 4),
        "total_net_r": round(net_sum, 2),
        "profit_factor": pf,
        "max_drawdown_r": round(-max_dd, 2),
        "calmar": calmar,
        **_r_metrics([t.net_r for t in trades]),
        "legacy_calmar_note": (
            "legacy 'calmar' key is total net R / max drawdown in R; "
            "canonical net_r_to_max_drawdown_r is in performance_contract"
        ),
        "performance_contract": _strategy_performance_contract(
            trades, provenance=provenance, rf_annual_pct=rf_annual_pct
        ),
    }


def _validate_portfolio_inputs(
    max_slots: int, risk_per_trade_pct: float, ranking_key: str
) -> None:
    if max_slots < 1:
        raise ValueError("max_slots must be positive")
    if math.isnan(risk_per_trade_pct) or not 0 < risk_per_trade_pct <= 100:
        raise ValueError("risk_per_trade_pct must be in (0, 100]")
    if ranking_key not in _RANKING_KEYS:
        raise ValueError(f"unsupported ranking key: {ranking_key}")


def _order_portfolio_trades(
    trades: Sequence[SimulatedTrade], ranking_key: str
) -> list[SimulatedTrade]:
    if ranking_key == "rs_score":
        return sorted(trades, key=lambda t: (t.entry_session, -t.rs_score, t.symbol))
    if ranking_key == "low_extension":
        return sorted(
            trades,
            key=lambda t: (
                t.entry_session,
                t.extension_atr is None,
                t.extension_atr if t.extension_atr is not None else 0.0,
                -t.rs_score,
                t.symbol,
            ),
        )
    if ranking_key == "tight_contraction":
        return sorted(
            trades,
            key=lambda t: (
                t.entry_session,
                t.contraction_ratio_5d is None,
                t.contraction_ratio_5d if t.contraction_ratio_5d is not None else 0.0,
                -t.rs_score,
                t.symbol,
            ),
        )
    return sorted(trades, key=lambda t: (t.entry_session, t.symbol))


def _retained_pct(count: int, previous: int) -> float | None:
    return round(count / previous * 100.0, 2) if previous > 0 else None


def _empty_mtm_block(status: str, rf_annual_pct: float) -> dict[str, object]:
    return {
        "status": status,
        "points": 0,
        "sharpe": None,
        "sortino": None,
        "calmar": None,
        "ulcer_index": None,
        "cagr_pct": None,
        "max_drawdown_mtm_pct": None,
        "avg_capital_deployed_pct": None,
        "rf_annual_pct": rf_annual_pct,
        "rf_basis_label": (
            "ZERO_RATE" if rf_annual_pct == 0 else "CONFIGURED_ASSUMPTION_UNSOURCED"
        ),
        "throttle_basis": None,
        "legacy_convention": (
            "legacy_curve_metrics: population stdev; scalar rf_annual_pct; "
            "252-session CAGR; preserves prior field names/values"
        ),
    }


def _iid_trade_dd_p95(
    fractions: Sequence[float], rng: random.Random, runs: int
) -> float | None:
    events = [f for f in fractions if math.isfinite(f)]
    if len(events) < 20:
        return None
    dds: list[float] = []
    for _ in range(runs):
        shuffled = list(events)
        rng.shuffle(shuffled)
        equity = 1.0
        peak = 1.0
        max_dd = 0.0
        for fraction in shuffled:
            equity += fraction
            peak = max(peak, equity)
            max_dd = max(max_dd, (peak - equity) / peak if peak > 0 else 0.0)
        dds.append(-max_dd * 100.0)
    return round(_percentile(sorted(dds), 0.95), 2)


def _r_metrics(net_rs: Sequence[float]) -> dict[str, object]:
    if not net_rs:
        return {"expectancy_r": None, "payoff_ratio": None, "sqn": None}
    mean_r = statistics.fmean(net_rs)
    wins = [r for r in net_rs if r > 0]
    losses = [r for r in net_rs if r < 0]
    payoff = (
        statistics.fmean(wins) / abs(statistics.fmean(losses))
        if wins and losses
        else None
    )
    sqn: float | None = None
    if len(net_rs) >= 2:
        sd = statistics.pstdev(net_rs)
        if sd > 0:
            sqn = round(math.sqrt(min(len(net_rs), 100)) * mean_r / sd, 4)
    return {
        "expectancy_r": round(mean_r, 4),
        "payoff_ratio": round(payoff, 4) if payoff is not None else None,
        "sqn": sqn,
    }


def _over_filtered_low_n(signal_dates: Sequence[date], threshold: int) -> bool:
    """True when trade frequency is statistically starved (rolling-12m rule)."""
    if not signal_dates:
        return True
    dates = sorted(signal_dates)
    span_days = (dates[-1] - dates[0]).days
    if span_days < 365:
        # No rolling 365-day window fits inside the span: not assessable
        # as starved (annualised rates over tiny spans are meaningless).
        return False
    min_count = len(dates)
    j = 0
    for i, start in enumerate(dates):
        if (dates[-1] - start).days < 365:
            break
        end = start + timedelta(days=365)
        while j < len(dates) and dates[j] < end:
            j += 1
        min_count = min(min_count, j - i)
    return min_count < threshold


def _percentile(sorted_values: Sequence[float], q: float) -> float:
    if not sorted_values:
        return 0.0
    pos = q * (len(sorted_values) - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return sorted_values[lo]
    frac = pos - lo
    return sorted_values[lo] * (1.0 - frac) + sorted_values[hi] * frac


def _path_max_dd(returns: Sequence[float]) -> float:
    equity = 1.0
    peak = 1.0
    max_dd = 0.0
    for r in returns:
        equity *= 1.0 + r
        peak = max(peak, equity)
        if peak > 0:
            max_dd = max(max_dd, (peak - equity) / peak)
    return max_dd


def _monte_carlo_block(
    curve: Sequence[float],
    taken_net_r: Sequence[float],
    *,
    capital_inr: float,
    runs: int,
    seed: int,
    taken_pnl_fractions: Sequence[float] | None = None,
) -> dict[str, object]:
    """Seeded monthly-block bootstrap over daily MTM returns (+ labelled IID)."""
    if runs <= 0:
        return {"status": "NOT_RUN"}
    returns = [
        curve[i] / curve[i - 1] - 1.0 for i in range(1, len(curve)) if curve[i - 1] > 0
    ]
    if len(returns) < 42 or len(taken_net_r) < 20:
        return {"status": "INSUFFICIENT_HISTORY"}
    rng = random.Random(seed)  # noqa: S311 - seeded Monte Carlo bootstrap, not cryptographic
    block = 21
    dds: list[float] = []
    for _ in range(runs):
        path: list[float] = []
        while len(path) < len(returns):
            start = rng.randrange(0, len(returns) - block + 1)
            path.extend(returns[start : start + block])
        dds.append(-_path_max_dd(path[: len(returns)]) * 100.0)
    ordered = sorted(dds)
    p50 = _percentile(ordered, 0.50)
    p95 = _percentile(ordered, 0.95)
    p99 = _percentile(ordered, 0.99)
    iid_p95 = _iid_trade_dd_p95(taken_pnl_fractions or (), rng, runs)
    iid_block: dict[str, object] = (
        {"status": "OK", "dd_p95_pct": iid_p95}
        if iid_p95 is not None
        else {"status": "UNAVAILABLE"}
    )
    return {
        "status": "OK",
        "runs": runs,
        "seed": seed,
        "mc_block_dd_p50_pct": round(p50, 2),
        "mc_block_dd_p95_pct": round(p95, 2),
        "mc_block_dd_p99_pct": round(p99, 2),
        "mc_block_dd_p95_inr": round(capital_inr * abs(p95) / 100.0, 2),
        "prob_dd_exceeds_20pct": round(sum(1 for d in dds if d < -20.0) / len(dds), 4)
        if dds
        else None,
        "iid_lower_bound": iid_block,
    }


def _curve_metrics(
    curve: Sequence[tuple[date, float]],
    deployed_pcts: Sequence[float],
    *,
    rf_annual_pct: float,
) -> dict[str, object]:
    if len(curve) < 2:
        return {"status": "UNAVAILABLE"}
    equities = [eq for _, eq in curve]
    if any(not math.isfinite(eq) for eq in equities):
        return {"status": "UNAVAILABLE"}
    returns = [
        equities[i] / equities[i - 1] - 1.0
        for i in range(1, len(equities))
        if equities[i - 1] > 0
    ]
    if len(returns) < 2:
        return {"status": "UNAVAILABLE"}
    rf_daily = (1.0 + rf_annual_pct / 100.0) ** (1.0 / 252.0) - 1.0
    excess = [r - rf_daily for r in returns]
    sd = statistics.pstdev(excess)
    sharpe = (
        round(statistics.fmean(excess) / sd * math.sqrt(252.0), 4) if sd > 0 else None
    )
    downside = statistics.pstdev([min(0.0, x) for x in excess])
    sortino = (
        round(statistics.fmean(excess) / downside * math.sqrt(252.0), 4)
        if downside > 0
        else None
    )
    peak = equities[0]
    max_dd = 0.0
    ulcer_sum = 0.0
    for eq in equities:
        peak = max(peak, eq)
        dd = (peak - eq) / peak if peak > 0 else 0.0
        max_dd = max(max_dd, dd)
        ulcer_sum += (dd * 100.0) ** 2
    ulcer = round(math.sqrt(ulcer_sum / len(equities)), 4)
    years = (len(equities) - 1) / 252.0
    cagr: float | None = None
    if years > 0 and equities[0] > 0 and equities[-1] > 0:
        cagr = round(((equities[-1] / equities[0]) ** (1.0 / years) - 1.0) * 100.0, 2)
    calmar = (
        round((cagr / 100.0) / max_dd, 4) if cagr is not None and max_dd > 0 else None
    )
    return {
        "status": "OK",
        "points": len(curve),
        "sharpe": sharpe,
        "sortino": sortino,
        "calmar": calmar,
        "ulcer_index": ulcer,
        "cagr_pct": cagr,
        "max_drawdown_mtm_pct": round(-max_dd * 100.0, 2),
        "avg_capital_deployed_pct": (
            round(statistics.fmean(deployed_pcts), 2) if deployed_pcts else None
        ),
        "rf_annual_pct": rf_annual_pct,
        "rf_basis_label": (
            "ZERO_RATE" if rf_annual_pct == 0 else "CONFIGURED_ASSUMPTION_UNSOURCED"
        ),
        "legacy_convention": (
            "legacy_curve_metrics: population stdev; scalar rf_annual_pct; "
            "252-session CAGR; preserves prior field names/values"
        ),
    }


def _close_lookup(
    closes_by_symbol: dict[str, dict[date, float]] | None,
) -> Callable[[str, date, bool], float | None]:
    """Return a causal (symbol, bound, strict_before) -> close lookup."""
    close_dates: dict[str, list[date]] = {
        sym: sorted(days) for sym, days in (closes_by_symbol or {}).items()
    }

    def lookup(sym: str, bound: date, strict_before: bool) -> float | None:
        if not closes_by_symbol:
            return None
        days = close_dates.get(sym, [])
        if strict_before:
            idx = bisect.bisect_left(days, bound) - 1
        else:
            idx = bisect.bisect_right(days, bound) - 1
        if idx < 0:
            return None
        value = closes_by_symbol[sym][days[idx]]
        return value if math.isfinite(value) else None

    return lookup


def _mtm_value(
    active: Sequence[tuple[SimulatedTrade, float, float]],
    equity: float,
    close_on: Callable[[str, date, bool], float | None],
    bound: date,
    *,
    strict_before: bool,
) -> float:
    total = equity
    for position, entry_equity, scaled in active:
        close = close_on(position.symbol, bound, strict_before)
        if close is None:
            close = position.entry_price
        risk_ps = position.entry_price - position.stop_price
        if risk_ps <= 0:
            continue
        total += entry_equity * scaled * ((close - position.entry_price) / risk_ps)
    return total


def _curve_point(
    day: date,
    active: Sequence[tuple[SimulatedTrade, float, float]],
    equity: float,
    close_on: Callable[[str, date, bool], float | None],
) -> tuple[float, float]:
    """(MTM at today's close, deployed % of MTM) for still-open positions."""
    mtm_close = _mtm_value(active, equity, close_on, day, strict_before=False)
    deployed = 0.0
    for position, entry_equity, scaled in active:
        close = close_on(position.symbol, day, False) or position.entry_price
        risk_ps = position.entry_price - position.stop_price
        if risk_ps > 0:
            deployed += entry_equity * scaled * (close / risk_ps)
    deployed_pct = deployed / mtm_close * 100.0 if mtm_close > 0 else 0.0
    return mtm_close, deployed_pct


def _admit_candidate(
    candidate: SimulatedTrade,
    *,
    day: date,
    active_symbols: list[str],
    sectors: dict[str, str] | None,
    returns: dict[str, dict[date, float]] | None,
    effective_pct: float,
    policy: RiskPolicy | None,
    event_evidence: EventBlackoutEvidence | None,
    max_slots: int,
    active_heat_pct: float | None = None,
) -> tuple[str, RiskRejection | None]:
    """Return (outcome, rejection): outcome is 'admitted', 'rejected', or 'skipped'."""
    if policy is not None:
        rejection = check_entry(
            symbol=candidate.symbol,
            regime_label=candidate.regime_label,
            entry_session=day,
            active_symbols=active_symbols,
            sectors=sectors or {},
            returns=returns or {},
            risk_pct=effective_pct,
            policy=policy,
            event_evidence=event_evidence,
            extension_atr=candidate.extension_atr,
            contraction_ratio_5d=candidate.contraction_ratio_5d,
            active_heat_pct=active_heat_pct,
            stop_pct=trade_stop_pct(candidate.entry_price, candidate.stop_price),
        )
        if rejection is not None:
            return "rejected", rejection
    if len(active_symbols) >= max_slots:
        return "skipped", None
    return "admitted", None


def _dd_scale_value(
    dynamic: bool, policy: RiskPolicy | None, current: float, peak_ref: float
) -> float:
    if (
        not dynamic
        or policy is None
        or peak_ref <= 0
        or not math.isfinite(current)
        or not math.isfinite(peak_ref)
    ):
        return 1.0
    dd_pct = (peak_ref - current) / peak_ref * 100.0
    if dd_pct >= policy.dd_throttle_2_pct:
        return 0.25
    if dd_pct >= policy.dd_throttle_1_pct:
        return 0.5
    return 1.0


def _entry_context(
    *,
    mtm_mode: bool,
    active: Sequence[tuple[SimulatedTrade, float, float]],
    equity: float,
    peak: float,
    peak_mtm: float,
    close_on: Callable[[str, date, bool], float | None],
    day: date,
    dynamic: bool,
    policy: RiskPolicy | None,
) -> tuple[float, float]:
    """(entry_base_equity, dd_scale) causal at today's open."""
    if mtm_mode:
        mtm_prev = _mtm_value(active, equity, close_on, day, strict_before=True)
        return mtm_prev, _dd_scale_value(dynamic, policy, mtm_prev, peak_mtm)
    return equity, _dd_scale_value(dynamic, policy, equity, peak)


def _release_positions(
    active: list[tuple[SimulatedTrade, float, float]],
    *,
    equity: float,
    peak: float,
    max_drawdown: float,
    exited_before: date,
    inclusive: bool,
    pnl_fractions: list[float],
    released_ledger: list[tuple[SimulatedTrade, float, float]] | None = None,
) -> tuple[list[tuple[SimulatedTrade, float, float]], float, float, float]:
    still_open: list[tuple[SimulatedTrade, float, float]] = []
    for position, entry_equity, scaled in active:
        exited = (
            position.exit_session <= exited_before
            if inclusive
            else position.exit_session < exited_before
        )
        if exited:
            pnl = entry_equity * scaled * position.net_r
            equity += pnl
            pnl_fractions.append(pnl)
            if released_ledger is not None:
                released_ledger.append((position, entry_equity, scaled))
            peak = max(peak, equity)
            max_drawdown = max(
                max_drawdown, (peak - equity) / peak if peak > 0 else 0.0
            )
        else:
            still_open.append((position, entry_equity, scaled))
    return still_open, equity, peak, max_drawdown


def _reporting_account_point(
    day: date,
    active: Sequence[tuple[SimulatedTrade, float, float]],
    equity: float,
    closes_by_symbol: Mapping[str, Mapping[date, float]] | None,
) -> tuple[date, float, float, float] | None:
    """Exact verified-close account point or None when any held mark is missing."""
    invested = 0.0
    unrealized = 0.0
    for position, entry_equity, scaled in active:
        risk_ps = position.entry_price - position.stop_price
        if risk_ps <= 0:
            continue
        symbol_closes = (
            closes_by_symbol.get(position.symbol)
            if closes_by_symbol is not None
            else None
        )
        close = symbol_closes.get(day) if symbol_closes is not None else None
        if close is None or not math.isfinite(close) or close <= 0:
            return None
        invested += entry_equity * scaled * (close / risk_ps)
        unrealized += entry_equity * scaled * ((close - position.entry_price) / risk_ps)
    nav = equity + unrealized
    if not math.isfinite(nav) or not math.isfinite(invested):
        return None
    return (day, nav, invested, nav - invested)


def _append_curve_point(
    day: date,
    active: Sequence[tuple[SimulatedTrade, float, float]],
    equity: float,
    close_on: Callable[[str, date, bool], float | None],
    curve: list[tuple[date, float]],
    deployed_pcts: list[float],
    peak_mtm: float,
) -> float:
    mtm_close, deployed_pct = _curve_point(day, active, equity, close_on)
    curve.append((day, mtm_close))
    deployed_pcts.append(deployed_pct)
    return max(peak_mtm, mtm_close)


def _run_portfolio_days(
    entries_by_day: dict[date, list[SimulatedTrade]],
    all_days: Sequence[date],
    *,
    max_slots: int,
    risk_pct: float,
    policy: RiskPolicy | None,
    sectors: dict[str, str] | None,
    returns: dict[str, dict[date, float]] | None,
    event_evidence: EventBlackoutEvidence | None,
    closes_by_symbol: dict[str, dict[date, float]] | None = None,
    all_sessions: Sequence[date] | None = None,
) -> tuple[
    float,
    float,
    list[SimulatedTrade],
    int,
    int,
    list[RiskRejection],
    list[tuple[date, float]],
    list[float],
    list[float],
    dict[str, int],
    list[tuple[SimulatedTrade, float, float]],
    list[tuple[date, float, float, float]],
    int,
]:
    dynamic = policy is not None and policy.risk_scaling == "dynamic"
    reporting_enabled = closes_by_symbol is not None and all_sessions is not None
    mtm_mode = dynamic and reporting_enabled
    close_on = _close_lookup(closes_by_symbol)
    equity = 1.0
    peak = 1.0
    max_drawdown = 0.0
    peak_mtm = 1.0
    active: list[tuple[SimulatedTrade, float, float]] = []
    taken: list[SimulatedTrade] = []
    pnl_fractions: list[float] = []
    released_ledger: list[tuple[SimulatedTrade, float, float]] = []
    reporting_rows: list[tuple[date, float, float, float]] = []
    missing_mark_sessions = 0
    max_concurrent = 0
    skipped = 0
    rejections: list[RiskRejection] = []
    funnel_considered = 0
    funnel_after_policy = 0
    curve: list[tuple[date, float]] = []
    deployed_pcts: list[float] = []
    days_iter: Sequence[date] = all_sessions if all_sessions is not None else all_days
    for day in days_iter:
        active, equity, peak, max_drawdown = _release_positions(
            active,
            equity=equity,
            peak=peak,
            max_drawdown=max_drawdown,
            exited_before=day,
            inclusive=False,
            pnl_fractions=pnl_fractions,
            released_ledger=released_ledger,
        )
        entry_base, dd_scale = _entry_context(
            mtm_mode=mtm_mode,
            active=active,
            equity=equity,
            peak=peak,
            peak_mtm=peak_mtm,
            close_on=close_on,
            day=day,
            dynamic=dynamic,
            policy=policy,
        )
        for candidate in entries_by_day.get(day, []):
            funnel_considered += 1
            tight = tight_base_eligible(
                candidate.extension_atr, candidate.contraction_ratio_5d
            )
            regime_scale = (
                regime_risk_scale(
                    policy, candidate.regime_label, tight_base_eligible=tight
                )
                if policy is not None and dynamic
                else 1.0
            )
            effective_pct = risk_pct * regime_scale * dd_scale
            active_heat = sum(pos_frac * 100.0 for _, _, pos_frac in active)
            outcome, rejection = _admit_candidate(
                candidate,
                day=day,
                active_symbols=[p.symbol for p, _, _ in active],
                sectors=sectors,
                returns=returns,
                effective_pct=effective_pct,
                policy=policy,
                event_evidence=event_evidence,
                max_slots=max_slots,
                active_heat_pct=active_heat,
            )
            if rejection is not None:
                rejections.append(rejection)
                continue
            if outcome == "skipped":
                funnel_after_policy += 1
                skipped += 1
                continue
            actual_risk_frac = effective_pct / 100.0
            if policy is not None and (
                policy.enforce_cash_cap or policy.max_position_pct is not None
            ):
                active_cost = sum(
                    deployed_notional_at_cost(eb, rf, p.entry_price, p.stop_price)
                    for p, eb, rf in active
                )
                actual_risk_frac, _, cash_reason = cap_cash_equity_risk(
                    entry_base=entry_base,
                    equity=equity,
                    desired_risk_frac=actual_risk_frac,
                    entry_price=candidate.entry_price,
                    stop_price=candidate.stop_price,
                    active_deployed_cost=active_cost,
                    enforce_cash_cap=policy.enforce_cash_cap,
                    max_position_pct=policy.max_position_pct,
                )
                if cash_reason is not None:
                    rejections.append(RiskRejection(cash_reason, candidate.symbol))
                    continue
            funnel_after_policy += 1
            active.append((candidate, entry_base, actual_risk_frac))
            taken.append(candidate)
            max_concurrent = max(max_concurrent, len(active))
        active, equity, peak, max_drawdown = _release_positions(
            active,
            equity=equity,
            peak=peak,
            max_drawdown=max_drawdown,
            exited_before=day,
            inclusive=True,
            pnl_fractions=pnl_fractions,
            released_ledger=released_ledger,
        )
        if reporting_enabled:
            reporting_point = _reporting_account_point(
                day, active, equity, closes_by_symbol
            )
            if reporting_point is None:
                missing_mark_sessions += 1
            else:
                reporting_rows.append(reporting_point)
        if mtm_mode:
            peak_mtm = _append_curve_point(
                day, active, equity, close_on, curve, deployed_pcts, peak_mtm
            )
    funnel_counts = {
        "portfolio_considered": funnel_considered,
        "after_risk_policy": funnel_after_policy,
    }
    return (
        equity,
        max_drawdown,
        taken,
        max_concurrent,
        skipped,
        rejections,
        curve,
        deployed_pcts,
        pnl_fractions,
        funnel_counts,
        released_ledger,
        reporting_rows,
        missing_mark_sessions,
    )


def _funnel_block(
    *,
    considered: int,
    after_policy: int,
    taken: Sequence[SimulatedTrade],
    skipped: int,
    rejections: Sequence[RiskRejection],
    trades_per_year: float | None,
    signal_dates: Sequence[date],
    min_warn: int,
    window_years: float | None,
) -> dict[str, object]:
    stages = [
        {
            "stage": "portfolio_considered",
            "count": considered,
            "retained_pct": 100.0 if considered > 0 else None,
        },
        {
            "stage": "after_risk_policy",
            "count": after_policy,
            "retained_pct": _retained_pct(after_policy, considered),
        },
        {
            "stage": "final_trades",
            "count": len(taken),
            "retained_pct": _retained_pct(len(taken), after_policy),
        },
    ]
    rolling_low = _over_filtered_low_n(signal_dates, min_warn)
    window_low = (
        window_years is not None
        and window_years >= 1.0
        and trades_per_year is not None
        and trades_per_year < min_warn
    )
    return {
        "portfolio_considered": considered,
        "after_risk_policy": after_policy,
        "final_trades": len(taken),
        "slot_skipped": skipped,
        "rejected_by_reason": rejection_counts(list(rejections)),
        "trades_per_year": trades_per_year,
        "over_filtered_low_n": rolling_low or window_low,
        "stages": stages,
    }


def _mtm_mc_blocks(
    *,
    curve: Sequence[tuple[date, float]],
    deployed_pcts: Sequence[float],
    dynamic: bool,
    taken_r: Sequence[float],
    pnl_fractions: Sequence[float],
    capital_inr: float,
    monte_carlo_runs: int,
    mc_seed: int,
    rf_annual_pct: float,
) -> tuple[dict[str, object], dict[str, object]]:
    if curve:
        mtm_block: dict[str, object] = _curve_metrics(
            curve, deployed_pcts, rf_annual_pct=rf_annual_pct
        )
        if mtm_block.get("status") == "UNAVAILABLE":
            mtm_block = _empty_mtm_block("UNAVAILABLE", rf_annual_pct)
        else:
            mtm_block["throttle_basis"] = "MTM_DAILY"
    elif dynamic:
        mtm_block = _empty_mtm_block("UNAVAILABLE", rf_annual_pct)
        mtm_block["throttle_basis"] = "CLOSED_EQUITY"
    else:
        mtm_block = _empty_mtm_block("NOT_RUN", rf_annual_pct)
    monte_carlo_block: dict[str, object]
    if monte_carlo_runs > 0:
        monte_carlo_block = _monte_carlo_block(
            [eq for _, eq in curve],
            taken_r,
            capital_inr=capital_inr,
            runs=monte_carlo_runs,
            seed=mc_seed,
            taken_pnl_fractions=pnl_fractions,
        )
    else:
        monte_carlo_block = {"status": "NOT_RUN"}
    return mtm_block, monte_carlo_block


def _unavailable_benchmark_metadata(
    universe: str | None,
) -> tuple[dict[str, object] | None, str]:
    if universe == "NIFTY_200":
        reason = "NO_VERIFIED_NIFTY_200_TOTAL_RETURN_EVIDENCE"
        benchmark_id = "NIFTY_200_TOTAL_RETURN"
    elif universe == "NIFTY_500":
        reason = "BENCHMARK_UNAVAILABLE"
        benchmark_id = "NIFTY_500_TOTAL_RETURN"
    else:
        return None, "BENCHMARK_UNAVAILABLE"
    return (
        {
            "benchmark_id": benchmark_id,
            "basis": "TOTAL_RETURN",
            "portfolio_basis": "PRICE_RETURN_EXCLUDING_CASH_DIVIDENDS",
            "availability": "UNAVAILABLE",
            "reason": reason,
        },
        reason,
    )


def _portfolio_performance_contract(
    *,
    released_ledger: Sequence[tuple[SimulatedTrade, float, float]],
    pnl_fractions: Sequence[float],
    taken: Sequence[SimulatedTrade],
    reporting_rows: Sequence[tuple[date, float, float, float]],
    missing_mark_sessions: int,
    all_sessions: Sequence[date] | None,
    capital_inr: float,
    rf_annual_pct: float,
    provenance: Mapping[str, object] | None,
    benchmark_universe: str | None,
) -> dict[str, object]:
    session_index = (
        {day: idx for idx, day in enumerate(sorted(set(all_sessions)))}
        if all_sessions is not None
        else None
    )
    trade_rows: list[dict[str, object]] = []
    for (trade, _entry_equity, _scaled), pnl_fraction in zip(
        released_ledger, pnl_fractions, strict=True
    ):
        row: dict[str, object] = {
            "net_pnl_inr": pnl_fraction * capital_inr,
            "net_r": trade.net_r,
            "entry_session": trade.entry_session,
            "exit_session": trade.exit_session,
            "symbol": trade.symbol,
            "trade_id": f"{trade.symbol}:{trade.signal_session.isoformat()}",
        }
        if session_index is not None:
            entry_idx = session_index.get(trade.entry_session)
            exit_idx = session_index.get(trade.exit_session)
            if entry_idx is not None and exit_idx is not None and exit_idx >= entry_idx:
                row["holding_sessions"] = exit_idx - entry_idx + 1
        trade_rows.append(row)
    open_positions = max(0, len(taken) - len(released_ledger))
    daily_rows: list[dict[str, object]] | None = None
    if reporting_rows and missing_mark_sessions == 0:
        daily_rows = []
        for day, nav, invested, cash in reporting_rows:
            daily_rows.append(
                {
                    "session_date": day,
                    "nav_inr": nav * capital_inr,
                    "invested_inr": invested * capital_inr,
                    "cash_inr": cash * capital_inr,
                }
            )
    base: dict[str, object] = {
        "engine": "walkforward_eval",
        "report_scope": "PORTFOLIO_ACCOUNT",
        "returns_basis": "net_r_after_embedded_round_trip_cost",
        "cost_arm": "EMBEDDED_IN_NET_R",
    }
    if provenance:
        base.update(provenance)
    rf_basis = "ZERO_RATE" if rf_annual_pct == 0 else "CONFIGURED_ASSUMPTION"
    benchmark_metadata, benchmark_reason = _unavailable_benchmark_metadata(
        benchmark_universe
    )
    return compute_performance(
        scope="ACCOUNT",
        starting_capital_inr=capital_inr if daily_rows is not None else None,
        daily_rows=daily_rows,
        trades=trade_rows,
        open_positions=open_positions,
        fills=None,
        fees_inr=None,
        turnover_inr=None,
        benchmark_metadata=benchmark_metadata,
        benchmark_reason=benchmark_reason,
        rf_annual_pct=rf_annual_pct,
        rf_basis=rf_basis,
        provenance=base,
        missing_mark_session_count=missing_mark_sessions,
        missing_mark_reason="MISSING_MARK",
    )


def simulate_portfolio(
    trades: Sequence[SimulatedTrade],
    *,
    max_slots: int = 10,
    risk_per_trade_pct: float = 1.0,
    ranking_key: str = "rs_score",
    capital_inr: float = 1_000_000.0,
    risk_policy: RiskPolicy | None = None,
    sectors: dict[str, str] | None = None,
    returns: dict[str, dict[date, float]] | None = None,
    event_evidence: EventBlackoutEvidence | None = None,
    closes_by_symbol: dict[str, dict[date, float]] | None = None,
    all_sessions: Sequence[date] | None = None,
    monte_carlo_runs: int = 0,
    mc_seed: int = 42,
    rf_annual_pct: float = 6.5,
    min_trades_per_year_warn: int = 12,
    window_start: date | None = None,
    window_end: date | None = None,
    performance_provenance: Mapping[str, object] | None = None,
    benchmark_universe: str | None = None,
) -> dict[str, object]:
    """Simulate a slot-capped portfolio with fixed fractional risk.

    Positions are admitted on their signal's next-session entry date. A full
    book skips the signal (never exceeds ``max_slots``), and exits are released
    before same-day entries. Equity compounds per closed trade; in dynamic
    mode with closes supplied, admission sizing uses causal MTM marks.
    """
    _validate_portfolio_inputs(max_slots, risk_per_trade_pct, ranking_key)
    if math.isnan(capital_inr) or capital_inr <= 0:
        raise ValueError("capital_inr must be positive")
    if monte_carlo_runs < 0:
        raise ValueError("monte_carlo_runs must be non-negative")
    if not math.isfinite(rf_annual_pct) or rf_annual_pct < -100.0:
        raise ValueError("rf_annual_pct must be finite and >= -100")
    if type(min_trades_per_year_warn) is not int or min_trades_per_year_warn < 1:
        raise ValueError("min_trades_per_year_warn must be a positive integer")
    if (
        window_start is not None
        and window_end is not None
        and window_end < window_start
    ):
        raise ValueError("window_end must be on or after window_start")
    ordered = _order_portfolio_trades(trades, ranking_key)
    entries_by_day: dict[date, list[SimulatedTrade]] = {}
    for trade in ordered:
        entries_by_day.setdefault(trade.entry_session, []).append(trade)
    all_days = sorted(
        {trade.entry_session for trade in trades}
        | {trade.exit_session for trade in trades}
    )
    sessions_eff = all_sessions
    if closes_by_symbol is not None and all_sessions is not None:
        sessions_eff = sorted(
            set(all_sessions)
            | {trade.entry_session for trade in trades}
            | {trade.exit_session for trade in trades}
        )
    (
        equity,
        max_drawdown,
        taken,
        max_concurrent,
        skipped,
        rejections,
        curve,
        deployed_pcts,
        pnl_fractions,
        funnel_counts,
        released_ledger,
        reporting_rows,
        missing_mark_sessions,
    ) = _run_portfolio_days(
        entries_by_day,
        all_days,
        max_slots=max_slots,
        risk_pct=risk_per_trade_pct,
        policy=risk_policy,
        sectors=sectors,
        returns=returns,
        event_evidence=event_evidence,
        closes_by_symbol=closes_by_symbol,
        all_sessions=sessions_eff,
    )
    net_r = sum(trade.net_r for trade in taken)
    wins = sum(trade.net_r for trade in taken if trade.net_r > 0)
    losses = abs(sum(trade.net_r for trade in taken if trade.net_r <= 0))
    profit_factor = round(wins / losses, 2) if losses > 0 else None
    taken_r = [trade.net_r for trade in taken]
    r_metrics = _r_metrics(taken_r)
    signal_dates = [trade.signal_session for trade in taken]
    window_years: float | None = None
    trades_per_year: float | None = None
    if window_start is not None and window_end is not None:
        window_years = ((window_end - window_start).days + 1) / 365.25
        if window_years > 0:
            trades_per_year = round(len(taken) / window_years, 2)
    considered = int(funnel_counts["portfolio_considered"])
    after_policy = int(funnel_counts["after_risk_policy"])
    funnel = _funnel_block(
        considered=considered,
        after_policy=after_policy,
        taken=taken,
        skipped=skipped,
        rejections=rejections,
        trades_per_year=trades_per_year,
        signal_dates=signal_dates,
        min_warn=min_trades_per_year_warn,
        window_years=window_years,
    )
    dynamic = risk_policy is not None and risk_policy.risk_scaling == "dynamic"
    mtm_block, monte_carlo_block = _mtm_mc_blocks(
        curve=curve,
        deployed_pcts=deployed_pcts,
        dynamic=dynamic,
        taken_r=taken_r,
        pnl_fractions=pnl_fractions,
        capital_inr=capital_inr,
        monte_carlo_runs=monte_carlo_runs,
        mc_seed=mc_seed,
        rf_annual_pct=rf_annual_pct,
    )
    performance_contract = _portfolio_performance_contract(
        released_ledger=released_ledger,
        pnl_fractions=pnl_fractions,
        taken=taken,
        reporting_rows=reporting_rows,
        missing_mark_sessions=missing_mark_sessions,
        all_sessions=all_sessions,
        capital_inr=capital_inr,
        rf_annual_pct=rf_annual_pct,
        provenance=performance_provenance,
        benchmark_universe=benchmark_universe,
    )

    return {
        "max_slots": max_slots,
        "risk_per_trade_pct": risk_per_trade_pct,
        "ranking_key": ranking_key,
        "trades_considered": len(trades),
        "trades_taken": len(taken),
        "trades_skipped_slot_cap": skipped,
        "max_concurrent_observed": max_concurrent,
        "max_concurrent_positions": max_concurrent,
        "compounded_return_pct": round((equity - 1.0) * 100.0, 2),
        "capital_inr": round(capital_inr, 2),
        "final_equity_inr": round(capital_inr * equity, 2),
        "net_pnl_inr": round(capital_inr * (equity - 1.0), 2),
        "max_drawdown_pct": round(-max_drawdown * 100.0, 2),
        "max_drawdown_inr": round(-capital_inr * max_drawdown, 2),
        "total_net_r": round(net_r, 2),
        "profit_factor": profit_factor,
        "expectancy_r": r_metrics["expectancy_r"],
        "expectancy_inr": (
            round(statistics.fmean(pnl_fractions) * capital_inr, 2)
            if pnl_fractions
            else None
        ),
        "released_trades": len(pnl_fractions),
        "payoff_ratio": r_metrics["payoff_ratio"],
        "sqn": r_metrics["sqn"],
        "filter_funnel": funnel,
        "mtm": mtm_block,
        "monte_carlo": monte_carlo_block,
        "performance_contract": performance_contract,
        "risk_rejections": rejection_counts(rejections),
        "risk_policy": (
            None
            if risk_policy is None
            else {
                "require_healthy_regime": risk_policy.require_healthy_regime,
                "allow_unfiltered": risk_policy.allow_unfiltered,
                "allow_extended_breadth": risk_policy.allow_extended_breadth,
                "allow_bull_trend": risk_policy.allow_bull_trend,
                "max_sector_positions": risk_policy.max_sector_positions,
                "max_correlation": risk_policy.max_correlation,
                "correlation_lookback": risk_policy.correlation_lookback,
                "max_heat_pct": risk_policy.max_heat_pct,
                "risk_scaling": risk_policy.risk_scaling,
                "dd_throttle_1_pct": risk_policy.dd_throttle_1_pct,
                "dd_throttle_2_pct": risk_policy.dd_throttle_2_pct,
                "enforce_cash_cap": risk_policy.enforce_cash_cap,
                "max_position_pct": risk_policy.max_position_pct,
                "min_stop_pct": risk_policy.min_stop_pct,
            }
        ),
    }


def _leadership_20d_bm20_signal(
    sym_series: SymbolSeries,
    idx: int,
    bm20: float | None,
    bm60: float | None,
) -> bool:
    return (
        bm20 is not None
        and bm20 > 0
        and _leadership_breakout_signal(sym_series, idx, bm20, bm60, horizon=20)
    )


def _strategy_triggered(
    strategy_name: str,
    sym_series: SymbolSeries,
    idx: int,
    bm20: float | None,
    bm60: float | None,
    healthy_regime: bool,
) -> bool:
    unfiltered_dispatch: dict[str, Callable[[], bool]] = {
        "legacy_21d_bos": lambda: _legacy_21d_bos_signal(sym_series, idx),
        "leadership_20d_bo": lambda: _leadership_20d_signal(
            sym_series, idx, bm20, bm60
        ),
        "leadership_20d_bm20": lambda: _leadership_20d_bm20_signal(
            sym_series, idx, bm20, bm60
        ),
        "vcp_tight_bm20": lambda: _vcp_tight_bm20_signal(sym_series, idx, bm20, bm60),
        "vcp_near_high_20d": lambda: _vcp_near_high_20d_signal(
            sym_series, idx, bm20, bm60
        ),
    }
    if strategy_name in unfiltered_dispatch:
        return unfiltered_dispatch[strategy_name]()
    if not healthy_regime:
        return False
    healthy_dispatch: dict[str, Callable[[], bool]] = {
        "leadership_20d_bo_filtered": lambda: _leadership_20d_signal(
            sym_series, idx, bm20, bm60
        ),
        "leadership_20d_ext15": lambda: _leadership_breakout_signal(
            sym_series, idx, bm20, bm60, horizon=20
        ),
        "vcp_tight_20d": lambda: _vcp_tight_20d_signal(sym_series, idx, bm20, bm60),
        "leadership_60d_ext15": lambda: _leadership_breakout_signal(
            sym_series, idx, bm20, bm60, horizon=60
        ),
        "vcp_stage2_vol": lambda: _vcp_stage2_vol_signal(sym_series, idx, bm20, bm60),
        "leadership_20d_staged": lambda: _leadership_20d_signal(
            sym_series, idx, bm20, bm60
        ),
        "pure_pa_smc_20d": lambda: _pure_pa_smc_20d_signal(sym_series, idx, bm20, bm60),
        "pure_pa_smc_20d_pb": lambda: _pure_pa_smc_20d_pb_signal(
            sym_series, idx, bm20, bm60
        ),
    }
    fn = healthy_dispatch.get(strategy_name)
    return fn() if fn is not None else False


def _sector_tag_and_gate(
    sim: SimulatedTrade,
    *,
    sym: str,
    session: date,
    series_map: dict[str, SymbolSeries],
    sector_map: dict[str, str] | None,
    require_top_sector_pct: float | None,
    sector_cache: dict[date, dict[str, float | None]],
) -> SimulatedTrade | None:
    """Tag industry percentile; return None when the sector gate drops the trade."""
    industry = sector_map.get(sym) if sector_map is not None else None
    percentile: float | None = None
    if sector_map is not None and industry is not None:
        if session not in sector_cache:
            sector_cache[session] = _industry_percentiles(
                series_map, sector_map, session
            )
        percentile = sector_cache[session].get(industry)
    if require_top_sector_pct is not None and (
        percentile is None or percentile < 100.0 - require_top_sector_pct
    ):
        return None
    if industry is not None or percentile is not None:
        return replace(sim, industry=industry, industry_rs_percentile=percentile)
    return sim


def _staged_confirmation(
    bars: Sequence[DailyBar],
    idx: int,
    *,
    broken_high: float,
    signal_low10: float,
    date_to_global_idx: dict[date, int],
    all_dates: Sequence[date],
    pct20_by_date: dict[date, float],
    pct50_by_date: dict[date, float],
    bm20_by_date: dict[date, float] | None = None,
    bull_trend_regime: bool = False,
    bear_sitout_regime: bool = False,
    bear_sitout_slope_regime: bool = False,
) -> tuple[int | None, str | None, bool]:
    """Scan the watch window; return (confirm_idx, confirm_label, touched)."""
    touched = False
    touch_idx = -1
    for j in range(idx + 1, min(idx + 11, len(bars))):
        bar_j = bars[j]
        if not touched and bar_j.low <= broken_high:
            touched = True
            touch_idx = j
        if not touched or j <= touch_idx or bar_j.close <= broken_high:
            continue
        if not _passes_common_safety(bars, j):
            continue
        if bar_j.close < signal_low10:
            continue
        gj = date_to_global_idx.get(bar_j.session)
        if gj is None:
            continue
        label_j, healthy_j = _regime_for_bar(
            gj,
            all_dates,
            pct20_by_date,
            pct50_by_date,
            None if bm20_by_date is None else bm20_by_date.get(bar_j.session),
            bull_trend_regime=bull_trend_regime,
            bear_sitout_regime=bear_sitout_regime,
            bear_sitout_slope_regime=bear_sitout_slope_regime,
        )
        if not healthy_j:
            continue
        return j, label_j, touched
    return None, None, touched


def _in_collect_window(
    bar: DailyBar,
    sym: str,
    start_date: date | None,
    end_date: date | None,
    membership: MembershipEvidence | None,
) -> bool:
    if start_date is not None and bar.session < start_date:
        return False
    if end_date is not None and bar.session > end_date:
        return False
    return not (
        membership is not None and membership.is_member(sym, bar.session) is False
    )


def _signal_rs_score(
    sym_series: SymbolSeries, idx: int, bm20: float | None, bm60: float | None
) -> float:
    r20 = _series_value(sym_series.ret20, idx)
    r60 = _series_value(sym_series.ret60, idx)
    if r20 is None or r60 is None or bm20 is None or bm60 is None:
        return 0.0
    return (r20 - bm20) + (r60 - bm60)


def _collect_staged_trades(
    series_map: dict[str, SymbolSeries],
    cross_section: tuple[
        tuple[date, ...],
        dict[date, float],
        dict[date, float],
        dict[date, float],
        dict[date, float],
    ],
    *,
    cost_bps: float,
    target_r: float,
    max_hold: int,
    trail_ema: int | None = None,
    slippage_bps: float = 0.0,
    start_date: date | None = None,
    end_date: date | None = None,
    intraday_resolver: IntradayResolver | None = None,
    intrabar_stats: IntrabarStats | None = None,
    membership: MembershipEvidence | None = None,
    sector_map: dict[str, str] | None = None,
    require_top_sector_pct: float | None = None,
    breakeven_at_r: float | None = None,
    min_atr_pct: float | None = None,
    bull_trend_regime: bool = False,
    bear_sitout_regime: bool = False,
    bear_sitout_slope_regime: bool = False,
) -> tuple[list[SimulatedTrade], dict[str, int]]:
    """Staged lifecycle variant (Plan 93 §3.5): candidate → watch → investable."""
    all_dates, bm20_by_date, bm60_by_date, pct20_by_date, pct50_by_date = cross_section
    date_to_global_idx = {d: i for i, d in enumerate(all_dates)}
    trades: list[SimulatedTrade] = []
    candidates = 0
    touched_count = 0
    investable = 0
    sector_cache: dict[date, dict[str, float | None]] = {}
    for sym, sym_series in series_map.items():
        cooldown_until = -1
        bars = sym_series.bars
        for idx, bar in enumerate(bars):
            if idx <= cooldown_until:
                continue
            if not _in_collect_window(bar, sym, start_date, end_date, membership):
                continue
            bm20 = bm20_by_date.get(bar.session)
            bm60 = bm60_by_date.get(bar.session)
            regime_label, healthy = _regime_for_bar(
                date_to_global_idx[bar.session],
                all_dates,
                pct20_by_date,
                pct50_by_date,
                bm20,
                bull_trend_regime=bull_trend_regime,
                bear_sitout_regime=bear_sitout_regime,
                bear_sitout_slope_regime=bear_sitout_slope_regime,
            )
            if (
                not healthy
                or not _leadership_20d_signal(sym_series, idx, bm20, bm60)
                or not _passes_min_atr_pct(sym_series, idx, min_atr_pct)
            ):
                continue
            candidates += 1
            broken_high = max(b.high for b in bars[idx - 20 : idx])
            signal_low10 = min(b.low for b in bars[idx - 9 : idx + 1])
            confirm_idx, confirm_label_found, touched = _staged_confirmation(
                bars,
                idx,
                broken_high=broken_high,
                signal_low10=signal_low10,
                date_to_global_idx=date_to_global_idx,
                all_dates=all_dates,
                pct20_by_date=pct20_by_date,
                pct50_by_date=pct50_by_date,
                bm20_by_date=bm20_by_date,
                bull_trend_regime=bull_trend_regime,
                bear_sitout_regime=bear_sitout_regime,
                bear_sitout_slope_regime=bear_sitout_slope_regime,
            )
            if touched:
                touched_count += 1
            if confirm_idx is None:
                continue
            confirm_label = confirm_label_found or regime_label
            r20 = sym_series.ret20[confirm_idx]
            r60 = sym_series.ret60[confirm_idx]
            bm20j = bm20_by_date.get(bars[confirm_idx].session)
            bm60j = bm60_by_date.get(bars[confirm_idx].session)
            rs_score = (
                (r20 - bm20j) + (r60 - bm60j)
                if r20 is not None
                and r60 is not None
                and bm20j is not None
                and bm60j is not None
                else 0.0
            )
            sim = simulate_trade(
                sym,
                sym_series,
                confirm_idx,
                regime_label=confirm_label,
                cost_bps=cost_bps,
                target_r=target_r,
                max_hold=max_hold,
                trail_ema=trail_ema,
                slippage_bps=slippage_bps,
                rs_score=rs_score,
                extension_atr=_breakout_extension_atr(
                    sym_series, confirm_idx, horizon=20
                ),
                contraction_ratio_5d=_contraction_ratio_5d(sym_series, confirm_idx),
                breakeven_at_r=breakeven_at_r,
                intraday_resolver=intraday_resolver,
                intrabar_stats=intrabar_stats,
            )
            if sim is None:
                continue
            investable += 1
            gated = _sector_tag_and_gate(
                sim,
                sym=sym,
                session=bar.session,
                series_map=series_map,
                sector_map=sector_map,
                require_top_sector_pct=require_top_sector_pct,
                sector_cache=sector_cache,
            )
            if gated is None:
                continue
            trades.append(gated)
            cooldown_until = sym_series.date_to_idx.get(sim.exit_session, confirm_idx)
    counts = {
        "raw_breakouts": candidates,
        "simulated_trades": investable,
        "after_sector_leadership": len(trades),
        "insufficient_history_stage2": 0,
        "staged_candidates": candidates,
        "staged_watch_touched": touched_count,
        "staged_investable": investable,
    }
    return trades, counts


def _tight_measures(
    strategy_name: str, sym_series: SymbolSeries, idx: int
) -> tuple[float | None, float | None]:
    if strategy_name == "legacy_21d_bos":
        return None, None
    if strategy_name in _PURE_PA_STRATEGIES:
        bars = sym_series.bars
        med_rng = _series_value(sym_series.med_range20, idx)
        if idx < 20 or med_rng is None or med_rng <= 0:
            return None, None
        prior_high = max(b.high for b in bars[idx - 20 : idx])
        # Pullback reclaims sit at/below prior 20D high (ext <= 0, capped at <= 2.0x
        # above prev.high), giving them non-chasing priority over extended 20D breakouts.
        ext = (bars[idx].close - prior_high) / med_rng
        prior_five = bars[idx - 5 : idx]
        contraction = (
            sum(b.high - b.low for b in prior_five) / 5.0 / med_rng
            if len(prior_five) == 5
            else None
        )
        return ext, contraction
    return (
        _breakout_extension_atr(sym_series, idx, horizon=20),
        _contraction_ratio_5d(sym_series, idx),
    )


def _collect_strategy_trades_with_counts(
    strategy_name: str,
    series_map: dict[str, SymbolSeries],
    cross_section: tuple[
        tuple[date, ...],
        dict[date, float],
        dict[date, float],
        dict[date, float],
        dict[date, float],
    ],
    *,
    cost_bps: float,
    target_r: float,
    max_hold: int,
    trail_ema: int | None = None,
    trail_mode: str | None = None,
    slippage_bps: float = 0.0,
    start_date: date | None = None,
    end_date: date | None = None,
    intraday_resolver: IntradayResolver | None = None,
    intrabar_stats: IntrabarStats | None = None,
    membership: MembershipEvidence | None = None,
    sector_map: dict[str, str] | None = None,
    require_top_sector_pct: float | None = None,
    breakeven_at_r: float | None = None,
    min_atr_pct: float | None = None,
    bull_trend_regime: bool = False,
    bear_sitout_regime: bool = False,
    bear_sitout_slope_regime: bool = False,
) -> tuple[list[SimulatedTrade], dict[str, int]]:
    if strategy_name == "leadership_20d_staged":
        return _collect_staged_trades(
            series_map,
            cross_section,
            cost_bps=cost_bps,
            target_r=target_r,
            max_hold=max_hold,
            trail_ema=trail_ema,
            slippage_bps=slippage_bps,
            start_date=start_date,
            end_date=end_date,
            intraday_resolver=intraday_resolver,
            intrabar_stats=intrabar_stats,
            membership=membership,
            sector_map=sector_map,
            require_top_sector_pct=require_top_sector_pct,
            breakeven_at_r=breakeven_at_r,
            min_atr_pct=min_atr_pct,
            bull_trend_regime=bull_trend_regime,
            bear_sitout_regime=bear_sitout_regime,
            bear_sitout_slope_regime=bear_sitout_slope_regime,
        )
    all_dates, bm20_by_date, bm60_by_date, pct20_by_date, pct50_by_date = cross_section
    date_to_global_idx = {d: i for i, d in enumerate(all_dates)}
    trades: list[SimulatedTrade] = []
    raw_breakouts = 0
    insufficient_history = 0
    warmup_excluded = 0
    simulated_count = 0
    sector_cache: dict[date, dict[str, float | None]] = {}
    use_candle_range = strategy_name in _PURE_PA_STRATEGIES

    for sym, sym_series in series_map.items():
        cooldown_until = -1
        for idx, bar in enumerate(sym_series.bars):
            if idx <= cooldown_until:
                continue
            if not _in_collect_window(bar, sym, start_date, end_date, membership):
                continue
            g_idx = date_to_global_idx[bar.session]
            bm20 = bm20_by_date.get(bar.session)
            bm60 = bm60_by_date.get(bar.session)
            regime_label, healthy_regime = _regime_for_bar(
                g_idx,
                all_dates,
                pct20_by_date,
                pct50_by_date,
                bm20,
                bull_trend_regime=bull_trend_regime,
                bear_sitout_regime=bear_sitout_regime,
                bear_sitout_slope_regime=bear_sitout_slope_regime,
            )
            warmup_excluded += _stage2_warmup_increment(strategy_name, idx)
            if strategy_name == "vcp_stage2_vol" and _stage2_insufficient_history(
                sym_series, idx, bm20, bm60
            ):
                insufficient_history += 1
            if (
                idx + 1 >= len(sym_series.bars)
                or not _strategy_triggered(
                    strategy_name, sym_series, idx, bm20, bm60, healthy_regime
                )
                or not _passes_min_atr_pct(sym_series, idx, min_atr_pct)
            ):
                continue
            raw_breakouts += 1
            rs_score = _signal_rs_score(sym_series, idx, bm20, bm60)
            extension_atr, contraction_ratio_5d = _tight_measures(
                strategy_name, sym_series, idx
            )
            sim = simulate_trade(
                sym,
                sym_series,
                idx,
                regime_label=regime_label,
                cost_bps=cost_bps,
                target_r=target_r,
                max_hold=max_hold,
                trail_ema=trail_ema,
                trail_mode=trail_mode,
                use_candle_range_stop=use_candle_range,
                slippage_bps=slippage_bps,
                rs_score=rs_score,
                extension_atr=extension_atr,
                contraction_ratio_5d=contraction_ratio_5d,
                breakeven_at_r=breakeven_at_r,
                intraday_resolver=intraday_resolver,
                intrabar_stats=intrabar_stats,
            )
            if sim is not None:
                simulated_count += 1
                gated = _sector_tag_and_gate(
                    sim,
                    sym=sym,
                    session=bar.session,
                    series_map=series_map,
                    sector_map=sector_map,
                    require_top_sector_pct=require_top_sector_pct,
                    sector_cache=sector_cache,
                )
                if gated is None:
                    continue
                sim = gated
                trades.append(sim)
                cooldown_until = sym_series.date_to_idx.get(sim.exit_session, idx)
    return trades, {
        "raw_breakouts": raw_breakouts,
        "simulated_trades": simulated_count,
        "after_sector_leadership": len(trades),
        "insufficient_history_stage2": insufficient_history,
        "warmup_excluded_sessions": warmup_excluded,
    }


def _collect_strategy_trades(
    strategy_name: str,
    series_map: dict[str, SymbolSeries],
    cross_section: tuple[
        tuple[date, ...],
        dict[date, float],
        dict[date, float],
        dict[date, float],
        dict[date, float],
    ],
    *,
    cost_bps: float,
    target_r: float,
    max_hold: int,
    trail_ema: int | None = None,
    trail_mode: str | None = None,
    slippage_bps: float = 0.0,
    start_date: date | None = None,
    end_date: date | None = None,
    intraday_resolver: IntradayResolver | None = None,
    intrabar_stats: IntrabarStats | None = None,
    membership: MembershipEvidence | None = None,
    sector_map: dict[str, str] | None = None,
    require_top_sector_pct: float | None = None,
    breakeven_at_r: float | None = None,
    min_atr_pct: float | None = None,
    bull_trend_regime: bool = False,
    bear_sitout_regime: bool = False,
    bear_sitout_slope_regime: bool = False,
) -> list[SimulatedTrade]:
    trades, _counts = _collect_strategy_trades_with_counts(
        strategy_name,
        series_map,
        cross_section,
        cost_bps=cost_bps,
        target_r=target_r,
        max_hold=max_hold,
        trail_ema=trail_ema,
        trail_mode=trail_mode,
        slippage_bps=slippage_bps,
        start_date=start_date,
        end_date=end_date,
        intraday_resolver=intraday_resolver,
        intrabar_stats=intrabar_stats,
        membership=membership,
        sector_map=sector_map,
        require_top_sector_pct=require_top_sector_pct,
        breakeven_at_r=breakeven_at_r,
        min_atr_pct=min_atr_pct,
        bull_trend_regime=bull_trend_regime,
        bear_sitout_regime=bear_sitout_regime,
        bear_sitout_slope_regime=bear_sitout_slope_regime,
    )
    return trades


def _passes_min_atr_pct(
    sym_series: SymbolSeries, idx: int, min_atr_pct: float | None
) -> bool:
    if min_atr_pct is None:
        return True
    atr = _series_value(sym_series.atr20, idx)
    close = sym_series.bars[idx].close
    return atr is not None and close > 0 and (atr / close * 100.0) >= min_atr_pct


def _evaluate_strategy(
    strategy_name: str,
    series_map: dict[str, SymbolSeries],
    cross_section: tuple[
        tuple[date, ...],
        dict[date, float],
        dict[date, float],
        dict[date, float],
        dict[date, float],
    ],
    *,
    split_date: date,
    cost_bps: float,
    target_r: float,
    max_hold: int,
    trail_ema: int | None = None,
    trail_mode: str | None = None,
    slippage_bps: float = 0.0,
    start_date: date | None = None,
    end_date: date | None = None,
    intraday_resolver: IntradayResolver | None = None,
    membership: MembershipEvidence | None = None,
    sector_map: dict[str, str] | None = None,
    require_top_sector_pct: float | None = None,
    breakeven_at_r: float | None = None,
    min_atr_pct: float | None = None,
    bull_trend_regime: bool = False,
    bear_sitout_regime: bool = False,
    bear_sitout_slope_regime: bool = False,
    performance_provenance: Mapping[str, object] | None = None,
    rf_annual_pct: float = 6.5,
) -> dict[str, object]:
    intrabar_stats = IntrabarStats()
    trades = _collect_strategy_trades(
        strategy_name,
        series_map,
        cross_section,
        cost_bps=cost_bps,
        target_r=target_r,
        max_hold=max_hold,
        trail_ema=trail_ema,
        trail_mode=trail_mode,
        slippage_bps=slippage_bps,
        start_date=start_date,
        end_date=end_date,
        intraday_resolver=intraday_resolver,
        intrabar_stats=intrabar_stats,
        membership=membership,
        sector_map=sector_map,
        require_top_sector_pct=require_top_sector_pct,
        breakeven_at_r=breakeven_at_r,
        min_atr_pct=min_atr_pct,
        bull_trend_regime=bull_trend_regime,
        bear_sitout_regime=bear_sitout_regime,
        bear_sitout_slope_regime=bear_sitout_slope_regime,
    )
    trades = _window_exit_trades(
        trades,
        series_map,
        end_date=end_date,
        cost_bps=cost_bps,
        slippage_bps=slippage_bps,
    )
    is_trades = [t for t in trades if t.signal_session < split_date]
    oos_trades = [t for t in trades if t.signal_session >= split_date]
    regime_groups: dict[str, list[SimulatedTrade]] = {}
    for trade in trades:
        regime_groups.setdefault(trade.regime_label, []).append(trade)
    base_provenance = dict(performance_provenance or {})
    overall = summarize_trades(
        trades,
        provenance={**base_provenance, "summary_split": "overall"},
        rf_annual_pct=rf_annual_pct,
    )
    return {
        "strategy": strategy_name,
        "description": STRATEGY_DESCRIPTIONS[strategy_name],
        "overall": overall,
        "in_sample": summarize_trades(
            is_trades,
            provenance={**base_provenance, "summary_split": "in_sample"},
            rf_annual_pct=rf_annual_pct,
        ),
        "out_of_sample": summarize_trades(
            oos_trades,
            provenance={**base_provenance, "summary_split": "out_of_sample"},
            rf_annual_pct=rf_annual_pct,
        ),
        "by_regime": {
            label: summarize_trades(
                group,
                provenance={
                    **base_provenance,
                    "summary_split": f"regime:{label}",
                },
                rf_annual_pct=rf_annual_pct,
            )
            for label, group in sorted(regime_groups.items())
        },
        "performance_contract": overall["performance_contract"],
        "intrabar_ambiguous_bars": intrabar_stats.ambiguous,
        "intrabar_resolved_by_1m": intrabar_stats.resolved,
        "intrabar_conservative_fallback": intrabar_stats.conservative,
    }


def _resolve_eval_symbols(
    storage_root: Path, symbols: Sequence[str] | None, *, universe: str = "NIFTY_500"
) -> tuple[set[str] | None, str]:
    if symbols is not None:
        return set(symbols), "EXPLICIT"
    if universe == "NIFTY_500":
        from .fresh_universe import (  # noqa: PLC0415
            NIFTY500_ARCHIVE,
            NIFTY500_CURRENT,
            is_supported_eq,
            read_nifty500,
        )

        if not any(
            (storage_root / path).exists()
            for path in (NIFTY500_CURRENT, NIFTY500_ARCHIVE)
        ):
            return None, "ALL_ADJUSTED"
        members, _, _ = read_nifty500(storage_root, allow_archive=True)
        return {
            symbol for symbol, row in members.items() if is_supported_eq(row)
        }, "NIFTY_500"
    if universe != "NIFTY_200":
        raise ValueError("unsupported evaluation universe")
    try:
        legacy_universe = read_historic_nifty_universe(storage_root)
    except Exception:  # noqa: BLE001 - synthetic test stores may omit retained universe
        return None, "ALL_ADJUSTED"
    return set(legacy_universe.nifty200), "NIFTY_200"


def evaluation_membership(
    storage_root: Path, scope: str, *, start: date, end: date
) -> MembershipEvidence:
    """Keep the legacy dated lists out of a Nifty 500 replay."""
    if scope == "NIFTY_500":
        return MembershipEvidence(
            basis="NIFTY_500_SNAPSHOT_ONLY",
            snapshots=(),
            reason="Dated Nifty 500 lists are unavailable in the generic replay",
        )
    return load_membership_evidence(storage_root, start=start, end=end)


def resolve_evaluation_symbols(
    storage_root: Path, symbols: Sequence[str] | None, *, universe: str = "NIFTY_500"
) -> tuple[set[str] | None, str]:
    """Public alias for resolving the evaluation universe."""
    return _resolve_eval_symbols(storage_root, symbols, universe=universe)


def load_provider_daily_bars(
    storage_root: Path,
    symbols: set[str] | None,
    *,
    provider: str,
    expected_isins: dict[str, str] | None = None,
) -> dict[str, list[DailyBar]]:
    """Public alias for provider-scoped daily bar loading."""
    return _load_adjusted_daily_bars(
        storage_root, symbols, provider=provider, expected_isins=expected_isins
    )


def compute_daily_cross_section(
    series_map: dict[str, SymbolSeries],
) -> tuple[
    tuple[date, ...],
    dict[date, float],
    dict[date, float],
    dict[date, float],
    dict[date, float],
]:
    """Public alias for the daily cohort cross-section."""
    return _compute_daily_cross_section(series_map)


def collect_strategy_trades(
    strategy_name: str,
    series_map: dict[str, SymbolSeries],
    cross_section: tuple[
        tuple[date, ...],
        dict[date, float],
        dict[date, float],
        dict[date, float],
        dict[date, float],
    ],
    *,
    cost_bps: float,
    target_r: float,
    max_hold: int,
    trail_ema: int | None = None,
    trail_mode: str | None = None,
    slippage_bps: float = 0.0,
    start_date: date | None = None,
    end_date: date | None = None,
    intraday_resolver: IntradayResolver | None = None,
    intrabar_stats: IntrabarStats | None = None,
    membership: MembershipEvidence | None = None,
    breakeven_at_r: float | None = None,
    min_atr_pct: float | None = None,
    bull_trend_regime: bool = False,
    bear_sitout_regime: bool = False,
    bear_sitout_slope_regime: bool = False,
) -> list[SimulatedTrade]:
    """Public alias for strategy trade collection."""
    return _collect_strategy_trades(
        strategy_name,
        series_map,
        cross_section,
        cost_bps=cost_bps,
        target_r=target_r,
        max_hold=max_hold,
        trail_ema=trail_ema,
        trail_mode=trail_mode,
        slippage_bps=slippage_bps,
        start_date=start_date,
        end_date=end_date,
        intraday_resolver=intraday_resolver,
        intrabar_stats=intrabar_stats,
        membership=membership,
        breakeven_at_r=breakeven_at_r,
        min_atr_pct=min_atr_pct,
        bull_trend_regime=bull_trend_regime,
        bear_sitout_regime=bear_sitout_regime,
        bear_sitout_slope_regime=bear_sitout_slope_regime,
    )


WALKFORWARD_PROFILES = _WALKFORWARD_PROFILES
# Completed-close primitives for the scheduled report and causal replay.
regime_for_bar = _regime_for_bar
strategy_triggered = _strategy_triggered
tight_measures = _tight_measures
signal_rs_score = _signal_rs_score
passes_common_safety = _passes_common_safety
PROVIDER_IDS = _PROVIDER_IDS
RANKING_KEYS = _RANKING_KEYS
TRAIL_MODES = _TRAIL_MODES
order_portfolio_trades = _order_portfolio_trades
close_lookup = _close_lookup
entry_context = _entry_context
mtm_value = _mtm_value
window_exit_trades = _window_exit_trades


def _validate_walkforward_options(  # noqa: C901 - explicit option validation
    storage_root: Path,
    *,
    provider: str,
    cost_bps: float,
    target_r: float,
    max_hold: int,
    trail_ema: int | None,
    slippage_bps: float,
    max_slots: int | None,
    risk_per_trade_pct: float,
    ranking_key: str,
    capital_inr: float,
    start_date: date | None,
    end_date: date | None,
    strategies: Sequence[str],
    monte_carlo_runs: int = 0,
    rf_annual_pct: float = 6.5,
    min_trades_per_year_warn: int = 12,
    breakeven_at_r: float | None = None,
    require_top_sector_pct: float | None = None,
    min_atr_pct: float | None = None,
    bull_trend_regime: bool = False,
    bear_sitout_regime: bool = False,
    bear_sitout_slope_regime: bool = False,
    profile: str | None = None,
    trail_mode: str | None = None,
) -> None:
    if not storage_root.is_absolute():
        raise ValueError("storage_root must be absolute")
    if provider not in _PROVIDER_IDS:
        raise ValueError(f"unsupported provider: {provider}")
    if start_date is not None and end_date is not None and start_date > end_date:
        raise ValueError("start_date must be on or before end_date")
    if math.isnan(capital_inr) or capital_inr <= 0:
        raise ValueError("capital_inr must be positive")
    if math.isnan(cost_bps) or cost_bps < 0:
        raise ValueError("cost_bps must be non-negative")
    if math.isnan(slippage_bps) or slippage_bps < 0:
        raise ValueError("slippage_bps must be non-negative")
    if math.isnan(target_r) or target_r < 0:
        raise ValueError("target_r must be non-negative")
    if type(max_hold) is not int or max_hold < 1:
        raise ValueError("max_hold must be a positive integer")
    if trail_ema is not None and (type(trail_ema) is not int or trail_ema < 2):
        raise ValueError("trail_ema must be an integer >= 2")
    if trail_mode is not None and trail_mode not in _TRAIL_MODES:
        raise ValueError(f"unsupported trail_mode: {trail_mode}")
    if trail_ema is not None and trail_mode is not None:
        raise ValueError("trail_ema and trail_mode cannot both be specified")
    if max_slots is not None:
        _validate_portfolio_inputs(max_slots, risk_per_trade_pct, ranking_key)
    elif ranking_key not in _RANKING_KEYS:
        raise ValueError(f"unsupported ranking key: {ranking_key}")
    if type(monte_carlo_runs) is not int or monte_carlo_runs < 0:
        raise ValueError("monte_carlo_runs must be a non-negative integer")
    if not math.isfinite(rf_annual_pct) or rf_annual_pct < -100.0:
        raise ValueError("rf_annual_pct must be finite and >= -100")
    if type(min_trades_per_year_warn) is not int or min_trades_per_year_warn < 1:
        raise ValueError("min_trades_per_year_warn must be a positive integer")
    if breakeven_at_r is not None and (
        not math.isfinite(breakeven_at_r) or breakeven_at_r <= 0
    ):
        raise ValueError("breakeven_at_r must be finite and positive")
    if require_top_sector_pct is not None and not (
        math.isfinite(require_top_sector_pct) and 0 < require_top_sector_pct <= 100
    ):
        raise ValueError("require_top_sector_pct must be in (0, 100]")
    if min_atr_pct is not None and (
        type(min_atr_pct) is bool or not math.isfinite(min_atr_pct) or min_atr_pct < 0
    ):
        raise ValueError("min_atr_pct must be finite and non-negative")
    if type(bull_trend_regime) is not bool:
        raise ValueError("bull_trend_regime must be boolean")
    if type(bear_sitout_regime) is not bool:
        raise ValueError("bear_sitout_regime must be boolean")
    if type(bear_sitout_slope_regime) is not bool:
        raise ValueError("bear_sitout_slope_regime must be boolean")
    if profile is not None and profile not in _WALKFORWARD_PROFILES:
        raise ValueError(f"unsupported profile: {profile}")
    unknown = [s for s in strategies if s not in STRATEGY_DESCRIPTIONS]
    if unknown:
        raise ValueError(f"unsupported strategies: {unknown}")


def _membership_basis(  # pyright: ignore[reportUnusedFunction]
    storage_root: Path, symbols: Sequence[str] | None, start_date: date | None
) -> str:
    if symbols is not None:
        return "EXPLICIT_SELECTION"
    try:
        legacy_universe = read_historic_nifty_universe(storage_root)
    except Exception:  # noqa: BLE001 - current-snapshot fallback is explicit
        return "CURRENT_SNAPSHOT_SURVIVORSHIP_BIASED"
    if start_date is not None and start_date < legacy_universe.window_start:
        return "CURRENT_SNAPSHOT_SURVIVORSHIP_BIASED"
    return "POINT_IN_TIME_SNAPSHOTS"


def _execution_assumptions(
    *,
    cost_bps: float,
    slippage_bps: float,
    target_r: float,
    max_hold: int,
    trail_ema: int | None,
    max_slots: int | None,
    risk_per_trade_pct: float,
    ranking_key: str,
    intraday_tiebreak_1m: bool,
    window_semantics: str,
    breakeven_at_r: float | None = None,
    bull_trend_regime: bool = False,
    bear_sitout_regime: bool = False,
    bear_sitout_slope_regime: bool = False,
    profile: str | None = None,
    trail_mode: str | None = None,
    strategies: Sequence[str] = (),
) -> dict[str, object]:
    stop_cap_key = (
        "stop_cap_candle_range20"
        if strategies and all(name in _PURE_PA_STRATEGIES for name in strategies)
        else "stop_cap_atr20"
    )
    assumptions: dict[str, object] = {
        "entry_fill": "next_session_open",
        "intrabar_tie_break": "stop_before_target",
        stop_cap_key: DEFAULT_MAX_STOP_ATR,
        "target_r": target_r,
        "max_hold_sessions": max_hold,
        "round_trip_cost_bps": cost_bps,
        "slippage_bps": slippage_bps,
        "window_semantics": window_semantics,
        "splice_guard_max_daily_move": _MAX_SINGLE_DAY_MOVE,
        "intraday_tiebreak_1m": intraday_tiebreak_1m,
        "bull_trend_regime": bull_trend_regime,
        "bear_sitout_regime": bear_sitout_regime,
        "bear_sitout_slope_regime": bear_sitout_slope_regime,
    }
    if profile is not None:
        assumptions["profile"] = profile
    if breakeven_at_r is not None:
        assumptions["breakeven_at_r"] = breakeven_at_r
    if trail_mode is not None:
        assumptions["trail_mode"] = trail_mode
        assumptions["trail_activation_r"] = 1.0
        assumptions["trail_same_bar_trigger"] = (
            "CLOSE_BELOW_CONFIRMED_SWING_LOW"
            if trail_mode == "swing_hl"
            else f"CLOSE_BELOW_{trail_mode.upper()}"
        )
    elif trail_ema is not None:
        assumptions["trail_ema_sessions"] = trail_ema
        assumptions["trail_activation_r"] = 1.0
        assumptions["trail_same_bar_trigger"] = "CLOSE_BELOW_EMA_SAME_SESSION"
    if max_slots is not None:
        assumptions["portfolio_max_slots"] = max_slots
        assumptions["portfolio_risk_per_trade_pct"] = risk_per_trade_pct
        assumptions["portfolio_ranking_key"] = ranking_key
    return assumptions


def run_walkforward_evaluation(
    storage_root: Path,
    *,
    symbols: Sequence[str] | None = None,
    split_date: date = DEFAULT_SPLIT_DATE,
    provider: str | None = None,
    universe: str = "NIFTY_500",
    cost_bps: float = DEFAULT_COST_BPS,
    slippage_bps: float = 0.0,
    target_r: float = DEFAULT_TARGET_R,
    max_hold: int = DEFAULT_MAX_HOLD_SESSIONS,
    trail_ema: int | None = None,
    max_slots: int | None = None,
    risk_per_trade_pct: float = 1.0,
    ranking_key: str = "rs_score",
    capital_inr: float = 1_000_000.0,
    start_date: date | None = None,
    end_date: date | None = None,
    intraday_tiebreak_1m: bool = False,
    risk_policy: RiskPolicy | None = None,
    strategies: Sequence[str] = tuple(STRATEGY_DESCRIPTIONS.keys()),
    monte_carlo_runs: int = 0,
    mc_seed: int = 42,
    rf_annual_pct: float = 6.5,
    min_trades_per_year_warn: int = 12,
    breakeven_at_r: float | None = None,
    require_top_sector_pct: float | None = None,
    min_atr_pct: float | None = None,
    bull_trend_regime: bool = False,
    bear_sitout_regime: bool = False,
    bear_sitout_slope_regime: bool = False,
    profile: str | None = None,
    trail_mode: str | None = None,
) -> dict[str, object]:
    """Run deterministic zero-look-ahead, cost-aware walk-forward evaluation."""
    wanted_symbols, universe_scope = _resolve_eval_symbols(
        storage_root, symbols, universe=universe
    )
    if provider is None:
        provider = "nse-bhavcopy" if universe_scope == "NIFTY_500" else "bharatstock"
    _validate_walkforward_options(
        storage_root,
        provider=provider,
        cost_bps=cost_bps,
        target_r=target_r,
        max_hold=max_hold,
        trail_ema=trail_ema,
        trail_mode=trail_mode,
        slippage_bps=slippage_bps,
        max_slots=max_slots,
        risk_per_trade_pct=risk_per_trade_pct,
        ranking_key=ranking_key,
        capital_inr=capital_inr,
        start_date=start_date,
        end_date=end_date,
        strategies=strategies,
        monte_carlo_runs=monte_carlo_runs,
        rf_annual_pct=rf_annual_pct,
        min_trades_per_year_warn=min_trades_per_year_warn,
        breakeven_at_r=breakeven_at_r,
        require_top_sector_pct=require_top_sector_pct,
        min_atr_pct=min_atr_pct,
        bull_trend_regime=bull_trend_regime,
        bear_sitout_regime=bear_sitout_regime,
        bear_sitout_slope_regime=bear_sitout_slope_regime,
        profile=profile,
    )

    bars_by_sym = _load_adjusted_daily_bars(
        storage_root, wanted_symbols, provider=provider
    )
    ema_windows = (trail_ema,) if trail_mode is None and trail_ema is not None else ()
    series_map = {
        sym: prepare_symbol_series(bars, ema_windows=ema_windows)
        for sym, bars in bars_by_sym.items()
        if len(bars) >= 65
    }
    cross_section = _compute_daily_cross_section(series_map)
    all_dates = cross_section[0]
    membership = evaluation_membership(
        storage_root,
        universe_scope,
        start=start_date or all_dates[0],
        end=end_date or all_dates[-1],
    )
    sector_map = (
        load_sector_map(storage_root, universe=universe)
        if risk_policy is not None or require_top_sector_pct is not None
        else None
    )
    event_evidence = (
        load_event_blackout_evidence(storage_root, symbols=set(series_map))
        if risk_policy is not None and risk_policy.earnings_blackout_enabled
        else None
    )
    return_series = (
        build_return_series(
            {
                symbol: {bar.session: bar.close for bar in data.bars}
                for symbol, data in series_map.items()
            },
            lookback=risk_policy.correlation_lookback,
        )
        if risk_policy is not None
        else None
    )
    isin_by_symbol = (
        _symbol_isin_map(storage_root, set(series_map)) if intraday_tiebreak_1m else {}
    )
    intraday_resolver: IntradayResolver | None = None
    if intraday_tiebreak_1m:

        def _resolve_retained_1m(
            symbol: str, session: date
        ) -> Sequence[IntradayBar] | None:
            return load_retained_one_minute_bars(
                storage_root,
                symbol,
                session,
                isin_by_symbol=isin_by_symbol,
            )

        intraday_resolver = _resolve_retained_1m

    perf_window_start = start_date or (all_dates[0] if all_dates else None)
    perf_window_end = end_date or (all_dates[-1] if all_dates else None)
    cost_arm = f"round_trip_cost_{cost_bps:g}_bps"
    if slippage_bps:
        cost_arm += f"_plus_slippage_{slippage_bps:g}_bps"
    base_perf_provenance: dict[str, object] = {
        "engine": "walkforward_eval",
        "engine_profile": profile or "custom_profile",
        "universe_scope": universe_scope,
        "cost_arm": cost_arm,
        "returns_basis": "net_after_modeled_round_trip_cost_and_slippage",
        "returns_after_cost_arm": True,
        "requested_window": [
            perf_window_start.isoformat() if perf_window_start else None,
            perf_window_end.isoformat() if perf_window_end else None,
        ],
        "configuration": {
            "cost_bps": cost_bps,
            "slippage_bps": slippage_bps,
            "target_r": target_r,
            "max_hold_sessions": max_hold,
            "trail_ema": trail_ema,
            "trail_mode": trail_mode,
            "breakeven_at_r": breakeven_at_r,
            "rf_annual_pct": rf_annual_pct,
        },
    }
    strategy_reports: dict[str, object] = {}
    for name in strategies:
        report = _evaluate_strategy(
            name,
            series_map,
            cross_section,
            split_date=split_date,
            cost_bps=cost_bps,
            target_r=target_r,
            max_hold=max_hold,
            trail_ema=trail_ema,
            trail_mode=trail_mode,
            slippage_bps=slippage_bps,
            start_date=start_date,
            end_date=end_date,
            intraday_resolver=intraday_resolver,
            membership=membership,
            sector_map=sector_map,
            require_top_sector_pct=require_top_sector_pct,
            breakeven_at_r=breakeven_at_r,
            min_atr_pct=min_atr_pct,
            bull_trend_regime=bull_trend_regime,
            bear_sitout_regime=bear_sitout_regime,
            bear_sitout_slope_regime=bear_sitout_slope_regime,
            performance_provenance={
                **base_perf_provenance,
                "strategy": name,
            },
            rf_annual_pct=rf_annual_pct,
        )
        if max_slots is not None:
            trades, collect_counts = _collect_strategy_trades_with_counts(
                name,
                series_map,
                cross_section,
                cost_bps=cost_bps,
                target_r=target_r,
                max_hold=max_hold,
                trail_ema=trail_ema,
                trail_mode=trail_mode,
                slippage_bps=slippage_bps,
                start_date=start_date,
                end_date=end_date,
                intraday_resolver=intraday_resolver,
                membership=membership,
                sector_map=sector_map,
                require_top_sector_pct=require_top_sector_pct,
                breakeven_at_r=breakeven_at_r,
                min_atr_pct=min_atr_pct,
                bull_trend_regime=bull_trend_regime,
                bear_sitout_regime=bear_sitout_regime,
                bear_sitout_slope_regime=bear_sitout_slope_regime,
            )
            trades = _window_exit_trades(
                trades,
                series_map,
                end_date=end_date,
                cost_bps=cost_bps,
                slippage_bps=slippage_bps,
            )
            closes_by_symbol = (
                {
                    sym: {b.session: b.close for b in s.bars}
                    for sym, s in series_map.items()
                }
                if series_map
                else None
            )
            all_sessions = (
                [
                    d
                    for d in all_dates
                    if (start_date is None or d >= start_date)
                    and (end_date is None or d <= end_date)
                ]
                if closes_by_symbol is not None
                else None
            )
            report["portfolio"] = simulate_portfolio(
                trades,
                max_slots=max_slots,
                risk_per_trade_pct=risk_per_trade_pct,
                ranking_key=ranking_key,
                capital_inr=capital_inr,
                risk_policy=risk_policy,
                sectors=sector_map,
                returns=return_series,
                event_evidence=event_evidence,
                closes_by_symbol=closes_by_symbol,
                all_sessions=all_sessions,
                monte_carlo_runs=monte_carlo_runs,
                mc_seed=mc_seed,
                rf_annual_pct=rf_annual_pct,
                min_trades_per_year_warn=min_trades_per_year_warn,
                window_start=start_date or all_dates[0],
                window_end=end_date or all_dates[-1],
                performance_provenance={
                    **base_perf_provenance,
                    "strategy": name,
                    "portfolio": {
                        "max_slots": max_slots,
                        "risk_per_trade_pct": risk_per_trade_pct,
                        "ranking_key": ranking_key,
                        "risk_scaling": (
                            risk_policy.risk_scaling
                            if risk_policy is not None
                            else "fixed"
                        ),
                    },
                },
                benchmark_universe=universe,
            )
            funnel = cast(
                dict[str, object],
                report["portfolio"].get("filter_funnel") or {},
            )
            funnel["raw_breakouts"] = collect_counts["raw_breakouts"]
            funnel["simulated_trades"] = collect_counts["simulated_trades"]
            funnel["warmup_excluded_sessions"] = collect_counts.get(
                "warmup_excluded_sessions", 0
            )
            funnel["after_sector_leadership"] = collect_counts.get(
                "after_sector_leadership", len(trades)
            )
            funnel["insufficient_history_stage2"] = collect_counts.get(
                "insufficient_history_stage2", 0
            )
            if "staged_investable" in collect_counts:
                funnel["staged_candidates"] = collect_counts["staged_candidates"]
                funnel["staged_watch_touched"] = collect_counts["staged_watch_touched"]
                funnel["staged_investable"] = collect_counts["staged_investable"]
                funnel["staged_zero_firing"] = collect_counts["staged_investable"] == 0
            funnel["stages"] = [
                {
                    "stage": "raw_breakouts",
                    "count": collect_counts["raw_breakouts"],
                    "retained_pct": 100.0
                    if collect_counts["raw_breakouts"] > 0
                    else None,
                },
                {
                    "stage": "simulated_trades",
                    "count": collect_counts["simulated_trades"],
                    "retained_pct": _retained_pct(
                        collect_counts["simulated_trades"],
                        collect_counts["raw_breakouts"],
                    ),
                },
                {
                    "stage": "after_sector_leadership",
                    "count": collect_counts.get("after_sector_leadership", len(trades)),
                    "retained_pct": _retained_pct(
                        collect_counts.get("after_sector_leadership", len(trades)),
                        collect_counts["simulated_trades"],
                    ),
                },
                *cast(list[object], funnel.get("stages") or []),
            ]
        strategy_reports[name] = report

    assumptions = _execution_assumptions(
        cost_bps=cost_bps,
        slippage_bps=slippage_bps,
        target_r=target_r,
        max_hold=max_hold,
        trail_ema=trail_ema,
        trail_mode=trail_mode,
        max_slots=max_slots,
        risk_per_trade_pct=risk_per_trade_pct,
        ranking_key=ranking_key,
        intraday_tiebreak_1m=intraday_tiebreak_1m,
        window_semantics=(
            "MARK_TO_MARKET_AT_END_DATE" if end_date is not None else "FULL_TRADE"
        ),
        breakeven_at_r=breakeven_at_r,
        bull_trend_regime=bull_trend_regime,
        bear_sitout_regime=bear_sitout_regime,
        bear_sitout_slope_regime=bear_sitout_slope_regime,
        profile=profile,
        strategies=strategies,
    )
    if sector_map is not None:
        assumptions["industry_grouping"] = (
            "CURRENT_SNAPSHOT_STATIC_MAP "
            "(grouping not point-in-time; returns are point-in-time)"
        )
    if risk_policy is not None:
        assumptions["risk_policy"] = {
            "require_healthy_regime": risk_policy.require_healthy_regime,
            "allow_unfiltered": risk_policy.allow_unfiltered,
            "allow_extended_breadth": risk_policy.allow_extended_breadth,
            "allow_bull_trend": risk_policy.allow_bull_trend,
            "max_sector_positions": risk_policy.max_sector_positions,
            "max_correlation": risk_policy.max_correlation,
            "correlation_lookback": risk_policy.correlation_lookback,
            "max_heat_pct": risk_policy.max_heat_pct,
            "risk_scaling": risk_policy.risk_scaling,
            "enforce_cash_cap": risk_policy.enforce_cash_cap,
            "max_position_pct": risk_policy.max_position_pct,
            "min_stop_pct": risk_policy.min_stop_pct,
            "earnings_blackout_enabled": risk_policy.earnings_blackout_enabled,
            "earnings_blackout_sessions": risk_policy.earnings_blackout_sessions,
            "event_evidence_available": (
                None if event_evidence is None else event_evidence.available
            ),
        }
    membership_basis = "EXPLICIT_SELECTION" if symbols is not None else membership.basis
    provenance: dict[str, object] = {
        "provider": provider,
        "adjustment_basis": _ADJUSTMENT_BASIS[provider],
        "raw_bar_range": (
            f"{all_dates[0].isoformat()}..{all_dates[-1].isoformat()}"
            if all_dates
            else None
        ),
        "evaluation_window": (
            f"{start_date.isoformat() if start_date else (all_dates[0].isoformat() if all_dates else '-')}"
            f"..{end_date.isoformat() if end_date else (all_dates[-1].isoformat() if all_dates else '-')}"
        ),
        "symbol_count": len(series_map),
        "membership_basis": membership_basis,
        "membership_identity_sha256": membership.identity_sha256,
        "membership_reason": membership.reason,
        "membership_snapshot_count": len(membership.snapshots),
    }

    return {
        "schema": WALKFORWARD_EVAL_SCHEMA,
        "generated_at": datetime.now(UTC).isoformat(),
        "universe_scope": universe_scope,
        "symbols_evaluated": len(series_map),
        "window_start": all_dates[0].isoformat() if all_dates else None,
        "window_end": all_dates[-1].isoformat() if all_dates else None,
        "split_date": split_date.isoformat(),
        "data_provenance": provenance,
        "execution_assumptions": assumptions,
        "strategies": strategy_reports,
    }


def _portfolio_metric_lines(name: str, portfolio: dict[str, object]) -> list[str]:
    lines: list[str] = []
    sqn_val = portfolio.get("sqn")
    if isinstance(sqn_val, (int, float)):
        lines.append(f"{name:<28} {'SQN':<14} {float(sqn_val):.2f}")
    mtm_val = portfolio.get("mtm")
    if isinstance(mtm_val, dict):
        sharpe_val = cast(dict[str, object], mtm_val).get("sharpe")
        if isinstance(sharpe_val, (int, float)):
            lines.append(f"{name:<28} {'SHARPE':<14} {float(sharpe_val):.2f}")
    return lines


def _fmt_optional(value: object, digits: int = 2, suffix: str = "") -> str:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f"{float(value):.{digits}f}{suffix}"
    return "n/a"


def _canonical_metric_lines(name: str, contract: dict[str, object]) -> list[str]:
    metrics = cast(dict[str, object], contract.get("metrics") or {})
    provenance = cast(dict[str, object], contract.get("provenance") or {})
    unavailable = cast(dict[str, list[str]], contract.get("unavailable") or {})
    status = contract.get("status")
    scope = contract.get("scope")
    lines = [
        f"{name:<28} canonical {scope} {status} | CAGR "
        f"{_fmt_optional(metrics.get('cagr_pct'), 2, '%')} total "
        f"{_fmt_optional(metrics.get('total_return_pct'), 2, '%')} maxDD "
        f"{_fmt_optional(metrics.get('max_drawdown_pct'), 2, '%')} Sharpe "
        f"{_fmt_optional(metrics.get('sharpe_ratio'), 3)} Sortino "
        f"{_fmt_optional(metrics.get('sortino_ratio'), 3)} Calmar "
        f"{_fmt_optional(metrics.get('calmar_ratio'), 3)}"
    ]
    rf = cast(dict[str, object], provenance.get("risk_free") or {})
    bench = cast(dict[str, object], contract.get("benchmark_relative") or {})
    active = ""
    if bench.get("status") == "AVAILABLE":
        active = (
            f" alpha {_fmt_optional(bench.get('alpha_annualized_pct'), 2, '%')} "
            f"beta {_fmt_optional(bench.get('beta'), 3)} TE "
            f"{_fmt_optional(bench.get('tracking_error_annualized_pct'), 2, '%')}"
        )
    else:
        active = f" benchmark {bench.get('reason')}"
    lines.append(
        f"{name:<28} canonical trades closed "
        f"{_fmt_optional(metrics.get('closed_trades'), 0)} win% "
        f"{_fmt_optional(metrics.get('win_rate_pct'), 2)} PF "
        f"{_fmt_optional(metrics.get('profit_factor'), 2)} expectancyR "
        f"{_fmt_optional(metrics.get('expectancy_r'), 3)} largestLossR "
        f"{_fmt_optional(metrics.get('largest_losing_trade_r'), 3)} lossStreak "
        f"{_fmt_optional(metrics.get('longest_losing_streak_trades'), 0)} | "
        f"RF {_fmt_optional(rf.get('rf_annual_pct'), 1, '%')} "
        f"basis {rf.get('rf_basis') or 'n/a'}{active}"
    )
    missing_daily = [
        key
        for key in ("cagr_pct", "max_drawdown_pct", "time_in_market_pct")
        if metrics.get(key) is None
    ]
    if missing_daily and scope == "ACCOUNT":
        reasons = sorted(
            {reason for key in missing_daily for reason in unavailable.get(key, [])}
        )
        lines.append(
            f"{name:<28} canonical unavailable daily fields: "
            f"{','.join(missing_daily)} reason {','.join(reasons) or 'n/a'}"
        )
    return lines


def format_walkforward_table(  # noqa: C901 - fixed compact report template
    report: dict[str, object],
) -> str:
    """Render compact ASCII comparison table of walk-forward evaluation results."""
    provenance = cast(dict[str, object], report.get("data_provenance") or {})
    lines = [
        f"WALK-FORWARD EVALUATION ({report['schema']}) — {report['universe_scope']} | "
        f"{report['window_start']}..{report['window_end']} (split {report['split_date']})",
    ]
    if provenance.get("membership_basis") == "CURRENT_SNAPSHOT_SURVIVORSHIP_BIASED":
        lines.append(
            "WARNING: CURRENT_SNAPSHOT_SURVIVORSHIP_BIASED — this window predates "
            "the retained universe snapshot and is not point-in-time membership."
        )
    lines.extend(
        [
            "-" * 96,
            f"{'STRATEGY':<28} {'SPLIT':<14} {'N':>5} {'WIN%':>7} "
            f"{'AVG_R':>8} {'TOT_R':>8} {'PF':>6} {'MAX_DD':>8}",
            "-" * 96,
        ]
    )
    raw_strategies = report.get("strategies")
    if not isinstance(raw_strategies, dict):
        return "\n".join(lines)
    strategies = cast(dict[str, object], raw_strategies)
    for name, raw_data in strategies.items():
        if not isinstance(raw_data, dict):
            continue
        data = cast(dict[str, object], raw_data)
        for split_key, label in (
            ("overall", "OVERALL"),
            ("in_sample", "IN_SAMPLE"),
            ("out_of_sample", "OUT_OF_SAMPLE"),
        ):
            raw_m = data.get(split_key)
            if not isinstance(raw_m, dict):
                continue
            m = cast(dict[str, object], raw_m)
            wr_val = m.get("win_rate_pct")
            ar_val = m.get("avg_net_r")
            tr_val = m.get("total_net_r")
            pf_val = m.get("profit_factor")
            dd_val = m.get("max_drawdown_r")
            wr = (
                f"{float(cast(float, wr_val)):.1f}%"
                if isinstance(wr_val, (int, float))
                else "-"
            )
            ar = (
                f"{float(cast(float, ar_val)):+.3f}"
                if isinstance(ar_val, (int, float))
                else "-"
            )
            tr = (
                f"{float(cast(float, tr_val)):+.1f}"
                if isinstance(tr_val, (int, float))
                else "-"
            )
            pf = (
                f"{float(cast(float, pf_val)):.2f}"
                if isinstance(pf_val, (int, float))
                else "-"
            )
            dd = (
                f"{float(cast(float, dd_val)):+.1f}"
                if isinstance(dd_val, (int, float))
                else "-"
            )
            trades_cnt = m.get("trades", 0)
            lines.append(
                f"{name:<28} {label:<14} {trades_cnt!s:>5} "
                f"{wr:>7} {ar:>8} {tr:>8} {pf:>6} {dd:>8}"
            )
        raw_portfolio = data.get("portfolio")
        if isinstance(raw_portfolio, dict):
            portfolio = cast(dict[str, object], raw_portfolio)
            ret_val = portfolio.get("compounded_return_pct")
            ret = (
                f"{float(cast(float, ret_val)):+.1f}%"
                if isinstance(ret_val, (int, float))
                else "-"
            )
            dd_val = portfolio.get("max_drawdown_pct")
            dd = (
                f"{float(cast(float, dd_val)):+.1f}%"
                if isinstance(dd_val, (int, float))
                else "-"
            )
            pnl_val = portfolio.get("net_pnl_inr")
            pnl = (
                f"₹{float(cast(float, pnl_val)):+,.0f}"
                if isinstance(pnl_val, (int, float))
                else "-"
            )
            lines.append(
                f"{name:<28} {'PORTFOLIO':<14} "
                f"{portfolio.get('trades_taken', 0)!s:>5} "
                f"{ret:>7} {'':>8} {portfolio.get('total_net_r', 0)!s:>8} "
                f"{portfolio.get('profit_factor') or '-':>6} {dd:>8} "
                f"{pnl:>14} (slots {portfolio.get('max_slots')}, skipped "
                f"{portfolio.get('trades_skipped_slot_cap', 0)}, risk "
                f"{portfolio.get('risk_per_trade_pct')}%)"
            )
            lines.extend(_portfolio_metric_lines(name, portfolio))
            contract = portfolio.get("performance_contract")
            if isinstance(contract, dict):
                lines.extend(
                    _canonical_metric_lines(
                        name,
                        cast(dict[str, object], contract),
                    )
                )
        contract = data.get("performance_contract")
        if not isinstance(contract, dict):
            raw_overall = data.get("overall")
            if isinstance(raw_overall, dict):
                contract = cast(dict[str, object], raw_overall).get(
                    "performance_contract"
                )
        if isinstance(contract, dict):
            lines.extend(
                _canonical_metric_lines(name, cast(dict[str, object], contract))
            )
    lines.append(
        "Canonical backtest-performance@v1: signed drawdown; account CAGR "
        "365.25/inclusive calendar days; daily risk 252 sessions/year sample "
        "stdev; RF basis and legacy field conventions printed; nulls carry reasons."
    )
    return "\n".join(lines)


def _build_cli_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--storage-root", required=True)
    parser.add_argument("--provider", choices=_PROVIDER_IDS)
    parser.add_argument(
        "--universe", choices=("NIFTY_500", "NIFTY_200"), default="NIFTY_500"
    )
    parser.add_argument(
        "--profile",
        choices=tuple(_WALKFORWARD_PROFILES.keys()),
        default="default",
    )
    parser.add_argument("--start-date")
    parser.add_argument("--end-date")
    parser.add_argument("--capital-inr", type=float, default=1_000_000.0)
    parser.add_argument("--intraday-tiebreak-1m", action="store_true")
    parser.add_argument("--split-date", default=DEFAULT_SPLIT_DATE.isoformat())
    parser.add_argument("--cost-bps", type=float, default=DEFAULT_COST_BPS)
    parser.add_argument("--slippage-bps", type=float, default=0.0)
    parser.add_argument("--target-r", type=float, default=None)
    parser.add_argument("--max-hold", type=int, default=None)
    parser.add_argument(
        "--trail-ema",
        "--trailing-ema",
        dest="trail_ema",
        type=int,
        default=None,
    )
    parser.add_argument("--trail-mode", choices=_TRAIL_MODES, default=None)
    parser.add_argument("--strategies", nargs="+", default=None)
    parser.add_argument("--max-slots", type=int, default=None)
    parser.add_argument("--risk-per-trade", type=float, default=None)
    parser.add_argument("--ranking", choices=_RANKING_KEYS, default=None)
    parser.add_argument("--max-sector-positions", type=int, default=None)
    parser.add_argument("--max-correlation", type=float, default=None)
    parser.add_argument("--correlation-lookback", type=int, default=60)
    parser.add_argument("--max-heat-pct", type=float, default=None)
    parser.add_argument("--enforce-cash-cap", action="store_true", default=None)
    parser.add_argument("--max-position-pct", type=float, default=None)
    parser.add_argument("--min-stop-pct", type=float, default=None)
    parser.add_argument("--earnings-blackout", action="store_true")
    parser.add_argument("--allow-unfiltered", action="store_true")
    parser.add_argument("--allow-extended-breadth", action="store_true")
    parser.add_argument("--bull-trend-regime", action="store_true")
    parser.add_argument("--bear-sitout-regime", action="store_true")
    parser.add_argument("--bear-sitout-slope-regime", action="store_true")
    parser.add_argument("--disable-risk-controls", action="store_true")
    parser.add_argument("--risk-scaling", choices=("fixed", "dynamic"), default=None)
    parser.add_argument("--dd-throttle-1", type=float, default=None)
    parser.add_argument("--dd-throttle-2", type=float, default=None)
    parser.add_argument("--monte-carlo-runs", type=int, default=0)
    parser.add_argument("--mc-seed", type=int, default=42)
    parser.add_argument("--rf-annual-pct", type=float, default=6.5)
    parser.add_argument("--min-trades-per-year-warn", type=int, default=12)
    parser.add_argument("--require-top-sector-pct", type=float, default=None)
    parser.add_argument("--breakeven-at-r", type=float, default=None)
    parser.add_argument("--min-atr-pct", type=float, default=None)
    parser.add_argument("--output", choices=("table", "json"), default="table")
    return parser


def _resolve_cli_option(
    args: argparse.Namespace, key: str, profile_cfg: dict[str, object]
) -> Any:
    val = getattr(args, key)
    return profile_cfg[key] if val is None else val


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for zero-look-ahead walk-forward evaluation."""
    args = _build_cli_parser().parse_args(list(argv) if argv is not None else None)
    profile_name = str(args.profile)
    cfg = _WALKFORWARD_PROFILES[profile_name]
    bull_trend = bool(args.bull_trend_regime) or bool(cfg["bull_trend_regime"])
    bear_sitout = bool(args.bear_sitout_regime) or bool(
        cfg.get("bear_sitout_regime", False)
    )
    bear_sitout_slope = bool(args.bear_sitout_slope_regime) or bool(
        cfg.get("bear_sitout_slope_regime", False)
    )
    allow_bull = bool(args.bull_trend_regime) or bool(cfg["allow_bull_trend"])
    risk_policy = (
        None
        if args.disable_risk_controls
        else RiskPolicy(
            require_healthy_regime=True,
            allow_unfiltered=args.allow_unfiltered,
            allow_extended_breadth=args.allow_extended_breadth,
            allow_bull_trend=allow_bull,
            max_sector_positions=cast(
                int | None, _resolve_cli_option(args, "max_sector_positions", cfg)
            ),
            max_correlation=cast(
                float | None, _resolve_cli_option(args, "max_correlation", cfg)
            ),
            correlation_lookback=args.correlation_lookback,
            max_heat_pct=cast(
                float | None, _resolve_cli_option(args, "max_heat_pct", cfg)
            ),
            earnings_blackout_enabled=args.earnings_blackout,
            risk_scaling=_resolve_cli_option(args, "risk_scaling", cfg),
            dd_throttle_1_pct=float(_resolve_cli_option(args, "dd_throttle_1", cfg)),
            dd_throttle_2_pct=float(_resolve_cli_option(args, "dd_throttle_2", cfg)),
            enforce_cash_cap=bool(_resolve_cli_option(args, "enforce_cash_cap", cfg)),
            max_position_pct=cast(
                float | None, _resolve_cli_option(args, "max_position_pct", cfg)
            ),
            min_stop_pct=cast(
                float | None, _resolve_cli_option(args, "min_stop_pct", cfg)
            ),
        )
    )
    cfg_strategies = cfg.get("strategies")
    strategies_arg = (
        tuple(args.strategies)
        if args.strategies is not None
        else (
            tuple(cast(Sequence[str], cfg_strategies))
            if cfg_strategies is not None
            else tuple(STRATEGY_DESCRIPTIONS.keys())
        )
    )
    report = run_walkforward_evaluation(
        Path(args.storage_root).resolve(),
        provider=args.provider,
        universe=args.universe,
        split_date=date.fromisoformat(args.split_date),
        cost_bps=args.cost_bps,
        slippage_bps=args.slippage_bps,
        target_r=float(_resolve_cli_option(args, "target_r", cfg)),
        max_hold=int(_resolve_cli_option(args, "max_hold", cfg)),
        trail_ema=cast(int | None, _resolve_cli_option(args, "trail_ema", cfg)),
        trail_mode=cast(str | None, _resolve_cli_option(args, "trail_mode", cfg)),
        max_slots=cast(int | None, _resolve_cli_option(args, "max_slots", cfg)),
        risk_per_trade_pct=float(_resolve_cli_option(args, "risk_per_trade", cfg)),
        ranking_key=str(_resolve_cli_option(args, "ranking", cfg)),
        capital_inr=args.capital_inr,
        start_date=(
            None if args.start_date is None else date.fromisoformat(args.start_date)
        ),
        end_date=None if args.end_date is None else date.fromisoformat(args.end_date),
        intraday_tiebreak_1m=args.intraday_tiebreak_1m,
        strategies=strategies_arg,
        monte_carlo_runs=args.monte_carlo_runs,
        mc_seed=args.mc_seed,
        rf_annual_pct=args.rf_annual_pct,
        min_trades_per_year_warn=args.min_trades_per_year_warn,
        breakeven_at_r=cast(
            float | None, _resolve_cli_option(args, "breakeven_at_r", cfg)
        ),
        require_top_sector_pct=args.require_top_sector_pct,
        min_atr_pct=args.min_atr_pct,
        bull_trend_regime=bull_trend,
        bear_sitout_regime=bear_sitout,
        bear_sitout_slope_regime=bear_sitout_slope,
        profile=None if profile_name == "default" else profile_name,
        risk_policy=risk_policy,
    )
    if args.output == "json":
        print(json.dumps(report, indent=2))
    else:
        print(format_walkforward_table(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
