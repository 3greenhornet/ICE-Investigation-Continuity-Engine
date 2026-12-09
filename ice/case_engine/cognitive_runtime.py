"""case_engine/cognitive_runtime.py — CI-PG: the persistent cognitive tick.

The user's architectural principle (2026-12-09): *initiative must emerge
from the intelligence itself; it must not be simulated by an increasingly
elaborate list of predefined tasks.* A scheduler can give ICE
opportunities to think; THIS module decides, from the project's own
condition, when thinking is warranted and what kind.

It owns almost nothing — one key/value row per case (pg_runtime_state)
holding its cadence, cursor and last decision. Everything else stays in
the single existing stores: noticings in epistemic_opportunities,
requests in the ONE request queue, lessons in the knowledge index.

The loop (one tick):

    1. PRESSURE   — computed from state, never from a schedule:
                    question aging, contradiction backlog, neglected
                    goals, stale model, feed backlog, risk backlog.
    2. ROUTE      — the dominant pressure picks the KIND of cognition
                    (a scored decision with a recorded trace, not a
                    cron line).
    3. ACT        — the chosen actor runs inside honest budgets; every
                    outcome is recorded, including "held: stable".
    4. ADAPT      — cadence backs off in silence (silence is signal)
                    and snaps forward on activity.

Hari's TickRunner contributed the pattern (pressure-checked periodic
wakeup); the pressures here are project-shaped, not conversational
affect — and the legacy engine/volition_engine.py stays unwired
(GAP §F ruling unchanged).
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
from datetime import datetime, timezone
from typing import Any, Optional

logger = logging.getLogger(__name__)

ICE_RUNTIME_FLOOR = float(os.getenv("ICE_RUNTIME_FLOOR", "0.30"))
CADENCE_MIN_SECONDS = 60
CADENCE_MAX_SECONDS = 6 * 3600
CADENCE_DEFAULT_SECONDS = 300
BACKOFF = 1.5
SNAP_FORWARD = 2.0

# Routing table: pressure source -> the kind of cognition it justifies.
# contradiction_backlog routes to adjudication deliberately: unresolved
# contradictions reach the noticing store as risk rows (observer rule
# contradiction_without_question); aging + challenge is the honest
# treatment, not a second contradiction engine.
ROUTE = {
    "question_aging": "adjudicate",
    "contradiction_backlog": "adjudicate",
    "risk_backlog": "adjudicate",
    "neglected_goals": "goal_maturity",
    "stale_model": "observe_architecture",
    "feed_backlog": "consume_feed",
}
ROUTE_DEFAULT = "problemogenesis"


# ---------------------------------------------------------------------------
# State (pg_runtime_state — the runtime's only owned store)
# ---------------------------------------------------------------------------

def _state_key(case_id: str) -> str:
    return f"runtime:{case_id}"


async def load_state(case_id: str) -> dict[str, Any]:
    from db.connection import get_pool

    pool = await get_pool()
    if pool is None:
        return {}
    try:
        async with pool.acquire() as conn:
            import json

            raw = await conn.fetchval(
                "SELECT value FROM pg_runtime_state WHERE key=$1",
                _state_key(case_id),
            )
            return json.loads(raw) if raw else {}
    except Exception:
        return {}


async def save_state(case_id: str, state: dict[str, Any]) -> None:
    from db.connection import get_pool

    pool = await get_pool()
    if pool is None:
        return
    try:
        import json

        async with pool.acquire() as conn:
            await conn.execute(
                "INSERT INTO pg_runtime_state (key, value, updated_at) "
                "VALUES ($1, $2::jsonb, now()) ON CONFLICT (key) DO UPDATE "
                "SET value=$2::jsonb, updated_at=now()",
                _state_key(case_id), json.dumps(state, default=str),
            )
    except Exception as exc:
        logger.warning("runtime state save failed: %s", exc)


# ---------------------------------------------------------------------------
# Pressure: when is thinking warranted?
# ---------------------------------------------------------------------------

def _cap(x: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, x))


async def compute_cognitive_pressure(
    case_id: str, repo: Optional[str] = None,
    state: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """The project's own condition, as pressures. Named for the
    conversation that specified them — each source maps to a reason to
    think, and none of them is a schedule."""
    from db.connection import get_pool

    state = state or {}
    p: dict[str, float] = {
        "question_aging": 0.0, "contradiction_backlog": 0.0,
        "neglected_goals": 0.0, "stale_model": 0.0,
        "feed_backlog": 0.0, "risk_backlog": 0.0,
    }
    pool = await get_pool()
    if pool is not None:
        try:
            async with pool.acquire() as conn:
                row = await conn.fetchrow(
                    """
                    SELECT
                      (SELECT COALESCE(EXTRACT(EPOCH FROM (now() - MIN(created_at)))
                               / (7 * 86400), 0)
                         FROM epistemic_opportunities
                        WHERE case_id=$1 AND outcome IN ('open','needs_human')) AS aging,
                      (SELECT COUNT(*) FROM contradictions
                        WHERE case_id=$1 AND status='active') AS contradictions,
                      (SELECT COUNT(*) FROM project_goals
                        WHERE case_id=$1 AND status='active'
                          AND updated_at < now() - interval '14 days') AS stale_goals,
                      (SELECT COUNT(*) FROM epistemic_opportunities
                        WHERE case_id=$1 AND outcome IN ('open','needs_human')
                          AND classification='risk') AS risks
                    """,
                    case_id,
                )
                p["question_aging"] = _cap(float(row["aging"] or 0.0))
                p["contradiction_backlog"] = _cap(float(row["contradictions"] or 0) / 5.0)
                p["neglected_goals"] = _cap(float(row["stale_goals"] or 0) / 3.0)
                p["risk_backlog"] = _cap(float(row["risks"] or 0) / 5.0)
        except Exception as exc:
            logger.warning("pressure query degraded: %s", exc)

    # stale model: carried by the runtime's own last observation (a full
    # atlas build per tick would be its own cost); unknown until the
    # first observation runs — unknown is worth half a reason to look.
    if state.get("atlas_stale") is True:
        p["stale_model"] = 1.0
    elif state.get("atlas_stale") is None:
        p["stale_model"] = 0.5

    # feed backlog: events behind the persisted cursor; an unreachable
    # feed is honestly 0 (cannot know), never a fabricated backlog.
    cursor = int(state.get("repointel_feed_cursor") or 0)
    if repo:
        try:
            from case_engine.collaboration import _safe_repo_client

            client = _safe_repo_client(repo)
            if client is not None:
                rid = client.resolve_repo_id(repo) if hasattr(client, "resolve_repo_id") else None
                if hasattr(client, "get_events_head"):
                    head_kw = {"repo_id": rid} if rid else {}
                    head = await asyncio.to_thread(client.get_events_head, **head_kw) or {}
                    if not head.get("unavailable"):
                        latest = int(head.get("latest_seq") or head.get("seq") or cursor)
                        p["feed_backlog"] = _cap((latest - cursor) / 20.0)
                else:
                    feed_kw: dict[str, Any] = {"since": cursor, "limit": 1}
                    if rid:
                        feed_kw["repo_id"] = rid
                    page = await asyncio.to_thread(client.get_events_since, **feed_kw) or {}
                    if not page.get("unavailable"):
                        latest = int(page.get("latest_seq") or page.get("next_cursor") or cursor)
                        p["feed_backlog"] = _cap((latest - cursor) / 20.0)
        except Exception:
            pass

    vals = [v for v in p.values()]
    composite = _cap(max(vals) * 0.6 + (sum(vals) / len(vals)) * 0.4)
    return {"sources": p, "composite": round(composite, 4)}


def route_pressure(pressure: dict[str, Any]) -> tuple[str, str]:
    """The dominant source picks the kind of cognition — with the reason."""
    sources: dict[str, float] = pressure.get("sources", {})
    if not sources:
        return ROUTE_DEFAULT, "no pressure source readable"
    dominant = max(sources.items(), key=lambda kv: (kv[1], -list(sources).index(kv[0])))
    if dominant[1] <= 0.0:
        return ROUTE_DEFAULT, "all pressure sources at zero — default to generation"
    return ROUTE.get(dominant[0], ROUTE_DEFAULT), (
        f"dominant pressure: {dominant[0]}={dominant[1]:.2f}"
    )


# ---------------------------------------------------------------------------
# Actors: the kinds of thinking a tick can do
# ---------------------------------------------------------------------------

async def _act_adjudicate(case_id: str, repo: Optional[str],
                          state: dict[str, Any]) -> dict[str, Any]:
    from case_engine.problemogenesis import adjudicate_open

    return await adjudicate_open(case_id)


async def _act_problemogenesis(case_id: str, repo: Optional[str],
                               state: dict[str, Any]) -> dict[str, Any]:
    from case_engine.problemogenesis import run_problemogenesis

    return await run_problemogenesis(case_id, repo, llm=False)


async def _act_goal_maturity(case_id: str, repo: Optional[str],
                             state: dict[str, Any]) -> dict[str, Any]:
    from case_engine.goals import sync_maturity_from_code
    from db.connection import get_pool

    pool = await get_pool()
    if pool is None:
        return {"status": "unavailable", "reason": "no pool"}
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT goal_id FROM project_goals WHERE case_id=$1 "
            "AND status='active' AND updated_at < now() - interval '14 days' "
            "LIMIT 2", case_id,
        )
    checked = 0
    changed = 0
    for r in rows:
        try:
            rep = await sync_maturity_from_code(r["goal_id"], repo)
            checked += 1
            changed += 1 if rep.get("progress_status") != rep.get("prev_status") else 0
        except Exception as exc:
            logger.warning("goal maturity sync %s failed: %s", r["goal_id"], exc)
    return {"checked": checked, "changed": changed}


async def _act_observe_architecture(case_id: str, repo: Optional[str],
                                    state: dict[str, Any]) -> dict[str, Any]:
    from case_engine.project_observer import observe_case

    rep = await observe_case(case_id, repo, raise_questions=False)
    staleness = rep.get("staleness") or {}
    state["atlas_stale"] = bool(staleness.get("stale"))
    out = {
        "observations": len(rep.get("observations") or []),
        "questions": len(rep.get("questions") or []),
        "atlas_stale": state["atlas_stale"],
    }
    # capability-completeness perception (2026-12-09): observing the
    # architecture now also asks "which declared capabilities are real?"
    # and files the gaps as candidates in the ONE noticing store — the
    # map is a sense, not a report.
    try:
        from case_engine.capability_map import run_capability_audit

        audit = await run_capability_audit(case_id)
        out["capability_gaps"] = audit["gap_candidates"]
        out["capability_admitted"] = audit["admitted"]
        state["capability_summary"] = audit["summary"]
    except Exception as exc:
        logger.warning("capability audit failed: %s", exc)
        out["capability_audit"] = f"error: {type(exc).__name__}"
    return out


async def _act_consume_feed(case_id: str, repo: Optional[str],
                            state: dict[str, Any]) -> dict[str, Any]:
    from case_engine.collaboration import _safe_repo_client
    from case_engine.opportunity import record_opportunity

    client = _safe_repo_client(repo) if repo else None
    if client is None:
        return {"status": "unavailable", "reason": "no repointel client"}
    since = int(state.get("repointel_feed_cursor") or 0)
    rid = client.resolve_repo_id(repo) if (repo and hasattr(client, "resolve_repo_id")) else None
    if repo and hasattr(client, "resolve_repo_id") and not rid:
        return {"status": "unindexed_repo", "repo": repo}
    try:
        feed_kw: dict[str, Any] = {"since": since, "limit": 10}
        if rid:
            feed_kw["repo_id"] = rid
        page = await asyncio.to_thread(client.get_events_since, **feed_kw) or {}
    except Exception as exc:
        return {"status": "error", "error": str(exc)[:160]}
    if page.get("unavailable"):
        return {"status": "unavailable", "reason": page.get("reason")}
    events = [e for e in (page.get("events") or []) if isinstance(e, dict)]
    batch = events[:10]
    admitted = 0
    for e in batch:
        try:
            row = await record_opportunity(
                case_id,
                f"RepoIntel event #{e.get('seq')} ({e.get('event_type')}): "
                f"{str(e.get('summary') or e.get('payload') or '')[:160]} — "
                "does this change any open assumption?",
                origin="runtime:consume_feed",
                classification="opportunity",
                significance=0.3,
                generator="feed_consumer",
            )
            admitted += 1 if row else 0
        except Exception:
            pass
    processed_seqs = [int(e["seq"]) for e in batch if e.get("seq") is not None]
    if processed_seqs:
        state["repointel_feed_cursor"] = max(since, max(processed_seqs))
    elif len(events) <= 10:
        state["repointel_feed_cursor"] = int(
            page.get("next_cursor") or page.get("latest_seq") or since
        )
    return {"events": len(batch), "admitted": admitted,
            "cursor": state["repointel_feed_cursor"]}


ACTORS = {
    "adjudicate": _act_adjudicate,
    "problemogenesis": _act_problemogenesis,
    "goal_maturity": _act_goal_maturity,
    "observe_architecture": _act_observe_architecture,
    "consume_feed": _act_consume_feed,
}


async def _llm_usage_snapshot(case_id: str) -> Optional[dict[str, Any]]:
    """Best-effort cumulative LLM usage for the case; None when the
    ledger is unreadable (the tick then simply reports no cost —
    absence of accounting is not claimed as a zero-cost thought)."""
    try:
        from case_engine.llm import get_llm_usage

        return await get_llm_usage(case_id=case_id)
    except Exception:
        return None


# ---------------------------------------------------------------------------
# The tick
# ---------------------------------------------------------------------------

async def tick(
    case_id: str,
    repo: Optional[str] = None,
    *,
    force: bool = False,
    floor: float = ICE_RUNTIME_FLOOR,
) -> dict[str, Any]:
    """One cognitive tick. Decides whether to think, what kind, and
    adapts its own cadence — the decision is always recorded, including
    the decision to hold."""
    state = await load_state(case_id)
    interval = float(state.get("interval_seconds") or CADENCE_DEFAULT_SECONDS)
    silence = int(state.get("silence_streak") or 0)

    pressure = await compute_cognitive_pressure(case_id, repo, state)
    now_iso = datetime.now(timezone.utc).isoformat()

    if not force and pressure["composite"] < floor:
        interval = min(interval * BACKOFF, CADENCE_MAX_SECONDS)
        silence += 1
        state.update({
            "interval_seconds": interval, "silence_streak": silence,
            "last_tick_at": now_iso, "last_decision": "hold",
            "last_pressure": pressure["composite"],
        })
        await save_state(case_id, state)
        return {
            "decision": "hold", "case_id": case_id,
            "reason": f"composite {pressure['composite']:.2f} < floor {floor:.2f}",
            "pressure": pressure, "interval_seconds": interval,
            "silence_streak": silence,
        }

    kind, reason = route_pressure(pressure)
    actor = ACTORS.get(kind)
    result: dict[str, Any] = {"status": "no_actor"}
    usage_before = await _llm_usage_snapshot(case_id)
    try:
        if actor is not None:
            result = await actor(case_id, repo, state)
    except Exception as exc:
        result = {"status": "error", "error": f"{type(exc).__name__}: {exc}"[:200]}
        logger.warning("tick actor %s failed: %s", kind, exc)
    # what did this thought COST? (2026-12-09, the operational-intelligence
    # row: "is the LLM spending money on repetitive, low-value reasoning?")
    # The delta between the snapshots around the actor is the tick's own
    # spend — visible in the report and in the persisted state.
    usage_after = await _llm_usage_snapshot(case_id)
    if usage_before is not None and usage_after is not None:
        delta_calls = (usage_after.get("total_calls", 0)
                       - usage_before.get("total_calls", 0))
        if delta_calls > 0:
            result["llm_cost"] = {
                "calls": delta_calls,
                "tokens_in": (usage_after.get("total_tokens_in", 0)
                              - usage_before.get("total_tokens_in", 0)),
                "tokens_out": (usage_after.get("total_tokens_out", 0)
                               - usage_before.get("total_tokens_out", 0)),
            }

    # activity detection: did anything change?
    activity = bool(
        result.get("admitted") or result.get("challenged") or result.get("bankrupt")
        or result.get("changed") or result.get("questions")
        or result.get("admitted_new") or result.get("events")
    )
    if result.get("status") in ("error", "unavailable", "no_actor"):
        interval = min(interval * BACKOFF, CADENCE_MAX_SECONDS)
    elif activity:
        interval = max(interval / SNAP_FORWARD, CADENCE_MIN_SECONDS)
        silence = 0
    else:
        interval = min(interval * 1.25, CADENCE_MAX_SECONDS)
        silence += 1

    state.update({
        "interval_seconds": round(interval, 1), "silence_streak": silence,
        "last_tick_at": now_iso, "last_decision": kind,
        "last_pressure": pressure["composite"],
        "last_result": {k: v for k, v in result.items() if k != "status"} or {"status": result.get("status")},
    })
    await save_state(case_id, state)
    return {
        "decision": kind, "reason": reason, "case_id": case_id,
        "pressure": pressure, "result": result,
        "interval_seconds": round(interval, 1), "silence_streak": silence,
    }


async def watch(
    case_id: str, repo: Optional[str] = None, *,
    iterations: Optional[int] = None,
) -> None:
    """The persistent loop. Armed by ICE_RUNTIME=1 (a running mind should
    be an explicit choice, like the observer's opt-in)."""
    if os.getenv("ICE_RUNTIME", "0").strip().lower() not in ("1", "true", "yes", "on"):
        print("ICE_RUNTIME is not 1 — the watch loop stays disarmed "
              "(single ticks still available via --once).", file=sys.stderr)
        raise SystemExit(2)
    n = 0
    while iterations is None or n < iterations:
        rep = await tick(case_id, repo)
        n += 1
        print(f"[runtime] {rep['decision']}: "
              f"{rep.get('reason', rep.get('result', {}).get('status', ''))} "
              f"(next in {rep['interval_seconds']}s)")
        await asyncio.sleep(rep["interval_seconds"])


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="cognitive_runtime",
        description="ICE's endogenous cognitive tick (CI-PG)",
    )
    parser.add_argument("--case", required=True, help="case id to think about")
    parser.add_argument("--repo", default=None, help="repo alias/repo_id (optional)")
    parser.add_argument("--once", action="store_true", help="single tick, then exit")
    parser.add_argument("--force", action="store_true",
                        help="ignore the pressure floor for this tick")
    parser.add_argument("--iterations", type=int, default=None,
                        help="watch: stop after N ticks")
    parser.add_argument("--pressure", action="store_true",
                        help="print the pressure model, do not act")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(name)s %(levelname)s %(message)s")

    async def _run() -> None:
        if args.pressure:
            state = await load_state(args.case)
            p = await compute_cognitive_pressure(args.case, args.repo, state)
            kind, reason = route_pressure(p)
            import json

            print(json.dumps(
                {"pressure": p, "would_route": kind, "reason": reason}, indent=2))
            return
        if args.once:
            import json

            rep = await tick(args.case, args.repo, force=args.force)
            print(json.dumps(rep, indent=2, default=str))
            return
        await watch(args.case, args.repo, iterations=args.iterations)

    asyncio.run(_run())


if __name__ == "__main__":
    main()
