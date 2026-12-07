"""case_engine/outcome_ledger.py — Shared append-only outcome ledger (§5.0).

Unifies outcome signals across autopilot mechanisms, self_exam, consult,
and discovery so learners share one auditable record of what helped,
what was neutral, and what hurt (with cost and delta).

2026-12-07 centralisation pass: Postgres is the system of record
(migration 028, table ``outcome_ledger``) with the full §5.0 provenance
chain ``need -> source (+version) -> result -> insight -> action ->
outcome (helped/neutral/hurt, who judged)``. The JSONL file remains as
the degraded-mode path (readiness starts without a DB) and as a local
mirror every reader can query synchronously; async callers should
prefer the ``*_pg`` functions, which write both.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("ice.outcome_ledger")

LEDGER_PATH = Path(
    os.getenv(
        "ICE_OUTCOME_LEDGER",
        str(Path(__file__).resolve().parent.parent / "data" / "outcome_ledger.jsonl"),
    )
)
_LOCK = threading.Lock()
_VALID_OUTCOMES = frozenset({"helped", "neutral", "hurt"})


def _ledger_path() -> Path:
    env = os.getenv("ICE_OUTCOME_LEDGER")
    return Path(env) if env else LEDGER_PATH


def _normalize_outcome(outcome: str) -> str:
    return outcome if outcome in _VALID_OUTCOMES else "neutral"


def record_outcome(
    mechanism: str,
    case_id: Optional[str],
    target_key: str,
    outcome: str,
    delta: float = 0.0,
    cost: int = 0,
    metadata: Optional[dict[str, Any]] = None,
    judged_by: str = "system",
    need: Optional[str] = None,
    source: Optional[str] = None,
    source_version: Optional[str] = None,
    result_ref: Optional[str] = None,
    insight_ref: Optional[str] = None,
    action_ref: Optional[str] = None,
) -> dict[str, Any]:
    """Append one outcome record to the shared JSONL ledger.

    Synchronous degraded-mode/local path. Async callers should prefer
    :func:`record_outcome_pg`, which writes BOTH the Postgres ledger
    (system of record) and this file. The provenance-chain kwargs are
    the §5.0 design: need -> source -> result -> insight -> action ->
    outcome.
    """
    norm_outcome = _normalize_outcome(outcome)
    ts = datetime.now(timezone.utc).isoformat()
    entry: dict[str, Any] = {
        # One id shared by the JSONL line and the Postgres row (merge
        # review 2026-12-07): backfilling the file into Postgres can then
        # never double-count a row that was already written to both.
        "ledger_id": "ol_" + hashlib.sha1(
            f"{ts}|{mechanism}|{target_key}|{os.urandom(8).hex()}".encode()
        ).hexdigest()[:16],
        "ts": ts,
        "mechanism": mechanism,
        "case_id": case_id,
        "target_key": target_key,
        "outcome": norm_outcome,
        "delta": round(float(delta), 4),
        "cost": int(cost),
        "judged_by": judged_by,
    }
    for k, v in (
        ("need", need),
        ("source", source),
        ("source_version", source_version),
        ("result_ref", result_ref),
        ("insight_ref", insight_ref),
        ("action_ref", action_ref),
    ):
        if v:
            entry[k] = v
    if metadata:
        entry["metadata"] = metadata
    path = _ledger_path()
    with _LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, default=str) + "\n")
    return entry


async def record_outcome_pg(
    mechanism: str,
    case_id: Optional[str],
    target_key: str,
    outcome: str,
    delta: float = 0.0,
    cost: int = 0,
    metadata: Optional[dict[str, Any]] = None,
    judged_by: str = "system",
    need: Optional[str] = None,
    source: Optional[str] = None,
    source_version: Optional[str] = None,
    result_ref: Optional[str] = None,
    insight_ref: Optional[str] = None,
    action_ref: Optional[str] = None,
) -> dict[str, Any]:
    """Record one outcome in Postgres (primary) + JSONL (local mirror).

    Postgres is the shared signal every learner reads (§5.0 item 1);
    the JSONL append keeps the synchronous local read path working in
    degraded mode and for same-process readers. If no DB pool is
    available, this degrades to the JSONL-only write and says so in
    the returned entry (``"pg": False``).
    """
    entry = record_outcome(
        mechanism, case_id, target_key, outcome, delta, cost, metadata,
        judged_by, need, source, source_version, result_ref, insight_ref,
        action_ref,
    )
    entry["pg"] = False
    try:
        from db.connection import get_pool

        pool = await get_pool()
        if pool is None:
            return entry
        ledger_id = entry["ledger_id"]
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO outcome_ledger (
                    ledger_id, mechanism, case_id, target_key, outcome,
                    delta, cost, judged_by, need, source, source_version,
                    result_ref, insight_ref, action_ref, metadata
                ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15::jsonb)
                ON CONFLICT (ledger_id) DO NOTHING
                """,
                ledger_id, mechanism, case_id, target_key,
                _normalize_outcome(outcome), round(float(delta), 4),
                int(cost), judged_by, need, source, source_version,
                result_ref, insight_ref, action_ref,
                json.dumps(metadata or {}),
            )
        entry["pg"] = True
    except Exception as exc:  # degraded mode: JSONL write already done
        logger.warning("outcome_ledger PG write unavailable: %s", exc)
    return entry


