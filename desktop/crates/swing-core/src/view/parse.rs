use super::model::*;
use super::value::*;
use crate::artifacts::RawArtifact;
use serde_json::Value;

pub const EXPECTED_GATE_IDS: [&str; 8] = [
    "ATR_AVAILABLE",
    "VOLUME_EXPANSION",
    "CANDLE_BODY_QUALITY",
    "RETEST_CONFIRMED",
    "WEEKLY_TREND_UP",
    "DEMAND_ZONE_VALID",
    "EXTENSION_WITHIN_2_ATR",
    "RISK_POSITIVE",
];

pub const SCAN_ENVELOPE_SCHEMA: &str = "scan-decision-evidence-envelope@v1";
pub const SCAN_SCHEMA: &str = "swing-trade-scan@v3";
pub const ANALYSIS_SCHEMA: &str = "swing-analysis@v2";
pub const BREADTH_SCHEMA: &str = "market-breadth-trend@v1";
pub const LIFECYCLE_SCHEMA: &str = "swing-lifecycle@v1";
pub const BENCHMARK_SCHEMA: &str = "benchmark-freshness@v1";

pub fn parse_scan(raw: &RawArtifact) -> Result<ScanView, String> {
    let root = raw.json.as_ref().ok_or("scan is not JSON")?;
    let top_schema = root.get("schema").and_then(Value::as_str);
    let (scan, envelope_schema) = if top_schema == Some(SCAN_ENVELOPE_SCHEMA) {
        (
            root.get("scan")
                .and_then(Value::as_object)
                .ok_or("envelope has no scan object")?,
            Some(SCAN_ENVELOPE_SCHEMA.to_string()),
        )
    } else {
        (root.as_object().ok_or("scan is not an object")?, None)
    };

    let schema = scan
        .get("schema")
        .and_then(Value::as_str)
        .ok_or("scan schema is missing")?
        .to_string();

    let candidates = scan
        .get("candidates")
        .and_then(Value::as_array)
        .ok_or("scan candidates array is missing")?;
    let market_regime = scan
        .get("market_regime")
        .and_then(Value::as_object)
        .ok_or("scan market_regime object is missing")?;

    let candidates = candidates
        .iter()
        .map(parse_candidate)
        .collect::<Result<Vec<_>, _>>()?;
    ensure_unique_symbols(
        candidates.iter().map(|candidate| &candidate.symbol),
        "candidate",
    )?;

    let other_stocks = scan
        .get("other_stocks")
        .and_then(Value::as_array)
        .map(|items| items.iter().filter_map(parse_other_stock).collect())
        .unwrap_or_default();

    let universe_evidence = scan.get("universe_evidence").and_then(|value| {
        value.as_object().map(|_| UniverseEvidenceView {
            universe: text_at(value, &["universe"]),
            window_start: text_at(value, &["window_start"]),
            window_end: text_at(value, &["window_end"]),
            retrieved_at: text_at(value, &["retrieved_at"]),
            nifty500_source_url: text_at(value, &["nifty500_source_url"]),
            nifty500_source_sha256: text_at(value, &["nifty500_source_sha256"]),
            nifty200_source_url: text_at(value, &["nifty200_source_url"]),
            nifty200_source_sha256: text_at(value, &["nifty200_source_sha256"]),
            nifty100_source_url: text_at(value, &["nifty100_source_url"]),
            nifty100_source_sha256: text_at(value, &["nifty100_source_sha256"]),
        })
    });

    Ok(ScanView {
        schema,
        envelope_schema,
        universe_type: text(scan.get("universe_type").unwrap_or(&Value::Null)),
        total_stocks: required_count(scan, "total_stocks_scanned")?,
        evaluated_count: scan
            .get("evaluated_symbols")
            .and_then(Value::as_array)
            .map(|items| items.len() as u64)
            .unwrap_or(0),
        eligible_count: required_count(scan, "eligible_count")?,
        ineligible_count: required_count(scan, "ineligible_count")?,
        unknown_count: required_count(scan, "unknown_count")?,
        candidate_count: required_count(scan, "candidate_count")?,
        priority_validated_candidate_count: scan
            .get("priority_validated_candidate_count")
            .and_then(Value::as_u64)
            .unwrap_or(0),
        tier2_fallback_triggered: scan
            .get("tier2_fallback_triggered")
            .and_then(Value::as_bool)
            .unwrap_or(false),
        benchmark_median_return_20d: text_in(scan, "benchmark_median_return_20d"),
        market_regime: MarketRegimeView {
            regime: text_in(market_regime, "regime"),
            uptrend_percent: text_in(market_regime, "uptrend_percent"),
            downtrend_percent: text_in(market_regime, "downtrend_percent"),
            total_cohort_size: market_regime
                .get("total_cohort_size")
                .and_then(Value::as_u64),
        },
        scan_timestamp: text_in(scan, "scan_timestamp"),
        result_identity: text_in(scan, "result_identity_sha256"),
        runtime_identity: text_in(scan, "runtime_code_identity_sha256"),
        storage_root_identity: text_in(scan, "storage_root_sha256"),
        evidence_handle: root
            .get("decision_evidence_handle")
            .and_then(Value::as_str)
            .map(str::to_string)
            .or_else(|| {
                scan.get("decision_evidence_handle")
                    .and_then(Value::as_str)
                    .map(str::to_string)
            }),
        candidates,
        other_stocks,
        universe_evidence,
        raw: raw.json.clone().unwrap_or(Value::Null),
    })
}

