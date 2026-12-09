"""case_engine/autopilot.py — ICE drives its own investigations (experimental lane).

Why: measured on 2026-12-02, ICE's real cases had evidence but 0 claims, 0 hypotheses and 0
contradictions. Every reasoning mechanism existed, but each one waited for an explicit call
(contradiction detection was reachable only from the CLI). ICE was a toolbox, not an investigator.

Mechanism: a blackboard system with opportunistic control (Hearsay-II, Erman et al. 1980), with a
learned scheduler instead of hand-tuned ratings.
  * Blackboard   = the case state in Postgres (read through one snapshot query).
  * Knowledge sources (KS) = ICE's existing mechanisms: claim extraction, contradiction checks,
    induction, falsification, the investigation cycle, read-only action execution, web research on
    open gaps, goal formation from RepoIntel, maturity checks, goal decomposition, cross-domain
    discovery on stalled goals, causal links from the timeline.
  * Trigger      = a structural precondition on the blackboard ("evidence exists that no claim cites").
    Triggers say when a KS *can* help, never how much.
  * Scheduler    = Thompson sampling over Beta(progress) per (KS, case_type). Reward is what the step
    measurably changed in the case (new allow-listed progress events, goal maturity rising), per
    unit of cost (1 + LLM calls it made, from llm_ledger), squashed to [0, 1]. Mechanisms that pay
    off get scheduled more; dead ones fade without anyone deleting them. A step that changed nothing
    puts that (case, KS) to sleep until the case changes again: re-running on an unchanged
    blackboard cannot produce anything new.
  * Attention across cases: the sampled value is multiplied by a staleness factor (exposed in the
    score breakdown, AGENTS rule 11) so a quiet case still gets visited.

Contracts kept (AGENTS.md): every state change goes through the existing case_engine functions,
which emit their own allow-listed events; this module writes no table. Its own memory (Beta
statistics, sleep markers, a journal of what it did and why) is a JSON file, like router.py.

Gates: AUTONOMY_LEVEL >= 1 runs the reasoning KS; >= 2 also forms goals and researches the web;
>= 3 also executes READ_ONLY actions. Code changes stay manual (the Lab is never applied here). A
daily LLM-call budget (ICE_AUTOPILOT_LLM_BUDGET) stops LLM-using KS when spent. ICE's LLM calls use
its own providers (groq/mistral/openrouter/gemini/local), never the user's Claude usage.
"""
from __future__ import annotations

import asyncio
import logging
import math
import os
import random
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional

from db.connection import get_pool
from case_engine.atomic_file import write_json

logger = logging.getLogger(__name__)

STATE_PATH = Path(os.getenv("ICE_AUTOPILOT_STATE",
                            str(Path(__file__).resolve().parent.parent / "data" / "autopilot.json")))
LLM_BUDGET_PER_DAY = int(os.getenv("ICE_AUTOPILOT_LLM_BUDGET", "300"))
SKIP_TITLES = tuple(s.strip().lower() for s in os.getenv("ICE_AUTOPILOT_SKIP_TITLES", "smoke-").split(",") if s.strip())
JOURNAL_MAX = 300
_STEP_LOCK: Optional[asyncio.Lock] = None


def _get_step_lock() -> asyncio.Lock:
    global _STEP_LOCK
    if _STEP_LOCK is None:
        _STEP_LOCK = asyncio.Lock()
    return _STEP_LOCK

# Events that mean the case moved forward. Bookkeeping (decision_made, action_proposed,
# background_tick, goal_maturity_assessed without a rise) is not progress by itself.
PROGRESS_EVENT_WEIGHTS: dict[str, float] = {
    "claim_extracted": 0.15,
    "evidence_ingested": 0.25,
    "hypothesis_prediction_created": 0.35,
    "information_gap_created": 0.4,
    "research_questions_generated": 0.4,
    "causal_edge_proposed": 0.5,
    "goal_decomposition_proposed": 0.6,
    "hypothesis_created": 0.75,
    "hypothesis_version_created": 1.0,
    "hypothesis_status_changed": 1.25,
    "action_executed": 1.5,
    "contradiction_detected": 1.5,
    "contradiction_resolved": 2.5,
    "hypothesis_prediction_resolved": 2.5,
    "information_gap_resolved": 2.0,
    "goal_status_changed": 2.0,
}
# Cap raw-volume extraction/creation events so spamming 20+ claims cannot outscore
# genuine epistemic resolutions (predictions, contradictions, gaps).
_VOLUME_EVENT_CAPS: dict[str, float] = {
    "claim_extracted": 0.75,
    "evidence_ingested": 0.75,
    "hypothesis_prediction_created": 0.75,
    "research_questions_generated": 0.80,
}
PROGRESS_EVENTS = frozenset(PROGRESS_EVENT_WEIGHTS)
MATURITY_LADDER = ("no_candidate", "scaffolded", "candidate", "connected", "tested", "verified",
                   "runtime_observed")


# --------------------------------------------------------------------------- blackboard
@dataclass
class Snapshot:
    case_id: str
    title: str
    case_type: str
    status: str
    event_seq: int
    last_event_at: Optional[datetime]
    evidence: int
    evidence_unextracted: int
    claims: int
    claims_after_cursor: int
    hypotheses: int
    contradictions_active: int
    gaps_open: int
    actions_approved: int
    goals: int
    goals_unchecked_24h: int
    goals_vague: int
    maturity_sum: int
    causal_edges: int
    predictions_open: int
    repo: Optional[str]


def _repo_of(title: str) -> Optional[str]:
    return title.split(":", 1)[1].strip() if title.startswith("RepoIntel:") else None


