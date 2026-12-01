mod model;
mod parse;
mod value;

pub use model::*;

use crate::artifacts::{
    ArtifactError, ArtifactKind, ArtifactReceipt, LoadError, RawArtifact, ReaderOptions,
    StorageRoot, is_session_date,
};
use parse::{
    ANALYSIS_SCHEMA, BENCHMARK_SCHEMA, BREADTH_SCHEMA, LIFECYCLE_SCHEMA, SCAN_ENVELOPE_SCHEMA,
    SCAN_SCHEMA,
};

impl SessionView {
    pub fn load(
        root: &StorageRoot,
        session: &str,
        options: &ReaderOptions,
    ) -> Result<Self, LoadError> {
        if !is_session_date(session) {
            return Err(LoadError::InvalidSession(session.to_string()));
        }

        let mut artifacts = Vec::new();
        let mut warnings = root.warnings().to_vec();

        let (mut scan, receipt) = load_json(
            root,
            ArtifactKind::Scan,
            session,
            options,
            &[SCAN_SCHEMA],
            scan_observed_schema,
            parse::parse_scan,
        );
        push_receipt(&mut artifacts, receipt);

        let (analysis, receipt) = load_json(
            root,
            ArtifactKind::Analysis,
            session,
            options,
            &[ANALYSIS_SCHEMA],
            top_schema,
            parse::parse_analysis,
        );
        push_receipt(&mut artifacts, receipt);

        let (research, receipt) = load_json(
            root,
            ArtifactKind::Research,
            session,
            options,
            &[
                "agent-current-research-run@v1",
                "agent-current-research-run@v2",
                "agent-current-research-run@v3",
                "agent-current-research-run@v4",
                "agent-current-research-run@v5",
                "agent-current-research-run@v6",
            ],
            contract_schema,
            parse::parse_research,
        );
        push_receipt(&mut artifacts, receipt);

        let (breadth, receipt) = load_json(
            root,
            ArtifactKind::Breadth,
            session,
            options,
            &[BREADTH_SCHEMA],
            top_schema,
            parse::parse_breadth,
        );
        push_receipt(&mut artifacts, receipt);

        let (lifecycle, receipt) = load_json(
            root,
            ArtifactKind::Lifecycle,
            session,
            options,
            &[LIFECYCLE_SCHEMA],
            top_schema,
            parse::parse_lifecycle,
        );
        push_receipt(&mut artifacts, receipt);

        let (benchmark, receipt) = load_json(
            root,
            ArtifactKind::Benchmark,
            session,
            options,
            &[BENCHMARK_SCHEMA],
            top_schema,
            parse::parse_benchmark,
        );
        push_receipt(&mut artifacts, receipt);

        let report = load_report(root, session, options);
        if let Some(receipt) = report.1 {
            artifacts.push(receipt);
        }
        let report = report.0;

        // Identity binding. Independent artifacts remain viewable; dependent
        // artifacts fail closed. A missing, empty, or non-canonical identity is
        // never treated as a binding.
        if let Some(scan_value) = scan.available()
            && !crate::artifacts::is_canonical_sha256(
                scan_value.result_identity.as_deref().unwrap_or_default(),
            )
        {
            warnings
                .push("scan identity is missing or not a canonical lowercase SHA-256".to_string());
            scan = Availability::corrupt(
                "scan result_identity_sha256 is missing or not a canonical lowercase SHA-256",
            );
        }
        let scan_result_identity = scan
            .available()
            .and_then(|scan| scan.result_identity.clone());

        let mut analysis = analysis;
        if analysis.is_available() {
            let latest_session = analysis
                .available()
                .map(|analysis| analysis.latest_session.clone())
                .unwrap_or_default();
            let report_identity = analysis
                .available()
                .and_then(|analysis| analysis.report_identity.clone())
                .unwrap_or_default();
            let analysis_scan_identity = analysis
                .available()
                .and_then(|analysis| analysis.scan_result_identity.clone())
                .unwrap_or_default();

            if latest_session != session {
                warnings.push(format!(
                    "analysis session mismatch: {latest_session} != {session}"
                ));
                analysis =
                    Availability::identity_mismatch("latest_session", session, latest_session);
            } else if !crate::artifacts::is_canonical_sha256(&report_identity) {
                warnings.push(
                    "analysis identity mismatch: report_identity_sha256 is not canonical"
                        .to_string(),
                );
                analysis = Availability::identity_mismatch(
                    "report_identity_sha256",
                    "canonical lowercase SHA-256",
                    report_identity,
                );
            } else if !crate::artifacts::is_canonical_sha256(&analysis_scan_identity) {
                warnings.push(
                    "analysis identity mismatch: scan_result_identity_sha256 is not canonical"
                        .to_string(),
                );
                analysis = Availability::identity_mismatch(
                    "scan_result_identity_sha256",
                    "canonical lowercase SHA-256",
                    analysis_scan_identity,
                );
            } else if !scan.is_available() {
                analysis = Availability::missing_dependency("scan artifact is unavailable");
            } else if let Some(scan_identity) = &scan_result_identity {
                let analysis_identity = analysis
                    .available()
                    .and_then(|analysis| analysis.scan_result_identity.clone());
                match analysis_identity {
                    Some(observed) if &observed == scan_identity => {}
                    Some(observed) => {
                        warnings.push(format!(
                            "analysis identity mismatch: scan binding {observed} != {scan_identity}"
                        ));
                        analysis = Availability::identity_mismatch(
                            "scan_result_identity_sha256",
                            scan_identity,
                            observed,
                        );
                    }
                    None => {
                        warnings.push(
                            "analysis identity mismatch: scan_result_identity_sha256 is missing"
                                .to_string(),
                        );
                        analysis = Availability::identity_mismatch(
                            "scan_result_identity_sha256",
                            scan_identity,
                            "<absent>",
                        );
                    }
                }
            } else {
                warnings.push("scan identity is missing; analysis cannot be bound".to_string());
                analysis = Availability::missing_dependency("scan result identity is missing");
            }
        }

        let mut lifecycle = lifecycle;
        if lifecycle.is_available() {
            let report_identity = lifecycle
                .available()
                .and_then(|lifecycle| lifecycle.report_identity.clone())
                .unwrap_or_default();
            let scan_binding = lifecycle
                .available()
                .and_then(|lifecycle| lifecycle.scan_result_identity.clone())
                .unwrap_or_default();
            let analysis_binding = lifecycle
                .available()
                .and_then(|lifecycle| lifecycle.analysis_report_identity.clone())
                .unwrap_or_default();
            if !crate::artifacts::is_canonical_sha256(&report_identity) {
                warnings.push("lifecycle identity is not canonical".to_string());
                lifecycle = Availability::corrupt(
                    "lifecycle report_identity_sha256 is missing or not a canonical lowercase SHA-256",
                );
            } else if !crate::artifacts::is_canonical_sha256(&scan_binding)
                || !crate::artifacts::is_canonical_sha256(&analysis_binding)
            {
                warnings.push("lifecycle binding identity is not canonical".to_string());
                lifecycle = Availability::corrupt(
                    "lifecycle bindings are missing or not canonical lowercase SHA-256 values",
                );
            } else {
                match (scan.available(), analysis.available()) {
                    (Some(scan), Some(analysis)) => {
                        let expected_scan = scan.result_identity.as_deref().unwrap_or("<absent>");
                        let observed_scan = lifecycle
                            .available()
                            .and_then(|lifecycle| lifecycle.scan_result_identity.as_deref())
                            .unwrap_or("<absent>");
                        if expected_scan != observed_scan {
                            warnings.push("lifecycle identity mismatch: scan binding".to_string());
                            lifecycle = Availability::identity_mismatch(
                                "scan_result_identity_sha256",
                                expected_scan,
                                observed_scan,
                            );
                        } else {
                            let expected_analysis =
                                analysis.report_identity.as_deref().unwrap_or("<absent>");
                            let observed_analysis = lifecycle
                                .available()
                                .and_then(|lifecycle| lifecycle.analysis_report_identity.as_deref())
                                .unwrap_or("<absent>");
                            if expected_analysis != observed_analysis {
                                warnings.push(
                                    "lifecycle identity mismatch: analysis report binding"
                                        .to_string(),
                                );
                                lifecycle = Availability::identity_mismatch(
                                    "analysis_report_identity_sha256",
                                    expected_analysis,
                                    observed_analysis,
                                );
                            }
                        }
                    }
                    _ => {
                        lifecycle = Availability::missing_dependency(
                            "scan and bound analysis artifacts are required",
                        );
                    }
                }
            }
        }

        let mut breadth = breadth;
        if breadth.is_available() {
            match analysis.available() {
                Some(analysis) => {
                    let expected = analysis.latest_session.as_str();
                    let observed = breadth
                        .available()
                        .and_then(|breadth| breadth.window_last.as_deref())
                        .unwrap_or("<absent>");
                    if expected != observed {
                        warnings.push("breadth identity mismatch: analysis session".to_string());
                        breadth =
                            Availability::identity_mismatch("window.last", expected, observed);
                    }
                }
                None => {
                    breadth = Availability::missing_dependency("bound analysis is required");
                }
            }
        }

        let mut benchmark = benchmark;
        if benchmark.is_available() {
            match analysis.available() {
                Some(analysis) => {
                    let expected = analysis.latest_session.as_str();
                    let observed = benchmark
                        .available()
                        .and_then(|benchmark| benchmark.expected_session.as_deref())
                        .unwrap_or("<absent>");
                    if expected != observed {
                        warnings.push("benchmark identity mismatch: analysis session".to_string());
                        benchmark =
                            Availability::identity_mismatch("expected_session", expected, observed);
                    }
                }
                None => {
                    benchmark = Availability::missing_dependency("bound analysis is required");
                }
            }
        }

        let analysis_members = analysis
            .available()
            .map(|analysis| analysis.members.clone())
            .unwrap_or_default();

        let mut scan = scan;
        if let Availability::Available(scan_value) = &mut scan {
            for candidate in &mut scan_value.candidates {
                let member = analysis_members
                    .iter()
                    .find(|member| member.symbol.eq_ignore_ascii_case(&candidate.symbol));
                match member {
                    Some(member) => {
                        let isin_matches = match (&candidate.isin, &member.isin) {
                            (Some(left), Some(right)) => left == right,
                            _ => true,
                        };
                        if !isin_matches {
                            candidate.analysis_join = JoinStatus::IsinMismatch;
                            candidate.gates = placeholder_gates();
                        } else {
                            candidate.analysis_join = JoinStatus::Matched;
                            candidate.gates = member.gates.clone();
                            candidate.analysis_member = Some(member.clone());
                        }
                    }
                    None => {
                        candidate.analysis_join = JoinStatus::NoMember;
                        candidate.gates = placeholder_gates();
                    }
                }
            }
        }

        if let Availability::Available(analysis_value) = &analysis {
            for member in &analysis_value.members {
                for warning in &member.gate_warnings {
                    warnings.push(format!("{}: {warning}", member.symbol));
                }
            }
        }

        Ok(Self {
            session: session.to_string(),
            artifacts,
            scan,
            analysis,
            research,
            breadth,
            lifecycle,
            benchmark,
            report,
            warnings,
            storage_root: root.path().to_path_buf(),
            storage_root_permissions_ok: root.permissions_ok(),
        })
    }

