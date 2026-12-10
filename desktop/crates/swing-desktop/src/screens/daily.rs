//! Daily research workspace: four views, run states, watchlist and timers.

use crate::runner::{self, CommandOutcome, RunnerConfig, TimerStatus};
use gpui_kit::TestSupportExt as _;
use gpui_kit::component::input::{Input, InputState};
use gpui_kit::component::scroll::ScrollableElement;
use gpui_kit::prelude::*;
use gpui_kit::{AnyElement, FontWeight, Window, div, px};
use serde_json::Value;
use std::collections::BTreeMap;
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::sync::atomic::AtomicBool;
use swing_core::{
    DesktopWatchlist, RunHistory, RunRecord, SessionView, StorageRoot, WatchlistError,
    is_canonical_sha256,
};

#[derive(Clone, Copy, Debug, Eq, PartialEq, Ord, PartialOrd, Hash)]
pub enum DailyView {
    Premarket,
    MainScan,
    PostMarket,
    Custom,
}

impl DailyView {
    pub const ALL: [DailyView; 4] = [
        DailyView::Premarket,
        DailyView::MainScan,
        DailyView::PostMarket,
        DailyView::Custom,
    ];

    pub fn label(self) -> &'static str {
        match self {
            DailyView::Premarket => "Pre-market",
            DailyView::MainScan => "Main scan",
            DailyView::PostMarket => "Post-market",
            DailyView::Custom => "Custom",
        }
    }

    pub fn key(self) -> &'static str {
        match self {
            DailyView::Premarket => "premarket",
            DailyView::MainScan => "main_scan",
            DailyView::PostMarket => "post_market",
            DailyView::Custom => "custom",
        }
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum RunState {
    NotGenerated,
    Queued,
    Running,
    Generated,
    GeneratedStale,
    Failed,
    Blocked,
    SkippedNonTradingDay,
}

impl RunState {
    pub fn label(self) -> &'static str {
        match self {
            RunState::NotGenerated => "NOT_GENERATED",
            RunState::Queued => "QUEUED",
            RunState::Running => "RUNNING",
            RunState::Generated => "GENERATED",
            RunState::GeneratedStale => "GENERATED_STALE",
            RunState::Failed => "FAILED",
            RunState::Blocked => "BLOCKED",
            RunState::SkippedNonTradingDay => "SKIPPED_NON_TRADING_DAY",
        }
    }

    pub fn tone(self) -> crate::components::Tone {
        match self {
            RunState::Generated => crate::components::Tone::Pass,
            RunState::GeneratedStale => crate::components::Tone::Pending,
            RunState::Failed | RunState::Blocked => crate::components::Tone::Fail,
            RunState::SkippedNonTradingDay => crate::components::Tone::Unavailable,
            RunState::NotGenerated | RunState::Queued | RunState::Running => {
                crate::components::Tone::Info
            }
        }
    }
}

#[derive(Clone, Debug)]
pub struct ViewStatus {
    pub state: RunState,
    pub reason: Option<String>,
    pub source_session: Option<String>,
    pub generated_at: Option<String>,
    pub artifact: Option<PathBuf>,
    pub exit_code: Option<i32>,
}

impl Default for ViewStatus {
    fn default() -> Self {
        Self {
            state: RunState::NotGenerated,
            reason: None,
            source_session: None,
            generated_at: None,
            artifact: None,
            exit_code: None,
        }
    }
}

#[derive(Clone, Debug)]
pub struct RunningCommand {
    pub view: DailyView,
    pub cancel: Arc<AtomicBool>,
    pub started_at: String,
}

pub struct DailyWorkspace {
    pub day: String,
    pub view: DailyView,
    pub statuses: BTreeMap<DailyView, ViewStatus>,
    pub watchlist: DesktopWatchlist,
    pub watchlist_path: PathBuf,
    pub watchlist_message: Option<(bool, String)>,
    pub history: RunHistory,
    pub history_path: PathBuf,
    pub history_message: Option<String>,
    pub timers: Vec<TimerStatus>,
    pub timer_message: Option<String>,
    pub pending_install: bool,
    pub install_running: bool,
    pub running: Option<RunningCommand>,
    pub premarket: Option<Value>,
    pub custom_research: Option<Value>,
    pub custom_symbol: String,
    pub session: Option<SessionView>,
    pub session_error: Option<String>,
    #[cfg(test)]
    pub test_clock: Option<(String, u32)>,
}

impl DailyWorkspace {
    pub fn new(storage_root: &Path, config_dir: &Path) -> Self {
        let watchlist_path = config_dir.join("watchlist.json");
        let history_path = config_dir.join("run-history.json");
        let (watchlist, watchlist_message) = match DesktopWatchlist::load(&watchlist_path) {
            Ok(watchlist) => (watchlist, None),
            Err(error) => (
                DesktopWatchlist::new(),
                Some((false, format!("Watchlist could not be loaded: {error}"))),
            ),
        };
        let (history, history_message) = match RunHistory::load(&history_path) {
            Ok(history) => (history, None),
            Err(error) => (
                RunHistory::new(),
                Some(format!("Run history could not be loaded: {error}")),
            ),
        };
        let (timers, timer_message) = match runner::read_timer_status() {
            Ok(timers) => (timers, None),
            Err(error) => (
                Vec::new(),
                Some(format!("Timer status unavailable: {error}")),
            ),
        };
        let mut workspace = Self {
            day: today_ist(),
            view: DailyView::Premarket,
            statuses: BTreeMap::new(),
            watchlist,
            watchlist_path,
            watchlist_message,
            history,
            history_path,
            history_message,
            timers,
            timer_message,
            pending_install: false,
            install_running: false,
            running: None,
            premarket: None,
            custom_research: None,
            custom_symbol: String::new(),
            session: None,
            session_error: None,
            #[cfg(test)]
            test_clock: None,
        };
        workspace.refresh(storage_root);
        workspace
    }

    pub fn generation_block_reason(&self, view: DailyView) -> Option<String> {
        let (today, now_minutes) = self.ist_clock();
        let reason = generation_block_reason(view, &self.day, &today, now_minutes);
        let valid_scan = self
            .session
            .as_ref()
            .and_then(|session| session.scan.available())
            .is_some();
        if reason.is_none() && view == DailyView::PostMarket && self.day == today && !valid_scan {
            return Some(
                self.session_error.clone().unwrap_or_else(|| {
                    "Today's completed scan is not available yet; the regular scan runs after 16:45 IST."
                        .to_string()
                }),
            );
        }
        reason
    }

    pub fn today_for_ui(&self) -> String {
        self.ist_clock().0
    }

    fn ist_clock(&self) -> (String, u32) {
        #[cfg(test)]
        if let Some((today, minutes)) = &self.test_clock {
            return (today.clone(), *minutes);
        }
        (today_ist(), now_ist_minutes())
    }

    pub fn refresh(&mut self, storage_root: &Path) {
        let daily = storage_root.join("daily-scan");
        let desktop = daily.join("desktop");
        let desktop_unsafe = std::fs::symlink_metadata(&desktop)
            .is_ok_and(|metadata| metadata.file_type().is_symlink());
        if std::fs::symlink_metadata(&daily).is_ok_and(|metadata| metadata.file_type().is_symlink())
        {
            self.premarket = None;
            self.session = None;
            self.session_error = Some("daily-scan is a symbolic link".to_string());
            self.statuses = DailyView::ALL
                .into_iter()
                .map(|view| {
                    (
                        view,
                        ViewStatus {
                            state: RunState::Failed,
                            reason: Some("daily-scan is a symbolic link".to_string()),
                            ..ViewStatus::default()
                        },
                    )
                })
                .collect();
            return;
        }
        self.premarket = if desktop_unsafe {
            None
        } else {
            read_json_limited(
                &desktop.join(format!("premarket-{}.json", self.day)),
                4 * 1024 * 1024,
            )
        };
        let mut statuses = BTreeMap::new();
        statuses.insert(
            DailyView::Premarket,
            if desktop_unsafe {
                ViewStatus {
                    state: RunState::Failed,
                    reason: Some("desktop directory is a symbolic link".to_string()),
                    artifact: Some(desktop.join(format!("premarket-{}.json", self.day))),
                    ..ViewStatus::default()
                }
            } else {
                self.premarket_status(storage_root)
            },
        );
        statuses.insert(DailyView::MainScan, self.scan_status(storage_root));
        statuses.insert(DailyView::PostMarket, self.analysis_status(storage_root));
        let previous_custom = self
            .statuses
            .get(&DailyView::Custom)
            .cloned()
            .unwrap_or_default();
        statuses.insert(DailyView::Custom, previous_custom);
        self.statuses = statuses;
        self.session = None;
        self.session_error = None;
        let daily = storage_root
            .join("daily-scan")
            .join(format!("scan-{}.json", self.day));
        if daily.is_file() {
            match StorageRoot::open(storage_root) {
                Ok(root) => match root.load_session(&self.day, &Default::default()) {
                    Ok(session) => self.session = Some(session),
                    Err(error) => self.session_error = Some(error.to_string()),
                },
                Err(error) => self.session_error = Some(error.to_string()),
            }
        }
    }

