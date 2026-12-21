"""Phase 0 empty-shortlist diagnostic and Phase 1 scanner comparison research.

Research-only module.  Reuses the frozen corrected Nifty 500 context and
existing execution engine.  No ranking, sizing, exposure, exit, cost or
scheduled/live behavior is changed by this module.
"""

from __future__ import annotations

import bisect
import hashlib
import json
import time
from collections import Counter, defaultdict, deque
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from math import isfinite
from statistics import mean, median
from typing import Any

import delivery_costs
import delivery_reference_capacity
import portfolio_research as research
import precommitted
import rotation
import rotation_allocations as allocation
import selective_pooled as pooled
import study

D = Decimal
STAGES = (
    "dated_universe",
    "missing_series",
    "missing_session",
    "insufficient_history",
    "history_session_mismatch",
    "safety_failed",
    "price_floor",
    "below_trend",
    "zero_volatility",
    "nonpositive_momentum",
    "eligible_pool",
)
PHASE1_GROUPS = (
    "final_shortlist",
    "next_10_eligible_alternatives",
    "raw_rank_1_10",
    "raw_rank_11_20",
    "raw_rank_21_50",
    "raw_industry_displaced_top50",
)
HORIZONS = (5, 10, 20)


def _scan_day_parts(  # noqa: C901 - explicit scanner funnel audit
    context: allocation.RotationContext, day_index: int
) -> dict[str, Any]:
    data, cross, sectors, membership, feature_days = context.features
    raw = context.panel[0]
    day = context.days[day_index]
    cohort = sorted(study.cohort(data, membership, day))
    counts: dict[str, int] = {}
    for key in STAGES:
        counts[key] = 0
    counts["dated_universe"] = len(cohort)
    for key in (
        "missing_classification",
        "industry_cap_excluded",
        "beyond_ten_name_shortlist",
        "selected_shortlist",
        "raw_rank_1_10",
        "raw_rank_11_20",
        "raw_rank_21_50",
    ):
        counts[key] = 0
    scores: dict[str, float] = {}
    for symbol in cohort:
        series = data.get(symbol)
        raw_series = raw.get(symbol)
        if series is None:
            counts["missing_series"] += 1
            continue
        idx = series.date_to_idx.get(day)
        if idx is None:
            counts["missing_session"] += 1
            continue
        market_index = bisect.bisect_left(cross[0], day)
        if idx < 240 or market_index < 240:
            counts["insufficient_history"] += 1
            continue
        if series.bars[idx - 240].session != cross[0][market_index - 240]:
            counts["history_session_mismatch"] += 1
            continue
        bars = series.bars
        if not study.w.passes_common_safety(bars, idx):
            counts["safety_failed"] += 1
            continue
        if (
            raw_series is None
            or raw_series.date_to_idx.get(day) is None
            or raw_series.bars[raw_series.date_to_idx[day]].close < 50
        ):
            counts["price_floor"] += 1
            continue
        price = bars[idx].close
        if price <= series.sma200[idx]:
            counts["below_trend"] += 1
            continue
        if rotation.close_return_volatility(bars, idx) <= 0:
            counts["zero_volatility"] += 1
            continue
        slow = rotation.slow_momentum(bars, idx)
        if slow <= 0:
            counts["nonpositive_momentum"] += 1
            continue
        counts["eligible_pool"] += 1
        scores[symbol] = slow
    raw_order = list(context.rankings.get(day_index, []))
    if raw_order and set(raw_order) != set(scores):
        # The saved overlay ranking must contain exactly the eligible pool.
        raise ValueError(f"rank pool mismatch on {day}")
    if not raw_order and scores:
        raise ValueError(f"missing saved raw ranking on {day}")
    selected: list[str] = []
    constrained: list[str] = []
    displaced: list[dict[str, Any]] = []
    sector_counts: Counter[str] = Counter()
    for rank, symbol in enumerate(raw_order, start=1):
        label = sectors.get(symbol)
        if not label:
            counts["missing_classification"] += 1
            continue
        if sector_counts[label] >= 2:
            counts["industry_cap_excluded"] += 1
            if rank <= 50:
                displaced.append({"symbol": symbol, "raw_rank": rank, "sector": label})
            continue
        constrained.append(symbol)
        sector_counts[label] += 1
        if len(selected) < 10:
            selected.append(symbol)
    counts["selected_shortlist"] = len(selected)
    counts["beyond_ten_name_shortlist"] = max(0, len(constrained) - len(selected))
    counts["raw_rank_1_10"] = min(10, len(raw_order))
    counts["raw_rank_11_20"] = max(0, min(20, len(raw_order)) - 10)
    counts["raw_rank_21_50"] = max(0, min(50, len(raw_order)) - 20)
    saved_shortlist = list(context.orders[day_index].get("breadth", {}).keys())
    if selected != saved_shortlist:
        raise ValueError(f"shortlist mismatch on {day}")
    return {
        "index": day_index,
        "day": day,
        "valid": True,
        "unknown_reason": None,
        "counts": counts,
        "raw_ranking": raw_order,
        "constrained_ranking": constrained,
        "shortlist": selected,
        "next_10": constrained[10:20],
        "raw_rank_1_10": raw_order[:10],
        "raw_rank_11_20": raw_order[10:20],
        "raw_rank_21_50": raw_order[20:50],
        "displaced_by_industry": displaced,
    }


def build_scan_records(  # noqa: C901 - invalid/stale scan handling
    context: allocation.RotationContext,
    *,
    invalid_scan_days: Mapping[date, str] | None = None,
) -> list[dict[str, Any]]:
    """Build dated scanner funnel records for every decision close."""
    invalid = invalid_scan_days or {}
    feature_days = set(context.features[-1])
    records: list[dict[str, Any]] = []
    for i, day in enumerate(context.days):
        if day in invalid:
            records.append(
                {
                    "index": i,
                    "day": day,
                    "valid": False,
                    "unknown_reason": invalid[day],
                    "counts": dict.fromkeys(STAGES, 0),
                    "raw_ranking": [],
                    "constrained_ranking": [],
                    "shortlist": [],
                    "next_10": [],
                    "raw_rank_1_10": [],
                    "raw_rank_11_20": [],
                    "raw_rank_21_50": [],
                    "displaced_by_industry": [],
                }
            )
            continue
        if (
            day not in feature_days
            or i not in context.orders
            or i not in context.rankings
        ):
            records.append(
                {
                    "index": i,
                    "day": day,
                    "valid": False,
                    "unknown_reason": "missing_or_incomplete_scan",
                    "counts": dict.fromkeys(STAGES, 0),
                    "raw_ranking": [],
                    "constrained_ranking": [],
                    "shortlist": [],
                    "next_10": [],
                    "raw_rank_1_10": [],
                    "raw_rank_11_20": [],
                    "raw_rank_21_50": [],
                    "displaced_by_industry": [],
                }
            )
            continue
        records.append(_scan_day_parts(context, i))
    return records


def baseline_state(  # noqa: C901
    context: allocation.RotationContext, cost_bps: int
) -> dict[str, Any]:
    """Rebuild actual holdings and fill/order timing for the R4 baseline."""
    flags = context.trigger_flags[cost_bps]
    replay = allocation.run_variant(context, 4, cost_bps=cost_bps, flags=flags)
    days = replay.days
    index = {day: i for i, day in enumerate(days)}
    actions = context.filtered_mapping(context.actions, set(days))
    transfers = (
        context.filtered_mapping(context.transfers, set(days))
        if context.panel_kind == "corrected"
        else {}
    )
    fills_by_day: dict[int, list[Any]] = defaultdict(list)
    for fill in replay.fills:
        fills_by_day[index[fill[0]]].append(fill)
    holdings_by_day: list[set[str]] = []
    positions: dict[tuple[str, str], float] = defaultdict(float)
    for i, day in enumerate(days):
        for symbol, multiplier in (actions.get(day) or {}).items():
            for key in list(positions):
                if key[1] == symbol:
                    positions[key] *= float(multiplier)
        for fill in fills_by_day.get(i, []):
            sym = fill[2]
            qty = float(fill[4])
            side = fill[3]
            key = (str(fill[7]), sym)
            if side == "BUY":
                positions[key] += qty
            else:
                positions[key] -= qty
                if positions[key] <= 1e-9:
                    positions.pop(key, None)
        for old, new in (transfers.get(day) or {}).items():
            for sleeve in {s for s, _ in list(positions)}:
                src = (sleeve, old)
                if src in positions:
                    positions[(sleeve, new)] += positions.pop(src)
        holdings_by_day.append(
            {sym for (_s, sym), qty in positions.items() if qty > 1e-9}
        )
    funded_exec_days: set[int] = set()
    for event in replay.selection_events:
        review_day = event.get("review")
        if not isinstance(review_day, date) or review_day not in index:
            continue
        idx = index[review_day]
        if idx + 1 >= len(days):
            continue
        if sum(int(v) for v in (event.get("reserved") or {}).values()) > 0:
            funded_exec_days.add(idx + 1)
    actual_fill_days = {i for i, rows in fills_by_day.items() if rows}
    return {
        "cost_bps": cost_bps,
        "replay": replay,
        "holdings_by_day": holdings_by_day,
        "funded_buy_exec_days": funded_exec_days,
        "actual_fill_days": actual_fill_days,
    }


