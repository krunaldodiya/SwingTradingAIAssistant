"""Deterministic regression for the committed WIN-CASH-01 v1 evidence."""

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
import winner_priority_cash_experiment as exp  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
RESEARCH = ROOT / "research" / "rotation_challenger"
ARTIFACT = RESEARCH / "win_cash_01_v1.json"
REPORT = RESEARCH / "win_cash_01_v1.md"
PRD = (
    ROOT
    / "docs"
    / "prd"
    / "2027-01-02-milestone-c-winner-priority-cash-preregistration-prd.md"
)
LEDGER = ROOT / "docs" / "notes" / "2026-12-25-research-findings-ledger.md"

EXPECTED_ARTIFACT_SHA256 = (
    "61f14bd726ced5f00610ec6d43e4e0452457178cd0fd7332e35795cd7cf8380b"
)
EXPECTED_REPORT_SHA256 = (
    "af9eb8b1a75ec420b055f3b4af7e177ed9e55b1b0011e8d45758f93871f79ac1"
)
EXPECTED_PAYLOAD_SHA256 = (
    "4a67416fb726c3f50927f732e2a564dfbfe36f46aa67c4dc3357d6203638da4c"
)
EXPECTED_PRD_SHA256 = "2ead9f5745d1ac298d00f79c5859768b6e7df324b367ad2113ff8a4845b2725b"
EXPECTED_MODULE_SHA256 = (
    "21b28e7123fd1047ad42f1ab92e320c029c3e76435f0d206c7c7d2bb8806c4ed"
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
    assert ARTIFACT.is_file(), "WIN-CASH-01 artifact missing"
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
    assert payload["schema"] == "winner-priority-cash-experiment@v1"
    assert payload["experiment_id"] == "WIN-CASH-01"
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
    assert payload["rule"]["id"] == "WIN-CASH-01"
    assert payload["rule"]["version"] == "winner-priority-cash-rule@v1"
    assert payload["rule"]["spec_sha256"] == exp.RULE_SPEC_SHA256
    assert payload["rule"]["spec"] == exp.RULE_SPEC
    assert payload["rule"]["spec"]["thresholds"] == {
        "u_strict_greater_than": 0.0,
        "epsilon": 0.0,
    }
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
            "WIN-RATCHET-01",
        ],
        "cumulative_track3_attempts_including_this": 5,
        "grid_searches": 0,
        "p_values_claimed": False,
        "note": (
            "single pre-registered arm, thresholds fixed a priori; no "
            "multiple-testing correction can turn an in-sample result into "
            "promotion"
        ),
    }
    assert payload["caveats"]
    assert "audit-code correction" in payload["audit_correction_note"].lower()
    assert "rule, thresholds and gates unchanged" in payload["audit_correction_note"]


def test_committed_files_match_expected_fingerprints_and_prd() -> None:
    payload = _load()
    assert PRD.is_file()
    assert PRD.stat().st_mode & 0o777 == 0o644
    prd_bytes = PRD.read_bytes()
    assert hashlib.sha256(prd_bytes).hexdigest() == EXPECTED_PRD_SHA256
    module_path = RESEARCH / "winner_priority_cash_experiment.py"
    assert (
        hashlib.sha256(module_path.read_bytes()).hexdigest() == EXPECTED_MODULE_SHA256
    )
    fingerprints = payload["source_fingerprints"]
    assert set(fingerprints) == set(exp.SOURCE_FILES)
    assert fingerprints == exp.source_fingerprints()
    assert all(
        re.fullmatch(r"[0-9a-f]{64}", digest) for digest in fingerprints.values()
    )
    assert fingerprints["winner_priority_cash_experiment.py"] == EXPECTED_MODULE_SHA256
    prer = PRD.read_text(encoding="utf-8")
    assert "[TESTING]" in prer
    assert "WIN-CASH-01" in prer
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


