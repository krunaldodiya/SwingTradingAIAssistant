//! Bounded, read-only action launcher. The CLI owns every fact; this screen
//! only passes a fixed argument vector and displays the bounded result.

use crate::app::AppState;
use crate::components;
use crate::components::Tone;
use crate::runner;
use crate::theme::*;
use gpui_kit::TestSupportExt as _;
use gpui_kit::component::input::{Input, InputState};
use gpui_kit::prelude::*;
use gpui_kit::{AnyElement, FontWeight, Window, div, px};
use std::sync::Arc;
use std::sync::atomic::AtomicBool;

pub const DIRECTIONS: [&str; 3] = ["UP", "DOWN", "UNCHANGED"];

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ActionMode {
    Watchlist,
    Coverage,
    Query,
}

impl ActionMode {
    pub fn label(self) -> &'static str {
        match self {
            Self::Watchlist => "Watchlist screen",
            Self::Coverage => "Coverage",
            Self::Query => "Query",
        }
    }

    pub fn key(self) -> &'static str {
        match self {
            Self::Watchlist => "watchlist",
            Self::Coverage => "coverage",
            Self::Query => "query",
        }
    }
}

#[derive(Clone, Debug)]
pub struct RunningAction {
    pub started_at: String,
    pub cancel: Arc<AtomicBool>,
}

#[derive(Clone, Debug)]
pub struct ActionOutcome {
    pub success: bool,
    pub cancelled: bool,
    pub timed_out: bool,
    pub exit_code: Option<i32>,
    pub elapsed_ms: u128,
    pub stdout: String,
    pub stderr: String,
    pub stdout_truncated: bool,
    pub stderr_truncated: bool,
}

impl From<runner::CommandOutcome> for ActionOutcome {
    fn from(value: runner::CommandOutcome) -> Self {
        Self {
            success: value.success,
            cancelled: value.cancelled,
            timed_out: value.timed_out,
            exit_code: value.exit_code,
            elapsed_ms: value.elapsed_ms,
            stdout: value.stdout,
            stderr: value.stderr,
            stdout_truncated: value.stdout_truncated,
            stderr_truncated: value.stderr_truncated,
        }
    }
}

pub struct ActionsWorkspace {
    pub mode: ActionMode,
    pub direction: String,
    pub watchlist_input: Option<gpui_kit::Entity<InputState>>,
    pub segment_input: Option<gpui_kit::Entity<InputState>>,
    pub from_input: Option<gpui_kit::Entity<InputState>>,
    pub to_input: Option<gpui_kit::Entity<InputState>>,
    pub selection_input: Option<gpui_kit::Entity<InputState>>,
    pub universe: bool,
    pub timeframe_input: Option<gpui_kit::Entity<InputState>>,
    pub fields_input: Option<gpui_kit::Entity<InputState>>,
    pub max_rows_input: Option<gpui_kit::Entity<InputState>>,
    pub running: Option<RunningAction>,
    pub outcome: Option<ActionOutcome>,
    pub message: Option<String>,
}

impl ActionsWorkspace {
    pub fn new() -> Self {
        Self {
            mode: ActionMode::Watchlist,
            direction: "UP".to_string(),
            watchlist_input: None,
            segment_input: None,
            from_input: None,
            to_input: None,
            selection_input: None,
            universe: false,
            timeframe_input: None,
            fields_input: None,
            max_rows_input: None,
            running: None,
            outcome: None,
            message: None,
        }
    }
}

impl Default for ActionsWorkspace {
    fn default() -> Self {
        Self::new()
    }
}

pub fn parse_symbols(value: &str) -> Vec<String> {
    value
        .to_ascii_uppercase()
        .split(|character: char| character == ',' || character.is_whitespace())
        .filter(|symbol| !symbol.is_empty())
        .map(ToString::to_string)
        .collect()
}

