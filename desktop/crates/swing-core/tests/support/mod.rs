#![allow(dead_code)]

use serde_json::{Value, json};
use std::fs;
use std::path::{Path, PathBuf};
use tempfile::TempDir;

pub const SCAN_ID: &str = "1111111111111111111111111111111111111111111111111111111111111111";
pub const RUNTIME_ID: &str = "2222222222222222222222222222222222222222222222222222222222222222";
pub const STORAGE_ID: &str = "3333333333333333333333333333333333333333333333333333333333333333";
pub const ANALYSIS_ID: &str = "4444444444444444444444444444444444444444444444444444444444444444";
pub const MEMBER_ID: &str = "5555555555555555555555555555555555555555555555555555555555555555";
pub const MEMBER_B_ID: &str = "5656565656565656565656565656565656565656565656565656565656565656";
pub const LIFECYCLE_ID: &str = "6666666666666666666666666666666666666666666666666666666666666666";
pub const MEMBER_LIFECYCLE_ID: &str =
    "7777777777777777777777777777777777777777777777777777777777777777";
pub const MEMBER_B_LIFECYCLE_ID: &str =
    "7878787878787878787878787878787878787878787878787878787878787878";
pub const HANDLE: &str = "8888888888888888888888888888888888888888888888888888888888888888";
pub const DECISION_ID: &str = "9999999999999999999999999999999999999999999999999999999999999999";
pub const OBS_ID: &str = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";
pub const SCAN_OBS_ID: &str = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb";
pub const SETUP_ID: &str = "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc";
pub const RESPONSE_ID: &str = "dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd";
pub const DECISION_POLICY_ID: &str =
    "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee";

pub const SESSION: &str = "2026-11-30";

pub struct Fixture {
    pub root: TempDir,
}

impl Fixture {
    pub fn empty() -> Self {
        let root = tempfile::tempdir().expect("temp dir");
        fs::create_dir(root.path().join("daily-scan")).expect("daily-scan");
        let fixture = Self { root };
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            fs::set_permissions(fixture.root.path(), fs::Permissions::from_mode(0o700))
                .expect("root mode");
        }
        fixture
    }

    pub fn full() -> Self {
        let fixture = Self::empty();
        fixture.write_json("scan-2026-11-30.json", scan_page(SCAN_ID, RUNTIME_ID));
        fixture.write_json("analysis-2026-11-30.json", analysis_page(SCAN_ID));
        fixture.write_json("breadth-2026-11-30.json", breadth_page());
        fixture.write_json("lifecycle-2026-11-30.json", lifecycle_page());
        fixture.write_json("benchmark-freshness-2026-11-30.json", benchmark_page());
        fixture.write_json("research-2026-11-30.json", research_page());
        fixture.write_text("report-2026-11-30.md", REPORT_MARKDOWN);
        fixture.write_json(
            "scan-2026-11-27.json",
            scan_page(
                "1212121212121212121212121212121212121212121212121212121212121212",
                RUNTIME_ID,
            ),
        );
        fixture
    }

    pub fn daily(&self) -> PathBuf {
        self.root.path().join("daily-scan")
    }

    pub fn path(&self) -> &Path {
        self.root.path()
    }

    pub fn write_json(&self, name: &str, value: Value) {
        let bytes = serde_json::to_vec_pretty(&value).expect("json");
        self.write_bytes(name, &bytes);
    }

    pub fn write_text(&self, name: &str, text: &str) {
        self.write_bytes(name, text.as_bytes());
    }

    pub fn write_bytes(&self, name: &str, bytes: &[u8]) {
        fs::write(self.daily().join(name), bytes).expect("write artifact");
    }

    pub fn remove(&self, name: &str) {
        fs::remove_file(self.daily().join(name)).expect("remove artifact");
    }
}

pub fn secure_tempdir() -> TempDir {
    let directory = tempfile::tempdir().expect("temp dir");
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        fs::set_permissions(directory.path(), fs::Permissions::from_mode(0o700))
            .expect("temp mode");
    }
    directory
}

