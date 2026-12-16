import json
from datetime import date, timedelta

import pytest

from scripts.replay_shared import replay
from swing_trading_ai_assistant.historical_evaluation import shared_strategy as s
from swing_trading_ai_assistant.historical_evaluation import strategy_report as sr
from swing_trading_ai_assistant.historical_evaluation import walkforward_eval as w


def bar(i, price=100):
    return w.DailyBar(
        date(2025, 1, 1) + timedelta(days=i),
        price,
        price + 2,
        price - 2,
        price,
        4000000,
    )


def test_terminal_bar_safety_is_independent_of_next_open():
    bars = [bar(i) for i in range(120)]
    assert w._passes_common_safety(bars, 119)
    assert not w._passes_common_safety(bars, 118)


def test_portfolio_and_safety():
    sectors = dict.fromkeys("ABCDE", "one")
    assert s.select(list("ABCDE"), sectors, {"A"}, set("ACDE")) == ["C", "D"]
    assert s.select(["A"], {}, set(), {"A"}) == []
    assert s.select(["A"], sectors, set(), set()) == []


def test_gap_and_tie():
    assert s.fill_exit(70, 130, 60, 90, 120) == 70
    assert s.fill_exit(100, 130, 60, 90, 120) == 90
    assert s.fill_exit(100, 110, 95, 90, 120) is None


def test_drawdown_includes_start_and_unrealised():
    assert s.metrics([100, 75, 110], 365)["dd"] == -25


def test_reject_invalid_bar():
    with pytest.raises(ValueError):
        s.validate([bar(1), bar(1)])
    with pytest.raises(ValueError):
        s.validate([bar(1, float("nan"))])


def test_evening_replay_and_morning_with_identical_book(tmp_path, monkeypatch):
    symbols = [f"S{i:03}" for i in range(200)]
    day = bar(119).session
    base = [bar(i) for i in range(119)]
    bars = {x: [*base, bar(119, 101)] for x in symbols}
    for x in symbols[:4]:
        bars[x][-1] = w.DailyBar(day, 101, 106, 100, 105, 6000000)
    sectors = dict.fromkeys(symbols, "one")
    scan = {
        "result_identity_sha256": "a" * 64,
        "universe_type": "NIFTY_200",
        "evaluated_symbols": symbols,
        "candidates": [],
        "other_stocks": [
            {"symbol": x, "safety_status": "UNKNOWN" if x == symbols[1] else "ELIGIBLE"}
            for x in symbols
        ],
    }
    record = {"completed_session": str(day), "scan": scan}
    monkeypatch.setattr(
        sr, "read_scan_decision_evidence_completed_session_v1", lambda *_: record
    )
    monkeypatch.setattr(
        w, "resolve_evaluation_symbols", lambda *_, **kw: (set(symbols), "NIFTY_200")
    )
    monkeypatch.setattr(w, "load_provider_daily_bars", lambda *_, **kw: bars)
    monkeypatch.setattr(w, "load_sector_map", lambda *_, **kw: sectors)
    heat = {
        "schema": "portfolio-heat@v1",
        "retrieved_at": f"{day}T12:00:00Z",
        "holdings": [{"symbol": symbols[0]}],
        "summary": {"holdings": 1},
    }
    after = sr.evening(tmp_path, day, scan, None, heat, "nse-bhavcopy", "handle")
    data = {
        x: w.prepare_symbol_series([*rows, bar(120, 60)]) for x, rows in bars.items()
    }
    ranks = s.rankings(
        data, w.compute_daily_cross_section(data), 119, symbols, experiments=True
    )
    only_v3 = s.rankings(
        data, w.compute_daily_cross_section(data), 119, symbols, profiles=(s.PROFILE,)
    )
    assert set(only_v3) == {s.PROFILE}
    assert only_v3[s.PROFILE] == ranks[s.PROFILE]
    with pytest.raises(ValueError, match="invalid strategy profiles"):
        s.rankings(data, w.compute_daily_cross_section(data), 119, symbols, profiles=())
    historical = s.decision(
        ranks[s.PROFILE], sectors, set(symbols) - {symbols[1]}, {symbols[0]}
    )
    assert historical == {
        "signals": symbols[:4],
        "research_watch": [symbols[0], *symbols[2:4]],
        "shortlist": symbols[2:4],
    }
    morning = sr.projection(after, str(day), "a" * 64, None)
    for k, v in historical.items():
        assert after[k] == morning[k] == v
    with pytest.raises(ValueError):
        sr.projection(after, str(day), "d" * 64, None)
    with pytest.raises(ValueError):
        sr.projection(after | {"signals": []}, str(day), "a" * 64, None)
    bars[symbols[0]].append(bar(120))
    with pytest.raises(ValueError, match="stale"):
        sr.evening(tmp_path, day, scan, None, heat, "nse-bhavcopy", "handle")


