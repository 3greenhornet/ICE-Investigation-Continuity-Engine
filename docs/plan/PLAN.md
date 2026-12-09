# PLAN — the living plan for RepoIntel + ICE (+ Dhriti)

> **Read this first in every new chat or agent session**, before `HANDOFF.md` (history and reference)
> and `MASTER_DIRECTIVE.md` (research directive). `ECOSYSTEM_VISION.md` holds the long-range
> design ideas from the 2026-12-06 discussion (RepoIntel → ICE → dogfooding → HARI, ICE as its own
> development environment, common sense, situated reasoning, Project Atlas); §6 rows point into it.
> `UI_REDESIGN_PLAN.md` (2026-12-07) is the plan for one RepoIntel + ICE workbench UI. Built the
> same day (RepoIntel 1.10.0, dark by default): self-drawing Map, Home, Glossary, ICE Goals / Cases /
> Case / Discovery, Activity, Connections, Ctrl+K. Second pass the same day: live ICE runs, autonomy dial, per-repo Discovery, map light trails, tour.
> This file holds what we are trying to build, why,
> what is true right now, the **one** thing being worked on, and every idea so it is not lost.
>
> **How to keep it alive (rules for every agent, Claude or Antigravity):**
> 1. At the end of a session, update §3 *Current state* and add one line to §8 *Session log*.
> 2. New ideas go to §6 *Idea backlog* with their source and date. They never jump into active work.
> 3. Only the user moves an item into §4 *Active focus*. One active focus at a time.
> 4. A number goes in this file only with the file or command that produced it. "Built" is not
>    "works": use the status words in §2.5.
> 5. Another agent's commit is reviewed before its numbers are copied here (see §7, 2026-12-02).

Last full check of the code: **2026-12-03** (git state, commit file lists, module docstrings and the
key functions of `collaboration.py` / `self_exam.py` / `autopilot.py` read; **no tests run, not every
changed line read**).

---

## 1. Intentions (what the user wants, in their words condensed)

1. **Agentic, not button-driven.** ICE and RepoIntel should notice what they need, decide what to do
   next and do it, "instinctually", without a human or Claude telling them each step.
