from __future__ import annotations

import csv
import hashlib
import json
import math
from pathlib import Path

import phase3_backtest as backtest
import phase3_selection_report as report
import run_phase3_selection_timing as runner

ROOT = Path(__file__).resolve().parents[2]
RESEARCH = ROOT / "research" / "rotation_challenger"
ARTIFACT = RESEARCH / "phase3_selection_timing_v1.json"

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


def _load() -> dict:
    assert ARTIFACT.is_file(), "Phase 3 selection/timing artifact missing"
    return json.loads(ARTIFACT.read_text())


def _finite(value: object) -> bool:
    return isinstance(value, (int, float)) and math.isfinite(float(value))


def test_phase3_artifact_contract_and_source_provenance() -> None:
    evidence = _load()
    assert evidence["schema"] == report.SCHEMA
    assert evidence["status"] == "EXPLORATORY_RECONSTRUCTED_HISTORY_DIAGNOSTIC"
    assert evidence["window"] == ["2015-01-01", "2026-12-14"]
    assert evidence["panel"] == "corrected_nifty500"
    assert evidence["capital_inr"] == 1_000_000.0
    assert evidence["cost_levels_bps"] == [25, 50]
    result = evidence["result"]
    assert result["panel_kind"] == "corrected"
    assert result["universe"] == "NIFTY_500"
    assert result["sessions"] == 2961
    retained = json.loads((RESEARCH / "stock_selection_research_v1.json").read_text())
    stock_result = retained["result"]
    assert result["context_sha256"] == stock_result["context_sha256"]
    assert result["data_content_sha256"] == stock_result["data_content_sha256"]
    recorded_fingerprints = evidence["metadata"]["source_fingerprints"]
    current_fingerprints = runner.source_fingerprints()
    assert set(recorded_fingerprints) == set(current_fingerprints)
    for name, digest in recorded_fingerprints.items():
        assert len(digest) == 64
        if name not in _ADDITIVE_REPORTING_FILES:
            assert digest == current_fingerprints[name], name
    assert (
        evidence["metadata"]["stock_selection_evidence"]["sha256"]
        == hashlib.sha256(
            (RESEARCH / "stock_selection_research_v1.json").read_bytes()
        ).hexdigest()
    )
    for cost in ("25", "50"):
        retained_baseline = stock_result["baseline_replay_metrics"][cost]
        baseline_check = result["baseline_checks"][cost]
        assert baseline_check["nav_sha256"] == retained_baseline["nav_sha256"]
        assert baseline_check["fills_sha256"] == retained_baseline["fills_sha256"]
        assert baseline_check["nav_sha256_matches_retained"] is True
        assert baseline_check["fills_sha256_matches_retained"] is True
        baseline_arm = result["backtest_arms"]["baseline"][cost]
        assert (
            baseline_arm["metrics"]["net_cagr_pct"] == retained_baseline["net_cagr_pct"]
        )
        assert baseline_arm["annual_thresholds"]["complete_year_count"] == 11
        assert baseline_arm["bootstrap"]["draws"] == 1000
    for arm in backtest.ARM_NAMES:
        assert arm in result["backtest_arms"]["arms"]
    baseline_20 = result["backtest_arms"]["baseline"]["25"]["metrics"]
    baseline_50 = result["backtest_arms"]["baseline"]["50"]["metrics"]
    assert round(baseline_20["net_cagr_pct"], 4) == 14.8326
    assert round(baseline_20["win_rate_pct"], 4) == 46.6914
    assert round(baseline_20["max_drawdown_pct"], 4) == 26.1853
    assert round(baseline_50["net_cagr_pct"], 4) == 12.4283
    assert round(baseline_50["win_rate_pct"], 4) == 44.7094
    assert round(baseline_50["max_drawdown_pct"], 4) == 28.7967
    extension = result["backtest_arms"]["arms"]["T_EXTENSION_PAUSE"]
    assert extension["summary"]["disposition"] == "rejected_for_this_milestone"
    assert round(extension["costs"]["25"]["metrics"]["net_cagr_pct"], 4) == 14.0031
    assert round(extension["costs"]["25"]["metrics"]["win_rate_pct"], 4) == 47.5610
    assert round(extension["costs"]["25"]["metrics"]["max_drawdown_pct"], 4) == 25.5594
    assert round(extension["costs"]["50"]["metrics"]["net_cagr_pct"], 4) == 11.6298
    confirm = result["backtest_arms"]["arms"]["C_SMA20_CONFIRMATION"]
    assert confirm["summary"]["disposition"] == "rejected_for_this_milestone"
    assert round(confirm["costs"]["25"]["metrics"]["net_cagr_pct"], 4) == 12.7503
    assert round(confirm["costs"]["25"]["metrics"]["win_rate_pct"], 4) == 44.4850
    assert round(confirm["costs"]["25"]["metrics"]["max_drawdown_pct"], 4) == 23.2872
    assert round(confirm["costs"]["50"]["metrics"]["max_drawdown_pct"], 4) == 25.0566
    assert result["unfilled_orders"]["25"]["fill_states"] == {
        "filled_full": 7027,
        "partial_filled": 0,
        "reserved_unfilled": 126,
        "unfunded": 1924,
    }
    assert result["unfilled_orders"]["50"]["review_events"] == 2961
    assert (
        result["unfilled_orders"]["25"]["active_requested_gt_reserved_orders"] == 3931
    )
    assert (
        result["unfilled_orders"]["50"]["active_requested_gt_reserved_orders"] == 3893
    )
    assert result["unfilled_order_reconciliation"]["25"]["passed"] is True
    assert result["unfilled_order_reconciliation"]["50"]["passed"] is True
    assert result["unfilled_orders"]["25"]["requested_orders"] > 0
    assert result["unfilled_orders"]["50"]["requested_orders"] > 0
    assert result["selection_missed_winners"]["25"]["summary"]["20"]["rows"] > 0
    assert result["selection_missed_winners"]["25"]["summary"]["20"]["winners"] == 15066
    assert result["selection_missed_winners"]["25"]["overlap_with_final10_rows"] == 0
    assert result["selection_missed_winners"]["50"]["overlap_with_final10_rows"] == 0
    assert {
        "final_shortlist",
        "next_10_eligible_alternatives",
        "raw_rank_1_10",
        "raw_rank_11_20",
        "raw_rank_21_50",
        "raw_industry_displaced_top50",
    } <= set(result["selection_evidence"]["cohorts"])
    assert "2.5%" in evidence["definitions"]["normalized_outcome"]
    assert "slot budget" in evidence["definitions"]["methodology_deviation"]
    assert result["timing_screen"]["T1"]["disposition"] == "rejected_for_this_milestone"
    assert result["timing_screen"]["C1"]["disposition"] == "rejected_for_this_milestone"
    assert (
        result["missed_winners"]["25"]["summary"]["missed_order"]["20"]["winners"]
        == 980
    )
    assert result["entry_timing"]["25"]["counts"]["baseline_new_entry_fills"] == 4306
    assert result["entry_timing"]["50"]["counts"]["baseline_new_entry_fills"] == 4295


