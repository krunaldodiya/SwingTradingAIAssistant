"""Full-account Phase 3 purchase-pause backtest arms over frozen Rotation-4.

Research-only. Arms change only next-open purchase order blocking via the
existing entry-blocked hook; orders, rankings, sizing, exits, transfers,
capacity, costs and all other rules remain frozen.
"""

from __future__ import annotations

import statistics
import time
from collections import defaultdict
from collections.abc import Mapping, Sequence
from datetime import date
from math import isfinite
from random import Random
from typing import Any

import delivery_costs
import portfolio_research as research
import rotation_allocations as allocation
import selective_pooled as pooled
import stock_selection_research as selection_research
from phase3_selection_timing import (
    BOOTSTRAP_BLOCK_SESSIONS,
    BOOTSTRAP_DRAWS,
    BOOTSTRAP_SEED,
    bar_value,
)

ARM_NAMES = ("T_EXTENSION_PAUSE", "C_SMA20_CONFIRMATION")


def trailing_closes(
    context: Any,
    index: Mapping[date, int],
    symbol: str,
    decision_day: date,
    *,
    window: int = 20,
) -> list[float] | None:
    """Return the trailing adjusted closes ending at decision_day, else None."""
    days = list(context.days)
    idx = index.get(decision_day)
    if idx is None or idx < window - 1:
        return None
    values: list[float] = []
    series = context.panel[0].get(symbol)
    if series is None:
        return None
    for offset in range(idx - window + 1, idx + 1):
        day = days[offset]
        idx_series = series.date_to_idx.get(day)
        if idx_series is None:
            return None
        bar = series.bars[idx_series]
        session = getattr(bar, "session", day)
        if session != day:
            return None
        close = bar_value(context, symbol, day, "close")
        if close is None:
            return None
        values.append(close)
    return values


def pause_decision(
    context: Any,
    index: Mapping[date, int],
    symbol: str,
    decision_day: date,
    arm: str,
) -> dict[str, Any]:
    """Evaluate one pre-registered purchase-pause rule at decision close."""
    if arm not in ARM_NAMES:
        raise ValueError(f"unsupported Phase 3 arm: {arm}")
    closes = trailing_closes(context, index, symbol, decision_day)
    if closes is None:
        return {
            "arm": arm,
            "block": arm == "C_SMA20_CONFIRMATION",
            "reason": "insufficient_history",
            "close": None,
            "mean": None,
            "std": None,
        }
    close = closes[-1]
    mean = statistics.mean(closes)
    std = statistics.pstdev(closes)
    if arm == "T_EXTENSION_PAUSE":
        block = close > mean + 2.0 * std
        threshold = mean + 2.0 * std
    else:
        block = close <= mean
        threshold = mean
    return {
        "arm": arm,
        "block": bool(block),
        "reason": "rule_block" if block else "rule_pass",
        "close": close,
        "mean": mean,
        "std": std,
        "threshold": threshold,
    }


def purchase_pause_blocks(
    context: Any, index: Mapping[date, int], arm: str
) -> dict[date, frozenset[str]]:
    """Map next-open dates to symbols paused by the pre-registered arm."""
    if arm not in ARM_NAMES:
        raise ValueError(f"unsupported Phase 3 arm: {arm}")
    days = list(context.days)
    blocks: dict[date, set[str]] = defaultdict(set)
    orders = context.orders
    for i, day in enumerate(days):
        if i + 1 >= len(days):
            continue
        entry_day = days[i + 1]
        try:
            weights = (orders.get(i) or {}).get("breadth") or {}
        except AttributeError:
            weights = {}
        for symbol in sorted(str(name) for name in weights):
            decision = pause_decision(context, index, symbol, day, arm)
            if decision["block"]:
                blocks[entry_day].add(symbol)
    return {day: frozenset(symbols) for day, symbols in blocks.items()}


