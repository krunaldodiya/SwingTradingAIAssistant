"""Plan 91: pass_report offline heat attach + sizing (no network, retained only)."""

from __future__ import annotations

import importlib.util
import json
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from swing_trading_ai_assistant.portfolio.heat import build_heat_payload
from swing_trading_ai_assistant.portfolio.records import (
    GttRecord,
    GttSnapshot,
    HoldingRow,
    HoldingsSnapshot,
)

spec = importlib.util.spec_from_file_location(
    "pass_report", Path(__file__).parents[1] / "scripts" / "pass_report.py"
)
assert spec is not None and spec.loader is not None
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)


def _write(directory: Path, name: str, payload: dict[str, object]) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / name).write_text(json.dumps(payload))


def _artifacts(
    root: Path, outcome: str = "WATCH", breadth_regime: str | None = None
) -> None:
    scan = {
        "schema": "swing-trade-scan@v3",
        "result_identity_sha256": "b" * 64,
        "price_provider": "bharatstock",
        "total_stocks_scanned": 200,
        "candidate_count": 1,
        "eligible_count": 180,
        "ineligible_count": 10,
        "unknown_count": 10,
        "market_regime": {
            "regime": "RANGE_OR_TRANSITION",
            "uptrend_percent": "20.0%",
            "downtrend_percent": "22.0%",
            **({"breadth_v2": {"regime_v2": breadth_regime}} if breadth_regime else {}),
        },
        "candidates": [
            {
                "symbol": "AAA",
                "universe_tier": "NIFTY_100",
                "decision": "RESEARCH_CANDIDATE",
                "candidate_summary": {
                    "setup_event": "BOS",
                    "setup_direction": "UP",
                    "event_session": "2026-12-08",
                    "age_completed_sessions": 1,
                    "current_price_inr": "100",
                    "broken_high_level_inr": "95",
                    "supporting_stop_reference_inr": "85",
                    "risk_per_share_inr": "15",
                    "industry": "Financial Services",
                },
            }
        ],
    }
    _write(
        root / "daily-scan",
        "scan-2026-12-09.json",
        {"decision_evidence_handle": "a" * 64, "scan": scan},
    )
    _write(
        root / "daily-scan",
        "analysis-2026-12-09.json",
        {
            "schema": "swing-analysis@v2",
            "scan_result_identity_sha256": "b" * 64,
            "policy": {"outcome_counts": {"WATCH": 1}},
            "members": [
                {
                    "symbol": "AAA",
                    "atr20": "10",
                    "levels": {"structural_stop": "90", "atr_bounded_stop": "95"},
                    "demand_zone": {"low": "88"},
                    "policy": {
                        "outcome": outcome,
                        "gates": [{"id": "RETEST_CONFIRMED", "status": "PENDING"}],
                    },
                }
            ],
        },
    )


def _heat_payload(sector_map=None) -> dict[str, object]:
    holding = HoldingRow(
        symbol="AAA-EQ",
        quantity=Decimal("100"),
        t1_quantity=Decimal("0"),
        average_price=Decimal("90.00"),
        last_price=Decimal("100.00"),
        previous_close=Decimal("100.00"),
        invested=Decimal("9000"),
        current=Decimal("10000"),
        pnl=Decimal("1000"),
        pnl_pct=Decimal("11.11"),
        day_change=None,
        day_pct=None,
        exchange="NSE",
        symbol_token="111",  # noqa: S106 - synthetic token
        isin="INE000A01001",
    )
    snapshot = HoldingsSnapshot(
        rows=(holding,),
        invested=Decimal("9000"),
        current=Decimal("10000"),
        overall_pnl=Decimal("1000"),
        overall_pnl_pct=Decimal("11.11"),
        day_change=None,
        day_change_pct=None,
        limitations=(),
        retrieved_at="2026-12-11T10:00:00+00:00",
    )
    gtt = GttSnapshot(
        rows=(
            GttRecord(
                rule_id="1",
                symbol="AAA",
                exchange="NSE",
                symbol_token="111",  # noqa: S106 - synthetic token
                side="SELL",
                product_type="DELIVERY",
                gtt_type="SINGLE",
                quantity=Decimal("100"),
                disclosed_quantity=None,
                price=Decimal("95.00"),
                trigger_price=Decimal("95.00"),
                stoploss_price=None,
                stoploss_trigger_price=None,
                status="NEW",
                created_at=None,
                updated_at=None,
                expires_at=None,
            ),
        ),
        limitations=(),
        retrieved_at="2026-12-11T10:00:00+00:00",
    )
    return build_heat_payload(
        snapshot,
        gtt,
        sector_map=sector_map
        if sector_map is not None
        else {"AAA": "Financial Services"},
        event_isins=frozenset(),
        event_symbols=frozenset(),
        freshness={"state": "FRESH"},
        cash_inr=Decimal("10000"),
        retrieved_at="2026-12-11T10:00:00+00:00",
    )