    fn premarket_status(&self, storage_root: &Path) -> ViewStatus {
        let artifact = storage_root
            .join("daily-scan")
            .join("desktop")
            .join(format!("premarket-{}.json", self.day));
        let Some(value) = &self.premarket else {
            return ViewStatus {
                artifact: Some(artifact),
                ..ViewStatus::default()
            };
        };
        let schema = value.get("schema").and_then(Value::as_str);
        let for_session = value.get("for_session").and_then(Value::as_str);
        let as_of_session = value.get("as_of_session").and_then(Value::as_str);
        if schema != Some("premarket-brief@v1") || for_session != Some(self.day.as_str()) {
            return ViewStatus {
                state: RunState::Failed,
                reason: Some("premarket artifact identity does not match this day".to_string()),
                artifact: Some(artifact),
                ..ViewStatus::default()
            };
        }
        let status = value
            .get("status")
            .and_then(Value::as_str)
            .unwrap_or("FAILED");
        if status == "GENERATED"
            && !as_of_session.is_some_and(|session| session < self.day.as_str())
        {
            return ViewStatus {
                state: RunState::Failed,
                reason: Some("premarket source session is not before the selected day".to_string()),
                artifact: Some(artifact),
                ..ViewStatus::default()
            };
        }
        let state = match status {
            "GENERATED" => RunState::Generated,
            "BLOCKED" => RunState::Blocked,
            "SKIPPED_NON_TRADING_DAY" => RunState::SkippedNonTradingDay,
            _ => RunState::Failed,
        };
        ViewStatus {
            state,
            reason: value
                .get("reason")
                .and_then(Value::as_str)
                .map(str::to_string),
            source_session: value
                .get("as_of_session")
                .and_then(Value::as_str)
                .map(str::to_string),
            generated_at: value
                .get("generated_at")
                .and_then(Value::as_str)
                .map(str::to_string),
            artifact: Some(artifact),
            exit_code: None,
        }
    }

    fn scan_status(&self, storage_root: &Path) -> ViewStatus {
        let artifact = storage_root
            .join("daily-scan")
            .join(format!("scan-{}.json", self.day));
        if !artifact.is_file() {
            return ViewStatus {
                artifact: Some(artifact),
                ..ViewStatus::default()
            };
        }
        let Some(value) = read_json_limited(&artifact, 4 * 1024 * 1024) else {
            return ViewStatus {
                state: RunState::Failed,
                reason: Some("scan artifact is corrupt or unreadable".to_string()),
                source_session: Some(self.day.clone()),
                artifact: Some(artifact),
                ..ViewStatus::default()
            };
        };
        let schema = value.get("schema").and_then(Value::as_str);
        let supported = match schema {
            Some("scan-decision-evidence-envelope@v1") => {
                value
                    .get("scan")
                    .and_then(|scan| scan.get("schema"))
                    .and_then(Value::as_str)
                    == Some("swing-trade-scan@v3")
            }
            Some("swing-trade-scan@v3") => true,
            _ => false,
        };
        if !supported {
            return ViewStatus {
                state: RunState::Failed,
                reason: Some("scan artifact schema is unsupported".to_string()),
                source_session: Some(self.day.clone()),
                artifact: Some(artifact),
                ..ViewStatus::default()
            };
        }
        let identity = match schema {
            Some("scan-decision-evidence-envelope@v1") => value
                .get("scan")
                .and_then(|scan| scan.get("result_identity_sha256")),
            _ => value.get("result_identity_sha256"),
        }
        .and_then(Value::as_str);
        if !identity.is_some_and(is_canonical_sha256) {
            return ViewStatus {
                state: RunState::Failed,
                reason: Some("scan result identity is missing".to_string()),
                source_session: Some(self.day.clone()),
                artifact: Some(artifact),
                ..ViewStatus::default()
            };
        }
        ViewStatus {
            state: RunState::Generated,
            source_session: Some(self.day.clone()),
            artifact: Some(artifact),
            ..ViewStatus::default()
        }
    }

    fn analysis_status(&self, storage_root: &Path) -> ViewStatus {
        let scan = storage_root
            .join("daily-scan")
            .join(format!("scan-{}.json", self.day));
        let analysis = storage_root
            .join("daily-scan")
            .join(format!("analysis-{}.json", self.day));
        if analysis.is_file() {
            let Some(value) = read_json_limited(&analysis, 4 * 1024 * 1024) else {
                return ViewStatus {
                    state: RunState::Failed,
                    reason: Some("analysis artifact is corrupt or unreadable".to_string()),
                    artifact: Some(analysis),
                    ..ViewStatus::default()
                };
            };
            if value.get("schema").and_then(Value::as_str) != Some("swing-analysis@v2") {
                return ViewStatus {
                    state: RunState::Failed,
                    reason: Some("analysis artifact schema is unsupported".to_string()),
                    artifact: Some(analysis),
                    ..ViewStatus::default()
                };
            }
            if !["scan_result_identity_sha256", "report_identity_sha256"]
                .iter()
                .all(|field| {
                    value
                        .get(*field)
                        .and_then(Value::as_str)
                        .is_some_and(is_canonical_sha256)
                })
            {
                return ViewStatus {
                    state: RunState::Failed,
                    reason: Some("analysis identities are missing".to_string()),
                    artifact: Some(analysis),
                    ..ViewStatus::default()
                };
            }
            let Some(session) = value.get("latest_session").and_then(Value::as_str) else {
                return ViewStatus {
                    state: RunState::Failed,
                    reason: Some("analysis latest_session is missing".to_string()),
                    artifact: Some(analysis),
                    ..ViewStatus::default()
                };
            };
            return ViewStatus {
                state: if session == self.day {
                    RunState::Generated
                } else {
                    RunState::GeneratedStale
                },
                source_session: Some(session.to_string()),
                artifact: Some(analysis),
                ..ViewStatus::default()
            };
        }
        if scan.is_file() {
            return ViewStatus {
                state: RunState::Failed,
                reason: Some("scan is retained but analysis is missing".to_string()),
                source_session: Some(self.day.clone()),
                artifact: Some(analysis),
                ..ViewStatus::default()
            };
        }
        ViewStatus {
            artifact: Some(analysis),
            ..ViewStatus::default()
        }
    }

    pub fn status(&self, view: DailyView) -> &ViewStatus {
        self.statuses.get(&view).unwrap_or(&EMPTY_STATUS)
    }

    pub fn set_running(&mut self, view: DailyView, started_at: String, cancel: Arc<AtomicBool>) {
        let status = self.statuses.entry(view).or_default();
        status.state = RunState::Running;
        status.reason = None;
        status.exit_code = None;
        self.running = Some(RunningCommand {
            view,
            cancel,
            started_at,
        });
    }

    pub fn finish_run(
        &mut self,
        view: DailyView,
        outcome: &CommandOutcome,
        finished_at: &str,
        storage_root: &Path,
    ) -> (RunState, Option<String>, Option<PathBuf>, Option<String>) {
        let mut state = if outcome.cancelled || outcome.timed_out {
            RunState::Failed
        } else if outcome.success {
            RunState::Generated
        } else {
            match outcome.exit_code {
                Some(3) => RunState::Blocked,
                Some(4) => RunState::SkippedNonTradingDay,
                _ => RunState::Failed,
            }
        };
        let mut reason = if outcome.success {
            None
        } else {
            Some(crate::screens::actions::redact_text(
                &outcome.failure_reason(),
                storage_root,
                crate::screens::actions::home_directory().as_deref(),
            ))
        };
        if outcome.success
            && view == DailyView::Premarket
            && let Some(value) = read_json_limited(
                &storage_root
                    .join("daily-scan")
                    .join("desktop")
                    .join(format!("premarket-{}.json", self.day)),
                4 * 1024 * 1024,
            )
        {
            match value.get("status").and_then(Value::as_str) {
                Some("SKIPPED_NON_TRADING_DAY") => {
                    state = RunState::SkippedNonTradingDay;
                    reason = value
                        .get("reason")
                        .and_then(Value::as_str)
                        .map(str::to_string);
                }
                Some("BLOCKED") => {
                    state = RunState::Blocked;
                    reason = value
                        .get("reason")
                        .and_then(Value::as_str)
                        .map(str::to_string);
                }
                _ => {}
            }
        }
        let custom_source = if view == DailyView::Custom && !outcome.cancelled && !outcome.timed_out
        {
            self.custom_research = serde_json::from_str(&outcome.stdout).ok();
            if !outcome.success
                && let Some(value) = &self.custom_research
                && let Some(code) = custom_research_code(value)
            {
                reason = Some(format!("research {code}"));
            }
            self.custom_research
                .as_ref()
                .and_then(custom_source_session)
        } else {
            None
        };
        self.running = None;
        self.refresh(storage_root);
        let status = self.statuses.entry(view).or_default();
        status.state = state;
        status.reason = reason.clone();
        status.exit_code = outcome.exit_code;
        if status.generated_at.is_none() {
            status.generated_at = Some(finished_at.to_string());
        }
        if let Some(session) = custom_source {
            status.source_session = Some(session.clone());
            if outcome.success && session != self.day {
                status.state = RunState::GeneratedStale;
                status.reason = Some(format!(
                    "current research source session {session} differs from selected day {}",
                    self.day
                ));
            }
        } else if view == DailyView::Custom {
            status.source_session = None;
        }
        if outcome.success
            && matches!(view, DailyView::MainScan | DailyView::PostMarket)
            && status.artifact.as_ref().is_some_and(|path| !path.is_file())
        {
            status.state = RunState::Failed;
            status.reason = Some("command exited 0 but no artifact was written".to_string());
        }
        let artifact = status.artifact.clone();
        let final_state = status.state;
        let final_reason = status.reason.clone();
        let source_identity = match view {
            DailyView::Premarket => self
                .premarket
                .as_ref()
                .and_then(|value| value.get("prior_context"))
                .and_then(|context| context.get("scan"))
                .and_then(|scan| scan.get("facts"))
                .and_then(|facts| facts.get("result_identity_sha256"))
                .and_then(Value::as_str)
                .map(str::to_string),
            DailyView::MainScan => self
                .session
                .as_ref()
                .and_then(|session| session.scan.available())
                .and_then(|scan| scan.result_identity.clone()),
            DailyView::PostMarket => self
                .session
                .as_ref()
                .and_then(|session| session.analysis.available())
                .and_then(|analysis| analysis.report_identity.clone()),
            DailyView::Custom => self
                .custom_research
                .as_ref()
                .and_then(custom_result_identity),
        };
        (final_state, final_reason, artifact, source_identity)
    }

