# RepoIntel — interview preparation (foundations → intermediate)

Read top to bottom once; afterwards use the "Questions you will get" lists as flash cards.
Every file and function named here exists in `repointel-ai-2/backend/app/`. Open each one while
you read the section about it — you must be able to point at the code.

---

## 0. The 30-second pitch (say this first)

> "RepoIntel indexes a code repository and answers questions about it with evidence. It parses the
> code into a symbol graph, builds three different search indexes — keyword (BM25), semantic
> (embeddings) and graph — fuses them with Reciprocal Rank Fusion, reranks the result with a
> cross-encoder, and only then asks an LLM to answer from that evidence. It also runs static
> analyzers and talks to a second service of mine, ICE, through a fault-tolerant client with a
> circuit breaker and a durable outbox, so RepoIntel never fails when ICE is down."

The four pieces to know deeply (sections 3–6):
1. **Hybrid retrieval**: BM25 + dense + graph → RRF → rerank.
2. **Code parsing and the symbol graph**: tree-sitter → symbols → SQLite graph; incremental re-indexing.
3. **The fault-tolerant ICE client**: circuit breaker, half-open probe, durable outbox.
4. **Evidence-first answering and the MCP tools**: why retrieval comes before the LLM, and why that saves tokens.

---

## 1. Foundations you need first (plain language)

