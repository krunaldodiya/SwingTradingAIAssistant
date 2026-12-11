use crate::app::{AppState, Screen};
use crate::screens::actions::{ActionCommand, ActionMode, ActionOutcome, RunningAction};
use gpui_kit::base::Root;
use gpui_kit::test::TestWindowExt as _;
use gpui_kit::{
    AppContext as _, Bounds, Entity, Point, TestAppContext, WindowBounds, WindowHandle,
    WindowOptions, px, size,
};
use serde_json::{Value, json};
use std::fs;
use std::path::PathBuf;
use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use tempfile::TempDir;

const SCAN_ID: &str = "1111111111111111111111111111111111111111111111111111111111111111";
const RUNTIME_ID: &str = "2222222222222222222222222222222222222222222222222222222222222222";
const ANALYSIS_ID: &str = "3333333333333333333333333333333333333333333333333333333333333333";
const MEMBER_ID: &str = "4444444444444444444444444444444444444444444444444444444444444444";

fn rendered_text(window: &gpui_kit::Window) -> String {
    gpui_kit::base::test_support::texts(window)
        .into_iter()
        .map(|text| text.text().to_string())
        .collect::<Vec<_>>()
        .join("\n")
}

struct Fixture {
    _dir: TempDir,
    root: PathBuf,
    export: PathBuf,
    config: PathBuf,
}

impl Fixture {
    fn new() -> Self {
        let dir = tempfile::tempdir().expect("temp");
        let root = dir.path().join("data");
        let daily = root.join("daily-scan");
        fs::create_dir_all(&daily).expect("daily");
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            fs::set_permissions(&root, fs::Permissions::from_mode(0o700)).expect("root mode");
        }
        fs::write(
            daily.join("scan-2026-11-30.json"),
            serde_json::to_vec_pretty(&scan_page()).expect("json"),
        )
        .expect("scan");
        fs::write(
            daily.join("analysis-2026-11-30.json"),
            serde_json::to_vec_pretty(&analysis_page()).expect("json"),
        )
        .expect("analysis");
        fs::write(
            daily.join("report-2026-11-30.md"),
            "# Research pass\n\n**Boundary:** not a recommendation.\n\n| Metric | Value |\n|---|---|\n| Candidates | 1 |\n\n- first item\n- second item\n",
        )
        .expect("report");
        fs::write(
            daily.join("research-2026-11-30.json"),
            serde_json::to_vec_pretty(&research_page()).expect("json"),
        )
        .expect("research");
        let export = dir.path().join("exports");
        let config = dir.path().join("config");
        fs::create_dir(&config).expect("config");
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            fs::set_permissions(&config, fs::Permissions::from_mode(0o700)).expect("config mode");
        }
        Self {
            _dir: dir,
            export,
            root,
            config,
        }
    }
}

fn scan_page() -> Value {
    json!({
        "schema": "scan-decision-evidence-envelope@v1",
        "decision_evidence_handle": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
        "scan": {
            "schema": "swing-trade-scan@v3",
            "result_identity_sha256": SCAN_ID,
            "runtime_code_identity_sha256": RUNTIME_ID,
            "scan_timestamp": "2026-11-30T15:00:00Z",
            "universe_type": "NIFTY_200",
            "total_stocks_scanned": 1,
            "evaluated_symbols": ["AAA"],
            "eligible_count": 1,
            "ineligible_count": 0,
            "unknown_count": 0,
            "candidate_count": 1,
            "priority_validated_candidate_count": 0,
            "tier2_fallback_triggered": false,
            "benchmark_median_return_20d": "+1.00%",
            "market_regime": {
                "regime": "RANGE_OR_TRANSITION",
                "uptrend_percent": "20.0%",
                "downtrend_percent": "10.0%",
                "total_cohort_size": 1
            },
            "candidates": [{
                "symbol": "AAA",
                "isin": "INE000A01001",
                "exchange": "NSE",
                "universe_tier": "NIFTY_100",
                "decision": "RESEARCH_CANDIDATE",
                "candidate_summary": {
                    "setup_event": "BOS",
                    "setup_direction": "UP",
                    "event_session": "2026-11-20",
                    "age_completed_sessions": 5,
                    "current_price_inr": "102.00",
                    "broken_high_level_inr": "100.00",
                    "supporting_stop_reference_inr": "90.00",
                    "risk_per_share_inr": "12.00",
                    "breakout_distance": {"percent": "+2.00%", "state": "ABOVE_BROKEN_HIGH"},
                    "volume_analysis": {"breakout_volume": 1000, "rvol": "2.50x", "twenty_day_avg_volume": 400, "volume_expansion": true},
                    "price_action_quality": {"body_percent": "81.00%", "candle_direction": "BULLISH", "quality": "DECISIVE_BODY"},
                    "relative_strength": {"excess_return": "+1.00%", "relative_strength": "OUTPERFORMING", "return_20d": "+2.00%"},
                    "industry": "Financial Services",
                    "sector_participation": {"industry_candidate_count": 1, "industry_total_stocks": 10, "sector_participation_rate": "10.0%", "peer_candidates": ["AAA"]},
                    "invalidation_condition": "Daily close below stop"
                },
                "policy_decision": {
                    "disposition": "RESEARCH_CANDIDATE",
                    "decision_code": "SUPPORTED_CAUSAL_POLICY_PASSED",
                    "decision_identity_sha256": "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb",
                    "current_observation_identity_sha256": "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc",
                    "decision_policy": {"identifier": "supported-signal-decision-policy@v2", "identity_sha256": "dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd", "safety_policy_identifier": "supported-signal-safety-policy@v1"},
                    "causal_evidence": {"candidate_age_sessions": 5, "continuity_status": "SAME_EVENT", "invalidation_status": "NO_CONTRADICTION_OBSERVED", "level_relation": "ABOVE"},
                    "analytical_scope": [{"family": "FUNDAMENTALS_NEWS_SURVEILLANCE_AND_BROADER_PATTERNS", "disposition": "DEFERRED", "reason": "needs contracts"}]
                },
                "safety_eligibility": {"explanation_ledger": [{"rule_id": "CANONICAL_NSE_EQUITY_IDENTITY", "outcome": "PASS", "reason_code": "BOUND", "explanation": "identity bound", "derived_measurements": {}, "evidence_references": {}}]},
                "ai_guidance": {"allowed_claims": ["State the facts"], "forbidden_claims": ["Do not set targets"]}
            }],
            "other_stocks": []
        }
    })
}

