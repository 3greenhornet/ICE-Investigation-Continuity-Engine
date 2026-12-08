"""case_engine/project_observer.py — the Project Observer (ECOSYSTEM §7.5).

Five duties: **understand** (the Atlas), **observe** (what changed in
architecture/implementation/goals), **question** (missing knowledge,
questionable assumptions, contradictions, possibilities), **challenge**
(the project's direction, including ICE's own proposals), **learn**
(did its observations help). It FEEDS the existing curiosity, attention,
induction and autopilot mechanisms — it does not replace them, and it
owns no store (§5.0: no new silo).

Cycle (`observe_case`):
  1. build the Atlas (structural when RepoIntel is attached, derived
     otherwise) + staleness against the repo's current commit;
  2. run the §7.4 rule table (`atlas.atlas_questions`) for structural
     questions;
  3. compare against the case's CURRENT open questions — a question
     already asked is not re-asked (economy of presence; the question
     protocol's dedup also enforces this at the row level);
  4. new observations become (a) workspace-candidate dicts (attention
     competition decides whether they matter) and (b) — above a
     severity floor — real questions through the question protocol,
     routed per §5.5;
  5. the outcome lands in the outcome ledger via the question
     protocol's own write (questions.py already records outcomes), so
     the observer learns which observations were worth raising.

Silence is a legitimate outcome (§5.5's three modes): when the Atlas
produces no rules firing, the observer reports rest, not noise.
"""

from __future__ import annotations

import logging
from typing import Any, Optional

from db.connection import get_pool

logger = logging.getLogger(__name__)

# Severity floor for raising a REAL question (below it, the observation
# stays a workspace candidate only — mode 'queue and summarise' rather
# than 'interrupt'). The floor itself is a named, measured-in-principle
# parameter (see benchmarks/param_sweeps.py, sweep `observer_severity_floor`).
DEFAULT_SEVERITY_FLOOR = 0.5

# How many observer questions may be raised per cycle (anti-flood).
MAX_QUESTIONS_PER_CYCLE = 3


async def resolve_severity_floor(case_id: str) -> float:
    """The floor, resolved through the adaptive-parameter engine.

    Precedence: env override > measured value (adaptive_params) > the
    documented default. The dynamic ramp is NOT applied to the floor —
    the observer's economy of presence is the point, and a complexity
    ramp would make quiet cases noisier; the sweep harness tunes the
    base value instead (see benchmarks/param_sweeps.py).
    """
    try:
        from case_engine.adaptive_params import get_param
        res = await get_param("observer_severity_floor")
        return float(res["value"])
    except Exception:
        return DEFAULT_SEVERITY_FLOOR


