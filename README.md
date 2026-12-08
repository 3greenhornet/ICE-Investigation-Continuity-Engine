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
![License](https://img.shields.io/badge/license-MIT-green)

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
- The offline (no-LLM) benchmark path is a floor, not the quality path.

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

**Tests:**

```bash
cd ice
python -m pytest tests/unit -q                       # no database, no LLM
DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:5432/ice_test python -m pytest tests/integration -q
```

Use a separate `ice_test` database for integration tests, never your working database.

## Running together with RepoIntel

| Direction | How | Safe when the other side is down? |
|---|---|---|
| RepoIntel → ICE | HTTP via RepoIntel's `IceClient` (circuit breaker + durable outbox) | Yes: writes are queued and replayed |
| ICE → RepoIntel | Read-only SQLite on RepoIntel's knowledge base, plus HTTP/MCP when available | Yes: SQLite works without RepoIntel's server |
| RepoIntel → ICE events | `POST /api/v1/repointel/event` webhook; high-severity findings become `TOOL_RESULT` evidence | Unknown case → no retry; DB down → 503, retried |

A contract test on the RepoIntel side checks that every ICE route it calls exists in ICE's OpenAPI
spec.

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

MIT, see [LICENSE](LICENSE).
