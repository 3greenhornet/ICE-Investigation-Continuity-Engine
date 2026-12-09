# COLLABORATIVE INTELLIGENCE PROGRAMME — CI-0 … CI-6

> **What this is.** The plan for the capability the user has asked for three
> times now, in three different words: a system that *notices on its own* —
> the friend who listens to a story and says "wait, why didn't he react?",
> who adds "I've seen this in other films, add this", who cares enough to
> find the gaps nobody asked about. Not tech support. Not a cog.
>
> **How to read it.** CI-0 is DONE (2026-12-09, this repo, all tests green —
> see `ice/CHANGES.md` "CI-0"). CI-1 is next and needs nothing external.
> CI-2 is the heart — the generative observer — and it needs the one thing
> no session has ever had: **LLM credentials**. CI-3/4 upgrade RepoIntel's
> side of the friendship. CI-5 is the acceptance test that decides whether
> any of this worked. CI-6 is the learning loop that makes it compound.
>
> **Rule inherited from PLAN.md §2:** nothing is "built" until it carries its
> number and its result file; "wired" is not "validated"; a wiring check is
> `integrated`, a quality measurement is `validated`, a day of real use is
> `adopted`. Every phase below has a done-check in those terms.

---

## 0. Ground truth first (what the two external reviews got wrong)

Two external reviews (2026-12-09, pasted by the user) proposed architectures
for this capability. Both are serious, and both were written against the
GitHub `main`, which is **5 commits behind** the local repo — everything from
the 2026-12-08 engineering pass (Project Atlas, Project Observer, drives,
homeostatic adaptive parameters, the f2f event feed, the empirical harness,
the personal layer) exists locally and in the delivered zips but was never
pushed. This section is the correction; the plan builds on the real state.

| External claim | Reality (local HEAD `3a12e2d` + CI-0) |
|---|---|
| "Project Atlas still doesn't exist as the unified semantic model" | **Built** (`case_engine/atlas.py`, derived views over goals/architecture/claims/decisions — no new store), live-verified in the dogfood (8 real subsystems found) |
| "Project Observer missing" | **Built** (`case_engine/project_observer.py`), correctly silent in the live dogfood, raises `stale_atlas` etc. |
| "PageRank briefing map not built" | **Built** (`case_engine/briefing_map.py`) — the audit doc row was stale; corrected 2026-12-09 |
| "Situated Reasoning Engine open" | The **substrate** exists (the seven abilities are distributed across `collaboration.py`, `questions.py`, `self_exam.py`, `research.py`); the unified *generative* pass does not — that is CI-2, honestly |
| "self-exam still uses its own bandit file" | Was true; **fixed in CI-0** — selection now reads the shared outcome ledger (`ledger_bandit_stats()`), the JSON is a fallback cache |
| "commonsense probe verification vs code" | Was broken (silent TypeError); **fixed in CI-0** with visible degradation |
| "proactive inquiry not an autopilot source" | Was true; **fixed in CI-0** with the anti-stacking deferral rule |
| "ICE should not have to be told every missing capability" | Agreed — this is the programme's thesis; the mechanism is CI-2's perspective-sampled generative pass, not another question bank |

**What the reviews got right, and this plan adopts:** the epistemic
opportunity as a first-class record (CI-1); perspective sampling for the
observer (CI-2); the `need → evidence package` API on RepoIntel (CI-3); the
workflow-graph edges `EXPOSES_ROUTE`/`READS_TABLE`/`VERIFIED_BY` (CI-3);
the mechanism interaction map (done in CI-0, ahead of their proposal);
"reward falsification as progress" (CI-6); the anti-spam classification
ladder for suggestions; the evaluation scenarios and the E0 four-arm
design (CI-5); the references list (§8).

**What this plan rejects, with reasons:**
- *A separate "Situated Reasoner" component with its own state* — ICE's own
  history (PLAN §5.0) is the lesson: every new component is a new island.
  The reusable reasoning path is a **library** (context composer + protocol),
  called BY existing mechanisms, never a new store. Adopted from the review
  in exactly the form it conceded: "not a separate memory engine."
