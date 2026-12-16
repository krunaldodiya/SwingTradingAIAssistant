use crate::artifacts::ArtifactReceipt;
use serde::Serialize;
use serde_json::Value;
use std::path::PathBuf;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum AvailabilityStatus {
    Available,
    Missing,
    MissingDependency,
    UnsupportedSchema,
    Corrupt,
    IdentityMismatch,
    Oversized,
    InsecurePath,
    NotImplemented,
    Deferred,
}

impl AvailabilityStatus {
    pub fn as_str(self) -> &'static str {
        match self {
            AvailabilityStatus::Available => "AVAILABLE",
            AvailabilityStatus::Missing => "MISSING",
            AvailabilityStatus::MissingDependency => "MISSING_DEPENDENCY",
            AvailabilityStatus::UnsupportedSchema => "UNSUPPORTED_SCHEMA",
            AvailabilityStatus::Corrupt => "CORRUPT",
            AvailabilityStatus::IdentityMismatch => "IDENTITY_MISMATCH",
            AvailabilityStatus::Oversized => "OVERSIZED",
            AvailabilityStatus::InsecurePath => "INSECURE_PATH",
            AvailabilityStatus::NotImplemented => "NOT_IMPLEMENTED",
            AvailabilityStatus::Deferred => "DEFERRED",
        }
    }
}

#[derive(Clone, Debug, PartialEq)]
pub enum Availability<T> {
    Available(T),
    Missing {},
    MissingDependency {
        detail: String,
    },
    UnsupportedSchema {
        observed: Option<String>,
        expected: Vec<String>,
    },
    Corrupt {
        detail: String,
    },
    IdentityMismatch {
        field: String,
        expected: String,
        observed: String,
    },
    Oversized {
        bytes: u64,
        limit: u64,
    },
    InsecurePath {
        detail: String,
    },
    NotImplemented {
        capability: String,
        governing: String,
    },
    Deferred {
        capability: String,
        reason: String,
    },
}

impl<T: Serialize> Serialize for Availability<T> {
    fn serialize<S>(&self, serializer: S) -> Result<S::Ok, S::Error>
    where
        S: serde::Serializer,
    {
        use serde::ser::SerializeMap;
        let mut map = serializer.serialize_map(None)?;
        map.serialize_entry("status", self.status().as_str())?;
        match self {
            Availability::Available(value) => {
                map.serialize_entry("value", value)?;
            }
            Availability::Missing {} => {}
            Availability::MissingDependency { detail } => {
                map.serialize_entry("detail", detail)?;
            }
            Availability::UnsupportedSchema { observed, expected } => {
                if let Some(observed) = observed {
                    map.serialize_entry("observed", observed)?;
                }
                map.serialize_entry("expected", expected)?;
            }
            Availability::Corrupt { detail } => {
                map.serialize_entry("detail", detail)?;
            }
            Availability::IdentityMismatch {
                field,
                expected,
                observed,
            } => {
                map.serialize_entry("field", field)?;
                map.serialize_entry("expected", expected)?;
                map.serialize_entry("observed", observed)?;
            }
            Availability::Oversized { bytes, limit } => {
                map.serialize_entry("bytes", bytes)?;
                map.serialize_entry("limit", limit)?;
            }
            Availability::InsecurePath { detail } => {
                map.serialize_entry("detail", detail)?;
            }
            Availability::NotImplemented {
                capability,
                governing,
            } => {
                map.serialize_entry("capability", capability)?;
                map.serialize_entry("governing", governing)?;
            }
            Availability::Deferred { capability, reason } => {
                map.serialize_entry("capability", capability)?;
                map.serialize_entry("reason", reason)?;
            }
        }
        map.end()
    }
}

impl<T> Availability<T> {
    pub fn present(value: T) -> Self {
        Self::Available(value)
    }

    pub fn missing() -> Self {
        Self::Missing {}
    }

    pub fn missing_dependency(detail: impl Into<String>) -> Self {
        Self::MissingDependency {
            detail: detail.into(),
        }
    }

    pub fn unsupported(observed: Option<String>, expected: Vec<String>) -> Self {
        Self::UnsupportedSchema { observed, expected }
    }

    pub fn corrupt(detail: impl Into<String>) -> Self {
        Self::Corrupt {
            detail: detail.into(),
        }
    }

    pub fn identity_mismatch(
        field: impl Into<String>,
        expected: impl Into<String>,
        observed: impl Into<String>,
    ) -> Self {
        Self::IdentityMismatch {
            field: field.into(),
            expected: expected.into(),
            observed: observed.into(),
        }
    }