    pub fn push_history(
        &mut self,
        view: DailyView,
        state: RunState,
        started_at: &str,
        executable: &str,
    ) -> u64 {
        let record = RunRecord {
            id: 0,
            view: view.key().to_string(),
            day: self.day.clone(),
            state: state.label().to_string(),
            started_at: started_at.to_string(),
            finished_at: None,
            exit_code: None,
            executable: executable.to_string(),
            artifact_path: self
                .status(view)
                .artifact
                .as_ref()
                .map(|path| path.display().to_string()),
            reason: None,
            source_identity: None,
        };
        let id = self.history.push(record);
        self.save_history();
        id
    }

    #[allow(clippy::too_many_arguments)]
    pub fn complete_history(
        &mut self,
        id: u64,
        state: RunState,
        finished_at: &str,
        exit_code: Option<i32>,
        artifact: Option<PathBuf>,
        reason: Option<String>,
        source_identity: Option<String>,
    ) {
        self.history.update_finished(
            id,
            state.label(),
            finished_at.to_string(),
            exit_code,
            artifact.map(|path| path.display().to_string()),
            reason,
            source_identity,
        );
        self.save_history();
    }

    pub fn save_history(&mut self) {
        match self.history.save(&self.history_path) {
            Ok(()) => self.history_message = None,
            Err(error) => {
                self.history_message = Some(format!("Run history was not saved: {error}"))
            }
        }
    }

    pub fn add_watchlist(&mut self, symbol: &str, updated_at: &str) -> bool {
        let symbol = symbol.trim().to_ascii_uppercase();
        match self.watchlist.add(&symbol) {
            Ok(true) => {
                self.save_watchlist(updated_at);
                self.watchlist_message = Some((true, format!("Added {symbol}")));
                true
            }
            Ok(false) => {
                self.watchlist_message = Some((false, format!("{symbol} is already listed")));
                false
            }
            Err(error) => {
                self.watchlist_message = Some((false, watchlist_error_text(error)));
                false
            }
        }
    }

    pub fn remove_watchlist(&mut self, symbol: &str, updated_at: &str) -> bool {
        if self.watchlist.remove(symbol) {
            self.save_watchlist(updated_at);
            self.watchlist_message = Some((true, format!("Removed {symbol}")));
            true
        } else {
            false
        }
    }

    pub fn move_watchlist(&mut self, index: usize, up: bool, updated_at: &str) -> bool {
        let changed = if up {
            self.watchlist.move_up(index)
        } else {
            self.watchlist.move_down(index)
        };
        if changed {
            self.save_watchlist(updated_at);
        }
        changed
    }

    fn save_watchlist(&mut self, updated_at: &str) {
        match self.watchlist.save(&self.watchlist_path, updated_at) {
            Ok(()) => self.watchlist_message = None,
            Err(error) => {
                self.watchlist_message = Some((false, format!("Watchlist was not saved: {error}")))
            }
        }
    }

    pub fn refresh_timers(&mut self) {
        match runner::read_timer_status() {
            Ok(timers) => {
                self.timers = timers;
                self.timer_message = None;
            }
            Err(error) => {
                self.timers.clear();
                self.timer_message = Some(format!("Timer status unavailable: {error}"));
            }
        }
    }

    pub fn watchlist_direction(&self, symbol: &str) -> Option<&str> {
        self.premarket
            .as_ref()?
            .get("watchlist")?
            .get("symbols")?
            .as_array()?
            .iter()
            .find(|row| row.get("symbol").and_then(Value::as_str) == Some(symbol))?
            .get("direction")?
            .as_str()
    }

    pub fn custom_json_pretty(&self) -> Option<String> {
        let value = self.custom_research.as_ref()?;
        serde_json::to_string_pretty(value).ok()
    }
}

const EMPTY_STATUS: ViewStatus = ViewStatus {
    state: RunState::NotGenerated,
    reason: None,
    source_session: None,
    generated_at: None,
    artifact: None,
    exit_code: None,
};

fn watchlist_error_text(error: WatchlistError) -> String {
    match error {
        WatchlistError::InvalidSymbol(symbol) => format!("Invalid NSE symbol: {symbol}"),
        WatchlistError::Duplicate(symbol) => format!("{symbol} is already listed"),
        WatchlistError::Limit => "Watchlist limit is 50 symbols".to_string(),
        other => other.to_string(),
    }
}

fn read_limited(path: &Path, limit: u64) -> Option<Vec<u8>> {
    use std::io::Read;
    let mut options = std::fs::OpenOptions::new();
    options.read(true);
    #[cfg(unix)]
    {
        use std::os::unix::fs::OpenOptionsExt;
        options.custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC | libc::O_NONBLOCK);
    }
    let file = options.open(path).ok()?;
    let metadata = file.metadata().ok()?;
    if !metadata.is_file() || metadata.len() > limit {
        return None;
    }
    let mut raw = Vec::new();
    file.take(limit + 1).read_to_end(&mut raw).ok()?;
    if raw.len() as u64 > limit {
        return None;
    }
    Some(raw)
}

fn read_json_limited(path: &Path, limit: u64) -> Option<Value> {
    serde_json::from_slice(&read_limited(path, limit)?).ok()
}

pub fn today_ist() -> String {
    use time::{OffsetDateTime, UtcOffset, format_description::well_known::Rfc3339};
    let offset = UtcOffset::from_hms(5, 30, 0).unwrap_or(UtcOffset::UTC);
    OffsetDateTime::now_utc()
        .to_offset(offset)
        .format(&Rfc3339)
        .map(|value| value[..10].to_string())
        .unwrap_or_else(|_| "1970-01-01".to_string())
}

pub fn now_rfc3339() -> String {
    use time::{OffsetDateTime, format_description::well_known::Rfc3339};
    OffsetDateTime::now_utc()
        .format(&Rfc3339)
        .unwrap_or_else(|_| "1970-01-01T00:00:00Z".to_string())
}

const PREMARKET_OPEN_MINUTES: u32 = 6 * 60;
const POST_MARKET_OPEN_MINUTES: u32 = 17 * 60 + 30;
const MAIN_SCAN_OPEN_MINUTES: u32 = 16 * 60 + 45;

pub fn now_ist_minutes() -> u32 {
    use time::{OffsetDateTime, UtcOffset};
    let offset = UtcOffset::from_hms(5, 30, 0).unwrap_or(UtcOffset::UTC);
    let now = OffsetDateTime::now_utc().to_offset(offset);
    u32::from(now.hour()) * 60 + u32::from(now.minute())
}

pub fn generation_block_reason(
    view: DailyView,
    day: &str,
    today: &str,
    now_minutes: u32,
) -> Option<String> {
    if view == DailyView::Custom {
        return None;
    }
    if day > today {
        return Some("Future dates cannot be generated.".to_string());
    }
    if day < today {
        return Some(match view {
            DailyView::Premarket => {
                "Pre-market generation is only available on the same day.".to_string()
            }
            DailyView::MainScan => {
                "Missed-session backfill is not available yet; it is planned for Phase 3."
                    .to_string()
            }
            DailyView::PostMarket => {
                "Post-market generation is only available on the same day.".to_string()
            }
            DailyView::Custom => unreachable!(),
        });
    }
    match view {
        DailyView::Premarket if now_minutes < PREMARKET_OPEN_MINUTES => {
            Some("Pre-market generation is available after 06:00 IST.".to_string())
        }
        DailyView::PostMarket if now_minutes < POST_MARKET_OPEN_MINUTES => {
            Some("Post-market is available after 17:30 IST.".to_string())
        }
        DailyView::MainScan if now_minutes < MAIN_SCAN_OPEN_MINUTES => {
            Some(
                "The regular after-close scan is available after 16:45 IST, after the capture stage."
                    .to_string(),
            )
        }
        _ => None,
    }
}

pub fn shift_day(day: &str, delta: i64) -> String {
    use time::{Date, Duration, Month};
    let parts: Vec<&str> = day.split('-').collect();
    if parts.len() != 3 {
        return day.to_string();
    }
    let (Ok(year), Ok(month), Ok(day_of_month)) = (
        parts[0].parse::<i32>(),
        parts[1].parse::<u8>(),
        parts[2].parse::<u8>(),
    ) else {
        return day.to_string();
    };
    let Ok(month) = Month::try_from(month) else {
        return day.to_string();
    };
    let Some(date) = Date::from_calendar_date(year, month, day_of_month).ok() else {
        return day.to_string();
    };
    let Some(next) = date.checked_add(Duration::days(delta)) else {
        return day.to_string();
    };
    format!(
        "{:04}-{:02}-{:02}",
        next.year(),
        u8::from(next.month()),
        next.day()
    )
}

pub fn plan_for(
    config: &RunnerConfig,
    view: DailyView,
    day: &str,
    custom_symbol: &str,
) -> Result<runner::CommandPlan, runner::RunnerError> {
    match view {
        DailyView::Premarket => runner::plan_premarket(config, day),
        DailyView::MainScan | DailyView::PostMarket => runner::plan_after_close(config),
        DailyView::Custom => runner::plan_custom(config, custom_symbol),
    }
}

pub fn render(state: &crate::app::AppState, cx: &mut Context<crate::app::AppState>) -> AnyElement {
    let daily = &state.daily;
    let mut root = div().flex().flex_col().gap_4().w_full();
    root = root.child(header(state, cx));
    root = root.child(tabs(state, cx));
    root = root.child(match daily.view {
        DailyView::Premarket => premarket_panel(state, cx),
        DailyView::MainScan => main_scan_panel(state, cx),
        DailyView::PostMarket => post_market_panel(state, cx),
        DailyView::Custom => custom_panel(state, cx),
    });
    root = root.child(watchlist_panel(state, cx));
    root = root.child(timer_panel(state, cx));
    root = root.child(history_panel(state));
    root.into_any_element()
}

