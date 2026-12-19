"""tools_registry.py — Comprehensive MCP Tool Registry for ICE.

Exposes ICE's complete cognitive, forensic, goal-evolution, and codebase grounding
capabilities as standardized MCP tools.
"""

from __future__ import annotations

import functools
import inspect
import json
import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger("ice.mcp.tools")


def _safe(fn: Callable) -> Callable:
    """Wrap a tool function so unhandled exceptions become JSON error payloads."""
    @functools.wraps(fn)
    async def wrapper(*args, **kwargs):
        try:
            return await fn(*args, **kwargs)
        except Exception as exc:
            logger.exception("Tool %s failed: %s", fn.__name__, exc)
            return {"error": f"{type(exc).__name__}: {str(exc)}"}

    return wrapper


# ======================================================================
# 1. CASE MANAGEMENT
# ======================================================================

@_safe
async def create_case(
    title: str,
    objective: str,
    case_type: str = "debug",
    required_confidence: Optional[float] = None,
    decision_deadline: Optional[str] = None,
) -> Dict[str, Any]:
    """Create a new investigation case.

    Args:
        title: Short descriptive case title
        objective: What problem, question, or goal is being investigated
        case_type: 'debug' | 'research' | 'explore'
        required_confidence: 0.0-1.0 (default: 0.85 for debug)
        decision_deadline: Optional ISO-8601 timestamp
    """
    from case_engine.case import create_case as _create
    deadline = None
    if decision_deadline:
        deadline = datetime.fromisoformat(decision_deadline.replace("Z", "+00:00"))
    case = await _create(
        title=title,
        objective=objective,
        case_type=case_type,
        required_confidence=required_confidence,
        decision_deadline=deadline,
    )
    return {"case_id": case.case_id, "status": case.status, "case_type": case.case_type}


@_safe
async def get_case_summary(case_id: Optional[str] = None, repo: Optional[str] = None) -> Dict[str, Any]:
    """Get full summary of a case: counts, leading hypothesis, next action, and briefing highlights."""
    from case_engine.case import get_case_summary as _summary, resolve_case_id

    cid = await resolve_case_id(case_id=case_id, repo=repo)
    out = await _summary(cid)
    try:
        from case_engine.collaboration import build_case_briefing
        b = await build_case_briefing(cid)
        out["briefing_highlights"] = {
            "active_goals": (b.get("found") or {}).get("active_goals", [])[:4],
            "agent_notes": (b.get("found") or {}).get("agent_notes", [])[:3],
            "open_gaps": (b.get("unsure") or {}).get("open_gaps", [])[:3],
            "help_requests": (b.get("needs_you") or {}).get("help_requests", [])[:2],
        }
    except Exception:
        pass
    return out


@_safe
async def list_cases(
    status: Optional[str] = None,
    case_type: Optional[str] = None,
    limit: int = 50,
) -> List[Dict[str, Any]]:
    """List investigation cases with optional filters."""
    from case_engine.case import list_cases as _list
    cases = await _list(status=status, case_type=case_type, limit=limit)
    return [
        {
            "case_id": c.case_id,
            "title": c.title,
            "status": c.status,
            "case_type": c.case_type,
            "updated_at": c.updated_at.isoformat() if c.updated_at else None,
        }
        for c in cases
    ]


# ======================================================================
# 2. GOALS & EVOLVING PROJECT MODEL (ICE Superpower)
# ======================================================================

def _mcp_agent() -> str:
    """Identity recorded for writes made through this MCP server."""
    # Every MCP caller is an agent; ICE_MCP_AGENT names it (the workspace
    # .mcp.json sets 'claude'). Never defaults to 'user': an agent must not
    # pose as the developer (agent provenance, 2026-12-07).
    return (os.getenv("ICE_MCP_AGENT", "agent") or "agent").strip().lower()


@_safe
async def ice_create_goal(
    case_id: Optional[str] = None,
    statement: str = "",
    kind: str = "goal",
    clarity_level: int = 1,
    origin: Optional[str] = None,
    supersedes: Optional[str] = None,
    priority: Optional[int] = None,
    success_criteria: Optional[str] = None,
    tags: Optional[List[str]] = None,
    target_date: Optional[str] = None,
    skip_critique: bool = False,
    repo: Optional[str] = None,
    creator: Optional[str] = None,
    info_source: Optional[str] = None,
) -> Dict[str, Any]:
    """Record an intent node in the Evolving Project Model (auto-resolves case_id if omitted).

    kind: goal, need, actor, scenario, requirement, quality_objective,
          constraint, assumption, decision, alternative, risk,
          open_question, milestone.
    Clarity levels (case_engine.goals.CLARITY_LEVELS):
      1: exploratory / vague intention
      2: emerging direction
      3: partially specified project
      4: defined engineering objective
    Optional: priority 1 (highest)..5, success_criteria, tags, target_date (ISO).
    Agent provenance (ECOSYSTEM_VISION §5.3 gap 4): creator defaults to
    'agent' — a tool caller IS an agent, so its goals are recorded as
    origin='agent_proposal' and get the mandatory critique, never as a
    developer statement. Agents pass creator='<their identity>' (e.g.
    'claude'); a human recording their own goal via a tool passes
    creator='user' explicitly. Critique is enforced inside create_goal()
    for every path (§5.3 gap 3); skip_critique remains as an explicit
    bypass for the caller.
    """
    from case_engine.case import resolve_case_id
    from case_engine.goals import create_goal as _cg

    cid = await resolve_case_id(case_id=case_id, repo=repo)
    # Single validation boundary: create_goal applies critique_policy()
    # (mandatory for machine proposals, advisory for developer goals,
    # exempt for questions/critique artifacts) and records provenance.
    return await _cg(
        case_id=cid,
        statement=statement,
        kind=kind,
        clarity_level=clarity_level,
        origin=origin,
        supersedes=supersedes,
        priority=priority,
        success_criteria=success_criteria,
        tags=tags,
        target_date=target_date,
        creator=creator or _mcp_agent(),
        info_source=info_source,
        critique="skip" if skip_critique else "auto",
    )


@_safe
async def ice_set_goal_status(
    goal_id: str,
    status: str,
    note: str = "",
    decided_by: Optional[str] = None,
) -> Dict[str, Any]:
    """Change a goal's status (exploring / active / satisfied / abandoned).

    Recorded as decided by this MCP caller (ICE_MCP_AGENT, e.g. 'claude'),
    never as the user. Activating a machine-proposed goal follows
    case_engine.goals.activation_policy: trusted agents (ICE_TRUSTED_AGENTS)
    may activate goals whose critique is 'sound'; other agents need a higher
    autonomy dial; risky/conflicting goals always wait for the user. The
    refusal message says why.
    """
    from case_engine.goals import set_goal_status

    return await set_goal_status(
        goal_id, status, decided_by=decided_by or _mcp_agent(), note=note,
    )


@_safe
async def ice_critique_goal(
    goal_id: str,
    repo: Optional[str] = None,
) -> Dict[str, Any]:
    """Critique a goal against constraints/evidence/RepoIntel and propose safer alternatives if risky."""
    from case_engine.goals import critique_goal as _crit

    return await _crit(goal_id=goal_id, repo=repo)


@_safe
async def ice_revise_goal(
    goal_id: str,
    statement: Optional[str] = None,
    clarity_level: Optional[int] = None,
    priority: Optional[int] = None,
    success_criteria: Optional[str] = None,
    tags: Optional[List[str]] = None,
    target_date: Optional[str] = None,
) -> Dict[str, Any]:
    """Create a new version of a goal with the given fields changed; the old
    version is superseded (kept, crossed out), never edited in place."""
    from case_engine.goals import revise_goal
    changes = {k: v for k, v in {
        "statement": statement, "clarity_level": clarity_level, "priority": priority,
        "success_criteria": success_criteria, "tags": tags, "target_date": target_date,
    }.items() if v is not None}
    return await revise_goal(goal_id, **changes)


@_safe
async def ice_sync_goal_maturity(goal_id: str, repo: Optional[str] = None) -> Dict[str, Any]:
    """Assess how far a goal is implemented from RepoIntel's code graph (repo =
    RepoIntel repository name or id), ingest the observation as evidence and
    record an evidence-backed maturity step for the goal."""
    from case_engine.goals import sync_maturity_from_code
    return await sync_maturity_from_code(goal_id, repo=repo)


