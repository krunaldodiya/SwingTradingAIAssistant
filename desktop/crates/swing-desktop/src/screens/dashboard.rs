use super::{
    artifact_or_missing, artifact_or_missing_num, availability_detail, availability_status, joined,
    opt, opt_num, soft_strength, visible_deferred_capabilities,
};
use crate::app::AppState;
use crate::components::{self, Tone};
use crate::theme::*;
use gpui_kit::TestSupportExt as _;
use gpui_kit::prelude::*;
use gpui_kit::{AnyElement, FontWeight, div, px};
use swing_core::{GateRow, SessionView};

pub fn render(state: &AppState, cx: &mut Context<AppState>) -> impl IntoElement + use<> {
    let Some(session) = state.session.as_ref() else {
        return div().w_full().child(components::section(
            "Dashboard",
            components::note(
                "No session is loaded. Use Refresh or set SWING_DESKTOP_STORAGE_ROOT.",
            ),
        ));
    };

    let mut root = div().flex().flex_col().gap_4().w_full();
    root = root.child(header(state, session, cx));

    match session.scan.available() {
        Some(scan) => {
            root = root.child(summary(session, scan));
        }
        None => {
            root = root.child(components::availability_notice("Scan", &session.scan));
        }
    }

    root = root.child(candidates(session, cx));
    root = root.child(gate_matrix(session));
    root = root.child(watchlist(session));
    root = root.child(progress(session));
    root = root.child(breadth(session));
    root = root.child(quality(session));
    root = root.child(capability_gaps(session));
    root
}

fn header(
    state: &AppState,
    session: &SessionView,
    cx: &mut Context<AppState>,
) -> impl IntoElement + use<> {
    let subtitle = match session.scan.available() {
        Some(scan) => format!(
            "Completed session {} · {} candidates · {} members evaluated",
            session.session, scan.candidate_count, scan.evaluated_count
        ),
        None => format!("Session {}", session.session),
    };
    let _ = state;
    div()
        .flex()
        .flex_row()
        .items_start()
        .justify_between()
        .gap_4()
        .pr(px(16.))
        .w_full()
        .child(
            div()
                .flex()
                .flex_col()
                .gap_1()
                .child(
                    div()
                        .text_xl()
                        .font_weight(FontWeight::BOLD)
                        .text_color(text())
                        .child("Research dashboard"),
                )
                .child(div().text_sm().text_color(muted()).child(subtitle)),
        )
        .child(
            div()
                .id("dashboard-report")
                .test_support()
                .px_3()
                .py_2()
                .rounded_md()
                .bg(surface_alt())
                .border_1()
                .border_color(border())
                .cursor_pointer()
                .hover(|style| style.bg(hover()))
                .child(div().text_xs().text_color(text()).child("Published report"))
                .on_click(cx.listener(|this, _, _, cx| this.show_report(cx))),
        )
}

pub(crate) fn summary(session: &SessionView, scan: &swing_core::ScanView) -> impl IntoElement {
    let benchmark = session
        .benchmark
        .available()
        .and_then(|benchmark| benchmark.state.clone())
        .unwrap_or_else(|| "UNAVAILABLE".to_string());
    let watch = session.analysis.available().map(|analysis| {
        analysis
            .members
            .iter()
            .filter(|member| {
                member.tier.as_ref().is_some_and(|tier| {
                    tier.tier == "RESEARCH_QUALIFIED" || tier.tier == "RESEARCH_WATCH"
                })
            })
            .count()
            .to_string()
    });
    let watch_sub = match watch {
        Some(count) => format!("{count} research-watch"),
        None => "analysis unavailable".to_string(),
    };

    let row = div()
        .flex()
        .flex_row()
        .flex_wrap()
        .gap_3()
        .w_full()
        .child(components::metric_card(
            "TOTAL SCANNED",
            scan.total_stocks.to_string(),
            &format!(
                "evaluated {} · eligible {} · ineligible {} · unknown {}",
                scan.evaluated_count,
                scan.eligible_count,
                scan.ineligible_count,
                scan.unknown_count
            ),
        ))
        .child(components::metric_card(
            "CANDIDATES",
            scan.candidate_count.to_string(),
            &watch_sub,
        ))
        .child(components::metric_card(
            "REGIME",
            scan.market_regime
                .regime
                .clone()
                .unwrap_or_else(|| "—".to_string()),
            &format!(
                "cohort breadth · uptrend {} · downtrend {}",
                opt(&scan.market_regime.uptrend_percent),
                opt(&scan.market_regime.downtrend_percent)
            ),
        ))
        .child(components::metric_card(
            "BENCHMARK",
            benchmark,
            &format!(
                "scanned-member median return {}",
                opt(&scan.benchmark_median_return_20d)
            ),
        ));
    let mut column = div().flex().flex_col().gap_2().w_full().child(row);
    if let Some(caveat) = session
        .benchmark
        .available()
        .and_then(|benchmark| benchmark.caveat.as_deref())
    {
        column = column.child(components::note(&format!("Benchmark caveat: {caveat}")));
    }
    column
}

