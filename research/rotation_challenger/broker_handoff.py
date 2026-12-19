"""Manual, in-memory research only. No session files, orders or scheduled login."""

import json
import os
import stat
import sys
from collections import Counter
from datetime import UTC, date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import broker_context as context

IST = ZoneInfo("Asia/Kolkata")


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("duplicate input")
    return dict(pairs)


def _cash(amounts, phases):
    if (
        not isinstance(amounts, dict)
        or set(amounts) != phases
        or any(type(n) is not int or n < 0 for n in amounts.values())
    ):
        raise ValueError("invalid cash balances")
    return amounts.copy()


def _opening_lots(source, cash, roster):
    """Admit explicitly assigned, settled inception inventory, never synthetic trades."""
    statement = source["opening_statement"]
    if (
        not isinstance(statement, dict)
        or set(statement)
        != {
            "account_id",
            "session",
            "pending",
            "settled_cash_paise",
            "positions",
            "assignments",
        }
        or statement["account_id"] != source["account_id"]
        or statement["session"] != source["phase_zero"]
        or statement["pending"] != []
        or type(statement["settled_cash_paise"]) is not int
        or statement["settled_cash_paise"] != sum(cash.values())
        or not isinstance(statement["positions"], list)
        or not statement["positions"]
        or not isinstance(statement["assignments"], list)
    ):
        raise ValueError("inconsistent opening statement")
    inventory = {}
    names = set()
    for row in statement["positions"]:
        if (
            not isinstance(row, dict)
            or set(row) != {"isin", "symbol", "settled_shares"}
            or not isinstance(row["symbol"], str)
            or not row["symbol"]
            or row["symbol"] in names
            or context.broker_review.issuer_key(row["isin"]) is None
            or row["isin"] in inventory
            or roster.get(row["isin"], (None,))[0] != row["symbol"]
            or type(row["settled_shares"]) is not int
            or row["settled_shares"] <= 0
        ):
            raise ValueError("invalid opening position")
        names.add(row["symbol"])
        inventory[row["isin"]] = row["settled_shares"]
    return _assigned_lots(statement, inventory, cash, roster)


def _assigned_lots(statement, inventory, cash, roster):
    assigned = Counter()
    lots = {}
    for row in statement["assignments"]:
        if (
            not isinstance(row, dict)
            or set(row) != {"lot_id", "isin", "allocation", "shares"}
            or not isinstance(row["lot_id"], str)
            or not row["lot_id"]
            or row["lot_id"].strip() != row["lot_id"]
            or row["lot_id"] in lots
            or not isinstance(row["isin"], str)
            or row["isin"] not in inventory
            or not isinstance(row["allocation"], str)
            or row["allocation"] not in cash
            or type(row["shares"]) is not int
            or row["shares"] <= 0
        ):
            raise ValueError("invalid opening assignment")
        code = row["isin"]
        assigned[code] += row["shares"]
        lots[row["lot_id"]] = {
            "opening_lot_id": row["lot_id"],
            "session": statement["session"],
            "symbol": roster[code][0],
            "isin": code,
            "allocation": row["allocation"],
            "shares": row["shares"],
        }
    if dict(assigned) != inventory:
        raise ValueError("incomplete opening allocation")
    return lots


