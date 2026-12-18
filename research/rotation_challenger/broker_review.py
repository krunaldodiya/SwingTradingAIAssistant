"""Ephemeral portfolio review against a separately reconciled daily ledger."""

from collections import Counter
from datetime import datetime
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
    calendar_evidence=None,
):
    following = saved["next_session"]
    calendar_binding = None
    if calendar_evidence is not None:
        calendar_binding, proof, header, cutoff = calendar_evidence
        target, opening, _ = shadow.research.validate_paper_forward_receipt(
            proof, saved, header, available_by=cutoff
        )
        schedule = calendar_binding["schedule"]
        if (
            schedule["digest"] != proof["digest"]
            or schedule["target"] != str(target)
            or datetime.fromisoformat(schedule["opening"]) != opening
        ):
            raise ValueError("calendar evidence mismatch")
        if following:
            raise ValueError("duplicate session authority")
        following = calendar_binding["schedule"]["target"]
    if prior is not None and prior.get("calendar_binding") != calendar_binding:
        raise ValueError("changed calendar binding")
    reasons = readiness({**saved, "next_session": following}, ledger, flags, blockers)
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
        "following": following,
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
        saved,
        diagnostic,
        roster,
        raw,
        case,
        confirmed_session=following,
        profile=profile,
    )
    if prior is None:
        return {
            "status": "SHADOW_EVENING",
            **({"calendar_binding": calendar_binding} if calendar_binding else {}),
            "states": dict(before),
            "receipt": receipt,
            "provisional": company_rows(
                saved, owned, ledger, receipt, before, states, receipt["plan"]
            ),
            "decisions": None,
        }
    brief = delivery_decisions.project(
        shadow, prior["receipt"], case, states, profile=profile
    )
    rows = company_rows(saved, owned, ledger, receipt, before, states, brief)
    return {"status": "SHADOW_MORNING", "decisions": rows, "orders": []}


def company_rows(saved, owned, ledger, receipt, before, states, brief):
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
    limits = {r["symbol"]: r["maximum_modeled_open_inr"] for r in brief["additions"]}
    for name, row in rows.items():
        row["reason"] = reason(name, row, ledger, receipt, before)
        if name in limits and row["action"] in {"BUY", "ADD"}:
            row["maximum_modeled_open_inr"] = limits[name]
    return rows


def reason(name, row, ledger, receipt, before):
    action = row["action"]
    if action == "BLOCKED":
        return (
            "EVENING_CLEARANCE_MISSING"
            if before.get(name) != CLEAR
            else "MORNING_CLEARANCE_LOST"
        )
    if name in receipt["plan"]["unreserved_demand"]:
        return "REQUEST_EXCEEDS_RESERVATION"
    if action == "UNCHANGED":
        if (
            name not in ledger["allocations"][str(ledger["phase"])]["book"]
            and name not in receipt["targets"]
        ):
            return "HELD_OUTSIDE_REVIEWED_ALLOCATION"
        return "NO_PLANNED_CHANGE"
    if action == "NO_PURCHASE":
        return (
            "NO_WHOLE_SHARE_PLANNED"
            if name in receipt["targets"]
            else "OUTSIDE_FINAL_TARGETS"
        )
    return {
        "BUY": "NEW_COMPANY_TARGET",
        "ADD": "INCREASE_EXISTING_EXPOSURE",
        "TRIM": "REDUCTION_LEAVES_SHARES",
        "EXIT": "REDUCTION_REMOVES_ALL_SHARES",
    }[action]


def explain(result, context):
    """Account-wide diagnostics. No share quantity is inferred from a missing review."""
    plan = result.get("decisions") or result.get("provisional") or {}
    held = {r["symbol"]: r for r in context["holding_review"]}
    candidates = {r["symbol"]: r for r in context["shortlist"]}
    output = []
    for name in dict.fromkeys([*candidates, *held, *sorted(plan)]):
        row = plan.get(name)
        reasons = list(result.get("reasons", []))
        if name in held and not held[name]["close_matches"]:
            reasons.append("CHECK_IDENTITY_OR_PRICE")
        if row is None:
            action = "NOT_ASSESSED"
        else:
            action = row["action"]
            reasons.append(row["reason"])
        output.append(
            {
                "symbol": name,
                "held_shares": held.get(name, {}).get("shares"),
                "shortlisted": name in candidates,
                "overlap": candidates.get(name, {}).get("overlap", False),
                "assessment": action,
                "reasons": sorted(set(reasons)),
                "modeled_delta": row["delta"] if row else None,
                "maximum_modeled_open_inr": row.get("maximum_modeled_open_inr")
                if row
                else None,
                "research_only": True,
            }
        )
    return output