| Term | What it means | Where it appears |
|---|---|---|
| **API / REST** | A program exposes URLs (`GET /api/v1/health`); other programs call them over HTTP and get JSON back | `app/api/`, `main.py` |
| **FastAPI** | Python web framework: you write functions, it turns them into HTTP routes and generates an OpenAPI description automatically | `main.py` |
| **uvicorn** | The server process that runs a FastAPI app | launch configs |
| **SQLite** | A database stored in one file, no server needed | `data/repointel.db` |
| **Index** | A data structure built in advance so searching is fast (like a book's index) | lexical, vector, graph indexes |
| **Token (NLP)** | A piece of text a search engine or model treats as one unit (word, sub-word) | `tokenize_code()` |
| **Embedding** | A list of numbers (a vector, e.g. 384 or 768 numbers) representing a text's meaning; similar meaning → vectors that point in similar directions | `embedding_engine.py` |
| **Cosine similarity** | How similar two vectors are: cos(angle between them), 1 = same direction, 0 = unrelated | `NumpyFlatIndex.search` |
| **AST** | Abstract Syntax Tree: the program's structure as a tree (function → statements → expressions), with formatting thrown away | `incremental.py` |
| **Graph** | Nodes (files, functions, classes) and edges (CONTAINS, calls, imports) | `sqlite_graph_store.py` |
| **LLM** | Large language model; here used only at the end to write an answer from retrieved evidence | `core/reasoning/` |
| **RAG** | Retrieval-Augmented Generation: retrieve relevant text first, then give it to the LLM as context | the whole pipeline |
| **SAST** | Static Application Security Testing: find bugs/security issues by reading code without running it | `core/analysis/` |
| **MCP** | Model Context Protocol: a standard way for AI assistants (Claude Code, etc.) to call a program's tools | `core/mcp/server.py` |

---

## 2. Architecture

```
                 ┌──────────────────────────── RepoIntel (FastAPI, port 8000) ─────────────────────────────┐
 repo (local     │  INGESTION              KNOWLEDGE                    RETRIEVAL              REASONING   │
 path or GitHub) │  file_walker.py   ──►   tree_sitter_parser.py  ──►   lexical.py  (BM25) ─┐              │
 ───────────────►│  git_parser.py          symbol_extractor.py           vector_indexer.py ─┼─► fusion.py │
                 │  incremental.py         graph_builder.py              graph_search    ───┘   (RRF)     │
                 │  (AST Merkle hashes)    embedding_engine.py                                  │         │
                 │                         vector_indexer.py (chunks)              reranker.py ◄┘         │
                 │                         sqlite_graph_store.py                    │                     │
                 │  ANALYSIS: ruff, bandit rules, vulture, radon, gitleaks,         ▼                     │
                 │  pip-audit, semgrep (external_tools.py, sast_orchestrator.py)   evidence ──► LLM answer│
                 │                                                                                        │
                 │  BRIDGE: core/bridge/ice_client.py  (breaker · outbox · case resolver) ──HTTP──► ICE  │
                 │  MCP:    core/mcp/server.py  (search_code, file_outline, read_lines, grep_code, ...)  │
                 └────────────────────────────────────────────────────────────────────────────────────────┘
 Storage: data/repointel.db (SQLite: nodes, edges, findings, repositories) · vector index files · BM25 pickles
```

Request flow for a question ("where is authentication handled?"):
1. `RetrievalComponent.execute_step_4(repo_id, query)` (`core/retrieval/retrieval_service.py`)
2. → `hybrid_retrieve(...)` runs three retrievers **in parallel threads** (`core/retrieval/fusion.py`)
3. → `reciprocal_rank_fusion(lists)` merges them
4. → `_exact_symbol_fast_path` (skip reranking when the answer is an exact symbol hit) **or** `Reranker.rerank`
5. → top-k evidence goes to the LLM with the question; the answer cites the evidence.

---

## 3. Core piece 1 — Hybrid retrieval (the most important section)

### 3.1 Why three retrievers?
Each one fails differently:
- **Keyword (BM25)** finds exact names (`verify_token`) but misses synonyms ("login check").
- **Dense (embeddings)** finds meaning ("login check" ≈ `verify_token`) but is weak on exact rare identifiers.
- **Graph** finds structure (callers of a function, what a file contains) that neither text method sees.
Combining them covers each one's blind spots. This is called **hybrid search**.

### 3.2 BM25 (lexical) — `core/retrieval/lexical.py`
- Class `LexicalIndex`; methods `build(chunks)`, `search(query, top_k)`, `persist(repo_id)`, `load(repo_id)`.
- Library: `rank_bm25`. Index is pickled per repository.
- **Code-aware tokenizer** `tokenize_code()`: splits `camelCase`, `snake_case`, `kebab-case`
  so `getUserToken` matches a query for "user token".
- The formula (know it at this level):

  score(D, Q) = Σ over query terms q of  IDF(q) · f(q,D)·(k1+1) / ( f(q,D) + k1·(1 − b + b·|D|/avgdl) )

  - f(q,D): how often term q occurs in document D
  - IDF(q): rarer terms count more (log of how few documents contain q)
  - |D|/avgdl: long documents are penalised (normalisation, controlled by b ≈ 0.75)
  - k1 ≈ 1.2–2.0: **term-frequency saturation** — the 10th occurrence adds much less than the 2nd.
- Interview line: "BM25 is TF-IDF with saturation and length normalisation."

### 3.3 Dense retrieval — `core/knowledge/vector_indexer.py`, `embedding_engine.py`
- Code is split into **chunks**, preferably **by symbol** (`_chunk_by_symbol`: one function/class per chunk),
  falling back to sections or fixed sizes (`_chunk_by_section`, `_chunk_by_size`). Why by symbol: a chunk
  should be a meaningful unit; cutting a function in half ruins both halves.
- Each chunk → embedding via a sentence-transformers model (`embedding_engine.py`).
- Search: `NumpyFlatIndex` — **exact** cosine search over all vectors (brute force). Justification in the
  docstring: exact search is optimal below ~10k vectors; approximate indexes (FAISS IVF/HNSW) only pay off
  at much larger scale. `FaissIndex` is used automatically if `faiss-cpu` is installed.
- Know the trade-off: **exact (flat)** = perfect recall, O(n) per query; **approximate (HNSW, IVF)** =
  sub-linear, small recall loss. Interviewers love this question.

### 3.4 Graph retrieval — `SQLiteGraphStore.graph_search`
- Finds symbols and their neighbours by graph relationships; see section 4.

### 3.5 Reciprocal Rank Fusion — `core/retrieval/fusion.py`
```python
RRF_K = 60
for ranked_list in ranked_lists:
    for rank, evidence in enumerate(ranked_list, start=1):
        scores[chunk_id] += 1.0 / (k + rank)
```
- **RRF score(d) = Σ over retrievers r of 1 / (k + rank_r(d))**, with k = 60 (the constant from the original paper, Cormack et al., SIGIR 2009).
- Why ranks and not raw scores? BM25 scores (e.g. 12.7) and cosine scores (e.g. 0.83) are on
  **different scales**; adding them is meaningless. Ranks are comparable across any retriever.
- Why k = 60? It flattens the curve: rank 1 vs rank 2 differ only slightly (1/61 vs 1/62), so a document
  found by **several** retrievers beats one found at the very top of **one** retriever. Agreement wins.
- Handles **unequal list lengths** and a **failed retriever**: `_safe()` catches the error, returns `[]`, and the
  other lists still fuse ("graceful degradation").
- Parallelism: `ThreadPoolExecutor(max_workers=3)` — the three retrievers run at the same time; total latency ≈
  the slowest one, not the sum.
- Returns `fused[:top_k * 2]` — extra head-room for the reranker.

### 3.6 Reranking — `core/retrieval/reranker.py`
- **Bi-encoder vs cross-encoder** (classic question):
  - *Bi-encoder* (the embedding model): query and document are encoded **separately**; fast, vectors can be precomputed; used for first-stage retrieval.
  - *Cross-encoder*: query and document go into the model **together**, so it sees how they interact; much more accurate but too slow to run on the whole corpus → used only on the top ~20–40 candidates.
- Default model `cross-encoder/ms-marco-MiniLM-L-6-v2`; optional FlashRank `ms-marco-TinyBERT-L-2-v2` (~60× faster on CPU, set `FLASHRANK_MODEL`).
- Robustness: model can't load → keep the fused order; long texts truncated (`_truncate_tokens`, 512 tokens); after a failure it waits `RERANK_RETRY_SECONDS` before trying again.
- **Fast path** `_exact_symbol_fast_path`: if the query names a symbol and the top fused result *is* that symbol with a clear lead (≥ 15% above #2), skip the expensive reranker. An optimisation decided by evidence, not by guess.

### 3.7 Questions you will get
- *Why not just embeddings?* → exact identifiers, rare tokens; BM25 catches them. Hybrid beats either alone on code.
- *Why RRF instead of a weighted sum?* → incomparable score scales; RRF needs no tuning or normalisation.
- *What is k in RRF?* → a smoothing constant (60); larger k = flatter, more weight to agreement.
- *How would you scale to 10M chunks?* → approximate nearest neighbour (HNSW/IVF-PQ via FAISS), shard per repo, cache BM25.
- *How do you know it works?* → `core/evaluation/` baselines; an MCP benchmark (`scripts/measure_mcp_savings.py`): right file found 5/6 vs 3/6 for grep-and-read.

---

## 4. Core piece 2 — Parsing, the symbol graph, incremental indexing

### 4.1 Parsing — `core/parsing/tree_sitter_parser.py`, `symbol_extractor.py`
- **tree-sitter**: a fast, incremental parser with grammars for many languages (Python, JS/TS, Java, Go, Rust, C#, C++ installed here). It produces a concrete syntax tree even for code with errors.
- From the tree, `symbol_extractor` pulls **symbols**: functions, classes, methods, with file and line ranges.

### 4.2 The graph — `core/storage/sqlite_graph_store.py` (`SQLiteGraphStore`)
- Tables `nodes` and `edges` (edge types such as `CONTAINS`, `calls`). Built by `build_graph(...)`.
- `trace_impact_radius(start_node, max_depth=5)`: breadth-first walk over callers — "if I change this function, what is affected?" (`get_impact_analysis`).
- `get_architecture_summary(repo_id)`: modules, sizes, hubs.
- **Important design detail**: symbol ids are not repo-qualified, so every query is scoped via
  `_repo_symbol_ids(repo_id)`, which follows `CONTAINS` edges from the repo's `file:<repo>:` nodes.
  (Interview story: "counting over the whole nodes table mixed repositories — I scoped all graph queries through one function.")
- Why SQLite for a graph? Small, zero-ops, transactional; graph traversals here are shallow (depth ≤ 5).
  A graph database (Neo4j) would be justified for deep, large traversals.

### 4.3 Incremental re-indexing — `core/ingestion/incremental.py`
- Problem: re-parsing and re-embedding a whole repository on every change is slow.
- Mechanism: **AST Merkle fingerprints**. Each function/class gets a hash of its **AST structure**
  (`compute_ast_structural_hash`); a file's hash is built from its children's hashes (a *Merkle tree*, as in git or blockchains).
- A comment or formatting change leaves the AST hash identical → nothing is re-embedded.
  Only `find_structurally_changed_nodes` → `IncrementalASTIndexer.process_file_diff` re-indexes changed symbols;
  `SQLiteGraphStore.remove_file_graph` / `insert_partial_graph` patch the graph.
- Each repository's include/exclude patterns are stored and re-applied on every incremental update (a bug once pulled excluded files back in — know this story).

### 4.4 Questions you will get
- *What is a Merkle tree?* → hash tree: a parent's hash is computed from children's hashes; any change propagates up, unchanged subtrees can be skipped.
- *Why AST hash instead of file hash?* → formatting/comments don't change behaviour; avoids needless re-embedding.
- *Why tree-sitter instead of Python's `ast`?* → many languages, error-tolerant, fast.

---

## 5. Core piece 3 — The fault-tolerant ICE client (distributed-systems section)

File: `core/bridge/ice_client.py`, class `IceClient`, helper `_Outbox`. One client for all calls to ICE (rule: never a second HTTP client).

### 5.1 The problem
RepoIntel calls ICE (another service). Networks fail; ICE may be down. Requirements:
1. RepoIntel must **never fail** because ICE is down.
2. Writes must **not be lost** and must **not be reported as done** when they weren't.
3. Don't hammer a dead service (each failed connect on Windows to a closed port can take 6–8 s).

### 5.2 Circuit breaker (pattern from Michael Nygard, *Release It!*)
States, as implemented:
- **Closed**: `_breaker_open_until == 0` → every request is admitted.
- **Open**: after a transport error `_trip()` sets `_breaker_open_until = now + cooldown` → requests return immediately with "unreachable" (about 5 ms instead of seconds).
- **Half-open**: after the cooldown, `_admit()` lets exactly **one probe** through using a non-blocking lock (`self._probe_lock.acquire(blocking=False)`); concurrent callers short-circuit. If the probe succeeds, `_end_probe` closes the breaker; if it fails, it re-opens.
- The connect timeout (`ICE_CONNECT_TIMEOUT`, 1 s) bounds the probe.
- Why only one probe? Otherwise many threads flood a recovering service at once (*thundering herd*).

### 5.3 Durable outbox (pattern: *transactional outbox* / store-and-forward)
- `_Outbox`: an append-only **JSONL** file (`ice_outbox.jsonl`), one JSON object per line.
- Writes that fail with a transport error, HTTP 5xx or 429 → `append(kind, payload)` → status `queued_offline`.
- A **4xx** response means *our request is wrong* → returned as `rejected`, **never queued** (retrying a bad request forever is pointless).
- **Bounded**: above `ICE_OUTBOX_MAX` the oldest items are dropped **with a warning** (never silently).
- **Atomic rewrite**: write to a temp file, then `os.replace()` — readers never see a half-written file.
- **Flush** `drain(sender)`: replays items in order; stops at the first transport failure (ICE went away again); removes finished ids from a **fresh re-read**, so items appended *during* the flush survive. The lock is **not** held during network I/O (holding a lock across a network call blocks everything).
- Limit: the outbox is per process — with several uvicorn workers, only one should flush a given file.

### 5.4 Case resolution and caching
- `resolve_case_id`: placeholders (`case_default`, `""`, None) map to a configured case or a case titled
  "RepoIntel workspace", created only on the first **write**, never on a read. Hits are cached; misses cached for `ICE_CASE_MISS_TTL`.

### 5.5 Contract testing
- `tests/unit/test_ice_bridge_contract.py::test_every_client_call_exists_in_ice_openapi` loads ICE's FastAPI app in a subprocess and checks that every (method, path) the client uses exists in ICE's OpenAPI spec. Catches broken integrations **before** runtime. (Term: *consumer-driven contract test*.)

### 5.6 Measured (your numbers — memorise)
- 2000 mixed cross-service requests at concurrency 40: 0 errors, p50 258 ms, p95 896 ms.
- ICE down: 1000/1000 writes queued to the outbox; bridge calls ~5 ms once the breaker is open.

### 5.7 Questions you will get
- *Explain the three breaker states.* (5.2)
- *What's idempotency and does your outbox need it?* → replaying a write twice must not create duplicates; ICE's evidence ingestion detects duplicates (`_detect_duplicate_cluster`) — honest limit: not every route is idempotent.
- *Why JSONL?* → append is cheap and crash-safe per line; a corrupt line is skipped, not the whole file.
- *What happens if two processes write the outbox?* → per-process lock only; known limit, documented.

---

## 6. Core piece 4 — Evidence-first answering and the MCP tools

- **Evidence first**: the LLM never searches; it receives the top-k reranked evidence and must answer from it. This reduces hallucination and makes answers checkable (each claim points at a chunk/file/line).
- **MCP server** `core/mcp/server.py` exposes tools to AI coding agents: `search_code`, `file_outline`, `read_lines`, `grep_code`, `find_symbol_references`, `get_impact`, `get_architecture`. The first four make **no LLM call** and return compact plain text.
- Why it matters: an agent that greps and reads whole files spends many tokens; asking the index for the 5 relevant chunks costs far fewer. Measured on 6 questions: **92% fewer tokens** than reading whole files, right file 5/6 vs 3/6. **Be honest**: that baseline is pessimistic; against careful line-range reads the saving is more like 30–60%.
- stdio MCP detail (good debugging story): logs must go to **stderr**, because stdout carries the protocol; JSON logs on stdout corrupted the stream (`LOG_STREAM=stderr`).

---

## 7. Supporting parts (know one sentence each)

| Part | Sentence |
|---|---|
| Analyzers (`core/analysis/external_tools.py`, `sast_orchestrator.py`) | Runs ruff (incl. Bandit rules), vulture (dead code), radon (complexity), gitleaks (secrets), pip-audit (vulnerable dependencies), semgrep; findings are normalised and de-duplicated across analyzers |
| Auditor (`audit_analyzer.py`) | Finds design gaps, e.g. entities that can be created but never removed, APIs with no auth |
| Self-audit (`core/selfaudit.py`) | Scheduled re-index of local repos; reports new/resolved findings |
| Improvement Lab (`core/lab/`) | Proposes a patch (aider), runs guards and tests, requires a human Apply, can Revert byte-for-byte; guards are AST-based so `assert True` tricks don't pass |
| Dashboard (`app/static/`) | No-build vanilla JS; every server string escaped with `esc()` (XSS prevention) |
| Rate limiter | Token bucket per IP (capacity 100, refill 2/s) → HTTP 429 when exceeded |

---

## 8. Security points worth telling

1. **Untrusted code execution**: an agent tool once ran an ingested repo's tests with the server's API keys in the environment. Fixed: off by default (`AGENT_RUN_TESTS=1`), runs in a scrubbed sandbox copy.
2. **Path traversal** guards on file reads (`..`, drive letters, symlinks).
3. **Anti-Goodhart guard** in the Lab: a proposal can't "pass" by editing tests or guards.
4. **Auth** on write routes (`REQUIRE_AUTH`).

---

## 9. Honest limits (say them before the interviewer finds them)
- Single uvicorn worker on Windows: ~40–50 req/s; in-memory rate limiter and outbox are per process.
- Coverage 61% (CI gate is 70%).
- Goal-to-code matching (via ICE) is weak for abstract goals.
- Much of the code was written with AI assistance; **you** chose the architecture, verified it, and found the bugs. Say exactly that.

## 10. Practice exercises (do these before an interview)
1. Run a query and trace it: set a breakpoint in `hybrid_retrieve` and look at the three lists and the fused list.
2. Compute RRF by hand for: doc A ranks (1, 3, –), doc B ranks (2, 1, 1). Who wins? (B: 1/62+1/61+1/61 > A: 1/61+1/63.)
3. Stop ICE, send a write, read `ice_outbox.jsonl`, start ICE, call `POST /api/v1/ice/outbox/flush`.
4. Draw section 2's diagram from memory.
