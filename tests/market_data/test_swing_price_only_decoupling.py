"""Plan 95 guardrail: the swing segment consumes price-derived inputs only.

Frozen swing modules must never import fundamentals-bearing modules, and the
scan may request only the CURRENT_STRUCTURE (market-structure) question from
the current-stock research subsystem. Long-term fundamentals live in a
separate segment (docs/prd/2026-12-11-long-term-investment-segment-prd.md).
"""

from __future__ import annotations

import ast
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_ROOT = REPO_ROOT / "src"

SWING_FILES = [
    "src/swing_trading_ai_assistant/market_data/signal_decisions_scan_v3.py",
    "src/swing_trading_ai_assistant/market_data/signal_decisions_v3.py",
    "src/swing_trading_ai_assistant/market_data/swing_analysis.py",
    "src/swing_trading_ai_assistant/market_data/premarket_brief.py",
    "src/swing_trading_ai_assistant/market_data/paper_tracking.py",
    "src/swing_trading_ai_assistant/market_data/staged_paper.py",
    "src/swing_trading_ai_assistant/portfolio/heat.py",
    "scripts/pass_report.py",
]

FORBIDDEN_PREFIXES = (
    "swing_trading_ai_assistant.fundamentals",
    "swing_trading_ai_assistant.market_data.fundamentals",
    "swing_trading_ai_assistant.market_data.financial_results",
)
FORBIDDEN_EXACT = {
    "swing_trading_ai_assistant.market_data.current_stock_research",
}


def _package_parts(path: Path) -> list[str]:
    try:
        relative = path.relative_to(SRC_ROOT)
    except ValueError:
        return []
    parts = list(relative.parts)
    if parts[-1] == "__init__.py":
        return parts[:-1]
    return parts[:-1]


def _resolve_imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    package = _package_parts(path)
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = (
                    package[: len(package) - (node.level - 1)]
                    if node.level > 1
                    else package
                )
                parts = [*base, *(node.module.split(".") if node.module else [])]
                imported.add(".".join(parts))
            elif node.module:
                imported.add(node.module)
    return imported


def test_swing_modules_never_import_fundamentals() -> None:
    offenders: dict[str, list[str]] = {}
    for relative in SWING_FILES:
        path = REPO_ROOT / relative
        assert path.is_file(), relative
        bad = sorted(
            name
            for name in _resolve_imports(path)
            if name in FORBIDDEN_EXACT
            or any(
                name == prefix or name.startswith(f"{prefix}.")
                for prefix in FORBIDDEN_PREFIXES
            )
        )
        if bad:
            offenders[relative] = bad
    assert offenders == {}


def test_scan_requests_only_current_structure_question() -> None:
    scan_path = (
        REPO_ROOT
        / "src/swing_trading_ai_assistant/market_data/signal_decisions_scan_v3.py"
    )
    tree = ast.parse(scan_path.read_text(encoding="utf-8"), filename=str(scan_path))
    questions: list[object] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name) and func.id == "research_current_stock_v2":
            keyword = next((k for k in node.keywords if k.arg == "question"), None)
            assert keyword is not None, "research_current_stock_v2 call lacks question="
            questions.append(
                keyword.value.value if isinstance(keyword.value, ast.Constant) else None
            )
    assert questions, "expected at least one research_current_stock_v2 call in scan"
    assert all(q == "CURRENT_STRUCTURE" for q in questions), questions
