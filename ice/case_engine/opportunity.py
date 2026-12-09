"""Epistemic opportunities — the single noticing record (CI-1A).

Every mechanism that notices something records it here ONCE, with its
epistemic state; the workspace attention layer, self-exam, discovery and
the briefing read from here. This module never decides anything — it is
a record with a lifecycle, not a new learner and not a new queue:

    observation -> classification -> significance -> assumptions /
    alternatives / discriminating_test -> outcome -> lesson_ref

Producers so far: the Project Observer (deterministic architectural
rules). Planned producers (CI-1C/CI-2): self-exam confirmed doubts,
commonsense-probe verified gaps, the generative observer, diagnose
localizations.
"""

import hashlib
import re
from typing import Any, Optional

from db.connection import get_pool

_WARNED: set[str] = set()


def _warn_once(key: str, exc: Exception) -> None:
    """Log a failure exactly once per process — visible, not noisy."""
    import logging

    logging.getLogger(__name__).warning(
        "opportunity:%s unavailable (%s: %s)",
        key, type(exc).__name__, str(exc)[:120],
    )


def _digest(text: str) -> str:
    """Stable digest of a normalized noticing (dedup key)."""
    norm = re.sub(r"\s+", " ", (text or "").strip().lower())
    return hashlib.sha1(norm.encode("utf-8")).hexdigest()[:16]


# How Atlas/observer rules classify (CI-1A's contract with the observer).
CLASSIFICATION_FOR_RULE = {
    "questioned_but_unlinked": "missing_capability",
    "contradiction_without_question": "risk",
    "thin_subsystem": "risk",
    "stale_atlas": "risk",
    "goal_without_module": "missing_capability",
    "unconnected_subsystem": "architectural_concern",
    "derived_only": "architectural_concern",
}


async def record_opportunity(
    case_id: str,
    observation: str,
    *,
    origin: str,
    classification: str = "opportunity",
    significance: float = 0.3,
    evidence: Optional[list[dict[str, Any]]] = None,
    assumptions: Optional[list[str]] = None,
    discriminating_test: Optional[str] = None,
    observed_seq: Optional[int] = None,
    generator: Optional[str] = None,
    pressure: Optional[float] = None,
) -> Optional[dict[str, Any]]:
    """Record one noticing. Returns None when an OPEN row already covers it.

    Dedup is by (case, normalized-text) over rows still open or awaiting a
    human — re-noticing what is already on the table is a no-op, never a
    second row. ``generator``/``pressure`` (CI-PG) name the problemogenesis
    source and the pressure snapshot at generation time — context for the
    bandit, never a ranking input (significance stays the only weight).
    """
    if not observation or not observation.strip():
        return None
    digest = _digest(observation)
    pool = await get_pool()
    if pool is None:
        return None
    async with pool.acquire() as conn:
        dup = await conn.fetchval(
            "SELECT 1 FROM epistemic_opportunities "
            "WHERE case_id=$1 AND obs_digest=$2 AND outcome IN ('open','needs_human') LIMIT 1",
            case_id, digest,
        )
        if dup:
            return None
        row = await conn.fetchrow(
            "INSERT INTO epistemic_opportunities "
            "(case_id, origin, observation, obs_digest, classification, "
            " significance, evidence, assumptions, discriminating_test, observed_seq, "
            " generator, pressure) "
            "VALUES ($1,$2,$3,$4,$5,$6,$7::jsonb,$8::jsonb,$9,$10,$11,$12) RETURNING *",
            case_id, origin, observation[:2000], digest,
            classification, float(significance),
            _json(evidence), _json(assumptions),
            discriminating_test, observed_seq,
            generator, float(pressure) if pressure is not None else None,
        )
    return _row_to_dict(row)


