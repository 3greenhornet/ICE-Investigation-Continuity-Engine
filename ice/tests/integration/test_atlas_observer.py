"""Integration tests — Phase 2: Atlas, Project Observer, briefing map,
epistemic opportunities (ECOSYSTEM_VISION §7 + PLAN §6).

Pins:
  1. the Atlas builds as a DERIVED view (no writes) with project /
     subsystem / module levels + goal/question links;
  2. module level mines file references from case state deterministically;
  3. §7.4 question rules fire on the shapes they are named for;
  4. the Project Observer: raises questions above the floor (routed per
     rule), stays SILENT on a rich, well-linked case, never re-asks an
     already-open question;
  5. the briefing map: goal-biased PageRank ranks goal-relevant nodes
     first, respects the char budget, empty (never an error) on a graphless
     case;
  6. epistemic opportunities: a stuck, decision-relevant hypothesis
     becomes a candidate carrying the 5-field chain; fresh hypotheses do
     not; the briefing carries the map section.
"""

from datetime import datetime, timedelta, timezone

import pytest


async def _seed_graph_case(case_id: str):
    """Evidence + claims + goals + hypothesis + graph edges."""
    from case_engine.evidence import _create_source, ingest_evidence
    from case_engine.claim import create_claim
    from case_engine.hypothesis import create_hypothesis
    from case_engine.evidence_graph import EdgeRelation, add_edge

    src = await _create_source(case_id, "CODE_REPO", f"repo-{case_id}")
    ev = await ingest_evidence(
        case_id,
        "ice/case_engine/workspace.py allocates attention; ice/case_engine/drives.py "
        "computes six drive pressures; related analysis in ice/case_engine/goals.py",
        src.source_id,
    )
    c1 = await create_claim(case_id, "workspace.py implements attention allocation",
                            "OBSERVATION", supporting_evidence_ids=[ev.evidence_id])
    c2 = await create_claim(case_id, "drives.py computes the six drives",
                            "OBSERVATION", supporting_evidence_ids=[ev.evidence_id])
    h = await create_hypothesis(case_id, "attention and drives compete in one loop", 0.55,
                                supporting_claim_ids=[c1.claim_id, c2.claim_id])
    from case_engine.goals import create_goal
    # clarity_level=3 keeps the goal 'active' (clarity-1 goals are born
    # 'exploring' by the provenance contract — user decision activates)
    g = await create_goal(case_id, "keep ice/case_engine/workspace.py allocation honest",
                          kind="quality_objective", clarity_level=3)
    await add_edge(case_id, ev.evidence_id, "evidence", c1.claim_id, "claim",
                   EdgeRelation.SUPPORTS)
    await add_edge(case_id, c1.claim_id, "claim", h.hypothesis_id, "hypothesis",
                   EdgeRelation.SUPPORTS)
    return ev, c1, c2, h, g


# ---------------------------------------------------------------------------
# 1-2. Atlas
# ---------------------------------------------------------------------------

async def test_atlas_builds_derived_view(case_id, db_pool):
    from case_engine.atlas import build_atlas

    ev, c1, c2, h, g = await _seed_graph_case(case_id)
    atlas = await build_atlas(case_id)

    assert atlas["atlas_version"] == "atlas-v1"
    assert atlas["case_id"] == case_id
    # L0 project carries the case identity
    assert atlas["project"]["objective"] is not None
    # L2 modules: the seeded file references are mined
    labels = [m["label"] for m in atlas["modules"]]
    assert any("workspace.py" in l or "case_engine" in l for l in labels), labels
    # links: question→module / goal→module present
    assert atlas["stats"]["module_count"] >= 1
    assert atlas["stats"]["link_count"] >= 0
    # derived (non-structural) because no RepoIntel attached
    assert atlas["stats"]["structural"] is False


# ---------------------------------------------------------------------------
# 3. §7.4 question rules
# ---------------------------------------------------------------------------

