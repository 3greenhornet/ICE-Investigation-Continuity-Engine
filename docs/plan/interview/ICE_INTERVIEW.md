# ICE (Investigation Continuity Engine) — interview preparation (foundations → intermediate)

You do **not** need to explain all of ICE. ICE has ~90 tools; interviewers want depth in a few.
Learn these four pieces deeply and describe the rest in one sentence.
All paths are under `ICE-improved/ice/`. Open each file while you read its section.

---

## 0. The 30-second pitch

> "LLM assistants forget everything between conversations. ICE is the memory and reasoning state for a
> long investigation: evidence, claims, hypotheses, contradictions, goals and decisions live in Postgres
> as an append-only event log, so an investigation can continue for weeks and every conclusion is
> traceable to its evidence. On top of that it does cross-field research: for a problem it picks
> *diverse* scientific fields with a Determinantal Point Process and Thompson sampling, finds papers,
> and extracts mechanisms that must cite real sources."

The four pieces:
1. **Event-sourced case state** (Postgres + pgvector, one write path, a per-case event log).
2. **Evidence ingestion with provenance and duplicates** (nothing enters state any other way).
3. **Cross-domain discovery: Thompson sampling × DPP** (the most interesting algorithmic part).
4. **The learned semantic router** (embedding nearest-neighbour routing that learns from outcomes).

Plus one integration sentence: ICE reads RepoIntel's SQLite **read-only** and RepoIntel calls ICE through a circuit-breaker client.

---

## 1. Foundations (plain language)

| Term | Meaning |
|---|---|
| **PostgreSQL** | A full relational database server; supports transactions, JSON (`jsonb`), extensions |
| **pgvector** | Postgres extension adding a `vector` column type and nearest-neighbour search on embeddings |
| **asyncpg** | Fast async Python driver for Postgres; uses `$1, $2` placeholders (parameterised queries prevent SQL injection) |
| **Transaction** | A group of SQL statements that succeed or fail together (atomicity) |
| **Event sourcing** | Store every change as an immutable event; current state is derived from/accompanied by the event log |
| **Advisory lock** | A Postgres lock on an arbitrary number you choose (not on a row) — used to serialise an operation |
| **Hypothesis / claim / evidence** | Evidence = a raw item (document, tool output); claim = a statement extracted from it; hypothesis = a candidate explanation supported or contradicted by claims |
| **Multi-armed bandit** | Repeatedly choose among options ("arms") with unknown payoff, balancing *exploring* new arms and *exploiting* good ones |
| **Beta distribution** | A probability distribution over a probability; Beta(1+successes, 1+failures) is the belief about a success rate |
| **DPP** | Determinantal Point Process: a probability model over *sets* that prefers items that are relevant **and** different from each other |
| **OpenAlex / arXiv / Semantic Scholar** | Free scholarly databases with APIs for searching papers |

---

## 2. Architecture — four planes

```
 Projection (stateless)   app/ (FastAPI routes)   cli/   ui/ (Streamlit)   app/mcp/ (MCP server)
        │  calls only ▼
 Control                  case_engine/  ← the ONLY code allowed to write ICE tables
        │                 evidence.py, hypotheses, goals.py, cycle.py, discovery.py, router.py, ...
        ▼
 Environment              case_engine/evidence.py  ingest_evidence*()  ← the only way data enters
        ▼
 State                    Postgres + pgvector (db/migrations/), table case_events = immutable timeline
```
Rules (from `AGENTS.md`, know them — they show design discipline):
- No plane calls upward (`case_engine` never imports `app/`).
- Every mutation emits **exactly one** `case_events` row via `case_engine._emit_event`.
- Event types are an allow-list (`EVENT_TYPES` in `case_engine/__init__.py`).
- Rows are mapped explicitly by column name in `_row_to_*` functions (never `SELECT *`) → schema drift is caught.
- Schema changes only through new numbered migrations.

Investigation loop (`case_engine/cycle.py::run_investigation_cycle`): evidence → claims → hypotheses ↔ contradictions / gaps → score next best action → actions (search web, search code via RepoIntel, …) → decision.

