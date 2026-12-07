"""case_engine.autopilot: ICE chooses and runs its own mechanisms, and learns which ones pay off."""
from __future__ import annotations

import random
from dataclasses import replace

import pytest

from case_engine import autopilot as ap

pytestmark = pytest.mark.unit


def _snap(**kw) -> ap.Snapshot:
    base = dict(case_id="case_x", title="RepoIntel: demo", case_type="research", status="open", event_seq=10,
                last_event_at=None, evidence=5, evidence_unextracted=0, claims=0, claims_after_cursor=0,
                hypotheses=0, contradictions_active=0, gaps_open=0, actions_approved=0, goals=1,
                goals_unchecked_24h=0, goals_vague=0, maturity_sum=0, causal_edges=0, predictions_open=0, repo="demo")
    base.update(kw)
    return ap.Snapshot(**base)


def _names(cands):
    return [c["ks"].name for c in cands]


def test_reward_is_progress_per_cost_in_unit_interval():
    assert ap.reward(0, 0, 0) == 0.0
    assert 0 < ap.reward(1, 0, 5) < ap.reward(1, 0, 0) < ap.reward(3, 0, 0) < 1
    assert ap.reward(0, 1, 0) > ap.reward(1, 0, 0)      # a goal maturing counts double


def test_triggers_follow_the_case_state():
    st = {"stats": {}, "cases": {}, "journal": []}
    s = _snap(evidence_unextracted=4)
    assert "extract_claims" in _names(ap._candidates([s], st, autonomy=1, llm_left=10))
    s2 = _snap(claims=6, claims_after_cursor=6)
    names = _names(ap._candidates([s2], st, autonomy=1, llm_left=10))
    assert {"check_contradictions", "induce_hypotheses"} <= set(names) and "extract_claims" not in names


def test_autonomy_and_llm_budget_gate_mechanisms():
    st = {"stats": {}, "cases": {}, "journal": []}
    s = _snap(evidence_unextracted=3, gaps_open=2, goals=0, actions_approved=1, hypotheses=1)
    assert _names(ap._candidates([s], st, autonomy=0, llm_left=10)) == []
    low = set(_names(ap._candidates([s], st, autonomy=1, llm_left=10)))
    assert "research_open_gap" not in low and "form_goals" not in low and "execute_readonly_actions" not in low
    high = set(_names(ap._candidates([s], st, autonomy=3, llm_left=10)))
    assert {"research_open_gap", "form_goals", "execute_readonly_actions"} <= high
    no_llm = ap._candidates([s], st, autonomy=3, llm_left=0)
    assert all(not c["ks"].uses_llm for c in no_llm) and no_llm


def test_a_mechanism_that_changed_nothing_sleeps_until_the_case_changes():
    st = {"stats": {}, "cases": {"case_x": {"asleep": {"extract_claims": 10}}}, "journal": []}
    s = _snap(evidence_unextracted=3, event_seq=10)
    assert "extract_claims" not in _names(ap._candidates([s], st, 1, 10))
    assert "extract_claims" in _names(ap._candidates([replace(s, event_seq=11)], st, 1, 10))


def test_focus_overrides_sleep_and_filters_candidates():
    st = {"stats": {}, "cases": {"case_x": {"asleep": {"extract_claims": 10}}}, "journal": []}
    s = _snap(evidence_unextracted=3, claims=4, claims_after_cursor=4, event_seq=10)
    focused = _names(ap._candidates([s], st, autonomy=1, llm_left=10, focus="extract_claims"))
    assert focused == ["extract_claims"]


def test_merge_and_save_preserves_concurrent_stats(tmp_path, monkeypatch):
    monkeypatch.setattr(ap, "STATE_PATH", tmp_path / "autopilot.json")
    ap._save({"stats": {"induce|debug": [2.0, 1.0]}, "cases": {"c0": {"visited_at": "x"}}, "journal": [{"m": 0}]})
    ap._merge_and_save("c1", {"visited_at": "y"}, "extract_claims|debug", 0.5, [], {"m": 1})
    loaded = ap._load()
    assert "induce|debug" in loaded["stats"]
    assert "extract_claims|debug" in loaded["stats"]
    assert "c0" in loaded["cases"] and "c1" in loaded["cases"]
    assert len(loaded["journal"]) == 2