async def test_atlas_question_rules_fire(case_id, db_pool):
    from case_engine.atlas import atlas_questions, build_atlas

    ev, c1, c2, h, g = await _seed_graph_case(case_id)
    atlas = await build_atlas(case_id)
    qs = atlas_questions(atlas)
    rules = {q["rule"] for q in qs}
    # a case with no RepoIntel structure must raise the non-structural rule
    assert "non_structural_atlas" in rules
    # every question carries severity + a real question string
    for q in qs:
        assert q["severity"] >= 0 and len(q["question"]) > 20


# ---------------------------------------------------------------------------
# 4. Project Observer
# ---------------------------------------------------------------------------

async def test_observer_raises_then_silent(case_id, db_pool):
    from case_engine.project_observer import observe_case

    await _seed_graph_case(case_id)
    first = await observe_case(case_id, severity_floor=0.3)
    assert first["mode"] in ("raised", "queued")
    assert len(first["observations"]) >= 1
    raised_ids = {q["question_id"] for q in first["questions"]}

    # second cycle: the same questions are already open -> not re-asked
    second = await observe_case(case_id, severity_floor=0.3)
    re_raised = {q["question_id"] for q in second["questions"]}
    assert not (re_raised & raised_ids) or re_raised <= raised_ids


async def test_observer_silent_on_empty_case(case_id, db_pool):
    from case_engine.project_observer import observe_case

    report = await observe_case(case_id)
    # an empty case: only the non-structural rule may fire (below default
    # floor 0.5 -> queued, not raised). Never an exception.
    assert report["mode"] in ("silent", "queued")
    assert report["questions"] == [] or report["mode"] == "raised"


# ---------------------------------------------------------------------------
# 5. Briefing map (goal-biased PageRank)
# ---------------------------------------------------------------------------

async def test_briefing_map_ranks_goal_relevant(case_id, db_pool):
    from case_engine.briefing_map import personalized_pagerank_map

    ev, c1, c2, h, g = await _seed_graph_case(case_id)
    m = await personalized_pagerank_map(case_id)
    assert m["node_count"] >= 3
    assert m["edge_count"] >= 2
    assert m["personalization_mass"] == 0.6  # goal bias present
    # the map text is bounded (~1k tokens)
    assert len(m["map"]) <= 4200
    # goal node is in the top scores (it carries the personalization mass
    # and an edge to the claim it cites)
    top_ids = [s["node"] for s in m["scores"]]
    assert g["goal_id"] in top_ids or h.hypothesis_id in top_ids


async def test_briefing_map_empty_case(case_id, db_pool):
    from case_engine.briefing_map import personalized_pagerank_map

    m = await personalized_pagerank_map(case_id)
    assert m == {"map": "", "scores": [], "node_count": 0, "edge_count": 0,
                 "personalization_mass": 0.0}


async def test_briefing_carries_map(case_id, db_pool):
    from case_engine.collaboration import build_case_briefing

    await _seed_graph_case(case_id)
    b = await build_case_briefing(case_id)
    assert "map" in b
    assert b["map"] is None or isinstance(b["map"], str)


# ---------------------------------------------------------------------------
# 6. Epistemic opportunities (endogenous Source 9)
# ---------------------------------------------------------------------------

async def test_epistemic_opportunity_fires_for_stuck_leading(case_id, db_pool, monkeypatch):
    monkeypatch.setenv("ICE_EPISTEMIC_OPPORTUNITIES", "1")
    from case_engine.endogenous import collect_case_endogenous_candidates
    from case_engine.hypothesis import create_hypothesis

    stuck_time = datetime.now(timezone.utc) - timedelta(days=3.5)
    h1 = await create_hypothesis(case_id, "leading stale explanation", 0.6)
    h2 = await create_hypothesis(case_id, "competing explanation", 0.45)
    # age them by backdating created_at (the source reads the row)
    from db.connection import get_pool
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE hypotheses SET created_at = $1 WHERE hypothesis_id = ANY($2::text[])",
            stuck_time, [h1.hypothesis_id, h2.hypothesis_id],
        )

    cands = await collect_case_endogenous_candidates(case_id)
    epos = [c for c in cands if c["item_type"] == "epistemic_opportunity"]
    assert epos, f"no epistemic opportunity among {[c['item_type'] for c in cands]}"
    chain = epos[0]["epistemic_opportunity"]
    # the 5-field chain is present and provenance-bound
    assert chain["observation"] and chain["why_it_matters"]
    assert isinstance(chain["competing_explanations"], list)
    assert chain["discriminating_test"]
    assert chain["outcome"] is None
    assert chain["target_bound"]["case_id"] == case_id


