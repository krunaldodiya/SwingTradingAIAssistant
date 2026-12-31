"""Final #667 Slice 1 synthetic regressions: stale status override and PARTIAL roundtrip."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from tests.test_scan_freshness import (
    COMPARISON,
    HELPER,
    PRIMARY,
    REPO,
    _calendar,
    _computed,
    _profile,
    _write_canonical_watchlist,
)

SESSION = "2026-12-02"
EXPECTED = "2026-12-01"


def _base_root(
    tmp_path: Path, *, with_calendar: bool = True
) -> tuple[Path, Path, Path]:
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
    premarket = daily / "premarket"
    premarket.mkdir(mode=0o700)
    return root, daily, premarket


def _run_morning(
    root: Path,
    premarket: Path,
    *,
    for_session: str = SESSION,
    brief: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    out = premarket / f"research-default-{for_session}.json"
    args = [
        sys.executable,
        str(HELPER),
        "morning",
        "--storage-root",
        str(root),
        "--for-session",
        for_session,
        "--output",
        str(out),
        "--log",
        str(premarket / "premarket.log"),
        "--state",
        str(premarket / "freshness-alert-state.json"),
    ]
    if brief is not None:
        args += ["--brief", str(brief)]
    return subprocess.run(  # noqa: S603 - trusted repository test script
        args, capture_output=True, text=True, check=False
    )


def _write_expected_artifact(daily: Path, kind: str) -> None:
    if kind == "current":
        payload = _computed(EXPECTED)
    elif kind == "partial_primary":
        payload = _computed(
            EXPECTED,
            profiles={PRIMARY: _profile(["AAA"], "PRIMARY_DEFAULT_RESEARCH")},
        )
    elif kind == "partial_comparison":
        payload = _computed(
            EXPECTED,
            profiles={COMPARISON: _profile(["CCC"], "COMPARISON_BASELINE")},
        )
    else:  # pragma: no cover - defensive guard for parametrization
        raise ValueError(kind)
    (daily / f"research-default-{EXPECTED}.json").write_text(
        json.dumps(payload), encoding="utf-8"
    )


def _write_brief(premarket: Path, mode: str) -> Path:
    path = premarket / f"premarket-{SESSION}.json"
    if mode == "malformed_json":
        path.write_text("{not-json", encoding="utf-8")
        return path
    if mode == "malformed_as_of":
        payload = {
            "schema": "premarket-brief@v1",
            "status": "GENERATED",
            "for_session": SESSION,
            "as_of_session": "not-a-real-date",
            "latest_completed_session": "also-not-a-date",
        }
    elif mode == "mismatched_as_of":
        payload = {
            "schema": "premarket-brief@v1",
            "status": "GENERATED",
            "for_session": SESSION,
            "as_of_session": "2026-11-27",
            "latest_completed_session": "2026-11-27",
        }
    elif mode == "valid":
        payload = {
            "schema": "premarket-brief@v1",
            "status": "GENERATED",
            "for_session": SESSION,
            "as_of_session": EXPECTED,
            "latest_completed_session": EXPECTED,
        }
    else:  # pragma: no cover - defensive guard for parametrization
        raise ValueError(mode)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


@pytest.mark.parametrize(
    "evidence_kind", ["current", "partial_primary", "partial_comparison"]
)
@pytest.mark.parametrize(
    ("brief_mode", "expected_reason"),
    [
        ("malformed_as_of", "brief_as_of_mismatch"),
        ("mismatched_as_of", "brief_as_of_mismatch"),
        ("malformed_json", "brief_unreadable"),
    ],
)
def test_invalid_brief_resets_stale_profile_statuses_from_current_or_partial(
    tmp_path: Path,
    evidence_kind: str,
    brief_mode: str,
    expected_reason: str,
) -> None:
    root, daily, premarket = _base_root(tmp_path)
    _write_expected_artifact(daily, evidence_kind)
    brief = _write_brief(premarket, brief_mode)

    first = _run_morning(root, premarket, brief=brief)
    assert first.returncode == 0, first.stderr
    out = premarket / f"research-default-{SESSION}.json"
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["status"] == "MISMATCHED"
    assert payload["freshness_state"] == "MISMATCHED"
    assert payload["current_eligibility"] is False
    assert payload["historical_only"] is False
    assert payload["profiles"] is None
    assert payload["brief_state"] == "INVALID"
    assert payload["reason"] == expected_reason
    assert payload["decision_session"] is None
    assert payload["actual_session"] is None
    for name in (PRIMARY, COMPARISON):
        status = payload["profile_statuses"][name]
        assert status["status"] == "UNAVAILABLE", name
        assert status["current_eligibility"] is False, name
        assert status["actual_profile"] is None, name
    assert payload["alert"]["alert_emitted"] is True
    assert payload["alert"]["key"] is not None
    assert f"|{PRIMARY},{COMPARISON}" in payload["alert"]["key"]
    log_lines = (premarket / "premarket.log").read_text(encoding="utf-8").splitlines()
    alert_lines = [line for line in log_lines if line.startswith("FRESHNESS_ALERT")]
    assert len(alert_lines) == 1
    assert f"profiles={PRIMARY},{COMPARISON}" in alert_lines[0]
    assert f"profiles={PRIMARY},{COMPARISON}" in (
        premarket / "freshness-alerts.log"
    ).read_text(encoding="utf-8")

    # Repeating the same failure dedupes the alert and never restores CURRENT.
    second = _run_morning(root, premarket, brief=brief)
    assert second.returncode == 0, second.stderr
    repeated = json.loads(out.read_text(encoding="utf-8"))
    assert repeated["status"] == "MISMATCHED"
    assert repeated["current_eligibility"] is False
    assert all(
        status["status"] == "UNAVAILABLE" and status["current_eligibility"] is False
        for status in repeated["profile_statuses"].values()
    )
    assert repeated["alert"]["alert_emitted"] is False
    assert repeated["alert"]["deduped"] is True
    log_lines = (premarket / "premarket.log").read_text(encoding="utf-8").splitlines()
    assert len([line for line in log_lines if line.startswith("FRESHNESS_ALERT")]) == 1
    state = json.loads(
        (premarket / "freshness-alert-state.json").read_text(encoding="utf-8")
    )
    assert state["active"]["morning"]["seen_count"] == 2


def test_mismatched_and_missing_evidence_never_leave_current_profile_status(
    tmp_path: Path,
) -> None:
    # Mismatched evidence: artifact session does not match file/expected session.
    mismatched_root, mismatched_daily, mismatched_premarket = _base_root(
        tmp_path / "mismatch"
    )
    bad = _computed(EXPECTED, decision_session="2026-11-28")
    (mismatched_daily / f"research-default-{EXPECTED}.json").write_text(
        json.dumps(bad), encoding="utf-8"
    )
    brief = _write_brief(mismatched_premarket, "valid")
    result = _run_morning(mismatched_root, mismatched_premarket, brief=brief)
    assert result.returncode == 0, result.stderr
    payload = json.loads(
        (mismatched_premarket / f"research-default-{SESSION}.json").read_text(
            encoding="utf-8"
        )
    )
    assert payload["status"] == "MISMATCHED"
    assert payload["current_eligibility"] is False
    assert payload["profiles"] is None
    assert all(
        status["current_eligibility"] is False and status["status"] != "CURRENT"
        for status in payload["profile_statuses"].values()
    )
    assert f"|{PRIMARY},{COMPARISON}" in payload["alert"]["key"]

    # Missing evidence: artifact absent, valid brief -> NOT_COMPUTED/MISSING, no CURRENT.
    missing_root, _missing_daily, missing_premarket = _base_root(tmp_path / "missing")
    brief = _write_brief(missing_premarket, "valid")
    result = _run_morning(missing_root, missing_premarket, brief=brief)
    assert result.returncode == 0, result.stderr
    payload = json.loads(
        (missing_premarket / f"research-default-{SESSION}.json").read_text(
            encoding="utf-8"
        )
    )
    assert payload["status"] == "NOT_COMPUTED"
    assert payload["freshness_state"] == "MISSING"
    assert payload["current_eligibility"] is False
    assert payload["profiles"] is None
    assert all(
        status["current_eligibility"] is False and status["status"] != "CURRENT"
        for status in payload["profile_statuses"].values()
    )
    assert f"|{PRIMARY},{COMPARISON}" in payload["alert"]["key"]


def test_valid_brief_control_and_recovery_clears_alert(tmp_path: Path) -> None:
    # Clean valid control emits no alert.
    control_root, control_daily, control_premarket = _base_root(tmp_path / "control")
    _write_expected_artifact(control_daily, "current")
    control_brief = _write_brief(control_premarket, "valid")
    control = _run_morning(control_root, control_premarket, brief=control_brief)
    assert control.returncode == 0, control.stderr
    control_payload = json.loads(
        (control_premarket / f"research-default-{SESSION}.json").read_text(
            encoding="utf-8"
        )
    )
    assert control_payload["status"] == "COMPUTED"
    assert control_payload["current_eligibility"] is True
    assert control_payload["profiles"] is not None
    assert all(
        status["status"] == "CURRENT" and status["current_eligibility"] is True
        for status in control_payload["profile_statuses"].values()
    )
    assert control_payload["alert"]["alert_emitted"] is False
    assert not (control_premarket / "freshness-alerts.log").exists()

    # Failure -> recover with a valid brief -> recovery clears active state once.
    root, daily, premarket = _base_root(tmp_path / "recovery")
    _write_expected_artifact(daily, "current")
    brief = _write_brief(premarket, "malformed_as_of")
    failed = _run_morning(root, premarket, brief=brief)
    assert failed.returncode == 0, failed.stderr
    active = json.loads(
        (premarket / "freshness-alert-state.json").read_text(encoding="utf-8")
    )
    assert "morning" in active["active"]
    assert f"|{PRIMARY},{COMPARISON}" in active["active"]["morning"]["key"]

    _write_brief(premarket, "valid")
    recovered = _run_morning(root, premarket, brief=brief)
    assert recovered.returncode == 0, recovered.stderr
    payload = json.loads(
        (premarket / f"research-default-{SESSION}.json").read_text(encoding="utf-8")
    )
    assert payload["status"] == "COMPUTED"
    assert payload["freshness_state"] == "CURRENT"
    assert payload["current_eligibility"] is True
    assert all(
        status["status"] == "CURRENT" and status["current_eligibility"] is True
        for status in payload["profile_statuses"].values()
    )
    assert payload["alert"]["recovered"] is True
    state = json.loads(
        (premarket / "freshness-alert-state.json").read_text(encoding="utf-8")
    )
    assert state["active"] == {}
    alerts = (premarket / "freshness-alerts.log").read_text(encoding="utf-8")
    assert alerts.count("FRESHNESS_ALERT") == 1
    assert alerts.count("FRESHNESS_RECOVERED") == 1
    again = _run_morning(root, premarket, brief=brief)
    assert again.returncode == 0, again.stderr
    assert (premarket / "freshness-alerts.log").read_text(encoding="utf-8").count(
        "FRESHNESS_RECOVERED"
    ) == 1


# --- Finding 2: PARTIAL after-close roundtrip and status consistency ---


def _after_close_partial_fixture(
    tmp_path: Path, *, missing_profile: str
) -> tuple[Path, Path, Path, Path, Path, dict[str, object]]:
    root = tmp_path / "root"
    root.mkdir(mode=0o700, parents=True)
    canonical = _write_canonical_watchlist(root, EXPECTED)
    adjusted = root / "adjusted_daily"
    adjusted.mkdir(mode=0o700)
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
    full_summary = json.loads(proc.stdout)
    entry = json.loads(ledger.read_text(encoding="utf-8").splitlines()[0])
    entry["profiles"].pop(missing_profile)
    core = {
        key: value
        for key, value in entry.items()
        if key not in {"entry_sha256", "input_identity", "input_identity_sha256"}
    }
    entry["entry_sha256"] = hashlib.sha256(
        json.dumps(core, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    ledger.write_text(json.dumps(entry) + "\n", encoding="utf-8")
    summary = json.loads(json.dumps(full_summary))
    summary["profiles"].pop(missing_profile)
    summary["entry_sha256"] = entry["entry_sha256"]
    shadow = root / "shadow-summary.json"
    shadow.write_text(json.dumps(summary), encoding="utf-8")
    return root, daily, canonical, ledger, shadow, summary


def _run_after_close(
    root: Path,
    daily: Path,
    canonical: Path,
    ledger: Path,
    shadow: Path,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - trusted repository test script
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
            str(daily / f"report-{EXPECTED}.md"),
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


@pytest.mark.parametrize("missing_profile", [COMPARISON, PRIMARY])
def test_after_close_partial_preserves_verified_session_but_not_eligibility(
    tmp_path: Path, missing_profile: str
) -> None:
    surviving = PRIMARY if missing_profile == COMPARISON else COMPARISON
    root, daily, canonical, ledger, shadow, _summary = _after_close_partial_fixture(
        tmp_path, missing_profile=missing_profile
    )
    result = _run_after_close(root, daily, canonical, ledger, shadow)
    assert result.returncode == 0, result.stderr
    payload = json.loads(
        (daily / f"research-default-{EXPECTED}.json").read_text(encoding="utf-8")
    )
    assert payload["status"] == "PARTIAL"
    assert payload["freshness_state"] == "PARTIAL"
    assert payload["current_eligibility"] is False
    assert payload["historical_only"] is False
    # Verified session is independently established and preserved without fabrication.
    assert payload["expected_session"] == EXPECTED
    assert payload["actual_session"] == EXPECTED
    assert payload["decision_session"] == EXPECTED
    # No dangling evidence references or hashes for a partial run.
    assert payload["source_artifact"] is None
    assert payload["evidence_reference"] is None
    assert payload["evidence_sha256"] is None
    assert payload["entry_sha256"] is None
    assert payload["input_identity_sha256"] is None
    evidence = daily / f"research-default-evidence-{EXPECTED}.json"
    assert not evidence.exists()
    # Diagnostic profile data survives, but no profile is current/eligible.
    assert set(payload["profiles"]) == {surviving}
    assert payload["profiles"][surviving]["symbols"] == ["AAA", "BBB", "CCC"]
    assert payload["profile_statuses"][surviving]["status"] != "CURRENT"
    assert payload["profile_statuses"][surviving]["status"] == "UNAVAILABLE"
    assert payload["profile_statuses"][surviving]["current_eligibility"] is False
    assert payload["profile_statuses"][surviving]["actual_profile"] == surviving
    assert payload["profile_statuses"][missing_profile]["status"] == "MISSING"
    assert payload["profile_statuses"][missing_profile]["current_eligibility"] is False
    assert payload["profile_statuses"][missing_profile]["actual_profile"] is None
    # Alert key and log both list every failed profile and the verified session.
    assert payload["alert"]["alert_emitted"] is True
    assert payload["alert"]["key"] == (
        f"after_close|{EXPECTED}|PARTIAL|PARTIAL|{EXPECTED}|"
        f"profile_missing|{PRIMARY},{COMPARISON}"
    )
    log_lines = (
        (daily / f"scan-{EXPECTED}.err").read_text(encoding="utf-8").splitlines()
    )
    alert_lines = [line for line in log_lines if line.startswith("FRESHNESS_ALERT")]
    assert len(alert_lines) == 1
    assert f"expected_session={EXPECTED}" in alert_lines[0]
    assert f"actual_session={EXPECTED}" in alert_lines[0]
    assert f"profiles={PRIMARY},{COMPARISON}" in alert_lines[0]
    report = (daily / f"report-{EXPECTED}.md").read_text(encoding="utf-8")
    assert "Status: `PARTIAL`" in report
    assert f"`{surviving}` (`{EXPECTED}`):" not in report


@pytest.mark.parametrize("missing_profile", [COMPARISON, PRIMARY])
def test_partial_after_close_roundtrips_to_morning_without_upgrade(
    tmp_path: Path, missing_profile: str
) -> None:
    surviving = PRIMARY if missing_profile == COMPARISON else COMPARISON
    root, daily, canonical, ledger, shadow, _summary = _after_close_partial_fixture(
        tmp_path, missing_profile=missing_profile
    )
    result = _run_after_close(root, daily, canonical, ledger, shadow)
    assert result.returncode == 0, result.stderr
    partial = json.loads(
        (daily / f"research-default-{EXPECTED}.json").read_text(encoding="utf-8")
    )
    assert partial["decision_session"] == EXPECTED
    assert partial["current_eligibility"] is False
    # Add the next session to the verified calendar; morning reads the retained
    # after-close artifact and must never upgrade PARTIAL on reread.
    _calendar(
        root,
        ["2026-11-30", "2026-12-01", "2026-12-02"],
        ["2026-11-28", "2026-11-29"],
    )
    premarket = daily / "premarket"
    premarket.mkdir(mode=0o700)
    brief = premarket / f"premarket-{SESSION}.json"
    brief.write_text(
        json.dumps(
            {
                "schema": "premarket-brief@v1",
                "status": "GENERATED",
                "for_session": SESSION,
                "as_of_session": EXPECTED,
                "latest_completed_session": EXPECTED,
            }
        ),
        encoding="utf-8",
    )
    first = _run_morning(root, premarket, brief=brief)
    assert first.returncode == 0, first.stderr
    out = premarket / f"research-default-{SESSION}.json"
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["status"] == "PARTIAL"
    assert payload["freshness_state"] == "PARTIAL"
    assert payload["current_eligibility"] is False
    assert payload["expected_session"] == EXPECTED
    assert payload["actual_session"] == EXPECTED
    assert payload["decision_session"] == EXPECTED
    assert payload["brief_state"] == "VALID"
    assert set(payload["profiles"]) == {surviving}
    assert payload["profiles"][surviving]["symbols"] == ["AAA", "BBB", "CCC"]
    assert payload["profile_statuses"][surviving]["status"] == "UNAVAILABLE"
    assert payload["profile_statuses"][surviving]["current_eligibility"] is False
    assert payload["profile_statuses"][missing_profile]["current_eligibility"] is False
    assert f"|{PRIMARY},{COMPARISON}" in payload["alert"]["key"]
    # Second identical morning read is still PARTIAL and dedupes the alert.
    second = _run_morning(root, premarket, brief=brief)
    assert second.returncode == 0, second.stderr
    repeated = json.loads(out.read_text(encoding="utf-8"))
    assert repeated["status"] == "PARTIAL"
    assert repeated["current_eligibility"] is False
    assert all(
        status["current_eligibility"] is False
        for status in repeated["profile_statuses"].values()
    )
    assert repeated["alert"]["alert_emitted"] is False
    assert repeated["alert"]["deduped"] is True


def test_partial_after_close_with_invalid_brief_resets_profiles_and_roundtrips(
    tmp_path: Path,
) -> None:
    root, daily, canonical, ledger, shadow, _summary = _after_close_partial_fixture(
        tmp_path, missing_profile=COMPARISON
    )
    result = _run_after_close(root, daily, canonical, ledger, shadow)
    assert result.returncode == 0, result.stderr
    _calendar(
        root,
        ["2026-11-30", "2026-12-01", "2026-12-02"],
        ["2026-11-28", "2026-11-29"],
    )
    premarket = daily / "premarket"
    premarket.mkdir(mode=0o700)
    brief = premarket / f"premarket-{SESSION}.json"
    brief.write_text(
        json.dumps(
            {
                "schema": "premarket-brief@v1",
                "status": "GENERATED",
                "for_session": SESSION,
                "as_of_session": "malformed-date",
                "latest_completed_session": "malformed-date",
            }
        ),
        encoding="utf-8",
    )
    invalid = _run_morning(root, premarket, brief=brief)
    assert invalid.returncode == 0, invalid.stderr
    payload = json.loads(
        (premarket / f"research-default-{SESSION}.json").read_text(encoding="utf-8")
    )
    assert payload["status"] == "MISMATCHED"
    assert payload["current_eligibility"] is False
    assert payload["historical_only"] is False
    assert payload["profiles"] is None
    assert payload["decision_session"] is None
    assert payload["actual_session"] is None
    assert payload["profile_statuses"][PRIMARY]["status"] == "UNAVAILABLE"
    assert payload["profile_statuses"][PRIMARY]["current_eligibility"] is False
    assert payload["profile_statuses"][COMPARISON]["status"] == "UNAVAILABLE"
    assert payload["profile_statuses"][COMPARISON]["current_eligibility"] is False
    assert f"|{PRIMARY},{COMPARISON}" in payload["alert"]["key"]
    log_text = (premarket / "premarket.log").read_text(encoding="utf-8")
    assert f"profiles={PRIMARY},{COMPARISON}" in log_text


def test_partial_after_close_valid_recovery_restores_complete_evidence(
    tmp_path: Path,
) -> None:
    root, daily, canonical, ledger, shadow, _summary = _after_close_partial_fixture(
        tmp_path, missing_profile=COMPARISON
    )
    partial_result = _run_after_close(root, daily, canonical, ledger, shadow)
    assert partial_result.returncode == 0, partial_result.stderr
    partial = json.loads(
        (daily / f"research-default-{EXPECTED}.json").read_text(encoding="utf-8")
    )
    assert partial["status"] == "PARTIAL"
    assert partial["alert"]["alert_emitted"] is True

    # Rebuild complete verified ledger and summary for the same session.
    ledger.unlink()
    proc = subprocess.run(  # noqa: S603 - trusted repository test script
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
            str(root / "adjusted_daily"),
            "--ranked-watchlist",
            str(canonical),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    full_summary = json.loads(proc.stdout)
    shadow.write_text(json.dumps(full_summary), encoding="utf-8")
    recovered_result = _run_after_close(root, daily, canonical, ledger, shadow)
    assert recovered_result.returncode == 0, recovered_result.stderr
    recovered = json.loads(
        (daily / f"research-default-{EXPECTED}.json").read_text(encoding="utf-8")
    )
    assert recovered["status"] == "COMPUTED"
    assert recovered["freshness_state"] == "CURRENT"
    assert recovered["current_eligibility"] is True
    assert recovered["decision_session"] == EXPECTED
    assert recovered["actual_session"] == EXPECTED
    assert recovered["source_artifact"] == (
        f"research-default-evidence-{EXPECTED}.json"
    )
    evidence = daily / f"research-default-evidence-{EXPECTED}.json"
    assert evidence.exists()
    assert recovered["evidence_reference"] is not None
    assert recovered["evidence_sha256"] is not None
    assert recovered["entry_sha256"] == full_summary["entry_sha256"]
    assert recovered["input_identity_sha256"] == full_summary["input_identity_sha256"]
    assert set(recovered["profiles"]) == {PRIMARY, COMPARISON}
    assert all(
        status["status"] == "CURRENT" and status["current_eligibility"] is True
        for status in recovered["profile_statuses"].values()
    )
    assert recovered["alert"]["recovered"] is True
    state = json.loads(
        (daily / "freshness-alert-state.json").read_text(encoding="utf-8")
    )
    assert state["active"] == {}
    # Morning on the next session reads the recovered CURRENT artifact.
    _calendar(
        root,
        ["2026-11-30", "2026-12-01", "2026-12-02"],
        ["2026-11-28", "2026-11-29"],
    )
    premarket = daily / "premarket"
    premarket.mkdir(mode=0o700)
    brief = premarket / f"premarket-{SESSION}.json"
    brief.write_text(
        json.dumps(
            {
                "schema": "premarket-brief@v1",
                "status": "GENERATED",
                "for_session": SESSION,
                "as_of_session": EXPECTED,
                "latest_completed_session": EXPECTED,
            }
        ),
        encoding="utf-8",
    )
    morning = _run_morning(root, premarket, brief=brief)
    assert morning.returncode == 0, morning.stderr
    morning_payload = json.loads(
        (premarket / f"research-default-{SESSION}.json").read_text(encoding="utf-8")
    )
    assert morning_payload["status"] == "COMPUTED"
    assert morning_payload["freshness_state"] == "CURRENT"
    assert morning_payload["current_eligibility"] is True
    assert morning_payload["decision_session"] == EXPECTED
    assert set(morning_payload["profiles"]) == {PRIMARY, COMPARISON}
    assert all(
        status["status"] == "CURRENT" and status["current_eligibility"] is True
        for status in morning_payload["profile_statuses"].values()
    )