pub fn ensure_inputs(state: &mut AppState, window: &mut Window, cx: &mut Context<AppState>) {
    if state.actions.watchlist_input.is_none() {
        state.actions.watchlist_input = Some(cx.new(|cx| {
            InputState::new(window, cx).placeholder("2–10 NSE symbols, comma-separated")
        }));
    }
    if state.actions.segment_input.is_none() {
        state.actions.segment_input = Some(cx.new(|cx| {
            InputState::new(window, cx)
                .placeholder("NSE_EQ")
                .default_value("NSE_EQ")
        }));
    }
    if state.actions.from_input.is_none() {
        state.actions.from_input =
            Some(cx.new(|cx| InputState::new(window, cx).placeholder("YYYY-MM-DD")));
    }
    if state.actions.to_input.is_none() {
        state.actions.to_input =
            Some(cx.new(|cx| InputState::new(window, cx).placeholder("YYYY-MM-DD")));
    }
    if state.actions.selection_input.is_none() {
        state.actions.selection_input = Some(cx.new(|cx| {
            InputState::new(window, cx).placeholder("1–50 NSE symbols, comma-separated")
        }));
    }
    if state.actions.timeframe_input.is_none() {
        state.actions.timeframe_input = Some(cx.new(|cx| {
            InputState::new(window, cx)
                .placeholder("1d")
                .default_value("1d")
        }));
    }
    if state.actions.fields_input.is_none() {
        state.actions.fields_input =
            Some(cx.new(|cx| {
                InputState::new(window, cx).placeholder("ts,open,high,low,close,volume")
            }));
    }
    if state.actions.max_rows_input.is_none() {
        state.actions.max_rows_input = Some(cx.new(|cx| {
            InputState::new(window, cx)
                .placeholder("30")
                .default_value("30")
        }));
    }
}

pub fn render(state: &AppState, cx: &mut Context<AppState>) -> AnyElement {
    let mut root = div()
        .id("actions-screen")
        .test_support()
        .flex()
        .flex_col()
        .gap_4()
        .w_full();
    root = root.child(header(cx));
    root = root.child(mode_tabs(state, cx));
    root = root.child(match state.actions.mode {
        ActionMode::Watchlist => watchlist_form(state, cx),
        ActionMode::Coverage | ActionMode::Query => range_form(state, cx),
    });
    if let Some(running) = &state.actions.running {
        root = root.child(running_panel(running, cx));
    }
    if let Some(outcome) = &state.actions.outcome {
        root = root.child(result_panel(outcome));
    }
    root.into_any_element()
}

fn header(cx: &mut Context<AppState>) -> AnyElement {
    let mut body = div().flex().flex_col().gap_1().flex_1().min_w(px(0.));
    body = body
        .child(
            div()
                .text_xl()
                .font_weight(FontWeight::BOLD)
                .text_color(text())
                .child("Action launcher"),
        )
        .child(div().text_sm().text_color(muted()).child(
            "Read-only commands over retained data. The CLI owns the result; no provider call or research calculation is made here.",
        ));
    div()
        .flex()
        .flex_row()
        .items_start()
        .justify_between()
        .gap_4()
        .w_full()
        .child(body)
        .child(action_button(
            "actions-open-home",
            "Home",
            cx,
            |state, cx| state.show_home(cx),
        ))
        .into_any_element()
}

fn mode_tabs(state: &AppState, cx: &mut Context<AppState>) -> AnyElement {
    div()
        .flex()
        .flex_row()
        .gap_1()
        .w_full()
        .children(
            [
                ActionMode::Watchlist,
                ActionMode::Coverage,
                ActionMode::Query,
            ]
            .map(|mode| {
                let selected = state.actions.mode == mode;
                div()
                    .id(format!("actions-mode-{}", mode.key()))
                    .test_support()
                    .px_3()
                    .py_2()
                    .rounded_md()
                    .bg(if selected { accent() } else { surface_alt() })
                    .border_1()
                    .border_color(if selected { accent() } else { border() })
                    .cursor_pointer()
                    .hover(|style| style.bg(hover()))
                    .child(
                        div()
                            .text_xs()
                            .text_color(if selected { bg() } else { text() })
                            .child(mode.label()),
                    )
                    .on_click(cx.listener(move |state, _, _, cx| {
                        state.actions.mode = mode;
                        state.actions.message = None;
                        cx.notify();
                    }))
            }),
        )
        .into_any_element()
}

fn watchlist_form(state: &AppState, cx: &mut Context<AppState>) -> AnyElement {
    let running = state.actions.running.is_some();
    let mut form = div()
        .flex()
        .flex_col()
        .gap_3()
        .w_full()
        .child(components::note(
            "Fixed command: market-data watchlist-screen-current --symbol SYMBOL … (2–10, repeated) --storage-root ROOT --close-direction DIRECTION --output json",
        ))
        .child(
            div()
                .flex()
                .flex_row()
                .items_end()
                .gap_3()
                .w_full()
                .child(labeled_input(
                    "Symbols",
                    280.,
                    state
                        .actions
                        .watchlist_input
                        .as_ref()
                        .expect("watchlist input initialized"),
                ))
                .child(
                    div()
                        .flex()
                        .flex_col()
                        .gap_1()
                        .child(div().text_xs().text_color(muted()).child("Close direction"))
                        .child(div().flex().flex_row().gap_1().children(
                            DIRECTIONS.iter().map(|direction| {
                                let selected = state.actions.direction == *direction;
                                let value = (*direction).to_string();
                                div()
                                    .id(format!("action-direction-{direction}"))
                                    .test_support()
                                    .px_3()
                                    .py_2()
                                    .rounded_md()
                                    .bg(if selected { accent() } else { surface_alt() })
                                    .border_1()
                                    .border_color(if selected { accent() } else { border() })
                                    .cursor_pointer()
                                    .hover(|style| style.bg(hover()))
                                    .child(div().text_xs().text_color(if selected { bg() } else { text() }).child(*direction))
                                    .on_click(cx.listener(move |state, _, _, cx| {
                                        state.actions.direction = value.clone();
                                        cx.notify();
                                    }))
                            }),
                        )),
                )
                .child(action_button(
                    "actions-run-watchlist",
                    "Run watchlist screen",
                    cx,
                    |state, cx| state.actions_run_watchlist(cx),
                )),
        )
        .when(running, |this| {
            this.child(components::note(
                "A command is running; cancel it before starting another.",
            ))
        });
    form = form.child(message(status_message(state)));
    div()
        .id("actions-form-watchlist")
        .test_support()
        .w_full()
        .child(components::section("Watchlist screen", form))
        .into_any_element()
}

