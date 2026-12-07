"""Unit tests for check_temporal_compatibility.

No database, no LLM. Fast. Verifies the pre-LLM screening logic that
prevents false-positive contradictions when claims apply to different
time windows.

This file is the doc §5.3 complete example 1's ``TestTemporalCompatibility``
class, split from the scope class into its own file to match the §5.1
11-file unit tree (every test from the doc example is kept).

Engine surface under test (case_engine/contradiction.py):
    check_temporal_compatibility(claim_a, claim_b) -> (bool, reason | None)
    Rules: either claim fully unbounded -> compatible; missing bounds are
    -inf/+inf; disjoint ranges -> incompatible ("Non-overlapping ...").
"""
from datetime import datetime, timezone

import pytest

from case_engine.schemas import Claim
from case_engine.contradiction import check_temporal_compatibility


def _claim(
    statement: str,
    scope: dict = None,
    valid_from: datetime = None,
    valid_until: datetime = None,
) -> Claim:
    """Helper: build a Claim object for testing."""
    now = datetime.now(timezone.utc)
    return Claim(
        claim_id="c_test",
        case_id="case_test",
        statement=statement,
        claim_type="MEASUREMENT",
        scope=scope,
        valid_from=valid_from,
        valid_until=valid_until,
        confidence=0.8,
        created_at=now,
        updated_at=now,
    )


class TestTemporalCompatibility:
    """Tests for check_temporal_compatibility."""

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_both_unbounded_compatible(self):
        a = _claim("latency rose")
        b = _claim("latency fell")
        compatible, reason = await check_temporal_compatibility(a, b)
        assert compatible is True
        assert reason is None

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_one_unbounded_compatible(self):
        a = _claim("latency rose")
        b = _claim(
            "latency fell", valid_from=datetime(2026, 9, 14, tzinfo=timezone.utc)
        )
        compatible, reason = await check_temporal_compatibility(a, b)
        assert compatible is True

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_overlapping_ranges_compatible(self):
        a = _claim(
            "latency rose",
            valid_from=datetime(2026, 9, 10, tzinfo=timezone.utc),
            valid_until=datetime(2026, 9, 15, tzinfo=timezone.utc),
        )
        b = _claim(
            "latency fell",
            valid_from=datetime(2026, 9, 13, tzinfo=timezone.utc),
            valid_until=datetime(2026, 9, 20, tzinfo=timezone.utc),
        )
        compatible, reason = await check_temporal_compatibility(a, b)
        assert compatible is True

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_touching_boundary_compatible(self):
        a = _claim(
            "latency rose",
            valid_from=datetime(2026, 9, 10, tzinfo=timezone.utc),
            valid_until=datetime(2026, 9, 13, tzinfo=timezone.utc),
        )
        b = _claim(
            "latency fell",
            valid_from=datetime(2026, 9, 13, tzinfo=timezone.utc),
            valid_until=datetime(2026, 9, 20, tzinfo=timezone.utc),
        )
        compatible, reason = await check_temporal_compatibility(a, b)
        assert compatible is True

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_disjoint_ranges_incompatible(self):
        a = _claim(
            "latency rose",
            valid_from=datetime(2026, 9, 10, tzinfo=timezone.utc),
            valid_until=datetime(2026, 9, 13, tzinfo=timezone.utc),
        )
        b = _claim(
            "latency fell",
            valid_from=datetime(2026, 9, 15, tzinfo=timezone.utc),
            valid_until=datetime(2026, 9, 20, tzinfo=timezone.utc),
        )
        compatible, reason = await check_temporal_compatibility(a, b)
        assert compatible is False
        assert "Non-overlapping" in reason

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_only_start_bound_before_other_start_compatible(self):
        # a = [9/10, +inf), b = [9/20, +inf) — overlap
        a = _claim(
            "latency rose", valid_from=datetime(2026, 9, 10, tzinfo=timezone.utc)
        )
        b = _claim(
            "latency fell", valid_from=datetime(2026, 9, 20, tzinfo=timezone.utc)
        )
        compatible, reason = await check_temporal_compatibility(a, b)
        assert compatible is True

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_only_end_bound_before_other_end_compatible(self):
        # a = (-inf, 9/10], b = (-inf, 9/20] — overlap
        a = _claim(
            "latency rose", valid_until=datetime(2026, 9, 10, tzinfo=timezone.utc)
        )
        b = _claim(
            "latency fell", valid_until=datetime(2026, 9, 20, tzinfo=timezone.utc)
        )
        compatible, reason = await check_temporal_compatibility(a, b)
        assert compatible is True

    # --- beyond the doc outline: mirrored disjoint + reason shape -----

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_disjoint_reversed_order_incompatible(self):
        # b entirely before a — the mirrored branch of the disjoint check
        a = _claim(
            "latency rose",
            valid_from=datetime(2026, 9, 15, tzinfo=timezone.utc),
            valid_until=datetime(2026, 9, 20, tzinfo=timezone.utc),
        )
        b = _claim(
            "latency fell",
            valid_from=datetime(2026, 9, 10, tzinfo=timezone.utc),
            valid_until=datetime(2026, 9, 13, tzinfo=timezone.utc),
        )
        compatible, reason = await check_temporal_compatibility(a, b)
        assert compatible is False
        assert "Non-overlapping" in reason
        assert "2026-09-10" in reason

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_both_bounds_on_one_side_only_compatible(self):
        # a bounded, b has both bounds later but overlapping by one day
        a = _claim(
            "latency rose",
            valid_from=datetime(2026, 9, 10, tzinfo=timezone.utc),
            valid_until=datetime(2026, 9, 12, tzinfo=timezone.utc),
        )
        b = _claim(
            "latency fell",
            valid_from=datetime(2026, 9, 12, tzinfo=timezone.utc),
            valid_until=datetime(2026, 9, 13, tzinfo=timezone.utc),
        )
        compatible, _reason = await check_temporal_compatibility(a, b)
        assert compatible is True

