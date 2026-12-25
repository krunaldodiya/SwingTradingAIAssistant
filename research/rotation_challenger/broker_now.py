"""Quarantined legacy private research snapshot over retained historical projections.

No scheduled writer produces the legacy evening projection since 25 December 2026;
missing projections fail closed. New-session quantities come only from the
Rotation-4 readiness review.

Never project a future session from a close.
"""

import re
from datetime import UTC, datetime, timedelta

import broker_close_scenario as closing
import broker_daily as daily
import broker_session_scenario as scenario

from swing_trading_ai_assistant.market_data.credentials import (
    CredentialNotFoundError,
    EnvironmentAccessTokenProvider,
)
from swing_trading_ai_assistant.market_data.http import UrllibHttpTransport
from swing_trading_ai_assistant.market_data.upstox_full_quote_v3 import (
    UpstoxFullQuoteError,
    UpstoxFullQuoteV3Client,
)

context = daily.context
engine = daily.engine
IST = daily.handoff.IST


def latest(root, now):
    """Select the latest completed trading close, never silently skip a missing scan."""
    calendar = tuple(r for r in engine.verified_paper_schedules(root) if r[0] <= now)
    today = now.astimezone(IST).date()
    gaps = []
    state = None
    directory = engine.paper_daily_ranked_directory(root)
    for offset in range(8):
        day = today - timedelta(days=offset)
        fact = engine.paper_followup_calendar(root, calendar, day, now)
        status = fact["state"]
        if status == "TRADING":
            if now >= fact["close"]:
                return day, state or "AFTER_CLOSE", tuple(gaps)
            if offset:
                raise ValueError("inconsistent previous session")
            state = "PREOPEN" if now < fact["open"] else "OPEN"
        elif status == "CALENDAR_UNKNOWN":
            gaps.append(str(day))
        elif status != "CLOSED":
            raise ValueError("conflicting market calendar")
        state = state or status
        for path in (
            root / "daily-scan" / f"scan-{day}.json",
            directory / f"paper-rank-first-{day}.json",
        ):
            if path.exists() or path.is_symlink():
                raise ValueError("newer ranking without a verified close")
    raise ValueError("no recent verified close")


def observations(checks):
    """Only public shortlist identities go to the quote provider."""
    quotes = {}
    try:
        token = EnvironmentAccessTokenProvider().get_access_token()
        client = UpstoxFullQuoteV3Client(
            UrllibHttpTransport(max_body_bytes=1024 * 1024),
            clock=lambda: datetime.now(UTC),
        )
        for row in checks:
            symbol = row["symbol"]
            quotes[symbol] = client.fetch(row["isin"], symbol, token)
    except (CredentialNotFoundError, UpstoxFullQuoteError):
        return {}
    return quotes


def mark(quote, check, opening, start, end):
    if quote is None:
        return None
    stamp = quote.quote_timestamp
    if (
        quote.instrument_key != "NSE_EQ|" + check["isin"]
        or quote.symbol != check["symbol"]
        or not opening <= stamp <= quote.retrieved_at <= end
        or not start <= quote.retrieved_at
        or end - stamp > timedelta(minutes=15)
        or not quote.lower_circuit_limit < quote.last_price < quote.upper_circuit_limit
        or not opening.timestamp() * 1000
        <= quote.last_trade_time_millis
        <= stamp.timestamp() * 1000
        or end.timestamp() * 1000 - quote.last_trade_time_millis > 900000
    ):
        return None
    return {"price_inr": str(quote.last_price), "quoted_at": stamp.isoformat()}


def reconcile(result, saved, members, owned, flags, ledger, funds, limits):
    """Match the dated portfolio to the current broker snapshot before sizing."""
    roster = {symbol: (code, sector) for code, (symbol, sector) in members.items()}
    audit = context.broker_review.audit_ledger(
        ledger, saved["session"], owned, roster, funds.ceiling, flags=flags
    )
    reasons = set(result["sizing_blockers"]) | set(limits)
    reasons.update(
        context.broker_review.issuer_blockers(saved["shortlist"], owned, roster)
    )
    # A current snapshot has no future session requirement.
    reasons.update(
        context.broker_review.readiness(saved, ledger, flags, set())
        - {"NEXT_SESSION_UNVERIFIED"}
    )
    if ledger is not None:
        if not audit["cash_ceiling_matches"]:
            reasons.add("CASH_CEILING_UNRECONCILED")
        if not audit["holdings_match"]:
            reasons.add("HOLDINGS_UNRECONCILED")
    for row in result["holding_review"]:
        row["allocation_issues"] = (
            audit["differences"].get(row["symbol"], []) if ledger is not None else None
        )
        if ledger is not None:
            row["state"] = (
                "ALLOCATION_DISCREPANCY"
                if row["allocation_issues"]
                else "LEDGER_QUANTITY_MATCHED"
            )
    result["sizing_blockers"] = sorted(reasons)
    result["allocation_reconciliation"] = audit