fn required_count(scan: &serde_json::Map<String, Value>, key: &str) -> Result<u64, String> {
    scan.get(key)
        .and_then(|value| match value {
            Value::Number(number) => number.as_u64(),
            Value::String(value) => value.parse().ok(),
            _ => None,
        })
        .ok_or_else(|| format!("scan field {key} is missing or not a count"))
}

fn parse_candidate(value: &Value) -> Result<CandidateView, String> {
    let symbol = text_at(value, &["symbol"]).ok_or("candidate symbol is missing")?;
    let summary = value.get("candidate_summary").unwrap_or(&Value::Null);
    let policy = value.get("policy_decision").unwrap_or(&Value::Null);
    let safety = value.get("safety_eligibility").unwrap_or(&Value::Null);
    let guidance = value.get("ai_guidance").unwrap_or(&Value::Null);

    let analytical_scope = rows_at(policy, &["analytical_scope"])
        .iter()
        .map(|row| AnalyticalScopeRow {
            family: text_at(row, &["family"]).unwrap_or_default(),
            disposition: text_at(row, &["disposition"]).unwrap_or_default(),
            reason: text_at(row, &["reason"]).unwrap_or_default(),
        })
        .collect();

    Ok(CandidateView {
        symbol,
        isin: text_at(value, &["isin"]),
        exchange: text_at(value, &["exchange"]),
        universe_tier: text_at(value, &["universe_tier"]),
        decision: text_at(value, &["decision"]),
        summary: CandidateSummaryView {
            setup_event: text_at(summary, &["setup_event"]),
            setup_direction: text_at(summary, &["setup_direction"]),
            event_session: text_at(summary, &["event_session"]),
            age_completed_sessions: summary
                .get("age_completed_sessions")
                .and_then(Value::as_u64),
            current_price_inr: text_at(summary, &["current_price_inr"]),
            broken_high_inr: text_at(summary, &["broken_high_level_inr"]),
            supporting_stop_inr: text_at(summary, &["supporting_stop_reference_inr"]),
            risk_per_share_inr: text_at(summary, &["risk_per_share_inr"]),
            vs_level_percent: text_at(summary, &["breakout_distance", "percent"]),
            breakout_state: text_at(summary, &["breakout_distance", "state"]),
            breakout_stop_span_inr: text_at(summary, &["breakout_distance", "stop_span_inr"]),
            rvol: text_at(summary, &["volume_analysis", "rvol"]),
            breakout_volume: summary
                .get("volume_analysis")
                .and_then(|value| value.get("breakout_volume"))
                .and_then(Value::as_u64),
            twenty_day_avg_volume: summary
                .get("volume_analysis")
                .and_then(|value| value.get("twenty_day_avg_volume"))
                .and_then(Value::as_u64),
            volume_expansion: bool_at(summary, &["volume_analysis", "volume_expansion"]),
            body_percent: text_at(summary, &["price_action_quality", "body_percent"]),
            candle_direction: text_at(summary, &["price_action_quality", "candle_direction"]),
            candle_quality: text_at(summary, &["price_action_quality", "quality"]),
            relative_strength: text_at(summary, &["relative_strength", "relative_strength"]),
            excess_return: text_at(summary, &["relative_strength", "excess_return"]),
            return_20d: text_at(summary, &["relative_strength", "return_20d"]),
            industry: text_at(summary, &["industry"]),
            industry_candidate_count: summary
                .get("sector_participation")
                .and_then(|value| value.get("industry_candidate_count"))
                .and_then(Value::as_u64),
            industry_total_stocks: summary
                .get("sector_participation")
                .and_then(|value| value.get("industry_total_stocks"))
                .and_then(Value::as_u64),
            sector_participation_rate: text_at(
                summary,
                &["sector_participation", "sector_participation_rate"],
            ),
            peer_candidates: string_list_at(summary, &["sector_participation", "peer_candidates"]),
            invalidation_condition: text_at(summary, &["invalidation_condition"]),
        },
        gates: Vec::new(),
        policy_decision: PolicyDecisionView {
            disposition: text_at(policy, &["disposition"]),
            decision_code: text_at(policy, &["decision_code"]),
            decision_identity: text_at(policy, &["decision_identity_sha256"]),
            current_observation_identity: text_at(policy, &["current_observation_identity_sha256"]),
            decision_policy_identifier: text_at(policy, &["decision_policy", "identifier"]),
            decision_policy_identity: text_at(policy, &["decision_policy", "identity_sha256"]),
            safety_policy_identifier: text_at(
                policy,
                &["decision_policy", "safety_policy_identifier"],
            ),
            causal_evidence: CausalEvidenceView {
                candidate_age_sessions: policy
                    .get("causal_evidence")
                    .and_then(|value| value.get("candidate_age_sessions"))
                    .and_then(Value::as_u64),
                candidate_age_status: text_at(policy, &["causal_evidence", "candidate_age_status"]),
                continuity_status: text_at(policy, &["causal_evidence", "continuity_status"]),
                continuity_reason: text_at(policy, &["causal_evidence", "continuity_reason"]),
                invalidation_status: text_at(policy, &["causal_evidence", "invalidation_status"]),
                invalidation_reason: text_at(policy, &["causal_evidence", "invalidation_reason"]),
                level_status: text_at(policy, &["causal_evidence", "level_status"]),
                level_relation: text_at(policy, &["causal_evidence", "level_relation"]),
                setup_evidence_identity: text_at(
                    policy,
                    &["causal_evidence", "setup_evidence_identity_sha256"],
                ),
            },
            eligibility_rules: parse_safety_rules(
                policy.get("eligibility").unwrap_or(&Value::Null),
            ),
        },
        safety: SafetyView {
            overall: text_at(safety, &["status"]).or_else(|| text_at(safety, &["outcome"])),
            rules: parse_safety_rules(safety),
        },
        analytical_scope,
        ai_guidance: AiGuidanceView {
            allowed_claims: string_list_at(guidance, &["allowed_claims"]),
            forbidden_claims: string_list_at(guidance, &["forbidden_claims"]),
        },
        optional_context: value.get("optional_context").cloned(),
        analysis_join: JoinStatus::NoMember,
        analysis_member: None,
        raw: value.clone(),
    })
}

