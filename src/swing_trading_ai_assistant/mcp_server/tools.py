"""Allowlisted read-only research tools for the stdio MCP server.

Each tool builds the exact console-script invocation and runs it with a
subprocess timeout and an output bound. No shell, no arbitrary command
execution, no raw-bar derivation, and no research-contract changes.
"""

from __future__ import annotations

import stat
import subprocess
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, cast

MAX_OUTPUT_BYTES: Final = 1_048_576
DEFAULT_TIMEOUT_SECONDS: Final = 120
# A live Nifty 200 NSE scan took about 1,465 seconds; 300 seconds cut it off.
SCAN_TIMEOUT_SECONDS: Final = 2400

Json = dict[str, Any]


class ToolError(ValueError):
    """Sanitized, client-safe tool validation or execution failure."""


def _required_text(arguments: Mapping[str, Any], key: str) -> str:
    value = arguments.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ToolError(f"missing or invalid argument: {key}")
    return value.strip()


def _optional_text(arguments: Mapping[str, Any], key: str) -> str | None:
    value = arguments.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ToolError(f"invalid argument: {key}")
    return value.strip()


def _provider(arguments: Mapping[str, Any]) -> str:
    value = _optional_text(arguments, "provider") or "nse-bhavcopy"
    if value not in {"bharatstock", "nse-bhavcopy"}:
        raise ToolError("unsupported provider")
    return value


def _optional_bool(arguments: Mapping[str, Any], key: str) -> bool:
    value = arguments.get(key)
    if value is None:
        return False
    if not isinstance(value, bool):
        raise ToolError(f"invalid argument: {key}")
    return value


def _optional_symbols(arguments: Mapping[str, Any]) -> list[str]:
    value = arguments.get("symbols")
    if value is None:
        return []
    if not isinstance(value, list):
        raise ToolError("symbols must be a list of 1-100 symbols")
    items = cast(list[object], value)
    if not 1 <= len(items) <= 100:
        raise ToolError("symbols must be a list of 1-100 symbols")
    symbols: list[str] = []
    for item in items:
        if not isinstance(item, str) or not item.strip():
            raise ToolError("symbols must contain only non-empty strings")
        symbols.append(item.strip())
    return symbols


def _absolute_path(value: str, *, want_dir: bool) -> Path:
    path = Path(value)
    if not path.is_absolute():
        raise ToolError("path must be absolute")
    try:
        metadata = path.lstat()
    except OSError as error:
        raise ToolError("path does not exist") from error
    if stat.S_ISLNK(metadata.st_mode):
        raise ToolError("path must not be a symlink")
    if want_dir and not stat.S_ISDIR(metadata.st_mode):
        raise ToolError("path must be a directory")
    if not want_dir and not stat.S_ISREG(metadata.st_mode):
        raise ToolError("path must be a regular file")
    return path


def _storage_root(arguments: Mapping[str, Any]) -> str:
    return str(_absolute_path(_required_text(arguments, "storage_root"), want_dir=True))


def _absolute_file(arguments: Mapping[str, Any], key: str) -> str:
    return str(_absolute_path(_required_text(arguments, key), want_dir=False))


def _output_format(arguments: Mapping[str, Any], *, allow_table: bool) -> str:
    value = _optional_text(arguments, "output") or "json"
    allowed = {"json", "table"} if allow_table else {"json"}
    if value not in allowed:
        raise ToolError(f"output must be one of: {', '.join(sorted(allowed))}")
    return value


