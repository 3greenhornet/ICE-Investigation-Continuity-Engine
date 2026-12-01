"""Concurrent writers on one case must never collide on event_seq."""
import asyncio

import pytest

pytestmark = pytest.mark.integration


@pytest.mark.asyncio
async def test_concurrent_events_get_distinct_sequence_numbers(db_pool):
    from case_engine import _emit_event
    from case_engine.case import create_case

    case = await create_case(title="event race", objective="concurrency", case_type="debug")
    await asyncio.gather(*(_emit_event(case.case_id, "case_status_changed", {"i": i}) for i in range(25)))
    async with db_pool.acquire() as conn:
        seqs = [r["event_seq"] for r in await conn.fetch(
            "SELECT event_seq FROM case_events WHERE case_id = $1 ORDER BY event_seq", case.case_id)]
    assert len(seqs) == len(set(seqs)) and seqs == list(range(1, len(seqs) + 1))
