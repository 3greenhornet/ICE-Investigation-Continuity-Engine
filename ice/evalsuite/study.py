"""evalsuite.study — the dynamic detection study.

The measurement the suite exists for: N dynamically generated scenarios
(never seen by the engine before, never tuned against), each with
planted ground truth, run through the REAL pipeline offline
(deterministic extraction, deterministic induction, candidate scan +
antonym-cue detection). Reported with Wilson intervals, dose-response
slopes, calibration error, and paired comparisons against three
statistical baselines drawn on the SAME scenarios:

  random    a pair is "detected" uniformly at random among candidate
            pairs (seeded) — the chance floor
  lexical   a pair is "detected" when Jaccard token overlap >= 0.5 — the
            cheap heuristic the engine was accused of being
  top-overlap  the single highest-overlap pair is "detected" — the
            strongest trivial baseline

Because every baseline sees the same claims per scenario, the comparison
is PAIRED: exact McNemar on discordant scenarios + a paired permutation
test on per-scenario detection scores.

Honest scope: this is the OFFLINE floor (no LLM). The LLM arms of the
same study are the identical functions with providers configured — see
run.py --llm note.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from evalsuite.generator import Difficulty, generate_spec, materialize
from evalsuite.metrics import (
    ece,
    linear_slope,
    mcnemar_exact,
    permutation_test_paired,
    wilson_ci,
)
from evalsuite.metamorphic import _detect_all, _planted_pair_detected


def _tokenize(text: str) -> set:
    import re
    return {
        t for t in re.findall(r"[a-z0-9]+", (text or "").lower())
        if len(t) > 2
    }


def _lexical_baseline_pairs(claims, rng) -> set:
    """Pairs whose Jaccard overlap >= 0.5 (the cheap heuristic)."""
    toks = {c.claim_id: _tokenize(c.statement) for c in claims}
    out = set()
    ids = sorted(c.claim_id for c in claims)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            union = toks[a] | toks[b]
            if union and len(toks[a] & toks[b]) / len(union) >= 0.5:
                out.add(frozenset((a, b)))
    return out


def _random_baseline_pairs(claims, rng, k: int = 1) -> set:
    """k random pairs among all claim pairs — the chance floor."""
    ids = sorted(c.claim_id for c in claims)
    out = set()
    for _ in range(k):
        if len(ids) >= 2:
            a, b = rng.sample(ids, 2)
            out.add(frozenset((a, b)))
    return out


def _top_overlap_baseline_pairs(claims) -> set:
    """The single highest-overlap pair (the strongest trivial baseline)."""
    best, best_score = None, -1.0
    ids = sorted(c.claim_id for c in claims)
    toks = {c.claim_id: _tokenize(c.statement) for c in claims}
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            union = toks[a] | toks[b]
            score = (len(toks[a] & toks[b]) / len(union)) if union else 0.0
            if score > best_score:
                best, best_score = frozenset((a, b)), score
    return {best} if best else set()


def _pair_hit(planted_ids, baseline_pairs) -> bool:
    if not planted_ids:
        return False
    return frozenset(planted_ids) in baseline_pairs


@dataclass
class ScenarioRecord:
    seed: int
    arm: str
    generator_ok: bool
    engine_detected: bool
    random_detected: bool
    lexical_detected: bool
    top_overlap_detected: bool
    n_claims: int
    n_candidates: int
    n_contradictions: int
    leading_confidence: float
    leading_matches_root_cause: bool
    root_cause_rank: int = 0
    notes: list = field(default_factory=list)


async def run_study(
    n_per_arm: int = 20,
    seed: int = 20000,
) -> dict:
    """Run the dynamic detection study. Returns the records + aggregates."""
    arms = {
        # cue=True: the antonym cue the deterministic detector keys on is
        # present — the mechanism's best offline case
        "cue": Difficulty(cue=True, n_noise=4),
        # cue=False: same subject, different values, no cue word — the
        # honest offline miss class (the LLM judge is the quality path)
        "nocue": Difficulty(cue=False, n_noise=4),
    }
    records = []
    for arm_name, difficulty in arms.items():
        for i in range(n_per_arm):
            s = seed + i * 104729 + (0 if arm_name == "cue" else 500000)
            rng = random.Random(s)
            spec = generate_spec(s, difficulty)
            sc = await materialize(spec, tag=f"study-{arm_name}")
            if not sc["generator_ok"]:
                records.append(
                    ScenarioRecord(
                        seed=s, arm=arm_name, generator_ok=False,
                        engine_detected=False, random_detected=False,
                        lexical_detected=False, top_overlap_detected=False,
                        n_claims=len(sc["claims"]), n_candidates=0,
                        n_contradictions=0, leading_confidence=0.0,
                        leading_matches_root_cause=False,
                        notes=["planted statements did not become claims"],
                    )
                )
                continue

            # engine: full offline pipeline
            from case_engine.induction import induce_hypotheses
            from case_engine.hypothesis import (
                get_current_version,
                list_hypotheses_for_case,
                recompute_hypothesis_confidence,
            )
            from benchmark.runner import statement_matches

            await induce_hypotheses(sc["case_id"], create=True)
            pairs = await _detect_all(sc["case_id"], sc["claims"])
            engine_detected = await _planted_pair_detected(sc, pairs)
            # the planted pair also lands in candidate/contradiction counts
            from case_engine.claim import find_contradicting_claims

            n_candidates = 0
            for c in sc["claims"]:
                try:
                    n_candidates += len(
                        await find_contradicting_claims(c.claim_id)
                    )
                except Exception:
                    pass

            # leading hypothesis after recompute (the benchmark's basis)
            hyps = await list_hypotheses_for_case(sc["case_id"])
            ranked = []
            for h in hyps:
                await recompute_hypothesis_confidence(
                    h.hypothesis_id, cause_event_id="evalsuite-study"
                )
                v = await get_current_version(h.hypothesis_id)
                ranked.append((v.confidence if v else 0.0, h.statement))
            ranked.sort(reverse=True)
            leading_conf = ranked[0][0] if ranked else 0.0
            root_cause = spec.root_cause
            match = bool(
                ranked and (
                    statement_matches(ranked[0][1], root_cause)
                    or statement_matches(root_cause, ranked[0][1])
                )
            )
            rank = 0
            for idx, (_, stmt) in enumerate(ranked):
                if statement_matches(stmt, root_cause) or statement_matches(
                    root_cause, stmt
                ):
                    rank = idx + 1
                    break

            # baselines on the SAME claims (paired)
            random_pairs = _random_baseline_pairs(sc["claims"], rng)
            lexical_pairs = _lexical_baseline_pairs(sc["claims"], rng)
            top_pairs = _top_overlap_baseline_pairs(sc["claims"])

            records.append(
                ScenarioRecord(
                    seed=s,
                    arm=arm_name,
                    generator_ok=True,
                    engine_detected=engine_detected,
                    random_detected=_pair_hit(
                        sc["planted_claim_ids"], random_pairs
                    ),
                    lexical_detected=_pair_hit(
                        sc["planted_claim_ids"], lexical_pairs
                    ),
                    top_overlap_detected=_pair_hit(
                        sc["planted_claim_ids"], top_pairs
                    ),
                    n_claims=len(sc["claims"]),
                    n_candidates=n_candidates,
                    n_contradictions=len(pairs),
                    leading_confidence=leading_conf,
                    leading_matches_root_cause=match,
                    root_cause_rank=rank,
                )
            )
    return _aggregate(records)


def _aggregate(records: list) -> dict:
    by_arm = {}
    for arm in sorted({r.arm for r in records}):
        rs = [r for r in records if r.arm == arm and r.generator_ok]
        n = len(rs)
        if n == 0:
            by_arm[arm] = {"n": 0}
            continue
        k_engine = sum(r.engine_detected for r in rs)
        k_random = sum(r.random_detected for r in rs)
        k_lexical = sum(r.lexical_detected for r in rs)
        k_top = sum(r.top_overlap_detected for r in rs)
        confs = [r.leading_confidence for r in rs]
        correct = [r.leading_matches_root_cause for r in rs]

        # discordant cells vs the strongest trivial baseline (top-overlap)
        b = sum(1 for r in rs if r.engine_detected and not r.top_overlap_detected)
        c = sum(1 for r in rs if not r.engine_detected and r.top_overlap_detected)
        perm = permutation_test_paired(
            [1.0 if r.engine_detected else 0.0 for r in rs],
            [1.0 if r.top_overlap_detected else 0.0 for r in rs],
            n_perm=5000,
        )
        by_arm[arm] = {
            "n": n,
            "engine_detection": {
                "k": k_engine, "rate": round(k_engine / n, 4),
                "ci95": [round(x, 4) for x in wilson_ci(k_engine, n)],
            },
            "random_baseline": {
                "k": k_random, "rate": round(k_random / n, 4),
                "ci95": [round(x, 4) for x in wilson_ci(k_random, n)],
            },
            "lexical_baseline": {
                "k": k_lexical, "rate": round(k_lexical / n, 4),
                "ci95": [round(x, 4) for x in wilson_ci(k_lexical, n)],
            },
            "top_overlap_baseline": {
                "k": k_top, "rate": round(k_top / n, 4),
                "ci95": [round(x, 4) for x in wilson_ci(k_top, n)],
            },
            "vs_top_overlap": {
                "mcnemar_b": b, "mcnemar_c": c,
                "mcnemar_p": round(mcnemar_exact(b, c), 5),
                "permutation_p": round(perm["p_value"], 5),
                "mean_diff": round(perm["mean_diff"], 4),
            },
            "leading_root_cause": {
                "k": sum(correct), "rate": round(sum(correct) / n, 4),
                "ci95": [round(x, 4) for x in wilson_ci(sum(correct), n)],
            },
            "root_cause_mean_rank": round(
                sum(r.root_cause_rank for r in rs if r.root_cause_rank) /
                max(1, sum(1 for r in rs if r.root_cause_rank)), 2
            ),
            "calibration_ece": ece(confs, correct),
            "mean_leading_confidence": round(sum(confs) / n, 4),
            "mean_claims": round(sum(r.n_claims for r in rs) / n, 1),
            "mean_candidates": round(
                sum(r.n_candidates for r in rs) / n, 1
            ),
            "mean_contradictions": round(
                sum(r.n_contradictions for r in rs) / n, 2
            ),
        }
    return {"records": records, "by_arm": by_arm}


async def run_dose_response(
    n_per_dose: int = 10, seed: int = 40000
) -> dict:
    """Detection rate vs distractor-noise dose (the dynamic stress curve).

    A mechanism that actually responds to the planted signal keeps a
    roughly flat detection rate as noise grows (the candidate prefilter
    and gates do the work); one that keys on noise collapses. The slope
    is reported with its sign — it is a FINDING either way, not a gate.
    """
    doses = [0, 4, 8, 12]
    results = {}
    for dose in doses:
        difficulty = Difficulty(cue=True, n_noise=dose)
        hits, total = 0, 0
        for i in range(n_per_dose):
            s = seed + dose * 7919 + i * 104729
            spec = generate_spec(s, difficulty)
            sc = await materialize(spec, tag=f"dose-{dose}")
            if not sc["generator_ok"]:
                continue
            total += 1
            pairs = await _detect_all(sc["case_id"], sc["claims"])
            hits += 1 if await _planted_pair_detected(sc, pairs) else 0
        results[dose] = {
            "k": hits, "n": total,
            "rate": round(hits / total, 4) if total else None,
            "ci95": [round(x, 4) for x in wilson_ci(hits, total)]
            if total else None,
        }
    rates = [results[d]["rate"] for d in doses if results[d]["rate"] is not None]
    ds = [d for d in doses if results[d]["rate"] is not None]
    return {
        "doses": {str(d): results[d] for d in doses},
        "slope": round(linear_slope(ds, rates), 5),
        "interpretation": (
            "flat-to-slightly-negative slope expected: detection is driven "
            "by the cue pair, not by corpus size; a strongly negative "
            "slope would mean the candidate prefilter crowds the planted "
            "pair out as noise grows"
        ),
    }
