"""CI-2: the generative observer — the knowledge source the system has
never had (COLLABORATIVE_INTELLIGENCE_PLAN §3 CI-2).

On its own trigger, with the whole project in view, ask the LLM an OPEN
question no template contains — through a DPP-sampled perspective, with
every observation bound to evidence by the referee rule before it counts.
Not a new agent, not a new store: one knowledge source in the existing
autopilot, one prompt family (generative_observer v1), one consumer chain
(epistemic opportunities -> workspace attention).

Silence is a decision: an empty observation set is a recorded outcome,
never a failure. Volume is never rewarded.
"""
import logging
import random
from typing import Any, Optional

logger = logging.getLogger(__name__)

# The perspective pool (the review's list, adopted; the last one is this
# project's own question, asked continuously).
PERSPECTIVES: tuple[str, ...] = (
    "principal architect: you own the overall design and its trade-offs",
    "reliability engineer: you care about failure modes, recovery and silent breaks",
    "product thinker: you care about users, workflows and what the project is FOR",
    "ordinary user: you just want the thing to work; mystery is a defect",
    "security reviewer: you trust nothing until it is checked",
    "performance engineer: you care about cost, latency and waste",
    "future maintainer: you inherit this code next year, cold",
    "researcher: you ask what this project could learn from other fields",
    "cognitive architecture reviewer: are memory, attention, curiosity and "
    "learning actually cooperating here, or merely coexisting?",
)

# The triage ladder (the review's classification, adopted verbatim).
_LADDER = (
    "defect", "missing_capability", "architectural_concern",
    "improvement_opportunity", "interesting_possibility", "human_decision",
)
_CLASS_FOR_KIND = {
    "defect": "defect",
    "missing_capability": "missing_capability",
    "architectural_concern": "architectural_concern",
    "improvement_opportunity": "opportunity",
    "interesting_possibility": "opportunity",
    "human_decision": "opportunity",  # outcome needs_human at creation
}


def _perspective_tokens(p: str) -> set[str]:
    import re

    return {t for t in re.findall(r"[a-z]{3,}", p.lower())}


def _similarity(a: str, b: str) -> float:
    if a == b:
        return 1.0
    ta, tb = _perspective_tokens(a), _perspective_tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


_RECENT_PERSPECTIVES: list[str] = []  # last two used (the refractory)


def select_perspective(interests: list[dict[str, Any]]) -> str:
    """DPP-sample ONE perspective; standing interests steer the relevance
    (the seed set — CI-1B's promise that a persisted interest changes what
    is looked at next). The last two perspectives are dampened (a semantic
    refractory, the workspace's own rule) so consecutive passes vary —
    variety across time, determinism per state."""
    from serendipity.diversity import dpp_select

    rel: dict[str, float] = {}
    for p in PERSPECTIVES:
        toks = _perspective_tokens(p)
        boost = 0.0
        for i in interests or []:
            itoks = _perspective_tokens(str(i.get("topic") or ""))
            if itoks:
                overlap = len(toks & itoks) / max(1, len(itoks))
                boost = max(boost, overlap)
        rel[p] = 0.5 + 0.5 * min(1.0, boost)
        if p in _RECENT_PERSPECTIVES:
            rel[p] *= 0.35  # refractory: recently used perspectives rest
    try:
        picked = dpp_select(
            list(PERSPECTIVES), rel, _similarity, k=1, lambda_mult=0.6,
        )
        if picked:
            chosen = picked[0]
            _RECENT_PERSPECTIVES.insert(0, chosen)
            del _RECENT_PERSPECTIVES[2:]
            return chosen
    except Exception as exc:  # DPP unavailable -> seeded fallback, still varied
        logger.debug("perspective DPP failed (%s); rotating deterministically", exc)
    chosen = PERSPECTIVES[random.randrange(len(PERSPECTIVES))]
    _RECENT_PERSPECTIVES.insert(0, chosen)
    del _RECENT_PERSPECTIVES[2:]
    return chosen


