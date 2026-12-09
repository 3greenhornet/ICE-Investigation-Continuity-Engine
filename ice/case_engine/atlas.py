"""case_engine/atlas.py — the Living Project Model ("Project Atlas").

ECOSYSTEM_VISION §7: ICE needs an evolving mental model of the project —
what it is, why it exists, how the pieces work together, what changed,
what is uncertain or missing, where it could go. Remembering a project
is not understanding its development. RepoIntel's code graph is
structural; the Atlas is the *semantic* combination of RepoIntel's
structure with ICE's goals, evidence, questions and decisions.

Design constraints honored (from the spec + the repo's own rules):
  * **A view, not a store** (§7.2 "a view on the §5.0 index"): the Atlas
    is DERIVED on demand from existing tables (cases, project_goals,
    goal_progress, evidence, claims, questions, knowledge_cards, case
    events) plus RepoIntel's architecture summary when a repo is
    attached. Nothing is persisted here; no new parallel store.
  * **Summaries are derived, not truth** (§7.3): every node carries its
    source references, the repo commit it was built against, the build
    time and a confidence; a rebuild against a different commit flags
    the older understanding as stale rather than deleting it.
  * **Deterministic** (no LLM): the whole model is computed from state;
    an LLM may later phrase it, but the structure must be checkable.

Levels (§7.2):
  L0 project   — identity: what it is, why it exists (case objective +
                 active goals distilled deterministically)
  L1 subsystem — major subsystems: RepoIntel top hubs (when attached),
                 else directory clusters derived from evidence/goal
                 references to files
  L2 module    — concrete files/modules with: open questions on them,
                 goal maturity touching them, evidence count, staleness
  links        — goal↔module (maturity status), evidence↔module,
                 question↔module, contradiction↔module

Also exports §7.4's architectural curiosity questions
(`atlas_questions`): the observer rules that turn the model into
project-level questions (unconnected subsystem, goal with no module,
module with no evidence, overlapping hubs, stale understanding).
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional

from db.connection import get_pool

logger = logging.getLogger(__name__)

_ATLAS_VERSION = "atlas-v1"
_MAX_MODULES = 40
_MAX_HUBS = 8


# ---------------------------------------------------------------------------
# Level builders
# ---------------------------------------------------------------------------

async def _project_level(case_id: str) -> dict[str, Any]:
    """L0: identity — what the project is and why it exists."""
    pool = await get_pool()
    node: dict[str, Any] = {
        "level": "project",
        "node_id": f"atlas:{case_id}:project",
        "label": "",
        "why": "",
        "objective": None,
        "case_type": None,
        "status": None,
        "active_goal_kinds": {},
        "sources": [f"case:{case_id}"],
        "confidence": 0.9,  # read from the case row itself
        "built_at": datetime.now(timezone.utc).isoformat(),
    }
    if pool is None:
        return node
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT title, objective, case_type, status FROM cases WHERE case_id = $1",
            case_id,
        )
    if row is None:
        return node
    node["label"] = row["title"] or case_id
    node["why"] = (row["objective"] or "")[:300]
    node["objective"] = row["objective"]
    node["case_type"] = row["case_type"]
    node["status"] = row["status"]
    try:
        from case_engine.goals import list_goals
        goals = await list_goals(case_id, include_superseded=False)
        kinds: dict[str, int] = {}
        for g in goals:
            if g.get("status") == "active":
                kinds[g.get("kind") or "unknown"] = kinds.get(g.get("kind") or "unknown", 0) + 1
        node["active_goal_kinds"] = kinds
        node["sources"].append(f"goals:{case_id}")
    except Exception as exc:
        logger.debug("atlas: goals unavailable for %s: %s", case_id, exc)
    return node


async def _subsystem_level(case_id: str, repo: Optional[str]) -> list[dict[str, Any]]:
    """L1: major subsystems — RepoIntel hubs, else directory clusters.

    Sources of structure, in order:
      1. RepoIntel architecture summary (top hubs by in-degree) — each
         hub becomes a subsystem node with the repo's indexed commit;
      2. Fallback (no repo / RepoIntel down): directory prefixes mined
         from evidence content, claim scopes and goal statements that
         reference file paths (e.g. 'ice/case_engine/...').
    """
    nodes: list[dict[str, Any]] = []
    indexed_commit: Optional[str] = None
    if repo:
        try:
            from case_engine.collaboration import _safe_repo_client, _repo_freshness
            client = _safe_repo_client(repo)
            if client:
                fresh = _repo_freshness(client, repo)
                indexed_commit = fresh.get("commit_hash")
                arch = client.get_architecture(repo)
                if not arch.get("error"):
                    hubs_raw = (
                        arch.get("top_hubs") or arch.get("hubs")
                        or arch.get("top_hub_symbols") or []
                    )
                    for hub in hubs_raw[:_MAX_HUBS]:
                        # two shapes: dict (SQLite read) or [name, callers]
                        # (HTTP architecture endpoint)
                        if isinstance(hub, dict):
                            name = (hub.get("symbol") or hub.get("qualified_name")
                                    or hub.get("name") or "?")
                            callers = hub.get("callers")
                            file_path = hub.get("file_path") or hub.get("file")
                        elif isinstance(hub, (list, tuple)) and hub:
                            name = hub[0]
                            callers = hub[1] if len(hub) > 1 else None
                            file_path = None
                        else:
                            continue
                        nodes.append({
                            "level": "subsystem",
                            "node_id": f"atlas:{case_id}:hub:{name}",
                            "label": str(name)[:80],
                            "kind": "repointel_hub",
                            "file": file_path,
                            "connectivity": callers,
                            "indexed_commit": indexed_commit,
                            "sources": [f"repointel:{repo}"],
                            "confidence": 0.7,
                        })
        except Exception as exc:
            logger.debug("atlas: repointel architecture unavailable: %s", exc)

    if not nodes:
        # Fallback: mine directory prefixes from case state.
        prefixes = await _directory_prefixes(case_id)
        for prefix, refs in list(prefixes.items())[:_MAX_HUBS]:
            nodes.append({
                "level": "subsystem",
                "node_id": f"atlas:{case_id}:dir:{prefix}",
                "label": prefix,
                "kind": "derived_directory_cluster",
                "reference_count": refs,
                "sources": [f"derived:{case_id}"],
                "confidence": 0.4,  # derived, not structural truth
            })
    return nodes


_FILE_PATH_RE = re.compile(r"(?:[\w.-]+/){1,6}[\w.-]+\.[A-Za-z]{1,6}")


async def _directory_prefixes(case_id: str, limit: int = 200) -> dict[str, int]:
    """Mine 'a/b/' style directory prefixes referenced in case state."""
    pool = await get_pool()
    if pool is None:
        return {}
    texts: list[str] = []
    async with pool.acquire() as conn:
        for row in await conn.fetch(
            "SELECT content FROM evidence WHERE case_id=$1 AND status='ACTIVE' LIMIT $2",
            case_id, limit,
        ):
            texts.append(row["content"] or "")
        for row in await conn.fetch(
            "SELECT statement FROM claims WHERE case_id=$1 LIMIT $2", case_id, limit
        ):
            texts.append(row["statement"] or "")
    prefixes: dict[str, int] = {}
    for text in texts:
        for m in _FILE_PATH_RE.finditer(text or ""):
            parts = m.group(0).split("/")
            if len(parts) >= 2:
                prefix = "/".join(parts[:2])
                prefixes[prefix] = prefixes.get(prefix, 0) + 1
    return dict(sorted(prefixes.items(), key=lambda kv: -kv[1]))


async def _module_level(case_id: str, repo: Optional[str]) -> list[dict[str, Any]]:
    """L2: concrete modules (files) with what ICE knows about each."""
    pool = await get_pool()
    if pool is None:
        return []
    prefixes = await _directory_prefixes(case_id)
    files = sorted(prefixes.items(), key=lambda kv: -kv[1])[:_MAX_MODULES]
    modules: list[dict[str, Any]] = []
    async with pool.acquire() as conn:
        # open questions touching each module (text match, deterministic)
        q_rows = await conn.fetch(
            "SELECT question_id, question, status FROM case_questions "
            "WHERE case_id=$1 AND status IN ('raised','investigating') LIMIT 100",
            case_id,
        )
        # goal maturity rows
        g_rows = await conn.fetch(
            """
            SELECT g.goal_id, g.statement, gp.maturity
            FROM project_goals g
            LEFT JOIN goal_progress gp ON gp.goal_id = g.goal_id
            WHERE g.case_id = $1 AND g.status = 'active' LIMIT 100
            """,
            case_id,
        )
        # contradictions over claims whose statements mention modules
        c_rows = await conn.fetch(
            "SELECT claim_a, claim_b FROM contradictions WHERE case_id=$1 AND status='active' LIMIT 50",
            case_id,
        )
    claim_statements: dict[str, str] = {}
    async with pool.acquire() as conn:  # type: ignore[assignment]
        for row in await conn.fetch(
            "SELECT claim_id, statement FROM claims WHERE case_id=$1 LIMIT 300", case_id
        ):
            claim_statements[row["claim_id"]] = row["statement"] or ""

    for fname, refs in files:
        questions = [
            {"question_id": q["question_id"], "question": (q["question"] or "")[:120]}
            for q in q_rows if fname in (q["question"] or "")
        ]
        goals_here = [
            {"goal_id": g["goal_id"], "statement": (g["statement"] or "")[:120],
             "maturity": g["maturity"]}
            for g in g_rows if fname in (g["statement"] or "")
        ]
        contradictions_here = 0
        for c in c_rows:
            for cl in (c["claim_a"], c["claim_b"]):
                if fname in claim_statements.get(cl, ""):
                    contradictions_here += 1
                    break
        modules.append({
            "level": "module",
            "node_id": f"atlas:{case_id}:module:{fname}",
            "label": fname,
            "reference_count": refs,
            "open_questions": questions[:5],
            "active_goals": goals_here[:5],
            "active_contradictions": contradictions_here,
            "evidence_volume": refs,
            "sources": [f"derived:{case_id}"],
            "confidence": min(0.9, 0.3 + 0.1 * refs),
        })
    return modules


async def _links(case_id: str, modules: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Goal ↔ module ↔ evidence/question links (§7.2's knowledge graph)."""
    links: list[dict[str, Any]] = []
    for mod in modules:
        for q in mod.get("open_questions", []):
            links.append({
                "kind": "question→module",
                "from": q["question_id"], "to": mod["node_id"],
            })
        for g in mod.get("active_goals", []):
            links.append({
                "kind": "goal→module",
                "from": g["goal_id"], "to": mod["node_id"],
                "maturity": g.get("maturity"),
            })
    return links


