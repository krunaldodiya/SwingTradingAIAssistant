"""Deterministic regression for the committed WIN-EXT-01 v1 evidence."""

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
import winner_extension_experiment as exp  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
RESEARCH = ROOT / "research" / "rotation_challenger"
ARTIFACT = RESEARCH / "win_ext_01_v1.json"
REPORT = RESEARCH / "win_ext_01_v1.md"
PRD = (
    ROOT
    / "docs"
    / "prd"
    / "2027-01-02-milestone-c-winner-extension-preregistration-prd.md"
)
LEDGER = ROOT / "docs" / "notes" / "2026-12-25-research-findings-ledger.md"

EXPECTED_ARTIFACT_SHA256 = (
    "c58b2085ebbe5833a7d8cef488eb4679dbb1a155767f8d360d2be752afdd4235"
)
EXPECTED_REPORT_SHA256 = (
    "cb400678902adc6926f67b3adba5550ea0a3ce6b82e93eb01b4e1771c0b56514"
)
EXPECTED_PAYLOAD_SHA256 = (
    "b66fb49f82a3ad08784ef3378115c6267088f0a073fbbb11f18295a34e266f11"
)
EXPECTED_PRD_SHA256 = "114df3f56afcbbbc5f4e8645963b7e8e3bb06353c714a65667bb80b1112282af"
EXPECTED_MODULE_SHA256 = (
    "4ecc1eaf8a1fd4c3570546dbe9f6322a721919c753d3d9ad164cd487b65de486"
)
PRIVATE_MARKERS = (
    "/" + "home" + "/",
    "krunal" + "dodiya",
    "SwingTrading" + "AIAssistantData",
)
SENSITIVE_FIELD_MARKERS = (
    "client" + "_code",
    "client" + "code",
    "account" + "_id",
    "api" + "_key",
    "pass" + "word",
    "sec" + "ret",
)
CLOSING_PATTERN = re.compile(
    r"(?i)\b(?:" + "clo" + "ses|" + "fix" + "es|" + "resol" + "ves" + r")\s+#\d+"
)


def _load() -> dict[str, Any]:
    assert ARTIFACT.is_file(), "WIN-EXT-01 artifact missing"
    raw = ARTIFACT.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == EXPECTED_ARTIFACT_SHA256
    parsed = json.loads(raw)
    assert isinstance(parsed, dict)
    return parsed


def _assert_close(actual: float, expected: float, *, tolerance: float = 1e-5) -> None:
    assert actual == pytest.approx(expected, rel=0.0, abs=tolerance)


