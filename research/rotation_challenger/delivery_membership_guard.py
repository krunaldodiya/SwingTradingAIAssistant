"""Veto contradictions on known change dates. Silence never proves coverage."""

import base64
import hashlib
import json
import re
from datetime import timedelta
from pathlib import Path

import portfolio_research as engine

from swing_trading_ai_assistant.historical_evaluation.fresh_universe import (
    nifty500_rows,
)

LEDGER = Path(__file__).with_name("historical_membership_notices.csv")
PIN = "f090ad10181c2b0620e3486fc22a0e68d3b7f19a6c8780a972e70bd2e239e4a3"


class RosterConflict(ValueError):
    pass


def changes(day):
    if LEDGER.is_symlink() or hashlib.sha256(LEDGER.read_bytes()).hexdigest() != PIN:
        raise ValueError("unverified membership notices")
    events = engine.membership_notices(LEDGER, as_of=day - timedelta(days=1))[
        "nifty500"
    ]
    additions, removals = set(), set()
    for (symbol, effective, kind), (_, action, _) in events.items():
        if effective == day and action == kind:
            (additions if kind == "add" else removals).add(symbol)
    return additions, removals


def compare(symbols, additions, removals):
    missing = sorted(additions - set(symbols))
    retained = sorted(removals.intersection(symbols))
    return {
        "coverage_proven": False,
        "notice_sha256": PIN,
        "missing_additions": missing,
        "retained_removals": retained,
        "conflict": bool(missing or retained),
    }


def check(root, day, watch):
    """Only after paper_daily_source verifies the sealed capture and its timing."""
    additions, removals = changes(day)
    if not additions and not removals:
        return None
    return _roster_check(root, day, watch, additions, removals)


def _roster_check(root, day, watch, additions, removals):
    digest = watch["sources"]["member_source_sha256"]
    if not re.fullmatch(r"[0-9a-f]{64}", digest) or watch["session"] != str(day):
        raise ValueError("invalid roster reference")
    path = root / "universe_snapshots" / "same-session-nifty500" / f"{digest}.json"
    if path.is_symlink() or path.stat().st_size > 2_000_000:
        raise ValueError("unsafe roster reference")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("changed roster")
    record = json.loads(raw)
    blob = base64.b64decode(record["nifty500_source_csv_base64"], validate=True)
    if (
        record["session"] != str(day)
        or hashlib.sha256(blob).hexdigest() != record["nifty500_source_sha256"]
    ):
        raise ValueError("changed roster source")
    return dict(
        compare(nifty500_rows(blob), additions, removals),
        captured_at=record["retrieved_at"],
        roster_sha256=digest,
        source_sha256=record["nifty500_source_sha256"],
    )


def require(root, day, watch):
    evidence = check(root, day, watch)
    if evidence and evidence["conflict"]:
        raise RosterConflict(
            "sealed roster conflicts with effective membership notices"
        )
    return evidence
