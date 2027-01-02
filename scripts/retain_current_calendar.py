#!/usr/bin/env python3
"""Acquire and retain the current official NSE schedule before capture.

The adjusted-capture planner needs an exact session list through the capture
stamp. The scan also acquires this calendar, but it runs after capture; without
this preflight a fresh day would deadlock because yesterday's schedule ends
yesterday. The preflight uses the same bounded official sources and retains the
schedule through the admitted evidence store before any provider capture.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from swing_trading_ai_assistant.market_data.current_evidence_acquisition import (
    BoundedOfficialHttpSessionV1,
    acquire_current_calendar_evidence_v1,
)
from swing_trading_ai_assistant.market_data.schedule_evidence import (
    ExpectedSessionSchedule,
    ScheduleEvidenceStore,
    ScheduleOutcome,
)
from swing_trading_ai_assistant.market_data.storage_root_lease import (
    StorageRootLease,
)

_IST = ZoneInfo("Asia/Kolkata")
_MAX_COVERAGE_DAYS = 40


def preopen_ready(
    schedule: ExpectedSessionSchedule, day: date, observed: datetime
) -> bool:
    """Accept exactly one timely session or one explicit closure for this IST day."""
    if (
        schedule.covered_to != day
        or observed.astimezone(_IST).date() != day
        or schedule.as_of > observed
        or schedule.as_of.astimezone(_IST).date() != day
    ):
        return False
    sessions = [s for s in schedule.sessions if s.trade_date == day]
    closures = [c for c in schedule.closures if c.trade_date == day]
    return len(sessions) + len(closures) == 1 and (
        not sessions or observed < sessions[0].open_at
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="retain-current-calendar")
    parser.add_argument("--storage-root", type=Path, required=True)
    parser.add_argument("--coverage-days", type=int, default=40)
    parser.add_argument(
        "--preopen-only",
        action="store_true",
        help="Require current IST evidence before the actual opening or an explicit closure",
    )
    args = parser.parse_args(argv)
    root = args.storage_root
    if not root.is_absolute() or not 1 <= args.coverage_days <= _MAX_COVERAGE_DAYS:
        sys.stderr.write("calendar_invalid: invalid coverage request\n")
        return 2

    now = datetime.now(UTC)
    coverage_to = now.astimezone(_IST).date()
    coverage_from = coverage_to - timedelta(days=args.coverage_days - 1)
    # The adapter stamps each response and the final schedule from the live
    # clock. Its cutoff bounds acquisition and determines the coverage date.
    midnight = datetime.combine(
        coverage_to + timedelta(days=1), datetime.min.time(), tzinfo=_IST
    ).astimezone(UTC)
    deadline = min(now + timedelta(minutes=5), midnight - timedelta(microseconds=1))
    try:
        calendar = acquire_current_calendar_evidence_v1(
            transport=BoundedOfficialHttpSessionV1(),
            clock=lambda: datetime.now(UTC),
            coverage_from=coverage_from,
            as_of=deadline,
            storage_root=root,
        )
    except Exception:  # noqa: BLE001 - sanitized acquisition boundary
        sys.stderr.write("calendar_unavailable: official schedule unavailable\n")
        return 3

    if args.preopen_only and not preopen_ready(
        calendar.schedule, coverage_to, datetime.now(UTC)
    ):
        sys.stderr.write("calendar_unavailable: no timely pre-open classification\n")
        return 3

    result = StorageRootLease.try_acquire(root)
    if result.lease is None:
        sys.stderr.write("calendar_unavailable: storage root lease unavailable\n")
        return 3
    with result.lease as lease:
        retained = ScheduleEvidenceStore(root, lease).retain(calendar.schedule)
    if retained.outcome is ScheduleOutcome.FAILED or retained.schedule is None:
        sys.stderr.write(
            f"calendar_unavailable: schedule not retained: {retained.failure_code.value}\n"
        )
        return 3

    if args.preopen_only and not preopen_ready(
        retained.schedule, coverage_to, datetime.now(UTC)
    ):
        sys.stderr.write("calendar_unavailable: retention missed pre-open cutoff\n")
        return 3

    print(
        json.dumps(
            {
                "coverage_from": retained.schedule.covered_from.isoformat(),
                "coverage_to": retained.schedule.covered_to.isoformat(),
                "digest": retained.digest,
                "schedule_source": retained.schedule.source,
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
