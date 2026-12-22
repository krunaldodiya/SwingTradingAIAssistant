"""Manual read-only bridge. No broker snapshots, secrets or orders are written."""

import json
from datetime import UTC, date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import broker_identity
import broker_participation
import broker_review
import delivery_membership_guard as membership
import delivery_paper_preview as shadow
import delivery_session_runner as simulation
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
    symbols = set()
    for h in book:
        s = ticker(h.symbol)
        if s in symbols or not h.isin or h.isin in seen:
            raise ValueError("ambiguous holding")
        seen.add(h.isin)
        symbols.add(s)
        if h.quantity < 0 or h.t1_quantity < 0:
            raise ValueError("invalid holding quantity")
        if not h.quantity:
            flags.setdefault(s, set()).add("zero_balance")
        else:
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
        set(limitations)
        & {
            "GTT_RESULTS_TRUNCATED",
            "GTT_STATUS_UNAVAILABLE",
            "PAYOUT_FIELD_MISSING",
            "PAYOUT_USAGE_UNVERIFIED",
            "PAYOUT_FIELD_INVALID",
            "AVAILABLE_NET_FIELD_INVALID",
        }
    )
    return sorted(reasons)


def holding_review(owned, ranks, roster, raw, flags, day):
    total = sum(h.current for h in owned.values())
    rows = []
    for s, h in owned.items():
        same = roster.get(s, (None,))[0] == h.isin
        close = raw[s].bars[-1] if same and s in raw and raw[s].bars else None
        aligned = (
            close is not None
            and str(close.session) == day
            and float(h.last_price) == float(close.close)
        )
        rows.append(
            {
                "symbol": s,
                "shares": str(h.quantity),
                "holding_weight_ex_cash_pct": round(float(100 * h.current / total), 4)
                if total > 0
                else None,
                "unrealized_pct": float(h.pnl_pct) if h.pnl_pct is not None else None,
                "sector": roster[s][1] if same else None,
                "rank": ranks.get(s) if same else None,
                "close_matches": aligned,
                "state": "UNASSIGNED_TO_STRATEGY"
                if aligned
                else "CHECK_IDENTITY_OR_PRICE",
                "flags": sorted(flags.get(s, ())),
            }
        )
    return rows


def exposure_checks(names, roster, owned, flags, holdings):
    """Report current equity exposure only, never inferred free strategy slots."""
    total = sum(h.current for h in owned.values())
    complete = all(row["close_matches"] and row["sector"] for row in holdings)
    usable = complete and (not owned or total > 0)
    checks = {}
    for name in names:
        isin, sector = roster[name]
        matched = [s for s, h in owned.items() if h.isin == isin]
        key = broker_review.issuer_key(isin)
        related = sorted(
            s
            for s, h in owned.items()
            if key and h.isin != isin and broker_review.issuer_key(h.isin) == key
        )
        alternatives = sorted(
            s
            for s in names
            if key and s != name and broker_review.issuer_key(roster[s][0]) == key
        )
        peers = sorted(
            row["symbol"] for row in holdings if sector and row["sector"] == sector
        )
        labels = set(flags.get(name, ()))
        for s in matched + related:
            labels.update(flags.get(s, ()))
        uncertain = any("identity_unverified" in f for f in flags.values())
        if (name in owned and owned[name].isin != isin) or (
            matched and name not in matched
        ):
            relationship = "IDENTITY_REVIEW"
        elif related or alternatives:
            relationship = "ISSUER_REVIEW"
        elif matched:
            relationship = "EXISTING_HOLDING"
        elif uncertain or labels - {"zero_balance"}:
            relationship = "ACTIVITY_REVIEW"
        else:
            relationship = "NO_CURRENT_HOLDING"
        weight = None
        if usable and sector:
            weight = (
                round(float(100 * sum(owned[s].current for s in peers) / total), 4)
                if total
                else 0.0
            )
        checks[name] = {
            "relationship": relationship,
            "same_issuer_other_holdings": related,
            "same_issuer_other_candidates": alternatives,
            "industry": sector,
            "known_industry_holdings": peers,
            "industry_weight_ex_cash_pct": weight,
            "activity_review_required": uncertain or bool(labels - {"zero_balance"}),
        }
    return checks


