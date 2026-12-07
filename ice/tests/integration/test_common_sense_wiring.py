"""PR-4 wiring integration tests: the question bank ASKS through the real
question queue, the goal gate, and the briefing — on a real database.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.integration


async def test_q1_irreversible_action_creates_authorisation_question(db_pool, case_id):
    from case_engine.action import create_action
    from case_engine.questions import list_questions

    await create_action(
        case_id=case_id,
        action_type="ASK_HUMAN",
        target="production: deploy script",
        expected_outcome="rollback plan named",
        approval_class="IRREVERSIBLE",
    )
    qs = await list_questions(case_id, limit=20)
    assert any(
        "authorises" in (q.get("question") or "") and "rollback" in (q.get("question") or "")
        for q in qs
    ), [q.get("question") for q in qs]


async def test_q1_readonly_action_stays_silent(db_pool, case_id):
    from case_engine.action import create_action
    from case_engine.questions import list_questions

    await create_action(
        case_id=case_id,
        action_type="SEARCH",
        target="logs",
        expected_outcome="found",
        approval_class="READ_ONLY",
    )
    qs = await list_questions(case_id, limit=20)
    assert not any("authorises" in (q.get("question") or "") for q in qs)


async def test_q2_goal_critique_asks_verification_when_no_criteria(db_pool, case_id):
    from case_engine.goals import create_goal, critique_goal
    from case_engine.questions import list_questions

    g = await create_goal(
        case_id=case_id,
        statement="make the ingestion pipeline production ready",
        kind="goal",
        origin="developer_statement",
        critique="skip",
    )
    await critique_goal(g["goal_id"])
    qs = await list_questions(case_id, limit=30)
    assert any(
        "falsif" in (q.get("question") or "").lower() for q in qs
    ), [q.get("question") for q in qs]


async def test_q3_cross_case_conflict_fires_in_critique(db_pool):
    from case_engine.case import create_case
    from case_engine.goals import create_goal, critique_goal

    case_a = await create_case("A", "decide the database")
    case_b = await create_case("B", "another objective")
    await create_goal(
        case_id=case_b.case_id,
        statement="do not adopt postgres 16 in production yet",
        kind="decision",
        origin="developer_statement",
        critique="skip",
    )
    g = await create_goal(
        case_id=case_a.case_id,
        statement="adopt postgres 16 for all services",
        kind="goal",
        origin="developer_statement",
        critique="skip",
    )
    result = await critique_goal(g["goal_id"])
    critique = result.get("critique") or {}
    assert any(
        "cross-case" in c for c in (critique.get("conflicts") or [])
    ), critique


async def _seed_case_with(pool, *, new_evidence: bool):
    """A case with an old claim, an open gap, and (optionally) newer evidence."""
    from datetime import datetime, timedelta, timezone

    from case_engine.case import create_case

    case = await create_case("Stale", "an old case with open work")
    old = datetime.now(timezone.utc) - timedelta(days=30)
    uid = case.case_id[-6:]
    src_old, src_new = f"src_old_{uid}", f"src_new_{uid}"
    ev_old, ev_new = f"ev_old_{uid}", f"ev_new_{uid}"
    cl_id, gap_id = f"cl_old_{uid}", f"gap_{uid}"
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO sources (source_id, case_id, source_type) VALUES "
            "($1, $2, 'LOG_FILE')",
            src_old, case.case_id,
        )
        await conn.execute(
            """
            INSERT INTO evidence (evidence_id, case_id, source_id, content,
                                  evidence_type, recorded_at, observed_at)
            VALUES ($1, $2, $3, 'old observation', 'OBSERVATION', $4, $4)
            """,
            ev_old, case.case_id, src_old, old,
        )
        if new_evidence:
            await conn.execute(
                "INSERT INTO sources (source_id, case_id, source_type) VALUES "
                "($1, $2, 'LOG_FILE')",
                src_new, case.case_id,
            )
            await conn.execute(
                """
                INSERT INTO evidence (evidence_id, case_id, source_id, content,
                                      evidence_type, recorded_at, observed_at)
                VALUES ($1, $2, $3, 'module X was rewritten',
                        'OBSERVATION', NOW(), NOW())
                """,
                ev_new, case.case_id, src_new,
            )
        await conn.execute(
            """
            INSERT INTO claims (claim_id, case_id, statement, claim_type,
                                supporting_evidence_ids, created_at)
            VALUES ($1, $2, 'the leak is in module X',
                    'OBSERVATION', ARRAY[$3], $4)
            """,
            cl_id, case.case_id, ev_old, old,
        )
        await conn.execute(
            """
            INSERT INTO information_gaps (gap_id, case_id, needed_evidence,
                                          created_at)
            VALUES ($1, $2, 'fresh confirmation', NOW())
            """,
            gap_id, case.case_id,
        )
    return case


async def test_q4_staleness_question_reaches_briefing(db_pool):
    """All-old evidence + open work -> the briefing ASKS about stale state."""
    from case_engine.collaboration import build_case_briefing
    from db.connection import get_pool

    pool = await get_pool()
    case = await _seed_case_with(pool, new_evidence=False)
    briefing = await build_case_briefing(case.case_id)
    qs = briefing.get("open_questions") or []
    kinds = [q.get("common_sense_kind") for q in qs]
    assert "staleness" in kinds, [q.get("question") for q in qs]


async def test_q6_drift_question_reaches_briefing(db_pool):
    """Old claim + newer evidence -> the briefing ASKS which is true now."""
    from case_engine.collaboration import build_case_briefing
    from db.connection import get_pool

    pool = await get_pool()
    case = await _seed_case_with(pool, new_evidence=True)
    briefing = await build_case_briefing(case.case_id)
    qs = briefing.get("open_questions") or []
    kinds = [q.get("common_sense_kind") for q in qs]
    assert "drift" in kinds, [q.get("question") for q in qs]
    # with fresh evidence present the staleness question stays silent
    assert "staleness" not in kinds, [q.get("question") for q in qs]
