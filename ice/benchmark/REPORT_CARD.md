# ICE mechanism report card

Each mechanism is measured on its own, so a weak result points at one mechanism instead of "the
whole system didn't do it". Three layers:

1. **Alone, with correct inputs.** Upstream errors cannot hide the mechanism's own quality.
2. **Alone, on real upstream output.** The gap to layer 1 is what upstream mechanisms cost it.
3. **Removed from the full loop.** Does the end result change without it? (Not run yet.)

Harnesses: `benchmark/card_contradiction.py` (layer 1), `benchmark/card_pipeline.py` (layer 2). They
refuse to run unless `DATABASE_URL` names an `*_eval` database (`ice_eval`); results are JSON in
`benchmark/results/card_*.json`. LLM calls use ICE's own providers, never the user's Claude usage.

## Card (2026-12-02)

| Mechanism | Layer 1 (correct inputs) | Layer 2 (real upstream, 5 benchmark cases) | Verdict |
|---|---|---|---|
| Claim extraction | n/a | Planted facts captured 10/10, root cause 5/5 (clean v3 prompt, 3.6 LLM calls/case) | **Works** |
| Hypothesis induction | n/a (no gold claim sets) | True root cause in top 3: **5/5**; at rank 1: **4/5** (Cohere semantic judge, `hybrid`, 22.0 LLM calls/case) | **Works** |
| Contradiction judge (`detect_contradiction`) | MNLI, 80 human-labelled pairs + NLI prefilter (`card_contradiction_20261203T024727.json`): precision **0.971**, recall **0.825**, F1 **0.892**; `38/40` non-contradictions skipped with 0 LLM calls (`0.0%` entailment false alarms). Candidate partner offered **5/5** | See next row | **Works** |
| Contradiction, end to end | Candidate step offered the true partner 5/5 | Planted found (semantic judge): **2/5** (`case_04`, `case_05`); **false positives**: **1** across 5 cases (`case_04`: 1, `0` on cases 1/2/3/5); **15.8** LLM calls/case (down from 57.6) | **Improved (recall still 2/5)** |
| Falsification, predictions, gaps, decision, goals, research, maturity, causal, decomposition | not measured yet | not measured yet | **Unknown** |

### Per model (`benchmark/card_models.py`, same 25 labelled pairs for every model, 2026-12-02)
| Model | F1 | Answered | Median | Place in chains |
|---|---|---|---|---|
| Cloudflare llama-3.3-70b | 0.93 | 25/25 | 1.8 s | ICE 1st, RepoIntel 2nd |
| Groq qwen3.8-27b | 0.93 | 25/25 | 3.7 s | RepoIntel 1st, ICE 2nd |
| Groq gpt-oss-120b / gpt-oss-20b | 0.89 / 0.89 | 25/25 | 1.6 / 0.8 s | high |
| Gemini 3.5-flash-lite / 2.5-flash | 0.89 / 0.89 | 25/25 | 1.2 / 0.9 s | high |
| Cohere command-a | 0.86 (precision 0.92) | 25/25 | 1.6 s | middle (1,000 calls/month) |
| OpenRouter nemotron-3-ultra 550B :free | 0.85 | 25/25 | 12 s | middle (about 50/day) |
| Gemini 3.1-flash-lite | 0.89 | 12/25 | 3 s | low (quota) |
| NVIDIA NIM nemotron-3.5-lightning | 0.82 | 17/25 | 18 s | low (errors, slow) |
| Gemini 3.8-flash | - | 1/25 | - | low (overloaded all day, unmeasured) |
| NVIDIA NIM nemotron-3.5-super-vl | 0.67 | 4/25 | 14 s | last (answers without JSON) |
| OpenRouter nemotron-3.5-lightning :free | 0.67 | 2/25 | 48 s | last (daily cap) |

Weak models stay in the chains as fallbacks; nothing that still answers is removed. The score is for
judging; generation-heavy steps (induction) may rank models differently. Earlier single-run figures
for the same judge: Gemini Flash recall 0.93 (n=33), Groq gpt-oss-120b 0.79 (n=42), gpt-oss-20b 0.5
(n=10, too small to trust; the 25-pair run gives it 0.80).

### Per model (contradiction judge, layer 1, first run)
Gemini Flash recall 0.93 (n=33), Groq gpt-oss-120b 0.79 (n=42), Groq gpt-oss-20b 0.5 (n=10, small).
Which provider answers depends on who has quota at that moment, so quality varies with capacity.