def assess(saved, members, raw, diagnostic, cash, owned, flags, limitations=()):
    ranking = [r["symbol"] for r in saved["ranked_pool"]]
    ranks = {s: i for i, s in enumerate(ranking, 1)}
    roster = {s: (isin, sector) for isin, (s, sector) in members.items()}
    if len(roster) != len(members):
        raise ValueError("duplicate symbols")
    held_ids = {h.isin for h in owned.values()}
    names = saved["shortlist"]
    conflicts = {s for s in names if roster[s][0] in held_ids}
    blocked = blockers(flags, limitations)
    holdings = holding_review(owned, ranks, roster, raw, flags, saved["session"])
    checked = exposure_checks(names, roster, owned, flags, holdings)
    return {
        "research_only": True,
        "session": saved["session"],
        "orders": [],
        "sizing_blockers": blocked,
        "provider_limitations": sorted(set(limitations)),
        "cash_ceiling_inr": str(cash),
        "hypothetical_quarter_cash": None,
        "holding_review": holdings,
        "zero_quantity_rows": sorted(
            s for s, f in flags.items() if "zero_balance" in f
        ),
        "activity": {s: sorted(v) for s, v in flags.items()},
        "shortlist": [
            {
                "symbol": s,
                "overlap": s in conflicts
                or s in owned
                or bool(checked[s]["same_issuer_other_holdings"]),
                "flags": sorted(flags.get(s, ())),
                "illustrative_shares_only": None,
                "exposure_check": checked[s],
            }
            for s in names
        ],
        "limits": "Portfolio assessment is separate. No approved trades.",
    }


def session_check(root, day, saved, header, prior, cutoff, *, fresh=False):
    following = (
        date.fromisoformat(saved["next_session"]) if saved.get("next_session") else None
    )
    if prior is not None or fresh:
        today = cutoff.astimezone(ZoneInfo("Asia/Kolkata")).date()
        brief = research.paper_daily_morning(
            root, today, now=cutoff, ranked_source=True
        )
        if (
            brief.get("status") != "WATCHLIST_ONLY"
            or brief.get("for_session") != str(today)
            or following not in (None, today)
            or brief.get("ranking") != research.paper_ranked_report(saved, header)
        ):
            raise ValueError("morning ranking or session differs")
        opening = datetime.fromisoformat(brief["confirmed_next_open"])
        if (
            opening.astimezone(ZoneInfo("Asia/Kolkata")).date() != today
            or cutoff >= opening
        ):
            raise ValueError("morning session unavailable")
        return today, opening
    if following is not None:
        calendar = tuple(
            row for row in research.verified_paper_schedules(root) if row[0] <= cutoff
        )
        if research.paper_calendar_pair(root, day, calendar=calendar) != (
            day,
            following,
        ):
            raise ValueError("next session differs")
    return following, None


def _published_session(root, day, saved, header, cutoff, prior, following, opening):
    """Read calendar evidence only. No simulated book enters the private review."""
    if saved.get("next_session") or (
        prior is not None and not prior.get("calendar_binding")
    ):
        return None
    directory = root / simulation.DIRECTORY
    path = directory / f"close-plan-{day}.json"
    if directory.is_symlink() or path.is_symlink():
        raise ValueError("unsafe calendar plan")
    if not path.exists() and prior is None:
        return None
    unassessed = directory / f"unassessed-{day}.json"
    if unassessed.exists() or unassessed.is_symlink():
        raise ValueError("conflicting evening status")
    close, digest = simulation.ledger.receipt(directory, day, "close-plan", cutoff)
    if "forward" not in close and prior is None:
        return None
    stamp = datetime.fromisoformat(close["recorded_at"])
    proof = simulation.ledger.planner.forward_binding(
        directory, day, saved, header, stamp
    )
    planned = datetime.fromisoformat(proof["opening"])
    simulation.ledger.planner.check_open(
        proof, close, planned if prior is None else opening
    )
    target = date.fromisoformat(proof["target"])
    binding = {"close_receipt": digest, "schedule": proof}
    if (
        close["ranking_receipt"] != header["receipt_digest"]
        or close["case"]["source_digest"] != saved["digest"]
        or (
            prior is None
            and (
                cutoff.astimezone(ZoneInfo("Asia/Kolkata")).date() != day
                or cutoff >= planned
            )
        )
        or (
            prior is not None
            and (prior["calendar_binding"] != binding or following != target)
        )
    ):
        raise ValueError("different private review calendar")
    if prior is None:
        schedules = tuple(research.verified_paper_schedules(root))
        simulation.ledger.planner.gap.check_calendar(root, schedules, day, cutoff)
        fact = research.paper_followup_calendar(root, schedules, target, cutoff)
        if fact["state"] != "CALENDAR_UNKNOWN" and (
            fact["state"] != "TRADING" or fact["open"] != planned
        ):
            raise ValueError("amended private review calendar")
    return (
        binding,
        research.read_paper_forward_receipt(
            simulation.ledger.planner.forward_path(directory, day), available_by=stamp
        ),
        header,
        stamp,
    )