def test_pass_report_attaches_heat_and_sizes_watch_candidate(tmp_path: Path):
    _artifacts(tmp_path)
    built = report.build_report(
        tmp_path,
        "2026-12-09",
        portfolio_heat=_heat_payload(),
        risk_pct=1.0,
        sizing_stop_basis="v3_causal_stop_inr",
    )
    assert built is not None
    context = built["portfolio_heat"]
    assert context["status"] == "OK"
    row = built["rows"][0]
    sizing = row["sizing"]
    # v3 basis (no bars fixture): stop 85 -> risk/share 15; budget 200 -> 13 shares
    assert sizing["shares"] == 13
    assert sizing["cap_binding"] == "RISK"
    assert sizing["stop_inr"] == 85.0
    assert sizing["stop_basis"] == "v3_causal_stop_inr"
    assert sizing["v3_causal_stop_inr"] == 85.0
    assert sizing["eval_stop_inr"] is None
    assert sizing["sector_headroom_ok"] is True
    assert sizing["max_corr_vs_held"] is None
    assert "LIQUIDITY_UNAVAILABLE" in sizing["labels"]
    assert "CORRELATION_UNAVAILABLE" in sizing["labels"]
    text = report.render(built)
    assert "## Portfolio heat (pre-captured)" in text
    assert "AAA" in text and "13" in text


def test_pass_report_v3_stop_basis(tmp_path: Path):
    _artifacts(tmp_path)
    built = report.build_report(
        tmp_path,
        "2026-12-09",
        portfolio_heat=_heat_payload(),
        sizing_stop_basis="v3_causal_stop_inr",
    )
    assert built is not None
    assert built["rows"][0]["sizing"]["stop_inr"] == 85.0


def test_pass_report_heat_unavailable_never_blocks(tmp_path: Path):
    _artifacts(tmp_path)
    built = report.build_report(
        tmp_path,
        "2026-12-09",
        portfolio_heat={"status": "UNAVAILABLE", "warning": "HEAT_ARTIFACT_INVALID"},
    )
    assert built is not None
    assert built["portfolio_heat"]["status"] == "UNAVAILABLE"
    assert "sizing" not in built["rows"][0]
    assert "Heat artifact unavailable" in report.render(built)


def test_pass_report_without_heat_unchanged(tmp_path: Path):
    _artifacts(tmp_path)
    built = report.build_report(tmp_path, "2026-12-09")
    assert built is not None
    assert "portfolio_heat" not in built
    assert "sizing" not in built["rows"][0]


_BASELINE_ROW_KEYS = {
    "symbol",
    "tier",
    "industry",
    "safety_status",
    "setup_direction",
    "event",
    "event_session",
    "age",
    "price",
    "broken_high",
    "stop",
    "risk",
    "breakout_percent",
    "breakout_state",
    "breakout_stop_span",
    "breakout_volume",
    "rvol",
    "twenty_day_avg_volume",
    "volume_expansion",
    "candle_body_percent",
    "candle_direction",
    "candle_quality",
    "return_20d",
    "excess_return",
    "relative_strength",
    "industry_candidate_count",
    "industry_total_stocks",
    "sector_participation_rate",
    "peer_candidates",
    "outcome",
    "policy_outcome",
    "gate_status",
    "failed",
    "pending",
}


def test_pass_report_without_heat_rows_byte_identical_keys(tmp_path: Path):
    _artifacts(tmp_path)
    built = report.build_report(tmp_path, "2026-12-09")
    assert built is not None
    assert set(built["rows"][0]) == _BASELINE_ROW_KEYS


def _bars(*, last10_low: str = "92", days: int = 30):
    bars = {}
    start = date(2026, 11, 1)
    for i in range(days):
        day = start + timedelta(days=i)
        low = Decimal(last10_low) if i >= days - 10 else Decimal("50")
        bars[day] = {
            "close": Decimal("100"),
            "low": low,
            "volume": Decimal("10000"),
        }
    return bars