async def build_observer_context(case_id: str, repo: Optional[str]) -> str:
    """The whole project in view, bounded (~900 chars). Atlas + goals +
    open opportunities + standing interests + recent outcomes."""
    parts: list[str] = []
    try:
        from case_engine.atlas import build_atlas

        atlas = await build_atlas(case_id, repo=repo)
        stats = atlas.get("stats", {}) or {}
        mods = atlas.get("modules", []) or []
        parts.append(
            f"Atlas: {stats.get('module_count', 0)} modules / "
            f"{stats.get('subsystem_count', stats.get('structural') or 0)} subsystems"
        )
        if mods:
            hot = sorted(
                mods,
                key=lambda m: -(len(m.get("open_questions") or []) + len(m.get("active_goals") or [])),
            )[:4]
            parts.append(
                "Active surface: " + "; ".join(
                    f"{m.get('label', '?')} "
                    f"({len(m.get('active_goals') or [])} goals, "
                    f"{len(m.get('open_questions') or [])} open questions)"
                    for m in hot
                )
            )
    except Exception as exc:
        logger.debug("observer context: atlas unavailable: %s", exc)

    try:
        from case_engine.goals import list_goals

        goals = [g for g in await list_goals(case_id) if g.get("status") == "active"]
        if goals:
            parts.append(
                "Goals: " + " | ".join(
                    str(g.get("statement"))[:60] for g in goals[:4]
                )
            )
    except Exception:
        pass

    try:
        from case_engine.opportunity import open_opportunities

        opps = await open_opportunities(case_id, limit=3)
        if opps:
            parts.append(
                "Open noticings: " + " | ".join(
                    f"[{o['classification']}] {o['observation'][:60]}" for o in opps
                )
            )
    except Exception:
        pass

    try:
        from case_engine.knowledge import open_interests

        interests = await open_interests(limit=3)
        if interests:
            parts.append(
                "Standing interests: " + " | ".join(
                    str(i.get("topic"))[:40] for i in interests
                )
            )
    except Exception:
        pass

    try:
        from case_engine.outcome_ledger import read_outcomes_pg

        rows = await read_outcomes_pg(limit=40)
        if rows:
            helped = sum(1 for r in rows if r.get("outcome") == "helped")
            parts.append(f"Recent outcomes: {len(rows)} rows, {helped} helped")
    except Exception:
        pass

    if repo:
        parts.append(f"Repo attached: {repo}")
    return "\n".join(parts)[:900] or "No project context available."


