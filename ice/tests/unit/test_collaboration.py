"""Unit tests for cross-project collaboration, shared briefing, and agent notes."""
from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ICE_ROOT = Path(__file__).resolve().parents[2]
if str(ICE_ROOT) not in sys.path:
    sys.path.insert(0, str(ICE_ROOT))


@pytest.mark.unit
@pytest.mark.asyncio
async def test_compute_case_needs_prioritizes_stuck_goals_and_open_gaps(monkeypatch):
    from case_engine import collaboration

    async def fake_list_goals(cid, include_superseded=False):
        return [
            {"goal_id": "g_done", "status": "active", "statement": "Done goal"},
            {"goal_id": "g_stuck", "status": "active", "statement": "Avoid exec() in capability.py", "success_criteria": "no exec"},
        ]

    async def fake_latest_maturity(gid):
        return {"maturity": "verified"} if gid == "g_done" else {"maturity": "no_candidate"}

    async def fake_gaps(cid, resolved=False):
        return [SimpleNamespace(gap_id="gap_1", needed_evidence="Check sql-string-concat in db.py", why_needed="security")]

    async def fake_hyps(cid):
        return []

    monkeypatch.setattr("case_engine.goals.list_goals", fake_list_goals)
    monkeypatch.setattr("case_engine.goals.latest_maturity", fake_latest_maturity)
    monkeypatch.setattr("case_engine.information_gap.list_gaps_for_case", fake_gaps)
    monkeypatch.setattr("case_engine.hypothesis.list_hypotheses_for_case", fake_hyps)

    needs = await collaboration.compute_case_needs("case_1", repo="dhriti-repo")
    assert len(needs) == 2
    assert needs[0]["need_type"] == "stuck_or_low_maturity_goal"
    assert needs[0]["goal_id"] == "g_stuck"
    assert needs[1]["need_type"] == "open_gap"


@pytest.mark.unit
@pytest.mark.asyncio
async def test_consult_repointel_creates_cited_insight_and_changes_next_step(monkeypatch):
    from case_engine import collaboration

    created = {"claims": [], "gaps": [], "actions": []}

    class FakeClient:
        is_available = True

        def resolve_repo_id(self):
            return "repo_dhriti"

        def search_code(self, q, repo_id=None, limit=5):
            return [{"file_path": "dhriti/capability.py", "symbol": "run_block", "line": 234, "snippet": "exec(code_text, {}, local_env)"}]

        def get_findings(self, repo_id=None, file_path=None, severity=None, limit=5):
            return [{"severity": "critical", "rule_id": "ruff-S102", "file_path": "dhriti/capability.py", "line": 234, "message": "Use of `exec` detected"}]

        def check_goal_code_maturity(self, gid, stmt, kind, success_criteria=None):
            return SimpleNamespace(suggested_maturity="partial", candidate_symbols=["run_block"])

    monkeypatch.setattr(collaboration, "_safe_repo_client", lambda repo=None: FakeClient())
    monkeypatch.setattr(
        collaboration,
        "compute_case_needs",
        lambda cid, repo=None: _async_val([{"need_type": "stuck_or_low_maturity_goal", "priority": 1, "goal_id": "g1", "statement": "Sandbox capability execution", "query": "capability exec"}]),
    )

    async def fake_source(*a, **k):
        return SimpleNamespace(source_id="src_1")

    async def fake_ingest(*a, **k):
        return SimpleNamespace(evidence_id="ev_1")

    async def fake_claim(**kw):
        created["claims"].append(kw)
        return SimpleNamespace(claim_id="cl_1")

    async def fake_gap(**kw):
        created["gaps"].append(kw)
        return SimpleNamespace(gap_id="gap_new")

    async def fake_action(*a, **kw):
        created["actions"].append((a, kw))
        return SimpleNamespace(action_id="act_new")

    monkeypatch.setattr("case_engine.evidence._create_source", fake_source)
    monkeypatch.setattr("case_engine.evidence._get_or_create_source", fake_source)
    monkeypatch.setattr("case_engine.evidence.ingest_evidence", fake_ingest)
    monkeypatch.setattr("case_engine.claim.create_claim", fake_claim)
    monkeypatch.setattr("case_engine.information_gap.create_gap", fake_gap)
    monkeypatch.setattr("case_engine.action.create_action", fake_action)
    monkeypatch.setattr("case_engine.llm.llm_available", lambda: False)

    out = await collaboration.consult_repointel_for_need("case_1", repo="dhriti-repo")
    assert out["status"] == "consulted"
    assert out["verdict"] == "explains_blocker"
    assert "dhriti/capability.py:234" in out["insight"]
    assert created["claims"][0]["claim_type"] == "INTERPRETATION"
    assert created["claims"][0]["supporting_evidence_ids"] == ["ev_1"]
    assert len(created["actions"]) == 1
    assert created["actions"][0][1]["target"] == "dhriti/capability.py:234"
    assert len(created["gaps"]) == 1


