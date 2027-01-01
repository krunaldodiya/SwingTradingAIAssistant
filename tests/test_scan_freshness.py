"""Sanitized offline regressions for #667 Slice 1 scan/research freshness."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

from tests import test_daily_scan_runner as daily_helpers

REPO = Path(__file__).parents[1]
PREMARKET = REPO / "scripts" / "premarket_brief.sh"
DAILY = REPO / "scripts" / "daily_after_close_scan.sh"
HELPER = REPO / "scripts" / "research_default_freshness.py"

PRIMARY = "GATE_RANK_NOVOL_PLUS_RETAIN"
ALIAS = "NOVOL25_RETAIN"
COMPARISON = "BASELINE_R4"


def _calendar(root: Path, sessions: list[str], closures: list[str]) -> None:
    directory = root / "calendar-schedules" / "sha256"
    directory.mkdir(parents=True, exist_ok=True)
    all_sessions = sorted(sessions)
    closed = set(closures)
    start = date.fromisoformat(min(all_sessions + sorted(closed)))
    end = date.fromisoformat(max(all_sessions + sorted(closed)))
    complete_closures = set(closed)
    cursor = start
    while cursor <= end:
        if cursor.isoformat() not in all_sessions:
            complete_closures.add(cursor.isoformat())
        cursor += timedelta(days=1)
    value = {
        "as_of": "2026-11-20T00:00:00.000000Z",
        "covered_from": start.isoformat(),
        "covered_to": end.isoformat(),
        "closures": [
            {"trade_date": day, "reason": "TEST"} for day in sorted(complete_closures)
        ],
        "sessions": [{"trade_date": day, "kind": "REGULAR"} for day in all_sessions],
        "schema_version": 3,
        "source": "nse-upstox-composed-calendar",
        "source_release": "composed-calendar@v1=" + "b" * 64,
        "timezone": "Asia/Kolkata",
    }
    raw = json.dumps(value).encode()
    digest = hashlib.sha256(raw).hexdigest()
    (directory / f"{digest}.json").write_bytes(raw)


def _profile(symbols: list[str], role: str) -> dict[str, object]:
    return {"role": role, "symbols": symbols}


def _computed(
    session: str,
    *,
    profiles: dict[str, object] | None = None,
    default_profile: str = PRIMARY,
    comparison_profile: str = COMPARISON,
    status: str = "COMPUTED",
    reason: str | None = None,
    decision_session: str | None = None,
) -> dict[str, object]:
    return {
        "schema": "research-default-profile@v1",
        "status": status,
        "reason": reason,
        "decision_session": decision_session or session,
        "default_research_profile": default_profile,
        "default_research_profile_alias": ALIAS,
        "primary_profile": default_profile,
        "primary_profile_alias": ALIAS,
        "comparison_profile": comparison_profile,
        "profile_order": [PRIMARY, COMPARISON],
        "legacy_brief_profile": "swing-growth-v3",
        "legacy_pass_report_profile": "swing-growth-v3",
        "research_only": True,
        "promotion": "owner_approved_research_default_2026_12_29",
        "historical_max_dd_25bps_pct": 26.07,
        "historical_max_dd_25bps_excess_pp": 1.07,
        "historical_max_dd_ceiling_pct": 25.0,
        "no_auto_execution": True,
        "breadth_policy": "DISPLAY_ONLY_NO_EXPOSURE_CAP",
        "breadth_parity": "EXACT_DISCREPANCY_DOCUMENTED",
        "entry_sha256": "a" * 64,
        "profiles": profiles
        if profiles is not None
        else {
            PRIMARY: _profile(["AAA", "BBB"], "PRIMARY_DEFAULT_RESEARCH"),
            COMPARISON: _profile(["AAA", "CCC"], "COMPARISON_BASELINE"),
        },
    }


def _premarket_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True)
    (repo / ".venv" / "bin").mkdir(parents=True)
    shutil.copy2(PREMARKET, repo / "scripts" / "premarket_brief.sh")
    if HELPER.exists():
        shutil.copy2(HELPER, repo / "scripts" / "research_default_freshness.py")
    ensure = repo / "scripts" / "ensure_local_environment.sh"
    ensure.write_text("#!/usr/bin/env bash\nexit 0\n")
    ensure.chmod(0o755)
    market_data = repo / ".venv" / "bin" / "market-data"
    market_data.write_text(
        "#!/usr/bin/env bash\n"
        'printf "%s\\n" "$@" > "$SWING_STORAGE_ROOT/args.txt"\n'
        'if [ -n "${STUB_PREMARKET_STATUS:-}" ]; then\n'
        '  mkdir -p "$SWING_STORAGE_ROOT/daily-scan/premarket"\n'
        '  printf \'{"schema":"premarket-brief@v1","status":"%s",'
        '"for_session":"%s","as_of_session":"%s"}\\n\' '
        '"$STUB_PREMARKET_STATUS" "$SWING_DATE_OVERRIDE" '
        '"${STUB_AS_OF_SESSION:-}" '
        '> "$SWING_STORAGE_ROOT/daily-scan/premarket/premarket-${SWING_DATE_OVERRIDE}.json"\n'
        "fi\n"
        'exit "${STUB_PREMARKET_EXIT:-0}"\n'
    )
    market_data.chmod(0o755)
    return repo


def _run_premarket(
    repo: Path, root: Path, date: str, **overrides: str
) -> subprocess.CompletedProcess[str]:
    env = os.environ | {
        "SWING_REPO": str(repo),
        "SWING_STORAGE_ROOT": str(root),
        "SWING_RESEARCH_CONFIG_DIR": str(root / "config"),
        "SWING_DATE_OVERRIDE": date,
        "SWING_ENSURE_ENVIRONMENT": "1",
        "SWING_PREMARKET_LEASE_STATE_COMMAND": "echo FREE",
    }
    env.update(overrides)
    return subprocess.run(  # noqa: S603 - trusted repository test script
        [str(repo / "scripts" / "premarket_brief.sh")],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_premarket_failed_retry_removes_stale_same_date_output(
    tmp_path: Path,
) -> None:
    root = tmp_path / "data"
    root.mkdir(mode=0o700)
    premarket = root / "daily-scan" / "premarket"
    premarket.mkdir(parents=True, mode=0o700)
    stale = premarket / "research-default-2026-12-01.json"
    stale.write_text(json.dumps(_computed("2026-11-30")), encoding="utf-8")
    repo = _premarket_repo(tmp_path)
    (repo / "scripts" / "ensure_local_environment.sh").write_text(
        "#!/usr/bin/env bash\nexit 3\n"
    )
    (repo / "scripts" / "ensure_local_environment.sh").chmod(0o755)

    result = _run_premarket(repo, root, "2026-12-01")

    assert result.returncode == 78
    payload = json.loads(stale.read_text(encoding="utf-8"))
    assert payload["status"] == "NOT_COMPUTED"
    assert payload["freshness_state"] == "FAILED"
    assert payload["reason"] == "premarket_environment_failed"
    assert payload["current_eligibility"] is False


def test_premarket_d2_computed_then_d1_failed_is_explicit_historical_only(
    tmp_path: Path,
) -> None:
    root = tmp_path / "data"
    root.mkdir(mode=0o700)
    _calendar(
        root,
        ["2026-11-30", "2026-12-01", "2026-12-02"],
        ["2026-11-28", "2026-11-29"],
    )
    daily = root / "daily-scan"
    daily.mkdir(mode=0o700)
    (daily / "research-default-2026-11-30.json").write_text(
        json.dumps(_computed("2026-11-30")), encoding="utf-8"
    )
    (daily / "research-default-2026-12-01.json").write_text(
        json.dumps(
            _computed(
                "2026-12-01",
                profiles=None,
                status="NOT_COMPUTED",
                reason="shadow_exit_7",
            )
        ),
        encoding="utf-8",
    )

    result = _run_premarket(_premarket_repo(tmp_path), root, "2026-12-02")

    assert result.returncode == 0, result.stderr
    payload = json.loads(
        (daily / "premarket" / "research-default-2026-12-02.json").read_text(
            encoding="utf-8"
        )
    )
    assert payload["expected_session"] == "2026-12-01"
    assert payload["actual_session"] == "2026-11-30"
    assert payload["status"] == "HISTORICAL_ONLY"
    assert payload["freshness_state"] == "FAILED"
    assert payload["historical_only"] is True
    assert payload["current_eligibility"] is False
    assert payload["age_sessions"] == 1
    assert payload["reason"] == "shadow_exit_7"
    assert payload["expected_session_artifact"]["status"] == "FAILED"
    assert payload["expected_session_artifact"]["reason"] == "shadow_exit_7"
    assert payload["profiles"][PRIMARY]["symbols"] == ["AAA", "BBB"]
    log = (daily / "premarket" / "premarket.log").read_text(encoding="utf-8")
    assert log.count("FRESHNESS_ALERT") == 1


def test_premarket_alerts_once_then_clears_on_recovery(tmp_path: Path) -> None:
    root = tmp_path / "data"
    root.mkdir(mode=0o700)
    _calendar(
        root,
        ["2026-11-30", "2026-12-01", "2026-12-02"],
        ["2026-11-28", "2026-11-29"],
    )
    daily = root / "daily-scan"
    daily.mkdir(mode=0o700)
    (daily / "research-default-2026-11-30.json").write_text(
        json.dumps(_computed("2026-11-30")), encoding="utf-8"
    )
    repo = _premarket_repo(tmp_path)

    first = _run_premarket(repo, root, "2026-12-02")
    second = _run_premarket(repo, root, "2026-12-02")

    assert first.returncode == 0 and second.returncode == 0
    log = (daily / "premarket" / "premarket.log").read_text(encoding="utf-8")
    assert log.count("FRESHNESS_ALERT") == 1
    state = json.loads(
        (daily / "premarket" / "freshness-alert-state.json").read_text(encoding="utf-8")
    )
    assert len(state["active"]) == 1
    assert state["active"]["morning"]["seen_count"] == 2

    (daily / "research-default-2026-12-01.json").write_text(
        json.dumps(_computed("2026-12-01")), encoding="utf-8"
    )
    recovered = _run_premarket(repo, root, "2026-12-02")
    repeated = _run_premarket(repo, root, "2026-12-02")

    assert recovered.returncode == 0 and repeated.returncode == 0
    payload = json.loads(
        (daily / "premarket" / "research-default-2026-12-02.json").read_text(
            encoding="utf-8"
        )
    )
    assert payload["status"] == "COMPUTED"
    assert payload["freshness_state"] == "CURRENT"
    assert payload["current_eligibility"] is True
    assert payload["actual_session"] == "2026-12-01"
    assert payload["age_sessions"] == 0
    log = (daily / "premarket" / "premarket.log").read_text(encoding="utf-8")
    assert log.count("FRESHNESS_ALERT") == 1
    assert log.count("FRESHNESS_RECOVERED") == 1
    state = json.loads(
        (daily / "premarket" / "freshness-alert-state.json").read_text(encoding="utf-8")
    )
    assert state["active"] == {}


def test_premarket_missing_d1_after_d2_is_stale_with_missing_reason(
    tmp_path: Path,
) -> None:
    root = tmp_path / "data"
    root.mkdir(mode=0o700)
    _calendar(
        root,
        ["2026-11-30", "2026-12-01", "2026-12-02"],
        ["2026-11-28", "2026-11-29"],
    )
    daily = root / "daily-scan"
    daily.mkdir(mode=0o700)
    (daily / "research-default-2026-11-30.json").write_text(
        json.dumps(_computed("2026-11-30")), encoding="utf-8"
    )

    result = _run_premarket(_premarket_repo(tmp_path), root, "2026-12-02")

    assert result.returncode == 0, result.stderr
    payload = json.loads(
        (daily / "premarket" / "research-default-2026-12-02.json").read_text(
            encoding="utf-8"
        )
    )
    assert payload["status"] == "HISTORICAL_ONLY"
    assert payload["freshness_state"] == "STALE"
    assert payload["expected_session"] == "2026-12-01"
    assert payload["actual_session"] == "2026-11-30"
    assert payload["current_eligibility"] is False
    assert payload["expected_session_artifact"]["status"] == "MISSING"
    assert payload["expected_session_artifact"]["reason"] == "missing_artifact"


def test_premarket_holiday_uses_last_completed_session_and_does_not_alert(
    tmp_path: Path,
) -> None:
    root = tmp_path / "data"
    root.mkdir(mode=0o700)
    _calendar(
        root,
        ["2026-12-04", "2026-12-08", "2026-12-09"],
        ["2026-12-05", "2026-12-06", "2026-12-07"],
    )
    daily = root / "daily-scan"
    daily.mkdir(mode=0o700)
    (daily / "research-default-2026-12-04.json").write_text(
        json.dumps(_computed("2026-12-04")), encoding="utf-8"
    )
    repo = _premarket_repo(tmp_path)

    trading_morning = _run_premarket(repo, root, "2026-12-08")
    holiday = _run_premarket(
        repo,
        root,
        "2026-12-07",
        STUB_PREMARKET_EXIT="4",
        STUB_PREMARKET_STATUS="SKIPPED_NON_TRADING_DAY",
    )

    assert trading_morning.returncode == 0
    assert holiday.returncode == 0
    payload = json.loads(
        (daily / "premarket" / "research-default-2026-12-08.json").read_text(
            encoding="utf-8"
        )
    )
    assert payload["expected_session"] == "2026-12-04"
    assert payload["actual_session"] == "2026-12-04"
    assert payload["status"] == "COMPUTED"
    assert payload["freshness_state"] == "CURRENT"
    closed_payload = json.loads(
        (daily / "premarket" / "research-default-2026-12-07.json").read_text(
            encoding="utf-8"
        )
    )
    assert closed_payload["market_state"] == "CLOSED"
    assert closed_payload["expected_session"] == "2026-12-04"
    assert closed_payload["status"] == "COMPUTED"
    assert closed_payload["current_eligibility"] is True
    log = (daily / "premarket" / "premarket.log").read_text(encoding="utf-8")
    assert "FRESHNESS_ALERT" not in log


def test_premarket_partial_profiles_are_independent_without_substitution(
    tmp_path: Path,
) -> None:
    root = tmp_path / "data"
    root.mkdir(mode=0o700)
    _calendar(
        root,
        ["2026-11-30", "2026-12-01"],
        ["2026-11-28", "2026-11-29"],
    )
    daily = root / "daily-scan"
    daily.mkdir(mode=0o700)
    (daily / "research-default-2026-11-30.json").write_text(
        json.dumps(
            _computed(
                "2026-11-30",
                profiles={PRIMARY: _profile(["AAA"], "PRIMARY_DEFAULT_RESEARCH")},
            )
        ),
        encoding="utf-8",
    )

    result = _run_premarket(_premarket_repo(tmp_path), root, "2026-12-01")

    assert result.returncode == 0, result.stderr
    payload = json.loads(
        (daily / "premarket" / "research-default-2026-12-01.json").read_text(
            encoding="utf-8"
        )
    )
    assert payload["status"] == "PARTIAL"
    assert payload["freshness_state"] == "PARTIAL"
    assert payload["expected_session"] == "2026-11-30"
    assert payload["actual_session"] == "2026-11-30"
    assert payload["current_eligibility"] is False
    assert set(payload["profiles"]) == {PRIMARY}
    assert payload["profile_statuses"][PRIMARY]["status"] == "UNAVAILABLE"
    assert payload["profile_statuses"][PRIMARY]["current_eligibility"] is False
    assert payload["profile_statuses"][COMPARISON]["status"] == "MISSING"
    assert payload["profile_statuses"][COMPARISON]["current_eligibility"] is False


def test_premarket_rejects_mismatched_session_and_profile_identity(
    tmp_path: Path,
) -> None:
    root = tmp_path / "data"
    root.mkdir(mode=0o700)
    _calendar(
        root,
        ["2026-11-30", "2026-12-01"],
        ["2026-11-28", "2026-11-29"],
    )
    daily = root / "daily-scan"
    daily.mkdir(mode=0o700)
    (daily / "research-default-2026-11-30.json").write_text(
        json.dumps(
            _computed(
                "2026-11-30",
                decision_session="2026-11-27",
                profiles={COMPARISON: _profile(["AAA"], "COMPARISON_BASELINE")},
                default_profile=COMPARISON,
            )
        ),
        encoding="utf-8",
    )

    result = _run_premarket(_premarket_repo(tmp_path), root, "2026-12-01")

    assert result.returncode == 0, result.stderr
    payload = json.loads(
        (daily / "premarket" / "research-default-2026-12-01.json").read_text(
            encoding="utf-8"
        )
    )
    assert payload["status"] == "MISMATCHED"
    assert payload["freshness_state"] == "MISMATCHED"
    assert payload["current_eligibility"] is False
    assert payload["profiles"] is None
    assert payload["reason"] in {
        "decision_session_mismatch",
        "default_profile_mismatch",
    }
    assert payload["expected_session_artifact"]["reason"] in {
        "decision_session_mismatch",
        "default_profile_mismatch",
    }


def _write_canonical_watchlist(
    root: Path,
    session: str,
    symbols: list[str] | None = None,
    *,
    decision_session: str | None = None,
    profile: str = "nifty500-industry-buffered-breadth-rank-first",
) -> Path:
    directory = (
        root / "paper-observations-v1" / "rank-first-daily" / "ranked-watchlists"
    )
    directory.mkdir(parents=True, exist_ok=True)
    names = ["AAA", "BBB", "CCC"] if symbols is None else symbols
    pool = [
        {
            "rank": index,
            "symbol": symbol,
            "isin": f"INE{index:09d}",
            "industry": f"IND{index}",
            "score": float(len(names) - index + 1),
        }
        for index, symbol in enumerate(names, 1)
    ]
    decision = {
        "schema": "isolated-swing-paper-close@v1",
        "profile": profile,
        "status": "WATCHLIST_ONLY",
        "universe": "NIFTY_500",
        "session": decision_session or session,
        "next_session": None,
        "review": None,
        "shortlist": names[:2],
        "ranked_pool": pool,
        "sources": {},
        "inception_digest": None,
        "policy_exposure": None,
    }
    decision["digest"] = hashlib.sha256(
        json.dumps(decision, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()
    envelope = {
        "recorded_at": "2026-10-23T11:00:00+00:00",
        "decision": decision,
    }
    envelope["receipt_digest"] = hashlib.sha256(
        json.dumps(envelope, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()
    path = directory / f"paper-rank-first-{session}.json"
    path.write_text(json.dumps(envelope), encoding="utf-8")
    return path


def test_daily_research_default_uses_canonical_watchlist_and_rejects_legacy_only(
    tmp_path: Path,
) -> None:
    script = DAILY
    root = tmp_path
    daily_helpers._schedule(root, closed=None)
    log = root / "log"
    log.mkdir()
    source = root / "scan-source.json"
    daily_helpers._page(source, ["AAA"])
    daily_helpers._page(log / "scan-2026-10-23.json", ["AAA"])
    doppler = root / "doppler"
    stub_log = root / "calls.log"
    daily_helpers._stub_doppler(doppler, stub_log, log / "scan-2026-10-23.json")
    (root / "adjusted_daily").mkdir(exist_ok=True)
    (log / "rank-first-evening-2026-10-23.json").write_text(
        json.dumps(
            {
                "ranked_pool": [
                    {"symbol": "LEG", "industry": "IND0"},
                    {"symbol": "ACY", "industry": "IND1"},
                ]
            }
        ),
        encoding="utf-8",
    )

    legacy_only = daily_helpers._run_full(script, root, log, doppler, stub_log, source)

    assert legacy_only.returncode == 0, legacy_only.stderr
    payload = json.loads(
        (log / "research-default-2026-10-23.json").read_text(encoding="utf-8")
    )
    assert payload["status"] == "NOT_COMPUTED"
    assert payload["missing_inputs"] == ["canonical_ranked_watchlist"]
    assert payload["expected_session"] == "2026-10-23"
    assert payload["actual_session"] is None
    assert payload["profiles"] is None
    assert payload["current_eligibility"] is False
    assert "FRESHNESS_ALERT" in (log / "scan-2026-10-23.err").read_text(
        encoding="utf-8"
    )

    _write_canonical_watchlist(root, "2026-10-23")
    (root / ".ingestion.lock").unlink(missing_ok=True)
    canonical = daily_helpers._run_full(script, root, log, doppler, stub_log, source)

    assert canonical.returncode == 0, canonical.stderr
    payload = json.loads(
        (log / "research-default-2026-10-23.json").read_text(encoding="utf-8")
    )
    assert payload["status"] == "COMPUTED"
    assert payload["freshness_state"] == "CURRENT"
    assert payload["expected_session"] == "2026-10-23"
    assert payload["actual_session"] == "2026-10-23"
    assert payload["current_eligibility"] is True
    assert payload["profiles"][PRIMARY]["symbols"] == ["AAA", "BBB", "CCC"]
    state = json.loads((log / "freshness-alert-state.json").read_text(encoding="utf-8"))
    assert state["active"] == {}
    err = (log / "scan-2026-10-23.err").read_text(encoding="utf-8")
    assert "FRESHNESS_RECOVERED" in err
    alerts = (log / "freshness-alerts.log").read_text(encoding="utf-8")
    assert alerts.count("FRESHNESS_ALERT") == 1
    assert alerts.count("FRESHNESS_RECOVERED") == 1


def test_daily_failed_retry_removes_stale_research_default_pointer(
    tmp_path: Path,
) -> None:
    script, root, log, doppler, calls, source, capture = (
        daily_helpers._nifty500_review_fixture(tmp_path)
    )
    stale = log / "research-default-2026-10-23.json"
    stale.write_text(json.dumps(_computed("2026-10-23")), encoding="utf-8")
    (script.parents[1] / "scripts" / "refresh_current_nifty200.py").write_text(
        "raise SystemExit(3)\n"
    )
    extra = {
        "SWING_ROTATION4_REVIEW": "1",
        "SWING_OWNER_ATTESTATION": str(tmp_path / "private" / "owner.json"),
        "ROTATION4_CALL_LOG": str(tmp_path / "rotation4-calls.log"),
    }
    result = daily_helpers._run_full(
        script, root, log, doppler, calls, source, capture=capture, extra=extra
    )
    assert result.returncode == 3
    payload = json.loads(stale.read_text(encoding="utf-8"))
    assert payload["status"] == "NOT_COMPUTED"
    assert payload["freshness_state"] == "FAILED"
    assert payload["reason"] == "daily_universe_refresh_failed"
    assert payload["current_eligibility"] is False


def test_daily_holiday_skip_leaves_no_current_research_default_artifact(
    tmp_path: Path,
) -> None:
    daily_helpers._schedule(tmp_path, closed="2026-10-20")
    log = tmp_path / "log"
    log.mkdir()
    stale = log / "research-default-2026-10-20.json"
    stale.write_text(json.dumps(_computed("2026-10-20")), encoding="utf-8")
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(tmp_path),
        "SWING_LOG_DIR": str(log),
        "SWING_DATE_OVERRIDE": "2026-10-20",
        "SWING_REPO": str(REPO),
        "SWING_ENSURE_ENVIRONMENT": "0",
    }
    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(DAILY)], env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0
    assert not stale.exists()
    dry_log = tmp_path / "dry-log"
    dry_log.mkdir()
    dry_stale = dry_log / "research-default-2026-10-20.json"
    dry_stale.write_text(json.dumps(_computed("2026-10-20")), encoding="utf-8")
    dry = daily_helpers._run(DAILY, tmp_path, dry_log, "2026-10-20")
    assert dry.returncode == 0
    assert dry.stdout.strip() == "SKIP holiday"
    assert dry_stale.exists()


def _shadow_fixture(
    tmp_path: Path,
    session: str = "2026-12-01",
    symbols: list[str] | None = None,
) -> tuple[Path, Path, Path, Path, dict[str, object]]:
    root = tmp_path / "shadow-root"
    root.mkdir(mode=0o700, parents=True)
    canonical = _write_canonical_watchlist(root, session, symbols)
    (root / "adjusted_daily").mkdir()
    daily = root / "daily-scan"
    daily.mkdir(mode=0o700)
    ledger = root / "forward-paper-shadow.jsonl"
    proc = subprocess.run(  # noqa: S603 - trusted repository test script
        [
            sys.executable,
            str(REPO / "research" / "rotation_challenger" / "forward_paper_shadow.py"),
            "--ledger",
            str(ledger),
            "record",
            "--session",
            session,
            "--daily-scan-dir",
            str(daily),
            "--adjusted-daily-root",
            str(root / "adjusted_daily"),
            "--ranked-watchlist",
            str(canonical),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    summary = json.loads(proc.stdout)
    shadow = root / "shadow-summary.json"
    shadow.write_text(json.dumps(summary), encoding="utf-8")
    return root, canonical, ledger, shadow, summary


def _after_close_cli(
    root: Path,
    canonical: Path,
    ledger: Path,
    shadow: Path,
    *extra: str,
) -> subprocess.CompletedProcess[str]:
    log = root / "daily-scan"
    return subprocess.run(  # noqa: S603 - trusted repository test script
        [
            sys.executable,
            str(HELPER),
            "after-close",
            "--storage-root",
            str(root),
            "--log-dir",
            str(log),
            "--session",
            "2026-12-01",
            "--output",
            str(log / "research-default-2026-12-01.json"),
            "--report",
            str(log / "report-2026-12-01.md"),
            "--log",
            str(log / "scan-2026-12-01.err"),
            "--state",
            str(log / "freshness-alert-state.json"),
            "--shadow-output",
            str(shadow),
            "--shadow-ledger",
            str(ledger),
            "--canonical-ranking",
            str(canonical),
            "--evidence-output",
            str(log / "research-default-evidence-2026-12-01.json"),
            *extra,
        ],
        capture_output=True,
        text=True,
        check=False,
    )


def test_after_close_helper_reports_partial_mismatched_and_failed_separately(
    tmp_path: Path,
) -> None:
    root, canonical, ledger, shadow, summary = _shadow_fixture(tmp_path)
    # Partial: the retained ledger has only one valid required profile.
    entry = json.loads(ledger.read_text(encoding="utf-8").splitlines()[0])
    entry["profiles"].pop(COMPARISON)
    core = {
        key: value
        for key, value in entry.items()
        if key not in {"entry_sha256", "input_identity", "input_identity_sha256"}
    }
    entry["entry_sha256"] = hashlib.sha256(
        json.dumps(core, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    ledger.write_text(json.dumps(entry) + "\n", encoding="utf-8")
    partial_summary = json.loads(json.dumps(summary))
    partial_summary["profiles"].pop(COMPARISON)
    partial_summary["entry_sha256"] = entry["entry_sha256"]
    shadow.write_text(json.dumps(partial_summary), encoding="utf-8")
    result = _after_close_cli(root, canonical, ledger, shadow)
    assert result.returncode == 0, result.stderr
    partial = json.loads(
        (root / "daily-scan" / "research-default-2026-12-01.json").read_text(
            encoding="utf-8"
        )
    )
    assert partial["status"] == "PARTIAL"
    assert partial["freshness_state"] == "PARTIAL"
    assert partial["current_eligibility"] is False
    assert partial["decision_session"] == "2026-12-01"
    assert partial["actual_session"] == "2026-12-01"
    assert set(partial["profiles"]) == {PRIMARY}
    assert partial["profile_statuses"][PRIMARY]["status"] == "UNAVAILABLE"
    assert partial["profile_statuses"][PRIMARY]["current_eligibility"] is False
    assert partial["profile_statuses"][COMPARISON]["status"] == "MISSING"
    assert partial["profile_statuses"][COMPARISON]["current_eligibility"] is False

    # Mismatched: swap canonical ranking after the ledger was recorded.
    root2, canonical2, ledger2, shadow2, _summary2 = _shadow_fixture(
        tmp_path / "mismatch"
    )
    _write_canonical_watchlist(root2, "2026-12-01", ["ZZZ", "YYY", "XXX"])
    result = _after_close_cli(root2, canonical2, ledger2, shadow2)
    assert result.returncode == 0, result.stderr
    mismatched = json.loads(
        (root2 / "daily-scan" / "research-default-2026-12-01.json").read_text(
            encoding="utf-8"
        )
    )
    assert mismatched["status"] == "MISMATCHED"
    assert mismatched["freshness_state"] == "MISMATCHED"
    assert mismatched["profiles"] is None
    assert mismatched["decision_session"] is None
    assert mismatched["current_eligibility"] is False

    # Failed and missing: no decision_session is fabricated.
    root3, canonical3, ledger3, shadow3, _summary3 = _shadow_fixture(
        tmp_path / "failed"
    )
    log3 = root3 / "daily-scan"
    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [
            sys.executable,
            str(HELPER),
            "after-close",
            "--storage-root",
            str(root3),
            "--log-dir",
            str(log3),
            "--session",
            "2026-12-01",
            "--output",
            str(log3 / "research-default-2026-12-01.json"),
            "--log",
            str(log3 / "scan-2026-12-01.err"),
            "--state",
            str(log3 / "freshness-alert-state.json"),
            "--shadow-exit",
            "7",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    failed = json.loads(
        (log3 / "research-default-2026-12-01.json").read_text(encoding="utf-8")
    )
    assert failed["status"] == "NOT_COMPUTED"
    assert failed["reason"] == "shadow_exit_7"
    assert failed["freshness_state"] == "FAILED"
    assert failed["decision_session"] is None
    assert failed["actual_session"] is None
    assert failed["profiles"] is None
    assert failed["current_eligibility"] is False

    root4, canonical4, ledger4, shadow4, _summary4 = _shadow_fixture(
        tmp_path / "missing"
    )
    log4 = root4 / "daily-scan"
    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [
            sys.executable,
            str(HELPER),
            "after-close",
            "--storage-root",
            str(root4),
            "--log-dir",
            str(log4),
            "--session",
            "2026-12-01",
            "--output",
            str(log4 / "research-default-2026-12-01.json"),
            "--log",
            str(log4 / "scan-2026-12-01.err"),
            "--state",
            str(log4 / "freshness-alert-state.json"),
            "--missing-input",
            "canonical_ranked_watchlist",
            "--missing-input",
            "adjusted_daily",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    missing = json.loads(
        (log4 / "research-default-2026-12-01.json").read_text(encoding="utf-8")
    )
    assert missing["status"] == "NOT_COMPUTED"
    assert missing["reason"] == "missing_inputs"
    assert missing["missing_inputs"] == [
        "adjusted_daily",
        "canonical_ranked_watchlist",
    ]
    assert missing["decision_session"] is None
    assert missing["current_eligibility"] is False


def test_morning_missing_primary_profile_never_substitutes_comparison(
    tmp_path: Path,
) -> None:
    root = tmp_path / "data"
    root.mkdir(mode=0o700)
    _calendar(
        root,
        ["2026-11-30", "2026-12-01"],
        ["2026-11-28", "2026-11-29"],
    )
    daily = root / "daily-scan"
    daily.mkdir(mode=0o700)
    (daily / "research-default-2026-11-30.json").write_text(
        json.dumps(
            _computed(
                "2026-11-30",
                profiles={COMPARISON: _profile(["CCC"], "COMPARISON_BASELINE")},
            )
        ),
        encoding="utf-8",
    )

    result = _run_premarket(_premarket_repo(tmp_path), root, "2026-12-01")

    assert result.returncode == 0, result.stderr
    payload = json.loads(
        (daily / "premarket" / "research-default-2026-12-01.json").read_text(
            encoding="utf-8"
        )
    )
    assert payload["status"] == "PARTIAL"
    assert set(payload["profiles"]) == {COMPARISON}
    assert PRIMARY not in payload["profiles"]
    assert payload["profile_statuses"][PRIMARY]["status"] == "MISSING"
    assert payload["profile_statuses"][PRIMARY]["current_eligibility"] is False
    assert payload["profile_statuses"][COMPARISON]["status"] == "UNAVAILABLE"
    assert payload["profile_statuses"][COMPARISON]["current_eligibility"] is False
    assert payload["current_eligibility"] is False


def test_rotation4_ranking_producer_precedes_research_default_consumer(
    tmp_path: Path,
) -> None:
    script, root, log, doppler, calls, source, capture = (
        daily_helpers._nifty500_review_fixture(tmp_path)
    )
    repo = script.parents[1]
    call_log = tmp_path / "order.log"
    _t_root, t_canonical, t_ledger, t_shadow, _summary = _shadow_fixture(
        tmp_path / "template", "2026-10-23", ["AAA"]
    )
    canonical_template = tmp_path / "canonical-template.json"
    summary_template = tmp_path / "summary-template.json"
    shutil.copy2(t_canonical, canonical_template)
    shutil.copy2(t_shadow, summary_template)
    shutil.copy2(t_ledger, log / "forward-paper-shadow.jsonl")
    (repo / "scripts" / "seal_rotation4_ranking.py").write_text(
        "#!/usr/bin/env python3\n"
        "import json, os, sys\n"
        "from pathlib import Path\n"
        "root = Path(sys.argv[sys.argv.index('--storage-root') + 1])\n"
        "session = sys.argv[sys.argv.index('--session') + 1]\n"
        "target = root / 'paper-observations-v1/rank-first-daily/ranked-watchlists' "
        "/ f'paper-rank-first-{session}.json'\n"
        "target.parent.mkdir(parents=True, exist_ok=True)\n"
        "target.write_bytes(Path(os.environ['CANONICAL_TEMPLATE']).read_bytes())\n"
        "Path(os.environ['ROTATION4_ORDER_LOG']).open('a').write('seal\\n')\n"
        "envelope = json.loads(target.read_text(encoding='utf-8'))\n"
        "print(json.dumps({'status': 'RANKING_SEALED', 'session': session, "
        "'watchlist_digest': envelope['decision']['digest'], "
        "'watchlist_receipt_digest': envelope['receipt_digest']}))\n"
    )
    (repo / "research" / "rotation_challenger" / "forward_paper_shadow.py").write_text(
        "#!/usr/bin/env python3\n"
        "import os, sys\n"
        "from pathlib import Path\n"
        "args = sys.argv[1:]\n"
        "target = Path(args[args.index('--ranked-watchlist') + 1])\n"
        "assert target.is_file(), 'canonical ranked watchlist not produced yet'\n"
        "Path(os.environ['ROTATION4_ORDER_LOG']).open('a').write('shadow\\n')\n"
        "sys.stdout.write(Path(os.environ['SUMMARY_TEMPLATE']).read_text())\n"
    )
    (root / "adjusted_daily").mkdir(exist_ok=True)
    # Replace stub review/check call logging to share the order log.
    (repo / "research" / "rotation_challenger" / "rotation4_readiness.py").write_text(
        "import json, os, sys\n"
        "from pathlib import Path\n"
        "Path(os.environ['ROTATION4_ORDER_LOG']).open('a').write('review\\n')\n"
        "print(json.dumps({'status': 'OWNER_ATTESTED_REVIEW', 'review_id': 'd'*16, "
        "'blockers': [], 'recheck_performed': True, 'ranking_session': '2026-10-23', "
        "'market_state': 'AFTER_CLOSE', 'ledger_loaded': True, 'record_status': None, "
        "'json': '/private/cache/rotation4_review.json', "
        "'text': '/private/cache/rotation4_review.txt'}))\n"
    )
    (repo / "scripts" / "check_rotation4_daily_review.py").write_text(
        "#!/usr/bin/env python3\n"
        "import json, os\n"
        "from pathlib import Path\n"
        "Path(os.environ['ROTATION4_ORDER_LOG']).open('a').write('check\\n')\n"
        "print(json.dumps({'status': 'VERIFIED', 'review_id': 'd'*16, "
        "'assessment_status': 'OWNER_ATTESTED_REVIEW', "
        "'ranking_session': '2026-10-23', 'market_state': 'AFTER_CLOSE'}))\n"
    )
    extra = {
        "SWING_ROTATION4_REVIEW": "1",
        "SWING_OWNER_ATTESTATION": str(tmp_path / "private" / "owner.json"),
        "ROTATION4_ORDER_LOG": str(call_log),
        "CANONICAL_TEMPLATE": str(canonical_template),
        "SUMMARY_TEMPLATE": str(summary_template),
    }
    result = daily_helpers._run_full(
        script, root, log, doppler, calls, source, capture=capture, extra=extra
    )
    assert result.returncode == 0, result.stderr
    assert call_log.read_text(encoding="utf-8").splitlines() == [
        "seal",
        "review",
        "check",
        "shadow",
    ]
    payload = json.loads(
        (log / "research-default-2026-10-23.json").read_text(encoding="utf-8")
    )
    assert payload["status"] == "COMPUTED"
    assert payload["current_eligibility"] is True
    assert payload["profiles"][PRIMARY]["symbols"] == ["AAA"]
    assert (log / "rotation4-review-2026-10-23.json").exists()


def test_valid_rotation4_review_does_not_mask_missing_research_default(
    tmp_path: Path,
) -> None:
    script, root, log, doppler, calls, source, capture = (
        daily_helpers._nifty500_review_fixture(tmp_path)
    )
    extra = {
        "SWING_ROTATION4_REVIEW": "1",
        "SWING_OWNER_ATTESTATION": str(tmp_path / "private" / "owner.json"),
        "ROTATION4_CALL_LOG": str(tmp_path / "rotation4-calls.log"),
    }
    result = daily_helpers._run_full(
        script, root, log, doppler, calls, source, capture=capture, extra=extra
    )
    assert result.returncode == 0, result.stderr
    assert (log / "rotation4-review-2026-10-23.json").exists()
    assert (
        json.loads(
            (log / "rotation4-review-2026-10-23.json").read_text(encoding="utf-8")
        )["status"]
        == "OWNER_ATTESTED_REVIEW"
    )
    payload = json.loads(
        (log / "research-default-2026-10-23.json").read_text(encoding="utf-8")
    )
    assert payload["status"] == "NOT_COMPUTED"
    assert payload["reason"] == "missing_inputs"
    assert payload["missing_inputs"] == ["adjusted_daily"]
    assert payload["current_eligibility"] is False
    assert payload["profiles"] is None