def test_median_turnover_last20_and_asof():
    bars = {}
    start = date(2026, 1, 1)
    for i in range(40):
        day = start + timedelta(days=i)
        if i < 20:
            bars[day] = {"close": Decimal("100"), "volume": Decimal("1000")}
        else:
            bars[day] = {"close": Decimal("10"), "volume": Decimal("10")}
    assert report._median_turnover_20(bars, date(2026, 2, 9)) == Decimal("100")
    assert report._median_turnover_20(bars, start + timedelta(days=19)) == Decimal(
        "100000"
    )


def test_max_corr_boundaries_and_self_exclusion():
    start = date(2026, 1, 1)

    def series(closes):
        return {
            start + timedelta(days=i): {"close": Decimal(str(c))}
            for i, c in enumerate(closes)
        }

    bars = {
        "AAA": series(range(100, 130)),
        "BBB": series(range(100, 130)),
        "CCC": series(range(100, 120)),
    }
    assert report._max_corr_vs_held("AAA", ["AAA"], bars, date(2026, 2, 15)) is None
    assert report._max_corr_vs_held("AAA", ["BBB"], bars, date(2026, 2, 15)) == 1.0
    assert report._max_corr_vs_held("AAA", ["CCC"], bars, date(2026, 2, 15)) is None


def test_sizing_parity_stop_and_distinct_fields(tmp_path: Path, monkeypatch):
    _artifacts(tmp_path)
    monkeypatch.setattr(
        report,
        "_load_historical_bars_by_symbol",
        lambda root, symbols, provider: {"AAA": _bars(last10_low="92")},
    )
    built = report.build_report(
        tmp_path, "2026-12-09", portfolio_heat=_heat_payload(), risk_pct=1.0
    )
    assert built is not None
    sizing = built["rows"][0]["sizing"]
    assert sizing["eval_stop_inr"] == 92.0
    assert sizing["v3_causal_stop_inr"] == 85.0
    assert sizing["stop_inr"] == 92.0
    assert sizing["shares"] == 25
    assert sizing["cap_binding"] == "RISK"
    assert "LIQUIDITY_UNAVAILABLE" not in sizing["labels"]
    assert built["portfolio_heat"]["age_seconds"] is not None
    assert built["portfolio_heat"]["age_seconds"] >= 0


def test_sizing_15pct_block(tmp_path: Path, monkeypatch):
    _artifacts(tmp_path)
    monkeypatch.setattr(
        report,
        "_load_historical_bars_by_symbol",
        lambda root, symbols, provider: {"AAA": _bars(last10_low="40")},
    )
    built = report.build_report(
        tmp_path, "2026-12-09", portfolio_heat=_heat_payload(), risk_pct=1.0
    )
    assert built is not None
    sizing = built["rows"][0]["sizing"]
    assert sizing["shares"] == 0
    assert "STOP_RISK_EXCEEDS_15PCT" in sizing["labels"]
    assert sizing["eval_stop_inr"] == 75.0


def test_sizing_non_actionable_gets_no_sizing(tmp_path: Path):
    _artifacts(tmp_path, outcome="NOT_QUALIFIED")
    built = report.build_report(
        tmp_path, "2026-12-09", portfolio_heat=_heat_payload(), risk_pct=1.0
    )
    assert built is not None
    assert "sizing" not in built["rows"][0]


def test_sector_headroom_absent_industry_is_true(tmp_path: Path, monkeypatch):
    _artifacts(tmp_path)
    monkeypatch.setattr(
        report,
        "_load_historical_bars_by_symbol",
        lambda root, symbols, provider: {"AAA": _bars(last10_low="92")},
    )
    heat = _heat_payload(sector_map={})
    built = report.build_report(
        tmp_path, "2026-12-09", portfolio_heat=heat, risk_pct=1.0
    )
    assert built is not None
    assert built["rows"][0]["sizing"]["sector_headroom_ok"] is True


def test_live_funnel_counts_and_label(tmp_path: Path):
    _artifacts(tmp_path, breadth_regime="EXTENDED_FROTHY")
    built = report.build_report(tmp_path, "2026-12-09")
    assert built is not None
    funnel = built["funnel"]
    assert funnel["evaluated_members"] == 200
    assert funnel["safety_eligible"] == 180
    assert funnel["structure_breakout"] == 1
    assert funnel["per_gate_pass_counts"]["RETEST_CONFIRMED"] == 0
    assert funnel["watch"] == 1
    assert funnel["qualified"] == 0
    assert funnel["retained_sessions"] == 1
    assert funnel["regime_evaluator_label"] == "EXTENDED_HIGH_BREADTH"
    assert funnel["over_filtered_low_n"] is False
    assert "## Signal funnel" in report.render(built)