def _marks(root, quotes, start, end, result, checks):
    if quotes:
        current = engine.paper_followup_calendar(
            root, engine.verified_paper_schedules(root), end.astimezone(IST).date(), end
        )
        if (
            current["state"] != "TRADING"
            or not current["open"] <= start < current["close"]
        ):
            raise ValueError("changed session")
        for item, check in zip(result["shortlist"], checks, strict=True):
            item["quote_observation"] = mark(
                quotes.get(item["symbol"]), check, current["open"], start, end
            )


def _validate_end(session, result, checks, quotes, start, end):
    finished = datetime.now(UTC)
    if not session["open"] <= start <= end <= finished < session["close"]:
        raise ValueError("scenario crossed the session boundary")
    for item, check in zip(result["shortlist"], checks, strict=True):
        if mark(
            quotes.get(item["symbol"]), check, session["open"], start, finished
        ) != item.get("quote_observation"):
            raise ValueError("quote expired during calculation")


def retained_actions(root, checks, members, owned, cutoff):
    """Dated warnings only, independent of plan availability and clearance."""
    target = cutoff.astimezone(IST).date()
    ids = {item["symbol"]: item["isin"] for item in checks}
    roster = {s: code for code, (s, _) in members.items()}
    for symbol, holding in owned.items():
        if (
            roster.get(symbol) != holding.isin
            or ids.get(symbol, holding.isin) != holding.isin
        ):
            ids[symbol] = None
        else:
            ids[symbol] = holding.isin
    notices = engine.paper_followup_action_notices(root, target, target, cutoff)
    rows = {}
    for symbol, code in ids.items():
        observed = (
            engine.paper_action_observations(root, code, target, cutoff)
            if code and re.fullmatch(r"INE[A-Z0-9]{9}", code)
            else None
        )
        nse = any(
            ticker == symbol or (code is not None and isin == code)
            for _, terms in notices
            for _, ticker, isin in terms
        )
        rows[symbol] = {
            "effective_date": str(target),
            "checked_at": cutoff.isoformat(),
            "coverage_proven": False,
            "nse_notice_observed": nse,
            "retained_upstox_at": observed["retrieved_at"] if observed else None,
            "retained_upstox_state": (
                "IDENTITY_UNVERIFIED"
                if not code
                else "UNSUPPORTED_IDENTIFIER"
                if observed is None
                else "EVENT_OBSERVED"
                if observed["matching_snapshots"]
                else "NO_MATCH_IN_RETAINED_SNAPSHOTS"
                if observed["latest_snapshot"]
                else "NO_VERIFIED_SNAPSHOT"
            ),
        }
    return rows


def _evidence(root, day, start, state, gaps, saved, proof, members, owned, checks):
    if not gaps:
        if state in {"CLOSED", "AFTER_CLOSE"}:
            return closing.evidence(root, day, start, saved, members, owned), None, {}
        if state == "OPEN":
            return (
                None,
                scenario.evidence(root, day, start, proof, members, owned),
                observations(checks),
            )
    return None, None, {}


def _calculate(
    close,
    session,
    gaps,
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
    calculated_at,
):
    if close is not None:
        return closing.calculate(
            close,
            result,
            saved,
            diagnostic,
            members,
            raw,
            funds,
            owned,
            ledger,
            inputs,
            day,
        )
    elif gaps:
        return scenario.blocked("CALENDAR_UNVERIFIED")
    else:
        return scenario.calculate(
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
            calculated_at,
        )