def test_arm_results_splits_diagnostics_changed_path_and_counters() -> None:  # noqa: C901 - explicit artifact regression
    payload = _load()
    expected_arm = {
        "25": {
            "net_cagr_pct": 16.555459606224908,
            "win_rate_pct": 47.1551724137931,
            "max_drawdown_pct": 26.719799777490095,
            "ending_equity_inr": 6241583.663445707,
            "fees_inr": 862097.5265542946,
            "turnover_inr": 448224801.6600003,
            "fill_count": 12057,
            "closed_trades": 1160,
            "mean_exposure_pct": 71.45438372557061,
            "median_exposure_pct": 80.31419495836217,
            "maximum_exposure_pct": 99.92962344374287,
            "drawdown_peak_to_recovery_sessions": 417,
            "worst_day_return_pct": -9.580319169183804,
            "cvar_95_daily_pct": -2.7919867844390915,
            "largest_losing_trade_inr": -183992.15045214642,
            "expectancy_per_trade_inr": 3617.264480394915,
            "profit_factor": 1.665083022196138,
            "total_return_pct": 524.1583663445707,
            "nav_sha256": (
                "0151149a8f8a4816cbf27bfd74b1bcd02d387d24c39129b40ca63db998daac17"
            ),
            "fills_sha256": (
                "423fbbfe0df638c576da52e399290c138f4c65878792f6270eebae9d99590fcd"
            ),
        },
        "50": {
            "net_cagr_pct": 14.069008473615408,
            "win_rate_pct": 45.08620689655172,
            "max_drawdown_pct": 27.65749214379756,
            "ending_equity_inr": 4823377.100118607,
            "fees_inr": 1259731.2498813958,
            "turnover_inr": 380923702.1999998,
            "fill_count": 12090,
            "closed_trades": 1160,
            "mean_exposure_pct": 71.37584910777579,
            "median_exposure_pct": 80.1635173999557,
            "maximum_exposure_pct": 99.97570869510406,
            "drawdown_peak_to_recovery_sessions": 700,
            "worst_day_return_pct": -9.630614424616857,
            "cvar_95_daily_pct": -2.8059949697139146,
            "largest_losing_trade_inr": -155637.7915853472,
            "expectancy_per_trade_inr": 2597.7085945587733,
            "profit_factor": 1.5330057623934343,
            "total_return_pct": 382.33771001186074,
            "nav_sha256": (
                "dd18b27ef8a4058da0e2478e04f8f1544049495e99e6645421ad7ccbff91a019"
            ),
            "fills_sha256": (
                "e3f831cfd88d4cf5ca723bdaa5fdbbbec81e441be8af322a13ec4c90928c9aa5"
            ),
        },
    }
    expected_deltas = {
        "25": {
            "net_cagr_delta_pp": 0.37842993768637356,
            "win_rate_delta_pp": 0.4141775595907049,
            "drawdown_improvement_pp": -0.6480758670987861,
            "fees_inr": 15569.961263343575,
            "turnover_inr": 12786464.170000494,
            "fill_count": 41.0,
            "closed_trades": -6.0,
        },
        "50": {
            "net_cagr_delta_pp": -0.14416153306202517,
            "win_rate_delta_pp": 0.15493541888849194,
            "drawdown_improvement_pp": -0.319176576817636,
            "fees_inr": 15488.222713541705,
            "turnover_inr": 5272997.9799999,
            "fill_count": 101.0,
            "closed_trades": -4.0,
        },
    }
    expected_splits = {
        "25": {
            "2015_2020": (8.530595569816724, 8.702975321917705),
            "2021_2026": (24.43231034760156, 25.04738441314045),
            "ex_2021": (11.857833036280606, 12.319129494481773),
        },
        "50": {
            "2015_2020": (6.471782511545676, 6.077715623739155),
            "2021_2026": (22.58863925725776, 22.736107051353848),
            "ex_2021": (10.084151755597182, 9.437023270646172),
        },
    }
    expected_changed = {
        "25": {
            "control_fill_count": 12016,
            "arm_fill_count": 12057,
            "extra_fills_in_arm": 8607,
            "missing_fills_in_arm": 8566,
            "changed_fills_symmetric_difference": 17173,
            "modified_fill_keys": 7338,
            "changed_fill_days": 2438,
            "incremental_buy_notional_inr": 6302649.1000003815,
            "incremental_sell_notional_inr": 6483815.070000142,
            "incremental_fees_inr": 15569.961263343575,
            "extra_buy_fills_in_arm": 4840,
            "missing_buy_fills_in_arm": 4765,
            "extra_sell_fills_in_arm": 3767,
            "missing_sell_fills_in_arm": 3801,
            "changed_symbol_count": 376,
        },
        "50": {
            "control_fill_count": 11989,
            "arm_fill_count": 12090,
            "extra_fills_in_arm": 8347,
            "missing_fills_in_arm": 8246,
            "changed_fills_symmetric_difference": 16593,
            "modified_fill_keys": 7078,
            "changed_fill_days": 2377,
            "incremental_buy_notional_inr": 2580107.0699998736,
            "incremental_sell_notional_inr": 2692890.9099999964,
            "incremental_fees_inr": 15488.222713541705,
            "extra_buy_fills_in_arm": 4721,
            "missing_buy_fills_in_arm": 4610,
            "extra_sell_fills_in_arm": 3626,
            "missing_sell_fills_in_arm": 3636,
            "changed_symbol_count": 375,
        },
    }
    expected_review_changes = {
        "25": {
            "order_changed_review_days": 2821,
            "order_changed_review_days_2015_2020": 1402,
            "order_changed_review_days_2021_2026": 1419,
            "changed_cash_clipped_review_days": 2146,
            "changed_cash_clipped_2015_2020": 954,
            "changed_cash_clipped_2021_2026": 1192,
            "changed_fill_review_days": 2129,
            "changed_fill_2015_2020": 947,
            "changed_fill_2021_2026": 1182,
            "changed_review_days": 2146,
            "changed_review_days_2015_2020": 954,
            "changed_review_days_2021_2026": 1192,
            "distinct_changed_symbols": 376,
            "changed_reservation_symbol_days": 5676,
            "changed_fill_rows": 9290,
        },
        "50": {
            "order_changed_review_days": 2818,
            "order_changed_review_days_2015_2020": 1398,
            "order_changed_review_days_2021_2026": 1420,
            "changed_cash_clipped_review_days": 2101,
            "changed_cash_clipped_2015_2020": 912,
            "changed_cash_clipped_2021_2026": 1189,
            "changed_fill_review_days": 2083,
            "changed_fill_2015_2020": 905,
            "changed_fill_2021_2026": 1178,
            "changed_review_days": 2101,
            "changed_review_days_2015_2020": 912,
            "changed_review_days_2021_2026": 1189,
            "distinct_changed_symbols": 371,
            "changed_reservation_symbol_days": 5557,
            "changed_fill_rows": 9089,
        },
    }
    expected_rule_stats = {
        "25": {
            "order_changed_reviews": 2795,
            "order_changed_2015_2020": 1389,
            "order_changed_2021_2026": 1406,
            "bucket1_symbol_days": 15294,
            "bucket2_symbol_days": 8948,
            "bucket3_symbol_days": 5346,
            "event_symbol_days": 18,
            "anchor_unavailable_symbol_days": 78,
            "history_unavailable_symbol_days": 0,
            "unprofitable_symbol_days": 8852,
            "consumed_fills_by_sleeve": {"0": 2951, "5": 3003, "10": 2997, "15": 3094},
        },
        "50": {
            "order_changed_reviews": 2790,
            "order_changed_2015_2020": 1387,
            "order_changed_2021_2026": 1403,
            "bucket1_symbol_days": 15320,
            "bucket2_symbol_days": 8934,
            "bucket3_symbol_days": 5334,
            "event_symbol_days": 18,
            "anchor_unavailable_symbol_days": 68,
            "history_unavailable_symbol_days": 0,
            "unprofitable_symbol_days": 8848,
            "consumed_fills_by_sleeve": {"0": 2972, "5": 3025, "10": 3026, "15": 3055},
        },
    }
    expected_invariants = {
        "25": {
            "downstream_target_set_differences": 360,
            "downstream_target_weight_differences": 360,
            "maximum_invested_pct": 99.92962344374287,
            "minimum_cash_inr": 2062.5611766896386,
        },
        "50": {
            "downstream_target_set_differences": 341,
            "downstream_target_weight_differences": 341,
            "maximum_invested_pct": 99.97570869510406,
            "minimum_cash_inr": 626.6502134458951,
        },
    }
    expected_exposure_diag = {
        "25": (
            0.998332666848904,
            16.151155906747206,
            26.03300690661623,
            0.4043036994777012,
        ),
        "50": (
            0.9982587037995093,
            14.189980186556618,
            27.296382779869088,
            -0.12097171294120912,
        ),
    }
    expected_filled = {
        "25": {
            "changed_cash_clipped_review_days": 2146,
            "symbol_rows": 8126,
            "forward_rows_total": 5676,
            "forward_rows_valid": 5569,
            "forward_rows_skipped": 107,
            "increased_rows": 3002,
            "decreased_rows": 2567,
            "mean_increased": 1.2022065750315887,
            "mean_decreased": 1.4941972325736865,
            "spread": -0.29199065754209785,
            "bucket1_incr_shares": 28428,
            "bucket1_incr_notional": 13886985.509999998,
            "bucket2_incr_shares": 26810,
            "bucket2_incr_notional": 11767337.009999992,
            "bucket3_incr_shares": -25249,
            "bucket3_incr_notional": -11729877.460000003,
            "unmapped_incr_shares": -13219,
            "unmapped_incr_notional": -7277718.95,
        },
        "50": {
            "changed_cash_clipped_review_days": 2101,
            "symbol_rows": 7972,
            "forward_rows_total": 5557,
            "forward_rows_valid": 5442,
            "forward_rows_skipped": 115,
            "increased_rows": 2980,
            "decreased_rows": 2462,
            "mean_increased": 1.115915293847634,
            "mean_decreased": 1.7070736119599503,
            "spread": -0.5911583181123163,
            "bucket1_incr_shares": 27603,
            "bucket1_incr_notional": 10805567.950000014,
            "bucket2_incr_shares": 20431,
            "bucket2_incr_notional": 7375500.600000009,
            "bucket3_incr_shares": -27814,
            "bucket3_incr_notional": -11469802.50999999,
            "unmapped_incr_shares": -5467,
            "unmapped_incr_notional": -3492575.25,
        },
    }
    for cost in ("25", "50"):
        result = payload["results"][cost]
        arm = result["arm"]
        for key, expected in expected_arm[cost].items():
            if isinstance(expected, (int, str)):
                assert arm[key] == expected
            else:
                _assert_close(arm[key], expected)
        for key, expected in expected_deltas[cost].items():
            if isinstance(expected, (int, float)):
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
        changed = result["changed_path"]
        for key, expected in expected_changed[cost].items():
            if key == "changed_fills_symmetric_difference":
                assert changed["changed_fill_events_symmetric_difference"] == expected
            elif isinstance(expected, int):
                assert changed[key] == expected
            else:
                _assert_close(changed[key], expected)
        changes = result["review_changes"]
        for key, expected in expected_review_changes[cost].items():
            assert changes[key] == expected, key
        stats = result["rule_stats"]
        for key, expected in expected_rule_stats[cost].items():
            assert stats[key] == expected, key
        inv = result["invariants"]
        for key, expected in expected_invariants[cost].items():
            if isinstance(expected, int):
                assert inv[key] == expected
            else:
                _assert_close(inv[key], expected)
        diag = result["exposure_matched_diagnostic"]
        k_value, scaled_cagr, scaled_dd, arm_minus_scaled = expected_exposure_diag[cost]
        _assert_close(diag["exposure_scale_k"], k_value, tolerance=1e-9)
        _assert_close(diag["scaled_control_cagr_pct"], scaled_cagr)
        _assert_close(diag["scaled_control_max_drawdown_pct"], scaled_dd)
        _assert_close(diag["arm_minus_scaled_cagr_pp"], arm_minus_scaled)
        filled = result["filled_vs_clipped"]
        exp_f = expected_filled[cost]
        assert (
            filled["changed_cash_clipped_review_days"]
            == exp_f["changed_cash_clipped_review_days"]
        )
        assert filled["symbol_rows"] == exp_f["symbol_rows"]
        assert filled["bucket_event_missing"] == 0
        forward = filled["forward_20_session_outcomes"]["overall"]
        assert forward["rows_total"] == exp_f["forward_rows_total"]
        assert forward["rows_valid_return"] == exp_f["forward_rows_valid"]
        assert forward["rows_skipped_return"] == exp_f["forward_rows_skipped"]
        assert forward["increased_rows"] == exp_f["increased_rows"]
        assert forward["decreased_rows"] == exp_f["decreased_rows"]
        _assert_close(forward["mean_increased_reserved_pct"], exp_f["mean_increased"])
        _assert_close(forward["mean_decreased_reserved_pct"], exp_f["mean_decreased"])
        _assert_close(forward["mean_increased_minus_decreased_pp"], exp_f["spread"])
        assert set(filled["by_bucket"]) == {"1", "2", "3", "unmapped"}
        for bucket in ("1", "2", "3", "unmapped"):
            row = filled["by_bucket"][bucket]
            if bucket in ("1", "2", "3"):
                assert (
                    row["incremental_reserved_shares"]
                    == exp_f[f"bucket{bucket}_incr_shares"]
                )
                target_notional = exp_f[f"bucket{bucket}_incr_notional"]
            else:
                assert (
                    row["incremental_reserved_shares"] == exp_f["unmapped_incr_shares"]
                )
                target_notional = exp_f["unmapped_incr_notional"]
            _assert_close(row["incremental_reserved_notional_inr"], target_notional)
    for cost in ("25", "50"):
        result = payload["results"][cost]
        invariants = result["invariants"]
        assert invariants["passed"] is True
        assert invariants["violations"] == []
        assert invariants["max_target_weight"] == pytest.approx(0.10)
        assert invariants["max_target_names"] == 10
        assert invariants["transform_invariant_checks"] == 2961
        assert invariants["set_equality_checks"] == 2961
        assert invariants["weight_equality_checks"] == 2961
        assert invariants["weight_sum_checks"] == 2961
        assert invariants["target_set_mismatches"] == 0
        assert invariants["target_weight_mismatches"] == 0
        assert invariants["maximum_invested_pct"] <= 100.0
        assert invariants["minimum_cash_inr"] >= 0.0
        assert invariants["review_rows_checked"] == 2961
        assert invariants["synthetic_no_leverage_cash_clip_passed"] is True
        stats = result["rule_stats"]
        assert stats["reviews"] == 2961
        assert stats["reorder_invariant_checks"] == 2961
        assert stats["set_equality_checks"] == 2961
        assert stats["weight_equality_checks"] == 2961
        assert stats["weight_sum_checks"] == 2961
        assert stats["reorder_violations"] == 0
        assert stats["set_violations"] == 0
        assert stats["weight_violations"] == 0
        assert stats["weight_sum_violations"] == 0
        assert set(stats["consumed_fills_by_sleeve"]) == {"0", "5", "10", "15"}
        assert all(count > 2000 for count in stats["consumed_fills_by_sleeve"].values())
        assert stats["processed_transfer_days_by_sleeve"] == {
            "0": 14,
            "5": 14,
            "10": 14,
            "15": 14,
        }
        changes = result["review_changes"]
        assert changes["alignment_ok"] is True
        assert changes["reservation_integrity_ok"] is True
        assert changes["review_count"] == 2961
        changed = result["changed_path"]
        assert changed["changed_fill_events_symmetric_difference"] == (
            changed["extra_fills_in_arm"] + changed["missing_fills_in_arm"]
        )
        diagnostics = result["exposure_matched_diagnostic"]
        assert diagnostics["status"] == "DIAGNOSTIC_ONLY"
        filled = result["filled_vs_clipped"]
        assert filled["status"] == "DIAGNOSTIC_ONLY"
        assert filled["bucket_event_missing"] == 0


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
    assert details["splits"] == {
        "25:2015_2020": True,
        "25:2021_2026": True,
        "25:ex_2021": True,
        "50:2015_2020": False,
        "50:2021_2026": True,
        "50:ex_2021": False,
    }
    assert all(details["expectancy_tail"][cost].values() for cost in ("25", "50"))
    assert all(details["turnover_fees"][cost].values() for cost in ("25", "50"))
    for cost in ("25", "50"):
        assert all(details["sample_floor"]["per_cost"][cost].values())
    assert payload["gate_details"]["sample_floor"]["required"] == {
        "changed_review_days": 100,
        "changed_review_days_2015_2020": 30,
        "changed_review_days_2021_2026": 30,
        "distinct_changed_symbols": 20,
    }
    causal = payload["causality_probe"]
    for key in (
        "prefix_invariance",
        "future_perturbation_invariance",
        "future_fill_invariance",
        "deterministic_repeat",
        "malformed_event_control_order",
        "missing_history_bucket2_safe",
    ):
        assert causal[key] is True
    assert causal["decision"] == {
        "W1": 0.1,
        "L1": 0.1,
        "N1": 0.1,
        "N2": 0.1,
    }
    assert causal["decision_order"] == ["W1", "L1", "N1", "N2"]
    assert causal["expected_order"] == ["W1", "L1", "N1", "N2"]
    assert payload["synthetic_probes"]["cash_clip_no_leverage"]["passed"] is True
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
    for gate in (
        "G0_CONTROL_PARITY",
        "G1_SAMPLE_FLOOR",
        "G2_NO_LEVERAGE_INVARIANTS",
        "G5_NO_MATERIAL_REGRESSION",
        "G7_EXPECTANCY_AND_TAIL",
        "G8_TURNOVER_FEE_STRESS",
        "G9_CAUSALITY_PROVENANCE",
    ):
        assert f"| `{gate}` | yes |" in report
    for cost in ("25", "50"):
        parity = payload["control_parity"]["per_cost"][cost]
        assert parity["observed"]["nav_sha256"] in report
        assert parity["observed"]["fills_sha256"] in report
    for snippet in (
        "16.5555",
        "14.0690",
        "47.1552",
        "45.0862",
        "26.7198",
        "27.6575",
        "417",
        "700",
        "+0.4043",
        "-0.1210",
        "2146",
        "2101",
        "376",
        "371",
        "Exposure-matched scaled control diagnostic",
        "Filled-vs-clipped symbol outcomes",
        "No promotion",
        "Control parity",
        "Audit correction",
    ):
        assert snippet in report
    # Truthful narrative boundary: per-call keys/weights are preserved, while
    # downstream cross-replay review mappings can diverge after book changes.
    assert "each review call's unchanged control target stock list" in report
    assert "Per-call pre/post reorder checks" in report
    assert "Downstream cross-replay diagnostic" in report
    assert "downstream cross-replay target-set differences" in report.lower()
    assert "360 (25 bps) and 341 (50 bps)" in report
    assert (
        "same target symbol set and identical float target weights as control on every review"
        not in report
    )
    assert "sells/quantities always identical" not in report
    assert "only dict insertion order changes" not in report
    assert "only that mapping's insertion order changes" in report
    ledger = LEDGER.read_text(encoding="utf-8")
    rows = [line for line in ledger.splitlines() if line.startswith("| WIN-CASH-01 |")]
    assert len(rows) == 1
    row = rows[0]
    for snippet in (
        "WIN-CASH-01",
        "[TESTED_REJECTED]",
        "4ca58760",
        "2027-01-02-milestone-c-winner-priority-cash-preregistration-prd.md",
        "research/rotation_challenger/win_cash_01_v1.json",
        EXPECTED_ARTIFACT_SHA256,
        EXPECTED_PAYLOAD_SHA256,
        EXPECTED_REPORT_SHA256,
        "16.5555%/14.0690%",
        "47.1552%/45.0862%",
        "26.7198%/27.6575%",
        "417/700",
        "+0.3784/−0.1442 pp",
        "+0.4142/+0.1549 pp",
        "2146/2101 changed review days",
        "954/1192 and 912/1189 halves",
        "376/371 distinct changed symbols",
        "2961/2961 reviews",
        "downstream cross-replay review-target differences 360/341",
        "cumulative Track-3 attempts 5",
        "WIN-RATCHET-01",
        "no promotion/default/shadow/broker change",
    ):
        assert snippet in row
    for marker in PRIVATE_MARKERS:
        assert marker not in row
    assert CLOSING_PATTERN.search(row) is None
