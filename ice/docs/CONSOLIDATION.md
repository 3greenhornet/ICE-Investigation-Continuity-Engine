# CONSOLIDATION.md — the consolidation programme, executed

Date: 2026-12-07. Owner: this pass (docs-implementation + evaluation-suite).
Source of the order: `GAP-ACCOUNTING.md` §H — "The document's final
consolidation programme — NOT EXECUTED … consolidate all material → full
implementation audit → complete the six missing architecture sections
(identity/ownership, temporal/lifecycle, trust/security, reliability/
recovery, resource economics, capability evaluation) → capability/
dependency matrix → dependency-ordered roadmap; then the 12-dimension
gap analysis." That programme is what this document is. It is a DOC
deliverable — no code changes came from it; the code changes of the same
pass are in CHANGES.md.

Method and honesty rules:
- Every status row cites where its evidence lives (module, test, result
  file). Nothing is claimed that a file does not back.
- The source PDF (`upload/hari ICE revamp implementation.pdf`) is NOT in
  this repository; where its exact wording is unknown, this document
  says so and marks reconstructions explicitly.
- "Current" means commit `eecb1ec` plus this pass's changes (semantic
  grounding, temporal-gate abstention, calibrated LLM weight,
  EXTERNAL_LLM source type, proposed-edge events, goal-reconcile
  semantic layer, thread↔action semantic matching, judge 3-class
  verdict, and the `evalsuite/` evaluation package).

---

## 1. Implementation audit — the capability inventory

Status legend: **WORKS** = implemented and measured (numbers or tests);
**UNMEASURED** = implemented, no quality number yet; **PARTIAL** = part
of the documented contract; **DEFERRED** = documented in the mechanism
lab, not coded.

### 1.1 State and event plane

| Capability | Module | Status | Evidence |
|---|---|---|---|
| Case lifecycle + typed cases (debug/research/explore) | `case_engine/case.py` | WORKS | `tests/integration/test_case_crud.py` (10) |
| Evidence ingestion boundary + provenance/lineage | `case_engine/evidence.py` | WORKS | `test_evidence_ingestion.py` (14) |
| External-LLM analysis filing (own source type since this pass) | `evidence.py::ingest_external_analysis` | WORKS | migration 024; tests above |
| Duplicate clustering (pgvector cosine ≥ 0.95) | `evidence.py` | WORKS | `test_evidence_ingestion.py` dup tests |
| Evidence quality floors + 5-axis credibility caps | `evidence.py`, `hypothesis.py` | WORKS | tests + CHANGES 2026-11-16 |
| Claim extraction (LLM + deterministic + table rows) | `claim.py` | WORKS (LLM path: card 2026-12-02, fact recall 1.0) | `card_pipeline_*.json` |
| Claim lifecycle (ACTIVE/SUPERSEDED/RETRACTED) | `claim.py::set_claim_status` | WORKS | tests + CHANGES 2026-11-28 |
| Hypothesis versioning + confidence recompute | `hypothesis.py` | WORKS | `test_hypothesis_versioning.py` (13) |
| Induction (generate→diversify→critique→tournament) | `induction.py` | WORKS w/ LLM (card: top-1 4/5, top-3 5/5); offline floor weak (0.0) | `card_pipeline_*.json`, `offline_*.json` |
| Induction grounding links | `induction.py` | WORKS — semantic since this pass | `test_induction_grounding.py` |
| Contradiction detection + scope/temporal gates | `contradiction.py` | WORKS (judge F1 0.892 layer 1; end-to-end planted 3/5, FP 16) | `card_contradiction_*.json`, `card_pipeline_20261204T095138.json` |
| Relative-time abstention (FP class 2) | `contradiction.py` | WORKS — this pass | `test_contradiction_temporal.py` |
| NLI proposal + review (events since this pass) | `nli.py`, `claim.py` | WORKS | `test_proposed_edge_events.py` |
| Information gaps + priority | `information_gap.py` | WORKS | unit tests |
| Threads + debt | `investigation_thread.py` | WORKS | `test_investigation_thread_debt.py` |
| Evidence graph | `evidence_graph.py` | WORKS | integration tests |
| Event sourcing + replay/counterfactual | `__init__._emit_event`, `replay.py` | WORKS | `test_replay.py`, `test_event_seq_concurrency.py` |

### 1.2 Decision and control plane

