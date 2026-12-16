//! Fixed, non-shell command execution for the daily research workspace.

use std::fs;
use std::io::Read;
use std::path::{Path, PathBuf};
use std::process::{Command, ExitStatus, Stdio};
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::{Duration, Instant};
use swing_core::is_session_date;
use thiserror::Error;
use time::{Date, Month};

pub const STDOUT_LIMIT_BYTES: usize = 1024 * 1024;
pub const STDERR_LIMIT_BYTES: usize = 256 * 1024;
// The after-close service allows 60 minutes. Give the child five extra
// minutes before the app terminates the process tree.
pub const COMMAND_TIMEOUT: Duration = Duration::from_secs(110 * 60);

#[derive(Debug, Error)]
pub enum RunnerError {
    #[error("invalid session date: {0}")]
    InvalidDay(String),
    #[error("invalid symbol: {0}")]
    InvalidSymbol(String),
    #[error("invalid read selection: {0}")]
    InvalidSelection(String),
    #[error("invalid segment: {0}")]
    InvalidSegment(String),
    #[error("invalid date range: {0}..{1}")]
    InvalidRange(String, String),
    #[error("invalid query timeframe: {0}")]
    InvalidTimeframe(String),
    #[error("invalid query fields: {0}")]
    InvalidFields(String),
    #[error("invalid max rows: {0}")]
    InvalidMaxRows(String),
    #[error("required executable is missing or not executable: {0}")]
    MissingExecutable(String),
    #[error("could not start the command: {0}")]
    Start(String),
    #[error("could not read the command result: {0}")]
    Io(String),
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct RunnerConfig {
    pub repo_root: PathBuf,
    pub market_data_bin: PathBuf,
    pub storage_root: PathBuf,
    pub watchlist_file: Option<PathBuf>,
}

impl RunnerConfig {
    pub fn from_env() -> Self {
        let repo_root = repo_root();
        let market_data_bin = std::env::var_os("SWING_MARKET_DATA_BIN")
            .map(PathBuf::from)
            .unwrap_or_else(|| repo_root.join(".venv/bin/market-data"));
        let storage_root = std::env::var_os("SWING_DESKTOP_STORAGE_ROOT")
            .map(PathBuf::from)
            .unwrap_or_else(|| {
                std::env::var_os("HOME")
                    .map(|home| PathBuf::from(home).join("SwingTradingAIAssistantData"))
                    .unwrap_or_else(|| PathBuf::from("."))
            });
        let watchlist_file = std::env::var_os("SWING_DESKTOP_WATCHLIST_FILE")
            .map(PathBuf::from)
            .or_else(|| Some(swing_core::config::watchlist_path()));
        Self {
            repo_root,
            market_data_bin,
            storage_root,
            watchlist_file,
        }
    }
}

pub fn repo_root() -> PathBuf {
    if let Some(explicit) = std::env::var_os("SWING_DESKTOP_REPO") {
        return PathBuf::from(explicit);
    }
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .ancestors()
        .nth(3)
        .map(Path::to_path_buf)
        .unwrap_or_else(|| PathBuf::from("."))
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct CommandPlan {
    pub program: PathBuf,
    pub args: Vec<String>,
    pub cwd: PathBuf,
    pub label: String,
    pub environment: Vec<(String, String)>,
}

impl CommandPlan {
    pub fn display(&self) -> String {
        let mut parts = vec![self.program.display().to_string()];
        parts.extend(self.args.iter().cloned());
        parts.join(" ")
    }

    pub fn executable_name(&self) -> String {
        self.program
            .file_name()
            .map(|name| name.to_string_lossy().into_owned())
            .unwrap_or_else(|| self.program.display().to_string())
    }
}

pub fn plan_premarket(config: &RunnerConfig, day: &str) -> Result<CommandPlan, RunnerError> {
    if !is_session_date(day) {
        return Err(RunnerError::InvalidDay(day.to_string()));
    }
    require_executable(&config.market_data_bin)?;
    let mut args = vec![
        "premarket-brief".to_string(),
        "--storage-root".to_string(),
        config.storage_root.display().to_string(),
        "--for-session".to_string(),
        day.to_string(),
        "--output".to_string(),
        "json".to_string(),
    ];
    if let Some(watchlist) = &config.watchlist_file
        && watchlist.is_file()
    {
        args.push("--watchlist-file".to_string());
        args.push(watchlist.display().to_string());
    }
    let mut environment = base_environment(config);
    environment.push(("SWING_REQUIRE_STRATEGY".to_string(), "1".to_string()));
    Ok(CommandPlan {
        program: config.market_data_bin.clone(),
        args,
        cwd: config.repo_root.clone(),
        label: format!("Pre-market {day}"),
        environment,
    })
}

pub fn plan_after_close(config: &RunnerConfig) -> Result<CommandPlan, RunnerError> {
    let program = config.repo_root.join("scripts/daily_after_close_scan.sh");
    require_executable(&program)?;
    Ok(CommandPlan {
        program,
        args: Vec::new(),
        cwd: config.repo_root.clone(),
        label: "After-close scan and report".to_string(),
        environment: base_environment(config),
    })
}

pub fn plan_custom(config: &RunnerConfig, symbol: &str) -> Result<CommandPlan, RunnerError> {
    let symbol = symbol.trim();
    if !valid_symbol(symbol) {
        return Err(RunnerError::InvalidSymbol(symbol.to_string()));
    }
    require_executable(&config.market_data_bin)?;
    Ok(CommandPlan {
        program: config.market_data_bin.clone(),
        args: vec![
            "research-run-current".to_string(),
            "--symbol".to_string(),
            symbol.to_string(),
            "--storage-root".to_string(),
            config.storage_root.display().to_string(),
            "--contract-version".to_string(),
            "v2".to_string(),
            "--provider".to_string(),
            "nse-bhavcopy".to_string(),
            "--output".to_string(),
            "json".to_string(),
        ],
        cwd: config.repo_root.clone(),
        label: format!("Custom research {symbol}"),
        environment: base_environment(config),
    })
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub enum ReadSelection {
    Symbols(Vec<String>),
    UniverseNifty50Current,
}

fn validate_read_selection(selection: &ReadSelection) -> Result<(), RunnerError> {
    match selection {
        ReadSelection::Symbols(symbols) => {
            let unique: std::collections::BTreeSet<&str> =
                symbols.iter().map(String::as_str).collect();
            if symbols.is_empty()
                || symbols.len() > 50
                || unique.len() != symbols.len()
                || symbols.iter().any(|symbol| !valid_symbol(symbol))
            {
                return Err(RunnerError::InvalidSelection(symbols.join(",")));
            }
            Ok(())
        }
        ReadSelection::UniverseNifty50Current => Ok(()),
    }
}

fn append_selection(args: &mut Vec<String>, selection: &ReadSelection) {
    match selection {
        ReadSelection::Symbols(symbols) => {
            args.push("--symbols".to_string());
            args.push(symbols.join(","));
        }
        ReadSelection::UniverseNifty50Current => {
            args.push("--universe".to_string());
            args.push("nifty50-current".to_string());
        }
    }
}

fn parse_session_date(value: &str) -> Option<Date> {
    if !is_session_date(value) {
        return None;
    }
    let year = value[0..4].parse::<i32>().ok()?;
    let month = Month::try_from(value[5..7].parse::<u8>().ok()?).ok()?;
    let day = value[8..10].parse::<u8>().ok()?;
    Date::from_calendar_date(year, month, day).ok()
}

fn validate_segment_and_range(segment: &str, from: &str, to: &str) -> Result<(), RunnerError> {
    if segment != "NSE_EQ" {
        return Err(RunnerError::InvalidSegment(segment.to_string()));
    }
    let (Some(from_date), Some(to_date)) = (parse_session_date(from), parse_session_date(to))
    else {
        return Err(RunnerError::InvalidRange(from.to_string(), to.to_string()));
    };
    let earliest = Date::from_calendar_date(2022, Month::January, 1)
        .expect("the public contract starts in 2022");
    let month_count = (to_date.year() - from_date.year()) * 12
        + i32::from(u8::from(to_date.month()))
        - i32::from(u8::from(from_date.month()))
        + 1;
    if from_date > to_date || from_date < earliest || month_count > 12 {
        return Err(RunnerError::InvalidRange(from.to_string(), to.to_string()));
    }
    Ok(())
}

fn common_range_args(
    config: &RunnerConfig,
    command: &str,
    segment: &str,
    from: &str,
    to: &str,
    selection: &ReadSelection,
) -> Vec<String> {
    let mut args = vec![
        command.to_string(),
        "--segment".to_string(),
        segment.to_string(),
        "--from".to_string(),
        from.to_string(),
        "--to".to_string(),
        to.to_string(),
        "--storage-root".to_string(),
        config.storage_root.display().to_string(),
        "--output".to_string(),
        "json".to_string(),
    ];
    append_selection(&mut args, selection);
    args
}

pub fn plan_coverage(
    config: &RunnerConfig,
    segment: &str,
    from: &str,
    to: &str,
    selection: &ReadSelection,
) -> Result<CommandPlan, RunnerError> {
    validate_segment_and_range(segment, from, to)?;
    validate_read_selection(selection)?;
    require_executable(&config.market_data_bin)?;
    Ok(CommandPlan {
        program: config.market_data_bin.clone(),
        args: common_range_args(config, "coverage", segment, from, to, selection),
        cwd: config.repo_root.clone(),
        label: format!("Coverage {from}..{to}"),
        environment: base_environment(config),
    })
}

pub struct QuerySpec<'a> {
    pub segment: &'a str,
    pub from: &'a str,
    pub to: &'a str,
    pub selection: &'a ReadSelection,
    pub timeframe: &'a str,
    pub fields: &'a str,
    pub max_rows: &'a str,
}

pub fn plan_query(config: &RunnerConfig, spec: &QuerySpec<'_>) -> Result<CommandPlan, RunnerError> {
    validate_segment_and_range(spec.segment, spec.from, spec.to)?;
    validate_read_selection(spec.selection)?;
    const TIMEFRAMES: [&str; 7] = ["1m", "3m", "5m", "15m", "30m", "1h", "1d"];
    if !TIMEFRAMES.contains(&spec.timeframe) {
        return Err(RunnerError::InvalidTimeframe(spec.timeframe.to_string()));
    }
    const FIELDS: [&str; 6] = ["ts", "open", "high", "low", "close", "volume"];
    let fields: Vec<&str> = spec.fields.split(',').map(str::trim).collect();
    let unique: std::collections::BTreeSet<&str> = fields.iter().copied().collect();
    let canonical: Vec<&str> = FIELDS
        .iter()
        .copied()
        .filter(|field| fields.contains(field))
        .collect();
    if fields.is_empty()
        || fields.len() > FIELDS.len()
        || unique.len() != fields.len()
        || fields.iter().any(|field| !FIELDS.contains(field))
        || canonical != fields
    {
        return Err(RunnerError::InvalidFields(fields.join(",")));
    }
    let max_rows = spec
        .max_rows
        .parse::<u32>()
        .ok()
        .filter(|rows| (1..=10_000).contains(rows))
        .ok_or_else(|| RunnerError::InvalidMaxRows(spec.max_rows.to_string()))?;
    let per_symbol_max = if spec.timeframe == "1d" { 366 } else { 10_000 };
    let symbol_count = match spec.selection {
        ReadSelection::Symbols(symbols) => symbols.len() as u32,
        ReadSelection::UniverseNifty50Current => 50,
    };
    if max_rows > per_symbol_max || u64::from(max_rows) * u64::from(symbol_count) > 5_000 {
        return Err(RunnerError::InvalidMaxRows(spec.max_rows.to_string()));
    }
    require_executable(&config.market_data_bin)?;
    let mut args = common_range_args(
        config,
        "query",
        spec.segment,
        spec.from,
        spec.to,
        spec.selection,
    );
    args.extend([
        "--timeframe".to_string(),
        spec.timeframe.to_string(),
        "--fields".to_string(),
        fields.join(","),
        "--max-rows".to_string(),
        max_rows.to_string(),
    ]);
    Ok(CommandPlan {
        program: config.market_data_bin.clone(),
        args,
        cwd: config.repo_root.clone(),
        label: format!("Query {}..{} {}", spec.from, spec.to, spec.timeframe),
        environment: base_environment(config),
    })
}

pub fn plan_install_timers(config: &RunnerConfig) -> Result<CommandPlan, RunnerError> {
    let program = config
        .repo_root
        .join("scripts/install_research_schedule.sh");
    require_executable(&program)?;
    Ok(CommandPlan {
        program,
        args: Vec::new(),
        cwd: config.repo_root.clone(),
        label: "Install research timers".to_string(),
        environment: base_environment(config),
    })
}

fn base_environment(config: &RunnerConfig) -> Vec<(String, String)> {
    let mut environment = Vec::new();
    let home = std::env::var_os("HOME")
        .map(|value| value.to_string_lossy().into_owned())
        .unwrap_or_else(|| "/".to_string());
    environment.push((
        "PATH".to_string(),
        format!("{home}/.local/bin:/usr/local/bin:/usr/bin:/bin"),
    ));
    for name in ["HOME", "LANG", "LC_ALL", "TZ"] {
        if let Some(value) = std::env::var_os(name) {
            environment.push((name.to_string(), value.to_string_lossy().into_owned()));
        }
    }
    environment.push((
        "SWING_REPO".to_string(),
        config.repo_root.display().to_string(),
    ));
    environment.push((
        "SWING_STORAGE_ROOT".to_string(),
        config.storage_root.display().to_string(),
    ));
    environment.push((
        "SWING_CAPTURE_PROVIDER".to_string(),
        "nse-bhavcopy".to_string(),
    ));
    environment.push((
        "SWING_SCAN_PROVIDER".to_string(),
        "nse-bhavcopy".to_string(),
    ));
    for name in [
        "SWING_DOPPLER_PROJECT",
        "SWING_DOPPLER_CONFIG",
        "DOPPLER_BIN",
        "SWING_DESKTOP_CONFIG_DIR",
    ] {
        if let Some(value) = std::env::var_os(name) {
            environment.push((name.to_string(), value.to_string_lossy().into_owned()));
        }
    }
    environment
}

fn require_executable(path: &Path) -> Result<(), RunnerError> {
    let metadata = fs::symlink_metadata(path)
        .map_err(|_| RunnerError::MissingExecutable(path.display().to_string()))?;
    if metadata.file_type().is_symlink() || !metadata.is_file() {
        return Err(RunnerError::MissingExecutable(path.display().to_string()));
    }
    #[cfg(unix)]
    {
        use std::os::unix::fs::MetadataExt;
        use std::os::unix::fs::PermissionsExt;
        let effective = unsafe { libc::geteuid() };
        if metadata.uid() != effective || metadata.permissions().mode() & 0o111 == 0 {
            return Err(RunnerError::MissingExecutable(path.display().to_string()));
        }
    }
    Ok(())
}

pub fn valid_symbol(symbol: &str) -> bool {
    let mut characters = symbol.chars();
    let Some(first) = characters.next() else {
        return false;
    };
    if !first.is_ascii_uppercase() && !first.is_ascii_digit() {
        return false;
    }
    symbol.len() <= 20
        && characters.all(|character| {
            character.is_ascii_uppercase()
                || character.is_ascii_digit()
                || matches!(character, '&' | '-')
        })
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct CommandOutcome {
    pub exit_code: Option<i32>,
    pub success: bool,
    pub cancelled: bool,
    pub timed_out: bool,
    pub elapsed_ms: u128,
    pub stdout: String,
    pub stderr: String,
    pub stdout_truncated: bool,
    pub stderr_truncated: bool,
}

impl CommandOutcome {
    pub fn failure_reason(&self) -> String {
        if self.cancelled {
            return "cancelled".to_string();
        }
        if self.timed_out {
            return "timeout".to_string();
        }
        if self.success {
            return "ok".to_string();
        }
        let code = self
            .exit_code
            .map(|code| code.to_string())
            .unwrap_or_else(|| "signal".to_string());
        let detail = first_line(&self.stderr)
            .or_else(|| first_line(&self.stdout))
            .unwrap_or_else(|| "no output".to_string());
        format!("exit {code}: {detail}")
    }
}

fn first_line(value: &str) -> Option<String> {
    value
        .lines()
        .map(str::trim)
        .find(|line| !line.is_empty())
        .map(|line| {
            let mut text: String = line.chars().take(300).collect();
            if line.chars().count() > 300 {
                text.push('…');
            }
            text
        })
}

pub fn run_plan(
    plan: &CommandPlan,
    cancel: Arc<AtomicBool>,
) -> Result<CommandOutcome, RunnerError> {
    run_program(
        &plan.program,
        &plan.args,
        &plan.cwd,
        &plan.environment,
        COMMAND_TIMEOUT,
        cancel,
    )
}

#[allow(clippy::too_many_arguments)]
fn run_program(
    program: &Path,
    args: &[String],
    cwd: &Path,
    environment: &[(String, String)],
    timeout: Duration,
    cancel: Arc<AtomicBool>,
) -> Result<CommandOutcome, RunnerError> {
    let mut command = Command::new(program);
    command
        .args(args)
        .current_dir(cwd)
        .env_clear()
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    for (name, value) in environment {
        command.env(name, value);
    }
    #[cfg(unix)]
    {
        use std::os::unix::process::CommandExt;
        unsafe {
            command.pre_exec(|| {
                if libc::setsid() == -1 {
                    return Err(std::io::Error::last_os_error());
                }
                Ok(())
            });
        }
    }
    let started = Instant::now();
    let mut child = command
        .spawn()
        .map_err(|error| RunnerError::Start(error.to_string()))?;
    let stdout = child
        .stdout
        .take()
        .ok_or_else(|| RunnerError::Io("stdout pipe missing".to_string()))?;
    let stderr = child
        .stderr
        .take()
        .ok_or_else(|| RunnerError::Io("stderr pipe missing".to_string()))?;
    let stdout_reader = std::thread::spawn(move || read_capped(stdout, STDOUT_LIMIT_BYTES));
    let stderr_reader = std::thread::spawn(move || read_capped(stderr, STDERR_LIMIT_BYTES));
    let mut cancelled = false;
    let mut timed_out = false;
    loop {
        if cancel.load(Ordering::Relaxed) {
            cancelled = true;
            terminate_tree(&mut child);
            break;
        }
        match child.try_wait() {
            Ok(Some(_)) => break,
            Ok(None) => {}
            Err(error) => {
                terminate_tree(&mut child);
                return Err(RunnerError::Io(error.to_string()));
            }
        }
        if started.elapsed() > timeout {
            timed_out = true;
            terminate_tree(&mut child);
            break;
        }
        std::thread::sleep(Duration::from_millis(50));
    }
    let status: ExitStatus = child
        .wait()
        .map_err(|error| RunnerError::Io(error.to_string()))?;
    let (stdout, stdout_truncated) = stdout_reader
        .join()
        .map_err(|_| RunnerError::Io("stdout reader panicked".to_string()))?;
    let (stderr, stderr_truncated) = stderr_reader
        .join()
        .map_err(|_| RunnerError::Io("stderr reader panicked".to_string()))?;
    Ok(CommandOutcome {
        exit_code: status.code(),
        success: status.success() && !cancelled && !timed_out,
        cancelled,
        timed_out,
        elapsed_ms: started.elapsed().as_millis(),
        stdout: String::from_utf8_lossy(&stdout).into_owned(),
        stderr: String::from_utf8_lossy(&stderr).into_owned(),
        stdout_truncated,
        stderr_truncated,
    })
}

fn terminate_tree(child: &mut std::process::Child) {
    #[cfg(unix)]
    {
        let pid = child.id() as i32;
        unsafe {
            libc::kill(-pid, libc::SIGKILL);
        }
    }
    let _ = child.kill();
}

fn read_capped(mut reader: impl Read, limit: usize) -> (Vec<u8>, bool) {
    let mut kept = Vec::new();
    let mut buffer = [0u8; 8192];
    let mut truncated = false;
    loop {
        match reader.read(&mut buffer) {
            Ok(0) => break,
            Ok(read) => {
                let remaining = limit.saturating_sub(kept.len());
                if remaining > 0 {
                    kept.extend_from_slice(&buffer[..read.min(remaining)]);
                }
                if read > remaining {
                    truncated = true;
                }
            }
            Err(_) => break,
        }
    }
    (kept, truncated)
}

#[derive(Clone, Debug, Eq, PartialEq)]
pub struct TimerStatus {
    pub unit: String,
    pub active_state: String,
    pub unit_file_state: String,
    pub next_elapse: String,
    pub last_trigger: String,
    pub last_exit: String,
    pub result: String,
}

pub const TIMER_UNITS: [&str; 2] = ["swing-premarket.timer", "swing-daily-scan.timer"];

pub fn read_timer_status() -> Result<Vec<TimerStatus>, RunnerError> {
    let mut rows = Vec::new();
    for unit in TIMER_UNITS {
        let output = Command::new("systemctl")
            .args([
                "--user",
                "show",
                unit,
                "--property=ActiveState",
                "--property=UnitFileState",
                "--property=NextElapseUSecRealtime",
                "--property=LastTriggerUSec",
            ])
            .output()
            .map_err(|error| RunnerError::Io(error.to_string()))?;
        if !output.status.success() {
            rows.push(TimerStatus {
                unit: unit.to_string(),
                active_state: "unavailable".to_string(),
                unit_file_state: "unavailable".to_string(),
                next_elapse: "—".to_string(),
                last_trigger: "—".to_string(),
                last_exit: "—".to_string(),
                result: "unavailable".to_string(),
            });
            continue;
        }
        let mut text = String::from_utf8_lossy(&output.stdout).into_owned();
        if let Some(service) = unit.strip_suffix(".timer") {
            let service = format!("{service}.service");
            if let Ok(exit_output) = Command::new("systemctl")
                .args([
                    "--user",
                    "show",
                    &service,
                    "--property=ExecMainStatus",
                    "--property=Result",
                ])
                .output()
                && exit_output.status.success()
            {
                text.push('\n');
                text.push_str(&String::from_utf8_lossy(&exit_output.stdout));
            }
        }
        rows.push(parse_timer_status(unit, &text));
    }
    Ok(rows)
}

pub fn parse_timer_status(unit: &str, text: &str) -> TimerStatus {
    let mut active_state = "unknown".to_string();
    let mut unit_file_state = "unknown".to_string();
    let mut next_elapse = "—".to_string();
    let mut last_trigger = "—".to_string();
    let mut last_exit = "—".to_string();
    let mut result = "unknown".to_string();
    for line in text.lines() {
        let Some((key, value)) = line.split_once('=') else {
            continue;
        };
        let value = value.trim();
        match key.trim() {
            "ActiveState" => active_state = value.to_string(),
            "UnitFileState" => unit_file_state = value.to_string(),
            "NextElapseUSecRealtime" if !value.is_empty() => next_elapse = value.to_string(),
            "LastTriggerUSec" if !value.is_empty() => last_trigger = value.to_string(),
            "ExecMainStatus" if !value.is_empty() => last_exit = value.to_string(),
            "Result" if !value.is_empty() => result = value.to_string(),
            _ => {}
        }
    }
    TimerStatus {
        unit: unit.to_string(),
        active_state,
        unit_file_state,
        next_elapse,
        last_trigger,
        last_exit,
        result,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::PermissionsExt;

    fn config(root: &tempfile::TempDir) -> RunnerConfig {
        let bin = root.path().join("market-data");
        fs::write(&bin, "#!/bin/sh\nexit 0\n").unwrap();
        fs::set_permissions(&bin, fs::Permissions::from_mode(0o700)).unwrap();
        RunnerConfig {
            repo_root: root.path().to_path_buf(),
            market_data_bin: bin,
            storage_root: root.path().join("store"),
            watchlist_file: Some(root.path().join("watchlist.json")),
        }
    }

    #[test]
    fn premarket_plan_uses_an_exact_argument_vector() {
        let root = tempfile::tempdir().unwrap();
        let config = config(&root);
        let plan = plan_premarket(&config, "2026-12-01").unwrap();
        assert_eq!(
            plan.args,
            [
                "premarket-brief",
                "--storage-root",
                config.storage_root.to_str().unwrap(),
                "--for-session",
                "2026-12-01",
                "--output",
                "json"
            ]
        );
        assert_eq!(plan.executable_name(), "market-data");
        assert!(!plan.display().contains("sh -c"));
    }

    #[test]
    fn watchlist_argument_is_added_only_when_the_file_exists() {
        let root = tempfile::tempdir().unwrap();
        let config = config(&root);
        let plan = plan_premarket(&config, "2026-12-01").unwrap();
        assert!(!plan.args.iter().any(|arg| arg == "--watchlist-file"));
        fs::write(config.watchlist_file.as_ref().unwrap(), "{}").unwrap();
        let plan = plan_premarket(&config, "2026-12-01").unwrap();
        assert!(plan.args.iter().any(|arg| arg == "--watchlist-file"));
    }

    #[test]
    fn custom_plan_requests_the_v2_source_session_contract() {
        let root = tempfile::tempdir().unwrap();
        let config = config(&root);
        let plan = plan_custom(&config, "TCS").unwrap();
        assert!(plan.args.iter().any(|arg| arg == "--contract-version"));
        assert!(plan.args.iter().any(|arg| arg == "v2"));
        assert_eq!(plan.args.last().map(String::as_str), Some("json"));
    }

    #[test]
    fn coverage_plan_uses_an_exact_argument_vector() {
        let root = tempfile::tempdir().unwrap();
        let config = config(&root);
        let selection = ReadSelection::Symbols(vec!["TCS".to_string(), "INFY".to_string()]);
        let plan =
            plan_coverage(&config, "NSE_EQ", "2026-11-01", "2026-11-30", &selection).unwrap();
        assert_eq!(
            plan.args,
            vec![
                "coverage".to_string(),
                "--segment".to_string(),
                "NSE_EQ".to_string(),
                "--from".to_string(),
                "2026-11-01".to_string(),
                "--to".to_string(),
                "2026-11-30".to_string(),
                "--storage-root".to_string(),
                config.storage_root.display().to_string(),
                "--output".to_string(),
                "json".to_string(),
                "--symbols".to_string(),
                "TCS,INFY".to_string(),
            ]
        );
        let universe = plan_coverage(
            &config,
            "NSE_EQ",
            "2026-11-01",
            "2026-11-30",
            &ReadSelection::UniverseNifty50Current,
        )
        .unwrap();
        assert!(
            universe
                .args
                .ends_with(&["--universe".to_string(), "nifty50-current".to_string(),])
        );
        assert!(matches!(
            plan_coverage(&config, "NSE_FO", "2026-11-01", "2026-11-30", &selection),
            Err(RunnerError::InvalidSegment(_))
        ));
        assert!(matches!(
            plan_coverage(&config, "NSE_EQ", "2026-11-30", "2026-11-01", &selection),
            Err(RunnerError::InvalidRange(_, _))
        ));
        assert!(matches!(
            plan_coverage(
                &config,
                "NSE_EQ",
                "2026-11-01",
                "2026-11-30",
                &ReadSelection::Symbols(vec![])
            ),
            Err(RunnerError::InvalidSelection(_))
        ));
        assert!(matches!(
            plan_coverage(&config, "NSE_EQ", "2021-12-01", "2021-12-31", &selection),
            Err(RunnerError::InvalidRange(_, _))
        ));
        assert!(matches!(
            plan_coverage(&config, "NSE_EQ", "2025-01-01", "2026-01-31", &selection),
            Err(RunnerError::InvalidRange(_, _))
        ));
        assert!(plan_coverage(&config, "NSE_EQ", "2022-01-01", "2022-12-01", &selection).is_ok());
    }

    #[test]
    fn query_plan_uses_an_exact_argument_vector() {
        let root = tempfile::tempdir().unwrap();
        let config = config(&root);
        let selection = ReadSelection::UniverseNifty50Current;
        let plan = plan_query(
            &config,
            &QuerySpec {
                segment: "NSE_EQ",
                from: "2026-11-01",
                to: "2026-11-30",
                selection: &selection,
                timeframe: "1d",
                fields: "ts,open,high,low,close,volume",
                max_rows: "30",
            },
        )
        .unwrap();
        assert_eq!(
            plan.args,
            vec![
                "query".to_string(),
                "--segment".to_string(),
                "NSE_EQ".to_string(),
                "--from".to_string(),
                "2026-11-01".to_string(),
                "--to".to_string(),
                "2026-11-30".to_string(),
                "--storage-root".to_string(),
                config.storage_root.display().to_string(),
                "--output".to_string(),
                "json".to_string(),
                "--universe".to_string(),
                "nifty50-current".to_string(),
                "--timeframe".to_string(),
                "1d".to_string(),
                "--fields".to_string(),
                "ts,open,high,low,close,volume".to_string(),
                "--max-rows".to_string(),
                "30".to_string(),
            ]
        );
        let invalid = |timeframe: &'static str, fields: &'static str, max_rows: &'static str| {
            plan_query(
                &config,
                &QuerySpec {
                    segment: "NSE_EQ",
                    from: "2026-11-01",
                    to: "2026-11-30",
                    selection: &selection,
                    timeframe,
                    fields,
                    max_rows,
                },
            )
        };
        assert!(matches!(
            invalid("2h", "close", "30"),
            Err(RunnerError::InvalidTimeframe(_))
        ));
        assert!(matches!(
            invalid("1d", "close,vwap", "30"),
            Err(RunnerError::InvalidFields(_))
        ));
        assert!(matches!(
            invalid("1d", "close", "0"),
            Err(RunnerError::InvalidMaxRows(_))
        ));
        assert!(matches!(
            invalid("1d", "close", "367"),
            Err(RunnerError::InvalidMaxRows(_))
        ));
        assert!(matches!(
            invalid("1m", "close", "10001"),
            Err(RunnerError::InvalidMaxRows(_))
        ));
        assert!(matches!(
            invalid("1d", "close,ts", "30"),
            Err(RunnerError::InvalidFields(_))
        ));
        let too_many = ReadSelection::Symbols(vec![
            "TCS".to_string(),
            "INFY".to_string(),
            "ABB".to_string(),
        ]);
        assert!(matches!(
            plan_query(
                &config,
                &QuerySpec {
                    segment: "NSE_EQ",
                    from: "2026-11-01",
                    to: "2026-11-30",
                    selection: &too_many,
                    timeframe: "1d",
                    fields: "ts,close",
                    max_rows: "2000",
                }
            ),
            Err(RunnerError::InvalidMaxRows(_))
        ));
        let universe_too_many = ReadSelection::UniverseNifty50Current;
        assert!(matches!(
            plan_query(
                &config,
                &QuerySpec {
                    segment: "NSE_EQ",
                    from: "2026-11-01",
                    to: "2026-11-30",
                    selection: &universe_too_many,
                    timeframe: "1d",
                    fields: "ts,close",
                    max_rows: "101",
                }
            ),
            Err(RunnerError::InvalidMaxRows(_))
        ));
    }

    #[test]
    fn read_selection_accepts_fifty_and_rejects_oversize_duplicate_or_invalid_lists() {
        let root = tempfile::tempdir().unwrap();
        let config = config(&root);
        let fifty: Vec<String> = (0..50).map(|index| format!("S{index:02}")).collect();
        assert!(
            plan_coverage(
                &config,
                "NSE_EQ",
                "2026-11-01",
                "2026-11-30",
                &ReadSelection::Symbols(fifty.clone())
            )
            .is_ok()
        );
        let fifty_one: Vec<String> = (0..51).map(|index| format!("S{index:02}")).collect();
        assert!(matches!(
            plan_coverage(
                &config,
                "NSE_EQ",
                "2026-11-01",
                "2026-11-30",
                &ReadSelection::Symbols(fifty_one)
            ),
            Err(RunnerError::InvalidSelection(_))
        ));
        let duplicate = vec!["TCS".to_string(), "TCS".to_string()];
        assert!(matches!(
            plan_coverage(
                &config,
                "NSE_EQ",
                "2026-11-01",
                "2026-11-30",
                &ReadSelection::Symbols(duplicate)
            ),
            Err(RunnerError::InvalidSelection(_))
        ));
        let invalid = vec!["tcs".to_string()];
        assert!(matches!(
            plan_coverage(
                &config,
                "NSE_EQ",
                "2026-11-01",
                "2026-11-30",
                &ReadSelection::Symbols(invalid)
            ),
            Err(RunnerError::InvalidSelection(_))
        ));
        let selection = ReadSelection::Symbols(fifty);
        assert!(
            plan_query(
                &config,
                &QuerySpec {
                    segment: "NSE_EQ",
                    from: "2026-11-01",
                    to: "2026-11-30",
                    selection: &selection,
                    timeframe: "1d",
                    fields: "ts,close",
                    max_rows: "100",
                }
            )
            .is_ok()
        );
        assert!(matches!(
            plan_query(
                &config,
                &QuerySpec {
                    segment: "NSE_EQ",
                    from: "2026-11-01",
                    to: "2026-11-30",
                    selection: &selection,
                    timeframe: "1d",
                    fields: "ts,close",
                    max_rows: "101",
                }
            ),
            Err(RunnerError::InvalidMaxRows(_))
        ));
    }

    #[test]
    fn invalid_dates_and_symbols_are_rejected_before_spawn() {
        let root = tempfile::tempdir().unwrap();
        let config = config(&root);
        assert!(matches!(
            plan_premarket(&config, "../2026-12-01"),
            Err(RunnerError::InvalidDay(_))
        ));
        for symbol in ["", "tcs", "../TCS", "TCS!", "A B"] {
            assert!(matches!(
                plan_custom(&config, symbol),
                Err(RunnerError::InvalidSymbol(_))
            ));
        }
    }

    #[test]
    fn environment_is_allowlisted() {
        let root = tempfile::tempdir().unwrap();
        let config = config(&root);
        let environment = base_environment(&config);
        let names: Vec<&str> = environment.iter().map(|(name, _)| name.as_str()).collect();
        assert!(names.contains(&"PATH"));
        assert!(names.contains(&"HOME"));
        assert!(names.contains(&"SWING_STORAGE_ROOT"));
        assert!(!names.contains(&"AWS_SECRET_ACCESS_KEY"));
        assert!(!names.contains(&"UPSTOX_ACCESS_TOKEN"));
    }

    #[test]
    fn command_output_is_bounded_and_timeout_is_reported() {
        let cancel = Arc::new(AtomicBool::new(false));
        let outcome = run_program(
            Path::new("/bin/sh"),
            &[
                "-c".to_string(),
                "head -c 4096 /dev/zero | tr '\\0' 'x'".to_string(),
            ],
            Path::new("/"),
            &[],
            Duration::from_secs(5),
            cancel.clone(),
        )
        .unwrap();
        assert!(outcome.success);
        assert_eq!(outcome.stdout.len(), STDOUT_LIMIT_BYTES.min(4096));
        assert!(!outcome.stdout_truncated);

        let shared = Arc::new(AtomicBool::new(false));
        let thread_cancel = shared.clone();
        let started = Instant::now();
        let handle = std::thread::spawn(move || {
            std::thread::sleep(Duration::from_millis(100));
            thread_cancel.store(true, Ordering::Relaxed);
        });
        let outcome = run_program(
            Path::new("/bin/sh"),
            &["-c".to_string(), "sleep 5".to_string()],
            Path::new("/"),
            &[],
            Duration::from_secs(30),
            shared,
        )
        .unwrap();
        handle.join().unwrap();
        assert!(outcome.cancelled);
        assert!(started.elapsed() < Duration::from_secs(3));
    }

    #[test]
    fn oversized_output_is_truncated_explicitly() {
        let outcome = run_program(
            Path::new("/bin/sh"),
            &[
                "-c".to_string(),
                "head -c 1200000 /dev/zero | tr '\\0' 'x'".to_string(),
            ],
            Path::new("/"),
            &[],
            Duration::from_secs(5),
            Arc::new(AtomicBool::new(false)),
        )
        .unwrap();
        assert!(outcome.success);
        assert_eq!(outcome.stdout.len(), STDOUT_LIMIT_BYTES);
        assert!(outcome.stdout_truncated);
    }

    #[test]
    fn timeout_is_reported_and_kills_the_process_tree() {
        let started = Instant::now();
        let outcome = run_program(
            Path::new("/bin/sh"),
            &["-c".to_string(), "sleep 30".to_string()],
            Path::new("/"),
            &[],
            Duration::from_millis(100),
            Arc::new(AtomicBool::new(false)),
        )
        .unwrap();
        assert!(outcome.timed_out);
        assert!(!outcome.success);
        assert!(started.elapsed() < Duration::from_secs(3));
    }

    #[test]
    fn symlinked_executables_are_rejected() {
        let root = tempfile::tempdir().unwrap();
        let real = root.path().join("real");
        fs::write(&real, "#!/bin/sh\nexit 0\n").unwrap();
        fs::set_permissions(&real, fs::Permissions::from_mode(0o700)).unwrap();
        let link = root.path().join("link");
        std::os::unix::fs::symlink(&real, &link).unwrap();
        let mut config = config(&root);
        config.market_data_bin = link;
        assert!(matches!(
            plan_premarket(&config, "2026-12-01"),
            Err(RunnerError::MissingExecutable(_))
        ));
    }

    #[test]
    fn timer_status_parser_keeps_explicit_absence() {
        let status = parse_timer_status(
            "swing-premarket.timer",
            "ActiveState=active\nUnitFileState=enabled\nNextElapseUSecRealtime=\nLastTriggerUSec=2026-12-01 08:30:00 IST\nExecMainStatus=3\nResult=exit-code\n",
        );
        assert_eq!(status.active_state, "active");
        assert_eq!(status.next_elapse, "—");
        assert!(status.last_trigger.contains("2026-12-01"));
        assert_eq!(status.last_exit, "3");
        assert_eq!(status.result, "exit-code");
    }
}
