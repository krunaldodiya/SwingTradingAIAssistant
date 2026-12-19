"""Unvalidated quote-time sensitivity of the existing daily model. No orders."""

from datetime import datetime
from decimal import Decimal

import broker_daily as daily

engine = daily.engine
context = daily.context
review = context.broker_review
IST = daily.handoff.IST


def evidence(root, day, now, evening, members, owned):
    target = now.astimezone(IST).date()
    morning_path = root / "daily-scan" / f"rank-first-morning-{target}.json"
    if not morning_path.exists() and not morning_path.is_symlink():
        return None
    morning, stamp = daily.audit.projection(root, "morning", target, now)
    proof = daily.audit.audit(root, day, target, now=now)
    daily.audit.unchanged(root, "morning", target, now, morning, stamp)
    calendar = tuple(r for r in engine.verified_paper_schedules(root) if r[0] <= now)
    current = engine.paper_followup_calendar(root, calendar, target, now)
    if (
        current["state"] != "TRADING"
        or not stamp < current["open"] <= now < current["close"]
        or datetime.fromisoformat(morning["confirmed_next_open"]) != current["open"]
        or proof["status"] != "WATCHLIST_PAIR_MATCH"
        or proof["watchlist_receipt_digest"] != evening["watchlist_receipt_digest"]
        or proof["verified_morning_checks"] != morning["watchlist_checks"]
        or morning["ranking"]["watchlist_receipt_digest"]
        != proof["watchlist_receipt_digest"]
    ):
        raise ValueError("inconsistent morning and current session")
    names = set(morning["ranking"]["shortlist"]) | set(owned)
    ids = {s: code for code, (s, _) in members.items() if s in names}
    return {
        "target": target,
        "open": current["open"],
        "calendar_receipts": current["digests"],
        "close": current["close"],
        "stamp": stamp,
        "digest": engine.paper_digest(morning),
        "ids": ids,
        "morning": {
            r["symbol"]: r["action_coverage"]
            for r in morning["watchlist_checks"]["rows"]
        },
        "states": engine.paper_daily_action_states(root, ids, target, now),
    }


def blocked(*reasons):
    return {"research_only": True, "changes": None, "reasons": sorted(set(reasons))}


def _reasons(session, result, saved, owned, ledger, end):
    reasons = set(result["sizing_blockers"])
    names = set(saved["shortlist"])
    if (
        end.astimezone(IST).date() != session["target"]
        or end < session["open"]
        or end >= session["close"]
        or ledger is None
        or result["allocation_reconciliation"]["holdings_match"] is not True
        or result["allocation_reconciliation"]["cash_ceiling_matches"] is not True
    ):
        reasons.add("UNVERIFIED_SESSION_OR_ACCOUNT")
    if set(session["morning"]) != names or set(session["ids"]) != names | set(owned):
        reasons.add("MISSING_IDENTITIES")
    for name in names | set(owned):
        if session["states"].get(name) != review.CLEAR:
            reasons.add("CURRENT_ACTION_UNVERIFIED")
        if name in names and session["morning"].get(name) != review.CLEAR:
            reasons.add("MORNING_ACTION_UNVERIFIED")
    return reasons


def calculate(
    session,
    result,
    saved,
    diagnostic,
    members,
    raw,
    funds,
    owned,
    flags,
    ledger,
    quotes,
    inputs,
    day,
    end,
):
    if session is None:
        return blocked("NO_CURRENT_SESSION_PAIR")
    reasons = _reasons(session, result, saved, owned, ledger, end)
    if reasons:
        return blocked(*reasons)
    roster = {name: (code, sector) for code, (name, sector) in members.items()}
    plan = review._review(
        saved,
        diagnostic,
        roster,
        raw,
        funds.ceiling,
        owned,
        flags,
        set(),
        ledger,
        session["states"],
        _independent_target=str(session["target"]),
    )
    if plan.get("status") != "SHADOW_EVENING":
        return blocked("PLANNER_UNAVAILABLE")
    rows = plan["provisional"]
    if any(row["delta"] is None for row in rows.values()):
        return blocked("INCOMPLETE_PLAN")
    changes = {s: row for s, row in rows.items() if row["delta"]}
    marks = {r["symbol"] for r in result["shortlist"] if r.get("quote_observation")}
    if not changes.keys() <= marks or not changes.keys() <= quotes.keys():
        return blocked("MISSING_VERIFIED_CHANGE_QUOTE")
    ordered = {name: changes[name] for name in saved["shortlist"] if name in changes}
    return priced(ordered, quotes, session, inputs, day)


def priced(changes, quotes, session, inputs, day):
    participation = context.broker_participation
    target = session["target"]
    ids = {s: session["ids"][s] for s in changes}
    values = participation.planner._liquidity(inputs, day, target, ids)
    budget = participation.precommitted.LiquidityBudget(
        lambda s, _: values[s], participation.PARTICIPATION
    )
    output = []
    for symbol, row in changes.items():
        quote = quotes[symbol]
        if (
            not quote.lower_circuit_limit
            < quote.best_bid
            <= quote.best_ask
            < quote.upper_circuit_limit
        ):
            return blocked("INCOHERENT_BID_ASK")
        buy = row["delta"] > 0
        price = quote.best_ask if buy else quote.best_bid
        if buy and price > Decimal(str(row["maximum_modeled_open_inr"])):
            return blocked("ABOVE_ORIGINAL_PRICE_LIMIT")
        count = budget.take(
            target, symbol, "BUY" if buy else "SELL", abs(row["delta"]), float(price)
        )
        change = count if buy else -count
        output.append(
            {
                "symbol": symbol,
                "scenario_change": change,
                "held_shares": row["held"],
                "quoted_at": quote.quote_timestamp.isoformat(),
                "assumed_price_inr": str(price),
                "shares_if_filled": row["held"] + change,
                "observed_fill": None,
            }
        )
    return {"research_only": True, "changes": output, "reasons": []}