fn analysis_page() -> Value {
    json!({
        "schema": "swing-analysis@v2",
        "latest_session": "2026-11-30",
        "report_identity_sha256": ANALYSIS_ID,
        "scan_result_identity_sha256": SCAN_ID,
        "scan_runtime_code_identity_sha256": RUNTIME_ID,
        "scan_timestamp": "2026-11-30T15:00:00Z",
        "policy": {"schema": "swing-analysis-policy@v1", "mode": "PROVISIONAL_RESEARCH", "gate_counts": {}, "outcome_counts": {"NOT_QUALIFIED": 1}},
        "research_tier": {"schema": "swing-analysis-research-tier@v1", "mode": "PROVISIONAL_RESEARCH", "tier_counts": {"RESEARCH_WATCH": 1}},
        "members": [{
            "symbol": "AAA",
            "isin": "INE000A01001",
            "exchange": "NSE",
            "analysis_identity_sha256": MEMBER_ID,
            "latest_session": "2026-11-30",
            "event_session": "2026-11-20",
            "atr20": "10.00",
            "atr_percent": "2.00",
            "history": {"first_session": "2025-11-24", "last_session": "2026-11-30", "sessions": 252},
            "provider_history": {"request_count": 1, "response_sha256s": ["eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee"], "retrieved_at": "2026-11-30T15:00:00Z"},
            "flags": [],
            "policy": {
                "outcome": "NOT_QUALIFIED",
                "failed_gates": ["WEEKLY_TREND_UP"],
                "gates": [
                    {"id": "ATR_AVAILABLE", "status": "PASS", "observed": "10.00", "requirement": "atr20 present"},
                    {"id": "VOLUME_EXPANSION", "status": "PASS", "observed": "2.50", "requirement": ">=1.50"},
                    {"id": "CANDLE_BODY_QUALITY", "status": "PASS", "observed": {"body_percent": "81.00", "direction": "BULLISH"}, "requirement": "bullish >=60%"},
                    {"id": "RETEST_CONFIRMED", "status": "PENDING", "observed": "NO_RETEST", "requirement": "state == RETEST_CONFIRMED"},
                    {"id": "WEEKLY_TREND_UP", "status": "FAIL", "observed": "DOWNTREND", "requirement": "weekly trend == UPTREND"},
                    {"id": "DEMAND_ZONE_VALID", "status": "PASS", "observed": {"zone_low": "90.00"}, "requirement": "zone available"},
                    {"id": "EXTENSION_WITHIN_2_ATR", "status": "PASS", "observed": "0.50", "requirement": "<=2.00"},
                    {"id": "RISK_POSITIVE", "status": "PASS", "observed": "1.20", "requirement": "close above stop"}
                ]
            },
            "research_tier": {
                "schema": "swing-analysis-research-tier@v1",
                "mode": "PROVISIONAL_RESEARCH",
                "tier": "RESEARCH_WATCH",
                "flags": ["RETEST_CONFIRMED_PENDING"],
                "hard_gates": [{"id": "RISK_WITHIN_3_5_ATR", "kind": "CRITICAL", "status": "PASS", "observed": "1.20", "requirement": "<=3.50 ATR"}],
                "soft_gates": [{"id": "VOLUME_EXPANSION", "observed": "2.50", "requirement": ">=1.50", "strength": "STRONG"}],
                "weak_soft_gates": []
            },
            "volume": {"event_volume": 1000, "prior_average": "400.00", "prior_median": "350.00", "prior_sessions": 20, "ratio": "2.50"},
            "weekly": {"trend": "DOWNTREND", "twenty_week_average": "99.00", "last_week_close": "102.00", "above_twenty_week_average": true, "weeks": 10, "sessions": 50},
            "retest": {"state": "NO_RETEST", "sessions_after_event": 5, "last_close": "102.00", "low_since_event": "95.00"},
            "demand_zone": {"low": "90.00", "high": "95.00", "kind": "LAST_BEARISH_CANDLE", "origin_session": "2026-11-18", "tested_after_event": false},
            "levels": {"broken_high": "100.00", "display_stop": "90.00", "structural_stop": "89.00", "structural_stop_source": "POLICY_STRUCTURAL", "risk_per_share": "12.00", "risk_atr": "1.20", "extension_atr": "0.50", "support_distance_atr": "0.20", "resistance_distance_atr": "0.30", "nearest_resistance": {"kind": "SWING_HIGH", "last_session": "2026-10-01", "price": "105.00", "touches": 3}, "support": [], "resistance": []}
        }]
    })
}

fn research_page() -> Value {
    json!({
        "contract_version": "agent-current-research-run@v2",
        "jointly_comparable": false,
        "comparison_reason": "Independent current observations.",
        "limitations": ["Context not acquired."],
        "members": [{
            "requested_symbol": "AAA",
            "canonical_stock": {
                "effective_symbol": "AAA",
                "exchange": "NSE",
                "isin": "INE000A01001",
                "mapping_identity_sha256": MEMBER_ID
            },
            "research_status": "NOT_READY",
            "research_code": "QUESTION_NOT_READY",
            "research_stage": "complete",
            "selected_evidence_end_session": "2026-11-30",
            "latest_official_completed_session": "2026-11-30",
            "lag_official_sessions": 0,
            "price_basis": "BHARATSTOCK_SOURCE_REPORTED_OHLC",
            "data_selection_time": "2026-11-30T15:15:30Z",
            "research_evidence_known_at": "2026-11-30T15:15:32Z",
            "research_result_identity_sha256": MEMBER_ID,
            "context": [{"feature": "EVENT_NOTICES", "availability": "NOT_ATTEMPTED", "reason": "RETAINED_CONTEXT_NOT_PROVIDED"}],
            "features": {
                "MARKET_STRUCTURE": {
                    "availability": "OBSERVED",
                    "support": "SUPPORTED",
                    "comparability": "SUPPORTED",
                    "fact": {"session": "2026-11-30", "trend": "UPTREND"},
                    "known_at": "2026-11-30T15:15:32Z",
                    "source_profile": "BHARATSTOCK_CAPTURE_FORWARD_DAILY_V3"
                }
            }
        }]
    })
}

