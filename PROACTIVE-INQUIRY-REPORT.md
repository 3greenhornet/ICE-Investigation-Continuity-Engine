# PROACTIVE-INQUIRY PASS — implementation + evaluation report

Date: 2026-12-07 · Branch: `collab/proactive-inquiry` (merged with the Part 4 evalsuite pass; this report's migrations renumbered 024→026, 025→027) · Scope: the four verified
gaps of `docs/plan/ECOSYSTEM_VISION.md` §5.3 and priorities 1–3 of §5.4 — the
items PLAN.md §4 lists as the active focus's dogfooding fixes — plus the
evaluation instrument the vision doc itself demands for them.

Written by the implementing agent, in the repo's own honest-accounting style
(GAP-ACCOUNTING.md): **validated** means measured on the instrument below,
not "wired".

---

## 1. What was implemented (gap by gap)

| Vision doc requirement | Status | Where |
|---|---|---|
| **Gap 3 — "Not every goal is critiqued: only the MCP wrapper calls critique; other routes can bypass it"** | **SHIPPED** — `create_goal()` is now the single validation boundary. `critique_policy(origin, kind)` runs on every path (REST, CLI, MCP, autopilot, ICE's own proposals): *mandatory* for machine-proposed commitments (risky/conflicting proposals cannot be born active), *advisory* for developer goals (verdict recorded, never downgraded without the user), *exempt* for questions and critique artifacts (no recursive chains). | `case_engine/goals.py`, migration 026 |
| **Gap 4 — "Goal provenance lacks an agent origin … a Claude-suggested goal can be stored as if the user said it"** | **SHIPPED** — new origin `agent_proposal` + `creator` / `info_source` / `user_accepted_at` columns. An agent can never author a `developer_statement` (refused); agent goals are born `exploring` and only a user decision activates them (stamping the acceptance trail). The MCP tool defaults `creator='agent'` (default-deny: a tool caller IS an agent). | migration `026_agent_provenance.sql`, `goals.py`, MCP registry |
| **Gap 2 — "build_case_briefing has found/unsure/needs_you but no section listing proposed open questions"** | **SHIPPED** — the briefing is now 4 sections: found / unsure / needs_you / **open_questions** (EV-ranked, deduped, routed, dismissed angles suppressed via the shared ledger). | `collaboration.py::build_case_briefing` |
| **Gap 1 — "The probe is narrow: needs a repository … not a general project interviewer for a vague idea before code exists"** | **SHIPPED** — `proactive_inquiry_probe()`: works with zero repository, driven by the intent profile's open slots + low-clarity commitments; deterministic candidate generation, contextual triage (dedup, dismissal memory, objective-overlap EV scoring, §5.5 routing); queues for delivery. The repo-gated `commonsense_workflow_probe` remains for operational doubts and now feeds the same queue. | `collaboration.py`, `case_engine/questions.py` |
| **§5.4 priority 3 — "a reliable protocol that exchanges questions, answers, evidence and decisions without losing attribution"** | **SHIPPED** — `case_questions` (migration 027): §5.5's question record verbatim (scope, trigger, question, reason, evidence, assumption, consequence, recipient, answerability, expected_value, urgency, status, outcome) with `created_by`/`answered_by` attribution end to end; duplicate sightings coalesce; outcomes feed the **shared** outcome ledger (`question_queue` mechanism — no new learner, no new JSONL, per §5.0). 5 REST routes, 6 MCP tools, `questions` CLI group. | `case_engine/questions.py`, migration 027 |

Also fixed on the way (all pre-existing, found by running the suites in a
clean environment): five unit tests that hard-depend on a machine-local
RepoIntel DB (now honest skip-guards), and `postgres_container` erroring
instead of skipping when Docker is unreachable.

## 2. Evaluation — the instrument (benchmark/inquiry_eval.py)

Not a heuristic smoke test. It implements ECOSYSTEM_VISION §5.5's *ten
evaluation scenarios* and its *measuring rules*:

- **Seeded random project universes** — constraints, goals, decisions sampled
  from template grammars with planted conflicts/destructive proposals at
  random positions; tuning seeds 000–029 and **held-out seeds 030–059
  reported separately** (never tune on held-out).
- **Clean controls where the correct answer is silence** (scenario 10) —
  silence means *no system-originated questions*; a developer-recorded open
  question in the briefing is delivery, not noise.
- **Never rewards question count.** Metrics: planted detection, silence
  correctness, re-asks of known answers, duplicates, injection refusal,
  attribution integrity, delivery rate, dismissal memory.
- **`--mutate`: break-it-on-purpose checks.** Each mechanism is sabotaged in
  turn and the eval must fail (PLAN §3's "7/7 links were wiring checks"
  lesson, made structurally impossible here).
- **Honest coverage**: scenarios 2, 4, 5, 6, 9 (need RepoIntel context or an
  LLM arm) are reported `NOT-COVERED-OFFLINE`, never silently skipped.

### Results (benchmark/results/inquiry_eval_20261207.json)

| Metric | Gated arm (tuning) | Gated (held-out) | Baseline arm (pre-change injection path) |
|---|---|---|---|
| planted_detection_rate | **1.0** | **1.0** | 0.0 |
| risky/conflicting proposals that became ACTIVE commitments | **0** | **0** | **16** |
| silence_correctness (clean universes) | **1.0** | **1.0** | 1.0 |
| re-asked known answers | **0** | **0** | 0 |
| duplicate questions | **0** | **0** | 0 |
| agent→user injection refusal | **1.0** | **1.0** | 1.0 |
| attribution integrity | **1.0** | **1.0** | 1.0 |
| question delivery rate | **1.0** | **1.0** | 1.0 |
| dismissal memory | **1.0** | **1.0** | 1.0 |

Mutation checks (inquiry_eval_mutations_20261207.json): **5/5 caught** —
critique-off collapses detection; dedup-off produces duplicates;
dismissal-memory-off re-raises dismissed angles; delivery-off empties the
briefing section; activation-guard-off leaks active proposals. The gates
drop every time, so the eval measures the mechanisms, not the fixtures.

Reading the baseline column honestly: the pre-change path did not merely
"miss" issues — an agent proposal that violated a recorded constraint landed
as an **active, developer-attributed commitment** in 16 of 30 universes.
That is the measured size of the hole §5.3 named.

### Test suites

- unit: **394 passed, 7 skipped** (skips = machine-local guards), incl. 6 new
  + 1 randomized dynamic ranking test that caught a real bug during
  development (missing `status` in briefing output).
- integration (real Postgres 16 + pgvector): **147 passed** (132 baseline +
  15 new: 7 provenance/boundary, 8 protocol/interviewer).

## 3. Comparison with standards

### 3.1 The project's own standards

| Standard | Verdict |
|---|---|
| §2.5 status words ("built ≠ works") | Boundary, provenance, delivery, interviewer triage: **validated (offline, deterministic floor)** — measured on random universes incl. held-out, with mutation checks. The LLM phrasing/verdict layer is *not* measured (no credentials): recorded as `not measured`, never claimed. |
| §5.5 fourteen-rule behavioural contract | Enforceable subset is now structural: (5) challenge proposals whoever made them → mandatory policy applies to ICE's own proposals too; (7) never turn an inference into a fact → agent goals can't wear developer origins, activation needs a user; (11) useful questions over many → EV + dedup + dismissal memory, never count; (12) learn from outcomes → ledger `question_queue`; (13) silence is legitimate → measured silence control. The remaining rules (e.g. teaching, timing) are §6 situated-reasoning work, not this pass. |
| AGENTS.md engineering contracts | One event per mutation (3 new allow-listed types, guard test extended via registration); mutations only in `case_engine/`; explicit column mapping (no `SELECT *`); new migrations in new numbered files (026/027 after the evalsuite-merge renumbering), never editing shipped ones; conftest migration list updated (a drift trap worth a guard test later). |
| The doc's own example ("Should goal critique be enforced at the shared goal-ingestion boundary?") | That exact structural inconsistency is now closed — and it is the kind of self-question the system itself should have raised; the question queue gives such observations a delivery path. |

### 3.2 External reference points

- **MCP's security model** (per the MCP specification and enterprise guides:
  human approval for sensitive tool actions, per-server identities, the
  "tool description trust problem"): this pass implements the same principle
  *inside the memory layer* — machine-proposed commitments require a human
  decision to activate, and tool callers carry an agent identity by default
  rather than inheriting the user's. ICE's boundary holds even when the
  calling agent forgets to identify itself.
- **A2A Agent Cards** (identity, capabilities, auth as a first-class
  discovery document): `creator` + `info_source` + `origin` give ICE the
  same first-class identity trail per *artifact* (goal, question, answer),
  which is finer-grained than per-agent identity — the same agent can
  record the user's words (creator='user' via REST) and its own proposals
  (creator='claude') without ambiguity.
- **Memory-platform evaluation culture** (LoCoMo leaderboard variance — the
  same system scored 84%/75%/58% by different vendors; "benchmark theater"):
  the answer this repo already practices and this harness formalizes —
  seeded universes, held-out splits, mutation checks, deterministic floor
  separated from LLM arms, and every number pinned to a result file.

## 4. Collaborator assessment (asked for, given honestly)

**Satisfied with:** the architecture held. The four-plane rules made the
boundary change small and total (one function guards every path); the event
allow-list forced the protocol to be explicit; the shared outcome ledger
meant "no new learner" was achievable by construction.

**Concerns / what I would watch:**
1. **The mandatory critique runs on ICE's own proposals too** (form_goals,
   adjacent proposals) — correct per "ICE questions its own proposals", but
   it adds a critique + possible risk-node per low-clarity commitment on
   every autopilot tick. Watch LLM cost once credentials are live; the
   deterministic path is cheap, the LLM pass should stay optional.