def test_learned_value_steers_the_choice_and_scores_expose_factors():
    random.seed(0)
    st = {"stats": {"extract_claims|research": [40.0, 1.0], "check_contradictions|research": [1.0, 40.0]},
          "cases": {}, "journal": []}
    s = _snap(evidence_unextracted=2, claims=4, claims_after_cursor=4)
    wins = sum(ap._candidates([s], st, 1, 10)[0]["ks"].name == "extract_claims" for _ in range(50))
    assert wins >= 48
    f = ap._candidates([s], st, 1, 10)[0]["factors"]
    assert {"thompson_sample", "beta", "staleness"} <= set(f)


async def test_step_runs_the_best_mechanism_and_learns_from_measured_progress(monkeypatch, tmp_path):
    monkeypatch.setattr(ap, "STATE_PATH", tmp_path / "autopilot.json")
    import case_engine.action as action
    monkeypatch.setattr(action, "get_autonomy_level", lambda: 1)
    before, after = _snap(evidence_unextracted=2), _snap(evidence_unextracted=0, claims=5, event_seq=15)
    snaps = iter([before, after])

    async def fake_snapshot(case_id, cursor=None):
        return next(snaps)

    async def fake_run(s, mem):
        return {"evidence": 2, "claims": 5}

    async def zero(*a, **k):
        return 0

    async def progress(case_id, seq):
        return {"claim_extracted": 5, "decision_made": 1}

    monkeypatch.setattr(ap, "snapshot", fake_snapshot)
    monkeypatch.setattr(ap, "_llm_calls_since", zero)
    monkeypatch.setattr(ap, "_progress_since", progress)
    monkeypatch.setattr(ap, "KNOWLEDGE_SOURCES",
                        [replace(k, run=fake_run) if k.name == "extract_claims" else k
                         for k in ap.KNOWLEDGE_SOURCES])
    out = await ap.step(["case_x"])
    assert out["status"] == "ran" and out["mechanism"] == "extract_claims"
    assert out["why"] == "2 evidence items no claim cites"
    assert out["reward"] == round(ap.reward(ap.weighted_progress({"claim_extracted": 5}), 0, 0), 3)  # decision_made ignored
    a, b = ap._load()["stats"]["extract_claims|research"]
    assert a > 1.5 and b < 1.5
    assert ap.status()["recent"][0]["mechanism"] == "extract_claims"


async def test_step_is_off_at_autonomy_zero(monkeypatch):
    import case_engine.action as action
    monkeypatch.setattr(action, "get_autonomy_level", lambda: 0)
    assert (await ap.step(["case_x"]))["status"] == "off"


def test_goal_formation_waits_for_a_real_code_change_not_its_own_events(monkeypatch):
    """Live run 2026-12-02: form_goals counted its own goal_created events as 'the case changed' and
    created 12 goals in 30 s. It now waits for RepoIntel to re-index the repository."""
    monkeypatch.setattr(ap, "_repo_indexed_at", lambda repo: "2026-12-01T10:00:00")
    st = {"stats": {}, "cases": {"case_x": {"goals_formed_for_index": "2026-12-01T10:00:00"}}, "journal": []}
    s = _snap(goals=3, event_seq=99)
    assert "form_goals" not in _names(ap._candidates([s], st, 3, 10))
    monkeypatch.setattr(ap, "_repo_indexed_at", lambda repo: "2026-12-02T09:00:00")
    assert "form_goals" in _names(ap._candidates([s], st, 3, 10))
    assert "goal_created" not in ap.PROGRESS_EVENTS


