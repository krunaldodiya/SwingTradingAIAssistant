"""Provisional Friday-to-Monday evidence only. Never issues a trading calendar."""

import json
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import portfolio_research as research


def preview(root, day):
    if day.weekday() != 4 or day not in research._DECEMBER_CM_TRADE_NUMBERS:
        raise ValueError("requires a covered trading Friday")
    checks = []
    for offset in range(1, 4):
        target = day + timedelta(days=offset)
        row = research._paper_forward_date(root, day, target)
        if row["adjacent_calendar_date"] != str(target) or row[
            "decision_session"
        ] != str(day):
            raise ValueError("different date")
        if checks and [s["sha256"] for s in row["sources"][:2]] != [
            s["sha256"] for s in checks[0]["sources"][:2]
        ]:
            raise ValueError("release changed during preview")
        checks.append(row)
        if offset < 3 and row["status"] not in {
            "NO_PUBLISHED_WEEKEND_HOURS",
            "PUBLISHED_CLOSURE",
        }:
            break
    possible = len(checks) == 3 and checks[-1]["status"] == "SCHEDULED_TRADING"
    return {
        "status": "PROVISIONAL_ONLY" if possible else "UNRESOLVED",
        "possible_open": checks[-1]["scheduled_open"] if possible else None,
        "dates": checks,
        "confirmed": False,
        "entry_authorized": False,
    }


if __name__ == "__main__":
    print(
        json.dumps(
            preview(
                Path.home() / "SwingTradingAIAssistantData",
                datetime.now(ZoneInfo("Asia/Kolkata")).date(),
            ),
            indent=2,
        )
    )
