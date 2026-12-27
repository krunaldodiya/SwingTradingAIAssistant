"""Phase 3.3–3.5 exit, profit-trim, retention and losing-month research helpers.

Research-only transforms applied after the frozen Selective Sizing review.
No ranking, engine, scheduled-paper, broker or live behavior is changed.
"""

from __future__ import annotations

import statistics
import time
from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import date
from math import isfinite
from typing import Any

import delivery_costs
import portfolio_research as research
import rotation_allocations as allocation
import selective_pooled as pooled
import stock_selection_research as selection_research

ARM_NAMES = (
    "PROFIT_TRIM_TRAIL20_15",
    "EXIT_TRAIL20_LOSS_10",
    "RETAIN_TOP20_REPLACEMENT",
)
TRAILING_WINDOW = 20
PROFIT_TRIM_THRESHOLD = 0.15
PROFIT_TRIM_TARGET = 0.05
LOSS_EXIT_THRESHOLD = -0.10
RETAIN_RANK_MIN = 11
RETAIN_RANK_MAX = 20
THRESHOLD_EPSILON = 1e-12


def day_index(context: Any) -> dict[date, int]:
    days = list(context.days)
    index = {day: i for i, day in enumerate(days)}
    if len(index) != len(days) or any(not isinstance(day, date) for day in days):
        raise ValueError("invalid context session grid")
    return index


def _uncertain_evidence(context: Any) -> Mapping[date, Any]:
    """Return retained unresolved corporate-action symbols for corrected panels."""
    if getattr(context, "panel_kind", "symmetric") != "corrected":
        return {}
    corrected = getattr(context, "corrected_ctx", None)
    if not isinstance(corrected, Mapping):
        raise ValueError("corrected context missing captured inputs")
    inputs = corrected.get("inputs")
    if not isinstance(inputs, tuple) or len(inputs) != 10:
        raise ValueError("corrected context inputs malformed")
    uncertain = inputs[8]
    if uncertain is None:
        return {}
    if not isinstance(uncertain, Mapping):
        raise ValueError("corrected context uncertain evidence malformed")
    return uncertain


def _adjusted_closes(
    context: Any, symbol: str, span: Sequence[date]
) -> list[float] | None:
    features = getattr(context, "features", None)
    if not isinstance(features, (tuple, list)) or not features:
        return None
    series_map = features[0]
    if not isinstance(series_map, Mapping):
        return None
    series = series_map.get(symbol)
    if series is None:
        return None
    end_position = series.date_to_idx.get(span[-1])
    if end_position is None or end_position < len(span) - 1:
        return None
    bars = series.bars[end_position - len(span) + 1 : end_position + 1]
    if len(bars) != len(span):
        return None
    if any(
        getattr(bar, "session", None) != expected
        for bar, expected in zip(bars, span, strict=True)
    ):
        return None
    closes: list[float] = []
    for bar in bars:
        try:
            close = float(bar.close)
        except (AttributeError, TypeError, ValueError):
            return None
        if not isfinite(close) or close <= 0:
            return None
        closes.append(close)
    return closes


def trailing_return(
    context: Any,
    index: Mapping[date, int],
    symbol: str,
    day: date,
    *,
    window: int = TRAILING_WINDOW,
) -> float | None:
    """Adjusted feature-panel close return over the complete aligned span."""
    days = context.days
    idx = index.get(day)
    if idx is None or idx < window:
        return None
    span = days[idx - window : idx + 1]
    uncertain = _uncertain_evidence(context)
    if any(symbol in (uncertain.get(span_day) or ()) for span_day in span):
        return None
    closes = _adjusted_closes(context, symbol, span)
    if closes is None:
        return None
    return closes[-1] / closes[0] - 1.0


def new_transform_stats() -> dict[str, Any]:
    return {
        "reviews": 0,
        "triggers": 0,
        "changed_days": [],
        "unavailable_history": 0,
        "no_new_target": 0,
        "no_candidate": 0,
        "missing_rank": 0,
        "by_year": {},
    }


def _apply_profit_trim(
    result: dict[str, float],
    book: Mapping[str, int],
    context: Any,
    index: Mapping[date, int],
    day: date,
    stats: dict[str, Any],
) -> None:
    for symbol in sorted(result):
        if book.get(symbol, 0) <= 0 or result[symbol] <= PROFIT_TRIM_TARGET:
            continue
        value = trailing_return(context, index, symbol, day)
        if value is None:
            stats["unavailable_history"] += 1
            continue
        if value >= PROFIT_TRIM_THRESHOLD - THRESHOLD_EPSILON:
            result[symbol] = PROFIT_TRIM_TARGET
            stats["triggers"] += 1


def _apply_loss_exit(
    result: dict[str, float],
    book: Mapping[str, int],
    context: Any,
    index: Mapping[date, int],
    day: date,
    stats: dict[str, Any],
) -> None:
    for symbol in sorted(result):
        if book.get(symbol, 0) <= 0:
            continue
        value = trailing_return(context, index, symbol, day)
        if value is None:
            stats["unavailable_history"] += 1
            continue
        if value <= LOSS_EXIT_THRESHOLD + THRESHOLD_EPSILON:
            del result[symbol]
            stats["triggers"] += 1


