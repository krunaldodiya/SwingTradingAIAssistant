"""Current private research snapshot. Never project a future session from a close."""

from datetime import UTC, datetime, timedelta

import broker_daily as daily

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
            root / "daily-scan" / f"rank-first-evening-{day}.json",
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


def snapshot(root):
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
    with engine.replay_closing_inputs(root, day):
        diagnostic, members, raw = context.shadow._rebuild(root, day, saved)
    lookup, _ = context.broker_identity.retained(root, day, members, start)
    client, funds, sections, owned, flags, limits = context.account_snapshot(
        root, None, lookup
    )
    result = context.assess(
        saved, members, raw, diagnostic, funds.ceiling, owned, flags, limits
    )
    for item, check in zip(result["shortlist"], checks, strict=True):
        item.update(rank=check["rank"], decision_close=check["decision_close"])
    quotes = observations(checks) if state == "OPEN" and not gaps else {}
    context.confirm_snapshot(client, sections, funds)
    again = datetime.now(UTC)
    if daily.audit.audit(root, day, now=again) != proof:
        raise ValueError("ranking changed during account review")
    end = datetime.now(UTC)
    if (
        end < again
        or again < start
        or start.astimezone(IST).date() != end.astimezone(IST).date()
        or latest(root, end) != (day, state, gaps)
    ):
        raise ValueError("market session changed during review")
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
    return {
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
                "NO_VERIFIED_PREOPEN_ASSESSMENT",
                "NO_INTRADAY_SIZING" if state == "OPEN" else "CLOSE_REFERENCE_ONLY",
            }
        ),
        "existing_positions": result["holding_review"],
        "candidates": result["shortlist"],
    }


def review(root, source=None):
    _, state, gaps = latest(root, datetime.now(UTC))
    if state == "PREOPEN" and not gaps:
        return daily.review(root, source)
    return snapshot(root)


if __name__ == "__main__":
    try:
        daily.main(reader=review)
    except Exception as exc:
        raise SystemExit(
            "Private current review unavailable: " + type(exc).__name__
        ) from None
