# ICE evalsuite report — 20261207T083112Z

Scenarios: 20 per arm · seed base 0 · mode: offline-deterministic (no LLM keys)

## Gates

| Gate | Statement | Verdict |
|---|---|---|
| G1 | every property-based invariant holds on every trial | **PASS** |
| G2 | every metamorphic relation holds | **PASS** |
| G3 | cue-arm detection beats the random baseline with non-overlapping 95% Wilson intervals (paired scenarios) | **PASS** |
| G4 | no recorded headline benchmark metric regressed beyond tolerance (offline 5-case standard) | **PASS** |

**Overall: PASS**

## Properties (invariants on random inputs)

| Property | Trials | Failures | Pass rate | 95% CI | Verdict |
|---|---|---|---|---|---|
| P1 | 6 | 0 | 1.0 | [0.6097, 1.0] | PASS |
| P2 | 6 | 0 | 1.0 | [0.6097, 1.0] | PASS |
| P3 | 6 | 0 | 1.0 | [0.6097, 1.0] | PASS |
| P4 | 6 | 0 | 1.0 | [0.6097, 1.0] | PASS |
| P5 | 6 | 0 | 1.0 | [0.6097, 1.0] | PASS |
| P6 | 6 | 0 | 1.0 | [0.6097, 1.0] | PASS |
| P7 | 6 | 0 | 1.0 | [0.6097, 1.0] | PASS |
| P8 | 6 | 0 | 1.0 | [0.6097, 1.0] | PASS |

## Metamorphic relations

| Relation | Trials | Failures | Verdict |
|---|---|---|---|
| M1 | 6 | 0 | PASS |
| M2 | 6 | 0 | PASS |
| M3 | 6 | 0 | PASS |
| M4 | 6 | 0 | PASS |
| M5 | 6 | 0 | PASS |

## Dynamic detection study (offline floor)

### Arm: cue (n=20)

| Matcher | Rate | 95% Wilson CI |
|---|---|---|
| engine | 0.95 | [0.7639, 0.9911] |
| random | 0.0 | [0.0, 0.1611] |
| lexical | 1.0 | [0.8389, 1.0] |
| top_overlap | 0.1 | [0.0279, 0.301] |

- leading-hypothesis matches planted root cause: 17/20 (CI [0.6396, 0.9476])
- calibration (ECE): 0.09
- mean leading confidence: 0.7382
- vs top-overlap baseline: McNemar b=17 c=0 p=2e-05; permutation p=0.0002

### Arm: nocue (n=20)

| Matcher | Rate | 95% Wilson CI |
|---|---|---|
| engine | 0.0 | [0.0, 0.1611] |
| random | 0.05 | [0.0089, 0.2361] |
| lexical | 1.0 | [0.8389, 1.0] |
| top_overlap | 0.6 | [0.3866, 0.7812] |

- leading-hypothesis matches planted root cause: 13/20 (CI [0.4329, 0.8188])
- calibration (ECE): 0.19
- mean leading confidence: 0.7001
- vs top-overlap baseline: McNemar b=0 c=12 p=0.00049; permutation p=1.0

## Dose-response (distractor noise)

| Noise dose | Detection rate | 95% CI |
|---|---|---|
| 0 | 1.0 | [0.7225, 1.0] |
| 4 | 1.0 | [0.7225, 1.0] |
| 8 | 1.0 | [0.7225, 1.0] |
| 12 | 1.0 | [0.7225, 1.0] |

Slope: 0.0 — flat-to-slightly-negative slope expected: detection is driven by the cue pair, not by corpus size; a strongly negative slope would mean the candidate prefilter crowds the planted pair out as noise grows

## Recorded-baseline comparison (regression gate)

| Metric | Recorded | Current | Delta | Verdict |
|---|---|---|---|---|
| hypothesis_top1_accuracy | 0.0 | 0.0 | 0.0 | UNCHANGED |
| hypothesis_fault_class_accuracy | 0.0 | 0.0 | 0.0 | UNCHANGED |
| hypothesis_top3_accuracy | 0.0 | 0.0 | 0.0 | UNCHANGED |
| contradiction_precision | 0.0 | 0.0 | 0.0 | UNCHANGED |
| contradiction_recall | 0.0 | 0.0 | 0.0 | UNCHANGED |
| decision_correctness | 0.4 | 0.4 | 0.0 | UNCHANGED |
| calibration_error | 0.86 | 0.86 | 0.0 | UNCHANGED |

## External standard slot

Status: **NOT_VENDORED**

no external dataset is vendored in this repository; the slot reports NOT_VENDORED rather than estimating numbers that were never measured

## Findings (recorded honestly, not gated)

- Offline floor (no LLM): the nocue arm's 0 detection rate is the documented engine limit — the antonym-cue detector has no signal without a cue word; the LLM judge is the quality path and its arms are wired but unrun (no provider keys in this environment).
- The dynamic scenarios are STRUCTURED (template incidents); the recorded 5 cases are real incident prose. The study's higher rates (root-cause, ECE) measure the mechanism's response to controlled signal, not real-world difficulty — both are reported, neither is hidden.
- The lexical baseline pairs any claims with Jaccard >= 0.5 without a conflict check — it measures TOPICAL pairing, not contradiction semantics (it would also 'detect' two copies of the same statement). Its 1.0 rate on generated scenarios is a property of the scenario family, not evidence it is the better detector; the paired McNemar comparison uses the top-overlap baseline, which is the strongest trivial conflict-blind candidate.
- Induction leaves hypotheses at their initial confidence until a recompute trigger fires (cycle/executor/benchmark call it; raw induction does not) while replay_without_evidence recomputes unconditionally — M2 aligns the bases and documents the gap.
- The recorded-baseline comparison is ROLLING: 'recorded' is the most recent prior offline_*.json run (pre-change, same environment for this report); each evalsuite run writes a new one, so future runs gate against this run. On the 5 real prose cases the offline path is degenerate (top-1 0.0 in both arms) — the calibration change shows in the dynamic suite's ECE (0.09 cue arm) rather than the 5-case number (0.86, driven by all-zero correctness at high confidence).
