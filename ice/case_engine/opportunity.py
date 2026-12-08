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
) -> Optional[dict[str, Any]]:
    """Record one noticing. Returns None when an OPEN row already covers it.

    Dedup is by (case, normalized-text) over rows still open or awaiting a
    human — re-noticing what is already on the table is a no-op, never a
    second row.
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
            " significance, evidence, assumptions, discriminating_test, observed_seq) "
            "VALUES ($1,$2,$3,$4,$5,$6,$7::jsonb,$8::jsonb,$9,$10) RETURNING *",
            case_id, origin, observation[:2000], digest,
            classification, float(significance),
            _json(evidence), _json(assumptions),
            discriminating_test, observed_seq,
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
            "WHERE case_id=$1 AND opp_id=$2 RETURNING opp_id",
            case_id, opp_id, outcome,
            (note or None)[:500] if note else None,
            lesson_ref, discriminating_test,
        )
    return row is not None


async def open_opportunities(case_id: str, limit: int = 50) -> list[dict[str, Any]]:
    """Open/needs_human noticings, most significant first."""
    pool = await get_pool()
    if pool is None:
        return []
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT * FROM epistemic_opportunities "
            "WHERE case_id=$1 AND outcome IN ('open','needs_human') "
            "ORDER BY significance DESC, created_at ASC LIMIT $2",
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
    for key in ("evidence", "assumptions"):
        raw = d.get(key)
        if isinstance(raw, str):
            try:
                d[key] = json.loads(raw)
            except Exception:
                d[key] = None
    if isinstance(d.get("created_at"), object) and hasattr(d["created_at"], "isoformat"):
        d["created_at"] = d["created_at"].isoformat()
    return d
