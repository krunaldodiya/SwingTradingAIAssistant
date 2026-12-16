"""Contract tests for the read-only MCP server tool registry."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from swing_trading_ai_assistant.mcp_server.tools import (
    MAX_OUTPUT_BYTES,
    ToolError,
    _run,
    call_tool,
    list_tools,
)


def _ok_runner(command: list[str], timeout: int) -> str:
    return json.dumps({"command": command, "timeout": timeout})


def _large_runner(command: list[str], timeout: int) -> str:
    return "x" * (MAX_OUTPUT_BYTES + 1)


def _failing_runner(command: list[str], timeout: int) -> str:
    raise ToolError("command exited with status 1")


def test_list_tools_returns_allowlist() -> None:
    tools = list_tools()
    names = {tool["name"] for tool in tools}
    assert names == {
        "research_current",
        "research_run_current",
        "scan",
        "swing_analysis",
        "research_tier",
        "levels",
        "portfolio_review",
        "portfolio_snapshot",
    }
    for tool in tools:
        assert tool["description"]
        assert tool["inputSchema"]["type"] == "object"


def test_unknown_tool_is_rejected() -> None:
    result = call_tool("does_not_exist", {})
    assert result["isError"] is True
    assert result["content"][0]["text"] == "unknown tool"


def test_missing_storage_root_is_rejected(tmp_path: Path) -> None:
    result = call_tool("research_current", {"symbol": "RELIANCE"})
    assert result["isError"] is True
    assert "storage_root" in result["content"][0]["text"]


def test_relative_storage_root_is_rejected(tmp_path: Path) -> None:
    result = call_tool(
        "research_current", {"symbol": "RELIANCE", "storage_root": "relative"}
    )
    assert result["isError"] is True
    assert "absolute" in result["content"][0]["text"]


def test_research_current_builds_exact_command(tmp_path: Path) -> None:
    result = call_tool(
        "research_current",
        {
            "symbol": "RELIANCE",
            "storage_root": str(tmp_path),
            "question": "PRICE_BEHAVIOR",
            "refresh": True,
        },
        runner=_ok_runner,
    )
    assert result["isError"] is False
    payload = json.loads(result["content"][0]["text"])
    assert payload["command"] == [
        "market-data",
        "research-current",
        "--symbol",
        "RELIANCE",
        "--storage-root",
        str(tmp_path),
        "--output",
        "json",
        "--question",
        "PRICE_BEHAVIOR",
        "--refresh",
    ]


def test_scan_defaults_to_nifty500(tmp_path: Path) -> None:
    result = call_tool("scan", {"storage_root": str(tmp_path)}, runner=_ok_runner)
    assert not result["isError"]
    assert json.loads(result["content"][0]["text"])["command"][-4:] == [
        "--provider",
        "nse-bhavcopy",
        "--output",
        "json",
    ]


def test_scan_builds_nifty200_command(tmp_path: Path) -> None:
    result = call_tool(
        "scan",
        {
            "storage_root": str(tmp_path),
            "universe": "nifty200",
            "refresh": True,
            "retain_decision_evidence": True,
        },
        runner=_ok_runner,
    )
    assert result["isError"] is False
    payload = json.loads(result["content"][0]["text"])
    assert payload["command"] == [
        "signal-decisions",
        "scan",
        "--storage-root",
        str(tmp_path),
        "--nifty200",
        "--refresh",
        "--retain-decision-evidence",
        "--provider",
        "nse-bhavcopy",
        "--output",
        "json",
    ]
    assert payload["timeout"] == 2400


def test_swing_analysis_requires_absolute_scan_file(tmp_path: Path) -> None:
    result = call_tool(
        "swing_analysis", {"scan_json": "relative/scan.json"}, runner=_ok_runner
    )
    assert result["isError"] is True
    assert "absolute" in result["content"][0]["text"]


def test_research_tier_builds_command(tmp_path: Path) -> None:
    analysis = tmp_path / "analysis.json"
    analysis.write_text("{}")
    result = call_tool(
        "research_tier",
        {"analysis_json": str(analysis), "output": "table"},
        runner=_ok_runner,
    )
    assert result["isError"] is False
    payload = json.loads(result["content"][0]["text"])
    assert payload["command"] == [
        "swing-analysis",
        "--research-tier",
        "--analysis-json",
        str(analysis),
        "--output",
        "table",
    ]


def test_large_output_is_rejected(tmp_path: Path) -> None:
    result = call_tool(
        "research_current",
        {"symbol": "RELIANCE", "storage_root": str(tmp_path)},
        runner=_large_runner,
    )
    assert result["isError"] is True
    assert "size bound" in result["content"][0]["text"]


def test_nonzero_exit_is_sanitized(tmp_path: Path) -> None:
    result = call_tool(
        "research_current",
        {"symbol": "RELIANCE", "storage_root": str(tmp_path)},
        runner=_failing_runner,
    )
    assert result["isError"] is True
    assert result["content"][0]["text"] == "command exited with status 1"


def test_invalid_question_is_rejected(tmp_path: Path) -> None:
    result = call_tool(
        "research_current",
        {
            "symbol": "RELIANCE",
            "storage_root": str(tmp_path),
            "question": "NOT_A_QUESTION",
        },
        runner=_ok_runner,
    )
    assert result["isError"] is True
    assert "unsupported question" in result["content"][0]["text"]


def test_portfolio_review_builds_command(tmp_path: Path) -> None:
    result = call_tool(
        "portfolio_review",
        {"storage_root": str(tmp_path), "account": "main"},
        runner=_ok_runner,
    )
    assert result["isError"] is False
    payload = json.loads(result["content"][0]["text"])
    assert payload["command"] == [
        "portfolio",
        "review",
        "--storage-root",
        str(tmp_path),
        "--account",
        "main",
        "--output",
        "json",
    ]


def test_arguments_must_be_an_object() -> None:
    result = call_tool("research_current", "not-an-object")
    assert result["isError"] is True
    assert "arguments must be an object" in result["content"][0]["text"]


def test_symlink_storage_root_is_rejected(tmp_path: Path) -> None:
    target = tmp_path / "target"
    target.mkdir()
    link = tmp_path / "link"
    link.symlink_to(target)
    result = call_tool(
        "research_current", {"symbol": "RELIANCE", "storage_root": str(link)}
    )
    assert result["isError"] is True
    assert "symlink" in result["content"][0]["text"]


def test_universe_and_symbols_are_mutually_exclusive(tmp_path: Path) -> None:
    result = call_tool(
        "scan",
        {
            "storage_root": str(tmp_path),
            "universe": "nifty100",
            "symbols": ["RELIANCE"],
        },
        runner=_ok_runner,
    )
    assert result["isError"] is True
    assert "not both" in result["content"][0]["text"]


def test_run_rejects_subprocess_timeout(monkeypatch) -> None:
    def fake_run(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="x", timeout=1)

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(ToolError, match="timed out"):
        _run(["echo"], 1)


def test_scan_forwards_an_explicit_bharatstock_provider(tmp_path: Path) -> None:
    result = call_tool(
        "scan",
        {
            "storage_root": str(tmp_path),
            "symbols": ["RELIANCE"],
            "provider": "bharatstock",
        },
        runner=_ok_runner,
    )

    assert result["isError"] is False
    payload = json.loads(result["content"][0]["text"])
    command = payload["command"]
    assert command[command.index("--provider") + 1] == "bharatstock"


def test_research_run_current_forwards_the_live_provider(tmp_path: Path) -> None:
    result = call_tool(
        "research_run_current",
        {"symbol": "RELIANCE", "storage_root": str(tmp_path)},
        runner=_ok_runner,
    )

    assert result["isError"] is False
    payload = json.loads(result["content"][0]["text"])
    command = payload["command"]
    assert command[command.index("--provider") + 1] == "nse-bhavcopy"
    assert payload["timeout"] == 600


def test_research_run_current_rejects_an_unknown_provider(tmp_path: Path) -> None:
    result = call_tool(
        "research_run_current",
        {
            "symbol": "RELIANCE",
            "storage_root": str(tmp_path),
            "provider": "upstox",
        },
        runner=_ok_runner,
    )

    assert result["isError"] is True
    assert "unsupported provider" in result["content"][0]["text"]


def test_swing_analysis_forwards_the_historical_provider(tmp_path: Path) -> None:
    scan = tmp_path / "scan.json"
    scan.write_text("{}")
    result = call_tool(
        "swing_analysis",
        {"scan_json": str(scan), "provider": "bharatstock"},
        runner=_ok_runner,
    )

    assert result["isError"] is False
    payload = json.loads(result["content"][0]["text"])
    assert payload["command"] == [
        "swing-analysis",
        "--scan-json",
        str(scan),
        "--provider",
        "bharatstock",
        "--output",
        "json",
    ]


def test_swing_analysis_forwards_nse_provider_and_storage_root(
    tmp_path: Path,
) -> None:
    scan = tmp_path / "scan.json"
    scan.write_text("{}")
    result = call_tool(
        "swing_analysis",
        {
            "scan_json": str(scan),
            "storage_root": str(tmp_path),
            "provider": "nse-bhavcopy",
        },
        runner=_ok_runner,
    )

    assert result["isError"] is False
    payload = json.loads(result["content"][0]["text"])
    command = payload["command"]
    assert command[command.index("--provider") + 1] == "nse-bhavcopy"
    assert command[command.index("--storage-root") + 1] == str(tmp_path)


def test_swing_analysis_nse_provider_requires_a_storage_root(
    tmp_path: Path,
) -> None:
    scan = tmp_path / "scan.json"
    scan.write_text("{}")
    result = call_tool(
        "swing_analysis",
        {"scan_json": str(scan), "provider": "nse-bhavcopy"},
        runner=_ok_runner,
    )

    assert result["isError"] is True
    assert "storage_root" in result["content"][0]["text"]
