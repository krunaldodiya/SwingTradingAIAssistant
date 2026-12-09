"""Calendar-aware monthly portfolio reports and complete signal evidence.

The evaluator exposes strategy trades; this module turns them into the owner's
required report shape: one folder per month, actual 10-slot portfolio equity,
monthly start/end/return, loss attribution, and every signal detail.
"""

from __future__ import annotations

import argparse
import json
from calendar import monthrange
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Final

from . import walkforward_eval as wf

REPORT_SCHEMA: Final = "swing-walkforward-month-report@v1"
DEFAULT_CAPITAL_INR: Final = 1_000_000.0
DEFAULT_MAX_SLOTS: Final = 10
DEFAULT_TARGET_R: Final = 3.0
DEFAULT_MAX_HOLD: Final = 40
_MONTHS: Final = tuple(f"{month:02d}" for month in range(1, 13))


def _money(value: float) -> str:
    return f"₹{value:,.2f}"


def _pct(value: float) -> str:
    return f"{value:+.2f}%"


@dataclass(frozen=True, slots=True)
class MonthEquity:
    month: str
    start_equity: float
    end_equity: float
    return_pct: float

    @property
    def as_dict(self) -> dict[str, object]:
        return {
            "month": self.month,
            "start_equity": round(self.start_equity, 2),
            "end_equity": round(self.end_equity, 2),
            "return_pct": round(self.return_pct, 2),
        }


def _mark_net_r(trade: wf.SimulatedTrade, close: float) -> float:
    risk = trade.entry_price - trade.stop_price
    if risk <= 0:
        return 0.0
    cost_r = (wf.DEFAULT_COST_BPS / 10_000.0) * trade.entry_price / risk
    return (close - trade.entry_price) / risk - cost_r


def taken_trades(trades: Sequence[wf.SimulatedTrade]) -> set[wf.SimulatedTrade]:
    """Return the deterministic 10-slot selection set for a signal cohort."""
    ordered = sorted(
        trades, key=lambda trade: (trade.entry_session, -trade.rs_score, trade.symbol)
    )
    by_day: dict[date, list[wf.SimulatedTrade]] = defaultdict(list)
    for trade in ordered:
        by_day[trade.entry_session].append(trade)
    days = sorted(
        {trade.entry_session for trade in trades}
        | {trade.exit_session for trade in trades}
    )
    active: list[wf.SimulatedTrade] = []
    taken: set[wf.SimulatedTrade] = set()
    for day in days:
        # A slot vacated today was occupied at today's open.
        active = [trade for trade in active if trade.exit_session >= day]
        for trade in by_day.get(day, []):
            if len(active) >= DEFAULT_MAX_SLOTS:
                continue
            active.append(trade)
            taken.add(trade)
        active = [trade for trade in active if trade.exit_session > day]
    return taken


def simulate_calendar_portfolio(  # noqa: C901 - explicit month/day accounting
    trades: Sequence[wf.SimulatedTrade],
    closes: dict[str, dict[date, float]],
    *,
    year: int,
    end_date: date,
    risk_pct: float,
    max_slots: int = DEFAULT_MAX_SLOTS,
    starting_capital: float = DEFAULT_CAPITAL_INR,
) -> tuple[list[MonthEquity], float, int]:
    """Simulate one year and return month-end marked-to-market equity."""
    risk = risk_pct / 100.0
    ordered = sorted(
        trades, key=lambda trade: (trade.entry_session, -trade.rs_score, trade.symbol)
    )
    by_day: dict[date, list[wf.SimulatedTrade]] = defaultdict(list)
    for trade in ordered:
        by_day[trade.entry_session].append(trade)
    days = sorted(
        day
        for day in {trade.entry_session for trade in trades}
        | {trade.exit_session for trade in trades}
        if day <= end_date
    )
    by_month: dict[str, list[date]] = defaultdict(list)
    for day in days:
        by_month[f"{day.year}-{day.month:02d}"].append(day)
    active: list[tuple[wf.SimulatedTrade, float]] = []
    equity = 1.0
    last_snapshot = 1.0
    taken = 0
    rows: list[MonthEquity] = []
    month_names = (
        tuple(f"{year}-{month}" for month in _MONTHS[: end_date.month])
        if end_date.year == year and end_date.month != 12
        else tuple(f"{year}-{month}" for month in _MONTHS)
    )
    for month in month_names:
        month_start = last_snapshot
        month_days = by_month.get(month, [])
        for day in month_days:
            still: list[tuple[wf.SimulatedTrade, float]] = []
            for trade, entry_equity in active:
                if trade.exit_session < day:
                    equity += entry_equity * risk * trade.net_r
                else:
                    still.append((trade, entry_equity))
            active = still
            for trade in by_day.get(day, []):
                if len(active) >= max_slots:
                    continue
                active.append((trade, equity))
                taken += 1
            still = []
            for trade, entry_equity in active:
                if trade.exit_session <= day:
                    equity += entry_equity * risk * trade.net_r
                else:
                    still.append((trade, entry_equity))
            active = still
        month_number = int(month[-2:])
        calendar_end = min(
            end_date,
            date(year, month_number, monthrange(year, month_number)[1]),
        )
        mark_sessions = [
            session
            for series in closes.values()
            for session in series
            if session <= calendar_end
        ]
        if mark_sessions:
            mark_day = max(mark_sessions)
            unrealized = 0.0
            for trade, entry_equity in active:
                series = closes.get(trade.symbol, {})
                eligible = [session for session in series if session <= mark_day]
                if not eligible:
                    continue
                unrealized += (
                    entry_equity * risk * _mark_net_r(trade, series[max(eligible)])
                )
            last_snapshot = equity + unrealized
        rows.append(
            MonthEquity(
                month=month,
                start_equity=month_start * starting_capital,
                end_equity=last_snapshot * starting_capital,
                return_pct=(last_snapshot / month_start - 1.0) * 100.0,
            )
        )
    return rows, last_snapshot * starting_capital, taken