async def snapshot(case_id: str, claim_cursor: Optional[str] = None) -> Optional[Snapshot]:
    pool = await get_pool()
    if pool is None:
        return None
    cursor = datetime.fromisoformat(claim_cursor) if claim_cursor else datetime(1970, 1, 1, tzinfo=timezone.utc)
    day_ago = datetime.now(timezone.utc) - timedelta(hours=24)
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT c.case_id, c.title, c.case_type, c.status,
              (SELECT COALESCE(MAX(event_seq), 0) FROM case_events WHERE case_id = $1) AS event_seq,
              (SELECT MAX(wall_clock_time) FROM case_events WHERE case_id = $1) AS last_event_at,
              (SELECT COUNT(*) FROM evidence WHERE case_id = $1 AND status = 'ACTIVE') AS evidence,
              (SELECT COUNT(*) FROM evidence WHERE case_id = $1 AND status = 'ACTIVE'
                  AND (extracted_claim_ids IS NULL OR extracted_claim_ids = '{}')) AS evidence_unextracted,
              (SELECT COUNT(*) FROM claims WHERE case_id = $1) AS claims,
              (SELECT COUNT(*) FROM claims WHERE case_id = $1 AND created_at > $2::timestamptz) AS claims_after_cursor,
              (SELECT COUNT(*) FROM hypotheses WHERE case_id = $1
                  AND status <> 'FALSIFIED') AS hypotheses,
              (SELECT COUNT(*) FROM contradictions WHERE case_id = $1 AND status = 'active') AS contradictions_active,
              (SELECT COUNT(*) FROM information_gaps WHERE case_id = $1 AND resolved_at IS NULL) AS gaps_open,
              (SELECT COUNT(*) FROM actions WHERE case_id = $1 AND status = 'approved') AS actions_approved,
              (SELECT COUNT(*) FROM project_goals WHERE case_id = $1 AND status = 'active'
                  AND superseded_by IS NULL) AS goals,
              (SELECT COUNT(*) FROM project_goals g WHERE g.case_id = $1 AND g.status = 'active'
                  AND g.superseded_by IS NULL AND NOT EXISTS (
                    SELECT 1 FROM goal_progress p WHERE p.goal_id = g.goal_id AND p.assessed_at > $3::timestamptz)
              ) AS goals_unchecked_24h,
              (SELECT COUNT(*) FROM project_goals WHERE case_id = $1 AND status = 'active'
                  AND superseded_by IS NULL AND clarity_level <= 1) AS goals_vague,
              (SELECT COALESCE(SUM(CASE p.maturity
                    WHEN 'scaffolded' THEN 1 WHEN 'candidate' THEN 2 WHEN 'connected' THEN 3
                    WHEN 'tested' THEN 4 WHEN 'verified' THEN 5 WHEN 'runtime_observed' THEN 6 ELSE 0 END), 0)
                 FROM (SELECT DISTINCT ON (goal_id) goal_id, maturity FROM goal_progress
                       WHERE case_id = $1 ORDER BY goal_id, assessed_at DESC) p) AS maturity_sum,
              (SELECT COUNT(*) FROM causal_edges WHERE case_id = $1) AS causal_edges,
              (SELECT COUNT(*) FROM hypothesis_predictions WHERE case_id = $1 AND status = 'OPEN') AS predictions_open
            FROM cases c WHERE c.case_id = $1
            """,
            case_id, cursor, day_ago,
        )
    if row is None:
        return None
    d = dict(row)
    return Snapshot(**{k: d[k] for k in Snapshot.__dataclass_fields__ if k != "repo"}, repo=_repo_of(d["title"]))


async def _llm_calls_since(since: datetime, case_id: Optional[str] = None) -> int:
    pool = await get_pool()
    if pool is None:
        return 0
    async with pool.acquire() as conn:
        if case_id:
            return int(await conn.fetchval(
                "SELECT COUNT(*) FROM llm_ledger WHERE created_at >= $1 AND case_id = $2", since, case_id) or 0)
        return int(await conn.fetchval("SELECT COUNT(*) FROM llm_ledger WHERE created_at >= $1", since) or 0)


async def _actions_created_since(case_id: str, since: datetime) -> list[str]:
    pool = await get_pool()
    if pool is None:
        return []
    async with pool.acquire() as conn:
        return [r["action_id"] for r in await conn.fetch(
            "SELECT action_id FROM actions WHERE case_id = $1 AND created_at >= $2", case_id, since)]


async def _progress_since(case_id: str, seq: int) -> dict:
    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT event_type, COUNT(*) AS n FROM case_events WHERE case_id = $1 AND event_seq > $2 GROUP BY 1",
            case_id, seq)
    return {r["event_type"]: int(r["n"]) for r in rows}


# --------------------------------------------------------------------------- knowledge sources
def _experimental_ok(ks_name: str) -> bool:
    """False for a mechanism gated in case_engine/experimental.py and not switched on."""
    from case_engine.experimental import FEATURES, enabled

    key = f"autopilot.{ks_name}"
    return key not in FEATURES or enabled(key)


@dataclass
class KS:
    name: str
    min_autonomy: int
    uses_llm: bool
    trigger: Callable[[Snapshot, dict], Optional[str]]      # -> reason it can help now, or None
    run: Callable[[Snapshot, dict], Awaitable[dict]]


async def _ks_extract_claims(s: Snapshot, mem: dict) -> dict:
    from case_engine.claim import extract_claims
    pool = await get_pool()
    async with pool.acquire() as conn:
        ids = [r["evidence_id"] for r in await conn.fetch(
            "SELECT evidence_id FROM evidence WHERE case_id = $1 AND status = 'ACTIVE' "
            "AND (extracted_claim_ids IS NULL OR extracted_claim_ids = '{}') ORDER BY recorded_at LIMIT 3",
            s.case_id)]
    n = 0
    for eid in ids:
        n += len(await extract_claims(eid))
    return {"evidence": len(ids), "claims": n, "consumed": len(ids)}


async def _ks_check_contradictions(s: Snapshot, mem: dict) -> dict:
    from case_engine.claim import find_contradicting_claims
    from case_engine.contradiction import detect_contradiction
    from case_engine.temporal import resolve_case_relative_claims
    pool = await get_pool()
    # CONSOLIDATION §2.2-2: resolve what the case itself can resolve
    # BEFORE scanning — a resolved 'after the rollback' claim compares
    # soundly instead of abstaining, and the scan below then sees its
    # new bounds. Bounded + idempotent by construction (resolve skips
    # claims that already carry bounds).
    if os.getenv("ICE_TEMPORAL_RESOLUTION", "0").strip().lower() in ("1", "true", "yes", "on"):
        try:
            resolutions = await resolve_case_relative_claims(s.case_id)
        except Exception:
            resolutions = []
    else:
        resolutions = []
    cur = mem.get("claim_cursor") or "1970-01-01T00:00:00+00:00"
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT claim_id, created_at FROM claims WHERE case_id = $1 AND created_at > $2::timestamptz "
            "ORDER BY created_at LIMIT 4", s.case_id, datetime.fromisoformat(cur))
    found = checked = 0
    for r in rows:
        for other in (await find_contradicting_claims(r["claim_id"]))[:3]:
            checked += 1
            if await detect_contradiction(r["claim_id"], other.claim_id):
                found += 1
        mem["claim_cursor"] = r["created_at"].isoformat()
    return {"claims_scanned": len(rows), "pairs_checked": checked, "contradictions": found,
            "temporal_resolutions": len(resolutions),
            "consumed": len(rows)}


async def _ks_induce(s: Snapshot, mem: dict) -> dict:
    from case_engine.induction import induce_hypotheses
    out = await induce_hypotheses(s.case_id, create=True)
    mem["induced_at_claims"] = s.claims
    return {"created": len(out.get("created_hypothesis_ids") or []),
            "predictions": len(out.get("created_prediction_ids") or []),
            "candidates": len(out.get("candidates") or [])}


async def _ks_falsify(s: Snapshot, mem: dict) -> dict:
    from case_engine.falsification import run_falsification_loop
    from case_engine.hypothesis import get_current_version, list_hypotheses_for_case
    best, conf = None, -1.0
    for h in await list_hypotheses_for_case(s.case_id):
        v = await get_current_version(h.hypothesis_id)
        if v is not None and v.confidence > conf and h.hypothesis_id not in mem.setdefault("falsified", []):
            best, conf = h, v.confidence
    if best is None:
        return {"actions": 0}
    mem["falsified"] = (mem["falsified"] + [best.hypothesis_id])[-50:]
    return {"hypothesis": best.hypothesis_id, "actions": len(await run_falsification_loop(best.hypothesis_id))}


async def _ks_cycle(s: Snapshot, mem: dict) -> dict:
    from case_engine.action import get_autonomy_level
    from case_engine.cycle import run_investigation_cycle
    from case_engine.next_best_action import plan_discriminating_tests

    out = await run_investigation_cycle(
        s.case_id,
        enable_workspace=True,
        enable_next_best_action=True,
        enable_auto_execute=get_autonomy_level() >= 3,
    )
    planned_tests = 0
    if s.hypotheses >= 2:
        try:
            planned_tests = len(await plan_discriminating_tests(s.case_id, max_actions=2))
        except Exception as exc:
            logger.debug("plan_discriminating_tests skipped for %s: %s", s.case_id, exc)
    ws = out.get("workspace") or {}
    return {
        "new_actions": len(out.get("new_actions") or []),
        "recommended": (out.get("recommended_action") or {}).get("action_type"),
        "workspace_selected": len(ws.get("selected") or []),
        "discriminating_tests": planned_tests,
    }


async def _ks_execute_actions(s: Snapshot, mem: dict) -> dict:
    from case_engine.action import execute_action
    pool = await get_pool()
    async with pool.acquire() as conn:
        ids = [r["action_id"] for r in await conn.fetch(
            "SELECT action_id FROM actions WHERE case_id = $1 AND status = 'approved' "
            "AND approval_class = 'READ_ONLY' ORDER BY created_at LIMIT 2", s.case_id)]
    done, outcomes = 0, {}
    for aid in ids:
        res = await execute_action(aid)
        done += res.status == "completed"
        outcomes[aid] = len(res.result_evidence_ids or []) if res.status == "completed" else 0
    return {"executed": done, "consumed": len(ids), "evidence_by_action": outcomes}


async def _ks_research_gap(s: Snapshot, mem: dict) -> dict:
    from case_engine.information_gap import list_gaps_for_case
    from case_engine.web_research import ingest_research
    tried = mem.setdefault("researched_gaps", [])
    gaps = sorted((g for g in await list_gaps_for_case(s.case_id) if g.gap_id not in tried),
                  key=lambda g: -(g.priority or 0))
    if not gaps:
        return {"gap": None}
    g = gaps[0]
    mem["researched_gaps"] = (tried + [g.gap_id])[-200:]
    out = await ingest_research(s.case_id, g.needed_evidence[:300], max_results=3, plan=True)
    return {"gap": g.gap_id, "query": out.get("query"), "ingested": len(out.get("evidence_ids") or []),
            "filtered_out": out.get("filtered_out")}


async def _ks_form_goals(s: Snapshot, mem: dict) -> dict:
    from case_engine.goals import propose_adjacent_goals
    # propose_adjacent_goals creates its proposals itself (origin='ice_proposal', deduplicated against
    # existing goals); the developer can still revise or abandon them.
    out = await propose_adjacent_goals(s.case_id, repo=s.repo, max_proposals=3)
    mem["goals_formed_for_index"] = _repo_indexed_at(s.repo)
    return {"created": [p.get("statement", "")[:120] for p in out.get("proposals") or []],
            "signals": out.get("signals_considered")}


async def _ks_check_maturity(s: Snapshot, mem: dict) -> dict:
    from case_engine.goals import latest_maturity, list_goals, sync_maturity_from_code
    idx_at = _repo_indexed_at(s.repo)
    if idx_at:
        mem["maturity_at_index"] = idx_at
    day_ago = datetime.now(timezone.utc) - timedelta(hours=24)
    for g in await list_goals(s.case_id, include_superseded=False):
        if g.get("status") != "active":
            continue
        lat = await latest_maturity(g["goal_id"])
        at = lat and lat.get("assessed_at")
        if isinstance(at, str):
            at = datetime.fromisoformat(at)
        if not at or at < day_ago:
            out = await sync_maturity_from_code(g["goal_id"], repo=s.repo)
            return {"goal": g["goal_id"], "maturity": out.get("maturity"),
                    "progress": out.get("progress_status"), "auto_discovery": out.get("auto_discovery")}
    return {"goal": None}


async def _ks_commonsense_probe(s: Snapshot, mem: dict) -> dict:
    from case_engine.collaboration import commonsense_workflow_probe
    out = await commonsense_workflow_probe(s.case_id, repo=s.repo, max_questions=2)
    mem["commonsense_probed_at_seq"] = s.event_seq
    mem["commonsense_probed_at_index"] = _repo_indexed_at(s.repo) or ""
    return {
        "created": out.get("count", 0),
        # CI-0 repair: verification degradation is now visible to the
        # scheduler/step log instead of silently passing (see the 2026-12-09
        # integration repair in commonsense_workflow_probe).
        "verify_attempted": out.get("verify_attempted", 0),
        "verify_unavailable": out.get("verify_unavailable", 0),
    }


async def _ks_proactive_inquiry(s: Snapshot, mem: dict) -> dict:
    """ECOSYSTEM_VISION §5.3 gap 1 — the pre-repo interviewer, now an
    autopilot knowledge source (PROACTIVE-INQUIRY-REPORT recommendation 1).

    Anti-stacking rule: if interview questions from a previous probe are
    still unanswered, the KS defers — generating more questions while the
    old ones await answers is exactly the spam the §5.4 cycle bans. The
    probe is deterministic offline (an LLM pass may rephrase, never
    invent), so deferral costs no budget."""
    from case_engine.collaboration import proactive_inquiry_probe
    from case_engine.questions import OPEN_STATUSES, list_questions
    try:
        pending = await list_questions(
            s.case_id, statuses=list(OPEN_STATUSES), limit=25,
        )
    except Exception:
        pending = []
    pending_interview = [
        q for q in (pending or [])
        if (q.get("status") or "") in OPEN_STATUSES
        and str(q.get("scope") or "").startswith("intent/")
    ]
    mem["inquiry_probed_at_seq"] = s.event_seq
    if pending_interview:
        return {
            "status": "deferred",
            "pending_interview_answers": len(pending_interview),
            "note": "earlier interview questions still unanswered; not stacking more",
        }
    out = await proactive_inquiry_probe(s.case_id, max_questions=3)
    return {
        "raised": len(out.get("raised") or []),
        "slots_filled": out.get("intent_slots_filled"),
    }


async def _ks_decompose(s: Snapshot, mem: dict) -> dict:
    from case_engine.goals import decompose_goal, list_goals
    done = mem.setdefault("decomposed", [])
    for g in await list_goals(s.case_id, include_superseded=False):
        if g.get("status") == "active" and (g.get("clarity_level") or 1) <= 1 and g["goal_id"] not in done:
            mem["decomposed"] = (done + [g["goal_id"]])[-100:]
            out = await decompose_goal(g["goal_id"], decided_by="ice")
            return {"goal": g["goal_id"], "open_questions": len(out.get("proposed_open_questions") or [])}
    return {"goal": None}


async def _ks_causal(s: Snapshot, mem: dict) -> dict:
    from case_engine.causal import propose_edges_from_timeline
    mem["causal_at_seq"] = s.event_seq
    return {"proposed": len(await propose_edges_from_timeline(s.case_id))}


_INDEX_CACHE: dict[str, tuple[float, Optional[str]]] = {}


def _repo_indexed_at(repo: Optional[str]) -> Optional[str]:
    """When RepoIntel last indexed this repo (read-only SQLite, cached 5 min): the code-change signal."""
    if not repo:
        return None
    hit = _INDEX_CACHE.get(repo)
    if hit and time.monotonic() - hit[0] < 300:
        return hit[1]
    at = None
    try:
        from case_engine.repointel_client import RepoIntelClient
        client = RepoIntelClient(repo=repo)
        rid = client.resolve_repo_id() if client.is_available else None
        at = next((str(r.get("last_indexed_at")) for r in client.list_repositories() if r.get("repo_id") == rid), None)
    except Exception as exc:
        logger.debug("repo index time unavailable for %s: %s", repo, exc)
    _INDEX_CACHE[repo] = (time.monotonic(), at)
    return at


async def _ks_check_predictions(s: Snapshot, mem: dict) -> dict:
    from case_engine.predictions import check_predictions_against_evidence
    out = await check_predictions_against_evidence(s.case_id, max_predictions=5)
    mem["predictions_checked_at_claims"] = s.claims
    return {"checked": len(out["checked"]), "resolved": out["resolved"],
            "no_evidence": len(out["no_evidence"]), "consumed": len(out["checked"])}


async def _ks_consult_repointel(s: Snapshot, mem: dict) -> dict:
    from case_engine.collaboration import consult_repointel_for_need
    # Dynamic ramp-up (the directive's calibration contract): the
    # trigger fired on the BASE floor; the executor re-checks the
    # complexity-ramped floor before spending the consult. A young,
    # uncertain case keeps its exploration license; a mature case that
    # knows itself pays economy-of-presence and skips the consult.
    voi = estimate_consult_voi(s, mem)
    dynamic_ramp = os.getenv("ICE_DYNAMIC_RAMP", "0").strip().lower() in ("1", "true", "yes", "on")
    floor = await _ramped_consult_voi_min(s.case_id) if dynamic_ramp else _consult_voi_min()
    if voi < floor:
        mem["consulted_at_seq"] = s.event_seq
        return {"status": "skipped_low_voi", "voi": voi,
                "ramped_floor": floor, "state_changes": 0, "consumed": 0}
    out = await consult_repointel_for_need(s.case_id, repo=s.repo)
    mem["consulted_at_seq"] = s.event_seq
    mem["consulted_at_claims"] = s.claims
    mem["consulted_at_gaps"] = s.gaps_open
    return {"status": out.get("status"), "verdict": out.get("verdict"),
            "ramped_floor": floor,
            "state_changes": out.get("state_changes")}


def estimate_consult_voi(s: Snapshot, mem: dict) -> float:
    """Estimate Value of Information in [0, 1] for consulting RepoIntel.

    High VOI when active contradictions, open gaps, competing hypotheses, or
    unchecked goals exist; penalized if nothing in claims/gaps changed since
    the last consult so repeated consults don't burn LLM calls on stale state.
    """
    if not s.repo:
        return 0.0
    voi = 0.0
    if s.contradictions_active > 0:
        voi += 0.45
    if s.gaps_open > 0:
        voi += 0.35
    if s.goals_unchecked_24h > 0:
        voi += 0.35
    if s.hypotheses >= 2:
        voi += 0.15
    if (
        mem.get("consulted_at_claims") == s.claims
        and mem.get("consulted_at_gaps") == s.gaps_open
        and mem.get("consulted_at_seq", -1) >= 0
    ):
        voi -= 0.30
    return round(min(1.0, max(0.0, voi)), 3)


async def _ks_self_examine(s: Snapshot, mem: dict) -> dict:
    from case_engine.self_exam import run_self_examination
    out = await run_self_examination(s.case_id, repo=s.repo)
    mem["self_examined_at_seq"] = s.event_seq
    return out


async def _ks_diagnose(s: Snapshot, mem: dict) -> dict:
    """CI-1C wiring: diagnose now EATS the two learning diagnostics (the
    process-flow report and the memory decision table) — they are its
    natural food — and a localization RE-ENTERS the loop as a defect-class
    epistemic opportunity instead of a log line."""
    from case_engine.trajectory import localize_first_failure

    res = await localize_first_failure(s.case_id)

    # natural food 1: process-flow stalls (loops, unexecuted proposals)
    flow = None
    try:
        from case_engine.introspection import investigation_flow_report
        flow = await investigation_flow_report(s.case_id)
    except Exception as exc:
        logger.debug("diagnose: flow report unavailable: %s", exc)

    # natural food 2: the memory decision table (encode/retrieve/reason)
    memory = None
    first = res.get("first_failure")
    if isinstance(first, dict):
        try:
            from case_engine.diagnostics import memory_diagnostic_report

            facts = [str(first.get("invariant") or "")[:100]]
            try:
                from case_engine.information_gap import list_gaps_for_case
                for g in sorted(await list_gaps_for_case(s.case_id, resolved=False),
                                key=lambda x: -(x.priority or 0))[:2]:
                    facts.append(str(g.needed_evidence)[:100])
            except Exception:
                pass
            memory = await memory_diagnostic_report(s.case_id, [f for f in facts if f])
        except Exception as exc:
            logger.debug("diagnose: memory diagnostic unavailable: %s", exc)

    mem["diagnosed_at_seq"] = s.event_seq
    mem["last_first_failure"] = first.get("invariant") if isinstance(first, dict) else None

    # the localization re-enters the loop (CI-1C)
    if isinstance(first, dict):
        try:
            from case_engine.opportunity import record_opportunity

            await record_opportunity(
                s.case_id,
                f"First trajectory failure localized at invariant "
                f"\"{first.get('invariant', '?')}\" ({first.get('violation_type', '?')}).",
                origin="diagnose:trajectory",
                classification="defect",
                significance=0.7,
                evidence=[{"first_failure": {k: first.get(k) for k in
                                             ("invariant", "violation_type", "event_seq")}}],
            )
        except Exception as exc:
            logger.debug("diagnose: opportunity recording failed: %s", exc)

    out = {
        "first_failure": mem["last_first_failure"],
        "violations": len(res.get("violations") or []),
        "scanned": res.get("scanned", 0),
    }
    if flow:
        out["flow"] = {
            k: flow.get(k) for k in
            ("proposed", "executed", "failed", "stalled", "loops")
            if flow.get(k) is not None
        }
    if memory and memory.get("results"):
        out["memory_failures"] = sorted({
            r.get("failure") for r in memory["results"] if r.get("failure")
        })
    return out


async def _ks_observe_architecture(s: Snapshot, mem: dict) -> dict:
    """Project Observer cycle (ECOSYSTEM_VISION §7.5): rebuild the Atlas,
    run the §7.4 architectural question rules, surface the observations
    as workspace candidates and (above the severity floor) raise real
    questions. Deterministic — no LLM. Silence is a valid outcome."""
    from case_engine.project_observer import observe_case
    report = await observe_case(s.case_id, repo=s.repo)
    mem["observed_at_seq"] = s.event_seq
    return {
        "mode": report["mode"],
        "observations": len(report["observations"]),
        "questions_raised": len(report["questions"]),
        "candidates": len(report["candidates"]),
        "consumed": report.get("consumed", 0),
        "modules": report["atlas"]["stats"]["module_count"],
        "structural": report["atlas"]["stats"]["structural"],
    }


def _falsification_enabled() -> bool:
    env = os.getenv("ENABLE_FALSIFICATION_LOOP")
    if env is not None:
        return env.strip().lower() in ("1", "true", "yes", "on")
    from case_engine.action import ENABLE_FALSIFICATION_LOOP
    return bool(ENABLE_FALSIFICATION_LOOP)


async def _ks_verify_integrity(s: Snapshot, mem: dict) -> dict:
    """CI-1C: verify_event_chain had no in-loop caller — tamper evidence
    was exercised only by tests. Scheduled here every ~24 events; a broken
    chain is a defect-class noticing, never a crash."""
    from case_engine.retention import verify_event_chain

    rep = await verify_event_chain(s.case_id)
    mem["verified_at_seq"] = s.event_seq
    out = {
        "valid": bool(rep.get("valid")),
        "events": rep.get("events", 0),
        "first_broken_seq": rep.get("first_broken_seq"),
    }
    if not out["valid"] and rep.get("error") is None:
        try:
            from case_engine.opportunity import record_opportunity

            await record_opportunity(
                s.case_id,
                f"Event-chain verification failed: the tamper-evidence chain "
                f"breaks at seq {out['first_broken_seq']}.",
                origin="verify_event_chain",
                classification="defect",
                significance=0.9,
                evidence=[{"first_broken_seq": out["first_broken_seq"]}],
            )
            out["recorded"] = True
        except Exception as exc:
            logger.warning("verify_integrity: opportunity recording failed: %s", exc)
    return out


async def _ks_consolidate(s: Snapshot, mem: dict) -> dict:
    """CI-1C: the ecology chain (consolidation_laws) had no in-loop caller.
    Scheduled here every ~16 events: >=3 similar cards -> pattern, every
    open contradiction -> a curiosity question, >=5 questions on one theme
    across >=3 cases -> a standing interest, resolved outcomes -> lessons.
    Idempotent at every boundary (dedup on card keys), so re-running is a
    no-op, never a duplicate."""
    from case_engine.consolidation_laws import run_consolidation

    res = await run_consolidation(s.case_id)
    mem["consolidated_at_seq"] = s.event_seq
    return {
        "patterns": len(res.get("patterns") or []),
        "curiosity_questions": len(res.get("curiosity") or []),
        "interests": len(res.get("interests") or []),
        "investigations": len(res.get("investigations") or []),
        "lessons": len(res.get("lessons") or []),
    }


async def _ks_generative_observer(s: Snapshot, mem: dict) -> dict:
    """CI-2, the heart: on its own trigger, with the whole project in view,
    ask the LLM an OPEN question no template contains — through a
    DPP-sampled perspective, every observation refereed against code by
    RepoIntel before it counts. Opt-in (ICE_GENERATIVE_OBSERVER=1) and
    budget-bound like every LLM source; silence is a recorded decision."""
    from case_engine.generative_observer import observe_generatively

    rep = await observe_generatively(s.case_id, repo=s.repo, max_observations=5)
    mem["generative_at_seq"] = s.event_seq
    return {
        "status": rep.get("status"),
        "perspective": rep.get("perspective"),
        "observations": rep.get("observations", 0),
        "grounded": rep.get("grounded", 0),
        "speculative": rep.get("speculative", 0),
        "human_decisions": rep.get("human_decisions", 0),
        "admitted_new": rep.get("admitted_new", 0),
    }



async def _ks_problemogenesis(s: Snapshot, mem: dict) -> dict:
    """CI-PG: generate NEW questions from the project's own condition —
    the thing no template contains. Deterministic generators only (the
    LLM arm is the generative_observer KS, separately budget-gated);
    every candidate passes the originality gate and lands in the ONE
    noticing store with its generator named, so the bandit can learn
    which sources produce worthwhile questions."""
    from case_engine.problemogenesis import run_problemogenesis

    rep = await run_problemogenesis(s.case_id, s.repo, llm=False)
    mem["problemogenesis_at_seq"] = s.event_seq
    return {
        "ran": len(rep.get("ran") or []),
        "admitted": rep.get("admitted", 0),
        "suppressed": rep.get("suppressed", 0),
        "by_generator": rep.get("by_generator", {}),
    }


async def _ks_adjudicate(s: Snapshot, mem: dict) -> dict:
    """CI-PG: pay the question debt — challenge open noticings with
    competing explanations (no single-explanation collapse) and bankrupt
    the ancient untested ones with a recorded lesson. Falsified is
    progress; volume never is."""
    from case_engine.problemogenesis import adjudicate_open

    rep = await adjudicate_open(s.case_id)
    mem["adjudicate_at_seq"] = s.event_seq
    return {
        "challenged": rep.get("challenged", 0),
        "bankrupt": rep.get("bankrupt", 0),
        "lessons_graduated": rep.get("lessons_graduated", 0),
    }


async def _ks_consume_feed(s: Snapshot, mem: dict) -> dict:
    """CI-3/CI-4: consume RepoIntel's versioned event feed with a PERSISTED
    cursor (mem["repointel_feed_cursor"]); every missed event is a noticing
    ("the world changed"), never a rebuild-from-scratch. Degrades to
    unavailable (never a crash) when the feed is unreachable."""
    from case_engine.collaboration import _safe_repo_client

    client = _safe_repo_client(s.repo)
    if client is None:
        return {"status": "unavailable", "case_id": s.case_id}
    since = int(mem.get("repointel_feed_cursor") or 0)
    rid = client.resolve_repo_id(s.repo) if (s.repo and hasattr(client, "resolve_repo_id")) else None
    if s.repo and hasattr(client, "resolve_repo_id") and not rid:
        return {"status": "unindexed_repo", "case_id": s.case_id}
    try:
        # off the event loop: a blocking HTTP call here froze ICE (merge review 2026-12-09)
        feed_kw: Dict[str, Any] = {"since": since, "limit": 10}
        if rid:
            feed_kw["repo_id"] = rid
        page = await asyncio.to_thread(client.get_events_since, **feed_kw) or {}
    except Exception as exc:
        logger.warning("consume_feed failed: %s", exc)
        return {"status": "error", "error": str(exc)[:160]}
    if page.get("unavailable"):
        return {"status": "unavailable", "reason": page.get("reason")}
    events = [e for e in (page.get("events") or []) if isinstance(e, dict)]
    batch = events[:10]
    admitted = 0
    for e in batch:
        etype = str(e.get("event_type") or "?")
        seq = e.get("seq")
        try:
            from case_engine.opportunity import record_opportunity

            row = await record_opportunity(
                s.case_id,
                f"RepoIntel {etype} (feed seq {seq}) — the world changed; "
                "affected knowledge may be stale.",
                origin=f"repointel_feed:{etype}",
                classification="opportunity",
                significance=0.3,
                evidence=[e],
                observed_seq=seq,
            )
            if row:
                admitted += 1
        except Exception as exc:
            logger.debug("feed noticing record failed: %s", exc)
    processed_seqs = [int(e["seq"]) for e in batch if e.get("seq") is not None]
    if processed_seqs:
        new_cursor = max(since, max(processed_seqs))
    elif len(events) <= 10:
        new_cursor = int(page.get("next_cursor") or page.get("latest_seq") or since)
    else:
        new_cursor = since
    mem["repointel_feed_cursor"] = int(new_cursor)
    mem["feed_consumed_at_seq"] = s.event_seq
    return {
        "status": "consumed",
        "events": len(events),
        "admitted": admitted,
        "cursor": int(new_cursor),
    }


def _consult_voi_min() -> float:
    """The BASE VOI floor (synchronous, for the KS trigger lambda).

    Precedence: env override > adaptive_params measured value > default
    0.35. The trigger is a cheap synchronous gate, so it uses the base;
    the DYNAMIC RAMP (complexity-scaled exploration license / economy of
    presence) is applied inside _ks_consult_repointel, which runs async
    and can measure complexity. See adaptive_params.ramped_param.
    """
    env = os.getenv("ICE_CONSULT_VOI_MIN")
    if env:
        try:
            return float(env)
        except ValueError:
            pass
    return _adaptive_base("consult_voi_min", 0.35)


_ADAPTIVE_CACHE: dict[str, tuple[float, float]] = {}


def _adaptive_base(key: str, default: float) -> float:
    """Synchronous cached read of a measured param's BASE value.

    The KS triggers cannot await; measured values change rarely (only a
    sweep or a user writes them), so a 60 s cache is safe. Falls back to
    the default whenever the table is missing (degraded mode).
    """
    import time as _time
    now = _time.monotonic()
    cached = _ADAPTIVE_CACHE.get(key)
    if cached and now - cached[1] < 60.0:
        return cached[0]
    val = default
    try:
        import asyncio as _aio

        async def _read() -> float:
            from case_engine.adaptive_params import get_param
            res = await get_param(key)
            return float(res["value"])

        inside_loop = False
        try:
            _aio.get_running_loop()
            # already inside a loop (called from async test/step code):
            # do not poison the 60s cache with the fallback default.
            inside_loop = True
            val = default
        except RuntimeError:
            val = float(_aio.run(_read()))
        if not inside_loop:
            _ADAPTIVE_CACHE[key] = (val, now)
    except Exception:
        val = default
    return val


async def _ramped_consult_voi_min(case_id: str) -> float:
    """The VOI floor WITH the dynamic ramp (async path, executor-side)."""
    env = os.getenv("ICE_CONSULT_VOI_MIN")
    if env:
        try:
            return float(env)
        except ValueError:
            pass
    try:
        from case_engine.adaptive_params import ramped_param
        res = await ramped_param("consult_voi_min", case_id)
        return float(res["value"])
    except Exception:
        return 0.35


def _volume_cap_enabled() -> bool:
    return os.getenv("ICE_VOLUME_CAP_ENABLED", "1").strip().lower() not in ("0", "false", "no", "off")


KNOWLEDGE_SOURCES: list[KS] = [
    KS("extract_claims", 1, True,
       lambda s, m: f"{s.evidence_unextracted} evidence items no claim cites" if s.evidence_unextracted else None,
       _ks_extract_claims),
    KS("check_contradictions", 1, True,
       lambda s, m: f"{s.claims_after_cursor} claims never checked against the others"
       if s.claims_after_cursor and s.claims >= 2 else None,
       _ks_check_contradictions),
    KS("induce_hypotheses", 1, True,
       lambda s, m: (f"{s.claims} claims and no hypothesis explains them" if s.claims >= 2 and not s.hypotheses
                     else f"{s.claims - m.get('induced_at_claims', 0)} new claims since hypotheses last formed"
                     if s.claims >= m.get("induced_at_claims", 0) + 3 else None),
       _ks_induce),
    KS("falsify_leading_hypothesis", 1, True,
       lambda s, m: f"{s.hypotheses} hypotheses never tested against counter-evidence"
       if s.hypotheses and _falsification_enabled() and len(m.get("falsified", [])) < s.hypotheses else None,
       _ks_falsify),
    KS("investigation_cycle", 1, False,
       lambda s, m: "the case changed since the last cycle"
       if (s.hypotheses or s.gaps_open or s.contradictions_active)
       and m.get("ran_at_seq", {}).get("investigation_cycle", -1) < s.event_seq else None,
       _ks_cycle),
    KS("execute_readonly_actions", 3, False,
       lambda s, m: f"{s.actions_approved} approved read-only actions waiting" if s.actions_approved else None,
       _ks_execute_actions),
    KS("research_open_gap", 2, True,
       lambda s, m: f"{s.gaps_open} open information gaps"
       if s.gaps_open > len(set(m.get("researched_gaps", []))) else None,
       _ks_research_gap),
    KS("form_goals", 2, False,
       lambda s, m: (None if not s.repo or s.goals >= 12 else
                     "the case has no goals yet" if not s.goals else
                     "RepoIntel re-indexed the code since goals were last reviewed"
                     if (_repo_indexed_at(s.repo) or "") > (m.get("goals_formed_for_index") or "") else None),
       _ks_form_goals),
    KS("check_goal_maturity", 1, False,
       lambda s, m: f"{s.goals_unchecked_24h} goals not checked against the code for 24 h"
       if s.repo and s.goals_unchecked_24h and (_repo_indexed_at(s.repo) or "") != (m.get("maturity_at_index") or "") else None,
       _ks_check_maturity),
    KS("commonsense_probe", 2, True,
       lambda s, m: "ask practical 'what happens when...' workflow questions against charter & code"
       if s.repo and ((_repo_indexed_at(s.repo) or "") > (m.get("commonsense_probed_at_index") or "")
                      or m.get("commonsense_probed_at_seq", -1) + 8 <= s.event_seq) else None,
       _ks_commonsense_probe),
    KS("proactive_inquiry", 2, True,
       lambda s, m: "interview the project's intent for open slots (works before any repo)"
       if m.get("inquiry_probed_at_seq", -1) + 24 <= s.event_seq else None,
       _ks_proactive_inquiry),
    KS("decompose_vague_goal", 2, True,
       lambda s, m: f"{s.goals_vague} goals still vague (clarity 1)"
       if s.goals_vague > len(set(m.get("decomposed", []))) else None,
       _ks_decompose),
    KS("check_predictions", 1, True,
       lambda s, m: f"{s.predictions_open} open predictions and {s.claims - m.get('predictions_checked_at_claims', 0)} "
                    "claims they were never checked against"
       if s.predictions_open and s.claims > m.get("predictions_checked_at_claims", 0) else None,
       _ks_check_predictions),
    KS("causal_links_from_timeline", 1, True,
       lambda s, m: "events since the causal graph was last built"
       if s.hypotheses and m.get("causal_at_seq", -1) < s.event_seq and s.event_seq >= 10 else None,
       _ks_causal),
    KS("consult_repointel", 1, True,
       lambda s, m: f"high-VOI code check (voi={estimate_consult_voi(s, m):.2f})"
       if s.repo and estimate_consult_voi(s, m) >= _consult_voi_min() and m.get("consulted_at_seq", -1) < s.event_seq else None,
       _ks_consult_repointel),
    KS("self_examine", 1, False,
       lambda s, m: "verify leading hypothesis and code assumptions against external referee"
       if (s.hypotheses > 0 or (s.repo and s.gaps_open > 0)) and m.get("self_examined_at_seq", -1) < s.event_seq else None,
       _ks_self_examine),
    KS("observe_architecture", 2, False,
       lambda s, m: "rebuild the project Atlas and raise architectural questions"
       if (os.getenv("ICE_OBSERVER_AUTOPILOT", "0").strip().lower() in ("1", "true", "yes", "on")
           and (s.evidence > 0 or s.claims > 0)
           and m.get("observed_at_seq", -1) + 12 <= s.event_seq) else None,
       _ks_observe_architecture),
    KS("diagnose", 1, False,
       lambda s, m: "localize any first trajectory invariant failure"
       if (s.hypotheses > 0 or s.contradictions_active > 0) and m.get("diagnosed_at_seq", -1) < s.event_seq else None,
       _ks_diagnose),
    KS("verify_integrity", 1, False,
       lambda s, m: "re-verify the case event hash chain (tamper evidence)"
       if m.get("verified_at_seq", -1) + 24 <= s.event_seq else None,
       _ks_verify_integrity),
    KS("consolidate", 2, False,
       lambda s, m: "run the ecology laws (patterns, curiosity questions, interests, lessons) over recent knowledge"
       if m.get("consolidated_at_seq", -1) + 16 <= s.event_seq else None,
       _ks_consolidate),
    KS("consume_feed", 1, False,
       lambda s, m: "consume RepoIntel's event feed since our persisted cursor"
       if s.repo and m.get("feed_consumed_at_seq", -1) + 20 <= s.event_seq else None,
       _ks_consume_feed),
    KS("generative_observer", 2, True,
       lambda s, m: "ask an open question about the whole project through a sampled perspective"
       if (os.getenv("ICE_GENERATIVE_OBSERVER", "0").strip().lower() in ("1", "true", "yes", "on")
           and s.repo
           and m.get("generative_at_seq", -1) + 12 <= s.event_seq) else None,
       _ks_generative_observer),
    KS("problemogenesis", 2, False,
       lambda s, m: "generate new questions from the project's own condition "
       "(discrepancies, worst calibration, counterfactuals, unused donors)"
       if m.get("problemogenesis_at_seq", -1) + 30 <= s.event_seq else None,
       _ks_problemogenesis),
    KS("adjudicate", 1, False,
       lambda s, m: "pay the question debt: challenge and adjudicate open noticings"
       if m.get("adjudicate_at_seq", -1) + 18 <= s.event_seq else None,
       _ks_adjudicate),
]
# Stalled-goal discovery already runs on its own inside sync_maturity_from_code (goals.py,
# auto_discovery_decision), so check_goal_maturity reaches it without a separate KS.


from contextlib import contextmanager


@contextmanager
def _state_file_lock():
    """Best-effort inter-process lock around STATE_PATH so multi-worker API
    processes do not overwrite each other's Beta stats or journal."""
    lock_path = STATE_PATH.with_suffix(".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fh = open(lock_path, "a+", encoding="utf-8")
    locked = False
    try:
        try:
            if os.name == "nt":
                import msvcrt

                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_LOCK, 1)
            else:
                import fcntl

                fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
            locked = True
        except OSError:
            pass
        yield
    finally:
        if locked:
            try:
                if os.name == "nt":
                    import msvcrt

                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
        fh.close()


