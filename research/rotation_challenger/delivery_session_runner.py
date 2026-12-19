"""Scheduled companion for explicitly initialized, isolated paper ledgers only."""

import argparse
import json
import os
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import delivery_portfolio_view
import delivery_session_ledger as ledger

from swing_trading_ai_assistant.historical_evaluation import bounded_actions

DIRECTORY = "rank-first-delivery-simulation-v1"


def _selection(close, morning=None):
    """Separate target selection from clearance and simulated reservation."""
    case = close["case"]
    targets = close["receipt"]["targets"]
    states = case["action_states"]
    plan = close["receipt"]["plan"]
    reserved = {r["symbol"]: r["shares"] for r in plan["additions"]}
    projected = (
        reserved
        if morning is None
        else {
            name: order[0]
            for book in morning["orders"].values()
            for name, order in book["buys"].items()
        }
    )
    rows = []
    for name in dict.fromkeys([*case["shortlist"], *targets]):
        evening_state = states.get(name)
        current = None if morning is None else morning["action_states"].get(name)
        clear = ledger.planner.CLEAR
        if name not in targets:
            status = "OUTSIDE_ALLOCATION_TARGETS"
        elif evening_state != clear:
            status = "EVENING_CLEARANCE_BLOCKED"
        elif name not in reserved:
            status = "NO_ADDITION_RESERVED"
        elif morning is not None and current != clear:
            status = "MORNING_CLEARANCE_BLOCKED"
        else:
            status = "SIMULATED_PURCHASE"
        expected = reserved.get(name) if status == "SIMULATED_PURCHASE" else None
        if projected.get(name) != expected:
            raise ValueError("projection differs from cleared reservation")
        rows.append(
            {
                "symbol": name,
                "selected": name in targets,
                "evening_state": evening_state,
                "morning_state": current,
                "status": status,
                "simulated_shares": expected,
            }
        )
    if not (reserved.keys() | projected.keys()) <= set(targets):
        raise ValueError("purchase outside allocation targets")
    return {
        "selection": rows,
        "blocked_target_count": sum(r["status"].endswith("_BLOCKED") for r in rows),
    }


def _capture_notices(root, day, morning):
    first, last = (
        (day, day)
        if morning
        else (
            day + timedelta(days=1),
            day + timedelta(days=max(3, len(ledger.planner.gap.dates(day)))),
        )
    )
    try:
        response = bounded_actions.capture(root, first, last, prospective=True)
    except (ValueError, OSError):
        return {"state": "UNAVAILABLE", "coverage_proven": False}
    return {
        "state": "OBSERVED_ONLY",
        "coverage_proven": False,
        "digest": response["identity"],
        "row_count": len(response["rows"]),
    }


def _observations(root, day, row):
    engine = ledger.engine
    cutoff = datetime.fromisoformat(row["recorded_at"])
    schedule = tuple(r for r in engine.verified_paper_schedules(root) if r[0] <= cutoff)
    previous, _ = engine.paper_calendar_pair(root, day, morning=True, calendar=schedule)
    _, watch, header, stamp, _ = engine.paper_daily_source(
        root, previous, schedule, cutoff, ranked_source=True
    )
    if (
        header["receipt_digest"] != row["ranking_receipt"]
        or row["shortlist"] != watch["shortlist"]
    ):
        raise ValueError("different unassessed ranking")
    ids = engine.paper_followup_identities(root, watch, stamp)
    states = engine.paper_daily_action_states(root, ids, day, cutoff)
    fact = engine.paper_followup_calendar(root, schedule, day, cutoff)
    if fact["state"] != "TRADING" or engine.datetime.now(UTC) >= fact["open"]:
        raise ValueError("late unassessed projection")
    return states


def company_projection(prior, close, orders=None):
    """Keep per-security paper fills distinct from issuer-level conclusions."""
    case = close["case"]
    if orders is None:
        orders = ledger.planner.allocation_orders(case, close["receipt"]["plan"])
    states, _ = ledger.unroll(prior["allocations"], orders)

    def issuer(symbol):
        record = case["symbols"].get(symbol)
        code = record[0] if record else None
        if (
            not isinstance(code, str)
            or not ledger.engine._valid_isin(code)
            or not code.startswith(("INE", "IN9"))
        ):
            raise ValueError("unresolved issuer for paper projection")
        return code[3:7]

    _, aliases = delivery_portfolio_view.group(states, issuer)
    grouped = delivery_portfolio_view.view(states, issuer)
    companies = {
        s: grouped[key] for key, names in aliases.items() for s in sorted(names)
    }
    return {
        "companies": companies,
        "exposure_at_close": delivery_portfolio_view.exposure(
            companies, prior["allocations"], case["closes"]
        ),
        "issuer_conflicts": sorted(
            sorted(names) for names in aliases.values() if len(names) > 1
        ),
    }


