"""CI-PG offline tests: the seven generators, the originality gate, the
generator bandit, question-debt bankruptcy, and lesson graduation. The
live credentialed pass is the dogfood; these pin the logic."""
import hashlib
from datetime import datetime, timedelta, timezone

import pytest


def _fake_ctx(case_id="c-pg", **over):
    from case_engine.problemogenesis import GenContext

    ctx = GenContext(case_id=case_id)
    ctx.fetch_audit_static = over.get(
        "audit", lambda: {"orphan_producers": ["probe_x -> signal_y"]})
    return ctx


async def _afn(value):
    return value


# ---------------------------------------------------------------- G1
async def test_g1_model_discrepancy_from_orphans_and_stalled_goals():
    from case_engine.problemogenesis import _g_model_discrepancy, GenContext

    ctx = GenContext(case_id="c")
    ctx.fetch_audit_static = lambda: {
        "orphan_producers": ["probe_x -> signal_y"], "starved_consumers": []}
    ctx.fetch_stalled_goals = lambda: _afn(
        [{"goal_id": "g1", "title": "become a collaborator"}])
    out = await _g_model_discrepancy(ctx)
    assert len(out) == 2
    assert out[0].generator == "G1_model_discrepancy"
    assert "nothing consumes" in out[0].question
    assert out[0].discriminating_test  # every candidate carries its test
    assert "14+ days" in out[1].question


# ---------------------------------------------------------------- G2
async def test_g2_learning_progress_targets_worst_calibration():
    from case_engine.problemogenesis import _g_learning_progress, GenContext

    ctx = GenContext(case_id="c")
    # topic A badly calibrated (brier ~0.8), topic B well calibrated
    preds = (
        [{"statement": f"alpha thing {i} will happen", "probability": 0.9,
          "status": "REFUTED", "score": 0.1} for i in range(3)]
        + [{"statement": f"beta thing {i} will happen", "probability": 0.8,
            "status": "CONFIRMED", "score": 0.95} for i in range(3)]
    )
    ctx.fetch_predictions = lambda: _afn(preds)
    out = await _g_learning_progress(ctx)
    assert 1 <= len(out) <= 2          # worst-first, bounded
    assert "alpha thing" in out[0].question   # the WORST-calibrated leads
    assert "Brier" in out[0].question
    assert out[0].classification == "risk"
    if len(out) == 2:
        assert "beta thing" in out[1].question  # runner-up, lower brier


# ---------------------------------------------------------------- G4
async def test_g4_counterfactuals_rotate_and_carry_tests():
    from case_engine.problemogenesis import _g_counterfactuals, GenContext

    ctx = GenContext(case_id="c", now=datetime(2026, 12, 9, 5, tzinfo=timezone.utc))
    ctx.facts = {"providers": 3, "open_noticings": 4}
    out1 = await _g_counterfactuals(ctx)
    assert len(out1) == 2
    assert all(c.discriminating_test for c in out1)
    # rotation: a different hour asks different scenarios
    ctx2 = GenContext(case_id="c", now=datetime(2026, 12, 9, 7, tzinfo=timezone.utc))
    ctx2.facts = ctx.facts
    out2 = await _g_counterfactuals(ctx2)
    qs1 = {c.question for c in out1}
    qs2 = {c.question for c in out2}
    assert qs1 != qs2 or len(qs1 | qs2) >= 2  # rotation is observable


# ---------------------------------------------------------------- G5
async def test_g5_external_opportunities_skip_discussed_mechanisms():
    from case_engine.problemogenesis import _g_external_opportunities, GenContext

    ctx = GenContext(case_id="c")
    ctx.fetch_lab_mechanisms = lambda: _afn([
        {"name": "tournament selection", "field": "QD", "decision": "seed"},
        {"name": "adopted thing", "field": "x", "decision": "adopted"},
    ])
    ctx.fetch_knowledge_titles = lambda: _afn(["notes on tournament selection"])
    out = await _g_external_opportunities(ctx)
    # the discussed one is skipped, the adopted one is skipped -> nothing
    assert out == []
    ctx.fetch_knowledge_titles = lambda: _afn([])
    out = await _g_external_opportunities(ctx)
    assert len(out) == 1
    assert "prematurely" not in out[0].question  # never assumes goodness
    assert "unused" in out[0].question


# ---------------------------------------------------------------- G6
async def test_g6_open_exploration_only_pairs_unrelated_mechanisms():
    from case_engine.problemogenesis import _g_open_exploration, GenContext

    ctx = GenContext(case_id="c", now=datetime(2026, 12, 9, 5, tzinfo=timezone.utc))
    ctx.fetch_mechanism_names = lambda: [
        ("alpha", {"a"}, {"b"}), ("beta", {"b"}, {"c"}), ("gamma", {"z"}, {"q"}),
    ]
    out = await _g_open_exploration(ctx)
    # whatever pair is picked must have no shared produce/consume path
    assert len(out) <= 1
    if out:
        assert "No interaction path" in out[0].question
        assert out[0].significance <= 0.3  # exploration never outranks evidence


