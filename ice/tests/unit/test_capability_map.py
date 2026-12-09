"""Capability-completeness map tests (CI-PG pass 2, 2026-12-09).

The map is a DERIVED VIEW: every dimension must cite where it came from,
and the audit must feed the ONE noticing store instead of producing an
unread report. Fake mechanisms/ledger rows exercise the logic; the real
tree (55 declarations) is used for the invariant test.
"""
import pytest


def test_real_tree_every_dimension_cited():
    from case_engine.capability_map import DIMENSIONS, build_capability_map

    cap = build_capability_map()
    mechs = cap["mechanisms"]
    assert len(mechs) >= 50, "the real map declares 50+ mechanisms"
    for e in mechs:
        dims = e["dimensions"]
        for d in ("intended",) + DIMENSIONS + ("missing",):
            assert isinstance(dims[d], bool), (e["mechanism"], d)
        # every entry carries its citations — no bare claims
        cites = e["citations"]
        assert cites["declaration"].startswith("mechanism_map.MECHANISMS")
        assert cites["implementation"]
        assert isinstance(cites["outcome_rows"], int)
        assert 0.0 <= e["completeness"] <= 1.0
    # summary counts are consistent with the rows
    s = cap["summary"]
    assert s["mechanisms"] == len(mechs)
    assert s["implemented"] == sum(
        1 for e in mechs if e["dimensions"]["implemented"])
    assert s["missing"] == sum(1 for e in mechs if e["dimensions"]["missing"])


def test_missing_module_is_named_not_guessed():
    from case_engine.capability_map import build_capability_map
    from case_engine.mechanism_map import Mech

    cap = build_capability_map(mechanisms=[
        Mech("ghost_capability", "spine", produces=["claim"],
             consumes=["evidence"], module="case_engine/does_not_exist.py"),
    ])
    e = cap["mechanisms"][0]
    assert e["dimensions"]["missing"] is True
    assert e["dimensions"]["implemented"] is False
    assert "NOT FOUND" in e["citations"]["implementation"]


def test_orphan_producer_is_disconnected_with_reason():
    from case_engine.capability_map import build_capability_map
    from case_engine.mechanism_map import Mech

    # producer of a type NOTHING consumes -> orphan
    cap = build_capability_map(mechanisms=[
        Mech("lonely_producer", "spine", produces=["orphan_type"],
             consumes=["evidence"], module="case_engine/cycle.py"),
        Mech("normal", "spine", produces=["evidence"], consumes=[],
             module="case_engine/claim.py"),
    ])
    by_name = {e["mechanism"]: e for e in cap["mechanisms"]}
    assert by_name["lonely_producer"]["dimensions"]["connected"] is False
    assert "no consumer" in by_name["lonely_producer"]["citations"][
        "disconnected_because"]
    assert by_name["normal"]["dimensions"]["connected"] is True


def test_ledger_rows_drive_observed_and_verified():
    from case_engine.capability_map import build_capability_map
    from case_engine.mechanism_map import Mech

    mechs = [Mech("hard_worker", "spine", produces=["claim"],
                  consumes=["evidence"], module="case_engine/cycle.py")]
    # 3 helped of 3 -> shrunk rate (3+1)/(3+2)=0.8 -> verified
    rows = [{"mechanism": "hard_worker", "outcome": "helped"} for _ in range(3)]
    cap = build_capability_map(mechanisms=mechs, ledger_rows=rows)
    e = cap["mechanisms"][0]
    assert e["dimensions"]["runtime_observed"] is True
    assert e["dimensions"]["verified"] is True
    assert e["citations"]["outcome_rows"] == 3
    assert e["citations"]["helped_rate"] == 0.8

    # 0 rows -> not observed, not verified, rate None (unknown, not 0)
    cap0 = build_capability_map(mechanisms=mechs, ledger_rows=[])
    e0 = cap0["mechanisms"][0]
    assert e0["dimensions"]["runtime_observed"] is False
    assert e0["dimensions"]["verified"] is False
    assert e0["citations"]["helped_rate"] is None

    # 1 row only -> observed but NOT verified (needs >=2: no 1/1 crowning)
    cap1 = build_capability_map(
        mechanisms=mechs, ledger_rows=[{"mechanism": "hard_worker",
                                        "outcome": "helped"}])
    assert cap1["mechanisms"][0]["dimensions"]["runtime_observed"] is True
    assert cap1["mechanisms"][0]["dimensions"]["verified"] is False


def test_tested_dimension_uses_real_test_files():
    from case_engine.capability_map import build_capability_map
    from case_engine.mechanism_map import Mech

    cap = build_capability_map(mechanisms=[
        Mech("investigation_cycle", "spine", produces=["gap"],
             consumes=["evidence"], module="case_engine/cycle.py"),
    ])
    e = cap["mechanisms"][0]
    assert e["dimensions"]["tested"] is True
    assert any("cycle" in t for t in e["citations"]["tests"])


async def test_capability_audit_feeds_the_noticing_store(case_id):
    from case_engine.capability_map import build_capability_map, run_capability_audit
    from case_engine.mechanism_map import Mech
    from case_engine.opportunity import open_opportunities

    # a fake world with exactly one disconnected, untested, unobserved
    # capability — the audit must say so through the ONE store
    built = build_capability_map(mechanisms=[
        Mech("bench_engine", "spine", produces=["orphan_signal"],
             consumes=["evidence"], module="case_engine/does_not_exist.py"),
    ], ledger_rows=[])
    rep = await run_capability_audit(case_id, built=built)
    assert rep["gap_candidates"] >= 1
    assert rep["admitted"] >= 1
    rows = await open_opportunities(case_id)
    mine = [r for r in rows if r.get("origin") == "capability_map"]
    assert mine, "the audit's findings must land in epistemic_opportunities"
    assert "bench_engine" in mine[0]["observation"]
    assert mine[0]["discriminating_test"]


async def test_capability_audit_is_capped(case_id):
    """55 mechanisms with many gaps must not flood the store — the cap is
    part of the anti-spam ladder."""
    from case_engine.capability_map import run_capability_audit
    from case_engine.mechanism_map import Mech

    mechs = [Mech(f"fake_{i}", "spine", produces=[f"nothing_{i}"],
                  consumes=[], module="case_engine/missing_{i}.py")
             for i in range(20)]
    from case_engine.capability_map import build_capability_map
    built = build_capability_map(mechanisms=mechs, ledger_rows=[])
    rep = await run_capability_audit(case_id, built=built, max_candidates=3)
    assert rep["gap_candidates"] == 20
    assert rep["admitted"] <= 3
