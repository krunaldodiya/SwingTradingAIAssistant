use crate::components;
use crate::runner::{self, RunnerConfig};
use crate::screens;
use crate::screens::actions::{
    self, ActionCommand, ActionOutcome, ActionsWorkspace, RunningAction,
};
use crate::screens::daily::{self, DailyView, RunState};
use crate::theme::*;
use gpui_kit::TestSupportExt as _;
use gpui_kit::component::input::InputState;
use gpui_kit::component::scroll::{ScrollableElement, Scrollbar, ScrollbarAxis, ScrollbarMode};
use gpui_kit::component::{Icon, IconName, Sizable as _};
use gpui_kit::prelude::*;
use gpui_kit::{FontWeight, ScrollHandle, Window, div, point, px};
use std::path::PathBuf;
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use swing_core::export::{
    ExportError, ExportFormat, ExportOptions, ensure_export_directory, write_export,
};
use swing_core::{ReaderOptions, SessionView, StorageRoot};

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum Screen {
    Home,
    Daily,
    Actions,
    Dashboard,
    Stock(String),
    Report,
}

pub struct AppState {
    pub configured_root: PathBuf,
    pub root: Option<StorageRoot>,
    pub sessions: Vec<String>,
    pub session: Option<SessionView>,
    pub screen: Screen,
    pub error: Option<String>,
    pub notice: Option<String>,
    pub export_dir: PathBuf,
    pub export_message: Option<(bool, String)>,
    pub pending_overwrite: Option<(ExportFormat, String)>,
    pub main_scroll: ScrollHandle,
    pub daily: daily::DailyWorkspace,
    pub actions: ActionsWorkspace,
    pub runner: RunnerConfig,
    pub watchlist_input: Option<gpui_kit::Entity<InputState>>,
    pub custom_input: Option<gpui_kit::Entity<InputState>>,
}

impl AppState {
    pub fn new(initial_symbol: Option<String>, cx: &mut Context<Self>) -> Self {
        Self::with_paths(
            storage_root_path(),
            export_dir_path(),
            swing_core::config::config_dir(),
            initial_symbol,
            cx,
        )
    }

    pub fn with_paths(
        configured_root: PathBuf,
        export_dir: PathBuf,
        config_dir: PathBuf,
        initial_symbol: Option<String>,
        _cx: &mut Context<Self>,
    ) -> Self {
        let daily = daily::DailyWorkspace::new(&configured_root, &config_dir);
        let mut state = Self {
            configured_root,
            root: None,
            sessions: Vec::new(),
            session: None,
            screen: Screen::Home,
            error: None,
            notice: None,
            export_dir,
            export_message: None,
            pending_overwrite: None,
            main_scroll: ScrollHandle::new(),
            daily,
            actions: ActionsWorkspace::new(),
            runner: RunnerConfig::from_env(),
            watchlist_input: None,
            custom_input: None,
        };
        state.refresh_inner();
        if let Some(symbol) = initial_symbol {
            state.screen = Screen::Stock(symbol);
        }
        state
    }

    fn storage_path(&self) -> PathBuf {
        self.root
            .as_ref()
            .map(|root| root.path().to_path_buf())
            .unwrap_or_else(|| self.configured_root.clone())
    }

    fn refresh_inner(&mut self) {
        self.error = None;
        self.notice = None;
        self.pending_overwrite = None;
        let path = self.storage_path();
        self.daily.refresh(&path);
        let root = match StorageRoot::open(&path) {
            Ok(root) => root,
            Err(error) => {
                self.error = Some(format!(
                    "Could not open the storage root {}: {error}\n\nSet SWING_DESKTOP_STORAGE_ROOT to the owner-private data directory.",
                    path.display()
                ));
                self.root = None;
                self.sessions.clear();
                self.session = None;
                return;
            }
        };

        match root.sessions() {
            Ok(sessions) => {
                self.sessions = sessions;
                self.root = Some(root);
                match self.sessions.first().cloned() {
                    Some(session) => self.load_session_inner(&session),
                    None => {
                        self.session = None;
                        self.notice = Some("No retained sessions found in daily-scan.".to_string());
                    }
                }
            }
            Err(error) => {
                self.root = Some(root);
                self.sessions.clear();
                self.session = None;
                self.error = Some(format!("Could not list retained sessions: {error}"));
            }
        }
    }

    fn load_session_inner(&mut self, session: &str) {
        let Some(root) = &self.root else {
            self.error = Some("Storage root is unavailable.".to_string());
            return;
        };
        match root.load_session(session, &ReaderOptions::default()) {
            Ok(view) => {
                self.session = Some(view);
                self.error = None;
                self.notice = None;
            }
            Err(error) => {
                self.session = None;
                self.error = Some(format!("Could not load session {session}: {error}"));
            }
        }
    }

    pub fn refresh(&mut self, cx: &mut Context<Self>) {
        self.refresh_inner();
        self.export_message = None;
        cx.notify();
    }