fn parse_safety_rules(value: &Value) -> Vec<SafetyRuleView> {
    rows_at(value, &["explanation_ledger"])
        .iter()
        .map(|rule| SafetyRuleView {
            rule_id: text_at(rule, &["rule_id"]),
            outcome: text_at(rule, &["outcome"]),
            reason_code: text_at(rule, &["reason_code"]),
            explanation: text_at(rule, &["explanation"]),
            derived_measurements: value_at(rule, &["derived_measurements"]),
            evidence_references: value_at(rule, &["evidence_references"]),
        })
        .collect()
}

fn parse_other_stock(value: &Value) -> Option<OtherStockView> {
    Some(OtherStockView {
        symbol: text_at(value, &["symbol"])?,
        decision: text_at(value, &["decision"]),
        failed_rule: text_at(value, &["failed_rule"]),
        safety_status: text_at(value, &["safety_status"]),
        industry: text_at(value, &["industry"]),
        current_price_inr: text_at(value, &["current_price_inr"]),
    })
}

pub fn parse_analysis(raw: &RawArtifact) -> Result<AnalysisView, String> {
    let value = raw.json.as_ref().ok_or("analysis is not JSON")?;
    let schema = text_at(value, &["schema"]).ok_or("analysis schema is missing")?;
    let latest_session =
        text_at(value, &["latest_session"]).ok_or("analysis latest_session is missing")?;
    let members = value
        .get("members")
        .and_then(Value::as_array)
        .ok_or("analysis members array is missing")?;

    let policy = value.get("policy").unwrap_or(&Value::Null);
    if !policy.is_null() && !policy.is_object() {
        return Err("analysis policy is not an object".to_string());
    }
    let tier = value.get("research_tier").unwrap_or(&Value::Null);
    if !tier.is_null() && !tier.is_object() {
        return Err("analysis research_tier is not an object".to_string());
    }

    let members = members
        .iter()
        .map(parse_analysis_member)
        .collect::<Result<Vec<_>, _>>()?;
    ensure_unique_symbols(
        members.iter().map(|member| &member.symbol),
        "analysis member",
    )?;

    Ok(AnalysisView {
        schema,
        latest_session,
        report_identity: text_at(value, &["report_identity_sha256"]),
        scan_result_identity: text_at(value, &["scan_result_identity_sha256"]),
        scan_runtime_identity: text_at(value, &["scan_runtime_code_identity_sha256"]),
        scan_timestamp: text_at(value, &["scan_timestamp"]),
        policy_schema: text_at(policy, &["schema"]),
        policy_mode: text_at(policy, &["mode"]),
        gate_counts: value_at(policy, &["gate_counts"]),
        outcome_counts: value_at(policy, &["outcome_counts"]),
        tier_schema: text_at(tier, &["schema"]),
        tier_mode: text_at(tier, &["mode"]),
        tier_counts: value_at(tier, &["tier_counts"]),
        members,
        raw: value.clone(),
    })
}

