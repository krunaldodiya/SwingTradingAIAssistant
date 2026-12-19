"""Price inputs must stay inside one verified watchlist read."""

import json
from datetime import date, timedelta
from types import SimpleNamespace

import portfolio_research as engine
import pytest

from swing_trading_ai_assistant.historical_evaluation import fresh_universe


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
