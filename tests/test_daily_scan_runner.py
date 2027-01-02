from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import date, timedelta
from pathlib import Path

import pytest

from swing_trading_ai_assistant.market_data.storage_root_lease import (
    LeaseOutcome,
    StorageRootLease,
)


def _schedule(root: Path, *, closed: str | None) -> None:
    directory = root / "calendar-schedules" / "sha256"
    directory.mkdir(parents=True, exist_ok=True)
    start = date(2026, 10, 1)
    end = date(2026, 10, 31)
    closed_day = date.fromisoformat(closed) if closed else None
    sessions = []
    closures = []
    cursor = start
    while cursor <= end:
        if cursor == closed_day:
            closures.append({"trade_date": cursor.isoformat(), "reason": "TEST"})
        elif cursor.weekday() < 5:
            sessions.append(
                {
                    "trade_date": cursor.isoformat(),
                    "kind": "REGULAR",
                    "open_at": "2026-10-01T03:45:00.000000Z",
                    "close_at": "2026-10-01T10:00:00.000000Z",
                }
            )
        else:
            closures.append({"trade_date": cursor.isoformat(), "reason": "WEEKEND"})
        cursor += timedelta(days=1)
    value = {
        "as_of": "2026-10-01T00:00:00.000000Z",
        "covered_from": "2026-10-01",
        "covered_to": "2026-10-31",
        "closures": closures,
        "sessions": sessions,
        "schema_version": 3,
        "source": "nse-upstox-composed-calendar",
        "source_release": "composed-calendar@v1=" + "b" * 64,
        "timezone": "Asia/Kolkata",
    }
    raw = json.dumps(value, sort_keys=True).encode()
    digest = hashlib.sha256(raw).hexdigest()
    (directory / f"{digest}.json").write_bytes(raw)


def _run(
    script: Path, root: Path, log: Path, date: str
) -> subprocess.CompletedProcess[str]:
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(root),
        "SWING_LOG_DIR": str(log),
        **_capture_env(root, log),
        "SWING_DATE_OVERRIDE": date,
        "SWING_DRY_RUN": "1",
    }
    return subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )


def test_runner_skips_nse_holiday(tmp_path: Path) -> None:
    script = Path(__file__).parents[1] / "scripts" / "daily_after_close_scan.sh"
    _schedule(tmp_path, closed="2026-10-20")
    result = _run(script, tmp_path, tmp_path / "log", "2026-10-20")
    assert result.returncode == 0
    assert result.stdout.strip() == "SKIP holiday"


def test_runner_skips_duplicate_page(tmp_path: Path) -> None:
    script = Path(__file__).parents[1] / "scripts" / "daily_after_close_scan.sh"
    _schedule(tmp_path, closed=None)
    log = tmp_path / "log"
    log.mkdir()
    (log / "scan-2026-10-23.json").write_text("{}")
    result = _run(script, tmp_path, log, "2026-10-23")
    assert result.returncode == 0
    assert result.stdout.strip() == "SKIP duplicate"


def _page(path: Path, candidates: list[str]) -> None:
    path.write_text(
        json.dumps(
            {
                "decision_evidence_handle": "0" * 64,
                "schema": "scan-decision-evidence-envelope@v1",
                "scan": {
                    "schema": "swing-trade-scan@v3",
                    "scan_timestamp": "2026-10-23T15:00:00.000000Z",
                    "candidates": [{"symbol": symbol} for symbol in candidates],
                },
            }
        )
    )


def _canonical_watchlist(
    root: Path, session: str, symbols: tuple[str, ...] = ("AAA", "BBB", "CCC")
) -> None:
    directory = (
        root / "paper-observations-v1" / "rank-first-daily" / "ranked-watchlists"
    )
    directory.mkdir(parents=True, exist_ok=True)
    pool = [
        {
            "rank": index,
            "symbol": symbol,
            "isin": f"INE{index:09d}",
            "industry": f"IND{index}",
            "score": float(len(symbols) - index + 1),
        }
        for index, symbol in enumerate(symbols, 1)
    ]
    decision = {
        "schema": "isolated-swing-paper-close@v1",
        "profile": "nifty500-industry-buffered-breadth-rank-first",
        "status": "WATCHLIST_ONLY",
        "universe": "NIFTY_500",
        "session": session,
        "next_session": None,
        "review": None,
        "shortlist": list(symbols[:2]),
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
    (directory / f"paper-rank-first-{session}.json").write_text(
        json.dumps(envelope), encoding="utf-8"
    )


def _stub_doppler(path: Path, log: Path, page: Path) -> None:
    """Record calls, replay the scan page and run Rotation-4 review stubs."""
    path.write_text(
        "#!/usr/bin/env bash\n"
        'printf "%s\\n" "$*" >> "$STUB_LOG"\n'
        'case "$*" in\n'
        '  *" scan "*) cat "$STUB_SOURCE" ;;\n'
        '  *"rotation4_readiness review"*)\n'
        '    while [ "$#" -gt 0 ]; do\n'
        '      if [ "$1" = "--" ]; then shift; exec "$@"; fi\n'
        "      shift\n"
        "    done\n"
        "    exit 91\n"
        "    ;;\n"
        "  *) echo '{}' ;;\n"
        "esac\n"
    )
    path.chmod(0o755)
    log.write_text("")


def _capture_receipt(**overrides: object) -> dict[str, object]:
    receipt: dict[str, object] = {
        "schema": "provider-capture@v3",
        "provider": "bharatstock",
        "status": "COMPLETE",
        "failed": 0,
        "remaining_pending": 0,
        "sessions": {
            "status": "COMPLETE",
            "remaining_pending": 0,
            "latest_session": "2026-10-23",
        },
        "adjusted": {
            "status": "COMPLETE",
            "range": {"start": "2026-10-01", "end": "2026-10-23"},
            "cohorts_incomplete": 0,
        },
    }
    receipt.update(overrides)
    return receipt


def _capture_env(
    tmp_path: Path,
    log: Path,
    *,
    receipt: dict[str, object] | None = None,
    capture_exit: int = 0,
) -> dict[str, str]:
    """Stub the capture preflight: log the call, write a receipt, exit typed."""
    source = tmp_path / "capture-source.json"
    source.write_text(json.dumps(_capture_receipt() if receipt is None else receipt))
    calls = tmp_path / "capture-calls.log"
    stub = tmp_path / "capture-stub"
    stub.write_text(
        "#!/usr/bin/env bash\n"
        'printf "%s\\n" "$*" >> "$CAPTURE_STUB_LOG"\n'
        'cp "$CAPTURE_STUB_SOURCE" "$CAPTURE_STUB_RECEIPT" 2>/dev/null || true\n'
        f"exit {capture_exit}\n"
    )
    stub.chmod(0o755)
    return {
        "SWING_SCAN_UNIVERSE": "nifty200",
        "SWING_CAPTURE_COMMAND": str(stub),
        "SWING_CAPTURE_SERVICE": "swing-data-capture-test.service",
        "SWING_CAPTURE_SERVICE_STATE_COMMAND": "printf 'inactive\\n'",
        "SWING_CAPTURE_LEASE_STATE_COMMAND": "printf 'FREE\\n'",
        "SWING_CAPTURE_PREFLIGHT_BUDGET": "0",
        "SWING_CAPTURE_POLL_SECONDS": "0",
        "SWING_SCAN_PROVIDER": "bharatstock",
        "CAPTURE_STUB_LOG": str(calls),
        "CAPTURE_STUB_SOURCE": str(source),
        "CAPTURE_STUB_RECEIPT": str(log / "capture-2026-10-23.json"),
    }


def _capture_calls(tmp_path: Path) -> list[str]:
    path = tmp_path / "capture-calls.log"
    return path.read_text().splitlines() if path.exists() else []


def _run_full(
    script: Path,
    root: Path,
    log: Path,
    doppler: Path,
    stub_log: Path,
    source: Path,
    *,
    capture: dict[str, str] | None = None,
    extra: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    ledger = root / "ledger"
    (ledger / "entries" / "2026").mkdir(parents=True, exist_ok=True)
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(root),
        "SWING_LOG_DIR": str(log),
        **(capture or _capture_env(root, log)),
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_ALLOW_OVERWRITE": "1",
        "SWING_REPO": str(script.parents[1]),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "DOPPLER_BIN": str(doppler),
        "STUB_LOG": str(stub_log),
        "STUB_SOURCE": str(source),
        "SWING_LEDGER_ROOT": str(ledger),
        "SWING_RCLONE_BIN": "/bin/true",
    }
    env.update(extra or {})
    env.setdefault("LEDGER_CALL_LOG", str(root / "ledger-calls.log"))
    return subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )


def test_runner_writes_research_default_disclosure(tmp_path: Path) -> None:
    script = Path(__file__).parents[1] / "scripts" / "daily_after_close_scan.sh"
    _schedule(tmp_path, closed=None)
    log = tmp_path / "log"
    log.mkdir()
    source = tmp_path / "scan-source.json"
    _page(source, ["AAA"])
    _page(log / "scan-2026-10-23.json", ["AAA"])
    doppler = tmp_path / "doppler"
    stub_log = tmp_path / "calls.log"
    _stub_doppler(doppler, stub_log, log / "scan-2026-10-23.json")

    result = _run_full(script, tmp_path, log, doppler, stub_log, source)

    assert result.returncode == 0
    disclosure = json.loads(
        (log / "research-default-2026-10-23.json").read_text(encoding="utf-8")
    )
    assert disclosure["default_research_profile"] == "GATE_RANK_NOVOL_PLUS_RETAIN"
    assert disclosure["default_research_profile_alias"] == "NOVOL25_RETAIN"
    assert disclosure["comparison_profile"] == "BASELINE_R4"
    assert disclosure["status"] == "NOT_COMPUTED"
    assert disclosure["reason"] == "missing_inputs"
    assert disclosure["legacy_pass_report_profile"] == "swing-growth-v3"  # noqa: S105
    assert disclosure["profiles"] is None
    assert disclosure["research_only"] is True
    assert disclosure["promotion"] == "owner_approved_research_default_2026_12_29"
    assert disclosure["historical_max_dd_25bps_pct"] == 26.07
    assert disclosure["historical_max_dd_25bps_excess_pp"] == 1.07
    assert disclosure["no_auto_execution"] is True
    assert disclosure["breadth_policy"] == "DISPLAY_ONLY_NO_EXPOSURE_CAP"
    report = (log / "report-2026-10-23.md").read_text(encoding="utf-8")
    assert "NOT_COMPUTED" in report
    assert "swing-growth-v3" in report
    assert "GATE_RANK_NOVOL_PLUS_RETAIN" in report
    assert "BASELINE_R4" in report
    assert "owner_approved_research_default_2026_12_29" in report
    assert "historical_max_dd_25bps_pct: 26.07" in report
    assert "26.07%" in report


def test_runner_computes_research_default_from_shadow_inputs(tmp_path: Path) -> None:
    script = Path(__file__).parents[1] / "scripts" / "daily_after_close_scan.sh"
    _schedule(tmp_path, closed=None)
    log = tmp_path / "log"
    log.mkdir()
    (tmp_path / "adjusted_daily").mkdir()
    _canonical_watchlist(tmp_path, "2026-10-23")
    source = tmp_path / "scan-source.json"
    _page(source, ["AAA"])
    _page(log / "scan-2026-10-23.json", ["AAA"])
    doppler = tmp_path / "doppler"
    stub_log = tmp_path / "calls.log"
    _stub_doppler(doppler, stub_log, log / "scan-2026-10-23.json")

    result = _run_full(script, tmp_path, log, doppler, stub_log, source)

    assert result.returncode == 0
    disclosure = json.loads(
        (log / "research-default-2026-10-23.json").read_text(encoding="utf-8")
    )
    assert disclosure["status"] == "COMPUTED"
    assert disclosure["reason"] is None
    assert disclosure["decision_session"] == "2026-10-23"
    assert isinstance(disclosure["entry_sha256"], str)
    assert len(disclosure["entry_sha256"]) == 64
    assert disclosure["legacy_pass_report_profile"] == "swing-growth-v3"  # noqa: S105
    assert disclosure["profiles"]["GATE_RANK_NOVOL_PLUS_RETAIN"]["symbols"] == [
        "AAA",
        "BBB",
        "CCC",
    ]
    assert disclosure["profiles"]["BASELINE_R4"]["symbols"] == ["AAA", "BBB", "CCC"]
    report = (log / "report-2026-10-23.md").read_text(encoding="utf-8")
    assert "Status: `COMPUTED`" in report
    assert "swing-growth-v3" in report
    assert "`GATE_RANK_NOVOL_PLUS_RETAIN` (`2026-10-23`): AAA, BBB, CCC" in report
    assert "`BASELINE_R4` (`2026-10-23`): AAA, BBB, CCC" in report


