use crate::theme::*;
use gpui_kit::prelude::*;
use gpui_kit::{AnyElement, FontWeight, SharedString, div, px};
use swing_core::{Availability, GateStatus};

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Tone {
    Pass,
    Fail,
    Pending,
    Unavailable,
    Info,
    Deferred,
}

pub fn tone_colors(tone: Tone) -> (gpui_kit::Rgba, gpui_kit::Rgba) {
    match tone {
        Tone::Pass => (pass_fg(), pass_bg()),
        Tone::Fail => (fail_fg(), fail_bg()),
        Tone::Pending => (pending_fg(), pending_bg()),
        Tone::Unavailable => (unavailable_fg(), unavailable_bg()),
        Tone::Info => (accent(), rgb_hex(0x122a44)),
        Tone::Deferred => (deferred_fg(), deferred_bg()),
    }
}

fn rgb_hex(value: u32) -> gpui_kit::Rgba {
    gpui_kit::rgb(value)
}

pub fn badge(label: impl Into<SharedString>, tone: Tone) -> impl IntoElement {
    let (fg, bg) = tone_colors(tone);
    div()
        .px_2()
        .py_1()
        .rounded_sm()
        .bg(bg)
        .text_color(fg)
        .text_xs()
        .font_weight(FontWeight::BOLD)
        .child(label.into())
}

pub fn gate_badge(status: GateStatus) -> impl IntoElement {
    let tone = match status {
        GateStatus::Pass => Tone::Pass,
        GateStatus::Fail => Tone::Fail,
        GateStatus::Pending => Tone::Pending,
        GateStatus::Unavailable => Tone::Unavailable,
    };
    badge(status.short_label(), tone)
}

pub fn cell(width: f32, value: impl Into<SharedString>) -> impl IntoElement {
    div()
        .w(px(width))
        .flex_shrink_0()
        .px_2()
        .py_2()
        .text_sm()
        .text_color(text())
        .child(value.into())
}

pub fn muted_cell(width: f32, value: impl Into<SharedString>) -> impl IntoElement {
    div()
        .w(px(width))
        .flex_shrink_0()
        .px_2()
        .py_2()
        .text_sm()
        .text_color(muted())
        .child(value.into())
}

pub fn header_cell(width: f32, label: &str) -> AnyElement {
    div()
        .w(px(width))
        .flex_shrink_0()
        .px_2()
        .py_2()
        .text_xs()
        .font_weight(FontWeight::BOLD)
        .text_color(muted())
        .child(label.to_string())
        .into_any_element()
}

pub fn status_cell(width: f32, status: GateStatus) -> AnyElement {
    div()
        .w(px(width))
        .flex_shrink_0()
        .px_2()
        .py_2()
        .child(gate_badge(status))
        .into_any_element()
}

pub fn row(cells: Vec<AnyElement>) -> impl IntoElement {
    div()
        .flex()
        .flex_row()
        .items_center()
        .border_1()
        .border_color(border())
        .children(cells)
}

pub fn table_header(cells: Vec<(&str, f32)>) -> impl IntoElement {
    div()
        .flex()
        .flex_row()
        .items_center()
        .bg(surface_alt())
        .rounded_md()
        .children(
            cells
                .into_iter()
                .map(|(label, width)| header_cell(width, label))
                .collect::<Vec<_>>(),
        )
}

pub fn metric_card(label: &str, value: impl Into<SharedString>, sub: &str) -> impl IntoElement {
    div()
        .flex()
        .flex_col()
        .gap_1()
        .p_4()
        .rounded_lg()
        .bg(surface())
        .border_1()
        .border_color(border())
        .w(px(240.))
        .flex_shrink_0()
        .child(
            div()
                .text_xs()
                .font_weight(FontWeight::BOLD)
                .text_color(muted())
                .child(label.to_string()),
        )
        .child(
            div()
                .text_xl()
                .font_weight(FontWeight::BOLD)
                .text_color(text())
                .child(value.into()),
        )
        .child(div().text_xs().text_color(muted()).child(sub.to_string()))
}

pub fn section(title: &str, body: impl IntoElement) -> impl IntoElement {
    div()
        .flex()
        .flex_col()
        .gap_3()
        .p_4()
        .rounded_lg()
        .bg(surface())
        .border_1()
        .border_color(border())
        .w_full()
        .child(
            div()
                .text_sm()
                .font_weight(FontWeight::BOLD)
                .text_color(text())
                .child(title.to_string()),
        )
        .child(body)
}