    pub fn sidebar_selected(&self, session: &str) -> bool {
        if self.screen == Screen::Home {
            false
        } else if self.screen == Screen::Daily {
            self.daily.day == session
        } else if self.screen == Screen::Actions {
            false
        } else {
            self.session
                .as_ref()
                .is_some_and(|view| view.session == session)
        }
    }

    pub fn select_session(&mut self, session: String, cx: &mut Context<Self>) {
        let has_scan = self.sessions.iter().any(|known| known == &session);
        let path = self.storage_path();
        self.daily.day = session.clone();
        self.daily.refresh(&path);
        if has_scan {
            self.load_session_inner(&session);
            if self.screen != Screen::Report {
                self.screen = Screen::Dashboard;
            }
        } else {
            // Today can be selected before its regular scan exists. Keep
            // Reports open when the owner is reading reports; otherwise show
            // the Daily workspace so available pre-market and locked-view
            // states remain visible. A failed storage root must keep its
            // diagnostic, not be replaced by this benign notice.
            self.session = None;
            if self.error.is_none() {
                self.notice = Some(format!(
                    "No retained scan for {session}; the Daily research view is available."
                ));
            } else {
                // Keep a failed root, discovery or load diagnostic visible.
                self.notice = None;
            }
            if self.screen != Screen::Report {
                self.screen = Screen::Daily;
            }
        }
        self.export_message = None;
        self.pending_overwrite = None;
        cx.notify();
    }

    pub fn select_stock(&mut self, symbol: String, cx: &mut Context<Self>) {
        self.screen = Screen::Stock(symbol);
        self.export_message = None;
        self.pending_overwrite = None;
        cx.notify();
    }

    pub fn show_home(&mut self, cx: &mut Context<Self>) {
        // Home is the latest completed-session overview. Rediscover retained
        // sessions so a newly generated scan is visible without a manual
        // Refresh, and so a selected older session is never presented as the
        // latest one.
        self.refresh_inner();
        self.screen = Screen::Home;
        self.pending_overwrite = None;
        cx.notify();
    }

    pub fn show_daily(&mut self, cx: &mut Context<Self>) {
        self.screen = Screen::Daily;
        self.daily.refresh(&self.storage_path());
        self.pending_overwrite = None;
        cx.notify();
    }

    pub fn show_dashboard(&mut self, cx: &mut Context<Self>) {
        self.screen = Screen::Dashboard;
        self.pending_overwrite = None;
        cx.notify();
    }

    pub fn show_report(&mut self, cx: &mut Context<Self>) {
        self.screen = Screen::Report;
        self.pending_overwrite = None;
        cx.notify();
    }

    pub fn show_actions(&mut self, cx: &mut Context<Self>) {
        self.screen = Screen::Actions;
        self.pending_overwrite = None;
        cx.notify();
    }

    fn read_action_input(
        &self,
        input: &Option<gpui_kit::Entity<InputState>>,
        cx: &Context<Self>,
    ) -> String {
        input
            .as_ref()
            .map(|input| input.read(cx).value().trim().to_string())
            .unwrap_or_default()
    }

    fn action_selection(&self, cx: &Context<Self>) -> runner::ReadSelection {
        if self.actions.universe {
            runner::ReadSelection::UniverseNifty50Current
        } else {
            runner::ReadSelection::Symbols(actions::parse_symbols(
                &self.read_action_input(&self.actions.selection_input, cx),
            ))
        }
    }

    fn start_action(
        &mut self,
        plan: Result<runner::CommandPlan, runner::RunnerError>,
        cx: &mut Context<Self>,
    ) {
        if let Some(running) = &self.actions.running {
            running.cancel.store(true, Ordering::Relaxed);
            self.actions.message =
                Some("A command is already running; it was asked to cancel.".to_string());
            cx.notify();
            return;
        }
        let storage_root = self.runner.storage_root.clone();
        let home = actions::home_directory();
        self.actions.outcome = None;
        let plan = match plan {
            Ok(plan) => plan,
            Err(error) => {
                self.actions.message = Some(format!(
                    "Command was not started: {}",
                    actions::redact_text(&error.to_string(), &storage_root, home.as_deref())
                ));
                cx.notify();
                return;
            }
        };
        let command = ActionCommand::from_plan(&plan, &storage_root, home.as_deref());
        let started = daily::now_rfc3339();
        let cancel = Arc::new(AtomicBool::new(false));
        self.actions.running = Some(RunningAction {
            started_at: started,
            command: command.clone(),
            cancel: cancel.clone(),
        });
        self.actions.message = None;
        cx.spawn(async move |this, cx| {
            let outcome = cx
                .background_executor()
                .spawn(async move { runner::run_plan(&plan, cancel) })
                .await;
            if let Some(this) = this.upgrade() {
                this.update(cx, |state, cx| {
                    state.actions.running = None;
                    state.actions.outcome = Some(match outcome {
                        Ok(outcome) => {
                            let failure_reason =
                                actions::failure_reason(&outcome, &storage_root, home.as_deref());
                            ActionOutcome {
                                command: command.clone(),
                                success: outcome.success,
                                cancelled: outcome.cancelled,
                                timed_out: outcome.timed_out,
                                exit_code: outcome.exit_code,
                                elapsed_ms: outcome.elapsed_ms,
                                stdout: actions::redact_text(
                                    &outcome.stdout,
                                    &storage_root,
                                    home.as_deref(),
                                ),
                                stderr: actions::redact_text(
                                    &outcome.stderr,
                                    &storage_root,
                                    home.as_deref(),
                                ),
                                stdout_truncated: outcome.stdout_truncated,
                                stderr_truncated: outcome.stderr_truncated,
                                failure_reason,
                            }
                        }
                        Err(error) => {
                            let message = actions::redact_text(
                                &error.to_string(),
                                &storage_root,
                                home.as_deref(),
                            );
                            ActionOutcome {
                                command: command.clone(),
                                success: false,
                                cancelled: false,
                                timed_out: false,
                                exit_code: None,
                                elapsed_ms: 0,
                                stdout: String::new(),
                                stderr: message.clone(),
                                stdout_truncated: false,
                                stderr_truncated: false,
                                failure_reason: message,
                            }
                        }
                    });
                    cx.notify();
                });
            }
        })
        .detach();
        cx.notify();
    }

