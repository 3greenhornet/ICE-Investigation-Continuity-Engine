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
![Tests](https://img.shields.io/badge/unit%20tests-316%20passing-brightgreen)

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
│ PROJECTION   FastAPI /api/v1 (135 routes) · CLI · Streamlit UI │  never owns truth
│              MCP server (91 tools, stdio)                      │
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

**Investigation loop** (`case_engine/cycle.py`, `next_best_action.py`, `action.py`)
- Each cycle looks at the case and proposes the next best actions, ranked by expected information
  gain. Actions are approved, executed, and recorded with an outcome (`EVIDENCE_PRODUCED`,
  `INFORMATIVE_NO_EVIDENCE`, …).
- Hypothesis induction (`induction.py`): generate → diversify → critique → tournament.
- Contradictions, timelines, causal edges and an ACH (Analysis of Competing Hypotheses) matrix.
- Counterfactual replay: "what would we believe without this piece of evidence?"

**Goals: the evolving project model** (`goals.py`)
- Goals, needs, constraints, risks, decisions… with clarity levels 1–4.
- Each goal records whether it came from the developer, was inferred by ICE, or was proposed by ICE.
  Only a user decision promotes an ICE inference to confirmed.
- Maturity ladder (`no_candidate` → … → `verified` → `runtime_observed`). Every step above
  `scaffolded` requires evidence ids; "a class exists" is not proof that a feature works.

**Research and cross-domain discovery** (`research.py`, `discovery.py`, `fingerprint.py`)
- Turns goals into research questions, seen from several fields.
- Finds fields with an OpenAlex census plus an LLM, then picks them with **Thompson sampling × a
  Determinantal Point Process (DPP)**: relevant fields, but diverse.
- An **exploration lane** deliberately reserves a share of picks for fields far from the home field
  (dial: `ICE_DISCOVERY_EXPLORE_SHARE`). Every pick is labelled `dpp` or `exploration`, and
  reuse/reject feedback trains the lane it came from.
- Papers are re-ranked by domain-stripped structural fingerprints ("what does it compute?") and turned
  into mechanism cards that must cite real sources.
- Searches a local research library first, and never downloads a paper without the user's approval.

**Search routing** (`router.py`)
- A semantic router sends each search either to the web or to the codebase (via RepoIntel). It
  classifies by the nearest example questions (local `bge-base` embeddings), abstains on close calls
  (falling back to keyword rules), and learns from searches that produced evidence.

**Codebase grounding** (`repointel_client.py`, `app/mcp/repointel_bridge.py`)
- Reads RepoIntel's SQLite knowledge base read-only (call graph, findings, symbols) and calls its HTTP
  API when available. ICE keeps working when RepoIntel's server is down.
- Code snippets are read through a guarded function that refuses path traversal, symlink escapes and
  secret files.

## Measured results

| What | Result | Source |
|---|---|---|
| Search routing on 16 held-out questions | semantic router **15/16**, keyword rules 9/16 | `benchmark/router_eval.py` |
| Cross-field paper retrieval (CPR-eval, 80 queries) | hybrid recall@10 **0.29** vs TF-IDF 0.28, bge 0.25, random 0.17 | `benchmark/results/cpr_eval_*.json` |
| Concurrent event writes | no duplicate sequence numbers under parallel writers | `tests/integration/test_event_seq_concurrency.py` |
| Unit tests | 316 passing, 3 skipped (no database or LLM needed) | `tests/unit/` |

**Honest limits.**
- Cross-field paper retrieval is hard. The numbers above beat random, but they are far from solved.
- The end-to-end discovery benchmark (`discovery_live.py`) has only been run on single cases, and it
  hits free-API rate limits.
- The router's test set is small (16 questions).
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

## Repository layout

```
ice/
  app/                 FastAPI app, routes, MCP server and tool registry
  case_engine/         control plane: all state changes and reasoning
  db/migrations/       PostgreSQL migrations (012a … 023)
  cli/                 command-line interface
  ui/                  Streamlit UI
  benchmark/           router_eval, cpr_eval, discovery_live, offline benchmark runner
  serendipity-engine/  DPP + bandit diversity engine (stdlib + NumPy)
  tests/               unit (no DB) and integration (Postgres) tests
chatbot-recommender/   standalone diversity-first recommender (MMR, wildcards, anti-repetition)
```

Further reading:
- [`ice/AGENTS.md`](ice/AGENTS.md): rules for changing the engine.
- [`ice/ALGORITHMS.md`](ice/ALGORITHMS.md): the algorithms.
- [`ice/INTEGRATION.md`](ice/INTEGRATION.md): integration with RepoIntel.
- [`ice/CHANGES.md`](ice/CHANGES.md): full change history.
- [`ice/README.md`](ice/README.md): detailed history of the improvement passes.

## Background

ICE began as a semantic inversion of an earlier cognitive-architecture project: the same memory,
attention and curiosity machinery, aimed at investigations instead of inner life. It does not simulate
consciousness, does not claim calibrated probabilities, and does not replace human judgement.
