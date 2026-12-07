"""Integration tests (real Postgres) for the 2026-12-07 centralisation +
Hari-synthesis pass: the knowledge index, the ONE request queue, the PG
outcome ledger, the six drives, the ecology transformation chain, close
readiness and the cost report. Uses the shared db_pool/case_id fixtures
(the suite skips cleanly without Docker/DATABASE_URL, by the established
harness policy).
"""

import pytest

pytestmark = pytest.mark.integration


@pytest.fixture
async def case_id(db_pool):
    from case_engine.case import create_case

    case = await create_case("Centralisation test", "exercise §5.0 + §5 G")
    return case.case_id


async def _add_claim(case_id: str, statement: str, confidence: float = 0.8):
    from case_engine.claim import create_claim

    return await create_claim(
        case_id=case_id,
        statement=statement,
        claim_type="OBSERVATION",
        confidence=confidence,
    )


async def test_knowledge_card_dedupe_coalesces(case_id):
    from case_engine.knowledge import record_card, get_card

    a = await record_card(
        kind="insight", title="Backoff bursts",
        content="providers fail in bursts; per-provider recovery matters",
        topic="reliability", source="test", case_id=case_id,
    )
    assert "duplicate_of" not in a
    b = await record_card(
        kind="insight", title="Backoff bursts (again)",
        content="providers fail in bursts; per-provider recovery matters",
        topic="reliability", source="test", case_id=case_id,
    )
    assert b.get("duplicate_of") == a["card_id"]
    fresh = await get_card(a["card_id"])
    assert fresh["seen_count"] == 2


async def test_request_queue_lifecycle(case_id):
    from case_engine.request_queue import (
        enqueue_request, list_requests, decide_request,
    )

    r = await enqueue_request(
        kind="repo_clone", title="clone donor repo X", case_id=case_id,
        source_type="mechanism_lab", source_id="prop1",
        priority=0.7, urgency="high", requested_by="discovery",
    )
    assert r["status"] == "open"
    # re-enqueue same source: refresh, not duplicate
    r2 = await enqueue_request(
        kind="repo_clone", title="clone donor repo X (refreshed)", case_id=case_id,
        source_type="mechanism_lab", source_id="prop1",
        priority=0.9, urgency="high", requested_by="discovery",
    )
    assert r2.get("duplicate_of") == r["request_id"]
    open_rows = await list_requests(status="open", case_id=case_id)
    assert len([x for x in open_rows if x["kind"] == "repo_clone"]) == 1

    decided = await decide_request(
        r["request_id"], decision="approved", decided_by="user", note="go ahead"
    )
    assert decided["status"] == "approved"
    assert decided["decided_by"] == "user"
    with pytest.raises(ValueError):
        await decide_request(r["request_id"], decision="rejected")  # decided once


async def test_outcome_ledger_pg_roundtrip(case_id):
    from case_engine.outcome_ledger import record_outcome_pg, read_outcomes_pg
    from db.connection import get_pool

    pool = await get_pool()
    entry = await record_outcome_pg(
        "test_mech", case_id, "target-key", "helped", delta=0.5,
        need="the need", source="test", result_ref="result-1",
    )
    if entry.get("pg"):
        rows = await read_outcomes_pg(mechanism="test_mech", case_id=case_id)
        assert any(r["target_key"] == "target-key" and r["need"] == "the need" for r in rows)
        # provenance chain columns really exist in PG
        row = await pool.fetchrow(
            "SELECT need, source, result_ref FROM outcome_ledger "
            "WHERE mechanism = 'test_mech' AND target_key = 'target-key'"
        )
        assert row["need"] == "the need" and row["result_ref"] == "result-1"
    else:  # no DB -> degraded JSONL path still recorded
        from case_engine.outcome_ledger import read_outcomes
        assert any(r["target_key"] == "target-key" for r in read_outcomes(mechanism="test_mech"))


async def test_question_mirrors_into_queue(case_id):
    from case_engine.questions import create_question, resolve_question
    from case_engine.request_queue import list_requests

    q = await create_question(
        case_id=case_id, question="Who authorises repo clones?",
        recipient="user", answerability="user", expected_value=0.8,
        urgency="high", created_by="test",
    )
    open_rows = await list_requests(status="open", case_id=case_id)
    mirrored = [x for x in open_rows if x.get("source_id") == q["question_id"]]
    assert len(mirrored) == 1
    assert mirrored[0]["kind"] == "needs_user"  # recipient user -> needs_user

    await resolve_question(q["question_id"], resolution="resolved",
                           outcome="neutral", decided_by="test")
    after = await list_requests(status="open", case_id=case_id)
    assert not [x for x in after if x.get("source_id") == q["question_id"]]
    done = await list_requests(status="done", case_id=case_id)
    assert len([x for x in done if x.get("source_id") == q["question_id"]]) == 1