# --------------------------------------------------------------------------- memory
def _load() -> dict:
    import json
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"stats": {}, "cases": {}, "journal": []}


def _save(state: dict) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    state["journal"] = state["journal"][-JOURNAL_MAX:]
    write_json(STATE_PATH, state, indent=1, default=str)


def _merge_and_save(case_id: str, mem: dict, key: str, r: float, credited: list, entry: dict) -> None:
    """Reload latest disk state under file lock, merge our step's updates, and write atomically."""
    with _state_file_lock():
        fresh = _load()
        fresh_cases = fresh.setdefault("cases", {})
        fresh_cases[case_id] = mem
        fresh_stats = fresh.setdefault("stats", {})
        a, b = fresh_stats.get(key, [1.0, 1.0])
        fresh_stats[key] = [a + r, b + (1.0 - r)]
        for cr in credited:
            src = cr.get("source_key")
            rc = cr.get("reward", 0.0)
            if src:
                a2, b2 = fresh_stats.get(src, [1.0, 1.0])
                fresh_stats[src] = [a2 + rc, b2 + (1.0 - rc)]
        fresh.setdefault("journal", []).append(entry)
        _save(fresh)


def reward(progress_events: float, maturity_gain: int, llm_calls: int, useful_outcomes: float = 0.0) -> float:
    """Usefulness-weighted progress per unit of cost, squashed to [0, 1]."""
    gain = float(progress_events) + 2.0 * maturity_gain + float(useful_outcomes)
    return 1.0 - math.exp(-gain / (1.0 + llm_calls))