fn header(state: &crate::app::AppState, cx: &mut Context<crate::app::AppState>) -> AnyElement {
    let daily = &state.daily;
    div()
        .flex()
        .flex_row()
        .items_end()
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
                        .text_xl()
                        .font_weight(FontWeight::BOLD)
                        .text_color(crate::theme::text())
                        .child("Daily research"),
                )
                .child(div().text_sm().text_color(crate::theme::muted()).child(
                    "Pre-market is a prior-session projection, not a live quote or prediction.",
                )),
        )
        .child(
            div()
                .flex()
                .flex_row()
                .items_center()
                .gap_2()
                .child(nav_button("prev-day", "‹", cx, |state, cx| {
                    state.daily_shift_day(-1, cx)
                }))
                .child(
                    div()
                        .min_w(px(120.))
                        .text_center()
                        .text_lg()
                        .font_weight(FontWeight::BOLD)
                        .text_color(crate::theme::text())
                        .child(daily.day.clone()),
                )
                .child(nav_button("next-day", "›", cx, |state, cx| {
                    state.daily_shift_day(1, cx)
                }))
                .child(nav_button("today", "Today", cx, |state, cx| {
                    state.daily_today(cx)
                })),
        )
        .into_any_element()
}

fn nav_button(
    id: &'static str,
    label: &'static str,
    cx: &mut Context<crate::app::AppState>,
    action: impl Fn(&mut crate::app::AppState, &mut Context<crate::app::AppState>) + 'static,
) -> AnyElement {
    div()
        .id(id)
        .test_support()
        .px_3()
        .py_2()
        .rounded_md()
        .bg(crate::theme::surface_alt())
        .border_1()
        .border_color(crate::theme::border())
        .cursor_pointer()
        .hover(|style| style.bg(crate::theme::hover()))
        .child(
            div()
                .text_sm()
                .text_color(crate::theme::text())
                .child(label),
        )
        .on_click(cx.listener(move |state, _, _, cx| action(state, cx)))
        .into_any_element()
}

fn tabs(state: &crate::app::AppState, cx: &mut Context<crate::app::AppState>) -> AnyElement {
    let mut row = div().flex().flex_row().flex_wrap().gap_2().w_full();
    for view in DailyView::ALL {
        let active = state.daily.view == view;
        let status = state.daily.status(view);
        let kind = view;
        row = row.child(
            div()
                .id(format!("daily-tab-{}", view.key()))
                .test_support()
                .flex()
                .flex_col()
                .gap_1()
                .px_3()
                .py_2()
                .rounded_md()
                .cursor_pointer()
                .when(active, |this| {
                    this.bg(crate::theme::surface_alt())
                        .border_1()
                        .border_color(crate::theme::accent())
                })
                .when(!active, |this| {
                    this.bg(crate::theme::surface())
                        .border_1()
                        .border_color(crate::theme::border())
                })
                .hover(|style| style.bg(crate::theme::hover()))
                .child(
                    div()
                        .text_sm()
                        .font_weight(FontWeight::BOLD)
                        .text_color(crate::theme::text())
                        .child(view.label()),
                )
                .child(
                    div()
                        .text_xs()
                        .text_color(crate::theme::muted())
                        .child(status.state.label()),
                )
                .on_click(cx.listener(move |state, _, _, cx| state.daily_select_view(kind, cx))),
        );
    }
    row.into_any_element()
}

fn status_banner(state: &crate::app::AppState, view: DailyView) -> AnyElement {
    let status = state.daily.status(view);
    let mut card = div()
        .flex()
        .flex_col()
        .gap_1()
        .p_3()
        .rounded_md()
        .bg(crate::theme::surface_alt())
        .border_1()
        .border_color(crate::theme::border())
        .child(
            div()
                .flex()
                .flex_row()
                .items_center()
                .gap_2()
                .child(crate::components::badge(
                    status.state.label(),
                    status.state.tone(),
                ))
                .when_some(status.source_session.clone(), |this, session| {
                    this.child(
                        div()
                            .text_xs()
                            .text_color(crate::theme::muted())
                            .child(format!("source session {session}")),
                    )
                })
                .when_some(status.generated_at.clone(), |this, generated| {
                    this.child(
                        div()
                            .text_xs()
                            .text_color(crate::theme::muted())
                            .child(format!("at {generated}")),
                    )
                })
                .when_some(status.exit_code, |this, code| {
                    this.child(
                        div()
                            .text_xs()
                            .text_color(crate::theme::muted())
                            .child(format!("exit {code}")),
                    )
                }),
        )
        .when_some(status.reason.clone(), |this, reason| {
            this.child(
                div()
                    .text_sm()
                    .text_color(crate::theme::pending_fg())
                    .child(reason),
            )
        });
    if let Some(artifact) = &status.artifact {
        card = card.child(
            div()
                .text_xs()
                .text_color(crate::theme::muted())
                .child(artifact.display().to_string()),
        );
    }
    card.into_any_element()
}

fn generate_button(
    state: &crate::app::AppState,
    view: DailyView,
    cx: &mut Context<crate::app::AppState>,
) -> AnyElement {
    let running = state
        .daily
        .running
        .as_ref()
        .is_some_and(|running| running.view == view);
    let reason = state.daily.generation_block_reason(view);
    let enabled = !running && reason.is_none();
    let mut column = div().flex().flex_col().gap_2().items_end();
    column = column.child(
        div()
            .id(format!("generate-{}-{}", view.key(), state.daily.day))
            .test_support()
            .px_4()
            .py_2()
            .rounded_md()
            .bg(if enabled {
                crate::theme::accent()
            } else {
                crate::theme::surface_alt()
            })
            .cursor_pointer()
            .when(enabled, |this| {
                this.hover(|style| style.opacity(0.9))
                    .on_click(cx.listener(move |state, _, _, cx| state.daily_generate(view, cx)))
            })
            .child(
                div()
                    .text_sm()
                    .font_weight(FontWeight::BOLD)
                    .text_color(if enabled {
                        crate::theme::bg()
                    } else {
                        crate::theme::muted()
                    })
                    .child(if running {
                        "Running…"
                    } else if view == DailyView::MainScan || view == DailyView::PostMarket {
                        "Generate after-close run"
                    } else {
                        "Generate now"
                    }),
            ),
    );
    if let Some(running) = &state.daily.running
        && running.view == view
    {
        column = column.child(
            div()
                .text_xs()
                .text_color(crate::theme::muted())
                .child(format!("started {}", running.started_at)),
        );
        let cancel_view = view;
        column = column.child(
            div()
                .id(format!("cancel-{}", view.key()))
                .px_3()
                .py_1()
                .rounded_md()
                .border_1()
                .border_color(crate::theme::border())
                .cursor_pointer()
                .hover(|style| style.bg(crate::theme::hover()))
                .child(
                    div()
                        .text_xs()
                        .text_color(crate::theme::text())
                        .child("Cancel"),
                )
                .on_click(cx.listener(move |state, _, _, cx| state.daily_cancel(cancel_view, cx))),
        );
    }
    if let Some(reason) = reason {
        column = column.child(
            div()
                .text_xs()
                .text_color(crate::theme::muted())
                .child(reason),
        );
    }
    column.into_any_element()
}

fn premarket_panel(
    state: &crate::app::AppState,
    cx: &mut Context<crate::app::AppState>,
) -> AnyElement {
    let mut body = div().flex().flex_col().gap_3().w_full();
    body = body.child(
        div()
            .flex()
            .flex_row()
            .items_start()
            .justify_between()
            .gap_3()
            .w_full()
            .child(
                div()
                    .flex()
                    .flex_col()
                    .gap_1()
                    .child(
                        div()
                            .text_lg()
                            .font_weight(FontWeight::BOLD)
                            .text_color(crate::theme::text())
                            .child("Pre-market projection"),
                    )
                    .child(div().text_xs().text_color(crate::theme::muted()).child(
                        "Prior completed-session facts and watchlist direction from retained bars.",
                    )),
            )
            .child(generate_button(state, DailyView::Premarket, cx)),
    );
    body = body.child(status_banner(state, DailyView::Premarket));
    if let Some(value) = &state.daily.premarket {
        let status = value
            .get("status")
            .and_then(Value::as_str)
            .unwrap_or("UNKNOWN");
        if status == "GENERATED" {
            body = body.child(prior_context_table(value));
            body = body.child(prior_status_panel(value));
            body = body.child(watchlist_direction_table(value));
            body = body.child(event_context_panel(value));
            body = body.child(unavailable_panel(value));
            body = body.child(limitations_panel(value));
        } else {
            body = body.child(crate::components::note(
                "The projection was written but did not generate. No other session is substituted.",
            ));
        }
    } else {
        body = body.child(crate::components::note(
            "No pre-market artifact for this day yet. Generate now runs the fixed premarket-brief command.",
        ));
    }
    crate::components::section("Pre-market", body).into_any_element()
}