| Capability | Module | Status | Evidence |
|---|---|---|---|
| Investigation cycle + case-type ladders | `cycle.py` | WORKS | `test_investigation_cycle.py` |
| Next-best-action (EIG, impact, debt bonus) | `next_best_action.py` | WORKS — thread match semantic since this pass | `test_next_best_action_formula.py`, `test_thread_action_matching.py` |
| 10 action executors + outcome vocabulary | `action.py` | WORKS | `test_action_lifecycle.py`, `test_reasoning_loop.py` |
| Autonomy dial (0–10) + approval classes | `action.py`, env | WORKS | `card_sweep_20261203T142529Z.json` |
| Falsification loop | `falsification.py` | WORKS (context-fixed 2026-12-04) | `test_falsification_context.py` |
| Causal edges + ACH | `causal.py` | WORKS (reviewed-only) | tests |
| Predictions + Brier/calibration | `predictions.py` | WORKS | tests + card |
| Decisions with recorded reasons | `decision.py` | WORKS | `test_decision_rules.py` |
| Introspection/trajectory/diagnostics | `introspection.py`, `trajectory.py`, `diagnostics.py` | WORKS (mechanism-level) | tests; quality UNMEASURED |
| Workspace attention portfolio | `workspace.py`, `endogenous.py` | WORKS (mechanism) | tests; quality UNMEASURED |
| Autopilot (Hearsay-II blackboard, Thompson scheduler) | `autopilot.py` | WORKS (2 live cases, 0→78 claims) | CHANGES 2026-12-02 |
| Two-pathway bridge (legacy vs consolidated cycle) | `cycle.py`, `generate.py` | PARTIAL — bridge default-off, drift risk documented | CHANGES 2026-11-16 |

### 1.3 Intent, research, cross-domain plane

| Capability | Module | Status | Evidence |
|---|---|---|---|
| Goal system (13 kinds, clarity, origins, supersede, maturity) | `goals.py` | WORKS | `test_goals.py` |
| Reconciliation (intent vs evidence) | `goals.py::reconcile_goals` | PARTIAL→IMPROVED — semantic layer this pass; LLM critique still not wired | `test_goals.py` drift tests |
| GORE-lite decomposition | `goals.py` | PARTIAL (deterministic, proposals only) | tests |
| Goal↔code maturity sync (RepoIntel) | `repointel_client.py`, `goals.py` | WORKS (needs RepoIntel DB) | tests |
| Research mode (perspectives→questions→gaps→outline) | `research.py` | WORKS (lite) | tests |
| Prose synthesis generation | — | DEFERRED (outline only) | GAP-ACCOUNTING §D |
| Web research (keyless search + filter) | `web_research.py` | WORKS | `test_web_research_routing.py` |
| Cross-domain discovery (OpenAlex + Thompson×DPP + lanes) | `discovery.py`, `serendipity-engine` | WORKS (diversity 0.96 vs 0.20; CPR recall@10 0.29) | `benchmark/cpr_eval_*.json` |
| Structural fingerprints | `fingerprint.py` | PARTIAL (TF-IDF noisy — documented) | CHANGES 2026-11-28 |
| Mechanism lab | `mechanism_lab.py` | WORKS | tests |
| Search routing (semantic router) | `router.py` | WORKS (15/16 vs 9/16) | `benchmark/router_eval.py` |
| Code understanding / pedagogy | `code_understanding.py`, `pedagogy.py` | WORKS (LLM) / Socratic fallback | tests |

### 1.4 Projection and operations plane

| Capability | Module | Status | Evidence |
|---|---|---|---|
| REST API (135 routes) | `app/` | WORKS | `api_smoke.py` ALL PASS |
| MCP server (91 tools, stdio) | `app/mcp/` | WORKS (startup fixed 2026-12-04) | `test_mcp_server.py` |
| CLI | `cli/cli.py` | WORKS | smoke |
| Streamlit UI | `ui/` | WORKS | `test_streamlit_ui.py` |
| LLM fallback chain + per-provider bulkheads | `llm.py` | WORKS | `test_llm_bulkhead.py` |
| LLM ledger (tokens/latency/cost) | migration 020 | WORKS | card uses it for model attribution |
| Offline deterministic floor (no keys) | throughout | WORKS as a floor (top-1 0.0–0.2; REPORT_CARD: "close to blind without LLM") | `offline_*.json` |
| Eval suite (property/metamorphic/dynamic) | `evalsuite/` | NEW this pass | `evalsuite/results/` |

