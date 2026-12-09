
## 2026-12-09 — CI-0: the collaborator review, answered in code

The user's question: is ICE a collaborator or tech support — do the
mechanisms work individually while nothing connects? The review verified
it: three real integration defects (the commonsense probe's code
verification NEVER ran — wrong kwarg, swallowed TypeError; the probe
declared uses_llm=False while calling the LLM; the pre-repo interviewer
was not an autopilot source), one remaining fragmented learner
(self-exam angle selection on a private file), and no way to SEE any of
this. All repaired this pass; see CHANGES.md "CI-0".

The structural answer is the mechanism interaction map: every mechanism
declares what it produces and consumes; static audit catches orphan
producers, starved consumers, duplicate producers, and autopilot-map
drift; live audit checks that the loop closes (recalls tracked by
migration 033, questions answered, ledger origins with outcomes). First
findings, all real: the Hari ecology chain (consolidation_laws) is
built but invoked by nothing; the Socratic guide engine is
API/MCP-reachable only; event-chain verification has no in-loop
caller; introspection/memory-diagnostics are surface-only; diagnose
output never re-enters the loop. These are CI-1 work items now, not
discoveries to be re-made.

Suites: 566 unit passed (3 pre-existing discovery-DPP failures fail
deterministically on HEAD in the rebuilt environment — stash-verified
as not-this-pass; open issue), 224 integration passed (+2 flow tests
proving produce→consume closes end to end), 12 stress passed earlier.

The full programme is now a plan: docs/plan/COLLABORATIVE_INTELLIGENCE_PLAN.md
(CI-0 done; CI-1 foundations; CI-2 the generative observer, needs
credentials; CI-3/4 RepoIntel workflow graph + two-way teaching; CI-5
the acceptance test on an unfamiliar repo; CI-6 the learning loop).

## 2026-12-08 (later) — the engineering pass: phases 1-6 + live dogfood

Six phases over the master directive's specification, every mechanism
tested, all commits local (no pushes):

1. Temporal resolution + replay round-trip (CONSOLIDATION 2.2-2/2.4-3):
   relative-time claims resolve against pinning claims / evidence
   observed_at / completed actions before the gate abstains; the
   round-trip CI test found 2 real replay drift bugs (direct-created
   claims invisible to replay; action status mapping).
2. Project Atlas + Project Observer + PageRank briefing map + epistemic
   opportunities (ECOSYSTEM_VISION 7, PLAN 6) — all derived views, no
   new store.
3. Homeostatic drive dynamics + adaptive parameters with dynamic
   ramp-up (Hari synthesis; migration 031; strict bounds; full audit
   chain; the consult executor applies the ramped VOI floor).
4. The friend-to-friend contract (both repos): versioned event feed +
   goal-ranked findings on RepoIntel (branch
   f2f/versioned-feed-and-goal-ranking); ICE client + routes + tests.
5. The empirical harness: param_sweeps (fresh-case-per-point; found the
   observer routing bug), ablation_matrix (no destructive
   interference), adversarial_suite (AD1-AD10, 10/10).
6. Personal layer foundations (migration 032 + personal.py; identity,
   preferences with provenance/supersession/user-only confirmation).

Live dogfood (ICE on ICE with live RepoIntel): 19/19 steps; autopilot
mechanisms ran live; the dynamic ramp fired (skipped_low_voi); the f2f
loop closed (ICE goals -> RepoIntel ranking, rel 0.588); consult
explains_blocker with 4 state changes; structural Atlas (8 real
subsystems); observer correctly silent. Two live-found integration bugs
fixed (non-sqlite graph store; HTTP hub format).

Suites: 553 unit + 222 integration green, offline, embedded Postgres 16
+ pgvector. The LLM quality path remains unexercised (no credentials) —
unchanged from the audit's honest list.

## 2026-12-07 — Part 4 polish + the evalsuite (separate, intelligent, dynamic testing)

Read every current doc (README, GAP-ACCOUNTING, SELF-EVALUATION, REPORT_CARD,
AGENTS/ALGORITHMS/INTEGRATION/TOOL_CHOICES, PROV, learn course — skipping the
interview files), made the plan first, then shipped the documented deferred
items as code plus the evaluation package:

- docs/CONSOLIDATION.md: the consolidation programme GAP-ACCOUNTING §H ordered
  (implementation audit, the six architecture sections, capability/dependency
  matrix, dependency-ordered roadmap, 12-dimension gap analysis with 8 marked
  reconstructed).
- Semantic induction grounding (calibration fix, concern 2) with token-overlap
  fallback and method labels in edge metadata; temporal-gate abstention on
  unresolved relative time vs point measurements (report card FP class 2);
  case_engine/calibration.py for data-driven external-LLM weights (Bayesian
  shrinkage to the 0.4 placeholder, opt-in auto); EXTERNAL_LLM source type
  (migration 024); proposed_edge_accepted/rejected as real events with the
  resolution moved into case_engine.nli.resolve_proposed_edge; goal-reconcile
  semantic layer (concern 7, vocabulary drift); semantic thread<->action
  matching (shortcut #3); judge rubric "real but not planted" third class.
- evalsuite/: generator (planted ground truth, difficulty knobs),
  properties P1-P8, metamorphic M1-M5, the detection study (Wilson CIs, ECE,
  dose-response, paired McNemar/permutation vs random/lexical/top-overlap
  baselines), standards comparison (rolling recorded-baseline regression gate
  + honest external slot), spotcheck protocol with Cohen's kappa, one-command
  runner with gates and exit code. Full run: G1-G4 PASS; cue-arm detection
  0.95 [0.76,0.99] vs random 0.0; root cause 17/20 leading; ECE 0.09 on
  dynamic scenarios; dose-response flat; recorded baselines unchanged.
  M2 initially exposed a real basis gap (raw induction leaves confidence at
  the initial value until a recompute trigger fires; replay_without_evidence
  recomputes unconditionally) — documented as a finding, relation aligned.
- Environment: embedded Postgres+pgvector (pgserver) kept alive across runs;
  local bge-base embeddings installed and used for real (no stubs).
- State: 418 unit passed (9 pre-existing environment failures unchanged),
  142 integration passed (+34 new tests this pass), benchmark honest+legacy
  reproduce; everything offline (no LLM keys).


## 2026-12-07 — proactive-inquiry pass (GitHub-based collaborator)

Implemented the ECOSYSTEM_VISION §5.3 verified gaps + §5.4 priorities 1-3
(the active focus's dogfooding fixes): migration 026 (agent goal
provenance: creator/info_source/user_accepted_at + agent_proposal origin,
machine proposals born exploring, user decision the only activation),
create_goal as the single enforced critique boundary (origin- and
kind-specific policy), migration 027 + case_engine/questions.py (the
question delivery & response protocol with end-to-end attribution, §5.5's
question record verbatim, outcomes to the shared ledger), the briefing's
open_questions section, and proactive_inquiry_probe (the pre-repo
interviewer). 5 REST routes, 6 MCP tools, questions CLI group, 3 new
event types. benchmark/inquiry_eval.py: seeded random universes
(tuning/held-out split), silence controls, §5.5 metrics, break-it-on-purpose
mutation mode, baseline arm. Measured: gated 30/30 detection vs baseline
0/30 with 16 active leaks; 5/5 mutations caught; unit 394+7 skipped,
integration 147 green on real Postgres 16 + pgvector. Full report:
PROACTIVE-INQUIRY-REPORT.md. Also fixed 5 machine-local test dependencies
and a conftest Docker-skip. Branch collab/proactive-inquiry; merged with the Part 4 evalsuite pass
(their migration 024_external_llm_source keeps its number; mine renumbered
026/027) — both suites re-verified green on the merged tree.

## 2026-11-17 — goal system + research mode (closing the two deferred streams)

User called out that pass 1 deferred two of the document's central
streams despite the preamble's "implement even if wrong" instruction.
Both now shipped as real code:

- case_engine/goals.py + migration 021 (project_goals, goal_edges,
  goal_progress): the Evolving Project Model — 13 intent kinds, clarity
  levels 1-4 (Level-1 vague = valid state), origin as epistemic category
  with user-only promotion, supersede chains (never delete), 9 typed
  edge relations + dependency breadth, evidence-gated maturity ladder,
  intent profile (8 slots, open slots surfaced), GORE-lite decomposition
  (proposals only), honest reconcile (intentional_evolution requires a
  user-recorded chain — keyword evidence can never produce it).
- case_engine/research.py: STORM-lite perspective discovery (claim/evidence-
  mix-derived + always-on defaults, unexplored flagged), perspective-guided
  questions the evidence does NOT answer become real information gaps
  (dedup'd, capped, never auto-executed), tiered synthesis outline
  (established/contested/interpreted, citations kept, marginal-value
  signal reported not decided), one-call research_brief.
- 6 event types, 17 API routes, 2 CLI groups (ice goals / ice research);
  mechanism lab GOAP entry defer -> adapt; api_smoke extended over the
  goal + research lifecycles; fresh-DB verify chain fixed (apply_ice_
  migrations to the shared database; make_dsn now prefers a live
  DATABASE_URL over spinning a second pgserver).
- Environment was recycled (venv lost deps, /tmp wiped): reinstalled,
  re-initialized pgdata, re-ran everything from scratch.
- State: 288 passed + 5 skipped (was 274+5); verify_part2/3 PASS;
  benchmark honest+legacy reproduce the recorded numbers exactly; API
  smoke ALL PASS; download/GAP-ACCOUNTING.md written — the stream-by-
  stream honest status of the whole document and the ranked main
  concerns.

## 2026-11-16 (later) — post-delivery re-verification pass

The previous session was interrupted mid-work. Re-running the entire
verification chain from scratch (fresh venv; embedded Postgres + pgvector
rebuilt; suite, verify scripts, benchmark, API smoke all re-executed)
found and fixed what the interruption left behind:

- Benchmark fault-class metric was never wired into report(); every
  offline run crashed with KeyError after the expensive part finished.
  Added the aggregate + canonical REPORT_KEY_ORDER + crash-proof printer
  + drift-guard unit tests (tests/unit/test_benchmark_metrics.py).
- Fault-class accuracy was recorded as 0.6 in the self-eval/README — a
  number no run ever produced (it was decision correctness). Corrected to
  the reproducible 0.2 everywhere, with the correction documented.
- test_execute_action_transitions_to_completed was not hermetic: it
  passed only on a virgin DB and only the first time it ran (the RETRIEVE
  executor's cross-case fallback found the test's OWN leftovers from
  previous runs). Fixed with per-run unique tokens; the cross-case
  fallback is now pinned by its own test.
- The suite had no per-session DB isolation: sessions shared one database
  and never cleaned up (2000+ leftover cases); global-state tests flipped
  as pollution grew. conftest now creates a fresh database per session
  (dropped at exit). Pitfall found on the way: the fixture resolves
  inside db_pool's event loop, where asyncio.run() is illegal — admin
  statements run on a worker thread instead.
- The explore-ladder test's green was an accident (half-closed pool made
  the recency query throw -> "unknown" -> Rule 4 by chance). Rewritten
  with an explicit Rule 4 setup; Rule 3 (stale -> ABSTAIN) pinned by a
  new companion test.
- verify_all.sh added: one-shot chain (suite + verify scripts +
  benchmark + API smoke), restarts the embedded Postgres if the platform
  reaped it.

State after this pass: 274 tests green twice in a row on a warm server
still carrying 2066 legacy cases, verify_part2/3 rc=0, benchmark
honest+legacy rerun (numbers reproduce exactly), API smoke ALL PASS, zip
rebuilt, all four download/ artifacts refreshed.

## 2026-11-16 — Hari ICE "addition and improvements" pass

Implemented the improvements document end-to-end plus independently found
gaps; see CHANGES.md for the complete register. Highlights:

- Phase 0 harness fixes (conftest vector bootstrap; action.py get_case
  NameError — every debug-mode action generation was broken and invisible
  while integration tests were skipped).
- P0 benchmark rebuilt: no answer leakage, pair-matched contradictions,
  real decision correctness, calibration, first-ever real run
  (benchmark/results/).
- P1: all 10 action executors real; outcome semantics (no
  completed-on-empty); idempotent execution.
- P2: induction engine (QD archive, tournament, deterministic offline
  path, grounding links) + prediction records with Brier scoring.
- P3: true action-conditioned EIG + discriminating-test planner;
  compute_eig renamed uncertainty_priority_heuristic.
- P4: timeline reconstruction + causal layer (reviewed edges, ACH matrix,
  intervention queries).
- P5: 5 new endogenous sources + global candidates; workspace with
  portfolio allocation, refractory decay, observe-only.
- Audit corrections: counterfactual replay rebuilds inference; replay
  covers more event types; transactional event emission; 5-axis evidence
  credibility; source-aware quality caps; independence hardening; real
  explore ladder; prompt registry + LLM role routing + token ledger;
  consolidated-cycle bridge (ICE_CONSOLIDATED_CYCLE).
- Diagnostics: introspection (DFG process mining), trajectory
  (first-failure localization), memory diagnostics (encode/retrieve/reason).
- Adaptive plan manager (superseded-not-deleted) + mechanism lab seeded
  with the document's 16 donor mechanisms.
- 30 new integration tests (265 total green); verify_part2/verify_part3
  PASS offline; 85 API routes; CLI reasoning group.

Deviations from prior specs are all recorded in CHANGES.md (two legacy
tests updated to the new outcome/counterfactual contracts — they encoded
exactly the behaviors the improvements document mandated removing).

## 2026-12-07 (later) — centralisation + Hari synthesis pass

- Wrote `UNADDRESSED-IDEAS-AUDIT.md` (repo root): the full audit of
  every open idea across GAP-ACCOUNTING, CONSOLIDATION, PLAN (§5.0, A–G,
  backlog), ECOSYSTEM_VISION (§5–§8) and the Hari repo — 62 items, 9
  shipped this pass, each row citing its source doc and blocker.
- Migration 028 + `case_engine/knowledge.py`, `request_queue.py`,
  `drives.py`, `consolidation_laws.py`, `cost.py`: §5.0 items 1–5 (PG
  outcome ledger with the provenance chain, the one knowledge index with
  dedupe, the memory read path, the ONE request queue) and §5 G (the
  six drives incl. learning-progress-gated curiosity; the ecology
  transformation laws pattern→contradiction→curiosity→interest→
  investigation→lesson over ICE objects).
- Close-readiness checks (409 on close-with-blockers, force escape),
  deterministic prose synthesis (GAP §D), the per-case cost report with
  the cost-utility join (§2.5), briefing `known` section.
- 11 REST endpoints, 7 MCP tools, 4 CLI groups; 23 unit + 10
  integration tests; unit suite 445 passed / 12 skipped (7 sandbox-only
  failures verified pre-existing on the clean tree).
- Deliberately not wired: legacy `ice/psyche/`, `engine/volition_engine.py`,
  `engine/pursuits.py` (GAP §F ruling — ideas ported, code not).

## 2026-12-09 — merge with GitHub main (9c63b46), CI-0 ported, environment rebuilt

- Fetched GitHub main: `09cd031` (squashed synthesis of my 5897296..3a12e2d phases,
  opt-in toggles) + `c95548e` + `9c63b46` (atlas hub labels, imports, verified-
  status docs). Local line preserved at `archive/local-2026-12-08` (phases +
  CI-0). New line = their synthesis + CI-0 cherry-picked (CHANGES.md union:
  CI-0 / Synthesized / my Epistemology section, in that order).
- Verified the auto-merged hunks semantically (commonsense KS `uses_llm=True`,
  proactive_inquiry KS + anti-stacking, `search_code(query, repo, limit)` off the
  event loop with visible `verify_attempted/verify_unavailable` counts,
  self-exam on the shared ledger, conftest 033).
- Environment (recycled): rebuilt — pgserver on `/home/z/my-project/.pgdata`
  (persistent), three standing DBs migrated via `scripts/ice_migrate.py`
  (mirrors conftest lists); `pip install -e ice/`.
- **Plan §4.4 open issue closed:** the "3 pre-existing discovery-DPP failures"
  were the missing editable install (serendipity package), NOT logic. With
  `pip install -e .` all three pass. 568 unit + 7 skip / 224 integration + 1
  skip / 12 stress — zero failures on the merged tree.
- Found + fixed a test-hygiene issue along the way: two test_autopilot tests
  call `get_pool()` against the standing DATABASE_URL DB without the db
  fixture — they only pass when that DB carries the schema (why they were
  "green" before). Standing DBs are now migrated; noted as a known wart.

## 2026-12-09 (later) — CI-1, CI-2, CI-3(partial): the collaborator programme, first full day

The CI programme (docs/plan/COLLABORATIVE_INTELLIGENCE_PLAN.md) executed
from CI-0 through CI-3-partial in one day, on top of the GitHub merge:

- **CI-1A** (8c32299): epistemic opportunities record (migration 034 +
  `case_engine/opportunity.py`): the single noticing store — observer
  `consumed` is real (was a hardcoded 0), the workspace attention pass
  consumes open noticings, the Atlas `questioned_but_unlinked` dead rule
  fixed (goal-links vs question-links) with regression tests.
- **CI-1B** (12ded46): standing interests — no new store (interests are
  global knowledge cards): read-paths only. Drives curiosity multiplier
  (bounded 1.4x), recall same-topic boost, briefing standing-interests
  line.
- **CI-1C** (12ded46): the five audit-found orphans wired: consolidate KS
  (the ecology chain's first in-loop caller), verify_integrity KS (tamper
  evidence in the loop), diagnose eats the flow report + memory decision
  table and re-enters the loop, guide_engine -> self-exam (the
  socratic_guide angle: LLM doubts, RepoIntel grading, one reward signal).
  The mechanism map: ZERO orphans for the first time in the project's
  history; KNOWN_ORPHANS emptied on purpose, as promised.
- **CI-2** (c4a8e8a): the generative observer — the heart. Nine
  perspectives DPP-sampled with a refractory, standing interests steering
  relevance; the open prompt (generative_observer v1); the referee rule
  (RepoIntel grades every hint — grounded carries file:line, speculative
  carries its discriminating test); the triage ladder enforced;
  human_decision items born needs_human; silence recorded, volume never
  rewarded. Offline tests: +5. Live credentialed pass: see
  benchmark/results/ci2_live_*.json (first run with real LLM credentials
  in the project's history — p50 per pass recorded there).
- **CI-3 partial** (0c263c4): consult reads the f2f goal-ranked findings
  FIRST (degradation cascade kept); consume_feed KS — the versioned event
  feed consumed with a cursor persisted across steps, every missed event
  a noticing, replays deduped. The full analyze_need evidence bundle is
  designed, NOT built — honest status.
- LLM wiring: the NVIDIA_NIM key slots into the existing chain (a direct
  nvidia_nim/nemotron-3-ultra-550b slot added before its openrouter
  mirror). Smoke: JSON correct, p50 3.4s on the 550B.
- Environment note for future sessions: pgserver data persists at
  /home/z/my-project/.pgdata (scripts/pg_up.py is idempotent); standing
  DBs need migrations (scripts/ice_migrate.py); the editable install is
  REQUIRED (`pip install -e ice/`) or discovery-DPP degrades — that was
  the "3 pre-existing failures" all along (plan §4.4 closed).

### CI-2 live pass — the numbers (benchmark/results/ci2_live_20261208T202732Z.json)

- Fresh full index of ICE's own repo: 697 files, 1269 findings, graph
  5486 nodes — 3854.6s (the semantic embedding phase dominates on CPU;
  re-index is incremental and fast after this).
- 3 passes, 3 DIFFERENT perspectives (cognitive architecture reviewer ->
  future maintainer -> ordinary user — the refractory works): 13
  noticings admitted, p50 27.2s per pass, attention sees 10 of 13.
- All 13 honestly SPECULATIVE (grounded=0): every observation was an
  absence or a meta-claim, so no positive code evidence exists to attach
  — each carries its discriminating test instead. Two independent
  perspectives converged on the same gap ("no standing interests defined
  despite the goal") — a cross-perspective confirmation signal is a CI-6
  candidate (currently they land as separate rows).
- The best catch: a meta-observation — "the open noticings are
  meta-noticings about the project's own gaps rather than domain-level;
  the noticing pipeline has no domain input sources." The observer
  critiquing its own output, unprompted.
- Honest limits: the f2f feed's transport is HTTP-only, so the in-process
  dogfood recorded ledger rows but did not page them (ok=false in the
  step log); the full-stack HTTP dogfood remains the exercise for that
  path. The referee cannot yet ground an ABSENCE (confirmed-absent-
  within-scope) — that is analyze_need's job (CI-3, designed not built).

### E0 with credentials — honest status

Launched (5-case practice set, all arms, live chain: the first credentialed
E0 in the project's history). At packaging time it had not completed —
each case x arm runs the full pipeline through the live model chain, and
the fresh index + judge paths add up. It stays an open measurement: rerun
with
  DATABASE_URL=...ice_eval NVIDIA_NIM_API_KEY=... python -m benchmark.e0_head_to_head
The standing comparison remains the offline E0 (arm_c_full_ice 1.00/1.00
matching arm_a_model_alone, default toggles) — "matching" is the honest
word there, not "beating"; the credentialed rerun is what can change it.

## 2026-12-09 (audit session) — accounting pass, mode normalization, plan sync

- Full audit of the user's prompt list against the real git state (the
  handoff summary was written mid-session and predated CI-1..CI-3; this
  pass reconciled the record — see the accounting reply).
- Normalized 708 file-mode changes (644->755, sandbox artifact, 0 content
  changes) in BOTH repos to match committed trees; core.fileMode false set
  as belt-and-braces. Working trees clean in both.
- COLLABORATIVE_INTELLIGENCE_PLAN.md synced to reality: §4 items 1+4
  closed (key resolved; discovery-DPP was the editable install), §5
  decision points 1+4 resolved, §7 phase table updated to the true
  CI-0..CI-3-partial state.
- Key stored OUTSIDE both repos (never in zips): .secrets/ at workspace
  root; runs source it explicitly.
- Zips rebuilt with normalized modes.

## 2026-12-09 (CI-PG) — problemogenesis, the persistent runtime, and the collaborator registry

The user's challenge: "the main problem itself is bringing up or creating
unresolved things, not continuing ones written manually" + "are you an
acknowledging machine or a collaborator?" CI-2's observer was the first
instance; CI-PG makes question-generation a standing capability with its
own runtime. Plan section: COLLABORATIVE_INTELLIGENCE_PLAN.md §CI-PG.

- Migration 035: opportunity lifecycle columns (generator, pressure,
  competing, challenged_at) + pg_generator_stats (the bandit's arms) +
  pg_runtime_state (the runtime's ONLY owned store).
- `case_engine/problemogenesis.py`: SEVEN generators — G1 model
  discrepancy (mechanism-map orphans + stalled goals), G2 learning
  progress (worst-calibrated predictions, digit-stripped topics), G3
  property questions (RepoIntel findings), G4 counterfactuals
  (state-filled, tick-rotated), G5 external opportunities (unused donor
  mechanisms vs knowledge cards), G6 open exploration (unrelated
  mechanism pairs), G7 the CI-2 observer as a scheduled arm. Guardrails:
  originality gate (resolved digests suppress regeneration 30d),
  question-debt bankruptcy (14d untested → dismissed WITH lesson),
  UCB bandit on adjudication yield (confirmed 1.0 / needs_human 0.7 /
  falsified 0.4 / dismissed 0.0 — volume never rewarded).
- `case_engine/cognitive_runtime.py`: the persistent tick. Pressure from
  the project's own condition (question aging, contradiction backlog,
  neglected goals, stale model, feed backlog, risk backlog) → routing
  picks the KIND of cognition with a recorded reason → actor runs in
  budget → cadence adapts (×1.5 backoff to 6h / ÷2 forward to 60s;
  silence is signal). `--once` / `--pressure` / `--watch`
  (ICE_RUNTIME=1-armed). Holds are recorded decisions too.
- `case_engine/collaborators.py`: the registry of minds — repointel
  (forensic), llm_chain (reasoning), research_library, coding_agent
  (honestly UNBOUND). route_need scores applicability with RECORDED
  reasons; extensibility by registration, not code changes.
- `case_engine/need_analysis.py`: investigate_technical_question —
  Watson's evidence bundle: routing trace, file:line evidence, grounded
  ABSENCES (absent-within-scope with coverage — the CI-2 referee's
  missing capability), discriminating test, visible degradation. CI-3
  completed.
- opportunity.py: lifecycle extended (attach_challenge, terminal_digests,
  oldest-first adjudication order, resolve feeds the bandit at the single
  choke point). autopilot: +2 KS (problemogenesis, adjudicate).
  mechanism_map: 6 new declarations, ZERO orphans preserved.
- Environment (recycled again): pgdata recovered (permissions + transient
  dirs), venv rebuilt --no-deps + streamlit/CPU-torch/sentence-transformers
  restored (3.2G of dead CUDA libs removed), conftest google-stub fixed
  (it clobbered the real google namespace package when protobuf present —
  latent bug, now attaches instead of replacing).
- Found + fixed during this pass: `is_available` is a property — two new
  call sites used method style (caught by inspection, tests' fakes had
  masked it; fakes now property-style).
- Tests: 609 unit + 7 skip / 227 integration + 1 skip / 12 stress / 50
  serendipity — zero failures. 25 new CI-PG tests.
- Credentialed E2E (ice_cognitive, the CI-2 index, NVIDIA key): all 7
  generators ran; G4 admitted 2 counterfactuals, G6 admitted 1 pair; the
  G7 observer (live, credentialed) critiqued the G6 candidate itself
  ("diagnose × observe_architecture implies a meta-cognitive capability")
  and caught the empty-Atlas-vs-open-noticings discrepancy; the tick
  routed to observe_architecture on stale_model=0.50 (correct: unknown
  atlas), ran it, recorded atlas_stale=False. The system questioning its
  own generated questions is the behavior the user asked for.
- Honest gaps: the reasoning collaborator is routed+health-checked but
  not yet CALLED inside the bundle (offline bundle stays deterministic;
  the live arm is next); generator bandit arms are cold (first yield
  numbers need weeks of adjudication); coding_agent slot unbound by
  design until one is registered.

## 2026-12-09 (later) — CI-PG pass 2: close the declared gaps, evaluate before building

User's instruction: check the existing work first, do not rebuild from
scratch, evaluate it; then a second chance to catch under-utilized ideas,
wiring misses, and shortcuts. Evaluation result, then the four builds.

- EVALUATION of e414e42 (the CI-PG commit): full suites re-run after the
  sandbox recycle repaired (pgdata recovered — permissions + 11 missing
  PG16 runtime dirs recreated, empty-at-shutdown only, all data dirs
  intact; venv rebuilt: asyncpg/streamlit/CPU-torch/sentence-transformers
  + BGE model, rank_bm25/vulture/radon/tree-sitter for RepoIntel).
  Both repos fully green on the committed tree — zero real defects in
  the prior session's work; every "failure" was environmental.
- Gap matrix vs the consolidated review (PDF, read in full — 6,590
  lines): observer's 9 perspectives, E0 ablation harness, Atlas
  hierarchy, epistemic-opportunity lifecycle all confirmed BUILT; the
  real gaps were (a) the reasoning arm never called, (b) the
  capability-completeness map, (c) no convergence detection, (d) no
  per-tick cost surface. All four built this pass:
- (a) need_analysis.py reasoning arm: llm_chain CALLED when healthy,
  reasons only over grounded evidence/absence-scope, citations filtered
  to the grounded file set, disagreement discounts confidence visibly
  and never overwrites the deterministic verdict. 5 new tests.
- (b) capability_map.py: derived completeness view over 55 mechanism
  declarations (implemented/connected/tested/runtime_observed/verified/
  missing, each citing its source); atlas carries the summary;
  observe_architecture actor runs the audit — gaps file as candidates
  (origin capability_map, capped 5/run). 7 new tests.
- (c) problemogenesis convergence: cross-generator match (digest or
  stemmed Jaccard >= 0.6) REINFORCES (sig +0.15 cap 0.95, convergence
  evidence entry) instead of re-recording; same-generator re-noticing
  stays suppressed (echo guard). 3 new tests + reinforce_opportunity
  in opportunity.py.
- (d) cognitive_runtime: llm ledger snapshotted around each actor —
  llm_cost {calls, tokens_in, tokens_out} in tick result + persisted
  state. 1 new test.
- RepoIntel re-index of the ICE working tree (fresh forensic evidence:
  the old index predated the CI-PG commit); hybrid search served live
  via the FastAPI endpoint; benchmark/live_combined_run.py runs each
  capability independently then combined. Live results (ice_cognitive,
  NVIDIA NIM): need_analysis 24.8s — the reasoning arm DISAGREED with
  the deterministic "supported" verdict (evidence rows were
  finding-chunks with None symbols) and named the exact symbols to
  check — visible discount, both minds on the record; observer 5/5
  grounded noticings (incl. "no explicit curiosity-driven exploration
  loop"); 4 combined ticks honest-adjudicate; 3 LLM calls total.
- Suites: 625 unit + 7 skip / 227 integration + 1 skip / 12 stress /
  50 serendipity — zero failures. RepoIntel untouched this pass (229 +
  3 skip, verified green). Local commit only, not pushed.
