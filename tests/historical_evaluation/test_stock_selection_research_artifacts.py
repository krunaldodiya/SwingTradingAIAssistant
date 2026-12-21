from __future__ import annotations

import csv
import hashlib
import json
import math
from pathlib import Path

import run_stock_selection_research as selection_cli

ROOT = Path(__file__).resolve().parents[2]
RESEARCH = ROOT / "research" / "rotation_challenger"
ARTIFACT = RESEARCH / "stock_selection_research_v1.json"


def _load():
    assert ARTIFACT.is_file(), "stock selection research artifact missing"
    return json.loads(ARTIFACT.read_text())


def test_stock_selection_artifact_contract_and_provenance() -> None:  # noqa: C901
    evidence = _load()
    assert evidence["schema"] == "selective-stock-selection-research@v1"
    assert evidence["status"] == "EXPLORATORY_RECONSTRUCTED_HISTORY"
    assert evidence["window"] == ["2015-01-01", "2026-12-14"]
    assert evidence["panel"] == "corrected_nifty500"
    result = evidence["result"]
    assert result["panel_kind"] == "corrected"
    assert result["universe"] == "NIFTY_500"
    assert result["sessions"] == 2961
    assert len(result["context_sha256"]) == 64
    assert len(result["data_content_sha256"]) == 64
    rotation_artifact = RESEARCH / "selective_rotation_allocations_v1.json"
    rotation = json.loads(rotation_artifact.read_text())
    rotation_panel = rotation["panels"]["corrected_nifty500"]
    assert result["context_sha256"] == rotation_panel["context_sha256"]
    assert result["data_content_sha256"] == rotation_panel["data_content_sha256"]
    for cost in ("25", "50"):
        assert result["baseline_parity"][cost]["passed"] is True
    standard = result["baseline_replay_metrics"]["25"]
    stress = result["baseline_replay_metrics"]["50"]
    assert abs(standard["ending_equity_inr"] - 5_223_817.06) <= 0.01
    assert round(standard["net_cagr_pct"], 4) == 14.8326
    assert round(standard["win_rate_pct"], 4) == 46.6914
    assert round(standard["max_drawdown_pct"], 4) == 26.1853
    assert abs(stress["ending_equity_inr"] - 4_056_376.85) <= 0.01
    assert round(stress["net_cagr_pct"], 4) == 12.4283
    assert round(stress["win_rate_pct"], 4) == 44.7094
    # Phase 0
    phase0 = result["phase0"]
    assert phase0["scans"]["sessions"] == 2961
    assert phase0["scans"]["valid_scans"] + phase0["scans"]["unknown_scans"] == 2961
    assert (
        sum(phase0["scans"]["shortlist_size_counts"].values())
        == phase0["scans"]["valid_scans"]
    )
    full = phase0["full_shortlist_starts"]
    assert (
        full["complete_three_scan_windows"]
        + full["censored_end_of_sample"]
        + full["censored_unknown_scan"]
        == full["valid_full_starts"]
    )
    exact = phase0["exact_10_to_0_0_0"]
    if exact["numerator"] == 0:
        assert phase0["all_cash_replay"]["status"] == "NOT_RUN_ZERO_EXACT_STARTS"
        assert phase0["first_basket_matched_comparison"]["observations"] == 0
    else:
        assert len(exact["dates"]) == exact["numerator"]
        assert sum(exact["by_year"].values()) == exact["numerator"]
    controls = result["reference_controls"]
    assert controls
    assert len(controls["source_sha256"]) == 64
    assert (
        hashlib.sha256((RESEARCH / controls["source"]).read_bytes()).hexdigest()
        == controls["source_sha256"]
    )
    assert controls["accounts"]
    streak_ref = result["rotation_qualification_streak_reference"]
    assert (
        hashlib.sha256((RESEARCH / streak_ref["source"]).read_bytes()).hexdigest()
        == streak_ref["source_sha256"]
    )
    assert result["scanner_funnel_totals"]["selected_shortlist"] > 0
    # Phase 1
    phase1 = result["phase1"]
    for group in (
        "final_shortlist",
        "next_10_eligible_alternatives",
        "raw_rank_1_10",
        "raw_rank_11_20",
        "raw_rank_21_50",
        "raw_industry_displaced_top50",
    ):
        for cost in ("25", "50"):
            for horizon in ("5", "10", "20"):
                stats = phase1["groups"][group][cost][horizon]
                assert sum(stats["status_counts"].values()) > 0 or group.endswith(
                    "top50"
                )
                if stats["observations"]:
                    assert math.isfinite(stats["mean_return_pct"])
                    assert 0 <= stats["win_rate_pct"] <= 100
                    assert (
                        stats["worst_5pct_mean_return_pct"] <= stats["mean_return_pct"]
                    )
                    assert 0 <= stats["partial_fill_pct"] <= 100
                    assert stats["distinct_issuers"] >= 1
                    assert stats["distinct_issuers"] <= stats["distinct_symbols"]
                    assert 0 <= stats["observations_from_repeat_issuers_pct"] <= 100
    final20 = phase1["groups"]["final_shortlist"]["25"]["20"]
    assert final20["observations"] > 0
    assert "non_overlapping" in final20
    assert set(phase1["final_shortlist_new_vs_addition"]["25"]["20"]) == {
        "new_entry",
        "addition",
    }
    assert set(phase1["matched_industry_liquidity"]) == {"25", "50"}
    # Monthly attribution exact reconciliation
    for block in result["monthly_attribution"].values():
        assert block["months"]
        assert (
            sum(sum(row["missed_order_counts"].values()) for row in block["months"]) > 0
        )
        for row in block["months"]:
            assert abs(row["residual_inr"]) <= 0.05
            assert (
                abs(
                    row["nav_change_inr"]
                    - (
                        row["existing_holdings_component_inr"]
                        + row["new_purchases_component_inr"]
                        - row["fees_inr"]
                    )
                )
                <= 0.05
            )
    for cost in ("25", "50"):
        wl = result["winner_loser_conditions"][cost]
        assert wl["all"]["trips"] > 0
        assert wl["all"]["trips"] == (wl["winners"]["trips"] + wl["losers"]["trips"])
        assert wl["all"]["entry_regime_counts"]
        assert wl["all"]["exit_close_above_sma200_pct"] is not None
        assert wl["all"]["entry_raw_rank_median"] is not None
    assert set(result["filter_discard_audit"]) == set(
        result["experimental_scanner_arms"]
    )
    for arm, audit in result["filter_discard_audit"].items():
        assert audit["counts"].get("baseline_shortlist_trips", 0) > 0, arm
    # Evening record coverage
    evening = result["evening_records"]
    assert len(evening) == 2961
    assert sum(1 for row in evening if row["valid"]) == phase0["scans"]["valid_scans"]
    for row in evening[:25]:
        assert "raw_ranking" in row and "shortlist" in row
        assert "holdings_at_close" in row
        assert "review_orders" in row and "executed_fills" in row
        assert "missed_entries" in row
    # Experimental arms and four accounts
    assert set(result["experimental_scanner_arms"]) == {
        "E1_trend_gate_removed",
        "E2_absolute_rank_only",
        "E3_median_block_strength_rank",
        "E4_volume_confirmation_gate",
    }
    assert set(result["portfolio_experiments"]) == set(
        result["experimental_scanner_arms"]
    )
    for arm, block in result["experimental_scanner_arms"].items():
        assert block["valid_full_shortlist_evenings"] >= 100, arm
        assert (
            block["criteria"]["valid_full_shortlist_evenings"]
            == block["valid_full_shortlist_evenings"]
        )
        assert block["criteria"]["minimum_100_evenings_met"] is True
    for block in result["portfolio_experiments"].values():
        for cost in ("25", "50"):
            accounts = block["accounts"][cost]
            assert set(accounts) == {
                "original",
                "sizing_only_E5",
                "signal_only",
                "signal_plus_sizing",
            }
            for label, row in accounts.items():
                if row.get("status") == "BLOCKED":
                    assert row["reason"]
                    continue
                assert row["reconciliation"]["monthly"] is True
                assert row["reconciliation"]["annual"] is True
                assert len(row["nav_sha256"]) == 64
                assert len(row["fills_sha256"]) == 64
                for field in (
                    "expectancy_per_trade_inr",
                    "turnover_inr",
                    "fees_inr",
                    "mean_exposure_pct",
                    "sessions_95_100_pct",
                    "maximum_company_concentration_pct",
                    "performance_excluding_2021",
                    "rolling_returns",
                    "top_drawdown_episodes",
                ):
                    assert field in row, (field, cost, label)
    # Provenance/current fingerprints
    metadata = evidence["metadata"]
    fingerprints = metadata["source_fingerprints"]
    expected = set(selection_cli.expected_source_files())
    assert expected.issubset(fingerprints)
    for name, digest in fingerprints.items():
        path = RESEARCH / name
        assert path.is_file(), name
        assert digest == hashlib.sha256(path.read_bytes()).hexdigest(), name
    recorded = metadata["recorded_partial_source_fingerprints"]["corrected"]
    assert expected.issubset(recorded)
    for name in expected:
        assert recorded[name] == fingerprints[name]
    assert len(metadata["input_partials"]["corrected"]["sha256"]) == 64


