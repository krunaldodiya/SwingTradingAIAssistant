mod support;

use serde_json::{Value, json};
use std::fs;
use support::*;
use swing_core::{Availability, GateStatus, ReaderOptions, StorageRoot};

fn load(fixture: &Fixture) -> swing_core::SessionView {
    StorageRoot::open(fixture.path())
        .expect("root")
        .load_session(SESSION, &ReaderOptions::default())
        .expect("session")
}

#[test]
fn discovers_session_pages_newest_first_and_ignores_other_files() {
    let fixture = Fixture::full();
    fixture.write_bytes("scan-2026-13-99.json", b"{}");
    fixture.write_text("scan-2026-11-29.err", "not a session");
    fixture.write_text("notes.txt", "not a session");
    let root = StorageRoot::open(fixture.path()).expect("root");

    assert_eq!(
        root.sessions().expect("sessions"),
        vec![SESSION, "2026-11-27"]
    );
}

#[test]
fn rejects_relative_storage_root() {
    let error = StorageRoot::open(std::path::Path::new("relative/path")).expect_err("must reject");
    assert!(error.to_string().contains("absolute"));
}

#[test]
fn loads_all_known_artifacts_and_preserves_schemas() {
    let fixture = Fixture::full();
    let session = load(&fixture);

    assert_eq!(session.session, SESSION);
    assert!(session.scan.is_available());
    assert!(session.analysis.is_available());
    assert!(session.breadth.is_available());
    assert!(session.lifecycle.is_available());
    assert!(session.benchmark.is_available());
    assert!(session.research.is_available());
    assert!(session.report.is_available());
    assert_eq!(session.artifacts.len(), 7);

    let scan = session.scan.available().expect("scan");
    assert_eq!(scan.schema, "swing-trade-scan@v3");
    assert_eq!(scan.universe_type.as_deref(), Some("NIFTY_200"));
    assert_eq!(scan.total_stocks, 3);
    assert_eq!(scan.evidence_handle.as_deref(), Some(HANDLE));

    let analysis = session.analysis.available().expect("analysis");
    assert_eq!(analysis.schema, "swing-analysis@v2");
    assert_eq!(analysis.latest_session, SESSION);
}

#[test]
fn analysis_identity_must_match_the_scan_it_was_computed_from() {
    let fixture = Fixture::full();
    let mut analysis = analysis_page(SCAN_ID);
    analysis["scan_result_identity_sha256"] =
        json!("ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff");
    fixture.write_json("analysis-2026-11-30.json", analysis);

    let session = load(&fixture);
    match &session.analysis {
        Availability::IdentityMismatch { field, .. } => {
            assert_eq!(field.as_str(), "scan_result_identity_sha256")
        }
        other => panic!("expected identity mismatch, got {other:?}"),
    }
    assert!(session.scan.is_available());
    assert!(session.warnings.iter().any(|w| w.contains("analysis")));
}

#[test]
fn lifecycle_identity_must_match_analysis_and_scan() {
    let fixture = Fixture::full();
    let mut lifecycle = lifecycle_page();
    lifecycle["analysis_report_identity_sha256"] =
        json!("ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff");
    fixture.write_json("lifecycle-2026-11-30.json", lifecycle);

    let session = load(&fixture);
    assert!(matches!(
        session.lifecycle,
        Availability::IdentityMismatch { .. }
    ));
    assert!(session.analysis.is_available());
}

#[test]
fn missing_analysis_does_not_hide_the_scan_or_report() {
    let fixture = Fixture::full();
    fixture.remove("analysis-2026-11-30.json");

    let session = load(&fixture);
    assert!(session.scan.is_available());
    assert!(session.report.is_available());
    assert!(matches!(session.analysis, Availability::Missing { .. }));
    assert!(matches!(
        session.lifecycle,
        Availability::MissingDependency { .. }
    ));
    assert!(matches!(
        session.breadth,
        Availability::MissingDependency { .. }
    ));
    assert!(matches!(
        session.benchmark,
        Availability::MissingDependency { .. }
    ));
}