pub(crate) fn candidates(session: &SessionView, cx: &mut Context<AppState>) -> AnyElement {
    let Some(scan) = session.scan.available() else {
        return components::availability_notice("Candidates", &session.scan).into_any_element();
    };
    let mut body = div().flex().flex_col().gap_2().w_full();
    body = body.child(components::table_header(vec![
        ("Symbol", 110.),
        ("Universe tier", 170.),
        ("Event", 70.),
        ("Age", 55.),
        ("Price", 95.),
        ("Stop", 95.),
        ("Risk/share", 95.),
        ("Outcome", 170.),
    ]));

    if scan.candidates.is_empty() {
        body = body.child(components::note("No candidates in this scan."));
    }

    for candidate in &scan.candidates {
        let outcome = candidate.outcome().to_string();
        let tone = tone_for_outcome(&outcome);
        let symbol = candidate.symbol.clone();

        body = body.child(
            div()
                .id(format!("candidate-{}", candidate.symbol))
                .test_support()
                .cursor_pointer()
                .hover(|style| style.bg(hover()))
                .on_click(cx.listener(move |this, _, _, cx| this.select_stock(symbol.clone(), cx)))
                .child(components::row(vec![
                    components::cell(110., candidate.symbol.clone()).into_any_element(),
                    components::cell(170., opt(&candidate.universe_tier)).into_any_element(),
                    components::cell(
                        70.,
                        candidate.summary.setup_event.clone().unwrap_or_default(),
                    )
                    .into_any_element(),
                    components::cell(55., opt_num(candidate.summary.age_completed_sessions))
                        .into_any_element(),
                    components::cell(95., opt(&candidate.summary.current_price_inr))
                        .into_any_element(),
                    components::cell(95., opt(&candidate.summary.supporting_stop_inr))
                        .into_any_element(),
                    components::cell(95., opt(&candidate.summary.risk_per_share_inr))
                        .into_any_element(),
                    div()
                        .w(px(170.))
                        .flex_shrink_0()
                        .px_2()
                        .py_2()
                        .child(components::badge(outcome, tone))
                        .into_any_element(),
                ])),
        );
    }

    components::section("Candidates", body).into_any_element()
}

fn gate_matrix(session: &SessionView) -> AnyElement {
    let Some(scan) = session.scan.available() else {
        return components::availability_notice("Strict policy gates", &session.scan)
            .into_any_element();
    };
    let mut body = div().flex().flex_col().gap_2().w_full();
    let mut headers = vec![("Symbol", 110.)];
    for label in [
        "ATR", "VOL", "CANDLE", "RETEST", "WEEKLY", "DEMAND", "EXT", "RISK",
    ] {
        headers.push((label, 78.));
    }
    headers.push(("Outcome", 170.));
    body = body.child(components::table_header(headers));

    for candidate in &scan.candidates {
        let mut cells = vec![components::cell(110., candidate.symbol.clone()).into_any_element()];
        for gate in candidate.gates.iter().take(8) {
            cells.push(components::status_cell(78., gate.status));
        }
        let outcome = candidate.outcome().to_string();
        cells.push(
            div()
                .w(px(170.))
                .flex_shrink_0()
                .px_2()
                .py_2()
                .child(components::badge(
                    outcome.clone(),
                    tone_for_outcome(&outcome),
                ))
                .into_any_element(),
        );
        body = body.child(components::row(cells));
    }

    body = body.child(components::note(
        "PASS/FAIL/PEND/UNAV are copied from swing-analysis-policy@v1. No gate is re-evaluated here.",
    ));

    components::section("Strict policy gates", body).into_any_element()
}