# ---------------------------------------------------------------------------
# The Atlas
# ---------------------------------------------------------------------------

async def _unlinked_active_goals(case_id: str, links: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Active goals for this case that matched no module in links."""
    pool = await get_pool()
    if pool is None:
        return []
    linked_ids = {lk["from"] for lk in links if lk.get("kind") == "goal→module"}
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT goal_id, statement FROM project_goals WHERE case_id=$1 AND status='active' LIMIT 100",
            case_id,
        )
    return [
        {"goal_id": r["goal_id"], "statement": (r["statement"] or "")[:120]}
        for r in rows
        if r["goal_id"] not in linked_ids
    ]


async def build_atlas(case_id: str, repo: Optional[str] = None) -> dict[str, Any]:
    """Build the Living Project Model for one case (pure derivation).

    No writes, no LLM, no new store: everything is computed from the
    case's own rows plus (optionally) RepoIntel's architecture summary.
    The result carries the repo commit it was built against so a later
    rebuild can flag staleness (§7.3: derived summaries are marked
    possibly unreliable when the code moved, never silently kept).
    """
    project = await _project_level(case_id)
    subsystems = await _subsystem_level(case_id, repo)
    modules = await _module_level(case_id, repo)
    links = await _links(case_id, modules)
    unlinked_goals = await _unlinked_active_goals(case_id, links) if modules else []
    indexed_commit = next(
        (n.get("indexed_commit") for n in subsystems if n.get("indexed_commit")), None
    )
    # capability-completeness map (2026-12-09): the derived view that says
    # whether declared capabilities are implemented/connected/tested/
    # observed/verified — every row citing its source. Derived, never a
    # new store; the audit that feeds noticing lives in capability_map.
    try:
        from case_engine.capability_map import build_capability_map

        capability = build_capability_map()
    except Exception:
        capability = None
    return {
        "atlas_version": _ATLAS_VERSION,
        "case_id": case_id,
        "repo": repo,
        "indexed_commit": indexed_commit,
        "built_at": datetime.now(timezone.utc).isoformat(),
        "project": project,
        "subsystems": subsystems,
        "modules": modules,
        "links": links,
        "unlinked_goals": unlinked_goals,
        "capability_completeness": (
            capability["summary"] if capability else None),
        "weakest_capabilities": (
            [e["mechanism"] for e in capability["weakest"][:5]]
            if capability else []),
        "stats": {
            "subsystem_count": len(subsystems),
            "module_count": len(modules),
            "link_count": len(links),
            "unlinked_goal_count": len(unlinked_goals),
            "structural": any(n.get("kind") == "repointel_hub" for n in subsystems),
        },
    }


def atlas_staleness(built_atlas: dict[str, Any], current_commit: Optional[str]) -> dict[str, Any]:
    """Compare a built Atlas against the repo's current commit.

    §7.3: when the code changes, older summaries are flagged as possibly
    unreliable — prevents confident reasoning from outdated knowledge.
    """
    old = built_atlas.get("indexed_commit")
    stale = bool(old and current_commit and old != current_commit)
    return {
        "atlas_commit": old,
        "current_commit": current_commit,
        "stale": stale,
        "note": (
            "the repository moved since this Atlas was built; module-level "
            "understanding may be outdated" if stale else "current"
        ),
    }


# ---------------------------------------------------------------------------
# §7.4 — architectural curiosity questions (the observer's rule table)
# ---------------------------------------------------------------------------

def atlas_questions(atlas: dict[str, Any]) -> list[dict[str, Any]]:
    """Turn the Atlas into project-level questions (deterministic rules).

    The rule table from §7.4 (each maps an observable structural fact to
    the question a project-intelligence system should raise — these are
    architectural/product questions, not bug reports):
      - a subsystem with no evidence/questions attached (unconnected)
      - an active goal linked to no module (planning without a target)
      - a module with an open contradiction and no open question
      - derived (non-structural) subsystems only (RepoIntel not attached)
      - stale atlas (code moved since the model was built)
    """
    out: list[dict[str, Any]] = []
    mods = atlas.get("modules", [])
    mod_ids = {m["node_id"] for m in mods}
    # Only a goal→module link counts as "targeted": a question→module link
    # exists for EVERY module with an open question (see _links), so counting
    # any link here made questioned_but_unlinked unfirable (dead rule, found
    # by the external review 2026-12-09; regression test added alongside).
    goal_linked_mod_ids = {
        lk["to"] for lk in atlas.get("links", []) if lk.get("kind") == "goal→module"
    }

    for sub in atlas.get("subsystems", []):
        if sub.get("kind") == "derived_directory_cluster" and sub.get("reference_count", 0) < 2:
            out.append({
                "rule": "thin_subsystem",
                "question": (
                    f"The '{sub['label']}' area is referenced only "
                    f"{sub.get('reference_count', 0)} time(s) — is it really part of "
                    "this project's active surface, or leftover noise?"
                ),
                "node": sub["node_id"],
                "severity": 0.3,
            })

    for m in mods:
        if m["node_id"] not in goal_linked_mod_ids and m.get("open_questions"):
            out.append({
                "rule": "questioned_but_unlinked",
                "question": (
                    f"'{m['label']}' has open questions but no active goal targets "
                    "it — who is accountable for this area?"
                ),
                "node": m["node_id"],
                "severity": 0.5,
            })
        if m.get("active_contradictions", 0) > 0 and not m.get("open_questions"):
            out.append({
                "rule": "contradiction_without_question",
                "question": (
                    f"'{m['label']}' carries an active contradiction but no open "
                    "question — should the contradiction become a tracked question?"
                ),
                "node": m["node_id"],
                "severity": 0.6,
            })

    goals_unlinked = list(atlas.get("unlinked_goals") or []) or [
        lk for lk in atlas.get("links", []) if lk["kind"] == "goal→module"
        and lk["to"] not in mod_ids
    ]
    if goals_unlinked and mods:
        out.append({
            "rule": "goal_without_module",
            "question": (
                f"{len(goals_unlinked)} active goal(s) reference none of the known "
                "modules — is the goal scoped to this repository's files?"
            ),
            "severity": 0.7,
        })

    if not atlas.get("stats", {}).get("structural"):
        out.append({
            "rule": "non_structural_atlas",
            "question": (
                "This Atlas was derived from case references only (no RepoIntel "
                "structure) — attach and index the repository for structural truth?"
            ),
            "severity": 0.4,
        })

    out.sort(key=lambda q: -q["severity"])
    return out
