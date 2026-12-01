use crate::app::AppState;
use crate::components;
use crate::theme::*;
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

    let mut body = div().flex().flex_col().gap_1().w_full();
    for line in report.lines() {
        if line.is_empty() {
            body = body.child(div().h_2());
        } else if line.starts_with('#') {
            body = body.child(
                div()
                    .text_sm()
                    .font_weight(FontWeight::BOLD)
                    .text_color(text())
                    .child(line.to_string()),
            );
        } else {
            body = body.child(div().text_sm().text_color(muted()).child(line.to_string()));
        }
    }

    div()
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
                    "Shown exactly as published for {}. Markdown is not re-parsed for facts.",
                    session.session
                ))),
        )
        .child(components::section("As published", body))
        .into_any_element()
}
