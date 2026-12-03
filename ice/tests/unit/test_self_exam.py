"""Unit tests for Step 2: guide-turned-inward self-examination with external referee."""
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
async def test_self_exam_discards_unconfirmed_doubts_and_updates_bandit(monkeypatch, tmp_path):
    from case_engine import self_exam

    monkeypatch.setattr(self_exam, "BANDIT_PATH", tmp_path / "self_exam.json")
    monkeypatch.setattr("case_engine.claim.get_claims_for_case", lambda cid: _async_val([]))
    monkeypatch.setattr("case_engine.hypothesis.list_hypotheses_for_case", lambda cid: _async_val([]))
    monkeypatch.setattr("case_engine.contradiction.get_active_contradictions", lambda cid: _async_val([]))
    monkeypatch.setattr("case_engine.information_gap.list_gaps_for_case", lambda cid, resolved=False: _async_val([]))

    out = await self_exam.run_self_examination("case_1", angle="assumption_check")
    assert out["status"] == "checked_clean"
    assert out["confirmed_doubt"] is False
    stats = self_exam._load_bandit()
    assert stats["assumption_check"] == [1.0, 2.0]


@pytest.mark.unit
@pytest.mark.asyncio
async def test_self_exam_creates_gap_only_when_external_referee_confirms(monkeypatch, tmp_path):
    from case_engine import self_exam

    monkeypatch.setattr(self_exam, "BANDIT_PATH", tmp_path / "self_exam.json")
    created_gaps = []

    class FakeClient:
        is_available = True

        def resolve_repo_id(self):
            return "repo_dhriti"

        def get_findings(self, repo_id=None, severity=None, file_path=None, limit=5):
            return [{"severity": "critical", "rule_id": "ruff-S102", "file_path": "dhriti/capability.py", "line": 234, "message": "Use of `exec` detected"}]

    monkeypatch.setattr("case_engine.repointel_client.RepoIntelClient", lambda repo=None: FakeClient())
    monkeypatch.setattr("case_engine.claim.get_claims_for_case", lambda cid: _async_val([]))
    monkeypatch.setattr("case_engine.hypothesis.list_hypotheses_for_case", lambda cid: _async_val([]))
    monkeypatch.setattr("case_engine.contradiction.get_active_contradictions", lambda cid: _async_val([]))
    monkeypatch.setattr("case_engine.information_gap.list_gaps_for_case", lambda cid, resolved=False: _async_val([]))
    monkeypatch.setattr("case_engine.goals.list_goals", lambda cid, include_superseded=False: _async_val([{"goal_id": "g1", "status": "active", "statement": "Replace exec() in dhriti/capability.py"}]))

    async def fake_create_gap(**kw):
        created_gaps.append(kw)
        return SimpleNamespace(gap_id="gap_se_1")

    monkeypatch.setattr("case_engine.information_gap.create_gap", fake_create_gap)

    out = await self_exam.run_self_examination("case_1", repo="dhriti-repo", angle="code_reality")
    assert out["status"] == "doubt_confirmed"
    assert out["confirmed_doubt"] is True
    assert out["gap_id"] == "gap_se_1"
    assert created_gaps and "dhriti/capability.py:234" in created_gaps[0]["needed_evidence"]
    stats = self_exam._load_bandit()
    assert stats["code_reality"] == [2.0, 1.0]


@pytest.mark.unit
@pytest.mark.asyncio
async def test_self_exam_ignores_unrelated_critical_finding(monkeypatch, tmp_path):
    from case_engine import self_exam

    monkeypatch.setattr(self_exam, "BANDIT_PATH", tmp_path / "self_exam.json")

    class FakeClient:
        is_available = True

        def resolve_repo_id(self):
            return "repo_dhriti"

        def search_code(self, q, repo_id=None, limit=4):
            return [{"file_path": "dashboard/app.js"}]

        def get_findings(self, repo_id=None, severity=None, file_path=None, limit=5):
            if file_path == "dashboard/app.js":
                return []
            return [{"severity": "critical", "rule_id": "ruff-S102", "file_path": "dhriti/unrelated.py", "line": 99, "message": "Unrelated warning"}]

    monkeypatch.setattr("case_engine.repointel_client.RepoIntelClient", lambda repo=None: FakeClient())
    monkeypatch.setattr("case_engine.claim.get_claims_for_case", lambda cid: _async_val([]))
    monkeypatch.setattr("case_engine.hypothesis.list_hypotheses_for_case", lambda cid: _async_val([]))
    monkeypatch.setattr("case_engine.contradiction.get_active_contradictions", lambda cid: _async_val([]))
    monkeypatch.setattr("case_engine.information_gap.list_gaps_for_case", lambda cid, resolved=False: _async_val([]))
    monkeypatch.setattr("case_engine.goals.list_goals", lambda cid, include_superseded=False: _async_val([{"goal_id": "g1", "status": "active", "statement": "Wire dashboard/app.js Vidura search"}]))

    out = await self_exam.run_self_examination("case_1", repo="dhriti-repo", angle="code_reality")
    assert out["status"] == "checked_clean"
    assert out["confirmed_doubt"] is False


async def _async_val(v):
    return v
