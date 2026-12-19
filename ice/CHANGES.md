# CHANGES.md — Hari ICE "Addition and Improvements" pass

This pass implements the improvements document's roadmap (P0–P7), its
second-pass audit corrections, and the donor-mechanism directions, plus
gaps found independently during implementation. The four-plane
architecture, the event allow-list discipline, the `_emit_event` contract
and the `_row_to_*` anti-schema-drift mapping are all preserved; every
deviation is listed here (the fixes-doc convention).

---

## Honest E0 evaluation tooling and MCP write-back fixes (2026-12-19)

- **MCP `ingest_evidence` no longer fails with `CheckViolationError: sources_source_type_check`.**
  Agents sent values such as `agent` or `log`. `_normalize_source_type` maps common aliases to the
  allowed types and returns `{"error", "allowed"}` for anything else instead of a database error.
  An agent's own note is stored as HUMAN, like `collaboration.record_agent_note`, with the original
  label in `metadata.declared_source_type`; it is never mapped to TOOL (quality cap 1.0, meant for
  measured output). EXTERNAL_LLM stays reserved for `ingest_external_analysis`.
- **MCP `ice_call_tool` accepts `tool_name` as an alias of `name`**, and an unknown name returns
  close matches.
- **E0 harness (`benchmark/e0_head_to_head.py`):** skipped arms are `null`, not 0.0; reports record
  commit, flags and which arm each can reach, model chain, and per-arm LLM calls, tokens and time
  (from `llm_ledger`); repeats share one event loop; runs whose flags can't reach any selected arm
  are refused (`FLAG_REACH`).
- **New:** `benchmark/rescore_e0.py` (validated semantic judge with 0/1/2 cause credit and a
  red-herring check), `benchmark/cases_heldout_scoring.json`, `benchmark/scale_cases.py` and the
  `cases_heldout_{echo,noise,full}` variants. Review and plan: `benchmark/HELDOUT_REVIEW_2026-12-19.md`,
  `benchmark/EVAL_PLAN_2026-12-19.md`.
- **`rescore_e0.py` judge failures now say why** (provider error or unusable JSON, the first real
  reason kept even after ICE's global breaker opens), fall back to a second judge model, and stop
  after 3 consecutive failures per model. The first validation run had failed 27/27 with only
  "no judge answered".
- **New continuity benchmark** (`benchmark/continuity_eval.py`, `continuity_questions.json`):
  24 questions about this workspace's own history; conditions none / markdown notes / ICE read
  paths / both, same budget and answering model; validated judge with stale, false-premise and
  invented-decision checks; a retrieval-hit diagnostic. The ICE condition reads the real project
  case on a read-only pool. Runbook: `EVAL_PLAN_2026-12-19.md` §6.

## A lineage counts once across claims (2026-12-12)

Found while building the investigation-continuity skill and dogfooding it
on a real ICE bug: restating one observation as a second claim raised a
hypothesis from 0.76 to 0.92 with no new fact. `recompute_hypothesis_confidence`
capped lineage per claim and summed across claims; direct evidence edges
were not capped at all; `check_hypothesis_falsified` summed raw weights
with no lineage rule.

- New pure `hypothesis.lineage_capped_score(paths, lineage_of)`: a lineage
  (independent witness, from `_independent_lineage_groups`, so
  `ENABLE_SOURCE_INDEPENDENCE` and duplicate clusters still apply) is capped
  at 1.0 on each path and counts once across paths, at its strongest path.
  Identical to the old formula whenever each lineage reaches the hypothesis
  through one path; never larger; removing a path never raises support.
- `recompute_hypothesis_confidence` and `falsification.check_hypothesis_falsified`
  both use it. Polarity inversion for CONTRADICTS claims is unchanged.
- Tests: `tests/unit/test_lineage_witness.py` (7, incl. 500 randomized
  equivalence cases against the old formula). Unit 603 passed; integration
  226 passed, 1 order-dependent failure (`test_llm_usage_report_offline`,
  passes alone; known llm_ledger pollution, unrelated).

## Merge of the CI / CI-PG pass into main, with new behaviour switched off (2026-12-09)

Source: `C:\claude.env\ICE-Investigation-Continuity-Engine_merged_2026-12-09 (2)`, branch
`ci/merge` (13 commits, 0dbd467..27eaed6, built on main 9c63b46, so the merge is a
fast-forward). The folder's `main` / `archive/local-2026-12-08` (6 commits from
5897296) is an older line of the same work; every line it added was checked against
`ci/merge`: all code is present there (refactored), but 12 benchmark result files had
not been carried over and are added here (ablation_matrix, adversarial_suite x3,
dogfood_live x4, param_sweeps x4, all 2026-12-08). The folder had no uncommitted work
except a deleted `ice/data/models.json`, which stays tracked here. gitleaks: no leaks.

**Switched off until tested here** (`case_engine/experimental.py`, env
`ICE_EXPERIMENTAL`, empty by default; `all` or a comma list turns features on):
- the seven autopilot mechanisms new in this merge: proactive_inquiry,
  verify_integrity, consolidate, consume_feed, generative_observer,
  problemogenesis, adjudicate (an explicit `focus` still runs one on request);
- self-exam's LLM `socratic_guide` angle;
- consult's goal-ranked-findings call to RepoIntel (that endpoint arrives with
  the RepoIntel side of this work, not merged yet; until then it only costs a
  timeout);
- the standing-interest boost to the curiosity drive.
Already switched off by the pass itself and unchanged: `ICE_GENERATIVE_OBSERVER`,
`ICE_RUNTIME` (persistent cognitive runtime; nothing in `app/` starts it),
`ICE_OBSERVER_AUTOPILOT`. Left on, as fixes or read-only additions: the
commonsense-probe verification fix (`limit=` contract, failures now visible), the
briefing's one-line standing interests, self-exam angle choice from the shared
ledger, knowledge recall tracking, the NIM model slot (used only with its key).
Tests set `ICE_EXPERIMENTAL=all` (tests/conftest.py) so they keep exercising the
merged code; `tests/unit/test_experimental_gate.py` pins the off-by-default rule.

**Database:** live `ice_cognitive` backed up
(`.cache/backups/ice_cognitive_20261209_pre_dec09_033-035.sql`), then migrations
033-035 applied (additive: two knowledge_cards columns, epistemic_opportunities,
pg_generator_stats, pg_runtime_state). Required, not optional: the knowledge-card
reader selects the 033 columns. Migration 035 added to the hardcoded lists in
`scripts/api_smoke.py` and `scripts/run_verify.py` (it was missing).