pub fn scan_page(scan_id: &str, runtime_id: &str) -> Value {
    json!({
        "schema": "scan-decision-evidence-envelope@v1",
        "decision_evidence_handle": HANDLE,
        "scan": {
            "schema": "swing-trade-scan@v3",
            "result_identity_sha256": scan_id,
            "runtime_code_identity_sha256": runtime_id,
            "storage_root_sha256": STORAGE_ID,
            "scan_timestamp": "2026-11-30T15:00:34.152427Z",
            "universe_type": "NIFTY_200",
            "total_stocks_scanned": 3,
            "evaluated_symbols": ["AAA", "BBB", "CCC"],
            "eligible_count": 2,
            "ineligible_count": 0,
            "unknown_count": 1,
            "candidate_count": 2,
            "priority_validated_candidate_count": 0,
            "tier2_fallback_triggered": false,
            "benchmark_median_return_20d": "+1.00%",
            "market_regime": {
                "regime": "RANGE_OR_TRANSITION",
                "uptrend_percent": "20.0%",
                "downtrend_percent": "10.0%",
                "total_cohort_size": 3
            },
            "candidates": [
                candidate("AAA", "INE000A01001", "NIFTY_100", "PASS", "PENDING", "FAIL"),
                candidate("BBB", "INE000B01002", "NIFTY_200_EX_NIFTY_100", "FAIL", "PASS", "PENDING")
            ],
            "other_stocks": [
                {
                    "symbol": "CCC",
                    "decision": "UNKNOWN",
                    "failed_rule": "CAUSAL_EVENT_CONTINUITY_UNAVAILABLE",
                    "safety_status": "ELIGIBLE",
                    "industry": "Capital Goods",
                    "current_price_inr": "100"
                }
            ],
            "universe_evidence": {
                "universe": "NIFTY_200",
                "window_start": "2026-11-30",
                "window_end": "2026-11-30",
                "retrieved_at": "2026-11-30T14:00:00Z",
                "nifty200_source_url": "https://example.invalid/nifty200.csv",
                "nifty200_source_sha256": STORAGE_ID,
                "nifty100_source_url": "https://example.invalid/nifty100.csv",
                "nifty100_source_sha256": RUNTIME_ID
            }
        }
    })
}

