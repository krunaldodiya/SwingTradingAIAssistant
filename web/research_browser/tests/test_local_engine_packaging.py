# ruff: noqa: S101
from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
DOCKERFILE = REPO_ROOT / "web" / "Dockerfile"
COMPOSE = REPO_ROOT / "web" / "docker-compose.yml"
DOCKERIGNORE = REPO_ROOT / ".dockerignore"
ENGINE_ROOT = REPO_ROOT / "research" / "rotation_challenger"
PORTFOLIO_RESEARCH = ENGINE_ROOT / "portfolio_research.py"

EXPECTED_RESEARCH_ARTIFACTS = {
    "research/comparisons.jsonl",
    "research/rotation_challenger/historical_membership_notices.csv",
    "research/rotation_challenger/nifty500_legacy_timestamp_calendar_audit.json",
    "research/rotation_challenger/universe_sources.json",
    "research/rotation_challenger/historical_quote_announced_exit.json",
    "research/rotation_challenger/historical_quote_recovery.json",
    "research/rotation_challenger/membership_quote_coverage.csv",
    "research/rotation_challenger/membership_sensitivity.json",
    "research/rotation_challenger/nifty500_buffered_cost_audit.json",
    "research/rotation_challenger/nifty500_retained_roster_bar_recovery.json",
    "research/rotation_challenger/nifty500_membership_successor_replay.json",
    "research/rotation_challenger/delivery_abbreviated_actions_v1.json",
    "research/rotation_challenger/delivery_april_replay_v1.json",
}


def _docker_copy_map() -> dict[str, str]:
    copies: dict[str, str] = {}
    for line in DOCKERFILE.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^COPY\s+(--from=\S+\s+)?(\S+)\s+(\S+)$", line.strip())
        if not match or match.group(1):
            continue
        copies[match.group(2)] = match.group(3)
    return copies


def _relative_repo_artifact(path: Path) -> str:
    resolved = path.resolve()
    try:
        return resolved.relative_to(REPO_ROOT).as_posix()
    except ValueError:
        raise AssertionError("artifact resolves outside repository root") from None


def _assert_packaged_repo_artifacts(artifacts: set[str]) -> None:
    copies = _docker_copy_map()
    for source in sorted(artifacts):
        assert source.startswith("research/"), source
        path = REPO_ROOT / source
        assert path.is_file(), source
        assert path.stat().st_size > 0, source
        assert source in EXPECTED_RESEARCH_ARTIFACTS, source
        assert copies.get(source) == f"/app/engine/{source}", source


def _string_literals(node: ast.AST) -> list[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, ast.IfExp):
        return _string_literals(node.body) + _string_literals(node.orelse)
    return []


def _path_name_literals(node: ast.AST, prefix_values: list[str]) -> list[str]:
    literals = _string_literals(node)
    if literals:
        return literals
    if isinstance(node, ast.JoinedStr):
        parts: list[str] = []
        for value in node.values:
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                parts.append(value.value)
            elif (
                isinstance(value, ast.FormattedValue)
                and isinstance(value.value, ast.Name)
                and value.value.id == "prefix"
                and prefix_values
            ):
                parts.append("\x00PREFIX\x00")
            else:
                return []
        template = "".join(parts)
        return [template.replace("\x00PREFIX\x00", prefix) for prefix in prefix_values]
    return []


def _study_here_path_literals(node: ast.AST, prefix_values: list[str]) -> list[str]:
    if not isinstance(node, ast.BinOp) or not isinstance(node.op, ast.Div):
        return []
    left = node.left
    if not (isinstance(left, ast.Attribute) and left.attr == "HERE"):
        return []
    return _path_name_literals(node.right, prefix_values)


def _historical_quote_recovery_read_artifacts() -> tuple[set[str], set[str]]:  # noqa: C901
    """Return read and write relative artifact sets for the recovery function.

    Covers ``portfolio_research.run_historical_quote_recovery`` (lines
    22437-22493, 22501-22510, 22810-22813, 22839-22841, 23113-23115,
    23152-23172 in the frozen source): literal/ternary ``study.HERE / ...``
    reads through ``read_text``, ``read_bytes`` and ``open`` including both
    branches of the line-22490 ternary and the resolved ``prefix`` f-string
    reads; write-only expressions are excluded.
    """
    source = PORTFOLIO_RESEARCH.read_text(encoding="utf-8")
    tree = ast.parse(source)
    function = next(
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and node.name == "run_historical_quote_recovery"
    )
    prefix_values: list[str] = []
    for statement in function.body:
        if (
            isinstance(statement, ast.Assign)
            and len(statement.targets) == 1
            and isinstance(statement.targets[0], ast.Name)
            and statement.targets[0].id == "prefix"
        ):
            prefix_values = _string_literals(statement.value)
    path_bindings: dict[str, list[str]] = {}
    for node in ast.walk(function):
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            if isinstance(target, ast.Name):
                literals = _study_here_path_literals(node.value, prefix_values)
                if literals:
                    path_bindings[target.id] = literals
        elif (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.value is not None
        ):
            literals = _study_here_path_literals(node.value, prefix_values)
            if literals:
                path_bindings[node.target.id] = literals
    read_names: set[str] = set()
    write_names: set[str] = set()
    for node in ast.walk(function):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        method = node.func.attr
        receiver = node.func.value
        if method in {"write_text", "write_bytes"}:
            if isinstance(receiver, ast.Name) and receiver.id in path_bindings:
                write_names.update(path_bindings[receiver.id])
            else:
                write_names.update(_study_here_path_literals(receiver, prefix_values))
            continue
        if method not in {"open", "read_text", "read_bytes"}:
            continue
        if (
            method == "open"
            and node.args
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
            and any(flag in node.args[0].value for flag in ("w", "a", "x", "+"))
        ):
            continue
        if any(
            keyword.arg == "mode"
            and isinstance(keyword.value, ast.Constant)
            and isinstance(keyword.value.value, str)
            and any(flag in keyword.value.value for flag in ("w", "a", "x", "+"))
            for keyword in node.keywords
        ):
            continue
        if isinstance(receiver, ast.Name) and receiver.id in path_bindings:
            read_names.update(path_bindings[receiver.id])
        else:
            read_names.update(_study_here_path_literals(receiver, prefix_values))
    reads = {f"research/rotation_challenger/{name}" for name in read_names}
    writes = {f"research/rotation_challenger/{name}" for name in write_names}
    return reads, writes


