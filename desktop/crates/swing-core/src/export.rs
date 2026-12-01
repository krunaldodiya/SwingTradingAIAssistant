use crate::artifacts::ArtifactReceipt;
use crate::view::{Availability, CandidateView, SessionView, UnavailableCapability};
use serde::Serialize;
use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};
use thiserror::Error;

const EXPORT_SCHEMA: &str = "swing-desktop-session-export@v1";
const BOUNDARY: [&str; 4] = [
    "Every value is copied from a retained artifact; this is not a recommendation.",
    "No target, ranking, or performance claim is made.",
    "Fundamentals, FII/DII, global macro, and news sentiment are not implemented.",
    "This export is owner-private research evidence.",
];

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ExportFormat {
    Json,
    Markdown,
    Csv,
}

#[derive(Clone, Copy, Debug, Default, Eq, PartialEq)]
pub struct ExportOptions {
    pub overwrite: bool,
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct CsvBundle {
    pub candidates: String,
    pub gates: String,
    pub progress: String,
    pub evidence: String,
    pub availability: String,
}

#[derive(Debug, Error)]
pub enum ExportError {
    #[error("export target is not a directory: {0}")]
    NotDirectory(String),
    #[error("export target already exists: {0}")]
    Exists(String),
    #[error("export path is not a safe regular path: {0}")]
    InsecurePath(String),
    #[error("export into a storage root with loose permissions is blocked")]
    InsecureStorageRoot,
    #[error("could not write export {path}: {source}")]
    Io {
        path: String,
        #[source]
        source: std::io::Error,
    },
    #[error("could not serialize the export: {0}")]
    Serialize(String),
}

#[derive(Serialize)]
struct JsonExport<'a> {
    schema: &'static str,
    generated_at: &'a str,
    session: &'a SessionView,
    artifacts: &'a [ArtifactReceipt],
    unavailable_capabilities: Vec<UnavailableCapability>,
    boundary: [&'static str; 4],
}

pub fn json_export(session: &SessionView, generated_at: &str) -> Result<String, ExportError> {
    let mut unavailable_capabilities = session.unavailable_capabilities();
    for capability in session.deferred_capabilities() {
        if unavailable_capabilities
            .iter()
            .any(|explicit| explicit.capability == capability.capability)
        {
            continue;
        }
        unavailable_capabilities.push(capability);
    }
    let export = JsonExport {
        schema: EXPORT_SCHEMA,
        generated_at,
        session,
        artifacts: &session.artifacts,
        unavailable_capabilities,
        boundary: BOUNDARY,
    };
    serde_json::to_string_pretty(&export).map_err(|error| ExportError::Serialize(error.to_string()))
}

pub fn markdown_export(session: &SessionView) -> String {
    let mut out = String::new();
    out.push_str(&format!("# Swing research — {}\n\n", session.session));
    out.push_str("> Read-only desktop export. Every value is copied from a retained artifact.\n\n");

    out.push_str("## Session summary\n\n");
    match session.scan.available() {
        Some(scan) => {
            out.push_str(&format!("- Completed session: **{}**\n", session.session));
            if let Some(handle) = &scan.evidence_handle {
                out.push_str(&format!("- Evidence handle: `{handle}`\n"));
            }
            out.push_str(&format!(
                "- Scanned: **{}**; evaluated: {} (eligible {}, ineligible {}, unknown {})\n",
                scan.total_stocks,
                scan.evaluated_count,
                scan.eligible_count,
                scan.ineligible_count,
                scan.unknown_count
            ));
            out.push_str(&format!("- Candidates: **{}**\n", scan.candidate_count));
            if let Some(regime) = &scan.market_regime.regime {
                out.push_str(&format!(
                    "- Regime: `{regime}` (uptrend {}, downtrend {})\n",
                    scan.market_regime.uptrend_percent.as_deref().unwrap_or("—"),
                    scan.market_regime
                        .downtrend_percent
                        .as_deref()
                        .unwrap_or("—")
                ));
            }
            if let Some(benchmark) = &scan.benchmark_median_return_20d {
                out.push_str(&format!("- Scanned-member median return: {benchmark}\n"));
            }
            if let Some(caveat) = session
                .benchmark
                .available()
                .and_then(|benchmark| benchmark.caveat.as_deref())
            {
                out.push_str(&format!("- Benchmark caveat: {caveat}\n"));
            }
        }
        None => {
            out.push_str("- Scan unavailable: ");
            out.push_str(&availability_text(&session.scan));
            out.push('\n');
        }
    }
    out.push('\n');

    out.push_str("## Candidates\n\n");
    if !session.scan.is_available() {
        out.push_str("- Scan unavailable: ");
        out.push_str(&availability_text(&session.scan));
        out.push_str("\n\n");
    } else {
        let candidates = session
            .scan
            .available()
            .map(|scan| scan.candidates.as_slice())
            .unwrap_or(&[]);
        if candidates.is_empty() {
            out.push_str("No candidates.\n\n");
        } else {
            out.push_str("| Symbol | Tier | Event | Age | Price | Stop | Risk/share | Outcome |\n");
            out.push_str("|---|---|---|---:|---:|---:|---:|---|\n");
            for candidate in candidates {
                out.push_str(&format!(
                    "| {} | {} | {} | {} | {} | {} | {} | {} |\n",
                    md_cell(&candidate.symbol),
                    md_cell(candidate.universe_tier.as_deref().unwrap_or("—")),
                    md_cell(candidate.summary.setup_event.as_deref().unwrap_or("—")),
                    candidate
                        .summary
                        .age_completed_sessions
                        .map(|value| value.to_string())
                        .unwrap_or_else(|| "—".to_string()),
                    md_cell(
                        candidate
                            .summary
                            .current_price_inr
                            .as_deref()
                            .unwrap_or("—")
                    ),
                    md_cell(
                        candidate
                            .summary
                            .supporting_stop_inr
                            .as_deref()
                            .unwrap_or("—")
                    ),
                    md_cell(
                        candidate
                            .summary
                            .risk_per_share_inr
                            .as_deref()
                            .unwrap_or("—")
                    ),
                    md_cell(candidate_outcome(candidate))
                ));
            }
            out.push('\n');

            for candidate in candidates {
                let failed: Vec<&str> = candidate
                    .gates
                    .iter()
                    .filter(|gate| gate.status == crate::view::GateStatus::Fail)
                    .map(|gate| gate.id.as_str())
                    .collect();
                let pending: Vec<&str> = candidate
                    .gates
                    .iter()
                    .filter(|gate| gate.status == crate::view::GateStatus::Pending)
                    .map(|gate| gate.id.as_str())
                    .collect();
                if !failed.is_empty() || !pending.is_empty() {
                    out.push_str(&format!(
                        "- `{}`: FAIL {}; PENDING {}.\n",
                        candidate.symbol,
                        if failed.is_empty() {
                            "—".to_string()
                        } else {
                            failed.join(", ")
                        },
                        if pending.is_empty() {
                            "—".to_string()
                        } else {
                            pending.join(", ")
                        }
                    ));
                }
            }
            out.push('\n');
        }

        out.push_str("### Strict policy gates\n\n");
        out.push_str(
            "Displayed from `swing-analysis-policy@v1`; no gate is re-evaluated here.\n\n",
        );
        out.push_str(
            "| Symbol | Outcome | ATR | VOL | CANDLE | RETEST | WEEKLY | DEMAND | EXT | RISK |\n",
        );
        out.push_str("|---|---|---|---|---|---|---|---|---|---|\n");
        let mut wrote_gate_row = false;
        for candidate in candidates {
            let cells: Vec<&str> = candidate
                .gates
                .iter()
                .take(8)
                .map(|gate| gate.status.short_label())
                .collect();
            if cells.len() == 8 {
                out.push_str(&format!(
                    "| {} | {} | {} | {} | {} | {} | {} | {} | {} | {} |\n",
                    md_cell(&candidate.symbol),
                    md_cell(candidate_outcome(candidate)),
                    cells[0],
                    cells[1],
                    cells[2],
                    cells[3],
                    cells[4],
                    cells[5],
                    cells[6],
                    cells[7]
                ));
                wrote_gate_row = true;
            }
        }
        if !wrote_gate_row {
            out.push_str("| — | — | UNAV | UNAV | UNAV | UNAV | UNAV | UNAV | UNAV | UNAV |\n");
        }
        out.push('\n');
    }

    out.push_str("## Research watchlist and artifact-observed progress\n\n");
    out.push_str("Provisional watch tier only; not a strict finalist or a recommendation.\n\n");
    let watch_rows = session
        .analysis
        .available()
        .map(|analysis| {
            analysis
                .members
                .iter()
                .filter(|member| {
                    member.tier.as_ref().is_some_and(|tier| {
                        tier.tier == "RESEARCH_QUALIFIED" || tier.tier == "RESEARCH_WATCH"
                    })
                })
                .collect::<Vec<_>>()
        })
        .unwrap_or_default();
    if !session.analysis.is_available() {
        out.push_str("- Analysis unavailable: ");
        out.push_str(&availability_text(&session.analysis));
        out.push_str("\n\n");
    } else if watch_rows.is_empty() {
        out.push_str("No research-watch members.\n\n");
    } else {
        out.push_str("| Symbol | Tier | Volume | Weekly | Candle | Risk ATR | Flags |\n");
        out.push_str("|---|---|---|---|---|---:|---|\n");
        for member in &watch_rows {
            let tier = member.tier.as_ref().expect("filtered");
            out.push_str(&format!(
                "| {} | {} | {} | {} | {} | {} | {} |\n",
                md_cell(&member.symbol),
                md_cell(&tier.tier),
                md_cell(&soft_strength(tier, "VOLUME_EXPANSION")),
                md_cell(&soft_strength(tier, "WEEKLY_TREND_UP")),
                md_cell(&soft_strength(tier, "CANDLE_BODY_QUALITY")),
                md_cell(
                    tier.hard_gates
                        .iter()
                        .find(|gate| gate.id == "RISK_WITHIN_3_5_ATR")
                        .map(|gate| gate.observed_display.as_str())
                        .unwrap_or("—")
                ),
                md_cell(&tier.flags.join(", "))
            ));
        }
        out.push('\n');
    }

    let progress = session.progress_rows();
    out.push_str("### Artifact-observed progress\n\n");
    out.push_str(
        "Progress is copied from retained analysis; it is not P&L or a performance claim.\n\n",
    );
    if !session.scan.is_available() {
        out.push_str("- Progress unavailable: ");
        out.push_str(&availability_text(&session.scan));
        out.push_str("\n\n");
    } else if !session.analysis.is_available() {
        out.push_str("- Progress unavailable: ");
        out.push_str(&availability_text(&session.analysis));
        out.push_str("\n\n");
    } else if progress.is_empty() {
        out.push_str("No progress rows.\n\n");
    } else {
        out.push_str("| Symbol | Last | Vs level | Stop | Stop ATR | Retest | Age | Res ATR |\n");
        out.push_str("|---|---:|---:|---:|---:|---|---:|---:|\n");
        for row in &progress {
            out.push_str(&format!(
                "| {} | {} | {} | {} | {} | {} | {} | {} |\n",
                md_cell(&row.symbol),
                md_cell(row.latest_close.as_deref().unwrap_or("— (not in artifact)")),
                md_cell(
                    row.vs_level_percent
                        .as_deref()
                        .unwrap_or("— (not in artifact)")
                ),
                md_cell(row.display_stop.as_deref().unwrap_or("— (not in artifact)")),
                md_cell(row.stop_atr.as_deref().unwrap_or("— (not in artifact)")),
                md_cell(row.retest_state.as_deref().unwrap_or("— (not in artifact)")),
                row.age_sessions
                    .map(|value| value.to_string())
                    .unwrap_or_else(|| "—".to_string()),
                md_cell(
                    row.resistance_atr
                        .as_deref()
                        .unwrap_or("— (not in artifact)")
                ),
            ));
        }
        out.push('\n');
    }

    out.push_str("## Market breadth\n\n");
    match session.breadth.available() {
        Some(breadth) => {
            out.push_str(&format!(
                "- Trend: `{}`; confluence: `{}`\n",
                breadth.trend.as_deref().unwrap_or("—"),
                breadth.confluence.as_deref().unwrap_or("—")
            ));
            out.push_str(&format!(
                "- Sessions observed: {}; unavailable records: {}\n",
                breadth
                    .sessions_observed
                    .map(|value| value.to_string())
                    .unwrap_or_else(|| "—".to_string()),
                breadth
                    .unavailable_evidence_records
                    .map(|value| value.to_string())
                    .unwrap_or_else(|| "—".to_string())
            ));
            if let Some(caveat) = &breadth.caveat {
                out.push_str(&format!("- Caveat: {caveat}\n"));
            }
        }
        None => {
            out.push_str("- Breadth unavailable: ");
            out.push_str(&availability_text(&session.breadth));
            out.push('\n');
        }
    }
    if let Some(benchmark) = session.benchmark.available() {
        out.push_str(&format!(
            "- Benchmark freshness: `{}`; expected session {}; store session {}\n",
            benchmark.state.as_deref().unwrap_or("—"),
            benchmark.expected_session.as_deref().unwrap_or("—"),
            benchmark.store_last_session.as_deref().unwrap_or("—")
        ));
    }
    out.push('\n');

    out.push_str("## Data quality and warnings\n\n");
    out.push_str(&format!(
        "- Artifacts loaded: {} of 7\n",
        session.artifacts.len()
    ));
    for artifact in &session.artifacts {
        out.push_str(&format!(
            "- `{}`: `{}` ({} bytes)\n",
            artifact.kind, artifact.file, artifact.bytes
        ));
    }
    for (kind, available) in [
        ("scan", session.scan.is_available()),
        ("analysis", session.analysis.is_available()),
        ("research", session.research.is_available()),
        ("breadth", session.breadth.is_available()),
        ("lifecycle", session.lifecycle.is_available()),
        ("benchmark", session.benchmark.is_available()),
        ("report", session.report.is_available()),
    ] {
        if !available {
            out.push_str(&format!("- `{kind}` is not available for this session.\n"));
        }
    }
    for warning in &session.warnings {
        out.push_str(&format!("- WARNING: {warning}\n"));
    }
    out.push('\n');

    out.push_str("## Evidence\n\n");
    let evidence = session.evidence();
    for (label, value) in [
        ("Evidence handle", evidence.evidence_handle.as_deref()),
        (
            "Scan result identity",
            evidence.scan_result_identity.as_deref(),
        ),
        (
            "Scan runtime identity",
            evidence.scan_runtime_identity.as_deref(),
        ),
        (
            "Analysis report identity",
            evidence.analysis_report_identity.as_deref(),
        ),
        (
            "Analysis scan binding",
            evidence.analysis_scan_binding.as_deref(),
        ),
        (
            "Analysis runtime identity",
            evidence.analysis_runtime_identity.as_deref(),
        ),
        ("Scan timestamp", evidence.scan_timestamp.as_deref()),
        (
            "Lifecycle report identity",
            evidence.lifecycle_report_identity.as_deref(),
        ),
        (
            "Lifecycle scan binding",
            evidence.lifecycle_scan_binding.as_deref(),
        ),
        (
            "Lifecycle analysis binding",
            evidence.lifecycle_analysis_binding.as_deref(),
        ),
        ("Research contract", evidence.research_contract.as_deref()),
        ("Breadth schema", evidence.breadth_schema.as_deref()),
        (
            "Breadth window start",
            evidence.breadth_window_first.as_deref(),
        ),
        (
            "Breadth window end",
            evidence.breadth_window_last.as_deref(),
        ),
        (
            "Benchmark store namespace",
            evidence.benchmark_store_namespace.as_deref(),
        ),
        (
            "Benchmark store last session",
            evidence.benchmark_store_last_session.as_deref(),
        ),
        (
            "Benchmark expected session",
            evidence.benchmark_expected_session.as_deref(),
        ),
    ] {
        if let Some(value) = value {
            out.push_str(&format!("- {label}: `{value}`\n"));
        }
    }
    out.push('\n');
    out.push_str("| Kind | File | Bytes | raw_file_sha256 | Schema |\n");
    out.push_str("|---|---|---:|---|---|\n");
    for artifact in &session.artifacts {
        out.push_str(&format!(
            "| {} | {} | {} | `{}` | {} |\n",
            md_cell(&artifact.kind),
            md_cell(&artifact.file),
            artifact.bytes,
            artifact.sha256,
            md_cell(artifact.schema.as_deref().unwrap_or("—"))
        ));
    }
    out.push('\n');

    out.push_str("### Provider evidence\n\n");
    if evidence.provider_evidence.is_empty() {
        out.push_str("No provider evidence rows.\n\n");
    } else {
        out.push_str("| Symbol | Requests | Retrieved at |\n");
        out.push_str("|---|---:|---|\n");
        for provider in &evidence.provider_evidence {
            out.push_str(&format!(
                "| {} | {} | {} |\n",
                md_cell(&provider.symbol),
                provider
                    .request_count
                    .map(|value| value.to_string())
                    .unwrap_or_else(|| "—".to_string()),
                md_cell(provider.retrieved_at.as_deref().unwrap_or("—"))
            ));
        }
        out.push('\n');
    }

    out.push_str("### Research evidence\n\n");
    if evidence.research_evidence.is_empty() {
        out.push_str("No research evidence rows.\n\n");
    } else {
        out.push_str("| Symbol | Result identity | Data selection time | Evidence known at |\n");
        out.push_str("|---|---|---|---|\n");
        for research in &evidence.research_evidence {
            out.push_str(&format!(
                "| {} | {} | {} | {} |\n",
                md_cell(&research.symbol),
                md_cell(research.result_identity.as_deref().unwrap_or("—")),
                md_cell(research.data_selection_time.as_deref().unwrap_or("—")),
                md_cell(research.evidence_known_at.as_deref().unwrap_or("—"))
            ));
        }
        out.push('\n');
    }

    out.push_str("## Unavailable capabilities\n\n");
    let explicit = session.unavailable_capabilities();
    for capability in &explicit {
        out.push_str(&format!(
            "- **{}** — `{}`. {} ({})\n",
            capability.capability, capability.status, capability.reason, capability.governing
        ));
    }
    for capability in session.deferred_capabilities() {
        if explicit
            .iter()
            .any(|explicit| explicit.capability == capability.capability)
        {
            continue;
        }
        out.push_str(&format!(
            "- **{}** — `{}`. {} ({})\n",
            capability.capability, capability.status, capability.reason, capability.governing
        ));
    }
    out.push('\n');

    out.push_str("## Boundary\n\n");
    for line in BOUNDARY {
        out.push_str(&format!("- {line}\n"));
    }
    out
}

pub fn csv_export(session: &SessionView) -> CsvBundle {
    CsvBundle {
        candidates: candidates_csv(session),
        gates: gates_csv(session),
        progress: progress_csv(session),
        evidence: evidence_csv(session),
        availability: availability_csv(session),
    }
}

fn candidates_csv(session: &SessionView) -> String {
    let mut out = String::new();
    out.push_str("symbol,isin,exchange,universe_tier,decision,setup_event,setup_direction,event_session,age_completed_sessions,current_price_inr,broken_high_inr,supporting_stop_inr,risk_per_share_inr,rvol,industry,sector_participation_rate,outcome\n");
    let candidates = session
        .scan
        .available()
        .map(|scan| scan.candidates.as_slice())
        .unwrap_or(&[]);
    for candidate in candidates {
        let summary = &candidate.summary;
        push_csv_row(
            &mut out,
            &[
                candidate.symbol.clone(),
                opt(&candidate.isin),
                opt(&candidate.exchange),
                opt(&candidate.universe_tier),
                opt(&candidate.decision),
                opt(&summary.setup_event),
                opt(&summary.setup_direction),
                opt(&summary.event_session),
                opt_u64(summary.age_completed_sessions),
                opt(&summary.current_price_inr),
                opt(&summary.broken_high_inr),
                opt(&summary.supporting_stop_inr),
                opt(&summary.risk_per_share_inr),
                opt(&summary.rvol),
                opt(&summary.industry),
                opt(&summary.sector_participation_rate),
                candidate_outcome(candidate).to_string(),
            ],
        );
    }
    out
}

fn gates_csv(session: &SessionView) -> String {
    let mut out = String::new();
    out.push_str("symbol,gate_id,status,status_raw,observed,requirement,reason\n");
    let candidates = session
        .scan
        .available()
        .map(|scan| scan.candidates.as_slice())
        .unwrap_or(&[]);
    for candidate in candidates {
        for gate in &candidate.gates {
            push_csv_row(
                &mut out,
                &[
                    candidate.symbol.clone(),
                    gate.id.clone(),
                    gate.status.short_label().to_string(),
                    gate.status_raw.clone().unwrap_or_default(),
                    gate.observed_display.clone(),
                    gate.requirement.clone(),
                    gate.reason.clone().unwrap_or_default(),
                ],
            );
        }
    }
    out
}

fn progress_csv(session: &SessionView) -> String {
    let mut out = String::new();
    out.push_str("symbol,latest_close,broken_high,vs_level_percent,display_stop,stop_atr,retest_state,age_sessions,nearest_resistance,resistance_atr\n");
    for row in session.progress_rows() {
        push_csv_row(
            &mut out,
            &[
                row.symbol,
                csv_artifact_value(&row.latest_close),
                csv_artifact_value(&row.broken_high),
                csv_artifact_value(&row.vs_level_percent),
                csv_artifact_value(&row.display_stop),
                csv_artifact_value(&row.stop_atr),
                csv_artifact_value(&row.retest_state),
                row.age_sessions
                    .map(|value| value.to_string())
                    .unwrap_or_else(|| "— (not in artifact)".to_string()),
                csv_artifact_value(&row.nearest_resistance),
                csv_artifact_value(&row.resistance_atr),
            ],
        );
    }
    out
}

fn evidence_csv(session: &SessionView) -> String {
    let mut out = String::new();
    out.push_str("kind,file,bytes,raw_file_sha256,schema\n");
    for artifact in &session.artifacts {
        push_csv_row(
            &mut out,
            &[
                artifact.kind.clone(),
                artifact.file.clone(),
                artifact.bytes.to_string(),
                artifact.sha256.clone(),
                artifact.schema.clone().unwrap_or_default(),
            ],
        );
    }
    out
}

fn availability_csv(session: &SessionView) -> String {
    let mut out = String::new();
    out.push_str("kind,status,detail\n");
    for (kind, status, detail) in [
        (
            "scan",
            session.scan.status().as_str().to_string(),
            availability_detail(&session.scan),
        ),
        (
            "analysis",
            session.analysis.status().as_str().to_string(),
            availability_detail(&session.analysis),
        ),
        (
            "research",
            session.research.status().as_str().to_string(),
            availability_detail(&session.research),
        ),
        (
            "breadth",
            session.breadth.status().as_str().to_string(),
            availability_detail(&session.breadth),
        ),
        (
            "lifecycle",
            session.lifecycle.status().as_str().to_string(),
            availability_detail(&session.lifecycle),
        ),
        (
            "benchmark",
            session.benchmark.status().as_str().to_string(),
            availability_detail(&session.benchmark),
        ),
        (
            "report",
            session.report.status().as_str().to_string(),
            availability_detail(&session.report),
        ),
    ] {
        push_csv_row(&mut out, &[kind.to_string(), status, detail]);
    }
    out
}

fn csv_artifact_value(value: &Option<String>) -> String {
    value
        .clone()
        .unwrap_or_else(|| "— (not in artifact)".to_string())
}

pub fn ensure_export_directory(directory: &Path) -> Result<PathBuf, ExportError> {
    if fs::symlink_metadata(directory).is_err() {
        fs::create_dir_all(directory).map_err(|source| ExportError::Io {
            path: directory.display().to_string(),
            source,
        })?;
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            fs::set_permissions(directory, fs::Permissions::from_mode(0o700)).map_err(
                |source| ExportError::Io {
                    path: directory.display().to_string(),
                    source,
                },
            )?;
        }
    }
    validate_export_directory(directory)
}