@_safe
async def ice_list_goals(
    case_id: Optional[str] = None,
    kind: Optional[str] = None,
    include_superseded: bool = False,
    repo: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """List goals, invariants, and milestones for an investigation case (auto-resolves case_id)."""
    from case_engine.case import resolve_case_id
    from case_engine.goals import list_goals as _lg

    cid = await resolve_case_id(case_id=case_id, repo=repo)
    return await _lg(case_id=cid, kind=kind, include_superseded=include_superseded)


@_safe
async def ice_reconcile_goals(case_id: str) -> Dict[str, Any]:
    """Audit project goals against evidence to discover completed, diverged, or blocked goals."""
    from case_engine.goals import reconcile_goals as _rg
    return await _rg(case_id)


@_safe
async def ice_intent_profile(case_id: str) -> Dict[str, Any]:
    """Get the distribution of 13 intent kinds and clarity levels for a project."""
    from case_engine.goals import intent_profile as _ip
    return await _ip(case_id)


@_safe
async def ice_verify_code_maturity(
    statement: str,
    goal_id: Optional[str] = None,
    kind: str = "goal",
) -> Dict[str, Any]:
    """Verify whether code implementing a goal exists and assess its maturity stage.

    Maturity stages: scaffolded -> candidate -> connected -> tested.
    """
    from case_engine.repointel_client import RepoIntelClient
    client = RepoIntelClient()
    gid = goal_id or f"goal_{abs(hash(statement)) % 100000}"
    import asyncio

    assessment = await asyncio.to_thread(
        client.check_goal_code_maturity,
        goal_id=gid,
        statement=statement,
        target_kind=kind,
    )
    return assessment.__dict__


# ======================================================================
# 3. EVIDENCE & CLAIMS
# ======================================================================

# The sources_source_type_check constraint (migration 024). EXTERNAL_LLM is
# left out on purpose: it belongs to ingest_external_analysis(), which also
# records which LLM produced it (that drives the evidence weight).
_SOURCE_TYPES = frozenset({"DOCUMENT", "TOOL", "HUMAN", "URL", "DATABASE", "LOG_FILE", "CODE_REPO"})
# Values agents actually send. An agent's own note is recorded the way
# record_agent_note() records it (HUMAN, with the original label kept in
# metadata), never as TOOL, whose quality cap (1.0) is for measured output.
_SOURCE_ALIASES = {
    "AGENT": "HUMAN", "AGENT_NOTE": "HUMAN", "CLAUDE": "HUMAN", "ASSISTANT": "HUMAN",
    "AI": "HUMAN", "MCP": "HUMAN", "USER": "HUMAN", "NOTE": "HUMAN", "MANUAL": "HUMAN",
    "LOG": "LOG_FILE", "LOGS": "LOG_FILE", "LOGFILE": "LOG_FILE",
    "CODE": "CODE_REPO", "REPO": "CODE_REPO", "REPOSITORY": "CODE_REPO", "GIT": "CODE_REPO",
    "REPOINTEL": "TOOL", "TOOL_RESULT": "TOOL", "COMMAND": "TOOL", "TEST": "TOOL",
    "FILE": "DOCUMENT", "DOC": "DOCUMENT", "DOCS": "DOCUMENT", "MARKDOWN": "DOCUMENT", "PAPER": "DOCUMENT",
    "WEB": "URL", "LINK": "URL", "WEBPAGE": "URL",
    "DB": "DATABASE", "SQL": "DATABASE",
}


def _normalize_source_type(value: Optional[str]) -> tuple[Optional[str], Optional[str]]:
    """-> (allowed source_type or None, the caller's original label if it was mapped)."""
    raw = (value or "HUMAN").strip()
    key = raw.upper().replace("-", "_").replace(" ", "_")
    if key in _SOURCE_TYPES:
        return key, None
    mapped = _SOURCE_ALIASES.get(key)
    return (mapped, raw) if mapped else (None, None)


@_safe
async def ingest_evidence(
    case_id: Optional[str] = None,
    content: str = "",
    evidence_type: Optional[str] = None,
    source_type: str = "HUMAN",
    metadata: Optional[Dict[str, Any]] = None,
    auto_extract: bool = False,
    repo: Optional[str] = None,
) -> Dict[str, Any]:
    """Ingest evidence with source/content coalescing, auto-resolved case_id, and auto-claim extraction.
    source_type: DOCUMENT, TOOL, HUMAN, URL, DATABASE, LOG_FILE or CODE_REPO (case-insensitive;
    common aliases such as 'agent', 'log', 'code', 'web' are mapped)."""
    from case_engine.case import resolve_case_id
    from case_engine.evidence import ingest_evidence as _ingest, _get_or_create_source

    st, declared = _normalize_source_type(source_type)
    if st is None:
        return {"error": f"unknown source_type {source_type!r}",
                "allowed": sorted(_SOURCE_TYPES)}
    if declared:
        metadata = {**(metadata or {}), "declared_source_type": declared}
    cid = await resolve_case_id(case_id=case_id, repo=repo)
    src = await _get_or_create_source(cid, st, None, metadata=metadata)
    ev = await _ingest(
        case_id=cid,
        content=content,
        source_id=src.source_id,
        evidence_type=evidence_type,
        metadata=metadata,
        coalesce=True,
    )
    claims_extracted = 0
    coalesced = int((ev.metadata or {}).get("seen_count") or 1) > 1
    if auto_extract and not coalesced:
        try:
            from case_engine.claim import extract_claims as _extract
            extracted = await _extract(ev.evidence_id)
            claims_extracted = len(extracted or [])
        except Exception:
            pass
    return {
        "case_id": cid,
        "evidence_id": ev.evidence_id,
        "evidence_type": ev.evidence_type,
        "quality_score": ev.quality_score,
        "coalesced": coalesced,
        "seen_count": int((ev.metadata or {}).get("seen_count") or 1),
        "claims_extracted": claims_extracted,
    }


@_safe
async def ingest_repointel_finding(case_id: str, finding: Dict[str, Any]) -> Dict[str, Any]:
    """Ingest a RepoIntel SAST finding or bug report as TOOL_RESULT evidence into a case."""
    content = (
        f"[{finding.get('severity', 'info').upper()}] {finding.get('rule_id', 'finding')} "
        f"in {finding.get('file_path', '?')}:{finding.get('line_start', 0)}\n"
        f"{finding.get('message', '')}"
    )
    return await ingest_evidence(
        case_id=case_id,
        content=content,
        evidence_type="TOOL_RESULT",
        source_type="TOOL",
        metadata={"tool": "repointel", "finding": finding},
    )


@_safe
async def extract_claims(evidence_id: str) -> Dict[str, Any]:
    """Extract structured, verifiable claims from an ingested evidence item."""
    from case_engine.claim import extract_claims as _extract
    claims = await _extract(evidence_id)
    return {
        "count": len(claims),
        "claims": [
            {
                "claim_id": c.claim_id,
                "statement": c.statement[:250],
                "claim_type": c.claim_type,
                "confidence": c.confidence,
            }
            for c in claims
        ],
    }


@_safe
async def assess_credibility(evidence_id: str) -> Dict[str, Any]:
    """Compute five-axis credibility assessment for evidence (kind, reliability, observation, independence, relevance)."""
    from case_engine.evidence import assess_evidence_credibility
    return await assess_evidence_credibility(evidence_id)


# ======================================================================
# 4. HYPOTHESES & INDUCTION (Explanatory Generation)
# ======================================================================

@_safe
async def create_hypothesis(
    case_id: str,
    statement: str,
    initial_confidence: float = 0.5,
    origin: str = "user",
) -> Dict[str, Any]:
    """Create a candidate hypothesis for an investigation."""
    from case_engine.hypothesis import create_hypothesis as _create
    h = await _create(case_id, statement, initial_confidence, origin=origin)
    return {"hypothesis_id": h.hypothesis_id, "initial_confidence": h.initial_confidence}


@_safe
async def list_hypotheses(case_id: str, status: Optional[str] = None) -> List[Dict[str, Any]]:
    """List all hypotheses for a case with current confidence scores."""
    from case_engine.hypothesis import list_hypotheses_for_case, get_current_version
    hyps = await list_hypotheses_for_case(case_id, status=status)
    out = []
    for h in hyps:
        try:
            v = await get_current_version(h.hypothesis_id)
            out.append({
                "hypothesis_id": h.hypothesis_id,
                "statement": h.statement,
                "status": h.status,
                "confidence": v.confidence if v else h.initial_confidence,
                "version": v.version_number if v else 1,
            })
        except Exception:
            out.append({
                "hypothesis_id": h.hypothesis_id,
                "statement": h.statement,
                "status": h.status,
                "confidence": h.initial_confidence,
            })
    return out


@_safe
async def induce_hypotheses(case_id: str, max_candidates: int = 6) -> Dict[str, Any]:
    """Generate competing explanatory hypotheses inductively from active case evidence.

    This generates novel explanations instead of merely retrieving existing text.
    """
    from case_engine.induction import induce_hypotheses as _induce
    return await _induce(case_id, max_candidates=max_candidates)


# ======================================================================
# 5. INVESTIGATION CYCLE
# ======================================================================

@_safe
async def run_investigation_cycle(
    case_id: str,
    enable_next_best_action: bool = True,
    enable_falsification: bool = False,
    enable_auto_execute: bool = False,
    enable_induction: bool = False,
    enable_workspace: bool = False,
) -> Dict[str, Any]:
    """Execute a full investigation reasoning cycle:

    Recomputes hypotheses, detects contradictions, checks gaps, updates decision ladder,
    and recommends the next best action.
    """
    from case_engine.cycle import run_investigation_cycle as _cycle
    return await _cycle(
        case_id=case_id,
        enable_next_best_action=enable_next_best_action,
        enable_falsification=enable_falsification,
        enable_auto_execute=enable_auto_execute,
        enable_induction=enable_induction,
        enable_workspace=enable_workspace,
    )


# ======================================================================
# 6. RESEARCH & SERENDIPITY
# ======================================================================

@_safe
async def ice_research_brief(case_id: str, max_gaps: int = 6) -> Dict[str, Any]:
    """Generate a STORM-lite multi-perspective research brief identifying information gaps."""
    from case_engine.research import research_brief as _rb
    return await _rb(case_id, max_gaps=max_gaps)


def _serendipity_engine(items, seed=None):
    """Engine over a case's goals/gaps with a persistent store, so bandit
    feedback (ice_suggest_feedback) survives across calls and processes.
    Store: ICE_SERENDIPITY_STORE or <ice>/data/serendipity_store.sqlite."""
    _ICE_DIR = Path(__file__).resolve().parents[2]
    _SE_DIR = _ICE_DIR / "serendipity-engine"
    if str(_SE_DIR) not in sys.path:
        sys.path.insert(0, str(_SE_DIR))
    from serendipity import SerendipityConfig, SerendipityEngine

    store = os.getenv("ICE_SERENDIPITY_STORE") or str(_ICE_DIR / "data" / "serendipity_store.sqlite")
    Path(store).parent.mkdir(parents=True, exist_ok=True)
    cfg = SerendipityConfig(
        diversity_method=os.getenv("ICE_SERENDIPITY_DIVERSITY", "dpp"),
        policy=os.getenv("ICE_SERENDIPITY_POLICY", "thompson"),
        store_path=store,
        seed=seed,
    )
    return SerendipityEngine(config=cfg, items=items)


@_safe
async def ice_suggest_next(case_id: str, n: int = 5, context: str = "") -> Dict[str, Any]:
    """Serendipity Engine over the case's active goals and open information gaps:
    a 4-slot router (exploit / adjacent / uncertainty / entropy), Thompson-sampling
    exploration and DPP set diversity. Each suggestion carries a token; report the
    developer's reaction with ice_suggest_feedback so the bandit learns."""
    _ICE_DIR = Path(__file__).resolve().parents[2]
    _SE_DIR = _ICE_DIR / "serendipity-engine"
    if str(_SE_DIR) not in sys.path:
        sys.path.insert(0, str(_SE_DIR))
    from ice_adapter.adapter import IceSerendipityAdapter, question_tags
    from case_engine.goals import list_goals
    from case_engine.information_gap import list_gaps_for_case

    goals = await list_goals(case_id, include_superseded=False)
    gaps = await list_gaps_for_case(case_id)
    items = IceSerendipityAdapter.goals_to_items(goals)
    gap_items = IceSerendipityAdapter.research_questions_to_items([
        {"gap_id": g.gap_id, "question": g.needed_evidence, "perspective": "gap"} for g in gaps
    ])
    for it, g in zip(gap_items, gaps):
        it.quality = max(0.2, min(1.0, float(g.priority)))
    items.extend(gap_items)
    if not items:
        return {"case_id": case_id, "diverse_suggestions": [],
                "note": "Case has no active goals or open gaps yet."}

    engine = _serendipity_engine(items)
    try:
        out = engine.suggest(case_id, n=max(1, min(int(n), 20)),
                             context_tags=question_tags(context) if context else ())
        suggestions = [{
            "token": s.token, "id": s.item.id, "title": s.item.title,
            "category": s.item.category, "slot": s.slot, "reason": s.reason,
            "quality": s.item.quality,
            "scores": {k: (None if v in (float("inf"), float("-inf")) else round(v, 4))
                       for k, v in s.scores.items()},
        } for s in out]
    finally:
        engine.close()
    return {
        "case_id": case_id,
        "diverse_suggestions": suggestions,
        "pool": {"goals": len(goals), "gaps": len(gaps)},
        "method": {"diversity": engine.cfg.diversity_method, "exploration": engine.cfg.policy},
    }


@_safe
async def ice_web_research(case_id: str = "", query: str = "", max_results: int = 3,
                           include_github: bool = False) -> Dict[str, Any]:
    """Keyless web research (DuckDuckGo + page text extraction, optional GitHub
    repository search). With a case_id the results are ingested as evidence;
    without one they are only returned."""
    from case_engine.web_research import ingest_research, research

    if case_id:
        return await ingest_research(case_id, query, max_results=max_results,
                                     include_github=include_github)
    return await research(query, max_results=max_results, include_github=include_github)


@_safe
async def ice_discover(problem: str, case_id: str = "", n_fields: int = 5, repo: str = "") -> Dict[str, Any]:
    """Cross-domain mechanism discovery: restate the problem domain-neutrally,
    pick diverse fields (OpenAlex census + LLM, Thompson x DPP, pushed away from
    the problem's home field), extract mechanism cards that cite real papers,
    attach GitHub implementations and RepoIntel matches. With a case_id the
    cards become case evidence; all are catalogued in mechanism_lab."""
    from case_engine.discovery import discover

    return await discover(problem, case_id=case_id or None, n_fields=n_fields, repo=repo or None)


@_safe
async def ice_discovery_decision(mechanism_id: str, decision: str, note: str = "") -> Dict[str, Any]:
    """Record reuse | adapt | reject | defer | revisit for a discovered
    mechanism; reuse/adapt/reject train which fields get explored next."""
    from case_engine.discovery import decide_mechanism

    return await decide_mechanism(mechanism_id, decision, note)


@_safe
async def ice_suggest_feedback(token: str, signal: str = "engaged") -> Dict[str, Any]:
    """Record the developer's reaction to an ice_suggest_next suggestion
    (signal: engaged | ignored | negative). Updates the Beta posterior for that
    item and slot, which shifts future exploration."""
    engine = _serendipity_engine([])
    try:
        return engine.record(token, signal)
    finally:
        engine.close()


# ======================================================================
# 7. ADVANCED RETRIEVAL (Evidence Store)
# ======================================================================

@_safe
async def search_evidence(
    query: str,
    case_id: Optional[str] = None,
    cross_case: bool = False,
    limit: int = 10,
) -> List[Dict[str, Any]]:
    """Hybrid search over ICE evidence (dense vector + lexical BM25 + RRF fusion)."""
    from case_engine.retrieval import search_evidence as _search
    hits = await _search(query, case_id=case_id, cross_case=cross_case, limit=limit)
    return [h.to_dict() for h in hits]


@_safe
async def contrastive_search(query: str, case_id: str, limit: int = 8) -> List[Dict[str, Any]]:
    """Deliberately search for counter-evidence that CHALLENGES a statement or hypothesis."""
    from case_engine.retrieval import contrastive_search as _cs
    hits = await _cs(query, case_id=case_id, limit=limit)
    return [h.to_dict() for h in hits]


@_safe
async def associative_search(
    anchor_item_id: str,
    anchor_type: str = "evidence",
    hops: int = 2,
    limit: int = 10,
) -> List[Dict[str, Any]]:
    """Traverse evidence graph edges from an anchor concept across multi-hop associations."""
    from case_engine.retrieval import associative_search as _as
    hits = await _as(anchor_item_id, anchor_type, hops, limit)
    return [h.to_dict() for h in hits]


@_safe
async def cross_case_connections(case_id: str, limit: int = 5) -> List[Dict[str, Any]]:
    """Find analogous evidence and patterns across other investigation cases."""
    from case_engine.retrieval import find_cross_case_connections
    return await find_cross_case_connections(case_id, limit=limit)


# ======================================================================
# 8. CAUSAL & TEMPORAL ANALYSIS
# ======================================================================

@_safe
async def build_timeline(case_id: str) -> List[Dict[str, Any]]:
    """Reconstruct an ordered temporal timeline of all events and state observations in a case."""
    from case_engine.timeline import build_case_timeline
    entries = await build_case_timeline(case_id)
    return [e.to_dict() for e in entries]


@_safe
async def explain_state_change(case_id: str) -> Dict[str, Any]:
    """Locate healthy->failing state transitions and isolate candidate causes in that window."""
    from case_engine.timeline import explain_state_change as _explain
    return await _explain(case_id)


@_safe
async def build_ach_matrix(case_id: str) -> Dict[str, Any]:
    """Build Analysis of Competing Hypotheses (ACH) matrix:

    Evaluates every claim against ALL hypotheses to reveal least-contradicted
    explanations and highly discriminating evidence.
    """
    from case_engine.causal import build_ach_matrix as _ach
    return await _ach(case_id)


@_safe
async def propose_causal_edge(
    case_id: str,
    cause_label: str,
    effect_label: str,
    relation: str = "CONTRIBUTES_TO",
    cause_node_type: str = "claim",
    cause_node_id: Optional[str] = None,
    effect_node_type: str = "hypothesis",
    effect_node_id: Optional[str] = None,
    confidence: float = 0.5,
    assumptions: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Propose a causal edge between observations, claims, or hypotheses."""
    from case_engine.causal import propose_causal_edge as _propose
    c_id = cause_node_id or f"node_{abs(hash(cause_label)) % 100000}"
    e_id = effect_node_id or f"node_{abs(hash(effect_label)) % 100000}"
    return await _propose(
        case_id=case_id,
        cause_node_type=cause_node_type,
        cause_node_id=c_id,
        cause_label=cause_label,
        effect_node_type=effect_node_type,
        effect_node_id=e_id,
        effect_label=effect_label,
        relation=relation,
        confidence=confidence,
        assumptions=assumptions,
    )


@_safe
async def predict_intervention(case_id: str, node_id: str) -> Dict[str, Any]:
    """Predict downstream changes if a specific causal node is intervened upon."""
    from case_engine.causal import predict_intervention as _predict
    return await _predict(case_id, node_id)


# ======================================================================
# 9. WORKSPACE & ADAPTIVE PLAN
# ======================================================================

@_safe
async def run_workspace_cycle(case_id: str, budget: int = 7) -> Dict[str, Any]:
    """Run cognitive attention competition across immediate, maintenance, development, and exploration."""
    from case_engine.workspace import run_workspace_cycle as _ws
    return await _ws(case_id, budget=budget)


@_safe
async def get_suggestions(case_id: str) -> List[Dict[str, Any]]:
    """Gather endogenous 'system noticed' alerts: aged threads, uncited evidence, stuck hypotheses."""
    from case_engine.endogenous import collect_case_endogenous_candidates
    return await collect_case_endogenous_candidates(case_id)


@_safe
async def create_plan_item(
    case_id: str,
    description: str,
    objective_ref: Optional[str] = None,
    depends_on: Optional[List[str]] = None,
    supersedes_item: Optional[str] = None,
) -> Dict[str, Any]:
    """Add a structured plan item or replacement item to adaptive plan management."""
    from case_engine.plan import create_plan_item as _create
    return await _create(
        case_id=case_id,
        description=description,
        objective_ref=objective_ref,
        depends_on=depends_on,
        supersedes_item=supersedes_item,
    )


@_safe
async def reconcile_plan(case_id: str) -> Dict[str, Any]:
    """Compare plan items against code/evidence to detect completed, diverged, or delayed tasks."""
    from case_engine.plan import reconcile_plan as _reconcile
    return await _reconcile(case_id)


# ======================================================================
# 10. FORENSIC DIAGNOSTICS & STATE QUERIES
# ======================================================================

@_safe
async def localize_first_failure(case_id: str) -> Dict[str, Any]:
    """AgentRx failure localization: find the FIRST invariant violation in the event log."""
    from case_engine.trajectory import localize_first_failure as _loc
    return await _loc(case_id)


@_safe
async def memory_diagnostics(case_id: str, expected_facts: List[str]) -> Dict[str, Any]:
    """EvalMem diagnostic: classify memory failure per fact into encoding, retrieval, or reasoning."""
    from case_engine.diagnostics import memory_diagnostic_report
    return await memory_diagnostic_report(case_id, expected_facts)


@_safe
async def get_case_metrics(case_id: str) -> Dict[str, Any]:
    """Get runtime metrics: evidence trace coverage, investigation efficiency, and decision factors."""
    from case_engine.metrics import get_case_metrics as _gcm
    return await _gcm(case_id)


@_safe
async def validate_case(case_id: str) -> Dict[str, Any]:
    """Verify case coherence: check dangling references, orphan claims, and timeline gaps."""
    from case_engine.consistency import validate_case as _vc
    violations = await _vc(case_id)
    return {"coherent": len(violations) == 0, "violations": violations}


@_safe
async def list_contradictions(case_id: str) -> List[Dict[str, Any]]:
    """List unresolved claim/evidence contradictions for a case."""
    from case_engine.contradiction import get_active_contradictions
    contras = await get_active_contradictions(case_id)
    return [
        {
            "contradiction_id": c.contradiction_id,
            "claim_a": c.claim_a,
            "claim_b": c.claim_b,
            "severity": c.severity,
            "status": c.status,
        }
        for c in contras
    ]


@_safe
async def list_gaps(case_id: str, resolved: bool = False) -> List[Dict[str, Any]]:
    """List open information gaps where critical evidence is still missing."""
    from case_engine.information_gap import list_gaps_for_case
    gaps = await list_gaps_for_case(case_id, resolved=resolved)
    return [
        {
            "gap_id": g.gap_id,
            "needed_evidence": g.needed_evidence,
            "priority": g.priority,
            "why_needed": g.why_needed,
        }
        for g in gaps
    ]


@_safe
async def list_actions(case_id: str) -> List[Dict[str, Any]]:
    """List pending investigation actions prioritized by information gain."""
    from case_engine.action import get_pending_actions
    actions = await get_pending_actions(case_id)
    return [
        {
            "action_id": a.action_id,
            "action_type": a.action_type,
            "target": a.target,
            "status": a.status,
            "priority_estimate": a.expected_information_gain * a.decision_impact,
        }
        for a in actions
    ]


@_safe
async def decide(case_id: str) -> Dict[str, Any]:
    """Evaluate decision ladder: returns ACT, INVESTIGATE, or ABSTAIN with full rationale."""
    from case_engine.decision import decide as _decide
    d = await _decide(case_id)
    return {
        "decision_id": d.decision_id,
        "decision_type": d.decision_type,
        "confidence": d.confidence,
        "rationale": d.rationale,
        "top_factors": d.top_factors,
    }


# ======================================================================
# 11. REPOINTEL DIRECT (Offline / Direct SQLite AST Grounding)
# ======================================================================

@_safe
async def repointel_search_code(query: str, limit: int = 10) -> Dict[str, Any]:
    """Search codebase files and symbols using RepoIntel's lexical/AST index."""
    from case_engine.repointel_client import RepoIntelClient
    client = RepoIntelClient()
    hits = client.search_code(query, limit=limit)
    return {"query": query, "hits": hits, "count": len(hits)}


@_safe
async def repointel_get_callers(symbol: str) -> Dict[str, Any]:
    """Look up call graph callers and downstream dependencies of a function or class."""
    from case_engine.repointel_client import RepoIntelClient
    client = RepoIntelClient()
    callers = client.get_callers(symbol)
    return {"symbol": symbol, "callers": callers, "caller_count": len(callers)}


@_safe
async def repointel_get_callees(symbol: str, limit: int = 20) -> Dict[str, Any]:
    """Look up functions or classes called downstream by a symbol."""
    from case_engine.repointel_client import RepoIntelClient
    client = RepoIntelClient()
    callees = client.get_callees(symbol, limit=limit)
    return {"symbol": symbol, "callees": callees, "callee_count": len(callees)}


@_safe
async def repointel_get_impact(symbol: str, max_depth: int = 5, limit: int = 20) -> Dict[str, Any]:
    """Calculate recursive blast radius and upstream caller tree using SQLite Recursive CTE."""
    from case_engine.repointel_client import RepoIntelClient
    client = RepoIntelClient()
    impact = client.get_impact_radius(symbol, max_depth=max_depth, limit=limit)
    return {"symbol": symbol, "impacted_callers": impact, "impact_count": len(impact)}


@_safe
async def repointel_list_gaps(repo_id: Optional[str] = None, gap_type: str = "all", limit: int = 50) -> Dict[str, Any]:
    """List codebase gaps: test_gap, doc_gap, incomplete_feature, and error_handling_gap."""
    from case_engine.repointel_client import RepoIntelClient
    client = RepoIntelClient()
    return client.list_gaps(repo_id=repo_id, gap_type=gap_type, limit=limit)


@_safe
async def repointel_get_health_score(repo_id: Optional[str] = None) -> Dict[str, Any]:
    """Calculate aggregate codebase health score (0-100) and letter grade (A-D)."""
    from case_engine.repointel_client import RepoIntelClient
    client = RepoIntelClient()
    return client.get_health_score(repo_id=repo_id)


@_safe
async def repointel_get_architecture(repo_id: Optional[str] = None) -> Dict[str, Any]:
    """Get high-level repository architecture: core modules, component counts, and hubs."""
    from case_engine.repointel_client import RepoIntelClient
    client = RepoIntelClient()
    arch = client.get_architecture(repo_id=repo_id)
    return {"architecture": arch}


@_safe
async def repointel_get_findings(
    repo_id: Optional[str] = None,
    severity: Optional[str] = None,
) -> Dict[str, Any]:
    """Get static code analysis findings, smells, and potential bug vectors."""
    from case_engine.repointel_client import RepoIntelClient
    client = RepoIntelClient()
    findings = client.get_findings(repo_id=repo_id, severity=severity)
    return {"findings": findings, "count": len(findings)}


@_safe
async def repointel_search_symbols(
    pattern: str,
    repo_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Search AST symbols (functions, classes, methods) matching a name pattern."""
    from case_engine.repointel_client import RepoIntelClient
    client = RepoIntelClient()
    symbols = client.search_symbols(pattern=pattern, repo_id=repo_id)
    return {"symbols": symbols, "count": len(symbols)}


@_safe
async def repointel_get_quality_predictions(
    file_path: Optional[str] = None,
    prediction_type: Optional[str] = None,
    min_probability: float = 0.0,
    limit: int = 25,
) -> Dict[str, Any]:
    """Get ML defect, technical debt, and smell predictions for codebase files."""
    from case_engine.repointel_client import RepoIntelClient
    client = RepoIntelClient()
    predictions = client.get_quality_predictions(
        file_path=file_path,
        prediction_type=prediction_type,
        min_probability=min_probability,
        limit=limit,
    )
    return {"predictions": predictions, "count": len(predictions)}


@_safe
async def repointel_get_git_commits(
    file_path: Optional[str] = None,
    author: Optional[str] = None,
    limit: int = 20,
) -> Dict[str, Any]:
    """Get recent Git commits, authors, commit messages, and diff sizes."""
    from case_engine.repointel_client import RepoIntelClient
    client = RepoIntelClient()
    commits = client.get_git_commits(file_path=file_path, author=author, limit=limit)
    return {"commits": commits, "count": len(commits)}


@_safe
async def repointel_get_git_hotspots(limit: int = 10) -> Dict[str, Any]:
    """Get the most frequently changed codebase files (churn hotspots) across commit history."""
    from case_engine.repointel_client import RepoIntelClient
    client = RepoIntelClient()
    hotspots = client.get_git_hotspots(limit=limit)
    return {"hotspots": hotspots, "count": len(hotspots)}


@_safe
async def repointel_get_issues(
    state: Optional[str] = None,
    label: Optional[str] = None,
    limit: int = 20,
) -> Dict[str, Any]:
    """Get GitHub issues associated with the repository."""
    from case_engine.repointel_client import RepoIntelClient
    client = RepoIntelClient()
    issues = client.get_issues(state=state, label=label, limit=limit)
    return {"issues": issues, "count": len(issues)}


@_safe
async def repointel_get_pull_requests(
    state: Optional[str] = None,
    limit: int = 20,
) -> Dict[str, Any]:
    """Get GitHub pull requests associated with the repository."""
    from case_engine.repointel_client import RepoIntelClient
    client = RepoIntelClient()
    prs = client.get_pull_requests(state=state, limit=limit)
    return {"pull_requests": prs, "count": len(prs)}


# ======================================================================
# 12. BRIDGING TOOLS (Inter-Agent Delegation)
# ======================================================================

@_safe
async def invoke_repointel_tool(tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    """Invoke any RepoIntel tool dynamically by name over HTTP or direct DB fallback."""
    from app.mcp.repointel_bridge import call_repointel
    return await call_repointel(tool_name, arguments)


@_safe
async def analyze_code_with_repointel(
    case_id: str,
    repo_id: str,
    symbol_or_query: str,
    analysis_type: str = "impact",
) -> Dict[str, Any]:
    """Ask RepoIntel to analyze code and auto-ingest the resulting findings into ICE evidence."""
    from app.mcp.repointel_bridge import analyze_code_with_repointel as _ac
    return await _ac(case_id, repo_id, symbol_or_query, analysis_type=analysis_type)


# ======================================================================
# 13. CONTINUOUS COMPANION & REPOINTEL PRECISION
# ======================================================================

@_safe
async def ice_advise_next_step(
    statement: str,
    clarity_level: int = 2,
    case_id: str = "case_default",
) -> Dict[str, Any]:
    """Advise actionable next steps for in-progress or emerging project goals without false alarms."""
    from companion import DevelopmentCompanion
    companion = DevelopmentCompanion(case_id=case_id)
    return companion.advise_next_step(goal_statement=statement, clarity_level=clarity_level)


@_safe
async def ice_suggest_perspectives(topic: str = "Software Architecture") -> Dict[str, Any]:
    """STORM-lite multi-perspective inquiry questions to guide exploratory research and learning."""
    from companion import DevelopmentCompanion
    companion = DevelopmentCompanion()
    perspectives = companion.suggest_research_perspectives(topic=topic)
    return {"topic": topic, "perspectives": perspectives}


@_safe
async def repointel_explain_finding(finding_id: str) -> Dict[str, Any]:
    """Retrieve detailed explanation, rule details, severity, and remediation advice for a finding."""
    from case_engine.repointel_client import RepoIntelClient
    client = RepoIntelClient()
    return client.explain_finding(finding_id=finding_id)


@_safe
async def repointel_get_file_snippet(
    file_path: str,
    start_line: int = 1,
    end_line: int = 100,
) -> Dict[str, Any]:
    """Read a specific sanitized excerpt of code from a file indexed by RepoIntel."""
    from case_engine.repointel_client import RepoIntelClient
    client = RepoIntelClient()
    return client.get_file_snippet(file_path=file_path, start_line=start_line, end_line=end_line)


# ======================================================================
# 14. CODE UNDERSTANDING, DIAGRAMS & SOCRATIC GUIDANCE TOOLS
# ======================================================================

@_safe
async def ice_guide_probe(statement: str, thinking_trace: str = "") -> Dict[str, Any]:
    """Bracket developer understanding edge and diagnose cognitive mode (sound reasoning, misconceptions, blind copy-paste)."""
    from case_engine.code_understanding import CodeUnderstandingEngine
    engine = CodeUnderstandingEngine()
    result = engine.probe_developer_understanding(statement, thinking_trace)
    return result.model_dump()


@_safe
async def ice_guide_plan(goal_statement: str, learner_level: str = "intermediate") -> Dict[str, Any]:
    """Generate Minimal Dependency Tree DAG (Mermaid) from foundational invariants to the goal."""
    from case_engine.code_understanding import CodeUnderstandingEngine
    engine = CodeUnderstandingEngine()
    plan = engine.plan_codebase_learning(goal_statement, learner_level)
    return plan.model_dump()


@_safe
async def ice_guide_step(plan_id: str, node_id: str) -> Dict[str, Any]:
    """Get atomic Socratic reasoning step: Predict (before) -> Motivated Explanation -> Graded Check."""
    from case_engine.code_understanding import CodeUnderstandingEngine
    engine = CodeUnderstandingEngine()
    step = engine.get_code_learning_step(plan_id, node_id)
    return step.model_dump()


@_safe
async def ice_guide_evaluate(
    question: Dict[str, Any],
    answer: str,
    thinking_trace: str = "",
) -> Dict[str, Any]:
    """Evaluate a Socratic check answer with surgical error localization."""
    from case_engine.code_understanding import CodeUnderstandingEngine
    engine = CodeUnderstandingEngine()
    return engine.evaluate_socratic_check(question, answer, thinking_trace)


@_safe
async def ice_guide_why_code(symbol_name: str, repo_path: str = "") -> Dict[str, Any]:
    """3Blue1Brown-style Motivated Architectural Walkthrough: Why does this code exist? What breaks if deleted?"""
    from case_engine.code_understanding import CodeUnderstandingEngine
    engine = CodeUnderstandingEngine()
    return engine.explain_why_this_code_exists(symbol_name, repo_path)


@_safe
async def ice_guide_diagram(topic_or_symbol: str, diagram_type: str = "component") -> Dict[str, Any]:
    """Generate interactive Mermaid diagrams: component architecture, sequence dataflow, state machine, or blast radius."""
    from case_engine.code_understanding import CodeUnderstandingEngine
    engine = CodeUnderstandingEngine()
    diag = engine.generate_architecture_diagram(topic_or_symbol, diagram_type)
    return diag.model_dump()


@_safe
async def ice_guide_ingest_notes(raw_notes: str, title: str = "Developer Scratchpad Notes") -> Dict[str, Any]:
    """Parse developer scratchpads or ADRs into structured invariants, decisions, and open questions."""
    from case_engine.code_understanding import CodeUnderstandingEngine
    engine = CodeUnderstandingEngine()
    record = engine.ingest_developer_notes(raw_notes, title)
    return record.model_dump()


@_safe
async def ice_guide_side_inquiry(code_snippet: str, question: str) -> Dict[str, Any]:
    """Answer a focused Socratic side question on a snippet without derailing the main case state."""
    from case_engine.code_understanding import CodeUnderstandingEngine
    engine = CodeUnderstandingEngine()
    return engine.side_code_inquiry(code_snippet, question)


@_safe
async def ice_guide_anti_copy_paste(proposed_code: str, target_file: str) -> Dict[str, Any]:
    """Socratic verification of AI-generated code to stop blind copy-pasting."""
    from case_engine.code_understanding import CodeUnderstandingEngine
    engine = CodeUnderstandingEngine()
    return engine.verify_code_before_paste(proposed_code, target_file)


@_safe
async def ice_guide_practice(node_id: str, mode: str = "discrimination") -> Dict[str, Any]:
    """Pose an active retrieval coding challenge (Recall, Discrimination, Composition) with pre-computed hint ladder."""
    from case_engine.code_understanding import CodeUnderstandingEngine
    engine = CodeUnderstandingEngine()
    problem = engine.generate_practice_challenge(node_id, mode)
    return problem.model_dump()


@_safe
async def ice_guide_hint(
    problem_id: str,
    requested_rung: Optional[int] = None,
    thinking_trace: str = "",
) -> Dict[str, Any]:
    """Get the next progressive hint from the 6-rung ladder (R0 Attention to R5 Solution)."""
    from case_engine.code_understanding import CodeUnderstandingEngine
    engine = CodeUnderstandingEngine()
    return engine.get_hint(problem_id, requested_rung, thinking_trace)


@_safe
async def ice_guide_extract_knowledge(
    case_id: str = "case_default",
    goal_statements: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Extract durable propositions and reasoning chains into the persistent knowledge graph."""
    from case_engine.code_understanding import CodeUnderstandingEngine
    engine = CodeUnderstandingEngine()
    return engine.extract_codebase_knowledge(case_id, goal_statements)


@_safe
async def ice_guide_import_learnharness(
    data_dir: Optional[str] = None,
    max_sessions: int = 5,
) -> Dict[str, Any]:
    """Import and synchronize existing LearnHarness sessions and knowledge graph from local disk."""
    from case_engine.code_understanding import CodeUnderstandingEngine
    engine = CodeUnderstandingEngine()
    return engine.read_external_learnharness(data_dir=data_dir, max_sessions=max_sessions)


@_safe
async def ice_get_autonomy_level() -> Dict[str, Any]:
    """Get the current system autonomy dial level (0=passive, 5=suggestive/auto-read-only, 10=autonomous)."""
    from case_engine.action import get_autonomy_level
    level = get_autonomy_level()
    descriptions = {
        0: "Level 0: Passive — all actions require explicit human approval.",
        3: "Level 3: Low Autonomy — read-only code and search queries are auto-approved.",
        5: "Level 5: Suggestive — read-only investigations auto-execute; mutations require approval.",
        10: "Level 10: Autonomous — full self-directed investigation and patch drafting.",
    }
    desc = descriptions.get(level, f"Level {level}: Custom autonomy threshold.")
    return {"autonomy_level": level, "description": desc}


@_safe
async def ice_set_autonomy_level(level: int) -> Dict[str, Any]:
    """Configure the system autonomy dial (0 to 10)."""
    from case_engine.action import set_autonomy_level
    new_level = set_autonomy_level(level)
    return await ice_get_autonomy_level()


# Backward-compatibility aliases
ice_tutor_probe = ice_guide_probe
ice_tutor_plan_map = ice_guide_plan
ice_tutor_teach_step = ice_guide_step
ice_tutor_evaluate_check = ice_guide_evaluate
ice_tutor_practice_problem = ice_guide_practice
ice_tutor_hint = ice_guide_hint
ice_tutor_explain_why = ice_guide_why_code
ice_tutor_extract_knowledge = ice_guide_extract_knowledge


@_safe
async def ask_ice(
    case_id: str,
    message: str,
    repo_id: Optional[str] = None,
    enable_falsification: bool = False,
) -> Dict[str, Any]:
    """Single-entry conversational orchestrator: ingest -> claims -> RepoIntel lookup -> cycle -> reply."""
    from case_engine.orchestrator import orchestrate_input

    return await orchestrate_input(
        case_id=case_id,
        message=message,
        repo_id=repo_id,
        enable_falsification=enable_falsification,
    )


@_safe
async def ice_consult_repointel(
    case_id: str,
    goal_id: Optional[str] = None,
    repo: Optional[str] = None,
) -> Dict[str, Any]:
    """Ask RepoIntel about a stuck goal or open gap, interpret what it means for ICE, and update next steps."""
    from case_engine.collaboration import consult_repointel_for_need

    return await consult_repointel_for_need(case_id=case_id, goal_id=goal_id, repo=repo)


@_safe
async def ice_case_briefing(case_id: str) -> Dict[str, Any]:
    """Get a 4-section digest (found / unsure / needs_you / open_questions) for humans and session-start agents."""
    from case_engine.collaboration import build_case_briefing

    return await build_case_briefing(case_id)


@_safe
async def ice_raise_question(
    case_id: Optional[str] = None,
    question: str = "",
    reason: str = "",
    recipient: str = "user",
    answerability: str = "user",
    expected_value: Optional[float] = None,
    urgency: str = "normal",
    scope: Optional[str] = None,
    assumption: Optional[str] = None,
    consequence: Optional[str] = None,
    evidence: Optional[List[Dict[str, Any]]] = None,
    repo: Optional[str] = None,
    created_by: Optional[str] = None,
) -> Dict[str, Any]:
    """Raise a question in the case's delivery queue (agents pass created_by='<their identity>').

    The question record keeps attribution end to end: scope, trigger,
    reason, evidence refs, the assumption it tests, what changes depending
    on the answer, whom to ask (user / agent / repointel / ice / external),
    whether a tool or memory can answer it, and its expected value.
    """
    from case_engine.case import resolve_case_id
    from case_engine.questions import create_question

    cid = await resolve_case_id(case_id=case_id, repo=repo)
    return await create_question(
        case_id=cid,
        question=question,
        reason=reason or None,
        scope=scope,
        trigger="agent session",
        evidence=evidence,
        assumption=assumption,
        consequence=consequence,
        recipient=recipient,
        answerability=answerability,
        expected_value=expected_value,
        urgency=urgency,
        created_by=created_by or _mcp_agent(),
    )


@_safe
async def ice_list_open_questions(
    case_id: Optional[str] = None,
    recipient: Optional[str] = None,
    limit: int = 10,
    repo: Optional[str] = None,
) -> Dict[str, Any]:
    """List the case's open questions, most valuable first, with routing hints (who should answer each)."""
    from case_engine.case import resolve_case_id
    from case_engine.questions import list_questions, next_questions_for_briefing

    cid = await resolve_case_id(case_id=case_id, repo=repo)
    qs = await list_questions(cid, recipient=recipient, limit=max(limit, 50))
    return {
        "case_id": cid,
        "open_questions": next_questions_for_briefing(qs, limit=limit),
        "total_open": len([q for q in qs if q.get("status") in ("proposed", "investigating", "awaiting_answer")]),
    }


@_safe
async def ice_answer_question(
    question_id: str,
    answer: str,
    answered_by: Optional[str] = None,
    evidence_id: Optional[str] = None,
    answer_evidence: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Answer a queued question with attribution (findings become externally attributed evidence refs)."""
    from case_engine.questions import answer_question

    return await answer_question(
        question_id,
        answer=answer,
        answered_by=answered_by or _mcp_agent(),
        answer_evidence=answer_evidence,
        evidence_id=evidence_id,
    )


@_safe
async def ice_resolve_question(
    question_id: str,
    resolution: str = "resolved",
    outcome: Optional[str] = None,
    outcome_note: str = "",
    decided_by: Optional[str] = None,
) -> Dict[str, Any]:
    """Close a question (resolved/deferred/dismissed); outcome (helped/neutral/hurt) feeds shared learning."""
    from case_engine.questions import resolve_question

    return await resolve_question(
        question_id,
        resolution=resolution,
        outcome=outcome,
        outcome_note=outcome_note,
        decided_by=decided_by or _mcp_agent(),
    )


@_safe
async def ice_proactive_inquiry(
    case_id: Optional[str] = None,
    max_questions: int = 5,
    repo: Optional[str] = None,
) -> Dict[str, Any]:
    """Interview the project's intent: queue the questions a competent engineer would ask.

    The pre-repo interviewer: driven by the intent profile (open slots),
    the case objective and the goal graph — no repository, re-index or
    autonomy level required. Deduplicates, remembers dismissed angles,
    scores expected value and routes each question to the right recipient.
    """
    from case_engine.case import resolve_case_id
    from case_engine.collaboration import proactive_inquiry_probe

    cid = await resolve_case_id(case_id=case_id, repo=repo)
    return await proactive_inquiry_probe(cid, max_questions=max_questions)


@_safe
async def ice_recall_knowledge(
    need: str = "",
    case_id: Optional[str] = None,
    kinds: Optional[str] = None,
    limit: int = 5,
    repo: Optional[str] = None,
) -> Dict[str, Any]:
    """The memory read path: what ICE already knows about this need (insights, lessons, patterns, interests) BEFORE asking an LLM or a human.

    Call this before consultations, synthesis or self-examination so
    past lessons and dead ends are added instead of re-derived. kinds
    is a comma-separated filter (insight, lesson, pattern, interest,
    paper_card, code_card).
    """
    from case_engine.case import resolve_case_id
    from case_engine.knowledge import recall_for_need

    cid = await resolve_case_id(case_id=case_id, repo=repo)
    kind_list = [k.strip() for k in (kinds or "").split(",") if k.strip()] or None
    cards = await recall_for_need(need, kinds=kind_list, case_id=cid, limit=limit)
    return {
        "need": need,
        "case_id": cid,
        "recalled": cards,
        "note": "cross-case by design: lessons from other cases are the point",
    }


@_safe
async def ice_list_requests(
    status: str = "open",
    kind: Optional[str] = None,
    case_id: Optional[str] = None,
    limit: int = 20,
) -> Dict[str, Any]:
    """List the ONE request queue: questions, approvals, help-wanted and needs-you, urgency-first."""
    from case_engine.request_queue import list_requests

    return {"requests": await list_requests(status=status, kind=kind, case_id=case_id, limit=limit)}


@_safe
async def ice_decide_request(
    request_id: str = "",
    decision: str = "approved",
    decided_by: Optional[str] = None,
    note: str = "",
) -> Dict[str, Any]:
    """Record a decision on an open request (approved/rejected/done/expired) with attribution. Approvals never auto-execute anything; downloads, clones, running code, Lab changes and needs-you items can only be approved by the user."""
    from case_engine.request_queue import decide_request

    return await decide_request(request_id, decision=decision, decided_by=decided_by or _mcp_agent(), note=note or None)


@_safe
async def ice_case_drives(
    case_id: Optional[str] = None,
    repo: Optional[str] = None,
) -> Dict[str, Any]:
    """The six Hari drives for a case (coherence, completion, maintenance, curiosity, care, rest) with their inputs."""
    from case_engine.case import resolve_case_id
    from case_engine.drives import compute_case_drives

    cid = await resolve_case_id(case_id=case_id, repo=repo)
    return await compute_case_drives(cid)


@_safe
async def ice_run_consolidation(
    case_id: Optional[str] = None,
    repo: Optional[str] = None,
) -> Dict[str, Any]:
    """Run the Hari ecology transformation chain: patterns from repeated claims, curiosity from contradictions, interests from recurring themes, investigation proposals, lessons from resolved work (idempotent)."""
    from case_engine.case import resolve_case_id
    from case_engine.consolidation_laws import run_consolidation

    cid = await resolve_case_id(case_id=case_id, repo=repo) if (case_id or repo) else None
    return await run_consolidation(case_id=cid)


@_safe
async def ice_cost_report(
    case_id: Optional[str] = None,
    repo: Optional[str] = None,
) -> Dict[str, Any]:
    """Measured per-case LLM spend (calls, tokens, latency, per-model) + the per-mechanism cost-utility join from the shared outcome ledger."""
    from case_engine.case import resolve_case_id
    from case_engine.cost import cost_report

    cid = await resolve_case_id(case_id=case_id, repo=repo)
    return await cost_report(cid)


@_safe
async def ice_record_agent_note(
    case_id: Optional[str] = None,
    kind: str = "decision",
    summary: str = "",
    rationale: str = "",
    related_files: Optional[List[str]] = None,
    author: str = "agent",
    repo: Optional[str] = None,
) -> Dict[str, Any]:
    """Record an agent decision, dead end, or help request into ICE (auto-resolves case_id if omitted)."""
    from case_engine.case import resolve_case_id
    from case_engine.collaboration import record_agent_note

    cid = await resolve_case_id(case_id=case_id, repo=repo, related_files=related_files)
    return await record_agent_note(
        case_id=cid,
        kind=kind,
        summary=summary,
        rationale=rationale,
        related_files=related_files,
        author=author,
    )


@_safe
async def ice_commonsense_probe(
    case_id: Optional[str] = None,
    repo: Optional[str] = None,
    max_questions: int = 2,
) -> Dict[str, Any]:
    """Surface practical 'what happens when...' workflow gaps from charter + RepoIntel code signals."""
    from case_engine.case import resolve_case_id
    from case_engine.collaboration import commonsense_workflow_probe

    cid = await resolve_case_id(case_id=case_id, repo=repo)
    return await commonsense_workflow_probe(case_id=cid, repo=repo, max_questions=max_questions)


@_safe
async def ice_self_examine(
    case_id: str,
    repo: Optional[str] = None,
    angle: Optional[str] = None,
) -> Dict[str, Any]:
    """Run one bounded self-examination check settled against external code/evidence referees."""
    from case_engine.self_exam import run_self_examination

    return await run_self_examination(case_id=case_id, repo=repo, angle=angle)


# ======================================================================
# MASTER TOOLS REGISTRY
# ======================================================================

TOOLS: Dict[str, Dict[str, Any]] = {
    # 1. Case Lifecycle & Conversational Front Door
    "ask_ice": {"fn": ask_ice, "desc": "Ask ICE in plain language (handles evidence, claims, hypotheses, code checks, next step)"},
    "create_case": {"fn": create_case, "desc": "Create a new investigation case (debug/research/explore)"},
    "get_case_summary": {"fn": get_case_summary, "desc": "Get full case summary: counts, leading hypothesis, next action"},
    "list_cases": {"fn": list_cases, "desc": "List cases with optional filters"},

    # 2. Goals & Project Model
    "ice_create_goal": {"fn": ice_create_goal, "desc": "Record a goal, subgoal, invariant, or constraint with clarity level 1-4"},
    "ice_set_goal_status": {"fn": ice_set_goal_status, "desc": "Set a goal's status (active/satisfied/abandoned/exploring), attributed to the calling agent"},
    "ice_critique_goal": {"fn": ice_critique_goal, "desc": "Critique a goal for risks/conflicts and propose safer/smarter alternatives"},
    "ice_list_goals": {"fn": ice_list_goals, "desc": "List goals, invariants, and milestones for a case"},
    "ice_revise_goal": {"fn": ice_revise_goal, "desc": "New version of a goal with changed statement/clarity/priority/tags (old one superseded)"},
    "ice_sync_goal_maturity": {"fn": ice_sync_goal_maturity, "desc": "Evidence-backed goal maturity from RepoIntel's code graph for a given repository"},
    "ice_reconcile_goals": {"fn": ice_reconcile_goals, "desc": "Reconcile goals against evidence to find completed or diverged goals"},
    "ice_intent_profile": {"fn": ice_intent_profile, "desc": "Get distribution of 13 intent kinds and clarity levels"},
    "ice_verify_code_maturity": {"fn": ice_verify_code_maturity, "desc": "Verify whether code implementing a goal exists on the maturity ladder"},

    # 3. Evidence
    "ingest_evidence": {"fn": ingest_evidence, "desc": "Ingest evidence (incident report, log, observation) into a case"},
    "ingest_repointel_finding": {"fn": ingest_repointel_finding, "desc": "Ingest a RepoIntel finding as TOOL_RESULT evidence"},
    "extract_claims": {"fn": extract_claims, "desc": "Extract structured claims from an evidence item"},
    "assess_credibility": {"fn": assess_credibility, "desc": "Five-axis evidence credibility assessment"},

    # 4. Hypotheses
    "create_hypothesis": {"fn": create_hypothesis, "desc": "Create a hypothesis with initial confidence"},
    "list_hypotheses": {"fn": list_hypotheses, "desc": "List hypotheses for a case with current confidence"},
    "induce_hypotheses": {"fn": induce_hypotheses, "desc": "Inductively generate competing explanations from evidence"},

    # 5. Investigation Cycle
    "run_investigation_cycle": {"fn": run_investigation_cycle, "desc": "Run full investigation cycle: recompute, contradict, decide, recommend"},

    # 6. Research & Serendipity
    "ice_research_brief": {"fn": ice_research_brief, "desc": "Generate STORM-lite multi-perspective research brief and gaps"},
    "ice_suggest_next": {"fn": ice_suggest_next, "desc": "Serendipity Engine over goals + open gaps: DPP set diversity, Thompson exploration, 4-slot router"},
    "ice_web_research": {"fn": ice_web_research, "desc": "Search the web / GitHub (no API key) and optionally ingest results into a case as evidence"},
    "ice_discover": {"fn": ice_discover, "desc": "Cross-domain mechanism discovery: neutral restatement, diverse fields, source-cited mechanism cards with GitHub implementations"},
    "ice_discovery_decision": {"fn": ice_discovery_decision, "desc": "Record reuse/adapt/reject for a discovered mechanism (trains field exploration)"},
    "ice_suggest_feedback": {"fn": ice_suggest_feedback, "desc": "Report engaged/ignored/negative for an ice_suggest_next token so the bandit learns"},

    # 7. Retrieval
    "search_evidence": {"fn": search_evidence, "desc": "Hybrid search over ICE evidence (vector + lexical + RRF)"},
    "contrastive_search": {"fn": contrastive_search, "desc": "Hunt for counter-evidence that CHALLENGES a statement"},
    "associative_search": {"fn": associative_search, "desc": "Traverse evidence graph edges from an anchor item"},
    "cross_case_connections": {"fn": cross_case_connections, "desc": "Find similar evidence and patterns across cases"},

    # 8. Causal & Temporal
    "build_timeline": {"fn": build_timeline, "desc": "Reconstruct ordered timeline from temporal signals"},
    "explain_state_change": {"fn": explain_state_change, "desc": "Locate events inside healthy->failing transition window"},
    "build_ach_matrix": {"fn": build_ach_matrix, "desc": "Analysis of Competing Hypotheses matrix evaluation"},
    "propose_causal_edge": {"fn": propose_causal_edge, "desc": "Propose a causal relationship between observations or claims"},
    "predict_intervention": {"fn": predict_intervention, "desc": "Predict downstream consequences of intervening on a node"},

    # 9. Workspace & Plan
    "run_workspace_cycle": {"fn": run_workspace_cycle, "desc": "Attention portfolio across 5 investigative categories"},
    "get_suggestions": {"fn": get_suggestions, "desc": "Endogenous 'system noticed' alerts and candidates"},
    "create_plan_item": {"fn": create_plan_item, "desc": "Add a plan item to adaptive plan manager"},
    "reconcile_plan": {"fn": reconcile_plan, "desc": "Compare plan items against code/implementation evidence"},

    # 10. Diagnostics & Decisions
    "localize_first_failure": {"fn": localize_first_failure, "desc": "AgentRx first invariant violation localization"},
    "memory_diagnostics": {"fn": memory_diagnostics, "desc": "EvalMem memory diagnostic: encoding, retrieval, reasoning"},
    "get_case_metrics": {"fn": get_case_metrics, "desc": "Case runtime metrics (ETC, IE, EU, decisions)"},
    "validate_case": {"fn": validate_case, "desc": "Verify case coherence and check dangling references"},
    "list_contradictions": {"fn": list_contradictions, "desc": "List unresolved contradictions in a case"},
    "list_gaps": {"fn": list_gaps, "desc": "List open information gaps"},
    "list_actions": {"fn": list_actions, "desc": "List pending investigation actions"},
    "decide": {"fn": decide, "desc": "Run decision ladder: ACT / INVESTIGATE / ABSTAIN"},

    # 11. RepoIntel Offline AST Grounding
    "repointel_search_code": {"fn": repointel_search_code, "desc": "Search codebase AST symbols and source text"},
    "repointel_get_callers": {"fn": repointel_get_callers, "desc": "Find function/class callers and downstream dependencies"},
    "repointel_get_callees": {"fn": repointel_get_callees, "desc": "Find functions/classes called downstream by a symbol"},
    "repointel_get_impact": {"fn": repointel_get_impact, "desc": "Calculate recursive blast radius and upstream caller tree using SQLite Recursive CTE"},
    "repointel_get_architecture": {"fn": repointel_get_architecture, "desc": "Get repository architecture and core components"},
    "repointel_get_findings": {"fn": repointel_get_findings, "desc": "Get static code analysis findings and smells"},
    "repointel_explain_finding": {"fn": repointel_explain_finding, "desc": "Explain a specific static analysis finding with rule detail and remediation"},
    "repointel_get_file_snippet": {"fn": repointel_get_file_snippet, "desc": "Read a specific line range from a file indexed in RepoIntel"},
    "repointel_search_symbols": {"fn": repointel_search_symbols, "desc": "Search AST symbols matching a pattern"},
    "repointel_list_gaps": {"fn": repointel_list_gaps, "desc": "List codebase gaps (test, doc, stub, error handling)"},
    "repointel_get_health_score": {"fn": repointel_get_health_score, "desc": "Calculate codebase health score (0-100) and grade (A-D)"},
    "repointel_get_quality_predictions": {"fn": repointel_get_quality_predictions, "desc": "Get ML defect and technical debt predictions"},
    "repointel_get_git_commits": {"fn": repointel_get_git_commits, "desc": "Get recent Git commits, authors, messages, and diffs"},
    "repointel_get_git_hotspots": {"fn": repointel_get_git_hotspots, "desc": "Get codebase churn hotspots (most frequently modified files)"},
    "repointel_get_issues": {"fn": repointel_get_issues, "desc": "Get repository GitHub issues and labels"},
    "repointel_get_pull_requests": {"fn": repointel_get_pull_requests, "desc": "Get repository pull requests and reviewers"},
    # Backwards compatibility aliases
    "ice_repointel_search_code": {"fn": repointel_search_code, "desc": "Alias: search codebase AST symbols and source text"},
    "ice_repointel_callers": {"fn": repointel_get_callers, "desc": "Alias: find function/class callers and downstream dependencies"},
    "ice_repointel_architecture": {"fn": repointel_get_architecture, "desc": "Alias: get repository architecture and core components"},

    # 12. Bridge & Development Guidance Tools
    "ice_advise_next_step": {"fn": ice_advise_next_step, "desc": "Advise actionable next steps for in-progress or emerging project goals without false alarms"},
    "ice_suggest_perspectives": {"fn": ice_suggest_perspectives, "desc": "STORM-lite multi-perspective inquiry questions to guide exploratory research and learning"},
    "invoke_repointel_tool": {"fn": invoke_repointel_tool, "desc": "Invoke any RepoIntel tool dynamically by name"},
    "analyze_code_with_repointel": {"fn": analyze_code_with_repointel, "desc": "Ask RepoIntel to analyze code and auto-ingest into ICE evidence"},
    "ice_consult_repointel": {"fn": ice_consult_repointel, "desc": "Consult RepoIntel for a stuck goal/gap, interpret what it means for ICE, and update next steps"},
    "ice_case_briefing": {"fn": ice_case_briefing, "desc": "Get shared 4-section digest (found / unsure / needs_you / open_questions) for humans and session-start agents"},
    "ice_raise_question": {"fn": ice_raise_question, "desc": "Raise a question in the case's delivery queue with full attribution (scope, reason, recipient, expected value)"},
    "ice_list_open_questions": {"fn": ice_list_open_questions, "desc": "List the case's open questions, most valuable first, with routing hints for who should answer"},
    "ice_answer_question": {"fn": ice_answer_question, "desc": "Answer a queued question with attribution and optional evidence references"},
    "ice_resolve_question": {"fn": ice_resolve_question, "desc": "Close a queued question (resolved/deferred/dismissed); the outcome feeds shared learning"},
    "ice_proactive_inquiry": {"fn": ice_proactive_inquiry, "desc": "Interview the project's intent (works before any repo exists): queues the questions worth asking, ranked and routed"},
    "ice_recall_knowledge": {"fn": ice_recall_knowledge, "desc": "Memory read path: what ICE already knows about a need (insights, lessons, patterns, interests) before any LLM or human is asked"},
    "ice_list_requests": {"fn": ice_list_requests, "desc": "List the ONE request queue (questions, approvals, help-wanted, needs-you), urgency-first"},
    "ice_decide_request": {"fn": ice_decide_request, "desc": "Decide an open request (approved/rejected/done/expired) with attribution; approvals never auto-execute"},
    "ice_case_drives": {"fn": ice_case_drives, "desc": "The six Hari drives for a case (coherence, completion, maintenance, curiosity, care, rest) with their inputs"},
    "ice_run_consolidation": {"fn": ice_run_consolidation, "desc": "Run the ecology transformation chain: patterns, curiosity, interests, investigation proposals, lessons (idempotent)"},
    "ice_cost_report": {"fn": ice_cost_report, "desc": "Measured per-case LLM spend + per-mechanism cost-utility join from the shared outcome ledger"},
    "ice_record_agent_note": {"fn": ice_record_agent_note, "desc": "Record an agent decision, dead end, or help request into ICE across sessions"},
    "ice_self_examine": {"fn": ice_self_examine, "desc": "Run external-referee self-examination on leading hypothesis and code claims"},
    "ice_commonsense_probe": {"fn": ice_commonsense_probe, "desc": "Ask practical 'what happens when...' workflow questions from charter + RepoIntel"},

    # 13. Code Understanding, Architecture Diagrams & Socratic Guidance Tools
    "ice_guide_probe": {"fn": ice_guide_probe, "desc": "Bracket developer understanding edge (floor/ceiling) and diagnose cognitive modes (sound reasoning, misconceptions, blind copy-paste)"},
    "ice_guide_plan": {"fn": ice_guide_plan, "desc": "Generate Minimal Dependency Tree DAG (Mermaid) from foundational invariants to goal"},
    "ice_guide_step": {"fn": ice_guide_step, "desc": "Get atomic Socratic reasoning step: Predict prompt, motivated explanation, and check question"},
    "ice_guide_evaluate": {"fn": ice_guide_evaluate, "desc": "Evaluate Socratic check answer with surgical error localization and feedback"},
    "ice_guide_why_code": {"fn": ice_guide_why_code, "desc": "3Blue1Brown-style motivated architectural walkthrough of why code exists and what breaks if deleted"},
    "ice_guide_diagram": {"fn": ice_guide_diagram, "desc": "Generate interactive Mermaid diagrams: component architecture, sequence dataflow, state machine, or blast radius"},
    "ice_guide_ingest_notes": {"fn": ice_guide_ingest_notes, "desc": "Parse developer scratchpads or ADRs into structured invariants, decisions, and open questions"},
    "ice_guide_side_inquiry": {"fn": ice_guide_side_inquiry, "desc": "Answer a focused Socratic side question on a snippet without derailing main case state"},
    "ice_guide_anti_copy_paste": {"fn": ice_guide_anti_copy_paste, "desc": "Socratic verification of AI-generated code before pasting into repository files"},
    "ice_guide_practice": {"fn": ice_guide_practice, "desc": "Pose active coding challenge (Recall, Discrimination, Composition) with pre-computed hint ladder"},
    "ice_guide_hint": {"fn": ice_guide_hint, "desc": "Get progressive hint from 6-rung ladder (R0 Attention to R5 Solution)"},
    "ice_guide_extract_knowledge": {"fn": ice_guide_extract_knowledge, "desc": "Extract durable propositions and reasoning chains into persistent knowledge graph"},
    "ice_guide_import_learnharness": {"fn": ice_guide_import_learnharness, "desc": "Import and synchronize existing LearnHarness sessions and knowledge graph"},
    "ice_get_autonomy_level": {"fn": ice_get_autonomy_level, "desc": "Get current system autonomy dial level (0=passive, 5=suggestive/auto-read-only, 10=autonomous)"},
    "ice_set_autonomy_level": {"fn": ice_set_autonomy_level, "desc": "Configure system autonomy dial (0 to 10)"},

    # Backwards-compatibility aliases
    "ice_tutor_probe": {"fn": ice_tutor_probe, "desc": "Alias: Bracket developer understanding edge"},
    "ice_tutor_plan_map": {"fn": ice_tutor_plan_map, "desc": "Alias: Generate Minimal Dependency Tree DAG"},
    "ice_tutor_teach_step": {"fn": ice_tutor_teach_step, "desc": "Alias: Get atomic reasoning step"},
    "ice_tutor_evaluate_check": {"fn": ice_tutor_evaluate_check, "desc": "Alias: Evaluate check answer and thinking trace"},
    "ice_tutor_practice_problem": {"fn": ice_tutor_practice_problem, "desc": "Alias: Pose active practice challenge"},
    "ice_tutor_hint": {"fn": ice_tutor_hint, "desc": "Alias: Get progressive hint from 6-rung ladder"},
    "ice_tutor_explain_why": {"fn": ice_tutor_explain_why, "desc": "Alias: Motivated architectural walkthrough of code"},
    "ice_tutor_extract_knowledge": {"fn": ice_tutor_extract_knowledge, "desc": "Alias: Extract propositions and reasoning chains"},
}


_CORE_MCP_TOOLS = frozenset({
    "ask_ice",
    "get_case_summary",
    "list_cases",
    "ice_list_goals",
    "ingest_evidence",
    "ice_discover",
    "decide",
})

_CATEGORY_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("repointel_code", ("repointel_", "analyze_code_with_repointel", "invoke_repointel_tool")),
    ("guidance_socratic", ("ice_guide_", "ice_tutor_", "_autonomy_level")),
    ("goals_maturity", ("goal", "intent_profile", "code_maturity")),
    ("discovery_research", ("discover", "research", "suggest", "web_research")),
    ("hypotheses_contradictions", ("hypothesis", "hypotheses", "contradiction", "ach", "causal", "intervention", "timeline", "state_change")),
    ("evidence_diagnostics", ("evidence", "claim", "credibility", "search", "gap", "plan", "workspace", "decide", "metrics", "validate", "case", "action", "failure", "diagnostics", "ask_ice", "cycle")),
)


def _tool_category(name: str) -> str:
    low = name.lower()
    for cat, keys in _CATEGORY_RULES:
        if any(k in low for k in keys):
            return cat
    return "evidence_diagnostics"


def _json_type(annotation: Any) -> str:
    """JSON Schema type for a parameter annotation (string or typing object), default "string"."""
    import re

    words = set(re.findall(r"[a-z_]+", str(annotation).lower()))
    for keys, t in (({"dict", "mapping"}, "object"), ({"list", "sequence", "tuple", "set"}, "array"),
                    ({"bool"}, "boolean"), ({"int"}, "integer"), ({"float"}, "number")):
        if words & keys:
            return t
    return "string"


def _schema_for(name: str, info: Dict[str, Any], always_load: bool = False) -> Dict[str, Any]:
    fn = info["fn"]
    target_fn = getattr(fn, "__wrapped__", fn)
    sig = inspect.signature(target_fn)
    props: Dict[str, Any] = {}
    required: List[str] = []

    for pname, param in sig.parameters.items():
        if pname == "case_id":
            props[pname] = {"type": "string", "description": "Target Case ID"}
            if param.default is inspect.Parameter.empty:
                required.append(pname)
        elif param.default is inspect.Parameter.empty:
            props[pname] = {"type": "string"}
            required.append(pname)
        elif isinstance(param.default, bool):
            props[pname] = {"type": "boolean", "default": param.default}
        elif isinstance(param.default, int):
            props[pname] = {"type": "integer", "default": param.default}
        elif isinstance(param.default, float):
            props[pname] = {"type": "number", "default": param.default}
        elif isinstance(param.default, str):
            props[pname] = {"type": "string", "default": param.default}
        elif isinstance(param.default, (list, tuple)):
            props[pname] = {"type": "array", "default": list(param.default)}
        elif isinstance(param.default, dict):
            props[pname] = {"type": "object", "default": param.default}
        else:
            # default None: the annotation says what the value really is (Optional[Dict] was
            # advertised as "string", so clients sent JSON text the tool could not use).
            props[pname] = {"type": _json_type(param.annotation)}

    schema: Dict[str, Any] = {
        "name": name,
        "description": info["desc"],
        "inputSchema": {
            "type": "object",
            "properties": props,
            "required": required,
        },
    }
    if always_load:
        schema["_meta"] = {"anthropic/alwaysLoad": True}
    return schema


async def ice_find_tools(query: str = "", category: Optional[str] = None, limit: int = 6) -> Dict[str, Any]:
    """1-hop finder over ICE's full tool catalog by category or keywords."""
    q_tokens = {w for w in (query or "").lower().split() if len(w) >= 2}
    scored = []
    for name, info in TOOLS.items():
        if name.startswith("ice_tutor_") or name.startswith("ice_repointel_"):
            continue  # skip legacy aliases in search results to keep outputs clean
        cat = _tool_category(name)
        if category and cat != category:
            continue
        hay = f"{name} {info['desc']} {cat}".lower()
        score = sum(2 if t in name.lower() else 1 for t in q_tokens if t in hay) if q_tokens else 1
        if q_tokens and score == 0:
            continue
        scored.append((score, name, info, cat))
    scored.sort(key=lambda x: (-x[0], x[1]))
    picked = scored[: max(1, min(limit, 12))]
    return {
        "categories": [c for c, _ in _CATEGORY_RULES],
        "matches": [
            {"category": cat, **_schema_for(name, info)}
            for _sc, name, info, cat in picked
        ],
    }


async def ice_call_tool(
    name: Optional[str] = None,
    arguments: Optional[Dict[str, Any]] = None,
    tool_name: Optional[str] = None,
) -> Any:
    """Execute any specialist ICE tool discovered via ice_find_tools.
    `tool_name` is accepted as an alias of `name` (agents often send it)."""
    name = (name or tool_name or "").strip()
    if not name:
        return {"error": "pass the tool to call as 'name' (from ice_find_tools)"}
    if name not in TOOLS:
        close = sorted(t for t in TOOLS if name.lower() in t or t in name.lower())[:5]
        return {"error": f"Unknown tool: '{name}'", "did_you_mean": close,
                "hint": "use ice_find_tools to list tool names"}
    if isinstance(arguments, str):          # some clients send the arguments as JSON text
        try:
            arguments = json.loads(arguments) if arguments.strip() else {}
        except ValueError:
            return {"error": "arguments must be a JSON object"}
    if not isinstance(arguments or {}, dict):
        return {"error": "arguments must be a JSON object"}
    fn = TOOLS[name]["fn"]
    return await fn(**(arguments or {}))


_COMPACT_META_TOOLS: Dict[str, Dict[str, Any]] = {
    "ice_find_tools": {
        "fn": ice_find_tools,
        "desc": "Find specialist ICE tools in 1 hop by query or category (goals_maturity, hypotheses_contradictions, discovery_research, repointel_code, guidance_socratic, evidence_diagnostics)",
    },
    "ice_call_tool": {
        "fn": ice_call_tool,
        "desc": "Call any ICE tool returned by ice_find_tools by name and arguments dict",
    },
}


def get_mcp_schemas(mode: Optional[str] = None) -> List[Dict[str, Any]]:
    """Generate JSON Schema definitions. Pass mode='compact' (or ICE_MCP_MODE=compact)
    to expose only the core tools plus 1-hop finder/caller (~88% fewer schema tokens)."""
    active_mode = (mode or os.getenv("ICE_MCP_MODE", "full")).strip().lower()
    if active_mode == "compact":
        schemas = [
            _schema_for(name, TOOLS[name], always_load=True)
            for name in TOOLS
            if name in _CORE_MCP_TOOLS
        ]
        for mname, minfo in _COMPACT_META_TOOLS.items():
            schemas.append(_schema_for(mname, minfo, always_load=True))
        return schemas
    return [
        _schema_for(name, info, always_load=(name in _CORE_MCP_TOOLS))
        for name, info in TOOLS.items()
    ]