#[test]
fn unsupported_schema_is_visible_and_not_parsed() {
    let fixture = Fixture::full();
    let mut scan = scan_page(SCAN_ID, RUNTIME_ID);
    scan["scan"]["schema"] = json!("swing-trade-scan@v99");
    fixture.write_json("scan-2026-11-30.json", scan);

    let session = load(&fixture);
    match &session.scan {
        Availability::UnsupportedSchema { observed, .. } => {
            assert_eq!(observed.as_deref(), Some("swing-trade-scan@v99"))
        }
        other => panic!("expected unsupported schema, got {other:?}"),
    }
    assert!(!session.analysis.is_available());
}

#[test]
fn corrupt_json_is_reported_without_content_leak() {
    let fixture = Fixture::full();
    fixture.write_bytes("scan-2026-11-30.json", b"{\"secret\": \"provider-key\"");

    let session = load(&fixture);
    match &session.scan {
        Availability::Corrupt { detail, .. } => {
            assert!(!detail.contains("provider-key"));
        }
        other => panic!("expected corrupt, got {other:?}"),
    }
}

#[test]
fn oversized_artifact_is_rejected_before_parsing() {
    let fixture = Fixture::full();
    let options = ReaderOptions {
        max_artifact_bytes: 64,
    };
    let session = StorageRoot::open(fixture.path())
        .expect("root")
        .load_session(SESSION, &options)
        .expect("session");

    assert!(matches!(
        session.scan,
        Availability::Oversized {
            bytes,
            limit: 64,
            ..
        } if bytes > 64
    ));
}

#[test]
fn symlinked_artifact_is_rejected() {
    #[cfg(unix)]
    {
        use std::os::unix::fs::symlink;
        let fixture = Fixture::full();
        let target = fixture.daily().join("scan-2026-11-27.json");
        let link = fixture.daily().join("scan-2026-11-30.json");
        fs::remove_file(&link).expect("remove");
        symlink(&target, &link).expect("symlink");
        fs::remove_file(&target).expect("remove target");

        let session = load(&fixture);
        assert!(matches!(session.scan, Availability::InsecurePath { .. }));
    }
}

#[test]
fn traversal_shaped_session_date_is_rejected() {
    let fixture = Fixture::full();
    let root = StorageRoot::open(fixture.path()).expect("root");
    let error = root
        .load_session("../../etc/passwd", &ReaderOptions::default())
        .expect_err("must reject");
    assert!(error.to_string().contains("session"));
}

#[test]
fn loose_storage_root_permissions_are_a_warning() {
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        let fixture = Fixture::full();
        fs::set_permissions(fixture.path(), fs::Permissions::from_mode(0o755)).expect("chmod");
        let root = StorageRoot::open(fixture.path()).expect("root");
        assert!(!root.permissions_ok());
        assert!(root.warnings().iter().any(|w| w.contains("permission")));
        assert!(
            root.load_session(SESSION, &ReaderOptions::default())
                .is_ok()
        );
    }
}

#[test]
fn gate_matrix_keeps_all_eight_gates_in_policy_order() {
    let fixture = Fixture::full();
    let session = load(&fixture);
    let candidate = session.candidate("AAA").expect("candidate");

    let ids: Vec<&str> = candidate.gates.iter().map(|g| g.id.as_str()).collect();
    assert_eq!(
        ids,
        vec![
            "ATR_AVAILABLE",
            "VOLUME_EXPANSION",
            "CANDLE_BODY_QUALITY",
            "RETEST_CONFIRMED",
            "WEEKLY_TREND_UP",
            "DEMAND_ZONE_VALID",
            "EXTENSION_WITHIN_2_ATR",
            "RISK_POSITIVE",
        ]
    );
    assert_eq!(candidate.gates[3].status, GateStatus::Pending);
    assert_eq!(candidate.gates[4].status, GateStatus::Fail);
    assert_eq!(candidate.gates[3].status.short_label(), "PEND");
}

