> **Beginner note:** Do not start here if you are new to software development. First read [00_START_HERE_ZERO_TO_ICE.md](00_START_HERE_ZERO_TO_ICE.md). It explains the shopping-website example and basic words like latency, connection pool and cache in everyday language. This playbook is the next-stage reference once the ideas make sense. It is not a requirement to study every module.

# ICE in One Week: Interview & Live-Demo Playbook

**Repository:** `3greenhornet/ICE-Investigation-Continuity-Engine`  
**Scope:** ICE only. RepoIntel is covered only where ICE integrates with it.  
**Code review date:** 3 December 2026  
**Audience:** A developer preparing to explain and demonstrate this codebase without attempting to memorise every module.

> **Important honesty rule:** This guide describes what the checked-in code, tests and benchmark notes show. It does not prove who personally authored each change, that every runtime path is working in your environment, or that a synthetic incident happened in production. When discussing your personal contribution, describe only work you actually directed, reviewed, tested or can defend. The demo incident is synthetic.

---

# 0. The 60-second explanation

**Investigation Continuity Engine (ICE) is a backend for keeping an engineering investigation organised across multiple steps and sessions.** Instead of treating every question as a fresh chat, it stores evidence, extracts claims, tracks competing hypotheses, identifies contradictions and unanswered questions, recommends investigation actions, records decisions, and preserves an event history.

A useful example is a checkout service whose latency rises after a deployment. ICE can keep the incident reports, deployment notes, metrics and engineer observations together; compare explanations such as connection-pool exhaustion versus cache behaviour; expose what evidence is missing; and recommend a next investigation step.

The core value proposition is **continuity and traceability**, not “an LLM that always knows the root cause.”

## The mental model

Think of ICE as five connected stages:

1. **Capture:** store source material as evidence and preserve where it came from.
2. **Structure:** extract claims from the evidence and connect claims to hypotheses.
3. **Reason:** track competing hypotheses, evidence support, contradictions and uncertainty.
4. **Plan:** propose and rank the next useful investigation actions; require approval where appropriate.
5. **Remember:** persist state and a case event history so the investigation can be inspected and, for supported state, replayed.

`case_engine/` contains the investigation logic. FastAPI, the CLI and Streamlit are ways to use it; they should not own the investigation rules or write around the domain layer.

---

# 1. Architecture: learn this picture first

## 1.1 The main components

| Component | Main location | Job |
|---|---|---|
| HTTP API | `ice/app/` | FastAPI routes, validation, dependency wiring and error responses |
| Investigation domain | `ice/case_engine/` | Cases, evidence, claims, hypotheses, contradictions, actions, decisions and replay |
| Database | `ice/db/` and `ice/db/migrations/` | Async PostgreSQL connection pool, pgvector integration and schema migrations |
| Web UI | `ice/ui/` | Streamlit screens; calls the API rather than owning the case state |
| CLI | `ice/cli/` | Terminal commands for cases, evidence, investigation, replay, exports and benchmarks |
| MCP interface | `ice/app/mcp/` | Exposes ICE tools over the Model Context Protocol / JSON-RPC |
| Benchmark and tests | `ice/benchmark/`, `ice/tests/` | Synthetic cases, evaluation harnesses, unit and database integration tests |
| RepoIntel connection | `ice/case_engine/repointel_client.py`, `ice/app/routes/repointel.py`, `ice/case_engine/action.py` | Code search and code-understanding integration |

## 1.2 The four-plane design rules

The architectural guardrails are recorded in `ice/AGENTS.md`. Learn the intent rather than memorising the wording.

| Plane / layer | Responsibility | Example |
|---|---|---|
| Projection | Presents or transports requests; it should not own core case mutations | `app/`, `cli/`, `ui/` |
| Control / domain | Owns investigation behaviour and state-changing operations | `case_engine/` |
| State | Durable source of truth | PostgreSQL tables |
| Substrate | Reusable lower-level capabilities used by the system | `engine/`, `psyche/` and related legacy/support modules |

The key dependency direction is:

**UI / API / CLI → case_engine → database and supporting capabilities**

Not the reverse. The domain engine should not import FastAPI or Streamlit code. The Streamlit UI calls the HTTP API, and the API delegates to the engine.

The guardrails also say that state enters through the evidence ingestion boundary, and that mutations should emit case events. There is one documented deviation: proposed-edge accept/reject operations are logged at INFO level but do not emit case event rows because those event types are not in the allow-list.

### What is a bounded context?

In Domain-Driven Design, a bounded context is a boundary within which a domain model and its terminology have a consistent meaning. ICE's `case_engine/` is a useful **domain boundary**: it owns the investigation concepts and rules, while the API/UI are adapters around it.

Do not overstate this as a collection of independently deployed microservices. The inspected ICE implementation is a Python application with modular boundaries, not a set of separate bounded-context services communicating over a message bus.

## 1.3 End-to-end request flow

A typical API-driven investigation looks like this:

1. The user selects a case in Streamlit.
2. Streamlit's `ui/api_client.py` sends an HTTP request to the FastAPI service.
3. A route in `app/routes/` validates the request and calls a dependency/service or the relevant domain function.
4. `case_engine/` reads and updates case data in PostgreSQL.
5. Evidence and state changes emit events through `case_engine._emit_event`.
6. The API returns a response model; the UI refreshes its view from the API.