def test_costs_and_no_future_gap_deletion():
    bars = [bar(i) for i in range(120)] + [
        w.DailyBar(bar(120).session, 100, 101, 99, 100, 4000000),
        bar(121, 50),
    ]
    data = {"A": w.prepare_symbol_series(bars)}
    days = [b.session for b in bars]
    ranks = {d: {s.PROFILE: ["A"]} for d in days}

    def run(end, cost):
        return replay(data, days, ranks, {"A": "one"}, s.PROFILE, days[119], end, cost)

    assert run(days[119], 25)["return"] == 0
    assert run(days[120], 25)["return"] == -0.05
    assert run(days[121], 0)["return"] == -10
    assert run(days[121], 25)["large_moves"] == 1
    assert run(days[121], 50)["return"] < run(days[121], 25)["return"]


def test_research_decision_capture_is_idempotent_and_digest_bound(tmp_path):
    row = {"session": "2026-12-14", "research_watch": ["ABC"]}
    row["digest"] = sr.seal(row)
    sr.retain_research_decision(tmp_path, row)
    target = tmp_path / "strategy-research-decisions" / f"{row['digest']}.json"
    first = target.read_bytes()
    sr.retain_research_decision(tmp_path, row)
    assert target.read_bytes() == first

    saved = json.loads(first)
    assert saved["probability"] is None
    assert saved["observed_at"].endswith("+00:00")
    assert saved["decision"] == row
    with pytest.raises(ValueError, match="digest"):
        sr.retain_research_decision(tmp_path, row | {"session": "2026-12-13"})


def test_retain_rejects_stale_session_on_isolated_copy(tmp_path):
    row = {"session": "2026-12-14", "research_watch": ["ABC"]}
    row["digest"] = sr.seal(row)
    with pytest.raises(ValueError, match="stale"):
        sr.retain(tmp_path, date(2026, 12, 15), row)
    assert list(tmp_path.iterdir()) == []
    sr.retain(tmp_path, date(2026, 12, 14), row)
    assert (tmp_path / "strategy-2026-12-14.json").exists()
    assert len(list((tmp_path / "strategy-research-decisions").glob("*.json"))) == 1


def test_experimental_scores_use_completed_history_and_preserve_sector_capacity():
    rows = [bar(i, 100 + i * 0.3 + (i % 2) * 0.1) for i in range(220)]
    rows[-1] = bar(219, 162)
    data = {"A": w.prepare_symbol_series(rows)}
    cross = w.compute_daily_cross_section(data)
    result = s.rankings(
        data, cross, 219, ["A"], experiments=True, profiles=(s.PROFILE,)
    )
    assert result["momentum"] == result["steady"] == result["dip"] == ["A"]
    assert result["breadth200"] == result["defensive"] == result[s.PROFILE]
    assert s.select(["A"], {"A": "one"}, {"missing"}, {"A"}) == []
    groups = {str(i): str(i) for i in range(50)}
    assert (
        len(s.select(list(groups), groups, set(), set(groups))) == s.RULES["max_slots"]
    )


def test_stale_or_ambiguous_holdings_cannot_supply_portfolio_capacity():
    day = date(2024, 1, 2)
    account = {
        "schema": "portfolio-heat@v1",
        "retrieved_at": "2024-01-01T20:00:00Z",
        "holdings": [{"symbol": "A"}],
        "summary": {"holdings": 1},
    }
    assert sr.account(account, day) == {"A"}
    for changes in (
        {"retrieved_at": "2024-01-01T14:00:00Z"},
        {"retrieved_at": "2024-01-02T12:00:00"},
        {"summary": {"holdings": 2}},
        {"summary": {}},
        {"holdings": [{"symbol": ""}]},
    ):
        assert sr.account({**account, **changes}, day) is None


def test_evening_requires_bound_scan_and_analysis(tmp_path, monkeypatch):
    day = date(2024, 1, 2)
    scan = {"universe_type": "NIFTY_500"}
    record = {"completed_session": day.isoformat(), "scan": scan}
    monkeypatch.setattr(
        sr, "read_scan_decision_evidence_completed_session_v1", lambda *_: record
    )
    with pytest.raises(ValueError, match="unbound scan"):
        sr.evening(tmp_path, day, {}, None, None, "nse-bhavcopy", "handle")
    monkeypatch.setattr(sr, "verify_analysis_identity", lambda _: False)
    with pytest.raises(ValueError, match="unbound analysis"):
        sr.evening(tmp_path, day, scan, {}, None, "nse-bhavcopy", "handle")