fn parse_analysis_member(value: &Value) -> Result<AnalysisMemberView, String> {
    let symbol = text_at(value, &["symbol"]).ok_or("analysis member symbol is missing")?;
    let policy = value.get("policy").unwrap_or(&Value::Null);
    if !policy.is_null() && !policy.is_object() {
        return Err(format!("analysis member {symbol} policy is not an object"));
    }
    let (gates, gate_warnings) = build_gate_matrix(rows_at(policy, &["gates"]))?;

    let tier = value.get("research_tier").filter(|value| value.is_object());
    let tier = tier.map(|tier| ResearchTierView {
        schema: text_at(tier, &["schema"]),
        mode: text_at(tier, &["mode"]).unwrap_or_else(|| "UNAVAILABLE".to_string()),
        tier: text_at(tier, &["tier"]).unwrap_or_else(|| "UNAVAILABLE".to_string()),
        flags: string_list_at(tier, &["flags"]),
        hard_gates: parse_tier_gates(rows_at(tier, &["hard_gates"])),
        soft_gates: parse_tier_gates(rows_at(tier, &["soft_gates"])),
        weak_soft_gates: string_list_at(tier, &["weak_soft_gates"]),
    });

    Ok(AnalysisMemberView {
        symbol,
        isin: text_at(value, &["isin"]),
        exchange: text_at(value, &["exchange"]),
        analysis_identity: text_at(value, &["analysis_identity_sha256"]),
        latest_session: text_at(value, &["latest_session"]),
        event_session: text_at(value, &["event_session"]),
        atr20: text_at(value, &["atr20"]),
        atr_percent: text_at(value, &["atr_percent"]),
        volume: VolumeView {
            event_volume: value
                .get("volume")
                .and_then(|value| value.get("event_volume"))
                .and_then(Value::as_u64),
            prior_average: text_at(value, &["volume", "prior_average"]),
            prior_median: text_at(value, &["volume", "prior_median"]),
            prior_sessions: value
                .get("volume")
                .and_then(|value| value.get("prior_sessions"))
                .and_then(Value::as_u64),
            ratio: text_at(value, &["volume", "ratio"]),
        },
        weekly: WeeklyView {
            trend: text_at(value, &["weekly", "trend"]),
            twenty_week_average: text_at(value, &["weekly", "twenty_week_average"]),
            last_week_close: text_at(value, &["weekly", "last_week_close"]),
            above_twenty_week_average: bool_at(value, &["weekly", "above_twenty_week_average"]),
            weeks: value
                .get("weekly")
                .and_then(|value| value.get("weeks"))
                .and_then(Value::as_u64),
            sessions: value
                .get("weekly")
                .and_then(|value| value.get("sessions"))
                .and_then(Value::as_u64),
        },
        retest: RetestView {
            state: text_at(value, &["retest", "state"]),
            sessions_after_event: value
                .get("retest")
                .and_then(|value| value.get("sessions_after_event"))
                .and_then(Value::as_u64),
            last_close: text_at(value, &["retest", "last_close"]),
            low_since_event: text_at(value, &["retest", "low_since_event"]),
        },
        demand_zone: DemandZoneView {
            low: text_at(value, &["demand_zone", "low"]),
            high: text_at(value, &["demand_zone", "high"]),
            kind: text_at(value, &["demand_zone", "kind"]),
            origin_session: text_at(value, &["demand_zone", "origin_session"]),
            tested_after_event: bool_at(value, &["demand_zone", "tested_after_event"]),
        },
        levels: parse_levels(value.get("levels").unwrap_or(&Value::Null)),
        policy_outcome: text_at(policy, &["outcome"]),
        failed_gates: string_list_at(policy, &["failed_gates"]),
        gates,
        gate_warnings,
        tier,
        history: HistoryView {
            first_session: text_at(value, &["history", "first_session"]),
            last_session: text_at(value, &["history", "last_session"]),
            sessions: value
                .get("history")
                .and_then(|value| value.get("sessions"))
                .and_then(Value::as_u64),
        },
        provider_history: ProviderHistoryView {
            request_count: value
                .get("provider_history")
                .and_then(|value| value.get("request_count"))
                .and_then(Value::as_u64),
            response_sha256s: string_list_at(value, &["provider_history", "response_sha256s"]),
            retrieved_at: text_at(value, &["provider_history", "retrieved_at"]),
        },
        flags: string_list_at(value, &["flags"]),
        raw: value.clone(),
    })
}