def test_artifact_is_sanitized_deterministic_and_schema_valid() -> None:
    payload = _load()
    raw = ARTIFACT.read_bytes()
    text = ARTIFACT.read_text(encoding="utf-8")
    report = REPORT.read_text(encoding="utf-8")
    assert ARTIFACT.stat().st_mode & 0o777 == 0o644
    assert REPORT.is_file()
    assert REPORT.stat().st_mode & 0o777 == 0o644
    assert hashlib.sha256(REPORT.read_bytes()).hexdigest() == EXPECTED_REPORT_SHA256
    redumped = (
        json.dumps(
            payload,
            sort_keys=True,
            indent=2,
            allow_nan=False,
            ensure_ascii=True,
        )
        + "\n"
    ).encode()
    assert redumped == raw
    clean = {key: value for key, value in payload.items() if key != "payload_sha256"}
    assert payload["payload_sha256"] == EXPECTED_PAYLOAD_SHA256
    assert payload["payload_sha256"] == exp.canonical_digest(clean)
    for text_value in (text, report):
        for marker in PRIVATE_MARKERS:
            assert marker not in text_value
        lowered = text_value.lower()
        for marker in SENSITIVE_FIELD_MARKERS:
            assert marker not in lowered
        assert CLOSING_PATTERN.search(text_value) is None
    assert EXPECTED_PAYLOAD_SHA256 in report
    assert payload["schema"] == "winner-extension-experiment@v1"
    assert payload["experiment_id"] == "WIN-EXT-01"
    assert payload["generated_date"] == "2027-01-02"
    assert payload["issue"] == 638
    assert payload["milestone"] == "C"
    assert payload["status"] == "TESTED_REJECTED"
    assert payload["outcome"] == "REJECTED"
    assert payload["research_only"] is True
    assert payload["promotion"].startswith("none")
    assert payload["baseline_revision"] == exp.BASELINE_REVISION
    assert payload["prd_commit"] == exp.PRD_COMMIT
    assert payload["prd_file"] == exp.PRD_PATH
    assert payload["panel"] == "corrected_nifty500"
    assert payload["window"] == {
        "start": "2015-01-01",
        "end": "2026-12-14",
        "sessions": 2961,
    }
    assert payload["capital_inr"] == 1_000_000.0
    assert payload["cost_levels_bps"] == [25, 50]
    assert payload["control_profile"] == "GATE_RANK_NOVOL_PLUS_RETAIN"
    assert payload["control_alias"] == "NOVOL25_RETAIN"
    assert payload["data_root_label"] == "<DATA_ROOT>"
    assert payload["rule"]["id"] == "WIN-EXT-01"
    assert payload["rule"]["version"] == "winner-extension-rule@v1"
    assert payload["rule"]["spec_sha256"] == exp.RULE_SPEC_SHA256
    assert payload["rule"]["spec_sha256"] == (
        "91465ece377a88bdb3fda261cda3626cd5abe4bc25c655ce1195b06e6185bbb5"
    )
    assert payload["rule"]["spec"] == exp.RULE_SPEC
    assert payload["rule"]["spec"]["sparse_slot_insertion"] is False
    assert payload["status_flags"] == {
        "trade_recommendation": False,
        "default_change": False,
        "shadow_tracker_change": False,
        "promotion_authorized": False,
    }
    assert payload["multiplicity"] == {
        "new_arms_this_preregistration": 1,
        "secondary_sensitivity_arms": 0,
        "prior_track3_winner_holding_arms": ["WIN-HOLD-01", "WIN-PYR-01"],
        "cumulative_track3_attempts_including_this": 3,
        "grid_searches": 0,
        "p_values_claimed": False,
        "note": (
            "single pre-registered arm, thresholds fixed a priori; no "
            "multiple-testing correction can turn an in-sample result into "
            "promotion"
        ),
    }
    assert payload["caveats"]


def test_committed_files_match_expected_fingerprints_and_prd() -> None:
    payload = _load()
    assert PRD.is_file()
    assert PRD.stat().st_mode & 0o777 == 0o644
    prd_bytes = PRD.read_bytes()
    assert hashlib.sha256(prd_bytes).hexdigest() == EXPECTED_PRD_SHA256
    module_path = RESEARCH / "winner_extension_experiment.py"
    assert hashlib.sha256(module_path.read_bytes()).hexdigest() == (
        EXPECTED_MODULE_SHA256
    )
    fingerprints = payload["source_fingerprints"]
    assert set(fingerprints) == set(exp.SOURCE_FILES)
    assert fingerprints == exp.source_fingerprints()
    assert all(
        re.fullmatch(r"[0-9a-f]{64}", digest) for digest in fingerprints.values()
    )
    assert fingerprints["winner_extension_experiment.py"] == EXPECTED_MODULE_SHA256
    prer = PRD.read_text(encoding="utf-8")
    assert "[TESTING]" in prer
    assert "WIN-EXT-01" in prer
    assert exp.BASELINE_REVISION in prer
    assert "/" + "home" + "/" not in prer
    assert CLOSING_PATTERN.search(prer) is None


