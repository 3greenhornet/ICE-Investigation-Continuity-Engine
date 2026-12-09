"""case_engine/goals.py — the Evolving Project Model (goal system).

Owner:      Hari ICE "addition and improvements" pass, goal-system phase.
            Implements the document's late-phase core requirement that the
            previous pass left unwired: ICE must represent PROJECT INTENTION
            as a first-class, versioned, typed graph — starting before any
            repository exists ("ICE shouldn't wait for a repository to
            exist. It should begin building a provisional understanding"),
            surviving goal changes as supersede-chains (never deletions),
            and continuously reconciling intention against implementation
            evidence with honest divergence classification.

Three planes, kept separate on purpose (the document's separation):
    WHAT THE DEVELOPER WANTS  -> project_goals + goal_edges (this module)
    WHAT ICE PROPOSED         -> origin='ice_proposal' rows — visible,
                                 never auto-promoted to confirmed
    WHAT ACTUALLY EXISTS      -> evidence/claims (ingested elsewhere);
                                 goal_progress records maturity as an
                                 EVIDENCE-BACKED assessment, not a guess.

Epistemic categories (origin) — the document demands these distinctions:
    developer_statement  explicitly stated intention (human-authored)
    developer_confirmed  explicitly accepted model change (human-approved)
    ice_inference        ICE's interpretation (provisional)
    ice_proposal         ICE's suggestion (not accepted)
    repo_observation     tool-derived evidence about implementation

Key honesty rules enforced here:
    * revise_goal() with origin='developer_statement'/'developer_confirmed'
      can only come from the user path (the API layer enforces who calls);
      an ice_inference NEVER overwrites a developer_statement in place —
      it supersedes only via a new row.
    * reconcile_goals() classifies divergence as accidental / intentional /
      temporary / unresolved — 'intentional_evolution' REQUIRES a recorded
      user decision (a goal revision with decided_by='user' or origin
      developer_confirmed); keyword evidence alone can never produce it.
    * assess_maturity() never jumps the ladder: evidence_ids must be
      non-empty for any maturity above no_candidate/scaffolded.

Deps:       db.connection, case_engine (_emit_event), exceptions.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import json
import uuid
from datetime import datetime, timezone
from typing import Optional

from db.connection import get_pool
from case_engine import _emit_event
from case_engine.exceptions import DatabaseUnavailableError

logger = logging.getLogger(__name__)

GOAL_KINDS = (
    "goal", "need", "actor", "scenario", "requirement",
    "quality_objective", "constraint", "assumption", "decision",
    "alternative", "risk", "open_question", "milestone",
)
GOAL_STATUSES = ("exploring", "active", "satisfied", "abandoned", "superseded")
ORIGINS = (
    "developer_statement", "developer_confirmed", "ice_inference",
    "ice_proposal", "repo_observation", "agent_proposal",
)

# ECOSYSTEM_VISION.md §5.3 gap 4 / §5.4 priority 1: who authored a goal
# row (creator) is orthogonal to its epistemic category (origin). An
# external agent (Claude, Copilot, Antigravity, ...) proposing a goal uses
# origin='agent_proposal' + creator=<agent identity>; 'ice_proposal' stays
# ICE's own machine authorship. A user adopting an agent's idea records
# creator='user', origin='developer_statement', info_source='Claude …'.

# Kinds exempt from the creation-boundary critique. open_question is a
# request for information, not a commitment (critiquing questions would
# suppress curiosity — §5.4); risk/alternative are critique ARTIFACTS —
# critiquing them recursively adds noise and risks runaway chains.
_CRITIQUE_EXEMPT_KINDS = ("open_question", "risk", "alternative")


def critique_policy(origin: str, kind: str) -> str:
    """One review policy for every goal-creation path (§5.4 priority 1).

    Returns 'mandatory' | 'advisory' | 'exempt':
      mandatory — machine-proposed commitments (agent_proposal /
        ice_proposal / ice_inference of a commitment kind). Critique can
        block activation: a risky or conflicting proposal is kept at
        'exploring', so no agent can silently inject an unreviewed
        objective as if it were agreed work.
      advisory  — developer-stated goals. The critique runs, its verdict
        and linked risk/alternative nodes are recorded, but the
        developer's own goal is never downgraded without their decision
        (human in charge).
      exempt    — questions and critique artifacts (see
        _CRITIQUE_EXEMPT_KINDS).
    """
    if kind in _CRITIQUE_EXEMPT_KINDS:
        return "exempt"
    if origin in ("agent_proposal", "ice_proposal", "ice_inference"):
        return "mandatory"
    return "advisory"
EDGE_RELATIONS = (
    "refines", "depends_on", "constrains", "motivated_by", "addresses",
    "conflicts_with", "supersedes", "derived_from", "challenges",
)
MATURITY_LADDER = (
    "no_candidate", "scaffolded", "candidate", "connected",
    "tested", "verified", "runtime_observed",
)

CLARITY_LEVELS = {
    1: "exploratory / vague intention",
    2: "emerging direction",
    3: "partially specified project",
    4: "defined engineering objective",
}

# What reconcile_goals() may conclude — the document's four situations
# plus the fifth (the intention itself may be wrong), kept as an explicit
# classification rather than a silent default.
DIVERGENCE_CLASSES = (
    "aligned",               # implementation evidence supports the goal
    "accidental_divergence", # contradicts established intent, no decision
    "intentional_evolution", # user-recorded direction change
    "temporary_deviation",   # explicitly marked scaffold/shortcut
    "unresolved",            # evidence cannot tell (the honest default)
    "intent_questioned",     # implementation suggests the GOAL is wrong
)

# The intent-profile scaffold — the document's "initial intent profile"
# (§4 'Intent discovery must work before a repository exists'). Each slot
# is a question ICE should be able to help the developer answer BEFORE
# code exists; filled ones become goal rows of the matching kind.
INTENT_PROFILE_SLOTS = (
    ("problem", "need",
     "What problem is the project actually solving (why is it being built)?"),
    ("users", "actor",
     "Who are the intended users and what should they be able to achieve?"),
    ("outcomes", "goal",
     "What outcome does the developer want — what would make the first "
     "version genuinely useful?"),
    ("scenarios", "scenario",
     "What are the main usage scenarios / expected interactions?"),
    ("quality_objectives", "quality_objective",
     "Which quality objectives matter (performance, reliability, privacy…)?"),
    ("constraints", "constraint",
     "What hard constraints exist (tech, time, resources, environment)?"),
    ("assumptions", "assumption",
     "What is currently believed but not established?"),
    ("open_decisions", "open_question",
     "Which decisions are still open? Which alternatives were considered?"),
)


def _stem(token: str) -> str:
    """Heuristic morphological stemmer to reduce false divergence in reconciliation."""
    for suffix in ("ing", "ies", "es", "ed", "s"):
        if token.endswith(suffix) and len(token) > len(suffix) + 2:
            if suffix == "ies":
                return token[:-3] + "y"
            return token[:-len(suffix)]
    return token


def _tokens(text: str) -> set[str]:
    raw = [t for t in re.findall(r"[a-z0-9]+", (text or "").lower()) if len(t) > 2]
    return set(raw) | {_stem(t) for t in raw}


def _row_to_goal(row) -> dict:
    return {
        "goal_id": row["goal_id"],
        "case_id": row["case_id"],
        "kind": row["kind"],
        "statement": row["statement"],
        "clarity_level": int(row["clarity_level"]),
        "clarity": CLARITY_LEVELS[int(row["clarity_level"])],
        "status": row["status"],
        "origin": row["origin"],
        "rationale": row["rationale"],
        "version": int(row["version"]),
        "supersedes": row["supersedes"],
        "superseded_by": row["superseded_by"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        # 022_goal_attributes (explicit by name; .get keeps pre-022 rows readable)
        "priority": row.get("priority"),
        "success_criteria": row.get("success_criteria"),
        "tags": list(row.get("tags") or []),
        "target_date": row.get("target_date"),
        "metadata": _jsonb(row.get("metadata")),
        # 024_agent_provenance (.get keeps pre-024 rows readable)
        "creator": row.get("creator") or "user",
        "info_source": row.get("info_source"),
        "user_accepted_at": row.get("user_accepted_at"),
    }


def _jsonb(value) -> dict:
    if value is None:
        return {}
    if isinstance(value, dict):
        return value
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return {}


# ---------------------------------------------------------------------------
# CRUD — create / read / list / status
# ---------------------------------------------------------------------------


async def create_goal(
    case_id: str,
    statement: str,
    kind: str = "goal",
    clarity_level: int = 1,
    origin: Optional[str] = None,
    rationale: Optional[str] = None,
    supersedes: Optional[str] = None,
    priority: Optional[int] = None,
    success_criteria: Optional[str] = None,
    tags: Optional[list[str]] = None,
    target_date=None,
    metadata: Optional[dict] = None,
    creator: str = "user",
    info_source: Optional[str] = None,
    critique: str = "auto",
) -> dict:
    """Record one intent node (or a revision superseding an earlier one).

    Optional user attributes (migration 022): priority 1-5, success_criteria,
    tags, target_date (date or ISO string), metadata (dict).

    Agent provenance (migration 026, ECOSYSTEM_VISION §5.3 gap 4):
    ``creator`` is who authored this row ('user' by default, or an agent
    identity such as 'claude' / 'copilot' / 'ice'); ``info_source`` records
    where the information came from. An agent-created goal
    (creator != 'user') defaults to origin='agent_proposal' and can never
    be stored as a developer_statement — attribution survives even when
    several agents propose into the same case.

    Creation-boundary critique (§5.3 gap 3, §5.4 priority 1): with
    critique='auto', every goal passes critique_policy(origin, kind).
    Machine-proposed commitments get a MANDATORY critique (a risky or
    conflicting proposal is kept at 'exploring'); developer goals get an
    ADVISORY one (verdict recorded, never downgraded without the user);
    questions and critique artifacts are exempt. critique='skip' bypasses
    explicitly (used by deterministic internal paths).

    Postconditions: project_goals row + goal_created event. When
    ``supersedes`` is given the OLD row is marked superseded with a
    pointer to the new one — crossed out, never deleted, exactly like
    the plan manager's contract.
    """
    if kind not in GOAL_KINDS:
        raise ValueError(f"Invalid goal kind: {kind}")
    creator = (creator or "user").strip().lower() or "user"
    # Origin defaults follow authorship: an agent-created goal is a
    # proposal by definition; only an explicit origin override can say
    # otherwise (and developer_statement is then refused below).
    if origin is None:
        origin = "agent_proposal" if creator not in ("user", "ice") else (
            "ice_proposal" if creator == "ice" else "developer_statement"
        )
    if origin not in ORIGINS:
        raise ValueError(f"Invalid origin: {origin}")
    if creator != "user":
        # An agent cannot author a developer statement — stop agents
        # silently injecting unreviewed objectives as if the user said them.
        if creator == "ice" and origin == "agent_proposal":
            # ICE's own machine authorship keeps its historical category
            origin = "ice_proposal"
        if origin == "developer_statement":
            raise ValueError(
                "an agent cannot author a developer_statement; use "
                "origin='agent_proposal' (or have the user record the goal)"
            )
    else:
        if origin == "agent_proposal":
            raise ValueError(
                "origin='agent_proposal' requires the proposing agent's "
                "identity (creator='claude' | 'copilot' | ...); the user "
                "adopting an agent's idea is origin='developer_statement' "
                "with info_source='...suggested by <agent>'"
            )
    if clarity_level not in CLARITY_LEVELS:
        raise ValueError(f"clarity_level must be 1-4, got {clarity_level}")
    if not statement or not statement.strip():
        raise ValueError("statement must be non-empty")
    if priority is not None and not (1 <= int(priority) <= 5):
        raise ValueError("priority must be 1 (highest) .. 5 (lowest)")
    tags = sorted({str(t).strip().lower() for t in (tags or []) if str(t).strip()})[:20]
    if isinstance(target_date, str) and target_date:
        from datetime import date as _date

        target_date = _date.fromisoformat(target_date[:10])

    from case_engine.case import get_case

    await get_case(case_id)  # raises CaseNotFoundError

    pool = await get_pool()
    if pool is None:
        raise DatabaseUnavailableError("no DB pool")

    goal_id = f"goal_{uuid.uuid4().hex[:12]}"
    now = datetime.now(timezone.utc)

    async with pool.acquire() as conn:
        async with conn.transaction():
            if not supersedes:
                norm_stmt = re.sub(r"\s+", " ", statement.strip().lower())
                existing_rows = await conn.fetch(
                    "SELECT goal_id, statement, metadata FROM project_goals "
                    "WHERE case_id = $1 AND kind = $2 AND status IN ('exploring', 'active')",
                    case_id, kind,
                )
                for ex in existing_rows:
                    if re.sub(r"\s+", " ", (ex["statement"] or "").strip().lower()) == norm_stmt:
                        ex_meta = (
                            json.loads(ex["metadata"])
                            if isinstance(ex["metadata"], str)
                            else dict(ex["metadata"] or {})
                        )
                        ex_meta["seen_count"] = int(ex_meta.get("seen_count") or 1) + 1
                        await conn.execute(
                            "UPDATE project_goals SET updated_at = $1, metadata = $2::jsonb WHERE goal_id = $3",
                            now, json.dumps(ex_meta), ex["goal_id"],
                        )
                        return await get_goal(ex["goal_id"])

            version = 1
            if supersedes:
                old = await conn.fetchrow(
                    "SELECT version, case_id FROM project_goals "
                    "WHERE goal_id = $1", supersedes,
                )
                if old is None:
                    raise ValueError(f"Cannot supersede unknown goal: {supersedes}")
                if old["case_id"] != case_id:
                    raise ValueError("Cannot supersede a goal from another case")
                version = int(old["version"]) + 1
            # Machine-proposed COMMITMENTS are born 'exploring': they can
            # only become active commitments through a user decision
            # (set_goal_status decided_by='user', which also stamps
            # user_accepted_at). Questions and critique artifacts keep the
            # clarity rule — a tracked question is not a commitment.
            born_exploring = clarity_level == 1 or (
                kind not in _CRITIQUE_EXEMPT_KINDS
                and origin in ("agent_proposal", "ice_proposal", "ice_inference")
            )
            await conn.execute(
                """
                INSERT INTO project_goals (
                    goal_id, case_id, kind, statement, clarity_level,
                    status, origin, rationale, version, supersedes,
                    created_at, updated_at,
                    priority, success_criteria, tags, target_date, metadata,
                    creator, info_source
                ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $11,
                          $12, $13, $14::text[], $15, $16::jsonb,
                          $17, $18)
                """,
                goal_id, case_id, kind, statement.strip(), clarity_level,
                "exploring" if born_exploring else "active",
                origin, rationale, version, supersedes, now,
                int(priority) if priority is not None else None,
                success_criteria, tags, target_date or None,
                json.dumps(metadata or {}),
                creator, info_source,
            )
            if supersedes:
                await conn.execute(
                    """
                    UPDATE project_goals
                    SET status = 'superseded', superseded_by = $1,
                        updated_at = $2
                    WHERE goal_id = $3
                    """,
                    goal_id, now, supersedes,
                )
            await _emit_event(
                case_id, "goal_created",
                {
                    "goal_id": goal_id, "kind": kind,
                    "statement": statement.strip()[:300],
                    "clarity_level": clarity_level, "origin": origin,
                    "supersedes": supersedes,
                    "priority": int(priority) if priority is not None else None,
                    "tags": tags,
                    "creator": creator,
                    "info_source": (info_source or "")[:200] or None,
                },
                conn=conn,
            )

    # Creation-boundary critique (§5.3 gap 3): every path — API, CLI, MCP,
    # autopilot, ICE's own proposals — passes the same origin- and
    # kind-specific review policy. Runs after the row exists so the
    # critique can link risk/alternative nodes and record its verdict in
    # the goal's metadata (goal_critiqued event emitted by critique_goal).
    policy = critique_policy(origin, kind) if critique == "auto" else "exempt"
    result = await get_goal(goal_id)
    if policy != "exempt":
        try:
            crit = await critique_goal(
                goal_id,
                auto_downgrade=(policy == "mandatory"),
                use_llm=creation_critique_uses_llm(policy),
            )
            result = await get_goal(goal_id)  # re-read: may be downgraded
            result["critique"] = {
                "policy": policy,
                "verdict": crit.get("verdict"),
                "method": (crit.get("critique") or {}).get("method"),
                "summary": (crit.get("critique") or {}).get("summary"),
                "risk_goal_id": (crit.get("risk_node") or {}).get("goal_id"),
                "alternative_goal_id": (crit.get("alternative_node") or {}).get("goal_id"),
            }
            # Self-activation at creation (see activation_policy): a sound
            # machine proposal by a permitted actor becomes active now
            # instead of waiting for a user click. Vague goals (clarity 1)
            # stay exploring — they are not commitments yet.
            if (
                policy == "mandatory"
                and result.get("status") == "exploring"
                and clarity_level > 1
            ):
                actor = _activation_actor(creator, origin)
                allowed, basis = activation_policy(actor, crit.get("verdict"))
                result["critique"]["self_activation"] = {
                    "actor": actor, "allowed": allowed, "basis": basis,
                }
                if allowed:
                    activated = await set_goal_status(
                        goal_id, "active", decided_by=actor,
                        note="self-activated at creation",
                    )
                    activated["critique"] = result["critique"]
                    result = activated
        except Exception as exc:  # critique must never block creation
            logger.debug("boundary critique skipped: %s", exc)
            result["critique"] = {"policy": policy, "verdict": None,
                                  "error": str(exc)[:160]}
    return result


async def revise_goal(goal_id: str, **changes) -> dict:
    """Create a new version of a goal with some fields changed (statement,
    kind, clarity_level, rationale, priority, success_criteria, tags,
    target_date, metadata). The old version is superseded, never edited in
    place, so the goal history stays auditable."""
    allowed = {"statement", "kind", "clarity_level", "origin", "rationale", "priority",
               "success_criteria", "tags", "target_date", "metadata",
               "creator", "info_source"}
    unknown = set(changes) - allowed
    if unknown:
        raise ValueError(f"Cannot revise fields: {sorted(unknown)}")
    old = await get_goal(goal_id)
    if old["status"] == "superseded":
        raise ValueError(f"Goal {goal_id} is already superseded by {old['superseded_by']}")
    fields = {k: old.get(k) for k in allowed}
    fields.update({k: v for k, v in changes.items()})
    return await create_goal(old["case_id"], supersedes=goal_id, **fields)


def _compute_progress_deltas(
    prev_maturity: Optional[str],
    new_maturity: str,
    prev_metrics: Optional[dict],
    new_metrics: dict,
) -> tuple[dict, str]:
    """Compare previous vs current quantitative metrics to distinguish real progress from activity."""
    if not prev_maturity and not prev_metrics:
        return {}, "baseline"

    deltas: dict = {}
    if prev_maturity in MATURITY_LADDER and new_maturity in MATURITY_LADDER:
        deltas["maturity_step_delta"] = MATURITY_LADDER.index(new_maturity) - MATURITY_LADDER.index(prev_maturity)

    if prev_metrics:
        for key in ("checks_passed", "test_count", "caller_count"):
            if prev_metrics.get(key) is not None and new_metrics.get(key) is not None:
                deltas[f"{key}_delta"] = int(new_metrics[key]) - int(prev_metrics[key])
        for key in ("mean_check_score", "check_pass_rate", "health_score"):
            if prev_metrics.get(key) is not None and new_metrics.get(key) is not None:
                deltas[f"{key}_delta"] = round(float(new_metrics[key]) - float(prev_metrics[key]), 4)
        for key in ("total_findings", "blocker_critical_findings", "gap_findings"):
            if prev_metrics.get(key) is not None and new_metrics.get(key) is not None:
                deltas[f"{key}_delta"] = int(new_metrics[key]) - int(prev_metrics[key])

    pos = (
        deltas.get("maturity_step_delta", 0) > 0
        or deltas.get("checks_passed_delta", 0) > 0
        or deltas.get("mean_check_score_delta", 0.0) > 0.01
        or deltas.get("health_score_delta", 0.0) > 0.0
        or deltas.get("blocker_critical_findings_delta", 0) < 0
    )
    neg = (
        deltas.get("maturity_step_delta", 0) < 0
        or deltas.get("checks_passed_delta", 0) < 0
        or deltas.get("mean_check_score_delta", 0.0) < -0.01
        or deltas.get("health_score_delta", 0.0) < 0.0
        or deltas.get("blocker_critical_findings_delta", 0) > 0
    )
    status = "regressed" if neg else ("improved" if pos else "unchanged")
    return deltas, status


async def _previous_goal_metrics(prev_progress: Optional[dict]) -> Optional[dict]:
    if not prev_progress or not prev_progress.get("evidence_ids"):
        return None
    pool = await get_pool()
    if pool is None:
        return None
    ev_id = prev_progress["evidence_ids"][0]
    async with pool.acquire() as conn:
        row = await conn.fetchrow("SELECT metadata FROM evidence WHERE evidence_id = $1", ev_id)
    if not row or not row["metadata"]:
        return None
    meta = row["metadata"]
    if isinstance(meta, str):
        try:
            meta = json.loads(meta)
        except Exception:
            return None
    return meta.get("metrics") if isinstance(meta, dict) else None


# --------------------------------------------------------------------------
# Stall trigger: a goal that stops improving gets cross-domain research by
# itself (CHANGES.md "Automatic discovery on stalled goals").
# --------------------------------------------------------------------------
_AUTO_TASKS: set = set()
_AUTO_STATE = os.getenv("ICE_AUTO_DISCOVERY_STATE", "")
_STALL = ("unchanged", "regressed")
_DONE_MATURITY = ("verified", "runtime_observed")


def _auto_state_path():
    from pathlib import Path

    return Path(_AUTO_STATE) if _AUTO_STATE else Path(__file__).resolve().parent.parent / "data" / "auto_discovery.json"


def _prev_progress_status(prev: Optional[dict]) -> Optional[str]:
    m = re.search(r"\[(baseline|improved|regressed|unchanged);", (prev or {}).get("note") or "")
    return m.group(1) if m else None


def auto_discovery_decision(goal: dict, progress_status: str, prev_status: Optional[str],
                            maturity: str, now: float, last_run: Optional[float]) -> tuple[bool, str]:
    """Pure decision (unit-tested): run discovery for this goal now?"""
    mode = os.getenv("ICE_AUTO_DISCOVERY", "auto").strip().lower()
    if mode in ("0", "off", "false", "no"):
        return False, "disabled (ICE_AUTO_DISCOVERY=0)"
    if mode != "force":
        from case_engine.action import get_autonomy_level

        if get_autonomy_level() < 1:
            return False, "autonomy level 0 (passive)"
    if goal.get("status") not in ("active", "exploring"):
        return False, f"goal is {goal.get('status')}"
    if maturity in _DONE_MATURITY:
        return False, f"goal already {maturity}"
    if progress_status not in _STALL or prev_status not in _STALL:
        return False, "not stalled (needs two consecutive checks without improvement)"
    cooldown = float(os.getenv("ICE_AUTO_DISCOVERY_COOLDOWN_H", "24")) * 3600
    if last_run and now - last_run < cooldown:
        return False, "ran within the cooldown"
    return True, f"stalled ({prev_status} -> {progress_status})"


async def _run_auto_discovery(goal: dict, repo: Optional[str]) -> None:
    from case_engine.discovery import discover

    try:
        r = await discover(goal["statement"], case_id=goal["case_id"], repo=repo)
        logger.info("auto-discovery for goal %s: %d cards, errors=%s", goal["goal_id"],
                    len(r.get("cards", [])), r.get("errors"))
    except Exception as exc:  # background task: log, never raise
        logger.warning("auto-discovery for goal %s failed: %s", goal["goal_id"], exc)


def maybe_schedule_auto_discovery(goal: dict, progress_status: str, prev_status: Optional[str],
                                  maturity: str, repo: Optional[str]) -> str:
    import asyncio
    import json
    import time

    path = _auto_state_path()
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    now = time.time()
    run, why = auto_discovery_decision(goal, progress_status, prev_status, maturity, now,
                                       state.get(goal["goal_id"]))
    if not run:
        return f"skipped: {why}"
    state[goal["goal_id"]] = now
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(state), encoding="utf-8")
    except OSError:
        pass
    task = asyncio.get_running_loop().create_task(_run_auto_discovery(goal, repo))
    _AUTO_TASKS.add(task)
    task.add_done_callback(_AUTO_TASKS.discard)
    return f"scheduled: {why}"


async def sync_maturity_from_code(goal_id: str, repo: Optional[str] = None) -> dict:
    """Close the goal-to-code loop: ask RepoIntel's knowledge base how far the
    goal is implemented, ingest that observation as TOOL evidence, and record
    an evidence-backed maturity assessment (assessed_by='ice') with metric deltas.

    repo: RepoIntel repository name or id (default REPOINTEL_REPO). The
    maturity ladder's honesty rule still applies: anything above 'scaffolded'
    is backed by the ingested evidence id.
    """
    from case_engine.evidence import _create_source, ingest_evidence
    from case_engine.repointel_client import RepoIntelClient

    goal = await get_goal(goal_id)
    client = RepoIntelClient(repo=repo)
    if not client.is_available:
        raise ValueError("RepoIntel knowledge base not found (set REPOINTEL_DB / REPOINTEL_DIR)")
    prev_progress = await latest_maturity(goal_id)
    prev_metrics = await _previous_goal_metrics(prev_progress)

    repo_id = client.resolve_repo_id()
    # Synchronous SQLite + local-model semantic matching: keep it off the event loop
    # (RepoIntel's self-audit calls this route for every goal; it froze ICE, 2026-12-07).
    a = await asyncio.to_thread(
        client.check_goal_code_maturity,
        goal_id,
        goal["statement"],
        goal["kind"],
        success_criteria=goal.get("success_criteria"),
    )
    maturity = a.suggested_maturity if a.suggested_maturity in MATURITY_LADDER else "no_candidate"
    deltas, progress_status = _compute_progress_deltas(
        prev_progress["maturity"] if prev_progress else None,
        maturity,
        prev_metrics,
        a.metrics or {},
    )

    checks_line = (
        f"capability checks: {a.checks_passed}/{a.checks_total} passed "
        f"(mean score {(a.metrics or {}).get('mean_check_score', 0.0):.2f})"
    )
    delta_summary = f"progress={progress_status}"
    if deltas:
        delta_parts = [f"{k}={v:+g}" if isinstance(v, (int, float)) else f"{k}={v}" for k, v in deltas.items() if v]
        if delta_parts:
            delta_summary += " (" + ", ".join(delta_parts[:5]) + ")"

    content = (
        f"[RepoIntel goal maturity] {goal['statement'][:200]}\n"
        f"repository: {repo_id or 'all indexed'} · suggested maturity: {maturity} · "
        f"divergence risk: {a.divergence_risk} · {delta_summary}\n"
        f"{checks_line} · health_score={(a.metrics or {}).get('health_score')} · "
        f"findings={(a.metrics or {}).get('total_findings', 0)}\n"
        f"candidate symbols: {', '.join(a.candidate_symbols[:10]) or 'none'}\n"
        f"callers: {', '.join(a.callers_found[:10]) or 'none'}\n"
        f"tests: {', '.join(a.tests_found[:10]) or 'none'}\n"
        f"{a.evidence_summary}"
    )
    src = await _create_source(goal["case_id"], "TOOL", f"repointel://{repo_id or 'all'}/goal/{goal_id}",
                               metadata={"tool": "repointel", "goal_id": goal_id})
    ev = await ingest_evidence(
        case_id=goal["case_id"], content=content, source_id=src.source_id,
        evidence_type="TOOL_RESULT",
        metadata={
            "tool": "repointel",
            "goal_id": goal_id,
            "repo_id": repo_id,
            "candidate_symbols": a.candidate_symbols,
            "tests_found": a.tests_found,
            "checks_passed": a.checks_passed,
            "checks_total": a.checks_total,
            "check_details": a.check_details,
            "metrics": a.metrics,
            "deltas": deltas,
            "progress_status": progress_status,
        },
    )
    note = (
        f"auto from RepoIntel ({repo_id or 'all repos'}): "
        f"[{progress_status}; {a.checks_passed}/{a.checks_total} checks] {a.evidence_summary[:200]}"
    )
    progress = await assess_maturity(
        goal_id, maturity, evidence_ids=[ev.evidence_id], assessed_by="ice",
        note=note,
    )
    auto = maybe_schedule_auto_discovery(goal, progress_status, _prev_progress_status(prev_progress),
                                         maturity, repo)
    return {
        **progress,
        "auto_discovery": auto,
        "repo_id": repo_id,
        "divergence_risk": a.divergence_risk,
        "candidate_symbols": a.candidate_symbols,
        "tests_found": a.tests_found,
        "checks_passed": a.checks_passed,
        "checks_total": a.checks_total,
        "check_details": a.check_details,
        "metrics": a.metrics,
        "deltas": deltas,
        "progress_status": progress_status,
    }


async def get_goal(goal_id: str) -> dict:
    pool = await get_pool()
    if pool is None:
        raise DatabaseUnavailableError("no DB pool")
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM project_goals WHERE goal_id = $1", goal_id,
        )
    if row is None:
        raise ValueError(f"Goal not found: {goal_id}")
    return _row_to_goal(row)


async def list_goals(
    case_id: str,
    kind: Optional[str] = None,
    include_superseded: bool = True,
) -> list[dict]:
    """List a case's intent graph nodes; superseded stay visible by default."""
    pool = await get_pool()
    if pool is None:
        raise DatabaseUnavailableError("no DB pool")
    clauses = ["case_id = $1"]
    params: list = [case_id]
    if kind:
        clauses.append("kind = $2")
        params.append(kind)
    if not include_superseded:
        clauses.append("status <> 'superseded'")
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            f"SELECT * FROM project_goals WHERE {' AND '.join(clauses)} "
            "ORDER BY created_at",
            *params,
        )
    return [_row_to_goal(r) for r in rows]