fn range_form(state: &AppState, cx: &mut Context<AppState>) -> AnyElement {
    let query = state.actions.mode == ActionMode::Query;
    let command = if query { "query" } else { "coverage" };
    let mut form = div()
        .flex()
        .flex_col()
        .gap_3()
        .w_full()
        .child(components::note(if query {
            "Fixed command: market-data query --segment NSE_EQ --from YYYY-MM-DD --to YYYY-MM-DD --storage-root ROOT --output json (--symbols LIST | --universe nifty50-current) --timeframe TF --fields FIELDS --max-rows N"
        } else {
            "Fixed command: market-data coverage --segment NSE_EQ --from YYYY-MM-DD --to YYYY-MM-DD --storage-root ROOT --output json (--symbols LIST | --universe nifty50-current)"
        }))
        .child(
            div()
                .flex()
                .flex_row()
                .flex_wrap()
                .items_end()
                .gap_3()
                .w_full()
                .child(labeled_input(
                    "Segment",
                    120.,
                    state.actions.segment_input.as_ref().expect("segment input"),
                ))
                .child(labeled_input(
                    "From",
                    140.,
                    state.actions.from_input.as_ref().expect("from input"),
                ))
                .child(labeled_input(
                    "To",
                    140.,
                    state.actions.to_input.as_ref().expect("to input"),
                ))
                .child(labeled_input(
                    "Symbols",
                    260.,
                    state.actions.selection_input.as_ref().expect("selection input"),
                ))
                .child(universe_button(state, cx)),
        )
        .when(query, |this| {
            this.child(
                div()
                    .flex()
                    .flex_row()
                    .flex_wrap()
                    .items_end()
                    .gap_3()
                    .w_full()
                    .child(labeled_input(
                        "Timeframe",
                        110.,
                        state.actions.timeframe_input.as_ref().expect("timeframe input"),
                    ))
                    .child(labeled_input(
                        "Fields",
                        300.,
                        state.actions.fields_input.as_ref().expect("fields input"),
                    ))
                    .child(labeled_input(
                        "Max rows",
                        110.,
                        state.actions.max_rows_input.as_ref().expect("max rows input"),
                    )),
            )
        })
        .child(
            div()
                .flex()
                .flex_row()
                .items_center()
                .gap_2()
                .w_full()
                .child(components::note(&format!(
                    "The desktop passes an argument array, never a shell. {command} reads retained data only."
                )))
                .child(action_button(
                    "actions-run-range",
                    if query { "Run query" } else { "Run coverage" },
                    cx,
                    move |state, cx| {
                        if state.actions.mode == ActionMode::Query {
                            state.actions_run_query(cx)
                        } else {
                            state.actions_run_coverage(cx)
                        }
                    },
                )),
        )
        .when(state.actions.running.is_some(), |this| {
            this.child(components::note(
                "A command is running; cancel it before starting another.",
            ))
        });
    form = form.child(message(status_message(state)));
    div()
        .id(if query {
            "actions-form-query"
        } else {
            "actions-form-coverage"
        })
        .test_support()
        .w_full()
        .child(components::section(
            if query {
                "Coverage / query · query"
            } else {
                "Coverage / query · coverage"
            },
            form,
        ))
        .into_any_element()
}

