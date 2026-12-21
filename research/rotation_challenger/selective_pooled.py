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

import re
from collections import Counter, defaultdict
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_CEILING, Decimal
from math import isfinite
from statistics import mean, stdev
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
_ISIN = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]\Z")
CLASSIFICATION_PROXY_NOTE = (
    "Only the retained October 2026 Industry snapshot is available; no "
    "independent dated sector classification exists for 2015-2026, so the "
    "same Industry label is used as the 25% sector-cap proxy and disclosed "
    "for all affected sessions. Proxy runs remain exploratory."
)


def _isin_checksum_valid(isin: str) -> bool:
    digits = "".join(
        str(ord(character) - 55) if character.isalpha() else character
        for character in isin
    )
    total = 0
    for index, character in enumerate(reversed(digits)):
        value = int(character)
        if index % 2:
            value *= 2
            value = value // 10 + value % 10
        total += value
    return total % 10 == 0


def issuer_code(isin: object) -> str:
    """Return NSE issuer code from a checksum-valid INE/IN9 ISIN."""
    if (
        not isinstance(isin, str)
        or _ISIN.fullmatch(isin) is None
        or not isin.startswith(("INE", "IN9"))
        or not _isin_checksum_valid(isin)
    ):
        raise ValueError("missing or unverified security ISIN")
    return isin[3:7]


def security_isin(securities: Mapping[str, Any], symbol: str) -> str:
    """Read one security's ISIN without inferring identity from a ticker."""
    row = securities.get(symbol)
    isin: object = None
    if isinstance(row, Mapping):
        isin = row.get("isin")
    elif isinstance(row, (tuple, list)) and row:
        isin = row[0]
    elif isinstance(row, str):
        isin = row
    if (
        not isinstance(isin, str)
        or _ISIN.fullmatch(isin) is None
        or not isin.startswith(("INE", "IN9"))
        or not _isin_checksum_valid(isin)
    ):
        raise ValueError(f"missing or unverified security identity: {symbol}")
    return isin