def test_control_parity_and_exact_control_metrics() -> None:
    payload = _load()
    parity = payload["control_parity"]
    assert parity["passed"] is True
    assert parity["context_sha256"] == (
        "70522dcaf25aea93d9b230417a3ecaf5aad59f100aad188c2d8a92e2889cc57e"
    )
    assert parity["context_data_sha256"] == (
        "23c9b89862a36d0675daec2a194874b65a1f38ad975327341d8089ce835f1e1f"
    )
    expected_metrics = {
        "25": {
            "net_cagr_pct": 16.177029668538534,
            "max_drawdown_pct": 26.07172391039131,
            "ending_equity_inr": 6003607.614709049,
            "fees_inr": 846527.565290951,
            "fill_count": 12016,
            "win_rate_pct": 46.7409948542024,
        },
        "50": {
            "net_cagr_pct": 14.213170006677434,
            "max_drawdown_pct": 27.338315566979922,
            "ending_equity_inr": 4896749.822832147,
            "fees_inr": 1244243.0271678541,
            "fill_count": 11989,
            "win_rate_pct": 44.93127147766323,
        },
    }
    for cost in ("25", "50"):
        block = parity["per_cost"][cost]
        expected_hashes = parity_runner.DEFAULT_EXPECTED_CONTROLS["NOVOL25_RETAIN"][
            cost
        ]
        assert block["expected"]["nav_sha256"] == expected_hashes["nav_sha256"]
        assert block["expected"]["fills_sha256"] == expected_hashes["fills_sha256"]
        assert block["observed"]["nav_sha256"] == expected_hashes["nav_sha256"]
        assert block["observed"]["fills_sha256"] == expected_hashes["fills_sha256"]
        assert block["passed"] is True
        assert block["checks"] == {"nav_sha256": True, "fills_sha256": True}
        assert block["window"] == {
            "start": "2015-01-01",
            "end": "2026-12-14",
            "sessions": 2961,
        }
        control = payload["results"][cost]["control"]
        for key, expected in expected_metrics[cost].items():
            if isinstance(expected, int):
                assert control[key] == expected
            else:
                _assert_close(control[key], expected)


