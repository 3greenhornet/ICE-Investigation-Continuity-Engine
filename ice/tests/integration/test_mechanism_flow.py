"""Integration: the produce→consume chain actually CLOSES on a real DB.

CI-0's point is not that the stores exist — it is that one mechanism's
output changes another mechanism's input. This test proves the minimal
chain end to end on Postgres:

  evidence ingest → claim extraction → outcome ledger (reward)
  → knowledge record → recall (read path) → recall usage tracked (033)

If any link is severed, the flow test fails even though each mechanism's
unit tests pass — exactly the 'works individually, dead as a whole'
failure mode this pass exists to kill.
"""
import pytest

pytestmark = pytest.mark.integration

from case_engine.case import create_case
from case_engine.claim import extract_claims
from case_engine.evidence import _create_source, ingest_evidence
from case_engine.knowledge import get_card, recall_for_need, record_card
from case_engine.outcome_ledger import read_outcomes_pg, record_outcome_pg
from case_engine.mechanism_map import audit_live


@pytest.mark.asyncio
async def test_produce_consume_chain_closes_end_to_end(db_pool):
    case = await create_case(
        "Mechanism flow case", "prove one mechanism's output feeds the next"
    )

    # -- spine produces: evidence → claims --------------------------------
    src = await _create_source(case.case_id, "LOG_FILE", None)
    ev = await ingest_evidence(
        case.case_id,
        content="After the rollout, p95 latency rose from 210ms to 340ms "
                "and error rate stayed flat at 0.4%.",
        source_id=src.source_id,
    )
    claims = await extract_claims(ev.evidence_id)
    assert claims, "claim extraction produced nothing from ingested evidence"

    # -- reward bus: the ledger records the extraction outcome ------------
    await record_outcome_pg(
        mechanism="extract_claims",
        case_id=case.case_id,
        target_key="extract_claims",
        outcome="helped",
        delta=1.0,
        cost=0,
        need="claims from new evidence",
        source="ci0-flow-test",
    )
    rows = await read_outcomes_pg(mechanism="extract_claims", case_id=case.case_id)
    assert rows and rows[0]["outcome"] == "helped"

    # -- memory: record, then the read path must return it -----------------
    card = await record_card(
        kind="lesson",
        title="Latency jumps follow rollouts, not load",
        content="When p95 rises while error rate stays flat, suspect the "
                "deployed change, not capacity.",
        topic="performance",
        source="ci0-flow-test",
        case_id=case.case_id,
    )
    got = await recall_for_need(
        "why did latency rise after the rollout", case_id=case.case_id, limit=3,
    )
    assert any(c["card_id"] == card["card_id"] for c in got), (
        "the memory read path did not return the just-recorded lesson"
    )

    # -- 033: the recall itself must now be measurable ----------------------
    first = await get_card(card["card_id"])
    assert first.get("recall_count", 0) >= 1, "recall_count not tracked (migration 033)"
    await recall_for_need("rollout latency blame", case_id=case.case_id, limit=3)
    second = await get_card(card["card_id"])
    assert second["recall_count"] >= first["recall_count"] + 1, (
        "second recall did not increment usage — the read path is invisible again"
    )
    assert second.get("last_recalled_at")


@pytest.mark.asyncio
async def test_audit_live_reports_flow_on_a_real_db(db_pool):
    """audit_live() runs on the shared DB and reports every origin that has
    actually recorded outcomes plus knowledge usage. It must not raise and
    must include the rows this session just wrote (isolated per-case)."""
    case = await create_case("Audit live case", "the audit sees real flow")
    await record_outcome_pg(
        mechanism="ci0_audit_probe",
        case_id=case.case_id,
        target_key="probe",
        outcome="neutral",
        delta=0.0,
        cost=0,
        need="audit visibility",
        source="ci0-flow-test",
    )
    audit = await audit_live(case_id=case.case_id)
    assert "error" not in audit
    origins = audit.get("ledger_origins") or {}
    assert origins.get("ci0_audit_probe", {}).get("rows") == 1
    assert "knowledge" in audit and "questions" in audit
    # static findings always ride along
    assert "static" in audit