    pub fn actions_run_coverage(&mut self, cx: &mut Context<Self>) {
        let segment = self.read_action_input(&self.actions.segment_input, cx);
        let from = self.read_action_input(&self.actions.from_input, cx);
        let to = self.read_action_input(&self.actions.to_input, cx);
        let selection = self.action_selection(cx);
        let plan = runner::plan_coverage(&self.runner, &segment, &from, &to, &selection);
        self.start_action(plan, cx);
    }

    pub fn actions_run_query(&mut self, cx: &mut Context<Self>) {
        let segment = self.read_action_input(&self.actions.segment_input, cx);
        let from = self.read_action_input(&self.actions.from_input, cx);
        let to = self.read_action_input(&self.actions.to_input, cx);
        let selection = self.action_selection(cx);
        let timeframe = self.read_action_input(&self.actions.timeframe_input, cx);
        let fields = self.read_action_input(&self.actions.fields_input, cx);
        let max_rows = self.read_action_input(&self.actions.max_rows_input, cx);
        let plan = runner::plan_query(
            &self.runner,
            &runner::QuerySpec {
                segment: &segment,
                from: &from,
                to: &to,
                selection: &selection,
                timeframe: &timeframe,
                fields: &fields,
                max_rows: &max_rows,
            },
        );
        self.start_action(plan, cx);
    }

    pub fn actions_cancel(&mut self, cx: &mut Context<Self>) {
        if let Some(running) = &self.actions.running {
            running.cancel.store(true, Ordering::Relaxed);
            self.actions.message =
                Some("Cancellation requested; the process tree will be terminated.".to_string());
        }
        cx.notify();
    }

    pub fn daily_select_view(&mut self, view: DailyView, cx: &mut Context<Self>) {
        self.daily.view = view;
        cx.notify();
    }

    pub fn daily_shift_day(&mut self, delta: i64, cx: &mut Context<Self>) {
        self.daily.day = daily::shift_day(&self.daily.day, delta);
        let path = self.storage_path();
        self.daily.refresh(&path);
        cx.notify();
    }

    pub fn daily_today(&mut self, cx: &mut Context<Self>) {
        self.daily.day = daily::today_ist();
        let path = self.storage_path();
        self.daily.refresh(&path);
        cx.notify();
    }

    pub fn daily_generate(&mut self, view: DailyView, cx: &mut Context<Self>) {
        if self.daily.running.is_some() {
            self.daily.history_message =
                Some("Another research command is already running.".to_string());
            cx.notify();
            return;
        }
        if let Some(reason) = self.daily.generation_block_reason(view) {
            self.daily.history_message = Some(reason);
            cx.notify();
            return;
        }
        if view == DailyView::Custom
            && let Some(input) = &self.custom_input
        {
            self.daily.custom_symbol = input.read(cx).value().trim().to_ascii_uppercase();
        }
        let plan = match daily::plan_for(
            &self.runner,
            view,
            &self.daily.day,
            &self.daily.custom_symbol,
        ) {
            Ok(plan) => plan,
            Err(error) => {
                let started = daily::now_rfc3339();
                self.daily.history_message = Some(format!("Command was not started: {error}"));
                let status = self.daily.statuses.entry(view).or_default();
                status.state = RunState::Failed;
                status.reason = Some(error.to_string());
                let id = self
                    .daily
                    .push_history(view, RunState::Failed, &started, "not-started");
                self.daily.complete_history(
                    id,
                    RunState::Failed,
                    &started,
                    None,
                    None,
                    Some(error.to_string()),
                    None,
                );
                cx.notify();
                return;
            }
        };
        let started = daily::now_rfc3339();
        let cancel = Arc::new(AtomicBool::new(false));
        self.daily
            .set_running(view, started.clone(), cancel.clone());
        let history_id =
            self.daily
                .push_history(view, RunState::Queued, &started, &plan.executable_name());
        let display = plan.display();
        self.daily.history_message = Some(format!("Running: {display}"));
        cx.spawn(async move |this, cx| {
            let outcome = cx
                .background_executor()
                .spawn(async move { runner::run_plan(&plan, cancel) })
                .await;
            if let Some(this) = this.upgrade() {
                this.update(cx, |state, cx| match outcome {
                    Ok(outcome) => state.daily_finished(view, history_id, outcome, cx),
                    Err(error) => state.daily_finished(
                        view,
                        history_id,
                        runner::CommandOutcome {
                            exit_code: None,
                            success: false,
                            cancelled: false,
                            timed_out: false,
                            elapsed_ms: 0,
                            stdout: String::new(),
                            stderr: error.to_string(),
                            stdout_truncated: false,
                            stderr_truncated: false,
                        },
                        cx,
                    ),
                });
            }
        })
        .detach();
        cx.notify();
    }

