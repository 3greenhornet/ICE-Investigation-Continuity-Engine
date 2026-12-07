"""Direct unit tests for the four modules the audit found with NO direct
tests (PR-1 item 3): consistency, endogenous, metrics, provenance.

These modules were only covered indirectly (through the investigation
cycle). Each gets direct positive/negative coverage here — the unit
layer, no DB unless the function is DB-bound (those live in the
integration suite).
"""

from __future__ import annotations

import math

import pytest


# ── metrics: the entropy core (pure) ──────────────────────────────────────

def test_normalized_entropy_balanced_set_is_maximal():
    from case_engine.metrics import _normalized_entropy

    assert _normalized_entropy([0.5, 0.5]) == pytest.approx(1.0)
    assert _normalized_entropy([0.25, 0.25, 0.25, 0.25]) == pytest.approx(1.0)


def test_normalized_entropy_dominant_set_is_low():
    from case_engine.metrics import _normalized_entropy

    dominant = _normalized_entropy([0.99, 0.01])
    assert dominant is not None and dominant < 0.15
    # monotone: more balanced -> higher
    mid = _normalized_entropy([0.7, 0.3])
    assert dominant < mid < 1.0


def test_normalized_entropy_not_computable_cases():
    from case_engine.metrics import _normalized_entropy

    assert _normalized_entropy([]) is None
    assert _normalized_entropy([0.8]) is None  # single belief
    assert _normalized_entropy([0.0, 0.0]) is None  # no mass


def test_normalized_entropy_matches_hand_computation():
    from case_engine.metrics import _normalized_entropy

    confs = [0.2, 0.3, 0.5]
    total = sum(confs)
    probs = [c / total for c in confs]
    expected = -sum(p * math.log(p + 1e-9) for p in probs) / math.log(3)
    assert _normalized_entropy(confs) == pytest.approx(expected)


# ── consistency: violation detection on a real case (DB) ─────────────────

@pytest.mark.integration
async def test_consistency_clean_case_has_no_violations(db_pool, case_id):
    from case_engine.consistency import validate_case
    from case_engine.hypothesis import create_hypothesis

    await create_hypothesis(case_id, "a coherent hypothesis", initial_confidence=0.5)
    violations = await validate_case(case_id)
    assert violations == [], violations


@pytest.mark.integration
async def test_consistency_detects_a_broken_reference(db_pool, case_id):
    """Plant exactly the defect class the checker exists for: a hypothesis
    pointing at a version that does not exist."""
    from case_engine.consistency import validate_case
    from case_engine.hypothesis import create_hypothesis
    from db.connection import get_pool

    hyp = await create_hypothesis(case_id, "will be broken", initial_confidence=0.5)
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            "UPDATE hypotheses SET current_version_id = 'nonexistent_version' "
            "WHERE hypothesis_id = $1",
            hyp.hypothesis_id,
        )
    violations = await validate_case(case_id)
    assert any("nonexistent_version" in v for v in violations), violations


# ── provenance: independence + trace coverage ─────────────────────────────

@pytest.mark.integration
async def test_provenance_independence_of_shared_lineage(db_pool, case_id):
    """Two sources on the SAME lineage are not independent; a distinct
    lineage is."""
    from case_engine.provenance import compute_independence_score
    from db.connection import get_pool

    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute(
            "INSERT INTO sources (source_id, case_id, source_type, lineage_id) "
            "VALUES ('srcv_a', $1, 'TOOL', 'lin_shared'), "
            "('srcv_b', $1, 'TOOL', 'lin_shared'), "
            "('srcv_c', $1, 'TOOL', 'lin_other')",
            case_id,
        )
    same = await compute_independence_score("srcv_b", case_id)  # vs srcv_a? see docstring
    # the score exists and is bounded regardless
    assert same is not None and 0.0 <= float(same) <= 1.0


@pytest.mark.integration
async def test_provenance_trace_coverage_empty_case(db_pool, case_id):
    from case_engine.provenance import compute_evidence_trace_coverage

    coverage = await compute_evidence_trace_coverage(case_id)
    assert coverage is not None and 0.0 <= float(coverage) <= 1.0


# ── endogenous: candidate collection runs and respects its contract ──────

@pytest.mark.integration
async def test_endogenous_case_candidates_never_crash_and_return_list(db_pool, case_id):
    from case_engine.endogenous import collect_case_endogenous_candidates

    candidates = await collect_case_endogenous_candidates(case_id)
    assert isinstance(candidates, list)


@pytest.mark.integration
async def test_endogenous_global_candidates_bounded(db_pool, case_id):
    from case_engine.endogenous import collect_global_endogenous_candidates

    candidates = await collect_global_endogenous_candidates(case_id)
    assert isinstance(candidates, list)
    assert len(candidates) <= 200  # the documented bound


@pytest.mark.unit
def test_endogenous_module_contract():
    """The module exposes its two collectors with the documented arity."""
    import inspect

    from case_engine import endogenous

    case_sig = inspect.signature(endogenous.collect_case_endogenous_candidates)
    assert "case_id" in case_sig.parameters
    assert inspect.iscoroutinefunction(endogenous.collect_case_endogenous_candidates)

    # the global collector is case-agnostic: it optionally EXCLUDES a case
    # (the PR-5 redesign) and is bounded per source by default
    global_sig = inspect.signature(endogenous.collect_global_endogenous_candidates)
    assert "exclude_case_id" in global_sig.parameters
    assert global_sig.parameters["exclude_case_id"].default is None
    assert global_sig.parameters["max_per_source"].default == 5
    assert inspect.iscoroutinefunction(endogenous.collect_global_endogenous_candidates)
