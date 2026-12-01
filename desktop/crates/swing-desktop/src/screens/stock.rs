use super::dashboard::{gate_observed, tone_for_outcome};
use super::{
    artifact_or_missing, artifact_or_missing_num, joined, opt, opt_num,
    visible_deferred_capabilities,
};
use crate::app::AppState;
use crate::components;
use crate::theme::*;
use gpui_kit::TestSupportExt as _;
use gpui_kit::prelude::*;
use gpui_kit::{AnyElement, FontWeight, div, px};
use swing_core::{CandidateView, GateRow, LifecycleMemberView, SafetyRuleView, SessionView};

const GATE_COLUMNS: [f32; 5] = [180., 80., 220., 320., 180.];
const ANALYSIS_COLUMNS: [f32; 4] = [240., 240., 240., 240.];
const RESEARCH_CONTEXT_COLUMNS: [f32; 3] = [240., 140., 460.];

pub fn render(state: &AppState, symbol: &str, cx: &mut Context<AppState>) -> AnyElement {
    let Some(session) = state.session.as_ref() else {
        return components::section("Stock research", components::note("No session is loaded."))
            .into_any_element();
    };
    let Some(candidate) = session.candidate(symbol) else {
        return components::section(
            "Stock research",
            components::note(&format!("{symbol} is not a candidate in this session.")),
        )
        .into_any_element();
    };
    let member = candidate.analysis_member.as_ref();
    let outcome = candidate.outcome().to_string();
    let tier = candidate
        .analysis_member
        .as_ref()
        .and_then(|member| member.tier.as_ref())
        .map(|tier| tier.tier.clone())
        .unwrap_or_else(|| "UNAVAILABLE".to_string());

    let mut root = div().flex().flex_col().gap_4().w_full();
    root = root.child(header(candidate, &outcome, &tier, cx));
    root = root.child(identity(candidate, member));
    root = root.child(gate_matrix(candidate));
    root = root.child(gate_detail(candidate));
    root = root.child(tier_panel(candidate));
    root = root.child(progress_panel(session, symbol));
    root = root.child(analysis_panel(candidate));
    root = root.child(price_action_panel(session, candidate));
    root = root.child(sector_panel(candidate));
    root = root.child(event_panel(candidate));
    root = root.child(research_panel(session, candidate));
    root = root.child(decision_context_panel(candidate));
    root = root.child(safety_panel(candidate));
    root = root.child(capability_panel(session));
    root = root.child(evidence_panel(session, symbol));
    root = root.child(lifecycle_panel(session, symbol));
    root = root.child(guidance_panel(candidate));
    root.into_any_element()
}

fn header(
    candidate: &CandidateView,
    outcome: &str,
    tier: &str,
    cx: &mut Context<AppState>,
) -> impl IntoElement + use<> {
    div()
        .flex()
        .flex_row()
        .items_start()
        .justify_between()
        .gap_4()
        .w_full()
        .child(
            div()
                .flex()
                .flex_col()
                .gap_1()
                .child(
                    div()
                        .flex()
                        .flex_row()
                        .items_center()
                        .gap_3()
                        .child(
                            div()
                                .text_xl()
                                .font_weight(FontWeight::BOLD)
                                .text_color(text())
                                .child(candidate.symbol.clone()),
                        )
                        .child(components::badge(
                            outcome.to_string(),
                            tone_for_outcome(outcome),
                        ))
                        .child(components::badge(
                            tier.to_string(),
                            if tier == "RESEARCH_WATCH" {
                                components::Tone::Pending
                            } else if tier == "RESEARCH_QUALIFIED" {
                                components::Tone::Pass
                            } else {
                                components::Tone::Unavailable
                            },
                        )),
                )
                .child(div().text_sm().text_color(muted()).child(format!(
                    "{} · {} · {} · {}",
                    opt(&candidate.isin),
                    opt(&candidate.exchange),
                    opt(&candidate.universe_tier),
                    opt(&candidate.decision)
                ))),
        )
        .child(
            div()
                .id("stock-back")
                .test_support()
                .px_3()
                .py_2()
                .rounded_md()
                .bg(surface_alt())
                .border_1()
                .border_color(border())
                .cursor_pointer()
                .hover(|style| style.bg(hover()))
                .child(
                    div()
                        .text_xs()
                        .text_color(text())
                        .child("Back to dashboard"),
                )
                .on_click(cx.listener(|this, _, _, cx| this.show_dashboard(cx))),
        )
}