fn open_app(cx: &mut TestAppContext, fixture: &Fixture) -> (WindowHandle<Root>, Entity<AppState>) {
    let root = fixture.root.clone();
    let export = fixture.export.clone();
    let config = fixture.config.clone();
    cx.update(|cx| {
        gpui_kit::init(cx);
        let bounds = Bounds {
            origin: Point::default(),
            size: size(px(1360.), px(900.)),
        };
        let (window, content) = gpui_kit::open_window(
            WindowOptions {
                window_bounds: Some(WindowBounds::Windowed(bounds)),
                ..Default::default()
            },
            cx,
            move |_, cx| {
                let root = root.clone();
                let export = export.clone();
                let config = config.clone();
                cx.new(move |cx| {
                    AppState::with_paths(root.clone(), export.clone(), config.clone(), None, cx)
                })
            },
        )
        .expect("window");
        (window.downcast::<Root>().expect("Root"), content)
    })
}

#[gpui_kit::test]
fn home_is_default_and_links_to_daily_and_reports(cx: &mut TestAppContext) {
    let fixture = Fixture::new();
    let (handle, content) = open_app(cx, &fixture);
    cx.update_window(handle.into(), |_, window, cx| {
        window.draw(cx).clear(cx);
        assert_eq!(content.read(cx).screen, Screen::Home);
        assert!(window.try_find("home-open-daily").is_some());
        assert!(window.try_find("home-open-report").is_some());
        assert!(window.try_find("candidate-AAA").is_some());
        assert!(window.try_find("home-watchlist").is_some());
        assert!(window.try_find("home-data-health").is_some());
        assert!(window.try_find("home-timers").is_some());
        let session_label = window
            .find("home-session-subtitle")
            .label()
            .unwrap_or_default()
            .to_string();
        assert!(session_label.contains("2026-11-30"));
        for id in [
            "home-context-global_macro",
            "home-context-news_sentiment",
            "home-context-fii_dii",
            "home-context-fundamentals",
        ] {
            let label = window.find(id).label().unwrap_or_default().to_string();
            assert!(label.contains("NOT_IMPLEMENTED"), "{id}: {label}");
        }
        content.update(cx, |state, cx| {
            state.session = None;
            state.show_home(cx);
        });
        window.draw(cx).clear(cx);
        assert!(content.read(cx).session.is_some());
        window.click("home-open-daily", cx);
        window.draw(cx).clear(cx);
        assert_eq!(content.read(cx).screen, Screen::Daily);
        window.click("open-home", cx);
        window.draw(cx).clear(cx);
        assert_eq!(content.read(cx).screen, Screen::Home);
        window.click("home-open-report", cx);
        window.draw(cx).clear(cx);
        assert_eq!(content.read(cx).screen, Screen::Report);
    })
    .unwrap();
}

#[gpui_kit::test]
fn actions_screen_is_a_bounded_read_only_launcher(cx: &mut TestAppContext) {
    let fixture = Fixture::new();
    let (handle, content) = open_app(cx, &fixture);
    cx.update_window(handle.into(), |_, window, cx| {
        window.draw(cx).clear(cx);
        window.click("open-actions", cx);
        window.draw(cx).clear(cx);
        assert_eq!(content.read(cx).screen, Screen::Actions);
        assert_eq!(content.read(cx).actions.mode, ActionMode::Coverage);
        assert!(window.try_find("actions-run-range").is_some());
        assert!(window.try_find("actions-form-coverage").is_some());
        assert!(window.try_find("actions-mode-watchlist").is_none());

        // Empty dates fail closed before any process can start.
        window.click("actions-run-range", cx);
        window.draw(cx).clear(cx);
        let state = content.read(cx);
        assert!(state.actions.running.is_none());
        assert!(state.actions.outcome.is_none());
        let message = window
            .find("actions-message")
            .label()
            .unwrap_or_default()
            .to_string();
        assert!(message.contains("invalid date range"), "message: {message}");

        window.click("actions-mode-query", cx);
        window.draw(cx).clear(cx);
        assert_eq!(content.read(cx).actions.mode, ActionMode::Query);
        assert!(window.try_find("actions-form-query").is_some());
        assert!(window.try_find("actions-form-coverage").is_none());
        window.click("actions-universe", cx);
        window.draw(cx).clear(cx);
        assert!(content.read(cx).actions.universe);

        // Running, cancel, command provenance and bounded result are explicit.
        let cancel = Arc::new(AtomicBool::new(false));
        let observed = cancel.clone();
        let command = ActionCommand {
            label: "Query 2026-12-01..2026-12-01 1d".to_string(),
            executable: "~/.venv/bin/market-data".to_string(),
            arguments: vec![
                "query".to_string(),
                "--storage-root".to_string(),
                "<storage-root>".to_string(),
                "--max-rows".to_string(),
                "30".to_string(),
            ],
        };
        let long_stdout = (0..205)
            .map(|index| format!("row-{index}"))
            .collect::<Vec<_>>()
            .join("\n");
        content.update(cx, |state, cx| {
            state.actions.running = Some(RunningAction {
                started_at: "2026-12-02T00:00:00Z".to_string(),
                command: command.clone(),
                cancel: cancel.clone(),
            });
            state.actions.outcome = Some(ActionOutcome {
                command: command.clone(),
                success: false,
                cancelled: false,
                timed_out: false,
                exit_code: Some(4),
                elapsed_ms: 12,
                stdout: long_stdout,
                stderr: "request_invalid".to_string(),
                stdout_truncated: false,
                stderr_truncated: false,
                failure_reason: "exit 4".to_string(),
            });
            cx.notify();
        });
        window.draw(cx).clear(cx);
        assert!(window.try_find("actions-cancel").is_some());
        assert!(window.try_find("actions-output-stdout").is_some());
        assert!(window.try_find("actions-output-stderr").is_some());
        let display_note = window
            .find("actions-truncated-stdout")
            .label()
            .unwrap_or_default()
            .to_string();
        assert!(
            display_note.contains("Showing the first 200 of 205 lines"),
            "note: {display_note}"
        );
        assert!(
            display_note.contains("retained only for this run"),
            "note: {display_note}"
        );
        content.update(cx, |state, cx| {
            if let Some(outcome) = &mut state.actions.outcome {
                outcome.stdout_truncated = true;
            }
            cx.notify();
        });
        window.draw(cx).clear(cx);
        let capture_note = window
            .find("actions-truncated-stdout")
            .label()
            .unwrap_or_default()
            .to_string();
        assert!(
            capture_note.contains("capture limit was reached"),
            "note: {capture_note}"
        );
        let running_command = window
            .find("actions-running-command")
            .label()
            .unwrap_or_default()
            .to_string();
        assert!(running_command.contains("~/.venv/bin/market-data"));
        assert!(running_command.contains("<storage-root>"));
        let result_command = window
            .find("actions-result-command")
            .label()
            .unwrap_or_default()
            .to_string();
        assert!(result_command.contains("Query 2026-12-01..2026-12-01 1d"));
        assert_eq!(window.find("actions-result-status").label(), Some("FAILED"));
        assert_eq!(window.find("actions-result-reason").label(), Some("exit 4"));
        window.click("actions-cancel", cx);
        assert!(observed.load(Ordering::Relaxed));

        window.click("actions-open-home", cx);
        window.draw(cx).clear(cx);
        assert_eq!(content.read(cx).screen, Screen::Home);
    })
    .unwrap();
}