async def test_a_mechanism_that_consumed_work_does_not_sleep(monkeypatch, tmp_path):
    monkeypatch.setattr(ap, "STATE_PATH", tmp_path / "autopilot.json")
    import case_engine.action as action
    monkeypatch.setattr(action, "get_autonomy_level", lambda: 1)
    s = _snap(claims=20, claims_after_cursor=20)

    async def fake_snapshot(case_id, cursor=None):
        return s

    async def scan(s_, mem):
        return {"claims_scanned": 4, "contradictions": 0, "consumed": 4}

    async def nothing(*a, **k):
        return {}

    async def zero(*a, **k):
        return 0

    monkeypatch.setattr(ap, "snapshot", fake_snapshot)
    monkeypatch.setattr(ap, "_llm_calls_since", zero)
    monkeypatch.setattr(ap, "_progress_since", nothing)
    monkeypatch.setattr(ap, "KNOWLEDGE_SOURCES",
                        [replace(k, run=scan) for k in ap.KNOWLEDGE_SOURCES if k.name == "check_contradictions"])
    out = await ap.step(["case_x"])
    assert out["reward"] == 0.0
    assert "check_contradictions" not in ap._load()["cases"]["case_x"].get("asleep", {})


async def test_planning_mechanisms_get_delayed_credit_when_their_actions_pay_off(monkeypatch, tmp_path):
    """Falsification only proposes actions (reward 0 when it runs). When one of its actions is later
    executed and yields evidence, falsification is credited too."""
    monkeypatch.setattr(ap, "STATE_PATH", tmp_path / "autopilot.json")
    import case_engine.action as action
    monkeypatch.setattr(action, "get_autonomy_level", lambda: 3)
    s = _snap(actions_approved=1)

    async def fake_snapshot(case_id, cursor=None):
        return s

    async def zero(*a, **k):
        return 0

    async def ev(*a, **k):
        return {"action_executed": 1}

    async def none_created(*a, **k):
        return []

    async def run_exec(s_, mem):
        return {"executed": 1, "consumed": 1, "evidence_by_action": {"act_1": 2}}

    monkeypatch.setattr(ap, "snapshot", fake_snapshot)
    monkeypatch.setattr(ap, "_llm_calls_since", zero)
    monkeypatch.setattr(ap, "_progress_since", ev)
    monkeypatch.setattr(ap, "_actions_created_since", none_created)
    monkeypatch.setattr(ap, "KNOWLEDGE_SOURCES", [replace(k, run=run_exec) for k in ap.KNOWLEDGE_SOURCES
                                                  if k.name == "execute_readonly_actions"])
    st = {"stats": {}, "cases": {"case_x": {"action_origin": {"act_1": "falsify_leading_hypothesis|research"}}},
          "journal": []}
    ap._save(st)
    out = await ap.step(["case_x"])
    assert out["delayed_credit"] == [{"to": "falsify_leading_hypothesis|research", "reward": round(ap.reward(ap.weighted_progress({"evidence_ingested": 2}), 0, 0), 3)}]
    a, b = ap._load()["stats"]["falsify_leading_hypothesis|research"]
    # Credited, but capped like direct evidence volume (2 hits no longer count as a near-full win).
    assert 1.2 < a < 1.8


def test_predictions_are_checked_when_new_claims_arrive():
    st = {"stats": {}, "cases": {"case_x": {"predictions_checked_at_claims": 10}}, "journal": []}
    assert "check_predictions" not in _names(ap._candidates([_snap(predictions_open=5, claims=10)], st, 1, 10))
    assert "check_predictions" in _names(ap._candidates([_snap(predictions_open=5, claims=14)], st, 1, 10))
    assert "check_predictions" not in _names(ap._candidates([_snap(predictions_open=0, claims=14)], st, 1, 10))


def test_usefulness_weights_favor_resolutions_over_raw_extraction():
    res_score = ap.weighted_progress({"information_gap_resolved": 1, "hypothesis_prediction_resolved": 1})
    spam_score = ap.weighted_progress({"claim_extracted": 10})
    assert res_score > spam_score
    assert ap.reward(res_score, 0, 1) > ap.reward(spam_score, 0, 1)