def weighted_progress(events: dict[str, int]) -> float:
    """Weight epistemic resolutions higher than raw extraction volume (capped when enabled)."""
    cap_on = _volume_cap_enabled()
    total = 0.0
    for e, n in events.items():
        if e not in PROGRESS_EVENTS:
            continue
        contrib = n * PROGRESS_EVENT_WEIGHTS.get(e, 0.0)
        cap = _VOLUME_EVENT_CAPS.get(e) if cap_on else None
        if cap is not None:
            contrib = min(contrib, cap)
        total += contrib
    return total


# --------------------------------------------------------------------------- scheduler
def _candidates(
    snaps: list[Snapshot],
    state: dict,
    autonomy: int,
    llm_left: int,
    focus: Optional[str] = None,
) -> list[dict]:
    now = datetime.now(timezone.utc)
    out = []
    for s in snaps:
        mem = state["cases"].setdefault(s.case_id, {})
        seen = mem.get("visited_at")
        hours = (now - datetime.fromisoformat(seen)).total_seconds() / 3600 if seen else 48.0
        staleness = 1.0 + min(hours / 24.0, 2.0)
        for ks in KNOWLEDGE_SOURCES:
            if focus and ks.name != focus:
                continue
            # Merge 2026-12-09: mechanisms new in that merge stay off until
            # ICE_EXPERIMENTAL turns them on (case_engine/experimental.py).
            # An explicit focus (someone asked for exactly this one) runs it.
            if not focus and not _experimental_ok(ks.name):
                continue
            if autonomy < ks.min_autonomy or (ks.uses_llm and llm_left <= 0):
                continue
            if not focus and mem.get("asleep", {}).get(ks.name, -1) >= s.event_seq:
                continue
            key_chk = f"{ks.name}|{s.case_type}"
            a_chk, b_chk = state.get("stats", {}).get(key_chk, [1.0, 1.0])
            runs_chk = (a_chk + b_chk) - 2.0
            if not focus and runs_chk >= 20 and (a_chk / (a_chk + b_chk)) <= 0.05:
                continue
            why = ks.trigger(s, mem)
            if not why:
                continue
            a, b = state["stats"].get(f"{ks.name}|{s.case_type}", [1.0, 1.0])
            theta = random.betavariate(a, b)
            out.append({"case": s, "ks": ks, "why": why, "score": theta * staleness,
                        "factors": {"thompson_sample": round(theta, 3), "beta": [round(a, 2), round(b, 2)],
                                    "staleness": round(staleness, 2)}})
    return sorted(out, key=lambda c: -c["score"])


