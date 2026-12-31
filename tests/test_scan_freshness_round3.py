"""Discriminating offline regressions for #667 follow-up findings."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

from tests import test_daily_scan_runner as daily_helpers
from tests.test_scan_freshness import (
    COMPARISON,
    DAILY,
    HELPER,
    PREMARKET,
    REPO,
    _calendar,
    _computed,
    _run_premarket,
    _write_canonical_watchlist,
)

SESSION = "2026-12-02"
EXPECTED = "2026-12-01"


def _premarket_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True, exist_ok=True)
    (repo / ".venv" / "bin").mkdir(parents=True, exist_ok=True)
    shutil.copy2(PREMARKET, repo / "scripts" / "premarket_brief.sh")
    shutil.copy2(HELPER, repo / "scripts" / "research_default_freshness.py")
    ensure = repo / "scripts" / "ensure_local_environment.sh"
    ensure.write_text("#!/usr/bin/env bash\nexit 0\n")
    ensure.chmod(0o755)
    cli = repo / ".venv" / "bin" / "market-data"
    cli.write_text(
        "#!/usr/bin/env bash\n"
        'printf "%s\\n" "$@" > "$SWING_STORAGE_ROOT/args.txt"\n'
        'mkdir -p "$SWING_STORAGE_ROOT/daily-scan/premarket"\n'
        'if [ -n "${STUB_BRIEF_JSON:-}" ]; then\n'
        '  printf "%s\\n" "$STUB_BRIEF_JSON" '
        '> "$SWING_STORAGE_ROOT/daily-scan/premarket/premarket-${SWING_DATE_OVERRIDE}.json"\n'
        "fi\n"
        'exit "${STUB_PREMARKET_EXIT:-0}"\n'
    )
    cli.chmod(0o755)
    return repo


def _base_morning(tmp_path: Path, *, with_calendar: bool = True) -> tuple[Path, Path]:
    root = tmp_path / "data"
    root.mkdir(mode=0o700, parents=True)
    if with_calendar:
        _calendar(
            root,
            ["2026-11-30", "2026-12-01", "2026-12-02"],
            ["2026-11-28", "2026-11-29"],
        )
    daily = root / "daily-scan"
    daily.mkdir(mode=0o700)
    (daily / "research-default-2026-12-01.json").write_text(
        json.dumps(_computed(EXPECTED)), encoding="utf-8"
    )
    premarket = daily / "premarket"
    premarket.mkdir(mode=0o700)
    return root, premarket / f"research-default-{SESSION}.json"


def _helper_morning(
    root: Path, out: Path, *extra: str
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - trusted repository test script
        [
            sys.executable,
            str(HELPER),
            "morning",
            "--storage-root",
            str(root),
            "--for-session",
            SESSION,
            "--output",
            str(out),
            "--log",
            str(out.parent / "premarket.log"),
            "--state",
            str(out.parent / "freshness-alert-state.json"),
            *extra,
        ],
        capture_output=True,
        text=True,
        check=False,
    )


def _brief_payload(
    for_session: str,
    status: str,
    reason: str | None = None,
    as_of: str | None = EXPECTED,
) -> dict[str, object]:
    return {
        "schema": "premarket-brief@v1",
        "status": status,
        "reason": reason,
        "for_session": for_session,
        "as_of_session": as_of,
        "latest_completed_session": as_of,
    }


# --- Finding 1: verified calendar required; trusted daily holiday lookup ---


@pytest.mark.parametrize(
    "mode",
    ["absent", "symlink_dir", "symlink_file", "bad_digest", "bad_schema", "bad_source"],
)
def test_no_verified_calendar_never_returns_current(tmp_path: Path, mode: str) -> None:
    root, out = _base_morning(tmp_path, with_calendar=mode != "absent")
    if mode == "absent":
        (root / "calendar-schedules").mkdir(mode=0o700)
    elif mode == "symlink_dir":
        real = root / "real-cal"
        (root / "calendar-schedules").rename(real)
        (root / "calendar-schedules").symlink_to(real, target_is_directory=True)
    elif mode == "symlink_file":
        sha_dir = root / "calendar-schedules" / "sha256"
        target = next(sha_dir.glob("*.json"))
        moved = tmp_path / "moved-cal.json"
        target.rename(moved)
        target.symlink_to(moved)
    elif mode == "bad_digest":
        sha_dir = root / "calendar-schedules" / "sha256"
        target = next(sha_dir.glob("*.json"))
        value = json.loads(target.read_text(encoding="utf-8"))
        value["source"] = "tampered"
        target.write_text(json.dumps(value), encoding="utf-8")
    elif mode == "bad_schema":
        sha_dir = root / "calendar-schedules" / "sha256"
        target = next(sha_dir.glob("*.json"))
        value = json.loads(target.read_text(encoding="utf-8"))
        value["schema_version"] = 99
        raw = json.dumps(value).encode()
        target.unlink()
        (sha_dir / f"{hashlib.sha256(raw).hexdigest()}.json").write_bytes(raw)
    elif mode == "bad_source":
        sha_dir = root / "calendar-schedules" / "sha256"
        target = next(sha_dir.glob("*.json"))
        value = json.loads(target.read_text(encoding="utf-8"))
        value["source"] = "untrusted-source"
        raw = json.dumps(value).encode()
        target.unlink()
        (sha_dir / f"{hashlib.sha256(raw).hexdigest()}.json").write_bytes(raw)

    repo = _premarket_repo(tmp_path)
    brief = json.dumps(_brief_payload(SESSION, "GENERATED"))
    result = _run_premarket(repo, root, SESSION, STUB_BRIEF_JSON=brief)

    assert result.returncode == 0, result.stderr
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["status"] != "COMPUTED"
    assert payload["freshness_state"] != "CURRENT"
    assert payload["current_eligibility"] is False
    assert payload["profiles"] is None
    assert payload["expected_session"] is None


@pytest.mark.parametrize("stale_kind", ["future_as_of", "old_coverage"])
def test_stale_calendar_never_returns_current(tmp_path: Path, stale_kind: str) -> None:
    root, out = _base_morning(tmp_path, with_calendar=False)
    sha_dir = root / "calendar-schedules" / "sha256"
    sha_dir.mkdir(parents=True, mode=0o700)
    if stale_kind == "future_as_of":
        value = {
            "as_of": "2026-12-10T00:00:00.000000Z",
            "covered_from": "2026-11-30",
            "covered_to": "2026-12-02",
            "closures": [
                {"trade_date": "2026-11-28", "reason": "TEST"},
                {"trade_date": "2026-11-29", "reason": "TEST"},
            ],
            "sessions": [
                {"trade_date": "2026-11-30"},
                {"trade_date": "2026-12-01"},
                {"trade_date": "2026-12-02"},
            ],
            "schema_version": 3,
            "source": "nse-upstox-composed-calendar",
            "source_release": "composed-calendar@v1=" + "b" * 64,
            "timezone": "Asia/Kolkata",
        }
        raw = json.dumps(value).encode()
        (sha_dir / f"{hashlib.sha256(raw).hexdigest()}.json").write_bytes(raw)
    else:
        _calendar(root, ["2026-11-20", "2026-11-23"], ["2026-11-21", "2026-11-22"])

    result = _helper_morning(root, out)
    assert result.returncode == 0, result.stderr
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["status"] != "COMPUTED"
    assert payload["freshness_state"] != "CURRENT"
    assert payload["current_eligibility"] is False
    assert payload["expected_session"] is None


def test_holiday_and_saturday_special_session_follow_verified_calendar(
    tmp_path: Path,
) -> None:
    # Holiday on Dec 1 (Tuesday): expected session for Dec 2 morning is Nov 30.
    root, out = _base_morning(tmp_path, with_calendar=False)
    (root / "daily-scan" / "research-default-2026-12-01.json").unlink()
    _calendar(root, ["2026-11-30", "2026-12-02", "2026-12-03"], ["2026-12-01"])
    (root / "daily-scan" / "research-default-2026-11-30.json").write_text(
        json.dumps(_computed("2026-11-30")), encoding="utf-8"
    )
    result = _helper_morning(root, out)
    assert result.returncode == 0, result.stderr
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["expected_session"] == "2026-11-30"
    assert payload["status"] == "COMPUTED"
    assert payload["current_eligibility"] is True

    # Special Saturday trading session (Dec 5) must count as a trading session.
    special_root, special_out = _base_morning(tmp_path / "special", with_calendar=False)
    (special_root / "daily-scan" / "research-default-2026-12-01.json").unlink()
    _calendar(
        special_root,
        ["2026-12-04", "2026-12-05", "2026-12-07"],
        ["2026-12-06"],
    )
    (special_root / "daily-scan" / "research-default-2026-12-05.json").write_text(
        json.dumps(_computed("2026-12-05")), encoding="utf-8"
    )
    special_out = special_out.parent / "research-default-2026-12-07.json"
    result = subprocess.run(  # noqa: S603
        [
            sys.executable,
            str(HELPER),
            "morning",
            "--storage-root",
            str(special_root),
            "--for-session",
            "2026-12-07",
            "--output",
            str(special_out),
            "--log",
            str(special_out.parent / "premarket.log"),
            "--state",
            str(special_out.parent / "freshness-alert-state.json"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(special_out.read_text(encoding="utf-8"))
    assert payload["expected_session"] == "2026-12-05"
    assert payload["status"] == "COMPUTED"
    assert payload["current_eligibility"] is True


def test_daily_holiday_check_uses_only_trusted_schedules(tmp_path: Path) -> None:
    root = tmp_path
    log = root / "log"
    log.mkdir(mode=0o700)
    log.chmod(0o700)
    # Decoy nested schedule says 2026-10-23 is CLOSED; not a trusted schedule.
    decoy_dir = root / "elsewhere" / "calendar-schedules"
    decoy_dir.mkdir(parents=True)
    (decoy_dir / "decoy.json").write_text(
        json.dumps(
            {
                "as_of": "2026-10-01T00:00:00Z",
                "covered_from": "2026-10-01",
                "covered_to": "2026-10-31",
                "closures": [{"trade_date": "2026-10-23", "reason": "FAKE"}],
                "sessions": [],
            }
        ),
        encoding="utf-8",
    )
    # Non-digest file directly in sha256 dir with fake closure: must be ignored.
    sha_dir = root / "calendar-schedules" / "sha256"
    sha_dir.mkdir(parents=True, mode=0o700)
    (sha_dir / "not-a-digest.json").write_text(
        json.dumps(
            {
                "as_of": "2026-10-01T00:00:00Z",
                "covered_from": "2026-10-01",
                "covered_to": "2026-10-31",
                "closures": [{"trade_date": "2026-10-23", "reason": "FAKE"}],
                "sessions": [],
            }
        ),
        encoding="utf-8",
    )
    # Real verified schedule says 2026-10-23 IS trading.
    _schedule_verified_range(
        root, date(2026, 10, 1), date(2026, 10, 31), closed={date(2026, 10, 20)}
    )
    result = daily_helpers._run(DAILY, root, log, "2026-10-23")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "WOULD_SCAN 2026-10-23"
    assert "SKIP holiday" not in result.stdout
    skipped = log / "skipped.log"
    assert not skipped.exists() or "skipped: NSE closure (2026-10-23)" not in (
        skipped.read_text(encoding="utf-8")
    )

    # Trusted schedule closure still skips normally, even in dry run, and
    # preserves prior same-day files on dry run.
    stale = log / "research-default-2026-10-20.json"
    stale.write_text("keep", encoding="utf-8")
    result = daily_helpers._run(DAILY, root, log, "2026-10-20")
    assert result.returncode == 0
    assert result.stdout.strip() == "SKIP holiday"
    assert stale.read_text(encoding="utf-8") == "keep"

    # Non-dry holiday skip removes stale same-day research-default without alert.
    result = subprocess.run(  # noqa: S603
        [str(DAILY)],
        env=os.environ
        | {
            "SWING_STORAGE_ROOT": str(root),
            "SWING_LOG_DIR": str(log),
            "SWING_DATE_OVERRIDE": "2026-10-20",
            "SWING_REPO": str(REPO),
            "SWING_ENSURE_ENVIRONMENT": "0",
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert not stale.exists()
    assert not (log / "freshness-alert-state.json").exists()


def _schedule_verified_range(
    root: Path, start: date, end: date, *, closed: set[date]
) -> None:
    sessions = []
    closures = []
    cursor = start
    while cursor <= end:
        if cursor in closed:
            closures.append({"trade_date": cursor.isoformat(), "reason": "TEST"})
        elif cursor.weekday() < 5 or cursor == date(2026, 10, 23):
            sessions.append({"trade_date": cursor.isoformat()})
        else:
            closures.append({"trade_date": cursor.isoformat(), "reason": "WEEKEND"})
        cursor += timedelta(days=1)
    value = {
        "as_of": "2026-10-01T00:00:00.000000Z",
        "covered_from": start.isoformat(),
        "covered_to": end.isoformat(),
        "closures": closures,
        "sessions": sessions,
        "schema_version": 3,
        "source": "nse-upstox-composed-calendar",
        "source_release": "composed-calendar@v1=" + "b" * 64,
        "timezone": "Asia/Kolkata",
    }
    raw = json.dumps(value).encode()
    directory = root / "calendar-schedules" / "sha256"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{hashlib.sha256(raw).hexdigest()}.json").write_bytes(raw)


# --- Finding 2: PARTIAL evidence references stay consistent ---


def _after_close_fixture(tmp_path: Path):
    root = tmp_path / "root"
    root.mkdir(mode=0o700, parents=True)
    canonical = _write_canonical_watchlist(root, EXPECTED)
    adjusted = root / "adjusted_daily"
    adjusted.mkdir(mode=0o700)
    daily = root / "daily-scan"
    daily.mkdir(mode=0o700)
    ledger = root / "forward-paper-shadow.jsonl"
    proc = subprocess.run(  # noqa: S603
        [
            sys.executable,
            str(REPO / "research" / "rotation_challenger" / "forward_paper_shadow.py"),
            "--ledger",
            str(ledger),
            "record",
            "--session",
            EXPECTED,
            "--daily-scan-dir",
            str(daily),
            "--adjusted-daily-root",
            str(adjusted),
            "--ranked-watchlist",
            str(canonical),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    summary = json.loads(proc.stdout)
    return root, daily, canonical, ledger, summary


def test_partial_after_close_evidence_and_hashes_are_consistent(tmp_path: Path) -> None:
    root, daily, canonical, ledger, summary = _after_close_fixture(tmp_path)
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
    shadow = root / "shadow-summary.json"
    shadow.write_text(json.dumps(partial_summary), encoding="utf-8")
    report = daily / f"report-{EXPECTED}.md"
    report.write_text("initial\n", encoding="utf-8")

    result = subprocess.run(  # noqa: S603
        [
            sys.executable,
            str(HELPER),
            "after-close",
            "--storage-root",
            str(root),
            "--log-dir",
            str(daily),
            "--session",
            EXPECTED,
            "--output",
            str(daily / f"research-default-{EXPECTED}.json"),
            "--report",
            str(report),
            "--log",
            str(daily / f"scan-{EXPECTED}.err"),
            "--state",
            str(daily / "freshness-alert-state.json"),
            "--shadow-output",
            str(shadow),
            "--shadow-ledger",
            str(ledger),
            "--canonical-ranking",
            str(canonical),
            "--evidence-output",
            str(daily / f"research-default-evidence-{EXPECTED}.json"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(
        (daily / f"research-default-{EXPECTED}.json").read_text(encoding="utf-8")
    )
    assert payload["status"] == "PARTIAL"
    assert payload["current_eligibility"] is False
    evidence_file = daily / f"research-default-evidence-{EXPECTED}.json"
    if payload["source_artifact"] is not None:
        referenced = daily / payload["source_artifact"]
        assert referenced.exists(), "payload references a deleted evidence file"
        assert payload["evidence_reference"] is not None
        assert payload["evidence_sha256"] is not None
    else:
        assert not evidence_file.exists()
        assert payload["evidence_reference"] is None
        assert payload["evidence_sha256"] is None
        assert payload["entry_sha256"] is None
        assert payload["input_identity_sha256"] is None
        assert payload["expected_session_artifact"]["source_artifact"] is None
        assert payload["decision_session"] == EXPECTED
        assert payload["expected_session_artifact"]["decision_session"] == EXPECTED
        assert all(
            status["status"] != "CURRENT" and status["current_eligibility"] is False
            for status in payload["profile_statuses"].values()
        )
    report_text = report.read_text(encoding="utf-8")
    assert "PARTIAL" in report_text
    assert "`2026-12-01`: " not in report_text


# --- Finding 3: unknown scan universe cleanup + fail_daily ---


def test_daily_unknown_scan_universe_clears_stale_and_records_failed_state(
    tmp_path: Path,
) -> None:
    root = tmp_path
    log = root / "log"
    log.mkdir(mode=0o700)
    log.chmod(0o700)
    _schedule_verified_range(root, date(2026, 10, 1), date(2026, 10, 31), closed=set())
    prior = log / "research-default-2026-10-22.json"
    prior.write_text(json.dumps(_computed("2026-10-22")), encoding="utf-8")
    prior_before = prior.read_bytes()
    stale = log / "research-default-2026-10-23.json"
    stale.write_text(json.dumps(_computed("2026-10-23")), encoding="utf-8")

    env = os.environ | {
        "SWING_STORAGE_ROOT": str(root),
        "SWING_LOG_DIR": str(log),
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_REPO": str(REPO),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "SWING_SCAN_UNIVERSE": "nifty999",
    }
    result = subprocess.run(  # noqa: S603
        [str(DAILY)], env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode == 2
    assert "unknown scan universe" in result.stderr
    assert stale.exists(), "failed state must be recorded at the dated pointer"
    payload = json.loads(stale.read_text(encoding="utf-8"))
    assert payload["status"] == "NOT_COMPUTED"
    assert payload["freshness_state"] == "FAILED"
    assert payload["reason"] == "daily_unknown_scan_universe"
    assert payload["current_eligibility"] is False
    assert prior.read_bytes() == prior_before

    # Dry run preserves all prior files and still exits 2 without alerts.
    stale.write_text(json.dumps(_computed("2026-10-23")), encoding="utf-8")
    dry = subprocess.run(  # noqa: S603
        [str(DAILY)],
        env=env | {"SWING_DRY_RUN": "1"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert dry.returncode == 2
    assert json.loads(stale.read_text(encoding="utf-8"))["status"] == "COMPUTED"
    alerts = log / "freshness-alerts.log"
    assert alerts.read_text(encoding="utf-8").count("FRESHNESS_ALERT") == 1


# --- Finding 4: valid BLOCKED brief stays blocked with real safe reason ---


@pytest.mark.parametrize(
    "brief_reason",
    [
        "DAILY_SCAN_MISSING",
        "NO_PRIOR_COMPLETED_SESSION",
        "SCAN_NO_RETAINED_SCAN",
        "SCAN_ANALYSIS_IDENTITY_MISMATCH",
    ],
)
def test_valid_blocked_brief_stays_blocked_and_keeps_historical_context(
    tmp_path: Path, brief_reason: str
) -> None:
    repo = _premarket_repo(tmp_path)
    root, out = _base_morning(tmp_path)
    brief = json.dumps(_brief_payload(SESSION, "BLOCKED", brief_reason, as_of=EXPECTED))
    result = _run_premarket(
        repo,
        root,
        SESSION,
        STUB_BRIEF_JSON=brief,
        STUB_PREMARKET_EXIT="3",
    )
    assert result.returncode == 3, result.stderr
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["status"] == "BLOCKED"
    assert payload["freshness_state"] == "BLOCKED"
    assert payload["brief_state"] == "BLOCKED"
    assert payload["reason"] == brief_reason
    assert payload["brief_reason"] == brief_reason
    assert payload["current_eligibility"] is False
    assert payload["historical_only"] is True
    assert payload["profiles"] is not None
    assert all(
        status["current_eligibility"] is False
        for status in payload["profile_statuses"].values()
    )
    # Verified historical context points to the real retained artifact, not fake data.
    assert payload["actual_session"] is not None
    assert (
        payload["source_artifact"]
        == f"research-default-{payload['actual_session']}.json"
    )


def test_private_or_unknown_brief_blocked_reason_is_closed(
    tmp_path: Path,
) -> None:
    root, out = _base_morning(tmp_path)
    brief_file = out.parent / f"premarket-{SESSION}.json"
    brief_file.write_text(
        json.dumps(
            _brief_payload(
                SESSION,
                "BLOCKED",
                "PRIVATE path /home/owner/secret token=abcdef",
            )
        ),
        encoding="utf-8",
    )
    result = _helper_morning(root, out, "--brief", str(brief_file))
    assert result.returncode == 0, result.stderr
    text = out.read_text(encoding="utf-8")
    payload = json.loads(text)
    assert payload["status"] in {"BLOCKED", "MISMATCHED"}
    assert payload["current_eligibility"] is False
    assert "PRIVATE" not in text
    assert "/home/owner" not in text
    assert "token=" not in text


def test_malformed_brief_remains_distinct_from_blocked(tmp_path: Path) -> None:
    root, out = _base_morning(tmp_path)
    brief_file = out.parent / f"premarket-{SESSION}.json"
    brief_file.write_text(
        json.dumps(_brief_payload(SESSION, "NOT_A_REAL_STATUS")),
        encoding="utf-8",
    )
    result = _helper_morning(root, out, "--brief", str(brief_file))
    assert result.returncode == 0, result.stderr
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["status"] == "MISMATCHED"
    assert payload["freshness_state"] == "MISMATCHED"
    assert payload["brief_state"] == "INVALID"
    assert (
        payload["reason"] != "brief_status_invalid"
        or payload["brief_reason"] == "brief_status_invalid"
    )


# --- Finding 5: symlink safety on write paths, ledger, and bounded status ---


def test_shadow_ledger_and_lock_symlinks_are_refused(tmp_path: Path) -> None:
    root, daily, canonical, _ledger, _summary = _after_close_fixture(tmp_path)
    victim = tmp_path / "victim.jsonl"
    victim.write_text('{"do_not_touch": true}\n', encoding="utf-8")
    link_ledger = tmp_path / "link-ledger.jsonl"
    link_ledger.symlink_to(victim)
    adjusted = root / "adjusted_daily"
    proc = subprocess.run(  # noqa: S603
        [
            sys.executable,
            str(REPO / "research" / "rotation_challenger" / "forward_paper_shadow.py"),
            "--ledger",
            str(link_ledger),
            "record",
            "--session",
            EXPECTED,
            "--daily-scan-dir",
            str(daily),
            "--adjusted-daily-root",
            str(adjusted),
            "--ranked-watchlist",
            str(canonical),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode != 0
    assert victim.read_text(encoding="utf-8") == '{"do_not_touch": true}\n'

    real_ledger = tmp_path / "real-ledger.jsonl"
    link_lock = real_ledger.with_name(f"{real_ledger.name}.lock")
    lock_victim = tmp_path / "lock-victim"
    lock_victim.write_text("LOCK", encoding="utf-8")
    link_lock.symlink_to(lock_victim)
    proc = subprocess.run(  # noqa: S603
        [
            sys.executable,
            str(REPO / "research" / "rotation_challenger" / "forward_paper_shadow.py"),
            "--ledger",
            str(real_ledger),
            "record",
            "--session",
            EXPECTED,
            "--daily-scan-dir",
            str(daily),
            "--adjusted-daily-root",
            str(adjusted),
            "--ranked-watchlist",
            str(canonical),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode != 0
    assert lock_victim.read_text(encoding="utf-8") == "LOCK"

    # Symlinked parent directory for ledger is also refused.
    parent_real = tmp_path / "real-parent"
    parent_real.mkdir(mode=0o700)
    parent_link = tmp_path / "parent-link"
    parent_link.symlink_to(parent_real, target_is_directory=True)
    proc = subprocess.run(  # noqa: S603
        [
            sys.executable,
            str(REPO / "research" / "rotation_challenger" / "forward_paper_shadow.py"),
            "--ledger",
            str(parent_link / "ledger.jsonl"),
            "record",
            "--session",
            EXPECTED,
            "--daily-scan-dir",
            str(daily),
            "--adjusted-daily-root",
            str(adjusted),
            "--ranked-watchlist",
            str(canonical),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode != 0
    assert not (parent_real / "ledger.jsonl").exists()


@pytest.mark.parametrize(
    "rel_path",
    [
        "scan-2026-10-23.json",
        "breadth-2026-10-23.json",
        "analysis-2026-10-23.json",
        "research-default-2026-10-23.err",
        "universe-refresh-2026-10-23.log",
        "environment-2026-10-23.log",
    ],
)
def test_daily_wrapper_refuses_symlinked_redirection_targets_before_write(
    tmp_path: Path, rel_path: str
) -> None:
    script, root, log, doppler, calls, source, capture = (
        daily_helpers._nifty500_review_fixture(tmp_path)
    )
    victim = tmp_path / f"victim-{rel_path.replace('/', '_')}"
    victim.write_text("SENTINEL", encoding="utf-8")
    (log / rel_path).symlink_to(victim)
    result = daily_helpers._run_full(
        script, root, log, doppler, calls, source, capture=capture
    )
    assert result.returncode != 0
    assert victim.read_text(encoding="utf-8") == "SENTINEL"


def test_daily_wrapper_refuses_symlinked_configurable_shadow_ledger(
    tmp_path: Path,
) -> None:
    script, root, log, doppler, calls, source, capture = (
        daily_helpers._nifty500_review_fixture(tmp_path)
    )
    victim = tmp_path / "ledger-victim.jsonl"
    victim.write_text('{"keep":true}\n', encoding="utf-8")
    link = tmp_path / "shadow-link.jsonl"
    link.symlink_to(victim)
    extra = {
        "SWING_SHADOW_LEDGER": str(link),
        "DOPPLER_BIN": str(doppler),
    }
    result = daily_helpers._run_full(
        script, root, log, doppler, calls, source, capture=capture, extra=extra
    )
    assert result.returncode != 0
    assert victim.read_text(encoding="utf-8") == '{"keep":true}\n'


def test_adjusted_daily_status_projection_is_closed(tmp_path: Path) -> None:
    root, daily, canonical, ledger, summary = _after_close_fixture(tmp_path / "st")
    entries = [json.loads(line) for line in ledger.read_text().splitlines()]
    for item in entries:
        item["input_identity"]["adjusted_daily"]["status"] = "PRIVATE_STATUS /tmp/leak"
        # Recompute input_identity_sha256 and entry_sha256 so only status is malformed.
        ii_bytes = json.dumps(
            item["input_identity"], sort_keys=True, separators=(",", ":")
        ).encode()
        item["input_identity_sha256"] = hashlib.sha256(ii_bytes).hexdigest()
        core = {
            key: value
            for key, value in item.items()
            if key not in {"entry_sha256", "input_identity", "input_identity_sha256"}
        }
        entry_bytes = json.dumps(core, sort_keys=True, separators=(",", ":")).encode()
        item["entry_sha256"] = hashlib.sha256(entry_bytes).hexdigest()
    ledger.write_text(
        "\n".join(json.dumps(item) for item in entries) + "\n", encoding="utf-8"
    )
    summary["input_identity_sha256"] = entries[0]["input_identity_sha256"]
    summary["entry_sha256"] = entries[0]["entry_sha256"]
    shadow = root / "shadow.json"
    shadow.write_text(json.dumps(summary), encoding="utf-8")
    result = subprocess.run(  # noqa: S603
        [
            sys.executable,
            str(HELPER),
            "after-close",
            "--storage-root",
            str(root),
            "--log-dir",
            str(daily),
            "--session",
            EXPECTED,
            "--output",
            str(daily / f"research-default-{EXPECTED}.json"),
            "--log",
            str(daily / f"scan-{EXPECTED}.err"),
            "--state",
            str(daily / "freshness-alert-state.json"),
            "--shadow-output",
            str(shadow),
            "--shadow-ledger",
            str(ledger),
            "--canonical-ranking",
            str(canonical),
            "--evidence-output",
            str(daily / f"research-default-evidence-{EXPECTED}.json"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    out_text = (daily / f"research-default-{EXPECTED}.json").read_text(encoding="utf-8")
    assert "PRIVATE_STATUS" not in out_text
    payload = json.loads(out_text)
    assert payload["current_eligibility"] is False
    assert payload["status"] == "MISMATCHED"