def test_runner_skips_analysis_without_candidates(tmp_path: Path) -> None:
    script = Path(__file__).parents[1] / "scripts" / "daily_after_close_scan.sh"
    _schedule(tmp_path, closed=None)
    log = tmp_path / "log"
    log.mkdir()
    source = tmp_path / "scan-source.json"
    _page(source, [])
    _page(log / "scan-2026-10-23.json", [])
    doppler = tmp_path / "doppler"
    stub_log = tmp_path / "calls.log"
    _stub_doppler(doppler, stub_log, log / "scan-2026-10-23.json")
    result = _run_full(script, tmp_path, log, doppler, stub_log, source)
    assert result.returncode == 0
    assert not (log / "analysis-2026-10-23.json").exists()
    assert not (log / "research-2026-10-23.json").exists()
    assert "analysis skipped" in (log / "scan-2026-10-23.err").read_text()


def test_runner_runs_analysis_and_research_for_candidates(tmp_path: Path) -> None:
    script = Path(__file__).parents[1] / "scripts" / "daily_after_close_scan.sh"
    _schedule(tmp_path, closed=None)
    log = tmp_path / "log"
    log.mkdir()
    source = tmp_path / "scan-source.json"
    _page(source, ["AAA", "BBB"])
    _page(log / "scan-2026-10-23.json", ["AAA", "BBB"])
    doppler = tmp_path / "doppler"
    stub_log = tmp_path / "calls.log"
    _stub_doppler(doppler, stub_log, log / "scan-2026-10-23.json")
    result = _run_full(script, tmp_path, log, doppler, stub_log, source)
    assert result.returncode == 0
    assert (log / "analysis-2026-10-23.json").exists()
    assert (log / "research-2026-10-23.json").exists()
    calls = stub_log.read_text().splitlines()
    assert any("scan" in call for call in calls)
    assert any("swing-analysis" in call for call in calls)
    research = next(call for call in calls if "research-run-current" in call)
    assert "--symbol AAA" in research
    assert "--symbol BBB" in research


def test_runner_scopes_doppler_explicitly(tmp_path: Path) -> None:
    """Credentials must be injected by an explicit project/config scope.

    The runner must not depend on a global Doppler configuration: an unscoped
    ``doppler run`` silently produces a credential-free scan, which the provider
    rejects per symbol and which then looks like a no-candidate market result.
    """
    script = Path(__file__).parents[1] / "scripts" / "daily_after_close_scan.sh"
    _schedule(tmp_path, closed=None)
    log = tmp_path / "log"
    log.mkdir()
    source = tmp_path / "scan-source.json"
    _page(source, [])
    doppler = tmp_path / "doppler"
    stub_log = tmp_path / "calls.log"
    _stub_doppler(doppler, stub_log, source)
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(tmp_path),
        "SWING_LOG_DIR": str(log),
        **_capture_env(tmp_path, log),
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_REPO": str(script.parents[1]),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "DOPPLER_BIN": str(doppler),
        "STUB_LOG": str(stub_log),
        "STUB_SOURCE": str(source),
        "SWING_DOPPLER_PROJECT": "test-project",
        "SWING_DOPPLER_CONFIG": "test-config",
        "SWING_LEDGER_ROOT": str(tmp_path / "ledger"),
        "SWING_RCLONE_BIN": "/bin/true",
    }
    (tmp_path / "ledger" / "entries" / "2026").mkdir(parents=True)
    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0
    calls = stub_log.read_text().splitlines()
    scan_call = next(call for call in calls if "scan" in call)
    assert "--project test-project --config test-config" in scan_call


def test_runner_fails_before_capture_when_doppler_is_unavailable(
    tmp_path: Path,
) -> None:
    """A missing credential helper is named, not reported as a market result."""
    script = Path(__file__).parents[1] / "scripts" / "daily_after_close_scan.sh"
    _schedule(tmp_path, closed=None)
    log = tmp_path / "log"
    log.mkdir()
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(tmp_path),
        "SWING_LOG_DIR": str(log),
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_REPO": str(script.parents[1]),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "DOPPLER_BIN": str(tmp_path / "absent-doppler"),
    }
    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode == 2
    assert "doppler_unavailable" in (log / "scan-2026-10-23.err").read_text()


def test_runner_writes_diary_pages_under_storage_root(tmp_path: Path) -> None:
    """The default diary directory must live inside the private evidence store."""
    script = Path(__file__).parents[1] / "scripts" / "daily_after_close_scan.sh"
    _schedule(tmp_path, closed=None)
    source = tmp_path / "scan-source.json"
    _page(source, [])
    doppler = tmp_path / "doppler"
    stub_log = tmp_path / "calls.log"
    _stub_doppler(doppler, stub_log, source)
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(tmp_path),
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_REPO": str(script.parents[1]),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "DOPPLER_BIN": str(doppler),
        "STUB_LOG": str(stub_log),
        "STUB_SOURCE": str(source),
        "SWING_LEDGER_ROOT": str(tmp_path / "ledger"),
        "SWING_RCLONE_BIN": "/bin/true",
        **_capture_env(tmp_path, tmp_path / "daily-scan"),
    }
    (tmp_path / "ledger" / "entries" / "2026").mkdir(parents=True)
    env.pop("SWING_LOG_DIR", None)
    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0
    assert (tmp_path / "daily-scan" / "scan-2026-10-23.json").exists()


def _ledger_stub_repo(tmp_path: Path) -> tuple[Path, Path]:
    """Build a stub repo whose ledger writer records its invocation."""
    repo = tmp_path / "repo"
    scripts = repo / "scripts"
    scripts.mkdir(parents=True)
    real_script = Path(__file__).parents[1] / "scripts" / "daily_after_close_scan.sh"
    (scripts / "daily_after_close_scan.sh").write_text(real_script.read_text())
    (scripts / "daily_after_close_scan.sh").chmod(0o755)
    shutil.copy2(
        real_script.with_name("research_default_freshness.py"),
        scripts / "research_default_freshness.py",
    )
    venv_bin = repo / ".venv" / "bin"
    venv_bin.mkdir(parents=True)
    (venv_bin / "python").symlink_to(sys.executable)
    stub = scripts / "write_scan_ledger_entry.py"
    stub.write_text(
        "#!/usr/bin/env python3\n"
        "import os, sys\n"
        "with open(os.environ['LEDGER_CALL_LOG'], 'a') as handle:\n"
        "    handle.write(' '.join(sys.argv[1:]) + '\\n')\n"
    )
    # The coverage stage runs last; stub it so these tests stay about wiring.
    coverage = scripts / "check_ledger_coverage.py"
    coverage.write_text("#!/usr/bin/env python3\nraise SystemExit(0)\n")
    return repo, stub


def test_runner_writes_ledger_entry_for_real_pass(tmp_path: Path) -> None:
    """A real pass must reach the ledger, not just the diary directory."""
    repo, _ = _ledger_stub_repo(tmp_path)
    script = repo / "scripts" / "daily_after_close_scan.sh"
    _schedule(tmp_path, closed=None)
    log = tmp_path / "log"
    log.mkdir()
    source = tmp_path / "scan-source.json"
    _page(source, ["AAA"])
    doppler = tmp_path / "doppler"
    stub_log = tmp_path / "calls.log"
    _stub_doppler(doppler, stub_log, source)
    ledger_calls = tmp_path / "ledger.log"
    ledger_root = tmp_path / "ledger"
    (ledger_root / "entries" / "2026").mkdir(parents=True)
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(tmp_path),
        "SWING_LOG_DIR": str(log),
        **_capture_env(tmp_path, log),
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_ALLOW_OVERWRITE": "1",
        "SWING_REPO": str(repo),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "DOPPLER_BIN": str(doppler),
        "STUB_LOG": str(stub_log),
        "STUB_SOURCE": str(source),
        "SWING_LEDGER_ROOT": str(ledger_root),
        # No real rclone on CI, and the sync stage is fatal by design.
        "SWING_RCLONE_BIN": "/bin/true",
        "LEDGER_CALL_LOG": str(ledger_calls),
    }
    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0
    calls = ledger_calls.read_text().splitlines()
    assert len(calls) == 1
    assert "--ledger-root" in calls[0]
    assert "--status unconfirmed" in calls[0]
    assert "--analysis-json" in calls[0]
    assert "--research-json" in calls[0]


def test_runner_fails_closed_without_environment_preflight(tmp_path: Path) -> None:
    """A missing preflight must stop the pass, not be silently skipped."""
    repo, _ = _ledger_stub_repo(tmp_path)
    script = repo / "scripts" / "daily_after_close_scan.sh"
    _schedule(tmp_path, closed=None)
    log = tmp_path / "log"
    log.mkdir()
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(tmp_path),
        "SWING_LOG_DIR": str(log),
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_REPO": str(repo),
        "SWING_ENSURE_ENVIRONMENT": "1",
    }

    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )

    assert result.returncode == 3
    err = (log / "scan-2026-10-23.err").read_text()
    assert "environment_unavailable" in err


def test_runner_fails_without_configured_ledger_root(tmp_path: Path) -> None:
    """A scheduled pass without a ledger root has not met the delivery gate."""
    script = Path(__file__).parents[1] / "scripts" / "daily_after_close_scan.sh"
    _schedule(tmp_path, closed=None)
    log = tmp_path / "log"
    log.mkdir()
    source = tmp_path / "scan-source.json"
    _page(source, ["AAA"])
    doppler = tmp_path / "doppler"
    stub_log = tmp_path / "calls.log"
    _stub_doppler(doppler, stub_log, source)
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(tmp_path),
        "SWING_LOG_DIR": str(log),
        **_capture_env(tmp_path, log),
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_ALLOW_OVERWRITE": "1",
        "SWING_REPO": str(Path(__file__).parents[1]),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "DOPPLER_BIN": str(doppler),
        "STUB_LOG": str(stub_log),
        "STUB_SOURCE": str(source),
    }
    env.pop("SWING_LEDGER_ROOT", None)
    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode == 1
    err = (log / "scan-2026-10-23.err").read_text()
    assert "ledger failed: SWING_LEDGER_ROOT is not set" in err


def test_runner_syncs_ledger_off_device_after_write(tmp_path: Path) -> None:
    """A pass must push its entry to the remote, not wait for the hourly timer."""
    repo, _ = _ledger_stub_repo(tmp_path)
    script = repo / "scripts" / "daily_after_close_scan.sh"
    _schedule(tmp_path, closed=None)
    log = tmp_path / "log"
    log.mkdir()
    source = tmp_path / "scan-source.json"
    _page(source, ["AAA"])
    doppler = tmp_path / "doppler"
    stub_log = tmp_path / "calls.log"
    _stub_doppler(doppler, stub_log, source)
    rclone = tmp_path / "rclone"
    rclone_log = tmp_path / "rclone.log"
    rclone.write_text('#!/usr/bin/env bash\nprintf "%s\\n" "$*" >> "$RCLONE_LOG"\n')
    rclone.chmod(0o755)
    ledger_root = tmp_path / "ledger"
    (ledger_root / "entries" / "2026").mkdir(parents=True)
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(tmp_path),
        "SWING_LOG_DIR": str(log),
        **_capture_env(tmp_path, log),
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_ALLOW_OVERWRITE": "1",
        "SWING_REPO": str(repo),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "DOPPLER_BIN": str(doppler),
        "STUB_LOG": str(stub_log),
        "STUB_SOURCE": str(source),
        "SWING_LEDGER_ROOT": str(ledger_root),
        "LEDGER_CALL_LOG": str(tmp_path / "ledger.log"),
        "SWING_RCLONE_BIN": str(rclone),
        "SWING_SYNC_LOG_DIR": str(tmp_path),
        "RCLONE_LOG": str(rclone_log),
    }
    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0
    calls = rclone_log.read_text().splitlines()
    assert len(calls) == 1
    assert "copy" in calls[0]
    assert str(ledger_root) in calls[0]
    assert "gdrive:SwingResearchLedger" in calls[0]
    assert "--update" in calls[0]