    pub fn candidate(&self, symbol: &str) -> Option<&CandidateView> {
        self.scan
            .available()?
            .candidates
            .iter()
            .find(|candidate| candidate.symbol.eq_ignore_ascii_case(symbol))
    }

    pub fn analysis_member(&self, symbol: &str) -> Option<&AnalysisMemberView> {
        self.analysis
            .available()?
            .members
            .iter()
            .find(|member| member.symbol.eq_ignore_ascii_case(symbol))
    }

    pub fn research_member(&self, symbol: &str) -> Option<&ResearchMemberView> {
        self.research.available()?.members.iter().find(|member| {
            member.requested_symbol.eq_ignore_ascii_case(symbol)
                || member
                    .effective_symbol
                    .as_deref()
                    .is_some_and(|value| value.eq_ignore_ascii_case(symbol))
        })
    }

    pub fn progress_rows(&self) -> Vec<ProgressRow> {
        let Some(scan) = self.scan.available() else {
            return Vec::new();
        };
        if self.analysis.available().is_none() {
            return Vec::new();
        }
        scan.candidates
            .iter()
            .filter_map(|candidate| {
                // Progress is analysis-derived. A candidate without a joined
                // analysis member has no progress row, so scan-only fields are
                // never shown under the analysis panel.
                let member = candidate.analysis_member.as_ref()?;
                Some(ProgressRow {
                    symbol: candidate.symbol.clone(),
                    latest_close: member.retest.last_close.clone(),
                    broken_high: member.levels.broken_high.clone(),
                    vs_level_percent: candidate.summary.vs_level_percent.clone(),
                    display_stop: member.levels.display_stop.clone(),
                    // Stop ATR is the artifact's risk-to-stop distance, not the
                    // nearest-support distance.
                    stop_atr: member.levels.risk_atr.clone(),
                    retest_state: member.retest.state.clone(),
                    age_sessions: member.retest.sessions_after_event,
                    nearest_resistance: member
                        .levels
                        .nearest_resistance
                        .as_ref()
                        .and_then(|level| level.price.clone()),
                    resistance_atr: member.levels.resistance_distance_atr.clone(),
                })
            })
            .collect()
    }