fn identity(
    candidate: &CandidateView,
    member: Option<&swing_core::AnalysisMemberView>,
) -> impl IntoElement {
    let mut body = div().flex().flex_col().gap_1().w_full();
    body = body.child(components::kv("Symbol", candidate.symbol.clone()));
    body = body.child(components::kv("ISIN", opt(&candidate.isin)));
    body = body.child(components::kv("Exchange", opt(&candidate.exchange)));
    body = body.child(components::kv(
        "Universe tier",
        opt(&candidate.universe_tier),
    ));
    body = body.child(components::kv("Industry", opt(&candidate.summary.industry)));
    body = body.child(components::kv("Decision", opt(&candidate.decision)));
    if let Some(member) = member {
        body = body.child(components::kv(
            "Analysis identity",
            opt(&member.analysis_identity),
        ));
        body = body.child(components::kv(
            "History",
            format!(
                "{} → {} ({} sessions)",
                opt(&member.history.first_session),
                opt(&member.history.last_session),
                opt_num(member.history.sessions)
            ),
        ));
        body = body.child(components::kv(
            "ATR20 / ATR%",
            format!("{} / {}", opt(&member.atr20), opt(&member.atr_percent)),
        ));
    }
    components::section("Identity and safety", body)
}

fn gate_matrix(candidate: &CandidateView) -> impl IntoElement {
    let mut headers = vec![("Symbol", 120.)];
    for label in [
        "ATR", "VOL", "CANDLE", "RETEST", "WEEKLY", "DEMAND", "EXT", "RISK",
    ] {
        headers.push((label, 78.));
    }
    let mut cells = vec![components::cell(120., candidate.symbol.clone()).into_any_element()];
    for gate in candidate.gates.iter().take(8) {
        cells.push(components::status_cell(78., gate.status));
    }
    let body = div()
        .flex()
        .flex_col()
        .gap_2()
        .w_full()
        .child(components::table_header(headers))
        .child(components::row(cells))
        .child(components::note(
            "The matrix is fixed at the eight swing-analysis-policy@v1 gates. A missing artifact gate is UNAV, never PASS.",
        ));
    components::section("Strict 8-gate matrix", body)
}

fn gate_detail(candidate: &CandidateView) -> impl IntoElement {
    let mut body = div().flex().flex_col().gap_2().w_full();
    body = body.child(components::table_header(vec![
        ("Gate", GATE_COLUMNS[0]),
        ("Status", GATE_COLUMNS[1]),
        ("Observed", GATE_COLUMNS[2]),
        ("Requirement", GATE_COLUMNS[3]),
        ("Reason", GATE_COLUMNS[4]),
    ]));
    for gate in &candidate.gates {
        body = body.child(gate_row(gate));
    }
    components::section("Gate detail", body)
}

fn gate_row(gate: &GateRow) -> impl IntoElement {
    components::row(vec![
        components::cell(GATE_COLUMNS[0], gate.id.clone()).into_any_element(),
        components::status_cell(GATE_COLUMNS[1], gate.status),
        components::cell(GATE_COLUMNS[2], gate_observed(gate)).into_any_element(),
        components::cell(GATE_COLUMNS[3], gate.requirement.clone()).into_any_element(),
        components::cell(
            GATE_COLUMNS[4],
            gate.reason.clone().unwrap_or_else(|| "—".to_string()),
        )
        .into_any_element(),
    ])
}

fn tier_panel(candidate: &CandidateView) -> impl IntoElement {
    let Some(member) = candidate.analysis_member.as_ref() else {
        return components::availability_notice(
            "Research tier",
            &swing_core::Availability::<()>::missing_dependency(
                "The analysis member is unavailable; the research tier cannot be shown.",
            ),
        )
        .into_any_element();
    };
    let Some(tier) = member.tier.as_ref() else {
        return components::availability_notice(
            "Research tier",
            &swing_core::Availability::<()>::missing_dependency(
                "The artifact does not carry a research-tier block.",
            ),
        )
        .into_any_element();
    };

    let mut body = div().flex().flex_col().gap_2().w_full();
    body = body.child(components::kv("Tier", tier.tier.clone()));
    body = body.child(components::kv("Mode", tier.mode.clone()));
    body = body.child(components::kv("Flags", joined(&tier.flags)));
    body = body.child(components::note(
        "Provisional research tier; not a strict finalist or a recommendation.",
    ));

    body = body.child(components::table_header(vec![
        ("Hard gate", 220.),
        ("Kind", 110.),
        ("Status", 90.),
        ("Observed", 220.),
        ("Requirement", 300.),
    ]));
    for gate in &tier.hard_gates {
        body = body.child(components::row(vec![
            components::cell(220., gate.id.clone()).into_any_element(),
            components::cell(110., gate.kind.clone().unwrap_or_else(|| "—".to_string()))
                .into_any_element(),
            components::status_cell(90., gate.status),
            components::cell(220., gate.observed_display.clone()).into_any_element(),
            components::cell(
                300.,
                gate.requirement.clone().unwrap_or_else(|| "—".to_string()),
            )
            .into_any_element(),
        ]));
    }

    body = body.child(components::table_header(vec![
        ("Soft gate", 220.),
        ("Strength", 110.),
        ("Observed", 220.),
        ("Requirement", 300.),
    ]));
    for gate in &tier.soft_gates {
        body = body.child(components::row(vec![
            components::cell(220., gate.id.clone()).into_any_element(),
            components::cell(
                110.,
                gate.strength.clone().unwrap_or_else(|| "—".to_string()),
            )
            .into_any_element(),
            components::cell(220., gate.observed_display.clone()).into_any_element(),
            components::cell(
                300.,
                gate.requirement.clone().unwrap_or_else(|| "—".to_string()),
            )
            .into_any_element(),
        ]));
    }
    if !tier.weak_soft_gates.is_empty() {
        body = body.child(components::kv(
            "Weak soft gates",
            joined(&tier.weak_soft_gates),
        ));
    }
    components::section("Research tier", body).into_any_element()
}

