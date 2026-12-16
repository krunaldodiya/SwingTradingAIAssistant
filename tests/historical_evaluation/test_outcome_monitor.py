from datetime import date, timedelta
from types import SimpleNamespace

from swing_trading_ai_assistant.historical_evaluation import (
    outcome_monitor,
    strategy_report,
)


def test_monitor_appends_pending_and_missing_evidence_without_fabrication(
    tmp_path, monkeypatch
):
    day = date(2026, 1, 1)
    sessions = tuple(day + timedelta(days=i) for i in range(1, 6))
    row = {"session": str(day), "research_watch": ["ABC"]}
    row["digest"] = strategy_report.seal(row)
    strategy_report.retain_research_decision(tmp_path, row)
    path = next((tmp_path / "strategy-research-decisions").glob("*.json"))
    import json

    value = json.loads(path.read_text())
    value["observed_at"] = "2026-01-01T12:00:00+00:00"
    path.write_text(json.dumps(value))
    monkeypatch.setattr(
        outcome_monitor.grade,
        "_read_calendar",
        lambda _: SimpleNamespace(
            sessions={
                sessions[4]: __import__("datetime").datetime.fromisoformat(
                    "2026-01-06T10:00:00+00:00"
                )
            }
        ),
    )
    monkeypatch.setattr(
        outcome_monitor,
        "_official_open",
        lambda *_: __import__("datetime").datetime.fromisoformat(
            "2026-01-02T03:45:00+00:00"
        ),
    )
    monkeypatch.setattr(outcome_monitor.grade, "_window_sessions", lambda *_: sessions)
    monkeypatch.setattr(
        outcome_monitor.outcome_evidence_adapter,
        "inspect_prices",
        lambda *_, **__: {
            "ABC": {
                "state": "PRICE_EVIDENCE_PRESENT_IDENTITY_AND_ACTION_COVERAGE_UNVERIFIED"
            }
        },
    )
    assert outcome_monitor.update(tmp_path, tmp_path, sessions[0]) == 1
    assert outcome_monitor.update(tmp_path, tmp_path, sessions[0]) == 0
    assert outcome_monitor.update(tmp_path, tmp_path, sessions[4]) == 1
    records = [
        json.loads(p.read_text())["record"]
        for p in (tmp_path / "strategy-research-outcomes").glob("*.json")
    ]
    assert {r["state"] for r in records} == {
        "PENDING_FIVE_SESSIONS",
        "UNAVAILABLE_PER_SYMBOL_EVIDENCE",
    }
    assert all(r["outcomes"] is None for r in records)


def test_official_open_uses_digest_and_rejects_conflict(tmp_path):
    import hashlib
    import json
    from datetime import datetime

    import pytest

    day = date(2026, 1, 2)
    store = tmp_path / "calendar-schedules" / "sha256"
    store.mkdir(parents=True)

    def add(open_time):
        raw = json.dumps(
            {"sessions": [{"trade_date": str(day), "open_at": open_time}]}
        ).encode()
        digest = hashlib.sha256(raw).hexdigest()
        (store / f"{digest}.json").write_bytes(raw)
        return SimpleNamespace(covered_from=day, covered_to=day, digest=digest)

    a = add("2026-01-02T04:30:00Z")
    calendar = SimpleNamespace(coverage=(a,))
    assert outcome_monitor._official_open(
        tmp_path, calendar, day
    ) == datetime.fromisoformat("2026-01-02T04:30:00+00:00")
    b = add("2026-01-02T03:45:00Z")
    with pytest.raises(ValueError, match="conflicting"):
        outcome_monitor._official_open(tmp_path, SimpleNamespace(coverage=(a, b)), day)
    (store / f"{a.digest}.json").write_text("{}")
    with pytest.raises(ValueError, match="digest"):
        outcome_monitor._official_open(tmp_path, calendar, day)


