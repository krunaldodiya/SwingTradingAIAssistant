"""Frozen 2015–2026 candidate study with instrument-wide fill accounting."""

import base64
import csv
import gzip
import hashlib
import io
import json
import os
import re
import statistics
import subprocess
import sys
import xml.etree.ElementTree as ET
from bisect import bisect_left, bisect_right
from calendar import month_abbr
from collections import Counter, defaultdict, deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from datetime import UTC, date, datetime, time, timedelta, timezone
from decimal import Decimal
from email.utils import parsedate_to_datetime
from fractions import Fraction
from functools import cache, partial
from itertools import cycle, pairwise
from math import ceil, isclose, isfinite, log1p, prod, sqrt
from pathlib import Path, PurePosixPath
from random import Random
from shutil import which
from tempfile import NamedTemporaryFile
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit
from zipfile import BadZipFile, ZipFile

import breadth_buffer_study as buffer
import daily_company_outcomes
import daily_delivery_fee_evidence
import delivery_costs
import portfolio_utilization as utilization
import practical_gates
import precommitted
import precommitted_controls
import regime_metrics
import return_quality
import rotation
import round_trips
import signal_funnel
import study

from swing_trading_ai_assistant.fundamentals.fetch import (
    ALLOWED_XBRL_HOSTS,
    explain_point_in_time_quality,
    point_in_time_roe,
    public_filing_time,
    retained_annual_quality,
    retained_pdf_quality,
)
from swing_trading_ai_assistant.historical_evaluation import probability_measurement
from swing_trading_ai_assistant.historical_evaluation import shared_strategy as shared
from swing_trading_ai_assistant.historical_evaluation.membership import (
    load_membership_evidence,
)
from swing_trading_ai_assistant.market_data.nse_bhavcopy import (
    NseBhavcopyProvider,
    _session_url,
    _valid_isin,
)
from swing_trading_ai_assistant.market_data.universe_snapshot import (
    Nifty50UniverseSnapshotV1,
)

MODELS = (
    "swing-growth-v3",
    "swing-growth-v4",
    "fast",
    "fast_guard",
    "fast_40",
    "breadth",
    "breadth_buffer",
    "breadth_narrow75",
    "breadth_40",
    "defensive",
    "defensive_recovery",
    "defensive_40",
)


def build_orders(panel):
    days = panel[-1]
    result = {}
    for i in range(0, len(days), 5):
        row = rotation.targets(panel, i)
        broad = panel[1][4][days[i]] >= 50
        row["fast_guard"] = {
            x: w * (1 if broad else 0.5) for x, w in row["fast"].items()
        }
        row["breadth_narrow75"] = {
            x: w * (1 if broad else 1.5) for x, w in row["breadth"].items()
        }
        row["defensive_recovery"] = {
            x: w * (0.75 if broad else 0.5) for x, w in row["breadth"].items()
        }
        result[i] = row
    return result


def rotation_execution(
    plan, delivery_execution, bps, model, fills, review_schedule, days
):
    execute = precommitted.execute
    if delivery_execution is not None:
        if (
            bps
            or model != "breadth_buffer"
            or fills is not delivery_execution.fills
            or review_schedule != daily_rank_first_schedule(days)
        ):
            raise ValueError("delivery charges require the isolated daily replay")
        plan = delivery_execution.planner(plan)
        execute = delivery_execution.executor(execute)
    return plan, execute


def verify_delivery_capacity_transfers(
    panel, transfers, locks, budget, execution, reserve_by_rank, whole_shares
):
    """Require dated locked handoffs and a shared, exact-security budget."""
    if (
        execution is None
        or not isinstance(budget, precommitted.LiquidityBudget)
        or budget.participation != 0.005
        or not reserve_by_rank
        or not whole_shares
        or not transfers
    ):
        raise ValueError("delivery capacity v2 requires the daily delivery account")
    data, _, _, _, days = panel
    days = set(days)
    identities = execution.security_ids
    if len(set(identities.values())) != len(identities):
        raise ValueError("delivery capacity v2 requires unique security identities")
    for day, replacements in transfers.items():
        locked = (locks or {}).get(day, ())
        if day not in days or len(set(replacements.values())) != len(replacements):
            raise ValueError(
                "delivery capacity v2 has an invalid transfer session or target"
            )
        for old, new in replacements.items():
            if not {old, new}.issubset(locked):
                raise ValueError(
                    "delivery capacity v2 requires a transfer custody lock"
                )
            if (
                old == new
                or old not in identities
                or new not in identities
                or identities[old] == identities[new]
                or old not in data
                or new not in data
                or day in data[old].date_to_idx
                or day not in data[new].date_to_idx
            ):
                raise ValueError(
                    "delivery capacity v2 lacks a dated exact-identity handoff"
                )


def run_rotation(
    panel,
    orders,
    model,
    bps,
    fills,
    diagnostics,
    *,
    capital=1_000_000,
    share_actions=None,
    peak_exit_features=None,
    locked_symbols=None,
    entry_blocked=None,
    gap_marks=None,
    announced_exits=None,
    liquidity=None,
    terminal_state=None,
    fill_reasons=None,
    rebalance_weights=None,
    pullback_events=None,
    downside_features=None,
    downside_events=None,
    reserve_by_rank=False,
    allocation_events=None,
    whole_shares=False,
    followup=None,
    position_transfers=None,
    review_interval=None,
    bonus_trade_restrictions=None,
    selection_events=None,
    review_schedule=None,
    daily_entry_audit=None,
    daily_issuer_audit=None,
    issuer_cap_audit=None,
    review_delay_audit=None,
    delivery_execution=None,
    delivery_capacity_v2=False,
):
    if delivery_capacity_v2:
        verify_delivery_capacity_transfers(
            panel,
            position_transfers,
            locked_symbols,
            liquidity,
            delivery_execution,
            reserve_by_rank,
            whole_shares,
        )
    if followup is not None and daily_entry_audit is not None:
        raise ValueError(
            "daily fresh entries and sale-proceeds follow-ups are separate trials"
        )
    if daily_issuer_audit is not None and (
        review_schedule is None
        or selection_events is None
        or followup is not None
        or daily_entry_audit is not None
        or issuer_cap_audit is not None
    ):
        raise ValueError(
            "daily issuer audit requires only the synchronized native review"
        )
    mapping = {
        "fast": "fast",
        "fast_guard": "fast_guard",
        "fast_40": "fast",
        "breadth": "breadth",
        "breadth_buffer": "breadth",
        "breadth_narrow75": "breadth_narrow75",
        "breadth_40": "breadth",
        "defensive": "breadth",
        "defensive_recovery": "defensive_recovery",
        "defensive_40": "breadth",
    }
    selected = mapping[model]
    remapped = {i: {**r, "breadth": r[selected]} for i, r in orders.items()}
    policy = "defensive" if model in ("defensive", "defensive_40") else "breadth"
    interval = (
        review_interval
        if review_interval is not None
        else (40 if model.endswith("_40") else 20)
    )
    plan = buffer.buffered_plan if model == "breadth_buffer" else buffer.ORIGINAL_PLAN
    cash_shortfall = followup is not None and followup[0] == "cash_shortfall"
    plan, execute = rotation_execution(
        plan, delivery_execution, bps, model, fills, review_schedule, panel[-1]
    )
    with (
        patch.object(precommitted, "plan", plan),
        patch.object(precommitted, "execute", execute),
    ):
        steps = [
            precommitted.simulation_steps(
                panel,
                remapped,
                policy,
                phase,
                bps,
                {},
                fills=fills,
                rebalance_interval=interval,
                diagnostics=diagnostics,
                capital=capital / len(rotation.PHASES),
                share_actions=share_actions,
                peak_exit_features=peak_exit_features,
                locked_symbols=locked_symbols,
                entry_blocked=entry_blocked,
                gap_marks=gap_marks,
                announced_exits=announced_exits,
                liquidity=liquidity,
                terminal_state=terminal_state,
                fill_reasons=fill_reasons,
                rebalance_weights=rebalance_weights,
                pullback_events=pullback_events,
                downside_features=downside_features,
                downside_events=downside_events,
                reserve_by_rank=reserve_by_rank,
                allocation_events=allocation_events,
                whole_shares=whole_shares,
                retry_followup="cash_shortfall"
                if cash_shortfall
                else followup is not None,
                retry_blocks=followup[2]["retry_blocks"] if cash_shortfall else None,
                position_transfers=position_transfers,
                bonus_trade_restrictions=bonus_trade_restrictions,
                selection_events=selection_events,
                review_schedule=review_schedule,
                observe_close=daily_entry_audit is not None
                or issuer_cap_audit is not None
                or daily_issuer_audit is not None,
                review_delay_audit=review_delay_audit,
                delivery_capacity_v2=delivery_capacity_v2,
            )
            for phase in rotation.PHASES
        ]
        if followup is not None:
            mode, featured, evidence = followup
            for i in range(len(panel[-1])):
                synchronized = [next(sleeve) for sleeve in steps]
                if cash_shortfall:
                    precommitted.reserve_cash_shortfall_retries(
                        synchronized,
                        panel[0],
                        featured,
                        i,
                        bps / 20000,
                        evidence,
                        share_actions,
                        locked_symbols,
                        entry_blocked,
                        announced_exits,
                    )
                    continue
                precommitted.reserve_sale_followups(
                    synchronized,
                    panel[0],
                    featured,
                    i,
                    bps / 20000,
                    mode,
                    evidence,
                    share_actions,
                    locked_symbols,
                    entry_blocked,
                    announced_exits,
                )
        if daily_issuer_audit is not None:
            lookup, restrict, decisions, *parameters = daily_issuer_audit
            persistence = bool(parameters and parameters[0])
            for i, day in enumerate(panel[-1]):
                states = [next(sleeve) for sleeve in steps]
                previous_top_ten = (
                    (remapped[i - 1]["breadth"].keys() if i else frozenset())
                    if persistence
                    else None
                )
                decision = daily_issuer_review(
                    states,
                    day,
                    review_schedule[day],
                    selection_events[-1],
                    remapped[i]["breadth"],
                    panel[0],
                    lookup,
                    restrict,
                    previous_top_ten=previous_top_ten,
                )
                decisions.append(decision)
        if daily_entry_audit is not None or issuer_cap_audit is not None:
            audit_rotation_closes(
                steps,
                panel,
                orders,
                bps / 20_000,
                daily_entry_audit,
                issuer_cap_audit,
                position_transfers,
                share_actions,
                locked_symbols,
                entry_blocked,
                announced_exits,
            )
        parts = [precommitted.finish_simulation(sleeve) for sleeve in steps]
    return [sum(row) for row in zip(*(part[0] for part in parts), strict=True)]


def effective_issuer(symbol, successors):
    while symbol in successors:
        symbol = successors[symbol]
    return symbol


def audit_rotation_closes(
    steps,
    panel,
    orders,
    fee,
    daily_audit,
    cap_audit,
    transfers,
    actions,
    locks,
    blocked,
    announced,
):
    """Advance each sleeve once, then apply the two research policies to that close."""
    raw = panel[0]
    successors = {}
    for i, day in enumerate(panel[-1]):
        states = [next(sleeve) for sleeve in steps]
        successors.update((transfers or {}).get(day, {}))
        fresh = None
        if daily_audit is not None:
            featured, daily_events = daily_audit
            start = len(daily_events["reservations"])
            reserve_daily_fresh_entries(
                states,
                raw,
                featured,
                orders,
                i,
                fee,
                daily_events,
                actions,
                locks,
                blocked,
                announced,
                successors=successors if cap_audit is not None else None,
            )
            fresh = daily_events["reservations"][start:]
        if cap_audit is not None and (i % 20 in rotation.PHASES or fresh):
            cap_events, verified_marks, *options = cap_audit
            trend, replacement = (*options, None, None)[:2]
            start = len(cap_events)
            marked, pending = cap_issuer_reservations(
                states,
                i % 20,
                raw,
                day,
                verified_marks.get(day, {}),
                successors,
                cap_events,
                fresh=fresh if i % 20 not in rotation.PHASES else None,
                trend=trend,
            )
            if replacement is not None:
                veto = set().union(
                    (actions or {}).get(day, {}),
                    (locks or {}).get(day, ()),
                    (blocked or {}).get(day, ()),
                    (announced or {}).get(day, ()),
                )
                replace_cap_blocked_slots(
                    next(state for state in states if state["sleeve"] == i % 20),
                    raw,
                    day,
                    fee,
                    orders[i]["breadth"],
                    replacement["rankings"][i],
                    replacement["industries"],
                    successors,
                    marked,
                    pending,
                    veto,
                    cap_events,
                    cap_events[start:],
                    replacement["slots"],
                )


def cap_issuer_reservations(
    states,
    review_phase,
    data,
    day,
    close_marks,
    successors,
    events,
    *,
    fresh=None,
    trend=None,
):
    """Clip only today's new orders, in the original reservation order."""
    nav = sum(state["equity"] for state in states)
    ceiling = nav * 0.05
    marked, pending = Counter(), Counter()
    missing = set()
    by_phase = {state["sleeve"]: state for state in states}
    if fresh is None:
        proposed = [
            (review_phase, symbol) for symbol in by_phase[review_phase]["pending"][1]
        ]
    else:
        proposed = [(int(row["sleeve"]), row["symbol"]) for row in fresh]
    proposals = set(proposed)
    for state in states:
        for symbol, shares in sorted(state["book"].items()):
            series = data[symbol]
            idx = series.date_to_idx.get(day)
            close = (
                series.bars[idx].close if idx is not None else close_marks.get(symbol)
            )
            if close is None or not isfinite(close) or close <= 0:
                missing.add(symbol)
            else:
                marked[effective_issuer(symbol, successors)] += shares * close
        for symbol, (quantity, limit) in state["pending"][1].items():
            if (state["sleeve"], symbol) not in proposals:
                pending[effective_issuer(symbol, successors)] += quantity * limit
    for phase, symbol in proposed:
        buys = by_phase[phase]["pending"][1]
        requested, limit = buys[symbol]
        company = effective_issuer(symbol, successors)
        before = marked[company] + pending[company]
        headroom = max(0.0, ceiling - before)
        change = trend.get((day, symbol)) if trend is not None else None
        applies = change is None or not isfinite(change) or change <= 0
        accepted = (
            requested
            if not applies
            else (
                min(requested, int(headroom / limit))
                if not missing and isfinite(nav) and nav > 0
                else 0
            )
        )
        pending[company] += accepted * limit
        if accepted:
            buys[symbol] = accepted, limit
        else:
            del buys[symbol]
        events.append(
            {
                "decision": day.isoformat(),
                "sleeve": phase,
                "symbol": symbol,
                "issuer": company,
                "nav_inr": nav,
                "cap_inr": ceiling,
                "held_value_inr": marked[company],
                "committed_value_inr": before,
                "limit": limit,
                "requested": requested,
                "reserved": accepted,
                "missing_held_marks": sorted(missing),
                **(
                    {"cap_applied": applies, "own_return_20": change}
                    if trend is not None
                    else {}
                ),
            }
        )
    return marked, pending


def replace_cap_blocked_slots(  # noqa: C901 - frozen slot, issuer and reservation constraints
    state,
    data,
    day,
    fee,
    weights,
    ranking,
    industries,
    successors,
    marked,
    pending,
    veto,
    cap_events,
    original,
    slots,
):
    sleeve_issuers = {effective_issuer(symbol, successors) for symbol in state["book"]}
    blocked = [
        row
        for row in original
        if (
            row["reserved"] == 0
            and row["requested"] > 0
            and row["symbol"] in weights
            and row["issuer"] not in sleeve_issuers
            and not row["missing_held_marks"]
            and isfinite(row["nav_inr"])
            and row["nav_inr"] > 0
            and row["cap_inr"] - row["committed_value_inr"] < row["limit"]
        )
    ]
    if not blocked:
        return
    available_slots = set(weights) - {row["symbol"] for row in blocked}
    counts = Counter(industries[symbol] for symbol in available_slots)
    original_issuers = {effective_issuer(symbol, successors) for symbol in weights}
    occupied = original_issuers | {
        issuer for issuer, amount in marked.items() if amount > 0
    }
    occupied.update(issuer for issuer, amount in pending.items() if amount > 0)
    buys = state["pending"][1]
    cash = state["cash"] - sum(qty * limit * (1 + fee) for qty, limit in buys.values())
    for row in blocked:
        limit_budget = row["requested"] * row["limit"] * (1 + fee)
        slot = {
            "decision": row["decision"],
            "sleeve": row["sleeve"],
            "blocked_symbol": row["symbol"],
            "blocked_issuer": row["issuer"],
            "blocked_reservation_inr": limit_budget,
            "replacement": None,
        }
        for rank, symbol in enumerate(ranking, 1):
            industry = industries.get(symbol)
            issuer = effective_issuer(symbol, successors)
            if (
                symbol in veto
                or issuer in occupied
                or not industry
                or counts[industry] >= 2
            ):
                continue
            series = data[symbol]
            close = series.bars[series.date_to_idx[day]].close
            _, plan = buffer.buffered_plan(
                {},
                min(cash, limit_budget),
                {symbol: weights[row["symbol"]]},
                {symbol: close},
                state["equity"],
                fee,
                reserve_by_rank=True,
                whole_shares=True,
            )
            if symbol not in plan:
                continue
            requested, limit = plan[symbol]
            before = marked.get(issuer, 0) + pending[issuer]
            reserved = min(requested, int(max(0, row["cap_inr"] - before) / limit))
            if not reserved:
                continue
            amount = reserved * limit * (1 + fee)
            cash -= amount
            buys[symbol] = reserved, limit
            pending[issuer] += reserved * limit
            counts[industry] += 1
            occupied.add(issuer)
            cap_events.append(
                {
                    **row,
                    "symbol": symbol,
                    "issuer": issuer,
                    "held_value_inr": marked.get(issuer, 0),
                    "committed_value_inr": before,
                    "limit": limit,
                    "requested": requested,
                    "reserved": reserved,
                }
            )
            slot.update(
                replacement=symbol,
                issuer=issuer,
                rank=rank,
                industry=industry,
                limit=limit,
                reserved=reserved,
                reservation_inr=amount,
            )
            break
        slots.append(slot)
    if cash < -1e-6 or sum(counts.values()) > 10 or max(counts.values(), default=0) > 2:
        raise ValueError(
            "issuer replacement exceeded original cash or target basket limits"
        )


def regime_name(day, cross):
    index = cross[0].index(day)
    value = cross[1].get(cross[0][index - 1]) if index else None
    return (
        "unknown"
        if value is None
        else "rally"
        if value > 2
        else "bear"
        if value < -2
        else "sideways"
    )


def main():  # noqa: C901 - matched portfolio evidence reporting
    panel = study.load(Path(sys.argv[1]))
    data, cross, sectors, membership, days = panel
    orders = build_orders(panel)
    ranks = {}
    for i, day in enumerate(cross[0]):
        if study.START <= day <= study.END:
            ranks[day] = shared.rankings(
                data,
                cross,
                i,
                study.cohort(data, membership, day),
                profiles=("swing-growth-v3", "swing-growth-v4"),
            )
            ranks[day]["regime"] = study.regime(cross, day)
    rows = []
    fill_path = study.HERE / "portfolio_fills.csv"
    trip_path = study.HERE / "portfolio_round_trips.csv"
    open_path = study.HERE / "portfolio_open_positions.csv"
    diagnostic_path = study.HERE / "portfolio_diagnostics.csv"
    with (
        fill_path.open("w", newline="") as ff,
        trip_path.open("w", newline="") as tf,
        open_path.open("w", newline="") as of,
        diagnostic_path.open("w", newline="") as df,
    ):
        fw = csv.writer(ff)
        tw = csv.writer(tf)
        ow = csv.writer(of)
        dw = csv.writer(df)
        dw.writerow(
            (
                "model",
                "bps",
                "day",
                "sleeve",
                "stage",
                "count_a",
                "count_b",
                "count_c",
                "target_weight",
            )
        )
        fw.writerow(
            (
                "model",
                "bps",
                "day",
                "phase",
                "symbol",
                "side",
                "quantity",
                "price",
                "fee",
                "sleeve",
            )
        )
        tw.writerow(
            ("model", "bps", "symbol", "entry", "exit", "net_pnl", "entry_regime")
        )
        ow.writerow(
            (
                "model",
                "bps",
                "symbol",
                "quantity",
                "basis",
                "estimated_liquidation_value",
                "partial_realized",
                "entry",
            )
        )
        for bps in (25, 50, 100):
            for model in MODELS:
                fills = []
                diagnostics = []
                if model.startswith("swing-growth"):
                    curve, _, _, _ = precommitted_controls.replay(
                        data,
                        cross[0],
                        ranks,
                        sectors,
                        model,
                        study.START,
                        study.END,
                        bps,
                        fills=fills,
                        diagnostics=diagnostics,
                    )
                else:
                    curve = run_rotation(panel, orders, model, bps, fills, diagnostics)
                for event in diagnostics:
                    dw.writerow((model, bps, *event))
                symbols = {row[2] for row in fills}
                marks = {
                    x: data[x].bars[data[x].date_to_idx[days[-1]]].close
                    for x in symbols
                    if days[-1] in data[x].date_to_idx
                }
                book = round_trips.aggregate(fills, marks, bps / 20000)
                if abs(book["nav"] - curve[-1]) > 0.01:
                    raise ValueError(
                        f"NAV mismatch {model} {bps}: {book['nav'] - curve[-1]}"
                    )
                for fill in fills:
                    fw.writerow((model, bps, *fill))
                regime = defaultdict(lambda: {"closed": 0, "wins": 0, "net_pnl": 0.0})
                trips = book["round_trips"]
                for t in trips:
                    label = regime_name(
                        __import__("datetime").date.fromisoformat(t["entry"]), cross
                    )
                    g = regime[label]
                    g["closed"] += 1
                    g["wins"] += t["net_pnl"] > 0
                    g["net_pnl"] += t["net_pnl"]
                    tw.writerow(
                        (
                            model,
                            bps,
                            t["symbol"],
                            t["entry"],
                            t["exit"],
                            t["net_pnl"],
                            label,
                        )
                    )
                for position in book["open_positions"]:
                    ow.writerow(
                        (
                            model,
                            bps,
                            position["symbol"],
                            position["quantity"],
                            position["basis"],
                            position["estimated_liquidation_value"],
                            position["partial_realized"],
                            position["entry"],
                        )
                    )
                annual = {}
                for year in sorted({day.year for day in days}):
                    indexes = [i for i, day in enumerate(days) if day.year == year]
                    annual[str(year)] = 100 * (
                        curve[indexes[-1] + 1] / curve[indexes[0]] - 1
                    )
                rows.append(
                    {
                        "model": model,
                        "bps": bps,
                        **rotation.summary(curve, (study.END - study.START).days + 1),
                        "closed_round_trips": len(trips),
                        "win_rate_pct": 100
                        * sum(t["net_pnl"] > 0 for t in trips)
                        / len(trips)
                        if trips
                        else None,
                        "open_instruments": len(book["open_positions"]),
                        "nav": book["nav"],
                        "cash": book["cash"],
                        "realized_pnl": book["realized_pnl"],
                        "unrealized_pnl": book["unrealized_pnl"],
                        "nav_error": book["nav"] - curve[-1],
                        "annual_return_pct": annual,
                        "turnover_inr": sum(
                            qty * price for _, _, _, _, qty, price, _, _ in fills
                        ),
                        "fees_inr": sum(fee for _, _, _, _, _, _, fee, _ in fills),
                        "return_quality": return_quality.summarize(curve),
                        "daily_regimes": regime_metrics.summarize(days, curve, cross),
                        "entry_regimes": dict(regime),
                    }
                )
    sources = (
        __file__,
        precommitted.__file__,
        precommitted_controls.__file__,
        round_trips.__file__,
        rotation.__file__,
        shared.__file__,
        buffer.__file__,
        study.__file__,
        regime_metrics.__file__,
        return_quality.__file__,
    )
    result = {
        "status": "retrospective_exploratory_not_promotable",
        "start": str(study.START),
        "end": str(study.END),
        "data_sha256": study.META["sha256"],
        "source_sha256": {
            Path(p).name: hashlib.sha256(Path(p).read_bytes()).hexdigest()
            for p in sources
        },
        "limitations": [
            "fixed current-cohort survivor bias and incomplete historical membership",
            "adjusted prices and unresolved distributions and demergers",
            "no partial execution or historical live safety evidence",
            "simultaneous sleeve fills retain gross modeled fees",
            "model variants predeclared after previous results were observed",
        ],
        "results": rows,
    }
    (study.HERE / "portfolio_research.json").write_text(
        json.dumps(result, indent=2) + "\n"
    )


PROFILES = ("swing-growth-v3", "swing-growth-v4")
UNIVERSE_MODELS = (
    *PROFILES,
    "fast",
    "breadth",
    "defensive",
    "fast_guard",
    "breadth_buffer",
    "breadth_narrow75",
    "defensive_recovery",
)


def snapshot(root, label, filename, count):
    record = json.loads((root / "universe_snapshots" / filename).read_text())
    raw = base64.b64decode(record[f"{label}_source_csv_base64"], validate=True)
    digest = hashlib.sha256(raw).hexdigest()
    if digest != record[f"{label}_source_sha256"]:
        raise ValueError(f"{label} constituent digest mismatch")
    rows = list(csv.DictReader(raw.decode("utf-8-sig").splitlines()))
    symbols = {r["Symbol"]: (r["ISIN Code"], r["Industry"], r["Series"]) for r in rows}
    if (
        len(rows) != count
        or len(symbols) != count
        or len({r[0] for r in symbols.values()}) != count
        or not all(_valid_isin(v[0]) for v in symbols.values())
    ):
        raise ValueError(f"{label} invalid constituent identities")
    return symbols, {
        "source_url": record[f"{label}_source_url"],
        "sha256": digest,
        "retrieved_at": record["retrieved_at"],
        "declared_window_end": record["window_end"],
        "constituents": count,
    }


def observe_equity_series_marks(archive, tracked, last_eq, candidates, observed_eq):
    """Observe a same-identity BE print against the previously seen EQ line."""
    counts_by_isin = Counter(row.isin for row in archive.rows)
    counts_by_symbol = Counter(row.symbol for row in archive.rows)
    for row in archive.rows:
        if (
            row.isin not in tracked
            or row.isin in archive.invalid_keys
            or row.symbol in archive.invalid_keys
            or counts_by_isin[row.isin] != 1
            or counts_by_symbol[row.symbol] != 1
        ):
            continue
        if row.series == "EQ":
            observed_eq[row.isin].add(archive.session)
            if row.volume > 0:
                last_eq[row.isin] = row.symbol
        elif (
            row.series == "BE"
            and row.volume > 0
            and last_eq.get(row.isin) == row.symbol
            and row.close > 0
        ):
            candidates[archive.session][row.isin] = {
                "symbol": row.symbol,
                "close": float(row.close),
                "volume": row.volume,
                "sha256": archive.sha256,
            }


def archived_prices(  # noqa: C901 - shared verified archive admission
    root,
    isins,
    expected,
    *,
    noticed_symbols=None,
    observations=None,
    eq_positive_only=False,
    include_warmup=True,
    observe_series=None,
):
    """Read the integrated adapter's digest-validated raw archive."""
    sessions = {}
    for path in (root / "bhavcopy-raw").rglob("*.json"):
        metadata = json.loads(path.read_text())
        day = date.fromisoformat(metadata["session"])
        if (include_warmup and date(2014, 1, 1) <= day < study.START) or str(
            day
        ) in expected:
            sessions.setdefault(day, set()).add(metadata["sha256"])
    provider = NseBhavcopyProvider(storage_root=root)
    discovered = set(isins)
    prices = defaultdict(dict)
    accepted, rejected, last_eq = {}, {}, {}
    for day, candidates in sorted(sessions.items()):
        source = provider._read_cached_session(day)
        if len(candidates) != 1 or source is None or {source.sha256} != candidates:
            rejected[str(day)] = "conflicting_or_unreadable_archive"
            continue
        accepted[day] = source.sha256
        if observe_series is not None:
            tracked, series_candidates, observed_eq = observe_series
            observe_equity_series_marks(
                source, tracked, last_eq, series_candidates, observed_eq
            )
        for row in source.rows:
            valid = (
                row.isin not in source.invalid_keys
                and row.symbol not in source.invalid_keys
            )
            noticed = (
                noticed_symbols is not None
                and row.symbol in noticed_symbols
                and row.series == "EQ"
                and valid
                and _valid_isin(row.isin)
            )
            if noticed:
                noticed_symbols[row.symbol].add(row.isin)
            track = (
                observations is not None
                and valid
                and (row.isin in discovered or row.symbol in noticed_symbols)
            )
            if track:
                discovered.add(row.isin)
                if row.volume > 0:
                    observations[day].setdefault(row.symbol, []).append(
                        (row.isin, row.series)
                    )
            if (
                (row.isin in isins or noticed or track)
                and valid
                and (not eq_positive_only or (row.series == "EQ" and row.volume > 0))
            ):
                prices[row.isin][day] = study.w.DailyBar(
                    day,
                    float(row.open),
                    float(row.high),
                    float(row.low),
                    float(row.close),
                    row.volume,
                )
    return prices, accepted, rejected


def build_panel(symbols, prices, sessions, *, coverage_sessions=None):
    """Keep a common, continuously marked sample after each security first appears."""
    data, industries, coverage = {}, {}, []
    for symbol, (isin, industry, series) in sorted(symbols.items()):
        bars = prices.get(isin, {})
        usable_dates = sorted(bars)
        qualified_dates = (
            usable_dates
            if coverage_sessions is None
            else [day for day in usable_dates if day in coverage_sessions]
        )
        first = qualified_dates[0] if qualified_dates else None
        missing = sum(
            d >= first and d not in bars
            for d in (sessions if coverage_sessions is None else coverage_sessions)
            if first is not None
        )
        reason = (
            "snapshot_series_not_EQ"
            if series != "EQ"
            else "missing_industry"
            if not industry
            else "no_same_isin_bars"
            if not qualified_dates
            else "gaps_after_first_bar"
            if missing
            else "insufficient_bars"
            if len(qualified_dates) < 241
            else "included"
        )
        coverage.append(
            {
                "symbol": symbol,
                "isin": isin,
                "first_bar": str(first) if first else "",
                "last_bar": str(usable_dates[-1]) if first else "",
                "bars": len(bars),
                "missing_after_first": missing,
                "status": reason,
            }
        )
        if reason == "included":
            industries[symbol] = industry
            data[symbol] = study.w.prepare_symbol_series(
                [bars[d] for d in usable_dates]
            )
    cross = study.w.compute_daily_cross_section(data)
    days = [day for day in sessions if study.START <= day <= study.END]
    if not set(days) <= set(cross[0]):
        absent = sorted(set(days) - set(cross[0]))
        print(
            f"Admitted {len(data)} listings with {len(absent)} whole-cohort gaps. First gap dates: {absent[:8]}",
            flush=True,
        )
        raise ValueError("cohort lacks marks for entire sessions")
    return (
        data,
        cross,
        industries,
        SimpleNamespace(snapshot_for=lambda day: None),
        days,
    ), coverage


def account(panel, model, bps, orders, variants, ranks, *, capital=1_000_000):
    import signal_exit_study  # noqa: PLC0415 - research runner shares this module

    data, cross, industries, _, _ = panel
    fills = []
    if model in PROFILES:
        curve, *_ = precommitted_controls.replay(
            data,
            cross[0],
            ranks,
            industries,
            model,
            study.START,
            study.END,
            bps,
            capital=capital,
            fills=fills,
        )
    elif model in signal_exit_study.FAMILY:
        if capital != 1_000_000:
            raise ValueError("capital sensitivity is limited to base profiles")
        curve, fills = signal_exit_study.selective_study.run(
            panel, variants, model, bps
        )
    else:
        curve = run_rotation(panel, orders, model, bps, fills, [], capital=capital)
    return curve, fills


def terminal_unit_fills(fills, actions, position_transfers=None):
    """Express executed fills in a common unit for episode accounting only."""
    if not actions and not position_transfers:
        return fills
    events = defaultdict(list)
    for day, changes in (actions or {}).items():
        for symbol, multiplier in changes.items():
            events[symbol].append((day, multiplier))
    transitions = [
        (day, old, new)
        for day, changes in sorted((position_transfers or {}).items())
        for old, new in changes.items()
    ]
    converted = []
    for day, phase, symbol, side, quantity, price, fee, sleeve in fills:
        scale = 1
        effective, instrument = day, symbol
        for transition, predecessor, successor in transitions:
            if instrument == predecessor and effective < transition:
                scale *= prod(
                    multiplier
                    for event, multiplier in events[instrument]
                    if effective < event <= transition
                )
                effective, instrument = transition, successor
        scale *= prod(
            multiplier for event, multiplier in events[instrument] if effective < event
        )
        converted.append(
            (day, phase, instrument, side, quantity * scale, price / scale, fee, sleeve)
        )
    return converted


def check_annual_entries(daily, trips, opened):
    daily_entries = Counter()
    for row in daily:
        daily_entries[row["day"][:4]] += row["new_entries"]
    ledger_entries = Counter(row["entry"][:4] for row in (*trips, *opened))
    if daily_entries != ledger_entries:
        raise ValueError(
            "annual entry count differs between daily and instrument fill ledgers"
        )
    return dict(daily_entries)


def annual_fill_audit(daily, book, curve, annual):
    trips = book["round_trips"]
    opening_counts = check_annual_entries(daily, trips, book["open_positions"])
    periods = defaultdict(list)
    closures = defaultdict(list)
    for row in daily:
        periods[row["day"][:4]].append(row)
    for trip in trips:
        closures[trip["exit"][:4]].append(trip["net_pnl"])
    for year, days in periods.items():
        initial, ending = annual[year]
        nav = [initial, *(r["nav"] for r in days)]
        outcomes = closures[year]
        yield {
            "period": year,
            "first_session": days[0]["day"],
            "last_session": days[-1]["day"],
            "partial_period": int(year) == study.END.year
            and study.END.month == 12
            and study.END.day < 31,
            "opening_nav_inr": initial,
            "ending_nav_inr": ending,
            "net_return_pct": 100 * (ending / initial - 1),
            "max_drawdown_pct": -rotation.summary(nav, len(days))["dd"],
            **utilization.summarize(days),
            **closed_fill_accuracy(outcomes),
            "buy_fills": sum(r["buy_fills"] for r in days),
            "sell_fills": sum(r["sell_fills"] for r in days),
            "independent_entry_count": opening_counts[year],
        }
    outcomes = [t["net_pnl"] for t in trips]
    yield {
        "period": "full",
        "first_session": daily[0]["day"],
        "last_session": daily[-1]["day"],
        "partial_period": False,
        "opening_nav_inr": curve[0],
        "ending_nav_inr": curve[-1],
        "net_return_pct": 100 * (curve[-1] / curve[0] - 1),
        "max_drawdown_pct": -rotation.summary(curve, len(daily))["dd"],
        **utilization.summarize(daily),
        **closed_fill_accuracy(outcomes),
        "buy_fills": sum(r["buy_fills"] for r in daily),
        "sell_fills": sum(r["sell_fills"] for r in daily),
        "independent_entry_count": sum(opening_counts.values()),
        "annualized_turnover_pct": 100
        * 365.25
        / ((study.END - study.START).days + 1)
        * sum(row["turnover"] / curve[i] for i, row in enumerate(daily)),
    }


def closed_fill_accuracy(outcomes):
    wins = sum(amount > 0 for amount in outcomes)
    losses = -sum(min(amount, 0) for amount in outcomes)
    return {
        "closed_round_trips": len(outcomes),
        "closed_wins": wins,
        "win_rate_pct": 100 * wins / len(outcomes) if outcomes else None,
        "profit_factor": sum(max(amount, 0) for amount in outcomes) / losses
        if losses
        else None,
    }


def summarize(  # noqa: C901 - reconcile NAV and emit requested matched account audits
    panel,
    curve,
    fills,
    bps,
    report_cross,
    *,
    share_actions=None,
    gap_marks=None,
    audit_rows=None,
    regime_audit=None,
    daily_audit=None,
    position_transfers=None,
    verified_close_marks=None,
    episode_audit=None,
    active_symbols=None,
):
    data, cross, _, _, days = panel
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
                (str(f[0]), *f[1:]),
                strict=True,
            )
        )
        for f in fills
    ]
    daily = utilization.reconstruct(
        days,
        data,
        cross,
        raw,
        bps,
        starting_equity=curve[0],
        share_actions=share_actions,
        gap_marks=gap_marks,
        position_transfers=position_transfers,
        verified_close_marks=verified_close_marks,
        active_symbols=active_symbols,
    )
    if any(
        abs(row["nav"] - nav) > 0.01 for row, nav in zip(daily, curve[1:], strict=True)
    ):
        raise ValueError("daily NAV differs from reconstructed ledger")
    if daily_audit is not None:
        daily_audit.extend(daily)
    close_day = days[-1]
    marks = {
        symbol: series.bars[series.date_to_idx[close_day]].close
        for symbol, series in data.items()
        if close_day in series.date_to_idx
    }
    if gap_marks is not None:
        marks.update(gap_marks.get(close_day, {}))
    book = round_trips.aggregate(
        terminal_unit_fills(fills, share_actions, position_transfers),
        marks,
        bps / 20000,
        starting_equity=curve[0],
    )
    if abs(book["nav"] - curve[-1]) > 0.01:
        raise ValueError("terminal NAV differs from instrument ledger")
    trips = book["round_trips"]
    if episode_audit is not None:
        episode_audit.extend(trips)
    annual = {}
    months = defaultdict(list)
    for i, row in enumerate(daily):
        year = row["day"][:4]
        annual.setdefault(year, [curve[i], 0])
        annual[year][1] = curve[i + 1]
        months[row["day"][:7]].append(row)
    if audit_rows is not None:
        audit_rows.extend(annual_fill_audit(daily, book, curve, annual))
    if regime_audit is not None:
        groups = defaultdict(list)
        grouped_returns = defaultdict(list)
        for i, row in enumerate(daily):
            groups[row["regime"]].append(row)
            grouped_returns[row["regime"]].append(curve[i + 1] / curve[i])
        for label, records in groups.items():
            regime_audit[label] = {
                **utilization.summarize(records),
                "compounded_labeled_daily_returns_pct": 100
                * (prod(grouped_returns[label]) - 1),
                "buy_fills": sum(row["buy_fills"] for row in records),
                "sell_fills": sum(row["sell_fills"] for row in records),
            }
    gap_audit = {}
    if gap_marks is not None:
        gap_audit = {
            "held_unpriced_sessions": sum(
                bool(row["unpriced_positions"]) for row in daily
            ),
            "held_unpriced_instrument_sessions": sum(
                len(row["unpriced_positions"]) for row in daily
            ),
            "ever_unpriced_symbols": sorted(
                {s for row in daily for s in row["unpriced_positions"]}
            ),
            "terminal_unpriced_positions": [
                position
                for position in book["open_positions"]
                if position["symbol"] in daily[-1]["unpriced_positions"]
            ],
        }
    return {
        **rotation.summary(curve, (study.END - study.START).days + 1),
        **utilization.summarize(daily),
        "win_rate_pct": 100 * sum(t["net_pnl"] > 0 for t in trips) / len(trips)
        if trips
        else None,
        "closed_round_trips": len(trips),
        "open_instruments": len(book["open_positions"]),
        "annual_return_pct": {
            year: 100 * (last / first - 1) for year, (first, last) in annual.items()
        },
        "return_quality": return_quality.summarize(curve),
        "daily_regimes": regime_metrics.summarize(days, curve, report_cross),
        **gap_audit,
    }, months


def run_universes(root, *, capital_only=False):  # noqa: C901 - shared research matrix
    import signal_exit_study  # noqa: PLC0415 - research runner shares this module

    specs = (
        ("nifty200", "nifty-universe-v3.json", 200),
        ("nifty500", "nifty100-nifty500.json", 501),
    )
    snapshots = {
        label: snapshot(root, label, filename, count)
        for label, filename, count in specs
    }
    with (study.HERE / "portfolio_utilization_daily.csv").open() as stream:
        expected = {
            row["day"]
            for row in csv.DictReader(stream)
            if row["model"] == PROFILES[0] and row["bps"] == "25"
        }
    prices, archives, rejected = archived_prices(
        root,
        {v[0] for symbols, _ in snapshots.values() for v in symbols.values()},
        expected,
    )
    panels, provenance, coverage_rows = {}, {}, []
    for label, (symbols, provenance[label]) in snapshots.items():
        panels[label], coverage = build_panel(symbols, prices, list(archives))
        coverage_rows.extend(dict(universe=label, **row) for row in coverage)
    if not capital_only:
        study.write_csv(study.HERE / "universe_coverage.csv", coverage_rows)
    missing = sorted(expected - {str(d) for d in archives})
    print(
        f"Raw archives: {len(archives)}. Previously observed sessions absent: {len(missing)}. Admitted: {[(label, len(panel[0])) for label, panel in panels.items()]}",
        flush=True,
    )
    metadata = {
        "snapshots": provenance,
        "archive_digests": {str(d): h for d, h in archives.items()},
        "rejected_archives": rejected,
        "missing_reference_sessions": missing,
    }
    source_path = study.HERE / "universe_sources.json"
    if capital_only:
        if json.loads(source_path.read_text()) != metadata:
            raise ValueError("capital sensitivity sources differ from universe report")
    else:
        source_path.write_text(json.dumps(metadata, indent=2) + "\n")
    if missing:
        raise ValueError(f"{len(missing)} reference sessions missing from raw archives")
    results, month_rows = [], []
    capital_models = (*PROFILES, "fast", "breadth", "defensive")
    report_cross = panels["nifty500"][1]
    for label, panel in panels.items():
        data, cross, _, _, days = panel
        ranks = {
            day: shared.rankings(data, cross, i, data.keys(), profiles=PROFILES)
            for i, day in enumerate(cross[0])
            if study.START <= day <= study.END
        }
        orders = build_orders(panel)
        variants = None if capital_only else signal_exit_study.build(panel)
        if capital_only:
            results.extend(
                capital_accounts(
                    panel, label, orders, ranks, report_cross, capital_models
                )
            )
            continue
        for bps in (25, 50, 100):
            for model in (*UNIVERSE_MODELS, *signal_exit_study.FAMILY):
                print(label, bps, model, flush=True)
                curve, fills = account(panel, model, bps, orders, variants, ranks)
                stats, months = summarize(panel, curve, fills, bps, report_cross)
                results.append(dict(universe=label, model=model, bps=bps, **stats))
                previous = curve[0]
                for month, values in months.items():
                    nav = values[-1]["nav"]
                    month_rows.append(
                        dict(
                            universe=label,
                            model=model,
                            bps=bps,
                            month=month,
                            partial=month == str(days[-1])[:7],
                            return_pct=100 * (nav / previous - 1),
                            **utilization.summarize(values),
                        )
                    )
                    previous = nav
    if capital_only:
        publish_capital(results, source_path)
        return
    by_id = {(r["universe"], r["model"], r["bps"]): r for r in results}
    for row in results:
        row["return_band"] = practical_gates.return_band(row["cagr"])
        if row["universe"] == "nifty500":
            row["comparison_vs_nifty200"] = practical_gates.compare(
                row, by_id["nifty200", row["model"], row["bps"]]
            )
    study.write_csv(study.HERE / "universe_monthly.csv", month_rows)
    files = (
        __file__,
        signal_exit_study.selective_study.__file__,
        rotation.__file__,
        signal_exit_study.__file__,
        precommitted.__file__,
        precommitted_controls.__file__,
        round_trips.__file__,
        practical_gates.__file__,
        utilization.__file__,
    )
    (study.HERE / "universe_results.json").write_text(
        json.dumps(
            {
                "status": "exploratory_fixed_snapshot_unadjusted_prices",
                "source_sha256": {
                    Path(f).name: hashlib.sha256(Path(f).read_bytes()).hexdigest()
                    for f in files
                },
                "results": results,
            },
            indent=2,
        )
        + "\n"
    )


def capital_accounts(panel, label, orders, ranks, report_cross, models):
    for bps in (25, 50, 100):
        for model in models:
            for capital in (1_000_000, 2_500_000):
                curve, fills = account(
                    panel, model, bps, orders, None, ranks, capital=capital
                )
                stats, _ = summarize(panel, curve, fills, bps, report_cross)
                yield dict(
                    universe=label,
                    model=model,
                    bps=bps,
                    starting_equity=capital,
                    ending_equity=curve[-1],
                    net_profit_inr=curve[-1] - capital,
                    total_return_pct=100 * (curve[-1] / capital - 1),
                    buy_fills=sum(f[3] == "BUY" for f in fills),
                    sell_fills=sum(f[3] == "SELL" for f in fills),
                    **stats,
                )
                print(label, bps, model, capital, flush=True)


def publish_capital(results, source_path):
    original = json.loads((study.HERE / "universe_results.json").read_text())["results"]
    by_key = {(r["universe"], r["model"], r["bps"]): r for r in original}
    bases = {}
    for row in results:
        key = (row["universe"], row["model"], row["bps"])
        if row["starting_equity"] == 1_000_000:
            for metric in practical_gates.METRICS:
                if abs(row[metric] - by_key[key][metric]) > 1e-9:
                    raise ValueError(f"₹10 lakh baseline failed reproduction for {key}")
            bases[key] = row
        else:
            row["comparison_vs_10_lakh"] = practical_gates.compare(row, bases[key])
    result = {
        "status": "exploratory_capital_sensitivity",
        "price_manifest_sha256": hashlib.sha256(source_path.read_bytes()).hexdigest(),
        "source_sha256": {
            Path(f).name: hashlib.sha256(Path(f).read_bytes()).hexdigest()
            for f in (
                __file__,
                precommitted.__file__,
                precommitted_controls.__file__,
                utilization.__file__,
                round_trips.__file__,
                practical_gates.__file__,
            )
        },
        "results": results,
    }
    (study.HERE / "capital_sensitivity.json").write_text(
        json.dumps(result, indent=2) + "\n"
    )
    render_capital(results, bases)


def render_capital(results, bases):
    lines = [
        "# Starting capital sensitivity",
        "",
        "Matched Nifty 200 and Nifty 500 survivor-cohort simulations from 1 January 2015 to 14 December 2026. Controls and rotation families use the same raw archives, date grid and rules at ₹10 lakh and ₹25 lakh. All 30 ₹10 lakh accounts reproduce their prior CAGR, win rate and drawdown. Both the independent daily NAV reconstruction and terminal position ledger reconcile within ₹0.01.",
        "",
        "| Universe | Strategy | Net CAGR % ₹10L → ₹25L | Win % ₹10L → ₹25L | Drawdown % ₹10L → ₹25L | Mean invested % ₹10L → ₹25L | Closed positions ₹10L → ₹25L |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for higher in results:
        if higher["starting_equity"] != 2_500_000 or higher["bps"] != 25:
            continue
        key = (higher["universe"], higher["model"], higher["bps"])
        lower = bases[key]
        cells = [
            f"{lower[k]:.2f} → {higher[k]:.2f}"
            for k in (*practical_gates.METRICS, "mean_exposure_pct")
        ]
        cells.append(f"{lower['closed_round_trips']} → {higher['closed_round_trips']}")
        lines.append(f"| {key[0]} | {key[1]} | " + " | ".join(cells) + " |")
    differences = [
        r["comparison_vs_10_lakh"]["deltas_pp"]
        for r in results
        if "comparison_vs_10_lakh" in r
    ]
    lines += [
        "",
        "Largest absolute movement across all three cost settings was "
        + ", ".join(
            f"{max(abs(d[k]) for d in differences):.2f} pp for {label}"
            for k, label in zip(
                practical_gates.METRICS, ("CAGR", "win rate", "drawdown"), strict=True
            )
        )
        + ".",
        "",
        "V3 and V4 use prior NAV risk and position percentages with cash reserved at the buy limit. Rotation holds one quarter of capital in each sleeve and uses proportional target weights. Fees scale with notional. Whole-share rounding in quantity, reservations and cash availability can change holdings, which can then alter later portfolio choices. The stock price, turnover, sector limits and price gap rules are the same at both balances. The simulation assumes available auction liquidity for the modeled quantity and omits capacity, price impact and fixed or tiered brokerage. The percentage sensitivity here therefore does not measure real execution at either account size.",
        "",
        "The [full results](capital_sensitivity.json) include total percent profit, rupee profit, trade counts, exposure, fees, turnover and every matched difference. [Universe and data limitations](UNIVERSE_REPORT.md).",
        "",
        "Reproduce with the existing command `portfolio_research.py <retained-data-root> --capital-sensitivity` in the project environment.",
    ]
    (study.HERE / "CAPITAL_SENSITIVITY.md").write_text("\n".join(lines) + "\n")


def notice_terms(row, nse):
    text = str(row.get("subject") or "").strip()
    lower = text.casefold()
    share_words = ("split", "sub-division", "subdivision", "bonus", "consolidation")
    material_words = (
        "demerger",
        "merger",
        "amalgamation",
        "scheme",
        "right",
        "distribution",
        "reduction",
        "spin-off",
        "delisting",
    )
    if any(word in lower for word in share_words):
        if any(word in lower for word in material_words) or (
            nse._BONUS.search(text) and nse._SPLIT.search(text)
        ):
            return "other_entitlement", None
        try:
            factor = nse._event_factor(text)
        except nse.DailyProviderError:
            return "other_entitlement", None
        if factor is None or factor <= 0:
            return "other_entitlement", None
        multiplier = (1 / Fraction(factor)).limit_denominator(1000000)
        if (
            multiplier.denominator != 1
            or abs(float(multiplier) * float(factor) - 1) > 1e-12
            or multiplier <= 1
        ):
            return "other_entitlement", None
        return "verified_share_candidate", int(multiplier)
    if any(word in lower for word in material_words):
        return "other_entitlement", None
    if "dividend" in lower or "divdend" in lower or "dividned" in lower:
        return "dividend", None
    return None, None


def match_retained_actions(root, symbols, prices, sessions, *, retained_before=None):  # noqa: C901 - explicit notice admission rules
    from legacy_asof_provider import LegacyAsOfProvider, nse  # noqa: PLC0415

    provider = LegacyAsOfProvider(storage_root=root, as_of=study.END)
    by_isin = {row[0]: symbol for symbol, row in symbols.items()}
    session_set = set(sessions)
    previous = dict(zip(sessions[1:], sessions[:-1], strict=True))
    admitted, unresolved, sources = defaultdict(dict), defaultdict(dict), {}
    audit = []
    for year in range(sessions[0].year, study.END.year + 1):
        revisions = (
            provider.retained_action_notices(year, retained_before=retained_before)
            if retained_before is not None
            else provider.retained_action_notices(year)
        )
        sources[str(year)] = sorted(revisions)
        seen = defaultdict(set)
        for digest, rows in revisions.items():
            for row in rows:
                if row.get("series") not in {"EQ", "BE"}:
                    continue
                source_isin = str(row.get("isin") or "")
                source_symbol = str(row.get("symbol") or "")
                symbol = by_isin.get(source_isin) or (
                    source_symbol if source_symbol in symbols else None
                )
                if symbol is None:
                    continue
                category, multiplier = notice_terms(row, nse)
                if category is None:
                    continue
                try:
                    day = nse._parse_session_date(
                        row.get("exDate"), ("%d-%b-%Y", "%d-%m-%Y")
                    )
                except ValueError:
                    audit.append(
                        {
                            "symbol": symbol,
                            "date": None,
                            "status": "unparsed_ex_date",
                            "subject": str(row.get("subject")),
                        }
                    )
                    continue
                if day <= study.END and day.year == year:
                    seen[day, symbol, source_isin, category, multiplier].add(digest)
        candidates = defaultdict(list)
        for (day, symbol, isin, category, multiplier), hashes in seen.items():
            candidates[day, symbol].append((isin, category, multiplier, hashes))
        for (day, symbol), records in candidates.items():
            share_terms = [record for record in records if record[1] != "dividend"]
            if share_terms:
                isin, category, multiplier, hashes = share_terms[0]
                valid = (
                    len(share_terms) == 1
                    and category == "verified_share_candidate"
                    and hashes == set(revisions)
                    and isin == symbols[symbol][0]
                    and day in session_set
                    and day in prices.get(isin, {})
                    and previous.get(day) in prices.get(isin, {})
                )
                if valid:
                    admitted[day][symbol] = multiplier
                elif day in session_set:
                    unresolved[day][symbol] = "other_entitlement"
                audit.append(
                    {
                        "date": str(day),
                        "symbol": symbol,
                        "status": "admitted" if valid else "unresolved",
                        "notices": [
                            {
                                "category": r[1],
                                "isin": r[0],
                                "multiplier": r[2],
                                "hashes": sorted(r[3]),
                            }
                            for r in share_terms
                        ],
                    }
                )
            if (
                any(record[1] == "dividend" for record in records)
                and day in session_set
            ):
                unresolved[day].setdefault(symbol, "dividend")
    return admitted, unresolved, sources, audit


def causal_feature_panel(panel, actions, *, compute_cross=True):
    """Build forward-normalized indicators without back-adjusting earlier days."""
    raw, cross, industries, members, days = panel
    data = {}
    for symbol, series in raw.items():
        scale = 1
        bars = []
        for bar in series.bars:
            scale *= actions.get(bar.session, {}).get(symbol, 1)
            bars.append(
                study.w.DailyBar(
                    bar.session,
                    bar.open * scale,
                    bar.high * scale,
                    bar.low * scale,
                    bar.close * scale,
                    round(bar.volume / scale),
                )
            )
        data[symbol] = study.w.prepare_symbol_series(bars)
    if compute_cross:
        cross = study.w.compute_daily_cross_section(data)
    return data, cross, industries, members, days


def breadth_replay(panel, bps, actions=None, report_cross=None, stress_notices=None):
    feature_panel = (
        causal_feature_panel(panel, actions) if actions is not None else panel
    )
    orders = {
        i: rotation.targets(
            feature_panel, i, raw_series=panel[0] if actions is not None else None
        )
        for i in range(0, len(panel[-1]), 5)
    }
    fills = []
    curve = run_rotation(
        panel, orders, "breadth", bps, fills, [], share_actions=actions
    )
    result, _ = summarize(
        panel, curve, fills, bps, report_cross or panel[1], share_actions=actions
    )
    if stress_notices is not None:
        result["unresolved_event_price_stress"] = action_stress(
            panel, curve, fills, actions, stress_notices
        )
    return result, fills


def action_stress(  # noqa: C901 - chronological residual event diagnostics
    panel, curve, fills, actions, notices, dividend_amounts=None, *, held_only=False
):  # noqa: C901 - chronological entitlement and price stress
    """Keep fills fixed and remove only the observed material-event price move."""
    data, _, _, _, days = panel
    quantities = defaultdict(float)
    by_day = defaultdict(list)
    for fill in fills:
        by_day[fill[0]].append(fill)
    stress = [curve[0]]
    audited = []
    dividends_held = 0
    share_events, dividend_events = [], []
    for index, day in enumerate(days):
        factors = actions.get(day, {})
        previous = {symbol: quantities[symbol] for symbol in notices.get(day, {})}
        for symbol, multiplier in factors.items():
            held = quantities[symbol]
            if held:
                share_events.append(
                    {
                        "day": str(day),
                        "symbol": symbol,
                        "prior_qty": held,
                        "new_qty": held * multiplier,
                    }
                )
            quantities[symbol] *= multiplier
        adjustments = {}
        for symbol, kind in notices.get(day, {}).items():
            if symbol not in data:
                continue
            series = data[symbol]
            i = series.date_to_idx.get(day)
            if not i:
                continue
            close = series.bars[i].close
            fills_for_symbol = [f for f in by_day[day] if f[2] == symbol]
            if kind == "dividend":
                if previous[symbol]:
                    dividends_held += 1
                    amount = (dividend_amounts or {}).get((day, symbol))
                    dividend_events.append(
                        {
                            "day": str(day),
                            "symbol": symbol,
                            "prior_qty": previous[symbol],
                            "indicated_gross_inr": float(amount * int(previous[symbol]))
                            if amount is not None
                            else None,
                        }
                    )
                continue
            contribution = (
                quantities[symbol] * close - previous[symbol] * series.bars[i - 1].close
            )
            contribution += sum(
                (q if side == "BUY" else -q) * (close - price)
                for _, _, _, side, q, price, _, _ in fills_for_symbol
            )
            if held_only:
                # An ex-date buyer's subsequent price move does not belong to
                # the opening holder's entitlement exposure. Covered old units
                # stop accruing price changes at their actual sale prices.
                held_units = previous[symbol]
                if not held_units:
                    continue
                if factors.get(symbol, 1) != 1:
                    raise ValueError(
                        "overlapping share action and unresolved notice needs separate attribution"
                    )
                remaining = held_units
                realized = 0.0
                phase_order = {"OPEN": 0, "INTRADAY": 1}
                for f in sorted(fills_for_symbol, key=lambda f: phase_order[f[1]]):
                    if f[3] == "SELL":
                        old = min(f[4], remaining)
                        realized += old * f[5]
                        remaining -= old
                contribution = (
                    remaining * close + realized - held_units * series.bars[i - 1].close
                )
            if previous[symbol] or (fills_for_symbol and not held_only):
                adjustments[symbol] = contribution
                audited.append(
                    {
                        "day": str(day),
                        "symbol": symbol,
                        "removed_price_move_inr": contribution,
                        "prior_qty": previous[symbol],
                        "prior_market_value_inr": previous[symbol]
                        * series.bars[i - 1].close,
                    }
                )
        for _, _, symbol, side, quantity, _, _, _ in by_day[day]:
            quantities[symbol] += quantity if side == "BUY" else -quantity
        stress.append(
            stress[-1] * (curve[index + 1] - sum(adjustments.values())) / curve[index]
        )
    return {
        "modeled_with_material_event_price_moves_removed": rotation.summary(
            stress, (study.END - study.START).days + 1
        ),
        "affected_material_symbol_days": len(audited),
        "dividend_symbol_days_held_before_open": dividends_held,
        "events": audited,
        "share_events_held": share_events,
        "dividend_events_held": dividend_events,
        "indicated_dividend_gross_inr": sum(
            row["indicated_gross_inr"] or 0 for row in dividend_events
        ),
        "dividend_credits_booked_inr": 0.0,
    }


def match_symbol_sessions(raw, adjusted, market_sessions):
    """Compare both price bases only where the same instrument-days are present."""
    left, right, differences = {}, {}, []
    for name, raw_history in raw.items():
        adjusted_history = adjusted[name]
        first = max(raw_history.bars[0].session, adjusted_history.bars[0].session)
        dates = {day for day in market_sessions if day >= first}
        common = (
            set(raw_history.date_to_idx) & set(adjusted_history.date_to_idx) & dates
        )
        if dates != common or len(common) < 241:
            differences.append(
                {
                    "symbol": name,
                    "status": "excluded",
                    "missing_sessions": len(dates - common),
                }
            )
            continue
        if (
            first != raw_history.bars[0].session
            or first != adjusted_history.bars[0].session
        ):
            differences.append(
                {
                    "symbol": name,
                    "status": "trimmed_to_common_first_bar",
                    "first": str(first),
                }
            )
        left[name] = study.w.prepare_symbol_series(
            [b for b in raw_history.bars if b.session in common]
        )
        right[name] = study.w.prepare_symbol_series(
            [b for b in adjusted_history.bars if b.session in common]
        )
    return left, right, differences


def reconcile_breadth(root):  # noqa: C901 - fixed research matrix
    source = json.loads((study.HERE / "universe_sources.json").read_text())
    specs = (
        ("nifty200", "nifty-universe-v3.json", 200),
        ("nifty500", "nifty100-nifty500.json", 501),
    )
    snapshots = {
        label: snapshot(root, label, path, count) for label, path, count in specs
    }
    for label, (_, meta) in snapshots.items():
        if meta != source["snapshots"][label]:
            raise ValueError("snapshot changed since the paired universe run")
    # Preserve warm-up and the exact scored session grid from the paired run.
    sessions = [date.fromisoformat(value) for value in source["archive_digests"]]
    wanted = {str(day) for day in sessions if day >= study.START}
    prices, accepted, rejected = archived_prices(
        root,
        {row[0] for symbols, _ in snapshots.values() for row in symbols.values()},
        wanted,
    )
    if (
        rejected
        or {str(d): h for d, h in accepted.items()} != source["archive_digests"]
    ):
        raise ValueError("raw archive revision differs from paired run")
    adjusted = study.load(root)
    static = SimpleNamespace(snapshot_for=lambda day: None)
    results, evidence = [], {}
    all_fills = []
    for label, (symbols, _) in snapshots.items():
        panel, _ = build_panel(symbols, prices, sessions)
        acts, unresolved, hashes, event_audit = match_retained_actions(
            root, symbols, prices, sessions
        )
        branches = {
            "raw_reference": (panel, None),
            "raw_with_verified_share_actions": (panel, acts),
        }
        pair_differences = []
        if label == "nifty200":
            data, _, _, _, days = adjusted
            align = set(sessions)
            trimmed = {
                name: study.w.prepare_symbol_series(
                    [bar for bar in series.bars if bar.session in align]
                )
                for name, series in data.items()
            }
            common = {name: trimmed[name] for name in panel[0] if name in trimmed}
            if set(common) != set(panel[0]) or days != panel[-1]:
                raise ValueError(
                    "adjusted/raw comparison is not on the same symbols and scored dates"
                )
            paired_industries = {
                name: symbols[name][1] for name in trimmed if name in symbols
            }
            if set(paired_industries) != set(trimmed):
                raise ValueError(
                    "official snapshots do not describe the adjusted cohort"
                )
            paired_raw, paired_adjusted, pair_differences = match_symbol_sessions(
                panel[0], common, sessions
            )
            for branch, paired in (
                ("raw_identical_symbol_sessions", paired_raw),
                ("adjusted_identical_symbol_sessions", paired_adjusted),
            ):
                branches[branch] = (
                    (
                        paired,
                        study.w.compute_daily_cross_section(paired),
                        paired_industries,
                        static,
                        days,
                    ),
                    None,
                )
            branches.update(
                {
                    "adjusted_reference": (adjusted, None),
                    "adjusted_aligned_static_all": (
                        (
                            trimmed,
                            study.w.compute_daily_cross_section(trimmed),
                            paired_industries,
                            static,
                            days,
                        ),
                        None,
                    ),
                    "adjusted_aligned_static_matched": (
                        (
                            common,
                            study.w.compute_daily_cross_section(common),
                            paired_industries,
                            static,
                            days,
                        ),
                        None,
                    ),
                }
            )
        evidence[label] = {
            "revisions_by_year": hashes,
            "admitted": sum(map(len, acts.values())),
            "paired_symbol_session_differences": pair_differences,
            "notices": event_audit,
            "missing_years": [year for year, digests in hashes.items() if not digests],
        }
        for branch, (branch_panel, actions) in branches.items():
            print(label, branch, flush=True)
            for bps in (25, 50, 100):
                result, fills = breadth_replay(
                    branch_panel,
                    bps,
                    actions,
                    stress_notices=unresolved if actions is not None else None,
                )
                results.append(
                    dict(
                        universe=label,
                        branch=branch,
                        bps=bps,
                        names=len(branch_panel[0]),
                        **result,
                    )
                )
                if actions is not None:
                    all_fills.extend(
                        dict(
                            zip(
                                (
                                    "universe",
                                    "bps",
                                    "day",
                                    "phase",
                                    "symbol",
                                    "side",
                                    "qty",
                                    "raw_open",
                                    "fee",
                                    "sleeve",
                                ),
                                (label, bps, *fill),
                                strict=True,
                            )
                        )
                        for fill in fills
                    )
    study.write_csv(study.HERE / "breadth_reconciliation_raw_fills.csv", all_fills)
    (study.HERE / "breadth_reconciliation.json").write_text(
        json.dumps(
            {
                "status": "retrospective_partial_action_coverage",
                "adjusted_sha256": study.META["sha256"],
                "raw_manifest_sha256": hashlib.sha256(
                    (study.HERE / "universe_sources.json").read_bytes()
                ).hexdigest(),
                "action_evidence": evidence,
                "results": results,
            },
            indent=2,
        )
        + "\n"
    )


_RUPEES_PER_SHARE = re.compile(
    r"\b(?:rs|re)\.?\s*([0-9]+(?:\.[0-9]+)?)\s*(?:/[-–]?\s*)?per\s+(?:equity\s+)?share\b",
    re.IGNORECASE,
)
ACTION_MATRIX_MODELS = (*PROFILES, "fast", "defensive", "breadth", "breadth_buffer")


def indicated_dividends(provider, symbols, sources, notices):  # noqa: C901 - conservative evidence checks
    """Require identity, record date, amount and agreement for an unbooked estimate."""
    by_isin = {row[0]: symbol for symbol, row in symbols.items()}
    accepted = {}
    for year, hashes in sources.items():
        revisions = provider.retained_action_notices(int(year))
        if set(revisions) != set(hashes):
            raise ValueError("action revisions changed during replay")
        observations = defaultdict(lambda: defaultdict(list))
        for digest, records in revisions.items():
            for row in records:
                symbol = by_isin.get(row.get("isin"))
                if symbol is None or row.get("series") not in {"EQ", "BE"}:
                    continue
                terms = str(row.get("subject") or "")
                lower = terms.casefold()
                if "dividend" not in lower:
                    continue
                try:
                    day = datetime.strptime(str(row.get("exDate")), "%d-%b-%Y").date()
                except ValueError:
                    continue
                if notices.get(day, {}).get(symbol) != "dividend":
                    continue
                amounts = _RUPEES_PER_SHARE.findall(terms)
                try:
                    record_date = datetime.strptime(
                        str(row.get("recDate")), "%d-%b-%Y"
                    ).date()
                except ValueError:
                    record_date = None
                value = None
                if (
                    len(amounts) == 1
                    and record_date is not None
                    and record_date >= day
                    and not any(
                        word in lower
                        for word in (
                            "cancel",
                            "withdraw",
                            "%",
                            "special and",
                            "per adr",
                            "bonus",
                            "split",
                        )
                    )
                ):
                    value = Decimal(amounts[0]), record_date
                observations[day, symbol][digest].append(value)
        for key, observed in observations.items():
            if set(observed) != set(hashes) or any(
                len(values) != 1 for values in observed.values()
            ):
                continue
            values = {value[0] for value in observed.values()}
            if len(values) == 1 and None not in values:
                amount, _ = values.pop()
                if amount > 0:
                    accepted[key] = amount
    return accepted


def matrix_inputs(  # noqa: C901 - separately admitted extensions of the pinned archive
    root,
    *,
    extra_isins=(),
    noticed_symbols=None,
    observations=None,
    append_session=None,
    restored_receipt=None,
    verified_forward=None,
    warmup_archives=None,
):
    previous = json.loads((study.HERE / "universe_sources.json").read_text())
    snapshots = {
        label: snapshot(root, label, filename, count)
        for label, filename, count in (
            ("nifty200", "nifty-universe-v3.json", 200),
            ("nifty500", "nifty100-nifty500.json", 501),
        )
    }
    if {label: meta for label, (_, meta) in snapshots.items()} != previous["snapshots"]:
        raise ValueError("constituent snapshot differs from original paired run")
    sessions = [date.fromisoformat(value) for value in previous["archive_digests"]]
    if restored_receipt is not None:
        restored = date.fromisoformat(restored_receipt["candidate_session"])
        if (
            append_session is not None
            or restored in sessions
            or not min(sessions) < restored < max(sessions)
        ):
            raise ValueError(
                "restoration must add exactly one interior session to the frozen archive"
            )
        sessions = sorted([*sessions, restored])
        previous["archive_digests"][str(restored)] = restored_receipt[
            "candidate_bhavcopy_sha256"
        ]
    if append_session is not None:
        if append_session <= max(sessions):
            raise ValueError("appended session must follow the frozen archive")
        parsed = NseBhavcopyProvider(storage_root=root)._read_cached_session(
            append_session
        )
        if parsed is None or not parsed.rows:
            raise ValueError("missing verified Bhavcopy for appended session")
        sessions.append(append_session)
        previous["archive_digests"][str(append_session)] = parsed.sha256
    if verified_forward:
        if append_session is not None or min(verified_forward) <= max(sessions):
            raise ValueError("paper extension must follow the verified historical grid")
        sessions.extend(sorted(verified_forward))
        previous["archive_digests"].update(
            {str(day): row["bhavcopy_sha256"] for day, row in verified_forward.items()}
        )
    if warmup_archives:
        if max(warmup_archives) >= str(min(sessions)):
            raise ValueError("added warm-up archives must precede the pinned calendar")
        sessions = sorted([*sessions, *map(date.fromisoformat, warmup_archives)])
        previous["archive_digests"].update(warmup_archives)
    prices, accepted, rejected = archived_prices(
        root,
        {v[0] for symbols, _ in snapshots.values() for v in symbols.values()}
        | set(extra_isins),
        {str(d) for d in sessions if d >= study.START} | set(warmup_archives or ()),
        noticed_symbols=noticed_symbols,
        observations=observations,
    )
    if (
        rejected
        or {str(d): sha for d, sha in accepted.items()} != previous["archive_digests"]
    ):
        raise ValueError("raw price archive differs from original paired run")
    return snapshots, prices, sessions


def matrix_decisions(panel, actions, *, cupid_cutoff=False, dated_membership=False):
    featured = (
        panel
        if actions is None
        else causal_feature_panel(panel, actions, compute_cross=not dated_membership)
    )
    if cupid_cutoff:
        featured = cupid_membership_sensitivity(featured)
    if dated_membership:
        featured = membership_cross_section(featured)
    days, raw = featured[-1], panel[0]
    ranks = matrix_rankings(panel, featured, actions)
    orders = {
        i: rotation.targets(featured, i, raw_series=None if actions is None else raw)
        for i in range(0, len(days), 5)
    }
    return featured, ranks, orders


def matrix_rankings(panel, featured, actions):
    data, cross, _, _, _ = featured
    raw = panel[0]
    raw_safety = study.w._MIN_PRICE_INR
    ranks = {}
    for index, day in enumerate(cross[0]):
        if not study.START <= day <= study.END:
            continue
        members = (
            data
            if actions is None
            else [
                name
                for name, series in (
                    (name, raw[name]) for name in study.cohort(raw, panel[3], day)
                )
                if day in series.date_to_idx
                and series.bars[series.date_to_idx[day]].close >= raw_safety
            ]
        )
        ranks[day] = shared.rankings(data, cross, index, members, profiles=PROFILES)
    return ranks


def matrix_account(
    panel,
    featured,
    ranks,
    orders,
    model,
    bps,
    capital,
    actions,
    locked_symbols=None,
    *,
    entry_blocked=None,
    gap_marks=None,
    announced_exits=None,
    liquidity=None,
    fill_reasons=None,
    rebalance_weights=None,
    pullback_events=None,
    downside_events=None,
    reserve_by_rank=False,
    allocation_events=None,
    whole_shares=False,
    terminal_state=None,
    followup=None,
    position_transfers=None,
    review_interval=None,
    bonus_trade_restrictions=None,
    selection_events=None,
    review_schedule=None,
    daily_entry_audit=None,
    daily_issuer_audit=None,
    issuer_cap_audit=None,
    review_delay_audit=None,
    delivery_execution=None,
    delivery_capacity_v2=False,
):
    data, cross, industries, _, _ = panel
    fills = delivery_execution.fills if delivery_execution is not None else []
    if delivery_capacity_v2 and delivery_execution is None:
        raise ValueError("delivery capacity v2 requires delivery fee accounting")
    if delivery_execution is not None and (fills or model in PROFILES):
        raise ValueError("delivery replay requires an empty research fill ledger")
    if model in PROFILES:
        curve, *_ = precommitted_controls.replay(
            data,
            cross[0],
            ranks,
            industries,
            model,
            study.START,
            study.END,
            bps,
            capital=capital,
            fills=fills,
            share_actions=actions,
            feature_data=featured[0] if actions is not None else None,
            locked_symbols=locked_symbols,
            entry_blocked=entry_blocked,
            gap_marks=gap_marks,
            announced_exits=announced_exits,
            liquidity=liquidity,
            position_transfers=position_transfers,
            bonus_trade_restrictions=bonus_trade_restrictions,
        )
    else:
        curve = run_rotation(
            panel,
            orders,
            model,
            bps,
            fills,
            [],
            capital=capital,
            share_actions=actions,
            locked_symbols=locked_symbols,
            entry_blocked=entry_blocked,
            gap_marks=gap_marks,
            announced_exits=announced_exits,
            liquidity=liquidity,
            fill_reasons=fill_reasons,
            rebalance_weights=rebalance_weights,
            pullback_events=pullback_events,
            downside_features=featured[0] if downside_events is not None else None,
            downside_events=downside_events,
            reserve_by_rank=reserve_by_rank,
            allocation_events=allocation_events,
            whole_shares=whole_shares,
            terminal_state=terminal_state,
            followup=followup,
            position_transfers=position_transfers,
            review_interval=review_interval,
            bonus_trade_restrictions=bonus_trade_restrictions,
            selection_events=selection_events,
            review_schedule=review_schedule,
            daily_entry_audit=daily_entry_audit,
            daily_issuer_audit=daily_issuer_audit,
            issuer_cap_audit=issuer_cap_audit,
            review_delay_audit=review_delay_audit,
            delivery_execution=delivery_execution,
            delivery_capacity_v2=delivery_capacity_v2,
        )
    for day, phase, symbol, side, _, price, _, _ in fills:
        series = data[symbol]
        bar = series.bars[series.date_to_idx[day]]
        if (
            symbol in (actions or {}).get(day, {})
            or symbol in (locked_symbols or {}).get(day, ())
            or (side == "BUY" and symbol in (entry_blocked or {}).get(day, ()))
            or (phase == "OPEN" and abs(price - bar.open) > 1e-8)
            or not bar.low - 1e-8 <= price <= bar.high + 1e-8
        ):
            raise ValueError(
                f"fill inconsistent with raw session or action: {symbol} {day}"
            )
    return curve, fills


def run_action_matrix(root):  # noqa: C901 - fixed research matrix
    from legacy_asof_provider import LegacyAsOfProvider  # noqa: PLC0415

    snapshots, prices, sessions = matrix_inputs(root)
    provider = LegacyAsOfProvider(storage_root=root)
    study_path = study.HERE
    panels = {}
    evidence = {}
    for label, (symbols, _) in snapshots.items():
        panels[label], coverage = build_panel(symbols, prices, sessions)
        actions, notices, revisions, audit = match_retained_actions(
            root, symbols, prices, sessions
        )
        amounts = indicated_dividends(provider, symbols, revisions, notices)
        evidence[label] = (
            actions,
            notices,
            amounts,
            {"coverage": coverage, "revisions": revisions, "audit": audit},
        )
    results, month_rows = [], []
    raw_fills = study_path / "action_matrix_fills.csv"
    with raw_fills.open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(
            (
                "universe",
                "variant",
                "model",
                "capital",
                "bps",
                "day",
                "phase",
                "symbol",
                "side",
                "qty",
                "price",
                "fee",
                "sleeve",
            )
        )
        for label, panel in panels.items():
            checked_actions, notices, amounts, _ = evidence[label]
            for variant, actions in (
                ("raw_control", None),
                ("verified_actions", checked_actions),
            ):
                print(f"{label} {variant} decisions", flush=True)
                featured, ranks, orders = matrix_decisions(panel, actions)
                for model in ACTION_MATRIX_MODELS:
                    for capital in (1_000_000, 2_500_000):
                        for bps in (25, 50, 100):
                            curve, fills = matrix_account(
                                panel,
                                featured,
                                ranks,
                                orders,
                                model,
                                bps,
                                capital,
                                actions,
                            )
                            result, months = summarize(
                                panel,
                                curve,
                                fills,
                                bps,
                                panels["nifty500"][1],
                                share_actions=actions,
                            )
                            key = {
                                "universe": label,
                                "variant": variant,
                                "model": model,
                                "capital": capital,
                                "bps": bps,
                            }
                            result.update(key, ending_equity=curve[-1])
                            if actions is not None:
                                result["entitlements"] = action_stress(
                                    panel, curve, fills, actions, notices, amounts
                                )
                            results.append(result)
                            writer.writerows(
                                (label, variant, model, capital, bps, *fill)
                                for fill in fills
                            )
                            if actions is not None:
                                previous = curve[0]
                                for month, rows in months.items():
                                    nav = rows[-1]["nav"]
                                    month_rows.append(
                                        dict(
                                            **key,
                                            month=month,
                                            net_return_pct=100 * (nav / previous - 1),
                                            **utilization.summarize(rows),
                                        )
                                    )
                                    previous = nav
                    print(f"{label} {variant} {model} complete", flush=True)
    study.write_csv(study_path / "action_matrix_monthly.csv", month_rows)
    sources = (
        __file__,
        precommitted.__file__,
        precommitted_controls.__file__,
        rotation.__file__,
        round_trips.__file__,
        utilization.__file__,
        study_path / "legacy_asof_provider.py",
    )
    audit = {
        "raw_manifest_sha256": hashlib.sha256(
            (study_path / "universe_sources.json").read_bytes()
        ).hexdigest(),
        "source_sha256": {
            Path(path).name: hashlib.sha256(Path(path).read_bytes()).hexdigest()
            for path in sources
        },
        "fills_sha256": hashlib.sha256(raw_fills.read_bytes()).hexdigest(),
        "evidence": {
            label: {**parts[3], "qualified_unbooked_dividend_amounts": len(parts[2])}
            for label, parts in evidence.items()
        },
        "results": results,
    }
    (study_path / "action_matrix.json").write_text(json.dumps(audit, indent=2) + "\n")


GAP_FAMILIES = ("fast", "breadth", "defensive")
GAP_VARIANTS = (
    "reference",
    "persistent_leadership",
    "one_per_industry",
    "peak_close_exit",
)


def worst_drawdown_indexes(curve):
    peak = start = trough = 0
    worst = 0.0
    for i, nav in enumerate(curve):
        if nav >= curve[peak]:
            peak = i
        elif nav / curve[peak] - 1 < worst:
            worst = nav / curve[peak] - 1
            start, trough = peak, i
    return start, trough


def marked_loss_attribution(  # noqa: C901 - independently reconcile marked P&L
    panel,
    curve,
    fills,
    actions,
    bps,
    *,
    gap_marks=None,
    segments=(),
):
    raw, _, industries, _, days = panel
    westart, weend = worst_drawdown_indexes(curve)
    fee_rate = bps / 20000
    byday = defaultdict(list)
    for row in fills:
        byday[row[0]].append(row)
    previous = {}
    quantities = defaultdict(int)
    by_name = defaultdict(float)
    drawdown = defaultdict(float)
    intervals = [defaultdict(float) for _ in segments]
    exposure = defaultdict(float)
    peak_exposure = defaultdict(float)
    rebalance_count = 0
    for index, day in enumerate(days):
        for symbol, factor in actions.get(day, {}).items():
            if symbol in quantities:
                quantities[symbol] *= factor
        cash_change = defaultdict(float)
        for _, _, symbol, side, qty, price, fee, _ in byday[day]:
            delta = qty if side == "BUY" else -qty
            quantities[symbol] += delta
            cash_change[symbol] -= delta * price + fee
            if quantities[symbol] == 0:
                del quantities[symbol]
        marks = {
            s: q
            * (
                raw[s].bars[raw[s].date_to_idx[day]].close
                if day in raw[s].date_to_idx
                else (gap_marks or {})[day][s]
            )
            for s, q in quantities.items()
        }
        session = {
            s: (marks.get(s, 0.0) - previous.get(s, 0.0)) * (1 - fee_rate)
            + cash_change[s]
            for s in previous.keys() | marks.keys() | cash_change.keys()
        }
        if abs(sum(session.values()) - (curve[index + 1] - curve[index])) > 0.01:
            raise ValueError("issuer contribution does not reconcile to daily NAV")
        today = defaultdict(float)
        for symbol, pnl in session.items():
            by_name[symbol] += pnl
            if westart < index + 1 <= weend:
                drawdown[symbol] += pnl
            for by_segment, (start, end) in zip(intervals, segments, strict=True):
                if start < index + 1 <= end:
                    by_segment[symbol] += pnl
        for symbol, value in marks.items():
            today[industries[symbol]] += value / curve[index + 1]
        for sector, weight in today.items():
            exposure[sector] += weight
            peak_exposure[sector] = max(peak_exposure[sector], weight)
        previous = marks
        rebalance_count += bool(byday[day])
    sectors = defaultdict(float)
    sector_drawdown = defaultdict(float)
    for symbol, pnl in by_name.items():
        sectors[industries[symbol]] += pnl
    for symbol, pnl in drawdown.items():
        sector_drawdown[industries[symbol]] += pnl
    return {
        **(
            {"interval_pnl_inr": [dict(values) for values in intervals]}
            if segments
            else {}
        ),
        "nav_change_inr": curve[-1] - curve[0],
        "symbol_net_pnl_inr": dict(by_name),
        "industry_net_pnl_inr": dict(sectors),
        "industry_mean_exposure_pct": {
            name: 100 * v / len(days) for name, v in exposure.items()
        },
        "industry_peak_exposure_pct": {
            name: 100 * v for name, v in peak_exposure.items()
        },
        "drawdown_peak": str(days[westart - 1]) if westart else "initial_cash",
        "drawdown_trough": str(days[weend - 1]) if weend else "initial_cash",
        "drawdown_change_inr": curve[weend] - curve[westart],
        "drawdown_symbol_pnl_inr": dict(drawdown),
        "drawdown_industry_pnl_inr": dict(sector_drawdown),
        "sessions_with_fills": rebalance_count,
    }


def drawdown_vintages(  # noqa: C901 - sleeve-level units, verified custody and cash reconciliation
    panel, curve, fills, actions, transfers, marks, verified_marks, bps
):
    """Mark peak inventory and later buys separately, using FIFO within each sleeve."""
    data, _, industries, _, days = panel
    peak, trough = worst_drawdown_indexes(curve)
    fee_rate = bps / 20000
    transitions = {
        old: new for changes in transfers.values() for old, new in changes.items()
    }

    def issuer(symbol):
        while symbol in transitions:
            symbol = transitions[symbol]
        return symbol

    books = defaultdict(dict)
    byday = defaultdict(list)
    for fill in fills:
        byday[fill[0]].append(fill)
    previous, prior_sleeves, peak_values, peak_sleeves = {}, {}, {}, {}
    flows = defaultdict(Counter)
    overlap_pnl = Counter()
    duplicate_fills, corporate_actions, be_marks = [], [], []
    for i, day in enumerate(days[:trough], start=1):
        today = defaultdict(Counter)
        for sleeve, book in books.items():
            for symbol, multiplier in actions.get(day, {}).items():
                if symbol in book:
                    book[symbol] = [quantity * multiplier for quantity in book[symbol]]
                    if i > peak:
                        corporate_actions.append(
                            (str(day), sleeve, symbol, "ratio", multiplier)
                        )
        for _, _, symbol, side, qty, price, fee, sleeve in byday[day]:
            company = issuer(symbol)
            book = books[sleeve]
            position = book.setdefault(symbol, [0.0, 0.0])
            if side == "BUY":
                vintage = int(i > peak)
                position[vintage] += qty
                today[company, vintage]["cash_before_fees"] -= qty * price
                today[company, vintage]["fill_fees"] += fee
                competing = prior_sleeves.get(company, set()) - {sleeve}
                if vintage and competing:
                    duplicate_fills.append(
                        (str(day), company, sleeve, len(competing), qty * price, fee)
                    )
            else:
                old = min(qty, position[0])
                for vintage, sold in enumerate((old, qty - old)):
                    position[vintage] -= sold
                    today[company, vintage]["cash_before_fees"] += sold * price
                    today[company, vintage]["fill_fees"] += fee * sold / qty
                    if position[vintage] < -1e-7:
                        raise ValueError(
                            f"drawdown sleeve quantity is negative for {symbol} on {day}"
                        )
                if sum(position) <= 1e-7:
                    del book[symbol]
        for sleeve, book in books.items():
            for old, new in transfers.get(day, {}).items():
                if i > peak and old in book:
                    corporate_actions.append((str(day), sleeve, old, "custody", new))
                precommitted.transfer_position(book, old, new)
        current, sleeves = Counter(), defaultdict(set)
        for sleeve, book in books.items():
            for symbol, quantities in book.items():
                company = issuer(symbol)
                series = data[symbol]
                idx = series.date_to_idx.get(day)
                close = (
                    series.bars[idx].close if idx is not None else marks[day][symbol]
                )
                if i > peak and symbol in verified_marks.get(day, {}):
                    be_marks.append((str(day), sleeve, symbol))
                for vintage, qty in enumerate(quantities):
                    if qty > 1e-7:
                        current[company, vintage] += qty * close
                        sleeves[company].add(sleeve)
        if i == peak:
            peak_values, peak_sleeves = current.copy(), dict(sleeves)
        if i > peak:
            for key in previous.keys() | current.keys() | today.keys():
                change = current.get(key, 0.0) - previous.get(key, 0.0)
                today[key]["gross_marks_change"] = change
                today[key]["liquidation_reserve_change"] = -change * fee_rate
                flows[key].update(today[key])
                pnl = drawdown_components(today[key])["net_pnl_inr"]
                repeated = len(prior_sleeves.get(key[0], ())) > 1
                overlap_pnl[
                    "prior_close_multiple_sleeves" if repeated else "other"
                ] += pnl
            if (
                abs(
                    sum(drawdown_components(v)["net_pnl_inr"] for v in today.values())
                    - (curve[i] - curve[i - 1])
                )
                > 0.01
            ):
                raise ValueError(f"drawdown cash and marks do not reconcile on {day}")
        previous, prior_sleeves = current, sleeves

    vintages, issuers, sectors = (
        defaultdict(Counter),
        defaultdict(Counter),
        defaultdict(Counter),
    )
    for (name, vintage), values in flows.items():
        group = (
            "held_at_peak"
            if not vintage
            else "later_buy_peak_issuer"
            if name in peak_sleeves
            else "later_buy_other_issuer"
        )
        vintages[group].update(values)
        issuers[name].update(values)
        sectors[industries[name]].update(values)
    net_change = curve[trough] - curve[peak]
    if (
        abs(
            sum(drawdown_components(v)["net_pnl_inr"] for v in vintages.values())
            - net_change
        )
        > 0.01
    ):
        raise ValueError(
            "drawdown vintage totals do not reconcile to peak-to-trough NAV"
        )
    return {
        **peak_drawdown_recovery(days, curve),
        "peak_nav_inr": curve[peak],
        "trough_nav_inr": curve[trough],
        "nav_change_inr": net_change,
        "peak_exposure": {
            name: {
                "gross_inr": peak_values[name, 0],
                "sleeves": sorted(sleeves),
                "industry": industries[name],
            }
            for name, sleeves in sorted(peak_sleeves.items())
        },
        "by_vintage": {k: drawdown_components(v) for k, v in vintages.items()},
        "by_issuer": {k: drawdown_components(v) for k, v in sorted(issuers.items())},
        "by_industry": {k: drawdown_components(v) for k, v in sorted(sectors.items())},
        "by_prior_close_sleeve_overlap_inr": dict(overlap_pnl),
        "buys_with_other_sleeve_already_holding": duplicate_fills,
        "booked_held_action_legs": corporate_actions,
        "verified_be_mark_legs": be_marks,
    }


def drawdown_components(values):
    return {
        "gross_price_and_trade_pnl_inr": values["gross_marks_change"]
        + values["cash_before_fees"],
        "paid_fill_fees_inr": values["fill_fees"],
        "liquidation_reserve_change_inr": values["liquidation_reserve_change"],
        "net_pnl_inr": values["gross_marks_change"]
        + values["cash_before_fees"]
        - values["fill_fees"]
        + values["liquidation_reserve_change"],
    }


def leadership_outcomes(panel, features, fills, actions, bps):
    """Close-to-close outcomes from executed entries, with explicit censoring."""
    raw, _, _, _, days = panel
    adjusted = features[0]
    final = days[-1]
    marks = {
        s: series.bars[series.date_to_idx[final]].close for s, series in raw.items()
    }
    account = round_trips.aggregate(
        terminal_unit_fills(fills, actions), marks, bps / 20000
    )
    opening_prices = {}
    for day, _, symbol, side, _, price, _, _ in sorted(
        fills, key=lambda row: (row[0], row[1] != "OPEN")
    ):
        if side == "BUY":
            opening_prices.setdefault((str(day), symbol), price)
    tags = {
        "mature": 0,
        "negative": 0,
        "censored": 0,
        "negative_and_realized_losses": 0,
    }
    losses_by_industry = defaultdict(float)
    for position in [*account["round_trips"], *account["open_positions"]]:
        start = date.fromisoformat(position["entry"])
        symbol = position["symbol"]
        series = adjusted[symbol]
        entry_index = series.date_to_idx[start]
        cash_bar = raw[symbol].bars[raw[symbol].date_to_idx[start]]
        if entry_index + 19 >= len(series.bars):
            tags["censored"] += 1
            continue
        buy = opening_prices[str(start), symbol] * (
            series.bars[entry_index].close / cash_bar.close
        )
        terminal = series.bars[entry_index + 19].close
        net = (terminal / buy) * (1 - bps / 20000) / (1 + bps / 20000) - 1
        tags["mature"] += 1
        if net < 0:
            tags["negative"] += 1
            if position.get("net_pnl", 0) < 0:
                tags["negative_and_realized_losses"] += 1
                industry = panel[2][symbol]
                losses_by_industry[industry] += position["net_pnl"]
    tags["realized_losses_among_failed_leadership_inr"] = dict(losses_by_industry)
    return tags


def run_performance_gap(root):  # noqa: C901 - fixed test and attribution matrix
    snapshots, prices, sessions = matrix_inputs(root)
    prior = json.loads((study.HERE / "action_matrix.json").read_text())
    lookup = {
        (r["universe"], r["model"], r["bps"]): r
        for r in prior["results"]
        if r["variant"] == "verified_actions" and r["capital"] == 1_000_000
    }
    panels, evidence = {}, {}
    for label, (symbols, _) in snapshots.items():
        panels[label], coverage = build_panel(symbols, prices, sessions)
        actions, notices, revisions, _ = match_retained_actions(
            root, symbols, prices, sessions
        )
        if (
            revisions != prior["evidence"][label]["revisions"]
            or coverage != prior["evidence"][label]["coverage"]
        ):
            raise ValueError("action or cohort evidence differs from baseline")
        evidence[label] = actions, notices
    results, attribution = [], []
    for label, panel in panels.items():
        print(label, "building frozen targets", flush=True)
        actions, notices = evidence[label]
        feature_panel = causal_feature_panel(panel, actions)
        raw = panel[0]
        options = {
            "reference": {},
            "persistent_leadership": {"persistence": True},
            "one_per_industry": {"sector_cap": 1},
        }
        options_by_review = {
            name: {
                i: rotation.targets(feature_panel, i, raw_series=raw, **params)
                for i in range(0, len(panel[-1]), 5)
            }
            for name, params in options.items()
        }
        for model in GAP_FAMILIES:
            for variant in GAP_VARIANTS:
                for bps in (25, 50, 100):
                    orders = options_by_review[
                        "reference" if variant == "peak_close_exit" else variant
                    ]
                    fills = []
                    curve = run_rotation(
                        panel,
                        orders,
                        model,
                        bps,
                        fills,
                        [],
                        share_actions=actions,
                        peak_exit_features=feature_panel[0]
                        if variant == "peak_close_exit"
                        else None,
                    )
                    row, _ = summarize(
                        panel,
                        curve,
                        fills,
                        bps,
                        panels["nifty500"][1],
                        share_actions=actions,
                    )
                    baseline = lookup[label, model, bps]
                    if variant == "reference":
                        for metric in practical_gates.METRICS:
                            if abs(row[metric] - baseline[metric]) > 1e-9:
                                raise ValueError(
                                    f"unmodified control changed: {label} {model} {bps} {metric}"
                                )
                        if bps == 25:
                            a = marked_loss_attribution(
                                panel, curve, fills, actions, bps
                            )
                            a["leadership_20_session"] = leadership_outcomes(
                                panel, feature_panel, fills, actions, bps
                            )
                            a["unbooked_entitlements"] = baseline["entitlements"]
                            attribution.append(dict(universe=label, model=model, **a))
                    row.update(
                        universe=label,
                        model=model,
                        variant=variant,
                        bps=bps,
                        band=practical_gates.return_band(row["cagr"]),
                        versus={
                            name: practical_gates.compare(row, lookup[label, name, bps])
                            for name in (model, *PROFILES)
                        },
                    )
                    results.append(row)
                print(label, model, variant, "complete", flush=True)
    evidence_files = (
        study.HERE / "action_matrix.json",
        study.HERE / "universe_sources.json",
        study.HERE / "practical_hypotheses.md",
    )
    source_paths = (
        __file__,
        precommitted.__file__,
        rotation.__file__,
        round_trips.__file__,
        utilization.__file__,
    )
    (study.HERE / "performance_gap.json").write_text(
        json.dumps(
            {
                "starting_equity_inr": 1_000_000,
                "scored_dates": len(panels["nifty200"][-1]),
                "inputs_sha256": {
                    path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                    for path in evidence_files
                },
                "source_sha256": {
                    Path(path).name: hashlib.sha256(Path(path).read_bytes()).hexdigest()
                    for path in source_paths
                },
                "attribution": attribution,
                "results": results,
            },
            indent=2,
        )
        + "\n"
    )


# Event-specific cross-references, never a general symbol-only identity join.
BONUS_IDENTITY_EVIDENCE = (
    (
        "CUPID",
        "2026-03-09",
        "INE509F01011",
        "INE509F01029",
        5,
        "2026-03-11",
        "https://nsearchives.nseindia.com/content/circulars/CML73156.pdf",
    ),
    (
        "GODFRYPHLP",
        "2025-09-16",
        "INE260B01010",
        "INE260B01028",
        3,
        "2025-09-18",
        "https://nsearchives.nseindia.com/content/circulars/CML70099.pdf",
    ),
    (
        "IEX",
        "2021-12-03",
        "INE022Q01012",
        "INE022Q01020",
        3,
        "2021-12-13",
        "https://www.bseindia.com/bseplus/AnnualReport/540750/74089540750.pdf#page=130",
    ),
    (
        "BLS",
        "2022-12-08",
        "INE153T01019",
        "INE153T01027",
        2,
        "2022-12-22",
        "https://demo.blsinternational.com/assets/pdf/shareholder-general-meetings/annual-general-meeting/39th/Annual-Report-For-FY2022-23.pdf#page=69",
    ),
    (
        "BLS",
        "2022-05-13",
        "INE153T01019",
        "INE153T01027",
        2,
        "2022-05-27",
        "https://demo.blsinternational.com/assets/pdf/shareholder-general-meetings/annual-general-meeting/39th/Annual-Report-For-FY2022-23.pdf#page=69",
    ),
)

# A distribution is a claim on a separate security, not a parent share factor.
# Fractions remain unvalued. The holding overlay never sells or reinvests a child.
DEMERGER_EVIDENCE = (
    (
        "ADANIENT",
        "INE423A01024",
        "2015-06-03",
        "2015-06-04",
        (
            ("ADANIPORTS", "INE742F01042", 14123, 10000, "2015-06-16"),
            ("ADANIPOWER", "INE814H01011", 18596, 10000, "2015-06-16"),
            ("ADANITRANS", "INE931S01010", 1, 1, "2015-07-31"),
        ),
        (
            "https://bsmedia.business-standard.com/_media/bs/data/announcements/bse/30012015/Adani_Enterprises_Ltd2_300115.pdf",
            "https://nsearchives.nseindia.com/content/circulars/CML30372.pdf",
            "https://www.business-standard.com/article/news-cm/adani-ports-sez-and-adani-power-slip-after-listing-of-fresh-shares-115061600281_1.html",
        ),
    ),
    (
        "ADANIENT",
        "INE423A01024",
        "2018-09-06",
        "2018-09-07",
        (("ADANIGAS", "INE399L01023", 1, 1, "2018-11-05"),),
        (
            "https://www.adanienterprises.com/-/media/project/enterprises/investors/corporate-governance/scheme-of-arrangement-between-ael-and-agel/demerger-cost-apportionment.pdf",
            "https://www.adani.com/newsroom/media-releases/adani-gas-ltd-gets-listed-slated-to-be-the-largest-cgd-company-in-india",
        ),
    ),
    (
        "VEDL",
        "INE205A01025",
        "2026-04-30",
        "2026-05-01",
        (
            ("VAML", "INE1CDF01017", 1, 1, "2026-06-15"),
            ("VOGL", "INE704J01044", 1, 1, "2026-06-15"),
            ("VEDPOWER", "INE694L01019", 1, 1, "2026-06-15"),
            ("VISL", "INE1CLE01013", 1, 1, "2026-06-15"),
        ),
        (
            "https://www.vedantalimited.com/uploads/shareholder-information/scheme-arrangement/VEDLSEIntimationRecordDate20April2026signed.pdf",
            "https://nsearchives.nseindia.com/content/circulars/CML74703.pdf",
            "https://nsearchives.nseindia.com/corporate/VedantaPower_23092026152313_VPLPostalBallotNotice23062026Signed.pdf",
        ),
    ),
)
CHILD_SPLIT_DATE = date(2025, 9, 22)
CHILD_SPLIT_ISIN = "INE814H01029"


def verified_bonus_exceptions(panel, symbols, actions, notices, revisions, audit):
    locked, accepted = defaultdict(set), []
    raw, _, _, _, days = panel
    for (
        symbol,
        token,
        old_isin,
        exchange_isin,
        factor,
        trade_token,
        source,
    ) in BONUS_IDENTITY_EVIDENCE:
        if symbol not in raw:
            continue
        day, trade = date.fromisoformat(token), date.fromisoformat(trade_token)
        candidates = [a for a in audit if a["date"] == token and a["symbol"] == symbol]
        terms = candidates[0]["notices"] if len(candidates) == 1 else []
        series = raw[symbol]
        if not (
            len(terms) == 1
            and terms[0]["isin"] == old_isin
            and terms[0]["category"] == "verified_share_candidate"
            and terms[0]["multiplier"] == factor
            and terms[0]["hashes"] == revisions[str(day.year)]
            and symbols[symbol][0] == exchange_isin
            and day in series.date_to_idx
            and series.date_to_idx[day] > 0
            and trade in series.date_to_idx
            and trade > day
        ):
            raise ValueError(
                f"official event override no longer matches retained sources: {symbol} {day}"
            )
        actions[day][symbol] = factor
        notices[day].pop(symbol, None)
        for session in days:
            if day <= session < trade:
                locked[session].add(symbol)
        accepted.append(
            {
                "symbol": symbol,
                "ex_date": token,
                "tradable_from": trade_token,
                "multiplier": factor,
                "notice_isin": old_isin,
                "exchange_isin": exchange_isin,
                "official_source": source,
            }
        )
    return locked, accepted


def verified_child_claims(panel, symbols, fills, actions, child_prices, audit, bps):  # noqa: C901 - in-kind claim and quote timeline
    data, _, _, _, days = panel
    claims_by_ex = defaultdict(list)
    for parent, isin, ex, record, legs, sources in DEMERGER_EVIDENCE:
        if parent not in data:
            continue
        notice = [r for r in audit if r["date"] == ex and r["symbol"] == parent]
        if (
            symbols[parent][0] != isin
            or len(notice) != 1
            or not any(term["isin"] == isin for term in notice[0]["notices"])
        ):
            raise ValueError(
                f"missing exact retained parent action identity: {parent} {ex}"
            )
        claims_by_ex[date.fromisoformat(ex)].append((parent, record, legs, sources))
    by_day = defaultdict(list)
    for fill in fills:
        by_day[fill[0]].append(fill)
    holdings, claims = defaultdict(int), []
    marked_values, complete_flags = [], []
    for day in days:
        for parent, record, legs, sources in claims_by_ex.get(day, ()):
            if not holdings[parent]:
                continue
            for child, isin, num, den, first in legs:
                units, fraction = divmod(holdings[parent] * num, den)
                claims.append(
                    {
                        "parent": parent,
                        "observed_ex_session": str(day),
                        "record_date": record,
                        "prior_parent_shares": holdings[parent],
                        "child": child,
                        "isin": isin,
                        "shares": units,
                        "fraction_numerator": fraction,
                        "fraction_denominator": den,
                        "mark_not_before": first,
                        "official_sources": sources,
                        "first_mark": None,
                        "terminal_mark": None,
                    }
                )
        for symbol, multiplier in actions.get(day, {}).items():
            holdings[symbol] *= multiplier
        for _, _, symbol, side, qty, _, _, _ in by_day[day]:
            holdings[symbol] += qty if side == "BUY" else -qty
        total = 0.0
        complete = True
        for claim in claims:
            if not claim["shares"]:
                continue
            after_power_split = (
                claim["child"] == "ADANIPOWER" and day >= CHILD_SPLIT_DATE
            )
            quote_isin = CHILD_SPLIT_ISIN if after_power_split else claim["isin"]
            quantity = claim["shares"] * (5 if after_power_split else 1)
            bar = child_prices.get(quote_isin, {}).get(day)
            if str(day) < claim["mark_not_before"] or bar is None:
                complete = False
                continue
            value = quantity * bar.close * (1 - bps / 20000)
            mark = {
                "session": str(day),
                "isin": quote_isin,
                "qty": quantity,
                "raw_close": bar.close,
                "net_mark": value,
            }
            if claim["first_mark"] is None:
                claim["first_mark"] = mark
            if day == days[-1]:
                claim["terminal_mark"] = mark
            total += value
        marked_values.append(total)
        complete_flags.append(complete)
    return claims, marked_values, complete_flags


def cupid_membership_sensitivity(panel):
    """Remove one future constituent before its documented 2026 admission."""
    data, cross, sectors, _, days = panel
    cutoff = date(2026, 9, 30)
    early_members = frozenset(data) - {"CUPID"}
    early_cross = study.w.compute_daily_cross_section(
        {s: data[s] for s in sorted(early_members)}
    )
    combined = (
        cross[0],
        *(
            {
                d: (before if d < cutoff else full)[d]
                for d in cross[0]
                if d in (before if d < cutoff else full)
            }
            for full, before in zip(cross[1:], early_cross[1:], strict=True)
        ),
    )
    previous = SimpleNamespace(members=early_members)
    membership = SimpleNamespace(
        snapshot_for=lambda day: previous if day < cutoff else None
    )
    return data, combined, sectors, membership, days


def membership_cross_section(panel):
    """Use each session's eligible names for breadth and relative-strength inputs."""
    data, cross, sectors, membership, days = panel
    dated = ({}, {}, {}, {})
    for day in cross[0]:
        eligible = {
            name: data[name] for name in sorted(study.cohort(data, membership, day))
        }
        values = study.w._aggregate_date_cross_section(day, eligible)
        for metric, value in zip(dated, values, strict=True):
            if value is not None:
                metric[day] = value
    return data, (cross[0], *dated), sectors, membership, days


def membership_notices(path, *, as_of=None):
    events = defaultdict(dict)
    with path.open(newline="") as stream:
        for row in csv.DictReader(stream):
            label, symbol = row["index"], row["symbol"]
            published = date.fromisoformat(row["published"])
            if as_of is not None and published > as_of:
                continue
            effective = date.fromisoformat(row["effective"])
            change = row["state_change"]
            if (
                label not in {"nifty200", "nifty500"}
                or not re.fullmatch(r"[A-Z0-9&-]+", symbol)
                or published >= effective
                or change not in {"add", "remove", "cancel_add", "cancel_remove"}
                or not re.fullmatch(
                    r"https://(?:www\.)?niftyindices\.com/Press_Release/[^/]+\.pdf",
                    row["source"],
                )
            ):
                raise ValueError(f"unrecognized membership notice: {row}")
            key = (symbol, effective, change.removeprefix("cancel_"))
            previous = events[label].get(key)
            if previous is None or previous[0] < published:
                events[label][key] = (published, change, row["source"])
            elif previous[0] == published and previous[1] != change:
                raise ValueError(f"ambiguous same-day membership revision: {row}")
    return events


MEMBER_REPORT_PREFIX = "https://www.niftyindices.com/Indices_-_Market_Capitalisation_and_Weightage/indices_data"
MEMBER_REPORT_MAX = 16_000_000


def parse_monthly_membership_pdf(text, year, month):
    headers = re.findall(
        r"Constituents of (?:CNX|NIFTY)\s*500[^\S\n]*\n\s*(\w+ \d{1,2}, \d{4})",
        text,
        flags=re.IGNORECASE,
    )
    dates = {datetime.strptime(value, "%B %d, %Y").date() for value in headers}
    if len(dates) != 1:
        raise ValueError("monthly Nifty 500 report date is missing or contradictory")
    as_of = dates.pop()
    if (as_of.year, as_of.month) != (year, month):
        raise ValueError("monthly Nifty 500 report does not match the requested period")
    pattern = re.compile(
        r"^[ \t]{0,10}([A-Z0-9][A-Z0-9.&_-]{0,39})[ \t]{2,}.+?[ \t]{2,}"
        r"[\d,.]+\.\d+[ \t]{2,}[\d,]+(?:[ \t]{2,}\d+\.\d+)?[ \t]*$",
        re.MULTILINE,
    )
    # Wrapped issuer names sometimes place the weight above the ticker line.
    weight_pattern = re.compile(
        r"^[ \t]*\S+[^\n]*?[ \t]{2,}(\d+\.\d{2})[ \t]*$", re.MULTILINE
    )
    weights = weight_pattern.findall(text)
    pairs = pattern.findall(text)
    for block in re.split(r"\n[ \t]*\n", text):
        if len(weight_pattern.findall(block)) == len(pattern.findall(block)) + 1:
            standalone = re.findall(
                r"^[ \t]{0,10}([A-Z0-9][A-Z0-9.&_-]{0,39})[ \t]*$", block, re.MULTILINE
            )
            if len(standalone) == 1:
                pairs.extend(standalone)
    symbols = sorted(set(pairs))
    weight = sum(map(float, weights))
    if (
        len(pairs) != len(symbols)
        or len(weights) != len(symbols)
        or not 495 <= len(symbols) <= 510
        or not 97 <= weight <= 103
    ):
        raise ValueError(
            f"monthly report does not look complete: {len(pairs)} rows, {len(symbols)} unique, {weight:.2f}% weight"
        )
    return as_of, symbols, weight


def monthly_membership_pdf_members(archive):
    return [
        info
        for info in archive.infolist()
        if not info.is_dir()
        and re.fullmatch(
            r"(?:cnx|nifty)[ _-]*500[_ -].+\.pdf",
            PurePosixPath(info.filename).name,
            re.IGNORECASE,
        )
    ]


def recover_monthly_membership_report(  # noqa: C901 - source and format admission
    root, year, month, *, nested_member_recheck=False
):
    label = f"{month_abbr[month]}{year}"
    directory = root / "universe_snapshots" / "official-nifty500-monthly"
    suffix = ".nested-member-v1" if nested_member_recheck else ""
    target = directory / f"{year}-{month:02}{suffix}.json"
    if target.is_file():
        return "cached"
    url = MEMBER_REPORT_PREFIX + label + ".zip"
    result = {"source": url, "month": f"{year}-{month:02}"}
    source = NseBhavcopyProvider(
        storage_root=root,
        max_requests=1,
        max_body_bytes=MEMBER_REPORT_MAX,
        cache_raw=False,
    )
    try:
        response = source._get(url, "application/zip,*/*")
        result["retrieved_at"] = datetime.now(UTC).isoformat()
        result["http_status"] = response.status_code
        result["http_evidence"] = {
            h.name.lower(): h.value
            for h in response.headers
            if h.name.lower() in {"last-modified", "etag", "date"}
        }
        if modified := result["http_evidence"].get("last-modified"):
            result["origin_last_modified_at"] = parsedate_to_datetime(
                modified
            ).isoformat()
        if response.status_code == 404:
            result["status"] = "http_404"
        elif response.status_code != 200:
            return f"http_{response.status_code}"
        else:
            with ZipFile(io.BytesIO(response.body)) as archive:
                files = monthly_membership_pdf_members(archive)
                if not files:
                    result.update(
                        status="archive_without_nifty500_report",
                        members=sorted(archive.namelist()),
                    )
                elif len(files) != 1 or not 0 < files[0].file_size <= MEMBER_REPORT_MAX:
                    result["status"] = "ambiguous_archive_member"
                else:
                    info = files[0]
                    body = archive.read(info)
                    digest = hashlib.sha256(body).hexdigest()
                    pdf_path = directory / f"{digest}.pdf"
                    pdf_path.write_bytes(body)
                    result.update(
                        archive_member=info.filename,
                        zip_member_timestamp=list(info.date_time),
                        archive_sha256=hashlib.sha256(response.body).hexdigest(),
                        pdf_sha256=digest,
                    )
                    parser, pdfinfo = which("pdftotext"), which("pdfinfo")
                    if not parser or not pdfinfo:
                        raise OSError("installed PDF extraction tools are unavailable")
                    layout = subprocess.run(  # noqa: S603 - fixed installed parser and flags
                        [parser, "-layout", "-", "-"],
                        input=body,
                        capture_output=True,
                        check=True,
                        timeout=20,
                    ).stdout.decode()
                    as_of, symbols, weight = parse_monthly_membership_pdf(
                        layout, year, month
                    )
                    info_text = subprocess.run(  # noqa: S603 - fixed installed parser and flags
                        [pdfinfo, "-isodates", "-"],
                        input=body,
                        capture_output=True,
                        check=True,
                        timeout=20,
                    ).stdout.decode()
                    result.update(
                        status="full_dated_report",
                        report_as_of=str(as_of),
                        symbols=symbols,
                        weights_sum=weight,
                        embedded_pdf_times=re.findall(
                            r"^(?:CreationDate|ModDate):\s+(.+)$",
                            info_text,
                            re.MULTILINE,
                        ),
                    )
    except (ValueError, BadZipFile, OSError, subprocess.SubprocessError) as error:
        result.update(status="invalid_report", error=str(error)[:300])
    except RuntimeError as error:
        return str(error)
    target.write_text(json.dumps(result, indent=2) + "\n")
    return result["status"]


def recover_monthly_membership_reports(root):
    directory = root / "universe_snapshots" / "official-nifty500-monthly"
    directory.mkdir(parents=True, exist_ok=True)
    periods = [
        (2014, 12),
        *(
            (year, month)
            for year in range(2015, 2027)
            for month in range(1, 13)
            if (year, month) < (2026, 12)
        ),
    ]
    summary = Counter()
    with ThreadPoolExecutor(max_workers=5) as pool:
        for (year, month), status in zip(
            periods,
            pool.map(lambda ym: recover_monthly_membership_report(root, *ym), periods),
            strict=True,
        ):
            summary[status] += 1
            if month == 12 or (year, month) == periods[-1]:
                print(year, month, dict(summary), flush=True)


ARCHIVED_CONSTITUENT_URLS = (
    "www.niftyindices.com/IndexConstituent/ind_nifty500list.csv",
    "www.nseindia.com/content/indices/ind_cnx500list.csv",
    "www.nseindia.com/content/indices/ind_nifty500list.csv",
    "archives.nseindia.com/content/indices/ind_nifty500list.csv",
    "nsearchives.nseindia.com/content/indices/ind_nifty500list.csv",
)


def verify_archived_constituent_payload(body, cdx_digest, captured, memento_header):
    if (
        base64.b32encode(hashlib.sha1(body, usedforsecurity=False).digest()).decode()
        != cdx_digest
    ):
        raise ValueError("archived constituent bytes differ from CDX digest")
    if parsedate_to_datetime(memento_header) != captured:
        raise ValueError("archive replay time differs from CDX capture")
    if body.startswith(b"\x1f\x8b"):
        with gzip.GzipFile(fileobj=io.BytesIO(body)) as archive:
            body = archive.read(1_000_001)
    if len(body) > 1_000_000:
        raise ValueError("constituent replay text exceeds the byte limit")
    rows = list(csv.DictReader(io.StringIO(body.decode("utf-8-sig"))))
    members = {
        r["Symbol"].strip(): (
            r["ISIN Code"].strip(),
            r["Series"].strip(),
            r["Industry"].strip(),
        )
        for r in rows
    }
    if (
        not 495 <= len(rows) <= 510
        or len(members) != len(rows)
        or len({v[0] for v in members.values()}) != len(rows)
        or not all(
            _valid_isin(v[0]) and v[1] in {"EQ", "BE", "RR"} for v in members.values()
        )
        or not all(re.fullmatch(r"[A-Z0-9][A-Z0-9.&_-]{0,31}", s) for s in members)
    ):
        raise ValueError(
            "archived Nifty 500 report does not contain a complete, unique roster"
        )
    return members


def recover_archived_constituents(root):  # noqa: C901 - separate discovery, source validation, and receipt retention
    directory = root / "universe_snapshots" / "official-nifty500-archive"
    directory.mkdir(parents=True, exist_ok=True)

    def get(url, accept):
        return NseBhavcopyProvider(
            storage_root=root, max_requests=1, max_body_bytes=1_000_000, cache_raw=False
        )._get(
            url,
            accept,
        )

    def discovery(target):
        query = urlencode(
            {
                "url": target,
                "from": "201412",
                "to": "20261214",
                "output": "json",
                "filter": "statuscode:200",
                "collapse": "digest",
                "limit": 200,
            }
        )
        try:
            response = get(
                f"https://web.archive.org/cdx/search/cdx?{query}", "application/json"
            )
            if response.status_code != 200:
                raise ValueError(f"CDX HTTP {response.status_code}")
            records = json.loads(response.body)
            candidates = []
            for _, stamp, original, _, _, sha1, _ in records[1:]:
                parsed = urlsplit(original)
                if (
                    parsed.scheme in {"http", "https"}
                    and f"{parsed.netloc}{parsed.path}" in ARCHIVED_CONSTITUENT_URLS
                    and re.fullmatch(r"\d{14}", stamp)
                    and re.fullmatch(r"[A-Z2-7]{32}", sha1)
                ):
                    candidates.append((stamp, original, sha1))
            return candidates, None
        except (ValueError, RuntimeError) as error:
            return [], {"target": target, "reason": str(error)[:250]}

    def retain(candidate):
        stamp, original, sha1 = candidate
        locator = original.split("://", 1)[1]
        url = f"https://web.archive.org/web/{stamp}id_/{locator}"
        try:
            if any(
                receipt.get("cdx_sha1_base32") == sha1
                and receipt.get("original") == original
                for path in directory.glob(f"{stamp}-*.json")
                if (receipt := json.loads(path.read_text()))
            ):
                return None
            captured = datetime.strptime(stamp, "%Y%m%d%H%M%S").replace(tzinfo=UTC)
            response = get(url, "text/csv,*/*")
            if response.status_code != 200:
                raise ValueError(f"archive replay HTTP {response.status_code}")
            headers = {h.name.lower(): h.value for h in response.headers}
            rows = verify_archived_constituent_payload(
                response.body, sha1, captured, headers["memento-datetime"]
            )
            sha = hashlib.sha256(response.body).hexdigest()
            (directory / f"{sha}.raw").write_bytes(response.body)
            (directory / f"{stamp}-{sha}.json").write_text(
                json.dumps(
                    {
                        "original": original,
                        "archived_url": url,
                        "captured_at": captured.isoformat(),
                        "cdx_sha1_base32": sha1,
                        "memento_datetime": headers["memento-datetime"],
                        "body_sha256": sha,
                        "raw_filename": f"{sha}.raw",
                        "official_constituents": len(rows),
                    },
                    indent=2,
                )
                + "\n"
            )
            return None
        except (KeyError, ValueError, RuntimeError, OSError) as error:
            return {"target": url, "reason": str(error)[:250]}

    discovered, failed = set(), []
    with ThreadPoolExecutor(max_workers=3) as pool:
        for candidates, failure in pool.map(discovery, ARCHIVED_CONSTITUENT_URLS):
            discovered.update(candidates)
            if failure:
                failed.append(failure)
        resolved = list(pool.map(retain, sorted(discovered)))
    accepted = sum(result is None for result in resolved)
    failed.extend(result for result in resolved if result is not None)
    (directory / "archive-probe.json").write_text(
        json.dumps(
            {
                "discovered_revisions": len(discovered),
                "accepted_revisions": accepted,
                "failed": failed,
            },
            indent=2,
        )
        + "\n"
    )
    print(
        f"{accepted} date-bound official CSV captures verified; {len(failed)} failed archive requests",
        flush=True,
    )


def admitted_archived_constituents(root, exchange_days, *, roster_history=None):
    directory = root / "universe_snapshots" / "official-nifty500-archive"
    ist = timezone(timedelta(hours=5, minutes=30))
    days = set(exchange_days)
    receipts = []
    captured_by_close = defaultdict(list)
    for path in sorted(directory.glob("2*.json")):
        row = json.loads(path.read_bytes())
        raw = directory / f"{row['body_sha256']}.raw"
        payload = (raw if raw.is_file() else raw.with_suffix(".csv")).read_bytes()
        if hashlib.sha256(payload).hexdigest() != row["body_sha256"]:
            raise ValueError("retained archived constituent digest mismatch")
        captured = datetime.fromisoformat(row["captured_at"])
        members = verify_archived_constituent_payload(
            payload, row["cdx_sha1_base32"], captured, row["memento_datetime"]
        )
        local = captured.astimezone(ist)
        isins = {isin for isin, _, _ in members.values()}
        if roster_history is not None:
            roster_history.append(
                (
                    local.date() + timedelta(days=1),
                    local.date(),
                    "archive_csv",
                    isins,
                    0,
                )
            )
        row["ist_capture_date"] = str(local.date())
        row["same_session_before_decision"] = (
            local.date() in days and local.time() <= time(15, 30)
        )
        if row["same_session_before_decision"]:
            captured_by_close[local.date()].append(isins)
        receipts.append(row)
    return receipts, {
        day: set.intersection(*rosters) for day, rosters in captured_by_close.items()
    }


def load_monthly_membership_reports(root):
    directory = root / "universe_snapshots" / "official-nifty500-monthly"
    output = []
    for path in sorted(directory.glob("????-??.json")):
        if path.stem < "2014-12":  # Keep the frozen scored membership inputs unchanged.
            continue
        record = json.loads(path.read_bytes())
        year, month = map(int, path.stem.split("-"))
        if record.get("month") != path.stem:
            raise ValueError("membership report receipt month mismatch")
        if digest := record.get("pdf_sha256"):
            pdf = directory / f"{digest}.pdf"
            body = pdf.read_bytes()
            if hashlib.sha256(body).hexdigest() != digest:
                raise ValueError(f"membership PDF digest changed: {path.stem}")
            if record["status"] != "full_dated_report":
                parser = which("pdftotext")
                if not parser:
                    raise ValueError(
                        "pdftotext is required for wrapped membership reports"
                    )
                layout = subprocess.run(  # noqa: S603 - fixed installed parser and flags
                    [parser, "-layout", "-", "-"],
                    input=body,
                    capture_output=True,
                    check=True,
                    timeout=20,
                ).stdout.decode()
                as_of, symbols, weight = parse_monthly_membership_pdf(
                    layout, year, month
                )
                record.update(
                    status="full_dated_report",
                    report_as_of=str(as_of),
                    symbols=symbols,
                    weights_sum=weight,
                    parsed_from_wrapped_rows=True,
                )
        output.append(record)
    return output


def verify_pdf_membership_columns(xml_bytes):
    """Independent column-coordinate check, without the layout parser's row regex."""
    document = ET.fromstring(xml_bytes)  # noqa: S314 - XML is generated by the installed PDF parser
    symbols = []
    weights = []
    for page in document.findall(".//{*}page"):
        words = page.findall(".//{*}word")
        headers = {
            word.text: word.attrib
            for word in words
            if word.text in {"Symbol", "Weightage"}
        }
        if set(headers) != {"Symbol", "Weightage"}:
            raise ValueError("membership column markers unavailable")
        symbol_edge = float(headers["Symbol"]["xMax"])
        weight_edge = float(headers["Weightage"]["xMin"])
        header_end = max(float(header["yMax"]) for header in headers.values())
        for word in words:
            label = word.text or ""
            x = float(word.attrib["xMin"])
            if float(word.attrib["yMin"]) <= header_end:
                continue
            if (
                x < symbol_edge
                and label.isascii()
                and label == label.upper()
                and label[:1].isalnum()
                and all(c.isalnum() or c in "_&.-" for c in label)
            ):
                symbols.append(label)
            if x > weight_edge:
                whole, point, tail = label.partition(".")
                if point and whole.isdigit() and tail.isdigit() and len(tail) == 2:
                    weights.append(Decimal(label))
    return symbols, weights


def verify_wrapped_membership_reports(root):
    directory = root / "universe_snapshots" / "official-nifty500-monthly"
    parser = which("pdftotext")
    if not parser:
        raise ValueError(
            "pdftotext is required for independent membership verification"
        )
    checks = []
    for row in load_monthly_membership_reports(root):
        if not row.get("parsed_from_wrapped_rows"):
            continue
        pdf = (directory / f"{row['pdf_sha256']}.pdf").read_bytes()
        content = subprocess.run(  # noqa: S603 - fixed installed parser and flags
            [parser, "-bbox", "-", "-"],
            input=pdf,
            capture_output=True,
            check=True,
            timeout=20,
        ).stdout
        symbols, weights = verify_pdf_membership_columns(content)
        if (
            len(symbols) != len(set(symbols))
            or sorted(symbols) != row["symbols"]
            or len(weights) != len(symbols)
            or not isclose(float(sum(weights)), row["weights_sum"], abs_tol=1e-8)
        ):
            raise ValueError(
                f"PDF coordinate and text-layout parsers disagree for {row['month']}"
            )
        checks.append(
            {
                "month": row["month"],
                "report_as_of": row["report_as_of"],
                "pdf_sha256": row["pdf_sha256"],
                "symbols": len(symbols),
                "weights": len(weights),
                "weights_sum": float(sum(weights)),
            }
        )
    (study.HERE / "nifty500_wrapped_report_verification.json").write_text(
        json.dumps(
            {
                "method": "independent PDF column coordinates against retained byte digests and text layout",
                "checks": checks,
            },
            indent=2,
        )
        + "\n"
    )
    print(f"{len(checks)} retained PDFs independently verified", flush=True)


def monthly_report_identity(provider, market_day, symbols):
    """Resolve the report's tickers only from an actual quote with an unambiguous ISIN."""
    source = provider._read_cached_session(market_day)
    if source is None:
        return {}
    candidates = defaultdict(set)
    for row in source.rows:
        if (
            row.symbol in symbols
            and row.symbol not in source.invalid_keys
            and row.isin not in source.invalid_keys
            and _valid_isin(row.isin)
        ):
            candidates[row.symbol].add((row.isin, row.series))
    return {
        symbol: next(iter(rows))
        for symbol, rows in candidates.items()
        if len(rows) == 1
    }


def exact_notice_members(events, identity, day, following):
    """Keep announced state at the action boundary, with no implied carry interval."""
    members = {}
    observed = identity[day][0]
    for (ticker, effective, _), (published, action, _) in events.items():
        if published >= day or ticker not in observed:
            continue
        if (action == "add" and effective == day) or (
            action == "remove" and effective == following
        ):
            members[observed[ticker][0]] = action
    return members


def monthly_membership_audit(  # noqa: C901 - fixed evidence regimes and independent diagnostics
    root,
    panel,
    weights,
    symbols,
    identity,
    windows,
    active_events,
    notice_path,
    anchor_day,
    overlay_evidence,
):
    reports = load_monthly_membership_reports(root)
    independent_path = study.HERE / "nifty500_wrapped_report_verification.json"
    independently_checked = {
        (r["month"], r["pdf_sha256"], r["symbols"], r["weights"])
        for r in json.loads(independent_path.read_text())["checks"]
    }
    if any(
        (r["month"], r["pdf_sha256"], len(r["symbols"]), len(r["symbols"]))
        not in independently_checked
        for r in reports
        if r.get("parsed_from_wrapped_rows")
    ):
        raise ValueError(
            "run --verify-wrapped-nifty500-membership-reports before admitting repaired PDFs"
        )
    days = panel[-1]
    exchange_days = sorted(identity)
    provider = NseBhavcopyProvider(storage_root=root)
    anchors = []
    exact = {}
    exact_eq = {}
    archive_receipts, captured_by_close = admitted_archived_constituents(root, days)
    for entry in reports:
        if entry["status"] != "full_dated_report":
            continue
        report_day = date.fromisoformat(entry["report_as_of"])
        k = bisect_right(exchange_days, report_day) - 1
        if k < 0:
            continue
        market = exchange_days[k]
        resolved = monthly_report_identity(provider, market, set(entry["symbols"]))
        entry.update(
            identity_session=str(market),
            resolved_isins=len({v[0] for v in resolved.values()}),
            resolved_eq=sum(series == "EQ" for _, series in resolved.values()),
            origin_modification_is_publication_proof=False,
        )
        if market == report_day:
            anchors.append((report_day, resolved))
            exact[report_day] = {isin for isin, _ in resolved.values()}
            exact_eq[report_day] = {
                isin for isin, series in resolved.values() if series == "EQ"
            }

    adjacent = []
    doubly_observed = {}
    for (left, before), (right, after) in zip(anchors, anchors[1:], strict=False):
        old = {isin for isin, _ in before.values()}
        new = {isin for isin, _ in after.values()}
        adds, removes, affected = set(), set(), set()
        event_count = 0
        for (ticker, effective, _), (_, action, _) in active_events.items():
            if not left < effective <= right or action.startswith("cancel_"):
                continue
            event_count += 1
            k = bisect_left(exchange_days, effective)
            date_at = exchange_days[k if action == "add" else k - 1]
            quote = identity[date_at][0].get(ticker)
            if quote:
                (adds if action == "add" else removes).add(quote[0])
                affected.add(quote[0])
        stable = (old & new) - affected
        for day in days[bisect_right(days, left) : bisect_left(days, right)]:
            # Corroboration is retrospective, never causal. A long gap conveys
            # no evidence on the days strictly between its endpoint reports.
            if (right - left).days <= 35:
                doubly_observed[day] = stable
        adjacent.append(
            {
                "left": str(left),
                "right": str(right),
                "elapsed_days": (right - left).days,
                "before_resolved": len(old),
                "after_resolved": len(new),
                "net_added": len(new - old),
                "net_removed": len(old - new),
                "added_with_matching_notice": len((new - old) & adds),
                "removed_with_matching_notice": len((old - new) & removes),
                "retained_effective_clauses": event_count,
                "same_symbol_different_isin": [
                    {
                        "symbol": s,
                        "before_isin": before[s][0],
                        "after_isin": after[s][0],
                    }
                    for s in sorted(before.keys() & after.keys())
                    if before[s][0] != after[s][0]
                ],
                "same_isin_different_symbol": len(
                    {before[s][0] for s in before.keys() - after.keys()}
                    & {after[s][0] for s in after.keys() - before.keys()}
                ),
            }
        )

    with notice_path.open(newline="") as stream:
        publications = sorted(
            {
                date.fromisoformat(r["published"])
                for r in csv.DictReader(stream)
                if r["index"] == "nifty500"
            }
        )

    @cache
    def prefix(at):
        visible = membership_notices(notice_path, as_of=at)["nifty500"]
        # No October anchor and no later publications in the prefix audit.
        bounded, _ = membership_intervals(visible, date.max, {})
        return visible, bounded

    def active_windows(intervals, day):
        return {
            s: (first, included, reason)
            for s, first, end, included, reason in intervals
            if first <= day < end
        }

    rows = []
    annual = defaultdict(Counter)
    scored_positions = {day: i for i, day in enumerate(days)}
    for day, i in scored_positions.items():
        k = bisect_left(publications, day) - 1
        visible, earlier_bounds = prefix(publications[k]) if k >= 0 else ({}, [])
        following = days[i + 1] if i + 1 < len(days) else None
        direct = set(exact_notice_members(visible, identity, day, following))
        captured = captured_by_close.get(day, set())
        live_ids = {isin for isin, _ in identity[day][0].values()}
        causal = {
            ticker
            for ticker, (_, included, _) in active_windows(earlier_bounds, day).items()
            if included
        }
        long = {
            ticker
            for ticker, (first, included, reason) in active_windows(
                windows, day
            ).items()
            if included
            and reason == "between_opposite_notices"
            and day >= first + timedelta(days=120)
        }
        known = identity[day][1]

        def bind(names, known=known):
            return {known[s] for s in names if s in known}

        causal_ids, tail_ids = map(bind, (causal, long))
        _, positives = overlay_evidence[day]
        legacy_ids = (
            {symbols[name][0] for name in positives} if day != anchor_day else set()
        )
        base = panel[3].snapshot_for(day).members
        groups = {"eligible_quote": base}
        if i in weights:
            groups.update(weights[i])
        for scope, cohort in groups.items():
            isins = {symbols[name][0] for name in cohort} & live_ids
            matched = exact.get(day, set())
            metrics = {
                "prior_rows": len(cohort),
                "scanned_sessions": 1,
                "official_month_end_sessions": int(day in exact),
                "exact_month_end_matches": len(isins & matched),
                "exact_month_end_unmatched": len(isins - matched)
                if day in exact
                else 0,
                "month_end_observed_eq_or_other_isins_outside_prior": len(
                    matched - isins
                )
                if day in exact
                else 0,
                "month_end_eq_isins_outside_prior": len(exact_eq[day] - isins)
                if day in exact_eq
                else 0,
                "direct_notice_at_boundary": len(isins & direct),
                "archive_capture_sessions": int(day in captured_by_close),
                "verified_capture_before_decision": len(isins & captured),
                "causal_notice_boundary_or_capture": len(isins & (direct | captured)),
                "causal_notice_estimate": len(isins & causal_ids),
                "legacy_notice_estimate": len(isins & legacy_ids),
                "legacy_snapshot_fallback": len(cohort) - len(isins & legacy_ids)
                if day != anchor_day
                else 0,
                "legacy_past_120_day_rows": len(isins & tail_ids),
                "legacy_past_120_not_in_publication_prefix": len(
                    (isins & tail_ids) - causal_ids
                ),
                "legacy_not_in_publication_prefix": len(
                    (isins & legacy_ids) - causal_ids
                ),
                "retrospective_adjacent_report_matches": len(
                    isins & doubly_observed.get(day, set())
                ),
                "all_month_end_match_or_notice_boundary": len(
                    isins & (matched | direct)
                ),
                "retrospective_membership_anchor_rows": len(cohort)
                if day == anchor_day
                else 0,
                "unresolved_before_decision": len(cohort)
                - len(isins & (direct | captured)),
            }
            rows.append(dict(day=str(day), stage=scope, **metrics))
            annual[day.year, scope].update(metrics)
    changes = defaultdict(list)
    for (ticker, effective, _), (published, action, source) in active_events.items():
        if not action.startswith("cancel_"):
            changes[ticker].append((effective, published, action, source))
    repeats = [
        {
            "symbol": ticker,
            "previous": str(before[0]),
            "effective": str(after[0]),
            "direction": after[2],
        }
        for ticker, timeline in changes.items()
        for before, after in zip(sorted(timeline), sorted(timeline)[1:], strict=False)
        if before[2] == after[2]
    ]
    identity_conflicts = [
        {
            "symbol": ticker,
            "effective": str(effective),
            "previous": previous[0],
            "effective_isin": current[0],
        }
        for ticker, timeline in changes.items()
        for effective, _, _, _ in timeline
        if 0 < (k := bisect_left(exchange_days, effective)) < len(exchange_days)
        and (previous := identity[exchange_days[k - 1]][0].get(ticker))
        and (current := identity[exchange_days[k]][0].get(ticker))
        and previous[0] != current[0]
    ]
    study.write_csv(study.HERE / "nifty500_membership_evidence_by_session.csv", rows)
    (study.HERE / "nifty500_membership_evidence.json").write_text(
        json.dumps(
            {
                "period": [str(days[0]), str(days[-1])],
                "scored_sessions": len(days),
                "notice_ledger_sha256": hashlib.sha256(
                    notice_path.read_bytes()
                ).hexdigest(),
                "analysis_source_sha256": hashlib.sha256(
                    Path(__file__).read_bytes()
                ).hexdigest(),
                "method": "audit only; origin modification times are not treated as evidence of public release",
                "monthly_reports": reports,
                "wrapped_report_verification_sha256": hashlib.sha256(
                    independent_path.read_bytes()
                ).hexdigest(),
                "archived_constituent_lists": archive_receipts,
                "adjacent_monthly_pairs": adjacent,
                "repeated_direction_notices": repeats,
                "effective_date_identity_conflicts": identity_conflicts,
                "canceled_changes": [
                    {
                        "symbol": ticker,
                        "effective": str(effective),
                        "published": str(published),
                        "action": action,
                        "source": source,
                    }
                    for (ticker, effective, _), (
                        published,
                        action,
                        source,
                    ) in active_events.items()
                    if action.startswith("cancel_")
                ],
                "annual": [
                    dict(year=year, stage=stage, **metrics)
                    for (year, stage), metrics in sorted(annual.items())
                ],
            },
            indent=2,
        )
        + "\n"
    )


def membership_intervals(events, anchor_day, anchored):  # noqa: C901 - chronological evidence bounds
    """Construct bounded per-name intervals from surviving effective changes."""
    changes = defaultdict(dict)
    for (symbol, effective, _), (published, change, _) in events.items():
        if change.startswith("cancel_"):
            continue
        if effective in changes[symbol]:
            raise ValueError(f"conflicting membership on {effective}: {symbol}")
        changes[symbol][effective] = published, change == "add"
    windows, discrepancies = [], []
    for symbol, effective_dates in sorted(changes.items()):
        timeline = sorted(effective_dates)
        for i, effective in enumerate(timeline):
            published, added = effective_dates[effective]
            previous = timeline[i - 1] if i else None
            following = timeline[i + 1] if i + 1 < len(timeline) else None
            start = published
            if previous:
                start = max(start, previous + timedelta(days=1))
            if start < effective:
                windows.append(
                    (symbol, start, effective, not added, "notice_pre_effective")
                )
            same_anchor_state = (symbol in anchored) == added
            end = effective + timedelta(days=120)
            basis = "bounded_after_effective"
            if (
                following
                and effective_dates[following][1] != added
                and (following - effective).days <= 220
            ):
                end = following
                basis = "between_opposite_notices"
            elif (not following or following > anchor_day) and (
                effective <= anchor_day <= end
            ):
                if same_anchor_state:
                    basis = "corroborated_at_snapshot"
                else:
                    discrepancies.append(
                        (symbol, str(effective), "post_notice_state_differs")
                    )
                    end = anchor_day
            if following:
                end = min(end, following)
                if effective_dates[following][1] == added:
                    end = min(
                        end,
                        max(
                            effective + timedelta(days=1), effective_dates[following][0]
                        ),
                    )
            if end > effective:
                windows.append((symbol, effective, end, added, basis))
    return windows, discrepancies


def membership_panel(panel, base_symbols, anchor_symbols, anchor_day, windows):
    data, cross, sectors, _, days = panel
    dates = cross[0]
    states = defaultdict(dict)
    for symbol, first, end, included, _ in windows:
        for day in dates:
            if first <= day < end:
                states[day][symbol] = included
    # A dated snapshot supersedes notice-based inference on its own market session.
    states[anchor_day] = {
        symbol: symbol in anchor_symbols for symbol in set(data) | set(anchor_symbols)
    }
    scheduled, counts = {}, []
    baseline = set(data) & set(base_symbols)
    for day in dates:
        evidence = states.get(day, {})
        include = {s for s, active in evidence.items() if active}
        exclude = set(evidence) - include
        eligible = frozenset((baseline | (include & data.keys())) - exclude)
        scheduled[day] = SimpleNamespace(members=eligible)
        if study.START <= day <= study.END:
            counts.append(
                {
                    "session": str(day),
                    "admitted_members": len(eligible),
                    "priced_members": sum(day in data[s].date_to_idx for s in eligible),
                    "added_to_baseline": len(eligible - baseline),
                    "removed_from_baseline": len(baseline - eligible),
                    "positive_evidence": len(include),
                    "negative_evidence": len(exclude),
                    "known_member_not_admitted": len(include - data.keys()),
                    "retained_default_without_evidence": len(eligible - include),
                    "official_snapshot": day == anchor_day,
                }
            )
    membership = SimpleNamespace(snapshot_for=scheduled.get)
    blocked = {day: data.keys() - scheduled[day].members for day in days}
    return (data, cross, sectors, membership, days), blocked, counts


def membership_security_panel(label, snapshots, prices, sessions, noticed, events):
    anchored, _ = snapshots[label]
    known = {
        symbol: row for table, _ in snapshots.values() for symbol, row in table.items()
    }
    symbols = anchored.copy()
    quote_status = {}
    for symbol in sorted({key[0] for key in events} - anchored.keys()):
        ids = noticed[symbol]
        if len(ids) != 1:
            quote_status[symbol] = (
                "multiple_archive_isins" if ids else "no_archive_eq_identity"
            )
            continue
        isin = next(iter(ids))
        if symbol in known and known[symbol][0] != isin:
            quote_status[symbol] = "cross_snapshot_identity_conflict"
            continue
        if isin in {v[0] for v in symbols.values()}:
            quote_status[symbol] = "archive_isin_already_bound"
            continue
        symbols[symbol] = (
            isin,
            known[symbol][1] if symbol in known else "Unclassified",
            "EQ",
        )
    panel, coverage = build_panel(symbols, prices, sessions)
    for row in coverage:
        quote_status[row["symbol"]] = row["status"]
    return symbols, panel, quote_status


def membership_aliases(events, anchored, noticed):
    """Resolve a notice ticker to an anchored instrument only on a unique EQ ISIN."""
    anchored_by_isin = {v[0]: symbol for symbol, v in anchored.items() if v[2] == "EQ"}
    aliases = {
        symbol: anchored_by_isin[next(iter(ids))]
        for symbol, ids in noticed.items()
        if symbol not in anchored
        and len(ids) == 1
        and next(iter(ids)) in anchored_by_isin
    }
    by_date = defaultdict(set)
    for (symbol, day, kind), (_, change, _) in events.items():
        if not change.startswith("cancel_"):
            by_date[aliases.get(symbol, symbol), day].add(kind)
    ambiguous = {symbol for (symbol, _), kinds in by_date.items() if len(kinds) > 1}
    aliases = {name: alias for name, alias in aliases.items() if alias not in ambiguous}
    normalized = {}
    for (symbol, day, kind), value in events.items():
        key = (aliases.get(symbol, symbol), day, kind)
        if key not in normalized or normalized[key][0] < value[0]:
            normalized[key] = value
    return normalized, aliases


def run_membership_sensitivity(root):  # noqa: C901 - one fixed matched matrix
    notice_path = study.HERE / "historical_membership_notices.csv"
    baseline_path = study.HERE / "resolved_events.json"
    baseline = json.loads(baseline_path.read_text())
    controls = {
        (r["universe"], r["model"], r["capital"], r["bps"]): r["after"]
        for r in baseline["results"]
    }
    events = membership_notices(notice_path)
    noticed = {symbol: set() for rows in events.values() for symbol, _, _ in rows}
    snapshots, prices, sessions = matrix_inputs(root, noticed_symbols=noticed)
    common_panel, _ = build_panel(snapshots["nifty500"][0], prices, sessions)
    report_cross = common_panel[1]
    original = json.loads((study.HERE / "action_matrix.json").read_text())
    results, summary, coverage_rows, windows_rows, symbol_rows = [], {}, [], [], []
    for label, (anchored, meta) in snapshots.items():
        captured = datetime.fromisoformat(meta["retrieved_at"]).date()
        anchor_day = max(day for day in sessions if day <= captured)
        resolved, aliases = membership_aliases(events[label], anchored, noticed)
        symbols, raw, statuses = membership_security_panel(
            label, snapshots, prices, sessions, noticed, resolved
        )
        windows, conflicts = membership_intervals(resolved, anchor_day, anchored)
        if label == "nifty500":
            # Fund's 31 March dated Nifty Microcap 250 list excludes overlapping Nifty 500 holdings.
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
        panel, blocked, coverage = membership_panel(
            raw, anchored, anchored, anchor_day, windows
        )
        actions, unresolved, revisions, audit = match_retained_actions(
            root, symbols, prices, sessions
        )
        if revisions != original["evidence"][label]["revisions"]:
            raise ValueError("retained annual action notice revisions changed")
        locks, bonus = verified_bonus_exceptions(
            panel, symbols, actions, unresolved, revisions, audit
        )
        featured, ranks, orders = matrix_decisions(
            panel, actions, dated_membership=True
        )
        named = sorted({key[0] for key in events[label]})
        actual = {name: aliases.get(name, name) for name in named}
        symbol_rows.extend(
            {
                "universe": label,
                "symbol": symbol,
                "in_october_snapshot": symbol in anchored,
                "archive_symbol_for_replay": actual[symbol],
                "status": statuses[actual[symbol]],
                "archive_eq_isins": "|".join(sorted(noticed[symbol])),
                "admitted_isin": symbols[actual[symbol]][0]
                if statuses[actual[symbol]] == "included"
                else "",
                "industry": symbols[actual[symbol]][1]
                if actual[symbol] in symbols
                else "",
            }
            for symbol in named
        )
        for symbol, first, end, included, basis in windows:
            windows_rows.append(
                {
                    "universe": label,
                    "symbol": symbol,
                    "start": str(first),
                    "end_exclusive": str(end),
                    "member": included,
                    "evidence": basis,
                }
            )
        coverage_rows.extend(dict(universe=label, **row) for row in coverage)
        summary[label] = {
            "snapshot": meta,
            "assigned_anchor_session": str(anchor_day),
            "sessions": len(coverage),
            "positive_or_negative_evidence_sessions": sum(
                bool(row["positive_evidence"] or row["negative_evidence"])
                for row in coverage
            ),
            "changed_eligible_sessions": sum(
                bool(row["added_to_baseline"] or row["removed_from_baseline"])
                for row in coverage
            ),
            "positive_evidence_member_sessions": sum(
                row["positive_evidence"] for row in coverage
            ),
            "admitted_default_without_evidence_member_sessions": sum(
                row["retained_default_without_evidence"] for row in coverage
            ),
            "positive_evidence_member_sessions_not_admitted": sum(
                row["known_member_not_admitted"] for row in coverage
            ),
            "notice_count": len({v[2] for v in events[label].values()}),
            "net_transitions": sum(
                not v[1].startswith("cancel_") for v in events[label].values()
            ),
            "canceled_transitions": sum(
                v[1].startswith("cancel_") for v in events[label].values()
            ),
            "named_securities": len(named),
            "named_security_price_status": dict(
                Counter(statuses[actual[s]] for s in named)
            ),
            "same_isin_notice_aliases": {
                s: a for s, a in aliases.items() if s in named
            },
            "additional_admitted_names": sorted(panel[0].keys() - anchored.keys()),
            "baseline_admitted_names": len(panel[0].keys() & anchored.keys()),
            "snapshot_conflicts": conflicts,
            "verified_bonus_evidence": bonus,
        }
        print(
            label,
            "membership evidence",
            len(named),
            "names",
            len(panel[0]),
            "priced series",
            flush=True,
        )
        for model in ACTION_MATRIX_MODELS:
            for capital in (1_000_000, 2_500_000):
                for bps in (25, 50, 100):
                    curve, fills = matrix_account(
                        panel,
                        featured,
                        ranks,
                        orders,
                        model,
                        bps,
                        capital,
                        actions,
                        locks,
                        entry_blocked=blocked,
                    )
                    result, _ = summarize(
                        panel, curve, fills, bps, report_cross, share_actions=actions
                    )
                    results.append(
                        {
                            "universe": label,
                            "model": model,
                            "capital": capital,
                            "bps": bps,
                            "frozen": controls[label, model, capital, bps],
                            "dated_sensitivity": result,
                            "ending_nav_inr": curve[-1],
                            "matched_delta": practical_gates.compare(
                                result, controls[label, model, capital, bps]
                            ),
                            "fills_from_non_snapshot_names": sum(
                                fill[2] not in anchored for fill in fills
                            ),
                            "non_snapshot_symbols_traded": sorted(
                                {fill[2] for fill in fills} - anchored.keys()
                            ),
                        }
                    )
            print(label, model, "complete", flush=True)
    for filename, rows in (
        ("membership_daily_coverage.csv", coverage_rows),
        ("membership_intervals.csv", windows_rows),
        ("membership_quote_coverage.csv", symbol_rows),
        ("membership_comparison.csv", list(membership_comparison_rows(results))),
    ):
        study.write_csv(study.HERE / filename, rows)
    (study.HERE / "membership_sensitivity.json").write_text(
        json.dumps(
            {
                "start": str(study.START),
                "end": str(study.END),
                "notices_sha256": hashlib.sha256(notice_path.read_bytes()).hexdigest(),
                "baseline_sha256": hashlib.sha256(
                    baseline_path.read_bytes()
                ).hexdigest(),
                "sources_sha256": {
                    path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                    for path in map(
                        Path,
                        (
                            __file__,
                            precommitted.__file__,
                            precommitted_controls.__file__,
                            rotation.__file__,
                            study.w.__file__,
                            shared.__file__,
                        ),
                    )
                },
                "coverage": summary,
                "results": results,
            },
            indent=2,
        )
        + "\n"
    )


def membership_comparison_rows(results):
    numerical = (
        "cagr",
        "win_rate_pct",
        "dd",
        "mean_exposure_pct",
        "median_exposure_pct",
        "mean_cash_pct",
        "new_entries",
        "closed_round_trips",
        "turnover_inr",
        "fees_inr",
    )
    for result in results:
        row = {
            key: result[key]
            for key in (
                "universe",
                "model",
                "capital",
                "bps",
                "ending_nav_inr",
                "fills_from_non_snapshot_names",
            )
        }
        for label in ("frozen", "dated_sensitivity"):
            account = result[label]
            row.update({f"{label}_{key}": account[key] for key in numerical})
            row.update(
                {
                    f"{label}_{regime}_mean_daily_bps": account["daily_regimes"][
                        regime
                    ]["mean_daily_bps"]
                    for regime in ("rally", "sideways", "bear")
                }
            )
            row[f"{label}_longest_underwater_sessions"] = account["return_quality"][
                "longest_underwater_sessions"
            ]
        assessment = result["matched_delta"]
        row.update(
            {f"delta_{key}_pp": val for key, val in assessment["deltas_pp"].items()}
        )
        row.update(
            {
                f"materiality_{key}": assessment.get("comparisons", {}).get(key, "")
                for key in practical_gates.METRICS
            }
        )
        yield row


def historical_identity_sessions(observations, sessions):
    """Resolve each ticker using the current or most recent unambiguous exchange print."""
    known, result = {}, {}
    for day in sessions:
        rows = observations.get(day, {})
        ambiguous = {symbol for symbol, quotes in rows.items() if len(quotes) != 1}
        quoted = {
            symbol: quotes[0]
            for symbol, quotes in rows.items()
            if symbol not in ambiguous
        }
        for symbol in ambiguous:
            known.pop(symbol, None)
        known.update({symbol: isin for symbol, (isin, _) in quoted.items()})
        result[day] = quoted, known.copy()
    return result


def historical_quote_panel(
    anchored, known, prices, identity, report_cross, notice_names
):
    """Preserve intermittent and discontinued identities with real prints only."""
    anchor_by_isin = {row[0]: ticker for ticker, row in anchored.items()}
    industry_by_isin = {row[0]: row[1] for row in known.values()}
    relevant = set(anchor_by_isin)
    relevant.update(
        isin
        for quoted, _ in identity.values()
        for ticker, (isin, _) in quoted.items()
        if ticker in notice_names
    )
    observations_by_isin = defaultdict(dict)
    for day, (quoted, _) in identity.items():
        for isin, _ in quoted.values():
            if isin in relevant:
                observations_by_isin[isin][day] = prices[isin][day]
    keys = {isin: anchor_by_isin.get(isin, isin) for isin in observations_by_isin}
    data = {
        keys[isin]: study.w.prepare_symbol_series(list(bars.values()))
        for isin, bars in observations_by_isin.items()
    }
    symbols = {
        symbol: (isin, industry_by_isin.get(isin, "Unclassified"), "EQ")
        for isin, symbol in keys.items()
    }
    days = [day for day in identity if study.START <= day <= study.END]
    return (
        (data, report_cross, {s: v[1] for s, v in symbols.items()}, None, days),
        symbols,
        keys,
    )


def sparse_membership_schedule(  # noqa: C901 - dated membership and exact quote admission
    panel,
    keys,
    anchored,
    anchor_day,
    identity,
    windows,
    *,
    derived=None,
    membership_audit=None,
    published_states=None,
    official_rosters=None,
):
    data, cross, sectors, _, days = panel
    states = defaultdict(dict)
    for ticker, start, end, member, _ in windows:
        for day in identity:
            if start <= day < end:
                states[day][ticker] = member
    anchors = {v[0] for v in anchored.values()}
    scheduled, blocked, coverage, ticker_coverage = {}, {}, [], defaultdict(Counter)
    for day, (quoted, known) in identity.items():
        daily_series = dict(quoted.values())
        snapshot = derived.snapshot_for(day) if derived is not None else None
        use_derived = snapshot is not None and day != anchor_day
        changes = (
            states.get(day, {}) if published_states is None else published_states[day]
        )
        dated_roster = (
            official_rosters.get(day) if official_rosters is not None else None
        )
        if dated_roster is not None:
            positive, base = set(), dated_roster.copy()
        elif use_derived:
            positive = set(snapshot.members)
            base = set()
        elif day == anchor_day:
            positive = set(anchored)
            base = set(anchors)
        else:
            positive = {ticker for ticker, active in changes.items() if active}
            base = anchors - {
                known.get(ticker) for ticker, active in changes.items() if not active
            }
            # An observed different ISIN for a current-snapshot ticker is
            # never silently replaced by tomorrow's security.
            base -= {
                v[0]
                for ticker, v in anchored.items()
                if ticker in known and known[ticker] != v[0]
            }
        bound = {ticker: known[ticker] for ticker in positive if ticker in known}
        if day != anchor_day:
            base |= set(bound.values())
        eligible = frozenset(
            keys[isin]
            for isin in base
            if isin in keys and daily_series.get(isin) == "EQ"
        )
        scheduled[day] = SimpleNamespace(members=eligible)
        if study.START <= day <= study.END:
            blocked[day] = data.keys() - eligible
            if membership_audit is not None:
                membership_audit[day] = (
                    "anchor" if day == anchor_day else "dated_notice",
                    eligible & {keys[isin] for isin in bound.values() if isin in keys},
                )
            for ticker in positive:
                count = ticker_coverage[ticker]
                isin = bound.get(ticker)
                count["positive_member_sessions"] += 1
                count["sessions_with_identity"] += isin is not None
                count["sessions_with_eq_quote"] += daily_series.get(isin) == "EQ"
                count["sessions_with_be_quote"] += daily_series.get(isin) == "BE"
            coverage.append(
                {
                    "session": str(day),
                    "derived_list_used": use_derived,
                    "official_list_anchor": day == anchor_day,
                    "positive_tickers": len(positive),
                    "positive_tickers_with_eq": sum(
                        daily_series.get(isin) == "EQ" for isin in bound.values()
                    ),
                    "eligible_with_eq": len(eligible),
                    "eq_ids_outside_anchor": len(
                        eligible - {keys[i] for i in anchors if i in keys}
                    ),
                }
            )
    return (
        (data, cross, sectors, SimpleNamespace(snapshot_for=scheduled.get), days),
        blocked,
        coverage,
        ticker_coverage,
    )


def historical_gap_marks(data, days, carry=False):
    # These are valuation-only overlays. Raw bars remain the sole fill source.
    marks = defaultdict(dict)
    for symbol, series in data.items():
        latest = 0.0
        for day in days:
            bar_index = series.date_to_idx.get(day)
            if bar_index is not None:
                latest = series.bars[bar_index].close
            elif latest:
                marks[day][symbol] = latest if carry else 0.0
    return marks


def historical_verified_actions(
    root, panel, symbols, sessions, *, retained_before=None
):
    action_prices = {
        symbols[s][0]: series.date_to_idx for s, series in panel[0].items()
    }
    actions, _, revisions, _ = match_retained_actions(
        root, symbols, action_prices, sessions, retained_before=retained_before
    )
    # The ordinary action matcher prioritizes a notice's ISIN when it exists
    # in the panel. In a historical panel that can be the older listing.
    # Validate the issuer-specific exceptions against their already pinned
    # trading identities, then apply each verified entitlement once.
    key_by_isin = {v[0]: k for k, v in symbols.items()}
    overrides = {
        name: key_by_isin[isin]
        for name, _, _, isin, *_ in BONUS_IDENTITY_EVIDENCE
        if isin in key_by_isin
    }
    override_symbols = {name: symbols[key] for name, key in overrides.items()}
    verified, unresolved, _, audit = match_retained_actions(
        root, override_symbols, action_prices, sessions, retained_before=retained_before
    )
    subset = ({name: panel[0][key] for name, key in overrides.items()}, *panel[1:])
    locks, accepted = verified_bonus_exceptions(
        subset, override_symbols, verified, unresolved, revisions, audit
    )
    for row in accepted:
        day = date.fromisoformat(row["ex_date"])
        name = row["symbol"]
        holding_key = overrides[name]
        old_name = key_by_isin.get(row["notice_isin"])
        if old_name and old_name != holding_key:
            actions[day].pop(old_name, None)
        actions[day][holding_key] = verified[day][name]
    return (
        actions,
        {day: {overrides[name] for name in names} for day, names in locks.items()},
        accepted,
    )


def official_nifty500_price_responses(responses, *, warmup=False):
    """Verify retained exchange responses before admitting a single observation."""
    quotes = {}
    for response in responses:
        raw = response["raw_response"].encode()
        if (
            not response["url"].startswith(
                "https://www.nseindia.com/api/historicalOr/indicesHistory?"
            )
            or hashlib.sha256(raw).hexdigest() != response["sha256"]
        ):
            raise ValueError("official benchmark response provenance mismatch")
        data = json.loads(raw)["data"]
        aliases = {"NIFTY 500", "CNX 500"}
        if warmup:
            aliases.add("S&P CNX 500")
            start, stop = (
                date.fromisoformat(response["start"]),
                date.fromisoformat(response["end"]),
            )
            expected_query = {
                "indexType": ["NIFTY 500"],
                "from": [start.strftime("%d-%m-%Y")],
                "to": [stop.strftime("%d-%m-%Y")],
            }
            if (
                parse_qs(urlsplit(response["url"]).query) != expected_query
                or not data
                or response["row_count"] != len(data)
            ):
                raise ValueError(
                    "price prehistory request or reported coverage differs"
                )
        for row in data:
            if row["EOD_INDEX_NAME"].upper() not in aliases:
                raise ValueError("official response contains a different benchmark")
            day = datetime.strptime(row["EOD_TIMESTAMP"], "%d-%b-%Y").date()
            if warmup and not start <= day <= stop:
                raise ValueError(
                    "index prehistory close outside the official request window"
                )
            close = float(row["EOD_CLOSE_INDEX_VAL"])
            if day in quotes or not isfinite(close) or close <= 0:
                raise ValueError("duplicate or invalid official index closing value")
            quotes[day] = close
    return quotes


def official_nifty500_price(
    days, source, *, allowed_extra=frozenset({date(2020, 7, 13)})
):
    """Admit the official price index on exactly the observed replay grid."""
    quotes = official_nifty500_price_responses(json.loads(source.read_bytes()))
    supplement = source.with_name("official_nifty500_special_session.json")
    payload = json.loads(supplement.read_text())
    raw = payload["raw_response"].encode()
    if (
        payload["url"]
        != "https://nsearchives.nseindia.com/content/indices/ind_close_all_02032024.csv"
        or hashlib.sha256(raw).hexdigest() != payload["sha256"]
    ):
        raise ValueError("special session record provenance mismatch")
    rows = [
        r
        for r in csv.DictReader(io.StringIO(raw.decode()))
        if r["Index Name"].upper() == "NIFTY 500"
    ]
    if len(rows) != 1:
        raise ValueError("ambiguous special-session price")
    day = datetime.strptime(rows[0]["Index Date"], "%d-%m-%Y").date()
    close = float(rows[0]["Closing Index Value"])
    if day != date(2024, 3, 2) or day in quotes or not isfinite(close) or close <= 0:
        raise ValueError("invalid special-session close")
    quotes[day] = close
    missing, extra = set(days) - quotes.keys(), quotes.keys() - set(days)
    if missing or extra != allowed_extra:
        raise ValueError(
            f"unexpected benchmark coverage: {sorted(missing)} missing, {sorted(extra)} extra"
        )
    return quotes


def official_nifty500_total_return(
    days, source, *, allowed_extra=frozenset({date(2020, 7, 13)})
):
    """Admit the official gross return index with exact scored-session coverage."""
    quotes = {}
    for response in json.loads(source.read_bytes()):
        raw = response["raw_response"].encode()
        if (
            response["url"]
            != "https://www.niftyindices.com/BackPage/getTotalReturnIndexString"
            or hashlib.sha256(raw).hexdigest() != response["sha256"]
        ):
            raise ValueError("official total-return response provenance mismatch")
        start = datetime.strptime(response["start"], "%d-%b-%Y").date()
        end = datetime.strptime(response["end"], "%d-%b-%Y").date()
        rows = json.loads(raw)
        if response["row_count"] != len(rows):
            raise ValueError("total-return response count mismatch")
        for row in rows:
            if row["Index Name"].upper() != "NIFTY 500":
                raise ValueError(
                    "official total-return response contains a different index"
                )
            day = datetime.strptime(row["Date"], "%d %b %Y").date()
            close = float(row["TotalReturnsIndex"])
            if (
                not start <= day <= end
                or day in quotes
                or not isfinite(close)
                or close <= 0
            ):
                raise ValueError(
                    "duplicate, out-of-window or invalid total-return index level"
                )
            quotes[day] = close
    missing, extra = set(days) - quotes.keys(), quotes.keys() - set(days)
    if missing or extra != allowed_extra:
        raise ValueError(
            f"unexpected total-return coverage: {sorted(missing)} missing, {sorted(extra)} extra"
        )
    return [quotes[day] for day in days]


def rolling_benchmark_excess(days, nav, index):
    """Close-to-close return differences over roughly three calendar years."""
    extremes = []
    for stop, day in enumerate(days):
        if day.year - days[0].year < 3:
            continue
        try:
            anniversary = day.replace(year=day.year - 3)
        except ValueError:
            anniversary = day.replace(year=day.year - 3, day=28)
        start = bisect_right(days, anniversary) - 1
        if start >= 0:
            years = (day - days[start]).days / 365.2425
            extremes.append(
                100
                * (
                    (nav[stop] / nav[start]) ** (1 / years)
                    - (index[stop] / index[start]) ** (1 / years)
                )
            )
    span = (days[-1] - days[0]).days + 1
    return {
        "benchmark": rotation.summary(index, span),
        "portfolio_aligned": rotation.summary(nav, span),
        "windows": len(extremes),
        "min_excess_cagr_pp": min(extremes),
        "median_excess_cagr_pp": statistics.median(extremes),
        "positive_excess_pct": 100 * sum(x > 0 for x in extremes) / len(extremes),
    }


def minimum_filing_rank_names(opportunities, *, three_year):
    """The 80% or 20% gate, rounded upward with the common 10-name floor."""
    fifths = 4 if three_year else 1
    return max(10, (fifths * opportunities + 4) // 5)


def quality_rank_arms(momentum, sectors, quality):
    """Rank on a common evidenced cohort after a predeclared coverage check."""
    eligible = {name: quality[name] for name in momentum if name in quality}
    if len(eligible) < minimum_filing_rank_names(len(momentum), three_year=True):
        return None
    roe = rotation.percentiles({name: row[0] for name, row in eligible.items()})
    stable = rotation.percentiles({name: row[1] for name, row in eligible.items()})
    strength = rotation.percentiles(
        {name: row[2] for name, row in eligible.items() if row[2] is not None}
    )
    rank = {
        name: (roe[name] + stable[name] + strength.get(name, 0.5)) / 3
        for name in eligible
    }
    matched = {name: momentum[name] for name in eligible}
    industry = rotation.peer_relative_rank(matched, sectors)
    return {
        "matched_momentum": matched,
        "quality": rank,
        "combined": {name: (rank[name] + industry[name]) / 2 for name in eligible},
    }


def single_year_quality_rank(momentum, roe):
    """Keep the full baseline cohort and move only names with verified ROE."""
    evidenced = {name: roe[name] for name in momentum if name in roe}
    if len(evidenced) < minimum_filing_rank_names(len(momentum), three_year=False):
        return None
    baseline = rotation.percentiles(momentum)
    quality = rotation.percentiles(evidenced)
    return {
        name: score + 0.20 * (quality.get(name, 0.5) - 0.5)
        for name, score in baseline.items()
    }


def write_filing_rank_opportunities(featured, raw, orders, symbols, quotes, output):
    """Export pre-allocation filing keys and rank events, independent of returns."""
    rows = []
    for i in orders:
        day = featured[-1][i]
        by_isin = defaultdict(list)
        for ticker, (isin, series) in quotes[day][0].items():
            if series == "EQ":
                by_isin[isin].append(ticker)

        def capture(key, momentum, groups, rank_day, by_isin=by_isin):
            for name in momentum:
                isin = symbols[name][0]
                tickers = sorted(by_isin[isin])
                rows.append(
                    {
                        "date": str(rank_day),
                        "rank": key,
                        "isin": isin,
                        "ticker": tickers[0] if len(tickers) == 1 else "",
                        "classification": groups.get(name, "Unclassified"),
                    }
                )
            return momentum

        rotation.targets(featured, i, raw_series=raw, rank_overlay=capture)
    study.write_csv(output, rows)


def filing_source_periods(inventory, ticker):  # noqa: C901 - independent listing formats
    """Return optimistic fiscal-end and known-public-time pairs, without scores."""
    periods = {"dated_attachments": set(), "official_metadata": set()}
    digests = {}
    for endpoint in ("annual_pdf", "annual_xbrl", "legacy"):
        if not re.fullmatch(r"[A-Z0-9][A-Z0-9.&_-]{0,31}", ticker):
            break
        path = inventory / endpoint / f"{ticker}.json"
        if not path.is_file():
            continue
        packet = json.loads(path.read_bytes())
        if packet["status"] != 200:
            continue
        text = packet["raw_response"]
        digest = hashlib.sha256(text.encode()).hexdigest()
        if digest != packet["sha256"]:
            raise ValueError("filing ceiling listing failed digest verification")
        digests[endpoint] = digest
        data = json.loads(text)
        if endpoint != "legacy":
            data = data["data"]
        for row in data:
            if endpoint == "legacy":
                if (row.get("symbol"), row.get("audited"), row.get("consolidated")) != (
                    ticker,
                    "Audited",
                    "Consolidated",
                ):
                    continue
                published = public_filing_time(
                    row.get("exchdisstime"), row.get("broadCastDate")
                )
                if published is None:
                    continue
                start, end = (
                    datetime.strptime(row[k], "%d-%b-%Y").date()
                    for k in ("fromDate", "toDate")
                )
                if not 360 <= (end - start).days <= 370 or end > published.date():
                    continue
                dated_ends = (end,)
                urls = (row.get("xbrl"), row.get("resultDetailedDataLink"))
            else:
                if (
                    endpoint == "annual_xbrl"
                    and row.get("submission_type") != "Consolidated"
                ):
                    continue
                published = public_filing_time(
                    row.get("disseminationDateTime"), row.get("broadcast_dttm")
                )
                year = int(row["toYr"])
                if published is None or year > published.year:
                    continue
                # Assume the latest possible year-end for staleness and include
                # the preceding fiscal comparative optimistically. This is a ceiling only.
                dated_ends = (
                    min(date(year, 12, 31), published.date()),
                    date(year - 1, 12, 31),
                )
                urls = (row.get("fileName"),)
            attach = any(
                urlsplit(str(url)).hostname in ALLOWED_XBRL_HOSTS
                and urlsplit(str(url)).scheme == "https"
                and urlsplit(str(url))
                .path.casefold()
                .endswith((".xml", ".pdf", ".zip"))
                for url in urls
                if url
            )
            for end in dated_ends:
                periods["official_metadata"].add((end, published))
                if attach:
                    periods["dated_attachments"].add((end, published))
    return periods, digests


def filing_ceiling(source_csv, inventory, output):  # noqa: C901 - per-rank bounds and frequency census
    """Measure recoverability on exact rank denominators before retrieving files."""
    ranks = defaultdict(list)
    with source_csv.open(newline="") as stream:
        for row in csv.DictReader(stream):
            ranks[date.fromisoformat(row["date"]), row["rank"]].append(row)
    symbols = {
        row["ticker"] for event in ranks.values() for row in event if row["ticker"]
    }
    evidence = {
        ticker: filing_source_periods(inventory, ticker) for ticker in sorted(symbols)
    }
    by_year = defaultdict(Counter)
    priority = defaultdict(Counter)
    limiting_events = {}
    clock = timezone(timedelta(hours=5, minutes=30))
    for (day, key), candidates in sorted(ranks.items()):
        if day.year > 2022:
            continue
        annual = by_year[day.year]
        count = len(candidates)
        annual["rank_events"] += 1
        annual["opportunities"] += count
        single_min = minimum_filing_rank_names(count, three_year=False)
        triple_min = minimum_filing_rank_names(count, three_year=True)
        same = Counter()
        for candidate in candidates:
            ticker = candidate["ticker"]
            priority[day.year][ticker] += 1
            if not ticker:
                annual["unknown_quote_ticker"] += 1
                continue
            for source, dated in evidence[ticker][0].items():
                available = [
                    end
                    for end, published in dated
                    if published <= datetime.combine(day, time(15, 30), tzinfo=clock)
                ]
                if not available or (day - max(available)).days > 550:
                    continue
                same[f"{source}_single"] += 1
                years = {end.year for end in available}
                year = max(years)
                classified = candidate["classification"].strip().casefold() not in {
                    "",
                    "unknown",
                    "unclassified",
                }
                if classified and {year, year - 1, year - 2} <= years:
                    same[f"{source}_triple"] += 1
        annual.update(same)
        for source in ("dated_attachments", "official_metadata"):
            for arm, minimum in (("single", single_min), ("triple", triple_min)):
                label = f"{source}_{arm}"
                available = same[label]
                annual[f"{label}_passing_ranks"] += available >= minimum
                annual[f"{label}_min_extra_observations"] += max(0, minimum - available)
                if available < minimum:
                    limiting_events.setdefault(
                        f"{day.year}_{label}",
                        {
                            "date": str(day),
                            "rank": key,
                            "observed_candidates": count,
                            "optimistic_available": available,
                            "required": minimum,
                        },
                    )
    output.write_text(
        json.dumps(
            {
                "input_sha256": hashlib.sha256(source_csv.read_bytes()).hexdigest(),
                "listing_set_sha256": hashlib.sha256(
                    json.dumps(
                        {k: v[1] for k, v in evidence.items()}, sort_keys=True
                    ).encode()
                ).hexdigest(),
                "annual": {year: dict(row) for year, row in sorted(by_year.items())},
                "first_limiting_events": limiting_events,
                "rank_frequency": {
                    year: sorted(counts.items(), key=lambda row: (-row[1], row[0]))
                    for year, counts in sorted(priority.items())
                },
            },
            indent=2,
        )
        + "\n"
    )


def filing_gate_recheck(source_csv, inventory, ledger, market, output):  # noqa: C901 - audit on retained rank candidates
    by_isin = defaultdict(set)
    structured = inventory / "verified-filings"
    for manifest in sorted(structured.glob("*/fetch-manifest.json")):
        for fact in retained_annual_quality(structured, manifest.parent.name):
            by_isin[fact.isin].add(fact)
    supplemental = retained_pdf_quality(ledger, inventory, market)
    for facts in supplemental.values():
        for fact in facts:
            by_isin[fact.isin].add(fact)
    filings = {isin: tuple(facts) for isin, facts in by_isin.items()}
    ranks = defaultdict(list)
    with source_csv.open(newline="") as stream:
        for row in csv.DictReader(stream):
            ranks[date.fromisoformat(row["date"]), row["rank"]].append(row)
    years = defaultdict(Counter)
    clock = timezone(timedelta(hours=5, minutes=30))
    for (day, _), candidates in sorted(ranks.items()):
        cutoff = datetime.combine(day, time(15, 30), tzinfo=clock)
        counts = years[day.year]
        counts["ranks"] += 1
        counts["opportunities"] += len(candidates)
        single, triple = 0, 0
        for row in candidates:
            isin = row["isin"]
            facts = filings.get(isin)
            if not facts:
                continue
            single += point_in_time_roe(facts, isin, cutoff) is not None
            group = row["classification"].strip().casefold()
            if group in {"", "unknown", "unclassified"}:
                continue
            _, quality = explain_point_in_time_quality(
                facts,
                isin,
                cutoff,
                financial=any(s in group for s in ("financial", "bank", "insurance")),
            )
            triple += quality is not None
        counts["single_available"] += single
        counts["triple_available"] += triple
        counts["single_passing"] += single >= minimum_filing_rank_names(
            len(candidates), three_year=False
        )
        counts["triple_passing"] += triple >= minimum_filing_rank_names(
            len(candidates), three_year=True
        )
    single_years = [
        year
        for year, row in sorted(years.items())
        if row["ranks"] <= 2 * row["single_passing"]
    ]
    output.write_text(
        json.dumps(
            {
                "rank_csv_sha256": hashlib.sha256(source_csv.read_bytes()).hexdigest(),
                "ledger_sha256": hashlib.sha256(ledger.read_bytes()).hexdigest(),
                "reviewed_pdf_claims": sum(map(len, supplemental.values())),
                "distinct_annual_sets_across_isins": sum(map(len, filings.values())),
                "by_year": {
                    year: dict(counts) for year, counts in sorted(years.items())
                },
                "single_year_gate": len(single_years) >= 4 and min(single_years) < 2020,
                "single_qualifying_years": single_years,
                "three_year_gate": bool(years)
                and all(
                    row["ranks"] == row["triple_passing"] for row in years.values()
                ),
            },
            indent=2,
        )
        + "\n"
    )


def study_quality_orders(featured, raw, orders, identities, filings):  # noqa: C901, PLR0912, PLR0915 - matched ranks and evidence census
    """Audit rank opportunities separately from trades and exclude missing data."""
    cohort = defaultdict(set)
    for issuer in filings.values():
        for fact in issuer:
            cohort[fact.isin].add(fact)
    by_isin = {isin: tuple(facts) for isin, facts in cohort.items()}
    # Filing records are joined to the replay's exact ISIN before calculating
    # each prior-close score. Current company ratios are not admissible.
    clock = timezone(timedelta(hours=5, minutes=30))
    availability = defaultdict(Counter)
    sources_needed = defaultdict(Counter)
    triple_isins = {
        isin
        for isin, facts in by_isin.items()
        if len({row.period_end for row in facts}) >= 3
    }
    triple_traces = defaultdict(Counter)
    single_year_orders = {}
    target_arms = ("matched_momentum", "quality", "combined")
    candidate_orders = {arm: {} for arm in target_arms}

    for i in orders:
        day = featured[-1][i]
        cutoff = datetime.combine(day, time(15, 30), tzinfo=clock)
        quality = {}
        roe = {}
        reasons = {}
        for name in featured[0]:
            group = featured[2].get(name, "").strip().casefold()
            if name not in identities:
                reasons[name] = "IDENTITY_NOT_VERIFIED"
                continue
            isin = identities[name][0]
            if not (available_facts := by_isin.get(isin)):
                reasons[name] = "NO_FACTS_FOR_HISTORICAL_ISIN"
                continue
            single = point_in_time_roe(available_facts, isin, cutoff)
            if single is not None:
                roe[name] = single
            if group in {"unknown", "unclassified", ""}:
                reasons[name] = "CLASSIFICATION_UNKNOWN"
                continue
            reason, facts = explain_point_in_time_quality(
                available_facts,
                isin,
                cutoff,
                financial=(
                    "financial" in group or "bank" in group or "insurance" in group
                ),
            )
            reasons[name] = reason
            if facts is not None:
                quality[name] = facts
        date_scores = {}
        overlay_scores = {}

        def audit(
            key,
            momentum,
            sectors,
            rank_day,
            quality=quality,
            date_scores=date_scores,
            reasons=reasons,
            roe=roe,
            overlay_scores=overlay_scores,
        ):
            if not momentum:
                date_scores[key], overlay_scores[key] = None, None
                return momentum
            row = availability[rank_day.year]
            row["rank_dates"] += 1
            row["momentum_opportunities"] += len(momentum)
            age_group = "2015–2019" if rank_day.year < 2020 else "2020–2026"
            for name in momentum:
                reason = reasons[name]
                row[f"triple_{reason}"] += 1
                if reason != "AVAILABLE":
                    sources_needed[age_group][name] += 1
                if name in identities and identities[name][0] in triple_isins:
                    triple_traces[name][reason] += 1
            row["quality_opportunities"] += len(quality.keys() & momentum.keys())
            row["single_year_opportunities"] += len(roe.keys() & momentum.keys())
            overlay_scores[key] = single_year_quality_rank(momentum, roe)
            if overlay_scores[key] is not None:
                row["single_year_covered_rank_dates"] += 1
            arms = quality_rank_arms(momentum, sectors, quality)
            if momentum and arms is None:
                row["blocked_rank_dates"] += 1
            date_scores[key] = arms
            return momentum

        rotation.targets(featured, i, raw_series=raw, rank_overlay=audit)
        single_year_orders[i] = dict(orders[i])
        for key, scores in overlay_scores.items():
            if scores is None:
                continue
            scale = 0.5 if key == "breadth" and featured[1][4][day] < 50 else 1.0
            names = rotation.choose(
                sorted(scores, key=lambda name: (-scores[name], name)), featured[2]
            )
            single_year_orders[i][key] = dict.fromkeys(names, scale / 10)
            if single_year_orders[i][key] != orders[i][key]:
                availability[day.year]["single_year_changed_ranks"] += 1
        for arm in target_arms:
            book = {}
            for key, scored in date_scores.items():
                weights = orders[i][key]
                scale = 0.5 if key == "breadth" and featured[1][4][day] < 50 else 1.0
                if scored is None:
                    book[key] = {} if weights else weights
                    continue
                scores = scored[arm]
                selected = rotation.choose(
                    sorted(scores, key=lambda name: (-scores[name], name)), featured[2]
                )
                book[key] = dict.fromkeys(selected, scale / 10)
            candidate_orders[arm][i] = book

    blocked = sum(year["blocked_rank_dates"] for year in availability.values())
    overlay_years = [
        year
        for year, row in sorted(availability.items())
        if 2 * row["single_year_covered_rank_dates"] >= row["rank_dates"] > 0
    ]
    overlay_available = len(overlay_years) >= 4 and min(overlay_years) < 2020
    report = {
        "threshold": "At least 80% and 10 verified eligible names in every nonempty Fast/Breadth rank",
        "status": "INSUFFICIENT_POINT_IN_TIME_COVERAGE" if blocked else "AVAILABLE",
        "annual": {
            year: dict(summary) for year, summary in sorted(availability.items())
        },
        "admitted_facts": sum(map(len, filings.values())),
        "issuers_with_facts": sum(bool(facts) for facts in filings.values()),
        "distinct_fiscal_periods_by_isin": dict(
            Counter(
                len({row.period_end for row in facts}) for facts in by_isin.values()
            )
        ),
        "three_period_isins": sorted(triple_isins),
        "three_period_replay_names": {
            name: {"isin": value[0], "stage_counts": dict(triple_traces[name])}
            for name, value in identities.items()
            if value[0] in triple_isins
        },
        "filing_recovery_priority": {
            label: counts.most_common(25) for label, counts in sources_needed.items()
        },
        "single_year_overlay": {
            "formula": "Baseline momentum midrank plus 0.20 times centered verified ROE midrank; missing facts leave baseline unchanged",
            "minimum_rank_coverage": "At least 10 names and 20% per rank; other ranks use baseline",
            "study_gate": "Coverage on at least half of nonempty ranks in four calendar years, including at least one before 2020",
            "qualifying_years": overlay_years,
            "status": "AVAILABLE"
            if overlay_available
            else "INSUFFICIENT_HISTORICAL_COVERAGE",
        },
    }
    ready = {} if blocked else candidate_orders
    if overlay_available:
        ready["single_year_roe_overlay"] = single_year_orders
    return report, ready


def peak_drawdown_recovery(days, curve):
    """Locate the worst peak-to-trough episode and its next recovery, if any."""
    peak = best_peak = trough = 0
    depth = 0.0
    for at, nav in enumerate(curve):
        if nav >= curve[peak]:
            peak = at
        dd = 1 - nav / curve[peak]
        if dd > depth:
            best_peak, trough, depth = peak, at, dd
    date_at = [None, *map(str, days)]
    recovery = next(
        (i for i in range(trough + 1, len(curve)) if curve[i] >= curve[best_peak]),
        None,
    )
    return {
        "peak": date_at[best_peak],
        "trough": date_at[trough],
        "recovery": date_at[recovery] if recovery is not None else None,
        "trough_to_recovery_sessions": recovery - trough
        if recovery is not None
        else None,
        "peak_to_recovery_sessions": recovery - best_peak
        if recovery is not None
        else None,
        "max_drawdown_pct": 100 * depth,
    }


def downside_episodes(panel, curve, fills, actions, bps, gap_marks):
    """Attribute five distinct drawdowns, plus the longest and strongest recovery."""
    days = [None, *map(str, panel[-1])]
    episodes = return_quality.drawdown_episodes(curve)

    def depths(episode):
        return 1 - curve[episode[1]] / curve[episode[0]]

    if not episodes:
        return {"episodes_count": 0, "drawdowns": [], "strongest_recovery": None}
    longest = max(episodes, key=lambda e: (e[2] or len(curve) - 1) - e[0])
    recovered = [e for e in episodes if e[2] is not None]
    best = (
        max(recovered, key=lambda e: curve[e[2]] / curve[e[1]]) if recovered else None
    )
    selected = list(
        dict.fromkeys([*sorted(episodes, key=depths, reverse=True)[:5], longest])
    )
    if best is not None and best not in selected:
        selected.append(best)
    segments = [(start, trough) for start, trough, _ in selected]
    if best is not None:
        segments.append((best[1], best[2]))
    pnl = marked_loss_attribution(
        panel, curve, fills, actions, bps, gap_marks=gap_marks, segments=segments
    )["interval_pnl_inr"]

    def summarize_pnl(values, bounds):
        industries = defaultdict(float)
        for symbol, contribution in values.items():
            industries[panel[2][symbol]] += contribution
        a, z = bounds
        if abs(sum(values.values()) - (curve[z] - curve[a])) > 0.01:
            raise ValueError("drawdown interval does not reconcile to NAV")
        return {
            "nav_change_inr": curve[z] - curve[a],
            "by_industry_inr": dict(industries),
            "by_symbol_inr": values,
        }

    return {
        "episodes_count": len(episodes),
        "drawdowns": [
            {
                "peak": days[a],
                "trough": days[t],
                "recovered": days[z] if z is not None else None,
                "drawdown_pct": 100 * depths((a, t, z)),
                "trough_to_recovery_sessions": z - t if z is not None else None,
                "peak_to_recovery_sessions": z - a if z is not None else None,
                "is_longest": (a, t, z) == longest,
                **summarize_pnl(values, (a, t)),
            }
            for (a, t, z), values in zip(selected, pnl[: len(selected)], strict=True)
        ],
        "strongest_recovery": {
            "trough": days[best[1]],
            "recovered": days[best[2]],
            "gain_pct": 100 * (curve[best[2]] / curve[best[1]] - 1),
            **summarize_pnl(pnl[-1], (best[1], best[2])),
        }
        if best is not None
        else None,
    }


def tri_attribution(daily, index, regimes, bps):
    """Link daily active returns to additive log points over matched closes."""
    totals = defaultdict(Counter)
    fee_rate = bps / 20000
    for i in range(1, len(daily)):
        before, after = daily[i - 1], daily[i]
        invested = before["invested"] / (before["cash"] + before["invested"])
        market = index[i] / index[i - 1] - 1
        account = after["nav"] / before["nav"] - 1
        fee = -after["fees"] / before["nav"]
        reserve = -fee_rate * (after["invested"] - before["invested"]) / before["nav"]
        cash = -(1 - invested) * market
        stock = account - fee - reserve - invested * market
        active = account - market
        log_active = log1p(account) - log1p(market)
        scale = log_active / active if abs(active) > 1e-12 else 1 / (1 + market)
        for key in ("all", regimes[date.fromisoformat(after["day"])]):
            totals[key].update(
                {
                    "sessions": 1,
                    "prior_invested_sum": invested,
                    "cash_log_points": cash * scale * 100,
                    "invested_residual_log_points": stock * scale * 100,
                    "modeled_fill_cost_log_points": fee * scale * 100,
                    "liquidation_reserve_log_points": reserve * scale * 100,
                    "active_log_points": log_active * 100,
                    "tri_log_points": log1p(market) * 100,
                }
            )
    for values in totals.values():
        components = sum(
            v
            for k, v in values.items()
            if k
            in {
                "cash_log_points",
                "invested_residual_log_points",
                "modeled_fill_cost_log_points",
                "liquidation_reserve_log_points",
            }
        )
        if abs(components - values["active_log_points"]) > 1e-8:
            raise ValueError("TRI attribution failed to reconcile")
        values["mean_prior_invested_pct"] = (
            100 * values.pop("prior_invested_sum") / values["sessions"]
        )
    return {key: dict(value) for key, value in totals.items()}


def audit_downside_reentry(featured, events, fills):
    """Measure post-exit rebounds and what it cost to buy the same sleeve again."""
    data, _, _, _, days = featured
    grid = {day: i for i, day in enumerate(days)}
    buys = defaultdict(list)
    for day, _, symbol, side, _, _, _, sleeve in sorted(fills):
        if side == "BUY":
            buys[symbol, int(sleeve)].append(day)
    for event in events:
        exit_day = date.fromisoformat(event["exit"])
        symbol = event["symbol"]
        series = data[symbol]
        at = grid[exit_day]
        buy_dates = buys[symbol, event["sleeve"]]
        after = bisect_right(buy_dates, exit_day)
        reentry = buy_dates[after] if after < len(buy_dates) else None
        event["reentry"] = str(reentry) if reentry is not None else None
        event["sessions_to_reentry"] = (
            grid[reentry] - at if reentry is not None else None
        )
        exit_open = series.bars[series.date_to_idx[exit_day]].open
        event["reentry_price_change_pct"] = (
            100 * (series.bars[series.date_to_idx[reentry]].open / exit_open - 1)
            if reentry is not None
            else None
        )
        horizon = days[at + 5 : at + 6]
        event["held_five_more_sessions_pct"] = (
            100 * (series.bars[series.date_to_idx[horizon[0]]].close / exit_open - 1)
            if horizon and all(d in series.date_to_idx for d in days[at : at + 6])
            else None
        )
    return events


def audit_allocation_cash(events, breadth, regimes):
    """Partition observed post-open sleeve cash. Apply overlapping buckets in order."""
    groups = defaultdict(Counter)
    for event in events:
        if event["opening"] is None:
            continue
        day = date.fromisoformat(event["review"])
        target = 0.5 if breadth[day] < 50 else 1.0
        available = event["post_open_cash_inr"]
        split = {}
        for key, amount in (
            ("breadth_reserve", (1 - target) * event["nav_inr"]),
            (
                "empty_slots",
                max(0, target - event["target_weight_sum"]) * event["nav_inr"],
            ),
            ("missed_buy_reserve", sum(event["missed_buy_reserve_inr"].values())),
            ("same_open_sale_proceeds", event["net_open_sales_inr"]),
            ("buy_price_improvement", event["opening_price_improvement_inr"]),
        ):
            split[key] = min(available, amount)
            available -= split[key]
        split["unassigned"] = available
        event["cash_split_inr"] = split
        for cohort in ("all", regimes[day]):
            groups[cohort].update(
                {
                    **split,
                    "reviews": 1,
                    "review_nav_inr": event["nav_inr"],
                    "post_open_cash_inr": event["post_open_cash_inr"],
                    "rank_sensitive_reviews": event["differing_review"],
                    "rank_sensitive_order_rows": event["differing_order_quantities"],
                    "cash_clipped_at_limit_inr": event["cash_clipped_at_limit_inr"],
                    "buy_demand_after_buffer_inr": event["buy_demand_after_buffer_inr"],
                    "demand_removed_by_rounding_inr": event[
                        "demand_removed_by_rounding_inr"
                    ],
                    "demand_removed_by_buffer_inr": event[
                        "demand_removed_by_buffer_inr"
                    ],
                    "missing_target_close_inr": event["missing_target_close_inr"],
                }
            )
    return {key: dict(value) for key, value in groups.items()}


def retained_current_industry_labels(root, official_bodies):
    """For a retained projection, admit its bound rows, never the full CSV retrospectively."""
    archive = root / ".current-industry-classification-v1"
    for marker_path in sorted(archive.glob("completion-*.json")):
        match = re.fullmatch(r"completion-([0-9a-f]{64})\.json", marker_path.name)
        if match is None:
            continue
        identity = match[1]
        marker = json.loads(marker_path.read_bytes())
        receipt_bytes = (archive / f"retained-{identity}.json").read_bytes()
        snapshot_bytes = (archive / f"snapshot-{identity}.json").read_bytes()
        receipt = json.loads(receipt_bytes)
        projected = json.loads(snapshot_bytes)
        known = datetime.fromisoformat(receipt["known_at"])
        sha = receipt["artifact_sha256"]
        source = official_bodies[sha]
        if (
            marker["snapshot_identity_sha256"] != identity
            or marker["receipt_sha256"] != hashlib.sha256(receipt_bytes).hexdigest()
            or hashlib.sha256(snapshot_bytes).hexdigest() != identity
            or receipt["snapshot_identity_sha256"] != identity
            or hashlib.sha256((archive / f"raw-{sha}.csv").read_bytes()).hexdigest()
            != sha
            or marker["known_at"] != receipt["known_at"]
            or known.utcoffset() is None
            or receipt["private_rows"] != projected["private_rows"]
        ):
            raise ValueError("retained current industry evidence does not reconcile")
        labels = {
            r["isin"]: r["industry"]
            for r in receipt["private_rows"]
            if r["exchange"] == "NSE"
        }
        if any(source.get(isin) != label for isin, label in labels.items()):
            raise ValueError(
                "retained industry projection differs from the verified official source"
            )
        yield (
            known,
            labels,
            {
                "kind": "completed_industry_projection",
                "path": str(marker_path.relative_to(root)),
                "observed_at": str(known),
                "source_sha256": sha,
                "snapshot_sha256": identity,
                "classified_isins": len(labels),
            },
        )


def retained_industry_history(root, snapshots):  # noqa: C901 - verify the retained source formats separately
    """Separate dated published mapping evidence from proved download times."""
    archive = root / "universe_snapshots"
    receipts = defaultdict(list)
    sources = []
    bodies = {}
    for label, (symbols, meta) in snapshots.items():
        labels = {
            isin: industry
            for isin, industry, _ in symbols.values()
            if rotation.has_industry_label(industry)
        }
        observed = datetime.fromisoformat(meta["retrieved_at"])
        for isin, industry in labels.items():
            receipts[isin].append((observed, industry))
        sources.append(
            {
                "kind": "official_snapshot_receipt",
                "universe": label,
                "observed_at": str(observed),
                "classified_isins": len(labels),
                "source_sha256": meta["sha256"],
            }
        )

    accepted_urls = {
        f"https://nsearchives.nseindia.com/content/indices/ind_{label}list.csv"
        for label in ("nifty50", "niftynext50", "nifty100", "nifty200", "nifty500")
    }
    accepted = set()
    rejected = Counter()
    for manifest in sorted(
        (root / "daily-capture").rglob("official-selection-responses.json")
    ):
        for row in json.loads(manifest.read_bytes()):
            url = row.get("request_url")
            filename = row.get("body_file", "")
            if (
                url not in accepted_urls
                or row.get("response_url") != url
                or row.get("status") != 200
            ):
                rejected["nonofficial_or_unsuccessful"] += 1
                continue
            if not re.fullmatch(r"official-selection-\d+\.csv", filename):
                rejected["invalid_retained_filename"] += 1
                continue
            path = manifest.parent / filename
            if not path.is_file() or path.is_symlink():
                rejected["unavailable_body"] += 1
                continue
            data = path.read_bytes()
            sha = hashlib.sha256(data).hexdigest()
            observed = datetime.fromisoformat(row["retrieved_at"])
            if sha != row.get("body_sha256") or observed.utcoffset() is None:
                rejected["digest_or_timestamp"] += 1
                continue
            key = (sha, observed)
            if key in accepted:
                continue
            accepted.add(key)
            labels = {
                r["ISIN Code"]: r["Industry"]
                for r in csv.DictReader(data.decode("utf-8-sig").splitlines())
                if _valid_isin(r.get("ISIN Code", ""))
                and rotation.has_industry_label(r.get("Industry"))
            }
            bodies[sha] = labels
            for isin, industry in labels.items():
                receipts[isin].append((observed, industry))
            sources.append(
                {
                    "kind": "official_response_receipt",
                    "url": url,
                    "path": str(manifest.relative_to(root)),
                    "observed_at": str(observed),
                    "source_sha256": sha,
                    "classified_isins": len(labels),
                }
            )

    dated = defaultdict(list)
    for path in archive.glob("sha256=*/snapshot.json"):
        payload = path.read_bytes()
        digest = hashlib.sha256(payload).hexdigest()
        if path.parent.name != "sha256=" + digest:
            raise ValueError("retained industry snapshot object digest mismatch")
        row = Nifty50UniverseSnapshotV1.from_canonical_json_bytes(payload)
        raw_labels = bodies.get(row.sector_release.removeprefix("sha256-"), {})
        labels = {stock.isin: stock.sector for stock in row.constituents}
        matches = {
            isin: label
            for isin, label in labels.items()
            if raw_labels.get(isin) == label
        }
        if len(matches) != len(labels):
            raise ValueError(
                "published sector snapshot differs from its retained official body"
            )
        when = max(row.sector_retrieved_at, row.sector_published_at)
        for isin, label in matches.items():
            dated[isin].append((when, row.effective_from, row.effective_to, label))
        sources.append(
            {
                "kind": "published_effective_snapshot",
                "universe": row.universe_id,
                "path": str(path.relative_to(root)),
                "published_at": str(row.sector_published_at),
                "observed_at": str(row.sector_retrieved_at),
                "effective_from": str(row.effective_from),
                "effective_to": str(row.effective_to),
                "sector_release": row.sector_release,
                "snapshot_sha256": digest,
                "classified_isins": len(matches),
            }
        )
    for seen, labels, descriptor in retained_current_industry_labels(root, bodies):
        for isin, label in labels.items():
            receipts[isin].append((seen, label))
        sources.append(descriptor)
    return receipts, dated, sources, dict(rejected)


def historical_industry_flags(isin, industry, day, hour, minute, receipts, dated):
    cutoff = datetime.combine(
        day, time(hour, minute), timezone(timedelta(hours=5, minutes=30))
    )
    labels = [
        label
        for seen, start, end, label in dated.get(isin, ())
        if seen <= cutoff and start <= day <= end
    ]
    captures = [
        (seen, label) for seen, label in receipts.get(isin, ()) if seen <= cutoff
    ]
    latest = max((seen for seen, _ in captures), default=None)
    captured_labels = {label for seen, label in captures if seen == latest}
    if len(set(labels)) > 1 or len(captured_labels) > 1:
        raise ValueError("simultaneous industry evidence conflicts")
    return {
        "dated_label_rows": bool(labels),
        "dated_label_matches": industry in labels,
        "receipt_seen_rows": bool(captured_labels),
        "receipt_label_matches": industry in captured_labels,
    }


def industry_sensitivity_accounts(  # noqa: C901 - audited rank, selection and fill scenarios
    root,
    snapshots,
    panel,
    featured,
    ranks,
    orders,
    symbols,
    membership_audit,
    actions,
    locks,
    blocked,
    marks,
    announced,
    report_cross,
):
    days, sectors = panel[-1], featured[2]
    receipts, dated, sources, rejected = retained_industry_history(root, snapshots)
    source = study.HERE / "nifty500_buffered_allocation_study.json"
    expected = {
        r["bps"]: r
        for r in json.loads(source.read_text())["results"]
        if r["arm"] == "industry_ranked_cash"
    }
    grouped = defaultdict(Counter)
    annual = defaultdict(Counter)
    coverage_cache = {}

    def record(mode, bps, stage, day, name, notional=0):
        isin, industry, _ = symbols[name]
        cutoff = (9, 15) if stage.startswith("fill_") else (15, 30)
        key = (isin, day, cutoff)
        if key not in coverage_cache:
            coverage_cache[key] = historical_industry_flags(
                isin, industry, day, *cutoff, receipts, dated
            )
        reason, supported = membership_audit[day]
        if name not in panel[3].snapshot_for(day).members:
            reason = "outside_overlay"
        elif name not in supported:
            reason = "snapshot_fallback"
        values = {
            "rows": 1,
            "missing_static_label_rows": not rotation.has_industry_label(industry),
            **coverage_cache[key],
            f"{reason}_rows": 1,
            "notional_inr": notional,
        }
        grouped[mode, bps, stage, day.year, isin, name, industry].update(values)
        annual[mode, bps, stage, day.year].update(values)

    results = []
    for mode in ("frozen", "missing_absolute", "strict_exclude"):
        strict = mode == "strict_exclude"
        groups = (
            sectors
            if mode == "frozen"
            else rotation.industry_sensitivity_map(sectors, strict=strict)
        )
        candidate_panel = (*featured[:2], groups, *featured[3:])

        def rank_overlay(key, momentum, classification, day, mode=mode, strict=strict):
            pool = (
                {s: value for s, value in momentum.items() if classification[s]}
                if strict
                else momentum
            )
            if key == "breadth":
                for name in pool:
                    record(mode, 0, "ranked", day, name)
            return rotation.peer_relative_rank(pool, classification)

        weights = {
            i: rotation.targets(
                candidate_panel, i, raw_series=panel[0], rank_overlay=rank_overlay
            )
            for i in orders
        }
        for i, targets in weights.items():
            if mode != "frozen" and sum(
                not rotation.has_industry_label(sectors[s]) for s in targets["breadth"]
            ) > (0 if strict else 2):
                raise ValueError("missing industry position cap failed")
            for name in targets["breadth"]:
                record(mode, 0, "selected", days[i], name)

        for bps in (25, 35, 50, 100):
            curve, fills = matrix_account(
                panel,
                candidate_panel,
                ranks,
                weights,
                "breadth_buffer",
                bps,
                1_000_000,
                actions,
                locks,
                entry_blocked=blocked,
                gap_marks=marks,
                announced_exits=announced,
                reserve_by_rank=True,
            )
            for day, _, name, side, qty, price, _, _ in fills:
                record(mode, bps, f"fill_{side.lower()}", day, name, qty * price)
            metrics, _ = summarize(
                panel,
                curve,
                fills,
                bps,
                report_cross,
                share_actions=actions,
                gap_marks=marks,
            )
            if mode == "frozen":
                for key in (
                    *practical_gates.METRICS,
                    "new_entries",
                    "closed_round_trips",
                    "turnover_inr",
                    "fees_inr",
                ):
                    if not isclose(
                        metrics[key], expected[bps][key], rel_tol=1e-10, abs_tol=1e-8
                    ):
                        raise ValueError(
                            f"industry sensitivity changed frozen {key} at {bps} bps"
                        )
            contributions = marked_loss_attribution(
                panel, curve, fills, actions, bps, gap_marks=marks
            )
            missing_pnl = {
                name: value
                for name, value in contributions["symbol_net_pnl_inr"].items()
                if not rotation.has_industry_label(sectors[name])
            }
            results.append(
                {
                    "mode": mode,
                    "bps": bps,
                    "ending_nav_inr": curve[-1],
                    **metrics,
                    "peak_drawdown_recovery": peak_drawdown_recovery(days, curve),
                    "comparison": practical_gates.compare(metrics, expected[bps]),
                    "return_band": practical_gates.return_band(metrics["cagr"]),
                    "missing_label_marked_pnl_by_symbol_inr": missing_pnl,
                    "missing_label_mean_exposure_pct": sum(
                        value
                        for label, value in contributions[
                            "industry_mean_exposure_pct"
                        ].items()
                        if not rotation.has_industry_label(label)
                    ),
                }
            )
        print("industry classification sensitivity reconciled", mode, flush=True)
    fields = (
        "rows",
        "missing_static_label_rows",
        "dated_label_rows",
        "dated_label_matches",
        "receipt_seen_rows",
        "receipt_label_matches",
        "anchor_rows",
        "dated_notice_rows",
        "snapshot_fallback_rows",
        "outside_overlay_rows",
        "notional_inr",
    )

    def coverage_values(counter):
        return {
            **{k: int(counter[k]) for k in fields[:-1]},
            "notional_inr": counter["notional_inr"],
        }

    study.write_csv(
        study.HERE / "nifty500_industry_coverage_by_isin.csv",
        [
            {
                "mode": mode,
                "bps": bps,
                "stage": stage,
                "year": year,
                "isin": isin,
                "symbol": name,
                "retrospective_label": industry,
                **coverage_values(values),
            }
            for (mode, bps, stage, year, isin, name, industry), values in sorted(
                grouped.items()
            )
        ],
    )
    (study.HERE / "nifty500_industry_coverage_study.json").write_text(
        json.dumps(
            {
                "window": [str(days[0]), str(days[-1])],
                "capital_inr": 1_000_000,
                "results": results,
                "annual_coverage": [
                    {
                        "mode": mode,
                        "bps": bps,
                        "stage": stage,
                        "year": year,
                        **coverage_values(values),
                    }
                    for (mode, bps, stage, year), values in sorted(annual.items())
                ],
                "source_evidence": sources,
                "rejected_receipts": rejected,
                "frozen_rank_first_sha256": hashlib.sha256(
                    source.read_bytes()
                ).hexdigest(),
                "source_sha256": {
                    p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in map(
                        Path,
                        (__file__, rotation.__file__, precommitted.__file__),
                    )
                },
            },
            indent=2,
        )
        + "\n"
    )


def audit_sale_followup(  # noqa: C901 - reconcile opportunities, orders, fills and outcomes
    evidence,
    featured,
    fills,
    bps,
    locks,
    announced,
    regimes,
):
    days = featured[-1]
    positions = {str(day): i for i, day in enumerate(days)}
    ledger = {
        (str(day), symbol, int(sleeve), qty, price)
        for day, _, symbol, side, qty, price, _, sleeve in fills
        if side == "BUY"
    }
    logged = set()
    spending = Counter()
    summaries = defaultdict(Counter)
    for event in evidence["opportunities"]:
        status = event["status"]
        decision, symbol, sleeve = event["decision"], event["symbol"], event["sleeve"]
        event["regime"] = regimes[decision]
        if (
            positions[decision] != positions[event["review"]] + 1
            or status == "reserved"
        ):
            raise ValueError("follow-up timing or final status did not reconcile")
        key = (event["review"], sleeve, symbol)
        if key in logged:
            raise ValueError("repeat follow-up opportunity")
        logged.add(key)
        if "reserved_inr" in event:
            group = (event["review"], sleeve)
            spending[group] += event["reserved_inr"]
            if spending[group] - event["sale_proceeds_inr"] > 1e-7:
                raise ValueError("follow-up reserved more than completed sale proceeds")
        if status == "filled":
            execution = event["execution"]
            if positions[execution] != positions[decision] + 1:
                raise ValueError("follow-up did not execute at the next open")
            if (
                execution,
                symbol,
                sleeve,
                event["filled_shares"],
                event["raw_open"],
            ) not in ledger:
                raise ValueError("follow-up fill does not match the execution ledger")
            i = positions[execution]
            window = days[i : i + 5]
            series = featured[0][symbol]
            if len(window) == 5 and all(
                d in series.date_to_idx
                and symbol not in locks.get(d, ())
                and symbol not in announced.get(d, ())
                for d in window
            ):
                begin = series.bars[series.date_to_idx[window[0]]].open
                end = series.bars[series.date_to_idx[window[-1]]].close
                fee = bps / 20000
                event["five_session_net_pct"] = 100 * (
                    end / begin * (1 - fee) / (1 + fee) - 1
                )
        for scope in (
            ("all", "all"),
            ("regime", event["regime"]),
            ("year", decision[:4]),
        ):
            group = summaries[scope]
            group[status] += 1
            group["candidates"] += 1
            group["breakout_confirmed"] += event["breakout"] == "confirmed"
            if "five_session_net_pct" in event:
                group["marked"] += 1
                group["positive_marks"] += event["five_session_net_pct"] > 0
                group["net_pct_sum"] += event["five_session_net_pct"]
    if sum(r["denied_names"] for r in evidence["reviews"]) != len(logged):
        raise ValueError("unaccounted follow-up opportunity")
    return [
        {
            "dimension": dim,
            "value": val,
            **group,
            "mean_five_session_net_pct": (
                group["net_pct_sum"] / group["marked"] if group["marked"] else None
            ),
        }
        for (dim, val), group in sorted(summaries.items())
    ]


def sale_followup_accounts(
    panel,
    featured,
    ranks,
    orders,
    actions,
    locks,
    blocked,
    marks,
    announced,
    report_cross,
):
    """Matched rank-first reference, mechanical retry and one conditional trigger."""
    days = panel[-1]
    weights = {
        i: rotation.targets(featured, i, raw_series=panel[0], peer_relative=True)
        for i in orders
    }
    source = study.HERE / "nifty500_buffered_allocation_study.json"
    expected = {
        r["bps"]: r
        for r in json.loads(source.read_text())["results"]
        if r["arm"] == "industry_ranked_cash"
    }
    regimes = {str(day): regime_name(day, report_cross) for day in days}
    rows = []
    for bps in (25, 35, 50, 100):
        matched = {}
        for mode in ("reference", "mechanical", "breakout"):
            evidence = {"reviews": [], "opportunities": []}
            curve, fills = matrix_account(
                panel,
                featured,
                ranks,
                weights,
                "breadth_buffer",
                bps,
                1_000_000,
                actions,
                locks,
                entry_blocked=blocked,
                gap_marks=marks,
                announced_exits=announced,
                followup=(mode, featured, evidence),
            )
            trade_audit = []
            result, _ = summarize(
                panel,
                curve,
                fills,
                bps,
                report_cross,
                share_actions=actions,
                gap_marks=marks,
                audit_rows=trade_audit,
            )
            if mode == "reference":
                for k in (
                    *practical_gates.METRICS,
                    "new_entries",
                    "closed_round_trips",
                    "turnover_inr",
                    "fees_inr",
                ):
                    if not isclose(
                        result[k], expected[bps][k], rel_tol=1e-10, abs_tol=1e-8
                    ):
                        raise ValueError(
                            f"synchronized reference mismatch {k} at {bps} bps"
                        )
            matched[mode] = {
                "mode": mode,
                "bps": bps,
                "ending_nav_inr": curve[-1],
                "peak_drawdown_recovery": peak_drawdown_recovery(days, curve),
                **result,
                "entry_fill_audit": trade_audit,
                "opportunity_summary": audit_sale_followup(
                    evidence, featured, fills, bps, locks, announced, regimes
                ),
                **evidence,
                "comparison": {
                    key: practical_gates.compare(result, row)
                    for key, row in matched.items()
                },
            }
            rows.append(matched[mode])
        print(f"follow-up accounts at {bps} bps reconciled", flush=True)
    (study.HERE / "nifty500_buffered_sale_followup_study.json").write_text(
        json.dumps(
            {
                "window": [str(days[0]), str(days[-1])],
                "capital_inr": 1_000_000,
                "rank_first_baseline_sha256": hashlib.sha256(
                    source.read_bytes()
                ).hexdigest(),
                "source_sha256": {
                    p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in map(
                        Path,
                        (
                            __file__,
                            rotation.__file__,
                            precommitted.__file__,
                            buffer.__file__,
                            utilization.__file__,
                        ),
                    )
                },
                "results": rows,
            },
            indent=2,
        )
        + "\n"
    )


def industry_leadership_accounts(
    panel,
    featured,
    ranks,
    orders,
    actions,
    locks,
    blocked,
    marks,
    announced,
    report_cross,
):
    days = panel[-1]
    weights = {
        arm: {
            i: rotation.targets(
                featured,
                i,
                raw_series=panel[0],
                peer_relative=True,
                industry_leadership=(arm == "leadership"),
            )
            for i in orders
        }
        for arm in ("reference", "leadership")
    }
    reviews = []
    for i in orders:
        reference = list(weights["reference"][i]["breadth"])
        candidate = list(weights["leadership"][i]["breadth"])
        reviews.append(
            {
                "day": str(days[i]),
                "regime": regime_name(days[i], report_cross),
                "reference": reference,
                "candidate": candidate,
                "added": [name for name in candidate if name not in reference],
                "removed": [name for name in reference if name not in candidate],
            }
        )
    source = study.HERE / "nifty500_buffered_allocation_study.json"
    expected = {
        r["bps"]: r
        for r in json.loads(source.read_text())["results"]
        if r["arm"] == "industry_ranked_cash"
    }
    results = []
    for bps in (25, 35, 50, 100):
        reference = None
        for arm, targets in weights.items():
            curve, fills = matrix_account(
                panel,
                featured,
                ranks,
                targets,
                "breadth_buffer",
                bps,
                1_000_000,
                actions,
                locks,
                entry_blocked=blocked,
                gap_marks=marks,
                announced_exits=announced,
                reserve_by_rank=True,
            )
            metrics, _ = summarize(
                panel,
                curve,
                fills,
                bps,
                report_cross,
                share_actions=actions,
                gap_marks=marks,
            )
            if arm == "reference":
                for key in (
                    *practical_gates.METRICS,
                    "new_entries",
                    "closed_round_trips",
                    "turnover_inr",
                    "fees_inr",
                ):
                    if not isclose(
                        metrics[key], expected[bps][key], rel_tol=1e-10, abs_tol=1e-8
                    ):
                        raise ValueError(
                            f"industry leadership changed frozen {key} at {bps} bps"
                        )
                reference = metrics
            results.append(
                {
                    "arm": arm,
                    "bps": bps,
                    "ending_nav_inr": curve[-1],
                    **metrics,
                    "peak_drawdown_recovery": peak_drawdown_recovery(days, curve),
                    "comparison": practical_gates.compare(metrics, reference),
                    "return_band": practical_gates.return_band(metrics["cagr"]),
                }
            )
        print(f"industry leadership accounts at {bps} bps reconciled", flush=True)
    (study.HERE / "nifty500_buffered_industry_leadership.json").write_text(
        json.dumps(
            {
                "window": [str(days[0]), str(days[-1])],
                "capital_inr": 1_000_000,
                "rank_first_baseline_sha256": hashlib.sha256(
                    source.read_bytes()
                ).hexdigest(),
                "source_sha256": {
                    p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in map(
                        Path,
                        (
                            __file__,
                            rotation.__file__,
                            precommitted.__file__,
                            buffer.__file__,
                            utilization.__file__,
                        ),
                    )
                },
                "reviews": reviews,
                "results": results,
            },
            indent=2,
        )
        + "\n"
    )


def published_nifty500_notices(path, days, aliases):
    with path.open(newline="") as stream:
        publications = sorted(
            {
                date.fromisoformat(r["published"])
                for r in csv.DictReader(stream)
                if r["index"] == "nifty500"
            }
        )
    current = None
    events, windows = {}, []
    for day in days:
        k = bisect_left(publications, day) - 1
        if k >= 0 and publications[k] != current:
            current = publications[k]
            events = {
                (aliases.get(ticker, ticker), effective, kind): evidence
                for (ticker, effective, kind), evidence in membership_notices(
                    path, as_of=current
                )["nifty500"].items()
            }
            windows, _ = membership_intervals(events, date.max, {})
        state = {"CUPID": False} if date(2026, 3, 31) <= day < date(2026, 9, 30) else {}
        state.update(
            {
                ticker: included
                for ticker, start, end, included, _ in windows
                if start <= day < end
            }
        )
        yield day, events, state


def lagged_official_rosters(root, exchange_days):
    provider = NseBhavcopyProvider(storage_root=root)
    rosters = []
    admitted_archived_constituents(root, exchange_days, roster_history=rosters)
    for row in load_monthly_membership_reports(root):
        if row["status"] != "full_dated_report":
            continue
        report_day = date.fromisoformat(row["report_as_of"])
        k = bisect_right(exchange_days, report_day) - 1
        if k < 0:
            continue
        zip_day = date(*row["zip_member_timestamp"][:3])
        metadata_day = max(
            [
                zip_day,
                *(
                    datetime.fromisoformat(t).date()
                    for t in row.get("embedded_pdf_times", [])
                ),
            ]
        )
        activate = max(
            report_day + timedelta(days=35), metadata_day + timedelta(days=1)
        )
        bound = monthly_report_identity(provider, exchange_days[k], set(row["symbols"]))
        ids = {isin for isin, _ in bound.values()}
        rosters.append(
            (
                activate,
                report_day,
                "assumed_pdf_lag",
                ids,
                len(row["symbols"]) - len(bound),
            )
        )
    return rosters


def apply_roster_transitions(roster, roster_day, day, visible, identity, exchange_days):
    updated = set(roster)
    unresolved = 0
    for (ticker, effective, _), (published, action, _) in sorted(
        visible.items(), key=lambda item: item[0][1]
    ):
        if (
            published >= day
            or not roster_day < effective <= day
            or action.startswith("cancel_")
        ):
            continue
        index = bisect_left(exchange_days, effective)
        before = identity[exchange_days[index - 1]][0].get(ticker) if index else None
        after = (
            identity[exchange_days[index]][0].get(ticker)
            if index < len(exchange_days)
            else None
        )
        quote = after if action == "add" else before
        if quote is None or (action == "add" and exchange_days[index] > day):
            unresolved += 1
            continue
        if action == "add":
            updated.add(quote[0])
        else:
            updated.discard(quote[0])
    return updated, unresolved


def membership_integrity_schedules(
    root, raw, keys, anchored, anchor_day, identity, notice_path, aliases
):
    exchange_days = sorted(identity)
    rosters = lagged_official_rosters(root, exchange_days)
    published_states, official_by_day = {}, {}
    prior, coverage = {}, []
    prior_panel_members = set(keys)
    for day, visible, state in published_nifty500_notices(
        notice_path, exchange_days, aliases
    ):
        published_states[day] = state
        active = max(
            (r for r in rosters if r[0] <= day < r[0] + timedelta(days=35)),
            key=lambda r: (r[1], r[2] == "archive_csv", r[0]),
            default=None,
        )
        if active is None or day == anchor_day:
            if study.START <= day <= study.END:
                coverage.append(
                    {
                        "day": str(day),
                        "source": "october_anchor"
                        if day == anchor_day
                        else "unresolved_prefix_fallback",
                    }
                )
            continue
        activate, roster_day, source, roster, unbound = active
        ids, unresolved = apply_roster_transitions(
            roster, roster_day, day, visible, identity, exchange_days
        )
        if (
            state.get("CUPID") is False
            and (cupid := identity[day][1].get("CUPID")) is not None
        ):
            ids.discard(cupid)
        official_by_day[day] = ids
        if study.START <= day <= study.END:
            quoted = {
                isin for isin, series in identity[day][0].values() if series == "EQ"
            }
            coverage.append(
                {
                    "day": str(day),
                    "source": source,
                    "roster_day": str(roster_day),
                    "activation": str(activate),
                    "original_roster_rows": len(roster) + unbound,
                    "unbound_source_tickers": unbound,
                    "notice_additions": len(ids - roster),
                    "notice_removals": len(roster - ids),
                    "unresolved_notice_changes": unresolved,
                    "roster_isins_after_notices": len(ids),
                    "outside_retained_panel": len(ids - prior_panel_members),
                    "in_panel_no_eq_quote": len((ids & prior_panel_members) - quoted),
                    "eligible_with_eq": len(ids & prior_panel_members & quoted),
                }
            )
    for arm, roster_days in (
        ("notice_prefix", None),
        ("lagged_rosters", official_by_day),
    ):
        candidate, blocked, _, _ = sparse_membership_schedule(
            raw,
            keys,
            anchored,
            anchor_day,
            identity,
            [],
            published_states=published_states,
            official_rosters=roster_days,
        )
        prior[arm] = candidate, blocked
    return prior, coverage, Counter(source for _, _, source, _, _ in rosters)


def audit_legacy_session_calendar(root):  # noqa: C901 - validate retained bytes and separate potential calendar additions
    pinned = study.HERE / "universe_sources.json"
    price = study.HERE / "official_nifty500_price.json"
    hashes = {
        date.fromisoformat(day): digest
        for day, digest in json.loads(pinned.read_text())["archive_digests"].items()
    }
    added_day = date(2020, 7, 13)
    provider = NseBhavcopyProvider(storage_root=root)
    added = provider._read_cached_session(added_day)
    if added is None or added_day in hashes:
        raise ValueError(
            "July 13 archive missing or observed original calendar changed"
        )
    official = official_nifty500_price(
        [day for day in sorted(hashes) if day >= study.START], price
    )
    hits = []
    legacy = {day: digest for day, digest in hashes.items() if day.year < 2024}
    for day, digest in {**legacy, added_day: added.sha256}.items():
        archive_path = provider._cache_directory(day) / f"{digest}.zip"
        body = archive_path.read_bytes()
        if hashlib.sha256(body).hexdigest() != digest:
            raise ValueError(f"raw calendar archive changed on {day}")
        with ZipFile(io.BytesIO(body)) as archive:
            member = archive.namelist()[0]
            if (
                member.rsplit("/", 1)[-1].casefold()
                != _session_url(day).rsplit("/", 1)[-1].removesuffix(".zip").casefold()
            ):
                continue
            payload = archive.read(member)
        stamp = day.strftime("%d-%b-%y").casefold()
        labels = {stamp, stamp.lstrip("0")}
        if not any(label.encode() in payload.lower() for label in labels):
            continue
        short_rows = [
            row
            for row in csv.DictReader(io.StringIO(payload.decode("utf-8-sig")))
            if str(row.get("TIMESTAMP", "")).strip().casefold() in labels
            and row.get("SERIES") in {"EQ", "BE"}
        ]
        if short_rows:
            hits.append(
                {
                    "session": str(day),
                    "pinned": day in hashes,
                    "raw_sha256": digest,
                    "eligible_series_short_timestamps": len(short_rows),
                }
            )
    active_rows = [
        r
        for r in added.rows
        if r.isin not in added.invalid_keys and r.symbol not in added.invalid_keys
    ]
    reliance = [
        r
        for r in active_rows
        if r.isin == "INE002A01018" and r.symbol == "RELIANCE" and r.series == "EQ"
    ]
    payload = {
        "pinned_sources_sha256": hashlib.sha256(pinned.read_bytes()).hexdigest(),
        "pinned_archive_sessions": len(hashes),
        "pinned_scored_sessions": sum(day >= study.START for day in hashes),
        "pinned_legacy_archives_checked": len(legacy),
        "possible_short_timestamp_sessions": hits,
        "candidate_session": str(added_day),
        "candidate_bhavcopy_sha256": added.sha256,
        "candidate_index_price_present": added_day in official,
        "candidate_rows_parsed": len(added.rows),
        "candidate_unambiguous_rows": len(active_rows),
        "candidate_unambiguous_positive_volume_eq": sum(
            row.series == "EQ" and row.volume > 0 for row in active_rows
        ),
        "candidate_reliance_eq_identity_confirmed": len(reliance) == 1,
        "candidate_grid_count_if_added": sum(day >= study.START for day in hashes) + 1,
        "pinned_grid_changed": False,
    }
    (study.HERE / "nifty500_legacy_timestamp_calendar_audit.json").write_text(
        json.dumps(payload, indent=2) + "\n"
    )
    print(
        f"{len(legacy)} pinned legacy archives checked; candidate admitted EQ rows: {payload['candidate_unambiguous_positive_volume_eq']}",
        flush=True,
    )


def calendar_restoration_receipt(root):
    pinned = study.HERE / "universe_sources.json"
    receipt = json.loads(
        (study.HERE / "nifty500_legacy_timestamp_calendar_audit.json").read_text()
    )
    day = date(2020, 7, 13)
    parsed = NseBhavcopyProvider(storage_root=root)._read_cached_session(day)
    if (
        receipt["candidate_session"] != str(day)
        or receipt["pinned_sources_sha256"]
        != hashlib.sha256(pinned.read_bytes()).hexdigest()
        or parsed is None
        or parsed.sha256 != receipt["candidate_bhavcopy_sha256"]
        or len(parsed.rows) != receipt["candidate_rows_parsed"]
    ):
        raise ValueError("restored session differs from the audited archive")
    return receipt


def retained_roster_bar_recovery(root):  # noqa: C901 - scoped provenance, identity, and coverage reconciliation
    source = study.HERE / "universe_sources.json"
    digests = {
        date.fromisoformat(day): sha
        for day, sha in json.loads(source.read_text())["archive_digests"].items()
    }
    days = sorted(digests)
    roster_source = study.HERE / "nifty500_membership_return_sensitivity.json"
    covered = [
        row
        for row in json.loads(roster_source.read_text())["coverage_by_session"]
        if "roster_day" in row
    ]
    anchor, _ = snapshot(root, "nifty500", "nifty100-nifty500.json", 501)
    frozen_ids = {row[0] for row in anchor.values()}
    by_key = {
        (str(start), str(report), kind): ids
        for start, report, kind, ids, _ in lagged_official_rosters(root, days)
    }
    window_ids = {
        date.fromisoformat(row["day"]): by_key[
            row["activation"], row["roster_day"], row["source"]
        ]
        for row in covered
    }
    roster_ids = set().union(*window_ids.values()) - frozen_ids
    notice_names = {
        ticker
        for ticker, _, _ in membership_notices(
            study.HERE / "historical_membership_notices.csv"
        )["nifty500"]
    }
    provider = NseBhavcopyProvider(storage_root=root)
    histories = defaultdict(list)
    ticker_labels = defaultdict(set)
    notice_ids = set()
    for index, day in enumerate(days):
        saved = provider._read_cached_session(day)
        if saved is None or saved.sha256 != digests[day]:
            raise ValueError(f"retained recovery archive changed on {day}")
        seen = Counter(row.symbol for row in saved.rows if row.volume > 0)
        daily = defaultdict(list)
        for row in saved.rows:
            if (
                row.isin in roster_ids
                and row.volume > 0
                and row.symbol not in saved.invalid_keys
                and row.isin not in saved.invalid_keys
                and seen[row.symbol] == 1
            ):
                daily[row.isin].append(row)
        for isin, rows in daily.items():
            if len(rows) != 1:
                continue
            row = rows[0]
            if row.symbol in notice_names:
                notice_ids.add(isin)
            if row.series == "EQ":
                histories[isin].append(index)
                ticker_labels[isin].add(row.symbol)
    scope = defaultdict(list)
    panel_ids = frozen_ids | notice_ids
    for index, day in enumerate(days):
        for isin in window_ids.get(day, set()) - panel_ids:
            scope[isin].append(index)
    counts = []
    for isin, eligible in sorted(scope.items()):
        quoted = histories[isin]
        lookup = {index: n for n, index in enumerate(quoted)}
        overlap = [index for index in eligible if index in lookup]
        history_ready = sum(
            lookup[index] >= 240 and quoted[lookup[index] - 240] == index - 240
            for index in overlap
        )
        counts.append(
            {
                "isin": isin,
                "observed_tickers": sorted(ticker_labels[isin]),
                "source_roster_sessions": len(eligible),
                "verified_eq_roster_sessions": len(overlap),
                "with_consecutive_241_session_history": history_ready,
                "first_verified_eq_session": str(days[quoted[0]]) if quoted else None,
                "last_verified_eq_session": str(days[quoted[-1]]) if quoted else None,
            }
        )
    (study.HERE / "nifty500_retained_roster_bar_recovery.json").write_text(
        json.dumps(
            {
                "freeze_receipt_sha256": hashlib.sha256(
                    source.read_bytes()
                ).hexdigest(),
                "input_coverage_sha256": hashlib.sha256(
                    roster_source.read_bytes()
                ).hexdigest(),
                "sessions_checked_including_warmup": len(days),
                "dated_roster_sessions": len(window_ids),
                "basis": "source roster before notice transitions; disjoint from October snapshot and any recognized notice ticker",
                "scope": counts,
            },
            indent=2,
        )
        + "\n"
    )


def probe_pre_2015_nifty500_membership(root):
    directory = root / "universe_snapshots" / "official-nifty500-monthly"
    directory.mkdir(parents=True, exist_ok=True)
    periods = [(year, 12) for year in range(2008, 2013)] + [
        (year, month) for year in (2013, 2014) for month in range(1, 13)
    ]
    with ThreadPoolExecutor(max_workers=3) as pool:
        for (year, month), outcome in zip(
            periods,
            pool.map(lambda ym: recover_monthly_membership_report(root, *ym), periods),
            strict=True,
        ):
            print(f"{year}-{month:02d} {outcome}", flush=True)


def recover_pre_2015_archive(root):  # noqa: C901 - bounded extraction, provenance and per-date receipts
    import_dir = study.HERE / "backfill-data"
    inventory = json.loads((import_dir / "inventory.json").read_text())
    candidates = {}
    legacy_without_isin = Counter()
    for relative, sha in inventory["sha256"].items():
        day = date.fromisoformat(Path(relative).stem)
        if not date(2011, 1, 1) <= day < date(2013, 12, 2):
            continue
        with (
            ZipFile(import_dir / relative) as archive,
            archive.open(archive.namelist()[0]) as rows,
        ):
            header = rows.readline().decode().strip().split(",")
        if "ISIN" not in header:
            legacy_without_isin[day.year] += 1
            continue
        candidates[day] = sha

    def recover(item):
        day, digest = item
        provider = NseBhavcopyProvider(storage_root=root, max_requests=1)
        try:
            cached = provider._read_cached_session(day)
            if cached is not None:
                status = (
                    "verified_existing"
                    if cached.sha256 == digest
                    else "cached_digest_mismatch"
                )
                return day, status
            response = provider._get(_session_url(day), "application/zip")
            if response.status_code != 200:
                return day, f"http_{response.status_code}"
            if hashlib.sha256(response.body).hexdigest() != digest:
                return day, "source_digest_changed"
            parsed = provider._parse_session(day, response.body)
            provider._write_cached_session(parsed, response.body)
            return day, "downloaded_verified"
        except RuntimeError as exc:
            return day, str(exc)

    receipts = {}
    items = sorted(candidates.items(), reverse=True)
    # Extend the continuous retained history backwards in bounded batches.
    with ThreadPoolExecutor(max_workers=4) as pool:
        for offset in range(0, len(items), 30):
            batch = dict(pool.map(recover, items[offset : offset + 30]))
            receipts.update(batch)
            if any(reason == "RATE_LIMITED" for reason in batch.values()):
                break
            if (
                sum(
                    r in {"downloaded_verified", "verified_existing"}
                    for r in batch.values()
                )
                < len(batch) / 2
            ):
                break
    (study.HERE / "nifty500_pre2015_archive_readiness.json").write_text(
        json.dumps(
            {
                "inventory_sha256": hashlib.sha256(
                    (import_dir / "inventory.json").read_bytes()
                ).hexdigest(),
                "candidate_observed_sessions_with_isin_by_year": Counter(
                    day.year for day in candidates
                ),
                "local_legacy_sessions_without_isin_by_year": legacy_without_isin,
                "not_attempted": len(candidates) - len(receipts),
                "receipt_status_by_date": {
                    str(day): status for day, status in receipts.items()
                },
                "requires_authoritative_calendar_and_point_in_time_membership": True,
            },
            indent=2,
        )
        + "\n"
    )
    print(
        dict(Counter(receipts.values())),
        "archive records verified or attempted",
        flush=True,
    )


def dixon_successor_evidence(root, keys, panel, actions, locks):
    """Admit only the notified split and the identity transition in verified NSE prints."""
    old_isin, new_isin = "INE935N01012", "INE935N01020"
    split, transition = date(2021, 3, 18), date(2021, 3, 19)
    notices = {
        "issuer_8_march": "https://nsearchives.nseindia.com/corporate/DIXON_08032021162220_IntimationofRecordDate.pdf",
        "exchange_16_march": "https://www.msei.in/SX-Content/Circulars/2021/March/Circular-10209.pdf",
        "nse_actions": "https://www.nseindia.in/companies-listing/corporate-filings-actions?symbol=DIXON",
    }
    expected = {
        date(2021, 3, 17): (old_isin, "20074.95"),
        split: (old_isin, "4240.30"),
        transition: (new_isin, "4267.25"),
    }
    return verified_five_for_one_successor(
        root, keys, panel, actions, locks, "DIXON", split, transition, notices, expected
    )


def irctc_successor_evidence(root, keys, panel, actions, locks):
    old_isin, new_isin = "INE335Y01012", "INE335Y01020"
    split, transition = date(2021, 10, 28), date(2021, 10, 29)
    notices = {
        "nse_split_circular": "https://archives.nseindia.com/content/circulars/FAOP49906.pdf",
        "mse_corporate_record": "https://www.msei.in/corporates/corporate-securities-information/corporate-update/default?symbol=IRCTC&type=4&vmode=f",
        "nse_issuer_identity": "https://nsearchives.nseindia.com/corporate/ixbrl/INTEGRATED_FILING_GOVERNANCE_202349_19102026173335_iXBRL_WEB.html",
    }
    expected = {
        date(2021, 10, 27): (old_isin, "4130.15"),
        split: (old_isin, "913.50"),
        transition: (new_isin, "845.70"),
    }
    return verified_five_for_one_successor(
        root, keys, panel, actions, locks, "IRCTC", split, transition, notices, expected
    )


def vtl_successor_evidence(root, keys, panel, actions, locks):
    from legacy_asof_provider import LegacyAsOfProvider  # noqa: PLC0415

    old_isin, new_isin = "INE825A01012", "INE825A01020"
    split, transition = date(2022, 3, 24), date(2022, 3, 25)
    notices = {
        "nse_listing_circular": "https://archives.nseindia.com/content/circulars/CML51707.pdf"
    }
    actions_source = LegacyAsOfProvider(
        storage_root=root, as_of=study.END
    ).retained_action_notices(2022)
    receipts = []
    for digest, rows in actions_source.items():
        matches = [
            row
            for row in rows
            if row.get("symbol") == "VTL"
            and row.get("isin") == old_isin
            and row.get("exDate") == "24-Mar-2022"
            and row.get("recDate") == "26-Mar-2022"
            and row.get("subject")
            == "Face Value Split (Sub-Division) - From Rs 10/- Per Share To Rs 2/- Per Share"
        ]
        if len(matches) != 1:
            raise ValueError(
                "VTL split notice differs from the verified March 2022 terms"
            )
        receipts.append(digest)
    if not receipts:
        raise ValueError("VTL split notices are missing")
    expected = {
        date(2022, 3, 23): (old_isin, "2638.95"),
        split: (old_isin, "539.95"),
        transition: (new_isin, "543.15"),
    }
    transfers, locks, evidence = verified_five_for_one_successor(
        root,
        keys,
        panel,
        actions,
        locks,
        "VTL",
        split,
        transition,
        notices,
        expected,
    )
    return transfers, locks, {**evidence, "action_receipts": sorted(receipts)}


def split_successor_units(fills, old, new, split, transition, factor):
    """Diagnose units crossing the two verified sessions without inventing fills."""
    quantity = sum(
        (1 if side == "BUY" else -1) * shares
        for day, _, name, side, shares, *_ in fills
        if day < split and name == old
    )
    during = [
        fill
        for fill in fills
        if split <= fill[0] <= transition and fill[2] in {old, new}
    ]
    if during:
        raise ValueError("successor event had a fill while its identity was locked")
    return {
        "old_isin": old,
        "successor_isin": new,
        "units_before_split": quantity,
        "units_after_split": quantity * factor,
        "units_transferred_at_close": quantity * factor,
    }


def verified_five_for_one_successor(
    root, keys, panel, actions, locks, symbol, split, transition, notices, expected
):
    predecessor, successor = (keys[expected[day][0]] for day in (split, transition))
    provider = NseBhavcopyProvider(storage_root=root)
    quotes = []
    for day, (isin, close) in expected.items():
        archive = provider._read_cached_session(day)
        rows = (
            [row for row in archive.rows if row.symbol == symbol and row.series == "EQ"]
            if archive
            else []
        )
        if (
            len(rows) != 1
            or rows[0].isin != isin
            or Decimal(str(rows[0].close)) != Decimal(close)
            or symbol in archive.invalid_keys
            or isin in archive.invalid_keys
        ):
            raise ValueError(f"{symbol} successor quote evidence differs on {day}")
        quotes.append(
            {
                "day": str(day),
                "isin": isin,
                "close_inr": close,
                "sha256": archive.sha256,
            }
        )
    old_quotes, new_quotes = (
        panel[0][predecessor].date_to_idx,
        panel[0][successor].date_to_idx,
    )
    if (
        split not in old_quotes
        or transition in old_quotes
        or transition not in new_quotes
        or any(day < transition for day in new_quotes)
        or actions.get(split, {}).get(predecessor) != 5
        or any(
            (day != split or key != predecessor) and key in {predecessor, successor}
            for day in (split, transition)
            for key in actions.get(day, {})
        )
    ):
        raise ValueError(
            f"{symbol} needs a single already-booked five-for-one split and nonoverlapping raw identities"
        )
    transfer_locks = {day: set(names) for day, names in locks.items()}
    for day in (split, transition):
        transfer_locks.setdefault(day, set()).update((predecessor, successor))
    return (
        {transition: {predecessor: successor}},
        transfer_locks,
        {
            "notices": notices,
            "quotes": quotes,
            "already_booked_split": str(split),
            "split_factor": 5,
            "successor_at_close": str(transition),
            "first_successor_trade_after_transition": True,
        },
    )


def market_volatility_schedule(days, quotes):
    """Annualized close-to-close volatility on the exact observed decision calendar."""
    if list(days) != sorted(set(days)) or any(
        day not in quotes or not isfinite(quotes[day]) or quotes[day] <= 0
        for day in days
    ):
        raise ValueError(
            "volatility needs ordered sessions with a real positive index close"
        )
    closes = [quotes[day] for day in days]
    returns = [
        after / before - 1 for before, after in zip(closes, closes[1:], strict=False)
    ]
    return {
        day: (statistics.stdev(returns[i - 20 : i]) * sqrt(252) if i >= 20 else None)
        for i, day in enumerate(days)
    }


def cap_market_volatility_weights(weights, volatility):
    total = sum(weights.values())
    if volatility is None or volatility <= 0.25 or total <= 0.5:
        return weights
    scale = 0.5 / total
    return {name: weight * scale for name, weight in weights.items()}


def volatility_execution_windows(days, schedule):
    """Group next-session P&L at the preceding close and track ten-session rebounds."""
    states, rebounds = {}, set()
    for i, day in enumerate(days):
        previous = schedule[days[i - 1]] if i else None
        earlier = schedule[days[i - 2]] if i > 1 else None
        states[day] = (
            "warmup"
            if previous is None
            else ("elevated" if previous > 0.25 else "ordinary")
        )
        if earlier is not None and earlier > 0.25 and states[day] == "ordinary":
            rebounds.update(days[i : i + 10])
    return states, rebounds


def volatility_attribution(
    days, reference, capped, daily_reference, daily_capped, schedule, quotes, cross
):
    states, rebounds = volatility_execution_windows(days, schedule)
    previous = dict(zip(days[1:], days[:-1], strict=True))
    groups = defaultdict(list)
    for i, day in enumerate(days):
        group_keys = [
            ("year", str(day.year)),
            ("regime", regime_name(day, cross)),
            ("risk", states[day]),
        ]
        if day in rebounds:
            group_keys.append(("subset", "rebound_10_sessions"))
        if states[day] == "elevated" and quotes[day] > quotes[previous[day]]:
            group_keys.append(("subset", "positive_index_during_elevated_volatility"))
        row = (
            reference[i + 1] / reference[i] - 1,
            capped[i + 1] / capped[i] - 1,
            daily_reference[i]["exposure_pct"],
            daily_capped[i]["exposure_pct"],
        )
        for key in group_keys:
            groups[key].append(row)
    result = []
    for (dimension, label), rows in sorted(groups.items()):
        a, b, ea, eb = zip(*rows, strict=True)
        result.append(
            {
                "dimension": dimension,
                "label": label,
                "sessions": len(rows),
                "reference_compounded_pct": 100 * (prod(1 + r for r in a) - 1),
                "cap_compounded_pct": 100 * (prod(1 + r for r in b) - 1),
                "capped_minus_reference_log_return_points": 100
                * sum(log1p(y) - log1p(x) for x, y in zip(a, b, strict=True)),
                "reference_mean_exposure_pct": statistics.mean(ea),
                "cap_mean_exposure_pct": statistics.mean(eb),
            }
        )
    return result


def volatility_cap_accounts(  # noqa: C901 - fixed treatments, paired attribution and ledger reconciliation
    root,
    panel,
    raw,
    featured,
    ranks,
    orders,
    keys,
    alternatives,
    actions,
    locks,
    blocked,
    marks,
    announced,
    report_cross,
):
    days = panel[-1]
    price_source = study.HERE / "official_nifty500_price.json"
    quotes = official_nifty500_price(days, price_source)
    schedule = market_volatility_schedule(days, quotes)
    states, rebounds = volatility_execution_windows(days, schedule)
    transfers, corrected_locks, _ = dixon_successor_evidence(
        root, keys, panel, actions, locks
    )
    replay_source = study.HERE / "nifty500_membership_successor_replay.json"
    expected = {
        (row["arm"], row["bps"]): row
        for row in json.loads(replay_source.read_text())["results"]
    }
    lagged, lagged_blocked = alternatives["lagged_rosters"]
    lagged_features = membership_cross_section((*featured[:3], lagged[3], days))
    scenarios = {
        "original": (panel, featured, blocked, locks, None, "reference"),
        "lagged_dixon": (
            lagged,
            lagged_features,
            lagged_blocked,
            corrected_locks,
            transfers,
            "lagged_rosters",
        ),
    }
    results = []
    for name, (
        candidate,
        features,
        exclusions,
        mode_locks,
        mode_transfers,
        expected_arm,
    ) in scenarios.items():
        weights = {
            i: rotation.targets(features, i, raw_series=raw[0], peer_relative=True)
            for i in orders
        }
        changed = {
            days[i]: (
                sum(row["breadth"].values()),
                sum(
                    cap_market_volatility_weights(
                        row["breadth"], schedule[days[i]]
                    ).values()
                ),
            )
            for i, row in weights.items()
            if cap_market_volatility_weights(row["breadth"], schedule[days[i]])
            is not row["breadth"]
        }
        for bps in (25, 35, 50, 100):
            baseline = None
            for mode in ("reference", "volatility_cap"):
                review_log = {}

                def cap(day, _book, targets, review_log=review_log):
                    capped = cap_market_volatility_weights(targets, schedule[day])
                    if capped is not targets:
                        review_log[day] = (sum(targets.values()), sum(capped.values()))
                    return capped

                curve, fills = matrix_account(
                    candidate,
                    features,
                    ranks,
                    weights,
                    "breadth_buffer",
                    bps,
                    1_000_000,
                    actions,
                    mode_locks,
                    entry_blocked=exclusions,
                    gap_marks=marks,
                    announced_exits=announced,
                    reserve_by_rank=True,
                    position_transfers=mode_transfers,
                    rebalance_weights=cap if mode == "volatility_cap" else None,
                )
                daily = []
                metrics, _ = summarize(
                    candidate,
                    curve,
                    fills,
                    bps,
                    report_cross,
                    share_actions=actions,
                    gap_marks=marks,
                    position_transfers=mode_transfers,
                    daily_audit=daily,
                )
                crash = [i for i, day in enumerate(days) if day.year == 2020]
                crash_curve = curve[crash[0] : crash[-1] + 2]
                record = {
                    "membership": name,
                    "mode": mode,
                    "bps": bps,
                    **metrics,
                    "ending_nav_inr": curve[-1],
                    "drawdown_2020_pct": peak_drawdown_recovery(
                        [days[i] for i in crash], crash_curve
                    )["max_drawdown_pct"],
                    "peak_drawdown_recovery": peak_drawdown_recovery(days, curve),
                }
                if mode == "reference":
                    saved = expected[expected_arm, bps]
                    for key in (
                        *practical_gates.METRICS,
                        "new_entries",
                        "closed_round_trips",
                        "fees_inr",
                        "turnover_inr",
                    ):
                        if not isclose(
                            metrics[key], saved[key], rel_tol=1e-10, abs_tol=1e-8
                        ):
                            raise ValueError(
                                f"volatility trial changed frozen {name} {key} at {bps} bps"
                            )
                    baseline = curve, metrics, daily
                else:
                    if review_log != changed:
                        raise ValueError(
                            "executed review calendar differs from the predeclared cap opportunities"
                        )
                    base_curve, base_metrics, base_daily = baseline
                    record.update(
                        comparison=practical_gates.compare(metrics, base_metrics),
                        return_band=practical_gates.return_band(metrics["cagr"]),
                        adjusted_reviews={
                            str(day): targets for day, targets in review_log.items()
                        },
                        attribution=volatility_attribution(
                            days,
                            base_curve,
                            curve,
                            base_daily,
                            daily,
                            schedule,
                            quotes,
                            report_cross,
                        ),
                    )
                results.append(record)
            print(
                f"{name} volatility control and cap at {bps} bps reconciled", flush=True
            )
    (study.HERE / "nifty500_volatility_cap_study.json").write_text(
        json.dumps(
            {
                "window": [str(days[0]), str(days[-1])],
                "capital_inr": 1_000_000,
                "policy": {
                    "daily_returns": 20,
                    "annualization_sessions": 252,
                    "trigger_above": 0.25,
                    "max_total_target": 0.5,
                },
                "price_source_sha256": hashlib.sha256(
                    price_source.read_bytes()
                ).hexdigest(),
                "special_session_sha256": hashlib.sha256(
                    price_source.with_name(
                        "official_nifty500_special_session.json"
                    ).read_bytes()
                ).hexdigest(),
                "reference_source_sha256": hashlib.sha256(
                    replay_source.read_bytes()
                ).hexdigest(),
                "omitted_index_only_sessions": sorted(
                    map(str, set(quotes) - set(days))
                ),
                "session_schedule": [
                    {
                        "day": str(day),
                        "annualized_close_volatility": schedule[day],
                        "execution_risk": states[day],
                        "in_rebound": day in rebounds,
                    }
                    for day in days
                ],
                "results": results,
            },
            indent=2,
        )
        + "\n"
    )


def lagged_high_proximity(series, calendar, decision_index):
    """High proximity using precisely 252 adjusted closes through the 20-session skip date."""
    if decision_index < 271:
        return None
    end = series.date_to_idx.get(calendar[decision_index - 20])
    if end is None or end < 251:
        return None
    bars = series.bars[end - 251 : end + 1]
    window = calendar[decision_index - 271 : decision_index - 19]
    if any(bar.session != day for bar, day in zip(bars, window, strict=True)):
        return None
    peak = max(bar.close for bar in bars)
    return bars[-1].close / peak if peak > 0 else None


def rank_with_high_proximity(existing, proximity):
    base = rotation.percentiles(existing)
    secondary = rotation.percentiles(
        {name: v for name, v in proximity.items() if name in base and v is not None}
    )
    return {
        name: 0.75 * value + 0.25 * secondary[name] if name in secondary else value
        for name, value in base.items()
    }


def high_proximity_accounts(  # noqa: C901 - bounded paired replay and ranking audit
    root,
    panel,
    raw,
    featured,
    ranks,
    orders,
    keys,
    alternatives,
    actions,
    locks,
    blocked,
    marks,
    announced,
    report_cross,
):
    days = panel[-1]
    transfers, locks, _ = dixon_successor_evidence(root, keys, panel, actions, locks)
    irctc, locks, _ = irctc_successor_evidence(root, keys, panel, actions, locks)
    transfers.update(irctc)
    lagged, lagged_blocked = alternatives["lagged_rosters"]
    lagged_features = membership_cross_section((*featured[:3], lagged[3], days))
    primary_source = study.HERE / "nifty500_irctc_corrected_profile_matrix.json"
    primary = {
        r["bps"]: r
        for r in json.loads(primary_source.read_text())["results"]
        if r["profile"] == "industry_rank_first"
    }
    secondary = {
        r["bps"]: r
        for r in json.loads(
            (study.HERE / "nifty500_membership_successor_replay.json").read_text()
        )["results"]
        if r["arm"] == "reference"
    }
    prices = official_nifty500_price(days, study.HERE / "official_nifty500_price.json")
    results, reviews = [], {}
    for label, candidate, features, exclusions, expected in (
        ("corrected_lagged", lagged, lagged_features, lagged_blocked, primary),
        ("original", panel, featured, blocked, secondary),
    ):
        calendar = features[1][0]
        positions = {day: i for i, day in enumerate(calendar)}
        observed = {}

        def overlay(
            key,
            momentum,
            sectors,
            day,
            features=features,
            calendar=calendar,
            positions=positions,
            observed=observed,
        ):
            baseline = rotation.peer_relative_rank(momentum, sectors)
            if key != "breadth":
                return baseline
            proximity = {
                name: lagged_high_proximity(features[0][name], calendar, positions[day])
                for name in momentum
            }
            observed[day] = (
                len(proximity),
                sum(value is not None for value in proximity.values()),
            )
            return rank_with_high_proximity(baseline, proximity)

        reference = {
            i: rotation.targets(features, i, raw_series=raw[0], peer_relative=True)
            for i in orders
        }
        variant = {
            i: rotation.targets(features, i, raw_series=raw[0], rank_overlay=overlay)
            for i in orders
        }
        reviews[label] = [
            {
                "day": str(days[i]),
                "eligible": observed[days[i]][0],
                "proximity_available": observed[days[i]][1],
                "reference": list(reference[i]["breadth"]),
                "candidate": list(variant[i]["breadth"]),
            }
            for i in orders
        ]
        for bps in (25, 50):
            baseline = None
            for arm, targets in (("reference", reference), ("high_proximity", variant)):
                curve, fills = matrix_account(
                    candidate,
                    features,
                    ranks,
                    targets,
                    "breadth_buffer",
                    bps,
                    1_000_000,
                    actions,
                    locks,
                    entry_blocked=exclusions,
                    gap_marks=marks,
                    announced_exits=announced,
                    reserve_by_rank=True,
                    position_transfers=transfers,
                )
                daily = []
                metrics, _ = summarize(
                    candidate,
                    curve,
                    fills,
                    bps,
                    report_cross,
                    share_actions=actions,
                    gap_marks=marks,
                    position_transfers=transfers,
                    daily_audit=daily,
                )
                record = {
                    "membership": label,
                    "bps": bps,
                    "arm": arm,
                    **metrics,
                    "ending_nav_inr": curve[-1],
                    "peak_drawdown_recovery": peak_drawdown_recovery(days, curve),
                    "return_band": practical_gates.return_band(metrics["cagr"]),
                }
                if arm == "reference":
                    for key in (
                        *practical_gates.METRICS,
                        "new_entries",
                        "closed_round_trips",
                        "fees_inr",
                        "turnover_inr",
                    ):
                        if not isclose(
                            metrics[key],
                            expected[bps][key],
                            rel_tol=1e-10,
                            abs_tol=1e-8,
                        ):
                            raise ValueError(
                                f"high-proximity study changed matched {label} {key} at {bps} bps"
                            )
                    baseline = curve, metrics, daily
                else:
                    base_curve, base_metrics, base_daily = baseline
                    # Use the same calendar-year and prior-close regime grouping as the other paired studies.
                    record.update(
                        comparison=practical_gates.compare(metrics, base_metrics),
                        attribution=[
                            row
                            for row in volatility_attribution(
                                days,
                                base_curve,
                                curve,
                                base_daily,
                                daily,
                                dict.fromkeys(days),
                                prices,
                                report_cross,
                            )
                            if row["dimension"] in {"year", "regime"}
                        ],
                    )
                results.append(record)
            print(
                f"{label} high-proximity control and candidate at {bps} bps reconciled",
                flush=True,
            )
    (study.HERE / "nifty500_high_proximity_study.json").write_text(
        json.dumps(
            {
                "window": [str(days[0]), str(days[-1])],
                "capital_inr": 1_000_000,
                "primary_reference_sha256": hashlib.sha256(
                    primary_source.read_bytes()
                ).hexdigest(),
                "policy": {
                    "close_history": 252,
                    "skip_sessions": 20,
                    "existing_weight": 0.75,
                    "high_proximity_weight": 0.25,
                },
                "reviews": reviews,
                "results": results,
            },
            indent=2,
        )
        + "\n"
    )


def recovered_roster_eligibility(days, roster_by_day, verified_eq_by_day):
    """An ISIN can enter using only the active roster and a locally observed trailing history."""
    streak = {}
    eligible = {}
    for day in days:
        exact = verified_eq_by_day.get(day, frozenset())
        streak = {isin: streak.get(isin, 0) + 1 for isin in exact}
        eligible[day] = {
            isin
            for isin in roster_by_day.get(day, frozenset())
            if streak.get(isin, 0) >= 241
        }
    return eligible


def unresolved_positions_during_replay(days, fills, actions, uncertain, transfers=None):
    by_day = defaultdict(list)
    for fill in fills:
        by_day[fill[0]].append(fill)
    holdings = Counter()
    conflicts = []
    for day in days:
        affected = uncertain.get(day, set())
        conflicts.extend(
            (str(day), name)
            for name in sorted(affected & holdings.keys())
            if holdings[name] > 0
        )
        for name, factor in actions.get(day, {}).items():
            holdings[name] *= factor
        for _, _, name, side, qty, *_ in by_day[day]:
            if name in affected and side == "BUY":
                conflicts.append((str(day), name))
            holdings[name] += qty if side == "BUY" else -qty
        for old, new in (transfers or {}).get(day, {}).items():
            holdings[new] += holdings.pop(old, 0)
    return sorted(set(conflicts))


def expanded_successor_specs():
    return (
        (
            "BAJFINANCE",
            "INE296A01016",
            "INE296A01024",
            ("2016-09-07", "11393.30"),
            ("2016-09-08", "1162.80"),
            ("2016-09-09", "1153.55"),
            ("2016-09-19", "1075.90"),
            10,
            5,
            (
                "https://nsearchives.nseindia.com/content/circulars/FAOP33107.pdf",
                "https://www.msei.in/SX-Content/Circulars/2016/September/Circular-4496.pdf",
                "https://cms-assets.bajajfinserv.in/is/content/bajajfinance/bajaj-finance-30th-annual-reportpdf?fmt=pdf&scl=1",
            ),
        ),
        (
            "LAURUSLABS",
            "INE947Q01010",
            "INE947Q01028",
            ("2020-09-28", "1460.85"),
            ("2020-09-29", "289.20"),
            ("2020-09-30", "287.15"),
            None,
            5,
            5,
            (
                "https://www.lauruslabs.com/Investors/PDF/Disclosures/LaurusLabsSplitCorporateAction.pdf",
                "https://www.smifs.com/files/downloads/637348203275074119_CML45582%2003Sep20%20Face%20Value%20Split%20%E2%80%93%20Laurus%20Labs%20Limited%20%28LAURUSLABS%29.pdf",
            ),
        ),
        (
            "BAJFINANCE",
            "INE296A01024",
            "INE296A01032",
            ("2025-06-13", "9331.00"),
            ("2025-06-16", "938.00"),
            ("2025-06-16", "938.00"),
            ("2025-06-18", "919.00"),
            10,
            2,
            (
                "https://nsearchives.nseindia.com/content/circulars/FAOP68547.pdf",
                "https://nsearchives.nseindia.com/content/circulars/CML68472.pdf",
                "https://nsearchives.nseindia.com/content/circulars/CML68455.pdf",
                "https://nsearchives.nseindia.com/content/circulars/CML68469.pdf",
            ),
        ),
    )


def apply_expanded_custody_evidence(  # noqa: C901 - bounded split, entitlement, and successor admission
    root,
    key_by_isin,
    data,
    actions,
    locks,
    transfers,
    uncertain,
):
    provider = NseBhavcopyProvider(storage_root=root)
    bonus = defaultdict(dict)
    evidence = []
    for (
        symbol,
        old_isin,
        new_isin,
        before,
        ex,
        successor_day,
        release,
        factor,
        tradable,
        sources,
    ) in expanded_successor_specs():
        old, new = key_by_isin[old_isin], key_by_isin[new_isin]
        ex_day, transition = (
            date.fromisoformat(ex[0]),
            date.fromisoformat(successor_day[0]),
        )
        ex_isin = old_isin if ex_day < transition else new_isin
        days = {before: old_isin, ex: ex_isin, successor_day: new_isin}
        if release:
            days[release] = new_isin
        quotes = []
        for (day_text, close), isin in days.items():
            dated = date.fromisoformat(day_text)
            archive = provider._read_cached_session(dated)
            rows = (
                [r for r in archive.rows if r.symbol == symbol and r.series == "EQ"]
                if archive
                else []
            )
            if (
                len(rows) != 1
                or rows[0].isin != isin
                or Decimal(str(rows[0].close)) != Decimal(close)
                or rows[0].volume <= 0
                or symbol in archive.invalid_keys
                or isin in archive.invalid_keys
                or dated not in data[key_by_isin[isin]].date_to_idx
            ):
                raise ValueError(f"{symbol} exact custody quote differs on {day_text}")
            quotes.append(
                {
                    "day": day_text,
                    "isin": isin,
                    "close_inr": close,
                    "raw_sha256": archive.sha256,
                }
            )
        if (
            transition in data[old].date_to_idx
            or transition not in data[new].date_to_idx
        ):
            raise ValueError(
                f"{symbol} successor and predecessor overlap or successor is missing"
            )
        permitted = {tradable, factor, factor // tradable}
        for date_at in {ex_day, transition}:
            line = actions.setdefault(date_at, {})
            for key in (old, new):
                if key in line and line[key] not in permitted:
                    raise ValueError(
                        f"{symbol} custodied units conflict with an unexpected factor on {date_at}"
                    )
                line.pop(key, None)
            locks.setdefault(date_at, set()).update((old, new))
        actions[ex_day][old] = factor
        if old in transfers.setdefault(transition, {}):
            raise ValueError(f"duplicate verified custody transfer for {symbol}")
        transfers[transition][old] = new
        if release:
            bonus[ex_day][old] = (date.fromisoformat(release[0]), tradable)
        for date_at in {ex_day, transition}:
            uncertain.setdefault(date_at, set()).difference_update((old, new))
        evidence.append(
            {
                "symbol": symbol,
                "sources": sources,
                "quotes": quotes,
                "economic_factor": factor,
                "tradable_factor_before_listing": tradable,
                "bonus_listing": release[0] if release else None,
                "custody_close": str(transition),
            }
        )
    return bonus, evidence


def blended_medium_momentum(momentum, data, calendar, day):
    """Use exactly 60 adjusted-close returns ending at the existing 20-session skip."""
    index = bisect_left(calendar, day)
    if not momentum:
        return {}
    if index < 80 or index >= len(calendar) or calendar[index] != day:
        raise ValueError("momentum decision is missing the verified trailing calendar")
    medium = {}
    for name in momentum:
        series = data[name]
        current = series.date_to_idx[day]
        if (
            series.bars[current - 80].session != calendar[index - 80]
            or series.bars[current - 20].session != calendar[index - 20]
        ):
            raise ValueError(
                f"momentum cutoff mismatches the market calendar for {name} on {day}"
            )
        medium[name] = (
            series.bars[current - 20].close / series.bars[current - 80].close - 1
        )
    slow_rank = rotation.percentiles(momentum)
    medium_rank = rotation.percentiles(medium)
    return {name: (value + medium_rank[name]) / 2 for name, value in slow_rank.items()}


def selection_stage(name, review, fresh_fills):
    if name not in review["shortlist"]:
        return "not_shortlisted"
    if name in review["held"]:
        return "already_held_in_sleeve"
    if name in fresh_fills:
        return "entered"
    requested = review["requested"].get(name, 0)
    reserved = review["reserved"].get(name, 0)
    if requested and not reserved:
        return "cash_denied"
    if reserved:
        return "reserved_unfilled"
    return "no_rounded_buy_demand"


def expanded_selection_attribution(  # noqa: C901 - reconcile a complete funnel and immutable matched pairs
    days,
    rankings,
    reviews,
    fills,
    bps,
    outcomes,
    cross,
    sectors,
):
    fee = bps / 20_000
    positions = {day: i for i, day in enumerate(days)}
    opening_buys = {
        (day, sleeve, name): qty
        for day, phase, name, side, qty, _, _, sleeve in fills
        if side == "BUY" and phase == "OPEN"
    }
    grouped = defaultdict(Counter)
    paired = defaultdict(Counter)
    pairs = []
    for review in sorted(reviews, key=lambda row: row["review"]):
        day, sleeve = review["review"], review["sleeve"]
        i = positions[day]
        opening = days[i + 1] if i + 1 < len(days) else None
        ranked = rankings[day]
        rank_position = {name: position for position, name in enumerate(ranked)}
        shortlist = set(review["shortlist"])
        if shortlist - set(ranked):
            raise ValueError("shortlist contains a name outside the eligible ranking")
        entered = {
            name
            for name in shortlist - review["held"]
            if (opening, sleeve, name) in opening_buys
        }
        if any(
            opening_buys[opening, sleeve, name] > review["reserved"].get(name, 0)
            for name in entered
        ):
            raise ValueError("fresh fill exceeds its prior-close reservation")
        scopes = (
            ("all", "all"),
            ("regime", regime_name(day, cross)),
            ("year", str(day.year)),
        )

        def net_outcome(name, i=i):
            status, gross = outcomes[i, name]
            return status, 100 * (
                gross * (1 - fee) / (1 + fee) - 1
            ) if gross is not None else None

        for name in ranked:
            stage = selection_stage(name, review, entered)
            state, net = net_outcome(name)
            stages = [
                "eligible",
                "shortlisted" if name in shortlist else "omitted",
                stage,
            ]
            requested, placed = (
                review["requested"].get(name, 0),
                review["reserved"].get(name, 0),
            )
            if stage == "entered" and placed < requested:
                stages.append("entered_partially_reserved")
            if stage == "reserved_unfilled" and placed < requested:
                stages.append("unfilled_partially_reserved")
            for scope in scopes:
                for bucket in stages:
                    counts = grouped[(*scope, bucket)]
                    counts["count"] += 1
                    counts[state] += 1
                    if net is not None:
                        counts["net_pct_sum"] += net
                        counts["positive"] += net > 0
        ranked_entered = [name for name in ranked if name in entered]
        near = [
            name
            for name in ranked
            if name not in shortlist and name not in review["held"]
        ]
        for taken, omitted in zip(ranked_entered, near, strict=False):
            t_status, t_net = net_outcome(taken)
            o_status, o_net = net_outcome(omitted)
            reason = signal_funnel.shortlist_reason(
                omitted, rank_position, shortlist, sectors
            )
            pairs.append(
                {
                    "review": str(day),
                    "sleeve": sleeve,
                    "entered": taken,
                    "near_miss": omitted,
                    "near_miss_constraint": reason,
                    "entered_status": t_status,
                    "near_miss_status": o_status,
                    "entered_net_pct": t_net,
                    "near_miss_net_pct": o_net,
                }
            )
            for scope in scopes:
                s = paired[scope]
                s["pairs"] += 1
                s["entered_unscored"] += t_net is None
                s["near_miss_unscored"] += o_net is None
                if t_net is not None and o_net is not None:
                    s["both_observed"] += 1
                    s["entered_net_pct_sum"] += t_net
                    s["near_miss_net_pct_sum"] += o_net
        for scope in scopes:
            paired[scope]["no_near_miss_available"] += max(
                len(ranked_entered) - len(near), 0
            )

    rows = [
        {
            "dimension": dim,
            "label": label,
            "stage": stage,
            **counts,
            "mean_net_pct": counts["net_pct_sum"] / counts["observed"]
            if counts["observed"]
            else None,
            "positive_pct": 100 * counts["positive"] / counts["observed"]
            if counts["observed"]
            else None,
        }
        for (dim, label, stage), counts in sorted(grouped.items())
    ]
    comparisons = [
        {
            "dimension": dim,
            "label": label,
            **counts,
            "entered_mean_net_pct": counts["entered_net_pct_sum"]
            / counts["both_observed"]
            if counts["both_observed"]
            else None,
            "near_miss_mean_net_pct": counts["near_miss_net_pct_sum"]
            / counts["both_observed"]
            if counts["both_observed"]
            else None,
        }
        for (dim, label), counts in sorted(paired.items())
    ]
    return {
        "stage_outcomes": rows,
        "pair_outcomes": comparisons,
        "paired_review_events": pairs,
    }


def expanded_selection_accounts(  # noqa: C901 - one paired rank and an audited opportunity funnel
    root,
    panel,
    features,
    ranks,
    orders,
    identity,
    key_by_isin,
    actions,
    locks,
    blocked,
    marks,
    announced,
    cross,
    transfers,
    bonus,
    uncertain,
):
    days, calendar = panel[-1], features[1][0]
    ranked_names = {"reference": {}, "momentum_blend": {}}

    def weights_for(mode):
        def overlay(key, momentum, sectors, day):
            if key != "breadth":
                return rotation.peer_relative_rank(momentum, sectors)
            blended = (
                blended_medium_momentum(momentum, features[0], calendar, day)
                if mode == "momentum_blend"
                else momentum
            )
            scored = rotation.peer_relative_rank(blended, sectors)
            ranked_names[mode][day] = tuple(
                name
                for name in sorted(scored, key=lambda name: (-scored[name], name))
                if sectors.get(name)
            )
            return scored

        return {
            i: rotation.targets(features, i, raw_series=panel[0], rank_overlay=overlay)
            for i in orders
        }

    targets = {mode: weights_for(mode) for mode in ranked_names}
    if any(
        set(ranked_names["reference"][day]) != set(ranked_names["momentum_blend"][day])
        for day in ranked_names["reference"]
    ):
        raise ValueError("candidate changed the eligible rank pool")
    symbols = {
        key: (isin, panel[2].get(key), "EQ")
        for isin, key in key_by_isin.items()
        if key in panel[0]
    }
    _, unmodeled, action_sources, audit = match_retained_actions(
        root,
        symbols,
        {v[0]: panel[0][k].date_to_idx for k, v in symbols.items()},
        sorted(identity),
    )
    action_days = {
        day: set(actions.get(day, {})) | set(unmodeled.get(day, {})) for day in days
    }
    undated = {r["symbol"] for r in audit if r["date"] is None}
    missing_action_years = {
        int(y) for y, sources in action_sources.items() if not sources
    }
    gross_outcomes = {}
    for i in orders:
        for name in ranked_names["reference"][days[i]]:
            mark = price_outcome_mark_20(
                panel, i, name, blocked, locks, announced, action_days, undated
            )
            if mark[0] == "observed" and any(
                d.year in missing_action_years for d in days[i + 1 : i + 21]
            ):
                mark = ("action_archive_missing_year", None)
            gross_outcomes[i, name] = mark

    saved = study.HERE / "nifty500_recovered_successor_baseline.json"
    expected = {row["bps"]: row for row in json.loads(saved.read_text())["results"]}
    results, funnel = [], {}
    for bps in (25, 50):
        for mode, weights in targets.items():
            reviews = [] if mode == "reference" else None
            curve, fills = matrix_account(
                panel,
                features,
                ranks,
                weights,
                "breadth_buffer",
                bps,
                1_000_000,
                actions,
                locks,
                entry_blocked=blocked,
                gap_marks=marks,
                announced_exits=announced,
                reserve_by_rank=True,
                position_transfers=transfers,
                bonus_trade_restrictions=bonus,
                selection_events=reviews,
            )
            metrics, _ = summarize(
                panel,
                curve,
                fills,
                bps,
                cross,
                share_actions=actions,
                gap_marks=marks,
                position_transfers=transfers,
            )
            conflicts = unresolved_positions_during_replay(
                days, fills, actions, uncertain, transfers
            )
            valid = not conflicts and not metrics["held_unpriced_sessions"]
            if mode == "reference":
                exact_keys = (
                    *practical_gates.METRICS,
                    "new_entries",
                    "closed_round_trips",
                    "fees_inr",
                    "turnover_inr",
                )
                if not valid or any(
                    not isclose(
                        metrics[k], expected[bps][k], rel_tol=1e-10, abs_tol=1e-8
                    )
                    for k in exact_keys
                ):
                    raise ValueError(
                        f"selection instrumentation changed the expanded repaired baseline at {bps} bps"
                    )
                if len(reviews) != len(orders):
                    raise ValueError(
                        "selection replay did not capture all scheduled reviews"
                    )
                funnel[bps] = expanded_selection_attribution(
                    days,
                    ranked_names[mode],
                    reviews,
                    fills,
                    bps,
                    gross_outcomes,
                    cross,
                    panel[2],
                )
            results.append(
                {
                    "arm": mode,
                    "bps": bps,
                    **metrics,
                    "ending_nav_inr": curve[-1],
                    "peak_drawdown_recovery": peak_drawdown_recovery(days, curve),
                    "accounting_valid_for_comparison": valid,
                    "unresolved_held_events": conflicts,
                    "comparison": practical_gates.compare(metrics, expected[bps])
                    if valid
                    else None,
                    "return_band": practical_gates.return_band(metrics["cagr"]),
                }
            )
            print(f"expanded selection {mode} at {bps} bps reconciled", flush=True)
    changed = [
        {
            "day": str(days[i]),
            "reference": list(targets["reference"][i]["breadth"]),
            "momentum_blend": list(targets["momentum_blend"][i]["breadth"]),
        }
        for i in orders
    ]
    (study.HERE / "nifty500_expanded_selection_study.json").write_text(
        json.dumps(
            {
                "window": [str(days[0]), str(days[-1])],
                "capital_inr": 1_000_000,
                "matched_repaired_baseline_sha256": hashlib.sha256(
                    saved.read_bytes()
                ).hexdigest(),
                "review_orders": changed,
                "outcome_price_status_counts": Counter(
                    status for status, _ in gross_outcomes.values()
                ),
                "reference_funnel_by_cost": funnel,
                "results": results,
            },
            indent=2,
        )
        + "\n"
    )


def breadth_recovery_weights(weights, current, prior):
    """Scale buffered sleeve weights before the normal close-time reservation."""
    if current is None or current >= 50 or prior is None or current == prior:
        return weights
    scale = 1.5 if current > prior else 0.5
    return {name: scale * weight for name, weight in weights.items()}


def breadth_review_schedule(calendar, orders, days, breadth):
    positions = {day: i for i, day in enumerate(calendar)}
    result = {}
    for i in orders:
        day = days[i]
        k = positions[day]
        lag_day = calendar[k - 20] if k >= 20 else None
        current, prior = breadth.get(day), breadth.get(lag_day)
        if current is None:
            state = "unavailable"
        elif current >= 50:
            state = "at_or_above_50"
        elif prior is None:
            state = "unavailable"
        elif current == prior:
            state = "flat"
        else:
            state = "rising" if current > prior else "falling"
        result[day] = (state, lag_day, current, prior)
    return result


def breadth_recovery_attribution(
    days, schedule, reference, candidate, reference_daily, candidate_daily, cross
):
    rows = []
    for i, day in enumerate(days):
        if day not in schedule:
            continue
        state, lag_day, current, prior = schedule[day]
        row = {
            "review": str(day),
            "opening": str(days[i + 1]) if i + 1 < len(days) else None,
            "lag_session": str(lag_day) if lag_day else None,
            "state": state,
            "breadth_pct": current,
            "lag_breadth_pct": prior,
            "prior_regime": regime_name(day, cross),
            "reference_next20_return_pct": None,
            "candidate_next20_return_pct": None,
            "reference_next20_exposure_pct": None,
            "candidate_next20_exposure_pct": None,
        }
        if i + 20 < len(days):
            row.update(
                reference_next20_return_pct=100
                * (reference[i + 21] / reference[i + 1] - 1),
                candidate_next20_return_pct=100
                * (candidate[i + 21] / candidate[i + 1] - 1),
                reference_next20_exposure_pct=statistics.mean(
                    v["exposure_pct"] for v in reference_daily[i + 1 : i + 21]
                ),
                candidate_next20_exposure_pct=statistics.mean(
                    v["exposure_pct"] for v in candidate_daily[i + 1 : i + 21]
                ),
            )
        rows.append(row)
    return rows


def expanded_breadth_recovery_accounts(
    panel,
    features,
    ranks,
    orders,
    actions,
    locks,
    blocked,
    marks,
    announced,
    cross,
    transfers,
    bonus,
    uncertain,
    *,
    restored=False,
):
    days, calendar = panel[-1], features[1][0]
    breadth = features[1][4]
    schedule = breadth_review_schedule(calendar, orders, days, breadth)
    # If the current mark is absent, both arms retain a conservative half target.
    # The pinned reference has a current breadth observation at every review.
    feature_cross = (*features[1][:4], {**dict.fromkeys(schedule, 0.0), **breadth})
    target_features = (features[0], feature_cross, *features[2:])
    weights = {
        i: rotation.targets(target_features, i, raw_series=panel[0], peer_relative=True)
        for i in orders
    }
    saved = study.HERE / (
        "nifty500_expanded_calendar_restoration.json"
        if restored
        else "nifty500_recovered_successor_baseline.json"
    )
    expected = {
        row["bps"]: row
        for row in json.loads(saved.read_text())["results"]
        if not restored or row["arm"] == "session_count_reviews"
    }
    results = []
    for bps in (25, 50):
        for mode in ("reference", "breadth_recovery"):
            reviewed = {}

            def recover(day, _book, targets, mode=mode, reviewed=reviewed):
                _, _, current, prior = schedule[day]
                adjusted = (
                    breadth_recovery_weights(targets, current, prior)
                    if mode == "breadth_recovery"
                    else targets
                )
                if day in reviewed:
                    raise ValueError(f"duplicate breadth review on {day}")
                reviewed[day] = (sum(targets.values()), sum(adjusted.values()))
                return adjusted

            curve, fills = matrix_account(
                panel,
                features,
                ranks,
                weights,
                "breadth_buffer",
                bps,
                1_000_000,
                actions,
                locks,
                entry_blocked=blocked,
                gap_marks=marks,
                announced_exits=announced,
                reserve_by_rank=True,
                position_transfers=transfers,
                bonus_trade_restrictions=bonus,
                rebalance_weights=recover,
            )
            opening_to_review = {days[i + 1]: i for i in orders if i + 1 < len(days)}
            if reviewed.keys() != schedule.keys() or any(
                phase != "OPEN"
                or day not in opening_to_review
                or opening_to_review[day] % 20 != int(sleeve)
                for day, phase, _, side, _, _, _, sleeve in fills
                if side == "BUY"
            ):
                raise ValueError(
                    "breadth recovery violated the scheduled prior-close timeline"
                )
            daily = []
            metrics, _ = summarize(
                panel,
                curve,
                fills,
                bps,
                cross,
                share_actions=actions,
                gap_marks=marks,
                position_transfers=transfers,
                daily_audit=daily,
            )
            conflicts = unresolved_positions_during_replay(
                days, fills, actions, uncertain, transfers
            )
            valid = not conflicts and not metrics["held_unpriced_sessions"]
            record = {
                "arm": mode,
                "bps": bps,
                **metrics,
                "ending_nav_inr": curve[-1],
                "peak_drawdown_recovery": peak_drawdown_recovery(days, curve),
                "accounting_valid_for_comparison": valid,
                "unresolved_held_events": conflicts,
                "return_band": practical_gates.return_band(metrics["cagr"]),
            }
            if mode == "reference":
                exact = (
                    *practical_gates.METRICS,
                    "new_entries",
                    "closed_round_trips",
                    "fees_inr",
                    "turnover_inr",
                    "ending_nav_inr",
                    "mean_exposure_pct",
                )
                if not valid or any(
                    not isclose(
                        record[k], expected[bps][k], rel_tol=1e-10, abs_tol=1e-8
                    )
                    for k in exact
                ):
                    raise ValueError(
                        f"breadth recovery changed the repaired baseline at {bps} bps"
                    )
                reference = curve, daily
            else:
                rows = breadth_recovery_attribution(
                    days, schedule, reference[0], curve, reference[1], daily, cross
                )
                record["review_windows"] = [
                    {
                        **row,
                        "reference_target_pct": 100
                        * reviewed[date.fromisoformat(row["review"])][0],
                        "candidate_target_pct": 100
                        * reviewed[date.fromisoformat(row["review"])][1],
                    }
                    for row in rows
                ]
                record["comparison"] = (
                    practical_gates.compare(metrics, expected[bps]) if valid else None
                )
            results.append(record)
            print(
                f"expanded breadth recovery {mode} at {bps} bps reconciled", flush=True
            )
    filename = (
        "nifty500_expanded_breadth_recovery_restored.json"
        if restored
        else "nifty500_expanded_breadth_recovery.json"
    )
    (study.HERE / filename).write_text(
        json.dumps(
            {
                "window": [str(days[0]), str(days[-1])],
                "capital_inr": 1_000_000,
                "matched_repaired_baseline_sha256": hashlib.sha256(
                    saved.read_bytes()
                ).hexdigest(),
                "review_states": Counter(row[0] for row in schedule.values()),
                "results": results,
            },
            indent=2,
        )
        + "\n"
    )


def calendar_review_schedules(days, restored):
    old_days = [day for day in days if day != restored]
    if (
        len(old_days) != len(days) - 1
        or days != sorted(set(days))
        or restored in (days[0], days[-1])
    ):
        raise ValueError(
            "calendar experiment requires exactly one restored interior session"
        )
    return {
        arm: {
            day: i % 20 for i, day in enumerate(calendar) if i % 20 in rotation.PHASES
        }
        for arm, calendar in (
            ("frozen_review_dates", old_days),
            ("session_count_reviews", days),
        )
    }


def expanded_calendar_accounts(  # noqa: C901 - compare pinned and restored calendars with ledger and timing checks
    panel,
    features,
    ranks,
    identity,
    actions,
    locks,
    blocked,
    marks,
    announced,
    cross,
    transfers,
    bonus,
    uncertain,
    coverage,
    receipt,
):
    days = panel[-1]
    restored = date.fromisoformat(receipt["candidate_session"])
    if len(days) != receipt["candidate_grid_count_if_added"] or list(
        cross[0]
    ) != sorted(identity):
        raise ValueError("restored replay, identity and regime calendars do not align")
    price_source = study.HERE / "official_nifty500_price.json"
    tri_source = study.HERE / "official_nifty500_tri.json"
    prices = official_nifty500_price(days, price_source, allowed_extra=frozenset())
    tri = official_nifty500_total_return(days, tri_source, allowed_extra=frozenset())
    position = {day: i for i, day in enumerate(days)}
    i = position[restored]
    schedules = calendar_review_schedules(days, restored)
    targets = {
        position[day]: rotation.targets(
            features, position[day], raw_series=panel[0], peer_relative=True
        )
        for day in sorted(set().union(*schedules.values()))
    }
    pinned = study.HERE / "nifty500_recovered_successor_baseline.json"
    archived = json.loads(pinned.read_text())
    if archived["window"] != [str(days[0]), str(days[-1])] or any(
        row["sessions"] + 1 != len(days) or not row["accounting_valid_for_comparison"]
        for row in archived["results"]
    ):
        raise ValueError(
            "comparison needs the preserved repaired baseline on the original calendar"
        )
    around = days[i - 2 : i + 3]
    results = []
    for original in archived["results"]:
        bps = original["bps"]
        frozen_metrics = None
        for arm, schedule in schedules.items():
            reviewed = set()

            def track(day, _book, weights, reviewed=reviewed):
                reviewed.add(day)
                return weights

            curve, fills = matrix_account(
                panel,
                features,
                ranks,
                targets,
                "breadth_buffer",
                bps,
                1_000_000,
                actions,
                locks,
                entry_blocked=blocked,
                gap_marks=marks,
                announced_exits=announced,
                reserve_by_rank=True,
                position_transfers=transfers,
                bonus_trade_restrictions=bonus,
                review_schedule=schedule,
                rebalance_weights=track,
            )
            opening_phases = {
                days[position[day] + 1]: phase
                for day, phase in schedule.items()
                if position[day] + 1 < len(days)
            }
            if schedule.keys() != reviewed or any(
                phase != "OPEN" or opening_phases.get(day) != int(sleeve)
                for day, phase, _, side, _, _, _, sleeve in fills
                if side == "BUY"
            ):
                raise ValueError(
                    f"{arm} violated the prior-close review and next-open timeline"
                )
            daily = []
            metrics, _ = summarize(
                panel,
                curve,
                fills,
                bps,
                cross,
                share_actions=actions,
                gap_marks=marks,
                position_transfers=transfers,
                daily_audit=daily,
            )
            conflicts = unresolved_positions_during_replay(
                days, fills, actions, uncertain, transfers
            )
            valid = not conflicts and not metrics["held_unpriced_sessions"]
            record = {
                "arm": arm,
                "bps": bps,
                **metrics,
                "ending_nav_inr": curve[-1],
                "peak_drawdown_recovery": peak_drawdown_recovery(days, curve),
                "accounting_valid_for_comparison": valid,
                "unresolved_held_events": conflicts,
                "comparison_to_pinned": practical_gates.compare(metrics, original)
                if valid
                else None,
                "restoration_window_ledger": daily[i - 2 : i + 3],
                "restoration_window_fills": [
                    [str(day), *fill] for day, *fill in fills if day in around
                ],
                "return_band": practical_gates.return_band(metrics["cagr"]),
            }
            if arm == "frozen_review_dates":
                frozen_metrics = metrics if valid else None
            elif valid and frozen_metrics is not None:
                record["paired_schedule_comparison"] = practical_gates.compare(
                    metrics, frozen_metrics
                )
            results.append(record)
            print(f"restored calendar {arm} at {bps} bps reconciled", flush=True)
    (study.HERE / "nifty500_expanded_calendar_restoration.json").write_text(
        json.dumps(
            {
                "window": [str(days[0]), str(days[-1])],
                "capital_inr": 1_000_000,
                "archive_audit_receipt": receipt,
                "matched_repaired_baseline_sha256": hashlib.sha256(
                    pinned.read_bytes()
                ).hexdigest(),
                "pinned_reference": archived["results"],
                "review_schedules": {
                    arm: [
                        {
                            "review": str(day),
                            "sleeve": phase,
                            "open": str(days[position[day] + 1])
                            if position[day] + 1 < len(days)
                            else None,
                        }
                        for day, phase in schedule.items()
                    ]
                    for arm, schedule in schedules.items()
                },
                "restoration_window_sources": [
                    {
                        "date": str(day),
                        "official_price_close": prices[day],
                        "official_tri_close": tri[position[day]],
                        "tracked_equity_identities": sum(
                            series == "EQ" for _, series in identity[day][0].values()
                        ),
                        "eligible_roster_quotes": len(
                            panel[3].snapshot_for(day).members
                        ),
                        "baseline_membership_source": next(
                            row for row in coverage if row["day"] == str(day)
                        ),
                        "booked_actions": actions.get(day, {}),
                        "custody_transfers": transfers.get(day, {}),
                        "trade_locks": sorted(locks.get(day, ())),
                    }
                    for day in around
                ],
                "results": results,
            },
            indent=2,
        )
        + "\n"
    )


def timing_review_sleeves():
    return {
        **{f"offset_{p}": tuple(range(p, 20, 5)) for p in range(5)},
        "twenty_sleeves": tuple(range(20)),
    }


def opposite_open_fills(fills):
    sides = defaultdict(Counter)
    for day, phase, name, side, shares, price, _, _ in fills:
        if phase == "OPEN":
            sides[day, name, price][side] += shares
    matched = [
        (price, min(row["SELL"], row["BUY"]))
        for (_, _, price), row in sides.items()
        if row["SELL"] and row["BUY"]
    ]
    return {
        "security_open_collisions": len(matched),
        "opposing_gross_one_side_inr": sum(p * q for p, q in matched),
        "opposing_shares": sum(q for _, q in matched),
    }


def rebase_timing_feature_actions(acts, filtered):
    """Carry an effective split across missing EQ dates for features only."""
    updated = {day: factors.copy() for day, factors in acts.items()}
    evidence = []
    days_by_symbol = {
        name: tuple(bar.session for bar in series.bars)
        for name, series in filtered.items()
    }
    for effective, factors in sorted(acts.items()):
        for name, factor in sorted(factors.items()):
            days = days_by_symbol.get(name, ())
            index = bisect_left(days, effective)
            if not 0 < index < len(days) or days[index] == effective:
                continue
            first_eq = days[index]
            updated[effective].pop(name)
            projected = updated.setdefault(first_eq, {})
            projected[name] = projected.get(name, 1) * factor
            evidence.append(
                {
                    "symbol": name,
                    "effective_session": str(effective),
                    "first_retained_eq_session": str(first_eq),
                    "factor": factor,
                }
            )
    return updated, evidence


def timing_eq_feature_panel(
    raw_panel, features, key_by_isin, observed_eq, acts, *, scale_across_gaps=False
):
    """Keep the restored identities and membership while removing non-EQ bars."""
    raw, cross, sectors, membership, days = raw_panel
    removed = {}
    eq_series, changed = dict(raw), dict(features[0])
    for isin, key in key_by_isin.items():
        if key not in raw:
            continue
        series = raw[key]
        observed = observed_eq.get(isin, frozenset())
        unavailable = sorted(series.date_to_idx.keys() - observed)
        if unavailable:
            kept = [bar for bar in series.bars if bar.session in observed]
            removed[key] = unavailable
            if kept:
                eq_series[key] = study.w.prepare_symbol_series(kept)
            else:
                eq_series.pop(key)
                changed.pop(key, None)
    if removed:
        filtered = {key: eq_series[key] for key in removed if key in eq_series}
        feature_actions, projections = (
            rebase_timing_feature_actions(acts, filtered)
            if scale_across_gaps
            else (acts, [])
        )
        rebuilt = causal_feature_panel(
            (filtered, cross, sectors, membership, days),
            feature_actions,
            compute_cross=False,
        )[0]
        changed.update(rebuilt)
        panel = eq_series, cross, sectors, membership, days
        return (
            panel,
            membership_cross_section((changed, *features[1:])),
            removed,
            projections,
        )
    return raw_panel, features, removed, []


def timing_be_valuation_marks(data, key_by_isin, candidates, days):
    """Map proven closes onto missing valuation marks, outside the EQ panel."""
    day_set = set(days)
    audit = {}
    for day, issues in candidates.items():
        if day not in day_set:
            continue
        eligible = {
            key_by_isin[isin]: {**source, "isin": isin}
            for isin, source in issues.items()
            if isin in key_by_isin
            and key_by_isin[isin] in data
            and day not in data[key_by_isin[isin]].date_to_idx
        }
        if eligible:
            audit[day] = eligible
    marks = {
        day: {key: record["close"] for key, record in rows.items()}
        for day, rows in audit.items()
    }
    return marks, audit


def expanded_timing_robustness(  # noqa: C901 - validate frozen account and all preregistered phases
    panel,
    features,
    ranks,
    actions,
    locks,
    blocked,
    marks,
    announced,
    cross,
    transfers,
    bonus,
    uncertain,
    receipt,
    *,
    unpriced_only=False,
    be_audit=None,
    successor_audit=None,
    feature_scale_audit=None,
):
    days = panel[-1]
    baseline = study.HERE / "nifty500_expanded_calendar_restoration.json"
    raw = baseline.read_bytes()
    original = json.loads(raw)
    if (
        hashlib.sha256(raw).hexdigest() != SWITCH_REFERENCE_SHA256
        or original["archive_audit_receipt"] != receipt
        or original["window"] != [str(days[0]), str(days[-1])]
        or len(days) != 2961
    ):
        raise ValueError(
            "timing study requires the exact frozen restored calendar and baseline"
        )
    orders = {
        i: rotation.targets(features, i, raw_series=panel[0], peer_relative=True)
        for i in range(len(days))
    }
    results, phase_ranges = [], {}
    timeline = {day: i for i, day in enumerate(days)}
    scenarios = {"frozen_quantity_control": (0, 5, 10, 15), **timing_review_sleeves()}
    comparison_keys = (
        *practical_gates.METRICS,
        "new_entries",
        "closed_round_trips",
        "fees_inr",
        "turnover_inr",
    )
    original_timing = study.HERE / "nifty500_calendar_timing_robustness_2026-12-16.json"
    prior_raw = (
        original_timing.read_bytes() if unpriced_only or be_audit is not None else None
    )
    prior_scores = (
        {(row["arm"], row["bps"]): row for row in json.loads(prior_raw)["scores"]}
        if prior_raw
        else {}
    )
    first_be_raw = (
        (study.HERE / "nifty500_calendar_timing_be_marks_2026-12-16.json").read_bytes()
        if successor_audit
        else None
    )
    first_be = (
        {(row["arm"], row["bps"]): row for row in json.loads(first_be_raw)["scores"]}
        if first_be_raw
        else {}
    )
    first_vtl_raw = (
        (
            study.HERE / "nifty500_calendar_timing_be_vtl_custody_2026-12-16.json"
        ).read_bytes()
        if feature_scale_audit is not None
        else None
    )
    first_vtl = (
        {(row["arm"], row["bps"]): row for row in json.loads(first_vtl_raw)["scores"]}
        if first_vtl_raw
        else {}
    )
    be_marks = None
    if be_audit is not None:
        be_marks, be_provenance, removed_bars = be_audit
        marks = {day: {**marks.get(day, {}), **be_marks.get(day, {})} for day in days}
    prior_unpriced = (
        {
            (row["arm"], row["bps"]): row["held_unpriced_sessions"]
            for row in json.loads(prior_raw)["scores"]
            if row.get("held_unpriced_sessions", 0)
        }
        if unpriced_only
        else {}
    )
    for bps in (25, 50):
        reported = next(
            row
            for row in original["results"]
            if row["arm"] == "session_count_reviews" and row["bps"] == bps
        )
        for arm, phases in scenarios.items():
            if unpriced_only and (arm, bps) not in prior_unpriced:
                continue
            normal = arm == "frozen_quantity_control"
            selection = []
            row = {
                "bps": bps,
                "arm": arm,
                "phases": phases,
                "sleeve_capital_inr": 1_000_000 / len(phases),
            }
            try:
                with patch.object(rotation, "PHASES", phases):
                    curve, fills = matrix_account(
                        panel,
                        features,
                        ranks,
                        orders,
                        "breadth_buffer",
                        bps,
                        1_000_000,
                        actions,
                        locks,
                        entry_blocked=blocked,
                        gap_marks=marks,
                        announced_exits=announced,
                        reserve_by_rank=True,
                        position_transfers=transfers,
                        bonus_trade_restrictions=bonus,
                        whole_shares=not normal,
                        selection_events=selection,
                    )
                reviews = {(r["review"], int(r["sleeve"])) for r in selection}
                required = {(d, i % 20) for i, d in enumerate(days) if i % 20 in phases}
                if (
                    reviews != required
                    or len(selection) != len(required)
                    or any(
                        phase != "OPEN"
                        or timeline[d] == 0
                        or (days[timeline[d] - 1], int(sleeve)) not in required
                        for d, phase, _, side, _, _, _, sleeve in fills
                        if side == "BUY"
                    )
                ):
                    raise ValueError(
                        "review schedule or prior-close next-open timing mismatch"
                    )
                noninteger = sum(
                    not isclose(fill[4] % 1, 0, abs_tol=1e-9) for fill in fills
                )
                if noninteger and not normal:
                    raise ValueError("whole-share arm contains a fractional fill")
                daily = [] if unpriced_only or be_audit is not None else None
                metrics, _ = summarize(
                    panel,
                    curve,
                    fills,
                    bps,
                    cross,
                    share_actions=actions,
                    gap_marks=marks,
                    position_transfers=transfers,
                    daily_audit=daily,
                    verified_close_marks=be_marks,
                )
                conflicts = unresolved_positions_during_replay(
                    days, fills, actions, uncertain, transfers
                )
                valid = not conflicts and not metrics["held_unpriced_sessions"]
                if be_audit is not None:
                    supplemental = [
                        {
                            "date": close["day"],
                            "marks": {
                                symbol: {
                                    "shares": quantity,
                                    **be_provenance[date.fromisoformat(close["day"])][
                                        symbol
                                    ],
                                }
                                for symbol, quantity in close[
                                    "verified_close_positions"
                                ].items()
                            },
                        }
                        for close in daily
                        if close["verified_close_positions"]
                    ]
                    if any(name in be_marks.get(d, {}) for d, _, name, *_ in fills):
                        raise ValueError("a BE valuation date was used for execution")
                    if any(phase != "OPEN" for _, phase, *_ in fills):
                        raise ValueError(
                            "timing engine filled away from the preserved EQ open"
                        )
                    previous = prior_scores[arm, bps]
                    same = (
                        previous["accounting_valid_for_comparison"]
                        and all(
                            isclose(
                                metrics[key],
                                previous["metrics"][key],
                                abs_tol=1e-8,
                                rel_tol=1e-10,
                            )
                            for key in comparison_keys
                        )
                        and isclose(curve[-1], previous["ending_nav_inr"], abs_tol=0.01)
                    )
                    row.update(
                        original_scored=previous["accounting_valid_for_comparison"],
                        unchanged_from_original=same,
                        changed_metric_deltas={
                            key: metrics[key] - previous["metrics"][key]
                            for key in comparison_keys
                        }
                        if previous["accounting_valid_for_comparison"] and valid
                        else None,
                        verified_be_mark_sessions=len(supplemental),
                        verified_be_marks=supplemental,
                        unpriced_symbols=metrics["ever_unpriced_symbols"],
                        unpriced_days=[
                            {"date": close["day"], "names": close["unpriced_positions"]}
                            for close in daily
                            if close["unpriced_positions"]
                        ],
                    )
                if successor_audit is not None:
                    old, new, evidence = successor_audit
                    trace = split_successor_units(
                        fills,
                        old,
                        new,
                        date.fromisoformat(evidence["already_booked_split"]),
                        date.fromisoformat(evidence["successor_at_close"]),
                        evidence["split_factor"],
                    )
                    before = first_be[arm, bps]
                    unchanged = (
                        before["accounting_valid_for_comparison"]
                        and valid
                        and all(
                            isclose(
                                metrics[key],
                                before["metrics"][key],
                                rel_tol=1e-10,
                                abs_tol=1e-8,
                            )
                            for key in comparison_keys
                        )
                        and isclose(
                            curve[-1], before["ending_nav_inr"], rel_tol=0, abs_tol=0.01
                        )
                    )
                    if (
                        feature_scale_audit is None
                        and before["accounting_valid_for_comparison"]
                        and not trace["units_transferred_at_close"]
                        and not unchanged
                    ):
                        raise ValueError(
                            "custody-only replay changed an unaffected account"
                        )
                    row.update(successor_units=trace, unchanged_from_first_be=unchanged)
                if first_vtl:
                    old = first_vtl[arm, bps]
                    row["changed_metrics_vs_first_vtl"] = (
                        {
                            key: metrics[key] - old["metrics"][key]
                            for key in comparison_keys
                        }
                        if valid and old["accounting_valid_for_comparison"]
                        else None
                    )
                if unpriced_only:
                    if metrics["held_unpriced_sessions"] != prior_unpriced[arm, bps]:
                        raise ValueError(
                            "unpriced diagnosis did not reproduce the immutable timing result"
                        )
                    row["unpriced_symbols"] = metrics["ever_unpriced_symbols"]
                    row["terminal_unpriced_positions"] = metrics[
                        "terminal_unpriced_positions"
                    ]
                    row["unpriced_days"] = [
                        {"date": d["day"], "names": d["unpriced_positions"]}
                        for d in daily
                        if d["unpriced_positions"]
                    ]
                equal = (
                    valid
                    and all(
                        isclose(
                            metrics[key], reported[key], abs_tol=1e-8, rel_tol=1e-10
                        )
                        for key in comparison_keys
                    )
                    and isclose(curve[-1], reported["ending_nav_inr"], abs_tol=0.01)
                )
                if normal and not equal and be_audit is None:
                    raise ValueError(
                        "unmodified phase-0 control failed saved-baseline reproduction"
                    )
                row.update(
                    {
                        "accounting_valid_for_comparison": valid,
                        "unresolved_held_events": conflicts,
                        "held_unpriced_sessions": metrics["held_unpriced_sessions"],
                        "exact_restored_reference_match": equal,
                        "review_count": len(reviews),
                        "fill_count": len(fills),
                        "fractional_fills": noninteger,
                        "ending_nav_inr": curve[-1] if valid else None,
                        "metrics": metrics if valid else None,
                        "gross_fees_inr": sum(fill[6] for fill in fills),
                        "gross_turnover_inr": sum(fill[4] * fill[5] for fill in fills),
                        **opposite_open_fills(fills),
                        "peak_drawdown_recovery": peak_drawdown_recovery(days, curve)
                        if valid
                        else None,
                    }
                )
            except (ArithmeticError, IndexError, KeyError, ValueError) as error:
                if normal:
                    raise
                row.update(
                    accounting_valid_for_comparison=False, unscored_error=str(error)
                )
            results.append(row)
            print(
                f"timing {arm}, {bps} bps: accounting valid={row['accounting_valid_for_comparison']}",
                flush=True,
            )
        by_phase = [
            r
            for r in results
            if r["bps"] == bps
            and r["arm"].startswith("offset_")
            and r["accounting_valid_for_comparison"]
        ]
        phase_ranges[str(bps)] = {
            "scored_phase_count": len(by_phase),
            **{
                key: {
                    "min": min(values),
                    "median": statistics.median(values),
                    "max": max(values),
                }
                for key in (
                    *practical_gates.METRICS,
                    "fees_inr",
                    "turnover_inr",
                    "new_entries",
                )
                if (values := [r["metrics"][key] for r in by_phase])
            },
        }
    out = (
        study.HERE / "nifty500_calendar_timing_unpriced_2026-12-16.json"
        if unpriced_only
        else original_timing
    )
    if be_audit is not None:
        out = study.HERE / "nifty500_calendar_timing_be_marks_2026-12-16.json"
    if successor_audit is not None:
        out = study.HERE / "nifty500_calendar_timing_be_vtl_custody_2026-12-16.json"
    if feature_scale_audit is not None:
        out = study.HERE / "nifty500_calendar_timing_be_vtl_eq_scale_2026-12-16.json"
    payload = (
        json.dumps(
            {
                **(
                    {"original_matrix_sha256": hashlib.sha256(prior_raw).hexdigest()}
                    if prior_raw
                    else {}
                ),
                **(
                    {
                        "first_be_sha256": hashlib.sha256(first_be_raw).hexdigest(),
                        "vtl_custody_evidence": successor_audit[2],
                    }
                    if successor_audit is not None
                    else {}
                ),
                **(
                    {
                        "first_vtl_sha256": hashlib.sha256(first_vtl_raw).hexdigest(),
                        **feature_scale_audit,
                    }
                    if feature_scale_audit is not None
                    else {}
                ),
                **(
                    {
                        "valuation_policy": "verified_same_identity_BE_close_only",
                        "removed_non_eq_or_ambiguous_bars": {
                            key: list(map(str, dates))
                            for key, dates in removed_bars.items()
                        },
                    }
                    if be_audit is not None
                    else {}
                ),
                "window": original["window"],
                "baseline_sha256": SWITCH_REFERENCE_SHA256,
                "capital_inr": 1_000_000,
                "scored_sessions": len(days),
                "scores": results,
                "four_sleeve_phase_ranges": phase_ranges,
            },
            indent=2,
            allow_nan=False,
        )
        + "\n"
    )
    try:
        with out.open("x") as output:
            output.write(payload)
    except FileExistsError:
        if out.read_text() != payload:
            raise ValueError(
                "saved timing robustness evidence differs from this replay"
            ) from None


def signed_volume_targets(panel, features):
    days = panel[-1]
    market_calendar = features[1][0]
    scored_names = defaultdict(dict)
    unavailable_value = {}
    targets = {}
    for mode in ("reference", "signed_traded_value"):

        def rank(key, momentum, sectors, day, mode=mode):
            ordinary = rotation.peer_relative_rank(momentum, sectors)
            if key != "breadth":
                return ordinary
            scored_names[mode][day] = frozenset(ordinary)
            if mode == "reference":
                return ordinary
            idx = bisect_left(market_calendar, day)
            if market_calendar[idx] != day:
                raise ValueError(
                    "signed turnover review date is absent from the corrected exchange calendar"
                )
            values = {
                name: signal_funnel.signed_traded_value_balance(
                    features[0][name], panel[0][name], market_calendar, idx
                )
                for name in ordinary
            }
            unavailable_value[day] = sum(value is None for value in values.values())
            value_rank = rotation.percentiles(
                {name: value for name, value in values.items() if value is not None}
            )
            return {
                name: 0.75 * percentile + 0.25 * value_rank.get(name, 0.5)
                for name, percentile in rotation.percentiles(ordinary).items()
            }

        targets[mode] = {
            i: rotation.targets(features, i, raw_series=panel[0], rank_overlay=rank)
            for i in range(0, len(days), 5)
        }
    if scored_names["reference"] != scored_names["signed_traded_value"]:
        raise ValueError("signed turnover changed the original ranking eligibility")
    selection = [
        {
            "review": str(days[i]),
            "rank_pool_count": len(scored_names["reference"][days[i]]),
            "neutral_missing_value": unavailable_value[days[i]],
            "reference": list(targets["reference"][i]["breadth"]),
            "signed_traded_value": list(targets["signed_traded_value"][i]["breadth"]),
        }
        for i in targets["reference"]
    ]
    return targets, selection


def correlation_targets(panel, features, uncertain):
    native, rankings = rank_first_order_provenance(features, panel[0])
    series, cross, industries, _, days = features
    calendar = cross[0]
    indices = {day: idx for idx, day in enumerate(calendar)}
    candidate, review_audit = {}, []
    for idx, order in native.items():
        day = days[idx]
        end = indices[day]
        window = calendar[max(0, end - 60) : end + 1]
        uncertain_names = set().union(*(uncertain.get(d, ()) for d in window))
        selected, audit = signal_funnel.correlation_shortlist(
            rankings[idx], industries, series, window, uncertain_names
        )
        native_names = order["breadth"]
        weight = next(iter(native_names.values()), 0)
        candidate[idx] = {**order, "breadth": dict.fromkeys(selected, weight)}
        review_audit.append(
            {
                "review": str(day),
                "prior_close_regime": regime_name(day, cross),
                "rank_pool_count": len(rankings[idx]),
                "reference": list(native_names),
                "correlation": selected,
                "removed_slots": len(native_names.keys() - set(selected)),
                "added_slots": len(set(selected) - native_names.keys()),
                **audit,
            }
        )
    return {"reference": native, "correlation": candidate}, review_audit


def expanded_volume_confirmation(  # noqa: C901 - frozen selection change with matched execution and continuous prefixes
    panel,
    features,
    ranks,
    actions,
    locks,
    blocked,
    marks,
    announced,
    cross,
    transfers,
    bonus,
    uncertain,
    receipt,
    be_marks,
    *,
    correlation_uncertain=None,
):
    days = panel[-1]
    timing_path = (
        study.HERE / "nifty500_calendar_timing_be_vtl_eq_scale_2026-12-16.json"
    )
    timing_bytes = timing_path.read_bytes()
    timing = json.loads(timing_bytes)
    restored = json.loads(
        (study.HERE / "nifty500_expanded_calendar_restoration.json").read_bytes()
    )
    if (
        timing["baseline_sha256"] != SWITCH_REFERENCE_SHA256
        or timing["window"] != [str(days[0]), str(days[-1])]
        or timing["scored_sessions"] != len(days)
        or restored["archive_audit_receipt"] != receipt
    ):
        raise ValueError(
            "matched signal trial requires the frozen corrected EQ-only timing account"
        )
    if correlation_uncertain is None:
        targets, selection = signed_volume_targets(panel, features)
        trial = "signed_traded_value"
        filename = "nifty500_volume_confirmation_2026-12-16.json"
    else:
        targets, selection = correlation_targets(panel, features, correlation_uncertain)
        trial = "correlation"
        filename = "nifty500_rank_first_correlation_2026-12-17.json"
    split = next(i for i, day in enumerate(days) if day.year == 2026)
    results = []
    check = (
        *practical_gates.METRICS,
        "new_entries",
        "closed_round_trips",
        "fees_inr",
        "turnover_inr",
    )
    for bps in (25, 50):
        control = next(
            row
            for row in timing["scores"]
            if row["arm"] == "offset_0" and row["bps"] == bps
        )
        records = {}
        for mode, orders in targets.items():
            curve, fills = matrix_account(
                panel,
                features,
                ranks,
                orders,
                "breadth_buffer",
                bps,
                1_000_000,
                actions,
                locks,
                entry_blocked=blocked,
                gap_marks=marks,
                announced_exits=announced,
                reserve_by_rank=True,
                position_transfers=transfers,
                bonus_trade_restrictions=bonus,
                whole_shares=True,
            )
            if any(
                phase != "OPEN" or name in be_marks.get(day, {})
                for day, phase, name, *_ in fills
            ):
                raise ValueError(
                    "matched signal trial used execution other than an admitted raw EQ open"
                )
            conflicts = unresolved_positions_during_replay(
                days, fills, actions, uncertain, transfers
            )
            metrics, _ = summarize(
                panel,
                curve,
                fills,
                bps,
                cross,
                share_actions=actions,
                gap_marks=marks,
                verified_close_marks=be_marks,
                position_transfers=transfers,
            )
            valid = not conflicts and not metrics["held_unpriced_sessions"]
            if mode == "reference" and (
                not valid
                or not control["accounting_valid_for_comparison"]
                or not isclose(
                    curve[-1], control["ending_nav_inr"], rel_tol=0, abs_tol=0.01
                )
                or any(
                    not isclose(
                        metrics[key],
                        control["metrics"][key],
                        rel_tol=1e-10,
                        abs_tol=1e-8,
                    )
                    for key in check
                )
            ):
                raise ValueError(
                    "matched signal trial reference differs from the frozen corrected offset-0 account"
                )
            prefix = days[:split]
            prefix_fills = [f for f in fills if f[0] <= prefix[-1]]
            with patch.object(study, "END", prefix[-1]):
                earlier, _ = summarize(
                    (*panel[:-1], prefix),
                    curve[: split + 1],
                    prefix_fills,
                    bps,
                    cross,
                    share_actions={
                        day: action
                        for day, action in actions.items()
                        if day <= prefix[-1]
                    },
                    gap_marks=marks,
                    verified_close_marks=be_marks,
                    position_transfers={
                        day: items
                        for day, items in transfers.items()
                        if day <= prefix[-1]
                    },
                )
            prefix_valid = not earlier["held_unpriced_sessions"] and not any(
                date.fromisoformat(d) <= prefix[-1] for d, _ in conflicts
            )
            records[mode] = {
                "mode": mode,
                "bps": bps,
                "accounting_valid": valid,
                "held_unpriced_sessions": metrics["held_unpriced_sessions"],
                "ever_unpriced_symbols": metrics["ever_unpriced_symbols"],
                "unresolved_held_events": conflicts,
                "fill_count": len(fills),
                "ending_nav_inr": curve[-1] if valid else None,
                "full": metrics if valid else None,
                "through_2025": earlier if prefix_valid else None,
                "recovery": peak_drawdown_recovery(days, curve) if valid else None,
                "through_2025_recovery": peak_drawdown_recovery(
                    prefix, curve[: split + 1]
                )
                if prefix_valid
                else None,
            }
        variant = records[trial]
        reference = records["reference"]
        for period in ("full", "through_2025"):
            variant[f"{period}_comparison"] = (
                practical_gates.compare(variant[period], reference[period])
                if variant[period] is not None and reference[period] is not None
                else None
            )
        results.extend(records.values())
        print(
            f"{trial} {bps} bps: accounting valid={variant['accounting_valid']}",
            flush=True,
        )
    out = study.HERE / filename
    payload = (
        json.dumps(
            {
                "reference_sha256": hashlib.sha256(timing_bytes).hexdigest(),
                "window": timing["window"],
                "capital_inr": 1_000_000,
                "scored_sessions": len(days),
                "scores": results,
                "selection": selection,
                **(
                    {
                        "correlation_policy": {
                            "minimum": 0.70,
                            "returns": 60,
                            "industry_limit": 2,
                            "issuer_cap": None,
                            "archived_runner_sha256": "78ab1de8ba0ad9e54f2458a713b72915633efca27488b40e5d8617de3c3ae710",
                        }
                    }
                    if correlation_uncertain is not None
                    else {}
                ),
            },
            indent=2,
            allow_nan=False,
        )
        + "\n"
    )
    try:
        with out.open("x") as output:
            output.write(payload)
    except FileExistsError:
        if out.read_text() != payload:
            raise ValueError(
                "saved matched signal result differs from this replay"
            ) from None


def cash_shortfall_retry_blocks(days, actions, transfers, bonus, uncertain):
    blocks = {}
    pending_units = {}
    for day in days:
        pending_units.update(
            {name: listing for name, (listing, _) in bonus.get(day, {}).items()}
        )
        pending_units = {
            name: listing for name, listing in pending_units.items() if day < listing
        }
        custody = transfers.get(day, {})
        blocks[day] = (
            set(uncertain.get(day, ()))
            | set(actions.get(day, {}))
            | (custody.keys() | set(custody.values()) | pending_units.keys())
        )
    return blocks


def verify_cash_shortfall_retries(days, fills, evidence, bps):  # noqa: C901 - funding, timing and fill reconciliation
    by_open = {}
    for day, _, name, side, qty, price, _, sleeve in fills:
        by_open.setdefault((str(day), str(sleeve), name, side), []).append((qty, price))
    positions = {str(day): i for i, day in enumerate(days)}
    reviewed = {(row["review"], row["sleeve"]): row for row in evidence["reviews"]}
    totals = Counter()
    seen = set()
    fee = bps / 20000
    for (review, sleeve), row in reviewed.items():
        opening = row["close"]
        if positions[opening] != positions[review] + 1:
            raise ValueError("sale evidence is outside the scheduled review opening")
        proceeds = sum(
            min(qty, allowed) * price * (1 - fee)
            for name, allowed in row["planned_sells"].items()
            for qty, price in by_open.get((opening, str(sleeve), name, "SELL"), ())
        )
        if abs(proceeds - row["sale_proceeds_inr"]) > 1e-6:
            raise ValueError(
                "retry funding differs from the scheduled sell fill ledger"
            )
    for event in evidence["opportunities"]:
        group = (event["review"], event["sleeve"])
        review = reviewed[group]
        key = (*group, event["symbol"])
        if key in seen or positions[event["decision"]] != positions[group[0]] + 1:
            raise ValueError(
                "cash-shortfall retry duplicated or used the wrong decision date"
            )
        seen.add(key)
        if "reserved_inr" not in event:
            continue
        if (
            not 0
            < event["shares"]
            <= event["requested"] - event["original_reservation"]
        ):
            raise ValueError("cash-shortfall retry exceeded the original unmet shares")
        reservation = event["shares"] * event["limit"] * (1 + fee)
        totals[group] += reservation
        if (
            reservation != event["reserved_inr"]
            or totals[group]
            > min(
                event["close_cash_inr"],
                review["sale_proceeds_inr"],
                event["fundable_room_inr"],
            )
            + 1e-6
            or positions[event["execution"]] != positions[event["decision"]] + 1
        ):
            raise ValueError("cash-shortfall funding or opening timing failed")
        actual = by_open.get(
            (event["execution"], str(group[1]), event["symbol"], "BUY"), []
        )
        expected = (
            [(event["filled_shares"], event["raw_open"])]
            if event["filled_shares"]
            else []
        )
        if actual != expected or (expected and event["raw_open"] > event["limit"]):
            raise ValueError("cash-shortfall reservation and unique actual fill differ")
    if sum(row["denied_names"] for row in reviewed.values()) != len(seen):
        raise ValueError("cash-shortfall opportunity count differs")


def dated_retry_issuer_lookup(data, key_by_isin):
    """Bind replay securities to issuer IDs using their first admitted session."""
    bindings = {}
    for isin, name in key_by_isin.items():
        if name not in data or not data[name].bars:
            continue
        if not _valid_isin(isin) or not isin.startswith(("INE", "IN9")):
            continue
        if name in bindings:
            raise ValueError("ambiguous cash-shortfall issuer binding")
        bindings[name] = (data[name].bars[0].session, isin[3:7])

    def lookup(day, name):
        active = bindings.get(name)
        return active[1] if active is not None and active[0] <= day else None

    return lookup


def verify_retry_issuer_absence(evidence):
    reviews = {(r["review"], r["sleeve"]): r for r in evidence["reviews"]}
    used = set()
    counts = Counter()
    for event in evidence["opportunities"]:
        decision = event["decision"]
        issuer = event["issuer"]
        review = reviews[event["review"], event["sleeve"]]
        existing = set(review["issuer_snapshot"].get(issuer, ()))
        if (decision, issuer) in used:
            existing.add("supplemental_pending_buy")
        if event["status"] == "issuer_already_occupied":
            if not existing or existing != set(event["issuer_occupancy"]):
                raise ValueError("incorrect retry issuer occupancy veto")
            counts.update(existing)
        if "reserved_inr" in event:
            if issuer is None or existing or review["unresolved_issuers"]:
                raise ValueError(
                    "retry reservation was exposed to an existing or unknown issuer"
                )
            used.add((decision, issuer))
    return counts


def paired_block_indexes(generator, sessions, block):
    """Sample only complete overlapping blocks and trim the final concatenated block."""
    if not 1 <= block <= sessions:
        raise ValueError("invalid block length for paired daily samples")
    starts = [
        generator.randrange(sessions - block + 1) for _ in range(0, sessions, block)
    ]
    indexes = [index for start in starts for index in range(start, start + block)]
    return starts, indexes[:sessions]


def compounded_sample_metrics(
    gross_returns, indexes, starting_cash, annualization_days
):
    nav = [starting_cash]
    for index in indexes:
        nav.append(nav[-1] * gross_returns[index])
    stats = rotation.summary(nav, annualization_days)
    return stats["cagr"], -stats["dd"]


def percentile_bounds(values):
    limits = statistics.quantiles(values, n=40, method="inclusive")
    return {"p2_5": limits[0], "p97_5": limits[-1]}


def paired_retry_block_intervals(
    curves, annualization_days, *, lengths=(20, 60), samples=2000, seed=500
):
    sessions = len(next(iter(curves.values()))) - 1
    if (
        annualization_days < 1
        or samples < 2
        or any(
            len(curve) != sessions + 1 or any(not isfinite(v) or v <= 0 for v in curve)
            for curve in curves.values()
        )
    ):
        raise ValueError("unaligned or invalid paired NAV")
    daily = {
        key: [close / prior for prior, close in zip(curve[:-1], curve[1:], strict=True)]
        for key, curve in curves.items()
    }
    intervals = []
    for block in lengths:
        generator = Random(seed)  # noqa: S311 - reproducible statistical sampling
        draws = hashlib.sha256()
        outcome = defaultdict(lambda: ([], []))
        paired = defaultdict(lambda: ([], []))
        for _ in range(samples):
            starts, indexes = paired_block_indexes(generator, sessions, block)
            draws.update((json.dumps(starts, separators=(",", ":")) + "\n").encode())
            scores = {
                key: compounded_sample_metrics(
                    values, indexes, curves[key][0], annualization_days
                )
                for key, values in daily.items()
            }
            for (bps, arm), (cagr, dd) in scores.items():
                outcome[bps, arm][0].append(cagr)
                outcome[bps, arm][1].append(dd)
                if arm != "native":
                    native_cagr, native_dd = scores[bps, "native"]
                    paired[bps, arm][0].append(cagr - native_cagr)
                    paired[bps, arm][1].append(dd - native_dd)
        intervals.append(
            {
                "block_sessions": block,
                "sample_count": samples,
                "seed": seed,
                "shared_block_starts_sha256": draws.hexdigest(),
                "accounts": [
                    {
                        "bps": bps,
                        "arm": arm,
                        "cagr_pct": percentile_bounds(cagr),
                        "drawdown_pct": percentile_bounds(dd),
                    }
                    for (bps, arm), (cagr, dd) in outcome.items()
                ],
                "paired_retry_minus_native": [
                    {
                        "bps": bps,
                        "arm": arm,
                        "cagr_pp": percentile_bounds(cagr),
                        "drawdown_pp_positive_is_worse": percentile_bounds(dd),
                    }
                    for (bps, arm), (cagr, dd) in paired.items()
                ],
            }
        )
    return intervals


def retry_uncertainty_csv(days, labels, curves):
    """Serialize exact float round-trip close NAV on the shared date grid."""
    if (
        len(days) != len(labels)
        or len(set(days)) != len(days)
        or list(days) != sorted(days)
    ):
        raise ValueError("unaligned or duplicate dates in the NAV export")
    if any(len(curve) != len(days) + 1 for curve in curves.values()):
        raise ValueError("NAV path lacks a starting value or a daily close")
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(
        ["session", "prior_close_regime", *(f"{arm}_{bps}bps" for bps, arm in curves)]
    )
    for i, (day, label) in enumerate(zip(days, labels, strict=True), start=1):
        writer.writerow([day, label, *(curve[i] for curve in curves.values())])
    return output.getvalue()


def verify_retry_opportunity_roundoff(expected, actual):
    """Validate a legacy diagnostic log independently of the exact NAV and fill gate."""

    def indexed(rows):
        by_key = {(row["review"], row["sleeve"], row["symbol"]): row for row in rows}
        if len(by_key) != len(rows):
            raise ValueError("duplicate diagnostic opportunity")
        return by_key

    before, after = indexed(expected), indexed(actual)
    if before.keys() != after.keys():
        raise ValueError("legacy diagnostic opportunity identities differ")
    money_fields = {
        "close_cash_inr",
        "fundable_room_inr",
        "reserved_inr",
        "sale_proceeds_inr",
    }
    gaps = {}
    changed = 0
    for key, original in before.items():
        observed = after[key]
        if original.keys() != observed.keys():
            raise ValueError("legacy diagnostic opportunity fields differ")
        fields = [name for name, value in original.items() if observed[name] != value]
        if fields:
            changed += 1
        for name in fields:
            if name not in money_fields or abs(original[name] - observed[name]) > 1e-8:
                raise ValueError(
                    f"legacy diagnostic opportunity changed at {key}: {name}"
                )
            gaps[name] = max(gaps.get(name, 0), abs(original[name] - observed[name]))
    return {
        "matched_opportunities": len(before),
        "changed_monetary_rows": changed,
        "largest_absolute_inr_differences": gaps,
        "event_order_changed": list(before) != list(after),
    }


def verify_frozen_retry_uncertainty_accounts(
    replay, frozen, curve_keys, opportunity_checks
):
    account_keys = {(row["bps"], row["arm"]) for row in replay["results"]}
    expected_keys = {(row["bps"], row["arm"]) for row in frozen["results"]}
    if (
        len(account_keys) != 6
        or account_keys != expected_keys
        or account_keys != curve_keys
    ):
        raise ValueError("incomplete six-account uncertainty grid")
    frozen_accounts = {(row["bps"], row["arm"]): row for row in frozen["results"]}
    diagnostic_digests = []
    for row in replay["results"]:
        key = row["bps"], row["arm"]
        expected = frozen_accounts[key]
        detail = "opportunity_receipt_sha256"
        if {k: v for k, v in row.items() if k != detail} != {
            k: v for k, v in expected.items() if k != detail
        }:
            raise ValueError(f"frozen NAV, fill or account record differs at {key}")
        if row[detail] != expected[detail]:
            diagnostic_digests.append(
                {
                    "bps": key[0],
                    "arm": key[1],
                    "frozen_sha256": expected[detail],
                    "replayed_sha256": row[detail],
                    "verbose_ledger_check": opportunity_checks.get(key),
                }
            )
    return diagnostic_digests


def retain_retry_uncertainty(
    days, cross, curves, replay, frozen_path, opportunity_checks
):
    frozen_bytes = frozen_path.read_bytes()
    frozen = json.loads(frozen_bytes)
    if (
        replay["window"] != frozen["window"]
        or replay["sessions"] != frozen["sessions"]
        or replay["reference_sha256"] != frozen["reference_sha256"]
        or replay["unrestricted_sha256"] != frozen["unrestricted_sha256"]
    ):
        raise ValueError(
            "six-account uncertainty replay differs from its frozen receipt"
        )
    diagnostic_digests = verify_frozen_retry_uncertainty_accounts(
        replay, frozen, curves.keys(), opportunity_checks
    )
    official_path = study.HERE / "official_nifty500_price.json"
    official_quotes = official_nifty500_price(
        days, official_path, allowed_extra=frozenset()
    )
    missing = sorted(set(official_quotes) - set(days))
    labels = [regime_name(day, cross) for day in days]
    regime_counts = Counter(labels)
    episode_counts = Counter(
        regime for i, regime in enumerate(labels) if i == 0 or regime != labels[i - 1]
    )
    annualization_days = (days[-1] - days[0]).days + 1
    observed = []
    for account in replay["results"]:
        bps, arm = account["bps"], account["arm"]
        curve = curves[bps, arm]
        if (
            not account["valid"]
            or curve[0] != replay["capital_inr"]
            or paper_digest(curve) != account["nav_sha256"]
            or regime_counts
            != {
                label: r["sessions"]
                for label, r in account["metrics"]["daily_regimes"].items()
            }
        ):
            raise ValueError(
                "account NAV, starting capital or regime alignment differs"
            )
        metrics = account["metrics"]
        complete = {
            year: value
            for year, value in metrics["annual_return_pct"].items()
            if int(year) < days[-1].year
        }
        observed.append(
            {
                "bps": bps,
                "arm": arm,
                "nav_sha256": account["nav_sha256"],
                "fills_sha256": account["fills_sha256"],
                "cagr_pct": metrics["cagr"],
                "drawdown_pct": -metrics["dd"],
                "observed_annual_return_pct": metrics["annual_return_pct"],
                "complete_years_annualized_pct": 100
                * (
                    prod(1 + v / 100 for v in complete.values()) ** (1 / len(complete))
                    - 1
                ),
            }
        )
    columns = {f"{arm}_{bps}bps": curve for (bps, arm), curve in curves.items()}
    csv_content = retry_uncertainty_csv(days, labels, curves)
    parsed = list(csv.DictReader(io.StringIO(csv_content)))
    if any(
        paper_digest([curve[0], *(float(row[name]) for row in parsed)])
        != paper_digest(curve)
        for name, curve in columns.items()
    ):
        raise ValueError("NAV CSV failed exact round trip")
    interval_content = {
        "window": replay["window"],
        "sessions": len(days),
        "annualization_days": annualization_days,
        "starting_cash_inr_per_account": replay["capital_inr"],
        "prior_study_sha256": hashlib.sha256(frozen_bytes).hexdigest(),
        "runner_sha256": replay["runner_sha256"],
        "engine_sha256": replay["engine_sha256"],
        "official_calendar_receipt_sha256": hashlib.sha256(
            official_path.read_bytes()
        ).hexdigest(),
        "official_sessions": len(official_quotes),
        "missing_official_sessions": list(map(str, missing)),
        "dates_sha256": paper_digest(list(map(str, days))),
        "nav_csv_sha256": hashlib.sha256(csv_content.encode()).hexdigest(),
        "regime_sessions": regime_counts,
        "regime_episodes": episode_counts,
        "sessions_by_year": Counter(str(day.year) for day in days),
        "complete_years": list(range(days[0].year, days[-1].year)),
        "partial_year": days[-1].year,
        "observed": observed,
        "diagnostic_opportunity_digest_differences": diagnostic_digests,
        "samples": paired_retry_block_intervals(curves, annualization_days),
    }
    files = {
        "nifty500_rank_first_retry_daily_nav_2026-12-17_v1.csv": csv_content,
        "nifty500_rank_first_retry_uncertainty_2026-12-17_v1.json": (
            json.dumps(interval_content, indent=2, sort_keys=True, allow_nan=False)
            + "\n"
        ),
    }
    for name, content in files.items():
        path = study.HERE / name
        try:
            with path.open("x", encoding="utf-8", newline="") as output:
                output.write(content)
        except FileExistsError:
            if path.read_bytes() != content.encode():
                raise ValueError(
                    f"existing retry uncertainty evidence differs: {name}"
                ) from None


def expanded_cash_shortfall_retry(  # noqa: C901 - compare frozen native accounts and audit permissions
    panel,
    features,
    actions,
    locks,
    blocked,
    marks,
    announced,
    cross,
    transfers,
    bonus,
    uncertain,
    verified_marks,
    *,
    restricted_issuer_lookup=None,
    uncertainty=False,
):
    days = panel[-1]
    source = study.HERE / "nifty500_daily_fresh_entries_2026-12-16.json"
    source_bytes = source.read_bytes()
    previous = json.loads(source_bytes)
    if (
        previous["window"] != [str(days[0]), str(days[-1])]
        or len(days) != 2961
        or previous["capital_inr"] != 1_000_000
        or previous["sleeve_phases"] != list(rotation.PHASES)
    ):
        raise ValueError(
            "cash-shortfall trial needs the frozen corrected full-window account"
        )
    orders = {
        i: rotation.targets(features, i, raw_series=panel[0], peer_relative=True)
        for i in range(0, len(days), 5)
    }
    retry_blocks = cash_shortfall_retry_blocks(
        days, actions, transfers, bonus, uncertain
    )
    restricted = restricted_issuer_lookup is not None
    prior_path = study.HERE / "nifty500_rank_first_cash_shortfall_retry_2026-12-17.json"
    prior_bytes = prior_path.read_bytes() if restricted else None
    prior = json.loads(prior_bytes) if restricted else None
    if restricted and (
        prior["reference_sha256"] != hashlib.sha256(source_bytes).hexdigest()
        or prior["window"] != previous["window"]
        or prior["sessions"] != len(days)
    ):
        raise ValueError("restricted retry controls differ in frozen dates or inputs")
    arms = (
        ("native", "cash_shortfall", "new_issuer_only")
        if restricted
        else ("native", "cash_shortfall")
    )
    results, curves, opportunity_checks = [], {}, {}
    for bps in (25, 50):
        reference = next(
            row
            for row in previous["results"]
            if row["arm"] == "reference" and row["bps"] == bps
        )
        native_metrics = unrestricted_metrics = None
        for arm in arms:
            audit = {"reviews": [], "opportunities": [], "retry_blocks": retry_blocks}
            if arm == "new_issuer_only":
                audit["issuer_at_close"] = restricted_issuer_lookup
            curve, fills = matrix_account(
                panel,
                features,
                {},
                orders,
                "breadth_buffer",
                bps,
                1_000_000,
                actions,
                locks,
                entry_blocked=blocked,
                gap_marks=marks,
                announced_exits=announced,
                reserve_by_rank=True,
                whole_shares=True,
                position_transfers=transfers,
                bonus_trade_restrictions=bonus,
                followup=("cash_shortfall", features, audit)
                if arm != "native"
                else None,
            )
            check_eq_chronology_fills(fills, verified_marks)
            if arm != "native":
                verify_cash_shortfall_retries(days, fills, audit, bps)
            issuer_vetoes = (
                verify_retry_issuer_absence(audit) if arm == "new_issuer_only" else {}
            )
            metrics, _ = summarize(
                panel,
                curve,
                fills,
                bps,
                cross,
                share_actions=actions,
                gap_marks=marks,
                position_transfers=transfers,
                verified_close_marks=verified_marks,
            )
            conflicts = unresolved_positions_during_replay(
                days, fills, actions, uncertain, transfers
            )
            valid = not conflicts and not metrics["held_unpriced_sessions"]
            if arm == "native":
                if not valid or (
                    not reference["valid"]
                    or metrics != reference["metrics"]
                    or abs(curve[-1] - reference["ending_nav_inr"]) > 0.01
                ):
                    raise ValueError("cash-shortfall native control differs")
                native_metrics = metrics
            if arm == "cash_shortfall":
                unrestricted_metrics = metrics if valid else None
            categories = defaultdict(Counter)
            for event in audit["opportunities"]:
                status = event["status"]
                category = "partial" if event["partial"] else "wholly_denied"
                group = categories[category]
                group[status] += 1
                group["unreserved_shares"] += event["unreserved_shares"]
                group["filled_shares"] += event["filled_shares"]
                if event["filled_shares"]:
                    group["filled_notional_inr"] += (
                        event["filled_shares"] * event["raw_open"]
                    )
            results.append(
                {
                    "arm": arm,
                    "bps": bps,
                    "valid": valid,
                    "metrics": metrics if valid else None,
                    "held_unpriced_sessions": metrics["held_unpriced_sessions"],
                    "unresolved_held_events": conflicts,
                    "ending_nav_inr": curve[-1] if valid else None,
                    "recovery": peak_drawdown_recovery(days, curve) if valid else None,
                    "comparison": practical_gates.compare(metrics, native_metrics)
                    if valid and arm != "native"
                    else None,
                    "retry_counts": categories,
                    "review_audit": audit["reviews"],
                    "opportunities": audit["opportunities"],
                    "fills_sha256": paper_digest(
                        [[str(day), *row] for day, *row in fills]
                    ),
                    "nav_sha256": paper_digest(curve),
                }
            )
            if restricted:
                record = results[-1]
                if arm != "new_issuer_only":
                    saved = next(
                        row
                        for row in prior["results"]
                        if row["arm"] == arm and row["bps"] == bps
                    )
                    if uncertainty and record != saved:
                        detail = "opportunities"
                        if {k: v for k, v in record.items() if k != detail} == {
                            k: v for k, v in saved.items() if k != detail
                        }:
                            opportunity_checks[bps, arm] = (
                                verify_retry_opportunity_roundoff(
                                    saved[detail], record[detail]
                                )
                            )
                            saved = {**saved, detail: record[detail]}
                    if record != saved:
                        differing = ", ".join(
                            sorted(
                                key
                                for key in record.keys() | saved.keys()
                                if record.get(key) != saved.get(key)
                            )
                        )
                        raise ValueError(
                            f"issuer trial changed the frozen {arm} control at "
                            f"{bps} bps in: {differing}"
                        )
                record["completed_review_count"] = len(record.pop("review_audit"))
                events = record.pop("opportunities")
                record["opportunity_count"] = len(events)
                record["opportunity_receipt_sha256"] = paper_digest(events)
                record["issuer_vetoes_by_occupancy"] = issuer_vetoes
                if arm == "new_issuer_only":
                    record["strict_drawdown_pass"] = (
                        valid and metrics["dd"] > -practical_gates.DRAWDOWN_CEILING
                    )
                    record["issuer_vetoes_by_year"] = Counter(
                        row["decision"][:4]
                        for row in events
                        if row["status"] == "issuer_already_occupied"
                    )
                    record["comparison_to_unrestricted"] = (
                        practical_gates.compare(metrics, unrestricted_metrics)
                        if valid and unrestricted_metrics is not None
                        else None
                    )
            if uncertainty:
                curves[bps, arm] = curve
            print(f"cash-shortfall {arm} at {bps} bps valid={valid}", flush=True)
    payload = {
        "window": previous["window"],
        "sessions": len(days),
        "capital_inr": 1_000_000,
        "reference_sha256": hashlib.sha256(source_bytes).hexdigest(),
        "results": results,
        "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "engine_sha256": hashlib.sha256(
            Path(precommitted.__file__).read_bytes()
        ).hexdigest(),
    }
    path = prior_path
    if restricted:
        payload["unrestricted_sha256"] = hashlib.sha256(prior_bytes).hexdigest()
        path = study.HERE / "nifty500_rank_first_new_issuer_retry_2026-12-17.json"
    if uncertainty:
        retain_retry_uncertainty(days, cross, curves, payload, path, opportunity_checks)
        return
    content = json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n"
    try:
        with path.open("x") as output:
            output.write(content)
    except FileExistsError:
        if path.read_text() != content:
            raise ValueError("saved cash-shortfall trial differs") from None


def daily_rank_first_schedule(days):
    return dict(zip(days, cycle(rotation.PHASES)))


def daily_rank_first_retention(book, ranking, weights, sectors, veto):
    if not weights:
        return {}
    incumbents = (
        name for name in ranking[:20] if book.get(name, 0) > 0 and name not in veto
    )
    preference = dict.fromkeys((*incumbents, *weights))
    return dict.fromkeys(
        rotation.choose(preference, sectors), next(iter(weights.values()))
    )


def audit_daily_rank_first_reviews(days, schedule, data, plans, fills):
    reviews = sorted((row["review"], row["sleeve"]) for row in plans)
    if reviews != [(day, str(schedule[day])) for day in days]:
        raise ValueError(
            "daily Rank-first did not review one rotating sleeve each session"
        )
    next_open = dict(zip(days[:-1], days[1:], strict=True))
    available = {}
    for plan in plans:
        close = plan["review"]
        if close not in next_open:
            continue
        for name, qty in plan["reserved"].items():
            series = data[name]
            limit = series.bars[series.date_to_idx[close]].close * 1.03
            available[next_open[close], plan["sleeve"], name] = qty, limit
    for day, phase, name, side, qty, price, _, sleeve in fills:
        if side == "BUY":
            planned_qty, limit = available.pop((day, sleeve, name), (0, 0))
            if planned_qty != qty or phase != "OPEN" or price > limit:
                raise ValueError(
                    "daily Rank-first buy differs from its prior-close plan"
                )
    return {
        "review_sessions": len(plans),
        "reviews_by_sleeve": Counter(sleeve for _, sleeve in reviews),
        "reserved_buy_orders": sum(len(row["reserved"]) for row in plans),
        "unfilled_next_open_reservations": len(available),
        "final_close_reservations": sum(
            len(row["reserved"]) for row in plans if row["review"] == days[-1]
        ),
    }


def daily_buy_frequency(days, fills):
    sessions = {row[0] for row in fills if row[3] == "BUY"}
    month_sessions = Counter(day.strftime("%Y-%m") for day in days)
    counts = Counter(day.strftime("%Y-%m") for day in sessions)
    months = {
        month: {
            "sessions": n,
            "unique_buy_dates": counts[month],
            "zero_buy_sessions": n - counts[month],
        }
        for month, n in month_sessions.items()
    }
    return {
        "unique_buy_dates": len(sessions),
        "zero_buy_sessions": len(days) - len(sessions),
        "median_buy_dates_per_complete_calendar_month": statistics.median(
            row["unique_buy_dates"]
            for month, row in months.items()
            if month != days[-1].strftime("%Y-%m")
        ),
        "by_month": months,
    }


def daily_issuer_review(  # noqa: C901 - close-time issuer and native reservation reconciliation
    states,
    day,
    reviewed_sleeve,
    plan,
    weights,
    data,
    lookup,
    restrict,
    *,
    previous_top_ten=None,
):
    """Remove disallowed reservations after the native plan, preserving its funding order."""
    if plan["review"] != day or int(plan["sleeve"]) != reviewed_sleeve:
        raise ValueError(
            "daily issuer observer did not receive the scheduled close plan"
        )
    state = next(s for s in states if s["sleeve"] == reviewed_sleeve)
    sells, buys = state["pending"]
    occupied, unknown = precommitted.issuer_retry_snapshot(
        [{**s, "pending": (sells, {})} if s is state else s for s in states],
        day,
        lookup,
    )
    held = {issuer for issuer, reasons in occupied.items() if "held" in reasons}
    reasons = Counter()
    vetoes = []
    accepted = {}
    for name in plan["shortlist"]:
        qty = state["book"].get(name, 0)
        series = data[name]
        at = series.date_to_idx.get(day)
        issuer = lookup(day, name)
        if name not in buys:
            if name in plan["reserved"]:
                reasons["native_exit_or_safety"] += 1
            elif name in plan["requested"]:
                reasons["insufficient_cash_to_reserve"] += 1
            elif at is None:
                reasons["missing_eq_close"] += 1
            else:
                target_shares = int(
                    weights[name] * state["equity"] / series.bars[at].close
                )
                reasons[
                    "target_below_one_share"
                    if not qty and not target_shares
                    else "no_buy_delta"
                    if target_shares <= qty
                    else "native_turnover_buffer"
                ] += 1
            continue
        quantity, limit = buys[name]
        if quantity != plan["reserved"].get(name):
            raise ValueError("issuer observer changed native reservation size")
        if previous_top_ten is not None and qty <= 0 and name not in previous_top_ten:
            reasons["not_in_previous_top_ten"] += 1
            vetoes.append(
                {
                    "symbol": name,
                    "issuer": issuer,
                    "reason": "not_in_previous_top_ten",
                    "occupancy": [],
                    "quantity": quantity,
                }
            )
            buys.pop(name)
            continue
        flags = occupied.get(issuer, ())
        if restrict and qty <= 0 and (issuer is None or unknown or flags):
            cause = (
                "issuer_identity_unavailable"
                if issuer is None or unknown
                else "issuer_already_occupied"
            )
            reasons[cause] += 1
            vetoes.append(
                {
                    "symbol": name,
                    "issuer": issuer,
                    "reason": cause,
                    "occupancy": sorted(flags),
                    "quantity": quantity,
                }
            )
            buys.pop(name)
            continue
        accepted[name] = {
            "issuer": issuer,
            "quantity": quantity,
            "limit": limit,
            "local_add": qty > 0,
        }
        if issuer is not None:
            occupied[issuer].add("same_close_pending_buy")
    if not plan["shortlist"]:
        reasons["no_eligible_target"] += 1
    if set(buys) != accepted.keys():
        raise ValueError("issuer observer did not account for every original buy")
    return {
        "review": str(day),
        "sleeve": str(reviewed_sleeve),
        "shortlist_count": len(plan["shortlist"]),
        "native_reserved_count": len(plan["reserved"]),
        "orders": accepted,
        "vetoes": vetoes,
        "close_reasons": reasons,
        "held_issuers": sorted(held),
        "unresolved_occupied": sorted(unknown),
    }


def daily_issuer_open_audit(  # noqa: C901 - align close reservations and next-open portfolio fills
    days,
    data,
    decisions,
    fills,
    actions,
    locks,
    blocked,
    announced,
):
    opening_buys = {}
    for day, phase, name, side, qty, price, _, sleeve in fills:
        if side == "BUY":
            key = str(day), sleeve, name
            if phase != "OPEN" or key in opening_buys:
                raise ValueError("duplicate or non-opening daily issuer fill")
            opening_buys[key] = qty, price
    dated = []
    all_close_reasons, empty_reasons, open_reasons, buy_types = (
        Counter(),
        Counter(),
        Counter(),
        Counter(),
    )
    for i, decision in enumerate(decisions):
        if decision["review"] != str(days[i]):
            raise ValueError("misaligned daily issuer decisions")
        long_issuers = set(decision["held_issuers"])
        day_reasons, filled_types = Counter(), Counter()
        expected = decision["orders"]
        for name, order in expected.items():
            if i + 1 == len(days):
                day_reasons["after_replay_cutoff"] += 1
                continue
            day = days[i + 1]
            key = str(day), decision["sleeve"], name
            fill = opening_buys.pop(key, None)
            if fill is not None:
                quantity, price = fill
                if quantity != order["quantity"] or price > order["limit"]:
                    raise ValueError(
                        "daily issuer fill exceeded the sealed quantity or limit"
                    )
                issuer = order["issuer"]
                kind = (
                    "existing_sleeve_add"
                    if order["local_add"]
                    else "issuer_unresolved"
                    if issuer is None or decision["unresolved_occupied"]
                    else "existing_issuer_new_holding"
                    if issuer in long_issuers
                    else "new_portfolio_issuer"
                )
                if issuer is not None:
                    long_issuers.add(issuer)
                filled_types[kind] += 1
                continue
            veto = precommitted.pullback_veto(
                day, name, actions, locks, blocked, announced
            )
            status, _ = precommitted.pullback_open(
                data[name], day, order["limit"], veto
            )
            if status == "filled":
                raise ValueError(
                    "daily issuer reservation has unexplained missing fill"
                )
            day_reasons[status] += 1
        all_close_reasons.update(decision["close_reasons"])
        if not expected:
            empty_reasons.update(decision["close_reasons"].keys())
        open_reasons.update(day_reasons)
        buy_types.update(filled_types)
        dated.append(
            {
                "review": decision["review"],
                "sleeve": decision["sleeve"],
                "opening": str(days[i + 1]) if i + 1 < len(days) else None,
                "shortlist_count": decision["shortlist_count"],
                "native_reserved_count": decision["native_reserved_count"],
                "placed": len(expected),
                "vetoes": decision["vetoes"],
                "close_reasons": decision["close_reasons"],
                "filled": filled_types,
                "opening_failures": day_reasons,
            }
        )
    if opening_buys or len(dated) != len(days):
        raise ValueError(
            "daily issuer ledger contains buys or dates outside its reviewed plan"
        )
    return {
        "close_reasons_by_candidate": all_close_reasons,
        "no_plan_reviews_by_reason": empty_reasons,
        "no_plan_reviews": sum(not row["placed"] for row in dated),
        "opening_dispositions": open_reasons,
        "buy_fill_types": buy_types,
        "review_ledger": dated,
        "review_decisions_sha256": paper_digest(decisions),
    }


def compact_daily_persistence_ledger(audit, orders, days):
    """Reconcile candidate vetoes and summarize fresh issuers by actual fill month."""
    dated = audit.pop("review_ledger")
    monthly = defaultdict(Counter)
    for i, row in enumerate(dated):
        review = date.fromisoformat(row["review"])
        if review != days[i]:
            raise ValueError("two-close audit differs from the trading calendar")
        close_month = monthly[review.strftime("%Y-%m")]
        close_month["reviews"] += 1
        close_month["empty_plans"] += not row["placed"]
        prior = orders[i - 1]["breadth"] if i else {}
        for event in row["vetoes"]:
            if (
                event["reason"] != "not_in_previous_top_ten"
                or event["symbol"] in prior
                or event["symbol"] not in orders[i]["breadth"]
            ):
                raise ValueError(
                    "two-close veto differs from its two native shortlists"
                )
            close_month["two_close_vetoes"] += 1
        if row["opening"] is None:
            close_month["unobserved_open_orders"] += row["placed"]
            continue
        opening_month = monthly[row["opening"][:7]]
        opening_month["observed_open_plans"] += bool(row["placed"])
        opening_month["failed_open_orders"] += sum(row["opening_failures"].values())
        opening_month["buy_dates"] += bool(row["filled"])
        opening_month["fresh_issuer_buy_dates"] += (
            row["filled"].get("new_portfolio_issuer", 0) > 0
        )
        opening_month.update(row["filled"])
    audit["review_ledger_sha256"] = paper_digest(dated)
    audit["review_sessions"] = len(dated)
    audit["fresh_issuer_buy_dates"] = sum(
        row["fresh_issuer_buy_dates"] for row in monthly.values()
    )
    audit["by_month"] = monthly


def expanded_rank_first_daily_issuer_limit(  # noqa: C901 - paired execution, identity and accounting evidence
    panel,
    features,
    actions,
    locks,
    blocked,
    marks,
    announced,
    cross,
    transfers,
    bonus,
    uncertain,
    verified_marks,
    lookup,
    *,
    persistence=False,
):
    days = panel[-1]
    source = study.HERE / "nifty500_rank_first_daily_only_2026-12-17_v1.json"
    prior = source.read_bytes()
    frozen = json.loads(prior)
    if frozen["window"] != [str(days[0]), str(days[-1])] or len(days) != 2961:
        raise ValueError("daily issuer study requires the corrected frozen calendar")
    orders = {
        i: rotation.targets(features, i, raw_series=panel[0], peer_relative=True)
        for i in range(len(days))
    }
    schedule = daily_rank_first_schedule(days)
    prior_issuer_path = (
        study.HERE / "nifty500_rank_first_daily_issuer_limit_2026-12-17_v1.json"
    )
    prior_issuer_bytes = prior_issuer_path.read_bytes() if persistence else None
    prior_issuer = json.loads(prior_issuer_bytes) if persistence else None
    results = []
    for bps in (25, 50):
        for candidate in (False, True):
            restrict = candidate and not persistence
            plans, decisions = [], []
            curve, fills = matrix_account(
                panel,
                features,
                {},
                orders,
                "breadth_buffer",
                bps,
                frozen["capital_inr"],
                actions,
                locks,
                entry_blocked=blocked,
                gap_marks=marks,
                announced_exits=announced,
                reserve_by_rank=True,
                whole_shares=True,
                position_transfers=transfers,
                bonus_trade_restrictions=bonus,
                selection_events=plans,
                review_schedule=schedule,
                daily_issuer_audit=(
                    lookup,
                    restrict,
                    decisions,
                    persistence and candidate,
                ),
            )
            # Preserve the old sleeve-major serialization for exact ledger comparisons.
            fills.sort(key=lambda row: int(row[-1]))
            check_eq_chronology_fills(fills, verified_marks)
            audit = daily_issuer_open_audit(
                days, panel[0], decisions, fills, actions, locks, blocked, announced
            )
            metrics, _ = summarize(
                panel,
                curve,
                fills,
                bps,
                cross,
                share_actions=actions,
                gap_marks=marks,
                position_transfers=transfers,
                verified_close_marks=verified_marks,
            )
            conflicts = unresolved_positions_during_replay(
                days, fills, actions, uncertain, transfers
            )
            valid = not conflicts and not metrics["held_unpriced_sessions"]
            nav_hash = paper_digest(curve)
            fills_hash = paper_digest([[str(day), *row] for day, *row in fills])
            frequency = daily_buy_frequency(days, fills)
            arm = (
                ("daily_two_close" if persistence else "daily_issuer_limit")
                if candidate
                else "daily"
            )
            if not candidate:
                expected = next(
                    r
                    for r in frozen["results"]
                    if r["arm"] == "daily" and r["bps"] == bps
                )
                if (
                    not expected["valid"]
                    or not valid
                    or nav_hash != expected["nav_sha256"]
                    or fills_hash != expected["fills_sha256"]
                    or metrics != expected["metrics"]
                    or frequency != expected["buy_frequency"]
                ):
                    raise ValueError(
                        f"daily issuer study failed exact plain-daily parity at {bps} bps"
                    )
            if restrict and any(
                audit["buy_fill_types"].get(kind, 0)
                for kind in ("existing_issuer_new_holding", "issuer_unresolved")
            ):
                raise ValueError(
                    "daily issuer limit passed a duplicate or unresolved new holding"
                )
            if persistence:
                if not candidate:
                    previous_audit = next(
                        r
                        for r in prior_issuer["results"]
                        if r["arm"] == "daily" and r["bps"] == bps
                    )
                    if any(audit[k] != previous_audit[k] for k in audit):
                        raise ValueError(
                            f"two-close daily decision and issuer baseline differs at {bps} bps"
                        )
                compact_daily_persistence_ledger(audit, orders, days)
            results.append(
                {
                    "arm": arm,
                    "bps": bps,
                    "valid": valid,
                    "metrics": metrics,
                    "ending_nav_inr": curve[-1],
                    "unresolved_held_events": conflicts,
                    "recovery": peak_drawdown_recovery(days, curve),
                    "buy_frequency": frequency,
                    "nav_sha256": nav_hash,
                    "fills_sha256": fills_hash,
                    **audit,
                }
            )
            print(f"daily issuer study {arm} {bps} bps valid={valid}", flush=True)
    payload = {
        "window": frozen["window"],
        "sessions": len(days),
        "capital_inr": frozen["capital_inr"],
        "plain_daily_source_sha256": hashlib.sha256(prior).hexdigest(),
        "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "engine_sha256": hashlib.sha256(
            Path(precommitted.__file__).read_bytes()
        ).hexdigest(),
        "results": results,
    }
    path = prior_issuer_path
    if persistence:
        payload["prior_daily_issuer_audit_sha256"] = hashlib.sha256(
            prior_issuer_bytes
        ).hexdigest()
        path = study.HERE / "nifty500_rank_first_daily_two_close_2026-12-17_v1.json"
    content = (
        json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False)
        + "\n"
    )
    try:
        with path.open("x") as output:
            output.write(content)
    except FileExistsError:
        if path.read_text() != content:
            raise ValueError("saved daily issuer study differs") from None


def daily_retention_decision_regimes(features, orders):
    """Use the decision-close liquid cohort before trend/momentum selection."""
    data, cross, _, _, days = features
    calendar = cross[0]
    indices = {day: i for i, day in enumerate(calendar)}
    evidence = {}
    for review, day in enumerate(days):
        cohort = orders[review]["liquid"]
        values = []
        market_index = indices[day]
        if market_index >= 20:
            prior = calendar[market_index - 20]
            for symbol in cohort:
                series = data[symbol]
                close_index = series.date_to_idx.get(day)
                prior_index = series.date_to_idx.get(prior)
                if close_index is None or prior_index != close_index - 20:
                    continue
                close, anchor = (
                    series.bars[i].close for i in (close_index, prior_index)
                )
                if isfinite(close) and isfinite(anchor) and close > 0 and anchor > 0:
                    values.append(100 * (close - anchor) / anchor)
        median = statistics.median(values) if values else None
        label = (
            "unknown"
            if median is None
            else "bear"
            if median < -2
            else "rally"
            if median > 2
            else "sideways"
        )
        evidence[day] = (label, len(cohort), len(values), median)
    return evidence


def daily_retention_switch_audit(days, decisions, plans, fills, reasons, retention):
    """Group choices and paid fees by the actual decision close."""
    groups = defaultdict(Counter)
    plans = {(row["review"], row["sleeve"]): row for row in plans}
    next_open = dict(pairwise(days))
    prior_close = {opening: day for day, opening in next_open.items()}
    opening_switches = defaultdict(Counter)
    for (day, _), row in plans.items():
        label, eligible, measured, _ = decisions[day]
        bucket = groups[label]
        bucket["reviews"] += 1
        bucket["eligible_name_sessions"] += eligible
        bucket["scored_name_sessions"] += measured
        added = set(row["shortlist"]) - row["held"]
        removed = row["held"] - set(row["shortlist"])
        bucket["target_open_slots"] += len(added)
        bucket["target_remove_slots"] += len(removed)
        bucket["paired_target_switch_slots"] += min(len(added), len(removed))
        bucket["reviews_with_target_switch"] += bool(added and removed)
        if day in retention:
            bucket["reviews_applying_retention"] += 1
            bucket["reviews_changed_by_retention"] += (
                retention[day]["stock_changes"] > 0
            )
            bucket["retained_outside_native_ten"] += retention[day][
                "retained_outside_native_ten"
            ]
    for fill, reason in zip(fills, reasons, strict=True):
        day, phase, symbol, side, qty, price, fee, sleeve = fill
        if tuple(reason[:5]) != (day, symbol, side, qty, price):
            raise ValueError("daily retention fill reason does not match audited fill")
        # Opening fills use the immediately preceding observed decision. Keep
        # any non-review risk events separate from the actual switch counts.
        decision = prior_close.get(day) if phase == "OPEN" else day
        bucket = groups[decisions[decision][0] if decision else "unknown"]
        bucket["fills"] += 1
        bucket["fees_inr"] += fee
        bucket["turnover_inr"] += qty * price
        plan = plans.get((decision, sleeve)) if phase == "OPEN" else None
        kind = reason[5]
        if (plan and kind == "sleeve_entry" and symbol not in plan["held"]) or (
            plan
            and kind == "basket_removal"
            and symbol in plan["held"]
            and symbol not in plan["shortlist"]
            and qty == plan["held_quantities"].get(symbol)
        ):
            bucket["switch_leg_fees_inr"] += fee
            opening_switches[decision, sleeve][side] += 1
        elif plan is None or kind not in {
            "retained_add",
            "retained_trim",
            "basket_removal",
        }:
            bucket["other_or_risk_fees_inr"] += fee
        else:
            bucket["review_add_trim_or_partial_fees_inr"] += fee
    for (day, _), legs in opening_switches.items():
        bucket = groups[decisions[day][0]]
        bucket["filled_open_legs"] += legs["BUY"]
        bucket["filled_full_removal_legs"] += legs["SELL"]
        bucket["paired_filled_switch_slots"] += min(legs["BUY"], legs["SELL"])
    return dict(groups)


def daily_prior_native_shortlists(verified_days, shortlists):
    """Link only consecutive sessions on the admitted exchange grid."""
    return {
        day: tuple(shortlists[previous])
        for previous, day in pairwise(verified_days)
        if previous in shortlists
    }


def daily_rally_retention(book, ranking, weights, sectors, veto, previous, median):
    if not previous or median is None or not isfinite(median) or median <= 2:
        return weights
    # Intersect after cutting to twenty so earlier omissions cannot promote rank 21.
    eligible_incumbents = set(previous).intersection(ranking[:20])
    return daily_rank_first_retention(
        book, ranking, weights, sectors, veto | (book.keys() - eligible_incumbents)
    )


def daily_switching_frozen_source():
    name = "nifty500_rank_first_daily_downside_2026-12-17_v1.json"
    data = (study.HERE / name).read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != "9dcc29e42ebcf0294e73c5ac7db5065ee86ed540f195ac045657ba79e6fe2cc1":
        raise ValueError("daily switching trial requires the frozen downside accounts")
    return json.loads(data), digest


def daily_company_fill_kind(reason, issuer, held):
    if reason == "retained_add":
        return "existing_allocation_add"
    if issuer is None or None in held:
        return "unresolved_company"
    if issuer in held:
        return "existing_company_new_allocation"
    return "new_portfolio_company"


def daily_company_activity(
    days, fills, reasons, holdings, plans, lookup, *, observations=None
):
    """Measure issuer entries against the preceding verified decision-close book."""
    decisions = {opening: close for close, opening in pairwise(days)}
    by_day = dict(zip(days, holdings, strict=True))
    plan_by_day = {row["review"]: row for row in plans}
    entries = defaultdict(Counter)
    new_issuers = set()
    occupied = {}
    for fill, reason in zip(fills, reasons, strict=True):
        day, phase, name, side, qty, price, _, sleeve = fill
        if side != "BUY":
            continue
        if reason[:5] != (day, name, side, qty, price):
            raise ValueError("company audit fill reasons do not match")
        review = decisions.get(day)
        if phase != "OPEN" or review is None or plan_by_day[review]["sleeve"] != sleeve:
            raise ValueError(
                "company audit fill lacks its same-sleeve preceding review"
            )
        if review not in occupied:
            occupied[review] = {lookup(review, symbol) for symbol in by_day[review]}
        held = occupied[review]
        issuer = lookup(review, name)
        kind = daily_company_fill_kind(reason[5], issuer, held)
        if kind == "new_portfolio_company":
            new_issuers.add(issuer)
        entries[review][kind] += 1
        if observations is not None:
            observations.append((review, fill, kind, issuer))
        if issuer is not None:
            held.add(issuer)
    return entries, len(new_issuers)


def daily_switching_fee_activity(
    days, curve, marked, plans, fills, reasons, holdings, lookup, decisions
):
    companies, distinct_companies = daily_company_activity(
        days, fills, reasons, holdings, plans, lookup
    )
    reviews = {row["review"]: row for row in plans}
    by_regime = defaultdict(Counter)
    totals = Counter()
    for i, day in enumerate(days):
        label = decisions[day][0]
        bucket = by_regime[label]
        next_fill = marked[i + 1] if i + 1 < len(days) else None
        types = companies[day]
        buy_count = sum(types.values())
        if next_fill and buy_count != next_fill["buy_fills"]:
            raise ValueError("company and allocation fills do not reconcile")
        bucket.update(types)
        bucket["review_dates"] += 1
        bucket["dates_with_buy_fills"] += bool(buy_count)
        bucket["dates_with_new_company_fill"] += bool(types["new_portfolio_company"])
        bucket["dates_without_a_buy_reservation"] += not reviews[day]["reserved"]
        bucket["observed_next_open_dates"] += next_fill is not None
        if next_fill is not None:
            bucket["fees_inr"] += next_fill["fees"]
            bucket["sum_daily_fees_in_prior_nav_bps"] += (
                10_000 * next_fill["fees"] / curve[i + 1]
            )
    if marked[0]["fees"] or marked[0]["buy_fills"]:
        raise ValueError("fees or purchases predate the first daily decision")
    for bucket in by_regime.values():
        totals.update(bucket)
    assert_fees = sum(row["fees"] for row in marked)
    if not isclose(totals["fees_inr"], assert_fees, rel_tol=0, abs_tol=0.01):
        raise ValueError("decision-regime NAV fee audit does not reconcile")
    for bucket in (totals, *by_regime.values()):
        count = bucket["observed_next_open_dates"]
        bucket["mean_daily_fees_in_prior_nav_bps"] = (
            bucket["sum_daily_fees_in_prior_nav_bps"] / count if count else 0.0
        )
        bucket["dates_without_buy_fills"] = count - bucket["dates_with_buy_fills"]
    return {
        "totals": totals,
        "by_decision_regime": dict(by_regime),
        "distinct_new_portfolio_companies": distinct_companies,
    }


def daily_downside_weights(weights, median):
    """Trim native targets at a verified strictly bear decision close."""
    if median is None or not isfinite(median) or median >= -2:
        return weights
    return {name: weight * 0.8 for name, weight in weights.items()}


def verify_daily_downside_review_scaling(reviews, decisions):
    expected = {day for day, (label, _, _, _) in decisions.items() if label == "bear"}
    if reviews.keys() != expected or any(
        not isclose(scaled, native * 0.8, rel_tol=0, abs_tol=1e-12)
        for _, native, scaled in reviews.values()
    ):
        raise ValueError("daily downside scaling did not match the dated bear reviews")


def daily_downside_reference_episodes(days, curve):
    """Lock each retrospective episode to the cost-matched reference NAV."""
    episodes = return_quality.drawdown_episodes(curve)
    return {
        f"{first}–{last}": min(
            (event for event in episodes if first <= days[event[1] - 1].year <= last),
            key=lambda event: curve[event[1]] / curve[event[0]],
        )
        for first, last in ((2018, 2020), (2024, 2026))
    }


def daily_downside_episode_metrics(days, curve, daily, episodes):
    date_at = [None, *map(str, days)]
    metrics = {}
    for label, (peak, trough, reference_recovery) in episodes.items():
        end = reference_recovery if reference_recovery is not None else len(days)
        recovered = next(
            (i for i in range(trough + 1, len(curve)) if curve[i] >= curve[peak]),
            None,
        )
        scoped = peak_drawdown_recovery(days[peak:end], curve[peak : end + 1])
        if scoped["peak"] is None:
            scoped["peak"] = date_at[peak]
        metrics[label] = {
            "reference_peak": date_at[peak],
            "reference_trough": date_at[trough],
            "reference_recovery": date_at[reference_recovery]
            if reference_recovery
            else None,
            "matched_end": date_at[end],
            "matched_peak_to_trough_return_pct": 100
            * (curve[trough] / curve[peak] - 1),
            "matched_trough_to_end_return_pct": 100 * (curve[end] / curve[trough] - 1),
            "matched_peak_to_end_return_pct": 100 * (curve[end] / curve[peak] - 1),
            "regained_reference_date_nav": date_at[recovered] if recovered else None,
            "sessions_from_reference_trough_to_regain_nav": (
                recovered - trough if recovered else None
            ),
            "worst_drawdown_in_matched_window": scoped,
            "decline_activity": utilization.summarize(daily[peak:trough]),
            "recovery_activity": utilization.summarize(daily[trough:end])
            if end > trough
            else None,
        }
    return metrics


def daily_downside_frozen_source():
    name = "nifty500_rank_first_daily_sideways_retention_2026-12-17_v1.json"
    data = (study.HERE / name).read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != "d2738d37a71f00e42b965f597c6bb8fb81e6e17627e89d89b4cda3c49bf0075a":
        raise ValueError(
            "daily downside trial requires the frozen sideways-retention comparison"
        )
    return json.loads(data), digest


def audit_sideways_daily_account(
    panel,
    curve,
    fills,
    reasons,
    plans,
    holdings_at_review,
    retention,
    decisions,
    frozen,
    result,
    cross,
    actions,
    transfers,
    marks,
    verified,
    uncertain,
):
    days = panel[-1]
    arm, bps = result["arm"], result["bps"]
    if arm in {"daily", "daily_top20_retention"}:
        expected = next(
            row for row in frozen["results"] if (row["arm"], row["bps"]) == (arm, bps)
        )
        if result != expected or not result["valid"]:
            raise ValueError(
                f"sideways trial failed exact {arm} {bps} bps control parity"
            )

    retain_by_day = {date.fromisoformat(row["day"]): row for row in retention}
    expected_retention = (
        set()
        if arm == "daily"
        else set(days)
        if arm == "daily_top20_retention"
        else {day for day in days if decisions[day][0] == "sideways"}
    )
    if set(retain_by_day) != expected_retention or len(retention) != len(retain_by_day):
        raise ValueError(
            "retention was not applied exactly on its specified review dates"
        )
    plans = [
        {**row, "held_quantities": holdings_at_review[row["review"]]} for row in plans
    ]
    last_complete = max(day for day in days if day.year < days[-1].year)
    stop = days.index(last_complete) + 1
    prefix_fills, prefix_reasons = [], []
    for fill, reason in zip(fills, reasons, strict=True):
        if fill[0] <= last_complete:
            prefix_fills.append(fill)
            prefix_reasons.append(reason)
    complete, _ = execution_closeout(
        (*panel[:-1], days[:stop]),
        curve[: stop + 1],
        prefix_fills,
        bps,
        cross,
        actions,
        transfers,
        marks,
        verified,
    )
    complete_conflicts = unresolved_positions_during_replay(
        days[:stop], prefix_fills, actions, uncertain, transfers
    )
    result["complete_years"] = {
        "window": [str(days[0]), str(last_complete)],
        "valid": not complete_conflicts and not complete["held_unpriced_sessions"],
        "metrics": complete,
        "recovery": peak_drawdown_recovery(days[:stop], curve[: stop + 1]),
        "ending_nav_inr": curve[stop],
        "unresolved_held_events": complete_conflicts,
        "decision_regime_audit": daily_retention_switch_audit(
            days[:stop],
            decisions,
            [plan for plan in plans if plan["review"] <= last_complete],
            prefix_fills,
            prefix_reasons,
            retain_by_day,
        ),
    }
    result["decision_regime_audit"] = daily_retention_switch_audit(
        days, decisions, plans, fills, reasons, retain_by_day
    )
    for account in (result, result["complete_years"]):
        buckets = account["decision_regime_audit"].values()
        for metric in ("fees_inr", "turnover_inr"):
            if not isclose(
                sum(bucket[metric] for bucket in buckets),
                account["metrics"][metric],
                rel_tol=0,
                abs_tol=0.01,
            ):
                raise ValueError(f"decision regime {metric} differs from the account")
        if (
            sum(bucket["reviews"] for bucket in buckets)
            != account["metrics"]["sessions"]
        ):
            raise ValueError("decision regime reviews do not cover the account")


def audit_daily_switching_result(
    account,
    days,
    curve,
    marked,
    plans,
    fills,
    reasons,
    holdings,
    lookup,
    decisions,
    rally,
    previous,
    frozen,
):
    arm, bps = account["arm"], account["bps"]
    if arm == "daily_top20_sideways_bear_80":
        expected = next(
            row for row in frozen["results"] if (row["arm"], row["bps"]) == (arm, bps)
        )
        if account != {
            k: v for k, v in expected.items() if k != "matched_drawdown_episodes"
        }:
            raise ValueError(
                f"daily switching frozen downside control differs at {bps} bps"
            )
    else:
        expected_dates = {day for day, row in decisions.items() if row[0] == "rally"}
        if rally.keys() != expected_dates or any(
            (prior is None) != (day not in previous)
            or previous_count != len(previous.get(day, ()))
            or (not previous_count and (changed or retained_slots))
            for day, (prior, previous_count, changed, retained_slots) in rally.items()
        ):
            raise ValueError(
                "rally retention reviews differ from verified prior rankings"
            )
    account["rally_retention"] = {
        "reviews": len(rally),
        "reviews_with_prior_native_shortlist": sum(
            row[1] > 0 for row in rally.values()
        ),
        "reviews_with_changed_targets_or_order": sum(row[2] for row in rally.values()),
        "retained_slots_outside_native_top_ten": sum(row[3] for row in rally.values()),
        "review_sha256": paper_digest(
            [
                [str(day), str(prior) if prior else None, count, changed, slots]
                for day, (prior, count, changed, slots) in sorted(rally.items())
            ]
        ),
    }
    account["company_and_normalized_fees"] = daily_switching_fee_activity(
        days, curve, marked, plans, fills, reasons, holdings, lookup, decisions
    )
    cutoff = date.fromisoformat(account["complete_years"]["window"][-1])
    stop = days.index(cutoff) + 1
    prefix = [
        (fill, reason)
        for fill, reason in zip(fills, reasons, strict=True)
        if fill[0] <= cutoff
    ]
    account["complete_years"]["company_and_normalized_fees"] = (
        daily_switching_fee_activity(
            days[:stop],
            curve[: stop + 1],
            marked[:stop],
            [plan for plan in plans if plan["review"] <= cutoff],
            [row[0] for row in prefix],
            [row[1] for row in prefix],
            holdings[:stop],
            lookup,
            decisions,
        )
    )


def verify_frozen_company_account(account, reference):
    expected = next(
        row
        for row in reference["results"]
        if (row["arm"], row["bps"]) == (account["arm"], account["bps"])
    )
    if account != {
        key: value
        for key, value in expected.items()
        if key != "matched_drawdown_episodes"
    }:
        raise ValueError("daily company study changed the frozen downside account")


def audit_filled_daily_company_outcomes(
    account,
    panel,
    fills,
    reasons,
    holdings,
    plans,
    actions,
    regimes,
    context,
    reference,
):
    verify_frozen_company_account(account, reference)
    days = panel[-1]
    observations = []
    daily_company_activity(
        days,
        fills,
        reasons,
        holdings,
        plans,
        context["lookup"],
        observations=observations,
    )
    if len(observations) != sum(fill[3] == "BUY" for fill in fills):
        raise ValueError(
            "daily company outcome sample does not reconcile to filled buys"
        )
    account["filled_20_session_company_outcomes"] = (
        daily_company_outcomes.company_outcome_diagnostic(
            days,
            observations,
            panel[0],
            actions,
            context["unsafe"],
            context["dividends"],
            account["bps"],
            regimes,
        )
    )


def expanded_rank_first_daily_only(  # noqa: C901 - compare scheduling and retention under matched accounting
    panel,
    features,
    actions,
    locks,
    blocked,
    marks,
    announced,
    cross,
    transfers,
    bonus,
    uncertain,
    verified_marks,
    *,
    sideways_trial=False,
    downside_trial=False,
    switching_lookup=None,
    company_context=None,
    fee_context=None,
):
    switching_trial = switching_lookup is not None
    downside_trial = (
        downside_trial
        or switching_trial
        or company_context is not None
        or fee_context is not None
    )
    sideways_trial = sideways_trial or downside_trial
    days = panel[-1]
    source = study.HERE / "nifty500_daily_fresh_entries_2026-12-16.json"
    source_bytes = source.read_bytes()
    frozen = json.loads(source_bytes)
    if frozen["window"] != [str(days[0]), str(days[-1])] or len(days) != 2961:
        raise ValueError("daily variants require the corrected 2,961-session grid")
    # The default provenance caller keeps the original five-session historical grid.
    native_orders, _ = rank_first_order_provenance(features, panel[0])
    daily_orders, rankings = rank_first_order_provenance(
        features, panel[0], review_indices=range(len(days))
    )
    if any(daily_orders[i] != order for i, order in native_orders.items()):
        raise ValueError("daily rank disagrees with the native ranking on common dates")
    controls = {} if sideways_trial else matrix_rankings(panel, features, actions)
    schedule = daily_rank_first_schedule(days)
    day_index = {day: i for i, day in enumerate(days)}
    retention_audit = []
    holdings_at_review = {}
    regime_evidence = {}
    daily_frozen = None
    downside_frozen, downside_sha = (
        daily_downside_frozen_source() if downside_trial else (None, None)
    )
    downsize_reviews = {}
    episode_bounds = {}
    switching_frozen, switching_sha = (
        daily_switching_frozen_source()
        if switching_trial or company_context is not None or fee_context is not None
        else (None, None)
    )
    rally_reviews = {}
    if sideways_trial:
        baseline = study.HERE / "nifty500_rank_first_daily_only_2026-12-17_v1.json"
        daily_baseline_bytes = baseline.read_bytes()
        daily_baseline_sha = hashlib.sha256(daily_baseline_bytes).hexdigest()
        if (
            daily_baseline_sha
            != "c4d536147fd90d409fb64adbe33f78b03fab017bc0238fffa4ccd308fddf4299"
        ):
            raise ValueError("sideways trial requires the frozen daily control bytes")
        daily_frozen = json.loads(daily_baseline_bytes)
        if (
            daily_frozen["native_source_sha256"]
            != hashlib.sha256(source_bytes).hexdigest()
            or daily_frozen["engine_sha256"]
            != hashlib.sha256(Path(precommitted.__file__).read_bytes()).hexdigest()
        ):
            raise ValueError(
                "sideways trial sources or execution engine differ from frozen controls"
            )
        regime_evidence = daily_retention_decision_regimes(features, daily_orders)
    regime_rows = [[str(day), *row] for day, row in regime_evidence.items()]
    if downside_trial and (
        regime_rows != downside_frozen["decision_regime_evidence"]
        or downside_frozen["engine_sha256"] != daily_frozen["engine_sha256"]
        or downside_frozen["daily_control_sha256"] != daily_baseline_sha
        or downside_frozen["native_source_sha256"]
        != daily_frozen["native_source_sha256"]
    ):
        raise ValueError(
            "daily downside decision-close inputs do not match the frozen comparison"
        )

    previous_rankings = {}
    if switching_trial or company_context is not None or fee_context is not None:
        if (
            switching_frozen["sideways_control_sha256"] != downside_sha
            or switching_frozen["engine_sha256"] != daily_frozen["engine_sha256"]
            or switching_frozen["decision_regime_evidence"] != regime_rows
        ):
            raise ValueError(
                "daily switching inputs differ from the frozen downside comparison"
            )
        native_shortlists = {
            day: daily_orders[i]["breadth"] for i, day in enumerate(days)
        }
        previous_rankings = daily_prior_native_shortlists(
            features[1][0], native_shortlists
        )
        prior_days = {
            day: prior
            for prior, day in pairwise(features[1][0])
            if day in previous_rankings
        }

    def retain(day, book, weights):
        if sideways_trial:
            holdings_at_review[day] = book.copy()
            label, _, _, median = regime_evidence[day]
            if downside_trial and arm != "daily_top20_sideways" and label == "bear":
                scaled = daily_downside_weights(weights, median)
                downsize_reviews[day] = (
                    len(weights),
                    sum(weights.values()),
                    sum(scaled.values()),
                )
                return scaled
            if arm == "daily_bear_80_rally_retention" and label == "rally":
                previous = previous_rankings.get(day)
                order = daily_rally_retention(
                    book,
                    rankings[day_index[day]],
                    weights,
                    features[2],
                    set((announced or {}).get(day, ())),
                    previous,
                    median,
                )
                rally_reviews[day] = (
                    prior_days.get(day),
                    len(previous or ()),
                    tuple(weights) != tuple(order),
                    len(order.keys() - weights.keys()),
                )
                return order
            if arm != "daily_top20_retention" and (
                arm == "daily" or label != "sideways"
            ):
                return weights
        veto = set((announced or {}).get(day, ()))
        order = daily_rank_first_retention(
            book, rankings[day_index[day]], weights, features[2], veto
        )
        retention_audit.append(
            {
                "day": str(day),
                "stock_changes": len(set(weights).symmetric_difference(order)),
                "retained_outside_native_ten": len(set(order) - weights.keys()),
            }
        )
        return order

    arms = (
        ("daily", "daily_top20_retention", "daily_top20_sideways")
        if sideways_trial
        else ("native_five_session", "daily", "daily_top20_retention", *PROFILES)
    )
    if downside_trial:
        arms = ("daily_top20_sideways", "daily_top20_sideways_bear_80")
    if switching_trial:
        arms = ("daily_top20_sideways_bear_80", "daily_bear_80_rally_retention")
    if company_context is not None or fee_context is not None:
        arms = ("daily_top20_sideways_bear_80",)
    results = []
    private_fill_csv = {}
    for bps in (25, 50):
        for arm in arms:
            is_daily = arm.startswith("daily")
            reasons = [] if sideways_trial else None
            daily_marks = [] if downside_trial else None
            active_symbols = (
                [] if switching_trial or company_context is not None else None
            )
            rally_reviews.clear()
            downsize_reviews.clear()
            holdings_at_review.clear()
            is_control = arm in PROFILES
            decisions = daily_orders if is_daily else native_orders
            plans = [] if is_daily else None
            retention_audit.clear()
            curve, fills = matrix_account(
                panel,
                features,
                controls if is_control else {},
                decisions,
                arm if is_control else "breadth_buffer",
                bps,
                frozen["capital_inr"],
                actions,
                locks,
                entry_blocked=blocked,
                gap_marks=marks,
                announced_exits=announced,
                reserve_by_rank=True,
                whole_shares=True,
                position_transfers=transfers,
                bonus_trade_restrictions=bonus,
                selection_events=plans,
                review_schedule=schedule if is_daily else None,
                fill_reasons=reasons,
                rebalance_weights=retain
                if sideways_trial or arm == "daily_top20_retention"
                else None,
            )
            check_eq_chronology_fills(fills, verified_marks, control_exits=is_control)
            metrics, _ = summarize(
                panel,
                curve,
                fills,
                bps,
                cross,
                share_actions=actions,
                gap_marks=marks,
                position_transfers=transfers,
                verified_close_marks=verified_marks,
                daily_audit=daily_marks,
                active_symbols=active_symbols,
            )
            conflicts = unresolved_positions_during_replay(
                days, fills, actions, uncertain, transfers
            )
            valid = not conflicts and not metrics["held_unpriced_sessions"]
            if arm == "native_five_session":
                expected = next(
                    row
                    for row in frozen["results"]
                    if row["arm"] == "reference" and row["bps"] == bps
                )
                if (
                    not valid
                    or not expected["valid"]
                    or metrics != expected["metrics"]
                    or abs(curve[-1] - expected["ending_nav_inr"]) > 0.01
                ):
                    raise ValueError(
                        f"daily study frozen five-session control differs at {bps} bps"
                    )
            results.append(
                {
                    "arm": arm,
                    "bps": bps,
                    "valid": valid,
                    "metrics": metrics,
                    "ending_nav_inr": curve[-1],
                    "unresolved_held_events": conflicts,
                    "recovery": peak_drawdown_recovery(days, curve),
                    "buy_frequency": daily_buy_frequency(days, fills),
                    "review_checks": audit_daily_rank_first_reviews(
                        days, schedule, panel[0], plans, fills
                    )
                    if is_daily
                    else None,
                    "retention_changed_reviews": sum(
                        row["stock_changes"] > 0 for row in retention_audit
                    ),
                    "retained_outside_native_ten": sum(
                        row["retained_outside_native_ten"] for row in retention_audit
                    ),
                    "fills_sha256": paper_digest(
                        [[str(day), *row] for day, *row in fills]
                    ),
                    "nav_sha256": paper_digest(curve),
                }
            )
            if sideways_trial:
                audit_sideways_daily_account(
                    panel,
                    curve,
                    fills,
                    reasons,
                    plans,
                    holdings_at_review,
                    retention_audit,
                    regime_evidence,
                    daily_frozen,
                    results[-1],
                    cross,
                    actions,
                    transfers,
                    marks,
                    verified_marks,
                    uncertain,
                )
            if downside_trial:
                account = results[-1]
                if arm == "daily_top20_sideways":
                    expected = next(
                        row
                        for row in downside_frozen["results"]
                        if (row["arm"], row["bps"]) == (arm, bps)
                    )
                    if account != expected or not valid:
                        raise ValueError(
                            f"daily downside frozen NAV/fill/metric control differs at {bps} bps"
                        )
                    episode_bounds = daily_downside_reference_episodes(days, curve)
                else:
                    verify_daily_downside_review_scaling(
                        downsize_reviews, regime_evidence
                    )
                account["net_profit_inr"] = curve[-1] - curve[0]
                account["complete_years"]["net_profit_inr"] = (
                    account["complete_years"]["ending_nav_inr"] - curve[0]
                )
                if (
                    not switching_trial
                    and company_context is None
                    and fee_context is None
                ):
                    account["matched_drawdown_episodes"] = (
                        daily_downside_episode_metrics(
                            days, curve, daily_marks, episode_bounds
                        )
                    )
                account["downsizing"] = {
                    "bear_reviews": len(downsize_reviews),
                    "nonempty_bear_reviews": sum(
                        count > 0 for count, _, _ in downsize_reviews.values()
                    ),
                    "native_target_weight_sum": sum(
                        row[1] for row in downsize_reviews.values()
                    ),
                    "scaled_target_weight_sum": sum(
                        row[2] for row in downsize_reviews.values()
                    ),
                    "review_sha256": paper_digest(
                        [
                            [str(day), *row]
                            for day, row in sorted(downsize_reviews.items())
                        ]
                    ),
                }
            if switching_trial:
                audit_daily_switching_result(
                    results[-1],
                    days,
                    curve,
                    daily_marks,
                    plans,
                    fills,
                    reasons,
                    active_symbols,
                    switching_lookup,
                    regime_evidence,
                    rally_reviews,
                    previous_rankings,
                    switching_frozen,
                )
            if fee_context is not None:
                verify_frozen_company_account(results[-1], switching_frozen)
                private_fill_csv[bps] = daily_delivery_fee_evidence.delivery_fill_csv(
                    fills, fee_context["security_ids"], bps
                )
            if company_context is not None:
                audit_filled_daily_company_outcomes(
                    results[-1],
                    panel,
                    fills,
                    reasons,
                    active_symbols,
                    plans,
                    actions,
                    regime_evidence,
                    company_context,
                    switching_frozen,
                )
            print(f"daily-only {arm} at {bps} bps valid={valid}", flush=True)
    if fee_context is not None:
        for bps, content in private_fill_csv.items():
            path = daily_delivery_fee_evidence.retain_delivery_fill_csv(
                fee_context["root"], content, bps
            )
            print(f"verified private delivery ledger retained: {path}", flush=True)
        if company_context is None:
            return
    payload = {
        "window": frozen["window"],
        "sessions": len(days),
        "capital_inr": frozen["capital_inr"],
        "daily_sleeve_cycle": rotation.PHASES,
        "native_source_sha256": hashlib.sha256(source_bytes).hexdigest(),
        "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "engine_sha256": hashlib.sha256(
            Path(precommitted.__file__).read_bytes()
        ).hexdigest(),
        "results": results,
    }
    path = study.HERE / "nifty500_rank_first_daily_only_2026-12-17_v1.json"
    if sideways_trial:
        path = (
            study.HERE
            / "nifty500_rank_first_daily_sideways_retention_2026-12-17_v1.json"
        )
        payload.update(
            daily_control_sha256=daily_baseline_sha,
            status="exploratory_retrospective",
            decision_cohort="dated native liquid eligibility with 21 aligned adjusted EQ closes before trend and ranking filters",
            sideways_median_return_pct_inclusive=[-2, 2],
            decision_regime_evidence=regime_rows,
        )
    if downside_trial:
        path = study.HERE / "nifty500_rank_first_daily_downside_2026-12-17_v1.json"
        payload.update(
            prd_commit="8c05fed268cc2833d288b95e5ea6b4121edbd834",
            sideways_control_sha256=downside_sha,
            downside_median_strictly_below_pct=-2,
            downside_native_target_multiplier=0.8,
        )
    if switching_trial:
        path = study.HERE / "nifty500_rank_first_daily_switching_2026-12-17_v1.json"
        payload.update(
            prd_commit="1bd0d12c9d41e62f2e9c8855ee7909842114954d",
            downside_control_sha256=switching_sha,
            rally_median_strictly_above_pct=2,
            native_shortlists_sha256=paper_digest(
                [[str(day), list(native_shortlists[day])] for day in days]
            ),
            prior_shortlist_sha256=paper_digest(
                [
                    [str(day), str(prior_days[day]), names]
                    for day, names in previous_rankings.items()
                ]
            ),
        )
    if company_context is not None:
        path = study.HERE / "nifty500_daily_company_outcomes_v1.json"
        payload.update(
            downside_control_sha256=switching_sha,
            outcome_horizon_sessions=daily_company_outcomes.HORIZON,
            outcome_basis="actual filled next-open entry to twentieth observed EQ close; modeled exit fee",
            outcome_module_sha256=hashlib.sha256(
                Path(daily_company_outcomes.__file__).read_bytes()
            ).hexdigest(),
            retained_action_source_counts=company_context["source_counts"],
        )
    content = json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n"
    try:
        with path.open("x") as output:
            output.write(content)
    except FileExistsError:
        if path.read_text() != content:
            raise ValueError("saved daily-only study differs") from None


def decision_close_is_bear(cross, day):
    median = cross[1].get(day)
    return median is not None and isfinite(median) and median < -2


def reserve_daily_fresh_entries(  # noqa: C901 - separate candidate, risk and cash gates
    states,
    raw,
    featured,
    orders,
    i,
    fee,
    events,
    actions,
    locks,
    blocked,
    announced,
    *,
    successors=None,
):
    days = featured[-1]
    day = days[i]
    if i % 20 in rotation.PHASES:
        events["native_review_days"] += 1
        return
    events["off_review_days"] += 1
    if "bear_only_decision_days" in events:
        if day not in events["bear_only_decision_days"]:
            events["regime_blocked_closes"] += 1
            return
        events["bear_eligible_closes"] += 1
    portfolio_held = set().union(
        *(set(state["book"]) | set(state["pending"][1]) for state in states)
    )
    if successors:
        portfolio_held = {effective_issuer(name, successors) for name in portfolio_held}
    breadth = 0.5 if featured[1][4][day] < 50 else 1.0
    sectors = featured[2]
    available = []
    for state in states:
        occupied = set(state["book"]).union(state["pending"][1])
        counts = Counter(sectors.get(name) for name in occupied)
        reserved = sum(
            qty * limit * (1 + fee) for qty, limit in state["pending"][1].values()
        )
        cash_room = max(0.0, state["cash"] - reserved)
        risk_room = max(0.0, breadth * state["equity"] - state["gross_mark"] - reserved)
        available.append(
            {
                "state": state,
                "counts": counts,
                "slots": len(occupied),
                "budget": min(cash_room, risk_room),
            }
        )
    for name in orders[i]["breadth"]:
        issuer = effective_issuer(name, successors) if successors else name
        events["assessment_counts"]["qualified"] += 1
        veto = precommitted.pullback_veto(day, name, actions, locks, blocked, announced)
        if veto:
            events["assessment_counts"][veto] += 1
            continue
        if issuer in portfolio_held:
            events["assessment_counts"]["already_held_or_reserved"] += 1
            continue
        if i + 1 == len(days):
            events["assessment_counts"]["right_censored_next_open"] += 1
            continue
        industry = sectors[name]
        options = sorted(
            (
                option
                for option in available
                if not option["state"]["missing"]
                and option["slots"] < 10
                and option["counts"][industry] < 2
            ),
            key=lambda option: (-option["budget"], option["state"]["sleeve"]),
        )
        close = raw[name].bars[raw[name].date_to_idx[day]].close
        for option in options:
            state = option["state"]
            _, plan = buffer.buffered_plan(
                {},
                option["budget"],
                {name: breadth / 10},
                {name: close},
                state["equity"],
                fee,
                reserve_by_rank=True,
                whole_shares=True,
            )
            if name not in plan:
                continue
            quantity, limit = plan[name]
            reserve = quantity * limit * (1 + fee)
            option["budget"] -= reserve
            option["slots"] += 1
            option["counts"][industry] += 1
            portfolio_held.add(issuer)
            state["pending"][1][name] = quantity, limit
            events["assessment_counts"]["reserved"] += 1
            events["reservations"].append(
                {
                    "review": str(day),
                    "opening": str(days[i + 1]),
                    "sleeve": str(state["sleeve"]),
                    "symbol": name,
                    "shares": quantity,
                    "limit": limit,
                    "reserved_inr": reserve,
                }
            )
            break
        else:
            events["assessment_counts"]["no_slot_cash_or_exposure"] += 1


def expanded_daily_fresh_entries(  # noqa: C901 - frozen four-sleeve controls and incremental daily custody-safe entries
    panel,
    features,
    ranks,
    actions,
    locks,
    blocked,
    marks,
    announced,
    cross,
    transfers,
    bonus,
    uncertain,
    be_marks,
    *,
    bear_trial=False,
):
    days = panel[-1]
    timing = study.HERE / "nifty500_calendar_timing_be_vtl_eq_scale_2026-12-16.json"
    source = timing.read_bytes()
    reference = json.loads(source)
    if reference["baseline_sha256"] != SWITCH_REFERENCE_SHA256 or reference[
        "window"
    ] != [str(days[0]), str(days[-1])]:
        raise ValueError("daily entries need the frozen corrected timing grid")
    orders = {
        i: rotation.targets(features, i, raw_series=panel[0], peer_relative=True)
        for i in range(len(days))
    }
    arms = ("reference", "daily_fresh_entries")
    check = (
        *practical_gates.METRICS,
        "new_entries",
        "closed_round_trips",
        "fees_inr",
        "turnover_inr",
    )
    frozen_path = study.HERE / "nifty500_daily_fresh_entries_2026-12-16.json"
    frozen_source = frozen_path.read_bytes() if bear_trial else None
    if bear_trial:
        previous = json.loads(frozen_source)
        if previous["source_timing_sha256"] != hashlib.sha256(source).hexdigest():
            raise ValueError(
                "bear trial does not share the frozen daily entry timing source"
            )
        frozen = {(row["arm"], row["bps"]): row for row in previous["results"]}
        arms += ("bear_only",)
        # Tomorrow's attribution uses today's observed median. Read that value
        # directly at the decision close without any next-session market data.
        bear_days = frozenset(
            day for day in days if decision_close_is_bear(features[1], day)
        )
    results = []
    for bps in (25, 50):
        original = next(
            row
            for row in reference["scores"]
            if row["bps"] == bps and row["arm"] == "offset_0"
        )
        for arm in arms:
            events = {
                "native_review_days": 0,
                "off_review_days": 0,
                "assessment_counts": Counter(),
                "reservations": [],
            }
            if arm == "bear_only":
                events.update(
                    bear_only_decision_days=bear_days,
                    regime_blocked_closes=0,
                    bear_eligible_closes=0,
                )
            annual = [] if bear_trial else None
            curve, fills = matrix_account(
                panel,
                features,
                ranks,
                orders,
                "breadth_buffer",
                bps,
                1_000_000,
                actions,
                locks,
                entry_blocked=blocked,
                gap_marks=marks,
                announced_exits=announced,
                reserve_by_rank=True,
                position_transfers=transfers,
                bonus_trade_restrictions=bonus,
                whole_shares=True,
                daily_entry_audit=(features, events) if arm != "reference" else None,
            )
            metrics, _ = summarize(
                panel,
                curve,
                fills,
                bps,
                cross,
                share_actions=actions,
                gap_marks=marks,
                position_transfers=transfers,
                verified_close_marks=be_marks,
                audit_rows=annual,
            )
            unresolved = unresolved_positions_during_replay(
                days, fills, actions, uncertain, transfers
            )
            valid = not unresolved and not metrics["held_unpriced_sessions"]
            if arm == "reference" and (
                not valid
                or not original["accounting_valid_for_comparison"]
                or not isclose(
                    curve[-1], original["ending_nav_inr"], rel_tol=0, abs_tol=0.01
                )
                or any(
                    not isclose(
                        metrics[key],
                        original["metrics"][key],
                        rel_tol=1e-10,
                        abs_tol=1e-8,
                    )
                    for key in check
                )
            ):
                raise ValueError(
                    "daily entry control differs from corrected Rank-first"
                )
            if bear_trial and arm != "bear_only":
                control = frozen[arm, bps]
                if (
                    not valid
                    or not control["valid"]
                    or not isclose(
                        curve[-1], control["ending_nav_inr"], rel_tol=0, abs_tol=0.01
                    )
                    or any(
                        not isclose(
                            metrics[key],
                            control["metrics"][key],
                            rel_tol=1e-10,
                            abs_tol=1e-8,
                        )
                        for key in check
                    )
                ):
                    raise ValueError(
                        f"bear trial failed to reproduce {arm} at {bps} bps"
                    )
            buys = {
                (str(d), name, sleeve): (q, price)
                for d, _, name, side, q, price, _, sleeve in fills
                if side == "BUY"
            }
            previously_reserved = set()
            for row in events["reservations"]:
                date_at, name, sleeve = row["opening"], row["symbol"], row["sleeve"]
                if (
                    arm == "bear_only"
                    and date.fromisoformat(row["review"]) not in bear_days
                ):
                    raise ValueError(
                        "supplemental reservation lacked a prior-known bear signal"
                    )
                if (date_at, name) in previously_reserved:
                    raise ValueError(
                        "daily entry reserved the same security across sleeves"
                    )
                previously_reserved.add((date_at, name))
                filled = buys.get((date_at, name, sleeve))
                if filled is not None and (
                    row["shares"] != filled[0] or row["limit"] < filled[1]
                ):
                    raise ValueError(
                        "daily fill differs from the preceding-close reservation"
                    )
                row["filled_shares"] = filled[0] if filled is not None else 0
            if any(
                phase != "OPEN" or name in be_marks.get(day, {})
                for day, phase, name, *_ in fills
            ):
                raise ValueError("daily entry trial used a non-EQ opening price")
            events["filled_reservations"] = sum(
                row["filled_shares"] > 0 for row in events["reservations"]
            )
            events["supplemental_fill_days"] = len(
                {r["opening"] for r in events["reservations"] if r["filled_shares"]}
            )
            events.pop("bear_only_decision_days", None)
            if (
                bear_trial
                and arm != "bear_only"
                and events != frozen[arm, bps]["assessment"]
            ):
                raise ValueError(
                    f"bear trial changed the frozen {arm} reservation ledger at {bps} bps"
                )
            results.append(
                {
                    "bps": bps,
                    "arm": arm,
                    "valid": valid,
                    "held_unpriced_sessions": metrics["held_unpriced_sessions"],
                    "unpriced_symbols": metrics["ever_unpriced_symbols"],
                    "unresolved": unresolved,
                    "metrics": metrics if valid else None,
                    "ending_nav_inr": curve[-1] if valid else None,
                    "recovery": peak_drawdown_recovery(days, curve) if valid else None,
                    "assessment": events,
                    **(
                        {
                            "annual": annual if valid else None,
                            "dated_regime_activity": regime_metrics.summarize(
                                days, curve, features[1]
                            )
                            if valid
                            else None,
                        }
                        if bear_trial
                        else {}
                    ),
                }
            )
            print(
                f"daily fresh entry {arm} {bps} bps: accounting valid={valid}",
                flush=True,
            )
    out = frozen_path
    if bear_trial:
        out = study.HERE / "nifty500_daily_fresh_entries_bear_only_2026-12-16.json"
    payload = (
        json.dumps(
            {
                "window": reference["window"],
                "source_timing_sha256": hashlib.sha256(source).hexdigest(),
                "capital_inr": 1_000_000,
                "sleeve_phases": rotation.PHASES,
                "results": results,
                **(
                    {
                        "frozen_daily_sha256": hashlib.sha256(
                            frozen_source
                        ).hexdigest(),
                        "gate": "dated corrected cohort median 20-session return < -2% at decision close",
                        "exploratory": True,
                    }
                    if bear_trial
                    else {}
                ),
            },
            indent=2,
            allow_nan=False,
        )
        + "\n"
    )
    try:
        with out.open("x") as output:
            output.write(payload)
    except FileExistsError:
        if out.read_text() != payload:
            raise ValueError(
                "saved daily-entry evidence differs from this replay"
            ) from None


SWITCH_REFERENCE_SHA256 = (
    "e4eb84cd8427ebed11e8ca4804f9bee55e1a858af3a6a161b8b1b38fffdd61eb"
)


def switch_action_evidence(
    root,
    panel,
    calendar,
    key_by_isin,
    actions,
    locks,
    announced,
    transfers,
    uncertain,
    bonus,
):
    from legacy_asof_provider import LegacyAsOfProvider  # noqa: PLC0415

    symbols = {key: (isin, panel[2][key], "EQ") for isin, key in key_by_isin.items()}
    _, notices, sources, audit = match_retained_actions(
        root,
        symbols,
        {item[0]: panel[0][key].date_to_idx for key, item in symbols.items()},
        calendar,
    )
    provider = LegacyAsOfProvider(storage_root=root, as_of=study.END)
    amounts = {
        key: float(amount)
        for key, amount in indicated_dividends(
            provider, symbols, sources, notices
        ).items()
    }
    undated = {row["symbol"] for row in audit if row["date"] is None}
    uncovered = {int(year) for year, receipts in sources.items() if not receipts}
    unsafe = {}
    for day in panel[-1]:
        custody = transfers.get(day, {})
        # Confirmed simple splits retain economic continuity. Successor
        # changes, pending bonuses and any unmatched notice stay unscored.
        unsafe[day] = (
            (set(locks.get(day, ())) - actions.get(day, {}).keys())
            | set(uncertain.get(day, ()))
            | set(announced.get(day, ()))
            | custody.keys()
            | set(custody.values())
            | bonus.get(day, {}).keys()
            | undated
        )
        unsafe[day].update(
            name
            for name, reason in notices.get(day, {}).items()
            if (reason != "dividend" and name not in actions.get(day, {}))
            or (reason == "dividend" and (day, name) not in amounts)
        )
        if day.year in uncovered:
            unsafe[day].update(panel[0])
    return unsafe, amounts, sources


def expanded_switch_accounts(  # noqa: C901 - one frozen replay and paired switch evidence
    root,
    panel,
    features,
    ranks,
    actions,
    locks,
    blocked,
    marks,
    announced,
    cross,
    transfers,
    bonus,
    uncertain,
    receipt,
    key_by_isin,
):
    days = panel[-1]
    reference_path = study.HERE / "nifty500_expanded_calendar_restoration.json"
    baseline_bytes = reference_path.read_bytes()
    if hashlib.sha256(baseline_bytes).hexdigest() != SWITCH_REFERENCE_SHA256:
        raise ValueError(
            "discretionary switch freeze requires the exact original restored result"
        )
    baseline = json.loads(baseline_bytes)
    if baseline["archive_audit_receipt"] != receipt or baseline["window"] != [
        str(days[0]),
        str(days[-1]),
    ]:
        raise ValueError(
            "discretionary switch archive or evaluation dates differ from the freeze"
        )
    position = {day: i for i, day in enumerate(days)}
    ranks_by_day = {}

    def capture_rank(key, scores, sectors, day):
        ranking = rotation.peer_relative_rank(scores, sectors)
        if key == "breadth":
            ranks_by_day[day] = rotation.percentiles(
                {name: score for name, score in ranking.items() if sectors.get(name)}
            )
        return ranking

    targets = {
        i: rotation.targets(features, i, raw_series=panel[0], rank_overlay=capture_rank)
        for i in range(0, len(days), 5)
    }
    unsafe, dividends, sources = switch_action_evidence(
        root,
        panel,
        features[1][0],
        key_by_isin,
        actions,
        locks,
        announced,
        transfers,
        uncertain,
        bonus,
    )
    liquidity = precommitted.prior_traded_value(panel[0], features[1][0])

    def opening_members(day):
        return panel[3].snapshot_for(day).members - blocked.get(day, set())

    def event(basket, bps):
        review, opening, sleeve, matched, incoming, outgoing = basket
        rank = ranks_by_day[review]
        in_rank, out_rank = (
            sum(rank[name] * value for name, value, _ in side) / sum(x[1] for x in side)
            for side in (incoming, outgoing)
        )
        gap = 100 * (in_rank - out_rank)
        turnover = min(
            liquidity(name, opening)
            for side in (incoming, outgoing)
            for name, _, _ in side
        )
        window = days[position[opening] : position[opening] + 60]
        # Opening-day entitlements differ between a new purchase and an
        # incumbent. Leave those rare mixed observations explicitly unscored.
        opening_actions = set(actions.get(opening, {})) | {
            name for name, *_ in incoming + outgoing if (opening, name) in dividends
        }
        event_unsafe = (
            {**unsafe, opening: unsafe[opening] | opening_actions}
            if opening_actions
            else unsafe
        )
        return {
            "review": str(review),
            "opening": str(opening),
            "sleeve": sleeve,
            "matched_inr": matched,
            "year": review.year,
            "regime": regime_name(review, cross),
            "rank_gap_pp": gap,
            "rank_gap": "nonpositive"
            if gap <= 0
            else "up_to_10_pp"
            if gap <= 10
            else "above_10_pp",
            "minimum_prior_turnover_inr": turnover,
            "liquidity": "below_10_crore"
            if turnover < 100_000_000
            else "at_least_10_crore",
            "incoming": incoming,
            "outgoing": outgoing,
            "horizons": {
                str(h): signal_funnel.switch_horizon(
                    window[:h],
                    h,
                    (incoming, outgoing),
                    panel[0],
                    actions,
                    event_unsafe,
                    dividends,
                    bps / 20_000,
                )
                for h in (5, 20, 60)
            },
        }

    results = []
    for bps in (25, 50):
        reasons, reviews = [], []
        curve, fills = matrix_account(
            panel,
            features,
            ranks,
            targets,
            "breadth_buffer",
            bps,
            1_000_000,
            actions,
            locks,
            entry_blocked=blocked,
            gap_marks=marks,
            announced_exits=announced,
            reserve_by_rank=True,
            position_transfers=transfers,
            bonus_trade_restrictions=bonus,
            fill_reasons=reasons,
            selection_events=reviews,
        )
        expected = next(
            row
            for row in baseline["results"]
            if row["bps"] == bps and row["arm"] == "session_count_reviews"
        )
        metrics, _ = summarize(
            panel,
            curve,
            fills,
            bps,
            cross,
            share_actions=actions,
            gap_marks=marks,
            position_transfers=transfers,
        )
        if (
            not expected["accounting_valid_for_comparison"]
            or metrics["held_unpriced_sessions"]
            or unresolved_positions_during_replay(
                days, fills, actions, uncertain, transfers
            )
            or not isclose(
                curve[-1], expected["ending_nav_inr"], abs_tol=0.01, rel_tol=0
            )
            or any(
                not isclose(metrics[key], expected[key], abs_tol=1e-8, rel_tol=1e-10)
                for key in (
                    *practical_gates.METRICS,
                    "new_entries",
                    "closed_round_trips",
                    "fees_inr",
                    "turnover_inr",
                )
            )
        ):
            raise ValueError(
                "switch diagnostic must reproduce the frozen rank-first ledger"
            )
        census, baskets = signal_funnel.switch_baskets(
            reviews, days, ranks_by_day, fills, reasons, opening_members
        )
        rows = [event(basket, bps) for basket in baskets]
        groups = defaultdict(list)
        for row in rows:
            for dimension in ("year", "regime", "rank_gap", "liquidity"):
                groups[dimension, row[dimension]].append(row)
        results.append(
            {
                "bps": bps,
                "baseline": {
                    **metrics,
                    "ending_nav_inr": curve[-1],
                    "fills": len(fills),
                },
                "census": dict(census),
                "overall": {
                    str(h): signal_funnel.summarize_switches(rows, h)
                    for h in (5, 20, 60)
                },
                "groups_20": [
                    {
                        "dimension": k,
                        "group": v,
                        **signal_funnel.summarize_switches(group, 20),
                    }
                    for (k, v), group in sorted(groups.items())
                ],
                "observations": rows,
            }
        )
        print(
            f"switch study {bps} bps: {len(rows)} matched baskets, frozen ledger reconciled",
            flush=True,
        )
    artifact = study.HERE / "nifty500_discretionary_switches_2026-12-16.json"
    evidence = (
        json.dumps(
            {
                "window": baseline["window"],
                "sessions": len(days),
                "capital_inr": 1_000_000,
                "baseline_sha256": SWITCH_REFERENCE_SHA256,
                "action_notice_sources": sources,
                "verified_dividend_event_count": len(dividends),
                "results": results,
            },
            indent=2,
            allow_nan=False,
        )
        + "\n"
    )
    try:
        with artifact.open("x") as output:
            output.write(evidence)
    except FileExistsError:
        if artifact.read_text() != evidence:
            raise ValueError("saved switch evidence differs from this replay") from None


def residual_price_prehistory(root, days):
    source = root / "backfill" / "nifty500-index-price-2012-2014-verified.json"
    raw = source.read_bytes()
    envelope = json.loads(raw)
    if (
        envelope["schema"] != "official-nifty500-price-warmup@v1"
        or envelope["market"] != "NIFTY 500"
    ):
        raise ValueError("unsupported market residual prehistory receipt")
    warmup = official_nifty500_price_responses(envelope["responses"], warmup=True)
    if len(warmup) < 492 or max(warmup) >= days[0]:
        raise ValueError(
            "market residual index prehistory must precede the scored calendar"
        )
    prior = sorted(warmup)[-492:]
    if [str(prior[0]), str(prior[-1])] != envelope["required_first_review_prefix"]:
        raise ValueError(
            "market residual prehistory cannot recreate its required prefix"
        )
    prices = official_nifty500_price(
        days, study.HERE / "official_nifty500_price.json", allowed_extra=frozenset()
    )
    return prior, {**warmup, **prices}, hashlib.sha256(raw).hexdigest()


def residual_stock_returns(grid, series, actions, unavailable):
    """Preserve gaps and use only date-local normalized raw bars."""
    previous = None
    for day in grid:
        bar = series.get(day)
        close = (
            bar.close
            if bar is not None and bar.volume > 0 and day not in unavailable
            else None
        )
        yield (
            close * actions.get(day, 1) / previous - 1
            if close is not None and previous is not None
            else None
        )
        previous = close


def residual_input_panel(root, panel, key_by_isin, days, prior, actions):
    receipt_isins = {isin for isin, key in key_by_isin.items() if key in panel[0]}
    observed = defaultdict(dict)
    prices, receipts, rejected = archived_prices(
        root,
        receipt_isins,
        {str(day) for day in prior},
        include_warmup=False,
        eq_positive_only=True,
        noticed_symbols={},
        observations=observed,
    )
    if rejected or set(receipts) != set(prior):
        raise ValueError(
            "market residual Bhavcopy calendar prefix still has an archive gap"
        )
    for day, tickers in observed.items():
        counts = Counter(isin for rows in tickers.values() for isin, _ in rows)
        for isin, count in counts.items():
            if count != 1 and day in prices[isin]:
                prices[isin].pop(day)
    grid = prior + days
    symbols = {
        key: (isin, panel[2][key], "EQ")
        for isin, key in key_by_isin.items()
        if isin in receipt_isins
    }
    closes = {
        isin: {
            **prices[isin],
            **{
                bar.session: bar for bar in panel[0][key].bars if bar.session >= days[0]
            },
        }
        for key, (isin, _, _) in symbols.items()
    }
    verified, unresolved, revisions, audit = match_retained_actions(
        root, symbols, closes, grid
    )
    no_archive = {int(year) for year, receipts in revisions.items() if not receipts}
    undated = {row["symbol"] for row in audit if row["date"] is None}
    scale_by_name, ambiguity_by_name = defaultdict(dict), defaultdict(set)
    for day in grid:
        valid = actions.get(day, {}) if day >= days[0] else verified.get(day, {})
        for name, factor in valid.items():
            scale_by_name[name][day] = factor
        for name, kind in unresolved.get(day, {}).items():
            if kind != "dividend" and name not in valid:
                ambiguity_by_name[name].add(day)
    missing_action_days = {day for day in grid if day.year in no_archive}
    streams = {
        key: tuple(
            residual_stock_returns(
                grid,
                closes[isin],
                scale_by_name[key],
                ambiguity_by_name[key]
                | (set(grid) if key in undated else missing_action_days),
            )
        )
        for key, (isin, _, _) in symbols.items()
    }
    return streams, unresolved, undated, missing_action_days, receipts


def residual_shortlists(momentum, standardized, residual, sectors, strict):
    """Compare a common observed pool, or leave uncovered names at raw percentile."""
    covered = residual.keys()
    source = {name: momentum[name] for name in covered} if strict else momentum
    if strict:
        scores = {"raw": source, "standardized": standardized, "residual": residual}
    else:
        raw = rotation.percentiles(momentum)
        scores = {"raw": raw}
        for name, alternative in (
            ("standardized", standardized),
            ("residual", residual),
        ):
            scores[name] = {**raw, **rotation.percentiles(alternative)}
    result = {}
    for name, scores_one in scores.items():
        peer = rotation.peer_relative_rank(scores_one, sectors)
        result[name] = rotation.choose(
            sorted(peer, key=lambda symbol: (-peer[symbol], symbol)), sectors
        )
    return result


def expanded_market_residual_diagnostic(  # noqa: C901 - matched, retrospective signal evidence
    root,
    panel,
    features,
    key_by_isin,
    actions,
    locks,
    blocked,
    announced,
    cross,
    receipt,
):
    days = panel[-1]
    baseline = study.HERE / "nifty500_expanded_calendar_restoration.json"
    if hashlib.sha256(baseline.read_bytes()).hexdigest() != SWITCH_REFERENCE_SHA256:
        raise ValueError(
            "market residual diagnostic requires the frozen restored baseline"
        )
    saved = json.loads(baseline.read_bytes())
    if saved["archive_audit_receipt"] != receipt or saved["window"] != [
        str(days[0]),
        str(days[-1]),
    ]:
        raise ValueError(
            "market residual diagnostic cannot change the historical benchmark grid"
        )
    prior, prices, price_digest = residual_price_prehistory(root, days)
    grid = prior + days
    index_returns = (
        None,
        *(
            prices[day] / prices[previous] - 1
            for previous, day in zip(grid[:-1], grid[1:], strict=True)
        ),
    )
    stock_returns, unresolved, undated, missing_action_days, archives = (
        residual_input_panel(
            root,
            panel,
            key_by_isin,
            days,
            prior,
            actions,
        )
    )
    residuals = {
        name: tuple(signal_funnel.market_residual_returns(stock, index_returns))
        for name, stock in stock_returns.items()
    }
    action_days = {
        day: actions.get(day, {}).keys() | unresolved.get(day, {}).keys()
        for day in days
    }
    cohorts = []
    outcomes = defaultdict(list)
    buckets = defaultdict(Counter)
    for i in range(0, len(days), 5):
        day = days[i]
        # Capture the exact eligibility and scores of the original model.
        momentum = {}

        def capture(key, scores, sectors, _day, momentum=momentum):
            if key == "breadth":
                momentum.update(
                    (name, score) for name, score in scores.items() if sectors.get(name)
                )
            return rotation.peer_relative_rank(scores, sectors)

        reference = rotation.targets(
            features, i, raw_series=panel[0], rank_overlay=capture
        )["breadth"]
        factors = {
            name: signal_funnel.selection_factor_at(
                raw, stock_returns[name], residuals[name], len(prior) + i
            )
            for name, raw in momentum.items()
            if name in residuals
        }
        standardized = {
            name: marks[0] for name, marks in factors.items() if marks is not None
        }
        residual = {
            name: marks[1] for name, marks in factors.items() if marks is not None
        }
        regime = regime_name(day, cross)
        scopes = (("all", "all"), ("year", str(day.year)), ("regime", regime))
        for scope in scopes:
            bucket = buckets[scope]
            bucket["review_dates"] += 1
            bucket["ranked_observations"] += len(momentum)
            bucket["residual_covered"] += len(residual)
            bucket["reviews_with_residual"] += bool(residual)
            bucket["reference_shortlist"] += len(reference)
            bucket["reference_shortlist_covered"] += len(
                reference.keys() & residual.keys()
            )
        shortlists = {}
        for tracked, strict in (("strict", True), ("raw_fallback", False)):
            picks = residual_shortlists(
                momentum, standardized, residual, features[2], strict
            )
            if not strict and picks["raw"] != list(reference):
                raise ValueError(
                    "residual scoring reference differs from the frozen shortlist"
                )
            shortlists[tracked] = picks
            for arm in ("standardized", "residual"):
                keep = set(picks["raw"]) & set(picks[arm])
                old = [name for name in picks["raw"] if name not in keep]
                new = [name for name in picks[arm] if name not in keep]
                for removed, entered in zip(old, new, strict=False):
                    legs = []
                    for name in (entered, removed):
                        status, gross = price_outcome_mark_20(
                            panel,
                            i,
                            name,
                            blocked,
                            locks,
                            announced,
                            action_days,
                            undated,
                        )
                        if gross is not None and any(
                            d in missing_action_days for d in days[i + 1 : i + 21]
                        ):
                            status, gross = "action_archive_missing_year", None
                        legs.append((status, gross))
                    outcomes[tracked, arm].append(
                        {
                            "review": str(day),
                            "year": day.year,
                            "regime": regime,
                            "entered": entered,
                            "removed": removed,
                            "entered_status": legs[0][0],
                            "removed_status": legs[1][0],
                            "entered_gross": legs[0][1],
                            "removed_gross": legs[1][1],
                        }
                    )
                for scope in scopes:
                    buckets[scope][f"{tracked}_{arm}_unpaired_removed"] += max(
                        len(old) - len(new), 0
                    )
                    buckets[scope][f"{tracked}_{arm}_unpaired_entered"] += max(
                        len(new) - len(old), 0
                    )
        cohorts.append(
            {
                "review": str(day),
                "native_ranked": len(momentum),
                "covered": len(residual),
                "regime": regime,
                "shortlists": shortlists,
            }
        )
    summaries = []
    for (tracked, arm), pairs in sorted(outcomes.items()):
        observed = [
            row
            for row in pairs
            if row["entered_gross"] is not None and row["removed_gross"] is not None
        ]
        for bps in (25, 50):
            fee = bps / 20_000
            # Each pair compares two buys and terminal sales on equal capital.
            per_review = defaultdict(list)
            for row in observed:
                lift = (
                    (row["entered_gross"] - row["removed_gross"])
                    * (1 - fee)
                    / (1 + fee)
                    * 100
                )
                per_review[row["review"]].append(lift)
            report_groups = defaultdict(list)
            for day, lifts in per_review.items():
                sample = {
                    "review": day,
                    "year": int(day[:4]),
                    "matched_inr": 1,
                    "horizons": {
                        "20": {
                            "net_pp": statistics.mean(lifts),
                            "gross_pp": statistics.mean(lifts),
                            "incoming_missing": {},
                            "incumbent_missing": {},
                        }
                    },
                }
                context = next(row for row in cohorts if row["review"] == day)
                for scope in (
                    ("all", "all"),
                    ("year", day[:4]),
                    ("regime", context["regime"]),
                ):
                    report_groups[scope].append(sample)
                if day[:4] != "2026":
                    report_groups["sensitivity", "exclude_2026"].append(sample)
            summaries.append(
                {
                    "arm": arm,
                    "comparison": tracked,
                    "bps": bps,
                    "pairs": len(pairs),
                    "observed": len(observed),
                    "groups": [
                        {
                            "dimension": k,
                            "group": v,
                            "reviews": len(group),
                            "mean_net_lift_pp": statistics.mean(
                                row["horizons"]["20"]["net_pp"] for row in group
                            ),
                            "quarter_block_interval_95_pp": signal_funnel.summarize_switches(
                                group, 20
                            )["quarter_block_interval_95_pp"],
                        }
                        for (k, v), group in sorted(report_groups.items())
                    ],
                }
            )
    full = buckets["all", "all"]
    coverage = (
        full["residual_covered"] / full["ranked_observations"]
        if full["ranked_observations"]
        else 0.0
    )
    gates = [
        row
        for row in summaries
        if row["comparison"] == "strict" and row["arm"] == "residual"
    ]
    screen = (
        coverage >= 0.90
        and bool(gates)
        and all(
            all(
                next(
                    (
                        r["mean_net_lift_pp"]
                        for r in row["groups"]
                        if r["group"] == group
                    ),
                    0,
                )
                > 0
                for group in ("all", "exclude_2026")
            )
            for row in gates
        )
    )
    out = study.HERE / "nifty500_market_residual_diagnostic_2026-12-16.json"
    payload = (
        json.dumps(
            {
                "window": saved["window"],
                "review_dates": len(cohorts),
                "frozen_baseline_sha256": SWITCH_REFERENCE_SHA256,
                "warmup_index_receipt_sha256": price_digest,
                "warmup_archive_digests": {
                    str(day): sha for day, sha in archives.items()
                },
                "min_coverage": 0.90,
                "actual_ranked_coverage": coverage,
                "screen_passes": screen,
                "coverage": [
                    {"dimension": k, "group": v, **counts}
                    for (k, v), counts in sorted(buckets.items())
                ],
                "summary": summaries,
                "reviews": cohorts,
                "outcome_pairs": [
                    {"comparison": tracked, "arm": arm, "pairs": pairs}
                    for (tracked, arm), pairs in sorted(outcomes.items())
                ],
            },
            indent=2,
            allow_nan=False,
        )
        + "\n"
    )
    try:
        with out.open("x") as stream:
            stream.write(payload)
    except FileExistsError:
        if out.read_text() != payload:
            raise ValueError(
                "saved residual diagnostic differs from this replay"
            ) from None
    print(
        f"market residual screen: ranked coverage {coverage:.2%}; passed={screen}",
        flush=True,
    )


def expanded_volatility_diagnostic(  # noqa: C901 - one matched predeclared full-universe signal diagnostic
    root,
    panel,
    features,
    key_by_isin,
    actions,
    locks,
    blocked,
    announced,
    cross,
    receipt,
):
    days = panel[-1]
    baseline = study.HERE / "nifty500_expanded_calendar_restoration.json"
    raw = baseline.read_bytes()
    saved = json.loads(raw)
    if (
        hashlib.sha256(raw).hexdigest() != SWITCH_REFERENCE_SHA256
        or saved["archive_audit_receipt"] != receipt
        or saved["window"] != [str(days[0]), str(days[-1])]
    ):
        raise ValueError("volatility diagnostic requires the exact restored baseline")
    symbols = {
        key: (isin, panel[2][key], "EQ")
        for isin, key in key_by_isin.items()
        if key in panel[0]
    }
    _, unresolved, revisions, audit = match_retained_actions(
        root,
        symbols,
        {item[0]: panel[0][key].date_to_idx for key, item in symbols.items()},
        features[1][0],
    )
    missing_action_years = {
        int(year) for year, annual in revisions.items() if not annual
    }
    undated = {row["symbol"] for row in audit if row["date"] is None}
    action_days = {
        day: actions.get(day, {}).keys() | unresolved.get(day, {}).keys()
        for day in days
    }
    rows = []
    sectors = features[2]
    for i in range(0, len(days), 5):
        day = days[i]
        momentum = {}

        def capture(key, scores, labels, _day, momentum=momentum):
            if key == "breadth":
                momentum.update(scores)
            return rotation.peer_relative_rank(scores, labels)

        reference = list(
            rotation.targets(features, i, raw_series=panel[0], rank_overlay=capture)[
                "breadth"
            ]
        )
        volatility = {
            name: signal_funnel.cutoff_stock_volatility(features[0][name], day)
            for name in momentum
        }
        scaled = {
            name: raw_score / volatility[name]
            for name, raw_score in momentum.items()
            if volatility[name] is not None
        }
        score = (
            scaled
            if len(scaled) == len(momentum)
            else {**rotation.percentiles(momentum), **rotation.percentiles(scaled)}
        )
        peer_rank = rotation.peer_relative_rank(score, sectors)
        scored = rotation.choose(
            sorted(peer_rank, key=lambda name: (-peer_rank[name], name)), sectors
        )
        outcomes = {}
        for name in sorted(set(reference) | set(scored)):
            status, gross = price_outcome_mark_20(
                panel, i, name, blocked, locks, announced, action_days, undated
            )
            if gross is not None and any(
                d.year in missing_action_years for d in days[i + 1 : i + 21]
            ):
                status, gross = "action_archive_missing_year", None
            outcomes[name] = (status, gross)
        regime = regime_name(day, cross)
        for_day = {
            "review": str(day),
            "regime": regime,
            "maturity": str(days[i + 20]) if i + 20 < len(days) else None,
            "native_eligible": len(momentum),
            "volatility_available": len(scaled),
            "raw": reference,
            "volatility": scored,
            "outcomes": outcomes,
            "shortlist_slots": [],
        }
        for arm, picks, ranking in (
            ("raw", reference, rotation.peer_relative_rank(momentum, sectors)),
            ("volatility", scored, peer_rank),
        ):
            percentiles = rotation.percentiles(ranking)
            for slot, name in enumerate(picks, 1):
                status, gross = outcomes[name]
                for_day["shortlist_slots"].append(
                    {
                        "arm": arm,
                        "rank": slot,
                        "name": name,
                        "rank_percentile": percentiles[name],
                        "raw_momentum": momentum[name],
                        "eligibility": "volatility"
                        if name in scaled
                        else "raw_fallback",
                        "gross": gross,
                        "status": status,
                        "regime": regime,
                        "review": str(day),
                        "entry_session": str(days[i + 1])
                        if i + 1 < len(days)
                        else None,
                        "outcome_session": for_day["maturity"]
                        if status == "observed"
                        else None,
                    }
                )
        rows.append(for_day)
    scopes = defaultdict(list)
    for row in rows:
        for scope in (
            ("all", "all"),
            ("regime", row["regime"]),
            ("year", row["review"][:4]),
        ):
            scopes[scope].append(row)
        if row["review"][:4] != "2026":
            scopes["sensitivity", "exclude_2026"].append(row)
    results = {
        str(bps): [
            {
                "dimension": dim,
                "group": name,
                **signal_funnel.volatility_screen_statistics(part, bps),
            }
            for (dim, name), part in sorted(scopes.items())
        ]
        for bps in (25, 50)
    }
    pass_by_cost = {}
    for bps, result in results.items():
        all_rows = next(row for row in result if row["group"] == "all")
        complete_hit = all_rows["complete_basket_hit_rate_pct"]
        pass_by_cost[bps] = bool(
            complete_hit
            and complete_hit[0] > complete_hit[1]
            and (all_rows["complete_basket_mean_lift_pp"] or 0) > 0
            and all(
                (row["changed_mean_lift_pp"] or 0) > 0
                and (row["changed_clamped_mean_lift_pp"] or 0) > 0
                for row in result
                if row["group"] in {"all", "exclude_2026"}
            )
        )
    out = study.HERE / "nifty500_full_pool_volatility_diagnostic_2026-12-16.json"
    payload = (
        json.dumps(
            {
                "window": saved["window"],
                "sessions": len(days),
                "baseline_sha256": SWITCH_REFERENCE_SHA256,
                "screen_passes": all(pass_by_cost.values()),
                "pass_by_cost": pass_by_cost,
                "summary": results,
                "reviews": rows,
                "action_notice_sources": revisions,
            },
            indent=2,
            allow_nan=False,
        )
        + "\n"
    )
    try:
        with out.open("x") as target:
            target.write(payload)
    except FileExistsError:
        if out.read_text() != payload:
            raise ValueError(
                "saved full-pool volatility diagnostic differs from this replay"
            ) from None
    print(
        f"full-pool volatility diagnostic: passed={all(pass_by_cost.values())}",
        flush=True,
    )


PAPER_PROFILE = "nifty500-industry-buffered-breadth-rank-first"
PAPER_RISK_PROFILE = "nifty500-industry-buffered-breadth-rank-first-breadth-recovery-v1"
PAPER_PROFILES = frozenset({PAPER_PROFILE, PAPER_RISK_PROFILE})
PAPER_SCHEMA = "isolated-swing-paper-close@v1"


def paper_digest(payload):
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


def paper_risk_tradeoff(rows):
    by_arm = {(row["bps"], row["arm"]): row for row in rows}
    required = {
        (bps, arm) for bps in (25, 50) for arm in ("reference", "breadth_recovery")
    }
    if len(rows) != len(required) or by_arm.keys() != required:
        return None
    changes = {}
    for bps in (25, 50):
        reference, candidate = (
            by_arm[bps, arm] for arm in ("reference", "breadth_recovery")
        )
        if (
            not reference["accounting_valid_for_comparison"]
            or not candidate["accounting_valid_for_comparison"]
            or reference["sessions"] != 2961
            or candidate["sessions"] != 2961
        ):
            return None
        cagr = candidate["cagr"] - reference["cagr"]
        win = candidate["win_rate_pct"] - reference["win_rate_pct"]
        drawdown = candidate["dd"] - reference["dd"]
        changes[str(bps)] = {
            "cagr_delta_pp": cagr,
            "win_delta_pp": win,
            "drawdown_improvement_pp": drawdown,
            "candidate_max_drawdown_pct": -candidate["dd"],
            "qualifies": cagr >= -1.5
            and win >= -1.5
            and drawdown >= 4
            and -candidate["dd"] < 25,
        }
    return changes


def paper_preferred_profile():
    source = study.HERE / "nifty500_expanded_breadth_recovery_restored.json"
    restored = study.HERE / "nifty500_expanded_calendar_restoration.json"
    if not source.is_file() or not restored.is_file():
        return PAPER_PROFILE, None
    raw = source.read_bytes()
    observed = json.loads(raw)
    if (
        observed["matched_repaired_baseline_sha256"]
        != hashlib.sha256(restored.read_bytes()).hexdigest()
    ):
        return PAPER_PROFILE, None
    change = paper_risk_tradeoff(observed["results"])
    if change and all(row["qualifies"] for row in change.values()):
        return PAPER_RISK_PROFILE, hashlib.sha256(raw).hexdigest()
    return PAPER_PROFILE, None


def paper_replay_decision(
    day, following, targets, states, nav, sources, *, observed=False
):
    """Project an already-computed rank-first book into research-only display fields."""
    if following <= day:
        raise ValueError("invalid paper session order")
    if (
        states.keys() != {str(p) for p in rotation.PHASES}
        or any(
            state["unpriced"]
            or not isfinite(state["cash_inr"])
            or state["cash_inr"] < -0.01
            for state in states.values()
        )
        or not isclose(
            sum(state["close_nav_inr"] for state in states.values()),
            nav,
            rel_tol=0,
            abs_tol=0.01,
        )
    ):
        raise ValueError("paper sleeve state missing, unpriced or unreconciled")
    reviewed = [state for state in states.values() if state["rebalance_at_close"]]
    if len(reviewed) > 1:
        raise ValueError("conflicting paper sleeve review state")
    review = None
    if reviewed:
        state = reviewed[0]
        if not state["buy_plan"].keys() <= targets.keys():
            raise ValueError("retained proposal is outside the reviewed selection")
        review = {
            "sleeve": next(key for key, value in states.items() if value is state),
            "new_names": [
                name
                for name in targets
                if name in state["buy_plan"] and name not in state["holdings"]
            ],
            "increase_names": [
                name
                for name in targets
                if name in state["buy_plan"] and name in state["holdings"]
            ],
            "reduce_names": sorted(state["sell_plan"]),
        }
    row = {
        "schema": PAPER_SCHEMA,
        "profile": PAPER_PROFILE,
        "status": "OBSERVED_PAPER_CLOSE" if observed else "REPLAY_ONLY",
        "universe": "NIFTY_500",
        "session": str(day),
        "next_session": str(following),
        "closing_nav_inr": nav,
        "shortlist": list(targets) if review is not None else [],
        "review": review,
        "sources": sources,
    }
    return {**row, "digest": paper_digest(row)}


def paper_record_envelope(path):
    record = json.loads(path.read_bytes())
    decision = record["decision"]
    session = decision.get("session") or decision["close_session"]
    # Earlier files were sealed before the receipt timestamp was checksummed.
    if "receipt_digest" in record or date.fromisoformat(session) > date(2026, 12, 16):
        receipt = {"recorded_at": record["recorded_at"], "decision": decision}
        if record.get("receipt_digest") != paper_digest(receipt):
            raise ValueError("paper receipt digest mismatch")
    return record


def read_paper_replay(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 128_000:
        raise ValueError("paper decision unavailable or unsafe")
    record = paper_record_envelope(path)
    row = record["decision"]
    raw = dict(row)
    received = raw.pop("digest")
    if not isinstance(received, str) or received != paper_digest(raw):
        raise ValueError("paper decision digest mismatch")
    if (
        raw["schema"] != PAPER_SCHEMA
        or raw["profile"] not in PAPER_PROFILES
        or raw["universe"] != "NIFTY_500"
        or raw["status"]
        not in {"REPLAY_ONLY", "OBSERVED_PAPER_CLOSE", "WATCHLIST_ONLY"}
    ):
        raise ValueError("incompatible paper decision profile")
    return row


def retain_paper_replay(directory, row, *, before=None):
    if (
        directory.is_symlink()
        or not directory.is_dir()
        or directory.stat().st_uid != os.geteuid()
    ):
        raise ValueError("unsafe paper artifact directory")
    day = date.fromisoformat(row["session"])
    target = directory / f"paper-rank-first-{day}.json"
    retain_immutable_paper_record(target, row, read_paper_replay, before=before)


def retain_immutable_paper_record(target, row, existing, *, before=None):
    with NamedTemporaryFile(mode="w", dir=target.parent, delete=False) as handle:
        try:
            recorded = datetime.now(UTC)
            if before is not None and recorded >= before:
                raise ValueError("paper forecast retention missed the opening cutoff")
            receipt = {"recorded_at": recorded.isoformat(), "decision": row}
            json.dump(
                {**receipt, "receipt_digest": paper_digest(receipt)},
                handle,
                sort_keys=True,
                allow_nan=False,
            )
            handle.flush()
            os.fsync(handle.fileno())
            if before is not None and datetime.now(UTC) >= before:
                raise ValueError("paper forecast retention missed the opening cutoff")
            try:
                os.link(handle.name, target)
            except FileExistsError:
                if existing(target) != row:
                    raise ValueError("conflicting immutable paper decision") from None
        finally:
            Path(handle.name).unlink(missing_ok=True)


def verify_paper_inception_link(directory, decision):
    """Bind post-inception watchlists to the same sealed simulated cash book."""
    if decision["status"] != "WATCHLIST_ONLY":
        return None
    path = directory / "paper-rank-first-inception.json"
    linked = decision.get("inception_digest")
    if linked is None and not path.exists() and not path.is_symlink():
        return None
    inception = read_paper_inception(path)
    if linked is None and decision["session"] < inception["close_session"]:
        return None
    if (
        linked != inception["digest"]
        or decision["profile"] != inception["profile"]
        or decision["session"] < inception["close_session"]
    ):
        raise ValueError("paper decision inception digest, profile or session mismatch")
    return inception


def paper_morning(directory, day, following):
    """Read a single close decision. No provider, ranking or portfolio execution."""
    row = read_paper_replay(directory / f"paper-rank-first-{day}.json")
    if row["session"] != str(day) or (
        row["next_session"] != str(following)
        and not (row["status"] == "WATCHLIST_ONLY" and row["next_session"] is None)
    ):
        raise ValueError("paper decision session mismatch")
    verify_paper_inception_link(directory, row)
    return {"phase": "PRIOR_CLOSE_ONLY", "for_session": str(following), "decision": row}


def verified_paper_schedules(root):
    from swing_trading_ai_assistant.market_data.stock_eligibility_v3 import (  # noqa: PLC0415 - verified retained calendar read
        _retained_schedules,
    )

    return _retained_schedules(root)


_DECEMBER_CM_ROLLING_URL = (
    "https://nsearchives.nseindia.in/content/circulars/CMPT77281.pdf"
)
_DECEMBER_CM_ROLLING_SHA256 = (
    "00eabb65ad1927ab97383c3fd5cef74651d24734c03c4a043e230bb19c495960"
)
_DECEMBER_CM_TRADE_NUMBERS = {
    date(2026, 12, day): number
    for number, day in enumerate(
        (
            1,
            2,
            3,
            4,
            7,
            8,
            9,
            10,
            11,
            14,
            15,
            16,
            17,
            18,
            21,
            22,
            23,
            24,
            28,
            29,
            30,
            31,
        ),
        start=2026226,
    )
}


def paper_december_rolling_dates(text):
    """Read only the audited normal equity T+1 annex, never the settlement dates."""
    head, divider, annexes = text.partition(
        "SETTLEMENT CALENDAR NORMAL SEGMENT (ROLLING T+1)"
    )
    annex, following, _ = annexes.partition("Annexure 'B'")
    if (
        "SEGMENT: CAPITAL MARKET SEGMENT" not in head
        or "NCL/CMPT/77281" not in head
        or "Date: Nov 04, 2026" not in head
        or "Settlement calendar for December 2026" not in head
        or not divider
        or not following
    ):
        raise ValueError("unrecognized December capital-market schedule")
    rows = {}
    for match in re.finditer(
        r"^[ \t]*M[ \t]+(\d{7})[ \t]+(\d{2}-[A-Za-z]{3}-\d{2})[ \t]+"
        r"(\d{2}-[A-Za-z]{3}-\d{2})[ \t]+(\d{2}-[A-Za-z]{3}-\d{2})[ \t]+"
        r"(\d{2}-[A-Za-z]{3}-\d{2})[ \t]*$",
        annex,
        re.MULTILINE,
    ):
        sequence, *labels = match.groups()
        start, end, confirmation, settlement = (
            datetime.strptime(label, "%d-%b-%y").date() for label in labels
        )
        if (
            start in rows
            or (start.year, start.month) != (2026, 12)
            or start != end
            or not end < confirmation <= settlement
            or int(sequence) != 2026226 + len(rows)
            or (rows and start <= max(rows))
        ):
            raise ValueError("conflicting December normal equity trade dates")
        rows[start] = int(sequence)
    if rows != _DECEMBER_CM_TRADE_NUMBERS:
        raise ValueError("incomplete December normal equity trade-date annex")
    return rows


def paper_forward_session_fact(target, trade_dates, closures, timing, current):
    """Classify a published next-day plan without minting a confirmed session."""
    from swing_trading_ai_assistant.market_data.current_evidence_acquisition import (  # noqa: PLC0415
        _regular_opening,
    )

    listed = target in trade_dates
    holiday = target in closures
    times = timing.open_at, timing.close_at
    if timing.trade_date != target or (times[0] is None) != (times[1] is None):
        return "CONFLICT"
    state = current["state"]
    if state in {"CALENDAR_CONFLICT", "CALENDAR_INVALID"}:
        return "CONFLICT"
    if state == "CLOSED" and (listed or times[0] is not None):
        return "CONFLICT"
    if state == "TRADING" and (holiday or current["open"] != times[0]):
        return "CONFLICT"
    if holiday:
        return "CONFLICT" if listed or times[0] is not None else "PUBLISHED_CLOSURE"
    if times == (None, None):
        return "AWAITING_DATED_TIMING" if listed else "UNKNOWN"
    if not listed or times != _regular_opening(target):
        return "UNRESOLVED_EXCEPTION"
    return "SCHEDULED_TRADING"


def paper_forward_calendar_preview(root, day, *, clock=None):
    """Read-only, one-calendar-day preview using the audited December CM release."""
    result = _paper_forward_date(root, day, day + timedelta(days=1), clock=clock)
    if result["status"] == "NO_PUBLISHED_WEEKEND_HOURS":
        result["status"] = "UNKNOWN"
    return result


def _paper_forward_date(root, day, target, *, clock=None):
    if not 1 <= (target - day).days <= 4:
        raise ValueError("unsupported preview distance")
    from swing_trading_ai_assistant.market_data import (  # noqa: PLC0415 - isolated preview adapter
        current_evidence_acquisition as cal,
    )

    clock = clock or (lambda: datetime.now(UTC))
    started = clock()
    local = timezone(timedelta(hours=5, minutes=30))
    if started.utcoffset() != timedelta() or started.astimezone(local).date() != day:
        raise ValueError(
            "preview requires a current local decision date and UTC observation clock"
        )
    if (target.year, target.month) != (2026, 12) or target.day == 1:
        raise ValueError("no qualified forward source for this date boundary")
    retained = tuple(row for row in verified_paper_schedules(root) if row[0] <= started)
    if paper_calendar_status(retained, day) != "TRADING":
        raise ValueError(
            "forward preview requires a retained current trading-session anchor"
        )
    transport = cal.BoundedOfficialHttpSessionV1()
    pdf = transport.get(
        _DECEMBER_CM_ROLLING_URL,
        {"Accept": "application/pdf", "User-Agent": cal.DEFAULT_USER_AGENT},
    )
    pdf_at = clock()
    if (
        pdf.status_code != 200
        or pdf.response_url != _DECEMBER_CM_ROLLING_URL
        or pdf.headers.get_single("Content-Type") != "application/pdf"
        or hashlib.sha256(pdf.body).hexdigest() != _DECEMBER_CM_ROLLING_SHA256
    ):
        raise ValueError("December normal equity circular changed or is unavailable")
    parser = which("pdftotext")
    if parser is None:
        raise ValueError("pdftotext required to verify the official schedule annex")
    text = subprocess.run(  # noqa: S603 - fixed arguments, bounded digest-pinned public PDF via stdin
        [parser, "-layout", "-", "-"],
        input=pdf.body,
        capture_output=True,
        timeout=15,
        check=True,
    ).stdout.decode()
    trades = paper_december_rolling_dates(text)
    snapshots = [
        cal._fetch_exact(
            transport,
            clock,
            url=url,
            headers={
                "Accept": "application/json",
                "Referer": "https://www.nseindia.com/resources/exchange-communication-holidays",
            },
            maximum_bytes=1_000_000,
            content_type="application/json",
            require_content_disposition=False,
        )
        for url in (
            cal.nse_holiday_master_url_v1(target.year),
            cal.upstox_market_timings_url_v1(target),
        )
    ]
    master, timed = snapshots
    finished = clock()
    timestamps = [started, pdf_at, master.known_at, timed.known_at, finished]
    if timestamps != sorted(timestamps) or any(
        stamp.utcoffset() != timedelta() or stamp.astimezone(local).date() != day
        for stamp in timestamps
    ):
        raise ValueError("forward evidence arrived outside the decision date")
    timing = cal._parse_upstox_timing(timed.body, expected_date=target)
    closures = {
        row.trade_date
        for row in cal._parse_nse_closures(master.body, expected_year=target.year)
    }
    state = paper_forward_session_fact(
        target,
        trades,
        closures,
        timing,
        paper_followup_calendar(root, retained, target, started),
    )
    if target.weekday() >= 5 and state == "UNKNOWN" and timing.open_at is None:
        state = "NO_PUBLISHED_WEEKEND_HOURS"
    return {
        "schema": "rank-first-forward-calendar-preview@v1"
        if target == day + timedelta(days=1)
        else "isolated-forward-date@v1",
        "status": state,
        "decision_session": day.isoformat(),
        "adjacent_calendar_date": target.isoformat(),
        "as_of": finished.isoformat(),
        "scheduled_open": timing.open_at.isoformat()
        if state == "SCHEDULED_TRADING"
        else None,
        "confirmed_morning_schedule_required": True,
        "used_for_entry_assessment": False,
        "rolling_coverage": ["2026-12-01", "2026-12-31"],
        "positive_trade_dates_in_release": len(trades),
        "target_normal_t1_settlement_number": trades.get(target),
        "sources": [
            {
                "url": _DECEMBER_CM_ROLLING_URL,
                "sha256": _DECEMBER_CM_ROLLING_SHA256,
                "observed_at": pdf_at.isoformat(),
            },
            *(
                {
                    "url": row.request_url,
                    "sha256": hashlib.sha256(row.body).hexdigest(),
                    "observed_at": row.known_at.isoformat(),
                }
                for row in snapshots
            ),
        ],
    }


def paper_calendar_status(calendar, day):
    # Equal-time releases cannot be ordered by filename to settle a conflict.
    latest = None
    state = "UNKNOWN"
    for stamp, _, start, end, sessions in reversed(calendar):
        if latest is not None and stamp < latest:
            break
        if start <= day <= end:
            candidate = "TRADING" if day in sessions else "CLOSED"
            if latest is not None and candidate != state:
                return "UNKNOWN"
            latest, state = stamp, candidate
    return state


def validate_paper_forward_receipt(receipt, watch, watch_header, *, available_by):
    """Bind the archived forward observations to exactly one sealed watchlist."""
    from swing_trading_ai_assistant.market_data.current_evidence_acquisition import (  # noqa: PLC0415
        _regular_opening,
        nse_holiday_master_url_v1,
        upstox_market_timings_url_v1,
    )

    payload = {key: value for key, value in receipt.items() if key != "digest"}
    if (
        receipt.get("digest") != paper_digest(payload)
        or receipt.get("schema") != "rank-first-forward-calendar-receipt@v1"
        or watch.get("status") != "WATCHLIST_ONLY"
        or watch_header["decision"] != watch
        or receipt.get("watchlist_digest") != watch["digest"]
        or receipt.get("watchlist_receipt_digest") != watch_header.get("receipt_digest")
        or not re.fullmatch(r"[0-9a-f]{64}", str(watch_header.get("receipt_digest")))
        or receipt.get("profile") != watch["profile"]
        or receipt.get("universe") != watch["universe"]
        or receipt.get("inception_digest") != watch.get("inception_digest")
        or receipt.get("session") != watch["session"]
    ):
        raise ValueError("forward receipt differs from the sealed evening watchlist")
    day = date.fromisoformat(watch["session"])
    target = day + timedelta(days=1)
    evidence = receipt["evidence"]
    opening, _ = _regular_opening(target)
    observed = datetime.fromisoformat(evidence["as_of"])
    recorded = datetime.fromisoformat(receipt["recorded_at"])
    watch_at = datetime.fromisoformat(watch_header["recorded_at"])
    local = timezone(timedelta(hours=5, minutes=30))
    sources = evidence["sources"]
    expected = [
        _DECEMBER_CM_ROLLING_URL,
        nse_holiday_master_url_v1(target.year),
        upstox_market_timings_url_v1(target),
    ]
    if (
        evidence.get("schema") != "rank-first-forward-calendar-preview@v1"
        or evidence.get("status") != "SCHEDULED_TRADING"
        or evidence.get("decision_session") != str(day)
        or evidence.get("adjacent_calendar_date") != str(target)
        or watch.get("next_session") not in {None, str(target)}
        or evidence.get("scheduled_open") != opening.isoformat()
        or evidence.get("rolling_coverage") != ["2026-12-01", "2026-12-31"]
        or (target.year, target.month) != (2026, 12)
        or target.day == 1
        or evidence.get("positive_trade_dates_in_release") != 22
        or target not in _DECEMBER_CM_TRADE_NUMBERS
        or evidence.get("target_normal_t1_settlement_number")
        != _DECEMBER_CM_TRADE_NUMBERS[target]
        or evidence.get("confirmed_morning_schedule_required") is not True
        or evidence.get("used_for_entry_assessment") is not False
        or [row["url"] for row in sources] != expected
        or sources[0].get("sha256") != _DECEMBER_CM_ROLLING_SHA256
        or any(
            not re.fullmatch(r"[0-9a-f]{64}", str(row.get("sha256"))) for row in sources
        )
    ):
        raise ValueError(
            "forward receipt lacks approved date, source or planned opening"
        )
    source_times = [datetime.fromisoformat(row["observed_at"]) for row in sources]
    stamps = [*source_times, observed, recorded]
    if (
        any(
            stamp.utcoffset() != timedelta() or stamp.astimezone(local).date() != day
            for stamp in [*stamps, watch_at]
        )
        or stamps != sorted(stamps)
        or not watch_at <= recorded <= available_by
        or recorded >= opening
    ):
        raise ValueError("forward receipt was unavailable at the evening cutoff")
    return target, opening, observed


def read_paper_forward_receipt(path, *, available_by=None):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 16_000:
        raise ValueError("unsafe or missing paper forward receipt")
    envelope = paper_record_envelope(path)
    row = envelope["decision"]
    payload = {key: value for key, value in row.items() if key != "digest"}
    stored = datetime.fromisoformat(envelope["recorded_at"])
    assembled = datetime.fromisoformat(row["recorded_at"])
    local = timezone(timedelta(hours=5, minutes=30))
    if (
        row.get("digest") != paper_digest(payload)
        or stored.utcoffset() != timedelta()
        or assembled.utcoffset() != timedelta()
        or assembled > stored
        or stored.astimezone(local).date() != date.fromisoformat(row["session"])
        or (available_by is not None and stored > available_by)
    ):
        raise ValueError("invalid immutable paper forward receipt")
    return row


def retain_paper_forward_receipt(root, directory, day, watch, header):
    path = directory / f"paper-rank-first-forward-calendar-{day}.json"
    if path.exists() or path.is_symlink():
        row = read_paper_forward_receipt(path)
    else:
        evidence = paper_forward_calendar_preview(root, day)
        payload = {
            "schema": "rank-first-forward-calendar-receipt@v1",
            "session": str(day),
            "watchlist_digest": watch["digest"],
            "watchlist_receipt_digest": header.get("receipt_digest"),
            "profile": watch["profile"],
            "universe": watch["universe"],
            "inception_digest": watch.get("inception_digest"),
            "recorded_at": datetime.now(UTC).isoformat(),
            "evidence": evidence,
        }
        row = {**payload, "digest": paper_digest(payload)}
        validate_paper_forward_receipt(
            row, watch, header, available_by=datetime.now(UTC)
        )
        retain_immutable_paper_record(path, row, read_paper_forward_receipt)
    validate_paper_forward_receipt(row, watch, header, available_by=datetime.now(UTC))
    return row


class AdjacentSessionUnavailable(ValueError):
    """The current session is verified but its neighbor is unknown."""


def paper_calendar_pair(root, day, *, morning=False, calendar=None):
    calendar = verified_paper_schedules(root) if calendar is None else calendar
    if paper_calendar_status(calendar, day) != "TRADING":
        raise ValueError("requested paper session lacks trading-calendar evidence")
    for offset in range(1, 31):
        adjacent = day + timedelta(days=-offset if morning else offset)
        state = paper_calendar_status(calendar, adjacent)
        if state == "TRADING":
            return (adjacent, day) if morning else (day, adjacent)
        if state == "UNKNOWN":
            break
    raise AdjacentSessionUnavailable(
        "adjacent paper session lacks trading-calendar evidence"
    )


def paper_watch_selection(
    day, members, raw, bars, calendar, *, include_ranked_pool=False
):
    calendar = tuple(calendar)
    if (
        len(calendar) != 241
        or tuple(sorted(set(calendar))) != calendar
        or calendar[-1] != day
    ):
        raise ValueError(
            "paper watchlist requires the exact 241-session verified exchange calendar"
        )
    admitted = frozenset(calendar)
    expected = {symbol for symbol, _ in members.values()}
    if raw.keys() != expected or bars.keys() != expected:
        raise ValueError("paper watchlist lacks verified EQ price coverage")
    features = {}
    for symbol in sorted(expected):
        prices, current = bars[symbol], raw[symbol].bars[-1]
        if not prices or prices[-1].session != day or current.session != day:
            raise ValueError(f"paper watchlist has stale or future prices for {symbol}")
        shared.validate(prices)
        if any(
            not isclose(
                getattr(prices[-1], name),
                getattr(current, name),
                rel_tol=0,
                abs_tol=0.01,
            )
            for name in ("open", "high", "low", "close")
        ):
            raise ValueError(
                f"paper watchlist close cannot be reconciled against NSE for {symbol}"
            )
        if prices[-1].volume != current.volume:
            raise ValueError(
                f"paper watchlist closing volume cannot be reconciled against NSE for {symbol}"
            )
        trailing = [bar for bar in prices if bar.session >= calendar[0]]
        if any(bar.session not in admitted for bar in trailing):
            raise ValueError(
                f"paper watchlist contains off-calendar adjusted history for {symbol}"
            )
        features[symbol] = study.w.prepare_symbol_series(trailing)
    sectors = dict(members.values())
    membership = SimpleNamespace(
        snapshot_for=lambda _day: SimpleNamespace(members=expected)
    )
    dated = membership_cross_section((features, ((day,),), sectors, membership, (day,)))
    cross = (calendar, *dated[1][1:])
    if day not in cross[4]:
        raise ValueError("paper watchlist lacks aligned breadth and momentum history")
    panel = features, cross, sectors, membership, (day,)
    shortlist, ranked_pool = paper_watch_ranks(panel, raw, members, include_ranked_pool)
    identity = paper_digest(
        [
            (
                symbol,
                [
                    (
                        str(bar.session),
                        bar.open,
                        bar.high,
                        bar.low,
                        bar.close,
                        bar.volume,
                    )
                    for bar in bars[symbol]
                ],
            )
            for symbol in sorted(features)
        ]
    )
    coverage = {
        "expected_eq": len(expected),
        "verified_terminal_bars": len(features),
        "breadth_pct": cross[4][day],
        "aligned_241_session_bars": sum(len(s.bars) == 241 for s in features.values()),
        "adjusted_bar_series_sha256": identity,
    }
    if ranked_pool is not None:
        coverage["ranked_pool"] = ranked_pool
    return shortlist, coverage


def paper_watch_ranks(panel, raw, members, include_ranked_pool):
    if not include_ranked_pool:
        return list(
            rotation.targets(panel, 0, raw_series=raw, peer_relative=True)["breadth"]
        ), None
    ranked = {}

    def capture_ranking(model, scores, industries, _day):
        ranked_scores = rotation.peer_relative_rank(scores, industries)
        if model == "breadth":
            ranked.update(ranked_scores)
        return ranked_scores

    shortlist = list(
        rotation.targets(panel, 0, raw_series=raw, rank_overlay=capture_ranking)[
            "breadth"
        ]
    )
    identities = {
        symbol: (isin, industry) for isin, (symbol, industry) in members.items()
    }
    pool = [
        {
            "rank": rank,
            "symbol": name,
            "isin": identities[name][0],
            "industry": identities[name][1],
            "score": ranked[name],
        }
        for rank, name in enumerate(
            sorted(ranked, key=lambda name: (-ranked[name], name)), 1
        )
    ]
    return shortlist, pool


def paper_warmup_row(isin, symbol, audit_days, warmup, observed_dates, available):
    missing = [session for session in warmup if session not in available]
    raw_missing = [session for session in warmup if session not in observed_dates]
    if not missing:
        status = "aligned"
    elif not raw_missing:
        status = "recoverable_from_verified_raw"
    elif observed_dates and observed_dates == [
        session for session in audit_days if session >= observed_dates[0]
    ]:
        status = "short_observed_history"
    else:
        status = "raw_history_gap"
    return {
        "isin": isin,
        "symbol": symbol,
        "status": status,
        "first_observed_raw": str(observed_dates[0]) if observed_dates else None,
        "raw_missing_sessions": list(map(str, raw_missing)),
        "adjusted_missing_sessions": list(map(str, missing)),
    }


def paper_warmup_audit(root, day):
    """Find bounded, raw-backed adjusted history gaps without capturing data."""
    from swing_trading_ai_assistant.historical_evaluation.fresh_universe import (  # noqa: PLC0415
        is_supported_eq,
        read_nifty500,
    )

    roster, evidence, _ = read_nifty500(root, day=day)
    members = {row[0]: symbol for symbol, row in roster.items() if is_supported_eq(row)}
    report, _, _ = _member_warmup(
        root, day, members, evidence["same_session_record_sha256"]
    )
    return report


def _member_warmup(root, day, members, roster_digest, replay_calendar=None):
    from swing_trading_ai_assistant.market_data.stock_eligibility_v3 import (  # noqa: PLC0415
        nse_expected_sessions,
    )

    if len(set(members.values())) != len(members):
        raise ValueError("ambiguous warm-up symbols")
    expected = {
        date.fromisoformat(key): digest
        for key, digest in json.loads(
            (study.HERE / "universe_sources.json").read_text()
        )["archive_digests"].items()
        if date.fromisoformat(key) <= day
    }
    provider = NseBhavcopyProvider(storage_root=root)
    if day > max(expected):
        for session in paper_extension_sessions(
            root, max(expected), day, replay_calendar
        ):
            archive = provider._read_cached_session(session)
            if archive is None or not archive.rows:
                raise ValueError(
                    f"warm-up audit missing a verified Bhavcopy for {session}"
                )
            expected[session] = archive.sha256
    audit_days = sorted(expected)[-301:]
    warmup = audit_days[-241:]
    if len(audit_days) != 301 or audit_days[-1] != day:
        raise ValueError("warm-up audit lacks 301 completed archive sessions")
    prices, accepted, rejected = archived_prices(
        root,
        set(members),
        {str(d) for d in audit_days},
        eq_positive_only=True,
        include_warmup=False,
    )
    if rejected or accepted != {d: expected[d] for d in audit_days}:
        raise ValueError(
            "warm-up audit raw archive does not match the verified receipts"
        )
    bars = study.w.load_provider_daily_bars(
        root,
        set(members.values()),
        provider="nse-bhavcopy",
        expected_isins={symbol: isin for isin, symbol in members.items()},
    )
    rows = [
        paper_warmup_row(
            isin,
            symbol,
            audit_days,
            warmup,
            sorted(prices.get(isin, {})),
            {bar.session for bar in bars.get(symbol, ()) if bar.session <= day},
        )
        for isin, symbol in sorted(members.items(), key=lambda item: item[1])
    ]
    try:
        retained_calendar = (
            list(nse_expected_sessions(root, warmup[0], day))
            if replay_calendar is None
            else paper_extension_sessions(
                root, warmup[0] - timedelta(days=1), day, replay_calendar
            )
        )
        calendar_status = "MATCHED" if retained_calendar == warmup else "DIFFERS"
    except ValueError:
        calendar_status = "INCOMPLETE"
    report = {
        "session": str(day),
        "universe": "NIFTY_500",
        "roster_sha256": roster_digest,
        "archive_sessions_checked": len(audit_days),
        "warmup_sessions": list(map(str, warmup)),
        "retained_schedule_admission": calendar_status,
        "status_counts": Counter(row["status"] for row in rows),
        "members": rows,
    }
    # Keep the exact prices used by this audit local to the caller.
    return report, bars, accepted[day]


def paper_watch_decision(
    day,
    following,
    shortlist,
    sources,
    inception_digest=None,
    *,
    profile=PAPER_PROFILE,
    target_exposure=None,
    ranked_pool=None,
):
    row = {
        "schema": PAPER_SCHEMA,
        "profile": profile,
        "status": "WATCHLIST_ONLY",
        "universe": "NIFTY_500",
        "session": str(day),
        "next_session": str(following) if following else None,
        "review": None,
        "shortlist": shortlist,
        "sources": sources,
        "inception_digest": inception_digest,
        "policy_exposure": target_exposure,
    }
    if ranked_pool is not None:
        row["ranked_pool"] = ranked_pool
    return {**row, "digest": paper_digest(row)}


def read_paper_inception(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 128_000:
        raise ValueError("paper inception unavailable or unsafe")
    row = paper_record_envelope(path)["decision"]
    digest = row["digest"]
    raw = {key: value for key, value in row.items() if key != "digest"}
    if (
        digest != paper_digest(raw)
        or raw["profile"] not in PAPER_PROFILES
        or raw["schema"] != "rank-first-paper-inception@v1"
        or raw["status"] != "NEW_SIMULATED_CASH_BOOK"
        or raw["starting_cash_inr"] != 1_000_000
        or raw["holdings"] != []
        or raw["sleeve_cash_inr"] != {str(phase): 250_000 for phase in rotation.PHASES}
    ):
        raise ValueError("invalid paper inception record")
    return row


def retain_paper_inception(directory, day, sources, *, profile=PAPER_PROFILE):
    if (
        directory.is_symlink()
        or not directory.is_dir()
        or directory.stat().st_uid != os.geteuid()
    ):
        raise ValueError("unsafe paper inception directory")
    row = {
        "schema": "rank-first-paper-inception@v1",
        "profile": profile,
        "status": "NEW_SIMULATED_CASH_BOOK",
        "close_session": str(day),
        "starting_cash_inr": 1_000_000,
        "sleeve_cash_inr": {str(phase): 250_000 for phase in rotation.PHASES},
        "holdings": [],
        "sources": sources,
    }
    sealed = {**row, "digest": paper_digest(row)}
    retain_immutable_paper_record(
        directory / "paper-rank-first-inception.json", sealed, read_paper_inception
    )
    return sealed


def paper_watch_profile(directory, sources, *, ranked_source=False):
    if ranked_source:
        return PAPER_PROFILE, None
    inception_path = directory / "paper-rank-first-inception.json"
    profile, evidence = paper_preferred_profile()
    inception = (
        read_paper_inception(inception_path) if inception_path.exists() else None
    )
    if inception is not None:
        profile = inception["profile"]
    if profile == PAPER_RISK_PROFILE:
        if evidence is None:
            raise ValueError("risk-managed paper profile lacks its matched evidence")
        sources["risk_comparison_sha256"] = evidence
    return profile, inception


def paper_watch_exposure(directory, profile, current, lag_date):
    lag_path = directory / f"paper-rank-first-{lag_date}.json"
    lag = None
    if lag_path.exists():
        older = read_paper_replay(lag_path)
        if older["status"] == "WATCHLIST_ONLY" and older["session"] == lag_date:
            verify_paper_inception_link(directory, older)
            if older["profile"] == profile:
                lag = older["sources"]["breadth_pct"]
    base_target = {"weight": 0.5 if current < 50 else 1.0}
    policy = (
        breadth_recovery_weights(base_target, current, lag)
        if profile == PAPER_RISK_PROFILE
        else base_target
    )
    return {
        "status": "POLICY_TARGET_ONLY",
        "scope": "reviewed sleeve",
        "target_pct": 100 * policy["weight"],
        "current_breadth_pct": current,
        "lag_session": lag_date,
        "lag_breadth_pct": lag,
    }


_replay_close = ContextVar("replay_close", default=None)


@contextmanager
def replay_closing_inputs(root, day, replay_calendar=None):
    """Use one dated snapshot for ranking and liquidity in an isolated replay."""
    members, raw, bars, warmup, archive = _load_watch_inputs(
        root, day, True, replay_calendar
    )
    history = {
        name: [b for b in values if b.session <= day] for name, values in bars.items()
    }
    inputs = members, raw, history, warmup, archive
    token = _replay_close.set((root, day, inputs))
    try:
        yield inputs
    finally:
        _replay_close.reset(token)


def paper_watch_inputs(root, day):
    snapshot = _replay_close.get()
    if snapshot is not None and snapshot[:2] == (root, day):
        return snapshot[2]
    return _load_watch_inputs(root, day)


def _load_watch_inputs(root, day, retained=False, replay_calendar=None):
    from swing_trading_ai_assistant.historical_evaluation.fresh_universe import (  # noqa: PLC0415
        is_supported_eq,
        read_nifty500,
    )

    if retained:
        members, digest, _ = paper_member_evidence(root, day)
    else:
        roster, evidence, _ = read_nifty500(root, day=day)
        members = {
            row[0]: (symbol, row[2])
            for symbol, row in roster.items()
            if is_supported_eq(row)
        }
        digest = evidence["same_session_record_sha256"]
    warmup, bars, closing_digest = _member_warmup(
        root,
        day,
        {isin: name for isin, (name, _) in members.items()},
        digest,
        replay_calendar,
    )
    missing = warmup["status_counts"].get("recoverable_from_verified_raw", 0)
    if missing:
        raise ValueError(
            f"paper watchlist withheld until {missing} raw-backed adjusted warm-up gaps are recovered"
        )
    archive = NseBhavcopyProvider(storage_root=root)._read_cached_session(day)
    if archive is None:
        raise ValueError("paper watchlist is missing the completed Bhavcopy")
    if archive.sha256 != closing_digest:
        raise ValueError("closing archive changed after warm-up audit")
    raw = {
        row.symbol: study.w.prepare_symbol_series(
            [
                study.w.DailyBar(
                    day,
                    float(row.open),
                    float(row.high),
                    float(row.low),
                    float(row.close),
                    row.volume,
                )
            ]
        )
        for row in archive.rows
        if row.isin in members
        and row.symbol == members[row.isin][0]
        and row.series == "EQ"
        and row.volume > 0
        and row.isin not in archive.invalid_keys
        and row.symbol not in archive.invalid_keys
    }
    return members, raw, bars, warmup, archive


def paper_parity_audit(root, day):
    """Compare the sealed paper decision with the independently assembled historical entry point."""
    directory = root / "paper-observations-v1" / "rank-first"
    record = read_paper_replay(directory / f"paper-rank-first-{day}.json")
    if record["session"] != str(day) or record["profile"] not in PAPER_PROFILES:
        raise ValueError("different historical paper decision")
    with replay_closing_inputs(root, day) as inputs:
        return compare_retained_decision(day, record, inputs)


def compare_retained_decision(day, record, inputs):
    members, raw, bars, warmup, archive = inputs
    grid = tuple(date.fromisoformat(value) for value in warmup["warmup_sessions"])
    shortlist, coverage = paper_watch_selection(
        day, members, raw, bars, grid, include_ranked_pool=True
    )
    ranked_pool = coverage["ranked_pool"]
    supported = dict(members.values())
    prepared = {
        symbol: study.w.prepare_symbol_series(
            [bar for bar in rows if bar.session >= grid[0]]
        )
        for symbol, rows in bars.items()
    }
    snapshot = SimpleNamespace(members=frozenset(supported))
    history = membership_cross_section(
        (
            prepared,
            (grid,),
            supported,
            SimpleNamespace(snapshot_for=lambda _day: snapshot),
            (day,),
        )
    )
    prior_target = rotation.targets(history, 0, raw_series=raw, peer_relative=True)[
        "breadth"
    ]
    aligned = {
        name
        for name, features in prepared.items()
        if tuple(bar.session for bar in features.bars) == grid
    }
    eligible = {
        name
        for name in prepared
        if rotation.still_breadth_eligible(history, raw, day, name)
    }
    closes = {
        name: [bar.close for bar in features.bars[-50:]]
        for name, features in prepared.items()
        if len(features.bars) >= 50
    }
    above = {
        name for name, values in closes.items() if values[-1] > statistics.mean(values)
    }
    industries = Counter(supported[name] for name in shortlist)
    if (
        shortlist != record["shortlist"]
        or record.get("ranked_pool", ranked_pool) != ranked_pool
        or shortlist != list(prior_target)
        or coverage["adjusted_bar_series_sha256"]
        != record["sources"]["adjusted_bar_series_sha256"]
        or record["sources"]["member_source_sha256"] != warmup["roster_sha256"]
        or record["sources"]["bhavcopy_sha256"] != archive.sha256
        or not isclose(
            coverage["breadth_pct"], 100 * len(above) / len(closes), abs_tol=1e-9
        )
        or not isclose(
            coverage["breadth_pct"], record["sources"]["breadth_pct"], abs_tol=1e-9
        )
        or {entry["symbol"] for entry in ranked_pool} != eligible
        or not eligible <= aligned
        or max(industries.values(), default=0) > 2
    ):
        raise ValueError(
            "current paper selector disagrees with immutable inputs or historical ranking"
        )
    return {
        "session": str(day),
        "retained_decision_sha256": record["digest"],
        "cohort_count": len(supported),
        "paper_shortlist": shortlist,
        "historical_shortlist": list(prior_target),
        "adjusted_price_basis": "same-session NSE closing-price basis; exact terminal volume",
        "membership_basis": "same-session verified Nifty 500 roster passed to both paths",
        "breadth": {
            "above_sma50": len(above),
            "with_sma50": len(closes),
            "aligned_above_sma50": len(above & aligned),
            "aligned_with_sma50": len(closes.keys() & aligned),
            "paper_breadth_pct": coverage["breadth_pct"],
            "historical_breadth_pct": history[1][4][day],
            "per_review_target_pct": 50 if history[1][4][day] < 50 else 100,
        },
        "warmup_status_counts": warmup["status_counts"],
        "strict_240_return_eligible_positive": len(eligible),
        "ranked_pool_count": len(ranked_pool),
        "ranked_pool_sha256": paper_digest(ranked_pool),
        "ranked_sector_counts": dict(industries),
        "matched": True,
    }


def paper_price_ready_at(day, closing):
    """Allow regular-session auction matching to finish before using an EQ archive."""
    local = timezone(timedelta(hours=5, minutes=30))
    if closing.utcoffset() is None or closing.astimezone(local).date() != day:
        raise ValueError("paper price cutoff needs a dated exchange close")
    if day >= date(2026, 12, 7) and closing.astimezone(local).time() == time(15, 30):
        return closing + timedelta(minutes=15)
    return closing


def paper_watchlist(root, day, directory, *, initialize=False, ranked_source=False):
    local_now = datetime.now(timezone(timedelta(hours=5, minutes=30)))
    target = directory / f"paper-rank-first-{day}.json"
    if target.exists() or target.is_symlink():
        retained = read_paper_replay(target)
        if retained["status"] != "WATCHLIST_ONLY" or retained["session"] != str(day):
            raise ValueError("requested close already has a different paper decision")
        verify_paper_inception_link(directory, retained)
        if initialize and retained["inception_digest"] is None:
            raise ValueError(
                "the retained watchlist predates paper inception and cannot be relabeled"
            )
        return retained
    if day != local_now.date() or local_now.time() < time(15, 30):
        raise ValueError("new paper watchlist requires today's completed close")
    calendar = verified_paper_schedules(root)
    if paper_calendar_status(calendar, day) != "TRADING":
        raise ValueError(
            "paper watchlist close lacks retained trading-calendar evidence"
        )
    session = paper_followup_calendar(root, calendar, day, local_now)
    if session["state"] != "TRADING" or local_now < paper_price_ready_at(
        day, session["close"]
    ):
        raise ValueError("paper watchlist requires completed closing auction")
    members, raw, bars, warmup, archive = paper_watch_inputs(root, day)
    receipt = paper_followup_archive(
        NseBhavcopyProvider(storage_root=root),
        day,
        session["close"],
        local_now,
        archive.sha256,
    )
    if receipt["state"] != "PRICE_VERIFIED":
        raise ValueError("paper watchlist requires a post-close exchange archive")
    warmup_calendar = tuple(
        date.fromisoformat(value) for value in warmup["warmup_sessions"]
    )
    shortlist, coverage = paper_watch_selection(
        day, members, raw, bars, warmup_calendar, include_ranked_pool=ranked_source
    )
    ranked_pool = coverage.pop("ranked_pool", None)
    sources = {
        "member_source_sha256": warmup["roster_sha256"],
        "bhavcopy_sha256": archive.sha256,
        "warmup_status_counts": warmup["status_counts"],
        **coverage,
    }
    try:
        _, following = paper_calendar_pair(root, day, calendar=calendar)
    except ValueError:
        following = None
    picked = set(shortlist)
    sources["shortlist_isins"] = {
        name: isin for isin, (name, _) in members.items() if name in picked
    }
    profile, inception = paper_watch_profile(
        directory, sources, ranked_source=ranked_source
    )
    target_exposure = paper_watch_exposure(
        directory, profile, coverage["breadth_pct"], warmup["warmup_sessions"][-21]
    )
    if initialize and not ranked_source:
        inception = retain_paper_inception(directory, day, sources, profile=profile)
    row = paper_watch_decision(
        day,
        following,
        shortlist,
        sources,
        inception["digest"] if inception is not None else None,
        profile=profile,
        target_exposure=target_exposure,
        ranked_pool=ranked_pool,
    )
    verify_paper_inception_link(directory, row)
    retain_ranked_or_legacy_watch(root, directory, row, local_now, ranked_source)
    return row


def retain_ranked_or_legacy_watch(root, directory, row, local_now, ranked_source):
    before = None
    if ranked_source:
        day = date.fromisoformat(row["session"])
        before = datetime.combine(
            day + timedelta(days=1), time(), tzinfo=local_now.tzinfo
        )
        if directory != paper_daily_ranked_directory(root, create=True):
            raise ValueError("daily ranking requires its isolated receipt directory")
    retain_paper_replay(directory, row, before=before)


def paper_extension_sessions(root, baseline_close, completed, calendar=None):
    if calendar is None:
        calendar = verified_paper_schedules(root)
    sessions = []
    for offset in range(1, (completed - baseline_close).days + 1):
        day = baseline_close + timedelta(days=offset)
        result = paper_calendar_status(calendar, day)
        if result == "UNKNOWN":
            raise ValueError(f"forward paper calendar coverage unavailable on {day}")
        if result == "TRADING":
            sessions.append(day)
    if not sessions or sessions[-1] != completed:
        raise ValueError("requested close has no verified forward trading session")
    return sessions


def paper_member_evidence(root, day):
    from swing_trading_ai_assistant.historical_evaluation.fresh_universe import (  # noqa: PLC0415 - read retained roster only
        NIFTY500_URL,
        is_supported_eq,
        nifty500_rows,
    )
    from swing_trading_ai_assistant.market_data.scan_decision_evidence import (  # noqa: PLC0415
        admit_retained_scan_document_v1,
        read_scan_decision_evidence_completed_session_v1,
    )

    path = root / "daily-scan" / f"scan-{day}.json"
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 16_000_000:
        raise ValueError(f"missing completed scan evidence on {day}")
    snapshot = path.read_bytes()
    scan = admit_retained_scan_document_v1(snapshot)
    if scan["universe_type"] != "NIFTY_500":
        raise ValueError(
            f"completed scan on {day} used {scan['universe_type']}, expected NIFTY_500"
        )
    handle = json.loads(snapshot)["decision_evidence_handle"]
    retained = read_scan_decision_evidence_completed_session_v1(root, handle)
    if retained["completed_session"] != str(day) or retained["scan"] != scan:
        raise ValueError(f"completed scan evidence is unbound on {day}")
    evidence = scan["universe_evidence"]
    reference = evidence["same_session_record_sha256"]
    roster_path = (
        root / "universe_snapshots" / "same-session-nifty500" / f"{reference}.json"
    )
    if (
        re.fullmatch(r"[0-9a-f]{64}", reference) is None
        or roster_path.is_symlink()
        or not roster_path.is_file()
        or roster_path.stat().st_size > 2_000_000
    ):
        raise ValueError(f"unverified same-session Nifty 500 roster on {day}")
    raw = roster_path.read_bytes()
    record = json.loads(raw)
    source = base64.b64decode(record["nifty500_source_csv_base64"], validate=True)
    stamp, scan_time = (
        datetime.fromisoformat(value)
        for value in (record["retrieved_at"], scan["scan_timestamp"])
    )
    ist = timezone(timedelta(hours=5, minutes=30))
    if (
        hashlib.sha256(raw).hexdigest() != reference
        or record["schema"] != "same-session-nifty500-source@v1"
        or record["session"] != str(day)
        or record["nifty500_source_url"] != NIFTY500_URL
        or record["nifty500_source_sha256"] != hashlib.sha256(source).hexdigest()
        or any(
            record[key] != evidence[key]
            for key in ("nifty500_source_url", "nifty500_source_sha256", "retrieved_at")
        )
        or stamp.utcoffset() is None
        or scan_time.utcoffset() is None
        or stamp.astimezone(ist).date() != day
        or scan_time.astimezone(ist).date() != day
        or not stamp <= scan_time <= datetime.now(UTC)
    ):
        raise ValueError(f"same-session Nifty 500 roster evidence mismatch on {day}")
    members = nifty500_rows(source)
    if set(members) != set(scan["evaluated_symbols"]):
        raise ValueError(f"completed scan and official roster differ on {day}")
    return (
        {
            isin: (symbol, industry)
            for symbol, (isin, series, industry) in members.items()
            if is_supported_eq((isin, series, industry))
        },
        reference,
        scan["result_identity_sha256"],
    )


def paper_forward_actions(root, day, before=None):
    """Check the existing dated action receipt without upgrading its coverage."""
    from swing_trading_ai_assistant.historical_evaluation.bounded_actions import (  # noqa: PLC0415
        request_url,
    )
    from swing_trading_ai_assistant.market_data import nse_bhavcopy  # noqa: PLC0415

    directory = root / "strategy-action-evidence"
    for path in directory.glob("*.json") if not directory.is_symlink() else ():
        if path.is_symlink() or path.stat().st_size > 12_000_000:
            continue
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != path.stem:
            continue
        record = json.loads(raw)
        manifest = record["manifest"]
        if manifest["from"] != str(day) or manifest["through"] != str(day):
            continue
        body = base64.b64decode(record["response_base64"], validate=True)
        rows = json.loads(body)
        captured = datetime.fromisoformat(manifest["retrieved_at"])
        market_close = datetime.combine(
            day, time(15, 30), tzinfo=timezone(timedelta(hours=5, minutes=30))
        )
        if (
            manifest["schema"] != "nse-bounded-action-response@v1"
            or manifest["request_url"] != request_url(day, day)
            or manifest["response_sha256"] != hashlib.sha256(body).hexdigest()
            or manifest["response_bytes"] != len(body)
            or not isinstance(rows, list)
            or type(manifest["row_count"]) is not int
            or manifest["row_count"] != len(rows)
            or captured.utcoffset() is None
            or not market_close <= captured <= datetime.now(UTC)
            or (before is not None and captured >= before)
        ):
            raise ValueError(f"invalid authenticated action coverage receipt on {day}")
        for row in rows:
            if (
                nse_bhavcopy._parse_session_date(
                    row["exDate"], ("%d-%b-%Y", "%d-%m-%Y")
                )
                != day
            ):
                raise ValueError(
                    f"corporate-action row falls outside the evidence window on {day}"
                )
    # The retained provider contract authenticates returned rows only. It has
    # no exchange-backed assertion that the exact-day response is exhaustive.
    raise ValueError(
        f"complete nonconflicting exchange action coverage is unavailable on {day}"
    )


def paper_followup_calendar(root, schedules, day, cutoff):
    covering = [
        (stamp, digest, day in sessions)
        for stamp, digest, start, end, sessions in schedules
        if stamp <= cutoff and start <= day <= end
    ]
    if not covering:
        return {"state": "CALENDAR_UNKNOWN"}
    latest = max(item[0] for item in covering)
    records = [item for item in covering if item[0] == latest]
    facts = set()
    for _, digest, trades in records:
        if not trades:
            facts.add((None, None))
            continue
        path = root / "calendar-schedules" / "sha256" / f"{digest}.json"
        if path.is_symlink():
            return {"state": "CALENDAR_INVALID"}
        raw = path.read_bytes()
        matches = [
            row for row in json.loads(raw)["sessions"] if row["trade_date"] == str(day)
        ]
        if hashlib.sha256(raw).hexdigest() != digest or len(matches) != 1:
            return {"state": "CALENDAR_INVALID"}
        opening, closing = (
            datetime.fromisoformat(matches[0][key].replace("Z", "+00:00"))
            for key in ("open_at", "close_at")
        )
        if (
            opening.utcoffset() is None
            or closing.utcoffset() is None
            or not opening < closing
        ):
            return {"state": "CALENDAR_INVALID"}
        facts.add((opening.astimezone(UTC), closing.astimezone(UTC)))
    if len(facts) != 1:
        return {"state": "CALENDAR_CONFLICT"}
    opening, closing = facts.pop()
    return {
        "state": "TRADING" if opening else "CLOSED",
        "open": opening,
        "close": closing,
        "digests": sorted(digest for _, digest, _ in records),
    }


def paper_followup_identities(root, decision, recorded, *, with_industry=False):
    from swing_trading_ai_assistant.historical_evaluation.fresh_universe import (  # noqa: PLC0415
        NIFTY500_URL,
        is_supported_eq,
        nifty500_rows,
    )

    digest = decision["sources"]["member_source_sha256"]
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("invalid sealed watchlist roster digest")
    path = root / "universe_snapshots" / "same-session-nifty500" / f"{digest}.json"
    if path.is_symlink() or path.stat().st_size > 2_000_000:
        raise ValueError("unsafe sealed watchlist roster")
    raw = path.read_bytes()
    source = json.loads(raw)
    blob = base64.b64decode(source["nifty500_source_csv_base64"], validate=True)
    published = datetime.fromisoformat(source["retrieved_at"])
    local = timezone(timedelta(hours=5, minutes=30))
    if (
        hashlib.sha256(raw).hexdigest() != digest
        or source["schema"] != "same-session-nifty500-source@v1"
        or source["session"] != decision["session"]
        or source["nifty500_source_url"] != NIFTY500_URL
        or source["nifty500_source_sha256"] != hashlib.sha256(blob).hexdigest()
        or published.utcoffset() is None
        or str(published.astimezone(local).date()) != decision["session"]
        or published > recorded
    ):
        raise ValueError("unbound or late sealed watchlist roster")
    shortlist = decision["shortlist"]
    if (
        not isinstance(shortlist, list)
        or len(shortlist) > 10
        or len(shortlist) != len(set(shortlist))
    ):
        raise ValueError("invalid sealed watchlist slots")
    rows = nifty500_rows(blob)
    if "ranked_pool" in decision:
        verify_paper_ranked_pool(
            decision,
            {
                name: (isin, industry)
                for name, (isin, series, industry) in rows.items()
                if is_supported_eq((isin, series, industry))
            },
        )
    symbols = {
        name: rows[name][0]
        for name in shortlist
        if name in rows and is_supported_eq(rows[name])
    }
    if len(symbols) != len(shortlist) or (
        "shortlist_isins" in decision["sources"]
        and decision["sources"]["shortlist_isins"] != symbols
    ):
        raise ValueError("sealed watchlist lacks exact dated symbol and ISIN identity")
    if with_industry:
        return {name: (isin, rows[name][2]) for name, isin in symbols.items()}
    return symbols


def paper_followup_archive(provider, day, closed, cutoff, pinned=None):  # noqa: C901 - original source and revision admission
    from swing_trading_ai_assistant.market_data import nse_bhavcopy  # noqa: PLC0415

    directory = provider._cache_directory(day)
    closed = paper_price_ready_at(day, closed)
    admitted, premature, late = [], [], []
    for path in (
        directory.glob("*.json") if directory and not directory.is_symlink() else ()
    ):
        if path.is_symlink() or path.stat().st_size > nse_bhavcopy._MAX_SIDECAR_BYTES:
            continue
        row = json.loads(path.read_bytes())
        sha = row.get("sha256")
        if (
            not isinstance(sha, str)
            or not re.fullmatch(r"[0-9a-f]{64}", sha)
            or path.stem != sha
            or row.get("schema") != "nse-bhavcopy-raw@v1"
            or row.get("session") != str(day)
            or row.get("format")
            != ("udiff" if day >= nse_bhavcopy.UDIFF_START else "legacy")
            or row.get("url") != nse_bhavcopy._session_url(day)
            or pinned
            and sha != pinned
        ):
            continue
        blob = directory / f"{sha}.zip"
        if (
            blob.is_symlink()
            or not blob.is_file()
            or blob.stat().st_size > nse_bhavcopy._MAX_RAW_ZIP_BYTES
        ):
            continue
        retrieved = datetime.fromisoformat(row["retrieved_at"])
        content = blob.read_bytes()
        if (
            retrieved.utcoffset() is None
            or sha != hashlib.sha256(content).hexdigest()
            or len(content) != row["bytes"]
        ):
            continue
        if retrieved < closed:
            premature.append(sha)
        elif retrieved > cutoff:
            late.append(sha)
        else:
            admitted.append((retrieved, sha, blob))
    if not admitted:
        return {
            "state": (
                "PRICE_RETAINED_AFTER_CUTOFF"
                if late
                else "PRICE_RETAINED_BEFORE_CLOSE"
                if premature
                else "PRICE_MISSING"
            )
        }
    latest = max(x[0] for x in admitted)
    versions = sorted({x[1] for x in admitted})
    if len({sha for stamp, sha, _ in admitted if stamp == latest}) != 1:
        return {"state": "PRICE_REVISION_CONFLICT", "versions": versions}
    stamp, sha, blob = max(admitted)
    content = blob.read_bytes()
    if hashlib.sha256(content).hexdigest() != sha:
        return {"state": "PRICE_REVISION_CONFLICT", "versions": versions}
    try:
        archive = provider._parse_session(day, content)
    except nse_bhavcopy.DailyProviderError:
        return {"state": "PRICE_INVALID", "versions": versions}
    return {
        "state": "PRICE_VERIFIED",
        "digest": sha,
        "available_revisions": versions,
        "retrieved_at": stamp.isoformat(),
        "archive": archive,
    }


def paper_followup_quote(evidence, name, isin):
    if evidence["state"] != "PRICE_VERIFIED":
        return evidence["state"], None
    archive = evidence["archive"]
    if name in archive.invalid_keys or isin in archive.invalid_keys:
        return "IDENTITY_AMBIGUOUS", None
    related = [row for row in archive.rows if row.symbol == name or row.isin == isin]
    exact = [
        row
        for row in related
        if (row.symbol, row.isin, row.series) == (name, isin, "EQ")
    ]
    if any(
        row.series == "EQ" and (row.symbol != name or row.isin != isin)
        for row in related
    ):
        return "IDENTITY_CHANGED", None
    if len(exact) != 1:
        return "IDENTITY_AMBIGUOUS" if exact else "INSTRUMENT_PRICE_MISSING", None
    if exact[0].volume <= 0:
        return "INSTRUMENT_NOT_TRADED", None
    return "PRICE_VERIFIED", exact[0]


def paper_followup_action_notices(root, first, last, cutoff):
    """Admit matching notice rows. Empty bounded responses cannot prove coverage."""
    return _notice_rows(root, first, last, cutoff, False) + _notice_rows(
        root, first, last, cutoff, True
    )


def _notice_rows(root, first, last, cutoff, prospective):
    from swing_trading_ai_assistant.historical_evaluation.bounded_actions import (  # noqa: PLC0415
        request_url,
    )
    from swing_trading_ai_assistant.market_data import nse_bhavcopy  # noqa: PLC0415

    directory = root / (
        "strategy-action-veto-only" if prospective else "strategy-action-evidence"
    )
    admitted = []
    for path in sorted(directory.glob("*.json")) if not directory.is_symlink() else ():
        if path.is_symlink() or path.stat().st_size > 12_000_000:
            continue
        try:
            raw = path.read_bytes()
            if hashlib.sha256(raw).hexdigest() != path.stem:
                continue
            evidence = json.loads(raw)
            manifest = evidence["manifest"]
            start, end = (
                date.fromisoformat(manifest[key]) for key in ("from", "through")
            )
            stamp = datetime.fromisoformat(manifest["retrieved_at"])
            if (
                manifest["schema"]
                != (
                    "nse-prospective-veto-only@v1"
                    if prospective
                    else "nse-bounded-action-response@v1"
                )
                or manifest["request_url"] != request_url(start, end)
                or start > last
                or end < first
                or stamp.utcoffset() is None
                or stamp > cutoff
                or (not prospective and stamp.date() < end)
            ):
                continue
            body = base64.b64decode(evidence["response_base64"], validate=True)
            rows = json.loads(body)
            if (
                manifest["response_sha256"] != hashlib.sha256(body).hexdigest()
                or manifest["response_bytes"] != len(body)
                or not isinstance(rows, list)
                or len(rows) != manifest["row_count"]
            ):
                continue
            dated = [
                (
                    nse_bhavcopy._parse_session_date(
                        row["exDate"], ("%d-%b-%Y", "%d-%m-%Y")
                    ),
                    row.get("symbol"),
                    row.get("isin"),
                )
                for row in rows
            ]
            if any(not start <= day <= end for day, _, _ in dated):
                continue
            if prospective:
                today = stamp.astimezone(
                    timezone(timedelta(hours=5, minutes=30))
                ).date()
                if not today <= start <= end <= today + timedelta(days=4) or not any(
                    first <= d <= last for d, _, _ in dated
                ):
                    continue
            admitted.append(
                (path.stem, tuple(item for item in dated if first <= item[0] <= last))
            )
        except (OSError, TypeError, KeyError, ValueError):
            continue
    return admitted


def paper_entry_limit(anchor):
    return anchor.close * Decimal("1.03")


def paper_followup_payoff(anchor, entry, terminal, action_state):
    if action_state == "UNAVAILABLE_ACTION_IN_WINDOW":
        return {"state": action_state}
    limit = paper_entry_limit(anchor)
    prices = {
        "entry_open": str(entry.open),
        "entry_limit": str(limit),
        "terminal_close": str(terminal.close),
    }
    if action_state not in {
        "VERIFIED_NO_ACTION",
        "UNAVAILABLE_ACTION_COVERAGE_NOT_PROVEN",
    }:
        return {"state": action_state, **prices}
    if entry.open > limit:
        observation = {"state": "ENTRY_ABOVE_LIMIT", **prices}
    else:
        gross = terminal.close / entry.open
        observation = {
            "state": "OBSERVED",
            **prices,
            "gross_price_ratio": float(gross),
            "net_return_pct": {
                str(bps): float(100 * (gross * (1 - fee) / (1 + fee) - 1))
                for bps in (25, 50)
                for fee in (Decimal(bps) / 20_000,)
            },
        }
    if action_state == "VERIFIED_NO_ACTION":
        return observation
    observation["state"] = f"PROVISIONAL_RAW_{observation['state']}"
    return {"state": action_state, "provisional_raw_price_diagnostic": observation}


def paper_absolute_phase(calendar, day, anchor, anchor_index):
    if day < anchor or paper_calendar_status(calendar, anchor) != "TRADING":
        raise ValueError("paper phase anchor lacks a verified exchange session")
    index, classified = anchor_index, []
    for offset in range(1, (day - anchor).days + 1):
        current = anchor + timedelta(days=offset)
        state = paper_calendar_status(calendar, current)
        if state == "UNKNOWN":
            raise ValueError(
                f"paper review phase lacks verified calendar evidence on {current}"
            )
        if state == "TRADING":
            index += 1
        classified.append(
            {
                "session": str(current),
                "classification": state,
                "absolute_index": index if state == "TRADING" else None,
            }
        )
    if paper_calendar_status(calendar, day) != "TRADING":
        raise ValueError("paper review requires a verified trading close")
    return index, classified


def paper_reference_phase(calendar, day):
    timing_bytes = (
        study.HERE / "nifty500_expanded_calendar_restoration.json"
    ).read_bytes()
    if hashlib.sha256(timing_bytes).hexdigest() != SWITCH_REFERENCE_SHA256:
        raise ValueError("unverified absolute review calendar origin")
    timing = json.loads(timing_bytes)
    anchor = date.fromisoformat(timing["window"][-1])
    anchor_index = timing["archive_audit_receipt"]["candidate_grid_count_if_added"] - 1
    index, continuity = paper_absolute_phase(calendar, day, anchor, anchor_index)
    return anchor, anchor_index, index, continuity


def paper_sleeve_preview(
    shortlist, industries, closes, holdings, cash, target_pct, bps=25
):
    """Use the existing whole-share buffered plan and frozen ranking."""
    if (
        not 0 <= target_pct <= 100
        or not isfinite(cash)
        or cash < 0
        or len(shortlist) > 10
        or len(set(shortlist)) != len(shortlist)
        or not (set(shortlist) | holdings.keys()) <= closes.keys()
        or any(
            not isfinite(closes[name]) or closes[name] <= 0
            for name in set(shortlist) | holdings.keys()
        )
        or max(Counter(industries.get(name) for name in shortlist).values(), default=0)
        > 2
        or any(not industries.get(name) for name in shortlist)
    ):
        raise ValueError(
            "paper sleeve preview lacks verified closes or exceeds its rank/exposure caps"
        )
    fee = bps / 20_000
    equity = cash + sum(
        quantity * closes[name] * (1 - fee) for name, quantity in holdings.items()
    )
    weights = dict.fromkeys(shortlist, target_pct / 1000)
    requested = {}
    sells, buys = buffer.buffered_plan(
        holdings,
        cash,
        weights,
        closes,
        equity,
        fee,
        reserve_by_rank=True,
        requested=requested,
        whole_shares=True,
    )
    reserved = sum(quantity * limit * (1 + fee) for quantity, limit in buys.values())
    return {
        "research_only": True,
        "modeled_round_trip_bps": bps,
        "additions": [
            {
                "symbol": name,
                "shares": qty,
                "maximum_modeled_open_inr": limit,
                "maximum_reserved_inr": qty * limit * (1 + fee),
            }
            for name, (qty, limit) in buys.items()
        ],
        "reductions": [{"symbol": name, "shares": qty} for name, qty in sells.items()],
        "unreserved_demand": {
            name: qty - buys.get(name, (0, None))[0]
            for name, (qty, _) in requested.items()
            if qty > buys.get(name, (0, None))[0]
        },
        "sleeve_cash_before_inr": cash,
        "cash_reserved_inr": reserved,
        "cash_after_reservation_inr": max(0.0, cash - reserved),
        "sale_proceeds_reserved_inr": 0,
    }


def read_paper_no_order_confirmation(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 16_000:
        raise ValueError("missing or unsafe paper no-order confirmation")
    envelope = paper_record_envelope(path)
    row = envelope["decision"]
    signed = dict(row)
    digest = signed.pop("digest", None)
    assessed, retained, opening = (
        datetime.fromisoformat(stamp)
        for stamp in (row["confirmed_at"], envelope["recorded_at"], row["next_open"])
    )
    if (
        row["schema"] != "rank-first-paper-no-order@v1"
        or "receipt_digest" not in envelope
        or digest != paper_digest(signed)
        or not all(
            stamp.utcoffset() is not None for stamp in (assessed, retained, opening)
        )
        or not assessed <= retained < opening
    ):
        raise ValueError("invalid or late paper no-order confirmation")
    return row


def paper_no_order_confirmation(root, following, *, now, schedules=None):
    """Acknowledge a cash-book review without turning its preview into a plan."""
    directory = root / "paper-observations-v1" / "rank-first"
    if schedules is None:
        schedules = verified_paper_schedules(root)
    calendar = tuple(row for row in schedules if row[0] <= now)
    day, _ = paper_calendar_pair(root, following, morning=True, calendar=calendar)
    path = directory / f"paper-rank-first-entry-{day}.json"
    morning = paper_daily_entry_morning(
        root, following, path, now=now, schedules=calendar
    )
    watch, report = morning["decision"], morning["assessment"]
    seed = verify_paper_inception_link(directory, watch)
    opening = datetime.fromisoformat(morning["confirmed_next_open"])
    _, _, review_index, _ = paper_reference_phase(calendar, day)
    local = timezone(timedelta(hours=5, minutes=30))
    capacity = report["portfolio_capacity"]
    if (
        now.astimezone(local).date() != following
        or now >= opening
        or not report["review_due"]
        or review_index != report["absolute_session_index"]
        or review_index % 20 != report["review_phase"]
        or review_index % 20 not in rotation.PHASES
        or report["daily_reservation_state"] != "NO_ACCOUNT_RESERVATION"
        or seed is None
        or capacity["status"]
        not in {
            "VERIFIED_FRESH_INCEPTION_CASH",
            "VERIFIED_NO_ORDER_CASH_CARRY",
        }
        or capacity["holdings"] != []
        or capacity["sleeve_cash_inr"] != seed["sleeve_cash_inr"]
    ):
        raise ValueError("no-order confirmation requires a timely cash-book review")
    row = {
        "schema": "rank-first-paper-no-order@v1",
        "session": str(day),
        "next_session": str(following),
        "next_open": opening.isoformat(),
        "confirmed_at": now.isoformat(),
        "review_phase": report["review_phase"],
        "absolute_session_index": report["absolute_session_index"],
        "watchlist_digest": watch["digest"],
        "assessment_digest": report["digest"],
        "inception_digest": seed["digest"],
        "profile": seed["profile"],
        "status": "CONFIRMED_NO_PAPER_ORDERS",
    }
    return {**row, "digest": paper_digest(row)}


def paper_completed_cash_reviews(root, directory, schedule, seed, day, reviews, now):
    """Recheck each review against its saved pre-open confirmation and actual close."""
    completed = []
    provider = NseBhavcopyProvider(storage_root=root)
    for reviewed, absolute_index in reviews:
        _, following = paper_calendar_pair(root, reviewed, calendar=schedule)
        path = directory / f"paper-rank-first-no-order-{reviewed}.json"
        row = read_paper_no_order_confirmation(path)
        final = paper_followup_calendar(root, schedule, following, now)
        if (
            following > day
            or final["state"] != "TRADING"
            or final["close"] > now
            or final["open"].isoformat() != row["next_open"]
            or row["session"] != str(reviewed)
            or row["next_session"] != str(following)
            or row["review_phase"] != absolute_index % 20
            or row["absolute_session_index"] != absolute_index
            or row["inception_digest"] != seed["digest"]
            or row["profile"] != seed["profile"]
            or row
            != paper_no_order_confirmation(
                root,
                following,
                now=datetime.fromisoformat(row["confirmed_at"]),
                schedules=schedule,
            )
        ):
            raise ValueError(f"unverified paper no-order outcome for review {reviewed}")
        archive = paper_followup_archive(provider, following, final["close"], now)
        if archive["state"] != "PRICE_VERIFIED" or not archive["archive"].rows:
            raise ValueError(
                f"verified completed-session Bhavcopy unavailable on {following}"
            )
        completed.append(
            {
                "review_session": str(reviewed),
                "completed_session": str(following),
                "review_phase": row["review_phase"],
                "confirmation_digest": row["digest"],
                "calendar_digests": final["digests"],
                "bhavcopy_sha256": archive["digest"],
            }
        )
    return completed


def retain_paper_no_order_confirmation(root, following):
    root = root.resolve()
    parent = root / "paper-observations-v1"
    directory = parent / "rank-first"
    if (
        parent.is_symlink()
        or directory.is_symlink()
        or not directory.is_dir()
        or directory.stat().st_uid != os.geteuid()
    ):
        raise ValueError("unsafe isolated paper confirmation directory")
    now = datetime.now(UTC)
    row = paper_no_order_confirmation(root, following, now=now)
    path = directory / f"paper-rank-first-no-order-{row['session']}.json"
    if path.exists() or path.is_symlink():
        retained = read_paper_no_order_confirmation(path)
        if retained != paper_no_order_confirmation(
            root, following, now=datetime.fromisoformat(retained["confirmed_at"])
        ):
            raise ValueError("conflicting immutable no-order confirmation")
    else:
        retain_immutable_paper_record(path, row, read_paper_no_order_confirmation)
        retained = read_paper_no_order_confirmation(path)
    return retained


def paper_action_snapshots_at(root, isin, cutoff):
    """Read digest-verified action snapshots available by the supplied cutoff."""
    from swing_trading_ai_assistant.market_data.corporate_actions import (  # noqa: PLC0415
        CorporateActionCorruptError,
        CorporateActionSnapshotV1,
    )

    if not re.fullmatch(r"INE[A-Z0-9]{9}", isin) or cutoff.utcoffset() is None:
        raise ValueError("invalid paper action identity or observation cutoff")
    base = root / "corporate_action_snapshots" / f"isin={isin}"
    snapshots = []
    if not base.is_symlink() and not base.parent.is_symlink():
        for path in sorted(base.glob("sha256=*/snapshot.json")):
            try:
                if (
                    path.is_symlink()
                    or path.parent.is_symlink()
                    or path.stat().st_size > 4_000_000
                ):
                    continue
                raw = path.read_bytes()
                digest = hashlib.sha256(raw).hexdigest()
                if path.parent.name != f"sha256={digest}":
                    continue
                snapshot = CorporateActionSnapshotV1.from_canonical_json_bytes(raw)
                if snapshot.isin == isin and snapshot.retrieved_at <= cutoff:
                    snapshots.append((snapshot.retrieved_at, digest, snapshot.events))
            except (OSError, ValueError, TypeError, CorporateActionCorruptError):
                continue
    return snapshots


def paper_action_observations(root, isin, session, cutoff):
    """Retained positive evidence only. Missing notices never certify a clear session."""
    snapshots = paper_action_snapshots_at(root, isin, cutoff)
    matches = sorted(
        {
            digest
            for _, digest, events in snapshots
            if any(
                e.effective_date == session and e.announced_at <= cutoff for e in events
            )
        }
    )
    latest = max(snapshots, default=None, key=lambda s: s[:2])
    return {
        "latest_snapshot": latest[1] if latest else None,
        "retrieved_at": latest[0].isoformat() if latest else None,
        "matching_snapshots": matches,
        "coverage_proven": False,
    }


def paper_daily_entry_assessment(root, day, *, now=None, forward=None):  # noqa: C901 - sealed signal and separate order-readiness evidence
    current = datetime.now(UTC) if now is None else now
    local = timezone(timedelta(hours=5, minutes=30))
    root = root.resolve()
    directory = root / "paper-observations-v1" / "rank-first"
    path = directory / f"paper-rank-first-{day}.json"
    record = read_paper_replay(path)
    header = paper_record_envelope(path)
    recorded = datetime.fromisoformat(header["recorded_at"])
    if (
        header["decision"] != record
        or record["status"] != "WATCHLIST_ONLY"
        or record["session"] != str(day)
        or recorded.utcoffset() is None
        or recorded > current
    ):
        raise ValueError(
            "daily entry assessment requires a prior sealed same-session watchlist"
        )
    seed = verify_paper_inception_link(directory, record)
    schedule = verified_paper_schedules(root)
    # Restrict dated evidence to publications actually available by the cutoff.
    schedule = tuple(item for item in schedule if item[0] <= current)
    anchor, first_index, index, continuity = paper_reference_phase(schedule, day)
    phase = index % 20
    today = current.astimezone(local).date()
    evidence = paper_followup_calendar(root, schedule, day, recorded)
    if evidence["state"] != "TRADING" or recorded < evidence["close"]:
        raise ValueError(
            "sealed paper decision was recorded before a verified completed close"
        )
    following = None
    with suppress(ValueError):
        _, following = paper_calendar_pair(root, day, calendar=schedule)
    if following and record["next_session"] not in {None, str(following)}:
        raise ValueError("adjacent calendar disagrees with sealed next session")
    next_calendar = (
        paper_followup_calendar(root, schedule, following, current)
        if following
        else None
    )
    planned = None
    if forward is not None:
        planned, opening, _ = validate_paper_forward_receipt(
            forward, record, header, available_by=current
        )
        fact = paper_followup_calendar(root, schedule, planned, current)
        if (following is not None and following != planned) or (
            fact["state"] != "CALENDAR_UNKNOWN"
            and (fact["state"] != "TRADING" or fact["open"] != opening)
        ):
            raise ValueError("forward receipt conflicts with the evening calendar")
    action_day = following or planned
    symbols = paper_followup_identities(root, record, recorded, with_industry=True)
    provider = NseBhavcopyProvider(storage_root=root)
    raw = paper_followup_archive(
        provider, day, evidence["close"], recorded, record["sources"]["bhavcopy_sha256"]
    )
    rows, closes, industries = [], {}, {}
    # A declared action can veto readiness. Absence of received notices is not
    # promoted to authoritative proof of no event.
    notices = (
        paper_followup_action_notices(root, action_day, action_day, current)
        if action_day
        else ()
    )
    for slot, (name, (isin, industry)) in enumerate(symbols.items(), 1):
        state, quote = paper_followup_quote(raw, name, isin)
        observed = paper_action_observations(root, isin, action_day, current)
        reasons = []
        signal_state = "QUALIFIED" if quote is not None else "INSUFFICIENT_EVIDENCE"
        if quote is None:
            reasons.append(state)
        else:
            industries[name], closes[name] = industry, float(quote.close)
        if next_calendar is None or next_calendar["state"] != "TRADING":
            reasons.append("NEXT_SESSION_CALENDAR_UNVERIFIED")
        if (following or forward is not None) and (
            observed["matching_snapshots"]
            or any(
                ticker == name or code == isin
                for _, terms in notices
                for _, ticker, code in terms
            )
        ):
            reasons.append("KNOWN_ACTION_ON_NEXT_SESSION")
        if next_calendar and next_calendar["state"] == "TRADING":
            if recorded >= next_calendar["open"]:
                reasons.append("LATE_WATCHLIST")
            elif current >= next_calendar["open"]:
                reasons.append("NEXT_OPEN_HAS_PASSED")
        entry = (
            "BLOCKED"
            if any(
                reason
                in {
                    "LATE_WATCHLIST",
                    "KNOWN_ACTION_ON_NEXT_SESSION",
                    "NEXT_OPEN_HAS_PASSED",
                }
                for reason in reasons
            )
            else "INSUFFICIENT_EVIDENCE"
            if reasons
            else "QUALIFIED"
        )
        rows.append(
            {
                "symbol": name,
                "isin": isin,
                "rank": slot,
                "industry": industry,
                "signal": signal_state,
                "upstox_action_evidence": observed,
                "next_open_entry": entry,
                "reasons": reasons,
                "maximum_modeled_open_inr": str(quote.close * Decimal("1.03"))
                if quote
                else None,
            }
        )
    state = {
        "status": "NO_VERIFIED_INCEPTION",
        "holdings": None,
        "sleeve_cash_inr": None,
    }
    if seed is not None:
        inception_day = date.fromisoformat(seed["close_session"])
        inception_index, _ = paper_absolute_phase(
            schedule, inception_day, anchor, first_index
        )
        trading_indices = [(anchor, first_index)] + [
            (date.fromisoformat(item["session"]), i)
            for item in continuity
            if (i := item["absolute_index"]) is not None
        ]
        reviews = [
            (reviewed, i)
            for reviewed, i in trading_indices
            if inception_index <= i < index and i % 20 in rotation.PHASES
        ]
        state = {
            "status": "VERIFIED_FRESH_INCEPTION_CASH",
            "holdings": seed["holdings"],
            "sleeve_cash_inr": seed["sleeve_cash_inr"],
        }
        if reviews:
            try:
                completed = paper_completed_cash_reviews(
                    root, directory, schedule, seed, day, reviews, current
                )
            except (KeyError, OSError, TypeError, ValueError) as error:
                state = {
                    "status": "PAPER_STATE_CHECKPOINT_REQUIRED",
                    "holdings": None,
                    "sleeve_cash_inr": None,
                    "checkpoint_reason": str(error),
                }
            else:
                state.update(
                    status="VERIFIED_NO_ORDER_CASH_CARRY",
                    rebalance_confirmations=completed,
                    fees_inr=0,
                    pending_orders=0,
                )
    projection = None
    if phase not in rotation.PHASES:
        review = "NO_SCHEDULED_REBALANCE"
    elif day != today:
        review = "EARLIER_REVIEW_NO_RETROACTIVE_PLAN"
    elif state["sleeve_cash_inr"] is None:
        review = "REVIEW_DUE_CAPACITY_UNVERIFIED"
    elif next_calendar is None or next_calendar["state"] != "TRADING":
        review = "REVIEW_DUE_NEXT_SESSION_UNVERIFIED"
    elif forward is not None:
        review = "FORWARD_HANDOFF_READ_ONLY"
    elif len(closes) != len(rows):
        review = "REVIEW_DUE_PRICE_EVIDENCE_INCOMPLETE"
    else:
        review = "SIMULATED_REBALANCE_PREVIEW"
        projection = paper_sleeve_preview(
            [row["symbol"] for row in rows if row["next_open_entry"] == "QUALIFIED"],
            industries,
            closes,
            {},
            state["sleeve_cash_inr"][str(phase)],
            record["policy_exposure"]["target_pct"],
        )
    result = {
        "schema": "rank-first-paper-daily-entry@v1",
        "recorded_at": current.isoformat(),
        "session": str(day),
        "watchlist_digest": record["digest"],
        "inception_digest": record.get("inception_digest"),
        "profile": record["profile"],
        "universe": "NIFTY_500",
        "entry_assessment_frequency": "EVERY_VERIFIED_CLOSE",
        "next_session": str(following) if following else None,
        "absolute_session_index": index,
        "review_phase": phase,
        "review_due": phase in rotation.PHASES,
        "review_status": review,
        "calendar_continuity": continuity,
        "signal_candidates": rows,
        "portfolio_capacity": state,
        "scheduled_sleeve_preview": projection,
        "daily_reservation_state": "NO_ACCOUNT_RESERVATION",
        **(
            {
                "forward_calendar_receipt_digest": forward["digest"],
                "planned_next_session": str(planned),
                "planned_next_open": forward["evidence"]["scheduled_open"],
            }
            if forward is not None
            else {}
        ),
    }
    return {**result, "digest": paper_digest(result)}


def read_paper_entry_assessment(path, *, available_by=None):
    if path.is_symlink() or path.stat().st_size > 200_000:
        raise ValueError("unsafe retained daily entry assessment")
    raw = json.loads(path.read_bytes())
    if "decision" in raw:
        receipt = paper_record_envelope(path)
        report = receipt["decision"]
        sealed = datetime.fromisoformat(receipt["recorded_at"])
        assessed = datetime.fromisoformat(report["recorded_at"])
        if (
            sealed.utcoffset() is None
            or assessed.utcoffset() is None
            or sealed < assessed
        ):
            raise ValueError("invalid evening receipt chronology")
        if available_by is not None and sealed > available_by:
            raise ValueError("late evening receipt")
        if report.get("forward_calendar_receipt_digest"):
            local = timezone(timedelta(hours=5, minutes=30))
            if any(
                stamp.utcoffset() != timedelta()
                or stamp.astimezone(local).date()
                != date.fromisoformat(report["session"])
                for stamp in (assessed, sealed)
            ):
                raise ValueError(
                    "forward assessment was not sealed on the evening decision date"
                )
    else:
        report = raw
        if date.fromisoformat(report["session"]) > date(2026, 12, 16):
            raise ValueError("missing evening receipt")
    payload = {key: value for key, value in report.items() if key != "digest"}
    if report.get("schema") != "rank-first-paper-daily-entry@v1" or report.get(
        "digest"
    ) != paper_digest(payload):
        raise ValueError("invalid sealed daily entry assessment")
    return report


def verify_entry_shortlist(report, watch):
    """Require the original ordered names even when the companion was re-sealed."""
    candidates = report.get("signal_candidates")
    names = watch["shortlist"]
    if (
        report.get("universe") != watch["universe"]
        or report.get("profile") != watch["profile"]
        or report.get("inception_digest") != watch.get("inception_digest")
        or not isinstance(candidates, list)
        or len(candidates) != len(names)
        or any(
            not isinstance(row, dict)
            or row.get("symbol") != symbol
            or type(row.get("rank")) is not int
            or row["rank"] != rank
            for rank, (row, symbol) in enumerate(zip(candidates, names, strict=True), 1)
        )
    ):
        raise ValueError("daily assessment differs from the sealed evening shortlist")


def retain_current_paper_entry_assessment(root, directory, day, *, with_forward=False):
    local = timezone(timedelta(hours=5, minutes=30))
    if day <= date(2026, 12, 16) or day != datetime.now(local).date():
        return None
    target = directory / f"paper-rank-first-entry-{day}.json"
    forward_path = directory / f"paper-rank-first-forward-calendar-{day}.json"
    watch_path = directory / f"paper-rank-first-{day}.json"
    if target.exists() or target.is_symlink():
        report = read_paper_entry_assessment(target)
        decision = read_paper_replay(watch_path)
        verify_entry_shortlist(report, decision)
        if report["watchlist_digest"] != decision["digest"] or report["session"] != str(
            day
        ):
            raise ValueError(
                "daily entry assessment differs from the existing sealed watchlist"
            )
        if with_forward and not report.get("forward_calendar_receipt_digest"):
            raise ValueError("existing immutable assessment has no forward receipt")
        if report.get("forward_calendar_receipt_digest"):
            forward = read_paper_forward_receipt(forward_path)
            if forward["digest"] != report["forward_calendar_receipt_digest"]:
                raise ValueError("existing assessment forward receipt digest differs")
            validate_paper_forward_receipt(
                forward,
                decision,
                paper_record_envelope(watch_path),
                available_by=datetime.fromisoformat(report["recorded_at"]),
            )
        return report
    forward = None
    if with_forward:
        watch = read_paper_replay(watch_path)
        header = paper_record_envelope(watch_path)
        forward = retain_paper_forward_receipt(root, directory, day, watch, header)
    elif forward_path.exists() or forward_path.is_symlink():
        raise ValueError(
            "unfinished forward handoff requires the forward evening command"
        )
    report = paper_daily_entry_assessment(root, day, forward=forward)
    retain_immutable_paper_record(target, report, read_paper_entry_assessment)
    return report


def paper_entry_summary(  # noqa: C901 - preserve separate calendar, action and allocation gates
    report, vetoes=(), *, late_projection=False, forward_check=None
):
    """Read-only projection. A veto never funds a substitute or changes the original."""
    capacity = report["portfolio_capacity"]
    cash = capacity["sleeve_cash_inr"]
    verified = (
        capacity["status"]
        in {
            "VERIFIED_FRESH_INCEPTION_CASH",
            "VERIFIED_NO_ORDER_CASH_CARRY",
        }
        and cash is not None
    )
    confirmed = forward_check is not None
    if confirmed and (
        forward_check["status"] != "CONFIRMED_PREOPEN"
        or not report.get("planned_next_session")
        or forward_check["confirmed_session"] != report["planned_next_session"]
        or forward_check["confirmed_open"] != report["planned_next_open"]
        or forward_check["planned_receipt_digest"]
        != report["forward_calendar_receipt_digest"]
    ):
        raise ValueError("morning summary differs from the original planned opening")
    preview = report["scheduled_sleeve_preview"] or {}
    plan = {row["symbol"]: row for row in preview.get("additions", [])}
    rows = []
    for item in report["signal_candidates"]:
        name = item["symbol"]
        reasons = [
            reason
            for reason in item["reasons"]
            if not confirmed or reason != "NEXT_SESSION_CALENDAR_UNVERIFIED"
        ]
        if late_projection and "NEXT_OPEN_HAS_PASSED" not in reasons:
            reasons.append("NEXT_OPEN_HAS_PASSED")
        if name in vetoes:
            reasons.append("MORNING_ACTION_VETO")
        if forward_check is not None:
            gate = forward_check["candidate_confirmation"][name]
            if gate == "ACTION_COVERAGE_UNVERIFIED":
                reasons.append(gate)
        if (
            not confirmed
            and not report["next_session"]
            and "NEXT_SESSION_CALENDAR_UNVERIFIED" not in reasons
        ):
            reasons.append("NEXT_SESSION_CALENDAR_UNVERIFIED")
        if not verified:
            reasons.append("UNVERIFIED_CAPACITY")
        if report["review_status"] != "SIMULATED_REBALANCE_PREVIEW":
            if (
                confirmed
                and report["review_status"] == "REVIEW_DUE_NEXT_SESSION_UNVERIFIED"
            ):
                reasons.append("NO_SEALED_EVENING_ALLOCATION")
            else:
                reasons.append(report["review_status"])
        if item["signal"] != "QUALIFIED" or item["next_open_entry"] != "QUALIFIED":
            reasons.append("ENTRY_NOT_QUALIFIED")
        if not reasons and name not in plan:
            reasons.append("NO_MODELED_ALLOCATION")
        addition = None if reasons else plan[name]
        rows.append(
            {
                "rank": item["rank"],
                "symbol": name,
                "signal": item["signal"],
                "next_open_entry": item["next_open_entry"],
                "evening_reasons": list(item["reasons"]),
                "status": "PREVIEW_ONLY" if addition else "NO_PAPER_ENTRY",
                "hypothetical_shares": addition["shares"] if addition else None,
                "preview_cost_limit_inr": addition["maximum_reserved_inr"]
                if addition
                else None,
                "reasons": reasons,
            }
        )
    return {
        "research_only": True,
        "assessment_digest": report["digest"],
        "late_projection": late_projection,
        "session": report["session"],
        "evening_next_session": report["next_session"],
        **(
            {
                "planned_next_session": report["planned_next_session"],
                "calendar_confirmation": forward_check or {"status": "PLANNED_ONLY"},
            }
            if "planned_next_session" in report
            else {}
        ),
        "review_status": report["review_status"],
        "cash_before_inr": sum(cash.values()) if verified else None,
        "reservation_state": report["daily_reservation_state"],
        "ranked": len(rows),
        "qualified_signals": sum(row["signal"] == "QUALIFIED" for row in rows),
        "blocked_reason_counts": dict(
            Counter(reason for row in rows for reason in sorted(set(row["reasons"])))
        ),
        "preview_count": sum(row["status"] == "PREVIEW_ONLY" for row in rows),
        "candidates": rows,
    }


def verify_paper_calendar_amendments(  # noqa: C901 - inspect date-scoped retained revisions
    root, target, opening, observed, cutoff
):
    """Reject dated amendments, including unresolved releases excluded by the general reader."""
    from swing_trading_ai_assistant.market_data.schedule_evidence import (  # noqa: PLC0415
        MAX_SCHEDULE_BYTES,
        parse_canonical_schedule_bytes,
    )

    label = str(target)
    month = label[:7]
    directory = root / "calendar-schedules" / "sha256"
    if directory.is_symlink() or directory.parent.is_symlink():
        raise ValueError("unsafe pre-open calendar store")
    for path in directory.glob("*.json"):
        if path.is_symlink() or not re.fullmatch(r"[0-9a-f]{64}", path.stem):
            continue
        if path.stat().st_size > MAX_SCHEDULE_BYTES:
            continue
        raw = path.read_bytes()
        if month.encode() not in raw:
            continue
        data = json.loads(raw)
        if (
            not isinstance(data, dict)
            or data.get("source") != "nse-upstox-composed-calendar"
            or not re.fullmatch(
                r"composed-calendar@v1=[0-9a-f]{64}", str(data.get("source_release"))
            )
            or not str(data.get("covered_from")) <= label <= str(data.get("covered_to"))
        ):
            continue
        known = datetime.fromisoformat(data["as_of"].replace("Z", "+00:00"))
        if not observed <= known <= cutoff:
            continue
        if hashlib.sha256(raw).hexdigest() != path.stem:
            raise ValueError("invalid retained amendment digest")
        schedule = parse_canonical_schedule_bytes(raw)
        if any(closure.trade_date == target for closure in schedule.closures):
            raise ValueError(
                "pre-open calendar amendment closed or disputed the planned date"
            )
        session = next(
            (item for item in schedule.sessions if item.trade_date == target), None
        )
        if session is None or session.open_at != opening or session.kind != "REGULAR":
            raise ValueError("pre-open calendar amendment changed the planned opening")


def confirm_paper_forward_calendar(
    root, directory, report, watch, watch_header, following, preopen, cutoff
):
    digest = report.get("forward_calendar_receipt_digest")
    path = directory / f"paper-rank-first-forward-calendar-{watch['session']}.json"
    if digest is None:
        if (
            "planned_next_session" in report
            or "planned_next_open" in report
            or path.exists()
            or path.is_symlink()
        ):
            raise ValueError("unbound forward calendar plan")
        return None
    assessment_at = datetime.fromisoformat(report["recorded_at"])
    receipt = read_paper_forward_receipt(path, available_by=assessment_at)
    target, opening, observed = validate_paper_forward_receipt(
        receipt, watch, watch_header, available_by=assessment_at
    )
    matched = paper_followup_calendar(root, preopen, target, cutoff)
    watch_at = datetime.fromisoformat(watch_header["recorded_at"])
    prior_close = paper_followup_calendar(
        root, preopen, date.fromisoformat(watch["session"]), watch_at
    )
    local = timezone(timedelta(hours=5, minutes=30))
    if (
        receipt["digest"] != digest
        or target != following
        or report.get("planned_next_session") != str(target)
        or report.get("planned_next_open") != opening.isoformat()
        or assessment_at > cutoff
        or cutoff >= opening
        or matched["state"] != "TRADING"
        or matched["open"] != opening
        or prior_close["state"] != "TRADING"
        or prior_close["close"] > watch_at
        or not any(
            stamp.astimezone(local).date() == target and release in matched["digests"]
            for stamp, release, _, _, _ in preopen
        )
        or report["scheduled_sleeve_preview"] is not None
    ):
        raise ValueError(
            "planned calendar lacks matching same-day pre-open confirmation"
        )
    verify_paper_calendar_amendments(root, target, opening, observed, cutoff)
    return {
        "status": "CONFIRMED_PREOPEN",
        "planned_receipt_digest": digest,
        "confirmed_session": str(target),
        "confirmed_open": opening.isoformat(),
        "confirming_schedule_digests": matched["digests"],
    }


def paper_daily_entry_morning(root, for_day, retained, *, now=None, schedules=None):
    directory = root / "paper-observations-v1" / "rank-first"
    now = datetime.now(UTC) if now is None else now
    if schedules is None:
        schedules = verified_paper_schedules(root)
    calendar = tuple(row for row in schedules if row[0] <= now)
    day, following = paper_calendar_pair(root, for_day, morning=True, calendar=calendar)
    watch = paper_morning(directory, day, following)["decision"]
    open_at = paper_followup_calendar(root, calendar, following, now).get("open")
    if open_at is None:
        raise ValueError("missing pre-open calendar")
    cutoff = min(now, open_at - timedelta(microseconds=1))
    report = read_paper_entry_assessment(retained, available_by=cutoff)
    verify_entry_shortlist(report, watch)
    stamp = datetime.fromisoformat(report["recorded_at"])
    close_receipt = paper_record_envelope(directory / f"paper-rank-first-{day}.json")
    watch_stamp = datetime.fromisoformat(close_receipt["recorded_at"])
    if (
        report["watchlist_digest"] != watch["digest"]
        or report["inception_digest"] != watch.get("inception_digest")
        or report["profile"] != watch["profile"]
        or report["session"] != str(day)
        or report["next_session"] not in {None, str(following)}
        or close_receipt["decision"] != watch
        or stamp.utcoffset() is None
        or watch_stamp.utcoffset() is None
        or not watch_stamp <= stamp < open_at
    ):
        raise ValueError(
            "morning requires the original timely, sealed evening entry assessment"
        )
    identities = paper_followup_identities(root, watch, watch_stamp)
    if any(
        item.get("isin") != identities[item["symbol"]]
        for item in report["signal_candidates"]
    ):
        raise ValueError("security identity differs from the sealed evening shortlist")
    preopen = tuple(row for row in calendar if row[0] <= cutoff)
    if (
        stamp > cutoff
        or paper_followup_calendar(root, preopen, following, cutoff).get("open")
        != open_at
        or paper_calendar_pair(root, for_day, morning=True, calendar=preopen)
        != (day, following)
    ):
        raise ValueError("morning requires matching pre-open calendar and assessment")
    forward = confirm_paper_forward_calendar(
        root, directory, report, watch, close_receipt, following, preopen, cutoff
    )
    checks = {
        item["symbol"]: paper_action_observations(root, item["isin"], following, cutoff)
        for item in report.get("signal_candidates", [])
    }
    notices = paper_followup_action_notices(root, following, following, cutoff)
    exchange_matches = {
        item["symbol"]: [
            digest
            for digest, terms in notices
            if any(
                ticker == item["symbol"] or code == item["isin"]
                for _, ticker, code in terms
            )
        ]
        for item in report["signal_candidates"]
    }
    result = {
        "status": "REUSED_SEALED_ENTRY_ASSESSMENT",
        "for_session": str(following),
        "action_check_cutoff": cutoff.isoformat(),
        "upstox_action_evidence": checks,
        "nse_action_matches": exchange_matches,
        "action_vetoes": [
            name
            for name, evidence in checks.items()
            if evidence["matching_snapshots"] or exchange_matches[name]
        ],
        "confirmed_next_open": open_at.isoformat(),
        "decision": watch,
        "assessment": report,
    }
    if forward is not None:
        forward["candidate_confirmation"] = {
            item["symbol"]: (
                "ACTION_VETO"
                if item["symbol"] in result["action_vetoes"]
                or "KNOWN_ACTION_ON_NEXT_SESSION" in item["reasons"]
                else "ACTION_COVERAGE_UNVERIFIED"
                if not checks[item["symbol"]]["coverage_proven"]
                else "SIGNAL_REUSED"
            )
            for item in report["signal_candidates"]
        }
        result["action_vetoes"] = [
            name
            for name, state in forward["candidate_confirmation"].items()
            if state == "ACTION_VETO"
        ]
        result["calendar_confirmation"] = forward
    result["paper_summary"] = paper_entry_summary(
        report,
        result["action_vetoes"],
        late_projection=now >= open_at,
        forward_check=forward,
    )
    return result


PAPER_DAILY_PROFILE = PAPER_PROFILE + "-daily"
PAPER_DAILY_FIRST_CLOSE = date(2026, 12, 18)


def paper_daily_directory(root, *, create=False):
    parent = root / "paper-observations-v1"
    directory = parent / "rank-first-daily"
    for path in (parent, directory):
        if path.is_symlink():
            raise ValueError("unsafe isolated daily paper directory")
        if create:
            path.mkdir(exist_ok=True)
        if path.exists() and (not path.is_dir() or path.stat().st_uid != os.geteuid()):
            raise ValueError("unsafe isolated daily paper directory")
    return directory


def paper_daily_ranked_directory(root, *, create=False):
    directory = paper_daily_directory(root, create=create) / "ranked-watchlists"
    if directory.is_symlink():
        raise ValueError("unsafe daily ranking directory")
    if create:
        directory.mkdir(mode=0o700, exist_ok=True)
    if directory.exists() and (
        not directory.is_dir() or directory.stat().st_uid != os.geteuid()
    ):
        raise ValueError("unsafe daily ranking directory")
    return directory


def verify_paper_ranked_pool(watch, roster):
    pool = watch["ranked_pool"]
    if not isinstance(pool, list) or len(pool) > len(roster):
        raise ValueError("invalid daily ranked pool")
    order, keys = {}, []
    for rank, row in enumerate(pool, 1):
        name, score = row["symbol"], row["score"]
        if (
            type(row["rank"]) is not int
            or row["rank"] != rank
            or name in order
            or roster.get(name) != (row["isin"], row["industry"])
            or type(score) not in {int, float}
            or not isfinite(score)
        ):
            raise ValueError("invalid or unbound daily ranked pool row")
        order[name] = row["industry"]
        keys.append((-score, name))
    if (
        any(left > right for left, right in pairwise(keys))
        or rotation.choose(order, order) != watch["shortlist"]
    ):
        raise ValueError(
            "daily ranked pool order or shortlist differs from sealed rules"
        )


def paper_ranked_report(watch, header):
    return {
        "profile": PAPER_DAILY_PROFILE,
        "universe": "NIFTY_500",
        "session": watch["session"],
        "ranked_pool": watch["ranked_pool"],
        "ranked_pool_count": len(watch["ranked_pool"]),
        "shortlist": watch["shortlist"],
        "watchlist_digest": watch["digest"],
        "watchlist_receipt_digest": header["receipt_digest"],
    }


def seal_paper_daily_row(kind, day, now, **values):
    row = {
        "schema": f"rank-first-daily-paper-{kind}@v1",
        "profile": PAPER_DAILY_PROFILE,
        "universe": "NIFTY_500",
        "session": str(day),
        "recorded_at": now.isoformat(),
        "research_only": True,
        **values,
    }
    return {**row, "digest": paper_digest(row)}


def read_paper_daily_row(path, kind, available_by):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 128_000:
        raise ValueError(f"missing or unsafe daily paper {kind}")
    envelope = paper_record_envelope(path)
    row = envelope["decision"]
    assembled = datetime.fromisoformat(row["recorded_at"])
    retained = datetime.fromisoformat(envelope["recorded_at"])
    local = timezone(timedelta(hours=5, minutes=30))
    if (
        row["schema"] != f"rank-first-daily-paper-{kind}@v1"
        or row["profile"] != PAPER_DAILY_PROFILE
        or row["universe"] != "NIFTY_500"
        or row["research_only"] is not True
        or row["digest"]
        != paper_digest({k: v for k, v in row.items() if k != "digest"})
        or assembled.utcoffset() is None
        or retained.utcoffset() is None
        or not assembled <= retained <= available_by
        or retained.astimezone(local).date()
        != date.fromisoformat(
            row["for_session"] if kind == "morning" else row["session"]
        )
    ):
        raise ValueError(f"invalid or late daily paper {kind}")
    return row


def paper_daily_source(root, day, calendar, cutoff, *, ranked_source=False):
    directory = (
        paper_daily_ranked_directory(root)
        if ranked_source
        else root / "paper-observations-v1" / "rank-first"
    )
    path = directory / f"paper-rank-first-{day}.json"
    watch = read_paper_replay(path)
    header = paper_record_envelope(path)
    stamp = datetime.fromisoformat(header["recorded_at"])
    local = timezone(timedelta(hours=5, minutes=30))
    if (
        watch["session"] != str(day)
        or watch["status"] != "WATCHLIST_ONLY"
        or watch["profile"] != PAPER_PROFILE
        or header["decision"] != watch
        or stamp.utcoffset() is None
        or stamp.astimezone(local).date() != day
        or stamp > cutoff
    ):
        raise ValueError(
            "daily paper requires the original timely native Rank-First watchlist"
        )
    verify_paper_inception_link(directory, watch)
    breadth = watch["sources"]["breadth_pct"]
    if not 0 <= breadth <= 100 or watch["policy_exposure"]["target_pct"] != (
        50 if breadth < 50 else 100
    ):
        raise ValueError("sealed watchlist differs from native Rank-First exposure")
    if ranked_source:
        if "ranked_pool" not in watch or watch["inception_digest"] is not None:
            raise ValueError("daily reporting requires its own sealed full ranked pool")
        paper_followup_identities(root, watch, stamp)
    _, roster_digest, _ = paper_member_evidence(root, day)
    if roster_digest != watch["sources"]["member_source_sha256"]:
        raise ValueError(
            "daily paper watchlist roster differs from the retained Nifty 500 scan"
        )
    closed = paper_followup_calendar(root, calendar, day, stamp)
    if closed["state"] != "TRADING" or closed["close"] > stamp:
        raise ValueError("daily paper requires a verified completed close")
    if ranked_source:
        if stamp < paper_price_ready_at(day, closed["close"]):
            raise ValueError(
                "sealed daily ranking predates the verified closing auction"
            )
        archive = paper_followup_archive(
            NseBhavcopyProvider(storage_root=root),
            day,
            closed["close"],
            stamp,
            watch["sources"]["bhavcopy_sha256"],
        )
        if archive["state"] != "PRICE_VERIFIED":
            raise ValueError(
                "sealed daily ranking requires its verified closing archive"
            )
    return directory, watch, header, stamp, closed


def paper_daily_action_states(root, identities, following, cutoff):
    states = dict.fromkeys(identities, "NEXT_SESSION_CALENDAR_UNVERIFIED")
    if following is None:
        return states
    if cutoff.utcoffset() is None:
        raise ValueError("invalid paper action cutoff")
    coverage = False
    try:
        paper_forward_actions(root, following, before=cutoff)
    except (OSError, ValueError, KeyError, TypeError):
        pass
    else:
        coverage = True
    notices = paper_followup_action_notices(root, following, following, cutoff)
    for name, isin in identities.items():
        # The retained Upstox reader accepts INE only. Preserve NSE vetoes
        # for secondary securities without interpreting absence as clearance.
        secondary = bool(re.fullmatch(r"IN9[A-Z0-9]{9}", isin))
        matches = (
            ()
            if secondary
            else paper_action_observations(root, isin, following, cutoff)[
                "matching_snapshots"
            ]
        )
        veto = matches or any(
            ticker == name or code == isin
            for _, terms in notices
            for _, ticker, code in terms
        )
        states[name] = (
            "KNOWN_ACTION_ON_NEXT_SESSION"
            if veto
            else "ACTION_COVERAGE_VERIFIED"
            if coverage and not secondary
            else "ACTION_COVERAGE_UNVERIFIED"
        )
    return states


def paper_daily_candidate_plan(watch, symbols, archive, cash, action_states):
    rows, closes, industries = [], {}, {}
    for rank, name in enumerate(watch["shortlist"], 1):
        isin, industry = symbols[name]
        price_state, quote = paper_followup_quote(archive, name, isin)
        if quote is not None:
            closes[name], industries[name] = float(quote.close), industry
        rows.append(
            {
                "rank": rank,
                "symbol": name,
                "isin": isin,
                "signal": "QUALIFIED" if quote is not None else "INSUFFICIENT_EVIDENCE",
                "reason": price_state if quote is None else action_states[name],
            }
        )
    # Keep the sealed slot weights and rank priority. Rejected slots get no replacement.
    eligible = [
        row["symbol"] for row in rows if row["reason"] == "ACTION_COVERAGE_VERIFIED"
    ]
    preview = paper_sleeve_preview(
        eligible, industries, closes, {}, cash, watch["policy_exposure"]["target_pct"]
    )
    proposed = {row["symbol"]: row for row in preview["additions"]}
    for row in rows:
        name = row["symbol"]
        row["paper_limit_preview"] = proposed.get(name)
        if name in proposed:
            row.update(
                status="CONDITIONAL_LIMIT_PREVIEW",
                reason="PREOPEN_CONFIRMATION_REQUIRED",
            )
        elif name in eligible:
            row.update(
                status="BLOCKED", reason="INSUFFICIENT_CASH_OR_WHOLE_SHARE_BUDGET"
            )
        else:
            row["status"] = (
                "BLOCKED"
                if row["reason"] == "KNOWN_ACTION_ON_NEXT_SESSION"
                else "INSUFFICIENT_EVIDENCE"
            )
    return rows, preview["cash_reserved_inr"]


def paper_daily_phase(calendar, day, inception):
    anchor = date.fromisoformat(inception["session"])
    index, continuity = paper_absolute_phase(calendar, day, anchor, 0)
    sessions = [anchor] + [
        date.fromisoformat(row["session"])
        for row in continuity
        if row["classification"] == "TRADING"
    ]
    return index, daily_rank_first_schedule(sessions)[day], sessions


def paper_daily_cash_state(root, directory, inception, day, calendar, current):
    calendar = tuple(row for row in calendar if row[0] <= current)
    index, phase, sessions = paper_daily_phase(calendar, day, inception)
    if (
        inception["sleeve_cash_inr"]
        != dict.fromkeys(map(str, rotation.PHASES), 250_000)
        or inception["holdings"]
        or inception["pending_orders"]
        or inception["fees_inr"]
    ):
        raise ValueError(
            "PAPER_STATE_CHECKPOINT_REQUIRED: unsupported daily inception custody"
        )
    confirmations = []
    for prior, following in pairwise(sessions):
        evening_path = directory / f"evening-{prior}.json"
        morning_path = directory / f"morning-{following}.json"
        try:
            morning = read_paper_daily_row(morning_path, "morning", current)
            opening = datetime.fromisoformat(morning["confirmed_next_open"])
            confirmed = datetime.fromisoformat(morning["recorded_at"])
            evening = read_paper_daily_row(evening_path, "evening", confirmed)
            morning_header = paper_record_envelope(morning_path)
            stored = datetime.fromisoformat(morning_header["recorded_at"])
            seed_header = paper_record_envelope(directory / "inception.json")
            final = paper_followup_calendar(root, calendar, following, current)
            if (
                morning["status"] != "CONFIRMED_NO_PAPER_ORDERS"
                or morning["inception_digest"] != inception["digest"]
                or evening["inception_digest"] != inception["digest"]
                or morning["inception_receipt_digest"] != seed_header["receipt_digest"]
                or evening["inception_receipt_digest"] != seed_header["receipt_digest"]
                or morning_header["decision"] != morning
                or morning["evening_digest"] != evening["digest"]
                or morning["session"] != str(prior)
                or morning["for_session"] != str(following)
                or evening["session"] != str(prior)
                or evening["session_index"] != len(confirmations)
                or evening["review_phase"] != rotation.PHASES[len(confirmations) % 4]
                or evening["cash_carry_receipts"] != confirmations
                or morning["confirmed_paper_limits"]
                or not stored < opening
                or final["state"] != "TRADING"
                or final["open"] != opening
                or final["close"] > current
            ):
                raise ValueError("incomplete or conflicting no-order carry")
            archive = paper_followup_archive(
                NseBhavcopyProvider(storage_root=root),
                following,
                final["close"],
                current,
            )
            if archive["state"] != "PRICE_VERIFIED" or not archive["archive"].rows:
                raise ValueError("verified completed-session prices unavailable")
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise ValueError(
                f"PAPER_STATE_CHECKPOINT_REQUIRED after {prior}: {error}"
            ) from error
        confirmations.append(morning_header["receipt_digest"])
    return index, phase, confirmations


def paper_daily_planning(root, day, watch, stamp, closed, following, cutoff, cash):
    symbols = paper_followup_identities(root, watch, stamp, with_industry=True)
    archive = paper_followup_archive(
        NseBhavcopyProvider(storage_root=root),
        day,
        closed["close"],
        stamp,
        watch["sources"]["bhavcopy_sha256"],
    )
    if archive["state"] != "PRICE_VERIFIED":
        raise ValueError("daily paper requires the sealed decision-close EQ archive")
    action_states = paper_daily_action_states(
        root, {name: isin for name, (isin, _) in symbols.items()}, following, cutoff
    )
    return paper_daily_candidate_plan(watch, symbols, archive, cash, action_states)


def verify_retained_daily_cash(root, directory, seed, day, calendar, retained):
    at = datetime.fromisoformat(retained["recorded_at"])
    index, phase, continuity = paper_daily_cash_state(
        root, directory, seed, day, calendar, at
    )
    if (index, phase, continuity) != (
        retained["session_index"],
        retained["review_phase"],
        retained["cash_carry_receipts"],
    ) or retained["sleeve_cash_inr"] != seed["sleeve_cash_inr"][str(phase)]:
        raise ValueError(
            "PAPER_STATE_CHECKPOINT_REQUIRED: retained evening cash custody differs"
        )


def paper_daily_evening(root, day, *, initialize=False, now=None, ranked_source=False):
    current = datetime.now(UTC) if now is None else now
    local = timezone(timedelta(hours=5, minutes=30))
    if day < PAPER_DAILY_FIRST_CLOSE or day != current.astimezone(local).date():
        raise ValueError("daily paper can only seal a prospective same-session close")
    root = root.resolve()
    directory = paper_daily_directory(root)
    seed_path = directory / "inception.json"
    target = directory / f"evening-{day}.json"
    calendar = verified_paper_schedules(root)
    source, watch, header, stamp, closed = paper_daily_source(
        root, day, calendar, current, ranked_source=ranked_source
    )
    if target.exists() or target.is_symlink():
        retained = read_paper_daily_row(target, "evening", current)
        seed = read_paper_daily_row(seed_path, "inception", current)
        verify_paper_daily_link(
            retained, seed, paper_record_envelope(seed_path), watch, header
        )
        if ranked_source:
            verify_retained_daily_cash(root, directory, seed, day, calendar, retained)
        return retained
    new = not seed_path.exists() and not seed_path.is_symlink()
    if new and not initialize:
        raise ValueError(
            "NO_VERIFIED_DAILY_INCEPTION: explicit new all-cash account required"
        )
    if (
        new
        and directory.exists()
        and any(item.name != "ranked-watchlists" for item in directory.iterdir())
    ):
        raise ValueError(
            "PAPER_STATE_CHECKPOINT_REQUIRED: daily evidence exists without inception"
        )
    seed = (
        seal_paper_daily_row(
            "inception",
            day,
            current,
            watchlist_digest=watch["digest"],
            watchlist_receipt_digest=header["receipt_digest"],
            sleeve_cash_inr=dict.fromkeys(map(str, rotation.PHASES), 250_000),
            holdings=[],
            pending_orders=[],
            fees_inr=0,
        )
        if new
        else read_paper_daily_row(seed_path, "inception", current)
    )
    index, phase, continuity = paper_daily_cash_state(
        root, directory, seed, day, calendar, current
    )
    forward_fields = {}
    following = None
    path = source / f"paper-rank-first-forward-calendar-{day}.json"
    if path.exists() or path.is_symlink():
        forward = read_paper_forward_receipt(path, available_by=current)
        following, opening, _ = validate_paper_forward_receipt(
            forward, watch, header, available_by=current
        )
        fact = paper_followup_calendar(root, calendar, following, current)
        if current >= opening or (
            fact["state"] != "CALENDAR_UNKNOWN"
            and (fact["state"] != "TRADING" or fact["open"] != opening)
        ):
            raise ValueError(
                "daily paper forward receipt is late or conflicts with calendar"
            )
        forward_fields = {
            "forward_calendar_receipt_digest": forward["digest"],
            "planned_next_session": str(following),
            "planned_next_open": opening.isoformat(),
        }
    cash = seed["sleeve_cash_inr"][str(phase)]
    rows, reserved = paper_daily_planning(
        root, day, watch, stamp, closed, following, current, cash
    )
    midnight = datetime.combine(day + timedelta(days=1), time(), tzinfo=local)
    paper_daily_directory(root, create=True)
    if new:
        retain_immutable_paper_record(
            seed_path,
            seed,
            lambda file: read_paper_daily_row(file, "inception", midnight),
            before=midnight,
        )
    seed_header = paper_record_envelope(seed_path)
    if seed_header["decision"] != seed:
        raise ValueError("daily paper inception changed while sealing evening")
    record = seal_paper_daily_row(
        "evening",
        day,
        current,
        inception_digest=seed["digest"],
        inception_receipt_digest=seed_header["receipt_digest"],
        watchlist_digest=watch["digest"],
        watchlist_receipt_digest=header["receipt_digest"],
        session_index=index,
        review_phase=phase,
        review_due=True,
        cash_carry_receipts=continuity,
        sleeve_cash_inr=cash,
        conditional_reservation_inr=reserved,
        signal_candidates=rows,
        scheduled_sleeve_preview=None,
        observed_purchases=0,
        forecast=None,
        **forward_fields,
    )
    retain_immutable_paper_record(
        target,
        record,
        lambda file: read_paper_daily_row(file, "evening", midnight),
        before=midnight,
    )
    return record


def verify_paper_daily_link(evening, seed, seed_header, watch, header):
    if (
        evening["inception_digest"] != seed["digest"]
        or evening["inception_receipt_digest"] != seed_header["receipt_digest"]
        or seed_header["decision"] != seed
        or evening["watchlist_digest"] != watch["digest"]
        or evening["watchlist_receipt_digest"] != header["receipt_digest"]
        or evening["session"] != watch["session"]
        or [(row["rank"], row["symbol"]) for row in evening["signal_candidates"]]
        != list(enumerate(watch["shortlist"], 1))
        or (
            seed["session"] == evening["session"]
            and (
                seed["watchlist_digest"] != watch["digest"]
                or seed["watchlist_receipt_digest"] != header["receipt_digest"]
            )
        )
    ):
        raise ValueError(
            "daily paper receipt differs from the sealed Nifty 500 ranking"
        )


def watchlist_checks(root, watch, stamp, closed, following, cutoff):
    """Run account-independent checks only. No sizing without portfolio evidence."""
    symbols = paper_followup_identities(root, watch, stamp)
    archive = paper_followup_archive(
        NseBhavcopyProvider(storage_root=root),
        date.fromisoformat(watch["session"]),
        closed["close"],
        stamp,
        watch["sources"]["bhavcopy_sha256"],
    )
    if archive["state"] != "PRICE_VERIFIED":
        raise ValueError("watchlist close unavailable")
    actions = (
        paper_daily_action_states(root, symbols, following, cutoff) if symbols else {}
    )
    rows = []
    for rank, name in enumerate(watch["shortlist"], 1):
        price, quote = paper_followup_quote(archive, name, symbols[name])
        blockers = []
        if price != "PRICE_VERIFIED":
            blockers.append(price)
        if actions[name] != "ACTION_COVERAGE_VERIFIED":
            blockers.append(actions[name])
        blockers.append("PORTFOLIO_NOT_ASSESSED")
        rows.append(
            {
                "rank": rank,
                "symbol": name,
                "isin": symbols[name],
                "price_status": price,
                "decision_close": str(quote.close) if quote is not None else None,
                "action_coverage": actions[name],
                "portfolio_decision": "NOT_ASSESSED",
                "quantity_blockers": blockers,
                "shares": None,
            }
        )
    return {
        "session_checked": str(following) if following else None,
        "rows": rows,
        "portfolio_checked": False,
        "cash_reserved_inr": None,
        "purchase_count": None,
    }


def paper_daily_ranked_evening(root, day, *, initialize=False, with_forward=False):
    root = root.resolve()
    current = datetime.now(UTC)
    local = timezone(timedelta(hours=5, minutes=30))
    if day < PAPER_DAILY_FIRST_CLOSE or day != current.astimezone(local).date():
        raise ValueError(
            "daily paper reporting requires a prospective same-session close"
        )
    directory = paper_daily_ranked_directory(root)
    paper_watchlist(root, day, directory, ranked_source=True)
    calendar = verified_paper_schedules(root)
    _, watch, header, stamp, closed = paper_daily_source(
        root, day, calendar, datetime.now(UTC), ranked_source=True
    )
    account = paper_daily_directory(root)
    seed_path = account / "inception.json"
    assessment = None
    reason = None
    forward_unavailable = None
    path = account / f"evening-{day}.json"
    if initialize or seed_path.exists() or seed_path.is_symlink():
        if with_forward and not (path.exists() or path.is_symlink()):
            forward_path = directory / f"paper-rank-first-forward-calendar-{day}.json"
            if not (forward_path.exists() or forward_path.is_symlink()):
                if day + timedelta(days=1) in _DECEMBER_CM_TRADE_NUMBERS:
                    try:
                        retain_paper_forward_receipt(
                            root, directory, day, watch, header
                        )
                    except (OSError, ValueError) as error:
                        forward_unavailable = str(error)
                else:
                    forward_unavailable = "FORWARD_CALENDAR_NOT_SUPPORTED"
        try:
            assessment = paper_daily_evening(
                root, day, initialize=initialize, ranked_source=True
            )
        except ValueError as error:
            if initialize or not str(error).startswith(
                "PAPER_STATE_CHECKPOINT_REQUIRED"
            ):
                raise
            reason = str(error)
    else:
        if path.exists() or path.is_symlink():
            raise ValueError(
                "PAPER_STATE_CHECKPOINT_REQUIRED: daily inception is missing"
            )
        reason = "NO_VERIFIED_DAILY_INCEPTION"
    return {
        **paper_ranked_report(watch, header),
        "status": "DAILY_PAPER_REVIEW" if assessment is not None else "WATCHLIST_ONLY",
        "next_session": watch["next_session"],
        "custody_blocker": reason,
        "forward_calendar_blocker": forward_unavailable,
        "entry_assessment": assessment,
        "watchlist_checks": watchlist_checks(
            root,
            watch,
            stamp,
            closed,
            date.fromisoformat(watch["next_session"])
            if watch["next_session"]
            else None,
            stamp,
        )
        if assessment is None
        else None,
        "observed_purchases": 0,
        "forecast": None,
    }


def paper_daily_rank_only_morning(
    root, day, following, calendar, current, fact, retain
):
    _, watch, header, stamp, closed = paper_daily_source(
        root, day, calendar, current, ranked_source=True
    )
    if watch["next_session"] not in {None, str(following)}:
        raise ValueError("adjacent session differs from sealed daily watchlist")
    if retain:
        raise ValueError(
            "PAPER_STATE_CHECKPOINT_REQUIRED: no sealed daily evening custody"
        )
    return {
        "status": "WATCHLIST_ONLY",
        "research_only": True,
        "ranking": paper_ranked_report(watch, header),
        "watchlist_checks": watchlist_checks(
            root, watch, stamp, closed, following, current
        ),
        "for_session": str(following),
        "confirmed_next_open": fact["open"].isoformat(),
        "confirming_schedule_digests": fact["digests"],
        "custody_blocker": "NO_SEALED_DAILY_EVENING_CUSTODY",
        "confirmed_paper_limits": [],
        "observed_purchases": 0,
        "forecast": None,
    }


def paper_daily_morning(
    root,
    following,
    *,
    now=None,
    retain=False,
    ranked_source=False,
    no_orders_only=False,
):
    current = datetime.now(UTC) if now is None else now
    local = timezone(timedelta(hours=5, minutes=30))
    root = root.resolve()
    directory = paper_daily_directory(root)
    calendar = tuple(row for row in verified_paper_schedules(root) if row[0] <= current)
    day, _ = paper_calendar_pair(root, following, morning=True, calendar=calendar)
    fact = paper_followup_calendar(root, calendar, following, current)
    opening = fact.get("open")
    if (
        current.astimezone(local).date() != following
        or fact["state"] != "TRADING"
        or not current < opening
        or not any(
            stamp.astimezone(local).date() == following and digest in fact["digests"]
            for stamp, digest, _, _, _ in calendar
        )
    ):
        raise ValueError(
            "daily paper requires timely same-session pre-open calendar evidence"
        )
    evening_path = directory / f"evening-{day}.json"
    if ranked_source and not evening_path.exists() and not evening_path.is_symlink():
        return paper_daily_rank_only_morning(
            root, day, following, calendar, current, fact, retain
        )
    evening = read_paper_daily_row(evening_path, "evening", current)
    evening_at = datetime.fromisoformat(evening["recorded_at"])
    evening_header = paper_record_envelope(evening_path)
    seed_path = directory / "inception.json"
    seed = read_paper_daily_row(
        seed_path, "inception", datetime.fromisoformat(evening_header["recorded_at"])
    )
    seed_header = paper_record_envelope(seed_path)
    source, watch, header, stamp, closed = paper_daily_source(
        root, day, calendar, evening_at, ranked_source=ranked_source
    )
    verify_paper_daily_link(evening, seed, seed_header, watch, header)
    index, phase, continuity = paper_daily_cash_state(
        root, directory, seed, day, calendar, evening_at
    )
    cash = seed["sleeve_cash_inr"][str(phase)]
    if (
        evening_header["decision"] != evening
        or datetime.fromisoformat(seed["recorded_at"]) > evening_at
        or index != evening["session_index"]
        or phase != evening["review_phase"]
        or paper_daily_phase(calendar, day, seed)[:2] != (index, phase)
        or continuity != evening["cash_carry_receipts"]
        or evening["sleeve_cash_inr"] != cash
        or evening["review_due"] is not True
        or (watch["next_session"] not in {None, str(following)})
    ):
        raise ValueError(
            "daily paper phase, cash custody or adjacent session differs from evening"
        )
    confirmation = confirm_paper_forward_calendar(
        root, source, evening, watch, header, following, calendar, current
    )
    identities = paper_followup_identities(root, watch, stamp)
    if any(
        row["isin"] != identities[row["symbol"]] for row in evening["signal_candidates"]
    ):
        raise ValueError("daily paper candidate identity differs from sealed ranking")
    rows, reserved = paper_daily_planning(
        root,
        day,
        watch,
        stamp,
        closed,
        following if confirmation is not None else None,
        evening_at,
        cash,
    )
    if (
        rows != evening["signal_candidates"]
        or reserved != evening["conditional_reservation_inr"]
        or evening["observed_purchases"] != 0
        or evening["forecast"] is not None
    ):
        raise ValueError(
            "daily paper conditional previews or reservations differ from the native planner"
        )
    action_states = paper_daily_action_states(root, identities, following, current)
    limits = [
        row["paper_limit_preview"]
        for row in evening["signal_candidates"]
        if confirmation is not None
        and row["paper_limit_preview"] is not None
        and action_states[row["symbol"]] == "ACTION_COVERAGE_VERIFIED"
    ]
    if no_orders_only and limits:
        raise ValueError("no-order confirmation cannot retain conditional paper limits")
    ranking = {"ranking": paper_ranked_report(watch, header)} if ranked_source else {}
    row = seal_paper_daily_row(
        "morning",
        day,
        current,
        for_session=str(following),
        confirmed_next_open=opening.isoformat(),
        calendar_confirmation=confirmation,
        confirming_schedule_digests=fact["digests"],
        showing_sealed_ranking=watch["shortlist"],
        sealed_signal_candidates=evening["signal_candidates"],
        action_states=action_states,
        inception_digest=seed["digest"],
        inception_receipt_digest=seed_header["receipt_digest"],
        evening_digest=evening["digest"],
        watchlist_digest=watch["digest"],
        confirmed_paper_limits=limits,
        observed_purchases=0,
        forecast=None,
        status="CONFIRMED_CONDITIONAL_PAPER_LIMITS"
        if limits
        else "CONFIRMED_NO_PAPER_ORDERS",
        **ranking,
    )
    if retain:
        target = directory / f"morning-{following}.json"
        if target.exists() or target.is_symlink():
            prior = read_paper_daily_row(target, "morning", current)
            if (
                prior["evening_digest"] != row["evening_digest"]
                or prior["confirmed_next_open"] != row["confirmed_next_open"]
                or prior["confirmed_paper_limits"] != row["confirmed_paper_limits"]
            ):
                raise ValueError(
                    "later evidence conflicts with immutable daily morning confirmation"
                )
            return prior
        retain_immutable_paper_record(
            target,
            row,
            lambda file: read_paper_daily_row(file, "morning", current),
            before=opening,
        )
    return row


def paper_daily_historical_diagnostic(root, day):
    current = datetime.now(UTC)
    calendar = verified_paper_schedules(root)
    directory, watch, header, stamp, closed = paper_daily_source(
        root, day, calendar, current
    )
    symbols = paper_followup_identities(root, watch, stamp)
    archive = paper_followup_archive(
        NseBhavcopyProvider(storage_root=root),
        day,
        closed["close"],
        stamp,
        watch["sources"]["bhavcopy_sha256"],
    )
    forward_path = directory / f"paper-rank-first-forward-calendar-{day}.json"
    forward_digest = None
    if forward_path.exists():
        forward = read_paper_forward_receipt(forward_path, available_by=current)
        validate_paper_forward_receipt(forward, watch, header, available_by=current)
        forward_digest = forward["digest"]
    return {
        "status": "HISTORICAL_WATCHLIST_ONLY",
        "session": str(day),
        "profile": PAPER_DAILY_PROFILE,
        "watchlist_receipt_digest": header["receipt_digest"],
        "forward_calendar_receipt_digest": forward_digest,
        "shortlist": [
            {
                "symbol": name,
                "isin": symbols[name],
                "price_state": paper_followup_quote(archive, name, symbols[name])[0],
            }
            for name in watch["shortlist"]
        ],
        "observed_purchases": 0,
        "forecast": None,
        "reason": "NO_RETROACTIVE_DAILY_INCEPTION_OR_PLAN",
    }


def paper_morning_projection(root, destination, day):
    """Require the linked assessment for new dedicated evening watchlists."""
    dedicated = root.resolve() / "paper-observations-v1" / "rank-first"
    observed = datetime.now(UTC)
    schedules = tuple(
        row for row in verified_paper_schedules(root) if row[0] <= observed
    )
    prior, following = paper_calendar_pair(root, day, morning=True, calendar=schedules)
    candidate = destination / f"paper-rank-first-entry-{prior}.json"
    projection = paper_morning(destination, prior, following)
    opening = paper_followup_calendar(root, schedules, following, observed).get("open")
    projection["projection_timing"] = (
        "OPEN_UNVERIFIED"
        if opening is None
        else "HISTORICAL_ONLY"
        if observed >= opening
        else "BEFORE_OPEN"
    )
    if (
        destination.resolve() == dedicated
        and prior > date(2026, 12, 16)
        and projection["decision"]["status"] == "WATCHLIST_ONLY"
        and not candidate.exists()
    ):
        raise ValueError("missing evening assessment for the sealed paper watchlist")
    if destination.resolve() == dedicated and (
        candidate.exists() or candidate.is_symlink()
    ):
        follow = paper_daily_entry_morning(root, day, candidate)
        if follow["decision"] != projection["decision"]:
            raise ValueError("evening decision changed during projection")
        projection["entry_assessment"] = follow["assessment"]
        projection["paper_summary"] = follow["paper_summary"]
        if "calendar_confirmation" in follow:
            projection["calendar_confirmation"] = follow["calendar_confirmation"]
        projection["morning_action_check"] = {
            key: follow[key]
            for key in (
                "action_check_cutoff",
                "upstox_action_evidence",
                "nse_action_matches",
                "action_vetoes",
            )
        }
    return projection


def paper_followup_action_window(snapshots, day, terminal, closed, name, isin, notices):
    matching = []
    for digest, items in notices:
        effective = {
            str(d) for d, ticker, code in items if ticker == name or code == isin
        }
        if effective:
            matching.append({"digest": digest, "effective_sessions": sorted(effective)})
    observed = sorted(
        {
            event.event_digest_sha256
            for _, _, events in snapshots
            for event in events
            if day < event.effective_date <= terminal
        }
    )
    post_close = max(
        (record for record in snapshots if record[0] >= closed),
        default=None,
        key=lambda record: record[:2],
    )
    if observed or matching:
        state = "UNAVAILABLE_ACTION_IN_WINDOW"
    elif post_close:
        state = "UNAVAILABLE_ACTION_COVERAGE_NOT_PROVEN"
    elif snapshots:
        state = "UNAVAILABLE_STALE_ACTION_SNAPSHOT"
    else:
        state = "UNAVAILABLE_ACTION_SNAPSHOT"
    return {
        "state": state,
        **(
            {
                "snapshot_sha256": post_close[1],
                "retrieved_at": post_close[0].isoformat(),
            }
            if post_close
            else {}
        ),
        **({"observed_event_digests": observed} if post_close or observed else {}),
        **({"matching_bounded_notices": matching} if matching else {}),
    }


def paper_next_open_row(name, isin, anchor_evidence, entry_evidence, action):
    anchor_state, anchor = paper_followup_quote(anchor_evidence, name, isin)
    if anchor is None:
        return {"state": f"ANCHOR_{anchor_state}"}
    entry_state, entry = paper_followup_quote(entry_evidence, name, isin)
    if entry is None:
        return {"state": entry_state}
    if action["state"] == "UNAVAILABLE_ACTION_IN_WINDOW":
        return {"state": action["state"], "action_evidence": action}
    row = {
        "state": "OPEN_PRICE_OBSERVED",
        "action_evidence": action,
        "anchor_close": str(anchor.close),
        "official_open": str(entry.open),
    }
    if action["state"] == "UNAVAILABLE_ACTION_COVERAGE_NOT_PROVEN":
        limit = paper_entry_limit(anchor)
        row["provisional_opening_diagnostic"] = {
            "state": "PROVISIONAL_RAW_OPEN_WITHIN_LIMIT"
            if entry.open <= limit
            else "PROVISIONAL_RAW_OPEN_ABOVE_LIMIT",
            "opening_gap_pct": float(100 * (entry.open / anchor.close - 1)),
            "opening_limit": str(limit),
        }
    return row


def paper_measure_watchlist(root, day, prior=None, *, as_of=None):  # noqa: C901 - retained evidence and explicit horizon states
    now = datetime.now(UTC)
    cutoff = now if as_of is None else as_of
    if cutoff.utcoffset() is None or cutoff > now:
        raise ValueError("invalid watchlist evidence cutoff")
    local = timezone(timedelta(hours=5, minutes=30))
    if day > cutoff.astimezone(local).date():
        raise ValueError("watchlist follow-up cannot read a future decision")
    directory = root / "paper-observations-v1" / "rank-first"
    path = directory / f"paper-rank-first-{day}.json"
    decision = read_paper_replay(path)
    if decision["status"] != "WATCHLIST_ONLY" or decision["session"] != str(day):
        raise ValueError(
            "prospective follow-up requires the same-date sealed watchlist"
        )
    verify_paper_inception_link(directory, decision)
    header = paper_record_envelope(path)
    if header["decision"] != decision:
        raise ValueError("sealed watchlist changed during follow-up")
    recorded = datetime.fromisoformat(header["recorded_at"])
    if recorded.utcoffset() is None or recorded > cutoff:
        raise ValueError("invalid watchlist recorded-at time")
    symbols = paper_followup_identities(root, decision, recorded)
    schedules = verified_paper_schedules(root)
    anchor_session = paper_followup_calendar(root, schedules, day, recorded)
    if anchor_session["state"] != "TRADING" or recorded < anchor_session["close"]:
        raise ValueError("watchlist was not retained after a verified decision close")
    future, calendar_facts = {}, {day: anchor_session}
    gap = None
    for offset in range(1, 61):
        date_at = day + timedelta(days=offset)
        if date_at > cutoff.astimezone(local).date():
            break
        info = paper_followup_calendar(root, schedules, date_at, cutoff)
        calendar_facts[date_at] = info
        if info["state"] == "CLOSED":
            continue
        if info["state"] != "TRADING":
            gap = {"session": str(date_at), "state": info["state"]}
            break
        future[date_at] = info
        if len(future) == 20:
            break
    entry_day = next(iter(future), None)
    if entry_day and decision["next_session"] not in {None, str(entry_day)}:
        raise ValueError("verified next open disagrees with the sealed scheduled date")
    provider = NseBhavcopyProvider(storage_root=root)
    prices = {
        day: paper_followup_archive(
            provider,
            day,
            anchor_session["close"],
            recorded,
            decision["sources"]["bhavcopy_sha256"],
        )
    }
    for date_at, timing in future.items():
        prices[date_at] = (
            paper_followup_archive(provider, date_at, timing["close"], cutoff)
            if (cutoff >= timing["close"])
            else {"state": "SESSION_NOT_CLOSED"}
        )

    @cache
    def action_snapshots(isin):
        return paper_action_snapshots_at(root, isin, cutoff)

    @cache
    def retained_notices(terminal):
        return paper_followup_action_notices(root, entry_day, terminal, cutoff)

    next_open = []
    for name, isin in symbols.items():
        if entry_day is None:
            opening = {
                "state": "PENDING_CALENDAR_EVIDENCE" if gap else "PENDING_SESSION"
            }
        elif recorded >= future[entry_day]["open"]:
            opening = {"state": "LATE_DECISION"}
        else:
            action = (
                paper_followup_action_window(
                    action_snapshots(isin),
                    day,
                    entry_day,
                    future[entry_day]["close"],
                    name,
                    isin,
                    retained_notices(entry_day),
                )
                if prices[entry_day]["state"] == "PRICE_VERIFIED"
                else None
            )
            opening = paper_next_open_row(
                name, isin, prices[day], prices[entry_day], action
            )
        next_open.append({"symbol": name, "isin": isin, **opening})

    rows = []
    for horizon in (5, 20):
        window = tuple(future)[:horizon]
        for name, isin in symbols.items():
            row = {
                "symbol": name,
                "isin": isin,
                "horizon": horizon,
                "completed_sessions": sum(future[d]["close"] <= cutoff for d in window),
                "entry_session": str(entry_day) if entry_day else None,
                "terminal_session": str(window[-1]) if len(window) == horizon else None,
            }
            state, anchor = paper_followup_quote(prices[day], name, isin)
            if anchor is None:
                row["state"] = f"ANCHOR_{state}"
            elif entry_day and recorded >= future[entry_day]["open"]:
                row["state"] = "LATE_DECISION"
            elif row["completed_sessions"] < horizon:
                row["state"] = (
                    "PENDING_CALENDAR_EVIDENCE" if gap else "PENDING_SESSIONS"
                )
            else:
                checks = [paper_followup_quote(prices[d], name, isin) for d in window]
                missing = [
                    {"session": str(d), "state": state}
                    for d, (state, bar) in zip(window, checks, strict=True)
                    if bar is None
                ]
                if missing:
                    row.update(state="UNAVAILABLE_PRICE_OR_IDENTITY", missing=missing)
                else:
                    action = paper_followup_action_window(
                        action_snapshots(isin),
                        day,
                        window[-1],
                        future[window[-1]]["close"],
                        name,
                        isin,
                        retained_notices(window[-1]),
                    )
                    row.update(
                        paper_followup_payoff(
                            anchor, checks[0][1], checks[-1][1], action["state"]
                        )
                    )
                    row["action_evidence"] = action
            rows.append(row)
    body = {
        "schema": "rank-first-paper-followup@v1",
        "decision_digest": decision["digest"],
        "inception_digest": decision.get("inception_digest"),
        "profile": decision["profile"],
        "decision_session": str(day),
        "decision_recorded_at": recorded.isoformat(),
        "as_of": cutoff.isoformat(),
        "calendar_gap": gap,
        "price_sources": {
            str(d): {k: v for k, v in item.items() if k != "archive"}
            for d, item in prices.items()
        },
        "calendar_sources": {
            str(d): item["digests"]
            for d, item in calendar_facts.items()
            if "digests" in item
        },
        "calendar_facts": {
            str(d): [
                item["state"],
                *(
                    item[key].isoformat() if item.get(key) else None
                    for key in ("open", "close")
                ),
            ]
            for d, item in calendar_facts.items()
        },
        "next_open": {
            "observation_only": True,
            "session": str(entry_day) if entry_day else None,
            "rows": next_open,
            "counts": dict(Counter(row["state"] for row in next_open)),
            "provisional_counts": dict(
                Counter(
                    row["provisional_opening_diagnostic"]["state"]
                    for row in next_open
                    if "provisional_opening_diagnostic" in row
                )
            ),
        },
        "counts": {
            str(h): dict(Counter(row["state"] for row in rows if row["horizon"] == h))
            for h in (5, 20)
        },
        "provisional_counts": {
            str(h): dict(
                Counter(
                    row["provisional_raw_price_diagnostic"]["state"]
                    for row in rows
                    if row["horizon"] == h and "provisional_raw_price_diagnostic" in row
                )
            )
            for h in (5, 20)
        },
        "rows": rows,
    }
    if prior is not None:
        old = json.loads(prior.read_bytes())
        old_digest = old.pop("digest")
        if (
            old_digest != paper_digest(old)
            or old["schema"] != body["schema"]
            or old["decision_digest"] != body["decision_digest"]
            or old["decision_recorded_at"] != body["decision_recorded_at"]
            or datetime.fromisoformat(old["as_of"]) >= cutoff
        ):
            raise ValueError("previous paper follow-up is invalid or mismatched")
        entries = {(row["symbol"], row["horizon"]): row for row in old["rows"]}
        body["prior_followup_digest"] = old_digest
        old_openings = {
            row["symbol"]: row for row in old.get("next_open", {}).get("rows", ())
        }
        body["next_open_changes"] = [
            {
                "symbol": row["symbol"],
                "prior": old_openings.get(row["symbol"], {}).get("state"),
                "current": row["state"],
            }
            for row in next_open
            if old_openings.get(row["symbol"]) != row
        ]
        body["changes"] = [
            {
                "symbol": row["symbol"],
                "horizon": row["horizon"],
                "prior": entries[row["symbol"], row["horizon"]]["state"],
                "current": row["state"],
            }
            for row in rows
            if entries[row["symbol"], row["horizon"]] != row
        ]
        body["corrected_price_sessions"] = [
            d
            for d, item in body["price_sources"].items()
            if item.get("digest")
            and d in old["price_sources"]
            and old["price_sources"][d].get("digest") not in {None, item["digest"]}
        ]
        body["calendar_evidence_changed"] = [
            d
            for d, item in body["calendar_sources"].items()
            if d in old["calendar_sources"] and old["calendar_sources"][d] != item
        ]
        old_facts = old.get("calendar_facts", {})
        body["corrected_calendar_sessions"] = [
            d
            for d, item in body["calendar_facts"].items()
            if d in old_facts
            and old_facts[d][0] in {"TRADING", "CLOSED"}
            and old_facts[d] != item
        ]
        body["revised_action_evidence"] = [
            {"symbol": row["symbol"], "horizon": row["horizon"]}
            for row in rows
            if entries[row["symbol"], row["horizon"]].get("action_evidence") is not None
            and entries[row["symbol"], row["horizon"]]["action_evidence"]
            != row.get("action_evidence")
        ]
    return {**body, "digest": paper_digest(body)}


PAPER_FORECAST_SOURCE = "nifty500_full_pool_volatility_diagnostic_2026-12-16.json"
PAPER_FORECAST_SOURCE_SHA256 = (
    "a87d65d05185b8e2df6b804efec33044e9524b6a7172a07cba462318125a130e"
)
PAPER_FORECAST_COSTS = (25, 50)
PAPER_FORECAST_SCHEMA = "rank-first-paper-pooled-forecast@v1"


def paper_pooled_forecast_baseline(day):
    source = (study.HERE / PAPER_FORECAST_SOURCE).read_bytes()
    if hashlib.sha256(source).hexdigest() != PAPER_FORECAST_SOURCE_SHA256:
        raise ValueError("paper forecast requires the frozen native shortlist source")
    evidence = json.loads(source)
    states, wins = Counter(), Counter()
    observed_dates = set()
    final_maturity = None
    for review in evidence["reviews"]:
        review_date = date.fromisoformat(review["review"])
        if review_date >= day:
            break
        for slot in review["shortlist_slots"]:
            if slot["arm"] != "raw":
                continue
            if slot["status"] != "observed":
                states[slot["status"]] += 1
                continue
            maturity = date.fromisoformat(slot["outcome_session"])
            if maturity >= day:
                states["not_prior_matured"] += 1
                continue
            gross = slot["gross"]
            if (
                slot["review"] != review["review"]
                or slot["outcome_session"] != review["maturity"]
                or not review_date
                < date.fromisoformat(slot["entry_session"])
                <= maturity
                or not isfinite(gross)
                or gross <= 0
            ):
                raise ValueError(
                    "historical paper forecast label has invalid timing or value"
                )
            states["observed"] += 1
            observed_dates.add(review_date)
            final_maturity = max(final_maturity or maturity, maturity)
            for bps in PAPER_FORECAST_COSTS:
                fee = bps / 20_000
                wins[bps] += gross * (1 - fee) / (1 + fee) > 1
    admitted = states["observed"] >= 100 and len(observed_dates) >= 10
    return {
        "source": PAPER_FORECAST_SOURCE,
        "source_sha256": PAPER_FORECAST_SOURCE_SHA256,
        "training_population": "NATIVE_SCHEDULED_REVIEW_SHORTLIST",
        "watchlist_session": str(day),
        "latest_admitted_maturity": str(final_maturity) if final_maturity else None,
        "observed_review_dates": len(observed_dates),
        "observed_labels": states["observed"],
        "historical_status_counts": dict(states),
        "pooled_probability": {
            str(bps): wins[bps] / states["observed"] if admitted else None
            for bps in PAPER_FORECAST_COSTS
        },
        "positive_labels": {str(bps): wins[bps] for bps in PAPER_FORECAST_COSTS},
        "fixed_reference_probability": 0.5,
    }


def paper_forecast_directory(root):
    parent = root / "paper-observations-v1"
    directory = parent / "rank-first"
    if (
        parent.is_symlink()
        or directory.is_symlink()
        or not directory.is_dir()
        or directory.stat().st_uid != os.geteuid()
    ):
        raise ValueError("unsafe isolated paper forecast directory")
    return directory


def paper_forecast_payload(root, directory, day, at, schedules):
    path = directory / f"paper-rank-first-{day}.json"
    watch = read_paper_replay(path)
    envelope = paper_record_envelope(path)
    recorded = datetime.fromisoformat(envelope["recorded_at"])
    if (
        watch != envelope["decision"]
        or watch["profile"] != PAPER_PROFILE
        or watch["status"] != "WATCHLIST_ONLY"
        or watch["session"] != str(day)
        or recorded.utcoffset() is None
        or not recorded <= at
    ):
        raise ValueError(
            "forecast requires the original native Rank-first evening watchlist"
        )
    verify_paper_inception_link(directory, watch)
    calendars = tuple(row for row in schedules if row[0] <= at)
    anchor = paper_followup_calendar(root, calendars, day, recorded)
    _, next_session = paper_calendar_pair(root, day, calendar=calendars)
    next_open = paper_followup_calendar(root, calendars, next_session, at)
    if (
        anchor["state"] != "TRADING"
        or recorded < anchor["close"]
        or next_open["state"] != "TRADING"
        or not at < next_open["open"]
        or watch["next_session"] not in {None, str(next_session)}
    ):
        raise ValueError(
            "forecast requires a verified adjacent opening that has not occurred"
        )
    handoff = {}
    assessment = directory / f"paper-rank-first-entry-{day}.json"
    planned = directory / f"paper-rank-first-forward-calendar-{day}.json"
    if (
        (watch["next_session"] is None and day > date(2026, 12, 16))
        or assessment.exists()
        or assessment.is_symlink()
        or planned.exists()
        or planned.is_symlink()
    ):
        if not assessment.exists():
            raise ValueError("missing evening assessment for paper forecast")
        morning = paper_daily_entry_morning(
            root, next_session, assessment, now=at, schedules=calendars
        )
        if (
            morning["decision"] != watch
            or morning["confirmed_next_open"] != next_open["open"].isoformat()
        ):
            raise ValueError("forecast differs from the sealed morning handoff")
        handoff["evening_assessment_digest"] = morning["assessment"]["digest"]
        if "calendar_confirmation" in morning:
            handoff["forward_calendar_receipt_digest"] = morning[
                "calendar_confirmation"
            ]["planned_receipt_digest"]
        elif watch["next_session"] is None:
            raise ValueError("missing planned opening for paper forecast")
    symbols = paper_followup_identities(root, watch, recorded)
    _, _, index, _ = paper_reference_phase(calendars, day)
    row = {
        **handoff,
        "schema": PAPER_FORECAST_SCHEMA,
        "session": str(day),
        "written_at": at.isoformat(),
        "forecast_scope": "scheduled_review"
        if index % 20 in rotation.PHASES
        else "off_review",
        "absolute_session_index": index,
        "decision_digest": watch["digest"],
        "watch_envelope_digest": paper_digest(envelope),
        "inception_digest": watch.get("inception_digest"),
        "profile": watch["profile"],
        "entry_session": str(next_session),
        "entry_open_at": next_open["open"].isoformat(),
        "preopen_calendar_digests": next_open["digests"],
        "horizon_sessions": 20,
        "baseline": paper_pooled_forecast_baseline(day),
        "ranks": [
            {"rank": rank, "symbol": symbol, "isin": symbols[symbol]}
            for rank, symbol in enumerate(watch["shortlist"], 1)
        ],
    }
    return {**row, "digest": paper_digest(row)}


def read_paper_forecast(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 32_000:
        raise ValueError("invalid or unsafe paper forecast receipt")
    record = paper_record_envelope(path)
    row = record["decision"]
    payload = dict(row)
    digest = payload.pop("digest", None)
    written, retained, opening = (
        datetime.fromisoformat(value)
        for value in (row["written_at"], record["recorded_at"], row["entry_open_at"])
    )
    if (
        "receipt_digest" not in record
        or row["schema"] != PAPER_FORECAST_SCHEMA
        or digest != paper_digest(payload)
        or not all(ts.utcoffset() is not None for ts in (written, retained, opening))
        or not written <= retained < opening
        or path.name != f"paper-rank-first-forecast-{row['session']}.json"
    ):
        raise ValueError("invalid, backdated or late paper forecast receipt")
    return row


def retain_paper_forecast(root, day):
    root = root.resolve()
    directory = paper_forecast_directory(root)
    now = datetime.now(UTC)
    schedules = verified_paper_schedules(root)
    row = paper_forecast_payload(root, directory, day, now, schedules)
    path = directory / f"paper-rank-first-forecast-{day}.json"
    if path.exists() or path.is_symlink():
        prior = read_paper_forecast(path)
        if datetime.fromisoformat(
            paper_record_envelope(path)["recorded_at"]
        ) > now or prior != paper_forecast_payload(
            root, directory, day, datetime.fromisoformat(prior["written_at"]), schedules
        ):
            raise ValueError(
                "stored paper forecast no longer matches its source evidence"
            )
        return prior
    retain_immutable_paper_record(
        path,
        row,
        read_paper_forecast,
        before=datetime.fromisoformat(row["entry_open_at"]),
    )
    return read_paper_forecast(path)


def paper_forecast_maturity(row, followup, cutoff):
    day = date.fromisoformat(row["session"])
    sessions = []
    available_at = datetime.min.replace(tzinfo=UTC)
    for offset in range(1, 61):
        current = str(day + timedelta(days=offset))
        fact = followup["calendar_facts"].get(current)
        if fact and fact[0] == "CLOSED":
            continue
        if not fact or fact[0] != "TRADING" or not fact[2]:
            return None
        if not sessions and (
            current != row["entry_session"] or fact[1] != row["entry_open_at"]
        ):
            return None
        price = followup["price_sources"].get(current, {})
        if (
            price.get("state") != "PRICE_VERIFIED"
            or not re.fullmatch(r"[0-9a-f]{64}", price.get("digest", ""))
            or not datetime.fromisoformat(fact[2])
            <= datetime.fromisoformat(price["retrieved_at"])
            <= cutoff
        ):
            return None
        available_at = max(available_at, datetime.fromisoformat(price["retrieved_at"]))
        sessions.append(current)
        if len(sessions) == row["horizon_sessions"]:
            return current, datetime.fromisoformat(fact[2]), available_at
    return None


def paper_verified_forecast_outcomes(row, followup, cutoff):
    if (
        followup["schema"] != "rank-first-paper-followup@v1"
        or followup["decision_digest"] != row["decision_digest"]
        or followup["decision_session"] != row["session"]
        or followup["inception_digest"] != row["inception_digest"]
        or followup["profile"] != row["profile"]
        or datetime.fromisoformat(followup["as_of"]) != cutoff
    ):
        raise ValueError("paper outcome does not match the sealed forecast")
    ranked = [
        outcome
        for outcome in followup["rows"]
        if outcome["horizon"] == row["horizon_sessions"]
    ]
    if [(x["symbol"], x["isin"]) for x in ranked] != [
        (x["symbol"], x["isin"]) for x in row["ranks"]
    ]:
        raise ValueError("paper outcome substituted or reordered a forecast rank")
    opening = followup["calendar_facts"].get(row["entry_session"])
    mature = paper_forecast_maturity(row, followup, cutoff)
    counts = Counter()
    labels = []
    for slot, outcome in zip(row["ranks"], ranked, strict=True):
        if "provisional_raw_price_diagnostic" in outcome:
            counts["PROVISIONAL_EXCLUDED"] += 1
        elif outcome["state"] != "OBSERVED":
            counts[outcome["state"]] += 1
        elif (
            opening is None
            or opening[:2] != ["TRADING", row["entry_open_at"]]
            or outcome["entry_session"] != row["entry_session"]
            or outcome["completed_sessions"] != 20
            or outcome.get("action_evidence", {}).get("state") != "VERIFIED_NO_ACTION"
            or not 0 < Decimal(outcome["entry_open"]) <= Decimal(outcome["entry_limit"])
        ):
            counts["UNVERIFIED_ENTRY_OR_ACTION"] += 1
        else:
            action = outcome["action_evidence"]
            known = (
                datetime.fromisoformat(action["retrieved_at"])
                if action.get("retrieved_at")
                else None
            )
            if (
                mature is None
                or mature[0] != outcome["terminal_session"]
                or not datetime.fromisoformat(row["entry_open_at"])
                < mature[1]
                <= cutoff
                or not re.fullmatch(r"[0-9a-f]{64}", action.get("snapshot_sha256", ""))
                or known is None
                or known.utcoffset() is None
                or not mature[1] <= known <= cutoff
                or not all(
                    isfinite(outcome["net_return_pct"][str(bps)])
                    for bps in PAPER_FORECAST_COSTS
                )
            ):
                counts["UNVERIFIED_MATURITY_OR_PAYOFF"] += 1
                continue
            counts["VERIFIED_MATURE"] += 1
            labels.append(
                (
                    slot["rank"],
                    max(mature[2], known).isoformat(),
                    outcome["net_return_pct"],
                )
            )
    return counts, labels


def score_paper_forecasts(root):
    root = root.resolve()
    directory = paper_forecast_directory(root)
    cutoff = datetime.now(UTC)
    paths = sorted(directory.glob("paper-rank-first-forecast-????-??-??.json"))
    schedules = verified_paper_schedules(root) if paths else ()
    scopes = ("all", "scheduled_review", "off_review")
    counts = {scope: Counter() for scope in scopes}
    groups = defaultdict(list)
    scored_receipts, invalid = [], []
    for path in paths:
        try:
            row = read_paper_forecast(path)
            day = date.fromisoformat(row["session"])
            written = datetime.fromisoformat(row["written_at"])
            retained = paper_record_envelope(path)["recorded_at"]
            if datetime.fromisoformat(
                retained
            ) > cutoff or row != paper_forecast_payload(
                root, directory, day, written, schedules
            ):
                raise ValueError(
                    "forecast source does not match its retained decision or cutoff"
                )
            followup = paper_measure_watchlist(root, day, as_of=cutoff)
            states, labels = paper_verified_forecast_outcomes(row, followup, cutoff)
        except (OSError, KeyError, TypeError, ValueError, ArithmeticError) as error:
            invalid.append({"receipt": path.name, "reason": str(error)})
            continue
        scored_receipts.append(
            {
                "forecast_digest": row["digest"],
                "followup_digest": followup["digest"],
                "scope": row["forecast_scope"],
                "ranks": len(row["ranks"]),
            }
        )
        for scope in ("all", row["forecast_scope"]):
            counts[scope].update(states)
            for bps in PAPER_FORECAST_COSTS:
                cost = str(bps)
                probability = row["baseline"]["pooled_probability"][cost]
                for rank, maturity, net in labels:
                    if probability is None:
                        continue
                    groups[scope, cost].append(
                        {
                            "id": f"{row['digest']}:{rank}",
                            "forecast_at": retained,
                            "outcome_at": maturity,
                            "probability": probability,
                            "outcome": int(net[cost] > 0),
                        }
                    )
    return {
        "schema": "rank-first-paper-probability-measurement@v1",
        "as_of": cutoff.isoformat(),
        "linked_receipts": scored_receipts,
        "invalid_receipts": invalid,
        "scopes": {
            scope: {
                "outcome_counts": dict(counts[scope]),
                "costs": {
                    str(bps): {
                        "pooled": probability_measurement.evaluate(
                            groups[scope, str(bps)], cutoff
                        ),
                        "fixed_50_percent": probability_measurement.evaluate(
                            [
                                {**value, "probability": 0.5}
                                for value in groups[scope, str(bps)]
                            ],
                            cutoff,
                        ),
                        "verified_without_paired_baseline": counts[scope][
                            "VERIFIED_MATURE"
                        ]
                        - len(groups[scope, str(bps)]),
                    }
                    for bps in PAPER_FORECAST_COSTS
                },
            }
            for scope in scopes
        },
    }


def forward_paper_sources(root, baseline_close, completed, following=None):
    provider = NseBhavcopyProvider(storage_root=root)
    admitted = {}
    dates = paper_extension_sessions(root, baseline_close, completed)
    for day, next_day in zip(dates, [*dates[1:], following], strict=True):
        members, universe_digest, scan_digest = paper_member_evidence(root, day)
        archive = provider._read_cached_session(day)
        if archive is None or not archive.rows:
            raise ValueError(f"verified closing Bhavcopy missing on {day}")
        quotes = {
            (r.isin, r.symbol)
            for r in archive.rows
            if r.series == "EQ"
            and r.volume > 0
            and r.isin not in archive.invalid_keys
            and r.symbol not in archive.invalid_keys
        }
        if any((isin, values[0]) not in quotes for isin, values in members.items()):
            raise ValueError(
                f"same-session EQ roster has missing or ambiguous closing prices on {day}"
            )
        before = (
            datetime.combine(
                next_day, time(9, 15), tzinfo=timezone(timedelta(hours=5, minutes=30))
            )
            if next_day is not None
            else None
        )
        action_sha256, event_rows = paper_forward_actions(root, day, before)
        admitted[day] = {
            "members": members,
            "member_source_sha256": universe_digest,
            "scan_sha256": scan_digest,
            "bhavcopy_sha256": archive.sha256,
            "action_sha256": action_sha256,
            "events": event_rows,
        }
    return admitted


def apply_paper_forward_actions(
    forward, identity, data, keys, actions, uncertain, locks
):
    from swing_trading_ai_assistant.market_data import nse_bhavcopy  # noqa: PLC0415

    calendar = sorted(identity)
    previous = dict(zip(calendar[1:], calendar[:-1], strict=True))
    for day, entry in forward.items():
        # Use the verified dated window on forward sessions. Preserve older
        # corporate-action and custody corrections on the research prefix.
        actions[day], uncertain[day] = {}, set()
        ticker_map = identity[day][1]
        grouped = defaultdict(set)
        for row in entry["events"]:
            if row.get("series") not in {"EQ", "BE"}:
                if row.get("symbol") in ticker_map:
                    uncertain[day].add(keys.get(ticker_map[row["symbol"]]))
                continue
            category, multiplier = notice_terms(row, nse_bhavcopy)
            if category is None:
                continue
            ticker = str(row["symbol"]).upper()
            isin = row.get("isin") or ticker_map.get(ticker)
            key = keys.get(isin)
            if key is None:
                bound = keys.get(ticker_map.get(ticker))
                if bound is not None:
                    uncertain[day].add(bound)
                continue
            grouped[key].add((category, multiplier, row.get("isin") == isin))
        uncertain[day].discard(None)
        for key, events in grouped.items():
            category, multiplier, exact_identity = sorted(events, key=str)[0]
            quotes = data[key].date_to_idx
            if (
                len(events) == 1
                and category == "verified_share_candidate"
                and exact_identity
                and day in quotes
                and previous[day] in quotes
                and key not in uncertain[day]
            ):
                actions[day][key] = multiplier
            else:
                uncertain[day].add(key)
            locks.setdefault(day, set()).add(key)


def expanded_paper_replay(  # noqa: C901 - matched account and immutable prefix checks
    panel,
    features,
    ranks,
    actions,
    locks,
    blocked,
    marks,
    announced,
    cross,
    transfers,
    bonus,
    uncertain,
    receipt,
    directory,
    following,
    forward,
    key_by_isin,
):
    days = panel[-1]
    source = study.HERE / "nifty500_expanded_calendar_restoration.json"
    prior = json.loads(source.read_text())
    reference = next(
        row
        for row in prior["results"]
        if row["arm"] == "session_count_reviews" and row["bps"] == 25
    )
    baseline = date.fromisoformat(prior["window"][-1])
    if prior["archive_audit_receipt"] != receipt or list(forward) != [
        day for day in days if day > baseline
    ]:
        raise ValueError("paper replay has no matched restored portfolio state")
    orders = {}
    for i in range(0, len(days), 5):
        day = days[i]
        classifications = features[2]
        if day in forward:
            classifications = {
                **classifications,
                **{
                    key_by_isin[isin]: industry
                    for isin, (_, industry) in forward[day]["members"].items()
                },
            }
        orders[i] = rotation.targets(
            (*features[:2], classifications, *features[3:]),
            i,
            raw_series=panel[0],
            peer_relative=True,
        )
    states = {}
    curve, fills = matrix_account(
        panel,
        features,
        ranks,
        orders,
        "breadth_buffer",
        25,
        1_000_000,
        actions,
        locks,
        entry_blocked=blocked,
        gap_marks=marks,
        announced_exits=announced,
        reserve_by_rank=True,
        position_transfers=transfers,
        bonus_trade_restrictions=bonus,
        terminal_state=states,
    )
    base_end = days.index(baseline) + 1
    prefix_fills = [row for row in fills if row[0] <= baseline]
    with patch.object(study, "END", baseline):
        prefix, _ = summarize(
            (*panel[:-1], days[:base_end]),
            curve[: base_end + 1],
            prefix_fills,
            25,
            cross,
            share_actions=actions,
            gap_marks=marks,
            position_transfers=transfers,
        )
    metrics, _ = summarize(
        panel,
        curve,
        fills,
        25,
        cross,
        share_actions=actions,
        gap_marks=marks,
        position_transfers=transfers,
    )
    matches = (
        *practical_gates.METRICS,
        "new_entries",
        "closed_round_trips",
        "fees_inr",
        "turnover_inr",
    )
    if (
        not reference["accounting_valid_for_comparison"]
        or metrics["held_unpriced_sessions"]
        or unresolved_positions_during_replay(
            days, fills, actions, uncertain, transfers
        )
        or any(
            prefix[key] != reference[key]
            and (
                prefix[key] is None
                or reference[key] is None
                or not isclose(prefix[key], reference[key], rel_tol=1e-10, abs_tol=1e-8)
            )
            for key in matches
        )
        or not isclose(
            curve[base_end], reference["ending_nav_inr"], rel_tol=0, abs_tol=0.01
        )
    ):
        raise ValueError(
            "paper ledger does not reproduce the corrected rank-first reference"
        )
    sources, fill_chain = {}, []
    by_day = defaultdict(list)
    for fill_day, *row in fills:
        by_day[fill_day].append([str(fill_day), *row])
    for i, day in enumerate(days):
        fill_chain.extend(by_day[day])
        if day in forward:
            sources[str(day)] = {
                key: value
                for key, value in forward[day].items()
                if key.endswith("sha256")
            }
        retained = directory / f"paper-rank-first-{day}.json"
        if day >= baseline and day < days[-1] and retained.exists():
            previous = read_paper_replay(retained)
            if (
                previous["session"] != str(day)
                or previous["next_session"] != str(days[i + 1])
                or not isclose(
                    previous["closing_nav_inr"], curve[i + 1], rel_tol=0, abs_tol=0.01
                )
                or previous["sources"].get("fill_ledger_sha256")
                != paper_digest(fill_chain)
                or previous["sources"].get("forward_sessions", {}) != sources
            ):
                raise ValueError(
                    f"paper prefix differs from the retained decision from {day}"
                )
        if day >= baseline and day < days[-1] and not retained.exists():
            raise ValueError(f"prior paper close checkpoint missing on {day}")
    now_ist = datetime.now(timezone(timedelta(hours=5, minutes=30)))
    current = directory / f"paper-rank-first-{days[-1]}.json"
    is_observed = (
        read_paper_replay(current)["status"] == "OBSERVED_PAPER_CLOSE"
        if current.exists()
        else bool(
            forward and now_ist.date() == days[-1] and now_ist.time() >= time(15, 30)
        )
    )
    row = paper_replay_decision(
        days[-1],
        following,
        orders.get(len(days) - 1, {}).get("breadth", {}),
        states,
        curve[-1],
        {
            "restored_reference_sha256": hashlib.sha256(
                source.read_bytes()
            ).hexdigest(),
            "pinned_manifest_sha256": receipt["pinned_sources_sha256"],
            "restored_day_sha256": receipt["candidate_bhavcopy_sha256"],
            "terminal_sleeve_state_sha256": paper_digest(states),
            "scored_sessions": len(days),
            "round_trip_bps": 25,
            "fill_ledger_sha256": paper_digest(fill_chain),
            "forward_sessions": sources,
        },
        observed=is_observed,
    )
    retain_paper_replay(directory, row)
    print(json.dumps(row, indent=2))


def fixed_chronological_folds(days, feature_calendar, raw_by_year, coverage):
    sessions = defaultdict(list)
    for day in days:
        sessions[day.year].append(day)
    observable_years = set(range(days[0].year, days[-1].year))
    by_year = defaultdict(Counter)
    for row in coverage:
        by_year[int(row["day"][:4])][row["source"]] += 1
    rows = []
    for year in sorted(sessions):
        development = list(range(year - 6, year - 1))
        validation = year - 1
        required = [*development, validation]
        first_development = date(development[0], 1, 1)
        warmup = sum(day < first_development for day in feature_calendar)
        missing = sorted(set(required) - observable_years)
        rows.append(
            {
                "scored_year": year,
                "development_years": development,
                "validation_year": validation,
                "first_scored_candidate": str(sessions[year][0]),
                "last_scored_candidate": str(sessions[year][-1]),
                "scored_candidate_sessions": len(sessions[year]),
                "partial_scored_year": year == days[-1].year,
                "feature_warmup_sessions_before_development": warmup,
                "missing_full_matched_panel_years": missing,
                "raw_observed_sessions_in_required_years": {
                    str(y): raw_by_year.get(str(y), 0) for y in required
                },
                "membership_source_sessions": dict(by_year[year]),
                "retrospective_price_supported": not missing and warmup >= 252,
                "point_in_time_admitted_for_promotion": False,
                "genuinely_unseen": False,
            }
        )
    return rows


CHRONOLOGY_2021_WARMUP = (
    19,
    20,
    23,
    24,
    26,
    27,
    30,
    31,
)


def retained_2021_warmup(root):
    """Bind the eight immediately preceding observed sessions to existing raw bytes."""
    provider = NseBhavcopyProvider(storage_root=root)
    receipts = {}
    for day in (date(2013, 12, n) for n in CHRONOLOGY_2021_WARMUP):
        archive = provider._read_cached_session(day)
        if archive is None or not any(
            row.series == "EQ"
            and row.volume > 0
            and _valid_isin(row.isin)
            and row.isin not in archive.invalid_keys
            and row.symbol not in archive.invalid_keys
            for row in archive.rows
        ):
            raise ValueError(f"cannot admit retained 2021 warm-up archive for {day}")
        receipts[str(day)] = archive.sha256
    return receipts


def chronology_warmup_evidence(panel, features, warmup_archives):
    raw, _, _, membership, _ = panel
    counts = {}
    for label in warmup_archives:
        day = date.fromisoformat(label)
        cohort = membership.snapshot_for(day)
        if day not in features[1][0] or cohort is None:
            raise ValueError(f"warm-up session {day} is missing from the matched panel")
        members = {
            symbol
            for symbol in cohort.members
            if symbol in raw
            and symbol in features[0]
            and day in raw[symbol].date_to_idx
            and day in features[0][symbol].date_to_idx
            and raw[symbol].bars[raw[symbol].date_to_idx[day]].volume > 0
        }
        if not members:
            raise ValueError(f"warm-up session {day} lacks matched EQ feature bars")
        counts[label] = len(members)
    return {"archive_digests": warmup_archives, "matched_eq_feature_members": counts}


def freeze_chronological_policy(  # noqa: C901 - separately versioned chronology freezes
    *, eq_scale=False, warmup_archives=None
):
    risk = study.HERE / "nifty500_expanded_breadth_recovery_restored.json"
    restored = study.HERE / "nifty500_expanded_calendar_restoration.json"
    archive = study.HERE / "nifty500_pre2015_archive_readiness.json"
    if not risk.is_file():
        raise ValueError(
            "finish the restored risk comparison before freezing a paper candidate"
        )
    profile, _ = paper_preferred_profile()
    files = (
        risk,
        restored,
        archive,
        Path(__file__),
        Path(rotation.__file__),
        Path(precommitted.__file__),
        Path(precommitted_controls.__file__),
        Path(buffer.__file__),
    )
    claim = {
        "profile": profile,
        "universe": "NIFTY_500",
        "start_inr": 1_000_000,
        "round_trip_bps": [25, 50],
        "controls": list(PROFILES),
        "development_years": 5,
        "validation_years": 1,
        "warmup_sessions": 252,
        "same_policy_all_folds": True,
        "starting_book_flat": True,
        "preserve_frozen_calendar_phases": True,
        "genuinely_unseen": False,
        "previously_inspected_history": True,
        "source_sha256": {
            file.name: hashlib.sha256(file.read_bytes()).hexdigest() for file in files
        },
    }
    primary = study.HERE / "nifty500_fixed_chronology_freeze.json"
    prior = json.loads(primary.read_text()) if primary.exists() else None
    if prior is not None:
        prior.pop("frozen_at")
    if eq_scale:
        if prior is None or prior["profile"] != PAPER_PROFILE:
            raise ValueError("EQ chronology requires the original Rank-first freeze")
        policy = {key: value for key, value in claim.items() if key != "source_sha256"}
        if any(prior.get(key) != value for key, value in policy.items()):
            raise ValueError(
                "EQ chronology changed the original fold or account policy"
            )
        claim.update(
            input_revision="eq_be_vtl_feature_scale", rotation_whole_shares=True
        )
        for name in (
            primary.name,
            "nifty500_fixed_chronology.json",
            "nifty500_calendar_timing_be_vtl_eq_scale_2026-12-16.json",
            "nifty500_daily_fresh_entries_2026-12-16.json",
            "universe_sources.json",
        ):
            claim["source_sha256"][name] = hashlib.sha256(
                (study.HERE / name).read_bytes()
            ).hexdigest()
        if warmup_archives:
            claim["warmup_archive_digests"] = warmup_archives
            for name in (
                "nifty500_fixed_chronology_eq_scale_3566596b3555f3e7.json",
                "nifty500_fixed_chronology_freeze_eq_scale_3566596b3555f3e7.json",
            ):
                claim["source_sha256"][name] = hashlib.sha256(
                    (study.HERE / name).read_bytes()
                ).hexdigest()
        prefix = "_eq_scale_2021" if warmup_archives else "_eq_scale"
        suffix = f"{prefix}_{paper_digest(claim)[:16]}"
    else:
        suffix = (
            f"_{paper_digest(claim)[:16]}"
            if prior is not None and prior != claim
            else ""
        )
    frozen_path = study.HERE / f"nifty500_fixed_chronology_freeze{suffix}.json"
    try:
        with frozen_path.open("x") as output:
            json.dump(
                {**claim, "frozen_at": datetime.now(UTC).isoformat()}, output, indent=2
            )
            output.write("\n")
    except FileExistsError:
        previous = json.loads(frozen_path.read_text())
        previous.pop("frozen_at")
        if previous != claim:
            raise ValueError(
                "chronology freeze already exists for different source bytes"
            ) from None
    return {**claim, "artifact_suffix": suffix}


def issuer_cap_rebound_evidence(days, reference, candidate):
    """Compare both curves on fixed reference-clock drawdowns and rebounds."""
    dates = [None, *map(str, days)]
    episodes = return_quality.drawdown_episodes(reference)
    worst = sorted(episodes, key=lambda e: reference[e[1]] / reference[e[0]])[:5]
    return [
        {
            "peak": dates[peak],
            "trough": dates[trough],
            "recovery": dates[end] if end is not None else None,
            "reference_drawdown_pct": 100 * (1 - reference[trough] / reference[peak]),
            "capped_same_interval_loss_pct": 100
            * (1 - candidate[trough] / candidate[peak]),
            "rebound_end": dates[end or len(days)],
            "reference_rebound_pct": 100
            * (reference[end or len(days)] / reference[trough] - 1),
            "capped_rebound_pct": 100
            * (candidate[end or len(days)] / candidate[trough] - 1),
        }
        for peak, trough, end in worst
    ]


def verify_issuer_cap_fills(days, fills, events):
    following = dict(zip(days[:-1], days[1:], strict=True))
    reservations = {}
    for row in events:
        applied = row.get("cap_applied", True)
        change = row.get("own_return_20")
        if (
            applied != (change is None or not isfinite(change) or change <= 0)
            or row["reserved"] < 0
            or row["reserved"] > row["requested"]
            or int(row["reserved"]) != row["reserved"]
            or (not applied and row["reserved"] != row["requested"])
            or (
                applied
                and row["reserved"]
                and (
                    row["committed_value_inr"] + row["reserved"] * row["limit"]
                    > row["cap_inr"] + 1e-8
                    or row["missing_held_marks"]
                )
            )
        ):
            raise ValueError("issuer cap produced an invalid reservation")
        day = following.get(date.fromisoformat(row["decision"]))
        key = day, str(row["sleeve"]), row["symbol"]
        if key in reservations:
            raise ValueError("issuer cap duplicated a sleeve reservation")
        reservations[key] = row
    consumed = set()
    for day, phase, symbol, side, quantity, price, _, sleeve in fills:
        if side == "BUY":
            key = day, str(sleeve), symbol
            if key in consumed:
                raise ValueError("issuer cap reservation was filled more than once")
            planned = reservations.get(key)
            if (
                planned is None
                or phase != "OPEN"
                or quantity != planned["reserved"]
                or price > planned["limit"]
            ):
                raise ValueError("issuer cap fill exceeded its prior-close reservation")
            consumed.add(key)
            planned["filled"] = True


def audit_supplemental_fills(days, fills, daily, capped=None):
    opening_buys = {}
    for day, phase, name, side, quantity, price, _, sleeve in fills:
        if side != "BUY":
            continue
        key = str(day), name, str(sleeve)
        if phase != "OPEN" or key in opening_buys:
            raise ValueError("supplemental trial has a duplicate or non-opening buy")
        opening_buys[key] = quantity, price
    following = dict(zip(map(str, days[:-1]), map(str, days[1:]), strict=True))
    cap_rows = (
        {(r["decision"], r["symbol"], str(r["sleeve"])): r for r in capped}
        if capped is not None
        else None
    )
    issuers = set()
    for row in daily["reservations"]:
        review, opening, name, sleeve = (
            row[k] for k in ("review", "opening", "symbol", "sleeve")
        )
        if following.get(review) != opening:
            raise ValueError(
                "supplemental reservation did not target the adjacent opening"
            )
        cap = cap_rows[review, name, sleeve] if cap_rows is not None else None
        company = cap["issuer"] if cap is not None else name
        if (opening, company) in issuers:
            raise ValueError(
                "supplemental reservations duplicate an issuer across sleeves"
            )
        issuers.add((opening, company))
        quantity = cap["reserved"] if cap is not None else row["shares"]
        if cap is not None:
            if cap["requested"] != row["shares"] or cap["limit"] != row["limit"]:
                raise ValueError(
                    "issuer cap changed the native supplemental plan inputs"
                )
            row["capped_shares"] = quantity
        fill = opening_buys.get((opening, name, sleeve))
        if fill is not None and (fill[0] != quantity or fill[1] > row["limit"]):
            raise ValueError("off-review fill differs from the sealed reservation")
        row["filled_shares"] = fill[0] if fill is not None else 0
    filled = [row for row in daily["reservations"] if row["filled_shares"]]
    daily["filled_reservations"] = len(filled)
    daily["supplemental_fill_days"] = len({row["opening"] for row in filled})


def issuer_cap_close_return(series, window, unresolved):
    """Read a complete same-identity EQ price window ending at the decision close."""
    if series is None or len(window) != 21 or unresolved:
        return None
    index = series.date_to_idx.get(window[-1], -1)
    if index < 20:
        return None
    bars = series.bars[index - 20 : index + 1]
    if tuple(bar.session for bar in bars) != tuple(window) or any(
        not isfinite(bar.close) or bar.close <= 0 for bar in bars
    ):
        return None
    return bars[-1].close / bars[0].close - 1


def issuer_cap_trailing_returns(features, orders, uncertain):
    calendar = features[1][0]
    indices = {day: i for i, day in enumerate(calendar)}
    result = {}
    for i, order in orders.items():
        day = features[-1][i]
        index = indices[day]
        window = calendar[max(0, index - 20) : index + 1]
        for symbol in order["breadth"]:
            result[day, symbol] = issuer_cap_close_return(
                features[0].get(symbol),
                window,
                any(symbol in uncertain.get(d, ()) for d in window),
            )
    return result


def issuer_cap_interaction_accounts(  # noqa: C901 - frozen controls with matched validation
    panel,
    features,
    actions,
    locks,
    blocked,
    marks,
    announced,
    cross,
    transfers,
    bonus,
    uncertain,
    verified_marks,
    frozen,
):
    days = panel[-1]
    daily_source = json.loads(
        (study.HERE / "nifty500_daily_fresh_entries_2026-12-16.json").read_bytes()
    )
    cap_source = json.loads(
        (study.HERE / "nifty500_rank_first_issuer_cap_2026-12-17.json").read_bytes()
    )
    window = [str(days[0]), str(days[-1])]
    if len(days) != 2961 or any(
        source["window"] != window or source["sleeve_phases"] != list(rotation.PHASES)
        for source in (daily_source, cap_source)
    ):
        raise ValueError(
            "issuer-cap interaction requires the frozen corrected calendar and phases"
        )
    conditional_trial = frozen.get("issuer_cap_trend", False)
    replacement_trial = frozen.get("issuer_cap_replacements", False)
    arms = (
        ("reference", "issuer_cap", "trend_cap")
        if conditional_trial
        else ("reference", "issuer_cap", "cap_replacements")
        if replacement_trial
        else ("reference", "daily_fresh_entries", "issuer_cap", "combined")
    )
    candidate = arms[-1]
    if replacement_trial:
        orders, full_rankings = rank_first_order_provenance(features, panel[0])
    else:
        orders = {
            i: rotation.targets(features, i, raw_series=panel[0], peer_relative=True)
            for i in range(0, len(days), 5 if conditional_trial else 1)
        }
    trend = (
        issuer_cap_trailing_returns(features, orders, uncertain)
        if conditional_trial
        else None
    )
    keys = (
        *practical_gates.METRICS,
        "sessions",
        "new_entries",
        "closed_round_trips",
        "fees_inr",
        "turnover_inr",
        "mean_exposure_pct",
    )
    results = []
    for bps in frozen["round_trip_bps"]:
        retained = {
            row["arm"]: row for row in daily_source["results"] if row["bps"] == bps
        }
        cap = next(
            row["issuer_cap_trial"]
            for row in cap_source["results"]
            if row["bps"] == bps
        )
        controls = {}
        for arm in arms:
            daily = (
                {
                    "native_review_days": 0,
                    "off_review_days": 0,
                    "assessment_counts": Counter(),
                    "reservations": [],
                }
                if arm in ("daily_fresh_entries", "combined")
                else None
            )
            capped = (
                []
                if arm in ("issuer_cap", "combined", "trend_cap", "cap_replacements")
                else None
            )
            if arm == "cap_replacements":
                replacements = {
                    "rankings": full_rankings,
                    "industries": features[2],
                    "slots": [],
                }
            cap_config = (
                (capped, verified_marks, trend)
                if arm == "trend_cap"
                else (capped, verified_marks, None, replacements)
                if arm == "cap_replacements"
                else (capped, verified_marks)
                if capped is not None
                else None
            )
            curve, fills = matrix_account(
                panel,
                features,
                {},
                orders,
                "breadth_buffer",
                bps,
                frozen["start_inr"],
                actions,
                locks,
                entry_blocked=blocked,
                gap_marks=marks,
                announced_exits=announced,
                reserve_by_rank=True,
                position_transfers=transfers,
                bonus_trade_restrictions=bonus,
                whole_shares=True,
                daily_entry_audit=(features, daily) if daily is not None else None,
                issuer_cap_audit=cap_config,
            )
            check_eq_chronology_fills(fills, verified_marks)
            if capped is not None:
                verify_issuer_cap_fills(days, fills, capped)
            if daily is not None:
                audit_supplemental_fills(days, fills, daily, capped)
            annual = []
            metrics, _ = summarize(
                panel,
                curve,
                fills,
                bps,
                cross,
                share_actions=actions,
                gap_marks=marks,
                position_transfers=transfers,
                verified_close_marks=verified_marks,
                audit_rows=annual,
            )
            conflicts = unresolved_positions_during_replay(
                days, fills, actions, uncertain, transfers
            )
            valid = not conflicts and not metrics["held_unpriced_sessions"]
            recovery = peak_drawdown_recovery(days, curve)
            if arm != candidate:
                if arm == "issuer_cap":
                    expected = cap["capped_metrics"]
                    parity = (
                        cap["capped_valid"]
                        and capped == cap["reservations"]
                        and recovery == cap["capped_recovery"]
                    )
                else:
                    previous = retained[arm]
                    expected = previous["metrics"]
                    parity = (
                        previous["valid"]
                        and (daily is None or daily == previous["assessment"])
                        and isclose(
                            curve[-1],
                            previous["ending_nav_inr"],
                            rel_tol=0,
                            abs_tol=0.01,
                        )
                    )
                if (
                    not valid
                    or not parity
                    or any(
                        not isclose(
                            metrics[k], expected[k], rel_tol=1e-10, abs_tol=1e-8
                        )
                        for k in keys
                    )
                ):
                    raise ValueError(f"failed to reproduce {arm} at {bps} bps")
                controls[arm] = metrics
            results.append(
                {
                    "arm": arm,
                    "bps": bps,
                    "valid": valid,
                    "unresolved_held_events": conflicts,
                    "ending_nav_inr": curve[-1],
                    "metrics": metrics,
                    "recovery": recovery,
                    "dated_regimes": regime_metrics.summarize(days, curve, features[1]),
                    "annual": annual,
                    "daily_assessment": daily,
                    "cap_reservations": capped if not replacement_trial else None,
                    "controls": {
                        name: practical_gates.compare(metrics, ref) if valid else None
                        for name, ref in controls.items()
                    }
                    if arm == candidate
                    else None,
                }
            )
            if replacement_trial:
                results[-1]["decision_close_ranking_sha256"] = paper_digest(
                    full_rankings
                )
                if capped is not None:
                    results[-1]["cap_reservations_sha256"] = paper_digest(capped)
                if arm == "cap_replacements":
                    results[-1]["replacement_audit"] = audit_cap_replacements(
                        days,
                        orders,
                        full_rankings,
                        capped,
                        replacements["slots"],
                        bps / 20_000,
                    )
            print(
                f"issuer-cap interaction {arm} {bps} bps: accounting valid={valid}",
                flush=True,
            )
    return results


def rank_first_order_provenance(features, raw, *, review_indices=None):
    orders, rankings = {}, {}
    if review_indices is None:
        review_indices = range(0, len(features[-1]), 5)
    for i in review_indices:
        captured = []

        def overlay(model, scores, industries, _day, captured=captured):
            rank = rotation.peer_relative_rank(scores, industries)
            if model == "breadth":
                captured.extend(
                    sorted(rank, key=lambda symbol: (-rank[symbol], symbol))
                )
            return rank

        observed = rotation.targets(features, i, raw_series=raw, rank_overlay=overlay)
        native = rotation.targets(features, i, raw_series=raw, peer_relative=True)
        if observed != native or rotation.choose(captured, features[2]) != list(
            native["breadth"]
        ):
            raise ValueError(
                "complete issuer replacement ranking changed the native shortlist"
            )
        orders[i], rankings[i] = native, captured
    return orders, rankings


def audit_cap_replacements(days, orders, rankings, events, slots, fee):
    indices = {str(day): i for i, day in enumerate(days)}
    plan = {(row["decision"], row["sleeve"], row["symbol"]): row for row in events}
    occupied = set()
    status = Counter()
    for row in slots:
        decision, phase = row["decision"], row["sleeve"]
        i = indices[decision]
        source = plan[decision, phase, row["blocked_symbol"]]
        origin = (decision, phase, row["blocked_symbol"])
        if (
            origin in occupied
            or phase != i % 20
            or row["blocked_symbol"] not in orders[i]["breadth"]
            or source["reserved"]
        ):
            raise ValueError("replacement lacks a unique, fully capped native slot")
        occupied.add(origin)
        symbol = row["replacement"]
        if symbol is None:
            status["no_replacement"] += 1
            continue
        replacement = plan[decision, phase, symbol]
        if (
            symbol in orders[i]["breadth"]
            or rankings[i][row["rank"] - 1] != symbol
            or replacement["reserved"] != row["reserved"]
            or replacement["limit"] != row["limit"]
            or row["reservation_inr"] != row["reserved"] * row["limit"] * (1 + fee)
            or row["reservation_inr"]
            > source["requested"] * source["limit"] * (1 + fee) + 1e-8
        ):
            raise ValueError(
                "replacement violated the original ranking, quantity or budget"
            )
        row["filled"] = replacement.get("filled", False)
        status["filled" if row["filled"] else "reserved_unfilled"] += 1
    return {"counts": status, "slots": slots}


def verify_delayed_review_fills(days, fills, reservations):
    indices = {str(day): i for i, day in enumerate(days)}
    by_key = Counter(
        (str(day), sleeve, symbol, side, quantity, price)
        for day, _, symbol, side, quantity, price, _, sleeve in fills
    )
    reserved = set()
    for order in reservations:
        review = order["review"], order["sleeve"], order["symbol"], order["side"]
        if review in reserved:
            raise ValueError("duplicate delayed review reservation")
        reserved.add(review)
        if order["status"] != "filled":
            continue
        opening = order["fill_session"]
        key = opening, *review[1:], order["quantity"], order["fill_open"]
        if (
            indices[opening] != indices[review[0]] + 2
            or by_key[key] != 1
            or order["original_open"] is None
            or order["limit"] is not None
            and max(order["original_open"], order["fill_open"]) > order["limit"]
        ):
            raise ValueError(f"delayed fill differs from its frozen review: {key}")
        del by_key[key]
    if any(key[3] != "SELL" for key in by_key):
        raise ValueError("unreserved buy in delayed-review ledger")
    return sum(by_key.values())


def rank_first_execution_durability(  # noqa: C901 - matched accounts and complete-year continuation
    panel,
    features,
    actions,
    locks,
    blocked,
    marks,
    announced,
    cross,
    transfers,
    bonus,
    uncertain,
    verified_marks,
    frozen,
    *,
    chronology=None,
):
    source = "nifty500_daily_fresh_entries_2026-12-16.json"
    raw = (study.HERE / source).read_bytes()
    if hashlib.sha256(raw).hexdigest() != frozen["source_sha256"][source]:
        raise ValueError("execution durability reference digest mismatch")
    reference = json.loads(raw)
    days = panel[-1]
    window = [str(days[0]), str(days[-1])]
    if chronology is None:
        if reference["window"] != window or reference["sleeve_phases"] != list(
            rotation.PHASES
        ):
            raise ValueError("execution durability window or sleeve phases differ")
        orders = {
            i: rotation.targets(features, i, raw_series=panel[0], peer_relative=True)
            for i in range(0, len(days), 5)
        }
        original = {
            row["bps"]: row for row in reference["results"] if row["arm"] == "reference"
        }
        review_schedule = None
    else:
        orders, review_schedule = chronology["orders"], chronology["absolute_phases"]
        original = {
            row["bps"]: row
            for row in chronology["reference"]["results"]
            if row["profile"] == frozen["profile"]
        }
    results = []
    for arm, bps in (
        ("native", 25),
        ("native", 50),
        ("delay_one_session", 25),
        ("native", 100),
    ):
        delay = [] if arm == "delay_one_session" else None
        curve, fills = matrix_account(
            panel,
            features,
            {},
            orders,
            "breadth_buffer",
            bps,
            frozen["start_inr"],
            actions,
            locks,
            entry_blocked=blocked,
            gap_marks=marks,
            announced_exits=announced,
            reserve_by_rank=True,
            whole_shares=True,
            position_transfers=transfers,
            bonus_trade_restrictions=bonus,
            review_delay_audit=delay,
            review_schedule=review_schedule,
        )
        check_eq_chronology_fills(fills, verified_marks)
        annual, annual_delay, statuses = [], defaultdict(Counter), Counter()
        forced_sells = None
        if delay is not None:
            forced_sells = verify_delayed_review_fills(days, fills, delay)
            for row in delay:
                status = (
                    f"{row.get('stopped_at', 'order')}:{row['side']}:{row['status']}"
                )
                annual_delay[row["review"][:4]][status] += 1
                statuses[status] += 1
        metrics, _ = summarize(
            panel,
            curve,
            fills,
            bps,
            cross,
            share_actions=actions,
            gap_marks=marks,
            position_transfers=transfers,
            verified_close_marks=verified_marks,
            audit_rows=annual,
            episode_audit=(episodes := []) if chronology else None,
        )
        unresolved = unresolved_positions_during_replay(
            days, fills, actions, uncertain, transfers
        )
        valid = not unresolved and not metrics["held_unpriced_sessions"]
        if arm == "native" and bps in original:
            expected = original[bps]
            if chronology is None:
                matches = (
                    expected["valid"]
                    and metrics == expected["metrics"]
                    and abs(curve[-1] - expected["ending_nav_inr"]) <= 0.01
                )
            else:
                matches = (
                    expected["accounting_valid_for_comparison"]
                    and metrics == {k: expected[k] for k in metrics}
                    and annual[:-1] == expected["by_fold"]
                    and peak_drawdown_recovery(days, curve)
                    == expected["peak_drawdown_recovery"]
                    and regime_metrics.summarize(days, curve, features[1])
                    == expected["dated_regimes"]
                )
            if not valid or not matches:
                raise ValueError(
                    f"native {bps} bps failed exact corrected account parity"
                )
        results.append(
            {
                "arm": arm,
                "bps": bps,
                "valid": valid,
                "ending_nav_inr": curve[-1],
                "metrics": metrics,
                "unresolved_held_events": unresolved,
                "recovery": peak_drawdown_recovery(days, curve),
                "annual": annual,
                "dated_regimes": regime_metrics.summarize(days, curve, features[1]),
                "fills_sha256": paper_digest([[str(day), *row] for day, *row in fills]),
                "nav_sha256": paper_digest(curve),
                **(
                    {
                        "delayed_review_reservations": len(delay),
                        "delayed_review_audit_sha256": paper_digest(delay),
                        "delay_statuses": statuses,
                        "delay_statuses_by_review_year": annual_delay,
                        "forced_sells_outside_review_reservations": forced_sells,
                    }
                    if delay is not None
                    else {}
                ),
            }
        )
        if chronology:
            last_full = chronology["last_full"]
            stop = days.index(last_full) + 1
            prefix_fills = [row for row in fills if row[0] <= last_full]
            complete, complete_episodes = execution_closeout(
                (*panel[:-1], days[:stop]),
                curve[: stop + 1],
                prefix_fills,
                bps,
                cross,
                actions,
                transfers,
                marks,
                verified_marks,
            )
            prefix_conflicts = unresolved_positions_during_replay(
                days[:stop], prefix_fills, actions, uncertain, transfers
            )
            if (
                arm == "native"
                and bps in original
                and any(
                    complete[k] != v
                    for k, v in original[bps]["full_years_only"].items()
                )
            ):
                raise ValueError(
                    f"native {bps} bps failed complete-year account parity"
                )
            results[-1].update(
                complete_years={
                    "metrics": complete,
                    "unresolved_held_events": prefix_conflicts,
                    "valid": not prefix_conflicts
                    and not complete["held_unpriced_sessions"],
                    "recovery": peak_drawdown_recovery(days[:stop], curve[: stop + 1]),
                    "ending_nav_inr": curve[stop],
                    "regimes": execution_regime_episodes(
                        days[:stop], curve[: stop + 1], features[1], complete_episodes
                    ),
                },
                partial_2026={
                    "metrics": annual[-2],
                    "regimes": execution_regime_episodes(
                        days[stop:], curve[stop:], features[1], episodes
                    ),
                },
                dated_regime_episodes=execution_regime_episodes(
                    days, curve, features[1], episodes
                ),
            )
        print(
            f"execution durability {arm} {bps} bps: valid={valid}, CAGR={metrics['cagr']:.4f}%",
            flush=True,
        )
    return {
        "window": window,
        "sessions": len(days),
        "start_inr": frozen["start_inr"],
        "sleeve_phases": rotation.PHASES,
        "review_targets_sha256": paper_digest(orders),
        "source_sha256": frozen["execution_source_sha256"]
        if chronology
        else frozen["source_sha256"],
        "results": results,
    }


def execution_closeout(
    panel, curve, fills, bps, cross, actions, transfers, marks, verified_marks
):
    end = panel[-1][-1]
    # Terminal-unit normalization cannot apply events after the mark date.
    actions = {d: changes for d, changes in actions.items() if d <= end}
    transfers = {d: mapping for d, mapping in transfers.items() if d <= end}
    episodes = []
    with patch.object(study, "END", end):
        metrics, _ = summarize(
            panel,
            curve,
            fills,
            bps,
            cross,
            share_actions=actions,
            gap_marks=marks,
            position_transfers=transfers,
            verified_close_marks=verified_marks,
            episode_audit=episodes,
        )
    return metrics, episodes


def execution_regime_episodes(days, curve, cross, closed_positions):
    regimes = regime_metrics.summarize(days, curve, cross)
    preceding = dict(zip(cross[0][1:], cross[0][:-1], strict=True))
    groups = {
        label: {
            **values,
            "contiguous_regime_runs": 0,
            "closed_positions": 0,
            "closed_wins": 0,
        }
        for label, values in regimes.items()
    }
    labels = {}
    previous = None
    for day in days:
        median_return = cross[1].get(preceding.get(day))
        label = (
            "unknown"
            if median_return is None
            else "rally"
            if median_return > 2
            else "bear"
            if median_return < -2
            else "sideways"
        )
        groups[label]["contiguous_regime_runs"] += label != previous
        labels[str(day)] = label
        previous = label
    for episode in closed_positions:
        if label := labels.get(episode["exit"]):
            groups[label]["closed_positions"] += 1
            groups[label]["closed_wins"] += episode["net_pnl"] > 0
    return groups


def verified_eq_long_reference(  # noqa: C901 - matched accounts and terminal fill reconciliation
    panel,
    features,
    actions,
    locks,
    blocked,
    marks,
    announced,
    cross,
    transfers,
    bonus,
    uncertain,
    verified_marks,
    frozen,
):
    """Reproduce the exact normal-phase whole-share account before scoring folds."""
    name = "nifty500_daily_fresh_entries_2026-12-16.json"
    source = (study.HERE / name).read_bytes()
    if hashlib.sha256(source).hexdigest() != frozen["source_sha256"][name]:
        raise ValueError("EQ chronology long reference does not match its freeze")
    reference = json.loads(source)
    days = panel[-1]
    if reference["window"] != [str(days[0]), str(days[-1])] or reference[
        "sleeve_phases"
    ] != list(rotation.PHASES):
        raise ValueError("EQ chronology long reference dates or phases differ")
    orders = {
        i: rotation.targets(features, i, raw_series=panel[0], peer_relative=True)
        for i in range(0, len(days), 5)
    }
    comparisons = (
        *practical_gates.METRICS,
        "sessions",
        "new_entries",
        "closed_round_trips",
        "fees_inr",
        "turnover_inr",
    )
    result = []
    for bps in frozen["round_trip_bps"]:
        original = next(
            row
            for row in reference["results"]
            if row["bps"] == bps and row["arm"] == "reference"
        )
        curve, fills = matrix_account(
            panel,
            features,
            {},
            orders,
            "breadth_buffer",
            bps,
            frozen["start_inr"],
            actions,
            locks,
            entry_blocked=blocked,
            gap_marks=marks,
            announced_exits=announced,
            reserve_by_rank=True,
            position_transfers=transfers,
            bonus_trade_restrictions=bonus,
            whole_shares=True,
        )
        metrics, _ = summarize(
            panel,
            curve,
            fills,
            bps,
            cross,
            share_actions=actions,
            gap_marks=marks,
            position_transfers=transfers,
            verified_close_marks=verified_marks,
        )
        if (
            not original["valid"]
            or metrics["held_unpriced_sessions"]
            or unresolved_positions_during_replay(
                days, fills, actions, uncertain, transfers
            )
        ):
            raise ValueError(f"EQ chronology long Rank-first unresolved at {bps} bps")
        matches = isclose(
            curve[-1], original["ending_nav_inr"], rel_tol=0, abs_tol=0.01
        ) and all(
            isclose(metrics[key], original["metrics"][key], rel_tol=1e-10, abs_tol=1e-8)
            for key in comparisons
        )
        if not matches and not frozen.get("warmup_archive_digests"):
            raise ValueError(f"EQ chronology did not reproduce Rank-first at {bps} bps")
        check_eq_chronology_fills(fills, verified_marks)
        result.append(
            {
                "bps": bps,
                "ending_nav_inr": curve[-1],
                **{key: metrics[key] for key in comparisons},
                **(
                    {"matches_original": matches}
                    if frozen.get("warmup_archive_digests")
                    else {}
                ),
            }
        )
        if frozen.get("drawdown_attribution"):
            result[-1]["drawdown"] = drawdown_vintages(
                panel, curve, fills, actions, transfers, marks, verified_marks, bps
            )
        if frozen.get("issuer_cap"):
            events = []
            capped, capped_fills = matrix_account(
                panel,
                features,
                {},
                orders,
                "breadth_buffer",
                bps,
                frozen["start_inr"],
                actions,
                locks,
                entry_blocked=blocked,
                gap_marks=marks,
                announced_exits=announced,
                reserve_by_rank=True,
                position_transfers=transfers,
                bonus_trade_restrictions=bonus,
                whole_shares=True,
                issuer_cap_audit=(events, verified_marks),
            )
            check_eq_chronology_fills(capped_fills, verified_marks)
            verify_issuer_cap_fills(days, capped_fills, events)
            yearly = []
            capped_metrics, _ = summarize(
                panel,
                capped,
                capped_fills,
                bps,
                cross,
                share_actions=actions,
                gap_marks=marks,
                position_transfers=transfers,
                audit_rows=yearly,
                verified_close_marks=verified_marks,
            )
            conflicts = unresolved_positions_during_replay(
                days, capped_fills, actions, uncertain, transfers
            )
            valid = not conflicts and not capped_metrics["held_unpriced_sessions"]
            result[-1]["issuer_cap_trial"] = {
                "reference_metrics": metrics,
                "capped_metrics": capped_metrics,
                "capped_valid": valid,
                "capped_unresolved_held_events": conflicts,
                "comparison": practical_gates.compare(capped_metrics, metrics)
                if valid
                else None,
                "reference_recovery": peak_drawdown_recovery(days, curve),
                "capped_recovery": peak_drawdown_recovery(days, capped),
                "reference_clock_episodes": issuer_cap_rebound_evidence(
                    days, curve, capped
                ),
                "reference_dated_regimes": regime_metrics.summarize(
                    days, curve, features[1]
                ),
                "capped_dated_regimes": regime_metrics.summarize(
                    days, capped, features[1]
                ),
                "capped_annual": yearly,
                "reservations": events,
            }
        print(
            f"EQ chronology long Rank-first at {bps} bps, original matched={matches}",
            flush=True,
        )
    return result


def monthly_equal_weight_orders(panel, blocked, locks, announced):
    data, _, _, membership, days = panel
    orders, reviews, completed = {}, {}, set()
    for i, day in enumerate(days):
        month = day.year, day.month
        if month in completed:
            continue
        roster = membership.snapshot_for(day)
        if roster is None:
            continue
        members = roster.members
        disallowed = (
            set(blocked.get(day, ()))
            | set(locks.get(day, ()))
            | set(announced.get(day, ()))
        )
        names = []
        for name in sorted(members & data.keys() - disallowed):
            series = data[name]
            at = series.date_to_idx.get(day)
            if at is not None:
                bar = series.bars[at]
                if isfinite(bar.close) and bar.close > 0 and bar.volume > 0:
                    names.append(name)
        if not names:
            continue
        completed.add(month)
        orders[i] = {"breadth": dict.fromkeys(names, 1 / len(names))}
        reviews[day] = {
            "roster_size": len(members),
            "entry_or_action_blocked": len(members & disallowed),
            "missing_panel_identity": len(members - data.keys() - disallowed),
            "missing_traded_eq_close": len((members & data.keys()) - disallowed)
            - len(names),
            "eligible": len(names),
            "targets_sha256": paper_digest(names),
        }
    return orders, reviews


def equal_weight_account(
    panel,
    orders,
    reviews,
    bps,
    capital,
    actions,
    locks,
    blocked,
    marks,
    announced,
    transfers,
    bonus,
):
    fills, selections = [], []
    with patch.object(precommitted, "plan", buffer.ORIGINAL_PLAN):
        curve, *_ = precommitted.finish_simulation(
            precommitted.simulation_steps(
                panel,
                orders,
                "breadth",
                0,
                bps,
                {},
                fills=fills,
                capital=capital,
                share_actions=actions,
                locked_symbols=locks,
                entry_blocked=blocked,
                gap_marks=marks,
                announced_exits=announced,
                position_transfers=transfers,
                bonus_trade_restrictions=bonus,
                whole_shares=True,
                review_schedule=dict.fromkeys(reviews, 0),
                selection_events=selections,
            )
        )
    days = panel[-1]
    opening_for = dict(zip(days[:-1], days[1:], strict=True))
    reservations = {
        (opening_for[row["review"]], name): qty
        for row in selections
        if row["review"] in opening_for
        for name, qty in row["reserved"].items()
    }
    for day, _, name, side, qty, price, *_ in fills:
        bar = panel[0][name].bars[panel[0][name].date_to_idx[day]]
        if (
            int(qty) != qty
            or qty <= 0
            or price != bar.open
            or name in actions.get(day, {})
            or name in locks.get(day, ())
            or (
                side == "BUY"
                and (
                    qty != reservations.pop((day, name), None)
                    or name in blocked.get(day, ())
                )
            )
        ):
            raise ValueError(
                "equal-weight fill differs from raw EQ open or reservation"
            )
    return curve, fills, selections


def benchmark_action_audit(
    root, panel, calendar, key_by_isin, actions, transfers, uncertain
):
    """Screen base identities as well as names recovered by the expanded panel."""
    symbols = {
        key: (isin, panel[2][key], "EQ")
        for isin, key in key_by_isin.items()
        if key in panel[0]
    }
    _, notices, receipts, audit = match_retained_actions(
        root,
        symbols,
        {isin: panel[0][key].date_to_idx for key, (isin, *_) in symbols.items()},
        calendar,
    )
    undated = {row["symbol"] for row in audit if row["date"] is None}
    uncovered = {int(year) for year, hashes in receipts.items() if not hashes}
    gaps = {}
    for day in panel[-1]:
        gap = set(uncertain.get(day, ())) | undated
        gap.update(
            key
            for key, kind in notices.get(day, {}).items()
            if kind != "dividend"
            and key not in actions.get(day, {})
            and key not in transfers.get(day, {})
        )
        if day.year in uncovered:
            gap.update(symbols)
        if gap:
            gaps[day] = gap
    return gaps, {
        "digest_sets_by_year": receipts,
        "uncovered_years": sorted(uncovered),
        "undated_identifiers": sorted(undated),
    }


def equal_weight_benchmark_results(  # noqa: C901 - matched benchmark and validity checks
    panel,
    actions,
    locks,
    blocked,
    marks,
    announced,
    cross,
    transfers,
    bonus,
    verified_marks,
    coverage,
    frozen,
    reference,
    long_reference,
):
    days = panel[-1]
    end_2025 = date.fromisoformat(reference["last_complete_scored_session"])
    start_2021 = date.fromisoformat(reference["scored_start"])
    tri_path = study.HERE / "official_nifty500_tri.json"
    tri = dict(
        zip(
            days,
            official_nifty500_total_return(days, tri_path, allowed_extra=frozenset()),
            strict=True,
        )
    )
    long_source = json.loads(
        (study.HERE / "nifty500_daily_fresh_entries_2026-12-16.json").read_bytes()
    )
    short_source = frozen["benchmark_controls_native_2021"]
    benchmark_uncertain, action_coverage = frozen["benchmark_action_audit"]
    if (
        short_source["long_reference_parity"] != long_reference
        or short_source["input_audit"] != reference["input_audit"]
        or short_source["fold_coverage"] != reference["fold_coverage"]
    ):
        raise ValueError("frozen short Rank-first input parity failed")
    capital = frozen["start_inr"]
    membership_coverage = {row["day"]: row for row in coverage}
    results = []
    for label, window, native_rows, native_key in (
        ("long", days, long_source["results"], "reference"),
        (
            "2021_through_2025",
            [d for d in days if start_2021 <= d <= end_2025],
            short_source["results"],
            "native",
        ),
    ):
        evaluation = (*panel[:-1], window)
        orders, reviews = monthly_equal_weight_orders(
            evaluation, blocked, locks, announced
        )
        if not orders or (label != "long" and window[0] != start_2021):
            raise ValueError("unavailable equal-weight review calendar")
        index = [tri[day] for day in window]
        if len(index) < 2:
            raise ValueError("insufficient exact TRI coverage")
        tri_metrics = rotation.summary(index, (window[-1] - window[0]).days + 1)
        output = {
            "period": label,
            "window": list(map(str, (window[0], window[-1]))),
            "sessions": len(window),
            "tri": {
                **tri_metrics,
                "first_close": index[0],
                "last_close": index[-1],
                "total_return_pct": 100 * (index[-1] / index[0] - 1),
            },
            "cash": {
                "bps": frozen["round_trip_bps"],
                "cagr": 0.0,
                "dd": 0.0,
                "ending_nav_inr": capital,
                "mean_cash_pct": 100.0,
                "win_rate_pct": None,
                "new_entries": 0,
                "fees_inr": 0.0,
                "turnover_inr": 0.0,
                "excess_cagr_vs_tri_pp": -tri_metrics["cagr"],
            },
            "reviews": [
                {
                    "date": str(day),
                    **audit,
                    "official_lagged_roster": "roster_day"
                    in membership_coverage.get(str(day), {}),
                }
                for day, audit in reviews.items()
            ],
            "accounts": [],
        }
        for bps in frozen["round_trip_bps"]:
            curve, fills, selections = equal_weight_account(
                evaluation,
                orders,
                reviews,
                bps,
                capital,
                actions,
                locks,
                blocked,
                marks,
                announced,
                transfers,
                bonus,
            )
            check_eq_chronology_fills(fills, verified_marks)
            with patch.object(study, "START", window[0]):
                metrics, _ = execution_closeout(
                    evaluation,
                    curve,
                    fills,
                    bps,
                    cross,
                    actions,
                    transfers,
                    marks,
                    verified_marks,
                )
            if curve[0] != capital or curve[1] != capital:
                raise ValueError(
                    "equal-weight account was invested before its first decision close"
                )
            unresolved = unresolved_positions_during_replay(
                window, fills, actions, benchmark_uncertain, transfers
            )
            valid = not unresolved and not metrics["held_unpriced_sessions"]
            saved = next(
                row
                for row in native_rows
                if row["arm"] == native_key and row["bps"] == bps
            )
            native = saved if label == "long" else saved["complete_years"]
            if not native["valid"] or native["metrics"]["sessions"] != len(window):
                raise ValueError("saved native account is invalid or on another window")
            native_metrics = native["metrics"]
            output["accounts"].append(
                {
                    "bps": bps,
                    "native": {
                        **native_metrics,
                        "ending_nav_inr": native["ending_nav_inr"],
                        "excess_cagr_vs_tri_pp": native_metrics["cagr"]
                        - tri_metrics["cagr"],
                    },
                    "equal_weight": {
                        "valid": valid,
                        "diagnostic_metrics": metrics,
                        "ending_nav_inr": curve[-1],
                        "unresolved_held_events": unresolved,
                        "excess_cagr_vs_tri_pp": metrics["cagr"] - tri_metrics["cagr"]
                        if valid
                        else None,
                        "rank_first_excess_cagr_pp": native_metrics["cagr"]
                        - metrics["cagr"]
                        if valid
                        else None,
                        "recovery": peak_drawdown_recovery(window, curve),
                        "fills_sha256": paper_digest(
                            [[str(day), *row] for day, *row in fills]
                        ),
                        "nav_sha256": paper_digest(curve),
                        "review_orders": [
                            {
                                "review": str(row["review"]),
                                "requested_buy_names": len(row["requested"]),
                                "reserved_buy_names": len(row["reserved"]),
                            }
                            for row in selections
                        ],
                    },
                }
            )
            print(f"R1 equal-weight {label} {bps} bps valid={valid}", flush=True)
        results.append(output)
    return {
        "tri_sha256": hashlib.sha256(tri_path.read_bytes()).hexdigest(),
        "sources": frozen["execution_source_sha256"],
        "action_coverage": action_coverage,
        "results": results,
    }


def check_eq_chronology_fills(fills, verified_marks, *, control_exits=False):
    if any(
        name in verified_marks.get(day, {})
        or (
            phase != "OPEN"
            and not (control_exits and phase == "INTRADAY" and side == "SELL")
        )
        for day, phase, name, side, *_ in fills
    ):
        raise ValueError(
            "EQ chronology used a valuation-only bar or invalid fill phase"
        )


DAILY_CHRONOLOGY_NAME = "nifty500_daily_chronology_2021_v1"
DAILY_CHRONOLOGY_CONTROLS = {
    "nifty500_fixed_chronology_freeze_eq_scale_2021_ee6a72de272ba8b2.json": "65be7b8424dc33e9c267cc4743a38c67e0b916666a489020c5d576d8c345179e",
    "nifty500_fixed_chronology_eq_scale_2021_ee6a72de272ba8b2.json": "4c83b965a2dfd9fab46cf00884fedda5015aa6fdc12d0ceb6b19cd31915759ac",
    "nifty500_rank_first_execution_stress_2021_2026-12-17.json": "dd4d32a72fe9c8450391dfbe276ce441661777515aa0d8271ad429f42b358a81",
    "nifty500_rank_first_daily_downside_2026-12-17_v1.json": "9dcc29e42ebcf0294e73c5ac7db5065ee86ed540f195ac045657ba79e6fe2cc1",
}


def freeze_daily_chronology(root):
    """Pin research policy and all reference receipts before constructing score accounts."""
    archived = {}
    for name, digest in DAILY_CHRONOLOGY_CONTROLS.items():
        raw = (study.HERE / name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError(f"daily chronology reference digest changed: {name}")
        archived[name] = json.loads(raw)
    original, reference, stress, downside = archived.values()
    if (
        reference["freeze_sha256"] != next(iter(DAILY_CHRONOLOGY_CONTROLS.values()))
        or retained_2021_warmup(root) != original["warmup_archive_digests"]
        or original["profile"] != PAPER_PROFILE
        or (
            original["development_years"],
            original["validation_years"],
            original["warmup_sessions"],
        )
        != (5, 1, 252)
        or original["round_trip_bps"] != [25, 50]
        or original["start_inr"] != 1_000_000
        or not original["rotation_whole_shares"]
    ):
        raise ValueError(
            "daily chronology requires the original fold policy and eight raw warm-up receipts"
        )
    current = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (
            Path(__file__),
            Path(precommitted.__file__),
            Path(utilization.__file__),
        )
    }
    if current["precommitted.py"] != downside["engine_sha256"]:
        raise ValueError(
            "daily chronology execution engine differs from the frozen daily variants"
        )
    for name, digest in original["source_sha256"].items():
        if (
            name not in current
            and hashlib.sha256((study.HERE / name).read_bytes()).hexdigest() != digest
        ):
            raise ValueError(f"daily chronology original source changed: {name}")
    freeze = {
        "status": reference["status"],
        "sources_sha256": {
            **original["source_sha256"],
            **DAILY_CHRONOLOGY_CONTROLS,
            **current,
        },
        "warmup_archive_digests": original["warmup_archive_digests"],
        "fold_policy": [5, 1, 252],
        "window": [reference["scored_start"], reference["scored_end"]],
        "last_complete_session": reference["last_complete_scored_session"],
        "starting_cash_inr": original["start_inr"],
        "round_trip_bps": original["round_trip_bps"],
        "starting_book": "flat_then_continuous",
        "phase_origin": "corrected_2015_replay_session_index",
        "daily_sleeves": list(rotation.PHASES),
        "native_phase_schedule_sha256": stress["absolute_review_schedule_sha256"],
        "daily_arms": ["daily_plain", "daily_sideways_bear_80"],
        "control_arms": [PAPER_PROFILE, *PROFILES],
        "sideways_bounds_pct_inclusive": [-2, 2],
        "bear_native_weight_multiplier": 0.8,
        "previously_inspected_history": True,
        "genuinely_unseen": False,
    }
    path = study.HERE / f"{DAILY_CHRONOLOGY_NAME}_freeze.json"
    content = json.dumps(freeze, sort_keys=True, indent=2, allow_nan=False) + "\n"
    try:
        with path.open("x") as output:
            output.write(content)
    except FileExistsError:
        if path.read_text() != content:
            raise ValueError(
                "daily chronology freeze exists with different source or policy bytes"
            ) from None
    return {
        **original,
        "daily_chronology": {
            "freeze_sha256": hashlib.sha256(content.encode()).hexdigest(),
            "reference": reference,
            "stress": stress,
        },
    }


def daily_chronology_schedule(days, scored):
    if (
        not scored
        or sorted(set(days)) != list(days)
        or list(scored) != list(days[-len(scored) :])
    ):
        raise ValueError(
            "daily chronology requires a continuous suffix of the absolute replay grid"
        )
    absolute = daily_rank_first_schedule(days)
    return {day: absolute[day] for day in scored}


def verify_daily_chronology_control(actual, expected, native=None):
    differences = sorted(
        key
        for key, value in expected.items()
        if key != "controls" and paper_digest(actual.get(key)) != paper_digest(value)
    )
    if native is not None:
        differences.extend(
            key for key in ("nav_sha256", "fills_sha256") if actual[key] != native[key]
        )
    if differences:
        raise ValueError(
            f"daily chronology control {expected['profile']} at {expected['bps']} bps differs: "
            + ", ".join(differences)
        )


def daily_chronology_account_record(
    panel,
    features,
    curve,
    fills,
    label,
    bps,
    last_full,
    cross,
    actions,
    transfers,
    marks,
    verified_marks,
    uncertain,
):
    days = panel[-1]
    yearly = []
    metrics, _ = summarize(
        panel,
        curve,
        fills,
        bps,
        cross,
        share_actions=actions,
        gap_marks=marks,
        position_transfers=transfers,
        audit_rows=yearly,
        verified_close_marks=verified_marks,
    )
    conflicts = unresolved_positions_during_replay(
        days, fills, actions, uncertain, transfers
    )
    stop = days.index(last_full) + 1
    prefix = [fill for fill in fills if fill[0] <= last_full]
    complete, _ = execution_closeout(
        (*panel[:-1], days[:stop]),
        curve[: stop + 1],
        prefix,
        bps,
        cross,
        actions,
        transfers,
        marks,
        verified_marks,
    )
    historical = unresolved_positions_during_replay(
        days[:stop], prefix, actions, uncertain, transfers
    )
    return {
        "profile": label,
        "bps": bps,
        **metrics,
        "by_fold": yearly[:-1],
        "full_years_only": rotation.summary(
            curve[: stop + 1], (last_full - days[0]).days + 1
        ),
        "peak_drawdown_recovery": peak_drawdown_recovery(days, curve),
        "accounting_valid_for_comparison": not conflicts
        and not metrics["held_unpriced_sessions"],
        "unresolved_held_events": conflicts,
        "dated_regimes": regime_metrics.summarize(days, curve, features[1]),
        "nav_sha256": paper_digest(curve),
        "fills_sha256": paper_digest([[str(day), *row] for day, *row in fills]),
        "ending_nav_inr": curve[-1],
        "net_profit_inr": curve[-1] - curve[0],
        "complete_years": {
            "window": [str(days[0]), str(last_full)],
            "metrics": complete,
            "peak_drawdown_recovery": peak_drawdown_recovery(
                days[:stop], curve[: stop + 1]
            ),
            "ending_nav_inr": curve[stop],
            "net_profit_inr": curve[stop] - curve[0],
            "accounting_valid_for_comparison": not historical
            and not complete["held_unpriced_sessions"],
            "unresolved_held_events": historical,
        },
        "partial_2026": {
            **yearly[-2],
            "peak_drawdown_recovery": peak_drawdown_recovery(days[stop:], curve[stop:]),
        },
    }


def daily_chronology_weights(regime, book, weights, ranking, industries, veto):
    label, _, _, median = regime
    if label == "bear":
        return daily_downside_weights(weights, median)
    if label == "sideways":
        return daily_rank_first_retention(book, ranking, weights, industries, veto)
    return weights


def daily_retrospective_chronology(
    days,
    scored,
    folds,
    first,
    last_full,
    panel,
    features,
    native_orders,
    absolute_phases,
    actions,
    locks,
    blocked,
    marks,
    announced,
    cross,
    transfers,
    bonus,
    uncertain,
    verified_marks,
    report,
    input_audit,
    long_reference,
):
    reference, stress = report["reference"], report["stress"]
    if (
        reference["fold_coverage"] != folds
        or [reference["scored_start"], reference["scored_end"]]
        != [str(first), str(scored[-1])]
        or reference["last_complete_scored_session"] != str(last_full)
        or paper_digest(reference["input_audit"]) != paper_digest(input_audit)
        or paper_digest(reference["long_reference_parity"])
        != paper_digest(long_reference)
        or stress["absolute_review_schedule_sha256"]
        != paper_digest({str(day): phase for day, phase in absolute_phases.items()})
        or stress["review_targets_sha256"] != paper_digest(native_orders)
    ):
        raise ValueError(
            "daily chronology changed fold, warm-up, input, or absolute Rank-first schedule evidence"
        )
    daily_phases = daily_chronology_schedule(days, scored)
    daily_orders, daily_rankings = rank_first_order_provenance(
        features, panel[0], review_indices=range(len(scored))
    )
    if any(daily_orders[i] != target for i, target in native_orders.items()):
        raise ValueError(
            "daily chronology changed native decisions on shared review dates"
        )
    regimes = daily_retention_decision_regimes(features, daily_orders)
    index = {day: i for i, day in enumerate(scored)}

    def weak_sideways(day, book, weights):
        return daily_chronology_weights(
            regimes[day],
            book,
            weights,
            daily_rankings[index[day]],
            features[2],
            set((announced or {}).get(day, ())),
        )

    results = []
    with patch.object(study, "START", first):
        ranks = matrix_rankings(panel, features, actions)
        for bps in (25, 50):
            for label in (
                PAPER_PROFILE,
                *PROFILES,
                "daily_plain",
                "daily_sideways_bear_80",
            ):
                daily = label.startswith("daily_")
                model = label if label in PROFILES else "breadth_buffer"
                plans = [] if daily else None
                curve, fills = matrix_account(
                    panel,
                    features,
                    ranks,
                    daily_orders if daily else native_orders,
                    model,
                    bps,
                    1_000_000,
                    actions,
                    locks,
                    entry_blocked=blocked,
                    gap_marks=marks,
                    announced_exits=announced,
                    reserve_by_rank=True,
                    whole_shares=True,
                    position_transfers=transfers,
                    bonus_trade_restrictions=bonus,
                    review_schedule=daily_phases if daily else absolute_phases,
                    selection_events=plans,
                    rebalance_weights=weak_sideways
                    if label == "daily_sideways_bear_80"
                    else None,
                )
                check_eq_chronology_fills(
                    fills, verified_marks, control_exits=label in PROFILES
                )
                if curve[0] != 1_000_000 or any(fill[0] == first for fill in fills):
                    raise ValueError(f"daily chronology {label} did not start flat")
                row = daily_chronology_account_record(
                    panel,
                    features,
                    curve,
                    fills,
                    label,
                    bps,
                    last_full,
                    cross,
                    actions,
                    transfers,
                    marks,
                    verified_marks,
                    uncertain,
                )
                if daily:
                    row["daily_review_checks"] = audit_daily_rank_first_reviews(
                        scored,
                        daily_phases,
                        panel[0],
                        plans,
                        fills,
                    )
                else:
                    expected = next(
                        r
                        for r in reference["results"]
                        if (r["profile"], r["bps"]) == (label, bps)
                    )
                    native = (
                        next(
                            r
                            for r in stress["results"]
                            if (r["arm"], r["bps"]) == ("native", bps)
                        )
                        if label == PAPER_PROFILE
                        else None
                    )
                    verify_daily_chronology_control(row, expected, native)
                results.append(row)
                print(
                    f"daily chronology {label} at {bps} bps valid={row['accounting_valid_for_comparison']}",
                    flush=True,
                )
    payload = {
        "status": reference["status"],
        "freeze_sha256": report["freeze_sha256"],
        "window": [str(first), str(scored[-1])],
        "last_complete_scored_session": str(last_full),
        "complete_retrospective_years": reference["complete_retrospective_years"],
        "true_unseen_years": 0,
        "required_full_years": reference["required_full_years"],
        "fold_coverage": folds,
        "input_audit": input_audit,
        "long_reference_parity": long_reference,
        "scored_session_sha256": paper_digest(list(map(str, scored))),
        "absolute_five_session_schedule_sha256": stress[
            "absolute_review_schedule_sha256"
        ],
        "absolute_daily_schedule_sha256": paper_digest(
            {str(day): phase for day, phase in daily_phases.items()}
        ),
        "first_five_session_review": stress["first_review"],
        "first_daily_review": [str(first), daily_phases[first]],
        "native_targets_sha256": paper_digest(native_orders),
        "daily_native_targets_sha256": paper_digest(daily_orders),
        "daily_decision_regime_sessions": dict(
            Counter(row[0] for row in regimes.values())
        ),
        "results": results,
    }
    path = study.HERE / f"{DAILY_CHRONOLOGY_NAME}.json"
    content = json.dumps(payload, indent=2, sort_keys=True, allow_nan=False) + "\n"
    try:
        with path.open("x") as output:
            output.write(content)
    except FileExistsError:
        if path.read_text() != content:
            raise ValueError("saved daily chronology differs") from None


def expanded_chronological_accounts(  # noqa: C901 - bounded fold evidence and matched accounts
    panel,
    features,
    actions,
    locks,
    blocked,
    marks,
    announced,
    cross,
    transfers,
    bonus,
    uncertain,
    coverage,
    frozen,
    *,
    verified_marks=None,
    input_audit=None,
    long_reference=None,
):
    days = panel[-1]
    raw = json.loads(
        (study.HERE / "nifty500_pre2015_archive_readiness.json").read_text()
    )
    raw_counts = {
        **raw["admitted_cache_session_count_by_year"],
        **Counter(str(day.year) for day in days),
    }
    folds = fixed_chronological_folds(days, features[1][0], raw_counts, coverage)
    supported = [row for row in folds if row["retrospective_price_supported"]]
    if not supported:
        raise ValueError(
            "no price-supported chronological fold on the corrected archive"
        )
    first = date.fromisoformat(supported[0]["first_scored_candidate"])
    last_full = max(
        date.fromisoformat(row["last_scored_candidate"])
        for row in supported
        if not row["partial_scored_year"]
    )
    scored = [day for day in days if day >= first]
    if len({day.year for day in scored}) != len(supported):
        raise ValueError("chronological interval contains an unsupported interior year")
    window = (*panel[:-1], scored)
    feature_window = (*features[:-1], scored)
    absolute_phases = {
        day: i % 20
        for i, day in enumerate(days)
        if i % 20 in rotation.PHASES and day >= first
    }
    breadth = features[1][4]
    schedule = breadth_review_schedule(
        features[1][0],
        [i for i, day in enumerate(scored) if day in absolute_phases],
        scored,
        breadth,
    )
    orders = {
        i: rotation.targets(feature_window, i, raw_series=panel[0], peer_relative=True)
        for i, day in enumerate(scored)
        if day in absolute_phases
    }
    if frozen["profile"] == PAPER_RISK_PROFILE:
        for i, row in orders.items():
            _, _, current, prior = schedule[scored[i]]
            row["breadth"] = breadth_recovery_weights(row["breadth"], current, prior)
    if daily := frozen.get("daily_chronology"):
        daily_retrospective_chronology(
            days,
            scored,
            folds,
            first,
            last_full,
            window,
            feature_window,
            orders,
            absolute_phases,
            actions,
            locks,
            blocked,
            marks,
            announced,
            cross,
            transfers,
            bonus,
            uncertain,
            verified_marks,
            daily,
            input_audit,
            long_reference,
        )
        return
    if reference := frozen.get("execution_chronology_reference"):
        if (
            reference["fold_coverage"] != folds
            or reference["scored_start"] != str(first)
            or reference["scored_end"] != str(scored[-1])
            or reference["last_complete_scored_session"] != str(last_full)
            or paper_digest(reference["input_audit"]) != paper_digest(input_audit)
            or paper_digest(reference["long_reference_parity"])
            != paper_digest(long_reference)
        ):
            raise ValueError(
                "execution stress changed the frozen 2021 evidence or fold admission"
            )
        if frozen.get("benchmark_controls_native_2021"):
            native_2021 = frozen["benchmark_controls_native_2021"]
            if (
                paper_digest(orders) != native_2021["review_targets_sha256"]
                or [str(scored[0]), str(scored[-1])] != native_2021["window"]
                or paper_digest({str(d): i for d, i in absolute_phases.items()})
                != native_2021["absolute_review_schedule_sha256"]
            ):
                raise ValueError("R1 reconstructed Rank-first orders or timing changed")
            result = equal_weight_benchmark_results(
                panel,
                actions,
                locks,
                blocked,
                marks,
                announced,
                cross,
                transfers,
                bonus,
                verified_marks,
                coverage,
                frozen,
                reference,
                long_reference,
            )
            path = study.HERE / "nifty500_r1_benchmark_controls_2026-12-17.json"
            payload = (
                json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n"
            )
            try:
                with path.open("x") as output:
                    output.write(payload)
            except FileExistsError:
                if path.read_text() != payload:
                    raise ValueError("saved R1 benchmark evidence differs") from None
            return
        chronology = {
            "reference": reference,
            "last_full": last_full,
            "orders": orders,
            "absolute_phases": absolute_phases,
        }
        with patch.object(study, "START", first):
            result = rank_first_execution_durability(
                window,
                feature_window,
                actions,
                locks,
                blocked,
                marks,
                announced,
                cross,
                transfers,
                bonus,
                uncertain,
                verified_marks,
                frozen,
                chronology=chronology,
            )
        result.update(
            status=reference["status"],
            complete_retrospective_years=reference["complete_retrospective_years"],
            true_unseen_years=reference["true_unseen_years"],
            required_full_years=reference["required_full_years"],
            last_complete_scored_session=str(last_full),
            fold_coverage=folds,
            input_audit=input_audit,
            absolute_review_schedule_sha256=paper_digest(
                {str(d): i for d, i in absolute_phases.items()}
            ),
            first_review=[
                str(next(iter(absolute_phases))),
                next(iter(absolute_phases.values())),
            ],
            long_reference_parity=long_reference,
        )
        path = study.HERE / "nifty500_rank_first_execution_stress_2021_2026-12-17.json"
        payload = json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n"
        try:
            with path.open("x") as output:
                output.write(payload)
        except FileExistsError:
            if path.read_text() != payload:
                raise ValueError("saved 2021 execution stress differs") from None
        return
    results = []
    with patch.object(study, "START", first):
        ranks = matrix_rankings(window, feature_window, actions)
        for bps in frozen["round_trip_bps"]:
            for label, model in [
                (frozen["profile"], "breadth_buffer"),
                *((name, name) for name in PROFILES),
            ]:
                curve, fills = matrix_account(
                    window,
                    feature_window,
                    ranks,
                    orders,
                    model,
                    bps,
                    1_000_000,
                    actions,
                    locks,
                    entry_blocked=blocked,
                    gap_marks=marks,
                    announced_exits=announced,
                    reserve_by_rank=True,
                    position_transfers=transfers,
                    bonus_trade_restrictions=bonus,
                    review_schedule=absolute_phases,
                    whole_shares=frozen.get("rotation_whole_shares", False),
                )
                if verified_marks is not None:
                    check_eq_chronology_fills(
                        fills, verified_marks, control_exits=model in PROFILES
                    )
                yearly = []
                metrics, _ = summarize(
                    window,
                    curve,
                    fills,
                    bps,
                    cross,
                    share_actions=actions,
                    gap_marks=marks,
                    position_transfers=transfers,
                    audit_rows=yearly,
                    verified_close_marks=verified_marks,
                )
                conflicts = unresolved_positions_during_replay(
                    scored, fills, actions, uncertain, transfers
                )
                full_curve = curve[: scored.index(last_full) + 2]
                record = {
                    "profile": label,
                    "bps": bps,
                    **metrics,
                    "by_fold": yearly[:-1],
                    "full_years_only": rotation.summary(
                        full_curve, (last_full - first).days + 1
                    ),
                    "peak_drawdown_recovery": peak_drawdown_recovery(scored, curve),
                    "accounting_valid_for_comparison": not conflicts
                    and not metrics["held_unpriced_sessions"],
                    "unresolved_held_events": conflicts,
                }
                if verified_marks is not None:
                    record["dated_regimes"] = regime_metrics.summarize(
                        scored, curve, features[1]
                    )
                results.append(record)
                print(
                    f"retrospective chronology {label} at {bps} bps reconciled",
                    flush=True,
                )
    for row in results:
        if row["profile"] != frozen["profile"]:
            continue
        row["controls"] = {
            control["profile"]: (
                practical_gates.compare(row, control)
                if control["accounting_valid_for_comparison"]
                and row["accounting_valid_for_comparison"]
                else None
            )
            for control in results
            if control["bps"] == row["bps"] and control["profile"] in PROFILES
        }
    suffix = frozen.get("artifact_suffix", "")
    path = study.HERE / f"nifty500_fixed_chronology{suffix}.json"
    payload = (
        json.dumps(
            {
                "status": "RETROSPECTIVE_FIXED_POLICY_INSUFFICIENT_FOR_WALK_FORWARD",
                "freeze_sha256": hashlib.sha256(
                    (
                        study.HERE / f"nifty500_fixed_chronology_freeze{suffix}.json"
                    ).read_bytes()
                ).hexdigest(),
                "scored_start": str(first),
                "last_complete_scored_session": str(last_full),
                "scored_end": str(scored[-1]),
                "complete_retrospective_years": sum(
                    not row["partial_scored_year"] for row in supported
                ),
                "true_unseen_years": 0,
                "required_full_years": 10,
                "fold_coverage": folds,
                "results": results,
                **(
                    {
                        "input_audit": input_audit,
                        "long_reference_parity": long_reference,
                    }
                    if input_audit is not None
                    else {}
                ),
            },
            indent=2,
        )
        + "\n"
    )
    try:
        with path.open("x") as output:
            output.write(payload)
    except FileExistsError:
        if path.read_text() != payload:
            raise ValueError(
                f"existing chronology result differs for this freeze ({path.name})"
            ) from None


def recovered_quote_baseline(  # noqa: C901 - separate date-local identity and event admission with matched comparator
    root,
    raw,
    featured,
    ranks,
    orders,
    lagged,
    base_blocked,
    coverage,
    keys,
    identity,
    actions,
    locks,
    marks,
    announced,
    cross,
    *,
    custody_repair=False,
    selection_trial=False,
    breadth_recovery_trial=False,
    calendar_receipt=None,
    paper_output=None,
    verified_forward=None,
    chronological_policy=None,
    switch_trial=False,
    residual_trial=False,
):
    days = lagged[-1]
    calendar = sorted(identity)
    source = study.HERE / "nifty500_retained_roster_bar_recovery.json"
    universe = {row["isin"] for row in json.loads(source.read_text())["scope"]} - set(
        keys
    )
    custody_ids = (
        {isin for spec in expanded_successor_specs() for isin in spec[1:3]}
        if custody_repair
        else set()
    )
    forward = verified_forward or {}
    warmup_archives = (chronological_policy or {}).get("warmup_archive_digests", {})
    forward_ids = set().union(*(entry["members"].keys() for entry in forward.values()))
    extra_ids = (universe | custody_ids | forward_ids) - set(keys)
    observed = defaultdict(dict)
    be_candidates = (
        defaultdict(dict)
        if residual_trial
        in {
            "timing_be",
            "timing_be_vtl",
            "timing_be_vtl_eq_scale",
            "chronology_eq_scale",
            "signed_volume",
            "correlation",
            "cash_shortfall_retry",
            "new_issuer_retry",
            "retry_uncertainty",
            "daily_only",
            "daily_sideways_retention",
            "daily_downside",
            "daily_switching",
            "daily_company_outcomes",
            "daily_delivery_fee_evidence",
            "daily_delivery_replay",
            "daily_company_outcomes_delivery",
            "daily_issuer_limit",
            "daily_persistence",
            "daily_entry",
            "daily_entry_bear",
        }
        else None
    )
    observed_eq = defaultdict(set)
    prices, receipts, rejected = archived_prices(
        root,
        extra_ids,
        {str(day) for day in days} | warmup_archives.keys(),
        noticed_symbols={},
        observations=observed,
        eq_positive_only=True,
        observe_series=(set(keys) | extra_ids, be_candidates, observed_eq)
        if be_candidates is not None
        else None,
    )
    expected = json.loads((study.HERE / "universe_sources.json").read_text())[
        "archive_digests"
    ]
    if calendar_receipt is not None:
        expected[calendar_receipt["candidate_session"]] = calendar_receipt[
            "candidate_bhavcopy_sha256"
        ]
    expected.update(
        {str(day): entry["bhavcopy_sha256"] for day, entry in forward.items()}
    )
    expected.update(warmup_archives)
    if rejected or {str(day): sha for day, sha in receipts.items()} != expected:
        raise ValueError("extra-identity quote receipts differ from the frozen archive")
    complete = defaultdict(dict)
    by_day = {}
    for day, tickers in observed.items():
        counts = Counter(isin for rows in tickers.values() for isin, _ in rows)
        current = {
            isin
            for rows in tickers.values()
            if len(rows) == 1
            for isin, series in rows
            if isin in extra_ids and series == "EQ" and counts[isin] == 1
        }
        by_day[day] = current
        for isin in current:
            complete[isin][day] = prices[isin][day]
    roster_index = {
        (str(activation), str(report_date), source): ids & universe
        for activation, report_date, source, ids, _ in lagged_official_rosters(
            root, calendar
        )
    }
    dated_rosters = {
        date.fromisoformat(row["day"]): roster_index[
            row["activation"], row["roster_day"], row["source"]
        ]
        for row in coverage
        if "roster_day" in row
    }
    add_by_day = recovered_roster_eligibility(calendar, dated_rosters, by_day)
    admitted = set().union(*add_by_day.values())
    support = admitted | ((custody_ids | forward_ids) - set(keys))
    key_by_isin = {**keys, **dict(zip(support, support, strict=True))}
    symbols = {isin: (isin, "Unclassified", "EQ") for isin in support}
    added_actions, unresolved, revisions, event_audit = match_retained_actions(
        root, symbols, complete, calendar
    )
    undated = {row["symbol"] for row in event_audit if row["date"] is None}
    no_action_archive = {
        int(year) for year, records in revisions.items() if not records
    }
    uncertain = {
        day: {
            isin
            for isin, reason in unresolved.get(day, {}).items()
            if reason != "dividend"
        }
        | (admitted if day.year in no_action_archive else undated)
        for day in days
    }
    combined_actions = {day: dict(changes) for day, changes in actions.items()}
    for day, changes in added_actions.items():
        combined_actions.setdefault(day, {}).update(changes)
    extra_prices = {
        isin: study.w.prepare_symbol_series(list(complete[isin].values()))
        for isin in support
    }
    data = {**lagged[0], **extra_prices}
    sectors = {**lagged[2], **dict.fromkeys(support, "Unclassified")}
    snapshots = {
        day: SimpleNamespace(
            members=lagged[3].snapshot_for(day).members | add_by_day.get(day, set())
        )
        for day in cross[0]
    }
    for day, entry in forward.items():
        snapshots[day] = SimpleNamespace(
            members=frozenset(key_by_isin[isin] for isin in entry["members"])
        )
    expanded = (
        data,
        lagged[1],
        sectors,
        SimpleNamespace(snapshot_for=snapshots.get),
        days,
    )
    blocked = {day: base_blocked[day] | (support - add_by_day[day]) for day in days}
    for day in forward:
        blocked[day] = data.keys() - snapshots[day].members
    marks_extra = historical_gap_marks(extra_prices, days)
    expanded_marks = defaultdict(
        dict, {day: {**marks.get(day, {}), **marks_extra.get(day, {})} for day in days}
    )
    transfers, action_locks, _ = dixon_successor_evidence(
        root, keys, lagged, actions, locks
    )
    irctc, action_locks, _ = irctc_successor_evidence(
        root, keys, lagged, actions, action_locks
    )
    transfers.update(irctc)
    bonus, custody_evidence = (
        apply_expanded_custody_evidence(
            root,
            key_by_isin,
            data,
            combined_actions,
            action_locks,
            transfers,
            uncertain,
        )
        if custody_repair
        else (None, [])
    )
    if forward:
        apply_paper_forward_actions(
            forward,
            identity,
            data,
            key_by_isin,
            combined_actions,
            uncertain,
            action_locks,
        )
    # The override changes only the affected key's ex-date scale. Rebuild those
    # features as needed without stitching a predecessor into eligibility history.
    changed_keys = support | (
        {key_by_isin[isin] for isin in custody_ids} if custody_repair else set()
    )
    changed_prices = {name: data[name] for name in changed_keys}
    changed_features = causal_feature_panel(
        (changed_prices, lagged[1], sectors, lagged[3], days),
        combined_actions,
        compute_cross=False,
    )[0]
    features = membership_cross_section(
        ({**featured[0], **changed_features}, featured[1], sectors, expanded[3], days)
    )
    if breadth_recovery_trial:
        expanded_breadth_recovery_accounts(
            expanded,
            features,
            ranks,
            orders,
            combined_actions,
            action_locks,
            blocked,
            expanded_marks,
            announced,
            cross,
            transfers,
            bonus,
            uncertain,
            restored=calendar_receipt is not None,
        )
        return
    if calendar_receipt is not None:
        if residual_trial in {
            "timing",
            "timing_unpriced",
            "timing_be",
            "timing_be_vtl",
            "timing_be_vtl_eq_scale",
            "chronology_eq_scale",
            "signed_volume",
            "correlation",
            "cash_shortfall_retry",
            "new_issuer_retry",
            "retry_uncertainty",
            "daily_only",
            "daily_sideways_retention",
            "daily_downside",
            "daily_switching",
            "daily_company_outcomes",
            "daily_delivery_fee_evidence",
            "daily_delivery_replay",
            "daily_company_outcomes_delivery",
            "daily_issuer_limit",
            "daily_persistence",
            "daily_entry",
            "daily_entry_bear",
        }:
            be_audit = successor_audit = feature_scale_audit = None
            scale_across_gaps = residual_trial in {
                "timing_be_vtl_eq_scale",
                "chronology_eq_scale",
                "signed_volume",
                "correlation",
                "cash_shortfall_retry",
                "new_issuer_retry",
                "retry_uncertainty",
                "daily_only",
                "daily_sideways_retention",
                "daily_downside",
                "daily_switching",
                "daily_company_outcomes",
                "daily_delivery_fee_evidence",
                "daily_delivery_replay",
                "daily_company_outcomes_delivery",
                "daily_issuer_limit",
                "daily_persistence",
                "daily_entry",
                "daily_entry_bear",
            }
            if be_candidates is not None:
                expanded, features, removed, projected = timing_eq_feature_panel(
                    expanded,
                    features,
                    key_by_isin,
                    observed_eq,
                    combined_actions,
                    scale_across_gaps=scale_across_gaps,
                )
                if scale_across_gaps:
                    feature_scale_audit = {
                        "feature_only_action_projections": projected,
                        "removed_bar_action_intersections": [
                            {
                                "symbol": name,
                                "effective_session": str(d),
                                "factor": combined_actions[d][name],
                            }
                            for name, dropped in sorted(removed.items())
                            for d in dropped
                            if name in combined_actions.get(d, {})
                        ],
                    }
                if feature_scale_audit is not None:
                    print(
                        f"EQ feature repair: {len(feature_scale_audit['removed_bar_action_intersections'])} booked action intersections, "
                        f"{len(projected)} projected to a first retained EQ close",
                        flush=True,
                    )
                data = expanded[0]
                generated = historical_gap_marks(
                    {key: data[key] for key in removed if key in data}, days
                )
                expanded_marks = {
                    day: {**generated.get(day, {}), **expanded_marks.get(day, {})}
                    for day in days
                }
                be_audit = (
                    *timing_be_valuation_marks(data, key_by_isin, be_candidates, days),
                    removed,
                )
            if residual_trial in {
                "timing_be_vtl",
                "timing_be_vtl_eq_scale",
                "chronology_eq_scale",
                "signed_volume",
                "correlation",
                "cash_shortfall_retry",
                "new_issuer_retry",
                "retry_uncertainty",
                "daily_only",
                "daily_sideways_retention",
                "daily_downside",
                "daily_switching",
                "daily_company_outcomes",
                "daily_delivery_fee_evidence",
                "daily_delivery_replay",
                "daily_company_outcomes_delivery",
                "daily_issuer_limit",
                "daily_persistence",
                "daily_entry",
                "daily_entry_bear",
            }:
                custody, action_locks, evidence = vtl_successor_evidence(
                    root,
                    key_by_isin,
                    expanded,
                    combined_actions,
                    action_locks,
                )
                for day, mapping in custody.items():
                    if transfers.get(day, {}).keys() & mapping.keys():
                        raise ValueError("duplicate VTL custody booking")
                    transfers.setdefault(day, {}).update(mapping)
                    old, new = next(iter(mapping.items()))
                successor_audit = (old, new, evidence)
            if residual_trial == "chronology_eq_scale":
                be_marks = be_audit[0]
                merged = {
                    day: {**expanded_marks.get(day, {}), **be_marks.get(day, {})}
                    for day in days
                }
                if chronological_policy.get("execution_durability"):
                    payload = rank_first_execution_durability(
                        expanded,
                        features,
                        combined_actions,
                        action_locks,
                        blocked,
                        merged,
                        announced,
                        cross,
                        transfers,
                        bonus,
                        uncertain,
                        be_marks,
                        chronological_policy,
                    )
                    path = (
                        study.HERE
                        / "nifty500_rank_first_execution_durability_2026-12-17.json"
                    )
                    content = (
                        json.dumps(payload, indent=2, sort_keys=True, allow_nan=False)
                        + "\n"
                    )
                    try:
                        with path.open("x") as output:
                            output.write(content)
                    except FileExistsError:
                        if path.read_text() != content:
                            raise ValueError(
                                "saved execution durability study differs"
                            ) from None
                    return
                if any(
                    chronological_policy.get(flag)
                    for flag in (
                        "issuer_cap_daily",
                        "issuer_cap_trend",
                        "issuer_cap_replacements",
                    )
                ):
                    trend_trial = chronological_policy.get("issuer_cap_trend")
                    replacement_trial = chronological_policy.get(
                        "issuer_cap_replacements"
                    )
                    path = study.HERE / (
                        "nifty500_rank_first_issuer_cap_replacements_2026-12-17.json"
                        if replacement_trial
                        else "nifty500_rank_first_issuer_cap_trend_2026-12-17.json"
                        if trend_trial
                        else "nifty500_rank_first_issuer_cap_daily_2026-12-17.json"
                    )
                    results = issuer_cap_interaction_accounts(
                        expanded,
                        features,
                        combined_actions,
                        action_locks,
                        blocked,
                        merged,
                        announced,
                        cross,
                        transfers,
                        bonus,
                        uncertain,
                        be_marks,
                        chronological_policy,
                    )
                    payload = (
                        json.dumps(
                            {
                                "window": [str(days[0]), str(days[-1])],
                                "sleeve_phases": rotation.PHASES,
                                "issuer_cap_pct": 5,
                                "start_inr": chronological_policy["start_inr"],
                                "source_sha256": chronological_policy["source_sha256"],
                                "results": results,
                                **(
                                    {
                                        "rule": "cap nonpositive or missing own 20-session EQ close return; native reviews only"
                                    }
                                    if trend_trial
                                    else {
                                        "rule": "one next-ranked unheld replacement per fully issuer-capped new sleeve position at its frozen decision close"
                                    }
                                    if replacement_trial
                                    else {}
                                ),
                            },
                            indent=2,
                            sort_keys=True,
                            allow_nan=False,
                        )
                        + "\n"
                    )
                    try:
                        with path.open("x") as output:
                            output.write(payload)
                    except FileExistsError:
                        if path.read_text() != payload:
                            raise ValueError(
                                f"saved research evidence differs: {path.name}"
                            ) from None
                    return
                long_reference = verified_eq_long_reference(
                    expanded,
                    features,
                    combined_actions,
                    action_locks,
                    blocked,
                    merged,
                    announced,
                    cross,
                    transfers,
                    bonus,
                    uncertain,
                    be_marks,
                    chronological_policy,
                )
                if chronological_policy.get(
                    "drawdown_attribution"
                ) or chronological_policy.get("issuer_cap"):
                    cap_trial = chronological_policy.get("issuer_cap")
                    path = study.HERE / (
                        "nifty500_rank_first_issuer_cap_2026-12-17.json"
                        if cap_trial
                        else "nifty500_rank_first_drawdown_attribution_2026-12-16.json"
                    )
                    payload = (
                        json.dumps(
                            {
                                "window": [str(days[0]), str(days[-1])],
                                "source_sha256": chronological_policy["source_sha256"],
                                "results": long_reference,
                                **(
                                    {
                                        "issuer_cap_pct": 5,
                                        "profile": PAPER_PROFILE,
                                        "sleeve_phases": rotation.PHASES,
                                        "start_inr": chronological_policy["start_inr"],
                                    }
                                    if cap_trial
                                    else {}
                                ),
                            },
                            indent=2,
                            allow_nan=False,
                            sort_keys=True,
                        )
                        + "\n"
                    )
                    try:
                        with path.open("x") as output:
                            output.write(payload)
                    except FileExistsError:
                        if path.read_text() != payload:
                            raise ValueError(
                                f"saved research evidence differs: {path.name}"
                            ) from None
                    return
                if chronological_policy.get("benchmark_controls_native_2021"):
                    chronological_policy["benchmark_action_audit"] = (
                        benchmark_action_audit(
                            root,
                            expanded,
                            features[1][0],
                            key_by_isin,
                            combined_actions,
                            transfers,
                            uncertain,
                        )
                    )
                expanded_chronological_accounts(
                    expanded,
                    features,
                    combined_actions,
                    action_locks,
                    blocked,
                    merged,
                    announced,
                    cross,
                    transfers,
                    bonus,
                    uncertain,
                    coverage,
                    chronological_policy,
                    verified_marks=be_marks,
                    input_audit={
                        "features": feature_scale_audit,
                        "be_mark_sessions": len(be_marks),
                        "be_marks": sum(map(len, be_marks.values())),
                        "vtl_transfer": successor_audit,
                        **(
                            {
                                "added_warmup": chronology_warmup_evidence(
                                    expanded, features, warmup_archives
                                )
                            }
                            if warmup_archives
                            else {}
                        ),
                    },
                    long_reference=long_reference,
                )
                return
            if residual_trial in {
                "signed_volume",
                "correlation",
                "cash_shortfall_retry",
                "new_issuer_retry",
                "retry_uncertainty",
                "daily_only",
                "daily_sideways_retention",
                "daily_downside",
                "daily_switching",
                "daily_company_outcomes",
                "daily_delivery_fee_evidence",
                "daily_delivery_replay",
                "daily_company_outcomes_delivery",
                "daily_issuer_limit",
                "daily_persistence",
                "daily_entry",
                "daily_entry_bear",
            }:
                be_marks = be_audit[0]
                merged = {
                    day: {**expanded_marks.get(day, {}), **be_marks.get(day, {})}
                    for day in days
                }
                if residual_trial in {"daily_issuer_limit", "daily_persistence"}:
                    expanded_rank_first_daily_issuer_limit(
                        expanded,
                        features,
                        combined_actions,
                        action_locks,
                        blocked,
                        merged,
                        announced,
                        cross,
                        transfers,
                        bonus,
                        uncertain,
                        be_marks,
                        dated_retry_issuer_lookup(expanded[0], key_by_isin),
                        persistence=residual_trial == "daily_persistence",
                    )
                elif residual_trial in {
                    "daily_only",
                    "daily_sideways_retention",
                    "daily_downside",
                    "daily_switching",
                    "daily_company_outcomes",
                    "daily_delivery_fee_evidence",
                    "daily_delivery_replay",
                    "daily_company_outcomes_delivery",
                }:
                    company_context = None
                    fee_context = None
                    quoted_keys = {
                        isin: name
                        for isin, name in key_by_isin.items()
                        if name in expanded[0]
                    }
                    if residual_trial in {
                        "daily_delivery_fee_evidence",
                        "daily_delivery_replay",
                        "daily_company_outcomes_delivery",
                    }:
                        fee_context = {
                            "root": root,
                            "security_ids": {
                                name: isin for isin, name in quoted_keys.items()
                            },
                        }
                        if len(fee_context["security_ids"]) != len(quoted_keys):
                            raise ValueError(
                                "delivery evidence has ambiguous stable security identities"
                            )
                    if residual_trial in {
                        "daily_company_outcomes",
                        "daily_company_outcomes_delivery",
                    }:
                        unsafe, dividends, sources = switch_action_evidence(
                            root,
                            expanded,
                            features[1][0],
                            quoted_keys,
                            combined_actions,
                            action_locks,
                            announced,
                            transfers,
                            uncertain,
                            bonus,
                        )
                        company_context = {
                            "lookup": dated_retry_issuer_lookup(
                                expanded[0], quoted_keys
                            ),
                            "unsafe": unsafe,
                            "dividends": dividends,
                            "source_counts": {
                                str(year): len(receipts)
                                for year, receipts in sources.items()
                            },
                        }
                    run_daily = (
                        partial(delivery_costs.run_study, sys.modules[__name__])
                        if residual_trial == "daily_delivery_replay"
                        else expanded_rank_first_daily_only
                    )
                    run_daily(
                        expanded,
                        features,
                        combined_actions,
                        action_locks,
                        blocked,
                        merged,
                        announced,
                        cross,
                        transfers,
                        bonus,
                        uncertain,
                        be_marks,
                        sideways_trial=residual_trial == "daily_sideways_retention",
                        downside_trial=residual_trial == "daily_downside",
                        switching_lookup=dated_retry_issuer_lookup(
                            expanded[0], key_by_isin
                        )
                        if residual_trial == "daily_switching"
                        else None,
                        company_context=company_context,
                        fee_context=fee_context,
                    )
                elif residual_trial in {
                    "cash_shortfall_retry",
                    "new_issuer_retry",
                    "retry_uncertainty",
                }:
                    expanded_cash_shortfall_retry(
                        expanded,
                        features,
                        combined_actions,
                        action_locks,
                        blocked,
                        merged,
                        announced,
                        cross,
                        transfers,
                        bonus,
                        uncertain,
                        be_marks,
                        restricted_issuer_lookup=(
                            dated_retry_issuer_lookup(expanded[0], key_by_isin)
                            if residual_trial != "cash_shortfall_retry"
                            else None
                        ),
                        uncertainty=residual_trial == "retry_uncertainty",
                    )
                elif residual_trial in {"daily_entry", "daily_entry_bear"}:
                    expanded_daily_fresh_entries(
                        expanded,
                        features,
                        ranks,
                        combined_actions,
                        action_locks,
                        blocked,
                        merged,
                        announced,
                        cross,
                        transfers,
                        bonus,
                        uncertain,
                        be_marks,
                        bear_trial=residual_trial == "daily_entry_bear",
                    )
                else:
                    expanded_volume_confirmation(
                        expanded,
                        features,
                        ranks,
                        combined_actions,
                        action_locks,
                        blocked,
                        merged,
                        announced,
                        cross,
                        transfers,
                        bonus,
                        uncertain,
                        calendar_receipt,
                        be_marks,
                        correlation_uncertain=(
                            {
                                day: {
                                    name
                                    for name, reason in affected.items()
                                    if reason != "dividend"
                                    and name in uncertain.get(day, ())
                                }
                                for day, affected in unresolved.items()
                            }
                            if residual_trial == "correlation"
                            else None
                        ),
                    )
                return
            expanded_timing_robustness(
                expanded,
                features,
                ranks,
                combined_actions,
                action_locks,
                blocked,
                expanded_marks,
                announced,
                cross,
                transfers,
                bonus,
                uncertain,
                calendar_receipt,
                unpriced_only=residual_trial == "timing_unpriced",
                be_audit=be_audit,
                successor_audit=successor_audit,
                feature_scale_audit=feature_scale_audit,
            )
            return
        if residual_trial == "volatility":
            expanded_volatility_diagnostic(
                root,
                expanded,
                features,
                key_by_isin,
                combined_actions,
                action_locks,
                blocked,
                announced,
                cross,
                calendar_receipt,
            )
            return
        if residual_trial:
            expanded_market_residual_diagnostic(
                root,
                expanded,
                features,
                key_by_isin,
                combined_actions,
                action_locks,
                blocked,
                announced,
                cross,
                calendar_receipt,
            )
            return
        if switch_trial:
            expanded_switch_accounts(
                root,
                expanded,
                features,
                ranks,
                combined_actions,
                action_locks,
                blocked,
                expanded_marks,
                announced,
                cross,
                transfers,
                bonus,
                uncertain,
                calendar_receipt,
                key_by_isin,
            )
            return
        if chronological_policy is not None:
            expanded_chronological_accounts(
                expanded,
                features,
                combined_actions,
                action_locks,
                blocked,
                expanded_marks,
                announced,
                cross,
                transfers,
                bonus,
                uncertain,
                coverage,
                chronological_policy,
            )
            return
        if paper_output is not None:
            directory, following = paper_output
            expanded_paper_replay(
                expanded,
                features,
                ranks,
                combined_actions,
                action_locks,
                blocked,
                expanded_marks,
                announced,
                cross,
                transfers,
                bonus,
                uncertain,
                calendar_receipt,
                directory,
                following,
                forward,
                key_by_isin,
            )
            return
        expanded_calendar_accounts(
            expanded,
            features,
            ranks,
            identity,
            combined_actions,
            action_locks,
            blocked,
            expanded_marks,
            announced,
            cross,
            transfers,
            bonus,
            uncertain,
            coverage,
            calendar_receipt,
        )
        return
    if selection_trial:
        expanded_selection_accounts(
            root,
            expanded,
            features,
            ranks,
            orders,
            identity,
            key_by_isin,
            combined_actions,
            action_locks,
            blocked,
            expanded_marks,
            announced,
            cross,
            transfers,
            bonus,
            uncertain,
        )
        return
    targets = {
        i: rotation.targets(features, i, raw_series=data, peer_relative=True)
        for i in orders
    }
    baseline_source = study.HERE / "nifty500_irctc_corrected_profile_matrix.json"
    baseline = {
        r["bps"]: r
        for r in json.loads(baseline_source.read_text())["results"]
        if r["profile"] == "industry_rank_first"
    }
    results = []
    for bps in (25, 50):
        curve, fills = matrix_account(
            expanded,
            features,
            ranks,
            targets,
            "breadth_buffer",
            bps,
            1_000_000,
            combined_actions,
            action_locks,
            entry_blocked=blocked,
            gap_marks=expanded_marks,
            announced_exits=announced,
            reserve_by_rank=True,
            position_transfers=transfers,
            bonus_trade_restrictions=bonus,
        )
        metrics, _ = summarize(
            expanded,
            curve,
            fills,
            bps,
            cross,
            share_actions=combined_actions,
            gap_marks=expanded_marks,
            position_transfers=transfers,
        )
        conflicts = unresolved_positions_during_replay(
            days, fills, combined_actions, uncertain, transfers
        )
        valid = not conflicts and not metrics["held_unpriced_sessions"]
        results.append(
            {
                "bps": bps,
                "ending_nav_inr": curve[-1],
                **metrics,
                "comparison_to_frozen_corrected_lagged": practical_gates.compare(
                    metrics, baseline[bps]
                )
                if valid
                else None,
                "accounting_valid_for_comparison": valid,
                "unresolved_held_events": conflicts,
                "admitted_security_buy_fills": dict(
                    Counter(
                        name
                        for _, _, name, side, _, _, _, _ in fills
                        if side == "BUY" and name in admitted
                    )
                ),
            }
        )
        print(
            f"date-local recovered quote baseline at {bps} bps reconciled", flush=True
        )
    artifact = (
        "nifty500_recovered_successor_baseline.json"
        if custody_repair
        else "nifty500_recovered_quote_baseline.json"
    )
    (study.HERE / artifact).write_text(
        json.dumps(
            {
                "window": [str(days[0]), str(days[-1])],
                "starting_capital_inr": 1_000_000,
                "date_local_admitted_isins": sorted(admitted),
                "added_eligible_name_sessions": sum(
                    len(names) for names in add_by_day.values()
                ),
                "source_roster_identity_census": len(universe),
                "known_nondividend_event_exceptions": sum(map(len, uncertain.values())),
                "frozen_reference_sha256": hashlib.sha256(
                    baseline_source.read_bytes()
                ).hexdigest(),
                "custody_evidence": custody_evidence,
                "custody_only_isins": sorted(support - admitted),
                "results": results,
            },
            indent=2,
        )
        + "\n"
    )


def price_outcome_mark_20(
    panel, i, name, blocked, locks, announced, action_days, undated
):
    data, _, _, _, days = panel
    window = days[i + 1 : i + 21]
    if len(window) != 20:
        return "right_censored", None
    if name in blocked.get(window[0], ()):
        return "entry_ineligible", None
    if name in undated or any(
        name in action_days.get(day, ())
        or name in locks.get(day, ())
        or name in announced.get(day, ())
        for day in window
    ):
        return "action_or_exit_uncertain", None
    series = data[name]
    if any(day not in series.date_to_idx for day in window):
        return "incomplete_price_path", None
    prior_price = series.bars[series.date_to_idx[days[i]]].close
    entry_price = series.bars[series.date_to_idx[window[0]]].open
    if entry_price > prior_price * 1.03:
        return "next_open_above_limit", None
    exit_price = series.bars[series.date_to_idx[window[-1]]].close
    return "observed", exit_price / entry_price


def calibration_forecasts(cohorts, bps):  # noqa: C901 - strict cohort expiry and paired estimation
    """Yield matched stratified and pooled forecasts using only strict maturity prefixes."""
    fee = bps / 20_000
    pending = deque()
    pooled = [0, 0, 0.0, 0.0, 0]
    groups = defaultdict(lambda: [0, 0, 0.0, 0.0, 0])

    def add(stats, payoffs):
        if payoffs:
            positives = [v for v in payoffs if v > 0]
            stats[0] += len(payoffs)
            stats[1] += len(positives)
            stats[2] += sum(positives)
            stats[3] += sum(v for v in payoffs if v <= 0)
            stats[4] += 1

    def estimate(stats):
        count, wins, gains, losses, dates = stats
        if count < 100 or dates < 10:
            return None
        probability = wins / count
        mean_gain = gains / wins if wins else 0.0
        mean_loss = losses / (count - wins) if wins < count else 0.0
        return probability, probability * mean_gain + (1 - probability) * mean_loss

    previous = -1
    for i, rows in cohorts:
        if i <= previous:
            raise ValueError("calibration reviews must strictly increase")
        previous = i
        while pending and pending[0][0] < i:
            _, matured = pending.popleft()
            grouped = defaultdict(list)
            for key, payoff in matured:
                grouped[key].append(payoff)
            add(pooled, [value for _, value in matured])
            for key, payoffs in grouped.items():
                add(groups[key], payoffs)
        base = estimate(pooled)
        matured = []
        for row in rows:
            key = row["regime"], row["quintile"]
            stratified = estimate(groups[key])
            gross = row["gross"]
            payoff = (
                100 * (gross * (1 - fee) / (1 + fee) - 1) if gross is not None else None
            )
            if payoff is not None:
                matured.append((key, payoff))
            yield row, stratified or base, base, payoff, stratified is None
        pending.append((i + 20, matured))


def calibration_summary(scored, as_of):
    stratified_rows, pooled_rows = [], []
    selected = defaultdict(list)
    payoff_errors = defaultdict(list)
    for row, stratified, pooled, payoff in scored:
        for label, estimate, output in (
            ("stratified", stratified, stratified_rows),
            ("pooled", pooled, pooled_rows),
        ):
            probability, expectation = estimate
            output.append(
                {
                    "id": row["id"],
                    "forecast_at": row["forecast_at"],
                    "outcome_at": row["outcome_at"],
                    "probability": probability,
                    "outcome": int(payoff > 0),
                }
            )
            payoff_errors[label].append(abs(expectation - payoff))
            if expectation > 0:
                selected[label].append((expectation, payoff))
    metrics = {
        name: {
            **probability_measurement.evaluate(rows, as_of),
            "payoff_mean_absolute_error_pp": statistics.mean(payoff_errors[name])
            if rows
            else None,
            "positive_payoff_forecasts": len(selected[name]),
            "mean_expected_positive_payoff_pct": statistics.mean(
                v[0] for v in selected[name]
            )
            if selected[name]
            else None,
            "mean_realized_positive_payoff_pct": statistics.mean(
                v[1] for v in selected[name]
            )
            if selected[name]
            else None,
        }
        for name, rows in (("stratified", stratified_rows), ("pooled", pooled_rows))
    }
    a, b = metrics["stratified"], metrics["pooled"]
    return {
        **metrics,
        "brier_reduction": b["brier"] - a["brier"] if scored else None,
        "positive_payoff_lift_pp": a["mean_realized_positive_payoff_pct"]
        - b["mean_realized_positive_payoff_pct"]
        if selected["stratified"] and selected["pooled"]
        else None,
    }


def shortlist_calibration_audit(source, out):  # noqa: C901 - stratified and pooled retrospective measurement
    raw = source.read_bytes()
    evidence = json.loads(raw)
    if (
        evidence["baseline_sha256"] != SWITCH_REFERENCE_SHA256
        or len(evidence["reviews"]) != 593
    ):
        raise ValueError("calibration requires the frozen restored shortlist timeline")
    ist = timezone(timedelta(hours=5, minutes=30))
    as_of = datetime.combine(
        date.fromisoformat(evidence["window"][-1]), time(15, 30), tzinfo=ist
    )
    reports = []
    for arm in ("raw", "volatility"):
        groups, counts = [], Counter()
        for i, review in enumerate(evidence["reviews"]):
            day = date.fromisoformat(review["review"])
            cohort = []
            for slot in review["shortlist_slots"]:
                if slot["arm"] != arm:
                    continue
                if slot["review"] != review["review"] or not 1 <= slot["rank"] <= 10:
                    raise ValueError(
                        "calibration shortlist slot timing or rank mismatch"
                    )
                outcome_date = slot["outcome_session"]
                gross = slot["gross"]
                if (slot["status"] == "observed") != (
                    gross is not None and outcome_date is not None
                ):
                    raise ValueError(
                        "calibration outcome status and gross are inconsistent"
                    )
                if slot["status"] != "observed" and (
                    gross is not None or outcome_date is not None
                ):
                    raise ValueError(
                        "unscored calibration candidate carries an outcome"
                    )
                if gross is not None and (
                    not isfinite(gross)
                    or gross <= 0
                    or outcome_date != review["maturity"]
                    or not review["review"]
                    < slot["entry_session"]
                    <= outcome_date
                    <= evidence["window"][-1]
                ):
                    raise ValueError(
                        "calibration only accepts positive finite observed gross ratios at the fixed maturity"
                    )
                counts[slot["status"]] += 1
                forecast = datetime.combine(day, time(15, 30), tzinfo=ist)
                outcome = (
                    datetime.combine(
                        date.fromisoformat(outcome_date), time(15, 30), tzinfo=ist
                    )
                    if outcome_date
                    else None
                )
                cohort.append(
                    {
                        "id": f"{arm}:{day}:{slot['rank']}:{slot['name']}",
                        "quintile": (slot["rank"] - 1) // 2,
                        "regime": slot["regime"],
                        "gross": gross,
                        "forecast_at": forecast.isoformat(),
                        "outcome_at": outcome.isoformat() if outcome else None,
                    }
                )
            if len(cohort) != 10:
                raise ValueError(
                    "calibration requires ten retained slots per arm and review"
                )
            groups.append((i * 5, cohort))
        for bps in (25, 50):
            scored, backoffs = defaultdict(list), Counter()
            for row, detailed, pooled, payoff, backoff in calibration_forecasts(
                groups, bps
            ):
                if pooled is None or payoff is None:
                    continue
                scopes = [
                    ("all", "all"),
                    ("year", row["forecast_at"][:4]),
                    ("probability_tenths", str(min(int(detailed[0] * 10), 9))),
                ]
                if row["outcome_at"][:4] <= "2025":
                    scopes.append(("sensitivity", "matured_through_2025"))
                for scope in scopes:
                    scored[scope].append((row, detailed, pooled, payoff))
                    backoffs[scope] += backoff
            sections = []
            for (dimension, group), rows in sorted(scored.items()):
                sections.append(
                    {
                        "dimension": dimension,
                        "group": group,
                        "backoff": backoffs[dimension, group],
                        "mean_stratified_probability": statistics.mean(
                            x[1][0] for x in rows
                        ),
                        "mean_pooled_probability": statistics.mean(
                            x[2][0] for x in rows
                        ),
                        "observed_frequency": statistics.mean(x[3] > 0 for x in rows),
                        "constant_50pct_brier": 0.25,
                        **calibration_summary(rows, as_of),
                    }
                )
            reports.append(
                {
                    "arm": arm,
                    "bps": bps,
                    "status_counts": dict(counts),
                    "first_forecast_burn_in_observed": counts["observed"]
                    - len(scored["all", "all"]),
                    "sections": sections,
                }
            )
    payload = (
        json.dumps(
            {
                "source_sha256": hashlib.sha256(raw).hexdigest(),
                "source": source.name,
                "window": evidence["window"],
                "reviews": len(evidence["reviews"]),
                "method": "prior_matured_rank_slot_and_regime_vs_pooled",
                "reports": reports,
            },
            indent=2,
            allow_nan=False,
        )
        + "\n"
    )
    try:
        with out.open("x") as stream:
            stream.write(payload)
    except FileExistsError:
        if out.read_text() != payload:
            raise ValueError(
                "saved shortlist calibration differs from this evaluation"
            ) from None


def calibration_candidate_accounts(  # noqa: C901 - candidate outcomes and matching evaluation slices
    root,
    lagged,
    features,
    orders,
    symbols,
    identity,
    blocked,
    actions,
    locks,
    announced,
    cross,
):
    days = lagged[-1]
    ist = timezone(timedelta(hours=5, minutes=30))
    _, unresolved, action_sources, notices = match_retained_actions(
        root,
        symbols,
        {
            isin: lagged[0][name].date_to_idx
            for name, (isin, _label, _series) in symbols.items()
        },
        sorted(identity),
    )
    action_days = {
        day: set(actions.get(day, {})) | set(unresolved.get(day, {})) for day in days
    }
    undated = {row["symbol"] for row in notices if row["date"] is None}
    cohorts, status_counts = [], Counter()
    action_missing_years = {
        int(year) for year, revisions in action_sources.items() if not revisions
    }
    for i in orders:
        day = days[i]
        regime = regime_name(day, cross)
        candidates = {}

        def capture(key, momentum, sectors, _day, candidates=candidates):
            rank = rotation.peer_relative_rank(momentum, sectors)
            if key == "breadth":
                candidates.update(rotation.percentiles(rank))
            return rank

        rotation.targets(features, i, raw_series=lagged[0], rank_overlay=capture)
        review = []
        for name, percentile in candidates.items():
            status, gross = price_outcome_mark_20(
                lagged, i, name, blocked, locks, announced, action_days, undated
            )
            if status == "observed" and any(
                day.year in action_missing_years for day in days[i + 1 : i + 21]
            ):
                status, gross = "action_archive_missing_year", None
            status_counts[status] += 1
            review.append(
                {
                    "id": f"{day}:{name}",
                    "regime": regime,
                    "quintile": min(int(percentile * 5), 4),
                    "forecast_at": datetime.combine(
                        day, time(15, 30), tzinfo=ist
                    ).isoformat(),
                    "outcome_at": datetime.combine(
                        days[i + 20], time(15, 30), tzinfo=ist
                    ).isoformat()
                    if gross is not None
                    else None,
                    "gross": gross,
                    "status": status,
                }
            )
        cohorts.append((i, review))

    as_of = datetime.combine(days[-1], time(15, 30), tzinfo=ist)
    reports = []
    for bps in (25, 50):
        records = defaultdict(list)
        coverage = defaultdict(Counter)
        for row, stratified, pooled, payoff, fallback in calibration_forecasts(
            cohorts, bps
        ):
            for scope in (
                ("all", "all"),
                ("regime", row["regime"]),
                ("year", row["forecast_at"][:4]),
            ):
                counts = coverage[scope]
                counts["candidates"] += 1
                counts[row["status"]] += 1
                if pooled is None:
                    counts["no_prior_forecast"] += 1
                else:
                    counts["forecasted"] += 1
                    counts["pooled_fallback"] += fallback
                    if payoff is not None:
                        records[scope].append((row, stratified, pooled, payoff))
        reports.append(
            {
                "bps": bps,
                "sections": [
                    {
                        "dimension": dim,
                        "label": label,
                        "coverage": counts,
                        **calibration_summary(records[dim, label], as_of),
                    }
                    for (dim, label), counts in sorted(coverage.items())
                ],
            }
        )
        print(f"causal calibration study scored at {bps} bps", flush=True)
    (study.HERE / "nifty500_core_rank_calibration.json").write_text(
        json.dumps(
            {
                "window": [str(days[0]), str(days[-1])],
                "as_of_ist": as_of.isoformat(),
                "review_dates": len(cohorts),
                "outcome_mark_status_counts": status_counts,
                "action_archive_missing_years": sorted(action_missing_years),
                "quarantined_undated_action_symbols": sorted(undated),
                "reports": reports,
            },
            indent=2,
        )
        + "\n"
    )


def corrected_lagged_profile_accounts(  # noqa: C901 - same-basis profile comparisons and validation
    root,
    panel,
    raw,
    featured,
    orders,
    keys,
    alternatives,
    actions,
    locks,
    marks,
    announced,
    report_cross,
    *,
    successor_rank_trial=False,
):
    lagged, blocked = alternatives["lagged_rosters"]
    days = panel[-1]
    features = membership_cross_section((*featured[:3], lagged[3], days))
    ranks = matrix_rankings(lagged, features, actions)
    base_orders = {i: rotation.targets(features, i, raw_series=raw[0]) for i in orders}
    industry_orders = {
        i: rotation.targets(features, i, raw_series=raw[0], peer_relative=True)
        for i in orders
    }
    transfers, action_locks, evidence = dixon_successor_evidence(
        root, keys, lagged, actions, locks
    )
    source = study.HERE / "nifty500_membership_successor_replay.json"
    saved = {(r["arm"], r["bps"]): r for r in json.loads(source.read_text())["results"]}
    old_matrix = {}
    if successor_rank_trial:
        irctc, action_locks, irctc_evidence = irctc_successor_evidence(
            root, keys, lagged, actions, action_locks
        )
        transfers.update(irctc)
        evidence = {"dixon": evidence, "irctc": irctc_evidence}
        old_source = study.HERE / "nifty500_corrected_lagged_profile_matrix.json"
        old_matrix = {
            (r["profile"], r["bps"]): r
            for r in json.loads(old_source.read_text())["results"]
        }
    profiles = [
        (name, name, base_orders, False)
        for name in (*PROFILES, "fast", "defensive", "breadth", "breadth_buffer")
    ]
    profiles.extend(
        (
            ("industry_alphabetical", "breadth_buffer", industry_orders, False),
            ("industry_rank_first", "breadth_buffer", industry_orders, True),
        )
    )
    if list(ranks) != days or any(
        set(ranks[day][name]) - lagged[3].snapshot_for(day).members
        for day in days
        for name in PROFILES
    ):
        raise ValueError(
            "control rankings are outside the matched calendar or eligible membership"
        )
    if any(
        set(weights) - lagged[3].snapshot_for(days[i]).members
        for _, _, targets, _ in profiles
        for i, row in targets.items()
        for weights in row.values()
    ):
        raise ValueError("rotation targets are outside the matched membership")
    results = []
    for profile, model, targets, rank_first in profiles:
        for bps in (25, 50):
            curve, fills = matrix_account(
                lagged,
                features,
                ranks,
                targets,
                model,
                bps,
                1_000_000,
                actions,
                action_locks,
                entry_blocked=blocked,
                gap_marks=marks,
                announced_exits=announced,
                reserve_by_rank=rank_first,
                position_transfers=transfers,
            )
            annual_audit = []
            result, _ = summarize(
                lagged,
                curve,
                fills,
                bps,
                report_cross,
                share_actions=actions,
                gap_marks=marks,
                position_transfers=transfers,
                audit_rows=annual_audit,
            )
            if profile.startswith("industry_"):
                reference = saved[
                    "lagged_rosters" if rank_first else "lagged_rosters_alphabetical",
                    bps,
                ]
                for key in (
                    *practical_gates.METRICS,
                    "new_entries",
                    "closed_round_trips",
                    "fees_inr",
                    "turnover_inr",
                ):
                    if not isclose(
                        result[key], reference[key], rel_tol=1e-10, abs_tol=1e-8
                    ):
                        raise ValueError(
                            f"matched profile control changed {profile} {key} at {bps} bps"
                        )
            if successor_rank_trial and profile != "fast":
                original = old_matrix[profile, bps]
                for key in (
                    *practical_gates.METRICS,
                    "new_entries",
                    "closed_round_trips",
                    "fees_inr",
                    "turnover_inr",
                ):
                    if not isclose(
                        result[key], original[key], rel_tol=1e-10, abs_tol=1e-8
                    ):
                        raise ValueError(
                            f"IRCTC replay changed unaffected {profile} {key} at {bps} bps"
                        )
            results.append(
                {
                    "profile": profile,
                    "bps": bps,
                    **result,
                    "annual_fill_audit": annual_audit,
                    "ending_nav_inr": curve[-1],
                    "peak_drawdown_recovery": peak_drawdown_recovery(days, curve),
                    "return_band": practical_gates.return_band(result["cagr"]),
                    "dixon_fills": [
                        [str(day), phase, name, side, qty, price, fee, sleeve]
                        for day, phase, name, side, qty, price, fee, sleeve in fills
                        if name in {keys["INE935N01012"], keys["INE935N01020"]}
                    ],
                    **(
                        {
                            "leadership_eligible": not result["held_unpriced_sessions"],
                            "irctc_fills": [
                                [str(day), phase, name, side, qty, price, fee, sleeve]
                                for day, phase, name, side, qty, price, fee, sleeve in fills
                                if name in {keys["INE335Y01012"], keys["INE335Y01020"]}
                            ],
                        }
                        if successor_rank_trial
                        else {}
                    ),
                }
            )
        print(f"matched lagged {profile} at 25 and 50 bps reconciled", flush=True)
    lookup = {(r["profile"], r["bps"]): r for r in results}
    for row in results:
        row["comparison_to_controls"] = {
            name: practical_gates.compare(row, lookup[name, row["bps"]])
            for name in PROFILES
        }
    artifact = (
        "nifty500_irctc_corrected_profile_matrix.json"
        if successor_rank_trial
        else "nifty500_corrected_lagged_profile_matrix.json"
    )
    (study.HERE / artifact).write_text(
        json.dumps(
            {
                "window": [str(days[0]), str(days[-1])],
                "capital_inr": 1_000_000,
                "matched_source_sha256": hashlib.sha256(
                    source.read_bytes()
                ).hexdigest(),
                "successor_evidence": evidence,
                "control_signal_counts": {
                    profile: {
                        "sessions_with_picks": sum(
                            bool(r[profile]) for r in ranks.values()
                        ),
                        "ranked_symbols": sum(len(r[profile]) for r in ranks.values()),
                    }
                    for profile in PROFILES
                },
                "rotation_review_sessions": len(orders),
                "results": results,
            },
            indent=2,
        )
        + "\n"
    )


# The combined study writes the repaired matrix before evaluating any candidate ranks.
def duration_summary(episodes, days):
    indices = {str(day): i for i, day in enumerate(days)}
    durations = sorted(indices[r["exit"]] - indices[r["entry"]] + 1 for r in episodes)
    return {
        "completed": len(durations),
        "median_sessions": statistics.median(durations) if durations else None,
        "p90_sessions": durations[ceil(0.9 * len(durations)) - 1]
        if durations
        else None,
    }


def duration_episode_audit(panel, fills, actions, transfers, marks, bps):
    days = panel[-1]
    last = days[-1]
    prices = {
        name: series.bars[series.date_to_idx[last]].close
        for name, series in panel[0].items()
        if last in series.date_to_idx
    }
    prices.update(marks.get(last, {}))
    normalized = terminal_unit_fills(fills, actions, transfers)
    fee = bps / 20000
    pooled = round_trips.aggregate(normalized, prices, fee)
    sleeves = [
        round_trips.aggregate(
            [f for f in normalized if f[-1] == str(phase)], prices, fee, 250_000
        )
        for phase in rotation.PHASES
    ]
    if abs(sum(s["nav"] for s in sleeves) - pooled["nav"]) > 0.01:
        raise ValueError(
            "episode duration audit did not reconcile aggregate and sleeve NAV"
        )
    side_groups = defaultdict(Counter)
    for day, phase, name, side, qty, _, _, _sleeve in normalized:
        if phase == "OPEN":
            side_groups[day, name][side] += qty
    mixed = [sides for sides in side_groups.values() if sides["BUY"] and sides["SELL"]]
    return {
        "terminal_nav": pooled["nav"],
        "instrument_episodes": duration_summary(pooled["round_trips"], days),
        "pooled_sleeve_episodes": duration_summary(
            [r for s in sleeves for r in s["round_trips"]], days
        ),
        "per_sleeve": {
            str(phase): duration_summary(sleeve["round_trips"], days)
            for phase, sleeve in zip(rotation.PHASES, sleeves, strict=True)
        },
        "same_open_mixed_side_groups": len(mixed),
        "same_open_fully_netted_groups": sum(
            isclose(sides["BUY"], sides["SELL"]) for sides in mixed
        ),
    }


def duration_rebalance_accounts(
    root,
    raw,
    featured,
    ranks,
    orders,
    keys,
    lagged,
    blocked,
    actions,
    locks,
    marks,
    announced,
    cross,
):
    days = lagged[-1]
    positions = {day: i for i, day in enumerate(days)}
    features = membership_cross_section((*featured[:3], lagged[3], days))
    targets = {
        i: rotation.targets(features, i, raw_series=raw[0], peer_relative=True)
        for i in orders
    }
    transfers, locks, _ = dixon_successor_evidence(root, keys, lagged, actions, locks)
    irctc, locks, _ = irctc_successor_evidence(root, keys, lagged, actions, locks)
    transfers.update(irctc)
    source = study.HERE / "nifty500_irctc_corrected_profile_matrix.json"
    reference = {
        r["bps"]: r
        for r in json.loads(source.read_text())["results"]
        if r["profile"] == "industry_rank_first"
    }
    results = []
    for interval in (20, 40):
        calendar = {
            day: i % interval
            for i, day in enumerate(days)
            if i % interval in rotation.PHASES
        }
        for bps in (25, 50):
            reviews = set()

            def track_review(day, _book, weights, reviews=reviews):
                if day in reviews:
                    raise ValueError("duplicate review on a single sleeve date")
                reviews.add(day)
                return weights

            curve, fills = matrix_account(
                lagged,
                features,
                ranks,
                targets,
                "breadth_buffer",
                bps,
                1_000_000,
                actions,
                locks,
                entry_blocked=blocked,
                gap_marks=marks,
                announced_exits=announced,
                reserve_by_rank=True,
                position_transfers=transfers,
                review_interval=interval,
                rebalance_weights=track_review,
            )
            if reviews != calendar.keys() or any(
                phase != "OPEN"
                or not positions[day]
                or calendar.get(days[positions[day] - 1]) != int(sleeve)
                for day, phase, _, side, _, _, _, sleeve in fills
                if side == "BUY"
            ):
                raise ValueError(
                    "duration arm violated the declared review-to-open timeline"
                )
            metrics, _ = summarize(
                lagged,
                curve,
                fills,
                bps,
                cross,
                share_actions=actions,
                gap_marks=marks,
                position_transfers=transfers,
            )
            audit = duration_episode_audit(
                lagged, fills, actions, transfers, marks, bps
            )
            if abs(audit["terminal_nav"] - curve[-1]) > 0.01 or (
                audit["instrument_episodes"]["completed"]
                != metrics["closed_round_trips"]
            ):
                raise ValueError(
                    "duration-ledger counts or NAV differ from matched account"
                )
            if interval == 20 and any(
                not isclose(
                    metrics[key], reference[bps][key], rel_tol=1e-10, abs_tol=1e-8
                )
                for key in (
                    *practical_gates.METRICS,
                    "new_entries",
                    "closed_round_trips",
                    "fees_inr",
                    "turnover_inr",
                )
            ):
                raise ValueError(
                    "20-session duration control differs from the corrected historical reference"
                )
            results.append(
                {
                    "review_interval": interval,
                    "bps": bps,
                    **metrics,
                    "review_count": len(calendar),
                    "reviews_per_sleeve": Counter(calendar.values()),
                    "duration_audit": audit,
                    "comparison": practical_gates.compare(metrics, reference[bps]),
                    "return_band": practical_gates.return_band(metrics["cagr"]),
                    "peak_drawdown_recovery": peak_drawdown_recovery(days, curve),
                }
            )
        print(f"{interval}-session duration arms reconciled", flush=True)
    (study.HERE / "nifty500_rank_first_duration_study.json").write_text(
        json.dumps(
            {
                "window": [str(days[0]), str(days[-1])],
                "capital_inr": 1_000_000,
                "sleeve_offsets": rotation.PHASES,
                "reference_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
                "results": results,
            },
            indent=2,
        )
        + "\n"
    )


def membership_integrity_accounts(  # noqa: C901 - fixed matched arms and evidence reconciliation
    root,
    raw,
    panel,
    featured,
    ranks,
    orders,
    keys,
    anchored,
    anchor_day,
    identity,
    notice_path,
    aliases,
    actions,
    locks,
    blocked,
    marks,
    announced,
    report_cross,
    *,
    successor_corrected=False,
    volatility_trial=False,
    all_profiles_trial=False,
    successor_rank_trial=False,
    calibration_trial=False,
    symbols=None,
    recovered_quotes_trial=False,
    duration_trial=False,
    selection_trial=False,
    custody_repair_trial=False,
    breadth_recovery_trial=False,
    calendar_receipt=None,
    paper_output=None,
    verified_forward=None,
    chronological_policy=None,
    switch_trial=False,
    residual_trial=False,
):
    alternatives, coverage, sources = membership_integrity_schedules(
        root, raw, keys, anchored, anchor_day, identity, notice_path, aliases
    )
    days = panel[-1]
    if duration_trial:
        candidate, exclusions = alternatives["lagged_rosters"]
        duration_rebalance_accounts(
            root,
            raw,
            featured,
            ranks,
            orders,
            keys,
            candidate,
            exclusions,
            actions,
            locks,
            marks,
            announced,
            report_cross,
        )
        return
    if recovered_quotes_trial:
        candidate, exclusions = alternatives["lagged_rosters"]
        recovered_quote_baseline(
            root,
            raw,
            featured,
            ranks,
            orders,
            candidate,
            exclusions,
            coverage,
            keys,
            identity,
            actions,
            locks,
            marks,
            announced,
            report_cross,
            custody_repair=custody_repair_trial,
            selection_trial=selection_trial,
            breadth_recovery_trial=breadth_recovery_trial,
            calendar_receipt=calendar_receipt,
            paper_output=paper_output,
            verified_forward=verified_forward,
            chronological_policy=chronological_policy,
            switch_trial=switch_trial,
            residual_trial=residual_trial,
        )
        return
    if calibration_trial:
        candidate, exclusions = alternatives["lagged_rosters"]
        lagged_features = membership_cross_section((*featured[:3], candidate[3], days))
        _, action_locks, _ = dixon_successor_evidence(
            root, keys, candidate, actions, locks
        )
        _, action_locks, _ = irctc_successor_evidence(
            root, keys, candidate, actions, action_locks
        )
        calibration_candidate_accounts(
            root,
            candidate,
            lagged_features,
            orders,
            symbols,
            identity,
            exclusions,
            actions,
            action_locks,
            announced,
            report_cross,
        )
        return
    if all_profiles_trial:
        corrected_lagged_profile_accounts(
            root,
            panel,
            raw,
            featured,
            orders,
            keys,
            alternatives,
            actions,
            locks,
            marks,
            announced,
            report_cross,
            successor_rank_trial=successor_rank_trial,
        )
        if successor_rank_trial:
            high_proximity_accounts(
                root,
                panel,
                raw,
                featured,
                ranks,
                orders,
                keys,
                alternatives,
                actions,
                locks,
                blocked,
                marks,
                announced,
                report_cross,
            )
        return
    if volatility_trial:
        volatility_cap_accounts(
            root,
            panel,
            raw,
            featured,
            ranks,
            orders,
            keys,
            alternatives,
            actions,
            locks,
            blocked,
            marks,
            announced,
            report_cross,
        )
        return
    if [row["day"] for row in coverage] != list(map(str, days)):
        raise ValueError(
            "membership sensitivity coverage dates differ from the portfolio calendar"
        )
    source = study.HERE / "nifty500_buffered_allocation_study.json"
    expected = {
        r["bps"]: r
        for r in json.loads(source.read_text())["results"]
        if r["arm"] == "industry_ranked_cash"
    }
    before = {}
    transfers, evidence = None, None
    scenarios = {"reference": (panel, blocked), **alternatives}
    if successor_corrected:
        transfers, locks, evidence = dixon_successor_evidence(
            root, keys, panel, actions, locks
        )
        archived = study.HERE / "nifty500_membership_return_sensitivity.json"
        before = {
            (row["arm"], row["bps"]): row
            for row in json.loads(archived.read_text())["results"]
        }
        scenarios["reference_alphabetical"] = scenarios["reference"]
        scenarios["lagged_rosters_alphabetical"] = scenarios["lagged_rosters"]
    reference_targets = {}
    prefix_targets = {}
    prefix_metrics = {}
    results = []
    for arm, (candidate, exclusions) in scenarios.items():
        features = (
            featured
            if arm == "reference"
            else membership_cross_section((*featured[:3], candidate[3], days))
        )
        weights = {
            i: rotation.targets(features, i, raw_series=raw[0], peer_relative=True)
            for i in orders
        }
        targets = {i: tuple(w["breadth"]) for i, w in weights.items()}
        if arm == "reference":
            reference_targets = targets
        elif not arm.endswith("alphabetical"):
            for i, names in targets.items():
                coverage[i][f"{arm}_new_targets"] = len(
                    set(names) - set(reference_targets[i])
                )
                coverage[i][f"{arm}_dropped_targets"] = len(
                    set(reference_targets[i]) - set(names)
                )
                coverage[i][f"{arm}_order_changed"] = int(names != reference_targets[i])
                if arm == "lagged_rosters":
                    coverage[i]["lagged_rosters_order_changed_vs_prefix"] = int(
                        names != prefix_targets[i]
                    )
            if arm == "notice_prefix":
                prefix_targets = targets
        for bps in (25, 35, 50, 100):
            curve, fills = matrix_account(
                candidate,
                features,
                ranks,
                weights,
                "breadth_buffer",
                bps,
                1_000_000,
                actions,
                locks,
                entry_blocked=exclusions,
                gap_marks=marks,
                announced_exits=announced,
                reserve_by_rank=not arm.endswith("alphabetical"),
                position_transfers=transfers,
            )
            metrics, _ = summarize(
                candidate,
                curve,
                fills,
                bps,
                report_cross,
                share_actions=actions,
                gap_marks=marks,
                position_transfers=transfers,
            )
            if arm == "reference" and not successor_corrected:
                for key in (
                    *practical_gates.METRICS,
                    "new_entries",
                    "closed_round_trips",
                    "turnover_inr",
                    "fees_inr",
                ):
                    if not isclose(
                        metrics[key], expected[bps][key], rel_tol=1e-10, abs_tol=1e-8
                    ):
                        raise ValueError(
                            f"membership sensitivity changed frozen {key} at {bps} bps"
                        )
            if arm == "notice_prefix":
                prefix_metrics[bps] = metrics
            prior_arm = before.get((arm, bps))
            dixon_fills = [
                [str(day), phase, symbol, side, qty, price, fee, sleeve]
                for day, phase, symbol, side, qty, price, fee, sleeve in fills
                if successor_corrected
                and symbol in {keys["INE935N01012"], keys["INE935N01020"]}
            ]
            results.append(
                {
                    "arm": arm,
                    "bps": bps,
                    "ending_nav_inr": curve[-1],
                    **metrics,
                    "peak_drawdown_recovery": peak_drawdown_recovery(days, curve),
                    "comparison": practical_gates.compare(metrics, expected[bps]),
                    "comparison_vs_notice_prefix": practical_gates.compare(
                        metrics, prefix_metrics[bps]
                    )
                    if arm == "lagged_rosters"
                    else None,
                    "return_band": practical_gates.return_band(metrics["cagr"]),
                    **(
                        {
                            "accounting_change_vs_archived": practical_gates.compare(
                                metrics, prior_arm
                            )
                            if prior_arm
                            else None,
                            "dixon_raw_fills": dixon_fills,
                        }
                        if successor_corrected
                        else {}
                    ),
                }
            )
        print(f"membership integrity accounts reconciled for {arm}", flush=True)
    artifact = (
        "nifty500_membership_successor_replay.json"
        if successor_corrected
        else "nifty500_membership_return_sensitivity.json"
    )
    (study.HERE / artifact).write_text(
        json.dumps(
            {
                "window": [str(days[0]), str(days[-1])],
                "capital_inr": 1_000_000,
                "rank_first_baseline_sha256": hashlib.sha256(
                    source.read_bytes()
                ).hexdigest(),
                "source_counts": sources,
                "results": results,
                "coverage_by_session": coverage,
                **({"successor_evidence": evidence} if successor_corrected else {}),
            },
            indent=2,
        )
        + "\n"
    )


def turnover_attribution(reasons, fills, bps):
    expected = Counter(
        (day, name, side, qty, price) for day, _, name, side, qty, price, _, _ in fills
    )
    observed = Counter(
        (day, name, side, qty, price) for day, name, side, qty, price, _ in reasons
    )
    if expected != observed:
        raise ValueError("turnover attribution differs from executed fills")
    groups = defaultdict(Counter)
    inter_sleeve = defaultdict(Counter)
    for day, name, side, qty, price, reason in reasons:
        groups[reason]["fills"] += 1
        groups[reason]["turnover_inr"] += qty * price
        inter_sleeve[day, name][side] += qty * price
    total = sum(row["turnover_inr"] for row in groups.values())
    fee = bps / 20000
    if not isclose(sum(fill[-2] for fill in fills), total * fee, abs_tol=0.01):
        raise ValueError("turnover attribution does not reconcile fees")
    offsets = 2 * sum(min(row["BUY"], row["SELL"]) for row in inter_sleeve.values())
    return {
        "categories": {
            key: {
                **row,
                "turnover_pct": 100 * row["turnover_inr"] / total,
                "fees_inr": row["turnover_inr"] * fee,
            }
            for key, row in sorted(groups.items())
        },
        "same_open_opposing_gross_inr": offsets,
        "same_open_opposing_gross_pct": 100 * offsets / total,
        "same_open_opposing_fees_inr": offsets * fee,
    }


def industry_accounts(  # noqa: C901 - matched account and evidence output
    panel,
    featured,
    ranks,
    orders,
    actions,
    locks,
    blocked,
    marks,
    announced,
    report_cross,
    reference,
    quality_orders,
    *,
    monthly_only=False,
    quality_only=False,
    buffered_cost_only=False,
    retention_trial=False,
    signal_audit=None,
    pullback_audit=None,
    downside_trial=False,
    allocation_trial=False,
):
    if quality_only and not quality_orders:
        return []
    review_ranks = {}
    signal_ranks = {}
    signal_buys = {}

    def capture_review_rank(key, momentum, sectors, day):
        score = rotation.peer_relative_rank(momentum, sectors)
        if key == "breadth":
            review_ranks[day] = sorted(
                score,
                key=lambda symbol: (-score[symbol], symbol),
            )
        return score

    def rank_with_consistency(key, momentum, sectors, day):
        score = rotation.peer_relative_rank(momentum, sectors)
        if key != "breadth":
            return score
        revised = signal_funnel.consistency_rank(score, featured[0], day)
        before = {symbol: rank for rank, symbol in enumerate(review_ranks[day], 1)}
        ordered = sorted(revised, key=lambda symbol: (-revised[symbol], symbol))
        signal_ranks[day] = (
            before,
            {symbol: rank for rank, symbol in enumerate(ordered, 1)},
        )
        return revised

    peer_orders = (
        {
            i: rotation.targets(
                featured,
                i,
                raw_series=panel[0],
                peer_relative=True,
                rank_overlay=capture_review_rank
                if retention_trial or signal_audit is not None or allocation_trial
                else None,
            )
            for i in orders
        }
        if not quality_only
        else {}
    )
    consistency_orders = (
        {
            i: rotation.targets(
                featured, i, raw_series=panel[0], rank_overlay=rank_with_consistency
            )
            for i in orders
        }
        if signal_audit is not None
        else {}
    )
    days = panel[-1]
    source = study.HERE / "official_nifty500_price.json"
    quotes = official_nifty500_price(days, source)
    index = [quotes[day] for day in days]
    tri_source = study.HERE / "official_nifty500_tri.json"
    total_return_index = official_nifty500_total_return(days, tri_source)
    tri_sha256 = hashlib.sha256(tri_source.read_bytes()).hexdigest()
    benchmark_sha256 = hashlib.sha256(source.read_bytes()).hexdigest()
    special_sha256 = hashlib.sha256(
        source.with_name("official_nifty500_special_session.json").read_bytes()
    ).hexdigest()
    rows = []
    benchmark_regimes = (
        {day: regime_name(day, report_cross) for day in days}
        if downside_trial or allocation_trial
        else {}
    )
    floor_arm = "industry_confirmed_floor_exit"
    ranked_cash_arm = "industry_ranked_cash"
    if allocation_trial and any(
        list(row["breadth"]) != rotation.choose(review_ranks[days[i]], featured[2])
        for i, row in peer_orders.items()
    ):
        raise ValueError("allocation inputs are out of frozen rank order")
    models = (
        (*PROFILES, "breadth_buffer") if buffered_cost_only else ACTION_MATRIX_MODELS
    )
    for model in models:
        key = "fast" if model == "fast" else "breadth"
        arms = {"momentum": orders, **quality_orders}
        if not quality_only:
            arms["industry_relative"] = peer_orders
        if model in PROFILES:
            arms = {"control": orders}
        elif monthly_only and model != "breadth_buffer":
            arms = {"momentum": orders}
        if retention_trial and model == "breadth_buffer":
            arms["industry_retention_two"] = peer_orders
        if signal_audit is not None and model == "breadth_buffer":
            arms[signal_funnel.CONSISTENCY_ARM] = consistency_orders
        if pullback_audit is not None and model == "breadth_buffer":
            arms[signal_funnel.PULLBACK_ARM] = peer_orders
        if downside_trial and model == "breadth_buffer":
            arms[floor_arm] = peer_orders
        if allocation_trial and model == "breadth_buffer":
            arms[ranked_cash_arm] = peer_orders
        costs = (25, 50) if quality_only else (25,) if monthly_only else (25, 50, 100)
        if buffered_cost_only:
            costs = (25, 35, 50, 100)
        for bps in costs:
            for arm, decision_orders in arms.items():
                reasons, trade_audit, regime_audit = [], [], {}
                timing = [] if arm == signal_funnel.PULLBACK_ARM else None
                downside = [] if arm == floor_arm else None
                allocation = (
                    []
                    if allocation_trial
                    and model == "breadth_buffer"
                    and arm
                    in {
                        "industry_relative",
                        ranked_cash_arm,
                    }
                    else None
                )
                daily_marks = (
                    [] if downside_trial and model == "breadth_buffer" else None
                )
                changes = set()

                def retain(day, held, weights, changes=changes):
                    if not weights:
                        return weights
                    promoted = buffer.retain_near_cutoff(
                        review_ranks[day], held, featured[2]
                    )
                    weight = next(iter(weights.values()))
                    revised = dict.fromkeys(promoted, weight)
                    if revised != weights:
                        changes.add(day)
                    return revised

                curve, fills = matrix_account(
                    panel,
                    featured,
                    ranks,
                    decision_orders,
                    model,
                    bps,
                    1_000_000,
                    actions,
                    locks,
                    entry_blocked=blocked,
                    gap_marks=marks,
                    announced_exits=announced,
                    fill_reasons=reasons if buffered_cost_only else None,
                    rebalance_weights=retain
                    if arm == "industry_retention_two"
                    else None,
                    pullback_events=timing,
                    downside_events=downside,
                    reserve_by_rank=arm == ranked_cash_arm,
                    allocation_events=allocation,
                )
                metrics, _ = summarize(
                    panel,
                    curve,
                    fills,
                    bps,
                    report_cross,
                    share_actions=actions,
                    gap_marks=marks,
                    audit_rows=trade_audit if buffered_cost_only else None,
                    regime_audit=regime_audit if buffered_cost_only else None,
                    daily_audit=daily_marks,
                )
                reference_row = reference.get(("nifty500", model, 1_000_000, bps))
                if reference_row is not None and arm in {"control", "momentum"}:
                    for metric in ("cagr", "dd", "win_rate_pct", "new_entries"):
                        if not isclose(
                            metrics[metric], reference_row[metric], abs_tol=1e-8
                        ):
                            raise ValueError(
                                f"industry study baseline differs for {model} {metric}"
                            )
                comparisons = {
                    against: practical_gates.compare(
                        metrics,
                        reference["nifty500", against, 1_000_000, bps],
                    )
                    for against in dict.fromkeys((*PROFILES, model))
                    if ("nifty500", against, 1_000_000, bps) in reference
                }
                rows.append(
                    dict(
                        profile=model,
                        arm=arm,
                        bps=bps,
                        changed_signal_dates=(
                            0
                            if model in PROFILES
                            else sum(
                                orders[i][key] != decision_orders[i][key]
                                for i in orders
                            )
                        ),
                        signal_dates=len(orders),
                        benchmark_matched_sessions=len(days),
                        comparison=comparisons,
                        price_benchmark_sha256=benchmark_sha256,
                        price_special_session_sha256=special_sha256,
                        total_return_benchmark_sha256=tri_sha256,
                        official_price_benchmark=rolling_benchmark_excess(
                            days, curve[1:], index
                        ),
                        official_total_return_benchmark=rolling_benchmark_excess(
                            days, curve[1:], total_return_index
                        ),
                        **metrics,
                    )
                )
                if buffered_cost_only:
                    if (
                        signal_audit is not None
                        and bps == 25
                        and arm
                        in {
                            "industry_relative",
                            signal_funnel.CONSISTENCY_ARM,
                        }
                    ):
                        label = (
                            "reference" if arm == "industry_relative" else "consistency"
                        )
                        signal_buys[label] = {
                            (day, name)
                            for day, _, name, side, *_ in fills
                            if side == "BUY"
                        }
                    rows[-1]["entry_fill_audit"] = trade_audit
                    rows[-1]["regime_activity"] = regime_audit
                    rows[-1]["peak_drawdown_recovery"] = peak_drawdown_recovery(
                        days, curve
                    )
                    if reasons:
                        rows[-1]["turnover_attribution"] = turnover_attribution(
                            reasons, fills, bps
                        )
                    if arm == "industry_retention_two":
                        rows[-1]["changed_reviews_versus_industry"] = len(changes)
                    if timing is not None:
                        resolved = [
                            (
                                r["execution"],
                                r["sleeve"],
                                r["symbol"],
                                r["filled_shares"],
                            )
                            for r in timing
                            if r["status"] == "filled"
                        ]
                        actual = {
                            (str(day), int(sleeve), symbol, qty)
                            for day, _, symbol, side, qty, _, _, sleeve in fills
                            if side == "BUY"
                        }
                        if len(
                            {(r["review"], r["sleeve"], r["symbol"]) for r in timing}
                        ) != len(timing):
                            raise ValueError(
                                "review opportunity counted twice in a sleeve"
                            )
                        if (
                            len(set(resolved)) != len(resolved)
                            or not set(resolved) <= actual
                        ):
                            raise ValueError(
                                "pullback events differ from the buy ledger"
                            )
                        rows[-1]["pullback_status_counts"] = dict(
                            Counter(r["status"] for r in timing)
                        )
                        pullback_audit.setdefault("portfolio_events_by_bps", {})[
                            bps
                        ] = timing
                    if downside is not None:
                        actual = {
                            (str(day), int(sleeve), symbol, qty, price)
                            for day, _, symbol, side, qty, price, _, sleeve in fills
                            if side == "SELL"
                        }
                        logged = {
                            (
                                r["exit"],
                                r["sleeve"],
                                r["symbol"],
                                r["shares"],
                                r["raw_open"],
                            )
                            for r in downside
                        }
                        if len(logged) != len(downside) or not logged <= actual:
                            raise ValueError(
                                "downside exits differ from the executed sell ledger"
                            )
                        rows[-1]["downside_reentry"] = audit_downside_reentry(
                            featured, downside, fills
                        )
                    if daily_marks is not None:
                        rows[-1]["tri_active_attribution"] = tri_attribution(
                            daily_marks,
                            total_return_index,
                            benchmark_regimes,
                            bps,
                        )
                        rows[-1]["drawdown_episodes"] = downside_episodes(
                            panel,
                            curve,
                            fills,
                            actions,
                            bps,
                            marks,
                        )
                    if allocation is not None:
                        rows[-1]["allocation_cash_audit"] = audit_allocation_cash(
                            allocation,
                            featured[1][4],
                            benchmark_regimes,
                        )
                        rows[-1]["allocation_reviews"] = allocation
                if monthly_only:
                    start_nav, last_nav = curve[0], curve[0]
                    monthly = {}
                    for day, nav in zip(days, curve[1:], strict=True):
                        month = day.strftime("%Y-%m")
                        if month not in monthly:
                            start_nav = last_nav
                        monthly[month] = {
                            "end_session": str(day),
                            "start_nav_inr": start_nav,
                            "end_nav_inr": nav,
                            "net_return_pct": 100 * (nav / start_nav - 1),
                            "direction": "flat"
                            if isclose(nav, start_nav, rel_tol=0, abs_tol=1e-7)
                            else "profitable"
                            if nav > start_nav
                            else "losing",
                        }
                        last_nav = nav
                    rows[-1]["monthly_nav"] = monthly
        print("nifty500 industry experiment", model, "complete", flush=True)
    if buffered_cost_only:
        controls = {
            (row["profile"], row["bps"]): row
            for row in rows
            if row["arm"] in {"momentum", "control"}
        }
        industry = {
            row["bps"]: row for row in rows if row["arm"] == "industry_relative"
        }
        for row in rows:
            row["comparison"] = {
                against: practical_gates.compare(row, controls[against, row["bps"]])
                for against in dict.fromkeys((*PROFILES, row["profile"]))
            }
            if row["arm"] in {
                "industry_retention_two",
                signal_funnel.CONSISTENCY_ARM,
                signal_funnel.PULLBACK_ARM,
                floor_arm,
                ranked_cash_arm,
            }:
                row["comparison"]["industry_relative"] = practical_gates.compare(
                    row, industry[row["bps"]]
                )
    if signal_audit is not None:
        signal_audit.update(
            signal_funnel.audit_rank_reviews(
                featured,
                peer_orders,
                consistency_orders,
                signal_ranks,
                blocked,
                locks,
                announced,
                actions,
                filled=signal_buys,
                regimes={days[i]: regime_name(days[i], report_cross) for i in orders},
            )
        )
    if pullback_audit is not None:
        pullback_audit.update(
            signal_funnel.audit_pullback(
                panel,
                featured,
                peer_orders,
                actions,
                locks,
                blocked,
                announced,
                {days[i]: regime_name(days[i], report_cross) for i in orders},
            )
        )
    return rows


def buffered_post_market(
    root, panel, featured, actions, locks, blocked, zero, announced, meta, market_hash
):
    """Reuse the continuous research account and expose its last unexecuted plan."""
    day = panel[-1][-1]
    end_index = len(panel[-1]) - 1
    ranked = {}

    def capture(key, momentum, sectors, _):
        score = rotation.peer_relative_rank(momentum, sectors)
        if key == "breadth":
            ranked.update(score)
        return score

    orders = {
        i: rotation.targets(featured, i, raw_series=panel[0], peer_relative=True)
        for i in range(0, end_index + 1, 5)
    }
    targets = rotation.targets(
        featured, end_index, raw_series=panel[0], rank_overlay=capture
    )["breadth"]
    holdings, fills = {}, []
    curve = run_rotation(
        panel,
        orders,
        "breadth_buffer",
        25,
        fills,
        [],
        capital=1_000_000,
        share_actions=actions,
        locked_symbols=locks,
        entry_blocked=blocked,
        gap_marks=zero,
        announced_exits=announced,
        terminal_state=holdings,
    )
    stored = json.loads((study.HERE / "nifty500_industry_factor.json").read_text())[
        "results"
    ]
    base = next(
        row
        for row in stored
        if (row["profile"], row["arm"], row["bps"])
        == ("breadth_buffer", "industry_relative", 25)
    )
    previous_session = panel[-1][-2]
    prefix = rotation.summary(curve[:-1], (previous_session - study.START).days + 1)
    if end_index != base["sessions"] or any(
        not isclose(prefix[k], base[k], abs_tol=1e-9) for k in ("cagr", "dd")
    ):
        raise ValueError(
            "dated continuation differs from the frozen December 14 paper account"
        )
    old_report = root / "daily-scan" / f"report-{day}.md"
    old_scan = root / "daily-scan" / f"scan-{day}.json"
    report_bytes, scan_bytes = old_report.read_bytes(), old_scan.read_bytes()
    original = json.loads(scan_bytes)
    text = report_bytes.decode()
    if (
        f"Completed session: **{day}**" not in text
        or original["decision_evidence_handle"] not in text
    ):
        raise ValueError("original report and scan do not agree")
    old_watch = text.split("## Provisional leadership watchlist", 1)[1].split(
        "\n## ", 1
    )[0]
    old_ranks = re.findall(r"(?m)^\|\s*(\d+)\s*\|\s*([A-Z0-9.&_-]+)\s*\|", old_watch)
    shortlist = list(targets)
    before = {symbol for state in holdings.values() for symbol in state["holdings"]}
    old_symbols = {ticker for _, ticker in old_ranks}
    diagnostics = [row["symbol"] for row in original["scan"]["candidates"]]
    receipt_file = next(
        (root / "bhavcopy-raw").glob(f"*/format=*/session={day}/{market_hash}.json")
    )
    prior_rank_index = max(i for i in orders if i < end_index)
    output = {
        "scope": "isolated research account",
        "session": str(day),
        "performed_at_ist": datetime.now(
            timezone(timedelta(hours=5, minutes=30))
        ).isoformat(),
        "model": "industry-ranked Buffered Breadth",
        "universe": "NIFTY_500",
        "capital_inr": 1_000_000,
        "round_trip_bps": 25,
        "scored_sessions": len(panel[-1]),
        "source_snapshot": meta,
        "market_receipt": json.loads(receipt_file.read_bytes()),
        "eligible_member_marks": len(panel[3].snapshot_for(day).members),
        "ranked_names": len(ranked),
        "market_breadth_pct": featured[1][4][day],
        "previous_session": str(previous_session),
        "prior_nav_inr": curve[-2],
        "closing_nav_inr": curve[-1],
        "last_day_paper_fills": [row[1:] for row in fills if row[0] == day],
        "frozen_prefix_check": prefix,
        "sleeves": holdings,
        "book_additions_from_pending_buy": sorted(
            {
                name
                for state in holdings.values()
                for name in state["buy_plan"]
                if name not in before
            }
        ),
        "prior_shortlist_date": str(panel[-1][prior_rank_index]),
        "prior_shortlist": list(orders[prior_rank_index]["breadth"]),
        "shortlist": [
            {
                "symbol": name,
                "industry": featured[2][name],
                "score": ranked[name],
                "close_inr": panel[0][name].bars[panel[0][name].date_to_idx[day]].close,
                "sleeve_target_weight": targets[name],
            }
            for name in shortlist
        ],
        "ranking": dict(sorted(ranked.items(), key=lambda pair: (-pair[1], pair[0]))),
        "original": {
            "report_path": str(old_report),
            "report_sha256": hashlib.sha256(report_bytes).hexdigest(),
            "scan_sha256": hashlib.sha256(scan_bytes).hexdigest(),
            "evidence_handle": original["decision_evidence_handle"],
            "universe": original["scan"]["universe_type"],
            "shared_strategy_unavailable": "## Shared strategy research unavailable"
            in text,
            "provisional_ranks": {int(rank): name for rank, name in old_ranks},
            "diagnostics": diagnostics,
            "watchlist_overlap": sorted(set(shortlist) & old_symbols),
            "only_in_old_watchlist": sorted(old_symbols - set(shortlist)),
            "only_in_candidate_shortlist": sorted(set(shortlist) - old_symbols),
            "diagnostic_overlap": sorted(set(shortlist) & set(diagnostics)),
        },
    }
    (study.HERE / f"nifty500_buffered_post_market_{day}.json").write_text(
        json.dumps(output, indent=2) + "\n"
    )


def run_historical_quote_recovery(  # noqa: C901 - offline matched sensitivity matrix
    root,
    *,
    announced=False,
    annual_audit=False,
    capacity_study=False,
    factor_study=False,
    fundamentals_root=None,
    quality_coverage_only=False,
    monthly_only=False,
    quality_pdf_ledger=None,
    filing_rank_export=None,
    quality_only=False,
    post_market_session=None,
    buffered_cost_only=False,
    retention_trial=False,
    signal_trial=False,
    pullback_trial=False,
    downside_trial=False,
    allocation_trial=False,
    rank_capacity_trial=False,
    sale_followup_trial=False,
    industry_coverage_trial=False,
    monthly_membership_trial=False,
    industry_leadership_trial=False,
    membership_return_trial=False,
    successor_corrected=False,
    volatility_trial=False,
    all_profiles_trial=False,
    successor_rank_trial=False,
    calibration_trial=False,
    recovered_quotes_trial=False,
    duration_trial=False,
    custody_repair_trial=False,
    selection_trial=False,
    breadth_recovery_trial=False,
    calendar_restore=False,
    paper_output=None,
    verified_forward=None,
    chronological_policy=None,
    switch_trial=False,
    residual_trial=False,
):
    if (
        quality_coverage_only
        or monthly_only
        or quality_pdf_ledger is not None
        or quality_only
    ) and not factor_study:
        raise ValueError("coverage and NAV exports require the factor study")
    if quality_only and (
        monthly_only or quality_coverage_only or filing_rank_export is not None
    ):
        raise ValueError("choose one factor report mode")
    if monthly_only and (quality_coverage_only or quality_pdf_ledger is not None):
        raise ValueError("choose either the monthly NAV or filing report")
    if filing_rank_export is not None and not factor_study:
        raise ValueError("filing rank export requires the factor study")
    if (annual_audit or capacity_study or factor_study) and not announced:
        raise ValueError("this comparison requires the official announced-exit replay")
    if sum((annual_audit, capacity_study, factor_study)) > 1:
        raise ValueError("choose one research report")
    notice_path = study.HERE / "historical_membership_notices.csv"
    events = membership_notices(notice_path, as_of=post_market_session)
    derived = load_membership_evidence(root, start=study.START, end=study.END)
    if not derived.snapshots or any(
        s.evidence_quality != "THIRD_PARTY_DERIVED" for s in derived.snapshots
    ):
        raise ValueError(
            "retained derived snapshots unavailable or have mixed provenance"
        )
    names = {name for rows in events.values() for name, _, _ in rows}
    names.update(name for snapshot in derived.snapshots for name in snapshot.members)
    noticed, observations = {name: set() for name in names}, defaultdict(dict)
    calendar_receipt = calendar_restoration_receipt(root) if calendar_restore else None
    snapshots, prices, sessions = matrix_inputs(
        root,
        noticed_symbols=noticed,
        observations=observations,
        append_session=post_market_session,
        restored_receipt=calendar_receipt,
        verified_forward=verified_forward,
        warmup_archives=(chronological_policy or {}).get("warmup_archive_digests"),
        extra_isins=set().union(
            *(row["members"].keys() for row in (verified_forward or {}).values())
        ),
    )
    identity = historical_identity_sessions(observations, sessions)
    print("digest-verified market sessions", len(sessions), flush=True)
    lifetime = defaultdict(dict)
    for day, (quoted, _) in identity.items():
        for ticker, (isin, series) in quoted.items():
            stamp = lifetime[ticker].setdefault(series, [day, day, set()])
            stamp[1] = day
            stamp[2].add(isin)
    coverage_sessions = (
        set(sessions)
        - {date.fromisoformat(calendar_receipt["candidate_session"])}
        - set(verified_forward or {})
        if calendar_receipt is not None
        else None
    )
    legacy, _ = build_panel(
        snapshots["nifty500"][0], prices, sessions, coverage_sessions=coverage_sessions
    )
    report_cross = legacy[1]
    del legacy
    known = {
        symbol: row
        for cohort, _ in snapshots.values()
        for symbol, row in cohort.items()
    }
    prefix = (
        "historical_quote_announced_exit" if announced else "historical_quote_recovery"
    )
    prior_path = study.HERE / (
        "historical_quote_recovery.json" if announced else "membership_sensitivity.json"
    )
    prior = json.loads(prior_path.read_text())
    controls = {
        (row["universe"], row["model"], row["capital"], row["bps"]): row[
            "zero" if announced else "dated_sensitivity"
        ]
        for row in prior["results"]
        if not announced or row["mode"] == "official_overlay"
    }
    prior_quote_file = study.HERE / "membership_quote_coverage.csv"
    with prior_quote_file.open(newline="") as stream:
        prior_tickers = list(csv.DictReader(stream))
    rows, session_rows, diagnostics, bonus_evidence = [], [], [], {}
    audit_output = []
    if annual_audit or capacity_study or factor_study:
        audit_reference = {
            (r["universe"], r["model"], r["capital"], r["bps"]): r["zero"]
            for r in json.loads((study.HERE / f"{prefix}.json").read_text())["results"]
        }
    for label, (anchored, meta) in snapshots.items():
        if (capacity_study or factor_study) and label != "nifty500":
            continue
        anchor_day = max(
            day
            for day in sessions
            if day <= datetime.fromisoformat(meta["retrieved_at"]).date()
        )
        notice_names = {name for name, _, _ in events[label]}
        if label == "nifty200":
            notice_names.update(
                name for snapshot in derived.snapshots for name in snapshot.members
            )
        raw, symbols, keys = historical_quote_panel(
            anchored, known, prices, identity, report_cross, notice_names
        )
        notice_alias = (
            {"HOTELLEELA": "HOTELEELA"} if announced and label == "nifty500" else {}
        )
        active_events = {
            (notice_alias.get(name, name), day, kind): evidence
            for (name, day, kind), evidence in events[label].items()
        }
        windows, _ = membership_intervals(active_events, anchor_day, anchored)
        if label == "nifty500":
            windows.insert(
                0,
                (
                    "CUPID",
                    date(2026, 3, 31),
                    date(2026, 9, 30),
                    False,
                    "dated_fund_disclosure",
                ),
            )
        actions, locks, bonus_evidence[label] = historical_verified_actions(
            root,
            raw,
            symbols,
            sessions,
            retained_before=(
                datetime.combine(
                    post_market_session + timedelta(days=1),
                    time(),
                    tzinfo=timezone(timedelta(hours=5, minutes=30)),
                )
                if post_market_session is not None
                else None
            ),
        )
        zero = historical_gap_marks(raw[0], raw[-1])
        carry = {} if announced else historical_gap_marks(raw[0], raw[-1], carry=True)
        modes = (
            ("official_overlay", "derived_nifty200")
            if label == "nifty200" and not announced
            else ("official_overlay",)
        )
        hexaware_exit = {}
        if announced:
            hexaware = keys["INE093A01033"]
            first_open = date(2020, 10, 23)
            series = raw[0][hexaware]
            if series.bars[series.date_to_idx[first_open]].open != 470.7:
                raise ValueError(
                    "Hexaware's verified exit open differs from retained evidence"
                )
            hexaware_exit = {
                day: {hexaware}
                for day in raw[-1]
                if first_open <= day <= date(2020, 10, 30)
            }
        for mode in modes:
            membership_audit = (
                {} if industry_coverage_trial or monthly_membership_trial else None
            )
            panel, blocked, coverage, tickers = sparse_membership_schedule(
                raw,
                keys,
                anchored,
                anchor_day,
                identity,
                windows,
                derived=derived if mode == "derived_nifty200" else None,
                membership_audit=membership_audit,
            )
            session_rows.extend(
                dict(universe=label, mode=mode, **row) for row in coverage
            )
            diagnostics.extend(
                {
                    "universe": label,
                    "mode": mode,
                    "symbol": row["symbol"],
                    "trading_ticker": ticker,
                    "previous_status": row["status"],
                    "positive_member_sessions": tickers[ticker][
                        "positive_member_sessions"
                    ],
                    "sessions_with_identity": tickers[ticker]["sessions_with_identity"],
                    "sessions_with_eq_quote": tickers[ticker]["sessions_with_eq_quote"],
                    "sessions_with_be_quote": tickers[ticker]["sessions_with_be_quote"],
                    "distinct_archive_isins": "|".join(
                        sorted(
                            {
                                isin
                                for stamp in lifetime[ticker].values()
                                for isin in stamp[2]
                            }
                        )
                    ),
                    "first_eq_print": str(lifetime[ticker].get("EQ", [""])[0]),
                    "last_eq_print": str(lifetime[ticker].get("EQ", ["", ""])[1]),
                    "first_be_print": str(lifetime[ticker].get("BE", [""])[0]),
                    "last_be_print": str(lifetime[ticker].get("BE", ["", ""])[1]),
                }
                for row in prior_tickers
                if row["universe"] == label
                for ticker in (notice_alias.get(row["symbol"], row["symbol"]),)
            )
            featured, ranks, orders = matrix_decisions(
                panel, actions, dated_membership=True
            )
            print(label, mode, "prepared", flush=True)
            if monthly_membership_trial:
                weights = {}

                def capture_membership_rank(
                    key, momentum, industries, day, weights=weights
                ):
                    if key == "breadth":
                        weights.setdefault(day, {})["ranked"] = tuple(momentum)
                    return rotation.peer_relative_rank(momentum, industries)

                for i in orders:
                    targets = rotation.targets(
                        featured,
                        i,
                        raw_series=panel[0],
                        rank_overlay=capture_membership_rank,
                    )["breadth"]
                    weights[panel[-1][i]]["selected"] = tuple(targets)
                monthly_membership_audit(
                    root,
                    panel,
                    {
                        i: weights[day]
                        for i, day in enumerate(panel[-1])
                        if day in weights
                    },
                    symbols,
                    identity,
                    windows,
                    active_events,
                    notice_path,
                    anchor_day,
                    membership_audit,
                )
                return
            if industry_coverage_trial:
                industry_sensitivity_accounts(
                    root,
                    snapshots,
                    panel,
                    featured,
                    ranks,
                    orders,
                    symbols,
                    membership_audit,
                    actions,
                    locks,
                    blocked,
                    zero,
                    hexaware_exit,
                    report_cross,
                )
                return
            if industry_leadership_trial:
                industry_leadership_accounts(
                    panel,
                    featured,
                    ranks,
                    orders,
                    actions,
                    locks,
                    blocked,
                    zero,
                    hexaware_exit,
                    report_cross,
                )
                return
            if membership_return_trial:
                membership_integrity_accounts(
                    root,
                    raw,
                    panel,
                    featured,
                    ranks,
                    orders,
                    keys,
                    anchored,
                    anchor_day,
                    identity,
                    notice_path,
                    notice_alias,
                    actions,
                    locks,
                    blocked,
                    zero,
                    hexaware_exit,
                    report_cross,
                    successor_corrected=successor_corrected,
                    volatility_trial=volatility_trial,
                    all_profiles_trial=all_profiles_trial,
                    successor_rank_trial=successor_rank_trial,
                    calibration_trial=calibration_trial,
                    symbols=symbols,
                    recovered_quotes_trial=recovered_quotes_trial,
                    duration_trial=duration_trial,
                    custody_repair_trial=custody_repair_trial,
                    selection_trial=selection_trial,
                    breadth_recovery_trial=breadth_recovery_trial,
                    calendar_receipt=calendar_receipt,
                    paper_output=paper_output,
                    verified_forward=verified_forward,
                    chronological_policy=chronological_policy,
                    switch_trial=switch_trial,
                    residual_trial=residual_trial,
                )
                return
            if sale_followup_trial:
                sale_followup_accounts(
                    panel,
                    featured,
                    ranks,
                    orders,
                    actions,
                    locks,
                    blocked,
                    zero,
                    hexaware_exit,
                    report_cross,
                )
                return
            if rank_capacity_trial:
                rank_capacity_accounts(
                    panel,
                    featured,
                    ranks,
                    orders,
                    actions,
                    locks,
                    blocked,
                    zero,
                    hexaware_exit,
                    report_cross,
                    study.HERE / f"{prefix}.json",
                )
                return
            if factor_study:
                if buffered_cost_only:
                    signal_audit = {} if signal_trial else None
                    pullback_audit = {} if pullback_trial else None
                    results = industry_accounts(
                        panel,
                        featured,
                        ranks,
                        orders,
                        actions,
                        locks,
                        blocked,
                        zero,
                        hexaware_exit,
                        report_cross,
                        audit_reference,
                        {},
                        buffered_cost_only=True,
                        retention_trial=retention_trial,
                        signal_audit=signal_audit,
                        pullback_audit=pullback_audit,
                        downside_trial=downside_trial,
                        allocation_trial=allocation_trial,
                    )
                    name = (
                        "nifty500_buffered_retention_study"
                        if retention_trial
                        else "nifty500_buffered_cost_audit"
                    )
                    if any(
                        (signal_trial, pullback_trial, downside_trial, allocation_trial)
                    ):
                        name = (
                            "nifty500_buffered_allocation_study"
                            if allocation_trial
                            else "nifty500_buffered_downside_study"
                            if downside_trial
                            else "nifty500_buffered_pullback_study"
                            if pullback_trial
                            else "nifty500_buffered_signal_study"
                        )
                        baseline = json.loads(
                            (
                                study.HERE / "nifty500_buffered_cost_audit.json"
                            ).read_text()
                        )["results"]
                        matched = {
                            (row["profile"], row["arm"], row["bps"]): row
                            for row in results
                        }
                        for row in baseline:
                            fresh = matched[row["profile"], row["arm"], row["bps"]]
                            for metric in (
                                "cagr",
                                "dd",
                                "win_rate_pct",
                                "new_entries",
                                "peak_drawdown_recovery",
                            ):
                                if row[metric] != fresh[metric]:
                                    raise ValueError(
                                        f"buffered study changed baseline {row['profile']} {row['arm']} {metric}"
                                    )
                    (study.HERE / f"{name}.json").write_text(
                        json.dumps(
                            {
                                "scope": "NIFTY_500",
                                "window": [str(study.START), str(study.END)],
                                "capital_inr": 1_000_000,
                                "round_trip_bps": [25, 35, 50, 100],
                                "baseline_sha256": hashlib.sha256(
                                    (study.HERE / f"{prefix}.json").read_bytes()
                                ).hexdigest(),
                                **(
                                    {
                                        **(
                                            {"signal_audit": signal_audit}
                                            if signal_trial
                                            else {}
                                        ),
                                        **(
                                            {"pullback_audit": pullback_audit}
                                            if pullback_trial
                                            else {}
                                        ),
                                        "source_sha256": {
                                            path.name: hashlib.sha256(
                                                path.read_bytes()
                                            ).hexdigest()
                                            for path in map(
                                                Path,
                                                (
                                                    __file__,
                                                    signal_funnel.__file__,
                                                    rotation.__file__,
                                                    precommitted.__file__,
                                                    return_quality.__file__,
                                                    utilization.__file__,
                                                ),
                                            )
                                        },
                                    }
                                    if any(
                                        (
                                            signal_trial,
                                            pullback_trial,
                                            downside_trial,
                                            allocation_trial,
                                        )
                                    )
                                    else {}
                                ),
                                "results": results,
                            },
                            indent=2,
                        )
                        + "\n"
                    )
                    return
                if post_market_session is not None:
                    session = NseBhavcopyProvider(
                        storage_root=root
                    )._read_cached_session(post_market_session)
                    buffered_post_market(
                        root,
                        panel,
                        featured,
                        actions,
                        locks,
                        blocked,
                        zero,
                        hexaware_exit,
                        meta,
                        session.sha256,
                    )
                    return
                if filing_rank_export is not None:
                    write_filing_rank_opportunities(
                        featured,
                        panel[0],
                        orders,
                        symbols,
                        identity,
                        filing_rank_export,
                    )
                    return
                if monthly_only:
                    rows.extend(
                        industry_accounts(
                            panel,
                            featured,
                            ranks,
                            orders,
                            actions,
                            locks,
                            blocked,
                            zero,
                            hexaware_exit,
                            report_cross,
                            audit_reference,
                            {},
                            monthly_only=True,
                        )
                    )
                    break
                source_root = fundamentals_root or root / "fundamentals"
                filings = {
                    manifest.parent.name: retained_annual_quality(
                        source_root, manifest.parent.name
                    )
                    for manifest in sorted(source_root.glob("*/fetch-manifest.json"))
                    if manifest.parent.name in notice_names
                    or manifest.parent.name in anchored
                }
                retained_count = len(filings)
                if quality_pdf_ledger is not None:
                    supplements = retained_pdf_quality(
                        quality_pdf_ledger, source_root.parent, root
                    )
                    for issuer, facts in supplements.items():
                        filings[issuer] = filings.get(issuer, ()) + facts
                quality_coverage, quality_orders = study_quality_orders(
                    featured,
                    panel[0],
                    orders,
                    symbols,
                    filings,
                )
                if not quality_coverage_only:
                    rows.extend(
                        industry_accounts(
                            panel,
                            featured,
                            ranks,
                            orders,
                            actions,
                            locks,
                            blocked,
                            zero,
                            hexaware_exit,
                            report_cross,
                            audit_reference,
                            quality_orders,
                            quality_only=quality_only,
                        )
                    )
                del panel, blocked, featured, ranks, orders
                continue
            if capacity_study:
                rows.extend(
                    capacity_accounts(
                        label,
                        panel,
                        featured,
                        ranks,
                        orders,
                        actions,
                        locks,
                        blocked,
                        zero,
                        hexaware_exit,
                        report_cross,
                        audit_reference,
                    )
                )
                del panel, blocked, featured, ranks, orders
                continue
            for model in ACTION_MATRIX_MODELS:
                for capital in (1_000_000, 2_500_000):
                    for bps in (25, 50, 100):
                        record = {}
                        for mark_policy, gap_marks in (
                            ("zero", zero),
                            ("carry", carry),
                        ):
                            if mark_policy == "carry" and (
                                announced or capital != 1_000_000 or bps != 25
                            ):
                                continue
                            curve, fills = matrix_account(
                                panel,
                                featured,
                                ranks,
                                orders,
                                model,
                                bps,
                                capital,
                                actions,
                                locks,
                                entry_blocked=blocked,
                                gap_marks=gap_marks,
                                announced_exits=hexaware_exit,
                            )
                            fill_audit = [] if annual_audit else None
                            metrics, _ = summarize(
                                panel,
                                curve,
                                fills,
                                bps,
                                report_cross,
                                share_actions=actions,
                                gap_marks=gap_marks,
                                audit_rows=fill_audit,
                            )
                            if annual_audit:
                                audit_output.extend(
                                    audited_account_rows(
                                        label,
                                        model,
                                        capital,
                                        bps,
                                        metrics,
                                        curve[-1],
                                        fills,
                                        fill_audit,
                                        audit_reference,
                                    )
                                )
                            record[mark_policy] = dict(
                                ending_nav_inr=curve[-1],
                                announced_exit_fills=[
                                    [str(fill[0]), *fill[1:]]
                                    for fill in fills
                                    if fill[3] == "SELL"
                                    and fill[2] in hexaware_exit.get(fill[0], ())
                                ],
                                historical_isin_entries=sorted(
                                    {
                                        fill[2]
                                        for fill in fills
                                        if fill[3] == "BUY" and fill[2] not in anchored
                                    }
                                ),
                                **metrics,
                            )
                        rows.append(
                            dict(
                                universe=label,
                                mode=mode,
                                model=model,
                                capital=capital,
                                bps=bps,
                                previous=controls[label, model, capital, bps],
                                **record,
                            )
                        )
                print(label, mode, model, "complete", flush=True)
            del panel, blocked, featured, ranks, orders
        del raw, zero, carry
    if factor_study:
        if monthly_only:
            study.write_csv(
                study.HERE / "nifty500_corrected_monthly_nav.csv",
                [
                    dict(
                        profile=row["profile"],
                        arm=row["arm"],
                        capital_inr=1_000_000,
                        bps=25,
                        month=month,
                        partial=month == "2026-12",
                        **record,
                    )
                    for row in rows
                    for month, record in row["monthly_nav"].items()
                ],
            )
            return
        if quality_only:
            name = "nifty500_single_year_roe_results"
        elif quality_coverage_only:
            name = (
                "nifty500_quality_triple_trace"
                if quality_pdf_ledger is None
                else "nifty500_quality_pdf_replay"
            )
        else:
            name = "nifty500_industry_factor"
        output = study.HERE / f"{name}.json"
        output.write_text(
            json.dumps(
                {
                    "scope": "NIFTY_500",
                    "window": [str(study.START), str(study.END)],
                    "baseline_sha256": hashlib.sha256(
                        (study.HERE / f"{prefix}.json").read_bytes()
                    ).hexdigest(),
                    "ranking": "50/50 absolute and same-industry momentum midrank, at least three peers",
                    "limitations": "October 2026 classifications; recently recovered names with unknown classification use baseline handling; incomplete historical membership",
                    "quality_coverage": quality_coverage,
                    "coverage_only": quality_coverage_only,
                    "issuer_manifests_examined": retained_count,
                    "issuer_manifest_set_sha256": hashlib.sha256(
                        "".join(
                            hashlib.sha256(
                                (
                                    source_root / symbol / "fetch-manifest.json"
                                ).read_bytes()
                            ).hexdigest()
                            for symbol in sorted(filings)
                            if (source_root / symbol / "fetch-manifest.json").is_file()
                        ).encode()
                    ).hexdigest(),
                    "pdf_ledger_sha256": (
                        hashlib.sha256(quality_pdf_ledger.read_bytes()).hexdigest()
                        if quality_pdf_ledger is not None
                        else None
                    ),
                    "results": rows,
                },
                indent=2,
            )
            + "\n"
        )
        return
    if capacity_study:
        write_capacity_results(rows, study.HERE / f"{prefix}.json")
        return
    if annual_audit:
        study.write_csv(study.HERE / "current_backtest_summary.csv", audit_output)
        return
    study.write_csv(study.HERE / f"{prefix}_coverage.csv", diagnostics)
    study.write_csv(study.HERE / f"{prefix}_sessions.csv", session_rows)
    (study.HERE / f"{prefix}.json").write_text(
        json.dumps(
            {
                "notice_sha256": hashlib.sha256(notice_path.read_bytes()).hexdigest(),
                "source_sha256": {
                    path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                    for path in map(
                        Path,
                        (
                            __file__,
                            precommitted.__file__,
                            precommitted_controls.__file__,
                            utilization.__file__,
                            shared.__file__,
                        ),
                    )
                },
                "verified_bonus_evidence": bonus_evidence,
                "previous_sha256": hashlib.sha256(prior_path.read_bytes()).hexdigest(),
                "announced_hexaware_exit": {
                    "source": "https://nsearchives.nseindia.com/corporate/HEXAWARE_21102020193702_Newspaperclipping.pdf",
                    "first_modeled_open": "2020-10-23",
                    "last_eligible_open": "2020-10-30",
                    "isin": "INE093A01033",
                }
                if announced
                else None,
                "derived_source": [
                    {
                        "start": str(s.effective_from),
                        "end": str(s.effective_to),
                        "sha256": s.identity_sha256,
                        "source": s.source,
                    }
                    for s in derived.snapshots
                ],
                "results": rows,
            },
            indent=2,
        )
        + "\n"
    )


CAPACITY_CAPITALS = (1_000_000, 2_500_000, 10_000_000, 50_000_000, 100_000_000)
CAPACITY_ARMS = (("scaling", None), ("adv_1pct", 0.01), ("adv_0_5pct", 0.005))
CAPACITY_SURCHARGE_ROUND_TRIP_BPS = 20


def capacity_accounts(
    label,
    panel,
    featured,
    ranks,
    orders,
    actions,
    locks,
    blocked,
    marks,
    announced_exits,
    report_cross,
    audit_reference,
):
    reference = precommitted.prior_traded_value(panel[0], panel[1][0])
    for model in ACTION_MATRIX_MODELS:
        for capital in CAPACITY_CAPITALS:
            for bps in (25, 50):
                for arm, fraction in CAPACITY_ARMS:
                    liquidity = (
                        None
                        if fraction is None
                        else precommitted.LiquidityBudget(reference, fraction)
                    )
                    charged_bps = (
                        bps
                        if liquidity is None
                        else bps + CAPACITY_SURCHARGE_ROUND_TRIP_BPS
                    )
                    curve, fills = matrix_account(
                        panel,
                        featured,
                        ranks,
                        orders,
                        model,
                        charged_bps,
                        capital,
                        actions,
                        locks,
                        entry_blocked=blocked,
                        gap_marks=marks,
                        announced_exits=announced_exits,
                        liquidity=liquidity,
                    )
                    stats, _ = summarize(
                        panel,
                        curve,
                        fills,
                        charged_bps,
                        report_cross,
                        share_actions=actions,
                        gap_marks=marks,
                    )
                    if arm == "scaling" and capital in CAPACITY_CAPITALS[:2]:
                        prior = audit_reference[label, model, capital, bps]
                        if not isclose(
                            curve[-1], prior["ending_nav_inr"], abs_tol=0.01
                        ) or any(
                            not isclose(stats[k], prior[k], rel_tol=1e-10, abs_tol=1e-8)
                            for k in (
                                *practical_gates.METRICS,
                                "new_entries",
                                "closed_round_trips",
                            )
                        ):
                            raise ValueError(
                                f"capacity baseline mismatch: {label} {model} {capital} {bps}"
                            )
                    yield {
                        "universe": label,
                        "profile": model,
                        "capital_inr": capital,
                        "base_round_trip_bps": bps,
                        "charged_round_trip_bps": charged_bps,
                        "arm": arm,
                        "limit_fraction": fraction,
                        "ending_nav_inr": curve[-1],
                        **stats,
                        **capacity_fill_audit(
                            fills, reference, liquidity, stats["turnover_inr"]
                        ),
                    }
        print(label, model, "capacity complete", flush=True)


def capacity_fill_audit(fills, reference, liquidity, turnover):
    gross = defaultdict(float)
    sleeves, sides = defaultdict(set), defaultdict(set)
    for day, _, symbol, side, quantity, price, _, sleeve in fills:
        gross[day, symbol] += quantity * price
        sleeves[day, symbol].add(sleeve)
        sides[day, symbol].add(side)
    if not isclose(sum(gross.values()), turnover, abs_tol=0.01):
        raise ValueError("participation ledger did not reconcile to turnover")
    shares = []
    no_reference = 0
    for (day, symbol), notional in gross.items():
        prior_value = reference(symbol, day)
        if prior_value:
            shares.append(notional / prior_value)
        else:
            no_reference += 1
        if liquidity is not None and (
            notional > liquidity.participation * prior_value + 0.01
            or not isclose(notional, liquidity.used[day, symbol], abs_tol=0.01)
        ):
            raise ValueError(f"aggregate liquidity cap mismatch: {day} {symbol}")
    if liquidity is not None and any(
        not isclose(amount, gross.get(key, 0), abs_tol=0.01)
        for key, amount in liquidity.used.items()
    ):
        raise ValueError("participation debits did not all reconcile to actual fills")
    ordered = sorted(shares)
    detail = {} if liquidity is None else liquidity.stats
    return {
        "buy_fills": sum(f[3] == "BUY" for f in fills),
        "sell_fills": sum(f[3] == "SELL" for f in fills),
        "gross_traded_instrument_sessions": len(gross),
        "traded_instrument_sessions_multiple_sleeves": sum(
            len(values) > 1 for values in sleeves.values()
        ),
        "traded_instrument_sessions_both_sides": sum(
            len(values) > 1 for values in sides.values()
        ),
        "traded_instrument_sessions_without_prior_reference": no_reference,
        "p95_gross_participation_pct": 100 * ordered[int(0.95 * (len(ordered) - 1))]
        if ordered
        else None,
        "max_gross_participation_pct": 100 * ordered[-1] if ordered else None,
        "traded_instrument_sessions_above_one_pct": sum(x > 0.01 for x in ordered),
        "traded_instrument_sessions_above_half_pct": sum(x > 0.005 for x in ordered),
        "buy_clipped_attempts": detail.get("buy_clipped_attempts", 0),
        "sell_clipped_attempts": detail.get("sell_clipped_attempts", 0),
        "buy_partial_attempts": detail.get("buy_partial_attempts", 0),
        "sell_partial_attempts": detail.get("sell_partial_attempts", 0),
        "buy_clipped_attempt_notional_inr": detail.get(
            "buy_clipped_attempt_notional_inr", 0.0
        ),
        "sell_clipped_attempt_notional_inr": detail.get(
            "sell_clipped_attempt_notional_inr", 0.0
        ),
        "queued_exits_at_cutoff": [] if liquidity is None else liquidity.terminal,
        "liquidity_surcharge_inr": 0
        if liquidity is None
        else turnover * CAPACITY_SURCHARGE_ROUND_TRIP_BPS / 20000,
    }


def rank_capacity_accounts(  # noqa: C901 - replay legacy controls and the four matched stress arms
    panel,
    featured,
    ranks,
    orders,
    actions,
    locks,
    blocked,
    marks,
    announced,
    report_cross,
    prior_path,
):
    days = panel[-1]
    weights = {
        i: rotation.targets(featured, i, raw_series=panel[0], peer_relative=True)
        for i in orders
    }
    reference = precommitted.prior_traded_value(panel[0], panel[1][0])
    allocation_path = study.HERE / "nifty500_buffered_allocation_study.json"
    expected = {
        (r["arm"], r["bps"]): r
        for r in json.loads(allocation_path.read_text())["results"]
        if r["profile"] == "breadth_buffer"
    }
    methods = {
        "alphabetical": "industry_relative",
        "rank_first": "industry_ranked_cash",
    }
    arms = (
        ("base_uncapped", None, 0),
        ("stress_uncapped", None, CAPACITY_SURCHARGE_ROUND_TRIP_BPS),
        ("adv_1pct", 0.01, CAPACITY_SURCHARGE_ROUND_TRIP_BPS),
        ("adv_0_5pct", 0.005, CAPACITY_SURCHARGE_ROUND_TRIP_BPS),
    )

    def replay(method, capital, charged, fraction, *, whole_shares, shadow=None):
        cap = (
            precommitted.LiquidityBudget(reference, fraction)
            if fraction is not None
            else None
        )
        terminal = {}
        curve, fills = matrix_account(
            panel,
            featured,
            ranks,
            weights,
            "breadth_buffer",
            charged,
            capital,
            actions,
            locks,
            entry_blocked=blocked,
            gap_marks=marks,
            announced_exits=announced,
            liquidity=cap,
            reserve_by_rank=method == "rank_first",
            allocation_events=shadow,
            whole_shares=whole_shares,
            terminal_state=terminal,
        )
        fractional = [
            quantity for _, _, _, _, quantity, *_ in fills if quantity != int(quantity)
        ]
        if fractional and whole_shares:
            raise ValueError("whole-share capacity replay produced a fractional fill")
        stats, _ = summarize(
            panel,
            curve,
            fills,
            charged,
            report_cross,
            share_actions=actions,
            gap_marks=marks,
        )
        end_residuals = [
            (symbol, float(qty - int(qty)))
            for sleeve in terminal.values()
            for symbol, qty in sleeve["holdings"].items()
            if qty != int(qty)
        ]
        return {
            "ending_nav_inr": curve[-1],
            "fractional_fills": len(fractional),
            "fractional_entitlement_sleeve_positions_at_cutoff": len(end_residuals),
            "fractional_entitlement_cutoff_mark_inr": sum(
                fraction
                * (
                    panel[0][s].bars[panel[0][s].date_to_idx[days[-1]]].close
                    if days[-1] in panel[0][s].date_to_idx
                    else marks[days[-1]][s]
                )
                for s, fraction in end_residuals
            ),
            "peak_drawdown_recovery": peak_drawdown_recovery(days, curve),
            **stats,
            **capacity_fill_audit(fills, reference, cap, stats["turnover_inr"]),
        }

    legacy = []
    keys = (
        *practical_gates.METRICS,
        "new_entries",
        "closed_round_trips",
        "fees_inr",
        "turnover_inr",
    )
    for method, name in methods.items():
        for charge in (25, 50):
            row = replay(
                method,
                CAPACITY_CAPITALS[0],
                charge,
                None,
                whole_shares=False,
                shadow=[],
            )
            if any(
                not isclose(
                    row[k], expected[name, charge][k], rel_tol=1e-10, abs_tol=1e-8
                )
                for k in keys
            ):
                raise ValueError(
                    f"10-lakh legacy allocation no longer reconciles for {method} at {charge} bps"
                )
            legacy.append(
                {
                    "method": method,
                    "charged_round_trip_bps": charge,
                    "fractional_fills": row["fractional_fills"],
                    **{k: row[k] for k in (*keys, "ending_nav_inr")},
                }
            )
    print("four 10-lakh allocation baselines reproduced", flush=True)

    rows = []
    for capital in CAPACITY_CAPITALS:
        for bps in (25, 50):
            for method in methods:
                controls = {}
                for arm, fraction, surcharge in arms:
                    charged = bps + surcharge
                    result = replay(
                        method, capital, charged, fraction, whole_shares=True
                    )
                    if fraction is None:
                        controls[charged] = result
                    comparison = {
                        "cost_only_cagr_delta_pp": controls[charged]["cagr"]
                        - controls[bps]["cagr"],
                        "cap_only_cagr_delta_pp": result["cagr"]
                        - controls[charged]["cagr"],
                    }
                    rows.append(
                        {
                            "universe": "nifty500",
                            "profile": "breadth_buffer",
                            "method": method,
                            "arm": arm,
                            "capital_inr": capital,
                            "base_round_trip_bps": bps,
                            "charged_round_trip_bps": charged,
                            "limit_fraction": fraction,
                            "drawdown_ceiling_pass": result["dd"] >= -25,
                            "return_band": practical_gates.return_band(result["cagr"]),
                            **comparison,
                            **result,
                        }
                    )
        print(f"matched rank capacity accounts complete at {capital:,} INR", flush=True)

    controls = {
        (r["capital_inr"], r["base_round_trip_bps"], r["arm"]): r
        for r in rows
        if r["method"] == "alphabetical"
    }
    for row in rows:
        if row["method"] == "rank_first":
            row["comparison_to_alphabetical"] = practical_gates.compare(
                row,
                controls[row["capital_inr"], row["base_round_trip_bps"], row["arm"]],
            )
    write_capacity_results(
        rows,
        prior_path,
        stem="nifty500_rank_priority_capacity",
        metadata={
            "legacy_10l_audit": legacy,
            "allocation_baseline_sha256": hashlib.sha256(
                allocation_path.read_bytes()
            ).hexdigest(),
            "source_sha256": {
                p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                for p in map(
                    Path,
                    (
                        __file__,
                        precommitted.__file__,
                        buffer.__file__,
                        utilization.__file__,
                        rotation.__file__,
                    ),
                )
            },
        },
    )


def write_capacity_results(
    rows, prior_path, *, stem="portfolio_capacity", metadata=None
):
    (study.HERE / f"{stem}.json").write_text(
        json.dumps(
            {
                "announced_exit_baseline_sha256": hashlib.sha256(
                    prior_path.read_bytes()
                ).hexdigest(),
                "runner_sha256": hashlib.sha256(
                    Path(__file__).read_bytes()
                ).hexdigest(),
                "charged_stress_surcharge_round_trip_bps": CAPACITY_SURCHARGE_ROUND_TRIP_BPS,
                **(metadata or {}),
                "results": rows,
            },
            indent=2,
        )
        + "\n"
    )
    study.write_csv(
        study.HERE / f"{stem}.csv",
        [
            {
                **{
                    key: value
                    for key, value in row.items()
                    if not isinstance(value, (list, dict))
                },
                "queued_exit_positions": len(row["queued_exits_at_cutoff"]),
                **row["return_quality"],
            }
            for row in rows
        ],
    )


def audited_account_rows(
    label, model, capital, bps, metrics, ending, fills, periods, reference
):
    prior = reference[label, model, capital, bps]
    fields = (
        *practical_gates.METRICS,
        "new_entries",
        "closed_round_trips",
        "mean_exposure_pct",
        "mean_cash_pct",
        "fees_inr",
        "turnover_inr",
    )
    if (
        not isclose(ending, prior["ending_nav_inr"], abs_tol=0.01)
        or any(
            not isclose(metrics[key], prior[key], rel_tol=1e-10, abs_tol=1e-8)
            for key in fields
        )
        or metrics["return_quality"] != prior["return_quality"]
    ):
        raise ValueError(
            f"audit differed from the saved announced-exit account: {label} {model} {capital} {bps}"
        )
    digest = hashlib.sha256(json.dumps(sorted(fills), default=str).encode()).hexdigest()
    quality = metrics["return_quality"]
    for period in periods:
        full = period["period"] == "full"
        yield {
            "universe": label,
            "profile": model,
            "starting_capital_inr": capital,
            "round_trip_bps": bps,
            **period,
            "net_cagr_pct": metrics["cagr"] if full else None,
            **{key: value if full else None for key, value in quality.items()},
            "full_account_fill_sha256": digest,
        }


def resolve_event_matrix(root, *, cupid_cutoff=False):  # noqa: C901 - matched action matrix with dated claims
    prior_file = study.HERE / "action_matrix.json"
    prior = json.loads(prior_file.read_text())
    old = {
        (r["universe"], r["model"], r["capital"], r["bps"]): r
        for r in prior["results"]
        if r["variant"] == "verified_actions"
    }
    extra = {leg[1] for _, _, _, _, legs, _ in DEMERGER_EVIDENCE for leg in legs} | {
        CHILD_SPLIT_ISIN
    }
    snapshots, prices, sessions = matrix_inputs(root, extra_isins=extra)
    panels = {
        label: build_panel(symbols, prices, sessions)[0]
        for label, (symbols, _) in snapshots.items()
    }
    all_results, evidence = [], {}
    for label, unfiltered in panels.items():
        if cupid_cutoff and label != "nifty500":
            continue
        panel = cupid_membership_sensitivity(unfiltered) if cupid_cutoff else unfiltered
        symbols = snapshots[label][0]
        actions, notices, revisions, audit = match_retained_actions(
            root, symbols, prices, sessions
        )
        if revisions != prior["evidence"][label]["revisions"]:
            raise ValueError("retained annual notice revisions changed")
        locks, accepted = verified_bonus_exceptions(
            panel, symbols, actions, notices, revisions, audit
        )
        print(label, "verified bonus identity repairs", len(accepted), flush=True)
        evidence[label] = accepted
        featured, ranks, orders = matrix_decisions(
            panel, actions, cupid_cutoff=cupid_cutoff
        )
        for model in ACTION_MATRIX_MODELS:
            for capital in (1_000_000, 2_500_000):
                for bps in (25, 50, 100):
                    curve, fills = matrix_account(
                        panel,
                        featured,
                        ranks,
                        orders,
                        model,
                        bps,
                        capital,
                        actions,
                        locks,
                    )
                    result, _ = summarize(
                        panel,
                        curve,
                        fills,
                        bps,
                        panels["nifty500"][1],
                        share_actions=actions,
                    )
                    remaining = action_stress(
                        panel, curve, fills, actions, notices, held_only=True
                    )
                    claims, marks, flags = verified_child_claims(
                        panel, symbols, fills, actions, prices, audit, bps
                    )
                    old_r = old[label, model, capital, bps]
                    combined = curve[-1] + marks[-1] if flags[-1] else None
                    years = ((study.END - study.START).days + 1) / 365.25
                    all_results.append(
                        {
                            "universe": label,
                            "model": model,
                            "capital": capital,
                            "bps": bps,
                            "before": {
                                **{k: old_r[k] for k in practical_gates.METRICS},
                                "unresolved_event_stress": old_r["entitlements"][
                                    "modeled_with_material_event_price_moves_removed"
                                ],
                            },
                            "after": result,
                            "residual": remaining,
                            "demerger_claims": claims,
                            "child_terminal_marks_inr": marks[-1],
                            "first_unpriced_claim_session": next(
                                (
                                    str(day)
                                    for day, ok in zip(panel[-1], flags, strict=True)
                                    if not ok
                                ),
                                None,
                            ),
                            "unpriced_claim_sessions": flags.count(False),
                            "child_sales_inr": 0,
                            "parent_plus_child_mark_terminal_cagr": 100
                            * ((combined / capital) ** (1 / years) - 1)
                            if combined is not None
                            else None,
                        }
                    )
            print(label, model, "complete", flush=True)
    sources = (
        __file__,
        precommitted.__file__,
        precommitted_controls.__file__,
        utilization.__file__,
        rotation.__file__,
    )
    filename = (
        "resolved_events_cupid_cutoff.json" if cupid_cutoff else "resolved_events.json"
    )
    (study.HERE / filename).write_text(
        json.dumps(
            {
                "baseline_sha256": hashlib.sha256(prior_file.read_bytes()).hexdigest(),
                "sources_sha256": {
                    Path(path).name: hashlib.sha256(Path(path).read_bytes()).hexdigest()
                    for path in sources
                },
                "bonus_evidence": evidence,
                "results": all_results,
            },
            indent=2,
        )
        + "\n"
    )


def supplement_agel_claims(root):
    """Value the verified 2018 AGEL distribution at observed listing and cutoff closes."""
    ex_date = date(2018, 4, 5)
    listing = date(2018, 6, 18)
    isin = "INE364U01010"
    provider = NseBhavcopyProvider(storage_root=root)
    marks = []
    for day in (listing, study.END):
        rows = provider._read_cached_session(day)
        matching = (
            []
            if rows is None
            else [
                row
                for row in rows.rows
                if row.symbol == "ADANIGREEN"
                and row.isin == isin
                and isin not in rows.invalid_keys
                and row.symbol not in rows.invalid_keys
            ]
        )
        if len(matching) != 1:
            raise ValueError(f"missing unambiguous official AGEL mark {day}")
        marks.append(float(matching[0].close))
    if any(
        date.fromisoformat(event[1]) <= ex_date for event in BONUS_IDENTITY_EVIDENCE
    ):
        raise ValueError(
            "earlier order path has changed; old fills cannot establish AGEL entitlement"
        )
    holdings = defaultdict(int)
    blocked = set()
    source = study.HERE / "action_matrix_fills.csv"
    with source.open() as stream:
        for row in csv.DictReader(stream):
            if row["variant"] != "verified_actions" or row["symbol"] != "ADANIENT":
                continue
            key = (row["universe"], row["model"], int(row["capital"]), int(row["bps"]))
            if row["day"] == str(ex_date):
                blocked.add(key)
            if row["day"] < str(ex_date):
                key = (
                    row["universe"],
                    row["model"],
                    int(row["capital"]),
                    int(row["bps"]),
                )
                holdings[key] += int(row["qty"]) * (1 if row["side"] == "BUY" else -1)
    rows = []
    for (universe, model, capital, bps), qty in sorted(holdings.items()):
        if qty <= 0 or (universe, model, capital, bps) in blocked:
            continue
        units, fraction = divmod(761 * qty, 1000)
        rows.append(
            {
                "universe": universe,
                "model": model,
                "capital": capital,
                "bps": bps,
                "pre_ex_adani_enterprises_shares": qty,
                "adani_green_shares": units,
                "unbooked_fraction_numerator": fraction,
                "fraction_denominator": 1000,
                "listing_day_raw_close": marks[0],
                "terminal_raw_close": marks[1],
                "listing_date_net_mark_inr": units * marks[0] * (1 - bps / 20000),
                "terminal_net_mark_inr": units * marks[1] * (1 - bps / 20000),
                "cash_proceeds_inr": 0,
            }
        )
    (study.HERE / "resolved_events_agel_claims.json").write_text(
        json.dumps(
            {
                "effective_ex_date": str(ex_date),
                "record_date": "2018-04-06",
                "first_trading_date": str(listing),
                "ratio": "761:1000",
                "isin": isin,
                "terminal_date": str(study.END),
                "scope": "frozen cohort only; uses unchanged pre-2021 parent fills; no continuous marks or cash reinvestment",
                "sources": [
                    "https://www.adanigreenenergy.com/-/media/Project/GreenEnergy/Investor-Downloads/Annual-Reports/FY19.pdf",
                    "https://www.steelcitynettrade.com/Circulars/Listing%20of%20Equity%20Shares%20of%20Adani%20Green%20Energy.pdf",
                ],
                "blocked_accounts_with_ex_date_parent_fills": sorted(blocked),
                "results": rows,
            },
            indent=2,
        )
        + "\n"
    )


def render_universe():
    sources = json.loads((study.HERE / "universe_sources.json").read_text())
    results = json.loads((study.HERE / "universe_results.json").read_text())["results"]
    with (study.HERE / "universe_coverage.csv").open() as stream:
        coverage = list(csv.DictReader(stream))
    by_id = {(r["universe"], r["model"], r["bps"]): r for r in results}
    lines = [
        "# Nifty 200 versus Nifty 500",
        "",
        "Exploratory comparison over the same 1 January 2015 through 14 December 2026 window, with ₹1 million starting cash, no leverage, prior-close decisions and 25, 50 and 100 bps round-trip modeled costs. The 2026 calendar result is partial. These are fixed official constituent snapshots and unadjusted Bhavcopy prices.",
        "",
        "| Universe | Official rows | Admitted | Exclusions |",
        "|---|---:|---:|---|",
    ]
    for label, snapshot in sources["snapshots"].items():
        counts = Counter(r["status"] for r in coverage if r["universe"] == label)
        included = counts.pop("included")
        exclusions = ", ".join(
            f"{v} {k.replace('_', ' ')}" for k, v in sorted(counts.items())
        )
        lines.append(
            f"| {label} | {snapshot['constituents']} | {included} | {exclusions} |"
        )
    lines += [
        "",
        f"Digest validation accepted {len(sources['archive_digests'])} archives including warm-up. The paired accounts share the same scored sessions. The retained official files declare the same October 15, 2026 snapshot window end, with Nifty 500 retrieved October 17 and Nifty 200 October 19. A fresh official download failed during this run. The archived snapshots are the source for both cohorts. See the [archive and index checksums](universe_sources.json) and [constituent-level coverage and exclusions](universe_coverage.csv).",
        "",
        "ISIN continuity is required. The sample excludes securities with any missing session after their first usable bar. That ex-post completeness filter adds selection bias, and a later listing enters only when its observed history satisfies the strategy gates. The liquidity filter uses at least ₹50 and ₹25 crore median 20-session turnover. The common entry safety check screens recent daily moves over 35%. Industry labels come from the snapshots. Unbooked splits, distributions, demergers and identifier changes can alter returns and rankings. Both cohorts use raw prices to avoid mixing price bases. Results cannot isolate the effect of universe size from selection, differences in constituent composition or these data limitations.",
        "",
        "## Matched results at 25 bps",
        "",
        "| Model | Nifty 200 CAGR / win / drawdown % | Nifty 500 CAGR / win / drawdown % | CAGR change, pp |",
        "|---|---:|---:|---:|",
    ]

    def display(row):
        return " / ".join(
            f"{row[key]:.2f}" if row[key] is not None else "—"
            for key in ("cagr", "win_rate_pct", "dd")
        )

    for row in results:
        if row["universe"] == "nifty500" and row["bps"] == 25:
            other = by_id["nifty200", row["model"], 25]
            lines.append(
                f"| {row['model']} | {display(other)} | {display(row)} | {row['cagr'] - other['cagr']:+.2f} |"
            )
    lines += [
        "",
        "Instrument win rate uses completed flat-to-flat episodes across sleeves, with fees. Cash and all daily holdings reconcile to modeled NAV within ₹0.01. Exact comparisons treat absolute changes below 1.00 percentage point as practical ties. The absolute 25% drawdown cap and return bands still apply. The reported regimes use the same prior-close Nifty 500 cohort median 20-session return for both portfolios. Rally is above +2%, bear is below −2%, and sideways includes both boundaries. Each strategy continues to use its own cohort data for decisions.",
        "",
        "| Universe and model | CAGR at 25 / 50 / 100 bps % | Mean invested % at 25 | Closed episodes at 25 | Fees at 25, ₹ | Worst calendar year at 25 | Completed recovery sessions at 25 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for row in results:
        if row["bps"] == 25:
            key = row["universe"], row["model"]
            costs = " / ".join(f"{by_id[*key, b]['cagr']:.2f}" for b in (25, 50, 100))
            annual = row["annual_return_pct"]
            year = min(annual, key=annual.get)
            recovery = row["return_quality"]["longest_completed_recovery_sessions"]
            lines.append(
                f"| {' / '.join(key)} | {costs} | {row['mean_exposure_pct']:.1f} | {row['closed_round_trips']} | {row['fees_inr']:,.0f} | {year} ({annual[year]:.2f}%) | {recovery} |"
            )
    lines += [
        "",
        "The [full JSON](universe_results.json) includes all costs, exact measurements, pairwise one-point decisions, turnover, annual results, downside and recovery, and common regime counts and mean daily returns. The [monthly CSV](universe_monthly.csv) includes fees, holdings, exposure, entries and net returns.",
        "",
        "Run `PYTHONPATH=research/rotation_challenger:. .venv/bin/python research/rotation_challenger/portfolio_research.py <retained-data-root> --compare-universes` from the repository root. The adjusted Nifty 200 [practical comparison](PRACTICAL_REPORT.md) is a separate experiment. Scheduled research continues to use Nifty 200 V3.",
    ]
    (study.HERE / "UNIVERSE_REPORT.md").write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--recover-nifty500-membership-reports":
        recover_monthly_membership_reports(Path(sys.argv[2]))
    elif (
        len(sys.argv) == 3 and sys.argv[1] == "--recover-nifty500-archived-constituents"
    ):
        recover_archived_constituents(Path(sys.argv[2]))
    elif (
        len(sys.argv) == 3
        and sys.argv[1] == "--verify-wrapped-nifty500-membership-reports"
    ):
        verify_wrapped_membership_reports(Path(sys.argv[2]))
    elif len(sys.argv) == 3 and sys.argv[1] == "--audit-nifty500-membership-reports":
        run_historical_quote_recovery(
            Path(sys.argv[2]),
            announced=True,
            factor_study=True,
            monthly_membership_trial=True,
        )
    elif len(sys.argv) == 3 and sys.argv[1] == "--buffered-industry-coverage-study":
        run_historical_quote_recovery(
            Path(sys.argv[2]),
            announced=True,
            factor_study=True,
            industry_coverage_trial=True,
        )
    elif len(sys.argv) == 3 and sys.argv[1] == "--buffered-industry-leadership":
        run_historical_quote_recovery(
            Path(sys.argv[2]),
            announced=True,
            factor_study=True,
            industry_leadership_trial=True,
        )
    elif (
        len(sys.argv) == 3 and sys.argv[1] == "--nifty500-membership-return-sensitivity"
    ):
        run_historical_quote_recovery(
            Path(sys.argv[2]),
            announced=True,
            factor_study=True,
            membership_return_trial=True,
        )
    elif len(sys.argv) == 3 and sys.argv[1] == "--audit-nifty500-legacy-calendar":
        audit_legacy_session_calendar(Path(sys.argv[2]))
    elif len(sys.argv) == 3 and sys.argv[1] == "--audit-nifty500-retained-roster-bars":
        retained_roster_bar_recovery(Path(sys.argv[2]))
    elif len(sys.argv) == 3 and sys.argv[1] == "--probe-nifty500-pre2015-membership":
        probe_pre_2015_nifty500_membership(Path(sys.argv[2]))
    elif len(sys.argv) == 3 and sys.argv[1] == "--recover-nifty500-pre2015-archive":
        recover_pre_2015_archive(Path(sys.argv[2]))
    elif len(sys.argv) == 3 and sys.argv[1] == "--nifty500-rank-first-duration":
        run_historical_quote_recovery(
            Path(sys.argv[2]),
            announced=True,
            factor_study=True,
            membership_return_trial=True,
            duration_trial=True,
        )
    elif len(sys.argv) == 3 and sys.argv[1] == "--nifty500-expanded-selection":
        run_historical_quote_recovery(
            Path(sys.argv[2]),
            announced=True,
            factor_study=True,
            membership_return_trial=True,
            recovered_quotes_trial=True,
            custody_repair_trial=True,
            selection_trial=True,
        )
    elif len(sys.argv) == 3 and sys.argv[1] == "--nifty500-expanded-breadth-recovery":
        run_historical_quote_recovery(
            Path(sys.argv[2]),
            announced=True,
            factor_study=True,
            membership_return_trial=True,
            recovered_quotes_trial=True,
            custody_repair_trial=True,
            breadth_recovery_trial=True,
        )
    elif (
        len(sys.argv) == 3
        and sys.argv[1] == "--nifty500-expanded-breadth-recovery-restored"
    ):
        run_historical_quote_recovery(
            Path(sys.argv[2]),
            announced=True,
            factor_study=True,
            membership_return_trial=True,
            recovered_quotes_trial=True,
            custody_repair_trial=True,
            breadth_recovery_trial=True,
            calendar_restore=True,
        )
    elif len(sys.argv) == 3 and sys.argv[1] in {
        "--nifty500-calendar-timing-robustness",
        "--nifty500-calendar-timing-unpriced",
        "--nifty500-calendar-timing-be-marks",
        "--nifty500-calendar-timing-be-vtl",
        "--nifty500-calendar-timing-be-vtl-eq-scale",
        "--nifty500-signed-volume-confirmation",
        "--nifty500-rank-first-correlation",
        "--nifty500-rank-first-cash-shortfall-retry",
        "--nifty500-rank-first-new-issuer-retry",
        "--nifty500-rank-first-retry-uncertainty",
        "--nifty500-rank-first-daily-only",
        "--nifty500-rank-first-daily-sideways-retention",
        "--nifty500-rank-first-daily-downside",
        "--nifty500-rank-first-daily-switching",
        "--nifty500-daily-company-outcomes",
        "--nifty500-daily-delivery-fee-evidence",
        "--nifty500-daily-delivery-replay",
        "--nifty500-daily-company-outcomes-with-delivery-evidence",
        "--nifty500-rank-first-daily-issuer-limit",
        "--nifty500-rank-first-daily-two-close",
        "--nifty500-daily-fresh-entries",
        "--nifty500-daily-fresh-entries-bear-only",
    }:
        run_historical_quote_recovery(
            Path(sys.argv[2]),
            announced=True,
            factor_study=True,
            membership_return_trial=True,
            recovered_quotes_trial=True,
            custody_repair_trial=True,
            calendar_restore=True,
            residual_trial={
                "--nifty500-calendar-timing-unpriced": "timing_unpriced",
                "--nifty500-calendar-timing-be-marks": "timing_be",
                "--nifty500-calendar-timing-be-vtl": "timing_be_vtl",
                "--nifty500-calendar-timing-be-vtl-eq-scale": "timing_be_vtl_eq_scale",
                "--nifty500-signed-volume-confirmation": "signed_volume",
                "--nifty500-rank-first-correlation": "correlation",
                "--nifty500-rank-first-cash-shortfall-retry": "cash_shortfall_retry",
                "--nifty500-rank-first-new-issuer-retry": "new_issuer_retry",
                "--nifty500-rank-first-retry-uncertainty": "retry_uncertainty",
                "--nifty500-rank-first-daily-only": "daily_only",
                "--nifty500-rank-first-daily-sideways-retention": "daily_sideways_retention",
                "--nifty500-rank-first-daily-downside": "daily_downside",
                "--nifty500-rank-first-daily-switching": "daily_switching",
                "--nifty500-daily-company-outcomes": "daily_company_outcomes",
                "--nifty500-daily-delivery-fee-evidence": "daily_delivery_fee_evidence",
                "--nifty500-daily-delivery-replay": "daily_delivery_replay",
                "--nifty500-daily-company-outcomes-with-delivery-evidence": "daily_company_outcomes_delivery",
                "--nifty500-rank-first-daily-issuer-limit": "daily_issuer_limit",
                "--nifty500-rank-first-daily-two-close": "daily_persistence",
                "--nifty500-daily-fresh-entries": "daily_entry",
                "--nifty500-daily-fresh-entries-bear-only": "daily_entry_bear",
            }.get(sys.argv[1], "timing"),
        )
    elif len(sys.argv) == 2 and sys.argv[1] == "--nifty500-shortlist-calibration":
        shortlist_calibration_audit(
            study.HERE / "nifty500_full_pool_volatility_diagnostic_2026-12-16.json",
            study.HERE / "nifty500_shortlist_calibration_2026-12-16.json",
        )
    elif (
        len(sys.argv) == 3
        and sys.argv[1] == "--nifty500-full-pool-volatility-diagnostic"
    ):
        run_historical_quote_recovery(
            Path(sys.argv[2]),
            announced=True,
            factor_study=True,
            membership_return_trial=True,
            recovered_quotes_trial=True,
            custody_repair_trial=True,
            calendar_restore=True,
            residual_trial="volatility",
        )
    elif len(sys.argv) == 3 and sys.argv[1] == "--nifty500-market-residual-diagnostic":
        run_historical_quote_recovery(
            Path(sys.argv[2]),
            announced=True,
            factor_study=True,
            membership_return_trial=True,
            recovered_quotes_trial=True,
            custody_repair_trial=True,
            calendar_restore=True,
            residual_trial=True,
        )
    elif len(sys.argv) == 3 and sys.argv[1] == "--nifty500-discretionary-switches":
        run_historical_quote_recovery(
            Path(sys.argv[2]),
            announced=True,
            factor_study=True,
            membership_return_trial=True,
            recovered_quotes_trial=True,
            custody_repair_trial=True,
            calendar_restore=True,
            switch_trial=True,
        )
    elif len(sys.argv) == 3 and sys.argv[1] in {
        "--nifty500-rank-first-drawdown",
        "--nifty500-rank-first-issuer-cap",
        "--nifty500-rank-first-issuer-cap-daily",
        "--nifty500-rank-first-issuer-cap-trend",
        "--nifty500-rank-first-issuer-cap-replacements",
        "--nifty500-rank-first-execution-durability",
    }:
        source = (
            study.HERE
            / "nifty500_fixed_chronology_freeze_eq_scale_3566596b3555f3e7.json"
        )
        frozen = json.loads(source.read_bytes())
        source_names = (
            "nifty500_daily_fresh_entries_2026-12-16.json",
            "nifty500_calendar_timing_be_vtl_eq_scale_2026-12-16.json",
            "universe_sources.json",
        )
        for name in source_names:
            if (
                hashlib.sha256((study.HERE / name).read_bytes()).hexdigest()
                != frozen["source_sha256"][name]
            ):
                raise ValueError(
                    f"drawdown study input differs from corrected chronology: {name}"
                )
        attribution = {
            "round_trip_bps": frozen["round_trip_bps"],
            "start_inr": frozen["start_inr"],
            "source_sha256": {
                **{name: frozen["source_sha256"][name] for name in source_names},
                source.name: hashlib.sha256(source.read_bytes()).hexdigest(),
                Path(__file__).name: hashlib.sha256(
                    Path(__file__).read_bytes()
                ).hexdigest(),
            },
            "drawdown_attribution": sys.argv[1] == "--nifty500-rank-first-drawdown",
            "issuer_cap": sys.argv[1] == "--nifty500-rank-first-issuer-cap",
            "issuer_cap_daily": sys.argv[1] == "--nifty500-rank-first-issuer-cap-daily",
            "issuer_cap_trend": sys.argv[1] == "--nifty500-rank-first-issuer-cap-trend",
            "issuer_cap_replacements": sys.argv[1]
            == "--nifty500-rank-first-issuer-cap-replacements",
            "execution_durability": sys.argv[1]
            == "--nifty500-rank-first-execution-durability",
        }
        if attribution["execution_durability"]:
            engine = Path(precommitted.__file__)
            attribution["source_sha256"][engine.name] = hashlib.sha256(
                engine.read_bytes()
            ).hexdigest()
        if (
            attribution["issuer_cap_daily"]
            or attribution["issuer_cap_trend"]
            or attribution["issuer_cap_replacements"]
        ):
            name = "nifty500_rank_first_issuer_cap_2026-12-17.json"
            raw = (study.HERE / name).read_bytes()
            cap_control = json.loads(raw)
            for pinned in source_names:
                if (
                    cap_control["source_sha256"][pinned]
                    != attribution["source_sha256"][pinned]
                ):
                    raise ValueError(f"cap control used a different source: {pinned}")
            attribution["source_sha256"][name] = hashlib.sha256(raw).hexdigest()
        run_historical_quote_recovery(
            Path(sys.argv[2]),
            announced=True,
            factor_study=True,
            membership_return_trial=True,
            recovered_quotes_trial=True,
            custody_repair_trial=True,
            calendar_restore=True,
            chronological_policy=attribution,
            residual_trial="chronology_eq_scale",
        )
    elif len(sys.argv) == 3 and sys.argv[1] in {
        "--nifty500-rank-first-execution-stress-2021",
        "--nifty500-r1-benchmark-controls",
    }:
        root = Path(sys.argv[2])
        baseline = "nifty500_fixed_chronology_eq_scale_2021_ee6a72de272ba8b2.json"
        freeze_name = baseline.replace("_chronology_", "_chronology_freeze_", 1)
        raw = (study.HERE / freeze_name).read_bytes()
        frozen = json.loads(raw)
        reference = json.loads((study.HERE / baseline).read_bytes())
        if (
            reference["freeze_sha256"] != hashlib.sha256(raw).hexdigest()
            or retained_2021_warmup(root) != frozen["warmup_archive_digests"]
            or frozen["profile"] != PAPER_PROFILE
        ):
            raise ValueError(
                "execution stress requires the exact frozen 2021 warm-up and profile"
            )
        revised = {"portfolio_research.py", "precommitted.py"}
        for name, digest in frozen["source_sha256"].items():
            if (
                name not in revised
                and hashlib.sha256((study.HERE / name).read_bytes()).hexdigest()
                != digest
            ):
                raise ValueError(f"2021 execution stress changed frozen source: {name}")
        frozen["execution_chronology_reference"] = reference
        frozen["execution_source_sha256"] = {
            **frozen["source_sha256"],
            **{
                name: hashlib.sha256((study.HERE / name).read_bytes()).hexdigest()
                for name in (*sorted(revised), baseline, freeze_name)
            },
        }
        if sys.argv[1] == "--nifty500-r1-benchmark-controls":
            stress_name = "nifty500_rank_first_execution_stress_2021_2026-12-17.json"
            stress_raw = (study.HERE / stress_name).read_bytes()
            frozen["benchmark_controls_native_2021"] = json.loads(stress_raw)
            frozen["execution_source_sha256"][stress_name] = hashlib.sha256(
                stress_raw
            ).hexdigest()
        run_historical_quote_recovery(
            root,
            announced=True,
            factor_study=True,
            membership_return_trial=True,
            recovered_quotes_trial=True,
            custody_repair_trial=True,
            calendar_restore=True,
            chronological_policy=frozen,
            residual_trial="chronology_eq_scale",
        )
    elif len(sys.argv) == 3 and sys.argv[1] == "--nifty500-daily-chronology-2021":
        root = Path(sys.argv[2])
        run_historical_quote_recovery(
            root,
            announced=True,
            factor_study=True,
            membership_return_trial=True,
            recovered_quotes_trial=True,
            custody_repair_trial=True,
            calendar_restore=True,
            chronological_policy=freeze_daily_chronology(root),
            residual_trial="chronology_eq_scale",
        )
    elif len(sys.argv) == 3 and sys.argv[1] in {
        "--nifty500-fixed-chronology",
        "--nifty500-fixed-chronology-eq-scale",
        "--nifty500-fixed-chronology-eq-scale-2021",
    }:
        eq_scale = sys.argv[1] != "--nifty500-fixed-chronology"
        root = Path(sys.argv[2])
        warmup_archives = (
            retained_2021_warmup(root) if sys.argv[1].endswith("-2021") else None
        )
        run_historical_quote_recovery(
            root,
            announced=True,
            factor_study=True,
            membership_return_trial=True,
            recovered_quotes_trial=True,
            custody_repair_trial=True,
            calendar_restore=True,
            chronological_policy=freeze_chronological_policy(
                eq_scale=eq_scale, warmup_archives=warmup_archives
            ),
            residual_trial="chronology_eq_scale" if eq_scale else False,
        )
    elif (
        len(sys.argv) == 3 and sys.argv[1] == "--nifty500-expanded-calendar-restoration"
    ):
        run_historical_quote_recovery(
            Path(sys.argv[2]),
            announced=True,
            factor_study=True,
            membership_return_trial=True,
            recovered_quotes_trial=True,
            custody_repair_trial=True,
            calendar_restore=True,
        )
    elif len(sys.argv) == 4 and sys.argv[1] == "--paper-forward-calendar-preview":
        print(
            json.dumps(
                paper_forward_calendar_preview(
                    Path(sys.argv[2]), date.fromisoformat(sys.argv[3])
                ),
                indent=2,
            )
        )
    elif len(sys.argv) >= 2 and sys.argv[1] in {
        "--paper-evening",
        "--paper-evening-forward",
        "--paper-inception",
        "--paper-morning",
        "--paper-confirm-no-orders",
    }:
        try:
            if len(sys.argv) != 4:
                raise ValueError(
                    "daily research expects a data root and IST session date"
                )
            command, root, day = (
                sys.argv[1],
                Path(sys.argv[2]),
                date.fromisoformat(sys.argv[3]),
            )
            if command in {"--paper-morning", "--paper-confirm-no-orders"}:
                row = paper_daily_morning(
                    root,
                    day,
                    retain=command == "--paper-confirm-no-orders",
                    ranked_source=True,
                    no_orders_only=command == "--paper-confirm-no-orders",
                )
            else:
                row = paper_daily_ranked_evening(
                    root,
                    day,
                    initialize=command == "--paper-inception",
                    with_forward=command == "--paper-evening-forward",
                )
            print(json.dumps(row, indent=2, allow_nan=False))
        except (OSError, KeyError, TypeError, ValueError) as error:
            print(
                json.dumps(
                    {
                        "profile": PAPER_DAILY_PROFILE,
                        "status": "UNAVAILABLE",
                        "reason": str(error),
                        "observed_purchases": 0,
                        "confirmed_paper_limits": [],
                    }
                )
            )
            sys.exit(1)
    elif len(sys.argv) == 4 and sys.argv[1] in {
        "--paper-native-daily-init",
        "--paper-native-daily-evening",
        "--paper-native-daily-morning",
        "--paper-native-daily-confirm",
        "--paper-native-daily-diagnostic",
    }:
        try:
            command, root, day = (
                sys.argv[1],
                Path(sys.argv[2]),
                date.fromisoformat(sys.argv[3]),
            )
            if command == "--paper-native-daily-diagnostic":
                row = paper_daily_historical_diagnostic(root, day)
            elif command in {
                "--paper-native-daily-morning",
                "--paper-native-daily-confirm",
            }:
                row = paper_daily_morning(
                    root, day, retain=command.endswith("-confirm")
                )
            else:
                row = paper_daily_evening(
                    root, day, initialize=command.endswith("-init")
                )
            print(json.dumps(row, indent=2, allow_nan=False))
        except (OSError, ValueError, TypeError, KeyError) as error:
            print(
                json.dumps(
                    {
                        "status": "UNAVAILABLE",
                        "reason": str(error),
                        "observed_purchases": 0,
                        "confirmed_paper_limits": [],
                        "forecast": None,
                    }
                )
            )
            sys.exit(1)
    elif len(sys.argv) == 4 and sys.argv[1] == "--paper-entry-assessment":
        print(
            json.dumps(
                paper_daily_entry_assessment(
                    Path(sys.argv[2]), date.fromisoformat(sys.argv[3])
                ),
                indent=2,
                allow_nan=False,
            )
        )
    elif len(sys.argv) == 3 and sys.argv[1] == "--paper-forecast-baseline":
        print(
            json.dumps(
                paper_pooled_forecast_baseline(date.fromisoformat(sys.argv[2])),
                indent=2,
                allow_nan=False,
            )
        )
    elif len(sys.argv) == 4 and sys.argv[1] == "--paper-forecast":
        try:
            forecast = retain_paper_forecast(
                Path(sys.argv[2]), date.fromisoformat(sys.argv[3])
            )
            print(json.dumps(forecast, indent=2, allow_nan=False))
        except (OSError, ValueError, TypeError, KeyError) as error:
            print(json.dumps({"status": "UNAVAILABLE", "reason": str(error)}))
            sys.exit(1)
    elif len(sys.argv) == 3 and sys.argv[1] == "--paper-forecast-score":
        print(
            json.dumps(
                score_paper_forecasts(Path(sys.argv[2])), indent=2, allow_nan=False
            )
        )
    elif len(sys.argv) == 4 and sys.argv[1] == "--paper-five-session-confirm-no-orders":
        try:
            confirmation = retain_paper_no_order_confirmation(
                Path(sys.argv[2]), date.fromisoformat(sys.argv[3])
            )
            print(json.dumps(confirmation, indent=2, allow_nan=False))
        except (OSError, ValueError, TypeError, KeyError) as error:
            print(json.dumps({"status": "UNAVAILABLE", "reason": str(error)}))
            sys.exit(1)
    elif len(sys.argv) == 5 and sys.argv[1] == "--paper-entry-morning":
        try:
            paper = paper_daily_entry_morning(
                Path(sys.argv[2]), date.fromisoformat(sys.argv[3]), Path(sys.argv[4])
            )
            print(json.dumps(paper, indent=2, allow_nan=False))
        except (OSError, ValueError, TypeError, KeyError) as error:
            print(json.dumps({"status": "UNAVAILABLE", "reason": str(error)}))
            sys.exit(1)
    elif len(sys.argv) in {4, 5} and sys.argv[1] == "--paper-follow-up":
        prior = Path(sys.argv[4]) if len(sys.argv) == 5 else None
        evidence = paper_measure_watchlist(
            Path(sys.argv[2]), date.fromisoformat(sys.argv[3]), prior
        )
        print(json.dumps(evidence, indent=2, allow_nan=False))
    elif len(sys.argv) == 4 and sys.argv[1] == "--paper-decision-parity":
        evidence = paper_parity_audit(
            Path(sys.argv[2]), date.fromisoformat(sys.argv[3])
        )
        print(json.dumps(evidence, indent=2, allow_nan=False))
    elif len(sys.argv) in {4, 5} and sys.argv[1] in {
        "--paper-five-session-evening",
        "--paper-five-session-evening-forward",
        "--paper-five-session-morning",
        "--paper-five-session-inception",
        "--paper-five-session-continuation",
    }:
        try:
            root, day = Path(sys.argv[2]), date.fromisoformat(sys.argv[3])
            dedicated = root.resolve() / "paper-observations-v1" / "rank-first"
            destination = Path(sys.argv[4]) if len(sys.argv) == 5 else dedicated
            with_forward = sys.argv[1] == "--paper-five-session-evening-forward"
            if with_forward and (destination != dedicated or day <= date(2026, 12, 16)):
                raise ValueError(
                    "forward handoff requires the dedicated current paper watchlist"
                )
            if destination == dedicated and (
                dedicated.parent.is_symlink() or not dedicated.parent.is_dir()
            ):
                raise ValueError(
                    "the established paper evidence directory is unavailable"
                )
            if (
                destination.resolve().is_relative_to(root.resolve())
                and destination.resolve() != dedicated
            ):
                raise ValueError(
                    "paper artifacts require an isolated directory outside the market-data root"
                )
            if sys.argv[1] == "--paper-five-session-morning":
                projection = paper_morning_projection(root, destination, day)
                print(json.dumps(projection, indent=2))
            elif sys.argv[1] == "--paper-five-session-inception" or (
                sys.argv[1]
                in {
                    "--paper-five-session-evening",
                    "--paper-five-session-evening-forward",
                }
                and day > study.END
            ):
                if destination == dedicated:
                    destination.mkdir(mode=0o700, exist_ok=True)
                row = paper_watchlist(
                    root,
                    day,
                    destination,
                    initialize=sys.argv[1] == "--paper-five-session-inception",
                )
                if destination == dedicated:
                    assessment = retain_current_paper_entry_assessment(
                        root, destination, day, with_forward=with_forward
                    )
                    if assessment is not None:
                        print(
                            json.dumps(
                                {
                                    "decision": row,
                                    "entry_assessment": assessment,
                                    "paper_summary": paper_entry_summary(assessment),
                                },
                                indent=2,
                            )
                        )
                        sys.exit(0)
                print(json.dumps(row, indent=2))
            else:
                if day < study.END:
                    raise ValueError(
                        "paper close predates its verified portfolio checkpoint"
                    )
                _, following = paper_calendar_pair(root, day)
                forward = (
                    forward_paper_sources(root, study.END, day, following)
                    if day > study.END
                    else {}
                )
                if destination == dedicated:
                    destination.mkdir(mode=0o700, exist_ok=True)
                with patch.object(study, "END", day):
                    run_historical_quote_recovery(
                        root,
                        announced=True,
                        factor_study=True,
                        membership_return_trial=True,
                        recovered_quotes_trial=True,
                        custody_repair_trial=True,
                        calendar_restore=True,
                        paper_output=(destination, following),
                        verified_forward=forward,
                    )
        except (OSError, KeyError, TypeError, ValueError) as error:
            print(
                json.dumps(
                    {
                        "profile": paper_preferred_profile()[0],
                        "status": "UNAVAILABLE",
                        "reason": str(error),
                    }
                )
            )
            sys.exit(1)
    elif len(sys.argv) == 4 and sys.argv[1] == "--paper-warmup-audit":
        print(
            json.dumps(
                paper_warmup_audit(Path(sys.argv[2]), date.fromisoformat(sys.argv[3])),
                indent=2,
            )
        )
    elif (
        len(sys.argv) == 3 and sys.argv[1] == "--nifty500-recovered-successor-baseline"
    ):
        run_historical_quote_recovery(
            Path(sys.argv[2]),
            announced=True,
            factor_study=True,
            membership_return_trial=True,
            recovered_quotes_trial=True,
            custody_repair_trial=True,
        )
    elif len(sys.argv) == 3 and sys.argv[1] == "--nifty500-recovered-quote-baseline":
        run_historical_quote_recovery(
            Path(sys.argv[2]),
            announced=True,
            factor_study=True,
            membership_return_trial=True,
            recovered_quotes_trial=True,
        )
    elif len(sys.argv) == 3 and sys.argv[1] == "--nifty500-core-rank-calibration":
        run_historical_quote_recovery(
            Path(sys.argv[2]),
            announced=True,
            factor_study=True,
            membership_return_trial=True,
            calibration_trial=True,
        )
    elif len(sys.argv) == 3 and sys.argv[1] == "--nifty500-irctc-and-high-proximity":
        run_historical_quote_recovery(
            Path(sys.argv[2]),
            announced=True,
            factor_study=True,
            membership_return_trial=True,
            all_profiles_trial=True,
            successor_rank_trial=True,
        )
    elif len(sys.argv) == 3 and sys.argv[1] == "--nifty500-corrected-lagged-profiles":
        run_historical_quote_recovery(
            Path(sys.argv[2]),
            announced=True,
            factor_study=True,
            membership_return_trial=True,
            all_profiles_trial=True,
        )
    elif len(sys.argv) == 3 and sys.argv[1] == "--nifty500-volatility-cap":
        run_historical_quote_recovery(
            Path(sys.argv[2]),
            announced=True,
            factor_study=True,
            membership_return_trial=True,
            volatility_trial=True,
        )
    elif len(sys.argv) == 3 and sys.argv[1] == "--nifty500-membership-successor-replay":
        run_historical_quote_recovery(
            Path(sys.argv[2]),
            announced=True,
            factor_study=True,
            membership_return_trial=True,
            successor_corrected=True,
        )
    elif len(sys.argv) == 3 and sys.argv[1] == "--buffered-sale-followup-study":
        run_historical_quote_recovery(
            Path(sys.argv[2]),
            announced=True,
            factor_study=True,
            sale_followup_trial=True,
        )
    elif len(sys.argv) == 3 and sys.argv[1] == "--rank-priority-capacity":
        run_historical_quote_recovery(
            Path(sys.argv[2]),
            announced=True,
            capacity_study=True,
            rank_capacity_trial=True,
        )
    elif len(sys.argv) == 3 and sys.argv[1] in {
        "--buffered-cost-audit",
        "--buffered-retention-study",
        "--buffered-signal-study",
        "--buffered-pullback-study",
        "--buffered-downside-study",
        "--buffered-allocation-study",
    }:
        run_historical_quote_recovery(
            Path(sys.argv[2]),
            announced=True,
            factor_study=True,
            buffered_cost_only=True,
            retention_trial=sys.argv[1] == "--buffered-retention-study",
            signal_trial=sys.argv[1] == "--buffered-signal-study",
            pullback_trial=sys.argv[1] == "--buffered-pullback-study",
            downside_trial=sys.argv[1] == "--buffered-downside-study",
            allocation_trial=sys.argv[1] == "--buffered-allocation-study",
        )
    elif len(sys.argv) == 4 and sys.argv[1] == "--buffered-post-market":
        day = date.fromisoformat(sys.argv[3])
        with patch.object(study, "END", day):
            run_historical_quote_recovery(
                Path(sys.argv[2]),
                announced=True,
                factor_study=True,
                post_market_session=day,
            )
    elif len(sys.argv) == 5 and sys.argv[1] == "--filing-ceiling":
        filing_ceiling(*(Path(value) for value in sys.argv[2:]))
    elif len(sys.argv) == 7 and sys.argv[1] == "--filing-recheck":
        filing_gate_recheck(*(Path(value) for value in sys.argv[2:]))
    elif "--recover-historical-quotes" in sys.argv[2:]:
        run_historical_quote_recovery(
            Path(sys.argv[1]),
            announced="--announced-exit" in sys.argv[2:],
            annual_audit="--annual-audit" in sys.argv[2:],
            capacity_study="--capacity-study" in sys.argv[2:],
            factor_study="--factor-study" in sys.argv[2:],
            quality_coverage_only="--quality-coverage-only" in sys.argv[2:],
            monthly_only="--monthly-only" in sys.argv[2:],
            quality_only="--quality-only" in sys.argv[2:],
            filing_rank_export=(
                Path(sys.argv[sys.argv.index("--filing-rank-export") + 1])
                if "--filing-rank-export" in sys.argv[2:]
                else None
            ),
            quality_pdf_ledger=(
                Path(sys.argv[sys.argv.index("--quality-pdf-ledger") + 1])
                if "--quality-pdf-ledger" in sys.argv[2:]
                else None
            ),
            fundamentals_root=(
                Path(sys.argv[sys.argv.index("--fundamentals-root") + 1])
                if "--fundamentals-root" in sys.argv[2:]
                else None
            ),
        )
    elif "--membership-sensitivity" in sys.argv[2:]:
        run_membership_sensitivity(Path(sys.argv[1]))
    elif "--supplement-agel" in sys.argv[2:]:
        supplement_agel_claims(Path(sys.argv[1]))
    elif "--resolve-events" in sys.argv[2:]:
        resolve_event_matrix(
            Path(sys.argv[1]), cupid_cutoff="--cupid-cutoff" in sys.argv[2:]
        )
    elif "--performance-gap" in sys.argv[2:]:
        run_performance_gap(Path(sys.argv[1]))
    elif "--action-matrix" in sys.argv[2:]:
        run_action_matrix(Path(sys.argv[1]))
    elif "--reconcile-breadth" in sys.argv[2:]:
        reconcile_breadth(Path(sys.argv[1]))
    elif "--capital-sensitivity" in sys.argv[2:]:
        run_universes(Path(sys.argv[1]), capital_only=True)
    elif "--compare-universes" in sys.argv[2:]:
        run_universes(Path(sys.argv[1]))
        render_universe()
    elif "--nifty200-legacy" in sys.argv[2:]:
        main()
    elif len(sys.argv) == 2:
        run_historical_quote_recovery(
            Path(sys.argv[1]), announced=True, factor_study=True
        )
    else:
        raise SystemExit("Specify a retained-data root and an optional named study.")