def read_outcomes(
    mechanism: Optional[str] = None,
    case_id: Optional[str] = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    """Read recent outcome records from the local JSONL mirror.

    Synchronous local path. Cross-process/canonical reads should use
    :func:`read_outcomes_pg`.
    """
    path = _ledger_path()
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out: list[dict[str, Any]] = []
    for line in reversed(lines):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if mechanism and row.get("mechanism") != mechanism:
            continue
        if case_id and row.get("case_id") != case_id:
            continue
        out.append(row)
        if len(out) >= limit:
            break
    out.reverse()
    return out


_LEDGER_COLUMNS = (
    "ledger_id, ts, mechanism, case_id, target_key, outcome, delta, cost, "
    "judged_by, need, source, source_version, result_ref, insight_ref, "
    "action_ref, metadata"
)


def _decode_metadata(raw: Any) -> dict[str, Any]:
    """asyncpg returns jsonb as text unless a codec is registered (none is
    in db/connection.py): decode it, so readers can .get() keys."""
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, (str, bytes)) and raw:
        try:
            val = json.loads(raw)
            return val if isinstance(val, dict) else {}
        except ValueError:
            return {}
    return {}


async def read_outcomes_pg(
    mechanism: Optional[str] = None,
    case_id: Optional[str] = None,
    target_key: Optional[str] = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    """Read outcomes from Postgres (canonical); fall back to JSONL."""
    try:
        from db.connection import get_pool

        pool = await get_pool()
        if pool is not None:
            clauses, args = ["1=1"], []
            if mechanism:
                args.append(mechanism)
                clauses.append(f"mechanism = ${len(args)}")
            if case_id:
                args.append(case_id)
                clauses.append(f"case_id = ${len(args)}")
            if target_key:
                args.append(target_key)
                clauses.append(f"target_key = ${len(args)}")
            args.append(int(limit))
            rows = await pool.fetch(
                "SELECT " + _LEDGER_COLUMNS + " FROM outcome_ledger WHERE "
                + " AND ".join(clauses)
                + f" ORDER BY ts DESC LIMIT ${len(args)}",
                *args,
            )
            out = []
            for r in reversed(rows):
                d = dict(r)
                d["ts"] = d["ts"].isoformat() if hasattr(d["ts"], "isoformat") else str(d["ts"])
                d["metadata"] = _decode_metadata(d.get("metadata"))
                out.append(d)
            return out
    except Exception as exc:
        logger.warning("outcome_ledger PG read unavailable: %s", exc)
    return read_outcomes(mechanism=mechanism, case_id=case_id, limit=limit)


def summarize_outcomes(mechanism: Optional[str] = None) -> dict[str, dict[str, Any]]:
    """Aggregate helped/neutral/hurt counts and mean delta per mechanism (local JSONL)."""
    rows = read_outcomes(mechanism=mechanism, limit=2000)
    return summarize_rows(rows)


def summarize_rows(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Pure aggregation over outcome rows (shared by both read paths)."""
    by_mech: dict[str, dict[str, Any]] = {}
    for r in rows:
        m = r.get("mechanism") or "unknown"
        bucket = by_mech.setdefault(
            m, {"helped": 0, "neutral": 0, "hurt": 0, "total": 0, "delta_sum": 0.0}
        )
        o = r.get("outcome", "neutral")
        if o in _VALID_OUTCOMES:
            bucket[o] += 1
        bucket["total"] += 1
        bucket["delta_sum"] += float(r.get("delta", 0.0))
    for b in by_mech.values():
        b["mean_delta"] = round(b.pop("delta_sum") / max(1, b["total"]), 4)
    return by_mech


async def summarize_outcomes_pg() -> dict[str, dict[str, Any]]:
    """Canonical per-mechanism aggregation from Postgres."""
    rows = await read_outcomes_pg(limit=5000)
    return summarize_rows(rows)


def helped_rate(rows: list[dict[str, Any]], smoothing: float = 2.0) -> Optional[float]:
    """Learning-progress input for the curiosity drive (§5 G).

    Bayesian-shrunk helped rate: (helped + smoothing/2) / (total +
    smoothing). Matches the calibration module's shrinkage philosophy —
    a mechanism with 2/2 helped must not outrank one with 40/50. None
    when there is no evidence yet (the drive treats unknown as "not
    learning here yet", not as good or bad).
    """
    total = sum(1 for r in rows if r.get("outcome") in _VALID_OUTCOMES)
    if total == 0:
        return None
    helped = sum(1 for r in rows if r.get("outcome") == "helped")
    return (helped + smoothing / 2.0) / (total + smoothing)


async def mechanism_helped_rate(mechanism: str, limit: int = 200) -> Optional[float]:
    """Postgres-backed helped rate for one mechanism (curiosity gate)."""
    rows = await read_outcomes_pg(mechanism=mechanism, limit=limit)
    return helped_rate(rows)


def _legacy_ledger_id(line: str) -> str:
    """Deterministic id for a JSONL line written before ledger_id existed."""
    return "ol_legacy_" + hashlib.sha1(line.strip().encode("utf-8")).hexdigest()[:16]


async def backfill_jsonl_to_pg(
    path: Optional[Path] = None, keep_orphans: bool = False
) -> dict[str, Any]:
    """Copy the JSONL ledger into Postgres, idempotently (merge review 2026-12-07).

    Migration 028 made Postgres the system of record, but the outcome
    history (the JSONL file since 2026-12-03, plus every row written while
    the DB was down) stayed in the file — learners reading Postgres would
    start from zero. This copies it:
      * rows that carry a ``ledger_id`` keep it (rows written to both stores
        are skipped by ON CONFLICT — never double-counted);
      * older rows get a deterministic id from their line, so re-running
        is a no-op;
      * a line whose case_id does not exist in ``cases`` is SKIPPED by
        default: on this machine those were test runs that had written into
        the real file (222 of 976 lines, 2026-12-07), and learners must not
        train on them. ``keep_orphans=True`` stores them instead, with
        case_id NULL and the id kept in ``metadata.orphan_case_id``.
    Never deletes or rewrites the JSONL file.
    """
    from db.connection import get_pool
    from case_engine.exceptions import DatabaseUnavailableError

    pool = await get_pool()
    if pool is None:
        raise DatabaseUnavailableError("no DB pool for outcome-ledger backfill")
    src = path or _ledger_path()
    try:
        lines = src.read_text(encoding="utf-8").splitlines()
    except OSError:
        return {"read": 0, "inserted": 0, "skipped_existing": 0, "bad_lines": 0,
                "orphan_cases": 0, "path": str(src)}

    async with pool.acquire() as conn:
        known_cases = {r["case_id"] for r in await conn.fetch("SELECT case_id FROM cases")}
        read = inserted = skipped = bad = orphans = 0
        for line in lines:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except ValueError:
                bad += 1
                continue
            if not isinstance(row, dict) or not row.get("mechanism") or not row.get("target_key"):
                bad += 1
                continue
            read += 1
            ledger_id = row.get("ledger_id") or _legacy_ledger_id(line)
            metadata = dict(row.get("metadata") or {})
            case_id = row.get("case_id")
            if case_id and case_id not in known_cases:
                orphans += 1
                if not keep_orphans:
                    continue
                metadata["orphan_case_id"] = case_id
                case_id = None
            try:
                ts = datetime.fromisoformat(str(row.get("ts")))
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=timezone.utc)
            except ValueError:
                ts = datetime.now(timezone.utc)
                metadata["ts_unparsed"] = str(row.get("ts"))
            status = await conn.execute(
                """
                INSERT INTO outcome_ledger (
                    ledger_id, ts, mechanism, case_id, target_key, outcome,
                    delta, cost, judged_by, need, source, source_version,
                    result_ref, insight_ref, action_ref, metadata
                ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15,$16::jsonb)
                ON CONFLICT (ledger_id) DO NOTHING
                """,
                ledger_id, ts, str(row["mechanism"]), case_id, str(row["target_key"]),
                _normalize_outcome(str(row.get("outcome") or "neutral")),
                round(float(row.get("delta") or 0.0), 4), int(row.get("cost") or 0),
                str(row.get("judged_by") or "system"),
                row.get("need"), row.get("source"), row.get("source_version"),
                row.get("result_ref"), row.get("insight_ref"), row.get("action_ref"),
                json.dumps(metadata, default=str),
            )
            if status.endswith(" 1"):
                inserted += 1
            else:
                skipped += 1
    return {"read": read, "inserted": inserted, "skipped_existing": skipped,
            "bad_lines": bad, "orphan_cases": orphans,
            "orphans_kept": keep_orphans, "path": str(src)}
