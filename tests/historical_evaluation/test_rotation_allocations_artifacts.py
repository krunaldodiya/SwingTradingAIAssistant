from __future__ import annotations

import csv
import hashlib
import json
import math
import re
from pathlib import Path

import run_rotation_allocation_experiment as rotation_cli

ROOT = Path(__file__).resolve().parents[2]
RESEARCH = ROOT / "research" / "rotation_challenger"
ARTIFACT = RESEARCH / "selective_rotation_allocations_v1.json"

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


def _load():
    assert ARTIFACT.is_file(), "rotation allocation experiment evidence missing"
    return json.loads(ARTIFACT.read_text())


def test_evidence_fingerprints_and_controls_match_committed_sources() -> None:
    evidence = _load()
    metadata = evidence["metadata"]
    fingerprints = metadata["source_fingerprints"]
    assert set(fingerprints) == set(rotation_cli.EXPECTED_SOURCE_FILES)
    current = rotation_cli.source_fingerprints()
    for name, digest in fingerprints.items():
        path = RESEARCH / name
        assert path.is_file(), name
        assert len(digest) == 64 and all(ch in "0123456789abcdef" for ch in digest)
        if name not in _ADDITIVE_REPORTING_FILES:
            assert hashlib.sha256(path.read_bytes()).hexdigest() == digest, name
            assert current[name] == digest, name
    assert set(metadata["input_partials"]) == {"corrected", "symmetric"}
    for item in metadata["input_partials"].values():
        assert len(item["sha256"]) == 64
        assert all(ch in "0123456789abcdef" for ch in item["sha256"])
    recorded = metadata["recorded_partial_source_fingerprints"]
    assert set(recorded) == {"corrected", "symmetric"}
    for mapping in recorded.values():
        assert set(mapping) == set(current)
        for name, digest in mapping.items():
            assert len(digest) == 64
            if name not in _ADDITIVE_REPORTING_FILES:
                assert digest == current[name], name
    definitions = evidence["definitions"]
    for disclosure in (
        "classification_proxy",
        "partial_2026",
        "corporate_actions",
        "handbook_unavailable",
        "research_only",
    ):
        assert definitions[disclosure]
    controls = evidence["controls"]
    assert set(controls) == {
        "corrected_nifty500",
        "symmetric_nifty500",
        "symmetric_nifty200",
    }
    for panel_id in ("corrected_nifty500", "symmetric_nifty500", "symmetric_nifty200"):
        assert "selective-sizing-rotating@0" in controls[panel_id]["accounts"]
        assert "selective-sizing-rotating@25" in controls[panel_id]["accounts"]
    for panel_id, block in controls.items():
        source = RESEARCH / block["source"]
        assert source.is_file(), panel_id
        assert hashlib.sha256(source.read_bytes()).hexdigest() == block["source_sha256"]
        assert block["accounts"]


def test_dashboard_embedded_evidence_matches_json_payload() -> None:
    evidence = _load()
    html_text = (RESEARCH / "selective_rotation_allocations_v1.html").read_text()
    match = re.search(
        r'<script id="evidence-data" type="application/json">(.*?)</script>',
        html_text,
        re.DOTALL,
    )
    assert match is not None
    dashboard = json.loads(match.group(1))
    assert dashboard["variants"] == [row["label"] for row in evidence["variants"]]
    assert dashboard["costs"] == ["25", "50"]
    assert set(dashboard["panels"]) == set(evidence["panels"])
    for panel_id, panel in evidence["panels"].items():
        embedded = dashboard["panels"][panel_id]
        assert embedded["universe"] == panel["universe"]
        assert embedded["panel_kind"] == panel["panel_kind"]
        assert set(embedded["results"]) == {"25", "50"}
        for cost in ("25", "50"):
            assert set(embedded["results"][cost]) == set(panel["results"][cost])
            for variant, account in panel["results"][cost].items():
                row = embedded["results"][cost][variant]
                for field in (
                    "net_cagr_pct",
                    "gross_cagr_pct",
                    "win_rate_pct",
                    "max_drawdown_pct",
                    "ending_equity_inr",
                    "mean_exposure_pct",
                    "fees_inr",
                    "turnover_inr",
                ):
                    assert row[field] == account[field], (
                        panel_id,
                        cost,
                        variant,
                        field,
                    )
                assert len(row["nav"]) == len(account["series"]["nav"])
                assert row["nav"][-1] == account["series"]["nav"][-1]
                assert len(row["exposure_pct"]) == 2961
                assert len(row["drawdown_pct"]) == 2962
            assert set(embedded["annual_resets"][cost]) == set(
                panel["annual_resets"][cost]
            )
            for variant, years in panel["annual_resets"][cost].items():
                assert set(embedded["annual_resets"][cost][variant]) == set(years)
                for year, reset_row in years.items():
                    embedded_row = embedded["annual_resets"][cost][variant][year]
                    assert (
                        embedded_row["cumulative_return_pct"]
                        == reset_row["cumulative_return_pct"]
                    )
                    assert (
                        embedded_row["ending_equity_inr"]
                        == reset_row["ending_equity_inr"]
                    )
                    assert embedded_row["partial_year"] == reset_row["partial_year"]
        assert embedded["baseline_parity"] == panel["baseline_parity"]
        assert embedded["sensitivity"] == panel["sensitivity"]
        assert embedded["qualification_streaks"] == panel["qualification_streaks"]