def _live_module_constant_repo_artifacts(monkeypatch: Any) -> set[str]:
    for path in (REPO_ROOT / "src", ENGINE_ROOT, REPO_ROOT):
        monkeypatch.syspath_prepend(str(path))
    import delivery_notice_supplement  # noqa: PLC0415
    import delivery_split_controls  # noqa: PLC0415
    import selective_corrected_comparison  # noqa: PLC0415
    import study  # noqa: PLC0415

    assert study.HERE.resolve() == ENGINE_ROOT.resolve()
    assert isinstance(study.META, dict)
    paths = (
        study.HERE.parent / "comparisons.jsonl",
        delivery_notice_supplement.COVER,
        delivery_notice_supplement.COVER.with_name("universe_sources.json"),
        selective_corrected_comparison.PARITY,
        delivery_split_controls.AUDIT,
    )
    return {_relative_repo_artifact(path) for path in paths}


def test_dockerfile_copies_exact_required_engine_artifacts() -> None:
    text = DOCKERFILE.read_text(encoding="utf-8")
    copies = _docker_copy_map()
    copy_sources = set(copies)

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
    _assert_packaged_repo_artifacts(EXPECTED_RESEARCH_ARTIFACTS)
    rotation_py = ENGINE_ROOT
    assert list(rotation_py.glob("*.py"))
    assert (REPO_ROOT / "scripts" / "replay_shared.py").is_file()
    assert (REPO_ROOT / "src" / "swing_trading_ai_assistant").is_dir()
    assert (
        copies["research/rotation_challenger/*.py"]
        == "/app/engine/research/rotation_challenger/"
    )
    assert copies["scripts/replay_shared.py"] == "/app/engine/scripts/replay_shared.py"
    assert (
        copies["src/swing_trading_ai_assistant"]
        == "/app/engine/src/swing_trading_ai_assistant"
    )

    assert "SWING_WEB_LOCAL_BACKTEST_ENGINE_ROOT=/app/engine" in text
    assert "TMPDIR=/tmp" in text
    assert "mkdir -p /cache/local-engine" in text
    assert "chmod 700 /cache/local-engine" in text
    assert "USER swing" in text
    assert "web/frontend/package.json" in text
    assert "web/requirements.lock" in text
    assert 'ENTRYPOINT ["sh", "/app/docker/entrypoint.sh"]' in text


def test_context_read_artifacts_match_live_constants_and_read_literals(
    monkeypatch: Any,
) -> None:
    live_artifacts = _live_module_constant_repo_artifacts(monkeypatch)
    read_artifacts, _write_artifacts = _historical_quote_recovery_read_artifacts()
    assert "research/rotation_challenger/historical_quote_recovery.json" in (
        read_artifacts
    )
    assert "research/rotation_challenger/membership_sensitivity.json" in read_artifacts
    assert "research/rotation_challenger/nifty500_buffered_cost_audit.json" in (
        read_artifacts
    )
    for write_only in (
        "research/rotation_challenger/current_backtest_summary.csv",
        "research/rotation_challenger/nifty500_corrected_monthly_nav.csv",
    ):
        assert write_only not in read_artifacts
    required = live_artifacts | read_artifacts
    assert "research/rotation_challenger/historical_quote_recovery.json" in required
    assert live_artifacts == {
        "research/comparisons.jsonl",
        "research/rotation_challenger/universe_sources.json",
        "research/rotation_challenger/nifty500_membership_successor_replay.json",
        "research/rotation_challenger/delivery_april_replay_v1.json",
        "research/rotation_challenger/delivery_abbreviated_actions_v1.json",
    }
    assert read_artifacts == {
        "research/rotation_challenger/historical_membership_notices.csv",
        "research/rotation_challenger/historical_quote_recovery.json",
        "research/rotation_challenger/membership_quote_coverage.csv",
        "research/rotation_challenger/membership_sensitivity.json",
        "research/rotation_challenger/historical_quote_announced_exit.json",
        "research/rotation_challenger/nifty500_buffered_cost_audit.json",
    }
    _assert_packaged_repo_artifacts(required)


def test_private_tri_evidence_is_not_copied_into_image() -> None:
    text = DOCKERFILE.read_text(encoding="utf-8")
    copy_sources = set(_docker_copy_map())
    for name in ("official_nifty500_tri.json", "official_nifty500_price.json"):
        relative = f"research/rotation_challenger/{name}"
        assert relative not in EXPECTED_RESEARCH_ARTIFACTS
        assert relative not in copy_sources
        assert not any(name in source for source in copy_sources)
        assert name not in text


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
