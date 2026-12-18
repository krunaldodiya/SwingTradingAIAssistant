"""Scheduled companion for explicitly initialized, isolated paper ledgers only."""

import argparse
import json
import os
from datetime import UTC, date, datetime
from pathlib import Path

import delivery_portfolio_view
import delivery_session_ledger as ledger

DIRECTORY = "rank-first-delivery-simulation-v1"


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
            "purchase_count": len(plan["additions"]),
            "plan": plan,
        }
    previous = date.fromisoformat(row["previous_session"])
    prior, link = ledger.account(root, directory, previous, now)
    if link != row["previous_receipt"]:
        raise ValueError("account changed")
    books, _ = ledger.unroll(prior["allocations"], row["orders"])
    companies = delivery_portfolio_view.view(books, lambda s: s)
    if ledger.engine.datetime.now(UTC) >= datetime.fromisoformat(row["opening"]):
        raise ValueError("late projection")
    return {
        **result,
        "status": "SIMULATED_PREOPEN",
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
