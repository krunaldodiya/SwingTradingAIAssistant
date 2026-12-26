"""The installer check treats capture head start as optional and premarket as active."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "scripts" / "install_research_schedule.sh"
_TEMPLATE_DIR = Path(__file__).parents[1] / "scripts" / "systemd"
_UNITS = (
    "swing-calendar-preopen.service",
    "swing-calendar-preopen.timer",
    "swing-premarket.service",
    "swing-premarket.timer",
    "swing-daily-scan.service",
    "swing-daily-scan.timer",
    "research-ledger-sync.service",
    "research-ledger-sync.timer",
    "swing-data-backup.service",
    "swing-data-backup.timer",
)


def _owner_attestation_path(tmp_path: Path) -> Path:
    return (
        tmp_path
        / "cache"
        / "swing-trading-ai-assistant"
        / "tmp"
        / "private"
        / "rotation4-owner-attestation.json"
    )


def _render(
    template: Path, tmp_path: Path, *, owner_attestation: str | Path | None = None
) -> str:
    """Render a unit with the same values the installer resolves from env."""
    text = template.read_text()
    replacements = {
        "@REPO@": str(SCRIPT.parents[1]),
        "@STORE@": str(tmp_path / "data"),
        "@LEDGER@": str(tmp_path / "ledger"),
        "@LOGDIR@": str(tmp_path / "rclone"),
        "@PROJECT@": "swing-trading",
        "@CONFIG@": "dev",
        "@RESEARCH_CONFIG@": str(tmp_path / "config" / "swing-research"),
        "@BACKUP_CONFIG@": "dev_backup",
        "@RCLONE@": "/usr/bin/true",
        "@OWNER_ATTESTATION@": str(
            owner_attestation
            if owner_attestation is not None
            else _owner_attestation_path(tmp_path)
        ),
    }
    for placeholder, value in replacements.items():
        text = text.replace(placeholder, value)
    return text


def _env(
    tmp_path: Path,
    *,
    premarket_enabled: bool = True,
    scan_enabled: bool = True,
    sync_enabled: bool = True,
    backup_enabled: bool = True,
    missing: str | None = None,
    stale: str | None = None,
    owner_attestation: str | Path | None = None,
) -> dict[str, str]:
    units = tmp_path / "config" / "systemd" / "user"
    units.mkdir(parents=True, exist_ok=True)
    for name in _UNITS:
        if name == missing:
            continue
        rendered = _render(
            _TEMPLATE_DIR / name,
            tmp_path,
            owner_attestation=owner_attestation,
        )
        if name == stale:
            rendered = rendered.replace(str(SCRIPT.parents[1]), "/old/moved/checkout")
        (units / name).write_text(rendered)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    systemctl = bin_dir / "systemctl"
    systemctl.write_text(
        "#!/usr/bin/env bash\n"
        'case "$*" in\n'
        '  *"is-enabled swing-premarket.timer"*)\n'
        f"    exit {0 if premarket_enabled else 1} ;;\n"
        '  *"is-enabled swing-daily-scan.timer"*)\n'
        f"    exit {0 if scan_enabled else 1} ;;\n"
        '  *"is-enabled research-ledger-sync.timer"*)\n'
        f"    exit {0 if sync_enabled else 1} ;;\n"
        '  *"is-enabled swing-data-backup.timer"*)\n'
        f"    exit {0 if backup_enabled else 1} ;;\n"
        "  *) exit 0 ;;\n"
        "esac\n"
    )
    systemctl.chmod(0o755)
    env = os.environ | {
        "HOME": str(tmp_path / "home"),
        "XDG_CACHE_HOME": str(tmp_path / "cache"),
        "XDG_CONFIG_HOME": str(tmp_path / "config"),
        "SWING_STORAGE_ROOT": str(tmp_path / "data"),
        "SWING_RESEARCH_CONFIG_DIR": str(tmp_path / "config" / "swing-research"),
        "SWING_LEDGER_ROOT": str(tmp_path / "ledger"),
        "SWING_SYNC_LOG_DIR": str(tmp_path / "rclone"),
        "SWING_DOPPLER_PROJECT": "swing-trading",
        "SWING_DOPPLER_CONFIG": "dev",
        "SWING_BACKUP_DOPPLER_CONFIG": "dev_backup",
        "SWING_RCLONE_BIN": "/usr/bin/true",
        "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}",
    }
    if owner_attestation is not None:
        env["SWING_OWNER_ATTESTATION"] = str(owner_attestation)
    return env


def _run(env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - trusted repository test script
        [str(SCRIPT), "--check"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_check_accepts_the_active_research_timers(tmp_path: Path) -> None:
    result = _run(_env(tmp_path))

    assert result.returncode == 0, result.stderr
    assert "enabled: swing-premarket.timer" in result.stdout
    assert "enabled: swing-daily-scan.timer" in result.stdout


def test_check_fails_without_the_premarket_timer(tmp_path: Path) -> None:
    result = _run(_env(tmp_path, premarket_enabled=False))

    assert result.returncode == 1
    assert "MISSING: swing-premarket.timer" in result.stderr


def test_check_still_fails_without_the_required_scan_timer(tmp_path: Path) -> None:
    result = _run(_env(tmp_path, scan_enabled=False))

    assert result.returncode == 1
    assert "MISSING: swing-daily-scan.timer" in result.stderr


def test_check_still_fails_without_the_required_backup_timer(tmp_path: Path) -> None:
    result = _run(_env(tmp_path, backup_enabled=False))

    assert result.returncode == 1
    assert "MISSING: swing-data-backup.timer" in result.stderr


def test_check_requires_the_backup_unit_files(tmp_path: Path) -> None:
    result = _run(
        _env(
            tmp_path,
            missing="swing-data-backup.service",
        )
    )

    assert result.returncode == 1
    assert "MISSING: swing-data-backup.service" in result.stderr


def test_check_reports_units_left_behind_by_a_moved_checkout(tmp_path: Path) -> None:
    """A unit whose absolute paths name another checkout is stale, not installed."""
    result = _run(_env(tmp_path, stale="swing-daily-scan.service"))

    assert result.returncode == 1
    assert "STALE: swing-daily-scan.service" in result.stderr


def test_check_renders_the_resolved_rclone_path(tmp_path: Path) -> None:
    """A fresh install must not assume rclone lives at /usr/bin."""
    result = _run(_env(tmp_path))

    assert result.returncode == 0, result.stderr
    unit = (
        tmp_path / "config" / "systemd" / "user" / "research-ledger-sync.service"
    ).read_text()
    assert "ExecStart=/usr/bin/true copy" in unit
    assert "/usr/bin/rclone" not in unit


def test_check_fails_without_an_executable_rclone(tmp_path: Path) -> None:
    env = _env(tmp_path)
    env["SWING_RCLONE_BIN"] = str(tmp_path / "missing-rclone")

    result = _run(env)

    assert result.returncode == 3
    assert "rclone is not executable" in result.stderr


def test_check_rejects_a_directory_as_rclone(tmp_path: Path) -> None:
    env = _env(tmp_path)
    env["SWING_RCLONE_BIN"] = str(tmp_path)

    result = _run(env)

    assert result.returncode == 3
    assert "rclone is not executable" in result.stderr


def test_check_rejects_a_relative_rclone_path(tmp_path: Path) -> None:
    env = _env(tmp_path)
    env["SWING_RCLONE_BIN"] = os.path.relpath(SCRIPT, Path.cwd())

    result = _run(env)

    assert result.returncode == 3
    assert "rclone path must be absolute" in result.stderr


def test_check_rejects_unsupported_rclone_characters(tmp_path: Path) -> None:
    env = _env(tmp_path)
    rclone = tmp_path / "rclone&bad"
    rclone.write_text("#!/usr/bin/env bash\nexit 0\n")
    rclone.chmod(0o755)
    env["SWING_RCLONE_BIN"] = str(rclone)

    result = _run(env)

    assert result.returncode == 3
    assert "unsupported characters" in result.stderr


def test_default_daily_research_schedule(tmp_path: Path) -> None:
    units = SCRIPT.parent / "systemd"
    for job in ("swing-daily-scan", "swing-premarket"):
        unit = _render(units / f"{job}.service", tmp_path)
        assert not any("SWING_DAILY_PAPER=" in line for line in unit.splitlines())
        assert not any(
            "daily_delivery_simulation" in line for line in unit.splitlines()
        )
    daily = _render(units / "swing-daily-scan.service", tmp_path).splitlines()
    assert "Environment=SWING_ROTATION4_REVIEW=1" in daily
    assert "Environment=SWING_ROTATION4_ADMIT_RECOVERED_REFERENCE=1" in daily
    assert (
        f"Environment=SWING_OWNER_ATTESTATION={_owner_attestation_path(tmp_path)}"
        in daily
    )
    timer = _render(units / "swing-daily-scan.timer", tmp_path)
    assert "Run the daily after-close Nifty 500 research pass at 16:45 IST" in timer
    assert "Nifty 200" not in timer
    calendar = _render(units / "swing-calendar-preopen.service", tmp_path)
    assert f'--storage-root "{tmp_path / "data"}" --preopen-only' in calendar
    result = _run(_env(tmp_path, missing="swing-calendar-preopen.timer"))
    assert result.returncode != 0
    assert "MISSING: swing-calendar-preopen.timer" in result.stderr


def test_installer_renders_owner_attestation_override(tmp_path: Path) -> None:
    override = tmp_path / "private" / "custom-owner-attestation.json"
    env = _env(tmp_path, owner_attestation=override)
    result = _run(env)
    assert result.returncode == 0, result.stderr
    unit = (
        tmp_path / "config" / "systemd" / "user" / "swing-daily-scan.service"
    ).read_text()
    assert f"Environment=SWING_OWNER_ATTESTATION={override}" in unit.splitlines()
    assert "Environment=SWING_DAILY_PAPER=" not in unit


def test_installer_rejects_unsafe_owner_attestation_path(tmp_path: Path) -> None:
    env = _env(tmp_path)
    env["SWING_OWNER_ATTESTATION"] = str(tmp_path / "bad|attestation.json")
    result = _run(env)
    assert result.returncode == 3
    assert "owner attestation path contains unsupported characters" in result.stderr


def test_calendar_covers_weekends_without_extra_premarket_reports(
    tmp_path: Path,
) -> None:
    for unit, cadence in (
        ("swing-calendar-preopen", "*-*-* 08:15:00 Asia/Kolkata"),
        ("swing-premarket", "Mon..Fri *-*-* 08:30:00 Asia/Kolkata"),
    ):
        timer = _render(_TEMPLATE_DIR / f"{unit}.timer", tmp_path)
        assert [
            line for line in timer.splitlines() if line.startswith("OnCalendar=")
        ] == [f"OnCalendar={cadence}"]
        assert f"Unit={unit}.service" in timer.splitlines()
    assert (
        "Persistent=false"
        in _render(
            _TEMPLATE_DIR / "swing-calendar-preopen.timer", tmp_path
        ).splitlines()
    )


def test_installer_rejects_relative_owner_attestation_path(tmp_path: Path) -> None:
    env = _env(tmp_path)
    env["SWING_OWNER_ATTESTATION"] = "relative/owner-attestation.json"
    result = _run(env)
    assert result.returncode == 3
    assert "owner attestation path must be absolute" in result.stderr


def test_refresh_renders_units_atomically_without_enabling_or_starting(
    tmp_path: Path,
) -> None:
    config = tmp_path / "config"
    units = config / "systemd" / "user"
    units.mkdir(parents=True)
    (units / "swing-daily-scan.service").write_text("OLD\n")
    owner = tmp_path / "private" / "owner-attestation.json"
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log = tmp_path / "systemctl.log"
    systemctl = bin_dir / "systemctl"
    systemctl.write_text(
        '#!/usr/bin/env bash\nprintf "%s\\n" "$*" >> "$SYSTEMCTL_LOG"\nexit 0\n'
    )
    systemctl.chmod(0o755)
    env = os.environ | {
        "HOME": str(tmp_path / "home"),
        "XDG_CONFIG_HOME": str(config),
        "XDG_CACHE_HOME": str(tmp_path / "cache"),
        "SWING_STORAGE_ROOT": str(tmp_path / "data"),
        "SWING_RESEARCH_CONFIG_DIR": str(config / "swing-research"),
        "SWING_LEDGER_ROOT": str(tmp_path / "ledger"),
        "SWING_SYNC_LOG_DIR": str(tmp_path / "rclone"),
        "SWING_DOPPLER_PROJECT": "swing-trading",
        "SWING_DOPPLER_CONFIG": "dev",
        "SWING_BACKUP_DOPPLER_CONFIG": "dev_backup",
        "SWING_RCLONE_BIN": "/usr/bin/true",
        "SWING_OWNER_ATTESTATION": str(owner),
        "SYSTEMCTL_LOG": str(log),
        "PATH": f"{bin_dir}:{os.environ.get('PATH', '')}",
    }
    result = subprocess.run(  # noqa: S603 - trusted repository test script
        [str(SCRIPT), "--refresh"], env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
    calls = log.read_text().splitlines()
    assert any(call == "--user daemon-reload" for call in calls)
    assert not any(
        word in call
        for call in calls
        for word in ("enable", "start", "restart", "--now")
    )
    daily = (units / "swing-daily-scan.service").read_text()
    assert "Environment=SWING_ROTATION4_REVIEW=1" in daily
    assert f"Environment=SWING_OWNER_ATTESTATION={owner}" in daily
    assert "OLD" not in daily
    assert not list(units.glob(".*"))
    for path in units.iterdir():
        assert path.stat().st_mode & 0o777 == 0o644


def test_installer_rejects_owner_attestation_inside_checkout(tmp_path: Path) -> None:
    repo = SCRIPT.parents[1]
    env = _env(tmp_path)
    env["SWING_OWNER_ATTESTATION"] = str(repo / "owner-attestation.json")
    result = _run(env)
    assert result.returncode == 3
    assert "owner attestation path must be outside the Git checkout" in result.stderr


@pytest.mark.parametrize("bad", ["semi;colon.json", "hash#.json", "paren(1).json"])
def test_installer_owner_attestation_positive_allowlist(
    tmp_path: Path, bad: str
) -> None:
    env = _env(tmp_path)
    env["SWING_OWNER_ATTESTATION"] = str(tmp_path / bad)
    result = _run(env)
    assert result.returncode == 3
    assert "owner attestation path contains unsupported characters" in result.stderr


def test_installer_rejects_owner_attestation_through_git_symlink(
    tmp_path: Path,
) -> None:
    other_git = tmp_path / "other-git"
    other_git.mkdir()
    (other_git / ".git").mkdir()
    link = tmp_path / "link"
    link.symlink_to(other_git, target_is_directory=True)
    env = _env(tmp_path)
    env["SWING_OWNER_ATTESTATION"] = str(link / "owner-attestation.json")
    result = _run(env)
    assert result.returncode == 3
    assert "owner attestation path must be outside the Git checkout" in result.stderr