---

## 3. Core piece 1 — Event-sourced case state and the concurrency bug

### 3.1 Why event sourcing here
- An investigation must be **auditable**: "why did ICE believe X on Tuesday?" The event log answers that.
- Hypotheses are **versioned and superseded, never deleted**.
- Replay/export of a case comes from the timeline.

### 3.2 The real bug (great interview story)
- Each event gets a per-case sequence number `event_seq = MAX(event_seq) + 1`, with a unique constraint `(case_id, event_seq)`.
- Two concurrent writers on the same case both read the same MAX and both insert the same number → unique-constraint error (seen live: a retried and an abandoned goal sync ran at once).
- This is a classic **read-then-write race** (lost update).
- Fix: inside the transaction, take `pg_advisory_xact_lock(hashtextextended(case_id, 0))` before reading MAX. Writers on the **same case** queue up; different cases don't block each other; the lock releases automatically at commit/rollback (`xact` = transaction-scoped).
- Test: `tests/integration/test_event_seq_concurrency.py` fires 25 concurrent events and checks they get 1..25.
- Alternatives you can mention: a Postgres `SEQUENCE` (global, gaps, not per case), `SELECT ... FOR UPDATE` on a case row (works too, locks a real row), or `SERIALIZABLE` isolation with retry.

### 3.3 Questions
- *Why not just a SERIAL column?* → numbering must be **per case** and gap-free for replay.
- *What's the difference between a row lock and an advisory lock?* → advisory locks lock an application-chosen key, not data.
- *What isolation level does Postgres default to?* → READ COMMITTED, which is why the race happens.

---

## 4. Core piece 2 — Evidence ingestion (provenance)

