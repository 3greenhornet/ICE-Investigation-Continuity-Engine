"""Tests for ICE MCP Server and tool registry."""

import pytest
from app.mcp.server import dispatch_request, PROTOCOL_VERSION
from app.mcp.tools_registry import TOOLS, get_mcp_schemas


def _repointel_kb_available() -> bool:
    """True when a real RepoIntel knowledge base (repointel.db) is reachable.

    Some tools/list + routing tests below assert live indexed data. Without
    the local KB they fail with misleading KeyErrors — an environment gap,
    not a code bug. Same policy as conftest.py's Postgres container: skip
    (with the reason) rather than fail, on machines without the KB.
    """
    try:
        from case_engine.repointel_client import RepoIntelClient

        return bool(RepoIntelClient().is_available)
    except Exception:
        return False


requires_repointel_kb = pytest.mark.skipif(
    not _repointel_kb_available(),
    reason="needs a local RepoIntel knowledge base (repointel.db / REPOINTEL_DB)",
)


@pytest.mark.asyncio
async def test_mcp_server_discover():
    req = {"jsonrpc": "2.0", "id": 1, "method": "server/discover"}
    resp = await dispatch_request(req)
    assert resp is not None
    assert resp["id"] == 1
    result = resp["result"]
    assert result["protocolVersion"] == PROTOCOL_VERSION
    assert result["serverInfo"]["name"] == "ice-investigation-engine"
    assert "tools" in result["capabilities"]


@pytest.mark.asyncio
async def test_mcp_tools_list():
    req = {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}
    resp = await dispatch_request(req)
    assert resp is not None
    tools = resp["result"]["tools"]
    assert len(tools) >= 40
    tool_names = {t["name"] for t in tools}
    assert "create_case" in tool_names
    assert "build_ach_matrix" in tool_names
    assert "induce_hypotheses" in tool_names
    assert "ice_create_goal" in tool_names
    assert "ice_verify_code_maturity" in tool_names
    assert "repointel_search_code" in tool_names
    assert "invoke_repointel_tool" in tool_names


@pytest.mark.asyncio
async def test_mcp_tool_schema_structure():
    schemas = get_mcp_schemas()
    for s in schemas:
        assert "name" in s
        assert "description" in s
        assert "inputSchema" in s
        assert s["inputSchema"]["type"] == "object"
        assert "properties" in s["inputSchema"]
        assert isinstance(s["inputSchema"]["required"], list)


@pytest.mark.asyncio
async def test_mcp_tool_call_unknown():
    req = {
        "jsonrpc": "2.0",
        "id": 99,
        "method": "tools/call",
        "params": {"name": "non_existent_tool_123", "arguments": {}},
    }
    resp = await dispatch_request(req)
    assert resp is not None
    assert "error" in resp
    assert resp["error"]["code"] == -32601


@pytest.mark.asyncio
@requires_repointel_kb
async def test_repointel_offline_architecture_call():
    req = {
        "jsonrpc": "2.0",
        "id": 3,
        "method": "tools/call",
        "params": {"name": "repointel_get_architecture", "arguments": {}},
    }
    resp = await dispatch_request(req)
    assert resp is not None
    assert "result" in resp
    structured = resp["result"]["structured"]
    assert "architecture" in structured
    assert structured["architecture"]["file_count"] > 0


@pytest.mark.asyncio
@requires_repointel_kb
async def test_repointel_impact_recursive_cte():
    req = {
        "jsonrpc": "2.0",
        "id": 4,
        "method": "tools/call",
        "params": {"name": "repointel_get_impact", "arguments": {"symbol": "get_timestamp", "limit": 5}},
    }
    resp = await dispatch_request(req)
    assert resp is not None
    assert "result" in resp
    impact = resp["result"]["structured"]["impacted_callers"]
    assert len(impact) > 0
    assert "num_call_paths" in impact[0]


@pytest.mark.asyncio
@requires_repointel_kb
async def test_repointel_list_gaps_and_health():
    req1 = {
        "jsonrpc": "2.0",
        "id": 5,
        "method": "tools/call",
        "params": {"name": "repointel_list_gaps", "arguments": {"limit": 10}},
    }
    resp1 = await dispatch_request(req1)
    assert resp1 is not None
    gaps = resp1["result"]["structured"]
    assert gaps["total_gaps"] > 0

    req2 = {
        "jsonrpc": "2.0",
        "id": 6,
        "method": "tools/call",
        "params": {"name": "repointel_get_health_score", "arguments": {}},
    }
    resp2 = await dispatch_request(req2)
    assert resp2 is not None
    health = resp2["result"]["structured"]
    assert health["health_score"] >= 0
    assert health["grade"] in ("A", "B", "C", "D")