fn progress_panel(session: &SessionView, symbol: &str) -> AnyElement {
    if !session.scan.is_available() {
        return components::availability_notice("Artifact-observed progress", &session.scan)
            .into_any_element();
    }
    if !session.analysis.is_available() {
        return components::availability_notice("Artifact-observed progress", &session.analysis)
            .into_any_element();
    }
    let Some(candidate) = session.candidate(symbol) else {
        return components::note("Candidate is not present.").into_any_element();
    };
    if candidate.analysis_member.is_none() {
        return components::section(
            "Artifact-observed progress",
            components::note(
                "The analysis member was not joined to this candidate; no analysis progress is shown.",
            ),
        )
        .into_any_element();
    }
    let row = session
        .progress_rows()
        .into_iter()
        .find(|row| row.symbol.eq_ignore_ascii_case(symbol));
    let Some(row) = row else {
        return components::note("No artifact-observed progress row.").into_any_element();
    };
    let body = div()
        .flex()
        .flex_col()
        .gap_1()
        .w_full()
        .child(components::kv(
            "Latest close",
            artifact_or_missing(&row.latest_close),
        ))
        .child(components::kv(
            "Broken high",
            artifact_or_missing(&row.broken_high),
        ))
        .child(components::kv(
            "Vs level",
            artifact_or_missing(&row.vs_level_percent),
        ))
        .child(components::kv(
            "Display stop",
            artifact_or_missing(&row.display_stop),
        ))
        .child(components::kv(
            "Stop ATR",
            artifact_or_missing(&row.stop_atr),
        ))
        .child(components::kv(
            "Retest state",
            artifact_or_missing(&row.retest_state),
        ))
        .child(components::kv(
            "Age (sessions)",
            artifact_or_missing_num(row.age_sessions),
        ))
        .child(components::kv(
            "Nearest resistance",
            artifact_or_missing(&row.nearest_resistance),
        ))
        .child(components::kv(
            "Resistance ATR",
            artifact_or_missing(&row.resistance_atr),
        ))
        .child(components::note(
            "Copied from retained analysis; not P&L or a performance claim.",
        ));
    components::section("Artifact-observed progress", body).into_any_element()
}