fn candidate(
    symbol: &str,
    isin: &str,
    universe_tier: &str,
    _candle_status: &str,
    _retest_status: &str,
    _weekly_status: &str,
) -> Value {
    let (broken_high, price, stop, risk) = if symbol == "AAA" {
        ("100.00", "102.00", "90.00", "12.00")
    } else {
        ("200.00", "205.00", "180.00", "25.00")
    };
    json!({
        "schema": "swing-trade-candidate@v3",
        "symbol": symbol,
        "isin": isin,
        "exchange": "NSE",
        "universe_tier": universe_tier,
        "decision": "RESEARCH_CANDIDATE",
        "candidate_summary": {
            "age_completed_sessions": 5,
            "breakout_distance": {
                "percent": "+2.00%",
                "state": "ABOVE_BROKEN_HIGH",
                "stop_span_inr": "2.00"
            },
            "broken_high_level_inr": broken_high,
            "current_price_inr": price,
            "event_session": "2026-11-20",
            "industry": "Financial Services",
            "invalidation_condition": "Daily close strictly below supporting stop reference",
            "price_action_quality": {
                "body_percent": "81.00%",
                "candle_direction": "BULLISH",
                "quality": "DECISIVE_BODY"
            },
            "relative_strength": {
                "excess_return": "+1.50%",
                "relative_strength": "OUTPERFORMING",
                "return_20d": "+3.00%"
            },
            "risk_per_share_inr": risk,
            "sector_participation": {
                "industry_candidate_count": 2,
                "industry_name": "Financial Services",
                "industry_total_stocks": 10,
                "peer_candidates": ["AAA", "BBB"],
                "sector_participation_rate": "20.0%"
            },
            "setup_direction": "UP",
            "setup_event": "BOS",
            "supporting_stop_reference_inr": stop,
            "volume_analysis": {
                "breakout_volume": 1000000,
                "rvol": "2.50x",
                "twenty_day_avg_volume": 400000,
                "volume_expansion": true
            }
        },
        "policy_decision": {
            "disposition": "RESEARCH_CANDIDATE",
            "decision_code": "SUPPORTED_CAUSAL_POLICY_PASSED",
            "decision_identity_sha256": DECISION_ID,
            "current_observation_identity_sha256": OBS_ID,
            "decision_policy": {
                "identifier": "supported-signal-decision-policy@v2",
                "identity_sha256": DECISION_POLICY_ID,
                "safety_policy_identifier": "supported-signal-safety-policy@v1"
            },
            "causal_evidence": {
                "candidate_age_sessions": 5,
                "candidate_age_status": "OBSERVED",
                "continuity_reason": "SAME_ADMITTED_EVENT_AND_ANCHOR",
                "continuity_status": "SAME_EVENT",
                "invalidation_reason": "NO_LATER_CHOCH_OF_ORIGINAL_HL",
                "invalidation_status": "NO_CONTRADICTION_OBSERVED",
                "level_relation": "ABOVE",
                "level_status": "OBSERVED",
                "setup_evidence_identity_sha256": SETUP_ID
            },
            "analytical_scope": [
                {
                    "family": "MARKET_STRUCTURE_AND_PRICE_ACTION",
                    "disposition": "REUSE_REQUIRED",
                    "reason": "bounded causal policy"
                },
                {
                    "family": "FUNDAMENTALS_NEWS_SURVEILLANCE_AND_BROADER_PATTERNS",
                    "disposition": "DEFERRED",
                    "reason": "These families need their own source and decision contracts."
                }
            ]
        },
        "safety_eligibility": {
            "explanation_ledger": [
                {
                    "rule_id": "CANONICAL_NSE_EQUITY_IDENTITY",
                    "outcome": "PASS",
                    "reason_code": "RETAINED_NSE_EQUITY_IDENTITY_BOUND",
                    "explanation": "The retained observation binds one NSE equity symbol and ISIN.",
                    "derived_measurements": {"latest_completed_session": "2026-11-30"},
                    "evidence_references": {"mapping_identity_sha256": MEMBER_ID}
                },
                {
                    "rule_id": "CURRENT_QUOTE_FRESHNESS_AND_INTEGRITY",
                    "outcome": "PASS",
                    "reason_code": "CURRENT_QUOTE_IS_FRESH_AND_INTERNALLY_COHERENT",
                    "explanation": "The quote is fresh and internally coherent.",
                    "derived_measurements": {"market_state": "CLOSED"},
                    "evidence_references": {}
                }
            ]
        },
        "ai_guidance": {
            "allowed_claims": ["State the display projection shows a BOS setup."],
            "forbidden_claims": ["Do not set speculative target prices."]
        },
        "optional_context": {
            "first_inclusion_close_relation": null,
            "first_inclusion_close_status": "NO_INCLUSION",
            "level_range_inclusion_observed": false,
            "level_range_inclusion_status": "OBSERVED"
        }
    })
}

pub fn analysis_page(scan_id: &str) -> Value {
    json!({
        "schema": "swing-analysis@v2",
        "latest_session": SESSION,
        "report_identity_sha256": ANALYSIS_ID,
        "scan_result_identity_sha256": scan_id,
        "scan_runtime_code_identity_sha256": RUNTIME_ID,
        "scan_timestamp": "2026-11-30T15:00:34.152427Z",
        "policy": {
            "schema": "swing-analysis-policy@v1",
            "mode": "PROVISIONAL_RESEARCH",
            "gate_counts": {
                "ATR_AVAILABLE": {"PASS": 2},
                "VOLUME_EXPANSION": {"PASS": 2},
                "CANDLE_BODY_QUALITY": {"PASS": 1, "FAIL": 1},
                "RETEST_CONFIRMED": {"PASS": 1, "PENDING": 1},
                "WEEKLY_TREND_UP": {"FAIL": 1, "PENDING": 1},
                "DEMAND_ZONE_VALID": {"PASS": 2},
                "EXTENSION_WITHIN_2_ATR": {"PASS": 2},
                "RISK_POSITIVE": {"PASS": 2}
            },
            "outcome_counts": {"QUALIFIED": 0, "WATCH": 0, "NOT_QUALIFIED": 2, "INSUFFICIENT": 0}
        },
        "research_tier": {
            "schema": "swing-analysis-research-tier@v1",
            "mode": "PROVISIONAL_RESEARCH",
            "tier_counts": {"RESEARCH_QUALIFIED": 0, "RESEARCH_WATCH": 1, "NOT_QUALIFIED": 1, "INSUFFICIENT": 0}
        },
        "members": [
            analysis_member("AAA", "INE000A01001", MEMBER_ID, "RESEARCH_WATCH", "PASS", "PENDING", "FAIL"),
            analysis_member("BBB", "INE000B01002", MEMBER_B_ID, "NOT_QUALIFIED", "FAIL", "PASS", "PENDING")
        ]
    })
}

