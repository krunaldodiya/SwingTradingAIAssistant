"""Fresh matched Nifty 200 / Nifty 500 daily-profile replay.

The experiment keeps strategy logic inside the existing rotation challenger
modules and uses one common membership-evidence path for both universes.
Every result is research-only; no broker, paper or scheduled default changes.
"""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

import breadth_buffer_study as buffer
import delivery_costs
import portfolio_research as research
import precommitted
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
    featured, ranks, orders = research.matrix_decisions(
        panel, actions, dated_membership=True
    )
    return {
        "panel": panel,
        "featured": featured,
        "ranks": ranks,
        "orders": orders,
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


def _daily_inputs(data, featured, panel):
    days = panel[-1]
    daily_orders, rankings = research.rank_first_order_provenance(
        featured, panel[0], review_indices=range(len(days))
    )
    regimes = research.daily_retention_decision_regimes(featured, daily_orders)
    schedule = research.daily_rank_first_schedule(days)
    indexes = {day: i for i, day in enumerate(days)}

    def retain(day, book, weights):
        return research.daily_chronology_weights(
            regimes[day],
            book,
            weights,
            rankings[indexes[day]],
            featured[2],
            set(),
        )

    return daily_orders, rankings, regimes, schedule, retain


def _metrics(panel, curve, fills, bps, cross, actions, locks, blocked, bonus):
    days = panel[-1]
    metrics, _ = research.summarize(
        panel,
        curve,
        fills,
        bps,
        cross,
        share_actions=actions,
    )
    curve_clean = [float(v) for v in curve]
    peak = curve_clean[0]
    dd = 0.0
    for value in curve_clean:
        peak = max(peak, value)
        dd = min(dd, value / peak - 1)
    wins = metrics.get("win_rate_pct")
    years = {}
    for year in range(2015, 2027):
        idxs = [i for i, day in enumerate(days) if day.year == year]
        if not idxs:
            continue
        start = curve_clean[idxs[0] - 1] if idxs[0] > 0 else curve_clean[0]
        end = curve_clean[idxs[-1]]
        years[str(year)] = round(100 * (end / start - 1), 2)
    return {
        "start": str(days[0]),
        "end": str(days[-1]),
        "sessions": len(days),
        "starting_equity_inr": curve_clean[0],
        "ending_equity_inr": curve_clean[-1],
        "net_cagr_pct": round(float(metrics.get("cagr", 0.0)), 4),
        "win_rate_pct": None if wins is None else round(float(wins), 4),
        "max_drawdown_pct": round(
            -100 * dd if dd <= 0 else float(metrics.get("dd", 0.0)), 4
        ),
        "closed_round_trips": metrics.get("closed_round_trips"),
        "open_instruments": metrics.get("open_instruments"),
        "fees_inr": round(float(sum(row[6] for row in fills)), 2),
        "turnover_inr": round(float(metrics.get("turnover_inr", 0.0)), 2),
        "mean_exposure_pct": round(float(metrics.get("mean_exposure_pct", 0.0)), 2),
        "annual_returns_pct": years,
    }


def _replay_control(data, extra: int):
    panel = data["panel"]
    featured = data["featured"]
    daily_orders, rankings, regimes, schedule, retain = _daily_inputs(
        panel[0], featured, panel
    )
    security_ids = {s: v[0] for s, v in data["symbols"].items()}
    fills = []
    execution = delivery_costs.DeliveryExecution(fills, security_ids, extra_bps=extra)
    budget = precommitted.LiquidityBudget(
        precommitted.prior_traded_value(panel[0], featured[1][0]), 0.005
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
        rebalance_weights=retain,
        delivery_execution=execution,
        delivery_capacity_v2=False,
    )
    metrics = _metrics(
        panel,
        curve,
        fills,
        0,
        panel[1],
        data["actions"],
        data["locks"],
        data["blocked"],
        data["bonus"],
    )
    metrics["profile"] = "rank-first-daily"
    metrics["extra_round_trip_bps"] = extra
    metrics["fills_sha256"] = research.paper_digest(
        [[str(day), *row] for day, *row in fills]
    )
    metrics["nav_sha256"] = research.paper_digest(curve)
    return metrics


def _replay_pooled(data, extra: int):
    """Single-ledger whole-account first-batch profile (95-100% target)."""
    panel = data["panel"]
    featured = data["featured"]
    days = panel[-1]
    daily_orders, rankings, regimes, _schedule, retain = _daily_inputs(
        panel[0], featured, panel
    )
    security_ids = {s: v[0] for s, v in data["symbols"].items()}
    fills = []
    execution = delivery_costs.DeliveryExecution(fills, security_ids, extra_bps=extra)
    budget = precommitted.LiquidityBudget(
        precommitted.prior_traded_value(panel[0], featured[1][0]), 0.005
    )
    schedule = dict.fromkeys(days, 0)
    plan = execution.planner(buffer.buffered_plan)
    execute = execution.executor(precommitted.execute)

    def review(day, book, weights):
        return retain(day, book, weights)

    with (
        patch.object(precommitted, "plan", plan),
        patch.object(precommitted, "execute", execute),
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
            rebalance_weights=review,
            delivery_capacity_v2=True,
        )
        part = precommitted.finish_simulation(steps)
    curve = part[0]
    metrics = _metrics(
        panel,
        curve,
        fills,
        0,
        panel[1],
        data["actions"],
        data["locks"],
        data["blocked"],
        data["bonus"],
    )
    metrics["profile"] = "selective-sizing"
    metrics["extra_round_trip_bps"] = extra
    metrics["fills_sha256"] = research.paper_digest(
        [[str(day), *row] for day, *row in fills]
    )
    metrics["nav_sha256"] = research.paper_digest(curve)
    return metrics


def run(root: Path, *, universes=("NIFTY_500", "NIFTY_200")):
    inputs = _membership_inputs(root)
    results = {}
    for universe in universes:
        label = {"NIFTY_500": "nifty500", "NIFTY_200": "nifty200"}[universe]
        print(f"loading panel {label}", flush=True)
        data = load_panel(label, root, inputs)
        print(
            f"panel {label} sessions={len(data['panel'][-1])} symbols={len(data['panel'][0])}",
            flush=True,
        )
        out = {}
        for extra in (0, 25):
            print(f"replaying {label} extra={extra} daily", flush=True)
            out[f"rank-first-daily@{extra}"] = _replay_control(data, extra)
            print(f"replaying {label} extra={extra} selective", flush=True)
            out[f"selective-sizing@{extra}"] = _replay_pooled(data, extra)
        results[universe] = out
    return {
        "schema": "selective-universe-comparison@v1",
        "status": "EXPLORATORY_RECONSTRUCTED_HISTORY",
        "window": ["2015-01-01", "2026-12-14"],
        "universes": list(universes),
        "results": results,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("storage_root", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--universes", nargs="+", default=["NIFTY_500", "NIFTY_200"])
    args = parser.parse_args(argv)
    payload = run(args.storage_root, universes=tuple(args.universes))
    text = json.dumps(payload, indent=2, sort_keys=True) + "\n"
    if args.output:
        args.output.write_text(text)
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