fn validate_export_directory(directory: &Path) -> Result<PathBuf, ExportError> {
    let directory = fs::canonicalize(directory)
        .map_err(|_| ExportError::NotDirectory(directory.display().to_string()))?;
    let metadata = fs::metadata(&directory)
        .map_err(|_| ExportError::NotDirectory(directory.display().to_string()))?;
    if !metadata.is_dir() {
        return Err(ExportError::NotDirectory(directory.display().to_string()));
    }
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        use std::os::unix::fs::PermissionsExt;
        let owner = metadata.uid();
        let effective = unsafe { libc::geteuid() };
        if owner != effective {
            return Err(ExportError::InsecurePath(format!(
                "{} is owned by uid {owner}, not the current effective uid {effective}",
                directory.display()
            )));
        }
        let mode = metadata.permissions().mode() & 0o777;
        if mode & 0o077 != 0 {
            return Err(ExportError::InsecurePath(format!(
                "{} has mode {mode:03o}; the export directory must be owner-only",
                directory.display()
            )));
        }
    }
    Ok(directory)
}

pub fn write_export(
    session: &SessionView,
    format: ExportFormat,
    directory: &Path,
    generated_at: &str,
    options: &ExportOptions,
) -> Result<Vec<PathBuf>, ExportError> {
    let directory = validate_export_directory(directory)?;

    if !session.storage_root_permissions_ok && directory.starts_with(&session.storage_root) {
        return Err(ExportError::InsecureStorageRoot);
    }

    match format {
        ExportFormat::Json => {
            let path = directory.join(format!("swing-research-{}.json", session.session));
            let text = json_export(session, generated_at)?;
            write_file(&path, text.as_bytes(), options.overwrite)?;
            Ok(vec![path])
        }
        ExportFormat::Markdown => {
            let path = directory.join(format!("swing-research-{}.md", session.session));
            let text = markdown_export(session);
            write_file(&path, text.as_bytes(), options.overwrite)?;
            Ok(vec![path])
        }
        ExportFormat::Csv => {
            let bundle = csv_export(session);
            let path = directory.join(format!("swing-research-{}-csv", session.session));
            match fs::symlink_metadata(&path) {
                Ok(metadata) if metadata.file_type().is_symlink() => {
                    return Err(ExportError::InsecurePath(format!(
                        "{} is a symbolic link",
                        path.display()
                    )));
                }
                Ok(metadata) if !metadata.is_dir() => {
                    return Err(ExportError::InsecurePath(format!(
                        "{} is not a directory",
                        path.display()
                    )));
                }
                Ok(_) if !options.overwrite => {
                    return Err(ExportError::Exists(path.display().to_string()));
                }
                Ok(_) => {}
                Err(source) if source.kind() == std::io::ErrorKind::NotFound => {
                    fs::create_dir_all(&path).map_err(|source| ExportError::Io {
                        path: path.display().to_string(),
                        source,
                    })?;
                }
                Err(source) => {
                    return Err(ExportError::Io {
                        path: path.display().to_string(),
                        source,
                    });
                }
            }
            #[cfg(unix)]
            {
                use std::os::unix::fs::PermissionsExt;
                fs::set_permissions(&path, fs::Permissions::from_mode(0o700)).map_err(
                    |source| ExportError::Io {
                        path: path.display().to_string(),
                        source,
                    },
                )?;
            }
            let canonical_bundle = fs::canonicalize(&path).map_err(|source| ExportError::Io {
                path: path.display().to_string(),
                source,
            })?;
            if !canonical_bundle.starts_with(&directory) {
                return Err(ExportError::InsecurePath(format!(
                    "{} resolves outside the export directory",
                    path.display()
                )));
            }
            let mut paths = Vec::new();
            for (name, text) in [
                ("candidates.csv", bundle.candidates),
                ("gates.csv", bundle.gates),
                ("progress.csv", bundle.progress),
                ("evidence.csv", bundle.evidence),
                ("availability.csv", bundle.availability),
            ] {
                let file = canonical_bundle.join(name);
                write_file(&file, text.as_bytes(), options.overwrite)?;
                paths.push(file);
            }
            Ok(paths)
        }
    }
}