pub fn kv(key: &str, value: impl Into<SharedString>) -> impl IntoElement {
    div()
        .flex()
        .flex_row()
        .items_start()
        .justify_between()
        .gap_4()
        .py_1()
        .border_1()
        .border_color(border())
        .child(div().text_sm().text_color(muted()).child(key.to_string()))
        .child(
            div()
                .text_sm()
                .text_color(text())
                .text_right()
                .child(value.into()),
        )
}

pub fn note(message: &str) -> impl IntoElement {
    div()
        .w_full()
        .max_w(px(1000.))
        .text_sm()
        .text_color(muted())
        .child(message.to_string())
}

pub fn warning_panel(message: &str) -> impl IntoElement {
    div()
        .flex()
        .flex_col()
        .gap_2()
        .p_4()
        .rounded_lg()
        .bg(pending_bg())
        .border_1()
        .border_color(pending_fg())
        .child(
            div()
                .text_sm()
                .font_weight(FontWeight::BOLD)
                .text_color(pending_fg())
                .child("Attention"),
        )
        .child(
            div()
                .text_sm()
                .text_color(pending_fg())
                .child(message.to_string()),
        )
}

pub fn error_panel(message: &str) -> impl IntoElement {
    div()
        .flex()
        .flex_col()
        .gap_2()
        .p_4()
        .rounded_lg()
        .bg(fail_bg())
        .border_1()
        .border_color(fail_fg())
        .child(
            div()
                .text_sm()
                .font_weight(FontWeight::BOLD)
                .text_color(fail_fg())
                .child("Error"),
        )
        .child(
            div()
                .text_sm()
                .text_color(fail_fg())
                .child(message.to_string()),
        )
}

pub fn availability_notice<T>(title: &str, availability: &Availability<T>) -> impl IntoElement {
    let (tone, detail) = match availability {
        Availability::Available(_) => (Tone::Pass, "Available".to_string()),
        Availability::Missing {} => (
            Tone::Unavailable,
            "No retained artifact exists for this session.".to_string(),
        ),
        Availability::MissingDependency { detail } => (Tone::Unavailable, detail.clone()),
        Availability::UnsupportedSchema { observed, expected } => (
            Tone::Fail,
            format!(
                "Observed schema {:?}; expected {}.",
                observed,
                expected.join(", ")
            ),
        ),
        Availability::Corrupt { detail } => (Tone::Fail, detail.clone()),
        Availability::IdentityMismatch {
            field,
            expected,
            observed,
        } => (
            Tone::Fail,
            format!("Identity mismatch on {field}: {observed} != {expected}."),
        ),
        Availability::Oversized { bytes, limit } => (
            Tone::Fail,
            format!("Artifact is {bytes} bytes; the limit is {limit}."),
        ),
        Availability::InsecurePath { detail } => (Tone::Fail, detail.clone()),
        Availability::NotImplemented {
            capability,
            governing,
        } => (
            Tone::Unavailable,
            format!("{capability} is not implemented. {governing}."),
        ),
        Availability::Deferred { capability, reason } => (
            Tone::Deferred,
            format!("{capability} is deferred. {reason}."),
        ),
    };
    div()
        .flex()
        .flex_col()
        .gap_2()
        .p_4()
        .rounded_lg()
        .bg(surface())
        .border_1()
        .border_color(border())
        .w_full()
        .child(
            div()
                .flex()
                .flex_row()
                .items_center()
                .justify_between()
                .gap_3()
                .child(
                    div()
                        .text_sm()
                        .font_weight(FontWeight::BOLD)
                        .text_color(text())
                        .child(title.to_string()),
                )
                .child(badge(availability.status().as_str(), tone)),
        )
        .child(div().text_sm().text_color(muted()).child(detail))
}

pub fn capability_row(
    capability: &str,
    status: &str,
    reason: &str,
    governing: &str,
) -> impl IntoElement {
    let tone = match status {
        "NOT_IMPLEMENTED" => Tone::Unavailable,
        "DEFERRED" => Tone::Deferred,
        _ => Tone::Info,
    };
    div()
        .flex()
        .flex_col()
        .gap_2()
        .p_3()
        .rounded_md()
        .bg(surface_alt())
        .border_1()
        .border_color(border())
        .w_full()
        .child(
            div()
                .flex()
                .flex_row()
                .items_center()
                .justify_between()
                .gap_3()
                .child(
                    div()
                        .text_sm()
                        .font_weight(FontWeight::BOLD)
                        .text_color(text())
                        .child(capability.to_string()),
                )
                .child(badge(status.to_string(), tone)),
        )
        .child(
            div()
                .text_sm()
                .text_color(muted())
                .child(reason.to_string()),
        )
        .child(
            div()
                .text_xs()
                .text_color(muted())
                .child(format!("Governing record: {governing}")),
        )
}
