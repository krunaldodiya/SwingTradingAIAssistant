"""Discriminating offline regressions for #667 review hardening."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tests import test_daily_scan_runner as daily_helpers
from tests.test_scan_freshness import (
    ALIAS,
    COMPARISON,
    DAILY,
    HELPER,
    PREMARKET,
    PRIMARY,
    _calendar,
    _computed,
    _run_premarket,
    _write_canonical_watchlist,
)

REPO = Path(__file__).parents[1]
SESSION = "2026-12-02"
EXPECTED = "2026-12-01"


def _repo_with_helper(tmp_path: Path, *, market_data: bool = False) -> Path:
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True, exist_ok=True)
    (repo / ".venv" / "bin").mkdir(parents=True, exist_ok=True)
    shutil.copy2(PREMARKET, repo / "scripts" / "premarket_brief.sh")
    shutil.copy2(HELPER, repo / "scripts" / "research_default_freshness.py")
    if not (repo / "src").exists():
        (repo / "src").symlink_to(REPO / "src", target_is_directory=True)
    ensure = repo / "scripts" / "ensure_local_environment.sh"
    ensure.write_text("#!/usr/bin/env bash\nexit 0\n")
    ensure.chmod(0o755)
    if market_data:
        path = repo / ".venv" / "bin" / "market-data"
        path.write_text(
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
        path.chmod(0o755)
    return repo


def _morning_fixture(tmp_path: Path) -> Path:
    root = tmp_path / "data"
    root.mkdir(mode=0o700)
    _calendar(
        root, ["2026-11-30", "2026-12-01", "2026-12-02"], ["2026-11-28", "2026-11-29"]
    )
    daily = root / "daily-scan"
    daily.mkdir(mode=0o700)
    (daily / "research-default-2026-12-01.json").write_text(
        json.dumps(_computed(EXPECTED)), encoding="utf-8"
    )
    return root


def _run_helper(
    args: list[str], env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - trusted repository test script
        [sys.executable, str(HELPER), *args],
        env=os.environ | (env or {}),
        capture_output=True,
        text=True,
        check=False,
    )


def _canonical_and_shadow(
    tmp_path: Path, session: str = EXPECTED
) -> tuple[Path, Path, Path, dict[str, object]]:
    root = tmp_path / "root"
    root.mkdir(mode=0o700)
    canonical = _write_canonical_watchlist(root, session)
    adjusted = root / "adjusted_daily"
    adjusted.mkdir()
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
    return root, canonical, ledger, summary


def _after_close_args(
    root: Path, session: str, shadow: Path, canonical: Path, ledger: Path
) -> list[str]:
    log = root / "daily-scan"
    return [
        "after-close",
        "--storage-root",
        str(root),
        "--log-dir",
        str(log),
        "--session",
        session,
        "--output",
        str(log / f"research-default-{session}.json"),
        "--report",
        str(log / f"report-{session}.md"),
        "--log",
        str(log / f"scan-{session}.err"),
        "--state",
        str(log / "freshness-alert-state.json"),
        "--shadow-output",
        str(shadow),
        "--shadow-ledger",
        str(ledger),
        "--canonical-ranking",
        str(canonical),
        "--evidence-output",
        str(log / f"research-default-evidence-{session}.json"),
    ]


def test_after_close_binds_canonical_ledger_and_durable_reference(
    tmp_path: Path,
) -> None:
    root, canonical, ledger, summary = _canonical_and_shadow(tmp_path)
    shadow = root / "shadow-summary.json"
    shadow.write_text(json.dumps(summary), encoding="utf-8")
    args = _after_close_args(root, EXPECTED, shadow, canonical, ledger)

    result = _run_helper(args)

    assert result.returncode == 0, result.stderr
    payload = json.loads(
        (root / "daily-scan" / f"research-default-{EXPECTED}.json").read_text(
            encoding="utf-8"
        )
    )
    assert payload["status"] == "COMPUTED"
    assert payload["freshness_state"] == "CURRENT"
    assert payload["decision_session"] == EXPECTED
    assert payload["primary_profile"] == PRIMARY
    assert payload["primary_profile_alias"] == ALIAS
    assert payload["comparison_profile"] == COMPARISON
    assert payload["profiles"][PRIMARY]["role"] == "PRIMARY_DEFAULT_RESEARCH"
    assert payload["profiles"][COMPARISON]["role"] == "COMPARISON_BASELINE"
    evidence_name = Path(payload["source_artifact"])
    evidence = root / "daily-scan" / evidence_name
    assert evidence.exists()
    assert not evidence.is_symlink()
    assert evidence.stat().st_mode & 0o777 == 0o600
    reference = payload["evidence_reference"]
    assert reference["canonical_ranking"]["session"] == EXPECTED
    assert reference["canonical_ranking"]["universe"] == "NIFTY_500"
    assert reference["shadow_ledger_entry"]["entry_sha256"]
    ledger_entry = json.loads(ledger.read_text(encoding="utf-8").splitlines()[0])
    assert (
        reference["shadow_ledger_entry"]["entry_sha256"] == ledger_entry["entry_sha256"]
    )
    assert (
        reference["shadow_ledger_entry"]["input_identity_sha256"]
        == ledger_entry["input_identity_sha256"]
    )
    assert "research-default-shadow-" not in json.dumps(payload)
    assert str(tmp_path) not in json.dumps(payload)
    shadow.unlink()
    assert evidence.exists()
    evidence_payload = json.loads(evidence.read_text(encoding="utf-8"))
    assert (
        evidence_payload["shadow_ledger_entry"]["entry_sha256"]
        == (ledger_entry["entry_sha256"])
    )


def test_after_close_rejects_swapped_canonical_summary_or_ledger(
    tmp_path: Path,
) -> None:
    root, canonical, ledger, summary = _canonical_and_shadow(tmp_path)
    shadow = root / "shadow-summary.json"
    shadow.write_text(json.dumps(summary), encoding="utf-8")
    args = _after_close_args(root, EXPECTED, shadow, canonical, ledger)

    # Swap the canonical ranking after the ledger entry was created.
    _write_canonical_watchlist(root, EXPECTED, ["ZZZ", "YYY", "XXX"])
    result = _run_helper(args)
    assert result.returncode == 0, result.stderr
    payload = json.loads(
        (root / "daily-scan" / f"research-default-{EXPECTED}.json").read_text(
            encoding="utf-8"
        )
    )
    assert payload["status"] == "MISMATCHED"
    assert payload["freshness_state"] == "MISMATCHED"
    assert payload["current_eligibility"] is False
    assert payload["profiles"] is None
    assert payload["reason"] == "input_identity_mismatch"
    assert payload["source_artifact"] is None
    assert not (
        root / "daily-scan" / f"research-default-evidence-{EXPECTED}.json"
    ).exists()

    # Restore canonical, then swap summary entry digest.
    _write_canonical_watchlist(root, EXPECTED)
    swapped = {**summary, "entry_sha256": "9" * 64}
    shadow.write_text(json.dumps(swapped), encoding="utf-8")
    result = _run_helper(args)
    assert result.returncode == 0, result.stderr
    payload = json.loads(
        (root / "daily-scan" / f"research-default-{EXPECTED}.json").read_text(
            encoding="utf-8"
        )
    )
    assert payload["status"] == "MISMATCHED"
    assert payload["profiles"] is None
    assert payload["reason"] == "shadow_summary_mismatch"

    # Restore summary, then swap summary profiles while keeping entry digest.
    altered = json.loads(json.dumps(summary))
    altered["profiles"][PRIMARY]["symbols"] = ["SWAP"]
    shadow.write_text(json.dumps(altered), encoding="utf-8")
    result = _run_helper(args)
    assert result.returncode == 0, result.stderr
    payload = json.loads(
        (root / "daily-scan" / f"research-default-{EXPECTED}.json").read_text(
            encoding="utf-8"
        )
    )
    assert payload["status"] == "MISMATCHED"
    assert payload["profiles"] is None
    assert payload["reason"] == "shadow_summary_mismatch"

    # Restore summary, then tamper the ledger entry digest.
    shadow.write_text(json.dumps(summary), encoding="utf-8")
    entry = json.loads(ledger.read_text(encoding="utf-8").splitlines()[0])
    entry["decision_session"] = "2026-11-28"
    ledger.write_text(json.dumps(entry) + "\n", encoding="utf-8")
    result = _run_helper(args)
    assert result.returncode == 0, result.stderr
    payload = json.loads(
        (root / "daily-scan" / f"research-default-{EXPECTED}.json").read_text(
            encoding="utf-8"
        )
    )
    assert payload["status"] == "MISMATCHED"
    assert payload["profiles"] is None
    assert payload["reason"] in {"shadow_ledger_corrupt", "shadow_entry_mismatch"}


def test_uncomputed_and_missing_results_keep_unknown_decision_session(
    tmp_path: Path,
) -> None:
    root = _morning_fixture(tmp_path)
    daily = root / "daily-scan"
    (daily / "research-default-2026-12-01.json").unlink()
    out = daily / "premarket" / f"research-default-{SESSION}.json"
    result = _run_helper(
        [
            "morning",
            "--storage-root",
            str(root),
            "--for-session",
            SESSION,
            "--output",
            str(out),
            "--log",
            str(daily / "premarket" / "premarket.log"),
            "--state",
            str(daily / "premarket" / "freshness-alert-state.json"),
        ]
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["status"] == "NOT_COMPUTED"
    assert payload["decision_session"] is None
    assert payload["actual_session"] is None
    assert payload["expected_session"] == EXPECTED
    assert payload["profiles"] is None

    # After-close missing input and failed shadow must not invent decision_session.
    empty_root = tmp_path / "empty-root"
    empty_root.mkdir(mode=0o700)
    log = empty_root / "logs"
    for extra, reason in (
        (["--missing-input", "canonical_ranked_watchlist"], "missing_inputs"),
        (["--shadow-exit", "7"], "shadow_exit_7"),
    ):
        result = _run_helper(
            [
                "after-close",
                "--storage-root",
                str(empty_root),
                "--log-dir",
                str(log),
                "--session",
                EXPECTED,
                "--output",
                str(log / f"research-default-{EXPECTED}.json"),
                "--log",
                str(log / f"scan-{EXPECTED}.err"),
                "--state",
                str(log / "freshness-alert-state.json"),
                *extra,
            ]
        )
        assert result.returncode == 0, result.stderr
        payload = json.loads(
            (log / f"research-default-{EXPECTED}.json").read_text(encoding="utf-8")
        )
        assert payload["decision_session"] is None
        assert payload["actual_session"] is None
        assert payload["expected_session"] == EXPECTED
        assert payload["reason"] == reason
        assert payload["freshness_state"] == (
            "MISSING" if reason == "missing_inputs" else "FAILED"
        )


@pytest.mark.parametrize(
    "mutate",
    [
        "schema",
        "primary_alias",
        "default_alias",
        "primary_profile",
        "comparison",
        "role",
        "flag",
        "nested_alias",
        "nested_flag",
    ],
)
def test_source_metadata_contradictions_reject_current_eligibility(
    tmp_path: Path, mutate: str
) -> None:
    root = _morning_fixture(tmp_path)
    path = root / "daily-scan" / "research-default-2026-12-01.json"
    payload = _computed(EXPECTED)
    if mutate == "schema":
        payload["schema"] = "wrong@v1"
    elif mutate == "primary_alias":
        payload["primary_profile_alias"] = "OTHER"
    elif mutate == "default_alias":
        payload["default_research_profile_alias"] = "OTHER"
    elif mutate == "primary_profile":
        payload["primary_profile"] = COMPARISON
    elif mutate == "comparison":
        payload["comparison_profile"] = "OTHER"
    elif mutate == "role":
        payload["profiles"][PRIMARY]["role"] = "COMPARISON_BASELINE"
    elif mutate == "flag":
        payload["no_auto_execution"] = False
    elif mutate == "nested_alias":
        payload["research_default"] = {
            "primary_profile_alias": "OTHER",
            "primary_profile": PRIMARY,
            "default_research_profile": PRIMARY,
            "comparison_profile": COMPARISON,
            "research_only": True,
            "promotion": "owner_approved_research_default_2026_12_29",
            "no_auto_execution": True,
            "historical_max_dd_25bps_pct": 26.07,
            "historical_max_dd_25bps_excess_pp": 1.07,
            "historical_max_dd_ceiling_pct": 25.0,
        }
    elif mutate == "nested_flag":
        payload["research_default"] = {
            "primary_profile_alias": ALIAS,
            "primary_profile": PRIMARY,
            "default_research_profile": PRIMARY,
            "comparison_profile": COMPARISON,
            "research_only": True,
            "promotion": "owner_approved_research_default_2026_12_29",
            "no_auto_execution": False,
            "historical_max_dd_25bps_pct": 26.07,
            "historical_max_dd_25bps_excess_pp": 1.07,
            "historical_max_dd_ceiling_pct": 25.0,
        }
    payload["private_payload_echo"] = "PRIVATE_TOP"
    payload["profiles"][PRIMARY]["ignored_extra"] = "PRIVATE_NESTED"
    path.write_text(json.dumps(payload), encoding="utf-8")
    out = root / "daily-scan" / "premarket" / f"research-default-{SESSION}.json"

    result = _run_helper(
        [
            "morning",
            "--storage-root",
            str(root),
            "--for-session",
            SESSION,
            "--output",
            str(out),
            "--log",
            str(root / "daily-scan" / "premarket" / "premarket.log"),
            "--state",
            str(root / "daily-scan" / "premarket" / "freshness-alert-state.json"),
        ]
    )

    assert result.returncode == 0, result.stderr
    projected = json.loads(out.read_text(encoding="utf-8"))
    assert projected["status"] in {"MISMATCHED", "NOT_COMPUTED"}
    assert projected["current_eligibility"] is False
    assert projected["profiles"] is None
    assert "PRIVATE_TOP" not in json.dumps(projected)
    assert "PRIVATE_NESTED" not in json.dumps(projected)
    assert "private_payload_echo" not in projected


def test_valid_source_is_strictly_projected_and_unknown_reason_is_closed(
    tmp_path: Path,
) -> None:
    root = _morning_fixture(tmp_path)
    daily = root / "daily-scan"
    path = daily / "research-default-2026-12-01.json"
    payload = _computed(EXPECTED)
    payload["private_payload_echo"] = "PRIVATE_TOP"
    payload["profiles"][PRIMARY]["ignored_extra"] = "PRIVATE_NESTED"
    path.write_text(json.dumps(payload), encoding="utf-8")
    premarket = daily / "premarket"
    premarket.mkdir(mode=0o700)
    out = premarket / f"research-default-{SESSION}.json"

    result = _run_helper(
        [
            "morning",
            "--storage-root",
            str(root),
            "--for-session",
            SESSION,
            "--output",
            str(out),
            "--log",
            str(premarket / "premarket.log"),
            "--state",
            str(premarket / "freshness-alert-state.json"),
        ]
    )
    assert result.returncode == 0, result.stderr
    projected = json.loads(out.read_text(encoding="utf-8"))
    assert projected["status"] == "COMPUTED"
    assert projected["current_eligibility"] is True
    assert "PRIVATE_TOP" not in json.dumps(projected)
    assert "PRIVATE_NESTED" not in json.dumps(projected)
    assert projected["profiles"][PRIMARY]["role"] == "PRIMARY_DEFAULT_RESEARCH"
    assert set(projected["profiles"][PRIMARY]) == {"role", "symbols"}

    # Failed source with an arbitrary reason must project a closed code only.
    path.write_text(
        json.dumps(
            {
                **_computed(EXPECTED),
                "status": "NOT_COMPUTED",
                "reason": "PRIVATE path /home/owner/secret token=abc",
                "profiles": None,
            }
        ),
        encoding="utf-8",
    )
    result = _run_helper(
        [
            "morning",
            "--storage-root",
            str(root),
            "--for-session",
            SESSION,
            "--output",
            str(out),
            "--log",
            str(premarket / "premarket.log"),
            "--state",
            str(premarket / "freshness-alert-state.json"),
        ]
    )
    assert result.returncode == 0, result.stderr
    projected = json.loads(out.read_text(encoding="utf-8"))
    assert projected["reason"] == "source_reason_unavailable"
    assert "PRIVATE" not in json.dumps(projected)
    assert "token=" not in json.dumps(projected)
    assert projected["decision_session"] is None


def test_morning_expected_date_is_independent_of_older_brief_but_brief_is_checked(
    tmp_path: Path,
) -> None:
    root = _morning_fixture(tmp_path)
    premarket = root / "daily-scan" / "premarket"
    premarket.mkdir(mode=0o700)
    brief = premarket / f"premarket-{SESSION}.json"
    brief.write_text(
        json.dumps(
            {
                "schema": "wrong-brief-schema",
                "status": "GENERATED",
                "for_session": "2026-11-27",
                "latest_completed_session": "2026-11-27",
                "as_of_session": "2026-11-27",
            }
        ),
        encoding="utf-8",
    )
    out = premarket / f"research-default-{SESSION}.json"
    args = [
        "morning",
        "--storage-root",
        str(root),
        "--for-session",
        SESSION,
        "--output",
        str(out),
        "--log",
        str(premarket / "premarket.log"),
        "--state",
        str(premarket / "freshness-alert-state.json"),
        "--brief",
        str(brief),
    ]
    result = _run_helper(args)
    assert result.returncode == 0, result.stderr
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["expected_session"] == EXPECTED
    assert payload["expected_session_artifact"]["decision_session"] == EXPECTED
    assert payload["brief_state"] == "INVALID"
    assert payload["brief_reason"] == "brief_schema_mismatch"
    assert payload["status"] == "MISMATCHED"
    assert payload["current_eligibility"] is False

    brief.write_text(
        json.dumps(
            {
                "schema": "premarket-brief@v1",
                "status": "BROKEN_STATUS",
                "for_session": SESSION,
                "latest_completed_session": EXPECTED,
                "as_of_session": EXPECTED,
            }
        ),
        encoding="utf-8",
    )
    result = _run_helper(args)
    result_payload = json.loads(out.read_text(encoding="utf-8"))
    assert result_payload["status"] == "MISMATCHED"
    assert result_payload["brief_state"] == "INVALID"
    assert result_payload["brief_reason"] == "brief_status_invalid"

    brief.write_text(
        json.dumps(
            {
                "schema": "premarket-brief@v1",
                "status": "GENERATED",
                "for_session": SESSION,
                "latest_completed_session": EXPECTED,
                "as_of_session": EXPECTED,
            }
        ),
        encoding="utf-8",
    )
    result = _run_helper(args)
    assert result.returncode == 0, result.stderr
    valid = json.loads(out.read_text(encoding="utf-8"))
    assert valid["status"] == "COMPUTED"
    assert valid["current_eligibility"] is True
    assert valid["brief_state"] == "VALID"


def test_premarket_preflight_failure_records_failed_state_alert_and_recovers(
    tmp_path: Path,
) -> None:
    repo = _repo_with_helper(tmp_path, market_data=False)
    root = tmp_path / "data"
    result = _run_premarket(repo, root, SESSION)
    assert result.returncode == 78
    out = root / "daily-scan" / "premarket" / f"research-default-{SESSION}.json"
    assert out.exists()
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["status"] == "NOT_COMPUTED"
    assert payload["freshness_state"] == "FAILED"
    assert payload["reason"] == "premarket_cli_missing"
    assert payload["decision_session"] is None
    assert out.stat().st_mode & 0o777 == 0o600
    alerts = (root / "daily-scan" / "premarket" / "freshness-alerts.log").read_text(
        encoding="utf-8"
    )
    assert alerts.count("FRESHNESS_ALERT") == 1

    repeat = _run_premarket(repo, root, SESSION)
    assert repeat.returncode == 78
    alerts = (root / "daily-scan" / "premarket" / "freshness-alerts.log").read_text(
        encoding="utf-8"
    )
    assert alerts.count("FRESHNESS_ALERT") == 1
    state = json.loads(
        (root / "daily-scan" / "premarket" / "freshness-alert-state.json").read_text(
            encoding="utf-8"
        )
    )
    assert state["active"]["morning"]["seen_count"] == 2

    # Recover: install the CLI, add calendar + expected ranking.
    _calendar(
        root, ["2026-11-30", "2026-12-01", "2026-12-02"], ["2026-11-28", "2026-11-29"]
    )
    (root / "daily-scan" / "research-default-2026-12-01.json").write_text(
        json.dumps(_computed(EXPECTED)), encoding="utf-8"
    )
    _repo_with_helper(tmp_path, market_data=True)
    recovered = _run_premarket(repo, root, SESSION)
    assert recovered.returncode == 0, recovered.stderr
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["status"] == "COMPUTED"
    assert payload["current_eligibility"] is True
    alerts = (root / "daily-scan" / "premarket" / "freshness-alerts.log").read_text(
        encoding="utf-8"
    )
    assert alerts.count("FRESHNESS_ALERT") == 1
    assert alerts.count("FRESHNESS_RECOVERED") == 1
    state = json.loads(
        (root / "daily-scan" / "premarket" / "freshness-alert-state.json").read_text(
            encoding="utf-8"
        )
    )
    assert state["active"] == {}


def test_daily_early_failure_alerts_once_then_recovers(tmp_path: Path) -> None:
    script = DAILY
    root = tmp_path
    daily_helpers._schedule(root, closed=None)
    log = root / "log"
    log.mkdir()
    source = root / "scan-source.json"
    daily_helpers._page(source, ["AAA"])
    doppler = root / "doppler"
    stub_log = root / "calls.log"
    daily_helpers._stub_doppler(doppler, stub_log, log / "scan-2026-10-23.json")
    canonical = _write_canonical_watchlist(root, "2026-10-23")
    canonical.chmod(0o600)
    (root / "adjusted_daily").mkdir()
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(root),
        "SWING_LOG_DIR": str(log),
        **daily_helpers._capture_env(root, log),
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_ALLOW_OVERWRITE": "1",
        "SWING_REPO": str(script.parents[1]),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "DOPPLER_BIN": str(root / "missing-doppler"),
        "STUB_LOG": str(stub_log),
        "STUB_SOURCE": str(source),
        "SWING_LEDGER_ROOT": str(root / "ledger"),
        "SWING_RCLONE_BIN": "/bin/true",
    }
    first = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )
    assert first.returncode == 2
    out = log / "research-default-2026-10-23.json"
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["status"] == "NOT_COMPUTED"
    assert payload["freshness_state"] == "FAILED"
    assert payload["reason"] == "daily_doppler_unavailable"
    assert payload["decision_session"] is None
    alerts = (log / "freshness-alerts.log").read_text(encoding="utf-8")
    assert alerts.count("FRESHNESS_ALERT") == 1

    second = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )
    assert second.returncode == 2
    alerts = (log / "freshness-alerts.log").read_text(encoding="utf-8")
    assert alerts.count("FRESHNESS_ALERT") == 1

    # Recover with a normal full pass.
    env["DOPPLER_BIN"] = str(doppler)
    env["SWING_LEDGER_ROOT"] = str(root / "ledger")
    (root / "ledger" / "entries" / "2026").mkdir(parents=True, exist_ok=True)
    recovered = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )
    assert recovered.returncode == 0, recovered.stderr
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["status"] == "COMPUTED"
    assert payload["current_eligibility"] is True
    payload_text = out.read_text(encoding="utf-8")
    assert "research-default-shadow-" not in payload_text
    assert str(tmp_path) not in payload_text
    assert (log / "research-default-evidence-2026-10-23.json").exists()
    alerts = (log / "freshness-alerts.log").read_text(encoding="utf-8")
    assert alerts.count("FRESHNESS_ALERT") == 1
    assert alerts.count("FRESHNESS_RECOVERED") == 1


def test_corrupt_alert_state_is_never_silently_reset(tmp_path: Path) -> None:
    root = _morning_fixture(tmp_path)
    premarket = root / "daily-scan" / "premarket"
    premarket.mkdir(mode=0o700)
    state = premarket / "freshness-alert-state.json"
    corrupt = b'{"schema": "wrong-state", "active": [], "events": []}\n'
    state.write_bytes(corrupt)
    out = premarket / f"research-default-{SESSION}.json"
    result = _run_helper(
        [
            "morning",
            "--storage-root",
            str(root),
            "--for-session",
            SESSION,
            "--output",
            str(out),
            "--log",
            str(premarket / "premarket.log"),
            "--state",
            str(state),
        ]
    )
    assert result.returncode != 0
    assert state.read_bytes() == corrupt
    assert "corrupt" in result.stderr.lower()
    assert "SECRET" not in result.stderr


def test_premarket_success_does_not_ignore_helper_failure_on_corrupt_state(
    tmp_path: Path,
) -> None:
    repo = _repo_with_helper(tmp_path, market_data=True)
    root = _morning_fixture(tmp_path)
    premarket = root / "daily-scan" / "premarket"
    premarket.mkdir(mode=0o700)
    state = premarket / "freshness-alert-state.json"
    state.write_text("not-json", encoding="utf-8")
    before = state.read_bytes()
    result = _run_premarket(repo, root, SESSION)
    assert result.returncode != 0
    assert state.read_bytes() == before
    assert "freshness" in result.stderr.lower() or "corrupt" in result.stderr.lower()


def test_premarket_invalid_date_override_is_rejected_before_deletion(
    tmp_path: Path,
) -> None:
    repo = _repo_with_helper(tmp_path, market_data=True)
    root = tmp_path / "data"
    premarket = root / "daily-scan" / "premarket"
    (premarket / "research-default-a").mkdir(parents=True, mode=0o700)
    sentinel = root / "daily-scan" / "sentinel.json"
    sentinel.write_text('{"keep":true}', encoding="utf-8")
    result = _run_premarket(repo, root, "a/../../sentinel", STUB_PREMARKET_EXIT="0")
    assert result.returncode == 78
    assert sentinel.read_text(encoding="utf-8") == '{"keep":true}'


def test_calendar_uses_digest_verified_schedules_cutoff_and_detects_conflicts(
    tmp_path: Path,
) -> None:
    root = _morning_fixture(tmp_path)
    # Unrelated nested calendar-like files must not be walked or selected.
    unrelated = root / "other" / "calendar-schedules" / "x"
    unrelated.mkdir(parents=True)
    for index in range(205):
        (unrelated / f"{index:03d}.json").write_text("not-json", encoding="utf-8")
    # Future schedule as_of after target must not change the historical view.
    future_dir = root / "calendar-schedules" / "sha256"
    future = {
        "as_of": "2026-12-10T00:00:00.000000Z",
        "covered_from": "2026-11-30",
        "covered_to": "2026-12-02",
        "closures": [
            {"trade_date": "2026-11-30", "reason": "TEST"},
            {"trade_date": "2026-12-01", "reason": "TEST"},
            {"trade_date": "2026-12-02", "reason": "TEST"},
        ],
        "sessions": [],
        "schema_version": 3,
        "source": "nse-upstox-composed-calendar",
        "source_release": "composed-calendar@v1=" + "c" * 64,
        "timezone": "Asia/Kolkata",
    }
    raw = json.dumps(future).encode()
    (future_dir / f"{hashlib.sha256(raw).hexdigest()}.json").write_bytes(raw)
    premarket = root / "daily-scan" / "premarket"
    premarket.mkdir(mode=0o700)
    out = premarket / f"research-default-{SESSION}.json"
    args = [
        "morning",
        "--storage-root",
        str(root),
        "--for-session",
        SESSION,
        "--output",
        str(out),
        "--log",
        str(premarket / "premarket.log"),
        "--state",
        str(premarket / "freshness-alert-state.json"),
    ]
    result = _run_helper(args)
    assert result.returncode == 0, result.stderr
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["expected_session"] == EXPECTED
    assert payload["status"] == "COMPUTED"

    # Equal-time conflicting schedules must fail closed instead of picking one.
    conflict = {
        "as_of": "2026-11-20T00:00:00.000000Z",
        "covered_from": "2026-11-30",
        "covered_to": "2026-12-02",
        "closures": [
            {"trade_date": "2026-11-30", "reason": "TEST"},
            {"trade_date": "2026-12-01", "reason": "TEST"},
        ],
        "sessions": [
            {"trade_date": "2026-12-02", "kind": "REGULAR"},
        ],
        "schema_version": 3,
        "source": "nse-upstox-composed-calendar",
        "source_release": "composed-calendar@v1=" + "d" * 64,
        "timezone": "Asia/Kolkata",
    }
    raw = json.dumps(conflict).encode()
    (future_dir / f"{hashlib.sha256(raw).hexdigest()}.json").write_bytes(raw)
    result = _run_helper(args)
    assert result.returncode == 0, result.stderr
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["expected_session"] is None
    assert payload["status"] == "NOT_COMPUTED"
    assert payload["decision_session"] is None
    assert payload["current_eligibility"] is False


@pytest.mark.parametrize(
    ("target", "expected_exit"),
    [
        ("output", 5),
        ("log", 5),
        ("report", 5),
        ("state", 5),
        ("evidence", 5),
        ("shadow", 0),
    ],
)
def test_helper_rejects_symlinked_changed_paths(
    tmp_path: Path, target: str, expected_exit: int
) -> None:
    root = _morning_fixture(tmp_path)
    premarket = root / "daily-scan" / "premarket"
    premarket.mkdir(mode=0o700)
    sentinel = tmp_path / "sentinel.txt"
    sentinel.write_text("KEEP", encoding="utf-8")
    paths = {
        "output": premarket / f"research-default-{SESSION}.json",
        "log": premarket / "premarket.log",
        "state": premarket / "freshness-alert-state.json",
        "report": root / "daily-scan" / "report-2026-12-02.md",
    }
    args = [
        "morning",
        "--storage-root",
        str(root),
        "--for-session",
        SESSION,
        "--output",
        str(paths["output"]),
        "--log",
        str(paths["log"]),
        "--state",
        str(paths["state"]),
    ]
    if target in {"report", "evidence", "shadow"}:
        root2, canonical, ledger, summary = _canonical_and_shadow(tmp_path)
        shadow = root2 / "shadow-summary.json"
        shadow.write_text(json.dumps(summary), encoding="utf-8")
        log = root2 / "daily-scan"
        if target == "report":
            (log / "report-2026-12-01.md").symlink_to(sentinel)
        elif target == "evidence":
            (log / f"research-default-evidence-{EXPECTED}.json").symlink_to(sentinel)
        else:
            shadow.unlink()
            shadow.symlink_to(sentinel)
        result = _run_helper(
            _after_close_args(root2, EXPECTED, shadow, canonical, ledger)
        )
        assert result.returncode == expected_exit
        assert sentinel.read_text(encoding="utf-8") == "KEEP"
        if target == "shadow":
            payload = json.loads(
                (log / f"research-default-{EXPECTED}.json").read_text(encoding="utf-8")
            )
            assert payload["status"] == "MISMATCHED"
            assert payload["reason"] == "shadow_summary_unsafe"
            assert payload["current_eligibility"] is False
        return
    paths[target].symlink_to(sentinel)
    result = _run_helper(args)
    assert result.returncode == expected_exit
    assert sentinel.read_text(encoding="utf-8") == "KEEP"


def test_helper_respects_separate_configured_locations_and_owner_modes(
    tmp_path: Path,
) -> None:
    root = _morning_fixture(tmp_path)
    custom = tmp_path / "custom-state"
    custom.mkdir(mode=0o700)
    custom_log = tmp_path / "other-log"
    custom_log.mkdir(mode=0o700)
    out = custom / f"research-default-{SESSION}.json"
    state = custom_log / "state.json"
    log = custom_log / "events.log"
    result = _run_helper(
        [
            "morning",
            "--storage-root",
            str(root),
            "--for-session",
            SESSION,
            "--output",
            str(out),
            "--log",
            str(log),
            "--state",
            str(state),
        ]
    )
    assert result.returncode == 0, result.stderr
    assert out.stat().st_mode & 0o777 == 0o600
    assert state.stat().st_mode & 0o777 == 0o600
    assert log.stat().st_mode & 0o777 == 0o600
    assert json.loads(out.read_text(encoding="utf-8"))["status"] == "COMPUTED"


def test_daily_holiday_and_dry_run_do_not_alert_and_remove_stale_non_dry(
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
    assert not (log / "freshness-alerts.log").exists()
    assert not (log / "freshness-alert-state.json").exists()
    scan_err = log / "scan-2026-10-20.err"
    assert not scan_err.exists() or "FRESHNESS_ALERT" not in scan_err.read_text(
        encoding="utf-8"
    )