def snapshot(root, source=None):
    start = datetime.now(UTC)
    day, state, gaps = latest(root, start)
    if state == "PREOPEN" and not gaps:
        # Use the existing clock, clearance and account gates for quantities.
        raise ValueError("use the pre-open report")
    proof = daily.audit.audit(root, day, now=start)
    calendar = tuple(r for r in engine.verified_paper_schedules(root) if r[0] <= start)
    _, saved, header, _, _ = engine.paper_daily_source(
        root, day, calendar, start, ranked_source=True
    )
    checks = proof["reconstructed_evening_checks"]["rows"]
    if (
        proof["watchlist_receipt_digest"] != header["receipt_digest"]
        or [r["symbol"] for r in checks] != saved["shortlist"]
        or proof["verified_closes"] != len(checks)
    ):
        raise ValueError("ranking or closing prices differ")
    context.membership.require(root, day, saved)
    with engine.replay_closing_inputs(root, day) as inputs:
        diagnostic, members, raw = context.shadow._rebuild(root, day, saved)
    lookup, _ = context.broker_identity.retained(root, day, members, start)
    (account,) = context.list_accounts(root)
    ledger = (
        daily.handoff.prepare_current(
            root, source, account, day, calendar, members, start
        )
        if source is not None
        else None
    )
    client, funds, sections, owned, flags, limits = context.account_snapshot(
        root, account, lookup
    )
    result = context.assess(
        saved, members, raw, diagnostic, funds.ceiling, owned, flags, limits
    )
    reconcile(result, saved, members, owned, flags, ledger, funds, limits)
    for item, check in zip(result["shortlist"], checks, strict=True):
        item.update(rank=check["rank"], decision_close=check["decision_close"])
    close, session, quotes = _evidence(
        root, day, start, state, gaps, saved, proof, members, owned, checks
    )
    calculated_at = datetime.now(UTC)
    _marks(root, quotes, start, calculated_at, result, checks)
    scenario_result = _calculate(
        close,
        session,
        gaps,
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
        calculated_at,
    )
    context.confirm_snapshot(client, sections, funds)
    again = datetime.now(UTC)
    if daily.audit.audit(root, day, now=again) != proof:
        raise ValueError("ranking changed during account review")
    unsettled_only = {
        context.ticker(h.symbol): h
        for h in sections[0].rows
        if h.t1_quantity and not h.quantity
    }
    warnings = retained_actions(root, checks, members, owned | unsettled_only, again)
    for item in result["shortlist"] + result["holding_review"]:
        item["retained_action_check"] = warnings[item["symbol"]]
    if session is not None and session != scenario.evidence(
        root, day, datetime.now(UTC), proof, members, owned
    ):
        raise ValueError("changed morning or action evidence")
    if close is not None and close != closing.evidence(
        root, day, datetime.now(UTC), saved, members, owned
    ):
        raise ValueError("changed closing action evidence")
    end = datetime.now(UTC)
    if (
        end < again
        or again < calculated_at
        or calculated_at < start
        or start.astimezone(IST).date() != end.astimezone(IST).date()
        or latest(root, end) != (day, state, gaps)
    ):
        raise ValueError("market session changed during review")
    if session is not None:
        _validate_end(session, result, checks, quotes, start, end)
    else:
        _marks(root, quotes, start, end, result, checks)
    return {
        "current_research_scenario": scenario_result,
        "research_only": True,
        "status": "CURRENT_ACCOUNT_WITH_COMPLETED_CLOSE",
        "requested_at": start.astimezone(IST).isoformat(),
        "checked_at": end.astimezone(IST).isoformat(),
        "market_state": state,
        "unverified_dates": list(gaps),
        "ranking_close": str(day),
        "ranking_basis": "COMPLETED_CLOSE_ONLY",
        "verified_quote_count": sum(
            item.get("quote_observation") is not None for item in result["shortlist"]
        ),
        "quantity_assessment_complete": False,
        "modeled_purchases": None,
        "orders": [],
        "sizing_blockers": sorted(
            set(result["sizing_blockers"])
            | set(limits)
            | {
                "NO_LIVE_ORDERS" if state == "OPEN" else "CLOSE_REFERENCE_ONLY",
            }
        ),
        "allocation_reconciliation": result["allocation_reconciliation"],
        "post_close_cash": ledger.get("post_close_cash") if ledger else None,
        "existing_positions": result["holding_review"],
        "unsettled_only": [
            {"symbol": s, "retained_action_check": warnings[s]}
            for s in sorted(unsettled_only)
        ],
        "candidates": result["shortlist"],
    }


def review(root, source=None):
    _, state, gaps = latest(root, datetime.now(UTC))
    if state == "PREOPEN" and not gaps:
        return daily.review(root, source)
    return snapshot(root, source)


if __name__ == "__main__":
    try:
        daily.main(reader=review)
    except Exception as exc:
        raise SystemExit(
            "Private current review unavailable: " + type(exc).__name__
        ) from None