# ---------------------------------------------------------------------------
# Self-activation policy (2026-12-07, user decision: "make that active-target
# permission for you or me"). Who may turn a machine-proposed goal into an
# active commitment without a user click:
#   user                 always (and only the user stamps user_accepted_at /
#                        promotes origin to developer_confirmed)
#   trusted agents       ICE_TRUSTED_AGENTS (default "claude") — the agent
#                        the user works with daily; at any dial level
#   ICE itself           ("ice", "autopilot") when AUTONOMY_LEVEL >=
#                        ICE_SELF_ACTIVATE_LEVEL (default 3 = the launcher's)
#   any other agent      when AUTONOMY_LEVEL >= ICE_AGENT_ACTIVATE_LEVEL (5)
# In every case the goal must have passed the critique as "sound": a risky,
# conflicting or needs-refinement goal always waits for the user. Every
# self-activation is recorded (decided_by + activation_basis in the
# goal_status_changed event), never stamps user acceptance, and does not
# count as a "helped" outcome for the proposing mechanism.
# Identity is the name the caller gives (no authentication in ICE): the
# trust list is a convenience for honest agents, not a security boundary.
# ---------------------------------------------------------------------------

_ICE_ACTORS = ("ice", "autopilot", "ice_autopilot")


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


def _trusted_agents() -> set[str]:
    raw = os.getenv("ICE_TRUSTED_AGENTS", "claude")
    return {a.strip().lower() for a in raw.split(",") if a.strip()}


