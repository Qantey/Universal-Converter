"""Minimal Model Context Protocol (MCP) server over stdio.

Exposes Universal Converter to MCP-capable agents (Claude, Kilo, ...)
as four tools: ``convert``, ``list_conversions``, ``check_tools`` and
``capabilities``.

Pure stdlib implementation of the MCP stdio transport: newline-delimited
JSON-RPC 2.0 messages. Launch with ``uc mcp`` (or ``python -m uc mcp``).

The server performs no network access; it only runs locally installed
conversion tools. Installing a missing backend is deliberately NOT
exposed as an MCP tool — that requires user confirmation outside the
agent loop (``uc install`` / the GUI).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, TextIO

from uc import __version__
from uc.capabilities import EXIT_CODES, PLACEHOLDERS, backend_status, build_capabilities
from uc.engine import MODES, Engine
from uc.errors import UCError
from uc.matrix import Matrix

PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "universal-converter"

TOOLS: list[dict[str, Any]] = [
    {
        "name": "convert",
        "description": (
            "Convert a file from one format to another using locally installed "
            "tools (FFmpeg, ImageMagick, Pandoc, LibreOffice, Calibre). The "
            "output path's extension selects the target format. Returns a JSON "
            "result with ok/warnings/command/duration_ms. Unknown conversions "
            "fail unless best_effort is set; best-effort results carry warnings."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "input": {"type": "string", "description": "Path to the source file."},
                "output": {
                    "type": "string",
                    "description": "Path for the converted file; extension selects the format.",
                },
                "mode": {
                    "type": "string",
                    "enum": list(MODES),
                    "description": (
                        "'speed' (default): fastest path, tries lossless stream "
                        "copy first. 'lossless': warns when the target is lossy."
                    ),
                },
                "best_effort": {
                    "type": "boolean",
                    "description": (
                        "If no predefined conversion exists for the pair, attempt "
                        "a generic one via the source format's tool family."
                    ),
                },
            },
            "required": ["input", "output"],
        },
    },
    {
        "name": "list_conversions",
        "description": (
            "List the predefined conversions in the matrix, optionally filtered "
            "by source or target extension."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "from": {
                    "type": "string",
                    "description": "Filter by source extension, e.g. 'jpg'.",
                },
                "to": {"type": "string", "description": "Filter by target extension, e.g. 'png'."},
            },
        },
    },
    {
        "name": "check_tools",
        "description": (
            "Report which conversion backends are installed and available on "
            "this machine, with the package-manager command to install missing "
            "ones."
        ),
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "capabilities",
        "description": (
            "Full machine-readable capabilities document: version, modes, exit "
            "codes, backend availability, format families, and the complete "
            "conversion matrix."
        ),
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def _result(msg_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": msg_id, "result": result}


def _error(msg_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": code, "message": message}}


def _text_result(text: str, *, is_error: bool = False) -> dict[str, Any]:
    return {
        "content": [{"type": "text", "text": text}],
        "isError": is_error,
    }


class McpServer:
    """Handles MCP JSON-RPC messages against a conversion matrix."""

    def __init__(self, matrix: Matrix) -> None:
        self.matrix = matrix
        self.engine = Engine(matrix)

    def handle(self, message: dict[str, Any]) -> dict[str, Any] | None:
        """Handle one parsed JSON-RPC message.

        Returns the response object, or None for notifications (which
        must not be answered).
        """
        method = message.get("method")
        if not isinstance(method, str):
            if "id" in message:
                return _error(message.get("id"), -32600, "Invalid Request")
            return None
        if "id" not in message:
            return None  # notification, e.g. notifications/initialized
        msg_id = message["id"]
        params = message.get("params")
        if not isinstance(params, dict):
            params = {}

        if method == "initialize":
            return _result(
                msg_id,
                {
                    "protocolVersion": PROTOCOL_VERSION,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": SERVER_NAME, "version": __version__},
                },
            )
        if method == "ping":
            return _result(msg_id, {})
        if method == "tools/list":
            return _result(msg_id, {"tools": TOOLS})
        if method == "tools/call":
            return self._handle_tool_call(msg_id, params)
        return _error(msg_id, -32601, f"Method not found: {method}")

    def _handle_tool_call(self, msg_id: Any, params: dict[str, Any]) -> dict[str, Any]:
        name = params.get("name")
        arguments = params.get("arguments")
        if not isinstance(arguments, dict):
            arguments = {}
        if not isinstance(name, str):
            return _error(msg_id, -32602, "Invalid params: tool name missing")
        try:
            text = self._run_tool(name, arguments)
        except UCError as exc:
            return _result(msg_id, _text_result(f"error: {exc}", is_error=True))
        except (KeyError, TypeError, ValueError) as exc:
            return _result(msg_id, _text_result(f"error: invalid arguments: {exc}", is_error=True))
        return _result(msg_id, _text_result(text))

    def _run_tool(self, name: str, arguments: dict[str, Any]) -> str:
        if name == "convert":
            return self._tool_convert(arguments)
        if name == "list_conversions":
            return self._tool_list(arguments)
        if name == "check_tools":
            return json.dumps({"backends": backend_status(self.matrix)}, ensure_ascii=False)
        if name == "capabilities":
            return json.dumps(build_capabilities(self.matrix), ensure_ascii=False)
        raise UCError(f"Unknown tool: {name}")

    def _tool_convert(self, arguments: dict[str, Any]) -> str:
        source = Path(str(arguments["input"]))
        target = Path(str(arguments["output"]))
        mode = str(arguments.get("mode", "speed"))
        best_effort = bool(arguments.get("best_effort", False))
        if not source.exists():
            raise UCError(f"input file not found: {source}")
        result = self.engine.convert(source, target, mode=mode, allow_best_effort=best_effort)
        return json.dumps(result.to_dict(), ensure_ascii=False)

    def _tool_list(self, arguments: dict[str, Any]) -> str:
        entries = self.matrix.all_conversions()
        source_filter = arguments.get("from")
        target_filter = arguments.get("to")
        if source_filter:
            key = str(source_filter).lstrip(".").lower()
            entries = [c for c in entries if c.source_ext == key]
        if target_filter:
            key = str(target_filter).lstrip(".").lower()
            entries = [c for c in entries if c.target_ext == key]
        payload = {
            "count": len(entries),
            "conversions": [
                {
                    "from": c.source_ext,
                    "to": c.target_ext,
                    "backend": c.backend_name,
                    "lossy": c.lossy,
                    "note": c.note,
                }
                for c in entries
            ],
        }
        return json.dumps(payload, ensure_ascii=False)


def serve(matrix: Matrix, stdin: TextIO, stdout: TextIO) -> None:
    """Run the stdio message loop until EOF."""
    server = McpServer(matrix)
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            response: dict[str, Any] | None = _error(None, -32700, "Parse error")
        else:
            if not isinstance(message, dict):
                response = _error(None, -32600, "Invalid Request")
            else:
                response = server.handle(message)
        if response is not None:
            stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            stdout.flush()


def run_mcp(matrix: Matrix | None = None) -> int:
    """Entry point for ``uc mcp``."""
    if matrix is None:
        matrix = _load_matrix_or_exit()
        if matrix is None:
            return 4
    serve(matrix, sys.stdin, sys.stdout)
    return 0


def _load_matrix_or_exit() -> Matrix | None:
    from uc.matrix import load_default_matrix

    try:
        return load_default_matrix()
    except UCError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return None


__all__ = [
    "McpServer",
    "PROTOCOL_VERSION",
    "SERVER_NAME",
    "TOOLS",
    "run_mcp",
    "serve",
    "EXIT_CODES",
    "PLACEHOLDERS",
]