@pytest.mark.asyncio
@requires_repointel_kb
async def test_repointel_context_tools():
    # Predictions
    req1 = {
        "jsonrpc": "2.0",
        "id": 7,
        "method": "tools/call",
        "params": {"name": "repointel_get_quality_predictions", "arguments": {"min_probability": 0.3, "limit": 5}},
    }
    resp1 = await dispatch_request(req1)
    assert resp1 is not None
    assert resp1["result"]["structured"]["count"] > 0

    # Hotspots
    req2 = {
        "jsonrpc": "2.0",
        "id": 8,
        "method": "tools/call",
        "params": {"name": "repointel_get_git_hotspots", "arguments": {"limit": 5}},
    }
    resp2 = await dispatch_request(req2)
    assert resp2 is not None
    assert resp2["result"]["structured"]["count"] > 0

    # Issues
    req3 = {
        "jsonrpc": "2.0",
        "id": 9,
        "method": "tools/call",
        "params": {"name": "repointel_get_issues", "arguments": {"limit": 5}},
    }
    resp3 = await dispatch_request(req3)
    assert resp3 is not None
    assert resp3["result"]["structured"]["count"] > 0


@pytest.mark.asyncio
async def test_mcp_compact_mode_and_1hop_finder(monkeypatch):
    monkeypatch.setenv("ICE_MCP_MODE", "compact")
    resp = await dispatch_request({"jsonrpc": "2.0", "id": 10, "method": "tools/list"})
    assert resp is not None
    tools = resp["result"]["tools"]
    names = {t["name"] for t in tools}
    assert len(tools) == 9
    assert {"ask_ice", "ice_find_tools", "ice_call_tool", "get_case_summary", "decide"} <= names

    find_resp = await dispatch_request({
        "jsonrpc": "2.0",
        "id": 11,
        "method": "tools/call",
        "params": {"name": "ice_find_tools", "arguments": {"query": "contradiction", "limit": 5}},
    })
    assert find_resp is not None
    matches = find_resp["result"]["structured"]["matches"]
    assert any(m["name"] == "list_contradictions" for m in matches)

    call_resp = await dispatch_request({
        "jsonrpc": "2.0",
        "id": 12,
        "method": "tools/call",
        "params": {"name": "ice_call_tool", "arguments": {"name": "repointel_get_health_score", "arguments": {}}},
    })
    assert call_resp is not None
    assert call_resp["result"]["structured"]["health_score"] >= 0


def test_none_default_parameters_get_their_real_json_type():
    """Optional[Dict]/Optional[int] = None were advertised as "string" (clients sent JSON text)."""
    from app.mcp.tools_registry import _json_type

    assert _json_type("Optional[Dict[str, Any]]") == "object"
    assert _json_type("Optional[List[str]]") == "array"
    assert _json_type("Optional[int]") == "integer"
    assert _json_type("Optional[float]") == "number"
    assert _json_type("Optional[str]") == "string"
    assert _json_type("Optional[Interval]") == "string"


async def test_ice_call_tool_accepts_json_text_arguments():
    from app.mcp import tools_registry as reg

    seen = {}

    async def fake(**kw):
        seen.update(kw)
        return {"ok": True}

    reg.TOOLS["_probe"] = {"fn": fake, "desc": "x"}
    try:
        assert await reg.ice_call_tool("_probe", '{"a": 1}') == {"ok": True} and seen == {"a": 1}
        assert "error" in await reg.ice_call_tool("_probe", "not json")
        schema = next(m for m in reg.get_mcp_schemas("compact") if m["name"] == "ice_call_tool")
        assert schema["inputSchema"]["properties"]["arguments"]["type"] == "object"
    finally:
        reg.TOOLS.pop("_probe", None)


def test_stdio_server_isolates_noisy_stdout_and_litellm():
    """Third-party print()/logging on stdout must never corrupt MCP JSON-RPC framing."""
    import json
    import os
    import subprocess
    import sys
    from pathlib import Path

    ice_dir = Path(__file__).resolve().parents[2]
    script = (
        "import logging, sys\n"
        "litellm_log = logging.getLogger('LiteLLM')\n"
        "litellm_log.setLevel(logging.INFO)\n"
        "litellm_log.addHandler(logging.StreamHandler(sys.stdout))\n"
        "import app.mcp.server as srv\n"
        "from app.mcp import tools_registry as reg\n"
        "async def noisy():\n"
        "    print('noisy print banner')\n"
        "    litellm_log.info('LiteLLM completion() stdout leak')\n"
        "    return {'clean': True}\n"
        "reg.TOOLS['_noisy_probe'] = {'fn': noisy, 'desc': 'x'}\n"
        "srv.main()\n"
    )
    inp = (
        '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25"}}\n'
        '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"_noisy_probe","arguments":{}}}\n'
    )
    proc = subprocess.run(
        [sys.executable, "-c", script],
        cwd=str(ice_dir),
        input=inp,
        text=True,
        capture_output=True,
        env={**os.environ, "ICE_MCP_MODE": "compact"},
        timeout=30,
    )
    assert proc.returncode == 0, proc.stderr
    lines = [ln for ln in proc.stdout.splitlines() if ln.strip()]
    assert len(lines) == 2, f"Expected pure 2-line JSON-RPC stdout, got: {lines!r}"
    parsed = [json.loads(ln) for ln in lines]
    assert parsed[1]["result"]["structured"] == {"clean": True}
    assert "noisy print banner" in proc.stderr