fn write_file(path: &Path, bytes: &[u8], overwrite: bool) -> Result<(), ExportError> {
    if let Ok(metadata) = fs::symlink_metadata(path) {
        if metadata.file_type().is_symlink() {
            return Err(ExportError::InsecurePath(format!(
                "{} is a symbolic link",
                path.display()
            )));
        }
        if !metadata.is_file() {
            return Err(ExportError::InsecurePath(format!(
                "{} is not a regular file",
                path.display()
            )));
        }
        if !overwrite {
            return Err(ExportError::Exists(path.display().to_string()));
        }
    }

    let parent = path
        .parent()
        .ok_or_else(|| ExportError::NotDirectory(path.display().to_string()))?;
    let mut temporary = tempfile::Builder::new()
        .prefix(".swing-export-")
        .tempfile_in(parent)
        .map_err(|source| ExportError::Io {
            path: path.display().to_string(),
            source,
        })?;
    temporary
        .write_all(bytes)
        .map_err(|source| ExportError::Io {
            path: path.display().to_string(),
            source,
        })?;
    temporary
        .as_file()
        .sync_all()
        .map_err(|source| ExportError::Io {
            path: path.display().to_string(),
            source,
        })?;
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        fs::set_permissions(temporary.path(), fs::Permissions::from_mode(0o600)).map_err(
            |source| ExportError::Io {
                path: path.display().to_string(),
                source,
            },
        )?;
    }

    if overwrite {
        temporary.persist(path).map_err(|error| ExportError::Io {
            path: path.display().to_string(),
            source: error.error,
        })?;
    } else {
        temporary
            .persist_noclobber(path)
            .map_err(|error| match error.error.kind() {
                std::io::ErrorKind::AlreadyExists => {
                    ExportError::Exists(path.display().to_string())
                }
                _ => ExportError::Io {
                    path: path.display().to_string(),
                    source: error.error,
                },
            })?;
    }

    // The temporary inode already carries mode 0600. Renaming it into place
    // preserves that mode and never follows a symlink planted at the target.
    Ok(())
}