def test_runner_resolves_rclone_from_path(tmp_path: Path) -> None:
    """A configured rclone outside /usr/bin must still deliver the ledger."""
    repo, _ = _ledger_stub_repo(tmp_path)
    script = repo / "scripts" / "daily_after_close_scan.sh"
    _schedule(tmp_path, closed=None)
    log = tmp_path / "log"
    log.mkdir()
    source = tmp_path / "scan-source.json"
    _page(source, ["AAA"])
    doppler = tmp_path / "doppler"
    stub_log = tmp_path / "calls.log"
    _stub_doppler(doppler, stub_log, source)
    bin_dir = tmp_path / "path-bin"
    bin_dir.mkdir()
    rclone = bin_dir / "rclone"
    rclone_log = tmp_path / "rclone.log"
    rclone.write_text('#!/usr/bin/env bash\nprintf "%s\\n" "$*" >> "$RCLONE_LOG"\n')
    rclone.chmod(0o755)
    ledger_root = tmp_path / "ledger"
    (ledger_root / "entries" / "2026").mkdir(parents=True)
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(tmp_path),
        "SWING_LOG_DIR": str(log),
        **_capture_env(tmp_path, log),
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_ALLOW_OVERWRITE": "1",
        "SWING_REPO": str(repo),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "DOPPLER_BIN": str(doppler),
        "STUB_LOG": str(stub_log),
        "STUB_SOURCE": str(source),
        "SWING_LEDGER_ROOT": str(ledger_root),
        "LEDGER_CALL_LOG": str(tmp_path / "ledger.log"),
        "SWING_SYNC_LOG_DIR": str(tmp_path),
        "RCLONE_LOG": str(rclone_log),
        "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}",
    }
    env.pop("SWING_RCLONE_BIN", None)

    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )

    assert result.returncode == 0, result.stderr
    calls = rclone_log.read_text().splitlines()
    assert len(calls) == 1
    assert "copy" in calls[0]
    assert str(ledger_root) in calls[0]
    assert "gdrive:SwingResearchLedger" in calls[0]


@pytest.mark.parametrize("rclone_kind", ["missing", "directory"])
def test_runner_fails_when_rclone_is_not_a_file(
    tmp_path: Path, rclone_kind: str
) -> None:
    """A missing or non-file sync path must fail, not silently skip delivery."""
    repo, _ = _ledger_stub_repo(tmp_path)
    script = repo / "scripts" / "daily_after_close_scan.sh"
    _schedule(tmp_path, closed=None)
    log = tmp_path / "log"
    log.mkdir()
    source = tmp_path / "scan-source.json"
    _page(source, ["AAA"])
    doppler = tmp_path / "doppler"
    stub_log = tmp_path / "calls.log"
    _stub_doppler(doppler, stub_log, source)
    ledger_root = tmp_path / "ledger"
    (ledger_root / "entries" / "2026").mkdir(parents=True)
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(tmp_path),
        "SWING_LOG_DIR": str(log),
        **_capture_env(tmp_path, log),
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_ALLOW_OVERWRITE": "1",
        "SWING_REPO": str(repo),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "DOPPLER_BIN": str(doppler),
        "STUB_LOG": str(stub_log),
        "STUB_SOURCE": str(source),
        "SWING_LEDGER_ROOT": str(ledger_root),
        "LEDGER_CALL_LOG": str(tmp_path / "ledger.log"),
        "SWING_RCLONE_BIN": str(
            tmp_path / "missing-rclone" if rclone_kind == "missing" else tmp_path
        ),
        "SWING_SYNC_LOG_DIR": str(tmp_path),
    }

    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )

    assert result.returncode == 1
    err = (log / "scan-2026-10-23.err").read_text()
    assert "ledger sync failed: rclone not executable" in err


def test_runner_fails_when_ledger_write_fails(tmp_path: Path) -> None:
    """A pass that cannot record itself must not report success."""
    repo, stub = _ledger_stub_repo(tmp_path)
    stub.write_text(
        "import sys\nprint('ledger_entry_failed: no space', file=sys.stderr)\nsys.exit(2)\n"
    )
    script = repo / "scripts" / "daily_after_close_scan.sh"
    _schedule(tmp_path, closed=None)
    log = tmp_path / "log"
    log.mkdir()
    source = tmp_path / "scan-source.json"
    _page(source, ["AAA"])
    doppler = tmp_path / "doppler"
    stub_log = tmp_path / "calls.log"
    _stub_doppler(doppler, stub_log, source)
    ledger_root = tmp_path / "ledger"
    (ledger_root / "entries" / "2026").mkdir(parents=True)
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(tmp_path),
        "SWING_LOG_DIR": str(log),
        **_capture_env(tmp_path, log),
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_ALLOW_OVERWRITE": "1",
        "SWING_REPO": str(repo),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "DOPPLER_BIN": str(doppler),
        "STUB_LOG": str(stub_log),
        "STUB_SOURCE": str(source),
        "SWING_LEDGER_ROOT": str(ledger_root),
        "SWING_RCLONE_BIN": "/bin/true",
        "LEDGER_CALL_LOG": str(tmp_path / "ledger.log"),
    }
    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode == 2
    assert "ledger_exit=2" in (log / "scan-2026-10-23.err").read_text()


def test_runner_fails_when_off_device_sync_fails(tmp_path: Path) -> None:
    """A ledger that never left the device is still single copy."""
    repo, _ = _ledger_stub_repo(tmp_path)
    script = repo / "scripts" / "daily_after_close_scan.sh"
    _schedule(tmp_path, closed=None)
    log = tmp_path / "log"
    log.mkdir()
    source = tmp_path / "scan-source.json"
    _page(source, ["AAA"])
    doppler = tmp_path / "doppler"
    stub_log = tmp_path / "calls.log"
    _stub_doppler(doppler, stub_log, source)
    rclone = tmp_path / "rclone-fail"
    rclone.write_text("#!/usr/bin/env bash\nexit 7\n")
    rclone.chmod(0o755)
    ledger_root = tmp_path / "ledger"
    (ledger_root / "entries" / "2026").mkdir(parents=True)
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(tmp_path),
        "SWING_LOG_DIR": str(log),
        **_capture_env(tmp_path, log),
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_ALLOW_OVERWRITE": "1",
        "SWING_REPO": str(repo),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "DOPPLER_BIN": str(doppler),
        "STUB_LOG": str(stub_log),
        "STUB_SOURCE": str(source),
        "SWING_LEDGER_ROOT": str(ledger_root),
        "SWING_RCLONE_BIN": str(rclone),
        "SWING_SYNC_LOG_DIR": str(tmp_path),
        "LEDGER_CALL_LOG": str(tmp_path / "ledger.log"),
    }
    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode == 7
    assert "ledger_sync_exit=7" in (log / "scan-2026-10-23.err").read_text()


def test_runner_writes_breadth_trend_artifact(tmp_path: Path) -> None:
    """The scheduled runner writes parseable output without accepting raw pages."""
    script = Path(__file__).parents[1] / "scripts" / "daily_after_close_scan.sh"
    log = tmp_path / "log"
    log.mkdir()
    source = tmp_path / "scan-source.json"
    _page(source, ["AAA"])
    doppler = tmp_path / "doppler"
    stub_log = tmp_path / "calls.log"
    _stub_doppler(doppler, stub_log, source)
    ledger = tmp_path / "ledger"
    (ledger / "entries" / "2026").mkdir(parents=True)
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(tmp_path),
        "SWING_LOG_DIR": str(log),
        **_capture_env(tmp_path, log),
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_ALLOW_OVERWRITE": "1",
        "SWING_REPO": str(script.parents[1]),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "DOPPLER_BIN": str(doppler),
        "STUB_LOG": str(stub_log),
        "STUB_SOURCE": str(source),
        "SWING_LEDGER_ROOT": str(ledger),
        "SWING_RCLONE_BIN": "/bin/true",
    }
    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0
    report = json.loads((log / "breadth-2026-10-23.json").read_text())
    assert report["schema"] == "market-breadth-trend@v1"
    assert report["sessions_observed"] == 0


def test_scan_failure_discards_the_page(tmp_path: Path) -> None:
    """A failed scan must not leave a page a later reader could trust."""
    script = Path(__file__).parents[1] / "scripts" / "daily_after_close_scan.sh"
    _schedule(tmp_path, closed=None)
    log = tmp_path / "log"
    log.mkdir()
    doppler = tmp_path / "doppler-fail"
    doppler.write_text(
        "#!/usr/bin/env bash\n"
        'case "$*" in\n'
        '  *" scan "*) echo "{"partial":" ; exit 1 ;;\n'
        "  *) echo '{}' ;;\n"
        "esac\n"
    )
    doppler.chmod(0o755)
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(tmp_path),
        "SWING_LOG_DIR": str(log),
        **_capture_env(tmp_path, log),
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_REPO": str(script.parents[1]),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "DOPPLER_BIN": str(doppler),
        "SWING_LEDGER_ROOT": str(tmp_path / "ledger"),
        "SWING_RCLONE_BIN": "/bin/true",
    }

    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )

    assert result.returncode == 1
    assert not (log / "scan-2026-10-23.json").exists()
    err = (log / "scan-2026-10-23.err").read_text()
    assert "exit_code=1" in err


def test_coverage_gap_fails_the_pass(tmp_path: Path) -> None:
    """A pass with no ledger entry for this session is not delivered."""
    repo, _ = _ledger_stub_repo(tmp_path)
    (repo / "scripts" / "check_ledger_coverage.py").write_text(
        "#!/usr/bin/env python3\nraise SystemExit(1)\n"
    )
    script = repo / "scripts" / "daily_after_close_scan.sh"
    _schedule(tmp_path, closed=None)
    log = tmp_path / "log"
    log.mkdir()
    source = tmp_path / "scan-source.json"
    _page(source, ["AAA"])
    doppler = tmp_path / "doppler"
    stub_log = tmp_path / "calls.log"
    _stub_doppler(doppler, stub_log, source)
    ledger = tmp_path / "ledger"
    (ledger / "entries" / "2026").mkdir(parents=True)
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(tmp_path),
        "SWING_LOG_DIR": str(log),
        **_capture_env(tmp_path, log),
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_ALLOW_OVERWRITE": "1",
        "SWING_REPO": str(repo),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "DOPPLER_BIN": str(doppler),
        "STUB_LOG": str(stub_log),
        "STUB_SOURCE": str(source),
        "SWING_LEDGER_ROOT": str(ledger),
        "SWING_RCLONE_BIN": "/bin/true",
        "LEDGER_CALL_LOG": str(tmp_path / "ledger.log"),
    }

    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )

    assert result.returncode == 1
    err = (log / "scan-2026-10-23.err").read_text()
    assert "coverage_exit=1" in err
    assert "coverage gap for 2026-10-23" in err


def test_coverage_check_targets_the_current_page_handle(tmp_path: Path) -> None:
    """The gate must check this page, not a date window that may exclude it."""
    repo, _ = _ledger_stub_repo(tmp_path)
    coverage_log = tmp_path / "coverage.log"
    (repo / "scripts" / "check_ledger_coverage.py").write_text(
        "#!/usr/bin/env python3\n"
        "import os, sys\n"
        "with open(os.environ['COVERAGE_LOG'], 'w') as handle:\n"
        "    handle.write(' '.join(sys.argv[1:]))\n"
    )
    script = repo / "scripts" / "daily_after_close_scan.sh"
    _schedule(tmp_path, closed=None)
    log = tmp_path / "log"
    log.mkdir()
    source = tmp_path / "scan-source.json"
    _page(source, ["AAA"])
    doppler = tmp_path / "doppler"
    stub_log = tmp_path / "calls.log"
    _stub_doppler(doppler, stub_log, source)
    ledger = tmp_path / "ledger"
    (ledger / "entries" / "2026").mkdir(parents=True)
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(tmp_path),
        "SWING_LOG_DIR": str(log),
        **_capture_env(tmp_path, log),
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_ALLOW_OVERWRITE": "1",
        "SWING_REPO": str(repo),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "DOPPLER_BIN": str(doppler),
        "STUB_LOG": str(stub_log),
        "STUB_SOURCE": str(source),
        "SWING_LEDGER_ROOT": str(ledger),
        "SWING_RCLONE_BIN": "/bin/true",
        "LEDGER_CALL_LOG": str(tmp_path / "ledger.log"),
        "COVERAGE_LOG": str(coverage_log),
    }

    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )

    assert result.returncode == 0, result.stderr
    args = coverage_log.read_text()
    assert f"--handle {'0' * 64}" in args
    assert "--since" not in args