def test_arm_results_splits_diagnostics_changed_path_and_counters() -> None:
    payload = _load()
    expected_arm = {
        "25": {
            "net_cagr_pct": 16.219015175736693,
            "win_rate_pct": 46.50349650349651,
            "max_drawdown_pct": 26.093885188774223,
            "fees_inr": 831863.380289396,
            "turnover_inr": 425446261.1799996,
            "fill_count": 11901,
            "closed_trades": 1144,
            "mean_exposure_pct": 71.75429601319638,
            "drawdown_peak_to_recovery_sessions": 413,
        },
        "50": {
            "net_cagr_pct": 14.33374110205403,
            "win_rate_pct": 45.686619718309856,
            "max_drawdown_pct": 27.167103932417756,
            "fees_inr": 1230384.3211202007,
            "turnover_inr": 371428211.4499999,
            "fill_count": 11836,
            "closed_trades": 1136,
            "mean_exposure_pct": 71.69007451149233,
            "drawdown_peak_to_recovery_sessions": 577,
        },
    }
    expected_deltas = {
        "25": {
            "net_cagr_delta_pp": 0.04198550719815941,
            "win_rate_delta_pp": -0.23749835070589143,
            "max_drawdown_pct": 0.022161278382913707,
            "drawdown_improvement_pp": -0.022161278382913707,
        },
        "50": {
            "net_cagr_delta_pp": 0.12057109537659727,
            "win_rate_delta_pp": 0.7553482406466259,
            "max_drawdown_pct": -0.17121163456216593,
            "drawdown_improvement_pp": 0.17121163456216593,
        },
    }
    expected_splits = {
        "25": {
            "2015_2020": (8.530595569816724, 8.66323605702708),
            "2021_2026": (24.43231034760156, 24.369379838606985),
            "ex_2021": (11.857833036280606, 12.104752066683888),
        },
        "50": {
            "2015_2020": (6.471782511545676, 6.837484141901196),
            "2021_2026": (22.58863925725776, 22.42469155590765),
            "ex_2021": (10.084151755597182, 10.276084066498248),
        },
    }
    for cost in ("25", "50"):
        result = payload["results"][cost]
        arm = result["arm"]
        for key, expected in expected_arm[cost].items():
            if isinstance(expected, int):
                assert arm[key] == expected
            else:
                _assert_close(arm[key], expected)
        for key, expected in expected_deltas[cost].items():
            _assert_close(result["delta"][key], expected)
        for split, (control_cagr, arm_cagr) in expected_splits[cost].items():
            c_row = result["splits"]["control"][split]
            a_row = result["splits"]["arm"][split]
            _assert_close(c_row["net_cagr_pct"], control_cagr)
            _assert_close(a_row["net_cagr_pct"], arm_cagr)
            _assert_close(
                result["splits"]["deltas"][split]["net_cagr_delta_pp"],
                arm_cagr - control_cagr,
            )
        diagnostics = result["exposure_matched_diagnostic"]
        assert diagnostics["status"] == "DIAGNOSTIC_ONLY"
        assert diagnostics["exposure_scale_k"] == pytest.approx(
            1.0025229238816442 if cost == "25" else 1.0026534430304404
        )
        _assert_close(
            diagnostics["arm_minus_scaled_cagr_pp"],
            0.0028439633372485673 if cost == "25" else 0.08524653935531035,
        )
        event_study = result["matched_exit_event_study"]
        assert event_study["status"] == "DIAGNOSTIC_ONLY"
        if cost == "25":
            assert event_study["horizons"]["20"]["valid_events"] == 183
            assert event_study["horizons"]["20"]["skipped_events"] == 4
            assert event_study["horizons"]["60"]["valid_events"] == 178
            assert event_study["horizons"]["60"]["skipped_events"] == 9
            _assert_close(
                event_study["horizons"]["20"]["mean_retained_minus_displaced_pp"],
                1.3794817536881796,
            )
            _assert_close(
                event_study["horizons"]["60"]["mean_retained_minus_displaced_pp"],
                4.971116072430523,
            )
        else:
            assert event_study["horizons"]["20"]["valid_events"] == 182
            assert event_study["horizons"]["60"]["valid_events"] == 177
            _assert_close(
                event_study["horizons"]["20"]["mean_retained_minus_displaced_pp"],
                1.4230495105763492,
            )
            _assert_close(
                event_study["horizons"]["60"]["mean_retained_minus_displaced_pp"],
                3.7743054324170537,
            )
        changed = result["changed_path"]
        stats = result["rule_stats"]
        assert stats["reviews"] == 2961
        assert stats["transform_invariant_checks"] == 2961
        assert stats["weight_sum_checks"] == 2961
        assert stats["transform_violations"] == 0
        assert stats["weight_violations"] == 0
        assert stats["symbol_count_violations"] == 0
        assert stats["weight_sum_violations"] == 0
        assert stats["retained_events"] == stats["deferred_full_exit_events"]
        assert stats["displaced_events"] == stats["retained_events"]
        assert stats["skipped_bear"] == 735
        assert stats["skipped_event_malformed"] == 0
        assert stats["skipped_malformed_context"] == 0
        assert stats["skipped_sector_malformed"] == 0
        assert stats["missing_rank"] == 0
        assert stats["no_new_target"] == 0
        assert stats["industry_cap_blocked"] == 25
        assert stats["distinct_retained_issuers"] == 38
        assert changed["changed_fill_events_symmetric_difference"] == (
            changed["extra_fills_in_arm"] + changed["missing_fills_in_arm"]
        )
        invariants = result["invariants"]
        assert invariants["passed"] is True
        assert invariants["violations"] == []
        assert invariants["max_target_weight"] == pytest.approx(0.10)
        assert invariants["max_target_names"] == 10
        assert invariants["transform_invariant_checks"] == 2961
        assert invariants["weight_sum_checks"] == 2961
        assert invariants["maximum_invested_pct"] <= 100.0
        assert invariants["minimum_cash_inr"] >= 0.0
    stats25 = payload["results"]["25"]["rule_stats"]
    stats50 = payload["results"]["50"]["rule_stats"]
    assert stats25["changed_review_days"] == 187
    assert stats25["changed_days_2015_2020"] == 50
    assert stats25["changed_days_2021_2026"] == 137
    assert stats25["qualified_symbol_days"] == 247
    assert stats25["selected_extension_days"] == 187
    assert stats25["held_dropped_symbol_days"] == 3851
    assert stats25["skipped_event_symbol"] == 927
    assert stats25["anchor_unavailable"] == 1414
    assert stats25["episode_history_unavailable"] == 43
    assert stats25["sma100_unavailable"] == 26
    assert stats25["mfe_failed"] == 1152
    assert stats25["open_return_failed"] == 12
    assert stats25["sma_trend_failed"] == 30
    assert stats25["multi_qualified_days"] == 32
    assert stats50["changed_review_days"] == 186
    assert stats50["changed_days_2015_2020"] == 50
    assert stats50["changed_days_2021_2026"] == 136
    assert stats50["qualified_symbol_days"] == 248
    assert stats50["selected_extension_days"] == 186
    assert stats50["held_dropped_symbol_days"] == 3839
    assert stats50["skipped_event_symbol"] == 926
    assert stats50["anchor_unavailable"] == 1408
    assert stats50["mfe_failed"] == 1149
    assert stats50["multi_qualified_days"] == 34
    changed25 = payload["results"]["25"]["changed_path"]
    assert changed25["extra_fills_in_arm"] == 5293
    assert changed25["missing_fills_in_arm"] == 5408
    assert changed25["modified_fill_keys"] == 4622
    assert changed25["changed_fill_days"] == 1544
    _assert_close(changed25["incremental_buy_notional_inr"], -4947640.93)
    _assert_close(changed25["incremental_sell_notional_inr"], -5044435.38)
    _assert_close(changed25["incremental_fees_inr"], -14664.185001555015)
    changed50 = payload["results"]["50"]["changed_path"]
    assert changed50["extra_fills_in_arm"] == 4430
    assert changed50["missing_fills_in_arm"] == 4583
    assert changed50["modified_fill_keys"] == 3851
    assert changed50["changed_fill_days"] == 1297
    _assert_close(changed50["incremental_fees_inr"], -13858.706047653453)