    fn daily_finished(
        &mut self,
        view: DailyView,
        history_id: u64,
        outcome: runner::CommandOutcome,
        cx: &mut Context<Self>,
    ) {
        let finished = daily::now_rfc3339();
        let storage_root = self.storage_path();
        let (state, reason, artifact, source_identity) =
            self.daily
                .finish_run(view, &outcome, &finished, &storage_root);
        self.daily.complete_history(
            history_id,
            state,
            &finished,
            outcome.exit_code,
            artifact,
            reason.clone(),
            source_identity,
        );
        self.daily.history_message = Some(if outcome.success {
            format!("{} finished in {} ms", view.label(), outcome.elapsed_ms)
        } else {
            let reason = actions::redact_text(
                &outcome.failure_reason(),
                &storage_root,
                actions::home_directory().as_deref(),
            );
            format!("{} failed: {}", view.label(), reason)
        });
        cx.notify();
    }

    pub fn daily_cancel(&mut self, view: DailyView, cx: &mut Context<Self>) {
        if let Some(running) = &self.daily.running
            && running.view == view
        {
            running.cancel.store(true, Ordering::Relaxed);
            self.daily.history_message =
                Some("Cancellation requested; the process tree will be terminated.".to_string());
        }
        cx.notify();
    }

    pub fn daily_add_watchlist(&mut self, window: &mut Window, cx: &mut Context<Self>) {
        let Some(input) = self.watchlist_input.clone() else {
            return;
        };
        let symbol = input.read(cx).value().trim().to_string();
        if symbol.is_empty() {
            self.daily.watchlist_message = Some((false, "Enter an NSE symbol.".to_string()));
            cx.notify();
            return;
        }
        let updated = daily::now_rfc3339();
        if self.daily.add_watchlist(&symbol, &updated) {
            input.update(cx, |state, cx| state.set_value("", window, cx));
        }
        cx.notify();
    }

    pub fn daily_remove_watchlist(&mut self, symbol: String, cx: &mut Context<Self>) {
        let updated = daily::now_rfc3339();
        self.daily.remove_watchlist(&symbol, &updated);
        cx.notify();
    }

    pub fn daily_move_watchlist(&mut self, index: usize, up: bool, cx: &mut Context<Self>) {
        let updated = daily::now_rfc3339();
        self.daily.move_watchlist(index, up, &updated);
        cx.notify();
    }

    pub fn daily_refresh_timers(&mut self, cx: &mut Context<Self>) {
        self.daily.refresh_timers();
        cx.notify();
    }

    pub fn daily_install_timers(&mut self, cx: &mut Context<Self>) {
        if self.daily.install_running {
            return;
        }
        if !self.daily.pending_install {
            self.daily.pending_install = true;
            self.daily.timer_message = Some(
                "Click again to confirm installing or refreshing the repository-owned timer units."
                    .to_string(),
            );
            cx.notify();
            return;
        }
        self.daily.pending_install = false;
        let plan = match runner::plan_install_timers(&self.runner) {
            Ok(plan) => plan,
            Err(error) => {
                self.daily.timer_message = Some(format!("Installer was not started: {error}"));
                cx.notify();
                return;
            }
        };
        self.daily.install_running = true;
        self.daily.timer_message = Some("Installing timers…".to_string());
        cx.spawn(async move |this, cx| {
            let outcome = cx
                .background_executor()
                .spawn(async move { runner::run_plan(&plan, Arc::new(AtomicBool::new(false))) })
                .await;
            if let Some(this) = this.upgrade() {
                this.update(cx, |state, cx| {
                    state.daily.install_running = false;
                    let storage_root = state.storage_path();
                    let home = actions::home_directory();
                    state.daily.timer_message = Some(match outcome {
                        Ok(outcome) if outcome.success => {
                            "Installer finished; timer status refreshed.".to_string()
                        }
                        Ok(outcome) => format!(
                            "Installer failed: {}",
                            actions::redact_text(
                                &outcome.failure_reason(),
                                &storage_root,
                                home.as_deref(),
                            )
                        ),
                        Err(error) => format!(
                            "Installer failed: {}",
                            actions::redact_text(
                                &error.to_string(),
                                &storage_root,
                                home.as_deref()
                            )
                        ),
                    });
                    state.daily.refresh_timers();
                    cx.notify();
                });
            }
        })
        .detach();
        cx.notify();
    }