def test_scan_timeout_discards_the_page_and_reports_124(tmp_path: Path) -> None:
    """A stalled provider call must fail fast, not eat the whole pass."""
    script = Path(__file__).parents[1] / "scripts" / "daily_after_close_scan.sh"
    _schedule(tmp_path, closed=None)
    log = tmp_path / "log"
    log.mkdir()
    doppler = tmp_path / "doppler-slow"
    doppler.write_text("#!/usr/bin/env bash\nsleep 30\n")
    doppler.chmod(0o755)
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(tmp_path),
        "SWING_LOG_DIR": str(log),
        **_capture_env(tmp_path, log),
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_REPO": str(script.parents[1]),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "DOPPLER_BIN": str(doppler),
        "SWING_LEDGER_ROOT": str(tmp_path / "ledger"),
        "SWING_RCLONE_BIN": "/bin/true",
        "SWING_SCAN_TIMEOUT": "1",
    }

    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False, timeout=60
    )

    assert result.returncode == 124
    assert not (log / "scan-2026-10-23.json").exists()
    err = (log / "scan-2026-10-23.err").read_text()
    assert "exit_code=124" in err
    assert "scan exceeded 1s; page discarded" in err


def test_runner_reuses_complete_capture_receipt(tmp_path: Path) -> None:
    script = Path(__file__).parents[1] / "scripts" / "daily_after_close_scan.sh"
    _schedule(tmp_path, closed=None)
    log = tmp_path / "log"
    log.mkdir()
    source = tmp_path / "scan-source.json"
    _page(source, [])
    _page(log / "scan-2026-10-23.json", [])
    doppler = tmp_path / "doppler"
    stub_log = tmp_path / "calls.log"
    _stub_doppler(doppler, stub_log, log / "scan-2026-10-23.json")
    (log / "capture-2026-10-23.json").write_text(json.dumps(_capture_receipt()))

    result = _run_full(script, tmp_path, log, doppler, stub_log, source)

    assert result.returncode == 0
    # A complete receipt skips the preflight capture entirely.
    assert _capture_calls(tmp_path) == []
    scan_call = next(
        call for call in stub_log.read_text().splitlines() if " scan " in call
    )
    assert "--reuse-captured-terminal" in scan_call


def _preflight_fixture(
    tmp_path: Path, *, candidates: list[str] | None = None
) -> tuple[Path, Path, Path, Path, Path, Path]:
    script = Path(__file__).parents[1] / "scripts" / "daily_after_close_scan.sh"
    _schedule(tmp_path, closed=None)
    log = tmp_path / "log"
    log.mkdir(exist_ok=True)
    log.chmod(0o700)
    source = tmp_path / "scan-source.json"
    _page(source, [] if candidates is None else candidates)
    doppler = tmp_path / "doppler"
    stub_log = tmp_path / "calls.log"
    _stub_doppler(doppler, stub_log, source)
    return script, log, source, doppler, stub_log, tmp_path


def test_runner_runs_capture_before_scan_when_receipt_missing(
    tmp_path: Path,
) -> None:
    script, log, source, doppler, stub_log, root = _preflight_fixture(tmp_path)

    result = _run_full(script, root, log, doppler, stub_log, source)

    assert result.returncode == 0
    assert len(_capture_calls(root)) == 1
    scan_call = next(
        call for call in stub_log.read_text().splitlines() if " scan " in call
    )
    assert "--reuse-captured-terminal" in scan_call
    assert "CAPTURE_INCOMPLETE" not in (log / "scan-2026-10-23.err").read_text()


def test_runner_records_capture_incomplete_and_does_not_reuse(tmp_path: Path) -> None:
    script, log, source, doppler, stub_log, root = _preflight_fixture(tmp_path)
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(root),
        "SWING_LOG_DIR": str(log),
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_ALLOW_OVERWRITE": "1",
        "SWING_REPO": str(script.parents[1]),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "DOPPLER_BIN": str(doppler),
        "STUB_LOG": str(stub_log),
        "STUB_SOURCE": str(source),
        "SWING_LEDGER_ROOT": str(root / "ledger"),
        "SWING_RCLONE_BIN": "/bin/true",
        **_capture_env(
            root,
            log,
            receipt=_capture_receipt(
                status="INCOMPLETE",
                failed=1,
                remaining_pending=1,
                sessions={"status": "INCOMPLETE", "remaining_pending": 1},
            ),
            capture_exit=1,
        ),
    }
    (root / "ledger" / "entries" / "2026").mkdir(parents=True, exist_ok=True)

    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )

    assert result.returncode == 75
    assert len(_capture_calls(root)) == 1
    assert "scan " not in stub_log.read_text()
    assert not (log / "scan-2026-10-23.json").exists()
    assert "CAPTURE_INCOMPLETE" in (log / "scan-2026-10-23.err").read_text()


def test_runner_waits_for_an_active_head_start_without_duplicating_it(
    tmp_path: Path,
) -> None:
    script, log, source, doppler, stub_log, root = _preflight_fixture(tmp_path)
    status = root / "capture-status"
    status.write_text(
        "#!/usr/bin/env bash\n"
        'count=0; [ -f "$STATUS_COUNT" ] && count=$(cat "$STATUS_COUNT")\n'
        'count=$((count + 1)); echo "$count" > "$STATUS_COUNT"\n'
        'if [ "$count" -lt 3 ]; then echo activating; exit 0; fi\n'
        'cp "$CAPTURE_STUB_SOURCE" "$CAPTURE_STUB_RECEIPT"\n'
        "echo inactive\n"
    )
    status.chmod(0o755)
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(root),
        "SWING_LOG_DIR": str(log),
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_ALLOW_OVERWRITE": "1",
        "SWING_REPO": str(script.parents[1]),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "DOPPLER_BIN": str(doppler),
        "STUB_LOG": str(stub_log),
        "STUB_SOURCE": str(source),
        "SWING_LEDGER_ROOT": str(root / "ledger"),
        "SWING_RCLONE_BIN": "/bin/true",
        **(
            _capture_env(root, log)
            | {
                "SWING_CAPTURE_SERVICE_STATE_COMMAND": str(status),
                "SWING_CAPTURE_PREFLIGHT_BUDGET": "30",
                "SWING_CAPTURE_POLL_SECONDS": "0",
                "STATUS_COUNT": str(root / "status.count"),
            }
        ),
    }
    (root / "ledger" / "entries" / "2026").mkdir(parents=True, exist_ok=True)

    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )

    assert result.returncode == 0
    # The runner waited instead of launching a duplicate capture.
    assert _capture_calls(root) == []
    assert int((root / "status.count").read_text().strip()) >= 3
    preflight = (log / "capture-preflight-2026-10-23.log").read_text()
    assert "waiting for swing-data-capture-test.service" in preflight
    assert "receipt complete; scan reuses it" in preflight
    scan_call = next(
        call for call in stub_log.read_text().splitlines() if " scan " in call
    )
    assert "--reuse-captured-terminal" in scan_call


def test_runner_never_duplicates_a_head_start_that_outlasts_the_wait(
    tmp_path: Path,
) -> None:
    script, log, source, doppler, stub_log, root = _preflight_fixture(tmp_path)
    active = root / "capture-active"
    active.write_text("#!/usr/bin/env bash\necho deactivating\n")
    active.chmod(0o755)
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(root),
        "SWING_LOG_DIR": str(log),
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_ALLOW_OVERWRITE": "1",
        "SWING_REPO": str(script.parents[1]),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "DOPPLER_BIN": str(doppler),
        "STUB_LOG": str(stub_log),
        "STUB_SOURCE": str(source),
        "SWING_LEDGER_ROOT": str(root / "ledger"),
        "SWING_RCLONE_BIN": "/bin/true",
        **(
            _capture_env(root, log)
            | {
                "SWING_CAPTURE_SERVICE_STATE_COMMAND": str(active),
                "SWING_CAPTURE_PREFLIGHT_BUDGET": "0",
                "SWING_CAPTURE_POLL_SECONDS": "0",
            }
        ),
    }
    (root / "ledger" / "entries" / "2026").mkdir(parents=True, exist_ok=True)

    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )

    # Capture and research must not run concurrently: no scan is started.
    assert result.returncode == 75
    assert _capture_calls(root) == []
    preflight = (log / "capture-preflight-2026-10-23.log").read_text()
    assert "still busy" in preflight
    assert "scan " not in stub_log.read_text()
    assert not (log / "scan-2026-10-23.json").exists()
    err = (log / "scan-2026-10-23.err").read_text()
    assert "CAPTURE_INCOMPLETE" in err
    assert "scan_not_started=unit" in err


def test_preflight_budget_fits_the_scan_service_timeout() -> None:
    """Wait + preflight capture + scan must stay inside the service deadline."""
    root = Path(__file__).parents[1]
    script = (root / "scripts" / "daily_after_close_scan.sh").read_text()
    unit = (root / "scripts" / "systemd" / "swing-daily-scan.service").read_text()

    def default(name: str) -> int:
        match = re.search(rf"\$\{{{name}:-([0-9]+)\}}", script)
        assert match is not None, name
        return int(match.group(1))

    preflight = default("SWING_CAPTURE_PREFLIGHT_BUDGET")
    capture = default("SWING_CAPTURE_TIMEOUT")
    scan_match = re.search(r"nifty500 \] \|\| SCAN_TIMEOUT_DEFAULT=(\d+)", script)
    assert scan_match is not None
    scan = int(scan_match.group(1))
    kill_after = default("SWING_CAPTURE_KILL_AFTER")
    service = re.search(r"^TimeoutStartSec=([0-9]+)$", unit, re.M)
    assert service is not None
    # The larger universe has a separate scan budget.
    assert (preflight, capture, scan, kill_after) == (2700, 1200, 7200, 30)
    assert capture <= preflight
    # Worst case: the full preflight deadline, the timeout kill-after grace,
    # the scan, and the post-scan analysis/research/ledger stages.
    post_scan_reserve = 600
    assert preflight + kill_after + scan + post_scan_reserve <= int(service.group(1))
    assert int(service.group(1)) == 11400


def test_timed_out_preflight_does_not_leave_a_child_process(
    tmp_path: Path,
) -> None:
    script, log, source, doppler, stub_log, root = _preflight_fixture(tmp_path)
    orphan = root / "orphan.pid"
    stub = root / "capture-orphan"
    stub.write_text(
        '#!/usr/bin/env bash\nsleep 60 &\necho $! > "$ORPHAN_PID"\nsleep 60\n'
    )
    stub.chmod(0o755)
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(root),
        "SWING_LOG_DIR": str(log),
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_ALLOW_OVERWRITE": "1",
        "SWING_REPO": str(script.parents[1]),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "DOPPLER_BIN": str(doppler),
        "STUB_LOG": str(stub_log),
        "STUB_SOURCE": str(source),
        "SWING_LEDGER_ROOT": str(root / "ledger"),
        "SWING_RCLONE_BIN": "/bin/true",
        "SWING_CAPTURE_COMMAND": str(stub),
        "SWING_CAPTURE_SERVICE_STATE_COMMAND": "printf 'inactive\\n'",
        "SWING_CAPTURE_LEASE_STATE_COMMAND": "printf 'FREE\\n'",
        "SWING_CAPTURE_PREFLIGHT_BUDGET": "0",
        "SWING_CAPTURE_POLL_SECONDS": "0",
        "SWING_SCAN_UNIVERSE": "nifty200",
        "SWING_SCAN_PROVIDER": "bharatstock",
        "SWING_CAPTURE_TIMEOUT": "1",
        "SWING_CAPTURE_KILL_AFTER": "1",
        "ORPHAN_PID": str(orphan),
    }
    (root / "ledger" / "entries" / "2026").mkdir(parents=True, exist_ok=True)

    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )

    assert result.returncode == 75
    pid = int(orphan.read_text().strip())
    for _ in range(50):
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            break
        time.sleep(0.1)
    else:
        pytest.fail("a timed-out preflight left its child process running")
    assert "scan " not in stub_log.read_text()
    assert "CAPTURE_INCOMPLETE" in (log / "scan-2026-10-23.err").read_text()