def _history(source, phases, fills, roster):
    """Apply only documented executions after the initial allocation review."""
    cash = _cash(source["initial_cash_paise"], phases)
    events = source["executions"]
    if not isinstance(events, list):
        raise ValueError("missing execution history")
    lots = _opening_lots(source, cash, roster) if "opening_statement" in source else {}
    seen = set(lots)
    session = ""
    proceeds = dict.fromkeys(phases, 0)
    for event in events:
        if not isinstance(event, dict) or set(event) != {
            "fill_id",
            "session",
            "allocation",
            "symbol",
            "isin",
            "shares",
            "side",
            "net_paise",
            "sold_lots",
        }:
            raise ValueError("incomplete execution")
        key = event["fill_id"]
        stamp = event["session"]
        phase = event["allocation"]
        qty = event["shares"]
        amount = event["net_paise"]
        if (
            not isinstance(key, str)
            or not key
            or key.strip() != key
            or key in seen
            or not isinstance(stamp, str)
            or stamp < session
            or stamp not in fills
            or phase != fills[stamp]
            or type(qty) is not int
            or qty <= 0
            or type(amount) is not int
            or amount <= 0
            or not isinstance(event["symbol"], str)
            or not event["symbol"]
            or not isinstance(event["isin"], str)
            or not event["isin"]
            or roster.get(event["isin"], (None,))[0] != event["symbol"]
        ):
            raise ValueError("unverified execution or allocation")
        seen.add(key)
        if stamp != session:
            cash = {k: cash[k] + proceeds[k] for k in phases}
            proceeds = dict.fromkeys(phases, 0)
            session = stamp
        if event["side"] == "BUY":
            if event["sold_lots"] != {} or amount > cash[phase]:
                raise ValueError("unfunded or invalid acquisition")
            cash[phase] -= amount
            lots[key] = {
                k: event[k]
                for k in (
                    "fill_id",
                    "session",
                    "allocation",
                    "symbol",
                    "isin",
                    "shares",
                )
            }
        elif event["side"] == "SELL":
            _reduce(lots, event)
            proceeds[phase] += amount
        else:
            raise ValueError("unsupported execution")
    if any(cash[k] + proceeds[k] != source["cash_paise"][k] for k in phases):
        raise ValueError("execution cash mismatch")
    return [v for v in lots.values() if v["shares"]]


def _reduce(lots, event):
    mapping = event["sold_lots"]
    if not isinstance(mapping, dict) or not mapping:
        raise ValueError("missing sale lots")
    for key, count in mapping.items():
        lot = lots.get(key)
        if (
            not lot
            or type(count) is not int
            or not 0 < count <= lot["shares"]
            or lot["session"] >= event["session"]
            or any(
                lot[field] != event[field] for field in ("symbol", "isin", "allocation")
            )
        ):
            raise ValueError("invalid sale attribution")
        lot["shares"] -= count
    if sum(mapping.values()) != event["shares"]:
        raise ValueError("sale quantity mismatch")


def prepare(source, account, day, calendar, roster):
    required = {"account_id", "session", "phase_zero", "cash_paise", "pending"}
    if (
        not isinstance(source, dict)
        or set(source)
        not in (
            required | {"open_lots"},
            required | {"initial_cash_paise", "executions"},
            required | {"initial_cash_paise", "executions", "opening_statement"},
        )
        or source["account_id"] != account.account_id
        or source["session"] != str(day)
        or source["pending"] != []
    ):
        raise ValueError("unverified session, account or pending activity")
    anchor = date.fromisoformat(source["phase_zero"])
    _, phase, days = context.research.paper_daily_phase(
        calendar, day, {"session": str(anchor)}
    )
    if "opening_statement" in source and (
        str(anchor) != source["phase_zero"] or days[0] != anchor
    ):
        raise ValueError("inconsistent opening date")
    if days[-1] != day:
        raise ValueError("not a trading session")
    phases = set(map(str, context.research.rotation.PHASES))
    amounts = _cash(source["cash_paise"], phases)
    books = {
        k: {"book": {}, "cash": f"{n // 100}.{n % 100:02d}", "pending": []}
        for k, n in amounts.items()
    }
    schedule = context.research.daily_rank_first_schedule(days)
    fills = {str(b): str(schedule[a]) for a, b in zip(days[:-1], days[1:], strict=True)}
    records = (
        source["open_lots"]
        if "open_lots" in source
        else _history(source, phases, fills, roster)
    )
    if not isinstance(records, list):
        raise ValueError("missing lot records")
    seen = set()
    for lot in records:
        if "opening_statement" in source and "opening_lot_id" in lot:
            book = books[lot["allocation"]]["book"]
            book[lot["symbol"]] = book.get(lot["symbol"], 0) + lot["shares"]
            continue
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
    ledger = {"session": str(day), "phase": phase, "allocations": books}
    if "opening_statement" in source:
        ledger["opening_history_digest"] = context.research.paper_digest(source)
    return ledger


