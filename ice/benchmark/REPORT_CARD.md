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
| Claim extraction | n/a | Planted facts captured 10/10, root cause 5/5 (raw sentences: 9/10). About 4 LLM calls per case | **Works** |
| Hypothesis induction | n/a (no gold claim sets) | True root cause in top 3: 5/5; at rank 1: 3/5 (raw sentences: 4/5, 2/5). About 20 LLM calls per run | **Works** |
| Contradiction judge (`detect_contradiction`) | MNLI, 80 human-labelled pairs: precision 0.94, recall 0.83, F1 0.88; false alarms on entailment/neutral 5%. Planted pairs 4/5 | See next row | **Works** |
| Contradiction, end to end | Candidate step offered the true partner 4/5 | Real contradictions found (case 4 several, case 5 the planted one in other words); **false positives** on metric rows from different hosts/series at the same timestamp (cases 2, 3) | **Weak: precision** |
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

## Third run + remaining mechanisms (2026-12-02)
- **Judge upgraded + `claim_extraction` v2 + `gc_pause_ms_p99` CSV fix** (`card_pipeline_20261202T123615.json`, `case_02_memory_leak` & `case_03_auth_failure`, extracted arm):
  - `fact_recall`: **1.0** (2/2), `root_cause_in_claims`: **2/2**.
  - `case_03_auth_failure` planted contradiction ("4 of 6 ECDSA" vs "2 of 6 RSA") now captured and detected (`planted_found = true`, `planted_found_semantic = true`); `case_02` false contradictions reduced to 2 unlabelled same-timestamp metric rows (`false_positives_semantic = 0`).
  - `induction_top1`: **2/2** (both lexical & semantic judge).
- **Remaining mechanisms + Layer 3 cycle ablation** (`benchmark/card_mechanisms.py`, `card_mechanisms_20261202T123014Z.json`):
  - **Falsification:** **Works** (`run_falsification_loop` created 5 concrete `FIND_COUNTEREVIDENCE` actions in 2 LLM calls).
  - **Predictions:** **Works** (`check_predictions_against_evidence` checked 1/1 and resolved 1/1 with cited claim in 1 LLM call).
  - **Information gaps:** **Works** (`create_gap` + `compute_gap_priority` 0.932 + `resolve_gap` cleanly).
  - **Decision ladder:** **Works** (properly returned `ABSTAIN` on `confidence < 0.85` debug case).
  - **Research questions:** **Works** (created 3 goal-driven gaps in 0 LLM calls).
  - **Layer 3 ablation (`run_investigation_cycle` on `case_01`):** `full` emitted 26 events / 12 actions / 5 workspace items (6 LLM calls); `no_workspace` emitted 18 events / 10 actions / 0 workspace items (6 calls); `no_falsification` emitted 19 events / 10 actions / 5 workspace items (4 calls, −2 calls).

## Next, in order
1. Re-run layer 2 with the table extraction and the semantic evaluator; a human spot check of ~10
   judge verdicts.
2. Scope for prose claims (hosts/services named in text), if layer 2 still shows false positives.
3. Layer 1 and 2 for falsification, gaps, decision, goals, research, maturity.
4. Layer 3: remove one mechanism at a time from the autopilot loop.