def _research_current(arguments: Mapping[str, Any]) -> list[str]:
    command = [
        "market-data",
        "research-current",
        "--symbol",
        _required_text(arguments, "symbol"),
        "--storage-root",
        _storage_root(arguments),
        "--output",
        "json",
    ]
    question = _optional_text(arguments, "question")
    if question is not None:
        allowed = {
            "LATEST_COMPLETED_CANDLE",
            "PRICE_BEHAVIOR",
            "CURRENT_STRUCTURE",
            "INTEGRATED_CURRENT_RESEARCH",
        }
        if question not in allowed:
            raise ToolError("unsupported question")
        command.extend(["--question", question])
    if _optional_bool(arguments, "refresh"):
        command.append("--refresh")
    contract = _optional_text(arguments, "contract_version")
    if contract is not None:
        if contract not in {"v1", "v2"}:
            raise ToolError("contract_version must be v1 or v2")
        command.extend(["--contract-version", contract])
    return command


def _research_run_current(arguments: Mapping[str, Any]) -> list[str]:
    contract = _optional_text(arguments, "contract_version") or "v6"
    if contract not in {"v1", "v2", "v3", "v4", "v5", "v6"}:
        raise ToolError("unsupported contract_version")
    return [
        "market-data",
        "research-run-current",
        "--symbol",
        _required_text(arguments, "symbol"),
        "--storage-root",
        _storage_root(arguments),
        "--contract-version",
        contract,
        "--provider",
        _provider(arguments),
        "--output",
        "json",
    ]


def _scan(arguments: Mapping[str, Any]) -> list[str]:
    command = ["signal-decisions", "scan", "--storage-root", _storage_root(arguments)]
    universe = _optional_text(arguments, "universe")
    symbols = _optional_symbols(arguments)
    if universe is not None and symbols:
        raise ToolError("choose universe or symbols, not both")
    if universe is not None:
        allowed = {"nifty50", "niftynext50", "nifty100", "nifty200", "nifty500"}
        if universe not in allowed:
            raise ToolError("unsupported universe")
        command.append(f"--{universe}")
    elif symbols:
        for symbol in symbols:
            command.extend(["--symbol", symbol])
    if _optional_bool(arguments, "refresh"):
        command.append("--refresh")
    if _optional_bool(arguments, "retain_decision_evidence"):
        command.append("--retain-decision-evidence")
    command.extend(["--provider", _provider(arguments), "--output", "json"])
    return command


def _swing_analysis(arguments: Mapping[str, Any]) -> list[str]:
    provider = _optional_text(arguments, "provider") or "nse-bhavcopy"
    if provider not in {"bharatstock", "nse-bhavcopy"}:
        raise ToolError("unsupported provider")
    command = [
        "swing-analysis",
        "--scan-json",
        _absolute_file(arguments, "scan_json"),
        "--provider",
        provider,
    ]
    if provider == "nse-bhavcopy" or arguments.get("storage_root") is not None:
        if provider == "nse-bhavcopy" and arguments.get("storage_root") is None:
            raise ToolError("storage_root is required for nse-bhavcopy swing analysis")
        command.extend(["--storage-root", _storage_root(arguments)])
    command.extend(["--output", _output_format(arguments, allow_table=False)])
    return command


def _research_tier(arguments: Mapping[str, Any]) -> list[str]:
    return [
        "swing-analysis",
        "--research-tier",
        "--analysis-json",
        _absolute_file(arguments, "analysis_json"),
        "--output",
        _output_format(arguments, allow_table=True),
    ]


def _levels(arguments: Mapping[str, Any]) -> list[str]:
    command = [
        "swing-analysis",
        "--levels",
        "--scan-json",
        _absolute_file(arguments, "scan_json"),
        "--analysis-json",
        _absolute_file(arguments, "analysis_json"),
        "--output",
        _output_format(arguments, allow_table=True),
    ]
    symbol = _optional_text(arguments, "symbol")
    if symbol is not None:
        command.extend(["--symbol", symbol])
    return command


def _portfolio(arguments: Mapping[str, Any], subcommand: str) -> list[str]:
    return [
        "portfolio",
        subcommand,
        "--storage-root",
        _storage_root(arguments),
        "--account",
        _required_text(arguments, "account"),
        "--output",
        "json",
    ]


@dataclass(frozen=True, slots=True)
class ToolSpec:
    name: str
    description: str
    input_schema: Json
    builder: Callable[[Mapping[str, Any]], list[str]]
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS


def _schema(required: Sequence[str], properties: Mapping[str, Any]) -> Json:
    return {
        "type": "object",
        "required": list(required),
        "properties": dict(properties),
        "additionalProperties": False,
    }


_SYMBOL: Final = {"type": "string", "description": "NSE symbol, e.g. RELIANCE"}
_STORAGE_ROOT: Final = {
    "type": "string",
    "description": "Absolute owner-private storage root directory",
}
_SCAN_JSON: Final = {
    "type": "string",
    "description": "Absolute path to a retained scan JSON file",
}
_ANALYSIS_JSON: Final = {
    "type": "string",
    "description": "Absolute path to a retained swing-analysis JSON file",
}
_OUTPUT: Final = {"type": "string", "enum": ["json", "table"], "default": "json"}
_REFRESH: Final = {"type": "boolean", "default": False}
_SWING_PROVIDER: Final = {
    "type": "string",
    "enum": ["bharatstock", "nse-bhavcopy"],
    "default": "nse-bhavcopy",
    "description": (
        "History provider for the retained scan page. The live default is "
        "nse-bhavcopy and requires storage_root; pass bharatstock only for a "
        "historical BharatStock page."
    ),
}
_PROVIDER: Final = {
    "type": "string",
    "enum": ["bharatstock", "nse-bhavcopy"],
    "default": "nse-bhavcopy",
    "description": (
        "Daily price provider. NSE bhavcopy is the live default; BharatStock "
        "is retained for historical rollback only."
    ),
}

_TOOLS: Final = (
    ToolSpec(
        name="research_current",
        description=(
            "BharatStock current completed-session research for one NSE stock; "
            "use research_run_current with provider nse-bhavcopy for the live "
            "NSE dossier."
        ),
        input_schema=_schema(
            ["symbol", "storage_root"],
            {
                "symbol": _SYMBOL,
                "storage_root": _STORAGE_ROOT,
                "question": {
                    "type": "string",
                    "enum": [
                        "LATEST_COMPLETED_CANDLE",
                        "PRICE_BEHAVIOR",
                        "CURRENT_STRUCTURE",
                        "INTEGRATED_CURRENT_RESEARCH",
                    ],
                },
                "refresh": _REFRESH,
                "contract_version": {"type": "string", "enum": ["v1", "v2"]},
            },
        ),
        builder=_research_current,
    ),
    ToolSpec(
        name="research_run_current",
        description="Compact agent dossier for one NSE stock (V1-V6).",
        input_schema=_schema(
            ["symbol", "storage_root"],
            {
                "symbol": _SYMBOL,
                "storage_root": _STORAGE_ROOT,
                "contract_version": {
                    "type": "string",
                    "enum": ["v1", "v2", "v3", "v4", "v5", "v6"],
                    "default": "v6",
                },
                "provider": _PROVIDER,
            },
        ),
        builder=_research_run_current,
        timeout_seconds=600,
    ),
    ToolSpec(
        name="scan",
        description="Candidate scan for one exact Nifty universe or explicit symbols.",
        input_schema=_schema(
            ["storage_root"],
            {
                "storage_root": _STORAGE_ROOT,
                "universe": {
                    "type": "string",
                    "enum": [
                        "nifty50",
                        "niftynext50",
                        "nifty100",
                        "nifty200",
                        "nifty500",
                    ],
                    "description": "Defaults to nifty500 when symbols are omitted.",
                },
                "symbols": {
                    "type": "array",
                    "items": {"type": "string"},
                    "minItems": 1,
                    "maxItems": 100,
                },
                "refresh": _REFRESH,
                "retain_decision_evidence": {"type": "boolean", "default": False},
                "provider": _PROVIDER,
            },
        ),
        builder=_scan,
        timeout_seconds=SCAN_TIMEOUT_SECONDS,
    ),
    ToolSpec(
        name="swing_analysis",
        description="Candidate-level swing analysis over a retained scan page.",
        input_schema=_schema(
            ["scan_json"],
            {
                "scan_json": _SCAN_JSON,
                "storage_root": _STORAGE_ROOT,
                "provider": _SWING_PROVIDER,
                "output": {"type": "string", "enum": ["json"]},
            },
        ),
        builder=_swing_analysis,
    ),
    ToolSpec(
        name="research_tier",
        description="Additive research watchlist over an existing swing-analysis artifact.",
        input_schema=_schema(
            ["analysis_json"],
            {"analysis_json": _ANALYSIS_JSON, "output": _OUTPUT},
        ),
        builder=_research_tier,
    ),
    ToolSpec(
        name="levels",
        description="Descriptive structural levels from an existing scan/analysis pair.",
        input_schema=_schema(
            ["scan_json", "analysis_json"],
            {
                "scan_json": _SCAN_JSON,
                "analysis_json": _ANALYSIS_JSON,
                "symbol": _SYMBOL,
                "output": _OUTPUT,
            },
        ),
        builder=_levels,
    ),
    ToolSpec(
        name="portfolio_review",
        description="Read-only live broker holdings review for one account.",
        input_schema=_schema(
            ["storage_root", "account"],
            {"storage_root": _STORAGE_ROOT, "account": {"type": "string"}},
        ),
        builder=lambda arguments: _portfolio(arguments, "review"),
    ),
    ToolSpec(
        name="portfolio_snapshot",
        description="Read-only live broker snapshot for one account.",
        input_schema=_schema(
            ["storage_root", "account"],
            {"storage_root": _STORAGE_ROOT, "account": {"type": "string"}},
        ),
        builder=lambda arguments: _portfolio(arguments, "snapshot"),
    ),
)

