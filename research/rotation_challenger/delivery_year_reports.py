"""Independent, cash-only calendar years on close-known daily signals."""

import json
from collections import Counter
from math import isclose, sqrt
from pathlib import Path
from statistics import fmean, stdev

import delivery_rebound as rebound
import delivery_sideways_exposure as selective
from delivery_reference_diagnostic import checksum

OUTPUT = Path(__file__).with_name("delivery_year_reports_v1.json")
START = 1_000_000
framework = rebound.peer.framework
study = framework.split.study


def period(nav, pnls):
    positives = [v for v in pnls if v > 0]
    losses = [-v for v in pnls if v < 0]
    peak = nav[0]
    depth = 0
    returns = []
    for prev, current in zip(nav[:-1], nav[1:], strict=True):
        if min(prev, current) <= 0:
            raise ValueError("non-positive value")
        peak = max(current, peak)
        depth = max(depth, 100 * (1 - current / peak))
        returns.append(current / prev - 1)
    sigma = stdev(returns) if len(returns) > 1 else 0
    return {
        "start": nav[0],
        "end": nav[-1],
        "gain": nav[-1] - nav[0],
        "return": 100 * (nav[-1] / nav[0] - 1),
        "drawdown": depth,
        "closed": len(pnls),
        "wins": len(positives),
        "losses": len(losses),
        "win_rate": 100 * len(positives) / len(pnls) if pnls else None,
        "profit_factor": sum(positives) / sum(losses) if losses else None,
        "payoff": fmean(positives) / fmean(losses) if positives and losses else None,
        "sharpe": sqrt(252) * fmean(returns) / sigma if sigma else None,
    }


def report(days, curve, trips):
    if (
        len(curve) != len(days) + 1
        or curve[0] != START
        or curve[1] != START
        or sorted(set(days)) != list(days)
        or len({d.year for d in days}) != 1
    ):
        raise ValueError("invalid restart")
    dates = {str(d) for d in days}
    if any(
        t["entry"] not in dates or t["exit"] not in dates or t["entry"] > t["exit"]
        for t in trips
    ):
        raise ValueError("trade outside year")
    annual = period(curve, [t["net_pnl"] for t in trips])
    months = []
    first = 0
    for i, day in enumerate(days, 1):
        if i < len(days) and days[i].month == day.month:
            continue
        label = str(day)[:7]
        p = period(
            curve[first : i + 1],
            [t["net_pnl"] for t in trips if t["exit"][:7] == label],
        )
        months.append({"month": label, "through": str(day), **p})
        first = i
    if any(
        not isclose(sum(m[k] for m in months), annual[k], abs_tol=1e-6)
        for k in ("gain", "wins", "losses", "closed")
    ):
        raise ValueError("monthly totals differ")
    return {
        "year": days[0].year,
        "from": str(days[0]),
        "through": str(days[-1]),
        "sessions": len(days),
        "annual": annual,
        "months": months,
    }


