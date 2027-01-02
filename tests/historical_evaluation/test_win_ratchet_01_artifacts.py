"""Deterministic regression for the committed WIN-RATCHET-01 v1 evidence."""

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

import profit_ratchet_experiment as exp  # noqa: E402
import reference_parity_runner as parity_runner  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
RESEARCH = ROOT / "research" / "rotation_challenger"
ARTIFACT = RESEARCH / "win_ratchet_01_v1.json"
REPORT = RESEARCH / "win_ratchet_01_v1.md"
PRD = (
    ROOT
    / "docs"
    / "prd"
    / "2027-01-02-milestone-c-profit-ratchet-preregistration-prd.md"
)
LEDGER = ROOT / "docs" / "notes" / "2026-12-25-research-findings-ledger.md"

EXPECTED_ARTIFACT_SHA256 = (
    "7818f68507d3ed6999433cbb266483077f48736890a01668c08f425740d7331d"
)
EXPECTED_REPORT_SHA256 = (
    "7c25573cebf2b219ad98d8f0da6e6d5c53c964e88fa65f54314c0511f7a2f99c"
)
EXPECTED_PAYLOAD_SHA256 = (
    "68f084d3a4b1c3fd446090008bc86a5c887ef2de2e7a27d40e7f820a9588e3a8"
)
EXPECTED_PRD_SHA256 = "ecd9ba963b602e3fb59b7fe921f604b4074de7ed0b528ba15ed73087c2f0509b"
EXPECTED_MODULE_SHA256 = (
    "a72f612682600b0cec6372596923873e72d8c7726e0bd3509e0bb02329530f10"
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
    assert ARTIFACT.is_file(), "WIN-RATCHET-01 artifact missing"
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
    assert payload["schema"] == "profit-ratchet-experiment@v1"
    assert payload["experiment_id"] == "WIN-RATCHET-01"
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
    assert payload["rule"]["id"] == "WIN-RATCHET-01"
    assert payload["rule"]["version"] == "profit-ratchet-rule@v1"
    assert payload["rule"]["spec_sha256"] == exp.RULE_SPEC_SHA256
    assert payload["rule"]["spec_sha256"] == (
        "c31d2e31693ba365934a3a98cde7e5bc2ed276d27a283918f690adb316fc9695"
    )
    assert payload["rule"]["spec"] == exp.RULE_SPEC
    assert payload["rule"]["spec"]["peak_gain_threshold"] == 0.25
    assert payload["rule"]["spec"]["giveback_fraction"] == 0.5
    assert payload["rule"]["spec"]["multiple_triggers_per_review"] is True
    assert payload["status_flags"] == {
        "trade_recommendation": False,
        "default_change": False,
        "shadow_tracker_change": False,
        "promotion_authorized": False,
    }
    assert payload["multiplicity"] == {
        "new_arms_this_preregistration": 1,
        "secondary_sensitivity_arms": 0,
        "prior_track3_winner_holding_arms": [
            "WIN-HOLD-01",
            "WIN-PYR-01",
            "WIN-EXT-01",
        ],
        "cumulative_track3_attempts_including_this": 4,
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
    module_path = RESEARCH / "profit_ratchet_experiment.py"
    assert module_path.stat().st_mode & 0o777 == 0o644
    assert hashlib.sha256(module_path.read_bytes()).hexdigest() == (
        EXPECTED_MODULE_SHA256
    )
    fingerprints = payload["source_fingerprints"]
    assert set(fingerprints) == set(exp.SOURCE_FILES)
    assert fingerprints == exp.source_fingerprints()
    assert all(
        re.fullmatch(r"[0-9a-f]{64}", digest) for digest in fingerprints.values()
    )
    assert fingerprints["profit_ratchet_experiment.py"] == EXPECTED_MODULE_SHA256
    prer = PRD.read_text(encoding="utf-8")
    assert "[TESTING]" in prer
    assert "WIN-RATCHET-01" in prer
    assert exp.BASELINE_REVISION in prer
    assert exp.PRD_COMMIT not in prer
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
            "net_cagr_pct": 15.915875482291874,
            "win_rate_pct": 47.02842377260982,
            "max_drawdown_pct": 26.148167385513588,
            "ending_equity_inr": 5844260.993730776,
            "fees_inr": 854963.66626922,
            "turnover_inr": 438992346.0200003,
            "fill_count": 12137,
            "closed_trades": 1161,
            "mean_exposure_pct": 71.27773810988786,
            "drawdown_peak_to_recovery_sessions": 411,
        },
        "50": {
            "net_cagr_pct": 14.143344760665677,
            "win_rate_pct": 45.4855195911414,
            "max_drawdown_pct": 27.467093645747752,
            "ending_equity_inr": 4861084.668941082,
            "fees_inr": 1266830.671058916,
            "turnover_inr": 382805746.1000006,
            "fill_count": 12148,
            "closed_trades": 1174,
            "mean_exposure_pct": 71.25130960816718,
            "drawdown_peak_to_recovery_sessions": 426,
        },
    }
    expected_deltas = {
        "25": {
            "net_cagr_delta_pp": -0.2611541862466602,
            "win_rate_delta_pp": 0.28742891840742146,
            "max_drawdown_pct": 0.07644347512227867,
            "drawdown_improvement_pp": -0.07644347512227867,
        },
        "50": {
            "net_cagr_delta_pp": -0.06982524601175655,
            "win_rate_delta_pp": 0.5542481134781667,
            "max_drawdown_pct": 0.1287780787678301,
            "drawdown_improvement_pp": -0.1287780787678301,
        },
    }
    expected_splits = {
        "25": {
            "2015_2020": (8.530595569816724, 8.559636056294838),
            "2021_2026": (24.43231034760156, 23.837797815061347),
            "ex_2021": (11.857833036280606, 11.772340383190416),
        },
        "50": {
            "2015_2020": (6.471782511545676, 6.33321654454031),
            "2021_2026": (22.58863925725776, 22.59904851891168),
            "ex_2021": (10.084151755597182, 9.797092511585204),
        },
    }
    expected_event = {
        "25": {
            "20": (
                127,
                125,
                2,
                -1.1433094714835637,
                0.8112707433589319,
                -1.9545802148424958,
            ),
            "60": (
                127,
                118,
                9,
                1.9068951598945623,
                3.7709227546276827,
                -1.8640275947331209,
            ),
        },
        "50": {
            "20": (
                125,
                123,
                2,
                -0.7834635675564451,
                0.8994065745332172,
                -1.6828701420896621,
            ),
            "60": (
                125,
                117,
                8,
                2.9288588628735144,
                4.5678361726132595,
                -1.6389773097397444,
            ),
        },
    }
    expected_changed = {
        "25": {
            "extra_fills_in_arm": 8348,
            "missing_fills_in_arm": 8227,
            "modified_fill_keys": 7441,
            "changed_fill_days": 2406,
            "incremental_buy_notional_inr": 1778474.140000552,
            "incremental_sell_notional_inr": 1775534.3899998963,
            "incremental_fees_inr": 8436.100978268893,
        },
        "50": {
            "extra_fills_in_arm": 6725,
            "missing_fills_in_arm": 6566,
            "modified_fill_keys": 5887,
            "changed_fill_days": 2259,
            "incremental_buy_notional_inr": 3568990.1300007403,
            "incremental_sell_notional_inr": 3586051.74999997,
            "incremental_fees_inr": 22587.64389106189,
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
            0.9958646434835494 if cost == "25" else 0.9965169012009384
        )
        _assert_close(
            diagnostics["scaled_control_cagr_pct"],
            16.112848011469683 if cost == "25" else 14.166776951920944,
        )
        _assert_close(
            diagnostics["arm_minus_scaled_cagr_pp"],
            -0.19697252917780972 if cost == "25" else -0.0234321912552673,
        )
        event_study = result["matched_exit_event_study"]
        assert event_study["status"] == "DIAGNOSTIC_ONLY"
        for horizon in ("20", "60"):
            row = event_study["horizons"][horizon]
            (
                events_total,
                valid_events,
                skipped_events,
                mean_exited_pct,
                mean_peer_pct,
                spread_pp,
            ) = expected_event[cost][horizon]
            assert row["events_total"] == events_total
            assert row["valid_events"] == valid_events
            assert row["skipped_events"] == skipped_events
            _assert_close(row["mean_exited_pct"], mean_exited_pct)
            _assert_close(row["mean_peer_pct"], mean_peer_pct)
            _assert_close(row["mean_exited_minus_peer_pp"], spread_pp)
        changed = result["changed_path"]
        for key, expected in expected_changed[cost].items():
            if isinstance(expected, int):
                assert changed[key] == expected
            else:
                _assert_close(changed[key], expected)
        assert changed["changed_fill_events_symmetric_difference"] == (
            changed["extra_fills_in_arm"] + changed["missing_fills_in_arm"]
        )
        stats = result["rule_stats"]
        assert stats["reviews"] == 2961
        assert stats["transform_invariant_checks"] == 2961
        assert stats["weight_sum_checks"] == 2961
        for key in (
            "transform_violations",
            "weight_violations",
            "symbol_count_violations",
            "weight_sum_violations",
            "subset_violations",
            "weight_increase_violations",
            "order_violations",
            "removed_unheld_violations",
        ):
            assert stats[key] == 0
        assert stats["skipped_bear"] == 735
        assert stats["skipped_event_malformed"] == 0
        assert stats["skipped_malformed_context"] == 0
        assert stats["episode_history_unavailable"] == 0
        assert stats["changed_review_days"] == (114 if cost == "25" else 112)
        assert stats["exited_symbol_days"] == stats["exit_events"]
        assert stats["triggered_symbol_days"] == stats["exit_events"]
        assert stats["exited_events_by_half"] == (
            {"2015_2020": 51, "2021_2026": 76}
            if cost == "25"
            else {"2015_2020": 51, "2021_2026": 74}
        )
        assert sum(stats["exited_events_by_year"].values()) == stats["exit_events"]
        assert sum(stats["exited_events_by_issuer"].values()) == stats["exit_events"]
        assert set(stats["consumed_fills_by_sleeve"]) == {"0", "5", "10", "15"}
        assert all(count > 2900 for count in stats["consumed_fills_by_sleeve"].values())
        assert stats["processed_transfer_days_by_sleeve"] == {
            "0": 14,
            "5": 14,
            "10": 14,
            "15": 14,
        }
        invariants = result["invariants"]
        assert invariants["passed"] is True
        assert invariants["violations"] == []
        assert invariants["max_target_weight"] == pytest.approx(0.10)
        assert invariants["max_target_names"] == 10
        assert invariants["transform_invariant_checks"] == 2961
        assert invariants["weight_sum_checks"] == 2961
        assert invariants["maximum_invested_pct"] <= 100.0
        assert invariants["minimum_cash_inr"] >= 0.0
        assert invariants["review_rows_checked"] == 2961
    stats25 = payload["results"]["25"]["rule_stats"]
    stats50 = payload["results"]["50"]["rule_stats"]
    assert stats25["changed_review_days"] == 114
    assert stats25["changed_days_2015_2020"] == 44
    assert stats25["changed_days_2021_2026"] == 70
    assert stats25["exit_events"] == 127
    assert stats25["multi_trigger_days"] == 11
    assert stats25["distinct_exited_issuers"] == 50
    assert stats25["distinct_exited_symbols"] == 50
    assert stats25["anchor_unavailable"] == 20
    assert stats25["held_target_symbol_days"] == 18045
    assert stats25["mfe_failed"] == 14093
    assert stats25["giveback_failed"] == 3796
    assert stats25["skipped_event_symbol"] == 9
    assert stats25["consumed_fills_by_sleeve"] == {
        "0": 2967,
        "5": 3022,
        "10": 3032,
        "15": 3105,
    }
    assert stats50["changed_review_days"] == 112
    assert stats50["changed_days_2015_2020"] == 44
    assert stats50["changed_days_2021_2026"] == 68
    assert stats50["exit_events"] == 125
    assert stats50["multi_trigger_days"] == 11
    assert stats50["distinct_exited_issuers"] == 52
    assert stats50["distinct_exited_symbols"] == 52
    assert stats50["anchor_unavailable"] == 19
    assert stats50["held_target_symbol_days"] == 18031
    assert stats50["mfe_failed"] == 14071
    assert stats50["giveback_failed"] == 3807
    assert stats50["skipped_event_symbol"] == 9
    assert stats50["consumed_fills_by_sleeve"] == {
        "0": 2983,
        "5": 3005,
        "10": 3031,
        "15": 3118,
    }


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
        "distinct_exited_issuers": 20,
    }
    assert details["splits"] == {
        "25:2015_2020": True,
        "25:2021_2026": False,
        "25:ex_2021": False,
        "50:2015_2020": False,
        "50:2021_2026": True,
        "50:ex_2021": False,
    }
    assert all(details["expectancy_tail"][cost].values() for cost in ("25", "50"))
    assert all(details["turnover_fees"][cost].values() for cost in ("25", "50"))
    assert payload["causality_probe"] == {
        "decision": {"B": 0.1},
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
        "15.9159",
        "14.1433",
        "47.0284",
        "45.4855",
        "26.1482",
        "27.4671",
        "411",
        "426",
        "Exposure-matched scaled control diagnostic",
        "Matched exit-event secondary diagnostic",
        "No promotion",
        "Control parity",
    ):
        assert snippet in report
    ledger = LEDGER.read_text(encoding="utf-8")
    rows = [
        line for line in ledger.splitlines() if line.startswith("| WIN-RATCHET-01 |")
    ]
    assert len(rows) == 1
    assert (
        len([line for line in ledger.splitlines() if line.startswith("| WIN-PYR-01 |")])
        == 1
    )
    assert (
        len([line for line in ledger.splitlines() if line.startswith("| WIN-EXT-01 |")])
        == 1
    )
    row = rows[0]
    for snippet in (
        "[TESTED_REJECTED]",
        "15.9159%/14.1433%",
        "47.0284%/45.4855%",
        "26.1482%/27.4671%",
        "114/112 changed review days",
        "127/125 exit events",
        "50/52 distinct exited issuers",
        "anchor_unavailable 20/19",
        "research/rotation_challenger/win_ratchet_01_v1.json",
        EXPECTED_PAYLOAD_SHA256,
        "cumulative Track-3 attempts 4",
        "WIN-EXT-01",
    ):
        assert snippet in row
    for marker in PRIVATE_MARKERS:
        assert marker not in row
    assert CLOSING_PATTERN.search(row) is None