#[gpui_kit::test]
fn home_rediscovers_a_newer_session_on_entry(cx: &mut TestAppContext) {
    let fixture = Fixture::new();
    let (handle, content) = open_app(cx, &fixture);
    cx.update_window(handle.into(), |_, window, cx| {
        window.draw(cx).clear(cx);
        assert_eq!(
            content
                .read(cx)
                .session
                .as_ref()
                .map(|session| session.session.clone()),
            Some("2026-11-30".to_string())
        );
        let source = fixture.root.join("daily-scan/scan-2026-11-30.json");
        let mut value: Value = serde_json::from_slice(&fs::read(&source).unwrap()).unwrap();
        value["scan"]["scan_timestamp"] = json!("2026-12-01T15:00:00Z");
        fs::write(
            fixture.root.join("daily-scan/scan-2026-12-01.json"),
            serde_json::to_vec_pretty(&value).unwrap(),
        )
        .unwrap();
        window.click("open-home", cx);
    })
    .unwrap();

    cx.update_window(handle.into(), |_, _, cx| {
        let state = content.read(cx);
        assert_eq!(
            state
                .session
                .as_ref()
                .map(|session| session.session.clone()),
            Some("2026-12-01".to_string())
        );
        assert!(state.sessions.iter().any(|session| session == "2026-12-01"));
    })
    .unwrap();
}

#[gpui_kit::test]
fn home_handles_invalid_scan(cx: &mut TestAppContext) {
    let fixture = Fixture::new();
    fs::write(fixture.root.join("daily-scan/scan-2026-11-30.json"), b"{}").unwrap();
    let (handle, content) = open_app(cx, &fixture);
    cx.update_window(handle.into(), |_, window, cx| {
        window.draw(cx).clear(cx);
        assert_eq!(content.read(cx).screen, Screen::Home);
        assert!(window.try_find("home-scan-unavailable").is_some());
        let label = window
            .find("home-context-global_macro")
            .label()
            .unwrap_or_default()
            .to_string();
        assert!(label.contains("NOT_IMPLEMENTED"));
    })
    .unwrap();
}

#[gpui_kit::test]
fn dashboard_opens_a_candidate_and_renders_the_dossier(cx: &mut TestAppContext) {
    let fixture = Fixture::new();
    let (handle, content) = open_app(cx, &fixture);
    cx.update_window(handle.into(), |_, window, cx| {
        window.draw(cx).clear(cx);
        assert_eq!(content.read(cx).screen, Screen::Home);
        window.click("open-daily", cx);
        window.draw(cx).clear(cx);
        assert_eq!(content.read(cx).screen, Screen::Daily);
        window.click("back-dashboard", cx);
        window.draw(cx).clear(cx);
        assert_eq!(content.read(cx).screen, Screen::Dashboard);
        assert!(
            content.read(cx).session.is_some(),
            "session missing: {:?}",
            content.read(cx).error
        );
        assert!(
            window.try_find("open-report").is_some(),
            "open-report missing"
        );
        assert!(
            window.try_find("candidate-AAA").is_some(),
            "candidate missing"
        );
        window.click("candidate-AAA", cx);
        window.draw(cx).clear(cx);
        assert_eq!(content.read(cx).screen, Screen::Stock("AAA".to_string()));
        assert!(
            content
                .read(cx)
                .session
                .as_ref()
                .expect("session")
                .research
                .is_available()
        );
        assert!(window.try_find("stock-back").is_some());
        assert!(window.try_find("research-observation").is_some());
        assert!(window.try_find("decision-context").is_some());
        window.click("stock-back", cx);
        window.draw(cx).clear(cx);
        assert_eq!(content.read(cx).screen, Screen::Dashboard);
    })
    .unwrap();
}

#[gpui_kit::test]
fn report_button_opens_the_published_report(cx: &mut TestAppContext) {
    let fixture = Fixture::new();
    let daily = fixture.root.join("daily-scan");
    for name in ["scan", "analysis", "research"] {
        fs::copy(
            daily.join(format!("{name}-2026-11-30.json")),
            daily.join(format!("{name}-2026-12-01.json")),
        )
        .unwrap();
    }
    fs::write(
        daily.join("report-2026-12-01.md"),
        "# Second report\n\nSecond boundary.\n",
    )
    .unwrap();
    let (handle, content) = open_app(cx, &fixture);
    cx.update_window(handle.into(), |_, window, cx| {
        window.draw(cx).clear(cx);
        window.click("open-report", cx);
        window.draw(cx).clear(cx);
        assert_eq!(content.read(cx).screen, Screen::Report);
    })
    .unwrap();
    cx.run_until_parked();
    cx.update_window(handle.into(), |_, window, cx| {
        window.draw(cx).clear(cx);
        assert!(window.try_find("published-report-screen").is_some());
        let second = rendered_text(window);
        assert!(second.contains("Second report"), "{second}");
        window.click("session-2026-11-30", cx);
        window.draw(cx).clear(cx);
        assert_eq!(content.read(cx).screen, Screen::Report);
    })
    .unwrap();
    cx.run_until_parked();
    cx.update_window(handle.into(), |_, window, cx| {
        window.draw(cx).clear(cx);
        let text = rendered_text(window);
        assert!(text.contains("Research pass"), "{text}");
        assert!(text.contains("Candidates"), "{text}");
        assert!(text.contains("first item"), "{text}");
        assert!(!text.contains("**Boundary"), "raw bold remained: {text}");
        assert!(!text.contains("| Metric"), "raw table remained: {text}");
        assert_eq!(
            content
                .read(cx)
                .session
                .as_ref()
                .map(|session| session.session.as_str()),
            Some("2026-11-30")
        );
        let today = content.read(cx).daily.today_for_ui();
        let today_id = format!("session-{today}");
        window.click(today_id, cx);
        window.draw(cx).clear(cx);
        assert_eq!(content.read(cx).screen, Screen::Report);
        assert!(content.read(cx).session.is_none());
        assert!(content.read(cx).notice.is_some());
    })
    .unwrap();
}

