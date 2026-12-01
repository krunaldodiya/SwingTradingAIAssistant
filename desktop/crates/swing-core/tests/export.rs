mod support;

use serde_json::Value;
use std::fs;
use support::*;
use swing_core::export::{
    ExportFormat, ExportOptions, csv_export, json_export, markdown_export, write_export,
};
use swing_core::{ReaderOptions, StorageRoot};

fn load(fixture: &Fixture) -> swing_core::SessionView {
    StorageRoot::open(fixture.path())
        .expect("root")
        .load_session(SESSION, &ReaderOptions::default())
        .expect("session")
}

#[test]
fn json_export_is_deterministic_and_self_describing() {
    let fixture = Fixture::full();
    let session = load(&fixture);
    let first = json_export(&session, "2026-12-01T00:00:00Z").expect("json");
    let second = json_export(&session, "2026-12-01T00:00:00Z").expect("json");
    assert_eq!(first, second);

    let parsed: Value = serde_json::from_str(&first).expect("valid json");
    assert_eq!(parsed["schema"], "swing-desktop-session-export@v1");
    assert_eq!(parsed["session"]["session"], SESSION);
    assert_eq!(parsed["artifacts"].as_array().expect("artifacts").len(), 7);
    assert!(parsed["boundary"].as_array().expect("boundary").len() >= 3);
    let capabilities = parsed["unavailable_capabilities"]
        .as_array()
        .expect("capabilities");
    assert!(capabilities.iter().any(|capability| {
        capability["capability"] == "FUNDAMENTALS"
            && capability["status"] == "NOT_IMPLEMENTED"
            && capability["value"].is_null()
    }));
}

#[test]
fn json_export_contains_no_absolute_owner_private_path() {
    let fixture = Fixture::full();
    let session = load(&fixture);
    let text = json_export(&session, "2026-12-01T00:00:00Z").expect("json");
    let root = fixture.path().to_string_lossy().to_string();
    assert!(!text.contains(&root), "export leaked the storage root");
    assert!(
        !text.contains("daily-scan/"),
        "export leaked a relative path"
    );
    assert!(text.contains("scan-2026-11-30.json"));
    assert!(
        !text.contains("\"raw\""),
        "export leaked raw artifact payloads"
    );
}

#[test]
fn markdown_export_contains_the_gate_matrix_and_boundary() {
    let fixture = Fixture::full();
    let session = load(&fixture);
    let text = markdown_export(&session);

    assert!(text.contains("## Strict policy gates"));
    assert!(text.contains(
        "| Symbol | Outcome | ATR | VOL | CANDLE | RETEST | WEEKLY | DEMAND | EXT | RISK |"
    ));
    assert!(text.contains("| AAA |"));
    assert!(text.contains("PEND"));
    assert!(text.contains("FAIL"));
    assert!(text.contains("Scanned: **3**; evaluated: 3"));
    assert!(text.contains("Scanned-member median return"));
    assert!(text.contains("Benchmark caveat"));
    assert!(text.contains("Lifecycle scan binding"));
    assert!(text.contains("Breadth window end"));
    assert!(text.contains("Benchmark expected session"));
    assert!(text.contains("raw_file_sha256"));
    assert!(text.contains("### Provider evidence"));
    assert!(text.contains("2026-11-30T15:00:00+00:00"));
    assert!(text.contains("### Research evidence"));
    assert!(text.contains("2026-11-30T15:15:30Z"));
    assert!(text.contains("## Boundary"));
    assert!(text.contains("not a recommendation"));
    assert!(text.contains("Fundamentals"));
    assert!(text.contains("NOT_IMPLEMENTED"));
}

#[test]
fn markdown_export_never_calls_a_level_a_target() {
    let fixture = Fixture::full();
    let session = load(&fixture);
    let text = markdown_export(&session).to_lowercase();
    assert!(!text.contains("target price"));
    assert!(!text.contains("expected return"));
    assert!(!text.contains("buy signal"));
}

