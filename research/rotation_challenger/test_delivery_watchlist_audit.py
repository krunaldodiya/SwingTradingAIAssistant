import json
import os
from datetime import timedelta
from types import SimpleNamespace

import delivery_watchlist_audit as audit
import pytest
from test_practical_gates import (  # noqa: F401
    default_ranked_weekend,
    forward_handoff,
    native_daily_paper,
)


def write(path, row, when):
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(row))
    os.utime(path, (when.timestamp(), when.timestamp()))


@pytest.mark.parametrize("empty", [False, True])
def test_pair_reproduces_without_rescanning(default_ranked_weekend, monkeypatch, empty):  # noqa: F811
    fx = default_ranked_weekend
    case = fx.case
    root = case.root
    r = audit.engine
    if empty:
        monkeypatch.setattr(
            r,
            "paper_watch_selection",
            lambda *a, **kw: ([], {"breadth_pct": 55, "ranked_pool": []}),
        )
    evening = r.paper_daily_ranked_evening(root, fx.friday)
    first = root / "daily-scan" / f"rank-first-evening-{fx.friday}.json"
    close = case.clock.current
    write(first, evening, close)
    assert audit.audit(root, fx.friday, now=close)["status"] == "EVENING_MATCH_ONLY"
    case.clock.current = fx.monday_open - timedelta(minutes=5)
    morning = r.paper_daily_morning(root, fx.monday, ranked_source=True)
    second = first.parent / f"rank-first-morning-{fx.monday}.json"
    write(second, morning, case.clock.current)

    def check():
        return audit.audit(root, fx.friday, fx.monday, now=fx.monday_open)

    before = first.read_bytes(), second.read_bytes()
    assert check()["status"] == "WATCHLIST_PAIR_MATCH"
    assert check()["ranked"] == (0 if empty else 2)
    pair = check()
    assert pair["reconstructed_evening_checks"] == evening["watchlist_checks"]
    assert pair["verified_morning_checks"] == morning["watchlist_checks"]
    assert before == (first.read_bytes(), second.read_bytes())
    assert fx.calls == ([] if empty else [fx.friday])
    with monkeypatch.context() as patch:
        sunday = fx.monday - timedelta(days=1)
        trade = SimpleNamespace(series="EQ", volume=1)
        patch.setattr(
            r.NseBhavcopyProvider,
            "_read_cached_session",
            lambda self, day: (
                SimpleNamespace(session=day, rows=[trade]) if day == sunday else None
            ),
        )
        with pytest.raises(ValueError, match="intervening equity session"):
            check()
        trade.volume = 0
        assert check()["status"] == "WATCHLIST_PAIR_MATCH"
        assert before == (first.read_bytes(), second.read_bytes())
    for key, val in [
        ("observed_purchases", False),
        ("watchlist_receipt_digest", "0" * 64),
        ("status", "BLOCKED"),
    ]:
        write(first, {**evening, key: val}, close)
        with pytest.raises(ValueError):
            check()
    write(first, evening, close)
    write(second, {**morning, "confirmed_paper_limits": [1]}, case.clock.current)
    with pytest.raises(ValueError, match="morning projection"):
        check()
    write(second, morning, case.clock.current)
    original = r.paper_daily_morning

    def retry(*args, **kwargs):
        read = original(*args, **kwargs)
        write(first, {"status": "BLOCKED"}, close)
        return read

    with monkeypatch.context() as guarded:
        guarded.setattr(r, "paper_daily_morning", retry)
        with pytest.raises(ValueError, match="unavailable"):
            check()
    write(first, evening, close)
    write(second, morning, fx.monday_open)
    with pytest.raises(ValueError, match="pre-open"):
        check()


def test_unsafe_projections(tmp_path):
    now = audit.datetime.now(audit.UTC)
    day = now.astimezone(audit.IST).date()
    path = tmp_path / "daily-scan" / f"rank-first-evening-{day}.json"

    def check():
        return audit.projection(tmp_path, "evening", day, now)

    with pytest.raises(ValueError):
        check()
    write(path, {}, now)
    path.write_text('{"status":"BLOCKED","status":"WATCHLIST_ONLY"}')
    os.utime(path, (now.timestamp(), now.timestamp()))
    with pytest.raises(ValueError, match="duplicate"):
        check()
    path.write_bytes(b"x" * (audit.MAX_BYTES + 1))
    with pytest.raises(ValueError, match="unsafe"):
        check()
    path.unlink()
    path.symlink_to(tmp_path / "missing")
    with pytest.raises(ValueError, match="unsafe"):
        check()


def test_public_checks_do_not_authorize_or_rerank(default_ranked_weekend, monkeypatch):  # noqa: F811
    fx = default_ranked_weekend
    root = fx.case.root
    r = audit.engine
    evening = r.paper_daily_ranked_evening(root, fx.friday)
    original = evening["watchlist_checks"]
    assert original["purchase_count"] is original["cash_reserved_inr"] is None
    assert not original["portfolio_checked"]
    assert [row["symbol"] for row in original["rows"]] == ["A", "B"]
    fx.case.clock.current = fx.monday_open - timedelta(minutes=2)

    def notice(root, symbols, following, cutoff):
        assert following == fx.monday and cutoff == fx.case.clock.current
        return {"A": "KNOWN_ACTION_ON_NEXT_SESSION", "B": "ACTION_COVERAGE_VERIFIED"}

    monkeypatch.setattr(r, "paper_daily_action_states", notice)
    morning = r.paper_daily_morning(root, fx.monday, ranked_source=True)
    checks = morning["watchlist_checks"]
    assert checks["session_checked"] == str(fx.monday)
    assert checks["purchase_count"] is None
    assert checks["rows"][0]["action_coverage"] == "KNOWN_ACTION_ON_NEXT_SESSION"
    assert checks["rows"][0]["quantity_blockers"] == [
        "KNOWN_ACTION_ON_NEXT_SESSION",
        "PORTFOLIO_NOT_ASSESSED",
    ]
    assert checks["rows"][1]["quantity_blockers"] == ["PORTFOLIO_NOT_ASSESSED"]
    for prior, row in zip(original["rows"], checks["rows"], strict=True):
        assert row == {
            **prior,
            "action_coverage": row["action_coverage"],
            "quantity_blockers": row["quantity_blockers"],
        }
        assert row["shares"] is None and row["portfolio_decision"] == "NOT_ASSESSED"
    assert fx.calls == [fx.friday]