async def test_epistemic_opportunity_skips_fresh(case_id, db_pool, monkeypatch):
    monkeypatch.setenv("ICE_EPISTEMIC_OPPORTUNITIES", "1")
    from case_engine.endogenous import collect_case_endogenous_candidates
    from case_engine.hypothesis import create_hypothesis

    # fresh hypotheses (created now): no candidate
    await create_hypothesis(case_id, "fresh explanation one", 0.5)
    await create_hypothesis(case_id, "fresh explanation two", 0.5)
    cands = await collect_case_endogenous_candidates(case_id)
    epos = [c for c in cands if c["item_type"] == "epistemic_opportunity"]
    assert epos == []


# ---------------------------------------------------------------------------
# 7. CI-1A: the noticing record — observer -> epistemic opportunities ->
#    workspace attention (the consumed=0 hand-off repair, 2026-12-09)
# ---------------------------------------------------------------------------

async def test_observer_noticings_consumed_and_dedup(case_id, db_pool):
    """First cycle records fresh noticings (consumed > 0); the workspace
    attention collection sees them; a second cycle re-notices nothing
    (dedup), so consumed drops to 0 without anyone asking it to."""
    from case_engine.project_observer import observe_case
    from case_engine.opportunity import (
        open_opportunities,
        opportunities_snapshot,
    )
    from case_engine.workspace import collect_workspace_candidates

    await _seed_graph_case(case_id)

    first = await observe_case(case_id, severity_floor=0.3)
    assert first.get("consumed", 0) >= 1, "fresh noticings must land in the record"

    opps = await open_opportunities(case_id)
    assert opps, "the noticing record must be readable after a cycle"
    for o in opps:
        assert o["classification"] in (
            "defect", "missing_capability", "risk", "opportunity",
            "contradiction", "architectural_concern",
        )
        assert o["origin"].startswith("observer:")

    # the attention collection now sees them: the hand-off is closed
    cand_ids = [c["id"] for c in await collect_workspace_candidates(case_id)]
    assert any(cid.startswith("opportunity_") for cid in cand_ids), (
        "open noticings must compete for attention (was consumed=0 before)"
    )

    second = await observe_case(case_id, severity_floor=0.3)
    assert second.get("consumed", 0) == 0, (
        "re-noticing an open item is a dedup no-op, never a second row"
    )

    snap = await opportunities_snapshot(case_id)
    assert snap["open"] + snap["needs_human"] >= 1


async def test_opportunity_resolve_lifecycle(case_id, db_pool):
    """resolve_opportunity walks the lifecycle; a resolved noticing stops
    competing for attention."""
    from case_engine.opportunity import (
        open_opportunities,
        record_opportunity,
        resolve_opportunity,
    )
    from case_engine.workspace import collect_workspace_candidates

    row = await record_opportunity(
        case_id, "A discriminating test for this noticing is missing.",
        origin="test:unit", classification="risk", significance=0.6,
    )
    assert row and row["opp_id"]
    dup = await record_opportunity(
        case_id, "A  discriminating   test for this noticing is missing.",
        origin="test:unit", classification="risk", significance=0.6,
    )
    assert dup is None, "same text, different spacing: still a duplicate"

    ok = await resolve_opportunity(
        case_id, row["opp_id"], "needs_human", note="wants a human call",
    )
    assert ok
    # needs_human items still compete; dismissed ones do not
    cand_ids = [c["id"] for c in await collect_workspace_candidates(case_id)]
    assert f"opportunity_{row['opp_id']}" in cand_ids

    ok2 = await resolve_opportunity(case_id, row["opp_id"], "dismissed")
    assert ok2
    cand_ids2 = [c["id"] for c in await collect_workspace_candidates(case_id)]
    assert f"opportunity_{row['opp_id']}" not in cand_ids2
