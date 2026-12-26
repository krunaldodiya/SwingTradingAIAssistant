"""Phase 3.1–3.2 selection, unfilled-order, missed-winner and entry-timing diagnostics.

Research-only module. It reads the frozen corrected Nifty 500 Rotation-4 replay
and retained #568 selection evidence; it changes no selection, sizing,
execution, scheduled, broker or live behavior.
"""

from __future__ import annotations

import statistics
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from datetime import date
from decimal import Decimal
from math import isfinite
from random import Random
from typing import Any

import delivery_costs
import selective_pooled as pooled

D = Decimal
HORIZONS = (5, 10, 20)
COST_STRESS = {"25": D(0), "50": D(25) / D(20000)}
BOOTSTRAP_SEED = 20261226
BOOTSTRAP_BLOCK_SESSIONS = 20
BOOTSTRAP_DRAWS = 1000
SELECTION_SCHEMA = "selective-stock-selection-research@v1"


def cost_stress(cost_bps: int | str) -> Decimal:
    key = str(cost_bps)
    if key not in COST_STRESS:
        raise ValueError(f"unsupported cost level: {cost_bps}")
    return COST_STRESS[key]


def day_index(context: Any) -> dict[date, int]:
    days = list(context.days)
    index = {day: i for i, day in enumerate(days)}
    if len(index) != len(days) or any(not isinstance(day, date) for day in days):
        raise ValueError("invalid context session grid")
    return index


def bar_value(context: Any, symbol: str, day: date, field: str) -> float | None:
    series = context.panel[0].get(symbol)
    if series is None:
        return None
    idx = series.date_to_idx.get(day)
    if idx is None:
        return None
    raw = getattr(series.bars[idx], field, None)
    if raw is None:
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return value if isfinite(value) and value > 0 else None


def regime_for(context: Any, day: date) -> str:
    value = context.regimes.get(day)
    if isinstance(value, (tuple, list)):
        return str(value[0]) if value else "unknown"
    return str(value) if value is not None else "unknown"


def _contains(symbol: str, container: Any) -> bool:
    if container is None:
        return False
    try:
        return symbol in container
    except TypeError:
        return False


def _vetoed(context: Any, symbol: str, day: date) -> bool:
    return (
        _contains(symbol, context.actions.get(day))
        or _contains(symbol, context.locks.get(day))
        or _contains(symbol, context.blocked.get(day))
        or _contains(symbol, context.announced.get(day))
    )


def _decision_limit(context: Any, symbol: str, day: date) -> Decimal | None:
    close = bar_value(context, symbol, day, "close")
    if close is None:
        return None
    return pooled.tick_limit(close, buffer=0.03)


def unfilled_reason(
    context: Any, decision_day: date, symbol: str, limit: Decimal | float
) -> str:
    """Classify a reserved buy order that did not fill at the next open."""
    days = list(context.days)
    try:
        idx = days.index(decision_day)
    except ValueError:
        return "missing_decision_session"
    if idx + 1 >= len(days):
        return "end_of_sample"
    entry_day = days[idx + 1]
    if _vetoed(context, symbol, entry_day):
        return "vetoed"
    open_price = bar_value(context, symbol, entry_day, "open")
    if open_price is None:
        return "missing_open"
    if D(str(open_price)) > D(str(limit)):
        return "above_limit"
    reference = context.prior_reference(symbol, entry_day)
    if reference is None or not isfinite(float(reference)):
        return "other_unfilled"
    if float(reference) <= 0:
        return "liquidity_capacity"
    capacity = int(0.005 * float(reference) / open_price)
    if capacity <= 0:
        return "liquidity_capacity"
    return "other_unfilled"


def normalized_forward_outcome(  # noqa: C901 - explicit fail-closed outcome audit
    context: Any,
    index: Mapping[date, int],
    symbol: str,
    decision_day: date,
    horizon: int,
    stress: Decimal,
    *,
    cache: dict[tuple[str, date, int, str], dict[str, Any]] | None = None,
    baseline_curve: Sequence[float] | None = None,
) -> dict[str, Any]:
    """Normalized T+1 open to T+1+H open net return with fail-closed censoring.

    The trade uses the same 2.5%-of-baseline-equity sleeve slot budget as the
    phase-1 scanner outcome methodology (or a ₹1 lakh reference budget when no
    baseline curve is supplied) so the fixed depository debit charge is not
    over-weighted by a single share.
    """
    key = (symbol, decision_day, int(horizon), str(stress))
    if cache is not None and key in cache:
        return cache[key]
    days = list(context.days)
    decision_idx = index.get(decision_day)
    if decision_idx is None:
        result = {
            "status": "unknown",
            "reason": "missing_decision_session",
            "net_return_pct": None,
            "above_limit": None,
        }
        if cache is not None:
            cache[key] = result
        return result
    entry_idx = decision_idx + 1
    exit_idx = entry_idx + int(horizon)
    if exit_idx >= len(days):
        result = {
            "status": "censored",
            "reason": "end_of_sample",
            "net_return_pct": None,
            "above_limit": None,
        }
        if cache is not None:
            cache[key] = result
        return result
    for idx in range(decision_idx + 1, exit_idx + 1):
        day = days[idx]
        if _contains(symbol, context.locks.get(day)):
            result = {
                "status": "censored",
                "reason": "lock_in_window",
                "net_return_pct": None,
                "above_limit": None,
            }
            if cache is not None:
                cache[key] = result
            return result
        if _contains(symbol, context.actions.get(day)):
            result = {
                "status": "censored",
                "reason": "action_in_window",
                "net_return_pct": None,
                "above_limit": None,
            }
            if cache is not None:
                cache[key] = result
            return result
    entry_open = bar_value(context, symbol, days[entry_idx], "open")
    if entry_open is None:
        result = {
            "status": "unknown",
            "reason": "missing_entry_open",
            "net_return_pct": None,
            "above_limit": None,
        }
        if cache is not None:
            cache[key] = result
        return result
    exit_open = bar_value(context, symbol, days[exit_idx], "open")
    if exit_open is None:
        result = {
            "status": "censored",
            "reason": "missing_exit_open",
            "net_return_pct": None,
            "above_limit": None,
        }
        if cache is not None:
            cache[key] = result
        return result
    decision_close = bar_value(context, symbol, decision_day, "close")
    above_limit = None
    if decision_close is not None:
        limit = pooled.tick_limit(decision_close, buffer=0.03)
        above_limit = D(str(entry_open)) > limit
    if baseline_curve is not None and decision_idx + 1 < len(baseline_curve):
        equity = float(baseline_curve[decision_idx + 1])
    else:
        equity = 100_000.0
    slot_budget = max(equity * 0.025, entry_open)
    qty = max(1, int(slot_budget / entry_open))
    buy_cost = delivery_costs.buy_total(D(str(entry_open)), qty, stress)
    sell_value = D(str(exit_open)) * qty
    sell_charges = delivery_costs.delivery_charges(
        sell_value, "SELL", debit=True, quantity=qty
    )
    net_sell = sell_value - sum(sell_charges.values()) - sell_value * stress
    net_return = 100.0 * float((net_sell - buy_cost) / buy_cost)
    result = {
        "status": "observed",
        "reason": None,
        "net_return_pct": net_return,
        "above_limit": above_limit,
        "entry_open": entry_open,
        "exit_open": exit_open,
        "qty": qty,
        "entry_day": str(days[entry_idx]),
        "exit_day": str(days[exit_idx]),
    }
    if cache is not None:
        cache[key] = result
    return result