def test_evening_capture_to_mature_availability_and_correction_on_copy(
    tmp_path, monkeypatch
):
    import json
    from datetime import UTC, datetime
    from decimal import Decimal

    from swing_trading_ai_assistant.historical_evaluation import (
        outcome_evidence_adapter,
    )

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 1, 1, 12, tzinfo=UTC)

    monkeypatch.setattr(strategy_report, "datetime", Clock)
    day = date(2026, 1, 1)
    sessions = tuple(day + timedelta(days=i) for i in range(1, 6))
    close = datetime(2026, 1, 6, 10, tzinfo=UTC)
    snapshot = {"session": str(day), "research_watch": ["ABC"]}
    snapshot["digest"] = strategy_report.seal(snapshot)
    strategy_report.retain(tmp_path, day, snapshot)
    monkeypatch.setattr(
        outcome_monitor.grade,
        "_read_calendar",
        lambda _: SimpleNamespace(sessions={sessions[-1]: close}),
    )
    monkeypatch.setattr(outcome_monitor.grade, "_window_sessions", lambda *_: sessions)
    monkeypatch.setattr(
        outcome_monitor,
        "_official_open",
        lambda *_: datetime(2026, 1, 2, 3, 45, tzinfo=UTC),
    )
    identity = ["a" * 64]
    monkeypatch.setattr(
        outcome_evidence_adapter.grade,
        "_read_revision_bars",
        lambda *a, **k: {"ABC": SimpleNamespace(identity=identity[0])},
    )
    bars = [
        SimpleNamespace(session=d, open=Decimal("100"), close=Decimal("103"))
        for d in sessions
    ]
    member = SimpleNamespace(
        member=SimpleNamespace(symbol="ABC", isin="INE000A01000"),
        history=SimpleNamespace(rows=bars),
    )
    monkeypatch.setattr(
        outcome_evidence_adapter,
        "read_bharatstock_capture_revision_v2",
        lambda *a, **k: SimpleNamespace(
            members=[member], observed_at=close + timedelta(hours=1)
        ),
    )
    assert outcome_monitor.update(tmp_path, tmp_path, sessions[-1]) == 1
    identity[0] = "b" * 64
    assert outcome_monitor.update(tmp_path, tmp_path, sessions[-1]) == 1
    records = [
        json.loads(p.read_text())["record"]
        for p in (tmp_path / "strategy-research-outcomes").glob("*.json")
    ]
    assert len(records) == 2
    assert all(
        r["state"] == "UNAVAILABLE_PER_SYMBOL_EVIDENCE" and r["outcomes"] is None
        for r in records
    )
    assert {r["price_revisions"]["ABC"]["revision_sha256"] for r in records} == {
        "a" * 64,
        "b" * 64,
    }


def test_mature_symbol_checks_decision_identity_and_action_snapshot(
    tmp_path, monkeypatch
):
    import json
    from datetime import UTC, datetime

    day = date(2026, 1, 1)
    sessions = tuple(day + timedelta(days=i) for i in range(1, 6))
    snapshot = {
        "session": str(day),
        "research_watch": ["ABC"],
        "identity_evidence": {
            "status": "VERIFIED_SAME_SESSION_SOURCE",
            "symbols": {"ABC": "INE002A01018"},
        },
    }
    snapshot["digest"] = strategy_report.seal(snapshot)
    strategy_report.retain_research_decision(tmp_path, snapshot)
    path = next((tmp_path / "strategy-research-decisions").glob("*.json"))
    retained = json.loads(path.read_text())
    retained["observed_at"] = "2026-01-01T12:00:00+00:00"
    path.write_text(json.dumps(retained))
    close = datetime(2026, 1, 6, 10, tzinfo=UTC)
    monkeypatch.setattr(
        outcome_monitor.grade,
        "_read_calendar",
        lambda _: SimpleNamespace(sessions={sessions[-1]: close}),
    )
    monkeypatch.setattr(outcome_monitor.grade, "_window_sessions", lambda *_: sessions)
    monkeypatch.setattr(
        outcome_monitor,
        "_official_open",
        lambda *_: datetime(2026, 1, 2, 3, 45, tzinfo=UTC),
    )
    monkeypatch.setattr(
        outcome_monitor.outcome_evidence_adapter,
        "inspect_prices",
        lambda *a, **k: {
            "ABC": {
                "state": "PRICE_EVIDENCE_PRESENT_IDENTITY_AND_ACTION_COVERAGE_UNVERIFIED",
                "isin": "INE002A01018",
            }
        },
    )
    monkeypatch.setattr(
        outcome_monitor.bounded_actions,
        "capture",
        lambda *a, **k: {
            "rows": [],
            "identity": "c" * 64,
            "manifest": {"completeness": "UNVERIFIED"},
        },
    )
    monkeypatch.setattr(
        outcome_monitor.outcome_evidence_adapter,
        "inspect_actions",
        lambda *a, **k: {
            "state": "UNAVAILABLE_ACTION_COVERAGE_NOT_PROVEN",
            "snapshot_sha256": "a" * 64,
        },
    )
    assert outcome_monitor.update(tmp_path, tmp_path, sessions[-1]) == 1
    record = json.loads(
        next((tmp_path / "strategy-research-outcomes").glob("*.json")).read_text()
    )["record"]
    assert (
        record["symbol_evidence"]["ABC"]["state"]
        == "UNAVAILABLE_ACTION_COVERAGE_NOT_PROVEN"
    )
    assert record["outcomes"] is None


