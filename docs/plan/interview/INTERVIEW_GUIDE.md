# Interview Study Guide — ICE and RepoIntel (one week, self-contained)

Written 2026-12-03 for a technical interview about a week later. Every file name, function name,
constant and number in this guide was checked against the code or a results file on that date.
Where an older note said something the code does not do, this guide says so ("Correction").

**How to use it**
- One part per day, 60–90 minutes. Read slowly, then answer that day's self-check **out loud, without
  looking**, then read the model answers.
- You do not need anything else. Every word that might be new is explained where it first appears,
  and again in the **Glossary** (Part 9).
- Paths are relative to `C:\claude.env\intel-ice-workspace`. ICE code is under `ICE-improved/ice/`,
  RepoIntel code is under `repointel-ai-2/backend/app/`.
- When a number appears, its source is next to it. If you can't name the source, don't say the number.

| Day | Part | What you'll be able to do |
|---|---|---|
| 1 | Part 1 — Fundamentals | Explain the 20 basic ideas both projects stand on, each with an everyday picture |
| 2 | Part 2 — ICE overview + Hero 1 (the case diary and its lock) | Explain what ICE is, its four layers, and the concurrency bug story |
| 3 | Part 3 — ICE Hero 2 (evidence → claims → contradictions) | Walk an example through the pipeline; defend the NLI pre-filter numbers |
| 4 | Part 4 — ICE Hero 3 (the autopilot) + supporting mechanisms | Explain Thompson sampling, the reward, discovery (DPP), the router, LLM resilience |
| 5 | Part 5 — RepoIntel overview + Hero 1 (indexing) + Hero 2 (hybrid retrieval) | Explain parsing, the code graph, BM25, embeddings, RRF, reranking |
| 6 | Part 6 — RepoIntel Hero 3 (compact MCP tools) + Part 7 (the bridge) | Explain the token savings honestly, the circuit breaker, the outbox |
| 7 | Part 8 — Mock interview | Answer trap questions, "did AI write this?", stack choices, honest limits, 5-minute demo |
| any | Part 9 Glossary · Part 10 Numbers sheet · Part 11 Coverage table | Look things up |

---

# Part 1 — Fundamentals (Day 1)

Each idea: **picture** (everyday analogy) → **what it is** → **where it is in your projects**.

### 1.1 Process, port, server
- **Picture:** a building (process) with numbered doors (ports). A visitor knocks on door 8001.
- **What:** a *process* is a running program with its own memory. A *port* is a number on a computer
  that a process listens on for network messages. A *server* is a process that waits for requests.
- **Here:** RepoIntel runs as one process listening on port **8000**; ICE on port **8001**; ICE's
  Streamlit UI on 8501; the workspace's local LLM (Ollama) on 11435. Two separate processes, so one can
  crash while the other keeps running. That is why the bridge between them (Part 7) exists.

### 1.2 HTTP, API, REST, JSON, status codes
- **Picture:** a restaurant order slip. You write a standard slip ("GET the menu", "POST this order"),
  the kitchen sends back a standard reply with a code ("served", "we don't have that", "kitchen on fire").
- **What:** *HTTP* is the message format programs use over a network. A request has a *method* (`GET`
  = read, `POST` = create/do) and a *path* (`/api/v1/cases/case_ab12/evidence`). An *API* is the set of
  paths a program offers. *REST* is the style "one URL per thing, HTTP methods as verbs". *JSON* is the
  text format of the data (`{"case_id": "case_ab12"}`).
- **Status codes you must know:** `200` OK · `4xx` = *your* request is wrong (`400` bad input, `401`
  not logged in, `404` not found, `422` failed validation) · `429` = too many requests, slow down ·
  `5xx` = the *server* failed (`500` crash, `503` unavailable).
- **Here:** RepoIntel calls ICE over HTTP at `http://127.0.0.1:8001`. The rule "retry 5xx/429, never
  retry 4xx" (Part 7) only makes sense once you know what the codes mean: retrying a broken request
  can't fix it, retrying an overloaded server later can.

### 1.3 FastAPI, uvicorn, Pydantic, OpenAPI
- **Picture:** FastAPI is the reception desk. It reads each slip, checks the form is filled in
  correctly, and hands it to the right clerk (your Python function).
- **What:** *FastAPI* is a Python web framework: you write a function, decorate it with a path, and it
  becomes an HTTP route. *Pydantic* checks that incoming JSON has the right fields and types (otherwise
  `422`). *uvicorn* is the server program that actually runs a FastAPI app. *OpenAPI* is a
  machine-readable description of all routes, which FastAPI generates automatically.
- **Here:** both projects are FastAPI apps. ICE's routes are in `app/routes/*.py`, RepoIntel's in
  `app/main.py` and `app/api/`. The OpenAPI file is what RepoIntel's **contract test** reads to check
  that every ICE route it calls really exists (Part 7.6).

### 1.4 Sync vs async, threads, the thread pool
- **Picture:** one cook. *Sync*: puts the pasta on and stares at the pot for 10 minutes. *Async*: puts
  the pasta on, chops vegetables, comes back when the timer rings. *Threads*: hiring more cooks who
  share one kitchen.
- **What:** most of a web server's time is *waiting* (for the database, for an LLM, for another
  server). `async def` + `await` lets one process start a wait and serve other requests in the meantime
  (one *event loop* juggling many waits). A *thread* is a second line of execution inside the same
  process; a *thread pool* is a fixed set of threads that are reused.
- **Here:** ICE's database code is async (`asyncpg`, `await conn.fetch(...)`). CPU-heavy or blocking
  work is pushed to a thread so it doesn't freeze the loop: e.g. the local NLI model runs with
  `await asyncio.to_thread(nli_prefilter_pair, ...)` in `case_engine/contradiction.py`. ICE's
  `app/routes/repointel.py` handlers are plain `def` (sync), so FastAPI runs them in its thread pool,
  because they do blocking SQLite reads. RepoIntel runs its three retrievers in parallel with
  `ThreadPoolExecutor(max_workers=3)` (`core/retrieval/fusion.py`).
- **Lock:** a "talking stick" that only one thread or process may hold at a time. Used whenever two
  workers could change the same thing at once.

### 1.5 Latency, p50 / p95, throughput, timeout
- **Picture:** latency is how long one customer waits for their food. p95 is "95 out of 100 customers
  waited this long or less", which tells you about the unlucky ones. Throughput is meals per hour.
- **What:** *latency* = time for one request. *p50* (median) = half are faster. *p95* = 95% are faster;
  this is the tail that users notice. *Throughput* = requests per second. A *timeout* = the maximum
  time you are willing to wait before giving up.
- **Here (measured, workspace `CLAUDE.md`, "Measured on this machine", 2026-11-28):** 2000 mixed
  cross-service requests at concurrency 40 → 0 errors, **p50 258 ms, p95 896 ms**, about 111 req/s
  across both servers. Latency scales also matter for design: a local NLI check is milliseconds; a
  free-tier LLM call is seconds; the workspace's local Ollama model is about 11 s warm, 40 s cold. This
  difference is *why* both projects filter locally before calling an LLM.
- **Windows detail worth telling:** `localhost` first tries IPv6 `::1`. A refused connection to a
  closed port then takes **6–8 s** to fail, so both projects use `127.0.0.1` in URLs.

### 1.6 Cache
- **Picture:** a sticky note with today's most-used phone numbers, instead of walking to the filing
  cabinet each time.
- **What:** keep the result of an expensive operation so the next identical request is instant. The
  hard parts are *when to throw it away* (invalidation) and *what to remember about misses*.
- **Here:** `IceClient` caches resolved case ids; it also caches **misses** on reads for
  `ICE_CASE_MISS_TTL` (30 s by default), so a missing case doesn't cost an HTTP call every time
  (TTL = "time to live"). RepoIntel caches the BM25 index per repository
  (`RetrievalComponent._lexical_by_repo`) and drops it after an update (`invalidate_repo`). Models
  (rerankers, NLI) are loaded once per process and shared (a "lazy singleton").

### 1.7 Connection pool
- **Picture:** a call centre keeps 10 phone lines to the supplier permanently open and hands one to
  whichever clerk needs it, instead of dialling fresh every time.
- **What:** opening a database or HTTP connection is slow (handshakes, authentication). A *pool* keeps
  some open and lends them out.
- **Here:** ICE: `db/connection.py` creates an `asyncpg` pool (`DB_POOL_MIN` 1, `DB_POOL_MAX` 10);
  every query does `async with pool.acquire() as conn:`. RepoIntel's sync HTTP client to ICE uses
  `httpx.Limits(max_connections=50, max_keepalive_connections=20)` (`core/bridge/ice_client.py`).

### 1.8 Databases: SQLite vs PostgreSQL, transactions, isolation, indexes, migrations, JSONB
- **Picture:** SQLite is a notebook on your desk: one file, no setup, great for one writer.
  PostgreSQL is a records office with clerks: a separate server that many people can write to at once.
- **What:**
  - *SQL* is the language for asking a relational database for rows (`SELECT ... WHERE case_id = $1`).
  - *SQLite*: a database that is a single file, opened directly by your program. Writes lock the
    whole file.
  - *PostgreSQL* ("Postgres"): a database server with many concurrent writers, row-level locking,
    extensions.
  - *Transaction*: a group of writes that all succeed or all fail together ("atomic").
  - *Isolation level*: how much concurrent transactions see of each other. Postgres's default is
    **READ COMMITTED**: each statement sees what was committed before it started. So two transactions
    can both read the same `MAX(...)` value before either writes. That is the root of ICE's bug in
    Part 2.
  - *Index*: a lookup structure, like the index at the back of a book, so the database doesn't scan
    every row.
  - *Migration*: a numbered script that changes the schema (tables, columns) in a repeatable way.
    ICE's are in `db/migrations/` (012 onward).
  - *JSONB*: a Postgres column type that stores flexible JSON, for fields that vary
    (`actions.result_payload`, claim `scope`).
  - *Parameterised query*: `$1, $2` placeholders instead of pasting strings into SQL, which prevents
    *SQL injection* (a user's text being run as SQL).
- **Here:** ICE keeps its case state in **Postgres + pgvector** because several writers (the API,
  the autopilot, webhooks, goal sync) change cases concurrently, and it needs transactions and vector
  search in one place. RepoIntel keeps its index in **SQLite** (`data/repointel.db`) because one
  indexer writes it, it needs zero setup on a laptop, and ICE opens it **read-only**
  (`?mode=ro` in `case_engine/repointel_client.py`), so ICE cannot corrupt it.

### 1.9 pgvector, HNSW, exact vs approximate nearest neighbour
- **What:** *pgvector* is a Postgres extension that adds a `vector(768)` column type and distance
  operators. `<=>` is **cosine distance**, so `1 - (a <=> b)` is cosine similarity. *HNSW*
  (Hierarchical Navigable Small World) is an *approximate* nearest-neighbour index: a layered graph you
  walk greedily. It is very fast, but may occasionally miss the true closest item. *Exact* search
  compares the query with every vector: perfect, but the cost grows with the number of vectors.
- **Here:** ICE's evidence table has `CREATE INDEX idx_evidence_embedding ON evidence USING hnsw (embedding ...)`
  (`db/migrations/012_case_model.sql`). RepoIntel uses **exact** search (`NumpyFlatIndex` in
  `core/knowledge/vector_indexer.py`), because its docstring's sizing table says exact search is the
  right choice below about 10k vectors, which fits one repository on a laptop. It switches to FAISS if
  `faiss-cpu` is installed.

### 1.10 Hashing, Merkle tree, idempotency, atomic file write
- **Hash:** a fingerprint of data (SHA-256). Change one character and the fingerprint changes
  completely. Used to answer "did this change?" cheaply.
- **Merkle tree:** hashes arranged in a tree where a parent's hash comes from its children's hashes,
  so unchanged subtrees can be skipped. Git uses it.
- **Idempotent:** doing it twice has the same effect as doing it once (pressing a lift button five
  times calls one lift). ICE's contradiction insert is idempotent (Part 3). It matters wherever things
  can be retried or replayed.
- **Atomic file write:** write to a temporary file, then rename it over the real one (`os.replace`).
  The rename is all-or-nothing, so a crash never leaves half a file.

### 1.11 Retries, backoff, rate limits, bounded queues
- **Picture:** a bouncer says "full, come back in 4 seconds". Banging on the door makes it worse
  (*backoff* = wait before retrying, longer each time). A waiting line with a maximum length
  (*bounded queue*) can't eat all the floor space.
- **What:** a *rate limit* caps how many requests a caller may make (HTTP `429`). A *token bucket*
  is a common rate limiter: a bucket holds N tokens, each request takes one, tokens refill at a steady
  rate. Bursts are allowed up to N, and the sustained rate is the refill rate.
- **Here:**
  - RepoIntel's limiter is a token bucket per IP: capacity `RATE_LIMIT_CAPACITY` 100, refill
    `RATE_LIMIT_REFILL` 2/s (`app/config.py`, `InMemoryTokenBucket` in `app/api/security.py`).
  - ICE's LLM layer **waits** for the provider's hinted reset on a 429 (up to `ICE_LLM_MAX_WAIT`,
    120 s, `case_engine/llm.py`), instead of falling to a weaker model.
  - Bounded things everywhere: outbox `ICE_OUTBOX_MAX` 10,000 items; reranker candidates 16; file
    reads 2,000 lines; LLM `max_tokens` 4,096; autopilot 300 LLM calls/day.
  - Bounds turn "one huge input crashes the laptop" into "it degrades predictably".

### 1.12 Circuit breaker and the outbox pattern (preview; full detail in Part 7)
- **Circuit breaker picture:** the fuse box at home. When a wire shorts, the fuse trips so the house
  doesn't burn. After a while you test it once; if it holds, power is back.
- **Outbox picture:** the post office is closed, so you put letters in your "outgoing" tray and post
  them in order when it opens. Nothing is lost, and nothing is claimed as "sent" while it sits in the
  tray.

### 1.13 Embeddings, cosine similarity, bi-encoder vs cross-encoder, NLI
- **Picture:** place every sentence as a point on a giant map so that sentences with similar meaning
  land near each other. "Login check" lands near `verify_token`.
- **What:**
  - An *embedding* is a list of numbers (a vector; 384 or 768 numbers here) produced by a neural
    model from text. Similar meaning gives vectors pointing in similar directions.
  - *Cosine similarity* = cosine of the angle between two vectors: 1 means the same direction, 0 means
    unrelated.
  - A *bi-encoder* (an embedding model) encodes each text **separately**. That is fast, because you
    precompute document vectors once, but it is weak at fine distinctions such as negation: "service
    is healthy" and "service is unhealthy" land close together.
  - A *cross-encoder* reads the **pair together** and outputs a score. That is much more accurate but
    slow, so it is only run on a few candidates.
  - *NLI* (Natural Language Inference) is a cross-encoder task: given A and B, output probabilities for
    *entailment* / *neutral* / *contradiction*.
- **Here:**
  - ICE embeds evidence locally with `BAAI/bge-base-en-v1.5` (768-d). It runs the NLI cross-encoder
    `cross-encoder/nli-deberta-v3-small` locally before asking an LLM whether two claims contradict.
  - RepoIntel embeds code chunks. In this workspace's `.env` that is `all-MiniLM-L6-v2` (384-d); the
    code's own default is UniXcoder (768-d), with a hashed-word fallback when no model loads
    (`core/knowledge/embedding_engine.py`).
  - RepoIntel reranks with a cross-encoder (FlashRank or `ms-marco-MiniLM-L-6-v2`).
  - **Rule:** never mix vectors from two embedding models in one database; they live in different
    "maps". ICE has `scripts/reembed_evidence.py` for switching models.

### 1.14 Retrieval, RAG, BM25
- **Retrieval:** finding the few relevant pieces of text in a big collection.
- **RAG (Retrieval-Augmented Generation):** retrieve first, then give the pieces to an LLM and ask it to
  answer *from them*. That cuts hallucination and makes answers checkable.
- **BM25:** the classic keyword ranking formula ("TF-IDF with saturation and length normalisation").
  Rare words count more, repeating a word has diminishing returns, long documents are penalised. It is
  excellent for exact identifiers like `pg_advisory_xact_lock`.

### 1.15 LLM, tokens, context window, temperature, hallucination
- *LLM*: a large language model (Groq, Gemini, Cohere, local Qwen, …).
- *Token*: a piece of a word. Models are billed and limited in tokens.
- *Context window*: everything the model sees at once, like the model's desk. Dumping 40,000
  characters onto the desk costs tokens and makes it lose focus.
- *Temperature*: the randomness knob. ICE's default in `_call_llm_json` is **0.1** (nearly
  deterministic).