fn candidate_outcome(candidate: &CandidateView) -> &str {
    candidate.outcome()
}

fn soft_strength(tier: &crate::view::ResearchTierView, id: &str) -> String {
    tier.soft_gates
        .iter()
        .find(|gate| gate.id == id)
        .and_then(|gate| gate.strength.clone())
        .unwrap_or_else(|| "UNAVAILABLE".to_string())
}

fn availability_detail<T>(availability: &Availability<T>) -> String {
    match availability {
        Availability::Available(_) => String::new(),
        Availability::Missing {} => "not present".to_string(),
        Availability::MissingDependency { detail } => detail.clone(),
        Availability::UnsupportedSchema { observed, expected } => format!(
            "unsupported schema {:?}; expected {}",
            observed,
            expected.join(", ")
        ),
        Availability::Corrupt { detail } => detail.clone(),
        Availability::IdentityMismatch {
            field,
            expected,
            observed,
        } => format!("identity mismatch on {field}: {observed} != {expected}"),
        Availability::Oversized { bytes, limit } => {
            format!("{bytes} bytes exceeds the {limit} byte limit")
        }
        Availability::InsecurePath { detail } => detail.clone(),
        Availability::NotImplemented {
            capability,
            governing,
        } => format!("{capability} is not implemented ({governing})"),
        Availability::Deferred { capability, reason } => {
            format!("{capability} is deferred ({reason})")
        }
    }
}

