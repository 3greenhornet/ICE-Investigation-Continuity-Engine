"""ST4 — concurrent agents (audit PR-2 table row 4).

Injection: 4 parallel sessions writing cases / notes / goals / events on
shared state (one case for the event-ordering check, four cases for the
lost-write check, and the autopilot state file for the file-lock check).

Pass criteria:
  * no lost writes — every goal/note row created by the 4 workers exists;
  * event sequence per case stays strictly ordered (1..N, contiguous,
    no duplicates) — the advisory-lock numbering holds under contention;
  * the autopilot state file survives concurrent _merge_and_save calls
    (the file lock holds; the file is valid JSON afterwards).
"""

from __future__ import annotations

import asyncio
import json

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.stress]


async def test_st4_concurrent_writes_no_loss_and_strict_event_order(db_pool, case_id):
    from case_engine import _emit_event
    from case_engine.goals import create_goal
    from db.connection import get_pool

    # 4 workers x 10 goals each on the SHARED case + interleaved events
    N_WORKERS, N_EACH = 4, 10

    async def worker(worker_id: int):
        made = []
        for i in range(N_EACH):
            g = await create_goal(
                case_id=case_id,
                statement=f"st4 goal w{worker_id}-{i}",
                kind="goal", origin="developer_statement", critique="skip",
            )
            made.append(g["goal_id"])
            await _emit_event(case_id, "case_note_added",
                              {"worker": worker_id, "i": i})
        return made

    results = await asyncio.gather(*[worker(w) for w in range(N_WORKERS)])
    all_goal_ids = [gid for chunk in results for gid in chunk]

    pool = await get_pool()
    async with pool.acquire() as conn:
        present = await conn.fetchval(
            "SELECT COUNT(*) FROM project_goals WHERE case_id = $1 "
            "AND statement LIKE 'st4 goal%'",
            case_id,
        )
        seqs = [int(r["event_seq"]) for r in await conn.fetch(
            "SELECT event_seq FROM case_events WHERE case_id = $1 "
            "ORDER BY event_seq",
            case_id,
        )]

    # 1. no lost writes
    assert int(present) == N_WORKERS * N_EACH, (
        f"lost writes: {present}/{N_WORKERS * N_EACH} goals survived"
    )

    # 2. strictly ordered, contiguous, unique event sequence
    assert seqs == list(range(1, len(seqs) + 1)), (
        f"event sequence broken under contention: first anomalies "
        f"{[s for i, s in enumerate(seqs, 1) if s != i][:5]}"
    )

    # 3. the hash chain held under the same contention
    from case_engine.retention import verify_event_chain

    chain = await verify_event_chain(case_id)
    assert chain["valid"] is True, f"chain broke under contention: {chain}"


async def test_st4_autopilot_state_file_lock_holds(db_pool, monkeypatch, tmp_path):
    """Concurrent _merge_and_save calls: the state file is valid JSON and
    every writer's journal entry survives (the file lock serialises)."""
    from case_engine import autopilot as ap

    state_path = tmp_path / "autopilot.json"
    monkeypatch.setattr(ap, "STATE_PATH", state_path)

    def saver_sync(worker_id: int):
        for i in range(15):
            ap._merge_and_save(
                f"case_st4_{worker_id}",
                {"n": i},
                f"st4|w{worker_id}",
                0.5,
                [{"source_key": f"src|w{worker_id}", "reward": 0.5}],
                {"note": f"w{worker_id}-{i}"},
            )

    async def saver(worker_id: int):
        # the merge+save is synchronous and file-locked; run it in a thread
        # so 4 workers genuinely contend on the lock at once
        await asyncio.to_thread(saver_sync, worker_id)

    await asyncio.gather(*[saver(w) for w in range(4)])

    data = json.loads(state_path.read_text(encoding="utf-8"))
    # all 4 cases present with their final state (no lost writer)
    for w in range(4):
        case_state = data["cases"].get(f"case_st4_{w}")
        assert case_state is not None, f"writer {w}'s case lost entirely"
        assert case_state.get("n") == 14, case_state
    # the GLOBAL journal carries every writer's entries under the bound
    journal = data.get("journal", [])
    assert len(journal) >= 4, f"journal lost entries under contention: {len(journal)}"
    assert len(journal) <= ap.JOURNAL_MAX
    # every writer contributed at least one journal entry
    for w in range(4):
        assert any(str(e.get("note", "")).startswith(f"w{w}-") for e in journal), (
            f"writer {w} left no journal trace"
        )