fn analysis_panel(candidate: &CandidateView) -> impl IntoElement {
    let Some(member) = candidate.analysis_member.as_ref() else {
        return components::note("Analysis member unavailable.").into_any_element();
    };
    let mut volume = div().flex().flex_col().gap_1().w_full();
    volume = volume
        .child(components::kv(
            "Event volume",
            opt_num(member.volume.event_volume),
        ))
        .child(components::kv(
            "Prior 20-session average",
            opt(&member.volume.prior_average),
        ))
        .child(components::kv(
            "Prior 20-session median",
            opt(&member.volume.prior_median),
        ))
        .child(components::kv("RVOL", opt(&member.volume.ratio)));

    let mut weekly = div().flex().flex_col().gap_1().w_full();
    weekly = weekly
        .child(components::kv("Trend", opt(&member.weekly.trend)))
        .child(components::kv(
            "20-week average",
            opt(&member.weekly.twenty_week_average),
        ))
        .child(components::kv(
            "Last week close",
            opt(&member.weekly.last_week_close),
        ))
        .child(components::kv(
            "Above 20-week average",
            member
                .weekly
                .above_twenty_week_average
                .map(|value| value.to_string())
                .unwrap_or_else(|| "—".to_string()),
        ))
        .child(components::kv(
            "Weeks / sessions",
            format!(
                "{} / {}",
                opt_num(member.weekly.weeks),
                opt_num(member.weekly.sessions)
            ),
        ));

    let mut retest = div().flex().flex_col().gap_1().w_full();
    retest = retest
        .child(components::kv("State", opt(&member.retest.state)))
        .child(components::kv(
            "Sessions after event",
            opt_num(member.retest.sessions_after_event),
        ))
        .child(components::kv("Last close", opt(&member.retest.last_close)))
        .child(components::kv(
            "Low since event",
            opt(&member.retest.low_since_event),
        ));

    let mut zone = div().flex().flex_col().gap_1().w_full();
    zone = zone
        .child(components::kv("Low", opt(&member.demand_zone.low)))
        .child(components::kv("High", opt(&member.demand_zone.high)))
        .child(components::kv("Kind", opt(&member.demand_zone.kind)))
        .child(components::kv(
            "Origin session",
            opt(&member.demand_zone.origin_session),
        ))
        .child(components::kv(
            "Tested after event",
            member
                .demand_zone
                .tested_after_event
                .map(|value| value.to_string())
                .unwrap_or_else(|| "—".to_string()),
        ));

    let levels = &member.levels;
    let mut level_body = div().flex().flex_col().gap_1().w_full();
    level_body = level_body
        .child(components::kv("Broken high", opt(&levels.broken_high)))
        .child(components::kv("Display stop", opt(&levels.display_stop)))
        .child(components::kv(
            "Structural stop",
            format!(
                "{} ({})",
                opt(&levels.structural_stop),
                opt(&levels.structural_stop_source)
            ),
        ))
        .child(components::kv(
            "Risk per share",
            opt(&levels.risk_per_share),
        ))
        .child(components::kv("Risk ATR", opt(&levels.risk_atr)))
        .child(components::kv("Extension ATR", opt(&levels.extension_atr)))
        .child(components::kv(
            "Support distance ATR",
            opt(&levels.support_distance_atr),
        ))
        .child(components::kv(
            "Resistance distance ATR",
            opt(&levels.resistance_distance_atr),
        ))
        .child(components::kv(
            "Nearest support",
            level_text(levels.nearest_support.as_ref()),
        ))
        .child(components::kv(
            "Nearest resistance",
            level_text(levels.nearest_resistance.as_ref()),
        ));

    let mut clusters = div().flex().flex_col().gap_2().w_full();
    clusters = clusters.child(components::table_header(vec![
        ("Support kind", 150.),
        ("Price", 90.),
        ("Touches", 80.),
        ("Last session", 120.),
    ]));
    for point in &levels.support {
        clusters = clusters.child(components::row(vec![
            components::cell(150., opt(&point.kind)).into_any_element(),
            components::cell(90., opt(&point.price)).into_any_element(),
            components::cell(80., opt_num(point.touches)).into_any_element(),
            components::cell(120., opt(&point.last_session)).into_any_element(),
        ]));
    }
    clusters = clusters.child(components::table_header(vec![
        ("Resistance kind", 150.),
        ("Price", 90.),
        ("Touches", 80.),
        ("Last session", 120.),
    ]));
    for point in &levels.resistance {
        clusters = clusters.child(components::row(vec![
            components::cell(150., opt(&point.kind)).into_any_element(),
            components::cell(90., opt(&point.price)).into_any_element(),
            components::cell(80., opt_num(point.touches)).into_any_element(),
            components::cell(120., opt(&point.last_session)).into_any_element(),
        ]));
    }

    let body = div()
        .flex()
        .flex_col()
        .gap_4()
        .w_full()
        .child(components::table_header(vec![
            ("Volume", ANALYSIS_COLUMNS[0]),
            ("Weekly", ANALYSIS_COLUMNS[1]),
            ("Retest", ANALYSIS_COLUMNS[2]),
            ("Demand zone", ANALYSIS_COLUMNS[3]),
        ]))
        .child(components::row(vec![
            div()
                .w(px(ANALYSIS_COLUMNS[0]))
                .flex_shrink_0()
                .p_2()
                .child(volume)
                .into_any_element(),
            div()
                .w(px(ANALYSIS_COLUMNS[1]))
                .flex_shrink_0()
                .p_2()
                .child(weekly)
                .into_any_element(),
            div()
                .w(px(ANALYSIS_COLUMNS[2]))
                .flex_shrink_0()
                .p_2()
                .child(retest)
                .into_any_element(),
            div()
                .w(px(ANALYSIS_COLUMNS[3]))
                .flex_shrink_0()
                .p_2()
                .child(zone)
                .into_any_element(),
        ]))
        .child(components::section("Levels", level_body))
        .child(components::section(
            "Support and resistance clusters",
            clusters,
        ));
    components::section("Analysis detail", body).into_any_element()
}

fn level_text(point: Option<&swing_core::LevelPointView>) -> String {
    match point {
        Some(point) => format!(
            "{} ({}, {} touches, {})",
            opt(&point.price),
            opt(&point.kind),
            opt_num(point.touches),
            opt(&point.last_session)
        ),
        None => "—".to_string(),
    }
}