fn availability_text<T>(availability: &Availability<T>) -> String {
    match availability {
        Availability::Available(_) => "available".to_string(),
        Availability::Missing {} => "missing".to_string(),
        Availability::MissingDependency { detail } => detail.clone(),
        Availability::UnsupportedSchema { observed, expected } => format!(
            "unsupported schema {:?}; expected {}",
            observed,
            expected.join(", ")
        ),
        Availability::Corrupt { detail } => detail.clone(),
        Availability::IdentityMismatch {
            field,
            expected,
            observed,
        } => format!("identity mismatch on {field}: {observed} != {expected}"),
        Availability::Oversized { bytes, limit } => {
            format!("{bytes} bytes exceeds the {limit} byte limit")
        }
        Availability::InsecurePath { detail } => detail.clone(),
        Availability::NotImplemented {
            capability,
            governing,
        } => format!("{capability} is not implemented ({governing})"),
        Availability::Deferred { capability, reason } => {
            format!("{capability} is deferred ({reason})")
        }
    }
}

fn opt(value: &Option<String>) -> String {
    value.clone().unwrap_or_default()
}

fn opt_u64(value: Option<u64>) -> String {
    value.map(|value| value.to_string()).unwrap_or_default()
}

fn push_csv_row(out: &mut String, cells: &[String]) {
    for (index, cell) in cells.iter().enumerate() {
        if index > 0 {
            out.push(',');
        }
        out.push_str(&csv_cell(cell));
    }
    out.push('\n');
}