    pub fn oversized(bytes: u64, limit: u64) -> Self {
        Self::Oversized { bytes, limit }
    }

    pub fn insecure(detail: impl Into<String>) -> Self {
        Self::InsecurePath {
            detail: detail.into(),
        }
    }

    pub fn not_implemented(capability: impl Into<String>, governing: impl Into<String>) -> Self {
        Self::NotImplemented {
            capability: capability.into(),
            governing: governing.into(),
        }
    }

    pub fn deferred(capability: impl Into<String>, reason: impl Into<String>) -> Self {
        Self::Deferred {
            capability: capability.into(),
            reason: reason.into(),
        }
    }

    pub fn status(&self) -> AvailabilityStatus {
        match self {
            Availability::Available(_) => AvailabilityStatus::Available,
            Availability::Missing {} => AvailabilityStatus::Missing,
            Availability::MissingDependency { .. } => AvailabilityStatus::MissingDependency,
            Availability::UnsupportedSchema { .. } => AvailabilityStatus::UnsupportedSchema,
            Availability::Corrupt { .. } => AvailabilityStatus::Corrupt,
            Availability::IdentityMismatch { .. } => AvailabilityStatus::IdentityMismatch,
            Availability::Oversized { .. } => AvailabilityStatus::Oversized,
            Availability::InsecurePath { .. } => AvailabilityStatus::InsecurePath,
            Availability::NotImplemented { .. } => AvailabilityStatus::NotImplemented,
            Availability::Deferred { .. } => AvailabilityStatus::Deferred,
        }
    }

    pub fn is_available(&self) -> bool {
        matches!(self, Availability::Available(_))
    }

