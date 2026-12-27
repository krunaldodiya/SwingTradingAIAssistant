"""Configurable rotating-allocation Selective Sizing research experiment.

Research-only. Reuses the frozen portfolio research/precommitted/delivery
engines and changes only the number of rotating allocation books and their
cyclic daily review schedule. Rotation-4 keeps the frozen original phases and
rules exactly.
"""

from __future__ import annotations

import hashlib
import json
import math
import statistics
import threading
import time
from collections import Counter, defaultdict
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from fractions import Fraction
from itertools import cycle
from pathlib import Path
from typing import Any

import delivery_costs
import performance_contract as perf_contract
import portfolio_research as research
import portfolio_utilization as utilization
import precommitted
import rotation
import round_trips
import selective_corrected_comparison as corrected
import selective_pooled as pooled
import selective_universe_comparison as comparison
import study

CAPITAL = 1_000_000.0
COST_LEVELS = (25, 50)
EXTRA_BY_COST = {25: 0, 50: 25}
ORIGINAL_PHASES = tuple(rotation.PHASES)
VARIANTS: dict[int, str] = {
    1: "Rotation-1",
    2: "Rotation-2",
    3: "Rotation-3",
    4: "Rotation-4",
    5: "Rotation-5",
    6: "Rotation-6",
    10: "Rotation-10",
}
PHASE_LOCK = threading.RLock()


@dataclass(frozen=True)
class RotationVariant:
    allocations: int
    label: str
    sleeve_fraction: Fraction
    per_stock_fraction: Fraction
    phases: tuple[int, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "allocations": self.allocations,
            "label": self.label,
            "sleeve_fraction": str(self.sleeve_fraction),
            "sleeve_pct": float(100 * self.sleeve_fraction),
            "per_stock_fraction": str(self.per_stock_fraction),
            "per_stock_pct": float(100 * self.per_stock_fraction),
            "phases": list(self.phases),
        }


def variant_spec(allocations: int) -> RotationVariant:
    if allocations not in VARIANTS:
        raise ValueError(f"unsupported rotating allocation count: {allocations}")
    phases = ORIGINAL_PHASES if allocations == 4 else tuple(range(allocations))
    return RotationVariant(
        allocations=allocations,
        label=VARIANTS[allocations],
        sleeve_fraction=Fraction(1, allocations),
        per_stock_fraction=Fraction(1, 10 * allocations),
        phases=phases,
    )


def variants() -> tuple[RotationVariant, ...]:
    return tuple(variant_spec(n) for n in VARIANTS)


@contextmanager
def phase_context(phases: tuple[int, ...]) -> Iterator[tuple[int, ...]]:
    """Serialize the explicit frozen-engine PHASES override and restore it."""
    if not phases or len(set(phases)) != len(phases):
        raise ValueError("allocation phases must be non-empty and unique")
    with PHASE_LOCK:
        previous = tuple(rotation.PHASES)
        rotation.PHASES = phases
        try:
            yield phases
        finally:
            rotation.PHASES = previous


def allocation_phase_context(allocations: int) -> Iterator[tuple[int, ...]]:
    return phase_context(variant_spec(allocations).phases)


class ZeroCostDeliveryExecution(delivery_costs.DeliveryExecution):
    """Gross-before-modeled-cost execution with the same whole-share mechanics.

    Preserves rank-ordered reservations, whole-share targets, limit prices,
    participation caps and no-same-open-proceeds rules while charging zero
    brokerage/taxes/stress. Used only for the explicit gross-sensitivity arm.
    """

    def planner(self, native: Any) -> Any:
        def plan(
            book: Mapping[str, int],
            cash: float,
            weights: Mapping[str, float],
            closes: Mapping[str, float],
            equity: float,
            fee: float,
            limit_buffer: float = 0.03,
            **kwargs: Any,
        ) -> tuple[dict[str, int], dict[str, tuple[int, float]]]:
            if (
                fee
                or not kwargs.get("whole_shares")
                or not kwargs.get("reserve_by_rank")
            ):
                raise ValueError(
                    "requires zero flat fee and daily whole-share rank priority"
                )
            requested = kwargs.setdefault("requested", {})
            sells, _ = native(
                book, cash, weights, closes, equity, fee, limit_buffer, **kwargs
            )
            budget = Decimal(str(cash))
            buys: dict[str, tuple[int, float]] = {}
            for symbol in weights:
                if symbol not in requested:
                    continue
                target, limit = requested[symbol]
                limit_d = Decimal(str(limit))
                qty = min(int(target), int(budget / limit_d)) if limit_d > 0 else 0
                if qty:
                    budget -= limit_d * qty
                    buys[symbol] = (qty, limit)
            return sells, buys

        return plan

    def price_fill(self, index: int) -> float:
        day, phase, name, side, qty, price, paid, sleeve = self.fills[index]
        if phase != "OPEN" or paid or int(qty) != qty:
            raise ValueError("invalid daily order")
        if side not in ("BUY", "SELL"):
            raise ValueError("invalid fill side")
        self.fills[index] = (day, phase, name, side, qty, price, 0.0, sleeve)
        return 0.0

    def executor(self, native: Any) -> Any:
        def execute(
            book: dict[str, int],
            cash: float,
            sells: dict[str, int],
            buys: dict[str, tuple[int, float]],
            opens: dict[str, float],
            fee: float,
        ) -> tuple[float, float]:
            if fee:
                raise ValueError("delivery rates cannot stack with flat fees")
            spent = 0.0
            while self.cursor < len(self.fills):
                self.price_fill(self.cursor)
                _day, _phase, _name, side, qty, price, _paid, _sleeve = self.fills[
                    self.cursor
                ]
                if side == "BUY":
                    spent += qty * price
                self.cursor += 1
            if spent > cash + 1e-6:
                raise ValueError("delivery purchases require opening sale proceeds")
            cash, turnover = native(book, cash, sells, buys, opens, fee)
            if cash < -1e-6:
                raise ValueError("gross account negative cash")
            return cash, turnover

        return execute


@dataclass
class RotationContext:
    """Prepared validated panel plus reusable expensive reference lookups."""

    panel_kind: str  # corrected | symmetric
    universe: str
    panel: Any  # raw panel tuple used by frozen engine
    features: Any  # amended/full feature tuple used for reviews/sectors
    orders: Mapping[int, Any]
    rankings: Mapping[int, Any]
    regimes: Mapping[date, Any]
    indices: Mapping[date, int]
    days: list[date]
    sectors: Mapping[str, str]
    actions: Mapping[date, Any]
    locks: Mapping[date, Any]
    blocked: Mapping[date, Any]
    announced: Mapping[date, Any]
    transfers: Mapping[date, Any]
    bonus: Mapping[date, Any]
    marks: Mapping[date, Any] | None
    verified: Mapping[date, Any] | None
    security_ids: Mapping[str, str]
    prior_reference: Any
    cross: Any
    corrected_ctx: dict[str, Any] | None = None
    symmetric_data: dict[str, Any] | None = None
    daily_reference_curves: dict[int, Any] = field(default_factory=dict)
    daily_reference_metrics: dict[int, dict[str, Any]] = field(default_factory=dict)
    trigger_flags: dict[int, dict[date, bool]] = field(default_factory=dict)
    trigger_diagnostics: dict[int, dict[str, Any]] = field(default_factory=dict)
    context_sha256: str = ""
    data_sha256: str = ""

    def slice_days(self, year: int | None, start: date | None = None) -> list[date]:
        days = (
            list(self.days)
            if year is None
            else [d for d in self.days if d.year == year]
        )
        if start is not None:
            days = [d for d in days if d >= start]
        return days

    def filtered_mapping(
        self, mapping: Mapping[date, Any] | None, day_set: set[date]
    ) -> dict[date, Any]:
        if not mapping:
            return {}
        return {day: value for day, value in mapping.items() if day in day_set}

    def orders_for(self, days: list[date]) -> dict[int, Any]:
        full_index = {day: i for i, day in enumerate(self.days)}
        if len(days) == len(self.days) and days[0] == self.days[0]:
            return dict(self.orders)
        return {i: self.orders[full_index[day]] for i, day in enumerate(days)}


@dataclass
class ReplayResult:
    allocations: int
    variant: str
    cost_bps: int | None
    extra_round_trip_bps: int | None
    gross: bool
    year: int | None
    days: list[date]
    curve: list[float]
    fills: list[tuple[Any, ...]]
    review: Any
    selection_events: list[dict[str, Any]]
    terminal: dict[str, Any]
    budget: Any
    elapsed_s: float
    phases: tuple[int, ...]
    review_record: dict[str, Any] = field(default_factory=dict)
    review_counts: dict[str, int] = field(default_factory=dict)
    fill_reasons: list[Any] = field(default_factory=list)
    guard: Any = None
    execution: Any = None
    review_targets: list[dict[str, Any]] = field(default_factory=list)


def _dict_sha256(payload: Any) -> str:
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, default=str, allow_nan=False).encode()
    ).hexdigest()


def corrected_context(data_root: Path | None = None) -> RotationContext:
    """Build the amended corrected Nifty 500 panel exactly as retained evidence."""
    previous = corrected.DATA_ROOT
    try:
        if data_root is not None:
            corrected.DATA_ROOT = Path(data_root)
        captured = corrected._capture_inputs()
        ctx = corrected._prepare_corrected(captured)
    finally:
        corrected.DATA_ROOT = previous
    features = ctx["features"]
    inputs = ctx["inputs"]
    days = list(ctx["days"])
    prior_lookup = precommitted.prior_traded_value(ctx["panel"][0], features[1][0])
    security_ids = ctx["security_ids"]
    (
        actions,
        locks,
        blocked,
        marks,
        announced,
        cross,
        transfers,
        bonus,
        uncertain,
        verified,
    ) = inputs
    context = RotationContext(
        panel_kind="corrected",
        universe="NIFTY_500",
        panel=ctx["panel"],
        features=features,
        orders=ctx["orders"],
        rankings=ctx["rankings"],
        regimes=ctx["regimes"],
        indices=ctx["indices"],
        days=days,
        sectors=features[2],
        actions=actions,
        locks=locks,
        blocked=blocked,
        announced=announced,
        transfers=transfers,
        bonus=bonus,
        marks=marks,
        verified=verified,
        security_ids=security_ids,
        prior_reference=prior_lookup,
        cross=cross,
        corrected_ctx=ctx,
    )
    context.context_sha256 = _context_digest(context)
    context.data_sha256 = _data_content_digest(context)
    return context


def symmetric_contexts(
    data_root: Path | None = None,
    *,
    root: Path | None = None,
    labels: tuple[str, ...] = ("nifty500", "nifty200"),
) -> dict[str, RotationContext]:
    """Prepare matched symmetric Nifty 500 and Nifty 200 exploratory panels."""
    root = (
        Path(data_root)
        if data_root is not None
        else (root or Path.home() / "SwingTradingAIAssistantData")
    )
    root = root.resolve()
    inputs = comparison._membership_inputs(root)
    output: dict[str, RotationContext] = {}
    for label in labels:
        data = comparison.load_panel(label, root, inputs)
        panel = data["panel"]
        featured = data["featured"]
        daily_orders, rankings, regimes, _schedule, indices = comparison._daily_inputs(
            data
        )
        universe = {"nifty500": "NIFTY_500", "nifty200": "NIFTY_200"}[label]
        security_ids = {s: v[0] for s, v in data["symbols"].items()}
        prior_lookup = precommitted.prior_traded_value(panel[0], featured[1][0])
        context = RotationContext(
            panel_kind="symmetric",
            universe=universe,
            panel=panel,
            features=featured,
            orders=daily_orders,
            rankings=rankings,
            regimes=regimes,
            indices=indices,
            days=list(panel[-1]),
            sectors=featured[2],
            actions=data["actions"],
            locks=data["locks"],
            blocked=data["blocked"],
            announced={},
            transfers={},
            bonus=data.get("bonus", {}),
            marks=None,
            verified=None,
            security_ids=security_ids,
            prior_reference=prior_lookup,
            cross=panel[1],
            symmetric_data=data,
        )
        context.context_sha256 = _context_digest(context)
        context.data_sha256 = _data_content_digest(context)
        output[universe] = context
    return output


def _canonical_payload(value: Any) -> Any:
    """Convert prepared data into a deterministic JSON-compatible structure."""
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    if isinstance(value, (date, Path, Fraction, Decimal)):
        return str(value)
    if isinstance(value, Mapping):
        return [
            [str(key), _canonical_payload(item)]
            for key, item in sorted(value.items(), key=lambda pair: str(pair[0]))
        ]
    if isinstance(value, (list, tuple)):
        return [_canonical_payload(item) for item in value]
    if isinstance(value, (set, frozenset)):
        items = [_canonical_payload(item) for item in value]
        return sorted(items, key=lambda item: json.dumps(item, sort_keys=True))
    return repr(value)