async def _active_cases() -> list[str]:
    pool = await get_pool()
    if pool is None:
        return []
    only = [c.strip() for c in os.getenv("ICE_AUTOPILOT_CASES", "").split(",") if c.strip()]
    async with pool.acquire() as conn:
        rows = await conn.fetch("SELECT case_id, title FROM cases WHERE status NOT IN ('resolved', 'abandoned')")
    return [r["case_id"] for r in rows
            if (not only or r["case_id"] in only) and not any(t in r["title"].lower() for t in SKIP_TITLES)]


async def step(case_ids: Optional[list[str]] = None, focus: Optional[str] = None,
               explore: bool = False, run_id: Optional[str] = None) -> dict:
    """Observe every active case, pick the most promising (case, mechanism), run it, learn from it.

    ``explore`` picks at random among the five best candidates instead of the best one (the
    dashboard's "Surprise me"); learning is unchanged because every run is credited the same way.
    """
    from case_engine.action import get_autonomy_level
    autonomy = get_autonomy_level()
    if autonomy < 1:
        return {"status": "off", "reason": "AUTONOMY_LEVEL is 0"}
    async with _get_step_lock():
        return await _step_unlocked(case_ids=case_ids, focus=focus, autonomy=autonomy, explore=explore,
                                    run_id=run_id)