def _allocation_status(result, assessment, ledger, saved, owned, roster, funds):
    audit = assessment.get("reconciliation")
    if audit is None:
        audit = broker_review.audit_ledger(
            ledger, saved["session"], owned, roster, funds.ceiling
        )
    result["allocation_reconciliation"] = audit
    if ledger is not None:
        for item in result["holding_review"]:
            if item["close_matches"]:
                item["state"] = (
                    "ALLOCATION_DISCREPANCY"
                    if item["symbol"] in audit["differences"]
                    else "LEDGER_QUANTITY_MATCHED"
                )


def _check_start(root, day, now, prior, fresh):
    today = now.astimezone(ZoneInfo("Asia/Kolkata")).date()
    if fresh:
        if prior is not None:
            raise ValueError("independent review cannot consume a previous decision")
        schedule = tuple(
            r for r in research.verified_paper_schedules(root) if r[0] <= now
        )
        previous, _ = research.paper_calendar_pair(
            root, today, morning=True, calendar=schedule
        )
        fact = research.paper_followup_calendar(root, schedule, today, now)
        if (
            previous != day
            or fact["state"] != "TRADING"
            or now >= fact["open"]
            or not any(
                stamp.astimezone(ZoneInfo("Asia/Kolkata")).date() == today
                and digest in fact["digests"]
                for stamp, digest, *_ in schedule
            )
        ):
            raise ValueError("independent review requires timely adjacent session")
    elif prior is None and day != today:
        raise ValueError("requires today's close")


def _sections(client):
    return (
        client.holdings(),
        client.positions(),
        client.orders(),
        client.trades(),
        client.checked_gtt_rules(),
    )


def _confirm_account(client, sections, funds, assessment):
    if not (assessment.get("decisions") or assessment.get("provisional")):
        return
    confirm_snapshot(client, sections, funds)


def confirm_snapshot(client, sections, funds):
    latest = _sections(client)
    if any(
        a.rows != b.rows or a.limitations != b.limitations
        for a, b in zip(sections, latest, strict=True)
    ):
        raise ValueError("account activity changed during review")
    if client.funds_evidence() != funds:
        raise ValueError("cash changed before publication")


def account_snapshot(root, expected_account, lookup):
    (account,) = list_accounts(root)
    if expected_account is not None and (
        account.account_id,
        account.identity_fingerprint,
    ) != (expected_account.account_id, expected_account.identity_fingerprint):
        raise ValueError("registered account changed")
    opened, client = _open_client(root, account.account_id)
    if (
        opened.identity_fingerprint != account.identity_fingerprint
        or opened.account_id != account.account_id
    ):
        raise ValueError("broker account changed at login")
    if not isinstance(client, AngelOneClient):
        raise ValueError("unsupported account")
    funds = client.funds_evidence()
    sections = _sections(client)
    book, positions, orders, trades, rules = (section.rows for section in sections)
    owned, flags = reconcile(
        book,
        [broker_identity.resolve(row, lookup) for row in positions],
        [broker_identity.resolve(row, lookup) for row in orders],
        [broker_identity.resolve(row, lookup, orders) for row in trades],
        [broker_identity.resolve(row, lookup) for row in rules],
    )
    limitations = [reason for section in sections for reason in section.limitations]
    limitations.extend(funds.limitations)
    if client.funds_evidence() != funds:
        raise ValueError("cash changed during review")
    return client, funds, sections, owned, flags, limitations


