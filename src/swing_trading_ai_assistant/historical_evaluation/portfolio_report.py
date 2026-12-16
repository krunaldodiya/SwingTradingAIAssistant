"""Calendar-aware monthly portfolio reports and complete signal evidence.

The evaluator exposes strategy trades; this module turns them into the owner's
required report shape: one folder per month, actual 10-slot portfolio equity,
monthly start/end/return, loss attribution, and every signal detail.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
from calendar import monthrange
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Final, Literal

from ..market_data.historical_nifty_universe import read_historic_nifty_universe
from . import walkforward_eval as wf
from .portfolio_risk import (
    DEFAULT_DD_THROTTLE_1_PCT,
    DEFAULT_DD_THROTTLE_2_PCT,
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


@dataclass(frozen=True, slots=True)
class TradeSizing:
    entry_equity: float
    quantity: int
    capital_deployed: float
    risk_amount: float


def _universe_identity(storage_root: Path) -> dict[str, tuple[str, str]]:
    try:
        universe = read_historic_nifty_universe(storage_root)
    except Exception:  # noqa: BLE001 - synthetic stores may omit the snapshot
        return {}
    identity: dict[str, tuple[str, str]] = {}
    for raw_csv in (universe.nifty200_source_csv, universe.nifty100_source_csv):
        try:
            rows = csv.DictReader(io.StringIO(raw_csv.decode("utf-8")))
            for row in rows:
                symbol = str(row.get("Symbol", "")).strip()
                isin = str(row.get("ISIN Code", "")).strip()
                company = str(row.get("Company Name", "")).strip()
                if symbol and isin:
                    identity.setdefault(symbol, (isin, company))
        except (UnicodeError, csv.Error):
            continue
    return identity


def _exit_time_label(trade: wf.SimulatedTrade) -> str:
    if (
        trade.resolution_source == "1M_INTRADAY"
        and trade.exit_timestamp_ist is not None
    ):
        return trade.exit_timestamp_ist.strftime("%Y-%m-%d %H:%M IST")
    if trade.exit_reason in {"GAP_STOP", "GAP_TARGET"}:
        return f"{trade.exit_session} 09:15 IST"
    if trade.exit_reason in {
        "TIME_STOP",
        "WINDOW_END",
        "TRAIL_EMA_STOP",
        "TRAIL_SWING_HL",
    } or trade.exit_reason.startswith("TRAIL_LOW"):
        return f"{trade.exit_session} 15:30 IST"
    return f"{trade.exit_session} INTRADAY_UNKNOWN"


def _validated_risk_fraction(risk_pct: float) -> float:
    if isinstance(risk_pct, bool) or not math.isfinite(risk_pct) or risk_pct <= 0:
        raise ValueError("risk_pct must be finite and positive")
    return risk_pct / 100.0


def _cash_capped_risk_frac(
    trade: wf.SimulatedTrade,
    active: Sequence[tuple[wf.SimulatedTrade, float, float]],
    *,
    entry_base: float,
    equity: float,
    desired_risk_frac: float,
    risk_policy: RiskPolicy | None,
) -> tuple[float, str | None]:
    if risk_policy is None:
        return desired_risk_frac, None
    stop_pct = trade_stop_pct(trade.entry_price, trade.stop_price)
    if risk_policy.min_stop_pct is not None and (
        stop_pct is None or stop_pct < risk_policy.min_stop_pct
    ):
        return 0.0, "MIN_STOP_TOO_TIGHT"
    if not risk_policy.enforce_cash_cap and risk_policy.max_position_pct is None:
        return desired_risk_frac, None
    active_cost = sum(
        deployed_notional_at_cost(eb, pf, p.entry_price, p.stop_price)
        for p, eb, pf in active
    )
    pos_frac, _, cash_reason = cap_cash_equity_risk(
        entry_base=entry_base,
        equity=equity,
        desired_risk_frac=desired_risk_frac,
        entry_price=trade.entry_price,
        stop_price=trade.stop_price,
        active_deployed_cost=active_cost,
        enforce_cash_cap=risk_policy.enforce_cash_cap,
        max_position_pct=risk_policy.max_position_pct,
    )
    return pos_frac, cash_reason


def portfolio_sizing(
    trades: Sequence[wf.SimulatedTrade],
    *,
    risk_pct: float,
    max_slots: int,
    starting_capital: float,
    ranking_key: str = "rs_score",
    risk_policy: RiskPolicy | None = None,
) -> dict[wf.SimulatedTrade, TradeSizing]:
    """Reconstruct entry equity and position size for every selected trade."""
    risk = _validated_risk_fraction(risk_pct)
    ordered = wf.order_portfolio_trades(trades, ranking_key)
    by_day: dict[date, list[wf.SimulatedTrade]] = defaultdict(list)
    for trade in ordered:
        by_day[trade.entry_session].append(trade)
    days = sorted(
        {trade.entry_session for trade in trades}
        | {trade.exit_session for trade in trades}
    )
    active: list[tuple[wf.SimulatedTrade, float, float]] = []
    equity = 1.0
    sizing: dict[wf.SimulatedTrade, TradeSizing] = {}
    for day in days:
        still: list[tuple[wf.SimulatedTrade, float, float]] = []
        for trade, entry_equity, pos_frac in active:
            if trade.exit_session < day:
                equity += entry_equity * pos_frac * trade.net_r
            else:
                still.append((trade, entry_equity, pos_frac))
        active = still
        for trade in by_day.get(day, []):
            if len(active) >= max_slots:
                continue
            pos_frac, cash_reason = _cash_capped_risk_frac(
                trade,
                active,
                entry_base=equity,
                equity=equity,
                desired_risk_frac=risk,
                risk_policy=risk_policy,
            )
            if cash_reason is not None:
                continue
            risk_per_share = trade.entry_price - trade.stop_price
            risk_amount = equity * starting_capital * pos_frac
            quantity = (
                max(0, math.floor(risk_amount / risk_per_share))
                if risk_per_share > 0
                else 0
            )
            sizing[trade] = TradeSizing(
                entry_equity=equity * starting_capital,
                quantity=quantity,
                capital_deployed=quantity * trade.entry_price,
                risk_amount=risk_amount,
            )
            active.append((trade, equity, pos_frac))
        still = []
        for trade, entry_equity, pos_frac in active:
            if trade.exit_session <= day:
                equity += entry_equity * pos_frac * trade.net_r
            else:
                still.append((trade, entry_equity, pos_frac))
        active = still
    return sizing


def _mark_net_r(trade: wf.SimulatedTrade, close: float) -> float:
    risk = trade.entry_price - trade.stop_price
    if risk <= 0:
        return 0.0
    cost_r = (wf.DEFAULT_COST_BPS / 10_000.0) * trade.entry_price / risk
    return (close - trade.entry_price) / risk - cost_r


def taken_trades(
    trades: Sequence[wf.SimulatedTrade],
    *,
    max_slots: int = DEFAULT_MAX_SLOTS,
    ranking_key: str = "rs_score",
) -> set[wf.SimulatedTrade]:
    """Return the deterministic slot-capped selection set for a signal cohort."""
    ordered = wf.order_portfolio_trades(trades, ranking_key)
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
            if len(active) >= max_slots:
                continue
            active.append(trade)
            taken.add(trade)
        active = [trade for trade in active if trade.exit_session > day]
    return taken


def _release_calendar_positions(
    active: list[tuple[wf.SimulatedTrade, float, float]],
    *,
    equity: float,
    peak: float,
    exited_before: date,
    inclusive: bool,
) -> tuple[list[tuple[wf.SimulatedTrade, float, float]], float, float]:
    still: list[tuple[wf.SimulatedTrade, float, float]] = []
    for trade, entry_equity, pos_frac in active:
        exited = (
            trade.exit_session <= exited_before
            if inclusive
            else trade.exit_session < exited_before
        )
        if exited:
            equity += entry_equity * pos_frac * trade.net_r
            peak = max(peak, equity)
        else:
            still.append((trade, entry_equity, pos_frac))
    return still, equity, peak


def _month_names(
    first_year: int, last_year: int, end_date: date | None
) -> tuple[str, ...]:
    bound = (
        date(last_year, 12, 31)
        if end_date is None
        else min(date(last_year, 12, 31), end_date)
    )
    if bound < date(first_year, 1, 1):
        return ()
    return tuple(
        f"{yr}-{month}"
        for yr in range(first_year, bound.year + 1)
        for month in (_MONTHS[: bound.month] if yr == bound.year else _MONTHS)
    )


def simulate_calendar_portfolio(  # noqa: C901 - explicit month/day accounting
    trades: Sequence[wf.SimulatedTrade],
    closes: dict[str, dict[date, float]],
    *,
    year: int,
    end_date: date,
    risk_pct: float,
    max_slots: int = DEFAULT_MAX_SLOTS,
    starting_capital: float = DEFAULT_CAPITAL_INR,
    risk_policy: RiskPolicy | None = None,
    sectors: dict[str, str] | None = None,
    returns: dict[str, dict[date, float]] | None = None,
    event_evidence: EventBlackoutEvidence | None = None,
    ranking_key: str = "rs_score",
    start_year: int | None = None,
) -> tuple[list[MonthEquity], float, int, list[RiskRejection]]:
    """Simulate one year or continuous multi-year range at month-end MTM."""
    first_year = year if start_year is None else start_year
    if (
        type(first_year) is not int
        or type(year) is not int
        or not 1 <= first_year <= 9999
        or not 1 <= year <= 9999
    ):
        raise ValueError("start_year and year must be valid calendar years")
    if first_year > year:
        raise ValueError("start_year must be on or before year")
    if end_date < date(first_year, 1, 1):
        raise ValueError("end_date must be on or after start_year")
    risk = _validated_risk_fraction(risk_pct)
    dynamic = risk_policy is not None and risk_policy.risk_scaling == "dynamic"
    mtm_mode = dynamic and bool(closes)
    close_on = wf.close_lookup(closes if mtm_mode else None)
    ordered = wf.order_portfolio_trades(trades, ranking_key)
    by_day: dict[date, list[wf.SimulatedTrade]] = defaultdict(list)
    for trade in ordered:
        by_day[trade.entry_session].append(trade)
    trade_days = {trade.entry_session for trade in trades} | {
        trade.exit_session for trade in trades
    }
    if mtm_mode:
        trade_days |= {
            session
            for series in closes.values()
            for session in series
            if first_year <= session.year <= year
        }
    days = sorted(day for day in trade_days if day <= end_date)
    by_month: dict[str, list[date]] = defaultdict(list)
    for day in days:
        by_month[f"{day.year}-{day.month:02d}"].append(day)
    active: list[tuple[wf.SimulatedTrade, float, float]] = []
    equity = 1.0
    peak = 1.0
    peak_mtm = 1.0
    last_snapshot = 1.0
    taken = 0
    rejections: list[RiskRejection] = []
    rows: list[MonthEquity] = []
    month_names = _month_names(first_year, year, end_date)
    for month in month_names:
        month_start = last_snapshot
        month_days = by_month.get(month, [])
        for day in month_days:
            active, equity, peak = _release_calendar_positions(
                active, equity=equity, peak=peak, exited_before=day, inclusive=False
            )
            entry_base, dd_scale = wf.entry_context(
                mtm_mode=mtm_mode,
                active=active,
                equity=equity,
                peak=peak,
                peak_mtm=peak_mtm,
                close_on=close_on,
                day=day,
                dynamic=dynamic,
                policy=risk_policy,
            )
            for trade in by_day.get(day, []):
                tight = tight_base_eligible(
                    trade.extension_atr, trade.contraction_ratio_5d
                )
                regime_scale = (
                    regime_risk_scale(
                        risk_policy, trade.regime_label, tight_base_eligible=tight
                    )
                    if risk_policy is not None and dynamic
                    else 1.0
                )
                effective_pct = risk_pct * regime_scale * dd_scale
                active_heat = sum(pos_frac * 100.0 for _, _, pos_frac in active)
                if risk_policy is not None:
                    rejection = check_entry(
                        symbol=trade.symbol,
                        regime_label=trade.regime_label,
                        entry_session=day,
                        active_symbols=[position.symbol for position, _, _ in active],
                        sectors=sectors or {},
                        returns=returns or {},
                        risk_pct=effective_pct,
                        policy=risk_policy,
                        event_evidence=event_evidence,
                        extension_atr=trade.extension_atr,
                        contraction_ratio_5d=trade.contraction_ratio_5d,
                        active_heat_pct=active_heat,
                        stop_pct=trade_stop_pct(trade.entry_price, trade.stop_price),
                    )
                    if rejection is not None:
                        rejections.append(rejection)
                        continue
                if len(active) >= max_slots or effective_pct <= 0:
                    continue
                pos_frac = effective_pct / 100.0 if dynamic else risk
                pos_base = entry_base if dynamic else equity
                pos_frac, cash_reason = _cash_capped_risk_frac(
                    trade,
                    active,
                    entry_base=pos_base,
                    equity=equity,
                    desired_risk_frac=pos_frac,
                    risk_policy=risk_policy,
                )
                if cash_reason is not None:
                    rejections.append(RiskRejection(cash_reason, trade.symbol))
                    continue
                active.append((trade, pos_base, pos_frac))
                taken += 1
            active, equity, peak = _release_calendar_positions(
                active, equity=equity, peak=peak, exited_before=day, inclusive=True
            )
            if mtm_mode:
                peak_mtm = max(
                    peak_mtm,
                    wf.mtm_value(active, equity, close_on, day, strict_before=False),
                )
        month_year = int(month[:4])
        month_number = int(month[-2:])
        calendar_end = min(
            end_date,
            date(month_year, month_number, monthrange(month_year, month_number)[1]),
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
            for trade, entry_equity, pos_frac in active:
                series = closes.get(trade.symbol, {})
                eligible = [session for session in series if session <= mark_day]
                if not eligible:
                    continue
                unrealized += (
                    entry_equity * pos_frac * _mark_net_r(trade, series[max(eligible)])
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
    return rows, last_snapshot * starting_capital, taken, rejections


def _signal_row(
    trade: wf.SimulatedTrade,
    selected: bool,
    *,
    identity: tuple[str, str],
    sizing_one: TradeSizing | None,
    sizing_two: TradeSizing | None,
) -> str:
    isin, company = identity
    qty_one = "—" if sizing_one is None else str(sizing_one.quantity)
    cap_one = "—" if sizing_one is None else _money(sizing_one.capital_deployed)
    qty_two = "—" if sizing_two is None else str(sizing_two.quantity)
    cap_two = "—" if sizing_two is None else _money(sizing_two.capital_deployed)
    risk_per_share = trade.entry_price - trade.stop_price
    return (
        f"| {trade.signal_session} | {trade.symbol} | {isin} | {company} | "
        f"{trade.entry_session} 09:15 IST | {trade.entry_price:.2f} | "
        f"{trade.stop_price:.2f} | {trade.target_price:.2f} | "
        f"{risk_per_share:.2f} | {_exit_time_label(trade)} | "
        f"{trade.exit_price:.2f} | {trade.exit_reason} | {trade.gross_r:+.3f} | "
        f"{trade.net_r:+.3f} | {trade.regime_label} | {trade.rs_score:+.2f} | "
        f"{qty_one} | {cap_one} | {qty_two} | {cap_two} | "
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
    sizing_by_risk: dict[str, dict[str, dict[wf.SimulatedTrade, TradeSizing]]],
    identity: dict[str, tuple[str, str]],
    rejections_by_risk: dict[str, dict[str, list[RiskRejection]]],
    max_slots: int = DEFAULT_MAX_SLOTS,
    continuous: bool = False,
) -> None:
    (folder / "signals").mkdir(mode=0o700, parents=True, exist_ok=True)
    (folder / "data").mkdir(mode=0o700, parents=True, exist_ok=True)
    summary = [
        f"# {month} Monthly Portfolio Summary",
        "",
        f"Actual {max_slots}-slot portfolio, compounded, month-end marked to market.",
        "",
    ]
    for risk_label, strategies in monthly_by_risk.items():
        summary += [
            f"## {risk_label}% risk per trade",
            "",
            "| Strategy | Month | Starting equity | Ending equity | Portfolio return |",
            "|---|---|---:|---:|---:|",
        ]
        for name, month_rows in strategies.items():
            row = next((item for item in month_rows if item.month == month), None)
            if row is None:
                continue
            summary.append(
                f"| `{name}` | {month} | {_money(row.start_equity)} | "
                f"{_money(row.end_equity)} | {_pct(row.return_pct)} |"
            )
        summary.append("")
        rejection_lines = [
            f"- `{name}`: {rejection_counts(rejections)}"
            for name, rejections in rejections_by_risk.get(risk_label, {}).items()
            if rejections
        ]
        if rejection_lines:
            scope_label = "full window" if continuous else "full year"
            summary += (
                [f"Risk-control rejections ({scope_label}):", ""]
                + rejection_lines
                + [""]
            )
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
            "| Signal | Symbol | ISIN | Company | Entry time | Entry ₹ | Stop ₹ | Target ₹ | Risk/share ₹ | Exit time | Exit ₹ | Reason | Gross R | Net R | Regime | RS | Qty @1% | Capital @1% | Qty @2% | Capital @2% | Slot | Source |",
            "|---|---|---|---|---|---:|---:|---:|---:|---|---:|---|---:|---:|---|---:|---:|---:|---:|---:|---|---|",
        ]
        details += [
            _signal_row(
                trade,
                trade in selected,
                identity=identity.get(trade.symbol, ("", "")),
                sizing_one=sizing_by_risk.get("1", {}).get(name, {}).get(trade),
                sizing_two=sizing_by_risk.get("2", {}).get(name, {}).get(trade),
            )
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
    signals_payload: dict[str, list[dict[str, object]]] = {}
    for name, trades in strategy_trades.items():
        signal_rows: list[dict[str, object]] = []
        for trade in trades:
            if f"{trade.signal_session.year}-{trade.signal_session.month:02d}" != month:
                continue
            one = sizing_by_risk.get("1", {}).get(name, {}).get(trade)
            two = sizing_by_risk.get("2", {}).get(name, {}).get(trade)
            isin, company = identity.get(trade.symbol, ("", ""))
            signal_rows.append(
                {
                    "signal_session": trade.signal_session.isoformat(),
                    "entry_session": trade.entry_session.isoformat(),
                    "exit_session": trade.exit_session.isoformat(),
                    "symbol": trade.symbol,
                    "isin": isin,
                    "company_name": company,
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
                    "entry_time_ist": "09:15",
                    "exit_time_ist": _exit_time_label(trade),
                    "quantity_at_1pct": None if one is None else one.quantity,
                    "capital_at_1pct": None if one is None else one.capital_deployed,
                    "quantity_at_2pct": None if two is None else two.quantity,
                    "capital_at_2pct": None if two is None else two.capital_deployed,
                }
            )
        signals_payload[name] = signal_rows
    payload = {
        "schema": REPORT_SCHEMA,
        "month": month,
        "signals": signals_payload,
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


def _validate_trail_options(trail_ema: int | None, trail_mode: str | None) -> None:
    if trail_ema is not None and (type(trail_ema) is not int or trail_ema < 2):
        raise ValueError("trail_ema must be an integer >= 2")
    if trail_mode is not None and trail_mode not in wf.TRAIL_MODES:
        raise ValueError(f"unsupported trail_mode: {trail_mode}")
    if trail_ema is not None and trail_mode is not None:
        raise ValueError("trail_ema and trail_mode cannot both be specified")


def _validate_risk_tiers(risk_tiers: Sequence[tuple[str, float]]) -> None:
    if not risk_tiers:
        raise ValueError("risk_tiers must be non-empty")
    seen: set[str] = set()
    for label, risk_pct in risk_tiers:
        if not label.strip():
            raise ValueError("risk_tier label must be non-empty")
        if label in seen:
            raise ValueError(f"duplicate risk_tier label: {label}")
        seen.add(label)
        _validated_risk_fraction(risk_pct)


def _validate_report_options(  # noqa: C901 - explicit option validation
    *,
    start_year: int,
    end_year: int,
    end_date: date | None = None,
    provider: str,
    capital_inr: float,
    max_slots: int,
    target_r: float,
    max_hold: int,
    trail_ema: int | None,
    trail_mode: str | None = None,
    breakeven_at_r: float | None,
    min_atr_pct: float | None,
    ranking_key: str,
    bull_trend_regime: bool,
    slippage_bps: float,
    risk_tiers: Sequence[tuple[str, float]] = (("1", 1.0), ("2", 2.0)),
    continuous: bool = False,
) -> None:
    if (
        type(start_year) is not int
        or type(end_year) is not int
        or not 1 <= start_year <= 9999
        or not 1 <= end_year <= 9999
    ):
        raise ValueError("start_year and end_year must be valid calendar years")
    if start_year > end_year:
        raise ValueError("start_year must be on or before end_year")
    if end_date is not None and end_date < date(start_year, 1, 1):
        raise ValueError("end_date must be on or after start_year")
    if provider not in wf.PROVIDER_IDS:
        raise ValueError(f"unsupported provider: {provider}")
    if ranking_key not in wf.RANKING_KEYS:
        raise ValueError(f"unsupported ranking key: {ranking_key}")
    if type(bull_trend_regime) is not bool:
        raise ValueError("bull_trend_regime must be bool")
    if type(continuous) is not bool:
        raise ValueError("continuous must be bool")
    if max_slots < 1 or max_hold < 1:
        raise ValueError("max_slots and max_hold must be >= 1")
    _validate_trail_options(trail_ema, trail_mode)
    _validate_risk_tiers(risk_tiers)
    bounds: tuple[tuple[str, float | None, bool], ...] = (
        ("capital_inr", capital_inr, True),
        ("target_r", target_r, False),
        ("breakeven_at_r", breakeven_at_r, True),
        ("min_atr_pct", min_atr_pct, False),
        ("slippage_bps", slippage_bps, False),
    )
    for label, val, strict in bounds:
        if val is None:
            continue
        if (
            isinstance(val, bool)
            or not math.isfinite(val)
            or (val <= 0 if strict else val < 0)
        ):
            op = ">" if strict else ">="
            raise ValueError(f"{label} must be finite and {op} 0")


def generate_report_library(  # noqa: C901 - multi-year orchestration
    storage_root: Path,
    *,
    start_year: int,
    end_year: int,
    output_dir: Path,
    provider: str | None = None,
    universe: str = "NIFTY_500",
    end_date: date | None = None,
    capital_inr: float = DEFAULT_CAPITAL_INR,
    max_slots: int = DEFAULT_MAX_SLOTS,
    target_r: float = DEFAULT_TARGET_R,
    max_hold: int = DEFAULT_MAX_HOLD,
    risk_policy: RiskPolicy | None = None,
    trail_ema: int | None = None,
    trail_mode: str | None = None,
    breakeven_at_r: float | None = None,
    min_atr_pct: float | None = None,
    ranking_key: str = "rs_score",
    bull_trend_regime: bool = False,
    slippage_bps: float = 0.0,
    profile_name: str = "default",
    risk_tiers: Sequence[tuple[str, float]] = (("1", 1.0), ("2", 2.0)),
    continuous: bool = False,
) -> Path:
    """Generate one folder per month for the requested year range."""
    wanted, scope = wf.resolve_evaluation_symbols(storage_root, None, universe=universe)
    if provider is None:
        provider = "nse-bhavcopy" if scope == "NIFTY_500" else "bharatstock"
    _validate_report_options(
        start_year=start_year,
        end_year=end_year,
        end_date=end_date,
        provider=provider,
        capital_inr=capital_inr,
        max_slots=max_slots,
        target_r=target_r,
        max_hold=max_hold,
        trail_ema=trail_ema,
        trail_mode=trail_mode,
        breakeven_at_r=breakeven_at_r,
        min_atr_pct=min_atr_pct,
        ranking_key=ranking_key,
        bull_trend_regime=bull_trend_regime,
        slippage_bps=slippage_bps,
        risk_tiers=risk_tiers,
        continuous=continuous,
    )
    bars = wf.load_provider_daily_bars(storage_root, wanted, provider=provider)
    ema_windows = (trail_ema,) if trail_mode is None and trail_ema is not None else ()
    series = {
        symbol: wf.prepare_symbol_series(values, ema_windows=ema_windows)
        for symbol, values in bars.items()
        if len(values) >= 65
    }
    cross = wf.compute_daily_cross_section(series)
    closes = {
        symbol: {bar.session: bar.close for bar in data.bars}
        for symbol, data in series.items()
    }
    sectors = (
        load_sector_map(storage_root, universe=universe)
        if risk_policy is not None
        else None
    )
    returns = (
        build_return_series(closes, lookback=risk_policy.correlation_lookback)
        if risk_policy is not None
        else None
    )
    event_evidence = (
        load_event_blackout_evidence(storage_root, symbols=set(series))
        if risk_policy is not None and risk_policy.earnings_blackout_enabled
        else None
    )
    if scope == "NIFTY_500":
        from .fresh_universe import read_nifty500  # noqa: PLC0415

        members, _, _ = read_nifty500(storage_root, allow_archive=True)
        identity = {symbol: (row[0], symbol) for symbol, row in members.items()}
    else:
        identity = _universe_identity(storage_root)
    membership = wf.evaluation_membership(
        storage_root,
        scope,
        start=date(start_year, 1, 1),
        end=end_date or date(end_year, 12, 31),
    )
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
        f"Every folder uses actual {max_slots}-slot portfolio equity (marked to market at month end).",
        "",
        f"- Profile: `{profile_name}`",
        f"- Membership basis: `{membership.basis}`",
        f"- Membership quality: `{membership.quality or 'UNSPECIFIED'}`",
        f"- Membership snapshots: {len(membership.snapshots)}",
        "",
    ]
    last_year = end_year if end_date is None else min(end_year, end_date.year)
    windows = (
        [(start_year, last_year)]
        if continuous
        else [(yr, yr) for yr in range(start_year, last_year + 1)]
    )
    for win_start_year, win_end_year in windows:
        year_start = date(win_start_year, 1, 1)
        year_end = date(win_end_year, 12, 31)
        if end_date is not None and win_end_year == last_year:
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
                trail_ema=trail_ema,
                trail_mode=trail_mode,
                slippage_bps=slippage_bps,
                start_date=year_start,
                end_date=year_end,
                membership=membership,
                breakeven_at_r=breakeven_at_r,
                min_atr_pct=min_atr_pct,
                bull_trend_regime=bull_trend_regime,
            )
            trades = wf.window_exit_trades(
                trades,
                series,
                end_date=year_end,
                cost_bps=wf.DEFAULT_COST_BPS,
                slippage_bps=slippage_bps,
            )
            strategy_trades[name] = trades
            selected[name] = taken_trades(
                trades, max_slots=max_slots, ranking_key=ranking_key
            )
        monthly_by_risk: dict[str, dict[str, list[MonthEquity]]] = {
            label: {} for label, _ in risk_tiers
        }
        sizing_by_risk: dict[str, dict[str, dict[wf.SimulatedTrade, TradeSizing]]] = {
            label: {} for label, _ in risk_tiers
        }
        rejections_by_risk: dict[str, dict[str, list[RiskRejection]]] = {
            label: {} for label, _ in risk_tiers
        }
        for risk_label, risk_pct in risk_tiers:
            for name, trades in strategy_trades.items():
                rows, _, _, rejections = simulate_calendar_portfolio(
                    trades,
                    closes,
                    start_year=win_start_year,
                    year=win_end_year,
                    end_date=year_end,
                    risk_pct=risk_pct,
                    max_slots=max_slots,
                    starting_capital=capital_inr,
                    risk_policy=risk_policy,
                    sectors=sectors,
                    returns=returns,
                    event_evidence=event_evidence,
                    ranking_key=ranking_key,
                )
                monthly_by_risk[risk_label][name] = rows
                rejections_by_risk[risk_label][name] = rejections
                sizing_by_risk[risk_label][name] = portfolio_sizing(
                    trades,
                    risk_pct=risk_pct,
                    max_slots=max_slots,
                    starting_capital=capital_inr,
                    ranking_key=ranking_key,
                    risk_policy=risk_policy,
                )
        months = _month_names(win_start_year, win_end_year, year_end)
        for month in months:
            _write_month_folder(
                output_dir / month,
                month,
                year=int(month[:4]),
                strategy_trades=strategy_trades,
                selected_by_strategy=selected,
                monthly_by_risk=monthly_by_risk,
                sizing_by_risk=sizing_by_risk,
                identity=identity,
                rejections_by_risk=rejections_by_risk,
                max_slots=max_slots,
                continuous=continuous,
            )
            index.append(f"- [{month}]({month}/README.md)")
    (output_dir / "README.md").write_text("\n".join(index) + "\n")
    (output_dir / "README.md").chmod(0o600)
    return output_dir


def _resolve_option(explicit: object, profile_value: object) -> object:
    return profile_value if explicit is None else explicit


def _build_report_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--storage-root", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--start-year", type=int, required=True)
    parser.add_argument("--end-year", type=int, required=True)
    parser.add_argument("--end-date", type=date.fromisoformat)
    parser.add_argument("--provider", choices=wf.PROVIDER_IDS)
    parser.add_argument(
        "--universe", choices=("NIFTY_500", "NIFTY_200"), default="NIFTY_500"
    )
    parser.add_argument(
        "--profile",
        choices=tuple(wf.WALKFORWARD_PROFILES.keys()),
        default="default",
    )
    parser.add_argument("--capital-inr", type=float, default=DEFAULT_CAPITAL_INR)
    parser.add_argument("--max-slots", type=int, default=None)
    parser.add_argument("--target-r", type=float, default=None)
    parser.add_argument("--max-hold", type=int, default=None)
    parser.add_argument("--trail-ema", type=int, default=None)
    parser.add_argument("--trail-mode", choices=wf.TRAIL_MODES, default=None)
    parser.add_argument("--slippage-bps", type=float, default=0.0)
    parser.add_argument("--breakeven-at-r", type=float, default=None)
    parser.add_argument("--min-atr-pct", type=float, default=None)
    parser.add_argument("--ranking", choices=wf.RANKING_KEYS, default=None)
    parser.add_argument("--bull-trend-regime", action="store_true", default=None)
    parser.add_argument("--allow-bull-trend", action="store_true", default=None)
    parser.add_argument("--allow-extended-breadth", action="store_true", default=None)
    parser.add_argument("--max-sector-positions", type=int, default=None)
    parser.add_argument("--max-correlation", type=float, default=None)
    parser.add_argument("--correlation-lookback", type=int, default=60)
    parser.add_argument("--max-heat-pct", type=float, default=None)
    parser.add_argument("--enforce-cash-cap", action="store_true", default=None)
    parser.add_argument("--max-position-pct", type=float, default=None)
    parser.add_argument("--min-stop-pct", type=float, default=None)
    parser.add_argument("--risk-scaling", choices=("fixed", "dynamic"), default=None)
    parser.add_argument("--dd-throttle-1", type=float, default=None)
    parser.add_argument("--dd-throttle-2", type=float, default=None)
    parser.add_argument("--earnings-blackout", action="store_true")
    parser.add_argument("--allow-unfiltered", action="store_true")
    parser.add_argument("--disable-risk-controls", action="store_true")
    parser.add_argument("--continuous", action="store_true")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_report_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    if not args.storage_root.is_absolute() or not args.output_dir.is_absolute():
        parser.error("storage root and output directory must be absolute")
    cfg = wf.WALKFORWARD_PROFILES[args.profile]
    # Keep default baseline exact when running default profile with no overrides
    if args.profile == "default":
        default_overrides = {
            "target_r": DEFAULT_TARGET_R,
            "max_hold": DEFAULT_MAX_HOLD,
            "max_slots": DEFAULT_MAX_SLOTS,
            "max_sector_positions": 2,
            "max_correlation": 0.85,
            "max_heat_pct": 20.0,
            "dd_throttle_1": DEFAULT_DD_THROTTLE_1_PCT,
            "dd_throttle_2": DEFAULT_DD_THROTTLE_2_PCT,
        }
        cfg = {**cfg, **default_overrides}
    max_slots = int(str(_resolve_option(args.max_slots, cfg["max_slots"])))
    target_r = float(str(_resolve_option(args.target_r, cfg["target_r"])))
    max_hold = int(str(_resolve_option(args.max_hold, cfg["max_hold"])))
    trail_ema_raw = _resolve_option(args.trail_ema, cfg["trail_ema"])
    trail_ema = int(str(trail_ema_raw)) if trail_ema_raw is not None else None
    trail_mode_raw = _resolve_option(args.trail_mode, cfg.get("trail_mode"))
    trail_mode = str(trail_mode_raw) if trail_mode_raw is not None else None
    be_raw = _resolve_option(args.breakeven_at_r, cfg["breakeven_at_r"])
    breakeven_at_r = float(str(be_raw)) if be_raw is not None else None
    ranking = str(_resolve_option(args.ranking, cfg["ranking"]))
    bull_trend = bool(_resolve_option(args.bull_trend_regime, cfg["bull_trend_regime"]))
    allow_bull = (
        bool(_resolve_option(args.allow_bull_trend, cfg["allow_bull_trend"]))
        or bull_trend
    )
    max_sec = _resolve_option(args.max_sector_positions, cfg["max_sector_positions"])
    max_corr = _resolve_option(args.max_correlation, cfg["max_correlation"])
    max_heat = _resolve_option(args.max_heat_pct, cfg["max_heat_pct"])
    risk_scaling_str = str(_resolve_option(args.risk_scaling, cfg["risk_scaling"]))
    risk_scaling: Literal["fixed", "dynamic"] = (
        "dynamic" if risk_scaling_str == "dynamic" else "fixed"
    )
    dd1 = _resolve_option(args.dd_throttle_1, cfg["dd_throttle_1"])
    dd2 = _resolve_option(args.dd_throttle_2, cfg["dd_throttle_2"])
    cash_cap = bool(_resolve_option(args.enforce_cash_cap, cfg["enforce_cash_cap"]))
    max_pos = _resolve_option(args.max_position_pct, cfg["max_position_pct"])
    min_stop = _resolve_option(args.min_stop_pct, cfg["min_stop_pct"])
    risk_policy = (
        None
        if args.disable_risk_controls
        else RiskPolicy(
            require_healthy_regime=True,
            allow_unfiltered=args.allow_unfiltered,
            allow_extended_breadth=bool(args.allow_extended_breadth),
            allow_bull_trend=allow_bull,
            max_sector_positions=int(str(max_sec)) if max_sec is not None else None,
            max_correlation=float(str(max_corr)) if max_corr is not None else None,
            correlation_lookback=args.correlation_lookback,
            max_heat_pct=float(str(max_heat)) if max_heat is not None else None,
            risk_scaling=risk_scaling,
            dd_throttle_1_pct=(
                float(str(dd1)) if dd1 is not None else DEFAULT_DD_THROTTLE_1_PCT
            ),
            dd_throttle_2_pct=(
                float(str(dd2)) if dd2 is not None else DEFAULT_DD_THROTTLE_2_PCT
            ),
            enforce_cash_cap=cash_cap,
            max_position_pct=(float(str(max_pos)) if max_pos is not None else None),
            min_stop_pct=(float(str(min_stop)) if min_stop is not None else None),
            earnings_blackout_enabled=args.earnings_blackout,
        )
    )
    profile_risk = float(str(cfg["risk_per_trade"]))
    risk_tiers: list[tuple[str, float]] = [("1", 1.0)]
    if profile_risk not in (1.0, 2.0):
        risk_tiers.append((f"{profile_risk:g}", profile_risk))
    risk_tiers.append(("2", 2.0))
    print(
        generate_report_library(
            args.storage_root,
            start_year=args.start_year,
            end_year=args.end_year,
            output_dir=args.output_dir,
            provider=args.provider,
            universe=args.universe,
            end_date=args.end_date,
            capital_inr=args.capital_inr,
            max_slots=max_slots,
            target_r=target_r,
            max_hold=max_hold,
            risk_policy=risk_policy,
            trail_ema=trail_ema,
            trail_mode=trail_mode,
            breakeven_at_r=breakeven_at_r,
            min_atr_pct=args.min_atr_pct,
            ranking_key=ranking,
            bull_trend_regime=bull_trend,
            slippage_bps=args.slippage_bps,
            profile_name=args.profile,
            risk_tiers=risk_tiers,
            continuous=args.continuous,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