async def _step_unlocked(case_ids: Optional[list[str]], focus: Optional[str], autonomy: int,
                         explore: bool = False, run_id: Optional[str] = None) -> dict:
    from case_engine import run_trace
    tr, token = run_trace.begin("autopilot step")
    tr["run_id"] = run_id  # set for runs started from the dashboard, None for the background loop
    _keep_run(tr)
    _LIVE["trace"] = tr
    try:
        out = await _step_traced(case_ids, focus, autonomy, explore, run_trace)
    except Exception as exc:
        run_trace.note(f"Stopped: {type(exc).__name__}: {exc}"[:200], kind="warn")
        raise
    finally:
        run_trace.end(token, tr)
    tr["outcome"] = {k: out.get(k) for k in ("status", "reason", "case", "title", "mechanism", "reward", "why",
                                              "events", "maturity_gain", "llm_calls", "seconds", "error")}
    return out


_PLAIN = {
    "execute_readonly_actions": "run the read-only steps you already approved", "investigation_cycle": "run an investigation cycle",
    "falsify_leading_hypothesis": "try to disprove the leading explanation", "form_goals": "propose goals",
    "check_goal_maturity": "check goals against the code", "extract_claims": "pull claims out of new evidence",
    "induce_hypotheses": "propose explanations", "consult_repointel": "ask RepoIntel about the code",
    "check_contradictions": "look for contradictions", "check_predictions": "check earlier predictions",
    "research_open_gap": "research an open question", "commonsense_probe": "sanity-check the leading explanation",
    "proactive_inquiry": "interview the project for missing intent (pre-repo)",
    "decompose_vague_goal": "split a vague goal into smaller ones", "causal_links_from_timeline": "learn cause-and-effect links from the timeline",
    "self_examine": "review its own recent work", "diagnose": "diagnose why the investigation is stuck",
}


