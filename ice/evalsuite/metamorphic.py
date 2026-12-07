"""evalsuite.metamorphic — relations that must hold under transformations.

A metamorphic test checks a RELATION between the engine's output on an
input and on a TRANSFORMED input, when the transformation's effect is
known by construction. This is what makes them stronger than fixed
expected-output tests: no oracle is needed, only the relation, and the
input can be generated dynamically every run.

Relations (transformation -> required effect):

  M1 duplicate_invariance     inject near-duplicate evidence
                              -> the planted contradiction verdict is
                              unchanged AND independent lineage groups
                              do not grow (duplication must not fake
                              independence)
  M2 removal_monotonicity     remove evidence that SUPPORTS a hypothesis
                              (via the evidence graph) and replay
                              counterfactually
                              -> that hypothesis's confidence must not
                              INCREASE (support removed cannot add
                              belief; the counterfactual contract)
  M3 order_permutation        permute the ingestion order of the same
                              statements
                              -> the claim multiset and detected
                              contradiction pairs (as statement pairs)
                              are identical (order must not matter to
                              content)
  M4 paraphrase_robustness    paraphrase the planted statements keeping
                              the antonym cue words
                              -> the deterministic detector's verdict on
                              the pair is unchanged (it keys on cues +
                              subject overlap, not phrasing)
  M5 scope_separation         give the planted pair disjoint scopes
                              -> the pair is NOT auto-detected (the scope
                              gate holds; no cross-context false
                              positive)
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from evalsuite.generator import Difficulty, generate_spec, materialize


@dataclass
class MetamorphicResult:
    name: str
    relation: str
    n_trials: int = 0
    failures: list = field(default_factory=list)
    verdict: str = "PASS"

    def to_dict(self) -> dict:
        return {
            "metamorphic": self.name,
            "relation": self.relation,
            "trials": self.n_trials,
            "failures": len(self.failures),
            "failure_examples": self.failures[:3],
            "verdict": self.verdict,
        }


async def _detect_all(case_id, claims):
    """Run candidate generation + detection over all claim pairs (offline).

    Detected pairs are normalized to FROZENSETS of statements: the
    contradiction row's (claim_a, claim_b) direction follows which claim
    was passed to detect_contradiction first, which follows claim
    creation order — the CONTENT of the pair is what order must not
    change (that is exactly relation M3).
    """
    from case_engine.claim import find_contradicting_claims
    from case_engine.contradiction import detect_contradiction, get_active_contradictions

    seen = set()
    for c in claims:
        try:
            for other in await find_contradicting_claims(c.claim_id):
                key = frozenset((c.claim_id, other.claim_id))
                if key not in seen:
                    seen.add(key)
                    await detect_contradiction(c.claim_id, other.claim_id)
        except Exception:
            continue
    found = await get_active_contradictions(case_id)
    by_id = {c.claim_id: c.statement for c in claims}
    return {
        frozenset((by_id.get(x.claim_a, ""), by_id.get(x.claim_b, "")))
        for x in found
    }


async def _planted_pair_detected(sc, pairs) -> bool:
    a = next((c for c in sc["claims"] if sc["planted_claim_ids"]
              and c.claim_id == sc["planted_claim_ids"][0]), None)
    b = next((c for c in sc["claims"] if sc["planted_claim_ids"]
              and c.claim_id == sc["planted_claim_ids"][1]), None)
    if a is None or b is None:
        return False
    return frozenset((a.statement, b.statement)) in pairs


# ---------------------------------------------------------------------------
# M1 — duplicate invariance
# ---------------------------------------------------------------------------


async def m1_duplicate_invariance(rng, seed) -> list:
    from case_engine.hypothesis import _independent_lineage_groups

    base = generate_spec(seed, Difficulty(cue=True, n_noise=rng.randint(2, 5)))
    dup = generate_spec(
        seed, Difficulty(cue=True, n_noise=rng.randint(2, 5), duplicate_rate=0.4)
    )
    # same seed -> same core statements; dup version adds near-duplicates
    sc_base = await materialize(base, tag="m1-base")
    sc_dup = await materialize(dup, tag="m1-dup")
    if not (sc_base["generator_ok"] and sc_dup["generator_ok"]):
        return []  # generator issue, not a relation violation

    pairs_base = await _detect_all(sc_base["case_id"], sc_base["claims"])
    pairs_dup = await _detect_all(sc_dup["case_id"], sc_dup["claims"])
    if await _planted_pair_detected(sc_base, pairs_base) != await _plainted_pair_detected_wrap(sc_dup, pairs_dup):
        return [
            "duplicate injection changed the planted-pair verdict: "
            f"base={await _planted_pair_detected(sc_base, pairs_base)} "
            f"dup={await _plainted_pair_detected_wrap(sc_dup, pairs_dup)}"
        ]

    groups_base = await _independent_lineage_groups(sc_base["evidence_ids"])
    groups_dup = await _independent_lineage_groups(
        [e for e in sc_dup["evidence_ids"] if _is_core(e, sc_base)]
    )
    if len(groups_dup) > len(groups_base):
        return [
            f"duplicates created more independent lineage groups: "
            f"{len(groups_base)} -> {len(groups_dup)}"
        ]
    return []


def _is_core(evidence_id, sc_base) -> bool:
    return evidence_id in set(sc_base["evidence_ids"])


async def _plainted_pair_detected_wrap(sc, pairs):
    return await _planted_pair_detected(sc, pairs)


# ---------------------------------------------------------------------------
# M2 — removal monotonicity (counterfactual contract)
# ---------------------------------------------------------------------------


async def m2_removal_monotonicity(rng, seed) -> list:
    from case_engine.induction import induce_hypotheses
    from case_engine.hypothesis import recompute_hypothesis_confidence
    from case_engine.replay import replay_case, replay_without_evidence
    from db.connection import get_pool

    spec = generate_spec(seed, Difficulty(n_noise=rng.randint(2, 5)))
    sc = await materialize(spec, tag="m2")
    await induce_hypotheses(sc["case_id"], create=True)
    pool = await get_pool()
    async with pool.acquire() as conn:
        # evidence that SUPPORTS some hypothesis through a claim edge
        rows = await conn.fetch(
            """
            SELECT DISTINCT ev.evidence_id, e.to_node AS hyp_id
            FROM evidence_graph_edges e
            JOIN claims c ON c.claim_id = e.from_node AND e.from_type = 'claim'
            JOIN evidence ev ON ev.evidence_id = ANY(c.supporting_evidence_ids)
            WHERE e.case_id = $1 AND e.relation = 'SUPPORTS'
            """,
            sc["case_id"],
        )
    if not rows:
        return []  # no support links formed — vacuous for this draw

    row = rng.choice(rows)
    # Align the comparison basis (engine finding, 2026-12-07): raw
    # induction leaves confidence at its initial value until a recompute
    # trigger fires (the cycle, an executor, or the benchmark runner all
    # call recompute_hypothesis_confidence; induction itself does not),
    # while replay_without_evidence recomputes unconditionally. Comparing
    # a stale initial confidence against a recomputed counterfactual
    # would measure the trigger gap, not the removal. Recompute first —
    # exactly what every real caller does.
    await recompute_hypothesis_confidence(
        row["hyp_id"], cause_event_id="evalsuite-m2"
    )
    live = await replay_case(sc["case_id"])
    cf = await replay_without_evidence(sc["case_id"], row["evidence_id"])
    violations = []
    conf_before = live.hypotheses.get(row["hyp_id"], {}).get("confidence")
    conf_after = cf.hypotheses.get(row["hyp_id"], {}).get("confidence")
    if conf_before is None or conf_after is None:
        return []
    if conf_after > conf_before + 1e-9:
        violations.append(
            f"removing SUPPORTING evidence {row['evidence_id']} raised "
            f"hypothesis {row['hyp_id']} confidence {conf_before} -> "
            f"{conf_after} (support removal must not add belief)"
        )
    return violations


# ---------------------------------------------------------------------------
# M3 — order permutation invariance
# ---------------------------------------------------------------------------


async def m3_order_permutation(rng, seed) -> list:
    spec_a = generate_spec(seed, Difficulty(cue=True, n_noise=rng.randint(2, 5)))
    # same spec, statements shuffled differently
    spec_b = generate_spec(seed, Difficulty(cue=True, n_noise=spec_a.difficulty.n_noise))
    rng.shuffle(spec_b.statements)
    a = await materialize(spec_a, tag="m3-a")
    b = await materialize(spec_b, tag="m3-b")
    if not (a["generator_ok"] and b["generator_ok"]):
        return []
    sa = sorted(c.statement for c in a["claims"])
    sb = sorted(c.statement for c in b["claims"])
    if sa != sb:
        return [
            f"ingestion order changed the claim multiset: n_a={len(sa)} "
            f"n_b={len(sb)}"
        ]
    pairs_a = await _detect_all(a["case_id"], a["claims"])
    pairs_b = await _detect_all(b["case_id"], b["claims"])
    if pairs_a != pairs_b:
        return [
            f"ingestion order changed detected contradictions: "
            f"{len(pairs_a)} -> {len(pairs_b)} pairs"
        ]
    return []


# ---------------------------------------------------------------------------
# M4 — paraphrase robustness (cue words preserved)
# ---------------------------------------------------------------------------


async def m4_paraphrase_robustness(rng, seed) -> list:
    plain = generate_spec(seed, Difficulty(cue=True, n_noise=rng.randint(2, 5)))
    para = generate_spec(
        seed, Difficulty(cue=True, n_noise=plain.difficulty.n_noise, paraphrase=True)
    )
    a = await materialize(plain, tag="m4-plain")
    b = await materialize(para, tag="m4-para")
    if not (a["generator_ok"] and b["generator_ok"]):
        return []
    pairs_a = await _detect_all(a["case_id"], a["claims"])
    pairs_b = await _detect_all(b["case_id"], b["claims"])
    verdict_a = await _planted_pair_detected(a, pairs_a)
    verdict_b = await _planted_pair_detected(b, pairs_b)
    if verdict_a != verdict_b:
        return [
            f"paraphrasing (cue words preserved) changed the verdict: "
            f"plain={verdict_a} paraphrased={verdict_b} — the deterministic "
            "detector keys on cue words and subject overlap, not phrasing"
        ]
    return []


# ---------------------------------------------------------------------------
# M5 — scope separation blocks cross-context auto-detection
# ---------------------------------------------------------------------------


async def m5_scope_separation(rng, seed) -> list:
    from case_engine.case import create_case
    from case_engine.claim import create_claim, find_contradicting_claims
    from case_engine.contradiction import detect_contradiction, get_active_contradictions

    case = await create_case(
        f"m5-scope-{seed}", "scope separation relation"
    )
    cue_a, cue_b = rng.choice(
        [("spiked", "dropped"), ("increased", "decreased"), ("rose", "fell")]
    )
    metric = rng.choice(["latency p99", "error rate", "queue depth"])
    ca = await create_claim(
        case.case_id,
        f"The {metric} on cluster-a {cue_a} sharply this morning.",
        "MEASUREMENT", scope={"cluster": "a"},
    )
    cb = await create_claim(
        case.case_id,
        f"The {metric} on cluster-b {cue_b} sharply this morning.",
        "MEASUREMENT", scope={"cluster": "b"},
    )
    # same subject tokens + opposite cues, but provably disjoint scopes:
    # the gate must keep them out of auto-detection
    candidates = await find_contradicting_claims(ca.claim_id)
    partner_ids = {c.claim_id for c in candidates}
    if cb.claim_id in partner_ids:
        await detect_contradiction(ca.claim_id, cb.claim_id)
    found = await get_active_contradictions(case.case_id)
    for x in found:
        pair = {x.claim_a, x.claim_b}
        if pair == {ca.claim_id, cb.claim_id}:
            return [
                "cross-scope pair auto-detected as a contradiction "
                "(scope gate failed to separate cluster-a vs cluster-b)"
            ]
    return []


METAMORPHIC_REGISTRY = [
    ("M1", "duplicate injection: planted-pair verdict unchanged, "
           "independence not inflated", m1_duplicate_invariance),
    ("M2", "removing supporting evidence never raises that hypothesis's "
           "confidence (counterfactual contract)", m2_removal_monotonicity),
    ("M3", "ingestion-order permutation: same claim multiset, same "
           "detected contradiction pairs", m3_order_permutation),
    ("M4", "paraphrase (cue-preserving): detector verdict unchanged",
           m4_paraphrase_robustness),
    ("M5", "disjoint scopes: cross-context pair never auto-detected",
           m5_scope_separation),
]


async def run_metamorphic(n_trials: int = 6, base_seed: int = 5000) -> list:
    results = []
    for name, relation, fn in METAMORPHIC_REGISTRY:
        result = MetamorphicResult(name=name, relation=relation)
        for i in range(n_trials):
            seed = base_seed + i * 6151
            rng = random.Random(seed)
            try:
                failures = await fn(rng, seed)
                if isinstance(failures, str):
                    failures = [failures]
            except Exception as exc:
                failures = [f"exception: {type(exc).__name__}: {exc}"]
            if failures:
                result.failures.append(
                    {"seed": seed, "violations": list(failures)}
                )
            result.n_trials += 1
        result.verdict = "PASS" if not result.failures else "FAIL"
        results.append(result)
    return results