    pub fn export(&mut self, format: ExportFormat, cx: &mut Context<Self>) {
        let Some(session) = self.session.clone() else {
            self.export_message = Some((false, "No session is loaded.".to_string()));
            cx.notify();
            return;
        };
        if let Err(error) = ensure_export_directory(&self.export_dir) {
            self.export_message = Some((
                false,
                format!(
                    "Export directory {} is not usable: {error}",
                    self.export_dir.display()
                ),
            ));
            cx.notify();
            return;
        }
        let generated_at = now_rfc3339();
        let session_key = session.session.clone();
        let overwrite = overwrite_is_confirmed(&self.pending_overwrite, format, &session_key);
        let result = write_export(
            &session,
            format,
            &self.export_dir,
            &generated_at,
            &ExportOptions { overwrite },
        );
        match result {
            Ok(paths) => {
                self.pending_overwrite = None;
                let first = paths
                    .first()
                    .map(|path| path.display().to_string())
                    .unwrap_or_else(|| self.export_dir.display().to_string());
                self.export_message = Some((
                    true,
                    format!("Exported {} file(s). First path: {first}", paths.len()),
                ));
            }
            Err(ExportError::Exists(path)) => {
                self.pending_overwrite = Some((format, session_key));
                self.export_message = Some((
                    false,
                    format!(
                        "{path} exists. Confirm overwrite by clicking the same export button again."
                    ),
                ));
            }
            Err(error) => {
                self.pending_overwrite = None;
                self.export_message = Some((false, format!("Export failed: {error}")));
            }
        }
        cx.notify();
    }

