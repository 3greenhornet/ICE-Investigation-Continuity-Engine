"""server.py — Stdio JSON-RPC 2.0 MCP Server for ICE.

Exposes ICE's 46 cognitive, goal-evolution, investigative, and code-intelligence
tools over stdio to MCP clients (Claude Code, Cursor, Windsurf, Antigravity).

Usage:
    cd /path/to/ICE-improved/ice
    python -m app.mcp.server

Registration in Claude Code / Cursor:
    {
      "mcpServers": {
        "ice": {
          "command": "python",
          "args": ["-m", "app.mcp.server"],
          "cwd": "/path/to/ICE-improved/ice"
        }
      }
    }
"""

from __future__ import annotations

# Load ice/.env and ICE_ENV_FILES before any case_engine import
# (case_engine.llm computes its model chain at import time).
from envfiles import load_env_files

load_env_files()

import asyncio
import json
import logging
import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional

# stdio MCP: stdout is strictly reserved for JSON-RPC 2.0 lines.
# Any third-party print() or library StreamHandler (e.g. LiteLLM INFO banners)
# corrupts MCP framing ("invalid trailing data at the end of stream").
_PROTOCOL_STDOUT = sys.stdout
os.environ.setdefault("LOG_STREAM", "stderr")
os.environ.setdefault("TQDM_DISABLE", "1")
os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")

# Ensure package roots are importable
_ICE_DIR = Path(__file__).resolve().parents[2]
if str(_ICE_DIR) not in sys.path:
    sys.path.insert(0, str(_ICE_DIR))

from app.mcp.tools_registry import _COMPACT_META_TOOLS, TOOLS, get_mcp_schemas

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
    stream=sys.stderr,
)
logger = logging.getLogger("ice.mcp.server")

PROTOCOL_VERSION = "2026-07-28"

# Version negotiation (MCP lifecycle): answer with the client's requested
# version when we support it, else the latest stable one. Always replying
# "2026-07-28" made current clients (MCP SDK 2.x speaks 2025-11-25) reject
# the server at initialize.
SUPPORTED_PROTOCOL_VERSIONS = ("2026-07-28", "2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")


def negotiate_protocol(request: dict) -> str:
    asked = str(((request.get("params") or {}).get("protocolVersion")) or "")
    return asked if asked in SUPPORTED_PROTOCOL_VERSIONS else "2025-11-25"



async def dispatch_request(request: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Dispatch incoming JSON-RPC 2.0 request."""
    method = request.get("method", "")
    req_id = request.get("id")

    # 1. Stateless protocol discovery (MCP 2026-07-28)
    if method == "server/discover":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "serverInfo": {"name": "ice-investigation-engine", "version": "2.1.0"},
                "stateless": True,
                "capabilities": {"tools": {"list": True, "call": True}},
                "methods": ["server/discover", "tools/list", "tools/call", "ping"],
                "deprecated": ["initialize"],
            },
        }

    # 2. Legacy / compatibility initialize handshake
    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": negotiate_protocol(request),
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "ice-investigation-engine", "version": "2.1.0"},
                "deprecated": True,
            },
        }

    # 3. Lifecycle notifications & ping
    if method in ("notifications/initialized", "ping"):
        return None

    # 4. Tool listing
    if method == "tools/list":
        schemas = get_mcp_schemas()
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"tools": schemas},
        }

    # 5. Tool execution
    if method == "tools/call":
        params = request.get("params", {})
        tool_name = params.get("name")
        arguments = params.get("arguments", {})

        entry = TOOLS.get(tool_name) or _COMPACT_META_TOOLS.get(tool_name)
        if entry is None:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"Unknown tool: '{tool_name}'"},
            }

        try:
            fn = entry["fn"]
            raw_res = await fn(**arguments)
            compact = os.getenv("ICE_MCP_MODE", "full").strip().lower() == "compact"
            formatted_text = (
                json.dumps(raw_res, default=str, separators=(",", ":"))
                if compact
                else json.dumps(raw_res, default=str, indent=2)
            )

            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": formatted_text}],
                    "structured": raw_res,
                },
            }
        except Exception as exc:
            logger.exception("Failed executing tool '%s': %s", tool_name, exc)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32000, "message": f"Tool execution failed: {str(exc)}"},
            }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Unknown method: '{method}'"},
    }


def _redirect_noisy_stdout_to_stderr() -> None:
    """Keep third-party print() / LiteLLM stdout loggers off the MCP JSON-RPC pipe."""
    global _PROTOCOL_STDOUT
    if sys.stdout is not sys.stderr:
        _PROTOCOL_STDOUT = sys.stdout
        sys.stdout = sys.stderr
    # Re-point any logging handler that captured the real stdout before the swap.
    # Do NOT import litellm here: a cold import takes 14-18 s on this machine and
    # made MCP clients time out at initialize (30 s). Handlers created later see
    # sys.stdout == stderr already; litellm is only configured if already loaded.
    loggers = [logging.getLogger()] + [
        lg for lg in logging.Logger.manager.loggerDict.values() if isinstance(lg, logging.Logger)
    ]
    for lg in loggers:
        for h in lg.handlers:
            if isinstance(h, logging.StreamHandler) and getattr(h, "stream", None) is _PROTOCOL_STDOUT:
                h.setStream(sys.stderr)
    litellm = sys.modules.get("litellm")
    if litellm is not None:
        try:
            litellm.suppress_debug_info = True
        except Exception as exc:  # pragma: no cover - defensive
            logger.debug("could not quiet litellm: %s", exc)


async def run_server():
    """Async line reader for stdin/stdout communication."""
    _redirect_noisy_stdout_to_stderr()
    logger.info("ICE MCP Server starting (protocol version %s, %d tools)", PROTOCOL_VERSION, len(TOOLS))
    # stdin is read in a worker thread: asyncio.connect_read_pipe(sys.stdin)
    # fails on Windows' Proactor loop (Python 3.14: '_ProactorReadPipeTransport'
    # has no '_empty_waiter'), which killed the server at the first request.
    stdin = sys.stdin.buffer

    while True:
        line_bytes = await asyncio.to_thread(stdin.readline)
        if not line_bytes:
            break
        line = line_bytes.decode("utf-8", errors="replace").strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            continue

        resp = await dispatch_request(req)
        if resp is not None:
            _PROTOCOL_STDOUT.write(json.dumps(resp, default=str) + "\n")
            _PROTOCOL_STDOUT.flush()


def main():
    """Main entrypoint for MCP stdio server."""
    try:
        asyncio.run(run_server())
    except (KeyboardInterrupt, SystemExit):
        pass


if __name__ == "__main__":
    main()