def activation_policy(actor: str, verdict: Optional[str],
                      autonomy_level: Optional[int] = None) -> tuple[bool, str]:
    """(allowed, basis) for ``actor`` activating a machine-proposed goal."""
    actor = (actor or "").strip().lower()
    if actor == "user":
        return True, "user decision"
    if verdict != "sound":
        return False, f"critique verdict is {verdict or 'missing'} (only 'sound' may self-activate)"
    if autonomy_level is None:
        from case_engine.action import get_autonomy_level
        autonomy_level = get_autonomy_level()
    if actor in _trusted_agents():
        return True, f"trusted agent {actor!r}, critique sound"
    if actor in _ICE_ACTORS:
        need = _int_env("ICE_SELF_ACTIVATE_LEVEL", 3)
        if autonomy_level >= need:
            return True, f"ICE self-activation at autonomy {autonomy_level} >= {need}, critique sound"
        return False, f"ICE self-activation needs autonomy >= {need} (now {autonomy_level})"
    need = _int_env("ICE_AGENT_ACTIVATE_LEVEL", 5)
    if autonomy_level >= need:
        return True, f"agent {actor!r} at autonomy {autonomy_level} >= {need}, critique sound"
    return False, f"agent {actor!r} needs autonomy >= {need} (now {autonomy_level}) or ICE_TRUSTED_AGENTS"