    pub fn evidence(&self) -> EvidenceView {
        EvidenceView {
            evidence_handle: self
                .scan
                .available()
                .and_then(|scan| scan.evidence_handle.clone()),
            scan_result_identity: self
                .scan
                .available()
                .and_then(|scan| scan.result_identity.clone()),
            scan_runtime_identity: self
                .scan
                .available()
                .and_then(|scan| scan.runtime_identity.clone()),
            scan_timestamp: self
                .scan
                .available()
                .and_then(|scan| scan.scan_timestamp.clone()),
            analysis_report_identity: self
                .analysis
                .available()
                .and_then(|analysis| analysis.report_identity.clone()),
            analysis_scan_binding: self
                .analysis
                .available()
                .and_then(|analysis| analysis.scan_result_identity.clone()),
            analysis_runtime_identity: self
                .analysis
                .available()
                .and_then(|analysis| analysis.scan_runtime_identity.clone()),
            lifecycle_report_identity: self
                .lifecycle
                .available()
                .and_then(|lifecycle| lifecycle.report_identity.clone()),
            lifecycle_scan_binding: self
                .lifecycle
                .available()
                .and_then(|lifecycle| lifecycle.scan_result_identity.clone()),
            lifecycle_analysis_binding: self
                .lifecycle
                .available()
                .and_then(|lifecycle| lifecycle.analysis_report_identity.clone()),
            research_contract: self
                .research
                .available()
                .map(|research| research.contract_version.clone()),
            breadth_schema: self
                .breadth
                .available()
                .map(|breadth| breadth.schema.clone()),
            breadth_window_first: self
                .breadth
                .available()
                .and_then(|breadth| breadth.window_first.clone()),
            breadth_window_last: self
                .breadth
                .available()
                .and_then(|breadth| breadth.window_last.clone()),
            benchmark_state: self
                .benchmark
                .available()
                .and_then(|benchmark| benchmark.state.clone()),
            benchmark_store_namespace: self
                .benchmark
                .available()
                .and_then(|benchmark| benchmark.store_namespace.clone()),
            benchmark_store_last_session: self
                .benchmark
                .available()
                .and_then(|benchmark| benchmark.store_last_session.clone()),
            benchmark_expected_session: self
                .benchmark
                .available()
                .and_then(|benchmark| benchmark.expected_session.clone()),
            provider_evidence: self
                .analysis
                .available()
                .map(|analysis| {
                    analysis
                        .members
                        .iter()
                        .map(|member| ProviderEvidenceView {
                            symbol: member.symbol.clone(),
                            request_count: member.provider_history.request_count,
                            retrieved_at: member.provider_history.retrieved_at.clone(),
                        })
                        .collect()
                })
                .unwrap_or_default(),
            research_evidence: self
                .research
                .available()
                .map(|research| {
                    research
                        .members
                        .iter()
                        .map(|member| ResearchEvidenceView {
                            symbol: member.requested_symbol.clone(),
                            result_identity: member.research_result_identity.clone(),
                            data_selection_time: member.data_selection_time.clone(),
                            evidence_known_at: member.research_evidence_known_at.clone(),
                        })
                        .collect()
                })
                .unwrap_or_default(),
            artifacts: self.artifacts.clone(),
        }
    }

