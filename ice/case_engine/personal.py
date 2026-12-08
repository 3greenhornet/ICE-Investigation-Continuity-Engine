"""case_engine/personal.py — the personal cognitive layer's foundations.

GAP-ACCOUNTING §G ruled this stream "FOUNDATIONS ONLY": the workspace,
endogenous, plan, goals and knowledge index are the substrate, but the
layer itself (cross-case personal memory, preference / metapreference
records) needs a person identity to key on — and the identity model was
the blocker. Migration 032 ships the minimal honest core: the implicit
single operator as a REAL row (the system already assumes exactly one
operator; making it explicit keys the memory without inventing
multi-tenancy) and durable preference records with the goal system's
provenance discipline (origin categories, user-only confirmation,
supersession instead of deletion).

What this module implements (each piece real, none speculative):
  * get_or_create_person / get_default_person — the identity registry;
  * record_preference — a preference / aversion / metapreference with
    provenance; same-statement dedupe bumps nothing (idempotent);
    supersede_preference — the never-delete chain;
  * confirm_preference — ICE-inferred preferences promote to
    user_confirmed ONLY through an explicit user action (the same rule
    as goal promotion: inference never silently becomes fact);
  * active_preferences — what the operator wants, global + scoped,
    supersessions excluded; usable by the briefing, the goal critique
    (a proposal conflicting a preference is flagged) and the consult
    loop's "what does this mean for me" synthesis;
  * recall_preferences_for — semantic-ish keyword recall for a need
    (the memory read path pattern from knowledge.py).

Deliberately NOT built (kept for the programme, per the audit): team
identity, per-person auth (§2.3-1 remains open), PAHF feedback loops.
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from db.connection import get_pool
from case_engine import _emit_event

logger = logging.getLogger(__name__)

DEFAULT_PERSON = "default"
VALID_KINDS = ("preference", "aversion", "metapreference")
VALID_ORIGINS = ("user_statement", "user_confirmed", "ice_inference")
VALID_SCOPES = ("global", "case", "project")


async def get_or_create_person(
    person_id: str, display_name: str, metadata: Optional[dict] = None
) -> dict[str, Any]:
    """Idempotent person registry upsert (migration 032)."""
    pool = await get_pool()
    if pool is None:
        return {"person_id": person_id, "display_name": display_name,
                "persisted": False}
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO person_identity (person_id, display_name, is_default, metadata)
            VALUES ($1, $2, FALSE, $3::jsonb)
            ON CONFLICT (person_id) DO UPDATE SET display_name = EXCLUDED.display_name
            """,
            person_id, display_name, json.dumps(metadata or {}),
        )
        row = await conn.fetchrow(
            "SELECT person_id, display_name, is_default FROM person_identity "
            "WHERE person_id = $1", person_id,
        )
    return {"person_id": row["person_id"], "display_name": row["display_name"],
            "is_default": row["is_default"], "persisted": True}


async def get_default_person() -> dict[str, Any]:
    """The implicit operator (created by migration 032, read here)."""
    pool = await get_pool()
    if pool is None:
        return {"person_id": DEFAULT_PERSON, "display_name": "The Operator",
                "is_default": True, "persisted": False}
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            "SELECT person_id, display_name, is_default FROM person_identity "
            "WHERE person_id = $1", DEFAULT_PERSON,
        )
    if row is None:
        return {"person_id": DEFAULT_PERSON, "display_name": "The Operator",
                "is_default": True, "persisted": False}
    return dict(row)