fn analysis_member(
    symbol: &str,
    isin: &str,
    member_id: &str,
    tier: &str,
    candle_status: &str,
    retest_status: &str,
    weekly_status: &str,
) -> Value {
    json!({
        "symbol": symbol,
        "isin": isin,
        "exchange": "NSE",
        "analysis_identity_sha256": member_id,
        "latest_session": SESSION,
        "event_session": "2026-11-20",
        "atr20": "10.00",
        "atr_percent": "2.00",
        "history": {
            "first_session": "2025-11-24",
            "last_session": SESSION,
            "sessions": 252
        },
        "provider_history": {
            "request_count": 1,
            "response_sha256s": [RESPONSE_ID],
            "retrieved_at": "2026-11-30T15:00:00+00:00"
        },
        "flags": if weekly_status == "FAIL" { json!(["RETEST_NOT_CONFIRMED", "WEEKLY_TREND_NOT_UP"]) } else { json!(["WEEKLY_TREND_NOT_UP"]) },
        "policy": {
            "failed_gates": if weekly_status == "FAIL" { json!(["WEEKLY_TREND_UP"]) } else { json!(["CANDLE_BODY_QUALITY"]) },
            "gates": [
                gate("ATR_AVAILABLE", "PASS", json!("10.00"), "atr20 present"),
                gate("VOLUME_EXPANSION", "PASS", json!("2.50"), ">=1.50x prior 20-session average"),
                gate("CANDLE_BODY_QUALITY", candle_status, json!({"body_percent": "81.00", "direction": "BULLISH"}), "bullish body >=60% of event range"),
                gate("RETEST_CONFIRMED", retest_status, json!("NO_RETEST"), "state == RETEST_CONFIRMED"),
                gate("WEEKLY_TREND_UP", weekly_status, json!("DOWNTREND"), "weekly trend == UPTREND"),
                gate("DEMAND_ZONE_VALID", "PASS", json!({"kind": "LAST_BEARISH_CANDLE", "latest_close": "102.00", "zone_low": "90.00"}), "zone available and latest close >= zone low"),
                gate("EXTENSION_WITHIN_2_ATR", "PASS", json!("0.50"), "<=2.00 ATR above broken high"),
                gate("RISK_POSITIVE", "PASS", json!("1.20"), "latest close above structural stop")
            ]
        },
        "research_tier": {
            "schema": "swing-analysis-research-tier@v1",
            "mode": "PROVISIONAL_RESEARCH",
            "tier": tier,
            "flags": if weekly_status == "FAIL" { json!(["VOLUME_EXPANSION_STRONG", "WEEKLY_TREND_UP_WEAK", "RETEST_CONFIRMED_PENDING"]) } else { json!(["CANDLE_BODY_QUALITY_WEAK"]) },
            "hard_gates": [
                gate("ATR_AVAILABLE", "PASS", json!("10.00"), "atr20 present"),
                gate("EXTENSION_WITHIN_2_ATR", "PASS", json!("0.50"), "<=2.00 ATR"),
                gate("RISK_POSITIVE", "PASS", json!("1.20"), "close above structural stop"),
                gate("RETEST_CONFIRMED", retest_status, json!("NO_RETEST"), "state != BELOW_LEVEL"),
                gate("DEMAND_ZONE_VALID", "PASS", json!({"kind": "LAST_BEARISH_CANDLE", "latest_close": "102.00", "zone_low": "90.00"}), "zone available and close >= zone low"),
                gate("RISK_WITHIN_3_5_ATR", "PASS", json!("1.20"), "<=3.50 ATR")
            ],
            "soft_gates": [
                {"id": "VOLUME_EXPANSION", "observed": "2.50", "requirement": ">=1.50 prior-median ratio strong", "strength": "STRONG"},
                {"id": "WEEKLY_TREND_UP", "observed": "DOWNTREND", "requirement": "UPTREND strong", "strength": "WEAK"},
                {"id": "CANDLE_BODY_QUALITY", "observed": {"body_percent": "81.00", "direction": "BULLISH"}, "requirement": "bullish >=60% strong", "strength": "STRONG"}
            ],
            "weak_soft_gates": []
        },
        "volume": {
            "event_volume": 1000000,
            "prior_average": "400000.00",
            "prior_median": "350000.00",
            "prior_sessions": 20,
            "ratio": "2.50"
        },
        "weekly": {
            "trend": "DOWNTREND",
            "twenty_week_average": "99.00",
            "last_week_close": "102.00",
            "above_twenty_week_average": true,
            "weeks": 10,
            "sessions": 50
        },
        "retest": {
            "state": "NO_RETEST",
            "sessions_after_event": 5,
            "last_close": "102.00",
            "low_since_event": "95.00"
        },
        "demand_zone": {
            "low": "90.00",
            "high": "95.00",
            "kind": "LAST_BEARISH_CANDLE",
            "origin_session": "2026-11-18",
            "tested_after_event": false
        },
        "levels": {
            "broken_high": "100.00",
            "display_stop": "90.00",
            "structural_stop": "89.00",
            "structural_stop_source": "POLICY_STRUCTURAL",
            "risk_per_share": "12.00",
            "risk_atr": "1.20",
            "extension_atr": "0.50",
            "support_distance_atr": "0.20",
            "resistance_distance_atr": "0.30",
            "nearest_support": {"kind": "SWING_LOW", "last_session": "2026-11-01", "price": "95.00", "touches": 2},
            "nearest_resistance": {"kind": "SWING_HIGH", "last_session": "2026-10-01", "price": "105.00", "touches": 3},
            "support": [
                {"kind": "SWING_LOW", "last_session": "2026-11-01", "price": "95.00", "touches": 2}
            ],
            "resistance": [
                {"kind": "SWING_HIGH", "last_session": "2026-10-01", "price": "105.00", "touches": 3}
            ]
        }
    })
}

