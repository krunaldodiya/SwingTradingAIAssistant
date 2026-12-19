import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import delivery_gap_calendar as gap
import delivery_session_ledger as ledger
import delivery_session_plan as planner
import pytest


def evidence():
    return json.loads(
        Path(__file__)
        .with_name("delivery_weekend_preview_2026-12-18.json")
        .read_bytes()
    )["dates"]


def test_multi_day_capture(tmp_path, monkeypatch):
    day = date(2026, 12, 18)
    data = evidence()
    now = datetime(2026, 12, 18, 18, 10, tzinfo=UTC)
    watch = {
        "status": "WATCHLIST_ONLY",
        "session": str(day),
        "digest": "d" * 64,
        "next_session": None,
    }
    header = {
        "receipt_digest": "e" * 64,
        "decision": watch,
        "recorded_at": (now - timedelta(hours=1)).isoformat(),
    }

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now

    monkeypatch.setattr(gap.engine, "datetime", Clock)
    monkeypatch.setattr(
        gap.engine,
        "_paper_forward_date",
        lambda root, day, target: data[(target - day).days - 1],
    )
    tmp_path.chmod(0o700)
    gap.capture(tmp_path, tmp_path, day, watch, header)
    binding = planner.forward_binding(tmp_path, day, watch, header, now)
    assert binding["target"] == "2026-12-21"
    with pytest.raises(ValueError):
        planner.forward_binding(
            tmp_path, day, watch, header, now - timedelta(seconds=1)
        )
    path = planner.forward_path(tmp_path, day)
    original = gap.engine.read_paper_forward_receipt(path)
    with pytest.raises(ValueError):
        gap.engine.validate_paper_forward_receipt(
            original, watch, header, available_by=now
        )
    for field, value in [
        ("status", "SCHEDULED_TRADING"),
        ("status", "UNKNOWN"),
        ("as_of", now.isoformat()),
        ("adjacent_calendar_date", "2026-12-21"),
    ]:
        items = evidence()
        items[1][field] = value
        body = {k: v for k, v in original.items() if k != "digest"}
        body["dates"] = items
        with pytest.raises(ValueError):
            gap.validate(
                {**body, "digest": gap.engine.paper_digest(body)},
                watch,
                header,
                available_by=now,
            )


def test_holiday_requires_explicit_closure(monkeypatch):
    day = date(2026, 12, 24)
    assert gap.dates(day) == [date(2026, 12, d) for d in (25, 26, 27, 28)]
    assert gap.dates(date(2026, 12, 31)) == []
    monkeypatch.setattr(
        gap.engine,
        "paper_followup_calendar",
        lambda root, schedule, target, cutoff: {
            "state": "TRADING" if target.day == 26 else "CLOSED"
        },
    )
    with pytest.raises(ValueError, match="intervening"):
        gap.check_calendar(None, (), day, None)


@pytest.mark.parametrize("holiday", ["PUBLISHED_CLOSURE", "UNKNOWN"])
def test_december_long_weekend(tmp_path, monkeypatch, holiday):
    day = date(2026, 12, 24)
    grid = gap.dates(day)
    now = datetime(2026, 12, 24, 12, tzinfo=UTC)
    watch = {
        "status": "WATCHLIST_ONLY",
        "session": str(day),
        "digest": "e" * 64,
        "next_session": None,
    }
    header = {
        "receipt_digest": "b" * 64,
        "decision": watch,
        "recorded_at": (now - timedelta(minutes=1)).isoformat(),
    }

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return now

    monkeypatch.setattr(gap.engine, "datetime", Clock)
    monkeypatch.setattr(gap.engine, "verified_paper_schedules", lambda *_: ())
    monkeypatch.setattr(
        gap.engine,
        "paper_daily_source",
        lambda *a, **kw: (None, watch, header, None, None),
    )

    def source(root, decision, target):
        row = evidence()[0 if target == grid[0] else -1 if target == grid[-1] else 1]
        row.update(
            decision_session=str(day),
            adjacent_calendar_date=str(target),
            as_of=now.isoformat(),
        )
        if target == grid[0]:
            row["status"] = holiday
        if target == grid[-1]:
            row.update(
                scheduled_open=gap.cal._regular_opening(target)[0].isoformat(),
                target_normal_t1_settlement_number=2026244,
            )
        for item in row["sources"]:
            item["observed_at"] = now.isoformat()
        row["sources"][2]["url"] = gap.cal.upstox_market_timings_url_v1(target)
        return row

    monkeypatch.setattr(gap.engine, "_paper_forward_date", source)
    ledger._capture_schedule(tmp_path, tmp_path, day, now)
    if holiday == "UNKNOWN":
        assert not planner.forward_path(tmp_path, day).exists()
        return
    binding = planner.forward_binding(tmp_path, day, watch, header, now)
    assert binding["target"] == str(grid[-1])
    close = {
        "forward": binding,
        "recorded_at": now.isoformat(),
        "case": {"following": str(grid[-1])},
    }
    opening = gap.cal._regular_opening(grid[-1])[0]

    def no_adjacent(*_a, **_kw):
        raise gap.engine.AdjacentSessionUnavailable("unavailable")

    monkeypatch.setattr(gap.engine, "paper_calendar_pair", no_adjacent)
    assert planner.closing_session(tmp_path, tmp_path, day, (), watch, header, now) == (
        grid[-1],
        binding,
    )
    planner.check_open(binding, close, opening)
    with pytest.raises(ValueError, match="opening"):
        planner.check_open(binding, close, opening + timedelta(minutes=1))