def merged_entry_blocked(
    context: Any, blocks: Mapping[date, frozenset[str] | set[str]]
) -> dict[date, set[str]]:
    """Preserve the context's existing blocked dates while adding arm pauses."""
    dates = set((context.blocked or {}).keys()) | set(blocks)
    merged: dict[date, set[str]] = {}
    for day in sorted(dates):
        union = set((context.blocked or {}).get(day) or ()) | set(blocks.get(day) or ())
        if union:
            merged[day] = union
    return merged


def run_pause_portfolio(
    context: Any,
    *,
    cost_bps: int,
    blocks: Mapping[date, frozenset[str] | set[str]],
) -> allocation.ReplayResult:
    """Run the frozen Rotation-4 engine with only purchase-pause blocks added."""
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
        _blocked,
        announced,
        transfers,
        bonus,
        _,
    ) = allocation._selected_context_data(context, days)
    entry_blocked = merged_entry_blocked(context, blocks)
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
            entry_blocked=entry_blocked,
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
    return allocation.ReplayResult(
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


def _percentile(values: Sequence[float], fraction: float) -> float:
    if not values:
        raise ValueError("empty percentile")
    if len(values) == 1:
        return float(values[0])
    position = fraction * (len(values) - 1)
    low = int(position)
    high = min(low + 1, len(values) - 1)
    weight = position - low
    return float(values[low] * (1 - weight) + values[high] * weight)


def bootstrap_curve_metrics(
    curve: Sequence[float],
    days: Sequence[date],
    *,
    block_sessions: int = BOOTSTRAP_BLOCK_SESSIONS,
    draws: int = BOOTSTRAP_DRAWS,
    seed: int = BOOTSTRAP_SEED,
) -> dict[str, Any]:
    """Circular block bootstrap of daily returns for CAGR and max drawdown."""
    if len(curve) != len(days) + 1 or not days:
        raise ValueError("invalid curve/day alignment")
    if draws <= 0 or block_sessions <= 0:
        raise ValueError("bootstrap draws and block size must be positive")
    values = [float(value) for value in curve]
    if any(not isfinite(value) or value <= 0 for value in values):
        raise ValueError("invalid curve values")
    returns = [values[i + 1] / values[i] - 1.0 for i in range(len(days))]
    if any(value <= -1.0 or not isfinite(value) for value in returns):
        raise ValueError("invalid daily return")
    n = len(returns)
    annualization_days = (days[-1] - days[0]).days + 1

    def metrics(path_returns: Sequence[float]) -> tuple[float, float]:
        wealth = 1.0
        peak = 1.0
        max_drawdown = 0.0
        for value in path_returns:
            wealth *= 1.0 + value
            peak = max(peak, wealth)
            max_drawdown = max(max_drawdown, 1.0 - wealth / peak)
        cagr = 100.0 * (wealth ** (365.25 / annualization_days) - 1.0)
        return cagr, 100.0 * max_drawdown

    observed_cagr, observed_dd = metrics(returns)
    rng = Random(seed)  # noqa: S311 - deterministic reproducible research bootstrap
    sampled_cagr: list[float] = []
    sampled_dd: list[float] = []
    block = min(int(block_sessions), n)
    for _ in range(int(draws)):
        sample: list[float] = []
        while len(sample) < n:
            start = rng.randrange(n)
            sample.extend(returns[(start + offset) % n] for offset in range(block))
        cagr, drawdown = metrics(sample[:n])
        sampled_cagr.append(cagr)
        sampled_dd.append(drawdown)
    sorted_cagr = sorted(sampled_cagr)
    sorted_dd = sorted(sampled_dd)
    return {
        "days": n,
        "block_sessions": int(block_sessions),
        "draws": int(draws),
        "seed": int(seed),
        "cagr_pct": {
            "observed": observed_cagr,
            "ci95_low": _percentile(sorted_cagr, 0.025),
            "ci95_high": _percentile(sorted_cagr, 0.975),
        },
        "max_drawdown_pct": {
            "observed": observed_dd,
            "ci95_low": _percentile(sorted_dd, 0.025),
            "ci95_high": _percentile(sorted_dd, 0.975),
        },
    }


def annual_thresholds(annual_return_pct: Mapping[str, Any]) -> dict[str, Any]:
    """Summarize complete-year positive and 1/2/5% thresholds (partial 2026 isolated)."""
    complete = {
        str(year): float(value)
        for year, value in annual_return_pct.items()
        if str(year).isdigit() and int(year) < 2026
    }
    values = list(complete.values())
    return {
        "complete_years": sorted(complete),
        "complete_year_count": len(values),
        "positive_years": sum(value > 0 for value in values),
        "years_ge_1pct": sum(value >= 1.0 for value in values),
        "years_ge_2pct": sum(value >= 2.0 for value in values),
        "years_ge_5pct": sum(value >= 5.0 for value in values),
        "worst_complete_year_pct": min(values) if values else None,
        "best_complete_year_pct": max(values) if values else None,
        "median_complete_year_pct": statistics.median(values) if values else None,
        "complete_years_pct": complete,
        "partial_2026_pct": annual_return_pct.get("2026"),
    }


def compact_account_metrics(metrics: Mapping[str, Any]) -> dict[str, Any]:
    """Keep headline/risk metrics plus annual table; omit large rolling arrays."""
    keys = (
        "ending_equity_inr",
        "net_cagr_pct",
        "win_rate_pct",
        "max_drawdown_pct",
        "mean_exposure_pct",
        "median_exposure_pct",
        "minimum_invested_pct",
        "maximum_invested_pct",
        "sessions_95_100_pct",
        "sessions_90_95_pct",
        "sessions_75_90_pct",
        "sessions_below_75_pct",
        "time_to_first_95_sessions",
        "longest_below_95_sessions",
        "mean_cash_unavailable_to_rotation_pct",
        "fees_inr",
        "turnover_inr",
        "annualized_turnover_x_average_portfolio",
        "transaction_costs_pct_average_equity",
        "closed_round_trips",
        "expectancy_per_trade_inr",
        "average_winning_trade_inr",
        "average_losing_trade_inr",
        "reward_to_risk_ratio",
        "sharpe_ratio_rf0",
        "sortino_ratio_rf0",
        "calmar_ratio",
        "annualized_volatility_pct",
        "profit_factor",
        "positive_years",
        "worst_annual_return_pct",
        "best_annual_return_pct",
        "median_annual_return_pct",
        "annual_return_pct",
        "maximum_unique_companies_held",
        "average_unique_companies_held",
        "maximum_allocation_positions_held",
        "maximum_company_concentration_pct",
        "maximum_sector_and_industry_proxy_concentration_pct",
        "drawdown_peak",
        "drawdown_trough",
        "drawdown_recovery",
        "drawdown_peak_to_trough_sessions",
        "drawdown_peak_to_recovery_sessions",
        "drawdown_trough_to_recovery_sessions",
        "recovery",
        "reconciliation",
        "nav_sha256",
        "fills_sha256",
        "mean_planned_target_exposure_pct",
        "mean_same_open_sale_proceeds_settlement_proxy_pct",
    )
    return {key: metrics.get(key) for key in keys if key in metrics}


def gate_summary(
    baseline_by_cost: Mapping[str, Mapping[str, Any]],
    arm_by_cost: Mapping[str, Mapping[str, Any]],
    *,
    blocked_reasons: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Compute pre-registered full-account arm gates without promotion."""
    blocked = dict(blocked_reasons or {})
    per_cost: dict[str, Any] = {}
    for cost in ("25", "50"):
        if cost in blocked:
            per_cost[cost] = {"status": "BLOCKED", "reason": blocked[cost]}
            continue
        base = baseline_by_cost[cost]
        arm = arm_by_cost[cost]
        base_cagr = float(base["net_cagr_pct"])
        base_win = float(base["win_rate_pct"])
        base_dd = float(base["max_drawdown_pct"])
        cagr = float(arm["net_cagr_pct"])
        win = float(arm["win_rate_pct"])
        dd = float(arm["max_drawdown_pct"])
        cagr_delta = cagr - base_cagr
        win_delta = win - base_win
        dd_improvement = base_dd - dd
        per_cost[cost] = {
            "baseline_net_cagr_pct": base_cagr,
            "baseline_win_rate_pct": base_win,
            "baseline_max_drawdown_pct": base_dd,
            "net_cagr_pct": cagr,
            "win_rate_pct": win,
            "max_drawdown_pct": dd,
            "net_cagr_delta_pp": cagr_delta,
            "win_rate_delta_pp": win_delta,
            "drawdown_improvement_pp": dd_improvement,
            "cagr_ge_15_pct": cagr >= 15.0,
            "drawdown_le_25_pct": dd <= 25.0,
            "material_cagr_improvement": cagr_delta >= 1.0,
            "material_win_improvement": win_delta >= 1.0,
            "material_cagr_regression": cagr_delta <= -1.0,
            "material_win_regression": win_delta <= -1.0,
        }
    if blocked:
        return {
            "per_cost": per_cost,
            "continuation_candidate": False,
            "disposition": "blocked_unverified_marks",
            "failed_gates": [
                f"{cost}:blocked_unverified_mark" for cost in sorted(blocked)
            ],
            "blocked_reasons": dict(sorted(blocked.items())),
            "promotion": "none; BLOCKED path reported fail-closed, never treated as zero",
        }
    c25 = per_cost["25"]
    c50 = per_cost["50"]
    passed = (
        c25["cagr_ge_15_pct"]
        and c25["drawdown_le_25_pct"]
        and not c25["material_cagr_regression"]
        and not c25["material_win_regression"]
        and (c25["material_cagr_improvement"] or c25["material_win_improvement"])
        and c50["cagr_ge_15_pct"]
        and c50["drawdown_le_25_pct"]
        and not c50["material_cagr_regression"]
        and not c50["material_win_regression"]
    )
    # Require the 25 bps improvement to be in either CAGR or win rate; the
    # conjunction already checks no >=1pp regression at either cost.
    failed: list[str] = []
    for cost, block in (("25", c25), ("50", c50)):
        if not block["cagr_ge_15_pct"]:
            failed.append(f"{cost}:cagr_below_15pct")
        if not block["drawdown_le_25_pct"]:
            failed.append(f"{cost}:drawdown_above_25pct")
        if block["material_cagr_regression"]:
            failed.append(f"{cost}:cagr_regressed_1pp")
        if block["material_win_regression"]:
            failed.append(f"{cost}:win_regressed_1pp")
    if not (c25["material_cagr_improvement"] or c25["material_win_improvement"]):
        failed.append("25:no_material_improvement")
    return {
        "per_cost": per_cost,
        "continuation_candidate": bool(passed),
        "disposition": "continuation_candidate"
        if passed
        else "rejected_for_this_milestone",
        "failed_gates": failed,
        "promotion": "none; continuation requires separate pre-registered validation",
    }


def evaluate_arm(
    context: Any,
    *,
    cost_bps: int,
    replay: allocation.ReplayResult,
    baseline_metrics: Mapping[str, Any],
) -> dict[str, Any]:
    """Collect compact metrics, annual counts and bootstrap for one arm/cost."""
    full_metrics = selection_research.portfolio_metrics(context, replay, cost_bps)
    compact = compact_account_metrics(full_metrics)
    return {
        "cost_bps": int(cost_bps),
        "metrics": compact,
        "annual_thresholds": annual_thresholds(full_metrics["annual_return_pct"]),
        "bootstrap": bootstrap_curve_metrics(replay.curve, replay.days),
        "baseline_metrics": compact_account_metrics(baseline_metrics),
        "baseline_annual_thresholds": annual_thresholds(
            baseline_metrics.get("annual_return_pct", {})
        ),
    }
