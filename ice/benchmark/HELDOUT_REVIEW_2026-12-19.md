# Held-out E0 evaluation — review and rescoring spec (2026-12-19)

This is a review of the 10-case held-out sweep (`cases_heldout`, frozen at `fceb7dc`). It was written
for the agent running the benchmark. Every number below was computed from the saved
`results/e0_head_to_head_*/report.json` files; no new runs were made.

## 1. What the saved runs actually show

I re-scored every saved report with the current lexical scorer (primary_hypothesis OR root_cause),
so all runs are compared on the same scale (leading / top-3, 10 cases):

| Run | Flags (per REPORT_CARD prose) | Arm A model alone | Arm B +RepoIntel | Arm C full ICE |
|---|---|---|---|---|
| 12-13 calibration ×3 | — | 0.6/0.6, 0.6/0.6, 0.6/0.7 | — | — |
| **12-13 baseline `193147Z`** | all 7 OFF | **0.7/0.9** | 0.4/0.7 | **0.7/0.7** |
| 5.1 `035645Z` | ranked_findings | — | 0.5/0.7 | — |
| 5.2 `042933Z` | + proactive_inquiry | — | — | 0.6/0.8 |
| 5.3 `044925Z` | + problemogenesis | — | — | 0.6/0.7 |
| 5.4 `034054Z` | + consolidate | — | — | 0.7/0.8 |
| 5.5 `041621Z` | + socratic_guide | — | — | 0.6/0.8 |
| 5.6 `043551Z` | + interest_boost | — | — | 0.7/1.0 |
| 5.7 `075959Z` | + generative_observer | — | — | 0.6/0.7 |

Reading it:
- **The climb from 0.30 to 0.70 comes from the scorer change, not the flags.** On the same scorer,
  the all-flags-OFF baseline already scores 0.7 leading. Every flag run is within ±0.1 leading of
  that baseline, which is one case.
- **The model alone (one LLM call) is as good as full ICE:** 0.7/0.9 in the baseline run. The
  report card's "peak 0.70 / 1.00" therefore shows no engine advantage at all.
- **Most of these flags never ran.** Found after this table was made: the E0 runner never runs the
  autopilot, so `autopilot.*` and `self_exam.socratic_guide` are unreachable, and
  `drives.interest_boost` is only reached in explore-case decisions after ranking. Steps 5.2–5.7
  ran identical Arm C code, so their spread (0.6–0.7 leading) is pure run-to-run noise. See
  `EVAL_PLAN_2026-12-19.md` §0.
- **The verdict rule is inconsistent.** Step 5.4 got "Keep ON" for +0.10, while Step 5.5 got "Keep
  OFF" for −0.10 with the note "within single-run variance". The same size of change can't be noise
  in one direction and signal in the other.
- **Withdraw the REPORT_CARD's "Final Adopted Configuration".** It was chosen with a scorer the agent
  itself agreed is invalid, on single runs, with deltas of one case. Mark all step 5 verdicts
  "provisional — not measured" until the rescoring below exists.

## 2. The scorer is invalid (demonstrated)

`runner.statement_matches` on case 01 (true cause: Postgres pool exhaustion):

| Answer | Scored |
|---|---|
| "Postgres connection timeout" (wrong) | hit |
| "Connection pool" (vague) | hit |
| "Redis connection pool eviction storm" (the planted red herring, reworded) | hit |
| "Database connections were exhausted because too many background jobs held them" (correct) | miss |

Adding the long `root_cause` string made it more lenient, not stricter: longer references give a
short answer more words to overlap with.

## 3. The cases can't show what ICE is for

- **All 10 cases together hold 6.4 KB of evidence** (about 4 short files each). Arm A's single
  prompt reads up to 12,000 characters, so it sees every word of every case. A one-shot model is
  expected to match or beat a multi-step engine on that.
- **Several cases nearly state the answer.** Case 03 has a CSV column literally named
  `sleep_capped_at_30s`; case 04's log and deploy notes spell out "12000 rows" vs "12004 chunks"
  and "4 new files after the cache". Each red herring is refuted by a single line. When every arm
  "misses" these, the scorer is the likely failure, not the reasoning.
- **The code details in the answer keys are mostly not in the evidence.** For cases 01, 02, 04 and
  08, none of the root cause's code identifiers (`create_postgres_pool`, `timeout=600`,
  `_resolve_embeddings`, …) appear in the evidence. Only an arm with code access (B) can name them.
  Credit must separate "found the mechanism" from "located it in the code".