**The audit's headline, unchanged from the report card:** the harness
works everywhere; the remaining unknowns are *quality* numbers for
falsification/predictions/gaps/decisions/goals/research (card rows
"Unknown"), the LLM path's dependence on provider capacity, and the
offline floor's weakness.

---

## 2. The six architecture sections

### 2.1 Identity and ownership

**What exists.** Agents are typed, not named: `sources.source_type`
(HUMAN, DOCUMENT, URL, TOOL, DATABASE, LOG_FILE, CODE_REPO, and — this
pass — EXTERNAL_LLM), `evidence.source_llm` for the producing model,
`hypotheses.origin` (user / external_llm / ice_generated /
source_material), goal origins (developer_statement /
developer_confirmed / ice_inference / ice_proposal / repo_observation)
with user-only promotion, and provenance on every autopilot action
(provenance added to endogenous actions 2026-12-04). PROV mapping:
`docs/PROV.md`. Ownership of mutation: only `case_engine` writes state;
the projection plane never does (four-plane rule 1; the proposed-edge
accept/reject moved back inside case_engine this pass).

**Gaps.**
1. No person identity model: one implicit operator. Shared-team use
   ("who approved this action?") is a `metadata` string at best.
2. Cross-case personal memory has no owner identity to key on (the
   personal-cognitive layer, GAP §G — foundations only).
3. Model identity is a free string (`source_llm`), not a registry;
   version drift ("gpt-4o" means two different models a year apart) is
   invisible to the calibration module keyed on that string.
4. RepoIntel is an agent with its own identity, but its events arrive
   over an unauthenticated webhook (trust section).

### 2.2 Temporal and lifecycle

**What exists.** Every mutation is a sequenced event (advisory-locked
`event_seq`); hypothesis versions are immutable with `cause_event_id`;
evidence/claims/goals supersede rather than delete; claims carry
`valid_from`/`valid_until` (table rows = point measurements); the
temporal gate separates provably-disjoint ranges and — this pass —
ABSTAINS on unresolved relative times ("after the rollback") vs point
measurements; predictions are recorded before resolution (Brier-scored);
threads carry debt/age; workspace items have refractory decay; the
autopilot sleeps mechanisms until the case changes.

**Gaps.**
1. Evidence has `observed_at` and ingestion time, but no bitemporal
   *valid time* dimension: an observation "true last Tuesday" ingested
   today keeps no valid-time window at the evidence level (claims have
   it, evidence does not).
