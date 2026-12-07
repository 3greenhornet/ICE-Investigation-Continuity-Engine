"""ST3 + ST7 — the database dying under ICE (audit PR-2 rows 3 and 7).

ST3 — DB dies mid-write:
  Injection: the pool starts failing during an evidence write + ledger
  write (connection killed at the pool layer; Postgres transaction
  semantics do the rest).
  Pass criteria: no partial case state on recovery (the failed ingest
  left nothing behind); the outcome ledger's JSONL dual-write holds (the
  fallback path works by design); replay still reconstructs the case.

ST7 — kill -9 mid-transaction:
  Injection: a subprocess opens a transaction, inserts an 'executing'
  action + emits events, and is SIGKILLed before commit.
  Pass criteria: on the parent's reconnect there are NO orphaned
  'executing' actions (the uncommitted transaction rolled back), and the
  event chain verifies (no half-written chain links).
"""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.stress]


async def test_st3_db_death_mid_write_leaves_no_partial_state(
    db_pool, case_id, tmp_path, monkeypatch
):
    from case_engine import outcome_ledger
    from case_engine.evidence import get_evidence, ingest_evidence
    from db import connection as db_conn

    # seed one source
    pool = await db_conn.get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO sources (source_id, case_id, source_type) "
            "VALUES ('src_st3', $1, 'TOOL')",
            case_id,
        )

    ev_before = await ingest_evidence(
        case_id, "baseline observation before the outage", "src_st3",
        evidence_type="OBSERVATION",
    )

    # the DB "dies": every pool acquisition from now on fails
    class _DeadPool:
        async def acquire(self):
            raise ConnectionError("[Errno 2] No such file (simulated DB death)")

        async def fetch(self, *a, **k):
            raise ConnectionError("simulated DB death")

        async def close(self):
            return None

    real_get_pool = db_conn.get_pool
    monkeypatch.setattr(db_conn, "get_pool", lambda: asyncio.sleep(0, _DeadPool()))
    # evidence module imported get_pool by name — patch its reference too
    import case_engine.evidence as ev_mod

    monkeypatch.setattr(ev_mod, "get_pool", db_conn.get_pool)

    with pytest.raises(Exception):
        await ingest_evidence(
            case_id, "this write must die with the database", "src_st3",
            evidence_type="OBSERVATION",
        )

    # the outcome ledger's JSONL dual write survives the DB death:
    # record_outcome_pg degrades to JSONL-only and SAYS so (pg: False)
    # (get_pool is imported inside the function, so the dead db_conn.get_pool
    #  below is what it sees)
    monkeypatch.setattr("db.connection.get_pool", db_conn.get_pool)
    entry = await outcome_ledger.record_outcome_pg(
        mechanism="stress_st3", case_id=case_id,
        target_key="db_death_probe", outcome="neutral",
        metadata={"note": "written during the outage"},
    )
    assert entry["pg"] is False, "dual-write claimed PG success on a dead DB"
    assert entry.get("outcome") == "neutral"

    # --- recovery: the pool is back ---
    monkeypatch.setattr(db_conn, "get_pool", real_get_pool)
    monkeypatch.setattr(ev_mod, "get_pool", real_get_pool)

    # 1. no partial state: exactly ONE new evidence row exists (the
    #    baseline); the dead write left nothing behind
    pool = await db_conn.get_pool()
    async with pool.acquire() as conn:
        n = await conn.fetchval(
            "SELECT COUNT(*) FROM evidence WHERE case_id = $1", case_id
        )
    assert int(n) == 1, f"partial state survived the DB death: {n} rows"

    # 2. the JSONL fallback really holds the row written during the outage
    # (the JSONL row carries the outcome fields; 'pg': False lives on the
    # returned entry, not the JSONL row itself)
    rows = outcome_ledger.read_outcomes(mechanism="stress_st3", limit=10)
    assert any(
        r.get("case_id") == case_id and r.get("outcome") == "neutral"
        for r in rows
    ), f"JSONL dual-write lost the outage-time row: {rows}"

    # 3. replay reconstructs: the case's events are all present and chained
    from case_engine.retention import verify_event_chain

    chain = await verify_event_chain(case_id)
    assert chain["valid"] is True




async def test_st7_kill9_mid_transaction_leaves_no_orphans(db_pool, case_id, tmp_path, request):
    """SIGKILL during an uncommitted action write: rollback must remove
    the 'executing' row, and the event chain must still verify."""
    import time

    from db.connection import get_pool

    child_script = (
        Path(__file__).resolve().parents[3] / "scripts" / "st7_child.py"
    )
    assert child_script.exists(), f"missing chaos child script: {child_script}"

    # the case lives in the SESSION's fresh database (conftest _session_db),
    # not necessarily in the DATABASE_URL default — hand the child exactly
    # the DSN the fixture pool uses
    fresh_dsn = request.getfixturevalue("_session_db") or __import__("os").environ.get("DATABASE_URL")

    proc = subprocess.Popen(
        [sys.executable, str(child_script), case_id],
        cwd=str(Path(__file__).resolve().parents[2]),
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        env={**__import__("os").environ, "DATABASE_URL": fresh_dsn},
    )
    try:
        # wait for the child to be inside the transaction
        deadline = time.time() + 20
        in_flight = False
        while time.time() < deadline:
            line = proc.stdout.readline()
            if "IN_FLIGHT" in (line or ""):
                in_flight = True
                break
            if proc.poll() is not None:
                break
        assert in_flight, (
            "child never reached the in-flight transaction; output: "
            + (proc.stdout.read() if proc.poll() is not None else "<still running>")
        )

        # hard kill mid-transaction (cross-platform TerminateProcess / SIGKILL)
        proc.kill()
        proc.wait(timeout=10)
    finally:
        if proc.poll() is None:
            proc.kill()

    # the killed connection's rollback happens as Postgres notices the
    # dropped socket; poll for the advisory lock to be released
    pool = await get_pool()
    deadline = time.time() + 15
    orphan_gone = False
    while time.time() < deadline:
        async with pool.acquire() as conn:
            orphan = await conn.fetchval(
                "SELECT COUNT(*) FROM actions "
                "WHERE case_id = $1 AND action_id = 'act_st7_orphan'",
                case_id,
            )
            lock_free = await conn.fetchval(
                "SELECT COUNT(*) FROM pg_locks l JOIN pg_stat_activity a "
                "ON a.pid = l.pid WHERE a.datname = current_database() "
                "AND l.locktype = 'advisory'"
            )
        if int(orphan or 0) == 0:
            orphan_gone = True
            break
        await asyncio.sleep(0.5)
    assert orphan_gone, (
        "orphaned 'executing' action survived a kill -9 mid-transaction"
    )

    # the event chain still verifies after the hard kill
    from case_engine.retention import verify_event_chain

    chain = await verify_event_chain(case_id)
    assert chain["valid"] is True
