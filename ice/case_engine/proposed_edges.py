"""case_engine/proposed_edges.py — human review of NLI-proposed evidence edges.

Owner:      Part 4 polish (2026-12-07, other agent) — moved here and made
            race-safe during the 2026-12-07 merge review (Claude).
Purpose:    Accept or reject a pending row of ``proposed_edges``. Accepting
            writes the real ``evidence_graph_edges`` row; rejecting does not
            touch the graph. Each resolution emits exactly ONE case_events
            row (``proposed_edge_accepted`` / ``proposed_edge_rejected``).

Why a module of its own: ``nli.py`` only PROPOSES (it writes
``proposed_edges`` and never the evidence graph — AGENTS/CLAUDE contract).
The resolution is a human decision with a graph write, so it lives beside
the graph, not inside the NLI judge.

Concurrency: the pending row is CLAIMED with a conditional UPDATE
(``WHERE status = 'pending' RETURNING ...``) before any graph write, so two
simultaneous accepts cannot both add an edge (the second gets "already
accepted"). If the graph write fails after the claim, the claim is rolled
back to 'pending' so the proposal is not lost and no event is emitted.
"""

import logging
from typing import Optional

logger = logging.getLogger("case_engine.proposed_edges")

_COLUMNS = (
    "edge_id, case_id, from_node, from_type, to_node, to_type, relation, "
    "confidence, model_used, status"
)


def _row_to_proposed_edge(row) -> dict:
    return {
        "edge_id": row["edge_id"],
        "case_id": row["case_id"],
        "from_node": row["from_node"],
        "from_type": row["from_type"],
        "to_node": row["to_node"],
        "to_type": row["to_type"],
        "relation": row["relation"],
        "confidence": row["confidence"],
        "model_used": row["model_used"],
        "status": row["status"],
    }


async def resolve_proposed_edge(edge_id: str, accept: bool) -> dict:
    """Accept or reject a pending proposed edge.

    Returns:
        {"status": "accepted"|"rejected", "edge_id", "case_id",
         "graph_edge_id": <str|None>, "relation", "event_type"}

    Raises:
        ValueError               edge missing ("not found") or not pending /
                                 unknown relation (routes map to 404 / 400).
        DatabaseUnavailableError no pool.
    """
    from db.connection import get_pool
    from case_engine import _emit_event
    from case_engine.exceptions import DatabaseUnavailableError
    from case_engine.evidence_graph import EdgeRelation, add_edge

    pool = await get_pool()
    if pool is None:
        raise DatabaseUnavailableError("Cannot resolve proposed edge: no DB pool")

    status = "accepted" if accept else "rejected"

    async with pool.acquire() as conn:
        current = await conn.fetchrow(
            f"SELECT {_COLUMNS} FROM proposed_edges WHERE edge_id = $1", edge_id
        )
        if current is None:
            raise ValueError(f"Proposed edge not found: {edge_id}")
        edge = _row_to_proposed_edge(current)
        if edge["status"] != "pending":
            raise ValueError(f"Edge already {edge['status']}")

        relation = None
        if accept:
            relation = {
                "supports": EdgeRelation.SUPPORTS,
                "contradicts": EdgeRelation.CONTRADICTS,
            }.get(edge["relation"])
            if relation is None:
                raise ValueError(f"Unknown relation: {edge['relation']}")

        # Atomic claim: only one caller can move pending -> resolved.
        claimed = await conn.fetchval(
            """
            UPDATE proposed_edges
            SET status = $1, resolved_at = NOW()
            WHERE edge_id = $2 AND status = 'pending'
            RETURNING edge_id
            """,
            status, edge_id,
        )
    if claimed is None:
        raise ValueError("Edge already resolved by a concurrent request")

    graph_edge_id: Optional[str] = None
    if accept:
        try:
            graph_edge_id = await add_edge(
                case_id=edge["case_id"],
                from_node=edge["from_node"],
                from_type=edge["from_type"],
                to_node=edge["to_node"],
                to_type=edge["to_type"],
                relation=relation,
                weight=edge["confidence"],
                metadata={"origin": "nli_proposal", "proposal_id": edge_id},
            )
        except Exception:
            # Undo the claim so the proposal stays reviewable; no event.
            async with pool.acquire() as conn:
                await conn.execute(
                    "UPDATE proposed_edges SET status = 'pending', resolved_at = NULL "
                    "WHERE edge_id = $1 AND status = 'accepted'",
                    edge_id,
                )
            raise

    event_type = f"proposed_edge_{status}"
    await _emit_event(
        edge["case_id"],
        event_type,
        {
            "edge_id": edge_id,
            "relation": edge["relation"],
            "from_node": edge["from_node"],
            "to_node": edge["to_node"],
            "confidence": edge["confidence"],
            "model_used": edge["model_used"],
            "graph_edge_id": graph_edge_id,
            "resolved_status": status,
        },
    )
    logger.info(
        "proposed_edge_%s: %s (%s %s -> %s, conf %.2f, graph_edge=%s)",
        status, edge_id, edge["relation"], edge["from_node"], edge["to_node"],
        edge["confidence"] or 0.0, graph_edge_id,
    )
    return {
        "status": status,
        "edge_id": edge_id,
        "case_id": edge["case_id"],
        "graph_edge_id": graph_edge_id,
        "relation": edge["relation"],
        "event_type": event_type,
    }