fn prior_context_table(value: &Value) -> AnyElement {
    let context = value.get("prior_context").and_then(Value::as_object);
    let Some(context) = context else {
        return crate::components::note("No prior context was written.").into_any_element();
    };
    let mut rows = div().flex().flex_col().gap_1().w_full();
    for key in [
        "scan",
        "analysis",
        "report",
        "breadth",
        "lifecycle",
        "benchmark",
    ] {
        let record = context.get(key);
        let availability = record
            .and_then(|record| record.get("availability"))
            .and_then(Value::as_str)
            .unwrap_or("—");
        let file = record
            .and_then(|record| record.get("file"))
            .and_then(Value::as_str)
            .unwrap_or("—");
        let fact = match key {
            "scan" => record.and_then(|record| record.get("facts")).map(|facts| {
                let candidates = facts
                    .get("candidate_count")
                    .map(|value| value.to_string())
                    .unwrap_or_else(|| "—".to_string());
                let regime = facts
                    .get("market_regime")
                    .and_then(|regime| regime.get("regime"))
                    .and_then(Value::as_str)
                    .unwrap_or("—");
                format!("{candidates} candidates · {regime}")
            }),
            "analysis" => record
                .and_then(|record| record.get("facts"))
                .and_then(|facts| facts.get("report_identity_sha256"))
                .and_then(Value::as_str)
                .map(|value| format!("report {}", &value[..12.min(value.len())])),
            "breadth" => record.and_then(|record| record.get("facts")).map(|facts| {
                let trend = facts.get("trend").and_then(Value::as_str).unwrap_or("—");
                let up = facts
                    .get("uptrend_last_percent")
                    .and_then(Value::as_str)
                    .unwrap_or("—");
                format!("{trend} · uptrend {up}")
            }),
            "benchmark" => record
                .and_then(|record| record.get("facts"))
                .and_then(|facts| facts.get("state"))
                .and_then(Value::as_str)
                .map(str::to_string),
            _ => record
                .and_then(|record| record.get("facts"))
                .and_then(|facts| facts.get("member_count"))
                .map(|value| format!("{value} members")),
        };
        rows = rows.child(
            div()
                .flex()
                .flex_row()
                .items_center()
                .gap_3()
                .w_full()
                .px_2()
                .py_1()
                .border_b_1()
                .border_color(crate::theme::border())
                .child(
                    div()
                        .w(px(90.))
                        .flex_shrink_0()
                        .text_xs()
                        .font_weight(FontWeight::BOLD)
                        .text_color(crate::theme::text())
                        .child(key.to_ascii_uppercase()),
                )
                .child(
                    div()
                        .w(px(110.))
                        .flex_shrink_0()
                        .child(crate::components::badge(
                            availability,
                            if availability == "AVAILABLE" {
                                crate::components::Tone::Pass
                            } else {
                                crate::components::Tone::Unavailable
                            },
                        )),
                )
                .child(
                    div()
                        .flex_1()
                        .text_xs()
                        .text_color(crate::theme::muted())
                        .child(file.to_string()),
                )
                .child(
                    div()
                        .w(px(150.))
                        .flex_shrink_0()
                        .text_xs()
                        .text_color(crate::theme::text())
                        .child(fact.unwrap_or_else(|| "—".to_string())),
                ),
        );
    }
    let caveat = context
        .get("benchmark")
        .and_then(|benchmark| benchmark.get("facts"))
        .and_then(|facts| facts.get("caveat"))
        .and_then(Value::as_str)
        .unwrap_or("Benchmark freshness caveat was not retained.");
    div()
        .flex()
        .flex_col()
        .gap_1()
        .w_full()
        .child(
            div()
                .text_sm()
                .font_weight(FontWeight::BOLD)
                .text_color(crate::theme::text())
                .child("Prior completed session"),
        )
        .child(rows)
        .child(
            div()
                .text_xs()
                .text_color(crate::theme::muted())
                .child(format!("Benchmark: {caveat}")),
        )
        .into_any_element()
}

fn prior_status_panel(value: &Value) -> AnyElement {
    let facts = value
        .get("prior_context")
        .and_then(|context| context.get("analysis"))
        .and_then(|analysis| analysis.get("facts"));
    let Some(facts) = facts else {
        return crate::components::note("No prior analysis status was written.").into_any_element();
    };
    let mut body = div().flex().flex_col().gap_1().w_full().child(
        div()
            .text_sm()
            .font_weight(FontWeight::BOLD)
            .text_color(crate::theme::text())
            .child("Prior candidates and research watch"),
    );
    let candidates = facts
        .get("candidates")
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default();
    if candidates.is_empty() {
        body = body.child(crate::components::note(
            "No prior candidate statuses were retained.",
        ));
    } else {
        body = body.child(crate::components::table_header(vec![
            ("Symbol", 180.),
            ("Policy outcome", 200.),
            ("Research tier", 200.),
        ]));
        for candidate in candidates.iter().take(12) {
            body = body.child(crate::components::row(vec![
                crate::components::cell(
                    180.,
                    candidate
                        .get("symbol")
                        .and_then(Value::as_str)
                        .unwrap_or("—"),
                )
                .into_any_element(),
                crate::components::cell(
                    200.,
                    candidate
                        .get("outcome")
                        .and_then(Value::as_str)
                        .unwrap_or("—"),
                )
                .into_any_element(),
                crate::components::cell(
                    200.,
                    candidate
                        .get("research_tier")
                        .and_then(Value::as_str)
                        .unwrap_or("—"),
                )
                .into_any_element(),
            ]));
        }
    }
    let watch = facts
        .get("research_watch_symbols")
        .and_then(Value::as_array)
        .map(|values| {
            values
                .iter()
                .filter_map(Value::as_str)
                .collect::<Vec<_>>()
                .join(", ")
        })
        .unwrap_or_default();
    body = body.child(
        div()
            .text_xs()
            .text_color(crate::theme::muted())
            .child(format!(
                "Research watch: {}",
                if watch.is_empty() { "—" } else { &watch }
            )),
    );
    body.into_any_element()
}

fn watchlist_direction_table(value: &Value) -> AnyElement {
    let rows = value
        .get("watchlist")
        .and_then(|watchlist| watchlist.get("symbols"))
        .and_then(Value::as_array)
        .cloned()
        .unwrap_or_default();
    let mut body = div().flex().flex_col().gap_2().w_full().child(
        div()
            .text_sm()
            .font_weight(FontWeight::BOLD)
            .text_color(crate::theme::text())
            .child("Watchlist prior-session direction"),
    );
    if rows.is_empty() {
        body = body.child(crate::components::note(
            "No watchlist symbols were configured for this projection.",
        ));
        return body.into_any_element();
    }
    let mut table = div()
        .flex()
        .flex_col()
        .w_full()
        .child(crate::components::table_header(vec![
            ("Symbol", 160.),
            ("Direction", 120.),
            ("Prior session", 130.),
            ("Close", 120.),
            ("Previous close", 130.),
            ("Source", 260.),
        ]));
    for row in rows {
        let direction = row
            .get("direction")
            .and_then(Value::as_str)
            .unwrap_or("UNAVAILABLE");
        table = table.child(crate::components::row(vec![
            crate::components::cell(
                160.,
                row.get("symbol").and_then(Value::as_str).unwrap_or("—"),
            )
            .into_any_element(),
            div()
                .w(px(120.))
                .flex_shrink_0()
                .px_2()
                .py_2()
                .child(crate::components::badge(
                    direction,
                    match direction {
                        "UP" => crate::components::Tone::Pass,
                        "DOWN" => crate::components::Tone::Fail,
                        "UNCHANGED" => crate::components::Tone::Info,
                        _ => crate::components::Tone::Unavailable,
                    },
                ))
                .into_any_element(),
            crate::components::cell(
                130.,
                row.get("prior_session")
                    .and_then(Value::as_str)
                    .unwrap_or("—"),
            )
            .into_any_element(),
            crate::components::cell(
                120.,
                row.get("close").and_then(Value::as_str).unwrap_or("—"),
            )
            .into_any_element(),
            crate::components::cell(
                130.,
                row.get("previous_close")
                    .and_then(Value::as_str)
                    .unwrap_or("—"),
            )
            .into_any_element(),
            crate::components::cell(260., source_label(&row)).into_any_element(),
        ]));
    }
    body.child(table).into_any_element()
}

fn custom_research_code(value: &Value) -> Option<String> {
    let member = value.get("members")?.as_array()?.first()?;
    let status = member.get("research_status")?.as_str()?;
    let code = member.get("research_code")?.as_str()?;
    Some(format!("{status}: {code}"))
}

fn custom_result_identity(value: &Value) -> Option<String> {
    value
        .get("members")?
        .as_array()?
        .first()?
        .get("research_result_identity_sha256")?
        .as_str()
        .map(str::to_string)
}

fn custom_source_session(value: &Value) -> Option<String> {
    let member = value.get("members")?.as_array()?.first()?;
    member
        .get("selected_evidence_end_session")
        .or_else(|| member.get("latest_official_completed_session"))
        .and_then(Value::as_str)
        .map(str::to_string)
}

fn source_label(row: &Value) -> String {
    let file = row
        .get("source_file")
        .and_then(Value::as_str)
        .unwrap_or("—");
    let basename = file.rsplit('/').next().unwrap_or(file);
    match row.get("source_sha256").and_then(Value::as_str) {
        Some(sha) if sha.len() >= 12 => format!("{basename} · {}", &sha[..12]),
        _ => basename.to_string(),
    }
}

fn event_context_panel(value: &Value) -> AnyElement {
    let corporate = value
        .get("event_context")
        .and_then(|context| context.get("corporate_actions"));
    let notices = value
        .get("event_context")
        .and_then(|context| context.get("notices"));
    let mut body = div().flex().flex_col().gap_1().w_full().child(
        div()
            .text_sm()
            .font_weight(FontWeight::BOLD)
            .text_color(crate::theme::text())
            .child("Retained event context"),
    );
    for (label, record) in [("Corporate actions", corporate), ("Notices", notices)] {
        let record = record.and_then(Value::as_object);
        let availability = record
            .and_then(|record| record.get("availability"))
            .and_then(Value::as_str)
            .unwrap_or("—");
        let count = record
            .and_then(|record| {
                record
                    .get("events")
                    .or_else(|| record.get("notices"))
                    .and_then(Value::as_array)
            })
            .map(Vec::len)
            .unwrap_or(0);
        body = body.child(
            div()
                .text_xs()
                .text_color(crate::theme::muted())
                .child(format!("{label}: {availability} · {count} retained row(s)")),
        );
        if let Some(rows) = record.and_then(|record| {
            record
                .get("events")
                .or_else(|| record.get("notices"))
                .and_then(Value::as_array)
        }) {
            for row in rows.iter().take(5) {
                let symbol = row
                    .get("symbol")
                    .or_else(|| row.get("isin"))
                    .and_then(Value::as_str)
                    .unwrap_or("—");
                let detail = row
                    .get("kind")
                    .or_else(|| row.get("subject"))
                    .and_then(Value::as_str)
                    .unwrap_or("—");
                let date = row
                    .get("effective_date")
                    .or_else(|| row.get("broadcast_at"))
                    .and_then(Value::as_str)
                    .unwrap_or("—");
                body = body.child(
                    div()
                        .text_xs()
                        .text_color(crate::theme::text())
                        .child(format!("  {symbol} · {detail} · {date}")),
                );
            }
        }
    }
    body.into_any_element()
}

