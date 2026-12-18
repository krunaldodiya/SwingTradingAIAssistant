"""Ephemeral portfolio review against a separately reconciled daily ledger."""

from collections import Counter
from decimal import Decimal

import delivery_decisions
import delivery_paper_preview as shadow
import delivery_portfolio_view as portfolio

CLEAR = "ACTION_COVERAGE_VERIFIED"


def reconcile_ledger(ledger, session, owned, roster, cash):
    """Require all four books, including inactive cash. Never infer acquisition lots."""
    phases = shadow.research.rotation.PHASES
    if (
        ledger["session"] != session
        or type(ledger["phase"]) is not int
        or ledger["phase"] not in phases
    ):
        raise ValueError("wrong allocation or session")
    books = ledger["allocations"]
    if set(books) != set(map(str, phases)):
        raise ValueError("incomplete allocations")
    total = Counter()
    balance = Decimal(0)
    for part in books.values():
        amount = Decimal(str(part["cash"]))
        if (
            not amount.is_finite()
            or amount < 0
            or amount != amount.quantize(Decimal(".01"))
            or part["pending"] != []
        ):
            raise ValueError("invalid allocation cash or pending activity")
        balance += amount
        for symbol, qty in part["book"].items():
            if type(qty) is not int or qty <= 0:
                raise ValueError("invalid allocation shares")
            total[symbol] += qty
    if balance != Decimal(str(cash)):
        raise ValueError("unreconciled cash")
    if dict(total) != {s: h.quantity for s, h in owned.items()} or any(
        s not in roster or roster[s][0] != h.isin or h.t1_quantity
        for s, h in owned.items()
    ):
        raise ValueError("unreconciled holdings")
    return books[str(ledger["phase"])]


def readiness(saved, ledger, flags, blockers):
    reasons = set(blockers)
    if ledger is None:
        reasons.add("ALLOCATION_LEDGER_MISSING")
    if not saved.get("next_session"):
        reasons.add("NEXT_SESSION_UNVERIFIED")
    for labels in flags.values():
        reasons.update(
            set(labels)
            & {
                "position",
                "unsettled",
                "standing_instruction",
                "recent_fill",
                "open_order",
                "identity_unverified",
                "contingent_cash",
            }
        )
    return reasons


def review(
    saved,
    diagnostic,
    roster,
    raw,
    cash,
    owned,
    flags,
    blockers,
    ledger,
    states,
    *,
    prior=None,
):
    reasons = readiness(saved, ledger, flags, blockers)
    if prior is not None and prior.get("status") != "SHADOW_EVENING":
        reasons.add("EVENING_ASSESSMENT_MISSING")
    if reasons:
        return {"status": "NOT_ASSESSED", "reasons": sorted(reasons), "decisions": None}
    active = reconcile_ledger(ledger, saved["session"], owned, roster, cash)
    ranking = [r["symbol"] for r in saved["ranked_pool"]]
    needed = set(ranking) | set(owned)
    if any(
        s not in raw or str(raw[s].bars[-1].session) != saved["session"] for s in needed
    ):
        raise ValueError("missing current prices")
    before = states if prior is None else prior["states"]
    if any(before.get(s) != CLEAR for s in owned):
        return {
            "status": "NOT_ASSESSED",
            "reasons": ["HELD_ACTION_UNVERIFIED"],
            "decisions": None,
        }
    case = {
        "session": saved["session"],
        "following": saved["next_session"],
        "phase": ledger["phase"],
        "shortlist": saved["shortlist"],
        "symbols": {s: roster[s] for s in sorted(needed)},
        "closes": {s: float(raw[s].bars[-1].close) for s in sorted(needed)},
        "holdings": active["book"],
        "cash": float(active["cash"]),
        "pending_cash": 0,
        "target_pct": saved["policy_exposure"]["target_pct"],
        "median_pct": diagnostic["regime"][-1],
        "breadth_pct": saved["sources"]["breadth_pct"],
        "ranking": ranking,
        "action_states": before,
        "source_digest": saved["digest"],
        "account_digest": shadow.research.paper_digest(ledger),
        "extra_bps": 0,
    }
    profile = shadow.RETENTION
    receipt = shadow._bound_preview(
        saved, diagnostic, roster, raw, case, profile=profile
    )
    if prior is None:
        return {
            "status": "SHADOW_EVENING",
            "states": dict(before),
            "receipt": receipt,
            "decisions": None,
        }
    brief = delivery_decisions.project(
        shadow, prior["receipt"], case, states, profile=profile
    )
    sells = {r["symbol"]: r["shares"] for r in brief["reductions"]}
    buys = {
        r["symbol"]: (r["shares"], r["maximum_modeled_open_inr"])
        for r in brief["additions"]
    }
    books = [
        {
            "sleeve": int(k),
            "book": part["book"],
            "pending": (sells, buys) if int(k) == ledger["phase"] else ({}, {}),
        }
        for k, part in ledger["allocations"].items()
    ]
    rows = portfolio.view(books, lambda s: s)
    for s in set(saved["shortlist"]) | set(owned) | set(receipt["targets"]):
        if states.get(s) != CLEAR or before.get(s) != CLEAR:
            rows[s] = {"action": "BLOCKED", "delta": None}
        elif s not in rows:
            rows[s] = {"action": "NO_PURCHASE", "delta": 0}
    return {"status": "SHADOW_MORNING", "decisions": rows, "orders": []}
