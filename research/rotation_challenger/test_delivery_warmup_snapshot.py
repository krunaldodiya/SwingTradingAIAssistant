"""Price inputs must stay inside one verified watchlist read."""

import json
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import portfolio_research as engine
import pytest

from swing_trading_ai_assistant.historical_evaluation import fresh_universe
from swing_trading_ai_assistant.market_data import stock_eligibility_v3 as eligibility


@pytest.fixture
def snapshot(tmp_path, monkeypatch):
    day = date(2026, 12, 18)
    days = [day - timedelta(days=i) for i in reversed(range(301))]
    digest = "a" * 64
    archive = SimpleNamespace(sha256=digest, rows=[], invalid_keys=set())
    fx = SimpleNamespace(day=day, root=tmp_path, archive=archive, calls=[], days=days)
    metadata = {"archive_digests": dict.fromkeys(map(str, days), digest)}
    (tmp_path / "universe_sources.json").write_text(json.dumps(metadata))
    monkeypatch.setattr(engine.study, "HERE", tmp_path)
    monkeypatch.setattr(
        engine,
        "paper_member_evidence",
        lambda *_: ({"id": ("A", "group")}, "d" * 64, None),
    )
    monkeypatch.setattr(
        fresh_universe,
        "read_nifty500",
        lambda *_a, **_kw: (
            {"A": ("id", "EQ", "group")},
            {"same_session_record_sha256": "d" * 64},
            None,
        ),
    )
    monkeypatch.setattr(fresh_universe, "is_supported_eq", lambda *_: True)
    monkeypatch.setattr(
        engine,
        "archived_prices",
        lambda *_a, **_kw: (
            {"id": dict.fromkeys(days)},
            dict.fromkeys(days, digest),
            {},
        ),
    )
    monkeypatch.setattr(
        engine,
        "NseBhavcopyProvider",
        lambda **_: SimpleNamespace(_read_cached_session=lambda _: archive),
    )

    def read(root, names, *, provider, expected_isins):
        assert root == tmp_path and names == {"A"} and provider == "nse-bhavcopy"
        assert expected_isins == {"A": "id"}
        bars = {"A": [SimpleNamespace(session=d) for d in fx.days]}
        fx.calls.append(bars)
        return bars

    monkeypatch.setattr(engine.study.w, "load_provider_daily_bars", read)
    return fx


@pytest.mark.parametrize("retained", [True, False])
def test_reuse_only_within_one_call(snapshot, retained):
    fx = snapshot
    for n in (1, 2):
        _, _, bars, warmup, _ = engine._load_watch_inputs(fx.root, fx.day, retained)
        assert len(fx.calls) == n and bars is fx.calls[-1]
        assert warmup["status_counts"] == {"aligned": 1}
    assert fx.calls[0] is not fx.calls[1]
    assert engine.paper_warmup_audit(fx.root, fx.day) == warmup
    fx.days = fx.days[:-1]
    with pytest.raises(ValueError, match="raw-backed"):
        engine._load_watch_inputs(fx.root, fx.day, retained)


def test_substitution_and_duplicate_identity(snapshot):
    fx = snapshot
    fx.archive.sha256 = "e" * 64
    with pytest.raises(ValueError, match="archive changed"):
        engine._load_watch_inputs(fx.root, fx.day, True)
    with pytest.raises(ValueError, match="ambiguous"):
        engine._member_warmup(fx.root, fx.day, {"id": "A", "other": "A"}, "d" * 64)


def test_historical_price_checks_stay_on_supplied_calendar(snapshot, monkeypatch):
    fx = snapshot
    fx.archive.rows.append(
        SimpleNamespace(
            isin="id",
            symbol="A",
            series="EQ",
            open=1,
            high=1,
            low=1,
            close=1,
            volume=100,
        )
    )
    metadata = fx.root / "universe_sources.json"
    raw = json.loads(metadata.read_text())
    del raw["archive_digests"][str(fx.day)]
    metadata.write_text(json.dumps(raw))

    def forbidden(*args):
        pytest.fail("unexpected calendar read")

    monkeypatch.setattr(eligibility, "_retained_schedules", forbidden)
    monkeypatch.setattr(eligibility, "nse_expected_sessions", forbidden)
    monkeypatch.setattr(engine, "verified_paper_schedules", forbidden)
    stamp = datetime(2026, 12, 18, 12, tzinfo=UTC)
    row = stamp, "a" * 64, fx.days[0], fx.day, frozenset(fx.days)
    with engine.replay_closing_inputs(fx.root, fx.day, (row,)) as inputs:
        assert inputs[3]["retained_schedule_admission"] == "MATCHED"
    with (
        pytest.raises(ValueError, match="calendar coverage unavailable"),
        engine.replay_closing_inputs(fx.root, fx.day, ()),
    ):
        pytest.fail("missing schedule accepted")
