"""Tests for the MCP stdio server (message handling + serve loop)."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

from uc.matrix import Matrix
from uc.mcp import PROTOCOL_VERSION, TOOLS, McpServer, serve


def _request(msg_id: Any, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    message: dict[str, Any] = {"jsonrpc": "2.0", "id": msg_id, "method": method}
    if params is not None:
        message["params"] = params
    return message


def test_initialize(matrix: Matrix) -> None:
    response = McpServer(matrix).handle(_request(1, "initialize", {}))
    assert response is not None
    result = response["result"]
    assert result["protocolVersion"] == PROTOCOL_VERSION
    assert result["serverInfo"]["name"] == "universal-converter"
    assert "tools" in result["capabilities"]


def test_tools_list(matrix: Matrix) -> None:
    response = McpServer(matrix).handle(_request(2, "tools/list"))
    assert response is not None
    tools = response["result"]["tools"]
    assert [t["name"] for t in tools] == [
        "convert",
        "list_conversions",
        "check_tools",
        "capabilities",
    ]
    convert = next(t for t in tools if t["name"] == "convert")
    assert convert["inputSchema"]["required"] == ["input", "output"]


def test_ping(matrix: Matrix) -> None:
    response = McpServer(matrix).handle(_request(3, "ping"))
    assert response == {"jsonrpc": "2.0", "id": 3, "result": {}}


def test_notification_gets_no_response(matrix: Matrix) -> None:
    response = McpServer(matrix).handle({"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert response is None


def test_unknown_method(matrix: Matrix) -> None:
    response = McpServer(matrix).handle(_request(4, "bogus/method"))
    assert response is not None
    assert response["error"]["code"] == -32601


def test_tool_convert_success(matrix: Matrix, tmp_path: Path) -> None:
    source = tmp_path / "in.aaa"
    source.write_bytes(b"payload")
    target = tmp_path / "out" / "target.bbb"
    response = McpServer(matrix).handle(
        _request(
            5,
            "tools/call",
            {"name": "convert", "arguments": {"input": str(source), "output": str(target)}},
        )
    )
    assert response is not None
    result = response["result"]
    assert result["isError"] is False
    payload = json.loads(result["content"][0]["text"])
    assert payload["ok"] is True
    assert target.read_bytes() == b"payload"


def test_tool_convert_error(matrix: Matrix, tmp_path: Path) -> None:
    source = tmp_path / "in.ccc"
    source.write_bytes(b"x")
    target = tmp_path / "out" / "target.ddd"
    response = McpServer(matrix).handle(
        _request(
            6,
            "tools/call",
            {"name": "convert", "arguments": {"input": str(source), "output": str(target)}},
        )
    )
    assert response is not None
    result = response["result"]
    assert result["isError"] is True
    assert "exit code 3" in result["content"][0]["text"]


def test_tool_convert_missing_input(matrix: Matrix, tmp_path: Path) -> None:
    response = McpServer(matrix).handle(
        _request(
            7,
            "tools/call",
            {
                "name": "convert",
                "arguments": {
                    "input": str(tmp_path / "nope.aaa"),
                    "output": str(tmp_path / "x.bbb"),
                },
            },
        )
    )
    assert response is not None
    assert response["result"]["isError"] is True
    assert "not found" in response["result"]["content"][0]["text"]


def test_tool_convert_best_effort(matrix: Matrix, tmp_path: Path) -> None:
    source = tmp_path / "in.aaa"
    source.write_bytes(b"data")
    target = tmp_path / "out" / "target.zzz"
    response = McpServer(matrix).handle(
        _request(
            8,
            "tools/call",
            {
                "name": "convert",
                "arguments": {
                    "input": str(source),
                    "output": str(target),
                    "best_effort": True,
                },
            },
        )
    )
    assert response is not None
    payload = json.loads(response["result"]["content"][0]["text"])
    assert payload["ok"] is True
    assert payload["best_effort"] is True


def test_tool_list_conversions_filtered(matrix: Matrix) -> None:
    response = McpServer(matrix).handle(
        _request(9, "tools/call", {"name": "list_conversions", "arguments": {"from": "aaa"}})
    )
    assert response is not None
    payload = json.loads(response["result"]["content"][0]["text"])
    assert payload["count"] == 1
    assert payload["conversions"][0]["to"] == "bbb"


def test_tool_check_tools(matrix: Matrix) -> None:
    response = McpServer(matrix).handle(
        _request(10, "tools/call", {"name": "check_tools", "arguments": {}})
    )
    assert response is not None
    payload = json.loads(response["result"]["content"][0]["text"])
    assert "copy" in payload["backends"]


def test_tool_capabilities(matrix: Matrix) -> None:
    response = McpServer(matrix).handle(
        _request(11, "tools/call", {"name": "capabilities", "arguments": {}})
    )
    assert response is not None
    payload = json.loads(response["result"]["content"][0]["text"])
    assert payload["app"] == "universal-converter"
    assert payload["conversions"]


def test_unknown_tool(matrix: Matrix) -> None:
    response = McpServer(matrix).handle(
        _request(12, "tools/call", {"name": "delete_everything", "arguments": {}})
    )
    assert response is not None
    assert response["result"]["isError"] is True
    assert "Unknown tool" in response["result"]["content"][0]["text"]


def test_invalid_tool_arguments(matrix: Matrix) -> None:
    response = McpServer(matrix).handle(
        _request(13, "tools/call", {"name": "convert", "arguments": {}})
    )
    assert response is not None
    assert response["result"]["isError"] is True


def test_serve_loop(matrix: Matrix) -> None:
    requests = "\n".join(
        json.dumps(message)
        for message in (
            _request(1, "initialize", {}),
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            _request(2, "tools/list"),
        )
    )
    stdin = io.StringIO(requests + "\n")
    stdout = io.StringIO()
    serve(matrix, stdin, stdout)
    lines = [json.loads(line) for line in stdout.getvalue().splitlines() if line.strip()]
    assert len(lines) == 2  # notification unanswered
    assert lines[0]["result"]["serverInfo"]["name"] == "universal-converter"
    assert lines[1]["result"]["tools"] == TOOLS


def test_serve_parse_error(matrix: Matrix) -> None:
    stdin = io.StringIO("not json\n")
    stdout = io.StringIO()
    serve(matrix, stdin, stdout)
    line = json.loads(stdout.getvalue())
    assert line["error"]["code"] == -32700
