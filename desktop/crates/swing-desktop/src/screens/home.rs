//! Presentation-only research home: existing artifacts and explicit gaps.

use crate::app::AppState;
use crate::components::{self, Tone};
use crate::screens::{availability_detail, availability_status, visible_deferred_capabilities};
use crate::theme::*;
use gpui_kit::TestSupportExt as _;
use gpui_kit::prelude::*;
use gpui_kit::{AnyElement, FontWeight, div, px};
use swing_core::SessionView;

pub fn render(state: &AppState, cx: &mut Context<AppState>) -> AnyElement {
    let mut root = div().flex().flex_col().gap_4().w_full();
    root = root.child(header(state, cx));
    if let Some(session) = state.session.as_ref() {
        if let Some(scan) = session.scan.available() {
            root = root.child(crate::screens::dashboard::summary(session, scan));
        } else {
            root = root.child(div().id("home-scan-unavailable").test_support().child(
                components::availability_notice("Latest scan", &session.scan),
            ));
        }
        root = root.child(overview_links(state, session, cx));
        root = root.child(crate::screens::dashboard::candidates(session, cx));
        root = root.child(watchlist(state, cx));
        root = root.child(data_health(session));
        root = root.child(context_gaps(session));
    } else {
        root = root.child(components::section(
            "Latest session",
            components::note(
                "No retained session is loaded. Use Refresh or set SWING_DESKTOP_STORAGE_ROOT.",
            ),
        ));
        root = root.child(empty_links(state, cx));
        root = root.child(watchlist(state, cx));
        root = root.child(static_context_gaps());
    }
    root = root.child(timers(state, cx));
    root.into_any_element()
}

fn header(state: &AppState, cx: &mut Context<AppState>) -> AnyElement {
    let subtitle = state
        .session
        .as_ref()
        .map(|session| {
            format!(
                "Latest completed session {} · every market value is copied from a retained artifact; watchlist and timer state are app-owned.",
                session.session
            )
        })
        .unwrap_or_else(|| "No retained session is loaded.".to_string());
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
                .flex_1()
                .min_w(px(0.))
                .child(
                    div()
                        .text_xl()
                        .font_weight(FontWeight::BOLD)
                        .text_color(text())
                        .child("Latest research"),
                )
                .child(
                    div()
                        .id("home-session-subtitle")
                        .test_support()
                        .aria_label(subtitle.clone())
                        .text_sm()
                        .text_color(muted())
                        .child(subtitle),
                ),
        )
        .child(
            div()
                .flex()
                .flex_row()
                .gap_2()
                .child(action_button(
                    "home-open-daily",
                    "Daily research",
                    cx,
                    |state, cx| state.show_daily(cx),
                ))
                .child(action_button(
                    "home-open-report",
                    "Latest report",
                    cx,
                    |state, cx| state.show_report(cx),
                )),
        )
        .into_any_element()
}

fn overview_links(
    state: &AppState,
    session: &SessionView,
    cx: &mut Context<AppState>,
) -> AnyElement {
    let report_status = availability_status(&session.report);
    let report_detail = availability_detail(&session.report);
    let reports = components::section(
        "Reports",
        div()
            .flex()
            .flex_col()
            .gap_2()
            .w_full()
            .child(components::kv("Published report", report_status))
            .child(components::note(&report_detail))
            .child(action_button(
                "home-open-report-section",
                "Open published report",
                cx,
                |state, cx| state.show_report(cx),
            ))
            .child(action_button(
                "home-open-session-dashboard",
                "Open session dashboard",
                cx,
                |state, cx| state.show_dashboard(cx),
            )),
    );
    let daily = components::section(
        "Daily research",
        div()
            .flex()
            .flex_col()
            .gap_2()
            .w_full()
            .child(components::note(
                "Pre-market, Main scan, Post-market and Custom views for the selected day. Generation windows and run state are enforced there.",
            ))
            .child(components::note(&format!(
                "App watchlist: {} symbol(s). Timer status is shown below.",
                state.daily.watchlist.len()
            )))
            .child(action_button(
                "home-open-daily-section",
                "Open Daily research",
                cx,
                |state, cx| state.show_daily(cx),
            )),
    );
    div()
        .flex()
        .flex_row()
        .gap_4()
        .w_full()
        .child(div().flex_1().min_w(px(0.)).child(reports))
        .child(div().flex_1().min_w(px(0.)).child(daily))
        .into_any_element()
}

fn empty_links(state: &AppState, cx: &mut Context<AppState>) -> AnyElement {
    let _ = state;
    div()
        .flex()
        .flex_row()
        .gap_4()
        .w_full()
        .child(
            div().flex_1().min_w(px(0.)).child(components::section(
                "Reports",
                div()
                    .flex()
                    .flex_col()
                    .gap_2()
                    .child(components::note("No published report is available."))
                    .child(action_button(
                        "home-empty-open-report",
                        "Open report view",
                        cx,
                        |state, cx| state.show_report(cx),
                    )),
            )),
        )
        .child(
            div().flex_1().min_w(px(0.)).child(components::section(
                "Daily research",
                div()
                    .flex()
                    .flex_col()
                    .gap_2()
                    .child(components::note(
                        "Daily research remains available for the selected day.",
                    ))
                    .child(action_button(
                        "home-empty-open-daily",
                        "Open Daily research",
                        cx,
                        |state, cx| state.show_daily(cx),
                    )),
            )),
        )
        .into_any_element()
}

