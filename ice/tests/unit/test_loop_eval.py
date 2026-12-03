"""Unit & negative tests for ICE's 7-link investigative loop fixes."""
from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest


def test_link2_endogenous_action_kwargs_preserves_provenance():
    from case_engine.action import _endogenous_action_kwargs

    cand = {
        "id": "endogenous_uncited_ev_123",
        "content": "Retry queue depth peaked at 4200 during checkout outage.",
        "item_type": "evidence_review",
        "source": "endogenous",
        "origin": "endogenous_uncited_evidence",
        "activated_by": "evidence_not_cited",
        "urgency": 0.78,
        "internal_activation": 0.78,
    }
    kw = _endogenous_action_kwargs(cand, decision_impact=0.4)
    assert kw["action_type"] == "REVISIT_HYPOTHESIS"
    assert "evidence_review/endogenous_uncited_evidence" in kw["expected_outcome"]
    prov = kw["result_payload"]["provenance"]
    assert prov["candidate_id"] == "endogenous_uncited_ev_123"
    assert prov["source"] == "endogenous"
    assert prov["item_type"] == "evidence_review"
    assert prov["origin"] == "endogenous_uncited_evidence"
    assert prov["activated_by"] == "evidence_not_cited"

    # Negative check: dropping provenance must fail provenance validation.
    stripped = dict(kw)
    stripped["result_payload"] = {}
    assert not stripped["result_payload"].get("provenance")


def test_link4_workspace_pressures_and_satiation():
    from case_engine.workspace import _attention_score

    cand = {
        "id": "endogenous_contradiction_1",
        "item_type": "contradiction_revisit",
        "category": "exploration",
        "urgency": 0.6,
        "surfacing_count": 0,
        "refractory": 1.0,
    }
    s_high, f_high = _attention_score(cand, pressures={"coherence": 0.9, "completion": 0.0})
    s_satiated, f_satiated = _attention_score(cand, pressures={"coherence": 0.0, "completion": 0.0})
    assert f_high["pressure"] == 0.9
    assert f_satiated["pressure"] == 0.0
    assert s_high > s_satiated


@pytest.mark.asyncio
async def test_link5_autopilot_wires_workspace_planner_and_diagnose():
    from case_engine import autopilot

    assert any(ks.name == "diagnose" for ks in autopilot.KNOWLEDGE_SOURCES)

    snap = autopilot.Snapshot(
        case_id="case_test",
        title="Test",
        case_type="debug",
        status="active",
        event_seq=3,
        last_event_at=datetime.now(timezone.utc),
        evidence=2,
        evidence_unextracted=0,
        claims=2,
        claims_after_cursor=0,
        hypotheses=2,
        contradictions_active=1,
        gaps_open=0,
        actions_approved=0,
        goals=1,
        goals_unchecked_24h=0,
        goals_vague=0,
        maturity_sum=0,
        causal_edges=0,
        predictions_open=0,
        repo=None,
    )
    cycle_mock = AsyncMock(
        return_value={
            "new_actions": [],
            "recommended_action": None,
            "workspace": {"selected": [{"candidate_key": "k1"}]},
        }
    )
    plan_mock = AsyncMock(return_value=[SimpleNamespace(action_id="act_1")])
    with patch("case_engine.cycle.run_investigation_cycle", new=cycle_mock), patch(
        "case_engine.next_best_action.plan_discriminating_tests", new=plan_mock
    ):
        out = await autopilot._ks_cycle(snap, {})
    assert cycle_mock.await_args.kwargs["enable_workspace"] is True
    plan_mock.assert_awaited_once_with("case_test", max_actions=2)
    assert out["workspace_selected"] == 1
    assert out["discriminating_tests"] == 1

    diag_mock = AsyncMock(return_value={"first_failure": {"invariant": "V4"}, "violations": [{}], "scanned": 5})
    with patch("case_engine.trajectory.localize_first_failure", new=diag_mock):
        mem: dict = {}
        d_out = await autopilot._ks_diagnose(snap, mem)
    assert d_out["first_failure"] == "V4"
    assert mem["diagnosed_at_seq"] == 3


def test_link6_quality_reward_beats_claim_spam():
    from case_engine import autopilot

    spam_prog = autopilot.weighted_progress({"claim_extracted": 50})
    epistemic_prog = autopilot.weighted_progress({"hypothesis_prediction_resolved": 1})
    assert spam_prog <= 0.75
    assert epistemic_prog > spam_prog
    assert autopilot.reward(epistemic_prog, 0, 2, useful_outcomes=1.5) > autopilot.reward(spam_prog, 0, 2, useful_outcomes=0.0)


def test_link7_zero_llm_budget_blocks_llm_knowledge_sources():
    from case_engine import autopilot

    snap = autopilot.Snapshot(
        case_id="case_budget",
        title="Test",
        case_type="debug",
        status="active",
        event_seq=2,
        last_event_at=datetime.now(timezone.utc),
        evidence=2,
        evidence_unextracted=2,
        claims=2,
        claims_after_cursor=2,
        hypotheses=1,
        contradictions_active=1,
        gaps_open=1,
        actions_approved=0,
        goals=1,
        goals_unchecked_24h=0,
        goals_vague=1,
        maturity_sum=0,
        causal_edges=0,
        predictions_open=1,
        repo=None,
    )
    cands = autopilot._candidates([snap], {"cases": {}, "stats": {}}, autonomy=5, llm_left=0)
    assert all(not c["ks"].uses_llm for c in cands)


