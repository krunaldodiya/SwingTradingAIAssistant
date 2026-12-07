"""Zero-look-ahead, cost-aware walk-forward evaluator for swing research strategies."""

from __future__ import annotations

import argparse
import json
import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Final, cast

import pyarrow.parquet as _pyarrow_parquet  # pyright: ignore[reportMissingImports]

from ..market_data.historical_nifty_universe import read_historic_nifty_universe

WALKFORWARD_EVAL_SCHEMA: Final = "swing-walkforward-evaluation@v1"
DEFAULT_SPLIT_DATE: Final = date(2026, 7, 1)
DEFAULT_COST_BPS: Final = 25.0
DEFAULT_MAX_HOLD_SESSIONS: Final = 20
DEFAULT_TARGET_R: Final = 2.0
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


def _load_adjusted_daily_bars(
    storage_root: Path,
    symbols: set[str] | None = None,
) -> dict[str, list[DailyBar]]:
    adjusted_dir = storage_root / "adjusted_daily" / "provider=bharatstock"
    by_symbol: dict[str, dict[date, DailyBar]] = {}
    if not adjusted_dir.exists():
        return {}
    for pq_file in sorted(adjusted_dir.rglob("*.parquet")):
        try:
            table: Any = _PARQUET.read_table(pq_file)
            syms = table["symbol"].to_pylist()
            sessions = table["session"].to_pylist()
            opens = table["open"].to_pylist()
            highs = table["high"].to_pylist()
            lows = table["low"].to_pylist()
            closes = table["close"].to_pylist()
            vols = table["volume"].to_pylist()
        except (OSError, ValueError):
            continue
        for sym, sess, op, hi, lo, cl, vol in zip(
            syms, sessions, opens, highs, lows, closes, vols, strict=False
        ):
            if not isinstance(sym, str) or not isinstance(sess, date):
                continue
            if symbols is not None and sym not in symbols:
                continue
            by_symbol.setdefault(sym, {})[sess] = DailyBar(
                session=sess,
                open=float(op),
                high=float(hi),
                low=float(lo),
                close=float(cl),
                volume=int(vol),
            )
    return {
        sym: [bars_map[d] for d in sorted(bars_map)]
        for sym, bars_map in sorted(by_symbol.items())
    }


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


