"""CI-1 done-check (the plan's own bar): the ecology chain runs offline,
end to end — three similar cards become a pattern; one theme across
three cases becomes a standing interest; the briefing mentions it; the
interest biases recall. All deterministic, no LLM."""

THEME_TOKENS = "alpha beta gamma delta epsilon"


async def _mk_case(title: str) -> str:
    from case_engine.case import create_case

    c = await create_case(title=title, objective="CI-1 done-check case")
    return c.case_id


async def test_ecology_chain_end_to_end(case_id, db_pool):
    from case_engine.knowledge import (
        list_cards, open_interests, rank_cards_for_need, recall_for_need,
    )
    from case_engine.collaboration import build_case_briefing
    from case_engine.consolidation_laws import run_consolidation
    from case_engine.questions import create_question
    from case_engine.autopilot import _ks_consolidate

    # 1) three similar claims -> a pattern forms (Law 1 eats claims)
    from case_engine.evidence import _create_source, ingest_evidence
    from case_engine.claim import create_claim

    src = await _create_source(case_id, "CODE_REPO", f"repo-{case_id}")
    ev = await ingest_evidence(
        case_id, "the attention allocation loop selects candidates by urgency",
        src.source_id,
    )
    for i in range(3):
        await create_claim(
            case_id,
            f"the attention allocation loop selects candidates by urgency in run {i}",
            "OBSERVATION", supporting_evidence_ids=[ev.evidence_id],
        )
    Snap = type("Snap", (), {"case_id": case_id, "event_seq": 4})
    res = await _ks_consolidate(Snap(), {})
    assert res["patterns"] >= 1, ">=3 similar cards must form a pattern"
    patterns = await list_cards(kind="pattern", case_id=case_id, limit=5)
    assert patterns, "the pattern is a stored, recallable card"

    # 2) one theme across >=3 cases -> a standing interest forms
    other_a = await _mk_case("ci1 donecheck A")
    other_b = await _mk_case("ci1 donecheck B")
    for cid in (case_id, other_a, other_b):
        for tag in ("witness-one", "witness-two"):
            await create_question(
                case_id=cid,
                question=f"{THEME_TOKENS} shared theme {tag}",
                reason="ci1 done-check", trigger="test",
            )
    res2 = await run_consolidation(case_id)
    interests = await open_interests(limit=5)
    theme_interests = [
        i for i in interests
        if all(tok in (i.get("topic") or "") for tok in THEME_TOKENS.split()[:3])
    ]
    assert theme_interests, (
        ">=5 questions on one theme across >=3 cases must form a standing interest"
    )

    # 3) the next briefing mentions it
    b = await build_case_briefing(case_id)
    assert b.get("standing_interests"), "the briefing must carry the standing cares"

    # 4) the interest biases recall toward its theme
    ranked = await recall_for_need(
        "alpha beta gamma attention allocation", case_id=None, limit=5
    )
    assert ranked, "recall must return the interest for a themed need"

    # 5) pure ranking: the interest outranks a plain equally-fresh card
    plain = {
        "title": "unrelated plain note", "content": "nothing about the theme",
        "topic": "unrelated", "kind": "insight",
        "updated_at": theme_interests[0].get("updated_at") or "2026-12-09T00:00:00+00:00",
        "provenance": {}, "seen_count": 3,
    }
    pair = rank_cards_for_need(
        "alpha beta gamma delta epsilon", [plain, theme_interests[0]], limit=2
    )
    assert pair[0].get("kind") == "interest"