async def resolve_opportunity(
    case_id: str,
    opp_id: int,
    outcome: str,
    *,
    note: Optional[str] = None,
    lesson_ref: Optional[str] = None,
    discriminating_test: Optional[str] = None,
) -> bool:
    """Move a noticing through its lifecycle. Returns False when not found.

    Allowed outcomes: confirmed / falsified / needs_human / dismissed.
    (Falsified is progress — CI-6's reward rule — and is recorded as such.)
    CI-PG: when the row names a generator, the terminal outcome feeds
    pg_generator_stats here — the single choke point, so every resolver
    (referee, adjudicator, human) teaches the bandit without knowing it.
    """
    if outcome not in ("confirmed", "falsified", "needs_human", "dismissed"):
        raise ValueError(f"outcome must be terminal or needs_human, got {outcome!r}")
    pool = await get_pool()
    if pool is None:
        return False
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "UPDATE epistemic_opportunities SET outcome=$3, outcome_at=now(), "
            "outcome_note=$4, lesson_ref=COALESCE($5, lesson_ref), "
            "discriminating_test=COALESCE($6, discriminating_test) "
            "WHERE case_id=$1 AND opp_id=$2 RETURNING opp_id, generator",
            case_id, opp_id, outcome,
            (note or "")[:500] if note else None,
            lesson_ref, discriminating_test,
        )
    if row is None:
        return False
    if row["generator"]:
        await _bump_generator_stat(row["generator"], outcome)
    return True


async def _bump_generator_stat(generator: str, outcome: str) -> None:
    """One terminal outcome into the bandit's arm (best-effort, 035)."""
    pool = await get_pool()
    if pool is None:
        return
    col = {"confirmed": "confirmed", "falsified": "falsified",
           "dismissed": "dismissed", "needs_human": "needs_human"}.get(outcome)
    if col is None:
        return
    try:
        async with pool.acquire() as conn:
            await conn.execute(
                f"INSERT INTO pg_generator_stats (generator, {col}) VALUES ($1, 1) "
                "ON CONFLICT (generator) DO UPDATE "
                f"SET {col} = pg_generator_stats.{col} + 1, updated_at = now()",
                generator,
            )
    except Exception:
        pass  # warm DB without 035 — the bandit starves, the flow continues


async def attach_challenge(
    case_id: str, opp_id: int, competing: list[str]
) -> Optional[dict[str, Any]]:
    """CI-PG challenge step: attach competing explanations to an OPEN row.

    No single-explanation collapse — the adjudicator must beat these
    alternatives, not just the null. Idempotent per row (a second call
    overwrites the challenge with a fresher one; challenged_at moves).
    """
    if not competing:
        return None
    pool = await get_pool()
    if pool is None:
        return None
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "UPDATE epistemic_opportunities SET competing=$3::jsonb, "
            "challenged_at=now() WHERE case_id=$1 AND opp_id=$2 "
            "AND outcome='open' RETURNING *",
            case_id, opp_id, _json([str(c)[:400] for c in competing[:5]]),
        )
    return _row_to_dict(row) if row else None


async def reinforce_opportunity(
    case_id: str, opp_id: int, *,
    via: str, generator: str, question: str,
    bump: float = 0.15,
) -> Optional[dict[str, Any]]:
    """CI-PG convergence step (2026-12-09): a SECOND, independent
    generator noticed the same thing. That is signal, not duplication —
    two independent sources converging on one gap is the cheapest
    significance evidence there is. The noticing is NOT re-recorded (the
    ONE-store rule holds); the existing row is reinforced: significance
    +``bump`` (capped 0.95) and a convergence entry appended to its
    evidence naming who converged and how it matched. Same-generator
    re-noticing never reaches here (the caller checks) — that is the
    echo chamber, and it stays suppressed.
    """
    pool = await get_pool()
    if pool is None:
        return None
    entry = {
        "kind": "convergence", "via": str(via)[:20],
        "generator": str(generator)[:80],
        "question": str(question)[:300],
    }
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "UPDATE epistemic_opportunities SET "
            "significance = LEAST(significance + $3, 0.95), "
            "evidence = COALESCE(evidence, '[]'::jsonb) || $4::jsonb "
            "WHERE case_id=$1 AND opp_id=$2 AND outcome IN ('open','needs_human') "
            "RETURNING *",
            case_id, opp_id, float(bump), _json([entry]),
        )
    return _row_to_dict(row) if row else None