def run_year(args, prepared, ranks, flags, year, profile):
    engine, panel = args[:2]
    features, targets, _, regimes, indices, inputs, _ = prepared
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
    days = [day for day in panel[-1] if day.year == year]
    panel = (*panel[:-1], days)
    actions = {d: actions[d] for d in days if d in actions}
    transfers = {d: transfers[d] for d in days if d in transfers and transfers[d]}
    orders = {i: targets[indices[d]] for i, d in enumerate(days)}
    schedule = engine.daily_rank_first_schedule(days)
    baseline = framework.NATIVE_REVIEW(
        True, [], engine, ranks, indices, regimes, features[2], announced
    )
    stats = Counter()

    def review(day, book, weights):
        native = baseline(day, book, weights)
        return selective.selective(
            native,
            profile == "selective" and flags[str(day)],
            stats,
            selective.base.full_target,
        )

    fees = study.delivery_costs.DeliveryExecution([], args[10], extra_bps=0)
    budget = study.capacity.AuditedBudget(args[-1])
    terminal = {}
    prices = study.capacity.VerifiedMarks(marks, verified)
    curve, fills = engine.matrix_account(
        panel,
        features,
        {},
        orders,
        "breadth_buffer",
        0,
        START,
        actions,
        locks,
        entry_blocked=blocked,
        gap_marks=prices,
        announced_exits=announced,
        liquidity=budget,
        reserve_by_rank=True,
        whole_shares=True,
        terminal_state=terminal,
        position_transfers=transfers,
        bonus_trade_restrictions=bonus,
        selection_events=[],
        review_schedule=schedule,
        rebalance_weights=review,
        delivery_execution=fees,
        delivery_capacity_v2=bool(transfers),
    )
    if stats["reviews"] != len(days) or any(f[0] <= days[0] for f in fills):
        raise ValueError("review coverage")
    engine.check_eq_chronology_fills(fills, verified, control_exits=False)
    study.capacity.cash_reconciliation(fills, days, START, terminal)
    if engine.unresolved_positions_during_replay(
        days, fills, actions, uncertain, transfers
    ):
        raise ValueError("unverified security")
    trips = []
    metrics, _ = engine.summarize(
        panel,
        curve,
        fills,
        0,
        cross,
        share_actions=actions,
        gap_marks=prices,
        position_transfers=transfers,
        verified_close_marks=verified,
        episode_audit=trips,
    )
    if (
        metrics["held_unpriced_sessions"]
        or fees.cursor != len(fills)
        or not isclose(
            float(sum(fees.components.values())), metrics["fees_inr"], abs_tol=0.01
        )
    ):
        raise ValueError("invalid marks or charges")
    cap = engine.capacity_fill_audit(
        fills, budget.reference, budget, metrics["turnover_inr"]
    )
    if cap["traded_instrument_sessions_without_prior_reference"]:
        raise ValueError("unverified fills")
    result = report(days, curve, trips)
    a = result["annual"]
    for x, y in [
        (a["closed"], metrics["closed_round_trips"]),
        (a["win_rate"], metrics["win_rate_pct"]),
        (a["drawdown"], -metrics["dd"]),
        (a["return"], metrics["annual_return_pct"][str(year)]),
    ]:
        if not isclose(x, y, abs_tol=1e-7):
            raise ValueError("period differs")
    return {
        **result,
        "profile": profile,
        "stats": dict(stats),
        "open": metrics["open_instruments"],
        "fees": metrics["fees_inr"],
        "invested": metrics["mean_exposure_pct"],
        "nav_digest": engine.paper_digest(curve),
        "fill_digest": engine.paper_digest([[str(d), *r] for d, *r in fills]),
    }


def run(args, prepared, ranks):
    flags = selective.load_flags()[0]
    if list(flags) != list(map(str, args[1][-1])):
        raise ValueError("wrong signal calendar")
    records = []
    for year in range(2015, 2027):
        for profile in ("daily", "selective"):
            row = run_year(args, prepared, ranks, flags, year, profile)
            if year == 2015:
                source = (
                    selective.OUTPUT
                    if profile == "selective"
                    else framework.split.OUTPUT
                )
                ref = json.loads(source.read_bytes())["results"]
                account = (
                    ref[0]["trial"]
                    if profile == "selective"
                    else next(
                        q["account"]
                        for q in ref
                        if q["account"]["cohort"] == "bear_hold"
                        and q["account"]["extra_round_trip_bps"] == 0
                    )
                )
                if not isclose(
                    row["annual"]["end"],
                    account["annual_balances"]["2015"]["ending_nav_inr"],
                    abs_tol=0.01,
                    rel_tol=0,
                ):
                    raise ValueError("first year mismatch")
            records.append(row)
            print(year, profile, "annual and monthly reconciliation passed", flush=True)
    with OUTPUT.open("x") as f:
        json.dump(
            {
                "runner": checksum(Path(__file__)),
                "control": checksum(framework.split.OUTPUT),
                "selective": checksum(selective.OUTPUT),
                "results": records,
            },
            f,
            allow_nan=False,
            indent=2,
        )
        f.write("\n")