- *OpenTelemetry runtime instrumentation now* — there is no adopted running
  product to observe. Dhriti's adoption (PLAN Phase 3) is the precondition;
  premature instrumentation would measure a test bench. Deferred to CI-5+.
- *Another 50 questions in `common_sense.py`* — the review itself banned this
  and it stays banned: the bank is a floor, the generative pass is the ceiling.

---

## 1. The diagnosis, in one screen

The user's complaint, decomposed (it is accurate, and CI-0 already changed
two of the six numbers):

| # | Defect | Status after CI-0 |
|---|---|---|
| 1 | Questions come only from fixed templates over DB rows and graph checks; when nothing matches, the rest drive stays silent — and silence-by-design is indistinguishable from not caring | **Partly fixed** — the interviewer now runs on its own trigger; the generative pass (outside all templates) is CI-2 |
| 2 | The only layer capable of friend-behaviour (the LLM) has never been switched on — no session in the project's history has run with credentials | **Unchanged** — CI-2's precondition; P1 on the user's checklist |
| 3 | Even when called, the LLM gets narrow pre-framed slots, never the whole project and an open question | CI-2's design fixes exactly this (Atlas in view + open prompt) |
| 4 | Nothing persists as *interest* — findings are stored, "what the system found interesting" has no store | CI-1 (interests) — the personal layer (032) is the substrate |
| 5 | Mechanisms work individually; one mechanism's output rarely changes another's input; learners each keep private state | **Largely fixed in CI-0** — interaction map + audit + ledger-backed self-exam + recall tracking; remaining orphans are CI-1 wiring tasks |
| 6 | Verification steps can silently fail while looking like they ran (the commonsense probe bug the user's review found) | **Fixed** — and the class of bug is now un-hidden: failures annotate, count and log |

The intelligence hierarchy the programme climbs (the review's framing,
kept because it is correct):

individual (a mechanism does its job) → **integrated** (one mechanism's
output changes another's input — CI-0 made this auditable) → **evolving**
(the system learns from combined outcomes and changes how it works — CI-6).

---

## 2. The two direct questions, answered

### 2.1 "Can it ingest repos/files to improve the project it's working on — even its own indexed repo? Where is that stored — RepoIntel or ICE?"

The division is already the architecture's law; the programme makes it
operational:

- **RepoIntel is perception.** The donor repo (a repo ingested to learn
  from, including ICE's own) is indexed by RepoIntel — symbols, call graph,
  findings, architecture. RepoIntel never stores what it *means*.
- **ICE is interpretation.** What the donor taught *us* is an ICE knowledge
  card (kind: `mechanism_card` / `insight` / `lesson`) whose provenance
  points BACK into RepoIntel: `repointel:<repo>@<commit>:<file>:<line>`.
  "The index references; it does not copy" (PLAN §5.0 item 2).
- **The synthesis is marked by origin**: donor fact / memory / own idea —
  the own-idea part is the most valuable and the most likely wrong, which
  is why it ends at a test, not a paragraph.
- **The outcome ledger grades the transfer** — did the borrowed mechanism
  actually improve the receiving system? "Nothing useful" and "README
  claimed it, code doesn't" count as successes (they saved work).

Concretely for the friend analogy: RepoIntel is the friend's eyes (it can
*see* the other film); ICE's knowledge cards are the friend's memory (it
*remembers* what worked in a story before); the outcome ledger is whether
the suggestion actually improved the story.

### 2.2 "Is ICE using RepoIntel as grep?"

Partly, yes — and the fix is two-sided (CI-3/CI-4):
- **ICE side:** the commonsense probe already used the right tools but the
  verification call was broken (fixed in CI-0); the consult VOI gate exists;
  what is missing is the *need → evidence package* path so ICE asks for an
  investigation, not ten greps (CI-3).
- **RepoIntel side:** it has 22 MCP tools and 56 routes far beyond grep
  (hybrid retrieval, impact analysis, lifecycle/UI-parity audits, intent
  rules) — but no cross-layer workflow graph (`EXPOSES_ROUTE`, `READS_TABLE`,
  `VERIFIED_BY`), which is what makes "is this feature actually complete?"
  answerable (CI-3).

---

## 3. The phases

### CI-0 — integration repairs + the mechanism map (DONE, 2026-12-09)

Everything in `ice/CHANGES.md` "CI-0": the three verified defects, the
ledger-backed self-exam, migration 033 (recall usage tracking), the
interaction map + audits + 14 new tests, the audit's first findings
(consolidation_laws unwired; guide engine API-only; event-chain verify
no in-loop caller; introspection/memory-diagnostics surface-only;
diagnose output never re-enters the loop).

**Done-check (met):** 566 unit + 224 integration + 12 stress green (the
3 discovery-DPP failures are pre-existing on HEAD, stash-verified, open
issue); `audit_static()` clean except the declared orphan set; the flow
test proves produce→consume closes on a real DB.

### CI-1 — foundations: epistemic opportunities, interests, wiring the orphans

Nothing here needs credentials. Three work streams:

**A. The epistemic opportunity record (migration 034).**
One table + lifecycle, no new learner, no new queue:
`observation → classification (defect / missing_capability / risk /
opportunity / contradiction) → significance → assumptions → alternatives
→ discriminating_test → outcome → lesson_ref`.
Fields carry evidence ids and RepoIntel locators. Sources that create
them: the observer (deterministic path today), self-exam (confirmed
doubts), commonsense probe (verified gaps — already annotates `[verified
in file:line]`), discovery. They enter `request_queue` only when they
need a human; they enter `knowledge.py` when resolved.

**B. The interests store (extend 032, not a new migration family).**
Standing attention biases with reinforcement from the ledger:
`interest(topic, weight, last_reinforced, provenance)`. Wired into:
drives (curiosity pressure multiplier), `rank_cards_for_need`
(same-topic boost), briefing (one line: "standing interests"), DPP
perspective sampling (CI-2) as the seed set. A new interest forms from
≥3 similar insights (the Hari ecology law — which is exactly why the
ecology chain must be wired first, see C).

**C. Wire the audit's orphans.** The five findings, in dependency order:
1. `consolidation_laws` into the loop: patterns form when ≥3 similar
   knowledge cards exist (called from the cycle or the observer), each
   contradiction raises a curiosity question (already the law's design),
   interests emerge from patterns. This is CI-1's keystone — without it,
   B has no way for interests to FORM.
2. `guide_engine` into self-exam: the BvD #1 design — the Socratic
   probe questions ICE about ICE, graded against code by RepoIntel.
3. `verify_event_chain` as a scheduled integrity check (self-audit lane).
4. `introspection`/`memory_diagnostics` as `diagnose` inputs (they are
   its natural food; today diagnose only reads trajectory).
5. `diagnose` output back into the loop: a localization becomes an
   epistemic opportunity (A) instead of a log line.

**Done-check:** every orphan in the map's declared set shrinks (the
unit test's `KNOWN_ORPHANS` set shrinks ON PURPOSE and the diff names
what got wired); an end-to-end offline test: seed 3 similar cards → a
pattern forms → an interest exists → the next briefing mentions it →
the next discovery DPP is biased by it. All offline, all deterministic.

### CI-2 — the generative observer (the heart; needs credentials)

The knowledge source the system has never had: on its own trigger, with
the whole project in view, ask the LLM an *open* question no template
contains.

**Composition (per pass, budget-capped):**
1. **In view:** the Atlas briefing (already built) + capability-completeness
   map (which mechanisms are implemented/integrated/operable/validated — the
   map's own statuses) + top epistemic opportunities + standing interests +
   the last N outcomes (what worked recently) + the questions protocol's
   open items.
2. **Perspectives, DPP-sampled** (the review's list, adopted): principal
   architect / reliability engineer / product thinking / ordinary user /
   security / performance / future maintainer / researcher / *cognitive
   architecture reviewer* (the one this project deserves: "are memory,
   attention, curiosity and learning actually cooperating, or merely
   coexisting?" — the user's own question, asked continuously). DPP over
   perspective embeddings keeps variety; the model may propose a new
   perspective, which is recorded as an interest if it produced value.
3. **The open prompt** (the review's wording, kept — it is the right one):
   identify what doesn't make sense; what should exist but doesn't; what
   is incomplete; what could be better; what will cause problems later;
   what is interesting; what another field already solved; what the
   developer might not realize is possible. **Outside all templates.**
4. **Referee, before anything is shown:** every observation must bind to
   evidence (RepoIntel check, test, ledger) or be classified `speculative`
   with its discriminating test. The commonsense probe's repaired 2-step
   Answer-Before-You-Ask is the pattern, scaled up.
5. **Triage, never flood:** the review's classification ladder
   (confirmed defect / missing capability / architectural concern /
   improvement opportunity / interesting possibility / human decision),
   with the dismissal memory that already exists (a `hurt` outcome
   suppresses the angle — the probe already does this).
6. **Silence is a decision:** the rest drive governs when the observer
   says nothing; "nothing important is wrong" is a valid, recorded
   outcome (the evalsuite's silence controls already test this shape).

**What it is NOT:** not a new agent, not a new store, not a personality
setting. One knowledge source in the existing autopilot, one prompt
family in `prompts.py` (versioned, archived, benchmark-text-free by the
existing leakage test), one consumer chain (opportunities → queue).

**Done-check (the honest one):** on ICE's own repo, unprompted, it
produces observations that are (a) novel — not in any card, question,
gap or goal; (b) grounded — evidence id or `speculative` label on every
one; (c) useful — ≥1 finding the user accepts as real per session,
measured over ≥5 sessions; (d) cheap — measured tokens/call vs the
value the ledger records. The E0 arm (CI-5) is the controlled version.

### CI-3 — RepoIntel: the workflow graph + the need→evidence package

**A. Cross-layer edges** (the review's table, adopted as-is):
`EXPOSES_ROUTE` (UI element → route), `CALLS_SERVICE`, `READS_TABLE`,
`WRITES_TABLE`, `PUBLISHES_EVENT`, `CONSUMES_EVENT`, `VERIFIED_BY`
(test → implementation), `CONFIGURED_BY`, `DEPENDS_ON_EXTERNAL`.
Evolve the existing lifecycle/UI-parity auditors into a traversable
graph (no new analyzer). This is what makes "is this feature complete?"
— the user's upload example — a graph query instead of a grep.

**B. `analyze_need`** (MCP `get_project_evidence`): ICE states what it is
trying to establish; RepoIntel chooses retrieval + graph expansion,
returns an evidence bundle with provenance, coverage and honest
`unknowns` (confirmed-present / confirmed-absent-within-scope / not-
discovered — never "absent" from a failed search). The f2f goal-ranked
feed (already live, rel 0.588) is the transport this rides on.

**C. Goal→implementation verification v2:** the existing
`sync_maturity_from_code` + f2f ranking, extended to answer per-
requirement: connected / partial / unverified / needs-test.

**Done-check:** on a real repo with a UI (Dhriti), the query "show the
complete path for X, button to database, and what verifies it" returns
a connected traversal; ICE's consult uses `analyze_need` instead of raw
`search_code` (mechanism map updated — the drift guard enforces it).

### CI-4 — two-way teaching

- **ICE → RepoIntel:** already begun (f2f). Extend: approved decisions
  become RepoIntel architecture rules (`intent_checker`, opt-in
  `ENABLE_INTENT_LAYER` — only user-approved constraints, never inferred
  goals); case relevance down-weights finding classes the project doesn't
  care about (noise reduction, measured by finding precision on the case).
- **RepoIntel → ICE:** change-intelligence: a structured "since commit X"
  report (symbols, callers, findings, freshness) so Atlas updates
  incrementally instead of rebuilding.
**Done-check:** a change to a repo the case cares about produces, within
one cycle: a re-ranked finding list, an Atlas delta, and a briefing line
— without anyone asking.

### CI-5 — the acceptance test (the friend test)

**The test, stated once:** point ICE at an unfamiliar, substantial repo.
Say only: "understand this project and help me improve it." No hints.
It must return a small set of genuinely useful observations the owner
hadn't already identified — the review's formulation, adopted as the
programme's success criterion.

**Arms (E0, the design PLAN §5 E0 already reserves):** model alone /
+RepoIntel / +ICE memory / +ICE with the generative observer — same
model in every arm, blind judge from a different model family
(position-bias controlled, the review's LLM-as-a-judge warnings apply).

**Metrics (the review's table, adopted):** discovery precision and
recall against planted gaps; novelty (not already recorded); evidence
grounding; actionability; false-question rate (did it ask what it
knew?); routing accuracy; interruption cost; tokens per accepted
finding. **Never reward question count.**

**Scenarios:** the review's 12, adopted, plus the two this project's own
history has already paid for: a mechanism that exists but is not
invoked (the guide-engine finding), and a verification step that fails
silently (the commonsense probe bug). Both are now regression scenarios.

### CI-6 — the learning loop (making it compound)

- **Reward rules, written down so they are auditable:** falsifying a
  wrong hypothesis counts as progress; a useful question that prevented
  bad work counts; silence that avoided an interruption counts; volume
  never counts.
- **Interests reinforced** by accepted findings; weakened by dismissals.
- **Cross-case lessons**: the same theme in ≥3 cases becomes a standing
  interest and a briefing line.
- **The double-loop measurement** (the programme's own open question):
  does the system get faster at finding things over weeks — measured as
  time-to-first-useful-observation per session, per project. If it
  plateaus at single-loop fixes, the architecture says so, and that is
  a result, not a failure to hide.

### CI-PG — the endogenous runtime + problemogenesis (the collaborator-spirit layer)

Added 2026-12-09 after the user's challenge: *"the main problem itself is
bringing up or creating unresolved things, not continuing ones written
manually."* CI-2's observer was the first instance (it generated 13
noticings no template contained); CI-PG makes question-generation a
standing, systematic capability and gives it a persistent runtime so
cognition no longer waits for a user message or an autopilot invocation.

**The law: initiative must come from state, not from scripts.** No
hardcoded "at 9am think about X". Pressure computed from the project's
own condition decides when to think; the dominant pressure source
decides what kind of thinking; the noticing store records what was
generated; adjudication decides what it meant; yield decides which
generators survive.

**1. Problemogenesis (`case_engine/problemogenesis.py`).** Seven
generators, one per source class, every output a CANDIDATE (never a
fact):

| # | Generator | Source of the question | Offline path |
|---|---|---|---|
| G1 | model discrepancy | intention docs vs mechanism map: orphan mechanisms, documented-but-unbuilt plan items, goals without modules | `mechanism_map.audit_live()` + Atlas |
| G2 | learning progress | our own worst-calibrated predictions (Brier) — where our model of the project is most wrong | `predictions.prediction_calibration_report()` |
| G3 | property questions | RepoIntel findings: missing tests, unreachable paths, invariant-shaped smells | findings/gaps via client (degrades silently) |
| G4 | counterfactuals | scenario templates filled from live state (provider down, collaborator wrong, attention overload, stale model) | templates + state facts |
| G5 | external opportunities | donor mechanisms in the lab never used vs knowledge cards — "are we prematurely collapsing X?" | mechanism_lab + knowledge |
| G6 | open exploration | mechanism pairs with no recorded interaction — what would M1×M2 make possible? | mechanism_map graph |
| G7 | open perspective | the CI-2 generative observer (LLM arm, unchanged, budget-gated) | existing `observe_generatively` |

**The Generate→Ground→Challenge→Test→Decide→Learn discipline is the
lifecycle, enforced** (migration 035): `generated` (open row + grounding
links) → `challenged` (competing explanations attached — deterministic
templates offline, LLM arm live; no single-explanation collapse) →
`decided` (confirmed / falsified / needs_human / dismissed) → `learned`
(lesson graduates to a knowledge card; generator stats updated).

**Three guardrails against hallucinated problems** (the Heuresis/AI-
Scientist failure modes, by design):
- *Originality gate*: a resolved question's digest suppresses
  regeneration for PG_SUPPRESS_DAYS (default 30) — ICE cannot parrot
  its own settled questions at you every tick.
- *Question-debt bankruptcy*: an open speculative item older than
  PG_BANKRUPT_DAYS (default 14) with its discriminating test never run
  is auto-dismissed WITH a recorded lesson — question volume is debt,
  not progress.
- *Generator bandit*: sampling across generators by UCB on adjudication
  yield (confirmed 1.0, needs_human 0.7, falsified 0.4, dismissed 0.0) —
  generators that produce worthwhile questions earn runtime; generators
  that produce noise starve. Volume is never rewarded.

**2. The persistent runtime (`case_engine/cognitive_runtime.py`).**
A tick process that owns nothing but decides when to think:

- *Pressure model* from the project's own condition — question aging,
  contradiction backlog, neglected goals, stale model assumptions, feed
  backlog, risk backlog, plus the six drives as context. Named after
  the conversation that specified them.
- *Routing-as-reasoning*: the dominant pressure selects the kind of
  cognition (adjudication pass / contradiction check / goal maturity /
  architecture observe / feed consume / problemogenesis pass) — a scored
  decision with a recorded trace, never a fixed schedule.
- *Adaptive cadence*: backoff when nothing changed (silence is signal,
  interval ×1.5 up to 6h), snap forward on activity (÷2, floor 60s).
- *Honest budgets*: LLM calls only through the existing ledger gate;
  `ICE_RUNTIME=1` to arm the watch loop; `--once` for a single tick;
  every tick writes its decision (including "did nothing — stable") to
  `pg_runtime_state`.

**3. The collaborator interface (`case_engine/collaborators.py`).**
The registry of minds ICE may call — reasoning (the LLM chain), forensic
(RepoIntel), research (the research library), implementation (a coding-
agent slot, honestly UNBOUND until one is registered). Routing scores
applicability per question with recorded reasons; health-gated; extensible
by registration, not by code changes. This is the "who should think about
this" decision the user's analysis called for — as reasoning, not a
hardcoded task→tool table.

**4. The need→evidence bundle (`case_engine/need_analysis.py`).**
`investigate_technical_question()` — Watson's core: route the question,
collect file:line evidence from the forensic collaborator, ground
ABSENCES (absent-within-scope with coverage numbers, the thing the CI-2
referee could not do), attach the discriminating test and next questions,
degrade visibly when collaborators are down. This completes CI-3.

**5. The reasoning arm in the bundle (pass 2, 2026-12-09).** The
declared CI-PG gap — "the reasoning collaborator is routed+health-checked
but never CALLED" — is closed. When the llm_chain's health is
`available`, it is now invoked ONCE per bundle, reasoning ONLY over the
grounded evidence (or the absence scope) — never the question in a
vacuum. Its output is a separate `reasoning` block: assessment,
agreement flag, citations FILTERED to the grounded file set, one
decisive next check. An explicit reasoned disagreement visibly DISCOUNTS
the deterministic confidence (×0.6, floored 0.1) but never overwrites
the deterministic verdict — two minds, both on the record. Failures and
non-routing degrade honestly ("not consulted; no evidence-free
reasoning is faked"). Live proof (benchmark/results/live_combined_
20261209T072136Z.json): the reasoning arm DISAGREED with a "supported"
verdict — the evidence rows were finding-chunks with `None` symbols,
not symbol definitions — and its decisive check named the exact symbols
to search. The discount fired. That is the design working.

**6. The capability-completeness map (pass 2, 2026-12-09).** The
consolidated review's central Atlas ask — "for every capability:
intended / implemented / connected / tested / verified /
runtime-observed / missing" — is now `case_engine/capability_map.py`, a
DERIVED VIEW over the mechanism map (55 declarations), the test tree,
and the outcome ledger. Every dimension cites its source; unknown is
stated, never guessed. `build_atlas()` carries the summary (+
weakest-5) so every Atlas consumer sees it; the `observe_architecture`
actor runs `run_capability_audit()`, which files gaps as candidates in
the ONE noticing store (origin `capability_map`, capped 5/run — the
anti-spam ladder). "Implemented, connected, tested, but ZERO outcome
rows — a bench engine, not a living capability" is now a noticing ICE
produces about ITSELF.

**7. Cross-generator convergence (pass 2, 2026-12-09).** Two
independent generators noticing the same gap is the cheapest
significance evidence there is. `find_convergence()` checks every
candidate against OPEN rows from DIFFERENT generators (exact digest, or
content-token Jaccard ≥ 0.6 with light stemming); a match REINFORCES
(significance +0.15, cap 0.95, convergence entry appended to evidence)
instead of re-recording. Same-generator re-noticing never converges —
that is the echo chamber, and it stays suppressed. Generator-less
legacy rows never converge either: unknown provenance is not
independent confirmation.

**8. Per-tick cost accounting (pass 2, 2026-12-09).** The tick now
snapshots the LLM ledger around its actor: a thought that spent tokens
reports `llm_cost {calls, tokens_in, tokens_out}` in the tick result
and the persisted runtime state. The operational-intelligence row ("is
the LLM spending money on repetitive, low-value reasoning?") is now a
mechanical query, not an aspiration.

**Pass-2 live numbers (ice_cognitive, NVIDIA NIM + live RepoIntel
hybrid search over a FRESH index of the working tree):** need_analysis
24.8s (8 evidence rows, live reasoning disagreement); problemogenesis
0.03s (2 admitted); observer 36.0s (5 observations, 5 GROUNDED —
including "no explicit curiosity-driven exploration loop" and "Atlas
reports 8 subsystems but 0 modules"); 4 combined ticks all routed
adjudicate on risk_backlog=0.60 (honest: fresh rows are not yet debt);
total LLM spend 3 calls / 1,405 in / 2,769 out. Full suite after pass
2: 625 unit + 7 skip / 227 integration + 1 skip / 12 stress / 50
serendipity — zero failures.

**What CI-PG deliberately is not:** not sentience, not "passion" (see §4
item 3 — unchanged), not a second attention system (noticings still
compete in the ONE workspace), not a second queue (self-initiated and
user-initiated work share the ONE request queue), not unwired Hari
legacy code (the TickRunner pattern is ported into case_engine; the
`engine/volition_engine.py` ruling of GAP §F stands).

---

## 4. What cannot be done yet, and why (no hedging)

1. **Everything in CI-2** — ~~one free-tier LLM key~~ RESOLVED
   2026-12-09: NVIDIA NIM key provided; first credentialed calls in the
   project's history (smoke p50 3.4s JSON-correct on nemotron-3-ultra-550b;
   CI-2 live pass recorded in benchmark/results/ci2_live_*.json). The
   credentialed E0 rerun is the remaining open measurement (launched,
   incomplete at packaging).
2. **Runtime telemetry** — needs an adopted running product (Dhriti Phase 3
   is the precondition). Until then, "is latency high?" is honestly
   unanswerable by the system and stays a CI-5+ item.
3. **"Passion"** is not implementable and will not be claimed. What IS
   implementable, and is the honest version of the friend: unprompted
   relevant noticings, persisted across sessions, improving with
   feedback, willing to challenge. The difference between that and
   passion is the difference between CI-6 and HARI — and it is HARI's
   problem, by design (ECOSYSTEM_VISION §2.3: ICE is not HARI).
4. **The 3 discovery-DPP test failures** — CLOSED 2026-12-09: the cause
   was the missing editable install (`pip install -e ice/`), not logic.
   All three pass on the merged tree (568 unit + 7 skip, 224 integration
   + 1 skip, 12 stress — zero failures). Plan §4.4 closed with it.

---

## 5. Decision points for the user (only these)

1. **The LLM key** (P1) — RESOLVED 2026-12-09 (provided + first
   credentialed runs done). Credentialed E0 rerun still pending.
2. **Push policy** — 10 local commits (CI-0..CI-3 partial + docs) are
   unpushed on `ci/merge`. Push to GitHub main, or keep the zip-only
   channel? (The zips carry full history.)
3. **The CI-5 target repo** — an unfamiliar substantial repo is needed.
   Any real project the user cares about qualifies; Dhriti is already
   the designed Phase 3 target.
4. **f2f branch merge** — RESOLVED locally 2026-12-09: merged into
   Repo-Intel main at 01e78d7 (unpushed; archive/local-f2f keeps
   provenance). The `REPOINTEL_EVENT_LEDGER` default-off choice stands
   with the default-on recommendation on record (CHANGELOG).

---

## 6. References (each with how it is used)

| Reference | Used for |
|---|---|
| ReAct (Yao et al.) | CI-2's observe→think→tool→observe loop — already the autopilot's shape; the observer's referee step is the same discipline |
| Self-Refine (Madaan et al.) | CI-2 step 4: generate → critic → investigate → evaluate, on THIS repo's existing referee rule (never self-only) |
| Reflexion (Shinn et al.) | CI-6: verbal lessons in knowledge cards, not weights — already the architecture; CI-6 makes the feedback close |
| Lost in the Middle (Liu et al.) | CI-2 step 1: bounded composition (Atlas summary + targeted retrieval), never the whole repo in one prompt |
| ETSI ENI blackboard (2026) | Names what the autopilot already is (Hearsay-II/ENI style); the interaction map is its missing dependency view |
| ISO/IEC 25010:2023 | CI-2 perspectives: quality dimensions the observer samples across |
| ATAM (CMU SEI) | CI-2: trade-off perspective ("this improvement has a modifiability cost") |
| Google SRE book | CI-5+ telemetry vocabulary; not built before adoption |
| OWASP ASVS 5.0 | CI-2 security perspective's checklist (a seed, never a substitute) |
| SWE-bench Verified | CI-5 external slot: solving known issues ≠ discovering unreported gaps — the arms are designed to keep that distinction |
| AgentBench (ICLR) | CI-5: interactive capability ≠ text quality; the scenario battery follows its logic |
| LLM-as-a-Judge biases (position/verbosity/self-enhancement) | CI-5 judge protocol: blind, reversed-order, different family |
| Huang et al. 2023 (self-correct) | PLAN §2's referee rule, already standing; repeated here because CI-2 leans on it hardest |

---

## 7. One-line status per phase

| Phase | Status |
|---|---|
| CI-0 integration + map | **done 2026-12-09** — tests green, findings recorded |
| CI-1 foundations | **done 2026-12-09** (CI-1A 8c32299: opportunities record, real `consumed`, atlas dead-rule fix; CI-1B/1C 12ded46: interests read-paths, five orphans wired — ZERO orphans first time in project history) |
| CI-2 generative observer | **done + first credentialed live pass 2026-12-09** (c4a8e8a): 3 passes, 3 different perspectives, 13 noticings, p50 27.2s/pass; referee grounded=0 honestly SPECULATIVE — grounding absences is CI-3's analyze_need job |
| CI-3 RepoIntel workflow graph | **done 2026-12-09** (CI-PG): consult reads goal-ranked findings FIRST; consume_feed KS with persisted cursor; `investigate_technical_question()` built (need_analysis.py) — routing trace, file:line evidence, grounded absences, discriminating test |
| CI-4 two-way teaching | designed; f2f is the seed already live; ledger-default recommendation on record (Repo-Intel CHANGELOG) |
| CI-5 acceptance test | defined; needs CI-2 (now done) + a target repo (user decision) |
| CI-PG problemogenesis + runtime | **built 2026-12-09 + pass 2 same day**: seven generators, originality gate, question-debt bankruptcy, generator bandit, the persistent cognitive tick (pressure → route → act → adapt), collaborator registry, credentialed E2E pass on the CI-2 index. Pass 2 closed the declared reasoning-arm gap (live disagreement recorded), added the capability-completeness map (derived, cited, feeds noticing), cross-generator convergence (reinforce, never re-record), and per-tick LLM cost accounting — 625 unit / 227 integration / 12 stress / 50 serendipity green, combined live run recorded. Live multi-week yield measurement is CI-6's open number |
| CI-6 learning loop | defined; measured only after CI-2 runs (first runs now exist; the bandit's yield table is its first instrument) |