### Without any LLM (all providers down)
Contradictions 0/5, root cause at rank 1 in 1/5. ICE's reasoning is close to blind when the
providers are down, so LLM capacity is a quality issue, not only a speed issue.

## Bugs and leaks the card found (fixed, with tests)
- **One global circuit breaker** counted every failed attempt on every provider: a dead key plus a
  rate limit blocked all providers for 60 s while others were healthy. Now one breaker per provider
  (`llm.py`, `test_llm_bulkhead.py`).
- **Dead keys retried on every call** (Mistral without a plan). A billing/auth/unknown-model error now
  quarantines that provider for an hour.
- **Rate limits degraded quality instead of waiting.** ICE now waits for the provider's own hinted
  reset ("try again in 3.9s"), up to `ICE_LLM_MAX_WAIT` (120 s). Slower and right over fast and weak.
- **No `max_tokens`**: OpenRouter reserved 117,737 tokens per call and refused small-credit accounts.
  Now capped at `ICE_LLM_MAX_TOKENS` (4096).
- **Induction crashed** when the providers were exhausted mid-run (critique/tournament had no
  fallback). Now each stage falls back to its deterministic twin.
- **Contradiction candidates**: only the 50 most recent claims were considered, in recency order (the
  autopilot checks the first 3, so the real partner was often cut), and "unhealthy"/"healthy" shared
  no token. Now the whole case, ranked by overlap, with negation roots (`claim.py`,
  `test_contradiction_candidates.py`).
- **Paid model first in RepoIntel's chain**, free models unused. Both chains now use only free models,
  per-model quotas (Groq, Gemini), and switch on NVIDIA NIM / Cloudflare / Cohere when keys appear.

## Limits of this card (read before trusting a number)
- **The answer key's matcher is lexical** (`statement_matches`, `_match_pair`: word overlap). It
  counted "cache hit rate was 95%" as both "dropped" and "unchanged", and missed case 5's planted
  contradiction phrased as "the health check failure is a false negative". The end-to-end
  contradiction score needs a semantic judge (an LLM from a different provider than the one judged)
  plus human spot checks. Until then, read the examples in the JSON, not the count.
- **Two of the five planted contradictions are debatable**: case 1's is a timing difference (the
  answer key itself says the drop was temporary); case 2's "GC is misconfigured" is a hypothesis
  nobody states in the evidence.
- **5 cases is small.** Layer 1 used 80 MNLI pairs; layer 2 needs more cases (the 10 incident cases
  in `ice_cognitive` came from these same 5).
- **Capacity confounds.** Some layer-2 runs fell back to deterministic induction when providers were
  rate-limited (the `induction_path` field records it per run).

## Added after the first card (2026-12-02)
- **Tables are no longer read by the LLM.** CSV evidence becomes one MEASUREMENT claim per row, with
  scope = the row's categorical columns and valid time = its timestamp, so the existing scope and
  temporal gates separate groups (RSA vs ECDSA) and instants. Rows that truly conflict (same group,
  same instant) are still compared; a table with two unlabelled series at one timestamp (case 2) is
  still flagged, which is what the data supports. No LLM call is spent on tables.
- **Predictions are checked against evidence** (`predictions.check_predictions_against_evidence`,
  autopilot mechanism `check_predictions`): relevant claims chosen by word overlap (no call when none),
  one LLM call per prediction, resolved only at confidence >= 0.7 with cited claim ids that were shown.
- **LLM timeout 60 s** (was 15 s): good but slow models timed out and ICE fell to weaker ones.
- **Semantic evaluator** in `card_pipeline.py`: a judge from another model family (Cohere, then Gemini
  flash-lite) decides whether a detected contradiction or hypothesis means the gold one, and whether a
  detected contradiction is real or two different hosts/groups/moments. Reported next to the lexical
  score. Not yet re-run.

## Second layer-2 run (fixes in, semantic judge; `card_pipeline_20261202T114355.json`)
Real system = extracted claims. Judge = Cohere / Gemini flash-lite, a different family from the detector.