#[test]
fn missing_gate_is_unavailable_not_pass() {
    let fixture = Fixture::full();
    let mut analysis = analysis_page(SCAN_ID);
    let gates = analysis["members"][0]["policy"]["gates"]
        .as_array_mut()
        .expect("gates");
    gates.retain(|gate| gate["id"] != "WEEKLY_TREND_UP");
    fixture.write_json("analysis-2026-11-30.json", analysis);

    let session = load(&fixture);
    let candidate = session.candidate("AAA").expect("candidate");
    let weekly = candidate
        .gates
        .iter()
        .find(|g| g.id == "WEEKLY_TREND_UP")
        .expect("placeholder");
    assert_eq!(weekly.status, GateStatus::Unavailable);
    assert_eq!(weekly.reason.as_deref(), Some("NOT_PRESENT_IN_ARTIFACT"));
}

#[test]
fn unknown_gate_status_is_unavailable_and_keeps_the_raw_value() {
    let fixture = Fixture::full();
    let mut analysis = analysis_page(SCAN_ID);
    analysis["members"][0]["policy"]["gates"][0]["status"] = json!("MAYBE");
    fixture.write_json("analysis-2026-11-30.json", analysis);

    let session = load(&fixture);
    let candidate = session.candidate("AAA").expect("candidate");
    assert_eq!(candidate.gates[0].status, GateStatus::Unavailable);
    assert_eq!(candidate.gates[0].status_raw.as_deref(), Some("MAYBE"));
    assert_eq!(
        candidate.gates[0].reason.as_deref(),
        Some("UNRECOGNIZED_STATUS: MAYBE")
    );
}

#[test]
fn numeric_strings_are_preserved_verbatim() {
    let fixture = Fixture::full();
    let mut scan = scan_page(SCAN_ID, RUNTIME_ID);
    scan["scan"]["candidates"][0]["candidate_summary"]["current_price_inr"] = json!("950");
    scan["scan"]["candidates"][0]["candidate_summary"]["volume_analysis"]["rvol"] = json!("6.04x");
    fixture.write_json("scan-2026-11-30.json", scan);

    let session = load(&fixture);
    let candidate = session.candidate("AAA").expect("candidate");
    assert_eq!(candidate.summary.current_price_inr.as_deref(), Some("950"));
    assert_eq!(candidate.summary.rvol.as_deref(), Some("6.04x"));
    assert_eq!(
        candidate.summary.risk_per_share_inr.as_deref(),
        Some("12.00")
    );
}

#[test]
fn candidate_and_analysis_members_join_by_symbol_and_isin() {
    let fixture = Fixture::full();
    let mut analysis = analysis_page(SCAN_ID);
    analysis["members"][0]["isin"] = json!("INE999Z01009");
    fixture.write_json("analysis-2026-11-30.json", analysis);

    let session = load(&fixture);
    let candidate = session.candidate("AAA").expect("candidate");
    assert_eq!(
        candidate.analysis_join,
        swing_core::JoinStatus::IsinMismatch
    );
    assert!(candidate.analysis_member.is_none());
    assert!(
        !session
            .progress_rows()
            .iter()
            .any(|row| row.symbol == "AAA"),
        "progress must not use scan-only fields when the analysis member is unjoined"
    );
}

#[test]
fn research_tier_and_soft_gates_are_preserved() {
    let fixture = Fixture::full();
    let session = load(&fixture);
    let candidate = session.candidate("AAA").expect("candidate");
    let member = candidate.analysis_member.as_ref().expect("member");
    let tier = member.tier.as_ref().expect("tier");

    assert_eq!(tier.tier, "RESEARCH_WATCH");
    assert_eq!(tier.mode, "PROVISIONAL_RESEARCH");
    assert!(
        tier.hard_gates
            .iter()
            .any(|g| g.id == "RISK_WITHIN_3_5_ATR")
    );
    assert_eq!(tier.soft_gates.len(), 3);
    assert_eq!(tier.soft_gates[1].strength.as_deref(), Some("WEAK"));
}

