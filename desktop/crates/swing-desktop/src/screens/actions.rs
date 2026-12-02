//! Bounded, read-only coverage and query launcher. The CLI owns every fact;
//! this screen only passes a fixed argument vector and displays the bounded
//! result with its exact command provenance.

use crate::app::AppState;
use crate::components;
use crate::components::Tone;
use crate::runner;
use crate::theme::*;
use gpui_kit::TestSupportExt as _;
use gpui_kit::component::input::{Input, InputState};
use gpui_kit::prelude::*;
use gpui_kit::{AnyElement, FontWeight, Window, div, px};
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::sync::atomic::AtomicBool;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum ActionMode {
    Coverage,
    Query,
}

impl ActionMode {
    pub fn label(self) -> &'static str {
        match self {
            Self::Coverage => "Coverage",
            Self::Query => "Query",
        }
    }

    pub fn key(self) -> &'static str {
        match self {
            Self::Coverage => "coverage",
            Self::Query => "query",
        }
    }
}

/// Exact command identity shown to the owner. Private paths are redacted at
/// construction time so the running and result panels cannot leak them.
#[derive(Clone, Debug, Eq, PartialEq)]
pub struct ActionCommand {
    pub label: String,
    pub executable: String,
    pub arguments: Vec<String>,
}

impl ActionCommand {
    pub fn from_plan(plan: &runner::CommandPlan, storage_root: &Path, home: Option<&Path>) -> Self {
        Self {
            label: redact_text(&plan.label, storage_root, home),
            executable: redact_text(&plan.program.display().to_string(), storage_root, home),
            arguments: plan
                .args
                .iter()
                .map(|argument| redact_text(argument, storage_root, home))
                .collect(),
        }
    }

    pub fn command_line(&self) -> String {
        self.arguments.join(" ")
    }
}

pub fn redact_text(value: &str, storage_root: &Path, home: Option<&Path>) -> String {
    let mut redacted = value.replace(&storage_root.display().to_string(), "<storage-root>");
    if let Some(home) = home {
        redacted = redacted.replace(&home.display().to_string(), "~");
    }
    redacted
}

pub fn home_directory() -> Option<PathBuf> {
    std::env::var_os("HOME").map(PathBuf::from)
}

/// Stable one-line reason for the result panel. Stdout is already displayed
/// separately, so it is not repeated here. Private paths are redacted so the
/// reason cannot leak storage or home locations that command provenance hides.
pub fn failure_reason(
    outcome: &runner::CommandOutcome,
    storage_root: &Path,
    home: Option<&Path>,
) -> String {
    if outcome.cancelled {
        return "cancelled".to_string();
    }
    if outcome.timed_out {
        return "timeout".to_string();
    }
    if outcome.success {
        return "ok".to_string();
    }
    let code = outcome
        .exit_code
        .map(|code| code.to_string())
        .unwrap_or_else(|| "signal".to_string());
    let detail = outcome
        .stderr
        .lines()
        .map(str::trim)
        .find(|line| !line.is_empty())
        .map(|line| redact_text(line, storage_root, home))
        .map(|line| line.chars().take(160).collect::<String>());
    match detail {
        Some(detail) => format!("exit {code}: {detail}"),
        None => format!("exit {code}"),
    }
}

#[derive(Clone, Debug)]
pub struct RunningAction {
    pub started_at: String,
    pub command: ActionCommand,
    pub cancel: Arc<AtomicBool>,
}

#[derive(Clone, Debug)]
pub struct ActionOutcome {
    pub command: ActionCommand,
    pub success: bool,
    pub cancelled: bool,
    pub timed_out: bool,
    pub exit_code: Option<i32>,
    pub elapsed_ms: u128,
    pub stdout: String,
    pub stderr: String,
    pub stdout_truncated: bool,
    pub stderr_truncated: bool,
    pub failure_reason: String,
}

pub struct ActionsWorkspace {
    pub mode: ActionMode,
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
            mode: ActionMode::Coverage,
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
        state.actions.fields_input = Some(cx.new(|cx| {
            InputState::new(window, cx)
                .placeholder("ts,open,high,low,close,volume")
                .default_value("ts,open,high,low,close,volume")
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
    root = root.child(range_form(state, cx));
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
            "Read-only coverage and query over retained data. The CLI owns the result; no provider call or research calculation is made here.",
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
        .children([ActionMode::Coverage, ActionMode::Query].map(|mode| {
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
                    state.actions.outcome = None;
                    state.actions.message = None;
                    cx.notify();
                }))
        }))
        .into_any_element()
}

