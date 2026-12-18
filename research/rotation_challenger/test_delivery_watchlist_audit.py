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
