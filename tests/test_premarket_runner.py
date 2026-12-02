"""The pre-market wrapper maps a closed day to a successful systemd decision."""

from __future__ import annotations

import os
import shutil
import subprocess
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
        "SWING_DESKTOP_CONFIG_DIR": str(tmp_path / "config"),
        "SWING_DATE_OVERRIDE": "2026-12-01",
        "SWING_ENSURE_ENVIRONMENT": "1",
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
    assert not (tmp_path / "data" / "daily-scan" / "desktop").exists()


def test_closed_day_exit_four_is_a_successful_decision(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _market_data(repo, 4)
    result = _run(repo, tmp_path)
    assert result.returncode == 0, result.stderr
    args = (tmp_path / "data" / "args.txt").read_text().splitlines()
    assert args[:2] == ["premarket-brief", "--storage-root"]
    assert "--for-session" in args
    assert "2026-12-01" in args


def test_wrapper_creates_an_owner_only_desktop_directory(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    path = repo / ".venv" / "bin" / "market-data"
    path.write_text(
        "#!/usr/bin/env bash\n"
        'mode=$(stat -c %a "$SWING_STORAGE_ROOT/daily-scan/desktop")\n'
        'if [ "$mode" != "700" ]; then exit 9; fi\n'
        "exit 0\n"
    )
    path.chmod(0o755)
    result = _run(repo, tmp_path)
    assert result.returncode == 0, result.stderr
    assert (
        tmp_path / "data" / "daily-scan" / "desktop"
    ).stat().st_mode & 0o777 == 0o700


def test_blocked_day_propagates_exit_three(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    _market_data(repo, 3)
    result = _run(repo, tmp_path)
    assert result.returncode == 3
    log = (tmp_path / "data" / "daily-scan" / "desktop" / "premarket.log").read_text()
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