#[gpui_kit::test]
fn export_button_writes_the_session_file(cx: &mut TestAppContext) {
    let fixture = Fixture::new();
    let (handle, _content) = open_app(cx, &fixture);
    cx.update_window(handle.into(), |_, window, cx| {
        window.draw(cx).clear(cx);
        window.click("export-json", cx);
        window.draw(cx).clear(cx);
    })
    .unwrap();
    let path = fixture.export.join("swing-research-2026-11-30.json");
    assert!(path.exists(), "expected export at {}", path.display());
}

#[gpui_kit::test]
fn missing_storage_root_shows_an_error_instead_of_panicking(cx: &mut TestAppContext) {
    let fixture = Fixture::new();
    let missing = fixture.root.join("does-not-exist");
    let export = fixture.export.clone();
    let config = fixture.config.clone();
    cx.update(|cx| {
        gpui_kit::init(cx);
        let bounds = Bounds {
            origin: Point::default(),
            size: size(px(1360.), px(900.)),
        };
        let (window, content) = gpui_kit::open_window(
            WindowOptions {
                window_bounds: Some(WindowBounds::Windowed(bounds)),
                ..Default::default()
            },
            cx,
            move |_, cx| {
                let missing = missing.clone();
                let export = export.clone();
                let config = config.clone();
                cx.new(move |cx| {
                    AppState::with_paths(missing.clone(), export.clone(), config.clone(), None, cx)
                })
            },
        )
        .expect("window");
        let handle = window.downcast::<Root>().expect("Root");
        cx.update_window(handle.into(), |_, window, cx| {
            window.draw(cx).clear(cx);
            assert!(content.read(cx).error.is_some());
        })
        .unwrap();
    });
}

#[gpui_kit::test]
fn daily_workspace_renders_four_views_watchlist_and_run_states(cx: &mut TestAppContext) {
    let fixture = Fixture::new();
    let (handle, content) = open_app(cx, &fixture);
    cx.update_window(handle.into(), |_, window, cx| {
        window.draw(cx).clear(cx);
        window.click("open-daily", cx);
        window.draw(cx).clear(cx);
        assert_eq!(content.read(cx).screen, Screen::Daily);
        content.update(cx, |state, cx| {
            state.daily.day = "2026-11-30".to_string();
            state.daily.refresh(&fixture.root);
            cx.notify();
        });
        window.draw(cx).clear(cx);
        assert!(
            content.read(cx).main_scroll.max_offset().y > px(100.),
            "daily content should be taller than the viewport: {}",
            content.read(cx).main_scroll.max_offset().y
        );
        for id in [
            "daily-tab-premarket",
            "daily-tab-main_scan",
            "daily-tab-post_market",
            "daily-tab-custom",
        ] {
            assert!(window.try_find(id).is_some(), "daily tab {id} missing");
        }
        assert_eq!(
            content
                .read(cx)
                .daily
                .status(crate::screens::daily::DailyView::MainScan)
                .state,
            crate::screens::daily::RunState::Generated
        );
        assert_eq!(
            content
                .read(cx)
                .daily
                .status(crate::screens::daily::DailyView::PostMarket)
                .state,
            crate::screens::daily::RunState::Generated
        );
        window.click("scroll-down", cx);
        window.draw(cx).clear(cx);
        assert!(
            content.read(cx).main_scroll.offset().y < px(0.),
            "scroll-down should move the viewport: {}",
            content.read(cx).main_scroll.offset().y
        );
        window.click("scroll-up", cx);
        window.draw(cx).clear(cx);
        assert_eq!(content.read(cx).main_scroll.offset().y, px(0.));
        window.click("daily-tab-main_scan", cx);
        window.draw(cx).clear(cx);
        assert!(
            window.try_find("daily-candidate-AAA").is_some(),
            "main scan should render the retained candidate"
        );
        window.click("daily-tab-post_market", cx);
        window.draw(cx).clear(cx);
        assert!(window.try_find("Open full dashboard").is_some());
        window.click("daily-tab-custom", cx);
        window.draw(cx).clear(cx);
        assert_eq!(
            content.read(cx).daily.view,
            crate::screens::daily::DailyView::Custom
        );
        content.update(cx, |state, cx| {
            state.daily.add_watchlist("TCS", "2026-12-01T03:00:00Z");
            cx.notify();
        });
        assert_eq!(content.read(cx).daily.watchlist.symbols(), ["TCS"]);
        window.draw(cx).clear(cx);
        assert!(window.try_find("watchlist-up-0").is_some());
        assert!(window.try_find("watchlist-remove-0").is_some());
        assert!(window.try_find("install-timers").is_some());
        assert!(window.try_find("generate-custom-2026-11-30").is_some());
    })
    .unwrap();
}