Key files:
- `ice/app/main.py` — app construction, lifespan, middleware and route mounting.
- `ice/app/deps.py` — thin service wrappers used by FastAPI dependency injection.
- `ice/app/routes/investigation.py` — investigation endpoint.
- `ice/case_engine/cycle.py` — shared investigation-cycle implementation.
- `ice/db/connection.py` — async database pool.
- `ice/ui/api_client.py` — HTTP client used by Streamlit.

---

# 2. The seven core concepts

You do not need every algorithm. You do need to explain these concepts in plain language.

## 2.1 Case

A **case** is the container for one investigation. It has a title, an objective, status, case type, decision threshold and budgets. The case type affects how the decision logic behaves:

- `debug`: engineering/debug investigation; uses the confidence ladder.
- `research`: uses contradictions, gaps and synthesis readiness.
- `explore`: the current decision branch is deliberately a stub that returns INVESTIGATE.

The case type is a database field, not just a UI label.

Code: `case_engine/case.py`, `case_engine/decision.py`, `app/routes/cases.py`.

## 2.2 Evidence and source provenance

**Evidence** is a recorded item relevant to a case: a report, metric, log, observation, document, URL, tool output or external model analysis.

A **source** describes where that evidence came from. ICE stores source type, URI, hash, lineage and source-quality attributes. Evidence references its source and can retain metadata, time boundaries, quality score and duplicate-cluster information.

Why separate them? One source can produce multiple evidence items, and several pieces of evidence can share the same lineage. Without provenance it becomes difficult to tell whether two reports are independent confirmations or simply copied from the same original report.