fn unavailable_panel(value: &Value) -> AnyElement {
    let mut body = div().flex().flex_col().gap_1().w_full().child(
        div()
            .text_sm()
            .font_weight(FontWeight::BOLD)
            .text_color(crate::theme::text())
            .child("Explicitly unavailable families"),
    );
    for family in value
        .get("unavailable_families")
        .and_then(Value::as_array)
        .into_iter()
        .flatten()
    {
        let name = family.get("family").and_then(Value::as_str).unwrap_or("—");
        let reason = family.get("reason").and_then(Value::as_str).unwrap_or("—");
        body = body.child(
            div()
                .text_xs()
                .text_color(crate::theme::muted())
                .child(format!("{name}: NOT_IMPLEMENTED · {reason}")),
        );
    }
    body.into_any_element()
}

fn limitations_panel(value: &Value) -> AnyElement {
    let mut body = div().flex().flex_col().gap_1().w_full().child(
        div()
            .text_sm()
            .font_weight(FontWeight::BOLD)
            .text_color(crate::theme::text())
            .child("Limitations"),
    );
    for limitation in value
        .get("limitations")
        .and_then(Value::as_array)
        .into_iter()
        .flatten()
    {
        if let Some(text) = limitation.as_str() {
            body = body.child(
                div()
                    .text_xs()
                    .text_color(crate::theme::muted())
                    .child(text.to_string()),
            );
        }
    }
    body.into_any_element()
}

fn main_scan_panel(
    state: &crate::app::AppState,
    cx: &mut Context<crate::app::AppState>,
) -> AnyElement {
    let mut body = div().flex().flex_col().gap_3().w_full();
    body = body.child(
        div()
            .flex()
            .flex_row()
            .items_start()
            .justify_between()
            .gap_3()
            .w_full()
            .child(
                div()
                    .flex()
                    .flex_col()
                    .gap_1()
                    .child(
                        div()
                            .text_lg()
                            .font_weight(FontWeight::BOLD)
                            .text_color(crate::theme::text())
                            .child("Main scan"),
                    )
                    .child(
                        div()
                            .text_xs()
                            .text_color(crate::theme::muted())
                            .child("Eligibility counts and candidate cards from the retained scan. Same after-close run as Post-market."),
                    ),
            )
            .child(generate_button(state, DailyView::MainScan, cx)),
    );
    body = body.child(status_banner(state, DailyView::MainScan));
    if let Some(session) = &state.daily.session {
        body = body.child(scan_summary(session));
        body = body.child(scan_candidates(session, cx));
    } else {
        let message = state
            .daily
            .session_error
            .clone()
            .unwrap_or_else(|| "No retained scan for this day.".to_string());
        body = body.child(crate::components::note(&message));
    }
    crate::components::section("Main scan", body).into_any_element()
}

fn scan_summary(session: &SessionView) -> AnyElement {
    let mut body = div().flex().flex_col().gap_2().w_full();
    if let Some(scan) = session.scan.available() {
        let regime = scan
            .market_regime
            .regime
            .clone()
            .unwrap_or_else(|| "—".to_string());
        body = body
            .child(
                div()
                    .flex()
                    .flex_row()
                    .flex_wrap()
                    .gap_3()
                    .child(metric("Regime", regime))
                    .child(metric("Scanned", scan.evaluated_count.to_string()))
                    .child(metric("Candidates", scan.candidate_count.to_string()))
                    .child(metric("Eligible", scan.eligible_count.to_string()))
                    .child(metric("Ineligible", scan.ineligible_count.to_string()))
                    .child(metric("Unknown", scan.unknown_count.to_string())),
            )
            .child(crate::components::note(
                "Scanned-member cohort breadth only; this is not an index claim.",
            ));
    } else {
        body = body.child(crate::components::availability_notice(
            "Scan",
            &session.scan,
        ));
    }
    body.into_any_element()
}

fn metric(label: &'static str, value: String) -> AnyElement {
    div()
        .flex()
        .flex_col()
        .gap_1()
        .px_3()
        .py_2()
        .rounded_md()
        .bg(crate::theme::surface_alt())
        .border_1()
        .border_color(crate::theme::border())
        .child(
            div()
                .text_xs()
                .text_color(crate::theme::muted())
                .child(label),
        )
        .child(
            div()
                .text_sm()
                .font_weight(FontWeight::BOLD)
                .text_color(crate::theme::text())
                .child(value),
        )
        .into_any_element()
}

fn scan_candidates(session: &SessionView, cx: &mut Context<crate::app::AppState>) -> AnyElement {
    let mut body = div().flex().flex_col().gap_2().w_full().child(
        div()
            .text_sm()
            .font_weight(FontWeight::BOLD)
            .text_color(crate::theme::text())
            .child("Candidates"),
    );
    let Some(scan) = session.scan.available() else {
        return body
            .child(crate::components::note("No retained scan for this day."))
            .into_any_element();
    };
    if scan.candidates.is_empty() {
        body = body.child(crate::components::note(
            "No candidates in the retained scan.",
        ));
        return body.into_any_element();
    }
    body = body.child(crate::components::table_header(vec![
        ("Symbol", 180.),
        ("Outcome", 170.),
        ("Tier", 170.),
        ("Event", 110.),
        ("Age", 80.),
        ("Open", 100.),
    ]));
    for candidate in &scan.candidates {
        let symbol = candidate.symbol.clone();
        body = body.child(
            div()
                .id(format!("daily-candidate-{symbol}"))
                .test_support()
                .flex()
                .flex_row()
                .items_center()
                .w_full()
                .border_b_1()
                .border_color(crate::theme::border())
                .cursor_pointer()
                .hover(|style| style.bg(crate::theme::hover()))
                .child(crate::components::cell(180., symbol.clone()).into_any_element())
                .child(
                    div()
                        .w(px(170.))
                        .flex_shrink_0()
                        .px_2()
                        .py_2()
                        .child(crate::components::badge(
                            candidate.outcome().to_string(),
                            crate::components::Tone::Info,
                        ))
                        .into_any_element(),
                )
                .child(
                    crate::components::cell(
                        170.,
                        candidate
                            .analysis_member
                            .as_ref()
                            .and_then(|member| member.tier.as_ref())
                            .map(|tier| tier.tier.clone())
                            .unwrap_or_else(|| "—".to_string()),
                    )
                    .into_any_element(),
                )
                .child(
                    crate::components::cell(
                        110.,
                        candidate
                            .summary
                            .setup_event
                            .clone()
                            .unwrap_or_else(|| "—".to_string()),
                    )
                    .into_any_element(),
                )
                .child(
                    crate::components::cell(
                        80.,
                        candidate
                            .summary
                            .age_completed_sessions
                            .map(|value| value.to_string())
                            .unwrap_or_else(|| "—".to_string()),
                    )
                    .into_any_element(),
                )
                .child(
                    crate::components::cell(
                        100.,
                        candidate
                            .summary
                            .current_price_inr
                            .clone()
                            .unwrap_or_else(|| "—".to_string()),
                    )
                    .into_any_element(),
                )
                .on_click(
                    cx.listener(move |state, _, _, cx| state.select_stock(symbol.clone(), cx)),
                ),
        );
    }
    body.into_any_element()
}

fn post_market_panel(
    state: &crate::app::AppState,
    cx: &mut Context<crate::app::AppState>,
) -> AnyElement {
    let mut body = div().flex().flex_col().gap_3().w_full();
    body = body.child(
        div()
            .flex()
            .flex_row()
            .items_start()
            .justify_between()
            .gap_3()
            .w_full()
            .child(
                div()
                    .flex()
                    .flex_col()
                    .gap_1()
                    .child(
                        div()
                            .text_lg()
                            .font_weight(FontWeight::BOLD)
                            .text_color(crate::theme::text())
                            .child("Post-market"),
                    )
                    .child(
                        div()
                            .text_xs()
                            .text_color(crate::theme::muted())
                            .child("Full completed-session analysis, strict gates, lifecycle and published report. No second scan is created."),
                    ),
            )
            .child(generate_button(state, DailyView::PostMarket, cx)),
    );
    body = body.child(status_banner(state, DailyView::PostMarket));
    if let Some(session) = &state.daily.session {
        body = body.child(post_market_summary(session));
        body = body.child(
            div()
                .text_xs()
                .text_color(crate::theme::muted())
                .child(ledger_status(state)),
        );
        body = body.child(
            div()
                .flex()
                .flex_row()
                .gap_2()
                .child(action_button("Open full dashboard", cx, |state, cx| {
                    state.show_dashboard(cx)
                }))
                .child(action_button("Open published report", cx, |state, cx| {
                    state.show_report(cx)
                })),
        );
    } else {
        let message = state
            .daily
            .session_error
            .clone()
            .unwrap_or_else(|| "No retained analysis for this day.".to_string());
        body = body.child(crate::components::note(&message));
    }
    crate::components::section("Post-market", body).into_any_element()
}

