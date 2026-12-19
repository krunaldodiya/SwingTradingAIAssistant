from datetime import date, timedelta
from types import SimpleNamespace

import delivery_daily_parity as parity
import pytest


def fixture(trending):
    r = parity.engine
    w = r.study.w
    days = tuple(date(2025, 1, 1) + timedelta(days=i) for i in range(241))
    members = {f"ID{i}": (f"S{i}", "A" if i < 4 else "B") for i in range(6)}
    bars = {}
    for n, (symbol, _) in enumerate(members.values()):
        rate = 0.1 + 0.03 * n if trending else -0.1
        bars[symbol] = [
            w.DailyBar(day, v, v + 4, v - 4, v, 5_000_000)
            for i, day in enumerate(days)
            for v in [150 + i * rate]
        ]
    bars["S5"] = bars["S5"][-60:]
    raw = {s: w.prepare_symbol_series(rows[-1:]) for s, rows in bars.items()}
    day = days[-1]
    shortlist, coverage = r.paper_watch_selection(
        day, members, raw, bars, days, include_ranked_pool=True
    )
    warmup = {
        "warmup_sessions": list(map(str, days)),
        "roster_sha256": "r",
        "status_counts": {"aligned": 5, "short": 1},
    }
    pool = coverage.pop("ranked_pool")
    watch = {
        "session": str(day),
        "ranked_pool": pool,
        "shortlist": shortlist,
        "policy_exposure": {"target_pct": 100 if trending else 50},
        "sources": {
            "warmup_status_counts": warmup["status_counts"],
            "member_source_sha256": "r",
            "bhavcopy_sha256": "q",
            **coverage,
        },
    }
    return day, watch, members, raw, bars, warmup, SimpleNamespace(sha256="q")


@pytest.mark.parametrize("trending", [True, False])
def test_daily_rank_parity_including_empty(trending):
    args = fixture(trending)
    result = parity.compare(*args)
    assert result["supported"] == 6 and result["aligned"] == 5
    assert result["pool_size"] == (5 if trending else 0)
    assert result["shortlist_size"] == (3 if trending else 0)
    args[1]["policy_exposure"]["target_pct"] = 75
    with pytest.raises(ValueError, match="target mismatch"):
        parity.compare(*args)


def test_change_outside_shortlist_or_prior_adjustment_rejected():
    args = fixture(True)
    watch = args[1]
    spare = next(
        v for v in watch["ranked_pool"] if v["symbol"] not in watch["shortlist"]
    )
    original = spare["score"]
    spare["score"] += 0.001
    with pytest.raises(ValueError, match="selection differs"):
        parity.compare(*args)
    spare["score"] = original
    watch["sources"]["adjusted_bar_series_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="selection differs"):
        parity.compare(*args)


def test_calendar_conflicts_remain_distinct_from_unknown():
    days = [date(2026, 11, d) for d in range(6, 10)]
    calendar = [(1, "d", days[1], days[3], {days[1], days[3]})]
    result = parity.calendar_coverage(
        [days[0], days[2], days[3]],
        calendar,
        {"a": [SimpleNamespace(session=days[2])]},
        {"a"},
    )
    assert result == {
        "price_sessions": {"UNKNOWN": 1, "CLOSED": 1, "TRADING": 1},
        "closed_with_prices": [{"date": "2026-11-08", "observed": 1, "ranked": 1}],
        "trading_without_prices": ["2026-11-07"],
    }


def test_historical_audit_uses_retained_scan_and_filters_later_bars(
    tmp_path, monkeypatch
):
    day, watch, members, raw, bars, warmup, archive = fixture(True)
    r = parity.engine
    warmup["retained_schedule_admission"] = "MATCHED"
    bars["S0"].append(
        r.study.w.DailyBar(day + timedelta(days=1), 1.0, 1.0, 1.0, 1.0, 1)
    )
    monkeypatch.setattr(
        parity.handoff, "audit", lambda *_: {"watchlist_receipt_digest": "x"}
    )
    monkeypatch.setattr(r, "read_paper_replay", lambda *_: watch)
    monkeypatch.setattr(
        r,
        "paper_record_envelope",
        lambda *_: {
            "decision": watch,
            "receipt_digest": "x",
            "recorded_at": f"{day}T17:00:00+05:30",
        },
    )
    monkeypatch.setattr(r, "verified_paper_schedules", lambda *_: ())
    monkeypatch.setattr(parity, "calendar_coverage", lambda *_: {})

    def load(root, d, retained=False, replay_calendar=None):
        assert replay_calendar is None
        assert retained and root == tmp_path and d == day
        return members, raw, bars, warmup, archive

    monkeypatch.setattr(r, "_load_watch_inputs", load)
    assert parity.audit(tmp_path, day)["status"] == "EVENING_RANK_PARITY_ONLY"
    assert bars["S0"][-1].session > day


def test_legacy_pair_uses_retained_snapshot_and_rejects_drift(tmp_path, monkeypatch):
    day = date(2026, 12, 17)
    engine = parity.engine
    saved = {
        "session": str(day),
        "profile": engine.PAPER_PROFILE,
        "status": "WATCHLIST_ONLY",
        "digest": "id",
    }
    calls = []

    def load(root, session, retained=False, replay_calendar=None):
        assert replay_calendar is None
        assert retained and root == tmp_path and session == day
        calls.append(session)
        return {}, {}, {}, {}, None

    def compare(session, record, inputs):
        assert record == saved and session == day and inputs == ({}, {}, {}, {}, None)
        return {"ranked_pool_sha256": "pool", "paper_shortlist": ["A"]}

    def reconstruct(root, session):
        assert engine.paper_watch_inputs(root, session) == ({}, {}, {}, {}, None)
        return diagnostic

    diagnostic = {
        "pool_digest": "pool",
        "source_digest": "id",
        "ranked": 2,
        "shortlisted": 1,
        "pool_sealed": False,
    }
    monkeypatch.setattr(engine, "read_paper_replay", lambda _: saved)
    monkeypatch.setattr(engine, "_load_watch_inputs", load)
    monkeypatch.setattr(engine, "compare_retained_decision", compare)
    monkeypatch.setattr(parity.preview, "reconstruct", reconstruct)
    assert not parity.legacy(tmp_path, day)["original_pool_saved"]
    assert calls == [day]
    assert engine.paper_parity_audit(tmp_path, day)["paper_shortlist"] == ["A"]
    saved["profile"] = engine.PAPER_RISK_PROFILE
    assert engine.paper_parity_audit(tmp_path, day)["paper_shortlist"] == ["A"]
    with pytest.raises(ValueError, match="legacy watchlist"):
        parity.legacy(tmp_path, day)
    saved["profile"] = engine.PAPER_PROFILE
    diagnostic["pool_digest"] = "other"
    with pytest.raises(ValueError, match="drift"):
        parity.legacy(tmp_path, day)
    saved["session"] = "2026-12-16"
    with pytest.raises(ValueError, match="different historical"):
        engine.paper_parity_audit(tmp_path, day)
    with pytest.raises(ValueError, match="legacy watchlist"):
        parity.legacy(tmp_path, day)