def _signal_row(trade: wf.SimulatedTrade, selected: bool) -> str:
    return (
        f"| {trade.signal_session} | {trade.symbol} | {trade.entry_session} | "
        f"{trade.entry_price:.2f} | {trade.stop_price:.2f} | "
        f"{trade.target_price:.2f} | {trade.exit_session} | {trade.exit_price:.2f} | "
        f"{trade.exit_reason} | {trade.gross_r:+.3f} | {trade.net_r:+.3f} | "
        f"{trade.regime_label} | {trade.rs_score:+.2f} | "
        f"{'TAKEN' if selected else 'SKIPPED'} | {trade.resolution_source} |"
    )


def _write_month_folder(  # noqa: C901 - multi-file report writer
    folder: Path,
    month: str,
    *,
    year: int,
    strategy_trades: dict[str, list[wf.SimulatedTrade]],
    selected_by_strategy: dict[str, set[wf.SimulatedTrade]],
    monthly_by_risk: dict[str, dict[str, list[MonthEquity]]],
) -> None:
    (folder / "signals").mkdir(mode=0o700, parents=True, exist_ok=True)
    (folder / "data").mkdir(mode=0o700, parents=True, exist_ok=True)
    summary = [
        f"# {month} Monthly Portfolio Summary",
        "",
        "Actual 10-slot portfolio, compounded, month-end marked to market.",
        "",
    ]
    for risk_label, strategies in monthly_by_risk.items():
        summary += [
            f"## {risk_label}% risk per trade",
            "",
            "| Strategy | Month | Starting equity | Ending equity | Portfolio return |",
            "|---|---|---:|---:|---:|",
        ]
        for name, rows in strategies.items():
            row = next((item for item in rows if item.month == month), None)
            if row is None:
                continue
            summary.append(
                f"| `{name}` | {month} | {_money(row.start_equity)} | "
                f"{_money(row.end_equity)} | {_pct(row.return_pct)} |"
            )
        summary.append("")
    (folder / "monthly-summary.md").write_text("\n".join(summary) + "\n")

    signal_index = [
        f"# {month} Signal Library",
        "",
        "| Strategy | Signals | Taken | Skipped | Taken net R | Skipped net R | Detail |",
        "|---|---:|---:|---:|---:|---:|---|",
    ]
    loss = [f"# {month} Loss and Profit Analysis", ""]
    for name, trades in strategy_trades.items():
        selected = selected_by_strategy[name]
        month_trades = [
            trade
            for trade in trades
            if f"{trade.signal_session.year}-{trade.signal_session.month:02d}" == month
        ]
        taken = [trade for trade in month_trades if trade in selected]
        skipped = [trade for trade in month_trades if trade not in selected]
        taken_r = sum(trade.net_r for trade in taken)
        skipped_r = sum(trade.net_r for trade in skipped)
        signal_index.append(
            f"| `{name}` | {len(month_trades)} | {len(taken)} | {len(skipped)} | "
            f"{taken_r:+.2f} | {skipped_r:+.2f} | [open](signals/{name}.md) |"
        )
        details = [
            f"# {name} — {month} Signals",
            "",
            wf.STRATEGY_DESCRIPTIONS[name],
            "",
            f"- Signals: {len(month_trades)}; taken: {len(taken)}; skipped: {len(skipped)}",
            f"- Taken net R: {taken_r:+.2f}; skipped net R: {skipped_r:+.2f}",
            "",
            "| Signal | Symbol | Entry | Entry ₹ | Stop ₹ | Target ₹ | Exit | Exit ₹ | Reason | Gross R | Net R | Regime | RS | Slot | Source |",
            "|---|---|---|---:|---:|---:|---|---:|---|---:|---:|---|---:|---|---|",
        ]
        details += [
            _signal_row(trade, trade in selected)
            for trade in sorted(
                month_trades, key=lambda trade: (trade.signal_session, trade.symbol)
            )
        ]
        (folder / "signals" / f"{name}.md").write_text("\n".join(details) + "\n")
        loss += [
            f"## `{name}`",
            "",
            f"- Signals {len(month_trades)}, taken {len(taken)}, skipped {len(skipped)}",
            f"- Taken net R **{taken_r:+.2f}**, skipped net R **{skipped_r:+.2f}**",
            "",
        ]
        by_reason: dict[str, list[wf.SimulatedTrade]] = defaultdict(list)
        for trade in month_trades:
            by_reason[trade.exit_reason].append(trade)
        if by_reason:
            loss += ["| Exit reason | Trades | Win % | Net R |", "|---|---:|---:|---:|"]
            for reason, group in sorted(by_reason.items()):
                wins = sum(1 for trade in group if trade.net_r > 0)
                loss.append(
                    f"| {reason} | {len(group)} | {wins / len(group) * 100:.1f}% | "
                    f"{sum(trade.net_r for trade in group):+.2f} |"
                )
            loss.append("")
        worst = sorted(taken, key=lambda trade: trade.net_r)[:10]
        if worst:
            loss += [
                "### 10 worst taken trades",
                "",
                "| Signal | Symbol | Exit | Net R | Regime | Reason |",
                "|---|---|---|---:|---|---|",
            ]
            for trade in worst:
                loss.append(
                    f"| {trade.signal_session} | {trade.symbol} | {trade.exit_session} | "
                    f"{trade.net_r:+.3f} | {trade.regime_label} | {trade.exit_reason} |"
                )
            loss.append("")
    (folder / "signals" / "README.md").write_text("\n".join(signal_index) + "\n")
    (folder / "loss-analysis.md").write_text("\n".join(loss) + "\n")
    (folder / "README.md").write_text(
        "\n".join(
            [
                f"# {month} Research Report",
                "",
                "| File | Purpose |",
                "|---|---|",
                "| [monthly-summary.md](monthly-summary.md) | 1% and 2% portfolio start/end/return |",
                "| [loss-analysis.md](loss-analysis.md) | taken vs skipped, exit reasons, worst trades |",
                "| [signals/README.md](signals/README.md) | all signal files |",
                "",
                "Every signal file contains full entry/stop/target/exit detail.",
                "",
            ]
        )
        + "\n"
    )
    payload = {
        "schema": REPORT_SCHEMA,
        "month": month,
        "signals": {
            name: [
                {
                    "signal_session": trade.signal_session.isoformat(),
                    "entry_session": trade.entry_session.isoformat(),
                    "exit_session": trade.exit_session.isoformat(),
                    "symbol": trade.symbol,
                    "entry_price": trade.entry_price,
                    "stop_price": trade.stop_price,
                    "target_price": trade.target_price,
                    "exit_price": trade.exit_price,
                    "exit_reason": trade.exit_reason,
                    "gross_r": trade.gross_r,
                    "net_r": trade.net_r,
                    "regime_label": trade.regime_label,
                    "rs_score": trade.rs_score,
                    "taken_by_10_slot": trade in selected_by_strategy[name],
                    "resolution_source": trade.resolution_source,
                }
                for trade in trades
                if f"{trade.signal_session.year}-{trade.signal_session.month:02d}"
                == month
            ]
            for name, trades in strategy_trades.items()
        },
    }
    (folder / "data" / "signals.json").write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n"
    )
    portfolio_payload = {
        risk_label: {
            name: [row.as_dict for row in rows if row.month == month]
            for name, rows in strategies.items()
        }
        for risk_label, strategies in monthly_by_risk.items()
    }
    (folder / "data" / "portfolio.json").write_text(
        json.dumps(portfolio_payload, indent=2, sort_keys=True) + "\n"
    )
    for path in folder.rglob("*"):
        path.chmod(0o700 if path.is_dir() else 0o600)