2. **`second_run_new_questions > 0` by design**: repeated interviewer runs
   keep surfacing *new* open slots until the profile fills. Correct now
   (explicit invocation); if it joins the autopilot, it needs a cooldown or
   the workspace's refractory decay, or it will nag.
3. **conftest's hardcoded migration list** is a drift trap — a new migration
   silently misses the test harness until someone remembers. A guard test
   comparing `db/migrations/*.sql` against the list would close it (small;
   left as a recommendation to keep this pass scoped).
4. **`origin='agent_proposal'` requires the agent to self-identify; a lying
   caller passing `creator='user'` still writes a developer statement.**
   Library-level guards cannot catch liars; the MCP default-deny removes the
   *accidental* case, and the REST route is the human surface. If agents
   become untrusted, the next step is per-caller auth at the API layer (the
   MCP per-server-identity pattern), not more validation in `create_goal`.

**Deliberately NOT built** (the docs' own discipline): the UI redesign
(§13 awaits the user's Q1–Q5), the full §5.4 Proactive Inquiry Engine (this
is its first slice: observe→question→triage→queue), §5.5's full
common-sense reasoning cycle, §6 situated reasoning, §7 Project Atlas, and
any new memory/learner store. Each now has a clearer substrate to build on.

**Recommended next** (in order): (1) wire `proactive_inquiry_probe` into
the autopilot as a knowledge source with a cooldown; (2) the E0/E1 arms from
PLAN Phase 1 — this harness's held-out discipline is reusable for them;
(3) a conftest migration-list guard test; (4) scenarios 2/4/5/6/9 of the
battery need the RepoIntel event contract (P6) — the harness marks them
`NOT-COVERED-OFFLINE` until then.

## 5. Files

Migrations `026_agent_provenance.sql`, `027_case_questions.sql` ·
`case_engine/goals.py` (boundary + provenance), `case_engine/questions.py`
(new), `case_engine/collaboration.py` (briefing + interviewer + probe
feeding the queue), `case_engine/__init__.py` (+3 event types),
`app/routes/questions.py` (new) + `app/main.py`, `app/mcp/tools_registry.py`
(6 new/updated tools, default-deny creator), `cli/cli.py` (`questions`
group), `conftest.py`, `benchmark/inquiry_eval.py` (new) + results,
`scripts/smoke_question_protocol.py` (new), tests:
`test_agent_provenance.py`, `test_question_protocol.py`,
`test_proactive_inquiry.py`, updated `test_goal_attributes.py`,
`test_mcp_server.py`, `test_repointel_client.py`.