    pub fn deferred_capabilities(&self) -> Vec<UnavailableCapability> {
        let mut output: Vec<UnavailableCapability> = Vec::new();
        let Some(scan) = self.scan.available() else {
            return output;
        };
        for candidate in &scan.candidates {
            for row in &candidate.analytical_scope {
                if row.disposition != "DEFERRED" {
                    continue;
                }
                let names = deferred_names(&row.family);
                for name in names {
                    if output.iter().any(|item| item.capability == name) {
                        continue;
                    }
                    output.push(UnavailableCapability {
                        capability: name.to_string(),
                        status: "DEFERRED".to_string(),
                        reason: row.reason.clone(),
                        governing: format!(
                            "analytical_scope: {} / {}",
                            row.family, row.disposition
                        ),
                        value: None,
                    });
                }
            }
        }
        output
    }

    pub fn unavailable_capabilities(&self) -> Vec<UnavailableCapability> {
        vec![
            UnavailableCapability {
                capability: "FUNDAMENTALS".to_string(),
                status: "NOT_IMPLEMENTED".to_string(),
                reason: "Bounded fundamental evidence is accepted direction but not implemented."
                    .to_string(),
                governing: "#178 and a future bounded-fundamentals contract".to_string(),
                value: None,
            },
            UnavailableCapability {
                capability: "FII_DII".to_string(),
                status: "NOT_IMPLEMENTED".to_string(),
                reason: "Institutional-flow context has no approved source or decision contract."
                    .to_string(),
                governing: "docs/notes/2026-08-07-research-vision-validation-and-instrument-extensibility.md"
                    .to_string(),
                value: None,
            },
            UnavailableCapability {
                capability: "GLOBAL_MACRO".to_string(),
                status: "NOT_IMPLEMENTED".to_string(),
                reason: "The engine computes scanned-cohort breadth, not global market context."
                    .to_string(),
                governing: "No approved global-macro contract".to_string(),
                value: None,
            },
            UnavailableCapability {
                capability: "NEWS_SENTIMENT".to_string(),
                status: "NOT_IMPLEMENTED".to_string(),
                reason: "Event notices are shown only when an admitted artifact provides them; no sentiment model exists."
                    .to_string(),
                governing: "No approved news/sentiment contract".to_string(),
                value: None,
            },
        ]
    }
}

