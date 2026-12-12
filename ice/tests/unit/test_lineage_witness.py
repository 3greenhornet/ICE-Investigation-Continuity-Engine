"""lineage_capped_score: a lineage is one witness, counted once (2026-12-12).

Found while building the investigation-continuity skill: restating one
observation as a second claim raised confidence 0.76 -> 0.92 with no new
fact, because the lineage cap was applied per claim.
"""
import math
import random

import pytest

from case_engine.hypothesis import lineage_capped_score

pytestmark = pytest.mark.unit


def _old_per_claim(paths, lineage_of):
    """The pre-2026-12-12 formula: cap per claim, sum across claims."""
    total = 0.0
    for mult, items in paths:
        groups = {}
        for ev, w in items:
            groups.setdefault(lineage_of.get(ev, ev), 0.0)
            groups[lineage_of.get(ev, ev)] += w
        total += sum(mult * min(1.0, g) for g in groups.values())
    return total


def test_restated_claim_adds_nothing():
    lin = {"e1": "A", "e2": "B"}
    one = lineage_capped_score([(0.9, [("e1", 0.65), ("e2", 0.65)])], lin)
    two = lineage_capped_score([(0.9, [("e1", 0.65), ("e2", 0.65)]),
                                (0.8, [("e1", 0.65), ("e2", 0.65)])], lin)
    assert two == pytest.approx(one)


def test_new_evidence_in_a_second_claim_still_counts():
    lin = {"e1": "A", "e2": "B", "e3": "C"}
    one = lineage_capped_score([(0.9, [("e1", 0.65), ("e2", 0.65)])], lin)
    two = lineage_capped_score([(0.9, [("e1", 0.65), ("e2", 0.65)]),
                                (0.8, [("e3", 0.65)])], lin)
    assert two == pytest.approx(one + 0.8 * 0.65)


def test_same_lineage_is_capped_across_paths():
    lin = {"e1": "A", "e2": "A"}
    s = lineage_capped_score([(1.0, [("e1", 0.9)]), (1.0, [("e2", 0.9)])], lin)
    assert s == pytest.approx(0.9)          # one witness, strongest path
    s = lineage_capped_score([(1.0, [("e1", 0.9), ("e2", 0.9)])], lin)
    assert s == pytest.approx(1.0)          # within one path: capped at 1


def test_single_claim_strength_is_not_inflated():
    # claim confidence scales the capped witness; it cannot be outgrown
    lin = {"e1": "A", "e2": "A"}
    assert lineage_capped_score([(0.5, [("e1", 0.9), ("e2", 0.9)])], lin) == pytest.approx(0.5)


def test_identical_to_old_formula_when_no_lineage_repeats_across_paths():
    rng = random.Random(12)
    for _ in range(500):
        paths, lin, n = [], {}, 0
        for _p in range(rng.randint(1, 4)):
            items = []
            for _i in range(rng.randint(0, 4)):
                n += 1
                ev = f"e{n}"
                lin[ev] = f"L{n}-{rng.randint(0, 1)}{_p}"   # lineages never shared across paths
                items.append((ev, rng.random()))
            paths.append((rng.random(), items))
        assert lineage_capped_score(paths, lin) == pytest.approx(_old_per_claim(paths, lin))


def test_never_exceeds_old_formula_and_monotone_in_removal():
    rng = random.Random(5)
    for _ in range(300):
        lin = {f"e{i}": f"L{rng.randint(0, 3)}" for i in range(8)}
        paths = [(rng.random(), [(f"e{rng.randint(0, 7)}", rng.random()) for _ in range(rng.randint(1, 4))])
                 for _ in range(rng.randint(1, 4))]
        new = lineage_capped_score(paths, lin)
        assert new <= _old_per_claim(paths, lin) + 1e-9
        fewer = paths[:-1]
        assert lineage_capped_score(fewer, lin) <= new + 1e-9   # removing a path never raises support


def test_empty_and_unknown_lineage():
    assert lineage_capped_score([], {}) == 0.0
    assert lineage_capped_score([(1.0, [])], {}) == 0.0
    # evidence missing from the map is its own witness
    assert lineage_capped_score([(1.0, [("x", 0.4)]), (1.0, [("y", 0.4)])], {}) == pytest.approx(0.8)
    assert not math.isnan(lineage_capped_score([(0.0, [("x", 1.0)])], {}))
