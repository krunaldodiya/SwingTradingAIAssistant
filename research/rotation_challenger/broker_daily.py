"""Quarantined legacy interactive read-only overlay for retained historical
Rank-First projections.

No scheduled writer produces the legacy morning/evening projections since
25 December 2026; missing projections fail closed. New-session quantities come
only from the Rotation-4 readiness review.
"""

import json
import os
import stat
import sys
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import broker_handoff as handoff
import delivery_watchlist_audit as audit

context = handoff.context
engine = context.research


def pair(root, now):
    target = now.astimezone(handoff.IST).date()
    calendar = tuple(r for r in engine.verified_paper_schedules(root) if r[0] <= now)
    day, _ = engine.paper_calendar_pair(root, target, morning=True, calendar=calendar)
    context._check_start(root, day, now, None, True)
    proof = audit.audit(root, day, target, now=now)
    morning, stamp = audit.projection(root, "morning", target, now)
    current = engine.paper_daily_morning(root, target, now=now, ranked_source=True)
    if (
        proof["status"] != "WATCHLIST_PAIR_MATCH"
        or proof["watchlist_receipt_digest"]
        != current["ranking"]["watchlist_receipt_digest"]
        or engine.paper_digest(morning) != engine.paper_digest(current)
        or proof["verified_morning_checks"] != current["watchlist_checks"]
    ):
        raise ValueError("scheduled evidence changed, refresh the morning report")
    return day, target, calendar, current, stamp


def summarize(report, morning, ledger):
    ranking = morning["ranking"]
    checks = morning["watchlist_checks"]["rows"]
    names = ranking["shortlist"]
    if (
        report["orders"] != []
        or report["review_mode"] != "INDEPENDENT_PREOPEN_RESEARCH"
        or report["ranking_receipt"] != ranking["watchlist_receipt_digest"]
        or report["session"] != ranking["session"]
        or report["verified_morning_session"] != morning["for_session"]
        or report["expires_at"] != morning["confirmed_next_open"]
        or [r["symbol"] for r in checks] != names
        or [r["symbol"] for r in report["shortlist"]] != names
    ):
        raise ValueError("unbound private review")
    assessment = report["portfolio_assessment"]
    reconciliation = report["allocation_reconciliation"]
    ready = (
        ledger is not None
        and not report["sizing_blockers"]
        and reconciliation["cash_ceiling_matches"] is True
        and reconciliation["holdings_match"] is True
        and assessment["status"] == "INDEPENDENT_PREOPEN_RESEARCH"
    )
    rows = report["company_review"]
    by_name = {r["symbol"]: r for r in rows}
    if len(rows) != len(by_name) or not set(names) <= by_name.keys():
        raise ValueError("missing or duplicate review")
    for item in checks:
        row = by_name[item["symbol"]]
        if item["action_coverage"] != row["action_evidence"]:
            raise ValueError("changed action evidence")
        isin, price = report["candidate_marks"][item["symbol"]]
        if (
            item["price_status"] != "PRICE_VERIFIED"
            or item["isin"] != isin
            or not Decimal(price).is_finite()
            or Decimal(price) <= 0
            or Decimal(price) != Decimal(item["decision_close"])
        ):
            raise ValueError("unverified candidate close")
    for row in rows:
        if row["modeled_delta"] is not None and (
            not ready or row["action_evidence"] != context.broker_review.CLEAR
        ):
            raise ValueError("unexpected quantity")
    complete = ready and all(row["modeled_delta"] is not None for row in rows)
    others = [r for r in rows if r["symbol"] not in names]
    ordered = [by_name[s] for s in names] + others
    purchases = None
    if complete:
        purchases = [
            {
                "symbol": row["symbol"],
                "assessment": row["assessment"],
                "requested_shares": row["modeled_delta"],
                "volume_scenario_shares": row["participation_scenario"][
                    "scenario_delta"
                ],
                "maximum_modeled_open_inr": row["maximum_modeled_open_inr"],
            }
            for row in ordered
            if row["assessment"] in {"BUY", "ADD"} and row["modeled_delta"] > 0
        ]
    return {
        "research_only": True,
        "orders": [],
        "source_close": report["session"],
        "for_session": morning["for_session"],
        "observed_at": report["observed_at"],
        "expires_at": report["expires_at"],
        "ranking_receipt": report["ranking_receipt"],
        "sizing_blockers": report["sizing_blockers"],
        "status": assessment["status"],
        "allocation_reconciliation": reconciliation,
        "post_close_cash": ledger.get("post_close_cash") if ledger else None,
        "review_passed_account_checks": ready,
        "quantity_assessment_complete": complete,
        "unsettled_only": [{"symbol": s} for s in report["unsettled_only"]],
        "existing_positions": [
            {
                "symbol": row["symbol"],
                "held_shares": row["held_shares"],
                "action_evidence": row["action_evidence"],
                "assessment": row["assessment"],
                "requested_change": row["modeled_delta"],
                "shares_if_fully_filled": (
                    row["exposure_at_close"]["if_filled_shares"]
                    if row["modeled_delta"] is not None
                    else None
                ),
                "reasons": row["reasons"],
            }
            for row in ordered
            if row["held_shares"] is not None
        ],
        "modeled_purchases": purchases,
        "candidates": [
            {
                **by_name[c["symbol"]],
                "rank": c["rank"],
                "decision_close": c["decision_close"],
                "exposure_check": candidate["exposure_check"],
            }
            for c, candidate in zip(checks, report["shortlist"], strict=True)
        ],
        "other_companies": others,
    }