def _empty_fill_states() -> dict[str, int]:
    return {
        "filled_full": 0,
        "partial_filled": 0,
        "reserved_unfilled": 0,
        "unfunded": 0,
    }


def _empty_shortfall_states() -> dict[str, int]:
    return {"fully_reserved": 0, "partially_reserved": 0, "unfunded": 0}


def _summarize_census_rows(
    rows: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    fill_states = _empty_fill_states()
    shortfall_states = _empty_shortfall_states()
    reasons: Counter[str] = Counter()
    for row in rows:
        if row["active"]:
            fill_states[row["fill_state"]] += 1
        shortfall_states[row["shortfall_state"]] += 1
        if row["fill_state"] == "reserved_unfilled":
            reasons[str(row["reason"])] += 1
    active_rows = [row for row in rows if row["active"]]
    active_shortfall = Counter(row["shortfall_state"] for row in active_rows)
    return {
        "requested_orders": len(rows),
        "active_requested_orders": len(active_rows),
        "censored_end_of_sample_orders": len(rows) - len(active_rows),
        "fill_states": fill_states,
        "shortfall_states": shortfall_states,
        "active_shortfall_states": {
            "fully_reserved": active_shortfall.get("fully_reserved", 0),
            "partially_reserved": active_shortfall.get("partially_reserved", 0),
            "unfunded": active_shortfall.get("unfunded", 0),
        },
        "requested_gt_reserved_orders": sum(
            int(row["requested_qty"]) > int(row["reserved_qty"]) for row in rows
        ),
        "active_requested_gt_reserved_orders": sum(
            int(row["requested_qty"]) > int(row["reserved_qty"]) for row in active_rows
        ),
        "reserved_unfilled_reasons": dict(sorted(reasons.items())),
        "shares": {
            "requested": sum(int(row["requested_qty"]) for row in rows),
            "reserved": sum(int(row["reserved_qty"]) for row in rows),
            "filled": sum(int(row["filled_qty"]) for row in rows),
            "unfilled": sum(
                int(row["requested_qty"]) - int(row["filled_qty"]) for row in rows
            ),
            "clipped_before_reservation": sum(
                int(row["requested_qty"]) - int(row["reserved_qty"]) for row in rows
            ),
        },
    }


def _census_group_rows(rows: Sequence[Mapping[str, Any]], key: str) -> dict[str, Any]:
    groups: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for row in rows:
        groups[str(row[key])].append(row)
    result: dict[str, Any] = {}
    for value in sorted(groups):
        result[value] = _summarize_census_rows(groups[value])
    return result


def order_census(  # noqa: C901 - explicit order partition and share audit
    context: Any, replay: Any, cost_bps: int | str
) -> dict[str, Any]:
    """Build disjoint purchase-order states and share reconciliation."""
    cost = int(cost_bps)
    cost_stress(cost)
    days = list(context.days)
    index = day_index(context)
    fills_by_key: Counter[tuple[date, str, str]] = Counter()
    for fill in replay.fills:
        day, _phase, symbol, side, qty, _price, _fee, sleeve = fill
        if side != "BUY":
            continue
        fills_by_key[(day, str(sleeve), str(symbol))] += int(qty)
    events = sorted(
        (
            event
            for event in replay.selection_events
            if isinstance(event.get("review"), date) and event["review"] in index
        ),
        key=lambda event: (event["review"], str(event.get("sleeve"))),
    )
    rows: list[dict[str, Any]] = []
    no_order_rows: list[dict[str, Any]] = []
    for event in events:
        review = event["review"]
        sleeve = str(event.get("sleeve"))
        held = set(event.get("held") or ())
        shortlist = list(event.get("shortlist") or ())
        requested_map = {
            str(symbol): int(qty)
            for symbol, qty in (event.get("requested") or {}).items()
            if int(qty) > 0
        }
        reserved_raw = {
            str(symbol): int(qty)
            for symbol, qty in (event.get("reserved") or {}).items()
        }
        idx = index[review]
        next_day = days[idx + 1] if idx + 1 < len(days) else None
        active = next_day is not None
        for symbol in sorted(requested_map):
            requested = requested_map[symbol]
            reserved = max(0, int(reserved_raw.get(symbol, 0)))
            if reserved > requested:
                raise ValueError("reserved quantity exceeds requested quantity")
            filled = (
                fills_by_key.get((next_day, sleeve, symbol), 0)
                if next_day is not None
                else 0
            )
            if filled > reserved:
                raise ValueError("filled quantity exceeds reserved quantity")
            if not active:
                fill_state = "censored_end_of_sample"
                reason: str | None = "end_of_sample"
            elif reserved <= 0:
                fill_state = "unfunded"
                reason = None
            elif filled <= 0:
                fill_state = "reserved_unfilled"
                limit = _decision_limit(context, symbol, review)
                reason = (
                    unfilled_reason(context, review, symbol, limit)
                    if limit is not None
                    else "other_unfilled"
                )
            elif filled < reserved:
                fill_state = "partial_filled"
                reason = "partial_next_open"
            else:
                fill_state = "filled_full"
                reason = None
            if reserved == requested:
                shortfall_state = "fully_reserved"
            elif reserved <= 0:
                shortfall_state = "unfunded"
            else:
                shortfall_state = "partially_reserved"
            kind = "addition" if symbol in held else "new_entry"
            rows.append(
                {
                    "day": str(review),
                    "year": str(review.year),
                    "regime": regime_for(context, review),
                    "sleeve": sleeve,
                    "symbol": symbol,
                    "kind": kind,
                    "requested_qty": requested,
                    "reserved_qty": reserved,
                    "filled_qty": filled,
                    "fill_state": fill_state,
                    "shortfall_state": shortfall_state,
                    "reason": reason,
                    "active": active,
                }
            )
        for raw_symbol in shortlist:
            symbol = str(raw_symbol)
            if symbol in held or requested_map.get(symbol, 0) > 0:
                continue
            no_order_rows.append(
                {
                    "day": str(review),
                    "year": str(review.year),
                    "regime": regime_for(context, review),
                    "sleeve": sleeve,
                    "symbol": symbol,
                    "kind": "new_entry",
                    "requested_qty": 0,
                    "reserved_qty": 0,
                    "filled_qty": 0,
                    "fill_state": "no_order",
                    "shortfall_state": "not_requested",
                    "reason": "no_requested_order",
                    "active": active,
                }
            )
    summary = _summarize_census_rows(rows)
    summary["by_kind"] = _census_group_rows(rows, "kind")
    summary["by_year"] = _census_group_rows(rows, "year")
    summary["by_regime"] = _census_group_rows(rows, "regime")
    summary["review_events"] = len(events)
    return {
        "cost_bps": cost,
        "summary": summary,
        "rows": rows,
        "no_order_rows": no_order_rows,
    }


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


def block_bootstrap_mean(
    days: Sequence[date],
    values: Mapping[date, float],
    *,
    block_sessions: int = BOOTSTRAP_BLOCK_SESSIONS,
    draws: int = BOOTSTRAP_DRAWS,
    seed: int = BOOTSTRAP_SEED,
) -> dict[str, Any]:
    """Deterministic circular block bootstrap over ordered decision days."""
    if draws <= 0 or block_sessions <= 0:
        raise ValueError("bootstrap draws and block size must be positive")
    ordered_days = sorted(set(days))
    if not ordered_days:
        raise ValueError("bootstrap requires at least one decision day")
    series = []
    for day in ordered_days:
        value = float(values[day])
        if not isfinite(value):
            raise ValueError("bootstrap values must be finite")
        series.append(value)
    n = len(series)
    block = min(int(block_sessions), n)
    rng = Random(seed)  # noqa: S311 - deterministic reproducible research bootstrap
    sampled_means: list[float] = []
    for _ in range(int(draws)):
        values_sample: list[float] = []
        while len(values_sample) < n:
            start = rng.randrange(n)
            values_sample.extend(
                series[(start + offset) % n] for offset in range(block)
            )
        sample = values_sample[:n]
        sampled_means.append(sum(sample) / n)
    ordered = sorted(sampled_means)
    return {
        "days": n,
        "block_sessions": int(block_sessions),
        "draws": int(draws),
        "seed": int(seed),
        "mean": sum(series) / n,
        "ci95_low": _percentile(ordered, 0.025),
        "ci95_high": _percentile(ordered, 0.975),
    }


def _empty_outcome_stats() -> dict[str, Any]:
    return {
        "rows": 0,
        "observed": 0,
        "censored": 0,
        "unknown": 0,
        "winners": 0,
        "win_rate_pct": None,
        "mean_return_pct": None,
        "median_return_pct": None,
        "average_winner_pct": None,
        "average_loser_pct": None,
        "evening_weighted_mean_return_pct": None,
        "evening_weighted_win_rate_pct": None,
        "above_limit_observed": 0,
        "distinct_symbols": 0,
        "statuses": {},
    }


def summarize_outcome_rows(
    rows: Sequence[Mapping[str, Any]], horizon: int
) -> dict[str, Any]:
    key = str(int(horizon))
    statuses: Counter[str] = Counter()
    observed_values: list[float] = []
    by_evening: dict[str, list[float]] = defaultdict(list)
    above_limit = 0
    symbols: set[str] = set()
    for row in rows:
        outcome = row["outcomes"][key]
        status = str(outcome["status"])
        statuses[status] += 1
        symbols.add(str(row["symbol"]))
        if status == "observed":
            value = float(outcome["net_return_pct"])
            observed_values.append(value)
            by_evening[str(row["day"])].append(value)
            if outcome.get("above_limit") is True:
                above_limit += 1
    if not observed_values:
        result = _empty_outcome_stats()
        result["rows"] = len(rows)
        result["censored"] = statuses.get("censored", 0)
        result["unknown"] = statuses.get("unknown", 0)
        result["distinct_symbols"] = len(symbols)
        result["statuses"] = dict(sorted(statuses.items()))
        return result
    evening_means = [statistics.mean(v) for v in by_evening.values()]
    evening_wins = [
        100.0 * sum(value > 0 for value in values) / len(values)
        for values in by_evening.values()
    ]
    wins = [value for value in observed_values if value > 0]
    losses = [value for value in observed_values if value < 0]
    return {
        "rows": len(rows),
        "observed": len(observed_values),
        "censored": statuses.get("censored", 0),
        "unknown": statuses.get("unknown", 0),
        "winners": len(wins),
        "win_rate_pct": 100.0 * len(wins) / len(observed_values),
        "mean_return_pct": statistics.mean(observed_values),
        "median_return_pct": statistics.median(observed_values),
        "average_winner_pct": statistics.mean(wins) if wins else None,
        "average_loser_pct": statistics.mean(losses) if losses else None,
        "evening_weighted_mean_return_pct": statistics.mean(evening_means),
        "evening_weighted_win_rate_pct": statistics.mean(evening_wins),
        "above_limit_observed": above_limit,
        "distinct_symbols": len(symbols),
        "statuses": dict(sorted(statuses.items())),
    }


def build_missed_winners(  # noqa: C901 - explicit detail/summary reconciliation
    context: Any,
    index: Mapping[date, int],
    census: Mapping[str, Any],
    replay: Any,
    cost_bps: int | str,
    *,
    baseline_curve: Sequence[float] | None = None,
) -> dict[str, Any]:
    """Attach normalized forward outcomes and counts to missed orders/candidates."""
    cost = int(cost_bps)
    stress = cost_stress(cost)
    cache: dict[tuple[str, date, int, str], dict[str, Any]] = {}
    if baseline_curve is None:
        baseline_curve = getattr(replay, "curve", None)
    detail_rows: list[dict[str, Any]] = []
    active_census_rows = [row for row in census["rows"] if row["active"]]
    for row in active_census_rows:
        decision_day = date.fromisoformat(row["day"])
        requested = int(row["requested_qty"])
        filled = int(row["filled_qty"])
        if filled <= 0:
            category = "missed_order"
        elif filled < requested:
            category = "partial"
        else:
            continue
        outcomes = {
            str(horizon): normalized_forward_outcome(
                context,
                index,
                row["symbol"],
                decision_day,
                horizon,
                stress,
                cache=cache,
                baseline_curve=baseline_curve,
            )
            for horizon in HORIZONS
        }
        detail_rows.append(
            {
                **row,
                "category": category,
                "outcomes": outcomes,
            }
        )
    for row in census["no_order_rows"]:
        if not row["active"]:
            continue
        decision_day = date.fromisoformat(row["day"])
        outcomes = {
            str(horizon): normalized_forward_outcome(
                context,
                index,
                row["symbol"],
                decision_day,
                horizon,
                stress,
                cache=cache,
                baseline_curve=baseline_curve,
            )
            for horizon in HORIZONS
        }
        detail_rows.append({**row, "category": "no_order", "outcomes": outcomes})
    by_category = {
        category: [row for row in detail_rows if row["category"] == category]
        for category in ("missed_order", "partial", "no_order")
    }
    summary = {
        category: {
            str(horizon): summarize_outcome_rows(rows, horizon) for horizon in HORIZONS
        }
        for category, rows in by_category.items()
    }
    missed_by_kind = {
        kind: [row for row in by_category["missed_order"] if row["kind"] == kind]
        for kind in ("new_entry", "addition")
    }
    summary["missed_order_by_kind"] = {
        kind: {
            str(horizon): summarize_outcome_rows(rows, horizon) for horizon in HORIZONS
        }
        for kind, rows in missed_by_kind.items()
    }
    by_year: dict[str, Any] = {}
    for year in sorted({str(row["year"]) for row in detail_rows}):
        year_rows = [row for row in detail_rows if str(row["year"]) == year]
        by_year[year] = {
            "missed_order": summarize_outcome_rows(
                [row for row in year_rows if row["category"] == "missed_order"], 20
            ),
            "partial": summarize_outcome_rows(
                [row for row in year_rows if row["category"] == "partial"], 20
            ),
            "no_order": summarize_outcome_rows(
                [row for row in year_rows if row["category"] == "no_order"], 20
            ),
        }
    denominators = {
        "active_requested_new_entry_orders": sum(
            1 for row in active_census_rows if row["kind"] == "new_entry"
        ),
        "missed_new_entry_orders": sum(
            1
            for row in active_census_rows
            if row["kind"] == "new_entry" and int(row["filled_qty"]) <= 0
        ),
        "partial_new_entry_orders": sum(
            1
            for row in active_census_rows
            if row["kind"] == "new_entry"
            and 0 < int(row["filled_qty"]) < int(row["requested_qty"])
        ),
        "no_order_new_candidates": len(by_category["no_order"]),
    }
    active_new_requested = denominators["active_requested_new_entry_orders"]
    for horizon in HORIZONS:
        key = str(horizon)
        for kind in ("new_entry", "addition"):
            stats = summary["missed_order_by_kind"][kind][key]
            stats["share_of_active_requested_new_entry_orders_pct"] = (
                100.0 * stats["winners"] / active_new_requested
                if kind == "new_entry" and active_new_requested > 0
                else None
            )
    bootstrap = None
    observed_20 = [
        row
        for row in by_category["missed_order"]
        if row["outcomes"]["20"]["status"] == "observed"
    ]
    if observed_20:
        day_values: dict[date, float] = defaultdict(list)  # type: ignore[assignment]
        for row in observed_20:
            day_values[date.fromisoformat(row["day"])].append(  # type: ignore[union-attr]
                float(row["outcomes"]["20"]["net_return_pct"])
            )
        values = {day: statistics.mean(vals) for day, vals in day_values.items()}
        bootstrap = block_bootstrap_mean(sorted(values), values)
    return {
        "cost_bps": cost,
        "summary": summary,
        "denominators": denominators,
        "by_year": by_year,
        "bootstrap": bootstrap,
        "rows": detail_rows,
    }


def _basic_return_stats(values: Sequence[float]) -> dict[str, Any]:
    if not values:
        return {
            "rows": 0,
            "mean_return_pct": None,
            "median_return_pct": None,
            "win_rate_pct": None,
        }
    return {
        "rows": len(values),
        "mean_return_pct": statistics.mean(values),
        "median_return_pct": statistics.median(values),
        "win_rate_pct": 100.0 * sum(value > 0 for value in values) / len(values),
    }


def _entry_holding_outcome(
    context: Any,
    symbol: str,
    entry_idx: int,
    exit_idx: int,
    entry_open: float,
    qty: int,
    buy_cost: Decimal,
    stress: Decimal,
) -> dict[str, Any]:
    days = list(context.days)
    if exit_idx >= len(days):
        return {
            "status": "censored",
            "reason": "end_of_sample",
            "net_return_pct": None,
            "exit_day": None,
        }
    for idx in range(entry_idx, exit_idx + 1):
        day = days[idx]
        if _contains(symbol, context.locks.get(day)):
            return {
                "status": "censored",
                "reason": "lock_in_window",
                "net_return_pct": None,
                "exit_day": str(days[exit_idx]),
            }
        if _contains(symbol, context.actions.get(day)):
            return {
                "status": "censored",
                "reason": "action_in_window",
                "net_return_pct": None,
                "exit_day": str(days[exit_idx]),
            }
    exit_open = bar_value(context, symbol, days[exit_idx], "open")
    if exit_open is None:
        return {
            "status": "censored",
            "reason": "missing_exit_open",
            "net_return_pct": None,
            "exit_day": str(days[exit_idx]),
        }
    sell_value = D(str(exit_open)) * int(qty)
    sell_charges = delivery_costs.delivery_charges(
        sell_value, "SELL", debit=True, quantity=int(qty)
    )
    net_sell = sell_value - sum(sell_charges.values()) - sell_value * stress
    net_return = 100.0 * float((net_sell - buy_cost) / buy_cost)
    return {
        "status": "observed",
        "reason": None,
        "net_return_pct": net_return,
        "entry_open": entry_open,
        "exit_day": str(days[exit_idx]),
    }


def _baseline_entry_outcome(
    context: Any,
    symbol: str,
    decision_idx: int,
    entry_idx: int,
    entry_open: float,
    qty: int,
    fee: float,
    exit_idx: int,
    stress: Decimal,
) -> dict[str, Any]:
    days = list(context.days)
    if exit_idx >= len(days):
        return {
            "status": "censored",
            "reason": "end_of_sample",
            "net_return_pct": None,
        }
    for idx in range(decision_idx + 1, exit_idx + 1):
        day = days[idx]
        if _contains(symbol, context.locks.get(day)):
            return {
                "status": "censored",
                "reason": "lock_in_window",
                "net_return_pct": None,
            }
        if _contains(symbol, context.actions.get(day)):
            return {
                "status": "censored",
                "reason": "action_in_window",
                "net_return_pct": None,
            }
    buy_cost = D(str(entry_open)) * int(qty) + D(str(fee))
    return _entry_holding_outcome(
        context, symbol, entry_idx, exit_idx, entry_open, qty, buy_cost, stress
    )


def _delayed_entry_base(
    context: Any,
    index: Mapping[date, int],
    decision_day: date,
    symbol: str,
    qty: int,
    stress: Decimal,
    *,
    confirm: bool,
) -> dict[str, Any]:
    days = list(context.days)
    decision_idx = index.get(decision_day)
    if decision_idx is None:
        return {"status": "unknown", "reason": "missing_decision_session"}
    t1_idx = decision_idx + 1
    t2_idx = decision_idx + 2
    if t1_idx >= len(days) or t2_idx >= len(days):
        return {"status": "unknown", "reason": "end_of_sample"}
    t1_day = days[t1_idx]
    t2_day = days[t2_idx]
    close1 = bar_value(context, symbol, t1_day, "close")
    if close1 is None:
        return {"status": "unknown", "reason": "missing_confirmation_close"}
    open2 = bar_value(context, symbol, t2_day, "open")
    if open2 is None:
        return {"status": "unknown", "reason": "missing_entry_open"}
    if confirm:
        close0 = bar_value(context, symbol, decision_day, "close")
        if close0 is None:
            return {"status": "unknown", "reason": "missing_decision_close"}
        if not close1 > close0:
            return {"status": "resolved_nonfill", "reason": "no_confirmation"}
    if _vetoed(context, symbol, t1_day) or _vetoed(context, symbol, t2_day):
        return {"status": "resolved_nonfill", "reason": "vetoed"}
    limit = pooled.tick_limit(close1, buffer=0.03)
    if D(str(open2)) > limit:
        return {"status": "resolved_nonfill", "reason": "missed_above_limit"}
    buy_cost = delivery_costs.buy_total(D(str(open2)), int(qty), stress)
    return {
        "status": "filled_entry",
        "reason": None,
        "entry_idx": t2_idx,
        "entry_day": t2_day,
        "entry_open": open2,
        "limit": float(limit),
        "buy_cost": buy_cost,
    }


def delayed_entry_outcome(
    context: Any,
    index: Mapping[date, int],
    entry_day: date,
    decision_day: date,
    symbol: str,
    qty: int,
    horizon: int,
    stress: Decimal,
    *,
    confirm: bool,
) -> dict[str, Any]:
    """Evaluate one delayed entry arm at horizon; T1 uses confirm=False, C1 True."""
    decision_idx = index.get(decision_day)
    if decision_idx is None or index.get(entry_day) != decision_idx + 1:
        raise ValueError("delayed entry entry_day must be session after decision")
    base = _delayed_entry_base(
        context, index, decision_day, symbol, qty, stress, confirm=confirm
    )
    if base["status"] != "filled_entry":
        return {
            **base,
            "entry_idx": None,
            "entry_day": None,
            "entry_open": None,
            "exit_day": None,
            "net_return_pct": 0.0 if base["status"] == "resolved_nonfill" else None,
        }
    exit_idx = int(base["entry_idx"]) + int(horizon)
    outcome = _entry_holding_outcome(
        context,
        symbol,
        int(base["entry_idx"]),
        exit_idx,
        float(base["entry_open"]),
        qty,
        base["buy_cost"],
        stress,
    )
    if outcome["status"] != "observed":
        return {
            **outcome,
            "entry_idx": base["entry_idx"],
            "entry_day": base["entry_day"],
            "entry_open": base["entry_open"],
            "limit": base["limit"],
            "net_return_pct": None,
        }
    return {
        **outcome,
        "entry_idx": base["entry_idx"],
        "entry_day": base["entry_day"],
        "entry_open": base["entry_open"],
        "limit": base["limit"],
    }


def _timing_stats_summary(
    rows: Sequence[Mapping[str, Any]],
    *,
    horizon: int,
) -> dict[str, Any]:
    resolved = [
        row for row in rows if row["arm_status"] in {"observed", "resolved_nonfill"}
    ]
    arm_values = [
        float(row["arm_return"]) if row["arm_status"] == "observed" else 0.0
        for row in resolved
    ]
    base_values = [float(row["baseline_return"]) for row in resolved]
    filled = [row for row in resolved if row["arm_status"] == "observed"]
    filled_arm = [float(row["arm_return"]) for row in filled]
    filled_base = [float(row["baseline_return"]) for row in filled]
    arm_stats = _basic_return_stats(arm_values)
    base_stats = _basic_return_stats(base_values)
    filled_arm_stats = _basic_return_stats(filled_arm)
    filled_base_stats = _basic_return_stats(filled_base)
    mean_delta = (
        arm_stats["mean_return_pct"] - base_stats["mean_return_pct"]
        if arm_stats["mean_return_pct"] is not None
        and base_stats["mean_return_pct"] is not None
        else None
    )
    win_delta = (
        arm_stats["win_rate_pct"] - base_stats["win_rate_pct"]
        if arm_stats["win_rate_pct"] is not None
        and base_stats["win_rate_pct"] is not None
        else None
    )
    filled_mean_delta = (
        filled_arm_stats["mean_return_pct"] - filled_base_stats["mean_return_pct"]
        if filled_arm_stats["mean_return_pct"] is not None
        and filled_base_stats["mean_return_pct"] is not None
        else None
    )
    filled_win_delta = (
        filled_arm_stats["win_rate_pct"] - filled_base_stats["win_rate_pct"]
        if filled_arm_stats["win_rate_pct"] is not None
        and filled_base_stats["win_rate_pct"] is not None
        else None
    )
    # Non-overlapping decision dates separated by at least the horizon.
    unique_days = sorted({int(row["decision_idx"]) for row in resolved})
    selected_days: set[int] = set()
    last = -(10**9)
    for idx in unique_days:
        if idx - last >= int(horizon):
            selected_days.add(idx)
            last = idx
    non_overlap_rows = [
        row for row in resolved if int(row["decision_idx"]) in selected_days
    ]
    no_arm = [
        float(row["arm_return"]) if row["arm_status"] == "observed" else 0.0
        for row in non_overlap_rows
    ]
    no_base = [float(row["baseline_return"]) for row in non_overlap_rows]
    no_arm_stats = _basic_return_stats(no_arm)
    no_base_stats = _basic_return_stats(no_base)
    no_mean_delta = (
        no_arm_stats["mean_return_pct"] - no_base_stats["mean_return_pct"]
        if no_arm_stats["mean_return_pct"] is not None
        and no_base_stats["mean_return_pct"] is not None
        else None
    )
    no_win_delta = (
        no_arm_stats["win_rate_pct"] - no_base_stats["win_rate_pct"]
        if no_arm_stats["win_rate_pct"] is not None
        and no_base_stats["win_rate_pct"] is not None
        else None
    )
    nonfill_counts = Counter(
        str(row["arm_reason"])
        for row in rows
        if row["arm_status"] == "resolved_nonfill"
    )
    unknown_counts = Counter(
        str(row["arm_reason"]) for row in rows if row["arm_status"] == "unknown"
    )
    censored_counts = Counter(
        str(row["arm_reason"]) for row in rows if row["arm_status"] == "censored"
    )
    return {
        "opportunities": len(rows),
        "baseline": base_stats,
        "arm": {
            "all_opportunity": {
                **arm_stats,
                "baseline_rows": base_stats["rows"],
                "baseline_mean_return_pct": base_stats["mean_return_pct"],
                "baseline_win_rate_pct": base_stats["win_rate_pct"],
                "mean_delta_pp": mean_delta,
                "win_delta_pp": win_delta,
            },
            "filled": {
                **filled_arm_stats,
                "baseline_rows": filled_base_stats["rows"],
                "baseline_mean_return_pct": filled_base_stats["mean_return_pct"],
                "baseline_win_rate_pct": filled_base_stats["win_rate_pct"],
                "mean_delta_pp": filled_mean_delta,
                "win_delta_pp": filled_win_delta,
            },
            "resolved_nonfill_counts": dict(sorted(nonfill_counts.items())),
            "unknown_counts": dict(sorted(unknown_counts.items())),
            "censored_counts": dict(sorted(censored_counts.items())),
            "non_overlapping": {
                "decision_dates": len(selected_days),
                "rows": len(non_overlap_rows),
                "arm_mean_return_pct": no_arm_stats["mean_return_pct"],
                "baseline_mean_return_pct": no_base_stats["mean_return_pct"],
                "mean_delta_pp": no_mean_delta,
                "arm_win_rate_pct": no_arm_stats["win_rate_pct"],
                "baseline_win_rate_pct": no_base_stats["win_rate_pct"],
                "win_delta_pp": no_win_delta,
            },
        },
    }


def entry_timing(  # noqa: C901 - explicit paired timing and confirmation audit
    context: Any, index: Mapping[date, int], replay: Any, cost_bps: int | str
) -> dict[str, Any]:
    """Matched-order T1 delay and C1 follow-through confirmation tests."""
    cost = int(cost_bps)
    stress = cost_stress(cost)
    days = list(context.days)
    events_by_key = {
        (event["review"], str(event.get("sleeve"))): event
        for event in replay.selection_events
        if isinstance(event.get("review"), date)
    }
    new_entries: list[dict[str, Any]] = []
    baseline_buy_fills = 0
    additions_excluded = 0
    for fill in replay.fills:
        day, _phase, symbol, side, qty, price, fee, sleeve = fill
        if side != "BUY":
            continue
        if day not in index:
            raise ValueError("baseline buy fill day is outside context grid")
        baseline_buy_fills += 1
        fill_idx = index[day]
        if fill_idx <= 0:
            raise ValueError("baseline buy fill has no prior decision session")
        decision_idx = fill_idx - 1
        decision_day = days[decision_idx]
        event = events_by_key.get((decision_day, str(sleeve)))
        if event is None:
            raise ValueError("baseline buy fill lacks matching selection event")
        held = set(event.get("held") or ())
        if str(symbol) in held:
            additions_excluded += 1
            continue
        new_entries.append(
            {
                "day": decision_day,
                "decision_idx": decision_idx,
                "entry_idx": fill_idx,
                "entry_day": day,
                "sleeve": str(sleeve),
                "symbol": str(symbol),
                "qty": int(qty),
                "entry_open": float(price),
                "fee": float(fee),
            }
        )
    summary: dict[str, Any] = {}
    for horizon in HORIZONS:
        arm_rows: dict[str, dict[str, list[dict[str, Any]]]] = {
            "T1": {"equal": [], "common": []},
            "C1": {"equal": [], "common": []},
        }
        baseline_rows: list[dict[str, Any]] = []
        for row in new_entries:
            decision_idx = row["decision_idx"]
            baseline_exit = row["entry_idx"] + int(horizon)
            baseline_outcome = _baseline_entry_outcome(
                context,
                row["symbol"],
                decision_idx,
                row["entry_idx"],
                row["entry_open"],
                row["qty"],
                row["fee"],
                baseline_exit,
                stress,
            )
            baseline_record = {
                **row,
                "baseline_status": baseline_outcome["status"],
                "baseline_reason": baseline_outcome["reason"],
                "baseline_return": baseline_outcome["net_return_pct"],
            }
            baseline_rows.append(baseline_record)
            if baseline_outcome["status"] != "observed":
                continue
            for arm_name, confirm in (("T1", False), ("C1", True)):
                base = _delayed_entry_base(
                    context,
                    index,
                    row["day"],
                    row["symbol"],
                    row["qty"],
                    stress,
                    confirm=confirm,
                )
                if base["status"] != "filled_entry":
                    for scope in ("equal", "common"):
                        arm_rows[arm_name][scope].append(
                            {
                                **baseline_record,
                                "arm_status": base["status"],
                                "arm_reason": base["reason"],
                                "arm_return": 0.0
                                if base["status"] == "resolved_nonfill"
                                else None,
                            }
                        )
                    continue
                for scope, exit_idx in (
                    ("equal", int(base["entry_idx"]) + int(horizon)),
                    ("common", row["entry_idx"] + int(horizon)),
                ):
                    outcome = _entry_holding_outcome(
                        context,
                        row["symbol"],
                        int(base["entry_idx"]),
                        exit_idx,
                        float(base["entry_open"]),
                        row["qty"],
                        base["buy_cost"],
                        stress,
                    )
                    arm_rows[arm_name][scope].append(
                        {
                            **baseline_record,
                            "arm_status": outcome["status"],
                            "arm_reason": outcome["reason"],
                            "arm_return": outcome["net_return_pct"],
                        }
                    )
        summary[str(horizon)] = {}
        for arm_name in ("T1", "C1"):
            summary[str(horizon)][arm_name] = {
                "equal": _timing_stats_summary(
                    arm_rows[arm_name]["equal"], horizon=horizon
                ),
                "common": _timing_stats_summary(
                    arm_rows[arm_name]["common"], horizon=horizon
                ),
            }
        baseline_observed = [
            row for row in baseline_rows if row["baseline_status"] == "observed"
        ]
        baseline_values = [float(row["baseline_return"]) for row in baseline_observed]
        baseline_summary = _basic_return_stats(baseline_values)
        for arm_name in ("T1", "C1"):
            for scope in ("equal", "common"):
                block = summary[str(horizon)][arm_name][scope]["arm"]
                # Primary bootstrap on day means of arm-minus-baseline all-opportunity.
                rows_for_boot = list(summary_rows(arm_rows[arm_name][scope]))
                if horizon == 20 and scope == "equal" and rows_for_boot:
                    day_values: dict[date, list[float]] = defaultdict(list)
                    for row in rows_for_boot:
                        arm_value = (
                            float(row["arm_return"])
                            if row["arm_status"] == "observed"
                            else 0.0
                        )
                        day_values[date.fromisoformat(str(row["day"]))].append(
                            arm_value - float(row["baseline_return"])
                        )
                    values = {
                        day: statistics.mean(diffs) for day, diffs in day_values.items()
                    }
                    block["bootstrap"] = block_bootstrap_mean(sorted(values), values)
                else:
                    block["bootstrap"] = None
        # Baseline summary is duplicated under both arms above; keep one top-level.
        summary[str(horizon)]["baseline"] = {
            "opportunities": len(new_entries),
            "observed": baseline_summary["rows"],
            "statuses": dict(
                sorted(Counter(row["baseline_status"] for row in baseline_rows).items())
            ),
            **baseline_summary,
        }
    return {
        "cost_bps": cost,
        "counts": {
            "baseline_buy_fills": baseline_buy_fills,
            "baseline_new_entry_fills": len(new_entries),
            "baseline_additions_excluded": additions_excluded,
        },
        "summary": summary,
    }


def reconcile_monthly_counters(
    monthly_months: Sequence[Mapping[str, Any]], census_summary: Mapping[str, Any]
) -> dict[str, Any]:
    """Reconcile census counters with retained #568 monthly attribution counters."""
    monthly: Counter[str] = Counter()
    for row in monthly_months:
        for key, value in (row.get("missed_order_counts") or {}).items():
            monthly[str(key)] += int(value)
    checks = {
        "unfunded_requested_orders": int(monthly["unfunded_requested_orders"])
        == int(census_summary["fill_states"]["unfunded"]),
        "unfilled_reserved_orders": int(monthly["unfilled_reserved_orders"])
        == int(census_summary["fill_states"]["reserved_unfilled"]),
        "end_of_sample_censored_orders": int(monthly["end_of_sample_censored_orders"])
        == int(census_summary["censored_end_of_sample_orders"]),
        "reservation_clipped_orders": int(monthly["reservation_clipped_orders"])
        == int(census_summary["active_requested_gt_reserved_orders"]),
    }
    return {
        "monthly_attribution_totals": dict(sorted(monthly.items())),
        "census": {
            "unfunded_requested_orders": int(census_summary["fill_states"]["unfunded"]),
            "unfilled_reserved_orders": int(
                census_summary["fill_states"]["reserved_unfilled"]
            ),
            "end_of_sample_censored_orders": int(
                census_summary["censored_end_of_sample_orders"]
            ),
            "active_reservation_clipped_orders": int(
                census_summary["active_requested_gt_reserved_orders"]
            ),
            "all_row_requested_gt_reserved_orders": int(
                census_summary["requested_gt_reserved_orders"]
            ),
        },
        "checks": checks,
        "passed": all(checks.values()),
    }


def timing_screen(entry_timing_by_cost: Mapping[str, Any]) -> dict[str, Any]:
    """Apply the predeclared matched-order T1/C1 promising screen."""
    results: dict[str, Any] = {}
    for arm in ("T1", "C1"):
        metrics: dict[str, Any] = {}
        for cost in ("25", "50"):
            arm_block = entry_timing_by_cost[cost]["summary"]["20"][arm]["equal"]["arm"]
            all_opp = arm_block["all_opportunity"]
            filled = arm_block["filled"]
            metrics[cost] = {
                "rows": int(all_opp.get("rows") or 0),
                "mean_delta_pp": all_opp.get("mean_delta_pp"),
                "win_delta_pp": all_opp.get("win_delta_pp"),
                "filled_rows": int(filled.get("rows") or 0),
                "filled_mean_delta_pp": filled.get("mean_delta_pp"),
                "filled_win_delta_pp": filled.get("win_delta_pp"),
            }
        a25 = metrics["25"]
        a50 = metrics["50"]
        count_ok = a25["rows"] >= 100 and a50["rows"] >= 100
        mean25 = a25["mean_delta_pp"]
        win25 = a25["win_delta_pp"]
        screen25 = bool(
            mean25 is not None
            and win25 is not None
            and (
                (mean25 >= 0.25 and win25 >= -0.5) or (win25 >= 1.0 and mean25 >= -0.25)
            )
        )
        mean50 = a50["mean_delta_pp"]
        win50 = a50["win_delta_pp"]
        directional50 = bool(
            mean50 is not None
            and win50 is not None
            and mean50 >= -1.0
            and win50 >= -1.0
            and (mean50 > 0 or win50 > 0)
        )
        paired_ok = True
        for cost in ("25", "50"):
            fm = metrics[cost]["filled_mean_delta_pp"]
            fw = metrics[cost]["filled_win_delta_pp"]
            if (fm is not None and fm <= -1.0) or (fw is not None and fw <= -1.0):
                paired_ok = False
        passed = bool(count_ok and screen25 and directional50 and paired_ok)
        results[arm] = {
            "metrics": metrics,
            "count_ok": count_ok,
            "screen_25bps": screen25,
            "directional_50bps": directional50,
            "paired_fill_no_material_regression": paired_ok,
            "passed": passed,
            "disposition": "eligible_for_separate_validation"
            if passed
            else "rejected_for_this_milestone",
            "promotion": "none; diagnostic screen only",
        }
    return results


def summary_rows(rows: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """Return rows that resolved for the arm comparison (test/diagnostic helper)."""
    return [
        row
        for row in rows
        if row["arm_status"] in {"observed", "resolved_nonfill"}
        and row["baseline_status"] == "observed"
    ]


def selection_evidence(artifact: Any) -> dict[str, Any]:  # noqa: C901 - explicit contract audit
    """Validate and extract retained #568 selection evidence without rerunning it."""
    if not isinstance(artifact, Mapping):
        raise ValueError("invalid stock selection evidence payload")
    if artifact.get("schema") != SELECTION_SCHEMA:
        raise ValueError("invalid stock selection evidence schema")
    if artifact.get("status") != "EXPLORATORY_RECONSTRUCTED_HISTORY":
        raise ValueError("invalid stock selection evidence status")
    if artifact.get("window") != ["2015-01-01", "2026-12-14"]:
        raise ValueError("invalid stock selection evidence window")
    if artifact.get("panel") != "corrected_nifty500":
        raise ValueError("invalid stock selection evidence panel")
    result = artifact.get("result")
    if not isinstance(result, Mapping):
        raise ValueError("missing stock selection result")
    if (
        result.get("panel_kind") != "corrected"
        or result.get("universe") != "NIFTY_500"
        or result.get("sessions") != 2961
    ):
        raise ValueError("invalid stock selection result identity")
    phase1 = result.get("phase1") or {}
    groups = phase1.get("groups") or {}
    cohort_summary: dict[str, Any] = {}
    for group_name in (
        "final_shortlist",
        "next_10_eligible_alternatives",
        "raw_rank_1_10",
        "raw_rank_11_20",
        "raw_rank_21_50",
        "raw_industry_displaced_top50",
    ):
        group = groups.get(group_name) or {}
        cohort_summary[group_name] = {}
        for cost_key in ("25", "50"):
            cost_group = group.get(cost_key) or {}
            if not cost_group:
                continue
            cohort_summary[group_name][cost_key] = {}
            for horizon in HORIZONS:
                horizon_group = cost_group.get(str(horizon)) or {}
                if not horizon_group:
                    continue
                cohort_summary[group_name][cost_key][str(horizon)] = {
                    key: horizon_group.get(key)
                    for key in (
                        "observations",
                        "evenings",
                        "mean_return_pct",
                        "median_return_pct",
                        "win_rate_pct",
                        "status_counts",
                        "partial_fill_pct",
                        "reservation_below_close_target_pct",
                    )
                    if key in horizon_group
                }
    arms: dict[str, Any] = {}
    portfolio = result.get("portfolio_experiments") or {}
    scanner = result.get("experimental_scanner_arms") or {}
    discard = result.get("filter_discard_audit") or {}
    for arm in sorted(portfolio):
        scanner_row = scanner.get(arm)
        arm_entry: dict[str, Any] = {
            "accounts": portfolio.get(arm, {}).get("accounts", {}),
            "deltas": portfolio.get(arm, {}).get("deltas", {}),
        }
        raw_discard = discard.get(arm)
        if isinstance(raw_discard, Mapping):
            if isinstance(raw_discard.get("counts"), Mapping):
                arm_entry["discard_25"] = {
                    **raw_discard["counts"],
                    **{
                        key: value
                        for key, value in raw_discard.items()
                        if key != "counts"
                    },
                }
            else:
                arm_entry["discard_25"] = raw_discard.get("25")
                arm_entry["discard_50"] = raw_discard.get("50")
        if isinstance(scanner_row, Mapping):
            arm_entry["scanner_25_20"] = {
                key: scanner_row.get(key)
                for key in (
                    "valid_full_shortlist_evenings",
                    "mean_return_pct",
                    "win_rate_pct",
                )
                if key in scanner_row
            }
            outcomes = scanner_row.get("outcomes") or {}
            if "25" in outcomes and "20" in outcomes["25"]:
                arm_entry["scanner_25_20"] = outcomes["25"]["20"]
        arms[arm] = arm_entry
    return {
        "schema": artifact["schema"],
        "status": artifact["status"],
        "window": artifact["window"],
        "panel": artifact["panel"],
        "baseline_parity": result.get("baseline_parity"),
        "baseline_metrics": result.get("baseline_replay_metrics"),
        "cohorts": cohort_summary,
        "matched_final_minus_next": phase1.get("matched_industry_liquidity"),
        "arms": arms,
    }


def selection_missed_winners(
    context: Any,
    index: Mapping[date, int],
    evening_records: Sequence[Mapping[str, Any]],
    cost_bps: int | str,
    *,
    baseline_curve: Sequence[float] | None = None,
) -> dict[str, Any]:
    """Count normalized positive next-10 alternatives not selected by R4."""
    cost = int(cost_bps)
    stress = cost_stress(cost)
    cache: dict[tuple[str, date, int, str], dict[str, Any]] = {}
    rows: list[dict[str, Any]] = []
    overlap_with_final10 = 0
    for record in evening_records:
        if not record.get("valid", True):
            continue
        day_string = record.get("day")
        if not isinstance(day_string, str):
            raise ValueError("missing evening decision day")
        decision_day = date.fromisoformat(day_string)
        if decision_day not in index:
            raise ValueError("evening record day outside context grid")
        final10 = set(record.get("shortlist") or ())
        for symbol in record.get("next_10_eligible_alternatives") or []:
            if str(symbol) in final10:
                overlap_with_final10 += 1
            outcomes = {
                str(horizon): normalized_forward_outcome(
                    context,
                    index,
                    str(symbol),
                    decision_day,
                    horizon,
                    stress,
                    cache=cache,
                    baseline_curve=baseline_curve,
                )
                for horizon in HORIZONS
            }
            rows.append(
                {
                    "day": day_string,
                    "year": str(decision_day.year),
                    "symbol": str(symbol),
                    "outcomes": outcomes,
                }
            )
    summary = {
        str(horizon): summarize_outcome_rows(rows, horizon) for horizon in HORIZONS
    }
    by_year: dict[str, Any] = {}
    for year in sorted({row["year"] for row in rows}):
        year_rows = [row for row in rows if row["year"] == year]
        by_year[year] = summarize_outcome_rows(year_rows, 20)
    return {
        "cost_bps": cost,
        "summary": summary,
        "by_year": by_year,
        "evenings": len(evening_records),
        "overlap_with_final10_rows": overlap_with_final10,
        "overlap_with_final10_pct": (
            100.0 * overlap_with_final10 / len(rows) if rows else None
        ),
    }
