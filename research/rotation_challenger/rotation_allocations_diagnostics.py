"""Separate diagnostics for validated issuer identities, overhang positions,
multi-allocation profitability and repeated qualification / accumulation.

These diagnostics inspect completed replay records only.  They never change
ranking, sizing, exposure, exit, cost or execution logic.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date
from itertools import cycle
from statistics import mean, median
from typing import Any

import portfolio_research as research
import rotation_allocations as allocation
import selective_pooled as pooled

COSTS = ("25", "50")
VARIANTS = (
    "Rotation-1",
    "Rotation-2",
    "Rotation-3",
    "Rotation-4",
    "Rotation-5",
    "Rotation-6",
    "Rotation-10",
)
PANEL_ORDER = ("corrected_nifty500", "symmetric_nifty500", "symmetric_nifty200")
ISSUER_CODE_DEFINITION = (
    "validated NSE issuer code ISIN[3:7] from checksum-valid INE/IN9 ISIN"
)


def issuer_map(context: allocation.RotationContext) -> dict[str, str]:
    """Map every admitted symbol to its validated issuer code."""
    result: dict[str, str] = {}
    invalid: list[str] = []
    for symbol, isin in sorted(context.security_ids.items()):
        try:
            result[symbol] = pooled.issuer_code(isin)
        except ValueError:
            invalid.append(symbol)
    if not result:
        raise ValueError("no validated issuer identities")
    return result


def _validate_held_issuers(
    positions: dict[tuple[str, str], dict[str, Any]],
    mapping: dict[str, str],
) -> None:
    missing = sorted(
        {symbol for (_sleeve, symbol), row in positions.items() if row["qty"] > 1e-9}
        - mapping.keys()
    )
    if missing:
        raise ValueError(
            "held symbols lack validated issuer identity: " + ", ".join(missing[:10])
        )


def _mark_price(
    context: allocation.RotationContext, guard: Any, day: date, symbol: str
) -> float | None:
    series = context.panel[0].get(symbol)
    if series is not None:
        idx = series.date_to_idx.get(day)
        if idx is not None:
            return float(series.bars[idx].close)
    if guard is not None:
        try:
            value = float(guard[day][symbol])
        except Exception:
            return None
        if value > 0:
            return value
    return None


def _open_price(
    context: allocation.RotationContext, day: date, symbol: str
) -> float | None:
    series = context.panel[0].get(symbol)
    if series is None:
        return None
    idx = series.date_to_idx.get(day)
    if idx is None:
        return None
    value = float(series.bars[idx].open)
    return value if value > 0 else None


def _review_targets(
    replay: allocation.ReplayResult, days: list[date]
) -> dict[str, list[tuple[int, set[str]]]]:
    schedule = dict(zip(days, cycle(replay.phases)))
    index = {day: i for i, day in enumerate(days)}
    result: dict[str, list[tuple[int, set[str]]]] = defaultdict(list)
    for row in replay.review_targets:
        day = row["day"]
        if day not in index:
            continue
        sleeve = str(schedule[day])
        result[sleeve].append((index[day], set(row["target_weights"])))
    for value in result.values():
        value.sort()
    return result


def _active_targets(
    reviews: dict[str, list[tuple[int, set[str]]]], sleeve: str, day_index: int
) -> set[str]:
    active: set[str] = set()
    for r_index, targets in reviews.get(sleeve, []):
        if r_index >= day_index:
            break
        active = targets
    return active


def _classify_stale(  # noqa: C901 - explicit overhang cause audit
    *,
    context: allocation.RotationContext,
    replay: allocation.ReplayResult,
    days: list[date],
    day_index: int,
    sleeve: str,
    symbol: str,
    reviews: dict[str, list[tuple[int, set[str]]]],
    fills_by_key: dict[tuple[str, str], list[tuple[int, Any]]],
    actions_by_day: dict[date, Any],
    locks: dict[date, Any],
    bonus: dict[date, Any],
    transfers: dict[date, Any],
) -> tuple[str, dict[str, Any]]:
    sleeve_reviews = reviews.get(sleeve, [])
    prior = [(idx, targets) for idx, targets in sleeve_reviews if idx < day_index]
    if not prior:
        return "no_prior_review", {}
    # Find the last review that still included the symbol, then the first
    # subsequent review that removed it.
    last_included = None
    for idx, targets in prior:
        if symbol in targets:
            last_included = idx
    if last_included is None:
        # Could be a transferred successor or a symbol never in this sleeve's
        # reviewed targets.  Check share action / transfer evidence.
        if any(
            symbol in (transfers.get(days[i]) or {})
            for i in range(max(0, day_index - 30), day_index + 1)
        ):
            return "transferred_or_successor_holding", {}
        return "never_in_review_targets", {}
    drop_review_idx = None
    for idx, targets in prior:
        if idx > last_included and symbol not in targets:
            drop_review_idx = idx
            break
    if drop_review_idx is None:
        # Latest review still contained symbol -> this should be an active target.
        return "active_target_mismatch", {}
    exec_idx = drop_review_idx + 1
    detail: dict[str, Any] = {
        "last_target_review": str(days[last_included]),
        "drop_review": str(days[drop_review_idx]),
        "first_expected_sale_session": str(days[exec_idx])
        if exec_idx < len(days)
        else None,
    }
    sells = [
        row
        for row in fills_by_key.get((sleeve, symbol), [])
        if drop_review_idx < row[0] <= day_index and row[1][3] == "SELL"
    ]
    if sells:
        detail["sell_fill_sessions"] = [str(days[row[0]]) for row in sells]
        detail["sold_quantity"] = sum(int(row[1][4]) for row in sells)
        return "partial_exit_residual", detail
    # Corporate action on the first expected sale session cancels pending sells.
    exec_day = days[exec_idx] if exec_idx < len(days) else days[-1]
    if symbol in (actions_by_day.get(exec_day) or {}):
        detail["share_action_session"] = str(exec_day)
        return "share_action_cancelled_sell", detail
    # Bonus / unlisted entitlement restriction.
    bonus_days = [
        days[i]
        for i in range(drop_review_idx + 1, min(day_index, len(days) - 1) + 1)
        if symbol in (bonus.get(days[i]) or {})
    ]
    if bonus_days:
        detail["bonus_restriction_sessions"] = [str(d) for d in bonus_days[:5]]
        return "bonus_restricted_units", detail
    # Review-day close missing (symbol excluded from quoted_book / plan).
    review_day = days[drop_review_idx]
    series = context.panel[0].get(symbol)
    if series is None or review_day not in series.date_to_idx:
        detail["missing_review_close"] = str(review_day)
        return "missing_close_on_review", detail
    # Missing execution quote(s) or locked sell.
    lock_days = [
        days[i]
        for i in range(drop_review_idx + 1, min(day_index, len(days) - 1) + 1)
        if symbol in (locks.get(days[i]) or ())
    ]
    if lock_days:
        detail["locked_sessions"] = [str(d) for d in lock_days[:5]]
        detail["locked_session_count"] = len(lock_days)
        return "locked_symbol_blocked_sell", detail
    missing_open_days = [
        days[i]
        for i in range(drop_review_idx + 1, min(day_index, len(days) - 1) + 1)
        if _open_price(context, days[i], symbol) is None
    ]
    if missing_open_days:
        detail["missing_open_sessions"] = [str(d) for d in missing_open_days[:5]]
        return "missing_open_quote_deferred", detail
    # Liquidity capacity check on the first expected sale session.
    price = _open_price(context, exec_day, symbol)
    reference = context.prior_reference(symbol, exec_day)
    if price is not None:
        capacity = int(0.005 * max(0.0, float(reference)) / price)
        detail["participation_capacity_shares"] = capacity
        detail["reference_traded_value_inr"] = float(reference)
        if capacity <= 0:
            return "liquidity_capacity_blocked", detail
    # A pending sell can also remain because the review target included the
    # symbol and it was never dropped? already excluded.  Fallback is explicit.
    return "other_no_sell_fill", detail


def _trip_metrics(
    trips: list[dict[str, Any]], closing_nav_change: float, total_nav_change: float
) -> dict[str, Any]:
    if not trips:
        return {
            "trips": 0,
            "winners": 0,
            "win_rate_pct": None,
            "net_pnl_inr": 0.0,
            "average_pnl_inr": None,
            "median_pnl_inr": None,
            "fees_inr": 0.0,
            "total_bought_notional_inr": 0.0,
            "return_on_bought_pct": None,
            "average_holding_sessions": None,
            "share_of_closed_pnl_pct": None,
            "share_of_total_nav_change_pct": None,
        }
    pnls = [float(t["net_pnl"]) for t in trips]
    fees = sum(float(t["fees"]) for t in trips)
    bought = sum(float(t["total_bought_notional"]) for t in trips)
    total = sum(pnls)
    return {
        "trips": len(trips),
        "winners": sum(p > 0 for p in pnls),
        "win_rate_pct": 100.0 * sum(p > 0 for p in pnls) / len(pnls),
        "net_pnl_inr": total,
        "average_pnl_inr": mean(pnls),
        "median_pnl_inr": median(pnls),
        "fees_inr": fees,
        "total_bought_notional_inr": bought,
        "return_on_bought_pct": 100.0 * total / bought if bought else None,
        "average_holding_sessions": mean(float(t["holding_sessions"]) for t in trips),
        "share_of_closed_pnl_pct": 100.0 * total / closing_nav_change
        if closing_nav_change
        else None,
        "share_of_total_nav_change_pct": 100.0 * total / total_nav_change
        if total_nav_change
        else None,
    }


def analyze_replay(  # noqa: C901 - explicit diagnostic ledger
    context: allocation.RotationContext,
    replay: allocation.ReplayResult,
    *,
    allocations: int,
    cost_bps: int,
    collect_overhang_detail: bool = True,
) -> dict[str, Any]:
    days = replay.days
    index_by_day = {day: i for i, day in enumerate(days)}
    issuer = issuer_map(context)
    actions = context.filtered_mapping(context.actions, set(days))
    locks = context.filtered_mapping(context.locks, set(days))
    bonus = context.filtered_mapping(context.bonus, set(days))
    transfers = (
        context.filtered_mapping(context.transfers, set(days))
        if context.panel_kind == "corrected"
        else {}
    )
    guard = replay.guard if context.panel_kind == "corrected" else None
    fills_by_day: dict[date, list[tuple[Any, ...]]] = defaultdict(list)
    fills_by_key: dict[tuple[str, str], list[tuple[int, Any]]] = defaultdict(list)
    for fill in replay.fills:
        day = fill[0]
        fills_by_day[day].append(fill)
        fills_by_key[(str(fill[7]), fill[2])].append((index_by_day[day], fill))
    for value in fills_by_key.values():
        value.sort(key=lambda row: row[0])

    # Position ledger at sleeve/symbol level.  Basis includes buy fees; sale
    # fees reduce proceeds; realized + unrealized reconciles to NAV change.
    positions: dict[tuple[str, str], dict[str, Any]] = {}
    prev_values: dict[str, float] = {}
    prev_sleeves: dict[str, int] = {}
    trips: list[dict[str, Any]] = []
    ever_held: set[str] = set()
    daily_overlap_pnl: dict[int, dict[str, float]] = defaultdict(
        lambda: {"pnl": 0.0, "symbol_days": 0, "exposure_sum": 0.0}
    )
    symbol_total_pnl: dict[str, float] = defaultdict(float)
    symbol_max_overlap: dict[str, int] = defaultdict(int)
    symbol_days: dict[str, int] = defaultdict(int)
    daily_snapshots: list[dict[str, dict[str, float]]] = []
    daily_position_counts: list[int] = []
    daily_stale_counts: list[int] = []
    daily_unique_symbols: list[int] = []
    daily_unique_issuers: list[int] = []
    daily_max_symbol_conc: list[float] = []
    daily_max_issuer_conc: list[float] = []
    daily_max_sector_conc: list[float] = []
    daily_multi_symbols: list[int] = []
    daily_multi_issuers: list[int] = []
    max_overlap_seen = 0
    max_reconcile_error = 0.0
    reviews = _review_targets(replay, days)

    for i, day in enumerate(days):
        for symbol, multiplier in (actions.get(day) or {}).items():
            factor = float(multiplier)
            for (_sleeve, sym), row in positions.items():
                if sym == symbol:
                    row["qty"] *= factor
        cash_flow: dict[str, float] = defaultdict(float)
        for fill in fills_by_day.get(day, []):
            _d, _phase, symbol, side, qty, price, fee, sleeve_raw = fill
            sleeve = str(sleeve_raw)
            key = (sleeve, symbol)
            qty_f = float(qty)
            price_f = float(price)
            fee_f = float(fee)
            if side == "BUY":
                held_any = any(
                    row["qty"] > 1e-9
                    for (s, sym), row in positions.items()
                    if sym == symbol
                )
                row = positions.get(key)
                if row is None:
                    row = {
                        "symbol": symbol,
                        "sleeve": sleeve,
                        "entry_idx": i,
                        "entry_day": day,
                        "qty": 0.0,
                        "basis": 0.0,
                        "realized": 0.0,
                        "fees": 0.0,
                        "buys": [],
                        "sells": [],
                        "entry_type": (
                            "repeat_company_other_allocations"
                            if held_any
                            else "new_company_purchase"
                        ),
                        "reentry": symbol in ever_held,
                        "transferred_from": [],
                    }
                    positions[key] = row
                row["buys"].append(
                    {
                        "day_index": i,
                        "day": str(day),
                        "qty": qty_f,
                        "price": price_f,
                        "fee": fee_f,
                        "held_before_qty": row["qty"],
                        "held_other_allocation": held_any,
                    }
                )
                row["qty"] += qty_f
                row["basis"] += qty_f * price_f + fee_f
                row["fees"] += fee_f
                cash_flow[symbol] -= qty_f * price_f + fee_f
                ever_held.add(symbol)
            elif side == "SELL":
                row = positions.get(key)
                if row is None or row["qty"] <= 0 or qty_f > row["qty"] + 1e-6:
                    raise ValueError(
                        f"invalid sale in diagnostic ledger: {sleeve} {symbol} {day}"
                    )
                before = row["qty"]
                removed = row["basis"] * min(1.0, qty_f / before)
                proceeds = qty_f * price_f - fee_f
                realized = proceeds - removed
                row["realized"] += realized
                row["basis"] -= removed
                row["qty"] -= qty_f
                row["fees"] += fee_f
                row["sells"].append(
                    {
                        "day_index": i,
                        "day": str(day),
                        "qty": qty_f,
                        "price": price_f,
                        "fee": fee_f,
                        "closed_sleeve_trip": row["qty"] <= 1e-6,
                    }
                )
                cash_flow[symbol] += qty_f * price_f - fee_f
                if row["qty"] <= 1e-6:
                    mark_price = _mark_price(context, guard, day, symbol)
                    if mark_price is None:
                        mark_price = price_f
                    trips.append(
                        {
                            "symbol": symbol,
                            "issuer": issuer[symbol],
                            "sleeve": sleeve,
                            "entry_idx": row["entry_idx"],
                            "exit_idx": i,
                            "entry": str(row["entry_day"]),
                            "exit": str(day),
                            "net_pnl": row["realized"],
                            "fees": row["fees"],
                            "buys": row["buys"],
                            "sells": row["sells"],
                            "buy_count": len(row["buys"]),
                            "sell_count": len(row["sells"]),
                            "entry_type": row["entry_type"],
                            "reentry": row["reentry"],
                            "total_bought_notional": sum(
                                b["qty"] * b["price"] + b["fee"] for b in row["buys"]
                            ),
                            "holding_sessions": i - row["entry_idx"] + 1,
                        }
                    )
                    del positions[key]
            else:
                raise ValueError("unsupported fill side in diagnostic ledger")
        # Position transfers occur at the close after executions.
        for old, new in (transfers.get(day) or {}).items():
            if old in prev_values:
                prev_values[new] = prev_values.get(new, 0.0) + prev_values.pop(old)
            for (sleeve, sym), row in list(positions.items()):
                if sym != old:
                    continue
                dst = (sleeve, new)
                if dst in positions and positions[dst] is not row:
                    other = positions[dst]
                    other["qty"] += row["qty"]
                    other["basis"] += row["basis"]
                    other["realized"] += row["realized"]
                    other["fees"] += row["fees"]
                    other["buys"].extend(row["buys"])
                    other["sells"].extend(row["sells"])
                    other["entry_idx"] = min(other["entry_idx"], row["entry_idx"])
                    other["entry_day"] = min(other["entry_day"], row["entry_day"])
                    other["transferred_from"].append(old)
                    del positions[(sleeve, sym)]
                else:
                    row["symbol"] = new
                    row["transferred_from"].append(old)
                    positions[dst] = positions.pop((sleeve, sym))
        _validate_held_issuers(positions, issuer)
        symbol_values: dict[str, float] = defaultdict(float)
        sleeve_symbols: dict[str, set[str]] = defaultdict(set)
        snapshot: dict[str, dict[str, float]] = {}
        positions_count = 0
        active_sleeves_count: set[str] = set()
        for (sleeve, symbol), row in positions.items():
            if row["qty"] <= 1e-9:
                continue
            mark = _mark_price(context, guard, day, symbol)
            if mark is None:
                raise ValueError(f"missing mark for held symbol {symbol} on {day}")
            value = row["qty"] * mark
            symbol_values[symbol] += value
            sleeve_symbols[symbol].add(sleeve)
            snapshot.setdefault(sleeve, {})[symbol] = row["qty"]
            positions_count += 1
            active_sleeves_count.add(sleeve)
        issuer_values: dict[str, float] = defaultdict(float)
        for symbol, value in symbol_values.items():
            issuer_values[issuer[symbol]] += value
        issuer_sleeves: dict[str, set[str]] = defaultdict(set)
        for symbol, sleeves in sleeve_symbols.items():
            issuer_sleeves[issuer[symbol]].update(sleeves)
        sector_values: dict[str, float] = defaultdict(float)
        for symbol, value in symbol_values.items():
            sector_values[str(context.sectors.get(symbol, "Unknown"))] += value
        nav = float(replay.curve[i + 1])
        total_contrib = 0.0
        end_overlaps = {sym: len(sleeves) for sym, sleeves in sleeve_symbols.items()}
        for symbol in sorted(set(prev_values) | set(symbol_values) | set(cash_flow)):
            contribution = (
                symbol_values.get(symbol, 0.0)
                - prev_values.get(symbol, 0.0)
                + cash_flow.get(symbol, 0.0)
            )
            total_contrib += contribution
            overlap = max(prev_sleeves.get(symbol, 0), end_overlaps.get(symbol, 0))
            symbol_total_pnl[symbol] += contribution
            if symbol in end_overlaps:
                symbol_days[symbol] += 1
                symbol_max_overlap[symbol] = max(
                    symbol_max_overlap[symbol], end_overlaps[symbol]
                )
            if overlap:
                bucket = daily_overlap_pnl[overlap]
                bucket["pnl"] += contribution
                bucket["symbol_days"] += 1
        reconcile_error = abs(total_contrib - (nav - float(replay.curve[i])))
        max_reconcile_error = max(max_reconcile_error, reconcile_error)
        if reconcile_error > 0.05:
            raise ValueError(
                f"diagnostic daily P&L does not reconcile on {day}: {reconcile_error}"
            )
        for symbol, value in symbol_values.items():
            overlap = end_overlaps[symbol]
            daily_overlap_pnl[overlap]["exposure_sum"] += value
        # Daily holdings / issuer concentration diagnostics.
        symbol_conc = max(
            (100.0 * value / nav for value in symbol_values.values()), default=0.0
        )
        issuer_conc = max(
            (100.0 * value / nav for value in issuer_values.values()), default=0.0
        )
        sector_conc = max(
            (100.0 * value / nav for value in sector_values.values()), default=0.0
        )
        multi_symbols = sum(len(sleeves) > 1 for sleeves in sleeve_symbols.values())
        multi_issuers = sum(len(sleeves) > 1 for sleeves in issuer_sleeves.values())
        max_overlap_seen = max(max_overlap_seen, max(end_overlaps.values(), default=0))
        daily_snapshots.append(snapshot)
        daily_position_counts.append(positions_count)
        daily_unique_symbols.append(len(symbol_values))
        daily_unique_issuers.append(len(issuer_values))
        daily_max_symbol_conc.append(symbol_conc)
        daily_max_issuer_conc.append(issuer_conc)
        daily_max_sector_conc.append(sector_conc)
        daily_multi_symbols.append(multi_symbols)
        daily_multi_issuers.append(multi_issuers)
        # Stale count uses targets active at this day's open (reviews before day).
        stale = 0
        all_targets: dict[str, set[str]] = {}
        for sleeve, symbols in snapshot.items():
            targets = all_targets.setdefault(
                sleeve, _active_targets(reviews, sleeve, i)
            )
            stale += sum(sym not in targets for sym in symbols)
        daily_stale_counts.append(stale)
        prev_values = dict(symbol_values)
        prev_sleeves = dict(end_overlaps)

    # Reconstruct open positions at end.
    last_day = days[-1]
    open_positions: list[dict[str, Any]] = []
    for (sleeve, symbol), row in positions.items():
        if row["qty"] <= 1e-6:
            continue
        mark = _mark_price(context, guard, last_day, symbol)
        if mark is None:
            raise ValueError(f"missing terminal mark for {symbol}")
        unrealized = row["qty"] * mark - row["basis"]
        net = row["realized"] + unrealized
        open_positions.append(
            {
                "symbol": symbol,
                "issuer": issuer[symbol],
                "sleeve": sleeve,
                "entry_idx": row["entry_idx"],
                "entry": str(row["entry_day"]),
                "exit_idx": len(days) - 1,
                "exit": str(last_day),
                "qty": row["qty"],
                "basis": row["basis"],
                "realized_partial_pnl": row["realized"],
                "unrealized_pnl": unrealized,
                "net_pnl": net,
                "fees": row["fees"],
                "buys": row["buys"],
                "sells": row["sells"],
                "buy_count": len(row["buys"]),
                "sell_count": len(row["sells"]),
                "entry_type": row["entry_type"],
                "reentry": row["reentry"],
                "total_bought_notional": sum(
                    b["qty"] * b["price"] + b["fee"] for b in row["buys"]
                ),
                "holding_sessions": len(days) - row["entry_idx"],
            }
        )
    # Tag trips / open positions with repeated scanner qualification and
    # max concurrent allocations during the holding interval.
    shortlists = [set(context.orders[i].get("breadth", {})) for i in range(len(days))]
    overlap_by_day: list[dict[str, int]] = []
    for snapshot in daily_snapshots:
        counts: dict[str, int] = defaultdict(int)
        for sleeve_symbols in snapshot.values():
            for symbol in sleeve_symbols:
                counts[symbol] += 1
        overlap_by_day.append(dict(counts))

    def tag(record: dict[str, Any]) -> None:
        entry_idx = record["entry_idx"]
        exit_idx = record["exit_idx"]
        lo = max(0, entry_idx - 1)
        hi = len(days) if record.get("open_position") else min(exit_idx, len(days) - 1)
        appearances = sum(record["symbol"] in shortlists[k] for k in range(lo, hi))
        record["scanner_qualification_appearances"] = appearances
        record["repeated_qualification"] = appearances >= 2
        record["accumulated"] = record["buy_count"] >= 2
        record["additional_buy_count"] = max(0, record["buy_count"] - 1)
        record["max_concurrent_allocations"] = max(
            (
                overlap_by_day[k].get(record["symbol"], 0)
                for k in range(max(0, entry_idx), min(exit_idx, len(days) - 1) + 1)
            ),
            default=0,
        )
        record["entry_concurrent_allocations"] = overlap_by_day[entry_idx].get(
            record["symbol"], 0
        )

    for trip in trips:
        tag(trip)
    for row in open_positions:
        row["open_position"] = True
        tag(row)

    total_nav_change = float(replay.curve[-1] - replay.curve[0])
    closed_pnl = sum(float(t["net_pnl"]) for t in trips)
    open_pnl = sum(float(t["net_pnl"]) for t in open_positions)
    reconciliation_error = closed_pnl + open_pnl - total_nav_change
    if abs(reconciliation_error) > 0.05:
        raise ValueError(
            f"diagnostic trip reconciliation failed: {reconciliation_error}"
        )

    def group_summary(grouped: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
        return {
            key: _trip_metrics(rows, closed_pnl, total_nav_change)
            for key, rows in sorted(grouped.items())
        }

    repeated_groups: dict[str, list[dict[str, Any]]] = {"false": [], "true": []}
    accumulation_groups: dict[str, list[dict[str, Any]]] = {"false": [], "true": []}
    combo_groups: dict[str, list[dict[str, Any]]] = {
        "neither": [],
        "repeated_qualification_only": [],
        "accumulation_only": [],
        "both": [],
    }
    entry_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    overlap_groups: dict[str, list[dict[str, Any]]] = {
        str(k): [] for k in range(1, allocations + 1)
    }
    for trip in trips:
        repeated_groups[str(trip["repeated_qualification"]).lower()].append(trip)
        accumulation_groups[str(trip["accumulated"]).lower()].append(trip)
        combo = (
            "both"
            if trip["repeated_qualification"] and trip["accumulated"]
            else "repeated_qualification_only"
            if trip["repeated_qualification"]
            else "accumulation_only"
            if trip["accumulated"]
            else "neither"
        )
        combo_groups[combo].append(trip)
        entry_groups[trip["entry_type"]].append(trip)
        overlap_groups[str(trip["max_concurrent_allocations"])].append(trip)

    open_groups: dict[str, list[dict[str, Any]]] = {
        "all": open_positions,
        "repeated_true": [p for p in open_positions if p["repeated_qualification"]],
        "repeated_false": [
            p for p in open_positions if not p["repeated_qualification"]
        ],
        "accumulated_true": [p for p in open_positions if p["accumulated"]],
        "accumulated_false": [p for p in open_positions if not p["accumulated"]],
    }
    open_summary = {
        key: {
            "positions": len(rows),
            "winners": sum(float(r["net_pnl"]) > 0 for r in rows),
            "net_pnl_inr": sum(float(r["net_pnl"]) for r in rows),
            "unrealized_pnl_inr": sum(float(r["unrealized_pnl"]) for r in rows),
            "realized_partial_pnl_inr": sum(
                float(r["realized_partial_pnl"]) for r in rows
            ),
            "fees_inr": sum(float(r["fees"]) for r in rows),
        }
        for key, rows in open_groups.items()
    }

    # Daily overlap contribution summary.
    daily_overlap_summary: dict[str, Any] = {}
    for k in range(1, allocations + 1):
        bucket = daily_overlap_pnl.get(
            k, {"pnl": 0.0, "symbol_days": 0, "exposure_sum": 0.0}
        )
        daily_overlap_summary[str(k)] = {
            "net_pnl_contribution_inr": bucket["pnl"],
            "share_of_total_nav_change_pct": (
                100.0 * bucket["pnl"] / total_nav_change if total_nav_change else None
            ),
            "symbol_days": int(bucket["symbol_days"]),
            "mean_aggregate_bucket_exposure_per_day_inr": (
                bucket["exposure_sum"] / len(days) if days else None
            ),
        }
    symbol_lifetime: dict[str, Any] = {}
    for k in range(1, allocations + 1):
        symbols = [s for s, max_k in symbol_max_overlap.items() if max_k == k]
        pnl_values = [symbol_total_pnl[s] for s in symbols]
        symbol_lifetime[str(k)] = {
            "symbols": len(symbols),
            "winners": sum(v > 0 for v in pnl_values),
            "net_pnl_inr": sum(pnl_values),
            "average_pnl_inr": mean(pnl_values) if pnl_values else None,
            "median_pnl_inr": median(pnl_values) if pnl_values else None,
            "share_of_total_nav_change_pct": (
                100.0 * sum(pnl_values) / total_nav_change if total_nav_change else None
            ),
        }

    # Overhang explanation: identify maximum position day and stale reasons.
    nominal = 10 * allocations
    max_positions = max(daily_position_counts)
    max_days = [
        str(days[i])
        for i, value in enumerate(daily_position_counts)
        if value == max_positions
    ]
    max_idx = max(
        i for i, value in enumerate(daily_position_counts) if value == max_positions
    )
    overhang_days = [
        {
            "day": str(days[i]),
            "allocation_positions": daily_position_counts[i],
            "stale_positions": daily_stale_counts[i],
            "unique_symbols": daily_unique_symbols[i],
            "unique_issuers": daily_unique_issuers[i],
        }
        for i in range(len(days))
        if daily_position_counts[i] > nominal
    ]
    max_day_detail: dict[str, Any] = {
        "day": str(days[max_idx]),
        "nominal_target_positions": nominal,
        "allocation_positions": daily_position_counts[max_idx],
        "stale_positions": daily_stale_counts[max_idx],
        "unique_symbols": daily_unique_symbols[max_idx],
        "unique_issuers": daily_unique_issuers[max_idx],
        "per_sleeve_positions": {
            sleeve: len(symbols) for sleeve, symbols in daily_snapshots[max_idx].items()
        },
    }
    stale_details: list[dict[str, Any]] = []
    stale_reason_counts: Counter[str] = Counter()
    stale_reason_qty: Counter[str] = Counter()
    if collect_overhang_detail:
        snapshot = daily_snapshots[max_idx]
        for sleeve, symbols in snapshot.items():
            targets = _active_targets(reviews, sleeve, max_idx)
            for symbol in sorted(symbols):
                if symbol in targets:
                    continue
                reason, detail = _classify_stale(
                    context=context,
                    replay=replay,
                    days=days,
                    day_index=max_idx,
                    sleeve=sleeve,
                    symbol=symbol,
                    reviews=reviews,
                    fills_by_key=fills_by_key,
                    actions_by_day=actions,
                    locks=locks,
                    bonus=bonus,
                    transfers=transfers,
                )
                stale_reason_counts[reason] += 1
                stale_reason_qty[reason] += symbols[symbol]
                stale_details.append(
                    {
                        "sleeve": sleeve,
                        "symbol": symbol,
                        "issuer": issuer.get(symbol),
                        "qty": symbols[symbol],
                        "reason": reason,
                        **detail,
                    }
                )
        max_day_detail["stale_reason_counts"] = dict(
            sorted(stale_reason_counts.items())
        )
        max_day_detail["stale_reason_quantities"] = {
            key: float(value) for key, value in sorted(stale_reason_qty.items())
        }
        max_day_detail["stale_positions_detail"] = stale_details
    # Also calculate max-overhang days without full classification.
    overhang_days_sorted = sorted(
        overhang_days,
        key=lambda row: (-row["allocation_positions"], row["day"]),
    )[:20]

    nav_sha256 = research.paper_digest(replay.curve)
    fills_sha256 = research.paper_digest(
        [[str(day), *row] for day, *row in replay.fills]
    )
    return {
        "allocations": allocations,
        "cost_bps": cost_bps,
        "nav_sha256": nav_sha256,
        "fills_sha256": fills_sha256,
        "ending_equity_inr": float(replay.curve[-1]),
        "sessions": len(days),
        "issuer_identity": {
            "definition": ISSUER_CODE_DEFINITION,
            "validated_symbols": len(issuer),
            "distinct_issuers": len(set(issuer.values())),
            "symbols_sharing_issuer": sum(
                count > 1 for count in Counter(issuer.values()).values()
            ),
            "average_unique_symbols_held": mean(daily_unique_symbols),
            "maximum_unique_symbols_held": max(daily_unique_symbols, default=0),
            "average_unique_issuers_held": mean(daily_unique_issuers),
            "maximum_unique_issuers_held": max(daily_unique_issuers, default=0),
            "average_allocation_positions_held": mean(daily_position_counts),
            "maximum_allocation_positions_held": max(daily_position_counts, default=0),
            "maximum_symbol_concentration_pct": max(daily_max_symbol_conc, default=0.0),
            "maximum_issuer_concentration_pct": max(daily_max_issuer_conc, default=0.0),
            "maximum_sector_and_industry_proxy_concentration_pct": max(
                daily_max_sector_conc, default=0.0
            ),
            "maximum_symbols_held_in_multiple_allocations": max(
                daily_multi_symbols, default=0
            ),
            "average_symbols_held_in_multiple_allocations": mean(daily_multi_symbols),
            "maximum_issuers_held_in_multiple_allocations": max(
                daily_multi_issuers, default=0
            ),
            "average_issuers_held_in_multiple_allocations": mean(daily_multi_issuers),
        },
        "position_overhang": {
            "nominal_target_positions": nominal,
            "maximum_allocation_positions": max_positions,
            "maximum_day": str(days[max_idx]),
            "maximum_days": max_days,
            "days_above_nominal_target": len(overhang_days),
            "share_of_sessions_above_nominal_pct": 100.0
            * len(overhang_days)
            / len(days),
            "average_stale_positions_on_overhang_days": (
                mean(row["stale_positions"] for row in overhang_days)
                if overhang_days
                else 0.0
            ),
            "max_day_detail": max_day_detail,
            "top_overhang_days": overhang_days_sorted,
        },
        "multi_allocation_profitability": {
            "maximum_concurrent_allocations_seen": max_overlap_seen,
            "closed_sleeve_trips_by_max_concurrent_allocations": group_summary(
                overlap_groups
            ),
            "daily_symbol_contribution_by_concurrent_allocations": daily_overlap_summary,
            "symbol_lifetime_contribution_by_max_concurrent_allocations": symbol_lifetime,
        },
        "repeated_qualification_accumulation": {
            "definition": {
                "repeated_qualification": "symbol appears in the unchanged scanner shortlist on at least two decision closes while held (including entry decision)",
                "accumulated": "at least two BUY fills for the same sleeve/symbol trip (initial entry plus at least one additional buy before flat exit)",
                "trip_unit": "sleeve-level flat-to-flat instrument episode; symbol-wide episodes are separate in the main report",
            },
            "closed_trips_all": _trip_metrics(trips, closed_pnl, total_nav_change),
            "closed_trips_by_repeated_qualification": group_summary(repeated_groups),
            "closed_trips_by_accumulation": group_summary(accumulation_groups),
            "closed_trips_by_combination": group_summary(combo_groups),
            "closed_trips_by_entry_type": group_summary(entry_groups),
            "open_positions": open_summary,
            "reconciliation": {
                "closed_trip_pnl_inr": closed_pnl,
                "open_position_net_pnl_inr": open_pnl,
                "total_nav_change_inr": total_nav_change,
                "difference_inr": reconciliation_error,
                "max_daily_reconciliation_error_inr": max_reconcile_error,
            },
        },
    }


def analyze_panel(
    context: allocation.RotationContext,
    *,
    panel_id: str,
    cost_levels: tuple[int, ...] = (25, 50),
) -> dict[str, Any]:
    """Run every variant at both cost levels and return panel diagnostics."""
    # Pre-compute trigger flags and references if not already prepared.
    for cost in cost_levels:
        if cost not in context.trigger_flags:
            metrics, flags, diagnostics, ref_curve = allocation.compute_daily_reference(
                context, cost
            )
            context.daily_reference_curves[cost] = ref_curve
            context.trigger_flags[cost] = flags
            context.trigger_diagnostics[cost] = diagnostics
            context.daily_reference_metrics[cost] = metrics
    results: dict[str, dict[str, Any]] = {}
    for cost in cost_levels:
        cost_key = str(cost)
        results[cost_key] = {}
        for spec in allocation.variants():
            replay = allocation.run_variant(
                context,
                spec.allocations,
                cost_bps=cost,
                flags=context.trigger_flags[cost],
            )
            results[cost_key][spec.label] = analyze_replay(
                context,
                replay,
                allocations=spec.allocations,
                cost_bps=cost,
                collect_overhang_detail=True,
            )
    return {
        "panel_id": panel_id,
        "panel_kind": context.panel_kind,
        "universe": context.universe,
        "sessions": len(context.days),
        "context_sha256": context.context_sha256,
        "data_content_sha256": context.data_sha256,
        "results": results,
    }


if __name__ == "__main__":  # pragma: no cover - CLI lives in runner module
    raise SystemExit("Use run_rotation_allocation_diagnostics.py")