def _posted_at(value):
    if not isinstance(value, str):
        raise ValueError("invalid settlement time")
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() is None or stamp.isoformat() != value:
        raise ValueError("explicit settlement time and offset required")
    return stamp.astimezone(UTC)


def _apply_change(row, account_id, amounts, seen, previous, cutoff):
    if not isinstance(row, dict) or set(row) != {
        "account_id",
        "reference",
        "settled_at",
        "kind",
        "amount_paise",
        "allocations_paise",
        "balance_after_paise",
    }:
        raise ValueError("incomplete settled cash change")
    reference = row["reference"]
    posted = _posted_at(row["settled_at"])
    amount = row["amount_paise"]
    portions = _cash(row["allocations_paise"], set(amounts))
    if (
        row["account_id"] != account_id
        or not isinstance(reference, str)
        or not reference.strip()
        or reference.strip() != reference
        or reference in seen
        or not previous < posted <= cutoff
        or row["kind"] not in ("SETTLED_DEPOSIT", "SETTLED_WITHDRAWAL")
        or type(amount) is not int
        or amount <= 0
        or sum(portions.values()) != amount
        or type(row["balance_after_paise"]) is not int
    ):
        raise ValueError("unverified settled cash change")
    sign = 1 if row["kind"] == "SETTLED_DEPOSIT" else -1
    for key, part in portions.items():
        amounts[key] += sign * part
    if min(amounts.values()) < 0 or sum(amounts.values()) != row["balance_after_paise"]:
        raise ValueError("settled cash balance mismatch")
    seen.add(reference)
    return posted


def prepare_current(root, source, account, day, calendar, roster, cutoff):
    """Apply externally documented post-close changes only to a fresh review."""
    if not isinstance(source, dict) or "settled_cash_changes" not in source:
        return prepare(source, account, day, calendar, roster)
    base = source.copy()
    changes = base.pop("settled_cash_changes")
    ledger = prepare(base, account, day, calendar, roster)
    fact = context.research.paper_followup_calendar(root, calendar, day, cutoff)
    if fact["state"] != "TRADING" or not isinstance(changes, list) or not changes:
        raise ValueError("missing verified close or cash history")
    previous = fact["close"]
    amounts = base["cash_paise"].copy()
    seen = set()
    for row in changes:
        previous = _apply_change(
            row, account.account_id, amounts, seen, previous, cutoff
        )
    for key, amount in amounts.items():
        ledger["allocations"][key]["cash"] = f"{amount // 100}.{amount % 100:02d}"
    ledger["cash_history_digest"] = context.research.paper_digest(source)
    ledger["post_close_cash"] = {
        "source": "EXTERNALLY_SUPPLIED",
        "change_count": len(changes),
        "latest_settlement": previous.astimezone(IST).isoformat(),
    }
    return ledger


def run(root, source, emit, confirm, *, fresh=False):
    now = datetime.now(UTC)
    day = now.astimezone(IST).date()
    (account,) = context.list_accounts(root)
    calendar = tuple(
        r for r in context.research.verified_paper_schedules(root) if r[0] <= now
    )
    if fresh:
        day, _ = context.research.paper_calendar_pair(
            root, day, morning=True, calendar=calendar
        )
        context._check_start(root, day, now, None, True)
    roster, _, _ = context.research.paper_member_evidence(root, day)
    ledger = prepare(source, account, day, calendar, roster)

    if fresh:
        emit(
            context.read(root, day, ledger=ledger, expected_account=account, fresh=True)
        )
        return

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
    if sys.argv[1:] not in ([], ["--independent-preopen"]):
        raise ValueError("unsupported mode")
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
        fresh=bool(sys.argv[1:]),
    )


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit("Private handoff unavailable: " + type(exc).__name__) from None