def read(root, day, *, ledger=None, prior=None, expected_account=None, fresh=False):
    now = datetime.now(UTC)
    _check_start(root, day, now, prior, fresh)
    _, saved, header, _, _ = research.paper_daily_source(
        root, day, research.verified_paper_schedules(root), now, ranked_source=True
    )
    membership.require(root, day, saved)
    with research.replay_closing_inputs(root, day) as closing_inputs:
        diagnostic, members, raw = shadow._rebuild(root, day, saved)
    lookup, receipt = broker_identity.retained(root, day, members, now)
    client, funds, sections, owned, flags, limitations = account_snapshot(
        root, expected_account, lookup
    )
    result = assess(
        saved, members, raw, diagnostic, funds.ceiling, owned, flags, limitations
    )
    roster = {s: (isin, sector) for isin, (s, sector) in members.items()}
    cutoff = datetime.now(UTC)
    following, opening = session_check(
        root, day, saved, header, prior, cutoff, fresh=fresh
    )
    binding = (
        None
        if fresh
        else _published_session(
            root, day, saved, header, cutoff, prior, following, opening
        )
    )
    if binding:
        following = date.fromisoformat(binding[0]["schedule"]["target"])
    states = (
        research.paper_daily_action_states(
            root,
            {
                s: roster[s][0]
                for s in ({r["symbol"] for r in saved["ranked_pool"]} | set(owned))
                if s in roster
            },
            following,
            cutoff,
        )
        if following is not None
        else {}
    )
    if any(not row["close_matches"] for row in result["holding_review"]):
        limitations.append("HOLDING_MARK_UNVERIFIED")
    result["portfolio_assessment"] = (
        broker_review.independent if fresh else broker_review.review
    )(
        saved,
        diagnostic,
        roster,
        raw,
        funds.ceiling,
        owned,
        flags,
        set(result["sizing_blockers"]) | set(limitations),
        ledger,
        states,
        prior=prior,
        calendar_evidence=binding,
        **(
            {"observed": cutoff, "opening": opening, "target": following}
            if fresh
            else {}
        ),
    )
    assessment = result["portfolio_assessment"]
    _allocation_status(result, assessment, ledger, saved, owned, roster, funds)
    result["company_review"] = broker_review.explain(assessment, result)
    for item in result["company_review"]:
        item["action_evidence"] = states.get(
            item["symbol"],
            "IDENTITY_UNVERIFIED" if following else "NEXT_SESSION_UNVERIFIED",
        )
    result["sizing_blockers"] = sorted(
        set(result["sizing_blockers"]) | set(assessment.get("reasons", []))
    )
    if fresh:
        result.update(
            review_mode="INDEPENDENT_PREOPEN_RESEARCH",
            unsettled_only=sorted(
                s
                for s, labels in flags.items()
                if "unsettled" in labels and s not in owned
            ),
            reviewed_ids={
                item["symbol"]: roster[item["symbol"]][0]
                for item in result["company_review"]
                if item["symbol"] in states
            },
            candidate_marks={
                s: (roster[s][0], str(raw[s].bars[-1].close))
                for s in saved["shortlist"]
                if s in raw and raw[s].bars[-1].session == day
            },
            observed_at=cutoff.isoformat(),
            expires_at=opening.isoformat(),
            ranking_receipt=header["receipt_digest"],
            orders=[],
        )
        broker_participation.attach(
            closing_inputs,
            day,
            following,
            result["company_review"],
            result["reviewed_ids"],
        )
    _confirm_account(client, sections, funds, assessment)
    if opening is not None and datetime.now(UTC) >= opening:
        raise ValueError("review crossed the open")
    result["verified_morning_session"] = str(following) if opening is not None else None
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