fn parse_levels(value: &Value) -> LevelsView {
    let point = |value: &Value| LevelPointView {
        kind: text_at(value, &["kind"]),
        last_session: text_at(value, &["last_session"]),
        price: text_at(value, &["price"]),
        touches: value.get("touches").and_then(Value::as_u64),
    };
    LevelsView {
        broken_high: text_at(value, &["broken_high"]),
        display_stop: text_at(value, &["display_stop"]),
        structural_stop: text_at(value, &["structural_stop"]),
        structural_stop_source: text_at(value, &["structural_stop_source"]),
        risk_per_share: text_at(value, &["risk_per_share"]),
        risk_atr: text_at(value, &["risk_atr"]),
        extension_atr: text_at(value, &["extension_atr"]),
        support_distance_atr: text_at(value, &["support_distance_atr"]),
        resistance_distance_atr: text_at(value, &["resistance_distance_atr"]),
        nearest_support: value
            .get("nearest_support")
            .filter(|v| v.is_object())
            .map(point),
        nearest_resistance: value
            .get("nearest_resistance")
            .filter(|v| v.is_object())
            .map(point),
        support: rows_at(value, &["support"]).iter().map(point).collect(),
        resistance: rows_at(value, &["resistance"]).iter().map(point).collect(),
    }
}