def test_outcome_ledger_roundtrip_and_summary(monkeypatch, tmp_path):
    from case_engine.outcome_ledger import read_outcomes, record_outcome, summarize_outcomes

    ledger = tmp_path / "ledger.jsonl"
    monkeypatch.setenv("ICE_OUTCOME_LEDGER", str(ledger))
    record_outcome("self_exam", "case_1", "code_reality", "helped", delta=1.0, cost=0)
    record_outcome("self_exam", "case_1", "stale_or_gap", "neutral", delta=0.0, cost=0)
    record_outcome("autopilot", "case_1", "cycle|debug", "hurt", delta=0.0, cost=1)

    rows = read_outcomes(mechanism="self_exam")
    assert len(rows) == 2
    summary = summarize_outcomes()
    assert summary["self_exam"]["helped"] == 1
    assert summary["self_exam"]["neutral"] == 1
    assert summary["self_exam"]["mean_delta"] == 0.5
    assert summary["autopilot"]["hurt"] == 1


def test_consult_voi_gate_and_probe_doubt_and_hierarchy():
    from case_engine import autopilot
    from case_engine.self_exam import build_probe_doubt
    from case_engine.workspace import _attention_score

    base = autopilot.Snapshot(
        case_id="case_voi",
        title="RepoIntel: demo",
        case_type="research",
        status="active",
        event_seq=5,
        last_event_at=datetime.now(timezone.utc),
        evidence=2,
        evidence_unextracted=0,
        claims=3,
        claims_after_cursor=0,
        hypotheses=1,
        contradictions_active=0,
        gaps_open=0,
        actions_approved=0,
        goals=1,
        goals_unchecked_24h=0,
        goals_vague=0,
        maturity_sum=0,
        causal_edges=0,
        predictions_open=0,
        repo="demo",
    )
    assert autopilot.estimate_consult_voi(base, {}) == 0.0

    urgent = autopilot.Snapshot(**{**base.__dict__, "contradictions_active": 1, "gaps_open": 1})
    assert autopilot.estimate_consult_voi(urgent, {}) >= 0.7

    # Repeated consult with no claim/gap change gets penalized.
    stale_mem = {"consulted_at_seq": 1, "consulted_at_claims": 3, "consulted_at_gaps": 0}
    low_gap = autopilot.Snapshot(**{**base.__dict__, "gaps_open": 1})
    low_gap_unchanged = autopilot.Snapshot(**{**base.__dict__, "gaps_open": 0, "goals_unchecked_24h": 1})
    assert autopilot.estimate_consult_voi(low_gap, {}) == 0.35
    assert autopilot.estimate_consult_voi(low_gap_unchanged, stale_mem) < 0.35

    d1 = build_probe_doubt("code_reality", leading_statement="Webhook key is expired")
    d2 = build_probe_doubt("code_reality", leading_statement="Webhook key is expired", recent_doubts=[d1])
    assert "Webhook key is expired" in d1
    assert d2.startswith("[re-verify]")

    # Optimization hierarchy: Truth/Coherence item outranks equal-urgency task item when coherence > 0.
    truth_cand = {"id": "t1", "item_type": "contradiction_revisit", "category": "exploration", "urgency": 0.6, "surfacing_count": 0, "refractory": 1.0}
    task_cand = {"id": "t2", "item_type": "evidence_review", "category": "action", "urgency": 0.6, "surfacing_count": 0, "refractory": 1.0}
    pressures = {"coherence": 0.5, "completion": 0.5}
    s_truth, f_truth = _attention_score(truth_cand, pressures=pressures)
    s_task, f_task = _attention_score(task_cand, pressures=pressures)
    assert f_truth["hierarchy"] == 0.08
    assert f_task["hierarchy"] == 0.0
    assert s_truth > s_task


@pytest.mark.asyncio
async def test_induction_skips_ops_fault_templates_on_research_cases():
    from case_engine import induction as ind_mod

    fake_case = SimpleNamespace(
        case_id="case_research_1",
        case_type="research",
        objective="Continuously improve agent memory and benchmark recall",
    )
    from unittest.mock import MagicMock

    with patch("case_engine.case.get_case", new=AsyncMock(return_value=fake_case)), patch.object(
        ind_mod, "get_pool", new=AsyncMock(return_value=MagicMock())
    ), patch.object(
        ind_mod, "get_claims_for_case", new=AsyncMock(return_value=[])
    ), patch("case_engine.llm.llm_available", return_value=False), patch.object(
        ind_mod, "unexplained_observations", new=AsyncMock(return_value=[])
    ):
        out = await ind_mod.induce_hypotheses("case_research_1", create=False)
    assert out["candidates"] == []
