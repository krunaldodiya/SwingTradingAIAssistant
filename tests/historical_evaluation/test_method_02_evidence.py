"""Preserved METHOD-02 aggregate evidence contract (Issue #654)."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

import pytest

from swing_trading_ai_assistant.historical_evaluation import (
    research_profiles as profiles,
)

profiles._ensure_repo_imports()

import reference_parity_runner as parity_runner  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
RESEARCH = ROOT / "research" / "rotation_challenger"
ARTIFACT = RESEARCH / "method_02_v1.json"
REPORT = RESEARCH / "method_02_v1.md"

EXPECTED_ARTIFACT_SHA256 = (
    "fb3ff0629724e7f27474cebb5fd7d463ddfd1acc14f82fb4a03fee35e39dfb84"
)
PRIVATE_MARKERS = (
    "/home/",
    "krunaldodiya",
    "SwingTradingAIAssistantData",
)
SENSITIVE_FIELD_MARKERS = (
    "client_code",
    "clientcode",
    "account_id",
    "api_key",
    "password",
    "secret",
)


def _load() -> dict[str, Any]:
    assert ARTIFACT.is_file(), "METHOD-02 retained aggregate artifact missing"
    raw = ARTIFACT.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == EXPECTED_ARTIFACT_SHA256
    parsed = json.loads(raw)
    assert isinstance(parsed, dict)
    return parsed


def _assert_close(actual: float, expected: float, *, tolerance: float = 1e-6) -> None:
    assert actual == pytest.approx(expected, rel=0.0, abs=tolerance)


def test_preserved_artifact_is_sanitized_and_records_original_provenance() -> None:
    payload = _load()
    raw = ARTIFACT.read_text(encoding="utf-8")
    assert ARTIFACT.stat().st_mode & 0o777 == 0o644
    assert REPORT.is_file()
    assert REPORT.stat().st_mode & 0o777 == 0o644
    report = REPORT.read_text(encoding="utf-8")

    for text in (raw, report):
        for marker in PRIVATE_MARKERS:
            assert marker not in text
        lowered = text.lower()
        for marker in SENSITIVE_FIELD_MARKERS:
            assert marker not in lowered

    assert payload["schema"] == "method-02-churn-twin-audit@v1"
    assert payload["issue"] == 654
    assert payload["diagnostic_only"] is True
    assert payload["read_only"] is True
    assert payload["repo_clean"] is True
    assert payload["repo_head"] == "d80de669f4f0e2978a5bec642bacd25164fe5805"
    assert payload["generated_at_utc"] == "2026-12-30T05:06:03.481893+00:00"
    assert payload["window"] == {
        "start": "2015-01-01",
        "end": "2026-12-14",
        "sessions": 2961,
    }
    verification = json.loads(
        (RESEARCH / "backtest_performance_verification_v1.json").read_text()
    )
    assert payload["context"]["context_sha256"] == verification["context_sha256"]
    assert payload["context"]["data_sha256"] == verification["data_content_sha256"]
    assert payload["source_artifact_sha256"] == {
        "snapshot_parquet": (
            "587608f976d413b3b5c13073f28ce89da2c338fe6571df1a5711f3595af357de"
        ),
        "snapshot_meta": (
            "91bd35c115d4f06c34e2c250a0831548be220aaeac89118bb72d53d9ccb57a2a"
        ),
        "reference_script": (
            "77322bb16e85a31f1bb36cc506365fdee7cddf4fa4117a7ef6783af9e4ab6f84"
        ),
        "reference_json": (
            "ed57faf7a03ebac7f1f90f1faf2a9c7233b82b83fd16657672726066e007a8b6"
        ),
    }
    for digest in payload["source_artifact_sha256"].values():
        assert re.fullmatch(r"[0-9a-f]{64}", digest)
    assert EXPECTED_ARTIFACT_SHA256 in report
    assert "Explicit reproducibility limit" in report
    assert "Approximate fast engine vs exact control" in report
    assert "Exploratory only; no promotion" in report
    assert "13.204371" in report
    assert "333,016,309.969310" in report
    assert "not reconstructed in retained artifact" in report


def test_exact_controls_match_repository_parity_hashes_and_retained_values() -> None:
    payload = _load()
    assert payload["parity_all_passed"] is True
    expected_metrics = {
        "25": {
            "ending_equity_inr": 6003607.614709,
            "net_pnl_inr": 5003607.614709,
            "cagr_pct": 16.17703,
            "max_dd_pct": 26.071724,
            "peak": "2015-08-19",
            "trough": "2016-06-24",
            "recovery": "2017-04-25",
            "peak_to_recovery_sessions": 413,
            "fees_inr": 846527.565291,
            "turnover_inr": 435438337.489999,
            "fee_bps_per_turnover": 19.440814,
            "fills": 12016,
        },
        "50": {
            "ending_equity_inr": 4896749.822832,
            "net_pnl_inr": 3896749.822832,
            "cagr_pct": 14.21317,
            "max_dd_pct": 27.338316,
            "peak": "2015-08-19",
            "trough": "2016-06-24",
            "recovery": "2017-05-15",
            "peak_to_recovery_sessions": 426,
            "fees_inr": 1244243.027168,
            "turnover_inr": 375650704.22,
            "fee_bps_per_turnover": 33.12234,
            "fills": 11989,
        },
    }
    for cost in ("25", "50"):
        parity = payload["parity"][cost]
        expected = parity_runner.DEFAULT_EXPECTED_CONTROLS["NOVOL25_RETAIN"][cost]
        assert parity["nav_sha256_expected"] == expected["nav_sha256"]
        assert parity["fills_sha256_expected"] == expected["fills_sha256"]
        assert parity["nav_sha256_observed"] == expected["nav_sha256"]
        assert parity["fills_sha256_observed"] == expected["fills_sha256"]
        assert parity["nav_sha256_pass"] is True
        assert parity["fills_sha256_pass"] is True
        assert parity["pass"] is True
        block = payload["exact_controls"][cost]
        assert block["safe_mask_excluded_count"] == 137
        metrics = block["metrics"]
        expected_block = expected_metrics[cost]
        for key in ("peak", "trough", "recovery"):
            assert metrics[key] == expected_block[key]
        for key in (
            "ending_equity_inr",
            "net_pnl_inr",
            "cagr_pct",
            "max_dd_pct",
            "fees_inr",
            "turnover_inr",
            "fee_bps_per_turnover",
        ):
            _assert_close(metrics[key], expected_block[key])
        assert metrics["fills"] == expected_block["fills"]
        assert (
            metrics["peak_to_recovery_sessions"]
            == expected_block["peak_to_recovery_sessions"]
        )

    gross = payload["exact_gross_control"]
    assert gross["peak"] == "2015-08-19"
    assert gross["trough"] == "2016-06-24"
    assert gross["recovery"] == "2016-10-20"
    assert gross["peak_to_recovery_sessions"] == 286
    assert gross["fills"] == 12079
    _assert_close(gross["ending_equity_inr"], 9080195.59)
    _assert_close(gross["net_pnl_inr"], 8080195.59)
    _assert_close(gross["cagr_pct"], 20.26857)
    _assert_close(gross["max_dd_pct"], 23.345577)
    _assert_close(gross["fees_inr"], 0.0)
    _assert_close(gross["turnover_inr"], 592278278.129996)


def test_fast_vs_exact_discrepancies_and_schedule_limits_are_preserved() -> None:
    payload = _load()
    validation = payload["fast_engine_validation"]
    expected = {
        "cost_25_bps": {
            "exact_cagr_pct": 16.17703,
            "fast_cagr_pct": 15.434132,
            "cagr_diff_pp": -0.742898,
            "exact_turnover_inr": 435438337.489999,
            "fast_turnover_inr": 389471362.788446,
            "turnover_ratio_fast_over_exact": 0.89443517,
            "exact_fees_inr": 846527.565291,
            "fast_fees_inr": 757164.025548,
            "fees_diff_inr": -89363.539743,
            "exact_mean_exposure_pct": 71.573721,
            "fast_mean_exposure_pct": 75.381845,
            "mean_exposure_diff_pp": 3.808124,
            "daily_return_correlation": 0.98061978,
            "annualized_tracking_error_pct": 3.656216,
            "max_abs_daily_return_diff_pct": 2.195625,
        },
        "cost_50_bps": {
            "exact_cagr_pct": 14.21317,
            "fast_cagr_pct": 13.33265,
            "cagr_diff_pp": -0.88052,
            "exact_turnover_inr": 375650704.22,
            "fast_turnover_inr": 333215963.921974,
            "turnover_ratio_fast_over_exact": 0.88703671,
            "exact_fees_inr": 1244243.027168,
            "fast_fees_inr": 1103689.238416,
            "fees_diff_inr": -140553.788752,
            "exact_mean_exposure_pct": 71.500352,
            "fast_mean_exposure_pct": 75.600576,
            "mean_exposure_diff_pp": 4.100224,
            "daily_return_correlation": 0.98035533,
            "annualized_tracking_error_pct": 3.6792,
            "max_abs_daily_return_diff_pct": 2.095635,
        },
        "gross_control": {
            "exact_cagr_pct": 20.26857,
            "fast_cagr_pct": 18.605105,
            "cagr_diff_pp": -1.663465,
            "exact_turnover_inr": 592278278.129996,
            "fast_turnover_inr": 488684842.268308,
            "turnover_ratio_fast_over_exact": 0.82509331,
            "fast_fees_inr": 0.0,
            "fees_diff_inr": 0.0,
            "fast_mean_exposure_pct": 75.064373,
            "daily_return_correlation": 0.9808945,
            "annualized_tracking_error_pct": 3.611256,
            "max_abs_daily_return_diff_pct": 2.21681,
        },
    }
    for key, fields in expected.items():
        block = validation[key]
        for field, value in fields.items():
            _assert_close(block[field], value)
        _assert_close(
            block["cagr_diff_pp"],
            block["fast_cagr_pct"] - block["exact_cagr_pct"],
        )
        _assert_close(
            block["ending_equity_diff_inr"],
            block["fast_ending_equity_inr"] - block["exact_ending_equity_inr"],
            tolerance=1e-3,
        )
        _assert_close(
            block["fees_diff_inr"],
            block["fast_fees_inr"] - block["exact_fees_inr"],
        )
        _assert_close(
            block["turnover_ratio_fast_over_exact"],
            block["fast_turnover_inr"] / block["exact_turnover_inr"],
            tolerance=1e-7,
        )
    assert "exact_mean_exposure_pct" not in validation["gross_control"]
    assert "mean_exposure_diff_pp" not in validation["gross_control"]

    schedule = payload["target_schedule_comparison"]
    assert schedule["diff_25_vs_50"] == {
        "differing_days": 303,
        "differing_symbol_weights": 679,
    }
    assert schedule["diff_25_vs_gross"] == {
        "differing_days": 282,
        "differing_symbol_weights": 606,
    }
    assert schedule["review_digest_25"] == (
        "dc0012a04504b05d910207da8b5e99c0c04725aef4c8cadc1f502ecf62f4c47d"
    )
    assert schedule["review_digest_50"] == (
        "db97d689a9a0239c8417e54c3c9a79906d82b1c2598ae9d67cb7de2e6db70444"
    )
    assert schedule["review_digest_gross"] == (
        "96561584adfc744986f7693a927d21091ecef02a1cd4947db39e19f943c49cff"
    )

    common = payload["common_mask_controls"]
    for cost in ("25", "50"):
        full = payload["exact_controls"][cost]["metrics"]
        masked = common[cost]["metrics"]
        _assert_close(
            common[cost]["full_minus_masked_cagr_pp"],
            full["cagr_pct"] - masked["cagr_pct"],
        )
        _assert_close(
            common[cost]["full_minus_masked_fees_inr"],
            full["fees_inr"] - masked["fees_inr"],
            tolerance=1e-3,
        )
        _assert_close(
            common[cost]["full_minus_masked_turnover_inr"],
            full["turnover_inr"] - masked["turnover_inr"],
            tolerance=1e-3,
        )


def test_twin_aggregate_evidence_is_complete_and_internally_consistent() -> None:
    payload = _load()
    method = payload["method_02"]
    assert method["seeds"] == {
        "kind": "deterministic_range",
        "start": 1,
        "end": 999,
        "count": 999,
        "numpy_rng_seed": 20261230,
    }
    assert method["strata"]["quintiles"] == 5
    assert method["strata"]["strata_count"] == 25
    assert method["common_eligibility"]["full_eligible_symbols"] == 735
    assert method["common_eligibility"]["twin_candidate_symbols"] == 463
    assert method["common_eligibility"]["safe_mask_symbols"] == 598
    assert method["common_eligibility"]["static_excluded_symbols"] == 137
    assert method["mapping"]["new_entry_events"] == 5129
    assert method["mapping"]["fallback_events"] == 85557
    assert method["mapping"]["seeds_with_fallback"] == 999
    assert method["mapping"]["exact_stratum_seed_draws"] == 4526954
    assert method["mapping"]["nearest_stratum_widened_seed_draws"] == 493130
    assert method["mapping"]["skipped_new_entry_seed_events"] == 18230
    assert method["mapping"]["valid_seeds"] == 999
    assert method["mapping"]["blocked_seeds"] == 0
    assert method["mapping"]["missing_incumbent_maps"] == 0

    expected_medians = {
        "25": {"net_cagr_pct": 12.096646, "gross_cagr_pct": 15.40994},
        "50": {"net_cagr_pct": 9.863191, "gross_cagr_pct": 15.40994},
    }
    expected_alpha = {"25": -1.283844, "50": -3.529236}
    for cost in ("25", "50"):
        result = method["results"][cost]
        assert result["valid_twins"] == 999
        assert result["attempted_twins"] == 999
        assert result["blocked_twins"] == 0
        assert result["blocked_seed_list"] == []
        assert result["blocked_reason_counts"] == {}
        assert result["fallback_event_count"] == 85557
        assert result["seeds_with_fallback"] == 999
        for metric_name, stats in result["metrics"].items():
            assert stats["n"] == 999, metric_name
            ordered = [
                stats["min"],
                stats["p5"],
                stats["p25"],
                stats["p50"],
                stats["p75"],
                stats["p95"],
                stats["max"],
            ]
            assert ordered == sorted(ordered), metric_name
            assert stats["min"] <= stats["mean"] <= stats["max"], metric_name
            assert stats["std_sample"] >= 0, metric_name
        for metric_name, median in expected_medians[cost].items():
            _assert_close(result["metrics"][metric_name]["p50"], median)
        # Retained artifact fields only: they compare fast twins with exact controls
        # and are not fair same-engine inference (disclosed in report/PRD regression).
        for p_value in result["p_values"].values():
            assert p_value["valid_twins"] == 999
            assert p_value["count_twins_at_least_as_good"] == 0
            assert p_value["numerator_at_least_as_good_plus_one"] == 1
            assert p_value["denominator_valid_twins_plus_one"] == 1000
            assert p_value["minimum_nonzero_resolution"] == 0.001
            _assert_close(p_value["p_value"], 0.001, tolerance=1e-10)

        comparisons = result["control_comparisons"]
        median = result["metrics"]["net_cagr_pct"]["p50"]
        _assert_close(
            comparisons["twin_median_minus_full_exact_pp"],
            median - comparisons["full_exact_control_cagr_pct"],
        )
        _assert_close(
            comparisons["twin_median_minus_common_mask_pp"],
            median - comparisons["common_mask_control_cagr_pct"],
        )
        _assert_close(comparisons["twin_median_alpha_vs_ew55_pp"], expected_alpha[cost])
        benchmark = payload["benchmark_validation"][cost]
        assert benchmark["reference_alpha_matches_within_0_01pp"] is True
        _assert_close(
            benchmark["control_alpha_vs_ew55_pp"],
            benchmark["control_cagr_pct"] - benchmark["ew_plus_5_5_cash_cagr_pct"],
        )

        decomposition = result["decomposition_control_values"]
        expected_decomposition = {
            "25": {
                "fast_control_net_pnl_inr": 4560446.001052,
                "fast_control_fees_inr": 757164.025548,
                "fast_control_turnover_inr": 389471362.788446,
                "fast_control_mean_exposure_pct": 75.381845,
            },
            "50": {
                "fast_control_net_pnl_inr": 3404040.990445,
                "fast_control_fees_inr": 1103027.93781,
                "fast_control_turnover_inr": 333016309.96931,
                "fast_control_mean_exposure_pct": 75.615336,
            },
        }[cost]
        for key, expected_value in expected_decomposition.items():
            _assert_close(decomposition[key], expected_value, tolerance=1e-3)
        if cost == "25":
            fast = payload["fast_engine_validation"]["cost_25_bps"]
            _assert_close(
                decomposition["fast_control_net_pnl_inr"],
                fast["fast_ending_equity_inr"] - 1_000_000.0,
                tolerance=1e-3,
            )
            _assert_close(
                decomposition["fast_control_fees_inr"],
                fast["fast_fees_inr"],
                tolerance=1e-3,
            )
            _assert_close(
                decomposition["fast_control_turnover_inr"],
                fast["fast_turnover_inr"],
                tolerance=1e-3,
            )
            _assert_close(
                decomposition["fast_control_mean_exposure_pct"],
                fast["fast_mean_exposure_pct"],
            )
        else:
            fast_50 = payload["fast_engine_validation"]["cost_50_bps"]
            _assert_close(
                fast_50["fast_ending_equity_inr"]
                - 1_000_000.0
                - decomposition["fast_control_net_pnl_inr"],
                60025.324952,
                tolerance=1e-3,
            )
            _assert_close(
                fast_50["fast_turnover_inr"]
                - decomposition["fast_control_turnover_inr"],
                199653.952664,
                tolerance=1e-3,
            )
            _assert_close(
                fast_50["fast_mean_exposure_pct"]
                - decomposition["fast_control_mean_exposure_pct"],
                -0.01476,
                tolerance=1e-5,
            )

    assert (
        payload["method_02"]["results"]["25"]["metrics"]["gross_cagr_pct"]
        == (payload["method_02"]["results"]["50"]["metrics"]["gross_cagr_pct"])
    )
    assert payload["twin_execution_diagnostics"] == {
        "gross": {
            "unfilled_buy_events": 71593,
            "unfilled_non_target_sell_events": 255284,
            "dynamic_gap_events": 0,
        },
        "25": {
            "unfilled_buy_events": 71495,
            "unfilled_non_target_sell_events": 255405,
            "dynamic_gap_events": 0,
        },
        "50": {
            "unfilled_buy_events": 71481,
            "unfilled_non_target_sell_events": 255428,
            "dynamic_gap_events": 0,
        },
        "dynamic_gap_events": {"gross": 0, "25": 0, "50": 0},
    }
    diagnosis = payload["reference_v1_diagnosis"]
    assert diagnosis["seeds"] == [101, 202, 303, 404, 505]
    assert round(min(diagnosis["v1_25bps_twin_cagr_pct_values"]), 2) == -10.08
    assert round(max(diagnosis["v1_25bps_twin_cagr_pct_values"]), 2) == -7.67
    assert round(min(diagnosis["v1_50bps_twin_cagr_pct_values"]), 2) == -20.0
    assert round(max(diagnosis["v1_50bps_twin_cagr_pct_values"]), 2) == -16.99
    assert "RETAIN_TOP20_REPLACEMENT" in diagnosis["churn_root_cause"]
    assert len(payload["caveats"]) == 4
    assert any(
        "Static October-2026 Industry labels" in caveat for caveat in payload["caveats"]
    )
    assert any(
        "Fast fractional engine approximates" in caveat for caveat in payload["caveats"]
    )


def test_report_and_prd_disclose_fast_vs_exact_confounding_and_like_for_like_maxima() -> (
    None
):
    payload = _load()
    assert hashlib.sha256(ARTIFACT.read_bytes()).hexdigest() == EXPECTED_ARTIFACT_SHA256
    results = payload["method_02"]["results"]
    validation = payload["fast_engine_validation"]
    schedule = payload["target_schedule_comparison"]

    max_25 = results["25"]["metrics"]["net_cagr_pct"]["max"]
    fast_25 = results["25"]["control_comparisons"]["fast_control_cagr_pct"]
    _assert_close(fast_25, validation["cost_25_bps"]["fast_cagr_pct"])
    _assert_close(
        validation["cost_25_bps"]["fast_ending_equity_inr"] - 1_000_000.0,
        results["25"]["decomposition_control_values"]["fast_control_net_pnl_inr"],
        tolerance=1e-3,
    )
    assert max_25 > fast_25

    max_50 = results["50"]["metrics"]["net_cagr_pct"]["max"]
    fast_50_shared = results["50"]["control_comparisons"]["fast_control_cagr_pct"]
    fast_50_exact_schedule = validation["cost_50_bps"]["fast_cagr_pct"]
    _assert_close(fast_50_shared, 13.204371)
    _assert_close(fast_50_exact_schedule, 13.33265)
    _assert_close(fast_50_exact_schedule - fast_50_shared, 0.128279, tolerance=1e-6)
    _assert_close(
        results["50"]["decomposition_control_values"]["fast_control_net_pnl_inr"]
        + 1_000_000.0,
        4404040.990445,
        tolerance=1e-3,
    )
    assert max_50 > fast_50_shared
    assert max_50 < fast_50_exact_schedule

    max_gross = results["25"]["metrics"]["gross_cagr_pct"]["max"]
    assert max_gross == results["50"]["metrics"]["gross_cagr_pct"]["max"]
    fast_gross = validation["gross_control"]["fast_cagr_pct"]
    _assert_close(fast_gross, 18.605105)
    _assert_close(max_gross, 18.95113)
    assert max_gross > fast_gross

    assert schedule["diff_25_vs_50"] == {
        "differing_days": 303,
        "differing_symbol_weights": 679,
    }
    assert schedule["diff_25_vs_gross"] == {
        "differing_days": 282,
        "differing_symbol_weights": 606,
    }
    for arm in ("25", "50"):
        p_values = results[arm]["p_values"]
        assert set(p_values) == {
            "net_cagr_vs_full_exact_control",
            "net_cagr_vs_common_mask_control",
            "gross_cagr_vs_full_exact_control",
        }
        for p_value in p_values.values():
            assert p_value["count_twins_at_least_as_good"] == 0
            assert p_value["valid_twins"] == 999
            _assert_close(p_value["p_value"], 0.001, tolerance=1e-10)

    report = REPORT.read_text(encoding="utf-8")
    assert "| Exact control CAGR % | Twins >= control | p-value |" not in report
    assert "**0 / 999**" not in report
    assert "not fair same-engine inference" in report
    assert "fast fractional-engine twins" in report
    assert "No same-engine p-values or significance claims are made" in report
    assert "not derivable from the aggregate evidence" in report
    assert "shared 25-bps review schedule" in report
    for token in (
        "15.570345",
        "15.434132",
        "+0.136213",
        "13.250242",
        "13.204371",
        "+0.045871",
        "13.332650",
        "0.128279",
        "-0.082408",
        "14.213170",
        "18.951130",
        "18.605105",
        "+0.346025",
        "20.268570",
        "-1.317440",
        "303",
        "679",
        "282",
        "606",
        "Exploratory only; no promotion",
        "promotion: none",
    ):
        assert token in report, token

    astra = (
        ROOT / "docs" / "prd" / "2026-12-29-astra-review-remediation-prd.md"
    ).read_text(encoding="utf-8")
    roadmap = (
        ROOT / "docs" / "prd" / "2026-12-29-beyond-16pct-cagr-roadmap-prd.md"
    ).read_text(encoding="utf-8")
    for prd in (astra, roadmap):
        assert "not fair same-engine inference" in prd
        assert "no same-engine p-values or significance" in prd
        assert "not derivable from aggregate evidence" in prd
        for token in (
            "15.570345",
            "15.434132",
            "13.250242",
            "13.204371",
            "13.332650",
            "18.951130",
            "18.605105",
            "20.268570",
        ):
            assert token in prd, token
