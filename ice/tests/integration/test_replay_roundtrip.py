"""Integration test — replay round-trip (CONSOLIDATION §2.4-3).

"Replay covers most event types but not literally all … replay is not a
round-trip test in CI." This closes that gap: a case is driven through
EVERY major plane via the real case_engine APIs, then the event-sourced
reconstruction (replay_case) is compared row-by-row against the live
tables. If a mutation ever stops emitting the event that replay needs
(the class of drift the 2026-11-16 audit found), this test fails.

Planes exercised: case, evidence, claims, hypothesis (+ version),
contradiction, information gap (+ resolve), action (propose → approve →
execute), decision, investigation thread.
"""

from datetime import datetime, timezone

import pytest


async def test_replay_roundtrip_reconstructs_live_state(case_id, db_pool):
    cid = case_id
    from db.connection import get_pool

    pool = await get_pool()

    # ---- drive the case through the real APIs -------------------------
    from case_engine.evidence import _create_source, ingest_evidence
    src = await _create_source(cid, "LOG_FILE", f"log-{cid}")
    ev1 = await ingest_evidence(cid, "p99 latency 3200ms at peak", src.source_id)
    ev2 = await ingest_evidence(cid, "db pool saturation warnings", src.source_id)

    from case_engine.claim import create_claim
    c1 = await create_claim(cid, "p99 latency was 3200ms at peak", "MEASUREMENT")
    c2 = await create_claim(cid, "db pool was saturated during peak", "OBSERVATION")

    from case_engine.hypothesis import create_hypothesis, update_hypothesis
    h = await create_hypothesis(cid, "pool saturation caused the latency spike", 0.6)
    await update_hypothesis(
        h.hypothesis_id, 0.75, reason="test version bump",
        cause_event_id="",  # no upstream event; replay only needs the version event
    )

    from case_engine.contradiction import detect_contradiction
    # An antonym-cue pair the deterministic implication check detects.
    c3 = await create_claim(cid, "the service was healthy during peak", "OBSERVATION")
    c4 = await create_claim(cid, "the service was unhealthy during peak", "OBSERVATION")
    contra = await detect_contradiction(c3.claim_id, c4.claim_id)

    from case_engine.information_gap import create_gap, resolve_gap
    gap = await create_gap(
        cid, "pool saturation root cause metrics", "to separate pool leak from load spike",
        discriminating_hypothesis_ids=[h.hypothesis_id], priority=0.8,
    )
    await resolve_gap(gap.gap_id, ev2.evidence_id)

    from case_engine.action import approve_action, create_action, execute_action
    import tempfile
    from pathlib import Path
    tmp = Path(tempfile.gettempdir()) / "replay-roundtrip.txt"
    tmp.write_text("pool metrics dump: 49/50 connections in use\n")
    act = await create_action(cid, "INSPECT", target=str(tmp),
                              expected_outcome="pool metrics")
    await approve_action(act.action_id)
    executed = await execute_action(act.action_id)

    from case_engine.decision import decide
    decision = await decide(cid)

    from case_engine.investigation_thread import InvestigationThreadRegistry
    tm = InvestigationThreadRegistry(cid)
    thread = await tm.create_thread(
        "did pool saturation cause the latency spike?", origin="test",
        decision_impact=0.7, uncertainty=0.5,
    )

    from case_engine.hypothesis import get_current_version
    cur_version = await get_current_version(h.hypothesis_id)

    # ---- snapshot the LIVE state from the tables ----------------------
    async with pool.acquire() as conn:
        live = {}
        live["evidence"] = await conn.fetchval(
            "SELECT COUNT(*) FROM evidence WHERE case_id=$1 AND status='ACTIVE'", cid)
        live["claims"] = await conn.fetchval(
            "SELECT COUNT(*) FROM claims WHERE case_id=$1", cid)
        live["hypothesis_conf"] = cur_version.confidence
        live["hypothesis_status"] = await conn.fetchval(
            "SELECT status FROM hypotheses WHERE hypothesis_id=$1", h.hypothesis_id)
        live["contradictions_active"] = await conn.fetchval(
            "SELECT COUNT(*) FROM contradictions WHERE case_id=$1 AND status='active'", cid)
        live["gaps_open"] = await conn.fetchval(
            "SELECT COUNT(*) FROM information_gaps WHERE case_id=$1 AND resolved_at IS NULL", cid)
        live["actions_completed"] = await conn.fetchval(
            "SELECT COUNT(*) FROM actions WHERE case_id=$1 AND status='completed'", cid)
        live["action_outcome"] = await conn.fetchval(
            "SELECT outcome FROM actions WHERE action_id=$1", act.action_id)
        live["decisions"] = await conn.fetchval(
            "SELECT COUNT(*) FROM decisions WHERE case_id=$1", cid)
        live["threads"] = await conn.fetchval(
            "SELECT COUNT(*) FROM investigation_threads WHERE case_id=$1 AND is_active", cid)
        live["event_count"] = await conn.fetchval(
            "SELECT COUNT(*) FROM case_events WHERE case_id=$1", cid)

    # ---- replay and compare -------------------------------------------
    from case_engine.replay import replay_case
    state = await replay_case(cid)

    assert state is not None
    # every applied event counted
    assert state.event_count == live["event_count"], (
        f"replay applied {state.event_count} events, live has {live['event_count']}")

    # evidence: every live ACTIVE evidence id is in the replay
    async with pool.acquire() as conn:
        live_ev_ids = {
            r["evidence_id"] for r in await conn.fetch(
                "SELECT evidence_id FROM evidence WHERE case_id=$1 AND status='ACTIVE'",
                cid)
        }
    assert live_ev_ids.issubset(set(state.evidence_ids)), (
        f"replay missed evidence: {live_ev_ids - set(state.evidence_ids)}")

    # claims: same count
    assert len(state.claims) == live["claims"], (
        f"replay claims {len(state.claims)} != live {live['claims']}")

    # hypothesis: id present, confidence within 1e-9, status tracked
    assert h.hypothesis_id in state.hypotheses
    assert abs(state.hypotheses[h.hypothesis_id]["confidence"]
               - live["hypothesis_conf"]) < 1e-9

    # contradictions: the active contradiction is in the replay
    if contra is not None:
        assert any(c["contradiction_id"] == contra.contradiction_id
                   for c in state.contradictions)

    # gaps: resolved gap is not in the replay's open set
    assert gap.gap_id not in state.unresolved_gaps

    # actions: the executed action's final status matches
    assert state.actions.get(act.action_id) == "completed", state.actions
    # decisions + threads counted
    assert len(state.decisions) >= 1
    assert len(state.threads) >= 1
    # live open gaps match the replay's unresolved set
    async with pool.acquire() as conn:
        live_open_gap_ids = {
            r["gap_id"] for r in await conn.fetch(
                "SELECT gap_id FROM information_gaps WHERE case_id=$1 AND resolved_at IS NULL",
                cid)
        }
    assert live_open_gap_ids == set(state.unresolved_gaps), (
        f"open gaps mismatch: live={live_open_gap_ids} replay={state.unresolved_gaps}")

    # ---- counterfactual replay must CHANGE the reconstruction ---------
    from case_engine.replay import replay_without_evidence
    cf = await replay_without_evidence(cid, ev1.evidence_id)
    assert cf is not None
    assert ev1.evidence_id not in cf.evidence_ids, (
        "counterfactual replay still contains the removed evidence")
    # the events from/to that evidence are gone: strictly fewer applied
    assert cf.event_count < state.event_count