def _data_content_digest(context: RotationContext) -> str:
    """Hash actual price bars and the complete dated decision/action inputs."""
    digest = hashlib.sha256()

    def update_payload(label: str, payload: Any) -> None:
        digest.update(label.encode())
        digest.update(b"\n")
        digest.update(
            json.dumps(
                _canonical_payload(payload),
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            ).encode()
        )
        digest.update(b"\n")

    def update_mapping(label: str, mapping: Mapping[Any, Any] | None) -> None:
        digest.update(label.encode())
        digest.update(b"\n")
        if not mapping:
            return
        for key, value in sorted(mapping.items(), key=lambda pair: str(pair[0])):
            update_payload(str(key), value)

    def update_series(label: str, mapping: Mapping[str, Any]) -> None:
        digest.update(label.encode())
        digest.update(b"\n")
        for symbol in sorted(mapping):
            series = mapping[symbol]
            digest.update(symbol.encode())
            digest.update(b"\n")
            for bar in series.bars:
                digest.update(
                    (
                        f"{bar.session.isoformat()}|{bar.open!r}|{bar.high!r}|"
                        f"{bar.low!r}|{bar.close!r}|{bar.volume!r}\n"
                    ).encode()
                )
            digest.update(b"\n")

    update_series("panel.raw.bars", context.panel[0])
    update_series("features.adjusted.bars", context.features[0])
    update_payload("panel.cross", context.panel[1])
    update_payload("features.cross", context.features[1])
    update_payload("days", [day.isoformat() for day in context.days])
    update_payload("sectors", context.sectors)
    update_payload("security_ids", context.security_ids)
    update_mapping("orders", context.orders)
    update_mapping("rankings", context.rankings)
    update_mapping("regimes", context.regimes)
    update_mapping("indices", context.indices)
    update_mapping("actions", context.actions)
    update_mapping("locks", context.locks)
    update_mapping("blocked", context.blocked)
    update_mapping("announced", context.announced)
    update_mapping("transfers", context.transfers)
    update_mapping("bonus", context.bonus)
    update_mapping("marks", context.marks)
    update_mapping("verified", context.verified)
    update_payload("context_metadata_sha256", context.context_sha256)
    return digest.hexdigest()


def _context_digest(context: RotationContext) -> str:
    days = context.days
    metadata = {
        "panel_kind": context.panel_kind,
        "universe": context.universe,
        "start": str(days[0]),
        "end": str(days[-1]),
        "sessions": len(days),
        "symbols": len(context.features[0]),
        "orders": len(context.orders),
        "rankings": len(context.rankings),
        "actions": len(context.actions),
        "transfers": len(context.transfers),
        "notice_stats": context.corrected_ctx.get("notice_stats")
        if context.corrected_ctx
        else None,
        "split_audit": context.corrected_ctx.get("split_audit")
        if context.corrected_ctx
        else None,
    }
    return _dict_sha256(metadata)


def _selected_context_data(
    context: RotationContext, days: list[date]
) -> tuple[
    Any,
    Any,
    dict[int, Any],
    dict[date, Any],
    dict[date, Any],
    dict[date, Any],
    dict[date, Any],
    dict[date, Any],
    dict[date, Any],
    set[date],
]:
    day_set = set(days)
    if days == context.days:
        panel = context.panel
        features = context.features
        orders = dict(context.orders)
    else:
        panel = (*context.panel[:-1], days)
        features = context.features
        orders = context.orders_for(days)
    actions = context.filtered_mapping(context.actions, day_set)
    locks = context.filtered_mapping(context.locks, day_set)
    blocked = context.filtered_mapping(context.blocked, day_set)
    announced = context.filtered_mapping(context.announced, day_set)
    transfers = context.filtered_mapping(context.transfers, day_set)
    bonus = context.filtered_mapping(context.bonus, day_set)
    return (
        panel,
        features,
        orders,
        actions,
        locks,
        blocked,
        announced,
        transfers,
        bonus,
        day_set,
    )


def run_variant(
    context: RotationContext,
    allocations: int,
    *,
    cost_bps: int | None,
    flags: Mapping[date, bool] | None = None,
    gross: bool = False,
    year: int | None = None,
    start: date | None = None,
    phase_offset: int = 0,
    collect_selection_events: bool = True,
) -> ReplayResult:
    """Run one allocation-count variant on a prepared panel/period."""
    spec = variant_spec(allocations)
    if gross:
        extra = 0
        if cost_bps is not None:
            raise ValueError("gross arm has no modeled cost bps")
    else:
        if cost_bps not in EXTRA_BY_COST:
            raise ValueError(f"unsupported cost_bps: {cost_bps}")
        extra = EXTRA_BY_COST[cost_bps]
    days = context.slice_days(year, start)
    if not days:
        raise ValueError(f"no sessions for requested period: {year} {start}")
    spec_phases = spec.phases
    if phase_offset:
        phases_run = (
            spec_phases[phase_offset % len(spec_phases) :]
            + spec_phases[: phase_offset % len(spec_phases)]
        )
    else:
        phases_run = spec_phases
    (
        panel_run,
        features,
        orders,
        actions,
        locks,
        blocked,
        announced,
        transfers,
        bonus,
        _,
    ) = _selected_context_data(context, days)
    started = time.perf_counter()
    fills: list[tuple[Any, ...]] = []
    terminal: dict[str, Any] = {}
    events: list[dict[str, Any]] = []
    review_log: list[dict[str, Any]] = []
    with phase_context(phases_run) as phases:
        schedule = research.daily_rank_first_schedule(days)
        base_review = pooled.make_selective_review(
            context.regimes,
            context.rankings,
            context.indices,
            context.sectors,
            flags or {},
            announced=context.announced if context.panel_kind == "corrected" else None,
        )

        def review(day: date, book: dict[str, int], weights: dict[str, float]) -> Any:
            result = base_review(day, book, weights)
            if len(review_log) < 20000:
                review_log.append(
                    {
                        "day": day,
                        "book": dict(book),
                        "input_weights": dict(weights),
                        "target_weights": dict(result),
                        "target_exposure": float(sum(result.values())),
                    }
                )
            return result

        review.counts = base_review.counts  # type: ignore[attr-defined]
        review.record = base_review.record  # type: ignore[attr-defined]
        if gross:
            execution: Any = ZeroCostDeliveryExecution(fills, context.security_ids)
        else:
            execution = delivery_costs.DeliveryExecution(
                fills, context.security_ids, extra_bps=extra
            )
        guard: Any = None
        if context.panel_kind == "corrected":
            capacity: Any = corrected.capacity
            budget = capacity.AuditedBudget(context.prior_reference)
            guard = capacity.VerifiedMarks(context.marks or {}, context.verified or {})
            extra_kwargs: dict[str, Any] = {
                "gap_marks": guard,
                "delivery_capacity_v2": True
                if days == context.days
                else bool(transfers),
            }
        else:
            budget = precommitted.LiquidityBudget(context.prior_reference, 0.005)
            extra_kwargs = {"delivery_capacity_v2": False}
        curve, fills = research.matrix_account(
            panel_run,
            features,
            {},
            orders,
            "breadth_buffer",
            0,
            CAPITAL,
            actions,
            locks,
            entry_blocked=blocked,
            announced_exits=announced if context.panel_kind == "corrected" else None,
            liquidity=budget,
            reserve_by_rank=True,
            whole_shares=True,
            terminal_state=terminal,
            position_transfers=transfers if context.panel_kind == "corrected" else None,
            bonus_trade_restrictions=bonus,
            selection_events=events if collect_selection_events else None,
            review_schedule=schedule,
            rebalance_weights=review,
            delivery_execution=execution,
            **extra_kwargs,
        )
    elapsed = time.perf_counter() - started
    return ReplayResult(
        allocations=allocations,
        variant=spec.label,
        cost_bps=cost_bps,
        extra_round_trip_bps=None if gross else extra,
        gross=gross,
        year=year,
        days=days,
        curve=list(curve),
        fills=list(fills),
        review=review,
        selection_events=events,
        terminal=terminal,
        budget=budget,
        elapsed_s=elapsed,
        phases=phases,
        review_record=dict(getattr(base_review, "record", {})),
        review_counts=dict(getattr(base_review, "counts", {})),
        guard=guard,
        execution=execution,
        review_targets=review_log,
    )


def compute_daily_reference(
    context: RotationContext, cost_bps: int
) -> tuple[dict[str, Any], dict[date, bool], dict[str, Any], list[float]]:
    """Run the matched Rank-First Daily reference and derive trigger flags."""
    extra = EXTRA_BY_COST[cost_bps]
    if context.panel_kind == "corrected":
        if context.corrected_ctx is None:
            raise ValueError("corrected context missing captured inputs")
        curve, fills, _row, _review, _budget, guard = corrected._run_four_sleeve(
            context.corrected_ctx, extra, None
        )
        metrics = corrected.comparison._account_metrics(
            context.panel,
            {"actions": context.actions, "position_transfers": context.transfers},
            curve,
            fills,
            profile="rank-first-daily",
            universe="NIFTY_500",
            extra=extra,
            flags=None,
            regimes=context.regimes,
            gap_marks=guard,
            position_transfers=context.transfers,
            verified_close_marks=context.verified,
            report_cross=context.cross,
        )
    else:
        if context.symmetric_data is None:
            raise ValueError("symmetric context missing data")
        data = context.symmetric_data
        schedule = research.daily_rank_first_schedule(context.days)
        curve, fills, _exec, _review, _logs = comparison._official_control(
            data,
            context.orders,
            context.regimes,
            schedule,
            context.rankings,
            context.indices,
            extra,
        )
        metrics = comparison._account_metrics(
            context.panel,
            data,
            curve,
            fills,
            profile="rank-first-daily",
            universe=context.universe,
            extra=extra,
            flags=None,
            regimes=context.regimes,
        )
    flags, diagnostics = pooled.eligibility_decisions(
        context.days, curve, context.regimes
    )
    return metrics, flags, diagnostics, list(curve)


def compute_gross_daily_reference(
    context: RotationContext,
) -> tuple[dict[date, bool], dict[str, Any], list[float]]:
    """Gross-before-cost Daily reference for the gross sensitivity arm."""
    if context.panel_kind == "corrected":
        days = context.days
        review = pooled.make_selective_review(
            context.regimes,
            context.rankings,
            context.indices,
            context.sectors,
            dict.fromkeys(days, False),
            announced=context.announced,
        )
        fills: list[tuple[Any, ...]] = []
        execution = ZeroCostDeliveryExecution(fills, context.security_ids)
        capacity: Any = corrected.capacity
        budget = capacity.AuditedBudget(context.prior_reference)
        guard = capacity.VerifiedMarks(context.marks or {}, context.verified or {})
        with phase_context(variant_spec(4).phases):
            schedule = research.daily_rank_first_schedule(days)
            curve, fills = research.matrix_account(
                context.panel,
                context.features,
                {},
                context.orders,
                "breadth_buffer",
                0,
                CAPITAL,
                context.actions,
                context.locks,
                entry_blocked=context.blocked,
                gap_marks=guard,
                announced_exits=context.announced,
                liquidity=budget,
                reserve_by_rank=True,
                whole_shares=True,
                position_transfers=context.transfers,
                bonus_trade_restrictions=context.bonus,
                selection_events=[],
                review_schedule=schedule,
                rebalance_weights=review,
                delivery_execution=execution,
                delivery_capacity_v2=True,
            )
        flags, diagnostics = pooled.eligibility_decisions(days, curve, context.regimes)
        return flags, diagnostics, list(curve)
    if context.symmetric_data is None:
        raise ValueError("symmetric context missing data")
    days = context.days
    fills = []
    execution = ZeroCostDeliveryExecution(fills, context.security_ids)
    budget = precommitted.LiquidityBudget(context.prior_reference, 0.005)
    retain = comparison._control_retain(
        context.regimes, context.rankings, context.indices, context.sectors
    )
    with phase_context(variant_spec(4).phases):
        schedule = research.daily_rank_first_schedule(days)
        curve, fills = research.matrix_account(
            context.panel,
            context.features,
            {},
            context.orders,
            "breadth_buffer",
            0,
            CAPITAL,
            context.actions,
            context.locks,
            entry_blocked=context.blocked,
            announced_exits=None,
            liquidity=budget,
            reserve_by_rank=True,
            whole_shares=True,
            position_transfers=None,
            bonus_trade_restrictions=context.bonus,
            review_schedule=schedule,
            rebalance_weights=retain,
            delivery_execution=execution,
            delivery_capacity_v2=False,
        )
    flags, diagnostics = pooled.eligibility_decisions(days, curve, context.regimes)
    return flags, diagnostics, list(curve)