fn watchlist(state: &AppState, cx: &mut Context<AppState>) -> AnyElement {
    let mut body = div().flex().flex_col().gap_2().w_full();
    let symbols = state.daily.watchlist.symbols();
    if symbols.is_empty() {
        body = body.child(components::note("The app watchlist is empty."));
    } else {
        body = body.child(components::note(
            "App-owned watchlist. Directions are shown in Daily research, not inferred here.",
        ));
        body = body.child(
            div().flex().flex_row().flex_wrap().gap_2().children(
                symbols
                    .iter()
                    .map(|symbol| components::badge(symbol.clone(), Tone::Info)),
            ),
        );
    }
    if let Some((_ok, message)) = &state.daily.watchlist_message {
        body = body.child(components::note(&format!("Watchlist state: {message}")));
    }
    body = body.child(action_button(
        "home-open-watchlist",
        "Manage in Daily research",
        cx,
        |state, cx| state.show_daily(cx),
    ));
    div()
        .id("home-watchlist")
        .test_support()
        .child(components::section("Watchlist", body))
        .into_any_element()
}

fn data_health(session: &SessionView) -> AnyElement {
    let mut body = div().flex().flex_col().gap_2().w_full();
    body = body.child(components::note(
        "Artifact availability for the latest retained session. Missing, corrupt or identity-mismatched artifacts stay explicit.",
    ));
    body = body.child(components::table_header(vec![
        ("Artifact", 120.),
        ("Status", 160.),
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
            components::cell(160., status).into_any_element(),
            components::cell(620., detail).into_any_element(),
        ]));
    }
    div()
        .id("home-data-health")
        .test_support()
        .child(components::section("Data health", body))
        .into_any_element()
}

fn context_gaps(session: &SessionView) -> AnyElement {
    let mut body = div().flex().flex_col().gap_3().w_full();
    body = body.child(components::note(
        "These families are requested product direction but are not computed by the current engine. No value is invented or shown as neutral.",
    ));
    for capability in session.unavailable_capabilities() {
        body = body.child(
            div()
                .id(format!(
                    "home-context-{}",
                    capability.capability.to_ascii_lowercase()
                ))
                .test_support()
                .aria_label(format!("{} {}", capability.capability, capability.status))
                .child(components::capability_row(
                    &capability.capability,
                    &capability.status,
                    &capability.reason,
                    &capability.governing,
                )),
        );
    }
    for capability in visible_deferred_capabilities(session) {
        body = body.child(components::capability_row(
            &capability.capability,
            &capability.status,
            &capability.reason,
            &capability.governing,
        ));
    }
    components::section("Global context and event families", body).into_any_element()
}

fn static_context_gaps() -> AnyElement {
    let mut body = div().flex().flex_col().gap_2().w_full();
    body = body.child(components::note(
        "Global markets, news sentiment, FII/DII and fundamentals are not implemented by the current tool. No value is inferred here.",
    ));
    for (label, reason) in [
        ("GLOBAL_MACRO", "No approved global-macro contract."),
        (
            "NEWS_SENTIMENT",
            "No approved news or sentiment contract; admitted event notices appear only in Daily research.",
        ),
        (
            "FII_DII",
            "Institutional-flow context has no approved source or decision contract.",
        ),
        (
            "FUNDAMENTALS",
            "Bounded fundamental evidence is accepted direction but not implemented.",
        ),
    ] {
        body = body.child(
            div()
                .id(format!("home-context-{}", label.to_ascii_lowercase()))
                .test_support()
                .aria_label(format!("{label} NOT_IMPLEMENTED"))
                .child(components::capability_row(
                    label,
                    "NOT_IMPLEMENTED",
                    reason,
                    "No tool artifact is available.",
                )),
        );
    }
    components::section("Global context and event families", body).into_any_element()
}

fn timers(state: &AppState, cx: &mut Context<AppState>) -> AnyElement {
    let mut body = div().flex().flex_col().gap_2().w_full();
    body = body.child(components::note(
        "OS scheduler owns execution. The app only reads status; install or change units from Daily research with explicit confirmation.",
    ));
    if let Some(message) = &state.daily.timer_message {
        body = body.child(components::note(&format!("Timer status: {message}")));
    }
    if state.daily.timers.is_empty() {
        body = body.child(components::note("No timer status was read."));
    } else {
        body = body.child(components::table_header(vec![
            ("Unit", 210.),
            ("Active", 90.),
            ("Enabled", 100.),
            ("Next", 200.),
            ("Last", 200.),
            ("Last exit", 160.),
        ]));
        for timer in &state.daily.timers {
            body = body.child(components::row(vec![
                components::cell(210., timer.unit.clone()).into_any_element(),
                components::cell(90., timer.active_state.clone()).into_any_element(),
                components::cell(100., timer.unit_file_state.clone()).into_any_element(),
                components::cell(200., timer.next_elapse.clone()).into_any_element(),
                components::cell(200., timer.last_trigger.clone()).into_any_element(),
                components::cell(160., format!("{} / {}", timer.last_exit, timer.result))
                    .into_any_element(),
            ]));
        }
    }
    body = body.child(action_button(
        "home-open-timers",
        "Open Daily research",
        cx,
        |state, cx| state.show_daily(cx),
    ));
    div()
        .id("home-timers")
        .test_support()
        .child(components::section("Research timers", body))
        .into_any_element()
}

fn action_button(
    id: &'static str,
    label: &'static str,
    cx: &mut Context<AppState>,
    action: impl Fn(&mut AppState, &mut Context<AppState>) + 'static,
) -> AnyElement {
    div()
        .id(id)
        .test_support()
        .px_3()
        .py_2()
        .rounded_md()
        .bg(surface_alt())
        .border_1()
        .border_color(border())
        .cursor_pointer()
        .hover(|style| style.bg(hover()))
        .child(div().text_xs().text_color(text()).child(label))
        .on_click(cx.listener(move |state, _, _, cx| action(state, cx)))
        .into_any_element()
}