def review(root, source=None):
    start = datetime.now(UTC)
    day, target, calendar, morning, stamp = pair(root, start)
    (account,) = context.list_accounts(root)
    ledger = None
    if source is not None:
        roster, _, _ = engine.paper_member_evidence(root, day)
        ledger = handoff.prepare_current(
            root, source, account, day, calendar, roster, start
        )
    report = context.read(
        root, day, ledger=ledger, expected_account=account, fresh=True
    )
    result = summarize(report, morning, ledger)
    again, today, _, latest, written = pair(root, datetime.now(UTC))
    if (
        (again, today, written) != (day, target, stamp)
        or engine.paper_digest(latest) != engine.paper_digest(morning)
        or datetime.now(UTC) >= datetime.fromisoformat(result["expires_at"])
    ):
        raise ValueError("expired or changed scheduled evidence")
    _recheck_actions(root, target, report)
    if datetime.now(UTC) >= datetime.fromisoformat(result["expires_at"]):
        raise ValueError("expired during action check")
    return result


def _recheck_actions(root, target, report):
    ids = report["reviewed_ids"]
    rows = report["company_review"]
    if any(
        row["modeled_delta"] is not None and not ids.get(row["symbol"]) for row in rows
    ):
        raise ValueError("missing reviewed identity")
    expected = {r["symbol"]: r["action_evidence"] for r in rows if r["symbol"] in ids}
    if (
        ids
        and engine.paper_daily_action_states(root, ids, target, datetime.now(UTC))
        != expected
    ):
        raise ValueError("changed company action evidence")


def main(*, reader=review):
    if not sys.stdout.isatty() or len(sys.argv) != 1:
        raise ValueError("private interactive terminal required")
    source = None
    if not sys.stdin.isatty():
        if not stat.S_ISFIFO(os.fstat(sys.stdin.fileno()).st_mode):
            raise ValueError("optional ledger requires a pipe")
        raw = sys.stdin.buffer.read(262145)
        if len(raw) > 262144:
            raise ValueError("oversized ledger")
        source = json.loads(raw, object_pairs_hook=handoff.unique)
        if not isinstance(source, dict):
            raise ValueError("invalid ledger")
    result = reader(Path.home() / "SwingTradingAIAssistantData", source)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit(
            "Private daily report unavailable: " + type(exc).__name__
        ) from None
