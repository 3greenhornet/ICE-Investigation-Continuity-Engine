"""Unit tests for the conversational orchestrator and /ask route."""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ICE_ROOT = Path(__file__).resolve().parents[2]
if str(ICE_ROOT) not in sys.path:
    sys.path.insert(0, str(ICE_ROOT))


@pytest.mark.unit
def test_is_status_only_query():
    from case_engine.orchestrator import is_status_only_query

    assert is_status_only_query("status") is True
    assert is_status_only_query("What is the current state?") is True
    assert is_status_only_query("Latency spiked after deploy") is False


@pytest.mark.unit
@pytest.mark.asyncio
async def test_orchestrate_input_investigate(monkeypatch):
    from case_engine import orchestrator

    async def fake_get_case(cid):
        return SimpleNamespace(case_id=cid, title="Test")

    async def fake_create_source(*a, **k):
        return SimpleNamespace(source_id="src_1")

    async def fake_ingest(*a, **k):
        return SimpleNamespace(evidence_id="ev_1")

    async def fake_extract(ev_id):
        return [SimpleNamespace(claim_id="cl_1")]

    async def fake_cycle(cid, **kwargs):
        assert kwargs["enable_induction"] is True
        assert kwargs["enable_workspace"] is True
        return {
            "leading_hypothesis": {"hypothesis_id": "h1", "statement": "Pool exhausted", "confidence": 0.72},
            "hypothesis_changes": [],
            "new_contradictions": [],
            "new_gaps": ["g1"],
            "recommended_action": {"action_type": "INSPECT", "target": "pool.py", "rationale": "check size"},
        }

    monkeypatch.setattr("case_engine.case.get_case", fake_get_case)
    monkeypatch.setattr("case_engine.evidence._create_source", fake_create_source)
    monkeypatch.setattr("case_engine.evidence.ingest_evidence", fake_ingest)
    monkeypatch.setattr("case_engine.claim.extract_claims", fake_extract)
    monkeypatch.setattr("case_engine.cycle.run_investigation_cycle", fake_cycle)
    monkeypatch.setattr("case_engine.llm.llm_available", lambda: False)
    monkeypatch.setattr(orchestrator, "_gather_code_context", lambda q, repo_id=None: [])

    res = await orchestrator.orchestrate_input("case_1", "DB connections timing out")
    assert res["mode"] == "investigate"
    assert res["evidence_id"] == "ev_1"
    assert res["claims_extracted"] == 1
    assert res["leading_hypothesis"]["statement"] == "Pool exhausted"
    assert "Pool exhausted" in res["answer"]


@pytest.mark.unit
def test_ask_route_registered():
    from app.routes.reasoning import router

    paths = {getattr(r, "path", "") for r in router.routes}
    assert "/cases/{case_id}/ask" in paths


@pytest.mark.unit
@pytest.mark.asyncio
async def test_orchestrator_routes_lightweight_intents_without_cycle(monkeypatch):
    from case_engine import orchestrator

    assert orchestrator.classify_input_intent("hello") == "conversation"
    assert orchestrator.classify_input_intent("where in dhriti/capability.py is exec?") == "code_question"
    assert orchestrator.classify_input_intent("note: cache TTL is 60s") == "observation"
    assert orchestrator.classify_input_intent("DB connections timing out") == "investigate"

    called = {"ingest": 0, "cycle": 0}
    monkeypatch.setattr("case_engine.case.get_case", lambda cid: _async_val(SimpleNamespace(case_id=cid)))
    monkeypatch.setattr("case_engine.hypothesis.list_hypotheses_for_case", lambda cid: _async_val([]))
    monkeypatch.setattr("case_engine.contradiction.get_active_contradictions", lambda cid: _async_val([]))
    monkeypatch.setattr("case_engine.information_gap.list_gaps_for_case", lambda cid, resolved=False: _async_val([]))
    monkeypatch.setattr("case_engine.next_best_action.select_next_best_action", lambda cid: _async_val(None))
    monkeypatch.setattr("case_engine.evidence.ingest_evidence", lambda *a, **k: called.__setitem__("ingest", 1))
    monkeypatch.setattr("case_engine.cycle.run_investigation_cycle", lambda *a, **k: called.__setitem__("cycle", 1))
    monkeypatch.setattr("case_engine.llm.llm_available", lambda: False)
    monkeypatch.setattr(orchestrator, "_gather_code_context", lambda q, repo_id=None: [{"file_path": "dhriti/capability.py", "symbol": "run"}])

    conv = await orchestrator.orchestrate_input("case_1", "hello")
    assert conv["mode"] == "conversation"
    code_q = await orchestrator.orchestrate_input("case_1", "where in dhriti/capability.py is exec?")
    assert code_q["mode"] == "code_question"
    assert code_q["code_context"]
    assert called == {"ingest": 0, "cycle": 0}


@pytest.mark.unit
@pytest.mark.asyncio
async def test_orchestrate_status_with_real_hypothesis_model(monkeypatch):
    """Status queries must resolve confidence from HypothesisVersion (Hypothesis has no .confidence)."""
    from datetime import datetime, timezone
    from case_engine import orchestrator
    from case_engine.schemas import Hypothesis

    now = datetime.now(timezone.utc)
    h1 = Hypothesis(
        hypothesis_id="h_1",
        case_id="case_1",
        statement="Primary cause",
        normalized_statement="primary cause",
        status="PROPOSED",
        current_version_id="hv_1",
        created_at=now,
    )
    h2 = Hypothesis(
        hypothesis_id="h_2",
        case_id="case_1",
        statement="Secondary cause",
        normalized_statement="secondary cause",
        status="PROPOSED",
        current_version_id="hv_2",
        created_at=now,
    )
    versions = {"h_1": SimpleNamespace(confidence=0.25), "h_2": SimpleNamespace(confidence=0.72)}

    monkeypatch.setattr("case_engine.case.get_case", lambda cid: _async_val(SimpleNamespace(case_id=cid)))
    monkeypatch.setattr("case_engine.hypothesis.list_hypotheses_for_case", lambda cid: _async_val([h1, h2]))
    monkeypatch.setattr("case_engine.hypothesis.get_current_version", lambda hid: _async_val(versions[hid]))
    monkeypatch.setattr("case_engine.contradiction.get_active_contradictions", lambda cid: _async_val([]))
    monkeypatch.setattr("case_engine.information_gap.list_gaps_for_case", lambda cid, resolved=False: _async_val([]))
    monkeypatch.setattr("case_engine.next_best_action.select_next_best_action", lambda cid: _async_val(None))
    monkeypatch.setattr("case_engine.llm.llm_available", lambda: False)

    res = await orchestrator.orchestrate_input("case_1", "status")
    assert res["mode"] == "status"
    assert res["leading_hypothesis"] == {"hypothesis_id": "h_2", "statement": "Secondary cause", "confidence": 0.72}


async def _async_val(v):
    return v