File: `case_engine/evidence.py`.
- `ingest_evidence(...)` is the single entry point (the "environment plane").
- `_create_source` records **where** evidence came from (`source_type`: HUMAN default, TOOL for RepoIntel, URL for web; `source_uri`).
- `_resolve_lineage` links evidence derived from other evidence.
- `_detect_duplicate_cluster` groups near-duplicates (cosine similarity of the 768-d embedding ≥ 0.95 to an existing item in the case puts it in that item's `duplicate_cluster_id`), so the same finding reported twice doesn't count as two independent confirmations — this matters because hypothesis support would otherwise be inflated.
- `classify_evidence_type(content)` assigns a type.
- Evidence weight: model-generated evidence ("MODEL_INFERENCE") is deliberately down-weighted (0.4, or 0 without a named source model). Principle: an LLM's opinion is not an observation.
- Embeddings: local `BAAI/bge-base-en-v1.5` (768 dimensions) — no API cost, works offline; slow on CPU (~1–2 texts/s). Rule: never mix two embedding models in one database (vectors from different models are not comparable) → `scripts/reembed_evidence.py` re-embeds everything when switching.

Questions: *Why provenance?* → trust and reproducibility. *Why dedupe?* → independence of evidence. *Why local embeddings?* → cost, privacy, offline; trade-off speed.

---

## 5. Core piece 3 — Cross-domain discovery (Thompson sampling × DPP)

File: `case_engine/discovery.py`. Motivation (your story — tell it): an AI asked "how do I make my chatbot explore unrelated topics?" kept answering from AI/agent research. The real answer (MMR, diversification) came from **information retrieval** — another field. Discovery automates looking in other fields.

### 5.1 Pipeline (`discover()` → `_discover()`)
1. `abstract_problem`: the LLM restates the problem **domain-neutrally** ("select items balancing value and novelty" instead of "chatbot topics").
2. Candidate fields from two sources: `openalex_field_census` (search all of science; count which subfields the hits belong to = data) + `llm_fields` (the model's suggestions). Merged by `_merge_candidates`.
3. **`select_fields`**: choose k diverse fields (below).
4. `field_sources`: papers per field from OpenAlex (Semantic Scholar / arXiv fallback), including recent ones.
5. Your research library is searched first and added as one more source group.
6. **Structural re-ranking** (`case_engine/fingerprint.py`): papers and the problem are reduced to domain-stripped "computational fingerprints", so a paper that *computes the same thing* in another field outranks one that only shares words.
7. `extract_cards`: the LLM extracts mechanism cards that **must cite** numbered real sources; cards citing nothing real are dropped (anti-hallucination).
8. GitHub implementations attached; RepoIntel checks whether the repo already has something similar; cards stored as evidence.

### 5.2 Thompson sampling — `FieldBandit`
- Each field has a Beta posterior: Beta(1 + useful, 1 + not_useful), learned from your feedback on its mechanisms (`decide_mechanism`: reuse/adapt = useful, reject = not useful).
- Each run **draws** a random sample from each field's Beta (`thompson_draw`) and multiplies relevance by `(0.5 + draw)`.
- Why this explores automatically: an untried field has Beta(1,1) = uniform, so sometimes it draws 0.95 and wins; a proven field has a narrow distribution centred high and usually wins. No hand-set exploration rate.
- Compare (interview classic): **ε-greedy** (explore at random ε% of the time, wasteful), **UCB** (optimism: mean + uncertainty bonus, deterministic), **Thompson** (sample from belief; Bayesian, usually best in practice).

### 5.3 DPP greedy MAP — `serendipity.diversity.dpp_select`
- Kernel **L_ij = q_i · S_ij · q_j** (q = quality/relevance, S = similarity, S_ii = 1).
- The probability of choosing a set Y is proportional to **det(L_Y)**. Geometric intuition: the determinant is the squared **volume** spanned by the item vectors; similar items are nearly parallel → small volume → the set is penalised. Relevant (long vectors) and different (orthogonal) items maximise volume.
- Exact MAP is NP-hard; ICE uses the **greedy** algorithm with incremental Cholesky updates (Chen, Zhang & Zhou, NeurIPS 2018): add the item that increases log det most; O(k²·n).
- `lambda_mult` trades relevance (1) vs diversity (0) like MMR's λ.
- **Home-field push**: the problem's own field is passed as *preselected*: never returned, but everything similar to it is discounted.
- **DPP vs MMR** (likely question): MMR penalises similarity to the *single most similar* chosen item; DPP accounts for redundancy with the **whole set** at once.

### 5.4 Two lanes (added 2026-12-01, diversity-not-bias)
- `select_fields` splits the k slots: a **near** lane (DPP over Thompson-scaled relevance) and an **exploration** lane (`ICE_DISCOVERY_EXPLORE_SHARE`, 0.6 while experimenting) scoring `sqrt(relevance) × Thompson draw × distance from home and from the near picks`.
- Each pick is labelled with its `lane`; reports include `field_set_diversity` (mean pairwise dissimilarity, distance from home). Feedback updates per-lane statistics, so you can *see* whether exploration pays off.

### 5.5 Results (be precise and honest)
- Benchmark `benchmark/discovery_live.py`, 8 problems with known cross-field answers: old domain-locked research **0/8**, discovery 1/8, discovery + structural ranking **3/8** (found MMR, decorrelated backoff, ant-colony stigmergy). Progress, not success.
- Cross-field retrieval (CPR-eval sample): random 0.17, TF-IDF 0.28, original + domain-stripped query 0.43 (small sample, indicative).

---

## 6. Core piece 4 — The learned semantic router

File: `case_engine/router.py`, class `SemanticRouter`.
- Problem: a SEARCH action must go either to the **web** (external knowledge) or to the **codebase** via RepoIntel ("where in the code…"). A keyword regex sent cross-field questions into the codebase.
- Mechanism (the "semantic router" pattern): each route has example sentences; embed them with bge; a query goes to the route whose examples are **most similar** (cosine).
- `route(text)` returns None when the margin between routes is below `ROUTER_MIN_MARGIN` → fall back to the regex (abstain when unsure).
- **Learns**: `record(text, route)` — when a routed search produced evidence, the query becomes a new example of that route. State persists in `data/search_router.json`.
- Result: `benchmark/router_eval.py`, 16 held-out questions: **15/16** vs regex 9/16.
- This is k-nearest-neighbour classification in embedding space with online learning. Mention it.

---

## 7. Integration with RepoIntel (one minute)
- ICE → RepoIntel: `case_engine/repointel_client.py` opens RepoIntel's SQLite **read-only** (`mode=ro`), so ICE can never corrupt it; HTTP via `app/mcp/repointel_bridge.py` with SQLite fallback.
- RepoIntel → ICE: through RepoIntel's `IceClient` (circuit breaker + outbox; see the RepoIntel doc §5).
- Webhook `POST /api/v1/repointel/event`: high-severity findings become evidence when a case is given.
- `get_file_snippet` is a **security boundary**: refuses path traversal, drive letters, UNC paths, symlink escapes and secret files (`.env`, keys).
- Fallback rule: a fallback never invents state (no fake ids, no fake "created: true"); it is labelled `source: offline_fallback`.

## 7b. The 7-Link Investigative Loop & Quality Signals (`autopilot.py`, `workspace.py`, `trajectory.py`)
- **Provenance end-to-end (`action.py`):** `_endogenous_action_kwargs` preserves `candidate_id`, `source`, `item_type`, `origin`, and `activated_by` inside `actions.result_payload["provenance"]` (and `execute_action` keeps it across completion) instead of flattening signals to generic `REVISIT_HYPOTHESIS` text.
- **Attention workspace + satiation (`workspace.py`):** `autopilot._ks_cycle` enables `run_workspace_cycle`; `compute_case_pressures` scores `coherence` (active contradictions + open predictions) and `completion` (open gaps + vague goals) pressures, and marks disappeared/resolved `workspace_items` as `dormant` so resolved tensions stop resurfacing.
- **Discriminating tests & failure localization:** `_ks_cycle` calls `plan_discriminating_tests` when `hypotheses >= 2`, and `autopilot.KNOWLEDGE_SOURCES` includes `diagnose` (`trajectory.localize_first_failure`) to catch the first invariant break in an investigation log.
- **Rewarding accuracy over volume (`autopilot.py`):** `_VOLUME_EVENT_CAPS` caps raw extraction/creation events (`claim_extracted` / `evidence_ingested` at `0.75`) while `hypothesis_prediction_resolved` and `contradiction_resolved` score `2.5` plus `useful_outcomes` bonuses, so 20+ spam claims cannot outscore a single resolved prediction.
- **Measured on `ice_eval` (`benchmark/card_loop.py`):** `3/7` baseline -> `7/7` links passing, with `clean_control` and `misleading_control` (unrelated critical RepoIntel finding) both staying `checked_clean` with `0` spurious gaps.

## 8. One sentence each (enough for interviews)
Goals with maturity tracking (`goals.py`) · research questions from discovery's fields (`research.py`) · stall trigger (two maturity checks without progress → discovery automatically) · Autonomy Dial `AUTONOMY_LEVEL` 0–10 gating auto-approval of actions · mechanism_lab catalogue · Streamlit UI · MCP server (stdio; stdin read in a thread because asyncio pipes fail on Windows).

## 9. Honest limits
- Discovery quality depends on the LLM; free models give shallow cards. 3/8 is progress, not success.
- Goal-to-code maturity was over-optimistic on an abstract goal (matched generic symbols).
- CPU embeddings are slow.
- Grew out of an earlier personal experiment with an agent memory system; its old `engine/` modules stay importable for backward compatibility but aren't the investigation core.
- AI-assisted code: you designed the planes, the fallback rules, the experiments, and found the bugs.

## 10. Practice exercises
1. Draw the four planes and say which file may write the database.
2. Explain the event_seq race with two timelines on paper, then the advisory-lock fix.
3. Compute a 2-item DPP by hand: q = (1, 1), similarity 0.9 vs 0.1 → det = 1 − 0.81 = 0.19 vs 1 − 0.01 = 0.99. Which pair does the DPP prefer? (The dissimilar one.)
4. Simulate Thompson sampling: field A Beta(9,3), field B Beta(1,1). Why does B still win sometimes?
5. Run `python -m pytest tests/unit/test_discovery.py -q` and read what each test asserts (ablation, null test).