def test_preflight_waits_for_a_manual_storage_lease(tmp_path: Path) -> None:
    """A manual capture holds the root lease, not a unit; do not collide."""
    script, log, source, doppler, stub_log, root = _preflight_fixture(tmp_path)
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(root),
        "SWING_LOG_DIR": str(log),
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_ALLOW_OVERWRITE": "1",
        "SWING_REPO": str(script.parents[1]),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "DOPPLER_BIN": str(doppler),
        "STUB_LOG": str(stub_log),
        "STUB_SOURCE": str(source),
        "SWING_LEDGER_ROOT": str(root / "ledger"),
        "SWING_RCLONE_BIN": "/bin/true",
        **_capture_env(root, log),
    }
    # Exercise the real storage-lease probe, not the test override.
    env.pop("SWING_CAPTURE_LEASE_STATE_COMMAND")
    (root / "ledger" / "entries" / "2026").mkdir(parents=True, exist_ok=True)

    held = StorageRootLease.try_acquire(root)
    assert held.outcome is LeaseOutcome.ACQUIRED and held.lease is not None
    try:
        blocked = subprocess.run(  # noqa: S603 - trusted repository test script
            [str(script)], env=env, capture_output=True, text=True, check=False
        )
    finally:
        held.lease.close()

    assert blocked.returncode == 75
    assert _capture_calls(root) == []
    assert "scan " not in stub_log.read_text()
    err = (log / "scan-2026-10-23.err").read_text()
    assert "CAPTURE_INCOMPLETE" in err
    assert "scan_not_started=lease" in err
    assert (
        "storage-root lease busy"
        in (log / "capture-preflight-2026-10-23.log").read_text()
    )

    # Once the manual holder releases the lease the preflight runs and scans.
    released = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )

    assert released.returncode == 0
    assert len(_capture_calls(root)) == 1
    scan_call = next(
        call for call in stub_log.read_text().splitlines() if " scan " in call
    )
    assert "--reuse-captured-terminal" in scan_call


def test_complete_receipt_still_waits_for_a_manual_lease(tmp_path: Path) -> None:
    """An older complete receipt must not let the scan run beside a capture."""
    script, log, source, doppler, stub_log, root = _preflight_fixture(tmp_path)
    (log / "capture-2026-10-23.json").write_text(json.dumps(_capture_receipt()))
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(root),
        "SWING_LOG_DIR": str(log),
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_ALLOW_OVERWRITE": "1",
        "SWING_REPO": str(script.parents[1]),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "DOPPLER_BIN": str(doppler),
        "STUB_LOG": str(stub_log),
        "STUB_SOURCE": str(source),
        "SWING_LEDGER_ROOT": str(root / "ledger"),
        "SWING_RCLONE_BIN": "/bin/true",
        **_capture_env(root, log),
    }
    env.pop("SWING_CAPTURE_LEASE_STATE_COMMAND")
    (root / "ledger" / "entries" / "2026").mkdir(parents=True, exist_ok=True)

    held = StorageRootLease.try_acquire(root)
    assert held.outcome is LeaseOutcome.ACQUIRED and held.lease is not None
    try:
        blocked = subprocess.run(  # noqa: S603 - trusted repository test script
            [str(script)], env=env, capture_output=True, text=True, check=False
        )
    finally:
        held.lease.close()

    assert blocked.returncode == 75
    assert "scan " not in stub_log.read_text()
    assert _capture_calls(root) == []
    err = (log / "scan-2026-10-23.err").read_text()
    assert "CAPTURE_INCOMPLETE" in err
    assert "scan_not_started=lease" in err

    released = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )

    assert released.returncode == 0
    assert _capture_calls(root) == []
    scan_call = next(
        call for call in stub_log.read_text().splitlines() if " scan " in call
    )
    assert "--reuse-captured-terminal" in scan_call


def test_unknown_lease_state_fails_closed_without_starting_the_scan(
    tmp_path: Path,
) -> None:
    script, log, source, doppler, stub_log, root = _preflight_fixture(tmp_path)
    env = (
        os.environ
        | {
            "SWING_STORAGE_ROOT": str(root),
            "SWING_LOG_DIR": str(log),
            "SWING_DATE_OVERRIDE": "2026-10-23",
            "SWING_ALLOW_OVERWRITE": "1",
            "SWING_REPO": str(script.parents[1]),
            "SWING_ENSURE_ENVIRONMENT": "0",
            "DOPPLER_BIN": str(doppler),
            "STUB_LOG": str(stub_log),
            "STUB_SOURCE": str(source),
            "SWING_LEDGER_ROOT": str(root / "ledger"),
            "SWING_RCLONE_BIN": "/bin/true",
            **_capture_env(root, log),
        }
        | {
            "SWING_CAPTURE_LEASE_STATE_COMMAND": "printf 'UNKNOWN\\n'",
            "SWING_CAPTURE_PREFLIGHT_BUDGET": "0",
        }
    )
    (root / "ledger" / "entries" / "2026").mkdir(parents=True, exist_ok=True)

    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )

    assert result.returncode == 75
    assert _capture_calls(root) == []
    assert "scan " not in stub_log.read_text()
    err = (log / "scan-2026-10-23.err").read_text()
    assert "CAPTURE_INCOMPLETE" in err
    assert "scan_not_started=lease" in err


def test_unknown_lease_state_retries_until_it_clears(tmp_path: Path) -> None:
    script, log, source, doppler, stub_log, root = _preflight_fixture(tmp_path)
    probe = root / "lease-probe"
    probe.write_text(
        "#!/usr/bin/env bash\n"
        'count=0; [ -f "$LEASE_COUNT" ] && count=$(cat "$LEASE_COUNT")\n'
        'count=$((count + 1)); echo "$count" > "$LEASE_COUNT"\n'
        'if [ "$count" -lt 2 ]; then echo UNKNOWN; else echo FREE; fi\n'
    )
    probe.chmod(0o755)
    env = (
        os.environ
        | {
            "SWING_STORAGE_ROOT": str(root),
            "SWING_LOG_DIR": str(log),
            "SWING_DATE_OVERRIDE": "2026-10-23",
            "SWING_ALLOW_OVERWRITE": "1",
            "SWING_REPO": str(script.parents[1]),
            "SWING_ENSURE_ENVIRONMENT": "0",
            "DOPPLER_BIN": str(doppler),
            "STUB_LOG": str(stub_log),
            "STUB_SOURCE": str(source),
            "SWING_LEDGER_ROOT": str(root / "ledger"),
            "SWING_RCLONE_BIN": "/bin/true",
            **_capture_env(root, log),
        }
        | {
            "SWING_CAPTURE_LEASE_STATE_COMMAND": str(probe),
            "SWING_CAPTURE_PREFLIGHT_BUDGET": "30",
            "SWING_CAPTURE_POLL_SECONDS": "0",
            "LEASE_COUNT": str(root / "lease.count"),
        }
    )
    (root / "ledger" / "entries" / "2026").mkdir(parents=True, exist_ok=True)

    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )

    assert result.returncode == 0
    assert int((root / "lease.count").read_text().strip()) >= 2
    assert (
        "storage-root lease busy; waiting"
        in (log / "capture-preflight-2026-10-23.log").read_text()
    )
    assert len(_capture_calls(root)) == 1


def test_runner_forwards_scan_provider_to_pass_report(tmp_path: Path) -> None:
    script = Path(__file__).parents[1] / "scripts" / "daily_after_close_scan.sh"
    script_text = script.read_text()
    block = script_text.split("pass_report.py", 1)[1].split("pass_report_exit", 1)[0]
    assert '--provider "$SCAN_PROVIDER"' in block


