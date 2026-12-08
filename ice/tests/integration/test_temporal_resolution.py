"""Integration tests — relative-time resolution (CONSOLIDATION §2.2-2).

The abstention (2026-12-07) is only honest when the anchor event's time
genuinely cannot be recovered. These tests pin the full contract:

  1. anchor extraction (unit-level, no DB): directions, stopword
     handling, window cues, no-cue statements;
  2. resolution against a claim that pins the anchor;
  3. resolution against evidence with observed_at;
  4. resolution against an executed action target;
  5. unresolved anchors keep abstaining (the prior behavior is intact);
  6. the contradiction gate now compares a resolved pair instead of
     abstaining — and provably disjoint resolved times still gate OUT;
  7. resolve_case_relative_claims is idempotent + bounded;
  8. every resolution emits exactly one relative_time_resolved event
     with its provenance chain.
"""

from datetime import datetime, timezone

import pytest

from case_engine.temporal import (
    extract_relative_anchor,
    resolve_case_relative_claims,
    resolve_relative_time,
)


@pytest.fixture(autouse=True)
def _enable_temporal_resolution(monkeypatch):
    """Enable relative-time lazy gate resolution within this test module."""
    monkeypatch.setenv("ICE_TEMPORAL_RESOLUTION", "1")


# ---------------------------------------------------------------------------
# 1. anchor extraction (pure)
# ---------------------------------------------------------------------------

@pytest.mark.unit
def test_anchor_extraction_directions():
    a = extract_relative_anchor("hit rate improved after the rollback")
    assert a is not None and a.direction == "lower" and "rollback" in a.anchor

    b = extract_relative_anchor("latency was fine before the config migration")
    assert b is not None and b.direction == "upper" and "config migration" in b.anchor

    c = extract_relative_anchor("errors spiked since the deploy on friday")
    assert c is not None and c.direction == "lower" and c.anchor.startswith("deploy")

    d = extract_relative_anchor("queue depth grew prior to the restart")
    assert d is not None and d.direction == "upper"


@pytest.mark.unit
def test_anchor_extraction_window_and_none():
    w = extract_relative_anchor("errors appeared during the rollout window")
    assert w is not None and w.direction == "window"

    assert extract_relative_anchor("latency was 300ms at 14:02") is None
    assert extract_relative_anchor("") is None
    # cue with no content word after it -> nothing to resolve
    assert extract_relative_anchor("improved after it") is None


# ---------------------------------------------------------------------------
# 2-4. resolution against the three sources
# ---------------------------------------------------------------------------

async def test_resolves_against_pinning_claim(case_id, db_pool):
    cid = case_id
    anchor = extract_relative_anchor("cache hit rate improved after the rollback")
    assert anchor is not None

    from case_engine.claim import create_claim
    pin = await create_claim(
        cid,
        "the rollback finished at 14:02 UTC",
        "MEASUREMENT",
        valid_from=datetime(2026, 12, 8, 14, 2, tzinfo=timezone.utc),
        valid_until=datetime(2026, 12, 8, 14, 2, tzinfo=timezone.utc),
    )
    res = await resolve_relative_time(cid, anchor)
    assert res is not None
    assert res.source_kind == "claim" and res.source_id == pin.claim_id
    assert res.new_valid_from == datetime(2026, 12, 8, 14, 2, tzinfo=timezone.utc)
    assert res.new_valid_until is None


async def _mk_source(cid: str):
    from case_engine.evidence import _create_source
    return await _create_source(cid, "LOG_FILE", f"log-{cid}")


async def test_resolves_against_evidence_observed_at(case_id, db_pool):
    cid = case_id
    anchor = extract_relative_anchor("errors dropped after the restart")
    assert anchor is not None

    src = await _mk_source(cid)
    from case_engine.evidence import ingest_evidence
    ev = await ingest_evidence(
        cid,
        "restart of api-gateway completed; service healthy",
        src.source_id,
        observed_at=datetime(2026, 12, 8, 9, 30, tzinfo=timezone.utc),
    )
    res = await resolve_relative_time(cid, anchor)
    assert res is not None
    assert res.source_kind == "evidence" and res.source_id == ev.evidence_id
    assert res.new_valid_from == datetime(2026, 12, 8, 9, 30, tzinfo=timezone.utc)


async def test_resolves_against_executed_action(case_id, db_pool):
    cid = case_id
    anchor = extract_relative_anchor("throughput fell after the index rebuild")
    assert anchor is not None

    from case_engine.action import approve_action, create_action, execute_action
    import tempfile
    from pathlib import Path
    # The INSPECT executor needs a real file; the target must ALSO name
    # the anchor phrase for the resolution to match it.
    tmp = Path(tempfile.gettempdir()) / "index-rebuild-log.txt"
    tmp.write_text("index rebuild on db-01 completed\n")
    act = await create_action(
        cid, "INSPECT", target=str(tmp),
        expected_outcome="index rebuild completion time")
    await approve_action(act.action_id)
    await execute_action(act.action_id)

    res = await resolve_relative_time(cid, anchor)
    assert res is not None
    assert res.source_kind == "action" and res.source_id == act.action_id
    assert res.new_valid_from is not None