- *Hallucination*: the model states something not supported by its input. Both projects defend
  against it by requiring citations to provided evidence and dropping answers that cite nothing real.

### 1.16 LiteLLM, providers, free tiers
- *LiteLLM*: a Python library that gives one function call for many LLM providers.
- ICE wraps it in `case_engine/llm.py` with per-provider circuit breakers. RepoIntel's chain is in
  `core/reasoning/llm_client.py`.
- Both use **free-tier providers only**, ordered by measured quality, with the local Ollama model last
  (`DEFAULT_CHAIN`, `DEFAULT_FALLBACK_MODELS`).

### 1.17 MCP, stdio, JSON-RPC
- **Picture:** a universal power socket for AI assistants. Any assistant that speaks the protocol can
  plug into your tools without custom wiring.
- **What:** *MCP (Model Context Protocol)* is a standard by which an AI client (Claude Code,
  Antigravity) discovers tools (`tools/list`) and calls them (`tools/call`). Messages are *JSON-RPC*
  (JSON request/response objects). The *stdio* transport means the client starts your server as a
  child process (*subprocess*) and talks over its standard input/output.
- **The rule that bit you:** stdout *is* the protocol channel, so any stray `print()` or log line on
  stdout corrupts it. Logs must go to **stderr**: RepoIntel's MCP server sets `LOG_STREAM=stderr`
  (`core/mcp/server.py`); ICE's server isolates stdout (fix in `2a27c72`) and reads stdin in a thread,
  because asyncio pipes fail on Windows' Proactor event loop.

### 1.18 Static analysis (SAST), complexity, secrets, dependency audit
- *SAST* (Static Application Security Testing): find bugs and security issues by *reading* code,
  without running it.
- RepoIntel runs several analyzers (`core/analysis/external_tools.py`, `sast_orchestrator.py`):
  - **ruff**: a fast Python linter that includes Bandit-derived security rules.
  - **vulture**: finds dead code.
  - **radon**: measures *cyclomatic complexity*, the number of independent paths through a function.
    Many `if`/`for`/`try` means hard to test.
  - **gitleaks**: finds committed secrets.
  - **pip-audit**: finds dependencies with known vulnerabilities.
  - **semgrep**: pattern-based bug finding.

### 1.19 Parsing, AST, tree-sitter, graphs
- *Parsing*: turning source text into a structure.
- *AST* (Abstract Syntax Tree): code as a tree ("function → body → call to `get_pool`"), with
  formatting thrown away.
- *tree-sitter*: a fast, error-tolerant parser library with grammars for many languages. Python's
  built-in `ast` module only parses Python; a regex can't tell code from a comment.
- *Graph*: *nodes* (files, classes, functions) connected by *edges* (`CONTAINS`, `CALLS`).
  *Blast radius*: everything that (indirectly) calls X, i.e. what might break if X changes.

### 1.20 Bandits, Beta distribution, Thompson sampling, DPP (preview; full detail in Part 4)
- **Explore vs exploit:** in a new city, always eating at the first decent restaurant (exploit) means
  missing better ones; always trying new ones (explore) means bad meals.
- A *multi-armed bandit* is that problem with numbered "arms".
- A *Beta distribution* is your belief about a success rate. Beta(1,1) means "no idea" (flat);
  Beta(1+successes, 1+failures) narrows as you learn.
- *Thompson sampling*: draw one random number from each arm's Beta and pick the highest. Uncertain
  arms sometimes draw high, so they get tried; proven arms usually win. No hand-set exploration rate.
- *DPP* (Determinantal Point Process): a way to choose a **set** that is both good and diverse
  (details in Part 4).

### 1.21 Tests and evaluation words
- *Unit test*: tests one piece in isolation, with the database and LLM replaced by fakes (*mocks*).
  Fast.
- *Integration test*: uses a real Postgres. ICE's run against a separate database `ice_test`, never
  the live `ice_cognitive`.
- *Benchmark / eval*: measures quality on labelled cases. ICE's run against `ice_eval`.
- *Precision*: of the items you flagged, how many were right ("doesn't cry wolf").
- *Recall*: of the real items, how many you caught ("doesn't miss").
- *F1*: one number that balances both (their harmonic mean).
- *Held-out*: test items never used while designing the system.
- *Data leakage*: test answers leaking into the system (e.g. benchmark examples in a prompt), which
  makes scores meaningless.
- *Independent judge*: the model grading answers is from a different family than the model being
  graded.

## Day 1 self-check (answer aloud, then read the model answer)

1. **Why does RepoIntel call ICE at `127.0.0.1` and not `localhost`?**
   *Model:* On Windows, `localhost` tries IPv6 `::1` first. When ICE isn't running, that refused
   connect takes 6–8 s before falling back, so every call to a down ICE would hang. `127.0.0.1` fails
   immediately, and the circuit breaker can then do its job.
2. **What's the difference between a 4xx and a 5xx, and why does it matter for retries?**
   *Model:* 4xx means my request is wrong, so sending it again gives the same answer. 5xx (and 429)
   means the server is down or busy, so the same request may succeed later. So we retry or queue 5xx
   and 429, and we reject 4xx.
3. **Why Postgres for ICE but SQLite for RepoIntel?**
   *Model:* ICE has several concurrent writers to the same cases and needs transactions plus vector
   search (pgvector) in one store. RepoIntel's index has one writer (the indexer), must run with zero
   setup on a laptop, and is shared with ICE read-only, which a single file does perfectly.
4. **Bi-encoder vs cross-encoder in one sentence each, and how you use both.**
   *Model:* A bi-encoder turns each text into a vector separately, which is fast and good for searching
   thousands of items. A cross-encoder reads the pair together, which is accurate but slow, so it only
   rescores the top few. Cheap first, expensive last.
5. **What does p95 tell you that the average doesn't?**
   *Model:* How slow the unlucky requests are. An average can look fine while 1 in 20 users waits
   seconds.

---

# Part 2 — ICE: what it is, and Hero 1: the case diary and its lock (Day 2)

## 2.1 The 30-second pitch (memorise, then say it in your own words)

> "LLM assistants forget everything between conversations, and they can't tell five copies of one
> rumour from five independent facts. ICE, the Investigation Continuity Engine, is the persistent
> memory and reasoning state for a long investigation. Evidence, claims, hypotheses, contradictions,
> gaps, goals and decisions live in Postgres. Every change is appended to a per-case event log, so an
> investigation can run for weeks and every conclusion traces back to its evidence. On top of that
> state, an autopilot picks which reasoning step to run next and learns which steps actually pay off."

## 2.2 The vocabulary of a case (learn these nouns first)

| Noun | Plain meaning | Example |
|---|---|---|
| **Case** | One investigation. Has a type: `debug`, `research` or `explore` (`cases.case_type`, migration 015) | "Why are checkout requests timing out after yesterday's deploy?" |
| **Source** | Where something came from: `HUMAN` (default), `TOOL` (RepoIntel), `URL`, `DOCUMENT`, `DATABASE`, `LOG_FILE`, `CODE_REPO` | "RepoIntel scan of repo X" |
| **Evidence** | A raw item: a log excerpt, a document, a tool result. Typed (`MEASUREMENT`, `TOOL_RESULT`, `DOCUMENT_CLAIM`, `MODEL_INFERENCE`, …) | "Log C: auth service is unhealthy on /login" |
| **Claim** | One atomic statement extracted from evidence, with scope (who/where) and valid time (when) | "auth-service is unhealthy" (scope: host=auth-1, time=10:02) |
| **Hypothesis** | A candidate explanation. Versioned: never edited in place, a new version supersedes the old one | "The deploy lowered the DB pool size" (confidence 0.62) |
| **Contradiction** | Two claims that can't both be true in the same scope and time | "auth healthy" vs "auth unhealthy" |
| **Information gap** | Something the case needs to know but doesn't | "No data on DB pool size before the deploy" |
| **Action** | A proposed step: `SEARCH`, `INSPECT`, `RUN_TEST`, `COMPARE`, … Approved and executed with gates | "SEARCH the codebase for pool configuration" |
| **Decision** | The engine's verdict on what to do now: act, investigate further, or abstain | `decision.decide()` |
| **Goal** | (research cases) What the project wants to achieve, with a maturity level checked against code | "Rerank results on CPU in under 1 s" |
| **Event** | One row in `case_events`: an immutable diary line for every change | `evidence_ingested`, seq 17 |

The core flow (`ICE-improved/CLAUDE.md`): evidence ingestion → claim extraction → hypotheses ↔
contradictions / gaps → next-best-action scoring → actions → `decision.decide()`. One pass of this
is `run_investigation_cycle` in `case_engine/cycle.py`.

## 2.3 The architecture: four planes (layers), and why

```
 Projection (stateless)   app/ (FastAPI routes)   cli/   ui/ (Streamlit)   app/mcp/ (MCP server)
        │ may only call ▼
 Control                  case_engine/  ← the ONLY code allowed to write ICE tables
        │
 Environment              case_engine/evidence.py  ingest_evidence*()  ← the only way data enters
        ▼
 State                    Postgres + pgvector (db/migrations/); case_events = the immutable timeline
```