def test_post_review_loser_characterization_correction() -> None:
    prd = PRD.read_text(encoding="utf-8")
    report = REPORT.read_text(encoding="utf-8")
    ledger = LEDGER.read_text(encoding="utf-8")
    rows = [
        line for line in ledger.splitlines() if line.startswith("| WIN-RATCHET-01 |")
    ]
    assert len(rows) == 1
    row = rows[0]
    assert (
        "## Post-review errata (2027-01-02; frozen rule, thresholds, gates and outcome unchanged)"
        in prd
    )
    for snippet in (
        "are inaccurate characterizations",
        "no loser exclusion or lower bound",
        "post-peak round-trip loser below entry",
        "Next-open payoff is not guaranteed",
        "Non-duplication still holds",
        "EXIT_TRAIL20_LOSS_10",
        "No frozen change",
        "REJECTED",
    ):
        assert snippet in prd
    for false_phrase in (
        "all losers",
        "never triggers on a loser",
        "+12.5% above entry",
        "losers unchanged",
        "locks a positive payoff",
        "converts would-be round-trip losers into realized winners",
    ):
        assert false_phrase not in report
        assert false_phrase not in row
    for snippet in (
        "Post-review clarification",
        "post-peak round-trip loser",
        "Next-open payoff is not guaranteed",
        "realized payoff is not guaranteed and can be negative",
        "EXIT_TRAIL20_LOSS_10",
    ):
        assert snippet in report
    for snippet in (
        "post-peak round-trip loser",
        "next-open payoff is not guaranteed",
        "post-review errata corrected loser/payoff narrative",
        "JSON/payload unchanged by post-review correction",
        EXPECTED_ARTIFACT_SHA256,
        EXPECTED_PAYLOAD_SHA256,
        EXPECTED_REPORT_SHA256,
    ):
        assert snippet in row