def test_phase3_artifact_reconciles_census_missed_winners_and_full_arms() -> None:  # noqa: C901 - artifact reconciliation audit
    evidence = _load()
    result = evidence["result"]
    for cost in ("25", "50"):
        census = result["unfilled_orders"][cost]
        states = census["fill_states"]
        assert (
            census["active_requested_orders"]
            == sum(states.values())
            == states["filled_full"]
            + states["partial_filled"]
            + states["reserved_unfilled"]
            + states["unfunded"]
        )
        assert (
            census["requested_orders"]
            == census["active_requested_orders"]
            + census["censored_end_of_sample_orders"]
        )
        assert (
            census["requested_gt_reserved_orders"]
            == census["shortfall_states"]["partially_reserved"]
            + census["shortfall_states"]["unfunded"]
        )
        assert (
            census["active_requested_gt_reserved_orders"]
            == census["active_shortfall_states"]["partially_reserved"]
            + census["active_shortfall_states"]["unfunded"]
        )
        for dimension in ("by_kind", "by_year", "by_regime"):
            groups = census[dimension]
            for field in ("requested_orders", "active_requested_orders"):
                assert sum(group[field] for group in groups.values()) == census[field]
            for field in ("fully_reserved", "partially_reserved", "unfunded"):
                assert (
                    sum(group["shortfall_states"][field] for group in groups.values())
                    == census["shortfall_states"][field]
                )
        shares = census["shares"]
        assert shares["unfilled"] == shares["requested"] - shares["filled"]
        assert (
            shares["clipped_before_reservation"]
            == shares["requested"] - shares["reserved"]
        )
        assert (
            sum(census["reserved_unfilled_reasons"].values())
            == states["reserved_unfilled"]
        )
        missed = result["missed_winners"][cost]
        for category in ("missed_order", "partial", "no_order"):
            for horizon in ("5", "10", "20"):
                stats = missed["summary"][category][horizon]
                assert stats["rows"] == (
                    stats["observed"] + stats["censored"] + stats["unknown"]
                )
                assert 0 <= stats["winners"] <= stats["observed"]
        assert (
            missed["denominators"]["active_requested_new_entry_orders"]
            >= (missed["denominators"]["missed_new_entry_orders"])
        )
    baseline_metrics = {
        cost: result["backtest_arms"]["baseline"][cost]["metrics"]
        for cost in ("25", "50")
    }
    for arm in backtest.ARM_NAMES:
        arm_block = result["backtest_arms"]["arms"][arm]
        assert set(arm_block["costs"]) == {"25", "50"}
        assert arm_block["summary"]["promotion"].startswith("none")
        assert arm_block["summary"]["disposition"] in {
            "continuation_candidate",
            "rejected_for_this_milestone",
            "blocked_unverified_marks",
        }
        arm_by_cost = {}
        for cost in ("25", "50"):
            cost_block = arm_block["costs"][cost]
            if cost_block.get("status") == "BLOCKED":
                assert arm_block["summary"]["disposition"] == "blocked_unverified_marks"
                continue
            metrics = cost_block["metrics"]
            for key in (
                "net_cagr_pct",
                "win_rate_pct",
                "max_drawdown_pct",
                "ending_equity_inr",
                "mean_exposure_pct",
                "fees_inr",
            ):
                assert _finite(metrics[key]), (arm, cost, key)
            assert cost_block["annual_thresholds"]["complete_year_count"] == 11
            assert cost_block["bootstrap"]["draws"] == 1000
            arm_by_cost[cost] = metrics
        if arm_block["summary"]["disposition"] == "blocked_unverified_marks":
            continue
        recomputed = backtest.gate_summary(baseline_metrics, arm_by_cost)
        assert recomputed == arm_block["summary"]