#[test]
fn csv_export_has_stable_headers() {
    let fixture = Fixture::full();
    let session = load(&fixture);
    let csv = csv_export(&session);

    assert_eq!(
        csv.candidates.lines().next().expect("header"),
        "symbol,isin,exchange,universe_tier,decision,setup_event,setup_direction,event_session,age_completed_sessions,current_price_inr,broken_high_inr,supporting_stop_inr,risk_per_share_inr,rvol,industry,sector_participation_rate,outcome"
    );
    assert_eq!(
        csv.gates.lines().next().expect("header"),
        "symbol,gate_id,status,status_raw,observed,requirement,reason"
    );
    assert_eq!(
        csv.progress.lines().next().expect("header"),
        "symbol,latest_close,broken_high,vs_level_percent,display_stop,stop_atr,retest_state,age_sessions,nearest_resistance,resistance_atr"
    );
    assert_eq!(
        csv.evidence.lines().next().expect("header"),
        "kind,file,bytes,raw_file_sha256,schema"
    );
    assert_eq!(
        csv.availability.lines().next().expect("header"),
        "kind,status,detail"
    );
    assert!(csv.availability.contains("scan,AVAILABLE"));
    assert!(csv.availability.contains("analysis,AVAILABLE"));
    assert_eq!(csv.gates.lines().count(), 17);
}

#[test]
fn csv_export_quotes_commas_and_quotes() {
    let fixture = Fixture::full();
    let mut scan = scan_page(SCAN_ID, RUNTIME_ID);
    scan["scan"]["candidates"][0]["candidate_summary"]["industry"] =
        serde_json::json!("Financial, \"Services\"");
    fixture.write_json("scan-2026-11-30.json", scan);
    let session = load(&fixture);
    let csv = csv_export(&session);

    assert!(csv.candidates.contains("\"Financial, \"\"Services\"\"\""));
}

#[test]
fn json_export_preserves_unavailable_states() {
    let fixture = Fixture::full();
    fixture.remove("analysis-2026-11-30.json");
    let session = load(&fixture);
    let text = json_export(&session, "2026-12-01T00:00:00Z").expect("json");
    let parsed: Value = serde_json::from_str(&text).expect("valid json");
    assert_eq!(parsed["session"]["analysis"]["status"], "MISSING");
    assert_eq!(
        parsed["session"]["lifecycle"]["status"],
        "MISSING_DEPENDENCY"
    );
}

#[test]
fn writes_json_export_to_the_chosen_directory() {
    let fixture = Fixture::full();
    let session = load(&fixture);
    let out = secure_tempdir();
    let paths = write_export(
        &session,
        ExportFormat::Json,
        out.path(),
        "2026-12-01T00:00:00Z",
        &ExportOptions::default(),
    )
    .expect("write export");

    assert_eq!(paths.len(), 1);
    assert_eq!(
        paths[0].file_name().and_then(|name| name.to_str()),
        Some("swing-research-2026-11-30.json")
    );
    let text = fs::read_to_string(&paths[0]).expect("read");
    assert!(text.contains("swing-desktop-session-export@v1"));
}

#[test]
fn writes_csv_export_as_a_directory_of_tables() {
    let fixture = Fixture::full();
    let session = load(&fixture);
    let out = secure_tempdir();
    let paths = write_export(
        &session,
        ExportFormat::Csv,
        out.path(),
        "2026-12-01T00:00:00Z",
        &ExportOptions::default(),
    )
    .expect("write export");

    let names: Vec<&str> = paths
        .iter()
        .filter_map(|path| path.file_name().and_then(|name| name.to_str()))
        .collect();
    assert_eq!(
        names,
        vec![
            "candidates.csv",
            "gates.csv",
            "progress.csv",
            "evidence.csv",
            "availability.csv"
        ]
    );
    assert!(paths.iter().all(|path| path.exists()));
}