    fn sidebar(&self, cx: &mut Context<Self>) -> impl IntoElement + use<> {
        let today = self.daily.today_for_ui();
        let mut sessions = self.sessions.clone();
        if !sessions.iter().any(|session| session == &today) {
            sessions.insert(0, today.clone());
        }
        let mut session_list = div().flex().flex_col().gap_1().w_full();
        for session in &sessions {
            let name = session.clone();
            let has_scan = self.sessions.iter().any(|known| known == session);
            let selected = self.sidebar_selected(session);
            let label = if has_scan { "scan" } else { "today" };
            session_list = session_list.child(
                div()
                    .id(format!("session-{session}"))
                    .test_support()
                    .flex()
                    .flex_row()
                    .items_center()
                    .justify_between()
                    .px_3()
                    .py_2()
                    .rounded_md()
                    .cursor_pointer()
                    .when(selected, |this| {
                        this.bg(surface_alt()).border_1().border_color(accent())
                    })
                    .hover(|style| style.bg(hover()))
                    .child(div().text_sm().text_color(text()).child(session.clone()))
                    .child(div().text_xs().text_color(muted()).child(label))
                    .on_click(
                        cx.listener(move |this, _, _, cx| this.select_session(name.clone(), cx)),
                    ),
            );
        }

        div()
            .id("sidebar")
            .w(px(270.))
            .flex_shrink_0()
            .h_full()
            .min_h(px(0.))
            .flex()
            .flex_col()
            .gap_4()
            .p_4()
            .bg(surface())
            .border_r_1()
            .border_color(border())
            .child(
                div()
                    .flex()
                    .flex_col()
                    .gap_1()
                    .child(
                        div()
                            .text_sm()
                            .font_weight(FontWeight::BOLD)
                            .text_color(text())
                            .child("SWING RESEARCH"),
                    )
                    .child(
                        div()
                            .text_xs()
                            .text_color(muted())
                            .child("Local research workspace"),
                    ),
            )
            .child(
                div()
                    .flex()
                    .flex_col()
                    .gap_1()
                    .w_full()
                    .child(
                        div()
                            .id("open-home")
                            .test_support()
                            .px_3()
                            .py_2()
                            .rounded_md()
                            .bg(surface_alt())
                            .border_1()
                            .border_color(if self.screen == Screen::Home {
                                accent()
                            } else {
                                border()
                            })
                            .cursor_pointer()
                            .hover(|style| style.bg(hover()))
                            .child(div().text_xs().text_color(text()).child("Home"))
                            .on_click(cx.listener(|this, _, _, cx| this.show_home(cx))),
                    )
                    .child(
                        div()
                            .id("open-daily")
                            .test_support()
                            .px_3()
                            .py_2()
                            .rounded_md()
                            .bg(surface_alt())
                            .border_1()
                            .border_color(if self.screen == Screen::Daily {
                                accent()
                            } else {
                                border()
                            })
                            .cursor_pointer()
                            .hover(|style| style.bg(hover()))
                            .child(div().text_xs().text_color(text()).child("Daily research"))
                            .on_click(cx.listener(|this, _, _, cx| this.show_daily(cx))),
                    )
                    .child(
                        div()
                            .id("open-actions")
                            .test_support()
                            .px_3()
                            .py_2()
                            .rounded_md()
                            .bg(surface_alt())
                            .border_1()
                            .border_color(if self.screen == Screen::Actions {
                                accent()
                            } else {
                                border()
                            })
                            .cursor_pointer()
                            .hover(|style| style.bg(hover()))
                            .child(div().text_xs().text_color(text()).child("Actions"))
                            .on_click(cx.listener(|this, _, _, cx| this.show_actions(cx))),
                    )
                    .child(
                        div()
                            .id("open-reports")
                            .test_support()
                            .px_3()
                            .py_2()
                            .rounded_md()
                            .bg(surface_alt())
                            .border_1()
                            .border_color(if self.screen == Screen::Report {
                                accent()
                            } else {
                                border()
                            })
                            .cursor_pointer()
                            .hover(|style| style.bg(hover()))
                            .child(div().text_xs().text_color(text()).child("Reports"))
                            .on_click(cx.listener(|this, _, _, cx| this.show_report(cx))),
                    ),
            )
            .child(
                div()
                    .flex()
                    .flex_row()
                    .gap_2()
                    .child(
                        div()
                            .id("refresh-data")
                            .test_support()
                            .flex_1()
                            .px_3()
                            .py_2()
                            .rounded_md()
                            .bg(surface_alt())
                            .cursor_pointer()
                            .hover(|style| style.bg(hover()))
                            .child(div().text_xs().text_color(text()).child("Refresh"))
                            .on_click(cx.listener(|this, _, _, cx| this.refresh(cx))),
                    )
                    .child(
                        div()
                            .id("open-report")
                            .test_support()
                            .flex_1()
                            .px_3()
                            .py_2()
                            .rounded_md()
                            .bg(surface_alt())
                            .cursor_pointer()
                            .hover(|style| style.bg(hover()))
                            .child(div().text_xs().text_color(text()).child("Report"))
                            .on_click(cx.listener(|this, _, _, cx| this.show_report(cx))),
                    ),
            )
            .child(div().flex_1().overflow_scrollbar().child(session_list))
            .child(
                div()
                    .flex()
                    .flex_col()
                    .gap_1()
                    .border_1()
                    .border_color(border())
                    .pt_3()
                    .child(div().text_xs().text_color(muted()).child("Data root"))
                    .child(
                        div()
                            .text_xs()
                            .text_color(muted())
                            .child(self.storage_path().display().to_string()),
                    ),
            )
    }

    fn topbar(&self, cx: &mut Context<Self>) -> impl IntoElement + use<> {
        let title = if self.screen == Screen::Home {
            "Research overview".to_string()
        } else if self.screen == Screen::Daily {
            format!("Daily research · {}", self.daily.day)
        } else if self.screen == Screen::Actions {
            "Actions · read-only launcher".to_string()
        } else {
            match &self.session {
                Some(session) => format!("Session {}", session.session),
                None => "No session".to_string(),
            }
        };
        div()
            .flex()
            .flex_col()
            .gap_2()
            .w_full()
            .child(
                div()
                    .flex()
                    .flex_col()
                    .gap_1()
                    .min_w(px(0.))
                    .child(
                        div()
                            .text_xs()
                            .text_color(muted())
                            .child("Deterministic research facts · no advice"),
                    )
                    .child(
                        div()
                            .text_lg()
                            .font_weight(FontWeight::BOLD)
                            .text_color(text())
                            .child(title),
                    ),
            )
            .child(
                div()
                    .flex()
                    .flex_row()
                    .flex_wrap()
                    .items_center()
                    .gap_2()
                    .w_full()
                    .when(self.screen != Screen::Dashboard, |this| {
                        this.child(
                            div()
                                .id("back-dashboard")
                                .test_support()
                                .px_3()
                                .py_2()
                                .rounded_md()
                                .bg(surface_alt())
                                .border_1()
                                .border_color(border())
                                .cursor_pointer()
                                .hover(|style| style.bg(hover()))
                                .child(div().text_xs().text_color(text()).child("Dashboard"))
                                .on_click(cx.listener(|this, _, _, cx| this.show_dashboard(cx))),
                        )
                    })
                    .child(export_button(
                        "export-json",
                        "Export JSON",
                        cx,
                        ExportFormat::Json,
                    ))
                    .child(export_button(
                        "export-markdown",
                        "Export Markdown",
                        cx,
                        ExportFormat::Markdown,
                    ))
                    .child(export_button(
                        "export-csv",
                        "Export CSV",
                        cx,
                        ExportFormat::Csv,
                    )),
            )
    }