fn csv_cell(value: &str) -> String {
    if value.contains([',', '"', '\n', '\r']) {
        format!("\"{}\"", value.replace('"', "\"\""))
    } else {
        value.to_string()
    }
}

fn md_cell(value: &str) -> String {
    value.replace('|', "\\|").replace(['\n', '\r'], " ")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn availability_details_cover_every_failure_state() {
        assert_eq!(availability_detail(&Availability::<()>::present(())), "");
        assert_eq!(
            availability_detail(&Availability::<()>::missing()),
            "not present"
        );
        assert_eq!(
            availability_detail(&Availability::<()>::missing_dependency("dep")),
            "dep"
        );
        assert!(
            availability_detail(&Availability::<()>::unsupported(
                Some("v2".to_string()),
                vec!["v1".to_string()]
            ))
            .contains("v2")
        );
        assert_eq!(
            availability_detail(&Availability::<()>::corrupt("bad")),
            "bad"
        );
        assert!(
            availability_detail(&Availability::<()>::identity_mismatch("field", "a", "b"))
                .contains("field")
        );
        assert!(availability_detail(&Availability::<()>::oversized(20, 10)).contains("20"));
        assert_eq!(
            availability_detail(&Availability::<()>::insecure("link")),
            "link"
        );
        assert!(
            availability_detail(&Availability::<()>::not_implemented(
                "fundamentals",
                "issue"
            ))
            .contains("fundamentals")
        );
        assert!(
            availability_detail(&Availability::<()>::deferred("news", "wait")).contains("news")
        );

        assert_eq!(
            availability_text(&Availability::<()>::present(())),
            "available"
        );
        assert!(availability_text(&Availability::<()>::missing()).contains("missing"));
    }

    #[test]
    fn ensure_export_directory_creates_an_owner_only_directory() {
        let parent = tempfile::tempdir().expect("parent");
        let target = parent.path().join("nested").join("exports");
        let created = ensure_export_directory(&target).expect("ensure");
        assert!(created.is_dir());
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            let mode = std::fs::metadata(&created)
                .expect("metadata")
                .permissions()
                .mode()
                & 0o777;
            assert_eq!(mode, 0o700);
        }
    }

    #[test]
    fn ensure_export_directory_rejects_a_loose_directory() {
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            let directory = tempfile::tempdir().expect("dir");
            std::fs::set_permissions(directory.path(), std::fs::Permissions::from_mode(0o755))
                .expect("mode");
            let error = ensure_export_directory(directory.path()).expect_err("must reject");
            assert!(matches!(error, ExportError::InsecurePath(_)));
        }
    }
}