async def _async_val(v):
    return v


@pytest.mark.unit
@pytest.mark.asyncio
async def test_record_agent_note_and_briefing_and_routes(monkeypatch):
    from case_engine import collaboration
    from app.routes.reasoning import router
    from app.mcp import tools_registry as reg

    paths = {getattr(r, "path", "") for r in router.routes}
    assert "/cases/{case_id}/briefing" in paths
    assert "/cases/{case_id}/consult-repointel" in paths
    assert "/cases/{case_id}/agent-note" in paths
    assert {"ice_consult_repointel", "ice_case_briefing", "ice_record_agent_note"}.issubset(reg.TOOLS)

    recorded = []

    async def fake_source(*a, **k):
        return SimpleNamespace(source_id="src_n")

    async def fake_ingest(**kw):
        recorded.append(kw["content"])
        return SimpleNamespace(evidence_id="ev_n")

    async def fake_claim(**kw):
        return SimpleNamespace(claim_id="cl_n")

    async def fake_gap(**kw):
        return SimpleNamespace(gap_id="gap_help")

    monkeypatch.setattr("case_engine.evidence._create_source", fake_source)
    monkeypatch.setattr("case_engine.evidence._get_or_create_source", fake_source)
    monkeypatch.setattr("case_engine.evidence.ingest_evidence", fake_ingest)
    monkeypatch.setattr("case_engine.claim.create_claim", fake_claim)
    monkeypatch.setattr("case_engine.information_gap.create_gap", fake_gap)

    res = await collaboration.record_agent_note(
        "case_1", kind="help_request", summary="Need human check on SPOT_CHECK", rationale="17 verdicts pending", author="antigravity"
    )
    assert res["status"] == "recorded"
    assert res["gap_id"] == "gap_help"
    assert "[agent_help_request | antigravity]" in recorded[0]

    monkeypatch.setattr("case_engine.case.get_case_summary", lambda cid: _async_val({"title": "Demo", "status": "open", "leading_hypothesis": None, "next_action": None}))
    monkeypatch.setattr("case_engine.claim.get_claims_for_case", lambda cid: _async_val([SimpleNamespace(status="ACTIVE", statement=recorded[0])]))
    monkeypatch.setattr("case_engine.information_gap.list_gaps_for_case", lambda cid, resolved=False: _async_val([]))
    monkeypatch.setattr("case_engine.contradiction.get_active_contradictions", lambda cid: _async_val([]))
    monkeypatch.setattr("case_engine.goals.list_goals", lambda cid, include_superseded=False: _async_val([]))
    monkeypatch.setattr("case_engine.action.get_pending_actions", lambda cid: _async_val([]))

    brief = await collaboration.build_case_briefing("case_1")
    assert brief["found"]["agent_notes"] == [recorded[0]]
    assert brief["needs_you"]["help_requests"] == [recorded[0]]


@pytest.mark.unit
@pytest.mark.asyncio
async def test_briefing_flags_stale_insights_and_webhook_debounces(monkeypatch):
    from app.routes import repointel as ri_route
    from case_engine import collaboration

    class FakeClient:
        is_available = True

        def list_repositories(self):
            return [{"repo_id": "repo_1", "commit_hash": "newsha999999", "last_indexed_at": "2026-12-03T03:00:00Z"}]

    monkeypatch.setattr(collaboration, "_safe_repo_client", lambda repo=None: FakeClient())
    monkeypatch.setattr("case_engine.case.get_case_summary", lambda cid: _async_val({"title": "Demo", "status": "open", "leading_hypothesis": None, "next_action": None}))
    monkeypatch.setattr("case_engine.claim.get_claims_for_case", lambda cid: _async_val([
        SimpleNamespace(
            claim_id="cl_stale",
            status="ACTIVE",
            statement="[ICE-RepoIntel insight | explains_blocker] Found exec() in capability.py",
            scope={"repo_id": "repo_1", "commit_hash": "oldsha111111"},
        )
    ]))
    monkeypatch.setattr("case_engine.information_gap.list_gaps_for_case", lambda cid, resolved=False: _async_val([]))
    monkeypatch.setattr("case_engine.contradiction.get_active_contradictions", lambda cid: _async_val([]))
    monkeypatch.setattr("case_engine.goals.list_goals", lambda cid, include_superseded=False: _async_val([]))
    monkeypatch.setattr("case_engine.action.get_pending_actions", lambda cid: _async_val([]))

    brief = await collaboration.build_case_briefing("case_1")
    assert len(brief["unsure"]["stale_insights"]) == 1
    assert brief["unsure"]["stale_insights"][0]["indexed_commit"] == "oldsha111111"
    assert brief["unsure"]["stale_insights"][0]["current_commit"] == "newsha999999"

    ri_route._WEBHOOK_LAST_RAN.clear()
    assert ri_route._debounce_allow("cycle:c1", window_seconds=60.0) is True
    assert ri_route._debounce_allow("cycle:c1", window_seconds=60.0) is False
    assert ri_route._debounce_allow("cycle:c2", window_seconds=60.0) is True


