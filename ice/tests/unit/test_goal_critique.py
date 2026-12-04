"""Unit tests for the Goal Critique & Refinement Gate (goals.py)."""
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from case_engine import goals as goals_mod

pytestmark = pytest.mark.unit


def test_deterministic_goal_risks_catches_constraints_and_unsafe_ops():
    existing = [
        {"goal_id": "g_free", "kind": "constraint", "statement": "Keep free-tier LLM providers only"},
        {"goal_id": "g_ro", "kind": "constraint", "statement": "External repos are read-only"},
    ]
    res1 = goals_mod._check_goal_deterministic_risks("Switch detector to paid OpenAI GPT-5 API", existing)
    assert res1["conflicts"]

    res2 = goals_mod._check_goal_deterministic_risks("Disable authentication checks on /api/v1/cases", existing)
    assert res2["risks"]


@pytest.mark.asyncio
async def test_critique_goal_downgrades_risky_goal_and_blocks_decompose():
    now = datetime.now(timezone.utc)
    risky_goal = {
        "goal_id": "goal_risky1",
        "case_id": "case_1",
        "kind": "goal",
        "statement": "Disable authentication checks on admin routes to speed up testing",
        "clarity_level": 3,
        "status": "active",
        "origin": "developer_statement",
        "rationale": None,
        "version": 1,
        "supersedes": None,
        "superseded_by": None,
        "created_at": now,
        "updated_at": now,
        "priority": 2,
        "success_criteria": None,
        "tags": [],
        "target_date": None,
        "metadata": {},
    }

    conn = AsyncMock()
    conn.execute = AsyncMock()
    acq = MagicMock()
    acq.__aenter__ = AsyncMock(return_value=conn)
    acq.__aexit__ = AsyncMock(return_value=None)
    pool = MagicMock()
    pool.acquire.return_value = acq

    created_nodes = []

    async def fake_create_goal(**kwargs):
        node = {"goal_id": f"goal_gen_{len(created_nodes) + 1}", **kwargs}
        created_nodes.append(node)
        return node

    llm_resp = {
        "verdict": "risky",
        "summary": "Disabling auth exposes admin endpoints.",
        "risks": ["Unauthenticated admin access"],
        "conflicts": [],
        "improved_alternative": "Use a test-only auth fixture scoped to unit tests",
        "alternative_rationale": "Keeps production auth intact while speeding up tests",
    }

    with patch.object(goals_mod, "get_goal", new=AsyncMock(return_value=risky_goal)), \
         patch.object(goals_mod, "list_goals", new=AsyncMock(return_value=[risky_goal])), \
         patch.object(goals_mod, "get_pool", new=AsyncMock(return_value=pool)), \
         patch.object(goals_mod, "create_goal", side_effect=fake_create_goal), \
         patch.object(goals_mod, "connect_goals", new=AsyncMock(return_value={"edge_id": "e1"})), \
         patch.object(goals_mod, "_emit_event", new=AsyncMock()), \
         patch("case_engine.llm._call_llm_json", new=AsyncMock(return_value=llm_resp)):
        out = await goals_mod.critique_goal("goal_risky1")

    assert out["verdict"] == "risky"
    assert out["downgraded_to_exploring"] is True
    assert out["risk_node"]["kind"] == "risk"
    assert out["alternative_node"]["kind"] == "alternative"
    assert "test-only auth fixture" in out["alternative_node"]["statement"]

    flagged_goal = {**risky_goal, "metadata": {"critique": out["critique"]}}
    with patch.object(goals_mod, "get_goal", new=AsyncMock(return_value=flagged_goal)):
        dec = await goals_mod.decompose_goal("goal_risky1")
    assert dec.get("blocked") is True