def report(root, day, *, morning, collect_notices=False):
    directory = root / DIRECTORY
    now = ledger.engine.datetime.now(UTC)
    if (
        directory.is_symlink()
        or not directory.is_dir()
        or directory.stat().st_uid != os.geteuid()
        or directory.stat().st_mode & 0o077
        or now.astimezone(ledger.IST).date() != day
    ):
        raise ValueError("invalid simulation environment")
    anchor, _, _ = ledger._origin(root, directory, now)
    continuity = {}
    if not morning and day != anchor:
        calendar = tuple(
            r for r in ledger.engine.verified_paper_schedules(root) if r[0] <= now
        )
        previous, _ = ledger.engine.paper_calendar_pair(
            root, day, morning=True, calendar=calendar
        )
        settled, _ = ledger.advance(root, directory, previous, day)
        if settled.get("status") == "NO_MORNING_RECEIPT_CASH_CARRY":
            continuity["prior_session_settlement"] = settled["status"]
    observation = _capture_notices(root, day, morning) if collect_notices else None
    row, digest = ledger.plan_session(root, directory, day, morning=morning)
    result = {
        "session": str(day),
        "research_only": True,
        "notice_capture": observation,
        "account": "ISOLATED_SIMULATION",
        **continuity,
        "plan_receipt": digest,
        **(
            {"membership_check": row["membership_check"]}
            if "membership_check" in row
            else {}
        ),
        "stage": "morning" if morning else "evening",
        "orders": [],
    }
    if row.get("status") == "NOT_ASSESSED":
        return {
            **result,
            "status": "NOT_ASSESSED",
            "reason": row["reason"],
            "shortlist": row["shortlist"],
            "action_states": _observations(root, day, row) if morning else None,
            "purchase_count": None,
            "companies": None,
        }
    if not morning:
        prior, link = ledger.receipt(
            directory, day, "simulation", datetime.fromisoformat(row["recorded_at"])
        )
        if link != row["account_receipt"]:
            raise ValueError("closing account changed")
        plan = row["receipt"]["plan"]
        return {
            **result,
            "status": "SIMULATED_EVENING",
            **_selection(row),
            **company_projection(prior, row),
            "purchase_count": len(plan["additions"]),
            "plan": plan,
        }
    previous = date.fromisoformat(row["previous_session"])
    prior, link = ledger.account(root, directory, previous, now)
    if link != row["previous_receipt"]:
        raise ValueError("account changed")
    close, close_link = ledger.receipt(directory, previous, "close-plan", now)
    if close_link != row["evening_receipt"]:
        raise ValueError("evening plan changed")
    selection = _selection(close, row)
    projection = company_projection(prior, close, row["orders"])
    cutoff = ledger.engine.datetime.now(UTC)
    if cutoff < now or ledger.receipt(directory, day, "open-plan", cutoff) != (
        row,
        digest,
    ):
        raise ValueError("changed plan or invalid morning clock")
    ledger.confirm_morning_actions(root, day, row, cutoff)
    return {
        **result,
        "status": "SIMULATED_PREOPEN",
        **selection,
        **projection,
        "purchase_count": sum(len(v["buys"]) for v in row["orders"].values()),
        "simulation_limits": row["orders"],
        "action_states": row["action_states"],
        "expires_at": row["opening"],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("day", type=date.fromisoformat)
    parser.add_argument("stage", choices=("morning", "evening"))
    args = parser.parse_args()
    try:
        print(
            json.dumps(
                report(
                    args.root,
                    args.day,
                    morning=args.stage == "morning",
                    collect_notices=True,
                ),
                allow_nan=False,
            )
        )
    except Exception as error:
        raise SystemExit("Simulation unavailable: " + type(error).__name__) from None
