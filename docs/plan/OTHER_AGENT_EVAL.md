# Evaluation of the other agent's ICE work (2026-12-07)

> **Status update, the same day: MERGED** (on the user's yes, "merge and push, no need to ask").
> See §8 at the end for what was done. The second folder,
> `C:\claude.env\ICE-collab-proactive-inquiry-complete` (+ zip), was checked as well. It is
> byte-identical to the bundle's final tree (`d0af3ab`) without git history, so it adds nothing beyond
> the bundle.

Written by Claude on 2026-12-07 for the user. **Nothing has been merged.** Every check below ran in a
scratch clone (`%TEMP%\claude\…\scratchpad\eval`). Your `ICE-improved` working tree was not changed.
The only exception is that `git fetch` added the remote-tracking ref `origin/collab/proactive-inquiry`.

## 0. Summary in plain words

Another AI agent spent a day on ICE in its own sandbox and could not push its work to GitHub. It
packaged everything into a "rescue" folder, which you placed in `C:\claude.env`. It also started
uploading a partial copy to GitHub.

The work is **good, and most of it is what our own plan already asked for next**. `docs/PLAN.md` §4
step 2 lists "an agent goal origin + critique at `create_goal()`, and an open-questions section in
the briefing". The other agent built exactly those two things, and more. It follows ICE's rules:
only `case_engine` writes, new event types are on the allow-list, migrations are numbered and
idempotent, and the new routes are thin. It merges into our current `main` with **one small text
conflict** (the changelog). With our latest code included, **441 unit tests pass and 154 of 157
integration tests pass**. The 3 failures all come from the problem described next. They pass on our
`main`.

One change needs a fix before it goes live. Creating any goal now triggers an LLM review on the same
request. That can make "add goal" take 10–40 s. RepoIntel's ICE client gives up after 8 s. The user
would then see "goal creation failed" even though the goal was in fact saved.

**Recommendation:** merge the complete branch from the git bundle, with that one fix on top. Do not
use the GitHub branch: it is an incomplete upload. Leave the extra runtime data files behind.

## 1. What was found and where

| # | Item | Location | Made |
|---|---|---|---|
| A | **Complete branch as a git bundle**: `collab/proactive-inquiry` @ `d0af3ab` (9 commits, merged with our `main` up to `eab9301`) | `C:\claude.env\ICE-RESCUE-FULL\download\ice-collab-final.bundle` | 2026-12-07 |
| B | Older bundle @ `bbf38a4`, from before that main-sync | `…\download\ice-inquiry-pass.bundle` | superseded by A |
| C | The same work as patches and diffs (`inquiry-pass-patches/0001-0007`, `ICE-work-vs-main.patch`, `inquiry-pass-full.diff`) | `…\download\` | copies of A/B |
| D | Checked-out repo of the branch (`ice-repo/`, HEAD = `d0af3ab`) | `C:\claude.env\ICE-RESCUE-FULL\ice-repo` | identical to A, except for D2 |
| D2 | Untracked runtime data in that repo: `ice/data/code_understanding_store.json` (3.4 MB), `ice/data/outcome_ledger.jsonl`, `ice/evalsuite/results/20261207T082245Z/` | inside D | sandbox state |
| E | Reports: `README-YOUR-WORK-IS-SAFE.md`, `HANDOFF-HOW-TO-PUSH.md`, `PROACTIVE-INQUIRY-REPORT.md`, `CONSOLIDATION.md`, `evalsuite-report-merged.md`, `inquiry_eval_*.json` | `…\download\` | also inside A |
| F | **GitHub branch** `origin/collab/proactive-inquiry` @ `b60ec91`: 5 "chunk" commits on top of `6a75149` (the upload was cut off after chunk 4 of 5) | GitHub | partial copy of A |
| G | The source of D, as a zip | `C:\claude.env\ICE-RESCUE-FULL.zip` (14 MB) | same as D |

There is **no pull request** on GitHub (checked with the public API; `gh` is not installed). Nothing
relevant is in `Downloads`: its newest items (a PDF and an `.ics` file) have nothing to do with ICE.

How these were checked: D matches bundle A exactly, ignoring line endings, apart from D2. The files
that F does contain are byte-identical to A. F is simply missing the *modified* versions of 28
existing files (`goals.py`, `induction.py`, `next_best_action.py`, `conftest.py`, …).

## 2. What the work contains (bundle A, against our `main` `b0f79d8`)

69 files, +9,824 / −237. There are two work streams, which the other agent itself merged together.

**Stream 1: "proactive inquiry"** (the ECOSYSTEM_VISION §5.3 gaps 2–4)
1. **Agent provenance on goals.** Migration `026_agent_provenance.sql` and `goals.py`:
   - Adds the origin `agent_proposal` and the columns `creator`, `info_source` and `user_accepted_at`.
   - An agent can never write a goal as if the user had said it.
   - Machine-proposed goals start as `exploring`. Only a user decision can activate them, and that
     decision stamps `user_accepted_at`.
2. **One critique policy at `create_goal()`.** Machine proposals get a mandatory critique, which
   can keep them at `exploring`. Developer goals get an advisory one, which is recorded but never
   downgrades the goal. Questions and risk/alternative goals are exempt.
3. **Question queue** (`case_engine/questions.py`, migration `027_case_questions.sql`,
   `app/routes/questions.py`):
   - Questions are stored per case, each with a reason, evidence, the assumption it tests, its
     consequence, its recipient, its expected value and its urgency.
   - Answering and resolving a question keeps who did it.
   - Three new events: `question_raised`, `question_answered` and `question_resolved`.
   - The briefing (`build_case_briefing`) now has an "open questions" section, ranked by expected
     value. Angles that were dismissed as unhelpful are suppressed through the outcome ledger.
4. **A pre-repo interviewer**, `proactive_inquiry_probe` in `collaboration.py`. It asks about a
   project's intent before any code exists, and only asks what nothing else already answers.
5. A benchmark, `benchmark/inquiry_eval.py`, with results and "break it on purpose" mutation checks.
6. Honest test skips for machine-local dependencies. For example, the Docker test container is
   skipped, not errored, when Docker is unreachable.

**Stream 2: "Part 4 polish + evalsuite"** (the deferred items that CHANGES.md already listed)
1. Migration `024_external_llm_source.sql` adds `EXTERNAL_LLM` as its own source type.
2. Proposed-edge accept/reject move out of the route into `case_engine.nli.resolve_proposed_edge`.
   They now emit real events (`proposed_edge_accepted` / `_rejected`, added to `EVENT_TYPES`). This
   fixes a documented breach of the "only `case_engine` writes" rule.
3. `case_engine/calibration.py`: the external-LLM evidence weight is learned from resolved outcomes,
   with Bayesian shrinkage toward the old 0.4. It stays exactly 0.4 until 20 resolved outcomes
   exist, so nothing changes silently today.
4. Semantic (embedding) matching in three places, each with the old word-overlap method as
   fallback:
   - induction grounding;
   - goal reconciliation;
   - thread↔action matching.
5. The contradiction temporal gate abstains on unresolved relative times ("after the rollback").
6. The judge gets a three-class verdict ("real but not planted").
7. `ice/evalsuite/`, a separate evaluation package:
   - property invariants P1–P8 and metamorphic relations M1–M5;
   - generated scenarios with planted ground truth;
   - statistics against baselines (Wilson, McNemar, permutation tests);
   - a spot-check protocol.
8. Docs: `ice/docs/CONSOLIDATION.md` (implementation audit, architecture sections, dependency
   matrix, roadmap), `PROACTIVE-INQUIRY-REPORT.md`, a `GAP-ACCOUNTING.md` update, README changes and
   a root `worklog.md`.

## 3. How it relates to what we have

| Area | Relation to our ICE / RepoIntel |
|---|---|
| Agent provenance + critique at creation | **New, and it is our planned next step** (PLAN §4 step 2, second half). Nobody on our side has started it. No duplicate. |
| Open questions in the briefing + question queue | **New, and planned** (same PLAN item). Note: PLAN §5.0 item 4 wants **one** request queue for everything that needs a yes. This is a second, question-only queue, next to the library queue and the Lab. That is fine for now. When §5.0 item 4 is built, it should absorb this queue or link to it, not sit beside it. |
| Proposed-edge events, EXTERNAL_LLM, calibration, semantic matching | **New.** All were listed as "deferred" in our own `ice/CHANGES.md` and README. No duplicate. |
| evalsuite, inquiry_eval | **New**, alongside our `benchmark/` (REPORT_CARD, card_*). It does not replace them. |
| Our `7a79f05` (run trace, `/autopilot/run`, `/autonomy`, mechanism cards) and `b0f79d8`/`6a75149` (docs) | **Not touched by the branch.** It was based on `eab9301`, before those commits. The trial merge combined them cleanly. |
| RepoIntel | No route that RepoIntel's `IceClient` calls was changed (only routes were added). No SQLite access changed. **One indirect effect:** see risk R1 (goal creation latency over HTTP). |
| Workspace rules | No paths outside the workspace and no new services. The new env vars are documented in `ice/.env.example` (`ICE_SEMANTIC_THREAD_MATCH`, `ICE_LLM_WEIGHT_*`). |

Contract checklist (`ICE-improved/ice/AGENTS.md` and workspace `CLAUDE.md`):
- **Only `case_engine` writes: kept, and improved.** `questions.py` writes through `case_engine`, the
  routes are thin, and the proposed-edge writes moved *into* `case_engine`.
- **New event types are on the allow-list: yes.** Five additions to `EVENT_TYPES`, with comments and
  CHANGES entries.
- **Numbered, idempotent migrations: yes.** `024`, `026` and `027` use `IF NOT EXISTS` / guarded
  `DO` blocks and are listed in `conftest.py`. Number `025` is skipped (a renumbering leftover).
  `scripts/apply_ice_migrations.py` applies files in sorted order and does not mind the gap.
- **Fallbacks never invent state: kept.** Calibration stays at the placeholder without data. The
  semantic layers fall back to the old keyword method and label which method decided. The critique
  error path records `verdict: None` and an error, not a made-up verdict.
- **No `SELECT *` in `_row_to_*`: kept.** `_row_to_question` maps columns explicitly. Some reads use
  `SELECT *`, as existing ICE code already does.
- Only broad `except Exception` handlers are used, no bare `except:`. Most of them are in
  best-effort briefing code.

## 4. Test evidence (run in the scratch clone, never in the project)

| Check | Result |
|---|---|
| Trial merge `main` (`b0f79d8`) + bundle (`d0af3ab`) | 1 conflict: `ice/CHANGES.md` (both sides added an entry at the top; keep both). Everything else merged automatically. 68 files changed. |
| Unit tests on the merged tree (`.venv`, `tests/unit`) | **441 passed, 3 skipped**, 7 min 55 s |
| Integration tests on the merged tree (`ice_test` database on `ice-pgvector`) | **154 passed, 3 failed** (14 min 46 s). Failed: `test_goal_attributes.py::test_revise_supersedes_and_keeps_unchanged_fields`, `test_goals.py::test_decompose_proposes_never_decides` (6 refine edges instead of 5) and `test_reasoning_loop.py::test_llm_usage_report_offline` (3 LLM calls instead of 0). |
| The same 3 tests on our unmerged `main` | **3 passed.** So the merge causes the failures. |
| Cause of the 3 failures | **Risk R1, observed.** This shell has LLM API keys in its environment, so the new creation-time critique in `create_goal()` really called Gemini during the tests. It added `risk`/`alternative` goal nodes (extra edges, a different supersede chain) and counted LLM calls. The other agent's sandbox had no keys, so it fell back to the deterministic critique and never saw this. The fix in §6 step 3 must also keep the tests hermetic (no LLM calls by default in `tests/`). |
| The other agent's own claims | 431–434 unit + 157 integration passing in its sandbox; evalsuite G1–G4 PASS; inquiry_eval gates pass, 5/5 mutations caught. Its result files are in the bundle. **Not re-run here.** evalsuite and inquiry_eval write cases to a database; they can be re-run against `ice_test` after the merge (see §6). |
| RepoIntel OpenAPI contract test | Not run, because it loads the ICE in the sibling checkout, which is our unmerged `main`. Run it right after the merge (§6 step 5). |

## 5. Verdict per item

| Item | Verdict | Reason |
|---|---|---|
| **A: the full branch (bundle `d0af3ab`)** | **Merge after one fix** | Good quality and within the rules. It implements our own next planned step. Tests pass on the merged tree. The fix is R1 below. |
| A, sub-part: `ice/evalsuite/results/*`, `benchmark/results/inquiry_eval_*`, `offline_2026120*` | Merge as is | Small JSON/MD result files. They are the evidence behind its claims, and we keep result files in the same way. |
| A, sub-part: root `worklog.md`, `PROACTIVE-INQUIRY-REPORT.md`, `GAP-ACCOUNTING.md`, README badge/route counts | Merge as is (reference docs) | Accurate as far as checked. The README counts (150 routes, 103 MCP tools) should be re-checked after the merge, because our `7a79f05` added routes too. |
| A, sub-part: `ice/docs/CONSOLIDATION.md` | Keep as reference (merge the file, don't adopt its roadmap) | A useful audit. However, its §4 roadmap and §5 "12 dimensions" (8 of which it reconstructed itself) are not your plan. `docs/PLAN.md` stays the plan. Ideas worth keeping can go to PLAN §6 with source and date. |
| B: older bundle | Skip | Superseded by A. |
| C: patches and diffs | Skip (reference only) | Same content as A. The bundle keeps the real history, so it is the better source. |
| D2: `ice/data/*.json(l)` and the extra evalsuite result folder | **Skip** | Runtime state from the other agent's sandbox. Copying it would overwrite or mix with our own `ice/data/` (guide store, outcome ledger). |
| F: GitHub branch `collab/proactive-inquiry` | **Skip (do not merge)** | Incomplete: 28 modified files are missing. Alone, it would be broken: for example, the tests would not create the new tables and `goals.py` would not know `creator`. After A is merged and pushed, the remote branch can be deleted (only with your yes). |
| G: `ICE-RESCUE-FULL.zip` + folder in `C:\claude.env` | Keep until the merge is done, then you decide | Not part of any project. It is clutter in the workspace root once merged. I will not delete it without asking. |

## 6. Merge plan (only after your yes)

All in `ICE-improved`, on a new branch, so `main` stays untouched until everything is green.

1. **Bring in the history:**
   `git fetch C:\claude.env\ICE-RESCUE-FULL\download\ice-collab-final.bundle collab/proactive-inquiry:refs/heads/collab/proactive-inquiry`
   Then check that the tip is `d0af3ab2f5216e253507fa454b9dd0666b9c57d3`.
2. **Merge branch:** `git switch -c merge/proactive-inquiry main`, then
   `git merge --no-ff collab/proactive-inquiry`.
   - Expected conflict: `ice/CHANGES.md` only. Keep both new entries, newest first: ours
     (`7a79f05`, live run trace…) above theirs.
3. **Fix R1** (a small commit; new test in `tests/unit` or `tests/integration/test_goals.py`):
   - Do not run the *advisory* critique of a developer goal inside the HTTP request.
   - Option a (preferred): queue it as a background task after the response.
   - Option b: add `ICE_GOAL_CRITIQUE_ON_CREATE=mandatory|all|off` with default `mandatory`, so
     developer goals are critiqued on demand (`POST /goals/{id}/critique`, which already exists).
   - Keep the mandatory critique for agent/ICE proposals, because it is the safety boundary. Those
     paths are mostly in-process (autopilot, MCP), not RepoIntel's 8 s client.
   - Make the tests hermetic: in `ice/tests/conftest.py`, use
     `setdefault("ICE_GOAL_CRITIQUE_ON_CREATE", "off")`, or force the deterministic critique.
   - Done when the 3 integration tests listed in §4 pass again *with LLM keys present*.
   - Add one test that opts in to the critique, using a stubbed LLM.
4. **Tests:**
   - Unit: `.venv\Scripts\python.exe -m pytest tests/unit -q` (expect 441+ passed).
   - Integration: `DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:5432/ice_test … pytest tests/integration -q`.
   - Optional: `python -m evalsuite.run` and `python benchmark/inquiry_eval.py --arm both`, **only
     with `DATABASE_URL` pointing at `ice_test`**.
5. **Cross-project contract:** RepoIntel's
   `tests/unit/test_ice_bridge_contract.py::test_every_client_call_exists_in_ice_openapi`, after
   the merge branch is checked out.
6. **Live database:**
   - First back up `ice_cognitive`:
     `docker exec ice-pgvector pg_dump -U postgres ice_cognitive > .cache\backups\ice_cognitive_<date>.sql`.
     This file is inside the workspace.
   - Then `python scripts/apply_ice_migrations.py` with the live `DATABASE_URL`. It adds columns, a
     table and a constraint; nothing is dropped except the two CHECK constraints it re-creates wider.
7. **Live check:**
   - Restart ICE, then run `scripts/integration_smoke.py`.
   - Add a goal from the RepoIntel dashboard. It must return in < 8 s and show as created.
   - Open a case briefing and see the open-questions section.
   - **Do not run `ice/scripts/smoke_question_protocol.py` against `ice_cognitive`.** It creates a
     demo case in whatever database `DATABASE_URL` names; use `ice_test`.
8. **Finish:**
   - Fast-forward `main` to the merge branch.
   - Update `ice/CHANGES.md`, `docs/PLAN.md` §3/§8 (mark PLAN §4 step 2's two dogfooding fixes as
     done by this merge) and the `docs/plan` mirror.
   - Push only with your yes. Then optionally delete the stale remote branch
     `collab/proactive-inquiry` (your yes again).

## 7. Risks

- **R1: goal creation becomes slow (must fix before going live).**
  - `create_goal(critique="auto")` now calls `critique_goal()` for every developer goal. That asks
    an LLM, which takes 10–40 s here when the chain falls through to the local model.
  - The HTTP route does not pass `critique`, so every API goal pays this cost.
  - RepoIntel's `IceClient.create_goal` uses `ICE_TIMEOUT` = 8 s, and goal writes are not queued.
    The dashboard would report a failure while ICE saved the goal. Retrying could create
    duplicates.
  - The advisory critique can also add extra `risk` / `alternative` goal nodes to a case.
  - **Already seen:** with keys present, it broke 3 integration tests (§4). Each new goal costs LLM
    calls from the free-tier budget.
- **R2: behaviour change for machine-proposed goals.**
  - ICE/agent-proposed commitments now start `exploring`, and only `decided_by='user'` can activate
    them.
  - That is intended: it is the "an agent can't inject a goal" safety rule. But any autopilot step
    that expected its own proposals to become active by itself will now wait for you.
  - RepoIntel's dashboard already sends `decided_by: "user"`, so accepting from the UI works.
- **R3: CPU cost of the semantic layers.** `ICE_SEMANTIC_THREAD_MATCH` defaults to on in code, and
  induction and reconciliation now embed with local bge. The other agent measured about 1 s extra
  per induction call. On this CPU, check the event-loop latency fixed in `3d3ab73` again after the
  merge.
- **R4: two queues.** The question queue is a new store next to the library queue and the Lab
  (PLAN §5.0 "one request queue"). This is not a blocker, but record it in PLAN so §5.0 item 4
  merges them later.
- **R5: migration number gap.** `025` does not exist. That is harmless to the runner but confusing.
  Keep the numbers as they are (the other agent's docs and GitHub branch use them). The next new
  migration should be `028`.
- **R6: unverified claims.** The evalsuite and inquiry_eval numbers come from the other agent's
  sandbox and are not reproduced here yet. Its own CONSOLIDATION notes that 8 of its "12
  dimensions" are reconstructed, not taken from your source PDF. Treat those as suggestions.
- **R7: trust in downloaded material.**
  - No script from the rescue folder was run. Git objects were read only through `git fetch` /
    `git diff`. Tests ran from a scratch clone, never from the downloaded checkout.
  - Its `HANDOFF` suggests `git push … --force-with-lease`. **Don't do that as written:** it would
    overwrite the remote branch. Merging locally, as in §6, makes it unnecessary.

## 8. What was done (2026-12-07, after the user's yes)

ICE `main` is now **`3126c99`, pushed to GitHub** (`b0f79d8..3126c99`). It has two commits:

1. **`4f81c4c`: the merge** of the bundle branch `collab/proactive-inquiry` (`d0af3ab`), with the
   real history kept. The only conflict was `ice/CHANGES.md`; both entries were kept.
2. **`3126c99`: four tightenings**, written up in `ice/CHANGES.md` (top entry):
   - **R1 fixed.** The critique at goal creation calls an LLM only for machine proposals
     (`ICE_GOAL_CRITIQUE_LLM_ON_CREATE=proposals|all|off`). Developer goals get the fast
     deterministic check, and every critique records which method decided. Tests are pinned to
     `off`.
   - **Contract fix.** The calibrated external-LLM weight is capped at 0.4 by default
     (`ICE_LLM_WEIGHT_MAX`): it may only lower the weight. The uncapped value is still reported.
   - **Contract fix and robustness.**
     - Accept/reject of NLI-proposed edges moved out of `nli.py` into
       `case_engine/proposed_edges.py`.
     - A conditional claim (`UPDATE … WHERE status='pending'`) means two clicks cannot add two
       edges.
     - A failed graph write puts the proposal back to pending.
   - The hardcoded migration lists in `scripts/api_smoke.py`, `scripts/run_verify.py` and
     `ice/scripts/run_benchmark_offline.py` now include the new migrations.

| Check | Result |
|---|---|
| Unit tests (`tests/unit`) | 452 passed, 3 skipped |
| Integration tests (`ice_test`) | 157 passed, 1 failed in the full run. The failure was my own new test, which reused a model name. After the fix, all 31 tests in the five affected files passed. |
| The 3 tests that failed on the plain merge | pass |
| RepoIntel's ICE contract test (`test_ice_bridge_contract.py`) | 30 passed |
| Live database `ice_cognitive` | backed up to `.cache/backups/ice_cognitive_20261207_pre_proactive_inquiry.sql` (13 MB), then migrated (023, 024, 026, 027 applied; 108 goals intact, all `creator='user'`) |

What was merged unchanged: the question queue and its routes, the briefing's open-questions section,
the pre-repo interviewer, agent provenance and the critique policy, the EXTERNAL_LLM source type,
semantic grounding / reconciliation / thread matching, temporal abstention, the judge's three-class
verdict, `evalsuite/`, `inquiry_eval`, `CONSOLIDATION.md` and the reports.

Ideas from it that are not built yet are recorded in PLAN §6, with source and date:
- one needs-you queue;
- a re-cut of CONSOLIDATION's roadmap, keeping the real items: bitemporal evidence, a cost report,
  hash-chained events, and a prompt-injection model for ingested pages.

What was left behind:
- the sandbox runtime files (`ice-repo/ice/data/*`);
- the older bundle and the patch files;
- the partial GitHub branch `collab/proactive-inquiry`. It is now fully contained in `main`, and
  deleting it on GitHub is your choice.

The rescue folders and zips in `C:\claude.env` were left untouched.

Still to do:
- The running ICE server still runs the old code until it restarts (the logon task, or
  `Stop-IntelIce.bat` / `Start-IntelIce.bat`).
- After that restart, add a goal from the dashboard (it should return quickly) and look at a case
  briefing's "open questions".
- `evalsuite` / `inquiry_eval` have not been re-run here. If they are, use only `ice_test`.

## 9. The second delivery: `C:\claude.env\ICE-CENTRALISATION-PASS\ice-repo` (2026-12-07, later)

**What it is.** A different folder from the two in §1. It is a full git clone of the ICE repo on
branch `collab/proactive-inquiry`, built on the rescue bundle (`d0af3ab`) plus our `main`, with two
new commits: `8890a60` (code) and `6912a2f` (docs). It is already inside `C:\claude.env`, so it did
not need moving. Its working tree was clean (no uncommitted edits, no stash); both of its branch tips
are contained in our `main`.

**What it built** (PLAN §5.0 and §5 G; about 3,500 lines in 29 files: 12 new, 17 existing edited):
- Migration 028: one Postgres **outcome ledger** with the provenance chain, one **knowledge index**
  (cards point at their home, deduped), one **request queue** for everything that needs a yes.
- Six Hari **drives** as pressures (curiosity gated by learning progress), the **ecology laws**
  (pattern → contested → curiosity question → interest → investigation goal → lesson), a case
  close-readiness guard, prose synthesis for research, a token-only cost report.
- 11 routes, 7 MCP tools, 4 CLI groups, 6 new event types, tests; `UNADDRESSED-IDEAS-AUDIT.md`
  (62 open ideas with sources).

**How the merge was checked.** Every line the pass added (3,051) was compared with our tree. All are
kept except 26 lines replaced on purpose (below) and one real loss, its PLAN session-log entry,
which was restored into `docs/PLAN.md`.

**What was wrong and fixed** (ICE `a74eca8`, CHANGES "Merge review of the centralisation pass"):
- Drives queried a column that does not exist (`evidence.created_at`): every drives call failed.
- Ledger reads returned jsonb metadata as text; the error was swallowed, so the interviewer
  re-raised angles the user had dismissed and self-exam forgot its doubts (9 readers, one fix).
- A test called a real (local) LLM while claiming it did not.
- Tightened: only the user can approve downloads, clones, running code, Lab changes and needs-you
  items; Law 3 capped per run; JSONL→Postgres backfill; no `SELECT *`.

**Live database.** Backup `.cache/backups/ice_cognitive_20261207_pre_centralisation_028.sql`, then
028 applied (108 goals intact) and 976 ledger rows backfilled (re-run inserts 0).

**Found on the way (older bug):** test runs wrote into the real `data/outcome_ledger.jsonl`, so
222 backfilled rows belong to test cases (`case_id` NULL, original id in `metadata.orphan_case_id`).
Tests now use a temporary ledger. Removing those 222 rows is left to the user's yes.

## 10. Deletion audit across every merged batch (2026-12-09)

Earlier checks proved everything the other agents ADDED is in our code. This one checks the
reverse: lines their commits REMOVED that exist nowhere in the code afterwards (moved lines do
not count). Batches: proactive-inquiry merge (4f81c4c, 146 lines truly gone), centralisation
merge (20c17e0, 19), other agents' Dec 8 commits on main (6dc9903..9c63b46, 45), CI pass
(9c63b46..27eaed6, 41), RepoIntel f2f (16718c0..d365472, 2). Every code removal was read.

**Result: no degraded replacements found.** Each removal was one of: a better version of the
same logic (moved off the event loop, semantic instead of word overlap, hash-chained events,
calibrated instead of placeholder weight, two judge calls merged into one with the same rubric);
a call that never worked replaced by one that does (goal critique called a non-existent
`find_findings`; commonsense verify passed `top_k=`); "honest shortcut" notes removed because the
shortcut was closed; a generated `egg-info` file. `.gitignore` now tracks only
`ice/data/models.json` (a public model list; no private data). Judgement calls to measure, not
regressions: induction ranks LLM hypotheses above templates regardless of score (5897296);
RepoIntel's event feed is opt-in; ICE writes from RepoIntel wait up to 20 s.

Limits: this is a text-level audit plus reading; it shows nothing was dropped or swapped for a
weaker version, not that the new versions behave better. That is what the step-by-step checks in
PLAN §4 ("Agreed 2026-12-09") are for. Unit suite 594 passed; integration not rerun since the CI merge.
