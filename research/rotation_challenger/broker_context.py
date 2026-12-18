"""Manual read-only bridge. No broker snapshots, secrets or orders are written."""

import json
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import broker_identity
import delivery_paper_preview as shadow
import portfolio_research as research

from swing_trading_ai_assistant.portfolio.accounts import list_accounts
from swing_trading_ai_assistant.portfolio.angel_one import AngelOneClient
from swing_trading_ai_assistant.portfolio.cli import _open_client


def ticker(s):
    return s.upper().removesuffix("-EQ")


def active(order):
    return (order.status or "").upper() not in {
        "COMPLETE",
        "CANCELLED",
        "REJECTED",
        "EXPIRED",
        "DISABLED",
        "DELETED",
    }


def index_book(book):
    owned = {}
    flags = {}
    seen = set()
    for h in book:
        s = ticker(h.symbol)
        if s in owned or not h.isin or h.isin in seen:
            raise ValueError("ambiguous holding")
        seen.add(h.isin)
        owned[s] = h
        if h.t1_quantity:
            flags.setdefault(s, set()).add("unsettled")

    return owned, flags


def reconcile(book, positions, orders, trades, rules):
    owned, flags = index_book(book)

    def flag(row, reason):
        labels = flags.setdefault(ticker(row.symbol), set())
        labels.add(reason)
        if row.exchange != "NSE" or not row.symbol.upper().endswith("-EQ"):
            labels.add("identity_unverified")

    for p in positions:
        if p.quantity:
            flag(p, "position")
    for t in trades:
        flag(t, "recent_fill")
    for o in orders:
        if o.filled_quantity:
            flag(o, "recent_fill")
        if active(o) or o.pending_quantity > 0:
            flag(o, "open_order")
    flag_rules(rules, flag)
    return owned, flags


def flag_rules(rules, flag):
    for r in rules:
        if active(r):
            flag(r, "standing_instruction")
            if r.side != "SELL":
                flag(r, "contingent_cash")


def blockers(flags, limitations):
    risks = {"identity_unverified", "contingent_cash", "open_order"}
    reasons = {
        reason for values in flags.values() for reason in risks.intersection(values)
    }
    reasons.update(
        set(limitations) & {"GTT_RESULTS_TRUNCATED", "GTT_STATUS_UNAVAILABLE"}
    )
    return sorted(reasons)


def assess(saved, members, raw, diagnostic, cash, owned, flags, limitations=()):
    ranking = [r["symbol"] for r in saved["ranked_pool"]]
    ranks = {s: i for i, s in enumerate(ranking, 1)}
    roster = {s: (isin, sector) for isin, (s, sector) in members.items()}
    if len(roster) != len(members):
        raise ValueError("duplicate symbols")
    held_ids = {h.isin for h in owned.values()}
    names = saved["shortlist"]
    conflicts = {s for s in names if roster[s][0] in held_ids}
    exposure = saved["policy_exposure"]["target_pct"]
    if diagnostic["regime"][-1] is None:
        raise ValueError("unknown regime")
    if diagnostic["regime"][-1] < -2:
        exposure *= 0.8
    budget = int(cash // 4)
    modeled = {}
    blocked = blockers(flags, limitations)
    if budget and names and not blocked:
        unique = [
            s for s in names if s not in flags and s not in conflicts and s not in owned
        ]
        if unique:
            plan = shadow.preview(
                unique,
                {s: roster[s][1] for s in unique},
                {s: float(raw[s].bars[-1].close) for s in unique},
                {},
                budget,
                exposure,
            )
            modeled = {row["symbol"]: row["shares"] for row in plan["additions"]}
    return {
        "research_only": True,
        "session": saved["session"],
        "orders": [],
        "sizing_blockers": blocked,
        "provider_limitations": sorted(set(limitations)),
        "cash_ceiling_inr": str(cash),
        "hypothetical_quarter_cash": budget,
        "holding_review": [
            {
                "symbol": s,
                "shares": str(h.quantity),
                "rank": ranks.get(s) if roster.get(s, (None,))[0] == h.isin else None,
                "state": "UNASSIGNED_TO_STRATEGY",
                "flags": sorted(flags.get(s, ())),
            }
            for s, h in owned.items()
        ],
        "activity": {s: sorted(v) for s, v in flags.items()},
        "shortlist": [
            {
                "symbol": s,
                "overlap": s in conflicts or s in owned,
                "flags": sorted(flags.get(s, ())),
                "illustrative_shares_only": None if blocked else modeled.get(s, 0),
            }
            for s in names
        ],
        "limits": "No sleeve mapping, action clearance or opening-price check. Cash-only illustration, no approved trades.",
    }


def read(root, day):
    now = datetime.now(UTC)
    if day != now.astimezone(ZoneInfo("Asia/Kolkata")).date():
        raise ValueError("requires today's close")
    _, saved, _, _, _ = research.paper_daily_source(
        root, day, research.verified_paper_schedules(root), now, ranked_source=True
    )
    diagnostic, members, raw = shadow._rebuild(root, day, saved)
    lookup, receipt = broker_identity.capture(root, day, members)
    (account,) = list_accounts(root)
    _, client = _open_client(root, account.account_id)
    if not isinstance(client, AngelOneClient):
        raise ValueError("unsupported account")
    cash = client.cash_ceiling()
    sections = (
        client.holdings(),
        client.positions(),
        client.orders(),
        client.trades(),
        client.checked_gtt_rules(),
    )
    book, positions, orders, trades, rules = (section.rows for section in sections)
    owned, flags = reconcile(
        book,
        [broker_identity.resolve(row, lookup) for row in positions],
        [broker_identity.resolve(row, lookup) for row in orders],
        [broker_identity.resolve(row, lookup, orders) for row in trades],
        [broker_identity.resolve(row, lookup) for row in rules],
    )
    limitations = [reason for section in sections for reason in section.limitations]
    if client.cash_ceiling() != cash:
        raise ValueError("cash changed during review")
    result = assess(saved, members, raw, diagnostic, cash, owned, flags, limitations)
    result["bse_evidence"] = receipt
    return result


if __name__ == "__main__":
    try:
        report = read(
            Path.home() / "SwingTradingAIAssistantData",
            datetime.now(ZoneInfo("Asia/Kolkata")).date(),
        )
    except Exception as exc:
        raise SystemExit("Review unavailable: " + type(exc).__name__) from None
    print(json.dumps(report, allow_nan=False))