fn range_form(state: &AppState, cx: &mut Context<AppState>) -> AnyElement {
    let query = state.actions.mode == ActionMode::Query;
    let command = if query { "query" } else { "coverage" };
    let note = if query {
        "Fixed command: market-data query --segment NSE_EQ --from YYYY-MM-DD --to YYYY-MM-DD --storage-root ROOT --output json (--symbols LIST | --universe nifty50-current) --timeframe TF --fields FIELDS --max-rows N"
    } else {
        "Fixed command: market-data coverage --segment NSE_EQ --from YYYY-MM-DD --to YYYY-MM-DD --storage-root ROOT --output json (--symbols LIST | --universe nifty50-current)"
    };
    let mut form = div()
        .flex()
        .flex_col()
        .gap_3()
        .w_full()
        .child(components::note(note))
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
                        "Fields (canonical order)",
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
    form = form.child(message(state.actions.message.clone()));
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
            .flex_col()
            .gap_3()
            .w_full()
            .child(command_details("actions-running-command", &running.command))
            .child(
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
            ),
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
        .child(command_details("actions-result-command", &outcome.command))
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
        .child(
            div()
                .id("actions-result-reason")
                .test_support()
                .aria_label(outcome.failure_reason.clone())
                .text_xs()
                .text_color(muted())
                .child(format!("Reason: {}", outcome.failure_reason)),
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

fn command_details(id: &'static str, command: &ActionCommand) -> AnyElement {
    div()
        .id(id)
        .test_support()
        .aria_label(format!(
            "{} | {} | {}",
            command.label,
            command.executable,
            command.command_line()
        ))
        .flex()
        .flex_col()
        .gap_1()
        .w_full()
        .child(
            div()
                .text_xs()
                .font_weight(FontWeight::BOLD)
                .text_color(text())
                .child(command.label.clone()),
        )
        .child(
            div()
                .text_xs()
                .text_color(muted())
                .child(format!("Executable: {}", command.executable)),
        )
        .child(
            div()
                .text_xs()
                .text_color(muted())
                .child(format!("Arguments: {}", command.command_line())),
        )
        .into_any_element()
}

fn output_block(label: &str, value: &str, truncated: bool) -> AnyElement {
    let mut body = div().flex().flex_col().gap_1().w_full();
    if value.is_empty() {
        body = body.child(components::note("(empty)"));
    } else {
        for line in value.lines().take(200) {
            body = body.child(div().text_xs().text_color(text()).child(line.to_string()));
        }
        let total_lines = value.lines().count();
        let note = if truncated {
            "The capture limit was reached; the desktop does not retain the omitted bytes."
                .to_string()
        } else if total_lines > 200 {
            format!(
                "Showing the first 200 of {total_lines} lines; the bounded captured output is retained only for this run and is not written to disk."
            )
        } else {
            String::new()
        };
        if !note.is_empty() {
            body = body.child(
                div()
                    .id(format!("actions-truncated-{label}"))
                    .test_support()
                    .aria_label(note.clone())
                    .w_full()
                    .child(components::note(&note)),
            );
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
    use super::{
        ActionCommand, ActionMode, ActionsWorkspace, failure_reason, parse_symbols, redact_text,
    };
    use std::path::{Path, PathBuf};

    #[test]
    fn mode_starts_on_coverage_and_state_is_idle() {
        let actions = ActionsWorkspace::new();
        assert_eq!(actions.mode, ActionMode::Coverage);
        assert!(!actions.universe);
        assert!(actions.running.is_none());
        assert!(actions.outcome.is_none());
    }

    #[test]
    fn symbols_are_uppercased_split_and_kept_in_order() {
        assert_eq!(
            parse_symbols(" reliance, POLICYBZR\nTCS "),
            vec![
                "RELIANCE".to_string(),
                "POLICYBZR".to_string(),
                "TCS".to_string()
            ]
        );
        assert!(parse_symbols(" , \n").is_empty());
    }

    #[test]
    fn private_paths_are_redacted_from_command_provenance() {
        let storage_root = Path::new("/home/owner/private-data");
        let home = Path::new("/home/owner");
        let plan = crate::runner::CommandPlan {
            program: PathBuf::from("/home/owner/.venv/bin/market-data"),
            args: vec![
                "coverage".to_string(),
                "--storage-root".to_string(),
                storage_root.display().to_string(),
                "--symbols".to_string(),
                "TCS,INFY".to_string(),
            ],
            cwd: PathBuf::from("/home/owner/repo"),
            label: "Coverage 2026-11-01..2026-11-30".to_string(),
            environment: Vec::new(),
        };
        let command = ActionCommand::from_plan(&plan, storage_root, Some(home));
        let rendered = format!(
            "{} {} {}",
            command.label,
            command.executable,
            command.command_line()
        );
        assert!(rendered.contains("<storage-root>"), "{rendered}");
        assert!(rendered.contains("~/.venv/bin/market-data"), "{rendered}");
        assert!(!rendered.contains("/home/owner"), "{rendered}");
        assert_eq!(
            redact_text("/home/owner/private-data/x", storage_root, Some(home)),
            "<storage-root>/x"
        );
    }

    #[test]
    fn failure_reason_is_one_line_redacts_paths_and_does_not_repeat_stdout() {
        let storage_root = Path::new("/home/owner/private-data");
        let home = Path::new("/home/owner");
        let outcome = crate::runner::CommandOutcome {
            exit_code: Some(4),
            success: false,
            cancelled: false,
            timed_out: false,
            elapsed_ms: 1,
            stdout: "{\"command\":\"coverage\"}".to_string(),
            stderr: String::new(),
            stdout_truncated: false,
            stderr_truncated: false,
        };
        assert_eq!(failure_reason(&outcome, storage_root, Some(home)), "exit 4");
        let with_stderr = crate::runner::CommandOutcome {
            stderr: "request_invalid\n".to_string(),
            exit_code: Some(2),
            ..outcome.clone()
        };
        assert_eq!(
            failure_reason(&with_stderr, storage_root, Some(home)),
            "exit 2: request_invalid"
        );
        let with_path = crate::runner::CommandOutcome {
            stderr: "open /home/owner/private-data/duckdb: permission denied\n".to_string(),
            exit_code: Some(1),
            ..outcome
        };
        let reason = failure_reason(&with_path, storage_root, Some(home));
        assert_eq!(
            reason,
            "exit 1: open <storage-root>/duckdb: permission denied"
        );
        assert!(!reason.contains("/home/owner"), "{reason}");
    }
}