**Plan document:** `docs/plan/COLLABORATIVE_INTELLIGENCE_PLAN.md` copied into the
workspace `docs/` (the mirror's source), so the next docs sync does not delete it.

**Review with the RepoIntel side** (RepoIntel `d365472`, fast-forward; that side is the
f2f event feed + goal-ranked findings, already in RepoIntel main as 4fa2610/e18647c, plus a
CHANGELOG note). Contract checked: every path and parameter ICE sends
(`/api/v1/events?since&limit&repo_id`, `/api/v1/findings/{repo}/ranked?case_id&limit`,
`/api/v1/architecture/{repo}`, `/api/v1/search/{repo}`) exists with the same names and
response fields. Fixed on the ICE side, still behind `ICE_EXPERIMENTAL`:
- the consult's ranked-findings call passed no `case_id`, so RepoIntel ranked against its
  default case's goals instead of this case's;
- the feed reads in `autopilot._ks_consume_feed` and in `cognitive_runtime` (pressure and
  `_act_consume_feed`) made a blocking HTTP call inside async code, the event-loop
  freeze class fixed in 3d3ab73; now `asyncio.to_thread`. (The consult's call already
  ran in a worker thread.)
Turning the feed on also needs `REPOINTEL_EVENT_LEDGER=1` on RepoIntel (off by default
there, deliberately; its CHANGELOG records the default-on recommendation).

**Verification, One-by-One `ICE_EXPERIMENTAL` Eval & Cross-Repo Leak Fix (2026-12-09):**
- Applied migrations `033`–`035` to `ice_eval` (`doctor.py` parity restored with `ice_cognitive`).
- Verified baseline gates on merged `main`: `fast_check.ps1` `ALL CHECKS PASSED`, `ICE tests/unit` `594 passed, 42 skipped`, `repointel-ai-2 tests/unit` `232 passed`, `test_ci1_done_check.py` + `test_experimental_gate.py` `5 passed`.
- Ran 5-case `benchmark.e0_head_to_head` with `ICE_EXPERIMENTAL=""` and live RepoIntel (`:8000`) connected (`e0_head_to_head_20261209T100735Z`, `1457.3s`): `arm_a_model_alone` `1.00 / 1.00`, `arm_b_plus_repointel` `0.60 / 0.80`, `arm_c_full_ice` `0.40 / 0.80` (`leading_delta: -0.60`). Uncovered 3 concrete issues: free-tier rate-limit fallback to deterministic on `case_05`, token-overlap scorer sensitivity on `case_02`, and `e0_head_to_head.py` Arm B calling `consult_repointel_for_need` *after* `run_engine_on_case` completes.
- Tested all `10` `ICE_EXPERIMENTAL` mechanisms **one by one** on `ICE-improved` (`ice_eval` + `:8000`) and caught + fixed a cross-repo leak in `case_engine/problemogenesis.py::_g_property_questions` and `case_engine/goals.py::critique_goal`: both called `get_findings(...)` without `repo_id`, pulling `demo-web-shop` findings into `ICE-improved`. Re-ran cleanly: `G3_property_questions` now scopes strictly to `ICE-improved` files (`chatbot.py`, `demo_chat.py`); `generative_observer` (`1.80s`, `1` LLM) and `self_exam.socratic_guide` (`4.28s`, `1` LLM) stayed cleanly `silent` (`0` speculative noise).
- Ran `dhriti-repo` friend test (`CI-5`): `build_atlas` built `8` structural subsystems (`module_count=0`), `G3_property_questions` stayed `0` (zero cross-repo leak), `generative_observer` stayed `silent` (`0` observations), while `G4_counterfactuals` + `G6_open_exploration` emitted ICE-self-architecture templates (`G4` also rendered `(? -> 2)` placeholder).
- Re-verified post-edit: `tests/unit/test_problemogenesis.py tests/integration/test_goals.py` **`25 passed`**, `scripts/fast_check.ps1` **`ALL CHECKS PASSED`** (`59 passed, 1 skipped` + `30 passed` + MCP OK).

---

## CI-0 — collaborator-intelligence integration repairs + the mechanism map (2026-12-09)

The response to the collaborator review: three verified integration
defects repaired, the last fragmented learner unified on the shared
ledger, and the mechanism interaction map introduced so fragmentation
becomes mechanically auditable. All commits local; nothing pushed.

**Integration repairs (all three verified in the review, all real):**
- `collaboration.py` commonsense_workflow_probe: the code-verification
  step called `search_code(top_k=2)` against a client whose contract is
  `search_code(query, repo_id=None, limit=5)` — a permanent TypeError
  swallowed by a bare `except: pass`, so EVERY question surfaced
  unverified while looking checked. Now: the right contract
  (`repo_id` + `limit`), the sync client off the event loop
  (`asyncio.to_thread`), and failures VISIBLE — counted
  (`verify_attempted` / `verify_unavailable` in the return payload),
  logged (`logger.warning`), and annotated on the goal row
  (`[unverified: code search failed]` etc.). A failed verification is
  never presented as a verified gap.
- `autopilot.py`: `commonsense_probe` declared `uses_llm=False` while
  calling the LLM twice per question — it could run after the LLM budget
  was exhausted and its calls escaped the scheduler's budget gate.
  Now declared truthfully; the KS step payload carries the verification
  counters.
- `autopilot.py`: `proactive_inquiry` registered as a knowledge source
  (min_autonomy 2, cooldown 24 events, `uses_llm=True`) with the
  anti-stacking rule: if interview questions from a previous probe are
  still unanswered (`scope` starting `intent/`), the KS DEFERS instead
  of stacking more — economy of presence, per the §5.4 cycle.

**Learner unification (§5.0 one-reward-signal, the last fragment):**
- `self_exam.py`: probe-angle selection now reads the SHARED outcome
  ledger (`ledger_bandit_stats()` — helped→alpha, neutral/hurt→beta,
  cross-case by design). The JSON file is demoted to a fallback cache;
  offline environments keep working (`select_probe_angle(stats=...)`).

**The mechanism interaction map (new):**
- `case_engine/mechanism_map.py`: every reasoning mechanism declares
  the shared vocabulary types it PRODUCES and CONSUMES (a declaration
  over existing code, each entry citing its module — not a new store).
  `audit_static()`: orphan producers, starved consumers, duplicate
  producers, and the drift guard (autopilot KS names missing from the
  map). `audit_live()`: on a real DB — knowledge cards recalled vs
  stored, questions raised vs answered, ledger origins with outcomes.
  `render_findings()`: the one-screen self-audit.
- First audit findings (all real, all now tracked as CI-1 work):
  the Hari ecology chain (`consolidation_laws`) is built but wired to
  nothing — patterns/interests/lessons never form in the loop;
  `verify_event_chain` has no in-loop caller; the Socratic guide engine
  is API/MCP-reachable only, not part of self-examination (BvD #1
  residue); `introspection` and `memory_diagnostics` are surface-only;
  `diagnose` output goes to surfaces, not back into the loop.

**Recall usage tracking (migration 033):**
- `knowledge_cards.recall_count` / `last_recalled_at`; `recall_for_need`
  bumps them per recall; `_CARD_COLUMNS` extended (the explicit-columns
  contract caught the omission — the read path had been extended without
  its projection, the exact no-SELECT-* drift the convention exists to
  prevent). "Stored but never retrieved" is now measurable; the audit
  reports it live.

**Environment (this session, outside the repo):** the sandbox was
recycled mid-session: the venv lost asyncpg/pgvector/pgserver/
sentence-transformers/streamlit/litellm, the embedded Postgres cluster
was wiped (rebuilt; the three DBs recreated; migrations reapplied), a
filesystem scramble flipped modes on ~700 files (repaired) and stripped
execute bits from the repo directories (repaired). Restored to green:
566 unit passed (3 pre-existing discovery-DPP failures — see below),
224 integration passed (2 new flow tests), 12 stress passed earlier in
the session. **Open issue, pre-existing on HEAD (stash-verified, not
caused by this pass): 3 discovery DPP tests
(`test_select_fields_spreads_across_areas_and_away_from_home`,
`test_exploration_lane_takes_its_share_and_is_labelled`,
`test_cross_domain_benchmark_selects_diverse_non_origin_domains`) fail
deterministically in the rebuilt environment and passed pre-recycle.
Cause isolated by elimination: not the CI-0 changes, not embeddings
(the similarity is lexical), not sentence-transformers version
(downgrade tried), not EXPERIMENT_MODE. Needs its own investigation.

**Files:** migrations/033; `mechanism_map.py` (new);
`collaboration.py`, `autopilot.py`, `self_exam.py`, `knowledge.py`,
`conftest.py` (033 in the migration list); tests:
`test_mechanism_map.py` (new, 8), `test_mechanism_flow.py` (new, 2),
`test_ice_automation_upgrades.py` (+4), `test_self_exam.py` (+4).

---


## Synthesized Engineering Pass Integration: Phases 1–6 & Opt-In Toggles (2026-12-08)

Synthesized commit `5897296..3a12e2d` from sibling engineering pass (`C:\claude.env\ICE-Investigation-Continuity-Engine_complete_2026-12-08\ICE-Investigation-Continuity-Engine`) onto `ICE-improved` (`b096309`), keeping all `.env` multi-provider auto-loading, TTL caches (`_semantic_candidates`, `check_goal_code_maturity`), `semantic_judge` `await`, and inline ISO-8601 timestamp separation intact while adding opt-in runtime toggles and synthesis fixes:

- **Merged Phases 1–6 (from `3a12e2d`)**:
  - **Phase 1 — Epistemology & Replay (`case_engine/temporal.py`, `claim.py`, `action.py`, `replay.py`, `contradiction.py`)**: Deterministic relative-time anchor extraction & 3-source resolution (`pinning claim > evidence observed_at > executed action`), replay round-trip fixes (`create_claim(emit_event=True)` for direct creates; `action_executed` carries final `'completed'|'executed'` status).
  - **Phase 2 — Project Atlas, Observer, PageRank Briefing Map & Epistemic Opportunities (`atlas.py`, `project_observer.py`, `briefing_map.py`, `endogenous.py`, `app/routes/atlas.py`, `autopilot.py`)**: Derived 3-level project model (L0/L1/L2) + staleness + §7.4 question rules, deterministic §7.5 observer cycle, goal-biased Personalized PageRank briefing map (~1k tokens), Source 9 epistemic opportunities, and 4 `/atlas` + `/observer/run` + `/briefing-map` routes.
  - **Phase 3 — Homeostasis & Adaptive Params (`db/migrations/031_adaptive_state.sql`, `homeostasis.py`, `adaptive_params.py`, `drives.py`, `app/routes/atlas.py`)**: Asymptotic drive trajectory/velocity/viability (`ALPHA=0.25`) + bounded 6-parameter registry (`env > user > measured > default`) with auditable `ramped_param` scaling and 4 REST endpoints.
  - **Phase 4 — F2F Contract Client (`repointel_client.py`, `app/routes/repointel.py`, `tests/unit/test_f2f_contract.py`)**: `get_events_since` + `get_ranked_findings`, HTTP architecture fallback (`get_architecture_http`) & `sqlite_master` `nodes` probe in `_search_code_sql`, and routes `/repointel/events/feed` and `/repointel/findings/ranked`.
  - **Phase 5 — Empirical Harness (`benchmark/param_sweeps.py`, `ablation_matrix.py`, `adversarial_suite.py`)**: Min/Optimal/Max sweeps, solo-vs-combined ablation matrix, and AD1–AD10 adversarial scenarios.
  - **Phase 6 — Personal Layer Foundations (`db/migrations/032_personal_layer.sql`, `case_engine/personal.py`, `tests/integration/test_personal_layer.py`)**: `person_identity` + `preference_records` with provenance, supersession chains, and user-only promotion.
  - **Tests & Dogfood (verified against `ice_eval` on 2026-12-08)**: `tests/unit` **`550 passed, 9 skipped`**, Phase 1–6 DB suites (`test_temporal_resolution`, `test_replay_roundtrip`, `test_atlas_observer`, `test_homeostasis_adaptive`, `test_personal_layer`) `34 passed` + post-fix `test_atlas_observer` `9 passed`, `test_f2f_contract` + `test_contradiction_candidates` `14 passed`; `benchmark.unknown_cards` `11/11`, `benchmark.adversarial_suite` `10/10`, `benchmark.ablation_matrix` no destructive interference, `benchmark.param_sweeps` closed-loop sweeps verified (`nli_contradiction_min` `2->0`, `observer_severity_floor` `1->0`, `curiosity_max_per_run` flat); `benchmark.e0_head_to_head` (5-case practice set, default `"0"` toggles) `arm_c_full_ice` `1.00 / 1.00` (matching `arm_a_model_alone`); live `:8000`+`:8001` (`ice_eval`, toggles `"1"`) `scripts/dogfood_live.py` `19/19 steps OK` and `scripts/integration_smoke.py` `26/26` (`0/600` errors, overall p95 `1130.4 ms`, `41.7 rps`).
- **Verification Bugfixes (2026-12-08)**:
  - Fixed `atlas.py` hub node label extraction (`hub.get("name")` and `hub.get("file")`, caught by `dogfood_live.py` showing `"label": "?"` on all 8 RepoIntel hub nodes).
  - Added missing `import os` in `drives.py`, `endogenous.py`, and `collaboration.py` (caught by `NameError` during verification).
  - Pre-imported `sentence_transformers` on main thread in `engine/memory.py::embed()` before `asyncio.to_thread` to avoid Python 3.14 Windows C-init deadlock.
  - Fixed hardcoded Linux path (`parents[4] / "repointel-ai-2" / "backend"`), FastAPI OpenAPI path check, and Windows SQLite `close_connections()` cleanup in `tests/unit/test_f2f_contract.py`.
- **Synthesis, Toggle Isolation & Bugfixes**:
  - **Opt-in toggles (all default `"0"` so independent benchmarks/autopilot stay isolated until enabled)**: `ICE_TEMPORAL_RESOLUTION` (`contradiction.py`, `autopilot.py::_ks_check_contradictions`), `ICE_OBSERVER_AUTOPILOT` (`autopilot.py::KNOWLEDGE_SOURCES`), `ICE_DYNAMIC_RAMP` (`autopilot.py::_ks_consult_repointel`), `ICE_HOMEOSTASIS_ENABLED` (`drives.py`), `ICE_EPISTEMIC_OPPORTUNITIES` (`endogenous.py`), and `ICE_BRIEFING_MAP` (`collaboration.py`, defaulted `"0"`). Direct routes & unit/integration functions work unconditionally; integration tests/ablation arms enable their own toggle explicitly.
  - **Fixed `_adaptive_base` cache poisoning (`autopilot.py`)**: Stopped caching `default` for 60s when `_aio.get_running_loop()` forces fallback inside an active asyncio loop.
  - **Unified HTTP helpers & timeouts (`repointel_client.py`)**: Extracted `_http_get_json` shared helper across `get_architecture_http`, `get_events_since`, and `get_ranked_findings` with consistent `5s` default `REPOINTEL_SEARCH_TIMEOUT`.
  - **Migration list parity & Windows dogfood fix**: Added `032_personal_layer` to `run_benchmark_offline.py`, `scripts/api_smoke.py`, and `scripts/run_verify.py` (missing upstream); updated `dogfood_live.py` default Postgres DSN from Linux `/tmp` socket to `127.0.0.1:5432/ice_cognitive` and matched repo name `ICE-improved`.
  - **Deep-audit bugfixes & closed-loop hybrid wiring**:
    - Fixed dead-code `goal_without_module` rule in `atlas.py` (added `_unlinked_active_goals` against `project_goals` and wired into `build_atlas` + `atlas_questions`).
    - Fixed `personal.active_preferences` SQL filter so `scope="project"` includes `scope="global"` preferences as documented.
    - Closed the `adaptive_params` sweep loop in `contradiction.py` (`nli_contradiction_min`) and `consolidation_laws.py` (`curiosity_max_per_run`) behind opt-in `ICE_ADAPTIVE_PARAMS_ENABLED` (enabled cleanly during `benchmark/param_sweeps.py::run_sweeps`).
    - Wired opt-in `ICE_PERSONAL_LAYER` (default `"0"`) into `collaboration.py::build_case_briefing` (`preferences` digest).
    - Fixed stale negative cache in `temporal.py::_LAZY_MEMO` (invalidated on `evidence.ingest_evidence` and bounded `claim.create_claim`) and eliminated redundant `SELECT case_id` in `_apply_resolution`.

---

## Epistemology completion, Project Atlas, adaptive parameters, f2f contract, empirical harness (2026-12-08, engineering pass)

Five phases, each with tests and (where applicable) live verification.
All commits are local; nothing is pushed (the session's hard constraint).

**Phase 1 — epistemology completion (CONSOLIDATION §2.2-2, §2.4-3)**
- `case_engine/temporal.py`: relative-time RESOLUTION. The 2026-12-07
  abstention was only honest when the anchor event's time cannot be
  recovered; now the gate first tries to resolve 'after the rollback'
  against (1) a pinning claim with explicit bounds, (2) evidence with
  `observed_at`, (3) a completed action target — punctuation-tolerant
  matching, direction-aware bounds, window cues deliberately unresolved.
  Every resolution updates the claim row + emits one
  `relative_time_resolved` event with full provenance. Wired into the
  contradiction gate (lazy, memoized) and the autopilot's
  check_contradictions KS.
- Replay round-trip CI test (`tests/integration/test_replay_roundtrip.py`)
  found and fixed TWO real drift bugs: (a) `create_claim` never emitted
  `claim_extracted`, so directly-created claims were invisible to
  event-sourced replay (extraction batch paths keep their single
  aggregate event via `emit_event=False`); (b) replay mapped
  `action_executed` to 'executed' while the persisted status is
  'completed' — the event now carries the final status.

**Phase 2 — Project Atlas + Observer + briefing map + epistemic
opportunities (ECOSYSTEM_VISION §7, PLAN §6)**
- `case_engine/atlas.py`: the Living Project Model as a DERIVED view
  (no new store): L0 project identity, L1 subsystems (RepoIntel hubs or
  derived directory clusters), L2 modules with questions/goals/
  contradictions, typed links, commit stamp + staleness flagging, and
  the §7.4 architectural question rules.
- `case_engine/project_observer.py`: the §7.5 observer cycle —
  deterministic, §5.5-routed, anti-flood capped, never re-asks open
  questions, silence is a valid mode.
- `case_engine/briefing_map.py`: goal-biased Personalized PageRank
  (networkx) over the case graph, packed ≤ ~1k tokens, empty-map-never-
  error; wired into `build_case_briefing` (`ICE_BRIEFING_MAP`).
- endogenous Source 9: epistemic opportunities — stuck, decision-relevant
  hypotheses become candidates carrying the 5-field chain with
  target-bound provenance.
- 4 REST routes (`/atlas`, `/atlas/questions`, `/observer/run`,
  `/briefing-map`); autopilot `observe_architecture` KS.

**Phase 3 — homeostatic dynamics + adaptive parameters (Hari synthesis)**
- migration 031 (`drive_dynamics`, `adaptive_params`);
  `case_engine/homeostasis.py`: Hari's asymptotic update (α=0.25),
  drift, velocity, desire tension, viability reward — persisted via a
  write-through in `compute_case_drives`.
- `case_engine/adaptive_params.py`: 6-param whitelist; precedence
  env > user > measured > default; STRICT bounds (out-of-range writes
  raise, never clamp); user rows never overwritten by sweeps;
  `measure_complexity` (6 auditable components); `ramped_param` —
  thresholds relax toward 0.5× under exploration license and tighten
  toward 1.5× under economy of presence, budgets scale to 2×; full
  audit chain. The autopilot's consult executor re-checks the RAMPED
  VOI floor (skipped consults recorded as `skipped_low_voi`).
- 4 REST routes; conftest + the three hardcoded migration lists updated
  (they were also missing 029/030 — pre-existing gap).

**Phase 4 — the friend-to-friend contract (PLAN §5 A / CONSOLIDATION
§2.4-2) — spans BOTH repos**
- RepoIntel side (branch `f2f/versioned-feed-and-goal-ranking`):
  `app/core/bridge/event_ledger.py` — the versioned pull event feed
  (`integration_events` table, monotonic seq, cursor reads, head);
  wired into the indexing pipeline (IndexCompleted, FindingDetected,
  RepositoryFilesChanged all recorded beside the webhook push).
  `app/core/bridge/goal_ranked_findings.py` — ICE-goal-weighted
  finding ranking (score = 0.55·relevance + 0.30·severity +
  0.15·triage-open; per-row matched-goal provenance; honest degradation
  to severity-only). Routes: `GET /events`, `GET /events/head`,
  `GET /findings/{repo}/ranked`.
- ICE side: `RepoIntelClient.get_events_since` / `get_ranked_findings`
  (honest `unavailable` degradation); routes `/repointel/events/feed`
  and `/repointel/findings/ranked`; 4 contract tests (offline-passing,
  live-aware when `REPOINTEL_URL` is set).

**Phase 5 — the empirical harness (the directive's §4)**
- `benchmark/param_sweeps.py`: Min/Optimal/Max sweeps with FRESH
  scenario per point (idempotent engines otherwise measure run order,
  not the parameter), per-point deltas, flat-signal honesty (a "measured
  optimal" is never fabricated from a tie), optional `--apply` into
  adaptive_params. First run FOUND AND FIXED a real bug: the observer's
  routing returned answerability='repointel' (not in the protocol
  vocabulary) so it silently never raised ANY question — now routed
  correctly and failures are visible in the report.
- `benchmark/ablation_matrix.py`: baseline / each-mechanism-solo /
  combined arms over an identical seeded scenario; interference
  detection (masked / redundant / amplified). Result: no destructive
  interference; combined arm composes every solo contribution.
- `benchmark/adversarial_suite.py`: AD1–AD10 (corrupted payloads +
  orphan rows, cross-session contradictions, cyclic goal deps, stale
  context, empty case, 600-claim volume, common-sense trap, tampered
  event chain, question flood, replay-vs-live divergence). 10/10 PASS;
  two DB-level defenses confirmed along the way (jsonb validity, FK on
  contradiction claims). All results in `benchmark/results/`.

**Phase 6 — personal cognitive layer foundations (GAP-ACCOUNTING §G)**
- migration 032 (`person_identity`, `preference_records`): the implicit
  single operator as a REAL row (keys cross-case memory without
  inventing multi-tenancy — the multi-user decision stays open, §2.1-1)
  + preferences/aversions/metapreferences with provenance categories,
  scope, supersession chains (never delete) and outcome links.
- `case_engine/personal.py`: idempotent dedupe, user-only confirmation
  promotion (the goal system's rule), scoped+global recall,
  `recall_preferences_for` (the memory read path pattern).
- 6 integration tests.

**Live dogfood (ICE on ICE, live RepoIntel — directive §4.4)**
- `scripts/dogfood_live.py` (19 steps, all against running services):
  the autopilot chose real mechanisms (check_goal_maturity,
  commonsense_probe, extract_claims, check_contradictions) with Thompson
  scores; the DYNAMIC RAMP fired live (`skipped_low_voi`, voi=0.35 <
  ramped_floor=0.39); form_goals created goals from REAL RepoIntel
  findings; RepoIntel then read those goals back and ranked its findings
  by them (top relevance 0.588) — the friend-to-friend loop closed
  end-to-end; the consult returned `explains_blocker` with 4 state
  changes; the Atlas went STRUCTURAL (8 subsystems: get_pool,
  DatabaseUnavailableError, _emit_event, RepoIntelClient...) after the
  HTTP fallback below; the observer stayed SILENT on the healthy case
  (economy of presence, correct); the event feed paged with cursors.
- Two REAL integration bugs found live and fixed:
  (a) non-sqlite graph store: deployments using NetworkXGraphStore have
      no `nodes` table, which aborted the whole consult ('no such table:
      nodes') — `_search_code_sql` now probes sqlite_master and degrades
      to no SQL hits (HTTP semantic + findings still serve), and
      `get_architecture` falls back to the HTTP endpoint;
  (b) the HTTP architecture payload's `top_hub_symbols` format
      (list-of-lists) is now handled by the Atlas (SQLite dicts and HTTP
      tuples both).
- Honest environment findings recorded: the sandbox's global
  `DATABASE_URL=file:...` default must be overridden explicitly (the
  dogfood script does); the standalone import chain (litellm +
  sentence-transformers) is slow under memory pressure — preference
  writes inside the dogfood run via the DB path directly.

Suites after all six phases: **553 unit + 222 integration green**
(29 new tests this pass), offline, on embedded Postgres 16 + pgvector.


## Contradiction Temporal Precision, Judge Await Fix & Live Ingestion Timeout (2026-12-08)

- **Inline ISO-8601 event timestamp separation (`case_engine/contradiction.py`, `tests/unit/test_contradiction_candidates.py`)**: Added `_ISO_TS_RE` and `_extract_inline_iso_point()` so `check_temporal_compatibility()` rejects pairs where both claims have `valid_from is None and valid_until is None` and carry distinct single inline ISO-8601 timestamps (preventing repeated auto-rollback / log events at different instants from colliding). Added unit test `test_temporal_gate_separates_distinct_inline_iso_event_timestamps`. On `benchmark.card_pipeline --cases case_05_deploy_loop --arms extracted` (`card_pipeline_20261208T094123.json`), `contradictions_detected` dropped from 6+ to `2` (`false_positives_semantic=1`, `real_unplanted_semantic=1`, `planted_found=True`, `primary_rank_semantic=1`).
- **Benchmark semantic judge `await` fix (`benchmark/card_pipeline.py`)**: Fixed `semantic_judge()` returning an unawaited `_semantic_judge_field(...)` coroutine; it now `await`s `_semantic_judge_field(question, "same", case_id)` so `cohere_chat/command-a-03-2025` actually executes.
- **Sibling `repointel-ai-2` bridge timeout fix (`repointel-ai-2/backend/app/core/bridge/ice_client.py`)**: Increased per-request timeout on `POST /cases` (in `resolve_case_id`) and `POST /cases/{cid}/evidence` (in `_send_evidence`) to `max(self.timeout, 20.0)` so cold/LLM-assisted case creation and evidence ingestion do not trip the 8s default and fall back to `queued_offline`. Verified via `test_ice_bridge_contract.py` (`30 passed`) and warm live `scripts/integration_smoke.py` (`25/26`: all 4 write checks passed including `finding -> ICE evidence (ingested)` and `FindingDetected` persisted; `0/600` errors, `overall p95 = 2310.3ms` vs `2000ms` threshold).

---

## Multi-Provider Auto-Load, Maturity Cache & Full 5-Case E0/Pipeline Baselines (2026-12-08)

- **Automatic `.env` key loading for CLI & benchmarks (`envfiles.py`, `case_engine/llm.py`)**: `envfiles.load_env_files()` now falls back to sibling `repointel-ai-2/.env` when `ICE_ENV_FILES` is unset and `ice/.env` is absent (skipped under `pytest`), and `case_engine/llm.py` calls it on import outside `pytest` alongside `litellm.suppress_debug_info = True`. Direct benchmark/CLI runs now automatically load all 7 configured free-tier providers (`Groq`, `Cloudflare`, `Cohere`, `OpenRouter`, `Mistral`, `Nvidia NIM`, `Gemini`).
- **`check_goal_code_maturity` TTL cache (`case_engine/repointel_client.py`)**: Added 30s thread-safe TTL cache (`ICE_MATURITY_CACHE_TTL`, bypassed under `pytest`). In live `scripts/integration_smoke.py` (600 requests, concurrency=25), `errors` stayed `0/600`, `overall p95` passed at `1,940.1ms` (`<=2000ms`), `POST /repointel/advise` p50 dropped `7.3s -> 298.1ms`, and throughput reached `34.3 rps` (`22/23`; `finding -> ICE evidence` queued offline on `case_default`).
- **Full 5-case `E0` & `card_pipeline` baselines on `ice_eval`**:
  - `benchmark.e0_head_to_head` (all 5 cases, `e0_head_to_head_20261208T072855Z`): `arm_c_full_ice` jumped from `0.00 -> 0.80` leading hit and `0.60 -> 1.00` top-3 hit (`arm_a_model_alone`: `1.00 / 1.00`).
  - `benchmark.card_pipeline --arms extracted` (`card_pipeline_20261208T082320.json`): `induction_top1_semantic` rose `3/5 -> 5/5`, `induction_top3_semantic` rose `3/5 -> 5/5`, `false_positives_semantic` dropped `16 -> 6` (`0` FP on `case_01`–`case_03`), `planted_contradiction_found` `3/5`.

---

## E0 Induction Ranking, Advise Caching & Warm-DB Explore Isolation (2026-12-08)

- **E0 induction ranking (`case_engine/induction.py`, `tests/unit/test_induction_grounding.py`)**: Skip injecting generic `_FAULT_TEMPLATES` when the LLM already generates `>= 2` specific hypotheses, and prefer non-template candidates in `quality_diversity_select` and `_deterministic_tournament` so boilerplate templates never evict or outrank specific root causes. Added unit regression guard. On `benchmark.e0_head_to_head --case case_01_latency --case case_02_memory_leak`, `arm_c_full_ice` improved from `0.00` -> `0.50` leading hit (matching `arm_a_model_alone`, which also gained a `try/except` fallback to `deterministic_naive` in `benchmark/e0_head_to_head.py`).
- **Semantic search cache (`case_engine/repointel_client.py`)**: Added 30s thread-safe TTL cache (`ICE_SEMANTIC_CACHE_TTL`, max 128 entries) on `_semantic_candidates`; `POST /repointel/advise` p50 dropped `7.3s -> 2.45s` in `integration_smoke.py`.
- **Warm-DB explore abstention (`case_engine/decision.py`)**: `_decide_explore` now filters `global_*` / `source="endogenous_global"` candidates from `local_top` so cross-case candidates on warm multi-case DBs no longer block `Rule 3 ABSTAIN` on stale explore cases. `benchmark.unknown_cards` on warm `ice_eval` now passes **`11/11`**.

---

## Async Offload, Live Stress & Evaluation Hardening Pass (2026-12-08)

- **Async `RepoIntelClient` offloads & silent bug fix**: Offloaded `repointel_event_sync` (`app/routes/repointel.py`), `self_exam._check_external_referee`, and `goals.critique_goal` to `asyncio.to_thread(...)`; fixed `goals.critique_goal` calling nonexistent `await rc.find_findings(...)` (now `rc.get_findings(severity="critical", limit=4)`), which previously threw `AttributeError` silently inside `except Exception`; lowered `REPOINTEL_SEARCH_TIMEOUT` default from `20s` to `5s` in `repointel_client.py`. Measured via live `scripts/integration_smoke.py` (600 requests, concurrency=25): `errors` dropped `23/600` -> `0/600`, `GET /health` p95 improved `13,913ms` -> `508.2ms` (`27x`), `/repointel/architecture` p95 `24.3s` -> `2.1s`.
- **Evaluation & Live Server Baselines**: Applied missing migrations `023`–`028` to persistent `ice_eval` (30 tables parity with `ice_cognitive`; parity check added to `scripts/doctor.py`); `scripts.dogfood_pr3` passed on `ice_eval`; `benchmark.unknown_cards` improved `7/11` -> `10/11` on warm `ice_eval` (`card_decision` fails only when cross-case workspace candidates exist); `benchmark.e0_head_to_head` measured `arm_a_model_alone` (`1.00` leading) vs `arm_c_full_ice` (`0.00` leading / `0.60` top-3), exposing generic template over-linking in hybrid induction; live `POST /autopilot/step` succeeded (`execute_readonly_actions`, `reward=0.777`) and `verify_event_chains.py` verified `23/23` chains valid on `ice_cognitive`.

---

## PR-0..PR-5 Hardening, Common-Sense Bank, Stress & Measurement Cards Synthesis (2026-12-08)

Synthesised and integrated PR-0 through PR-5 from `C:\claude.env\ICE-FINAL-REPO` on top of `cae7a0a` without regressing `knowledge_cards`, coalesced sources/evidence, `outcome_ledger` decoding/dedupe, or benchmark isolation:

- **DB Pool & Conformance Guards (`PR-0`)**: Added `_pool_loop` guard in `db/connection.py` + `ice/conftest.py` so changed/closed asyncio event loops rebuild cleanly; ported `tests/unit/_schema_guard.py`, `test_schema_conformance_guards.py`, `test_drives_schema_conformance.py` (patched SQL `--` comment stripping), `test_orphan_module_decisions.py`, and PG JSONB decoding regression in `test_centralisation.py`.
- **Hardening & Tamper-Evidence (`PR-5`)**: Applied migrations `029_event_hash_chain.sql` and `030_llm_registry_columns.sql` to `ice_cognitive` & `ice_eval`; wired optional `ICE_API_TOKEN` middleware (`app/main.py`), SHA-256 `prev_hash`/`hash` chaining (`case_engine/__init__.py`), deterministic prompt-injection scanner & `get_evidence_as_of` (`injection_filter.py`, `evidence.py`, `claim.py`), `canonical_model`/`model_registered` tracking (`model_registry.py`, `llm.py`, `ice/data/models.json` unignored in `.gitignore` and populated with workspace free-tier + local models), and `retention.py` + `scripts/verify_event_chains.py` (`131/131` valid on `ice_eval`, `20/20` on `ice_cognitive`).
- **Common-Sense Question Bank & Chaos Resilience (`PR-4`, `PR-2`)**: Added `case_engine/common_sense.py` (Q1–Q9) and wired Q1/Q7 (`action.py`), Q2/Q3 (`goals.py` with synthetic/benchmark cross-case exclusion), Q4/Q6 (`collaboration.py` + 72h `DRIFT_MIN_GAP_HOURS` floor in `common_sense.py`), Q5 (`self_exam.py`), Q8 (`autopilot.py`), Q9 (`questions.py`), plus ST2 `enqueue_request` fallback on mid-consult RepoIntel failure. Ported ST1–ST8 stress suite (`ice/pytest.ini` `stress` marker; patched `proc.kill()` in `test_st3_st7_db_death.py` for Windows).
- **Measurement & Referee Harnesses (`PR-1`, `PR-3`)**: Ported `benchmark/unknown_cards.py`, `benchmark/e0_head_to_head.py`, `benchmark/e1_hidden_things.py` (mapped `D1`/`D2` to `a74eca8` with diff fallback), `scripts/dogfood_pr3.py`, `test_measurement_cards.py`, `test_direct_module_coverage.py`, and `test_seven_links_quality.py`, adding `_guard_eval_db` so benchmark/dogfood scripts refuse `ice_cognitive` unless `--allow-live` is passed. Fixed `tests/unit/test_collaboration.py` to mock `_get_or_create_source`.

---

## Merge review of the centralisation pass (2026-12-07, merged into main)

The centralisation pass below (8890a60, 6912a2f) was built in a separate
checkout on top of 9cba3e1 and merged as 20c17e0. Review fixes and
tightenings made during the merge:

**Bugs fixed**
- `drives.compute_case_drives`: queried `evidence.created_at`, which does
  not exist (`recorded_at` does) — every drives call failed. It also took
  the age of the OLDEST evidence, which grows forever on an active case;
  "unchanged evidence days" is now days since the NEWEST evidence.
- `outcome_ledger.read_outcomes_pg`: asyncpg returns jsonb as text (no
  codec is registered), so `metadata.get(...)` raised and the callers'
  `except` swallowed it. The interviewer therefore forgot dismissed
  angles and re-raised them. Metadata is now decoded (`_decode_metadata`).
- `goals.set_goal_status` still wrote the user's accept/reject verdict to
  the JSONL ledger only; it now uses `record_outcome_pg` with
  `judged_by` and `action_ref`.

**Tightened**
- `request_queue.USER_APPROVAL_KINDS` (paper_download, repo_clone,
  run_code, lab_change, needs_user): only `decided_by='user'` may
  APPROVE these (agents/ICE may still reject, mark done or expire). The
  workspace rule "nothing is downloaded, cloned or run without the
  user's yes" is now enforced in the control plane, not just by habit.
  `ValueError` -> HTTP 422. MCP `ice_decide_request` defaults
  `decided_by` to `ICE_MCP_AGENT` instead of a fixed string.
- `consolidation_laws.curiosity_from_contradictions` (Law 3): capped per
  run by `ICE_CURIOSITY_MAX_PER_RUN` (default 10), most severe first, so
  a case with many open contradictions cannot flood the question queue.
- Outcome ledger: `record_outcome` assigns `ledger_id` once and
  `record_outcome_pg` reuses it, so the JSONL mirror and Postgres row
  share an id. New `backfill_jsonl_to_pg()` +
  `scripts/backfill_outcome_ledger.py` move the pre-028 JSONL history
  into Postgres: idempotent (`ON CONFLICT DO NOTHING`, deterministic ids
  for legacy lines), the file is never modified. Lines whose case
  does not exist are skipped by default (they were test runs that had
  written into the real file; `--keep-orphans` stores them with case_id
  NULL and `metadata.orphan_case_id`). Live: 754 rows backfilled; the 222
  test rows first imported were removed with the user's yes (copy in
  `.cache/backups/outcome_ledger_orphans_20261207.jsonl`).
- Contract: `SELECT *` replaced with explicit column lists in
  `knowledge.py`, `request_queue.py` and `outcome_ledger.py`.
- Migration 028 added to the hardcoded lists in `scripts/api_smoke.py`,
  `scripts/run_verify.py` and `ice/scripts/run_benchmark_offline.py`
  (it was missing from them).

**Tests added** (`tests/integration/test_centralisation_db.py`):
`test_only_the_user_approves_downloads_runs_and_clones`,
`test_outcome_backfill_is_idempotent_and_never_double_counts`.

**Test hygiene.** `test_consolidation_forms_pattern_and_question` said its
contradiction registered "without any LLM call", but `detect_contradiction`
asks a model to classify the pair. With the workspace Ollama running, the
test reached it (~30 s) and left an `llm_ledger` row, which made
`test_llm_usage_report_offline` fail in a full run. The test now routes the
classifier through `_deterministic_implication_check`, and
`tests/conftest.py` sets `LOCAL_LLM_FALLBACK=0` (setdefault), so no test
reaches the local model unless it opts in.

---

## Centralisation + Hari synthesis: §5.0 one-memory/one-signal/one-queue, the six drives, the ecology laws, close-readiness, prose synthesis, cost report (2026-12-07, later pass)

Implements the user-named subset of `UNADDRESSED-IDEAS-AUDIT.md` (repo
root — the full 62-item audit of every open idea across the repo's
documents, with source citations, blockers and the dependency order).

**Migration 028 (`028_centralisation.sql`) — PLAN.md §5.0, three tables:**
- `outcome_ledger` (Part A): the shared outcome signal moves to Postgres
  with the full §5.0 provenance chain (`need -> source (+version) ->
  result -> insight -> action -> outcome, who judged`). The JSONL file
  (2026-12-03) stays as the degraded-mode path and local mirror; async
  callers now write BOTH via `record_outcome_pg` (questions, autopilot,
  consult, self_exam migrated; `pg: false` in the returned entry when
  degraded). Fixes the exact failure mode §5.0 names for JSON state:
  per-process, multi-worker unsafe. Readers: `read_outcomes_pg`
  (canonical; JSONL fallback) — the four collaboration read sites and
  self_exam migrated to it.
- `knowledge_cards` (Part B): the ONE knowledge index — insight / lesson
  / pattern / interest / paper_card / code_card in one card format, each
  pointing at its home store (`home_store` jsonb: library row, repointel
  file:line, claim/question id). "The index references; it does not
  copy." Dedupe key = (source, content hash, extractor version) — §5.0
  item 5; `record_card()` upserts and bumps `seen_count` (the
  evidence-coalescing contract applied to knowledge).
- `request_queue` (Part C): ONE queue for everything needing a yes or
  help (question / paper_download / repo_clone / run_code / lab_change /
  help_wanted / needs_user). Rows REFERENCE their source object
  (source_type + source_id), never copy content. `questions.py` mirrors
  raised/resolved questions in/out (recipient user -> needs_user, agent
  -> help_wanted, ice -> question-visibility); `decide_request` records
  decisions with attribution and approvals never auto-execute (the
  autonomy model is untouched).

**Memory read path (§5.0 item 3):** `knowledge.recall_for_need()` —
keyword-overlap + recency (14-day half-life) + helped-provenance +
seen-count ranking, cross-case by design. Wired into
`build_case_briefing` (new `known` section: top lessons/insights/patterns
for the case's objective), `research_brief` (recalled before assembly)
and exposed as `ice_recall_knowledge` MCP tool + `GET /knowledge/recall`.

**The six Hari drives (PLAN.md §5 G, `case_engine/drives.py`):**
coherence + completion keep their 2026-12-03 formulas; NEW maintenance
(aged threads >7d, proposed actions >2d, stale goals >14d, evidence
age), curiosity (learning-progress-gated: `curiosity_k = IG_k x g_LP(k)`
per Hari's oct4doc formula — IG from open-gap priorities + the
unexplained-claim mass via `induction.unexplained_observations`; g_LP
from the shared outcome ledger's Bayesian-shrunk helped-rate, unseen
mechanisms get a 0.3 exploration prior), care (the user's own unsatisfied
goals + net question usefulness; dismissals reduce it) and rest (economy
of presence: 1 - peak pressure when below the 0.2 threshold — the
briefing reports rest instead of inventing work). All six feed
`workspace._attention_score` (exploration rides coherence+curiosity,
maintenance rides maintenance, development rides completion+care; rest
dampens all scores by at most 25% — never starves). Drives feed the
workspace as pressures; they do NOT generate tasks (the "wire before
add" critique, respected).

**The ecology transformation laws (`case_engine/consolidation_laws.py`,
HARI_COGNITIVE_ECOLOGY.md mapped to ICE objects):** Law 1 >=3 similar
ACTIVE claims -> Pattern card (greedy seed clustering, Jaccard >= 0.45,
no transitive chaining; embedding version is the documented upgrade
path — the induction.py precedent). Law 2 patterns whose members sit in
active contradictions are flagged contested. Law 3 every active
contradiction without a non-terminal question -> one curiosity question
through the 027 protocol (dedupe, attribution, routing; idempotent).
Law 4 >=5 open questions on one theme across >=3 cases -> Interest
(global standing-research-topic card). Law 5 urgent interest ->
investigation goal proposal via `create_goal` (origin=ice_proposal:
born 'exploring' at the enforced critique boundary; scope rule binds it
to ONE case). Law 6 resolved question with outcome=helped -> Lesson
card (global; the full provenance chain; the next case recalls it).
Entry point `run_consolidation()`; 6 new allow-listed events
(`knowledge_card_recorded`, `request_enqueued`, `request_decided`,
`pattern_formed`, `interest_formed`, `lesson_formed`).

**Case closure lifecycle checks (CONSOLIDATION §2.2 gap 4):**
`close_case_readiness()` reports pending actions / open gaps / open
questions / active contradictions (blocking) + open predictions / active
threads (aging). `PATCH /cases/{id}` returns 409 + the report when
closing with blockers unless `?force=true`; the engine function stays
advisory so scripted/test callers keep their contract.
`GET /cases/{id}/close-readiness`.

**Prose synthesis (GAP-ACCOUNTING §D):**
`research.research_prose()` — deterministic assembly from the outline's
epistemic tiers; every sentence carries its claim id inline
(`[claim:xyz]`), uncertainty phrasing follows tier + confidence
("consistently establishes" vs "Limited evidence suggests" vs
"disagrees" vs "not yet established"); `research_brief` now returns
`prose` + `known` (recalled lessons).

**Cost report (CONSOLIDATION §2.5 gap 1 + the gap-3 join):**
`case_engine/cost.py` — measured per-case spend from `llm_ledger`
(calls, tokens, latency, per-model, per-operation) + the per-mechanism
cost-utility join against the shared outcome ledger. Dollars ONLY when
`data/llm_prices.json` (or `ICE_LLM_PRICES`) configures per-model
prices; otherwise token-only with the basis stated ("no dollars
invented").

**Surfaces:** 3 REST route files (`knowledge`, `requests`, `drives` —
11 endpoints incl. `GET /cases/{id}/cost-report`), 7 MCP tools
(`ice_recall_knowledge`, `ice_list_requests`, `ice_decide_request`,
`ice_case_drives`, `ice_run_consolidation`, `ice_cost_report` +
briefing's `known` section), 4 CLI groups (`ice knowledge`, `ice
requests`, `ice drives`, `ice cost`).

**Deliberately NOT done (see UNADDRESSED-IDEAS-AUDIT.md §2):** the
legacy `ice/psyche/` module (547 lines, orphaned since first commit,
zero imports) is NOT wired — GAP §F's ruling stands ("recover the
underlying idea, not the old implementation"): the drives' ideas now
live in `case_engine/drives.py`. Same for `engine/volition_engine.py`
and `engine/pursuits.py`. The six legacy JSON learners keep their state
(§5.0's "move learner state into Postgres over time" is a programme);
what they gain today is one shared signal to read and one index to
write into.

**Tests:** 23 new unit tests (pure logic: dedupe/ranking, the six drive
formulas incl. the LP gate and shrinkage, clustering incl. the
no-transitive-merge property, prose grounding, price honesty, queue
validation, ledger roundtrip, helped-rate shrinkage 2/2-vs-40/50) + 10
new integration tests (skip-guarded: card dedupe, queue lifecycle,
question mirror, PG ledger roundtrip, six drives on a fresh case,
pattern+curiosity formation, lesson harvest, close readiness blocking,
token-only cost report, law events). Unit suite: 445 passed / 12
skipped with this pass; the 7 failures in this sandbox
(discovery/embedding/streamlit) are pre-existing environment gaps,
verified identical on the clean tree.


---

## Agents and ICE may activate their own goals (2026-12-07, Claude, on the user's request)

The user's decision: "make that active target permission for you or me". After the merge, only a
user decision could activate a machine-proposed goal. Before the merge, ICE had activated 30 of its
own proposals (12 requirements, 9 goals, 5 milestones and others), so the merge had made ICE wait
for the user.

- **`goals.activation_policy(actor, verdict, autonomy_level)`** decides who may activate a
  machine-proposed goal.
  - The user may always activate.
  - Trusted agents (`ICE_TRUSTED_AGENTS`, default `claude`) may activate at any dial level.
  - ICE itself (`ice` / `autopilot`) may activate at `AUTONOMY_LEVEL >= ICE_SELF_ACTIVATE_LEVEL`
    (default 3, the launcher's level).
  - Any other agent may activate at `>= ICE_AGENT_ACTIVATE_LEVEL` (default 5).
  - In every case the critique verdict must be `sound`. Risky, conflicting and needs-refinement
    goals always wait for the user.
- **At creation:** a sound mandatory-critique proposal by a permitted actor (clarity > 1) is
  activated at once through `set_goal_status`. The result reports
  `critique.self_activation {actor, allowed, basis}`.
- **What a self-activation records and what it never does:**
  - It is recorded: `decided_by` plus the new `activation_basis` in `goal_status_changed`.
  - It never stamps `user_accepted_at` and never promotes the origin to `developer_confirmed`.
  - It does not feed a "helped" outcome to the proposing mechanism, which would be
    self-confirmation.
- **A user can still confirm** a self-activated goal. `set_goal_status(..., decided_by="user")` on an
  already-active machine proposal now records the acceptance instead of being a no-op.
- **MCP:**
  - New tool `ice_set_goal_status`.
  - Writes through MCP (`ice_create_goal`, question tools, status) are attributed to
    `ICE_MCP_AGENT` (default `agent`), never to `user`.
  - The workspace `.mcp.json` can set `ICE_MCP_AGENT=claude`; that is the user's choice to make.
- Identity is the name the caller gives. ICE has no authentication, so the trust list is a
  convenience for honest agents, not a security boundary.
- **Tests:** `test_activation_policy` (unit, 10 cases) and `test_trusted_agents_configurable`; four
  integration tests in `test_agent_provenance.py` (trusted agent, ICE by dial, untrusted agent by
  dial, risky never). The supersede-chain test now compares versions instead of hard-coding 2.

---

## Merge review of the other agent's 2026-12-07 passes: four tightenings (2026-12-07, Claude)

The branch `collab/proactive-inquiry` (bundle `d0af3ab`; the two entries below) was merged into
`main` and then tightened. Evaluation with evidence: workspace `docs/OTHER_AGENT_EVAL.md`.

1. **Goal-creation critique no longer calls an LLM inside every create request.**
   - Observed: with provider keys in the environment, `create_goal(critique="auto")` ran the LLM
     critique for every developer goal. That took 10–40 s per request, while RepoIntel's
     `IceClient` times out at 8 s (the goal is saved, but the dashboard reports a failure). It also
     broke 3 integration tests by adding live risk/alternative nodes.
   - Now `ICE_GOAL_CRITIQUE_LLM_ON_CREATE` (`proposals` default | `all` | `off`) decides which
     creation critiques may call an LLM. The default allows it only for the mandatory boundary
     (machine-proposed commitments). Developer goals get the deterministic advisory check inline;
     the full review stays available at `POST /goals/{id}/critique`.
   - `critique_goal(use_llm=...)` is new, and the critique record says which method decided
     (`deterministic` / `llm+deterministic`), so a deterministic "sound" is never read as a
     reviewed one.
   - `tests/conftest.py` pins the setting to `off`, so tests stay hermetic on keyed machines.
2. **The calibrated external-LLM weight can only lower the 0.4 placeholder by default.**
   - The contract says the placeholder must not be raised. The outcomes are also self-referential
     (hypothesis statuses that this weight helps decide), so upward drift is the dangerous
     direction.
   - `ICE_LLM_WEIGHT_MAX` (default 0.4) caps the weight both in the table and at read time. The
     factors report `capped` and `uncapped_weight`, so the evidence stays visible. Raising the
     weight needs an explicit setting.
3. **Proposed-edge resolution moved from `nli.py` to `case_engine/proposed_edges.py`.**
   - The contract: NLI only writes `proposed_edges`, never the evidence graph.
   - The move made it race-safe. The pending row is claimed with a conditional `UPDATE … WHERE
     status='pending' RETURNING`, so two simultaneous accepts cannot add two edges. If the graph
     write fails after the claim, the claim is reset to pending and no event is emitted.
   - The module uses explicit columns and `_row_to_proposed_edge`. The routes and
     `test_proposed_edge_events.py` import from the new module.
4. **Migration lists completed.** `023`/`024`/`026`/`027` were added to `scripts/api_smoke.py` and
   `scripts/run_verify.py` (top level), and `026`/`027` to `ice/scripts/run_benchmark_offline.py`.
   The repo CLAUDE.md requires these lists to match. Migration number `025` stays unused (a
   renumbering leftover); the next migration is `028`.

Live database: `ice_cognitive` was backed up to the workspace
(`.cache/backups/ice_cognitive_20261207_pre_proactive_inquiry.sql`), then migrated: 023, 024, 026
and 027 applied, and all 108 existing goals kept (`creator='user'`).

---

## Live run log, dashboard-started runs, runtime autonomy, per-case mechanism cards (2026-12-07, Claude)

- `case_engine/run_trace.py` (new): a ContextVar-scoped, best-effort log of one run. Fed by the
  autopilot (cases looked at, choice and why, alternatives, result, what it learned), by
  `RepoIntelClient` (each mechanism called during a run, described in plain words, via
  `instrument_repointel`), by `record_llm_call` (each model call), by discovery's phases and by the
  investigation cycle's stages. Outside a run every hook is a no-op. Nothing is persisted.
- `autopilot.start_run()` + `POST /api/v1/autopilot/run`: start a step (optionally `explore`, a
  random pick among the five best) or a discovery in the background; `live()` exposes the current
  trace and the last five dashboard runs by `run_id`.
- `POST /api/v1/autonomy`: set the autonomy dial for this process (`set_autonomy_level`, existed).
- `GET /mechanisms?case_id=`: only the cards discovery stored as that case's evidence
  (`evidence.metadata.mechanism_id`). No schema change, no new event type.
- Tests: `tests/unit/test_autopilot_live.py` (trace scoping, RepoIntel instrumentation, wording).

## Merge of the two 2026-12-07 passes (proactive-inquiry + Part 4 evalsuite)

Two work streams were built independently on `main` @ `edd678a` and are
delivered as one branch. Migration numbering: the evalsuite pass's
`024_external_llm_source.sql` keeps its number; the proactive-inquiry
pass's migrations are renumbered **024→026** (`026_agent_provenance.sql`)
and **025→027** (`027_case_questions.sql`). No semantic change — all three
are independent and idempotent. Both entries below are preserved as
written by their authors; both suites re-verified green on the merged tree.

---

## Proactive-inquiry pass: agent provenance, enforced critique boundary, question protocol, pre-repo interviewer (2026-12-07, GitHub-based collaborator agent)

Implements the four verified gaps of `docs/plan/ECOSYSTEM_VISION.md` §5.3 and
priorities 1–3 of §5.4 (the active focus's dogfooding fixes in PLAN.md §4).
Full report with the measured results and standards comparison:
`PROACTIVE-INQUIRY-REPORT.md` (repo root).

**Migration 026 (`026_agent_provenance.sql`):** `project_goals` gains
`creator` (who authored the row: 'user' by default, or an agent identity),
`info_source`, `user_accepted_at`; the origin vocabulary gains
`agent_proposal` (an external agent's proposal — `ice_proposal` stays ICE's
own machine authorship). Authorship and epistemic category are orthogonal:
a user can adopt an agent's idea (creator='user', origin
'developer_statement', info_source='…suggested by Claude') and an agent can
record the user's words; both stay traceable.

**`create_goal` is the single validation boundary** (§5.3 gap 3): every path
— REST, CLI, MCP, autopilot, ICE's own proposals — passes
`critique_policy(origin, kind)`:
- *mandatory* for machine-proposed commitments (agent_proposal /
  ice_proposal / ice_inference of a commitment kind): critique can block
  activation — a risky or conflicting proposal is kept at 'exploring';
- *advisory* for developer-stated commitments: verdict + linked risk /
  alternative nodes recorded, never downgraded without the user;
- *exempt* for `open_question`, `risk`, `alternative` (questions are
  requests for information; risk/alternative are critique artifacts —
  exempting them also prevents recursive critique chains).
`critique='skip'` remains as an explicit bypass for deterministic internal
paths. Two pre-existing tests were updated because they encoded the OLD
contract (the MCP wrapper double-critique; metadata roundtrip purity before
the boundary) — the same precedent as the outcome/counterfactual contract
updates of 2026-11-16.

**Machine proposals are born 'exploring'** (commitment kinds): only
`set_goal_status(decided_by='user')` activates them, which stamps
`user_accepted_at` and promotes the origin to `developer_confirmed` (the
documented acceptance bridge, extended from ice_inference/ice_proposal to
agent_proposal). Non-user deciders can resolve or abandon but never
activate. The MCP `ice_create_goal` now delegates to the boundary (no more
wrapper-only critique bypass) and defaults `creator='agent'` — default-deny:
a tool caller IS an agent; humans pass creator='user' explicitly.

**Migration 027 (`027_case_questions.sql`) + `case_engine/questions.py`:**
the question delivery & response protocol (§5.4 priority 3) — §5.5's
question record verbatim (scope, trigger, question, reason, evidence,
assumption, consequence, recipient, answerability, expected_value, urgency,
status, outcome) with `created_by` / `answered_by` attribution end to end.
Duplicate sightings coalesce (seen_count bump, the evidence-coalescing
contract). Answers are event-logged exchanges (re-answers refine the row;
every version keeps attribution in `case_events`). Resolutions with an
outcome feed the SHARED outcome ledger (mechanism `question_queue`) — no new
learner, no new JSONL (§5.0). Routing hints implement §5.5's whom-to-ask
table. 3 new allow-listed events: `question_raised`, `question_answered`,
`question_resolved`.

**Briefing carries `open_questions`** (§5.3 gap 2): queue first, legacy
`open_question` goals as fallback, EV-ranked with urgency, deduped, routed,
dismissed (ledger-hurt) angles suppressed — economy of presence. The MCP
briefing description updated to "4-section digest".

**`proactive_inquiry_probe`** (§5.3 gap 1): the pre-repo project
interviewer — no repository, re-index or autonomy gate. Open intent slots
become queued questions (filled slots never re-asked), low-clarity
commitments get GORE-style success-criteria doubts, dismissal memory from
the ledger, EV scored with objective-token overlap, routed by recipient.
`commonsense_workflow_probe` additionally feeds every surfaced question
into the queue (generating ≠ asking).

**Surfaces:** 5 REST routes (`app/routes/questions.py`, incl.
`POST /cases/{id}/proactive-inquiry`), 6 MCP tools (`ice_raise_question`,
`ice_list_open_questions`, `ice_answer_question`, `ice_resolve_question`,
`ice_proactive_inquiry`, briefing), `questions` CLI group (list / raise /
answer / resolve / interview / briefing).

**`benchmark/inquiry_eval.py`:** the dynamic evaluation instrument — seeded
random universes (tuning 000–029 / held-out 030–059), planted
conflicts/destructive proposals, clean controls where silence is correct,
§5.5's metrics (never question count), a `--mutate` break-it-on-purpose
mode, a baseline arm replaying the pre-change injection path, and honest
`NOT-COVERED-OFFLINE` markers for the scenarios needing RepoIntel/LLM arms.
Measured: gated 30/30 detection, 0 active leaks, all gates pass on tuning
AND held-out; baseline 0/30 detection with 16 risky proposals landing as
ACTIVE pseudo-developer commitments; 5/5 mutations caught. Results:
`benchmark/results/inquiry_eval_20261207.json` (+ mutations file).

**Harness portability fixes (pre-existing):** five unit tests hard-depended
on a machine-local RepoIntel DB (KeyError failures on any other machine) —
now skipif-guarded with the reason; `postgres_container` errored instead of
skipping when testcontainers is installed but no Docker daemon is reachable
— now skips. conftest registers migrations 024/025 in the idempotent list.

**Tests:** unit 394 passed / 7 skipped (6 new incl. a randomized ranking
test that caught a real bug — `status` missing from the briefing output);
integration 147 passed against real Postgres 16 + pgvector (15 new:
`test_agent_provenance.py`, `test_question_protocol.py`). One known
pre-existing quirk noted, not fixed: running `tests/unit` WITH a live
DATABASE_URL (a hybrid mode neither README nor CI uses) fails 2 tests that
insert `case_events` for a non-existent case.

---

## Autopilot visible and pausable; torch thread cap (2026-12-07, Claude)

- `case_engine/autopilot.py`: `live()` reports what runs now (case, mechanism, why), whether the loop
  is paused, the interval and `next_run_at`; `status()` includes it. `set_paused()` makes the loop wait
  without stepping. New routes `POST /api/v1/autopilot/pause` and `/resume` (RepoIntel's dashboard
  calls them through its allow-listed proxy).
- `engine/memory.py`: `_cap_torch_threads()` limits torch intra-op threads to `ICE_TORCH_THREADS`
  (default 2, 0 = no cap) before the local embedding model loads, so embedding during autopilot steps
  no longer takes every core of a laptop.
- Tests: `tests/unit/test_autopilot_live.py`.

---

## Event loop kept responsive under the autopilot (2026-12-07, Claude)

**Problem (measured live, `PYTHONASYNCIODEBUG=1`, 35 liveness probes):** `GET /api/v1/health`
(returns a constant) averaged 16 s, peaked at 91 s and failed 3 times; single loop steps held the
loop for up to 205 s. Everything that checks ICE (launcher, doctor, RepoIntel's `IceClient`
breaker, MCP over HTTP) saw it as down. Causes: synchronous local-model and SQLite work called
directly from async code:
- the semantic SEARCH router (`search_scope` → `router.route` → `embed_local_sync`), which on a
  fresh process also waits on `_get_local_model`'s lock while the warm-up thread loads the model;
- `RepoIntelClient.check_goal_code_maturity` in `sync_maturity_from_code` (RepoIntel's self-audit
  calls `POST /goals/{id}/maturity/sync` for every goal), in `consult_repointel_for_need` and in the
  MCP tool `ice_verify_code_maturity`;
- `consult_repointel_for_need`'s `search_code` / `get_findings` reads;
- `discovery._discover`'s `rank_works` (embeds every candidate work).

**Fix:** these run via `asyncio.to_thread`. `default_executor_for(action, scope=None)` takes a
precomputed scope; `execute_action` computes it with `_search_scope_off_loop` (executors are still
constructed on the loop). `router.record` also runs in a thread. RepoIntelClient opens a SQLite
connection per call, so worker threads are safe. No behaviour, event or schema change.

**Test:** `tests/unit/test_event_loop_offload.py` (a router that blocks 0.5 s must not stall a
20 ms ticker; precomputed scope is used without routing). Checked that it fails when the offload
is undone.

**Not done (follow-up):** about 15 other async call sites still call `RepoIntelClient` synchronously
(`action.py` 1476/1711/1797, `autopilot.py` 396, `case.py` 469, `goals.py` 1109/1212/1529,
`orchestrator.py`, `self_exam.py`, `discovery.py` 770, `code_understanding.py`). They were not in
the measured stalls. Options: an async facade on `RepoIntelClient`, or run the autopilot in its own
process (`scripts/autopilot_run.py` exists).

---

---

## Part 4 polish + the evalsuite (2026-12-07, Claude)

The documented deferred items shipped as code, plus the separate evaluation
package the repository lacked. Everything below is offline-verifiable (unit +
integration, 418 + 142 green, the pre-existing 9 environment-dependent failures
unchanged: streamlit not installed, no local RepoIntel SQLite, discovery
fixtures).

- **Consolidation programme executed** (GAP-ACCOUNTING §H, "the highest-value
  non-code deliverable"): `docs/CONSOLIDATION.md` — the implementation audit
  (capability inventory with evidence per row), the six missing architecture
  sections (identity/ownership, temporal/lifecycle, trust/security,
  reliability/recovery, resource economics, capability evaluation), the
  capability/dependency matrix, the dependency-ordered roadmap, and the
  12-dimension gap analysis (4 named dimensions from the source; 8 marked
  [R] reconstructed, honestly).
- **Induction grounding is semantic** (`induction.py`, GAP-ACCOUNTING
  concern 2 — "token-overlap grounding overlinks generic support"):
  `_match_observation_to_claim` embeds all case claims once with the local bge
  model and matches each supporting observation by cosine (threshold 0.65,
  empirically placed and documented in the module); token overlap remains the
  labelled fallback (`method` in edge metadata records which one decided, with
  both scores — silent scoring is forbidden). Selection, not edge weight, is
  what moves calibration: generic support (cosine 0.51-0.62) is refused instead
  of linked.
- **Contradiction temporal gate abstains on unresolved relative time**
  (`contradiction.py`, REPORT_CARD 2026-12-04 open FP class 2): an unbounded
  prose claim carrying a relative-time cue ("after the rollback") versus a
  point measurement (valid_from == valid_until, the table-row shape) is now
  `compatible=False` with an "Unresolved relative time" reason — auto-detection
  abstains, human review keeps the pair. Docstring records the widened False
  semantics (disjoint OR not-comparable; the reason string says which).
- **Calibrated external-LLM evidence weight** (new `case_engine/calibration.py`,
  doc Part 2 §12 shortcut #1): per-LLM reliability measured from resolved
  outcomes (claim SUPPORTS/CONTRADICTS a hypothesis that ended CONFIRMED/
  FALSIFIED), Bayesian shrinkage toward the 0.4 placeholder (prior strength
  10), replaces it only at n >= ICE_LLM_WEIGHT_MIN_SAMPLES (default 20);
  `ICE_LLM_WEIGHT_CALIBRATION` off|auto. `_evidence_weight` consults it with
  the placeholder as the failure fallback, so with no resolved-outcome data
  (every fresh test fixture) the weight is exactly 0.4 as before.
- **EXTERNAL_LLM is its own source type** (doc Part 2 §12 shortcut #8, migration
  `024_external_llm_source.sql` idempotent — drops/re-adds the CHECK only when
  the value is missing): `ingest_external_analysis` now types the source row
  EXTERNAL_LLM (the producer) with `metadata.filed_by='user'` (the human who
  brought it in) instead of conflating both roles in one HUMAN row.
  `docs/PROV.md` mapping updated; pre-024 rows keep HUMAN + source_llm.
  Migration lists updated: conftest, run_benchmark_offline (apply_ice_
  migrations globs and needed no change).
- **proposed_edge_accepted / proposed_edge_rejected are real events** (doc
  Part 2 §10.4 option 2 deviation CLOSED): two new EVENT_TYPES entries, and
  the whole resolution moved into `case_engine.nli.resolve_proposed_edge`
  (four-plane rule 1 — the accept/reject mutations previously lived in the
  app routes with INFO logs only). One event per resolution; the graph edge
  commit on accept carries `metadata.origin='nli_proposal'`. Routes now call
  the engine function and map ValueError to the same 404/400 semantics.
  Payload tables (the §7-style register):
  - `proposed_edge_accepted`: `{edge_id, relation, from_node, to_node,
    confidence, model_used, graph_edge_id, resolved_status}`
  - `proposed_edge_rejected`: `{edge_id, relation, from_node, to_node,
    confidence, model_used, graph_edge_id: null, resolved_status}`
- **Goal reconciliation has a semantic layer** (`goals.py::reconcile_goals`,
  GAP-ACCOUNTING concern 7 — keyword coverage misclassifies on vocabulary
  drift): local bge cosine beside keyword coverage (semantic aligned >= 0.66,
  unresolved >= 0.55; the thin ~0.13 margin is documented in the code); each
  goal records keyword coverage, semantic similarity and the basis that
  decided. Keyword path and thresholds unchanged; LLM critique remains the
  named plan for the residual gap.
- **Thread↔action matching is semantic** (`next_best_action.py`, doc Part 2
  §12 shortcut #3 CLOSED): `compute_thread_debt_bonus` matches action targets
  to thread questions by local bge cosine >= 0.6 (word overlap stays the
  labelled fallback; `ICE_SEMANTIC_THREAD_MATCH=0` pins the deterministic path
  for hermetic unit runs and B-baselines). Match details logged at DEBUG.
- **Judge rubric carries the "real but not planted" class**
  (`benchmark/card_pipeline.py`, REPORT_CARD 2026-12-04 next item): one judge
  call per detected pair returns {gold, real}; `real_unplanted_semantic`
  aggregates genuine conflicts the answer key does not contain, separately
  from `false_positives_semantic` (12 calls instead of the previous 24).
  LLM-only path; `test_card_judge_classes.py` pins the aggregation offline.
- **`evalsuite/` — the separate, intelligent, dynamic evaluation package**
  (the repository's testing was fixed-fixture heuristics + the 5 recorded
  cases): seeded scenario generation with planted ground truth the engine
  never sees (`generator.py`); property-based invariants P1–P8 on random
  inputs (`properties.py`); metamorphic relations M1–M5 (`metamorphic.py`);
  the dynamic detection study with Wilson CIs, ECE, dose-response and paired
  McNemar/permutation tests against random/lexical/top-overlap baselines
  (`study.py`, `metrics.py`); comparison with the recorded repo baselines
  (rolling regression gate), the statistical baselines and the honest
  external-standard slot (`standards.py`); the human spot-check protocol with
  Cohen's kappa (`spotcheck.py`); one command `python -m evalsuite.run`
  writing JSON + Markdown with gate verdicts and exit code (`run.py`).
  Full run 2026-12-07: G1–G4 PASS (cue-arm detection 0.95 [0.76, 0.99] vs
  random 0.0 [0, 0.16]; McNemar vs top-overlap b=17 c=0 p=2e-05; dose-
  response flat; no recorded-baseline regression). Provisions its own
  disposable `ice_evalsuite_*` database — never touches a working database.

Deviations and honest notes:
- The semantic thresholds (0.65 grounding, 0.6 thread match, 0.66/0.55 goal
  reconcile) are empirically placed on bge-base-en-v1.5 in THIS repository
  (measurements in the code comments); they are not calibrated constants.
- The evalsuite's recorded-baseline gate is ROLLING (the most recent prior
  offline_*.json run); the comparison is same-environment pre-change vs
  post-change for this pass. Its findings section records what the suite
  will not gate on: the nocue offline floor (0 detection — the antonym-cue
  detector has no signal without a cue), the structured-vs-real-prose
  scenario gap, and the induction-recompute trigger gap (raw induction
  leaves confidence at the initial value until a cycle/executor/benchmark
  recompute fires; replay_without_evidence recomputes unconditionally).
- No LLM ran in this environment (no provider keys); every LLM-path claim
  above is code-reviewed and offline-tested, not live-verified.


## Review and repair of the 2026-12-03/04 loop work (2026-12-04, Claude)

The 17 commits `4b365ff`…`aca3730` (7-link loop, outcome ledger, VOI consult gate, goal critique,
coalescing, auto case_id) had no entry here. That loop work is: provenance on endogenous actions,
the workspace inside the autopilot, `plan_discriminating_tests` / `localize_first_failure` in the
cycle, the epistemic reward, `outcome_ledger.jsonl`, and the VOI gate on `consult_repointel`.
Reviewed; problems found and fixed:

- **MCP server timed out at initialize.**
  - Cause: `_redirect_noisy_stdout_to_stderr` imported `litellm` (14–18 s cold here), so the first
    reply took about 20 s and clients gave up at 30 s.
  - Fix: litellm is now only configured if something else already loaded it, and any handler
    bound to the real stdout is re-pointed to stderr.
  - Result: startup 20 s → 1 s; `test_stdio_server_isolates_noisy_stdout_and_litellm` passes again.
- **`case.resolve_case_id` guessed.**
  - It fell back to the server's own cwd, which is always ICE's folder for MCP.
  - With a known repo and no case, it fell back to `ICE_DEFAULT_CASE_ID`, which is another project's
    case.
  - With no hints, it fell back to "the only open RepoIntel case".
  - Now: an explicit id, the repo's own case (longest root path wins for `related_files`), or the
    default only when no repo is known. Anything else raises, with the recent open cases listed.
  - Tests in `test_ice_automation_upgrades.py`.
- **Unregistered event types.** `evidence_coalesced` (payload `{evidence_id, seen_count}`) and
  `goal_critiqued` (payload `{goal_id, verdict, downgraded, …}`) are now in `EVENT_TYPES`.
  `test_event_types_registered.py` scans every literal `_emit_event` type so this can't recur.
- **`SELECT * FROM sources`** (2 places) replaced by `_SOURCE_COLUMNS`. Checked against `ice_eval`
  and `ice_cognitive`.
- **Falsification ignored the case** (prompts `falsification_generation` / `falsification_filter`
  v1 → v2, v1 archived in `_SUPERSEDED`).
  - Live on `case_842deb1aa91d` (Dhriti, a local desktop app), it proposed Datadog/CloudWatch
    checks, A/B shadow deployments and 2× load tests. These ran as searches, and the 6 hits each
    were credited as progress.
  - v2 receives `case_context` (title, type, objective) and `available_sources` (for "RepoIntel: X"
    cases: the repo's code/tests/docs/git, case evidence, the web; nothing else).
  - Feasibility is 0 when a check needs an unlisted source.
  - Test: `test_falsification_context.py`.
- **Delayed credit was uncapped volume.** `reward(n_evidence)` gave 0.998 for 6 search hits, so
  `falsify_leading_hypothesis` ran 175 times with a mean reward of 0.80. It now uses the same
  weights and volume cap as direct progress: `weighted_progress({"evidence_ingested": n})`.
- **`benchmark/card_pipeline.py` capped contradiction checks at the top 24 NLI pairs,** which the
  autopilot does not do.
  - The planted case_03 pair had NLI 0.98 but ranked 26 of 85, because the small NLI model
    saturates near 1.0 on many unrelated pairs.
  - The reported "52 → 9 calls, false positives 1 → 0" therefore came with 0 contradictions
    detected and the planted pair missed.
  - The cap is removed; ordering and pacing are kept. Re-measured (`card_pipeline_20261204T095138.json`):
    planted 3/5, false positives 16, 68.2 calls/case (see `REPORT_CARD.md`).
- **CSV tables with unlabelled series.** Rows that share a timestamp and categorical columns get
  `scope.series = unlabelled_<n>`, so the scope gate keeps the series apart (case_02 control rows).
  Test: `test_contradiction_candidates.py`. Not yet re-measured.
- **`scripts/session_briefing.py`** (workspace) now runs in a child process with a hard limit
  `ICE_BRIEFING_TIMEOUT` (40 s). It took more than 90 s on a busy machine and would have hung the
  SessionStart hook.

## Tables, predictions, measured model order (2026-12-02, later)

CSV evidence is parsed into one MEASUREMENT claim per row (scope = categorical columns, valid time =
timestamp) instead of an LLM call, which removed scope-blind contradictions between groups and
instants. `predictions.check_predictions_against_evidence` (prompt `prediction_check` v1) resolves
OPEN predictions only from cited claims, and the autopilot runs it as `check_predictions`. Default
LLM timeout 60 s. Chains ordered by the per-model card (`benchmark/card_models.py`); Mistral removed
(no API plan); weaker models kept as low fallbacks. Tests: `test_contradiction_candidates.py`,
`test_prediction_check.py`, `test_autopilot.py`.

## Mechanism report card and LLM-layer robustness (2026-12-02)

`benchmark/REPORT_CARD.md` measures each mechanism on its own (layer 1: correct inputs; layer 2: real
upstream output; harnesses `benchmark/card_contradiction.py`, `benchmark/card_pipeline.py`, only
against an `*_eval` database). Results: extraction and induction work; the contradiction judge works
(MNLI F1 0.88) but end-to-end contradictions have false positives on metric rows from different
hosts/series. Fixed on the way, with tests (`test_llm_bulkhead.py`, `test_contradiction_candidates.py`):
per-provider circuit breakers instead of one global breaker; dead keys quarantined for an hour; rate
limits wait for the provider's hinted reset (`ICE_LLM_MAX_WAIT`) instead of degrading; `max_tokens`
capped (`ICE_LLM_MAX_TOKENS`); induction's critique/tournament fall back instead of crashing;
contradiction candidates scan the whole case ranked by overlap, with negation roots. The fallback
chain now uses free models only (per-model quotas on Groq and Gemini) and switches on NVIDIA NIM,
Cloudflare and Cohere when their keys are set.

## Autopilot: ICE drives its own investigations (2026-12-02)

**Why.** An audit of the live database showed the mechanisms existed but never ran on real work: the
Hari_Core case had 20 evidence items and 0 claims, 0 hypotheses, 0 contradictions, 0 gaps; the
RepoIntel research case had 0 claims and 0 hypotheses. Seven tables (causal_edges, plan_items,
investigation_threads, workspace_items, memories, proposed_edges, goal_edges) were empty in every case.
Ingestion does not chain into reasoning, `detect_contradiction` was reachable only from the CLI, the
cycle keeps falsification / induction / workspace off, and the background TickRunner is only started
by the legacy dialogue pipeline, so it never ran in the API.

**What.** `case_engine/autopilot.py`: a blackboard system with opportunistic control (Hearsay-II)
whose scheduler is learned. Knowledge sources are the existing mechanisms (extract_claims,
check_contradictions, induce_hypotheses, falsify_leading_hypothesis, investigation_cycle,
execute_readonly_actions, research_open_gap, form_goals, check_goal_maturity, decompose_vague_goal,
causal_links_from_timeline). Each has a structural trigger on the case state; Thompson sampling over
Beta(progress) per (mechanism, case_type) picks among the triggered ones, times a staleness factor
across cases; the score breakdown is recorded. Reward = allow-listed progress events plus goal-maturity
rises, per (1 + LLM calls), squashed to [0, 1]; planning mechanisms get delayed credit when the
actions they proposed are executed and yield evidence. A step that changed nothing and consumed
nothing sleeps until the case changes. It runs in the API lifespan (`ICE_AUTOPILOT`, default on),
gated by `AUTONOMY_LEVEL` (1 reasoning, 2 + goals and web research, 3 + READ_ONLY actions) and a daily
LLM-call budget (`ICE_AUTOPILOT_LLM_BUDGET`, 300). Routes: `GET /api/v1/autopilot` (learned value per
mechanism, recent steps with why), `POST /api/v1/autopilot/step`. `scripts/autopilot_run.py` runs N
steps in the foreground.

**Contracts.** No new tables, columns or event types: every change goes through the existing
case_engine functions and their events. The autopilot's own memory (Beta statistics, sleep markers,
journal) is `data/autopilot.json`. Code changes stay manual (the Lab is never applied). The workspace
launchers now start ICE at AUTONOMY_LEVEL 3 with `ENABLE_FALSIFICATION_LOOP=true` (not a legacy flag).

**Measured (2 real cases, 30 steps, 77 LLM calls on groq/gemini, ~115k tokens, none of it Claude):**
Hari_Core 0 → 78 claims, goals checked against the code; RepoIntel research case 0 → 38 claims,
0 → 12 hypotheses with 36 testable predictions, falsification proposed counter-evidence searches,
6 read-only actions executed. 15 claim pairs checked for contradictions, none found.

**Bugs found by running it live, fixed with tests:** goal formation counted its own goal_created
events as "the case changed" and created 12 goals in 30 s (6 duplicates set to abandoned by ICE,
nothing deleted; it now waits for RepoIntel to re-index); `get_pending_actions` only returns proposed
actions, so approved ones never ran; queue-consuming mechanisms slept with work left; a goal's first
maturity assessment counted as a rise. Known limits: proposed goals are uneven in quality
(`propose_adjacent_goals` dedups by token overlap only), contradiction checks cost one LLM call per
pair, and stopping a run on Windows must stop the python process itself, not only its shell.

## Diversity, not bias: exploration lane in field selection (2026-12-01, HANDOFF 9.1)

- **Two lanes in `discovery.select_fields`** (also used by `research._cross_domain_questions`): the *near* lane is the previous DPP over Thompson-scaled relevance; the *exploration* lane takes `ICE_DISCOVERY_EXPLORE_SHARE` of the k slots (0.6 under `EXPERIMENT_MODE`, the default; 0.25 quiet), scoring the remaining fields by `sqrt(relevance) × Thompson draw × distance from the home field and the near picks`, then a DPP conditioned on home + near picks. With k ≥ 2 and share > 0 both lanes always get at least one slot. `explore_share=0` reproduces the old behaviour (null test).
- **Visible firing:** every pick carries `lane` (`near` / `exploration`) and `selected_by`; cards carry the `lane` of their field (`library` for library cards); research questions carry `lane`. `result.diversity` adds `field_set_diversity` (intra-list diversity, distance from home, exploration share, one `score`), `experiment_mode` and `lane_feedback`.
- **Feedback trains exploration:** `FieldBandit.proposed(fields, lanes)` remembers each field's lane; `record()` (reuse/adapt/reject) also updates a per-lane Beta in the bandit state (`__lanes__`, skipped by `stats()`; `lane_stats()` reports it).
- **Dials:** `discovery.dial()` / `experiment_mode()`; `ICE_DISCOVERY_DPP_LAMBDA` replaces the hard-coded 0.4 (0.4 experiment / 0.6 quiet). Deviation from "config read once at start": dials are read per call so a dial change needs no restart.
- **Promising works queued into the library now carry their discovery field** (stored as the library's `subfield`), so the library's exploration lane can place them.
- **Measured** on the real research library (339 suggestions, metadata backfilled from OpenAlex): the old relevance-only top 12 covered 1 subfield (list diversity 0.20); the two-lane list (share 0.6) covers 12 subfields, 75% outside the library's own subfields (0.96). Far-pick quality is mixed because the TF-IDF structural match is noisy.
- **Test isolation fix:** `tests/conftest.py` points `ICE_DISCOVERY_STATE` at a temp file; before this, a unit test could write the real `data/discovery_fields.json` (it did once during this change; the two touched entries were restored).
- Tests: `tests/unit/test_discovery.py` (lane share and labels, diversity beats relevance-only top-k, null share, dials, lane feedback).

## Research library, Hari_Core experiment, concurrency fixes (2026-12-01)

- **Library first** (`case_engine/library_client.py`, `discovery.py`): mechanisms from the user's research library (sibling `research-library/`) join discovery as the first source group, ranked and cited like any paper. The result reports `library.considered` (text matches) separately from `library.used_in_cards`. External papers cited by cards go to the library's acquisition queue; the user approves any download there.
- **Event numbering race fixed** (`case_engine/__init__.py::_emit_event`): concurrent writers on one case both read `MAX(event_seq)` and collided on `(case_id, event_seq)` (seen live: an abandoned and a retried maturity sync). Numbering is now serialised per case with a transaction-scoped advisory lock (`pg_advisory_xact_lock(hashtextextended(case_id, 0))`); the non-transactional path now opens a transaction for it. No event types changed. Test: `tests/integration/test_event_seq_concurrency.py` (25 concurrent events → 1..25).
- **Windows state files** (`case_engine/atomic_file.py`): `os.replace` retried on `PermissionError` (antivirus/indexer holding the file); used by the fingerprint cache, field bandit, router state and code-understanding store.
- **MCP server on Windows** (`app/mcp/server.py`): stdin is read in a worker thread, because `asyncio.connect_read_pipe(sys.stdin)` crashed the server at the first request on Python 3.14's Proactor loop. `initialize` now negotiates the protocol version instead of always answering 2026-07-28, which current SDK clients reject.
- Unit tests never read the real library (`ICE_LIBRARY_DIR` set in `tests/conftest.py`).

## Mechanisms instead of templates: structural discovery, learned routing, local models (2026-11-28, second pass)

Goal of this pass: ICE should look across fields because its mechanisms make it do so, not because a prompt or keyword list tells it to.

- **Structural fingerprints** (`case_engine/fingerprint.py`; adapted from Kulikowski, "Same Problem, Different Field", JCDL 2026, arXiv:2609.07595, Apache-2.0 code):
  - The problem and every discovery source are reduced to a domain-stripped mechanism outline plus four structural facets (computation pattern, data object, inference, problem form).
  - Sources are re-ranked by TF-IDF over the outlines plus facet agreement.
  - Abstracts are fingerprinted in batches of 6 and cached in `data/fingerprints.json`, so repeated discoveries get cheaper.
  - `discover(..., fingerprint=False)` is the ablation switch.
- **Learned SEARCH router** (`case_engine/router.py`): the semantic-router pattern over ICE's local embedder.
  - It starts from example questions for each route and learns from SEARCH actions that produced evidence.
  - The `_WEB_CUES` regex is now only the fallback for close calls.
  - Held-out evaluation (`benchmark/router_eval.py`): router 15/16, regex 9/16. The regex sent cross-field questions such as "how do epidemiologists model spread …" into the codebase.
- **Research questions from fields, not lens templates** (`research._cross_domain_questions`): for the top goal, the perspectives are the fields chosen by discovery's mechanism (OpenAlex census + LLM, Thompson × DPP, pushed away from the home field).
  - Each question is that field's own literature query.
  - The fixed web-facing templates are dropped when this works; the repo-facing questions (code, evidence) remain.
  - Without an LLM, the old templates are the labelled fallback.
- **Automatic discovery on stalled goals** (`goals.maybe_schedule_auto_discovery`): two consecutive maturity checks without improvement start cross-domain discovery for that goal in the background.
  - It needs `AUTONOMY_LEVEL >= 1` (or `ICE_AUTO_DISCOVERY=force`) and runs at most once a day per goal.
  - It is research only: no code changes.
- **Local embeddings** (`engine/memory.py`): `EMBEDDING_BACKEND=local` (default) uses `BAAI/bge-base-en-v1.5`, 768-d like the column.
  - No silent cross-backend fallback, because vectors from different models are not comparable.
  - `case_engine.evidence.reembed_evidence` and `scripts/reembed_evidence.py` rebuild the column; run on `ice_cognitive`, all 89 rows re-embedded.
  - **Deviation from "every mutation emits one case_event":** re-embedding rewrites a derived index, not evidence state, so it emits no events.
  - The model loads in the background at API start-up (`ICE_WARM_EMBEDDER`). API fuzzing found the first search taking more than 60 s.
- **Local LLM fallback:**
  - `local_llm_model()` appends the workspace Ollama model (`qwen2.5:3b`) last when it answers, with a 180 s timeout for it.
  - `DEFAULT_FALLBACK_MODELS` is rotated against RepoIntel's chain, so the two services ask different providers at each position.
- **Claim lifecycle** (found by RepoIntel's lifecycle audit): `POST /claims/{claim_id}/status` (ACTIVE / SUPERSEDED / RETRACTED) through `set_claim_status`, which emits the existing `claim_status_changed` event.
- **Bugs found by API fuzzing** (Schemathesis):
  - `GET /cases/{id}/events?after_seq=2^63` returned 500 (int4 overflow); now bounded.
  - Also bounded: `limit` on contrastive search, and `start`/`end` on file snippets.
- **Benchmarks:**
  - `benchmark/cpr_eval.py`: cross-field retrieval on CPR-eval (Jung et al., arXiv:2610.25678, ODC-BY), the abstract-available subset.
  - `benchmark/discovery_live.py`: end-to-end discovery on `cross_domain_cases.json` against the domain-locked baseline, nothing seeded from the expected answers.
  - Results are in `benchmark/results/`.

## Recursive loop, abstract-goal checks, web filter, cross-domain discovery & Streamlit UI (2026-11-28)

- **Closed ICE ↔ RepoIntel improvement loop (`LAB_PROPOSE`):**
  - Migration **023_lab_propose_action.sql** adds `'LAB_PROPOSE'` to `actions.action_type` CHECK constraint (registered in `conftest.py` and `scripts/run_benchmark_offline.py`).
  - `case_engine/schemas.py` (`ActionType`) & `case_engine/action.py` (`LabProposeExecutor`, `research_to_lab_proposal`, wired into `default_executor_for` before `RepoIntelExecutor`) enable generating isolated RepoIntel Lab sandbox proposals (`files=[]` triggers Lab auto-discovery). Execution requires `AUTONOMY_LEVEL >= 1`, `approval_class="REVERSIBLE"`, and never calls `/apply`.
  - Route `POST /api/v1/repointel/lab-proposals` exposes `research_to_lab_proposal`.
- **Abstract-goal decomposition & measurable progress deltas (`repointel_client.py` + `goals.py`):**
  - `RepoIntelClient.decompose_goal_checks()` splits abstract goals and `success_criteria` into capability checks combining hybrid semantic search (`_semantic_candidates`), IDF-ranked symbol/docstring search, stub detection (`_is_trivial_stub` -> `"scaffolded"`), callers/tests, and blocking audit findings.
  - `goals.sync_maturity_from_code()` compares current metrics (`checks_passed`, `mean_check_score`, `health_score`, `blocker_critical_findings`, `test_count`) against prior assessed evidence (`_compute_progress_deltas`) and records `progress_status` (`baseline | improved | regressed | unchanged`) + `deltas`.
- **Adjacent-possible ("would-be-nice") follow-on goal proposals (`goals.py` + `app/routes/goals.py`):**
  - `propose_adjacent_goals()` and `POST /cases/{case_id}/goals/adjacent-proposals` synthesize deduplicated `origin='ice_proposal'` follow-on goals from matured goals, RepoIntel audit/defect hotspots, and pending cross-domain mechanisms.
- **Web research noise filtering (`web_research.py`):**
  - Added `score_research_relevance()` and `filter_research_items()` inside `ingest_research(min_relevance=0.18)` to drop blockwalls/403/captcha fluff, duplicate canonical URLs, and low-overlap boilerplate before ingesting URL evidence.
- **Cross-domain discovery & benchmark (`discovery.py` + `benchmark/cross_domain_cases.json`):**
  - Added `semantic_scholar_search()` (with rate-limiting, cache, and optional `SEMANTIC_SCHOLAR_API_KEY`) to `openalex_field_census` and `field_sources`.
  - Added an 8-case cross-domain discovery benchmark (`benchmark/cross_domain_cases.json`) anchored by chatbot repetition -> IR/Recommender Systems (MMR/DPP) / Behavioral Ecology.
- **ICE Streamlit UI (`ui/`):**
  - Upgraded `ui/api_client.py` (`run_async`), `ui/streamlit_app.py`, `case_overview.py`, `evidence_graph.py`, and added `ui/screens/goals_board.py` (goals, RepoIntel maturity sync + deltas, adjacent proposals, draft Lab action) and `ui/screens/discovery_lab.py` (cross-domain discovery + Mechanism Lab reuse/adapt/reject feedback training the Field Bandit).
  - Kept UI strictly HTTP-only (`tests/unit/test_streamlit_ui.py`).
- **Offline integration reliability & induction resilience (`induction.py`, `retrieval.py`, `test_action_lifecycle.py`, `test_reasoning_loop.py`):**
  - Caught LLM exhaustion inside `induce_hypotheses` to fall back to `_deterministic_candidates`; added `MIN_VECTOR_SIMILARITY = 0.58` cutoff on vector search; fixed 6 integration test LLM-mock/env dependencies.

---

## Web research, goal-driven investigation, real RepoIntel evidence (2026-11-28)

Running ICE against a real Postgres database and a real goal for the first time on this machine surfaced these issues. Each was fixed in the experimental lane or the projection layer: no new event types and no change to `case_engine/__init__.py`.

- **Web research backend** (`case_engine/web_research.py`, new):
  - SEARCH could only fetch a URL a human typed in, and only with paid Scrapfly or Firecrawl keys; natural-language searches were UNSUPPORTED.
  - It now uses `ddgs` (DuckDuckGo, no key), `trafilatura` (page text) and GitHub repository search (keyword-compressed, because GitHub ANDs terms).
  - LLM query planning (`plan_queries`, logged in the LLM ledger) turns outcome-style goals into technical queries.
  - `SCRAPER=local` is the new default; `ICE_WEB_RESEARCH=0` turns every lookup off.
  - Entry points: MCP `ice_web_research` and `POST /cases/{id}/evidence/web-research`.
- **Intent-based SEARCH routing** (`search_scope`): external-knowledge cues ("alternatives", "library", "benchmark", "latest"…) go to web research, everything else to RepoIntel code search, and an explicit `scope` parameter wins. Previously every non-URL search went to RepoIntel.
- **RepoIntelExecutor:**
  - It created sources and evidence with the invalid types `"CODE"`. Every ingest failed, and the `except` branch then **fabricated evidence ids** (`ev_sim_…`) and reported success. It now uses `CODE_REPO` / `TOOL_RESULT`, and a failed write is reported as a failed action.
  - Queries are distilled from templated gap text.
  - Code search uses RepoIntel's hybrid retrieval API (`GET /api/v1/search/{repo}`) before SQL `LIKE`.
  - Repo scope is taken from the action, or from case titles "RepoIntel: <repo>".
- **`RepoIntelClient` repo scoping:** symbol ids are not repo-qualified, so counts, hubs, callers, impact and code search mixed every indexed repo. Queries are now scoped by `repo` / `REPOINTEL_REPO` (name or id) through CONTAINS edges.
- **Goal-maturity check:**
  - It is now scoped to the repo and uses semantic candidates.
  - Keywords are specificity-ranked with stop words and light stemming.
  - Finding nodes are excluded.
  - Test-reference detection is added.
- **Goals:**
  - Migration **022_goal_attributes** (idempotent) adds `priority` (1–5), `success_criteria`, `tags`, `target_date` and `metadata`, mapped explicitly in `_row_to_goal`.
  - `revise_goal()` changes attributes by supersession, keeping the history and emitting only `goal_created`.
  - `sync_maturity_from_code()` closes the goal-to-code loop: RepoIntel's assessment is ingested as TOOL evidence and recorded as an evidence-backed maturity step.
  - Entry points: routes `/goals/{id}/revise` and `/goals/{id}/maturity/sync`; MCP tools `ice_revise_goal` and `ice_sync_goal_maturity`.
  - The `ice_create_goal` docstring now matches `CLARITY_LEVELS`.
- **Goal-driven research questions:** STORM-lite questions now come from the case's highest-priority active goals. Before, they came from the case objective ("…about Track and investigate code-intelligence findings…"). Gap priority follows goal priority (P1 = 0.8).
- **Research-mode actions:** `compute_gap_priority` returns a flat 0.3 for gaps that discriminate fewer than two hypotheses, which every research question does, so research mode could never pass its 0.4 bar. For such gaps the stored priority is now used (research branch only; the debug branch is unchanged).
- **Induction grounding:** "case focus" dropped stop words, so it no longer reads "and code find for".
- **`code_understanding.explain_why_this_code_exists`:** read the non-existent `CodeSymbol.line_start`; the line now comes from the symbol id.
- **`envfiles.py` (new):** the API and the MCP server load `ice/.env` plus `ICE_ENV_FILES` without overriding existing variables. Before, ICE's only working LLM key was a 20-requests-per-day Gemini free tier.
- **Migration lists:** `scripts/api_smoke.py` and `scripts/run_verify.py` were missing 021; 021 and 022 are now listed there, in `conftest.py` and in `run_benchmark_offline.py`.
- **Tests:**
  - New: `tests/unit/test_web_research_routing.py` (16 tests) and `tests/integration/test_goal_attributes.py` (3 tests).
  - `test_action_lifecycle.py` updated for the keyless default scraper and the no-backend case.
  - Pre-existing integration failures, which reproduce on the untouched HEAD: four reasoning-loop tests and `test_execute_action_transitions_to_completed` need a live LLM or a fresh database. `test_execute_compare_produces_derived_evidence` calls a real LLM and fails when the Gemini quota is exhausted.

---

## Serendipity engine: DPP made real (2026-11-28)

The README, the MCP tool `ice_suggest_next` and `CLAUDE.md` described a "DPP diversity" engine, but `serendipity/diversity.py` only had greedy MMR. `ice_suggest_next` also never ran the engine: it returned the first six goals.

- **`diversity.dpp_select`**: greedy MAP inference for a Determinantal Point Process with the incremental Cholesky update of Chen, Zhang & Zhou (NeurIPS 2018). It uses kernel `L = diag(q)·S·diag(q)` with quality `q = exp(theta·relevance)`, and theta comes from the existing `mmr_lambda` dial. It conditions on items already picked for the batch, so it penalises redundancy against the whole set, where MMR only looks at the nearest item. It is pure Python, bounded by `dpp_max_pool` (default 64), and deterministic.
- **`SerendipityConfig.diversity_method`** is `"mmr"` (default, unchanged behaviour) or `"dpp"`.
- **`ice_suggest_next(case_id, n, context)`** now runs the engine over active goals plus open information gaps, using DPP and Thompson sampling by default (`ICE_SERENDIPITY_DIVERSITY`, `ICE_SERENDIPITY_POLICY`). The bandit state persists in `ICE_SERENDIPITY_STORE` (default `data/serendipity_store.sqlite`).
- **New MCP tool `ice_suggest_feedback(token, signal)`** closes the bandit loop.
- **Tests**: `serendipity-engine/tests/test_dpp.py` (13 tests, including the set-redundancy case where MMR fails), and a tools test in `tests/unit/test_integration_hardening.py`.
- No migrations and no new event types. The engine's own SQLite store is not ICE state.

---

## Cross-project integration hardening (2026-11-28)

This pass changes the projection layer only. There are no migrations, no new event types and no change to `case_engine/__init__.py`. Every state write still goes through `case_engine` ingestion.

- **`app/routes/guide.py` (new)**, mounted at `/api/v1/guide`. It serves the `CodeUnderstandingEngine` over HTTP: `walkthrough`, `import-learnharness`, `plan`, `step`, `probe`, `evaluate`, `diagram` and `explain`. Before this, the engine was reachable only through the stdio MCP tools, and RepoIntel's HTTP calls always fell back. Calls are serialised with a process lock, and the routes are `def`, so they run in the threadpool. `CodeUnderstandingEngine._save_to_disk` now writes atomically (temp file + `os.replace`), so concurrent saves cannot leave a half-written store.
- **`POST /api/v1/repointel/event`: deliberate contract change.** It returned `investigation_opened: True` for HIGH/CRITICAL findings without persisting anything. Now:
  - `flagged_for_investigation` reports the flag.
  - `investigation_opened` is True only when the event was written as `TOOL_RESULT` evidence. That happens when `case_id` is given, via `_create_source(..., "TOOL")` and `ingest_evidence`.
  - `persisted_evidence_id` is returned.
  - `TestFailed` events are also persisted.
  - An unknown `case_id` is reported in `error` (HTTP 200, not retryable). `DatabaseUnavailableError` still yields a 503, which tells RepoIntel to retry.
  - Severity matching is case-insensitive.
  - `tests/unit/test_repointel_client.py::test_repointel_event_sync` and `scripts/e2e_cognitive_smoke.py` were updated to the honest semantics.
- **`EvidenceCreate`** gains optional `source_type` / `source_uri`, used only when `source_id` is absent. The default is still `HUMAN`, so existing callers see no change. RepoIntel sends `TOOL`.
- **`case_engine/repointel_client.py`**:
  - DB discovery order is `REPOINTEL_DB`, then `REPOINTEL_DIR`, then the workspace sibling `../../repointel-ai-2`, then the legacy developer path (last).
  - `get_file_snippet` now rejects drive-letter and UNC paths, which `os.path.join` silently honoured, so `C:/Windows/win.ini` was readable through `/api/v1/repointel/file`. It also performs a realpath containment check, refuses secret-bearing files (`.env*` except `.env.example`, keys, credentials, `*.db`), and caps ranges at 2000 lines.
  - The SQLite read-only connection now has a busy timeout (`REPOINTEL_DB_TIMEOUT`).
- **`app/routes/repointel.py`**: the 18 handlers that never `await` are now `def`, so their blocking SQLite reads no longer stall the event loop under concurrent load.
- **`db/connection.py`**: emoji `print()` calls are replaced with logging. On Windows, `print()` of non-cp1252 characters to a pipe or file raises `UnicodeEncodeError`, which aborted the FastAPI lifespan. Pool bounds are configurable (`DB_POOL_MIN` / `DB_POOL_MAX`, default max raised from 5 to 10).
- **New env vars** in `.env.example`: `REPOINTEL_URL`, `REPOINTEL_DB`, `REPOINTEL_DIR`, `REPOINTEL_DB_TIMEOUT`, `AUTONOMY_LEVEL`, `DB_POOL_MIN`, `DB_POOL_MAX`.
- **Tests**: `tests/unit/test_integration_hardening.py` (28 tests, marker `unit`).

---

## Goal-system + research-mode phase (2026-11-17) — closing the two
## biggest deferred streams from the document

The first pass implemented P0–P5 and the audit register but DEFERRED two
of the document's central late-phase streams to the mechanism lab. The
document's own preamble makes that a deviation from the user's explicit
instruction ("do not defer anything that has potential — implement even
if wrong so the idea survives in code form"). This phase implements both
streams as real code.

### A. The goal system — the Evolving Project Model

New module `case_engine/goals.py` + migration `021_project_goals.sql`
(3 tables: `project_goals`, `goal_edges`, `goal_progress`):

- **Typed intent nodes** with the document's full kind vocabulary:
  goal / need / actor / scenario / requirement / quality_objective /
  constraint / assumption / decision / alternative / risk / open_question
  / milestone (the object table from the Evolving Project Model section).
- **Clarity levels 1–4** (exploratory/vague → emerging → partially
  specified → defined objective). A Level-1 goal is valid state
  (`status=exploring`), not an error — ICE must work "before a
  repository exists".
- **Origin = epistemic category** (developer_statement /
  developer_confirmed / ice_inference / ice_proposal / repo_observation),
  enforced by CHECK constraints. `set_goal_status(decided_by='user')`
  PROMOTES an ice_inference/ice_proposal to developer_confirmed; the
  reverse never happens — the document's "never silently convert an
  inference into an accepted developer decision".
- **Supersede chains, never deletions**: `create_goal(supersedes=X)`
  marks X superseded with a forward pointer and bumps the version —
  same contract as the plan manager.
- **Typed edges** (`goal_edges`, 9 relations: refines, depends_on,
  constrains, motivated_by, addresses, conflicts_with, supersedes,
  derived_from, challenges) so "which goals depend on this / what does it
  depend on" is answerable (`goal_dependency_breadth`).
- **Evidence-backed maturity ladder** (`goal_progress`): no_candidate /
  scaffolded / candidate / connected / tested / verified /
  runtime_observed, where anything above `scaffolded` REQUIRES non-empty
  `evidence_ids` (ValueError otherwise) — "a class existing does not
  prove a feature works; a test file existing does not prove a test has
  passed".
- **`intent_profile()`** — the document's initial intent profile: 8
  slots (problem, users, outcomes, scenarios, quality objectives,
  constraints, assumptions, open decisions), each marked filled/open with
  the matching goal rows; the OPEN slots are the next questions to ask.
- **`decompose_goal()`** — GORE-lite decomposition into 5 candidate
  open-questions per goal, all `origin=ice_proposal` + `refines` edges:
  proposals, never decisions.
- **`reconcile_goals()`** — intent-vs-implementation report classifying
  each active goal/need/requirement/milestone/decision as aligned /
  accidental_divergence / intentional_evolution / temporary_deviation /
  unresolved / not_evidenced. Anti-self-deception rule (same family as
  plan.reconcile_plan): **intentional_evolution requires a user-recorded
  supersede chain or explicit confirmation — keyword evidence alone can
  never produce it.** Honest default: unresolved/not_evidenced.

### B. Research mode — the start of the research PROCESS

New module `case_engine/research.py` (no new tables — it wires into
existing gaps/claims/contradictions):

- **`discover_perspectives()`** (STORM-lite): perspectives derived from
  the actual claim-type mix and evidence-type mix PLUS six default lenses
  (practitioner, empirical, skeptical, historical, stakeholder,
  scalability) "nobody had to think of" — with per-lens grounded-claim
  counting and unexplored/partially_explored status. The STORM insight:
  follow-up questions should come from angles the current evidence does
  not speak to at all.
- **`generate_research_questions()`**: per perspective, questions the
  evidence does NOT answer (token-overlap answered-check, HONEST NOTE:
  heuristic) become REAL information gaps via the existing
  `information_gap.create_gap` — deduplicated across runs, capped,
  never auto-executed. ICE proposes; the existing gap/action machinery
  takes over.
- **`research_synthesis_outline()`**: separates epistemic tiers —
  established (observation/measurement claims outside active
  contradictions) / contested (inside contradictions, with contradiction
  ids) / interpreted (interpretation/assumption/prediction claims) —
  every entry keeps its citations, plus an open-gaps section and a
  marginal-value signal (open-to-established ratio) that is REPORTED,
  not decided.
- **`research_brief()`**: the whole pass in one call (perspectives →
  questions/gaps → outline) — the Open-Deep-Research-style supervisor
  slice that runs inside one case.

### C. Wiring

- 6 new event types (`goal_created`, `goal_status_changed`,
  `goal_edge_added`, `goal_maturity_assessed`,
  `goal_decomposition_proposed`, `research_questions_generated`), all in
  the EVENT_TYPES allow-list (spec §7).
- 17 new API routes (`app/routes/goals.py`): goals CRUD + supersede +
  edges + dependencies + maturity + decompose + intent-profile +
  goal-reconciliation; perspectives, research-questions, research-outline,
  research-brief.
- 2 new CLI groups: `ice goals <add|list|show|status|supersede|decompose|
  maturity|intent-profile|reconcile>` and `ice research
  <perspectives|questions|outline|brief>`.
- conftest + `scripts/run_benchmark_offline.py` apply migration 021
  (idempotent); `scripts/apply_ice_migrations.py` picks it up
  automatically (globs `db/migrations/*.sql` >= 012).
- mechanism_lab GOAP entry updated: decision defer → adapt (goal-state
  half shipped in goals.py; precondition/effect chains still deferred).
- API smoke test extended: goal lifecycle (create → decompose → promote →
  intent-profile → reconcile) and research lifecycle (perspectives →
  questions → outline) exercised end-to-end.

### D. Tests + honest notes

- 14 new integration tests (`tests/integration/test_goals.py`,
  `test_research.py`): clarity levels, Level-1 validity, supersede
  chains, origin promotion (user promotes / ice cannot self-promote),
  maturity evidence requirement, typed edges + dependency breadth,
  intent-profile slot accounting, decomposition-as-proposals,
  reconcile honesty (aligned / not_evidenced / intentional-evolution-
  only-via-user-chain), perspective grounding, question→gap dedupe,
  tier separation, brief end-to-end.
- HONEST NOTES: reconcile/goal evidence matching is keyword-coverage
  (same as plan reconciliation) — a heuristic the LLM critique path can
  replace without changing the contract; the research question templates
  are deterministic phrasing, not LLM-generated; the LLM paths for
  decomposition phrasing and perspective naming are natural upgrades,
  not yet wired.
- Suite: 288 passed, 5 skipped (LLM-gated eval), against real Postgres.

---

**Verification status of this pass** (the audit's own distinction —
implemented / wired / tested / runtime-verified):
- 274 automated tests pass against a real Postgres 16 + pgvector (162
  unit-marked + 112 integration-marked by pytest marker, + 5 LLM-gated
  eval skips; includes the 30 new reasoning-loop tests and 9 hardening
  tests from the post-delivery re-verification below).
- Every test session now runs against its OWN fresh database (created at
  session start, dropped at session end) — see hardening item 4.
- `scripts/verify_part2.py` and `scripts/verify_part3.py` PASS **offline**
  (previously BLOCKED — they required embedding/LLM credentials).
- The benchmark **ran end-to-end offline** with real numbers for the first
  time (`benchmark/results/offline_*.json`), in both honest (no-leakage)
  and legacy (seeded) modes; the report now includes the fault-class
  accuracy aggregate as a first-class metric.
- One-shot full chain: `bash /home/z/my-project/scripts/verify_all.sh`
  (suite + verify scripts + benchmark + API smoke).

---

## Post-delivery hardening (2026-11-16, found by re-verifying in a fresh
## environment — the previous session was interrupted mid-work)

Re-running the whole verification chain from scratch (fresh venv, rebuilt
embedded Postgres + pgvector) exposed three gaps the interrupted session
never got to fix or record:

1. **Benchmark fault-class metric was never wired** —
   `benchmark/runner.py` recorded per-case `leading_matches_fault_class`
   flags, `scripts/run_benchmark_offline.py` printed a
   `hypothesis_fault_class_accuracy` key, but `benchmark/metrics.report()`
   never produced it: every offline benchmark run crashed with KeyError
   AFTER the expensive evaluation had already finished. Fixed by adding
   the aggregate, exporting a canonical `REPORT_KEY_ORDER` (single source
   of truth so printer and report can never drift apart again), making
   the printer degrade to `n/a` instead of raising, and adding a
   drift-guard unit test (`tests/unit/test_benchmark_metrics.py`) plus
   printer-tolerance tests.
2. **Fault-class accuracy was misreported as 0.6** — no recorded run ever
   produced that number (it matched decision correctness, a different
   metric); the reproducible value across all runs is 0.2 (1/5). README
   and the self-evaluation report now carry the corrected figure with the
   correction documented in place.
3. **`test_execute_action_transitions_to_completed` was not hermetic** —
   it passed only the first time it ever ran: on any populated database
   the RETRIEVE executor's legitimate cross-case fallback found other
   cases' evidence; worse, a fixed sentinel token made each rerun find
   the test's OWN leg-2 evidence from previous runs (tests do not clean
   up). Fixed with per-run unique tokens; the cross-case fallback path is
   now pinned explicitly by a new test
   (`test_execute_retrieve_cross_case_fallback`) instead of being an
   invisible dependency.
4. **The suite had no per-session isolation** — conftest shared one
   database across sessions and never cleaned up: 2000+ leftover cases
   accumulated, and tests that legitimately read global state
   (`test_cross_case_connections`, the explore ladder) flipped outcomes
   as pollution grew. The suite was green only on a virgin database.
   conftest.py now gives every session its OWN database (CREATE at
   session start, DROP WITH (FORCE) at exit; falls back to the shared DB
   only if CREATE is not permitted). First attempt silently degraded:
   the fixture is resolved lazily from inside db_pool's event loop, so
   `asyncio.run()` raised "cannot be called from a running event loop" —
   the admin statements now run on a dedicated worker thread (the
   no-running-loop check is per-thread), which works from any resolution
   context. Verified by running the full suite green twice on a server
   still carrying 2066 legacy cases.
5. **The explore-ladder test's green was an accident** —
   `test_decide_explore_always_investigate_with_hypotheses` expected
   Rule 4 (INVESTIGATE) but its setup actually satisfied Rule 3's ABSTAIN
   precondition (hypotheses, no recent events, no workspace candidates).
   It passed only because a half-closed pool made the recency query
   THROW, which the engine treats as "unknown, do not claim staleness"
   (recent_events=1) — selecting Rule 4 by chance. Rewritten to set up
   Rule 4's precondition explicitly (hypotheses + a recent
   evidence_ingested event), and Rule 3 is now pinned by a companion test
   (`test_decide_explore_rule3_abstain_when_stale`) so the whole ladder
   contract is covered instead of one lucky path.
6. **The 7 new metric tests initially shipped unmarked** — CI selects jobs
   by marker (`-m unit` / `-m integration`), so unmarked tests would have
   run in NO job. Now `pytestmark = pytest.mark.unit`.

Re-verification after the fixes: 274 tests green twice in a row on a
warm server still carrying 2066 legacy cases, verify_part2/3 rc=0,
benchmark honest+legacy rerun end-to-end (numbers reproduce the prior
runs exactly — deterministic), API smoke ALL PASS.

---

## Phase 0 — correctness first (audit: "Make ICE's current results trustworthy")

### Harness bugs fixed (found by actually running the integration suite)
1. **conftest.py**: `register_vector` (the pool init callback) introspects
   `public.vector` at connection time, but the pool was created BEFORE
   `CREATE EXTENSION vector` ran — every integration fixture errored with
   `ValueError: unknown type: public.vector` on any database without the
   extension pre-created. The extension now bootstraps on a plain
   connection first (mirrors `db/connection.init_db`).
2. **case_engine/action.py**: `get_case` was imported function-locally in
   `generate_actions` but referenced by `_generate_actions_debug` — EVERY
   debug-mode action generation raised `NameError` (invisible while the
   integration suite was skipped; caught the moment it ran).
3. **conftest.py**: migrations 018–020 are re-applied on warm schemas
   (they are fully idempotent); 012–017 remain fresh-database-only.

### Benchmark rebuilt (P0: "Fix evaluation before expanding capabilities")
- **No answer leakage** (`benchmark/runner.py`): the engine receives ONLY
  case.json + evidence. Hypotheses are GENERATED by the induction engine;
  `hidden_resolution.json` is opened only by the evaluator AFTER the run.
  `--seed-from-resolution` (CLI) preserves the old leaking behavior for
  comparison runs only.
- **Pair-matched contradiction metrics**: detected PAIRS (claim ids +
  statements) are recorded; precision/recall match expected pairs by
  bidirectional statement overlap (was count comparison).
- **Decision correctness with real semantics**: ACT is correct only when
  the leading hypothesis actually matches the root cause (was "ACT or
  INVESTIGATE == correct").
- **New metrics** (`benchmark/metrics.py`): hypothesis top-1 / top-3 /
  fault-class accuracy, hypothesis-set diversity, calibration error
  (ECE), abstention quality (incl. wrong-leading-ACTed — the most
  expensive failure, previously invisible), action evidence yield,
  investigation efficiency (confidence per executed action), LLM token
  usage per case. Legacy proxies kept for comparison.
- **Offline determinism**: claim extraction and contradiction detection
  fall back to deterministic extractors when no LLM provider is
  configured (see below), so the benchmark — and the engine — run without
  credentials. Contradiction pair scanning widened offline (first-6-claims
  LLM cost cap → first-30-claims with a shared-subject prefilter; the old
  cap meant the benchmark's own contradictory claims were never compared).
- **First real run** (`scripts/run_benchmark_offline.py`, results in
  `benchmark/results/`): honest-mode baselines recorded, including
  newly-visible failure modes (see README "Honest baseline findings").

## P1 — action execution completed ("every proposed action has a real
executor or is explicitly unsupported")
- **Ten real executors** (`case_engine/action.py`): RETRIEVE (hybrid
  search), COMPARE (structured claim comparison + temporal ordering,
  written as lineage-linked MODEL_INFERENCE evidence under the
  self-confirmation guard), FIND_COUNTEREVIDENCE (contrastive search +
  CONTRADICTS edges; "no counterevidence found" recorded as an informative
  survived-falsification), RUN_TEST (safe deterministic vocabulary only:
  temporal_consistency / state_change / ach_diagnostics — anything else is
  UNSUPPORTED, never a silent no-op), WAIT/ABSTAIN (record wake conditions
  and rationales as information gaps), REVISIT_HYPOTHESIS (recompute +
  induction when explanation-starved), plus upgraded SEARCH/INSPECT/ASK_HUMAN.
- **Outcome semantics** (migration 018): `actions.outcome` ∈
  {EVIDENCE_PRODUCED, INFORMATIVE_NO_EVIDENCE, UNINFORMATIVE, UNSUPPORTED}
  + `result_payload` JSONB diagnostics. Evidence-expecting action types
  can no longer be "completed" on empty results — they land in `failed`
  with a remediation note. Two legacy tests updated to the new contract
  (they encoded exactly the behavior the audit mandated removing).
- **Idempotent execution**: re-executing a completed action returns the
  recorded result (no duplicate effects).

## P2 — hypothesis induction engine ("the biggest gap")
- **`case_engine/induction.py`**: generate → diversify → critique →
  tournament → persist, as a DETERMINISTIC pipeline of typed steps (the
  Robin/Co-Scientist loop without autonomous agents).
  - Every candidate carries the full audit field table: mechanism,
    supporting/contradicting observations, predictions, discriminating
    test, falsification condition, assumptions, provenance, descriptors.
  - **Quality-diversity archive** (MAP-Elites lite): best candidate per
    (causal_level × mechanism_class) cell — a conventional leader cannot
    flood out novel directions.
  - **Deterministic offline path**: 8 fault-class templates (deployment
    regression, resource exhaustion, dependency degradation,
    misconfiguration, capacity load, credential expiry, data
    inconsistency, measurement artifact — the contrarian) grounded in the
    case's observed signals and objective terms.
  - **Grounding links**: each created hypothesis gets claim→hypothesis
    SUPPORTS edges (provenance `origin=ice_induction`, weight = overlap)
    so `recompute_hypothesis_confidence` can rank candidates — without
    them every induced explanation sat at the same ~0.5 confidence.
  - Fires into the cycle via `enable_induction` and the CLI/API.
- **`case_engine/predictions.py`** (migration 018): testable prediction
  records with resolution conditions and probabilities, Brier-scored on
  resolution, calibration report — kept strictly separate from confidence
  ("a belief doesn't become less true because you haven't reviewed it").

## P3 — experiment planning ("tests ranked by expected discriminatory value")
- **True action-conditioned EIG** (`case_engine/next_best_action.py`):
  `expected_information_gain()` computes
  `EIG(a) = H(Θ) − Σ P(o|a) H(Θ|o,a)` from outcome models (attached by
  the planner > LLM > deterministic default). The audit's Test A vs Test B
  property is directly asserted by a new unit test (identical-outcome
  test ≈ 0, discriminating test high).
- `compute_eig` **renamed** to `uncertainty_priority_heuristic` (deprecated
  alias kept); the composite priority uses action-conditioned EIG when
  available and records both in the factor breakdown.
- `plan_discriminating_tests()` attaches predicted outcome models to the
  best discriminating actions (including an ACH-diagnostics RUN_TEST when
  none exists).

## P4 — causal & temporal reasoning
- **`case_engine/timeline.py`**: timeline reconstruction from every
  temporal signal (evidence observed_at/valid windows, claim windows,
  ISO timestamps parsed from content), `explain_state_change` (which
  events fall inside the healthy→failing window — the audit's
  10:00/10:02/10:05 example), `check_temporal_consistency`.
- **`case_engine/causal.py`** (migration 018): causal edges with
  provenance, confidence, assumptions and temporal scope under a
  proposed→accepted/rejected lifecycle; `propose_edges_from_timeline`
  (PRECEDES only — "temporal order alone never justifies CAUSES");
  `predict_intervention` (accepted edges only, honest "unknown" otherwise);
  **ACH matrix** (`build_ach_matrix`) with least-contradicted,
  discriminating-claim and undiscriminating-claim diagnostics.

## P5 — endogenous expansion + investigative workspace
- **`case_engine/endogenous.py`**: five new case-scoped sources
  (unexplained observations, zero-evidence hypotheses, dormant questions,
  contradiction clusters / hidden-common-cause hubs, prediction failures)
  plus `collect_global_endogenous_candidates` (cross-case connections,
  stale investigations) — each individually guarded.
- **`case_engine/workspace.py`** (migration 019): attention competition
  with factor breakdowns (urgency, novelty, refractory), **portfolio
  allocation** (immediate/maintenance/development/exploration/speculation
  quotas — speculation keeps 5% even against urgent work), OBSERVE_ONLY
  disposition (the NO_ACTION_REQUIRED pathway), persisted surfacing
  history powering semantic-refractory decay, human disposition overrides.
- **Real explore decision ladder** (`decision.py`): the documented stub is
  now four rules (no-direction / workspace-candidate / stale-exploration→
  ABSTAIN / default), reason-coded in top_factors.

## Second-pass audit corrections
- **Replay counterfactual fixed** (`replay.py`): `replay_without_evidence`
  now REBUILDS hypothesis confidences from the remaining evidence links
  (same scoring math as recompute, excluded evidence + its supersession
  descendants removed; ALL hypotheses rebuilt including fully-deprived
  ones). One legacy test updated — it asserted the old non-counterfactual
  behavior (influence 0.0 for unevidenced manual bumps; now correctly
  surfaces that the belief had no evidential basis).
- **Replay coverage**: claims, actions (status transitions), decisions,
  threads and induction runs are reconstructed (were ignored).
- **Event consistency**: `_emit_event` accepts a `conn` and the new-plane
  mutators (predictions, causal edges, plan, action execution, decision
  persistence paths) emit INSIDE the caller's transaction — mutation and
  event commit or roll back together.
- **Evidence quality axes** (`evidence.py`):
  `assess_evidence_credibility()` returns the five SEPARATE axes (kind,
  source reliability, observation quality, independence, per-hypothesis
  relevance) with factor breakdowns.
- **Source-aware quality caps**: a type floor applies in full only to
  first-party sources (TOOL/DATABASE/LOG_FILE); DOCUMENT/URL reporting
  "95%" caps at 0.75, HUMAN at 0.90 — content format is no longer
  confused with reliability (the audit's exact example).
- **Independence hardening**: duplicate-cluster members collapse into one
  lineage group even without shared recorded ancestry ("ten articles
  repeating one source are not ten independent confirmations").
- **Offline fallbacks** (deterministic, clearly provenance-marked):
  claim extraction (sentence split + keyword typing, scope
  `{"extraction": "deterministic_fallback"}`), contradiction detection
  (antonym-cue pairs over shared subjects, confidence 0.75), exact-content
  duplicate clustering, lexical thread-reinforcement matching. Every
  fallback is a real engine capability, not a test stub.

## Diagnostics (AgentRx / EvalMem / process-mining inversions)
- **`case_engine/introspection.py`**: directly-follows graph over
  case_events, per-case flow report (execution rates, proposed-never-
  executed by type, loops, ended-with-unresolved-uncertainty), fleet
  comparison by case type.
- **`case_engine/trajectory.py`**: rule-based invariants (execution
  without approval, belief without observation, contradictions without
  follow-up, completed-without-evidence, ACT with open contradictions,
  budget exhaustion) with first-meaningful-failure localization.
- **`case_engine/diagnostics.py`**: encoding/retrieval/reasoning failure
  separation per expected fact, with fix routing.

## Adaptive plan manager (the "crossed out, never deleted" requirement)
- **`case_engine/plan.py`** (migration 019): plan_items with the full
  status vocabulary (incl. superseded/completed_unverified/deferred),
  dependency + evidence links, plan_revisions recording every change with
  reason/evaluation/decided-by. `revise_plan` applies batch changes
  (supersede keeps the original visible with replacement pointers);
  `reconcile_plan` classifies divergences honestly (defaults to
  unresolved; intentional evolution requires a recorded user decision).

## LLM reproducibility & cost
- **`case_engine/prompts.py`**: versioned prompt registry (all existing
  prompt texts preserved verbatim; new induction/critique/tournament/
  outcome-model/causal/contradiction-nature/plan prompts registered).
- **Role-based routing** (`llm.py`): GENERATOR/CRITIC/RANKER/EXTRACTOR
  chains via `LLM_ROLE_<ROLE>` env (cognitive diversity, not just failure
  recovery).
- **LLM ledger** (migration 020): every call records operation, role,
  prompt id/version, model, request/response hashes, token estimates
  (usage metadata when present, else chars/4), latency, success;
  `get_llm_usage()` aggregates per case.

## Mechanism laboratory
- **`case_engine/mechanism_lab.py`** (migration 020): the research ledger,
  seeded with 16 donor mechanisms from the improvements document (ACH,
  FSRS, quality-diversity, hypothesis tournaments, action-conditioned
  EIG, attention portfolios, forecast scoring, process mining, failure
  localization, memory-operation eval, chain of custody, contextual
  bandits, Socratic preference separation, GOAP, ActivityWatch watchers,
  research feeds) — each with original domain/problem, borrowed principle,
  inverted use, adaptations, resource profile and adoption decision. The
  document's research survives in code form.

## Integration surfaces
- **API**: `app/routes/reasoning.py` — 26 new endpoints (induce, cycle,
  predictions, calibration, timeline, state-change, ACH, causal edges,
  workspace, search, contrastive, plan, introspection, trajectory,
  memory-diagnostics, llm-usage, mechanisms, credibility). 85 routes total.
- **CLI**: `ice reasoning <induce|cycle|workspace|ach|timeline|search|
  contrastive|trajectory|introspection|predict|calibrate|plan|mechanisms>`;
  `ice benchmark run` gains `--seed-from-resolution` / `--execute-actions`.
- **Two-pathway consolidation**: `engine/generate.py` case mode can
  delegate its recompute/contradiction/action/decision stages to
  `case_engine.cycle.run_investigation_cycle` via
  `ICE_CONSOLIDATED_CYCLE=true` (with `ICE_CYCLE_INDUCTION` /
  `ICE_CYCLE_WORKSPACE` opt-ins). Default remains the historical inline
  path, bit-for-bit.

## Event allow-list additions (spec §7 table entries)
| event type | payload |
| --- | --- |
| hypothesis_prediction_created | {prediction_id, hypothesis_id, statement, probability} |
| hypothesis_prediction_resolved | {prediction_id, status, score, brier} |
| causal_edge_proposed | {causal_edge_id, relation, cause, effect, confidence, proposed_by} |
| causal_edge_reviewed | {causal_edge_id, decision, note} |
| plan_item_created | {plan_item_id, description, supersedes_item} |
| plan_item_status_changed | {plan_item_id, old_status, new_status, note, decided_by} |
| plan_revised | {revision_id, reason, affected_items, decided_by} |
| workspace_candidate_surfaced | {case_id, selected[{candidate_key, category, score, factors}], observe_only_count} |
| induction_completed | {case_id, candidates_generated, candidates_archived, hypotheses_created, predictions_created, generation_path} |

## Known honest limitations (measured, not hidden)
- The deterministic offline induction identifies fault CLASSES reliably
  (see fault-class accuracy in benchmark results) but phrases candidates
  generically; statement-level top-1 accuracy offline is 0.2. The LLM path
  is where phrasing/ranking quality comes from — the benchmark now
  MEASURES the difference instead of leaking the answers.
- Calibration error offline is high (0.66): token-overlap grounding
  overlinks generic support. This is exactly what the rebuilt benchmark
  was for.
- Contradiction recall offline is 0.2 (antonym-cue detector is
  deliberately conservative); precision 0.5.
- Explore-mode's workspace rule runs one workspace pass inside decide()
  when tables exist; a workspace failure degrades to the old ladder.


---

# PRIOR CHANGE HISTORY (preserved from the Oct 2025-2026 revamp passes)

# CHANGES.md — human-readable change log

Read this first. Full context: `upload/hari ICE revamp implementation.pdf`
(Parts 1–4 + the embedded reviewer audit at the document tail).

---

## ICE Revamp — from hari ICE revamp implementation.pdf (Parts 1-4 + audit) — 2026-10-22

The Hari cognitive-architecture code base was semantically inverted into the
**Investigation Continuity Engine (ICE)**: the same substrate (memory,
attention, curiosity, tick loop), aimed at persistent case state — evidence,
competing hypotheses, contradictions, information gaps, threads, actions,
decisions — instead of simulated inner life. Legacy code is kept in-repo as
historical context; nothing was deleted.

### (a) P0 fixes

| Fix | What | Where |
|---|---|---|
| **A** | Cross-session contamination: promotion paths are session-scoped (and case-scoped in case mode) before thoughts become hypotheses | `engine/promotions.py` |
| **B** | Tick turn corruption: TickRunner no longer collides turn numbers with interactive turns; ticks record `is_tick` bookkeeping (failure mode F4) | `engine/tick.py`, `engine/events.py` |
| **C** | Dead `drive_boost` code path removed from memory retrieval | `engine/memory.py` |

### (b) New packages created

| Package | Contents |
|---|---|
| `case_engine/` | 22 modules: `__init__` (`_emit_event` + event allow-list), `exceptions`, `schemas` (Pydantic v2 contracts), `llm` (fallback chain + circuit breaker), `case`, `evidence`, `claim`, `hypothesis`, `contradiction`, `information_gap`, `investigation_thread`, `evidence_graph`, `provenance`, `action`, `next_best_action`, `decision`, `falsification`, `replay`, `investigation`, `action_value_estimator`, `consistency`, `metrics` |
| `app/` | 15 files — FastAPI service: `main.py`, `schemas.py`, `deps.py`, `errors.py` + 11 route modules (cases, evidence, claims, hypotheses, contradictions, gaps, threads, actions, decisions, investigate, health) |
| `cli/` | `cli.py` — the `ice` CLI (case/evidence/hypothesis/contradiction/gap/thread/action/decision/investigate + `export` and `benchmark` groups) |
| `ui/` | 8 files — Streamlit app: `streamlit_app.py`, `api_client.py`, 5 screens + package init |
| `benchmark/` | Runner, metrics (incl. IE/EU), baselines B1–B6, ablation runner, 5 case fixtures |
| `db/migrations/` | `012_case_model.sql` (11 tables), `013_evidence_graph.sql`, `014_case_events.sql` — 13 ICE tables, all TIMESTAMPTZ |
| `scripts/` | `verify_part2.py`, `verify_part3.py` (live-DB verification), `load_demo_case.py` |
| Ops/docs | `pyproject.toml`, `requirements.txt`, `Dockerfile`, `Dockerfile.ui`, `docker-compose.yml`, `.env.example`, `conftest.py`, `pytest.ini`, `.github/workflows/test.yml`, `tests/README.md` (harness only), `README.md`, `AGENTS.md`, `docs/PROV.md`, `CHANGES.md` (this file) |

### (c) Legacy files modified (surgical, in place)

- `engine/events.py` — added the missing `set_turn()` / `log_hari_expression()`
  methods (fixes an API-drift `AttributeError` crash in `generate.py`), a
  `BACKGROUND_TICK` event type, and an optional `case_events` bridge when
  running in case mode.
- `engine/generate.py` — `TurnPipeline` gained `mode` / `case_id` / `is_tick`
  plumbing, a case-mode hook that drives `case_engine`, and a `case_state`
  return shape aligned with the API's `InvestigationResult` (audit #2).
- `engine/tick.py` — P0-B turn counter.
- `engine/promotions.py` — P0-A session/case scoping.
- `engine/memory.py` — P0-C dead code removal.
- `engine/prediction.py` — added `compute_investigation_surprise` (the
  conversation/investigation surprise split, audit #5).
- `engine/health.py` — added `get_case_health_metrics`.
- `engine/config.py` — `STERILE_MODE` now defaults **true** (ICE product path).
- `models/decision_trace.py` — case fields in (`case_id`, `decision_id`,
  `action_id`), homeostatic fields out (per the spec's inversion table);
  `generate.py` + trace storage adjusted to match.

### (d) Audit gap fixes applied

From the spec tail's 43-gap reviewer audit (12 critical), these were
addressed: **#1** (evidence.metadata column + param), **#2** (pipeline/API
return-shape alignment), **#3** (helper ordering landmine), **#4**
(tool-call budget enforcement in `generate_actions`), **#5**
(investigation-surprise split), **#6** (`background_tick` event), **#8**
(`CaseState.empty()`), **#9** (CaseState recovery fields), **#10**
(`edit_action`), **#11** (CLI `export` group), **#12** (CLI `benchmark`
group), **#13** (Investigation Efficiency metric), **#14** (Evidence
Utilization metric), **#15** (ablation runner), **#16** *partial* — the
interruption/evidence-poisoning archetypes land in benchmark cases 02/04,
stale-evidence remains generic, **#18** (circuit breaker wired into
`_call_llm_json`/`_call_llm_text`), **#21** (`action_value_estimator.py`
shim), **#22** (`run_investigation_cycle` in `case_engine/investigation.py`),
**#23** (quality_score = authority × directness × freshness actually
computed), **#25** (contradiction candidate filtering — kills the O(N²) LLM
call blowup), **#27** (`resolve_gap` idempotency guard), **#31/#32**
(investigation threads wired into the case-mode cycle, registry retained),
**#36** (benchmark runner exercises contradiction detection), **#37**
(wall-clock latency instead of hardcoded 0.0), **#40** (naive datetimes
promoted to UTC), **#43** (public `get_contradiction` + GET-by-ID route).

Improvisations landed: **B** (`case_engine/metrics.py`), **C**
(`case_engine/consistency.py::validate_case`), **D** (`remediation` field in
error responses), **E** (`scripts/load_demo_case.py`), **G**
(`ActionExecutor` protocol + Null/WebSearch/FileInspect/HumanAsk executors),
**I** (LLM seeding helper for reproducible evals), **K** (`AGENTS.md`).

### (e) NOT implemented / deferred (do not look for these)

- **Idempotency keys** on POST endpoints (improvisation A) — not implemented.
- **Schema doc generation** (improvisation F) — not implemented.
- **Prompt centralization** (improvisation H) — prompts remain in their
  modules (`claim.py`, `contradiction.py`, `falsification.py`, …).
- **Cost tracking** (improvisation J) — *partial*: the tool-call budget is
  enforced; token-level cost accounting is not.
- **W3C PROV** — documentation only (`docs/PROV.md`); no code emits PROV.
- **Benchmark archetypes** — ablation runner included, but only two of the
  three PDF archetypes are explicitly covered (see #16 above).
- Phase 2+ integrations (all off / pending): Graphiti, DBOS, MCP, Langfuse,
  omega-audit, DeepEval integration (env placeholders only in `.env.example`).

### (f) Verification status

- The build sandbox had **no Postgres, no pgvector, no LLM keys** — runtime
  verification was impossible there. All Python files, including every
  `case_engine/`, `app/`, `cli/`, `ui/`, and `benchmark/` module, pass
  `py_compile` / import-structure checks; YAML/TOML/INI config files are
  syntax-validated.
- **Runtime verification requires a real deployment:**
  `docker compose up -d --build`, apply migrations 012–014 (see README
  *Migrations*), then run `python scripts/verify_part2.py` and
  `python scripts/verify_part3.py` against the live DB, plus
  `python scripts/load_demo_case.py` for a smoke case.
- Test harness (`conftest.py`, `pytest.ini`, CI workflow) ships **without**
  test files — the tests themselves are the next phase (see `tests/README.md`).
- Known-unknowns, to check on first live run:
  1. Migration DDL 012–014 executes cleanly against an empty pgvector 16 DB
     (never run against a live server in the sandbox).
  2. Docker build details adapted for Debian 12: `libgl1`/`libglx-mesa0`
     replace the spec's `libgl1-mesa-glx` (removed in bookworm); editable
     install uses `--config-settings editable_mode=compat` so packages copied
     after the dependency layer still resolve.
  3. The compose `db/migrations` mount is read-only *reference* — the Postgres
     entrypoint does not execute SQL inside subdirectories; run the
     migrations explicitly on first startup.
  4. Sibling-built interface packages (`app/`, `cli/`, `ui/`, `benchmark/`)
     compile and import in the sandbox but have not been exercised
     end-to-end against live services.
  5. CI's `eval` job needs the `GEMINI_API_KEY` secret configured in the
     repository.

### (g) Final packaging sweep (pre-ZIP)

A tree-wide consistency pass caught and fixed four leftovers before
packaging:

| Fix | What | Where |
|---|---|---|
| `.env.example` restored | The file claimed by the deployment wave was absent from the tree; restored verbatim from spec §19.4 (+ commented Phase 2+ deferred block) | `.env.example` |
| `relevance_base` AttributeError | `AttentionInstrumentation.get_summary()` read a `relevance_base` field that does not exist on `AttentionCalibration`; now reads `intrinsic_relevance_base` (and the summary key is renamed to match) | `engine/attention_instrumentation.py` |
| Missing `ActiveInferencePRM` | `generate.py`'s legacy PRM hook lazily imports `engine.prm_discriminator`, which was never part of the uploaded snapshot; reconstructed as a minimal call-site-contract implementation (expected-free-energy candidate selection, honestly marked as a reconstruction) | `engine/prm_discriminator.py` (new) |
| `calibrate_attention.py` ImportError | It imports `CANONICAL_CONVERSATIONS` from `run_observatory`, which did not define it; added a deterministic 6-conversation suite mirroring the `SimulatedUser` branch categories (greeting, lecture interrupt, why-probe, story hook, assistant test, fact pivot, identity, boredom, disagreement, farewell) | `scripts/run_observatory.py` |

Verification for this pass: `py_compile` clean on all 132 Python files;
AST cross-module import check — 394 intra-repo imports, 0 unresolved;
stubbed import sweep — 122 modules across 15 packages, 0 failures;
runtime smokes for each fix above; all six prior agent harnesses
(ice2a, ice4a-verify, ice4a-live-http, ice2c, ice4c, ice4b) re-run green.

### (h) Second audit pass — remaining spec-audit gaps closed (pre-re-ZIP)

A gap-by-gap re-check of the spec's 43-item reviewer audit against the
shipped tree found four unaddressed items plus a spec-internal
inconsistency; all closed:

| Item | What | Where |
|---|---|---|
| Audit #7 `claim.status` | Claims now carry a lifecycle status (`ACTIVE`/`SUPERSEDED`/`RETRACTED`, CHECK-constrained); new `set_claim_status()` (fetch→no-op guard→UPDATE→zeroes confidence off-ACTIVE→emits a *real* `claim_status_changed` event); surfaced in `Claim` schema, API `ClaimResponse`, and CLI `ice claim status <id> --status ... --reason ...` | `db/migrations/012`, `case_engine/schemas.py`, `case_engine/claim.py`, `app/schemas.py`, `cli/cli.py` |
| Audit #24 dead source-score columns | `_create_source` now accepts optional `authority_score`/`directness_score`/`freshness_score` (validated [0,1], defaults 0.5) and persists them — callers with source knowledge can make `quality_score = authority × directness × freshness` meaningful | `case_engine/evidence.py` |
| Audit #5 wiring | `compute_investigation_surprise` (landed earlier as a function with zero callers) is now wired into the case-mode hook: newest evidence vs leading hypothesis, attached as `investigation_surprise` in the pipeline's `case_state` (additive key; the API `InvestigationResult` shape is untouched) | `engine/generate.py` §7b |
| Dangling ICE flags | The spec declares `ENABLE_CONTRADICTIONS`/`ENABLE_HYPOTHESIS_VERSIONING`/`ENABLE_REPLAY`/`ENABLE_SOURCE_INDEPENDENCE` (§9, §19.4, §21) and its own baselines B4/B5 toggle them — but no engine module ever read them. Now wired, all read **at call time** (so the import-time trap of audit #39 does not apply and B4/B5 are real ablations): disabled contradiction detection returns `None` with zero claim loads/LLM calls; disabled versioning freezes confidences (recompute stub = its existing `None` contract); disabled source-independence counts duplicate evidence at full weight (each item its own lineage group); disabled replay raises `ValueError` → API 400 INVALID_REQUEST | `case_engine/{contradiction,hypothesis,replay}.py` |
| Audit #38 | `benchmark/runner.py::run_all_cases` now runs cases concurrently via `asyncio.gather` + `Semaphore(3)` (order-preserving, per-case fault isolation kept) for Phase-4-scale sweeps | `benchmark/runner.py` |
| §19.6 acceptance 5 | New idempotent `scripts/apply_ice_migrations.py` (applies 012+ SQL files, skipping tables that already exist); the compose `api` service runs it before uvicorn so migrations really do run automatically on first startup (the entrypoint-mount approach cannot work: Postgres ignores SQL in subdirectories) | `scripts/apply_ice_migrations.py`, `docker-compose.yml` |
| Improvisation F | `scripts/export_openapi.py` generates `docs/openapi.json` (44 paths, OpenAPI 3.1.0) from the FastAPI app — shipped in the zip | `scripts/export_openapi.py`, `docs/openapi.json` |
| Audit #39 (documentation) | README now states which flags/env are read at call time vs import time (`ENABLE_FALSIFICATION_LOOP`, `ENABLE_NEXT_BEST_EVIDENCE`, `ACTIVE_FALLBACK_MODELS` + API keys are import-time), and the Migrations section no longer implies `migrate_all.py` applies the 002–011 SQL files (it applies the legacy inline schema) | `README.md` |

Audit items still intentionally NOT implemented (unchanged): #17 PROV
(docs-only, `docs/PROV.md`), #20 legacy-data rename migration (no legacy
deployment exists to migrate), #30 gap-priority auto-refresh (spec says
"no auto-persist"), #33/#34/#35 (spec itself concludes "not a gap"),
#42 temporal `time_a`/`time_b` updates in `resolve_contradiction` (not
PDF-mandated). Improvisation A (idempotency keys), H (prompt
centralization), J (token cost tracking) remain deferred as before.

## Merge from Oct 23 (ICE fixes doc Part 1) — 2026-01-24

Base: this tree (Oct 22). The Oct 23 codebase itself was unavailable in
this environment — the merge specification ("hari ice fixes" document,
Part 1) carries every patch verbatim, so each patch below was applied by
hand onto our files (adapting anchors where our code differs from the
doc's hypothetical anchors; semantics preserved exactly per patch).

### Patches P1–P8 applied

| Patch | What | Where |
|---|---|---|
| P1 | `DEFAULT_QUALITY_SCORES` type-quality floors (MEASUREMENT 0.95 … MODEL_INFERENCE 0.0) + `quality_score: Optional[float]` parameter on `ingest_evidence`; quality is now `max(source_quality, type_default)` (explicit caller override wins, clamped [0,1]) — fixes the 0.5³ = 0.125 default-score depression. `EvidenceCreate` gained `quality_score` AND `metadata` (it had neither); the ingest route threads both through. fin-1's caller-controllable source scores kept intact. | `case_engine/evidence.py`, `app/schemas.py`, `app/routes/evidence.py` |
| P2 | `recompute_hypothesis_confidence` now (a) reads `e.relation` on claim→hypothesis edges — a CONTRADICTS claim inverts polarity instead of silently *raising* confidence (Correction 6); (b) merges direct evidence→hypothesis edges (`support_score += weight × evidence_weight`) via a new `direct_ev_rows` query — unlocks the NLI classifier pattern. Versioning flag gate + sigmoid tail unchanged. | `case_engine/hypothesis.py` |
| P3 | Defensive jsonb parsing: per-module guards in `_row_to_evidence`/`_row_to_source` (metadata, incl. `"metadata" in row` guard), `_row_to_claim` (scope), `_row_to_contradiction` (scope_a/scope_b), `_row_to_decision` (alternatives/top_factors), `compute_decision_attribution` + `_get_events` (payload). | `case_engine/{evidence,claim,contradiction,decision,replay}.py` |
| P4 | `ice investigate run <case_id> --falsify` flag → `enable_falsification=getattr(args, "falsify", False)` in the `_DISPATCHERS` dispatch. | `cli/cli.py` |
| P5 | `EvidenceResponse.metadata: dict` — metadata was write-only (accepted on ingest, dropped from every response). `source_llm` deferred to Part 2 (migration 015). | `app/schemas.py` |
| P6 | `get_case_summary().next_action` now computed by `select_next_best_action` (lazy import inside the function — avoids the case.py ↔ next_best_action.py import cycle) instead of an approximate inline-SQL priority that could disagree with the NBA engine. | `case_engine/case.py` |
| P7 | Decision-attribution 404 — **already landed in fin-0** (`DecisionNotFoundError` when the attribution dict is empty); verified, no change needed. | `app/routes/decisions.py` |
| P8 | New `db/migrations/012a_safety_check.sql` (DO $$ block: RAISE EXCEPTION when legacy `hypotheses`/`contradictions` hold rows) + the three guarded `DROP TABLE IF EXISTS … CASCADE` prepended to `012_case_model.sql`. `scripts/apply_ice_migrations.py` extended with an `ice_migration_history` table (so CREATE-TABLE-less files like 012a — previously skipped forever — apply exactly once) and a `_migration_sort_key` that places `012a` immediately BEFORE `012` (lexicographic order would run the safety check after the drops, defeating it). `conftest.py` applies 012a before 012. | `db/migrations/012a_safety_check.sql`, `db/migrations/012_case_model.sql`, `scripts/apply_ice_migrations.py`, `conftest.py` |

### Shared bugs S1–S2, regression fix R6

- **S1** — `InvestigateRequest.max_actions` removed (the field was never
  honored by `run_investigation_cycle`); no route pass-through existed.
  Zero `max_actions` matches remain in `case_engine/ app/ cli/ ui/
  benchmark/ scripts/ engine/`.
- **S2** — `events_emitted` in the investigation cycle now uses
  `MAX(event_seq)` before + `COUNT(*) WHERE event_seq > before_seq` after
  (spec's Option B): exact under concurrent cycles, where the old
  COUNT(*)-before/after diff double-counted the other cycle's events.
- **R6** — `_is_stagnant` now counts `status IN ('proposed', 'approved',
  'executing', 'completed')`: with only post-approval statuses the
  stagnation→switch-retrieval-strategy path could never fire on a fresh
  case (all actions are still `proposed` inside one cycle).

### `case_engine/investigation.py` → `case_engine/cycle.py`

Renamed to match the Oct 23 codebase (recovery-scan Section 0.6, Option
B — recommended because Part 2 touches this file heavily).
`investigation.py` retained as a re-export shim for backward
compatibility. Content is Oct 22's (bug-free) version; the three known
bugs in Oct 23's `cycle.py` (dead `force_recompute`, ungated
`select_next_best_action`, `COUNT(*)` race) are not ported — the last is
fixed here as S2. Imports updated in `app/`, `cli/`, `scripts/`
(`load_demo_case.py`); the shim keeps any external caller working.

### Disposition decisions

- Nothing was ported wholesale from Oct 23: the Oct 23 directory is
  unavailable in this environment, so every change above was applied from
  the merge specification's verbatim patch code (this is the route the
  document itself prescribes for exactly this situation).
- Files the doc marks "COPY from Oct 23" (`case_engine/evidence.py`,
  `hypothesis.py`, `contradiction.py`, `app/routes/evidence.py`) were
  NOT replaced — our versions carry fin-0/fin-1 audit fixes those
  copies lack (optional source scores, claim status, call-time flag
  gates, metadata threading). The doc's own diff rules (§0.4.1: "Merge:
  Oct 22 base + Oct 23 additions") were followed instead.
- `scripts/seed_demo.py` (Oct 23-only file) is not recoverable without
  the Oct 23 directory; `scripts/load_demo_case.py` remains canonical
  and is rewritten in Part 2 (§6) regardless.
- Migration 012 edit-in-place is the doc's sanctioned exception ("never
  edit shipped migrations" — 012 has not shipped to production).

Verification for this pass: `py_compile` clean on every touched file and
the full tree; the doc's Section 8.1/8.5 grep checks all pass
(3× DEFAULT_QUALITY_SCORES, 2× direct_ev_rows, --falsify present,
before_seq present, 0× max_actions, all five P3 guards, 012a with RAISE
EXCEPTION, 3× DROP TABLE in 012, next_action_dict, DecisionNotFoundError);
stubbed harness `.scratch/fix1_verify.py` green (shim identity, pydantic
fields, DEFAULT_QUALITY_SCORES values, lazy NBA import via AST, migration
sort key); AST import checker and tree-wide stubbed import sweep still
green. Runtime acceptance (docker compose + verify_part2/verify_part3)
remains blocked on a live Postgres/LLM environment as before.

## Part 2 scope-broadening — engine core (2026-01-24)

Implementation of the "hari ice fixes" document Part 2, engine-core scope
(Sections 0–13: Corrections A–D confirmed against our tree — none of
case_type / ingest_external_analysis / origin / source_llm /
case_engine.endogenous existed, so all of it is new work, not a port).

### Migrations

- **015_external_analysis_and_case_type.sql** (doc §1.1, verbatim):
  `evidence.source_llm` (+ partial index `idx_evidence_source_llm`),
  `hypotheses.origin`/`origin_detail` (CHECKed, default 'user'), and
  `cases.case_type` (CHECKed, default 'debug', + `idx_cases_type_status`),
  all `ADD COLUMN IF NOT EXISTS` / `CREATE INDEX IF NOT EXISTS` — fully
  idempotent.
- **016_contradiction_uniqueness.sql** (doc §9.1, verbatim): generated
  `claim_pair_key` column (`LEAST(claim_a,claim_b) || '/' ||
  GREATEST(...)` STORED), `uq_contradictions_claim_pair` +
  `uq_contradictions_direct` unique constraints, `idx_contradictions_pair`.
  Header documents the dedup precondition: on databases that already hold
  duplicate contradictions, run **scripts/dedupe_contradictions.sql**
  (doc §9.1's DELETE-USING script) BEFORE applying 016.
- **017_proposed_edges.sql** (doc §10.3): proposed_edges table for NLI
  claim→hypothesis edges pending user confirmation, with
  `UNIQUE(case_id, from_node, to_node, relation)` and
  `idx_proposed_edges_case_status`.
- `scripts/apply_ice_migrations.py` needed no logic change: fix-1's
  history table already covers the ALTER-only files 015/016 (no CREATE
  TABLE → apply once + record), and 017's `proposed_edges` table-exists
  check plus the history record both hold. Docstring updated.
  `conftest.py` now applies 012a, 012, 013, 014, 015, 016, 017 (in that
  order) for the test database.

### Feature 2A — external LLM analysis ingestion

- `case_engine/schemas.py`: `CaseType` / `HypothesisOrigin` Literals;
  `Case.case_type="debug"`, `Hypothesis.origin="user"` /
  `origin_detail=None`, `Evidence.source_llm=None` (all defaulted —
  backward compatible).
- `case_engine/evidence.py`: `ingest_external_analysis()` (doc §2.1) with
  structured content, HUMAN source carrying `analyst_llm` metadata,
  MODEL_INFERENCE evidence, prompt/response/context metadata, best-effort
  `UPDATE ... SET source_llm` (migration-015-not-applied tolerance:
  logger.warning, never fatal), and `(LLM, prompt)` SHA-256 dedup
  (`_check_external_analysis_duplicate`, doc §2.7) checked BEFORE the
  source is created. `_row_to_evidence` reads `source_llm` with a
  `row.keys()` guard. **Honest notes in code:** the 0.4 external-LLM
  weight is a placeholder (doc §12 shortcut #1, in
  `hypothesis._evidence_weight`); the HUMAN source type misrepresents the
  LLM origin (shortcut #8); dedup is exact-match, not semantic.
- `case_engine/hypothesis.py::_evidence_weight`: MODEL_INFERENCE /
  MODEL_SUMMARY with `source_llm` set → **0.4**, without → 0.0
  (self-confirmation guard preserved), everything else → quality_score.

### Feature 2B — case_type branching

- `case_engine/case.py`: `create_case(required_confidence: Optional[float]
  = None, case_type="debug")` — 0.85 default for debug, 0.0 for
  research/explore, explicit value wins; `case_type` in the INSERT and the
  `case_created` payload; `_row_to_case` guards a missing column
  (defaults to "debug"); `list_cases(case_type=...)` filter (dynamic
  WHERE, fully parameterized); `get_case_summary` includes `case_type`.
- `case_engine/decision.py`: `decide()` is now a dispatcher —
  `_decide_debug` (the untouched 6-rule ladder; every `_make_decision`
  call now carries `"case_type": "debug"` in top_factors), plus
  `_decide_research` (4 rules: no_hypotheses → active_contradictions →
  high_priority_gaps > 0.5 → ready_to_synthesize ACT) and `_decide_explore`
  (always INVESTIGATE — documented stub, doc §12 shortcut #6).
- `case_engine/action.py`: `generate_actions()` dispatches to
  `_generate_actions_debug` (unchanged), `_generate_actions_research`
  (budget check; gaps[:5] with recomputed priority ≥ 0.4 → SEARCH;
  contradictions[:3] → COMPARE with severity as EIG; endogenous[:3] →
  REVISIT_HYPOTHESIS; no stagnation) and `_generate_actions_explore`
  (debug actions + endogenous[:3] REVISIT_HYPOTHESIS). Honest note: the
  5/3/3 caps are arbitrary (shortcut #4); debug mode deliberately does
  NOT consume endogenous candidates (shortcut #12).

### Feature 2C — executor wiring

- `default_executor_for(action)`: SEARCH→WebSearchExecutor,
  INSPECT→FileInspectExecutor, ASK_HUMAN→HumanAskExecutor, everything
  else→NullExecutor. Honest note: 7 of the 10 action types still execute
  as no-ops (doc §4.6 design note).
- `execute_action`: `executor=None` now dispatches via
  `default_executor_for` instead of the unconditional closed-world
  NullExecutor; an explicit executor argument still overrides.
- `WebSearchExecutor.execute`: missing SCRAPFLY_API_KEY /
  FIRECRAWL_API_KEY now raises an explicit RuntimeError (propagates to
  the action_failed path) instead of silently returning []; non-URL
  targets remain a logged warning + [] (NullExecutor semantics).

### Feature 2D — case-mode endogenous candidates

- New `case_engine/endogenous.py::collect_case_endogenous_candidates`:
  aged investigation threads (>1d, via InvestigationThreadRegistry debt),
  ACTIVE evidence never cited (`extracted_claim_ids = '{}'`, >1h),
  hypotheses stuck at 0.3–0.7 confidence (>2d), active contradictions
  with severity > 0.5 (>2d). Each source is individually try/except-
  guarded and capped at `max_per_source`; thresholds are exported tunable
  constants (`_UNCITED_EVIDENCE_HOURS` etc. — honest note: round numbers,
  shortcut #2).

### Fix 2F — hypothesis lifecycle

- `case_engine/hypothesis.py::update_hypothesis_lifecycle` (doc §7.1):
  CONFIRMED/FALSIFIED terminal → None; falsification via
  `check_hypothesis_falsified(margin=0.5)` → FALSIFIED; active
  contradiction on a supporting claim → CHALLENGED (from
  PROPOSED/SUPPORTED); confidence ≥ 0.7 + PROPOSED → SUPPORTED;
  confidence < 0.3 + SUPPORTED/CHALLENGED → REMAINS_OPEN. Honest note:
  thresholds are uncalibrated heuristics (§7.3).
- `case_engine/cycle.py::run_investigation_cycle` runs the lifecycle for
  every hypothesis right after the recompute step and returns
  `lifecycle_changes` (each transition individually guarded).

### Fix 2G — investigation debt wiring

- `case_engine/next_best_action.py::compute_thread_debt_bonus` (doc
  §8.1): word-overlap thread matching (≥1 shared word — honest note:
  crude proxy, shortcut #3), debt→bonus `min(0.3, max_debt/5.0*0.3)`
  (0.3 cap arbitrary — shortcut #4), gated on
  ENABLE_NEXT_BEST_EVIDENCE, never raises.
- `compute_priority_with_factors`: priority formula gains `+ debt_bonus`
  and the factors dict gains the `debt_bonus` key (rule-11 shape
  otherwise unchanged: eig/impact/falsification/cost/diversity/
  redundancy/risk/numerator/denominator).

### Fix 2H — contradiction idempotency

- `case_engine/contradiction.py::detect_contradiction` (doc §9.2/9.3):
  (1) pre-check on (case_id, claim_a, claim_b) in either order returns
  the existing contradiction before any LLM call; (2) the INSERT uses
  `ON CONFLICT (case_id, claim_pair_key) DO NOTHING RETURNING *` — on a
  race the winner's row is re-fetched and returned WITHOUT a second
  `contradiction_detected` event (exactly one event per actual mutation);
  an INSERT-conflict with no findable row raises RuntimeError.
  ENABLE_CONTRADICTIONS call-time gate and the scope/temporal pre-checks
  are unchanged. Prerequisite noted in the docstring: migration 016 must
  be applied (the ON CONFLICT targets its generated column).

### Fix 2I — NLI classifier (engine parts)

- New `case_engine/nli.py` (doc §10.2, verbatim): lazy RoBERTa-large-MNLI
  load with a `_NLI_LOAD_FAILED` latch, `classify_claim_against_hypothesis`
  returning Optional[SUPPORTS|CONTRADICTS|NEUTRAL], never raises, inference
  in a thread-pool executor. Honest note: surface-text matching
  misclassifies inferential relationships (shortcut #13).
- `case_engine/claim.py::extract_claims` wiring (doc §10.3): after claim
  creation, every new claim × every existing hypothesis is classified;
  SUPPORTS/CONTRADICTS insert into `proposed_edges`
  (`ON CONFLICT ... DO NOTHING`, `model_used='roberta-large-mnli'`,
  flat confidence 0.8 — honest note: the real probability is discarded,
  shortcut #14). Entirely best-effort (logger.debug guards); without the
  `nli` extra installed nothing changes.
- **Event deviation (doc §10.4 option 2):** proposed-edge insert/accept/
  reject emit NO case_events rows — `proposed_edge_accepted/rejected` are
  not in EVENT_TYPES and adding event types is a schema change deferred
  to Part 4; the app-layer accept/reject handlers (fix-2-b) will log at
  INFO level only. Noted in both the migration header and the wiring.
- `pyproject.toml`: new `nli = ["transformers>=4.30", "torch>=2.0"]`
  optional dependency.

### Fix 2J — cleanup (engine part)

- `case_engine/evidence_graph.py::add_edge` docstring now documents the
  `UNIQUE(from_node, to_node, relation)` multi-support LIMITATION and the
  two supported workarounds (metadata reasons list, or separate claims).
  No schema change; `add_edge` remains idempotent on the triple.
- Homeostatic dead-code removal and UI badges are other agents' scope.

Verification for this pass: `py_compile` clean on all 138 .py files; doc
§13 grep checks all green (case_type across schemas/decision/action/case,
ingest_external_analysis, source_llm, origin_detail,
collect_case_endogenous_candidates, classify_claim_against_hypothesis ×3,
update_hypothesis_lifecycle ×4, compute_thread_debt_bonus ×3 +
debt_bonus ×7, claim_pair_key in 016 + contradiction.py, ON CONFLICT,
proposed_edges in 017, default_executor_for, enable_auto_execute +
lifecycle_changes in cycle.py); stubbed harness
`.scratch/fix2a_verify.py` 15/15 (imports, schema defaults, row-mapper
guards, _evidence_weight 0.4/0.0/passthrough, executor dispatch for all
10 action types + WebSearchExecutor failure modes, NLI None-without-
raising + latch, all 4 research rules + explore stub + debug dispatch,
action-generation branches, all lifecycle rules, debt bonus + factors
dict, contradiction pre-check/race/normal/inconsistent paths, migration
ordering + contents, ingest_external_analysis validations + dedup,
create_case defaults + list_cases parameterization, endogenous guards);
`.scratch/final_import_check.py` (416 imports, 0 errors) and
`.scratch/final_import_sweep.py` (127 modules, 0 failures, +endogenous
+nli) still green; `.scratch/fix1_verify.py` still 7/7. Live-Postgres
acceptance (docker compose + verify scripts + the doc §13.1–13.6
behavioral checks) remains blocked on the sandbox environment as before.

## Part 2 surface + operations (fix-2-b/fix-2-c) — 2026-01-24

Completion of the "hari ice fixes" document Part 2 on the projection
planes and operations surfaces. fix-2-b: app/cli/ui (§2.4–2.6, §3.4,
§4.4–4.5, §5.2–5.3, §8.3, §10.4–10.5, §11.3–11.4). fix-2-c: demo script
rewrite (§6), homeostatic dead-code removal (§11.1), documentation
(§13.6), `.env.example` verification. The engine core landed in the
previous section; `docs/openapi.json` regenerated (44 → 50 paths).

### New API routes (fix-2-b)

| Route | What |
|---|---|
| `POST /cases/{case_id}/evidence/from-llm` | external LLM analysis → MODEL_INFERENCE evidence via the `EvidenceService.ingest_external` deps shim; 201; ValueError → 400, missing case → 404; `(llm, prompt)` hash dedup returns the existing evidence |
| `GET /cases/{case_id}/suggestions` | endogenous "the system noticed" candidates (§5.2 shape); pool-down → 503 — an empty list genuinely means "nothing needs attention" |
| `GET /cases/{case_id}/threads/debt` | active investigation threads with computed debt, age, strength, decision impact, uncertainty |
| `GET /cases/{case_id}/proposed-edges` | pending NLI claim→hypothesis proposals, newest first |
| `POST /proposed-edges/{edge_id}/accept` | commits the proposal: `add_edge(..., weight=confidence)` (idempotent on the triple) + status `accepted`/`resolved_at` |
| `POST /proposed-edges/{edge_id}/reject` | status `rejected`/`resolved_at`; the evidence graph is untouched |

Accept/reject log at INFO level only — the documented §10.4 option-2
event deviation (no new `EVENT_TYPES`). Schema additions:
`CaseCreate.case_type` (per-type `required_confidence` defaulting:
Optional, engine-picked 0.85 debug / 0.0 research+explore),
`EvidenceResponse.source_llm`, `HypothesisResponse.origin`/`origin_detail`,
`InvestigateRequest.enable_auto_execute`,
`InvestigationResult.lifecycle_changes` + `auto_executed_action`,
`ExternalAnalysisCreate`, `EndogenousSuggestion`; `GET /cases` gained a
`?case_type=` filter.

### CLI + UI (fix-2-b)

- CLI: `case create --type {debug,research,explore}` (`--required-confidence`
  default 0.85→None so the engine's per-type default applies),
  `evidence add-llm <case_id> --llm/--prompt/--response/--context/--source-uri`,
  `investigate run --auto-execute` (alongside fix-1's `--falsify`;
  auto-executed action printed when the cycle reports one).
- UI: case-type badge, "Gap Priority Distribution" panel (renamed from
  "Investigation Debt"), "Thread Debt" panel, "The system noticed" panel
  (case overview); origin badges (👤 user / 🤖 external LLM / 🔧 ICE /
  📄 source) + "Proposed Claim-Hypothesis Edges" accept/reject review
  panel (hypothesis board); `[🤖 <source_llm>]` badge on MODEL_INFERENCE
  evidence rows (evidence graph); 6 matching `ui/api_client.py` methods.

### Demo script rewrite (fix-2-c, doc Part 2 §6.1, Feature 2E)

- `scripts/load_demo_case.py` rewritten to produce THREE cases in one run:
  **[debug]** checkout-latency incident (3 evidence, 3 hypotheses with
  `origin="user"`, 2 directly-authored claims + SUPPORTS/CONTRADICTS
  edges, 1 discriminating gap, 1 investigation thread, one full cycle —
  `case_type="debug"`, `required_confidence=0.85`);
  **[research]** cognitive-architecture survey (6 paper evidence with
  metadata, 2 hypotheses, 2 gaps with priorities 0.7/0.4, one cycle —
  `case_type="research"`, `required_confidence=0.0`);
  **[explore]** "Is my ICE project ready to ship?" pitch (1 user evidence
  + two `ingest_external_analysis` calls — claude-3.5-sonnet and gpt-4o —
  + 2 hypotheses with `origin="external_llm"` + `origin_detail`, one
  cycle — `case_type="explore"`, `required_confidence=0.0`). Prints each
  case_id, each case's summary counts, and a final three-case box; the
  docstring documents the case_type/required_confidence defaults each
  case demonstrates and the §0.7 canonical-script disposition.

### Homeostatic dead-code removal (fix-2-c, doc §11.1, Part 1's B.6)

- `engine/generate.py`: the dialogue-mode block (`reward_before` /
  `reward_after` / `violations` / `_last_homeostatic_reward` tracking /
  the `log_homeostatic_reward` call) and the `"homeostatic_delta"` return
  key are deleted; `_store_decision_trace` is now called with its None
  defaults (the decision_traces columns are nullable substrate).
  `engine/events.py::log_homeostatic_reward` KEPT as substrate (no
  in-repo callers remain — doc §12 shortcut #15); `psyche/state.py`
  definitions kept (`viability_zone_violated` is still used by
  `engine/tick.py`); `scripts/diversity_check.py` unaffected (its
  `.get()` guard means `mean_homeostatic_delta` now reports 0.0 — the
  metric was already of dubious value).

### Docs + env (fix-2-c, doc §13.6)

- README: new sections "Case types (debug · research · explore)" (with
  the §3.1 completion-criteria table + API/CLI create examples),
  "External LLM analysis (LLM-collaboration workflow)" (ingest surfaces,
  dedup behavior, the 0.4-weight placeholder note), "New endpoints quick
  reference (Part 2)", "NLI claim-hypothesis proposals (optional
  dependency)" (`pip install -e ".[nli]"`, proposed-edges workflow,
  fallback-to-manual note); migration inventory extended to 012a–017
  (incl. the dedupe_contradictions.sql precondition and the
  ice_migration_history behavior); CLI examples gain `--type`,
  `--auto-execute`, `add-llm`; deferred-to-Part-4 list added.
- AGENTS.md: fixes-document authority note; cycle.py canonical +
  investigation.py shim; EVENT_TYPES closed allow-list restated with the
  option-2 deviation; migration inventory 012a–017; new engineering
  contracts for case_type, the external-LLM 0.4 placeholder weight, and
  the NLI optional dependency.
- docs/PROV.md: `evidence.source_llm` mapped as the external-LLM actor
  (`prov:Agent` behind MODEL_INFERENCE evidence) and
  `hypotheses.origin`/`origin_detail` as agency attribution, plus
  proposed edges as candidate (not-yet-asserted) PROV statements.
- `.env.example` verified: `SCRAPER` / `SCRAPFLY_API_KEY` /
  `FIRECRAWL_API_KEY` (WebSearchExecutor gate) and `EXPERIMENT_SEED`
  (case_engine/llm.py) were already present; NLI needs no environment
  variables (local model, optional extra) — no additions required.

Verification for this pass: `py_compile` clean on all touched files and
the full tree; `.scratch/fix2b_verify.py` 86/86 (app-surface harness from
fix-2-b); `.scratch/fix2c_verify.py` (new) 97/97 — engine.generate import
+ TurnPipeline construction under stubs, the §11.1 grep invariants, the
demo script's module import + three loader functions, the §13.6
documentation keywords, and the `.env.example` keys;
`.scratch/final_import_sweep.py` 139 modules / 0 failures (grew with
fix-3's test files) and `.scratch/final_import_check.py` 470 imports / 0
errors; `.scratch/fix1_verify.py` 7/7 and `.scratch/fix2a_verify.py`
15/15 still green. Prior harnesses re-run green: ice2a (all PASS),
ice4a_verify (all — after ONE historical expectation was repaired:
its pre-Part-2 OpenAPI exact-equality check now asserts the historical
paths plus the 6 new Part 2 routes, with a comment), ice4a_live_http
(all), test_ice2c (all PASS), test_ice4c (58), verify_ice4b (132/132 —
after the same kind of repair: its `case create defaults` check expected
the pre-Part-2 CLI default 0.85, superseded by fix-2-b's sanctioned
`--required-confidence` default None). Both repairs are commented in the
harnesses. Live-Postgres acceptance (docker compose + verify_part2/
verify_part3 + §13.1–13.6 behavioral checks, incl. actually running the
demo script against a real database) remains blocked on the sandbox
environment as before.

## Merge note (ICE fixes doc Part 3 §0.10) — 2026-01-24

Final merge note per the fixes document's Part 3 §0.10 template,
consolidating the recovery scan (§0.1–§0.9) executed alongside the Part 1
merge and everything added since.

### Recovery scan — honest disposition

**The Oct 23 directory was never provided to this environment.** No
`hari-ice-revamp-oct23/` tree ever existed here to inventory, diff, or
recover files from — the document's §0.2 file-inventory, §0.3 presence
probe, and migration probe had nothing to probe beyond our Oct 22 base,
and `scripts/seed_demo.py` (§0.7) could not be recovered for the same
reason. What WAS available: the "hari ice fixes" document itself, whose
Part 1 carries the complete Oct 23 extraction pack (P1–P8, S1–S5,
R1–R19, the four manual patches, the disposition matrix) as verbatim
code, plus the OCT 23 EXTRACTION PACK appendix at its tail. The merge
therefore applied that pack's patches by hand onto the Oct 22 base —
the route the document itself prescribes for exactly this situation —
and **nothing else was available to recover**. Every claim below is
about that patch application, not about a scanned directory.

### Recovered from Oct 23 (missed by repomix scan)

- None — no Oct 23 directory existed on disk in this environment; there
  were no files to recover beyond what the document's extraction pack
  carries verbatim.

### Ported from Oct 23 → Oct 22 base

Applied from the document's verbatim patch code (per-patch detail in the
"Merge from Oct 23 (ICE fixes doc Part 1)" section above):

- **P1–P8** (P7 verified already landed in fin-0): evidence quality
  pipeline (`DEFAULT_QUALITY_SCORES`, `quality_score` + `metadata` on
  ingest and the API), hypothesis recompute (CONTRADICTS polarity
  branching + direct evidence→hypothesis edges), defensive jsonb
  parsing, `--falsify` CLI flag, `EvidenceResponse.metadata`, summary
  `next_action` via `select_next_best_action`, decision-attribution
  404, migration 012a + the `apply_ice_migrations` history table and
  sort key.
- **S1** (`max_actions` removed), **S2** (`events_emitted` via
  event_seq), **R6** (`_is_stagnant` includes `proposed`).
- **S3/S4/S5**: verified NOT shared by the Oct 22 base (deps-shim
  discipline, lazy package imports, conftest hygiene) — no change
  needed; the four manual patches are the by-hand forms of P3/S2/P6/P7.

### Renamed

- `case_engine/investigation.py` → `case_engine/cycle.py`; re-export
  shim retained (Option B, §0.6).

### Kept Oct 22 (Oct 23 version was a regression or equivalent)

- Everything else. The disposition matrix's "COPY from Oct 23" files
  (`case_engine/evidence.py`, `hypothesis.py`, `contradiction.py`,
  `app/routes/evidence.py`) were never imported — our versions carry
  fin-0/fin-1 fixes those copies lack, and the doc's own §0.4.1 merge
  rule (Oct 22 base + Oct 23 additions) was followed instead. Benchmark
  cases, the CI workflow (`.github/workflows/test.yml`), and the rest of
  the tree: Oct 22's, unchanged by the merge (no Oct 23 counterparts
  existed to compare against).

### Deleted

- Nothing. `scripts/seed_demo.py` (an Oct 23-only file per the document)
  was never recoverable — §0.7 disposition, **Case-1-equivalent outcome**:
  not ported, not created. `scripts/load_demo_case.py`, rewritten per
  Part 2 §6 as the three-case demo, is the **single canonical demo
  script**; no second seeder exists or will be added (§0.7.4).

### Added (per Part 1 and Part 2)

- `db/migrations/012a_safety_check.sql` (Part 1)
- `db/migrations/015_external_analysis_and_case_type.sql`,
  `016_contradiction_uniqueness.sql`, `017_proposed_edges.sql` (Part 2)
- `scripts/dedupe_contradictions.sql` (pre-016 dedupe runbook)
- `case_engine/endogenous.py` (Part 2 §5) and `case_engine/nli.py` (§10)
- `proposed_edges` review surface: routes + CLI + UI panel (§10.4–10.5)
- `tests/` extensions (fix-3, in progress at the time of this note)
- `verification/` dir (fix-4 scope — planned, not yet in tree)

### Deferred to Part 4 polish

- Embedding-based thread↔action matching (current: word-overlap, §12 #3)
- Calibrated external-LLM evidence weight (current 0.4 placeholder, #1)
- Real explore-mode decision ladder (current: documented stub, #6)
- `EXTERNAL_LLM` as its own source type (#8); case-type-specific
  decision symbols (#14)
- ADD proposed-edge event types to `EVENT_TYPES` + the spec's event
  table (§10.4 option 2 deviation is the interim state)
- Budget-bounded action generation instead of the 5/3/3 caps (#4)

## Verification pass (ICE fixes doc Part 4, sandbox scope) — 2026-01-24

Final verification + packaging pass (fix-4). Full artifact with pasted
outputs: `verification/2026-01-24/` (stage records) + `verification-report.md`
at the repo root (the doc's D.4 contract). Environment honestly sandbox:
no Docker, no Postgres server, no LLM keys, no browser — every
DB/LLM/UI/CI-dependent stage carries a `*_BLOCKED.md` with the exact
user-side commands and expected outputs; nothing is fabricated (no benchmark
numbers exist in this deliverable).

### verification/2026-01-24/ contents

- `00_baseline.md` — environment/versions (fastapi 0.128.0, pydantic 2.12.5,
  asyncpg 0.32.0, pgvector 0.5.1, httpx 0.28.1, pytest 9.0.2,
  pytest-asyncio 1.3.0; litellm/streamlit/transformers/testcontainers
  absent), 17-migration inventory, 35-key `.env.example` (values redacted),
  file inventory (233 files / 163 .py / 20 test files / 17 migrations),
  git state: not a HARI repo (workspace auto-snapshots only; `git init`
  instructions included).
- `01_static_compile.txt` — **Compiled: 163 files, 0 failed.**
- `01_imports.txt` — stubbed tree-wide sweep: **148 modules across 15
  packages, Failures: 0** (superset of doc §2.2's 41-module list; the sweep
  stubs asyncpg/pgvector even though installed, for determinism — the
  real-deps container smoke is user-side).
- `01_runtime_attrs.txt` — doc §2.3 + Part 2 extensions, 35/35 PASS
  (EventLogger methods, NBA surface + debt_bonus, action.py executor
  surface, claim prefilter, P2 recompute markers, case_type dispatchers,
  `enable_auto_execute` signature, cycle/shim identity,
  DEFAULT_QUALITY_SCORES + ingest_external_analysis, endogenous/nli entry
  points, 015 schema columns, NLI never-returns-non-None-without-model,
  executor mapping with fake Action objects).
- `05_unit_tests.txt` — `pytest tests/unit/ -m unit -v`: **153 passed in
  1.26s** (11 files); collection check: **239 tests collected**; honest
  integration/eval status: **86 skipped, 0 failed**.
- `02_migrations_BLOCKED.md`, `03_verify_part2_BLOCKED.md`,
  `04_verify_part3_BLOCKED.md`, `06_integration_tests_BLOCKED.md`,
  `07_eval_tests_BLOCKED.md`, `08_benchmark_BLOCKED.md`,
  `10_ui_walkthrough_BLOCKED.md`, `11_ci_BLOCKED.md` — exact user-side
  commands + expected outputs (docker compose build/up, psql table/column/
  constraint/index/vector checks, verify_part2 (8 steps) / verify_part3
  (15 steps) with "PASSED" tails, pytest -m integration/eval, the four
  benchmark JSON commands + resume-number extraction, UI manual checklist,
  git push + gh run checks).
- `09_cli_walkthrough_PARTIAL.md` — sandbox-verified argparse/dispatch
  round-trips (`--type`, `--falsify`, `--auto-execute`, `evidence add-llm`,
  bogus-type rejection — fix2b §d output pasted) + the full user-side
  command list.
- `12_recovery_scan.md` — dispositioned: Oct 23 directory never provided;
  nothing to scan; CHANGES.md §0.10 merge note is the record; user-side
  `comm -23` commands included for if the directory ever appears.
- `13_acceptance_checklist.md` — two-column aggregate over Part 1 §8.1–§8.8,
  Part 2 §13.1–§13.7, Part 3 §11.x, Part 4 §14.1 with the §8.1/§8.5 grep
  battery pasted verbatim; every item marked green-sandbox / green-static /
  blocked-user-side / waived. Two grep deviations documented honestly:
  `compute_priority_with_factors` in decision.py counts 3 (call + import +
  docstring; intent holds) and `add_exception_handler` in app/errors.py
  counts 1 (loop registration; live equivalence verified: 14 ERROR_MAP
  entries + 1 catch-all = 15 handlers registered).
- `harnesses/` — the two fix-4 harnesses copied into the artifact so it is
  self-contained (doc §16): `fix4_runtime_attrs.py` (§2.3 checks, 35/35)
  and `fix4_p2_polarity.py` (the P2.5 three-part polarity test on the real
  engine functions over a fake pool), plus a README with run commands and
  the stubbing rationale; both re-verified green from the artifact path.
- `SUMMARY.md` — doc §15.1 form adapted honestly: stages 0/1/5 green,
  6/7 blocked-skips-clean, 9 partial, 12 dispositioned, 13 aggregate;
  resume numbers section reads NOT AVAILABLE; the doc's known-limitations
  list verbatim; explicit "what this proves / does NOT prove" sections.

### Stage colors

0 baseline GREEN · 1 static GREEN · 2 migrations BLOCKED (static halves
verified) · 3 verify_part2 BLOCKED · 4 verify_part3 BLOCKED · 5 unit GREEN
(153/153) · 6 integration BLOCKED-skips-clean (81 skip, 0 fail) · 7 eval
BLOCKED-skips-clean (5 skip, 0 fail) · 8 benchmark BLOCKED (no numbers) ·
9 CLI PARTIAL · 10 UI BLOCKED · 11 CI BLOCKED · 12 recovery DISPOSITIONED ·
13 aggregate GREEN (as an honest record).

### fix-4 additions to the tree

- `verification-report.md` (repo root) — the doc's D.4 contract report:
  py_compile summary, stubbed import summary, 17-file migration inventory,
  verify_part2/3 NOT RUN statements + user commands, 239-test collection
  count, and the P2.5 polarity test executed on the real engine functions
  against a fake pool (SUPPORTS direct 0.5→0.627, CONTRADICTS direct
  0.5→0.373, claim CONTRADICTS 0.5→0.419 — Correction 6 inversion);
  declarations: NLI [implemented; inference not verified here], explore
  [stub], recovery [skipped: no Oct 23 directory], benchmark [not run].
- `verification/2026-01-24/` as itemized above.
- Contradiction self-pair guard (orchestrator, landed just before this
  pass): `detect_contradiction` returns None when `claim_a_id ==
  claim_b_id` (contradiction.py) — resolves fix-3's observation (c) that a
  self-pair produced a degenerate row; noted in
  `13_acceptance_checklist.md` under §13.3 idempotency.
- CI workflow verified current for the new suite: `.github/workflows/
  test.yml` runs exactly `pytest -m "unit"` / `-m "integration"` (with the
  pgvector/pg16 service container + DATABASE_URL) / `-m "eval"` — matching
  the shipped 20-file suite's markers. §0.8 disposition stands: only the
  Oct 22 workflow ever existed here; kept (no Oct 23 counterpart existed).
- Historical harness repairs (project precedent: fix-2-b repaired
  ice4a_live_http, fix-2-c repaired verify_ice4b + ice4a_verify) — all four
  breakages were caused by sanctioned earlier changes, none by current
  code, each repaired minimally with an explanatory comment:
  - `ice2a_verify.py`: CASES INSERT mapped to the migration-015 9-arg
    layout (was crashing with 'debug' landing in created_at); google.genai
    stub added (P6's get_case_summary → next_best_action → evidence →
    engine.memory import chain); case_created payload + summary-shape
    expectations gained `case_type` (Part 2 §1.4/§3.4); the summary
    next_action check now patches `select_next_best_action` (P6 replaced
    the inline "AS priority" SQL the old handler served).
  - `test_ice2c.py`: `_parse_insert` truncates at `ON CONFLICT` (§9.3's
    DO NOTHING suffix); the §9.2 existing-pair pre-check SELECT handled;
    the below-threshold/refinement checks moved to fresh claim pairs (the
    old pair was already contradicted, so the new idempotency pre-check
    correctly short-circuits instead of consulting the LLM).

### Final harness results (all from /home/z/my-project/hari)

| Harness | Result |
|---|---|
| `pytest tests/unit/ -m unit -q` | 153 passed in 1.26s |
| `pytest tests/ --collect-only -q` | 239 tests collected |
| `pytest tests/integration/ tests/eval/ -q` | 86 skipped, 0 failed |
| `.scratch/fix1_verify.py` | 7/7 PASS |
| `.scratch/fix2a_verify.py` | 15/15 PASS |
| `.scratch/fix2b_verify.py` | 86/86 PASS |
| `.scratch/fix2c_verify.py` | 97 passed, 0 failed |
| `.scratch/fix4_runtime_attrs.py` (new) | 35/35 PASS |
| `.scratch/fix4_p2_polarity.py` (new) | all PASS (P2.5 three-part) |
| `.scratch/ice2a_verify.py` | 58 PASS, 0 FAIL (after 4 documented repairs) |
| `.scratch/ice4a_verify.py` | ALL CHECKS PASSED |
| `.scratch/ice4a_live_http.py` | ALL LIVE-HTTP CHECKS PASSED |
| `.scratch/test_ice2c.py` | 118 PASS, 0 FAIL (after 2 documented repairs) |
| `.scratch/test_ice4c.py` | 58 checks PASSED |
| `.scratch/verify_ice4b.py` | PASS 132, FAIL 0 |
| `.scratch/final_import_check.py` | 0 errors (AST), 15 JSON OK, pyproject OK |
| `.scratch/final_import_sweep.py` | 148 modules, 0 failures |
| py_compile whole tree | 163 files, 0 failed |
| Doc §8.1/§8.5 grep battery | all green (pasted in 13_acceptance_checklist.md) |

### Packaging

`download/hari-ice-fixes-merged-oct24.zip` — the full `hari/` tree with
`hari/` as the zip root (same layout as the Oct 22 deliverable), excluding
`__pycache__/`, `*.pyc`, `.pytest_cache/`, and stray artifacts; includes
`verification/` (with the self-contained `harnesses/`) and
`verification-report.md` per doc §15.2. 293 zip entries = 254 files +
39 directories, ~522 KB; `unzip -t` clean; the zip's non-verification file
set diff-verified identical to the working tree.

### Remains user-side (commands in the BLOCKED files)

docker compose build/up; migrations + psql schema checks; verify_part2
(PASSED tail); verify_part3 (PASSED tail); integration + eval test runs;
benchmark smoke/full/baselines/ablation + resume numbers; CLI live
walkthrough; UI manual walkthrough; git init/push + CI green; (optional)
`pip install -e ".[nli]"` + NLI inference check.