In `case_engine/evidence.py`:
- Evidence type can be classified from content patterns.
- An embedding is attempted on a best-effort basis.
- Near-duplicate detection uses embedding similarity when vectors are available (the code's current call uses a 0.95 threshold).
- If embeddings are unavailable, exact normalised-content matching can still catch exact duplicates; semantic near-duplicate detection is then unavailable.
- Quality is influenced by the source and evidence type. It is a heuristic, not a ground-truth reliability measurement.
- The code includes a separate credibility assessment with axes such as evidence kind, source reliability, observation quality, independence and relevance.

**Interview wording:** “I separate what a record says from where it came from and how independent it is. That makes provenance and duplicate handling explicit rather than counting repeated copies as independent support.”

## 2.3 Claims

A **claim** is a structured statement extracted from evidence. Example:

- Evidence: “The pool was saturated after deployment v42.”
- Claim: “The connection pool saturated after v42.”

The claim can be connected to its supporting evidence. Claims make it easier to compare individual statements across documents instead of reasoning only over large unstructured text blocks.

In `case_engine/claim.py`:
- LLM-backed extraction is used when available.
- When the LLM provider is unavailable, a deterministic sentence-based fallback is available.
- CSV-like evidence can be parsed row-by-row into measurement claims with categorical scope and timestamps.
- Optional NLI classification can propose claim-to-hypothesis edges. Proposed edges remain pending; they are not automatically committed to the evidence graph.

## 2.4 Hypotheses and confidence

A **hypothesis** is a possible explanation, not a proven fact. ICE supports multiple competing hypotheses and versions.

The engine recomputes hypothesis confidence based on evidence relationships and other factors. The investigation cycle can detect changes and advance a hypothesis through lifecycle states.

Critical caveat from `ice/AGENTS.md`: **confidence must not be described as calibrated probability.** Treat it as an internal planning belief / heuristic score unless a calibration study establishes otherwise.

Example hypotheses:
- H1: connection-pool configuration caused the latency regression.
- H2: cache TTL changes caused the regression.
- H3: regional infrastructure caused the regression.

A confidence score of 0.8 does not mean “there is a scientifically calibrated 80% chance this is true.”

## 2.5 Contradictions

Two statements that sound different are not necessarily contradictory. They may refer to different systems, customers, regions, configurations or time windows.

In `case_engine/contradiction.py`, ICE checks:
1. Scope compatibility.
2. Temporal compatibility.
3. The semantic/logical relationship, using an LLM when available.
4. A conservative deterministic fallback for selected opposite-word cues when the LLM is unavailable.

The classifier can distinguish a genuine contradiction from refinement, scope mismatch, temporal mismatch or unrelated claims.

**Why the scope/time checks matter:** “Cache hit rate dropped during deployment” and “cache hit rate was 95% after rollback” can both be true. Comparing them without time context would create a false contradiction.

## 2.6 Investigation actions and next-best action

An **action** is a proposed next step: retrieve a missing metric, compare claims, inspect code, run a test, search a source, find counterevidence, ask a human or revisit a hypothesis.

ICE separates proposing, approving and executing actions. The action executor interface returns a structured result rather than treating any empty return as success.

The execution outcomes include:
- `EVIDENCE_PRODUCED`
- `INFORMATIVE_NO_EVIDENCE`
- `UNINFORMATIVE`
- `UNSUPPORTED`

That distinction matters. If a requested action has no real executor, ICE should not quietly mark it as a useful completed action.

### The priority formula you should know

The implemented score in `case_engine/next_best_action.py` is conceptually:

```
priority =
  clamp(
    (information_gain × decision_impact × (1 + falsification_value))
      / (1 + cost)
    + source_diversity_bonus
    + investigation_thread_debt_bonus
    - redundancy_penalty
    - risk,
    0, 1
  )
```

The result also includes a factor breakdown. The code intentionally avoids “silent scoring.”

Be careful with the term **expected information gain (EIG)**:
- The code has a proper action-conditioned EIG path when explicit predicted outcome models are attached.
- It also has an uncertainty-priority heuristic based on the current hypothesis distribution.
- The module explicitly distinguishes the heuristic from true action-conditioned EIG. Do not say every action score is a formal Bayesian EIG calculation.

## 2.7 Decision

ICE's debug-mode decision ladder chooses among:
- `ACT`: sufficient leading-hypothesis confidence and no decision-critical contradiction.
- `INVESTIGATE`: more work is justified or a critical contradiction remains.
- `ABSTAIN`: there is no useful next step or the case does not justify acting.

In the debug branch, the default required confidence is 0.85. The code also checks whether hypotheses and actionable steps exist, and whether the best action is worth pursuing.

Research mode uses a different completeness-oriented decision ladder. Explore mode currently always returns INVESTIGATE (documented limitation).

Code: `case_engine/decision.py`.

---

# 3. The most important file: the investigation cycle

Study `ice/case_engine/cycle.py` before any other large engine module.

The shared function is:

```python
run_investigation_cycle(
    case_id,
    enable_next_best_action=True,
    enable_falsification=False,
    enable_auto_execute=False,
    enable_induction=False,
    enable_workspace=False,
)
```

It runs the main investigation pass. In plain language, the sequence is:

1. Check that the case exists.
2. Snapshot the latest event sequence and current hypothesis values.
3. Recompute hypothesis confidence for the case.
4. Update hypothesis lifecycle states.
5. Optionally generate new hypotheses through induction.
6. Optionally run a workspace/attention pass.
7. Optionally run falsification against the strongest hypothesis.
8. Generate candidate actions when enabled.
9. Make a case decision.
10. Gather the updated hypotheses, active contradictions and unresolved gaps.
11. Select a recommended next action.
12. Optionally approve and execute the top action only when the caller opted in.
13. Count events created after the starting event sequence.
14. Return a structured result containing the decision, changes, recommended action, event count and latency.

The API route `POST /api/v1/cases/{case_id}/investigate` calls this cycle. The CLI's `investigate run` delegates to the same core function. That shared implementation avoids maintaining two different investigation algorithms.

**Important defaults:** Auto-execution, falsification, induction and workspace are not all automatically enabled by the ordinary investigate endpoint. The route passes flags from the request; the default values are conservative. The reasoning endpoint exposes additional opt-in flags.

### What if the cycle is removed?

The system would still have individual operations such as ingesting evidence or creating a hypothesis, but there would no longer be one shared workflow that coordinates recomputation, lifecycle changes, action generation, decision-making and result reporting. API and CLI could drift into different sequences if each implemented the process independently.

---

# 4. Persistence, events, replay and reliability

This is a strong interview topic because it explains how ICE maintains continuity.

## 4.1 PostgreSQL and pgvector

PostgreSQL stores durable case state. The schema includes relational records for cases, sources, evidence, claims, hypotheses, actions, decisions and related structures.

The project also uses pgvector:
- A text embedding is a numeric representation of text meaning.
- Similarity between vectors can help find semantically similar content.
- pgvector lets vector data live alongside relational case data.

Do not say every search is vector-only. ICE also has other retrieval and deterministic paths.

The database connection is managed by an asyncpg connection pool in `ice/db/connection.py`. Pool size is configurable.

## 4.2 What is an event log?

A case event is a record that something happened: evidence was ingested, a claim was extracted, a hypothesis changed, an action was approved, or a decision was made.

Migration `014_case_events.sql` creates an append-style `case_events` table with:
- event ID
- case ID
- event type
- per-case event sequence
- conversation turn (optional)
- timestamp
- JSON payload

The pair `(case_id, event_seq)` is unique.

The event writer `case_engine._emit_event` allocates sequence numbers under a PostgreSQL transaction-scoped advisory lock. This protects sequence allocation when concurrent operations write events for the same case.

## 4.3 Is this event sourcing?

The code has **event-log and replay capabilities**, but do not describe the whole application as pure event sourcing.

Why the distinction?
- The application persists current relational state in normal tables.
- It also records case events.
- `case_engine/replay.py` reconstructs supported portions of case state from those events.
- The replay implementation handles key event families (evidence, claims, hypotheses, contradictions, gaps, actions, decisions, threads and inductions), but not every possible domain table or event.

A good phrasing is: “ICE maintains a per-case event history and uses it for traceability and replay of supported investigation state.” Avoid “the entire database is rebuilt exclusively from events.”

## 4.4 Is there an outbox pattern?

**Do not claim ICE implements a transactional outbox.** In the inspected source tree I found the `case_events` log and its writer, but not a dedicated outbox table plus dispatcher/relay.

An outbox is a specific reliability pattern: an application stores its database change and a message-to-publish in the same transaction, then a separate publisher reliably delivers that message to another system. An event log is not automatically an outbox.

ICE's event writer can participate in a caller-owned transaction when a connection is supplied. Other code paths write the domain row and call the event writer separately. That is another reason not to claim every state mutation and event is globally atomic without checking the specific function.

## 4.5 Replay and counterfactuals

Replay reads case events in sequence and rebuilds the supported state. ICE also has a counterfactual API that can replay while excluding a selected evidence item and estimate how that evidence influenced the leading hypothesis.

In plain English, this supports questions such as:

- “What did the case look like after these recorded events?”
- “Would the leading hypothesis have been different without this evidence item?”

This is an analysis aid, not proof of causality in the scientific sense.

Key files:
- `ice/case_engine/__init__.py` — `_emit_event`
- `ice/db/migrations/014_case_events.sql` — event schema
- `ice/case_engine/replay.py` — event reconstruction and counterfactual logic
- `ice/app/routes/replay.py` — HTTP event and replay routes

---

# 5. API and programming fundamentals you may be asked

Learn these simple explanations. You do not need to memorise textbook definitions.

| Term | Interview-ready explanation | Where it appears in ICE |
|---|---|---|
| HTTP | The request/response protocol clients use to communicate with a server. | Streamlit calls the API over HTTP. |
| API | A defined interface that lets another program use functionality without knowing its internals. | ICE exposes case, evidence and investigation endpoints. |
| REST | A common API style using HTTP methods and resource-oriented URLs. | `GET /cases`, `POST /cases`, `POST /cases/{id}/investigate`. |
| JSON | A text format for structured data exchanged between services. | API request and response bodies; JSONB database payloads. |
| FastAPI | A Python framework for defining HTTP endpoints, validating data and generating API documentation. | `ice/app/main.py`, `ice/app/routes/`. |
| Uvicorn | An ASGI server that runs the FastAPI application. | Docker API command. |
| Pydantic | A Python library for validating and serialising structured data. | Request and response schemas in `app/schemas.py`. |
| Dependency injection | A route declares what service it needs; the framework supplies it. This reduces direct coupling. | `Depends(...)` and `app/deps.py`. |
| PostgreSQL | A relational database used to persist structured state and enforce constraints. | Cases, evidence, claims, actions and event records. |
| pgvector | A PostgreSQL extension for storing and comparing embedding vectors. | Evidence embeddings and similarity operations. |
| Embedding | A list of numbers representing semantic features of text, allowing similarity comparison. | Evidence deduplication and retrieval paths. |
| LLM | A language model used for tasks such as claim extraction or semantic classification. | `case_engine/llm.py`, `claim.py`, `contradiction.py`. |
| Async / await | Lets Python pause while waiting for I/O, such as a database or network call, so the event loop can serve other work. | Async FastAPI routes, asyncpg and HTTPX calls. |
| Connection pool | A reusable set of database connections, avoiding the cost of opening a new connection for every query. | `db/connection.py`. |
| Migration | A versioned SQL change that evolves the database schema. | `db/migrations/*.sql`. |
| Circuit breaker | Stops repeatedly calling a provider that is failing, allowing it time to recover and protecting the rest of the system. | Per-provider logic in `case_engine/llm.py`. |
| Idempotency | Repeating an operation does not create an unintended second effect. | Several action and contradiction paths aim for idempotent behaviour; inspect the specific operation before claiming universal idempotency. |
| Provenance | The record of where a piece of information came from and how it was derived. | Sources, lineage, evidence metadata and evidence chains. |
| NLI | Natural Language Inference: classifying whether one statement supports, contradicts or is neutral toward another. | Optional claim-to-hypothesis edge proposals. |
| MCP | Model Context Protocol, a way to expose tools to compatible AI clients. | `ice/app/mcp/server.py` and `tools_registry.py`. |

## Why async?

Database access, HTTP calls and model calls spend time waiting. With async functions, the server can yield control while waiting rather than blocking the whole worker thread for the duration.

Do not say “async makes CPU-heavy Python code automatically faster.” It mainly helps concurrent I/O-bound workloads. CPU-intensive parsing or model inference may still need a thread/process or an external service.

## Why FastAPI + Streamlit?

- FastAPI provides a structured HTTP interface with typed request/response validation.
- Streamlit provides a quick Python-based UI for case selection, evidence, hypotheses, graphs and traces.
- The separation means the same investigation engine can be driven by the UI, CLI, API or MCP tools.

## What is MCP / JSON-RPC?

ICE has an MCP server that communicates over standard input/output and handles JSON-RPC requests such as tool listing and tool calls. The registry exposes functions such as `ask_ice`. This is different from the Streamlit HTTP path.

---

# 6. Hero features worth showcasing

Select three or four. Do not try to present the entire repository.

## Feature A — Persistent investigation rather than one-shot chat

**Problem:** a conversational assistant can lose the working state between sessions or mix evidence, assumptions and conclusions.

**Implementation visible in code:** structured case entities and a relational persistence layer; evidence, claims, hypotheses, actions, decisions and case events have their own records.

**Why it matters:** another session can inspect the same case rather than reconstructing the entire investigation from chat history.

## Feature B — Evidence quality, duplicates and provenance

**Problem:** duplicated reports can look like independent confirmation, and a statement without source context is difficult to audit.

**Implementation:** source records, lineage, duplicate clusters, type-aware evidence quality heuristics, best-effort embeddings and an exact-normalised-text fallback.

**Trade-off:** semantic near-duplicate matching depends on embeddings being available. The fallback is narrower.

## Feature C — Avoiding false contradictions

**Problem:** two statements may differ because they refer to different times or scopes, not because one is false.

**Implementation:** scope and time compatibility checks run before semantic classification in `contradiction.py`.

**Explain it with:** cache hit-rate behaviour during deployment versus after rollback.

## Feature D — Explainable next-action prioritisation

**Problem:** a list of possible investigation steps is not enough; the engineer needs to know which one is worth doing next.

**Implementation:** `next_best_action.py` calculates a priority and returns its factor breakdown: information gain, decision impact, falsification value, cost, source diversity, thread debt, redundancy and risk.

**Why it matters:** recommendations can be inspected rather than treated as a mysterious model answer.

## Feature E — Action approval and honest execution outcomes

**Problem:** a system must not claim that an action succeeded just because a function returned an empty list.

**Implementation:** action lifecycle states, approval, an executor protocol and explicit result outcomes, including `UNSUPPORTED`.

**Why it matters:** the action lifecycle distinguishes a proposal from an approval and a meaningful execution result.

## Feature F — Event trace and replay

**Problem:** without a record of state changes, debugging why an investigation reached a decision becomes difficult.

**Implementation:** `case_events`, event sequence allocation and replay/counterfactual functions.

**Why it matters:** the trace helps explain what changed, and replay supports inspecting the effect of recorded evidence.

---

# 7. The demo: use the scenario already in the repository

## 7.1 The synthetic scenario

The canonical loader is `ice/scripts/load_demo_case.py`. It seeds three example cases:

1. **Debug:** Checkout latency regression.
2. **Research:** Cognitive architecture survey.
3. **Explore:** External-LLM analysis ingestion example.

For the main showcase, choose the **debug** case.

The fixture describes:
- Checkout p95 latency moving from roughly 240 ms to 890 ms after deployment v42.
- The deployment reduced the configured connection-pool maximum from 100 to 20.
- The cache TTL also changed from 300 seconds to 60 seconds.
- An engineer observation describes connection-pool saturation and queued requests.
- The data includes cache metrics, a duplicate incident report, competing hypotheses, a gap about pool utilisation, and an investigation thread.

The intended answer key identifies connection-pool exhaustion as the root cause. This is synthetic data in the repository; do not present it as a real production incident.

## 7.2 Recommended live demo sequence

Aim for 5–7 minutes. Keep the story focused.

| Time | Screen / action | What to say |
|---|---|---|
| 0:00–0:40 | Introduce the case in Case Overview | “This is a seeded engineering incident. The goal is to show how ICE preserves and advances an investigation.” |
| 0:40–1:30 | Evidence view | “These are the inputs: incident report, deployment notes, engineer observation and metrics. ICE records evidence with source information.” |
| 1:30–2:30 | Hypothesis Board / Evidence Graph | “Rather than collapsing everything into one answer, it keeps multiple explanations and relationships visible.” |
| 2:30–3:30 | Run Investigation in Case Overview | “The API delegates to the shared investigation cycle: recompute, update lifecycle, generate actions, decide and recommend.” |
| 3:30–4:30 | Gap / contradiction / next action | “The unresolved question is what would distinguish the competing explanations. The next action is a proposal, not proof.” |
| 4:30–5:30 | Investigation Trace | “The event sequence gives us a record of what changed and when.” |
| 5:30–6:30 | Decision Debugger | “We can inspect the decision rationale, confidence and factor breakdown instead of trusting a black-box sentence.” |
| 6:30–7:00 | Close | “The product is about continuity, structured reasoning artefacts and a traceable next step.” |

**Important:** the leading hypothesis can vary with current model/provider behaviour and confidence recomputation. The benchmark spot-check dated 2 December 2026 even records the latency case where the top hypothesis was the cache-TTL explanation rather than the intended connection-pool root cause. Do not promise the correct root cause will always rank first. Demonstrate the investigation workflow, inspect the evidence and discuss remaining uncertainty.

## 7.3 Demo setup

Run from the `ice/` directory.

1. Ensure Docker and Docker Compose are available.
2. Copy `.env.example` to `.env`. Keep real API keys in the local `.env` only; never commit them.
3. Configure `DATABASE_URL` as needed. Docker Compose overrides the API container's URL to use the `postgres` service name.
4. For a controlled presentation, set these values explicitly in `.env`:

```env
AUTONOMY_LEVEL=0
ICE_AUTOPILOT=0
ENABLE_NEXT_BEST_EVIDENCE=true
ENABLE_FALSIFICATION_LOOP=false
ICE_WEB_RESEARCH=0
```

This keeps background autopilot and automatic approvals out of the demo, enables the next-action scorer, and avoids unrelated web calls. The standard investigate API call does not opt into auto-execution by default.

5. Start the stack:

```bash
docker compose up -d --build
docker compose ps
```

6. Check liveness and readiness:

```bash
curl http://localhost:8000/api/v1/health
curl http://localhost:8000/api/v1/health/ready
```

The readiness response reports database and LLM availability separately. The process can be alive while readiness is degraded if the DB or model chain is unavailable.

7. Load the sample cases once:

```bash
docker compose exec api python scripts/load_demo_case.py
```

The loader prints three case IDs. Keep the debug case ID. It creates new cases when run again, so do not repeatedly run it against the same demo database unless you want duplicate demo cases.

8. Open:
- Streamlit: http://localhost:8501
- FastAPI docs: http://localhost:8000/docs

Choose the Checkout latency regression case in the sidebar.

### Demo caveats to test before recording

- The Streamlit Case Overview's **Run Investigation** button calls the standard investigate endpoint and is the safest primary path to rehearse.
- The Ask ICE Streamlit screen's API client currently calls `POST /cases/{case_id}/ask`. In the `app/main.py` router list reviewed for this guide, no HTTP router mounting that path was found. An MCP tool named `ask_ice` does exist in `app/mcp/tools_registry.py` and calls the conversational orchestrator. Treat the Streamlit Ask ICE panel as **unverified / possibly mismatched** until you test it in the running app. Do not make it the centrepiece of a recorded demo until fixed or verified.
- The loader requires a working PostgreSQL database. Claim extraction has a deterministic fallback when no LLM provider is available, but model-backed extraction and reasoning can differ across providers.
- A complete live test has not been run as part of this code review. Run the commands on your machine and capture your own evidence before saying the demo works end-to-end.

---

# 8. Interview questions and grounded answers

Use these as practice answers, not as lines to memorise blindly.

## Q1. What problem does ICE solve?

It gives an engineering investigation persistent structure. It keeps evidence, claims, competing hypotheses, contradictions, gaps, actions, decisions and a trace together, so progress does not live only in a transient chat response.

## Q2. Is ICE just RAG?

No. Retrieval can help find relevant evidence, but ICE's core workflow is broader: it models a case, extracts claims, tracks hypotheses and their versions, evaluates contradictions, creates action proposals, records decisions and preserves a case event history. RAG is one supporting capability, not the entire product.

## Q3. Walk me through one request.

A client sends an HTTP request to a FastAPI route. The route validates the input and delegates to the domain engine. The engine loads the case, runs the relevant operations, persists changes in PostgreSQL, emits case events and returns a structured result. The API serialises that result and the UI renders it.

## Q4. Why keep the domain logic out of the routes?

Routes should deal with HTTP concerns: request parsing, validation, status codes and response shapes. The engine should own investigation rules. That lets the same cycle be reused by the API and CLI and makes business logic easier to test without starting a web server.

## Q5. What is the difference between evidence and a claim?

Evidence is the recorded source material. A claim is a structured proposition extracted from that material. One document can contain many claims; each claim should remain traceable to supporting evidence.

## Q6. Why track source lineage and duplicates?

Two copied reports should not be treated as two independent confirmations. Source lineage and duplicate clusters help distinguish repeated material from genuinely independent observations.

## Q7. Why are scope and time checked before declaring a contradiction?

Because claims that apply to different populations, systems or time windows can both be true. Those checks reduce semantic false positives before an LLM judge is called.

## Q8. What happens if the LLM provider is down?

Some paths have deterministic fallbacks. For example, claim extraction can fall back to sentence-based extraction; contradiction handling has a limited antonym-cue fallback. Other capabilities are reduced. It would be inaccurate to say the system has identical quality without an LLM.

## Q9. Why use async Python?

The server spends much of its time waiting for PostgreSQL, HTTP requests and LLM providers. Async/await allows the event loop to serve other I/O work while one request is waiting. It does not automatically make CPU-heavy work faster.

## Q10. Why use a connection pool?

Creating a database connection for every query is expensive. A pool reuses connections and bounds the number of concurrent database sessions.

## Q11. What is a case event?

A durable record of a case state change or important occurrence, stored with an event type, timestamp, payload and per-case sequence number. It helps trace the investigation.

## Q12. How do you avoid event sequence collisions?

The event writer uses a transaction-scoped PostgreSQL advisory lock per case before allocating the next event sequence, and the table has a unique constraint on `(case_id, event_seq)`.

## Q13. Is it fully event-sourced?

I would describe it as relational state plus an append-style case event log and replay support for selected state. The current code persists normal domain tables, and replay handles supported event types rather than reconstructing every table in the application.

## Q14. Does ICE implement the outbox pattern?

I did not find a dedicated outbox table and relay in the inspected code. There is a case event log, which is related but not the same thing. I would not claim a transactional outbox without implementing and testing one.

## Q15. How are investigation actions ranked?

The scorer combines expected information gain (or a fallback uncertainty heuristic), decision impact, falsification value, cost, source diversity, investigation-thread debt, redundancy and risk. It returns a factor breakdown so the score can be inspected.

## Q16. Is confidence the same as probability?

No. The project guardrails explicitly say confidence is not calibrated. It is a planning belief/heuristic used for ranking and decision thresholds, not a statistically calibrated probability.

## Q17. Why separate proposing, approving and executing an action?

A recommendation is not permission to act. The lifecycle keeps a human approval point and allows the system to record whether execution produced evidence, was informative without evidence, was uninformative or unsupported.

## Q18. What would happen if the event log were removed?

The system would lose much of its case-level audit trail and its event-based replay/trace capability. The relational tables could still contain current state, but it would be harder to reconstruct how the case got there.

## Q19. What would happen if embeddings were unavailable?

Embedding-based semantic deduplication and vector similarity capabilities would be reduced. The evidence ingestion code still attempts exact normalised-text duplicate matching, so exact duplicates can still be grouped.

## Q20. Why use PostgreSQL rather than keep everything in memory?

The case needs durable state across sessions and process restarts, multiple related entities, constraints, transactions and concurrent access. PostgreSQL provides those. pgvector adds vector storage and similarity operations in the same database.

## Q21. What is tested?

The repository contains unit tests, database integration tests, evaluation tests and benchmark harnesses. Some integration tests require a real PostgreSQL database. The reasoning-loop integration suite deliberately tests deterministic/offline paths with no LLM provider. Do not claim that every test is currently green unless you have run the current suite and saved the output.

## Q22. What are the current limitations?

The evaluation set is small. The benchmark report card records uneven end-to-end contradiction recall, and several mechanisms are marked not yet measured. Model availability affects quality. The explore decision branch is documented as a stub. Some proposed mechanisms and optional integrations should be presented as experimental until tested in the target environment. The Ask ICE Streamlit route mismatch also needs a live check.

## Q23. Why integrate RepoIntel?

ICE handles the investigation state and reasoning workflow; RepoIntel provides codebase intelligence such as symbol search, callers and code structure. In ICE, code context can be gathered read-only through the RepoIntel client, and action execution can route code-related actions to RepoIntel.

## Q24. What would you improve next?

A defensible answer is to prioritise runtime verification and measurable quality: fix/verify the Ask ICE UI route, add more labelled benchmark cases, improve contradiction recall, verify action executors against real environments, and make event/state consistency guarantees explicit for every mutation path.

---

# 9. Known limitations and what not to claim

This section is as important as the feature list.

1. **Do not claim production use.** The benchmark cases are synthetic engineering scenarios.
2. **Do not claim perfect root-cause detection.** The 2 December 2026 benchmark spot-check records a miss in the checkout-latency case.
3. **Do not claim calibrated probabilities.** Hypothesis confidence is explicitly not calibrated.
4. **Do not call the event log a complete outbox.** No dedicated outbox relay was found in the inspected tree.
5. **Do not claim pure event sourcing for all state.** Replay reconstructs supported parts of state.
6. **Do not claim LLM-free parity.** Deterministic fallback paths exist, but quality can be lower when providers are unavailable.
7. **Do not claim every action type always produces a real external effect.** The structured outcome types explicitly include unsupported and uninformative outcomes.
8. **Do not quote old verification counts as current test results.** The repository contains an older 24 January 2026 verification note with sandbox-only results. It is historical context, not proof of the current main branch.
9. **Do not call the checkout scenario a real incident.** It is a deliberately seeded sample.
10. **Do not attribute every file or algorithm to yourself unless you can explain your actual role and decisions.** Be prepared to distinguish work you authored, work you directed, work you reviewed and work inherited from prior iterations.

## A few measurements in the latest checked-in report card

The repository's `ice/benchmark/REPORT_CARD.md`, dated 2 December 2026, reports:
- Claim extraction captured planted facts 10/10 and the intended root cause 5/5 across five benchmark cases.
- Hypothesis induction placed the intended root cause in the top three in 5/5 and at rank one in 4/5.
- A standalone contradiction judge scored precision 0.971, recall 0.825 and F1 0.892 on 80 labelled pairs.
- End-to-end contradiction detection found planted contradictions in 2/5 benchmark cases, with one reported false positive across the five.

These are **small-sample repository benchmark results**, not independent production validation. The same report card warns about lexical answer matching, debatable planted contradictions, provider capacity effects and the small case count. Quote the sample size and caveats every time.

---

# 10. What to study in the source code (minimum reading list)

Read these in this order. Do not start with the 80k-line modules.

| Order | File | Learn only |
|---|---|---|
| 1 | `ice/AGENTS.md` | The architecture and dependency rules |
| 2 | `ice/app/main.py` | How FastAPI starts and mounts routers |
| 3 | `ice/app/deps.py` | How routes get service objects |
| 4 | `ice/app/routes/investigation.py` | What the investigate endpoint calls |
| 5 | `ice/case_engine/cycle.py` | The complete investigation lifecycle |
| 6 | `ice/case_engine/evidence.py` | Ingestion, source, duplicate and quality behaviour |
| 7 | `ice/case_engine/claim.py` | LLM and deterministic claim extraction |
| 8 | `ice/case_engine/contradiction.py` | Scope/time gates and semantic check |
| 9 | `ice/case_engine/next_best_action.py` | Priority formula and factor breakdown |
| 10 | `ice/case_engine/action.py` | Approval, executor protocol and outcomes |
| 11 | `ice/case_engine/decision.py` | ACT / INVESTIGATE / ABSTAIN ladder |
| 12 | `ice/case_engine/replay.py` and `ice/case_engine/__init__.py` | Event replay and event writing |
| 13 | `ice/db/connection.py` + `ice/db/migrations/014_case_events.sql` | Database pool and event table |
| 14 | `ice/scripts/load_demo_case.py` | Seeded demo data |
| 15 | `ice/ui/screens/case_overview.py`, `investigation_trace.py`, `decision_debugger.py` | What you will show in the demo |

For every file, answer three questions:
- What goes in?
- What comes out or changes?
- What problem would exist if this component were removed?

Avoid deep-diving into every helper, prompt or optional experimental subsystem unless an interviewer specifically asks.

---

# 11. One-week preparation plan

Assume roughly 2–3 focused hours per day. The goal is a defensible understanding, not memorisation.

## Day 1 — Understand the product and run it

- Read Sections 0–3 of this guide.
- Read `ice/AGENTS.md`, `ice/app/main.py` and `ice/case_engine/cycle.py`.
- Set up the demo environment and run the health checks.
- Seed the demo cases.
- Write a 60-second explanation from memory.

**Deliverable:** explain what ICE does and draw the five-stage flow without looking at notes.

## Day 2 — API, database and architecture

- Read `app/deps.py`, `app/routes/investigation.py`, `db/connection.py` and migration 014.
- Practise explaining HTTP, REST, FastAPI, Pydantic, dependency injection, PostgreSQL, connection pools and async/await.
- Identify one API request and trace it to the domain function.

**Deliverable:** draw the request flow and explain why the route does not own business logic.

## Day 3 — Evidence, claims and hypotheses

- Read `evidence.py`, `claim.py`, the relevant hypothesis functions and `contradiction.py`.
- Use the checkout sample to explain evidence versus claim versus hypothesis.
- Explain provenance, duplicate handling, scope and temporal filtering.

**Deliverable:** explain how ICE avoids treating a copied report as independent proof and how two time-separated statements can both be true.

## Day 4 — Actions, scoring and decisions

- Read `next_best_action.py`, `action.py` and `decision.py`.
- Learn the priority formula conceptually.
- Explain the difference between proposing, approving and executing.
- Practise the answer to “why not let the LLM choose and execute everything?”

**Deliverable:** explain one proposed action and every factor that can increase or decrease its priority.

## Day 5 — Events, replay and failures

- Read `__init__.py` for `_emit_event`, `replay.py` and `app/routes/replay.py`.
- Explain event sequence locking, replay scope, outbox distinction and confidence caveat.
- Read the current benchmark report card and limitations section.

**Deliverable:** answer “how can I inspect why ICE reached this state?” and “what happens when a provider is down?”

## Day 6 — Rehearse the demo and probes

- Run the demo again from a clean enough state, or select the existing seeded case.
- Record a practice video.
- Rehearse the 24 questions in Section 8, especially Q2, Q4, Q7, Q13–Q18 and Q22.
- Time the demo to seven minutes or less.
- Check the Ask ICE route issue before using that panel.

**Deliverable:** one clean demo recording and a list of questions you could not answer confidently.

## Day 7 — Simulate the interview

- Give the 60-second explanation with no notes.
- Draw the architecture from memory.
- Do a complete demo without stopping to inspect source files.
- Ask someone (or use a mock interviewer) to interrupt with “why?”, “what if removed?”, “how do you know?” and “what is the limitation?”
- Revise only the weak areas.

**Deliverable:** a confident short explanation, reproducible demo and honest limitations answer.

---

# 12. Practice: the short spoken walkthrough

Use this as a starting structure. Adapt it to what you truly did.

**Opening:**  
“ICE is an investigation-continuity backend. It stores evidence and its provenance, structures claims, tracks competing hypotheses, detects contradictions and unanswered questions, and recommends the next useful investigation step. The important part is that the case state persists and the system records how it changed, rather than returning only a one-off generated answer.”

**Architecture:**  
“The Streamlit interface and FastAPI API are projections over a shared case engine. The engine owns the investigation workflow, PostgreSQL stores the state, and the event history supports traceability and replay. The same investigation cycle is exposed through the API and CLI.”

**Demo:**  
“I seeded a synthetic checkout latency case. We can inspect the evidence, compare the hypotheses, run the investigation cycle, see the unresolved gap and next action, then inspect the event trace and decision factors.”

**Engineering point:**  
“One design concern is avoiding false certainty: scope and time are checked before contradiction classification, confidence is not treated as calibrated probability, actions have explicit approval and execution outcomes, and factor breakdowns make ranking inspectable.”

**Limitation:**  
“The benchmark set is small and model capacity affects results. ICE can organise and advance an investigation, but I would not claim it always identifies the correct root cause. The next step is broader evaluation and runtime verification.”

---

# 13. Final checklist

Before an interview or LinkedIn recording, verify:

- [ ] I can explain ICE in one minute without using unexplained buzzwords.
- [ ] I can draw the API → engine → database flow.
- [ ] I understand evidence, claim, hypothesis, contradiction and action.
- [ ] I can explain the investigation cycle in order.
- [ ] I can explain the action-priority formula at a high level.
- [ ] I know confidence is not calibrated probability.
- [ ] I can distinguish event log, replay and outbox.
- [ ] I can explain why async and a connection pool are used.
- [ ] I have started the app and confirmed the health endpoints.
- [ ] I have seeded and selected the debug demo case.
- [ ] I have verified every screen I intend to click.
- [ ] I do not claim the synthetic incident was a real production incident.
- [ ] I do not claim tests, benchmarks or production deployment that I have not personally verified.
- [ ] I can distinguish my own contribution from inherited or AI-assisted code.

**The preparation target is not to know all of ICE. It is to understand one end-to-end path deeply enough to explain the problem, the components, the design trade-offs, the observed behaviour and the limitations.**
