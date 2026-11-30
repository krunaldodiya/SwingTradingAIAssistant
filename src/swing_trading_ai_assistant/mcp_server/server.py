"""Minimal stdio JSON-RPC 2.0 MCP server for read-only research tools."""

from __future__ import annotations

import json
import sys
from collections.abc import Mapping
from typing import Any, cast

from . import __version__
from .tools import call_tool, list_tools

PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "swing-trading-ai-assistant"

Json = dict[str, Any]


def _response(request_id: Any, result: Any) -> Json:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _error(request_id: Any, code: int, message: str) -> Json:
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {"code": code, "message": message},
    }


def handle(request: Mapping[str, Any]) -> Json | None:
    """Handle one JSON-RPC request and return a response or None for a notification."""
    method = request.get("method")
    request_id = request.get("id")
    if method == "initialize":
        return _response(
            request_id,
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": SERVER_NAME, "version": __version__},
            },
        )
    if method == "notifications/initialized":
        return None
    if method == "tools/list":
        return _response(request_id, {"tools": list_tools()})
    if method == "tools/call":
        params_value = request.get("params")
        if not isinstance(params_value, Mapping):
            return _error(request_id, -32602, "invalid params")
        params = cast(Mapping[str, Any], params_value)
        name = params.get("name")
        arguments = params.get("arguments")
        if not isinstance(name, str):
            return _error(request_id, -32602, "invalid tool name")
        return _response(request_id, call_tool(name, arguments))
    if request_id is None:
        return None
    return _error(request_id, -32601, "method not found")


def main() -> int:
    """Read newline-delimited JSON-RPC requests from stdin and write responses."""
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(request, Mapping):
            continue
        response = handle(cast(Mapping[str, Any], request))
        if response is not None:
            sys.stdout.write(json.dumps(response, separators=(",", ":")) + "\n")
            sys.stdout.flush()
    return 0


__all__ = ["handle", "main"]