def generate_report_library(  # noqa: C901 - multi-year orchestration
    storage_root: Path,
    *,
    start_year: int,
    end_year: int,
    output_dir: Path,
    provider: str = "bharatstock",
    end_date: date | None = None,
    capital_inr: float = DEFAULT_CAPITAL_INR,
    max_slots: int = DEFAULT_MAX_SLOTS,
    target_r: float = DEFAULT_TARGET_R,
    max_hold: int = DEFAULT_MAX_HOLD,
) -> Path:
    """Generate one folder per month for the requested year range."""
    if start_year > end_year:
        raise ValueError("start_year must be on or before end_year")
    wanted, _ = wf.resolve_evaluation_symbols(storage_root, None)
    bars = wf.load_provider_daily_bars(storage_root, wanted, provider=provider)
    series = {
        symbol: wf.prepare_symbol_series(values)
        for symbol, values in bars.items()
        if len(values) >= 65
    }
    cross = wf.compute_daily_cross_section(series)
    closes = {
        symbol: {bar.session: bar.close for bar in data.bars}
        for symbol, data in series.items()
    }
    output_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    for child in output_dir.iterdir():
        if child.is_dir():
            for nested in sorted(child.rglob("*"), reverse=True):
                if nested.is_dir():
                    nested.rmdir()
                else:
                    nested.unlink()
            child.rmdir()
    index = [
        "# Swing Walk-Forward Report Library — Month Folders",
        "",
        "Every folder uses actual 10-slot portfolio equity (marked to market at month end).",
        "",
    ]
    for year in range(start_year, end_year + 1):
        year_start = date(year, 1, 1)
        year_end = date(year, 12, 31)
        if end_date is not None and year == end_year:
            year_end = min(year_end, end_date)
        strategy_trades: dict[str, list[wf.SimulatedTrade]] = {}
        selected: dict[str, set[wf.SimulatedTrade]] = {}
        for name in wf.STRATEGY_DESCRIPTIONS:
            trades = wf.collect_strategy_trades(
                name,
                series,
                cross,
                cost_bps=wf.DEFAULT_COST_BPS,
                target_r=target_r,
                max_hold=max_hold,
                start_date=year_start,
                end_date=year_end,
            )
            strategy_trades[name] = trades
            selected[name] = taken_trades(trades)
        monthly_by_risk: dict[str, dict[str, list[MonthEquity]]] = {
            "1": {},
            "2": {},
        }
        for risk_label, risk_pct in (("1", 1.0), ("2", 2.0)):
            for name, trades in strategy_trades.items():
                rows, _, _ = simulate_calendar_portfolio(
                    trades,
                    closes,
                    year=year,
                    end_date=year_end,
                    risk_pct=risk_pct,
                    max_slots=max_slots,
                    starting_capital=capital_inr,
                )
                monthly_by_risk[risk_label][name] = rows
        months = (
            [f"{year}-{month}" for month in _MONTHS[: year_end.month]]
            if year_end.year == year and year_end.month != 12
            else [f"{year}-{month}" for month in _MONTHS]
        )
        for month in months:
            _write_month_folder(
                output_dir / month,
                month,
                year=year,
                strategy_trades=strategy_trades,
                selected_by_strategy=selected,
                monthly_by_risk=monthly_by_risk,
            )
            index.append(f"- [{month}]({month}/README.md)")
    (output_dir / "README.md").write_text("\n".join(index) + "\n")
    (output_dir / "README.md").chmod(0o600)
    return output_dir


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--storage-root", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--start-year", type=int, required=True)
    parser.add_argument("--end-year", type=int, required=True)
    parser.add_argument("--end-date", type=date.fromisoformat)
    parser.add_argument("--provider", default="bharatstock")
    parser.add_argument("--capital-inr", type=float, default=DEFAULT_CAPITAL_INR)
    parser.add_argument("--max-slots", type=int, default=DEFAULT_MAX_SLOTS)
    parser.add_argument("--target-r", type=float, default=DEFAULT_TARGET_R)
    parser.add_argument("--max-hold", type=int, default=DEFAULT_MAX_HOLD)
    args = parser.parse_args(list(argv) if argv is not None else None)
    if not args.storage_root.is_absolute() or not args.output_dir.is_absolute():
        parser.error("storage root and output directory must be absolute")
    print(
        generate_report_library(
            args.storage_root,
            start_year=args.start_year,
            end_year=args.end_year,
            output_dir=args.output_dir,
            provider=args.provider,
            end_date=args.end_date,
            capital_inr=args.capital_inr,
            max_slots=args.max_slots,
            target_r=args.target_r,
            max_hold=args.max_hold,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
