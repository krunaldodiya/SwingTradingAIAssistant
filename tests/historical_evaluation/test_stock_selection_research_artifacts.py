from __future__ import annotations

import copy
import csv
import hashlib
import json
import math
from pathlib import Path

import run_stock_selection_research as selection_cli

ROOT = Path(__file__).resolve().parents[2]
RESEARCH = ROOT / "research" / "rotation_challenger"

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
    for account_key in (
        "rank-first-daily@0",
        "rank-first-daily@25",
        "selective-sizing-rotating@0",
        "selective-sizing-rotating@25",
        "selective-sizing-pooled@0",
        "selective-sizing-pooled@25",
    ):
        account = controls["accounts"][account_key]
        assert len(account["nav_sha256"]) == 64
        assert len(account["fills_sha256"]) == 64
    v3_v4_pins = controls["v3_v4_source_sha256"]
    assert set(v3_v4_pins) == {
        "fixed_all_profiles.json",
        "swing-growth-v3.json",
        "swing-growth-v4.json",
    }
    for name, digest in v3_v4_pins.items():
        assert hashlib.sha256((RESEARCH / name).read_bytes()).hexdigest() == digest
    streak_ref = result["rotation_qualification_streak_reference"]
    assert streak_ref["source"] == "selective_rotation_allocations_v1.json"
    assert (
        hashlib.sha256((RESEARCH / streak_ref["source"]).read_bytes()).hexdigest()
        == streak_ref["source_sha256"]
    )
    rotation = json.loads((RESEARCH / streak_ref["source"]).read_text())
    streak_payload = {
        panel_id: rotation["panels"][panel_id]["qualification_streaks"]
        for panel_id in sorted(rotation["panels"])
    }
    expected_streak_digest = hashlib.sha256(
        json.dumps(
            streak_payload, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode()
    ).hexdigest()
    assert streak_ref["streak_buckets_sha256"] == expected_streak_digest
    funnel = result["scanner_funnel_totals"]
    assert funnel["selected_shortlist"] > 0
    assert funnel["beyond_ten_name_shortlist"] > 0
    assert (
        funnel["missing_classification"]
        + funnel["industry_cap_excluded"]
        + funnel["beyond_ten_name_shortlist"]
        + funnel["selected_shortlist"]
        == funnel["eligible_pool"]
    )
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
                    assert stats["evenings"] >= 1
                    assert stats["observations"] >= stats["evenings"]
                    assert (
                        abs(
                            stats["average_observations_per_evening"]
                            - stats["observations"] / stats["evenings"]
                        )
                        < 1e-9
                    )
                    filled_entries = stats["filled_entry_observations"]
                    assert filled_entries >= stats["observations"]
                    assert 0 <= stats["partial_fill_entries"] <= filled_entries
                    assert (
                        stats["partial_fill_observations"]
                        == stats["partial_fill_entries"]
                    )
                    expected_partial_pct = (
                        100.0 * stats["partial_fill_entries"] / filled_entries
                        if filled_entries
                        else None
                    )
                    if expected_partial_pct is None:
                        assert stats["partial_fill_pct"] is None
                    else:
                        assert (
                            abs(stats["partial_fill_pct"] - expected_partial_pct) < 1e-9
                        )
                    assert (
                        0
                        <= stats["reservation_below_close_target_entries"]
                        <= filled_entries
                    )
                    assert 0 <= stats["reservation_below_close_target_pct"] <= 100
                    assert stats["distinct_issuers"] >= 1
                    assert stats["distinct_issuers"] <= stats["distinct_symbols"]
                    assert 0 <= stats["observations_from_repeat_issuers_pct"] <= 100
                    assert 2026 in {int(year) for year in stats["by_year"]}
                    assert stats["by_year"]["2026"]["partial_2026"] is True
                    non_overlap = stats["non_overlapping"]
                    assert non_overlap["window_trials"] >= 1
                    assert (
                        non_overlap["status_counts"].get("observed", 0)
                        == non_overlap["observations"]
                    )
    final20 = phase1["groups"]["final_shortlist"]["25"]["20"]
    assert final20["observations"] > 0
    assert "non_overlapping" in final20
    assert set(phase1["final_shortlist_new_vs_addition"]["25"]["20"]) == {
        "new_entry",
        "addition",
    }
    assert set(phase1["matched_industry_liquidity"]) == {"25", "50"}
    for cost_block in phase1["matched_industry_liquidity"].values():
        for horizon_row in cost_block.values():
            assert horizon_row["matched_distinct_cells"] >= 1
            assert (
                horizon_row["matched_distinct_cells"]
                <= horizon_row["matched_evenings"]
                <= horizon_row["matched_cell_days"]
            )
            assert (
                0
                <= horizon_row["cells_final_ahead"]
                <= horizon_row["matched_distinct_cells"]
            )
            assert (
                0
                <= horizon_row["cell_days_final_ahead"]
                <= horizon_row["matched_cell_days"]
            )
            assert horizon_row["mean_final_minus_next_pp"] is not None
            assert horizon_row["cell_equal_weight_mean_final_minus_next_pp"] is not None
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
        assert "next_open_fills" in row and "next_session" in row
        assert "missed_entries" in row and "censored_entries" in row
    assert evening[1]["executed_fills"] == evening[0]["next_open_fills"]
    assert evening[0]["review_orders"]
    assert evening[0]["next_open_fills"]
    last_evening = evening[-1]
    assert last_evening["next_session"] is None
    assert last_evening["next_open_fills"] == []
    assert last_evening["missed_entries"] == []
    assert last_evening["censored_entries"]
    assert all(
        row["status"] == "censored_end_of_sample"
        for row in last_evening["censored_entries"]
    )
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
    assert len(expected) == 78
    assert set(fingerprints) == expected
    current = selection_cli.source_fingerprints()
    for name, digest in fingerprints.items():
        path = RESEARCH / name
        assert path.is_file(), name
        assert len(digest) == 64 and all(ch in "0123456789abcdef" for ch in digest)
        if name not in _ADDITIVE_REPORTING_FILES:
            assert digest == hashlib.sha256(path.read_bytes()).hexdigest(), name
            assert digest == current[name], name
    recorded = metadata["recorded_partial_source_fingerprints"]["corrected"]
    assert set(recorded) == expected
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
        "21 December 2026 IST",
        "827",
        "302 of 123,930",
        "1,037",
        "evening-weighted",
        "reservation below the naive close-price target",
    ):
        assert disclosure.lower() in markdown.lower()
    with (RESEARCH / "stock_selection_evening_records.csv").open() as stream:
        reader = csv.DictReader(stream)
        assert reader.fieldnames is not None
        assert "next_open_fills_json" in reader.fieldnames
        assert "censored_entries_json" in reader.fieldnames
    with (RESEARCH / "stock_selection_shortlist_sizes.csv").open() as stream:
        size_rows = list(csv.DictReader(stream))
    assert any(
        row["year"] == "2026" and row["partial_2026"] == "True" for row in size_rows
    )


def test_retained_evidence_validation_rejects_tampered_accounts_and_panel() -> None:
    evidence = _load()
    result = evidence["result"]
    selection_cli.validate_retained_evidence_links(result)
    tampered_accounts = copy.deepcopy(result)
    tampered_accounts["reference_controls"]["accounts"]["rank-first-daily@0"][
        "nav_sha256"
    ] = "0" * 64
    try:
        selection_cli.validate_retained_evidence_links(tampered_accounts)
    except ValueError as exc:
        assert "reference controls" in str(exc)
    else:
        raise AssertionError("tampered reference account was accepted")
    tampered_streak = copy.deepcopy(result)
    tampered_streak["rotation_qualification_streak_reference"]["panels"] = []
    try:
        selection_cli.validate_retained_evidence_links(tampered_streak)
    except ValueError as exc:
        assert "streak" in str(exc)
    else:
        raise AssertionError("tampered qualification-streak reference was accepted")
    tampered_panel = copy.deepcopy(result)
    tampered_panel["context_sha256"] = "0" * 64
    try:
        selection_cli.validate_retained_evidence_links(tampered_panel)
    except ValueError as exc:
        assert "context_sha256" in str(exc)
    else:
        raise AssertionError("tampered panel context hash was accepted")