    fn main(&self, cx: &mut Context<Self>, width: f32, height: f32) -> impl IntoElement + use<> {
        let content: gpui_kit::AnyElement = match &self.screen {
            Screen::Home => screens::home::render(self, cx).into_any_element(),
            Screen::Daily => screens::daily::render(self, cx).into_any_element(),
            Screen::Actions => screens::actions::render(self, cx).into_any_element(),
            Screen::Dashboard => screens::dashboard::render(self, cx).into_any_element(),
            Screen::Stock(symbol) => screens::stock::render(self, symbol, cx).into_any_element(),
            Screen::Report => screens::report::render(self, cx).into_any_element(),
        };

        div()
            .w(px(width))
            .h(px(height))
            .flex_shrink_0()
            .min_w(px(0.))
            .min_h(px(0.))
            .relative()
            .child(
                div()
                    .id("main-scroll")
                    .size_full()
                    .track_scroll(&self.main_scroll)
                    .overflow_y_scroll()
                    .flex()
                    .flex_col()
                    .gap_4()
                    .p_6()
                    .child(div().flex_shrink_0().w_full().child(self.topbar(cx)))
                    .when(self.error.is_some(), |this| {
                        this.child(components::error_panel(
                            self.error.as_deref().unwrap_or_default(),
                        ))
                    })
                    .when(self.notice.is_some(), |this| {
                        this.child(components::warning_panel(
                            self.notice.as_deref().unwrap_or_default(),
                        ))
                    })
                    .when(self.export_message.is_some(), |this| {
                        let (ok, message) = self
                            .export_message
                            .clone()
                            .unwrap_or((false, String::new()));
                        if ok {
                            this.child(components::section(
                                "Export",
                                div().text_sm().text_color(pass_fg()).child(message),
                            ))
                        } else {
                            this.child(components::error_panel(&message))
                        }
                    })
                    .child(div().flex_shrink_0().w_full().child(content)),
            )
            .child(
                div().absolute().inset_0().child(
                    Scrollbar::new(&self.main_scroll)
                        .axis(ScrollbarAxis::Vertical)
                        .mode(ScrollbarMode::Always)
                        .viewport_from_layout(),
                ),
            )
            .child(
                div()
                    .absolute()
                    .right(px(18.))
                    .bottom(px(64.))
                    .flex()
                    .flex_col()
                    .gap_1()
                    .child(
                        div()
                            .id("scroll-up")
                            .test_support()
                            .w(px(34.))
                            .h(px(30.))
                            .flex()
                            .items_center()
                            .justify_center()
                            .rounded_md()
                            .bg(surface_alt())
                            .border_1()
                            .border_color(border())
                            .cursor_pointer()
                            .hover(|style| style.bg(hover()))
                            .child(div().text_sm().text_color(text()).child("↑"))
                            .on_click(cx.listener(|this, _, _, cx| {
                                let offset = this.main_scroll.offset();
                                let y = (offset.y + px(240.)).min(px(0.));
                                this.main_scroll.set_offset(point(offset.x, y));
                                cx.notify();
                            })),
                    )
                    .child(
                        div()
                            .id("scroll-down")
                            .test_support()
                            .w(px(34.))
                            .h(px(30.))
                            .flex()
                            .items_center()
                            .justify_center()
                            .rounded_md()
                            .bg(surface_alt())
                            .border_1()
                            .border_color(border())
                            .cursor_pointer()
                            .hover(|style| style.bg(hover()))
                            .child(div().text_sm().text_color(text()).child("↓"))
                            .on_click(cx.listener(|this, _, _, cx| {
                                let offset = this.main_scroll.offset();
                                let max = this.main_scroll.max_offset();
                                let y = (offset.y - px(240.)).max(-max.y);
                                this.main_scroll.set_offset(point(offset.x, y));
                                cx.notify();
                            })),
                    ),
            )
    }
}

fn overwrite_is_confirmed(
    pending: &Option<(ExportFormat, String)>,
    format: ExportFormat,
    session: &str,
) -> bool {
    pending
        .as_ref()
        .is_some_and(|(pending_format, pending_session)| {
            *pending_format == format && pending_session == session
        })
}

fn export_button(
    id: &'static str,
    label: &str,
    cx: &mut Context<AppState>,
    format: ExportFormat,
) -> impl IntoElement + use<> {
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
        .child(div().text_xs().text_color(text()).child(label.to_string()))
        .on_click(cx.listener(move |this, _, _, cx| this.export(format, cx)))
}