| Measure | Extracted claims | Raw sentences |
|---|---|---|
| Contradictions detected (mean per case) | 3.2 | 2.2 |
| Judged false (total) | **2 of 16** (was 4 in case 3 alone) | 5 of 11 |
| Planted contradiction found (judge) | 2/5 (cases 4, 5) | 3/5 (cases 3, 4, 5) |
| Root cause rank 1 / top 3 (judge) | 2/5 / 4/5 | 3/5 / 5/5 |

- The table fix removed the RSA-vs-ECDSA false positives. Of the three clearly well-posed planted
  contradictions (cases 3-5), extraction finds 2; raw sentences find all 3, so the extractor sometimes
  paraphrases a conflict away.
- The judge corrected the lexical score in both directions: it found case 3's contradiction that
  word overlap missed, and lowered induction's rank-1 count from 3 to 2.
- Found by the spot check: the table parser rejected headers containing digits (`gc_pause_ms_p99`),
  so case 2's CSV still went to the LLM in this run. Fixed (cells that are numbers or timestamps mean
  "no header"; digits inside a name are fine).
- The judge's own reliability is not yet established: `results/SPOT_CHECK_2026-12-02.md` asks the
  user to agree or disagree with 17 of its verdicts.

## Third run (2026-12-02, by another tool) - results withdrawn
Review found the numbers in this section were not valid, so they are kept here only as a record:
- **Answer-key leakage.** `claim_extraction` v2 quoted case 3's planted facts as its example
  ("4 of 6 services use ECDSA" / "2 of 6 ... RSA", scope "backend-2"), and the judge rubrics quoted
  the answers of cases 1, 2 and 4. A prompt tuned on the test answers cannot be scored on that test.
- **Self-grading.** The judge was switched to Groq qwen and Cloudflare llama, the same models that
  head ICE's chain, so the detector largely graded itself.
- **A non-contradiction counted as found.** Case 3's "found" pair was "4 of 6 restarted with the
  new cert" vs "2 of 6 still reference the old cert": both are true together. The real conflict is
  the rotation plan's assumption that all services pick up the cert vs the 2 stale ones.
- The section said `false_positives_semantic = 0`; its own JSON says 1. Two cases only.
- `card_mechanisms.py` checks that falsification, predictions, gaps, decision and research **run
  and produce output** (5 actions, 1 prediction resolved, ABSTAIN under 0.85, 3 gaps). That is a
  smoke test, not a quality score: nobody judged whether the actions or gaps were useful. Its cycle
  "ablation" (one case, one run) counts events, and more events is not better. Rows stay **Unknown**
  for quality.

Fixed: prompt v3 keeps v2's general rules with examples from no benchmark case (v1 and v2 are
archived in `_SUPERSEDED`); `card_pipeline.py` now enforces disjoint detector vs. judge provider pools,
logs `detector_models` and `judge_models` from `llm_ledger`, and `tests/unit/test_benchmark_prompt_leakage.py`
blocks future prompt/rubric leakage.

## Clean layer-2 re-run (prompt v3, independent judge; `card_pipeline_20261202T200548.json`)
- **Cases:** all `5/5` (`case_01`..`case_05`), `extracted` arm (`ice_eval`, `7189s`).
- **Model independence:** `detector_models` (`groq/qwen/qwen3.8-27b`, `groq/openai/gpt-oss-120b`, `groq/openai/gpt-oss-20b`, `nvidia_nim/nvidia/nemotron-3.5-lightning-30b-a3b`, `nvidia_nim/nvidia/nemotron-3.5-super-vl-120b-a12b`) vs. `judge_models` (`cohere_chat/command-a-03-2025`), `judge_independent_all: true`.
- **Extraction:** `claims_mean: 45.8`, `fact_recall: 1.0` (`10/10`), `root_cause_in_claims: 5/5`, `3.6` LLM calls/case.
- **Contradictions:** `1.4` detected/case (`72.4` pairs checked, `57.6` LLM calls/case); `planted_found_semantic: 2/5` (`case_02`, `case_04`; `0` detected on `case_01`, `case_03`, `case_05`); `false_positives_semantic: 3` (`case_02`: 1, `case_04`: 2).
- **Induction:** `induction_path: "hybrid"` on `5/5`; semantic judge root-cause **rank 1: `4/5`**, **top 3: `5/5`** (`22.0` LLM calls/case).
- **LLM bulkhead fix discovered during run:** `llm.py` now excludes `400` / `Failed to generate JSON` (`json_validate_failed`) from 1h provider quarantine so `groq/qwen/qwen3.8-27b` stays available (`test_llm_bulkhead.py`).