def _plain(mechanism: str) -> str:
    """'check goals against the code' for the run log; the raw name when there is no wording yet."""
    return _PLAIN.get(mechanism, mechanism.replace("_", " "))


def _events_text(events: dict, maturity_gain: int) -> str:
    """'3 new pieces of evidence, 2 claims' from the case's event counts, for the run log."""
    words = {"evidence_ingested": ("piece of evidence", "pieces of evidence"), "claim_extracted": ("claim", "claims"),
             "hypothesis_created": ("new explanation", "new explanations"),
             "hypothesis_scored": ("explanation re-scored", "explanations re-scored"),
             "contradiction_detected": ("contradiction found", "contradictions found"),
             "contradiction_resolved": ("contradiction resolved", "contradictions resolved"),
             "gap_identified": ("open question", "open questions"), "gap_resolved": ("question answered", "questions answered"),
             "action_proposed": ("step proposed", "steps proposed"), "action_executed": ("approved step carried out", "approved steps carried out"),
             "goal_created": ("goal", "goals"), "hypothesis_prediction_resolved": ("prediction checked", "predictions checked")}
    parts = [f"{n} {words[e][0] if n == 1 else words[e][1]}" for e, n in (events or {}).items() if n and e in words]
    if maturity_gain:
        parts.append(f"goal maturity +{maturity_gain}")
    return ", ".join(parts)


async def _step_traced(case_ids, focus, autonomy, explore, run_trace) -> dict:
    with _state_file_lock():
        state = _load()
    midnight = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    llm_left = LLM_BUDGET_PER_DAY - await _llm_calls_since(midnight)
    snaps = []
    for cid in case_ids or await _active_cases():
        s = await snapshot(cid, state["cases"].get(cid, {}).get("claim_cursor"))
        if s is not None:
            snaps.append(s)
    run_trace.note(f"Looked at {len(snaps)} open {'case' if len(snaps) == 1 else 'cases'}"
                   + (f" ({llm_left} language-model calls left today)" if llm_left > 0 else
                      " (today's language-model budget is used up, so only mechanisms without a model can run)"))
    cands = _candidates(snaps, state, autonomy, llm_left, focus=focus)
    if not cands:
        run_trace.note("Nothing to do: no mechanism can add anything to these cases right now", kind="result")
        return {"status": "idle", "reason": "no mechanism can add anything to any case right now",
                "cases": len(snaps), "llm_left_today": llm_left}
    c = random.choice(cands[:5]) if explore else cands[0]
    others = [x for x in cands[:4] if x is not c][:3]
    run_trace.note(f"Chose to {_plain(c['ks'].name)} on “{c['case'].title}”, because: {c['why']}", kind="step",
                   mechanism=c["ks"].name)
    if others:
        run_trace.note("Also considered: " + "; ".join(f"{_plain(x['ks'].name)} on “{x['case'].title}”" for x in others))
    s, ks, mem = c["case"], c["ks"], state["cases"][c["case"].case_id]
    try:
        if LLM_BUDGET_PER_DAY > 0 and llm_left is not None:
            used_frac = 1.0 - (llm_left / float(LLM_BUDGET_PER_DAY))
            if used_frac >= 0.8:
                from case_engine.common_sense import raise_budget_tradeoff_question

                await raise_budget_tradeoff_question(
                    s.case_id, used_frac, next_step=ks.name
                )
    except Exception:
        pass
    t0, started = time.monotonic(), datetime.now(timezone.utc)
    _LIVE["running"] = {"at": started.isoformat(timespec="seconds"), "case": s.case_id, "title": s.title,
                        "mechanism": ks.name, "why": c["why"]}
    try:
        detail = await ks.run(s, mem)
        error = None
    except Exception as exc:  # a failing mechanism is a measured outcome, not a crash
        detail, error = {}, f"{type(exc).__name__}: {exc}"[:300]
        logger.warning("autopilot %s on %s failed: %s", ks.name, s.case_id, error)
    finally:
        _LIVE["running"] = None
    events = await _progress_since(s.case_id, s.event_seq)
    after = await snapshot(s.case_id, mem.get("claim_cursor"))
    progress = sum(n for e, n in events.items() if e in PROGRESS_EVENTS)
    weighted = weighted_progress(events)
    sc = (detail or {}).get("state_changes") or {}
    useful = (
        1.5 * int(bool(sc.get("resolved_gap_id")))
        + 1.0 * int(bool(sc.get("action_id")))
        + 1.5 * float(events.get("hypothesis_prediction_resolved", 0))
        + 1.0 * float(events.get("contradiction_resolved", 0))
    )
    maturity_gain = max(0, (after.maturity_sum if after else 0) - s.maturity_sum)
    if (detail or {}).get("progress") == "baseline":
        maturity_gain = 0  # a goal's first assessment is a measurement, not a rise
    llm_calls = await _llm_calls_since(started, s.case_id)
    r = 0.0 if error else reward(weighted, maturity_gain, llm_calls, useful_outcomes=useful)
    if error:
        run_trace.note(f"The mechanism failed: {error}", kind="warn")
    changed = _events_text(events, maturity_gain)
    run_trace.note(f"Result: {changed}" if changed else "Result: nothing new this time (ICE learns from that too)",
                   kind="result")
    run_trace.note(f"Learned: this kind of step scored {r:.2f} of 1 here, so ICE will "
                   f"{'pick it more' if r >= 0.5 else 'pick it less'} often on {s.case_type} cases", kind="step")
    key = f"{ks.name}|{s.case_type}"
    # Delayed credit (an eligibility trace): planning mechanisms (falsification, the cycle) only
    # propose actions, so they earn nothing when they run. Remember which mechanism proposed each
    # action; when the action is executed and yields evidence, credit the proposer as well.
    origins = mem.setdefault("action_origin", {})
    for aid in await _actions_created_since(s.case_id, started):
        origins[aid] = key
    credited = []
    for aid, n_ev in ((detail or {}).get("evidence_by_action") or {}).items():
        src = origins.pop(aid, None)
        if src and src != key:
            # Same weights and volume cap as direct progress: raw evidence count is volume, not
            # quality. Uncapped, 6 search hits earned 0.998 and made falsification win 175 runs
            # on generic, inapplicable checks (live, 2026-12-04).
            rc = reward(weighted_progress({"evidence_ingested": n_ev}), 0, 0)
            credited.append({"to": src, "source_key": src, "reward": round(rc, 3)})
    if len(origins) > 500:
        mem["action_origin"] = dict(list(origins.items())[-500:])
    # Sleep only when nothing changed AND the mechanism consumed nothing from its queue: scanning
    # claims that hold no contradiction is real work, and the next claims still need scanning.
    if progress == 0 and maturity_gain == 0 and not (detail or {}).get("consumed"):
        mem.setdefault("asleep", {})[ks.name] = after.event_seq if after else s.event_seq
    mem.setdefault("ran_at_seq", {})[ks.name] = after.event_seq if after else s.event_seq
    mem["visited_at"] = datetime.now(timezone.utc).isoformat()
    entry = {"at": started.isoformat(timespec="seconds"), "case": s.case_id, "title": s.title,
             "mechanism": ks.name, "why": c["why"], "score": round(c["score"], 3), "factors": c["factors"],
             "result": detail, "error": error, "events": events, "maturity_gain": maturity_gain,
             "llm_calls": llm_calls, "reward": round(r, 3),
             "delayed_credit": [{"to": x["to"], "reward": x["reward"]} for x in credited],
             "seconds": round(time.monotonic() - t0, 1)}
    _merge_and_save(s.case_id, mem, key, r, credited, entry)
    try:
        from case_engine.outcome_ledger import record_outcome_pg

        outcome_label = "hurt" if error else ("helped" if r >= 0.3 else "neutral")
        await record_outcome_pg(
            mechanism=ks.name,
            case_id=s.case_id,
            target_key=key,
            outcome=outcome_label,
            delta=r,
            cost=llm_calls,
            metadata={"progress": progress, "maturity_gain": maturity_gain},
            need=c.get("why"),
            source=f"autopilot:{ks.name}",
            result_ref=detail[:120] if detail else None,
        )
    except Exception as exc:
        logger.debug("outcome_ledger record failed: %s", exc)
    logger.info("autopilot: %s on %s (%s) -> reward %.2f", ks.name, s.title, c["why"], r)
    return {"status": "ran", **entry, "alternatives": [
        {"case": x["case"].title, "mechanism": x["ks"].name, "score": round(x["score"], 3)} for x in cands[1:6]]}


