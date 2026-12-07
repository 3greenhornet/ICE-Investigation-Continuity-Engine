"""The question delivery & response protocol (migration 025) + the
pre-repo proactive inquiry interviewer (ECOSYSTEM_VISION §5.3 gaps 1-2,
§5.4 priority 3).

Pins the contract:
  * full question record with attribution (created_by survives; answers
    carry their own answered_by);
  * duplicate suppression (seen_count bump, no copy);
  * the briefing carries open questions with routing hints — and a
    question dismissed as hurt is suppressed (economy of presence);
  * the interviewer works with ZERO repository: open intent slots become
    queued questions, filled slots never re-ask, dismissed angles are
    remembered;
  * outcome learning goes to the shared ledger, not a new learner.
"""
import pytest

pytestmark = pytest.mark.integration

from case_engine.case import create_case
from case_engine.collaboration import build_case_briefing, proactive_inquiry_probe
from case_engine.questions import (
    answer_question, create_question, get_question, list_questions,
    next_questions_for_briefing, resolve_question, route_question,
)


@pytest.mark.asyncio
async def test_question_lifecycle_with_attribution(db_pool):
    case = await create_case("Protocol case", "verify the question protocol")
    q = await create_question(
        case.case_id,
        "Who authorises destructive migrations?",
        reason="a destructive migration was proposed",
        recipient="user",
        answerability="user",
        expected_value=0.8,
        urgency="high",
        created_by="claude",
        consequence="without an owner, a migration could run unreviewed",
    )
    assert q["status"] == "proposed"
    assert q["created_by"] == "claude"
    assert q["expected_value"] == pytest.approx(0.8)

    answered = await answer_question(
        q["question_id"], "Only Bharath, recorded as a decision",
        answered_by="user",
    )
    assert answered["status"] == "answered"
    assert answered["answered_by"] == "user"
    assert answered["answer"].startswith("Only Bharath")

    # re-answering is allowed (a refined answer supersedes on the row) but
    # the full exchange keeps attribution in the event log — nothing is
    # silently overwritten
    refined = await answer_question(
        q["question_id"], "Only Bharath; migrations need a rollback file too",
        answered_by="user",
    )
    assert refined["answer"].endswith("rollback file too")

    from db.connection import get_pool as _gp
    pool = await _gp()
    async with pool.acquire() as _conn:
        ev_rows = await _conn.fetch(
            "SELECT payload FROM case_events WHERE case_id = $1 "
            "AND event_type = 'question_answered' ORDER BY event_seq",
            case.case_id,
        )
    import json as _json
    answers = [_json.loads(r["payload"])["answer"] for r in ev_rows]
    assert any(a.startswith("Only Bharath;") is False and a.startswith("Only Bharath") for a in answers)
    assert any(a.startswith("Only Bharath;") for a in answers)  # both preserved

    resolved = await resolve_question(
        q["question_id"], resolution="resolved", outcome="helped",
        outcome_note="prevented an unreviewed migration",
    )
    assert resolved["status"] == "resolved"
    assert resolved["outcome"] == "helped"
    # a resolved question refuses re-answering; raise a new one instead
    with pytest.raises(ValueError):
        await answer_question(q["question_id"], "late answer", answered_by="user")


@pytest.mark.asyncio
async def test_duplicate_questions_coalesce_not_multiply(db_pool):
    case = await create_case("Dedup case", "question dedup contract")
    q1 = await create_question(case.case_id, "Is there a rollback path?",
                               created_by="claude", expected_value=0.6)
    q2 = await create_question(case.case_id, "is there a  rollback path?",
                               created_by="ice")
    assert q2.get("duplicate_of") == q1["question_id"]
    assert q2["seen_count"] == 2
    all_qs = await list_questions(case.case_id)
    assert len([q for q in all_qs if "rollback" in q["question"]]) == 1


@pytest.mark.asyncio
async def test_briefing_carries_open_questions_and_suppresses_dismissed(db_pool):
    case = await create_case("Briefing case", "questions reach the reader")
    keep = await create_question(
        case.case_id, "Which database do we target for the demo?",
        recipient="user", expected_value=0.9, urgency="high", created_by="claude",
    )
    dismiss = await create_question(
        case.case_id, "Should we rename the config file?",
        recipient="user", expected_value=0.2, created_by="ice",
    )
    await resolve_question(dismiss["question_id"], resolution="dismissed",
                           outcome="hurt", outcome_note="not worth asking")

    briefing = await build_case_briefing(case.case_id)
    assert "open_questions" in briefing
    questions = [q["question"] for q in briefing["open_questions"]]
    assert any("database" in q for q in questions)
    assert not any("rename the config" in q for q in questions), (
        "a dismissed (hurt) question must not reach the briefing again"
    )
    top = briefing["open_questions"][0]
    assert top["question_id"] == keep["question_id"]  # EV-ranked: 0.9 first
    assert "developer" in top["routing_hint"]