fn watchlist(session: &SessionView) -> impl IntoElement {
    let Some(analysis) = session.analysis.available() else {
        return components::availability_notice("Research watchlist", &session.analysis)
            .into_any_element();
    };
    let members: Vec<_> = analysis
        .members
        .iter()
        .filter(|member| {
            member.tier.as_ref().is_some_and(|tier| {
                tier.tier == "RESEARCH_QUALIFIED" || tier.tier == "RESEARCH_WATCH"
            })
        })
        .collect();

    let mut body = div().flex().flex_col().gap_2().w_full();
    body = body.child(components::table_header(vec![
        ("Symbol", 110.),
        ("Tier", 160.),
        ("Volume", 90.),
        ("Weekly", 90.),
        ("Candle", 90.),
        ("Risk ATR", 90.),
        ("Flags", 320.),
    ]));
    if members.is_empty() {
        body = body.child(components::note("No research-watch members."));
    }
    for member in members {
        let tier = member.tier.as_ref().expect("filtered");
        body = body.child(components::row(vec![
            components::cell(110., member.symbol.clone()).into_any_element(),
            components::cell(160., tier.tier.clone()).into_any_element(),
            components::cell(90., soft_strength(tier, "VOLUME_EXPANSION")).into_any_element(),
            components::cell(90., soft_strength(tier, "WEEKLY_TREND_UP")).into_any_element(),
            components::cell(90., soft_strength(tier, "CANDLE_BODY_QUALITY")).into_any_element(),
            components::cell(
                90.,
                tier.hard_gates
                    .iter()
                    .find(|gate| gate.id == "RISK_WITHIN_3_5_ATR")
                    .map(|gate| gate.observed_display.clone())
                    .unwrap_or_else(|| "—".to_string()),
            )
            .into_any_element(),
            components::cell(320., joined(&tier.flags)).into_any_element(),
        ]));
    }
    body = body.child(components::note(
        "Provisional watch tier only; not a strict finalist or a recommendation.",
    ));
    components::section("Research watchlist", body).into_any_element()
}

fn progress(session: &SessionView) -> AnyElement {
    if !session.scan.is_available() {
        return components::availability_notice("Artifact-observed progress", &session.scan)
            .into_any_element();
    }
    if !session.analysis.is_available() {
        return components::availability_notice("Artifact-observed progress", &session.analysis)
            .into_any_element();
    }
    let rows = session.progress_rows();
    let mut body = div().flex().flex_col().gap_2().w_full();
    body = body.child(components::table_header(vec![
        ("Symbol", 110.),
        ("Last", 95.),
        ("Vs level", 95.),
        ("Stop", 95.),
        ("Stop ATR", 95.),
        ("Retest", 130.),
        ("Age", 55.),
        ("Res ATR", 90.),
    ]));
    if rows.is_empty() {
        body = body.child(components::note("No artifact-observed progress rows."));
    }
    for row in &rows {
        body = body.child(components::row(vec![
            components::cell(110., row.symbol.clone()).into_any_element(),
            components::cell(95., artifact_or_missing(&row.latest_close)).into_any_element(),
            components::cell(95., artifact_or_missing(&row.vs_level_percent)).into_any_element(),
            components::cell(95., artifact_or_missing(&row.display_stop)).into_any_element(),
            components::cell(95., artifact_or_missing(&row.stop_atr)).into_any_element(),
            components::cell(95., artifact_or_missing(&row.retest_state)).into_any_element(),
            components::cell(55., artifact_or_missing_num(row.age_sessions)).into_any_element(),
            components::cell(90., artifact_or_missing(&row.resistance_atr)).into_any_element(),
        ]));
    }
    body = body.child(components::note(
        "Progress is copied from retained analysis; it is not P&L or a performance claim.",
    ));
    components::section("Artifact-observed progress", body).into_any_element()
}

fn breadth(session: &SessionView) -> impl IntoElement {
    let Some(breadth) = session.breadth.available() else {
        return components::availability_notice("Market breadth", &session.breadth)
            .into_any_element();
    };
    let mut body = div().flex().flex_col().gap_2().w_full();
    body = body.child(components::kv(
        "Trend",
        breadth.trend.clone().unwrap_or_else(|| "—".to_string()),
    ));
    body = body.child(components::kv(
        "Confluence",
        breadth
            .confluence
            .clone()
            .unwrap_or_else(|| "—".to_string()),
    ));
    body = body.child(components::kv(
        "Sessions observed",
        opt_num(breadth.sessions_observed),
    ));
    body = body.child(components::kv(
        "Unavailable evidence records",
        opt_num(breadth.unavailable_evidence_records),
    ));
    body = body.child(components::kv(
        "Window",
        format!(
            "{} → {}",
            opt(&breadth.window_first),
            opt(&breadth.window_last)
        ),
    ));
    if let Some(caveat) = &breadth.caveat {
        body = body.child(components::note(caveat));
    }

    body = body.child(components::table_header(vec![
        ("Session", 110.),
        ("Regime", 170.),
        ("Uptrend", 90.),
        ("Downtrend", 90.),
        ("Candidates", 90.),
        ("Eligible", 80.),
        ("Unknown", 80.),
    ]));
    for row in &breadth.sessions {
        body = body.child(components::row(vec![
            components::cell(110., row.session.clone()).into_any_element(),
            components::cell(170., opt(&row.regime)).into_any_element(),
            components::cell(90., opt(&row.uptrend_percent)).into_any_element(),
            components::cell(90., opt(&row.downtrend_percent)).into_any_element(),
            components::cell(90., opt_num(row.candidates)).into_any_element(),
            components::cell(80., opt_num(row.eligible)).into_any_element(),
            components::cell(80., opt_num(row.unknown)).into_any_element(),
        ]));
    }
    components::section("Market breadth", body).into_any_element()
}