# ---------------------------------------------------------------------------
# Accounting, cost, utilization, holdings and risk analytics
# ---------------------------------------------------------------------------

D = Decimal


def _span_days(days: list[date]) -> int:
    return (days[-1] - days[0]).days + 1


def cagr_pct(curve: list[float], days: list[date]) -> float:
    ratio = curve[-1] / curve[0]
    if ratio <= 0:
        return 0.0
    return 100.0 * (ratio ** (365.25 / max(_span_days(days), 1)) - 1.0)


def max_drawdown_pct(curve: list[float]) -> float:
    peak = curve[0]
    depth = 0.0
    for value in curve:
        peak = max(peak, value)
        depth = min(depth, value / peak - 1.0)
    return -100.0 * depth


def drawdown_episodes(
    curve: list[float], days: list[date], limit: int = 3
) -> list[dict[str, Any]]:
    episodes: list[dict[str, Any]] = []
    peak = 0
    trough = 0
    depth = 0.0
    in_drawdown = False
    for i, value in enumerate(curve):
        if value >= curve[peak]:
            if in_drawdown:
                episodes.append(
                    {
                        "peak": peak,
                        "trough": trough,
                        "recovery": i,
                        "depth": depth,
                    }
                )
            peak = i
            trough = i
            depth = 0.0
            in_drawdown = False
            continue
        dd = 1.0 - value / curve[peak]
        if dd > depth:
            depth = dd
            trough = i
            in_drawdown = True
    if in_drawdown:
        episodes.append(
            {"peak": peak, "trough": trough, "recovery": None, "depth": depth}
        )
    output = []
    for ep in sorted(episodes, key=lambda x: (-x["depth"], x["peak"], x["trough"]))[
        :limit
    ]:
        peak_i, trough_i, rec_i = ep["peak"], ep["trough"], ep["recovery"]
        output.append(
            {
                "peak": str(days[peak_i - 1]) if peak_i > 0 else "start",
                "trough": str(days[trough_i - 1]) if trough_i > 0 else "start",
                "recovery": str(days[rec_i - 1])
                if rec_i is not None and rec_i > 0
                else None,
                "drawdown_pct": 100.0 * ep["depth"],
                "peak_to_trough_sessions": trough_i - peak_i,
                "trough_to_recovery_sessions": rec_i - trough_i
                if rec_i is not None
                else None,
                "peak_to_recovery_sessions": rec_i - peak_i
                if rec_i is not None
                else None,
            }
        )
    return output


def recovery_details(curve: list[float], days: list[date]) -> dict[str, Any]:
    if len(curve) != len(days) + 1:
        raise ValueError("NAV curve and session calendar lengths differ")
    peak = trough = max_peak = 0
    depth = 0.0
    for i, value in enumerate(curve):
        if value > curve[peak]:
            peak = i
        dd = 1.0 - value / curve[peak]
        if dd > depth:
            trough, depth, max_peak = i, dd, peak
    recovery = next(
        (j for j in range(trough + 1, len(curve)) if curve[j] >= curve[max_peak]),
        None,
    )
    return {
        "max_drawdown_pct": 100.0 * depth,
        "peak": str(days[max_peak - 1]) if max_peak > 0 else "start",
        "trough": str(days[trough - 1]) if trough > 0 else "start",
        "recovery": str(days[recovery - 1])
        if recovery is not None and recovery > 0
        else None,
        "peak_to_trough_sessions": trough - max_peak,
        "trough_to_recovery_sessions": recovery - trough
        if recovery is not None
        else None,
        "peak_to_recovery_sessions": recovery - max_peak
        if recovery is not None
        else None,
        "peak_index": max_peak,
        "trough_index": trough,
        "recovery_index": recovery,
    }


def reconstruct_daily(
    context: RotationContext, replay: ReplayResult
) -> list[dict[str, Any]]:
    raw = [
        dict(
            zip(
                (
                    "day",
                    "phase",
                    "symbol",
                    "side",
                    "quantity",
                    "price",
                    "fee",
                    "sleeve",
                ),
                (str(row[0]), *row[1:]),
                strict=True,
            )
        )
        for row in replay.fills
    ]
    day_set = set(replay.days)
    if context.panel_kind == "corrected":
        gap_marks = replay.guard or corrected.capacity.VerifiedMarks(
            context.marks or {}, context.verified or {}
        )
        verified = context.verified or {}
        transfers = context.filtered_mapping(context.transfers, day_set)
    else:
        gap_marks = None
        verified = None
        transfers = None
    rows = utilization.reconstruct(
        replay.days,
        context.panel[0],
        context.panel[1] if context.panel_kind == "symmetric" else context.cross,
        raw,
        0,
        starting_equity=replay.curve[0],
        share_actions=context.filtered_mapping(context.actions, day_set),
        gap_marks=gap_marks,
        position_transfers=transfers,
        verified_close_marks=verified,
    )
    if any(
        abs(row["nav"] - value) > 0.02
        for row, value in zip(rows, replay.curve[1:], strict=True)
    ):
        raise ValueError("daily reconstruction differs from replay curve")
    return rows


def final_marks(context: RotationContext, replay: ReplayResult) -> dict[str, float]:
    last = replay.days[-1]
    data = context.panel[0]
    marks = {
        symbol: float(series.bars[series.date_to_idx[last]].close)
        for symbol, series in data.items()
        if last in series.date_to_idx
    }
    if context.panel_kind == "corrected":
        guard = replay.guard or corrected.capacity.VerifiedMarks(
            context.marks or {}, context.verified or {}
        )
        marks.update({k: float(v) for k, v in guard.get(last, {}).items() if v > 0})
    return marks


def closed_trips(
    context: RotationContext, replay: ReplayResult
) -> list[dict[str, Any]]:
    day_set = set(replay.days)
    transfers = (
        context.filtered_mapping(context.transfers, day_set)
        if context.panel_kind == "corrected"
        else None
    )
    actions = context.filtered_mapping(context.actions, day_set)
    # terminal_unit_fills expects full actions; convert relative to day set
    fills = research.terminal_unit_fills(replay.fills, actions, transfers)
    book = round_trips.aggregate(
        fills,
        final_marks(context, replay),
        0.0,
        starting_equity=replay.curve[0],
    )
    if abs(book["nav"] - replay.curve[-1]) > 0.02:
        raise ValueError("terminal ledger differs from replay NAV")
    return list(book["round_trips"])


def execution_cost_analysis(
    fills: list[tuple[Any, ...]],
    security_ids: Mapping[str, str],
    *,
    extra_bps: int,
    curve: list[float],
    days: list[date],
    gross: bool = False,
) -> dict[str, Any]:
    components: Counter[str] = Counter()
    buy_orders: set[tuple[Any, ...]] = set()
    sell_orders: set[tuple[Any, ...]] = set()
    fill_orders: set[tuple[Any, ...]] = set()
    debits: set[tuple[Any, str]] = set()
    buy_value = sell_value = 0.0
    buy_fees = sell_fees = 0.0
    buy_fills = sell_fills = 0
    total_fills = len(fills)
    total_fee = 0.0
    for day, phase, symbol, side, qty, price, fee, sleeve in fills:
        qty_i = int(qty)
        if side not in ("BUY", "SELL") or phase != "OPEN" or qty_i <= 0:
            raise ValueError("unsupported fill in cost analysis")
        order_key = (day, strategy_phase_key(sleeve), symbol, side)
        fill_orders.add(order_key)
        if side == "BUY":
            buy_orders.add(order_key)
            buy_fills += 1
            buy_value += qty_i * float(price)
            buy_fees += float(fee)
        else:
            sell_orders.add(order_key)
            sell_fills += 1
            sell_value += qty_i * float(price)
            sell_fees += float(fee)
        if gross:
            if float(fee) != 0.0:
                raise ValueError("gross execution has a nonzero modeled fee")
        else:
            value = D(str(price)) * qty_i
            key = (day, str(security_ids.get(symbol, symbol)))
            debit = side == "SELL" and key not in debits
            if debit:
                debits.add(key)
            charges = delivery_costs.delivery_charges(
                value, side, debit=debit, quantity=qty_i
            )
            stress = value * D(int(extra_bps)) / D(20000)
            charges["stress"] = stress
            components.update({name: float(amount) for name, amount in charges.items()})
            calculated = float(sum(charges.values()))
            if abs(calculated - float(fee)) > 0.05:
                raise ValueError(
                    f"fill fee differs from tariff breakdown: {symbol} {day} {calculated} != {fee}"
                )
        total_fee += float(fee)
    average_nav = statistics.mean(curve[1:]) if len(curve) > 1 else curve[0]
    years = max(_span_days(days) / 365.25, 1.0 / 365.25)
    gross_turnover = buy_value + sell_value
    total_orders = len(fill_orders)
    base_cost = total_fee - components["stress"]
    return {
        "executed_purchase_orders": len(buy_orders),
        "executed_sale_orders": len(sell_orders),
        "executed_orders": total_orders,
        "fills": total_fills,
        "buy_fills": buy_fills,
        "sell_fills": sell_fills,
        "total_purchase_value_inr": buy_value,
        "total_sale_value_inr": sell_value,
        "gross_turnover_inr": gross_turnover,
        "annualized_turnover_x_average_portfolio": (
            gross_turnover / average_nav / years if average_nav else None
        ),
        "turnover_x_average_portfolio": gross_turnover / average_nav
        if average_nav
        else None,
        "components_inr": {
            "brokerage": components["brokerage"],
            "stt": components["stt"],
            "gst": components["gst"],
            "exchange": components["exchange"],
            "ipft": components["ipft"],
            "sebi": components["sebi"],
            "stamp_duty": components["stamp"],
            "dp_charges": components["demat"],
            "additional_execution_stress": components["stress"],
        },
        "base_delivery_costs_inr": base_cost,
        "additional_costs_inr": components["stress"],
        "total_transaction_costs_inr": total_fee,
        "buy_fees_inr": buy_fees,
        "sell_fees_inr": sell_fees,
        "average_cost_per_executed_order_inr": total_fee / total_orders
        if total_orders
        else 0.0,
        "transaction_costs_pct_average_equity": (
            100.0 * total_fee / average_nav if average_nav else None
        ),
        "annualized_costs_pct_average_equity": (
            100.0 * total_fee / average_nav / years if average_nav else None
        ),
        "average_portfolio_value_inr": average_nav,
        "years": years,
    }


def strategy_phase_key(phase: Any) -> str:
    return str(phase)


