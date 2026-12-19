"""Ephemeral portfolio review against a separately reconciled daily ledger."""

from collections import Counter
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import delivery_decisions
import delivery_gap_calendar as gap
import delivery_paper_preview as shadow
import delivery_portfolio_view as portfolio

CLEAR = "ACTION_COVERAGE_VERIFIED"


def issuer_key(code):
    """Match the paper issuer screen. Never merge quantities of different securities."""
    if (
        isinstance(code, str)
        and code.startswith(("INE", "IN9"))
        and shadow.research._valid_isin(code)
    ):
        return code[3:7]
    return None


def issuer_blockers(names, owned, roster):
    groups = {}
    reasons = set()
    for name in set(names) | set(owned):
        code = roster.get(name, (None,))[0]
        key = issuer_key(code)
        if key is None or (name in owned and owned[name].isin != code):
            reasons.add("ISSUER_IDENTITY_UNVERIFIED")
        elif groups.setdefault(key, name) != name:
            reasons.add("ISSUER_RECONCILIATION_REQUIRED")
    return reasons


def _totals(ledger, session):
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
    return dict(total), balance


def audit_ledger(ledger, session, owned, roster, cash, *, flags=None):
    """Compare evidence independently. Matching a cash ceiling never clears payout risk."""
    if ledger is None:
        return {
            "cash_ceiling_matches": None,
            "holdings_match": None,
            "differences": None,
        }
    total, balance = _totals(ledger, session)
    differences = {}
    for s in sorted(total.keys() | owned.keys()):
        holding = owned.get(s)
        issues = []
        if holding is None:
            issues.append("ABSENT_FROM_BROKER")
        else:
            if s not in total:
                issues.append("ABSENT_FROM_LEDGER")
            elif total[s] != holding.quantity:
                issues.append("SHARES_DIFFER")
            if s not in roster or roster[s][0] != holding.isin:
                issues.append("IDENTITY_UNVERIFIED")
            if holding.t1_quantity:
                issues.append("UNSETTLED")
        if issues:
            differences[s] = issues
    unsettled = {s for s, labels in (flags or {}).items() if "unsettled" in labels}
    for name in sorted(unsettled - owned.keys()):
        differences.setdefault(name, []).append("UNSETTLED")
    return {
        "cash_ceiling_matches": balance == Decimal(str(cash))
        if cash is not None
        else None,
        "holdings_match": not differences,
        "differences": differences,
    }


def reconcile_ledger(ledger, session, owned, roster, cash):
    audit = audit_ledger(ledger, session, owned, roster, cash)
    if not audit["cash_ceiling_matches"]:
        raise ValueError("unreconciled cash")
    if not audit["holdings_match"]:
        raise ValueError("unreconciled holdings")
    return ledger["allocations"][str(ledger["phase"])]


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


def _check_blockers(reasons, ledger, saved, owned, roster, cash, flags):
    audit = audit_ledger(ledger, saved["session"], owned, roster, cash, flags=flags)
    if ledger is not None:
        if not audit["cash_ceiling_matches"]:
            reasons.add("CASH_CEILING_UNRECONCILED")
        if not audit["holdings_match"]:
            reasons.add("HOLDINGS_UNRECONCILED")
    if not reasons:
        return None
    return {
        "status": "NOT_ASSESSED",
        "reasons": sorted(reasons),
        "decisions": None,
        "reconciliation": audit,
    }


def review(*args, prior=None, calendar_evidence=None, **kwargs):
    return _review(
        *args,
        prior=prior,
        calendar_evidence=calendar_evidence,
        _independent_target=None,
        **kwargs,
    )


def _session_binding(saved, prior, calendar_evidence, independent_target):
    following = independent_target or saved["next_session"]
    calendar_binding = None
    if calendar_evidence is not None:
        calendar_binding, proof, header, cutoff = calendar_evidence
        target, opening, _ = gap.validate(proof, saved, header, available_by=cutoff)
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
    return following, calendar_binding


def _review(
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
    _independent_target=None,
):
    following, calendar_binding = _session_binding(
        saved, prior, calendar_evidence, _independent_target
    )
    reasons = readiness({**saved, "next_session": following}, ledger, flags, blockers)
    reasons.update(issuer_blockers(saved["shortlist"], owned, roster))
    if prior is not None and prior.get("status") != "SHADOW_EVENING":
        reasons.add("EVENING_ASSESSMENT_MISSING")
    if reasons or _independent_target is not None:
        check = _check_blockers(reasons, ledger, saved, owned, roster, cash, flags)
        if check is not None:
            return check
        active = ledger["allocations"][str(ledger["phase"])]
    else:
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
                saved,
                owned,
                ledger,
                receipt,
                before,
                states,
                receipt["plan"],
                case["closes"],
            ),
            "decisions": None,
        }
    brief = delivery_decisions.project(
        shadow, prior["receipt"], case, states, profile=profile
    )
    rows = company_rows(
        saved, owned, ledger, receipt, before, states, brief, case["closes"]
    )
    return {"status": "SHADOW_MORNING", "decisions": rows, "orders": []}


def company_rows(saved, owned, ledger, receipt, before, states, brief, closes):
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
    weights = portfolio.exposure(rows, ledger["allocations"], closes)
    for name, row in rows.items():
        row["exposure_at_close"] = weights[name]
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
                "exposure_at_close": row.get("exposure_at_close") if row else None,
                "modeled_delta": row["delta"] if row else None,
                "maximum_modeled_open_inr": row.get("maximum_modeled_open_inr")
                if row
                else None,
                "research_only": True,
            }
        )
    return output


def independent(
    saved, *args, observed, opening, target, prior=None, calendar_evidence=None
):
    """Separate current research. Never emit a reusable evening receipt."""
    ist = ZoneInfo("Asia/Kolkata")
    if (
        prior is not None
        or calendar_evidence is not None
        or observed.utcoffset() is None
        or opening.utcoffset() is None
        or observed >= opening
        or opening.astimezone(ist).date() != target
        or observed.astimezone(ist).date() != target
        or date.fromisoformat(saved["session"]) >= target
        or saved["next_session"] not in (None, str(target))
    ):
        raise ValueError("invalid independent session")
    result = _review(saved, *args, _independent_target=str(target))
    if result["status"] == "NOT_ASSESSED":
        return result
    return {
        "status": "INDEPENDENT_PREOPEN_RESEARCH",
        "decisions": result["provisional"],
        "orders": [],
    }