impl StorageRoot {
    pub fn load_session(
        &self,
        session: &str,
        options: &ReaderOptions,
    ) -> Result<SessionView, LoadError> {
        SessionView::load(self, session, options)
    }
}

fn deferred_names(family: &str) -> Vec<&str> {
    let mut names = Vec::new();
    if family.contains("FUNDAMENTALS") {
        names.push("FUNDAMENTALS");
    }
    if family.contains("NEWS") || family.contains("SURVEILLANCE") {
        names.push("NEWS_SENTIMENT");
    }
    if names.is_empty() {
        names.push(family);
    }
    names
}

fn placeholder_gates() -> Vec<GateRow> {
    parse::EXPECTED_GATE_IDS
        .iter()
        .map(|id| GateRow {
            id: id.to_string(),
            status: GateStatus::Unavailable,
            status_raw: None,
            observed: serde_json::Value::Null,
            observed_display: String::new(),
            requirement: String::new(),
            reason: Some("ANALYSIS_MEMBER_UNAVAILABLE".to_string()),
        })
        .collect()
}

fn push_receipt(artifacts: &mut Vec<ArtifactReceipt>, receipt: Option<ArtifactReceipt>) {
    if let Some(receipt) = receipt {
        artifacts.push(receipt);
    }
}

fn top_schema(raw: &RawArtifact) -> Option<String> {
    raw.json
        .as_ref()?
        .get("schema")?
        .as_str()
        .map(str::to_string)
}

