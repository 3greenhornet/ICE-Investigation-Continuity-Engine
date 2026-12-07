"""Live smoke test of the question protocol end-to-end (scratch script)."""
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


async def main():
    from case_engine.case import create_case
    from case_engine.collaboration import proactive_inquiry_probe, build_case_briefing
    from case_engine.questions import (
        create_question, list_questions, answer_question, resolve_question,
        route_question, next_questions_for_briefing,
    )
    from db.connection import close_db, init_db

    await init_db()

    # 1. a vague, pre-repo idea (Level-1 project — no repository anywhere)
    case = await create_case(
        "Personal knowledge base for research notes",
        "Keep my research notes and make old notes resurface when they matter",
    )
    print(f"case: {case.case_id}")

    # 2. the pre-repo interviewer works with zero repo
    result = await proactive_inquiry_probe(case.case_id, max_questions=5)
    print(f"interviewer: slots_filled={result['intent_slots_filled']} "
          f"considered={result['candidates_considered']} suppressed={result['candidates_suppressed']}")
    for r in result["raised"]:
        print(f"  raised [{r['urgency']:6}] ev={r['expected_value']:.3f} -> {r['recipient']}: {r['question'][:90]}")

    # 3. an agent also raises a question with attribution
    aq = await create_question(
        case.case_id,
        question="Does an existing note ever resurface on its own, or only when searched?",
        reason="the objective mentions resurfacing; nothing implements it yet",
        recipient="user",
        answerability="user",
        expected_value=0.7,
        created_by="claude",
        trigger="agent session",
    )
    print(f"agent question: {aq['question_id']} created_by={aq['created_by']}")

    # 4. duplicate suppression
    dup = await create_question(
        case.case_id,
        question="Does an existing note ever resurface on its own, or only when  searched?",
        created_by="claude",
    )
    print(f"duplicate: seen_count={dup.get('seen_count')} duplicate_of={dup.get('duplicate_of') is not None}")

    # 5. briefing carries the open questions
    briefing = await build_case_briefing(case.case_id)
    print(f"briefing open_questions: {len(briefing['open_questions'])}")
    for q in briefing["open_questions"]:
        print(f"  [{q['urgency']:6}] {q['routing_hint'][:55]}: {q['question'][:70]}")

    # 6. answer with attribution, then resolve with learning
    qs = await list_questions(case.case_id)
    target = next(q for q in qs if q["created_by"] == "claude" and q["status"] == "proposed")
    ans = await answer_question(
        target["question_id"],
        answer="Only when searched today; resurfacing is the missing feature.",
        answered_by="user",
    )
    print(f"answered: by={ans['answered_by']} status={ans['status']}")
    res = await resolve_question(
        target["question_id"], resolution="resolved",
        outcome="helped", outcome_note="confirmed the core gap",
    )
    print(f"resolved: outcome={res['outcome']}")

    # 7. routing hints
    for r in ("user", "agent", "repointel", "ice", "external"):
        print(f"route {r:9} -> {route_question(r, 'user')}")

    # 8. the ledger learned
    from case_engine.outcome_ledger import read_outcomes
    rows = [r for r in read_outcomes(mechanism="question_queue") if r.get("case_id") == case.case_id]
    print(f"ledger entries for case: {len(rows)} (outcome={rows[-1]['outcome'] if rows else None})")

    await close_db()
    print("SMOKE OK")

asyncio.run(main())