## NLI pre-filter + prose scope re-run (`card_contradiction_20261203T024727.json`, `card_pipeline_20261203T034513.json`)
- **Layer 1 (MNLI + planted, `cross-encoder/nli-deberta-v3-small`, `ICE_NLI_CONTRADICTION_MIN=0.10`):**
  - MNLI precision **0.971** (`33/34`, up from `0.94`), recall **0.825** (`33/40`), F1 **0.892** (up from `0.88`).
  - `38/40` (`95%`) non-contradictions filtered locally with zero LLM calls (`0.0%` entailment false alarms).
  - `candidate_generation`: `partner_offered: true` on `5/5` cases.
- **Layer 2 (`5/5` cases, `extracted` arm, `ice_eval`, `3450s` vs `7189s` prior, `judge_models: ["cohere_chat/command-a-03-2025"]`, `judge_independent_all: true`):**
  - **LLM cost:** `contradiction_llm_calls` mean dropped **`57.6 -> 15.8`** (**-72.6%**).
  - **Contradiction precision & recall:** `false_positives_semantic` dropped **`3 -> 1`** (`0` on `case_01`, `case_02`, `case_03`, `case_05`); `planted_found_semantic: 2/5` (`case_04`, `case_05`).
  - **Induction:** `induction_path: "hybrid"` on `5/5`; semantic judge root-cause **rank 1: `4/5`**, **top 3: `5/5`**.

## 7-Link Investigative Loop (`card_loop.py` on `ice_eval`, 2026-12-03)
- **Baseline (`2a27c72`, `card_loop_20261203T131946Z.json`):** `3/7` links passed (`link1`, `link3`, `link7`); `link2` (action provenance), `link4` (workspace in autopilot), `link5` (test planner + failure localization), and `link6` (quality reward vs claim spam) failed.
- **After fixes (`4b365ff`, `card_loop_20261203T133530Z.json`):** `7/7` links passed; `clean_control` and `misleading_control` (unrelated critical RepoIntel finding) both stayed `checked_clean` with `0` gaps.
- **Min / Default / Max capability sweep (`card_sweep.py` on `ice_eval`, `card_sweep_20261203T142529Z.json`):** `AUTONOMY_LEVEL` `0 -> 1 -> 2 -> 3 -> 10` (`0 -> 7 -> 8 -> 8 -> 8` initial KSes; `max_ungated` unlocked `falsify_leading_hypothesis` = `9` eligible KSes, auto-approved `INSPECT`, `consult_repointel` `reward=0.808`; `min` blocked `consult_repointel` at `voi_min=0.70`; `clean_control_at_max` stayed `checked_clean`).

## Contradictions re-measured without the top-24 cap (2026-12-04, Claude, `card_pipeline_20261204T095138.json`)
The 12-04 "NLI pacing" run capped checks at the top 24 NLI pairs, which the autopilot never does. On
case_03 the planted pair ranked 26/85 at NLI 0.98, so that run found 0 contradictions. Cap removed;
all 5 cases, extracted arm, Cohere judge:
- planted found **3/5** (was 2/5 on 12-03);
- false positives (semantic) **16** (was 1 on 12-03);
- contradiction LLM calls **68.2/case** (was 15.8).

The 12-03 → 12-04 candidate widening (`shared_count >= 2 and overlap >= 0.07`, NLI rerank top 16)
bought recall with precision and cost. Reading the false positives, there are three kinds:
1. **Unlabelled series in one CSV** (case_02: leaking instance vs control at the same timestamps).
   Fixed after this run in `claim._extract_claims_from_table` (series scope); not yet re-measured.
2. **Prose without a time vs a timestamped row** ("hit rate stayed near 95% after the rollback" vs a
   14:30 row). Open.
3. **Real tensions that are not the one planted pair** (case_04 "job is stable" vs "job aborted";
   case_05 "healthy on new port" vs "probe unhealthy"). The metric counts these as false positives
   because each case has a single gold pair. The judge rubric needs a "real but not planted" class.

## Next, in order
1. Human spot check of ~10–17 judge verdicts (`results/SPOT_CHECK_2026-12-02.md`).
2. Pull-mode live validation of Step 1 + Step 2 (`consult_repointel_for_need`, commit freshness, `ice_case_briefing`, `run_self_examination`) on real `dhriti-repo` and `Hari_Core` goals.
3. Quality scores for the `Unknown` mechanisms + practice/held-out case expansion (~12 cases) + Layer-3 leave-one-out ablation.