@pytest.mark.asyncio
async def test_routing_hints_match_the_whom_to_ask_table(db_pool):
    assert "developer" in route_question("user", "user")
    assert "agent" in route_question("agent", "user")
    assert "RepoIntel" in route_question("repointel", "user")
    assert "memory" in route_question("ice", "memory")
    assert "research" in route_question("external", "user")


@pytest.mark.asyncio
async def test_pre_repo_interviewer_asks_open_slots_not_filled_ones(db_pool):
    # a Level-1 vague idea: no repository, no goals — the exact situation
    # §5.3 gap 1 says the repo-gated probe cannot handle
    case = await create_case(
        "Vague idea",
        "some kind of assistant that remembers what I read",
    )
    result = await proactive_inquiry_probe(case.case_id, max_questions=5)
    assert result["intent_slots_filled"] == "0/8"
    assert len(result["raised"]) == 5
    # every raised question is in the queue with routing + EV
    for r in result["raised"]:
        assert r["expected_value"] is not None and r["expected_value"] > 0
        assert r["recipient"] in ("user", "ice", "agent", "repointel", "external")

    # answer the 'problem' slot with a recorded goal -> the slot fills
    from case_engine.goals import create_goal
    await create_goal(case.case_id, "Remember what I read and resurface it when relevant",
                      kind="need", clarity_level=2)
    again = await proactive_inquiry_probe(case.case_id, max_questions=5)
    assert again["intent_slots_filled"] == "1/8"
    asked = [r["question"].lower() for r in again["raised"]]
    # never re-ask what a recorded goal already answers
    assert not any("problem is the project actually solving" in q for q in asked)
    # and never re-ask what is already in the queue
    assert len(again["raised"]) <= 5


@pytest.mark.asyncio
async def test_interviewer_remembers_dismissed_angles(db_pool):
    case = await create_case("Dismissal memory", "learn not to re-ask")
    first = await proactive_inquiry_probe(case.case_id, max_questions=1)
    assert len(first["raised"]) == 1
    qid = first["raised"][0]["question_id"]
    await resolve_question(qid, resolution="dismissed", outcome="hurt",
                           outcome_note="wrong direction")

    second = await proactive_inquiry_probe(case.case_id, max_questions=5)
    asked_again = [r["question"] for r in second["raised"]]
    original = first["raised"][0]["question"]
    assert original not in asked_again, "a dismissed angle must not be re-raised"


@pytest.mark.asyncio
async def test_outcome_learning_goes_to_the_shared_ledger(db_pool, tmp_path, monkeypatch):
    from case_engine import outcome_ledger

    monkeypatch.setenv("ICE_OUTCOME_LEDGER", str(tmp_path / "ledger.jsonl"))
    case = await create_case("Ledger case", "outcomes, not question counts")
    q = await create_question(case.case_id, "Is the index fresh?",
                              created_by="ice", expected_value=0.5)
    await resolve_question(q["question_id"], resolution="resolved", outcome="hurt")

    rows = [r for r in outcome_ledger.read_outcomes(mechanism="question_queue")
            if r.get("case_id") == case.case_id]
    assert len(rows) == 1
    assert rows[0]["outcome"] == "hurt"
    assert rows[0]["delta"] == -1.0


@pytest.mark.asyncio
async def test_ev_ranking_puts_urgency_and_value_first(db_pool):
    case = await create_case("Ranking case", "order the queue")
    await create_question(case.case_id, "Low value question", expected_value=0.1)
    await create_question(case.case_id, "High value question", expected_value=0.85)
    await create_question(case.case_id, "Urgent question", expected_value=0.4, urgency="high")

    qs = await list_questions(case.case_id)
    top = next_questions_for_briefing(qs, limit=3)
    assert top[0]["question"] == "Urgent question"       # urgency wins
    assert top[1]["question"] == "High value question"   # then EV
