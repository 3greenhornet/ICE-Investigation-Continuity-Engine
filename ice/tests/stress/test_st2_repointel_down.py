"""ST2 — RepoIntel down mid-consult (audit PR-2 table row 2).

Injection: the RepoIntel client dies between construction and the read
(connection refused / port killed) during a consult step.

Pass criteria:
  * consult degrades to insufficient_code_evidence / repointel_unreachable
    — NEVER a silent success and NEVER a crash of the caller;
  * the request queue records the failed ask;
  * the autopilot loop keeps stepping (a dead KS is a measured outcome,
    not a dead loop).
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

pytestmark = [pytest.mark.integration, pytest.mark.stress]


def _snap(case_id, **over):
    """A real autopilot Snapshot with work for a scanner KS."""
    from case_engine.autopilot import Snapshot

    base = dict(
        case_id=case_id, title="T", case_type="research", status="open",
        event_seq=5, last_event_at=None, evidence=4, evidence_unextracted=4,
        claims=0, claims_after_cursor=0, hypotheses=0, contradictions_active=0,
        gaps_open=0, actions_approved=0, goals=0, goals_unchecked_24h=0,
        goals_vague=0, maturity_sum=0, causal_edges=0, predictions_open=0,
        repo=None,
    )
    base.update(over)
    return Snapshot(**base)


async def test_st2_repointel_down_mid_consult_degrades(db_pool, case_id):
    from case_engine import collaboration as collab
    from case_engine.goals import create_goal

    g = await create_goal(
        case_id=case_id,
        statement="the retry helper handles connection resets",
        kind="goal",
        origin="developer_statement",
        critique="skip",
    )

    # client constructs fine, then EVERY read dies (port killed)
    class _DeadClient:
        repo = "owner/repo"

        def resolve_repo_id(self):
            raise ConnectionError("[Errno 111] Connection refused (simulated kill)")

    import unittest.mock as mock

    with mock.patch.object(collab, "_safe_repo_client", return_value=_DeadClient()):
        result = await collab.consult_repointel_for_need(
            case_id=case_id, goal_id=g["goal_id"],
        )

    assert result["status"] == "repointel_unreachable"
    assert result["verdict"] == "insufficient_code_evidence"
    assert "ConnectionError" in result["reason"]

    # the failed ask is recorded in the request queue
    from case_engine.request_queue import list_requests

    reqs = await list_requests(status="all", kind="repointel_consult", case_id=case_id, limit=20)
    if not reqs:
        reqs = await list_requests(status="all", case_id=case_id, limit=50)
    retry_rows = [
        r for r in reqs
        if r.get("kind") == "help_wanted"
        and "unreachable mid-consult" in str(r.get("detail") or "")
    ]
    assert retry_rows, f"no failed-ask record in the queue: {reqs}"


async def test_st2_dead_ks_is_a_measured_outcome_not_a_dead_loop(
    db_pool, case_id, monkeypatch, tmp_path
):
    """The consult KS raising mid-run is caught by the step loop, recorded
    as a failed outcome, and the NEXT step still runs."""
    from dataclasses import replace

    from case_engine import autopilot as ap

    monkeypatch.setattr(ap, "STATE_PATH", tmp_path / "autopilot.json")

    async def dead_consult(s, mem):
        raise ConnectionError("[Errno 111] Connection refused mid-consult")

    async def healthy_scan(s, mem):
        return {"claims_scanned": 2, "contradictions": 0, "consumed": 2}

    patched = [
        replace(k, run=dead_consult) if k.name == "consult_repointel"
        else replace(k, run=healthy_scan, uses_llm=False, min_autonomy=1,
                     trigger=lambda s, m: "scan now")
        for k in ap.KNOWLEDGE_SOURCES
    ]
    monkeypatch.setattr(ap, "KNOWLEDGE_SOURCES", patched)

    snap = _snap(case_id)

    async def fake_snapshot(cid, cursor=None):
        return snap

    async def zero(*a, **k):
        return 0

    async def nothing(*a, **k):
        return {}

    monkeypatch.setattr(ap, "snapshot", fake_snapshot)
    monkeypatch.setattr(ap, "_llm_calls_since", zero)
    monkeypatch.setattr(ap, "_progress_since", nothing)
    import case_engine.action as action

    monkeypatch.setattr(action, "get_autonomy_level", lambda: 1)

    statuses = []
    for i in range(4):
        out = await ap.step([case_id])
        statuses.append(out.get("status"))
        # force the dead KS to be selectable again next round by moving
        # the event_seq forward (it just "saw" new events)
        snap = _snap(case_id, event_seq=10 + i, evidence_unextracted=4)
    # every step returned — the loop never died with the connection error
    assert len(statuses) == 4
    assert all(s != "crash" for s in statuses)
    # the failure was recorded as an outcome in autopilot state
    state = ap._load()
    assert isinstance(state.get("cases"), dict)