2. Relative time references are detected only as an abstention at the
   contradiction gate; nothing resolves them (no link from "after the
   rollback" to the rollback's event time, when it exists in the case).
3. No retention/archival policy: case_events grow forever; the
   append-only timeline is the point, but compaction/summarization of
   old events is unbuilt.
4. Case closure is a status flip; no "closed case" lifecycle checks
   (pending actions, unresolved gaps) are enforced at close time.

### 2.3 Trust and security

**What exists.** The Autonomy Dial gates side effects (0–10; external
side effects always need human approval); action approval classes
(EXTERNAL_SIDE_EFFECT / REVERSIBLE / READ_ONLY); evidence weights
self-confirmation guard (ICE's own inference weighs 0.0; external LLM
0.4 placeholder → calibrated this pass from resolved outcomes with
Bayesian shrinkage); credibility caps by source format; NLI proposals
pending human accept/reject (with events this pass); guarded file
access (path traversal, drive letters, UNC, symlink escapes, secret
files, 2000-line cap); STERILE_MODE quarantines legacy substrate
contamination; prompt registry versioned; benchmark prompt-leakage
guard test.

**Gaps.**
1. The API itself has no authentication or multi-user model — the trust
   model is "whoever can reach the port owns the case".
2. Prompt-injection via ingested evidence is not modeled: a hostile
   page ingested by web research flows into LLM prompts unfiltered.
3. LLM-judged steps trust provider isolation (detector/judge disjoint
   pools) but nothing cryptographic; the SPOT_CHECK protocol is the
   human backstop and its verdicts are still unconfirmed.
4. No audit signature on events: the timeline is mutable by direct DB
   access; tamper-evidence (hash chaining of case_events) is absent.

### 2.4 Reliability and recovery

**What exists.** Per-provider circuit breakers (one breaker per provider,
dead keys quarantined 1 h, rate-limits wait for the hinted reset);
deterministic fallback twins for every LLM stage (induction critique/
tournament degrade, claim/contradiction extraction offline paths);
readiness "degraded" start without a DB; event-sourced replay;
idempotent re-execution of actions; idempotent migrations with a history
table; advisory locks prevent event-sequence races (tested at 25
concurrent writers); atomic file writes with Windows retry; MCP server
recovers noisy-stdout; RepoIntel's side has a circuit breaker + durable
outbox toward ICE; the webhook returns 503 to signal retry.

**Gaps.**
1. Durable execution (DBOS/Temporal, P7) remains deferred by design:
   a crash mid-cycle loses in-flight work (state is consistent — events
   commit with their mutations — but a half-finished cycle restarts from
   the top).
2. ICE's own writes have no transactional outbox: the RepoIntel→ICE
   direction queues; ICE→RepoIntel calls do not.
3. Replay covers most event types but not literally all (CHANGES
   2026-11-16 register; the register is long-closed for the listed
   types, new types since are covered — but replay is not a
   round-trip test in CI).
4. No chaos/failure-injection tests for the LLM chain (the bulkhead
   tests cover unit-level behavior, not a mid-run provider loss).

### 2.5 Resource economics

**What exists.** The LLM ledger records tokens/latency/model per call;
`ICE_AUTOPILOT_LLM_BUDGET` caps calls per UTC day; the NLI prefilter
removed 95% of judge calls (57.6→15.8/case) at layer 2; table evidence
is parsed without any LLM; local embeddings are free (bge-base, CPU);
induction batches fingerprints; `ICE_LLM_MAX_TOKENS` caps reserved
tokens; the fallback chain uses free models first, rotated against
RepoIntel's chain; the cost of exploration is bounded (DPP pool caps,
lane shares); the report card counts LLM calls per mechanism per case.

**Gaps.**
1. No monetary cost model: the ledger has tokens, not dollars; per-case
   spend is computable but not surfaced (a `cost_report` route/UI does
   not exist).
2. Embedding compute is unbudgeted (local CPU is free in money but not
   in latency; the semantic grounding adds ~1 s per induction call,
   measured this pass).
3. No cost-utility curve per mechanism: which mechanisms return the
   most evidence-yield per call (the card's per-action yield is a
   start, only for the benchmark cases).
4. Storage growth (events, ledger) has no quota or compaction.

### 2.6 Capability evaluation