pub fn parse_gate_status(value: &Value) -> (GateStatus, Option<String>, Option<String>) {
    let raw = text_at(value, &["status"]);
    match raw.as_deref() {
        Some("PASS") => (GateStatus::Pass, None, None),
        Some("FAIL") => (GateStatus::Fail, None, None),
        Some("PENDING") => (GateStatus::Pending, None, None),
        Some("UNAVAILABLE" | "UNAV" | "NOT_AVAILABLE") => (GateStatus::Unavailable, None, None),
        Some(other) => (
            GateStatus::Unavailable,
            Some(other.to_string()),
            Some(format!("UNRECOGNIZED_STATUS: {other}")),
        ),
        None => (
            GateStatus::Unavailable,
            None,
            Some("STATUS_MISSING".to_string()),
        ),
    }
}

fn parse_gate(value: &Value) -> Result<GateRow, String> {
    let id = text_at(value, &["id"]).ok_or("gate id is missing")?;
    let (status, status_raw, reason) = parse_gate_status(value);
    let observed = value_at(value, &["observed"]);
    Ok(GateRow {
        id,
        status,
        status_raw,
        observed_display: display_value(&observed),
        observed,
        requirement: text_at(value, &["requirement"]).unwrap_or_default(),
        reason,
    })
}

fn placeholder_gate(id: &str) -> GateRow {
    GateRow {
        id: id.to_string(),
        status: GateStatus::Unavailable,
        status_raw: None,
        observed: Value::Null,
        observed_display: String::new(),
        requirement: String::new(),
        reason: Some("NOT_PRESENT_IN_ARTIFACT".to_string()),
    }
}

pub fn build_gate_matrix(gates: &[Value]) -> Result<(Vec<GateRow>, Vec<String>), String> {
    let mut warnings = Vec::new();
    let mut parsed = Vec::with_capacity(gates.len());
    for gate in gates {
        parsed.push(parse_gate(gate)?);
    }

    let mut used = vec![false; parsed.len()];
    let mut rows = Vec::with_capacity(EXPECTED_GATE_IDS.len() + parsed.len());
    for expected in EXPECTED_GATE_IDS {
        let found = parsed
            .iter()
            .enumerate()
            .find(|(index, row)| row.id == expected && !used[*index]);
        if let Some((index, row)) = found {
            used[index] = true;
            rows.push(row.clone());
        } else {
            rows.push(placeholder_gate(expected));
        }
    }

    for (index, row) in parsed.into_iter().enumerate() {
        if used[index] {
            continue;
        }
        if EXPECTED_GATE_IDS.contains(&row.id.as_str()) {
            warnings.push(format!("duplicate gate {}", row.id));
        } else {
            warnings.push(format!("unrecognized gate {}", row.id));
        }
        rows.push(row);
    }

    Ok((rows, warnings))
}

fn parse_tier_gates(gates: &[Value]) -> Vec<TierGateView> {
    gates
        .iter()
        .map(|gate| {
            let (status, _raw, mut reason) = parse_gate_status(gate);
            if reason.is_none() {
                reason = None;
            }
            let observed = value_at(gate, &["observed"]);
            TierGateView {
                id: text_at(gate, &["id"]).unwrap_or_else(|| "?".to_string()),
                status,
                kind: text_at(gate, &["kind"]),
                observed_display: display_value(&observed),
                observed,
                requirement: text_at(gate, &["requirement"]),
                strength: text_at(gate, &["strength"]),
                reason,
            }
        })
        .collect()
}