def analyze_phase0(  # noqa: C901
    records: list[dict[str, Any]],
    *,
    baselines: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """Count exact and broader empty-scan windows without treating unknown as zero."""
    n = len(records)
    valid_count = sum(1 for r in records if r["valid"])
    size_counts = Counter()
    size_by_year: dict[str, Counter[str]] = defaultdict(Counter)
    for r in records:
        if not r["valid"]:
            size_counts["unknown"] += 1
            continue
        size = len(r["shortlist"])
        size_counts[str(size)] += 1
        size_by_year[str(r["day"].year)][str(size)] += 1
    full_indices = [
        i for i, r in enumerate(records) if r["valid"] and len(r["shortlist"]) == 10
    ]
    exact_dates: list[str] = []
    exact_by_year: Counter[str] = Counter()
    eligible_complete = 0
    censored_end = 0
    censored_unknown = 0
    unknown_reasons: Counter[str] = Counter()
    # broader counts
    consecutive_empty: dict[str, Counter[str]] = {f"{k}": Counter() for k in (1, 2, 3)}
    no_new_vs_first: dict[str, Counter[str]] = {f"{k}": Counter() for k in (1, 2, 3)}
    no_new_vs_holdings: dict[str, dict[str, Counter[str]]] = {
        cost_key: {f"{k}": Counter() for k in (1, 2, 3)} for cost_key in baselines
    }
    no_funded_buys: dict[str, Counter[str]] = {c: Counter() for c in baselines}
    no_actual_fills: dict[str, Counter[str]] = {c: Counter() for c in baselines}
    for i in full_indices:
        first_set = set(records[i]["shortlist"])
        if i + 3 >= n:
            censored_end += 1
            unknown_reasons["end_of_sample"] += 1
            for k in (1, 2, 3):
                if i + k >= n:
                    censored_end += 0
            continue
        next_records = [records[i + 1], records[i + 2], records[i + 3]]
        if any(not r["valid"] for r in next_records):
            censored_unknown += 1
            for r in next_records:
                if not r["valid"]:
                    unknown_reasons[str(r.get("unknown_reason"))] += 1
            continue
        eligible_complete += 1
        sizes = [len(r["shortlist"]) for r in next_records]
        if sizes == [0, 0, 0]:
            exact_dates.append(str(records[i]["day"]))
            exact_by_year[str(records[i]["day"].year)] += 1
        for k in (1, 2, 3):
            ks = f"{k}"
            sets = [set(r["shortlist"]) for r in next_records[:k]]
            if all(s == 0 for s in sizes[:k]):
                consecutive_empty[ks]["complete_windows"] += 1
            if all(s <= first_set for s in sets):
                no_new_vs_first[ks]["complete_windows"] += 1
            for cost_key, baseline in baselines.items():
                holdings = baseline["holdings_by_day"][i]
                if all(s <= holdings for s in sets):
                    no_new_vs_holdings[cost_key][ks]["complete_windows"] += 1
        for cost_key, baseline in baselines.items():
            window_indices = {i + 1, i + 2, i + 3}
            if not (baseline["funded_buy_exec_days"] & window_indices):
                no_funded_buys[cost_key]["complete_windows"] += 1
            if not (baseline["actual_fill_days"] & window_indices):
                no_actual_fills[cost_key]["complete_windows"] += 1

    # denominator for percentages: eligible full starts with three valid next scans
    def with_pct(counter: Counter[str]) -> dict[str, Any]:
        out = dict(counter)
        out["complete_windows"] = int(counter.get("complete_windows", 0))
        out["pct_of_complete_starts"] = (
            100.0 * out["complete_windows"] / eligible_complete
            if eligible_complete
            else None
        )
        return out

    exact_n = len(exact_dates)
    return {
        "definitions": {
            "exact_event": "valid size-10 shortlist at T and valid complete size-0 scans at T+1, T+2 and T+3 on the supported exchange-session grid",
            "eligible_starts": "valid full-shortlist closes with three subsequent valid scans",
            "unknown_censored": "missing/stale/failed/incomplete scans and end-of-sample windows are excluded from denominators and never counted as zero",
            "no_new_vs_first": "every shortlist in the next k valid scans is a subset of the first shortlist",
            "no_new_vs_holdings": "every shortlist in the next k valid scans is a subset of the baseline R4 holdings known at T",
            "no_funded_buys": "no baseline R4 review in T..T+2 has a positive reserved buy quantity executing on T+1..T+3",
            "no_actual_fills": "no baseline R4 fill occurs on T+1..T+3",
        },
        "scans": {
            "sessions": n,
            "valid_scans": valid_count,
            "unknown_scans": n - valid_count,
            "shortlist_size_counts": {
                str(k): size_counts.get(str(k), 0) for k in range(11)
            },
            "unknown_scan_count": size_counts.get("unknown", 0),
            "shortlist_size_by_year": {
                year: {str(k): counts.get(str(k), 0) for k in range(11)}
                for year, counts in sorted(size_by_year.items())
            },
        },
        "full_shortlist_starts": {
            "valid_full_starts": len(full_indices),
            "complete_three_scan_windows": eligible_complete,
            "censored_end_of_sample": censored_end,
            "censored_unknown_scan": censored_unknown,
            "unknown_reasons": dict(unknown_reasons),
        },
        "exact_10_to_0_0_0": {
            "numerator": exact_n,
            "eligible_starts": eligible_complete,
            "percentage_of_valid_full_starts": (
                100.0 * exact_n / len(full_indices) if full_indices else None
            ),
            "percentage_of_complete_starts": (
                100.0 * exact_n / eligible_complete if eligible_complete else None
            ),
            "dates": exact_dates,
            "by_year": dict(sorted(exact_by_year.items())),
        },
        "broader_windows": {
            "consecutive_empty_after_full": {
                key: with_pct(value) for key, value in consecutive_empty.items()
            },
            "no_new_vs_first_shortlist": {
                key: with_pct(value) for key, value in no_new_vs_first.items()
            },
            "no_new_vs_baseline_holdings": {
                cost: {key: with_pct(v) for key, v in vals.items()}
                for cost, vals in no_new_vs_holdings.items()
            },
            "no_funded_buys": {
                cost: with_pct(value) for cost, value in no_funded_buys.items()
            },
            "no_actual_fills": {
                cost: with_pct(value) for cost, value in no_actual_fills.items()
            },
        },
        "all_cash_replay": {
            "status": "NOT_RUN_ZERO_EXACT_STARTS"
            if exact_n == 0
            else "PENDING_IMPLEMENTATION",
            "observations": 0 if exact_n == 0 else exact_n,
            "note": "Exact event count is zero; no effect is estimated from an empty sample. Broader windows are reported separately.",
        },
        "first_basket_matched_comparison": {
            "status": "NOT_RUN_ZERO_EXACT_STARTS"
            if exact_n == 0
            else "PENDING_IMPLEMENTATION",
            "observations": 0 if exact_n == 0 else exact_n,
        },
    }


# ---------------------------------------------------------------------------
# Phase 1 hypothetical next-open outcomes
# ---------------------------------------------------------------------------


def _bar_value(
    context: allocation.RotationContext,
    symbol: str,
    day: date,
    field: str,
) -> float | None:
    series = context.panel[0].get(symbol)
    if series is None:
        return None
    idx = series.date_to_idx.get(day)
    if idx is None:
        return None
    value = float(getattr(series.bars[idx], field))
    return value if isfinite(value) and value > 0 else None


def _entry_state(  # noqa: C901
    context: allocation.RotationContext,
    *,
    symbol: str,
    decision_day: date,
    baseline_curve: list[float],
    decision_idx: int,
    stress: Decimal,
    cache: dict[tuple[str, int, str], dict[str, Any]],
    cost_key: str,
) -> dict[str, Any]:
    key = (cost_key, decision_idx, symbol)
    if key in cache:
        return cache[key]
    result: dict[str, Any] = {"status": "missed", "reason": None}
    close = _bar_value(context, symbol, decision_day, "close")
    if close is None:
        result["reason"] = "missing_decision_quote"
        cache[key] = result
        return result
    entry_idx = decision_idx + 1
    if entry_idx >= len(context.days):
        result["status"] = "censored"
        result["reason"] = "end_of_sample"
        cache[key] = result
        return result
    entry_day = context.days[entry_idx]
    open_price = _bar_value(context, symbol, entry_day, "open")
    if open_price is None:
        result["reason"] = "missing_entry_open"
        cache[key] = result
        return result
    if symbol in (context.locks.get(entry_day) or ()):
        result["reason"] = "entry_lock"
        cache[key] = result
        return result
    limit = pooled.tick_limit(close, buffer=0.03)
    equity = float(baseline_curve[decision_idx + 1])
    slot_budget = equity * 0.025
    target_qty = int(slot_budget / close)
    if target_qty <= 0:
        result["reason"] = "rounding_zero_shares"
        cache[key] = result
        return result
    reserved_qty, _amount = delivery_costs.reserve_delivery(
        D(str(slot_budget)),
        limit,
        target_qty,
        stress=stress,
    )
    if reserved_qty <= 0:
        result["reason"] = "portfolio_budget_or_minimum"
        cache[key] = result
        return result
    if open_price > float(limit):
        result["reason"] = "missed_above_limit"
        cache[key] = result
        return result
    reference = float(context.prior_reference(symbol, entry_day))
    capacity_qty = int(0.005 * max(0.0, reference) / open_price)
    if capacity_qty <= 0:
        result["reason"] = "missed_liquidity_capacity"
        cache[key] = result
        return result
    filled_qty = min(reserved_qty, capacity_qty)
    if filled_qty <= 0:
        result["reason"] = "missed_liquidity_capacity"
        cache[key] = result
        return result
    partial = filled_qty < reserved_qty
    buy_cost = delivery_costs.buy_total(D(str(open_price)), filled_qty, stress)
    result.update(
        {
            "status": "filled",
            "reason": None,
            "entry_idx": entry_idx,
            "entry_day": entry_day,
            "entry_open": open_price,
            "decision_close": close,
            "filled_qty": filled_qty,
            "reserved_qty": reserved_qty,
            "target_qty": target_qty,
            "partial_fill": partial,
            "partial_liquidity": filled_qty < reserved_qty,
            "reserved_below_close_target": reserved_qty < target_qty,
            "fill_fraction_of_reserved_pct": (
                100.0 * filled_qty / reserved_qty if reserved_qty else None
            ),
            "buy_cost": buy_cost,
            "base_currency": float(buy_cost),
        }
    )
    cache[key] = result
    return result


def _outcome_for_horizon(
    context: allocation.RotationContext,
    entry: dict[str, Any],
    *,
    decision_idx: int,
    horizon: int,
    stress: Decimal,
) -> dict[str, Any]:
    if entry["status"] != "filled":
        return {"status": entry["status"], "reason": entry.get("reason")}
    entry_idx = int(entry["entry_idx"])
    exit_idx = entry_idx + horizon
    days = context.days
    if exit_idx >= len(days):
        return {"status": "censored", "reason": "end_of_sample"}
    symbol = entry["symbol"]
    exit_day = days[exit_idx]
    # Known corporate actions or sale locks inside the holding window censor the
    # hypothetical open-to-open return rather than guessing an adjustment.
    for idx in range(decision_idx + 1, exit_idx + 1):
        day = days[idx]
        if symbol in (context.locks.get(day) or ()):
            return {"status": "censored", "reason": "lock_in_window"}
        if symbol in (context.actions.get(day) or {}):
            return {"status": "censored", "reason": "action_in_window"}
    exit_open = _bar_value(context, symbol, exit_day, "open")
    if exit_open is None:
        return {"status": "censored", "reason": "missing_exit_open"}
    qty = int(entry["filled_qty"])
    sell_value = D(str(exit_open)) * qty
    sell_fees = delivery_costs.delivery_charges(
        sell_value, "SELL", debit=True, quantity=qty
    )
    net_value = sell_value - sum(sell_fees.values()) - sell_value * stress
    buy_cost = entry["buy_cost"]
    net_return = 100.0 * (float(net_value) - float(buy_cost)) / float(buy_cost)
    # Downside path uses session closes from entry close through the session
    # before exit; entry open is the initial peak.
    peak = float(entry["entry_open"])
    worst_close = 0.0
    max_drawdown = 0.0
    path_missing = False
    for idx in range(entry_idx, exit_idx):
        close = _bar_value(context, symbol, days[idx], "close")
        if close is None:
            path_missing = True
            continue
        worst_close = min(
            worst_close, 100.0 * (close / float(entry["entry_open"]) - 1.0)
        )
        peak = max(peak, close)
        max_drawdown = max(max_drawdown, 100.0 * (1.0 - close / peak))
    return {
        "status": "observed",
        "reason": None,
        "net_return_pct": net_return,
        "worst_close_return_pct": worst_close,
        "max_drawdown_during_hold_pct": max_drawdown,
        "path_missing": path_missing,
        "partial_fill": bool(entry["partial_fill"]),
    }


def _evening_weighted_stats(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Distribution over observed rows with each decision evening equally weighted."""
    if not rows:
        return {
            "observations": 0,
            "evenings": 0,
            "average_observations_per_evening": None,
            "mean_return_pct": None,
            "median_return_pct": None,
            "win_rate_pct": None,
            "average_winner_pct": None,
            "average_loser_pct": None,
            "worst_5pct_mean_return_pct": None,
            "p05_return_pct": None,
            "mean_excluding_top_1pct": None,
            "mean_excluding_top_5pct": None,
            "positive_tail_top_5_symbols_share_pct": None,
        }
    by_evening: dict[int, list[float]] = defaultdict(list)
    for row in rows:
        by_evening[int(row["day_index"])].append(float(row["value"]))
    evening_values = [by_evening[day] for day in sorted(by_evening)]
    evening_means = [mean(values) for values in evening_values]
    evening_win_rates = [
        100.0 * sum(value > 0 for value in values) / len(values)
        for values in evening_values
    ]
    average_winners: list[float] = []
    average_losers: list[float] = []
    worst_five: list[float] = []
    trimmed_one: list[float] = []
    trimmed_five: list[float] = []
    for values in evening_values:
        ordered = sorted(values)
        n = len(ordered)
        wins = [value for value in ordered if value > 0]
        losses = [value for value in ordered if value < 0]
        if wins:
            average_winners.append(mean(wins))
        if losses:
            average_losers.append(mean(losses))
        tail_n = max(1, (n + 19) // 20)
        worst_five.append(mean(ordered[:tail_n]))
        top_one = max(1, (n + 99) // 100)
        if n > top_one:
            trimmed_one.append(mean(ordered[:-top_one]))
        if n > tail_n:
            trimmed_five.append(mean(ordered[:-tail_n]))
    sorted_means = sorted(evening_means)
    p05_index = min(len(sorted_means) - 1, max(0, int(0.05 * (len(sorted_means) - 1))))
    positive_by_symbol: dict[str, float] = defaultdict(float)
    for row in rows:
        value = float(row["value"])
        if value > 0:
            positive_by_symbol[str(row.get("symbol", ""))] += value
    positive_total = sum(positive_by_symbol.values())
    top_symbols = sum(sorted(positive_by_symbol.values(), reverse=True)[:5])
    return {
        "observations": len(rows),
        "evenings": len(evening_values),
        "average_observations_per_evening": len(rows) / len(evening_values),
        "mean_return_pct": mean(evening_means),
        "median_return_pct": median(evening_means),
        "win_rate_pct": mean(evening_win_rates),
        "average_winner_pct": mean(average_winners) if average_winners else None,
        "average_loser_pct": mean(average_losers) if average_losers else None,
        "worst_5pct_mean_return_pct": mean(worst_five),
        "p05_return_pct": sorted_means[p05_index],
        "mean_excluding_top_1pct": mean(trimmed_one) if trimmed_one else None,
        "mean_excluding_top_5pct": mean(trimmed_five) if trimmed_five else None,
        "positive_tail_top_5_symbols_share_pct": (
            100.0 * top_symbols / positive_total if positive_total > 0 else None
        ),
    }


def _evening_row_average(rows: list[dict[str, Any]], key: str) -> float | None:
    by_evening: dict[int, list[float]] = defaultdict(list)
    for row in rows:
        if row.get(key) is not None:
            by_evening[int(row["day_index"])].append(float(row[key]))
    if not by_evening:
        return None
    return mean(mean(values) for _day, values in sorted(by_evening.items()))


def _group_members(record: dict[str, Any], group: str) -> list[str]:
    if group == "final_shortlist":
        return list(record["shortlist"])
    if group == "next_10_eligible_alternatives":
        return list(record["next_10"])
    if group == "raw_rank_1_10":
        return list(record["raw_rank_1_10"])
    if group == "raw_rank_11_20":
        return list(record["raw_rank_11_20"])
    if group == "raw_rank_21_50":
        return list(record["raw_rank_21_50"])
    if group == "raw_industry_displaced_top50":
        return [row["symbol"] for row in record["displaced_by_industry"]]
    raise ValueError(f"unknown group {group}")


def _validated_issuer_map(context: allocation.RotationContext) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for symbol, isin in context.security_ids.items():
        try:
            mapping[symbol] = pooled.issuer_code(isin)
        except ValueError as exc:
            raise ValueError(f"unvalidated issuer identity for {symbol}") from exc
    return mapping


class _GroupAccumulator:
    def __init__(self, group: str, cost_key: str, horizon: int) -> None:
        self.group = group
        self.cost_key = cost_key
        self.horizon = horizon
        self.rows: list[dict[str, Any]] = []

    def add(
        self,
        *,
        day_index: int,
        year: int,
        regime: str,
        symbol: str,
        issuer: str,
        outcome: dict[str, Any],
        entry: Mapping[str, Any],
    ) -> None:
        status = str(outcome["status"])
        observed = status == "observed"
        self.rows.append(
            {
                "day_index": int(day_index),
                "year": int(year),
                "regime": str(regime),
                "symbol": str(symbol),
                "issuer": str(issuer),
                "status": status,
                "reason": outcome.get("reason"),
                "value": float(outcome["net_return_pct"]) if observed else None,
                "entry_filled": entry.get("status") == "filled",
                "partial_fill": bool(entry.get("partial_fill", False)),
                "reserved_below_close_target": bool(
                    entry.get("reserved_below_close_target", False)
                ),
                "path_missing": bool(outcome.get("path_missing", False)),
                "worst_close": (
                    float(outcome["worst_close_return_pct"]) if observed else None
                ),
                "max_drawdown": (
                    float(outcome["max_drawdown_during_hold_pct"]) if observed else None
                ),
            }
        )

    def finish(self) -> dict[str, Any]:
        rows = self.rows
        observed = [row for row in rows if row["status"] == "observed"]
        observed_input = [
            {
                "day_index": row["day_index"],
                "value": row["value"],
                "symbol": row["symbol"],
            }
            for row in observed
        ]
        stats = _evening_weighted_stats(observed_input)
        by_symbol: dict[str, list[float]] = defaultdict(list)
        by_issuer: dict[str, list[float]] = defaultdict(list)
        for row in observed:
            by_symbol[row["symbol"]].append(float(row["value"]))
            by_issuer[row["issuer"]].append(float(row["value"]))
        n = len(observed)
        filled = [row for row in rows if row["entry_filled"]]
        partial_entries = sum(bool(row["partial_fill"]) for row in filled)
        reserved_below_entries = sum(
            bool(row["reserved_below_close_target"]) for row in filled
        )
        repeated_issuer_observations = sum(
            len(vals) for vals in by_issuer.values() if len(vals) > 1
        )
        by_year: dict[str, Any] = {}
        for year in sorted({row["year"] for row in observed}):
            subset = [row for row in observed if row["year"] == year]
            year_stats = _evening_weighted_stats(
                [
                    {
                        "day_index": row["day_index"],
                        "value": row["value"],
                        "symbol": row["symbol"],
                    }
                    for row in subset
                ]
            )
            year_stats["partial_2026"] = year == 2026
            by_year[str(year)] = year_stats
        by_regime = {
            regime: _evening_weighted_stats(
                [
                    {
                        "day_index": row["day_index"],
                        "value": row["value"],
                        "symbol": row["symbol"],
                    }
                    for row in observed
                    if row["regime"] == regime
                ]
            )
            for regime in sorted({row["regime"] for row in observed})
        }
        selected_days: set[int] = set()
        last_selected = -(10**9)
        for day_index in sorted({int(row["day_index"]) for row in rows}):
            if day_index > last_selected + self.horizon:
                selected_days.add(day_index)
                last_selected = day_index
        non_overlap_rows = [
            row for row in rows if int(row["day_index"]) in selected_days
        ]
        non_overlap_observed = [
            {
                "day_index": row["day_index"],
                "value": row["value"],
                "symbol": row["symbol"],
            }
            for row in non_overlap_rows
            if row["status"] == "observed"
        ]
        non_overlap_stats = _evening_weighted_stats(non_overlap_observed)
        non_overlap_stats.update(
            {
                "window_trials": len(selected_days),
                "status_counts": dict(
                    Counter(row["status"] for row in non_overlap_rows)
                ),
            }
        )
        stats.update(
            {
                "group": self.group,
                "cost_bps": int(self.cost_key),
                "horizon_sessions": self.horizon,
                "status_counts": dict(Counter(row["status"] for row in rows)),
                "missed_reason_counts": dict(
                    Counter(
                        str(row["reason"])
                        for row in rows
                        if row.get("reason") is not None
                    )
                ),
                "filled_entry_observations": len(filled),
                "partial_fill_observations": partial_entries,
                "partial_fill_entries": partial_entries,
                "partial_fill_pct": (
                    100.0 * partial_entries / len(filled) if filled else None
                ),
                "reservation_below_close_target_entries": reserved_below_entries,
                "reservation_below_close_target_pct": (
                    100.0 * reserved_below_entries / len(filled) if filled else None
                ),
                "distinct_symbols": len(by_symbol),
                "average_observations_per_symbol": (
                    n / len(by_symbol) if by_symbol else None
                ),
                "maximum_observations_per_symbol": max(
                    (len(vals) for vals in by_symbol.values()), default=0
                ),
                "distinct_issuers": len(by_issuer),
                "average_observations_per_issuer": (
                    n / len(by_issuer) if by_issuer else None
                ),
                "maximum_observations_per_issuer": max(
                    (len(vals) for vals in by_issuer.values()), default=0
                ),
                "issuers_with_multiple_observations": sum(
                    1 for vals in by_issuer.values() if len(vals) > 1
                ),
                "observations_from_repeat_issuers_pct": (
                    100.0 * repeated_issuer_observations / n if n else None
                ),
                "path_missing_observations": sum(
                    bool(row["path_missing"]) for row in observed
                ),
                "mean_during_hold_worst_close_pct": _evening_row_average(
                    observed, "worst_close"
                ),
                "mean_during_hold_max_drawdown_pct": _evening_row_average(
                    observed, "max_drawdown"
                ),
                "by_year": by_year,
                "by_regime": by_regime,
                "non_overlapping": non_overlap_stats,
            }
        )
        return stats


def analyze_phase1_outcomes(  # noqa: C901
    context: allocation.RotationContext,
    records: list[dict[str, Any]],
    baselines: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """Measure after-cost next-open-to-open returns for every scanner cohort."""
    costs = {"25": Decimal(0), "50": Decimal(25) / 20000}
    issuer_by_symbol = _validated_issuer_map(context)
    accs: dict[tuple[str, str, int], _GroupAccumulator] = {
        (group, cost_key, horizon): _GroupAccumulator(group, cost_key, horizon)
        for group in PHASE1_GROUPS
        for cost_key in costs
        for horizon in HORIZONS
    }
    entry_caches: dict[str, dict[tuple[str, int, str], dict[str, Any]]] = {
        cost: {} for cost in costs
    }
    matched_gap_records: dict[str, dict[int, list[dict[str, Any]]]] = {
        cost: {horizon: [] for horizon in HORIZONS} for cost in costs
    }
    matched_unmatched: dict[str, dict[int, dict[str, int]]] = {
        cost: {
            horizon: {"final_unmatched": 0, "next_unmatched": 0} for horizon in HORIZONS
        }
        for cost in costs
    }
    split_rows: dict[str, dict[int, dict[str, list[dict[str, Any]]]]] = {
        cost: {horizon: {"new_entry": [], "addition": []} for horizon in HORIZONS}
        for cost in costs
    }
    for i, record in enumerate(records):
        if not record["valid"]:
            continue
        day = record["day"]
        regime = str(context.regimes[day][0])
        year = day.year
        liquidity_ranked = sorted(
            record["raw_ranking"],
            key=lambda sym: (float(context.prior_reference(sym, day)), sym),
        )
        liquidity_bucket = {
            sym: min(4, idx * 5 // max(1, len(liquidity_ranked)))
            for idx, sym in enumerate(liquidity_ranked)
        }
        group_members = {
            group: _group_members(record, group) for group in PHASE1_GROUPS
        }
        union_symbols = sorted(set().union(*map(set, group_members.values())))
        for cost_key, stress in costs.items():
            baseline = baselines[cost_key]
            cache = entry_caches[cost_key]
            entries: dict[str, dict[str, Any]] = {}
            outcomes: dict[tuple[str, int], dict[str, Any]] = {}
            for symbol in union_symbols:
                entry = _entry_state(
                    context,
                    symbol=symbol,
                    decision_day=day,
                    baseline_curve=baseline["replay"].curve,
                    decision_idx=i,
                    stress=stress,
                    cache=cache,
                    cost_key=cost_key,
                )
                entries[symbol] = entry
                entry_with_symbol = {**entry, "symbol": symbol}
                for horizon in HORIZONS:
                    outcomes[(symbol, horizon)] = _outcome_for_horizon(
                        context,
                        entry_with_symbol,
                        decision_idx=i,
                        horizon=horizon,
                        stress=stress,
                    )
            for group in PHASE1_GROUPS:
                for symbol in group_members[group]:
                    for horizon in HORIZONS:
                        outcome = outcomes[(symbol, horizon)]
                        acc = accs[(group, cost_key, horizon)]
                        acc.add(
                            day_index=i,
                            year=year,
                            regime=regime,
                            symbol=symbol,
                            issuer=issuer_by_symbol.get(symbol, symbol),
                            outcome=outcome,
                            entry=entries[symbol],
                        )
                        if (
                            group == "final_shortlist"
                            and outcome["status"] == "observed"
                        ):
                            bucket = (
                                "addition"
                                if symbol in baseline["holdings_by_day"][i]
                                else "new_entry"
                            )
                            split_rows[cost_key][horizon][bucket].append(
                                {
                                    "day_index": i,
                                    "value": float(outcome["net_return_pct"]),
                                    "symbol": symbol,
                                }
                            )
            for horizon in HORIZONS:
                final_obs = {
                    symbol: float(outcomes[(symbol, horizon)]["net_return_pct"])
                    for symbol in group_members["final_shortlist"]
                    if outcomes[(symbol, horizon)]["status"] == "observed"
                }
                next_obs = {
                    symbol: float(outcomes[(symbol, horizon)]["net_return_pct"])
                    for symbol in group_members["next_10_eligible_alternatives"]
                    if outcomes[(symbol, horizon)]["status"] == "observed"
                }
                cells: dict[tuple[str, int], dict[str, list[float]]] = defaultdict(
                    lambda: {"final": [], "next": []}
                )
                for source, mapping in (("final", final_obs), ("next", next_obs)):
                    for symbol, value in mapping.items():
                        cell = (
                            str(context.sectors.get(symbol, "Unknown")),
                            liquidity_bucket.get(symbol, 4),
                        )
                        cells[cell][source].append(value)
                for cell, values in cells.items():
                    if values["final"] and values["next"]:
                        matched_gap_records[cost_key][horizon].append(
                            {
                                "day_index": i,
                                "cell": cell,
                                "gap": mean(values["final"]) - mean(values["next"]),
                            }
                        )
                    elif values["final"]:
                        matched_unmatched[cost_key][horizon]["final_unmatched"] += len(
                            values["final"]
                        )
                    elif values["next"]:
                        matched_unmatched[cost_key][horizon]["next_unmatched"] += len(
                            values["next"]
                        )
    stats = {
        group: {
            cost_key: {
                str(horizon): accs[(group, cost_key, horizon)].finish()
                for horizon in HORIZONS
            }
            for cost_key in costs
        }
        for group in PHASE1_GROUPS
    }
    matched_summary: dict[str, Any] = {}
    for cost_key in costs:
        matched_summary[cost_key] = {}
        for horizon in HORIZONS:
            records_for_horizon = matched_gap_records[cost_key][horizon]
            by_cell: dict[tuple[str, int], list[float]] = defaultdict(list)
            by_evening: dict[int, list[float]] = defaultdict(list)
            for gap_record in records_for_horizon:
                by_cell[gap_record["cell"]].append(float(gap_record["gap"]))
                by_evening[int(gap_record["day_index"])].append(
                    float(gap_record["gap"])
                )
            cell_means = {cell: mean(gaps) for cell, gaps in sorted(by_cell.items())}
            evening_means = [
                mean(by_evening[day_index]) for day_index in sorted(by_evening)
            ]
            matched_summary[cost_key][str(horizon)] = {
                "matched_distinct_cells": len(by_cell),
                "matched_cell_days": len(records_for_horizon),
                "matched_evenings": len(evening_means),
                "mean_final_minus_next_pp": (
                    mean(evening_means) if evening_means else None
                ),
                "median_final_minus_next_pp": (
                    median(evening_means) if evening_means else None
                ),
                "cell_equal_weight_mean_final_minus_next_pp": (
                    mean(cell_means.values()) if cell_means else None
                ),
                "cells_final_ahead": sum(gap > 0 for gap in cell_means.values()),
                "cell_days_final_ahead": sum(
                    gap_record["gap"] > 0 for gap_record in records_for_horizon
                ),
                "final_unmatched": matched_unmatched[cost_key][horizon][
                    "final_unmatched"
                ],
                "next_unmatched": matched_unmatched[cost_key][horizon][
                    "next_unmatched"
                ],
            }
    return {
        "definitions": {
            "entry": "next executable open after decision close i (session i+1)",
            "exit": "open of session i+1+H for H=5,10,20",
            "costs": "modeled Angel One delivery tariff at 25/50 bps scenarios; 2.5% of baseline R4 decision-close NAV per stock slot, buy-limit 3% above decision close, 0.5% prior traded value participation cap",
            "fillability": "whole-share budget, limit gap, participation cap, lock and corporate-action windows classified separately; partial fill means filled quantity below reserved quantity across all filled entries regardless of later horizon censoring; reservation below the naive close-price target from fee/limit buffers is reported separately and is not a partial fill",
            "weighting": "each valid decision evening weighted equally: each evening's mean return, win rate, average winner/loser, 5% worst tail and top-tail-trimmed means are computed first, then averaged across evenings; median and p05 are over evening means; sample sizes still report symbol observations and evenings; per-evening tail counts use max(1, ceil(n*0.05)) for worst 5% and max(1, ceil(n*0.01)) for top 1%, so a 10-name evening trims one name and top-1%/top-5% trimmed means coincide; last decision evening emits censored/end_of_sample rows rather than being dropped",
            "matched": "final shortlist minus next ten eligible alternatives within the same decision day and dated industry x prior-traded-value liquidity quintile cell; headline is equal-evening mean of per-evening mean cell gaps, alongside cell-equal mean, distinct cells, matched cell-days, matched evenings, cell-days ahead and unmatched observations",
            "first_appearance": "decision-evening shortlist/order appearance is recorded in evening_records and aligned with next-session fills/missed entries; this milestone does not estimate a separate intraday first-appearance timing statistic and makes no latency claim",
            "censor_reconcile": "each phase1 group status_counts includes the final decision evening's selected rows as censored/end_of_sample, reconciling group rows to funnel selected_shortlist counts",
            "partial_2026": "2026 year buckets are partial through 14 December and flagged partial_2026=true",
        },
        "groups": stats,
        "final_shortlist_new_vs_addition": {
            cost_key: {
                str(horizon): {
                    bucket: _evening_weighted_stats(rows)
                    for bucket, rows in split_rows[cost_key][horizon].items()
                }
                for horizon in HORIZONS
            }
            for cost_key in costs
        },
        "matched_industry_liquidity": matched_summary,
    }


# ---------------------------------------------------------------------------
# Frozen next-experiment scanner arms and isolated portfolio accounts
# ---------------------------------------------------------------------------


def _median_block_strength(bars: Any, i: int) -> float | None:
    if i < 240:
        return None
    values = []
    for block in range(11):
        start = i - 240 + 20 * block
        end = start + 20
        if end > len(bars) - 1:
            return None
        values.append(bars[end].close / bars[start].close - 1.0)
    return median(values)


def build_experiment_arm_records(  # noqa: C901 - frozen arm construction
    context: allocation.RotationContext,
    *,
    arms: tuple[str, ...] = (
        "E1_trend_gate_removed",
        "E2_absolute_rank_only",
        "E3_median_block_strength_rank",
        "E4_volume_confirmation_gate",
    ),
) -> dict[str, list[dict[str, Any]]]:
    """Build frozen single-change scanner arm shortlists/rankings (no account logic)."""
    data, cross, sectors, membership, _ = context.features
    raw = context.panel[0]
    output: dict[str, list[dict[str, Any]]] = {arm: [] for arm in arms}
    for i, day in enumerate(context.days):
        cohort = sorted(study.cohort(data, membership, day))
        base_scores: dict[str, float] = {}
        eligible_base: dict[str, bool] = {}
        eligible_no_trend: dict[str, bool] = {}
        eligible_volume: dict[str, bool] = {}
        median_scores: dict[str, float] = {}
        for symbol in cohort:
            series = data.get(symbol)
            raw_series = raw.get(symbol)
            if series is None:
                continue
            idx = series.date_to_idx.get(day)
            if idx is None:
                continue
            market_index = bisect.bisect_left(cross[0], day)
            if idx < 240 or market_index < 240:
                continue
            if series.bars[idx - 240].session != cross[0][market_index - 240]:
                continue
            bars = series.bars
            if not study.w.passes_common_safety(bars, idx):
                continue
            if (
                raw_series is None
                or raw_series.date_to_idx.get(day) is None
                or raw_series.bars[raw_series.date_to_idx[day]].close < 50
            ):
                continue
            price = bars[idx].close
            trend_ok = price > series.sma200[idx]
            if rotation.close_return_volatility(bars, idx) <= 0:
                continue
            slow = rotation.slow_momentum(bars, idx)
            if slow <= 0:
                continue
            eligible_base[symbol] = trend_ok
            eligible_no_trend[symbol] = True
            base_scores[symbol] = slow
            med = _median_block_strength(bars, idx)
            if med is not None:
                median_scores[symbol] = med
            volumes20 = [bars[j].volume for j in range(idx - 19, idx + 1)]
            volumes60 = [bars[j].volume for j in range(idx - 79, idx - 19)]
            volume_ok = sum(volumes20) / 20.0 > sum(volumes60) / 60.0
            eligible_volume[symbol] = trend_ok and volume_ok
        base_eligible = {s for s, ok in eligible_base.items() if ok}
        no_trend_eligible = set(eligible_no_trend)
        volume_eligible = {s for s, ok in eligible_volume.items() if ok}
        median_eligible = {s for s in base_eligible if s in median_scores}
        if "E1_trend_gate_removed" in output:
            rank_map = rotation.peer_relative_rank(
                {s: base_scores[s] for s in no_trend_eligible}, sectors
            )
            raw_order = sorted(rank_map, key=lambda s: (-rank_map[s], s))
            output["E1_trend_gate_removed"].append(
                _experiment_record(context, i, day, raw_order, sectors)
            )
        if "E2_absolute_rank_only" in output:
            percentiles = rotation.percentiles(
                {s: base_scores[s] for s in base_eligible}
            )
            raw_order = sorted(percentiles, key=lambda s: (-percentiles[s], s))
            output["E2_absolute_rank_only"].append(
                _experiment_record(context, i, day, raw_order, sectors)
            )
        if "E3_median_block_strength_rank" in output:
            median_map = rotation.peer_relative_rank(
                {s: median_scores[s] for s in median_eligible}, sectors
            )
            raw_order = sorted(median_map, key=lambda s: (-median_map[s], s))
            output["E3_median_block_strength_rank"].append(
                _experiment_record(context, i, day, raw_order, sectors)
            )
        if "E4_volume_confirmation_gate" in output:
            rank_map = rotation.peer_relative_rank(
                {s: base_scores[s] for s in volume_eligible}, sectors
            )
            raw_order = sorted(rank_map, key=lambda s: (-rank_map[s], s))
            output["E4_volume_confirmation_gate"].append(
                _experiment_record(context, i, day, raw_order, sectors)
            )
    return output


def _experiment_record(
    context: allocation.RotationContext,
    i: int,
    day: date,
    raw_order: list[str],
    sectors: Mapping[str, str],
) -> dict[str, Any]:
    selected: list[str] = []
    counts: Counter[str] = Counter()
    sector_counts: Counter[str] = Counter()
    for symbol in raw_order:
        label = sectors.get(symbol)
        if not label:
            counts["missing_classification"] += 1
            continue
        if sector_counts[label] >= 2:
            counts["industry_cap_excluded"] += 1
            continue
        sector_counts[label] += 1
        if len(selected) < 10:
            selected.append(symbol)
    counts["raw_ranking"] = len(raw_order)
    counts["shortlist"] = len(selected)
    counts["beyond_ten_name_shortlist"] = max(
        0,
        len(raw_order)
        - len(selected)
        - counts.get("missing_classification", 0)
        - counts.get("industry_cap_excluded", 0),
    )
    return {
        "index": i,
        "day": day,
        "valid": True,
        "raw_ranking": raw_order,
        "shortlist": selected,
        "counts": dict(counts),
    }


def orders_for_arm(
    context: allocation.RotationContext, arm_records: list[dict[str, Any]]
) -> tuple[dict[int, Any], dict[int, list[str]]]:
    orders: dict[int, Any] = {}
    rankings: dict[int, list[str]] = {}
    for i, record in enumerate(arm_records):
        day = record["day"]
        scale = 0.5 if context.cross[4][day] < 50 else 1.0
        orders[i] = {"breadth": dict.fromkeys(record["shortlist"], scale / 10.0)}
        rankings[i] = list(record["raw_ranking"])
    return orders, rankings


def run_custom_portfolio(
    context: allocation.RotationContext,
    *,
    orders: Mapping[int, Any],
    rankings: Mapping[int, list[str]],
    cost_bps: int,
    target_scale: float = 1.0,
) -> allocation.ReplayResult:
    """Run the unchanged engine with a specified scanner ranking/target scale."""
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
            rankings,
            context.indices,
            context.sectors,
            flags,
            announced=context.announced if context.panel_kind == "corrected" else None,
        )

        def review(day: date, book: dict[str, int], weights: dict[str, float]) -> Any:
            result = base_review(day, book, weights)
            if target_scale != 1.0:
                result = {key: value * target_scale for key, value in result.items()}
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
            budget = precommitted.LiquidityBudget(context.prior_reference, 0.005)
            guard = None
            extra_kwargs = {"delivery_capacity_v2": False}
        curve, fills = research.matrix_account(
            panel_run,
            features,
            {},
            orders,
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


def portfolio_metrics(
    context: allocation.RotationContext, replay: allocation.ReplayResult, cost_bps: int
) -> dict[str, Any]:
    compact = allocation.compact_account_metrics(context, replay, cost_bps=cost_bps)
    perf = compact["performance"]
    util = compact["utilization_extended"]
    holdings = compact["holdings"]
    costs = compact["costs"]
    return {
        "ending_equity_inr": compact["ending_equity_inr"],
        "net_cagr_pct": compact["net_cagr_pct"],
        "win_rate_pct": compact["win_rate_pct"],
        "max_drawdown_pct": compact["max_drawdown_pct"],
        "mean_exposure_pct": compact["mean_exposure_pct"],
        "median_exposure_pct": compact["median_exposure_pct"],
        "minimum_invested_pct": util["minimum_invested_pct"],
        "maximum_invested_pct": util["maximum_invested_pct"],
        "sessions_95_100_pct": util["sessions_95_100_pct"],
        "sessions_90_95_pct": util["sessions_90_95_pct"],
        "sessions_75_90_pct": util["sessions_75_90_pct"],
        "sessions_below_75_pct": util["sessions_below_75_pct"],
        "time_to_first_95_sessions": util["time_to_first_95_sessions"],
        "longest_below_95_sessions": util["longest_below_95_sessions"],
        "mean_cash_unavailable_to_rotation_pct": util[
            "mean_cash_unavailable_to_rotation_pct"
        ],
        "mean_same_open_sale_proceeds_settlement_proxy_pct": util[
            "mean_same_open_sale_proceeds_settlement_proxy_pct"
        ],
        "mean_planned_target_exposure_pct": util["mean_planned_target_exposure_pct"],
        "fees_inr": compact["fees_inr"],
        "turnover_inr": compact["turnover_inr"],
        "annualized_turnover_x_average_portfolio": costs[
            "annualized_turnover_x_average_portfolio"
        ],
        "transaction_costs_pct_average_equity": costs[
            "transaction_costs_pct_average_equity"
        ],
        "closed_round_trips": compact["closed_round_trips"],
        "expectancy_per_trade_inr": perf["expectancy_per_trade_inr"],
        "average_winning_trade_inr": perf["average_winning_trade_inr"],
        "average_losing_trade_inr": perf["average_losing_trade_inr"],
        "reward_to_risk_ratio": perf["reward_to_risk_ratio"],
        "sharpe_ratio_rf0": perf["sharpe_ratio_rf0"],
        "sortino_ratio_rf0": perf["sortino_ratio_rf0"],
        "calmar_ratio": perf["calmar_ratio"],
        "annualized_volatility_pct": perf["annualized_volatility_pct"],
        "profit_factor": perf["profit_factor"],
        "positive_years": perf["positive_years"],
        "worst_annual_return_pct": perf["worst_annual_return_pct"],
        "best_annual_return_pct": perf["best_annual_return_pct"],
        "median_annual_return_pct": perf["median_annual_return_pct"],
        "annual_return_pct": perf["annual_return_pct"],
        "performance_excluding_2021": perf["performance_excluding_2021"],
        "rolling_returns": perf["rolling_returns"],
        "maximum_unique_companies_held": holdings["maximum_unique_companies_held"],
        "average_unique_companies_held": holdings["average_unique_companies_held"],
        "maximum_allocation_positions_held": holdings[
            "maximum_allocation_positions_held"
        ],
        "maximum_company_concentration_pct": holdings[
            "maximum_company_concentration_pct"
        ],
        "maximum_sector_and_industry_proxy_concentration_pct": holdings[
            "maximum_sector_and_industry_proxy_concentration_pct"
        ],
        "drawdown_peak": perf["drawdown_peak"],
        "drawdown_trough": perf["drawdown_trough"],
        "drawdown_recovery": perf["drawdown_recovery"],
        "drawdown_peak_to_trough_sessions": perf["drawdown_peak_to_trough_sessions"],
        "drawdown_peak_to_recovery_sessions": perf[
            "drawdown_peak_to_recovery_sessions"
        ],
        "drawdown_trough_to_recovery_sessions": perf[
            "drawdown_trough_to_recovery_sessions"
        ],
        "top_drawdown_episodes": perf["top_drawdown_episodes"],
        "recovery": compact["recovery"],
        "reconciliation": {
            "monthly": compact["reconciliation"]["monthly_matches_ending_equity"],
            "annual": compact["reconciliation"]["annual_matches_ending_equity"],
        },
        "nav_sha256": compact["nav_sha256"],
        "fills_sha256": compact["fills_sha256"],
    }


def evaluate_scanner_arm_outcomes(
    context: allocation.RotationContext,
    arm_records: list[dict[str, Any]],
    baselines: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """Final-shortlist after-cost outcomes for one experimental scanner arm."""
    costs = {"25": Decimal(0), "50": Decimal(25) / 20000}
    issuer_by_symbol = _validated_issuer_map(context)
    accs = {
        (cost_key, horizon): _GroupAccumulator("final_shortlist", cost_key, horizon)
        for cost_key in costs
        for horizon in HORIZONS
    }
    caches: dict[str, dict[tuple[str, int, str], dict[str, Any]]] = {
        cost: {} for cost in costs
    }
    funnel = Counter()
    valid_full = 0
    for i, record in enumerate(arm_records):
        funnel.update(record.get("counts", {}))
        if len(record.get("shortlist", [])) == 10:
            valid_full += 1
        day = record["day"]
        regime = str(context.regimes[day][0])
        for cost_key, stress in costs.items():
            baseline = baselines[cost_key]
            cache = caches[cost_key]
            for symbol in record.get("shortlist", []):
                entry = _entry_state(
                    context,
                    symbol=symbol,
                    decision_day=day,
                    baseline_curve=baseline["replay"].curve,
                    decision_idx=i,
                    stress=stress,
                    cache=cache,
                    cost_key=cost_key,
                )
                entry_with_symbol = {**entry, "symbol": symbol}
                for horizon in HORIZONS:
                    outcome = _outcome_for_horizon(
                        context,
                        entry_with_symbol,
                        decision_idx=i,
                        horizon=horizon,
                        stress=stress,
                    )
                    accs[(cost_key, horizon)].add(
                        day_index=i,
                        year=day.year,
                        regime=regime,
                        symbol=symbol,
                        issuer=issuer_by_symbol.get(symbol, symbol),
                        outcome=outcome,
                        entry=entry,
                    )
    return {
        "valid_full_shortlist_evenings": valid_full,
        "funnel_totals": dict(funnel),
        "outcomes": {
            cost_key: {
                str(horizon): accs[(cost_key, horizon)].finish() for horizon in HORIZONS
            }
            for cost_key in costs
        },
    }


def _mark_at(
    context: allocation.RotationContext, guard: Any, symbol: str, day: date
) -> float | None:
    series = context.panel[0].get(symbol)
    if series is not None:
        idx = series.date_to_idx.get(day)
        if idx is not None:
            return float(series.bars[idx].close)
    if guard is not None:
        try:
            value = float(guard[day][symbol])
            return value if value > 0 else None
        except Exception:
            return None
    return None


def monthly_attribution(  # noqa: C901 - explicit FIFO ledger
    context: allocation.RotationContext,
    replay: allocation.ReplayResult,
    cost_bps: int,
) -> dict[str, Any]:
    """FIFO cost-basis monthly attribution reconciling exactly to NAV change."""
    days = replay.days
    actions = context.filtered_mapping(context.actions, set(days))
    transfers = (
        context.filtered_mapping(context.transfers, set(days))
        if context.panel_kind == "corrected"
        else {}
    )
    guard = replay.guard if context.panel_kind == "corrected" else None
    fills_by_day: dict[date, list[Any]] = defaultdict(list)
    for fill in replay.fills:
        fills_by_day[fill[0]].append(fill)
    ledger: dict[tuple[str, str], Any] = {}
    last_marks: dict[str, float] = {}
    month_groups: dict[str, list[int]] = defaultdict(list)
    for idx, day in enumerate(days):
        month_groups[day.strftime("%Y-%m")].append(idx)
    rows: list[dict[str, Any]] = []
    prev_month_end_nav = float(replay.curve[0])
    # Missed order counters by month from selection events and next-open fills.
    fills_key: Counter[tuple[date, str, str]] = Counter()
    for fill in replay.fills:
        if fill[3] == "BUY":
            fills_key[(fill[0], str(fill[7]), fill[2])] += int(fill[4])
    day_index = {day: i for i, day in enumerate(days)}
    missed_by_month: dict[str, Counter[str]] = defaultdict(Counter)
    for event in replay.selection_events:
        review = event.get("review")
        if not isinstance(review, date) or review not in day_index:
            continue
        idx = day_index[review]
        next_day = days[idx + 1] if idx + 1 < len(days) else None
        month = review.strftime("%Y-%m")
        sleeve = str(event.get("sleeve"))
        for symbol, requested in (event.get("requested") or {}).items():
            reserved = int((event.get("reserved") or {}).get(symbol, 0))
            if next_day is None:
                if int(requested) > 0:
                    missed_by_month[month]["end_of_sample_censored_orders"] += 1
                continue
            actual = fills_key[(next_day, sleeve, symbol)]
            if reserved <= 0:
                missed_by_month[month]["unfunded_requested_orders"] += 1
            elif actual <= 0:
                missed_by_month[month]["unfilled_reserved_orders"] += 1
            elif actual < reserved:
                missed_by_month[month]["partial_next_open_orders"] += 1
            if requested > reserved:
                missed_by_month[month]["reservation_clipped_orders"] += 1
    for month, indices in sorted(month_groups.items()):
        month_days = [days[idx] for idx in indices]
        month_start_nav = prev_month_end_nav
        start_unrealized_existing = 0.0
        for (_sleeve, symbol), lots in ledger.items():
            for lot in lots:
                if lot["qty"] <= 1e-9:
                    continue
                mark = last_marks.get(symbol)
                if mark is not None:
                    start_unrealized_existing += lot["qty"] * mark - lot["gross_cost"]
        realized_new = 0.0
        realized_existing = 0.0
        fees_month = 0.0
        for idx in indices:
            day = days[idx]
            for symbol, multiplier in (actions.get(day) or {}).items():
                factor = float(multiplier)
                for (_sleeve, sym), lots in ledger.items():
                    if sym == symbol:
                        for lot in lots:
                            lot["qty"] *= factor
            for fill in fills_by_day.get(day, []):
                _d, _phase, symbol, side, qty, price, fee, sleeve_raw = fill
                sleeve = str(sleeve_raw)
                key = (sleeve, symbol)
                qty_f = float(qty)
                price_f = float(price)
                fee_f = float(fee)
                fees_month += fee_f
                if side == "BUY":
                    lots = ledger.setdefault(key, deque())
                    lots.append(
                        {
                            "qty": qty_f,
                            "gross_cost": qty_f * price_f,
                            "month": month,
                        }
                    )
                elif side == "SELL":
                    lots = ledger.get(key)
                    if not lots:
                        raise ValueError(f"monthly attribution sell from flat {key}")
                    remaining = qty_f
                    while remaining > 1e-9:
                        if not lots:
                            raise ValueError(f"monthly attribution oversell {key}")
                        lot = lots[0]
                        take = min(remaining, lot["qty"])
                        portion = (
                            lot["gross_cost"] * (take / lot["qty"])
                            if lot["qty"]
                            else 0.0
                        )
                        portion_proceeds = take * price_f
                        if lot["month"] == month:
                            realized_new += portion_proceeds - portion
                        else:
                            realized_existing += portion_proceeds - portion
                        lot["qty"] -= take
                        lot["gross_cost"] -= portion
                        remaining -= take
                        if lot["qty"] <= 1e-9:
                            lots.popleft()
                    if not lots:
                        ledger.pop(key, None)
                else:
                    raise ValueError("invalid fill side in monthly attribution")
            for old, new in (transfers.get(day) or {}).items():
                for sleeve in {s for s, _ in list(ledger)}:
                    src = (sleeve, old)
                    if src in ledger:
                        dst = (sleeve, new)
                        dst_lots = ledger.setdefault(dst, deque())
                        dst_lots.extend(ledger.pop(src))
            for (_sleeve, symbol), _lots in list(ledger.items()):
                mark = _mark_at(context, guard, symbol, day)
                if mark is not None:
                    last_marks[symbol] = mark
        # Month-end marks and unrealized split.
        end_unreal_new = 0.0
        end_unreal_existing = 0.0
        for (_sleeve, symbol), lots in ledger.items():
            mark = last_marks.get(symbol)
            if mark is None:
                mark = _mark_at(context, guard, symbol, month_days[-1])
            if mark is None:
                raise ValueError(f"missing month-end mark {symbol} {month}")
            for lot in lots:
                unreal = lot["qty"] * mark - lot["gross_cost"]
                if lot["month"] == month:
                    end_unreal_new += unreal
                else:
                    end_unreal_existing += unreal
        month_end_nav = float(replay.curve[indices[-1] + 1])
        existing_component = realized_existing + (
            end_unreal_existing - start_unrealized_existing
        )
        new_component = realized_new + end_unreal_new
        fees_component = -fees_month
        residual = (month_end_nav - month_start_nav) - (
            existing_component + new_component + fees_component
        )
        if abs(residual) > 0.05:
            raise ValueError(
                f"monthly attribution does not reconcile for {month}: {residual}"
            )
        rows.append(
            {
                "month": month,
                "partial": month == "2026-12",
                "nav_start_inr": month_start_nav,
                "nav_end_inr": month_end_nav,
                "nav_change_inr": month_end_nav - month_start_nav,
                "existing_holdings_component_inr": existing_component,
                "new_purchases_component_inr": new_component,
                "realized_existing_gross_inr": realized_existing,
                "realized_new_gross_inr": realized_new,
                "unrealized_change_existing_inr": end_unreal_existing
                - start_unrealized_existing,
                "unrealized_new_end_inr": end_unreal_new,
                "fees_inr": fees_month,
                "residual_inr": residual,
                "missed_order_counts": dict(missed_by_month.get(month, {})),
            }
        )
        prev_month_end_nav = month_end_nav
    losing = [row for row in rows if row["nav_change_inr"] < 0]
    total = {
        "months": len(rows),
        "losing_months": len(losing),
        "losing_months_existing_component_inr": sum(
            row["existing_holdings_component_inr"] for row in losing
        ),
        "losing_months_new_purchases_component_inr": sum(
            row["new_purchases_component_inr"] for row in losing
        ),
        "losing_months_fees_inr": sum(row["fees_inr"] for row in losing),
        "losing_months_realized_existing_inr": sum(
            row["realized_existing_gross_inr"] for row in losing
        ),
        "losing_months_realized_new_inr": sum(
            row["realized_new_gross_inr"] for row in losing
        ),
        "max_abs_residual_inr": max(abs(row["residual_inr"]) for row in rows),
    }
    return {"cost_bps": cost_bps, "months": rows, "losing_summary": total}


def _parse_trip_day(value: Any) -> date | None:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def winner_loser_conditions(  # noqa: C901 - explicit entry/exit audit
    context: allocation.RotationContext,
    records: list[dict[str, Any]],
    baseline_replay: allocation.ReplayResult,
    cost_bps: int,
) -> dict[str, Any]:
    """Pre-entry and pre-exit conditions of winning versus losing closed trips."""
    days = context.days
    index = {day: i for i, day in enumerate(days)}
    trips = allocation.closed_trips(context, baseline_replay)
    states = pooled.reference_states(days, context.daily_reference_curves[cost_bps])[
        "states"
    ]
    data = context.features[0]
    # Precompute shortlist streak per (day_index, symbol) is unnecessary: count
    # backwards from the decision close for each trip entry.
    rows: list[dict[str, Any]] = []
    for trip in trips:
        entry = trip.get("entry")
        exit_ = trip.get("exit")
        entry_day = _parse_trip_day(entry)
        exit_day = _parse_trip_day(exit_)
        if entry_day is None or exit_day is None:
            continue
        if entry_day not in index or exit_day not in index:
            continue
        entry_fill_idx = index[entry_day]
        exit_fill_idx = index[exit_day]
        decision_entry = entry_fill_idx - 1
        decision_exit = exit_fill_idx - 1
        if decision_entry < 0 or decision_exit < 0:
            continue
        symbol = str(trip["symbol"])
        record = records[decision_entry]
        raw = record["raw_ranking"]
        raw_rank = raw.index(symbol) + 1 if symbol in raw else None
        streak = 0
        cursor = decision_entry
        while cursor >= 0 and symbol in set(records[cursor]["shortlist"]):
            streak += 1
            cursor -= 1
        entry_decision_day = days[decision_entry]
        exit_decision_day = days[decision_exit]
        series = data.get(symbol)
        exit_idx = series.date_to_idx.get(exit_decision_day) if series else None
        close_above_sma = None
        return_20 = None
        if series and exit_idx is not None:
            close = float(series.bars[exit_idx].close)
            sma_value = (
                series.sma200[exit_idx] if exit_idx < len(series.sma200) else None
            )
            if sma_value is not None:
                close_above_sma = close > float(sma_value)
            if exit_idx >= 20:
                prev = float(series.bars[exit_idx - 20].close)
                return_20 = 100.0 * (close / prev - 1.0) if prev > 0 else None
        rows.append(
            {
                "symbol": symbol,
                "entry": entry,
                "exit": exit_,
                "net_pnl": float(trip["net_pnl"]),
                "winner": float(trip["net_pnl"]) > 0,
                "entry_decision": str(entry_decision_day),
                "exit_decision": str(exit_decision_day),
                "entry_regime": str(context.regimes[entry_decision_day][0]),
                "entry_volatility_state": (
                    states.get(entry_decision_day)
                    if states.get(entry_decision_day) is not None
                    else "warmup"
                ),
                "entry_raw_rank": raw_rank,
                "entry_shortlist_streak": streak,
                "exit_close_above_sma200": close_above_sma,
                "exit_trailing_20_session_return_pct": return_20,
                "holding_calendar_days": (exit_day - entry_day).days + 1,
            }
        )

    def summarize(rows_subset: list[dict[str, Any]]) -> dict[str, Any]:
        if not rows_subset:
            return {"trips": 0}
        ranks = [
            r["entry_raw_rank"] for r in rows_subset if r["entry_raw_rank"] is not None
        ]
        streaks = [r["entry_shortlist_streak"] for r in rows_subset]
        exit_flags = [
            r["exit_close_above_sma200"]
            for r in rows_subset
            if r["exit_close_above_sma200"] is not None
        ]
        exit_returns = [
            r["exit_trailing_20_session_return_pct"]
            for r in rows_subset
            if r["exit_trailing_20_session_return_pct"] is not None
        ]
        return {
            "trips": len(rows_subset),
            "net_pnl_inr": sum(r["net_pnl"] for r in rows_subset),
            "entry_regime_counts": dict(
                Counter(r["entry_regime"] for r in rows_subset)
            ),
            "entry_volatility_counts": dict(
                Counter(r["entry_volatility_state"] for r in rows_subset)
            ),
            "entry_raw_rank_median": median(ranks) if ranks else None,
            "entry_raw_rank_mean": mean(ranks) if ranks else None,
            "entry_shortlist_streak_median": median(streaks) if streaks else None,
            "entry_shortlist_streak_mean": mean(streaks) if streaks else None,
            "exit_close_above_sma200_pct": (
                100.0 * sum(bool(x) for x in exit_flags) / len(exit_flags)
                if exit_flags
                else None
            ),
            "exit_trailing_20_session_return_median_pct": (
                median(exit_returns) if exit_returns else None
            ),
            "holding_calendar_days_median": median(
                [r["holding_calendar_days"] for r in rows_subset]
            ),
        }

    winners = [r for r in rows if r["winner"]]
    losers = [r for r in rows if not r["winner"]]
    return {
        "cost_bps": cost_bps,
        "all": summarize(rows),
        "winners": summarize(winners),
        "losers": summarize(losers),
        "rows_sample_note": "closed instrument-wide flat-to-flat trips from main rotation accounting; grouped by net P&L sign",
    }


def filter_discard_audit(  # noqa: C901 - explicit discarded-trip audit
    context: allocation.RotationContext,
    baseline_records: list[dict[str, Any]],
    arm_records: Mapping[str, list[dict[str, Any]]],
    baseline_replay: allocation.ReplayResult,
    *,
    cost_bps: int = 25,
) -> dict[str, Any]:
    """How many baseline closed-trip winners/losers each scanner filter discards."""
    index = {day: i for i, day in enumerate(context.days)}
    trips = allocation.closed_trips(context, baseline_replay)
    audit: dict[str, Any] = {}
    for arm, records in arm_records.items():
        counts: Counter[str] = Counter()
        discarded_pnl = 0.0
        discarded_winners_pnl = 0.0
        discarded_losers_pnl = 0.0
        for trip in trips:
            entry = trip.get("entry")
            entry_day = _parse_trip_day(entry)
            if entry_day is None or entry_day not in index:
                continue
            decision_idx = index[entry_day] - 1
            if decision_idx < 0:
                continue
            symbol = str(trip["symbol"])
            pnl = float(trip["net_pnl"])
            if symbol not in baseline_records[decision_idx]["shortlist"]:
                counts["baseline_trip_not_in_baseline_shortlist"] += 1
                continue
            counts["baseline_shortlist_trips"] += 1
            if symbol not in records[decision_idx].get("shortlist", []):
                counts["discarded_trips"] += 1
                discarded_pnl += pnl
                if pnl > 0:
                    counts["discarded_profitable_trips"] += 1
                    discarded_winners_pnl += pnl
                elif pnl < 0:
                    counts["discarded_losing_trips"] += 1
                    discarded_losers_pnl += pnl
            else:
                counts["retained_trips"] += 1
                if pnl > 0:
                    counts["retained_profitable_trips"] += 1
                elif pnl < 0:
                    counts["retained_losing_trips"] += 1
        audit[arm] = {
            "cost_bps": int(cost_bps),
            "counts": dict(counts),
            "discarded_net_pnl_inr": discarded_pnl,
            "discarded_profitable_pnl_inr": discarded_winners_pnl,
            "discarded_losing_pnl_inr": discarded_losers_pnl,
        }
    return audit


def build_evening_records(  # noqa: C901 - explicit evening ledger
    context: allocation.RotationContext,
    records: list[dict[str, Any]],
    baseline: Mapping[str, Any],
) -> list[dict[str, Any]]:
    """Compact per-decision-close record of funnel, rankings, orders and fills."""
    days = context.days
    index = {day: i for i, day in enumerate(days)}
    replay = baseline["replay"]
    events_by_review_day: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for event in replay.selection_events:
        review = event.get("review")
        if isinstance(review, date) and review in index:
            events_by_review_day[index[review]].append(event)
    fills_by_day: dict[int, list[tuple[Any, ...]]] = defaultdict(list)
    for fill in replay.fills:
        fills_by_day[index[fill[0]]].append(tuple(fill))

    def fill_rows(fills: list[tuple[Any, ...]]) -> list[dict[str, Any]]:
        return [
            {
                "sleeve": str(fill[7]),
                "symbol": fill[2],
                "side": fill[3],
                "qty": int(fill[4]),
                "price": float(fill[5]),
                "fee": float(fill[6]),
            }
            for fill in fills
        ]

    out: list[dict[str, Any]] = []
    for i, record in enumerate(records):
        day = days[i]
        next_idx = i + 1
        next_day = days[next_idx] if next_idx < len(days) else None
        next_fills = fills_by_day.get(next_idx, []) if next_day is not None else []
        review_orders = []
        missed_entries = []
        censored_entries = []
        for event in events_by_review_day.get(i, []):
            sleeve = str(event.get("sleeve"))
            requested = dict(event.get("requested") or {})
            reserved = dict(event.get("reserved") or {})
            review_orders.append(
                {
                    "sleeve": sleeve,
                    "held": sorted(event.get("held") or []),
                    "shortlist": list(event.get("shortlist") or []),
                    "requested": requested,
                    "reserved": reserved,
                }
            )
            if next_day is None:
                for symbol, qty in requested.items():
                    censored_entries.append(
                        {
                            "sleeve": sleeve,
                            "symbol": symbol,
                            "requested_qty": int(qty),
                            "reserved_qty": int(reserved.get(symbol, 0)),
                            "status": "censored_end_of_sample",
                        }
                    )
                continue
            for symbol, qty in requested.items():
                actual = sum(
                    int(fill[4])
                    for fill in next_fills
                    if str(fill[7]) == sleeve and fill[2] == symbol and fill[3] == "BUY"
                )
                if actual <= 0:
                    status = (
                        "clipped_before_reservation"
                        if int(reserved.get(symbol, 0)) <= 0
                        else "reserved_unfilled_next_open"
                    )
                    missed_entries.append(
                        {
                            "sleeve": sleeve,
                            "symbol": symbol,
                            "requested_qty": int(qty),
                            "reserved_qty": int(reserved.get(symbol, 0)),
                            "filled_qty": actual,
                            "status": status,
                        }
                    )
                elif actual < int(reserved.get(symbol, 0)):
                    missed_entries.append(
                        {
                            "sleeve": sleeve,
                            "symbol": symbol,
                            "requested_qty": int(qty),
                            "reserved_qty": int(reserved.get(symbol, 0)),
                            "filled_qty": actual,
                            "status": "partial_next_open",
                        }
                    )
        out.append(
            {
                "day": str(day),
                "next_session": str(next_day) if next_day is not None else None,
                "valid": bool(record["valid"]),
                "unknown_reason": record.get("unknown_reason"),
                "funnel_counts": record["counts"],
                "raw_ranking": list(record["raw_ranking"]),
                "shortlist": list(record["shortlist"]),
                "next_10_eligible_alternatives": list(record["next_10"]),
                "displaced_by_industry": list(record["displaced_by_industry"]),
                "holdings_at_close": sorted(baseline["holdings_by_day"][i]),
                "review_orders": review_orders,
                "executed_fills": fill_rows(fills_by_day.get(i, [])),
                "next_open_fills": fill_rows(next_fills),
                "missed_entries": missed_entries,
                "censored_entries": censored_entries,
            }
        )
    return out


def _load_rotation_streak_reference() -> dict[str, Any]:
    path = study.HERE / "selective_rotation_allocations_v1.json"
    if not path.is_file():
        raise FileNotFoundError(
            "missing retained rotation qualification-streak evidence: " + path.name
        )
    raw = json.loads(path.read_text())
    panels = raw.get("panels")
    expected_panels = {
        "corrected_nifty500",
        "symmetric_nifty500",
        "symmetric_nifty200",
    }
    if not isinstance(panels, dict) or set(panels) != expected_panels:
        raise ValueError("rotation evidence panels differ from expected set")
    streak_payload: dict[str, Any] = {}
    for panel_id in sorted(expected_panels):
        panel = panels.get(panel_id)
        if not isinstance(panel, dict):
            raise ValueError(f"invalid rotation panel: {panel_id}")
        streaks = panel.get("qualification_streaks")
        if (
            not isinstance(streaks, dict)
            or not isinstance(streaks.get("buckets"), dict)
            or not streaks["buckets"]
            or not isinstance(streaks.get("total_observations"), int)
        ):
            raise ValueError(
                f"missing rotation qualification-streak buckets: {panel_id}"
            )
        streak_payload[panel_id] = streaks
    streak_digest = hashlib.sha256(
        json.dumps(
            streak_payload,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode()
    ).hexdigest()
    return {
        "source": path.name,
        "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "streak_buckets_sha256": streak_digest,
        "panels": sorted(expected_panels),
        "note": "qualification-streak buckets are retained in the rotation experiment JSON under panels.*.qualification_streaks and reused descriptively; no new streak rule is fit or promoted here",
    }


def _is_sha256(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(ch in "0123456789abcdef" for ch in value)
    )


def _load_corrected_reference_controls() -> dict[str, Any]:  # noqa: C901
    path = study.HERE / "selective_sizing_corrected_comparison_v1.json"
    if not path.is_file():
        raise FileNotFoundError(
            "missing retained corrected reference controls: " + path.name
        )
    raw = json.loads(path.read_text())
    accounts = raw.get("results", {}).get("NIFTY_500", {})
    wanted = (
        "rank-first-daily@0",
        "rank-first-daily@25",
        "selective-sizing-rotating@0",
        "selective-sizing-rotating@25",
        "selective-sizing-pooled@0",
        "selective-sizing-pooled@25",
    )
    missing = sorted(set(wanted) - set(accounts))
    if missing:
        raise ValueError(
            "missing required corrected reference accounts: " + ", ".join(missing)
        )
    for key in wanted:
        row = accounts[key]
        if not isinstance(row, dict):
            raise ValueError(f"invalid corrected reference account: {key}")
        for field in (
            "ending_equity_inr",
            "net_cagr_pct",
            "win_rate_pct",
            "max_drawdown_pct",
            "mean_exposure_pct",
            "fees_inr",
            "turnover_inr",
        ):
            if field not in row:
                raise ValueError(f"missing corrected reference field: {key}.{field}")
        for field in ("nav_sha256", "fills_sha256"):
            if not _is_sha256(row.get(field)):
                raise ValueError(f"invalid corrected reference hash: {key}.{field}")
    v3_v4_pins: dict[str, str] = {}
    for name in (
        "fixed_all_profiles.json",
        "swing-growth-v3.json",
        "swing-growth-v4.json",
    ):
        ref_path = study.HERE / name
        if not ref_path.is_file():
            raise FileNotFoundError(
                "missing retained V3/V4 reference evidence: " + name
            )
        try:
            json.loads(ref_path.read_text())
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid V3/V4 reference JSON: {name}") from exc
        v3_v4_pins[name] = hashlib.sha256(ref_path.read_bytes()).hexdigest()
    return {
        "source": path.name,
        "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "accounts": {
            key: {
                field: accounts[key].get(field)
                for field in (
                    "profile",
                    "universe",
                    "extra_round_trip_bps",
                    "ending_equity_inr",
                    "net_cagr_pct",
                    "win_rate_pct",
                    "max_drawdown_pct",
                    "mean_exposure_pct",
                    "fees_inr",
                    "turnover_inr",
                    "nav_sha256",
                    "fills_sha256",
                )
            }
            for key in wanted
        },
        "v3_v4_source_sha256": v3_v4_pins,
        "v3_v4_reference_note": "Existing V3/V4 references retained in fixed_all_profiles.json, swing-growth-v3.json and swing-growth-v4.json; V5 excluded; no V3/V4 rerun in this selection study.",
    }


def _attempt_replay(
    context: allocation.RotationContext, **kwargs: Any
) -> dict[str, Any]:
    try:
        replay = run_custom_portfolio(context, **kwargs)
    except delivery_reference_capacity.UnverifiedMark as exc:
        return {
            "status": "BLOCKED",
            "reason": f"{type(exc).__name__}: {exc}",
        }
    return {"status": "COMPLETE", "replay": replay}


def _selector_criteria(
    arm_stats: Mapping[str, Any],
    baseline_standard: Mapping[str, Any],
) -> dict[str, Any]:
    base20 = baseline_standard["25"]["20"]
    arm25 = arm_stats["outcomes"]["25"]["20"]
    mean_gain = (
        float(arm25["mean_return_pct"]) - float(base20["mean_return_pct"])
        if arm25.get("mean_return_pct") is not None
        and base20.get("mean_return_pct") is not None
        else None
    )
    win_gain = (
        float(arm25["win_rate_pct"]) - float(base20["win_rate_pct"])
        if arm25.get("win_rate_pct") is not None
        and base20.get("win_rate_pct") is not None
        else None
    )
    count_ok = int(arm_stats.get("valid_full_shortlist_evenings", 0)) >= 100
    promising = bool(
        count_ok
        and mean_gain is not None
        and win_gain is not None
        and (
            (mean_gain >= 0.25 and win_gain >= -0.5)
            or (win_gain >= 1.0 and mean_gain >= -0.25)
        )
    )
    return {
        "standard_25bps_20session_mean_gain_pp": mean_gain,
        "standard_25bps_20session_win_gain_pp": win_gain,
        "valid_full_shortlist_evenings": int(
            arm_stats.get("valid_full_shortlist_evenings", 0)
        ),
        "minimum_100_evenings_met": count_ok,
        "promising_predeclared_screen": promising,
    }


def run_selection_research(  # noqa: C901 - orchestration
    context: allocation.RotationContext,
) -> dict[str, Any]:
    """Run Phase 0, Phase 1 and frozen next experiment arms on one panel."""
    started = time.perf_counter()
    for cost in allocation.COST_LEVELS:
        if cost not in context.trigger_flags:
            metrics, flags, diagnostics, ref_curve = allocation.compute_daily_reference(
                context, cost
            )
            context.daily_reference_curves[cost] = ref_curve
            context.trigger_flags[cost] = flags
            context.trigger_diagnostics[cost] = diagnostics
            context.daily_reference_metrics[cost] = metrics
    baselines: dict[str, dict[str, Any]] = {}
    baseline_parity: dict[str, Any] = {}
    baseline_metrics: dict[str, Any] = {}
    for cost in allocation.COST_LEVELS:
        cost_key = str(cost)
        state = baseline_state(context, cost)
        baselines[cost_key] = state
        baseline_parity[cost_key] = allocation.baseline_parity_check(
            context,
            state["replay"],
            cost,
            context.trigger_flags[cost],
            context.trigger_diagnostics[cost],
        )
        baseline_metrics[cost_key] = portfolio_metrics(context, state["replay"], cost)
    print(
        f"baseline parity and metrics ready {time.perf_counter() - started:.1f}s",
        flush=True,
    )
    records = build_scan_records(context)
    funnel_totals: Counter[str] = Counter()
    for record in records:
        if record["valid"]:
            funnel_totals.update(record["counts"])
    print(f"scanner records {time.perf_counter() - started:.1f}s", flush=True)
    phase0 = analyze_phase0(records, baselines=baselines)
    print(f"phase0 {time.perf_counter() - started:.1f}s", flush=True)
    phase1 = analyze_phase1_outcomes(context, records, baselines)
    print(f"phase1 {time.perf_counter() - started:.1f}s", flush=True)
    monthly = {
        cost_key: monthly_attribution(context, baseline["replay"], int(cost_key))
        for cost_key, baseline in baselines.items()
    }
    winner_loser = {
        cost_key: winner_loser_conditions(
            context, records, baseline["replay"], int(cost_key)
        )
        for cost_key, baseline in baselines.items()
    }
    print(f"monthly/winner-loser {time.perf_counter() - started:.1f}s", flush=True)
    arm_records = build_experiment_arm_records(context)
    print(f"arm scanner records {time.perf_counter() - started:.1f}s", flush=True)
    arm_stats: dict[str, Any] = {}
    for arm, arms in arm_records.items():
        summary = evaluate_scanner_arm_outcomes(context, arms, baselines)
        summary["criteria"] = _selector_criteria(
            summary,
            phase1["groups"]["final_shortlist"],
        )
        arm_stats[arm] = summary
        print(
            f"scanner outcomes {arm} {time.perf_counter() - started:.1f}s", flush=True
        )
    filter_audit = filter_discard_audit(
        context,
        records,
        arm_records,
        baselines["25"]["replay"],
        cost_bps=25,
    )
    # Four comparable accounts: original, sizing only, signal only, both.
    # First verify our custom replay matches the original baseline exactly.
    custom_baseline_checks: dict[str, Any] = {}
    for cost in allocation.COST_LEVELS:
        cost_key = str(cost)
        custom = run_custom_portfolio(
            context,
            orders=context.orders,
            rankings=context.rankings,
            cost_bps=cost,
            target_scale=1.0,
        )
        original = baselines[cost_key]["replay"]
        exact = list(custom.curve) == list(original.curve) and [
            tuple(x) for x in custom.fills
        ] == [tuple(x) for x in original.fills]
        custom_baseline_checks[cost_key] = {
            "custom_replay_matches_baseline_exact": exact
        }
        if not exact:
            raise ValueError("experimental replay helper differs from baseline")
    sizing_metrics = {}
    for cost in allocation.COST_LEVELS:
        cost_key = str(cost)
        sizing_attempt = _attempt_replay(
            context,
            orders=context.orders,
            rankings=context.rankings,
            cost_bps=cost,
            target_scale=0.9,
        )
        sizing_metrics[cost_key] = (
            portfolio_metrics(context, sizing_attempt["replay"], cost)
            if sizing_attempt["status"] == "COMPLETE"
            else sizing_attempt
        )
    print(f"sizing account {time.perf_counter() - started:.1f}s", flush=True)
    portfolio_experiments: dict[str, Any] = {}
    for arm, arms in arm_records.items():
        orders, rankings = orders_for_arm(context, arms)
        accounts: dict[str, Any] = {}
        deltas: dict[str, Any] = {}
        for cost in allocation.COST_LEVELS:
            cost_key = str(cost)
            signal_attempt = _attempt_replay(
                context,
                orders=orders,
                rankings=rankings,
                cost_bps=cost,
                target_scale=1.0,
            )
            both_attempt = _attempt_replay(
                context,
                orders=orders,
                rankings=rankings,
                cost_bps=cost,
                target_scale=0.9,
            )
            accounts[cost_key] = {
                "original": baseline_metrics[cost_key],
                "sizing_only_E5": sizing_metrics[cost_key],
                "signal_only": (
                    portfolio_metrics(context, signal_attempt["replay"], cost)
                    if signal_attempt["status"] == "COMPLETE"
                    else signal_attempt
                ),
                "signal_plus_sizing": (
                    portfolio_metrics(context, both_attempt["replay"], cost)
                    if both_attempt["status"] == "COMPLETE"
                    else both_attempt
                ),
            }
            base = baseline_metrics[cost_key]
            deltas[cost_key] = {}
            for label in ("sizing_only_E5", "signal_only", "signal_plus_sizing"):
                row = accounts[cost_key][label]
                if row.get("status") == "BLOCKED":
                    deltas[cost_key][label] = {
                        "status": "BLOCKED",
                        "reason": row.get("reason"),
                    }
                    continue
                cagr_delta = (
                    row["net_cagr_pct"] - base["net_cagr_pct"]
                    if row["net_cagr_pct"] is not None
                    and base["net_cagr_pct"] is not None
                    else None
                )
                win_delta = (
                    row["win_rate_pct"] - base["win_rate_pct"]
                    if row["win_rate_pct"] is not None
                    and base["win_rate_pct"] is not None
                    else None
                )
                dd_improvement = (
                    base["max_drawdown_pct"] - row["max_drawdown_pct"]
                    if row["max_drawdown_pct"] is not None
                    and base["max_drawdown_pct"] is not None
                    else None
                )
                deltas[cost_key][label] = {
                    "net_cagr_delta_pp": cagr_delta,
                    "win_rate_delta_pp": win_delta,
                    "drawdown_improvement_pp": dd_improvement,
                    "net_cagr_material_improvement": bool(
                        cagr_delta is not None and cagr_delta >= 1.0
                    ),
                    "win_rate_material_improvement": bool(
                        win_delta is not None and win_delta >= 1.0
                    ),
                    "material_improvement_any_primary": bool(
                        (cagr_delta is not None and cagr_delta >= 1.0)
                        or (win_delta is not None and win_delta >= 1.0)
                    ),
                    "material_regression_any_primary": bool(
                        (cagr_delta is not None and cagr_delta <= -1.0)
                        or (win_delta is not None and win_delta <= -1.0)
                    ),
                    "drawdown_material_improvement": bool(
                        dd_improvement is not None and dd_improvement >= 1.0
                    ),
                    "passes_25pct_drawdown_ceiling": bool(
                        row["max_drawdown_pct"] is not None
                        and row["max_drawdown_pct"] < 25.0
                    ),
                    "meets_15pct_fallback_floor": bool(
                        row["net_cagr_pct"] is not None and row["net_cagr_pct"] >= 15.0
                    ),
                }
        portfolio_experiments[arm] = {"accounts": accounts, "deltas": deltas}
        print(f"four-account {arm} {time.perf_counter() - started:.1f}s", flush=True)
    return {
        "panel_kind": context.panel_kind,
        "universe": context.universe,
        "context_sha256": context.context_sha256,
        "data_content_sha256": getattr(context, "data_sha256", ""),
        "sessions": len(context.days),
        "baseline_parity": baseline_parity,
        "baseline_replay_metrics": baseline_metrics,
        "reference_controls": _load_corrected_reference_controls(),
        "rotation_qualification_streak_reference": _load_rotation_streak_reference(),
        "phase0": phase0,
        "phase1": phase1,
        "scanner_funnel_totals": dict(funnel_totals),
        "evening_records": build_evening_records(context, records, baselines["25"]),
        "monthly_attribution": monthly,
        "winner_loser_conditions": winner_loser,
        "filter_discard_audit": filter_audit,
        "experimental_scanner_arms": arm_stats,
        "portfolio_experiments": portfolio_experiments,
        "custom_replay_baseline_checks": custom_baseline_checks,
    }