fn price_action_panel(session: &SessionView, candidate: &CandidateView) -> impl IntoElement {
    let summary = &candidate.summary;
    let mut body = div().flex().flex_col().gap_1().w_full();
    body = body
        .child(components::kv("Setup event", opt(&summary.setup_event)))
        .child(components::kv(
            "Setup direction",
            opt(&summary.setup_direction),
        ))
        .child(components::kv("Event session", opt(&summary.event_session)))
        .child(components::kv(
            "Candidate age",
            opt_num(summary.age_completed_sessions),
        ))
        .child(components::kv(
            "Breakout state",
            opt(&summary.breakout_state),
        ))
        .child(components::kv(
            "Breakout distance",
            opt(&summary.vs_level_percent),
        ))
        .child(components::kv(
            "Candle body",
            format!(
                "{} · {} · {}",
                opt(&summary.body_percent),
                opt(&summary.candle_direction),
                opt(&summary.candle_quality)
            ),
        ))
        .child(components::kv(
            "Relative strength",
            format!(
                "{} · excess {} · 20d {}",
                opt(&summary.relative_strength),
                opt(&summary.excess_return),
                opt(&summary.return_20d)
            ),
        ))
        .child(components::kv(
            "Invalidation",
            opt(&summary.invalidation_condition),
        ));

    if let Some(stage) = lifecycle_member(session, &candidate.symbol)
        .and_then(|member| member.stages.iter().find(|stage| stage.id == "STRUCTURE"))
    {
        body = body.child(components::kv(
            "Lifecycle structure",
            format!("{} · {}", opt(&stage.status), stage.observed_display),
        ));
    }
    body = body.child(components::note(
        "Price action and SMC facts follow the project's independently derived definitions. No external trading-repository logic is used.",
    ));
    components::section("Price action and SMC", body)
}

fn sector_panel(candidate: &CandidateView) -> impl IntoElement {
    let summary = &candidate.summary;
    let body = div()
        .flex()
        .flex_col()
        .gap_1()
        .w_full()
        .child(components::kv("Industry", opt(&summary.industry)))
        .child(components::kv(
            "Industry candidates",
            opt_num(summary.industry_candidate_count),
        ))
        .child(components::kv(
            "Industry total stocks",
            opt_num(summary.industry_total_stocks),
        ))
        .child(components::kv(
            "Participation rate",
            opt(&summary.sector_participation_rate),
        ))
        .child(components::kv(
            "Peer candidates",
            joined(&summary.peer_candidates),
        ))
        .child(components::note(
            "Industry participation in the scanned cohort, not a sector-rotation forecast.",
        ));
    components::section("Sector analysis", body)
}

fn event_panel(candidate: &CandidateView) -> impl IntoElement {
    let summary = &candidate.summary;
    let mut body = div().flex().flex_col().gap_2().w_full();
    body = body
        .child(components::kv("Setup event", opt(&summary.setup_event)))
        .child(components::kv("Event session", opt(&summary.event_session)))
        .child(components::kv(
            "Age in completed sessions",
            opt_num(summary.age_completed_sessions),
        ))
        .child(components::kv(
            "Breakout volume",
            opt_num(summary.breakout_volume),
        ))
        .child(components::kv("RVOL", opt(&summary.rvol)))
        .child(components::kv(
            "Volume expansion",
            summary
                .volume_expansion
                .map(|value| value.to_string())
                .unwrap_or_else(|| "—".to_string()),
        ))
        .child(components::note(
            "This is the structural setup event, not a news item. Admitted event notices are shown only when the artifact carries them; news sentiment is not implemented.",
        ));

    if !candidate.analytical_scope.is_empty() {
        body = body.child(components::table_header(vec![
            ("Analytical family", 300.),
            ("Disposition", 140.),
            ("Reason", 460.),
        ]));
        for row in &candidate.analytical_scope {
            body = body.child(components::row(vec![
                components::cell(300., row.family.clone()).into_any_element(),
                components::cell(140., row.disposition.clone()).into_any_element(),
                components::cell(460., row.reason.clone()).into_any_element(),
            ]));
        }
    }
    components::section("Event and analytical scope", body)
}

fn safety_panel(candidate: &CandidateView) -> impl IntoElement {
    let mut body = div().flex().flex_col().gap_2().w_full();
    if candidate.safety.rules.is_empty() {
        body = body.child(components::note(
            "No safety-eligibility ledger is present in this artifact.",
        ));
    } else {
        body = body.child(components::table_header(vec![
            ("Rule", 240.),
            ("Outcome", 80.),
            ("Reason code", 240.),
            ("Explanation", 400.),
        ]));
        for rule in &candidate.safety.rules {
            body = body.child(safety_row(rule));
        }
    }
    if !candidate.policy_decision.eligibility_rules.is_empty() {
        body = body.child(components::note("Decision-policy eligibility ledger"));
        body = body.child(components::table_header(vec![
            ("Rule", 240.),
            ("Outcome", 80.),
            ("Reason code", 240.),
            ("Explanation", 400.),
        ]));
        for rule in &candidate.policy_decision.eligibility_rules {
            body = body.child(safety_row(rule));
        }
    }
    components::section("Safety eligibility", body)
}