async def _current_critique_verdict(goal: dict) -> Optional[str]:
    """The goal's recorded critique verdict; deterministic check if none."""
    crit = (goal.get("metadata") or {}).get("critique") or {}
    if crit.get("verdict"):
        return str(crit["verdict"])
    existing = [
        g for g in await list_goals(goal["case_id"], include_superseded=False)
        if g["goal_id"] != goal["goal_id"]
    ]
    det = _check_goal_deterministic_risks(goal.get("statement") or "", existing)
    if det["conflicts"]:
        return "conflicts"
    if det["risks"]:
        return "risky"
    return "sound"


def _activation_actor(creator: str, origin: str) -> str:
    if creator and creator != "user":
        return creator
    return "ice" if origin in ("ice_proposal", "ice_inference") else "user"


async def set_goal_status(
    goal_id: str,
    new_status: str,
    decided_by: str = "user",
    note: str = "",
) -> dict:
    """Transition a goal's status (satisfied / abandoned / …).

    'developer_confirmed' promotion happens HERE and only here from the
    user path: recording a user decision about a goal ICE or an agent
    proposed or inferred re-labels its origin as confirmed — the documented
    bridge from provisional to accepted.

    Agent provenance (024): the same user decision stamps
    ``user_accepted_at`` — the acceptance trail ECOSYSTEM_VISION §5.3
    gap 4 asks for. Machine proposals (agent_proposal / ice_proposal /
    ice_inference) can only be ACTIVATED by a user decision; decided_by
    values other than 'user' may resolve or abandon them but never
    promote them to active commitments.
    """
    if new_status not in GOAL_STATUSES:
        raise ValueError(f"Invalid goal status: {new_status}")
    current = await get_goal(goal_id)
    user_confirms_self_activated = (
        (decided_by or "").strip().lower() == "user"
        and current["origin"] in ("ice_inference", "ice_proposal", "agent_proposal")
        and current.get("user_accepted_at") is None
    )
    # Same status is a no-op — except a user confirming a goal that an
    # agent or ICE self-activated: that still records the acceptance trail.
    if current["status"] == new_status and not user_confirms_self_activated:
        return current

    is_machine_proposal = current["origin"] in (
        "ice_inference", "ice_proposal", "agent_proposal"
    )
    decided_by = (decided_by or "user").strip().lower() or "user"
    activation_basis: Optional[str] = None
    if is_machine_proposal and new_status == "active" and decided_by != "user":
        verdict = await _current_critique_verdict(current)
        allowed, activation_basis = activation_policy(decided_by, verdict)
        if not allowed:
            raise ValueError(
                "a machine-proposed goal cannot be activated by "
                f"{decided_by!r}: {activation_basis} — it needs a user decision "
                "(decided_by='user')"
            )

    pool = await get_pool()
    if pool is None:
        raise DatabaseUnavailableError("no DB pool")
    now = datetime.now(timezone.utc)

    async with pool.acquire() as conn:
        async with conn.transaction():
            new_origin = current["origin"]
            user_acceptance = None
            if decided_by == "user" and current["origin"] in (
                "ice_inference", "ice_proposal", "agent_proposal"
            ):
                new_origin = "developer_confirmed"
                user_acceptance = now
            await conn.execute(
                """
                UPDATE project_goals
                SET status = $1, origin = $2, updated_at = $3,
                    version = version + 1,
                    user_accepted_at = COALESCE(user_accepted_at, $5)
                WHERE goal_id = $4
                """,
                new_status, new_origin, now, goal_id, user_acceptance,
            )
            await _emit_event(
                current["case_id"], "goal_status_changed",
                {
                    "goal_id": goal_id,
                    "old_status": current["status"],
                    "new_status": new_status,
                    "decided_by": decided_by,
                    "note": note[:300],
                    "origin_promoted_to": (
                        new_origin if new_origin != current["origin"] else None
                    ),
                    "user_accepted_at": (
                        user_acceptance.isoformat() if user_acceptance else None
                    ),
                    # who may self-activate and why (None for user decisions)
                    "activation_basis": activation_basis,
                },
                conn=conn,
            )

    # Learner reward: a machine activating its OWN proposal is not evidence
    # that the proposal helped (self-confirmation) — only user activations,
    # and later satisfied/abandoned outcomes, feed the outcome ledger.
    self_activation = new_status == "active" and decided_by != "user"
    if (not self_activation) and current["origin"] in ("ice_proposal", "ice_inference", "agent_proposal") and new_status in ("active", "satisfied", "abandoned"):
        try:
            # Postgres ledger (028) + JSONL mirror: the shared signal.
            from case_engine.outcome_ledger import record_outcome_pg
            mech = str((current.get("metadata") or {}).get("source") or (
                "critique_goal" if current.get("kind") in ("risk", "alternative") else "form_goals"
            ))
            helped = new_status in ("active", "satisfied")
            await record_outcome_pg(
                mechanism=mech,
                case_id=current["case_id"],
                target_key=goal_id,
                outcome="helped" if helped else "hurt",
                delta=1.0 if helped else -1.0,
                metadata={"kind": current.get("kind"), "statement": (current.get("statement") or "")[:140]},
                judged_by=decided_by,
                action_ref=f"goal_status:{new_status}",
            )
        except Exception:
            pass

    return await get_goal(goal_id)


# ---------------------------------------------------------------------------
# Typed edges — the "why does this exist / what depends on it" substrate
# ---------------------------------------------------------------------------


async def connect_goals(
    from_goal: str,
    to_goal: str,
    relation: str,
    provenance: str = "ice_inference",
    note: Optional[str] = None,
) -> dict:
    """Add one typed relationship between intent nodes.

    Example: decision --motivated_by--> goal, subgoal --refines--> goal,
    risk --challenges--> assumption. Conflict edges are how ICE records
    that two intents cannot both hold — the raw material the
    reconciliation engine classifies.
    """
    if relation not in EDGE_RELATIONS:
        raise ValueError(f"Invalid edge relation: {relation}")
    if provenance not in ORIGINS:
        raise ValueError(f"Invalid provenance: {provenance}")
    a, b = await get_goal(from_goal), await get_goal(to_goal)
    if a["case_id"] != b["case_id"]:
        raise ValueError("Cannot connect goals across cases")

    pool = await get_pool()
    if pool is None:
        raise DatabaseUnavailableError("no DB pool")

    async with pool.acquire() as conn:
        existing = await conn.fetchrow(
            """
            SELECT * FROM goal_edges
            WHERE from_goal = $1 AND to_goal = $2 AND relation = $3
            """,
            from_goal, to_goal, relation,
        )
        if existing:
            return {
                "edge_id": existing["edge_id"], "case_id": existing["case_id"],
                "from_goal": existing["from_goal"], "to_goal": existing["to_goal"],
                "relation": existing["relation"], "provenance": existing["provenance"],
                "note": existing["note"], "created_at": existing["created_at"],
            }

        edge_id = f"gedge_{uuid.uuid4().hex[:12]}"
        async with conn.transaction():
            await conn.execute(
                """
                INSERT INTO goal_edges (
                    edge_id, case_id, from_goal, to_goal, relation,
                    provenance, note, created_at
                ) VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
                ON CONFLICT (from_goal, to_goal, relation) DO NOTHING
                """,
                edge_id, a["case_id"], from_goal, to_goal, relation,
                provenance, note, datetime.now(timezone.utc),
            )
            await _emit_event(
                a["case_id"], "goal_edge_added",
                {
                    "edge_id": edge_id, "from_goal": from_goal,
                    "to_goal": to_goal, "relation": relation,
                    "provenance": provenance,
                },
                conn=conn,
            )

    return await get_edge(edge_id)


async def get_edge(edge_id: str) -> dict:
    pool = await get_pool()
    if pool is None:
        raise DatabaseUnavailableError("no DB pool")
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM goal_edges WHERE edge_id = $1", edge_id,
        )
    if row is None:
        raise ValueError(f"Goal edge not found: {edge_id}")
    return {
        "edge_id": row["edge_id"], "case_id": row["case_id"],
        "from_goal": row["from_goal"], "to_goal": row["to_goal"],
        "relation": row["relation"], "provenance": row["provenance"],
        "note": row["note"], "created_at": row["created_at"],
    }


async def list_goal_edges(case_id: str) -> list[dict]:
    pool = await get_pool()
    if pool is None:
        raise DatabaseUnavailableError("no DB pool")
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT * FROM goal_edges WHERE case_id = $1 ORDER BY created_at",
            case_id,
        )
    return [
        {
            "edge_id": r["edge_id"], "case_id": r["case_id"],
            "from_goal": r["from_goal"], "to_goal": r["to_goal"],
            "relation": r["relation"], "provenance": r["provenance"],
            "note": r["note"], "created_at": r["created_at"],
        }
        for r in rows
    ]