async def terminal_digests(case_id: str, days: int = 30) -> set[str]:
    """Digests of recently-RESOLVED questions — the originality gate's list.

    A question confirmed/falsified/dismissed within ``days`` may not be
    regenerated (the answer or the rejection is still fresh). Older
    resolutions lapse: with genuinely new evidence the question may be
    asked again — suppression is a cooldown, not a ban.
    """
    pool = await get_pool()
    if pool is None:
        return set()
    try:
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT obs_digest FROM epistemic_opportunities "
                "WHERE case_id=$1 AND outcome IN ('confirmed','falsified','dismissed') "
                "AND outcome_at > now() - ($2 || ' days')::interval",
                case_id, str(int(days)),
            )
    except Exception:
        return set()
    return {r["obs_digest"] for r in rows}


async def open_opportunities(
    case_id: str, limit: int = 50, *, order: str = "significance"
) -> list[dict[str, Any]]:
    """Open/needs_human noticings. order='significance' (attention) or
    'oldest' (the adjudicator — question debt is paid oldest-first)."""
    pool = await get_pool()
    if pool is None:
        return []
    ordering = "created_at ASC" if order == "oldest" else "significance DESC, created_at ASC"
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT * FROM epistemic_opportunities "
            f"WHERE case_id=$1 AND outcome IN ('open','needs_human') "
            f"ORDER BY {ordering} LIMIT $2",
            case_id, limit,
        )
    return [_row_to_dict(r) for r in rows]


async def opportunities_snapshot(case_id: str) -> dict[str, Any]:
    """One-line briefing material: what is on the noticing table."""
    pool = await get_pool()
    if pool is None:
        return {"open": 0, "needs_human": 0, "by_classification": {}}
    try:
        async with pool.acquire() as conn:
            rows = await conn.fetch(
                "SELECT outcome, classification, COUNT(*) AS n, MAX(significance) AS top "
                "FROM epistemic_opportunities WHERE case_id=$1 GROUP BY outcome, classification",
                case_id,
            )
    except Exception as exc:  # missing table on a warm DB — degraded, visible
        key = f"snapshot:{case_id}"
        if key not in _WARNED:
            _WARNED.add(key)
            _warn_once(key, exc)
        return {"open": 0, "needs_human": 0, "by_classification": {}}
    out: dict[str, Any] = {"open": 0, "needs_human": 0, "by_classification": {}}
    for r in rows:
        if r["outcome"] in ("open", "needs_human"):
            out[r["outcome"]] = out.get(r["outcome"], 0) + r["n"]
        by = out["by_classification"]
        by[r["classification"]] = by.get(r["classification"], 0) + r["n"]
    out["open"] = out.get("open", 0)
    out["needs_human"] = out.get("needs_human", 0)
    return out


def _json(value: Any) -> Optional[str]:
    if value is None:
        return None
    import json

    return json.dumps(value, default=str)


def _row_to_dict(row: Any) -> dict[str, Any]:
    import json
    from typing import Mapping

    d: dict[str, Any] = dict(row) if isinstance(row, Mapping) else dict(row)
    for key in ("evidence", "assumptions", "competing"):
        raw = d.get(key)
        if isinstance(raw, str):
            try:
                d[key] = json.loads(raw)
            except Exception:
                d[key] = None
    for key in ("created_at", "challenged_at", "outcome_at"):
        val = d.get(key)
        if isinstance(val, object) and hasattr(val, "isoformat"):
            d[key] = val.isoformat()
    return d