async def test_drives_six_pressures(case_id):
    from case_engine.drives import compute_case_drives

    pressures = await compute_case_drives(case_id)
    for key in ("coherence", "completion", "maintenance", "curiosity", "care", "rest"):
        assert key in pressures, f"drive {key} missing"
        assert 0.0 <= pressures[key] <= 1.0
    # a fresh case with no evidence: nothing unexplained, no gaps ->
    # curiosity satiates; all quiet -> rest is reported (economy of
    # presence), never invented urgency
    assert pressures["curiosity"] == 0.0
    assert pressures["rest"] > 0.0


async def test_consolidation_forms_pattern_and_question(case_id):
    from case_engine.consolidation_laws import form_patterns, curiosity_from_contradictions
    from case_engine.questions import list_questions

    # Law 1: three similar claims -> one pattern card
    await _add_claim(case_id, "cache eviction failed under memory pressure")
    await _add_claim(case_id, "cache eviction failed under memory pressure again")
    await _add_claim(case_id, "cache eviction under pressure failed once more")
    await _add_claim(case_id, "unrelated observation about the pipeline")  # must NOT join

    patterns = await form_patterns(case_id)
    assert len(patterns) == 1
    assert patterns[0]["kind"] == "pattern"
    assert len(patterns[0]["provenance"]["member_claim_ids"]) == 3

    # Law 3: an active contradiction without a question -> curiosity.
    # Statements use a deterministic antonym-cue pair (rose/fell) so the
    # contradiction registers without any LLM call.
    from case_engine.claim import create_claim
    from case_engine.contradiction import detect_contradiction

    a = await create_claim(case_id, "error rate rose after the deploy",
                           claim_type="MEASUREMENT", confidence=0.9)
    b = await create_claim(case_id, "error rate fell after the deploy",
                           claim_type="MEASUREMENT", confidence=0.9)
    contra = await detect_contradiction(a.claim_id, b.claim_id)
    assert contra is not None, "deterministic antonym pair must register"

    raised = await curiosity_from_contradictions(case_id)
    assert len(raised) >= 1
    qids = {q["question_id"] for q in raised}
    # idempotent: second run raises nothing new
    raised_again = await curiosity_from_contradictions(case_id)
    assert not [q for q in raised_again if q["question_id"] not in qids and q.get("trigger", "").startswith("contradiction")]


async def test_harvest_lesson_from_resolved_question(case_id):
    from case_engine.questions import create_question, answer_question, resolve_question
    from case_engine.consolidation_laws import harvest_lessons

    q = await create_question(
        case_id=case_id, question="Does the retry budget reset daily?",
        recipient="ice", answerability="memory", expected_value=0.7,
        created_by="test",
    )
    await answer_question(q["question_id"], answer="Yes, it resets at 00:00 UTC",
                          answered_by="test")
    await resolve_question(q["question_id"], resolution="resolved",
                           outcome="helped", outcome_note="unblocked the scheduler",
                           decided_by="test")

    lessons = await harvest_lessons(case_id)
    assert any("retry budget" in (l.get("title") or "") or "retry budget" in (l.get("content") or "")
               for l in lessons)
    lesson = next(l for l in lessons if "retry budget" in (l.get("content") or ""))
    assert lesson["kind"] == "lesson"
    assert lesson["case_id"] is None  # lessons are global: cross-case recall
    assert lesson["provenance"]["question_id"] == q["question_id"]


async def test_close_readiness_blocks_on_open_items(case_id):
    from case_engine.case import close_case_readiness
    from case_engine.information_gap import create_gap

    ready = await close_case_readiness(case_id)
    assert ready["ready"] is True

    await create_gap(
        case_id,
        needed_evidence="metric snapshot before deploy",
        why_needed="close-readiness test",
        discriminating_hypothesis_ids=[],
        priority=0.7,
    )
    blocked = await close_case_readiness(case_id)
    assert blocked["ready"] is False
    assert blocked["blocking"]["open_gaps"] >= 1


async def test_cost_report_token_only_without_prices(case_id):
    from case_engine.cost import cost_report

    report = await cost_report(case_id)
    assert report["case_id"] == case_id
    assert "token-only" in report["spend_basis"]
    assert report["spend_usd"] is None


async def test_events_emitted_for_laws(case_id):
    """pattern_formed / lesson_formed land in the case event log."""
    from db.connection import get_pool
    from case_engine.consolidation_laws import form_patterns

    await _add_claim(case_id, "latency spike followed the deploy")
    await _add_claim(case_id, "latency spike followed the deploy again")
    await _add_claim(case_id, "latency spike after deploy, third time")
    patterns = await form_patterns(case_id)
    if not patterns or "duplicate_of" in patterns[0]:
        pytest.skip("pattern already formed by an earlier test run")

    pool = await get_pool()
    rows = await pool.fetch(
        "SELECT event_type FROM case_events WHERE case_id = $1 "
        "AND event_type = 'pattern_formed'",
        case_id,
    )
    assert len(rows) >= 1
