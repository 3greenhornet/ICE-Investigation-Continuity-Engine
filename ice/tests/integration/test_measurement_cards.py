"""PR-1 measurement cards as a test: every Unknown now has a number.

Runs benchmark.unknown_cards.run_all() against the session database and
asserts every card passes. The standalone runner
(python -m benchmark.unknown_cards) writes the report files; this test
keeps the cards green in CI.
"""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.integration


async def test_all_measurement_cards_pass(db_pool):
    from benchmark.unknown_cards import run_all

    report = await run_all()
    failed = {
        name: r.get("detail")
        for name, r in report["cards"].items()
        if not r.get("pass")
    }
    assert not failed, f"measurement cards failed: {failed}"
    assert report["summary"]["total"] >= 11
    assert report["summary"]["passed"] == report["summary"]["total"]


async def test_cards_cover_the_nine_audit_unknowns(db_pool):
    """The audit's nine Unknown mechanisms each have a card."""
    from benchmark.unknown_cards import run_all

    report = await run_all()
    names = " ".join(report["cards"].keys())
    for unknown in (
        "falsification", "predictions", "information_gaps", "decision",
        "goal_maturity", "research_prose", "causal_links",
        "goal_decomposition", "goals_formation",
    ):
        assert unknown in names, f"no card for the audit Unknown '{unknown}'"
    # and the two layer-3 ablations
    assert "ablation:falsification_margin" in names
    assert "ablation:gap_blocking" in names