2. **Learn from each other.** Each project asks the other when it helps (like asking a friend), works
   out what the answer *means for its own job* even when the other did not say so ("ok, this
   explains why"), stores that insight, and learns over time when asking pays off.
3. **Ask for help.** When they cannot do something, they ask Claude Code / Antigravity / the user
   (help-wanted list), and they ask permission before anything risky (cloning, running code, changing a
   project).
4. **Learn from the outside world.** Find papers and repositories (with DPP diversity, not the same
   five), look *inside* them rather than at READMEs, extract mechanisms, then **reuse, change, invert,
   take just the idea, and add what they already know** (synthesis, not piece-by-piece copying), and
   adapt it to the target project's goals. The target can be ICE or RepoIntel themselves.
5. **Examine themselves.** Use the Socratic/learning (guide) engine on their *own* hypotheses and
   code, with randomness/diversity of doubts instead of one direction, settled by an outside referee.
6. **Make products usable, not just built.** Quality of life matters: buttons that work, nothing
   hidden or covered, setup that works, edge cases, standard conventions, compared with good and bad
   examples and with how the user actually uses it. **Dhriti is built but unused because of this.**
7. **Save tokens and usage limits; quality over speed.** Waiting minutes is fine; burning limits is
   not. Free LLM providers only at this stage; weak models stay as fallbacks, never cut blindly.
8. **Be a research partner and collaborator** to the user *and* to Claude: remember everything,
   challenge assumptions, report found / unsure / needs-you, never oversell or undersell.

9. **The end state, if it all works:** you point both projects at a repo and a goal and leave. ICE
   notices what it lacks, asks RepoIntel (or the library, the web, a repo, an agent, you), works out
   what the answer means for the goal, remembers it, and learns which asking pays off; RepoIntel uses
   ICE's goals to decide which findings matter; both leave help requests for Claude/Antigravity.
   **What it will not do:** wake Claude or Antigravity by itself (they only see requests when a
   session starts); change code without your yes; make the models themselves smarter (only the
   procedure, questions and memory improve); be "independent recursive self-improvement" (it is
   propose → measure → you approve, as the Lab enforces). Learning will be modest at first.

## 2. Principles and decisions (do not re-litigate; change only with the user)

1. **Referee rule.** A model reconsidering its own answer is not a check. Every doubt, insight or
   synthesis ends at an outside referee: code (RepoIntel), tests, data, a paper, or the user.
   (Huang et al. 2023, "LLMs cannot self-correct reasoning yet".)
2. **Variation, then selection.** Randomness/diversity generates options; the referee selects.
3. **Pull, not push.** A real user goal pulls the next feature. Every mechanism is measured, then
   **kept or removed**. Unmeasured mechanisms are how ICE ended up with many unused parts.
4. **One consult loop, many sources.** RepoIntel, ICE, research library, web, GitHub repos,
   Claude/Antigravity and the user are all *sources* in the same loop:
   `need → is it worth asking? → ask/fetch → what does this mean for me (+ synthesis) → store → did it help?`
   No separate pipeline per source.
5. **Status words** for any feature (from the Dhriti review): `implemented` (code exists) →
   `integrated` (wired to the rest) → `operable` (a user can reach and set it up) → `recoverable`
   (failures have a path) → `validated` (a full scenario passed) → `adopted` (the user uses it).
6. **Benchmarks:** never put benchmark text in production prompts (enforced by
   `ice/tests/unit/test_benchmark_prompt_leakage.py`); the judge is a different model family from the
   detector; the 5 current cases are a *practice* set (already tuned on): claims about generality need
   held-out cases. Tune only on practice cases; score held-out cases once per change.
7. **Four permissions for outside code:** search/peek (allowed) · clone (ask per repo + commit) · run
   its code (separate yes, sandbox only) · change a project (separate yes, via the Lab).
8. **Licenses:** the user handles them (non-commercial). Still record source + commit on every card,
   for learning and so ideas can be traced.
9. **Insights from LLMs** are stored as cited, low-weight inferences through `case_engine`, never as
   facts. ICE rules in `ICE-improved/ice/AGENTS.md` still apply (legacy flags such as
   `ENABLE_REFLEXION` stay off; new things go in the experimental lane behind their own flag).
10. **No Claude attribution** in commits or PRs. Keys only in `repointel-ai-2/.env`. Tests and
    evaluations never touch `ice_cognitive` (use `ice_test` / `ice_eval`).

11. **Diversity is not quality.** DPP picks a varied set *after* filtering for relevance, risk and
    eligibility; it never decides what is true or good.
12. **The three-layer report card** for every mechanism: layer 1 alone with correct inputs (its own
    quality), layer 2 alone on real upstream output (the gap = what upstream costs it), layer 3
    removed from the full loop (does the end result change?). Harnesses in `ICE-improved/ice/benchmark/`
    (`card_contradiction.py`, `card_pipeline.py`, `card_models.py`, `card_mechanisms.py`), always on
    an `*_eval` database. Report in `benchmark/REPORT_CARD.md`.
13. **Don't switch on dormant loops because they exist.** Only after a layer-3 test shows they help.

## 3. Current state (checked 2026-12-08)

### Repositories
| Repo | HEAD | Pushed? | Notes |
|---|---|---|---|
| `ICE-improved` | `9c63b46` | yes (`b096309..9c63b46` on `origin/main`) | Synthesized Phases 1–6 (`3a12e2d`) onto `b096309` with opt-in runtime toggles (default `"0"`), migrations `031`/`032` applied to `ice_cognitive` & `ice_eval` (34 tables parity), verification fixes (`atlas.py` hub labels, `os` imports in `drives`/`endogenous`/`collaboration`, `memory.py` main-thread embed pre-import, `test_f2f_contract.py`); verified `tests/unit` `550 passed, 9 skipped`, `test_atlas_observer` `9 passed`, `unknown_cards` `11/11`, `adversarial_suite` `10/10`, `e0_head_to_head` `1.00 / 1.00`, `dogfood_live` `19/19`, `integration_smoke` `26/26` (`1130.4 ms` p95), and `fast_check.ps1` `ALL CHECKS PASSED` |
| `repointel-ai-2` | `e18647c` | yes (`21fc4eb..e18647c` on `origin/main`) | Preserved v1.10–v1.12.1 + `ice_client.py` `20.0s` write timeout, synthesized `9b98617` (`event_ledger.py` + `goal_ranked_findings.py` + `GET /events`, `GET /events/head`, `GET /findings/{repo_id}/ranked`) with opt-in `REPOINTEL_EVENT_LEDGER` (`0`), `close_connections()` Windows SQLite helper, and `test_f2f_event_ledger_and_ranking.py`; verified `tests/unit` `232 passed`, F2F + bridge contract `33 passed`, and live `integration_smoke` `26/26` (`0/600` errors) |
| `dhriti-repo` (`C:\claude.env\dhriti-repo`) | `8654761` (2026-11-23) | **no, 5 commits ahead of origin** | not touched since 2026-11-23 |

### Existing machinery worth knowing before changing anything
- **Autopilot** (`ice/case_engine/autopilot.py`, ICE `1ee42d5`): a blackboard with knowledge sources
  (extract_claims, check_contradictions, induce_hypotheses, falsify_leading_hypothesis,
  investigation_cycle, execute_readonly_actions, research_open_gap, form_goals,
  check_goal_maturity, decompose_vague_goal, check_predictions, causal_links_from_timeline, and now
  consult_repointel, self_examine). Chooses (case, mechanism) by Thompson sampling over
  Beta(progress) per (mechanism, case_type) × staleness; reward = 1 − exp(−gain / (1 + LLM calls));
  delayed credit to planning mechanisms when their actions later yield evidence; sleep markers when a
  step changes nothing; budget `ICE_AUTOPILOT_LLM_BUDGET` (300/day); runs at `AUTONOMY_LEVEL` 1–3;
  started by ICE's lifespan unless `ICE_AUTOPILOT=0`; `GET /api/v1/autopilot`, `POST /api/v1/autopilot/step`.
- **LLM layer** (`ice/case_engine/llm.py`): one circuit breaker per provider; quarantine on
  401/402/403/404 and billing/auth errors; rate limits wait for the provider's hinted reset up to
  `ICE_LLM_MAX_WAIT` (120 s); `ICE_LLM_MAX_TOKENS` 4096; timeout 60 s. Chains ordered by measured F1
  (`benchmark/card_models.py`); weak models kept as fallbacks.
- **Table claims** (`claim.py`): CSV rows become MEASUREMENT claims with scope = categorical columns
  and valid time = timestamp, so scope/time gates separate groups and instants; no LLM call.

### What was built recently (by commit; status per §2.5)
- **ICE `de8fb90`** — compact MCP mode (`ICE_MCP_MODE=compact`: 9 tools instead of 92, about −88%
  schema size), `ask_ice` tool, autopilot file lock + `focus`. *Integrated.* Its benchmark numbers were
  withdrawn (answer leakage, self-grading; see REPORT_CARD "Third run").
- **ICE `26ba4a1`** — prompt v3 (no benchmark examples; v1/v2 archived), leak test, independent judge,
  MCP parameter types fixed (Optional dict/list/int were advertised as "string"). *Validated by tests.*
- **ICE `49540e6`** — `case_engine/collaboration.py`: `compute_case_needs` (no LLM),
  `consult_repointel_for_need` (asks RepoIntel, interprets "what does this mean for my goal", stores a
  cited INTERPRETATION claim, may create/resolve a gap), `build_case_briefing` (found / unsure /
  needs_you), `record_agent_note` (decision / dead_end / help_request). Writes only through
  `case_engine`. *Implemented + unit-tested; never run on a real goal.*
- **ICE `5067453`** — local NLI pre-filter for contradictions (`cross-encoder/nli-deberta-v3-small`,
  `ICE_NLI_CONTRADICTION_MIN=0.10`), prose scope, commit freshness, webhook debounce, usefulness
  rewards in autopilot, `case_engine/self_exam.py` (Thompson over 4 doubt angles:
  assumption_check, counter_prediction, code_reality, stale_or_gap; external referee =
  ICE evidence/claims or RepoIntel). *Implemented + unit-tested; never run on a real goal.*
- **RepoIntel `ce916da`** — repo-qualified symbol IDs, `remove_file_graph` scoped per repo, purge on
  `build_graph`, symbol-resolution disambiguation, test `test_graph_isolation_and_resolution.py`.
  *Implemented + unit-tested.*

### Measured (from `ICE-improved/ice/benchmark/REPORT_CARD.md`, runs on `ice_eval`, practice set)
| Mechanism | Result | Source |
|---|---|---|
| Claim extraction | planted facts 10/10, root cause 5/5, 3.6 LLM calls/case | `card_pipeline_20261202T200548.json` |
| Induction | root cause rank 1: 4/5, top 3: 5/5 (Cohere judge), 22 calls/case | same + `card_pipeline_20261203T034513.json` |
| Contradiction judge alone | MNLI precision 0.971, recall 0.825, F1 0.892; 38/40 non-contradictions skipped with 0 LLM calls | `card_contradiction_20261203T024727.json` |
| Contradiction end to end | planted found 2/5; false positives 1 across 5 cases; 15.8 calls/case (was 57.6) | `card_pipeline_20261203T034513.json` |
| Falsification, predictions, gaps, decision, goals, research, maturity, causal, decomposition | **unknown** (only smoke-tested) | — |
| 7-link investigative loop (`card_loop.py` on `ice_eval`) | **7/7 links pass** (`3/7` baseline -> `7/7` after Link 2/4/5/6 fixes; clean & misleading controls stay `checked_clean`) | `card_loop_20261203T131946Z.json` -> `card_loop_20261203T133530Z.json` |
| RepoIntel MCP for a coding agent | −30% tokens vs plain Claude, 12/12 correct | `repointel-ai-2/benchmarks/agent_ab/results/summary_v192.md` |

### Open issues found in this check (not fixed yet)
1. **RepoIntel `ce916da` has no CHANGELOG entry** (`repointel-ai-2/CHANGELOG.md` needs a FIX entry;
   workspace checklist).
2. **`repointel-ai-2/data/repointel.db` is from 2026-12-02 19:00, older than `ce916da`.** Indexed
   repos still have the old symbol IDs until re-indexed. Re-index all 4 repos, then check that ICE
   still reads them (`code_understanding._line_from_symbol_id` takes the text after the last `::`;
   current IDs still end in `::<line>`).
3. **Workspace `CLAUDE.md` still says "symbol ids are not repo-qualified"**: update after confirming
   the re-indexed format.
4. **Steps 1 and 2 were run once, by Antigravity, in a 12-step autopilot on `case_842deb1aa91d`**
   (session log, unverified by Claude). Its own note: generic `form_goals` and inflated "connected"
   maturity. Nobody has judged whether the insights were useful.
5. **No Claude session-start hook** (`.claude/` has no `SessionStart`): the briefing exists as code
   (`build_case_briefing`) but no agent receives it automatically.
6. **Judge spot check not done:** `ICE-improved/ice/benchmark/results/SPOT_CHECK_2026-12-02.md`
   (user marks 17 verdicts agree/disagree). Note: it was made for the earlier judge.
7. `REPORT_CARD.md` has a duplicated `## Next, in order` heading (cosmetic).
8. **Nothing in either project can see a running UI.** `repointel-ai-2/backend/scripts/ui_probe.py`
   only checks pages load and console errors. No usability, accessibility, scenario or
   comparison-with-peers capability exists.
9. **Outside repos:** discovery attaches GitHub repos from search metadata only
   (`ice/case_engine/discovery.py` ~L743); no peek / permission / clone / code-card path.

10. **Workspace `CLAUDE.md` "Model chains" line is stale** (still lists Mistral and the old order;
    real chains are in `repointel-ai-2/backend/app/core/reasoning/llm_client.py` `DEFAULT_CHAIN` and
    ICE `llm.py` `DEFAULT_FALLBACK_MODELS`).
11. **Stale copy of the research library at the workspace root** (`intel-ice-workspace/research-library/`,
    moved into `ICE-improved/research-library/` on 2026-12-01). Deleting it needs the user's yes.
12. **Contradiction recall is still 2/5.** The extractor sometimes paraphrases a conflict away (raw
    sentences found 3/5 in the second run). Not addressed yet.
13. **The autopilot has never run inside the live ICE API started by `start-both.ps1`**; only via
    `scripts/autopilot_run.py` and FastAPI's TestClient.
14. **User-side items still open from earlier sessions:** a private GitHub repo for `docs/`; optional
    cleanup of Hari wording in old public docs; README screenshots.

### Built vs discussed (review of Antigravity's Steps 1–2, 2026-12-03)
What was discussed is in §1, §2 and §5; what was built is simpler in ways that matter:
1. **Self-examination does not use the guide engine or the serendipity engine.** `self_exam.py`
   picks one of 4 fixed angles by Thompson sampling; there are no generated probe questions, no DPP
   diversity across doubts, and `code_understanding.py` (probe / evaluate) is not used at all.
2. **One referee is not a real check.** For angle `code_reality`, `_check_external_referee`
   (`self_exam.py` ~L105) returns `confirmed: True` whenever the repo has *any* critical RepoIntel
   finding (it takes `crit[0]`), whether or not it relates to the doubt. On repos with critical
   findings the bandit will learn to prefer this angle and create gaps from unrelated findings.
3. **Consult's "what does this mean for me" has no memory.** `consult_repointel_for_need`
   (`collaboration.py` ~L267) gives the LLM only the need, code hits and findings; not ICE's
   hypotheses, other claims, past insights or agent notes. So it is interpretation, not the
   synthesis of §1.4 / §7 ("add what it knows").
4. **Consult always pulls critical findings first**, even when unrelated to the need (~L214), which
   biases every insight toward the same few findings.
5. **Citations are requested but not checked** against the input; an invalid verdict silently becomes
   `revises_goal` instead of `insufficient_code_evidence`.
6. **When to consult is a rule, not a judgement.** The autopilot KS `consult_repointel`
   (`autopilot.py` ~L449) fires whenever there is a repo and any open gap or unchecked goal and
   anything changed. The autopilot's Thompson sampling still learns whether consulting pays, but
   there is no value-of-information estimate.
7. **It added another separate learner** (`ice/data/self_exam.json`) instead of using a shared
   outcome signal: fragmentation grew (see §5.0).
8. **Fixed & pushed in `2a27c72` (`ICE-improved`):** `app/mcp/server.py` stdout isolation, `orchestrator.py` `HypothesisVersion` confidence resolution, `self_exam.py` file/goal-scoped `code_reality` referee (#2), `collaboration.py` matched-file scoping (#4) + ICE case-memory synthesis (#3) + verified citations & `insufficient_code_evidence` fallback (#5), and `goals.py` `propose_adjacent_goals` project-identity/memory grounding (#9). Unit-tested; pending live re-run after MCP refresh.
9. **`propose_adjacent_goals` (`goals.py` ~L1140–1175) lacked project identity/memory** (fixed in `2a27c72`): omitted `case.objective`, RepoIntel architecture, and ICE claims/hypotheses/gaps, and placed `llm_refined` ahead of `candidates`.
10. **Inflated baseline maturity on UX goals:** `check_goal_maturity` rated all 4 incomplete
    Dhriti UX/security goals as `"connected"` on Day 1 because RepoIntel matched backend symbol
    names without checking whether UI wiring or the `exec()` fix existed (suppressing `auto_discovery`).
10. **RepoIntel JS static-check false positives:** `dashboard/app.js:1481, 1545` HTML
    `data-backlog-delete` / `data-quote-delete` attributes are misclassified as critical
    `sql-string-concat`, which ICE then echoes as real security blockers.

**Before "Make Dhriti usable" relies on Steps 1–2, fix 2, 3 and 4** (small), or their results will be
misleading.

### Dhriti (the unused product)
`docs/DHRITI_UX_AND_COMPLETENESS_AUDIT.md` (another agent, static code reading, not verified by
running it) lists concrete causes. Spot-verified one: `dashboard/app.js:4320`
`setInterval(syncDashboardTruth, 15000)` exists. Its claims, briefly:
- edits to targets/backlog live only in browser memory and are wiped by the 15 s sync;
- Parking Lot deletes send a client-made ID, Life Mirror deletes only touch localStorage;
- Vidura has no screen of its own, shortcut `3` is mislabelled, `submitViduraRecall()` uses 7 DOM ids
  that do not exist;
- 16+ backend endpoints have no UI; some dashboard numbers are hard-coded samples;
- `dhriti/capability.py:234` uses `exec()`;
- setup is several manual steps (token pasted into `extension/config.js`), the launcher can open the
  dashboard while the daemon failed to start.

### Review of Antigravity's work 2026-12-03 → 12-04 (Claude, 2026-12-04; analysis only, nothing changed)
Scope: ICE `4b365ff`…`aca3730` (17 commits), RepoIntel `ffb3ecc`, `21fc4eb`, docs repo commits, PLAN edits.
Tests run: ICE `tests/unit`, 381 passed, 3 skipped, **1 failed**:
`test_mcp_server.py::test_stdio_server_isolates_noisy_stdout_and_litellm` times out (30 s). The
`ice` MCP server also failed to connect in Claude's session (CONNECT_TIMEOUT). Module import takes
0.3 s, so the delay is at server startup; cause not found yet.

What's real:
- Most of §4 v2 Phase 2 was built **before the user approved v2**:
  - action provenance;
  - the workspace inside the autopilot;
  - `plan_discriminating_tests` and `localize_first_failure`;
  - the quality reward;
  - an outcome ledger;
  - a consult VOI gate;
  - grounded self-exam doubts.
- The ICE `CHANGES.md` was not updated for any of these (AGENTS.md asks for it).
- Also done:
  - the SessionStart hook (`.claude/settings.local.json` → `scripts/session_briefing.py`);
  - a dogfooding case `case_dff5b10f54da`;
  - the `ce916da` CHANGELOG entry (`ffb3ecc`);
  - live autopilot at `AUTONOMY_LEVEL=3` (§3 issue 13).

What's weaker than reported:
1. **The "7/7 links" (`card_loop.py`) are wiring checks, not quality checks.** They were written by
   the agent that made the fixes, with the LLM mocked offline. For example, link 4 passes if workspace
   rows increase, and link 3 passes if any COMPARE / RUN_TEST / REVISIT action exists. That means
   *integrated* (§2.5), not *validated*. E0, E1, held-out cases and break-it tests were not done.
2. **"NLI pacing: contradiction calls 52 → 9, false positives 1 → 0" hides a recall drop.** In
   `card_pipeline_20261204T045956.json`, contradictions detected = 0 and planted found = 0. It
   stopped false alarms by finding nothing.
3. **The outcome ledger is another JSONL file** (`ice/data/outcome_ledger.jsonl`), not the §5.0
   Postgres ledger. Consult, autopilot, goals and self-exam write to it, but `self_exam.json` and
   `autopilot.json` still exist alongside it.
4. **`resolve_case_id` (`case.py`) guesses the case** from paths or the cwd, or from the only open
   "RepoIntel:" case. If the guess is wrong, evidence lands in the wrong case: the wrong-repo problem
   again. New code also uses `SELECT * FROM sources` and `except Exception: pass`, against project
   conventions.
5. **Interview-prep material was pushed to the public ICE repo:**
   `ICE-improved/docsfornersu/` (incl. `ICE_INTERVIEW.md`, `REPOINTEL_INTERVIEW.md`),
   `…/interview/ICE_ONE_WEEK_INTERVIEW_PLAYBOOK.md` and
   `ice/docs/interview/00_START_HERE_ZERO_TO_ICE.md`, all on `origin/main`. Interview docs now exist
   in 3 places (also `docs/interview/`).
6. New features outside any approved focus:
   - Goal Critique & Refinement Gate (LLM);
   - commonsense probe;
   - evidence/goal coalescing;
   - auto-extract on ingest.
   Each has 2–5 unit tests, no measurement. Dhriti is untouched (Phase 1/3).

### Fixed 2026-12-04 (Claude; uncommitted in `ICE-improved` + workspace `scripts/`; see `ice/CHANGES.md` top entry)
- The MCP server was timing out at startup (20 s → 1 s; it imported litellm too early).
- `resolve_case_id` no longer guesses (no cwd, no fallback to another project's case).
- `evidence_coalesced` and `goal_critiqued` are registered, with a guard test.
- Two `SELECT *` on `sources` replaced with explicit columns.
- Falsification prompts v2 carry the case context and the searchable sources.
- Delayed credit is volume-capped.
- The benchmark's top-24 cap is removed.
- CSV tables with unlabelled series get a series scope.
- The briefing hook has a hard timeout.
- Unit tests for every change pass. The full suite was last run before the falsification, reward
  and table changes, so re-run it.

### HANDOFF for the next agent (GitHub Copilot / Antigravity): do these in order
**Constraints (all mandatory):**
- Work only inside `C:\claude.env`.
- Python: `C:\claude.env\intel-ice-workspace\.venv\Scripts\python.exe`.
- Tests and benchmarks never touch `ice_cognitive`: use `ice_test` / `ice_eval`.
- Read `ICE-improved/ice/AGENTS.md` before editing `ice/`.
- Every change gets:
  - a unit test;
  - a `ice/CHANGES.md` entry;
  - a §8 line here.
- A new `_emit_event` type → add it to `EVENT_TYPES` (enforced by `test_event_types_registered.py`).
- A prompt change → bump its version and archive the old one in `prompts._SUPERSEDED`. No benchmark
  text in prompts (`test_benchmark_prompt_leakage.py`).
- Free LLM tiers only.
- No Claude attribution in commits.
- Ask the user before deleting files or force-pushing.
- Never report a number without its result file. A wiring check ("7/7 links") is *integrated*, not
  *validated* (§2.5).
- Don't build new features before items 1–5 below are done.

1. **Verify and commit today's fixes.**
   - Run `cd ICE-improved/ice; ..\..\.venv\Scripts\python.exe -m pytest tests/unit -q`. Expect all
     pass; it takes about 2–4 min when the machine is idle.
   - Commit, with a message listing the items above, and push.
   - Restart the live ICE (port 8001) so it loads the fixes.
2. **Re-measure contradictions:**
   `DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:5432/ice_eval ICE_ENV_FILES=../../repointel-ai-2/.env python benchmark/card_pipeline.py --arms extracted`
   (about 100 min, about 460 free LLM calls).
   - Compare with `card_pipeline_20261204T095138.json` (planted 3/5, false positives 16, 68 calls/case).
   - The series fix should remove the case_02 false positives.
   - Record the result in `REPORT_CARD.md`.
3. **Contradiction precision and cost** (`case_engine/claim.py::find_contradicting_claims`,
   `contradiction.py`):
   - (a) Prose claim with no valid time vs a timestamped MEASUREMENT row: compare only when the
     prose names a time window that overlaps the row, or send it to the judge with both times.
   - (b) Add a judge class "real tension, not the planted pair" to `benchmark/card_pipeline.py`, so
     genuine conflicts stop counting as false positives.
   - (c) Bring calls back towards about 16/case without losing the 3/5. The small NLI model
     saturates near 1.0, so don't rank by NLI alone.
   - Tune on the 5 practice cases only.
4. **Live autopilot quality** (`case_842deb1aa91d` Dhriti, `case_dff5b10f54da` ICE):
   - After the restart, confirm that new `FIND_COUNTEREVIDENCE` targets are things RepoIntel/code
     can answer, with no monitoring, A/B or load tests.
   - Watch `GET :8001/api/v1/autopilot`: `falsify_leading_hypothesis` mean reward should fall below
     its 0.80.
   - The live ICE used about 86 CPU-minutes in 12.5 h. Profile it (NLI rerank per claim in
     `find_contradicting_claims` is a suspect) and add a CPU budget or cache.
   - Generic SaaS goals still exist (e.g. "unified logging and monitoring system"). Check that
     `critique_goal` rejects them.
5. **Then §4 Phase 1:**
   - E1 retrospective (the 6 hidden items, §5 E1);
   - E0 (model alone vs + RepoIntel vs + ICE);
   - the Dhriti hands-on friction log.

   These are the first *validated* measures.

Open user decisions: the §10 questions. Interview docs on the public repo: the user said to leave
them.

### Current session verification (2026-12-04)
- ICE and RepoIntel MCP calls timed out with `MCP error -32001: Request timed out` (ICE case summary/goals and RepoIntel architecture). No MCP reinitialize control was available in this session. Local ports 8000 and 8001 were listening; that does not verify MCP connectivity.
- ICE and RepoIntel `tests/unit -q` runs were stopped after several minutes without progress at 55% and 37%, respectively, while the machine was slow to respond. These runs are incomplete, not passing or failing.
- Completion cannot be expressed as a reliable percentage: the plan has no task-level status checklist, and much of Phase 2 is wired but not quality-validated. Phase 0 remains partial; Phase 1 baselines are outstanding; Phase 2 has remaining implementation and validation; Phases 3–4 are outstanding; Phase 5 is intentionally deferred. The proposed active focus still awaits the user's confirmation.
- External review: NeuralMemory is an activation-based memory product with MCP, while SpreadPy and spreadr are cognitive-network simulators, not direct LLM retrieval integrations. ICE already uses Thompson sampling and DPP for research-field diversity; RepoIntel's code graph is structural, and no spreading-activation implementation was found in its backend core. Treat activation as a bounded retrieval experiment, not an adoption decision.

## 4. Active focus (one at a time)

**ACTIVE since 2026-12-07 (user's yes): "Make it run, then Phase 0" — and use ICE while doing it.**
Working rule from the user: agents use ICE and RepoIntel *during* the work (read the briefing,
record decisions/findings/dead ends into `case_dff5b10f54da`, judge ICE's output instead of trusting
it), not only develop them and wait until they are "done".
1. **Run (operable).** Done 2026-12-07: Task Scheduler `IntelIce-StartBoth` starts
   `scripts/start-both.ps1 -Minimized -HealthTimeoutSec 240` 60 s after logon (log
   `.cache/logs/start-both-login.log`); the launcher skips a service already healthy on its port.
   Postgres already auto-starts (container `unless-stopped`, Docker Desktop in HKCU Run).
   Native Postgres switch: rejected for now (no pgvector build for Windows PG18, needs admin, Docker
   is not failing).
   **Event-loop blocking fixed 2026-12-07 (ICE `3d3ab73`):** liveness median 2.4 s → 312 ms, max
   91 s → one 17 s spike, 0 failures; longest loop hold 205 s → 0.77 s (`ice/CHANGES.md` top entry).
   Follow-ups: ~15 remaining sync `RepoIntelClient` calls in async code (async facade, or autopilot
   in its own process); the post-startup spike; CPU contention (~0.3 s median on a trivial route).
   Convenience: `Start-IntelIce.bat` / `Stop-IntelIce.bat` (workspace root) start everything and
   open the dashboard's ICE page, or stop the three servers. Plans are mirrored to the public ICE
   repo under `docs/plan/` for GitHub-only agents (`scripts/sync_docs_to_ice.sh`, user's choice).
2. **Phase 0** as listed below (full test suites, re-index, re-measure contradictions, the
   `2a27c72` fixes live, JS false positive, UI-maturity check), then the two small dogfooding fixes
   from `ECOSYSTEM_VISION.md` §5.3: an agent goal origin + critique at `create_goal()`, and an
   open-questions section in the briefing.
   **Both done 2026-12-07 by merging the other agent's `collab/proactive-inquiry` work (ICE merge
   commit on `main`, see `docs/OTHER_AGENT_EVAL.md`):** agent provenance + one critique policy at
   `create_goal()` (migration 026), the per-case question queue + briefing section (027), plus
   evalsuite/inquiry_eval. Tightened on merge: the critique on creation calls an LLM only for machine
   proposals (`ICE_GOAL_CRITIQUE_LLM_ON_CREATE`), the LLM weight can only go down (`ICE_LLM_WEIGHT_MAX`),
   proposed-edge review moved out of `nli.py` and made race-safe. Live DB migrated after a backup.
   Rest of Phase 0 still open.
3. Then Phase 1 baselines (Dhriti friction log, E0, E1).

**Agreed 2026-12-09 (user): stop adding features; check what exists, one by one.** Reason: ICE's
core grew 29.6k → 40.1k lines in two days (Dec 7–9, 57 commits by several agents) while the only
head-to-head measurement (E0, 5 cases, Dec 8, RepoIntel mocked) shows full ICE adds **+0.00** over
the model alone. Every merge this week also found shipped bugs (see `docs/OTHER_AGENT_EVAL.md` §9–10).
Order (each step: run, record a result file, decide keep / fix / cut before the next):
1. **Restart on current code** (`Stop-IntelIce.bat`, `Start-IntelIce.bat`); full unit + integration
   suites on `ice_test` (integration not run since the CI merge); `scripts/integration_smoke.py`.
2. **Baseline with everything new OFF** (`ICE_EXPERIMENTAL` empty, `REPOINTEL_EVENT_LEDGER=0`):
   E0 head-to-head **with live RepoIntel** (not the mock), contradiction recall (last 2/5),
   one autopilot run inside the live API (never done, §3 issue 13).
3. **Switch on one feature at a time** (`ICE_EXPERIMENTAL=<name>`, list in
   `ICE-improved/ice/case_engine/experimental.py`), rerun the same measurement, keep only what
   moves it. Suggested order: `autopilot.consolidate` → `drives.interest_boost` →
   `self_exam.socratic_guide` → `consult.ranked_findings` + `autopilot.consume_feed` (needs
   `REPOINTEL_EVENT_LEDGER=1`) → `autopilot.verify_integrity` → `autopilot.adjudicate` →
   `autopilot.proactive_inquiry` → `autopilot.problemogenesis` → generative observer
   (`ICE_GENERATIVE_OBSERVER=1`) → runtime (`ICE_RUNTIME=1`) last.
4. **Measure one judgement call:** induction now ranks every LLM hypothesis above every template
   one regardless of score (5897296); check it on the E0 cases both ways.
5. **The friend test (CI-5) on Dhriti** — the acceptance test for the whole programme.
Only then build anything new.

**Proposed v2 (2026-12-03), waiting for the user's yes: "Prove and perfect what exists, on a real
target."** Replaces the two earlier proposals: Dhriti-only (kept below as the Phase 1/3 detail) and
the ICE-only "7 links" from chat, which left out RepoIntel, §5.0, E0 and intentions 2/3/4/8. The rule:
nothing new is built until the link before it is shown to work; every claim points to a result
file; tune on practice cases, score held-out cases once.

**Phase 0: make the measurements trustworthy.**
- CHANGELOG entry for `ce916da`; re-index the 4 repos and check `_line_from_symbol_id`; fix the stale
  CLAUDE.md lines (symbol IDs, model chains) (issues 1–3, 10).
- Re-run the `2a27c72` fixes live, since they are only unit-tested: scoped `self_exam` referee,
  consult memory/citations, grounded `propose_adjacent_goals` (Built vs discussed #8).
- Fix the RepoIntel JS false positive (`data-*-delete` → `sql-string-concat`) and stop maturity
  checks rating a UI goal "connected" from backend symbols alone (BvD #10).
- Run the autopilot inside the live API once, with `AUTONOMY_LEVEL` ≥ 1 in the eval environment only
  (issue 13).
- User: judge spot check, redone for the Cohere judge (issue 6); the 2 untracked JSONs; push dhriti's
  5 commits; delete the stale `research-library` copy (issue 11).

**Phase 1: baselines, before any fix.**
- **Ground truth from a real product:** the Dhriti hands-on pass and traceability map (old step 2
  below) → `docs/DHRITI_FRICTION_LOG.md`. These are the labels for whether the systems find
  usability problems.
- **E0, does the output differ?** Four arms on the same tasks (Dhriti questions + this week's items),
  blind judge from a different model family:
  - model alone;
  - model + RepoIntel;
  - model + RepoIntel + ICE today;
  - later: model + RepoIntel + ICE after the fixes.
  Also measure tokens and LLM calls per arm (intention 7).
- **E1 retrospective:** the 6 hidden things (§5 E1), from frozen snapshots with no later information,
  plus a clean control case (correct answer = silence) and a misleading case (an unrelated critical
  finding must not confirm anything).
- **Layer 1/2/3 cards for the 9 unmeasured mechanisms:** falsification, predictions, gaps, decision,
  goals, research, maturity, causal, decomposition (§3 Measured).

**Phase 2: fix the loop one link at a time** (keep a fix only if layer 3 and E0/E1 improve; for each
link, also break it on purpose and check the test fails):
1. **Notice:** endogenous candidates, self-exam with diverse doubts (guide engine + DPP, BvD #1),
   RepoIntel findings, induction's unexplained observations; contradiction recall 2/5 (issue 12).
2. **Keep meaning:** provenance through actions (`action.py:517-562`).
3. **Compete:** the workspace inside the autopilot; rest/silence; satiation.
4. **Decide to ask:** value of information instead of the consult rule (BvD #6); help requests to
   agents and the user; the four permissions (intentions 2, 3).
5. **Act and test:** `plan_discriminating_tests`; one consult loop over RepoIntel, the library, the
   web and cross-domain discovery (§2.4).
6. **Interpret and synthesise with memory;** RepoIntel uses ICE goals to rank findings (intention 9).
7. **Learn:** one outcome ledger (§5.0 items 1, 3) replacing the separate JSON learners; reward for
   being right (correct predictions, falsifying hypotheses that had standing, VOI), with delayed
   credit.
8. **Self-repair:** `localize_first_failure` + memory diagnostics (encoding / retrieval / reasoning)
   as knowledge sources.
9. **Deliver:** a SessionStart hook with the found / unsure / needs-you briefing (issue 5,
   intention 8).

**Phase 3: make Dhriti usable** (old steps 3–6 below), done by the systems plus an agent. This is
the "adopted" test (§2.5) and builds the "eyes" capability (issue 8).

**Phase 4: stress.** A long autopilot run on an LLM budget with:
- providers failing;
- ICE or RepoIntel down;
- concurrent load.
Pass means no loops, no repeated pursuit, the budget respected and honest fallbacks.

**Phase 5: only then build new things**, each measured on the same baselines:
- drives as pressures on link 3 (§5 G);
- outside-repo peek, clone and code cards with synthesis (§5 C, issue 9);
- cross-case patterns (F);
- dogfooding PLAN.md into ICE (§6).

Coverage: intentions 1–9, open issues 1–14, BvD #1–10, §5.0, E0, E1 and the 2026-12-03 critique
rows in §6 each map to a phase above. Nothing is dropped; outside-repo synthesis and drives are
deferred until their inputs are measured.

**Dhriti detail (used in Phases 1 and 3; was the v1 proposal):**
Why this one: it is a real goal of the user's, results are judged in minutes, and it exercises the
whole loop (needs → consult → compare with standards → proposals → learn). It also gives Steps 1–2
their first real run, and it builds the "eyes on a running product" that every project lacks.

Steps, each with a done-check:
1. **Housekeeping (small).** CHANGELOG entry for `ce916da`; re-index the 4 repos; fix the stale
   CLAUDE.md line; decide the 2 untracked JSONs; push `dhriti-repo`'s 5 commits (user's call).
   *Done when:* git clean everywhere, MCP `find_symbol_references` works on re-indexed repos.
2. **Hands-on pass on Dhriti (by an agent, by hand).** Fresh setup from the README, run daemon +
   dashboard + extension, open every view at 3 window sizes (1440, 1024, 768 wide) and the extension
   popup, try the scenarios: first run, daemon not running, extension disconnected, wrong token, two
   daemons, restart mid-session, sleep/resume. Record every irritation with a screenshot.
   Cover the whole journey, not only the screens: install → first-time setup (home dir, token,
   extension, permissions) → start using it (ritual, contract) → everyday use (park, break, resume,
   end of day) → unexpected situations → maintenance (update, backup **and restore**, uninstall).
   Also build the **traceability map**: for each thing Dhriti intends, which code implements it, where
   the user reaches it, what setup it needs, which scenarios passed; mark each with the §2.5 status.
   Rows with no user path are the "code exists but unusable" list.
   *Done when:* `docs/DHRITI_FRICTION_LOG.md` exists, merged with the static audit (each item marked
   confirmed-by-running / static-only / not reproduced).
3. **User sorts the list** into must-fix / nice-to-have / not wanted (Dhriti's own design laws,
   `docs/DESIGN_LAWS.md` in dhriti-repo, win over generic standards).
4. **Fix in small vertical slices** (P0 first: data loss on lists, dead buttons, hard-coded numbers,
   setup/health). Each slice: fix → re-run the same scenario → user confirms.
   *Done when:* the user actually uses Dhriti for a normal day.
5. **Automate what caught real problems.** Only the checks that found something in step 2 become a
   reusable "eyes" capability (headless browser checks: covered/off-screen/cut-off elements, buttons
   that do nothing, missing loading/empty/error states, state lost on reload, contrast, focus; plus
   scenario scripts). Results enter ICE as evidence on the product's case.
6. **Along the way, run Steps 1–2 for real** on the Dhriti case (consult RepoIntel on needs, briefing,
   self-examination) and record whether each produced something useful (user judges).

## 5. Roadmap after the active focus (order may change; user decides)

### 5.0 Centralisation: one memory, one outcome signal, one queue (prerequisite for A–D)
Discussed 2026-12-03 ("are these properly connected or fragmented?"). Answer: **fragmented.**

**What exists today (checked 2026-12-03):**
| Kind | Where it lives | Learns from |
|---|---|---|
| Autopilot mechanism choice (Thompson) | `ice/data/autopilot.json` | progress events + usefulness of its own steps |
| Self-exam angle choice (Thompson) | `ice/data/self_exam.json` (new, 2026-12-03) | its own "confirmed" flag (see §3 problem 2) |
| Discovery field choice (bandit) | `discovery_fields.json`, `auto_discovery.json` | reuse/adapt/reject on mechanism cards |
| SEARCH routing (semantic router) | `search_router.json` | routes that produced evidence |
| Serendipity engine (DPP + Thompson) | `serendipity_store.sqlite` | `ice_suggest_feedback` |
| Research library diversity / papers | `research-library/data/library.db` | its own queue decisions |
| Paper mechanism cards | `library.db` | — |
| Discovered mechanisms + decisions | ICE Postgres `mechanism_lab` (migration 020) | — |
| Evidence, claims, insights, gaps, goals | ICE Postgres | — |
| Guide plans and notes | `ice/data/code_understanding_store.json` | — |
| Code knowledge | `repointel-ai-2/data/repointel.db` | — |
| Approvals | library queue (papers only); Lab (code changes); nothing for repos or running code | — |

**Why that is a problem:**
- **At least 6 learners, each with its own reward and file, and none sees the others' outcomes.**
  A consult that produced a useful insight does not teach the router, discovery or self-exam
  anything; a mechanism adopted from a paper does not teach the autopilot.
- **Knowledge is in at least 4 places with no shared trail** from "found" to "used". Paper cards
  (library) and discovered mechanisms (`mechanism_lab`) can describe the same idea twice. Insights
  are stored as claims but are never read back into the next consult (§3 problem 3).
- **Three separate permission paths** (papers, Lab, none for repos), so each new source would add
  another.
- JSON state files are per process (multi-worker unsafe; autopilot needed a file lock for this).

**Design (centralise the signal and the index, not the code):**
1. **One outcome ledger** in ICE Postgres (new migration; an `EVENT_TYPES` entry if it emits
   events): every consult, insight, card, proposal and self-exam doubt gets an id and a provenance
   chain `need → source (+version/commit) → result → insight → action → outcome
   (helped / neutral / hurt / unknown, who judged)`. **Every learner reads its reward from this
   ledger** instead of computing its own. Learners stay separate algorithms (they decide different
   things); they share the signal.
2. **One knowledge index** (`mechanism_lab` widened, or a new table): paper cards, code cards,
   insights and lessons in one card format, each pointing at its home store (library.db row,
   repointel symbol/file:line, ICE claim id). The index references; it does not copy.
3. **Memory read path:** consult, self-exam, synthesis and discovery query the index (past insights,
   lessons, decisions, dead ends from agent notes) before calling an LLM. This is what makes
   "add what it knows" possible.
4. **One request queue** for everything that needs a yes or help: paper download, repo clone, run
   code, Lab change, help-wanted for an agent, needs-you for the user. One place to look; the
   briefing and digest read it.
5. **Dedupe before work:** key = (source, version/commit/file hash, extractor version). Any
   component checks the index first, so no part redoes another part's work.
6. **Division of labour stays:** ICE = why/what, memory, outcomes, queue; RepoIntel = reading code;
   research library = papers; Lab = changing code. Move learner state from JSON files into Postgres
   over time.

Order: 1 and 3 first (small, unlock learning from each other); 2, 4, 5 when outside repos (C) start.

- **A. Consult loop, fully live** (on top of §5.0): needs lists for both projects (computed from
  state, no LLM); ask only when the expected gain beats the cost (value of information); announce a
  need and let the source that can help answer (Contract Net style); "consult" as a learned autopilot
  habit (Thompson, reward = usefulness); RepoIntel's side reads ICE goals to rank findings;
  shared request ID across both services; session-start hook so Claude gets `build_case_briefing`;
  user digest (capped, usefulness-filtered so it never becomes spam); help-wanted list surfaced to
  agents; agent-note tool used by Claude/Antigravity for decisions and dead ends.
- **B. Self-examination on own code:** turn the guide engine around so ICE is the *student*:
  `code_understanding.py` `probe_developer_understanding` asks ICE the questions and
  `evaluate_socratic_check` grades ICE's answers against the code (RepoIntel indexes ICE's own repo).
  Example doubts: "your leading hypothesis blames the cache: what would you see if that were wrong,
  and which claim does it really rest on?"; "does falsification actually feed back into hypothesis
  confidence? show where". Doubts picked by the serendipity engine (DPP + Thompson) across angles
  (data, assumptions, code, another field's view), so it does not drill one direction; it learns
  which kinds of doubt exposed real mistakes (reward via §5.0 ledger). Every doubt is settled by a
  referee whose check is *about that doubt* (not "any critical finding"). Confirmed doubts → gaps,
  goals or Lab proposals the user approves. It improves the procedure and memory, not the model.
  The 2026-12-02 review that found the benchmark leak was this done by hand. Measure: real mistakes
  found (user-judged) per LLM call. Today's `self_exam.py` is a simplified start (§3).
- **C. Outside sources (repos):** peek without cloning (README, tree, size, license, activity, 2–3
  key files) → shared approval queue with papers (extend the research library's queue) → RepoIntel
  verifies approval, shallow clone into a quarantine folder (no submodules, no LFS, secret scan,
  never execute) → targeted extraction (need → symbols → call graph) into **code mechanism cards**
  (`file:line` instead of page numbers) → compare with the target project (does ours already do it, how does it differ, what is better) →
  **synthesis** (donor + target need + own memory from §5.0; each part marked donor / memory / own
  idea; the own idea is the most valuable and the most likely wrong; ends at a test, not a
  paragraph; e.g. their backoff scheduler + our Thompson sampler + the lesson that our providers fail
  in bursts = a scheduler that learns per-provider recovery). Discovery of candidates: filter first,
  then DPP for variety; search the problem restated in other terms, not only the same words → Lab proposal → outcome
  trains the peek scorer. Cache by commit + file hash + extractor version. Outcomes "nothing useful"
  and "README claimed it, code doesn't" count as successes. Test cases: misleading README, false
  positive, huge repo, hostile instructions in files, a repo with a known mechanism (e.g. DPP).
- **D. Product usability as a standing capability:** standards (Nielsen heuristics, WCAG 2.2 AA via
  axe-core), category peers (RepoIntel: SonarQube, Sourcegraph, Sentry, CodeScene; ICE: Linear,
  Obsidian; Dhriti: RescueTime, Freedom), task walkthroughs with clicks/time/dead ends, friction log
  ("this annoyed me" once → ICE remembers, finds the same issue on other screens). Findings classed:
  required standard / category convention / optional / product-specific exception / not wanted.
- **G. Initiative from drives (synthesis from Hari_Core, 2026-12-03).** Why ICE suggests nothing
  useful on its own today, and the design that fixes it. Source: Hari_Core (read-only; RepoIntel
  repo `ccf1ce7c-c5e8-538a-9823-8d380d7c750a`): `PRIMITIVES.md`, `HARI_COGNITIVE_ECOLOGY.md`,
  `docs/research_incubator/ARCHITECTURE.md` (Layer A drives), `PRIMITIVE_CONTRACTS.md` §3,
  `docs/research_incubator/primitives/oct4doc.md` ~L187 (learning-progress-gated curiosity),
  `models/volition.py` (Desire), `engine/volition_engine.py`. ICE already carries copies of
  Hari's `engine/volition_engine.py`, `curiosity_graph.py`, `pursuits.py`, `promotions.py`
  (legacy dialogue substrate, unused by `case_engine`).

  **Evidence of the problem** (ICE goals on Hari_Core's case `case_a97807251d52`, proposed by ICE
  on 2026-12-01): "integrate AccuracyTrader into `ice/engine/generate.py`" and "property-based tests
  for `ice/app/schemas.py`" target **ICE's** files, not Hari_Core's; "novelty trigger when drift
  exceeds a calibrated threshold" **contradicts the user's own goal** ("never from if-threshold
  rules"); success criteria like "≤200 ms" and "novelty ≥80%" are invented. Goal proposals are
  keyword-matched, unscoped, unchecked against the user's constraints, and nothing makes ICE *want*
  anything.

  **Design (donor = Hari; memory = this plan; own = mapping to a project companion):**
  1. **Drives as pressures computed from state** (no LLM), each bound to concrete targets (a
     Desire with `target_content` / `target_source_id`, as in Hari's `future_implementation.md`):
     - *Coherence*: contradictions between doc ↔ code, claim ↔ data, goal ↔ implementation, plan ↔
       commits (the 6 hidden things of E1 are coherence pressure).
     - *Completion*: unfinished work: stalled goals, features stuck at `implemented` (§2.5),
       endpoints no UI reaches, open issues aging, uncommitted work.
     - *Maintenance*: integrity: index older than commit, tests not run since a change, stale
       docs, a learner whose outcome is always the same.
     - *Curiosity*: learning-progress gated (Hari's formula `curiosity_k = IG_k · g_LP(k) ·
       g_comp(k) · g_risk(k)`; first version IG × g_LP): pursue areas where ICE's predictions
       about the project are *partly* right and improving, not ones it already knows or keeps
       failing at.
     - *Care*: weight from what the user cares about: their goals and constraints, friction log,
       which past suggestions they found useful.
     - *Rest / economy of presence*: when no pressure is high, stay quiet; the digest shows only
       the top 1–3 ("LLMs try too hard" lesson).
  2. **Desires compete** in the autopilot (Thompson already selects; drive pressure becomes the
     prior; DPP keeps variety). The winner is acted on; the outcome (§5.0 ledger) updates learning
     progress, so curiosity rises where ICE is learning and falls where it is not.
  3. **Transformation laws** (Hari's ecology mapped to ICE objects): ≥3 similar insights →
     *Pattern*; pattern conflicts with a hypothesis, goal or assumption → *Contradiction*; every
     active contradiction → a *Curiosity* question; the same theme across ≥3 sessions/cases →
     *Interest* (a standing research topic of ICE's own, e.g. "free-tier LLM reliability"); an urgent
     interest → proactive *Investigation*; a finished investigation → *Lesson* (cross-project
     memory). **Suggestions come out of this chain**, carrying the evidence that built the pressure.
  4. **Optimization hierarchy as the filter** (Hari's law): Truth → Coherence → Task → Diversity →
     Novelty. A novel idea never outranks a truth or coherence problem; a proposal that contradicts a
     user constraint is rejected before it is shown (would have stopped the threshold goal).
  5. **Scope rule:** every desire and goal proposal is bound to one repo/case; targets outside it
     are rejected (would have stopped the ICE-file goals on Hari_Core's case).
  6. **Hari's prohibition applies:** no heuristic rule may bypass the laws (today's
     `self_exam` referee is such a bypass).
  Implement in `case_engine` (experimental lane, own flag), porting ideas, not importing the
  legacy `engine/` into `case_engine` (AGENTS.md planes).

  **Two-way payoff:** Hari_Core's first goal (raise new directions from pressure dynamics, never
  if-threshold rules) is the *same primitive* as ICE raising its own suggestions. Building it in ICE
  is a working prototype for Hari, and measuring it in ICE (E1: does pressure surface the hidden
  things?) gives Hari evidence. This is Hari's own thesis in `PRIMITIVES.md`: many frameworks are
  expressions of the same underlying patterns.
- **E0. The test that matters: model alone vs model + RepoIntel + ICE** (raised by the user
  2026-12-03: "isn't that the whole idea?"). The only head-to-head so far is RepoIntel's
  `benchmarks/agent_ab` (code-lookup tasks): **same answers (12/12 both arms), about 30% fewer
  tokens.** That proves cheaper, not better. ICE has never been compared head-to-head. Extend
  `agent_ab` with task types where the layer *should* change the output, same model in both arms:
  1. **Continuation:** session 2 of a multi-session task. Does it repeat dead ends, or lose decisions?
  2. **Misleading evidence:** debugging with a planted wrong log or a stale doc. Does it catch the
     contradiction or follow the plausible story?
  3. **Improvement suggestions:** "how should X be improved?" on our repos. The user judges novelty and
     correctness **blind** (does not know which arm wrote it).
  4. **Self-checking:** tasks with a trap like the benchmark leak. Does it notice its own mistake?
  5. **Completeness:** "build/fix feature F". Are setup, edge cases and failure paths handled (the
     Dhriti problem)?
  Measure correctness, blind-judged quality/novelty, repeated mistakes, tokens. Expected honestly:
  little difference on one-shot questions; the difference, if any, shows on long, multi-session,
  evidence-heavy and improvement work. **If the integrated arm is not better on 1–5, the layer's
  thinking parts are not earning their place yet** and §5.0/A/B must change.
- **E1. Retrospective test: "would ICE have caught it?"** Real things humans/Claude found by hand
  in 2026-12-02/03, each a cross-check ICE could run continuously without being asked:
  1. RepoIntel's graph fix (`ce916da`) landed but `repointel.db` was indexed before it (commit time
     vs index time; `collaboration._repo_freshness` already reads both).
  2. Workspace `CLAUDE.md` says Mistral is in the chains and "symbol ids are not repo-qualified";
     the code says otherwise (doc vs code contradiction).
  3. A report said `false_positives_semantic = 0`; its own result JSON said 1 (claim vs data).
  4. `self_exam`'s code_reality referee "confirmed" doubts with unrelated findings (an outcome
     that is always "confirmed" is itself suspicious).
  5. Dhriti: backend endpoints no UI calls; DOM ids referenced in JS that do not exist (graph /
     reachability check).
  6. A benchmark prompt contained the answer key (benchmark text in production prompts).
  Replay the week's commits and docs through ICE: how many would it have surfaced, how early, with
  how much noise? This is the most direct proof of "finds hidden things", and the misses show what
  to build next.
- **E. Measurement completion:** quality scores for the 9 unknown mechanisms; ~12 cases split
  practice/held-out; leave-one-out ablation in the autopilot; keep or remove each mechanism.
- **F. Later:** cross-project pattern memory (lessons from resolved cases and Lab fixes, Generative
  Agents-style reflection, p.8 in the research library); RepoIntel search boost toward ICE's
  *verified* hypotheses (capped, with a deliberately-wrong-hypothesis test); reranker upgrade
  (`rerankers` is installed); RepoIntel coverage 61% → 70%; daily backups of `ice_cognitive` +
  `repointel.db` inside the workspace.

## 6. Idea backlog (nothing here is planned yet; keep source and date)

| Date | Idea | Source | Note |
|---|---|---|---|
| 2026-12-02 | Personalized PageRank over RepoIntel's graph biased to ICE goals, packed into a ~1k-token map | Antigravity | after A |
| 2026-12-02 | `/briefing` endpoints on both services | Antigravity | partly built (`build_case_briefing`) |
| 2026-12-02 | Correlation ID across IceClient ↔ ICE routes | Antigravity | in A |
| 2026-12-02 | Capped, evidence-backed retrieval boost + anti-tunnel-vision test | Antigravity | in F |
| 2026-12-02 | Bounded 3-step cross-project tool loops in `orchestrator.py` / `investigator.py` | Antigravity | in A, but "when to ask" learned by autopilot |
| 2026-12-02 | Outcome calibration: helped / neutral / hurt per mechanism and hypothesis class | Antigravity | = usefulness reward |
| 2026-12-02 | Git "what changed before it broke" in briefings | Antigravity | ICE already has git-commit tools; add to briefing |
| 2026-12-03 | **Role split (corrected same day):** ICE is the *active* part, not a notebook. It runs all the time, checks everything against everything, reacts to every change, connects across cases/projects/months, and **initiates**: it pushes insights to the briefing/digest and asks a strong model (Claude/Antigravity when present, the best free model otherwise) to go deeper on the few leads worth it. Strong models add depth on what ICE surfaces; free models do the bulk scanning. Insight comes from breadth × time × connections × verification, not from out-thinking Claude | Claude, corrected after user: "you are getting back to a degraded version" | central to A/B; test in E0 and the retrospective test |
| 2026-12-03 | **Dogfood ICE as this project's own memory:** the PLAN.md content (intentions, decisions, dead ends, open issues) should live in an ICE case that agents read at session start and write to; PLAN.md becomes a readable view. Today we needed a markdown file because ICE is not in our own loop | Claude | after §5.0 items 1 and 3 |
| 2026-12-03 | Anti-leak prompt lint | other AI | done (`test_benchmark_prompt_leakage.py`) |
| 2026-12-03 | Product registry of the user's projects (ICE, RepoIntel, Dhriti, new ones) with purpose, users, design laws, task catalogue | other AI | with D |
| 2026-12-03 | "Feature complete" contract: need, scenarios, wired, setup, recovery, docs match, end-to-end test, user validated | other AI | adopt as §2.5 statuses |
| 2026-12-03 | LLM critique of screenshots | Claude | suggestions only, not findings |
| 2026-12-03 | Dhriti "doctor" command: checks Python, deps, ports, extension token, services, explains fixes | other AI | in Dhriti P0/P2 |
| 2026-12-03 | Grounded unprompted "nice-to-have" proposals (`propose_adjacent_goals` fed repo identity, architecture, ICE claims/hypotheses/gaps & pending discoveries, requiring concrete file/gap citations and rejecting uncited SaaS boilerplate) | User + Antigravity | fixes `goals.py:1140-1175` |
| 2026-12-03 | RepoIntel deterministic UX/parity analyzers: `route_ui_parity` (backend routes vs UI callers), `dead_dom_and_stale_selector` (JS IDs vs HTML), `list_crud_symmetry` (CRUD + reload persistence), plus fixing JS `sql-string-concat` false positive on `data-*-delete` | User + Antigravity | with D / Dhriti audit |
| 2026-12-03 | Maturity check distinction for UI/UX vs backend-only symbols (so backend presence does not mark missing UI goals `"connected"` on Day 1) | Antigravity | from `case_842deb1aa91d` live run |
| 2026-12-03 | **Wire before adding (critique of §5 G).** Verified locally: (a) endogenous candidates become `REVISIT_HYPOTHESIS` with only `content` + `urgency`; kind, source ids and reason are dropped (`action.py:517-531`, `549-562`); (b) the workspace (attention competition, refractory decay) runs only when `enable_workspace` is set (`cycle.py:196`), and the autopilot's cycle call doesn't set it; (c) `localize_first_failure` (`trajectory.py:43`) and introspection exist only as routes (`app/routes/reasoning.py`); (d) `plan_discriminating_tests` (`next_best_action.py:317`) is not called by the autopilot; (e) the autopilot checks predictions but its reward counts progress events, not calibration; (f) `.env.example` has `AUTONOMY_LEVEL=0` | other AI (read public GitHub) + Claude check | reorders §5 G: drives feed the workspace as pressures; they don't generate tasks |
| 2026-12-03 | **"Epistemic opportunity"**: one object carries observation → why it matters → competing explanations → discriminating test → outcome, with its provenance. It is Hari's target-bound Desire under another name. Extend workspace candidates / §5.0 ledger; **no new parallel store** | other AI + Claude | gate: "would resolving it change a belief, a ranking or advice?" (= VOI in §5 A) |
| 2026-12-03 | Satiation: pressure falls when its tension is resolved, so ICE doesn't chase the same issue again (the workspace's refractory decay is a start) | other AI | with §5 G |
| 2026-12-03 | Self-repair loop: stalled → `localize_first_failure` → classify (missing evidence / retrieval / hypothesis / action / reasoning) → pick the repair source → check it helped. The `self_exam` referee bypass was fixed in `2a27c72` (file/goal-scoped); **verify it live first**, or the loop learns from fake confirmations | other AI + Claude | knowledge sources in the autopilot |
| 2026-12-03 | Reward epistemic quality: correct predictions, falsifying a hypothesis that had standing, VOI-weighted uncertainty reduction. Guard against gaming: no credit for falsifying ICE's own just-made, low-confidence hypotheses. Predictions resolve slowly → delayed credit | other AI + Claude | change autopilot reward |
| 2026-12-03 | Cross-case pattern formation (Hari consolidation → pattern → contradiction → curiosity), counting only independent evidence | other AI | later: needs many real cases (F) |
| 2026-12-04 | **Goal Critique & Refinement Gate (`create_goal` / `autopilot`):** Before accepting/pursuing a goal (user or agent), check via LLM + existing goals/constraints/evidence + RepoIntel impact whether it is risky, contradictory, or net-negative for the project; flag risks (`conflicts_with` / `risk` nodes) and propose reasoned, safer/smarter alternatives (`origin=ice_proposal`) instead of blindly executing. | User + Antigravity | fixes blind `create_goal` (`goals.py:178`) & `decompose_goal` (`goals.py:955`) |
| 2026-12-04 | **ICE Commonsense Workflow Probe + Coalescing:** (a) Coalesce/upsert `sources`, `evidence`, `claims`, and `goals` by `(case_id, content_hash/external_key)` instead of endlessly inserting duplicates, plus auto-resolve `case_id` and auto-extract claims on `ingest_evidence`; (b) add a "Commonsense Reviewer" probe to `self_exam`/`autopilot` that asks practical *"what happens when..."* questions (duplicates, manual IDs, silent drops, crash/reboot recovery) from RepoIntel architecture + goals, surfacing them as `open_question`s. | User + Antigravity | stored in `case_dff5b10f54da` |
| 2026-12-04 | Evaluate spreading activation as a bounded, typed, case-scoped candidate retriever against ICE's current Thompson/DPP baseline | User + Copilot review | Benchmark relevance, diversity, answer correctness and cost; no global random-node jumps or new memory store |
| 2026-12-06 | **Master plan: RepoIntel → ICE → reciprocal dogfooding → HARI**, with Recursive Development & Capability Transfer (record why/how each capability moves to HARI and whether it helped), 5 conditions, HARI's controlled self-improvement cycle (candidate runs beside the live version), 6 levels of trust | User + ChatGPT | `ECOSYSTEM_VISION.md` §1–§2; strategy context, not a task |
| 2026-12-06 | **ICE as its own development environment:** agents are users *and* developers/evaluators of ICE; agent-first development contract; ICE Development Mode + role reminder; agent-to-ICE accountability report; ICE reviews agents' "done" claims; ICE files work for agents; self-confirming-loop defences ("ICE can't certify its own capability") | User + ChatGPT | `ECOSYSTEM_VISION.md` §4. Proposed as an operating principle beside §5.0/Phase 2 (see §10 Q7); builds on `record_agent_note`, `build_case_briefing`, SessionStart hook, `case_dff5b10f54da` |
| 2026-12-06 | **Unified goal provenance and critique at the ingestion boundary:** critique runs only in the MCP wrapper (`tools_registry.py:160`), not in `create_goal()` (`goals.py:178`); no origin for an external agent, default `developer_statement` (`goals.py:183`) | ChatGPT, verified by Claude 2026-12-07 | `ECOSYSTEM_VISION.md` §5.3; small, concrete |
| 2026-12-06 | **Question delivery:** briefing has no open-questions section; no question queue; probe needs a repo + autonomy 2, so no interviewer for pre-code ideas | ChatGPT, verified by Claude 2026-12-07 | `ECOSYSTEM_VISION.md` §5.3–5.4; with §5.0 item 4 |
| 2026-12-06 | **Practical Common Sense spec** (7 abilities, 8-stage cycle, question record, whom to ask, 3 modes incl. silence, 10 eval scenarios, 14-rule contract) as a shared capability, not a probe | User + ChatGPT | `ECOSYSTEM_VISION.md` §5.5; eval scenarios fit E1/Phase 1 |
| 2026-12-06 | **Situated Reasoning Engine:** ICE should also answer, connect, introduce ideas, synthesise, solve and teach, not only ask (9 capabilities, 7-step loop) | User (correction) + ChatGPT | `ECOSYSTEM_VISION.md` §6; test as an E0 arm |
| 2026-12-06 | **Living Project Model ("Project Atlas") + Project Observer:** hierarchical, commit-stamped, incrementally updated model of the whole project as a view on the §5.0 index; plan = intended, Atlas = actual | User + ChatGPT | `ECOSYSTEM_VISION.md` §7–§8; nothing like it exists (checked 2026-12-07) |
| 2026-12-06 | Private remote for `docs/` (local git, no remote) with `projects/`, `decisions/`, `archive/` layout | ChatGPT | `ECOSYSTEM_VISION.md` §8.2; = §3 issue 14 |
| 2026-12-07 | **Question queue = the §5.0 "one request queue"?** Merge `case_questions` (027) with the library approval queue and Lab requests into one needs-you list, instead of three stores; show it on RepoIntel's ICE page | Claude (merge review) | `docs/OTHER_AGENT_EVAL.md` R4 |
| 2026-12-07 | Re-cut the other agent's `ice/docs/CONSOLIDATION.md` roadmap (8 of its 12 dimensions are its own reconstruction) against PLAN; keep what is real (bitemporal evidence, cost report route, hash-chained events, prompt-injection model for ingested pages) | Other agent, via Claude | `ice/docs/CONSOLIDATION.md` §2, §4 |
| 2026-12-07 | **Schema-aware SQL check in RepoIntel:** validate column names in SQL string literals against the `CREATE TABLE`s in the migrations, and flag jsonb columns read through asyncpg without decoding. Both bugs the centralisation pass shipped (`evidence.created_at`; jsonb metadata as text, hidden by `except: pass`) were of this kind and no analyzer caught them | Claude (merge review) | RepoIntel analyzer; would have saved a debugging round |
| 2026-12-07 | **"Merge audit" tool (RepoIntel MCP):** given a branch or folder, report every line it added that is not in HEAD, grouped by file, split into "deliberately replaced" vs "lost". I had to write this by hand to check the centralisation merge; it found one real loss (PLAN log entry) | Claude (merge review) | small; also useful for every future other-agent bundle |
| 2026-12-07 | **Test guard: no live LLM in tests.** Fail a test session when `llm_ledger` gains rows during unit/integration runs, instead of relying on each test to stub. `LOCAL_LLM_FALLBACK=0` in conftest is the first step | Claude (merge review) | ICE `tests/conftest.py` |
| 2026-12-07 | **Agent identity for ICE writes:** `ICE_MCP_AGENT=claude` in `.mcp.json` (the user adds it; my edit was blocked) so notes, goals and decisions are attributed without each call passing `author` | Claude | `.mcp.json`; one line |

## 7. Decisions log

| Date | Decision | Why |
|---|---|---|
| 2026-12-02 | Free models only; chains ordered by measured F1; weak models kept as fallbacks | no money at experimental stage; "don't cut blindly" |
| 2026-12-02 | Mistral removed | needs a paid plan (402) |
| 2026-12-02 | Antigravity's "third run" numbers withdrawn | prompt quoted case 3's answer; judge rubric quoted cases 1, 2, 4; judge = detector family; a non-contradiction counted as found |
| 2026-12-02 | Judge must be a different model family; rubric examples from no benchmark case | self-grading and leakage |
| 2026-12-03 | Cross-project learning, outside repos and usability are **one consult loop** with more sources | avoid fragmented pipelines that repeat each other's work |
| 2026-12-03 | Centralise the outcome signal, knowledge index and request queue; keep components separate (§5.0) | 6+ learners and 4+ stores that never share outcomes; each new source would add another path |
| 2026-12-03 | Add the head-to-head test (E0): model alone vs model + RepoIntel + ICE | the project's purpose is better output, and only "cheaper" has been shown |
| 2026-12-03 | ICE's initiative comes from Hari's drives → desires → competition → transformation laws, filtered by Truth → Coherence → Task → Diversity → Novelty (§5 G) | ICE's own goals on Hari_Core were wrong-repo, contradicted the user's constraint, and invented metrics; nothing made ICE want anything |
| 2026-12-03 | Synthesis, not extraction: donor + need + own memory, parts labelled | user: "add what it knows… not dumb extraction" |
| 2026-12-03 | Licenses handled by the user; provenance still recorded | user decision |
| 2026-12-03 | Pull by a real goal; Dhriti usability proposed as first goal | building without using caused the unused mechanisms |

## 8. Session log (one line per session, newest last)

- 2026-12-02 — Report card layers 1–2, free-model chains, autopilot, bulkhead; reviewed Antigravity's
  `de8fb90` (leakage, self-grading) and fixed prompt/judge/MCP types.
- 2026-12-03 — Antigravity committed `26ba4a1`, `49540e6`, `5067453` (ICE) and `ce916da` (RepoIntel).
  Claude checked the state (no tests run) and created this file.
- 2026-12-03 — Audited `dhriti-repo` (`docs/DHRITI_UX_AND_COMPLETENESS_AUDIT.md`, `case_842deb1aa91d`); caught & fixed `app/mcp/server.py` stdout stream leak + `orchestrator.py` `Hypothesis.confidence` crash (`fast_check.ps1`: 59 passed, 1 skipped + 29 passed); ran live 12-step `autopilot_run.py` on `case_842deb1aa91d` showing real consult/self-exam/hypotheses alongside generic `form_goals` & inflated `connected` maturity.
- 2026-12-03 — Claude re-read the whole discussion against this file: added the centralisation
  design (§5.0), built-vs-discussed review of Steps 1–2, end state and limits (§1.9), principles
  11–13, existing machinery, open issues 10–14, Dhriti journeys + traceability map, and details of
  B and C that had been cut to one line.
- 2026-12-03 — Built `ice/benchmark/card_loop.py` + `tests/unit/test_loop_eval.py` against `ice_eval` (baseline `3/7` -> `7/7`): preserved endogenous candidate provenance in `action.py` (`result_payload.provenance`), wired `enable_workspace=True` + Hari-inspired `coherence`/`completion` pressures with satiation in `workspace.py`, wired `plan_discriminating_tests` and `diagnose` (`localize_first_failure`) into `autopilot.py`, and capped raw extraction-volume events in `autopilot.weighted_progress` so epistemic resolutions outscore claim spam (`fast_check.ps1` + `21 passed` unit tests).
- 2026-12-03 — Pulled V2-ready safeguards into today's ICE: added shared `case_engine/outcome_ledger.py` (§5.0), VOI gate `estimate_consult_voi` on `consult_repointel` (`autopilot.py`), grounded non-repeating `build_probe_doubt` (`self_exam.py`), Truth/Coherence optimization hierarchy (`workspace.py`), developer-constraint filtering (`goals.py`), plus housekeeping (`CLAUDE.md`, `repointel-ai-2/CHANGELOG.md`, `REPORT_CARD.md`). `27 passed` unit tests + `fast_check.ps1` (`ALL CHECKS PASSED`); pushed to `ICE-improved` `main`.
- 2026-12-03 — Built & ran `ice/benchmark/card_sweep.py` (`min / default / max_ungated` + `AUTONOMY_LEVEL=0,1,2,3,10` on `ice_eval`, `card_sweep_20261203T142529Z.json`): `AUTONOMY=0` (`0` KS) -> `1` (`7` KS, proposed actions) -> `2` (`8` KS) -> `max_ungated` (`9` KS incl. `falsify_leading_hypothesis`, auto-approved `INSPECT`, `consult_repointel` `0.808`, `clean_control` still `checked_clean`).
- 2026-12-03 — Wired recursive dogfooding (`case_dff5b10f54da` `RepoIntel: ICE-improved`, `scripts/session_briefing.py`, `.claude/settings.local.json` `SessionStart` hook, `start-both.ps1 -Autopilot`, verified 3-step live autopilot); added NLI batch re-ranking + cross-evidence boost in `claim.py` / `contradiction.py` (`7 passed` in `test_contradiction_candidates.py`, `fast_check.ps1` `ALL CHECKS PASSED`), and measured `card_pipeline.py` on `case_01`–`case_03` (`card_pipeline_20261203T152728.json`: `case_03` judge calls `1 -> 10`, but `planted_found_semantic` stayed `0/3` under `cloudflare/llama-3.3-70b` due to extractor paraphrasing & cases 1–2 implicit timing/hypothesis structure).
- 2026-12-03 — Fixed `induction.py` ops-incident `_FAULT_TEMPLATES` firing on `case_type="research"`, hardened `research-library/library/enrich.py` against RepoIntel's SSRF finding, and added polarity/negation preservation to `CLAIM_EXTRACTION_PROMPT` (`20 passed` + `fast_check.ps1` `ALL CHECKS PASSED`); pushed to `ICE-improved` `main`.
- 2026-12-04 — Enabled `ENABLE_GAP_ANALYSIS=1` in `scripts/refresh_repointel.py` and re-indexed `ICE-improved` (`3,831` gaps surfaced via `repointel:list_gaps`, incl. `32` `incomplete_feature` items — real stubs in `ice/providers/base.py:15,24` & `serendipity/store.py:130`, plus false positives on Streamlit `placeholder=`/`todo = []`); relaxed `claim.py::find_contradicting_claims` (`shared_count >= 2 and overlap >= 0.07`, top `16` NLI-reranked) + added regression test in `test_contradiction_candidates.py` (`8 passed`, `fast_check.ps1` `ALL CHECKS PASSED`: `59 passed, 1 skipped` + `29 passed` + MCP OK); pushed to `ICE-improved` `main`. **Pending:** live `card_pipeline.py --cases case_03_auth_failure --arms extracted` & ICE MCP write-back (`case_dff5b10f54da`, `case_21101e16648c`) blocked because `postgresql-x64-18` service is `Stopped` (`Access is denied` without Admin).
- 2026-12-04 (later) — Restored Docker Postgres (`:5432`), added `Ensure-Postgres` + `ICE_AUTOPILOT_CASES` + startup `session_briefing.py` to `scripts/start-both.ps1`, fixed `--interval` bug, and launched RepoIntel (`:8000`) + ICE (`:8001`, `AUTONOMY_LEVEL=3`). Built **Goal Critique & Refinement Gate** (`goals.py::critique_goal`, `_check_goal_deterministic_risks`, `decompose_goal` block, `ice_critique_goal` / `ice_create_goal` hook in `tools_registry.py`; `test_goal_critique.py` `2 passed`), NLI-prioritized pacing in `card_pipeline.py` (cut `case_03` `contradiction_llm_calls` `52 -> 9`, `false_positives_semantic` `1 -> 0`, `primary_rank_semantic=1`, `planted_found=0` in `card_pipeline_20261204T045956.json`), `scripts/doctor.py` (`11/11 [OK]`), abandoned `15` stale smoke/benchmark cases in `ice_cognitive` (only 4 project cases open), and tightened `repointel-ai-2/backend/app/core/analysis/gap_analyzer.py` (`6 passed`, pushed `21fc4eb`). Verified `fast_check.ps1` (`ALL CHECKS PASSED`: `59 passed, 1 skipped` + `29 passed` + MCP OK) and recorded into `case_dff5b10f54da` (`ev_2bd2cef061f0`).
- 2026-12-04 (Claude) — Reviewed Antigravity's 17 ICE commits; fixed MCP startup timeout, case guessing, unregistered events, falsification grounding, uncapped delayed credit, benchmark cap, CSV series, briefing timeout (unit-tested, uncommitted). Re-measured contradictions: planted 3/5, FP 16, 68 calls/case (`card_pipeline_20261204T095138.json`). Handoff list in §3 "HANDOFF for the next agent".
- 2026-12-04 (Copilot) — Read the plan, handoff and master directive; attempted ICE and RepoIntel MCP calls (both timed out, `-32001`). ICE and RepoIntel unit suites were stopped as stalled at 55% and 37%; no code changed. Added a phase-level remaining-work assessment to §3.
- 2026-12-04 (Copilot) — Evaluated the user's spreading-activation references against current ICE/RepoIntel mechanisms; filed a bounded benchmark candidate in §6. No dependencies or source code changed.
- 2026-12-07 (Claude) — Documentation only, no code changed. Consolidated the 155-page 2026-12-06 conversation (`ICE DEC6 ideas.pdf`) into `docs/ECOSYSTEM_VISION.md` (with a page-to-section map so the PDF can be deleted after the user's check); verified its code claims against ICE `eecb1ec` / RepoIntel `21fc4eb` via RepoIntel MCP (§12 there); added 8 rows to §6 and Q7–Q8 to §10.
- 2026-12-07 (Claude) — User set the active focus (§4). Added the logon task `IntelIce-StartBoth`
  and made `start-both.ps1` idempotent + `-Minimized`; ran the task: RepoIntel and ICE healthy,
  autopilot live at autonomy 3. Used ICE first: its briefing carried the earlier handoff correctly;
  its leading hypothesis on `case_dff5b10f54da` is an ops-incident template (note `ev_a1834cefa942`);
  found ICE's event loop blocked under the autopilot (note `ev_15634b4028ae`). No ICE code changed.
- 2026-12-07 (Claude) — Pushed the plans to the public ICE repo (`docs/plan/`, ICE `9544007`;
  gitleaks clean). Fixed the event-loop blocking (ICE `3d3ab73`, measured before/after, unit suite
  392 passed / 3 skipped, new test checked to fail when the fix is undone). Added
  `Start-IntelIce.bat` / `Stop-IntelIce.bat`. A unified "gears" view (autopilot activity on the
  dashboard's ICE page) is not built yet: proposed next.
- 2026-12-07 (Claude) — Wrote `UI_REDESIGN_PLAN.md` (plan only; research, fonts assessed, newcomer
  audience, self-drawing Map, ICE workbench, Activity, demo storyboard, phases P0–P5). Found the
  dashboard's "ICE offline" is really ICE saturated (machine at 100 % CPU, `/health` up to 10 s,
  RepoIntel's 8 s timeout opens the breaker) and that the ICE page never re-polls. Waiting on §13.
- 2026-12-07 (Claude) — Built the workbench UI (RepoIntel CHANGELOG 1.10.0, FIX-UI-*; ICE CHANGES
  "Autopilot visible and pausable"). New endpoints: `/api/v1/map/{repo}`, `/repos/{id}/freshness`,
  allow-listed `/api/v1/ice/x/*` proxy; three-state ICE status; ICE autopilot pause/resume + live state;
  torch thread cap. Priorities fixed (≈14 min → 91 s cold, 0.5 s cached). Verified with Playwright
  screenshots (dark + light), no console errors. Next: Tour page, warm priorities in the background,
  demo mode for the LinkedIn video, the 15 remaining sync RepoIntelClient calls in ICE.
- 2026-12-07 (Claude) — Second UI pass (RepoIntel 1.11.0, ICE "Live run log"): watch ICE work live
  (run_id-followed step log incl. RepoIntel mechanisms), autonomy dial, Discovery per repo, map light
  trails + decluttering, Priorities non-blocking, Next links, tour, "?" help, plain-language rewrite.
  Found: the autopilot uses up the daily LLM budget, so later runs only show model-free mechanisms.
  Then a full wording pass on every page, plus FIX-UI-RISK (smell scores no longer swamp the Risk
  ranking). Commits: RepoIntel 3559447 (local, not pushed), ICE 7a79f05.
- 2026-12-07 (Claude) — RepoIntel 1.12.0 "Learn as you go": level-aware "Explain this" (new / some /
  expert) on findings, ideas, cases, answers and any selected text, with clickable basics and "when it
  is fine"; "Ask about this" carries context into Ask; Dig-deeper citations of read lines fixed
  (was "0 evidence"). Idea: wire ICE's learning plans (`/guide/plan`, foundational→advanced) into a
  "Learn this codebase" path built from the same explain endpoint.

- 2026-12-07 (Claude) — Evaluated and merged the other agent's ICE work (rescue bundle `d0af3ab`, the
  second folder `ICE-collab-proactive-inquiry-complete` is the same tree without history; the GitHub
  branch was an incomplete upload). Four tightenings, tests, live migration 023/024/026/027 after a
  backup; pushed `main`. Evaluation: `docs/OTHER_AGENT_EVAL.md`.
- 2026-12-07 (rescue agent) — Centralisation + Hari-synthesis pass on `collab/proactive-inquiry`:
  `UNADDRESSED-IDEAS-AUDIT.md` (62 open items, sources cited) then §5.0 items 1–5 (migration 028:
  PG outcome ledger with the provenance chain, the one knowledge index with dedupe, the ONE request
  queue; `recall_for_need` memory read path wired into briefing + research), §5 G (six drives incl.
  learning-progress-gated curiosity from the ledger; the ecology transformation laws
  pattern→contradiction→curiosity→interest→investigation→lesson), close-readiness guard, deterministic
  prose synthesis (GAP §D), the cost report with the cost-utility join (§2.5). 11 endpoints, 7 MCP
  tools, 4 CLI groups; 23 unit + 10 integration tests; legacy psyche/volition deliberately not wired
  (GAP §F). Delivered in `C:\claude.env\ICE-CENTRALISATION-PASS\ice-repo` (commits 8890a60, 6912a2f).
- 2026-12-07 (Claude) — Merged that pass into ICE `main` (merge 20c17e0 + review commit). Audit: the
  folder had no uncommitted work; every line it added to 17 existing + 12 new files is kept, except
  the lines deliberately replaced. Fixed two bugs it shipped (drives queried a non-existent
  `evidence.created_at`; jsonb metadata came back as text so the interviewer forgot dismissed angles),
  made downloads/clones/run-code/Lab approvals user-only in the request queue, capped Law 3, added the
  JSONL→Postgres ledger backfill, removed `SELECT *`. Details: ICE `CHANGES.md` "Merge review of the
  centralisation pass".
- 2026-12-08 (Antigravity) — Reciprocal dogfooding pass (`a055101` + `cae7a0a` pushed to `ICE-improved` `main`): wired `consult_repointel_for_need` & verified `commonsense_workflow_probe` to write `knowledge_cards` (`knowledge.py`); wired `recall_for_need` into `self_exam.py` & `discovery.py`; added dead-mechanism cooldown (`>=20` runs, `<=0.05` mean) in `autopilot.py`; added non-destructive `archive_stale_proposals` in `goals.py`; fixed `record_agent_note` to use `_get_or_create_source` + `coalesce=True`; added `HF_HUB_OFFLINE=1` to `.mcp.json` and daily `scripts/backup_dbs.ps1` (wired into `start-both.ps1`); re-indexed `Hari_Core`, `repointel-ai-2` (`16718c0`), and `dhriti-repo` (`8654761`) in `repointel.db`. Verified: `test_ice_automation_upgrades.py` `10 passed`, `fast_check.ps1` `ALL CHECKS PASSED` (`59 passed, 1 skipped` + `30 passed` + MCP OK).
- 2026-12-08 (Antigravity, later) — Synthesised & merged `ICE-FINAL-REPO` PR-0..PR-5 onto `ICE-improved` `main` (`a6e06e2`) ... Verified: full `tests/unit` `544 passed, 9 skipped`, `tests/stress` (`ICE_STRESS=1`) `12 passed`, `test_common_sense_wiring.py` `6 passed`, `benchmark.e1_hidden_things` `6/6` defects detected / `0` FP on `ice_eval`, and `fast_check.ps1` `ALL CHECKS PASSED`.
- 2026-12-08 (Antigravity, live stress & eval pass) — Ran `ice_eval` baselines (`dogfood_pr3` clean; `unknown_cards` caught missing migrations `023`–`028` on `ice_eval`, `7/11 -> 10/11` after applying them + added parity check to `scripts/doctor.py`; `e0_head_to_head` exposed generic ops templates outranking specific LLM hypotheses `0.00` vs `1.00` leading hit). Started live `:8000` & `:8001` and ran 600-req `integration_smoke.py`: caught `23/600` `ReadTimeout`s (`GET /health` p95 `13.9s`), then offloaded `repointel_event_sync`, `self_exam`, and `goals.critique_goal` (also fixing silent `rc.find_findings` `AttributeError`), lowered `REPOINTEL_SEARCH_TIMEOUT` `20s -> 5s`, and re-ran `integration_smoke.py`: `0/600` errors, `GET /health` p95 `508.2ms` (`27x` faster). Live `POST /autopilot/step` succeeded (`execute_readonly_actions`, `reward=0.777`), `verify_event_chains.py` `23/23` valid on `ice_cognitive`, `fast_check.ps1` `ALL CHECKS PASSED`, and `tests/unit` `544 passed, 9 skipped`.
- 2026-12-08 (Antigravity, core reasoning & warm-DB fixes) — Fixed E0 template over-ranking in `induction.py`, added `arm_a_model_alone` fallback in `e0_head_to_head.py`, added 30s TTL cache on `RepoIntelClient._semantic_candidates`, and filtered `global_*`/`endogenous_global` candidates from `local_top` in `decision.py::_decide_explore` (`unknown_cards` `11/11` on warm `ice_eval`; `5897296`).
- 2026-12-08 (Antigravity, multi-provider & full-suite baseline pass) — Wired `envfiles.load_env_files()` sibling `repointel-ai-2/.env` fallback into `case_engine/llm.py` (outside `pytest`) so CLI/benchmarks load all 7 `.env` provider keys automatically; added 30s TTL cache on `RepoIntelClient.check_goal_code_maturity` (live 600-req `integration_smoke.py` hit `0/600` errors, `1,940.1ms` p95 `<= 2000ms`, `POST /repointel/advise` p50 `298.1ms`, `34.3 rps`, `22/23` checks). Re-ran full 5-case `e0_head_to_head`: `arm_c_full_ice` reached **`0.80` leading / `1.00` top-3** (up from `0.00 / 0.60`, vs `arm_a` `1.00 / 1.00`). Re-ran `card_pipeline --arms extracted`: `induction_top1_semantic` **`5/5`**, `induction_top3_semantic` **`5/5`** (up from `3/5`), `false_positives_semantic` **`6`** (down from `16`), `planted_contradiction_found` `3/5`.
- 2026-12-08 (Antigravity, temporal gate & live write fix) — Added inline single ISO-8601 timestamp separation to `check_temporal_compatibility` (`contradiction.py`, regression test in `test_contradiction_candidates.py`), fixed missing `await` in `card_pipeline.py::semantic_judge`, and raised `repointel-ai-2/backend/app/core/bridge/ice_client.py` `POST /cases` and `POST /cases/{cid}/evidence` timeouts to `max(self.timeout, 20.0)` (`b096309` pushed to `ICE-improved` `main`; `repointel-ai-2` kept local). Verified: `card_pipeline --cases case_05_deploy_loop --arms extracted` (`card_pipeline_20261208T094123.json`) dropped `contradictions_detected` to `2` (`false_positives_semantic=1`, `real_unplanted_semantic=1`, `planted_found=True`, `primary_rank_semantic=1`, Cohere judge); `test_ice_bridge_contract.py` `30 passed`; warm live `scripts/integration_smoke.py` `25/26` (all 4 write checks passed including `finding -> ICE evidence (ingested)` and `FindingDetected` persisted; `0/600` errors, `overall p95 = 2310.3ms` vs `2000ms`); `fast_check.ps1` `ALL CHECKS PASSED`; `tests/unit` `546 passed, 9 skipped`.
- 2026-12-08 (Antigravity, synthesized Phases 1–6 merge onto `b096309`) — Audited `C:\claude.env\ICE-Investigation-Continuity-Engine_complete_2026-12-08\ICE-Investigation-Continuity-Engine` (`3a12e2d`, branched off our `5897296`), and synthesized all 39 non-artifact files onto `ICE-improved` (`09cd031` + `c95548e`, local): Phase 1 (`temporal.py`, replay event/status fixes), Phase 2 (`atlas.py`, `project_observer.py`, `briefing_map.py`, endogenous Source 9, `/atlas` + `/observer/run` + `/briefing-map`), Phase 3 (`031_adaptive_state.sql`, `homeostasis.py`, `adaptive_params.py`), Phase 4 (`RepoIntelClient` F2F `get_events_since`/`get_ranked_findings`, HTTP architecture fallback + `nodes` probe), Phase 5 (`param_sweeps.py`, `ablation_matrix.py`, `adversarial_suite.py`), Phase 6 (`032_personal_layer.sql`, `personal.py`), + `scripts/dogfood_live.py`. Preserved our `48a8bff`/`b096309` fixes, added opt-in runtime toggles (`default "0"`), and resolved deep-audit bugs: `atlas.py::goal_without_module` dead code (`_unlinked_active_goals`), `personal.py::active_preferences` `scope='project'` missing global rows, closed-loop `adaptive_params` wiring in `contradiction.py` + `consolidation_laws.py` + `param_sweeps.py` (`ICE_ADAPTIVE_PARAMS_ENABLED`), opt-in `ICE_PERSONAL_LAYER` in `build_case_briefing`, and `temporal.py::_LAZY_MEMO` invalidation on new evidence/pinned claims. Verified `py_compile` across all modified/added `.py` files (`tests/benchmarks` & live DB migrations `031`/`032` deferred; ready for RepoIntel F2F folder next).
- 2026-12-08 (Antigravity, synthesized RepoIntel F2F merge onto `16718c0`) — Audited `C:\claude.env\Repo-Intel_f2f_2026-12-08\Repo-Intel` (`f2f/versioned-feed-and-goal-ranking` @ `9b98617`, branched off `21fc4eb`) and synthesized it onto `repointel-ai-2` `main` (`16718c0` + `ice_client.py` 20s fix -> local `4fa2610`), preserving all `v1.10.0`–`v1.12.1` work. Read all 4 changed/added files in full (`event_ledger.py`, `goal_ranked_findings.py`, `knowledge_service.py`, `app/main.py`) and fixed 4 issues during synthesis: (1) filtered `offline_fallback` goals in `sync_rank_for_case` so offline ICE honestly reports `goals_available: false` and `ranked_by: "severity_only"`; (2) fixed `if best < 0.5:` (was `if matched and best < 0.5:`) so verbatim file-path matches score `0.6` even with 0 token overlap; (3) fixed descending relevance tie-breaker `-r["goal_relevance"]`; (4) wired `1.12.1` dedupe/triage/`FIX-050` tiers into `GET /api/v1/findings/{repo_id}/ranked` + `_attach_db_triage` fallback so `triage_open` actually reflects dismissed findings, cached DDL checks in `event_ledger.py`, and gated pipeline event-ledger writes behind `REPOINTEL_EVENT_LEDGER` (`0` by default). Verified `py_compile` across all 5 `.py` files (`pytest`/live F2F checks next).
- 2026-12-08 (Antigravity, full verification, bugfixes & honest status documentation) — Applied migrations `031`/`032` to `ice_cognitive` & `ice_eval` (`doctor.py` confirmed 34-table parity). Fixed 5 bugs uncovered during verification: `atlas.py` hub labels (`hub.get("name")`/`hub.get("file")` after `dogfood_live` showed `"label": "?"`), missing `import os` (`drives.py`, `endogenous.py`, `collaboration.py`), `memory.py` main-thread `sentence_transformers` pre-import, `test_f2f_contract.py` path/OpenAPI/SQLite cleanup, and `event_ledger.py::close_connections()`. Verified after final edits: ICE `tests/unit` `550 passed, 9 skipped`, `test_atlas_observer.py` `9 passed` (plus Phase 1–6 DB suite `34 passed`, `test_f2f_contract` + `test_contradiction_candidates` `14 passed`), RepoIntel `tests/unit` `232 passed` (`test_f2f_event_ledger_and_ranking.py` + `test_ice_bridge_contract.py` `33 passed`), `fast_check.ps1` `ALL CHECKS PASSED`, `unknown_cards` `11/11`, `adversarial_suite` `10/10`, `ablation_matrix` no destructive interference, `param_sweeps` closed-loop sweeps verified, 5-case practice `e0_head_to_head` `1.00 / 1.00` (`e0_head_to_head_20261208T160830Z`, default `"0"` toggles), and live `:8000`+`:8001` (`ice_eval`, toggles `"1"`) `dogfood_live.py` `19/19` + `integration_smoke.py` `26/26` (`0/600` errors, p95 `1130.4 ms`, `41.7 rps`). Recorded workspace decision note `ev_92421f7d5d40` in `case_dff5b10f54da`, documented Verified vs. Experimental Status (including held-out & live LLM A/B gaps) in both READMEs, and committed cleanly in both repos.
- 2026-12-09 (Claude) — Merged the CI / CI-PG pass (folder `ICE-Investigation-Continuity-Engine_merged_2026-12-09 (2)`,
  branch `ci/merge`, fast-forward over main 9c63b46) into ICE main. New autonomous behaviour is OFF until
  tested (`ICE_EXPERIMENTAL`, `case_engine/experimental.py`: 7 autopilot mechanisms, socratic self-exam
  angle, ranked-findings consult, interest boost). Restored 12 benchmark result files the port had dropped;
  live DB backed up and migrated 033–035; `COLLABORATIVE_INTELLIGENCE_PLAN.md` copied into `docs/`.
  Not tested by me beyond the unit suite (user: test later). Next: the RepoIntel side
  (`Repo-Intel_merged_2026-12-09 (2)`, user will provide), then switch features on one at a time.
- 2026-12-09 (Claude) — Merged the RepoIntel side (`Repo-Intel_merged_2026-12-09 (2)`, fast-forward to
  `d365472`: f2f feed + goal-ranked findings were already in main as the synthesised version; every line
  of the original f2f branch checked, nothing missing). Cross-project contract verified; fixed on ICE:
  ranked call now passes the case id, feed reads moved off the event loop. Feed stays off on both sides
  (`REPOINTEL_EVENT_LEDGER`, `ICE_EXPERIMENTAL`) until tested.

## 9. Discussed but not yet placed elsewhere (do not lose)

- **Estimates to test (guesses, 2–3 months of real use, from the 2026-12-03 discussion):** agent
  session tokens −20–40% on continuing work (briefing + decision log); user steering −50–70% on
  routine steps; wasted LLM calls −20–40% (usefulness reward); false contradictions ~5%; root cause
  rank 1 3–4/5 only on cases with code; insights 5–15/week/project, 20–40% judged useful at first,
  40–60% later; outside repos: 80–90% stop at peek, ~1 in 3–5 cloned yields something adopted;
  1–3 verified self-improvements/month; repeated work ~0. **Weeks 1–3 likely worse** (noise, more
  approvals). Cost: ~100–200 more free-tier LLM calls/day. Replace each guess with a measurement.
- **Research partner to the user:** use the guide (Socratic) mode on the user's own questions when
  they "can't think clearly", not only on code. Non-code research (`MASTER_DIRECTIVE.md`) benefits
  only via ICE research cases and the library; if it matters more, pick a research goal next.
- **Partner to Claude/Antigravity:** session-start briefing (hook), agents write decisions and dead
  ends into ICE (`record_agent_note` exists; nobody calls it yet), automatic checks of agents' claims
  (answer leaks, "tests pass", numbers that don't match saved data).
- **Shortcuts to avoid (self-critique, 2026-12-03):** building faster than checking; several AIs
  committing with no review step; small synthetic tests; **building without using** (the biggest).
- **UX detection groups:** mechanical (overlap, off-screen, cut-off, no-op buttons, missing states,
  state lost on reload, contrast, focus: automatable) · scenarios (first run, service down,
  disconnected extension, wrong token, two instances, restart, sleep/resume: partly) · judgement
  (needs the user; friction log makes it cumulative). Chrome extension popups are limited to
  800×600; check them in Playwright with the extension loaded.
- **Outside repos, extra rules:** heavy clones or judgement calls go to the help-wanted list for an
  agent; ask before deleting clones (16 GB laptop); never feed a whole repo to an LLM.

## 10. Open questions for the user

1. ~~Confirm the active focus~~ Answered 2026-12-07: "make it run, then Phase 0" (§4).
2. Push `dhriti-repo`'s 5 local commits?
3. The judge spot check (§3 issue 6): still wanted, or redo it for the current Cohere judge?
4. The 2 untracked benchmark JSONs in ICE: commit or delete?
5. Fix the 3 Step 1–2 problems in §3 "Built vs discussed" (2, 3, 4) before the Dhriti work?
6. Start §5.0 items 1 and 3 (outcome ledger + memory read path) together with those fixes?
7. `ECOSYSTEM_VISION.md` §4 proposes making "agent-first, continuous self-development" (ICE and
   RepoIntel used while developing themselves, read-only observe-and-report from now on) a §2
   principle rather than a §6 idea. Adopt it, and if so, before or after Phase 0?
8. After checking `ECOSYSTEM_VISION.md` against the PDF (Appendix B there), may
   `C:\dev\HARI ICE VERSIONS\hari ice by z.ai\ICE DEC6 ideas.pdf` be deleted? (Outside the workspace;
   the user deletes it.)