#[gpui_kit::test]
fn daily_generate_premarket_records_a_generated_run(cx: &mut TestAppContext) {
    use crate::runner::RunnerConfig;
    use std::os::unix::fs::PermissionsExt;

    let fixture = Fixture::new();
    let script = fixture._dir.path().join("market-data");
    fs::write(
        &script,
        r#"#!/bin/sh
set -eu
mkdir -p "$SWING_STORAGE_ROOT/daily-scan/desktop"
cat > "$SWING_STORAGE_ROOT/daily-scan/desktop/premarket-2026-11-30.json" <<'JSON'
{"schema":"premarket-brief@v1","status":"GENERATED","reason":null,"for_session":"2026-11-30","as_of_session":"2026-11-30","generated_at":"2026-12-01T03:00:00Z","prior_context":{},"watchlist":{"availability":"NOT_CONFIGURED","symbols":[]},"event_context":{},"unavailable_families":[],"limitations":[]}
JSON
"#,
    )
    .unwrap();
    fs::set_permissions(&script, fs::Permissions::from_mode(0o700)).unwrap();
    let (handle, content) = open_app(cx, &fixture);
    cx.update_window(handle.into(), |_, window, cx| {
        content.update(cx, |state, cx| {
            state.screen = Screen::Daily;
            state.daily.day = "2026-11-30".to_string();
            state.daily.test_clock = Some(("2026-11-30".to_string(), 7 * 60));
            state.daily.refresh(&fixture.root);
            state.runner = RunnerConfig {
                repo_root: fixture._dir.path().to_path_buf(),
                market_data_bin: script.clone(),
                storage_root: fixture.root.clone(),
                watchlist_file: None,
            };
            cx.notify();
        });
        window.draw(cx).clear(cx);
        window.click("generate-premarket-2026-11-30", cx);
    })
    .unwrap();
    cx.run_until_parked();
    cx.update_window(handle.into(), |_, window, cx| {
        window.draw(cx).clear(cx);
        assert_eq!(
            content
                .read(cx)
                .daily
                .status(crate::screens::daily::DailyView::Premarket)
                .state,
            crate::screens::daily::RunState::Generated
        );
        let records = content.read(cx).daily.history.records();
        assert!(!records.is_empty());
        assert_eq!(records[0].view, "premarket");
        assert_eq!(records[0].state, "GENERATED");
        assert!(
            fixture
                .root
                .join("daily-scan/desktop/premarket-2026-11-30.json")
                .is_file()
        );
    })
    .unwrap();
}

#[gpui_kit::test]
fn selecting_a_sidebar_session_updates_the_daily_date(cx: &mut TestAppContext) {
    let fixture = Fixture::new();
    let (handle, content) = open_app(cx, &fixture);
    cx.update_window(handle.into(), |_, window, cx| {
        content.update(cx, |state, cx| {
            state.daily.day = "2026-12-02".to_string();
            state.daily.test_clock = Some(("2026-12-02".to_string(), 9 * 60));
            cx.notify();
        });
        window.draw(cx).clear(cx);
        window.click("session-2026-11-30", cx);
    })
    .unwrap();

    cx.update_window(handle.into(), |_, window, cx| {
        window.draw(cx).clear(cx);
        assert_eq!(content.read(cx).daily.day, "2026-11-30");
    })
    .unwrap();
}

#[gpui_kit::test]
fn today_sidebar_entry_opens_the_daily_view(cx: &mut TestAppContext) {
    let fixture = Fixture::new();
    let (handle, content) = open_app(cx, &fixture);
    cx.update_window(handle.into(), |_, window, cx| {
        content.update(cx, |state, cx| {
            state.screen = Screen::Daily;
            state.daily.day = "2026-12-02".to_string();
            state.daily.test_clock = Some(("2026-12-02".to_string(), 9 * 60));
            cx.notify();
        });
        window.draw(cx).clear(cx);
        assert!(content.read(cx).sidebar_selected("2026-12-02"));
        assert!(window.try_find("session-2026-12-02").is_some());
        window.click("session-2026-12-02", cx);
    })
    .unwrap();

    cx.update_window(handle.into(), |_, window, cx| {
        window.draw(cx).clear(cx);
        let state = content.read(cx);
        assert_eq!(state.daily.day, "2026-12-02");
        assert_eq!(state.screen, Screen::Daily);
        assert!(state.session.is_none());
    })
    .unwrap();
}

#[gpui_kit::test]
fn post_market_generate_waits_for_today_scan(cx: &mut TestAppContext) {
    let fixture = Fixture::new();
    let (handle, content) = open_app(cx, &fixture);
    cx.update_window(handle.into(), |_, _, cx| {
        content.update(cx, |state, cx| {
            state.daily.day = "2026-12-02".to_string();
            state.daily.test_clock = Some(("2026-12-02".to_string(), 17 * 60 + 30));
            state.daily.session = None;
            state.daily.session_error = None;
            state.daily_generate(crate::screens::daily::DailyView::PostMarket, cx);
        });
    })
    .unwrap();

    cx.update_window(handle.into(), |_, _, cx| {
        let state = content.read(cx);
        assert!(state.daily.running.is_none());
        assert!(
            state
                .daily
                .history_message
                .as_deref()
                .unwrap_or_default()
                .contains("regular scan")
        );
    })
    .unwrap();
}

#[gpui_kit::test]
fn past_date_generate_is_blocked_before_start(cx: &mut TestAppContext) {
    let fixture = Fixture::new();
    let (handle, content) = open_app(cx, &fixture);
    cx.update_window(handle.into(), |_, _, cx| {
        content.update(cx, |state, cx| {
            state.daily.day = "2026-11-29".to_string();
            state.daily.test_clock = Some(("2026-11-30".to_string(), 7 * 60));
            state.daily_generate(crate::screens::daily::DailyView::Premarket, cx);
        });
    })
    .unwrap();

    cx.update_window(handle.into(), |_, _, cx| {
        let state = content.read(cx);
        assert!(state.daily.running.is_none());
        assert!(
            state
                .daily
                .history_message
                .as_deref()
                .unwrap_or_default()
                .contains("same day")
        );
    })
    .unwrap();
}

#[gpui_kit::test]
fn corrupt_daily_artifacts_are_failed_not_generated(cx: &mut TestAppContext) {
    let fixture = Fixture::new();
    fs::write(fixture.root.join("daily-scan/scan-2026-11-30.json"), b"{}").unwrap();
    fs::write(
        fixture.root.join("daily-scan/analysis-2026-11-30.json"),
        b"not-json",
    )
    .unwrap();
    let (handle, content) = open_app(cx, &fixture);
    cx.update_window(handle.into(), |_, window, cx| {
        content.update(cx, |state, cx| {
            state.screen = Screen::Daily;
            state.daily.day = "2026-11-30".to_string();
            state.daily.refresh(&fixture.root);
            cx.notify();
        });
        window.draw(cx).clear(cx);
        assert_eq!(
            content
                .read(cx)
                .daily
                .status(crate::screens::daily::DailyView::MainScan)
                .state,
            crate::screens::daily::RunState::Failed
        );
        assert_eq!(
            content
                .read(cx)
                .daily
                .status(crate::screens::daily::DailyView::PostMarket)
                .state,
            crate::screens::daily::RunState::Failed
        );
    })
    .unwrap();
    cx.update_window(handle.into(), |_, _, cx| {
        content.update(cx, |state, cx| {
            state.daily.test_clock = Some(("2026-11-30".to_string(), 17 * 60 + 30));
            state.daily_generate(crate::screens::daily::DailyView::PostMarket, cx);
        });
    })
    .unwrap();
    cx.update_window(handle.into(), |_, _, cx| {
        let state = content.read(cx);
        assert!(state.daily.running.is_none());
        assert!(
            state
                .daily
                .history_message
                .as_deref()
                .unwrap_or_default()
                .contains("regular scan")
        );
    })
    .unwrap();
}