def activity_analysis(  # noqa: C901 - explicit position/cost/activity audit
    context: RotationContext,
    replay: ReplayResult,
    daily: list[dict[str, Any]],
    trips: list[dict[str, Any]],
) -> dict[str, Any]:
    days = replay.days
    actions = context.filtered_mapping(context.actions, set(days))
    transfers = (
        context.filtered_mapping(context.transfers, set(days))
        if context.panel_kind == "corrected"
        else {}
    )
    data = context.panel[0]
    guard = replay.guard if context.panel_kind == "corrected" else None
    positions: dict[tuple[str, str], float] = defaultdict(float)
    basis: dict[tuple[str, str], float] = defaultdict(float)
    categories: Counter[str] = Counter()
    category_notional: dict[str, float] = defaultdict(float)
    fills_by_day: dict[date, list[tuple[Any, ...]]] = defaultdict(list)
    for fill in replay.fills:
        fills_by_day[fill[0]].append(fill)

    daily_stats: list[dict[str, Any]] = []
    for i, day in enumerate(days):
        for symbol, multiplier in (actions or {}).get(day, {}).items():
            for key in list(positions):
                if key[1] == symbol:
                    positions[key] *= float(multiplier)
                    # basis stays unchanged; per-share average cost adjusts
        day_fills = fills_by_day.get(day, [])
        day_sides_by_sleeve: dict[str, set[str]] = defaultdict(set)
        day_symbols_by_sleeve: dict[tuple[str, str], set[str]] = defaultdict(set)
        for fill in day_fills:
            _d, _phase, symbol, side, qty, price, fee, sleeve = fill
            sleeve_s = str(sleeve)
            key = (sleeve_s, symbol)
            qty_f = float(qty)
            price_f = float(price)
            fee_f = float(fee)
            day_sides_by_sleeve[sleeve_s].add(side)
            day_symbols_by_sleeve[sleeve_s, side].add(symbol)
            company_qty = sum(
                v
                for (s, sym), v in positions.items()
                if sym == symbol and s != sleeve_s
            )
            held_sleeve = positions[key]
            if side == "BUY":
                if held_sleeve <= 1e-9:
                    category = (
                        "new_company_purchase"
                        if company_qty <= 1e-9
                        else "repeat_purchase_existing_company"
                    )
                else:
                    avg_cost = basis[key] / held_sleeve if held_sleeve else price_f
                    if price_f > avg_cost * (1 + 1e-12):
                        category = "addition_averaging_up"
                    elif price_f < avg_cost * (1 - 1e-12):
                        category = "addition_averaging_down"
                    else:
                        category = "addition_at_average"
                    categories["addition_within_allocation"] += 1
                    if company_qty > 1e-9:
                        categories["cross_allocation_existing_company_additions"] += 1
                positions[key] = held_sleeve + qty_f
                basis[key] += qty_f * price_f + fee_f
                categories[category] += 1
                category_notional[category] += qty_f * price_f
            elif side == "SELL":
                before = held_sleeve
                if qty_f > before + 1e-7:
                    raise ValueError(
                        "sale exceeds sleeve position in activity analysis"
                    )
                removed_basis = (
                    basis[key] * min(1.0, qty_f / before) if before > 0 else 0.0
                )
                positions[key] = max(0.0, before - qty_f)
                basis[key] = max(0.0, basis[key] - removed_basis)
                category = (
                    "complete_exits" if qty_f >= before - 1e-9 else "partial_reductions"
                )
                categories[category] += 1
                remaining_company = sum(
                    v for (s, sym), v in positions.items() if sym == symbol
                )
                if remaining_company <= 1e-9:
                    categories["complete_company_exits"] += 1
                category_notional[category] += qty_f * price_f
                if positions[key] <= 1e-9:
                    positions.pop(key, None)
                    basis.pop(key, None)
            else:
                raise ValueError("unsupported side in activity analysis")
        for old, new in (transfers or {}).get(day, {}).items():
            for sleeve in {s for s, _ in list(positions)}:
                src = (sleeve, old)
                if src in positions:
                    dst = (sleeve, new)
                    positions[dst] += positions.pop(src)
                    basis[dst] += basis.pop(src, 0.0)
        # Replacement/rebalancing activity by sleeve/day.
        for sleeve_s in day_sides_by_sleeve:
            sells = day_symbols_by_sleeve.get((sleeve_s, "SELL"), set())
            buys = day_symbols_by_sleeve.get((sleeve_s, "BUY"), set())
            if sells and buys and sells != buys:
                categories["replacement_trade_events"] += 1
            if buys:
                categories["rebalancing_buy_events"] += 1
            if sells:
                categories["rebalancing_sell_events"] += 1
        # End-of-day mark-to-market concentration and counts.
        nav = replay.curve[i + 1]
        symbol_values: dict[str, float] = defaultdict(float)
        sleeve_positions = 0
        active_sleeves: set[str] = set()
        symbols_by_sleeve: dict[str, set[str]] = defaultdict(set)
        mark_complete = True
        for (sleeve_s, symbol), qty in positions.items():
            if qty <= 1e-9:
                continue
            sleeve_positions += 1
            active_sleeves.add(sleeve_s)
            symbols_by_sleeve[sleeve_s].add(symbol)
            series = data.get(symbol)
            idx = series.date_to_idx.get(day) if series is not None else None
            if idx is not None:
                mark = float(series.bars[idx].close)
            elif guard is not None:
                try:
                    mark = float(guard[day][symbol])
                except Exception:
                    mark_complete = False
                    continue
            else:
                mark_complete = False
                continue
            symbol_values[symbol] += qty * mark
        total_marked = sum(symbol_values.values())
        max_company = max(
            (100.0 * value / nav for value in symbol_values.values()), default=0.0
        )
        sector_values: dict[str, float] = defaultdict(float)
        for symbol, value in symbol_values.items():
            sector = context.sectors.get(symbol, "Unknown")
            sector_values[sector] += value
        max_sector = max(
            (100.0 * value / nav for value in sector_values.values()), default=0.0
        )
        multi_alloc = sum(
            sum(symbol in names for names in symbols_by_sleeve.values()) > 1
            for symbol in symbol_values
        )
        daily_stats.append(
            {
                "day": day,
                "unique_companies": len(symbol_values),
                "allocation_positions": sleeve_positions,
                "active_allocations": len(active_sleeves),
                "companies_in_multiple_allocations": multi_alloc,
                "max_company_concentration_pct": max_company,
                "max_sector_and_industry_proxy_concentration_pct": max_sector,
                "marked_exposure_pct": 100.0 * total_marked / nav if nav else 0.0,
                "mark_complete": mark_complete,
            }
        )
    # Holding durations from closed instrument episodes.
    session_index = {str(day): i for i, day in enumerate(days)}
    durations_sessions = []
    durations_days = []
    for trip in trips:
        entry = trip.get("entry")
        exit_ = trip.get("exit")
        if entry in session_index and exit_ in session_index:
            durations_sessions.append(session_index[exit_] - session_index[entry] + 1)
            durations_days.append(
                (date.fromisoformat(exit_) - date.fromisoformat(entry)).days + 1
            )
    hold_mean = statistics.mean(durations_sessions) if durations_sessions else None
    hold_median = statistics.median(durations_sessions) if durations_sessions else None
    return {
        "daily_stats_available": len(daily_stats),
        "average_unique_companies_held": statistics.mean(
            x["unique_companies"] for x in daily_stats
        )
        if daily_stats
        else 0.0,
        "maximum_unique_companies_held": max(
            (x["unique_companies"] for x in daily_stats), default=0
        ),
        "average_allocation_positions_held": statistics.mean(
            x["allocation_positions"] for x in daily_stats
        )
        if daily_stats
        else 0.0,
        "maximum_allocation_positions_held": max(
            (x["allocation_positions"] for x in daily_stats), default=0
        ),
        "average_active_allocations": statistics.mean(
            x["active_allocations"] for x in daily_stats
        )
        if daily_stats
        else 0.0,
        "maximum_companies_in_multiple_allocations": max(
            (x["companies_in_multiple_allocations"] for x in daily_stats), default=0
        ),
        "average_companies_in_multiple_allocations": statistics.mean(
            x["companies_in_multiple_allocations"] for x in daily_stats
        )
        if daily_stats
        else 0.0,
        "maximum_company_concentration_pct": max(
            (x["max_company_concentration_pct"] for x in daily_stats), default=0.0
        ),
        "maximum_sector_and_industry_proxy_concentration_pct": max(
            (x["max_sector_and_industry_proxy_concentration_pct"] for x in daily_stats),
            default=0.0,
        ),
        "average_holding_sessions_closed_trips": hold_mean,
        "median_holding_sessions_closed_trips": hold_median,
        "average_holding_calendar_days_closed_trips": statistics.mean(durations_days)
        if durations_days
        else None,
        "median_holding_calendar_days_closed_trips": statistics.median(durations_days)
        if durations_days
        else None,
        "closed_trip_duration_samples": len(durations_sessions),
        "activity_categories": dict(categories),
        "activity_category_notional_inr": dict(category_notional),
        "daily_stats": daily_stats,
    }


def utilization_analysis(  # noqa: C901 - explicit utilization attribution audit
    context: RotationContext,
    replay: ReplayResult,
    daily: list[dict[str, Any]],
    costs: Mapping[str, Any],
) -> dict[str, Any]:
    exposures = [float(row["exposure_pct"]) for row in daily]
    sessions = len(exposures)
    if not exposures:
        raise ValueError("no daily rows for utilization analysis")
    first_buy_index = next(
        (
            i
            for i, day in enumerate(replay.days)
            if any(fill[0] == day and fill[3] == "BUY" for fill in replay.fills)
        ),
        None,
    )

    def share(lo: float, hi: float, *, inclusive_hi: bool = False) -> float:
        return (
            100.0
            * sum(
                (x >= lo - 1e-9 and (x <= hi + 1e-9 if inclusive_hi else x < hi))
                for x in exposures
            )
            / sessions
        )

    first_95 = next(
        (i for i, value in enumerate(exposures) if value >= 95.0 - 1e-9), None
    )
    below_runs = []
    start = None
    for i, value in enumerate(exposures):
        if value < 95.0 - 1e-9 and start is None:
            start = i
        elif value >= 95.0 - 1e-9 and start is not None:
            below_runs.append((start, i - 1))
            start = None
    if start is not None:
        below_runs.append((start, sessions - 1))
    longest = max(below_runs, key=lambda ab: ab[1] - ab[0], default=None)
    # Sleeve cash and rotation-unavailable capital by session.
    allocations = replay.allocations
    starting_sleeve_cash = replay.curve[0] / allocations
    sleeve_cash = {str(phase): starting_sleeve_cash for phase in replay.phases}
    rotation_unavailable = []
    settlement_locked = []
    schedule = dict(zip(replay.days, cycle(replay.phases)))
    fills_by_day: dict[date, list[tuple[Any, ...]]] = defaultdict(list)
    for fill in replay.fills:
        fills_by_day[fill[0]].append(fill)
    for i, day in enumerate(replay.days):
        day_sales = 0.0
        day_buys = 0.0
        for fill in fills_by_day.get(day, []):
            _d, _p, _sym, side, qty, price, fee, sleeve = fill
            sleeve_s = str(sleeve)
            if side == "BUY":
                amount = float(qty) * float(price) + float(fee)
                sleeve_cash[sleeve_s] -= amount
                day_buys += amount
            else:
                amount = float(qty) * float(price) - float(fee)
                sleeve_cash[sleeve_s] += amount
                day_sales += amount
        nav = replay.curve[i + 1]
        unscheduled_cash = sum(
            value
            for sleeve_phase, value in sleeve_cash.items()
            if sleeve_phase != str(schedule[day])
        )
        rotation_unavailable.append(100.0 * unscheduled_cash / nav if nav else 0.0)
        # Same-day sale proceeds are not spendable for buys at that same open;
        # report proceeds that settled after the open as a settlement proxy.
        settlement_locked.append(100.0 * max(0.0, day_sales) / nav if nav else 0.0)
    review_logs = replay.review_targets
    insufficient_names_sessions = sum(
        len(row["target_weights"]) < 10 for row in review_logs
    )
    risk_reduction_sessions = sum(
        row["target_exposure"] < 0.95 - 1e-9 for row in review_logs
    )
    target_exposures = [row["target_exposure"] for row in review_logs]
    # Planned buy reservations vs actual next-open fills.
    day_index = {d: i for i, d in enumerate(replay.days)}
    fills_by_open: dict[tuple[date, str, str], int] = defaultdict(int)
    for day, _phase, symbol, side, qty, _price, _fee, sleeve in replay.fills:
        if side == "BUY":
            fills_by_open[(day, str(sleeve), symbol)] += int(qty)
    requested_total = reserved_total = filled_total = 0
    unfilled_purchase_orders = partial_purchase_orders = 0
    cancelled_order_notional = 0.0
    # Each selection event corresponds to one scheduled review; attach next day.
    for event in replay.selection_events:
        review_day = event.get("review")
        if not isinstance(day_index.get(review_day), int):
            continue
        idx = day_index[review_day]
        next_day = replay.days[idx + 1] if idx + 1 < len(replay.days) else None
        sleeve = str(event["sleeve"])
        for symbol, requested in event.get("requested", {}).items():
            requested_total += int(requested)
            reserved = int(event.get("reserved", {}).get(symbol, 0))
            reserved_total += reserved
            actual = fills_by_open.get((next_day, sleeve, symbol), 0) if next_day else 0
            filled_total += actual
            if reserved > 0 and actual <= 0:
                unfilled_purchase_orders += 1
                cancelled_order_notional += 0.0
            elif 0 < actual < reserved:
                partial_purchase_orders += 1
    stats = replay.budget.stats if hasattr(replay.budget, "stats") else {}
    return {
        "first_purchase_session": (
            str(replay.days[first_buy_index]) if first_buy_index is not None else None
        ),
        "first_purchase_close_utilization_pct": (
            exposures[first_buy_index] if first_buy_index is not None else None
        ),
        "first_10_sessions_utilization_pct": exposures[:10],
        "mean_invested_pct": statistics.mean(exposures),
        "median_invested_pct": statistics.median(exposures),
        "minimum_invested_pct": min(exposures),
        "maximum_invested_pct": max(exposures),
        "average_idle_cash_pct": statistics.mean(float(r["cash_pct"]) for r in daily),
        "sessions_75_90_pct": share(75.0, 90.0),
        "sessions_90_95_pct": share(90.0, 95.0),
        "sessions_95_100_pct": share(95.0, 100.0, inclusive_hi=True),
        "sessions_below_75_pct": 100.0
        * sum(x < 75.0 - 1e-9 for x in exposures)
        / sessions,
        "time_to_first_95_sessions": first_95 + 1 if first_95 is not None else None,
        "longest_below_95_sessions": longest[1] - longest[0] + 1 if longest else 0,
        "longest_below_95_start": str(replay.days[longest[0]]) if longest else None,
        "longest_below_95_end": str(replay.days[longest[1]]) if longest else None,
        "mean_cash_unavailable_to_rotation_pct": statistics.mean(rotation_unavailable),
        "mean_same_open_sale_proceeds_settlement_proxy_pct": statistics.mean(
            settlement_locked
        ),
        "review_sessions": len(review_logs),
        "insufficient_eligible_names_sessions": insufficient_names_sessions,
        "market_risk_reduction_target_sessions": risk_reduction_sessions,
        "mean_planned_target_exposure_pct": 100.0 * statistics.mean(target_exposures)
        if target_exposures
        else None,
        "requested_buy_shares": requested_total,
        "reserved_buy_shares": reserved_total,
        "next_open_filled_buy_shares": filled_total,
        "reservation_clipped_shares": max(0, requested_total - reserved_total),
        "unfilled_or_unexecuted_reserved_shares": max(0, reserved_total - filled_total),
        "unfilled_purchase_orders": unfilled_purchase_orders,
        "partial_purchase_orders": partial_purchase_orders,
        "budget_liquidity_stats": dict(stats),
        "definitions": {
            "invested_pct": "marked invested value / total marked portfolio equity; reserved/unfilled shares excluded",
            "rotation_unavailable": "cash held in allocations not scheduled for review that session divided by marked portfolio NAV",
            "settlement_locked": "same-session sale value divided by marked NAV; same-open reuse is prohibited",
            "target_exposure": "sum of reviewed target weights returned by the unchanged Selective Sizing review",
        },
    }


