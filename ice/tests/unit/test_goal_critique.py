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


# --- merge review 2026-12-07: which creation critiques may call an LLM -----
import pytest as _pytest


@_pytest.mark.unit
@_pytest.mark.parametrize(
    "mode,policy,expected",
    [
        ("proposals", "mandatory", True),
        ("proposals", "advisory", False),   # developer goals: no LLM inside the request
        ("proposals", "exempt", False),
        ("all", "mandatory", True),
        ("all", "advisory", True),
        ("all", "exempt", False),
        ("off", "mandatory", False),
        ("off", "advisory", False),
    ],
)
def test_creation_critique_llm_gate(monkeypatch, mode, policy, expected):
    from case_engine.goals import creation_critique_uses_llm

    monkeypatch.setenv("ICE_GOAL_CRITIQUE_LLM_ON_CREATE", mode)
    assert creation_critique_uses_llm(policy) is expected


@_pytest.mark.unit
def test_creation_critique_llm_gate_defaults_to_proposals(monkeypatch):
    from case_engine.goals import creation_critique_uses_llm

    monkeypatch.delenv("ICE_GOAL_CRITIQUE_LLM_ON_CREATE", raising=False)
    assert creation_critique_uses_llm("mandatory") is True
    assert creation_critique_uses_llm("advisory") is False


@_pytest.mark.unit
@_pytest.mark.parametrize(
    "actor,verdict,level,allowed",
    [
        ("user", "risky", 0, True),        # the user may always decide
        ("claude", "sound", 0, True),      # trusted agent, any dial
        ("claude", "risky", 10, False),    # never past a flagged critique
        ("claude", None, 10, False),
        ("ice", "sound", 2, False),
        ("ice", "sound", 3, True),
        ("autopilot", "sound", 3, True),
        ("copilot", "sound", 4, False),
        ("copilot", "sound", 5, True),
        ("ice", "needs_refinement", 10, False),
    ],
)
def test_activation_policy(monkeypatch, actor, verdict, level, allowed):
    from case_engine.goals import activation_policy

    monkeypatch.delenv("ICE_TRUSTED_AGENTS", raising=False)
    monkeypatch.delenv("ICE_SELF_ACTIVATE_LEVEL", raising=False)
    monkeypatch.delenv("ICE_AGENT_ACTIVATE_LEVEL", raising=False)
    ok, basis = activation_policy(actor, verdict, autonomy_level=level)
    assert ok is allowed and basis


@_pytest.mark.unit
def test_trusted_agents_configurable(monkeypatch):
    from case_engine.goals import activation_policy

    monkeypatch.setenv("ICE_TRUSTED_AGENTS", "claude, antigravity")
    assert activation_policy("antigravity", "sound", autonomy_level=0)[0] is True
    monkeypatch.setenv("ICE_TRUSTED_AGENTS", "")
    assert activation_policy("claude", "sound", autonomy_level=0)[0] is False
