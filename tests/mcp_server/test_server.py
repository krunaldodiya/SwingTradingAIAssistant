"""Contract tests for the stdio MCP JSON-RPC server."""

from __future__ import annotations

from swing_trading_ai_assistant.mcp_server.server import handle


def _request(method: str, **params: object) -> dict[str, object]:
    return {
        "jsonrpc": "2.0",
        "id": 1,
        "method": method,
        "params": params,
    }


def test_initialize_returns_protocol_and_capabilities() -> None:
    response = handle(_request("initialize"))
    assert response is not None
    result = response["result"]
    assert result["protocolVersion"] == "2024-11-05"
    assert result["capabilities"] == {"tools": {}}
    assert result["serverInfo"]["name"] == "swing-trading-ai-assistant"


def test_initialized_notification_returns_nothing() -> None:
    assert handle(_request("notifications/initialized")) is None


def test_tools_list_returns_tools() -> None:
    response = handle(_request("tools/list"))
    assert response is not None
    tools = response["result"]["tools"]
    assert any(tool["name"] == "research_current" for tool in tools)


def test_tools_call_returns_structured_result() -> None:
    response = handle(_request("tools/call", name="does_not_exist", arguments={}))
    assert response is not None
    result = response["result"]
    assert result["isError"] is True
    assert result["content"][0]["text"] == "unknown tool"


def test_unknown_method_is_an_error() -> None:
    response = handle(_request("unknown/method"))
    assert response is not None
    assert response["error"]["code"] == -32601


def test_notification_without_id_is_ignored() -> None:
    request = {"jsonrpc": "2.0", "method": "unknown/notification"}
    assert handle(request) is None


def test_tools_call_with_arguments_object() -> None:
    response = handle(
        _request("tools/call", name="research_current", arguments="invalid")
    )
    assert response is not None
    result = response["result"]
    assert result["isError"] is True
    assert "arguments must be an object" in result["content"][0]["text"]