def test_shared_watch_controls_dossiers_instead_of_legacy_names(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, _ = _ledger_stub_repo(tmp_path)
    script = repo / "scripts" / "daily_after_close_scan.sh"
    (repo / "scripts" / "pass_report.py").write_text(
        "import sys\nif 'watch' in sys.argv:\n print('a'*64)\n for i in range(11): print('NEW'+str(i))\n"
    )
    monkeypatch.setenv("LEDGER_CALL_LOG", str(tmp_path / "ledger.log"))
    _schedule(tmp_path, closed=None)
    log = tmp_path / "log"
    log.mkdir()
    source = tmp_path / "scan-source.json"
    _page(source, ["OLD"])
    doppler = tmp_path / "doppler"
    stub_log = tmp_path / "calls.log"
    _stub_doppler(doppler, stub_log, source)
    result = _run_full(script, tmp_path, log, doppler, stub_log, source)
    assert result.returncode == 0
    calls = [
        c for c in stub_log.read_text().splitlines() if "research-run-current" in c
    ]
    assert [c.count("--symbol ") for c in calls] == [10, 1]
    assert "--symbol NEW10" in calls[1]
    assert all("OLD" not in c for c in calls)
    ledger = (tmp_path / "ledger.log").read_text()
    assert (
        ledger.count("--dossier-batch") == 2 and ledger.count("--retain-strategy") == 1
    )


def test_nse_scan_stops_before_capture_if_same_session_universe_fails(
    tmp_path: Path,
) -> None:
    script = Path(__file__).parents[1] / "scripts" / "daily_after_close_scan.sh"
    _schedule(tmp_path, closed=None)
    log = tmp_path / "log"
    log.mkdir()
    doppler = tmp_path / "doppler"
    _stub_doppler(doppler, tmp_path / "calls.log", log / "scan-2026-10-23.json")
    refresh = tmp_path / "refresh.py"
    refresh.write_text("raise SystemExit(7)\n")
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(tmp_path),
        "SWING_LOG_DIR": str(log),
        **_capture_env(tmp_path, log),
        "SWING_SCAN_PROVIDER": "nse-bhavcopy",
        "SWING_UNIVERSE_REFRESH_COMMAND": str(refresh),
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_REPO": str(script.parents[1]),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "DOPPLER_BIN": str(doppler),
    }
    result = subprocess.run(  # noqa: S603 - trusted test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode == 3
    assert not _capture_calls(tmp_path)
    assert (
        "same-session nifty200 evidence missing or changed"
        in (log / "scan-2026-10-23.err").read_text()
    )


def _rotation4_stub_repo(tmp_path: Path) -> Path:
    repo, _ = _ledger_stub_repo(tmp_path)
    research = repo / "research" / "rotation_challenger"
    research.mkdir(parents=True, exist_ok=True)
    (repo / "scripts" / "seal_rotation4_ranking.py").write_text(
        "#!/usr/bin/env python3\n"
        "import hashlib, json, os, sys\n"
        "from pathlib import Path\n"
        "log = os.environ.get('ROTATION4_CALL_LOG')\n"
        "if log:\n"
        "    with open(log, 'a') as handle:\n"
        "        handle.write('seal ' + ' '.join(sys.argv[1:]) + '\\n')\n"
        "if int(os.environ.get('SEAL_EXIT', '0')):\n"
        "    print(json.dumps({'status': 'REJECTED', 'error': 'RANKING_SEAL_FAILED'}))\n"
        "    raise SystemExit(int(os.environ['SEAL_EXIT']))\n"
        "root = Path(sys.argv[sys.argv.index('--storage-root') + 1])\n"
        "session = sys.argv[sys.argv.index('--session') + 1]\n"
        "target = root / 'paper-observations-v1/rank-first-daily/ranked-watchlists' / f'paper-rank-first-{session}.json'\n"
        "target.parent.mkdir(parents=True, exist_ok=True)\n"
        "template = os.environ.get('CANONICAL_TEMPLATE')\n"
        "if template:\n"
        "    target.write_bytes(Path(template).read_bytes())\n"
        "else:\n"
        "    decision = {\n"
        "        'schema': 'isolated-swing-paper-close@v1',\n"
        "        'profile': 'nifty500-industry-buffered-breadth-rank-first',\n"
        "        'status': 'WATCHLIST_ONLY', 'universe': 'NIFTY_500',\n"
        "        'session': session,\n"
        "        'ranked_pool': [{'rank': 1, 'symbol': 'AAA', 'score': 1.0}],\n"
        "        'shortlist': ['AAA'],\n"
        "    }\n"
        "    decision['digest'] = hashlib.sha256(json.dumps(\n"
        "        decision, sort_keys=True, allow_nan=False).encode()).hexdigest()\n"
        "    envelope = {\n"
        "        'recorded_at': '2026-10-23T11:00:00+00:00', 'decision': decision,\n"
        "    }\n"
        "    envelope['receipt_digest'] = hashlib.sha256(json.dumps(\n"
        "        envelope, sort_keys=True, allow_nan=False).encode()).hexdigest()\n"
        "    target.write_text(json.dumps(envelope), encoding='utf-8')\n"
        "envelope = json.loads(target.read_text(encoding='utf-8'))\n"
        "print(json.dumps({\n"
        "    'status': 'RANKING_SEALED', 'session': session,\n"
        "    'watchlist_digest': envelope['decision']['digest'],\n"
        "    'watchlist_receipt_digest': envelope['receipt_digest'],\n"
        "}, sort_keys=True))\n"
    )
    (research / "rotation4_readiness.py").write_text(
        "import json, os, sys\n"
        "log = os.environ.get('ROTATION4_CALL_LOG')\n"
        "if log:\n"
        "    with open(log, 'a') as handle:\n"
        "        handle.write('review ' + ' '.join(sys.argv[1:]) + '\\n')\n"
        "if int(os.environ.get('REVIEW_EXIT', '0')):\n"
        "    print(json.dumps({'status': 'BLOCKED', 'error': os.environ.get(\n"
        "        'REVIEW_ERROR', 'OWNER_ATTESTATION_UNSAFE')}))\n"
        "    raise SystemExit(int(os.environ['REVIEW_EXIT']))\n"
        "print(json.dumps({\n"
        "    'status': 'OWNER_ATTESTED_REVIEW', 'review_id': 'd' * 16,\n"
        "    'blockers': [], 'recheck_performed': True,\n"
        "    'ranking_session': '2026-10-23', 'market_state': 'AFTER_CLOSE',\n"
        "    'ledger_loaded': True, 'record_status': None,\n"
        "    'json': '/private/cache/rotation4_review.json',\n"
        "    'text': '/private/cache/rotation4_review.txt',\n"
        "}, sort_keys=True))\n"
    )
    (repo / "scripts" / "check_rotation4_daily_review.py").write_text(
        "#!/usr/bin/env python3\n"
        "import json, os, sys\n"
        "log = os.environ.get('ROTATION4_CALL_LOG')\n"
        "if log:\n"
        "    with open(log, 'a') as handle:\n"
        "        handle.write('check ' + ' '.join(sys.argv[1:]) + '\\n')\n"
        "code = int(os.environ.get('CHECK_EXIT', '0'))\n"
        "if code:\n"
        "    print(json.dumps({'status': 'REJECTED', 'error': 'TEST_CHECK_REJECTED'}))\n"
        "    raise SystemExit(code)\n"
        "print(json.dumps({\n"
        "    'status': os.environ.get('CHECK_STATUS', 'VERIFIED'),\n"
        "    'review_id': 'd' * 16,\n"
        "    'assessment_status': 'OWNER_ATTESTED_REVIEW',\n"
        "    'ranking_session': '2026-10-23', 'market_state': 'AFTER_CLOSE',\n"
        "}, sort_keys=True))\n"
    )
    (repo / "scripts" / "refresh_current_nifty200.py").write_text("print('ok')\n")
    fixture = repo / "src" / "swing_trading_ai_assistant" / "historical_evaluation"
    fixture.mkdir(parents=True, exist_ok=True)
    (fixture.parent / "__init__.py").touch()
    (fixture / "fresh_universe.py").write_text(
        "def read_nifty500(*args, **kwargs):\n"
        " return None, dict(same_session_record_sha256='ok', "
        "nifty500_source_sha256='a'*64), None\n"
    )
    return repo


def _nifty500_review_fixture(
    tmp_path: Path,
) -> tuple[Path, Path, Path, Path, Path, Path, dict[str, str]]:
    repo = _rotation4_stub_repo(tmp_path)
    _, log, source, doppler, calls, root = _preflight_fixture(tmp_path)
    identity = {"nifty500_source_sha256": "a" * 64}
    receipt = _capture_receipt(provider="nse-bhavcopy", universe_name="nifty500")
    for key in ("sessions", "adjusted"):
        section = receipt[key]
        assert isinstance(section, dict)
        section["universe"] = identity
    capture = _capture_env(tmp_path, log, receipt=receipt)
    capture.update(SWING_SCAN_PROVIDER="nse-bhavcopy", SWING_SCAN_UNIVERSE="nifty500")
    return (
        repo / "scripts" / "daily_after_close_scan.sh",
        root,
        log,
        doppler,
        calls,
        source,
        capture,
    )


def test_bse_identity_advisory_runs_without_legacy_daily_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo, _ = _ledger_stub_repo(tmp_path)
    script = repo / "scripts/daily_after_close_scan.sh"
    _, log, source, doppler, calls, root = _preflight_fixture(tmp_path)
    identity = {"nifty500_source_sha256": "a" * 64}
    receipt = _capture_receipt(provider="nse-bhavcopy", universe_name="nifty500")
    for key in ("sessions", "adjusted"):
        section = receipt[key]
        assert isinstance(section, dict)
        section["universe"] = identity
    capture = _capture_env(tmp_path, log, receipt=receipt)
    capture.update(SWING_SCAN_PROVIDER="nse-bhavcopy", SWING_SCAN_UNIVERSE="nifty500")
    (repo / "scripts/refresh_current_nifty200.py").write_text("print('ok')\n")
    fixture = repo / "src/swing_trading_ai_assistant/historical_evaluation"
    fixture.mkdir(parents=True)
    (fixture.parent / "__init__.py").touch()
    (fixture / "fresh_universe.py").write_text(
        "def read_nifty500(*args, **kwargs):\n"
        " return None, dict(same_session_record_sha256='ok', nifty500_source_sha256='a'*64), None\n"
    )
    worker = repo / "research/rotation_challenger/portfolio_research.py"
    worker.parent.mkdir(parents=True)
    called = tmp_path / "portfolio_research-called"
    worker.write_text(
        f"from pathlib import Path\nPath({str(called)!r}).write_text('x')\n"
    )
    monkeypatch.setenv("SWING_BSE_IDENTITY", "1")
    worker.with_name("capture_bse_identity.py").write_text(
        "import sys\nfrom pathlib import Path\n"
        "Path(sys.argv[1], 'public_reference').write_text(sys.argv[2])\n"
        "raise SystemExit(1)\n"
    )
    result = _run_full(script, root, log, doppler, calls, source, capture=capture)
    assert result.returncode == 0, result.stderr
    assert (root / "public_reference").read_text() == "2026-10-23"
    assert "BSE identity evidence unavailable" in result.stderr
    assert not called.exists()
    assert len(_capture_calls(root)) == 1
    assert sum(" scan " in line for line in calls.read_text().splitlines()) == 1
    assert not (log / "rank-first-evening-2026-10-23.json").exists()
    assert not (log / "rank-first-morning-2026-10-23.json").exists()
    assert not list(log.glob("rank-first-*"))
    assert not list(log.glob(".evening-*"))
    (repo / "scripts/refresh_current_nifty200.py").write_text("raise SystemExit(3)\n")
    retry = _run_full(script, root, log, doppler, calls, source, capture=capture)
    assert retry.returncode == 3
    assert len(_capture_calls(root)) == 1
    assert not list(log.glob("rank-first-*"))
    assert not list(log.glob(".evening-*"))


@pytest.mark.parametrize("mode", ["1", "watchlist"])
def test_legacy_daily_paper_modes_are_rejected_before_capture(
    tmp_path: Path, mode: str
) -> None:
    script = Path(__file__).parents[1] / "scripts" / "daily_after_close_scan.sh"
    _schedule(tmp_path, closed=None)
    log = tmp_path / "log"
    log.mkdir()
    legacy = log / "rank-first-evening-2026-10-23.json"
    legacy.write_text('{"retained":true}\n')
    legacy_bytes = legacy.read_bytes()
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(tmp_path),
        "SWING_LOG_DIR": str(log),
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_ALLOW_OVERWRITE": "1",
        "SWING_REPO": str(script.parents[1]),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "SWING_DAILY_PAPER": mode,
        "DOPPLER_BIN": str(tmp_path / "absent-doppler"),
    }
    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode == 78
    assert legacy.read_bytes() == legacy_bytes
    assert not list(log.glob("rank-first-simulation-*"))
    assert not list(log.glob(".evening-*"))
    assert "legacy_daily_paper_removed" in (log / "scan-2026-10-23.err").read_text()


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        (
            {
                "SWING_OWNER_ATTESTATION": "/private/a",
                "SWING_SCAN_UNIVERSE": "nifty200",
            },
            "universe_provider",
        ),
        (
            {
                "SWING_OWNER_ATTESTATION": "/private/a",
                "SWING_SCAN_UNIVERSE": "nifty500",
                "SWING_SCAN_PROVIDER": "bharatstock",
            },
            "universe_provider",
        ),
    ],
)
def test_rotation4_review_config_is_validated_before_capture(
    tmp_path: Path, overrides: dict[str, str], reason: str
) -> None:
    script = Path(__file__).parents[1] / "scripts" / "daily_after_close_scan.sh"
    _schedule(tmp_path, closed=None)
    log = tmp_path / "log"
    log.mkdir()
    files_before = sorted(path.name for path in tmp_path.iterdir())
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(tmp_path),
        "SWING_LOG_DIR": str(log),
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_REPO": str(script.parents[1]),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "SWING_ROTATION4_REVIEW": "1",
        "DOPPLER_BIN": str(tmp_path / "absent-doppler"),
        **overrides,
    }
    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode == 78
    assert reason in (log / "scan-2026-10-23.err").read_text()
    assert sorted(path.name for path in tmp_path.iterdir()) == files_before
    assert not list(log.glob("rank-first-*"))


def test_scheduled_review_seals_ranking_then_runs_readonly_owner_review(
    tmp_path: Path,
) -> None:
    script, root, log, doppler, calls, source, capture = _nifty500_review_fixture(
        tmp_path
    )
    call_log = tmp_path / "rotation4-calls.log"
    owner = tmp_path / "private" / "owner-attestation.json"
    ledger = root / "rotation4-readiness" / "ledger.json"
    retained = log / "rank-first-evening-2026-10-23.json"
    retained.write_text('{"retained":true}\n')
    simulated = log / "rank-first-simulation-evening-2026-10-23.json"
    simulated.write_text('{"retained":true}\n')
    extra = {
        "SWING_ROTATION4_REVIEW": "1",
        "SWING_ROTATION4_ADMIT_RECOVERED_REFERENCE": "1",
        "SWING_OWNER_ATTESTATION": str(owner),
        "ROTATION4_CALL_LOG": str(call_log),
    }
    result = _run_full(
        script, root, log, doppler, calls, source, capture=capture, extra=extra
    )
    assert result.returncode == 0, result.stderr
    lines = call_log.read_text().splitlines()
    assert [line.split()[0] for line in lines] == ["seal", "review", "check"]
    assert lines[0] == ("seal --storage-root " + str(root) + " --session 2026-10-23")
    review = lines[1]
    assert review.startswith("review review --data-root " + str(root))
    assert "--ledger " + str(ledger) in review
    assert "--owner-attestation " + str(owner) in review
    assert "--admit-recovered-reference" in review
    for forbidden in (
        "--record",
        "--funds-evidence",
        "--funds-statement",
        "--rms-capture",
        "--action-coverage",
    ):
        assert forbidden not in review
    check = lines[2]
    assert "--expected-session 2026-10-23" in check
    seal_argument = check.split("--seal-summary ", 1)[1].split()[0]
    assert seal_argument.startswith(str(log / ".rotation4-ranking-2026-10-23."))
    assert check.startswith("check --summary " + str(log))
    dotted = calls.read_text()
    assert "--project swing-trading --config dev" in next(
        line for line in dotted.splitlines() if "rotation4_readiness review" in line
    )
    summary = log / "rotation4-review-2026-10-23.json"
    assert summary.stat().st_mode & 0o777 == 0o600
    assert json.loads(summary.read_text())["status"] == "OWNER_ATTESTED_REVIEW"
    ranking = log / "rotation4-ranking-2026-10-23.json"
    assert ranking.stat().st_mode & 0o777 == 0o600
    assert json.loads(ranking.read_text())["status"] == "RANKING_SEALED"
    assert retained.read_text() == '{"retained":true}\n'
    assert simulated.read_text() == '{"retained":true}\n'
    assert not list(log.glob(".rotation4-*"))