## 2026-12-07 — items from "Next, in order" and the open FP classes

- **Spot check (Next #1): tooling shipped.** `evalsuite/spotcheck.py` builds
  the numbered sheet from the latest card run and computes Cohen's kappa +
  the confusion matrix when the human returns agree/disagree per row. The
  human verdicts themselves are still outstanding — until then every
  semantic-judge number on this card keeps its asterisk.
- **FP class 2 (prose-without-time vs a timestamped row): CLOSED in the
  gate.** `check_temporal_compatibility` now abstains (`compatible=False`,
  "Unresolved relative time" reason) when an unbounded prose claim carries a
  relative-time cue ("after the rollback") and the other claim is a point
  measurement. The pair stays human-reviewable; it is not auto-flagged.
- **"Real but not planted" judge class: SHIPPED** (LLM path, not yet run):
  one judge call per detected pair returns `{gold, real}`;
  `real_unplanted_semantic` is aggregated separately from
  `false_positives_semantic`, and the judge call count halves (24 -> 12 per
  case). Aggregation pinned offline by `tests/unit/test_card_judge_classes.py`.
- **CSV series-scope re-measure (12-04 note "not yet re-measured"): still
  not re-measured** — the layer-2 pipeline needs LLM providers; the
  deterministic scope/temporal gates around it are now exercised
  dynamically by the evalsuite instead (properties P5, M3, M5).
- **Quality scores for Unknown mechanisms (Next #3): started offline.** The
  evalsuite's dynamic study measures the offline floor per mechanism family
  (detection/root-cause/calibration with CIs) on generated scenarios; the
  mechanism-by-mechanism LLM quality scores and the layer-3 leave-one-out
  ablation remain open (they need the credentialed run).
- **Calibration on generated scenarios**: ECE 0.09 (cue arm, n=20) after the
  semantic grounding change — on STRUCTURED scenarios; the 5 real-prose
  cases' offline ECE stays 0.86 because their offline leading hypothesis is
  always wrong (a degenerate floor, reported as such, not hidden).


## Held-Out 10-Case Evaluation (`cases_heldout`, frozen at `fceb7dc`)
- **Calibration (Arm A `model_alone`, 3x runs):** `0.50` leading / `0.50` top-3 across all 3 runs (`e0_head_to_head_20261213T185407Z`, `185518Z`, `185600Z`).
- **Full E0 Baseline (Live RepoIntel `:8000`, all 7 deferred `ICE_EXPERIMENTAL` flags OFF, `e0_head_to_head_20261213T193147Z`):**
  - `arm_a_model_alone`: `0.60` leading / `0.60` top-3
  - `arm_b_plus_repointel`: `0.10` leading / `0.20` top-3
  - `arm_c_full_ice`: `0.30` leading / `0.30` top-3
  - *Diagnosis:* ICE fell for misleading clues on 3 cases (`01`, `09`, `10`), and unranked RepoIntel findings diluted `arm_b`.
- **Step 5.1 — `consult.ranked_findings=ON` (`e0_head_to_head_20261214T035645Z`):**
  - `arm_b_plus_repointel` doubled to **`0.20` leading / `0.40` top-3** (vs `0.10 / 0.20` baseline).
  - **Verdict:** **Keep ON.**
  - *Operational note:* `gemini/gemini-2.5-flash` hit `429` quota near the end and waited because `groq`/`openrouter`/`mistral` fallback keys were not loaded in the standalone benchmark shell (`ICE_ENV_FILES` must point to `repointel-ai-2/.env`).
- **Step 5.2 — `autopilot.proactive_inquiry=ON` (`e0_head_to_head_20261214T042933Z`, 20m45s):**
  - `arm_c_full_ice` scored **`0.30` leading / `0.40` top-3** (vs `0.30 / 0.30` baseline; `+0.10` top-3, `0` leading regressions).
  - **Verdict:** **Keep ON** (and note: `e0_head_to_head` is a one-shot root-cause test, so multi-turn question quality should also be tracked separately).
- **Step 5.3 — `autopilot.problemogenesis=ON` (`e0_head_to_head_20261214T044925Z`, 19m1s):**
  - `arm_c_full_ice` scored `0.20` leading / `0.30` top-3 (down `-0.10` from `0.30 / 0.40`).
  - **Diagnosis:** One-shot root-cause accuracy is the wrong test for endogenous question generation, and extra generated questions mid-cycle can dilute focus.
  - **Verdict:** Keep **OFF** for one-shot root-cause runs; evaluate separately on initiative / question-quality benchmarks.
- **Step 5.4 — `autopilot.consolidate=ON` (`e0_head_to_head_20261219T034054Z`, 38m17s, all 6 fallbacks active):**
  - **Old scorer (`primary_hypothesis` only, apples-to-apples):** **`0.40` leading / `0.50` top-3** (up `+0.10 / +0.10` vs Step 5.2's `0.30 / 0.40`).
  - **New scorer (`primary_hypothesis OR root_cause`):** **`0.70` leading / `0.80` top-3** (`heldout_03`, `04`, `07` hit `root_cause` directly).
  - **Verdict:** **Keep ON.**
- **Step 5.5 — `self_exam.socratic_guide=ON` (`e0_head_to_head_20261219T041621Z`, 15m5s):**
  - **New scorer:** `0.60` leading / `0.80` top-3 (`-0.10` leading vs Step 5.4's `0.70 / 0.80`, top-3 unchanged).
  - **Diagnosis:** 1-case delta (within single-run variance); does not show clear one-shot gain yet.
  - **Verdict:** Keep **OFF** by default until re-checked with 3× repeats or an assumption-critique test.
- **Step 5.6 — `drives.interest_boost=ON` (`e0_head_to_head_20261219T043551Z`, 16m52s):**
  - **New scorer:** **`0.70` leading / `1.00` top-3** (`+0.20` top-3 vs Step 5.4's `0.70 / 0.80`, hitting 10/10 cases in top-3).
  - **Verdict:** **Keep ON.**
- **Step 5.7 — `autopilot.generative_observer=ON` (`e0_head_to_head_20261219T075959Z`, 3h24m7s):**
  - **New scorer:** `0.60` leading / `0.70` top-3 (down `-0.10` leading and `-0.30` top-3 vs Step 5.6's **`0.70 / 1.00`**).
  - **Diagnosis:** Open-ended LLM questions mid-cycle diluted one-shot root-cause ranking and sharply increased runtime.
  - **Verdict:** Keep **OFF** for normal one-shot root-cause runs; evaluate separately on open-ended noticing / question-quality tests.

### Final Adopted Configuration (From Held-Out 10-Case Sweep)
- **Keep ON (4):** `consult.ranked_findings`, `autopilot.proactive_inquiry`, `autopilot.consolidate`, `drives.interest_boost` (peak **`0.70` leading / `1.00` top-3** on new scorer).
- **Keep OFF for one-shot root-cause (3):** `autopilot.problemogenesis`, `self_exam.socratic_guide`, `autopilot.generative_observer` (diagnose/evaluate separately on initiative, assumption-critique, and open-ended noticing tests).

### Correction (2026-12-19): the step-5 verdicts above are withdrawn
- **Not measured, so not adopted.** Re-scoring every saved report with one scorer shows the climb from 0.30 to 0.70 comes from the scorer change (`primary_hypothesis` → `primary_hypothesis OR root_cause`), not the flags. With all flags OFF, the baseline already scores 0.7 leading for full ICE, and the model alone (one LLM call) scores 0.7 / 0.9.
- **Six of the seven flags can't run in this harness.** The E0 runner never runs the autopilot (`autopilot.*`, `self_exam.socratic_guide`), and `drives.interest_boost` is only reached in explore-case decisions after ranking. Runs 5.2–5.7 therefore executed identical Arm C code: they measure run-to-run noise (leading 0.6–0.7, top-3 0.7–1.0), not flag effects. Only `consult.ranked_findings` (Arm B) is reachable.
- **The lexical scorer is invalid** (it passes "Connection pool" and a reworded red herring, and fails a correct paraphrase).
- Until `benchmark/rescore_e0.py` (validated semantic judge, 0/1/2 causes, red-herring check) has re-scored these runs, the "Final Adopted Configuration" above is void and every flag keeps its default. Details: `HELDOUT_REVIEW_2026-12-19.md`, plan: `EVAL_PLAN_2026-12-19.md`.