fn safety_row(rule: &SafetyRuleView) -> impl IntoElement {
    let outcome = rule.outcome.clone().unwrap_or_default();
    let tone = if outcome == "PASS" {
        components::Tone::Pass
    } else if outcome == "FAIL" {
        components::Tone::Fail
    } else {
        components::Tone::Unavailable
    };
    components::row(vec![
        components::cell(
            240.,
            rule.rule_id.clone().unwrap_or_else(|| "—".to_string()),
        )
        .into_any_element(),
        div()
            .w(px(80.))
            .flex_shrink_0()
            .px_2()
            .py_2()
            .child(components::badge(outcome, tone))
            .into_any_element(),
        components::cell(
            240.,
            rule.reason_code.clone().unwrap_or_else(|| "—".to_string()),
        )
        .into_any_element(),
        components::cell(
            400.,
            rule.explanation.clone().unwrap_or_else(|| "—".to_string()),
        )
        .into_any_element(),
    ])
}

fn capability_panel(session: &SessionView) -> impl IntoElement {
    let mut body = div().flex().flex_col().gap_3().w_full();
    body = body.child(components::note(
        "Requested research areas that the current engine does not compute. These panels never contain invented values.",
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
    body = body.child(components::section(
        "Planned fundamental questions (not values)",
        div()
            .flex()
            .flex_col()
            .gap_1()
            .child(components::note(
                "Recorded direction from #178; exact facts, sources, thresholds, and ranking rules are unapproved.",
            ))
            .child(components::note("• Revenue and earnings trends"))
            .child(components::note("• Profitability and operating cash flow"))
            .child(components::note(
                "• Leverage, interest coverage, and cash conversion",
            ))
            .child(components::note(
                "• Distress, audit concerns, and material promoter-pledging changes",
            ))
            .child(components::note(
                "• Newly reported results and operating-performance changes",
            ))
            .child(components::note(
                "• Sector-appropriate valuation context, not a universal low-P/E rule",
            )),
    ));
    components::section("Fundamentals, flows, and global market", body)
}

fn research_panel(session: &SessionView, candidate: &CandidateView) -> AnyElement {
    if !session.research.is_available() {
        return div()
            .id("research-observation")
            .test_support()
            .w_full()
            .child(components::availability_notice(
                "Research observation",
                &session.research,
            ))
            .into_any_element();
    }
    let mut body = div().flex().flex_col().gap_2().w_full();
    match session.research_member(&candidate.symbol) {
        Some(research) => {
            body = body
                .child(components::kv(
                    "Research status",
                    format!(
                        "{} / {}",
                        opt(&research.research_status),
                        opt(&research.research_code)
                    ),
                ))
                .child(components::kv(
                    "Research stage",
                    opt(&research.research_stage),
                ))
                .child(components::kv(
                    "Selected evidence end session",
                    opt(&research.selected_evidence_end_session),
                ))
                .child(components::kv(
                    "Latest official completed session",
                    opt(&research.latest_official_completed_session),
                ))
                .child(components::kv(
                    "Lagged official sessions",
                    opt_num(research.lag_official_sessions),
                ))
                .child(components::kv("Price basis", opt(&research.price_basis)))
                .child(components::kv(
                    "Research result identity",
                    opt(&research.research_result_identity),
                ))
                .child(components::kv(
                    "Data selection time",
                    opt(&research.data_selection_time),
                ))
                .child(components::kv(
                    "Evidence known at",
                    opt(&research.research_evidence_known_at),
                ));

            if let Some(research_view) = session.research.available() {
                for limitation in &research_view.limitations {
                    body = body.child(components::note(&format!("LIMITATION: {limitation}")));
                }
            }

            body = body.child(components::note("Context availability"));
            body = body.child(components::table_header(vec![
                ("Feature", RESEARCH_CONTEXT_COLUMNS[0]),
                ("Availability", RESEARCH_CONTEXT_COLUMNS[1]),
                ("Reason", RESEARCH_CONTEXT_COLUMNS[2]),
            ]));
            if research.context.is_empty() {
                body = body.child(components::note("No context rows are present."));
            }
            for row in &research.context {
                body = body.child(components::row(vec![
                    components::cell(RESEARCH_CONTEXT_COLUMNS[0], row.feature.clone())
                        .into_any_element(),
                    components::cell(RESEARCH_CONTEXT_COLUMNS[1], opt(&row.availability))
                        .into_any_element(),
                    components::cell(
                        RESEARCH_CONTEXT_COLUMNS[2],
                        row.reason.clone().unwrap_or_else(|| "—".to_string()),
                    )
                    .into_any_element(),
                ]));
            }

            body = body.child(components::note("Observed research features"));
            body = body.child(components::table_header(vec![
                ("Feature", 200.),
                ("Availability", 110.),
                ("Support", 90.),
                ("Comparability", 110.),
                ("Fact", 320.),
                ("Known at", 160.),
            ]));
            if research.features.is_empty() {
                body = body.child(components::note("No research feature facts are present."));
            }
            for feature in &research.features {
                let fact = if feature.fact.is_null() {
                    "—".to_string()
                } else {
                    serde_json::to_string(&feature.fact).unwrap_or_else(|_| "—".to_string())
                };
                body = body.child(components::row(vec![
                    components::cell(200., feature.name.clone()).into_any_element(),
                    components::cell(110., opt(&feature.availability)).into_any_element(),
                    components::cell(90., opt(&feature.support)).into_any_element(),
                    components::cell(110., opt(&feature.comparability)).into_any_element(),
                    components::cell(320., fact).into_any_element(),
                    components::cell(160., opt(&feature.known_at)).into_any_element(),
                ]));
            }
        }
        None => {
            body = body.child(components::note(
                "No research observation member is present for this symbol (NOT_AVAILABLE).",
            ));
        }
    }
    div()
        .id("research-observation")
        .test_support()
        .w_full()
        .child(components::section("Research observation", body))
        .into_any_element()
}

fn decision_context_panel(candidate: &CandidateView) -> impl IntoElement {
    let mut body = div().flex().flex_col().gap_1().w_full();
    let join = match candidate.analysis_join {
        swing_core::JoinStatus::Matched => "MATCHED",
        swing_core::JoinStatus::NoMember => "NO_ANALYSIS_MEMBER",
        swing_core::JoinStatus::IsinMismatch => "ISIN_MISMATCH",
        swing_core::JoinStatus::MemberMissingIdentity => "MEMBER_IDENTITY_MISSING",
    };
    body = body.child(components::kv("Analysis join", join));
    if candidate.analysis_join != swing_core::JoinStatus::Matched {
        body = body.child(components::note(
            "The analysis member was not joined to this candidate; gates are UNAV and no analysis fact is shown as current.",
        ));
    }
    body = body
        .child(components::kv(
            "Policy disposition",
            opt(&candidate.policy_decision.disposition),
        ))
        .child(components::kv(
            "Decision code",
            opt(&candidate.policy_decision.decision_code),
        ))
        .child(components::kv(
            "Decision identity",
            opt(&candidate.policy_decision.decision_identity),
        ))
        .child(components::kv(
            "Current observation identity",
            opt(&candidate.policy_decision.current_observation_identity),
        ))
        .child(components::kv(
            "Decision policy",
            opt(&candidate.policy_decision.decision_policy_identifier),
        ))
        .child(components::kv(
            "Decision policy identity",
            opt(&candidate.policy_decision.decision_policy_identity),
        ))
        .child(components::kv(
            "Safety policy",
            opt(&candidate.policy_decision.safety_policy_identifier),
        ));

    let causal = &candidate.policy_decision.causal_evidence;
    body = body
        .child(components::kv(
            "Causal age",
            opt_num(causal.candidate_age_sessions),
        ))
        .child(components::kv(
            "Causal age status",
            opt(&causal.candidate_age_status),
        ))
        .child(components::kv(
            "Continuity",
            format!(
                "{} / {}",
                opt(&causal.continuity_status),
                opt(&causal.continuity_reason)
            ),
        ))
        .child(components::kv(
            "Invalidation",
            format!(
                "{} / {}",
                opt(&causal.invalidation_status),
                opt(&causal.invalidation_reason)
            ),
        ))
        .child(components::kv(
            "Level relation",
            format!(
                "{} / {}",
                opt(&causal.level_status),
                opt(&causal.level_relation)
            ),
        ))
        .child(components::kv(
            "Setup evidence identity",
            opt(&causal.setup_evidence_identity),
        ));

    if let Some(context) = &candidate.optional_context {
        let pretty = serde_json::to_string_pretty(context).unwrap_or_else(|_| "—".to_string());
        body = body.child(components::note("Optional artifact context"));
        body = body.child(div().text_xs().text_color(text()).child(pretty));
    } else {
        body = body.child(components::note(
            "Optional artifact context is not present (NOT_AVAILABLE).",
        ));
    }

    div()
        .id("decision-context")
        .test_support()
        .w_full()
        .child(components::section("Decision context", body))
}

fn evidence_panel(session: &SessionView, symbol: &str) -> impl IntoElement {
    let evidence = session.evidence();
    let mut body = div().flex().flex_col().gap_1().w_full();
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
        ("Benchmark state", evidence.benchmark_state.as_deref()),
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
            body = body.child(components::kv(label, value.to_string()));
        }
    }
    if let Some(provider) = evidence
        .provider_evidence
        .iter()
        .find(|provider| provider.symbol.eq_ignore_ascii_case(symbol))
    {
        body = body.child(components::kv(
            "Provider requests",
            opt_num(provider.request_count),
        ));
        body = body.child(components::kv(
            "Provider retrieved at",
            opt(&provider.retrieved_at),
        ));
    }
    if let Some(research) = session.research_member(symbol) {
        body = body
            .child(components::kv(
                "Research result identity",
                opt(&research.research_result_identity),
            ))
            .child(components::kv(
                "Research data selection time",
                opt(&research.data_selection_time),
            ))
            .child(components::kv(
                "Research evidence known at",
                opt(&research.research_evidence_known_at),
            ));
    }
    body = body.child(components::table_header(vec![
        ("Kind", 90.),
        ("File", 200.),
        ("Bytes", 70.),
        ("raw_file_sha256", 400.),
        ("Schema", 180.),
    ]));
    for artifact in &session.artifacts {
        body = body.child(components::row(vec![
            components::cell(90., artifact.kind.clone()).into_any_element(),
            components::cell(200., artifact.file.clone()).into_any_element(),
            components::cell(70., artifact.bytes.to_string()).into_any_element(),
            components::muted_cell(400., artifact.sha256.clone()).into_any_element(),
            components::cell(
                180.,
                artifact.schema.clone().unwrap_or_else(|| "—".to_string()),
            )
            .into_any_element(),
        ]));
    }
    body = body.child(components::note(
        "raw_file_sha256 is file provenance, not a canonical research identity.",
    ));
    components::section("Evidence and provenance", body)
}