#[test]
fn existing_export_is_not_overwritten_without_confirmation() {
    let fixture = Fixture::full();
    let session = load(&fixture);
    let out = secure_tempdir();
    let options = ExportOptions::default();
    write_export(
        &session,
        ExportFormat::Json,
        out.path(),
        "2026-12-01T00:00:00Z",
        &options,
    )
    .expect("first export");

    let error = write_export(
        &session,
        ExportFormat::Json,
        out.path(),
        "2026-12-01T00:00:00Z",
        &options,
    )
    .expect_err("must not overwrite");
    assert!(error.to_string().contains("exists"));
}

#[test]
fn overwrite_can_be_explicitly_allowed() {
    let fixture = Fixture::full();
    let session = load(&fixture);
    let out = secure_tempdir();
    let options = ExportOptions { overwrite: true };
    write_export(
        &session,
        ExportFormat::Markdown,
        out.path(),
        "2026-12-01T00:00:00Z",
        &options,
    )
    .expect("first");
    write_export(
        &session,
        ExportFormat::Markdown,
        out.path(),
        "2026-12-01T00:00:00Z",
        &options,
    )
    .expect("second");
}

#[test]
fn markdown_export_survives_zero_candidates() {
    let fixture = Fixture::empty();
    let mut scan = scan_page(SCAN_ID, RUNTIME_ID);
    scan["scan"]["candidates"] = serde_json::json!([]);
    scan["scan"]["candidate_count"] = serde_json::json!(0);
    fixture.write_json("scan-2026-11-30.json", scan);
    let session = load(&fixture);
    let text = markdown_export(&session);
    assert!(text.contains("No candidates"));
    assert!(text.contains("## Boundary"));
}

#[test]
fn markdown_marks_a_missing_scan_as_unavailable_not_empty() {
    let fixture = Fixture::full();
    fixture.remove("scan-2026-11-30.json");
    let session = load(&fixture);
    let text = markdown_export(&session);
    assert!(text.contains("Scan unavailable"));
    assert!(!text.contains("No candidates."));
    assert!(!text.contains("No progress rows."));
}

#[test]
fn markdown_marks_a_missing_analysis_outcome_as_unavailable() {
    let fixture = Fixture::full();
    fixture.remove("analysis-2026-11-30.json");
    let session = load(&fixture);
    let text = markdown_export(&session);
    assert!(text.contains("ANALYSIS_UNAVAILABLE"));
    assert!(text.contains("Analysis unavailable"));
    assert!(!text.contains("No research-watch members."));
    assert!(
        !text.contains(
            "| AAA | NIFTY_100 | BOS | 5 | 102.00 | 90.00 | 12.00 | RESEARCH_CANDIDATE |"
        )
    );
}

#[test]
fn csv_availability_reports_missing_scan_and_analysis() {
    let fixture = Fixture::full();
    fixture.remove("scan-2026-11-30.json");
    let session = load(&fixture);
    let csv = csv_export(&session);
    assert!(
        csv.availability
            .lines()
            .any(|line| line == "scan,MISSING,not present")
    );
    assert!(
        csv.availability
            .lines()
            .any(|line| line.starts_with("analysis,MISSING_DEPENDENCY,"))
    );

    let fixture = Fixture::full();
    fixture.remove("analysis-2026-11-30.json");
    let session = load(&fixture);
    let csv = csv_export(&session);
    assert!(
        csv.availability
            .lines()
            .any(|line| line == "analysis,MISSING,not present")
    );
    assert!(csv.candidates.contains("ANALYSIS_UNAVAILABLE"));
}

#[test]
fn csv_progress_marks_missing_values_with_the_same_reason_as_markdown() {
    let fixture = Fixture::full();
    let mut analysis = analysis_page(SCAN_ID);
    analysis["members"][0]["levels"]
        .as_object_mut()
        .expect("levels")
        .remove("display_stop");
    analysis["members"][0]["levels"]
        .as_object_mut()
        .expect("levels")
        .remove("risk_atr");
    fixture.write_json("analysis-2026-11-30.json", analysis);
    let session = load(&fixture);
    let csv = csv_export(&session);
    let row = csv
        .progress
        .lines()
        .find(|line| line.starts_with("AAA,"))
        .expect("progress row");
    assert!(row.contains("— (not in artifact)"));
}
