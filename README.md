# ICE — Investigation Continuity Engine

**A memory for long investigations: evidence, claims, hypotheses and decisions that survive across
sessions, and a suggestion for what to look at next.**

Chat assistants forget. An investigation (a production incident, a research question, "how should this
project evolve?") runs over days and many sessions. ICE keeps its state in PostgreSQL: what evidence
was collected and where it came from, which claims it supports, which hypotheses compete, what
contradicts what, and which questions are still open. Each change is recorded as an event, so you can
see how the case reached its current state.

ICE works on its own and with its sibling project
[RepoIntel](https://github.com/3greenhornet/Repo-Intel), which supplies facts about a codebase.

![Python](https://img.shields.io/badge/python-3.12%2B-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-REST%20v1-009688)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16%20%2B%20pgvector-336791)
![Tests](https://img.shields.io/badge/tests-394%20unit%20%2B%20147%20integration-brightgreen)
![License](https://img.shields.io/badge/license-PolyForm%20Noncommercial%201.0.0-orange)

---

## Core ideas

| Idea | What it means in practice |
|---|---|
| **Case state, not chat text** | The product is structured state: evidence → claims → hypotheses, contradictions, information gaps, actions, decisions. Text answers are a view of that state. |
| **Evidence first** | Nothing enters a case except through `ingest_evidence()`, which records provenance (source type, URI, who/what produced it) and lineage (what it was derived from). |
| **Every change is an event** | Each mutation writes one row to `case_events`, with a per-case sequence number made race-free by a Postgres advisory lock. |
| **Honest uncertainty** | Model-inferred evidence is weighted down; near-duplicate evidence (cosine ≥ 0.95) is clustered so it isn't counted as independent support; fallbacks are labelled and never written as evidence. |
| **Human in charge** | Actions with external side effects need approval. The Autonomy Dial (`AUTONOMY_LEVEL`, 0–10) sets how much ICE may approve and execute on its own. |

## Architecture: four planes

```
┌───────────────────────────────────────────────────────────────┐
│ PROJECTION   FastAPI /api/v1 (150 routes) · CLI · Streamlit UI │  never owns truth
│              MCP server (103 tools, stdio)                     │
├───────────────────────────────────────────────────────────────┤
│ CONTROL      case_engine/: case, evidence, claim, hypothesis,  │  all mutations here,
│              contradiction, gap, action, decision, cycle,      │  one event per change
│              goals, research, discovery, router, induction …   │
├───────────────────────────────────────────────────────────────┤
│ ENVIRONMENT  ingest_evidence(): documents, URLs, human input,  │  the only way in
│              tool results (RepoIntel, web, papers)             │
├───────────────────────────────────────────────────────────────┤
│ STATE        PostgreSQL 16 + pgvector: cases, evidence, …,     │  authoritative
│              case_events (append-only timeline)                │
└───────────────────────────────────────────────────────────────┘
```

Why four planes: each plane only calls the plane below it. Routes, the CLI, the UI and the MCP server
never write tables, so every change passes through `case_engine`, and `case_engine` always writes an
event. The audit trail comes from this structure, not from developers remembering to log.

### Key terms

| Term | Meaning in ICE |
|---|---|
| **Case** | One investigation, with a type: `debug` (find a cause), `research` (answer a question) or `explore` (map an area). |
| **Evidence** | A piece of observed material (log excerpt, document, tool output, human note) with its source and lineage. The only way information enters a case. |
| **Claim** | One atomic statement extracted from evidence, with a **scope** (which host, service or group) and a **valid time**. |
| **Hypothesis** | A candidate explanation, supported or contradicted by claims. Versioned: changes create new versions. |
| **Contradiction** | A recorded conflict between two claims, stored once per pair. |
| **Information gap** | Something the case explicitly doesn't know yet. |
| **Action** | A proposed step (search, RepoIntel lookup, inspect, …) with an executor and a recorded outcome. |
| **Event** | One row in `case_events` describing one change, numbered 1, 2, 3 … per case. |
| **Autonomy Dial** | `AUTONOMY_LEVEL` 0–10: how much ICE may approve and run on its own. 0 = nothing. |

## How it works: the core mechanisms

### 1. Every change is a numbered event (`case_engine/__init__.py::_emit_event`)

Each mutation writes exactly one row to `case_events(event_id, case_id, event_type, event_seq,
wall_clock_time, payload)`, where `event_seq` is a gap-free counter **per case**. This makes the
case auditable ("what did we know on Tuesday, and in what order?") and replayable (`replay.py`).

```
_emit_event(case_id, event_type, payload, conn=None)
  1. event_type must be in the EVENT_TYPES allow-list
  2. SELECT pg_advisory_xact_lock(hashtextextended(case_id, 0))   ← per-case lock
  3. SELECT COALESCE(MAX(event_seq), 0) + 1 FROM case_events WHERE case_id = $1
  4. INSERT INTO case_events (...)
  (with conn: all inside the caller's transaction; the lock is released at commit/rollback)
```

**Why the lock exists.** Under Postgres's default isolation (READ COMMITTED), two writers on the same
case could both read `MAX = 41` and both try to insert 42; the second failed on the unique
`(case_id, event_seq)` constraint. This happened live when an abandoned goal sync and its retry ran at
once. The transaction-scoped advisory lock makes the read-then-insert one step per case, while
different cases never wait for each other.
`tests/integration/test_event_seq_concurrency.py` fires 25 concurrent writes on one case and checks
they get exactly 1..25.

**Why not a `SERIAL` column?** A sequence is one counter for the whole table: numbers wouldn't be per
case, and rolled-back transactions leave gaps. `SELECT … FOR UPDATE` on the case row would also work,
but it blocks unrelated updates to that row; `SERIALIZABLE` + retry would work but makes every writer
handle retries.

### 2. Evidence → claims → contradictions: a cost funnel

```
 text ─► ingest_evidence ─► extract_claims ─► find_contradicting_claims ─► detect_contradiction
         embed, dedupe,       LLM per text;     word overlap + negation      idempotency → scope gate →
         weight, event        CSV rows: no LLM  roots, NLI rerank, top 20    time gate → local NLI →
                                                                             LLM judge → insert + event
```

Each stage is cheaper than the next and discards what it safely can, so the expensive LLM judge only
sees real suspects.

- **Ingestion (`evidence.py`).** Text is embedded locally (`BAAI/bge-base-en-v1.5`, 768-d). If an
  existing item in the case has cosine similarity **> 0.95** (pgvector `<=>`), the new item joins its
  **duplicate cluster**; without embeddings it falls back to exact matching on normalised text. When
  hypothesis confidence is computed (`hypothesis.py`), each cluster counts as **one** source, so five
  copies of one alert are not five confirmations (`ENABLE_SOURCE_INDEPENDENCE`).
- **Quality and weights.** Each evidence type has a quality floor (MEASUREMENT 0.95, TOOL_RESULT 0.90,
  … HUMAN_ASSERTION 0.50, MODEL_INFERENCE 0.0), capped by the source type (a document *reporting* a
  measurement is not the measurement). ICE's own model inferences weigh **0.0**, so the system can
  never confirm its own guesses. An external LLM's analysis weighs at most **0.4**: a placeholder that
  `calibration.py` may only *lower*, by Bayesian shrinkage, once at least 20 resolved outcomes exist
  for that LLM (`ICE_LLM_WEIGHT_CALIBRATION`, `ICE_LLM_WEIGHT_MIN_SAMPLES`, `ICE_LLM_WEIGHT_MAX`).
  Confidence = sigmoid(support − contradiction). It is a score, **not** a calibrated probability.
- **Claims (`claim.py`).** The LLM splits evidence into atomic claims with scope and valid time
  (deterministic fallback without an LLM). Tables are not sent to the LLM: each CSV row becomes one
  MEASUREMENT claim, with the row's categorical columns as scope.
- **Candidates (`claim.find_contradicting_claims`).** Instead of comparing all pairs (50 claims = 1,225
  pairs), claims are scored by word overlap (Jaccard ≥ 0.15), where a negated word also adds its root
  ("unhealthy" → "healthy"). The top 20 are kept; the top 12 can be reranked with the local NLI model.
- **Judge (`contradiction.detect_contradiction`)**, cheapest check first:
  1. an existing contradiction on (A,B) or (B,A) is returned as is (no LLM call, no event);
  2. **scope gate**: different hosts or groups can't contradict;
  3. **time gate**: disjoint time ranges can't contradict ("healthy at 09:00", "unhealthy at 10:00");
  4. **local NLI pre-filter** (`cross-encoder/nli-deberta-v3-small`): P(contradiction) below
     `ICE_NLI_CONTRADICTION_MIN` (0.10) stops here with zero LLM calls;
  5. the **LLM judge** (deterministic antonym fallback when no provider answers); accepted at
     confidence ≥ 0.7;
  6. `INSERT … ON CONFLICT (case_id, claim_pair_key) DO NOTHING`. `claim_pair_key` is the same for
     (A,B) and (B,A), so racing workers produce one row and one event.

### 3. The autopilot: a learning scheduler (`case_engine/autopilot.py`)

Every mechanism above used to wait for someone to call it; real cases had evidence but zero claims.
The autopilot is a **blackboard system**: the case state is the blackboard, and **15 knowledge
sources** (`extract_claims`, `check_contradictions`, `induce_hypotheses`, `falsify_leading_hypothesis`,
`investigation_cycle`, `research_open_gap`, `consult_repointel`, …) each have a trigger saying *when*
they can help.

Each step:
1. **Gates.** `AUTONOMY_LEVEL` 0 = off; each knowledge source has a minimum level (1 reasoning,
   2 goals and web research, 3 read-only actions). Code changes are never applied by the autopilot.
2. **Budget.** At most `ICE_AUTOPILOT_LLM_BUDGET` (300) LLM calls per day.
3. **Candidates.** For each (case, knowledge source) whose trigger fires and that isn't *asleep* (it ran
   before, changed nothing, and the case hasn't changed since), draw θ from its Beta belief for that
   case type (**Thompson sampling**) and score `θ × staleness` (up to 3× for cases nobody visited).
4. Run the top candidate and measure what changed.
5. **Reward** `r = 1 − exp(−gain / (1 + LLM calls))`: progress per unit of cost, in 0..1. Resolutions
   weigh far more than volume (a resolved contradiction 2.5, an extracted claim 0.15), and cheap
   events are capped per step, so the scheduler can't learn to produce noise.
6. Update the belief (`a += r`, `b += 1 − r`). Mechanisms that only *propose* actions get **delayed
   credit** when those actions later produce evidence.
7. Save state atomically (`data/autopilot.json`) with a journal entry explaining the choice and its
   score factors.

### 4. Choosing and surviving LLM providers (`case_engine/llm.py`)

LiteLLM tries providers in a chain ordered by measured F1 (`benchmark/card_models.py`), with a local
Ollama model last. Each provider has **its own circuit breaker** (one dead key no longer blocks the
rest). Auth, billing or unknown-model errors **quarantine** a provider for an hour
(`ICE_LLM_PROVIDER_QUARANTINE`). On a rate limit ICE waits for the hinted reset, up to
`ICE_LLM_MAX_WAIT` (120 s), instead of silently dropping to a weaker model. Output is capped at
`ICE_LLM_MAX_TOKENS` (4096) and every call can be logged in the LLM ledger (`ENABLE_LLM_LEDGER`).

### 5. Routing searches (`case_engine/router.py`)

A SEARCH action goes either to the web or to the codebase (RepoIntel). Each route has 15 seed example
questions. The query is embedded locally, and each route scores the mean of its top-3 cosine
similarities. If the two routes are within `ROUTER_MIN_MARGIN` (0.015), the router abstains and a
keyword rule decides. When a routed search produces evidence, the query becomes a new example
(online k-nearest-neighbour learning, capped at 400 per route).

## What it can do

Each case has a type (`debug`, `research` or `explore`) that changes how the engine behaves.

### Keep an investigation's state
| Feature | Where | |
|---|---|---|
| **Evidence with provenance** | `evidence.py`, `provenance.py` | Documents, URLs, uploads, human notes and tool output. Every item records where it came from and what it was derived from (lineage). Evidence can be superseded but is never silently edited. |
| **Duplicates and independence** | `evidence.py` | Near-identical evidence (cosine ≥ 0.95, pgvector) is clustered, so five copies of one article count as one source. Model-generated evidence is weighted down. |
| **Claims and hypotheses** | `claim.py`, `hypothesis.py` | Claims are extracted from evidence and linked to hypotheses as support or contradiction. Hypotheses are versioned: a change creates a new version and the old one stays. |
| **Contradictions** | `contradiction.py`, `nli.py` | Detects claims that disagree. An NLI model can propose support/contradiction links for review. |
| **Information gaps and threads** | `information_gap.py`, `investigation_thread.py` | "What we don't know yet" is tracked explicitly, and unresolved lines of work persist across sessions. |
| **Evidence graph** | `evidence_graph.py` | Typed links between evidence, claims, hypotheses, gaps and decisions. |
| **Event timeline** | `case_events`, `timeline.py` | Every change is an event with a per-case sequence number; timelines show how beliefs changed. |
| **Replay and counterfactuals** | `replay.py` | Rebuild the case from its events, or ask "what would we believe without this evidence?" |
| **Case health** | `consistency.py`, `metrics.py` | "Is this case coherent?" (run before deciding), plus runtime case metrics. |

### Decide what to do next
| Feature | Where | |
|---|---|---|
| **Investigation cycle** | `cycle.py`, `next_best_action.py` | One pass looks at the case and proposes the next actions, ranked by expected information gain, each with its factor breakdown. |
| **Actions with approval** | `action.py` | 10 executors (search, RepoIntel lookup, inspect, …). Each records an outcome such as `EVIDENCE_PRODUCED` or `UNINFORMATIVE`, so nothing is marked done on empty results. The Autonomy Dial (`AUTONOMY_LEVEL` 0–10, default 0) decides what runs without approval. |
| **Hypothesis induction** | `induction.py` | Generate candidate explanations → diversify → critique → tournament. |
| **Falsification** | `falsification.py` | Looks for what would *disprove* the leading hypothesis and turns it into actions. Opt-in: `ENABLE_FALSIFICATION_LOOP=1`. |
| **Competing hypotheses** | `causal.py` | Causal edges (reviewed, never auto-accepted) and an ACH matrix (Analysis of Competing Hypotheses). |
| **Predictions** | `predictions.py` | Record a testable prediction *before* seeing the result; resolved predictions are scored with the Brier score. |
| **Curiosity** | `endogenous.py`, `workspace.py` | Surfaces what you've neglected: stale threads, evidence no claim uses, hypotheses stuck at ambiguous confidence. Also gives an attention view across the case. |
| **Decisions** | `decision.py` | Explicit decision rules per case type; decisions are recorded with their reasons. |
| **Questions that reach someone** | `questions.py` | Every open question enters a per-case delivery queue with the full §5.5 record (reason, evidence, assumption, consequence, recipient, expected value) and end-to-end attribution; answers and resolutions keep their own. The briefing carries the top questions with routing hints; dismissals feed the shared outcome ledger so unhelpful angles are not repeated. |
| **Pre-repo interviewer** | `collaboration.py` | `proactive_inquiry_probe` interviews a project's intent from the intent profile — before any repository exists — asks only what nothing already answers, ranks by expected value, and routes each question to the right recipient. |
| **Conversational entry** | `orchestrator.py` | One natural-language message ("login is slow since Tuesday") drives a whole pass: ingest, extract, cycle, summarise. |
| **Self-diagnosis** | `introspection.py`, `trajectory.py`, `diagnostics.py` | Analyses ICE's own event history: where an investigation first went wrong, and whether a forgotten fact was never stored, never retrieved, or retrieved but ignored. |

### Goals: the evolving project model
| Feature | Where | |
|---|---|---|
| **Typed goals** | `goals.py` | 13 kinds (goal, need, constraint, risk, decision, open question, milestone, …) with clarity levels 1–4, from a vague idea to a defined objective. |
| **Who said it** | `goals.py` | Each item records whether it came from the developer, was inferred by ICE, or was proposed by ICE. Only a user decision promotes an ICE inference to confirmed. |
| **Maturity ladder** | `goals.py` | `no_candidate` → `scaffolded` → `candidate` → `connected` → `tested` → `verified` → `runtime_observed`. Every step above `scaffolded` requires evidence ids, checked against RepoIntel's code graph. |
| **Revision and reconciliation** | `goals.py` | Goals are superseded, never deleted. Reconciliation compares intent with the code (aligned, accidental divergence, intentional evolution, …). |
| **Agent provenance** | `goals.py` | Who created a goal (user, ICE, or a named agent) is recorded separately from its epistemic category; an agent can never author a developer statement, machine proposals are born `exploring`, and only a user decision activates them (stamping `user_accepted_at`). Every creation path passes the same origin- and kind-specific critique policy. |

### Research and cross-domain discovery
| Feature | Where | |
|---|---|---|
| **Research mode** | `research.py` | Turns goals into research questions from several perspectives, tracks the ones evidence doesn't answer, and writes an outline that separates established, contested and interpreted findings. |
| **Web research** | `web_research.py` | Keyless web search (DuckDuckGo via `ddgs`) and page extraction, with LLM query planning and a relevance filter. Results become case evidence. |
| **Cross-domain discovery** | `discovery.py`, `fingerprint.py` | Restates the problem without domain words, finds relevant fields (OpenAlex census + LLM), and picks them with **Thompson sampling × a Determinantal Point Process**: relevant, but diverse. An **exploration lane** reserves a share of picks for distant fields (`ICE_DISCOVERY_EXPLORE_SHARE`); every pick is labelled, and your reuse/reject feedback trains the lane it came from. Papers are re-ranked by structural fingerprints ("what does it compute?") and turned into mechanism cards that must cite real sources. |
| **Mechanism lab** | `mechanism_lab.py` | A catalogue of borrowed mechanisms: origin field, original problem, principle, how it was adapted, and whether it was adopted or rejected. |
| **Research library** | `research-library/` | Your own library of papers turned into mechanism cards (formulas with page numbers, transfers, code sketches). Discovery searches it first. Nothing is downloaded without your approval. |
| **Automatic triggers** | `research.py`, `app/routes/repointel.py` | Two maturity checks without progress start discovery for that goal (at most once a day, `AUTONOMY_LEVEL ≥ 1`). A high-severity RepoIntel finding wakes the investigation cycle. |
| **Search routing** | `router.py` | A semantic router sends each search to the web or to the codebase, using its nearest example questions (local `bge-base` embeddings). It abstains on close calls and learns from searches that produced evidence. |

### Learn a codebase (guided understanding)
`code_understanding.py`, routes under `/api/v1/guide/`, MCP tools `ice_guide_*` and `ice_tutor_*`.
The aim is that a developer *understands* code instead of copy-pasting it:
- **Probe:** gauges what you already understand and spots misconceptions.
- **Plan:** builds a learning path through the codebase as a diagram, anchored to real symbols from RepoIntel.
- **Walkthrough:** one step at a time. Predict what happens, read *why* the code was written this way, then answer a check.
- **Diagrams:** components, request sequences, state machines, and "what breaks if this changes" (Mermaid).
- **Hint ladder:** six rungs, from "look here" to the full answer.
- **Verify before you paste:** asks targeted questions about AI-generated code before it goes into your files.
- **Notes and side questions:** ingests your design notes and decisions, and answers focused questions about a snippet.

Without an LLM it falls back to built-in Socratic questions, labelled as such.

### Codebase grounding (with RepoIntel)
| Feature | Where | |
|---|---|---|
| **Read-only code knowledge** | `repointel_client.py`, `app/mcp/repointel_bridge.py` | Reads RepoIntel's SQLite knowledge base read-only (call graph, findings, symbols, git hotspots) and calls its HTTP API when available. Keeps working when RepoIntel's server is down. |
| **Guarded file access** | `repointel_client.get_file_snippet` | Refuses path traversal, drive letters, UNC paths, symlink escapes and secret files, and caps reads at 2000 lines. |
| **Webhook** | `POST /api/v1/repointel/event` | High-severity findings and failed tests from RepoIntel become `TOOL_RESULT` evidence in the right case. |

### Use it
| Surface | |
|---|---|
| **REST API** | 150 routes (cases, evidence, claims, hypotheses, contradictions, gaps, actions, decisions, goals, questions, reasoning, replay, discovery, guide, RepoIntel). Docs at `/docs`. |
| **MCP server** | 103 tools over stdio for Claude Code, Cursor and similar. |
| **CLI** | `cli/cli.py`: case, evidence, claim, hypothesis, contradiction, gap, action, decision, investigate, replay, export (JSON, Markdown, trace, graph), goals, research, reasoning, benchmark. |
| **Streamlit UI** | Case overview, Ask ICE, Hypothesis board, Evidence graph, Goals board, Discovery lab, Decision debugger, Investigation trace. |
| **LLM fallback chain** | Several providers in turn via LiteLLM, then a local Ollama model, with a ledger of every LLM call (`ENABLE_LLM_LEDGER`). |

## Measured results

| What | Result | Source |
|---|---|---|
| Contradiction judge alone, 80 human-labelled MNLI pairs | precision **0.971** (33/34), recall **0.825**, F1 **0.892**; 38 of 40 non-contradictions skipped by the NLI pre-filter with **0** LLM calls | `benchmark/REPORT_CARD.md` (`card_contradiction_20261203T024727.json`) |
| Contradiction funnel end to end (5 cases, `ice_eval`) | LLM calls **57.6 → 15.8 per case (−72.6%)**; semantic false positives 3 → 1; planted contradictions found **2/5** | `benchmark/REPORT_CARD.md` (`card_pipeline_20261203T034513.json`) |
| Hypothesis induction (same runs) | true root cause ranked 1st in **4/5**, in the top 3 in **5/5** (independent Cohere judge) | same |
| Claim extraction (clean v3 prompt, no benchmark examples in prompts) | planted facts captured 10/10, root cause 5/5, 3.6 LLM calls per case | `benchmark/REPORT_CARD.md` |
| Investigative loop (`card_loop.py`) | 3/7 → **7/7** links pass after fixes; clean and misleading controls stayed clean | `benchmark/REPORT_CARD.md` |
| Cross-domain discovery, 8 problems with known cross-field answers | domain-locked research 0/8; discovery 1/8; discovery + structural ranking **3/8** | `benchmark/discovery_live.py`, `docs/HANDOFF.md` |
| Search routing on 16 held-out questions | semantic router **15/16**, keyword rules 9/16 | `benchmark/router_eval.py` |
| Cross-field paper retrieval (CPR-eval, 80 queries) | hybrid recall@10 **0.29** vs TF-IDF 0.28, bge 0.25, random 0.17 | `benchmark/results/cpr_eval_*.json` |
| Concurrent event writes | no duplicate sequence numbers under parallel writers | `tests/integration/test_event_seq_concurrency.py` |
| Diversity of suggested papers (339 real suggestions, top 12) | relevance-only ranking: **1** subfield (diversity 0.20); with the exploration lane: **12** subfields, 75% outside your usual ones (0.96) | `python -m library diversify` (research-library) |
| Unit tests | ICE 316 passing (3 skipped); serendipity engine 50; recommender 41 (4 skipped); research library 10 | `tests/` in each folder |

**Honest limits.**
- Cross-field paper retrieval is hard. The numbers above beat random, but they are far from solved.
- The end-to-end discovery benchmark (`discovery_live.py`) has only been run on single cases, and it
  hits free-API rate limits.
- The router's test set is small (16 questions).
- The exploration lane makes suggestions far more diverse, but the quality of distant picks is mixed:
  the structural match behind them (TF-IDF) is noisy. Better structural matching is the next step.
- The offline (no-LLM) benchmark path is a floor, not the quality path. Without any LLM, ICE finds
  0/5 planted contradictions and ranks the root cause first in 1/5 cases: LLM capacity is a quality
  issue, not only a speed issue.
- The contradiction judge is precise (0.971), but end-to-end recall is 2/5: the claim extractor
  sometimes paraphrases a conflict away before the judge sees it. Extraction is the bottleneck. The
  practice set is only 5 cases, and two of its planted contradictions are debatable.
- `ingest_evidence` inserts the evidence row and then emits its event in a **separate**
  transaction. A crash between the two could leave evidence without its event. Most other mutation
  paths pass their connection to `_emit_event`, so their change and event commit together.
- Confidence values are scores, not calibrated probabilities.
- The autopilot has been run through `scripts/autopilot_run.py` and FastAPI's TestClient, not yet as a
  long-running loop inside the live API. Several mechanisms (falsification, predictions, gaps, causal
  links, decomposition) have no quality benchmark yet.
- The 0.4 weight for external LLM analyses is a placeholder until enough resolved outcomes exist to
  calibrate it.
- Benchmarks run on a separate `ice_eval` database; the harnesses refuse other databases. A
  third-party benchmark run that put benchmark examples into prompts was withdrawn, and
  `tests/unit/test_benchmark_prompt_leakage.py` now fails if that happens again.

## Quick start

Requires Python 3.12+ and PostgreSQL with the pgvector extension. Docker is the easiest way to get
one.

```bash
cd ice
python -m venv .venv
# Windows: .venv\Scripts\activate      Linux/macOS: source .venv/bin/activate
pip install -e ".[dev]"

# database: start only the postgres service from docker-compose.yml
docker compose up -d postgres
export DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:5432/ice_cognitive
python scripts/apply_ice_migrations.py

# API (use 8001 if RepoIntel runs on 8000)
python -m uvicorn app.main:app --port 8001          # docs at http://127.0.0.1:8001/docs

# optional UI
API_BASE_URL=http://127.0.0.1:8001/api/v1 streamlit run ui/streamlit_app.py
```

ICE's API reads its settings from the environment, not from `.env`. `ice/.env.example` lists every
variable. Without a database, ICE still starts (readiness "degraded"). RepoIntel, guide and advice
routes keep working, and case reads fall back.

**Try a case from the CLI:**

```bash
python cli/cli.py case create "Login latency spike" "Find the cause of the p99 regression"
python cli/cli.py case list
python cli/cli.py goals add <case_id> "Keep p99 login latency under 200 ms" --kind need --clarity 3
python cli/cli.py research brief <case_id>
```

**MCP (Claude Code, Cursor):** run `python -m app.mcp.server` from `ice/`. See `mcp.example.json` for a
client config. The server is stdio-only.

| `ICE_MCP_MODE` | Tools exposed |
|---|---|
| `full` (default) | Every tool in `app/mcp/tools_registry.py` (103). The seven core tools are marked to load up front. |
| `compact` | The seven core tools (`ask_ice`, `get_case_summary`, `list_cases`, `ice_list_goals`, `ingest_evidence`, `ice_discover`, `decide`) plus `ice_find_tools` and `ice_call_tool`, which find and call any other tool in one hop. About 88% fewer schema tokens in the client's context. |

Because stdout carries the MCP protocol, the server never prints to it, and on Windows it reads stdin
in a thread (asyncio pipes fail on the Proactor event loop).

## Configuration

ICE reads its settings from the process environment once at start-up; it does not load `.env` by
itself. `ice/.env.example` documents every variable. To reuse another `.env` file's provider keys,
set `ICE_ENV_FILES` (see `ice/envfiles.py`). The ones you are most likely to touch:

| Variable | Default in `.env.example` | What it does |
|---|---|---|
| `DATABASE_URL` | `postgresql://…/ice_cognitive` | Postgres with pgvector. Use separate `ice_test` / `ice_eval` databases for tests and benchmarks |
| `DB_POOL_MIN`, `DB_POOL_MAX` | 1, 10 | asyncpg connection pool size |
| `AUTONOMY_LEVEL` | `0` | 0–10: what ICE may approve and execute without you; also gates the autopilot |
| `GEMINI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `COHERE_API_KEY`, … | empty | LLM providers for the LiteLLM chain |
| `LOCAL_LLM_FALLBACK`, `LOCAL_LLM_MODEL`, `OLLAMA_API_BASE` | `1`, `ollama_chat/qwen2.5:3b` | Local model tried last when it answers |
| `EMBEDDING_BACKEND`, `LOCAL_EMBEDDING_MODEL` | `local`, `BAAI/bge-base-en-v1.5` | Evidence embeddings (768-d). Never mix backends in one database; re-embed with `scripts/reembed_evidence.py` |
| `ENABLE_CONTRADICTIONS`, `ENABLE_SOURCE_INDEPENDENCE`, `ENABLE_REPLAY`, `ENABLE_LLM_LEDGER` | `true` | Core features; benchmarks switch them off to measure their effect |
| `ENABLE_FALSIFICATION_LOOP` | `false` | Opt-in falsification of the leading hypothesis |
| `ICE_NLI_CONTRADICTION_MIN` | 0.10 (code default) | NLI pre-filter threshold before the LLM judge |
| `ICE_AUTOPILOT`, `ICE_AUTOPILOT_INTERVAL`, `ICE_AUTOPILOT_LLM_BUDGET` | `1`, 45 s, 300/day | Autopilot on/off, step interval, daily LLM-call budget |
| `ICE_SEMANTIC_ROUTER`, `ROUTER_MIN_MARGIN` | `1`, 0.015 | Learned web-vs-codebase router and its abstain margin |
| `ICE_DISCOVERY_EXPLORE_SHARE`, `ICE_AUTO_DISCOVERY` | empty, `auto` | Share of discovery picks reserved for distant fields; automatic discovery triggers |
| `ICE_LLM_WEIGHT_CALIBRATION`, `ICE_LLM_WEIGHT_MAX` | `auto`, 0.4 | Calibration of external-LLM evidence weight (may only lower it) |
| `REPOINTEL_URL`, `REPOINTEL_DB`, `REPOINTEL_DIR` | `http://localhost:8000`, empty | Where RepoIntel's API and its SQLite knowledge base are |
| `ICE_MCP_MODE` | `full` | `compact` for nine MCP tools |
| `ICE_EXPERIMENTAL` | empty | Comma list of merged-but-untested behaviours to enable (`case_engine/experimental.py`) |

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| Readiness says "degraded" | No reachable Postgres at `DATABASE_URL`. RepoIntel, guide and advice routes still work; start the database and run `scripts/apply_ice_migrations.py` |
| `extension "vector" does not exist` | The Postgres server has no pgvector. Use the `pgvector/pgvector:pg16` image from `docker-compose.yml` |
| Every request to `localhost` is slow on Windows | `localhost` tries IPv6 `::1` first; a refused connect takes 6–8 s. Use `127.0.0.1` |
| Start-up takes 10–20 s on a slow network | LiteLLM fetches its cost map at import. Set `LITELLM_LOCAL_MODEL_COST_MAP=True` |
| LLM features fall back to deterministic answers | No provider key reached ICE (its API ignores `.env`). Export the keys or set `ICE_ENV_FILES` |
| Streamlit UI shows RepoIntel data or 404s | Its default `API_BASE_URL` is port 8000. Point it at ICE, e.g. `http://127.0.0.1:8001/api/v1` |
| MCP client says the server failed to connect | Something printed to stdout. Keep logging on stderr |

## Tests

```bash
cd ice
python -m pytest tests/unit -q                       # no database, no LLM
DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:5432/ice_test python -m pytest tests/integration -q
```

Use a separate `ice_test` database for integration tests, never your working database. Unit tests
stub LLM libraries and turn the semantic router off, so no model loads. The serendipity engine uses
`unittest`: `python -m unittest discover -s serendipity-engine/tests`.

## Running together with RepoIntel

| Direction | How | Safe when the other side is down? |
|---|---|---|
| RepoIntel → ICE | HTTP via RepoIntel's `IceClient` (circuit breaker + durable outbox) | Yes: writes are queued and replayed |
| ICE → RepoIntel | Read-only SQLite on RepoIntel's knowledge base, plus HTTP/MCP when available | Yes: SQLite works without RepoIntel's server |
| RepoIntel → ICE events | `POST /api/v1/repointel/event` webhook; high-severity findings become `TOOL_RESULT` evidence | Unknown case → no retry; DB down → 503, retried |

A contract test on the RepoIntel side checks that every ICE route it calls exists in ICE's OpenAPI
spec.

Details that matter when you change either side:
- **The SQLite link is read-only.** `RepoIntelClient` opens `repointel.db` with `mode=ro` and a busy
  timeout (`REPOINTEL_DB_TIMEOUT`, 5 s), so ICE physically cannot write it. RepoIntel's table and
  column names (`nodes`, `edges`, `findings`, `repositories`, …) are the shared contract: renaming one
  breaks ICE without any build error, so grep `repointel_client.py` before changing them.
- **The webhook's status codes drive RepoIntel's retries.** An unknown `case_id` returns an error
  with HTTP 200 (retrying can't fix it); a missing database returns 503, so RepoIntel's outbox retries
  later. Without a `case_id`, findings are only flagged, not stored.
- **`app/mcp/repointel_bridge.py`** tries RepoIntel's MCP server, then its REST API, then the SQLite
  file.
- **Fallbacks never invent state.** No fake ids or made-up confidence; fallback output is tagged
  (`offline_fallback`, `socratic_fallback`, `repointel_knowledge_base`) and never stored as evidence.

## Verified vs. Experimental Status (2026-12-08)

| Category | Scope | Latest Measured Result | Source / Command |
|---|---|---|---|
| **Offline unit & contract checks** | Core unit suite + bridge + stdio MCP | `59 passed, 1 skipped` (fast) + `30 passed` (contract) + `ICE(compact)=9, RepoIntel=22` MCP tools | `scripts/fast_check.ps1` |
| **Phase 1–6 DB integration** | Migrations `031`–`032`, temporal, replay, atlas/observer, homeostasis, personal layer | `34 passed` (`test_temporal_resolution`, `test_replay_roundtrip`, `test_atlas_observer`, `test_homeostasis_adaptive`, `test_personal_layer`) + `9 passed` (`test_atlas_observer.py`) | `pytest tests/integration/...` on `ice_eval` |
| **Safety & abstention** | `unknown_cards` on warm multi-case `ice_eval` | **`11/11` passed** (`0` failed) | `python -m benchmark.unknown_cards` |
| **Adversarial & empirical harness** | `AD1`–`AD10`, ablations, parameter sweeps | **`10/10` passed**; no destructive interference; closed-loop `nli_contradiction_min` (`2 -> 0`) & `observer_severity_floor` (`1 -> 0`) verified (`curiosity_max_per_run` flat) | `benchmark.adversarial_suite`, `ablation_matrix`, `param_sweeps` |
| **5-case E0 (practice set)** | `default "0"` opt-in toggles on `ice_eval` | `arm_a_model_alone`: `1.00 / 1.00`, `arm_b_plus_repointel`: `0.80 / 1.00`, `arm_c_full_ice`: **`1.00 / 1.00`** (`leading_delta: 0.0`) | `python -m benchmark.e0_head_to_head` (`e0_head_to_head_20261208T160830Z`) |
| **Live cross-service smoke & dogfood** | `:8000` + `:8001` (`ice_eval`, Phases 2–6 toggles `"1"`) | `dogfood_live.py`: **`19/19` steps OK**; `integration_smoke.py`: **`26/26` checks passed**, `0/600` errors, overall p95 **`1130.4 ms`** (`41.7 rps`) | `scripts/dogfood_live.py`, `scripts/integration_smoke.py` |

**Opt-in / Experimental (`"0"` by default):**
- `ICE_TEMPORAL_RESOLUTION`, `ICE_OBSERVER_AUTOPILOT`, `ICE_DYNAMIC_RAMP`, `ICE_HOMEOSTASIS_ENABLED`, `ICE_EPISTEMIC_OPPORTUNITIES`, `ICE_BRIEFING_MAP`, `ICE_ADAPTIVE_PARAMS_ENABLED`, `ICE_PERSONAL_LAYER`. Direct API routes and targeted integration tests exercise these modules directly, while default autopilot runs keep them opt-in until multi-case LLM A/B results prove net gain.

**Not yet proven:**
- Generality on **held-out cases** outside the 5 practice cases (`ice/benchmark/cases/*`).
- Live end-to-end **LLM quality A/B delta** of enabling Phases 2–6 toggles (`"1"` vs `"0"`).
- Full 5-case `benchmark.card_pipeline` re-run on the post-synthesis HEAD (last 5-case run was on pre-synthesis `b096309`: `5/5` induction top-1/top-3, `3/5` planted contradictions).

## Repository layout

```
ice/
  app/                 FastAPI app, routes, MCP server and tool registry
  case_engine/         control plane: all state changes and reasoning
  db/migrations/       PostgreSQL migrations (012a … 024)
  cli/                 command-line interface
  ui/                  Streamlit UI
  benchmark/           router_eval, cpr_eval, discovery_live, offline benchmark runner
  evalsuite/           separate dynamic evaluation package: property-based
                       invariants, metamorphic relations, generated scenarios
                       with planted ground truth, statistical baselines,
                       standards comparison (one command, gated report)
  serendipity-engine/  DPP + bandit diversity engine (stdlib + NumPy)
  tests/               unit (no DB) and integration (Postgres) tests
chatbot-recommender/   standalone diversity-first recommender (MMR, wildcards, anti-repetition)
research-library/      papers → mechanism cards, local search, acquisition queue (own CLI and MCP server)
```

**New to these ideas?** [`docs/learn/`](docs/learn/README.md) is a step-by-step course on how ICE and RepoIntel
work, from zero: search, parsing, reliability, transactions, provenance, bandits and DPPs, routing.

Further reading:
- [`ice/AGENTS.md`](ice/AGENTS.md): rules for changing the engine.
- [`ice/ALGORITHMS.md`](ice/ALGORITHMS.md): the algorithms.
- [`ice/INTEGRATION.md`](ice/INTEGRATION.md): integration with RepoIntel.
- [`ice/CHANGES.md`](ice/CHANGES.md): full change history.
- [`ice/README.md`](ice/README.md): detailed history of the improvement passes.

## License

[PolyForm Noncommercial License 1.0.0](LICENSE).

- **Free for noncommercial use:** personal projects, study, research, hobby use, and use by
  charities, educational institutions, public research organisations and government bodies.
- **Commercial use is not permitted** under this licence, including use inside a company or as part
  of a paid product or service. For a commercial licence, contact
  [3greenhornet](https://github.com/3greenhornet).
- If you share the software, include the licence terms and the `Required Notice` line from
  [LICENSE](LICENSE).

Versions published before this change (up to commit `0c3c7ab`) were released under the MIT
licence, and those copies remain available under MIT.