async def observe_case(
    case_id: str,
    repo: Optional[str] = None,
    severity_floor: Optional[float] = None,
    raise_questions: bool = True,
) -> dict[str, Any]:
    """One observer cycle: understand → question → (maybe) raise.

    Deterministic (no LLM). Returns the observation report:
      atlas        — the built Living Project Model (a view; not stored)
      staleness    — repo-moved-since-built check
      observations — every rule that fired (with severity + rule id)
      candidates   — workspace-candidate dicts for the attention layer
      questions    — the questions actually raised (empty when silent)
      mode         — 'silent' | 'queued' | 'raised' (the §5.5 modes)
    """
    from case_engine.atlas import atlas_questions, atlas_staleness, build_atlas

    if severity_floor is None:
        severity_floor = await resolve_severity_floor(case_id)
    atlas = await build_atlas(case_id, repo)

    # Staleness against the live repo commit, when a repo is attached.
    staleness: dict[str, Any] = {"stale": False}
    current_commit: Optional[str] = None
    if repo:
        try:
            from case_engine.collaboration import _repo_freshness, _safe_repo_client
            client = _safe_repo_client(repo)
            if client:
                fresh = _repo_freshness(client, repo)
                current_commit = fresh.get("commit_hash")
                staleness = atlas_staleness(atlas, current_commit)
        except Exception as exc:
            logger.debug("observer: freshness check failed: %s", exc)
    if staleness.get("stale"):
        atlas["_staleness_note"] = staleness["note"]

    observations = atlas_questions(atlas)
    if staleness.get("stale"):
        observations.insert(0, {
            "rule": "stale_atlas",
            "question": (
                "The repository moved since the project model was built "
                f"({staleness.get('atlas_commit', '?')[:12]} → "
                f"{staleness.get('current_commit', '?')[:12]}); earlier module-level "
                "understanding may be outdated — rebuild and re-check affected goals?"
            ),
            "severity": 0.8,
        })

    # Never re-ask what the case is already asking.
    already_asked = await _open_question_texts(case_id)
    fresh = [
        o for o in observations
        if not _text_seen(o["question"], already_asked)
    ]

    # Every fresh noticing ALSO lands in the epistemic-opportunities record
    # (CI-1A) — the store the workspace attention pass, self-exam, discovery
    # and the briefing all read. This is the consumer hand-off the observer
    # was missing (the consumed=0 defect): a candidate dict returned to an
    # API caller never entered the attention competition. Dedup means
    # re-noticing an open item is a no-op; `consumed` counts rows actually
    # admitted this cycle.
    consumed = 0
    try:
        from case_engine.opportunity import (
            CLASSIFICATION_FOR_RULE,
            record_opportunity,
        )
        for o in fresh:
            recorded = await record_opportunity(
                case_id,
                o["question"],
                origin=f"observer:{o['rule']}",
                classification=CLASSIFICATION_FOR_RULE.get(
                    o["rule"], "architectural_concern"
                ),
                significance=float(o.get("severity", 0.3)),
                evidence=[{"rule": o["rule"], "node": o.get("node")}],
                observed_seq=None,
            )
            if recorded is not None:
                consumed += 1
    except Exception as exc:  # one bad landing must not kill the cycle
        logger.warning("observer: opportunity recording failed: %s", exc)


    # Workspace candidates: every fresh observation competes for attention.
    candidates = [
        {
            "id": f"observer_{o['rule']}_{abs(hash(o['question'])) % 10_000}",
            "content": o["question"],
            "item_type": "architectural_observation",
            "source": "project_observer",
            "urgency": float(o.get("severity", 0.3)),
            "internal_activation": float(o.get("severity", 0.3)),
            "origin": f"observer_{o['rule']}",
            "activated_by": "atlas_rule",
        }
        for o in fresh
    ]

    # Questions: only above the floor, capped, routed by rule type.
    raised: list[dict[str, Any]] = []
    if raise_questions:
        from case_engine.questions import create_question
        for o in fresh:
            if len(raised) >= MAX_QUESTIONS_PER_CYCLE:
                break
            if float(o.get("severity", 0)) < severity_floor:
                continue
            recipient, answerability = _route_for_rule(o["rule"])
            try:
                q = await create_question(
                    case_id=case_id,
                    question=o["question"],
                    reason=f"project_observer rule {o['rule']} "
                           f"(severity {o.get('severity', 0):.2f})",
                    trigger="atlas_rebuild",
                    evidence=[{"rule": o["rule"], "node": o.get("node")}],
                    recipient=recipient,
                    answerability=answerability,
                    urgency="normal" if o.get("severity", 0) < 0.7 else "high",
                    created_by="ice_observer",
                )
                raised.append({"question_id": q.get("question_id"),
                               "rule": o["rule"], "question": o["question"]})
            except Exception as exc:
                # The sweep found the silent-swallow class of bug; the
                # failure is now VISIBLE in the report (never re-raised —
                # one bad rule must not kill the cycle).
                logger.warning("observer: raise failed for %s: %s", o["rule"], exc)
                raised.append({"rule": o["rule"], "error": str(exc)[:160]})

    mode = "raised" if raised else ("queued" if candidates else "silent")
    return {
        "case_id": case_id,
        "repo": repo,
        "atlas": atlas,
        "staleness": staleness,
        "observations": observations,
        "candidates": candidates,
        "questions": raised,
        "mode": mode,
        "consumed": consumed,
        "atlas_version": atlas.get("atlas_version"),
    }


def _route_for_rule(rule: str) -> tuple[str, str]:
    """§5.5 routing per rule type (deterministic; no LLM).

    Returns (recipient, answerability) with BOTH values inside the
    question protocol's vocabularies (QUESTION_RECIPIENTS /
    ANSWERABILITY). Found by the param-sweep harness: the first version
    returned answerability='repointel', which is not in ANSWERABILITY
    ("tool", "memory", "user") — create_question raised ValueError and
    the observer silently never raised ANY question, at any floor.
    """
    if rule in ("stale_atlas", "non_structural_atlas"):
        return "repointel", "tool"               # structural truth lives there
    if rule == "goal_without_module":
        return "user", "user"                    # scoping is the developer's call
    if rule in ("contradiction_without_question", "thin_subsystem",
                "questioned_but_unlinked"):
        return "ice", "memory"                   # answerable from ICE's own state
    return "agent", "tool"


async def _open_question_texts(case_id: str) -> list[str]:
    pool = await get_pool()
    if pool is None:
        return []
    try:
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT question FROM case_questions "
                "WHERE case_id=$1 AND status IN ('raised','investigating')",
                case_id,
            )
        return [r["question"] or "" for r in rows]
    except Exception:
        return []


def _text_seen(new: str, existing: list[str]) -> bool:
    """Cheap containment check: a rule re-firing on the same node is not new."""
    new_l = (new or "").lower()
    for txt in existing:
        t = (txt or "").lower()
        # same 60-char window is enough for rule-generated questions
        if new_l[:60] and new_l[:60] in t:
            return True
    return False