def _apply_retention(
    result: dict[str, float],
    book: Mapping[str, int],
    context: Any,
    index: Mapping[date, int],
    day: date,
    stats: dict[str, Any],
) -> None:
    idx = index.get(day)
    ranking = list(context.rankings.get(idx, []) or []) if idx is not None else []
    rank_position = {str(symbol): pos + 1 for pos, symbol in enumerate(ranking)}
    candidates = [
        symbol
        for pos, symbol in enumerate(ranking, start=1)
        if RETAIN_RANK_MIN <= pos <= RETAIN_RANK_MAX
        and book.get(symbol, 0) > 0
        and symbol not in result
    ]
    if not candidates:
        stats["no_candidate"] += 1
        return
    candidate = candidates[0]
    new_targets = [symbol for symbol in result if book.get(symbol, 0) <= 0]
    if not new_targets:
        stats["no_new_target"] += 1
    elif any(symbol not in rank_position for symbol in new_targets):
        stats["missing_rank"] += 1
    else:
        target = max(new_targets, key=lambda symbol: rank_position[symbol])
        weight = result.pop(target)
        result[candidate] = weight
        stats["triggers"] += 1


_TRANSFORM_HANDLERS = {
    "PROFIT_TRIM_TRAIL20_15": _apply_profit_trim,
    "EXIT_TRAIL20_LOSS_10": _apply_loss_exit,
    "RETAIN_TOP20_REPLACEMENT": _apply_retention,
}


def build_review_transform(
    base_review: Any,
    context: Any,
    index: Mapping[date, int],
    arm: str | None,
) -> Any:
    """Wrap the frozen Selective Sizing review with one optional target transform."""
    if arm is not None and arm not in ARM_NAMES:
        raise ValueError(f"unsupported Phase 3.3-3.5 arm: {arm}")
    stats = new_transform_stats()
    handler = _TRANSFORM_HANDLERS.get(arm) if arm is not None else None

    def review(day: date, book: dict[str, int], weights: dict[str, float]) -> Any:
        stats["reviews"] += 1
        base_result = dict(base_review(day, book, weights) or {})
        result = dict(base_result)
        triggers_before = stats["triggers"]
        if handler is not None:
            handler(result, book, context, index, day, stats)
        new_triggers = stats["triggers"] - triggers_before
        if new_triggers:
            year = str(day.year)
            stats["by_year"][year] = stats["by_year"].get(year, 0) + new_triggers
        if result != base_result:
            stats["changed_days"].append(str(day))
        return result

    review.counts = getattr(base_review, "counts", None)  # type: ignore[attr-defined]
    review.record = getattr(base_review, "record", None)  # type: ignore[attr-defined]
    review.transform_stats = stats  # type: ignore[attr-defined]
    return review


def run_review_transform_portfolio(
    context: Any, *, cost_bps: int, arm: str | None
) -> tuple[allocation.ReplayResult, dict[str, Any]]:
    """Run the frozen Rotation-4 engine with only one review target transform."""
    if arm is not None and arm not in ARM_NAMES:
        raise ValueError(f"unsupported Phase 3.3-3.5 arm: {arm}")
    extra = allocation.EXTRA_BY_COST[cost_bps]
    flags = context.trigger_flags[cost_bps]
    spec = allocation.variant_spec(4)
    days = context.days
    (
        panel_run,
        features,
        _orders,
        actions,
        locks,
        blocked,
        announced,
        transfers,
        bonus,
        _,
    ) = allocation._selected_context_data(context, days)
    started = time.perf_counter()
    fills: list[tuple[Any, ...]] = []
    terminal: dict[str, Any] = {}
    events: list[dict[str, Any]] = []
    review_log: list[dict[str, Any]] = []
    with allocation.phase_context(spec.phases) as phases:
        schedule = research.daily_rank_first_schedule(days)
        base_review = pooled.make_selective_review(
            context.regimes,
            context.rankings,
            context.indices,
            context.sectors,
            flags,
            announced=context.announced if context.panel_kind == "corrected" else None,
        )
        transform = build_review_transform(
            base_review, context, day_index(context), arm
        )

        def review(day: date, book: dict[str, int], weights: dict[str, float]) -> Any:
            result = transform(day, book, weights)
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
        execution: Any = delivery_costs.DeliveryExecution(
            fills, context.security_ids, extra_bps=extra
        )
        if context.panel_kind == "corrected":
            capacity: Any = allocation.corrected.capacity
            budget: Any = capacity.AuditedBudget(context.prior_reference)
            guard: Any = capacity.VerifiedMarks(
                context.marks or {}, context.verified or {}
            )
            extra_kwargs: dict[str, Any] = {
                "gap_marks": guard,
                "delivery_capacity_v2": True,
            }
        else:
            budget = selection_research.precommitted.LiquidityBudget(
                context.prior_reference, 0.005
            )
            guard = None
            extra_kwargs = {"delivery_capacity_v2": False}
        curve, fills = research.matrix_account(
            panel_run,
            features,
            {},
            context.orders,
            "breadth_buffer",
            0,
            allocation.CAPITAL,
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
            selection_events=events,
            review_schedule=schedule,
            rebalance_weights=review,
            delivery_execution=execution,
            **extra_kwargs,
        )
    replay = allocation.ReplayResult(
        allocations=4,
        variant="Rotation-4",
        cost_bps=cost_bps,
        extra_round_trip_bps=extra,
        gross=False,
        year=None,
        days=list(days),
        curve=list(curve),
        fills=list(fills),
        review=base_review,
        selection_events=events,
        terminal=terminal,
        budget=budget,
        elapsed_s=time.perf_counter() - started,
        phases=phases,
        review_record=dict(getattr(base_review, "record", {})),
        review_counts=dict(getattr(base_review, "counts", {})),
        guard=guard,
        execution=execution,
        review_targets=review_log,
    )
    return replay, transform.transform_stats


