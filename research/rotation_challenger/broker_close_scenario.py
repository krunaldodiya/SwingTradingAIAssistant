"""Request-time closing sensitivity only. No order or future session."""

import re
from datetime import timedelta
from math import isfinite

import broker_session_scenario as session

review = session.review
shadow = session.context.shadow
participation = session.context.broker_participation


def evidence(root, day, cutoff, saved, members, owned):
    today = cutoff.astimezone(session.IST).date()
    if not 0 <= (today - day).days <= 7 or saved["session"] != str(day):
        raise ValueError("inconsistent close date")
    names = set(saved["shortlist"]) | set(owned)
    ids = {
        s: code
        for code, (s, _) in members.items()
        if s in names and re.fullmatch(r"IN[E9][A-Z0-9]{9}", code)
    }
    history = {
        day + timedelta(days=n): session.engine.paper_daily_action_states(
            root, ids, day + timedelta(days=n), cutoff
        )
        for n in range((today - day).days + 1)
    }
    return ids, history


def calculate(
    evidence, result, saved, diagnostic, members, raw, funds, owned, ledger, inputs, day
):
    ids, history = evidence
    names = set(saved["shortlist"]) | set(owned)
    reasons = set(result["sizing_blockers"])
    audit = result["allocation_reconciliation"]
    if (
        ledger is None
        or audit["holdings_match"] is not True
        or audit["cash_ceiling_matches"] is not True
    ):
        reasons.add("UNVERIFIED_ACCOUNT")
    if (
        set(ids) != names
        or any(not code.startswith("INE") for code in ids.values())
        or any(ids.get(s) != h.isin for s, h in owned.items())
    ):
        reasons.add("MISSING_IDENTITIES")
    if any(r["close_matches"] is not True for r in result["holding_review"]):
        reasons.add("CHECK_IDENTITY_OR_PRICE")
    missing = sorted(
        s
        for s in names
        if any(states.get(s) != review.CLEAR for states in history.values())
    )
    if missing:
        reasons.add("CURRENT_ACTION_UNVERIFIED")
    output = {
        "basis": "COMPLETED_CLOSE_ONLY",
        "ranking_close": str(day),
        "unverified_actions": missing,
        "action_warnings": [
            {
                "symbol": s,
                "effective_date": str(target),
                "status": "KNOWN_EVENT"
                if states.get(s) == "KNOWN_ACTION_ON_NEXT_SESSION"
                else "COVERAGE_UNVERIFIED",
            }
            for target, states in history.items()
            for s in missing
            if states.get(s) != review.CLEAR
        ],
    }
    if reasons:
        return {**output, **session.blocked(*reasons)}
    roster = {s: (code, sector) for code, (s, sector) in members.items()}
    active = review.reconcile_ledger(ledger, str(day), owned, roster, funds.ceiling)
    rows, closes = _plan(
        saved, diagnostic, roster, raw, owned, active, ledger, history[day], day
    )
    if any(type(r["delta"]) is not int for r in rows.values()):
        return {**output, **session.blocked("INCOMPLETE_PLAN")}
    return {
        **output,
        "research_only": True,
        "reasons": [],
        "changes": _changes(rows, closes, ids, inputs, day, saved),
    }


def _plan(saved, diagnostic, roster, raw, owned, active, ledger, states, day):
    _, cohort, available, median = diagnostic["regime"]
    if not diagnostic["pool_sealed"] or not cohort or available != cohort:
        raise ValueError("missing complete ranked history")
    session.engine.verify_paper_ranked_pool(saved, roster)
    ranking = [r["symbol"] for r in saved["ranked_pool"]]
    closes = {}
    for s in set(ranking) | set(owned):
        bar = raw[s].bars[-1]
        if bar.session != day or not isfinite(bar.close) or bar.close <= 0:
            raise ValueError("invalid closing mark")
        closes[s] = float(bar.close)
    targets, exposure = shadow.targets(
        {
            "ranking": ranking,
            "symbols": roster,
            "holdings": active["book"],
            "shortlist": saved["shortlist"],
            "median_pct": median,
            "target_pct": saved["policy_exposure"]["target_pct"],
            "breadth_pct": saved["sources"]["breadth_pct"],
            "action_states": states,
        },
        profile=shadow.RETENTION,
    )
    if (
        len(targets) > 10
        or len(set(targets)) != len(targets)
        or any(states.get(s) != review.CLEAR for s in targets)
    ):
        raise ValueError("invalid closing targets")
    plan = shadow.preview(
        targets,
        {s: r[1] for s, r in roster.items()},
        closes,
        active["book"],
        float(active["cash"]),
        exposure,
    )
    receipt = {"targets": targets, "plan": plan}
    return review.company_rows(
        saved, owned, ledger, receipt, states, states, plan, closes
    ), closes


def _changes(rows, closes, ids, inputs, day, saved):
    changed = {s: ids[s] for s, r in rows.items() if r["delta"]}
    values = (
        participation.planner.closing_values(inputs, day, changed) if changed else {}
    )
    budget = participation.precommitted.LiquidityBudget(
        lambda s, _: values[s], participation.PARTICIPATION
    )
    changes = []
    for s in dict.fromkeys([*saved["shortlist"], *sorted(rows)]):
        row = rows[s]
        delta = row["delta"]
        held = row.get("held", 0)
        price = closes[s]
        change = 0
        if delta:
            if (
                not isfinite(values[s])
                or values[s] < 0
                or (delta > 0 and price > row["maximum_modeled_open_inr"])
            ):
                raise ValueError("invalid close scenario")
            count = budget.take(
                day, s, "BUY" if delta > 0 else "SELL", abs(delta), price
            )
            change = count if delta > 0 else -count
        changes.append(
            {
                "symbol": s,
                "requested_action": row["action"],
                "requested_change": delta,
                "held_shares": held,
                "assumed_price_inr": price,
                "scenario_change": change,
                "shares_if_filled": held + change,
                "observed_fill": None,
            }
        )
    return changes