async def observe_generatively(
    case_id: str,
    repo: Optional[str] = None,
    max_observations: int = 5,
) -> dict[str, Any]:
    """One generative pass. Every observation returns GROUNDED (code
    evidence attached) or SPECULATIVE (carrying its discriminating test);
    human_decision items are born needs_human. Silence is recorded."""
    from case_engine.llm import _call_llm_json, llm_available
    from case_engine.prompts import get_prompt

    if not llm_available():
        return {"status": "unavailable", "reason": "no llm", "case_id": case_id}

    version, template = get_prompt("generative_observer")

    try:
        from case_engine.knowledge import open_interests

        interests = await open_interests(limit=3)
    except Exception:
        interests = []
    interests_txt = "; ".join(
        str(i.get("topic"))[:40] for i in interests
    ) or "none yet"

    perspective = select_perspective(interests)
    context = await build_observer_context(case_id, repo)
    prompt = template.format(
        context=context, interests=interests_txt,
        perspective=perspective, max_observations=max_observations,
    )

    data = await _call_llm_json(
        prompt,
        system_prompt=(
            "You are the standing observer of a real software project. "
            "Observations must be specific to THIS project and checkable. "
            "Return ONLY JSON. Silence is acceptable; padding never is."
        ),
        role="GENERATOR",
        operation="generative_observer",
        prompt_id="generative_observer",
        prompt_version=version,
        temperature=0.5,
        case_id=case_id,
    )
    raw = [o for o in ((data or {}).get("observations") or []) if isinstance(o, dict)]
    raw = raw[:max_observations]

    if not raw:
        # silence is a decision — recorded, not an error
        try:
            from case_engine.outcome_ledger import record_outcome_pg

            await record_outcome_pg(
                mechanism="generative_observer", case_id=case_id,
                target_key=perspective.split(":")[0],
                outcome="neutral", delta=0.0, cost=1,
                metadata={"perspective": perspective, "silence": True},
                need="generative observation pass", source="generative_observer",
            )
        except Exception:
            pass
        return {
            "status": "silent", "case_id": case_id, "perspective": perspective,
            "observations": 0, "grounded": 0, "speculative": 0,
            "human_decisions": 0, "silence": True,
        }

    # the referee: RepoIntel grades every hint before anything counts
    client = None
    if repo:
        try:
            from case_engine.collaboration import _safe_repo_client

            client = _safe_repo_client(repo)
        except Exception:
            client = None

    grounded: list[dict[str, Any]] = []
    speculative: list[dict[str, Any]] = []
    human_decisions = 0
    admitted = 0
    for o in raw:
        text = str(o.get("observation") or "").strip()
        if not text:
            continue
        kind = str(o.get("kind") or "").strip() or "architectural_concern"
        if kind not in _LADDER:
            kind = "architectural_concern"
        hint = str(o.get("evidence_hint") or o.get("check") or "").strip()[:160]
        entry = {
            "kind": kind,
            "observation": text[:400],
            "why": str(o.get("why_it_matters") or "")[:160],
            "evidence_hint": hint,
        }
        hits: list[dict[str, Any]] = []
        if client and hint:
            try:
                import asyncio as _aio

                found = await _aio.to_thread(client.search_code, hint[:120], repo, 2)
                hits = [
                    {
                        "file_path": h.get("file_path") or h.get("file") or "?",
                        "line_start": h.get("line_start") or h.get("line"),
                    }
                    for h in (found or [])[:2]
                ]
            except Exception:
                hits = []
        if hits:
            entry["evidence"] = hits
            grounded.append(entry)
        else:
            entry["discriminating_test"] = str(o.get("check") or hint)[:240]
            speculative.append(entry)

    # record: one row per noticing, deduped by the store itself
    from case_engine.opportunity import record_opportunity, resolve_opportunity
    recorded_ids: list[int] = []
    for g in grounded:
        try:
            row = await record_opportunity(
                case_id, f"[generative:{g['kind']}] {g['observation'][:220]}",
                origin=f"generative:{perspective.split(':')[0]}",
                classification=_CLASS_FOR_KIND.get(g["kind"], "architectural_concern"),
                significance=0.55,
                evidence=g.get("evidence"),
            )
            if row:
                recorded_ids.append(row["opp_id"])
                admitted += 1
                if g["kind"] == "human_decision" and row.get("opp_id"):
                    await resolve_opportunity(
                        case_id, row["opp_id"], "needs_human",
                        note="the observer judged this a human call",
                    )
                    human_decisions += 1
        except Exception as exc:
            logger.warning("generative observer: record failed: %s", exc)
    for sp in speculative:
        try:
            row = await record_opportunity(
                case_id, f"[generative:{sp['kind']}] {sp['observation'][:220]}",
                origin=f"generative:{perspective.split(':')[0]}",
                classification=_CLASS_FOR_KIND.get(sp["kind"], "architectural_concern"),
                significance=0.4,
                discriminating_test=sp.get("discriminating_test"),
            )
            if row:
                recorded_ids.append(row["opp_id"])
                admitted += 1
                if sp["kind"] == "human_decision" and row.get("opp_id"):
                    await resolve_opportunity(
                        case_id, row["opp_id"], "needs_human",
                        note="the observer judged this a human call",
                    )
                    human_decisions += 1
        except Exception as exc:
            logger.warning("generative observer: record failed: %s", exc)

    any_new = admitted > 0
    try:
        from case_engine.outcome_ledger import record_outcome_pg

        await record_outcome_pg(
            mechanism="generative_observer", case_id=case_id,
            target_key=perspective.split(":")[0],
            outcome="helped" if any_new else "neutral",
            delta=1.0 if any_new else 0.0, cost=1,
            metadata={
                "perspective": perspective,
                "grounded": len(grounded), "speculative": len(speculative),
                "admitted_new": admitted,
            },
            need="generative observation pass", source="generative_observer",
        )
    except Exception:
        pass

    return {
        "status": "observed",
        "case_id": case_id,
        "perspective": perspective,
        "observations": len(raw),
        "grounded": len(grounded),
        "speculative": len(speculative),
        "human_decisions": human_decisions,
        "admitted_new": admitted,
        "details": {"grounded": grounded, "speculative": speculative},
    }
