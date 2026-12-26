"""Fresh matched Nifty 200 / Nifty 500 Selective Sizing simulations.

Three arms share the same dated membership path, prices, costs and calendar:
``rank-first-daily`` (matched weak-market-retention rotating control),
``selective-sizing-rotating`` (the original four-book Selective Sizing
control), and ``selective-sizing-pooled`` (one shared whole-account portfolio
reviewed every session with the original Selective Sizing trigger retained).
Every result is research-only.  No broker, paper or scheduled default changes.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter, defaultdict
from datetime import date, datetime
from math import isclose
from pathlib import Path
from statistics import mean
from typing import Any
from unittest.mock import patch

import delivery_bear_hold
import delivery_costs
import performance_contract as perf_contract
import portfolio_research as research
import precommitted
import selective_pooled as pooled
import study


def _membership_inputs(root: Path):
    notice_path = study.HERE / "historical_membership_notices.csv"
    events = research.membership_notices(notice_path)
    noticed = {symbol: set() for rows in events.values() for symbol, _, _ in rows}
    restored = research.calendar_restoration_receipt(root)
    snapshots, prices, sessions = research.matrix_inputs(
        root,
        noticed_symbols=noticed,
        restored_receipt=restored,
    )
    common, _ = research.build_panel(snapshots["nifty500"][0], prices, sessions)
    report_cross = common[1]
    return notice_path, events, noticed, snapshots, prices, sessions, report_cross


def load_panel(label: str, root: Path, inputs):
    notice_path, events, noticed, snapshots, prices, sessions, report_cross = inputs
    anchored, meta = snapshots[label]
    captured = datetime.fromisoformat(meta["retrieved_at"]).date()
    anchor_day = max(day for day in sessions if day <= captured)
    resolved, aliases = research.membership_aliases(events[label], anchored, noticed)
    symbols, raw, statuses = research.membership_security_panel(
        label, snapshots, prices, sessions, noticed, resolved
    )
    windows, conflicts = research.membership_intervals(resolved, anchor_day, anchored)
    if label == "nifty500":
        windows.insert(
            0,
            (
                "CUPID",
                date(2026, 3, 31),
                date(2026, 9, 30),
                False,
                "march_snapshot_september_admission",
            ),
        )
    panel, blocked, coverage = research.membership_panel(
        raw, anchored, anchored, anchor_day, windows
    )
    actions, unresolved, revisions, audit = research.match_retained_actions(
        root, symbols, prices, sessions
    )
    locks, bonus_evidence = research.verified_bonus_exceptions(
        panel, symbols, actions, unresolved, revisions, audit
    )
    featured = research.membership_cross_section(
        research.causal_feature_panel(panel, actions, compute_cross=False)
    )
    return {
        "panel": panel,
        "featured": featured,
        "symbols": symbols,
        "actions": actions,
        "locks": locks,
        "blocked": blocked,
        "bonus": {},
        "bonus_evidence": bonus_evidence,
        "unresolved": unresolved,
        "coverage": coverage,
        "aliases": aliases,
        "anchor_day": anchor_day,
        "meta": meta,
        "conflicts": conflicts,
    }


def _daily_inputs(data):
    panel = data["panel"]
    featured = data["featured"]
    days = panel[-1]
    daily_orders, rankings = research.rank_first_order_provenance(
        featured, panel[0], review_indices=range(len(days))
    )
    regimes = research.daily_retention_decision_regimes(featured, daily_orders)
    schedule = research.daily_rank_first_schedule(days)
    indexes = {day: i for i, day in enumerate(days)}
    return daily_orders, rankings, regimes, schedule, indexes


def _control_retain(regimes, rankings, indexes, sectors):
    def retain(day, book, weights):
        rank = rankings[indexes[day]]
        regime = regimes[day]
        native = research.daily_chronology_weights(
            regime, book, weights, rank, sectors, set()
        )
        return delivery_bear_hold.adjust(regime[-1], book, rank, native, sectors, set())

    return retain


def _execution(data, fills, extra):
    security_ids = {s: v[0] for s, v in data["symbols"].items()}
    return delivery_costs.DeliveryExecution(fills, security_ids, extra_bps=extra)


def _official_control(data, daily_orders, regimes, schedule, rankings, indexes, extra):
    panel = data["panel"]
    featured = data["featured"]
    fills: list[tuple[Any, ...]] = []
    execution = _execution(data, fills, extra)
    budget = precommitted.LiquidityBudget(
        precommitted.prior_traded_value(panel[0], featured[1][0]), 0.005
    )
    retain = _control_retain(regimes, rankings, indexes, featured[2])
    curve, fills = research.matrix_account(
        panel,
        featured,
        {},
        daily_orders,
        "breadth_buffer",
        0,
        1_000_000,
        data["actions"],
        data["locks"],
        entry_blocked=data["blocked"],
        announced_exits=None,
        liquidity=budget,
        reserve_by_rank=True,
        whole_shares=True,
        position_transfers=None,
        bonus_trade_restrictions=data["bonus"],
        review_schedule=schedule,
        rebalance_weights=retain,
        delivery_execution=execution,
        delivery_capacity_v2=False,
    )
    return curve, fills, execution, None, None


def _rotating_selective(
    data, daily_orders, flags, regimes, schedule, rankings, indexes, extra
):
    panel = data["panel"]
    featured = data["featured"]
    fills: list[tuple[Any, ...]] = []
    execution = _execution(data, fills, extra)
    budget = precommitted.LiquidityBudget(
        precommitted.prior_traded_value(panel[0], featured[1][0]), 0.005
    )
    review = pooled.make_selective_review(
        regimes, rankings, indexes, featured[2], flags
    )
    curve, fills = research.matrix_account(
        panel,
        featured,
        {},
        daily_orders,
        "breadth_buffer",
        0,
        1_000_000,
        data["actions"],
        data["locks"],
        entry_blocked=data["blocked"],
        announced_exits=None,
        liquidity=budget,
        reserve_by_rank=True,
        whole_shares=True,
        position_transfers=None,
        bonus_trade_restrictions=data["bonus"],
        review_schedule=schedule,
        rebalance_weights=review,
        delivery_execution=execution,
        delivery_capacity_v2=False,
    )
    return curve, fills, execution, review, None


def _pooled_selective(data, daily_orders, flags, regimes, rankings, indexes, extra):
    panel = data["panel"]
    featured = data["featured"]
    days = panel[-1]
    fills: list[tuple[Any, ...]] = []
    execution = _execution(data, fills, extra)
    budget = precommitted.LiquidityBudget(
        precommitted.prior_traded_value(panel[0], featured[1][0]), 0.005
    )
    planner = pooled.SelectivePooledPlanner(
        execution, data["symbols"], featured[2], featured[2]
    )
    review = pooled.make_selective_review(
        regimes, rankings, indexes, featured[2], flags
    )

    def marked_review(day, book, weights):
        planner.mark_review(day, book)
        return review(day, book, weights)

    schedule = dict.fromkeys(days, 0)
    events: list[dict[str, Any]] = []
    with (
        patch.object(precommitted, "plan", planner.plan),
        patch.object(precommitted, "execute", execution.executor(precommitted.execute)),
    ):
        steps = precommitted.simulation_steps(
            panel,
            daily_orders,
            "breadth",
            0,
            0,
            {},
            fills=fills,
            rebalance_interval=1,
            capital=1_000_000,
            share_actions=data["actions"],
            locked_symbols=data["locks"],
            entry_blocked=data["blocked"],
            liquidity=budget,
            reserve_by_rank=True,
            whole_shares=True,
            position_transfers=None,
            bonus_trade_restrictions=data["bonus"],
            review_schedule=schedule,
            rebalance_weights=marked_review,
            delivery_capacity_v2=True,
            selection_events=events,
        )
        curve, *_ = precommitted.finish_simulation(steps)
    pooled.verify_pooled_fills(
        panel, fills, data["actions"], data["locks"], data["blocked"]
    )
    return curve, fills, execution, review, planner.logs


def _drawdown_curve(curve):
    peak = curve[0]
    dd = 0.0
    for value in curve:
        peak = max(peak, value)
        dd = min(dd, value / peak - 1)
    return -100 * dd if dd <= 0 else 0.0


def _monthly_year_rows(days, daily, starting_cash):
    months = defaultdict(list)
    years = defaultdict(list)
    for row in daily:
        months[row["day"][:7]].append(row)
        years[row["day"][:4]].append(row)
    monthly = []
    prior = starting_cash
    for month in sorted(months):
        rows = months[month]
        end = rows[-1]["nav"]
        monthly.append(
            {
                "month": month,
                "partial": month == str(days[-1])[:7],
                "first_session": rows[0]["day"],
                "last_session": rows[-1]["day"],
                "sessions": len(rows),
                "starting_nav_inr": prior,
                "ending_nav_inr": end,
                "net_return_pct": 100 * (end / prior - 1),
                "ending_cash_inr": rows[-1]["cash"],
                "ending_marked_inr": rows[-1]["nav"] - rows[-1]["cash"],
                "mean_exposure_pct": mean(r["exposure_pct"] for r in rows),
                "min_exposure_pct": min(r["exposure_pct"] for r in rows),
                "max_exposure_pct": max(r["exposure_pct"] for r in rows),
                "fees_inr": sum(r["fees"] for r in rows),
                "turnover_inr": sum(r["turnover"] for r in rows),
                "buy_fills": sum(r["buy_fills"] for r in rows),
                "sell_fills": sum(r["sell_fills"] for r in rows),
            }
        )
        prior = end
    annual = []
    prior = starting_cash
    for year in sorted(years):
        rows = years[year]
        end = rows[-1]["nav"]
        path = [prior, *[r["nav"] for r in rows]]
        peak = path[0]
        dd = 0.0
        for value in path:
            peak = max(peak, value)
            dd = min(dd, value / peak - 1)
        annual.append(
            {
                "year": year,
                "partial": int(year) == days[-1].year
                and days[-1] < date(int(year), 12, 31),
                "first_session": rows[0]["day"],
                "last_session": rows[-1]["day"],
                "sessions": len(rows),
                "starting_nav_inr": prior,
                "ending_nav_inr": end,
                "net_return_pct": 100 * (end / prior - 1),
                "max_drawdown_pct": -100 * dd,
                "ending_cash_inr": rows[-1]["cash"],
                "ending_marked_inr": rows[-1]["nav"] - rows[-1]["cash"],
                "mean_exposure_pct": mean(r["exposure_pct"] for r in rows),
                "min_exposure_pct": min(r["exposure_pct"] for r in rows),
                "fees_inr": sum(r["fees"] for r in rows),
                "turnover_inr": sum(r["turnover"] for r in rows),
                "buy_fills": sum(r["buy_fills"] for r in rows),
                "sell_fills": sum(r["sell_fills"] for r in rows),
            }
        )
        prior = end
    return monthly, annual


def _first_executable_open(days, data, fills, starting_cash):
    if not fills:
        return None
    first_day = fills[0][0]
    holdings = Counter()
    cash = starting_cash
    for day, _phase, symbol, side, quantity, price, fee, _ in fills:
        if day != first_day:
            continue
        if side == "BUY":
            holdings[symbol] += int(quantity)
            cash -= quantity * price + fee
        else:
            holdings[symbol] -= int(quantity)
            cash += quantity * price - fee
    value = 0.0
    for symbol, quantity in holdings.items():
        if quantity <= 0:
            continue
        series = data[symbol]
        index = series.date_to_idx.get(first_day)
        if index is None:
            raise ValueError("first executable open lacks an opening mark")
        value += quantity * series.bars[index].open
    equity = cash + value
    return {
        "day": str(first_day),
        "fills": sum(1 for row in fills if row[0] == first_day),
        "invested_value_inr": value,
        "cash_inr": cash,
        "equity_inr": equity,
        "invested_pct": 100 * value / equity,
    }


def _shortfall_causes(days, daily, fills, planner_logs):  # noqa: C901 - deterministic cause waterfall
    """Deterministic primary-cause attribution for closes below 95%."""
    if planner_logs is None:
        return None
    by_day = defaultdict(list)
    for fill in fills:
        by_day[str(fill[0])].append(fill)
    causes = Counter()
    per_session = {}
    for i, row in enumerate(daily):
        if row["exposure_pct"] >= 95 - 1e-8:
            continue
        if i == 0:
            cause = "initial_cash_start"
        else:
            plan = planner_logs.get(str(days[i - 1]))
            if plan is None:
                cause = "initial_cash_start"
            else:
                weights = plan["weights"]
                target = plan["target_exposure_pct"]
                rows = plan["targets"]
                if len(weights) < 10 and target < 95 - 1e-8:
                    cause = "insufficient_eligible_names"
                elif target < 95 - 1e-8:
                    cause = "weak_market_or_breadth_risk_reduction"
                else:
                    reasons = {r["reason"] for r in rows.values()}
                    if reasons & {"ISSUER_CAP", "SECTOR_CAP", "INDUSTRY_CAP"}:
                        cause = "issuer_sector_industry_cap"
                    elif "CASH_LIMIT" in reasons:
                        cause = "cash_fee_buffer_or_whole_share_limit"
                    else:
                        reserved = {
                            symbol: order[0] for symbol, order in plan["buys"].items()
                        }
                        actual = Counter()
                        for fill in by_day[str(days[i])]:
                            if fill[3] == "BUY":
                                actual[fill[2]] += int(fill[4])
                        if any(reserved[s] > actual.get(s, 0) for s in reserved):
                            cause = "opening_liquidity_or_price_limit_partial_fill"
                        elif any(
                            r["requested_shares"] > r["reserved_shares"]
                            for r in rows.values()
                        ):
                            cause = "risk_cap_or_cash_limit"
                        else:
                            cause = "mark_move_or_target_timing"
        causes[cause] += 1
        per_session[i] = cause
    return {"counts": dict(causes), "per_session": per_session}


def _utilization_report(
    panel, data, curve, fills, daily, planner_logs, flags=None, *, regimes=None
):
    days = panel[-1]
    first_open = _first_executable_open(days, panel[0], fills, curve[0])
    first_open_index = (
        days.index(date.fromisoformat(first_open["day"])) if first_open else None
    )
    first_open_close = daily[first_open_index] if first_open_index is not None else None
    exposures = [row["exposure_pct"] for row in daily]
    first_95 = next(
        (i for i, value in enumerate(exposures) if 95 - 1e-8 <= value <= 100 + 1e-8),
        None,
    )
    closes_band = sum(95 - 1e-8 <= value <= 100 + 1e-8 for value in exposures)
    runs: list[dict[str, Any]] = []
    start = None
    for i, value in enumerate(exposures):
        below = value < 95 - 1e-8
        if below and start is None:
            start = i
        if not below and start is not None:
            runs.append((start, i - 1))
            start = None
    if start is not None:
        runs.append((start, len(exposures) - 1))
    attribution = _shortfall_causes(days, daily, fills, planner_logs)
    longest = None
    if runs:
        a, b = max(runs, key=lambda pair: (pair[1] - pair[0], -pair[0]))
        char = (
            Counter(
                attribution["per_session"][i]
                for i in range(a, b + 1)
                if i in attribution["per_session"]
            )
            if attribution
            else None
        )
        longest = {
            "start": str(days[a]),
            "end": str(days[b]),
            "sessions": b - a + 1,
            "mean_exposure_pct": mean(exposures[a : b + 1]),
            "min_exposure_pct": min(exposures[a : b + 1]),
            "max_shortfall_pp": 95 - min(exposures[a : b + 1]),
            "causes": dict(char) if char else None,
        }
    return {
        "first_session_close_invested_pct": exposures[0],
        "first_executable_open": first_open,
        "first_close_after_first_executable_open": (
            {
                "day": first_open_close["day"],
                "exposure_pct": first_open_close["exposure_pct"],
                "cash_inr": first_open_close["cash"],
                "invested_inr": first_open_close["invested"],
                "holdings": first_open_close["holdings"],
            }
            if first_open_close
            else None
        ),
        "first_close_in_95_100": (
            {
                "day": daily[first_95]["day"],
                "sessions_from_start_inclusive": first_95 + 1,
                "sessions_after_first_executable_open": (
                    first_95 - first_open_index
                    if first_open_index is not None
                    else None
                ),
                "exposure_pct": daily[first_95]["exposure_pct"],
            }
            if first_95 is not None
            else None
        ),
        "time_to_95_sessions_from_start": (
            first_95 + 1 if first_95 is not None else None
        ),
        "mean_invested_pct": mean(exposures),
        "median_invested_pct": sorted(exposures)[len(exposures) // 2],
        "closes_in_95_100_count": closes_band,
        "closes_in_95_100_share_pct": 100 * closes_band / len(exposures),
        "closes_below_95_count": len(exposures) - closes_band,
        "longest_shortfall": longest,
        "shortfall_causes_all_closes": (attribution["counts"] if attribution else None),
        "shortfall_attribution_available": attribution is not None,
        "first_open_capital_attribution": (
            pooled.first_open_capital_attribution(
                days,
                curve,
                fills,
                planner_logs,
                panel[0],
                regimes=regimes,
            )
            if planner_logs is not None
            else None
        ),
        "turnover_fee_audit": pooled.turnover_fee_audit(
            days,
            curve,
            fills,
            actions=data.get("actions"),
            transfers=data.get("position_transfers"),
        ),
        "filled_holdings_counted_only": True,
        "first_executable_open_index": first_open_index,
    }


def _account_metrics(
    panel,
    data,
    curve,
    fills,
    *,
    profile: str,
    universe: str,
    extra: int,
    flags,
    planner_logs=None,
    review=None,
    trigger_diagnostics=None,
    regimes=None,
    gap_marks=None,
    position_transfers=None,
    verified_close_marks=None,
    report_cross=None,
):
    days = panel[-1]
    daily: list[dict[str, Any]] = []
    annual_audit: list[dict[str, Any]] = []
    closed_trips: list[dict[str, Any]] = []
    metrics, _ = research.summarize(
        panel,
        curve,
        fills,
        0,
        panel[1] if report_cross is None else report_cross,
        share_actions=data["actions"],
        gap_marks=gap_marks,
        position_transfers=position_transfers,
        verified_close_marks=verified_close_marks,
        daily_audit=daily,
        audit_rows=annual_audit,
        episode_audit=closed_trips,
    )
    recovery = research.peak_drawdown_recovery(days, curve)
    full_audit = next((r for r in annual_audit if r["period"] == "full"), {})
    monthly, annual = _monthly_year_rows(days, daily, curve[0])
    monthly_product = 1.0
    for row in monthly:
        monthly_product *= 1 + row["net_return_pct"] / 100
    annual_product = 1.0
    for row in annual:
        annual_product *= 1 + row["net_return_pct"] / 100
    monthly_end = curve[0] * monthly_product
    annual_end = curve[0] * annual_product
    annual_balance_ok = all(
        isclose(
            row["ending_nav_inr"],
            row["ending_cash_inr"] + row["ending_marked_inr"],
            abs_tol=0.01,
            rel_tol=0,
        )
        for row in annual
    )
    year_links_ok = all(
        isclose(
            annual[i]["starting_nav_inr"],
            annual[i - 1]["ending_nav_inr"],
            abs_tol=0.01,
            rel_tol=0,
        )
        for i in range(1, len(annual))
    )
    annual_metrics = metrics.get("annual_return_pct", {})
    annual_match = all(
        isclose(
            row["net_return_pct"],
            annual_metrics.get(row["year"], float("nan")),
            abs_tol=1e-7,
            rel_tol=0,
        )
        for row in annual
    ) and all(
        isclose(
            row["ending_nav_inr"],
            row["starting_nav_inr"] * (1 + row["net_return_pct"] / 100),
            abs_tol=0.01,
            rel_tol=0,
        )
        for row in annual
    )
    reconciliation = {
        "monthly_product_final_inr": monthly_end,
        "annual_product_final_inr": annual_end,
        "ending_equity_inr": curve[-1],
        "monthly_matches_ending_equity": isclose(
            monthly_end, curve[-1], abs_tol=0.01, rel_tol=0
        ),
        "annual_matches_ending_equity": isclose(
            annual_end, curve[-1], abs_tol=0.01, rel_tol=0
        ),
        "annual_balances_reconcile": annual_balance_ok,
        "year_boundary_links_match": year_links_ok,
        "annual_metrics_match": annual_match,
        "months_reconciled": len(monthly),
        "years_reconciled": len(annual),
    }
    utilization = _utilization_report(
        panel, data, curve, fills, daily, planner_logs, flags, regimes=regimes
    )
    trigger = None
    if flags is not None and review is not None:
        record = review.record
        diagnostics = trigger_diagnostics or {}
        changed = list(record["changed_days"])
        eligible_days = list(record["eligible_days"])
        trigger = {
            "reference_profile": "rank-first-daily",
            "reference_universe": universe,
            "reference_extra_round_trip_bps": extra,
            "reference_uses_only_returns_through_decision_close": True,
            "warmup_sessions": diagnostics.get("warmup_sessions"),
            "first_classified_session": diagnostics.get("first_classified_session"),
            "eligible_sessions": diagnostics.get("eligible_sessions"),
            "first_eligible_session": diagnostics.get("first_eligible_session"),
            "eligible_during_warmup": diagnostics.get("eligible_during_warmup"),
            "trigger_invoked_reviews": record["trigger_invoked"],
            "target_changed_sessions": len(changed),
            "target_changed_dates": changed,
            "changed_dates_sha256": hashlib.sha256(
                json.dumps(changed).encode()
            ).hexdigest(),
            "eligible_dates_sha256": hashlib.sha256(
                json.dumps(eligible_days).encode()
            ).hexdigest(),
            "trigger_invoked_equals_eligible": record["trigger_invoked"]
            == diagnostics.get("eligible_sessions")
            == len(eligible_days)
            == sum(bool(v) for v in flags.values()),
            "changed_dates_all_eligible": set(changed) <= set(eligible_days),
            "reviews": record["reviews"],
            "reviews_match_sessions": record["reviews"] == len(days),
            "trigger_reasons": diagnostics.get("trigger_reasons"),
            "by_year": diagnostics.get("by_year"),
            "counts": dict(review.counts),
            "states": {
                "calm_sessions": diagnostics.get("calm_sessions"),
                "elevated_sessions": diagnostics.get("elevated_sessions"),
            },
        }
    complete_cutoff = max(i for i, day in enumerate(days) if day.year < days[-1].year)
    complete_panel = (*panel[:4], days[: complete_cutoff + 1])
    complete_curve = curve[: complete_cutoff + 2]
    complete_fills = [f for f in fills if f[0] <= days[complete_cutoff]]
    complete_metrics, _ = research.summarize(
        complete_panel,
        complete_curve,
        complete_fills,
        0,
        complete_panel[1] if report_cross is None else report_cross,
        share_actions={
            d: v for d, v in data["actions"].items() if d <= days[complete_cutoff]
        },
        gap_marks=gap_marks,
        position_transfers=position_transfers,
        verified_close_marks=verified_close_marks,
    )
    complete_span_days = (days[complete_cutoff] - days[0]).days + 1
    complete_cagr = 100 * (
        (complete_curve[-1] / complete_curve[0])
        ** (365.25 / max(complete_span_days, 1))
        - 1
    )
    extra_cost = (
        "STANDARD_MODELED_ANGEL_ONE_DELIVERY_TARIFF"
        if extra == 0
        else f"MODELED_DELIVERY_TARIFF_PLUS_{extra}_BPS_ROUND_TRIP_STRESS"
    )
    performance_contract = perf_contract.account_performance_contract(
        universe=universe,
        days=days,
        starting_capital_inr=float(curve[0]),
        daily=daily,
        trips=closed_trips,
        open_positions=int(metrics.get("open_instruments") or 0),
        fills=len(fills),
        fees_inr=float(metrics.get("fees_inr") or 0.0),
        turnover_inr=float(metrics.get("turnover_inr") or 0.0),
        provenance={
            "engine": "rotation_challenger",
            "engine_profile": profile,
            "profile": profile,
            "configuration": {
                "profile": profile,
                "universe": universe,
                "extra_round_trip_bps": extra,
                "cost_bps_base": 25,
            },
            "cost_arm": extra_cost,
            "returns_basis": "net_after_modeled_delivery_costs_and_stress",
            "returns_after_cost_arm": True,
            "requested_window": [days[0].isoformat(), days[-1].isoformat()],
            "data_fingerprint": {
                "nav_sha256": research.paper_digest(curve),
                "fills_sha256": research.paper_digest(
                    [[str(day), *row] for day, *row in fills]
                ),
                "sessions": len(days),
                "symbols": len(panel[0]),
            },
            "research_only": True,
        },
    )
    return {
        "profile": profile,
        "universe": universe,
        "extra_round_trip_bps": extra,
        "start": str(days[0]),
        "end": str(days[-1]),
        "sessions": len(days),
        "starting_equity_inr": curve[0],
        "ending_equity_inr": curve[-1],
        "net_cagr_pct": float(metrics["cagr"]),
        "win_rate_pct": metrics.get("win_rate_pct"),
        "max_drawdown_pct": _drawdown_curve(curve),
        "recovery": recovery,
        "closed_round_trips": metrics.get("closed_round_trips"),
        "closed_wins": full_audit.get("closed_wins"),
        "profit_factor": full_audit.get("profit_factor"),
        "open_instruments": metrics.get("open_instruments"),
        "mean_exposure_pct": metrics.get("mean_exposure_pct"),
        "median_exposure_pct": metrics.get("median_exposure_pct"),
        "mean_cash_pct": metrics.get("mean_cash_pct"),
        "fees_inr": metrics.get("fees_inr"),
        "turnover_inr": metrics.get("turnover_inr"),
        "fill_count": len(fills),
        "annual_return_pct": metrics.get("annual_return_pct"),
        "return_quality": metrics.get("return_quality"),
        "daily_regimes": metrics.get("daily_regimes"),
        "held_unpriced_sessions": metrics.get("held_unpriced_sessions"),
        "complete_window_2015_2025": {
            "end": str(days[complete_cutoff]),
            "ending_equity_inr": complete_curve[-1],
            "net_cagr_pct": complete_cagr,
            "win_rate_pct": complete_metrics.get("win_rate_pct"),
            "max_drawdown_pct": _drawdown_curve(complete_curve),
            "fees_inr": complete_metrics.get("fees_inr"),
            "turnover_inr": complete_metrics.get("turnover_inr"),
        },
        "monthly_returns": monthly,
        "annual_returns": annual,
        "reconciliation": reconciliation,
        "utilization": utilization,
        "trigger": trigger,
        "annual_audit": annual_audit,
        "fills_sha256": research.paper_digest(
            [[str(day), *row] for day, *row in fills]
        ),
        "nav_sha256": research.paper_digest(curve),
        "performance_contract": performance_contract,
    }


def _replay_universe(data, label: str, universe: str):
    days = data["panel"][-1]
    daily_orders, rankings, regimes, schedule, indexes = _daily_inputs(data)
    output: dict[str, Any] = {}
    flags_by_cost: dict[int, dict[date, bool]] = {}
    trigger_by_cost: dict[int, dict[str, Any]] = {}
    for extra in (0, 25):
        print(
            f"replaying {label} extra={extra} rank-first-daily",
            file=sys.stderr,
            flush=True,
        )
        curve, fills, _execution, _review, _logs = _official_control(
            data, daily_orders, regimes, schedule, rankings, indexes, extra
        )
        output[f"rank-first-daily@{extra}"] = _account_metrics(
            data["panel"],
            data,
            curve,
            fills,
            profile="rank-first-daily",
            universe=universe,
            extra=extra,
            flags=None,
            regimes=regimes,
        )
        flags, trigger_diag = pooled.eligibility_decisions(days, curve, regimes)
        flags_by_cost[extra] = flags
        trigger_by_cost[extra] = trigger_diag
        print(
            f"trigger {label} extra={extra}: eligible={trigger_diag['eligible_sessions']} "
            f"warmup={trigger_diag['warmup_sessions']} "
            f"eligible_during_warmup={trigger_diag['eligible_during_warmup']}",
            file=sys.stderr,
            flush=True,
        )
    for extra in (0, 25):
        flags = flags_by_cost[extra]
        print(
            f"replaying {label} extra={extra} selective-sizing-rotating",
            file=sys.stderr,
            flush=True,
        )
        curve, fills, _execution, review, _logs = _rotating_selective(
            data, daily_orders, flags, regimes, schedule, rankings, indexes, extra
        )
        output[f"selective-sizing-rotating@{extra}"] = _account_metrics(
            data["panel"],
            data,
            curve,
            fills,
            profile="selective-sizing-rotating",
            universe=universe,
            extra=extra,
            flags=flags,
            review=review,
            trigger_diagnostics=trigger_by_cost[extra],
            regimes=regimes,
        )
        print(
            f"replaying {label} extra={extra} selective-sizing-pooled",
            file=sys.stderr,
            flush=True,
        )
        curve, fills, _execution, review, logs = _pooled_selective(
            data, daily_orders, flags, regimes, rankings, indexes, extra
        )
        metrics = _account_metrics(
            data["panel"],
            data,
            curve,
            fills,
            profile="selective-sizing-pooled",
            universe=universe,
            extra=extra,
            flags=flags,
            planner_logs=logs,
            review=review,
            trigger_diagnostics=trigger_by_cost[extra],
            regimes=regimes,
        )
        reconciliation = metrics["reconciliation"]
        if not all(
            reconciliation[k]
            for k in (
                "monthly_matches_ending_equity",
                "annual_matches_ending_equity",
                "annual_balances_reconcile",
                "year_boundary_links_match",
                "annual_metrics_match",
            )
        ):
            raise ValueError(
                f"pooled year-boundary reconciliation failed: {reconciliation}"
            )
        trigger = metrics["trigger"]
        if (
            not all(
                trigger[k]
                for k in (
                    "trigger_invoked_equals_eligible",
                    "changed_dates_all_eligible",
                    "reviews_match_sessions",
                )
            )
            or trigger["eligible_during_warmup"] != 0
        ):
            raise ValueError(f"pooled trigger audit failed: {trigger}")
        output[f"selective-sizing-pooled@{extra}"] = metrics
    return output, trigger_by_cost


def _membership_summary(label: str, data):
    coverage_rows = data["coverage"]
    days = data["panel"][-1]
    had = [
        row
        for row in coverage_rows
        if row.get("positive_evidence") or row.get("negative_evidence")
    ]
    return {
        "universe": label,
        "sessions": len(days),
        "symbols_admitted": len(data["panel"][0]),
        "anchor_snapshot": data["meta"],
        "anchor_day": str(data["anchor_day"]),
        "coverage_rows": len(coverage_rows),
        "sessions_with_dated_overlay_evidence": len(had),
        "sessions_without_dated_overlay_evidence": len(coverage_rows) - len(had),
        "first_symbols": {
            "symbols": len(data["symbols"]),
            "aliases": len(data["aliases"]),
        },
        "blocked_days": len(data["blocked"]),
    }


def run(root: Path, *, universes=("NIFTY_500", "NIFTY_200")):
    inputs = _membership_inputs(root)
    results: dict[str, Any] = {}
    membership: dict[str, Any] = {}
    triggers: dict[str, Any] = {}
    sessions: set[int] = set()
    ranges: set[tuple[str, str]] = set()
    for universe in universes:
        label = {"NIFTY_500": "nifty500", "NIFTY_200": "nifty200"}[universe]
        print(f"loading panel {label}", file=sys.stderr, flush=True)
        data = load_panel(label, root, inputs)
        days = data["panel"][-1]
        sessions.add(len(days))
        ranges.add((str(days[0]), str(days[-1])))
        print(
            f"panel {label} sessions={len(days)} symbols={len(data['panel'][0])}",
            file=sys.stderr,
            flush=True,
        )
        results[universe], triggers[universe] = _replay_universe(data, label, universe)
        membership[universe] = _membership_summary(label, data)
        print(f"completed {label}", file=sys.stderr, flush=True)
    if len(sessions) != 1 or len(ranges) != 1:
        raise ValueError("universes do not share one session calendar")
    session_count = sessions.pop()
    date_range = list(ranges.pop())
    return {
        "schema": "selective-sizing-comparison@v2",
        "status": "EXPLORATORY_RECONSTRUCTED_HISTORY",
        "window": date_range,
        "sessions": session_count,
        "starting_cash_inr": 1_000_000,
        "universes": list(universes),
        "cost_levels_bps": [0, 25],
        "arms": [
            "rank-first-daily",
            "selective-sizing-rotating",
            "selective-sizing-pooled",
        ],
        "method": {
            "pooled_identity": "selective-sizing-pooled",
            "pooled_ledger": "one shared cash/holdings ledger, one review every session",
            "selective_rules": "original ranking, weak-market protection, exits and sideways + elevated-volatility trigger",
            "reference": "matched rank-first-daily control curve per universe and cost, decision-close lagged to next open",
            "warmup_sessions": 251,
            "trigger": "sideways and 20-session Daily reference NAV stdev > 252-session stdev, full 10% targets",
            "starting_cash_inr": 1_000_000,
            "starting_holdings": "none",
            "costs": "modeled Angel One NSE delivery tariff, standard and +25 bps round-trip stress",
            "tick_size_inr": "0.05 assumed for NSE EQ (no raw tick table retained)",
            "caps": "10% issuer entry, 25% sector, at most 2 names per industry, 0.5% prior-20-session participation",
            "issuer_identity": "checksum-valid NSE issuer code ISIN[3:7] from a checksum-valid INE/IN9 ISIN; values aggregated across securities sharing the code; missing/unverified identity fails closed",
            "classification_mapping": "static Industry column from the retained October 2026 snapshot",
            "classification_proxy": pooled.CLASSIFICATION_PROXY_NOTE,
            "classification_sector_is_industry_proxy": True,
            "classification_proxy_affected_sessions": session_count,
            "classification_proxy_affected_dates": date_range,
            "classification_proxy_exploratory": True,
            "settlement": "no same-open reuse of sale proceeds; no leverage",
            "research_only": True,
        },
        "membership": membership,
        "results": results,
        "triggers": triggers,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("storage_root", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--universes", nargs="+", default=["NIFTY_500", "NIFTY_200"])
    args = parser.parse_args(argv)
    payload = run(args.storage_root, universes=tuple(args.universes))
    text = json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n"
    if args.output:
        args.output.write_text(text)
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