# What the background loop is doing right now, for the dashboard's Activity page. Process-local and
# not persisted: it describes this API process, not the learned state in the state file.
_LIVE: dict = {"running": None, "paused": False, "loop": False, "next_run_at": None, "interval_s": None,
               "idle_s": None, "trace": None, "queued": None}
_BACKGROUND: set = set()  # strong references to runs started from the dashboard


def _keep_run(tr: dict) -> None:
    """Keep the last few dashboard-started traces by run_id, so the page that started a run can
    still show it after the background loop has moved on to its next step."""
    if not tr.get("run_id"):
        return
    runs = _LIVE.setdefault("runs", {})
    runs[tr["run_id"]] = tr
    for k in list(runs)[:-5]:
        runs.pop(k, None)


def start_run(case_ids: Optional[list[str]] = None, focus: Optional[str] = None, explore: bool = False,
              discover_problem: Optional[str] = None, repo: Optional[str] = None) -> dict:
    """Start one run in the background and return at once; the dashboard follows it via live().

    A step waits for any step already running (same lock as the loop). ``discover_problem`` runs
    cross-domain discovery for the case instead of an autopilot step (it takes 1-2 minutes)."""
    if _LIVE.get("queued"):
        return {"started": False, "reason": "a run started from the dashboard is already waiting or running"}
    label = "discovery" if discover_problem else ("surprise" if explore else "step")
    run_id = f"run_{int(time.time() * 1000)}"
    _LIVE["queued"] = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "kind": label, "run_id": run_id}

    async def _go():
        try:
            if discover_problem:
                await _discover_traced(discover_problem, (case_ids or [None])[0], repo, run_id)
            else:
                await step(case_ids=case_ids, focus=focus, explore=explore, run_id=run_id)
        except Exception as exc:  # the trace already says what failed
            logger.warning("dashboard run failed: %s", exc)
        finally:
            _LIVE["queued"] = None

    task = asyncio.get_running_loop().create_task(_go())
    _BACKGROUND.add(task)
    task.add_done_callback(_BACKGROUND.discard)
    return {"started": True, "kind": label, "run_id": run_id}


async def _discover_traced(problem: str, case_id: Optional[str], repo: Optional[str],
                           run_id: Optional[str] = None) -> dict:
    from case_engine import run_trace
    from case_engine.discovery import discover
    tr, token = run_trace.begin("discovery")
    tr["run_id"] = run_id
    _keep_run(tr)
    _LIVE["trace"] = tr
    _LIVE["running"] = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "case": case_id,
                        "title": repo or case_id or "", "mechanism": "discover",
                        "why": "you asked for ideas from other fields"}
    try:
        run_trace.note(f"Restating the problem without jargon: “{problem[:120]}”")
        out = await discover(problem, case_id=case_id, repo=repo)
        cards = out.get("cards") or []
        if out.get("error"):
            run_trace.note(f"Discovery stopped: {out['error']}", kind="warn")
        run_trace.note(f"Result: {len(cards)} mechanism {'card' if len(cards) == 1 else 'cards'}"
                       + (f" from {', '.join(sorted({c.get('field', '?') for c in cards})[:4])}" if cards else ""),
                       kind="result")
        tr["outcome"] = {"status": "ran", "mechanism": "discover", "cards": len(cards), "case": case_id,
                         "error": out.get("error")}
        return out
    finally:
        _LIVE["running"] = None
        run_trace.end(token, tr)


def set_paused(paused: bool) -> dict:
    """Pause or resume the background loop (a step already running finishes first)."""
    _LIVE["paused"] = bool(paused)
    logger.info("autopilot %s", "paused" if paused else "resumed")
    return live()


def live() -> dict:
    out = dict(_LIVE)
    tr = out.get("trace")
    if tr:  # a copy, so a reader never sees the list change mid-serialisation
        out["trace"] = {**tr, "steps": list(tr.get("steps", []))}
    out["runs"] = {k: {**v, "steps": list(v.get("steps", []))} for k, v in (_LIVE.get("runs") or {}).items()}
    return out


def status() -> dict:
    state = _load()
    stats = sorted(({"mechanism": k.split("|")[0], "case_type": k.split("|")[1], "runs": round(a + b - 2),
                     "mean_reward": round(a / (a + b), 3)} for k, (a, b) in state["stats"].items()),
                   key=lambda x: -x["mean_reward"])
    return {"stats": stats, "recent": state["journal"][-20:][::-1], "live": live()}


# --------------------------------------------------------------------------- background loop
class Autopilot:
    """Runs step() forever in the API process; one step at a time, sleeping when idle."""

    def __init__(self, interval_s: float = float(os.getenv("ICE_AUTOPILOT_INTERVAL", "45")),
                 idle_s: float = float(os.getenv("ICE_AUTOPILOT_IDLE", "600"))) -> None:
        self.interval_s, self.idle_s = interval_s, idle_s
        self._task: Optional[asyncio.Task] = None
        self._stop = asyncio.Event()

    def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._run(), name="ice-autopilot")

    async def stop(self) -> None:
        self._stop.set()
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass

    async def _run(self) -> None:
        delay = float(os.getenv("ICE_AUTOPILOT_START_DELAY", "30"))
        _LIVE.update(loop=True, interval_s=self.interval_s, idle_s=self.idle_s,
                     next_run_at=(datetime.now(timezone.utc) + timedelta(seconds=delay)).isoformat(timespec="seconds"))
        await asyncio.sleep(delay)
        while not self._stop.is_set():
            if _LIVE["paused"]:
                wait = 5.0  # re-check soon so "resume" takes effect within seconds
            else:
                try:
                    out = await step()
                    wait = self.interval_s if out.get("status") == "ran" else self.idle_s
                except Exception as exc:
                    logger.warning("autopilot step failed: %s", exc)
                    wait = self.idle_s
            _LIVE["next_run_at"] = (None if _LIVE["paused"] else
                                    (datetime.now(timezone.utc) + timedelta(seconds=wait)).isoformat(timespec="seconds"))
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=wait)
            except asyncio.TimeoutError:
                pass