fn post_market_summary(session: &SessionView) -> AnyElement {
    let mut body = div().flex().flex_col().gap_2().w_full();
    match session.analysis.available() {
        Some(analysis) => {
            let policy = analysis
                .policy_mode
                .clone()
                .unwrap_or_else(|| "—".to_string());
            let gate_counts = analysis.gate_counts.to_string();
            body = body.child(
                div()
                    .flex()
                    .flex_row()
                    .flex_wrap()
                    .gap_3()
                    .child(metric("Policy mode", policy))
                    .child(metric("Members", analysis.members.len().to_string()))
                    .child(metric("Strict gates", gate_counts))
                    .child(metric(
                        "Report identity",
                        analysis
                            .report_identity
                            .as_deref()
                            .map(|value| value[..12.min(value.len())].to_string())
                            .unwrap_or_else(|| "—".to_string()),
                    )),
            );
        }
        None => {
            body = body.child(crate::components::availability_notice(
                "Analysis",
                &session.analysis,
            ));
        }
    }
    if let Some(lifecycle) = session.lifecycle.available() {
        body = body.child(
            div()
                .text_xs()
                .text_color(crate::theme::muted())
                .child(format!(
                    "Lifecycle: {} members · {} universe",
                    lifecycle.members.len(),
                    lifecycle
                        .universe_type
                        .clone()
                        .unwrap_or_else(|| "—".to_string())
                )),
        );
    }
    if let Some(breadth) = session.breadth.available() {
        body = body.child(
            div()
                .text_xs()
                .text_color(crate::theme::muted())
                .child(format!(
                    "Breadth: {} · uptrend {} · downtrend {}",
                    breadth.trend.clone().unwrap_or_else(|| "—".to_string()),
                    breadth
                        .uptrend_last_percent
                        .clone()
                        .unwrap_or_else(|| "—".to_string()),
                    breadth
                        .downtrend_last_percent
                        .clone()
                        .unwrap_or_else(|| "—".to_string())
                )),
        );
    }
    body.child(crate::components::note(
        "Copied from retained artifacts. This view is facts, not advice or a ranking.",
    ))
    .into_any_element()
}

fn ledger_status(state: &crate::app::AppState) -> String {
    let root = state
        .root
        .as_ref()
        .map(|root| root.path().to_path_buf())
        .unwrap_or_else(|| state.configured_root.clone());
    let log = root
        .join("daily-scan")
        .join(format!("ledger-{}.log", state.daily.day));
    let error = root
        .join("daily-scan")
        .join(format!("ledger-{}.err", state.daily.day));
    let text = read_limited(&log, 64 * 1024).and_then(|bytes| String::from_utf8(bytes).ok());
    match text {
        Some(text) if text.contains("ledger_entry_written") => {
            format!("Ledger: WRITTEN · {}", log.display())
        }
        Some(_) => format!("Ledger: NOT_RECORDED · {}", log.display()),
        None if error.is_file() => format!("Ledger: FAILED · {}", error.display()),
        None => "Ledger: NOT_RECORDED for this day.".to_string(),
    }
}

fn action_button(
    label: &'static str,
    cx: &mut Context<crate::app::AppState>,
    action: impl Fn(&mut crate::app::AppState, &mut Context<crate::app::AppState>) + 'static,
) -> AnyElement {
    div()
        .id(label)
        .test_support()
        .px_3()
        .py_2()
        .rounded_md()
        .border_1()
        .border_color(crate::theme::border())
        .cursor_pointer()
        .hover(|style| style.bg(crate::theme::hover()))
        .child(
            div()
                .text_xs()
                .text_color(crate::theme::text())
                .child(label),
        )
        .on_click(cx.listener(move |state, _, _, cx| action(state, cx)))
        .into_any_element()
}

fn custom_panel(
    state: &crate::app::AppState,
    cx: &mut Context<crate::app::AppState>,
) -> AnyElement {
    let mut body = div().flex().flex_col().gap_3().w_full();
    body = body.child(
        div()
            .flex()
            .flex_row()
            .items_start()
            .justify_between()
            .gap_3()
            .w_full()
            .child(
                div()
                    .flex()
                    .flex_col()
                    .gap_1()
                    .child(
                        div()
                            .text_lg()
                            .font_weight(FontWeight::BOLD)
                            .text_color(crate::theme::text())
                            .child("Custom research"),
                    )
                    .child(
                        div()
                            .text_xs()
                            .text_color(crate::theme::muted())
                            .child("One explicit stock. The current CLI returns the latest retained completed session; the actual source session is shown. It never changes the scan or watchlist."),
                    ),
            )
            .child(generate_button(state, DailyView::Custom, cx)),
    );
    body = body.child(
        div()
            .flex()
            .flex_row()
            .items_center()
            .gap_2()
            .child(
                div().w(px(220.)).child(Input::new(
                    state
                        .custom_input
                        .as_ref()
                        .expect("custom input initialized"),
                )),
            )
            .child(
                div()
                    .text_xs()
                    .text_color(crate::theme::muted())
                    .child("Uppercase NSE symbol, e.g. INDUSINDBK"),
            ),
    );
    body = body.child(status_banner(state, DailyView::Custom));
    if let Some(pretty) = state.daily.custom_json_pretty() {
        body = body.child(
            div()
                .flex()
                .flex_col()
                .gap_2()
                .w_full()
                .child(
                    div()
                        .text_sm()
                        .font_weight(FontWeight::BOLD)
                        .text_color(crate::theme::text())
                        .child("Run result"),
                )
                .child(
                    div()
                        .text_xs()
                        .text_color(crate::theme::muted())
                        .child("The JSON below is the command result; source identities and limitations are part of it."),
                )
                .child(
                    div()
                        .max_h(px(320.))
                        .overflow_scrollbar()
                        .p_3()
                        .rounded_md()
                        .bg(crate::theme::surface_alt())
                        .child(
                            div()
                                .text_xs()
                                .text_color(crate::theme::text())
                                .child(pretty),
                        ),
                ),
        );
    } else {
        body = body.child(crate::components::note(
            "No custom run result yet. Select a symbol and choose Generate now.",
        ));
    }
    crate::components::section("Custom", body).into_any_element()
}

fn watchlist_panel(
    state: &crate::app::AppState,
    cx: &mut Context<crate::app::AppState>,
) -> AnyElement {
    let mut body = div().flex().flex_col().gap_3().w_full();
    body = body.child(
        div()
            .flex()
            .flex_row()
            .items_center()
            .gap_2()
            .child(
                div().w(px(220.)).child(Input::new(
                    state
                        .watchlist_input
                        .as_ref()
                        .expect("watchlist input initialized"),
                )),
            )
            .child(
                div()
                    .id("watchlist-add")
                    .test_support()
                    .px_3()
                    .py_2()
                    .rounded_md()
                    .bg(crate::theme::accent())
                    .cursor_pointer()
                    .hover(|style| style.opacity(0.9))
                    .child(
                        div()
                            .text_sm()
                            .font_weight(FontWeight::BOLD)
                            .text_color(crate::theme::bg())
                            .child("Add"),
                    )
                    .on_click(
                        cx.listener(|state, _, window, cx| state.daily_add_watchlist(window, cx)),
                    ),
            )
            .child(
                div()
                    .text_xs()
                    .text_color(crate::theme::muted())
                    .child("0–50 symbols · separate from the scan's RESEARCH_WATCH tier"),
            ),
    );
    if let Some((ok, message)) = &state.daily.watchlist_message {
        body = body.child(
            div()
                .text_xs()
                .text_color(if *ok {
                    crate::theme::pass_fg()
                } else {
                    crate::theme::pending_fg()
                })
                .child(message.clone()),
        );
    }
    if state.daily.watchlist.is_empty() {
        body = body.child(crate::components::note("The app watchlist is empty."));
    } else {
        let header = crate::components::table_header(vec![
            ("Symbol", 160.),
            ("Prior direction", 140.),
            ("Order", 150.),
            ("", 80.),
        ]);
        body = body.child(header);
        for (index, symbol) in state.daily.watchlist.symbols().iter().enumerate() {
            let direction = state
                .daily
                .watchlist_direction(symbol)
                .unwrap_or("—")
                .to_string();
            let remove = symbol.clone();
            body = body.child(crate::components::row(vec![
                crate::components::cell(160., symbol.clone()).into_any_element(),
                crate::components::cell(140., direction).into_any_element(),
                div()
                    .w(px(150.))
                    .flex_shrink_0()
                    .flex()
                    .flex_row()
                    .gap_1()
                    .px_2()
                    .py_2()
                    .child(
                        div()
                            .id(format!("watchlist-up-{index}"))
                            .test_support()
                            .px_2()
                            .rounded_md()
                            .border_1()
                            .border_color(crate::theme::border())
                            .cursor_pointer()
                            .hover(|style| style.bg(crate::theme::hover()))
                            .child(div().text_xs().child("↑"))
                            .on_click(cx.listener(move |state, _, _, cx| {
                                state.daily_move_watchlist(index, true, cx)
                            })),
                    )
                    .child(
                        div()
                            .id(format!("watchlist-down-{index}"))
                            .test_support()
                            .px_2()
                            .rounded_md()
                            .border_1()
                            .border_color(crate::theme::border())
                            .cursor_pointer()
                            .hover(|style| style.bg(crate::theme::hover()))
                            .child(div().text_xs().child("↓"))
                            .on_click(cx.listener(move |state, _, _, cx| {
                                state.daily_move_watchlist(index, false, cx)
                            })),
                    )
                    .into_any_element(),
                div()
                    .w(px(80.))
                    .flex_shrink_0()
                    .px_2()
                    .py_1()
                    .child(
                        div()
                            .id(format!("watchlist-remove-{index}"))
                            .test_support()
                            .px_2()
                            .rounded_md()
                            .border_1()
                            .border_color(crate::theme::border())
                            .cursor_pointer()
                            .hover(|style| style.bg(crate::theme::hover()))
                            .child(div().text_xs().child("Remove"))
                            .on_click(cx.listener(move |state, _, _, cx| {
                                state.daily_remove_watchlist(remove.clone(), cx)
                            })),
                    )
                    .into_any_element(),
            ]));
        }
    }
    crate::components::section("My watchlist", body).into_any_element()
}