    pub fn available(&self) -> Option<&T> {
        match self {
            Availability::Available(value) => Some(value),
            _ => None,
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize)]
pub enum GateStatus {
    #[serde(rename = "PASS")]
    Pass,
    #[serde(rename = "FAIL")]
    Fail,
    #[serde(rename = "PENDING")]
    Pending,
    #[serde(rename = "UNAVAILABLE")]
    Unavailable,
}

impl GateStatus {
    pub fn short_label(self) -> &'static str {
        match self {
            GateStatus::Pass => "PASS",
            GateStatus::Fail => "FAIL",
            GateStatus::Pending => "PEND",
            GateStatus::Unavailable => "UNAV",
        }
    }
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct GateRow {
    pub id: String,
    pub status: GateStatus,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub status_raw: Option<String>,
    pub observed: Value,
    pub observed_display: String,
    pub requirement: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub reason: Option<String>,
}

#[derive(Clone, Copy, Debug, Eq, PartialEq, Serialize)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum JoinStatus {
    Matched,
    NoMember,
    IsinMismatch,
    MemberMissingIdentity,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct CandidateSummaryView {
    pub setup_event: Option<String>,
    pub setup_direction: Option<String>,
    pub event_session: Option<String>,
    pub age_completed_sessions: Option<u64>,
    pub current_price_inr: Option<String>,
    pub broken_high_inr: Option<String>,
    pub supporting_stop_inr: Option<String>,
    pub risk_per_share_inr: Option<String>,
    pub vs_level_percent: Option<String>,
    pub breakout_state: Option<String>,
    pub breakout_stop_span_inr: Option<String>,
    pub rvol: Option<String>,
    pub breakout_volume: Option<u64>,
    pub twenty_day_avg_volume: Option<u64>,
    pub volume_expansion: Option<bool>,
    pub body_percent: Option<String>,
    pub candle_direction: Option<String>,
    pub candle_quality: Option<String>,
    pub relative_strength: Option<String>,
    pub excess_return: Option<String>,
    pub return_20d: Option<String>,
    pub industry: Option<String>,
    pub industry_candidate_count: Option<u64>,
    pub industry_total_stocks: Option<u64>,
    pub sector_participation_rate: Option<String>,
    pub peer_candidates: Vec<String>,
    pub invalidation_condition: Option<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct SafetyRuleView {
    pub rule_id: Option<String>,
    pub outcome: Option<String>,
    pub reason_code: Option<String>,
    pub explanation: Option<String>,
    pub derived_measurements: Value,
    pub evidence_references: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct SafetyView {
    pub overall: Option<String>,
    pub rules: Vec<SafetyRuleView>,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct AnalyticalScopeRow {
    pub family: String,
    pub disposition: String,
    pub reason: String,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct AiGuidanceView {
    pub allowed_claims: Vec<String>,
    pub forbidden_claims: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct CausalEvidenceView {
    pub candidate_age_sessions: Option<u64>,
    pub candidate_age_status: Option<String>,
    pub continuity_status: Option<String>,
    pub continuity_reason: Option<String>,
    pub invalidation_status: Option<String>,
    pub invalidation_reason: Option<String>,
    pub level_status: Option<String>,
    pub level_relation: Option<String>,
    pub setup_evidence_identity: Option<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct PolicyDecisionView {
    pub disposition: Option<String>,
    pub decision_code: Option<String>,
    pub decision_identity: Option<String>,
    pub current_observation_identity: Option<String>,
    pub decision_policy_identifier: Option<String>,
    pub decision_policy_identity: Option<String>,
    pub safety_policy_identifier: Option<String>,
    pub causal_evidence: CausalEvidenceView,
    pub eligibility_rules: Vec<SafetyRuleView>,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct CandidateView {
    pub symbol: String,
    pub isin: Option<String>,
    pub exchange: Option<String>,
    pub universe_tier: Option<String>,
    pub decision: Option<String>,
    pub summary: CandidateSummaryView,
    pub gates: Vec<GateRow>,
    pub policy_decision: PolicyDecisionView,
    pub safety: SafetyView,
    pub analytical_scope: Vec<AnalyticalScopeRow>,
    pub ai_guidance: AiGuidanceView,
    pub optional_context: Option<Value>,
    pub analysis_join: JoinStatus,
    pub analysis_member: Option<AnalysisMemberView>,
    #[serde(skip)]
    pub raw: Value,
}

impl CandidateView {
    /// The analysis outcome or tier. An unjoined candidate is explicitly
    /// `ANALYSIS_UNAVAILABLE`, never the scan's display decision.
    pub fn outcome(&self) -> &str {
        self.analysis_member
            .as_ref()
            .and_then(|member| member.policy_outcome.as_deref())
            .or_else(|| {
                self.analysis_member
                    .as_ref()
                    .and_then(|member| member.tier.as_ref())
                    .map(|tier| tier.tier.as_str())
            })
            .unwrap_or("ANALYSIS_UNAVAILABLE")
    }
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct OtherStockView {
    pub symbol: String,
    pub decision: Option<String>,
    pub failed_rule: Option<String>,
    pub safety_status: Option<String>,
    pub industry: Option<String>,
    pub current_price_inr: Option<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct UniverseEvidenceView {
    pub universe: Option<String>,
    pub window_start: Option<String>,
    pub window_end: Option<String>,
    pub retrieved_at: Option<String>,
    pub nifty500_source_url: Option<String>,
    pub nifty500_source_sha256: Option<String>,
    pub nifty200_source_url: Option<String>,
    pub nifty200_source_sha256: Option<String>,
    pub nifty100_source_url: Option<String>,
    pub nifty100_source_sha256: Option<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct MarketRegimeView {
    pub regime: Option<String>,
    pub uptrend_percent: Option<String>,
    pub downtrend_percent: Option<String>,
    pub total_cohort_size: Option<u64>,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct ScanView {
    pub schema: String,
    pub envelope_schema: Option<String>,
    pub universe_type: Option<String>,
    pub total_stocks: u64,
    pub evaluated_count: u64,
    pub eligible_count: u64,
    pub ineligible_count: u64,
    pub unknown_count: u64,
    pub candidate_count: u64,
    pub priority_validated_candidate_count: u64,
    pub tier2_fallback_triggered: bool,
    pub benchmark_median_return_20d: Option<String>,
    pub market_regime: MarketRegimeView,
    pub scan_timestamp: Option<String>,
    pub result_identity: Option<String>,
    pub runtime_identity: Option<String>,
    pub storage_root_identity: Option<String>,
    pub evidence_handle: Option<String>,
    pub candidates: Vec<CandidateView>,
    pub other_stocks: Vec<OtherStockView>,
    pub universe_evidence: Option<UniverseEvidenceView>,
    #[serde(skip)]
    pub raw: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct VolumeView {
    pub event_volume: Option<u64>,
    pub prior_average: Option<String>,
    pub prior_median: Option<String>,
    pub prior_sessions: Option<u64>,
    pub ratio: Option<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct WeeklyView {
    pub trend: Option<String>,
    pub twenty_week_average: Option<String>,
    pub last_week_close: Option<String>,
    pub above_twenty_week_average: Option<bool>,
    pub weeks: Option<u64>,
    pub sessions: Option<u64>,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct RetestView {
    pub state: Option<String>,
    pub sessions_after_event: Option<u64>,
    pub last_close: Option<String>,
    pub low_since_event: Option<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct DemandZoneView {
    pub low: Option<String>,
    pub high: Option<String>,
    pub kind: Option<String>,
    pub origin_session: Option<String>,
    pub tested_after_event: Option<bool>,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct LevelPointView {
    pub kind: Option<String>,
    pub last_session: Option<String>,
    pub price: Option<String>,
    pub touches: Option<u64>,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct LevelsView {
    pub broken_high: Option<String>,
    pub display_stop: Option<String>,
    pub structural_stop: Option<String>,
    pub structural_stop_source: Option<String>,
    pub risk_per_share: Option<String>,
    pub risk_atr: Option<String>,
    pub extension_atr: Option<String>,
    pub support_distance_atr: Option<String>,
    pub resistance_distance_atr: Option<String>,
    pub nearest_support: Option<LevelPointView>,
    pub nearest_resistance: Option<LevelPointView>,
    pub support: Vec<LevelPointView>,
    pub resistance: Vec<LevelPointView>,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct TierGateView {
    pub id: String,
    pub status: GateStatus,
    pub kind: Option<String>,
    pub observed: Value,
    pub observed_display: String,
    pub requirement: Option<String>,
    pub strength: Option<String>,
    pub reason: Option<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct ResearchTierView {
    pub schema: Option<String>,
    pub mode: String,
    pub tier: String,
    pub flags: Vec<String>,
    pub hard_gates: Vec<TierGateView>,
    pub soft_gates: Vec<TierGateView>,
    pub weak_soft_gates: Vec<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct HistoryView {
    pub first_session: Option<String>,
    pub last_session: Option<String>,
    pub sessions: Option<u64>,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct ProviderHistoryView {
    pub request_count: Option<u64>,
    pub response_sha256s: Vec<String>,
    pub retrieved_at: Option<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct AnalysisMemberView {
    pub symbol: String,
    pub isin: Option<String>,
    pub exchange: Option<String>,
    pub analysis_identity: Option<String>,
    pub latest_session: Option<String>,
    pub event_session: Option<String>,
    pub atr20: Option<String>,
    pub atr_percent: Option<String>,
    pub volume: VolumeView,
    pub weekly: WeeklyView,
    pub retest: RetestView,
    pub demand_zone: DemandZoneView,
    pub levels: LevelsView,
    pub policy_outcome: Option<String>,
    pub failed_gates: Vec<String>,
    pub gates: Vec<GateRow>,
    pub gate_warnings: Vec<String>,
    pub tier: Option<ResearchTierView>,
    pub history: HistoryView,
    pub provider_history: ProviderHistoryView,
    pub flags: Vec<String>,
    #[serde(skip)]
    pub raw: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct AnalysisView {
    pub schema: String,
    pub latest_session: String,
    pub report_identity: Option<String>,
    pub scan_result_identity: Option<String>,
    pub scan_runtime_identity: Option<String>,
    pub scan_timestamp: Option<String>,
    pub policy_schema: Option<String>,
    pub policy_mode: Option<String>,
    pub gate_counts: Value,
    pub outcome_counts: Value,
    pub tier_schema: Option<String>,
    pub tier_mode: Option<String>,
    pub tier_counts: Value,
    pub members: Vec<AnalysisMemberView>,
    #[serde(skip)]
    pub raw: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct ResearchContextView {
    pub feature: String,
    pub availability: Option<String>,
    pub reason: Option<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct ResearchFeatureView {
    pub name: String,
    pub availability: Option<String>,
    pub support: Option<String>,
    pub comparability: Option<String>,
    pub fact: Value,
    pub known_at: Option<String>,
    pub source_profile: Option<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct ResearchMemberView {
    pub requested_symbol: String,
    pub effective_symbol: Option<String>,
    pub isin: Option<String>,
    pub exchange: Option<String>,
    pub mapping_identity: Option<String>,
    pub research_status: Option<String>,
    pub research_code: Option<String>,
    pub research_stage: Option<String>,
    pub selected_evidence_end_session: Option<String>,
    pub latest_official_completed_session: Option<String>,
    pub lag_official_sessions: Option<u64>,
    pub price_basis: Option<String>,
    pub data_selection_time: Option<String>,
    pub research_evidence_known_at: Option<String>,
    pub research_result_identity: Option<String>,
    pub context: Vec<ResearchContextView>,
    pub features: Vec<ResearchFeatureView>,
    #[serde(skip)]
    pub raw: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct ResearchView {
    pub contract_version: String,
    pub jointly_comparable: Option<bool>,
    pub comparison_reason: Option<String>,
    pub limitations: Vec<String>,
    pub members: Vec<ResearchMemberView>,
    #[serde(skip)]
    pub raw: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct BreadthSessionView {
    pub session: String,
    pub regime: Option<String>,
    pub uptrend_percent: Option<String>,
    pub downtrend_percent: Option<String>,
    pub cohort_size: Option<u64>,
    pub candidates: Option<u64>,
    pub eligible: Option<u64>,
    pub ineligible: Option<u64>,
    pub unknown: Option<u64>,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct BreadthView {
    pub schema: String,
    pub caveat: Option<String>,
    pub sessions_observed: Option<u64>,
    pub unavailable_evidence_records: Option<u64>,
    pub window_first: Option<String>,
    pub window_last: Option<String>,
    pub uptrend_first_percent: Option<String>,
    pub uptrend_last_percent: Option<String>,
    pub uptrend_endpoint_change_pp: Option<String>,
    pub downtrend_first_percent: Option<String>,
    pub downtrend_last_percent: Option<String>,
    pub downtrend_endpoint_change_pp: Option<String>,
    pub trend: Option<String>,
    pub trend_measure: Option<String>,
    pub confluence: Option<String>,
    pub threshold_pp: Option<String>,
    pub minimum_sessions_for_trend: Option<u64>,
    pub sessions: Vec<BreadthSessionView>,
    #[serde(skip)]
    pub raw: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct LifecycleStageView {
    pub id: String,
    pub status: Option<String>,
    pub observed: Value,
    pub observed_display: String,
    pub reason: Option<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct LifecycleMemberView {
    pub symbol: String,
    pub industry: Option<String>,
    pub decision: Option<String>,
    pub identity: Option<String>,
    pub stages: Vec<LifecycleStageView>,
    #[serde(skip)]
    pub raw: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct LifecycleView {
    pub schema: String,
    pub report_identity: Option<String>,
    pub analysis_report_identity: Option<String>,
    pub scan_result_identity: Option<String>,
    pub scan_runtime_identity: Option<String>,
    pub scan_timestamp: Option<String>,
    pub universe_type: Option<String>,
    pub members: Vec<LifecycleMemberView>,
    #[serde(skip)]
    pub raw: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct BenchmarkView {
    pub schema: String,
    pub store_namespace: Option<String>,
    pub store_last_session: Option<String>,
    pub expected_session: Option<String>,
    pub state: Option<String>,
    pub caveat: Option<String>,
    #[serde(skip)]
    pub raw: Value,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct ProviderEvidenceView {
    pub symbol: String,
    pub request_count: Option<u64>,
    pub retrieved_at: Option<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct ResearchEvidenceView {
    pub symbol: String,
    pub result_identity: Option<String>,
    pub data_selection_time: Option<String>,
    pub evidence_known_at: Option<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct EvidenceView {
    pub evidence_handle: Option<String>,
    pub scan_result_identity: Option<String>,
    pub scan_runtime_identity: Option<String>,
    pub scan_timestamp: Option<String>,
    pub analysis_report_identity: Option<String>,
    pub analysis_scan_binding: Option<String>,
    pub analysis_runtime_identity: Option<String>,
    pub lifecycle_report_identity: Option<String>,
    pub lifecycle_scan_binding: Option<String>,
    pub lifecycle_analysis_binding: Option<String>,
    pub research_contract: Option<String>,
    pub breadth_schema: Option<String>,
    pub breadth_window_first: Option<String>,
    pub breadth_window_last: Option<String>,
    pub benchmark_state: Option<String>,
    pub benchmark_store_namespace: Option<String>,
    pub benchmark_store_last_session: Option<String>,
    pub benchmark_expected_session: Option<String>,
    pub provider_evidence: Vec<ProviderEvidenceView>,
    pub research_evidence: Vec<ResearchEvidenceView>,
    pub artifacts: Vec<ArtifactReceipt>,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct UnavailableCapability {
    pub capability: String,
    pub status: String,
    pub reason: String,
    pub governing: String,
    pub value: Option<Value>,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct ProgressRow {
    pub symbol: String,
    pub latest_close: Option<String>,
    pub broken_high: Option<String>,
    pub vs_level_percent: Option<String>,
    pub display_stop: Option<String>,
    pub stop_atr: Option<String>,
    pub retest_state: Option<String>,
    pub age_sessions: Option<u64>,
    pub nearest_resistance: Option<String>,
    pub resistance_atr: Option<String>,
}

#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct SessionView {
    pub session: String,
    pub artifacts: Vec<ArtifactReceipt>,
    pub scan: Availability<ScanView>,
    pub analysis: Availability<AnalysisView>,
    pub research: Availability<ResearchView>,
    pub breadth: Availability<BreadthView>,
    pub lifecycle: Availability<LifecycleView>,
    pub benchmark: Availability<BenchmarkView>,
    pub report: Availability<String>,
    pub warnings: Vec<String>,
    #[serde(skip)]
    pub storage_root: PathBuf,
    #[serde(skip)]
    pub storage_root_permissions_ok: bool,
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn serialized<T: Serialize>(value: &Availability<T>) -> Value {
        serde_json::to_value(value).expect("serialize availability")
    }

    #[test]
    fn every_availability_state_has_a_stable_status_and_detail() {
        let available = serialized(&Availability::present(json!({"a": 1})));
        assert_eq!(available["status"], "AVAILABLE");
        assert_eq!(available["value"]["a"], 1);

        assert_eq!(
            serialized(&Availability::<()>::missing())["status"],
            "MISSING"
        );

        let dependency = serialized(&Availability::<()>::missing_dependency("dep"));
        assert_eq!(dependency["status"], "MISSING_DEPENDENCY");
        assert_eq!(dependency["detail"], "dep");

        let unsupported = serialized(&Availability::<()>::unsupported(
            Some("v99".to_string()),
            vec!["v1".to_string()],
        ));
        assert_eq!(unsupported["status"], "UNSUPPORTED_SCHEMA");
        assert_eq!(unsupported["observed"], "v99");
        assert_eq!(unsupported["expected"][0], "v1");

        let unsupported_missing = serialized(&Availability::<()>::unsupported(None, vec![]));
        assert!(unsupported_missing.get("observed").is_none());

        let corrupt = serialized(&Availability::<()>::corrupt("bad"));
        assert_eq!(corrupt["status"], "CORRUPT");
        assert_eq!(corrupt["detail"], "bad");

        let mismatch = serialized(&Availability::<()>::identity_mismatch("f", "a", "b"));
        assert_eq!(mismatch["status"], "IDENTITY_MISMATCH");
        assert_eq!(mismatch["field"], "f");
        assert_eq!(mismatch["expected"], "a");
        assert_eq!(mismatch["observed"], "b");

        let oversized = serialized(&Availability::<()>::oversized(20, 10));
        assert_eq!(oversized["status"], "OVERSIZED");
        assert_eq!(oversized["bytes"], 20);
        assert_eq!(oversized["limit"], 10);

        let insecure = serialized(&Availability::<()>::insecure("symlink"));
        assert_eq!(insecure["status"], "INSECURE_PATH");
        assert_eq!(insecure["detail"], "symlink");

        let not_implemented = serialized(&Availability::<()>::not_implemented(
            "fundamentals",
            "issue 178",
        ));
        assert_eq!(not_implemented["status"], "NOT_IMPLEMENTED");
        assert_eq!(not_implemented["capability"], "fundamentals");
        assert_eq!(not_implemented["governing"], "issue 178");

        let deferred = serialized(&Availability::<()>::deferred("news", "reason"));
        assert_eq!(deferred["status"], "DEFERRED");
        assert_eq!(deferred["capability"], "news");
        assert_eq!(deferred["reason"], "reason");
    }

    #[test]
    fn availability_helpers_do_not_treat_errors_as_values() {
        let missing = Availability::<u8>::missing();
        assert!(!missing.is_available());
        assert!(missing.available().is_none());
        assert_eq!(missing.status(), AvailabilityStatus::Missing);

        let present = Availability::present(7u8);
        assert!(present.is_available());
        assert_eq!(present.available(), Some(&7));
        assert_eq!(present.status(), AvailabilityStatus::Available);
    }

    #[test]
    fn gate_status_labels_are_stable() {
        assert_eq!(GateStatus::Pass.short_label(), "PASS");
        assert_eq!(GateStatus::Fail.short_label(), "FAIL");
        assert_eq!(GateStatus::Pending.short_label(), "PEND");
        assert_eq!(GateStatus::Unavailable.short_label(), "UNAV");
    }
}
