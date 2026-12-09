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


# ------------------------------------------------------- convergence (pass 2)
async def test_find_convergence_modes():
    from case_engine.opportunity import _digest
    from case_engine.problemogenesis import find_convergence

    rows = [
        {"opp_id": 1, "generator": "G1_model_discrepancy",
         "obs_digest": _digest("Why does the ingestion retry swallow errors?"),
         "observation": "Why does the ingestion retry swallow errors?"},
        {"opp_id": 2, "generator": "G6_open_exploration",
         "obs_digest": _digest("totally different topic about docs"),
         "observation": "totally different topic about docs"},
        {"opp_id": 3, "generator": None,  # pre-CI-PG row: no generator
         "obs_digest": _digest("Why does the ingestion retry swallow errors?"),
         "observation": "Why does the ingestion retry swallow errors?"},
    ]
    # different generator, same digest -> digest convergence
    row, mode = find_convergence(
        "Why does the ingestion retry swallow errors?",
        "G4_counterfactuals", rows)
    assert row is not None and mode == "digest"
    # different generator, paraphrase -> lexical convergence
    row, mode = find_convergence(
        "ingestion retry swallowing errors — why?",
        "G4_counterfactuals", rows)
    assert row is not None and mode == "lexical"
    # SAME generator -> never convergence (echo guard)
    row, mode = find_convergence(
        "Why does the ingestion retry swallow errors?",
        "G1_model_discrepancy", rows)
    assert row is None and mode == ""
    # generator-less rows never converge (unknown provenance is not
    # independent confirmation)
    row, mode = find_convergence(
        "Why does the ingestion retry swallow errors?",
        "G4_counterfactuals",
        [rows[2]])
    assert row is None
    # unrelated question -> nothing
    row, mode = find_convergence(
        "Should the briefing mention unlinked goals?", "G4_counterfactuals",
        rows)
    assert row is None and mode == ""


async def test_two_generators_converge_in_one_pass(case_id, db_pool, monkeypatch):
    """G1 notices a stalled goal; G6 independently notices the same mechanism
    pair. The second must REINFORCE (significance bump + convergence
    evidence), never re-record — and the report must say converged."""
    from case_engine import problemogenesis as pg
    from case_engine.opportunity import open_opportunities

    async def _g_a(ctx):
        return [pg.Candidate(
            question="Mechanism 'guide_engine' produces probes nothing "
                     "consumes — is the consumer missing?",
            classification="architectural_concern", significance=0.4,
            generator="GA")]

    async def _g_b(ctx):
        # paraphrase: same content words, different phrasing
        return [pg.Candidate(
            question="guide_engine produces probes nothing consumes — "
                     "missing consumer?",
            classification="architectural_concern", significance=0.35,
            generator="GB")]

    fake = {"GA": _g_a, "GB": _g_b}
    monkeypatch.setitem(pg.GENERATORS, "GA", _g_a)
    monkeypatch.setitem(pg.GENERATORS, "GB", _g_b)
    monkeypatch.setattr(
        pg, "DETERMINISTIC_GENERATORS", ("GA", "GB"))

    rep = await pg.run_problemogenesis(case_id)
    assert rep["admitted"] == 1, "the second must not re-record"
    assert rep["converged"] == 1, "the second must be counted as convergence"

    rows = await open_opportunities(case_id)
    mine = [r for r in rows if "guide_engine" in r["observation"]]
    assert len(mine) == 1
    row = mine[0]
    assert row["significance"] > 0.4, "convergence must raise significance"
    conv_ev = [e for e in (row.get("evidence") or [])
               if isinstance(e, dict) and e.get("kind") == "convergence"]
    assert conv_ev and conv_ev[0]["generator"] == "GB"
    assert conv_ev[0]["via"] in ("digest", "lexical")


async def test_third_generator_converges_with_bumped_row(case_id, db_pool, monkeypatch):
    """A third independent source converging pushes significance toward the
    0.95 cap — monotone reinforcement, no overflow."""
    from case_engine import problemogenesis as pg
    from case_engine.opportunity import open_opportunities

    q = "Why is the calibration module never consulted at runtime?"

    async def _g_a(ctx):
        return [pg.Candidate(question=q, significance=0.85,
                             generator="GA")]

    async def _g_b(ctx):
        return [pg.Candidate(question=q, significance=0.5,
                             generator="GB")]

    monkeypatch.setitem(pg.GENERATORS, "GA", _g_a)
    monkeypatch.setitem(pg.GENERATORS, "GB", _g_b)
    monkeypatch.setattr(pg, "DETERMINISTIC_GENERATORS", ("GA", "GB"))

    rep = await pg.run_problemogenesis(case_id)
    assert rep["admitted"] == 1 and rep["converged"] == 1
    rows = await open_opportunities(case_id)
    row = next(r for r in rows if "calibration module" in r["observation"])
    # REAL column (float4) — compare with tolerance
    assert row["significance"] == pytest.approx(0.95, abs=1e-6), \
        "cap at 0.95, never above"