def test_scheduled_review_omits_recovered_admission_when_unset(tmp_path: Path) -> None:
    script, root, log, doppler, calls, source, capture = _nifty500_review_fixture(
        tmp_path
    )
    call_log = tmp_path / "rotation4-calls.log"
    extra = {
        "SWING_ROTATION4_REVIEW": "1",
        "SWING_OWNER_ATTESTATION": str(tmp_path / "private" / "owner.json"),
        "ROTATION4_CALL_LOG": str(call_log),
    }
    result = _run_full(
        script, root, log, doppler, calls, source, capture=capture, extra=extra
    )
    assert result.returncode == 0, result.stderr
    review = next(
        line for line in call_log.read_text().splitlines() if line.startswith("review ")
    )
    assert "--admit-recovered-reference" not in review


def test_scheduled_review_failure_leaves_no_placeholder_and_no_summary(
    tmp_path: Path,
) -> None:
    script, root, log, doppler, calls, source, capture = _nifty500_review_fixture(
        tmp_path
    )
    call_log = tmp_path / "rotation4-calls.log"
    retained = log / "rank-first-evening-2026-10-23.json"
    retained.write_text('{"retained":true}\n')
    extra = {
        "SWING_ROTATION4_REVIEW": "1",
        "SWING_OWNER_ATTESTATION": str(tmp_path / "private" / "owner.json"),
        "ROTATION4_CALL_LOG": str(call_log),
        "REVIEW_EXIT": "2",
    }
    result = _run_full(
        script, root, log, doppler, calls, source, capture=capture, extra=extra
    )
    assert result.returncode == 2
    assert [line.split()[0] for line in call_log.read_text().splitlines()] == [
        "seal",
        "review",
    ]
    assert retained.read_text() == '{"retained":true}\n'
    assert not (log / "rotation4-ranking-2026-10-23.json").exists()
    assert not (log / "rotation4-review-2026-10-23.json").exists()
    assert not list(log.glob(".rotation4-*"))
    error = (log / "scan-2026-10-23.err").read_text()
    assert "rotation4_review_exit=2" in error
    assert not list(log.glob("rank-first-simulation-*"))


def test_scheduled_review_checker_rejection_fails_pass_without_publishing(
    tmp_path: Path,
) -> None:
    script, root, log, doppler, calls, source, capture = _nifty500_review_fixture(
        tmp_path
    )
    call_log = tmp_path / "rotation4-calls.log"
    extra = {
        "SWING_ROTATION4_REVIEW": "1",
        "SWING_OWNER_ATTESTATION": str(tmp_path / "private" / "owner.json"),
        "ROTATION4_CALL_LOG": str(call_log),
        "CHECK_EXIT": "3",
    }
    result = _run_full(
        script, root, log, doppler, calls, source, capture=capture, extra=extra
    )
    assert result.returncode == 3
    assert [line.split()[0] for line in call_log.read_text().splitlines()] == [
        "seal",
        "review",
        "check",
    ]
    assert not (log / "rotation4-ranking-2026-10-23.json").exists()
    assert not (log / "rotation4-review-2026-10-23.json").exists()
    assert not list(log.glob(".rotation4-*"))
    error = (log / "scan-2026-10-23.err").read_text()
    assert "rotation4_review_check_exit=3" in error
    assert "TEST_CHECK_REJECTED" in error


def test_scheduled_review_seal_failure_skips_review(tmp_path: Path) -> None:
    script, root, log, doppler, calls, source, capture = _nifty500_review_fixture(
        tmp_path
    )
    call_log = tmp_path / "rotation4-calls.log"
    extra = {
        "SWING_ROTATION4_REVIEW": "1",
        "SWING_OWNER_ATTESTATION": str(tmp_path / "private" / "owner.json"),
        "ROTATION4_CALL_LOG": str(call_log),
        "SEAL_EXIT": "3",
    }
    result = _run_full(
        script, root, log, doppler, calls, source, capture=capture, extra=extra
    )
    assert result.returncode == 3
    assert [line.split()[0] for line in call_log.read_text().splitlines()] == ["seal"]
    assert not (log / "rotation4-ranking-2026-10-23.json").exists()
    assert not (log / "rotation4-review-2026-10-23.json").exists()
    assert not list(log.glob(".rotation4-*"))
    assert "rotation4_ranking_exit=3" in (log / "scan-2026-10-23.err").read_text()


def test_daily_delivery_simulation_is_a_fail_closed_deprecated_stub(
    tmp_path: Path,
) -> None:
    script = Path(__file__).parents[1] / "scripts" / "daily_delivery_simulation.sh"
    root = tmp_path / "data"
    root.mkdir(mode=0o700)
    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [
            "/bin/bash",
            str(script),
            str(root),
            "2026-10-23",
            "evening",
            "project",
            str(tmp_path),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 78
    assert "legacy_daily_paper_removed" in result.stderr
    assert not (root / "daily-scan").exists()


def test_failed_retry_removes_stale_rotation4_pointers(tmp_path: Path) -> None:
    script, root, log, doppler, calls, source, capture = _nifty500_review_fixture(
        tmp_path
    )
    review_pointer = log / "rotation4-review-2026-10-23.json"
    review_pointer.write_text('{"status":"OWNER_ATTESTED_REVIEW"}\n')
    ranking_pointer = log / "rotation4-ranking-2026-10-23.json"
    ranking_pointer.write_text('{"status":"RANKING_SEALED"}\n')
    retained = log / "rank-first-evening-2026-10-23.json"
    retained.write_text('{"retained":true}\n')
    (script.parents[1] / "scripts" / "refresh_current_nifty200.py").write_text(
        "raise SystemExit(3)\n"
    )
    extra = {
        "SWING_ROTATION4_REVIEW": "1",
        "SWING_OWNER_ATTESTATION": str(tmp_path / "private" / "owner.json"),
        "ROTATION4_CALL_LOG": str(tmp_path / "rotation4-calls.log"),
    }
    result = _run_full(
        script, root, log, doppler, calls, source, capture=capture, extra=extra
    )
    assert result.returncode == 3
    assert not review_pointer.exists()
    assert not ranking_pointer.exists()
    assert retained.read_text() == '{"retained":true}\n'
    assert not list(log.glob(".rotation4-*"))


def test_scheduled_review_rejects_symlink_log_directory(tmp_path: Path) -> None:
    script = Path(__file__).parents[1] / "scripts" / "daily_after_close_scan.sh"
    _schedule(tmp_path, closed=None)
    real_log = tmp_path / "real-log"
    real_log.mkdir()
    log_link = tmp_path / "log-link"
    log_link.symlink_to(real_log, target_is_directory=True)
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(tmp_path),
        "SWING_LOG_DIR": str(log_link),
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_REPO": str(script.parents[1]),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "SWING_ROTATION4_REVIEW": "1",
        "SWING_OWNER_ATTESTATION": str(tmp_path / "private" / "owner.json"),
        "DOPPLER_BIN": str(tmp_path / "absent-doppler"),
    }
    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode == 75
    assert "unsafe_log_directory" in result.stderr
    assert not list(real_log.iterdir())


def test_legacy_daily_paper_rejected_before_weekend_exit(tmp_path: Path) -> None:
    script = Path(__file__).parents[1] / "scripts" / "daily_after_close_scan.sh"
    log = tmp_path / "log"
    log.mkdir()
    log.chmod(0o700)
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(tmp_path),
        "SWING_LOG_DIR": str(log),
        "SWING_DATE_OVERRIDE": "2026-10-24",
        "SWING_REPO": str(script.parents[1]),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "SWING_DAILY_PAPER": "watchlist",
    }
    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode == 78
    assert "legacy_daily_paper_removed" in (log / "scan-2026-10-24.err").read_text()


def test_rotation4_config_validated_before_weekend_exit(tmp_path: Path) -> None:
    script = Path(__file__).parents[1] / "scripts" / "daily_after_close_scan.sh"
    log = tmp_path / "log"
    log.mkdir()
    log.chmod(0o700)
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(tmp_path),
        "SWING_LOG_DIR": str(log),
        "SWING_DATE_OVERRIDE": "2026-10-24",
        "SWING_REPO": str(script.parents[1]),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "SWING_ROTATION4_REVIEW": "1",
    }
    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode == 78
    assert "owner_attestation_missing" in (log / "scan-2026-10-24.err").read_text()


@pytest.mark.parametrize("kind", ["attestation", "ledger"])
def test_rotation4_rejects_private_paths_inside_checkout(
    tmp_path: Path, kind: str
) -> None:
    script, root, log, doppler, calls, source, capture = _nifty500_review_fixture(
        tmp_path
    )
    repo = script.parents[1]
    call_log = tmp_path / "rotation4-calls.log"
    owner = tmp_path / "private" / "owner-attestation.json"
    ledger = tmp_path / "data" / "rotation4-readiness" / "ledger.json"
    overrides: dict[str, str] = {
        "SWING_OWNER_ATTESTATION": str(owner),
        "SWING_ROTATION4_LEDGER": str(ledger),
    }
    if kind == "attestation":
        overrides["SWING_OWNER_ATTESTATION"] = str(repo / "owner-attestation.json")
    else:
        overrides["SWING_ROTATION4_LEDGER"] = str(repo / "ledger.json")
    extra = {
        "SWING_ROTATION4_REVIEW": "1",
        "ROTATION4_CALL_LOG": str(call_log),
        **overrides,
    }
    result = _run_full(
        script, root, log, doppler, calls, source, capture=capture, extra=extra
    )
    assert result.returncode == 78
    assert "unsafe_private_path" in (log / "scan-2026-10-23.err").read_text()
    assert [line.split()[0] for line in call_log.read_text().splitlines()] == ["seal"]
    assert not (log / "rotation4-ranking-2026-10-23.json").exists()
    assert not (log / "rotation4-review-2026-10-23.json").exists()


def test_scheduled_review_duplicate_page_requires_overwrite_and_clears_pointer(
    tmp_path: Path,
) -> None:
    script = Path(__file__).parents[1] / "scripts" / "daily_after_close_scan.sh"
    _schedule(tmp_path, closed=None)
    log = tmp_path / "log"
    log.mkdir()
    log.chmod(0o700)
    (log / "scan-2026-10-23.json").write_text("{}")
    stale = log / "rotation4-review-2026-10-23.json"
    stale.write_text('{"status":"OWNER_ATTESTED_REVIEW"}\n')
    ranking = log / "rotation4-ranking-2026-10-23.json"
    ranking.write_text('{"status":"RANKING_SEALED"}\n')
    retained = log / "rank-first-evening-2026-10-23.json"
    retained.write_text('{"retained":true}\n')
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(tmp_path),
        "SWING_LOG_DIR": str(log),
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_REPO": str(script.parents[1]),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "SWING_ROTATION4_REVIEW": "1",
        "SWING_OWNER_ATTESTATION": str(tmp_path / "private" / "owner.json"),
        "DOPPLER_BIN": str(tmp_path / "absent-doppler"),
    }
    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode == 75
    assert not stale.exists()
    assert not ranking.exists()
    assert retained.read_text() == '{"retained":true}\n'
    assert (
        "duplicate_page_requires_overwrite" in (log / "scan-2026-10-23.err").read_text()
    )