#[test]
fn deferred_analytical_families_are_displayed_from_the_artifact() {
    let fixture = Fixture::full();
    let session = load(&fixture);
    let candidate = session.candidate("AAA").expect("candidate");

    let deferred = candidate
        .analytical_scope
        .iter()
        .find(|row| row.disposition == "DEFERRED")
        .expect("deferred scope");
    assert!(deferred.family.contains("FUNDAMENTALS"));
    assert!(session.deferred_capabilities().iter().any(|capability| {
        capability.capability == "FUNDAMENTALS" && capability.status == "DEFERRED"
    }));
}

#[test]
fn unimplemented_capabilities_are_explicit_and_never_zero() {
    let fixture = Fixture::full();
    let session = load(&fixture);
    let capabilities = session.unavailable_capabilities();

    for name in ["FUNDAMENTALS", "FII_DII", "GLOBAL_MACRO", "NEWS_SENTIMENT"] {
        let capability = capabilities
            .iter()
            .find(|capability| capability.capability == name)
            .unwrap_or_else(|| panic!("missing {name}"));
        assert_eq!(capability.status, "NOT_IMPLEMENTED");
        assert!(capability.value.is_none(), "{name} must not carry a value");
    }
}

#[test]
fn breadth_caveat_and_benchmark_state_are_preserved() {
    let fixture = Fixture::full();
    let session = load(&fixture);

    let breadth = session.breadth.available().expect("breadth");
    assert!(
        breadth
            .caveat
            .as_deref()
            .unwrap_or_default()
            .contains("not an index")
    );
    assert_eq!(breadth.trend.as_deref(), Some("DETERIORATING"));
    assert_eq!(breadth.window_last.as_deref(), Some(SESSION));

    let benchmark = session.benchmark.available().expect("benchmark");
    assert_eq!(benchmark.state.as_deref(), Some("FRESH"));
    assert_eq!(benchmark.expected_session.as_deref(), Some(SESSION));
    assert!(
        benchmark
            .caveat
            .as_deref()
            .unwrap_or_default()
            .contains("Advisory only")
    );
}

#[test]
fn published_report_is_shown_as_published() {
    let fixture = Fixture::full();
    let session = load(&fixture);
    assert_eq!(
        session.report.available().expect("report").as_str(),
        REPORT_MARKDOWN
    );
}

#[test]
fn evidence_contains_handles_identities_and_raw_file_hashes() {
    let fixture = Fixture::full();
    let session = load(&fixture);
    let evidence = session.evidence();

    assert_eq!(evidence.evidence_handle.as_deref(), Some(HANDLE));
    assert_eq!(evidence.scan_result_identity.as_deref(), Some(SCAN_ID));
    assert_eq!(
        evidence.analysis_report_identity.as_deref(),
        Some(ANALYSIS_ID)
    );
    assert_eq!(
        evidence.lifecycle_report_identity.as_deref(),
        Some(LIFECYCLE_ID)
    );

    let scan = evidence
        .artifacts
        .iter()
        .find(|artifact| artifact.kind == "scan")
        .expect("scan receipt");
    assert_eq!(scan.file, "scan-2026-11-30.json");
    assert_eq!(scan.sha256.len(), 64);
    assert!(scan.bytes > 0);
}

#[test]
fn unknown_research_contract_is_unsupported_not_guessed() {
    let fixture = Fixture::full();
    let mut research = research_page();
    research["contract_version"] = json!("agent-current-research-run@v99");
    fixture.write_json("research-2026-11-30.json", research);

    let session = load(&fixture);
    assert!(matches!(
        session.research,
        Availability::UnsupportedSchema { .. }
    ));
}

#[test]
fn scan_only_session_still_loads() {
    let fixture = Fixture::full();
    let session = StorageRoot::open(fixture.path())
        .expect("root")
        .load_session("2026-11-27", &ReaderOptions::default())
        .expect("session");

    assert!(session.scan.is_available());
    assert!(matches!(session.analysis, Availability::Missing { .. }));
    assert!(matches!(session.report, Availability::Missing { .. }));
}