fn gate(id: &str, status: &str, observed: Value, requirement: &str) -> Value {
    json!({
        "id": id,
        "status": status,
        "observed": observed,
        "requirement": requirement
    })
}

pub fn breadth_page() -> Value {
    json!({
        "schema": "market-breadth-trend@v1",
        "caveat": "Member structure breadth over the scanned universe, not an index.",
        "sessions_observed": 2,
        "unavailable_evidence_records": 1,
        "window": {"first": "2026-11-27", "last": SESSION},
        "uptrend_first_percent": "25.0%",
        "uptrend_last_percent": "20.0%",
        "uptrend_endpoint_change_pp": "-5.00",
        "downtrend_first_percent": "5.0%",
        "downtrend_last_percent": "10.0%",
        "downtrend_endpoint_change_pp": "5.00",
        "trend": "DETERIORATING",
        "trend_measure": "uptrend_fitted_change",
        "confluence": "CONFLICTING",
        "threshold_pp": "2.0",
        "minimum_sessions_for_trend": 3,
        "sessions": [
            {"session": "2026-11-27", "regime": "RANGE_OR_TRANSITION", "uptrend_percent": "25.0%", "downtrend_percent": "5.0%", "cohort_size": 3, "candidates": 2, "eligible": 2, "ineligible": 0, "unknown": 1},
            {"session": SESSION, "regime": "RANGE_OR_TRANSITION", "uptrend_percent": "20.0%", "downtrend_percent": "10.0%", "cohort_size": 3, "candidates": 2, "eligible": 2, "ineligible": 0, "unknown": 1}
        ]
    })
}

pub fn lifecycle_page() -> Value {
    json!({
        "schema": "swing-lifecycle@v1",
        "report_identity_sha256": LIFECYCLE_ID,
        "analysis_report_identity_sha256": ANALYSIS_ID,
        "scan_result_identity_sha256": SCAN_ID,
        "scan_runtime_code_identity_sha256": RUNTIME_ID,
        "scan_timestamp": "2026-11-30T15:00:34.152427Z",
        "universe_type": "NIFTY_200",
        "members": [
            lifecycle_member("AAA", MEMBER_LIFECYCLE_ID),
            lifecycle_member("BBB", MEMBER_B_LIFECYCLE_ID)
        ]
    })
}