def test_rotation4_dry_run_preserves_existing_pointers(tmp_path: Path) -> None:
    script = Path(__file__).parents[1] / "scripts" / "daily_after_close_scan.sh"
    _schedule(tmp_path, closed=None)
    log = tmp_path / "log"
    log.mkdir()
    log.chmod(0o700)
    review = log / "rotation4-review-2026-10-23.json"
    review.write_text('{"status":"OWNER_ATTESTED_REVIEW"}\n')
    ranking = log / "rotation4-ranking-2026-10-23.json"
    ranking.write_text('{"status":"RANKING_SEALED"}\n')
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(tmp_path),
        "SWING_LOG_DIR": str(log),
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_REPO": str(script.parents[1]),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "SWING_ROTATION4_REVIEW": "1",
        "SWING_OWNER_ATTESTATION": str(tmp_path / "private" / "owner.json"),
        "SWING_DRY_RUN": "1",
        "DOPPLER_BIN": str(tmp_path / "absent-doppler"),
    }
    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "WOULD_SCAN 2026-10-23"
    assert review.read_text() == '{"status":"OWNER_ATTESTED_REVIEW"}\n'
    assert ranking.read_text() == '{"status":"RANKING_SEALED"}\n'


def test_rotation4_invalid_config_removes_stale_pointers(tmp_path: Path) -> None:
    script, root, log, doppler, calls, source, capture = _nifty500_review_fixture(
        tmp_path
    )
    call_log = tmp_path / "rotation4-calls.log"
    review = log / "rotation4-review-2026-10-23.json"
    review.write_text('{"status":"OWNER_ATTESTED_REVIEW"}\n')
    ranking = log / "rotation4-ranking-2026-10-23.json"
    ranking.write_text('{"status":"RANKING_SEALED"}\n')
    extra = {
        "SWING_ROTATION4_REVIEW": "1",
        "SWING_OWNER_ATTESTATION": "",
        "ROTATION4_CALL_LOG": str(call_log),
    }
    result = _run_full(
        script, root, log, doppler, calls, source, capture=capture, extra=extra
    )
    assert result.returncode == 78
    assert not review.exists()
    assert not ranking.exists()
    assert "owner_attestation_missing" in (log / "scan-2026-10-23.err").read_text()
    assert [line.split()[0] for line in call_log.read_text().splitlines()] == ["seal"]


def test_scheduled_review_requires_checker_verified_status(tmp_path: Path) -> None:
    script, root, log, doppler, calls, source, capture = _nifty500_review_fixture(
        tmp_path
    )
    call_log = tmp_path / "rotation4-calls.log"
    extra = {
        "SWING_ROTATION4_REVIEW": "1",
        "SWING_OWNER_ATTESTATION": str(tmp_path / "private" / "owner.json"),
        "ROTATION4_CALL_LOG": str(call_log),
        "CHECK_STATUS": "MAYBE",
    }
    result = _run_full(
        script, root, log, doppler, calls, source, capture=capture, extra=extra
    )
    assert result.returncode == 3
    assert not (log / "rotation4-ranking-2026-10-23.json").exists()
    assert not (log / "rotation4-review-2026-10-23.json").exists()
    assert not list(log.glob(".rotation4-*"))
    error = (log / "scan-2026-10-23.err").read_text()
    assert "rotation4_review_check_rejected: status_not_verified" in error
    assert "MAYBE" not in error


def test_review_mode_legacy_rejection_clears_stale_pointers(tmp_path: Path) -> None:
    script = Path(__file__).parents[1] / "scripts" / "daily_after_close_scan.sh"
    _schedule(tmp_path, closed=None)
    log = tmp_path / "log"
    log.mkdir()
    log.chmod(0o700)
    review = log / "rotation4-review-2026-10-23.json"
    review.write_text('{"status":"OWNER_ATTESTED_REVIEW"}\n')
    ranking = log / "rotation4-ranking-2026-10-23.json"
    ranking.write_text('{"status":"RANKING_SEALED"}\n')
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(tmp_path),
        "SWING_LOG_DIR": str(log),
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_REPO": str(script.parents[1]),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "SWING_ROTATION4_REVIEW": "1",
        "SWING_OWNER_ATTESTATION": str(tmp_path / "private" / "owner.json"),
        "SWING_DAILY_PAPER": "watchlist",
        "DOPPLER_BIN": str(tmp_path / "absent-doppler"),
    }
    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode == 78
    assert not review.exists()
    assert not ranking.exists()
    assert "legacy_daily_paper_removed" in (log / "scan-2026-10-23.err").read_text()


def test_review_mode_log_safety_precedes_legacy_error_without_writes(
    tmp_path: Path,
) -> None:
    script = Path(__file__).parents[1] / "scripts" / "daily_after_close_scan.sh"
    _schedule(tmp_path, closed=None)
    real_log = tmp_path / "real-log"
    real_log.mkdir()
    log_link = tmp_path / "log-link"
    log_link.symlink_to(real_log, target_is_directory=True)
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(tmp_path),
        "SWING_LOG_DIR": str(log_link),
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_REPO": str(script.parents[1]),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "SWING_ROTATION4_REVIEW": "1",
        "SWING_OWNER_ATTESTATION": str(tmp_path / "private" / "owner.json"),
        "SWING_DAILY_PAPER": "watchlist",
        "DOPPLER_BIN": str(tmp_path / "absent-doppler"),
    }
    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode == 75
    assert "unsafe_log_directory" in result.stderr
    assert not list(real_log.iterdir())


def test_review_mode_unknown_universe_is_sanitized_and_clears_pointers(
    tmp_path: Path,
) -> None:
    script = Path(__file__).parents[1] / "scripts" / "daily_after_close_scan.sh"
    _schedule(tmp_path, closed=None)
    log = tmp_path / "log"
    log.mkdir()
    log.chmod(0o700)
    review = log / "rotation4-review-2026-10-23.json"
    review.write_text('{"status":"OWNER_ATTESTED_REVIEW"}\n')
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(tmp_path),
        "SWING_LOG_DIR": str(log),
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_REPO": str(script.parents[1]),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "SWING_ROTATION4_REVIEW": "1",
        "SWING_OWNER_ATTESTATION": str(tmp_path / "private" / "owner.json"),
        "SWING_SCAN_UNIVERSE": "nifty999",
        "DOPPLER_BIN": str(tmp_path / "absent-doppler"),
    }
    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode == 78
    assert not review.exists()
    error = (log / "scan-2026-10-23.err").read_text()
    assert "universe_provider" in error
    assert "nifty999" not in error
    assert "nifty999" not in result.stderr


def test_review_mode_rejects_symlink_log_with_trailing_slash(tmp_path: Path) -> None:
    script = Path(__file__).parents[1] / "scripts" / "daily_after_close_scan.sh"
    _schedule(tmp_path, closed=None)
    real_log = tmp_path / "real-log"
    real_log.mkdir()
    log_link = tmp_path / "log-link"
    log_link.symlink_to(real_log, target_is_directory=True)
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(tmp_path),
        "SWING_LOG_DIR": str(log_link) + "/",
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_REPO": str(script.parents[1]),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "SWING_ROTATION4_REVIEW": "1",
        "SWING_OWNER_ATTESTATION": str(tmp_path / "private" / "owner.json"),
        "DOPPLER_BIN": str(tmp_path / "absent-doppler"),
    }
    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode == 75
    assert "unsafe_log_directory" in result.stderr
    assert not list(real_log.iterdir())


def test_review_mode_rejects_missing_log_under_symlinked_ancestor(
    tmp_path: Path,
) -> None:
    script = Path(__file__).parents[1] / "scripts" / "daily_after_close_scan.sh"
    _schedule(tmp_path, closed=None)
    real_parent = tmp_path / "real-parent"
    real_parent.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(real_parent, target_is_directory=True)
    missing_log = real_parent / "missing-log"
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(tmp_path),
        "SWING_LOG_DIR": str(alias / "missing-log"),
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_REPO": str(script.parents[1]),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "SWING_ROTATION4_REVIEW": "1",
        "SWING_OWNER_ATTESTATION": str(tmp_path / "private" / "owner.json"),
        "DOPPLER_BIN": str(tmp_path / "absent-doppler"),
    }
    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)], env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode == 75
    assert "unsafe_log_directory" in result.stderr
    assert not missing_log.exists()


def _run_preflight_with_fake_capture(
    tmp_path: Path, *, capture_exit: int, budget: str, poll: str, timeout_s: str
) -> tuple[subprocess.CompletedProcess[str], float, int, str, Path]:
    script, log, source, doppler, stub_log, root = _preflight_fixture(tmp_path)
    (root / "ledger" / "entries" / "2026").mkdir(parents=True, exist_ok=True)
    fake_capture = root / "fake-capture.sh"
    fake_capture.write_text(
        "#!/usr/bin/env bash\n"
        'echo "call" >> "$FAKE_CAPTURE_CALLS"\n'
        f"exit {capture_exit}\n"
    )
    fake_capture.chmod(0o755)
    calls_file = root / "fake-capture-calls.txt"
    env = os.environ | {
        "SWING_STORAGE_ROOT": str(root),
        "SWING_LOG_DIR": str(log),
        "SWING_DATE_OVERRIDE": "2026-10-23",
        "SWING_ALLOW_OVERWRITE": "1",
        "SWING_REPO": str(script.parents[1]),
        "SWING_ENSURE_ENVIRONMENT": "0",
        "DOPPLER_BIN": str(doppler),
        "STUB_LOG": str(stub_log),
        "STUB_SOURCE": str(source),
        "SWING_LEDGER_ROOT": str(root / "ledger"),
        "SWING_RCLONE_BIN": "/bin/true",
        **_capture_env(root, log),
        "SWING_CAPTURE_COMMAND": str(fake_capture),
        "SWING_CAPTURE_PREFLIGHT_BUDGET": budget,
        "SWING_CAPTURE_POLL_SECONDS": poll,
        "SWING_CAPTURE_TIMEOUT": timeout_s,
        "SWING_CAPTURE_KILL_AFTER": "1",
        "FAKE_CAPTURE_CALLS": str(calls_file),
    }
    started = time.monotonic()
    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(script)],
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    elapsed = time.monotonic() - started
    count = len(calls_file.read_text().splitlines()) if calls_file.exists() else 0
    return result, elapsed, count, stub_log.read_text(), log


def test_preflight_nonretryable_65_stops_after_one_call_and_exits_75_fast(
    tmp_path: Path,
) -> None:
    result, elapsed, calls, doppler_calls, log = _run_preflight_with_fake_capture(
        tmp_path,
        capture_exit=65,
        budget="60",
        poll="5",
        timeout_s="30",
    )

    assert result.returncode == 75, (result.stdout, result.stderr)
    assert calls == 1
    assert elapsed < 20.0, f"preflight waited too long on exit 65: {elapsed:.1f}s"
    assert "scan " not in doppler_calls
    assert not (log / "scan-2026-10-23.json").exists()
    preflight_log = (log / "capture-preflight-2026-10-23.log").read_text()
    scan_err = (log / "scan-2026-10-23.err").read_text()
    assert "exit_code=65" in preflight_log
    assert "CAPTURE_INCOMPLETE" in preflight_log
    assert "CAPTURE_INCOMPLETE" in scan_err
    assert "scan_not_started=receipt" in scan_err


def test_preflight_transient_exit_1_still_retries_within_budget(
    tmp_path: Path,
) -> None:
    result, elapsed, calls, doppler_calls, log = _run_preflight_with_fake_capture(
        tmp_path,
        capture_exit=1,
        budget="4",
        poll="1",
        timeout_s="2",
    )

    assert result.returncode == 75, (result.stdout, result.stderr)
    assert calls >= 2, f"transient exit 1 must still be retried, got {calls} call(s)"
    assert elapsed < 25.0
    assert "scan " not in doppler_calls
    assert not (log / "scan-2026-10-23.json").exists()
    assert "exit_code=1" in (log / "capture-preflight-2026-10-23.log").read_text()
    assert "CAPTURE_INCOMPLETE" in (log / "scan-2026-10-23.err").read_text()
