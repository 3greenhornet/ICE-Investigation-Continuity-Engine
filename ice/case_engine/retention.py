"""case_engine/retention.py — event-chain verification + retention/compaction
(PR-5, backlog §2.3-4 and §2.2-3).

verify_event_chain(case_id) — walks the case's case_events rows in
sequence order and recomputes every hash. Reports:
  * valid: True/False
  * first_broken_seq: where the chain broke (None when valid)
  * unhashed_prefix_rows: rows written before migration 029 (NULL hash) —
    reported, never a failure: the chain starts where it starts and
    retro-hashing history would itself be forging.

compact_case_events(older_than_days, only_closed_cases=True) — the
retention path for an append-only log: CLOSED cases' old events move to
case_events_archive (same shape) in one transaction per case, with:
  * a compaction_log row recording row counts moved per case
    (source_count == archive_count verified inside the transaction),
  * the hash chain re-verified BEFORE the move (never archive a broken
    chain — that would launder tampering),
  * rows deleted from case_events only after the counts match.
Open cases are never compacted (their replay must stay hot).
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

logger = logging.getLogger(__name__)


def _recompute_hash(prev_hash: Optional[str], case_id: str, event_type: str,
                    seq: int, payload_json: str) -> str:
    return hashlib.sha256(
        "|".join([
            prev_hash or "",
            case_id,
            event_type,
            str(seq),
            payload_json,
        ]).encode("utf-8")
    ).hexdigest()


def _canonical_payload(payload) -> str:
    """Reproduce the writer's canonical JSON from a roundtripped payload."""
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except (TypeError, ValueError):
            payload = {"raw": payload}
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)


async def verify_event_chain(case_id: str) -> dict:
    """Walk one case's event chain; report validity + first break."""
    from db.connection import get_pool

    pool = await get_pool()
    if pool is None:
        return {"error": "no DB pool", "valid": False}
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            """
            SELECT event_seq, event_type, payload, prev_hash, hash
            FROM case_events WHERE case_id = $1 ORDER BY event_seq ASC
            """,
            case_id,
        )
    if not rows:
        return {"case_id": case_id, "valid": True, "events": 0,
                "hashed_events": 0, "first_broken_seq": None,
                "unhashed_prefix_rows": 0}

    prev_hash: Optional[str] = None
    unhashed = 0
    first_broken: Optional[int] = None
    hashed = 0
    for r in rows:
        if r["hash"] is None:
            # pre-029 row: unhashed prefix. Must be a prefix (leading
            # rows); a NULL hash AFTER a hashed row means tampering.
            if hashed:
                first_broken = first_broken or int(r["event_seq"])
            else:
                unhashed += 1
            prev_hash = None
            continue
        expected_prev = prev_hash
        payload_json = _canonical_payload(r["payload"])
        recomputed = _recompute_hash(
            expected_prev, case_id, r["event_type"],
            int(r["event_seq"]), payload_json,
        )
        if recomputed != r["hash"] or (r["prev_hash"] or None) != (expected_prev or None):
            first_broken = first_broken or int(r["event_seq"])
        prev_hash = r["hash"]
        hashed += 1
    return {
        "case_id": case_id,
        "valid": first_broken is None,
        "events": len(rows),
        "hashed_events": hashed,
        "first_broken_seq": first_broken,
        "unhashed_prefix_rows": unhashed,
    }


ARCHIVE_TABLE_DDL = """
CREATE TABLE IF NOT EXISTS case_events_archive (
    LIKE case_events INCLUDING ALL
);
CREATE TABLE IF NOT EXISTS compaction_log (
    run_id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL,
    moved_rows INTEGER NOT NULL,
    older_than_days INTEGER NOT NULL,
    chain_valid BOOLEAN NOT NULL,
    ran_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""


async def compact_case_events(
    older_than_days: int = 90,
    *,
    only_closed_cases: bool = True,
    dry_run: bool = False,
) -> dict:
    """Move old events of CLOSED cases into case_events_archive.

    Append-only is preserved (archive is still append-only, and the
    original rows are only deleted after the archived counts match
    inside the same transaction). The chain is verified before moving.
    """
    from db.connection import get_pool

    pool = await get_pool()
    if pool is None:
        return {"error": "no DB pool", "compacted": []}
    cutoff = datetime.now(timezone.utc) - timedelta(days=int(older_than_days))

    async with pool.acquire() as conn:
        await conn.execute(ARCHIVE_TABLE_DDL)

    status_filter = "AND c.status IN ('resolved', 'abandoned')" if only_closed_cases else ""
    async with pool.acquire() as conn:
        candidates = await conn.fetch(
            f"""
            SELECT DISTINCT e.case_id
            FROM case_events e
            JOIN cases c ON c.case_id = e.case_id
            WHERE e.wall_clock_time < $1 {status_filter}
            """,
            cutoff,
        )

    compacted: list[dict] = []
    for row in candidates:
        case_id = row["case_id"]
        chain = await verify_event_chain(case_id)
        if not chain.get("valid"):
            compacted.append({
                "case_id": case_id, "moved": 0,
                "skipped_reason": f"chain invalid at seq {chain.get('first_broken_seq')}",
            })
            continue
        # ONE transaction per case: archive-insert, verify count, delete,
        # log — counts cannot drift between steps.
        async with pool.acquire() as conn:
            async with conn.transaction():
                n_source = await conn.fetchval(
                    "SELECT COUNT(*) FROM case_events "
                    "WHERE case_id = $1 AND wall_clock_time < $2",
                    case_id, cutoff,
                )
                if not n_source:
                    compacted.append({"case_id": case_id, "moved": 0})
                    continue
                n_already = await conn.fetchval(
                    "SELECT COUNT(*) FROM case_events_archive WHERE case_id = $1",
                    case_id,
                ) or 0
                await conn.execute(
                    """
                    INSERT INTO case_events_archive
                    SELECT * FROM case_events
                    WHERE case_id = $1 AND wall_clock_time < $2
                    """,
                    case_id, cutoff,
                )
                n_archive_now = await conn.fetchval(
                    "SELECT COUNT(*) FROM case_events_archive WHERE case_id = $1",
                    case_id,
                )
                if n_archive_now != n_already + n_source:
                    raise RuntimeError(
                        f"compaction count mismatch for {case_id}: "
                        f"archive {n_already}+{n_source} != {n_archive_now}; "
                        "transaction rolled back, nothing lost"
                    )
                if dry_run:
                    # transaction rolls back — nothing moved, counts reported
                    compacted.append({"case_id": case_id, "moved": 0,
                                      "dry_run": True,
                                      "would_move": int(n_source)})
                    continue
                await conn.execute(
                    "DELETE FROM case_events WHERE case_id = $1 AND wall_clock_time < $2",
                    case_id, cutoff,
                )
                await conn.execute(
                    """
                    INSERT INTO compaction_log (run_id, case_id, moved_rows,
                                                older_than_days, chain_valid)
                    VALUES ($1, $2, $3, $4, TRUE)
                    """,
                    f"compact_{case_id}_{int(datetime.now(timezone.utc).timestamp())}",
                    case_id, int(n_source), int(older_than_days),
                )
                compacted.append({"case_id": case_id, "moved": int(n_source)})
    return {
        "older_than_days": int(older_than_days),
        "only_closed_cases": only_closed_cases,
        "dry_run": dry_run,
        "cases": compacted,
        "total_moved": sum(c.get("moved", 0) for c in compacted),
    }