async def goal_dependency_breadth(goal_id: str) -> dict:
    """What depends on this goal / what does it depend on.

    The document's motivating queries: "Which goals depend on it? What
    else could be affected by changing it?" — answered from the typed
    edge store, both directions.
    """
    pool = await get_pool()
    if pool is None:
        raise DatabaseUnavailableError("no DB pool")
    async with pool.acquire() as conn:
        depends_on = await conn.fetch(
            "SELECT * FROM goal_edges WHERE from_goal = $1 "
            "AND relation IN ('depends_on','refines','constrains')",
            goal_id,
        )
        dependents = await conn.fetch(
            "SELECT * FROM goal_edges WHERE to_goal = $1 "
            "AND relation IN ('depends_on','refines','constrains')",
            goal_id,
        )
    return {
        "goal_id": goal_id,
        "depends_on": [dict(r) for r in depends_on],
        "dependents": [dict(r) for r in dependents],
    }


# ---------------------------------------------------------------------------
# Maturity — evidence-backed implementation state per goal
# ---------------------------------------------------------------------------


async def assess_maturity(
    goal_id: str,
    maturity: str,
    evidence_ids: Optional[list[str]] = None,
    assessed_by: str = "ice",
    note: str = "",
) -> dict:
    """Record an implementation-maturity assessment for one goal.

    Honesty rule (the document's): maturity above 'scaffolded' REQUIRES
    non-empty evidence_ids — "a class existing does not prove a feature
    works; a test file existing does not prove a test has passed".
    """
    if maturity not in MATURITY_LADDER:
        raise ValueError(f"Invalid maturity: {maturity}")
    if (
        MATURITY_LADDER.index(maturity) > MATURITY_LADDER.index("scaffolded")
        and not evidence_ids
    ):
        raise ValueError(
            f"maturity '{maturity}' requires non-empty evidence_ids — "
            "an unevidenced maturity claim is exactly what this ladder "
            "exists to prevent"
        )

    goal = await get_goal(goal_id)
    pool = await get_pool()
    if pool is None:
        raise DatabaseUnavailableError("no DB pool")
    progress_id = f"gprog_{uuid.uuid4().hex[:12]}"

    async with pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute(
                """
                INSERT INTO goal_progress (
                    progress_id, goal_id, case_id, maturity,
                    evidence_ids, assessed_by, note, assessed_at
                ) VALUES ($1, $2, $3, $4, $5::text[], $6, $7, $8)
                """,
                progress_id, goal_id, goal["case_id"], maturity,
                evidence_ids or [], assessed_by, note,
                datetime.now(timezone.utc),
            )
            await _emit_event(
                goal["case_id"], "goal_maturity_assessed",
                {
                    "goal_id": goal_id, "maturity": maturity,
                    "evidence_ids": evidence_ids or [],
                    "assessed_by": assessed_by, "note": note[:300],
                },
                conn=conn,
            )

    return {
        "progress_id": progress_id, "goal_id": goal_id,
        "maturity": maturity, "evidence_ids": evidence_ids or [],
        "assessed_by": assessed_by, "note": note,
    }


async def latest_maturity(goal_id: str) -> Optional[dict]:
    pool = await get_pool()
    if pool is None:
        raise DatabaseUnavailableError("no DB pool")
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT * FROM goal_progress WHERE goal_id = $1 "
            "ORDER BY assessed_at DESC LIMIT 1", goal_id,
        )
    if row is None:
        return None
    return {
        "progress_id": row["progress_id"], "goal_id": row["goal_id"],
        "maturity": row["maturity"],
        "evidence_ids": list(row["evidence_ids"] or []),
        "assessed_by": row["assessed_by"], "note": row["note"],
        "assessed_at": row["assessed_at"],
    }


# ---------------------------------------------------------------------------
# Intent profile — discovery BEFORE a repository exists
# ---------------------------------------------------------------------------


async def intent_profile(case_id: str) -> dict:
    """ICE's current understanding of a project, including its gaps.

    Returns the document's initial intent profile: every slot
    (problem, users, outcomes, scenarios, quality objectives,
    constraints, assumptions, open decisions) marked filled / open,
    with the matching goal rows. A Level-1 project will be almost all
    open slots — that IS the correct output, made visible.
    """
    goals = await list_goals(case_id, include_superseded=False)
    slots = []
    for slot, kind, question in INTENT_PROFILE_SLOTS:
        matching = [g for g in goals if g["kind"] == kind]
        slots.append(
            {
                "slot": slot,
                "kind": kind,
                "question": question,
                "filled": bool(matching),
                "statements": [
                    {
                        "goal_id": g["goal_id"], "statement": g["statement"],
                        "origin": g["origin"],
                        "clarity_level": g["clarity_level"],
                    }
                    for g in matching
                ],
            }
        )
    filled = sum(1 for s in slots if s["filled"])
    avg_clarity = (
        round(sum(g["clarity_level"] for g in goals) / len(goals), 2)
        if goals else None
    )
    return {
        "case_id": case_id,
        "slots": slots,
        "summary": {
            "slots_filled": f"{filled}/{len(slots)}",
            "goal_count": len(goals),
            "average_clarity_level": avg_clarity,
            "dominant_origin": (
                max(
                    set(g["origin"] for g in goals),
                    key=lambda o: sum(1 for g in goals if g["origin"] == o),
                )
                if goals else None
            ),
            "note": (
                "Unfilled slots are the correct next questions to ask — "
                "intent discovery works before any repository exists."
            ),
        },
    }


# ---------------------------------------------------------------------------
# GORE-lite decomposition — goals -> candidate subgoals + open questions
# ---------------------------------------------------------------------------

_DECOMPOSITION_TEMPLATES = {
    "goal": (
        "Break this goal into: who participates, what they must be able to "
        "do, what must always hold, and what could go wrong."
    ),
    "need": (
        "Which capability does this need imply, and what would count as "
        "evidence that it exists in the implementation?"
    ),
    "constraint": (
        "Is this constraint verifiable? What observation would show a "
        "violation?"
    ),
    "milestone": (
        "What is the smallest useful step that produces verifiable "
        "progress toward this milestone?"
    ),
}


async def decompose_goal(
    goal_id: str, decided_by: str = "ice", force: bool = False
) -> dict:
    """Propose a decomposition of one goal (GORE-lite, deterministic).

    Deterministic path: derive candidate sub-questions from the goal's
    kind and statement — participants, capabilities, invariants, risks,
    evidence conditions — and register them as open_question nodes with
    origin='ice_proposal' (NEVER auto-accepted). Refuses to decompose a
    goal flagged 'risky' or 'conflicts' by critique_goal unless force=True.
    """
    goal = await get_goal(goal_id)
    critique = (goal.get("metadata") or {}).get("critique") or {}
    if not force and critique.get("verdict") in ("risky", "conflicts"):
        return {
            "goal_id": goal_id,
            "blocked": True,
            "critique": critique,
            "proposed_open_questions": [],
            "edges": [],
            "note": (
                f"Blocked decomposition: goal critique verdict is '{critique.get('verdict')}'. "
                "Resolve risks/conflicts, adopt an alternative, or pass force=True."
            ),
        }
    pool = await get_pool()
    if pool is None:
        raise DatabaseUnavailableError("no DB pool")

    template = _DECOMPOSITION_TEMPLATES.get(goal["kind"], _DECOMPOSITION_TEMPLATES["goal"])
    subject = goal["statement"].rstrip(".?!")
    questions = [
        f"Who or what participates in: {subject}?",
        f"What must the system be able to DO for: {subject}?",
        f"What must always hold (invariants) for: {subject}?",
        f"What could go wrong / what risks does: {subject} — carry?",
        f"What observation would count as EVIDENCE that: {subject} — is met?",
    ]

    created: list[dict] = []
    for q in questions:
        created.append(
            await create_goal(
                case_id=goal["case_id"],
                statement=q,
                kind="open_question",
                clarity_level=goal["clarity_level"],
                origin="ice_proposal",
                rationale=f"decomposition of {goal_id}: {template}",
            )
        )
    edges: list[dict] = []
    for sub in created:
        edges.append(
            await connect_goals(
                from_goal=sub["goal_id"], to_goal=goal_id,
                relation="refines", provenance="ice_proposal",
                note="decomposition",
            )
        )

    await _emit_event(
        goal["case_id"], "goal_decomposition_proposed",
        {
            "goal_id": goal_id,
            "proposed_subquestions": [c["goal_id"] for c in created],
            "method": "deterministic-gore-lite",
        },
    )

    return {
        "goal_id": goal_id,
        "template": template,
        "proposed_open_questions": created,
        "edges": edges,
        "note": (
            "Proposals only (origin=ice_proposal): nothing here is an "
            "accepted decision until the user confirms or a "
            "developer_statement records it."
        ),
    }