_BY_NAME: Final = {tool.name: tool for tool in _TOOLS}

Runner = Callable[[list[str], int], str]


def _run(command: list[str], timeout_seconds: int) -> str:
    try:
        # Command templates are fixed allowlisted console scripts with validated
        # arguments; no shell and no untrusted command string is executed.
        completed = subprocess.run(  # noqa: S603
            command,
            capture_output=True,
            timeout=timeout_seconds,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise ToolError("command timed out") from error
    except OSError as error:
        raise ToolError("command could not be started") from error
    stdout = completed.stdout or b""
    if completed.returncode != 0:
        raise ToolError(f"command exited with status {completed.returncode}")
    try:
        return stdout.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ToolError("command output was not valid UTF-8") from error


def list_tools() -> list[Json]:
    """Return the MCP tool descriptors for the allowlist."""
    return [
        {
            "name": tool.name,
            "description": tool.description,
            "inputSchema": tool.input_schema,
        }
        for tool in _TOOLS
    ]


def call_tool(name: str, arguments: object, *, runner: Runner | None = None) -> Json:
    """Validate and run one allowlisted tool, returning an MCP CallToolResult."""
    tool = _BY_NAME.get(name)
    if tool is None:
        return {
            "content": [{"type": "text", "text": "unknown tool"}],
            "isError": True,
        }
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, Mapping):
        return {
            "content": [{"type": "text", "text": "arguments must be an object"}],
            "isError": True,
        }
    args = cast(Mapping[str, Any], arguments)
    execute = runner or _run
    try:
        command = tool.builder(args)
        text = execute(command, tool.timeout_seconds)
    except ToolError as error:
        return {
            "content": [{"type": "text", "text": str(error)}],
            "isError": True,
        }
    if len(text.encode("utf-8")) > MAX_OUTPUT_BYTES:
        return {
            "content": [
                {"type": "text", "text": "command output exceeded the size bound"}
            ],
            "isError": True,
        }
    return {
        "content": [{"type": "text", "text": text}],
        "isError": False,
    }


__all__ = [
    "MAX_OUTPUT_BYTES",
    "ToolError",
    "call_tool",
    "list_tools",
]
