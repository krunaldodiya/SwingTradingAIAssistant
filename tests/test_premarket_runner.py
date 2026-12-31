"""The pre-market wrapper maps a closed day to a successful systemd decision."""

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

SCRIPT = Path(__file__).parents[1] / "scripts" / "premarket_brief.sh"


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True)
    (repo / ".venv" / "bin").mkdir(parents=True)
    shutil.copy2(SCRIPT, repo / "scripts" / "premarket_brief.sh")
    shutil.copy2(
        SCRIPT.with_name("research_default_freshness.py"),
        repo / "scripts" / "research_default_freshness.py",
    )
    ensure = repo / "scripts" / "ensure_local_environment.sh"
    ensure.write_text("#!/usr/bin/env bash\nexit 0\n")
    ensure.chmod(0o755)
    return repo


def _market_data(repo: Path, exit_code: int) -> None:
    path = repo / ".venv" / "bin" / "market-data"
    path.write_text(
        "#!/usr/bin/env bash\n"
        'printf "%s\\n" "$@" > "$SWING_STORAGE_ROOT/args.txt"\n'
        'printf "premarket-brief %s\\n" "$SWING_DATE_OVERRIDE"\n'
        f"exit {exit_code}\n"
    )
    path.chmod(0o755)


def _run(
    repo: Path, tmp_path: Path, **overrides: str
) -> subprocess.CompletedProcess[str]:
    env = os.environ | {
        "SWING_REPO": str(repo),
        "SWING_STORAGE_ROOT": str(tmp_path / "data"),
        "SWING_RESEARCH_CONFIG_DIR": str(tmp_path / "config"),
        "SWING_DATE_OVERRIDE": "2026-12-01",
        "SWING_ENSURE_ENVIRONMENT": "1",
        # The synthetic repo has no src tree; existing tests use an explicit
        # free-lease probe and the lease-wait tests override it.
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


def test_dry_run_does_not_call_the_cli(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    result = _run(repo, tmp_path, SWING_DRY_RUN="1")
    assert result.returncode == 0
    assert result.stdout.strip() == "WOULD_PROJECT 2026-12-01"


def test_missing_cli_is_reported_without_a_partial_artifact(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    result = _run(repo, tmp_path)
    assert result.returncode == 78
    assert "premarket_unavailable" in result.stderr
    out = (
        tmp_path
        / "data"
        / "daily-scan"
        / "premarket"
        / "research-default-2026-12-01.json"
    )
    assert out.exists()
    payload = json.loads(out.read_text())
    assert payload["status"] == "NOT_COMPUTED"
    assert payload["reason"] == "premarket_cli_missing"
    assert payload["current_eligibility"] is False


def test_closed_day_exit_four_is_a_successful_decision(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _market_data(repo, 4)
    result = _run(repo, tmp_path)
    assert result.returncode == 0, result.stderr
    args = (tmp_path / "data" / "args.txt").read_text().splitlines()
    assert args[:2] == ["premarket-brief", "--storage-root"]
    assert "--for-session" in args
    assert "2026-12-01" in args


def test_wrapper_creates_an_owner_only_premarket_directory(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    path = repo / ".venv" / "bin" / "market-data"
    path.write_text(
        "#!/usr/bin/env bash\n"
        'mode=$(stat -c %a "$SWING_STORAGE_ROOT/daily-scan/premarket")\n'
        'if [ "$mode" != "700" ]; then exit 9; fi\n'
        "exit 0\n"
    )
    path.chmod(0o755)
    result = _run(repo, tmp_path)
    assert result.returncode == 0, result.stderr
    assert (
        tmp_path / "data" / "daily-scan" / "premarket"
    ).stat().st_mode & 0o777 == 0o700


def test_blocked_day_propagates_exit_three(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _market_data(repo, 3)
    result = _run(repo, tmp_path)
    assert result.returncode == 3
    log = (tmp_path / "data" / "daily-scan" / "premarket" / "premarket.log").read_text()
    assert "premarket-brief" in log


def test_environment_failure_blocks_before_the_cli(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _market_data(repo, 0)
    ensure = repo / "scripts" / "ensure_local_environment.sh"
    ensure.write_text("#!/usr/bin/env bash\nexit 3\n")
    ensure.chmod(0o755)

    result = _run(repo, tmp_path)

    assert result.returncode == 78
    assert "local environment could not be prepared" in result.stderr
    assert not (tmp_path / "data" / "args.txt").exists()


def test_environment_preflight_runs_before_the_cli(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _market_data(repo, 0)
    marker = tmp_path / "environment-called"
    ensure = repo / "scripts" / "ensure_local_environment.sh"
    ensure.write_text(f'#!/usr/bin/env bash\nprintf "yes\\n" > "{marker}"\n')
    ensure.chmod(0o755)

    result = _run(repo, tmp_path)

    assert result.returncode == 0, result.stderr
    assert marker.read_text() == "yes\n"
    assert (tmp_path / "data" / "args.txt").exists()


def test_missing_environment_preflight_fails_closed(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _market_data(repo, 0)
    (repo / "scripts" / "ensure_local_environment.sh").unlink()

    result = _run(repo, tmp_path)

    assert result.returncode == 78
    assert "local environment could not be prepared" in result.stderr
    assert not (tmp_path / "data" / "args.txt").exists()


def test_lease_busy_waits_until_free(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _market_data(repo, 0)
    state = tmp_path / "lease-state"
    state.write_text("BUSY")
    command = (
        f'if [ "$(cat {state})" = BUSY ]; then echo BUSY; '
        f"printf FREE > {state}; else echo FREE; fi"
    )

    result = _run(
        repo,
        tmp_path,
        SWING_PREMARKET_LEASE_STATE_COMMAND=command,
        SWING_PREMARKET_LEASE_POLL_SECONDS="0",
        SWING_PREMARKET_LEASE_WAIT_SECONDS="5",
    )

    assert result.returncode == 0, result.stderr
    assert (tmp_path / "data" / "args.txt").exists()
    log = (tmp_path / "data" / "daily-scan" / "premarket" / "premarket.log").read_text()
    assert "storage-root lease busy; waiting up to 5s" in log
    assert "storage-root lease free; invoking brief" in log


def test_lease_busy_past_budget_still_invokes_the_cli(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _market_data(repo, 3)

    result = _run(
        repo,
        tmp_path,
        SWING_PREMARKET_LEASE_STATE_COMMAND="echo BUSY",
        SWING_PREMARKET_LEASE_POLL_SECONDS="0",
        SWING_PREMARKET_LEASE_WAIT_SECONDS="0",
    )

    assert result.returncode == 3
    assert (tmp_path / "data" / "args.txt").exists()
    log = (tmp_path / "data" / "daily-scan" / "premarket" / "premarket.log").read_text()
    assert "still busy after 0s; invoking brief for an explicit BLOCKED record" in log
    assert "premarket-brief" in log


def test_free_lease_skips_the_wait(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _market_data(repo, 0)

    result = _run(
        repo,
        tmp_path,
        SWING_PREMARKET_LEASE_STATE_COMMAND="echo FREE",
    )

    assert result.returncode == 0, result.stderr
    log = (tmp_path / "data" / "daily-scan" / "premarket" / "premarket.log").read_text()
    assert "storage-root lease busy" not in log


def test_default_lease_probe_accepts_an_unlocked_root(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    (repo / "src").symlink_to(
        Path(__file__).parents[1] / "src", target_is_directory=True
    )
    _market_data(repo, 0)

    result = _run(
        repo,
        tmp_path,
        SWING_PREMARKET_LEASE_STATE_COMMAND="",
        SWING_PREMARKET_LEASE_PYTHON=sys.executable,
    )

    assert result.returncode == 0, result.stderr
    log = (tmp_path / "data" / "daily-scan" / "premarket" / "premarket.log").read_text()
    assert "storage-root lease busy" not in log


@pytest.mark.parametrize("mode", ["1", "watchlist"])
def test_legacy_daily_paper_is_rejected_without_touching_artifacts(
    tmp_path: Path, mode: str
) -> None:
    repo = _repo(tmp_path)
    _market_data(repo, 0)
    output = tmp_path / "data/daily-scan/rank-first-morning-2026-12-01.json"
    output.parent.mkdir(parents=True)
    output.write_text('{"retained":true}\n')
    previous = output.read_bytes()
    simulation = output.parent / "rank-first-simulation-morning-2026-12-01.json"
    simulation.write_text('{"retained":true}\n')
    simulation_previous = simulation.read_bytes()

    result = _run(repo, tmp_path, SWING_DAILY_PAPER=mode)

    assert result.returncode == 78
    assert "legacy_daily_paper_removed" in result.stderr
    assert output.read_bytes() == previous
    assert simulation.read_bytes() == simulation_previous
    assert not (tmp_path / "data" / "args.txt").exists()
    assert not list(output.parent.glob(".morning-*"))


def test_premarket_factual_brief_does_not_create_legacy_outputs(
    tmp_path: Path,
) -> None:
    repo = _repo(tmp_path)
    _market_data(repo, 0)

    result = _run(repo, tmp_path)

    assert result.returncode == 0, result.stderr
    assert (tmp_path / "data" / "args.txt").exists()
    daily = tmp_path / "data" / "daily-scan"
    assert not list(daily.glob("rank-first-*"))
    assert not (tmp_path / "data" / "paper-observations-v1").exists()
    log = (daily / "premarket" / "premarket.log").read_text()
    assert "premarket-brief" in log


def test_legacy_daily_paper_dry_run_is_rejected(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _market_data(repo, 0)
    result = _run(repo, tmp_path, SWING_DAILY_PAPER="1", SWING_DRY_RUN="1")
    assert result.returncode == 78
    assert "legacy_daily_paper_removed" in result.stderr
    assert not (tmp_path / "data" / "args.txt").exists()


def test_research_default_disclosure_is_written_read_only(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _market_data(repo, 0)
    _verified_schedule(tmp_path / "data")

    result = _run(repo, tmp_path)

    assert result.returncode == 0, result.stderr
    path = (
        tmp_path
        / "data"
        / "daily-scan"
        / "premarket"
        / "research-default-2026-12-01.json"
    )
    assert path.exists()
    assert path.stat().st_mode & 0o777 == 0o600
    payload = json.loads(path.read_text())
    assert payload["default_research_profile"] == "GATE_RANK_NOVOL_PLUS_RETAIN"
    assert payload["default_research_profile_alias"] == "NOVOL25_RETAIN"
    assert payload["comparison_profile"] == "BASELINE_R4"
    assert payload["status"] == "NOT_COMPUTED"
    assert payload["reason"] == "no_computed_research_default_found"
    assert payload["expected_session"] == "2026-11-30"
    assert payload["legacy_brief_profile"] == "swing-growth-v3"
    assert payload["profiles"] is None
    assert payload["research_only"] is True
    assert payload["promotion"] == "owner_approved_research_default_2026_12_29"
    assert payload["historical_max_dd_25bps_pct"] == 26.07
    assert payload["historical_max_dd_25bps_excess_pp"] == 1.07
    assert payload["no_auto_execution"] is True
    log = (tmp_path / "data" / "daily-scan" / "premarket" / "premarket.log").read_text()
    assert '"default_research_profile":"GATE_RANK_NOVOL_PLUS_RETAIN"' in log
    assert '"promotion":"owner_approved_research_default_2026_12_29"' in log
    assert '"comparison_profile":"BASELINE_R4"' in log
    assert '"status":"NOT_COMPUTED"' in log


def _verified_schedule(root: Path) -> None:
    directory = root / "calendar-schedules" / "sha256"
    directory.mkdir(parents=True, exist_ok=True)
    start = date(2026, 11, 20)
    end = date(2026, 12, 3)
    sessions = []
    closures = []
    cursor = start
    while cursor <= end:
        if cursor.weekday() < 5:
            sessions.append({"trade_date": cursor.isoformat()})
        else:
            closures.append({"trade_date": cursor.isoformat(), "reason": "WEEKEND"})
        cursor += timedelta(days=1)
    value = {
        "as_of": "2026-11-20T00:00:00.000000Z",
        "covered_from": "2026-11-20",
        "covered_to": "2026-12-03",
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


def test_premarket_surfaces_latest_computed_research_default(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _market_data(repo, 0)
    scan_dir = tmp_path / "data" / "daily-scan"
    scan_dir.mkdir(parents=True)
    _verified_schedule(tmp_path / "data")
    computed = {
        "schema": "research-default-profile@v1",
        "status": "COMPUTED",
        "reason": None,
        "decision_session": "2026-11-30",
        "default_research_profile": "GATE_RANK_NOVOL_PLUS_RETAIN",
        "default_research_profile_alias": "NOVOL25_RETAIN",
        "primary_profile": "GATE_RANK_NOVOL_PLUS_RETAIN",
        "primary_profile_alias": "NOVOL25_RETAIN",
        "comparison_profile": "BASELINE_R4",
        "profile_order": ["GATE_RANK_NOVOL_PLUS_RETAIN", "BASELINE_R4"],
        "research_only": True,
        "promotion": "owner_approved_research_default_2026_12_29",
        "historical_max_dd_25bps_pct": 26.07,
        "historical_max_dd_25bps_excess_pp": 1.07,
        "historical_max_dd_ceiling_pct": 25.0,
        "no_auto_execution": True,
        "breadth_policy": "DISPLAY_ONLY_NO_EXPOSURE_CAP",
        "breadth_parity": "EXACT_DISCREPANCY_DOCUMENTED",
        "entry_sha256": "a" * 64,
        "profiles": {
            "GATE_RANK_NOVOL_PLUS_RETAIN": {
                "role": "PRIMARY_DEFAULT_RESEARCH",
                "symbols": ["AAA", "BBB"],
            },
            "BASELINE_R4": {
                "role": "COMPARISON_BASELINE",
                "symbols": ["AAA", "CCC"],
            },
        },
    }
    (scan_dir / "research-default-2026-11-30.json").write_text(
        json.dumps(computed), encoding="utf-8"
    )
    # A newer NOT_COMPUTED file, same-day COMPUTED, and future COMPUTED must
    # never leak into or hide the latest pre-session COMPUTED artifact.
    (scan_dir / "research-default-2026-12-01.json").write_text(
        json.dumps(
            {
                **computed,
                "decision_session": "2026-12-01",
                "entry_sha256": "b" * 64,
                "profiles": {"GATE_RANK_NOVOL_PLUS_RETAIN": {"symbols": ["SAME"]}},
            }
        ),
        encoding="utf-8",
    )
    (scan_dir / "research-default-2026-12-02.json").write_text(
        json.dumps(
            {
                **computed,
                "decision_session": "2026-12-02",
                "entry_sha256": "c" * 64,
                "profiles": {"GATE_RANK_NOVOL_PLUS_RETAIN": {"symbols": ["FUTURE"]}},
            }
        ),
        encoding="utf-8",
    )
    (scan_dir / "research-default-2026-11-30-not-computed.json").write_text(
        json.dumps({"schema": "research-default-profile@v1", "status": "NOT_COMPUTED"}),
        encoding="utf-8",
    )

    result = _run(repo, tmp_path)

    assert result.returncode == 0, result.stderr
    payload = json.loads(
        (scan_dir / "premarket" / "research-default-2026-12-01.json").read_text()
    )
    assert payload["status"] == "COMPUTED"
    assert payload["decision_session"] == "2026-11-30"
    assert payload["source_artifact"] == "research-default-2026-11-30.json"
    assert payload["legacy_brief_profile"] == "swing-growth-v3"
    assert payload["profiles"]["GATE_RANK_NOVOL_PLUS_RETAIN"]["symbols"] == [
        "AAA",
        "BBB",
    ]
    assert payload["profiles"]["BASELINE_R4"]["symbols"] == ["AAA", "CCC"]


def test_premarket_returns_not_computed_when_only_future_or_same_day_exist(
    tmp_path: Path,
) -> None:
    repo = _repo(tmp_path)
    _market_data(repo, 0)
    scan_dir = tmp_path / "data" / "daily-scan"
    scan_dir.mkdir(parents=True)
    _verified_schedule(tmp_path / "data")
    for session in ("2026-12-01", "2026-12-02"):
        (scan_dir / f"research-default-{session}.json").write_text(
            json.dumps(
                {
                    "schema": "research-default-profile@v1",
                    "status": "COMPUTED",
                    "decision_session": session,
                    "profiles": {
                        "GATE_RANK_NOVOL_PLUS_RETAIN": {"symbols": ["LEAK"]},
                        "BASELINE_R4": {"symbols": ["LEAK"]},
                    },
                }
            ),
            encoding="utf-8",
        )

    result = _run(repo, tmp_path)

    assert result.returncode == 0, result.stderr
    payload = json.loads(
        (scan_dir / "premarket" / "research-default-2026-12-01.json").read_text()
    )
    assert payload["status"] == "NOT_COMPUTED"
    assert payload["reason"] == "no_computed_research_default_found"
    assert payload["decision_session"] is None
    assert payload["profiles"] is None