def test_phase3_artifact_csvs_and_markdown_match_recorded_hashes() -> None:
    evidence = _load()
    files = {entry["path"]: entry["sha256"] for entry in evidence["evidence_files"]}
    expected = {
        report.UNFILLED_FILE,
        report.MISSED_FILE,
        report.TIMING_FILE,
        report.SELECTION_FILE,
        report.BACKTEST_FILE,
    }
    assert set(files) == expected
    for name, digest in files.items():
        path = ARTIFACT.parent / name
        assert path.is_file()
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digest
        assert path.read_text().splitlines()[0]
    markdown = ARTIFACT.with_suffix(".md")
    assert markdown.is_file()
    text = markdown.read_text()
    for heading in (
        "## Baseline and retained #568 selection evidence",
        "## Full-account Phase 3 backtest arms (primary)",
        "## Unfilled purchase orders",
        "## Missed winners",
        "## Entry timing and confirmation matched-order tests",
    ):
        assert heading in text
    for arm in backtest.ARM_NAMES:
        assert arm in text
    data_rows = list(
        csv.DictReader((ARTIFACT.parent / report.BACKTEST_FILE).open(encoding="utf-8"))
    )
    arms = {row["arm"] for row in data_rows}
    assert "BASELINE_R4" in arms
    assert set(backtest.ARM_NAMES) <= arms
    missed_rows = list(
        csv.DictReader((ARTIFACT.parent / report.MISSED_FILE).open(encoding="utf-8"))
    )
    assert missed_rows, "missed-winner detail CSV is empty"
    assert {"cost_bps", "category", "symbol", "outcome_20_status"} <= set(
        missed_rows[0]
    )
    unfilled_rows = list(
        csv.DictReader((ARTIFACT.parent / report.UNFILLED_FILE).open(encoding="utf-8"))
    )
    for cost in ("25", "50"):
        cost_rows = [row for row in unfilled_rows if row["cost_bps"] == cost]
        overall = next(
            row
            for row in cost_rows
            if row["dimension"] == "overall" and row["value"] == "all"
        )
        by_kind = [row for row in cost_rows if row["dimension"] == "by_kind"]
        assert {row["value"] for row in by_kind} == {"addition", "new_entry"}
        for field in (
            "requested_orders",
            "active_requested_orders",
            "fully_reserved",
            "partially_reserved",
            "unfunded_shortfall",
            "requested_gt_reserved",
            "requested_shares",
            "filled_shares",
        ):
            assert sum(int(row[field]) for row in by_kind) == int(overall[field]), (
                cost,
                field,
            )
        for row in by_kind:
            assert int(row["fully_reserved"]) <= int(row["requested_orders"])
            assert int(row["requested_gt_reserved"]) <= int(row["requested_orders"])