#[gpui_kit::test]
fn identity_less_daily_artifacts_are_failed(cx: &mut TestAppContext) {
    let fixture = Fixture::new();
    fs::write(
        fixture.root.join("daily-scan/scan-2026-11-30.json"),
        br#"{"schema":"swing-trade-scan@v3"}"#,
    )
    .unwrap();
    fs::write(
        fixture.root.join("daily-scan/analysis-2026-11-30.json"),
        br#"{"schema":"swing-analysis@v2","latest_session":"2026-11-30"}"#,
    )
    .unwrap();
    let (handle, content) = open_app(cx, &fixture);
    cx.update_window(handle.into(), |_, window, cx| {
        content.update(cx, |state, cx| {
            state.daily.day = "2026-11-30".to_string();
            state.daily.refresh(&fixture.root);
            cx.notify();
        });
        window.draw(cx).clear(cx);
        assert_eq!(
            content
                .read(cx)
                .daily
                .status(crate::screens::daily::DailyView::MainScan)
                .state,
            crate::screens::daily::RunState::Failed
        );
        assert_eq!(
            content
                .read(cx)
                .daily
                .status(crate::screens::daily::DailyView::PostMarket)
                .state,
            crate::screens::daily::RunState::Failed
        );
    })
    .unwrap();
    cx.update_window(handle.into(), |_, _, cx| {
        content.update(cx, |state, cx| {
            state.daily.test_clock = Some(("2026-11-30".to_string(), 17 * 60 + 30));
            state.daily_generate(crate::screens::daily::DailyView::PostMarket, cx);
        });
    })
    .unwrap();
    cx.update_window(handle.into(), |_, _, cx| {
        let state = content.read(cx);
        assert!(state.daily.running.is_none());
        assert!(
            state
                .daily
                .history_message
                .as_deref()
                .unwrap_or_default()
                .contains("regular scan")
        );
    })
    .unwrap();
}

#[gpui_kit::test]
fn unsupported_scan_schema_blocks_post_market(cx: &mut TestAppContext) {
    let fixture = Fixture::new();
    fs::write(
        fixture.root.join("daily-scan/scan-2026-11-30.json"),
        br#"{"schema":"swing-trade-scan@v4"}"#,
    )
    .unwrap();
    let (handle, content) = open_app(cx, &fixture);
    cx.update_window(handle.into(), |_, window, cx| {
        content.update(cx, |state, cx| {
            state.daily.day = "2026-11-30".to_string();
            state.daily.test_clock = Some(("2026-11-30".to_string(), 17 * 60 + 30));
            state.daily.refresh(&fixture.root);
            cx.notify();
        });
        window.draw(cx).clear(cx);
        assert_eq!(
            content
                .read(cx)
                .daily
                .status(crate::screens::daily::DailyView::MainScan)
                .state,
            crate::screens::daily::RunState::Failed
        );
        content.update(cx, |state, cx| {
            state.daily_generate(crate::screens::daily::DailyView::PostMarket, cx);
        });
    })
    .unwrap();
    cx.update_window(handle.into(), |_, _, cx| {
        let state = content.read(cx);
        assert!(state.daily.running.is_none());
        assert!(
            state
                .daily
                .history_message
                .as_deref()
                .unwrap_or_default()
                .contains("regular scan")
        );
    })
    .unwrap();
}

#[gpui_kit::test]
fn valid_today_scan_allows_post_market_view(cx: &mut TestAppContext) {
    let fixture = Fixture::new();
    let (handle, content) = open_app(cx, &fixture);
    cx.update_window(handle.into(), |_, _, cx| {
        content.update(cx, |state, _cx| {
            state.daily.day = "2026-11-30".to_string();
            state.daily.test_clock = Some(("2026-11-30".to_string(), 17 * 60 + 30));
            state.daily.refresh(&fixture.root);
            assert!(
                state
                    .daily
                    .generation_block_reason(crate::screens::daily::DailyView::PostMarket)
                    .is_none()
            );
        });
    })
    .unwrap();
}

#[gpui_kit::test]
fn selecting_today_keeps_a_storage_root_error(cx: &mut TestAppContext) {
    let fixture = Fixture::new();
    fs::remove_dir_all(&fixture.root).unwrap();
    fs::write(&fixture.root, b"not a directory").unwrap();
    let (handle, content) = open_app(cx, &fixture);
    cx.update_window(handle.into(), |_, window, cx| {
        window.draw(cx).clear(cx);
        assert_eq!(content.read(cx).screen, Screen::Home);
        assert!(content.read(cx).error.is_some());
        assert!(window.try_find("home-empty-open-daily").is_some());
        assert!(window.try_find("home-watchlist").is_some());
        let label = window
            .find("home-context-global_macro")
            .label()
            .unwrap_or_default()
            .to_string();
        assert!(label.contains("NOT_IMPLEMENTED"));
        let today = content.read(cx).daily.today_for_ui();
        let today_id = format!("session-{today}");
        window.click(today_id, cx);
    })
    .unwrap();
    cx.update_window(handle.into(), |_, _, cx| {
        assert!(content.read(cx).error.is_some());
    })
    .unwrap();
}