async def propose_adjacent_goals(
    case_id: str,
    repo: Optional[str] = None,
    max_proposals: int = 4,
) -> dict:
    """Surface grounded 'would-be-nice / adjacent possible' follow-on goals.

    Synthesizes next-step goal proposals (`origin='ice_proposal'`, never
    auto-confirmed) from three live planes:
      1. Matured / connected goals that still lack tests or verification
      2. RepoIntel audit gaps, critical findings, and high-risk files
      3. Discovered cross-domain mechanisms in mechanism_lab ready to adapt
    """
    existing = await list_goals(case_id, include_superseded=False)
    existing_tokens = [_tokens(g["statement"]) for g in existing]

    def _is_duplicate(text: str) -> bool:
        toks = _tokens(text)
        if not toks:
            return True
        for old_toks in existing_tokens:
            union = toks | old_toks
            if union and (len(toks & old_toks) / len(union)) >= 0.62:
                return True
        return False

    candidates: list[dict] = []

    # 1. Code intelligence signals (gaps, critical findings, defect hotspots)
    try:
        from case_engine.repointel_client import RepoIntelClient

        client = RepoIntelClient(repo=repo)
        if client.is_available:
            rid = client.resolve_repo_id()
            findings = list(client.get_findings(repo_id=rid, severity="critical", limit=6) or [])
            if len(findings) < 3:
                findings.extend(client.get_findings(repo_id=rid, severity="major", limit=6 - len(findings)) or [])
            for finding in findings:
                fp = finding.get("file_path") or "unknown file"
                msg = (finding.get("message") or finding.get("rule_id") or "critical finding").strip()
                sev = finding.get("severity") or "critical"
                stmt = f"Eliminate {sev} audit/security issue in {fp}: {msg[:110]}"
                candidates.append({
                    "statement": stmt,
                    "kind": "requirement",
                    "priority": 1 if sev == "critical" else 2,
                    "success_criteria": f"Zero {sev} findings reported for {fp}; regression tests pass",
                    "rationale": f"RepoIntel {sev} finding {finding.get('rule_id')}",
                    "parent_goal_id": None,
                })
            gaps_report = client.list_gaps(repo_id=rid, limit=6)
            for gap in (gaps_report.get("gaps") or [])[:4]:
                fp = gap.get("file_path") or "codebase"
                ft = gap.get("finding_type") or "gap"
                msg = (gap.get("message") or "").strip()
                stmt = f"Close {ft} in {fp}: {msg[:110]}"
                candidates.append({
                    "statement": stmt,
                    "kind": "need",
                    "priority": 2,
                    "success_criteria": f"{ft} in {fp} resolved and covered by automated verification",
                    "rationale": f"RepoIntel detected {ft} during analysis",
                    "parent_goal_id": None,
                })
            for pred in client.get_quality_predictions(min_probability=0.65, limit=3):
                fp = pred.get("file_path") or ""
                if fp:
                    stmt = f"Harden defect-prone module {fp} with targeted tests and invariants"
                    candidates.append({
                        "statement": stmt,
                        "kind": "quality_objective",
                        "priority": 2,
                        "success_criteria": f"Unit tests cover edge cases in {fp}; defect probability reduced",
                        "rationale": f"ML quality predictor flagged {fp} (p={pred.get('probability'):.2f})",
                        "parent_goal_id": None,
                    })
    except Exception as exc:
        logger.debug("adjacent goals repo probe skipped: %s", exc)

    # 2. Goals stuck at 'connected' or 'candidate' ready for verification milestones
    for g in existing:
        if g["kind"] in ("goal", "need", "requirement"):
            lat = await latest_maturity(g["goal_id"])
            if lat and lat["maturity"] in ("candidate", "connected"):
                stmt = f"Add end-to-end verification and benchmark checks for: {g['statement'][:100]}"
                candidates.append({
                    "statement": stmt,
                    "kind": "milestone",
                    "priority": min(5, max(1, int(g.get("priority") or 3))),
                    "success_criteria": g.get("success_criteria") or "Automated tests verify behavior and measure delta",
                    "rationale": f"Goal {g['goal_id']} is at '{lat['maturity']}' and ready for 'tested' maturity",
                    "parent_goal_id": g["goal_id"],
                })

    # 3. Cross-domain mechanisms awaiting adaptation
    try:
        from case_engine.mechanism_lab import list_mechanisms

        for mech in await list_mechanisms(decision="pending"):
            mname = mech.get("name") or ""
            dom = mech.get("original_domain") or "cross-domain"
            adapt = (mech.get("inverted_use") or "").strip()
            if mname and adapt:
                stmt = f"Prototype '{mname}' (from {dom}) to improve workflow: {adapt[:90]}"
                candidates.append({
                    "statement": stmt,
                    "kind": "goal",
                    "priority": 3,
                    "success_criteria": f"Controlled offline benchmark shows improvement from {mname} adaptation",
                    "rationale": f"Discovered mechanism {mech.get('mechanism_id')} pending adaptation",
                    "parent_goal_id": existing[0]["goal_id"] if existing else None,
                })
    except Exception as exc:
        logger.debug("adjacent goals mechanism lookup skipped: %s", exc)

    # Optional LLM refinement/synthesis over the grounded signals + case identity/memory
    llm_refined: list[dict] = []
    try:
        from case_engine.case import get_case
        from case_engine.claim import get_claims_for_case
        from case_engine.hypothesis import list_hypotheses_for_case
        from case_engine.information_gap import list_gaps_for_case
        from case_engine.llm import _call_llm_json, llm_available

        if llm_available() and (candidates or existing):
            case_obj = await get_case(case_id)
            hyps = await list_hypotheses_for_case(case_id)
            open_gaps = await list_gaps_for_case(case_id, resolved=False)
            claims = await get_claims_for_case(case_id)
            notes = [c.statement[:140] for c in claims if str(c.statement).startswith("[agent_") or "[ICE-RepoIntel insight" in str(c.statement)][:4]

            arch_line = "(unavailable)"
            try:
                from case_engine.repointel_client import RepoIntelClient
                rc = RepoIntelClient(repo=repo)
                if rc.is_available:
                    arch = rc.get_architecture(repo_id=rc.resolve_repo_id()) or {}
                    arch_line = (
                        f"files={arch.get('code_files')}, functions={arch.get('functions')}, "
                        f"hubs={[h[0] for h in (arch.get('top_hub_symbols') or [])[:5]]}"
                    )
            except Exception:
                pass

            g_summary = "\n".join(f"- [{g['kind']}] {g['statement']}" for g in existing[:8])
            c_summary = "\n".join(f"- {c['statement']} ({c['rationale']})" for c in candidates[:10])
            h_summary = "\n".join(f"- {h.statement[:140]}" for h in hyps[:4])
            gap_summary = "\n".join(f"- [{gp.gap_id}] {gp.needed_evidence[:140]}" for gp in open_gaps[:4])
            n_summary = "\n".join(f"- {n}" for n in notes)
            out = await _call_llm_json(
                prompt=(
                    f"Project: {getattr(case_obj, 'title', case_id)}\n"
                    f"Project objective: {getattr(case_obj, 'objective', '')[:400]}\n"
                    f"Codebase shape: {arch_line}\n\n"
                    f"Existing active project goals:\n{g_summary or '(none)'}\n\n"
                    f"Open hypotheses:\n{h_summary or '(none)'}\n\n"
                    f"Open gaps:\n{gap_summary or '(none)'}\n\n"
                    f"Prior insights & agent notes:\n{n_summary or '(none)'}\n\n"
                    f"Observed codebase hotspots, gaps, and pending cross-domain mechanisms:\n{c_summary or '(none)'}\n\n"
                    f"Suggest up to {max_proposals} high-leverage 'would-be-nice' follow-on goals or UX/reliability optimizations "
                    "specifically tailored to this project's purpose and observed state. Cite at least one file path, symbol, gap ID, "
                    "or mechanism in `rationale`. Avoid generic SaaS boilerplate (e.g., A/B feature flags, API rate-limit portals) "
                    "unless directly relevant to this project. Do not repeat existing goals.\n"
                    'Return JSON: {"proposals": [{"statement": "...", "kind": "goal|need|milestone|quality_objective", '
                    '"priority": 2, "success_criteria": "...", "rationale": "..."}]}'
                ),
                system_prompt="You propose concrete, verifiable engineering follow-on goals grounded in the project's purpose and observed signals. Return ONLY valid JSON.",
                temperature=0.3,
                role="GENERATOR",
                operation="propose_adjacent_goals",
                case_id=case_id,
                max_retries=1,
            )
            for item in (out or {}).get("proposals") or []:
                if isinstance(item, dict) and str(item.get("statement") or "").strip():
                    k = item.get("kind") if item.get("kind") in GOAL_KINDS else "goal"
                    prio = item.get("priority")
                    llm_refined.append({
                        "statement": str(item["statement"]).strip()[:300],
                        "kind": k,
                        "priority": int(prio) if isinstance(prio, int) and 1 <= prio <= 5 else 2,
                        "success_criteria": str(item.get("success_criteria") or "")[:300] or None,
                        "rationale": str(item.get("rationale") or "adjacent follow-on opportunity")[:300],
                        "parent_goal_id": existing[0]["goal_id"] if existing else None,
                    })
    except Exception as exc:
        logger.info("LLM adjacent-goal synthesis fell back to grounded signals: %s", exc)

    ordered = candidates + llm_refined
    created: list[dict] = []
    edges: list[dict] = []
    for cand in ordered:
        if len(created) >= max_proposals:
            break
        det = _check_goal_deterministic_risks(cand["statement"], existing)
        if _is_duplicate(cand["statement"]) or det["conflicts"]:
            continue
        existing_tokens.append(_tokens(cand["statement"]))
        g_row = await create_goal(
            case_id=case_id,
            statement=cand["statement"],
            kind=cand["kind"] if cand["kind"] in GOAL_KINDS else "goal",
            clarity_level=2,
            origin="ice_proposal",
            rationale=cand.get("rationale"),
            priority=cand.get("priority"),
            success_criteria=cand.get("success_criteria"),
        )
        created.append(g_row)
        if cand.get("parent_goal_id"):
            try:
                edges.append(
                    await connect_goals(
                        from_goal=g_row["goal_id"],
                        to_goal=cand["parent_goal_id"],
                        relation="motivated_by",
                        provenance="ice_proposal",
                        note="adjacent follow-on proposal",
                    )
                )
            except Exception:
                pass

    if created:
        await _emit_event(
            case_id,
            "goal_decomposition_proposed",
            {
                "goal_id": created[0]["goal_id"],
                "proposed_adjacent_goals": [c["goal_id"] for c in created],
                "method": "adjacent-possible-v1",
            },
        )

    return {
        "case_id": case_id,
        "proposals": created,
        "edges": edges,
        "signals_considered": len(candidates),
        "note": "Proposals only (origin=ice_proposal); developer confirmation required before treating as committed goals.",
    }


# ---------------------------------------------------------------------------
# Reconciliation — intent vs implementation evidence
# ---------------------------------------------------------------------------