def prepare_symbol_series(bars: Sequence[DailyBar]) -> SymbolSeries:
    closes = [bar.close for bar in bars]
    return SymbolSeries(
        bars=tuple(bars),
        date_to_idx={bar.session: idx for idx, bar in enumerate(bars)},
        atr20=_rolling_atr20(bars),
        ret20=_rolling_return(closes, 20),
        ret60=_rolling_return(closes, 60),
        sma20=_rolling_sma(closes, 20),
        sma50=_rolling_sma(closes, 50),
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
    if idx < 119 or idx + 1 >= len(bars):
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


def _resolve_exit(
    bars: Sequence[DailyBar],
    entry_idx: int,
    stop: float,
    target: float,
    max_hold: int,
) -> tuple[int, float, str] | None:
    end_idx = min(len(bars) - 1, entry_idx + max_hold - 1)
    for k in range(entry_idx, end_idx + 1):
        prev_c = bars[k - 1].close
        cur = bars[k]
        if prev_c <= 0 or abs(cur.close - prev_c) / prev_c > _MAX_SINGLE_DAY_MOVE:
            return None
        if k == entry_idx and cur.open <= stop:
            return k, cur.open, "GAP_STOP"
        if cur.low <= stop:
            return k, stop, "STOP"
        if cur.high >= target:
            return k, target, "TARGET"
    return end_idx, bars[end_idx].close, "TIME_STOP"


def simulate_trade(
    symbol: str,
    sym_series: SymbolSeries,
    signal_idx: int,
    *,
    regime_label: str,
    cost_bps: float,
    target_r: float,
    max_hold: int,
) -> SimulatedTrade | None:
    bars = sym_series.bars
    atr = sym_series.atr20[signal_idx]
    if atr is None or atr <= 0 or signal_idx + 1 >= len(bars):
        return None
    entry_idx = signal_idx + 1
    entry_bar = bars[entry_idx]
    entry_price = entry_bar.open
    if entry_price <= 0:
        return None
    structural_stop = min(b.low for b in bars[max(0, signal_idx - 9) : signal_idx + 1])
    atr_cap_stop = entry_price - DEFAULT_MAX_STOP_ATR * atr
    stop_price = max(structural_stop, atr_cap_stop)
    risk = entry_price - stop_price
    if risk <= 0 or (risk / entry_price) > 0.15:
        return None
    target_price = entry_price + target_r * risk
    resolved = _resolve_exit(bars, entry_idx, stop_price, target_price, max_hold)
    if resolved is None:
        return None
    exit_idx, exit_price, exit_reason = resolved
    gross_r = (exit_price - entry_price) / risk
    round_trip_cost = (cost_bps / 10_000.0) * ((entry_price + exit_price) / 2.0)
    net_r = gross_r - (round_trip_cost / risk)
    return SimulatedTrade(
        symbol=symbol,
        signal_session=bars[signal_idx].session,
        entry_session=entry_bar.session,
        exit_session=bars[exit_idx].session,
        entry_price=round(entry_price, 2),
        stop_price=round(stop_price, 2),
        target_price=round(target_price, 2),
        exit_price=round(exit_price, 2),
        exit_reason=exit_reason,
        gross_r=round(gross_r, 4),
        net_r=round(net_r, 4),
        regime_label=regime_label,
    )


def summarize_trades(trades: Sequence[SimulatedTrade]) -> dict[str, object]:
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
    }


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
) -> dict[str, object]:
    all_dates, bm20_by_date, bm60_by_date, pct20_by_date, pct50_by_date = cross_section
    date_to_global_idx = {d: i for i, d in enumerate(all_dates)}
    trades: list[SimulatedTrade] = []

    for sym, sym_series in series_map.items():
        cooldown_until = -1
        for idx, bar in enumerate(sym_series.bars):
            if idx <= cooldown_until:
                continue
            g_idx = date_to_global_idx[bar.session]
            regime_label, healthy_regime = _regime_label_for_date(
                g_idx, all_dates, pct20_by_date, pct50_by_date
            )
            if strategy_name == "legacy_21d_bos":
                triggered = _legacy_21d_bos_signal(sym_series, idx)
            elif strategy_name == "leadership_20d_bo":
                triggered = _leadership_20d_signal(
                    sym_series,
                    idx,
                    bm20_by_date.get(bar.session),
                    bm60_by_date.get(bar.session),
                )
            else:
                triggered = healthy_regime and _leadership_20d_signal(
                    sym_series,
                    idx,
                    bm20_by_date.get(bar.session),
                    bm60_by_date.get(bar.session),
                )
            if not triggered:
                continue
            sim = simulate_trade(
                sym,
                sym_series,
                idx,
                regime_label=regime_label,
                cost_bps=cost_bps,
                target_r=target_r,
                max_hold=max_hold,
            )
            if sim is not None:
                trades.append(sim)
                cooldown_until = sym_series.date_to_idx.get(sim.exit_session, idx)

    is_trades = [t for t in trades if t.signal_session < split_date]
    oos_trades = [t for t in trades if t.signal_session >= split_date]
    regime_groups: dict[str, list[SimulatedTrade]] = {}
    for trade in trades:
        regime_groups.setdefault(trade.regime_label, []).append(trade)
    return {
        "strategy": strategy_name,
        "description": STRATEGY_DESCRIPTIONS[strategy_name],
        "overall": summarize_trades(trades),
        "in_sample": summarize_trades(is_trades),
        "out_of_sample": summarize_trades(oos_trades),
        "by_regime": {
            label: summarize_trades(group)
            for label, group in sorted(regime_groups.items())
        },
    }


def _resolve_eval_symbols(
    storage_root: Path, symbols: Sequence[str] | None
) -> tuple[set[str] | None, str]:
    if symbols is not None:
        return set(symbols), "EXPLICIT"
    try:
        universe = read_historic_nifty_universe(storage_root)
    except Exception:  # noqa: BLE001 - synthetic test stores may omit retained universe
        return None, "ALL_ADJUSTED"
    return set(universe.nifty200), "NIFTY_200"


