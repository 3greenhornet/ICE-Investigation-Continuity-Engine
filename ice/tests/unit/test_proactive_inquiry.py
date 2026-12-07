"""Unit tests (no DB) for the proactive-inquiry pass's pure logic:
critique_policy, question routing, briefing ranking, objective overlap.
The DB-backed contracts live in tests/integration/test_agent_provenance.py
and tests/integration/test_question_protocol.py."""

import random

import pytest

pytestmark = pytest.mark.unit


def test_critique_policy_matrix():
    from case_engine.goals import critique_policy

    # questions and critique artifacts are exempt at every origin
    for origin in ("agent_proposal", "ice_proposal", "ice_inference",
                   "developer_statement", "developer_confirmed", "repo_observation"):
        assert critique_policy(origin, "open_question") == "exempt"
        assert critique_policy(origin, "risk") == "exempt"
        assert critique_policy(origin, "alternative") == "exempt"
    # machine-proposed commitments are mandatory
    for origin in ("agent_proposal", "ice_proposal", "ice_inference"):
        for kind in ("goal", "need", "requirement", "quality_objective", "milestone", "decision"):
            assert critique_policy(origin, kind) == "mandatory"
    # human- and repo-stated commitments are advisory
    for origin in ("developer_statement", "developer_confirmed", "repo_observation"):
        assert critique_policy(origin, "goal") == "advisory"


def test_route_question_matches_whom_to_ask_table():
    from case_engine.questions import route_question

    assert "developer" in route_question("user", "user")
    assert "agent" in route_question("agent", "user")
    assert "RepoIntel" in route_question("repointel", "tool")
    assert "memory" in route_question("ice", "memory")
    assert "memory first" in route_question("ice", "memory")
    assert "research" in route_question("external", "user")
    # unknown recipient degrades to the developer, never crashes
    assert "developer" in route_question("nonsense", "user")


def test_briefing_ranking_urgency_then_ev():
    from case_engine.questions import next_questions_for_briefing

    qs = [
        {"question_id": "a", "question": "low value", "status": "proposed",
         "expected_value": 0.1, "urgency": "low"},
        {"question_id": "b", "question": "high value", "status": "proposed",
         "expected_value": 0.85, "urgency": "normal"},
        {"question_id": "c", "question": "urgent", "status": "proposed",
         "expected_value": 0.4, "urgency": "high"},
        {"question_id": "d", "question": "already answered", "status": "answered",
         "expected_value": 0.99, "urgency": "high"},
        {"question_id": "e", "question": "dismissed", "status": "dismissed",
         "expected_value": 0.99, "urgency": "high"},
    ]
    out = next_questions_for_briefing(qs, limit=3)
    ids = [q["question_id"] for q in out]
    assert ids == ["c", "b", "a"], "urgency first, then EV, open questions only"
    assert all("routing_hint" in q for q in out)


def test_briefing_ranking_randomized_stability():
    """Dynamic check: the ranking invariant holds for random queues."""
    from case_engine.questions import next_questions_for_briefing

    rng = random.Random(42)
    for _ in range(50):
        qs = [{
            "question_id": f"q{i}",
            "question": f"question {i}",
            "status": rng.choice(["proposed", "investigating", "awaiting_answer",
                                  "answered", "resolved"]),
            "expected_value": rng.random(),
            "urgency": rng.choice(["low", "normal", "high"]),
        } for i in range(12)]
        out = next_questions_for_briefing(qs, limit=5)
        assert len(out) <= 5
        urg = {"high": 0, "normal": 1, "low": 2}
        keys = [(urg[q["urgency"]], -(q["expected_value"] or 0.0)) for q in out]
        assert keys == sorted(keys), f"ranking invariant violated: {keys}"
        assert all(q["status"] in ("proposed", "investigating", "awaiting_answer")
                   for q in out)


def test_objective_overlap_rewards_shared_vocabulary():
    from case_engine.collaboration import _objective_overlap

    base = _objective_overlap("unrelated words here", "a different objective entirely")
    hit = _objective_overlap(
        "How should research notes resurface when relevant?",
        "Keep research notes and resurface them when they matter",
    )
    assert hit > base
    assert 0.5 <= base <= 1.0 and 0.5 <= hit <= 1.0


def test_interviewer_slot_routing_and_ev_tables_are_complete():
    from case_engine.collaboration import _INQUIRY_SLOT_EV, _INQUIRY_SLOT_RECIPIENTS
    from case_engine.goals import INTENT_PROFILE_SLOTS

    slots = {s[0] for s in INTENT_PROFILE_SLOTS}
    assert slots == set(_INQUIRY_SLOT_RECIPIENTS.keys()) == set(_INQUIRY_SLOT_EV.keys()), (
        "every intent slot must have a routing and an EV entry"
    )
    assert all(0.0 < v <= 1.0 for v in _INQUIRY_SLOT_EV.values())
    assert set(_INQUIRY_SLOT_RECIPIENTS.values()) <= {"user", "agent", "ice", "repointel", "external"}