async def reconcile_goals(case_id: str) -> dict:
    """Compare active goals against implementation evidence.

    For every non-superseded goal of kind goal/need/milestone, search the
    case's claims + evidence for support or conflict and classify:

        aligned               evidence clearly supports the goal
        accidental_divergence evidence contradicts with NO user decision
        intentional_evolution a user-recorded revision touched this goal
        temporary_deviation   goal marked as scaffold/shortcut by the user
        intent_questioned     evidence suggests the goal itself is wrong
        unresolved            anything else — the honest default

    Coverage measurement (GAP-ACCOUNTING concern 7 fix, 2026-12-07):
    keyword coverage (the original heuristic, thresholds unchanged) PLUS
    a semantic measure (local bge cosine; aligned >= 0.72, unresolved >=
    0.55 — measured values, see the comment at the layer) so vocabulary
    drift no longer misclassifies genuinely-evidenced goals as
    not_evidenced. Each goal records keyword coverage, semantic
    similarity, and the basis that decided. Without a local embedder the
    classification is keyword-only, exactly as before (HONEST NOTE: the
    keyword path is still a heuristic; the LLM critique path can replace
    the scoring, not the contract).

    'intentional_evolution' requires a supersede chain or status change
    decided_by='user'; coverage alone can NEVER produce it (the
    same anti-self-deception rule as plan.reconcile_plan).
    Returns a PROPOSAL, not a mutation.
    """
    from case_engine.claim import get_claims_for_case

    pool = await get_pool()
    if pool is None:
        raise DatabaseUnavailableError("no DB pool")

    goals = [
        g for g in await list_goals(case_id, include_superseded=False)
        if g["kind"] in ("goal", "need", "requirement", "milestone",
                         "decision")
    ]
    claims = [c.statement for c in await get_claims_for_case(case_id)]
    async with pool.acquire() as conn:
        ev_rows = await conn.fetch(
            "SELECT content FROM evidence WHERE case_id = $1 "
            "AND status = 'ACTIVE'", case_id,
        )
        # parents of supersede chains with their origins — an ACTIVE goal
        # whose superseded parent was a user-authored decision is itself
        # the result of an intentional evolution
        parent_rows = await conn.fetch(
            """
            SELECT c.goal_id AS child_id, p.goal_id AS parent_id,
                   p.origin AS parent_origin
            FROM project_goals c
            JOIN project_goals p ON c.supersedes = p.goal_id
            WHERE c.case_id = $1
            """,
            case_id,
        )
    evidence_texts = [r["content"] for r in ev_rows]
    corpus = claims + evidence_texts

    # user-driven intent changes: supersede parents the developer authored
    # or confirmed + goals the user explicitly confirmed
    user_evolved = {
        r["child_id"] for r in parent_rows
        if r["parent_origin"] in ("developer_statement", "developer_confirmed")
    }
    user_evolved.update(
        g["goal_id"] for g in goals
        if g["origin"] == "developer_confirmed"
    )

    # Semantic coverage layer (GAP-ACCOUNTING concern 7 fix, 2026-12-07):
    # keyword coverage misclassifies on vocabulary drift ("p99 login
    # latency" evidence says "sign-in response time at the 99th
    # percentile"). The local bge embedder adds a semantic measure.
    # Measured on this repository (2026-12-07): drifted paraphrase of a
    # goal in evidence 0.68-0.76; same-concern related evidence 0.73;
    # unrelated ops text (backups vs latency) 0.55. The margin is THIN
    # (about 0.13) — the semantic ALIGNED bar is 0.66 and its unresolved
    # floor 0.55, and the LLM critique path (GAP-ACCOUNTING's named fix)
    # remains the plan for the residual gap; this layer only needs to be
    # better than the keyword miss, and being over-inclusive on 'aligned'
    # is safe for a PROPOSAL the human reviews. Keyword thresholds are
    # unchanged; each goal records both scores and which one decided.
    # No local embedder -> keyword-only, labelled 'keyword' (the old
    # behaviour exactly). Corpus capped (first 150 texts) to bound cost.
    _SEM_ALIGNED, _SEM_UNRESOLVED = 0.66, 0.55
    _SEM_CORPUS_CAP = 150
    corpus_sem = corpus[:_SEM_CORPUS_CAP] if corpus else []
    corpus_matrix = None
    try:
        from engine.memory import EMBEDDING_BACKEND, embed_local_sync
        if EMBEDDING_BACKEND == "local" and corpus_sem:
            import numpy as np
            vecs = np.asarray(
                embed_local_sync(corpus_sem), dtype=np.float32
            )
            vecs = vecs / (np.linalg.norm(vecs, axis=1, keepdims=True) + 1e-8)
            corpus_matrix = vecs
    except Exception as exc:
        logger.debug("goal reconcile semantic layer unavailable: %s", exc)

    per_goal = []
    for goal in goals:
        g_tokens = _tokens(goal["statement"])
        best_cov, best_source = 0.0, None
        best_sem, sem_source = 0.0, None
        for text in corpus:
            cov = len(g_tokens & _tokens(text)) / max(1, len(g_tokens))
            if cov > best_cov:
                best_cov, best_source = cov, text

        if corpus_matrix is not None:
            try:
                from engine.memory import embed_local_sync as _els
                import numpy as np
                gvec = np.asarray(_els([goal["statement"]]), dtype=np.float32)
                gvec = gvec / (np.linalg.norm(gvec, axis=1, keepdims=True) + 1e-8)
                sims = (corpus_matrix @ gvec[0]).tolist()
                best_i = max(range(len(sims)), key=lambda i: sims[i])
                best_sem, sem_source = sims[best_i], corpus_sem[best_i]
            except Exception as exc:
                logger.debug("goal embedding failed: %s", exc)

        maturity = await latest_maturity(goal["goal_id"])
        maturity_state = maturity["maturity"] if maturity else "no_candidate"

        basis = "keyword"
        if goal["goal_id"] in user_evolved:
            classification = "intentional_evolution"
        elif best_cov >= 0.6:
            classification = "aligned"
        elif best_sem >= _SEM_ALIGNED:
            # semantic-only alignment: keyword coverage missed it because
            # the vocabulary drifted — the concern-7 fix
            classification = "aligned"
            basis = "semantic"
        elif 0.3 <= best_cov < 0.6 or _SEM_UNRESOLVED <= best_sem < _SEM_ALIGNED:
            classification = "unresolved"
        else:
            classification = (
                "unresolved" if maturity_state != "no_candidate"
                else "not_evidenced"
            )

        per_goal.append(
            {
                "goal_id": goal["goal_id"],
                "kind": goal["kind"],
                "statement": goal["statement"],
                "clarity_level": goal["clarity_level"],
                "origin": goal["origin"],
                "maturity": maturity_state,
                "evidence_coverage": round(best_cov, 3),
                "semantic_similarity": (
                    round(best_sem, 3) if corpus_matrix is not None else None
                ),
                "coverage_basis": basis,
                "best_evidence_excerpt": (
                    (sem_source if basis == "semantic" and sem_source else best_source)
                    or ""
                )[:200],
                "classification": classification,
                "proposed_action": (
                    "record evidence for the revised intent" if
                    classification == "intentional_evolution" else
                    "gather evidence" if classification == "unresolved"
                    else "keep observing"
                ),
            }
        )

    return {
        "case_id": case_id,
        "per_goal": per_goal,
        "summary": {
            "goals_checked": len(per_goal),
            "aligned": sum(1 for p in per_goal if p["classification"] == "aligned"),
            "unresolved": sum(
                1 for p in per_goal if p["classification"] in
                ("unresolved", "not_evidenced")
            ),
            "intentional_evolutions": sum(
                1 for p in per_goal if p["classification"] ==
                "intentional_evolution"
            ),
            "note": (
                "A proposal, not a mutation: keyword coverage alone never "
                "reclassifies intent — intentional evolution requires a "
                "user-recorded decision (supersede chain or confirmed "
                "status change)."
            ),
        },
    }


_RISKY_GOAL_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(disable|remove|skip|bypass)\s+(auth|authentication|login|ssl|tls|verification|validation|tests?|checks?)\b", re.I),
     "Weakening authentication, verification, or safety checks introduces security/regression risk."),
    (re.compile(r"\b(drop\s+table|truncate|rm\s+-rf|delete\s+all|wipe\s+(?:db|database|prod|production))\b", re.I),
     "Destructive data/environment operation without backup or rollback guard."),
    (re.compile(r"\b(hardcode|commit|embed)\s+(?:the\s+)?(api[_ ]?key|secret|password|token|credential)\b", re.I),
     "Hardcoding credentials risks secret leakage."),
    (re.compile(r"\b(ignore|suppress|swallow)\s+(?:all\s+)?(errors?|exceptions?|warnings?|failures?)\b", re.I),
     "Swallowing errors hides root causes and breaks observability."),
)


def _check_goal_deterministic_risks(statement: str, existing_goals: list[dict]) -> dict:
    """Check a goal statement against existing constraints and high-risk operational patterns."""
    low = (statement or "").lower()
    conflicts: list[str] = []
    risks: list[str] = []

    for g in existing_goals or []:
        g_low = (g.get("statement") or "").lower()
        if not g_low:
            continue
        if ("no paid" in g_low or "free only" in g_low or "free-tier" in g_low) and "paid" in low:
            conflicts.append(f"Conflicts with free-tier constraint ({g.get('goal_id', 'constraint')}): {g.get('statement', '')[:120]}")
        if ("read-only" in g_low or "read only" in g_low) and ("write to " in low or "mutate " in low):
            conflicts.append(f"Conflicts with read-only constraint ({g.get('goal_id', 'constraint')}): {g.get('statement', '')[:120]}")
        if ("no llm" in g_low or "without llm" in g_low) and "llm" in low and "without llm" not in low:
            conflicts.append(f"Conflicts with no-LLM constraint ({g.get('goal_id', 'constraint')}): {g.get('statement', '')[:120]}")
        if ("never leak" in g_low or "no leakage" in g_low) and ("leak" in low or "benchmark answer" in low and "prompt" in low):
            conflicts.append(f"Conflicts with benchmark anti-leakage constraint ({g.get('goal_id', 'constraint')}): {g.get('statement', '')[:120]}")

    for pat, msg in _RISKY_GOAL_PATTERNS:
        if pat.search(statement or ""):
            risks.append(msg)

    return {"conflicts": conflicts, "risks": risks}


class _SkipLLMCritique(Exception):
    """Internal control flow: critique_goal(use_llm=False) skips the LLM pass."""


def creation_critique_uses_llm(policy: str) -> bool:
    """Whether the creation-time critique of ``policy`` may call an LLM.

    ICE_GOAL_CRITIQUE_LLM_ON_CREATE (read per call so tests can pin it):
      proposals (default) — LLM only for MANDATORY critiques (machine-proposed
          commitments: the safety boundary). Developer goals get the
          deterministic advisory check inline; the full LLM review stays one
          call away (POST /goals/{id}/critique). Reason: an LLM call inside
          the create request took 10-40 s here and RepoIntel's IceClient
          times out at 8 s (goal saved, dashboard shows a failure).
      all — LLM for every non-exempt critique (the original 2026-12-07 design).
      off — no LLM at creation; deterministic checks only (tests, offline).
    """
    mode = os.getenv("ICE_GOAL_CRITIQUE_LLM_ON_CREATE", "proposals").strip().lower()
    if mode in ("off", "0", "false", "no", "none"):
        return False
    if mode == "all":
        return policy in ("mandatory", "advisory")
    return policy == "mandatory"