fn lifecycle_panel(session: &SessionView, symbol: &str) -> impl IntoElement {
    if !session.lifecycle.is_available() {
        return components::availability_notice("Lifecycle", &session.lifecycle).into_any_element();
    }
    let Some(member) = lifecycle_member(session, symbol) else {
        return components::section(
            "Lifecycle",
            components::note(
                "Lifecycle member is not present for this symbol (MEMBER_NOT_PRESENT).",
            ),
        )
        .into_any_element();
    };
    let mut body = div().flex().flex_col().gap_2().w_full();
    body = body.child(components::kv("Lifecycle identity", opt(&member.identity)));
    body = body.child(components::table_header(vec![
        ("Stage", 180.),
        ("Status", 90.),
        ("Observed", 500.),
        ("Reason", 180.),
    ]));
    for stage in &member.stages {
        body = body.child(components::row(vec![
            components::cell(180., stage.id.clone()).into_any_element(),
            components::cell(90., opt(&stage.status)).into_any_element(),
            components::cell(500., stage.observed_display.clone()).into_any_element(),
            components::cell(
                180.,
                stage.reason.clone().unwrap_or_else(|| "—".to_string()),
            )
            .into_any_element(),
        ]));
    }
    components::section("Lifecycle", body).into_any_element()
}

