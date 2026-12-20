"""Whole-account pooled Selective Sizing research execution.

This module combines the original Selective Sizing decision rules with the
verified-portfolio-quantities PRD pooled first-batch rules.  It changes only
the funding model: one shared cash and holdings ledger is reviewed every
session instead of four rotating cash budgets.  Rankings, weak-market
protection, exits, and the sideways + elevated-volatility trigger (with its
252-session warm-up and decision-close Daily reference) stay intact.

All prices are modeled adjusted prices.  NSE EQ tick size is fixed at ₹0.05
because the retained historical archive has no raw tick table.  Every fill is
produced by the existing precommitted simulation and Angel One delivery
execution paths; no broker, scheduled paper or live setting is touched.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_CEILING, Decimal
from math import isfinite
from statistics import stdev
from typing import Any
from unittest.mock import patch

import delivery_bear_hold
import delivery_costs
import delivery_full_target
import delivery_sideways_exposure
import portfolio_research as research
import precommitted
import study

D = Decimal
TICK_SIZE = D("0.05")
ISSUER_LIMIT = D("0.10")
SECTOR_LIMIT = D("0.25")
INDUSTRY_LIMIT = 2
WARMUP_SESSIONS = 251  # first classified close has 252 complete daily returns


def tick_limit(
    close: float, *, buffer: float = 0.03, tick: Decimal = TICK_SIZE
) -> Decimal:
    """Round a buffered buy limit up to the permitted tick."""
    if not isfinite(close) or close <= 0 or not 0 < buffer < 0.2:
        raise ValueError("invalid limit inputs")
    raw = D(str(close)) * (D("1") + D(str(buffer)))
    return (raw / tick).to_integral_value(rounding=ROUND_CEILING) * tick


def reference_states(
    days: tuple[date, ...] | list[date], curve: list[float] | tuple[float, ...]
) -> dict[str, Any]:
    """Classify each decision close from one matched Daily control curve.

    The Daily reference supplies returns only through the decision close.  It
    is never the test account's own NAV, and no later session is consulted.
    The first 251 closes have fewer than 252 returns and remain warm-up.
    """
    if (
        len(curve) != len(days) + 1
        or not curve
        or any(not isfinite(float(v)) or float(v) <= 0 for v in curve)
        or any(not isinstance(day, date) for day in days)
    ):
        raise ValueError("invalid Daily reference history")
    changes: list[float] = []
    states: dict[date, str | None] = {}
    prior = float(curve[0])
    for i, day in enumerate(days):
        nav = float(curve[i + 1])
        changes.append(nav / prior - 1.0)
        states[day] = (
            None
            if len(changes) < WARMUP_SESSIONS + 1
            else (
                "elevated" if stdev(changes[-20:]) > stdev(changes[-252:]) else "calm"
            )
        )
        prior = nav
    return {
        "states": states,
        "returns": len(changes),
        "warmup_sessions": sum(state is None for state in states.values()),
        "first_classified_session": next(
            (str(day) for day, state in states.items() if state is not None), None
        ),
        "calm_sessions": sum(state == "calm" for state in states.values()),
        "elevated_sessions": sum(state == "elevated" for state in states.values()),
    }


def eligibility_decisions(
    days: tuple[date, ...] | list[date],
    reference_curve: list[float] | tuple[float, ...],
    regimes: Mapping[date, tuple[str, int, int, float | None]],
) -> tuple[dict[date, bool], dict[str, Any]]:
    """Return eligible sideways + elevated dates and audited trigger counts."""
    reference = reference_states(days, reference_curve)
    if set(regimes) != set(days):
        raise ValueError("Daily regimes do not cover reference calendar")
    flags: dict[date, bool] = {}
    reasons: Counter[str] = Counter()
    by_year: dict[str, Counter[str]] = defaultdict(Counter)
    for day in days:
        state = reference["states"][day]
        label = regimes[day][0]
        if state is None:
            reason = "warmup_insufficient_252_returns"
        elif label != "sideways":
            reason = f"market_{label}"
        elif state != "elevated":
            reason = "volatility_calm"
        else:
            reason = "eligible_sideways_elevated"
        flags[day] = reason == "eligible_sideways_elevated"
        reasons[reason] += 1
        by_year[str(day.year)]["sessions"] += 1
        by_year[str(day.year)]["eligible"] += int(flags[day])
        by_year[str(day.year)][reason] += 1
    diagnostics = {
        **{k: v for k, v in reference.items() if k != "states"},
        "eligible_sessions": sum(flags.values()),
        "first_eligible_session": next((str(day) for day in days if flags[day]), None),
        "eligible_during_warmup": sum(
            flags[day] for day in days if reference["states"][day] is None
        ),
        "trigger_reasons": dict(reasons),
        "by_year": {year: dict(counts) for year, counts in sorted(by_year.items())},
    }
    return flags, diagnostics


def make_selective_review(
    regimes: Mapping[date, tuple[str, int, int, float | None]],
    rankings: Mapping[int, list[str]],
    indexes: Mapping[date, int],
    sectors: Mapping[str, str],
    eligible: Mapping[date, bool],
    *,
    announced: Mapping[date, set[str]] | None = None,
):
    """Build the original Selective Sizing review callback.

    The call sequence is deliberately the same as the recorded research
    profile: daily chronology/weak-market retention, the bear-hold retention
    adjustment, then the Selective Sizing trigger restoring full 10% targets
    on eligible decision closes.
    """
    counts: Counter[str] = Counter()
    record: dict[str, Any] = {
        "reviews": 0,
        "trigger_invoked": 0,
        "eligible_days": [],
        "changed_days": [],
    }

    def review(day: date, book: dict[str, int], weights: dict[str, float]):
        rank = rankings[indexes[day]]
        veto = set((announced or {}).get(day, ()))
        regime = regimes[day]
        native = research.daily_chronology_weights(
            regime, book, weights, rank, sectors, veto
        )
        adjusted = delivery_bear_hold.adjust(
            regime[-1], book, rank, native, sectors, veto
        )
        before = dict(adjusted)
        eligible_flag = bool(eligible.get(day, False))
        result = delivery_sideways_exposure.selective(
            adjusted,
            eligible_flag,
            counts,
            delivery_full_target.full_target,
        )
        record["reviews"] += 1
        if eligible_flag:
            record["trigger_invoked"] += 1
            record["eligible_days"].append(str(day))
        if dict(result) != before:
            record["changed_days"].append(str(day))
        return result

    review.counts = counts  # type: ignore[attr-defined]
    review.record = record  # type: ignore[attr-defined]
    return review


@dataclass
class SelectivePooledPlanner:
    """Tick-aligned, capped, fee-aware pool planner for one shared ledger."""

    execution: delivery_costs.DeliveryExecution
    securities: Mapping[str, Any]
    sectors: Mapping[str, str]
    tick: Decimal = TICK_SIZE
    issuer_limit: Decimal = ISSUER_LIMIT
    sector_limit: Decimal = SECTOR_LIMIT
    industry_limit: int = INDUSTRY_LIMIT
    reservation_fraction: Decimal = D("1")
    limit_buffer: float = 0.03

    def __post_init__(self) -> None:
        self.day: date | None = None
        self.logs: dict[str, dict[str, Any]] = {}

    def mark_review(self, day: date) -> None:
        self.day = day

    def _issuer(self, symbol: str) -> str:
        row = self.securities.get(symbol)
        if isinstance(row, (tuple, list)) and row:
            return str(row[0])
        if isinstance(row, Mapping) and row.get("isin"):
            return str(row["isin"])
        return symbol

    def _sector(self, symbol: str) -> str:
        return str(self.sectors.get(symbol) or "Unknown")

    def plan(  # noqa: C901 - explicit reservations, caps, and audit ledger
        self,
        book: Mapping[str, int],
        cash: float,
        weights: Mapping[str, float],
        closes: Mapping[str, float],
        equity: float,
        fee: float,
        limit_buffer: float = 0.03,
        *,
        reserve_by_rank: bool = False,
        requested: dict[str, tuple[int, float]] | None = None,
        whole_shares: bool = False,
    ):
        if (
            fee
            or not whole_shares
            or not reserve_by_rank
            or not (isfinite(float(cash)) and cash >= -0.01)
            or not (isfinite(float(equity)) and equity > 0)
        ):
            raise ValueError("pooled plan requires zero flat fee and whole shares")
        if self.day is None or str(self.day) in self.logs:
            raise ValueError("pooled plan requires one review marker per session")
        if len(weights) > 10 or any(
            not isfinite(w) or not 0 <= w <= float(ISSUER_LIMIT) + 1e-12
            for w in weights.values()
        ):
            raise ValueError("pooled target weights exceed the 10% issuer limit")
        equity_d = D(str(equity))
        remaining_cash = D(str(max(0.0, cash))) * self.reservation_fraction
        initial_budget = remaining_cash

        # Preserve the original breadth_buffer 2% no-trade band before sizing.
        adjusted = dict(weights)
        for symbol in book.keys() & weights.keys():
            if symbol not in closes:
                continue
            current = book.get(symbol, 0) * closes[symbol]
            target = weights.get(symbol, 0) * equity
            if abs(target - current) < 0.02 * equity:
                if book.get(symbol, 0):
                    adjusted[symbol] = (
                        (book[symbol] + 0.000001) * closes[symbol] / equity
                    )
                else:
                    adjusted.pop(symbol, None)

        issuer_value: dict[str, Decimal] = defaultdict(lambda: D("0"))
        sector_value: dict[str, Decimal] = defaultdict(lambda: D("0"))
        industry_issuers: dict[str, set[str]] = defaultdict(set)
        for symbol, quantity in book.items():
            if quantity <= 0 or symbol not in closes:
                continue
            close = D(str(closes[symbol]))
            marked = close * int(quantity)
            issuer = self._issuer(symbol)
            sector = self._sector(symbol)
            issuer_value[issuer] += marked
            sector_value[sector] += marked
            industry_issuers[sector].add(issuer)

        sells: dict[str, int] = {}
        targets: dict[str, tuple[int, float]] = {}
        for symbol in sorted(book.keys() | adjusted.keys()):
            if symbol not in closes:
                continue
            close = float(closes[symbol])
            target_shares = int(adjusted.get(symbol, 0.0) * equity / close)
            delta = int(target_shares - int(book.get(symbol, 0)))
            if delta < 0:
                sells[symbol] = -delta
            elif delta > 0:
                limit = float(tick_limit(close, buffer=limit_buffer, tick=self.tick))
                targets[symbol] = (delta, limit)
        priority = adjusted.keys() if reserve_by_rank else targets.keys()
        if requested is not None:
            for symbol, (quantity, limit) in targets.items():
                requested[symbol] = (quantity, limit)

        buys: dict[str, tuple[int, float]] = {}
        rows: dict[str, dict[str, Any]] = {}
        for symbol in priority:
            if symbol not in targets:
                continue
            quantity_requested, limit = targets[symbol]
            limit_d = D(str(limit))
            issuer = self._issuer(symbol)
            sector = self._sector(symbol)
            issuer_room = self.issuer_limit * equity_d - issuer_value[issuer]
            sector_room = self.sector_limit * equity_d - sector_value[sector]
            by_issuer = int(issuer_room / limit_d) if issuer_room > 0 else 0
            by_sector = int(sector_room / limit_d) if sector_room > 0 else 0
            new_in_industry = issuer not in industry_issuers[sector]
            by_industry = (
                quantity_requested
                if not new_in_industry
                or len(industry_issuers[sector]) < self.industry_limit
                else 0
            )
            capped = min(
                quantity_requested, max(0, by_issuer), max(0, by_sector), by_industry
            )
            quantity, amount = delivery_costs.reserve_delivery(
                remaining_cash,
                limit_d,
                max(0, capped),
                stress=self.execution.stress,
            )
            if quantity:
                remaining_cash -= amount
                buys[symbol] = (quantity, limit)
                issuer_value[issuer] += limit_d * quantity
                sector_value[sector] += limit_d * quantity
                industry_issuers[sector].add(issuer)
            if quantity_requested == 0:
                reason = "NO_WHOLE_SHARE_TARGET"
            elif by_industry == 0:
                reason = "INDUSTRY_CAP"
            elif capped == 0:
                reason = "ISSUER_CAP" if by_issuer == 0 else "SECTOR_CAP"
            elif quantity < capped:
                reason = "CASH_LIMIT"
            elif capped < quantity_requested:
                if by_industry < quantity_requested:
                    reason = "INDUSTRY_CAP"
                elif by_issuer <= by_sector and by_issuer < quantity_requested:
                    reason = "ISSUER_CAP"
                else:
                    reason = "SECTOR_CAP"
            else:
                reason = "RESERVED"
            rows[symbol] = {
                "requested_shares": quantity_requested,
                "limit_inr": limit,
                "issuer_room_inr": float(issuer_room),
                "sector_room_inr": float(sector_room),
                "quantity_cap": max(0, capped),
                "reserved_shares": quantity,
                "reserved_inr": float(amount),
                "reason": reason,
            }
        self.logs[str(self.day)] = {
            "review": str(self.day),
            "equity_inr": float(equity),
            "cash_before_inr": float(cash),
            "reservation_budget_inr": float(initial_budget),
            "remaining_reservation_inr": float(remaining_cash),
            "weights": {str(k): float(v) for k, v in weights.items()},
            "buffered_weights": {str(k): float(v) for k, v in adjusted.items()},
            "target_exposure_pct": 100.0 * sum(float(v) for v in weights.values()),
            "sells": {k: int(v) for k, v in sells.items()},
            "buys": {k: [int(q), float(limit)] for k, (q, limit) in buys.items()},
            "targets": rows,
            "cap_reasons": dict(Counter(row["reason"] for row in rows.values())),
        }
        return sells, buys


def run_q01_fixture(
    *,
    stress: int = 0,
    reserve_fraction: Decimal | None = None,
    per_name_weight: float = 0.1,
    capital: float = 1_000_000.0,
) -> dict[str, Any]:
    """Marked synthetic Q01 proof with actual pooled plan/fill execution.

    Ten distinct issuers start with ₹10 lakh and no holdings.  The first
    review intends 10% of equity each; the next open produces real fills via
    the shared delivery execution and liquidity budget.  No broker or market
    data is used.
    """
    if stress not in (0, 25):
        raise ValueError("unsupported stress")
    days = [date(2026, 1, 5), date(2026, 1, 6)]
    symbols = [f"SYN{i:02d}" for i in range(10)]
    bars = {}
    for offset, symbol in enumerate(symbols):
        price = 100.0 + offset * 0.25
        rows = [
            study.w.DailyBar(
                day,
                price,
                price + 1.0,
                price - 1.0,
                price,
                5_000_000,
            )
            for day in days
        ]
        bars[symbol] = study.w.prepare_symbol_series(rows)
    cross = study.w.compute_daily_cross_section(bars)
    sectors = {symbol: f"Sector {i}" for i, symbol in enumerate(symbols)}
    identities = {
        symbol: (f"INEQ{i:08d}01010", f"Company {i}", "EQ")
        for i, symbol in enumerate(symbols)
    }
    panel = (bars, cross, sectors, None, days)
    fills: list[tuple[Any, ...]] = []
    execution = delivery_costs.DeliveryExecution(
        fills,
        {symbol: identities[symbol][0] for symbol in symbols},
        extra_bps=stress,
    )
    planner = SelectivePooledPlanner(
        execution,
        identities,
        sectors,
        reservation_fraction=(D("1") if reserve_fraction is None else reserve_fraction),
    )
    weights = dict.fromkeys(symbols, per_name_weight)
    orders = {0: {"breadth": dict(weights)}}
    reviews = {days[0]: 0}
    planner.mark_review(days[0])
    events: list[dict[str, Any]] = []
    budget = precommitted.LiquidityBudget(lambda _symbol, _day: 1e12, 0.005)
    with (
        patch.object(precommitted, "plan", planner.plan),
        patch.object(precommitted, "execute", execution.executor(precommitted.execute)),
    ):
        steps = precommitted.simulation_steps(
            panel,
            orders,
            "breadth",
            0,
            0,
            {},
            fills=fills,
            capital=capital,
            review_schedule=reviews,
            reserve_by_rank=True,
            whole_shares=True,
            liquidity=budget,
            selection_events=events,
            delivery_capacity_v2=True,
        )
        part = precommitted.finish_simulation(steps)
    curve = part[0]
    if len(curve) != len(days) + 1:
        raise ValueError("unexpected Q01 curve length")
    daily = research.utilization.reconstruct(
        days,
        bars,
        cross,
        [
            {
                "day": str(f[0]),
                "phase": f[1],
                "symbol": f[2],
                "side": f[3],
                "quantity": f[4],
                "price": f[5],
                "fee": f[6],
                "sleeve": f[7],
            }
            for f in fills
        ],
        0,
        starting_equity=capital,
    )
    if len(fills) != 10 or any(row[3] != "BUY" or row[1] != "OPEN" for row in fills):
        raise ValueError("Q01 did not fill all ten names at the first open")
    if [row[0] for row in fills] != [days[1]] * 10:
        raise ValueError("Q01 fill session mismatch")
    if len({row[2] for row in fills}) != 10:
        raise ValueError("Q01 duplicate company")
    if abs(daily[-1]["nav"] - curve[-1]) > 0.01 or daily[-1]["cash"] < -0.01:
        raise ValueError("Q01 ledger mismatch")
    invested_value = daily[-1]["invested"]
    fees = sum(row[6] for row in fills)
    cash = capital - sum(row[4] * row[5] for row in fills) - fees
    invested_pct = 100.0 * invested_value / curve[-1]
    return {
        "synthetic": True,
        "status": "Q01_FILLED" if 95 <= invested_pct <= 100 else "Q01_NOT_MET",
        "stress_bps": stress,
        "starting_cash_inr": capital,
        "ending_equity_inr": curve[-1],
        "ending_cash_inr": cash,
        "invested_value_inr": invested_value,
        "invested_pct": invested_pct,
        "fees_inr": fees,
        "total_spent_inr": invested_value + fees,
        "fill_count": len(fills),
        "filled_symbols": sorted(row[2] for row in fills),
        "fills": [
            {
                "day": str(f[0]),
                "phase": f[1],
                "symbol": f[2],
                "side": f[3],
                "shares": int(f[4]),
                "price_inr": f[5],
                "fee_inr": f[6],
            }
            for f in fills
        ],
        "planned_targets": planner.logs[str(days[0])]["targets"],
        "reservation_budget_inr": float(
            planner.logs[str(days[0])]["reservation_budget_inr"]
        ),
        "curve": curve,
        "daily": daily,
        "within_target_band": 95 <= invested_pct <= 100,
    }


__all__ = [
    "INDUSTRY_LIMIT",
    "ISSUER_LIMIT",
    "SECTOR_LIMIT",
    "TICK_SIZE",
    "SelectivePooledPlanner",
    "eligibility_decisions",
    "make_selective_review",
    "reference_states",
    "run_q01_fixture",
    "tick_limit",
]