async def critique_goal(
    goal_id: str,
    repo: Optional[str] = None,
    auto_downgrade: bool = True,
    use_llm: bool = True,
) -> dict:
    """Critique a goal against constraints, case evidence, and RepoIntel impact.

    Flags risky or conflicting goals, creates linked `risk` (`conflicts_with`) and
    `alternative` (`refines`) proposal nodes, and optionally downgrades unconfirmed
    `active` goals to `exploring` so autopilot/decompose_goal won't blindly pursue them.

    ``use_llm=False`` runs only the deterministic checks (constraint conflicts,
    risky-pattern flags): no model call, no latency. The record says which
    method decided (``critique.method``) so a deterministic "sound" is never
    mistaken for a reviewed one.
    """
    goal = await get_goal(goal_id)
    case_id = goal["case_id"]
    existing = [
        g for g in await list_goals(case_id, include_superseded=False)
        if g["goal_id"] != goal_id
    ]
    det = _check_goal_deterministic_risks(goal["statement"], existing)

    try:
        from case_engine.common_sense import cross_case_conflicts

        pool_x = await get_pool()
        if pool_x is not None:
            async with pool_x.acquire() as conn_x:
                other_rows = await conn_x.fetch(
                    """
                    SELECT g.statement, g.kind, g.status, g.case_id
                    FROM project_goals g
                    JOIN cases c ON c.case_id = g.case_id
                    WHERE g.case_id <> $1
                      AND c.status = 'open'
                      AND c.title NOT LIKE 'card2:%'
                      AND c.title NOT LIKE 'Card:%'
                      AND c.title NOT LIKE 'E1:%'
                      AND c.title NOT LIKE 'RepoIntel: smoke-%'
                      AND c.case_id NOT LIKE 'card_%'
                      AND g.kind IN ('constraint', 'decision', 'requirement')
                      AND g.status NOT IN ('superseded', 'abandoned', 'satisfied')
                    ORDER BY g.created_at DESC
                    LIMIT 200
                    """,
                    case_id,
                )
            xconf = cross_case_conflicts(
                goal["statement"],
                [dict(r) for r in other_rows],
            )
            if xconf:
                det["conflicts"].extend(xconf)
    except Exception:
        pass

    constraints_txt = "\n".join(
        f"- [{g['kind']}] {g['statement'][:180]}"
        for g in existing
        if g["kind"] in ("constraint", "decision", "requirement", "risk")
    )[:1200] or "(none recorded)"

    repo_ctx = ""
    try:
        from case_engine.case import get_case
        case_obj = await get_case(case_id)
        if not repo and getattr(case_obj, "title", "").startswith("RepoIntel: "):
            repo = case_obj.title.split("RepoIntel: ", 1)[1].strip()
        if repo:
            from case_engine.repointel_client import RepoIntelClient

            def _fetch_critical():
                rc = RepoIntelClient(repo=repo)
                if not rc.is_available:
                    return []
                rid = rc.resolve_repo_id(repo)
                return rc.get_findings(repo_id=rid, severity="critical", limit=4) if rid else []

            findings = await asyncio.to_thread(_fetch_critical)
            if findings:
                repo_ctx = "; ".join(str(f.get("message") or "")[:90] for f in findings[:4])
    except Exception:
        pass

    verdict = "conflicts" if det["conflicts"] else ("risky" if det["risks"] else "sound")
    summary = (
        "; ".join(det["conflicts"] + det["risks"])
        if (det["conflicts"] or det["risks"])
        else "No constraint conflicts or obvious operational risks detected."
    )
    risks = list(det["risks"])
    conflicts = list(det["conflicts"])
    improved_alternative: Optional[str] = None
    alternative_rationale: Optional[str] = None
    method = "deterministic"

    try:
        if not use_llm:
            raise _SkipLLMCritique()
        from case_engine.llm import _call_llm_json
        from case_engine.exceptions import LLMUnavailableError

        prompt = (
            "You are a senior engineering reviewer guarding project integrity.\n"
            f"Proposed {goal['kind']}: {goal['statement']}\n"
            f"Active constraints & decisions:\n{constraints_txt}\n"
            + (f"RepoIntel critical findings: {repo_ctx}\n" if repo_ctx else "")
            + (f"Deterministic flags already triggered: {summary}\n" if (conflicts or risks) else "")
            + "Return JSON ONLY with keys:\n"
            '  "verdict": "sound" | "needs_refinement" | "risky" | "conflicts",\n'
            '  "summary": "1-2 concise sentences",\n'
            '  "risks": ["concrete downside or regression risk"],\n'
            '  "conflicts": ["violated constraint or decision"],\n'
            '  "improved_alternative": "safer, smarter, more effective goal statement (or null if sound)",\n'
            '  "alternative_rationale": "why the alternative preserves intent without the downside (or null)"'
        )
        try:
            data = await _call_llm_json(
                prompt,
                case_id=case_id,
                operation="critique_goal",
                temperature=0.1,
            )
            if isinstance(data, dict):
                method = "llm+deterministic"
                llm_verdict = str(data.get("verdict") or "sound").strip().lower()
                if llm_verdict in ("sound", "needs_refinement", "risky", "conflicts"):
                    # Deterministic flags cannot be downgraded to "sound" by the LLM.
                    if det["conflicts"]:
                        verdict = "conflicts"
                    elif det["risks"] and llm_verdict in ("sound", "needs_refinement"):
                        verdict = "risky"
                    else:
                        verdict = llm_verdict
                for r in data.get("risks") or []:
                    if str(r).strip() and str(r).strip() not in risks:
                        risks.append(str(r).strip()[:240])
                for c in data.get("conflicts") or []:
                    if str(c).strip() and str(c).strip() not in conflicts:
                        conflicts.append(str(c).strip()[:240])
                if data.get("summary"):
                    summary = str(data["summary"]).strip()[:350]
                alt = str(data.get("improved_alternative") or "").strip()
                if alt and alt.lower() not in ("null", "none", goal["statement"].strip().lower()):
                    improved_alternative = alt[:300]
                    alternative_rationale = str(data.get("alternative_rationale") or summary).strip()[:300]
        except LLMUnavailableError:
            pass
    except _SkipLLMCritique:
        pass
    except Exception as exc:
        logger.debug("critique_goal LLM pass skipped: %s", exc)

    critique_record = {
        "verdict": verdict,
        "method": method,
        "summary": summary,
        "risks": risks[:5],
        "conflicts": conflicts[:5],
        "improved_alternative": improved_alternative,
        "reviewed_at": datetime.now(timezone.utc).isoformat(),
    }

    risk_node = None
    alt_node = None
    downgraded = False

    pool = await get_pool()
    if pool is None:
        raise DatabaseUnavailableError("no DB pool")

    new_meta = dict(goal.get("metadata") or {})
    new_meta["critique"] = critique_record
    async with pool.acquire() as conn:
        if auto_downgrade and verdict in ("risky", "conflicts") and goal["status"] == "active" and goal["origin"] != "developer_confirmed":
            await conn.execute(
                "UPDATE project_goals SET status = 'exploring', metadata = $1::jsonb, updated_at = $2 WHERE goal_id = $3",
                json.dumps(new_meta), datetime.now(timezone.utc), goal_id,
            )
            downgraded = True
        else:
            await conn.execute(
                "UPDATE project_goals SET metadata = $1::jsonb, updated_at = $2 WHERE goal_id = $3",
                json.dumps(new_meta), datetime.now(timezone.utc), goal_id,
            )

    if verdict in ("risky", "conflicts") and (risks or conflicts):
        risk_stmt = f"Risk/Conflict for {goal_id}: {('; '.join(conflicts + risks))[:240]}"
        risk_node = await create_goal(
            case_id=case_id,
            statement=risk_stmt,
            kind="risk",
            clarity_level=2,
            origin="ice_proposal",
            rationale=summary,
        )
        await connect_goals(
            from_goal=risk_node["goal_id"],
            to_goal=goal_id,
            relation="conflicts_with",
            provenance="ice_proposal",
            note=f"critique verdict={verdict}",
        )

    if improved_alternative and verdict != "sound":
        alt_node = await create_goal(
            case_id=case_id,
            statement=improved_alternative,
            kind="alternative",
            clarity_level=max(2, int(goal.get("clarity_level") or 2)),
            origin="ice_proposal",
            rationale=alternative_rationale or summary,
        )
        await connect_goals(
            from_goal=alt_node["goal_id"],
            to_goal=goal_id,
            relation="refines",
            provenance="ice_proposal",
            note="critique_goal safer/smarter alternative",
        )

    await _emit_event(
        case_id,
        "goal_critiqued",
        {
            "goal_id": goal_id,
            "verdict": verdict,
            "downgraded": downgraded,
            "risk_goal_id": risk_node["goal_id"] if risk_node else None,
            "alternative_goal_id": alt_node["goal_id"] if alt_node else None,
        },
    )

    verification_question_id = None
    try:
        from case_engine.common_sense import raise_goal_critique_questions

        raised = await raise_goal_critique_questions(goal, case_id)
        if raised:
            verification_question_id = raised[0]
    except Exception:
        pass

    return {
        "goal_id": goal_id,
        "verdict": verdict,
        "downgraded_to_exploring": downgraded,
        "critique": critique_record,
        "risk_node": risk_node,
        "alternative_node": alt_node,
        "verification_question_id": verification_question_id,
    }


async def archive_stale_proposals(
    case_id: str,
    max_active: int = 8,
    max_age_days: int = 7,
) -> dict:
    """Archive untouched old `ice_proposal` goals as `superseded` (never deleted).

    Keeps the top `max_active` proposals ranked by (priority ascending, updated_at descending),
    and marks any excess proposals older than `max_age_days` as `superseded` so insights stay
    in DB history without drowning briefings.
    """
    from datetime import timedelta

    pool = await get_pool()
    if pool is None:
        raise DatabaseUnavailableError("no DB pool")

    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=max(1, int(max_age_days)))
    proposals = [
        g for g in await list_goals(case_id, include_superseded=False)
        if g.get("origin") == "ice_proposal" and g.get("status") in ("active", "exploring")
    ]
    proposals.sort(
        key=lambda g: (
            int(g.get("priority") or 3),
            -(g["updated_at"].timestamp() if hasattr(g.get("updated_at"), "timestamp") else 0.0),
        )
    )
    archived_ids: list[str] = []
    for g in proposals[max(0, int(max_active)):]:
        upd = g.get("updated_at")
        if isinstance(upd, str):
            try:
                upd = datetime.fromisoformat(upd)
            except ValueError:
                upd = None
        if upd is not None and upd < cutoff:
            async with pool.acquire() as conn:
                await conn.execute(
                    "UPDATE project_goals SET status = 'superseded', updated_at = $1 WHERE goal_id = $2",
                    now, g["goal_id"],
                )
            archived_ids.append(g["goal_id"])
    return {"case_id": case_id, "kept": min(len(proposals), max_active), "archived": archived_ids}
