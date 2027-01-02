# ruff: noqa: S101
from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
DOCKERFILE = REPO_ROOT / "web" / "Dockerfile"
COMPOSE = REPO_ROOT / "web" / "docker-compose.yml"
DOCKERIGNORE = REPO_ROOT / ".dockerignore"

EXPECTED_RESEARCH_ARTIFACTS = {
    "research/comparisons.jsonl",
    "research/rotation_challenger/historical_membership_notices.csv",
    "research/rotation_challenger/nifty500_legacy_timestamp_calendar_audit.json",
    "research/rotation_challenger/universe_sources.json",
    "research/rotation_challenger/historical_quote_announced_exit.json",
    "research/rotation_challenger/membership_quote_coverage.csv",
    "research/rotation_challenger/nifty500_retained_roster_bar_recovery.json",
    "research/rotation_challenger/nifty500_membership_successor_replay.json",
    "research/rotation_challenger/delivery_abbreviated_actions_v1.json",
    "research/rotation_challenger/delivery_april_replay_v1.json",
}


def test_dockerfile_copies_exact_required_engine_artifacts() -> None:
    text = DOCKERFILE.read_text(encoding="utf-8")
    copy_sources: list[str] = []
    for line in text.splitlines():
        match = re.match(r"^COPY\s+(?:--from=\S+\s+)?(\S+)(?:\s+(\S+))?$", line.strip())
        if not match:
            continue
        sources = match.group(1)
        if "--from=" in line:
            continue
        copy_sources.append(sources)

    assert "research/rotation_challenger/*.py" in copy_sources
    assert "scripts/replay_shared.py" in copy_sources
    assert "src/swing_trading_ai_assistant" in copy_sources
    research_explicit = {
        source
        for source in copy_sources
        if source.startswith("research/") and not source.endswith("*.py")
    }
    assert research_explicit == EXPECTED_RESEARCH_ARTIFACTS
    for source in EXPECTED_RESEARCH_ARTIFACTS:
        path = REPO_ROOT / source
        assert path.is_file(), source
        assert path.stat().st_size > 0, source
    rotation_py = REPO_ROOT / "research" / "rotation_challenger"
    assert list(rotation_py.glob("*.py"))
    assert (REPO_ROOT / "scripts" / "replay_shared.py").is_file()
    assert (REPO_ROOT / "src" / "swing_trading_ai_assistant").is_dir()

    assert "SWING_WEB_LOCAL_BACKTEST_ENGINE_ROOT=/app/engine" in text
    assert "TMPDIR=/tmp" in text
    assert "mkdir -p /cache/local-engine" in text
    assert "chmod 700 /cache/local-engine" in text
    assert "USER swing" in text
    assert "web/frontend/package.json" in text
    assert "web/requirements.lock" in text
    assert 'ENTRYPOINT ["sh", "/app/docker/entrypoint.sh"]' in text


def test_dockerignore_excludes_private_and_build_junk_not_engine_sources() -> None:
    lines = {
        line.strip()
        for line in DOCKERIGNORE.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    }
    for required in (
        ".git",
        "**/.venv",
        "**/.env",
        ".env",
        "**/node_modules",
        "**/__pycache__",
        "web/frontend/dist",
        "web/staticfiles",
    ):
        assert required in lines, required
    for forbidden in (
        "src",
        "src/",
        "research",
        "research/",
        "scripts",
        "web/frontend",
    ):
        assert forbidden not in lines, forbidden


def test_compose_isolates_local_engine_mounts_to_worker_only() -> None:
    text = COMPOSE.read_text(encoding="utf-8")
    assert text.count("context: ..") == 2
    assert text.count("dockerfile: web/Dockerfile") == 2
    web_section, remainder = text.split("\n  worker:\n", 1)
    worker_section, volumes_section = remainder.split("\nvolumes:\n", 1)
    for marker in (
        "SWING_WEB_LOCAL_BACKTEST_ENABLED: ${SWING_WEB_LOCAL_BACKTEST_ENABLED:-0}",
        "SWING_WEB_LOCAL_BACKTEST_DATA_ROOT: /data/local-engine",
        "SWING_WEB_LOCAL_BACKTEST_ENGINE_ROOT: /app/engine",
        "SWING_WEB_LOCAL_BACKTEST_CACHE_DIR: /cache/local-engine",
        "${SWING_WEB_LOCAL_BACKTEST_HOST_DATA_DIR:-./fixtures/research}:/data/local-engine:ro",
        "local_engine_context_cache:/cache/local-engine",
    ):
        assert marker in worker_section, marker
        assert marker not in web_section, marker
    assert "  local_engine_context_cache:" in volumes_section
    assert "read_only: true" in web_section
    assert "read_only: true" in worker_section
    assert "no-new-privileges:true" in worker_section
    assert "- ALL" in worker_section
    assert "tmpfs:\n      - /tmp:size=512m" in worker_section