fn lifecycle_member(symbol: &str, identity: &str) -> Value {
    json!({
        "symbol": symbol,
        "industry": null,
        "decision": "RESEARCH_CANDIDATE",
        "lifecycle_identity_sha256": identity,
        "stages": [
            {"id": "UNIVERSE", "status": "PASS", "observed": {"membership": "NIFTY_200"}},
            {"id": "DATA", "status": "PASS", "observed": {"status": "PASS"}},
            {"id": "SAFETY", "status": "PASS", "observed": {"status": "ELIGIBLE"}},
            {"id": "STRUCTURE", "status": "PASS", "observed": {"structure": "CONFIRMED", "trend": "UPTREND", "pivots": 7}},
            {"id": "POLICY", "status": "PASS", "observed": {"decision": "RESEARCH_CANDIDATE"}},
            {"id": "CANDIDATE_ANALYSIS", "status": "FAIL", "observed": {"outcome": "NOT_QUALIFIED"}},
            {"id": "BASKET", "status": "FAIL", "observed": {"basis": "candidate_analysis_outcome", "outcome": "NOT_QUALIFIED"}}
        ]
    })
}

pub fn benchmark_page() -> Value {
    json!({
        "schema": "benchmark-freshness@v1",
        "store_namespace": "adjusted_daily/provider=test",
        "store_last_session": SESSION,
        "expected_session": SESSION,
        "state": "FRESH",
        "caveat": "Advisory only. A stale benchmark store makes relative strength describe an earlier market."
    })
}

pub fn research_page() -> Value {
    json!({
        "contract_version": "agent-current-research-run@v2",
        "jointly_comparable": false,
        "comparison_reason": "Independent current stock observations.",
        "limitations": [
            "Independent current stock observations; no common acquisition cutoff.",
            "Context not acquired; facts are not trade eligibility or recommendation."
        ],
        "members": [
            {
                "requested_symbol": "AAA",
                "canonical_stock": {
                    "effective_symbol": "AAA",
                    "exchange": "NSE",
                    "isin": "INE000A01001",
                    "mapping_identity_sha256": MEMBER_ID
                },
                "research_status": "NOT_READY",
                "research_code": "QUESTION_NOT_READY",
                "research_stage": "complete",
                "selected_evidence_end_session": SESSION,
                "latest_official_completed_session": SESSION,
                "lag_official_sessions": 0,
                "price_basis": "BHARATSTOCK_SOURCE_REPORTED_OHLC",
                "data_selection_time": "2026-11-30T15:15:30Z",
                "research_evidence_known_at": "2026-11-30T15:15:32Z",
                "research_result_identity_sha256": MEMBER_ID,
                "context": [
                    {"feature": "EVENT_NOTICES", "availability": "NOT_ATTEMPTED", "reason": "RETAINED_CONTEXT_NOT_PROVIDED"},
                    {"feature": "MARKET_REGIME", "availability": "NOT_ATTEMPTED", "reason": "RETAINED_CONTEXT_NOT_PROVIDED"}
                ],
                "features": {
                    "MARKET_STRUCTURE": {
                        "availability": "OBSERVED",
                        "support": "SUPPORTED",
                        "comparability": "SUPPORTED",
                        "fact": {"session": SESSION, "structure_state": "CONFIRMED", "trend": "UPTREND"},
                        "known_at": "2026-11-30T15:15:32Z",
                        "source_profile": "BHARATSTOCK_CAPTURE_FORWARD_DAILY_V3"
                    }
                }
            }
        ]
    })
}

pub const REPORT_MARKDOWN: &str = "# Research pass — run label 2026-11-30\n\n## Candidates\n\n| Symbol | Tier |\n|---|---|\n| AAA | RESEARCH_WATCH |\n\n## Boundary\n\nEvery value above is copied from a retained artifact. This report makes no recommendation, target, ranking, or performance claim.\n";

pub fn read_fixture_bytes(root: &Path, name: &str) -> Vec<u8> {
    fs::read(root.join("daily-scan").join(name)).expect("read fixture")
}