def classification_label(mapping: Mapping[str, str], symbol: str, kind: str) -> str:
    """Fail closed when a required sector or industry label is absent."""
    label = mapping.get(symbol)
    if not isinstance(label, str) or not label.strip():
        raise ValueError(f"missing {kind} classification: {symbol}")
    return label.strip()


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
    industries: Mapping[str, str]
    tick: Decimal = TICK_SIZE
    issuer_limit: Decimal = ISSUER_LIMIT
    sector_limit: Decimal = SECTOR_LIMIT
    industry_limit: int = INDUSTRY_LIMIT
    reservation_fraction: Decimal = D("1")
    limit_buffer: float = 0.03
    held_mark: Callable[[date, str], float] | None = None

    def __post_init__(self) -> None:
        self.day: date | None = None
        self.review_book: dict[str, int] | None = None
        self.logs: dict[str, dict[str, Any]] = {}

    def mark_review(self, day: date, book: Mapping[str, int] | None = None) -> None:
        self.day = day
        self.review_book = (
            None
            if book is None
            else {str(k): int(v) for k, v in book.items() if int(v) > 0}
        )

    def _issuer(self, symbol: str) -> str:
        return issuer_code(security_isin(self.securities, symbol))

    def _sector(self, symbol: str) -> str:
        return classification_label(self.sectors, symbol, "sector")

    def _industry(self, symbol: str) -> str:
        return classification_label(self.industries, symbol, "industry")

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
        held_book = dict(self.review_book or {})
        for symbol, quantity in book.items():
            held_book[str(symbol)] = int(quantity)
        # Fail closed before any reservation when a held/target identity or
        # required classification is absent.
        for symbol in held_book.keys() | weights.keys():
            self._issuer(symbol)
            self._sector(symbol)
            self._industry(symbol)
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
        for symbol, quantity in held_book.items():
            if quantity <= 0:
                continue
            issuer = self._issuer(symbol)
            sector = self._sector(symbol)
            industry = self._industry(symbol)
            if symbol in closes:
                mark = float(closes[symbol])
            elif self.day is not None and self.held_mark is not None:
                try:
                    mark = float(self.held_mark(self.day, symbol))
                except Exception as exc:  # fail closed on unverified gap marks
                    raise ValueError(
                        f"pooled plan lacks verified mark for held security: {symbol}"
                    ) from exc
            else:
                raise ValueError(f"pooled plan lacks mark for held security: {symbol}")
            if not isfinite(mark) or mark <= 0:
                raise ValueError(
                    f"pooled plan has invalid mark for held security: {symbol}"
                )
            marked = D(str(mark)) * int(quantity)
            issuer_value[issuer] += marked
            sector_value[sector] += marked
            industry_issuers[industry].add(issuer)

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
            industry = self._industry(symbol)
            issuer_room = self.issuer_limit * equity_d - issuer_value[issuer]
            sector_room = self.sector_limit * equity_d - sector_value[sector]
            by_issuer = int(issuer_room / limit_d) if issuer_room > 0 else 0
            by_sector = int(sector_room / limit_d) if sector_room > 0 else 0
            new_in_industry = issuer not in industry_issuers[industry]
            by_industry = (
                quantity_requested
                if not new_in_industry
                or len(industry_issuers[industry]) < self.industry_limit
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
                industry_issuers[industry].add(issuer)
            if quantity_requested == 0:
                reason = "NO_WHOLE_SHARE_TARGET"
            elif by_industry == 0:
                reason = "INDUSTRY_CAP"
            elif by_issuer == 0:
                reason = "ISSUER_CAP"
            elif by_sector == 0:
                reason = "SECTOR_CAP"
            elif quantity < capped:
                reason = "CASH_LIMIT"
            elif capped < quantity_requested:
                reason = "ISSUER_CAP" if by_issuer <= by_sector else "SECTOR_CAP"
            else:
                reason = "RESERVED"
            rows[symbol] = {
                "requested_shares": quantity_requested,
                "limit_inr": limit,
                "issuer": issuer,
                "sector": sector,
                "industry": industry,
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


def verify_pooled_fills(
    panel: Mapping[str, Any],
    fills: list[tuple[Any, ...]],
    actions: Mapping[date, Mapping[str, float]] | None,
    locked_symbols: Mapping[date, set[str]] | None,
    entry_blocked: Mapping[date, set[str]] | None,
) -> None:
    """Reject fills off the raw session bar or on action/lock/blocked dates."""
    data = panel[0]
    for day, phase, symbol, side, _quantity, price, _fee, _sleeve in fills:
        series = data[symbol]
        index = series.date_to_idx.get(day)
        if index is None:
            raise ValueError(f"pooled fill lacks raw session bar: {symbol} {day}")
        bar = series.bars[index]
        if (
            symbol in (actions or {}).get(day, {})
            or symbol in (locked_symbols or {}).get(day, ())
            or (side == "BUY" and symbol in (entry_blocked or {}).get(day, ()))
            or (phase == "OPEN" and abs(price - bar.open) > 1e-8)
            or not bar.low - 1e-8 <= price <= bar.high + 1e-8
        ):
            raise ValueError(
                f"pooled fill inconsistent with raw session or action: {symbol} {day}"
            )


def first_open_capital_attribution(  # noqa: C901 - deterministic waterfall
    days: list[date] | tuple[date, ...],
    curve: list[float] | tuple[float, ...],
    fills: list[tuple[Any, ...]],
    planner_logs: Mapping[str, Mapping[str, Any]],
    data: Mapping[str, Any],
    *,
    regimes: Mapping[date, tuple[str, int, int, float | None]] | None = None,
) -> dict[str, Any] | None:
    """Additively decompose first-open idle cash without a first-cause shortcut.

    Every rupee of post-fill cash is assigned to strategy target reduction,
    whole-share rounding, review-to-open price movement, pooled cap clipping,
    cash reservation clipping, unfilled/unexecuted reservations and fees.
    The components reconcile exactly to actual cash after the first open.
    """
    if not fills or not days:
        return None
    first_day = fills[0][0]
    if first_day not in days:
        return None
    index = list(days).index(first_day)
    if index == 0:
        return None
    review_day = days[index - 1]
    plan = planner_logs.get(str(review_day))
    if plan is None:
        return None
    first_fills = [fill for fill in fills if fill[0] == first_day]
    if any(fill[3] != "BUY" for fill in first_fills):
        raise ValueError("first open attribution requires a first-open buy ledger")
    filled = Counter()
    for fill in first_fills:
        filled[str(fill[2])] += int(fill[4])
    targets = plan["targets"]
    weights = plan["weights"]
    if set(weights) != set(targets):
        raise ValueError(
            "first open attribution requires every target weight in plan targets"
        )
    if set(filled) - set(targets):
        raise ValueError("first open attribution has fills outside reviewed targets")
    rows = {}
    totals = Counter()
    for symbol, row in targets.items():
        series = data[symbol]
        review_index = series.date_to_idx.get(review_day)
        if review_index is None:
            raise ValueError("first open attribution lacks review close")
        close_review = float(series.bars[review_index].close)
        open_index = series.date_to_idx.get(first_day)
        if open_index is None:
            open_anchor = close_review
            open_status = "missing_open_valued_at_review_close"
        else:
            open_anchor = float(series.bars[open_index].open)
            open_status = "observed_open"
        requested = int(row["requested_shares"])
        quantity_cap = int(row["quantity_cap"])
        reserved = int(row["reserved_shares"])
        actual = int(filled.get(symbol, 0))
        if actual > reserved or reserved > quantity_cap or quantity_cap > requested:
            raise ValueError("first open reservation hierarchy is inconsistent")
        values = {
            "requested_close_inr": requested * close_review,
            "requested_open_inr": requested * open_anchor,
            "quantity_cap_open_inr": quantity_cap * open_anchor,
            "reserved_open_inr": reserved * open_anchor,
            "filled_open_inr": actual * open_anchor,
        }
        for key, value in values.items():
            totals[key] += value
        rows[symbol] = {
            "review": str(review_day),
            "first_open": str(first_day),
            "limit_inr": float(row.get("limit_inr", 0.0)),
            "requested_shares": requested,
            "quantity_cap": quantity_cap,
            "reserved_shares": reserved,
            "filled_shares": actual,
            "review_close_inr": close_review,
            "open_anchor_inr": open_anchor,
            "open_status": open_status,
            "reason": row.get("reason"),
            "issuer": row.get("issuer"),
            "sector": row.get("sector"),
            "industry": row.get("industry"),
            **values,
        }
    weights_sum = sum(float(value) for value in weights.values())
    equity_review = float(plan["equity_inr"])
    starting = float(curve[0])
    weights_equity = weights_sum * equity_review
    fees = float(sum(fill[6] for fill in first_fills))
    components = {
        "review_equity_gap_inr": starting - equity_review,
        "strategy_weight_shortfall_inr": equity_review - weights_equity,
        "whole_share_rounding_inr": weights_equity - totals["requested_close_inr"],
        "review_close_to_open_price_move_inr": (
            totals["requested_close_inr"] - totals["requested_open_inr"]
        ),
        "pooled_cap_clipping_inr": (
            totals["requested_open_inr"] - totals["quantity_cap_open_inr"]
        ),
        "cash_reservation_clipping_inr": (
            totals["quantity_cap_open_inr"] - totals["reserved_open_inr"]
        ),
        "unfilled_reservation_or_execution_inr": (
            totals["reserved_open_inr"] - totals["filled_open_inr"]
        ),
        "fees_inr": -fees,
    }
    idle_cash = starting - totals["filled_open_inr"] - fees
    if abs(sum(components.values()) - idle_cash) > 0.01:
        raise ValueError("first open idle capital attribution does not reconcile")
    regime = regimes.get(review_day) if regimes is not None else None
    label = regime[0] if regime else "unknown"
    if len(weights) < 10 and weights_sum < 0.95:
        strategy_cause = "insufficient_eligible_names"
    elif weights_sum < 0.95 and label == "bear":
        strategy_cause = "weak_market_bear_target_reduction"
    elif weights_sum < 0.95 and label == "sideways":
        strategy_cause = "breadth_or_sideways_target_reduction"
    elif weights_sum < 0.95:
        strategy_cause = "other_strategy_target_reduction"
    else:
        strategy_cause = "full_strategy_target"
    return {
        "review_session": str(review_day),
        "first_open_session": str(first_day),
        "starting_equity_inr": starting,
        "review_equity_inr": equity_review,
        "invested_at_open_inr": totals["filled_open_inr"],
        "idle_cash_after_open_inr": idle_cash,
        "fees_inr": fees,
        "reservation_budget_inr": float(plan.get("reservation_budget_inr", 0.0)),
        "invested_pct_at_open": 100 * totals["filled_open_inr"] / (starting - fees),
        "target_weight_sum_pct": 100 * weights_sum,
        "target_names": len(weights),
        "weights": {str(k): float(v) for k, v in weights.items()},
        "regime": list(regime) if regime else None,
        "strategy_weight_shortfall_detail": strategy_cause,
        "components_inr": components,
        "components_pct_starting_equity": {
            key: 100 * value / starting for key, value in components.items()
        },
        "components_excluding_fee_add_to_capital_before_fee_inr": sum(
            value for key, value in components.items() if key != "fees_inr"
        ),
        "per_symbol": rows,
        "actual_first_open_fills": len(first_fills),
        "method": "additive exact reserve-to-fill waterfall; components sum to post-fill cash",
    }


def turnover_fee_audit(  # noqa: C901 - deterministic ledger classification
    days: list[date] | tuple[date, ...],
    curve: list[float] | tuple[float, ...],
    fills: list[tuple[Any, ...]],
    *,
    actions: Mapping[date, Mapping[str, float]] | None = None,
    transfers: Mapping[date, Mapping[str, str]] | None = None,
) -> dict[str, Any]:
    """Classify fills into instrument entries/exits and adds/trims with costs."""
    positions: dict[tuple[str, str], int] = defaultdict(int)
    by_day: dict[date, list[tuple[Any, ...]]] = defaultdict(list)
    for fill in fills:
        by_day[fill[0]].append(fill)
    counts = Counter()
    notional = Counter()
    fees = Counter()
    all_notional = all_fees = 0.0
    days_with_fills = 0
    for day in days:
        for symbol, factor in (actions or {}).get(day, {}).items():
            for key in list(positions):
                if key[1] == symbol:
                    positions[key] = int(positions[key] * factor)
        for old, new in (transfers or {}).get(day, {}).items():
            for key in list(positions):
                if key[1] == old:
                    moved = positions.pop(key)
                    positions[(key[0], new)] += moved
        day_fills = by_day.pop(day, [])
        if day_fills:
            days_with_fills += 1
        for fill in day_fills:
            _, phase, symbol, side, quantity, price, fee, sleeve = fill
            if phase != "OPEN" or side not in ("BUY", "SELL"):
                raise ValueError("turnover audit received unsupported fill")
            key = (str(sleeve), str(symbol))
            quantity = int(quantity)
            value = quantity * float(price)
            before = positions[key]
            if side == "BUY":
                kind = "entry" if before == 0 else "add"
                positions[key] = before + quantity
            elif before >= quantity:
                after = before - quantity
                kind = "exit" if after == 0 else "trim"
                positions[key] = after
            else:
                kind = "unmatched_sell"
                positions[key] = 0
            group = (
                "rebalancing_add_trim"
                if kind in {"add", "trim", "unmatched_sell"}
                else "selection_entry_exit"
            )
            counts[group] += 1
            counts[f"{group}:{kind}"] += 1
            notional[group] += value
            fees[group] += float(fee)
            all_notional += value
            all_fees += float(fee)
    if by_day:
        raise ValueError("turnover audit fill outside calendar")
    span_days = (days[-1] - days[0]).days + 1
    years = max(span_days / 365.25, 1 / 365.25)
    avg_nav = mean(float(value) for value in curve[1:])
    return {
        "fills": len(fills),
        "days_with_fills": days_with_fills,
        "span_years": years,
        "average_nav_inr": avg_nav,
        "gross_turnover_inr": all_notional,
        "fees_inr": all_fees,
        "turnover_x_average_nav_per_year": all_notional / avg_nav / years,
        "fees_bps_of_turnover": 10000 * all_fees / all_notional
        if all_notional
        else None,
        "fees_bps_of_average_nav_per_year": 10000 * all_fees / avg_nav / years,
        "selection_entry_exit": {
            "fills": counts["selection_entry_exit"],
            "turnover_inr": notional["selection_entry_exit"],
            "fees_inr": fees["selection_entry_exit"],
            "share_of_turnover_pct": 100
            * notional["selection_entry_exit"]
            / all_notional
            if all_notional
            else None,
        },
        "rebalancing_add_trim": {
            "fills": counts["rebalancing_add_trim"],
            "turnover_inr": notional["rebalancing_add_trim"],
            "fees_inr": fees["rebalancing_add_trim"],
            "share_of_turnover_pct": 100
            * notional["rebalancing_add_trim"]
            / all_notional
            if all_notional
            else None,
        },
        "by_kind": {
            key: {"fills": count} for key, count in sorted(counts.items()) if ":" in key
        },
    }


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
    sectors = {symbol: f"Sector {i // 2}" for i, symbol in enumerate(symbols)}
    industries = {symbol: f"Industry {i}" for i, symbol in enumerate(symbols)}
    identities = {
        symbol: (
            next(
                f"INE{i:04d}A010{digit}"
                for digit in "0123456789"
                if _isin_checksum_valid(f"INE{i:04d}A010{digit}")
            ),
            f"Company {i}",
            "EQ",
        )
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
        industries,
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
    "CLASSIFICATION_PROXY_NOTE",
    "SelectivePooledPlanner",
    "classification_label",
    "eligibility_decisions",
    "first_open_capital_attribution",
    "issuer_code",
    "make_selective_review",
    "reference_states",
    "run_q01_fixture",
    "security_isin",
    "tick_limit",
    "turnover_fee_audit",
    "verify_pooled_fills",
]