fn lifecycle_member<'a>(session: &'a SessionView, symbol: &str) -> Option<&'a LifecycleMemberView> {
    session
        .lifecycle
        .available()?
        .members
        .iter()
        .find(|member| member.symbol.eq_ignore_ascii_case(symbol))
}

fn guidance_panel(candidate: &CandidateView) -> impl IntoElement {
    let mut body = div().flex().flex_col().gap_2().w_full();
    body = body.child(components::note("Allowed claims (read-only):"));
    if candidate.ai_guidance.allowed_claims.is_empty() {
        body = body.child(components::note("—"));
    }
    for claim in &candidate.ai_guidance.allowed_claims {
        body = body.child(components::note(&format!("• {claim}")));
    }
    body = body.child(components::note("Forbidden claims (read-only):"));
    if candidate.ai_guidance.forbidden_claims.is_empty() {
        body = body.child(components::note("—"));
    }
    for claim in &candidate.ai_guidance.forbidden_claims {
        body = body.child(components::note(&format!("• {claim}")));
    }
    components::section("AI guidance boundary", body)
}

#[cfg(test)]
mod tests {
    use super::{ANALYSIS_COLUMNS, GATE_COLUMNS, RESEARCH_CONTEXT_COLUMNS};

    #[test]
    fn stock_table_columns_fit_the_default_content_width() {
        const CONTENT_WIDTH: f32 = 1018.;
        assert!(GATE_COLUMNS.iter().sum::<f32>() <= CONTENT_WIDTH);
        assert!(ANALYSIS_COLUMNS.iter().sum::<f32>() <= CONTENT_WIDTH);
        assert!(RESEARCH_CONTEXT_COLUMNS.iter().sum::<f32>() <= CONTENT_WIDTH);
    }
}