pub fn parse_research(raw: &RawArtifact) -> Result<ResearchView, String> {
    let value = raw.json.as_ref().ok_or("research is not JSON")?;
    let contract_version =
        text_at(value, &["contract_version"]).ok_or("research contract_version is missing")?;
    let members = value
        .get("members")
        .and_then(Value::as_array)
        .ok_or("research members array is missing")?;

    let members = members
        .iter()
        .map(|member| {
            let requested_symbol =
                text_at(member, &["requested_symbol"]).ok_or("research symbol is missing")?;
            let features = member
                .get("features")
                .and_then(Value::as_object)
                .map(|features| {
                    features
                        .iter()
                        .map(|(name, feature)| ResearchFeatureView {
                            name: name.clone(),
                            availability: text_at(feature, &["availability"]),
                            support: text_at(feature, &["support"]),
                            comparability: text_at(feature, &["comparability"]),
                            fact: value_at(feature, &["fact"]),
                            known_at: text_at(feature, &["known_at"]),
                            source_profile: text_at(feature, &["source_profile"]),
                        })
                        .collect()
                })
                .unwrap_or_default();
            Ok(ResearchMemberView {
                requested_symbol,
                effective_symbol: text_at(member, &["canonical_stock", "effective_symbol"]),
                isin: text_at(member, &["canonical_stock", "isin"]),
                exchange: text_at(member, &["canonical_stock", "exchange"]),
                mapping_identity: text_at(member, &["canonical_stock", "mapping_identity_sha256"]),
                research_status: text_at(member, &["research_status"]),
                research_code: text_at(member, &["research_code"]),
                research_stage: text_at(member, &["research_stage"]),
                selected_evidence_end_session: text_at(member, &["selected_evidence_end_session"]),
                latest_official_completed_session: text_at(
                    member,
                    &["latest_official_completed_session"],
                ),
                lag_official_sessions: member.get("lag_official_sessions").and_then(Value::as_u64),
                price_basis: text_at(member, &["price_basis"]),
                data_selection_time: text_at(member, &["data_selection_time"]),
                research_evidence_known_at: text_at(member, &["research_evidence_known_at"]),
                research_result_identity: text_at(member, &["research_result_identity_sha256"]),
                context: rows_at(member, &["context"])
                    .iter()
                    .map(|row| ResearchContextView {
                        feature: text_at(row, &["feature"]).unwrap_or_default(),
                        availability: text_at(row, &["availability"]),
                        reason: text_at(row, &["reason"]),
                    })
                    .collect(),
                features,
                raw: member.clone(),
            })
        })
        .collect::<Result<Vec<_>, String>>()?;

    Ok(ResearchView {
        contract_version,
        jointly_comparable: value.get("jointly_comparable").and_then(Value::as_bool),
        comparison_reason: text_at(value, &["comparison_reason"]),
        limitations: string_list_at(value, &["limitations"]),
        members,
        raw: value.clone(),
    })
}

pub fn parse_breadth(raw: &RawArtifact) -> Result<BreadthView, String> {
    let value = raw.json.as_ref().ok_or("breadth is not JSON")?;
    let schema = text_at(value, &["schema"]).ok_or("breadth schema is missing")?;
    Ok(BreadthView {
        schema,
        caveat: text_at(value, &["caveat"]),
        sessions_observed: value.get("sessions_observed").and_then(Value::as_u64),
        unavailable_evidence_records: value
            .get("unavailable_evidence_records")
            .and_then(Value::as_u64),
        window_first: text_at(value, &["window", "first"]),
        window_last: text_at(value, &["window", "last"]),
        uptrend_first_percent: text_at(value, &["uptrend_first_percent"]),
        uptrend_last_percent: text_at(value, &["uptrend_last_percent"]),
        uptrend_endpoint_change_pp: text_at(value, &["uptrend_endpoint_change_pp"]),
        downtrend_first_percent: text_at(value, &["downtrend_first_percent"]),
        downtrend_last_percent: text_at(value, &["downtrend_last_percent"]),
        downtrend_endpoint_change_pp: text_at(value, &["downtrend_endpoint_change_pp"]),
        trend: text_at(value, &["trend"]),
        trend_measure: text_at(value, &["trend_measure"]),
        confluence: text_at(value, &["confluence"]),
        threshold_pp: text_at(value, &["threshold_pp"]),
        minimum_sessions_for_trend: value
            .get("minimum_sessions_for_trend")
            .and_then(Value::as_u64),
        sessions: rows_at(value, &["sessions"])
            .iter()
            .map(|row| BreadthSessionView {
                session: text_at(row, &["session"]).unwrap_or_default(),
                regime: text_at(row, &["regime"]),
                uptrend_percent: text_at(row, &["uptrend_percent"]),
                downtrend_percent: text_at(row, &["downtrend_percent"]),
                cohort_size: row.get("cohort_size").and_then(Value::as_u64),
                candidates: row.get("candidates").and_then(Value::as_u64),
                eligible: row.get("eligible").and_then(Value::as_u64),
                ineligible: row.get("ineligible").and_then(Value::as_u64),
                unknown: row.get("unknown").and_then(Value::as_u64),
            })
            .collect(),
        raw: value.clone(),
    })
}

