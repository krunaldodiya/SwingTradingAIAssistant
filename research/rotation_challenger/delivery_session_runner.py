"""Scheduled companion for explicitly initialized, isolated paper ledgers only."""

import argparse
import json
import os
from datetime import UTC, date, datetime
from pathlib import Path

import delivery_portfolio_view
import delivery_session_ledger as ledger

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


def report(root, day, *, morning):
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
    if not morning and day != anchor:
        calendar = tuple(
            r for r in ledger.engine.verified_paper_schedules(root) if r[0] <= now
        )
        previous, _ = ledger.engine.paper_calendar_pair(
            root, day, morning=True, calendar=calendar
        )
        ledger.advance(root, directory, previous, day)
    row, digest = ledger.plan_session(root, directory, day, morning=morning)
    result = {
        "session": str(day),
        "research_only": True,
        "account": "ISOLATED_SIMULATION",
        "plan_receipt": digest,
        "stage": "morning" if morning else "evening",
        "orders": [],
    }
    if row.get("status") == "NOT_ASSESSED":
        return {
            **result,
            "status": "NOT_ASSESSED",
            "reason": row["reason"],
            "shortlist": row["shortlist"],
            "purchase_count": None,
            "companies": None,
        }
    if not morning:
        plan = row["receipt"]["plan"]
        return {
            **result,
            "status": "SIMULATED_EVENING",
            **_selection(row),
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
    books, _ = ledger.unroll(prior["allocations"], row["orders"])
    companies = delivery_portfolio_view.view(books, lambda s: s)
    if ledger.engine.datetime.now(UTC) >= datetime.fromisoformat(row["opening"]):
        raise ValueError("late projection")
    return {
        **result,
        "status": "SIMULATED_PREOPEN",
        **selection,
        "companies": companies,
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
                report(args.root, args.day, morning=args.stage == "morning"),
                allow_nan=False,
            )
        )
    except Exception as error:
        raise SystemExit("Simulation unavailable: " + type(error).__name__) from None