def enrich_monthly_attribution(
    monthly_result: Mapping[str, Any],
    daily_rows: Sequence[Mapping[str, Any]],
    curve: Sequence[float],
    daily_days: Sequence[date],
) -> dict[str, Any]:
    """Add open-holding contributions and losing-month recovery sessions."""
    days = list(daily_days)
    if len(curve) != len(days) + 1:
        raise ValueError("curve/day alignment mismatch")
    month_indices: dict[str, list[int]] = defaultdict(list)
    for idx, day in enumerate(days):
        month_indices[day.strftime("%Y-%m")].append(idx)
    daily_by_day = {str(row["day"]): row for row in daily_rows}
    rows: list[dict[str, Any]] = []
    for source in monthly_result.get("months", []):
        row = dict(source)
        month = str(row["month"])
        indices = month_indices.get(month)
        if not indices:
            raise ValueError(f"missing month in daily grid: {month}")
        month_end_row = daily_by_day.get(str(days[indices[-1]]))
        if month_end_row is None:
            raise ValueError(f"missing month-end daily row: {month}")
        open_component = float(row["unrealized_change_existing_inr"]) + float(
            row["unrealized_new_end_inr"]
        )
        row["losing"] = bool(float(row["nav_change_inr"]) < 0)
        row["month_end_open_positions"] = int(month_end_row["holdings"])
        row["month_end_invested_inr"] = float(month_end_row["invested"])
        row["open_holdings_unrealized_change_inr"] = open_component
        recovery_sessions: int | None = None
        if row["losing"]:
            start_nav = float(curve[indices[0]])
            last_day_index = indices[-1]
            for future_day_index in range(last_day_index + 1, len(days)):
                if float(curve[future_day_index + 1]) >= start_nav:
                    recovery_sessions = future_day_index - last_day_index
                    break
        row["recovery_sessions_to_pre_month_nav"] = recovery_sessions
        rows.append(row)
    losing_rows = [row for row in rows if row["losing"]]
    summary = dict(monthly_result.get("losing_summary", {}))
    summary["losing_months"] = len(losing_rows)
    summary["losing_months_open_holdings_unrealized_component_inr"] = sum(
        row["open_holdings_unrealized_change_inr"] for row in losing_rows
    )
    recovered = [
        int(row["recovery_sessions_to_pre_month_nav"])
        for row in losing_rows
        if row["recovery_sessions_to_pre_month_nav"] is not None
    ]
    summary["losing_months_mean_month_end_open_positions"] = (
        statistics.mean(int(row["month_end_open_positions"]) for row in losing_rows)
        if losing_rows
        else None
    )
    summary["losing_months_max_month_end_open_positions"] = (
        max(int(row["month_end_open_positions"]) for row in losing_rows)
        if losing_rows
        else None
    )
    summary["losing_months_mean_month_end_invested_inr"] = (
        statistics.mean(float(row["month_end_invested_inr"]) for row in losing_rows)
        if losing_rows
        else None
    )
    summary["losing_months_unrealized_existing_inr"] = sum(
        float(row["unrealized_change_existing_inr"]) for row in losing_rows
    )
    summary["losing_months_unrealized_new_end_inr"] = sum(
        float(row["unrealized_new_end_inr"]) for row in losing_rows
    )
    summary["losing_months_recovered_count"] = len(recovered)
    summary["losing_months_unrecovered_count"] = len(losing_rows) - len(recovered)
    summary["median_recovery_sessions"] = (
        statistics.median(recovered) if recovered else None
    )
    summary["mean_recovery_sessions"] = (
        statistics.mean(recovered) if recovered else None
    )
    summary["max_recovery_sessions"] = max(recovered) if recovered else None
    summary["min_recovery_sessions"] = min(recovered) if recovered else None
    return {
        "cost_bps": monthly_result.get("cost_bps"),
        "months": rows,
        "losing_summary": summary,
    }


def monthly_loss_attribution(
    context: Any, replay: allocation.ReplayResult, cost_bps: int
) -> dict[str, Any]:
    base = selection_research.monthly_attribution(context, replay, cost_bps)
    daily = allocation.reconstruct_daily(context, replay)
    return enrich_monthly_attribution(base, daily, replay.curve, replay.days)