pub fn parse_lifecycle(raw: &RawArtifact) -> Result<LifecycleView, String> {
    let value = raw.json.as_ref().ok_or("lifecycle is not JSON")?;
    let schema = text_at(value, &["schema"]).ok_or("lifecycle schema is missing")?;
    let members = value
        .get("members")
        .and_then(Value::as_array)
        .ok_or("lifecycle members array is missing")?;
    let members = members
        .iter()
        .map(|member| {
            let symbol = text_at(member, &["symbol"]).ok_or("lifecycle symbol is missing")?;
            let mut by_id = std::collections::BTreeMap::new();
            for stage in rows_at(member, &["stages"]) {
                let id = text_at(stage, &["id"]).ok_or("lifecycle stage id is missing")?;
                if by_id.contains_key(&id) {
                    return Err(format!("duplicate lifecycle stage {id}"));
                }
                let observed = value_at(stage, &["observed"]);
                by_id.insert(
                    id.clone(),
                    LifecycleStageView {
                        id,
                        status: text_at(stage, &["status"]),
                        observed_display: display_value(&observed),
                        observed,
                        reason: None,
                    },
                );
            }
            let mut stages = Vec::new();
            for id in [
                "UNIVERSE",
                "DATA",
                "SAFETY",
                "STRUCTURE",
                "POLICY",
                "CANDIDATE_ANALYSIS",
                "BASKET",
            ] {
                if let Some(stage) = by_id.remove(id) {
                    stages.push(stage);
                } else {
                    stages.push(LifecycleStageView {
                        id: id.to_string(),
                        status: Some("UNAVAILABLE".to_string()),
                        observed_display: "—".to_string(),
                        observed: Value::Null,
                        reason: Some("NOT_PRESENT_IN_ARTIFACT".to_string()),
                    });
                }
            }
            stages.extend(by_id.into_values());
            Ok(LifecycleMemberView {
                symbol,
                industry: text_at(member, &["industry"]),
                decision: text_at(member, &["decision"]),
                identity: text_at(member, &["lifecycle_identity_sha256"]),
                stages,
                raw: member.clone(),
            })
        })
        .collect::<Result<Vec<_>, String>>()?;

    Ok(LifecycleView {
        schema,
        report_identity: text_at(value, &["report_identity_sha256"]),
        analysis_report_identity: text_at(value, &["analysis_report_identity_sha256"]),
        scan_result_identity: text_at(value, &["scan_result_identity_sha256"]),
        scan_runtime_identity: text_at(value, &["scan_runtime_code_identity_sha256"]),
        scan_timestamp: text_at(value, &["scan_timestamp"]),
        universe_type: text_at(value, &["universe_type"]),
        members,
        raw: value.clone(),
    })
}

fn ensure_unique_symbols<'a>(
    symbols: impl Iterator<Item = &'a String>,
    kind: &str,
) -> Result<(), String> {
    let mut seen = std::collections::BTreeSet::new();
    for symbol in symbols {
        if !seen.insert(symbol.to_ascii_uppercase()) {
            return Err(format!("duplicate {kind} symbol: {symbol}"));
        }
    }
    Ok(())
}

pub fn parse_benchmark(raw: &RawArtifact) -> Result<BenchmarkView, String> {
    let value = raw.json.as_ref().ok_or("benchmark is not JSON")?;
    let schema = text_at(value, &["schema"]).ok_or("benchmark schema is missing")?;
    Ok(BenchmarkView {
        schema,
        store_namespace: text_at(value, &["store_namespace"]),
        store_last_session: text_at(value, &["store_last_session"]),
        expected_session: text_at(value, &["expected_session"]),
        state: text_at(value, &["state"]),
        caveat: text_at(value, &["caveat"]),
        raw: value.clone(),
    })
}
