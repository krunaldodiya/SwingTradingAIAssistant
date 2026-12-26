from __future__ import annotations

import csv
import hashlib
from pathlib import Path

import phase3_backtest as backtest
import phase3_exit_retention as exit_retention
import phase3_exit_retention_report as report
import run_phase3_exit_retention as runner

ROOT = Path(__file__).resolve().parents[2]
RESEARCH = ROOT / "research" / "rotation_challenger"
ARTIFACT = RESEARCH / "phase3_exit_retention_v1.json"


def _load() -> dict:
    assert ARTIFACT.is_file(), "Phase 3.3-3.5 exit/retention artifact missing"
    return runner.load_json_strict(ARTIFACT)


def _csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def test_phase3_exit_artifact_contract_and_provenance() -> None:
    evidence = _load()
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
    stock_path = RESEARCH / "stock_selection_research_v1.json"
    retained = runner.load_json_strict(stock_path)
    stock_result = retained["result"]
    rotation = runner.load_json_strict(
        RESEARCH / "selective_rotation_allocations_v1.json"
    )
    rotation_panel = rotation["panels"]["corrected_nifty500"]
    for key in ("context_sha256", "data_content_sha256"):
        assert result[key] == stock_result[key] == rotation_panel[key]
    assert evidence["metadata"]["source_fingerprints"] == runner.source_fingerprints()
    assert len(evidence["metadata"]["source_fingerprints"]) == 83
    meta = evidence["metadata"]["stock_selection_evidence"]
    assert meta == {
        "file": stock_path.name,
        "sha256": hashlib.sha256(stock_path.read_bytes()).hexdigest(),
        "schema": retained["schema"],
    }
    assert len(evidence["evidence_files"]) == 3
    for entry in evidence["evidence_files"]:
        path = RESEARCH / entry["path"]
        assert path.is_file()
        assert hashlib.sha256(path.read_bytes()).hexdigest() == entry["sha256"]
        assert _csv_rows(path)
    for cost in ("25", "50"):
        retained_baseline = stock_result["baseline_replay_metrics"][cost]
        baseline_check = result["baseline_checks"][cost]
        assert baseline_check["nav_sha256"] == retained_baseline["nav_sha256"]
        assert baseline_check["fills_sha256"] == retained_baseline["fills_sha256"]
        assert baseline_check["nav_sha256_matches_retained"] is True
        assert baseline_check["fills_sha256_matches_retained"] is True
        baseline_arm = result["backtest_arms"]["baseline"][cost]
        assert baseline_arm["metrics"] == backtest.compact_account_metrics(
            retained_baseline
        )
        assert baseline_arm["annual_thresholds"]["complete_year_count"] == 11
        assert baseline_arm["bootstrap"]["draws"] == 1000
    baseline_20 = result["backtest_arms"]["baseline"]["25"]["metrics"]
    baseline_50 = result["backtest_arms"]["baseline"]["50"]["metrics"]
    assert round(baseline_20["net_cagr_pct"], 4) == 14.8326
    assert round(baseline_20["win_rate_pct"], 4) == 46.6914
    assert round(baseline_20["max_drawdown_pct"], 4) == 26.1853
    assert round(baseline_50["net_cagr_pct"], 4) == 12.4283
    assert round(baseline_50["win_rate_pct"], 4) == 44.7094
    assert round(baseline_50["max_drawdown_pct"], 4) == 28.7967
    arms = result["backtest_arms"]["arms"]
    assert set(arms) == set(exit_retention.ARM_NAMES)
    for arm in exit_retention.ARM_NAMES:
        assert set(arms[arm]["costs"]) == {"25", "50"}
        summary = arms[arm]["summary"]
        assert summary["disposition"] in {
            "continuation_candidate",
            "rejected_for_this_milestone",
            "blocked_unverified_marks",
        }
        assert summary["promotion"].startswith("none")
        assert isinstance(summary["failed_gates"], list)
        for cost in ("25", "50"):
            block = arms[arm]["costs"][cost]
            if block["status"] == "BLOCKED":
                assert block["reason"].strip()
                assert result["monthly_attribution"][arm][cost]["status"] == "BLOCKED"
                continue
            assert block["status"] == "COMPLETE"
            metrics = block["metrics"]
            assert len(metrics["nav_sha256"]) == 64
            assert len(metrics["fills_sha256"]) == 64
            assert block["transform_stats"]["reviews"] == 2961
            assert block["bootstrap"]["draws"] == 1000
            monthly = result["monthly_attribution"][arm][cost]
            assert len(monthly["months"]) == 144
            assert (
                abs(monthly["months"][-1]["nav_end_inr"] - metrics["ending_equity_inr"])
                <= 0.01
            )
    monthly_rows = _csv_rows(RESEARCH / report.MONTHLY_FILE)
    expected_monthly = 144 * 2
    for arm in exit_retention.ARM_NAMES:
        for cost in ("25", "50"):
            if arms[arm]["costs"][cost]["status"] == "COMPLETE":
                expected_monthly += 144
    assert len(monthly_rows) == expected_monthly
    transform_rows = _csv_rows(RESEARCH / report.TRANSFORM_FILE)
    assert len(transform_rows) == sum(
        1
        for arm in exit_retention.ARM_NAMES
        for cost in ("25", "50")
        if arms[arm]["costs"][cost]["status"] == "COMPLETE"
    )
    arm_rows = _csv_rows(RESEARCH / report.ARM_SUMMARY_FILE)
    assert len(arm_rows) == 2 + 2 * len(exit_retention.ARM_NAMES)
    assert not hasattr(runner, "render")