#[test]
fn duplicate_gate_ids_are_reported_and_not_deduplicated_silently() {
    let fixture = Fixture::full();
    let mut analysis = analysis_page(SCAN_ID);
    let duplicate = analysis["members"][0]["policy"]["gates"][0].clone();
    analysis["members"][0]["policy"]["gates"]
        .as_array_mut()
        .expect("gates")
        .push(duplicate);
    fixture.write_json("analysis-2026-11-30.json", analysis);

    let session = load(&fixture);
    let candidate = session.candidate("AAA").expect("candidate");
    assert_eq!(candidate.gates.len(), 9);
    assert!(
        session
            .warnings
            .iter()
            .any(|w| w.contains("duplicate gate"))
    );
}

#[test]
fn invalid_json_type_in_a_known_field_is_corrupt_not_panic() {
    let fixture = Fixture::full();
    let mut scan = scan_page(SCAN_ID, RUNTIME_ID);
    scan["scan"]["market_regime"] = json!("not an object");
    fixture.write_json("scan-2026-11-30.json", scan);

    let session = load(&fixture);
    assert!(matches!(session.scan, Availability::Corrupt { .. }));
}

#[test]
fn empty_daily_scan_directory_is_not_an_error() {
    let fixture = Fixture::empty();
    let root = StorageRoot::open(fixture.path()).expect("root");
    assert!(root.sessions().expect("sessions").is_empty());
}

#[test]
fn session_listing_is_stable_when_optional_artifacts_change() {
    let fixture = Fixture::full();
    let root = StorageRoot::open(fixture.path()).expect("root");
    let before = root.sessions().expect("sessions");
    fixture.remove("analysis-2026-11-30.json");
    let root = StorageRoot::open(fixture.path()).expect("root");
    let after = root.sessions().expect("sessions");
    assert_eq!(before, after);
}

#[test]
fn scan_envelope_and_bare_scan_are_both_accepted() {
    let fixture = Fixture::empty();
    let bare = scan_page(SCAN_ID, RUNTIME_ID)["scan"].clone();
    fixture.write_json("scan-2026-11-30.json", bare);
    let session = load(&fixture);
    assert!(session.scan.is_available());
    assert_eq!(
        session.scan.available().expect("scan").evidence_handle,
        None
    );
}

#[test]
fn sanitized_scan_summary_counts_are_integers_not_strings() {
    let fixture = Fixture::full();
    let session = load(&fixture);
    let scan = session.scan.available().expect("scan");
    assert_eq!(scan.eligible_count, 2);
    assert_eq!(scan.ineligible_count, 0);
    assert_eq!(scan.unknown_count, 1);
    assert_eq!(scan.candidate_count, 2);
}

#[test]
fn a_top_level_array_is_corrupt() {
    let fixture = Fixture::full();
    fixture.write_json("scan-2026-11-30.json", json!([]));
    let session = load(&fixture);
    assert!(matches!(session.scan, Availability::Corrupt { .. }));
}

#[test]
fn scan_without_candidates_array_is_corrupt() {
    let fixture = Fixture::full();
    let mut scan = scan_page(SCAN_ID, RUNTIME_ID);
    scan["scan"]
        .as_object_mut()
        .expect("scan")
        .remove("candidates");
    fixture.write_json("scan-2026-11-30.json", scan);
    let session = load(&fixture);
    assert!(matches!(session.scan, Availability::Corrupt { .. }));
}

#[test]
fn missing_optional_fields_render_as_absent_not_zero() {
    let fixture = Fixture::full();
    let mut scan = scan_page(SCAN_ID, RUNTIME_ID);
    scan["scan"]["candidates"][0]
        .as_object_mut()
        .expect("candidate")
        .remove("candidate_summary");
    fixture.write_json("scan-2026-11-30.json", scan);

    let session = load(&fixture);
    let candidate = session.candidate("AAA").expect("candidate");
    assert_eq!(candidate.summary.current_price_inr, None);
    assert_eq!(candidate.summary.rvol, None);
}

#[test]
fn raw_value_helper_is_available_for_advanced_evidence() {
    let fixture = Fixture::full();
    let session = load(&fixture);
    let candidate = session.candidate("AAA").expect("candidate");
    let raw: &Value = &candidate.raw;
    assert_eq!(raw["symbol"], "AAA");
}

