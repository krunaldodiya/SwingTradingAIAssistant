from __future__ import annotations

import csv
import hashlib
from pathlib import Path

import phase3_backtest as backtest
import phase3_risk_pooled_report as report
import run_phase3_risk_pooled as runner

ROOT = Path(__file__).resolve().parents[2]
RESEARCH = ROOT / "research" / "rotation_challenger"
ARTIFACT = RESEARCH / "phase3_risk_pooled_financial_v1.json"

# Frozen historical artifacts predate the additive backtest-performance@v1
# reporting layer. These reporting-only adapter modules may differ from the
# recorded historical fingerprints; result-affecting modules and all legacy
# metrics/NAV/fill hashes remain verified below and in the #592 parity tests.
_ADDITIVE_REPORTING_FILES = frozenset(
    {
        "rotation_allocations.py",
        "rotation_allocations_report.py",
        "selective_universe_comparison.py",
    }
)


def _csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def test_phase3_risk_pooled_artifact_contract() -> None:  # noqa: C901 - explicit artifact contract
    evidence = runner.load_json_strict(ARTIFACT)
    assert evidence["schema"] == report.SCHEMA
    assert evidence["status"] == "EXPLORATORY_RECONSTRUCTED_HISTORY_RESEARCH"
    assert evidence["window"] == ["2015-01-01", "2026-12-14"]
    assert evidence["panel"] == "corrected_nifty500"
    assert evidence["capital_inr"] == 1_000_000.0
    assert evidence["cost_levels_bps"] == [25, 50]
    result = evidence["result"]
    assert result["panel_kind"] == "corrected"
    assert result["universe"] == "NIFTY_500"
    assert result["sessions"] == 2961
    stock = runner.load_json_strict(RESEARCH / "stock_selection_research_v1.json")
    stock_result = stock["result"]
    rotation = runner.load_json_strict(
        RESEARCH / "selective_rotation_allocations_v1.json"
    )
    rotation_panel = rotation["panels"]["corrected_nifty500"]
    for key in ("context_sha256", "data_content_sha256"):
        assert result[key] == stock_result[key] == rotation_panel[key]
    recorded_fingerprints = evidence["metadata"]["source_fingerprints"]
    current_fingerprints = runner.source_fingerprints()
    assert set(recorded_fingerprints) == set(current_fingerprints)
    for name, digest in recorded_fingerprints.items():
        assert len(digest) == 64
        if name not in _ADDITIVE_REPORTING_FILES:
            assert digest == current_fingerprints[name], name
    assert len(recorded_fingerprints) == 83
    meta = evidence["metadata"]["stock_selection_evidence"]
    assert meta == {
        "file": "stock_selection_research_v1.json",
        "sha256": hashlib.sha256(
            (RESEARCH / "stock_selection_research_v1.json").read_bytes()
        ).hexdigest(),
        "schema": stock["schema"],
    }
    assert len(evidence["evidence_files"]) == 3
    for entry in evidence["evidence_files"]:
        path = RESEARCH / entry["path"]
        assert path.is_file()
        assert hashlib.sha256(path.read_bytes()).hexdigest() == entry["sha256"]
        assert _csv_rows(path)
    for cost in ("25", "50"):
        retained = stock_result["baseline_replay_metrics"][cost]
        check = result["baseline_checks"][cost]
        assert check["nav_sha256"] == retained["nav_sha256"]
        assert check["fills_sha256"] == retained["fills_sha256"]
        assert check["nav_sha256_matches_retained"] is True
        assert check["fills_sha256_matches_retained"] is True
        assert result["baseline"][cost]["metrics"] == backtest.compact_account_metrics(
            retained
        )
        assert (
            result["baseline"][cost]["annual_thresholds"]["complete_year_count"] == 11
        )
        assert result["baseline"][cost]["bootstrap"]["draws"] == 1000
    risk = result["risk_arm"]
    assert risk["summary"]["disposition"] == "rejected_for_this_milestone"
    assert risk["summary"]["continuation_candidate"] is False
    expected = {
        "25": (7.2043, 47.5895, 18.7235, 43.0696, 27995, 2941, 200, 0),
        "50": (5.2357, 45.9310, 21.8245, 42.8876, 27995, 2941, 200, 0),
    }
    for cost, vals in expected.items():
        cagr, win, dd, exposure, triggers, days, unavailable, zero = vals
        block = risk["costs"][cost]
        assert block["status"] == "COMPLETE"
        m = block["metrics"]
        assert round(m["net_cagr_pct"], 4) == cagr
        assert round(m["win_rate_pct"], 4) == win
        assert round(m["max_drawdown_pct"], 4) == dd
        assert round(m["mean_exposure_pct"], 4) == exposure
        stats = block["transform_stats"]
        assert stats["reviews"] == 2961
        assert stats["triggers"] == triggers
        assert len(stats["changed_days"]) == days
        assert stats["unavailable_history"] == unavailable
        assert stats["zero_volatility"] == zero
        assert block["bootstrap"]["draws"] == 1000
    pooled = result["pooled_comparison"]
    assert pooled["summary"]["disposition"] == "rejected_for_this_milestone"
    assert (
        pooled["source_file_sha256"]
        == hashlib.sha256(
            (RESEARCH / "selective_sizing_corrected_comparison_v1.json").read_bytes()
        ).hexdigest()
    )
    assert round(pooled["pairs"]["25"]["pooled"]["net_cagr_pct"], 4) == 13.1376
    assert round(pooled["pairs"]["25"]["pooled"]["max_drawdown_pct"], 4) == 34.9687
    assert round(pooled["pairs"]["50"]["pooled"]["net_cagr_pct"], 4) == 8.6969
    assert round(pooled["pairs"]["50"]["pooled"]["max_drawdown_pct"], 4) == 42.0854
    assert (
        pooled["pairs"]["25"]["pooled"]["nav_sha256"]
        == "92a6fb0508bea2ab23c291ffec8932c8d1cd8c689a10cc9715f89aec0152cf9f"
    )
    boundary = result["financial_boundary"]
    assert (
        boundary["decision"]
        == "KEEP_SEPARATE_NO_ACTIVE_FINANCIAL_ARM_INSUFFICIENT_POINT_IN_TIME_COVERAGE"
    )
    assert boundary["active_swing_scoring_uses_financial_evidence"] is False
    assert boundary["new_financial_arm_run"] is False
    assert (
        boundary["v5_gate"]["issue"] == 560
        and boundary["v5_gate"]["revisited"] is False
    )
    assert [row["quality_opportunities"] for row in boundary["artifacts"]] == [
        0,
        0,
        302,
    ]
    assert all(row["momentum_opportunities"] == 123930 for row in boundary["artifacts"])
    for row in boundary["artifacts"]:
        path = RESEARCH / row["file"]
        assert hashlib.sha256(path.read_bytes()).hexdigest() == row["sha256"]
    assert len(_csv_rows(RESEARCH / report.ARM_SUMMARY_FILE)) == 4
    assert len(_csv_rows(RESEARCH / report.POOLED_FILE)) == 4
    assert len(_csv_rows(RESEARCH / report.FINANCIAL_FILE)) == 3
    assert not hasattr(runner, "render")