fn quality(session: &SessionView) -> impl IntoElement {
    let mut body = div().flex().flex_col().gap_2().w_full();
    body = body.child(components::kv(
        "Artifact receipts",
        format!("{} of 7", session.artifacts.len()),
    ));
    body = body.child(components::table_header(vec![
        ("Artifact", 120.),
        ("Status", 170.),
        ("Detail", 620.),
    ]));
    for (kind, status, detail) in [
        (
            "scan",
            availability_status(&session.scan),
            availability_detail(&session.scan),
        ),
        (
            "analysis",
            availability_status(&session.analysis),
            availability_detail(&session.analysis),
        ),
        (
            "research",
            availability_status(&session.research),
            availability_detail(&session.research),
        ),
        (
            "breadth",
            availability_status(&session.breadth),
            availability_detail(&session.breadth),
        ),
        (
            "lifecycle",
            availability_status(&session.lifecycle),
            availability_detail(&session.lifecycle),
        ),
        (
            "benchmark",
            availability_status(&session.benchmark),
            availability_detail(&session.benchmark),
        ),
        (
            "report",
            availability_status(&session.report),
            availability_detail(&session.report),
        ),
    ] {
        body = body.child(components::row(vec![
            components::cell(120., kind).into_any_element(),
            components::cell(170., status).into_any_element(),
            components::cell(620., detail).into_any_element(),
        ]));
    }
    body = body.child(components::table_header(vec![
        ("Kind", 110.),
        ("File", 250.),
        ("Bytes", 90.),
        ("Schema", 260.),
    ]));
    for artifact in &session.artifacts {
        body = body.child(components::row(vec![
            components::cell(110., artifact.kind.clone()).into_any_element(),
            components::cell(250., artifact.file.clone()).into_any_element(),
            components::cell(90., artifact.bytes.to_string()).into_any_element(),
            components::cell(
                260.,
                artifact.schema.clone().unwrap_or_else(|| "—".to_string()),
            )
            .into_any_element(),
        ]));
    }
    for warning in &session.warnings {
        body = body.child(components::note(&format!("WARNING: {warning}")));
    }
    components::section("Data quality and warnings", body)
}

fn capability_gaps(session: &SessionView) -> impl IntoElement {
    let mut body = div().flex().flex_col().gap_3().w_full();
    body = body.child(components::note(
        "These capabilities are requested product direction but are not computed by the current engine. No value is invented or shown as neutral.",
    ));
    for capability in session.unavailable_capabilities() {
        body = body.child(components::capability_row(
            &capability.capability,
            &capability.status,
            &capability.reason,
            &capability.governing,
        ));
    }
    for capability in visible_deferred_capabilities(session) {
        body = body.child(components::capability_row(
            &capability.capability,
            &capability.status,
            &capability.reason,
            &capability.governing,
        ));
    }
    components::section("Capability gaps", body)
}

pub fn tone_for_outcome(outcome: &str) -> Tone {
    if outcome.contains("QUALIFIED") && !outcome.contains("NOT") {
        Tone::Pass
    } else if outcome.contains("NOT_QUALIFIED") {
        Tone::Fail
    } else if outcome.contains("WATCH") {
        Tone::Pending
    } else {
        Tone::Unavailable
    }
}

pub fn gate_observed(gate: &GateRow) -> String {
    if gate.observed_display.is_empty() {
        "—".to_string()
    } else {
        gate.observed_display.clone()
    }
}

#[cfg(test)]
mod tests {
    use super::{gate_observed, tone_for_outcome};
    use crate::components::Tone;
    use swing_core::{GateRow, GateStatus};

    #[test]
    fn outcome_tones_do_not_make_not_qualified_look_positive() {
        assert_eq!(tone_for_outcome("NOT_QUALIFIED"), Tone::Fail);
        assert_eq!(tone_for_outcome("QUALIFIED"), Tone::Pass);
        assert_eq!(tone_for_outcome("RESEARCH_WATCH"), Tone::Pending);
        assert_eq!(tone_for_outcome("UNKNOWN"), Tone::Unavailable);
    }

    #[test]
    fn absent_gate_observation_is_a_dash() {
        let gate = GateRow {
            id: "ATR_AVAILABLE".to_string(),
            status: GateStatus::Unavailable,
            status_raw: None,
            observed: serde_json::Value::Null,
            observed_display: String::new(),
            requirement: String::new(),
            reason: None,
        };
        assert_eq!(gate_observed(&gate), "—");
    }
}
