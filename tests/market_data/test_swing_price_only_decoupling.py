"""Plan 95 guardrail: the swing segment consumes price-derived inputs only.

Frozen swing modules must never import fundamentals-bearing modules, must not
use dynamic import mechanisms that could evade AST resolution, and the scan
may request only the CURRENT_STRUCTURE (market-structure) question from the
current-stock research subsystem. Long-term fundamentals live in a separate
segment (docs/prd/2026-12-11-long-term-investment-segment-prd.md).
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


def _imports_from_tree(tree: ast.AST, package: list[str]) -> set[str]:
    """All imported module names, alias-expanded for from-package forms."""
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base_parts = (
                    package[: len(package) - (node.level - 1)]
                    if node.level > 1
                    else package
                )
                base = ".".join(
                    [*base_parts, *(node.module.split(".") if node.module else [])]
                )
            else:
                base = node.module or ""
            if base:
                imported.add(base)
            for alias in node.names:
                imported.add(f"{base}.{alias.name}" if base else alias.name)
    return imported


def _forbidden_hits(imported: set[str]) -> set[str]:
    return {
        name
        for name in imported
        if name in FORBIDDEN_EXACT
        or any(
            name == prefix or name.startswith(f"{prefix}.")
            for prefix in FORBIDDEN_PREFIXES
        )
    }


def _dynamic_import_offenders(tree: ast.AST) -> list[str]:
    offenders: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name) and func.id in {"__import__", "eval", "exec"}:
            offenders.append(f"{func.id}@{node.lineno}")
        elif isinstance(func, ast.Attribute) and func.attr == "import_module":
            offenders.append(f"import_module@{node.lineno}")
    return offenders


def test_swing_modules_never_import_fundamentals() -> None:
    offenders: dict[str, list[str]] = {}
    for relative in SWING_FILES:
        path = REPO_ROOT / relative
        assert path.is_file(), relative
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        bad = sorted(_forbidden_hits(_imports_from_tree(tree, _package_parts(path))))
        dynamic = _dynamic_import_offenders(tree)
        if bad or dynamic:
            offenders[relative] = [*bad, *[f"<dynamic:{d}>" for d in dynamic]]
    assert offenders == {}


def test_resolver_catches_from_package_and_dynamic_forms() -> None:
    package = ["swing_trading_ai_assistant", "market_data"]
    snippets = [
        "from . import fundamentals\n",
        "from .. import fundamentals\n",
        "from swing_trading_ai_assistant import fundamentals\n",
        "from .fundamentals import load\n",
        "import swing_trading_ai_assistant.fundamentals.store\n",
        "from swing_trading_ai_assistant.market_data import financial_results\n",
        "from .current_stock_research import research_current_stock\n",
        "import importlib\nimportlib.import_module('x.y')\n",
        "__import__('swing_trading_ai_assistant.fundamentals')\n",
    ]
    for snippet in snippets:
        tree = ast.parse(snippet)
        hits = _forbidden_hits(_imports_from_tree(tree, package))
        dynamic = _dynamic_import_offenders(tree)
        assert hits or dynamic, snippet


def test_scan_requests_only_current_structure_question() -> None:
    scan_path = (
        REPO_ROOT
        / "src/swing_trading_ai_assistant/market_data/signal_decisions_scan_v3.py"
    )
    tree = ast.parse(scan_path.read_text(encoding="utf-8"), filename=str(scan_path))
    bound_names: set[str] = {"research_current_stock_v2"}
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.ImportFrom)
            and node.module
            and node.module.endswith("current_stock_research_v2")
        ):
            bound_names.update(alias.asname or alias.name for alias in node.names)
    questions: list[object] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        is_research_call = (isinstance(func, ast.Name) and func.id in bound_names) or (
            isinstance(func, ast.Attribute) and func.attr == "research_current_stock_v2"
        )
        if is_research_call:
            keyword = next((k for k in node.keywords if k.arg == "question"), None)
            assert keyword is not None, "research_current_stock_v2 call lacks question="
            questions.append(
                keyword.value.value if isinstance(keyword.value, ast.Constant) else None
            )
    assert questions, "expected at least one research_current_stock_v2 call in scan"
    assert all(q == "CURRENT_STRUCTURE" for q in questions), questions