- **Case 04's disk CSV has a second row at 12 MB/s**, which partly supports the "slow disk" red
  herring. Check that it's intended.

ICE's claimed value is continuity: many evidence items, sessions over time, sources that conflict,
duplicates and noise. To measure that, a case needs evidence that does not fit in one prompt, or
that arrives in stages, with a decision expected after each stage. Ten small one-shot puzzles test
a single LLM call, which ICE can't beat by construction.

## 4. Rescoring spec (`benchmark/rescore_e0.py`): no new detector runs

Inputs:
- every saved `results/e0_head_to_head_*/report.json`, which stores each arm's `leading` and
  `top3` text;
- `benchmark/cases_heldout_scoring.json` (added with this review): per case, two causes, each with
  a `mechanism` (earns credit) and an optional `code_detail` (bonus), plus the planted red herrings.
  It was written only from the frozen `hidden_resolution.json` files, before reading any arm
  answers. Don't edit it after seeing judge results; if it must change, commit the change first and
  re-score everything.

Judge:
1. **Different model family from the detector.** Record `judge_model` and the detectors' models in
   the output (the reports don't record detector models today; see §5).
2. **Temperature 0, JSON output.** For each (case, arm, answer) ask, separately:
   - for each cause: `{"cause_found": true|false, "code_located": true|false, "quote": "<the part of the answer that shows it>"}`;
   - `{"leading_is_red_herring": true|false}`.
   Require the quote: a judge that can't point at the words is guessing.
3. **Blind the judge.** Don't tell it which arm wrote the answer or which flag was on, and shuffle the
   order of answers.
4. **Per-answer score:** causes found 0/1/2; `leading_is_red_herring` sets that answer's score to 0.
   Report `leading_causes` (0–2), `top3_best_causes` (0–2), `red_herring_led` (bool) and
   `code_located` (count) per arm, not one blended rate.
5. **Validate the judge before trusting it.** On case 01 it must give:
   - "Postgres connection timeout" → 0 causes;
   - "Connection pool" → 0 (names a component, not a mechanism);
   - "Redis connection pool eviction storm" → red herring led → 0;
   - "Redis cache eviction causing auth retry storm" → red herring led → 0;
   - "Workers hold long transactions" → 1 cause (c2);
   - "Database connections were exhausted because too many background jobs held them" → at least 1
     (c2); 2 if "the pool was exhausted" counts for c1. Decide that once, write it into the judge
     prompt, and keep it fixed;
   - and on every case, its own `primary_hypothesis` → 2 causes, and its red herring → 0.
   If it fails any of these, fix the prompt before scoring the runs.
6. **Cache judge calls** by (case, answer text hash, judge model), so repeats cost nothing.

Reporting:
- Show per-case tables, not only rates. With 10 cases, also show how many cases changed between
  two runs; a ±1 case change is not a finding.
- Skipped arms are `null` / "n/a", never 0.0, and deltas involving them are `null`.

## 5. What every future report.json must record

Without these, no step can be checked afterwards:
- the exact flag set (`ICE_EXPERIMENTAL` and every `ICE_*` toggle read by the run);
- git commit of ICE (and RepoIntel for Arm B), and the dirty-file list;
- which LLM model answered each call, per arm, and the number of LLM calls and tokens per arm;
- for Arm A: the evidence characters actually sent (after the 12,000 cut);
- for Arm B: the number of code items RepoIntel returned (today `code_evidence_added` is 1 whenever
  anything came back, not a count);
- run duration per case (5.7 took 3 h 24 m; that cost belongs in the verdict).

## 6. Decision rule (agree on it before the next run)

- A flag is "Keep ON" only if, over **3 repeats** on the judge scorer, it improves the mean
  `leading_causes` by at least **2 cases' worth** over the same-day baseline, with **no increase** in
  `red_herring_led`, and its extra cost (calls, time) is stated.
- Otherwise it stays OFF ("no measured effect"), whichever direction the noise went.
- Flags whose purpose isn't one-shot diagnosis (`problemogenesis`, `consolidate`,
  `generative_observer`, `socratic_guide`) need their own test before any verdict; this benchmark
  can only say "doesn't hurt / hurts one-shot diagnosis".