**What exists.** No-leakage benchmark (5 cases, honest + legacy modes);
the mechanism report card (layer 1 correct-inputs, layer 2 real-upstream
— with disjoint detector/judge pools and a leakage guard test); CPR-eval
(80 queries); router eval (16 held-out); discovery live (8 cases); the
NLI MNLI pair set (80 human-labelled); the SPOT_CHECK protocol for
judge reliability; contract tests on the RepoIntel side; the suite
(381 unit + 132 integration passing at this pass's start); and — this
pass — `evalsuite/`: property-based invariants, metamorphic relations,
dynamically generated scenarios with planted ground truth, statistical
comparison against random/majority/lexical baselines with permutation
tests, and regression gates against the recorded offline baselines.

**Gaps.** (unchanged from the report card's honest list, now with
owners): the 5-case benchmark is small (evalsuite generates scenarios,
but they are synthetic); no external public dataset has been run
(RCAEval 735 cases — the evalsuite reserves the slot and refuses to
fabricate numbers); the semantic judge's own reliability awaits the
human spot check; the LLM quality path has never run to completion in
a credentialed environment (all card runs hit free-tier capacity).

---

## 3. Capability / dependency matrix

Read as: a capability DEPENDS ON the capabilities above it that feed it.
"Evaluated by" names the measuring instrument (the evalsuite's standards
comparison targets these). X = shipped this pass.

| # | Capability | Depends on | Evaluated by | Status |
|---|---|---|---|---|
| 1 | Postgres state + events | pgvector, advisory locks | unit/integration, event-seq concurrency | WORKS |
| 2 | Evidence ingestion + provenance | 1 | tests, evalsuite replay property | WORKS |
| 3 | Claim extraction (LLM/det/table) | 2 | card layer 2 (fact recall 1.0) | WORKS |
| 4 | Induction candidates | 3 | card (top-1 4/5 w/ LLM) | WORKS |
| 5 | Induction grounding links | 3, 4 + local embedder | **X** evalsuite calibration + property tests | WORKS (semantic) |
| 6 | Confidence recompute | 5, calibration weights | evalsuite counterfactual monotonicity | WORKS |
| 7 | LLM weight calibration | 6 + resolved outcomes | **X** test_calibration (unit+integration) | WORKS (new) |
| 8 | Contradiction candidates | 3 (scope+time gates) | card layer 2 (planted 3/5) | WORKS |
| 9 | Relative-time abstention | 8 | **X** unit tests | WORKS (new) |
| 10 | NLI judge + proposals | 8 + transformers | MNLI F1 0.892 (layer 1) | WORKS |
| 11 | Proposal review events | 10 | **X** test_proposed_edge_events | WORKS (new) |
| 12 | Cycle + decision ladders | 6, 8, 12 | benchmark decision correctness | WORKS |
| 13 | Next-best-action ranking | 12 + thread debt | formula tests + **X** thread-match tests | WORKS |
| 14 | Action executors (10) | 13 + autonomy dial | outcome vocabulary tests, card_loop 7/7 | WORKS |
| 15 | Falsification | 14 | context tests (2026-12-04); quality UNMEASURED | WORKS/unknown quality |
| 16 | Predictions + Brier | 6 | tests; quality UNMEASURED | WORKS/unknown |
| 17 | Goals (intent graph) | 2 | test_goals | WORKS |
| 18 | Goal reconcile | 17 + embedder | **X** drift tests | PARTIAL→improved |
| 19 | Goal↔code maturity | 17 + RepoIntel | tests (need RepoIntel) | WORKS |
| 20 | Research mode | 17, 8 | tests; quality UNMEASURED | WORKS (lite) |
| 21 | Web research | 14 | routing tests | WORKS |
| 22 | Cross-domain discovery | 21 + OpenAlex + serendipity | CPR-eval 0.29@10, diversity 0.96 | WORKS |
| 23 | Search routing | local embedder | router_eval 15/16 | WORKS |
| 24 | Autopilot | 3–22 (all mechanisms) | live run 2026-12-02; card_loop, card_sweep | WORKS |
| 25 | Evaluation suite | 1–24 (measures them) | **X** self-gating runner | NEW |
| 26 | Personal cognitive layer | 17, 24 + identity model | — | DEFERRED (GAP §G) |
| 27 | RepoIntel live feed (P6) | 2 + RepoIntel contract | — | DEFERRED (GAP §E) |
| 28 | Durable execution (P7) | 1 | — | DEFERRED by design |

**Cycles (deliberate):** 6 (confidence) ↔ 7 (calibration consumes
resolved outcomes produced by 6); 24 (autopilot) drives 3–22 and is
rewarded by their outcomes; 25 measures everything, including itself
(self-check: the generator's planted ground truth is verified by
round-trip assertions before any engine call — see `evalsuite/generator.py`).

---

## 4. Dependency-ordered roadmap

Ordered by the matrix above: what unblocks the most downstream quality
knowledge first. Items 1–2 are this pass; the rest is the next phase's
queue with its dependency stated.

1. **DONE (this pass): semantic grounding + calibration + evalsuite** —
   the calibration instrument now exists, so any later quality change
   can be *proven* rather than argued.
2. **DONE (this pass): the consolidation document** (this file) — the
   imaginary-system risk GAP-ACCOUNTING flagged is closed.
3. **Live credentialed card run** (depends: 1 provider with quota).
   The LLM quality path has never completed; every "Works" row with an
   LLM number came from free-tier capacity. One full `card_pipeline`
   run on a paid tier would settle the capacity confound.
4. **Human spot check of judge verdicts** (depends: a human; the sheet
   generator + kappa calculator ship in `evalsuite/spotcheck.py`).
   Without it, every semantic-judge number carries an asterisk.
5. **External validation on RCAEval** (depends: 3, dataset access).
   The 5-case benchmark and evalsuite's generated scenarios are
   synthetic; RCAEval's 735 incident cases are the public standard for
   root-cause analysis. The evalsuite reserves the comparison slot.
6. **Retire the legacy pathway** (depends: consolidated-cycle flag ON
   for one release). `ICE_CONSOLIDATED_CYCLE` bridges `generate.py` to
   the shared cycle but is default-off; drift risk remains until the
   legacy stages are deleted behind the flag.
7. **RepoIntel provider contract, P6** (depends: RepoIntel side). The
   versioned event feed (RepositoryFilesChanged, SymbolGraphChanged,
   FindingUpdated) + impact analysis — the "unfinished projects"
   companion stream.
8. **Bitemporal evidence + relative-time resolution** (depends: schema
   change appetite). Give evidence a valid-time window and link
   relative references to case events; the abstention becomes a
   resolution.
9. **Cost model + per-case spend surface** (depends: ledger, done).
   A `cost_report` route + UI panel; then cost-utility per mechanism.
10. **Personal cognitive layer** (depends: identity model §2.1).
    Cross-case memory, preference/metapreference records — GAP §G.
11. **Durable execution, P7** (depends: 6 stable). Only after the cycle
    surface stops moving.

---

## 5. The 12-dimension gap analysis

The source document names twelve; the repository carries four of their
names (GAP-ACCOUNTING §H: "developmental, dynamical, ecological,
evolutionary…"). **Honesty note:** the other eight are RECONSTRUCTED
here from the consolidation programme's intent and the repo's own
concerns; they are marked [R]. If the source PDF's exact list differs,
this section should be re-cut to it — the analysis beneath each heading
is grounded regardless.

| # | Dimension | Question | ICE today | Gap |
|---|---|---|---|---|
| 1 | Developmental | Does the system grow its own capabilities through use? | Mechanism lab records donor transfers; field bandit + autopilot learn *parameters*, not capabilities | No mechanism turns its own failure analysis (introspection) into new code or prompts |
| 2 | Dynamical | Does it behave differently under load/stress/time? | Refractory decay, thread debt, refractory periods, staleness factors | No dynamical *model* of the case; behavior is rule-by-rule |
| 3 | Ecological | Does it fit its environment (other tools, users)? | RepoIntel, MCP, web, research-library integrations | One-user assumption; no team ecology; webhook unauthenticated |
| 4 | Evolutionary | Are variants generated, selected, retained? | Induction = generate/select (QD archive, tournament); events = retention | Selection pressure is benchmark-driven, not environment-driven; no A/B of mechanisms in production |
| 5 | [R] Epistemic | Is what is known/believed/unknown explicit? | Evidence/claims/hypotheses/gaps/contradictions typed; confidence bounded; provenance everywhere; calibration measured | Calibration floor poor offline; LLM path unproven live |
| 6 | [R] Identity | Is the self model coherent? | Autonomy dial, self-examination (`self_exam.py`), memory diagnostics | Cross-case personal identity absent (§2.1) |
| 7 | [R] Temporal | Is time handled honestly? | Event timeline, valid times, abstention on unresolved relative time | No bitemporal evidence; no retention policy (§2.2) |
| 8 | [R] Trust | Are trust decisions explicit and revocable? | Autonomy dial, approval classes, weights, NLI pending review, user-only promotion | No auth; injection unmodeled; no tamper evidence (§2.3) |
| 9 | [R] Reliability | Does it fail gracefully and recover? | Per-provider bulkheads, deterministic twins, degraded readiness | No durable execution; no chaos tests (§2.4) |
| 10 | [R] Economics | Are resources priced into decisions? | Ledger, budget caps, free-first chains, NLI prefilter savings | No monetary model or cost-utility curves (§2.5) |
| 11 | [R] Evaluability | Can every claim about it be tested? | No-leakage benchmark, card layers 1–2, evalsuite (properties, metamorphic, dynamic, standards comparison) | External datasets unrun; judge reliability unconfirmed; LLM path never completed (§2.6) |
| 12 | [R] Capability maturity | Which capabilities are real vs scaffolding? | This document §1's inventory with evidence per row | Rows marked UNMEASURED (falsification, predictions, gaps, decisions, goals, research quality) |

---

## 6. What this consolidation changes

Nothing in code by itself. Its function, per GAP-ACCOUNTING, is to stop
"building against an imaginary system": §1 is the real system, §2 is
what the six missing sections say about it, §3 is what depends on what,
§4 is the order the remaining work should follow, and §5 is the
dimension-by-dimension account of where the work stands. The next
implementer (human or agent) should be able to start from §4 row 3 and
know exactly why rows 1–2 came first.