def test_bounded_action_correction_is_preserved_without_assuming_coverage(
    tmp_path, monkeypatch
):
    import json
    from datetime import UTC, datetime

    day = date(2026, 1, 1)
    sessions = tuple(day + timedelta(days=i) for i in range(1, 6))
    close = datetime(2026, 1, 6, 10, tzinfo=UTC)
    decision = {
        "session": str(day),
        "research_watch": ["ABC"],
        "identity_evidence": {
            "status": "VERIFIED_SAME_SESSION_SOURCE",
            "symbols": {"ABC": "INE002A01018"},
        },
    }
    decision["digest"] = strategy_report.seal(decision)
    strategy_report.retain_research_decision(tmp_path, decision)
    path = next((tmp_path / "strategy-research-decisions").glob("*.json"))
    retained = json.loads(path.read_text())
    retained["observed_at"] = "2026-01-01T12:00:00+00:00"
    path.write_text(json.dumps(retained))
    monkeypatch.setattr(
        outcome_monitor.grade,
        "_read_calendar",
        lambda _: SimpleNamespace(sessions={sessions[-1]: close}),
    )
    monkeypatch.setattr(outcome_monitor.grade, "_window_sessions", lambda *_: sessions)
    monkeypatch.setattr(
        outcome_monitor,
        "_official_open",
        lambda *_: datetime(2026, 1, 2, 3, 45, tzinfo=UTC),
    )
    monkeypatch.setattr(
        outcome_monitor.outcome_evidence_adapter,
        "inspect_prices",
        lambda *a, **k: {
            "ABC": {
                "state": "PRICE_EVIDENCE_PRESENT_IDENTITY_AND_ACTION_COVERAGE_UNVERIFIED",
                "isin": "INE002A01018",
            }
        },
    )
    monkeypatch.setattr(
        outcome_monitor.outcome_evidence_adapter,
        "inspect_actions",
        lambda *a, **k: {"state": "UNAVAILABLE_ACTION_COVERAGE_NOT_PROVEN"},
    )
    rows = []
    monkeypatch.setattr(
        outcome_monitor.bounded_actions,
        "capture",
        lambda *a, **k: {
            "rows": rows.copy(),
            "identity": str(len(rows)) * 64,
            "manifest": {"completeness": "UNVERIFIED"},
        },
    )
    assert outcome_monitor.update(tmp_path, tmp_path, sessions[-1]) == 1
    rows.append({"symbol": "ABC", "isin": "INE002A01018", "exDate": "05-Jan-2026"})
    assert outcome_monitor.update(tmp_path, tmp_path, sessions[-1]) == 1
    records = [
        json.loads(p.read_text())["record"]
        for p in (tmp_path / "strategy-research-outcomes").glob("*.json")
    ]
    assert {r["symbol_evidence"]["ABC"]["state"] for r in records} == {
        "UNAVAILABLE_ACTION_COVERAGE_NOT_PROVEN",
        "UNAVAILABLE_ACTION_IN_WINDOW",
    }
    assert all(r["outcomes"] is None for r in records)


def test_bounded_action_requests_per_evening(tmp_path, monkeypatch):
    import json
    from datetime import UTC, datetime

    dates = [date(2026, 1, day) for day in range(1, 18)]
    closes = {
        d: datetime.combine(d, datetime.min.time(), tzinfo=UTC) + timedelta(hours=10)
        for d in dates
    }
    monkeypatch.setattr(
        outcome_monitor.grade,
        "_read_calendar",
        lambda _: SimpleNamespace(sessions=closes),
    )
    monkeypatch.setattr(
        outcome_monitor.grade,
        "_window_sessions",
        lambda _, d: tuple(d + timedelta(days=i) for i in range(1, 6)),
    )
    monkeypatch.setattr(
        outcome_monitor,
        "_official_open",
        lambda _, __, d: (
            datetime.combine(d, datetime.min.time(), tzinfo=UTC) + timedelta(hours=3)
        ),
    )
    monkeypatch.setattr(
        outcome_monitor.outcome_evidence_adapter,
        "inspect_prices",
        lambda *a, **k: {
            "ABC": {
                "state": "PRICE_EVIDENCE_PRESENT_IDENTITY_AND_ACTION_COVERAGE_UNVERIFIED",
                "isin": "INE002A01018",
            }
        },
    )
    monkeypatch.setattr(
        outcome_monitor.outcome_evidence_adapter,
        "inspect_actions",
        lambda *a, **k: {"state": "UNAVAILABLE_ACTION_COVERAGE_NOT_PROVEN"},
    )
    calls = []

    def capture(*args):
        calls.append(args)
        return {
            "rows": [],
            "identity": "c" * 64,
            "manifest": {"completeness": "UNVERIFIED"},
        }

    monkeypatch.setattr(outcome_monitor.bounded_actions, "capture", capture)
    for day in dates[:5]:
        snap = {
            "session": str(day),
            "research_watch": ["ABC"],
            "identity_evidence": {
                "status": "VERIFIED_SAME_SESSION_SOURCE",
                "symbols": {"ABC": "INE002A01018"},
            },
        }
        snap["digest"] = strategy_report.seal(snap)
        strategy_report.retain_research_decision(tmp_path, snap)
        path = tmp_path / "strategy-research-decisions" / f"{snap['digest']}.json"
        record = json.loads(path.read_text())
        record["observed_at"] = datetime.combine(
            day, datetime.min.time(), tzinfo=UTC
        ).isoformat()
        path.write_text(json.dumps(record))
    assert outcome_monitor.update(tmp_path, tmp_path, dates[-1]) == 5
    assert len(calls) == 3