#[test]
fn empty_report_identity_is_not_a_binding() {
    let fixture = Fixture::full();
    let mut analysis = analysis_page(SCAN_ID);
    analysis["report_identity_sha256"] = json!("");
    fixture.write_json("analysis-2026-11-30.json", analysis);

    let session = load(&fixture);
    assert!(!session.analysis.is_available());
    assert!(matches!(
        session.analysis,
        Availability::IdentityMismatch { .. }
    ));
}

#[test]
fn empty_scan_identity_fails_closed_and_blocks_analysis() {
    let fixture = Fixture::full();
    let mut scan = scan_page(SCAN_ID, RUNTIME_ID);
    scan["scan"]["result_identity_sha256"] = json!("");
    fixture.write_json("scan-2026-11-30.json", scan);

    let session = load(&fixture);
    assert!(!session.scan.is_available());
    assert!(!session.analysis.is_available());
}

#[test]
fn whitespace_identity_is_not_a_binding() {
    let fixture = Fixture::full();
    let mut scan = scan_page(SCAN_ID, RUNTIME_ID);
    scan["scan"]["result_identity_sha256"] = json!("   ");
    fixture.write_json("scan-2026-11-30.json", scan);

    let session = load(&fixture);
    assert!(!session.scan.is_available());
    assert!(!session.analysis.is_available());
}

#[test]
fn analysis_latest_session_must_match_the_selected_session() {
    let fixture = Fixture::full();
    let mut analysis = analysis_page(SCAN_ID);
    analysis["latest_session"] = json!("2026-11-29");
    fixture.write_json("analysis-2026-11-30.json", analysis);

    let session = load(&fixture);
    match &session.analysis {
        Availability::IdentityMismatch { field, .. } => assert_eq!(field, "latest_session"),
        other => panic!("expected session mismatch, got {other:?}"),
    }
}

#[test]
fn duplicate_json_object_keys_are_corrupt() {
    let fixture = Fixture::full();
    let text = serde_json::to_string(&scan_page(SCAN_ID, RUNTIME_ID)).expect("json");
    let duplicate = text.replacen(
        "\"schema\":\"scan-decision-evidence-envelope@v1\"",
        "\"schema\":\"scan-decision-evidence-envelope@v1\",\"schema\":\"scan-decision-evidence-envelope@v1\"",
        1,
    );
    assert_ne!(text, duplicate);
    fixture.write_bytes("scan-2026-11-30.json", duplicate.as_bytes());

    let session = load(&fixture);
    assert!(
        matches!(session.scan, Availability::Corrupt { .. }),
        "scan: {:?}",
        session.scan
    );
}

#[test]
fn duplicate_candidate_symbols_are_corrupt() {
    let fixture = Fixture::full();
    let mut scan = scan_page(SCAN_ID, RUNTIME_ID);
    let duplicate = scan["scan"]["candidates"][0].clone();
    scan["scan"]["candidates"]
        .as_array_mut()
        .expect("candidates")
        .push(duplicate);
    fixture.write_json("scan-2026-11-30.json", scan);

    let session = load(&fixture);
    assert!(matches!(session.scan, Availability::Corrupt { .. }));
}

#[test]
fn duplicate_analysis_member_symbols_are_corrupt() {
    let fixture = Fixture::full();
    let mut analysis = analysis_page(SCAN_ID);
    let duplicate = analysis["members"][0].clone();
    analysis["members"]
        .as_array_mut()
        .expect("members")
        .push(duplicate);
    fixture.write_json("analysis-2026-11-30.json", analysis);

    let session = load(&fixture);
    assert!(matches!(session.analysis, Availability::Corrupt { .. }));
}

#[test]
fn progress_uses_the_artifact_stop_risk_atr_and_does_not_substitute_a_stop() {
    let fixture = Fixture::full();
    let session = load(&fixture);
    let row = session
        .progress_rows()
        .into_iter()
        .find(|row| row.symbol == "AAA")
        .expect("progress row");
    assert_eq!(row.stop_atr.as_deref(), Some("1.20"));
    assert_eq!(row.display_stop.as_deref(), Some("90.00"));

    let mut analysis = analysis_page(SCAN_ID);
    analysis["members"][0]["levels"]
        .as_object_mut()
        .expect("levels")
        .remove("display_stop");
    fixture.write_json("analysis-2026-11-30.json", analysis);
    let session = load(&fixture);
    let row = session
        .progress_rows()
        .into_iter()
        .find(|row| row.symbol == "AAA")
        .expect("progress row");
    assert_eq!(row.display_stop, None);
}