class TestUnresolvedRelativeTime:
    """Part 4 polish (2026-12-07): the report card's open false-positive
    class 2 — an unbounded prose claim anchored to an unresolved relative
    time ('hit rate stayed near 95% after the rollback') versus a point
    measurement ('14:30 hit rate 88%'). The gate must ABSTAIN (return
    compatible=False with an 'Unresolved relative time' reason) instead of
    letting auto-detection flag the pair: it can prove neither overlap nor
    disjointness because the referenced event's time is unknown."""

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_prose_relative_time_vs_point_measurement_abstains(self):
        prose = _claim("the cache hit rate stayed near 95% after the rollback")
        row = _claim(
            "hit rate 88%",
            valid_from=datetime(2026, 12, 4, 14, 30, tzinfo=timezone.utc),
            valid_until=datetime(2026, 12, 4, 14, 30, tzinfo=timezone.utc),
        )
        compatible, reason = await check_temporal_compatibility(prose, row)
        assert compatible is False
        assert reason is not None and "Unresolved relative time" in reason

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_symmetry_order_does_not_matter(self):
        prose = _claim("error rate has been low since the restart")
        row = _claim(
            "error rate 12%",
            valid_from=datetime(2026, 12, 4, 9, 0, tzinfo=timezone.utc),
            valid_until=datetime(2026, 12, 4, 9, 0, tzinfo=timezone.utc),
        )
        c1, r1 = await check_temporal_compatibility(row, prose)
        c2, r2 = await check_temporal_compatibility(prose, row)
        assert c1 is False and c2 is False
        assert "Unresolved relative time" in r1
        assert "Unresolved relative time" in r2

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_prose_without_cue_still_compatible(self):
        # A generic unbounded claim with NO relative-time cue keeps the old
        # behaviour: compatible (this is the null test for the new rule).
        prose = _claim("the cache hit rate is healthy")
        row = _claim(
            "hit rate 88%",
            valid_from=datetime(2026, 12, 4, 14, 30, tzinfo=timezone.utc),
            valid_until=datetime(2026, 12, 4, 14, 30, tzinfo=timezone.utc),
        )
        compatible, reason = await check_temporal_compatibility(prose, row)
        assert compatible is True
        assert reason is None

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_relative_cue_vs_range_not_point_still_compatible(self):
        # The rule fires ONLY against point measurements (valid_from ==
        # valid_until). A ranged claim keeps the old overlap semantics.
        prose = _claim("hit rate stayed near 95% after the rollback")
        ranged = _claim(
            "hit rate 88%",
            valid_from=datetime(2026, 12, 4, 14, 0, tzinfo=timezone.utc),
            valid_until=datetime(2026, 12, 4, 15, 0, tzinfo=timezone.utc),
        )
        compatible, _reason = await check_temporal_compatibility(prose, ranged)
        assert compatible is True

    @pytest.mark.unit
    @pytest.mark.asyncio
    async def test_bounded_claim_with_cue_keeps_disjoint_semantics(self):
        # A claim that HAS resolved bounds but happens to contain a cue
        # word follows the normal disjoint logic, not the abstention.
        a = _claim(
            "latency rose after the deploy",
            valid_from=datetime(2026, 9, 10, tzinfo=timezone.utc),
            valid_until=datetime(2026, 9, 12, tzinfo=timezone.utc),
        )
        b = _claim(
            "latency fell",
            valid_from=datetime(2026, 9, 13, tzinfo=timezone.utc),
            valid_until=datetime(2026, 9, 20, tzinfo=timezone.utc),
        )
        compatible, reason = await check_temporal_compatibility(a, b)
        assert compatible is False
        assert "Non-overlapping" in reason