fn contract_schema(raw: &RawArtifact) -> Option<String> {
    raw.json
        .as_ref()?
        .get("contract_version")?
        .as_str()
        .map(str::to_string)
}

fn scan_observed_schema(raw: &RawArtifact) -> Option<String> {
    let value = raw.json.as_ref()?;
    let top = value.get("schema")?.as_str()?;
    if top == SCAN_ENVELOPE_SCHEMA {
        value
            .get("scan")?
            .get("schema")?
            .as_str()
            .map(str::to_string)
    } else {
        Some(top.to_string())
    }
}

fn load_json<T>(
    root: &StorageRoot,
    kind: ArtifactKind,
    session: &str,
    options: &ReaderOptions,
    allowed: &[&str],
    schema: impl Fn(&RawArtifact) -> Option<String>,
    parser: impl Fn(&RawArtifact) -> Result<T, String>,
) -> (Availability<T>, Option<ArtifactReceipt>) {
    let raw = match root.read_artifact(kind, session, options) {
        Ok(raw) => raw,
        Err(ArtifactError::Missing) => return (Availability::missing(), None),
        Err(error) => return (availability_from_error(error), None),
    };
    let receipt = raw.receipt();
    let observed = schema(&raw);
    if !observed
        .as_deref()
        .is_some_and(|observed| allowed.contains(&observed))
    {
        return (
            Availability::unsupported(
                observed,
                allowed.iter().map(|value| value.to_string()).collect(),
            ),
            Some(receipt),
        );
    }
    match parser(&raw) {
        Ok(value) => (Availability::present(value), Some(receipt)),
        Err(detail) => (Availability::corrupt(detail), Some(receipt)),
    }
}

fn load_report(
    root: &StorageRoot,
    session: &str,
    options: &ReaderOptions,
) -> (Availability<String>, Option<ArtifactReceipt>) {
    match root.read_artifact(ArtifactKind::PublishedReport, session, options) {
        Ok(raw) => {
            let receipt = raw.receipt();
            let text = raw.text.unwrap_or_default();
            (Availability::present(text), Some(receipt))
        }
        Err(ArtifactError::Missing) => (Availability::missing(), None),
        Err(error) => (availability_from_error(error), None),
    }
}

fn availability_from_error<T>(error: ArtifactError) -> Availability<T> {
    match error {
        ArtifactError::Missing => Availability::missing(),
        ArtifactError::Oversized { bytes, limit } => Availability::oversized(bytes, limit),
        ArtifactError::InsecurePath { detail } => Availability::insecure(detail),
        ArtifactError::Corrupt { detail } => Availability::corrupt(detail),
        ArtifactError::InvalidText { detail } => Availability::corrupt(detail),
        ArtifactError::Io { detail } => Availability::corrupt(detail),
    }
}
