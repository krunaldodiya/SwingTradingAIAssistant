"""Plan 91: pass_report offline heat attach + sizing (no network, retained only)."""

from __future__ import annotations

import importlib.util
import json
from decimal import Decimal
from pathlib import Path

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


def _artifacts(root: Path) -> None:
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
                        "outcome": "WATCH",
                        "gates": [{"id": "RETEST_CONFIRMED", "status": "PENDING"}],
                    },
                }
            ],
        },
    )


def _heat_payload() -> dict[str, object]:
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
        sector_map={"AAA": "Financial Services"},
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
        sizing_stop_basis="eval_stop_inr",
    )
    assert built is not None
    context = built["portfolio_heat"]
    assert context["status"] == "OK"
    row = built["rows"][0]
    sizing = row["sizing"]
    # entry 100, eval stop max(90, 95)=95 -> risk/share 5; basis 20000, 1% = 200 -> 40 shares
    assert sizing["shares"] == 40
    assert sizing["cap_binding"] == "RISK"
    assert sizing["stop_inr"] == 95.0
    assert sizing["stop_basis"] == "eval_stop_inr"
    assert sizing["sector_headroom_ok"] is True
    assert sizing["max_corr_vs_held"] is None
    assert "LIQUIDITY_UNAVAILABLE" in sizing["labels"]
    assert "CORRELATION_UNAVAILABLE" in sizing["labels"]
    text = report.render(built)
    assert "## Portfolio heat (pre-captured)" in text
    assert "AAA" in text and "40" in text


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