@pytest.mark.unit
@pytest.mark.asyncio
async def test_consult_scopes_findings_to_matched_files_and_includes_case_memory(monkeypatch):
    from case_engine import collaboration

    captured_prompts = []

    class FakeClient:
        is_available = True

        def resolve_repo_id(self):
            return "repo_dhriti"

        def list_repositories(self):
            return [{"repo_id": "repo_dhriti", "commit_hash": "abc123", "last_indexed_at": "2026-12-03T00:00:00Z"}]

        def search_code(self, query, repo_id=None, limit=5):
            return [{"file_path": "dashboard/app.js", "symbol": "syncDashboardTruth", "snippet": "setInterval(syncDashboardTruth, 15000)"}]

        def get_findings(self, repo_id=None, severity=None, file_path=None, limit=5):
            if file_path == "dashboard/app.js":
                return [{"severity": "major", "rule_id": "stale-poll", "file_path": "dashboard/app.js", "line": 4320, "message": "Overwrites memory"}]
            return [{"severity": "critical", "rule_id": "unrelated-crit", "file_path": "other/file.py", "line": 1, "message": "Unrelated"}]

        def check_goal_code_maturity(self, goal_id, statement, kind, success_criteria=None):
            return SimpleNamespace(suggested_maturity="partial", candidate_symbols=["syncDashboardTruth"])

    async def fake_llm(prompt, **kwargs):
        captured_prompts.append(prompt)
        return {
            "verdict": "not_a_real_verdict",
            "insight": "syncDashboardTruth overwrites RAM edits.",
            "citations": [
                {"file_path": "dashboard/app.js", "line": 4320, "symbol": "syncDashboardTruth"},
                {"file_path": "hallucinated/ghost.py", "line": 1, "symbol": "nope"},
            ],
            "recommended_action_target": "dashboard/app.js:4320",
            "recommended_action_rationale": "Persist edits",
        }

    monkeypatch.setattr(collaboration, "_safe_repo_client", lambda repo=None: FakeClient())
    monkeypatch.setattr("case_engine.goals.get_goal", lambda gid: _async_val({"goal_id": gid, "statement": "Fix checklist sync wipe", "success_criteria": "persist"}))
    monkeypatch.setattr("case_engine.evidence._create_source", lambda *a, **k: _async_val(SimpleNamespace(source_id="src_1")))
    monkeypatch.setattr("case_engine.evidence.ingest_evidence", lambda *a, **k: _async_val(SimpleNamespace(evidence_id="ev_1")))
    monkeypatch.setattr("case_engine.claim.create_claim", lambda *a, **k: _async_val(SimpleNamespace(claim_id="c_1")))
    monkeypatch.setattr("case_engine.claim.get_claims_for_case", lambda cid: _async_val([SimpleNamespace(status="ACTIVE", statement="[agent_decision | claude] Keep SQLite source of truth")]))
    monkeypatch.setattr("case_engine.hypothesis.list_hypotheses_for_case", lambda cid: _async_val([SimpleNamespace(statement="15s polling overwrites in-memory tasks")]))
    monkeypatch.setattr("case_engine.llm.llm_available", lambda: True)
    monkeypatch.setattr("case_engine.llm._call_llm_json", fake_llm)

    res = await collaboration.consult_repointel_for_need("case_1", goal_id="g1", repo="dhriti-repo")
    assert res["status"] == "consulted"
    assert res["verdict"] == "insufficient_code_evidence"
    assert len(captured_prompts) == 1
    assert "15s polling overwrites in-memory tasks" in captured_prompts[0]
    assert "[agent_decision | claude]" in captured_prompts[0]
    assert "other/file.py" not in captured_prompts[0]
    assert [c["file_path"] for c in res["citations"]] == ["dashboard/app.js"]