fn universe_button(state: &AppState, cx: &mut Context<AppState>) -> AnyElement {
    let selected = state.actions.universe;
    div()
        .flex()
        .flex_col()
        .gap_1()
        .child(div().text_xs().text_color(muted()).child("Selection"))
        .child(
            div()
                .id("actions-universe")
                .test_support()
                .px_3()
                .py_2()
                .rounded_md()
                .bg(if selected { accent() } else { surface_alt() })
                .border_1()
                .border_color(if selected { accent() } else { border() })
                .cursor_pointer()
                .hover(|style| style.bg(hover()))
                .child(
                    div()
                        .text_xs()
                        .text_color(if selected { bg() } else { text() })
                        .child("Nifty 50 universe"),
                )
                .on_click(cx.listener(|state, _, _, cx| {
                    state.actions.universe = !state.actions.universe;
                    cx.notify();
                })),
        )
        .into_any_element()
}

fn status_message(state: &AppState) -> Option<String> {
    state.actions.message.clone()
}

fn message(value: Option<String>) -> AnyElement {
    match value {
        Some(message) => div()
            .id("actions-message")
            .test_support()
            .aria_label(message.clone())
            .text_xs()
            .text_color(pending_fg())
            .child(message)
            .into_any_element(),
        None => div().into_any_element(),
    }
}

fn labeled_input(
    label: &'static str,
    width: f32,
    input: &gpui_kit::Entity<InputState>,
) -> AnyElement {
    div()
        .flex()
        .flex_col()
        .gap_1()
        .w(px(width))
        .child(div().text_xs().text_color(muted()).child(label))
        .child(Input::new(input))
        .into_any_element()
}

fn running_panel(running: &RunningAction, cx: &mut Context<AppState>) -> AnyElement {
    components::section(
        "Running",
        div()
            .flex()
            .flex_row()
            .items_center()
            .justify_between()
            .gap_3()
            .w_full()
            .child(
                div()
                    .text_sm()
                    .text_color(text())
                    .child(format!("Started {}", running.started_at)),
            )
            .child(action_button(
                "actions-cancel",
                "Cancel",
                cx,
                |state, cx| state.actions_cancel(cx),
            )),
    )
    .into_any_element()
}

fn result_panel(outcome: &ActionOutcome) -> AnyElement {
    let status = if outcome.cancelled {
        "CANCELLED"
    } else if outcome.timed_out {
        "TIMED OUT"
    } else if outcome.success {
        "SUCCESS"
    } else {
        "FAILED"
    };
    let tone = if outcome.success {
        Tone::Pass
    } else if outcome.cancelled {
        Tone::Pending
    } else {
        Tone::Fail
    };
    let mut body = div().flex().flex_col().gap_2().w_full();
    body = body
        .child(
            div()
                .flex()
                .flex_row()
                .items_center()
                .gap_2()
                .child(
                    div()
                        .id("actions-result-status")
                        .test_support()
                        .aria_label(status)
                        .child(components::badge(status, tone)),
                )
                .child(div().text_xs().text_color(muted()).child(format!(
                    "exit {} · {} ms",
                    outcome
                        .exit_code
                        .map(|code| code.to_string())
                        .unwrap_or_else(|| "signal".to_string()),
                    outcome.elapsed_ms
                ))),
        )
        .child(output_block(
            "stdout",
            &outcome.stdout,
            outcome.stdout_truncated,
        ))
        .child(output_block(
            "stderr",
            &outcome.stderr,
            outcome.stderr_truncated,
        ));
    components::section("Result", body).into_any_element()
}

fn output_block(label: &str, value: &str, truncated: bool) -> AnyElement {
    let mut body = div().flex().flex_col().gap_1().w_full();
    if value.is_empty() {
        body = body.child(components::note("(empty)"));
    } else {
        for line in value.lines().take(200) {
            body = body.child(div().text_xs().text_color(text()).child(line.to_string()));
        }
        if truncated || value.lines().count() > 200 {
            body = body.child(components::note(
                "Output is bounded/truncated; the complete result remains in the CLI-owned artifact.",
            ));
        }
    }
    div()
        .id(format!("actions-output-{label}"))
        .test_support()
        .w_full()
        .child(components::section(label, body))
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

#[cfg(test)]
mod tests {
    use super::{ActionMode, ActionsWorkspace, parse_symbols};

    #[test]
    fn direction_and_mode_start_explicit() {
        let actions = ActionsWorkspace::new();
        assert_eq!(actions.direction, "UP");
        assert_eq!(actions.mode, ActionMode::Watchlist);
        assert!(!actions.universe);
        assert!(actions.running.is_none());
        assert!(actions.outcome.is_none());
    }

    #[test]
    fn symbols_are_uppercased_split_and_kept_in_order() {
        assert_eq!(
            parse_symbols(" reliance, POLICYBZR\nABB "),
            vec![
                "RELIANCE".to_string(),
                "POLICYBZR".to_string(),
                "ABB".to_string()
            ]
        );
        assert!(parse_symbols(" , \n").is_empty());
    }
}
