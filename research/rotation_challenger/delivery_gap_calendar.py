"""Dated public evidence for isolated multi-day simulation plans only."""

import re
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import portfolio_research as engine

from swing_trading_ai_assistant.market_data import current_evidence_acquisition as cal

SCHEMA = "isolated-gap-schedule@v1"
IST = ZoneInfo("Asia/Kolkata")


def dates(day):
    numbers = engine._DECEMBER_CM_TRADE_NUMBERS
    if day not in numbers:
        return []
    result = []
    for offset in range(1, 5):
        target = day + timedelta(days=offset)
        result.append(target)
        if target in numbers:
            return result
    return []


def _check_date(day, target, row, release):
    listed = target in engine._DECEMBER_CM_TRADE_NUMBERS
    allowed = {"SCHEDULED_TRADING"} if listed else {"PUBLISHED_CLOSURE"}
    if not listed and target.weekday() >= 5:
        allowed.add("NO_PUBLISHED_WEEKEND_HOURS")
    opening = cal._regular_opening(target)[0].isoformat() if listed else None
    sources = row["sources"]
    if (
        row["schema"]
        != (
            "rank-first-forward-calendar-preview@v1"
            if target == day + timedelta(days=1)
            else "isolated-forward-date@v1"
        )
        or row["decision_session"] != str(day)
        or row["adjacent_calendar_date"] != str(target)
        or row["status"] not in allowed
        or row["scheduled_open"] != opening
        or row["confirmed_morning_schedule_required"] is not True
        or row["used_for_entry_assessment"] is not False
        or row["rolling_coverage"] != ["2026-12-01", "2026-12-31"]
        or row["positive_trade_dates_in_release"] != 22
        or row["target_normal_t1_settlement_number"]
        != engine._DECEMBER_CM_TRADE_NUMBERS.get(target)
        or [s["url"] for s in sources]
        != [
            engine._DECEMBER_CM_ROLLING_URL,
            cal.nse_holiday_master_url_v1(target.year),
            cal.upstox_market_timings_url_v1(target),
        ]
        or sources[0]["sha256"] != engine._DECEMBER_CM_ROLLING_SHA256
        or sources[1]["sha256"] != release
        or any(not re.fullmatch("[a-f0-9]{64}", s["sha256"]) for s in sources)
    ):
        raise ValueError("missing or conflicting intervening date")
    return [datetime.fromisoformat(s["observed_at"]) for s in sources] + [
        datetime.fromisoformat(row["as_of"])
    ]


def validate(proof, watch, header, *, available_by):
    if proof.get("schema") != SCHEMA:
        return engine.validate_paper_forward_receipt(
            proof, watch, header, available_by=available_by
        )
    day = date.fromisoformat(watch["session"])
    grid = dates(day)
    rows = proof["dates"]
    if (
        len(grid) < 2
        or len(rows) != len(grid)
        or watch["status"] != "WATCHLIST_ONLY"
        or watch.get("next_session") is not None
        or header["decision"] != watch
        or not re.fullmatch("[a-f0-9]{64}", header["receipt_digest"])
        or proof["session"] != str(day)
        or proof["watchlist_digest"] != watch["digest"]
        or proof["watchlist_receipt_digest"] != header["receipt_digest"]
        or proof["digest"]
        != engine.paper_digest({k: v for k, v in proof.items() if k != "digest"})
    ):
        raise ValueError("unbound multi-day plan")
    stamps = [datetime.fromisoformat(header["recorded_at"])]
    release = rows[0]["sources"][1]["sha256"]
    for target, row in zip(grid, rows, strict=True):
        stamps.extend(_check_date(day, target, row, release))
    stamps.append(datetime.fromisoformat(proof["recorded_at"]))
    if (
        any(
            t.utcoffset() != timedelta() or t.astimezone(IST).date() != day
            for t in stamps
        )
        or stamps != sorted(stamps)
        or stamps[-1] > available_by
    ):
        raise ValueError("untimely multi-day plan")
    return grid[-1], cal._regular_opening(grid[-1])[0], stamps[-2]


def check_calendar(root, schedule, day, cutoff):
    for target in dates(day)[:-1]:
        if engine.paper_followup_calendar(root, schedule, target, cutoff)[
            "state"
        ] not in {"CALENDAR_UNKNOWN", "CLOSED"}:
            raise ValueError("unexpected intervening session")


def capture(root, directory, day, watch, header):
    rows = []
    for target in dates(day):
        row = engine._paper_forward_date(root, day, target)
        rows.append(row)
        _check_date(day, target, row, rows[0]["sources"][1]["sha256"])
    now = engine.datetime.now(UTC)
    data = {
        "schema": SCHEMA,
        "session": str(day),
        "recorded_at": now.isoformat(),
        "watchlist_digest": watch["digest"],
        "watchlist_receipt_digest": header["receipt_digest"],
        "dates": rows,
    }
    proof = {**data, "digest": engine.paper_digest(data)}
    validate(proof, watch, header, available_by=now)
    path = directory / f"paper-rank-first-forward-calendar-{day}.json"
    engine.retain_immutable_paper_record(path, proof, engine.read_paper_forward_receipt)