#[test]
fn partial_lifecycle_keeps_all_seven_stages_with_unavailable_placeholders() {
    let fixture = Fixture::full();
    let mut lifecycle = lifecycle_page();
    lifecycle["members"][0]["stages"] = json!([
        {"id": "UNIVERSE", "status": "PASS", "observed": {"membership": "NIFTY_200"}}
    ]);
    fixture.write_json("lifecycle-2026-11-30.json", lifecycle);

    let session = load(&fixture);
    let member = session
        .lifecycle
        .available()
        .expect("lifecycle")
        .members
        .iter()
        .find(|member| member.symbol == "AAA")
        .expect("member");
    assert_eq!(member.stages.len(), 7);
    assert_eq!(member.stages[0].id, "UNIVERSE");
    let missing = member
        .stages
        .iter()
        .find(|stage| stage.id == "BASKET")
        .expect("basket");
    assert_eq!(missing.status.as_deref(), Some("UNAVAILABLE"));
    assert_eq!(missing.reason.as_deref(), Some("NOT_PRESENT_IN_ARTIFACT"));
}

#[test]
fn empty_breadth_window_is_not_a_binding() {
    let fixture = Fixture::full();
    let mut breadth = breadth_page();
    breadth["window"]["last"] = json!("");
    fixture.write_json("breadth-2026-11-30.json", breadth);
    let session = load(&fixture);
    assert!(!session.breadth.is_available());
    assert!(matches!(
        session.breadth,
        Availability::IdentityMismatch { .. }
    ));
}

#[test]
fn empty_benchmark_expected_session_is_not_a_binding() {
    let fixture = Fixture::full();
    let mut benchmark = benchmark_page();
    benchmark["expected_session"] = json!("");
    fixture.write_json("benchmark-freshness-2026-11-30.json", benchmark);
    let session = load(&fixture);
    assert!(!session.benchmark.is_available());
    assert!(matches!(
        session.benchmark,
        Availability::IdentityMismatch { .. }
    ));
}

#[test]
fn candidate_without_analysis_member_is_explicitly_unavailable() {
    let fixture = Fixture::full();
    fixture.remove("analysis-2026-11-30.json");
    let session = load(&fixture);
    let candidate = session.candidate("AAA").expect("candidate");
    assert_eq!(candidate.outcome(), "ANALYSIS_UNAVAILABLE");
    assert_eq!(candidate.analysis_join, swing_core::JoinStatus::NoMember);
}

#[test]
fn invalid_analysis_scan_binding_is_rejected() {
    let fixture = Fixture::full();
    let mut analysis = analysis_page(SCAN_ID);
    analysis["scan_result_identity_sha256"] = json!("not-a-sha256");
    fixture.write_json("analysis-2026-11-30.json", analysis);
    let session = load(&fixture);
    assert!(!session.analysis.is_available());
}

#[test]
fn empty_lifecycle_identity_is_rejected() {
    let fixture = Fixture::full();
    let mut lifecycle = lifecycle_page();
    lifecycle["report_identity_sha256"] = json!("");
    fixture.write_json("lifecycle-2026-11-30.json", lifecycle);
    let session = load(&fixture);
    assert!(!session.lifecycle.is_available());
    assert!(matches!(session.lifecycle, Availability::Corrupt { .. }));
}

#[test]
fn empty_lifecycle_binding_is_rejected() {
    let fixture = Fixture::full();
    let mut lifecycle = lifecycle_page();
    lifecycle["scan_result_identity_sha256"] = json!("");
    fixture.write_json("lifecycle-2026-11-30.json", lifecycle);
    let session = load(&fixture);
    assert!(!session.lifecycle.is_available());
    assert!(matches!(session.lifecycle, Availability::Corrupt { .. }));
}
