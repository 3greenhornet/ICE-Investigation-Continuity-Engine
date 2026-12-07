"""Integration tests for proposed-edge resolution events
(case_engine/proposed_edges.py::resolve_proposed_edge, Part 4 polish 2026-12-07).

Closes the documented deviation (doc Part 2 §10.4 option 2): accept and
reject of an NLI-proposed claim->hypothesis edge used to be app-route
mutations with INFO logs only. They are now a single case_engine
mutation emitting exactly one allow-listed event
(proposed_edge_accepted / proposed_edge_rejected), with the graph edge
committed on accept and untouched on reject.
"""

import uuid

import pytest

from case_engine.case import create_case
from case_engine.claim import create_claim
from case_engine.evidence import _create_source, ingest_evidence
from case_engine.hypothesis import create_hypothesis
from case_engine.proposed_edges import resolve_proposed_edge
from db.connection import get_pool

_seq = 0


async def _seed_proposed_edge():
    """Case + claim + hypothesis + one PENDING proposed edge row."""
    global _seq
    _seq += 1
    case = await create_case(
        f"Proposed edge case {_seq}", "Test proposed edge resolution"
    )
    src = await _create_source(case.case_id, "HUMAN", None)
    ev = await ingest_evidence(
        case.case_id, "Latency spiked after the deploy.", src.source_id
    )
    claim = await create_claim(
        case.case_id, "Latency spiked after the deploy.", "OBSERVATION",
        supporting_evidence_ids=[ev.evidence_id],
    )
    hyp = await create_hypothesis(
        case.case_id, "The deploy caused the latency spike",
        initial_confidence=0.4, reason="test",
    )
    edge_id = f"proposed_{uuid.uuid4().hex[:12]}"
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO proposed_edges (
                edge_id, case_id, from_node, from_type, to_node, to_type,
                relation, confidence, model_used, status
            ) VALUES ($1, $2, $3, 'claim', $4, 'hypothesis',
                      'supports', 0.82, 'test-nli', 'pending')
            """,
            edge_id, case.case_id, claim.claim_id, hyp.hypothesis_id,
        )
    return edge_id, case.case_id, claim.claim_id, hyp.hypothesis_id


@pytest.mark.integration
@pytest.mark.asyncio
async def test_accept_emits_one_event_and_commits_graph_edge(db_pool):
    edge_id, case_id, claim_id, hyp_id = await _seed_proposed_edge()
    result = await resolve_proposed_edge(edge_id, accept=True)
    assert result["status"] == "accepted"
    assert result["case_id"] == case_id
    assert result["graph_edge_id"]
    assert result["event_type"] == "proposed_edge_accepted"

    pool = await get_pool()
    async with pool.acquire() as conn:
        # exactly ONE event, with the payload table's fields
        events = await conn.fetch(
            "SELECT event_type, payload FROM case_events "
            "WHERE case_id = $1 AND event_type LIKE 'proposed_edge%'",
            case_id,
        )
        assert len(events) == 1
        assert events[0]["event_type"] == "proposed_edge_accepted"
        # the real edge exists with the proposal's confidence as weight
        weight = await conn.fetchval(
            "SELECT weight FROM evidence_graph_edges "
            "WHERE from_node = $1 AND to_node = $2 AND relation = 'SUPPORTS'",
            claim_id, hyp_id,
        )
        assert weight == pytest.approx(0.82)
        # proposal resolved
        status = await conn.fetchval(
            "SELECT status FROM proposed_edges WHERE edge_id = $1", edge_id
        )
        assert status == "accepted"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_reject_emits_one_event_and_leaves_graph_untouched(db_pool):
    edge_id, case_id, claim_id, hyp_id = await _seed_proposed_edge()
    result = await resolve_proposed_edge(edge_id, accept=False)
    assert result["status"] == "rejected"
    assert result["graph_edge_id"] is None
    assert result["event_type"] == "proposed_edge_rejected"

    pool = await get_pool()
    async with pool.acquire() as conn:
        events = await conn.fetch(
            "SELECT event_type FROM case_events "
            "WHERE case_id = $1 AND event_type LIKE 'proposed_edge%'",
            case_id,
        )
        assert len(events) == 1
        assert events[0]["event_type"] == "proposed_edge_rejected"
        n_edges = await conn.fetchval(
            "SELECT COUNT(*) FROM evidence_graph_edges "
            "WHERE from_node = $1 AND to_node = $2", claim_id, hyp_id,
        )
        assert n_edges == 0
        status = await conn.fetchval(
            "SELECT status FROM proposed_edges WHERE edge_id = $1", edge_id
        )
        assert status == "rejected"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_resolving_twice_raises(db_pool):
    edge_id, _case_id, *_ = await _seed_proposed_edge()
    await resolve_proposed_edge(edge_id, accept=False)
    with pytest.raises(ValueError, match="already rejected"):
        await resolve_proposed_edge(edge_id, accept=False)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_unknown_edge_raises(db_pool):
    with pytest.raises(ValueError, match="not found"):
        await resolve_proposed_edge("proposed_doesnotexist", accept=True)