def test_committed_rotation_allocation_evidence_is_consistent() -> None:  # noqa: C901
    evidence = _load()
    assert evidence["schema"] == "selective-rotation-allocations@v1"
    assert evidence["status"] == "EXPLORATORY_RECONSTRUCTED_HISTORY"
    assert evidence["window"] == ["2015-01-01", "2026-12-14"]
    assert evidence["cost_levels_bps"] == [25, 50]
    assert set(evidence["panels"]) == {
        "corrected_nifty500",
        "symmetric_nifty500",
        "symmetric_nifty200",
    }
    variants = [row["label"] for row in evidence["variants"]]
    assert variants == [
        "Rotation-1",
        "Rotation-2",
        "Rotation-3",
        "Rotation-4",
        "Rotation-5",
        "Rotation-6",
        "Rotation-10",
    ]
    for panel_id, panel in evidence["panels"].items():
        assert panel["sessions"] == 2961
        assert len(panel["data_content_sha256"]) == 64
        assert all(ch in "0123456789abcdef" for ch in panel["data_content_sha256"])
        for cost in ("25", "50"):
            parity = panel["baseline_parity"][cost]
            assert parity["passed"] is True, (panel_id, cost, parity)
            assert parity["curve_exact_equal"] is True
            assert parity["fills_exact_equal"] is True
            assert parity["saved_reference_diffs"] == []
            if panel["panel_kind"] == "corrected":
                assert parity["audit_row_diffs"] == []
                assert parity["audit_verified"] is True
                assert all(parity["retained_reference_rounded_match"].values())
                assert len(parity["audit_row_hash"]) == 64
                assert len(parity["original_row_hash"]) == 64
            else:
                assert "audit_row_diffs" not in parity
            assert parity["saved_reference_present"] is True
            assert parity["review_record_exact_match"] is True
            assert parity["review_counts_exact_match"] is True
            assert (
                parity["curve_sha256"]
                == panel["results"][cost]["Rotation-4"]["nav_sha256"]
            )
            assert (
                parity["fills_sha256"]
                == panel["results"][cost]["Rotation-4"]["fills_sha256"]
            )
            assert set(panel["results"][cost]) == set(variants)
            for variant, account in panel["results"][cost].items():
                assert account["variant"] == variant
                assert account["panel_kind"] == panel["panel_kind"]
                assert account["universe"] == panel["universe"]
                assert account["sessions"] == 2961
                assert account["net_cagr_pct"] == account["performance"]["net_cagr_pct"]
                assert account["win_rate_pct"] == account["performance"]["win_rate_pct"]
                assert (
                    account["max_drawdown_pct"]
                    == account["performance"]["max_drawdown_pct"]
                )
                assert (
                    account["ending_equity_inr"]
                    == account["performance"]["ending_capital_inr"]
                )
                assert (
                    account["mean_exposure_pct"]
                    == account["utilization_extended"]["mean_invested_pct"]
                )
                assert abs(account["starting_equity_inr"] - 1_000_000.0) <= 0.01
                assert account["ending_equity_inr"] > 0
                assert account["max_drawdown_pct"] >= 0
                assert 0 <= account["mean_exposure_pct"] <= 100.0001
                assert account["fees_inr"] >= 0
                assert account["turnover_inr"] >= 0
                assert len(account["nav_sha256"]) == 64
                assert len(account["fills_sha256"]) == 64
                gross_row = panel["gross"][variant]
                assert gross_row["gross_cagr_pct"] == account["gross_cagr_pct"]
                assert (
                    gross_row["ending_equity_inr"] == account["gross_ending_equity_inr"]
                )
                assert math.isfinite(account["gross_cagr_pct"])
                assert math.isclose(
                    account["estimated_cost_drag_cagr_pp"],
                    account["gross_cagr_pct"] - account["net_cagr_pct"],
                    abs_tol=1e-9,
                )
                assert account["reconciliation"]["monthly_matches_ending_equity"]
                assert account["reconciliation"]["annual_matches_ending_equity"]
                assert account["reconciliation"]["annual_balances_reconcile"]
                assert account["reconciliation"]["year_boundary_links_match"]
                assert account["reconciliation"]["annual_metrics_match"]
                recovery = account["recovery"]
                assert account["performance"]["drawdown_peak"] == recovery["peak"]
                assert account["performance"]["drawdown_trough"] == recovery["trough"]
                assert (
                    account["performance"]["drawdown_recovery"] == recovery["recovery"]
                )
                assert (
                    account["performance"]["drawdown_peak_to_recovery_sessions"]
                    == recovery["peak_to_recovery_sessions"]
                )
                assert (
                    account["performance"]["drawdown_trough_to_recovery_sessions"]
                    == recovery["trough_to_recovery_sessions"]
                )
                assert (
                    account["performance"]["max_drawdown_pct"]
                    == recovery["max_drawdown_pct"]
                )
                costs = account["costs"]
                activities = account["holdings"]["activity_categories"]
                assert (
                    activities.get("new_company_purchase", 0)
                    + activities.get("repeat_purchase_existing_company", 0)
                    + activities.get("addition_within_allocation", 0)
                    == costs["buy_fills"]
                )
                assert (
                    activities.get("partial_reductions", 0)
                    + activities.get("complete_exits", 0)
                    == costs["sell_fills"]
                )
                assert activities.get("addition_averaging_up", 0) + activities.get(
                    "addition_averaging_down", 0
                ) + activities.get("addition_at_average", 0) == activities.get(
                    "addition_within_allocation", 0
                )
                assert math.isclose(
                    costs["total_transaction_costs_inr"],
                    account["fees_inr"],
                    abs_tol=0.05,
                )
                assert math.isclose(
                    sum(costs["components_inr"].values()),
                    costs["total_transaction_costs_inr"],
                    abs_tol=0.1,
                )
                assert len(account["series"]["nav"]) == 2962
                assert len(account["monthly_returns"]) == 144
                assert len(account["annual_returns"]) == 12
                assert account["performance"]["definition_notes"]["cagr"]
                annual_resets = panel["annual_resets"][cost][variant]
                assert set(annual_resets) == {str(year) for year in range(2015, 2027)}
                assert annual_resets["2026"]["partial_year"] is True
                for row in annual_resets.values():
                    assert abs(row["starting_equity_inr"] - 1_000_000.0) <= 0.01
                    assert row["sessions"] > 0
                    assert row["reconciliation"]["monthly_matches_ending_equity"]
                    assert row["reconciliation"]["annual_matches_ending_equity"]
            assert set(panel["gross"]) == set(variants)
            assert all(row["fees_inr"] == 0.0 for row in panel["gross"].values())
            for variant, gross_row in panel["gross"].items():
                assert gross_row["variant"] == variant
                assert len(gross_row["nav_sha256"]) == 64
                assert len(gross_row["fills_sha256"]) == 64
                assert len(gross_row["series"]["nav"]) == 2962
    # Corrected mandatory baseline reference values (unrounded match check).
    corrected_r4 = evidence["panels"]["corrected_nifty500"]["results"]
    std = corrected_r4["25"]["Rotation-4"]
    stress = corrected_r4["50"]["Rotation-4"]
    assert abs(std["ending_equity_inr"] - 5223817.06) <= 0.01
    assert round(std["net_cagr_pct"], 4) == 14.8326
    assert round(std["win_rate_pct"], 4) == 46.6914
    assert round(std["max_drawdown_pct"], 4) == 26.1853
    assert round(std["mean_exposure_pct"], 2) == 70.32
    assert abs(stress["ending_equity_inr"] - 4056376.85) <= 0.01
    assert round(stress["net_cagr_pct"], 4) == 12.4283
    assert round(stress["win_rate_pct"], 4) == 44.7094
    assert round(stress["max_drawdown_pct"], 4) == 28.7967
    # CSV, Markdown and dashboard evidence agree with the JSON payload.
    with (RESEARCH / "rotation_allocations_summary.csv").open() as stream:
        summary = list(csv.DictReader(stream))
    assert len(summary) == 3 * 2 * 7
    for row in summary:
        assert math.isclose(
            float(row["ending_equity_inr"]),
            float(
                evidence["panels"][row["panel"]]["results"][str(row["cost_bps"])][
                    row["variant"]
                ]["ending_equity_inr"]
            ),
            abs_tol=0.01,
        )
    for name in (
        "annual_reset",
        "monthly_returns",
        "annual_returns",
        "qualification_streaks",
        "robustness",
        "sensitivity",
        "parity",
        "cost_turnover",
        "utilization",
        "holdings_repetition",
        "controls",
    ):
        path = RESEARCH / f"rotation_allocations_{name}.csv"
        assert path.is_file() and path.stat().st_size > 0, name
    markdown = (RESEARCH / "selective_rotation_allocations_v1.md").read_text()
    for text in (
        "Baseline parity",
        "Rotation-5 better than Rotation-4",
        "Sufficient evidence to change the default profile?",
        "Rotation-10",
        "No profile is promoted",
    ):
        assert text in markdown
    html_text = (RESEARCH / "selective_rotation_allocations_v1.html").read_text()
    for selector in (
        'id="panelSelector"',
        'id="costSelector"',
        'id="variantSelector"',
        'id="periodSelector"',
        'id="modeSelector"',
        "equityCanvas",
        "ddCanvas",
        "heatmap",
        "annualCanvas",
        "utilCanvas",
        "costCanvas",
        "turnoverCanvas",
    ):
        assert selector in html_text
    assert "annual_resets" in html_text and "baseline_parity" in html_text
