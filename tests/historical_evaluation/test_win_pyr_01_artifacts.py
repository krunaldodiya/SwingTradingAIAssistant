"""Deterministic regression for the committed WIN-PYR-01 v1 evidence."""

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
import winner_holding_experiment as exp  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
RESEARCH = ROOT / "research" / "rotation_challenger"
ARTIFACT = RESEARCH / "win_pyr_01_v1.json"
REPORT = RESEARCH / "win_pyr_01_v1.md"

EXPECTED_ARTIFACT_SHA256 = (
    "d66370cc813b45a99ab2f8dba52f1c82a909bdd294bffd8acbe7644d5b8c42ea"
)
EXPECTED_REPORT_SHA256 = (
    "c1d0c02e1c73cb997acef90d6d61ea5bfc9bfa06b89f3bd69c82e80986b88cc8"
)
EXPECTED_PAYLOAD_SHA256 = (
    "fb3ca005c0086c61f61f39342038e5fc3f84a5689ddd517ea608a5f89459264d"
)
PRIVATE_MARKERS = (
    "/" + "home" + "/",
    "krunal" + "dodiya",
    "SwingTrading" + "AIAssistantData",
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
    assert ARTIFACT.is_file(), "WIN-PYR-01 artifact missing"
    raw = ARTIFACT.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == EXPECTED_ARTIFACT_SHA256
    parsed = json.loads(raw)
    assert isinstance(parsed, dict)
    return parsed


def _assert_close(actual: float, expected: float, *, tolerance: float = 1e-6) -> None:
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
    # Deterministic sorted-key JSON serialization exactly reproduces the file.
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
        assert not re.search(r"(?i)\b(?:closes|fixes|resolves)\s+#\d+", text_value)
    assert EXPECTED_PAYLOAD_SHA256 in report
    assert payload["schema"] == "winner-holding-experiment@v1"
    assert payload["experiment_id"] == "WIN-PYR-01"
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
    assert payload["rule"]["id"] == "WIN-PYR-01"
    assert payload["rule"]["version"] == "winner-pyramid-rule@v1"
    assert payload["rule"]["spec_sha256"] == exp.RULE_SPEC_SHA256
    assert payload["rule"]["spec"] == exp.RULE_SPEC
    assert payload["status_flags"] == {
        "trade_recommendation": False,
        "default_change": False,
        "shadow_tracker_change": False,
        "promotion_authorized": False,
    }
    assert payload["multiplicity"]["new_arms_this_preregistration"] == 1
    assert payload["multiplicity"]["secondary_sensitivity_arms"] == 0
    assert payload["multiplicity"]["cumulative_family_attempts_including_this"] == 2
    assert payload["multiplicity"]["grid_searches"] == 0
    assert payload["multiplicity"]["p_values_claimed"] is False
    assert payload["caveats"]


def test_source_fingerprints_match_committed_module_and_files() -> None:
    payload = _load()
    fingerprints = payload["source_fingerprints"]
    assert set(fingerprints) == set(exp.SOURCE_FILES)
    assert all(
        re.fullmatch(r"[0-9a-f]{64}", digest) for digest in fingerprints.values()
    )
    here = RESEARCH
    for name in exp.SOURCE_FILES:
        if name == "winner_holding_experiment.py":
            assert (
                fingerprints[name]
                == hashlib.sha256((here / name).read_bytes()).hexdigest()
            )
        assert len(fingerprints[name]) == 64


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
                _assert_close(control[key], expected, tolerance=1e-5)


def test_arm_results_splits_changed_path_and_gates() -> None:
    payload = _load()
    expected_arm = {
        "25": {
            "net_cagr_pct": 16.588392549374788,
            "win_rate_pct": 47.33455882352941,
            "max_drawdown_pct": 26.82850752196829,
            "fees_inr": 875440.5861768161,
            "turnover_inr": 457279291.55000067,
            "fill_count": 12827,
            "mean_exposure_pct": 72.19307589967475,
        },
        "50": {
            "net_cagr_pct": 14.308612191593696,
            "win_rate_pct": 45.07819687212511,
            "max_drawdown_pct": 28.387196143349193,
            "fees_inr": 1297384.3306603653,
            "turnover_inr": 395323569.2499995,
            "fill_count": 12853,
            "mean_exposure_pct": 72.13647653856106,
        },
    }
    expected_deltas = {
        "25": {
            "net_cagr_delta_pp": 0.41136288083625416,
            "win_rate_delta_pp": 0.5935639693270147,
        },
        "50": {
            "net_cagr_delta_pp": 0.09544218491626211,
            "win_rate_delta_pp": 0.14692539446188135,
        },
    }
    expected_splits = {
        "25": {
            "2015_2020": 0.438780764898671,
            "2021_2026": 0.377631002780786,
            "ex_2021": -0.268890564869515,
        },
        "50": {
            "2015_2020": 0.447560989477802,
            "2021_2026": -0.312443445349042,
            "ex_2021": -0.833125822603597,
        },
    }
    for cost in ("25", "50"):
        result = payload["results"][cost]
        arm = result["arm"]
        for key, expected in expected_arm[cost].items():
            if isinstance(expected, int):
                assert arm[key] == expected
            else:
                _assert_close(arm[key], expected, tolerance=1e-5)
        for key, expected in expected_deltas[cost].items():
            _assert_close(result["delta"][key], expected, tolerance=1e-5)
        for split in ("2015_2020", "2021_2026", "ex_2021"):
            split_delta = (
                result["splits"]["arm"][split]["net_cagr_pct"]
                - result["splits"]["control"][split]["net_cagr_pct"]
            )
            _assert_close(
                split_delta,
                expected_splits[cost][split],
                tolerance=1e-5,
            )
        diagnostics = result["exposure_matched_diagnostic"]
        assert diagnostics["status"] == "DIAGNOSTIC_ONLY"
        _assert_close(
            diagnostics["exposure_scale_k"],
            arm["mean_exposure_pct"] / result["control"]["mean_exposure_pct"],
        )
        _assert_close(
            diagnostics["arm_minus_control_cagr_pp"],
            arm["net_cagr_pct"] - result["control"]["net_cagr_pct"],
        )
        changed = result["changed_path"]
        stats = result["rule_stats"]
        assert stats["reviews"] == 2961
        assert stats["symbol_set_unchanged_checks"] == 2961
        assert stats["symbol_set_violations"] == 0
        assert stats["weight_violations"] == 0
        assert changed["changed_fill_events_symmetric_difference"] == (
            changed["extra_fills_in_arm"] + changed["missing_fills_in_arm"]
        )
        invariants = result["invariants"]
        assert invariants["passed"] is True
        assert invariants["violations"] == []
        assert invariants["max_target_weight"] == pytest.approx(0.125)
        assert invariants["max_target_names"] <= 10
        assert invariants["transform_symbol_set_unchanged_checks"] == 2961
    assert payload["results"]["25"]["rule_stats"]["changed_review_days"] == 2056
    assert payload["results"]["50"]["rule_stats"]["changed_review_days"] == 2063
    assert payload["results"]["25"]["rule_stats"]["scaled_symbol_days"] == 7937
    assert payload["results"]["50"]["rule_stats"]["scaled_symbol_days"] == 7940
    assert payload["results"]["25"]["rule_stats"]["distinct_scaled_symbols"] == 282
    assert payload["results"]["50"]["rule_stats"]["distinct_scaled_symbols"] == 277
    assert payload["results"]["25"]["changed_path"]["extra_fills_in_arm"] == 10566
    assert payload["results"]["25"]["changed_path"]["missing_fills_in_arm"] == 9755
    assert payload["results"]["50"]["changed_path"]["extra_fills_in_arm"] == 10794
    assert payload["results"]["50"]["changed_path"]["missing_fills_in_arm"] == 9930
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
    assert payload["causality_probe"]["prefix_invariance"] is True
    assert payload["causality_probe"]["future_perturbation_invariance"] is True
    assert payload["read_only"]["wrote_to_data_root"] is False
    assert payload["read_only"]["sentinel_unchanged"] is True


def test_report_mentions_exact_outcome_parity_failed_gates_and_no_promotion() -> None:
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
    assert "16.5884" in report
    assert "14.3086" in report
    assert "26.8285" in report
    assert "28.3872" in report
    assert "No promotion" in report
    assert "Exposure-matched scaled control diagnostic" in report
