"""The pre-market wrapper maps a closed day to a successful systemd decision."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "scripts" / "premarket_brief.sh"


def _repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "scripts").mkdir(parents=True)
    (repo / ".venv" / "bin").mkdir(parents=True)
    shutil.copy2(SCRIPT, repo / "scripts" / "premarket_brief.sh")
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
    assert not (tmp_path / "data" / "daily-scan" / "premarket").exists()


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


def test_daily_projection_never_initializes_cash(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _market_data(repo, 0)
    (repo / ".venv/bin/python").symlink_to(sys.executable)
    worker = repo / "research/rotation_challenger/portfolio_research.py"
    worker.parent.mkdir(parents=True)
    worker.write_text("import sys\nprint(sys.argv[1])\n")
    store = tmp_path / "data"
    seed = store / "paper-observations-v1/rank-first-daily/inception.json"
    output = store / "daily-scan/rank-first-morning-2026-12-01.json"
    for command in ("--paper-morning", "--paper-confirm-no-orders"):
        assert _run(repo, tmp_path, SWING_DAILY_PAPER="1").returncode == 0
        assert output.read_text().strip() == command
        assert output.stat().st_mode & 0o077 == 0
        if command == "--paper-morning":
            assert not seed.exists()
            seed.parent.mkdir(parents=True)
            seed.write_text("{}")
    worker.write_text("raise SystemExit(3)\n")
    assert _run(repo, tmp_path, SWING_DAILY_PAPER="1").returncode == 3
    assert json.loads(output.read_text()) == {
        "status": "BLOCKED",
        "research_only": True,
        "confirmed_paper_limits": [],
    }
    assert not list(output.parent.glob(".morning-*"))


def test_shadow_watchlist_requires_prior_evidence_and_no_custody(
    tmp_path: Path,
) -> None:
    repo = _repo(tmp_path)
    _market_data(repo, 0)
    (repo / ".venv/bin/python").symlink_to(sys.executable)
    worker = repo / "research/rotation_challenger/portfolio_research.py"
    worker.parent.mkdir(parents=True)
    worker.write_text("import sys\nprint(sys.argv[1])\n")
    root = tmp_path / "data"
    daily = root / "paper-observations-v1/rank-first-daily"
    report = root / "daily-scan/rank-first-morning-2026-12-01.json"
    assert _run(repo, tmp_path, SWING_DAILY_PAPER="watchlist").returncode == 0
    assert not daily.exists() and not report.exists()
    (daily / "ranked-watchlists").mkdir(parents=True)
    assert _run(repo, tmp_path, SWING_DAILY_PAPER="watchlist").returncode == 0
    assert report.read_text().strip() == "--paper-morning"
    (daily / "inception.json").write_text("{}")
    assert _run(repo, tmp_path, SWING_DAILY_PAPER="watchlist").returncode == 78
    assert json.loads(report.read_text())["status"] == "BLOCKED"


def test_failed_primary_brief_cannot_leave_old_daily_limits(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _market_data(repo, 3)
    output = tmp_path / "data/daily-scan/rank-first-morning-2026-12-01.json"
    output.parent.mkdir(parents=True)
    output.write_text('{"confirmed_paper_limits":[{"shares":5}]}')
    previous = output.read_bytes()
    assert (
        _run(repo, tmp_path, SWING_DAILY_PAPER="1", SWING_DRY_RUN="1").returncode == 0
    )
    assert output.read_bytes() == previous
    assert _run(repo, tmp_path, SWING_DAILY_PAPER="1").returncode == 3
    assert json.loads(output.read_text()) == {
        "status": "BLOCKED",
        "research_only": True,
        "confirmed_paper_limits": [],
    }
    assert output.stat().st_mode & 0o077 == 0
    assert not list(output.parent.glob(".morning-*"))
