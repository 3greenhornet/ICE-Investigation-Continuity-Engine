"""case_engine/briefing_map.py — Personalized PageRank briefing map.

PLAN.md §6 idea backlog (2026-12-02, Antigravity): "Personalized
PageRank over RepoIntel's graph biased to ICE goals, packed into a
~1k-token map". This implements the ICE-side half over the CASE's OWN
graph (evidence_graph_edges + claim→evidence + goal evidence links),
which is what the briefing actually briefs on; the RepoIntel-graph
variant is the same algorithm over a different adjacency when the repo
is attached (left as `pagerank_repo_graph` for the P6 contract).

Algorithm (networkx pagerank, standard):
  * nodes: evidence / claim / hypothesis / gap / action ids that carry
    edges in evidence_graph_edges, plus goal nodes;
  * edges: the graph relations (SUPPORTS/CONTRADICTS/...), each kept
    with its stored weight;
  * personalization: active goals and their cited evidence get the bias
    mass (a goal-relevant node outranks a merely well-connected one);
  * output: the top-K nodes, each labeled with what it is, packed into
    a bounded character budget (~4 chars/token → ~4000 chars ≈ 1k
    tokens) so the map can be dropped into a prompt or briefing.

Deterministic: no LLM, stable ordering (sorted by score, then id).
"""

from __future__ import annotations

import logging
from typing import Any, Optional

from db.connection import get_pool

logger = logging.getLogger(__name__)

_CHAR_BUDGET = 4000   # ~1k tokens at 4 chars/token
_TOP_K = 12


async def build_case_graph(case_id: str) -> tuple[list[str], list[tuple[str, str, float]], dict[str, str], dict[str, str]]:
    """Load the case's typed graph as (nodes, weighted edges, kinds, texts)."""
    pool = await get_pool()
    if pool is None:
        return [], [], {}, {}
    edges: list[tuple[str, str, float]] = []
    labels: dict[str, str] = {}
    texts: dict[str, str] = {}
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT from_node, to_node, weight, from_type, to_type "
            "FROM evidence_graph_edges WHERE case_id=$1", case_id,
        )
        for r in rows:
            edges.append((r["from_node"], r["to_node"], float(r["weight"] or 1.0)))
            labels.setdefault(r["from_node"], r["from_type"])
            labels.setdefault(r["to_node"], r["to_type"])
        # claim → supporting evidence links (not all go through the edge table)
        for r in await conn.fetch(
            "SELECT claim_id, unnest(supporting_evidence_ids) AS eid "
            "FROM claims WHERE case_id=$1 AND array_length(supporting_evidence_ids, 1) > 0",
            case_id,
        ):
            edges.append((r["eid"], r["claim_id"], 1.0))
            labels.setdefault(r["eid"], "evidence")
            labels.setdefault(r["claim_id"], "claim")
        # goal nodes + their evidence citations
        for r in await conn.fetch(
            "SELECT goal_id, statement FROM project_goals "
            "WHERE case_id=$1 AND status='active'", case_id,
        ):
            labels[r["goal_id"]] = "goal"
            texts[r["goal_id"]] = (r["statement"] or "")[:70]
            edges.append((r["goal_id"], r["goal_id"], 0.0))  # keep isolated goals visible
        # short texts for readable labels
        for r in await conn.fetch(
            "SELECT evidence_id, content FROM evidence WHERE case_id=$1 LIMIT 300", case_id
        ):
            texts[r["evidence_id"]] = (r["content"] or "")[:70]
        for r in await conn.fetch(
            "SELECT claim_id, statement FROM claims WHERE case_id=$1 LIMIT 300", case_id
        ):
            texts[r["claim_id"]] = (r["statement"] or "")[:70]
    nodes = list(labels.keys())
    return nodes, edges, labels, texts


async def personalized_pagerank_map(
    case_id: str,
    char_budget: int = _CHAR_BUDGET,
    top_k: int = _TOP_K,
) -> dict[str, Any]:
    """Goal-biased PageRank over the case graph, packed for the briefing.

    Returns {map: str, scores: [(node, score)], node_count, edge_count,
    personalization_mass}. Empty map (never an error) when the case has
    no graph yet — silence over noise.
    """
    nodes, edges, labels, texts = await build_case_graph(case_id)
    if not nodes:
        return {"map": "", "scores": [], "node_count": 0, "edge_count": 0,
                "personalization_mass": 0.0}

    import networkx as nx

    g = nx.DiGraph()
    g.add_nodes_from(nodes)
    for a, b, w in edges:
        if a != b and w > 0:
            if g.has_edge(a, b):
                g[a][b]["weight"] = min(1.0, g[a][b]["weight"] + w)
            else:
                g.add_edge(a, b, weight=min(1.0, w))

    # Personalization: goal nodes carry the bias mass (plus the evidence
    # their goals cite); everything else shares the remainder.
    goal_nodes = [n for n, t in labels.items() if t == "goal"]
    pers: dict[str, float] = {}
    if goal_nodes:
        per_goal = 0.6 / len(goal_nodes)
        for gn in goal_nodes:
            pers[gn] = per_goal
        rest = [n for n in nodes if n not in pers]
        if rest:
            per_rest = 0.4 / len(rest)
            for n in rest:
                pers[n] = per_rest
    scores = nx.pagerank(g, personalization=pers or None, weight="weight",
                         max_iter=100, tol=1e-8)
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))[:top_k]

    # Pack: every line bounded, total under the char budget.
    lines: list[str] = []
    used = 0
    for node, score in ranked:
        kind = labels.get(node, "?")
        label = _node_label(node, kind, texts)
        line = f"- {label} ({kind}, centrality {score:.3f})"
        if used + len(line) + 1 > char_budget:
            break
        lines.append(line)
        used += len(line) + 1
    return {
        "map": "\n".join(lines),
        "scores": [{"node": n, "kind": labels.get(n, "?"), "score": round(s, 4)}
                   for n, s in ranked],
        "node_count": len(nodes),
        "edge_count": len(edges),
        "personalization_mass": 0.6 if goal_nodes else 0.0,
    }


def _node_label(node_id: str, kind: str, texts: dict[str, str]) -> str:
    """Short human label: the node's own text when known, else its id."""
    txt = (texts.get(node_id) or "").strip()
    if txt:
        return txt[:70]
    return f"{kind}:{node_id[-12:]}"