#[gpui_kit::test]
fn selecting_today_keeps_a_daily_scan_discovery_error(cx: &mut TestAppContext) {
    let fixture = Fixture::new();
    fs::remove_dir_all(fixture.root.join("daily-scan")).unwrap();
    let (handle, content) = open_app(cx, &fixture);
    cx.update_window(handle.into(), |_, window, cx| {
        window.draw(cx).clear(cx);
        assert!(content.read(cx).error.is_some());
        let today = content.read(cx).daily.today_for_ui();
        let today_id = format!("session-{today}");
        window.click(today_id, cx);
    })
    .unwrap();
    cx.update_window(handle.into(), |_, _, cx| {
        assert!(content.read(cx).error.is_some());
    })
    .unwrap();
}

#[gpui_kit::test]
fn symlinked_scan_file_blocks_post_market(cx: &mut TestAppContext) {
    let fixture = Fixture::new();
    let scan = fixture.root.join("daily-scan/scan-2026-11-30.json");
    let outside = fixture._dir.path().join("outside-scan.json");
    fs::copy(&scan, &outside).unwrap();
    fs::remove_file(&scan).unwrap();
    std::os::unix::fs::symlink(&outside, &scan).unwrap();
    let (handle, content) = open_app(cx, &fixture);
    cx.update_window(handle.into(), |_, _, cx| {
        content.update(cx, |state, cx| {
            state.daily.day = "2026-11-30".to_string();
            state.daily.test_clock = Some(("2026-11-30".to_string(), 17 * 60 + 30));
            state.daily.refresh(&fixture.root);
            state.daily_generate(crate::screens::daily::DailyView::PostMarket, cx);
        });
    })
    .unwrap();
    cx.update_window(handle.into(), |_, _, cx| {
        let state = content.read(cx);
        assert!(state.daily.running.is_none());
        assert!(state.daily.history_message.is_some());
    })
    .unwrap();
}

#[gpui_kit::test]
fn symlinked_daily_scan_fails_closed(cx: &mut TestAppContext) {
    let fixture = Fixture::new();
    let outside = fixture._dir.path().join("outside-daily");
    fs::rename(fixture.root.join("daily-scan"), &outside).unwrap();
    std::os::unix::fs::symlink(&outside, fixture.root.join("daily-scan")).unwrap();
    let (handle, content) = open_app(cx, &fixture);
    cx.update_window(handle.into(), |_, window, cx| {
        content.update(cx, |state, cx| {
            state.daily.day = "2026-11-30".to_string();
            state.daily.refresh(&fixture.root);
            cx.notify();
        });
        window.draw(cx).clear(cx);
        for view in [
            crate::screens::daily::DailyView::MainScan,
            crate::screens::daily::DailyView::PostMarket,
        ] {
            assert_eq!(
                content.read(cx).daily.status(view).state,
                crate::screens::daily::RunState::Failed
            );
        }
    })
    .unwrap();
    cx.update_window(handle.into(), |_, _, cx| {
        content.update(cx, |state, cx| {
            state.daily.test_clock = Some(("2026-11-30".to_string(), 17 * 60 + 30));
            state.daily_generate(crate::screens::daily::DailyView::PostMarket, cx);
        });
    })
    .unwrap();
    cx.update_window(handle.into(), |_, _, cx| {
        let state = content.read(cx);
        assert!(state.daily.running.is_none());
        assert!(state.daily.history_message.is_some());
    })
    .unwrap();
}

#[gpui_kit::test]
fn failed_custom_result_stays_failed_even_with_a_prior_source(cx: &mut TestAppContext) {
    use crate::runner::RunnerConfig;
    use std::os::unix::fs::PermissionsExt;

    let fixture = Fixture::new();
    let script = fixture._dir.path().join("market-data");
    fs::write(
        &script,
        r#"#!/bin/sh
cat <<'JSON'
{"contract_version":"agent-current-research-run@v2","members":[{"latest_official_completed_session":"2026-11-27","selected_evidence_end_session":"2026-11-27","research_status":"NOT_READY","research_code":"QUESTION_NOT_READY","research_result_identity_sha256":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}]}
JSON
exit 1
"#,
    )
    .unwrap();
    fs::set_permissions(&script, fs::Permissions::from_mode(0o700)).unwrap();
    let (handle, content) = open_app(cx, &fixture);
    cx.update_window(handle.into(), |_, window, cx| {
        content.update(cx, |state, cx| {
            state.screen = Screen::Daily;
            state.daily.view = crate::screens::daily::DailyView::Custom;
            state.daily.day = "2026-11-30".to_string();
            state.daily.custom_symbol = "TCS".to_string();
            state.custom_input = None;
            state.runner = RunnerConfig {
                repo_root: fixture._dir.path().to_path_buf(),
                market_data_bin: script.clone(),
                storage_root: fixture.root.clone(),
                watchlist_file: None,
            };
            state.daily_generate(crate::screens::daily::DailyView::Custom, cx);
            cx.notify();
        });
        window.draw(cx).clear(cx);
    })
    .unwrap();
    cx.run_until_parked();
    cx.update_window(handle.into(), |_, window, cx| {
        window.draw(cx).clear(cx);
        assert_eq!(
            content
                .read(cx)
                .daily
                .status(crate::screens::daily::DailyView::Custom)
                .state,
            crate::screens::daily::RunState::Failed
        );
    })
    .unwrap();
}

#[gpui_kit::test]
fn symlinked_desktop_directory_is_not_read(cx: &mut TestAppContext) {
    let fixture = Fixture::new();
    let outside = fixture._dir.path().join("outside-desktop");
    fs::create_dir(&outside).unwrap();
    fs::write(
        outside.join("premarket-2026-11-30.json"),
        br#"{"schema":"premarket-brief@v1","status":"GENERATED","for_session":"2026-11-30","as_of_session":"2026-11-27","generated_at":"2026-12-01T03:00:00Z"}"#,
    )
    .unwrap();
    std::os::unix::fs::symlink(&outside, fixture.root.join("daily-scan/desktop")).unwrap();
    let (handle, content) = open_app(cx, &fixture);
    cx.update_window(handle.into(), |_, window, cx| {
        content.update(cx, |state, cx| {
            state.daily.day = "2026-11-30".to_string();
            state.daily.refresh(&fixture.root);
            cx.notify();
        });
        window.draw(cx).clear(cx);
        assert_eq!(
            content
                .read(cx)
                .daily
                .status(crate::screens::daily::DailyView::Premarket)
                .state,
            crate::screens::daily::RunState::Failed
        );
        assert!(content.read(cx).daily.premarket.is_none());
    })
    .unwrap();
}