impl Render for AppState {
    fn render(&mut self, window: &mut Window, cx: &mut Context<Self>) -> impl IntoElement {
        daily::ensure_inputs(self, window, cx);
        actions::ensure_inputs(self, window, cx);
        let sidebar = self.sidebar(cx);
        let viewport_width: f32 = window.viewport_size().width.into();
        let viewport_height: f32 = window.viewport_size().height.into();
        let main_width = (viewport_width - 294.0).max(0.0);
        let main_height = (viewport_height - 34.0).max(0.0);
        let main = self.main(cx, main_width, main_height);
        div()
            .id("app-root")
            .size_full()
            .flex()
            .flex_col()
            .bg(bg())
            .text_color(text())
            .child(
                div()
                    .id("custom-titlebar")
                    .h(px(34.))
                    .w_full()
                    .flex_shrink_0()
                    .flex()
                    .flex_row()
                    .items_center()
                    .px_2()
                    .bg(bg())
                    .child(div().w(px(138.)).flex_shrink_0())
                    .child(
                        div()
                            .flex_1()
                            .flex()
                            .justify_center()
                            .on_mouse_down(
                                gpui_kit::MouseButton::Left,
                                cx.listener(|_, _, window, _| window.start_window_move()),
                            )
                            .child(
                                div()
                                    .text_xs()
                                    .text_color(muted())
                                    .child("Swing Research · facts, not advice"),
                            ),
                    )
                    .child(
                        div()
                            .flex()
                            .flex_row()
                            .items_center()
                            .justify_end()
                            .w(px(138.))
                            .flex_shrink_0()
                            .child(
                                div()
                                    .id("window-minimize")
                                    .test_support()
                                    .w(px(46.))
                                    .h(px(34.))
                                    .flex()
                                    .items_center()
                                    .justify_center()
                                    .cursor_pointer()
                                    .hover(|style| style.bg(hover()))
                                    .child(Icon::new(IconName::Minus).small().text_color(muted()))
                                    .on_click(
                                        cx.listener(|_, _, window, _| window.minimize_window()),
                                    ),
                            )
                            .child(
                                div()
                                    .id("window-maximize")
                                    .test_support()
                                    .w(px(46.))
                                    .h(px(34.))
                                    .flex()
                                    .items_center()
                                    .justify_center()
                                    .cursor_pointer()
                                    .hover(|style| style.bg(hover()))
                                    .child(Icon::new(IconName::Square).small().text_color(muted()))
                                    .on_click(cx.listener(|_, _, window, _| window.zoom_window())),
                            )
                            .child(
                                div()
                                    .id("window-close")
                                    .test_support()
                                    .w(px(46.))
                                    .h(px(34.))
                                    .flex()
                                    .items_center()
                                    .justify_center()
                                    .cursor_pointer()
                                    .hover(|style| style.bg(fail_bg()))
                                    .child(Icon::new(IconName::Close).small().text_color(muted()))
                                    .on_click(
                                        cx.listener(|_, _, window, _| window.remove_window()),
                                    ),
                            ),
                    ),
            )
            .child(
                div()
                    .id("app-content")
                    .flex()
                    .flex_row()
                    .flex_1()
                    .w_full()
                    .min_w(px(0.))
                    .min_h(px(0.))
                    .overflow_hidden()
                    .child(sidebar)
                    .child(main),
            )
    }
}

fn now_rfc3339() -> String {
    use time::OffsetDateTime;
    use time::format_description::well_known::Rfc3339;
    OffsetDateTime::now_utc()
        .format(&Rfc3339)
        .unwrap_or_else(|_| "1970-01-01T00:00:00Z".to_string())
}

fn home() -> PathBuf {
    std::env::var_os("HOME")
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from("."))
}

fn storage_root_path() -> PathBuf {
    std::env::var_os("SWING_DESKTOP_STORAGE_ROOT")
        .map(PathBuf::from)
        .unwrap_or_else(|| home().join("SwingTradingAIAssistantData"))
}

fn export_dir_path() -> PathBuf {
    std::env::var_os("SWING_DESKTOP_EXPORT_DIR")
        .map(PathBuf::from)
        .unwrap_or_else(|| home().join("Documents").join("SwingResearchExports"))
}

#[cfg(test)]
mod tests {
    use super::{ExportFormat, now_rfc3339, overwrite_is_confirmed};
    use time::OffsetDateTime;
    use time::format_description::well_known::Rfc3339;

    #[test]
    fn generated_timestamp_is_rfc3339() {
        let value = now_rfc3339();
        OffsetDateTime::parse(&value, &Rfc3339).expect("valid RFC 3339");
        assert!(value.ends_with('Z'));
    }

    #[test]
    fn overwrite_confirmation_is_scoped_to_format_and_session() {
        let pending = Some((ExportFormat::Json, "2026-11-30".to_string()));
        assert!(overwrite_is_confirmed(
            &pending,
            ExportFormat::Json,
            "2026-11-30"
        ));
        assert!(!overwrite_is_confirmed(
            &pending,
            ExportFormat::Csv,
            "2026-11-30"
        ));
        assert!(!overwrite_is_confirmed(
            &pending,
            ExportFormat::Json,
            "2026-11-27"
        ));
        assert!(!overwrite_is_confirmed(
            &None,
            ExportFormat::Json,
            "2026-11-30"
        ));
    }
}
