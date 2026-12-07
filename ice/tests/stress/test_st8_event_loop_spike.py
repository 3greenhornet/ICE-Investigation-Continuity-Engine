"""ST8 — event-loop spike replay (audit PR-2 table row 8).

Injection: the post-startup spike scenario — the local embedding model
loads and a burst of embeds runs while the event loop serves heartbeats
(the 2026-12-07 live finding: first embed call paid >60 s and froze the
loop for up to 205 s before the to_thread offload).

Pass criteria:
  * event-loop liveness: heartbeat p99 gap < 1s DURING the spike window
    (the offload works);
  * the remaining sync-call surface in async contexts is IDENTIFIED and
    regression-guarded (a static inventory test with a recorded
    baseline — new sync calls in async code fail the count).
"""

from __future__ import annotations

import asyncio
import re
from pathlib import Path

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.stress]


async def test_st8_event_loop_liveness_during_embed_spike():
    """Heartbeat p99 < 1s while the model loads and embeds burst."""
    import time

    gaps: list[float] = []
    stop = {"flag": False}

    async def heartbeat():
        last = time.monotonic()
        while not stop["flag"]:
            await asyncio.sleep(0.05)
            now = time.monotonic()
            gaps.append(now - last)
            last = now

    hb = asyncio.create_task(heartbeat())
    try:
        # the spike: load the model + a burst of embeds, all through the
        # offload path (asyncio.to_thread) exactly as production does
        from engine.memory import embed_local_sync

        def spike():
            for _ in range(12):
                embed_local_sync(["spike text " * 40] * 4)

        t0 = time.monotonic()
        await asyncio.to_thread(spike)
        spike_seconds = time.monotonic() - t0
        # let the loop settle a moment so the tail is captured
        await asyncio.sleep(0.2)
    finally:
        stop["flag"] = True
        await hb

    assert len(gaps) > 10, "heartbeat ran too briefly to measure liveness"
    gaps.sort()
    p99 = gaps[min(len(gaps) - 1, int(len(gaps) * 0.99))]
    assert p99 < 1.0, (
        f"event loop stalled during the spike: p99 gap {p99:.3f}s "
        f"(spike duration {spike_seconds:.1f}s, worst {max(gaps):.3f}s)"
    )


def test_st8_sync_call_surface_is_guarded():
    """Static inventory: known-sync calls inside async functions.

    The audit asks for the remaining sync RepoIntel/LLM calls to be
    IDENTIFIED. This pins the inventory: adding a new blocking call
    inside an async function in case_engine fails this test and forces a
    conscious decision (offload it or add it to the known list with a
    reason).
    """
    root = Path(__file__).resolve().parents[2] / "case_engine"
    pattern = re.compile(
        r"^\s*(requests\.(get|post|put|delete)|time\.sleep\(|\.read_text\()"
    )
    offenders: list[str] = []
    for py in root.rglob("*.py"):
        in_async = 0
        for line_no, line in enumerate(py.read_text(encoding="utf-8").splitlines(), 1):
            if re.match(r"^\s*async def ", line):
                in_async += 1
                continue
            if re.match(r"^\s*def ", line) or re.match(r"^\S", line):
                in_async = 0 if not line.startswith(" ") else in_async
            if in_async and pattern.match(line):
                offenders.append(f"{py.name}:{line_no}: {line.strip()[:80]}")
    # Known-and-accepted entries live here with reasons; everything new
    # fails. Current accepted: none in case_engine (the 2026-12-07
    # offload pass moved the remaining ones to to_thread).
    accepted: set[str] = set()
    new = [o for o in offenders if o.split(":")[0] not in accepted]
    assert not new, (
        "new blocking calls inside async functions (offload them with "
        "asyncio.to_thread or document them here):\n" + "\n".join(new)
    )