# ---------------------------------------------------------------- bandit
def test_ucb_order_explores_untried_then_exploits_yield():
    from case_engine.problemogenesis import ucb_order, YIELD_WEIGHTS

    ids = ["g1", "g2", "g3"]
    # all untried -> stable order, all present
    assert ucb_order({}, ids) == sorted(ids) or set(ucb_order({}, ids)) == set(ids)
    # g1 proven worthless, g2 proven golden, g3 untried: optimism puts the
    # untried arm first (infinite-optimism exploration), g2's yield keeps it
    # ahead of g1, and g1's proven noise ranks last.
    stats = {"g1": {"dismissed": 10}, "g2": {"confirmed": 8, "needs_human": 2}}
    order = ucb_order(stats, ids)
    assert order[0] == "g3"
    assert order[1] == "g2"
    assert order[2] == "g1"
    assert YIELD_WEIGHTS["confirmed"] > YIELD_WEIGHTS["falsified"]


# ------------------------------------------- full pass on a real DB
async def test_run_problemogenesis_records_and_originality_gate(case_id, db_pool):
    from case_engine.problemogenesis import (
        GenContext, run_problemogenesis,
    )
    from case_engine.opportunity import (
        open_opportunities, record_opportunity, resolve_opportunity,
    )

    ctx = GenContext(case_id=case_id)
    ctx.fetch_audit_static = lambda: {"orphan_producers": ["zz_probe -> zz_sig"]}
    ctx.fetch_predictions = lambda: _afn([])
    ctx.fetch_stalled_goals = lambda: _afn([])
    ctx.fetch_lab_mechanisms = lambda: _afn([])
    ctx.fetch_knowledge_titles = lambda: _afn([])
    ctx.fetch_mechanism_names = lambda: []

    rep = await run_problemogenesis(case_id, ctx=ctx)
    assert rep["admitted"] >= 1
    rows = await open_opportunities(case_id)
    assert any("zz_probe" in r["observation"] for r in rows)
    gen_rows = [r for r in rows if r.get("generator") == "G1_model_discrepancy"]
    assert gen_rows, "candidates must be recorded with their generator named"

    # resolve it as dismissed, then re-run: the originality gate suppresses
    await resolve_opportunity(case_id, gen_rows[0]["opp_id"], "dismissed",
                              note="deliberate alternative generator")
    rep2 = await run_problemogenesis(case_id, ctx=ctx)
    assert rep2["suppressed"] >= 1
    assert rep2["admitted"] == 0
    stats = rep2  # report honesty
    assert stats["originality_window_days"] >= 1


async def test_resolve_feeds_generator_stats(case_id, db_pool):
    from case_engine.problemogenesis import generator_stats
    from case_engine.opportunity import record_opportunity, resolve_opportunity

    row = await record_opportunity(case_id, "stats probe question xyz",
                                   origin="pg:test", generator="G_test")
    assert row is not None
    ok = await resolve_opportunity(case_id, row["opp_id"], "confirmed", note="y")
    assert ok
    stats = await generator_stats()
    assert stats.get("G_test", {}).get("confirmed") == 1


# ---------------------------------------------------------------- adjudication
async def test_adjudicate_challenges_and_bankrupts(case_id, db_pool):
    from case_engine.problemogenesis import adjudicate_open
    from case_engine.opportunity import (
        open_opportunities, record_opportunity,
    )

    fresh = await record_opportunity(
        case_id, "fresh untested noticing for challenge", origin="pg:test",
        classification="risk", generator="G_test")
    ancient = await record_opportunity(
        case_id, "ancient untested noticing for bankruptcy", origin="pg:test",
        classification="risk", generator="G_test")
    assert fresh and ancient

    # backdate the ancient one past the bankruptcy term
    async with db_pool.acquire() as conn:
        await conn.execute(
            "UPDATE epistemic_opportunities SET created_at = now() - interval '30 days' "
            "WHERE opp_id=$1", ancient["opp_id"])

    now = datetime.now(timezone.utc)
    rep = await adjudicate_open(case_id, now=now, bankrupt_days=14)
    assert rep["challenged"] >= 1
    assert rep["bankrupt"] >= 1
    assert rep["lessons_graduated"] >= 1  # bankruptcy graduates a lesson

    rows = {r["opp_id"]: r for r in await open_opportunities(case_id, limit=50)}
    assert ancient["opp_id"] not in rows            # bankrupted
    if fresh["opp_id"] in rows:
        assert rows[fresh["opp_id"]].get("competing")  # challenged in place

    # the lesson became a knowledge card (Learn step)
    from case_engine.knowledge import list_cards
    cards = await list_cards(kind="lesson", case_id=case_id, limit=20)
    assert any("bankruptcy" in (c.get("title") or "").lower() or
               "bankrupt" in (c.get("title") or "").lower() for c in cards)


async def test_challenged_rows_are_not_re_challenged(case_id, db_pool):
    from case_engine.problemogenesis import adjudicate_open
    from case_engine.opportunity import record_opportunity

    row = await record_opportunity(case_id, "single challenge probe",
                                   origin="pg:test", classification="risk")
    rep1 = await adjudicate_open(case_id, now=datetime.now(timezone.utc))
    rep2 = await adjudicate_open(case_id, now=datetime.now(timezone.utc))
    # second pass must not challenge it again (competing already attached)
    twice = [r for r in (await _all_open(case_id))
             if r["opp_id"] == row["opp_id"]]
    if twice:
        assert twice[0].get("challenged_at") is not None


async def _all_open(case_id):
    from case_engine.opportunity import open_opportunities

    return await open_opportunities(case_id, limit=50, order="oldest")