def test_gate_outcomes_causality_and_read_only_evidence() -> None:
    payload = _load()
    assert payload["gate_booleans"] == {
        "G0_CONTROL_PARITY": True,
        "G1_SAMPLE_FLOOR": True,
        "G2_NO_LEVERAGE_INVARIANTS": True,
        "G3_DRAWDOWN_CEILING": False,
        "G4_MATERIAL_IMPROVEMENT": False,
        "G5_NO_MATERIAL_REGRESSION": True,
        "G6_SPLITS": False,
        "G7_EXPECTANCY_AND_TAIL": True,
        "G8_TURNOVER_FEE_STRESS": True,
        "G9_CAUSALITY_PROVENANCE": True,
    }
    assert payload["failed_gates"] == [
        "G3_DRAWDOWN_CEILING",
        "G4_MATERIAL_IMPROVEMENT",
        "G6_SPLITS",
    ]
    details = payload["gate_details"]
    assert details["materiality"] == {
        "cagr_material_both_costs": False,
        "win_material_both_costs": False,
    }
    assert details["sample_floor"]["required"] == {
        "changed_review_days": 100,
        "changed_days_2015_2020": 30,
        "changed_days_2021_2026": 30,
        "distinct_retained_issuers": 20,
    }
    assert details["splits"]["25:2021_2026"] is False
    assert details["splits"]["50:2021_2026"] is False
    assert details["splits"]["25:2015_2020"] is True
    assert details["splits"]["50:2015_2020"] is True
    assert all(details["expectancy_tail"][cost].values() for cost in ("25", "50"))
    assert all(details["turnover_fees"][cost].values() for cost in ("25", "50"))
    assert payload["causality_probe"] == {
        "decision": {"A": 0.1},
        "future_perturbation_invariance": True,
        "prefix_invariance": True,
    }
    assert payload["read_only"] == {
        "sentinel_present": False,
        "sentinel_unchanged": True,
        "sentinel_before_sha256_present": False,
        "wrote_to_data_root": False,
    }


def test_report_and_ledger_record_exact_outcome_and_no_promotion() -> None:
    payload = _load()
    report = REPORT.read_text(encoding="utf-8")
    assert "Status: `TESTED_REJECTED` (REJECTED)" in report
    assert "Pre-registered outcome: **REJECTED**" in report
    for gate in payload["failed_gates"]:
        assert gate in report
    for cost in ("25", "50"):
        parity = payload["control_parity"]["per_cost"][cost]
        assert parity["observed"]["nav_sha256"] in report
        assert parity["observed"]["fills_sha256"] in report
    for snippet in (
        "16.2190",
        "14.3337",
        "26.0939",
        "27.1671",
        "413",
        "577",
        "Exposure-matched scaled control diagnostic",
        "Matched exit-event secondary diagnostic",
        "No promotion",
        "Control parity",
    ):
        assert snippet in report
    ledger = LEDGER.read_text(encoding="utf-8")
    rows = [line for line in ledger.splitlines() if line.startswith("| WIN-EXT-01 |")]
    assert len(rows) == 1
    row = rows[0]
    for snippet in (
        "[TESTED_REJECTED]",
        "16.2190%/14.3337%",
        "46.5035%/45.6866%",
        "26.0939%/27.1671%",
        "187/186 changed review days",
        "research/rotation_challenger/win_ext_01_v1.json",
        EXPECTED_PAYLOAD_SHA256,
        "cumulative Track-3 attempts 3",
    ):
        assert snippet in row
    for marker in PRIVATE_MARKERS:
        assert marker not in row
    assert CLOSING_PATTERN.search(row) is None