Rules (from `ICE-improved/ice/AGENTS.md`, the project's guard-rail contract):
1. No layer calls upward (`case_engine` never imports `app/`).
2. Every mutation emits **exactly one** row in `case_events`, via `case_engine._emit_event`.
3. Event types are an allow-list: `EVENT_TYPES` in `case_engine/__init__.py`. An unlisted type logs
   a warning ("spec §7 forbids silent event types").
4. Database rows are mapped by explicit column name in `_row_to_*` functions, never positional access
   or `**row`. If a column is renamed, the mapping fails loudly instead of silently shifting data.
5. Schema changes only through **new** numbered migrations; shipped ones are never edited.

**Why four planes?** If a route, the UI or the MCP server could write SQL directly, some writes would
skip the event log, and "why did ICE believe X on Tuesday?" would have no answer. By making
`case_engine` the single door, the audit trail is guaranteed by structure, not by everyone
remembering.

**Alternative:** let each route write what it needs (simpler at first). The cost is invisible: audit
holes, and business rules duplicated in several places.

---

## 2.4 HERO 1 — Event-sourced case state with a per-case lock

### What problem does it solve?
An investigation must be **auditable and replayable**: what was known, in what order, and why a
hypothesis changed. So ICE stores an append-only diary of events per case, each with a gap-free,
per-case sequence number `event_seq` (1, 2, 3, …). Hypotheses are versioned and superseded, never
deleted.

*Event sourcing* (term): store every change as an immutable event. In ICE the current state lives in
normal tables and the event log is written next to it. So it is "event log alongside state", not
"state rebuilt only from events". Say it that way if asked.

### Input → steps → output (`case_engine/__init__.py::_emit_event`)
- **Input:** `case_id`, `event_type` (from `EVENT_TYPES`), a JSON `payload`, and optionally `conn`:
  an open database connection whose transaction belongs to the *caller*.
- **Steps:**
  1. Check the event type is in the allow-list (warn if not).
  2. `SELECT pg_advisory_xact_lock(hashtextextended($1, 0))` with the `case_id`. This takes a lock
     on a *number* derived from the case id: `hashtextextended` turns the text into a 64-bit integer.
  3. `SELECT COALESCE(MAX(event_seq), 0) + 1 FROM case_events WHERE case_id = $1` → the next number.
  4. `INSERT INTO case_events (event_id, case_id, event_type, event_seq, conversation_turn, wall_clock_time, payload)`.
     The time is timezone-aware UTC.
  5. If `conn` was given, all of this runs inside the caller's transaction, so the change and its event
     commit or roll back **together**. The lock is released automatically at commit or rollback
     (`xact` = transaction-scoped).
- **Output:** exactly one new row, e.g. `(case_ab12, "evidence_ingested", seq 17, {"evidence_id": "ev_…"})`.

### The bug story (your best interview story; tell it as a timeline)
```
time   Writer A (abandoned goal sync)         Writer B (retried goal sync)
t1     reads MAX(event_seq) for case = 41
t2                                            reads MAX(event_seq) for case = 41
t3     INSERT seq 42 ✔
t4                                            INSERT seq 42 ✘ unique-constraint violation (case_id, event_seq)
```
- Seen live: an abandoned maturity sync and a retried one ran on the same case at once (the code
  comment above the lock says so).
- Why it happens: under **READ COMMITTED**, both transactions read the committed MAX before either
  inserts. This is a classic *read-then-write race*.
- The fix: take the per-case advisory lock **before** reading MAX. Writer B now waits at the lock
  until A commits, then reads 42 and inserts 43. Different cases hash to different lock keys, so
  they never block each other.
- Proof: `tests/integration/test_event_seq_concurrency.py` fires **25 concurrent** `_emit_event`
  calls on one case and asserts the sequence numbers are exactly 1..25, with no duplicates and no
  gaps.

### Why this design, and the alternatives

| Alternative | Why not (here) |
|---|---|
| Postgres `SERIAL` / `SEQUENCE` column | One counter for the whole table: numbers aren't per case, and a rolled-back transaction leaves a **gap**. Replay wants 1, 2, 3 … per case |
| `SELECT … FOR UPDATE` on the case row | Works too. It locks a real row, so it would also block unrelated updates to that case row. The advisory lock locks only "numbering for this case" |
| `SERIALIZABLE` isolation + retry on failure | Correct but heavier: every writer must handle serialization failures and retry |
| Catch the duplicate-key error and retry | Papers over the race; under load it can retry repeatedly |
| SQLite | Its write lock covers the *whole file*; a per-case lock lets 10 other cases keep writing |

### Trade-offs
- Writes to **one** case are serialised: only one event at a time per case. That's acceptable because
  per-case write rates are low; different cases run in parallel.
- `hashtextextended` could, in theory, map two case ids to the same 64-bit number. The only effect
  would be that those two cases occasionally wait for each other: a performance effect, not a
  correctness one.

### What breaks if you remove it
- Without the lock: concurrent writers crash on duplicate `event_seq`. That really happened with
  autopilot + webhooks + goal sync.
- Without the single write door: changes that never reach the diary, so audits and replays lie.
- Without the allow-list: free-text event types drift, and nothing downstream can rely on them.

### Honest limits (say them before the interviewer finds them)
- **Not every writer passes `conn`.** `_emit_event` supports the transactional path (it is used in
  `action.py`, `goals.py`, `plan.py`, `predictions.py`, `causal.py` and others), but
  `ingest_evidence` in `case_engine/evidence.py` inserts the evidence row and *then* calls
  `_emit_event` without `conn`, in a separate transaction. A crash between the two could leave
  evidence without its diary line. Small window, but real: "the atomic path exists; not every caller
  uses it yet."
- Confidence numbers are *scores*, not calibrated probabilities (an AGENTS.md rule).

## 2.5 Supporting idea: idempotency in ICE
`detect_contradiction` (Part 3) can run many times on the same pair (cycles repeat, workers race).
Migration 016 added a generated column `claim_pair_key`: the pair normalised with
`LEAST/GREATEST`, so (A,B) and (B,A) give one key, with a unique constraint. The insert is
`INSERT … ON CONFLICT (case_id, claim_pair_key) DO NOTHING RETURNING *`. A second detection returns
the existing row and emits **no second event**: one event per real mutation.

## Day 2 self-check

1. **Why an advisory lock instead of `SERIAL`?**
   *Model:* `SERIAL` is one global counter: numbers wouldn't be per case, and rollbacks leave gaps.
   I need gap-free 1, 2, 3 per case for replay, so I compute MAX+1 per case and serialise that
   computation with a lock keyed on the case id. Other cases aren't blocked.
2. **What does `xact` mean in `pg_advisory_xact_lock`, and why does it matter?**
   *Model:* Transaction-scoped: Postgres releases the lock automatically at commit or rollback, so a
   crashed writer can never leave a case locked forever, and nobody has to remember to unlock.
3. **What isolation level causes the bug?**
   *Model:* READ COMMITTED, Postgres's default. Each statement sees data committed before it started,
   so two transactions can read the same MAX before either inserts.
4. **An interviewer says: "So your event log is fully atomic with state?"**
   *Model:* "The mechanism supports it: `_emit_event` takes the caller's connection, so the change and
   its event commit together, and most mutation paths use that. Evidence ingestion still emits in a
   second transaction, so a crash between the two could drop one diary line. It's on my list."
5. **Why are routes not allowed to write tables?**
   *Model:* So that every change goes through `case_engine`, which always emits an event. The audit
   trail is guaranteed by the structure instead of by discipline.

---

# Part 3 — ICE Hero 2: evidence → claims → contradictions (Day 3)

This is ICE's most *measured* mechanism. It is a funnel: each stage is cheaper than the next and
throws away what it safely can, so the expensive LLM judge only sees real suspects.

```
 text ──► ingest_evidence ──► extract_claims ──► find_contradicting_claims ──► detect_contradiction
          (embed, dedupe,       (LLM, or table     (word overlap + negation      (idempotency check →
           weight, event)        rows: no LLM)      roots, NLI rerank, top 20)    scope gate → time gate →
                                                                                   local NLI → LLM judge →
                                                                                   ON CONFLICT insert + event)
```

## 3.1 Stage 1 — Ingestion with provenance and duplicate clusters (`case_engine/evidence.py`)

**The problem: the "five newspapers" trap.** If one alert is copied into five logs, a naive system
counts five confirmations and becomes overconfident. Separately, an LLM's guess must never count as an
observation.

**Input → steps → output (`ingest_evidence`)**
- **Input:** `case_id`, `content` (text), `source_id` (created earlier by `_create_source`, which
  records `source_type` and `source_uri`), optional type, times and metadata.
- **Steps:**
  1. Check the source exists and belongs to this case.
  2. **Classify** the type if none was given (`classify_evidence_type`: regex cues, e.g. text starting
     with `kubectl …` → `TOOL_RESULT`).
  3. **Embed** the text locally with `bge-base-en-v1.5`, giving 768 numbers. Best effort: on failure
     the embedding is NULL.
  4. **Duplicate cluster** (`_detect_duplicate_cluster`): ask pgvector for the most similar existing
     evidence in this case with cosine similarity **> 0.95**:
     `1 - (embedding <=> $1) > $3 … ORDER BY similarity DESC LIMIT 1`. If one exists, reuse its
     `duplicate_cluster_id`. If embeddings are unavailable, fall back to an **exact match on
     whitespace-normalised, lower-cased text**. The code calls this an "honest downgrade, never a
     silent no-op". Otherwise start a new cluster `dup_<8 hex>`.
  5. **Quality score:** `max(source_quality, min(type_floor, source_cap))`, where:
     - `source_quality` = authority × directness × freshness of the source;
     - type floors are in `DEFAULT_QUALITY_SCORES`: MEASUREMENT 0.95, TOOL_RESULT 0.90,
       EXPERIMENT_RESULT 0.85, DOCUMENT_CLAIM 0.70, OBSERVATION 0.65, HUMAN_ASSERTION 0.50,
       MODEL_SUMMARY 0.40, MODEL_INFERENCE 0.0;
     - source caps are in `_SOURCE_QUALITY_CAPS`: TOOL/DATABASE/LOG_FILE 1.0, HUMAN 0.9,
       CODE_REPO/URL 0.8, DOCUMENT 0.75.
     - Why the cap: "a document *reporting* '95%' is a document claim about a measurement, not the
       measurement itself."
  6. INSERT the evidence row (status ACTIVE), then emit `evidence_ingested`.
- **Output:** an `Evidence` record with an embedding, cluster id, lineage and quality score.

**How the cluster is used later** (`case_engine/hypothesis.py`): when hypothesis confidence is
recomputed, evidence is grouped by lineage, and **all members of a duplicate cluster collapse into one
group** even if their lineages differ. "Ten articles repeating one source are not ten independent
confirmations." Each group's strength is capped. This can be switched off with
`ENABLE_SOURCE_INDEPENDENCE=false`, which is how a benchmark baseline measures its effect.

**Weights of LLM-produced evidence** (`hypothesis.py::_evidence_weight`):
- ICE's own `MODEL_INFERENCE` / `MODEL_SUMMARY`: **0.0**. A self-confirmation guard: the model can
  never confirm itself.
- An external LLM's analysis (`source_llm` set): **0.4**. A second opinion, not ground truth.
- Everything else: its `quality_score`.
- Confidence = sigmoid(support − contradiction), bounded 0..1.

**Honest:** the code's own docstring calls 0.4 "a made-up round number … a placeholder, not a
calibrated value". The principled version would calibrate it against how often external analyses turn
out right. Say exactly that if asked "why 0.4?".

## 3.2 Stage 2 — Claim extraction (`case_engine/claim.py`)
- `extract_claims(evidence_id)` asks the LLM to split evidence into atomic claims, each with a
  **scope** (which host, service or group) and a **valid time**. `extract_claims_deterministic` is the
  no-LLM fallback.
- **Tables are not read by the LLM.** CSV evidence becomes one `MEASUREMENT` claim per row:
  scope = the row's categorical columns, valid time = its timestamp. Zero LLM calls. This fixed false
  contradictions between, for example, RSA rows and ECDSA rows at the same timestamp: different
  scope, so no conflict.
- Measured (`REPORT_CARD.md`, clean v3 prompt): planted facts captured **10/10**, root cause **5/5**,
  **3.6** LLM calls per case.

## 3.3 Stage 3 — Candidate generation (`claim.py::find_contradicting_claims`)
**Problem:** comparing every claim with every other is **O(N²)**: 50 claims give 1,225 pairs.
- Tokenise each statement into a word set without stopwords. A negated word also adds its **root**:
  "unhealthy" adds "healthy" (prefixes `non`, `un`, `dis`, when at least 4 letters remain).
  Why: the planted benchmark pair "service is unhealthy" / "service is healthy" shared only the word
  "service" before this fix.
- Score every other claim in the case (up to 2,000) by **Jaccard overlap** (shared words ÷ all words).
  Keep those ≥ **0.15**, plus a small bonus (0.08) when the two claims come from *different*
  evidence. Sort by score, keep the top **20**.
- Optionally rerank the top 12 with the local NLI model: `0.65 × NLI probability + 0.35 × overlap`.
- **Bug fixed here** (report card): candidates used to be only the 50 most recent claims, in recency
  order, and the autopilot checks only the first 3, so the real partner was often cut. Now the whole
  case is scored and the best come first. Measured: the true partner is offered **5/5**.

## 3.4 Stage 4 — The judge (`case_engine/contradiction.py::detect_contradiction`)
Steps, in this exact order (cheapest first):
1. **Feature flag:** `ENABLE_CONTRADICTIONS` (read at call time, so benchmarks can toggle it).
2. **Self-pair guard** and **same-case check**.
3. **Idempotency pre-check:** does a contradiction on (A,B) or (B,A) already exist? Return it: no LLM
   call, no event.
4. **Scope gate** (`check_scope_compatibility`): provably different contexts (different host or group)
   → not a contradiction.
5. **Time gate** (`check_temporal_compatibility`): provably disjoint time ranges → not a
   contradiction. "Healthy at 09:00" and "unhealthy at 10:00" can both be true.
6. **Local NLI pre-filter:** `cross-encoder/nli-deberta-v3-small` gives P(contradiction). If it is
   below `ICE_NLI_CONTRADICTION_MIN` (**0.10**), stop: zero LLM calls. It runs in a thread
   (`asyncio.to_thread`) so it doesn't block the server. If the model can't load, the filter is
   skipped (returns None) and the LLM decides. That is a fallback, not a failure.
7. **LLM judge** `llm_implication_check`. If no provider is available (`LLMUnavailableError`),
   `_deterministic_implication_check` (antonym cues) runs instead.
8. Accept only if relation == "contradiction" and confidence ≥ 0.7.
9. `INSERT … ON CONFLICT (case_id, claim_pair_key) DO NOTHING RETURNING *`. If another worker won the
   race, load its row and emit no second event.
10. Emit `contradiction_detected`.

**Worked example**
- Claim A "auth-service is healthy", Claim B "auth-service is unhealthy". Same scope (auth-service),
  overlapping time.
- Candidate stage: A's words {auth, service, healthy}; B's {auth, service, unhealthy, healthy} after
  adding the root. Jaccard = 3/4 = 0.75, so B is a candidate.
- Gates pass. NLI gives P(contradiction) high (above 0.10), so the pair goes to the LLM judge:
  contradiction, confidence 0.9. Inserted, event emitted.
- Contrast: "deploy finished at 10:00" vs "cache hit rate is 95%". Little overlap, so most likely never
  a candidate. If it were, NLI would give a low probability and stop it with 0 LLM calls.

## 3.5 The measured results (memorise with sources)
From `ICE-improved/ice/benchmark/REPORT_CARD.md`, runs on the `ice_eval` database:

| What | Result | Source file |
|---|---|---|
| Judge alone (layer 1: correct inputs), 80 human-labelled MNLI pairs + NLI pre-filter | precision **0.971** (33/34), recall **0.825** (33/40), F1 **0.892**; **38/40** non-contradictions skipped with **0** LLM calls | `card_contradiction_20261203T024727.json` |
| End to end (layer 2: real upstream output, 5 cases) | contradiction LLM calls **57.6 → 15.8 per case (−72.6%)**; semantic false positives **3 → 1**; planted contradictions found **2/5** | `card_pipeline_20261203T034513.json` |
| Hypothesis induction (same runs) | true root cause at rank 1: **4/5**, in top 3: **5/5** (Cohere judge) | same |
| Without any LLM (all providers down) | contradictions 0/5; root cause at rank 1 in 1/5 | REPORT_CARD "Without any LLM" |

*MNLI* = Multi-Genre Natural Language Inference, a public dataset of sentence pairs labelled
entailment, neutral or contradiction.

**How to read them honestly:**
- **"Layer 1"** tests the judge with correct inputs; **"layer 2"** tests it on what the real extractor
  produced. The gap between them is what upstream stages cost.
- The judge itself is good (0.971 precision). **End-to-end recall is 2/5** because the claim
  extractor sometimes *paraphrases a conflict away*: raw sentences found 3/5 in one run (PLAN.md open
  issue 12).
- **5 cases is small.** Two of the five planted contradictions are debatable (REPORT_CARD "Limits").
  The answer key's matcher was lexical, so a semantic judge from **a different model family** (Cohere)
  was added, with `judge_independent_all: true` recorded in the results.
- "ICE is close to blind without LLMs" (0/5): LLM capacity is a *quality* issue, not only speed.

## 3.6 Why this design, and the alternatives

| Alternative | Why not |
|---|---|
| Ask the LLM about every pair | O(N²) calls; 57.6 calls per case measured before the filter; more false alarms; rate limits |
| Use embeddings (cosine) to detect contradictions | Embeddings are weak at negation: "healthy" and "unhealthy" are *close* in meaning-space. Embeddings find candidates; a cross-encoder judges |
| Only the NLI model, no LLM | NLI is trained on short general sentences; it misses scope and time nuances. Used as a **filter** (cheap "definitely not"), the LLM judges the rest |
| Higher NLI threshold (e.g. 0.5) | Saves more calls but risks missing real contradictions. 0.10 was chosen to keep recall: only *confident* non-contradictions are skipped (0% entailment false alarms in layer 1) |

## 3.7 What breaks if you remove each piece
- **Duplicate clusters:** repeated alerts inflate hypothesis confidence.
- **Negation roots:** "healthy" vs "unhealthy" pairs are never generated as candidates.
- **Scope/time gates:** false contradictions between different hosts, groups or moments (the RSA/ECDSA
  bug).
- **NLI pre-filter:** about 3.6× more judge calls (15.8 → 57.6 per case) and more false positives
  (1 → 3).
- **`claim_pair_key` + ON CONFLICT:** repeated cycles create duplicate contradiction rows and events.
- **Deterministic fallbacks:** the pipeline crashes when every LLM provider is out of quota.

## Day 3 self-check
1. **Why put a local NLI model in front of the LLM instead of just using embeddings?**
   *Model:* Embeddings are a bi-encoder and put "healthy" and "unhealthy" close together, so they can't
   judge contradiction. The NLI cross-encoder reads both claims together and is good at saying
   "definitely not a contradiction" in milliseconds. It removed 38 of 40 non-contradictions with no LLM
   call, and the end-to-end LLM calls fell from 57.6 to 15.8 per case.
2. **Precision 0.971 but recall 2/5: isn't that contradictory?**
   *Model:* Different layers. 0.971 is the judge given correct claim pairs. 2/5 is end to end, where
   the extractor sometimes rewrites the conflicting sentences so the conflict disappears before the
   judge sees it. The bottleneck is extraction, not judging. That's the next thing to fix.
3. **What is the "five newspapers" problem and how does ICE handle it?**
   *Model:* Copies of one source counted as independent confirmations. ICE clusters near-duplicate
   evidence (cosine > 0.95) at ingestion, and when computing confidence it collapses each cluster into
   one group, so echoes count once.
4. **Why is ICE's own model inference weighted 0?**
   *Model:* So the system can't confirm its own guesses: a hypothesis it generated can't become more
   likely because it also wrote a summary agreeing with it. An external LLM's analysis gets 0.4, which
   I openly call a placeholder until it is calibrated.
5. **What makes contradiction detection safe to run repeatedly?**
   *Model:* A pre-check that returns an existing row, plus a unique key that is the same for (A,B) and
   (B,A), with `ON CONFLICT DO NOTHING`. Even two racing workers produce one row and one event.

---

# Part 4 — ICE Hero 3: the autopilot (a learning scheduler), plus supporting mechanisms (Day 4)

## 4.1 HERO 3 — The autopilot (`case_engine/autopilot.py`)

### What problem does it solve? (a true story from the module docstring)
Measured on 2026-12-02: ICE's real cases had evidence but **0 claims, 0 hypotheses and 0
contradictions**. Every reasoning mechanism existed, but each waited for someone to call it. "ICE was a
toolbox, not an investigator." The autopilot makes ICE run its own mechanisms, choosing *which* one,
on *which* case, by learning what pays off.

### The design in one breath
A **blackboard system** (a classic AI architecture from Hearsay-II, Erman et al. 1980), with a
**learned scheduler** instead of hand-tuned priorities:
- **Blackboard** = the case state in Postgres, read through one snapshot query. Picture a whiteboard
  in a detective's office that every specialist can read.
- **Knowledge sources (KS)** = the specialists, i.e. ICE's existing mechanisms. There are **15** in
  `KNOWLEDGE_SOURCES`: `extract_claims`, `check_contradictions`, `induce_hypotheses`,
  `falsify_leading_hypothesis`, `investigation_cycle`, `execute_readonly_actions`,
  `research_open_gap`, `form_goals`, `check_goal_maturity`, `decompose_vague_goal`,
  `check_predictions`, `causal_links_from_timeline`, `consult_repointel`, `self_examine`, `diagnose`.
- **Trigger** = a structural precondition ("there is evidence no claim cites yet"). A trigger says
  *when* a KS can help, never *how much*.
- **Scheduler** = Thompson sampling (Part 1.20) over a Beta belief per (KS, case_type). It learns
  how much each one helps.

### Input → steps → output (`step()` → `_step_unlocked()`)
- **Input:** all active cases (not resolved or abandoned; titles starting with `smoke-` are skipped),
  the autonomy level, the remaining LLM budget for today.
- **Steps:**
  1. **Gate:** if `AUTONOMY_LEVEL` is 0, return "off". Each KS has a minimum level: 1 = reasoning;
     2 = also form goals and research the web; 3 = also execute READ_ONLY actions. Code changes are
     never applied by the autopilot.
  2. **Budget:** `llm_left = ICE_AUTOPILOT_LLM_BUDGET (300/day) − LLM calls since midnight`. KSs that
     use an LLM are skipped when it reaches 0.
  3. **Snapshot** each case.
  4. **Candidates** (`_candidates`), for every (case, KS):
     - skip if the autonomy level is too low or the budget is gone;
     - skip if the KS is **asleep** on this case: it ran before and changed nothing, and the case hasn't
       changed since (`asleep[ks] >= event_seq`);
     - skip if its trigger doesn't fire;
     - otherwise draw `θ ~ Beta(a, b)` for key `"{ks}|{case_type}"` and score it
       `θ × staleness`, where `staleness = 1 + min(hours since last visit / 24, 2)`. So a quiet case
       gets up to 3× attention and isn't starved.
  5. Run the **top** candidate. A failing KS is recorded as an outcome (reward 0), not a crash.
  6. **Measure** what changed: new allow-listed progress events since the snapshot, goal-maturity gain,
     LLM calls used.
  7. **Reward** (`reward()`): `r = 1 − exp(−gain / (1 + LLM calls))`, where
     `gain = weighted progress + 2 × maturity gain + useful outcomes`. This gives progress *per unit of
     cost*, squashed into 0..1.
  8. **Update the belief:** `a += r`, `b += 1 − r` (a fractional Beta update).
  9. **Delayed credit** (an "eligibility trace"): planning KSs (falsification, the cycle) only
     *propose* actions, so they earn nothing at the time. ICE remembers which KS proposed each action;
     when the action later yields evidence, the proposer gets credited too.
  10. **Sleep marker:** nothing changed and nothing consumed → that KS sleeps on that case until the
      case changes.
  11. Save state atomically under a file lock (`_merge_and_save`: reload, merge, write via temp+rename)
      into `data/autopilot.json`, along with a **journal** of what it did and why (score factors
      included).
- **Output:** a journal entry, e.g. `{"mechanism": "check_contradictions", "why": "12 unchecked claims",
  "factors": {"thompson_sample": 0.71, "beta": [3.4, 1.9], "staleness": 1.5}, "llm_calls": 2,
  "reward": 0.63, "alternatives": [...]}`.

### Reward design: accuracy over volume (a real fix)
`PROGRESS_EVENT_WEIGHTS` value *resolutions* over *volume*:
- `claim_extracted` 0.15, `evidence_ingested` 0.25 …
- `contradiction_detected` 1.5, `action_executed` 1.5 …
- `information_gap_resolved` 2.0, `contradiction_resolved` 2.5, `hypothesis_prediction_resolved` 2.5.

`_VOLUME_EVENT_CAPS` cap the cheap ones (`claim_extracted` and `evidence_ingested` at 0.75 total per
step), and resolved gaps, executed actions, resolved predictions and resolved contradictions add
"useful outcomes" on top.

**Why:** without caps, a KS that spams 20 low-value claims would out-score one that resolves a
prediction. The bandit would learn to *produce noise*. This is a textbook example of **reward
hacking / Goodhart's law** ("when a measure becomes a target, it ceases to be a good measure"), and
it's a strong thing to mention.

### Why this design, and the alternatives

| Alternative | Why not |
|---|---|
| A fixed pipeline (always extract → contradict → induce …) | Wastes calls on steps that can't help *this* case right now; can't learn that some steps rarely pay |
| Hand-tuned priorities | Go stale; nobody re-tunes them |
| LangGraph-style fixed state machine | Edges are wired by hand. A blackboard lets new mechanisms plug in with just a trigger, and the scheduler learns their value |
| ε-greedy bandit | Explores at a fixed random rate forever, which wastes budget. Thompson explores in proportion to *uncertainty*, so exploration fades naturally |
| UCB (optimism bonus) | Also fine; deterministic. Thompson is simple, usually as good or better in practice, and handles fractional rewards naturally |

### Trade-offs and limits (honest)
- The reward counts *events*, a proxy for "the investigation got better". Proxies can be gamed, hence
  the caps.
- Per-KS Beta stats are per `case_type`, not per case, so it learns slowly with few cases.
- Measured (`REPORT_CARD.md`, "7-Link Investigative Loop", `card_loop.py` on `ice_eval`): **3/7 → 7/7**
  links of the investigative loop pass after fixes (action provenance, workspace in the autopilot,
  test planner + failure localisation, quality reward vs claim spam). A clean control and a misleading
  control (an unrelated critical RepoIntel finding) stayed `checked_clean` with 0 gaps.
  Capability sweep: initial eligible KSs per `AUTONOMY_LEVEL` 0 → 1 → 2 → 3 → 10 are
  **0 → 7 → 8 → 8 → 8**.
- PLAN.md open issue 13: the autopilot **has never run inside the live ICE API** started by the
  launcher; only via `scripts/autopilot_run.py` and FastAPI's TestClient. Don't claim "it runs
  continuously in production".
- Several mechanisms (falsification, predictions, gaps, decision, goals, research, maturity, causal,
  decomposition) are **not quality-measured yet**: "Unknown" on the report card.

### What breaks if you remove it
ICE goes back to a toolbox: nothing happens unless a human or agent calls each mechanism. Without the
budget, a loop can burn a day's free quota. Without sleep markers, it re-runs mechanisms on unchanged
cases forever. Without staleness, quiet cases are starved.

---

## 4.2 Supporting mechanism A — Cross-domain discovery: Thompson × DPP (`case_engine/discovery.py`)
Know this at "explain in 2 minutes" depth. It is the most algorithmically interesting part, but
its results are modest.

**The story:** an AI asked "how do I make my chatbot explore unrelated topics?" kept answering from
AI-agent research. The real answer (MMR, diversification) lives in **information retrieval**, another
field. Discovery automates "look in other fields".

**Pipeline (`discover()`):**
1. `abstract_problem`: the LLM restates the problem **domain-neutrally** ("select items balancing
   value and novelty", not "chatbot topics").
2. Candidate fields from `openalex_field_census` (search all of science via the free OpenAlex API;
   count which subfields the hits belong to) plus the LLM's suggestions.
3. `select_fields`: pick k diverse fields (below).
4. Papers per field from OpenAlex (Semantic Scholar / arXiv as fallbacks). The user's own research
   library is searched first.
5. Structural re-ranking (`case_engine/fingerprint.py`): papers and the problem are reduced to
   domain-stripped "computational fingerprints", so a paper that *computes the same thing* in another
   field outranks one that only shares words.
6. `extract_cards`: the LLM writes **mechanism cards** that must cite numbered real sources; cards
   citing nothing real are dropped. This is an anti-hallucination guard.
7. Cards are stored as case evidence. User feedback (reuse / adapt / reject) updates the field bandit.

**Thompson part (`FieldBandit`):** each field has Beta(1+useful, 1+not useful), stored as JSON.
Relevance is multiplied by `(0.5 + draw)`.

**DPP part (`serendipity.diversity.dpp_select`):**
- **Kernel:** `L_ij = q_i · S_ij · q_j`, where q = quality (relevance) and S = similarity between
  fields (S_ii = 1).
- A set Y has probability proportional to **det(L_Y)**.
- Intuition: the determinant is the squared *volume* spanned by the items' vectors. Similar items
  point the same way, giving a flat shape and a small volume. Relevant (long) and different
  (orthogonal) items give a big volume.
- **Hand example:** two fields with q = 1 each, similarity 0.9: det = 1 − 0.9² = **0.19**. With
  similarity 0.1: det = 1 − 0.1² = **0.99**. The DPP strongly prefers the dissimilar pair.
- Exact best-set search is NP-hard. ICE uses **greedy MAP with incremental Cholesky updates** (Chen,
  Zhang & Zhou, NeurIPS 2018): add the item that increases log det most.
- `lambda_mult` = 1 means relevance only, 0 means diversity only (the same meaning as MMR's λ).
- **Home-field push:** the problem's own field is passed as `preselected`. It is never returned, but
  everything similar to it is discounted, which pushes the search *away* from home.
- **DPP vs MMR** (*Maximal Marginal Relevance*, the classic diversification rule): MMR penalises
  similarity to the *single most similar* already-chosen item; DPP accounts for redundancy with the
  *whole set* at once.

**Two lanes (added 2026-12-01):** a **near** lane (DPP over Thompson-scaled relevance) and an
**exploration** lane (`ICE_DISCOVERY_EXPLORE_SHARE`, 0.6 in experiment mode, 0.25 quiet), scored
`sqrt(relevance) × Thompson draw × distance from home and the near picks`. Each pick is labelled with
its lane, so you can see whether exploration pays off.

**Measured (honest):** `benchmark/discovery_live.py`, 8 problems with known cross-field answers:
- old domain-locked research **0/8**;
- discovery 1/8;
- discovery + structural ranking **3/8** (found MMR, decorrelated backoff, ant-colony stigmergy);
- the expected field was reached in 6/8 (`docs/HANDOFF.md`).

Say: "3/8 is progress, not success; a rerun hit API rate limits and hasn't been redone with a key."

## 4.3 Supporting mechanism B — The learned semantic router (`case_engine/router.py`)
- **Problem:** a SEARCH action must go to the **web** (external knowledge) or the **codebase** via
  RepoIntel ("where in the code…"). A keyword regex sent cross-field questions ("how do
  epidemiologists model spread…") into the codebase.
- **Mechanism (the "semantic router" pattern):**
  - Each route has seed example sentences (15 each in `SEED`).
  - Embed the query locally (bge). For each route, average the **top-3 cosine similarities** to its
    examples. The higher route wins.
  - **Abstain:** if the margin between routes is below `ROUTER_MIN_MARGIN` (**0.015**), or there is no
    embedder, return None and the caller uses the regex. In other words: only override when clearly
    more confident than a coin flip.
  - **Learning:** `record(text, route)`: when a routed search produced evidence, that query becomes a
    new example of the route (capped at 400, persisted in `data/search_router.json` with an atomic
    write). This is k-nearest-neighbour classification with online learning.
- **Measured:** `benchmark/router_eval.py`, 16 held-out questions: router **15/16** vs regex **9/16**
  (`ICE-improved/ice/CHANGES.md`, `docs/HANDOFF.md`).
- **Why not an LLM call per route?** It costs a call and adds seconds per search for a two-way
  decision that embeddings settle in milliseconds.
- **Why not the `semantic-router` library?** ICE already owns the embedder and needs only two routes;
  about 100 lines did it without a new dependency (from the module docstring).

## 4.4 Supporting mechanism C — LLM resilience: per-provider breakers (`case_engine/llm.py`)
Three bugs the report card found, each with a fix and a test (`tests/unit/test_llm_bulkhead.py`):
1. **One global circuit breaker:** a dead key plus one rate limit blocked *all* providers for 60 s
   while others were healthy. Now there is **one breaker per provider**. This is the *bulkhead*
   pattern: watertight compartments in a ship, so one flooded compartment doesn't sink it.
2. **Dead keys retried on every call:** an auth, billing or unknown-model error (401/402/403/404) now
   **quarantines** that provider for `ICE_LLM_PROVIDER_QUARANTINE` (3600 s = 1 hour).
3. **Rate limits degraded quality:** ICE now **waits** for the provider's hinted reset ("try again in
   3.9s"), up to `ICE_LLM_MAX_WAIT` (120 s), instead of dropping to a weaker model. "Slower and right
   over fast and weak."

Also: `ICE_LLM_MAX_TOKENS` 4096 (without it OpenRouter reserved 117,737 tokens per call and refused
small-credit accounts), timeout 60 s, chains ordered by measured F1 (`benchmark/card_models.py`).

## 4.5 Evaluation integrity (interviewers love this)
- **Leakage:** a third benchmark run (by another tool) put benchmark examples into prompts and
  self-graded. Its numbers were **withdrawn** (REPORT_CARD "Third run"). Now prompt v3 has no
  benchmark examples, and `tests/unit/test_benchmark_prompt_leakage.py` fails if any appear.
- **Independent judge:** the semantic judge (Cohere, then Gemini flash-lite) is from a different
  family than the detector models, and each run records `detector_models` and `judge_models`.
- **Separate databases:** `ice_eval` for benchmarks, `ice_test` for integration tests; never the live
  `ice_cognitive`. The harnesses refuse to run unless `DATABASE_URL` names an `*_eval` database.

## Day 4 self-check
1. **Explain Thompson sampling to a non-expert, then say why it beats ε-greedy here.**
   *Model:* Each mechanism has a belief about how often it helps, kept as a Beta distribution. Every
   step, I draw one random guess from each belief and run the highest. A barely tried mechanism has a
   wide belief, so it sometimes draws high and gets tried; a proven one usually wins. ε-greedy explores
   at a fixed rate forever; Thompson explores exactly as much as the uncertainty warrants, which
   matters with a 300-calls-a-day budget.
2. **What is the reward, and why divide by (1 + LLM calls)?**
   *Model:* `1 − exp(−gain/(1+calls))`: progress per unit of cost, squashed to 0..1. Dividing by calls
   means a mechanism that gets the same progress with fewer LLM calls is preferred, because calls are
   the scarce resource.
3. **How did you stop the autopilot from rewarding spam?**
   *Model:* Events are weighted (resolving a contradiction or prediction 2.5, extracting a claim
   0.15), cheap events are capped per step, and resolutions add a bonus. Otherwise the bandit learns to
   produce volume. That's Goodhart's law.
4. **Compute: two fields, quality 1 each, similarity 0.9 vs 0.1. Which pair does a DPP prefer, and
   why?**
   *Model:* det = 1 − 0.81 = 0.19 vs 1 − 0.01 = 0.99, so the dissimilar pair, about 5× more likely.
   The determinant is the volume the items span; near-duplicates span almost none.
5. **Why does the router abstain?**
   *Model:* When the two routes score within 0.015, the embedding isn't really deciding. Abstaining
   hands over to the regex instead of guessing, so the learned component only overrides when it's
   clearly better.

---

# Part 5 — RepoIntel: what it is, Hero 1 (indexing into a code graph), Hero 2 (hybrid retrieval) (Day 5)

## 5.1 The 30-second pitch

> "RepoIntel indexes a code repository so that questions about it, from people or from coding agents,
> are answered with evidence instead of guesses. It parses code into a symbol graph with tree-sitter,
> builds three search indexes (keyword BM25, semantic embeddings, and the graph), fuses them with
> Reciprocal Rank Fusion, reranks with a cross-encoder, and only then lets an LLM answer from that
> evidence. It also runs static analyzers, exposes compact LLM-free tools to coding agents over MCP,
> and talks to my second service, ICE, through a client that never fails when ICE is down. On a real
> coding-agent benchmark it cut input tokens by about 30% with 12/12 correct answers."

## 5.2 The architecture (draw this)

```
             ┌──────────────────────── RepoIntel (FastAPI, port 8000) ─────────────────────────┐
 repo        │ INGESTION            KNOWLEDGE                  RETRIEVAL                REASONING │
 (path or ──►│ file_walker.py  ──►  tree_sitter_parser.py ──►  lexical.py (BM25)  ─┐            │
  GitHub)    │ git_parser.py        symbol_extractor.py        dense (embeddings) ─┼─► fusion.py │
             │ incremental.py       graph_builder.py           graph_retriever.py ─┘   (RRF)     │
             │ (AST fingerprints)   embedding_engine.py                               │         │
             │                      vector_indexer.py (chunks)          reranker.py ◄─┘         │
             │                      storage/sqlite_graph_store.py        │                       │
             │ ANALYSIS: ruff, vulture, radon, gitleaks, pip-audit, semgrep  ▼                     │
             │                                                     top-k evidence ──► LLM answer │
             │ BRIDGE: core/bridge/ice_client.py (breaker · outbox · case resolver) ──HTTP──► ICE│
             │ MCP:    core/mcp/server.py (search_code, file_outline, read_lines, grep_code, …)  │
             └──────────────────────────────────────────────────────────────────────────────────┘
 Storage: data/repointel.db (SQLite: nodes, edges, files, findings, repositories) · vector index · BM25 pickles
```

The pipeline that builds all this is `Phase1Pipeline` in `core/knowledge/knowledge_service.py`
(`build_knowledge`, `incremental_update`, `restore_knowledge`).

---

## 5.3 HERO 1 — Indexing a repository into a code graph (incrementally)

### What problem does it solve?
Text search can't answer *structural* questions ("who calls `_emit_event`?", "what breaks if I change
it?"), and re-indexing a whole repository after every edit is slow (parsing, analyzers, and especially
embedding on a laptop CPU).

### Input → steps → output
- **Input:** a repository path or GitHub URL, plus stored include/exclude patterns (e.g. `*repomix*`,
  `data/**`).
- **Steps (full build, `build_knowledge`):**
  1. **Walk files** (`core/ingestion/file_walker.py`): apply include/exclude patterns and record each
     file's SHA-256 `content_hash` and size.
  2. **Parse** each file with **tree-sitter** (`core/parsing/tree_sitter_parser.py`). Grammars for
     Python, JS/TS, Java, Go, Rust, C#, C++ are installed in the workspace venv.
  3. **Extract symbols** (`symbol_extractor.py`): functions, classes, methods, with file and line
     ranges.
  4. **Build the graph** (`graph_builder.py` → `storage/sqlite_graph_store.py`):
     - SQLite tables `nodes(id, qualified_name, entity_type, file_path, source_code, structural_hash)`
       and `edges(source_id, target_id, edge_type)`;
     - edge types include `CONTAINS` (file → symbol) and `CALLS`;
     - indexes on both edge directions so "who calls X" and "what does X call" are fast;
     - since `ce916da` (CHANGELOG 1.9.4), symbol ids are **repo-qualified**, so two repos with a
       function of the same name don't collide.
  5. **Chunk** the code for search (`core/knowledge/vector_indexer.py`): preferably **one chunk per
     symbol** (`_chunk_by_symbol`), falling back to sections (`_chunk_by_section`) or fixed size
     (`_chunk_by_size`, `MAX_CHUNK_TOKENS = 500`). Why by symbol: a chunk should be a meaningful unit;
     cutting a function in half ruins both halves for search.
  6. **Embed** chunks (`embedding_engine.py`) and **build the BM25 index** (`lexical.py`, persisted
     per repo with `pickle`).
  7. **Run analyzers** (ruff, vulture, radon, gitleaks, pip-audit, semgrep). Findings are normalised
     and de-duplicated across analyzers (`_normalize_finding`, `_dedupe_findings` in `main.py`).
- **Steps (incremental update, `incremental_update` → `_apply_delta`):**
  1. Find added, modified and deleted files (from git, or by comparing stored hash and size).
  2. **Skip files whose AST fingerprint didn't change** (`core/ingestion/incremental.py::filter_structurally_modified_files`).
     The fingerprint (`compute_ast_structural_hash`) hashes the tree's node **types and structure**,
     ignoring comments and formatting. So a comment-only edit doesn't trigger re-embedding.
  3. Re-parse and re-analyse **only touched files**; **merge** their new chunks with the surviving ones
     (never wipe the index; FIX-012).
  4. Patch the graph: `remove_file_graph` for touched or deleted files, then `insert_partial_graph`.
     **CALLS/IMPORTS edges are re-resolved against the whole repository** (FIX-GRAPH-01, below).
- **Output:** a queryable graph plus search indexes; e.g. `trace_impact_radius("_emit_event")` returns
  callers at depth 1, 2, 3 …

**Impact analysis** (`SQLiteGraphStore.trace_impact_radius`) is a single SQL **recursive CTE**
(`WITH RECURSIVE blast_radius …`): start from the callers of X, then the callers of those, up to
`max_depth`. It tracks the path so far as a comma-separated string to avoid cycles. A *recursive CTE*
is SQL that repeatedly joins a result with the table until nothing new appears, i.e. a graph walk
inside the database.

### Bug stories that prove you own it
1. **FIX-GRAPH-01: incremental updates eroded the call graph** (CHANGELOG 1.9.1).
   - Symbol ids carried line numbers. When a file changed, `remove_file_graph` dropped every edge
     touching its old nodes, including calls *into* it from unchanged files, and calls were
     re-resolved from the changed files only.
   - Impact analysis on ICE's `_emit_event` found **1 caller module of 16**; the live graphs had lost
     about **45%** of their CALLS edges. Repair: RepoIntel 762 → 1382, ICE 1518 → 2601 edges.
   - Fix: `_apply_delta` resolves CALLS/IMPORTS over the whole repository (parsing only; analysis and
     embedding stay touched-only).
   - Test `tests/unit/test_incremental_call_graph.py` fails without the fix.
2. **Cross-repo contamination:** counting over the whole `nodes` table mixed repositories. All graph
   queries are scoped through `SQLiteGraphStore._repo_symbol_ids(repo_id)`, which follows `CONTAINS`
   edges from the repo's `file:<repo>:` nodes. Since `ce916da` the ids themselves are repo-qualified.
3. **Excluded files came back:** an incremental update pulled excluded folders back in. Now each
   repo's include/exclude patterns are stored and re-applied on every update and self-audit run.

### Why this design, and the alternatives

| Choice | Alternative | Why this |
|---|---|---|
| tree-sitter | Python `ast` | `ast` parses only Python; tree-sitter does many languages with one API and tolerates broken code |
| tree-sitter | Regex | Regex can't tell a definition from the same text in a comment or string, or handle nesting |
| SQLite graph + recursive CTE | Neo4j (a graph database) | Traversals here are shallow (depth ≤ 3–5) and per repo; SQLite needs zero operations work and ICE can read the same file read-only. Neo4j earns its cost for deep traversals over huge graphs |
| AST fingerprint skip | Re-embed every modified file | Embedding is the slow step on CPU; comment and formatting edits are common |

### Honest limits (one of them found while preparing this guide)
- **The AST fingerprint is "text-blind".** Reading `compute_ast_structural_hash`: for tree-sitter
  nodes it hashes only node *types* and child types, not identifier names or literal values. So
  changing `timeout = 30` to `timeout = 60`, or renaming a variable, yields the **same** fingerprint,
  and that file's re-index would be skipped as "comments/formatting only". Worse, once a file's stored
  hash is the `ast:` fingerprint, the filesystem delta only notices a size change, and `30` → `60` has
  the same size. **Not yet confirmed by a test**; the fix would be to include leaf token text
  (identifiers and literals) in the hash. In an interview: "I found this reviewing my own code; it's
  the next fix."
- The code calls it a "Merkle hash". Strictly, it hashes a serialised walk of the whole subtree; it
  doesn't combine child hashes. The *skip unchanged parts* idea is Merkle-like.
- Graph edges come from name resolution, not type inference. Dynamic calls (`getattr`, callbacks) are
  missed, as with any static call graph.

### What breaks if you remove it
- No graph: no "who calls / what breaks" answers, and no graph retriever.
- No incremental path: every edit re-embeds the whole repo (minutes on CPU).
- No whole-repo call re-resolution: the graph silently erodes (the 45% story).

---

## 5.4 HERO 2 — Hybrid retrieval: BM25 + embeddings + graph → RRF → rerank

### What problem does it solve?
Each kind of search fails differently:
- **Keyword (BM25)** finds exact names (`ICE_BREAKER_COOLDOWN`) but misses synonyms ("stop calling a
  dead server" won't match `circuit_breaker`).
- **Dense (embeddings)** finds meaning but is weak on exact rare identifiers.
- **Graph** finds structure (callers, contents) that neither text method sees.

Combining them covers each one's blind spots. This is called **hybrid search**.

### Input → steps → output (`core/retrieval/retrieval_service.py::RetrievalComponent.execute_step_4`)
- **Input:** `repo_id`, a query (e.g. "where is the outbox flushed?"), `top_k`.
- **Steps:**
  1. `hybrid_retrieve` (`core/retrieval/fusion.py`) runs **three retrievers in parallel threads**
     (`ThreadPoolExecutor(max_workers=3)`), each asked for 50 results. Total latency ≈ the slowest
     one, not the sum.
     - **Lexical** (`lexical.py`, `rank_bm25.BM25Okapi`) with a **code-aware tokenizer**
       `tokenize_code`: splits camelCase, snake_case and kebab-case, so `flushOutbox` and
       `flush_outbox` both match "flush outbox".
     - **Dense**: cosine search over chunk embeddings (`NumpyFlatIndex`, exact).
     - **Graph** (`graph_retriever.py`): `extract_symbol` pulls a likely symbol from the query
       (backticks, then CamelCase, then snake_case), then the graph store walks its neighbourhood
       (depth 3).
  2. Each retriever is wrapped in `_safe()`: if one throws, it returns `[]` and **the others still
     fuse**. This is graceful degradation.
  3. **RRF** (`reciprocal_rank_fusion`, `RRF_K = 60`): for every list and rank r (starting at 1),
     `score[chunk] += 1 / (60 + r)`. Sort, then keep `top_k × 2` as head-room for the reranker.
  4. **Exact-symbol fast path** (`_exact_symbol_fast_path`): if the query names a symbol and the #1
     fused result *is* that symbol, with a clear lead (≥ **1.15×** the #2 score) or few enough results,
     skip the reranker entirely. A pure optimisation.
  5. Otherwise **rerank** (`core/retrieval/reranker.py::Reranker.rerank`): only the head
     (`RERANK_MAX_CANDIDATES` = 16), passages cut to `RERANK_MAX_CHARS` = 1200, query truncated to 512
     tokens. A **fallback ladder**: FlashRank → AnswerAI → the PyTorch cross-encoder
     `cross-encoder/ms-marco-MiniLM-L-6-v2` → if no model loads, **keep the fused order**. A failed
     FlashRank load is remembered for `RERANK_RETRY_SECONDS` (600 s), so it isn't retried on every
     query.
- **Output:** the top-k evidence chunks (file, lines, symbol, score, which retriever found them),
  e.g. #1 `core/bridge/ice_client.py::_Outbox.drain`.

### RRF by hand (do this on paper)
Doc A is ranked 1st by BM25, 3rd by dense, absent from graph. Doc B is 2nd by BM25, 1st by dense,
1st by graph.
- A = 1/61 + 1/63 = 0.01639 + 0.01587 = **0.0323**
- B = 1/62 + 1/61 + 1/61 = 0.01613 + 0.01639 + 0.01639 = **0.0489** → **B wins**.

Agreement across retrievers beats being #1 in one. k = 60 flattens the curve: rank 1 vs rank 2 is
only 1/61 vs 1/62. k = 60 is the constant from the original paper (Cormack, Clarke & Büttcher,
SIGIR 2009).

### BM25 at "explain it" level
score(D, Q) = Σ over query words q of **IDF(q) · f(q,D)·(k1+1) / (f(q,D) + k1·(1 − b + b·|D|/avgdl))**
- f(q,D) = how often q appears in document D;
- IDF(q) = rare words count more;
- |D|/avgdl = long documents are normalised (b ≈ 0.75);
- k1 ≈ 1.2–2 = **saturation**: the 10th repeat adds far less than the 2nd.

One line: "BM25 is TF-IDF with term-frequency saturation and length normalisation."

### Why this design, and the alternatives

| Alternative | Why not |
|---|---|
| Embeddings only ("just use a vector DB") | Weak on exact identifiers and rare tokens, which dominate code questions |
| BM25 only (grep-like) | Misses meaning and synonyms; no structure |
| Weighted sum of raw scores | BM25 scores (e.g. 12.7) and cosine (0.83) are on different scales; you'd need normalisation and tuning. RRF uses ranks only: no tuning, robust, and handles unequal list lengths and a dead retriever |
| Rerank everything with a cross-encoder | Too slow: the code comment records MiniLM-L-12 taking ~15 s for 20 passages of 2048 chars on this laptop (FIX-UI-11). Hence: cheap retrieval first, expensive rerank on ≤16 short passages, skipped when unambiguous |
| Approximate index (FAISS HNSW/IVF) | Below ~10k vectors exact search is fast enough and has perfect recall. Switch to ANN at large scale |

### Trade-offs and honest limits
- **Reranker model:** the code default for FlashRank is `ms-marco-MiniLM-L-12-v2`. Setting
  `FLASHRANK_MODEL=ms-marco-TinyBERT-L-2-v2` is described in the code and `.env.example` as "~60×
  faster (slightly less precise)". That figure is a **comment, not a results file**; say "documented as
  roughly 60× faster" rather than "we measured 60×".
- **Embedding model in this workspace:** `.env` sets `all-MiniLM-L6-v2` (384-d) for both code and
  docs. The code's default is UniXcoder (768-d), and with no model it falls back to a deterministic
  hashed-word vector so the system still works offline (with poor semantic quality).
- **Graph hits fuse separately:** graph results enter RRF as their own items (ids `graph::…`), so RRF
  "agreement" mostly accumulates between BM25 and dense, which share chunk ids. Graph hits add
  structural candidates rather than boosting text hits.
- One uvicorn worker on Windows: about 40–50 req/s ceiling on `/api/v1/health` (workspace
  `CLAUDE.md`).

### What breaks if you remove each piece
- **Remove BM25:** exact names (config keys, error codes) get missed.
- **Remove dense:** concept questions fail.
- **Remove graph:** no caller/callee candidates.
- **Remove RRF:** you'd need fragile score normalisation.
- **Remove `_safe`:** one failing retriever kills every query.
- **Remove the reranker caps:** a query takes ~15 s on a laptop.
- **Remove the fast path:** symbol lookups pay reranker cost for nothing.

## Day 5 self-check
1. **Why RRF instead of adding the scores?**
   *Model:* The scores are on different scales: BM25 is unbounded, cosine is −1..1. Adding them is
   meaningless without normalisation, which needs tuning and breaks when distributions shift. RRF uses
   only ranks, `1/(60+rank)` summed across lists, so agreement wins and no tuning is needed. It also
   survives a retriever returning nothing.
2. **Why tree-sitter and not Python's `ast`?**
   *Model:* `ast` only parses Python. tree-sitter gives one API for Python, JS/TS, Go, Rust, Java,
   C#, C++, and still produces a tree for code with syntax errors.
3. **Tell me about a bug you found in the indexer.**
   *Model:* The call-graph erosion: incremental updates dropped edges into changed files and only
   re-resolved calls from the changed files, so ICE's `_emit_event` showed 1 caller module out of 16,
   and about 45% of CALLS edges were gone. I re-resolve calls across the whole repo on each update (it
   is parsing only, so it's cheap), and a regression test fails without the fix.
4. **Why exact vector search?**
   *Model:* One repository is well under ~10k chunks; exact cosine is fast enough there and has
   perfect recall. Approximate indexes like HNSW pay off at much larger scale; FAISS is picked up
   automatically if installed.
5. **What does the fast path do, and why is it safe?**
   *Model:* If the query names a symbol and fusion already ranks exactly that symbol first with a 15%
   lead, the reranker can't improve the answer, so it's skipped. It only fires on an exact name match
   at #1.

---

# Part 6 — RepoIntel Hero 3: compact, LLM-free MCP tools for coding agents (Day 6, first half)

### What problem does it solve?
A coding agent (Claude Code, Antigravity) exploring a codebase with grep and whole-file reads fills its
context window with text it doesn't need. That costs tokens (the user's usage limit) and focus.
RepoIntel's index already knows where things are, so the agent can ask for exactly the few relevant
lines.

### Input → steps → output (`core/mcp/server.py`)
- **Input:** an MCP `tools/call` over stdio, e.g.
  `{"name": "search_code", "arguments": {"repo_id": "...", "query": "where is the outbox flushed", "top_k": 5}}`.
- **The tools** (the "core six" are `CORE_TOOLS`):

  | Tool | Does | LLM call? |
  |---|---|---|
  | `search_code` | the full hybrid retrieval of Part 5 (`ToolExecutor._search_code` → `execute_step_4`), `top_k` capped at 15 | no |
  | `grep_code` | exact regex/literal over indexed files, grouped by file as `"line: text"` | no |
  | `read_lines` | an exact line range, at most **400** lines per call; accepts `start`/`end`/`path` aliases | no |
  | `file_outline` | functions/classes/signatures without bodies | no |
  | `find_symbol_references` | who calls X, grouped by file (from the graph) | no |
  | `get_impact` | direct + indirect callers (depth ≤ 3), capped with an `omitted` count | no |
  | `query_repository` and others | full RAG answer, findings, ICE tools | some do |
- **Steps inside:**
  1. Dispatch to `ToolExecutor` (`core/agent/tools.py`).
  2. File-only tools **skip loading the vector index** (`needs_index=False`).
  3. Results are compacted.
  4. File paths are resolved and must stay inside the repo root (`candidate.resolve()` then
     `is_relative_to(root)`), which blocks `../../.env`-style path traversal.
- **Output:** short plain JSON text, e.g. callers of `_emit_event` grouped by file: 1,602 characters.

### The fixes that made it compact (CHANGELOG 1.9.1 / 1.9.2; each is a good story)
- **FIX-MCP-06: graph tools returned raw storage rows.** `find_symbol_references` dumped every impact
  row and computed a whole architecture summary for one number: **42,433 characters (~12k tokens)** for
  `_emit_event`. Now: direct callers grouped by file, counts, and callees. **1,602 characters (−96%)**,
  same 19 caller files. `grep_code` grouping: 5,486 → 2,688 characters (−51%).
- **FIX-MCP-03: file-only tools loaded the whole vector index**, and `grep_code` re-walked and
  re-hashed the tree. The first call of a fresh session took **312 s**. Now `grep_code` takes 0.6 s.
- **FIX-MCP-04: slow startup.** The server imported heavy pipelines before answering `initialize`
  (~6 s, 9–25 s under load); a client reported "MCP servers failed to connect". Lazy imports: 0.6 s.
- **FIX-MCP-05: `read_lines` ignored `start`/`end`/`path`** and silently returned the file from line 1
  (8.9k characters of the wrong lines).
- **FIX-MCP-07: core tools load up front.** Claude Code hides MCP tools behind a `ToolSearch` step that
  costs a whole extra turn (~38k tokens, because the full context is re-sent every turn). The six core
  tools carry `_meta: {"anthropic/alwaysLoad": true}` (~600 tokens of schemas). Turning on loading of
  *all* deferred tools instead was measured to be worse: +33% input tokens, because the fixed context
  grew from ~38k to ~61k tokens on every turn.
- **The stdio rule:** logs go to stderr (`LOG_STREAM=stderr` is set at the top of the server), because
  stdout carries the protocol.

### The measured result, stated exactly (this is where people over-claim; don't)
Source: `repointel-ai-2/benchmarks/agent_ab/results/summary_v192.md` and CHANGELOG 1.9.2.
- **Setup:** a real headless Claude Code session per run (Sonnet), fresh each time; 6 hard questions
  that *describe behaviour without naming the identifier*, × 2 repeats; answers graded automatically
  against keys checked in the code. Arm `none` = Read/Grep/Glob only. Arm `guided` = RepoIntel's tools,
  with the prompt asking the agent to use them first. Edits, shell, web and sub-agents disabled in both
  arms.
- **Result:**
  - 12/12 correct in both arms;
  - mean input tokens per run **118,159 vs 169,550 → −30%** (paired: −23% mean, −29% median);
  - **fewer tokens in 7 of 12 pairs**;
  - turns 3.5 vs 5.0; output tokens 787 vs 1,039; same time (76 s vs 75 s).
- **Per task:** big wins on H3/H4/H5 (e.g. H5 234,648 → 81,700); roughly break-even or slightly worse
  on H1/H2/H6.
- **The earlier "92% fewer tokens"** (`scripts/measure_mcp_savings.py`, 6 questions, 17k vs 218k
  tokens; right file 5/6 vs 3/6) was a **simulation** against a pessimistic baseline that reads whole
  files. Against careful line-range reads the saving is more like 30–60% (`REPOINTEL_INTERVIEW.md`).
  Lead with the real-agent −30%.

**The honest one-liner:** "On a real coding agent, same model, fresh sessions: same accuracy (12/12),
about 30% fewer input tokens on average, with the gain concentrated on questions that grep can't find
by name. On questions where the identifier is obvious, it's roughly break-even."

### Why this design, and the alternatives
| Alternative | Why not |
|---|---|
| Expose only `query_repository` (an LLM answer) | Costs an LLM call per question, adds latency, and the agent can't verify; raw evidence is what an agent needs |
| REST only | Every agent would need custom glue; MCP gives tool discovery (`tools/list`) for free. REST still serves the dashboard and ICE |
| Return full rows / whole files | That is exactly what burned 42k characters per lookup |

### What breaks if you remove it
Agents fall back to grep + whole-file reads: more turns, more tokens, and missed indirect callers
(grep doesn't follow call chains). Without the compaction fixes, a single symbol lookup costs about
12k tokens.

---

# Part 7 — The bridge between the two projects (Day 6, second half)

This is the distributed-systems section. Interviewers probe it hard because it's where real systems
fail.

## 7.1 The topology
```
 RepoIntel :8000 ── HTTP (ICE_URL=http://127.0.0.1:8001) ──► ICE :8001
     IceClient (breaker · outbox · case resolver)
 ICE ── HTTP (REPOINTEL_URL) ──► RepoIntel   (app/mcp/repointel_bridge.py: MCP → REST → SQLite fallback)
 ICE ── read-only SQLite ──► repointel-ai-2/data/repointel.db   (case_engine/repointel_client.py, mode=ro)
```

## 7.2 The fallback rules (non-negotiable; from the workspace `CLAUDE.md`)
1. RepoIntel must never fail because ICE is unreachable, and ICE must never fail because RepoIntel's
   HTTP server is down.
2. Fallbacks must **not invent state**: no fake ids, no `created: true`, no made-up confidence. They
   are tagged `"source": "offline_fallback"`.
3. Offline writes are **queued, not dropped, and not reported as done**.
4. Fallback output is never written into ICE as evidence.
5. The SQLite link is **read-only**; ICE never writes RepoIntel's database.

**Why rule 2 matters:** if a fallback returned `{"created": true, "id": "case_123"}` while ICE was down,
the caller would build on a case that doesn't exist. That is a lie that surfaces later as a mysterious
bug. An honest "offline" status lets the caller decide.

## 7.3 HERO (shared) — `IceClient` (`repointel-ai-2/backend/app/core/bridge/ice_client.py`)
**One client does all HTTP to ICE.** The rule is "never add a second httpx client; extend
`IceClient`", so breaker, outbox and case resolution apply everywhere.

### 7.3.1 Circuit breaker with a half-open single probe
States, exactly as implemented:
- **Closed** (`_breaker_open_until == 0`): every call is admitted.
- **Open:** on a **transport error** (connection refused, timeout), `_trip()` sets
  `_breaker_open_until = now + ICE_BREAKER_COOLDOWN` (default **5 s**). Until then `_admit()` returns
  "not admitted" immediately. Calls return a fallback in about **5 ms** (measured) instead of waiting
  on a dead server.
- **Half-open:** after the cooldown, `_admit()` lets exactly **one probe** through using a
  **non-blocking lock** (`self._probe_lock.acquire(blocking=False)`). Concurrent callers fail to get the
  lock and short-circuit. The probe's connect timeout is `ICE_CONNECT_TIMEOUT` (**1 s**). If it reaches
  ICE, `_end_probe` closes the breaker; if not, it trips again.
- **Why one probe:** otherwise 40 waiting requests all retry the moment the cooldown ends, the
  **thundering herd**, and knock a recovering service back down. Each would also pay the connect
  timeout.
- **Design note to volunteer:** this breaker trips on the **first** transport error (no "N failures in
  a row" threshold). For a local sibling service that's reasonable: a refused connection means it's
  down, not flaky. Over a real network you'd add a failure threshold. Only transport errors trip it;
  an HTTP error response means ICE is up.

### 7.3.2 Durable outbox (`_Outbox`, file `<REPOINTEL_DATA_DIR>/ice_outbox.jsonl`)
- **JSONL** = one JSON object per line.
- **What gets queued:** writes that fail with a transport error, **5xx** or **429** → `append(kind, payload)`
  → status `queued_offline`, with the outbox id.
- **What doesn't:** a **4xx** (other than 429) means *our request is wrong* → returned as
  `status: rejected`, never queued. Retrying a bad request forever is pointless and would clog the
  queue.
- **Bounded:** above `ICE_OUTBOX_MAX` (10,000) the **oldest** items are dropped **with a logged
  warning**, never silently.
- **How writes happen (precise; corrects older notes):**
  - **Appending** a new item is a plain append of one line under a thread lock. A crash mid-append
    could leave one half-written line; `_read()` skips a corrupt line with a warning instead of
    failing the whole file. That's why JSONL suits this: damage is limited to one line.
  - **Rewriting** the file (after trimming or flushing) is **atomic**: write a temp file named with the
    pid and thread id, then `os.replace()`.
- **Flush** (`drain(sender)`, called by `flush_outbox()`, via `POST /api/v1/ice/outbox/flush` or
  automatically after auto-ingest when ICE is reachable):
  1. Take a snapshot of up to 500 items under the lock, then **release the lock**. Holding a lock
     across network calls would block every writer.
  2. Replay in order. `sent` → done; `drop` (ICE answered 4xx on replay) → done; transport failure →
     **stop** ("ICE went away mid-flush: stop hammering it").
  3. Re-take the lock, **re-read the file fresh**, and remove only finished ids. Items appended
     *during* the flush survive.
- **Known limit:** the outbox is per process. With several uvicorn workers, only one process should
  replay a given file.
- **Idempotency question:** replay may resend something ICE partly processed. ICE's evidence ingestion
  clusters exact and near-duplicates (Part 3), and contradiction inserts are idempotent. Honest: not
  every ICE route is idempotent. Idempotency keys per outbox item would be the full fix.

### 7.3.3 Case resolution and caching
- ICE ids look like `case_<12 hex>`.
- Placeholders (`case_default`, `default`, `""`, None) resolve, in order, to `ICE_DEFAULT_CASE_ID`,
  then a case titled `ICE_DEFAULT_CASE_TITLE` ("RepoIntel workspace").
- That case is **created only on the first write, never on a read**: a read must not have side
  effects.
- With a `repo_id`, the target is the case "RepoIntel: <repo_id>".
- Hits are cached; misses on reads are cached for `ICE_CASE_MISS_TTL` (30 s).

### 7.3.4 Measured (workspace `CLAUDE.md`, 2026-11-28, ICE without a database)
- 2000 mixed cross-service requests at concurrency 40: **0 errors, p50 258 ms, p95 896 ms**, ~111 req/s.
- ICE down: **1000 of 1000** RepoIntel writes queued to the outbox; bridge calls ~**5 ms** once the
  breaker is open.
- `scripts/integration_smoke.py` checks health, wiring, the route contract, writes (round trip or
  outbox), hostile inputs and a concurrent stress run.

## 7.4 The ICE side
- **Read-only SQLite** (`case_engine/repointel_client.py::RepoIntelClient`): opens
  `file:…/repointel.db?mode=ro` with a busy timeout (`REPOINTEL_DB_TIMEOUT`, 5 s). ICE *physically
  cannot* write it. The shared contract is RepoIntel's table names (`nodes`, `edges`, `findings`,
  `repositories` …). **Risk:** renaming a RepoIntel column can break ICE with no error at build time.
  Hence the checklist rule "grep `repointel_client.py` before changing the schema".
- **`get_file_snippet` is a security boundary:** it refuses path traversal (`..`), drive letters, UNC
  paths (`\\server\share`), symlink escapes, and secret files (`.env*` except `.env.example`, keys,
  credentials, `*.db`), and caps reads at **2000 lines** (`_MAX_SNIPPET_LINES`). Tests are in
  `ice/tests/unit/test_integration_hardening.py`.
- **Webhook `POST /api/v1/repointel/event`:**
  - With a real `case_id`, HIGH/CRITICAL `FindingDetected` and `TestFailed` events become
    `TOOL_RESULT` evidence through `case_engine`.
  - Without a `case_id`, they are only *flagged*.
  - An unknown case returns `error` with **HTTP 200**, so RepoIntel does **not** retry (retrying can't
    fix it).
  - A missing database returns **503**, so RepoIntel's outbox retries later. The status codes are
    chosen to drive the other side's retry logic. Mention that.
- **`app/mcp/repointel_bridge.py`:** tries MCP, then RepoIntel REST, then the SQLite file: three
  tiers of fallback.

## 7.5 Contract test (catches integration drift before runtime)
`repointel-ai-2/backend/tests/unit/test_ice_bridge_contract.py::test_every_client_call_exists_in_ice_openapi`
loads ICE's FastAPI app in a subprocess, reads its **OpenAPI** spec, and fails if any `(method, path)`
that `IceClient` emits doesn't exist in ICE. This is a *consumer-driven contract test*: the consumer
(RepoIntel) states what it needs from the provider (ICE). Run it after changing either side's routes.

## 7.6 Why this design, and the alternatives
| Alternative | Why not (here) |
|---|---|
| Plain HTTP calls with try/except | Each call site handles failure differently; no protection from a dead service (6–8 s hangs on Windows `localhost`) |
| Redis/Celery or Kafka as the queue | Extra infrastructure on a 16 GB Windows laptop for a single-user tool. A bounded JSONL outbox gives durability with zero dependencies. Switch when you have several servers (or use a Postgres queue with `SKIP LOCKED`) |
| Retry everything | Retrying a 4xx forever clogs the queue; 4xx is rejected immediately |
| ICE writing into RepoIntel's DB | Two writers to SQLite, plus schema coupling both ways; read-only keeps ownership clear |

## 7.7 What breaks if you remove it
- **No breaker:** every call to a down ICE waits for the timeout; with 40 concurrent requests RepoIntel
  stalls.
- **No half-open single probe:** a thundering herd hits a recovering ICE.
- **No outbox:** findings are lost while ICE is down, or (worse) reported as delivered.
- **No 4xx rejection:** bad requests loop forever.
- **No contract test:** a renamed ICE route silently breaks RepoIntel until runtime.

## Day 6 self-check
1. **Walk me through the circuit breaker's states.**
   *Model:* Closed: everything goes through. A transport error trips it to open for 5 s; calls return
   an honest offline fallback in about 5 ms. After the cooldown it's half-open: exactly one request
   gets a non-blocking lock and probes with a 1 s connect timeout while the others still
   short-circuit. Success closes it; failure re-opens it.
2. **Why queue a 503 but reject a 400?**
   *Model:* 503 means ICE is temporarily unable, so the same request can succeed later; queue it. 400
   means my request is malformed, so it will fail identically forever; return `rejected` so the caller
   sees it and the queue stays clean.
3. **What happens to items added while a flush is running?**
   *Model:* The flush works on a snapshot, without holding the lock during network calls. At the end it
   re-reads the file and removes only the ids it finished, so new items survive.
4. **Your token-saving claim: defend it.**
   *Model:* Real headless Claude Code sessions, the same model, 6 hard questions × 2: both arms 12/12
   correct, about 30% fewer input tokens on average (−23% paired mean, −29% median), fewer tokens in 7
   of 12 pairs. Big wins where grep can't find the code by name, break-even where it can. The arm was
   "guided": the prompt asks the agent to use the tools.
5. **Why does the ICE webhook return 200 for an unknown case?**
   *Model:* Because retrying can't fix an unknown case, and a 5xx would make RepoIntel's outbox retry it
   forever. A missing database returns 503 precisely so that RepoIntel *does* retry. The status code
   is a signal to the other side's retry logic.

---

# Part 8 — Mock interview day (Day 7)

Do this out loud, ideally recorded. Read a question, answer without notes, then compare.

## 8.1 "How much of this did AI write?" (you will be asked; never lie)
> "Most of the code was written by AI coding agents from my requirements. I treat them as
> implementation leverage. What I own is the architecture, the invariants, and the verification.
> I set the rules (one write path through `case_engine` so every change is logged; fallbacks never
> invent state; the read-only SQLite link), I built the benchmarks that tell me what works, and the
> failures I found are how I know the system. For example: the event-sequence race fixed with a
> per-case advisory lock; one global LLM circuit breaker that blocked healthy providers; benchmark
> leakage, whose numbers I withdrew; the call graph losing 45% of its edges on incremental updates.
> I can show you exactly where each of those lives."

Then **prove it** by being able to point at: `_emit_event` (lock), `detect_contradiction` (funnel),
`autopilot.reward`, `fusion.reciprocal_rank_fusion`, `IceClient._admit` / `_Outbox.drain`.

## 8.2 Trap questions with model answers
1. **"Why not just put everything in a vector database (Pinecone, Chroma) and do RAG?"**
   A vector DB only answers "what is similar". ICE needs provenance, versioned hypotheses,
   contradictions, an audit log and transactions, and embeddings are weak at negation ("healthy" ≈
   "unhealthy"). For code, vectors miss exact identifiers. So: Postgres + pgvector for ICE (vectors next
   to transactional state), and hybrid BM25 + vectors + graph for RepoIntel.
2. **"Why not LangChain / LangGraph / CrewAI?"**
   The hard parts here are explicit control: per-case locks, a single write path, per-provider
   breakers, idempotent inserts, independent judges. Frameworks hide control flow and state. The
   autopilot is a blackboard where new mechanisms plug in with a trigger and a learned scheduler;
   LangGraph wires edges by hand. For a standard three-step support bot I'd happily use LangGraph.
3. **"How do you know your benchmarks aren't grading themselves?"**
   I hit exactly that: a run with benchmark examples in prompts and self-grading. I withdrew its
   numbers, added a leak test that fails if examples appear in prompts, use a judge from a different
   model family and record judge and detector models per run, and run evals on a separate `ice_eval`
   database.
4. **"What happens when an LLM provider goes down or rate-limits you?"**
   Each provider has its own breaker, so one bad key doesn't block the others. Auth or billing errors
   quarantine that provider for an hour. Rate limits wait for the provider's hinted reset (up to 120 s)
   instead of degrading quality. Each stage has a deterministic fallback so the pipeline never crashes.
   Honest: with *no* LLM at all, contradiction detection finds 0/5, so capacity is a quality issue.
5. **"What's the weakest part of your system?"**
   End-to-end contradiction recall is 2/5, because extraction paraphrases conflicts away. Many ICE
   mechanisms aren't quality-measured yet. The autopilot hasn't run continuously inside the live API.
   Discovery is 3/8. And in RepoIntel I recently noticed the AST fingerprint ignores identifier and
   literal text, so some real edits could be skipped by incremental indexing. That's my next fix.
6. **"How would this scale to a team or company?"**
   - RepoIntel: several uvicorn workers, but the rate limiter and outbox are per process, so I'd move
     the limiter to Redis (`RedisTokenBucket` already exists in `app/api/security.py`) and the outbox
     to a Postgres queue with `SKIP LOCKED`. Then approximate vector search (HNSW/IVF) past ~10k chunks
     per repo, and Postgres instead of SQLite once several writers exist.
   - ICE: Postgres already handles concurrency; the per-case lock serialises only same-case writes.
7. **"Why advisory lock instead of SERIAL?"** See Day 2 Q1.
8. **"Why RRF?"** See Day 5 Q1.
9. **"What is idempotency and where do you need it?"** Doing something twice equals doing it once.
   Needed wherever things repeat: investigation cycles re-run, workers race, the outbox replays.
   Contradiction inserts use a normalised pair key with `ON CONFLICT DO NOTHING`; evidence ingestion
   clusters duplicates. Not every route is idempotent yet; per-item idempotency keys would complete it.
10. **"Why Thompson sampling and not a fixed schedule?"** See Day 4 Q1.
11. **"Unit vs integration tests here?"** Unit tests mock the DB and LLM and run in seconds (ICE's
    `tests/conftest.py` even turns the semantic router off so no model loads). Integration tests use a
    real Postgres database `ice_test`, never the live one. Evals use `ice_eval`.
12. **"What would you remove if you had to simplify?"** The experimental reasoning modules that are
    off by default in the cycle (induction, workspace, …) are behind flags. I'd keep the four planes,
    the event log, the contradiction funnel, hybrid retrieval and the bridge, because those are measured
    and load-bearing.

## 8.3 Tech stack: "why this and not that" (one table to memorise)
| Choice | Instead of | Why | When I'd switch |
|---|---|---|---|
| FastAPI | Django / Flask | Native async, Pydantic validation, automatic OpenAPI (which powers the contract test) | A content site with an admin UI: Django |
| Postgres + pgvector (ICE) | Separate vector DB + SQL DB | One transactional store: no dual-write sync bugs | 10M+ vectors: a dedicated vector DB |
| SQLite (RepoIntel) | Postgres | One writer, zero setup, shareable read-only | Multiple writers or servers |
| asyncpg with `$1` SQL | An ORM | Explicit SQL, no hidden queries, explicit casts; injection-safe parameters | A large team with CRUD-heavy code |
| tree-sitter | `ast` / regex | Many languages, error-tolerant | — |
| BM25 + embeddings + graph + RRF | Embeddings only | Code needs exact names and structure | — |
| Local models (bge, NLI, FlashRank) | Hosted embedding/rerank APIs | Free, offline, private code stays local; trade-off: slow on CPU, mitigated by caps | When latency matters more than cost and privacy |
| LiteLLM + own per-provider breakers | One vendor SDK | Many free providers behind one interface; no lock-in | A paid single provider with an SLA |
| JSONL outbox | Redis/Celery/Kafka | Zero infrastructure on a laptop | Multiple servers |
| Streamlit (ICE UI), vanilla JS (RepoIntel dashboard) | React/Next.js | No build step; backend changes ship instantly | A multi-user product UI |
| MCP (stdio) + REST | REST only | Agents discover tools natively | — |

**The rule behind all of them:** run reliably on one 16 GB laptop, with zero paid lock-in,
transactional or outbox safety, and measured benchmarks. Add infrastructure only when scale demands
it.

## 8.4 Supporting parts: one sentence each (enough if asked)
- **RepoIntel analyzers:** ruff (incl. Bandit-derived rules), vulture, radon, gitleaks, pip-audit,
  semgrep; findings normalised and de-duplicated across analyzers.
- **Auditor** (`audit_analyzer.py`): finds entities that can be created but never removed, and APIs
  with no auth; regression-tested.
- **Self-audit** (`SELF_AUDIT_INTERVAL_HOURS`, default 24): re-indexes local repos and reports new and
  resolved findings to `data/reports/`.
- **Improvement Lab** (`core/lab/`, beta): proposes a patch (via aider), runs guards and tests, needs a
  human Apply, can Revert byte-for-byte. It can't edit guard, rule or benchmark files (anti-Goodhart).
- **Security points:**
  - an agent tool once ran an ingested repo's tests with the server's API keys in the environment;
    now that's off unless `AGENT_RUN_TESTS=1`, and then it runs in a scrubbed sandbox copy;
  - path-traversal guards on file reads;
  - `REQUIRE_AUTH` on write routes;
  - every server string in the dashboard is escaped with `esc()` (XSS prevention).
- **ICE goals:** a research case holds goals with maturity checked against RepoIntel's code. Two
  maturity checks without improvement automatically trigger discovery for that goal (at most once a
  day).
- **Autonomy dial** `AUTONOMY_LEVEL` 0–10: gates the autopilot and auto-approval/execution of actions.
- **ICE MCP compact mode** (`ICE_MCP_MODE=compact`): 9 tools instead of 92, about −88% schema size.
  Its benchmark numbers were withdrawn (leakage), so cite only the schema-size reduction.
- **Origin:** ICE grew out of an earlier personal agent-memory experiment. The old `engine/` modules
  stay importable but aren't the investigation core.

## 8.5 Five-minute demo script (if you can show your screen)
Start both servers first: `.\scripts\start-both.ps1` (ICE needs Docker `ice-pgvector` running for
real persistence).
1. **0:00–0:30, the problem.** "AI chats forget investigations; coding agents burn tokens grepping.
   Two services, one for each."
2. **0:30–2:00, RepoIntel (http://127.0.0.1:8000).** Show an indexed repo. Run a search or an impact
   lookup for `_emit_event`: grouped callers, no LLM call. Show the findings list.
3. **2:00–4:00, ICE (http://127.0.0.1:8501, Streamlit).** Case overview → evidence (with sources and
   duplicate clusters) → hypotheses → the event timeline ("why did ICE believe X on Tuesday") → the
   discovery page (fields picked, cited mechanism cards).
4. **4:00–5:00, resilience and honesty.** Stop ICE, trigger a RepoIntel write: it returns
   `queued_offline` and appears in `ice_outbox.jsonl`. Start ICE, call `POST /api/v1/ice/outbox/flush`.
   Close with the measured numbers *and* the limits (−72.6% calls, 2/5 recall, −30% tokens with
   break-even on easy questions).

## 8.6 Rescue moves when you're stuck
- "Let me draw it." Draw the four planes, or the retrieval funnel, or the breaker states. Drawing
  buys time and shows structure.
- "I don't remember the exact constant; it's an env var in `<file>`, and the reasoning is …"
  Reasoning beats a number.
- "That's not measured yet; here's how I'd measure it": layer 1 (alone, correct inputs), layer 2
  (real upstream), layer 3 (remove it and see if the end result changes).

---

# Part 9 — Glossary (every tool and term used in this guide)

| Term | What it is |
|---|---|
| **Abstain** | Return "don't know" (None) instead of guessing when confidence is low (router, `decide()`) |
| **Advisory lock** | A Postgres lock on a number you choose rather than on a row; `pg_advisory_xact_lock` releases at transaction end |
| **aider** | An open-source AI coding tool, used by the Improvement Lab to draft patches (own venv `.venv-aider`, Python 3.11) |
| **API** | The set of operations a program exposes to other programs |
| **arXiv / OpenAlex / Semantic Scholar** | Free scholarly paper databases with search APIs |
| **AST** | Abstract Syntax Tree: code as a tree of constructs |
| **async / await** | Python syntax to wait for I/O without blocking other work |
| **asyncpg** | Fast async Postgres driver for Python; `$1` placeholders |
| **Atomic write** | Write a temp file, then `os.replace` it over the target: all-or-nothing |
| **Autopilot** | ICE's learning scheduler that picks (case, mechanism) via Thompson sampling |
| **Autonomy dial** | `AUTONOMY_LEVEL` 0–10, gating what ICE may do on its own |
| **Bandit (multi-armed)** | Choosing repeatedly among options with unknown payoff, balancing explore/exploit |
| **Bandit (the tool)** | A Python security linter; its rules are included in ruff |
| **Beta distribution** | A belief about a probability; Beta(1+successes, 1+failures) |
| **bge-base-en-v1.5** | Local embedding model (768-d) used by ICE |
| **Bi-encoder** | Model that embeds each text separately; fast, used for search |
| **Blackboard architecture** | Specialists (knowledge sources) read and write a shared state; a scheduler decides who acts |
| **Blast radius** | Everything that directly or indirectly calls a symbol |
| **BM25** | Keyword ranking: TF-IDF with saturation and length normalisation |
| **Bounded queue** | A queue with a maximum size and a defined overflow policy |
| **Bulkhead** | Isolating failures per component (one breaker per LLM provider) |
| **Cache / TTL** | Remembered results / how long they stay valid |
| **Case (ICE)** | One investigation, with type debug / research / explore |
| **CHANGELOG / CHANGES.md** | The projects' change histories (RepoIntel / ICE) |
| **Chunk** | A piece of a file indexed for search (ideally one symbol) |
| **Circuit breaker** | Stops calling a failing service for a cooldown; half-open probe to test recovery |
| **Claim** | Atomic statement extracted from evidence, with scope and time |
| **Contract test** | A test that checks a consumer's calls exist in the provider's API spec |
| **Cosine similarity** | Similarity of two vectors' directions (1 = same) |
| **Cross-encoder** | Model that reads two texts together and scores them; accurate, slow |
| **CTE (recursive)** | SQL `WITH RECURSIVE`: repeated self-join, used for graph walks |
| **Cyclomatic complexity** | Number of independent paths through a function (radon measures it) |
| **Data leakage** | Test answers leaking into the system being tested |
| **Delayed credit** | Rewarding a planning step later, when its proposed action pays off |
| **Docker / container** | Packaged, isolated process; ICE's Postgres runs in container `ice-pgvector` |
| **DPP** | Determinantal Point Process: picks good *and* diverse sets via the determinant |
| **Embedding** | A vector of numbers representing meaning |
| **Event sourcing** | Recording every change as an immutable event |
| **Evidence** | A raw item entering an ICE case, with a source |
| **F1** | Harmonic mean of precision and recall |
| **FAISS** | A library for fast (approximate) vector search; used if installed |
| **FastAPI** | Python web framework; async; automatic validation and OpenAPI |
| **FlashRank** | A lightweight reranking library (small cross-encoders, CPU-friendly) |
| **gitleaks** | Finds committed secrets |
| **Goodhart's law** | A measure that becomes a target stops measuring well (reward hacking) |
| **Graph (nodes/edges)** | Entities and their relations (`CONTAINS`, `CALLS`) |
| **Half-open** | Breaker state that lets one probe through after the cooldown |
| **Hallucination** | Model output not supported by its input |
| **Hash / SHA-256** | Fixed-size fingerprint of data |
| **HNSW** | Approximate nearest-neighbour index (layered graph); ICE's evidence vectors use it |
| **HTTP / status codes** | The request/response protocol; 2xx ok, 4xx caller error, 429 slow down, 5xx server error |
| **httpx** | Python HTTP client used by `IceClient` |
| **Hypothesis (ICE)** | Candidate explanation, versioned, scored by evidence |
| **Idempotent** | Doing it twice = doing it once |
| **Index (DB)** | Lookup structure to avoid scanning every row |
| **Isolation level / READ COMMITTED** | How much concurrent transactions see; Postgres default sees committed data per statement |
| **JSON / JSONL / JSONB** | Text data format / one JSON object per line / Postgres binary JSON column |
| **JSON-RPC** | Request/response messages in JSON (MCP uses it) |
| **Knowledge source (KS)** | One of the 15 mechanisms the autopilot can run |
| **Latency / p50 / p95** | Time per request / median / the 95th percentile (the slow tail) |
| **LiteLLM** | Library giving one API over many LLM providers |
| **LLM** | Large language model |
| **Lock** | Mechanism ensuring only one worker does something at a time |
| **MCP** | Model Context Protocol: standard for AI clients to discover and call tools |
| **Merkle tree** | Tree of hashes where parents derive from children; skip unchanged parts |
| **Migration** | Numbered schema-change script |
| **MMR** | Maximal Marginal Relevance: diversification penalising similarity to the closest chosen item |
| **MNLI** | Public dataset of sentence pairs labelled entailment / neutral / contradiction |
| **Mock** | A fake replacing a real dependency in a unit test |
| **NLI** | Natural Language Inference: does A entail, contradict, or neither, B |
| **nli-deberta-v3-small** | Local NLI cross-encoder used as ICE's contradiction pre-filter |
| **O(N²)** | Cost grows with the square of N (all pairs) |
| **Ollama** | Runs LLMs locally; the workspace instance is on port 11435 (`qwen2.5:3b`) |
| **OpenAPI** | Machine-readable description of an HTTP API, generated by FastAPI |
| **Outbox pattern** | Store outgoing writes durably when the receiver is down; replay later |
| **pgvector** | Postgres extension for vector columns and similarity search (`<=>` = cosine distance) |
| **pickle** | Python's object serialisation; used to persist the BM25 index |
| **pip-audit** | Finds dependencies with known vulnerabilities |
| **Pool (connection)** | Set of open connections lent out to requests |
| **Port / process** | Network door number / running program |
| **Postgres** | Full relational database server |
| **Precision / recall** | Of flagged, how many right / of real, how many caught |
| **Provenance / lineage** | Where evidence came from / what it was derived from |
| **Pydantic** | Data validation library used by FastAPI |
| **radon** | Measures complexity |
| **RAG** | Retrieve evidence first, then generate an answer from it |
| **Race condition** | Result depends on the timing of concurrent operations |
| **Rate limit / token bucket** | Cap on request rate / bucket of N tokens refilled at a steady rate |
| **Reranker** | Second-stage model that reorders top candidates |
| **REST** | HTTP API style: resources as URLs, methods as verbs |
| **RRF** | Reciprocal Rank Fusion: Σ 1/(k + rank) across ranked lists, k = 60 |
| **ruff** | Fast Python linter (includes Bandit-derived security rules) |
| **SAST** | Static Application Security Testing (analyse without running) |
| **Schemathesis** | Tool that fuzzes an API from its OpenAPI spec |
| **semgrep** | Pattern-based static analysis |
| **Semantic router** | Route a query by embedding similarity to example sentences |
| **SERIAL / SEQUENCE** | Postgres auto-increment counters (global, can leave gaps) |
| **SQL injection** | Attacker text executed as SQL; prevented by parameterised queries |
| **SQLite** | Single-file embedded database; `mode=ro` opens read-only |
| **stdio / stdout / stderr** | Process input/output streams; MCP protocol on stdout, logs on stderr |
| **Streamlit** | Python library for building data UIs without a frontend build |
| **Subprocess** | A child process started by another process |
| **Temperature** | LLM randomness knob (ICE default 0.1) |
| **Thompson sampling** | Draw from each option's belief, pick the max; explores by uncertainty |
| **Thread / thread pool** | Parallel execution line in a process / reusable set of them |
| **Thundering herd** | Many waiting clients retry at once and overload a recovering service |
| **Token (LLM)** | Unit of text for models; also a rate-limiter token (different meaning) |
| **Transaction** | All-or-nothing group of database writes |
| **tree-sitter** | Fast, multi-language, error-tolerant parser |
| **UNC path** | Windows network path `\\server\share`; blocked by `get_file_snippet` |
| **UniXcoder / all-MiniLM-L6-v2** | Code-aware embedding model (768-d, code default) / small general model (384-d, workspace `.env`) |
| **uvicorn** | Server program that runs FastAPI apps |
| **vulture** | Finds dead code |
| **XSS** | Cross-site scripting: injecting script into a web page; prevented by escaping |

---

# Part 10 — Numbers sheet (say only these, with their source)

| Claim | Number | Source |
|---|---|---|
| Contradiction judge, layer 1 | precision 0.971, recall 0.825, F1 0.892; 38/40 non-contradictions skipped with 0 LLM calls | `ICE-improved/ice/benchmark/REPORT_CARD.md` (`card_contradiction_20261203T024727.json`) |
| Contradiction LLM calls end to end | 57.6 → 15.8 per case (−72.6%) | REPORT_CARD (`card_pipeline_20261203T034513.json`) |
| Contradiction false positives (semantic) | 3 → 1 across 5 cases | same |
| Contradiction recall end to end | 2/5 | same |
| Claim extraction | planted facts 10/10, root cause 5/5, 3.6 LLM calls/case | REPORT_CARD (`card_pipeline_20261202T200548.json`) |
| Hypothesis induction | root cause rank 1: 4/5; top 3: 5/5 | REPORT_CARD |
| No LLM at all | contradictions 0/5; root cause rank 1 in 1/5 | REPORT_CARD |
| Investigative loop | 3/7 → 7/7 links | REPORT_CARD (`card_loop_20261203T133530Z.json`) |
| Router vs regex | 15/16 vs 9/16 (16 held-out) | `ICE-improved/ice/CHANGES.md`, `docs/HANDOFF.md` |
| Discovery | 0/8 → 1/8 → 3/8; expected field reached 6/8 | `docs/HANDOFF.md` |
| Concurrency test | 25 concurrent events → seq 1..25 | `tests/integration/test_event_seq_concurrency.py` |
| RepoIntel agent A/B | 12/12 both; 118,159 vs 169,550 input tokens/run (−30%); paired −23% mean / −29% median; fewer in 7/12 pairs; 3.5 vs 5.0 turns | `repointel-ai-2/benchmarks/agent_ab/results/summary_v192.md` |
| Compact graph tool | 42,433 → 1,602 characters (−96%) for `_emit_event` | `repointel-ai-2/CHANGELOG.md` 1.9.2 |
| grep_code compaction | 5,486 → 2,688 characters (−51%) | same |
| Simulated MCP savings | 92% fewer tokens (17k vs 218k), right file 5/6 vs 3/6; pessimistic baseline | CHANGELOG 1.8.0 (`scripts/measure_mcp_savings.py`) |
| Call-graph erosion bug | 1 of 16 caller modules found; ~45% of CALLS edges lost | CHANGELOG 1.9.1 |
| First MCP call before fix | 312 s → grep_code 0.6 s | CHANGELOG 1.9.1 |
| Cross-service load | 2000 req at concurrency 40: 0 errors, p50 258 ms, p95 896 ms, ~111 req/s | workspace `CLAUDE.md` "Measured" |
| ICE down | 1000/1000 writes queued; ~5 ms per bridge call with breaker open | same |
| RepoIntel ceiling | ~40–50 req/s at concurrency 100 on `/health`, one worker | same |
| Local LLM | qwen2.5:3b ~11 s warm, ~40 s cold | same |
| ICE embeddings speed | ~1–2 abstracts/s on this CPU | same |

**Constants worth knowing:**
- ICE:
  - duplicate cosine > 0.95;
  - NLI threshold 0.10;
  - judge confidence ≥ 0.7;
  - candidates: overlap ≥ 0.15, top 20;
  - router margin 0.015;
  - autopilot budget 300 LLM calls/day;
  - LLM quarantine 3600 s, max wait 120 s, max tokens 4096, timeout 60 s;
  - external-LLM evidence weight 0.4 (placeholder);
  - DB pool 1–10.
- RepoIntel:
  - RRF k = 60; 50 results per retriever;
  - rerank ≤ 16 candidates × 1200 characters; fast-path lead 1.15×;
  - chunk ≤ 500 tokens;
  - breaker cooldown 5 s; connect timeout 1 s;
  - outbox max 10,000; case-miss TTL 30 s;
  - rate limit 100 / 2 per s;
  - `read_lines` ≤ 400 lines; ICE snippet ≤ 2000 lines.

---

# Part 11 — Coverage table (checked against the brief and against the old notes)

## 11.1 Against the brief
| Requirement | Where |
|---|---|
| ICE first, then RepoIntel | Parts 2–4 (ICE), 5–6 (RepoIntel), 7 (bridge) |
| 2–3 hero mechanisms per project | ICE: Heroes 1–3 (2.4, Part 3, 4.1). RepoIntel: Heroes 1–3 (5.3, 5.4, Part 6). Shared: the bridge (Part 7) |
| Inputs → steps → outputs, with concrete examples | "Input → steps → output" block in each hero; worked examples in 3.4 (healthy/unhealthy), 5.4 (RRF by hand), 2.4 (race timeline), 4.2 (DPP by hand) |
| Real file and module names | Every hero names its files and functions; all checked in the code on 2026-12-03 |
| Why designed that way + alternatives | "Why this design, and the alternatives" table in every hero; 8.3 stack table |
| Trade-offs and problems solved | "Trade-offs", "bug stories" and "honest limits" in every hero |
| What breaks if removed | "What breaks if you remove it" in every hero and in Part 7 |
| Fundamentals with analogy first, as applied here | Part 1 (1.1–1.21): HTTP, APIs/FastAPI, async vs sync, latency, caching, connection pools, outbox, circuit breaker, bounded queues/retries, retrieval/RAG, embeddings, MCP mechanics, Postgres+pgvector vs SQLite, and more |
| Define every tool and term | Defined in place; complete Glossary in Part 9 (includes ruff, vulture, radon, gitleaks, pip-audit, semgrep, Bandit, aider, FlashRank, LiteLLM, Streamlit, Schemathesis, Docker, Ollama, FAISS, …) |
| Minimum necessary depth, studyable in a week | 7 day-sized parts; supporting mechanisms limited to "explain in 2 minutes" depth |
| Self-sufficient | No external reading needed; all formulas and examples worked inline |
| Progressive, day-sized, self-checks with model answers for "why / what if" | Self-check after each day (Days 1–6) + Part 8 trap questions |
| Never invent numbers; use measured results with sources | Part 10 lists every number with its source; uncertain items marked (e.g. "~60× faster" is a code comment) |
| Mark limitations honestly | "Honest limits" in every hero; 8.2 Q5 |

## 11.2 Against the old notes (`extractednotes.md`, `ICE_INTERVIEW.md`, `REPOINTEL_INTERVIEW.md`)
| Topic in the notes | Covered in | Change |
|---|---|---|
| Demo story and 5-step walkthrough (checkout timeout) | 2.2, 3.4, 8.5 | kept |
| Event-sourced state, advisory lock, `SERIAL` vs SQLite | 2.4 | added: transactional `conn` path and the `ingest_evidence` gap (Correction) |
| Evidence independence, 0.95 clusters, 0.4 weight | 3.1 | added: exact-text fallback, source caps, "0.4 is a placeholder" (code docstring) |
| NLI prefilter numbers | 3.4–3.5 | kept, sources added |
| Thompson × DPP discovery, router 15/16 | 4.2, 4.3 | added: router mechanics (top-3 mean, margin 0.015), two lanes |
| Per-provider breakers, quarantine, wait on rate limit | 4.4 | kept |
| Foundations A/B/C (schema, migrations, JSONB, HNSW, isolation, idempotency, bi/cross-encoder, precision/recall, temperature, priors, abstain, process/thread/subprocess, breaker, 429, outbox) | Part 1, 2.5, 4.x | **Correction:** default temperature is 0.1, not 0.0 |
| Evaluation integrity, unit vs integration | 4.5, 8.2 Q11 | kept |
| 7-link loop 3/7 → 7/7, workspace, provenance, accuracy-over-volume reward | 4.1 | kept, with weights from the code |
| RepoIntel walkthrough, AST/tree-sitter, Merkle, SQLite `mode=ro` | 5.3, 7.4 | **Correction / new limit:** the fingerprint is text-blind; "Merkle" is loose |
| Hybrid retrieval, RRF, FlashRank, −30% | 5.4, Part 6 | **Corrections:** FlashRank's default model is MiniLM-L-12, TinyBERT is optional and "60×" is a comment; −30% is the guided arm, paired −23%/−29%, 7/12 pairs |
| Compact graph tools −96%, `get_file_snippet` security | Part 6, 7.4 | kept |
| Fault-tolerant bridge, thundering herd, outbox, contract test, p95 | Part 7 | **Correction:** appends are not atomic (one-line damage, skipped on read); only rewrites are atomic. The breaker trips on the first transport error, cooldown 5 s |
| `localhost` vs `127.0.0.1`, token bucket, status codes, SAST, path traversal | 1.2, 1.5, 1.11, 1.18, Part 6 | kept |
| Five trap questions, "did AI write this", weakest part | 8.1, 8.2 | kept, extended |
| Tech stack why/why-not (9 choices + "when to switch") | 8.3 | kept, condensed into one table |
| 5-minute demo script | 8.5 | kept |
| 1-week study plan | front table | replaced by the 7 parts of this guide |
| Supporting parts (analyzers, auditor, self-audit, Lab, dashboard `esc()`, rate limiter, `AGENT_RUN_TESTS`) | 8.4 | kept |
| Incremental re-index patterns stored per repo | 5.3 bug story 3 | kept |
| Embedding speed, never mix embedding models | 1.13, Part 10 | kept |

**Gaps:** none against the brief. Two things are deliberately left out as below interview depth:
ICE's legacy `engine/` internals and the Dhriti project.