def daily_returns(curve: list[float]) -> list[float]:
    return [curve[i + 1] / curve[i] - 1.0 for i in range(len(curve) - 1)]


def rolling_summary(days: list[date], curve: list[float]) -> dict[str, Any]:
    output: dict[str, Any] = {}
    for months, label in ((12, "1y"), (36, "3y"), (60, "5y")):
        windows = rotation.rolling(days, curve, months)
        if not windows:
            output[label] = {
                "samples": 0,
                "min_cagr_pct": None,
                "median_cagr_pct": None,
                "max_cagr_pct": None,
                "negative_return_windows": 0,
            }
            continue
        values = [float(row["cagr"]) for row in windows]
        output[label] = {
            "samples": len(values),
            "min_cagr_pct": min(values),
            "median_cagr_pct": statistics.median(values),
            "max_cagr_pct": max(values),
            "negative_return_windows": sum(v < 0 for v in values),
            "method": f"annualized return over overlapping calendar-month windows of {months} months",
        }
    return output


def max_losing_streak(values: list[float]) -> int:
    best = current = 0
    for value in values:
        if value < 0:
            current += 1
            best = max(best, current)
        else:
            current = 0
    return best


def annual_rows_for(
    days: list[date], daily: list[dict[str, Any]], starting_cash: float
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    return comparison._monthly_year_rows(days, daily, starting_cash)


def _period_return_excluding_year(
    days: list[date], curve: list[float], excluded_year: int
) -> float | None:
    rs = [
        curve[i + 1] / curve[i] - 1.0
        for i, day in enumerate(days)
        if day.year != excluded_year
    ]
    if not rs:
        return None
    total = 1.0
    for r in rs:
        total *= 1.0 + r
    years = len(rs) / 252.0
    if years <= 0 or total <= 0:
        return None
    return 100.0 * (total ** (1.0 / years) - 1.0)


def performance_analysis(
    curve: list[float],
    days: list[date],
    daily: list[dict[str, Any]],
    monthly: list[dict[str, Any]],
    annual: list[dict[str, Any]],
    trips: list[dict[str, Any]],
) -> dict[str, Any]:
    returns = daily_returns(curve)
    mean_r = statistics.mean(returns) if returns else 0.0
    std_r = statistics.stdev(returns) if len(returns) > 1 else 0.0
    downside = (
        math.sqrt(statistics.mean(min(0.0, r) ** 2 for r in returns))
        if returns
        else 0.0
    )
    net_cagr = cagr_pct(curve, days)
    dd = max_drawdown_pct(curve)
    recovery = recovery_details(curve, days)
    trips_sorted = sorted(trips, key=lambda t: (t.get("exit", ""), t.get("symbol", "")))
    pnls = [float(t["net_pnl"]) for t in trips_sorted]
    positives = [v for v in pnls if v > 0]
    negatives = [v for v in pnls if v < 0]
    avg_win = statistics.mean(positives) if positives else None
    avg_loss = statistics.mean(negatives) if negatives else None
    annual_returns = [float(row["net_return_pct"]) for row in annual]
    complete_annual = [
        float(row["net_return_pct"]) for row in annual if not row.get("partial")
    ]
    annual_values_for_stats = complete_annual if complete_annual else annual_returns
    monthly_returns = [float(row["net_return_pct"]) for row in monthly]
    fd_ratio = 1.075 ** (_span_days(days) / 365.25)
    fd_final = curve[0] * fd_ratio
    return {
        "starting_capital_inr": curve[0],
        "ending_capital_inr": curve[-1],
        "total_net_profit_inr": curve[-1] - curve[0],
        "cumulative_return_pct": 100.0 * (curve[-1] / curve[0] - 1.0),
        "net_cagr_pct": net_cagr,
        "win_rate_pct": 100.0 * len(positives) / len(pnls) if pnls else None,
        "closed_round_trips": len(pnls),
        "closed_wins": len(positives),
        "closed_losses": len(negatives),
        "average_winning_trade_inr": avg_win,
        "average_losing_trade_inr": avg_loss,
        "reward_to_risk_ratio": (
            avg_win / abs(avg_loss)
            if avg_win is not None and avg_loss not in (None, 0)
            else None
        ),
        "profit_factor": (sum(positives) / abs(sum(negatives)) if negatives else None),
        "expectancy_per_trade_inr": statistics.mean(pnls) if pnls else None,
        "daily_return_mean_pct": 100.0 * mean_r,
        "daily_return_stdev_pct": 100.0 * std_r,
        "annualized_volatility_pct": 100.0 * std_r * math.sqrt(252) if std_r else 0.0,
        "sharpe_ratio_rf0": math.sqrt(252) * mean_r / std_r if std_r else None,
        "sortino_ratio_rf0": math.sqrt(252) * mean_r / downside if downside else None,
        "calmar_ratio": net_cagr / dd if dd else None,
        "max_drawdown_pct": dd,
        "drawdown_peak": recovery["peak"],
        "drawdown_trough": recovery["trough"],
        "drawdown_recovery": recovery["recovery"],
        "drawdown_peak_to_trough_sessions": recovery["peak_to_trough_sessions"],
        "drawdown_peak_to_recovery_sessions": recovery["peak_to_recovery_sessions"],
        "drawdown_trough_to_recovery_sessions": recovery["trough_to_recovery_sessions"],
        "top_drawdown_episodes": drawdown_episodes(curve, days),
        "maximum_consecutive_losing_trades": max_losing_streak(pnls),
        "maximum_consecutive_losing_days": max_losing_streak(returns),
        "maximum_consecutive_losing_months": max_losing_streak(monthly_returns),
        "positive_years": sum(v > 0 for v in annual_values_for_stats),
        "negative_years": sum(v < 0 for v in annual_values_for_stats),
        "years_above_1pct": sum(v > 1 for v in annual_values_for_stats),
        "years_above_2pct": sum(v > 2 for v in annual_values_for_stats),
        "years_above_5pct": sum(v > 5 for v in annual_values_for_stats),
        "worst_annual_return_pct": min(annual_values_for_stats)
        if annual_values_for_stats
        else None,
        "best_annual_return_pct": max(annual_values_for_stats)
        if annual_values_for_stats
        else None,
        "median_annual_return_pct": statistics.median(annual_values_for_stats)
        if annual_values_for_stats
        else None,
        "annual_statistics_exclude_partial_year": len(complete_annual) < len(annual),
        "rolling_returns": rolling_summary(days, curve),
        "performance_excluding_2021": {
            "annualized_cagr_pct": _period_return_excluding_year(days, curve, 2021),
            "method": "compound daily returns of all non-2021 sessions, annualized by 252 remaining sessions/year",
        },
        "fd_7_5pct_comparison": {
            "assumption": "7.5% annual compounding before personal tax; no FD fees",
            "matching_days": _span_days(days),
            "fd_final_value_inr": fd_final,
            "strategy_minus_fd_final_inr": curve[-1] - fd_final,
            "strategy_cagr_minus_fd_pp": net_cagr - 7.5,
        },
        "annual_return_pct": {
            str(row["year"]): float(row["net_return_pct"]) for row in annual
        },
        "monthly_returns": monthly,
        "annual_returns": annual,
        "definition_notes": {
            "cagr": "(ending/starting)^(365.25/inclusive calendar days) - 1; continuous compounding",
            "sharpe": "sqrt(252)*mean(daily return)/sample stdev(daily return), risk-free rate 0",
            "sortino": "sqrt(252)*mean(daily return)/sqrt(mean(min(0,daily return)^2)), risk-free rate 0",
            "calmar": "net CAGR / maximum closing drawdown magnitude",
            "win_rate": "instrument-wide flat-to-flat closed episodes from round_trips.aggregate, fee-inclusive net P&L",
            "rolling": "overlapping calendar-month windows; annualized CAGR using each window length",
        },
    }


def _rotation_performance_contract(
    context: RotationContext,
    replay: ReplayResult,
    daily: Sequence[Mapping[str, Any]],
    trips: Sequence[Mapping[str, Any]],
    costs: Mapping[str, Any],
    open_instruments: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    gross = bool(replay.gross)
    if gross:
        cost_arm = "GROSS_BEFORE_MODELED_COSTS"
        returns_basis = "gross_before_modeled_costs"
    else:
        extra = replay.extra_round_trip_bps or 0
        cost_arm = (
            "STANDARD_MODELED_ANGEL_ONE_DELIVERY_TARIFF"
            if extra == 0
            else f"MODELED_DELIVERY_TARIFF_PLUS_{extra}_BPS_ROUND_TRIP_STRESS"
        )
        returns_basis = "net_after_modeled_delivery_costs_and_stress"
    provenance: dict[str, Any] = {
        "engine": "rotation_challenger",
        "engine_profile": f"rotation_{replay.allocations}",
        "profile": replay.variant,
        "configuration": {
            "variant": replay.variant,
            "allocations": replay.allocations,
            "phases": list(replay.phases),
            "panel_kind": context.panel_kind,
            "universe": context.universe,
            "cost_bps": replay.cost_bps,
            "extra_round_trip_bps": replay.extra_round_trip_bps,
            "gross": replay.gross,
            "year": replay.year,
        },
        "cost_arm": cost_arm,
        "returns_basis": returns_basis,
        "returns_after_cost_arm": not gross,
        "requested_window": [
            replay.days[0].isoformat(),
            replay.days[-1].isoformat(),
        ],
        "data_fingerprint": {
            "context_sha256": context.context_sha256,
            "data_content_sha256": context.data_sha256,
        },
        "research_only": True,
    }
    return perf_contract.account_performance_contract(
        universe=context.universe,
        days=replay.days,
        starting_capital_inr=float(replay.curve[0]),
        daily=daily,
        trips=trips,
        open_positions=len(open_instruments),
        fills=len(replay.fills),
        fees_inr=float(costs["total_transaction_costs_inr"]),
        turnover_inr=float(costs["gross_turnover_inr"]),
        provenance=provenance,
    )


def compact_account_metrics(
    context: RotationContext,
    replay: ReplayResult,
    *,
    cost_bps: int | None,
) -> dict[str, Any]:
    """Compute complete portfolio metrics for an arbitrary period/account."""
    daily = reconstruct_daily(context, replay)
    trips = closed_trips(context, replay)
    monthly, annual = annual_rows_for(replay.days, daily, replay.curve[0])
    performance = performance_analysis(
        replay.curve, replay.days, daily, monthly, annual, trips
    )
    extra = 0 if replay.gross else EXTRA_BY_COST[int(cost_bps)]
    costs = execution_cost_analysis(
        replay.fills,
        context.security_ids,
        extra_bps=extra,
        curve=replay.curve,
        days=replay.days,
        gross=replay.gross,
    )
    utilization_info = utilization_analysis(context, replay, daily, costs)
    holdings = activity_analysis(context, replay, daily, trips)
    recovery = recovery_details(replay.curve, replay.days)
    open_instruments = round_trips.aggregate(
        research.terminal_unit_fills(
            replay.fills,
            context.filtered_mapping(context.actions, set(replay.days)),
            context.filtered_mapping(context.transfers, set(replay.days))
            if context.panel_kind == "corrected"
            else None,
        ),
        final_marks(context, replay),
        0.0,
        starting_equity=replay.curve[0],
    )["open_positions"]
    performance_contract = _rotation_performance_contract(
        context, replay, daily, trips, costs, open_instruments
    )
    return {
        "panel_kind": context.panel_kind,
        "universe": context.universe,
        "variant": replay.variant,
        "allocations": replay.allocations,
        "gross": replay.gross,
        "cost_bps": cost_bps,
        "extra_round_trip_bps": replay.extra_round_trip_bps,
        "start": str(replay.days[0]),
        "end": str(replay.days[-1]),
        "sessions": len(replay.days),
        "starting_equity_inr": replay.curve[0],
        "ending_equity_inr": replay.curve[-1],
        "net_cagr_pct": performance["net_cagr_pct"],
        "win_rate_pct": performance["win_rate_pct"],
        "max_drawdown_pct": performance["max_drawdown_pct"],
        "mean_exposure_pct": utilization_info["mean_invested_pct"],
        "median_exposure_pct": utilization_info["median_invested_pct"],
        "fees_inr": costs["total_transaction_costs_inr"],
        "turnover_inr": costs["gross_turnover_inr"],
        "fill_count": len(replay.fills),
        "closed_round_trips": performance["closed_round_trips"],
        "open_instruments": open_instruments,
        "nav_sha256": research.paper_digest(replay.curve),
        "fills_sha256": research.paper_digest(
            [[str(day), *row] for day, *row in replay.fills]
        ),
        "recovery": recovery,
        "reconciliation": {
            "monthly_matches_ending_equity": abs(
                (
                    replay.curve[0]
                    * math.prod(1 + r["net_return_pct"] / 100 for r in monthly)
                )
                - replay.curve[-1]
            )
            <= 0.02,
            "annual_matches_ending_equity": abs(
                (
                    replay.curve[0]
                    * math.prod(1 + r["net_return_pct"] / 100 for r in annual)
                )
                - replay.curve[-1]
            )
            <= 0.02,
        },
        "performance": performance,
        "costs": costs,
        "utilization_extended": utilization_info,
        "holdings": holdings,
        "trigger_summary": {
            "reviews": replay.review_record.get("reviews"),
            "trigger_invoked": replay.review_record.get("trigger_invoked"),
            "eligible_days": list(replay.review_record.get("eligible_days", [])),
            "changed_days": list(replay.review_record.get("changed_days", [])),
            "eligible_days_sha256": _dict_sha256(
                list(replay.review_record.get("eligible_days", []))
            ),
            "changed_days_sha256": _dict_sha256(
                list(replay.review_record.get("changed_days", []))
            ),
        },
        "daily_rows": daily,
        "performance_contract": performance_contract,
    }


def _adjusted_forward_return_pct(  # noqa: C901 - explicit action/transfer path
    context: RotationContext,
    symbol: str,
    *,
    entry_index: int,
    exit_index: int,
) -> float | None:
    """Next-open-to-close return with intervening share actions and transfers.

    Share multipliers apply on ex-dates strictly after the entry open (a
    purchase on the ex-date already trades at the adjusted price). Identity
    transfers apply at the close of their effective session, including the
    entry and exit sessions, matching the replay's custody book. Unsupported
    non-positive/non-finite multipliers and cyclic transfers fail closed.
    """
    days = context.days
    entry_day = days[entry_index]
    exit_day = days[exit_index]
    series = context.panel[0].get(symbol)
    if series is None:
        return None
    entry_idx = series.date_to_idx.get(entry_day)
    if entry_idx is None:
        return None
    entry_price = float(series.bars[entry_idx].open)
    if not math.isfinite(entry_price) or entry_price <= 0:
        return None
    current = symbol
    multiplier = 1.0
    for index in range(entry_index, exit_index + 1):
        day = days[index]
        if index != entry_index:
            change = ((context.actions or {}).get(day) or {}).get(current)
            if change is not None:
                value = float(change)
                if not math.isfinite(value) or value <= 0:
                    raise ValueError(
                        f"unsupported share action multiplier for {current} on {day}"
                    )
                multiplier *= value
        day_transfers = (context.transfers or {}).get(day) or {}
        seen = {current}
        while current in day_transfers:
            moved = day_transfers[current]
            if not isinstance(moved, str) or not moved or moved in seen:
                raise ValueError(
                    f"unsupported identity transfer for {current} on {day}"
                )
            seen.add(moved)
            current = moved
    exit_series = context.panel[0].get(current)
    if exit_series is None:
        return None
    exit_idx = exit_series.date_to_idx.get(exit_day)
    if exit_idx is None:
        return None
    exit_price = float(exit_series.bars[exit_idx].close)
    if not math.isfinite(exit_price) or exit_price <= 0:
        return None
    return 100.0 * (multiplier * exit_price / entry_price - 1.0)


def qualification_streak_analysis(  # noqa: C901 - explicit streak/outcome buckets
    context: RotationContext,
    *,
    horizons: tuple[int, ...] = (5, 10, 20),
) -> dict[str, Any]:
    """Backward-looking qualification streak vs subsequent next-open returns.

    Qualification on session T is membership in the unchanged decision-close
    breadth shortlist (``orders[T]['breadth']``). Streak length is computed
    strictly using sessions up to and including T; future returns are outcome
    diagnostics only and never feed selection.
    """
    days = context.days
    streak: Counter[str] = Counter()
    buckets = ("1", "2", "3", "4", "5", "6-10", ">10")
    records: list[dict[str, Any]] = []
    for i, day in enumerate(days):
        qualified = set(context.orders[i].get("breadth", {}))
        for symbol in list(streak):
            if symbol not in qualified:
                streak.pop(symbol, None)
        for symbol in qualified:
            streak[symbol] += 1
            length = streak[symbol]
            bucket = str(length) if length <= 5 else "6-10" if length <= 10 else ">10"
            records.append(
                {
                    "index": i,
                    "day": str(day),
                    "symbol": symbol,
                    "streak": length,
                    "bucket": bucket,
                    "regime": context.regimes[day][0],
                }
            )
    # Precompute forward returns from next executable open.
    result: dict[str, Any] = {}
    for bucket in buckets:
        bucket_obs = [r for r in records if r["bucket"] == bucket]
        horizon_out: dict[str, Any] = {}
        for horizon in horizons:
            values: list[float] = []
            by_symbol: dict[str, list[float]] = defaultdict(list)
            by_regime: dict[str, list[float]] = defaultdict(list)
            for obs in bucket_obs:
                i = obs["index"]
                ai = i + 1
                exit_i = i + horizon
                if ai >= len(days) or exit_i >= len(days):
                    continue
                ret = _adjusted_forward_return_pct(
                    context,
                    obs["symbol"],
                    entry_index=ai,
                    exit_index=exit_i,
                )
                if ret is None:
                    continue
                values.append(ret)
                by_symbol[obs["symbol"]].append(ret)
                by_regime[obs["regime"]].append(ret)
            if values:
                ordered = sorted(values)
                trim_n = max(1, int(len(ordered) * 0.01))
                trimmed = (
                    ordered[trim_n:-trim_n] if len(ordered) > 2 * trim_n else ordered
                )
                summary = {
                    "observations": len(values),
                    "distinct_symbols": len(by_symbol),
                    "mean_return_pct": statistics.mean(values),
                    "median_return_pct": statistics.median(values),
                    "win_rate_pct": 100.0 * sum(v > 0 for v in values) / len(values),
                    "trimmed_mean_pct_excluding_top_bottom_1pct": statistics.mean(
                        trimmed
                    ),
                    "symbol_equal_weight_mean_pct": statistics.mean(
                        statistics.mean(vs) for vs in by_symbol.values()
                    ),
                    "by_regime_mean_pct": {
                        regime: {
                            "observations": len(vals),
                            "mean_return_pct": statistics.mean(vals),
                        }
                        for regime, vals in sorted(by_regime.items())
                    },
                    "entry": "open of next trading session after decision close",
                    "exit": f"close of session T+{horizon}",
                    "intervening_share_actions_and_transfers_adjusted": True,
                    "gross_before_costs": True,
                }
            else:
                summary = {"observations": 0}
            horizon_out[f"{horizon}_sessions"] = summary
        result[bucket] = {
            "qualification_observations": len(bucket_obs),
            "distinct_symbols": len({r["symbol"] for r in bucket_obs}),
            "horizons": horizon_out,
        }
    return {
        "definition": "consecutive sessions in the unchanged decision-close breadth shortlist; streak known at T only",
        "buckets": result,
        "total_observations": len(records),
        "overlapping_windows_control": "trimmed mean excludes top/bottom 1%; symbol-equal-weight mean controls repeated symbols; by_regime splits market regime",
        "corporate_action_adjustment": "intervening share action multipliers and identity transfers applied to forward returns; unsupported multipliers/transfers fail closed",
        "separate_from_primary": True,
    }


# ---------------------------------------------------------------------------
# Baseline parity, robustness, orchestration and annual resets
# ---------------------------------------------------------------------------

BASELINE_FIELDS = (
    "nav_sha256",
    "fills_sha256",
    "ending_equity_inr",
    "net_cagr_pct",
    "win_rate_pct",
    "max_drawdown_pct",
    "mean_exposure_pct",
    "median_exposure_pct",
    "fill_count",
    "fees_inr",
    "turnover_inr",
    "closed_round_trips",
    "annual_returns",
    "monthly_returns",
    "trigger",
    "recovery",
    "utilization",
    "reconciliation",
)

CORRECTED_REFERENCE = {
    25: {
        "ending_equity_inr": 5223817.06,
        "net_cagr_pct": 14.8326,
        "win_rate_pct": 46.6914,
        "max_drawdown_pct": 26.1853,
        "mean_exposure_pct": 70.32,
    },
    50: {
        "ending_equity_inr": 4056376.85,
        "net_cagr_pct": 12.4283,
        "win_rate_pct": 44.7094,
        "max_drawdown_pct": 28.7967,
    },
}


def _flatten_diffs(  # noqa: C901 - recursive parity diff with bounded output
    left: Any,
    right: Any,
    path: str = "",
    *,
    float_tol: float = 1e-9,
    max_items: int = 20,
) -> list[str]:
    diffs: list[str] = []
    if len(diffs) >= max_items:
        return diffs
    if isinstance(left, dict) and isinstance(right, dict):
        for key in sorted(set(left) | set(right)):
            if key == "profile":
                continue
            if key not in left or key not in right:
                diffs.append(f"{path}/{key}: missing")
                continue
            diffs.extend(
                _flatten_diffs(
                    left[key], right[key], f"{path}/{key}", float_tol=float_tol
                )
            )
            if len(diffs) >= max_items:
                break
    elif isinstance(left, (list, tuple)) and isinstance(right, (list, tuple)):
        if len(left) != len(right):
            diffs.append(f"{path}: length {len(left)} != {len(right)}")
        else:
            for i, (a, b) in enumerate(zip(left, right, strict=True)):
                diffs.extend(_flatten_diffs(a, b, f"{path}[{i}]", float_tol=float_tol))
                if len(diffs) >= max_items:
                    break
    elif isinstance(left, (int, float)) and isinstance(right, (int, float)):
        if not math.isclose(
            float(left),
            float(right),
            rel_tol=float_tol,
            abs_tol=float_tol,
        ):
            diffs.append(f"{path}: {left!r} != {right!r}")
    elif left != right:
        diffs.append(f"{path}: {left!r} != {right!r}")
    return diffs


def _full_base_metrics(
    context: RotationContext,
    replay: ReplayResult,
    cost_bps: int,
    flags: Mapping[date, bool],
    diagnostics: Mapping[str, Any],
    *,
    profile: str | None = None,
) -> dict[str, Any]:
    extra = EXTRA_BY_COST[cost_bps]
    profile_name = profile or replay.variant
    if context.panel_kind == "corrected":
        return comparison._account_metrics(
            context.panel,
            {"actions": context.actions, "position_transfers": context.transfers},
            replay.curve,
            replay.fills,
            profile=profile_name,
            universe=context.universe,
            extra=extra,
            flags=flags,
            planner_logs=None,
            review=replay.review,
            trigger_diagnostics=dict(diagnostics),
            regimes=context.regimes,
            gap_marks=replay.guard,
            position_transfers=context.transfers,
            verified_close_marks=context.verified,
            report_cross=context.cross,
        )
    if context.symmetric_data is None:
        raise ValueError("symmetric context missing data")
    return comparison._account_metrics(
        context.panel,
        context.symmetric_data,
        replay.curve,
        replay.fills,
        profile=profile_name,
        universe=context.universe,
        extra=extra,
        flags=flags,
        planner_logs=None,
        review=replay.review,
        trigger_diagnostics=dict(diagnostics),
        regimes=context.regimes,
    )


def _saved_rotating_reference(
    context: RotationContext, cost_bps: int
) -> tuple[dict[str, Any] | None, str]:
    extra = EXTRA_BY_COST[cost_bps]
    filename = (
        "selective_sizing_corrected_comparison_v1.json"
        if context.panel_kind == "corrected"
        else "selective_sizing_pooled_comparison_v1.json"
    )
    path = study.HERE / filename
    if not path.is_file():
        return None, filename
    payload = json.loads(path.read_text())
    row = (
        payload.get("results", {})
        .get(context.universe, {})
        .get(f"selective-sizing-rotating@{extra}")
    )
    return row, filename


def baseline_parity_check(  # noqa: C901 - explicit baseline parity audit
    context: RotationContext,
    replay: ReplayResult,
    cost_bps: int,
    flags: Mapping[date, bool],
    diagnostics: Mapping[str, Any],
) -> dict[str, Any]:
    """Prove configurable Rotation-4 equals original frozen baseline replay."""
    if replay.allocations != 4 or replay.gross or replay.year is not None:
        raise ValueError("baseline parity applies only to full-period net Rotation-4")
    extra = EXTRA_BY_COST[cost_bps]
    checks: dict[str, Any] = {}
    if context.panel_kind == "corrected":
        if context.corrected_ctx is None:
            raise ValueError("corrected context missing captured inputs")
        orig_curve, orig_fills, orig_row, orig_review, _orig_budget, _orig_guard = (
            corrected._run_four_sleeve(context.corrected_ctx, extra, flags)
        )
        new_row = corrected._audit_row(
            context.corrected_ctx,
            replay.curve,
            replay.fills,
            replay.execution,
            replay.terminal,
            replay.budget,
            replay.guard,
        )
        checks["audit_row_diffs"] = _flatten_diffs(new_row, orig_row, float_tol=1e-9)
        checks["audit_row_hash"] = _dict_sha256(new_row)
        checks["original_row_hash"] = _dict_sha256(orig_row)
        checks["audit_verified"] = str(new_row.get("status")) == "VERIFIED"
        checks["allocation_terminal_keys"] = sorted(map(str, replay.terminal))
        checks["allocation_cash_inr"] = {
            str(k): float(v.get("cash_inr", 0.0)) for k, v in replay.terminal.items()
        }
        checks["allocation_ending_nav_inr"] = {
            str(k): float(v.get("close_nav_inr", 0.0))
            for k, v in replay.terminal.items()
        }
    else:
        if context.symmetric_data is None:
            raise ValueError("symmetric context missing data")
        schedule4 = dict(zip(context.days, cycle(ORIGINAL_PHASES)))
        orig_curve, orig_fills, _exec, orig_review, _logs = (
            comparison._rotating_selective(
                context.symmetric_data,
                context.orders,
                flags,
                context.regimes,
                schedule4,
                context.rankings,
                context.indices,
                extra,
            )
        )
        new_row = None
    checks["curve_exact_equal"] = list(replay.curve) == list(orig_curve)
    checks["fills_exact_equal"] = [tuple(x) for x in replay.fills] == [
        tuple(x) for x in orig_fills
    ]
    checks["curve_sha256"] = research.paper_digest(replay.curve)
    checks["fills_sha256"] = research.paper_digest(
        [[str(day), *row] for day, *row in replay.fills]
    )
    checks["review_record_exact_match"] = replay.review_record == dict(
        getattr(orig_review, "record", {})
    )
    checks["review_counts_exact_match"] = replay.review_counts == dict(
        getattr(orig_review, "counts", {})
    )
    if new_row is not None:
        checks["curve_sha256"] = str(new_row["nav_sha256"])
        checks["fills_sha256"] = str(new_row["fills_sha256"])
    base = _full_base_metrics(
        context,
        replay,
        cost_bps,
        flags,
        diagnostics,
        profile="selective-sizing-rotating",
    )
    reference, filename = _saved_rotating_reference(context, cost_bps)
    checks["saved_reference_file"] = filename
    saved_diffs: list[str] = []
    if reference is not None:
        subset = {
            key: reference.get(key) for key in BASELINE_FIELDS if key in reference
        }
        new_subset = {key: base.get(key) for key in subset}
        saved_diffs = _flatten_diffs(new_subset, subset, float_tol=1e-9)
        checks["saved_reference_present"] = True
    else:
        checks["saved_reference_present"] = False
        saved_diffs = ["saved reference file missing"]
    checks["saved_reference_diffs"] = saved_diffs
    if context.panel_kind == "corrected":
        target = CORRECTED_REFERENCE[cost_bps]
        rounded_checks = {}
        for key, expected in target.items():
            if key == "ending_equity_inr":
                rounded_checks[key] = abs(float(base[key]) - expected) <= 0.01
            else:
                digits = 4 if key != "mean_exposure_pct" else 2
                rounded_checks[key] = round(float(base[key]), digits) == expected
        checks["retained_reference_rounded_match"] = rounded_checks
    checks["passed"] = bool(
        checks.get("curve_exact_equal")
        and checks.get("fills_exact_equal")
        and checks.get("review_record_exact_match")
        and checks.get("review_counts_exact_match")
        and not checks.get("audit_row_diffs")
        and not checks.get("saved_reference_diffs")
        and all(checks.get("retained_reference_rounded_match", {}).values())
    )
    if not checks["passed"]:
        raise ValueError(
            f"Rotation-4 baseline parity failed: {json.dumps(checks, default=str)[:4000]}"
        )
    return checks


def _period_summary(
    days: list[date],
    daily: list[dict[str, Any]],
    curve: list[float],
    trips: list[dict[str, Any]],
    costs: Mapping[str, Any],
    start: date | None,
    end: date | None,
) -> dict[str, Any] | None:
    indices = [
        i
        for i, day in enumerate(days)
        if (start is None or day >= start) and (end is None or day <= end)
    ]
    if not indices:
        return None
    s, e = indices[0], indices[-1]
    seg_curve = curve[s : e + 1 + 1]
    seg_days = days[s : e + 1]
    seg_daily = daily[s : e + 1]
    trip_values = [
        float(t["net_pnl"])
        for t in trips
        if t.get("exit") is not None
        and seg_days[0].isoformat() <= str(t["exit"]) <= seg_days[-1].isoformat()
    ]
    return {
        "start": str(seg_days[0]),
        "end": str(seg_days[-1]),
        "sessions": len(seg_days),
        "starting_equity_inr": seg_curve[0],
        "ending_equity_inr": seg_curve[-1],
        "net_profit_inr": seg_curve[-1] - seg_curve[0],
        "cumulative_return_pct": 100.0 * (seg_curve[-1] / seg_curve[0] - 1.0),
        "net_cagr_pct": cagr_pct(seg_curve, seg_days),
        "max_drawdown_pct": max_drawdown_pct(seg_curve),
        "mean_exposure_pct": statistics.mean(
            float(r["exposure_pct"]) for r in seg_daily
        ),
        "median_exposure_pct": statistics.median(
            float(r["exposure_pct"]) for r in seg_daily
        ),
        "fees_inr": sum(float(r["fees"]) for r in seg_daily),
        "turnover_inr": sum(float(r["turnover"]) for r in seg_daily),
        "closed_round_trips": len(trip_values),
        "win_rate_pct": (
            100.0 * sum(v > 0 for v in trip_values) / len(trip_values)
            if trip_values
            else None
        ),
    }


def robustness_analysis(
    context: RotationContext,
    replay: ReplayResult,
    daily: list[dict[str, Any]],
    trips: list[dict[str, Any]],
    performance: Mapping[str, Any],
    costs: Mapping[str, Any],
    cost_bps: int,
) -> dict[str, Any]:
    periods = {
        "2015_2020": _period_summary(
            replay.days,
            daily,
            replay.curve,
            trips,
            costs,
            date(2015, 1, 1),
            date(2020, 12, 31),
        ),
        "2021_2025": _period_summary(
            replay.days,
            daily,
            replay.curve,
            trips,
            costs,
            date(2021, 1, 1),
            date(2025, 12, 31),
        ),
        "2016_2020": _period_summary(
            replay.days,
            daily,
            replay.curve,
            trips,
            costs,
            date(2016, 1, 1),
            date(2020, 12, 31),
        ),
        "2022_2025": _period_summary(
            replay.days,
            daily,
            replay.curve,
            trips,
            costs,
            date(2022, 1, 1),
            date(2025, 12, 31),
        ),
        "full": _period_summary(
            replay.days, daily, replay.curve, trips, costs, None, None
        ),
        "excluding_2021": performance.get("performance_excluding_2021"),
    }
    regime_stats: dict[str, Any] = {}
    grouped: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for i, row in enumerate(daily):
        r = replay.curve[i + 1] / replay.curve[i] - 1.0
        grouped[str(row.get("regime", "unknown"))].append(
            (r, float(row["exposure_pct"]))
        )
    for label, values in sorted(grouped.items()):
        comp = math.prod(1.0 + r for r, _ in values) - 1.0
        regime_stats[label] = {
            "sessions": len(values),
            "compounded_conditional_return_pct": 100.0 * comp,
            "mean_same_day_exposure_pct": statistics.mean(e for _, e in values),
        }
    vol_stats: dict[str, Any] = {}
    ref_curve = context.daily_reference_curves.get(cost_bps)
    if ref_curve:
        states = pooled.reference_states(replay.days, ref_curve)["states"]
        grouped_vol: dict[str, list[tuple[float, float]]] = defaultdict(list)
        for i, day in enumerate(replay.days):
            r = replay.curve[i + 1] / replay.curve[i] - 1.0
            state = states.get(day)
            label = "warmup" if state is None else str(state)
            grouped_vol[label].append((r, float(daily[i]["exposure_pct"])))
        for label, values in sorted(grouped_vol.items()):
            vol_stats[label] = {
                "sessions": len(values),
                "compounded_conditional_return_pct": 100.0
                * (math.prod(1.0 + r for r, _ in values) - 1.0),
                "mean_same_day_exposure_pct": statistics.mean(e for _, e in values),
            }
    symbol_pnls: dict[str, float] = defaultdict(float)
    for trip in trips:
        symbol_pnls[str(trip.get("symbol"))] += float(trip.get("net_pnl", 0.0))
    positive_symbols = sorted((v for v in symbol_pnls.values() if v > 0), reverse=True)
    positive_total = sum(positive_symbols)
    returns = daily_returns(replay.curve)
    positive_returns = sorted((r for r in returns if r > 0), reverse=True)
    best_year_pnls: list[tuple[str, float]] = []
    for row in performance.get("annual_returns", []):
        start_nav = row.get("starting_nav_inr")
        end_nav = row.get("ending_nav_inr")
        if start_nav is not None and end_nav is not None:
            best_year_pnls.append((str(row["year"]), float(end_nav - start_nav)))
    positive_year_total = sum(max(0.0, p) for _, p in best_year_pnls)
    best_year = max(best_year_pnls, key=lambda x: x[1], default=("", 0.0))
    return {
        "periods": periods,
        "market_regimes": regime_stats,
        "volatility_states": vol_stats,
        "dependence_diagnostics": {
            "top_5_symbol_positive_pnl_share_pct": (
                100.0 * sum(positive_symbols[:5]) / positive_total
                if positive_total > 0
                else None
            ),
            "top_5_positive_day_return_share_pct": (
                100.0 * sum(positive_returns[:5]) / sum(positive_returns)
                if positive_returns and sum(positive_returns) > 0
                else None
            ),
            "best_year": best_year[0],
            "best_year_positive_pnl_share_pct": (
                100.0 * max(0.0, best_year[1]) / positive_year_total
                if positive_year_total > 0
                else None
            ),
            "top_10_symbols_net_pnl_inr": dict(
                sorted(symbol_pnls.items(), key=lambda kv: -kv[1])[:10]
            ),
        },
        "definitions": {
            "periods": "continuous account slices over stated dates; holdings and cash carry through; not fresh resets",
            "market_regimes": "conditional compounded daily returns grouped by prior-close breadth regime",
            "volatility_states": "conditional compounded daily returns grouped by matched Daily reference state; warmup separate",
        },
    }


def _strip_daily(account: dict[str, Any]) -> dict[str, Any]:
    account = dict(account)
    account.pop("daily_rows", None)
    if isinstance(account.get("holdings"), dict):
        holdings = dict(account["holdings"])
        holdings.pop("daily_stats", None)
        account["holdings"] = holdings
    return account


def _account_full_result(
    context: RotationContext,
    replay: ReplayResult,
    cost_bps: int,
    flags: Mapping[date, bool],
    diagnostics: Mapping[str, Any],
) -> dict[str, Any]:
    base = _full_base_metrics(context, replay, cost_bps, flags, diagnostics)
    compact = compact_account_metrics(context, replay, cost_bps=cost_bps)
    daily = compact["daily_rows"]
    trips = closed_trips(context, replay)
    robustness = robustness_analysis(
        context,
        replay,
        daily,
        trips,
        compact["performance"],
        compact["costs"],
        cost_bps,
    )
    performance = dict(compact["performance"])
    performance.pop("monthly_returns", None)
    performance.pop("annual_returns", None)
    result = dict(base)
    result.update(
        {
            "variant": replay.variant,
            "allocations": replay.allocations,
            "panel_kind": context.panel_kind,
            "universe": context.universe,
            "cost_bps": cost_bps,
            "extra_round_trip_bps": replay.extra_round_trip_bps,
            "gross": False,
            "performance": performance,
            "costs": compact["costs"],
            "utilization_extended": compact["utilization_extended"],
            "holdings": _strip_daily(compact)["holdings"],
            "robustness": robustness,
            "trigger_summary": compact["trigger_summary"],
            "performance_contract": compact["performance_contract"],
            "series": {
                "dates": [str(d) for d in replay.days],
                "nav": [float(v) for v in replay.curve],
                "exposure_pct": [float(r["exposure_pct"]) for r in daily],
                "drawdown_pct": [
                    float(100.0 * (1.0 - v / max(replay.curve[: i + 1])))
                    for i, v in enumerate(replay.curve)
                ],
            },
        }
    )
    return result


def _annual_reset_row(
    context: RotationContext,
    replay: ReplayResult,
    cost_bps: int,
    year: int,
) -> dict[str, Any]:
    compact = compact_account_metrics(context, replay, cost_bps=cost_bps)
    performance = compact["performance"]
    return {
        "year": year,
        "start": compact["start"],
        "end": compact["end"],
        "sessions": compact["sessions"],
        "starting_equity_inr": compact["starting_equity_inr"],
        "ending_equity_inr": compact["ending_equity_inr"],
        "net_profit_inr": compact["ending_equity_inr"] - compact["starting_equity_inr"],
        "cumulative_return_pct": performance["cumulative_return_pct"],
        "net_cagr_pct": performance["net_cagr_pct"],
        "max_drawdown_pct": performance["max_drawdown_pct"],
        "drawdown_recovery": performance["drawdown_recovery"],
        "win_rate_pct": performance["win_rate_pct"],
        "closed_round_trips": performance["closed_round_trips"],
        "average_winning_trade_inr": performance["average_winning_trade_inr"],
        "average_losing_trade_inr": performance["average_losing_trade_inr"],
        "profit_factor": performance["profit_factor"],
        "sharpe_ratio_rf0": performance["sharpe_ratio_rf0"],
        "sortino_ratio_rf0": performance["sortino_ratio_rf0"],
        "mean_exposure_pct": compact["mean_exposure_pct"],
        "fees_inr": compact["fees_inr"],
        "turnover_inr": compact["turnover_inr"],
        "fill_count": compact["fill_count"],
        "fd_7_5pct_final_value_inr": performance["fd_7_5pct_comparison"][
            "fd_final_value_inr"
        ],
        "strategy_minus_fd_final_inr": performance["fd_7_5pct_comparison"][
            "strategy_minus_fd_final_inr"
        ],
        "costs": compact["costs"],
        "utilization_extended": compact["utilization_extended"],
        "holdings": _strip_daily(compact)["holdings"],
        "reconciliation": compact["reconciliation"],
        "nav_sha256": compact["nav_sha256"],
        "fills_sha256": compact["fills_sha256"],
        "performance_contract": compact["performance_contract"],
        "partial_year": year == 2026,
    }


def sensitivity_analysis(
    context: RotationContext,
    *,
    cost_bps: int = 25,
    start_dates: tuple[date, ...] = (date(2016, 1, 1), date(2021, 1, 1)),
    offset_allocations: tuple[int, ...] = (4, 5),
) -> dict[str, Any]:
    flags = context.trigger_flags[cost_bps]
    start_results: dict[str, Any] = {}
    for start in start_dates:
        row: dict[str, Any] = {}
        for spec in variants():
            replay = run_variant(
                context,
                spec.allocations,
                cost_bps=cost_bps,
                flags=flags,
                start=start,
            )
            compact = compact_account_metrics(context, replay, cost_bps=cost_bps)
            row[spec.label] = {
                "start": compact["start"],
                "end": compact["end"],
                "sessions": compact["sessions"],
                "starting_equity_inr": compact["starting_equity_inr"],
                "ending_equity_inr": compact["ending_equity_inr"],
                "net_cagr_pct": compact["net_cagr_pct"],
                "win_rate_pct": compact["win_rate_pct"],
                "max_drawdown_pct": compact["max_drawdown_pct"],
                "mean_exposure_pct": compact["mean_exposure_pct"],
                "fees_inr": compact["fees_inr"],
                "turnover_inr": compact["turnover_inr"],
                "profit_factor": compact["performance"]["profit_factor"],
                "sharpe_ratio_rf0": compact["performance"]["sharpe_ratio_rf0"],
            }
        start_results[str(start)] = row
    offset_results: dict[str, Any] = {}
    for allocations in offset_allocations:
        spec = variant_spec(allocations)
        rows: dict[str, Any] = {}
        for offset in range(1, allocations):
            replay = run_variant(
                context,
                allocations,
                cost_bps=cost_bps,
                flags=flags,
                phase_offset=offset,
            )
            compact = compact_account_metrics(context, replay, cost_bps=cost_bps)
            rows[str(offset)] = {
                "ending_equity_inr": compact["ending_equity_inr"],
                "net_cagr_pct": compact["net_cagr_pct"],
                "win_rate_pct": compact["win_rate_pct"],
                "max_drawdown_pct": compact["max_drawdown_pct"],
                "mean_exposure_pct": compact["mean_exposure_pct"],
                "fees_inr": compact["fees_inr"],
            }
        offset_results[spec.label] = rows
    return {
        "cost_bps": cost_bps,
        "fresh_start_dates": start_results,
        "rotation_phase_offsets": offset_results,
        "definitions": {
            "fresh_start": "new account with capital 1,000,000, no holdings, schedule starts phase 0 at start date; full-history features/warmup retained",
            "phase_offset": "rotation schedule starts at a shifted phase; sleeve labels rotated",
        },
    }


def run_context_experiment(
    context: RotationContext,
    *,
    panel_id: str,
    include_sensitivity: bool = True,
    verify_baseline: bool = True,
) -> dict[str, Any]:
    """Run all 7 variants x 2 costs + gross + annual resets + parity."""
    results: dict[str, dict[str, dict[str, Any]]] = {}
    annual_resets: dict[str, dict[str, dict[str, Any]]] = {}
    gross_results: dict[str, dict[str, Any]] = {}
    baseline_parity: dict[str, Any] = {}
    for cost_bps in COST_LEVELS:
        if cost_bps not in context.trigger_flags:
            metrics, flags, diag, ref_curve = compute_daily_reference(context, cost_bps)
            context.daily_reference_curves[cost_bps] = ref_curve
            context.trigger_flags[cost_bps] = flags
            context.trigger_diagnostics[cost_bps] = diag
            context.daily_reference_metrics[cost_bps] = metrics
        flags = context.trigger_flags[cost_bps]
        diag = context.trigger_diagnostics[cost_bps]
        results[str(cost_bps)] = {}
        annual_resets[str(cost_bps)] = {}
        for spec in variants():
            replay = run_variant(
                context,
                spec.allocations,
                cost_bps=cost_bps,
                flags=flags,
            )
            if spec.allocations == 4 and verify_baseline:
                baseline_parity[str(cost_bps)] = baseline_parity_check(
                    context, replay, cost_bps, flags, diag
                )
            account = _account_full_result(context, replay, cost_bps, flags, diag)
            results[str(cost_bps)][spec.label] = account
            annual_resets[str(cost_bps)][spec.label] = {}
            for year in range(2015, 2027):
                year_replay = run_variant(
                    context,
                    spec.allocations,
                    cost_bps=cost_bps,
                    flags=flags,
                    year=year,
                )
                annual_resets[str(cost_bps)][spec.label][str(year)] = _annual_reset_row(
                    context, year_replay, cost_bps, year
                )
    # Gross-before-modeled-cost variants (same trigger from gross Daily reference).
    gross_flags, gross_diag, gross_ref_curve = compute_gross_daily_reference(context)
    context.daily_reference_curves[0] = gross_ref_curve
    for spec in variants():
        gross_replay = run_variant(
            context,
            spec.allocations,
            cost_bps=None,
            flags=gross_flags,
            gross=True,
        )
        compact = compact_account_metrics(context, gross_replay, cost_bps=None)
        gross_results[spec.label] = {
            "variant": spec.label,
            "allocations": spec.allocations,
            "ending_equity_inr": compact["ending_equity_inr"],
            "net_cagr_pct": compact["net_cagr_pct"],
            "gross_cagr_pct": compact["net_cagr_pct"],
            "win_rate_pct": compact["win_rate_pct"],
            "max_drawdown_pct": compact["max_drawdown_pct"],
            "mean_exposure_pct": compact["mean_exposure_pct"],
            "fees_inr": compact["fees_inr"],
            "turnover_inr": compact["turnover_inr"],
            "fill_count": compact["fill_count"],
            "nav_sha256": compact["nav_sha256"],
            "fills_sha256": compact["fills_sha256"],
            "performance_contract": compact["performance_contract"],
            "series": {
                "dates": [str(d) for d in gross_replay.days],
                "nav": [float(v) for v in gross_replay.curve],
            },
        }
        for cost_key in ("25", "50"):
            account = results[cost_key][spec.label]
            gross_cagr = compact["net_cagr_pct"]
            account["gross_cagr_pct"] = gross_cagr
            account["gross_ending_equity_inr"] = compact["ending_equity_inr"]
            account["estimated_cost_drag_cagr_pp"] = (
                gross_cagr - account["performance"]["net_cagr_pct"]
            )
    streaks = qualification_streak_analysis(context)
    sensitivity = sensitivity_analysis(context) if include_sensitivity else None
    trigger_meta = {}
    for cost_bps in COST_LEVELS:
        metrics = context.daily_reference_metrics.get(cost_bps)
        if metrics:
            trigger_meta[str(cost_bps)] = {
                key: metrics.get(key)
                for key in (
                    "ending_equity_inr",
                    "net_cagr_pct",
                    "win_rate_pct",
                    "max_drawdown_pct",
                    "nav_sha256",
                    "fills_sha256",
                    "trigger",
                )
            }
    return {
        "panel_id": panel_id,
        "panel_kind": context.panel_kind,
        "universe": context.universe,
        "context_sha256": context.context_sha256,
        "data_content_sha256": context.data_sha256,
        "start": str(context.days[0]),
        "end": str(context.days[-1]),
        "sessions": len(context.days),
        "symbols": len(context.features[0]),
        "baseline_parity": baseline_parity,
        "results": results,
        "annual_resets": annual_resets,
        "gross": gross_results,
        "qualification_streaks": streaks,
        "sensitivity": sensitivity,
        "daily_reference_controls": trigger_meta,
        "trigger_diagnostics": {
            str(cost): {
                "eligible_sessions": diag.get("eligible_sessions"),
                "warmup_sessions": diag.get("warmup_sessions"),
                "eligible_during_warmup": diag.get("eligible_during_warmup"),
                "first_classified_session": diag.get("first_classified_session"),
                "first_eligible_session": diag.get("first_eligible_session"),
                "trigger_reasons": diag.get("trigger_reasons"),
            }
            for cost, diag in context.trigger_diagnostics.items()
        },
    }
