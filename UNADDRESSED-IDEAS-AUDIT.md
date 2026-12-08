# UNADDRESSED-IDEAS-AUDIT — every open idea across the repo's documents

Date: 2026-12-07 (later same day, after the proactive-inquiry + evalsuite
passes). Owner: this pass (the "what's left" audit the user asked for,
plus the centralisation + Hari-synthesis implementation it authorises).

Method: re-read, in full or by section map — `GAP-ACCOUNTING.md` (+ its
2026-12-07 addendum), `ice/docs/CONSOLIDATION.md` (§2 six architecture
sections, §4 roadmap, §5 twelve dimensions), `docs/plan/PLAN.md` (§4
active focus, §5.0 centralisation + A–G, §6 idea backlog, §9, §10),
`docs/plan/ECOSYSTEM_VISION.md` (§4–§8), `docs/plan/MASTER_DIRECTIVE.md`,
`worklog.md`, the Hari repo (`README.md`, `PRIMITIVES.md`,
`HARI_COGNITIVE_ECOLOGY.md`, project map), and the code itself (what is
imported, what is orphaned, what is tested). Nothing below is padded;
every row says where it comes from and why it is still open.

**The count first: 62 distinct unaddressed items.** 9 shipped in this
pass (marked NEW below). Of the remaining 53: 12 are blocked on external
resources (LLM quota, RepoIntel, datasets, a human, user decisions),
16 are large programmes the plan itself sequences after measurement
(Phase 5 "only then build new things"), and 25 are open work of small
to medium size that is buildable offline in principle — of which the
highest-value, user-named subset (centralisation §5.0, Hari drives +
ecology, closure checks, prose synthesis, cost report) is what this
pass implements. Everything else keeps its row below with a reason.

---

## 1. Centralisation — PLAN.md §5.0 ("one memory, one outcome signal, one queue")

The plan's own prerequisite for A–D. Status before this pass: item 1
partially built (the shared JSONL ledger, 2026-12-03), items 2–5 not
built at all.

| # | Item (§5.0 design) | Status before | Status now | Where |
|---|---|---|---|---|
| 1 | One outcome ledger — every consult/insight/card/proposal/self-exam doubt gets an id and a provenance chain `need → source → result → insight → action → outcome`; every learner reads its reward from it | PARTIAL — JSONL file, thread-lock only, multi-process unsafe (the exact failure mode §5.0 names for JSON state); writers exist (questions, self_exam, autopilot, collaboration) but no provenance chain fields | **NEW — Postgres `outcome_ledger` table (migration 028) with the full provenance chain (need, source, result_ref, insight_ref, action_ref, judged_by); JSONL kept as a write-through fallback for no-DB degraded mode; readers prefer PG** | `case_engine/outcome_ledger.py`, `db/migrations/028_centralisation.sql` |
| 2 | One knowledge index — paper cards, code cards, insights and lessons in one card format, each pointing at its home store; the index references, it does not copy | NOT BUILT | **NEW — `knowledge_cards` table + `case_engine/knowledge.py`: six card kinds (insight / lesson / pattern / interest / paper_card / code_card), each with `home_store` pointer (library row, repointel file:line, claim id, question id), content hash for dedupe** | same migration, `case_engine/knowledge.py` |
| 3 | Memory read path — consult, self-exam, synthesis and discovery query the index before calling an LLM ("this is what makes add-what-it-knows possible") | NOT BUILT | **NEW — `recall_for_need()` (keyword + recency + helped-weight ranking over knowledge_cards) wired into `proactive_inquiry_probe` (dismissed angles suppressed by ledger, past lessons injected into the probe's context), `research_brief` (lessons on the topic recalled before outline), and `build_case_briefing` (top lessons section)** | `case_engine/knowledge.py`, wiring in `collaboration.py`, `research.py` |
| 4 | One request queue — paper download, repo clone, run code, Lab change, help-wanted, needs-you: one place to look; the briefing and digest read it | NOT BUILT (questions were their own queue only) | **NEW — `request_queue` table + `case_engine/request_queue.py`: seven kinds (question / paper_download / repo_clone / run_code / lab_change / help_wanted / needs_user); rows REFERENCE their source object (source_type + source_id) rather than copying; question lifecycle propagates (raising/resolving a question opens/closes its queue row); briefing reads the queue** | same migration, `case_engine/request_queue.py` |
| 5 | Dedupe before work — key = (source, version/commit/file hash, extractor version); any component checks the index first | NOT BUILT | **NEW — `dedupe_key()` on every card (source + content hash + extractor version); `record_card()` upserts by key and bumps `seen_count` instead of duplicating; recall deduplicates by home pointer** | `case_engine/knowledge.py` |

Honest residue: the six legacy JSON learners (autopilot.json,
self_exam.json, discovery_fields.json, search_router.json,
serendipity_store.sqlite, library.db) still keep their own state —
§5.0's "move learner state into Postgres over time" is a programme, not
a pass; what this pass gives them is one shared signal to read
(`read_outcomes` now queries PG first) and one index to write into.

## 2. Hari synthesis — PLAN.md §5 G + the Hari repo's ecology

What the user asked for from `3greenhornet/Hari`: "integrate by
synthesising". The Hari repo's own documents (PRIMITIVES.md's 12
primitives; HARI_COGNITIVE_ECOLOGY.md's 9 objects and 8 transformation
laws; the optimization hierarchy Truth → Coherence → Task → Diversity →
Novelty) map onto ICE as follows:

| Hari concept | ICE status before | Status now |
|---|---|---|
| Drives as pressures computed from state (no LLM) | PARTIAL — coherence + completion with satiation wired into the workspace (2026-12-03); maintenance existed only as a workspace budget CATEGORY, not a pressure; curiosity, care, rest absent | **NEW — `case_engine/drives.py`: the full six-drive set. maintenance (stale index/tests/aged threads), curiosity (learning-progress-gated: `curiosity_k = IG_k × g_LP(k)` per Hari's oct4doc formula, IG from the outcome ledger's per-mechanism helped-rate), care (weight from user goals + accepted vs dismissed questions), rest (economy of presence — when no pressure clears its threshold, the workspace reports rest, and the briefing says so instead of inventing work). `compute_case_pressures` now returns all six with satiation preserved** |
| Desires compete; drive pressure becomes the Thompson prior | PARTIAL — `_attention_score` takes coherence/completion boosts | **NEW — all six pressures feed the same score path; the Truth→Coherence hierarchy filter (already present) applies to every drive, not two** |
| Transformation laws: ≥3 similar memories → Pattern; Pattern vs Hypothesis conflict → Contradiction; Contradiction → Curiosity; ≥5 curiosities across ≥3 sessions → Interest; urgent Interest → Investigation; sustained pursuit → Narrative → Identity lesson | NOT BUILT (the plan had this as §5 G item 3, "later: needs many real cases") | **NEW — `case_engine/consolidation_laws.py`: the chain over ICE objects. ≥3 similar supported claims → Pattern (a knowledge card); pattern vs active hypothesis conflict → a real contradiction + a curiosity question through the existing question protocol; ≥5 open curiosity questions on one theme across ≥3 cases → Interest (a standing research topic card); urgent interest → an investigation goal proposal (origin=ice_proposal, scope-bound to one case — the scope rule); a resolved investigation with outcome=helped → a Lesson card with the full provenance chain. Every step emits an allow-listed event (`pattern_formed`, `interest_formed`, `lesson_formed`)** |
| Optimization hierarchy (Truth → Coherence → Task → Diversity → Novelty) | SHIPPED 2026-12-03 (workspace.py) | unchanged (no redundant rework) |
| Scope rule: every desire/goal bound to one repo/case | NOT BUILT as an enforced rule | **NEW — `consolidation_laws.propose_investigation` rejects targets outside the bound case; the goal proposal carries `scope_case_id`** |
| Hari's prohibition: no heuristic rule may bypass the laws | PARTIAL (the old self_exam referee bypass was fixed 2026-12-04) | unchanged |
| IdentityModel / RelationshipModel (per-user relational state, self-narrative) | NOT BUILT — correctly deferred: needs the person identity model (CONSOLIDATION §2.1) first | open, blocked on identity model |
| Meta-Rule (learning to learn), Morphogenesis, Variation Health / Echo Risk | NOT BUILT — Hari's own "future" list | open, deliberately later |

