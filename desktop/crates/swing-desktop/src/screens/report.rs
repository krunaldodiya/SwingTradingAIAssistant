use crate::app::AppState;
use crate::components;
use crate::theme::*;
use gpui_kit::TestSupportExt as _;
use gpui_kit::component::text::TextView;
use gpui_kit::prelude::*;
use gpui_kit::{FontWeight, div};

pub fn render(state: &AppState, _cx: &mut Context<AppState>) -> gpui_kit::AnyElement {
    let Some(session) = state.session.as_ref() else {
        return components::section(
            "Published report",
            components::note("No session is loaded."),
        )
        .into_any_element();
    };
    let Some(report) = session.report.available() else {
        return components::availability_notice("Published report", &session.report)
            .into_any_element();
    };

    let body = div().w_full().child(TextView::markdown(
        "published-report-markdown",
        report.to_string(),
    ));

    div()
        .id("published-report-screen")
        .test_support()
        .flex()
        .flex_col()
        .gap_4()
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
                        .child("Published report"),
                )
                .child(div().text_sm().text_color(muted()).child(format!(
                    "Rendered from the published Markdown artifact for {}. Display only; no research fact is recomputed.",
                    session.session
                )))
                .child(div().text_sm().text_color(muted()).child(
                    "Select a date in the left session list to read another published report.",
                )),
        )
        .child(components::section("As published", body))
        .into_any_element()
}
