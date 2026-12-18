"""Manual, in-memory research only. No session files, orders or scheduled login."""

import json
import os
import stat
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import broker_context as context

IST = ZoneInfo("Asia/Kolkata")


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("duplicate input")
    return dict(pairs)


def prepare(source, account, day, calendar, roster):
    if (
        set(source)
        != {"account_id", "session", "phase_zero", "cash_paise", "open_lots", "pending"}
        or source["account_id"] != account.account_id
        or source["session"] != str(day)
        or source["pending"] != []
    ):
        raise ValueError("unverified session, account or pending activity")
    anchor = date.fromisoformat(source["phase_zero"])
    _, phase, days = context.research.paper_daily_phase(
        calendar, day, {"session": str(anchor)}
    )
    if days[-1] != day:
        raise ValueError("not a trading session")
    phases = set(map(str, context.research.rotation.PHASES))
    amounts = source["cash_paise"]
    if set(amounts) != phases or any(
        type(n) is not int or n < 0 for n in amounts.values()
    ):
        raise ValueError("invalid cash balances")
    books = {
        k: {"book": {}, "cash": f"{n // 100}.{n % 100:02d}", "pending": []}
        for k, n in amounts.items()
    }
    schedule = context.research.daily_rank_first_schedule(days)
    fills = {str(b): str(schedule[a]) for a, b in zip(days[:-1], days[1:], strict=True)}
    if not isinstance(source["open_lots"], list):
        raise ValueError("missing lot records")
    seen = set()
    for lot in source["open_lots"]:
        if set(lot) != {"fill_id", "allocation", "symbol", "isin", "shares", "session"}:
            raise ValueError("incomplete lot")
        key = lot["fill_id"]
        name = lot["symbol"]
        q = lot["shares"]
        if (
            not isinstance(key, str)
            or not key.strip()
            or key.strip() != key
            or key in seen
            or type(q) is not int
            or q <= 0
            or fills.get(lot["session"]) != lot["allocation"]
            or lot["allocation"] not in phases
            or not name
            or not lot["isin"]
            or roster.get(lot["isin"], (None,))[0] != name
        ):
            raise ValueError("unverified or repeated lot")
        seen.add(key)
        book = books[lot["allocation"]]["book"]
        book[name] = book.get(name, 0) + q
    return {"session": str(day), "phase": phase, "allocations": books}


def run(root, source, emit, confirm):
    now = datetime.now(UTC)
    day = now.astimezone(IST).date()
    (account,) = context.list_accounts(root)
    calendar = tuple(
        r for r in context.research.verified_paper_schedules(root) if r[0] <= now
    )
    roster, _, _ = context.research.paper_member_evidence(root, day)
    ledger = prepare(source, account, day, calendar, roster)

    def review(prior=None):
        return context.read(
            root, day, ledger=ledger, prior=prior, expected_account=account
        )

    evening = review()
    prior = evening["portfolio_assessment"]
    emit(evening)
    if prior["status"] != "SHADOW_EVENING" or not confirm():
        return
    emit(review(prior))


def main():
    if not sys.stdout.isatty() or sys.stdin.isatty():
        raise ValueError("private pipe input and terminal output required")
    if not stat.S_ISFIFO(os.fstat(sys.stdin.fileno()).st_mode):
        raise ValueError("pipe required")
    payload = sys.stdin.buffer.read(262145)
    if len(payload) > 262144:
        raise ValueError("oversized input")

    def emit(result):
        print(json.dumps(result, allow_nan=False))

    def confirm():
        with open("/dev/tty", encoding="utf-8") as tty:
            print("Type RECHECK before the next open for a fresh read-only review.")
            return tty.readline().strip() == "RECHECK"

    run(
        Path.home() / "SwingTradingAIAssistantData",
        json.loads(payload, object_pairs_hook=unique),
        emit,
        confirm,
    )


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit("Private handoff unavailable: " + type(exc).__name__) from None