What is deliberately NOT done: importing or wiring Hari's legacy
`engine/` or `psyche/` code. ICE's own `ice/psyche/` (547 lines:
state/cascades/active_thoughts/fallback_emotions/grace) is an orphaned
island from the first commit — zero imports, empty `__init__.py`.
GAP-ACCOUNTING §F's ruling ("recover the underlying idea, not the old
implementation; port mechanisms behind case_engine contracts") stands:
the drives' ideas now live in `case_engine/drives.py`; the module stays
legacy. Same for `engine/volition_engine.py` and `engine/pursuits.py`.

## 3. Six architecture sections — CONSOLIDATION.md §2 gaps (20 rows)

| § | Gap | Status |
|---|---|---|
| 2.1-1 | Person identity model (multi-user, "who approved this?") | open — large, needs product decision |
| 2.1-2 | Cross-case personal memory owner identity | open — blocked on 2.1-1 (the personal cognitive layer, GAP §G) |
| 2.1-3 | Model registry (source_llm free string; version drift invisible to calibration) | open — small-medium, next candidate |
| 2.1-4 | RepoIntel webhook authentication | open — blocked on the other repo (P6) |
| 2.2-1 | Bitemporal valid-time on evidence | open — schema change, next candidate |
| 2.2-2 | Relative-time resolution (link "after the rollback" to the event's time) | open — builds on this branch's temporal abstention |
| 2.2-3 | Retention / compaction of case_events | open — needs care (append-only is the point) |
| 2.2-4 | Case-closure lifecycle checks (pending actions, unresolved gaps) | **NEW — `case.close_case_readiness()` + `update_case_status` refuses/flags closing with pending actions, unresolved gaps or open questions (advisory report + explicit force); REST + CLI surface** |
| 2.3-1 | API authentication | open — needs a design decision (token? per-user keys?) |
| 2.3-2 | Prompt-injection modelling for ingested evidence | open — needs a filter design at the ingest boundary |
| 2.3-3 | Cryptographic judge verification | open — blocked on human spot-check protocol first |
| 2.3-4 | Hash-chained events (tamper evidence) | open — next candidate, medium |
| 2.4-1 | Durable execution (P7) | open — deferred by design |
| 2.4-2 | ICE→RepoIntel transactional outbox | open — blocked on P6 |
| 2.4-3 | Replay as a round-trip CI test | open — small |
| 2.4-4 | Chaos tests for the LLM chain | open — needs a credentialed environment |
| 2.5-1 | Monetary cost model + per-case spend surface | **NEW — `case_engine/cost.py`: per-case cost report from the llm_ledger (calls, tokens in/out, latency, per-model breakdown, per-mechanism breakdown via metadata); prices from an OPTIONAL `data/llm_prices.json` (absent → token-only report, no invented dollars); REST route + MCP tool** |
| 2.5-2 | Embedding compute budget | open — needs latency measurement wiring |
| 2.5-3 | Cost-utility per mechanism | **PARTIAL NEW — the cost report joins llm_ledger cost with outcome_ledger helped/neutral/hurt per mechanism (the join the plan asked for); the curve itself needs live runs** |
| 2.5-4 | Storage quota / compaction | open — with 2.2-3 |
| 2.6 | External validation (RCAEval), judge spot check, credentialed LLM run | open — blocked: dataset / a human / provider quota |

## 4. Research mode completion — GAP-ACCOUNTING §D

| Item | Status |
|---|---|
| Prose synthesis generation (outline only; "fully grounded synthesis with citations and uncertainty" partial) | **NEW — `research.research_prose()`: deterministic, fully grounded prose from the outline tiers (established / contested / interpreted), every sentence carrying its claim ids, uncertainty phrasing per tier, no invented content; wired into `research_brief` output** |
| Systematic source discovery / web providers (P6 territory) | open — blocked on network providers |

## 5. PLAN.md §5 A–G (after centralisation)

| Item | Status |
|---|---|
| A. Consult loop fully live (the "friend-to-friend" learning: each project asks the other when it helps, works out what the answer means for its own job, stores the insight, learns when asking pays off — Contract-Net needs lists, shared request ids, session-start hook, agent-note tooling) | open — blocked on RepoIntel's side (P6); the shared request-id and the request queue built now are ICE's half of the contract |
| B. Self-examination on own code (guide engine turned around; doubts picked by serendipity; referee per-doubt) | PARTIAL — self_exam.py + scoped referee (2026-12-04); the full turn-around needs RepoIntel indexing ICE's own repo |
| C. Outside sources (peek → approval → quarantine clone → code cards → synthesis) | open — blocked on network + approvals; the knowledge index's `code_card` kind + `repo_clone` queue kind are its landing zone (built now) |
| D. Product usability (Nielsen/WCAG, peers, walkthroughs, friction log) | open — needs Dhriti running (Phase 3) |
| E0. The head-to-head: model alone vs +RepoIntel vs +ICE (four arms, blind judge) | open — needs LLM arms; harness is a small next candidate |
| E1. Retrospective: would ICE have caught the 6 hidden things | open — needs the workspace repo snapshots |
| E. Measurement completion (9 unknown mechanisms, held-out split, leave-one-out ablation) | PARTIAL — evalsuite (this branch) measures detection/root-cause/calibration dynamically; mechanism-by-mechanism scores and layer-3 remain |
| F. Later (cross-case pattern memory, search boost toward verified hypotheses, reranker upgrade, coverage 70%, daily backups) | open — F's cross-case pattern memory got its substrate TODAY (patterns/interests/lessons in the knowledge index); formation across real cases needs the runs |
| G. Initiative from drives | **NEW — see §2 above (drives.py + consolidation_laws.py); the "wire before add" critique items are respected: drives feed the workspace as pressures, they do not generate tasks** |

## 6. ECOSYSTEM_VISION.md §5.4–§8

| Item | Status |
|---|---|
| §5.4 priority 4: self-questioning / architectural observation (ICE questions its own proposals and architecture) | PARTIAL — the question protocol + provenance (this branch) are the rails; the standing "observe own architecture" probe is next |
| §5.4 priority 5: learned question prioritisation | PARTIAL — dismissal memory + EV ranking exist (this branch); full learning needs resolved-question volume |
| §5.5 Practical Common Sense as a shared capability (7 abilities, 8-stage cycle, 3 modes incl. silence) | PARTIAL — probes + questions implement the ask-side; the 8-stage cycle as a general invoked capability is the Situated Reasoning work |
| §6 Situated Reasoning Engine (9 capabilities, Understand→Connect→Reason→Construct→Evaluate→Respond/Initiate→Learn) | open — large; E0 arm is its test |
| §7–§8 Project Atlas / Living Project Model + Project Observer ("nothing like it exists, checked 2026-12-07") | open — large; the knowledge index is its substrate |
| §4 ICE Development Mode / agent-first contract (Q7 for the user) | open — awaiting the user's yes (§10 Q7) |

## 7. PLAN.md §6 idea backlog (24 rows) — not yet built

> **Correction (2026-12-09, CI-0):** this list predates the 2026-12-08
> engineering pass. Since then the PageRank-over-graph briefing map IS
> BUILT (`case_engine/briefing_map.py`), as are Project Atlas + Observer
> (`atlas.py`, `project_observer.py`) and the epistemic-opportunity LEDGER
> fields (provenance chain, migration 028). The remaining open epistemic
> object is the workspace-candidate extension and the reward-epistemic-
> quality row. Rows below are otherwise accurate; treat "not yet built"
> against the worklog's newest entry, not this file.

PageRank-over-graph briefing map; correlation IDs across services;
bounded cross-project tool loops; git "what changed before it broke" in
briefings; product registry of the user's projects; "feature complete"
contract as §2.5 statuses; LLM critique of screenshots; Dhriti doctor
command; spreading-activation benchmark candidate; epistemic-opportunity
object (observation → why → competing explanations → discriminating
test → outcome — its ledger fields now exist in the outcome ledger's
provenance chain; the workspace-candidate extension is open); reward
epistemic quality in the autopilot; dogfood PLAN.md into an ICE case;
private remote for docs. Several other rows are done or live in other
repos (anti-leak lint; adjacent-goal grounding; UI analyzers on the
RepoIntel side). None of the open ones are blocked by this pass; none
are redundant with it.

## 8. PLAN.md §10 — questions only the user can answer

Q2 (push dhriti's 5 commits), Q3 (judge spot check: wanted?),
Q4 (2 untracked benchmark JSONs: commit or delete?), Q5 (fix order for
Step 1–2 problems), Q6 (start §5.0 items 1+3 — answered by this pass,
they are built), Q7 (adopt agent-first development as a principle?),
Q8 (may the DEC6 PDF be deleted?).

## 9. Orphaned / legacy code (found by import-graph check, this pass)

| Module | Lines | Status |
|---|---|---|
| `ice/psyche/*` (state, cascades, active_thoughts, fallback_emotions, grace) | 547 | orphaned since first commit; ideas now ported (drives.py); module documented as legacy — do not wire (GAP §F ruling) |
| `ice/engine/volition_engine.py`, `pursuits.py` | — | legacy islands, documented in GAP §F; same ruling |

## 10. Why the open items were not implemented before now

Honest, in order of force:
1. **The plan's own sequencing.** PLAN.md Phase 2 rule: "nothing new is
   built until the link before it is shown to work"; Phase 5: "only then
   build new things — drives, outside-repo synthesis, cross-case
   patterns". The passes that came first (P0–P5, the goal system, the
   report card, the evalsuite, the proactive-inquiry fixes) were the
   plan's prerequisites — §5.0 is literally titled "prerequisite for
   A–D".
2. **External blockers.** P6/RepoIntel, the credentialed LLM run,
   RCAEval, the human spot check, and the Dhriti product pass all need
   resources this environment does not have (the other repo, provider
   quota, the dataset, a human, a running product).
3. **Session economics.** The rescue session's budget went to saving
   1.1 MB of unpushed work first (per the user's own top priority),
   then to the audit + the user-named subset here. The remaining 25
   offline-buildable rows did not fit, and half-assed versions of them
   would violate the repo's own honesty rules.

## 11. Techniques used for this pass's implementation (the "smart vs regular" question)

Answered in full in the final report; short version here:
contract-first ports (Hari's ecology laws become SQL CHECKed tables +
allow-listed events, not ad-hoc code); the evidence-coalescing contract
reused for card dedupe (seen_count bump, never a duplicate row); the
four-plane rule (only case_engine writes state; routes/MCP/CLI are
projections); learning-progress-gated curiosity from Hari's oct4doc
formula implemented against the outcome ledger's measured helped-rate
(no invented reward); prose synthesis generated from the outline's own
epistemic tiers (deterministic, citations preserved, no LLM); every new
number measured by a test or marked unmeasured.