def test_live_funnel_over_filtered_flag(tmp_path: Path):
    start = date(2025, 12, 1)
    for i in range(260):
        day = (start + timedelta(days=i)).isoformat()
        _write(
            tmp_path / "daily-scan",
            f"scan-{day}.json",
            {
                "decision_evidence_handle": "a" * 64,
                "scan": {
                    "result_identity_sha256": "b" * 64,
                    "total_stocks_scanned": 200,
                    "candidate_count": 1,
                    "eligible_count": 180,
                    "ineligible_count": 10,
                    "unknown_count": 10,
                    "market_regime": {},
                    "candidates": [],
                },
            },
        )
        _write(
            tmp_path / "daily-scan",
            f"analysis-{day}.json",
            {
                "scan_result_identity_sha256": "b" * 64,
                "policy": {"outcome_counts": {"NOT_QUALIFIED": 1}},
                "members": [],
            },
        )
    last = (start + timedelta(days=259)).isoformat()
    built = report.build_report(tmp_path, last)
    assert built is not None
    funnel = built["funnel"]
    assert funnel["retained_sessions"] == 260
    assert funnel["annualized_watch_plus_qualified"] == 0.0
    assert funnel["over_filtered_low_n"] is True
    assert "OVER_FILTERED_LOW_N" in report.render(built)


def test_live_funnel_missing_analysis_is_unavailable(tmp_path: Path):
    _artifacts(tmp_path)
    (tmp_path / "daily-scan" / "analysis-2026-12-09.json").unlink()
    built = report.build_report(tmp_path, "2026-12-09")
    assert built is not None
    funnel = built["funnel"]
    assert funnel["watch"] is None
    assert funnel["qualified"] is None
    assert funnel["per_gate_pass_counts"]["RETEST_CONFIRMED"] is None
    assert funnel["annualized_watch_plus_qualified"] is None
    text = report.render(built)
    assert "unavailable" in text.lower()


def test_live_funnel_annualized_uses_analysed_sessions(tmp_path: Path):
    start = date(2026, 1, 1)
    for i in range(50):
        day = (start + timedelta(days=i)).isoformat()
        _write(
            tmp_path / "daily-scan",
            f"scan-{day}.json",
            {
                "decision_evidence_handle": "a" * 64,
                "scan": {
                    "result_identity_sha256": "b" * 64,
                    "total_stocks_scanned": 200,
                    "candidate_count": 1,
                    "eligible_count": 180,
                    "ineligible_count": 10,
                    "unknown_count": 10,
                    "market_regime": {},
                    "candidates": [],
                },
            },
        )
    # Only 10 of 50 retained sessions have analyses; watch total = 5.
    for i in range(10):
        day = (start + timedelta(days=i)).isoformat()
        _write(
            tmp_path / "daily-scan",
            f"analysis-{day}.json",
            {
                "scan_result_identity_sha256": "b" * 64,
                "policy": {"outcome_counts": {"WATCH": 5 if i == 0 else 0}},
                "members": [],
            },
        )
    last = (start + timedelta(days=49)).isoformat()
    built = report.build_report(tmp_path, last)
    assert built is not None
    # 5 watch over 10 analysed sessions -> 5 / (10/252) = 126.0
    assert built["funnel"]["annualized_watch_plus_qualified"] == 126.0


def test_staged_paper_section_rendered_when_scoreboard_present(tmp_path: Path):
    day = "2026-01-01"
    _write(
        tmp_path / "daily-scan",
        f"scan-{day}.json",
        {
            "decision_evidence_handle": "a" * 64,
            "scan": {
                "result_identity_sha256": "b" * 64,
                "total_stocks_scanned": 200,
                "candidate_count": 0,
                "eligible_count": 180,
                "ineligible_count": 10,
                "unknown_count": 10,
                "market_regime": {},
                "candidates": [],
            },
        },
    )
    _write(
        tmp_path / "daily-scan",
        f"analysis-{day}.json",
        {
            "scan_result_identity_sha256": "b" * 64,
            "policy": {"outcome_counts": {}},
            "members": [],
        },
    )
    book = {
        "trades": 15,
        "closed": 15,
        "win_pct": 60.0,
        "profit_factor": 1.2,
        "total_r": 3.0,
        "return_pct": 3.0,
        "max_drawdown_pct": -2.0,
    }
    _write(
        tmp_path / "staged-paper-v1",
        "scoreboard.json",
        {
            "schema": "staged-paper@v1",
            "status": "OK",
            "session": day,
            "baseline": {**book, "return_pct": 1.0, "max_drawdown_pct": -5.0},
            "staged": book,
            "dynamic": book,
            "session_count": 30,
            "pass_bar": {"status": "PASS", "reasons": []},
        },
    )
    built = report.build_report(tmp_path, day)
    assert built is not None
    assert built["staged_paper"]["pass_bar"]["status"] == "PASS"
    text = report.render(built)
    assert "## Staged paper test (fake money)" in text
    assert "Pass bar (Plan 94): `PASS`" in text
    assert "no orders were placed" in text
    stale_board = dict(built["staged_paper"])
    stale_board["session"] = "2025-12-31"
    _write(tmp_path / "staged-paper-v1", "scoreboard.json", stale_board)
    built_stale = report.build_report(tmp_path, day)
    assert built_stale is not None
    assert "stale: scoreboard session 2025-12-31" in report.render(built_stale)