def test_stock_selection_csv_and_markdown_agree_with_json() -> None:
    evidence = _load()
    result = evidence["result"]
    for name in (
        "stock_selection_research_v1.md",
        "stock_selection_phase0_summary.csv",
        "stock_selection_shortlist_sizes.csv",
        "stock_selection_evening_records.csv",
        "stock_selection_phase1_cohorts.csv",
        "stock_selection_experimental_arms.csv",
        "stock_selection_experiment_accounts.csv",
        "stock_selection_monthly_attribution.csv",
        "stock_selection_winner_loser_conditions.csv",
        "stock_selection_filter_discard.csv",
    ):
        path = RESEARCH / name
        assert path.is_file() and path.stat().st_size > 0, name
    with (RESEARCH / "stock_selection_evening_records.csv").open() as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 2961
    assert rows[0]["day"] == result["evening_records"][0]["day"]
    with (RESEARCH / "stock_selection_experiment_accounts.csv").open() as stream:
        accounts = list(csv.DictReader(stream))
    assert accounts
    assert {row["arm"] for row in accounts} == set(result["experimental_scanner_arms"])
    markdown = (RESEARCH / "stock_selection_research_v1.md").read_text()
    for text in (
        "Phase 0 — how often does a full shortlist precede 3 empty sessions?",
        "Phase 1 — does the current scanner select the better stocks?",
        "Next experiments — frozen single-change arms, sizing and four accounts",
        "Company and sector fundamentals evidence gap",
        "No experimental arm is promoted",
    ):
        assert text in markdown
    for disclosure in (
        "partial 2026",
        "static October 2026 Industry",
        "handbook",
    ):
        assert disclosure.lower() in markdown.lower()