def run_walkforward_evaluation(
    storage_root: Path,
    *,
    symbols: Sequence[str] | None = None,
    split_date: date = DEFAULT_SPLIT_DATE,
    cost_bps: float = DEFAULT_COST_BPS,
    target_r: float = DEFAULT_TARGET_R,
    max_hold: int = DEFAULT_MAX_HOLD_SESSIONS,
    strategies: Sequence[str] = tuple(STRATEGY_DESCRIPTIONS.keys()),
) -> dict[str, object]:
    """Run deterministic zero-look-ahead, cost-aware walk-forward evaluation."""
    if not storage_root.is_absolute():
        raise ValueError("storage_root must be absolute")
    if math.isnan(cost_bps) or cost_bps < 0:
        raise ValueError("cost_bps must be non-negative")
    unknown = [s for s in strategies if s not in STRATEGY_DESCRIPTIONS]
    if unknown:
        raise ValueError(f"unsupported strategies: {unknown}")

    wanted_symbols, universe_scope = _resolve_eval_symbols(storage_root, symbols)
    bars_by_sym = _load_adjusted_daily_bars(storage_root, wanted_symbols)
    series_map = {
        sym: prepare_symbol_series(bars)
        for sym, bars in bars_by_sym.items()
        if len(bars) >= 65
    }
    cross_section = _compute_daily_cross_section(series_map)
    all_dates = cross_section[0]

    strategy_reports = {
        name: _evaluate_strategy(
            name,
            series_map,
            cross_section,
            split_date=split_date,
            cost_bps=cost_bps,
            target_r=target_r,
            max_hold=max_hold,
        )
        for name in strategies
    }

    return {
        "schema": WALKFORWARD_EVAL_SCHEMA,
        "generated_at": datetime.now(UTC).isoformat(),
        "universe_scope": universe_scope,
        "symbols_evaluated": len(series_map),
        "window_start": all_dates[0].isoformat() if all_dates else None,
        "window_end": all_dates[-1].isoformat() if all_dates else None,
        "split_date": split_date.isoformat(),
        "execution_assumptions": {
            "entry_fill": "next_session_open",
            "intrabar_tie_break": "stop_before_target",
            "stop_cap_atr20": DEFAULT_MAX_STOP_ATR,
            "target_r": target_r,
            "max_hold_sessions": max_hold,
            "round_trip_cost_bps": cost_bps,
            "splice_guard_max_daily_move": _MAX_SINGLE_DAY_MOVE,
        },
        "strategies": strategy_reports,
    }


def format_walkforward_table(report: dict[str, object]) -> str:
    """Render compact ASCII comparison table of walk-forward evaluation results."""
    lines = [
        f"WALK-FORWARD EVALUATION ({report['schema']}) — {report['universe_scope']} | "
        f"{report['window_start']}..{report['window_end']} (split {report['split_date']})",
        "-" * 96,
        f"{'STRATEGY':<28} {'SPLIT':<14} {'N':>5} {'WIN%':>7} {'AVG_R':>8} {'TOT_R':>8} {'PF':>6} {'MAX_DD':>8}",
        "-" * 96,
    ]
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
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint for zero-look-ahead walk-forward evaluation."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--storage-root", required=True)
    parser.add_argument("--split-date", default=DEFAULT_SPLIT_DATE.isoformat())
    parser.add_argument("--cost-bps", type=float, default=DEFAULT_COST_BPS)
    parser.add_argument("--output", choices=("table", "json"), default="table")
    args = parser.parse_args(list(argv) if argv is not None else None)
    report = run_walkforward_evaluation(
        Path(args.storage_root).resolve(),
        split_date=date.fromisoformat(args.split_date),
        cost_bps=args.cost_bps,
    )
    if args.output == "json":
        print(json.dumps(report, indent=2))
    else:
        print(format_walkforward_table(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