fn timer_panel(state: &crate::app::AppState, cx: &mut Context<crate::app::AppState>) -> AnyElement {
    let mut body = div().flex().flex_col().gap_2().w_full();
    body = body.child(
        div()
            .flex()
            .flex_row()
            .items_center()
            .gap_2()
            .child(action_button("Refresh timer status", cx, |state, cx| {
                state.daily_refresh_timers(cx)
            }))
            .child(
                div()
                    .id("install-timers")
                    .test_support()
                    .px_3()
                    .py_2()
                    .rounded_md()
                    .border_1()
                    .border_color(if state.daily.pending_install {
                        crate::theme::fail_fg()
                    } else {
                        crate::theme::border()
                    })
                    .cursor_pointer()
                    .hover(|style| style.bg(crate::theme::hover()))
                    .child(div().text_xs().text_color(crate::theme::text()).child(
                        if state.daily.pending_install {
                            "Confirm install timers"
                        } else {
                            "Install / verify timers"
                        },
                    ))
                    .on_click(cx.listener(|state, _, _, cx| state.daily_install_timers(cx))),
            ),
    );
    if let Some(message) = &state.daily.timer_message {
        body = body.child(
            div()
                .text_xs()
                .text_color(crate::theme::muted())
                .child(message.clone()),
        );
    }
    if state.daily.timers.is_empty() {
        body = body.child(crate::components::note(
            "No timer status was read. The app never edits systemd units itself.",
        ));
    } else {
        body = body.child(crate::components::table_header(vec![
            ("Unit", 210.),
            ("Active", 90.),
            ("Enabled", 100.),
            ("Next", 200.),
            ("Last", 200.),
            ("Last exit", 160.),
        ]));
        for timer in &state.daily.timers {
            body = body.child(crate::components::row(vec![
                crate::components::cell(210., timer.unit.clone()).into_any_element(),
                crate::components::cell(90., timer.active_state.clone()).into_any_element(),
                crate::components::cell(100., timer.unit_file_state.clone()).into_any_element(),
                crate::components::cell(200., timer.next_elapse.clone()).into_any_element(),
                crate::components::cell(200., timer.last_trigger.clone()).into_any_element(),
                crate::components::cell(160., format!("{} / {}", timer.last_exit, timer.result))
                    .into_any_element(),
            ]));
        }
    }
    body = body.child(crate::components::note(
        "Pre-market 08:30 IST and after-close 16:45 IST are owned by the OS scheduler. Installing or changing units requires explicit confirmation.",
    ));
    crate::components::section("Research timers", body).into_any_element()
}

fn history_panel(state: &crate::app::AppState) -> AnyElement {
    let mut body = div().flex().flex_col().gap_2().w_full();
    if let Some(message) = &state.daily.history_message {
        body = body.child(
            div()
                .text_xs()
                .text_color(crate::theme::pending_fg())
                .child(message.clone()),
        );
    }
    let records = state.daily.history.records();
    if records.is_empty() {
        body = body.child(crate::components::note("No run attempts recorded yet."));
    } else {
        body = body.child(crate::components::table_header(vec![
            ("View", 110.),
            ("Day", 110.),
            ("State", 190.),
            ("Exit", 60.),
            ("Started", 200.),
            ("Reason", 250.),
        ]));
        for record in records.iter().take(10) {
            let detail = format!(
                "finished {} · source {} · artifact {}",
                record
                    .finished_at
                    .clone()
                    .unwrap_or_else(|| "—".to_string()),
                record
                    .source_identity
                    .clone()
                    .unwrap_or_else(|| "—".to_string()),
                record
                    .artifact_path
                    .clone()
                    .unwrap_or_else(|| "—".to_string())
            );
            let row = crate::components::row(vec![
                crate::components::cell(110., record.view.clone()).into_any_element(),
                crate::components::cell(110., record.day.clone()).into_any_element(),
                crate::components::cell(190., record.state.clone()).into_any_element(),
                crate::components::cell(
                    60.,
                    record
                        .exit_code
                        .map(|code| code.to_string())
                        .unwrap_or_else(|| "—".to_string()),
                )
                .into_any_element(),
                crate::components::cell(200., record.started_at.clone()).into_any_element(),
                crate::components::cell(
                    250.,
                    record.reason.clone().unwrap_or_else(|| "—".to_string()),
                )
                .into_any_element(),
            ]);
            body = body.child(
                div().flex().flex_col().w_full().child(row).child(
                    div()
                        .text_xs()
                        .text_color(crate::theme::muted())
                        .child(detail),
                ),
            );
        }
    }
    crate::components::section("Run history", body).into_any_element()
}

pub fn ensure_inputs(
    state: &mut crate::app::AppState,
    window: &mut Window,
    cx: &mut Context<crate::app::AppState>,
) {
    if state.watchlist_input.is_none() {
        state.watchlist_input =
            Some(cx.new(|cx| InputState::new(window, cx).placeholder("Add NSE symbol")));
    }
    if state.custom_input.is_none() {
        state.custom_input = Some(
            cx.new(|cx| InputState::new(window, cx).placeholder("Symbol for custom research")),
        );
    }
}

#[cfg(test)]
mod tests {
    use super::{DailyView, RunState, generation_block_reason, shift_day, today_ist};
    use std::path::Path;

    #[test]
    fn views_have_stable_keys() {
        assert_eq!(DailyView::Premarket.key(), "premarket");
        assert_eq!(DailyView::MainScan.key(), "main_scan");
        assert_eq!(DailyView::PostMarket.key(), "post_market");
        assert_eq!(DailyView::Custom.key(), "custom");
        assert_eq!(RunState::Generated.label(), "GENERATED");
    }

    #[test]
    fn custom_source_prefers_the_retained_evidence_session() {
        use super::custom_source_session;
        use serde_json::json;

        assert_eq!(
            custom_source_session(&json!({
                "members": [{
                    "selected_evidence_end_session": "2026-11-30",
                    "latest_official_completed_session": "2026-12-01"
                }]
            })),
            Some("2026-11-30".to_string())
        );
        assert_eq!(
            custom_source_session(&json!({
                "members": [{"latest_official_completed_session": "2026-11-27"}]
            })),
            Some("2026-11-27".to_string())
        );
        assert_eq!(custom_source_session(&json!({"members": []})), None);
        assert_eq!(custom_source_session(&json!({})), None);
    }

    #[test]
    fn day_navigation_crosses_a_month() {
        assert_eq!(shift_day("2026-11-30", 1), "2026-12-01");
        assert_eq!(shift_day("2026-12-01", -1), "2026-11-30");
        assert_eq!(shift_day("not-a-day", 1), "not-a-day");
    }

    #[test]
    fn today_is_a_calendar_date() {
        let today = today_ist();
        assert_eq!(today.len(), 10);
        assert!(Path::new(&today).is_relative());
    }

    #[test]
    fn same_day_premarket_opens_at_0600_ist() {
        assert!(
            generation_block_reason(DailyView::Premarket, "2026-12-02", "2026-12-02", 359)
                .is_some()
        );
        assert!(
            generation_block_reason(DailyView::Premarket, "2026-12-02", "2026-12-02", 360)
                .is_none()
        );
    }

    #[test]
    fn same_day_post_market_opens_at_1730_ist() {
        assert!(
            generation_block_reason(DailyView::PostMarket, "2026-12-02", "2026-12-02", 1049)
                .is_some()
        );
        assert!(
            generation_block_reason(DailyView::PostMarket, "2026-12-02", "2026-12-02", 1050)
                .is_none()
        );
    }

    #[test]
    fn same_day_main_scan_opens_at_1645_ist() {
        assert!(
            generation_block_reason(DailyView::MainScan, "2026-12-02", "2026-12-02", 1004)
                .is_some()
        );
        assert!(
            generation_block_reason(DailyView::MainScan, "2026-12-02", "2026-12-02", 1005)
                .is_none()
        );
    }

    #[test]
    fn past_dates_block_premarket_and_postmarket_with_same_day_reason() {
        let premarket =
            generation_block_reason(DailyView::Premarket, "2026-12-01", "2026-12-02", 600)
                .expect("premarket blocked");
        let postmarket =
            generation_block_reason(DailyView::PostMarket, "2026-12-01", "2026-12-02", 600)
                .expect("postmarket blocked");
        assert!(premarket.contains("same day"));
        assert!(postmarket.contains("same day"));
    }

    #[test]
    fn past_main_scan_points_to_the_phase_three_backfill() {
        let reason = generation_block_reason(DailyView::MainScan, "2026-12-01", "2026-12-02", 600)
            .expect("past main scan blocked");
        assert!(reason.contains("Phase 3"));
    }

    #[test]
    fn future_dates_are_blocked() {
        for view in [
            DailyView::Premarket,
            DailyView::MainScan,
            DailyView::PostMarket,
        ] {
            let reason = generation_block_reason(view, "2026-12-03", "2026-12-02", 1200)
                .expect("future date blocked");
            assert!(reason.contains("Future"));
        }
    }

    #[test]
    fn custom_research_is_never_date_or_time_gated() {
        assert!(
            generation_block_reason(DailyView::Custom, "2026-12-01", "2026-12-02", 0).is_none()
        );
        assert!(
            generation_block_reason(DailyView::Custom, "2026-12-03", "2026-12-02", 0).is_none()
        );
    }
}