async def record_preference(
    statement: str,
    kind: str = "preference",
    scope: str = "global",
    scope_id: Optional[str] = None,
    origin: str = "user_statement",
    source_ref: Optional[dict] = None,
    person_id: str = DEFAULT_PERSON,
    case_id: str = "",
) -> dict[str, Any]:
    """Record one preference / aversion / metapreference (idempotent).

    Same-normalized-statement dedupe: an existing ACTIVE record with the
    same statement for the person is returned unchanged (no duplicate
    rows — the evidence-coalescing contract applied to preferences).
    Emits preference_recorded.
    """
    if kind not in VALID_KINDS:
        raise ValueError(f"invalid kind: {kind} (one of {VALID_KINDS})")
    if origin not in VALID_ORIGINS:
        raise ValueError(f"invalid origin: {origin} (one of {VALID_ORIGINS})")
    if scope not in VALID_SCOPES:
        raise ValueError(f"invalid scope: {scope} (one of {VALID_SCOPES})")
    if not statement or not statement.strip():
        raise ValueError("statement must be non-empty")
    normalized = " ".join(statement.split()).lower()
    pool = await get_pool()
    if pool is None:
        return {"pref_id": None, "persisted": False, "statement": statement}
    async with pool.acquire() as conn:
        existing = await conn.fetchrow(
            """
            SELECT pref_id, kind, scope, origin FROM preference_records
            WHERE person_id = $1 AND superseded_by IS NULL
              AND LOWER(TRIM(BOTH FROM regexp_replace(statement, '\\s+', ' ', 'g'))) = $2
            """,
            person_id, normalized,
        )
        if existing is not None:
            return {"pref_id": existing["pref_id"], "persisted": True,
                    "duplicate": True, "statement": statement}
        pref_id = f"pref_{uuid.uuid4().hex[:12]}"
        now = datetime.now(timezone.utc)
        await conn.execute(
            """
            INSERT INTO preference_records
              (pref_id, person_id, kind, statement, scope, scope_id,
               origin, source_ref, created_at, updated_at)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8::jsonb, $9, $9)
            """,
            pref_id, person_id, kind, statement.strip(), scope, scope_id,
            origin, json.dumps(source_ref or {}), now,
        )
    if case_id:
        await _emit_event(case_id, "preference_recorded", {
            "pref_id": pref_id, "person_id": person_id, "kind": kind,
            "statement": statement[:200], "scope": scope, "origin": origin,
        })
    return {"pref_id": pref_id, "persisted": True, "duplicate": False,
            "statement": statement}


async def supersede_preference(pref_id: str, superseded_by: str) -> dict[str, Any]:
    """Mark a preference superseded (never deleted — the goal rule)."""
    pool = await get_pool()
    if pool is None:
        return {"pref_id": pref_id, "persisted": False}
    async with pool.acquire() as conn:
        row = await conn.execute(
            "UPDATE preference_records SET superseded_by = $2, updated_at = NOW() "
            "WHERE pref_id = $1 AND superseded_by IS NULL",
            pref_id, superseded_by,
        )
    return {"pref_id": pref_id, "superseded_by": superseded_by,
            "changed": row != "UPDATE 0", "persisted": True}


async def confirm_preference(pref_id: str) -> dict[str, Any]:
    """Promote an ice_inference preference to user_confirmed.

    The goal system's rule, applied to preferences: inference never
    silently becomes fact; only an explicit user action confirms.
    """
    pool = await get_pool()
    if pool is None:
        return {"pref_id": pref_id, "persisted": False}
    async with pool.acquire() as conn:
        row = await conn.execute(
            "UPDATE preference_records SET origin = 'user_confirmed', updated_at = NOW() "
            "WHERE pref_id = $1 AND origin = 'ice_inference'",
            pref_id,
        )
    return {"pref_id": pref_id, "confirmed": row != "UPDATE 0",
            "persisted": True}


async def active_preferences(
    scope: Optional[str] = None,
    scope_id: Optional[str] = None,
    person_id: str = DEFAULT_PERSON,
    limit: int = 50,
) -> list[dict[str, Any]]:
    """Active (non-superseded) preferences: global ones + scoped matches."""
    pool = await get_pool()
    if pool is None:
        return []
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT pref_id, kind, statement, scope, scope_id, origin, created_at
            FROM preference_records
            WHERE person_id = $1 AND superseded_by IS NULL
              AND ( $2::text IS NULL OR scope = $2
                    OR ($2::text IN ('case', 'project') AND scope = 'global') )
              AND ( $3::text IS NULL OR scope_id = $3 OR scope = 'global' )
            ORDER BY created_at DESC LIMIT $4
            """,
            person_id, scope, scope_id, limit,
        )
    return [dict(r) for r in rows]


def _tokens(text: str) -> set[str]:
    import re
    return {t for t in re.findall(r"[a-z0-9_]{3,}", (text or "").lower())}


async def recall_preferences_for(
    need_text: str,
    person_id: str = DEFAULT_PERSON,
    limit: int = 3,
) -> list[dict[str, Any]]:
    """Keyword recall of preferences relevant to a need (memory read path)."""
    prefs = await active_preferences(person_id=person_id, limit=200)
    if not prefs:
        return []
    need = _tokens(need_text)
    if not need:
        return []
    scored = []
    for p in prefs:
        overlap = len(need & _tokens(p["statement"]))
        if overlap:
            scored.append((overlap, p))
    scored.sort(key=lambda kv: -kv[0])
    return [p for _, p in scored[:limit]]