# ---------------------------------------------------------------------------
# 5. unresolved anchors keep abstaining
# ---------------------------------------------------------------------------

async def test_unresolved_anchor_returns_none(case_id, db_pool):
    cid = case_id
    anchor = extract_relative_anchor("morale improved after the reorg")
    assert anchor is not None
    assert await resolve_relative_time(cid, anchor) is None


# ---------------------------------------------------------------------------
# 6. the gate compares resolved pairs (not abstain) — via the lazy path
# ---------------------------------------------------------------------------

async def test_gate_resolves_instead_of_abstaining(case_id, db_pool):
    cid = case_id
    from case_engine.claim import create_claim, get_claim
    from case_engine.contradiction import check_temporal_compatibility

    # point measurement at 13:00 (BEFORE the rollback at 14:02): a
    # 'latency improved after the rollback' claim must be provably
    # disjoint from it once resolved.
    point = await create_claim(
        cid, "cache hit rate was 60% at 13:00", "MEASUREMENT",
        valid_from=datetime(2026, 12, 8, 13, 0, tzinfo=timezone.utc),
        valid_until=datetime(2026, 12, 8, 13, 0, tzinfo=timezone.utc),
    )
    prose = await create_claim(
        cid, "cache hit rate improved to 90% after the rollback", "OBSERVATION",
    )
    pin = await create_claim(
        cid, "the rollback finished at 14:02 UTC", "MEASUREMENT",
        valid_from=datetime(2026, 12, 8, 14, 2, tzinfo=timezone.utc),
        valid_until=datetime(2026, 12, 8, 14, 2, tzinfo=timezone.utc),
    )

    ok, reason = await check_temporal_compatibility(
        await get_claim(prose.claim_id), await get_claim(point.claim_id)
    )
    # Resolved to valid_from=14:02; the point at 13:00 ends before that
    # -> provably disjoint -> gated out with the range reason (NOT the
    # abstention reason).
    assert ok is False
    assert "Non-overlapping" in (reason or ""), reason

    # A point measurement AFTER the rollback (15:00) is now comparable:
    point2 = await create_claim(
        cid, "cache hit rate was 91% at 15:00", "MEASUREMENT",
        valid_from=datetime(2026, 12, 8, 15, 0, tzinfo=timezone.utc),
        valid_until=datetime(2026, 12, 8, 15, 0, tzinfo=timezone.utc),
    )
    prose2 = await create_claim(
        cid, "cache hit rate stayed near 88% after the rollback", "OBSERVATION",
    )
    ok2, reason2 = await check_temporal_compatibility(
        await get_claim(prose2.claim_id), await get_claim(point2.claim_id)
    )
    assert ok2 is True, reason2


# ---------------------------------------------------------------------------
# 7. batch resolution: idempotent + bounded
# ---------------------------------------------------------------------------

async def test_batch_resolution_idempotent(case_id, db_pool):
    cid = case_id
    from case_engine.claim import create_claim

    await create_claim(cid, "p95 fell after the cache warmup", "OBSERVATION")
    await create_claim(cid, "error rate rose after the cache warmup", "OBSERVATION")
    await create_claim(
        cid, "cache warmup completed at 08:00", "MEASUREMENT",
        valid_from=datetime(2026, 12, 8, 8, 0, tzinfo=timezone.utc),
        valid_until=datetime(2026, 12, 8, 8, 0, tzinfo=timezone.utc),
    )

    first = await resolve_case_relative_claims(cid)
    assert len(first) == 2
    # Second pass: both claims now carry bounds -> no candidates.
    second = await resolve_case_relative_claims(cid)
    assert second == []


# ---------------------------------------------------------------------------
# 8. one event per resolution, with provenance
# ---------------------------------------------------------------------------

async def test_resolution_emits_event_with_provenance(case_id, db_pool):
    cid = case_id
    from case_engine.claim import create_claim
    from db.connection import get_pool

    await create_claim(cid, "queue depth shrank after the failover", "OBSERVATION")
    await create_claim(
        cid, "failover completed at 11:00 UTC", "MEASUREMENT",
        valid_from=datetime(2026, 12, 8, 11, 0, tzinfo=timezone.utc),
        valid_until=datetime(2026, 12, 8, 11, 0, tzinfo=timezone.utc),
    )
    res = await resolve_case_relative_claims(cid)
    assert len(res) == 1

    pool = await get_pool()
    async with pool.acquire() as conn:
        rows = await conn.fetch(
            "SELECT payload FROM case_events WHERE case_id = $1 "
            "AND event_type = 'relative_time_resolved'", cid,
        )
    assert len(rows) == 1
    payload = rows[0]["payload"]
    if isinstance(payload, str):
        import json as _json
        payload = _json.loads(payload)
    assert payload["source_kind"] == "claim"
    assert payload["anchor"] == "failover"
    assert payload["new_valid_from"].startswith("2026-12-08T11:00")