def test_pass_report_provider_autodetect_admission_and_leadership_sizing(
    tmp_path: Path, monkeypatch
):
    _artifacts(tmp_path)
    # Create nse-bhavcopy store directory (no bharatstock dir) and omit scan price_provider
    (tmp_path / "adjusted_daily" / "provider=nse-bhavcopy").mkdir(parents=True)
    scan_path = tmp_path / "daily-scan" / "scan-2026-12-09.json"
    page = json.loads(scan_path.read_text())
    page["scan"].pop("price_provider", None)
    page["scan"]["market_regime"]["breadth_v2"] = {
        "regime_v2": "BULL_TREND_POSITIVE",
        "leadership_watchlist": [
            {
                "rank": 1,
                "symbol": "LEAD1",
                "universe_tier": "NIFTY_100",
                "performance_score": "+20.0%",
                "current_price_inr": "100",
                "prior_20d_high_inr": "96",
                "atr_bounded_stop_inr": "92",
                "setup_tier": "TIGHT_BASE_LEADER",
                "regime_actionability": "ACTIONABLE_BULL_TREND",
            }
        ],
    }
    scan_path.write_text(json.dumps(page))

    seen_providers: list[str] = []

    def _fake_load(root, symbols, provider):
        seen_providers.append(provider)
        return {
            "AAA": _bars(last10_low="92"),
            "LEAD1": _bars(last10_low="92"),
        }

    monkeypatch.setattr(report, "_load_historical_bars_by_symbol", _fake_load)
    built = report.build_report(
        tmp_path, "2026-12-09", portfolio_heat=_heat_payload(), risk_pct=1.0
    )
    assert built is not None
    assert seen_providers == ["nse-bhavcopy"]
    sizing = built["rows"][0]["sizing"]
    assert sizing["admission_status"] == "ADMITTED"
    assert sizing["shares"] == 25
    lead_sizing = built["leadership_sizing"]
    assert len(lead_sizing) == 1
    assert lead_sizing[0]["symbol"] == "LEAD1"
    assert lead_sizing[0]["shares"] > 0
    assert lead_sizing[0]["admission_status"] == "ADMITTED"
    assert "Leadership sizing" in report.render(built)

    # Now make sector count == 2 for AAA's sector -> BLOCKED and shares == 0
    heat_sector_full = _heat_payload()
    heat_sector_full["sector_counts"] = {"Financial Services": 2}
    blocked_report = report.build_report(
        tmp_path,
        "2026-12-09",
        portfolio_heat=heat_sector_full,
        risk_pct=1.0,
        provider="nse-bhavcopy",
    )
    assert blocked_report is not None
    blocked_sizing = blocked_report["rows"][0]["sizing"]
    assert blocked_sizing["admission_status"] == "BLOCKED"
    assert blocked_sizing["shares"] == 0
    assert "SECTOR_CAP_REACHED" in blocked_sizing["labels"]

    # Without portfolio_heat, leadership_sizing must stay absent so contract is unchanged
    no_heat = report.build_report(tmp_path, "2026-12-09")
    assert no_heat is not None
    assert "leadership_sizing" not in no_heat

    # Invalid provider / traversal attempts must fail closed
    with pytest.raises(ValueError, match="unsupported provider"):
        report.build_report(tmp_path, "2026-12-09", provider="../outside")
    with pytest.raises(SystemExit) as cli_exc:
        report.main(
            [
                "--storage-root",
                str(tmp_path),
                "--date",
                "2026-12-09",
                "--provider",
                "../outside",
            ]
        )
    assert cli_exc.value.code == 2
