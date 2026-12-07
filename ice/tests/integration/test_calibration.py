"""Integration tests for external-LLM evidence weight calibration
(case_engine/calibration.py, Part 4 polish 2026-12-07). Requires Postgres.

Seeds the outcome chain end to end: external-LLM analysis -> MODEL_INFERENCE
evidence with source_llm -> claim backed by that evidence -> hypothesis ->
SUPPORTS edge -> CONFIRMED/FALSIFIED status, then verifies the per-LLM
reliability scan, the shrinkage, and that _evidence_weight picks up the
calibrated value. Uses ICE_LLM_WEIGHT_MIN_SAMPLES=3 so the chain is short.
"""

import os

import pytest

from case_engine.case import create_case
from case_engine.calibration import (
    PLACEHOLDER_WEIGHT,
    compute_external_llm_reliability,
    external_llm_weight,
    reset_calibration_cache,
)
from case_engine.claim import create_claim
from case_engine.evidence import ingest_external_analysis
from case_engine.evidence_graph import add_edge, EdgeRelation
from case_engine.hypothesis import (
    _evidence_weight,
    create_hypothesis,
    set_hypothesis_status,
)

_case_seq = 0


async def _fresh_case():
    global _case_seq
    _case_seq += 1
    return await create_case(
        f"Calibration case {_case_seq}", "Test LLM weight calibration", case_type="debug"
    )


async def _seed_outcome(llm: str, hypothesis_status: str, n: int) -> list:
    """n external analyses, each -> claim -> hypothesis -> resolved status."""
    ev_ids = []
    for i in range(n):
        case = await _fresh_case()
        ev = await ingest_external_analysis(
            case.case_id,
            llm_name=llm,
            prompt_used=f"analyze incident {i} of {llm}",
            analysis_text=(
                f"The root cause is the connection pool exhaustion variant {i}."
            ),
        )
        ev_ids.append(ev.evidence_id)
        claim = await create_claim(
            case.case_id,
            f"The pool exhaustion explains incident {i}",
            "OBSERVATION",
            supporting_evidence_ids=[ev.evidence_id],
        )
        hyp = await create_hypothesis(
            case.case_id,
            f"Pool exhaustion caused incident {i}",
            initial_confidence=0.5,
            reason="calibration test",
        )
        await add_edge(
            case_id=case.case_id,
            from_node=claim.claim_id,
            from_type="claim",
            to_node=hyp.hypothesis_id,
            to_type="hypothesis",
            relation=EdgeRelation.SUPPORTS,
            weight=0.9,
        )
        await set_hypothesis_status(
            hyp.hypothesis_id, hypothesis_status, "calibration test outcome"
        )
    return ev_ids


@pytest.fixture(autouse=True)
def _calibration_env(monkeypatch):
    monkeypatch.setenv("ICE_LLM_WEIGHT_MIN_SAMPLES", "3")
    monkeypatch.setenv("ICE_LLM_WEIGHT_CALIBRATION", "auto")
    reset_calibration_cache()
    yield
    reset_calibration_cache()
    os.environ.pop("ICE_LLM_WEIGHT_MIN_SAMPLES", None)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_confirmed_llm_analyses_are_capped_at_placeholder_by_default(db_pool):
    """Contract (AGENTS/CLAUDE.md): the 0.4 placeholder must not be RAISED
    without an explicit decision. Default ceiling = the placeholder; the
    uncapped value is still reported so the evidence is not hidden."""
    await _seed_outcome("capped-llm", "CONFIRMED", n=4)
    report = await compute_external_llm_reliability()
    entry = report["per_llm"]["capped-llm"]
    assert entry["method"] == "calibrated"
    assert entry["capped"] is True
    assert entry["uncapped_weight"] == pytest.approx(0.5714, abs=1e-3)
    assert entry["weight"] == PLACEHOLDER_WEIGHT
    w, factors = await external_llm_weight("capped-llm")
    assert w == PLACEHOLDER_WEIGHT
    assert factors["capped"] is True


@pytest.mark.integration
@pytest.mark.asyncio
async def test_confirmed_llm_analyses_raise_the_weight(db_pool, monkeypatch):
    monkeypatch.setenv("ICE_LLM_WEIGHT_MAX", "1.0")  # explicit opt-in to raising
    await _seed_outcome("claude-3.5-sonnet", "CONFIRMED", n=4)
    report = await compute_external_llm_reliability()
    entry = report["per_llm"]["claude-3.5-sonnet"]
    assert entry["n"] == 4
    assert entry["hits"] == 4
    assert entry["method"] == "calibrated"
    # (4 + 4) / (4 + 10) = 0.571 — above the placeholder, below 1.0
    assert entry["weight"] == pytest.approx(0.5714, abs=1e-3)

    w, factors = await external_llm_weight("claude-3.5-sonnet")
    assert w == pytest.approx(0.5714, abs=1e-3)
    assert factors["method"] == "calibrated"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_falsified_llm_analyses_lower_the_weight(db_pool):
    ids = await _seed_outcome("always-wrong-llm", "FALSIFIED", n=4)
    report = await compute_external_llm_reliability()
    entry = report["per_llm"]["always-wrong-llm"]
    assert entry["hits"] == 0
    # (0 + 4) / (4 + 10) = 0.2857 — below the placeholder
    assert entry["weight"] == pytest.approx(0.2857, abs=1e-3)

    w, _ = await external_llm_weight("always-wrong-llm")
    assert w < PLACEHOLDER_WEIGHT
    # and the confidence loop picks it up through _evidence_weight
    got = await _evidence_weight(ids[0])
    assert got == pytest.approx(0.2857, abs=1e-3)


@pytest.mark.integration
@pytest.mark.asyncio
async def test_insufficient_samples_keep_placeholder(db_pool):
    await _seed_outcome("thin-llm", "CONFIRMED", n=2)  # below MIN_SAMPLES=3
    report = await compute_external_llm_reliability()
    entry = report["per_llm"]["thin-llm"]
    assert entry["method"] == "placeholder_insufficient_samples"
    assert entry["weight"] == PLACEHOLDER_WEIGHT

    w, factors = await external_llm_weight("thin-llm")
    assert w == PLACEHOLDER_WEIGHT
    assert factors["method"] == "placeholder_insufficient_samples"


@pytest.mark.integration
@pytest.mark.asyncio
async def test_unseen_llm_is_exactly_placeholder(db_pool):
    """Other tests in this session leave resolved outcomes behind, so the
    honest assertion is about an LLM with NO rows, not an empty table."""
    report = await compute_external_llm_reliability()
    unseen = f"never-seen-{_case_seq}"
    assert unseen not in report["per_llm"]
    w, factors = await external_llm_weight(unseen)
    assert w == PLACEHOLDER_WEIGHT
    assert factors["method"] == "placeholder_no_data"
